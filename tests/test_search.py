from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from scout.adzuna import Adzuna
from scout.config import Limits
from scout.contracts import ApprovePlan, HiringRequest, Intake, Posting, ProviderPage, SearchQuery
from scout.graph import fixture_intake
from scout.models import ModelResult, search_jobs
from scout.ports import ProviderError
from scout.search import SearchAdapters, fixture_select
from scout.service import RunService


class Provider:
    name = "FixtureJobs"
    countries = frozenset({"us", "in"})

    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def fetch_page(self, query, page):
        self.calls.append((query, page))
        return self.handler(query, page)

    def close(self):
        pass


def ad(posting_id, *, scope="Austin, Texas", url=None, age=3):
    date = (datetime.now(UTC).date() - timedelta(days=age)).isoformat() + "T00:00:00Z"
    return Posting(
        posting_id=posting_id, source_id=posting_id, title="Data Analyst",
        locations=[scope], posted_at=date, url=url,
    )


def page(*rows, exhausted=True, total=None):
    return ProviderPage(
        postings=list(rows), returned_rows=len(rows), total=total, exhausted=exhausted,
    )


def runs(tmp_path, provider, *, selector=fixture_select, limits=None, pause=lambda _: None,
         intake=fixture_intake):
    return RunService(
        tmp_path, intake, countries=frozenset({"us", "in"}), model_version="search-fixture",
        paid_intake=isinstance(provider, Adzuna),  # MockTransport exercises the live provider boundary.
        search_adapters=SearchAdapters(selector, provider, pause=pause), limits=limits,
    )


REQUEST = "Data Analyst, Austin, Texas"


def test_tool_excludes_internal_dispatch_from_model_schema():
    fields = search_jobs.tool_call_schema.model_json_schema()["properties"]
    assert set(fields) == {"country", "title", "location", "days"}


def test_pipeline_checks_short_pages_before_widening_and_deduplicates(tmp_path):
    def handler(query, number):
        assert query.title == "Data Analyst"
        link = "https://www.adzuna.com/details/111"
        if number == 1:
            return page(ad("a", url=link), exhausted=False, total=5)
        return page(
            ad("a", url=link), ad("b", url=link + "?utm_source=fixture"),
            ad("c", scope="Seattle, Washington"), ad("d"), total=5,
        )

    provider = Provider(handler)
    with runs(tmp_path, provider, limits=Limits(target=2)) as service:
        result = service.start(REQUEST)
        assert result.status == "ready_for_analysis"
        assert result.search_stop_reason == "candidate_target"
        assert not result.search_incomplete
        assert not result.brief_available
        assert result.progress_counts["pages"] == 2
        assert result.progress_counts["candidate_ads"] == 2
        assert result.progress_counts["duplicate_source_rows"] == 1
        assert result.progress_counts["duplicate_url_ads"] == 1
        assert result.progress_counts["scope_excluded_ads"] == 1
        assert result.progress_counts["fetched_rows"] == 5
        assert len(provider.calls) == 2


@pytest.mark.parametrize("repair_works", [True, False])
def test_entire_model_selection_is_repaired_or_rejected(tmp_path, repair_works):
    prompts = []

    def select(payload):
        prompts.append(payload)
        good = fixture_select(payload)
        if payload["repair_feedback"] and repair_works:
            return good
        return ModelResult([*good.payload, {
            "name": "search_jobs", "arguments": {
                **payload["approved_queries"][0], "location": "Unapproved city",
            },
        }])

    provider = Provider(lambda *_: page(ad("a")))
    with runs(tmp_path, provider, selector=select, limits=Limits(target=1)) as service:
        result = service.start(REQUEST)
    assert len(prompts) == 2
    assert prompts[1]["repair_feedback"] is not None
    assert result.progress_counts["model_calls"] == 2
    if repair_works:
        assert result.status == "ready_for_analysis"
        assert len(provider.calls) == 1
    else:
        assert result.status == "failed"
        assert result.error_code == "invalid_tool_arguments"
        assert provider.calls == []


@pytest.mark.parametrize("explicit_days,allowed", [(None, {30, 60}), (7, {7})])
def test_broadening_preserves_location_and_explicit_window(tmp_path, explicit_days, allowed):
    def intake(_):
        scope = HiringRequest(role="Data Analyst", country="us", location="Austin, Texas",
                              days=explicit_days)
        return ModelResult(Intake(scope=scope).model_dump(mode="json"))

    provider = Provider(lambda *_: page())
    with runs(tmp_path, provider, intake=intake) as service:
        request = REQUEST + (f", past {explicit_days} days" if explicit_days is not None else "")
        result = service.start(request)
    assert result.status == "ready_for_analysis"
    assert result.search_stop_reason == "approved_scope_exhausted"
    assert not result.search_incomplete
    assert {query.days for query, _ in provider.calls} == allowed
    assert {query.location for query, _ in provider.calls} == {"Austin, Texas"}
    assert {query.country for query, _ in provider.calls} == {"us"}
    assert len({(query.title, query.days, number) for query, number in provider.calls}) == len(
        provider.calls
    )
    assert result.progress_counts["model_calls"] <= 3


def test_a_wider_window_can_admit_a_previously_outdated_ad(tmp_path):
    provider = Provider(lambda *_: page(ad("older", age=45)))
    with runs(tmp_path, provider, limits=Limits(target=1)) as service:
        result = service.start(REQUEST)
        assert result.search_stop_reason == "candidate_target"
        assert result.progress_counts["candidate_ads"] == 1
        assert service.store.postings(result.run_id)[0][1] == "candidate"
    assert provider.calls[-1][0].days == 60


def test_reviewed_plan_limits_every_expansion(tmp_path):
    provider = Provider(lambda *_: page())
    with runs(tmp_path, provider) as service:
        waiting = service.start(REQUEST, review_search_plan=True)
        assert provider.calls == []
        outcome = service.review_plan(waiting.run_id, waiting.interrupt_id, ApprovePlan(
            action="approve", target_ads=3, alternate_titles=["Analytics Analyst"],
            allow_window_expansion=False,
        ))
        assert outcome.search_stop_reason == "approved_scope_exhausted"
    assert [(query.title, query.days, query.location, number) for query, number in provider.calls] == [
        ("Data Analyst", 30, "Austin, Texas", 1),
        ("Analytics Analyst", 30, "Austin, Texas", 1),
    ]


def test_repeated_page_stops_variant_and_does_not_establish_zero(tmp_path):
    provider = Provider(lambda *_: page(ad("other", scope="Seattle"), exhausted=False, total=2))
    with runs(tmp_path, provider, limits=Limits(target=2)) as service:
        result = service.start(REQUEST)
    assert result.status == "failed"
    assert result.error_code == "search_coverage_incomplete"
    assert result.search_incomplete
    assert all(number <= 2 for _, number in provider.calls)
    assert result.progress_counts["candidate_ads"] == 0


@pytest.mark.parametrize("second_total", [3, 4])
def test_overlapping_pages_keep_searching_past_the_raw_row_count(tmp_path, second_total):
    responses = [
        page(ad("a", scope="Seattle"), ad("b", scope="Seattle"), exhausted=False, total=4),
        page(ad("b", scope="Seattle"), ad("c", scope="Seattle"), exhausted=False, total=second_total),
        page(ad("d"), total=4),
    ]
    provider = Provider(lambda _query, number: responses[number - 1])
    with runs(tmp_path, provider, limits=Limits(target=1)) as service:
        result = service.start(REQUEST)
    assert result.search_stop_reason == "candidate_target"
    assert result.progress_counts["candidate_ads"] == 1
    assert result.progress_counts["duplicate_source_rows"] == 1
    assert [(query.title, number) for query, number in provider.calls] == [
        ("Data Analyst", 1), ("Data Analyst", 2), ("Data Analyst", 3),
    ]


def test_empty_page_with_unseen_provider_total_is_incomplete(tmp_path):
    provider = Provider(lambda *_: page(total=5))
    with runs(tmp_path, provider) as service:
        result = service.start(REQUEST)
    assert result.status == "failed"
    assert result.error_code == "search_coverage_incomplete"
    assert result.search_incomplete
    assert result.progress_counts["candidate_ads"] == 0


def test_rate_limit_retry_respects_delay_and_records_physical_attempts(tmp_path):
    pauses = []
    outcomes = iter([ProviderError("jobs_rate_limited", transient=True, retry_after=2), page(ad("a"))])

    def handler(*_):
        result = next(outcomes)
        if isinstance(result, ProviderError):
            raise result
        return result

    provider = Provider(handler)
    with runs(tmp_path, provider, pause=pauses.append, limits=Limits(target=1)) as service:
        result = service.start(REQUEST)
    assert pauses == [2]
    assert result.progress_counts["jobs_calls"] == 2
    assert result.status == "ready_for_analysis"
    assert result.progress_counts["pages"] == 1


def test_large_http_retry_after_declines_retry_without_overflow(tmp_path):
    attempts = []

    def response(request):
        attempts.append(request)
        return httpx.Response(429, headers={"Retry-After": "9" * 400})

    provider = Adzuna("id", "key", frozenset({"us"}), transport=httpx.MockTransport(response))
    delays = []
    try:
        with runs(tmp_path, provider, pause=delays.append) as service:
            result = service.start(REQUEST)
    finally:
        provider.close()
    assert result.status == "failed"
    assert result.error_code == "jobs_rate_limited"
    assert result.progress_counts["jobs_calls"] == len(attempts) == 1
    assert delays == []


@pytest.mark.parametrize(("first", "expected"), [
    (page(), "failed"),
    (page(ad("a"), exhausted=False), "ready_for_analysis"),
])
def test_provider_failure_leaves_partial_candidates_only_if_available(tmp_path, first, expected):
    outcomes = iter([first, ProviderError("jobs_rate_limited", transient=True, retry_after=600)])

    def handler(*_):
        value = next(outcomes)
        if isinstance(value, ProviderError):
            raise value
        return value

    provider = Provider(handler)
    with runs(tmp_path, provider, limits=Limits(target=2)) as service:
        result = service.start(REQUEST)
    assert result.status == expected
    assert result.search_stop_reason == "jobs_rate_limited"
    assert result.search_incomplete
    assert len(provider.calls) == 2


def test_jobs_cap_and_model_cap_surface_incomplete_coverage(tmp_path):
    provider = Provider(lambda *_: page(ad("a"), exhausted=False))
    with runs(tmp_path / "jobs", provider, limits=Limits(target=2, jobs_calls=1)) as service:
        result = service.start(REQUEST)
        assert result.search_stop_reason == "jobs_budget_exhausted"
        assert result.search_incomplete
        assert result.progress_counts["candidate_ads"] == 1
        assert result.progress_counts["jobs_calls"] == 1
    provider.calls.clear()
    with runs(tmp_path / "model", provider, limits=Limits(model_calls=1)) as service:
        result = service.start(REQUEST)
        assert result.search_stop_reason == "analysis_budget_unavailable"
        assert result.status == "failed"
        assert provider.calls == []


def test_process_recovery_after_page_commit_does_not_repeat_provider_call(tmp_path, monkeypatch):
    provider = Provider(lambda *_: page(ad("a")))
    run_id = str(uuid4())
    with runs(tmp_path, provider, limits=Limits(target=1)) as service:
        save_page = service.store.save_page

        def commit_then_fail(*args, **kwargs):
            save_page(*args, **kwargs)
            raise RuntimeError("simulated interruption after commit")

        monkeypatch.setattr(service.store, "save_page", commit_then_fail)
        with pytest.raises(RuntimeError, match="after commit"):
            service.start(REQUEST, run_id=run_id)
    with runs(tmp_path, provider, limits=Limits(target=1)) as reopened:
        result = reopened.recover(run_id)
    assert result.status == "ready_for_analysis"
    assert result.progress_counts["jobs_calls"] == 1
    assert result.progress_counts["model_calls"] == 1
    assert result.progress_counts["candidate_ads"] == 1
    assert len(provider.calls) == 1


def test_adapter_does_not_assume_short_pages_have_requested_size():
    def response(_):
        return httpx.Response(200, json={
            "count": 12, "results": [{"id": 1, "title": "Data Analyst"}]
        })

    adapter = Adzuna("id", "key", frozenset({"us"}), page_size=50, transport=httpx.MockTransport(response))
    try:
        result = adapter.fetch_page(
            SearchQuery(country="us", title="Data Analyst", location="Austin", days=30), 2,
        )
    finally:
        adapter.close()
    assert result.total == 12
    assert not result.exhausted


def test_adapter_does_not_treat_repeated_rows_as_exhaustion():
    row = {"id": 1, "title": "Data Analyst"}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={
        "count": 2, "results": [row, row],
    }))
    adapter = Adzuna("id", "key", frozenset({"us"}), transport=transport)
    try:
        result = adapter.fetch_page(
            SearchQuery(country="us", title="Data Analyst", location="Austin", days=30), 1,
        )
    finally:
        adapter.close()
    assert result.returned_rows == 2
    assert not result.exhausted


def test_bound_tool_dispatches_through_http_adapter_and_saves_receipt(tmp_path):
    requests = []

    def response(request):
        requests.append(request)
        assert request.url.scheme == "https"
        assert request.url.path == "/v1/api/jobs/us/search/1"
        assert request.url.params["what"] == "Data Analyst"
        assert request.url.params["where"] == "Austin, Texas"
        assert request.url.params["max_days_old"] == "30"
        return httpx.Response(200, json={
            "count": 1, "results": [{
                "id": "123", "title": "Data Analyst",
                "location": {"area": ["US", "Texas", "Austin"]},
            }],
        })

    adapter = Adzuna("id", "key", frozenset({"us"}), transport=httpx.MockTransport(response))
    try:
        with runs(tmp_path, adapter, limits=Limits(target=1)) as service:
            result = service.start(REQUEST)
            receipt, = service.store.pages(result.run_id)
    finally:
        adapter.close()
    assert result.search_stop_reason == "candidate_target"
    assert receipt["posting_ids"] == ["adzuna:us:123"]
    assert len(requests) == 1
