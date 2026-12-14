from time import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.firebase_login import GoogleLogin, SigningKeys
from scout.shared import Accounts, SharedConfig, SharedError

HOST = "https://api.example.test"
WEB = "https://scout.example.test"
SESSION = "/api/v1/session"
HEADERS = {"Origin": WEB, "X-Scout-Request": "1"}
PROJECT = "scout-test"


@pytest.fixture
def signer(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(SigningKeys, "get", lambda self, kid: key.public_key())

    def mint(**changes):
        now = int(time())
        payload = {
            "iat": now, "exp": now+3600, "auth_time": now-1, "aud": PROJECT,
            "iss": "https://securetoken.google.com/" + PROJECT, "sub": "user_id",
            "firebase": {"sign_in_provider": "google.com"},
            "email": "member@example.test", "email_verified": True, **changes,
        }
        return jwt.encode(payload, key, algorithm="RS256", headers={"kid": "test"})

    return mint


@pytest.mark.parametrize("changes", [
    {"aud": "another-project"}, {"iss": "https://example.test"}, {"email_verified": False},
    {"auth_time": 1000}, {"auth_time": None}, {"sub": ""}, {"exp": 10},
    {"firebase": {"sign_in_provider": "password"}}, {"firebase": None},
    {"firebase": {"tenant": "other", "sign_in_provider": "google.com"}},
])
def test_google_proof_rejected(signer, changes):
    with pytest.raises(SharedError, match="invalid_google_signin"):
        GoogleLogin(PROJECT, "*").verify(signer(**changes))


def test_invalid_signature_and_closed_by_default(signer, monkeypatch):
    token = signer()
    with pytest.raises(SharedError, match="google_not_invited"):
        GoogleLogin(PROJECT, "").verify(token)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(SigningKeys, "get", lambda self, kid: other.public_key())
    with pytest.raises(SharedError, match="invalid_google_signin"):
        GoogleLogin(PROJECT, "*").verify(token)


def test_hosted_google_sessions(tmp_path, monkeypatch, signer):
    monkeypatch.setenv("SCOUT_WEB_ORIGIN", WEB)
    monkeypatch.setenv("SCOUT_FIREBASE_PROJECT", PROJECT)
    monkeypatch.setenv("SCOUT_GOOGLE_MEMBERS", "Member@example.test")
    app = create_app(tmp_path, shared=SharedConfig(HOST))
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key = accounts.issue_key("operator")
    with TestClient(app, base_url=HOST) as client:
        pre = {"Origin": WEB, "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "Content-Type,X-Scout-Request"}
        response = client.options(SESSION, headers=pre)
        assert response.headers["access-control-allow-origin"] == WEB
        assert response.headers["access-control-allow-credentials"] == "true"
        evil = client.options(SESSION, headers={**pre, "Origin": WEB + ".invalid"})
        assert "access-control-allow-origin" not in evil.headers
        own = client.post(SESSION, headers={**HEADERS, "Origin": HOST}, json={"access_key": key})
        assert "samesite=strict" in own.headers["set-cookie"].lower()
        assert client.get(SESSION, headers=HEADERS).json()["user"] is None
        token = {"google_token": signer()}
        assert client.post(SESSION, json=token, headers={**HEADERS, "Origin": WEB + ".invalid"}).status_code == 403
        denied = client.post(SESSION, json={"google_token": signer(email="other@example.test")}, headers=HEADERS)
        assert denied.status_code == 403
        login = client.post(SESSION, json=token, headers=HEADERS)
        name = login.json()["user"]
        assert name.startswith("g_") and len(name) == 34
        assert all(s in login.headers["set-cookie"].lower() for s in ("secure","httponly","partitioned","samesite=none"))
        assert client.get(SESSION, headers=HEADERS).json()["user"] == name
        assert client.get(SESSION).json()["user"] == "operator"
        assert client.get("/api/v1/operations", headers=HEADERS).status_code == 404
        assert client.post(SESSION, json=token, headers=HEADERS).status_code == 401
        assert client.post(SESSION + "/end", json={}, headers=HEADERS).status_code == 200
        assert client.get(SESSION, headers=HEADERS).json()["user"] is None
        again = client.post(SESSION, json={"google_token": signer(jti="next")}, headers=HEADERS)
        assert again.json()["user"] == name
        accounts.revoke_account(name)
        assert client.get(SESSION, headers=HEADERS).json()["user"] is None
        assert client.post(SESSION, json={"google_token": signer(jti="last")}, headers=HEADERS).status_code == 403
        assert client.get(SESSION).json()["user"] == "operator"
