import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.evidence import EvidenceStore
from scout.recovery import Removals, backup, restore
from scout.shared import Accounts, SharedConfig

ORIGIN = "https://pilot.test"
API = "/api/v1/"
HEADERS = {"Origin": ORIGIN, "X-Scout-Request": "1"}


@pytest.mark.parametrize("profile", ["staging", "reviewer"])
def test_profile_fails_closed_and_telemetry_is_private(tmp_path, monkeypatch, profile):
    monkeypatch.setenv("SCOUT_PROFILE", profile)
    monkeypatch.setenv("SCOUT_OPERATOR", "operator")
    monkeypatch.setenv("GEMINI_API_KEY", "no-external-access")
    with pytest.raises(ValueError), TestClient(create_app(tmp_path, shared=SharedConfig(ORIGIN))):
        pass
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(ValueError), TestClient(create_app(tmp_path, shared=SharedConfig(ORIGIN, allow_live=True))):
        pass
    accounts = Accounts(tmp_path / "shared/accounts.db")
    with TestClient(create_app(tmp_path, shared=SharedConfig(ORIGIN)), base_url=ORIGIN, headers=HEADERS) as client:
        assert client.get(API + "health").json() == {"ok": True}
        assert client.get(API + "ready").json() == {"ok": True}
        assert client.get(API + "operations").status_code == 401
        for user, code in [("other", 404), ("operator", 200)]:
            token = accounts.issue_key(user)
            assert client.post(API + "session", json={"access_key": token}).status_code == 200
            result = client.get(API + "operations")
            assert result.status_code == code
            assert token not in result.text and user not in result.text
        assert result.json()["provider_work_disabled"]
        assert result.json()["http_since_restart"]["requests"] >= 4
        assert result.json()["index_mode"] == "on_demand"
        assert result.headers["cache-control"] == "no-store"


def test_recovery_replays_removals_and_rejects_tampering(tmp_path):
    root, snap, target = (tmp_path / name for name in ("host", "snapshot", "restored"))
    source = root / "shared"
    accounts = Accounts(source / "accounts.db")
    akey, bkey = accounts.issue_key("alice"), accounts.issue_key("bob")
    with TestClient(create_app(root, shared=SharedConfig(ORIGIN, sharing=True)),
                    base_url=ORIGIN, headers=HEADERS) as client:
        client.post(API + "session", json={"access_key": akey})
        with pytest.raises(RuntimeError):
            backup(source, snap)
        ident = client.post(API + "projects", json={"name": "Private", "source": "live"}).json()["id"]
        review = API + "reviews/" + ident
        assert client.post(review, json={"action": "publish", "heading": "Clear", "sections": ["Test"],
                                        "approved": True, "revision": 0}).status_code == 200
        assert client.post(review, json={"action": "member", "role": "editor",
                                        "account": "bob", "revision": 1}).status_code == 200
        assert client.post(review, json={"action": "issue", "hours": 1,
                                        "account": "bob", "revision": 2}).status_code == 200
    run = str(uuid4())
    EvidenceStore(source / "evidence.db").start(run, {"provider": "Adzuna"})
    with closing(sqlite3.connect(source / "checkpoints.db")) as db:
        db.execute("CREATE TABLE checkpoints (id TEXT)")
    backup(source, snap)
    removals = Removals(runs=[run], projects=[ident], watches=[], drafts=[])
    restore(snap, target / "shared", removals)
    with pytest.raises(FileExistsError):
        restore(snap, target / "shared", removals)
    assert "revoked_utc" in EvidenceStore(target / "shared/evidence.db").manifest(run)
    with closing(sqlite3.connect(target / "shared/projects.db")) as db:
        for name in ("projects", "discussion", "members", "review_links", "decisions"):
            assert db.execute("SELECT count(*) FROM " + name).fetchone()[0] == 0
    with TestClient(create_app(target, shared=SharedConfig(ORIGIN)), base_url=ORIGIN, headers=HEADERS) as web:
        for key in akey, bkey:
            assert web.post(API + "session", json={"access_key": key}).status_code == 401
        assert (target / "shared/STOP_LIVE").exists()
    with (snap / "projects.db").open("ab") as stream:
        stream.write(b"corrupt")
    failed = tmp_path / "failed"
    with pytest.raises(ValueError, match="checksum"):
        restore(snap, failed / "shared", removals)
    with pytest.raises(RuntimeError, match="incomplete"), TestClient(create_app(failed, shared=SharedConfig(ORIGIN))):
        pass
