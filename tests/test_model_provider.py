"""Provider isolation, fail-closed billing and the OpenAI wire contract. No network."""
import hashlib
import json
import time
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.config import ModelSettings
from scout.models import ChatModels, ModelError, ModelResult
from scout.shared import Accounts, SharedConfig

KEY = "nonsecret-test-openai"
SETTINGS = "/api/v1/settings"
URL = "https://scout.test"
HEADERS = {"X-Scout-Request": "1", "Origin": URL}


@pytest.fixture()
def configured(monkeypatch):
    for k, v in {
        "ADZUNA_APP_ID": "id", "ADZUNA_APP_KEY": "jobs", "GEMINI_API_KEY": "google-key",
        "SCOUT_ADZUNA_MODEL_TRANSFER": "1", "SCOUT_ADZUNA_OPENAI_TRANSFER": "1",
        "OPENAI_API_KEY": KEY, "SCOUT_OPENAI_FREE_UNTIL": "2099-01-01T00:00:00Z",
        "SCOUT_OPENAI_FREE_KEY_SHA256": hashlib.sha256(KEY.encode()).hexdigest(),
    }.items():
        monkeypatch.setenv(k, v)


def model(handler):
    return ChatModels(ModelSettings.from_env("openai"), transport=httpx.MockTransport(handler))


def reply(message, reason="stop"):
    return httpx.Response(200, json={
        "choices": [{"finish_reason": reason, "message": message}],
        "usage": {"prompt_tokens": 25, "completion_tokens": 12},
    })


@pytest.mark.parametrize(("operation", "payload"), [
    ("intake", {"scope": None, "questions": ["Which city?"]}),
    ("extract", {"records": [{"posting_id": "a", "relevant": True}]}),
    ("translate_question", {"question": "Pay in Pune?"}),
    ("answer_brief", {"finding_ids": [], "insufficient_evidence": True}),
    ("narrate", {"finding_ids": ["observed_postings"], "emphasis": "market"}),
])
def test_structured_openai(configured, operation, payload):
    def validate(node):
        if "properties" in node:
            assert not node["additionalProperties"]
            assert set(node["required"]) == set(node["properties"])
            for sub in node["properties"].values():
                validate(sub)
        if "items" in node:
            validate(node["items"])
        for sub in node.get("anyOf", []):
            validate(sub)

    def handle(request):
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer " + KEY
        assert "x-goog-api-key" not in request.headers and KEY.encode() not in request.content
        body = json.loads(request.content)
        assert body["store"] is False and body["model"] == "gpt-4.1-mini"
        schema = body["response_format"]["json_schema"]
        assert schema["strict"]
        validate(schema["schema"])
        return reply({"content": json.dumps(payload)})

    result = getattr(model(handle), operation)({"question": "Pune?"})
    assert set(payload) <= result.payload.keys()
    assert (result.input_tokens, result.output_tokens) == (25, 12)


def test_openai_native_tool(configured):
    args = {"country": "in", "title": "Developer", "location": "Pune", "days": 30}

    def handle(request):
        body = json.loads(request.content)
        assert body["tools"][0]["function"]["name"] == "search_jobs"
        assert body["tool_choice"] == "required"
        return reply({"tool_calls": [{"type": "function", "function": {
            "name": "search_jobs", "arguments": json.dumps(args)}}]}, "tool_calls")
    assert model(handle).select({}).payload == [{"name": "search_jobs", "arguments": args}]


@pytest.mark.parametrize("response", [
    reply({"content": "{}"}, "length"), reply({"refusal": "private", "content": "{}"}),
    reply({"content": "[]"}), reply({"content": "bad"}), httpx.Response(429, text="private"),
    httpx.Response(302, headers={"Location": "https://other.invalid"}),
])
def test_no_retries_or_switch_on_provider_failure(configured, response):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        return response

    with pytest.raises(ModelError) as error:
        model(handle).intake({})
    assert "private" not in str(error.value)
    assert calls == ["api.openai.com"]


@pytest.mark.parametrize(("name", "value"), [
    ("OPENAI_API_KEY", "rotated"), ("SCOUT_OPENAI_FREE_KEY_SHA256", ""),
    ("SCOUT_OPENAI_FREE_UNTIL", "2020-01-01T00:00:00Z"), ("SCOUT_OPENAI_FREE_UNTIL", "bad"),
    ("SCOUT_ADZUNA_MODEL_TRANSFER", "0"), ("SCOUT_ADZUNA_OPENAI_TRANSFER", "0"),
])
def test_guards_rechecked_before_each_dispatch(configured, monkeypatch, name, value):
    chat = model(lambda _: pytest.fail("Network forbidden"))
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        ModelSettings.from_env("openai")
    with pytest.raises(ModelError, match="openai_unavailable"):
        chat.select({})


def select(web, provider):
    return web.post(SETTINGS + "/provider", headers=HEADERS, json={"model_provider": provider})


def test_provider_account_isolation_restart_and_lock(tmp_path, configured, monkeypatch):
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    alice, bob = (accounts.issue_key(x) for x in ("alice", "bob"))

    def client():
        return TestClient(create_app(tmp_path, shared=SharedConfig(URL, allow_live=True)), base_url=URL)

    def login(web, key):
        assert web.post("/api/v1/session", headers=HEADERS, json={"access_key": key}).status_code == 200

    with client() as web:
        assert select(web, "openai").status_code == 401
        login(web, alice)
        assert web.get(SETTINGS).json()["model_provider"] == "gemini"
        assert select(web, "unknown").status_code == 422
        assert web.post(SETTINGS + "/provider", json={"model_provider": "openai"}).status_code == 403
        result = select(web, "openai")
        assert result.json()["model_provider"] == "openai" and KEY not in result.text
        assert web.get("/api/v1/discovery").json()["openai"]
        login(web, bob)
        assert web.get(SETTINGS).json()["model_provider"] == "gemini"
    with client() as web:
        login(web, alice)
        assert web.get(SETTINGS).json()["model_provider"] == "openai"
        monkeypatch.delenv("SCOUT_OPENAI_FREE_UNTIL")
        assert select(web, "openai").status_code == 403
        assert not web.get(SETTINGS).json()["live_configured"]
        assert select(web, "gemini").json()["live_configured"]


def test_paused_run_keeps_original_provider(tmp_path, configured, monkeypatch):
    headers = {**HEADERS, "Origin": "https://127.0.0.1"}
    seen = []

    def intake(self, payload):
        seen.append(self.provider)
        return ModelResult({"scope": {"role": "Data Analyst", "location": "Pune", "country": "in"},
                            "questions": []})

    def wait(web, path):
        for _ in range(200):
            view = web.get(path).json()
            if not view["activity"]["active"]:
                return view["run"]
            time.sleep(0.05)
        pytest.fail("Timeout")

    monkeypatch.setattr(ChatModels, "intake", intake)
    path = "/api/v1/live/runs"
    run_id = str(uuid4())
    body = {"request": "Data Analyst, Pune, India", "run_id": run_id, "review_search_plan": True}
    with TestClient(create_app(tmp_path), base_url="https://127.0.0.1") as web:
        assert web.post(SETTINGS + "/provider", headers=headers, json={"model_provider": "openai"}).status_code == 200
        assert web.post(path, headers=headers, json=body).status_code == 202
        paused = wait(web, path + "/" + run_id)
        assert paused["pending_plan"] and seen == ["openai"]
        assert web.post(SETTINGS + "/provider", headers=headers, json={"model_provider": "gemini"}).status_code == 200
        assert web.post(path, headers=headers, json=body).status_code == 202
    with TestClient(create_app(tmp_path), base_url="https://127.0.0.1") as web:
        assert web.app.state.scout.run_provider("live", run_id) == "openai"
        assert web.get(SETTINGS).json()["model_provider"] == "gemini"
        url = path + "/" + run_id
        result = web.post(url + "/plan", headers=headers, json={
            "interrupt_id": paused["interrupt_id"],
            "plan": {"action": "revise_scope", "request": "Data Analyst, Pune, India, 30 days"},
        })
        assert result.status_code == 202
        assert wait(web, url)["pending_plan"]
        assert seen == ["openai", "openai"]


def test_openai_graph_and_export_with_no_paid_requests(configured, monkeypatch, tmp_path):
    from scout.adzuna import Adzuna
    from scout.config import Limits
    from scout.contracts import Posting, ProviderPage
    from scout.runtime import open_runtime
    from scout.sample import write_sample

    def invoke(self, url, headers, body):
        assert url.startswith("https://api.openai.com/") and self.provider == "openai"
        if "tools" in body:
            args = json.loads(body["messages"][1]["content"])["approved_queries"][0]
            return reply({"tool_calls": [{"type": "function", "function": {
                "name": "search_jobs", "arguments": json.dumps(args)}}]}, "tool_calls").json()
        schema = body["response_format"]["json_schema"]["name"]
        result = {
            "Intake": {"scope": {"role": "Data Analyst", "location": "Bengaluru", "country": "in"},
                       "questions": []},
            "ExtractionBatch": {"records": [{"posting_id": "a", "relevant": True}]},
        }[schema]
        return reply({"content": json.dumps(result)}).json()

    def jobs(self, query, page):
        assert query.country == "in" and page == 1
        p = Posting(posting_id="a", source_id="1", title="Data Analyst",
                    locations=["Bengaluru", "India"], description="SQL required.")
        return ProviderPage(postings=[p], returned_rows=1, exhausted=True)

    monkeypatch.setattr(ChatModels, "_post", invoke)
    monkeypatch.setattr(Adzuna, "fetch_page", jobs)
    text = "Data Analyst, Bengaluru"
    with open_runtime(tmp_path, live=True, search=True, assessment=True, model_provider="openai",
                      limits=Limits(target=1)) as app:
        run = app.start(text)
        assert run.status == "complete"
        dest = tmp_path / "verified"
        write_sample(app.store, run.run_id, request=text, journey="clear", expected_fixture=False,
                     directory=dest, recheck_skills=True)
        notes = json.loads((dest / "brief.json").read_bytes())["run_notes"]
        assert notes["versions"]["execution_mode"] == "openai"
        assert "openai" in (dest / "brief.md").read_text(encoding="utf8")
        assert notes["counts"]["model_selections"] == notes["counts"]["model_review_calls_ok"] == 1


def test_manual_staging_is_not_approval(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import configure_openai as setup

    monkeypatch.setattr(setup, "DIRECTORY", tmp_path)
    monkeypatch.setattr(setup, "TARGET", tmp_path / "openai.env")
    key = "sk-fake-key-for-offline-tests-only"
    setup.install(setup.prepare("stage", key))
    assert b"SCOUT_" not in setup.TARGET.read_bytes()
    with pytest.raises(ValueError):
        setup.prepare("enable", key, approved_until=datetime.now(UTC) + timedelta(days=31))
    setup.install(setup.prepare("enable", key, approved_until=datetime.now(UTC) + timedelta(days=1)))
    assert hashlib.sha256(key.encode()).hexdigest() in setup.TARGET.read_text()
    setup.install(setup.prepare("disable"))
    assert key not in setup.TARGET.read_text()
