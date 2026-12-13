import json
import logging
import sqlite3

import httpx
import pytest

from scout.adzuna import Adzuna
from scout.config import Settings
from scout.contracts import Extraction, Posting, ProviderPage, SearchQuery
from scout.evidence import EvidenceStore, IncompatibleEvidenceSchema
from scout.models import ChatModels
from scout.ports import ProviderError
from scout.probe import inspect_capabilities


def test_manifest_and_layout_survive_reopen(tmp_path):
    path = tmp_path / "evidence.db"
    store = EvidenceStore(path)
    manifest = {"provider": "Adzuna", "model": "fixture", "formula_version": "v1"}
    store.start("run", manifest)
    cutoff = store.freeze_cutoff("run")

    reopened = EvidenceStore(path)
    assert reopened.manifest("run") == manifest
    assert reopened.freeze_cutoff("run") == cutoff


def test_legacy_version_one_is_preserved(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    try:
        db.executescript(
            "CREATE TABLE outbound_calls (call_key TEXT);"
            "INSERT INTO outbound_calls VALUES ('saved'); PRAGMA user_version=1;"
        )
        with pytest.raises(IncompatibleEvidenceSchema):
            EvidenceStore(path)
        assert db.execute("SELECT call_key FROM outbound_calls").fetchone() == ("saved",)
    finally:
        db.close()


def test_unfinished_calls_count_and_saved_page_replays(tmp_path):
    store = EvidenceStore(tmp_path / "evidence.db")
    store.start("run", {"provider": "fixture"})
    assert store.begin_call("run", "jobs:q:1:0", "jobs", 2)
    assert not store.begin_call("run", "jobs:q:1:0", "jobs", 2)
    assert store.begin_call("run", "jobs:q:1:1", "jobs", 2)
    assert not store.begin_call("run", "jobs:q:1:2", "jobs", 2)

    first = Posting(posting_id="stable", source_id="one", title="Data Analyst")
    repeat = Posting(posting_id="alternate", source_id="one", title="Data Analyst")
    result = ProviderPage(postings=[first, repeat], returned_rows=2)
    receipt = store.save_page("run", "fixture", "q", 1, "jobs:q:1:1", result, {})
    assert receipt["posting_ids"] == ["stable"]
    assert receipt["repeated_source_ids"] == 1

    reopened = EvidenceStore(store.path)
    assert reopened.save_page("run", "fixture", "q", 1, "jobs:q:1:1", result, {}) == receipt
    assert reopened.usage("run") == {"jobs_calls": 2, "model_calls": 0, "unfinished_calls": 1}
    row = (first.posting_id, Extraction(posting_id="stable", relevant=True), "accepted", None)
    reopened.save_analysis("run", [row])
    reopened.save_analysis("run", [row])
    assert [posting.posting_id for posting, _ in reopened.accepted("run")] == ["stable"]


def test_jobs_page_rolls_back_when_insert_fails(tmp_path):
    store = EvidenceStore(tmp_path / "evidence.db")
    store.start("run", {})
    assert store.begin_call("run", "jobs:q:0", "jobs", 1)
    result = ProviderPage(
        postings=[Posting(posting_id="id", source_id="one", title="Role")], returned_rows=1
    )
    with pytest.raises(sqlite3.IntegrityError):
        store.save_page("run", "fixture", "q", 0, "jobs:q:0", result, {})
    assert store.postings("run") == []
    assert store.usage("run")["unfinished_calls"] == 1


def test_mocked_capability_probe_validates_tools_and_redacts_response(caplog):
    query = SearchQuery(country="us", title="Data Analyst", location="Austin, Texas", days=30)
    settings = Settings("fake-model-key", "gemini-3.5-flash-lite", "sentinel-id", "sentinel-secret",
                        frozenset({"us"}))

    def gemini(request):
        body = json.loads(request.content)
        assert body["tools"][0]["functionDeclarations"][0]["name"] == "search_jobs"
        assert body["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"
        call = {"name": "search_jobs", "args": query.model_dump()}
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"functionCall": call}]},
        }]})

    model = ChatModels(settings, transport=httpx.MockTransport(gemini))

    def handle(request):
        assert request.url.host == "api.adzuna.com"
        assert request.url.params["app_key"] == "sentinel-secret"
        return httpx.Response(200, json={"count": 1, "results": [{
            "id": "71", "title": "Private fixture title", "description": "SQL",
            "location": {"display_name": "Austin"}, "salary_min": 55000,
            "salary_is_predicted": "0",
        }]})

    provider = Adzuna("sentinel-id", "sentinel-secret", frozenset({"us"}),
                      transport=httpx.MockTransport(handle))
    try:
        with caplog.at_level(logging.INFO, logger="httpx"):
            report = inspect_capabilities(provider, model, query)
    finally:
        provider.close()

    assert report["model_tool_binding"]["status"] == "ok"
    assert report["jobs_api"]["coverage"]["prediction_flag"] == 1
    assert report["jobs_api"]["coverage"]["pay_period"] == 0
    assert "sentinel" not in caplog.text
    assert "sentinel" not in json.dumps(report)
    assert "Private fixture title" not in json.dumps(report)


@pytest.mark.parametrize(("status", "code"), [
    (401, "jobs_credentials"), (429, "jobs_rate_limited"), (503, "jobs_unavailable")
])
def test_adzuna_failure_is_safe(status, code, caplog):
    provider = Adzuna(
        "sentinel-id", "sentinel-secret", frozenset({"us"}),
        transport=httpx.MockTransport(lambda _: httpx.Response(status, text="ignored")),
    )
    query = SearchQuery(country="us", title="Analyst", location="Austin", days=30)
    try:
        with caplog.at_level(logging.INFO, logger="httpx"), pytest.raises(ProviderError) as error:
            provider.fetch_page(query, 1)
    finally:
        provider.close()
    assert str(error.value) == code
    assert "sentinel" not in caplog.text
