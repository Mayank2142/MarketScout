from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.shared import Accounts, SharedConfig

ORIGIN = "https://pilot.test"
HEADERS = {"Origin": ORIGIN, "X-Scout-Request": "1"}
ROOT = "/api/v1/"
PUBLISH = {"action": "publish", "heading": "Location review", "sections": ["Recheck eligibility.", "Validate title."],
           "approved": True}


@pytest.fixture
def team(tmp_path):
    accounts = Accounts(tmp_path / "shared/accounts.db")
    with ExitStack() as stack:
        app = create_app(tmp_path, shared=SharedConfig(ORIGIN, sharing=True))
        alice = stack.enter_context(TestClient(app, base_url=ORIGIN, headers=HEADERS))
        users = [alice, TestClient(app, base_url=ORIGIN, headers=HEADERS),
                 TestClient(app, base_url=ORIGIN, headers=HEADERS)]
        for client, name in zip(users, ("alice", "bob", "cara"), strict=True):
            token = accounts.issue_key(name)
            assert client.post(ROOT + "session", json={"access_key": token}).status_code == 200
        project = alice.post(ROOT + "projects", json={"source": "live", "name": "Private project",
                                                      "notes": "Secret notes", "goal": "Secret goal"}).json()
        path = ROOT + "reviews/" + project["id"]
        assert alice.post(path, json={**PUBLISH, "revision": 0}).status_code == 200
        yield accounts, users, path


def test_roles_citations_archive_and_revocation(team):
    accounts, (alice, bob, cara), path = team
    project = path.replace("/reviews/", "/projects/")
    assert bob.get(path).status_code == 404 and not bob.get(ROOT + "reviews").json()
    assert alice.post(path, json={**PUBLISH, "revision": 1, "approved": 1}).status_code == 422
    grant = {"action": "member", "account": "bob", "role": "editor", "revision": 1}
    assert alice.post(path, json=grant).status_code == 200
    assert alice.post(path, json=grant).status_code == 409
    assert bob.get(project).status_code == 404
    assert not bob.get(ROOT + "projects").json()
    assert bob.get(ROOT + "reviews").json()[0]["role"] == "editor"
    assert "Secret" not in bob.get(path).text and "Private project" not in bob.get(path).text
    post = {"action": "comment", "message": "Check again", "section": 3, "revision": 2}
    assert bob.post(path, json=post).status_code == 409
    assert bob.post(path, json={**post, "section": 2}).json()["events"][0]["section"] == 2
    assert bob.post(path, json={"revision": 3, "action": "decide", "status": "approved"}).status_code == 200
    assert bob.post(path, json={**grant, "revision": 4, "account": "cara"}).status_code == 403
    assert bob.post(path, json={**PUBLISH, "revision": 4}).status_code == 403
    assert alice.post(path, json={**grant, "revision": 4, "role": "viewer"}).status_code == 200
    assert bob.post(path, json={**post, "revision": 5, "section": 1}).status_code == 403
    assert alice.post(path, json={**grant, "revision": 5, "role": "remove"}).status_code == 200
    assert bob.get(path).status_code == 404
    assert alice.post(path, json={**grant, "revision": 6}).status_code == 200
    assert alice.patch(project, json={"revision": 1, "archived": True}).status_code == 200
    assert alice.patch(project, json={"revision": 2, "archived": False}).status_code == 200
    assert bob.get(path).status_code == 404
    assert alice.post(path, json={**grant, "revision": 7}).status_code == 200
    accounts.revoke_account("alice")
    assert bob.get(path).status_code == 404 and alice.get(path).status_code == 401
    assert cara.get(path).status_code == 404


def test_named_links_require_current_account_and_version(team, monkeypatch):
    accounts, (alice, bob, cara), path = team
    url = ROOT + "reviews/open"
    request = {"action": "issue", "account": "bob", "hours": 1}

    def issue(rev):
        issued = alice.post(path, json={**request, "revision": rev}).json()
        token = issued["token"]
        assert token not in alice.get(path).text and len(token) == 43
        return {"token": token}, issued["links"][0]["id"]

    token, link = issue(1)
    assert bob.get(path).status_code == 404 and cara.post(url, json=token).status_code == 404
    view = bob.post(url, json=token)
    assert view.headers["cache-control"] == "no-store" and view.headers["referrer-policy"] == "no-referrer"
    assert set(view.json()) == {"heading", "sections", "status", "version", "expires"}
    assert bob.post(url, headers={"Origin": "https://wrong.test"}, json=token).status_code == 403
    with monkeypatch.context() as ctx:
        ctx.setattr("scout.collaboration.time", lambda: view.json()["expires"])
        assert bob.post(url, json=token).status_code == 404
    assert alice.post(path, json={"action": "revoke", "link": link, "revision": 2}).status_code == 200
    assert bob.post(url, json=token).status_code == 404
    token, _ = issue(3)
    assert alice.post(path, json={**PUBLISH, "revision": 4}).status_code == 200
    assert bob.post(url, json=token).status_code == 404
    token, _ = issue(5)
    key = accounts.issue_key("bob", rotate=True)
    assert bob.post(url, json=token).status_code == 401
    bob.post(ROOT + "session", json={"access_key": key})
    assert bob.post(url, json=token).status_code == 404


def test_local_memo_cannot_grant_access(tmp_path):
    base = "http://127.0.0.1"
    with TestClient(create_app(tmp_path), base_url=base, headers={**HEADERS, "Origin": base}) as owner:
        project = owner.post(ROOT + "projects", json={"source": "live", "name": "Board"}).json()
        path = ROOT + "reviews/" + project["id"]
        assert owner.post(path, json={**PUBLISH, "revision": 0}).json()["enabled"] is False
        assert owner.post(path, json={"action": "issue", "account": "sam", "hours": 1,
                                     "revision": 1}).status_code == 404
