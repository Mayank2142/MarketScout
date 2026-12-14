"""Short-lived Firebase sign-in proofs. No service account or refresh token is required."""

import hashlib
import os
import re
import threading
import time
from dataclasses import dataclass

import httpx
import jwt
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from .shared import SharedError

_CERTS = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
_PROJECT = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]")
_MAX_AGE = re.compile(r"(?:^|,)\s*max-age=(\d+)")


@dataclass(frozen=True)
class Identity:
    account: str
    proof: str
    expires: int


class SigningKeys:
    """Share Google's cache lifetime. Unknown key IDs cannot trigger unbounded requests."""

    def __init__(self):
        self._lock = threading.Lock()
        self._keys: dict[str, RSAPublicKey] = {}
        self._expiry = self._retry = 0.0

    def get(self, kid: str) -> RSAPublicKey:
        with self._lock:
            now = time.monotonic()
            if now >= self._expiry or (kid not in self._keys and now >= self._retry):
                if now < self._retry:
                    raise SharedError("google_unavailable", 503)
                self._retry = now + 30
                try:
                    response = httpx.get(_CERTS, timeout=5, trust_env=False)
                    response.raise_for_status()
                    keys = {}
                    for name, pem in response.json().items():
                        key = x509.load_pem_x509_certificate(pem.encode("ascii")).public_key()
                        if isinstance(key, RSAPublicKey):
                            keys[name] = key
                    if not keys:
                        raise ValueError("Empty key set")
                    match = _MAX_AGE.search(response.headers.get("cache-control", ""))
                    self._expiry = now + min(21600, int(match[1]) if match else 300)
                    self._keys = keys
                except (httpx.HTTPError, TypeError, AttributeError, ValueError):
                    raise SharedError("google_unavailable", 503) from None
            if kid not in self._keys:
                raise SharedError("invalid_google_signin", 401)
            return self._keys[kid]


class GoogleLogin:
    def __init__(self, project: str, members: str):
        if not _PROJECT.fullmatch(project):
            raise ValueError("Invalid SCOUT_FIREBASE_PROJECT")
        self.project = project
        self.members = {s.strip().casefold() for s in members.split(",") if s.strip()}
        self.keys = SigningKeys()

    @classmethod
    def from_env(cls):
        project = os.getenv("SCOUT_FIREBASE_PROJECT", "").strip()
        return cls(project, os.getenv("SCOUT_GOOGLE_MEMBERS", "")) if project else None

    def verify(self, token: str) -> Identity:
        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if (header.get("alg") != "RS256" or not isinstance(kid, str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", kid)):
                raise jwt.InvalidTokenError()
            data = jwt.decode(
                token, self.keys.get(kid), algorithms=["RS256"], audience=self.project,
                issuer="https://securetoken.google.com/" + self.project,
                options={"require": ["sub", "aud", "iss", "exp", "iat", "auth_time"],
                         "strict_aud": True},
            )
        except (jwt.PyJWTError, TypeError, OverflowError):
            raise SharedError("invalid_google_signin", 401) from None
        now = int(time.time())
        uid, email, provider = data["sub"], data.get("email"), data.get("firebase")
        if (not isinstance(uid, str) or not 1 <= len(uid) <= 128
                or not isinstance(email, str) or not email or data.get("email_verified") is not True
                or not isinstance(provider, dict) or provider.get("sign_in_provider") != "google.com"
                or "tenant" in provider
                or any(type(data[k]) is not int for k in ("auth_time", "exp", "iat"))
                or not now - 300 <= data["auth_time"] <= data["iat"] <= now):
            raise SharedError("invalid_google_signin", 401)
        if self.members != {"*"} and email.casefold() not in self.members:
            raise SharedError("google_not_invited", 403)
        # Do not match an operator by email or expose the Firebase UID in URLs.
        account = "g_" + hashlib.sha256(f"{self.project}/{uid}".encode()).hexdigest()[:32]
        return Identity(account, hashlib.sha256(token.rsplit(".", 1)[0].encode()).hexdigest(), data["auth_time"] + 301)
