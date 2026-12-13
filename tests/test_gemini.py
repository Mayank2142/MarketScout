import json

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.config import ModelSettings, Settings
from scout.models import ChatModels, ModelError, ModelResult

MODEL = "gemini-3.5-flash-lite"
ORIGIN = "http://127.0.0.1"
HEADERS = {"X-Scout-Request": "1", "Origin": ORIGIN}


def test_gemini_configuration_only(monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "old-key")
    monkeypatch.setenv("ADZUNA_APP_KEY", "fake")
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    for cls in (ModelSettings, Settings):
        with pytest.raises(ValueError, match="GEMINI_API_KEY"):
            cls.from_env()
    monkeypatch.setenv("GEMINI_API_KEY", " new-key ")
    assert ModelSettings.from_env() == ModelSettings("new-key", MODEL)
    assert Settings.from_env().api_key == "new-key"
    monkeypatch.setenv("GEMINI_MODEL", "gemini-foo/../../other?key=invalid")
    with pytest.raises(ValueError, match="GEMINI_MODEL"):
        Settings.from_env()


def model(handler):
    return ChatModels(ModelSettings("secret-test-key", MODEL), transport=httpx.MockTransport(handler))


def candidate(value, reason="STOP"):
    return httpx.Response(200, json={
        "candidates": [{"finishReason": reason, "content": {"parts": [
            {"thought": True, "text": "hidden"}, {"text": json.dumps(value)},
        ]}}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 15, "thoughtsTokenCount": 3},
    })


@pytest.mark.parametrize(("action", "response"), [
    ("intake", {"scope": {"country": "in", "role": "Engineer", "location": "Delhi"}, "questions": []}),
    ("answer_brief", {"finding_ids": ["observed_postings"], "insufficient_evidence": False}),
    ("narrate", {"finding_ids": ["pay_median"], "emphasis": "pay"}),
    ("extract", {"records": [{"posting_id": "abc", "relevant": True}]}),
    ("translate_question", {"question": "Median pay in Pune?"}),
])
def test_native_gemini_structured_output(action, response):
    def handle(request):
        assert str(request.url) == f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
        assert request.headers["x-goog-api-key"] == "secret-test-key"
        assert b"secret-test-key" not in request.content
        body = json.loads(request.content)
        assert "tools" not in body
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        schema = body["generationConfig"]["responseJsonSchema"]
        assert set(response) <= schema["properties"].keys()
        assert "$ref" not in json.dumps(schema)
        assert json.loads(body["contents"][0]["parts"][0]["text"]) == {"question": "पुणे में वेतन?"}
        return candidate(response)

    question = "पुणे में वेतन?"
    result = getattr(model(handle), action)(question if action == "translate_question" else {"question": question})
    assert result.input_tokens == 10 and result.output_tokens == 18
    assert result.payload.keys() >= response.keys()


@pytest.mark.parametrize("problem", ["timeout", "redirect", "blocked", "truncated", "bad_json", "bad_schema", "429"])
def test_gemini_no_hidden_retry_or_credential_leak(problem, caplog):
    calls = []

    def handle(request):
        calls.append(request)
        if problem == "timeout":
            raise httpx.ReadTimeout("secret-test-key")
        if problem == "redirect":
            return httpx.Response(302, headers={"location": "https://example.org"})
        if problem == "blocked":
            return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
        if problem == "truncated":
            return candidate({"questions": []}, "MAX_TOKENS")
        if problem == "bad_json":
            return httpx.Response(200, text="secret-test-key")
        if problem == "bad_schema":
            return candidate({"unexpected": "secret-test-key"})
        return httpx.Response(429, text="secret-test-key")

    with pytest.raises(ModelError) as exc:
        model(handle).intake({})
    assert len(calls) == 1
    assert "secret-test-key" not in str(exc.value) + caplog.text


def test_partial_extraction_remains_available_for_independent_review():
    rows = {"records": [{"posting_id": "a", "relevant": True}, {"bad": "row"}]}
    assert model(lambda _: candidate(rows)).extract({}).payload == rows


def test_translation_is_explicit_and_sends_only_question(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", MODEL)
    monkeypatch.setattr("scout.brief_questions._MODEL_CALLS_PER_HOUR", 2)

    def fake(self, question):
        calls.append(question)
        return ModelResult({"question": "How many jobs in Pune in 7 days?"})

    monkeypatch.setattr(ChatModels, "translate_question", fake)
    with TestClient(create_app(tmp_path), base_url=ORIGIN) as client:
        def board(source):
            reply = client.post("/api/v1/projects", headers=HEADERS, json={
                "name": "Private project", "notes": "Keep local", "source": source,
            })
            return "/api/v1/projects/" + reply.json()["id"] + "/translate"

        live, fixture = board("live"), board("fixture")
        question = {"question": "पुणे में 7 दिनों में कितनी नौकरियां?"}
        assert client.post(fixture, headers=HEADERS, json=question).status_code == 403
        assert client.post(live, json=question).status_code == 403
        assert client.post(live, headers=HEADERS, json={**question, "role": "x"}).status_code == 422
        assert not calls
        result = client.post(live, headers=HEADERS, json=question)
        assert result.json() == {"question": "How many jobs in Pune in 7 days?"}
        assert "no-store" in result.headers["cache-control"]
        assert calls == [question["question"]]
        assert client.post(live, headers=HEADERS, json={"question": "30 days?"}).status_code == 503
        assert client.post(live, headers=HEADERS, json=question).status_code == 429
        assert len(calls) == 2
