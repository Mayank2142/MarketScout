import json
from datetime import UTC, datetime, timedelta
from threading import Event, Lock
from uuid import uuid4

import pytest

from scout import cli
from scout.adzuna import Adzuna
from scout.analysis import review_batches
from scout.compare import compare_briefs
from scout.config import Limits, Settings
from scout.contracts import (
    ApprovePlan,
    EditPlanScope,
    HiringRequest,
    MarketBrief,
    Posting,
    ProviderPage,
)
from scout.evidence import EvidenceStore
from scout.graph import fixture_intake
from scout.grounding import exclude_reason, parse_date
from scout.metrics import analyse_market
from scout.models import ModelError, ModelResult
from scout.ports import ProviderError
from scout.render import escape_markdown, write_export
from scout.search import SearchAdapters, fixture_select
from scout.service import RunService, ServiceError
from scout.shared import Accounts, SharedConfig

REQUEST = "Data Analyst, Austin, Texas"
SCOPE = HiringRequest(role="Data Analyst", location="Austin, Texas", country="us")


class Jobs:
    name = "FixtureJobs"

    def __init__(self, handler):
        self.handler = handler
        self.calls = []
        self.countries = frozenset({"us", "in"})

    def fetch_page(self, query, number):
        self.calls.append((query, number))
        return self.handler(query, number)

    def close(self):
        pass


def ad(index, *, title="Data Analyst", snippet="Required SQL and Python.", **kwargs):
    if isinstance(index, int):
        index = f"{index:03}"
    return Posting(
        posting_id=index, source_id=index, title=title, description=snippet,
        locations=["Austin, Texas"],
        posted_at=(datetime.now(UTC) - timedelta(days=3)).isoformat(),
        **kwargs,
    )


def page(*rows, exhausted=True, total=None):
    return ProviderPage(
        postings=list(rows), returned_rows=len(rows), exhausted=exhausted, total=total,
    )


def accept_review(payload):
    return ModelResult({"records": [
        {"posting_id": row["posting_id"], "relevant": row["title"] == "Data Analyst"}
        for row in payload["postings"]
    ]})


def run_service(tmp_path, provider, *, review=accept_review, limits=None, intake=fixture_intake,
                selector=fixture_select, **options):
    return RunService(
        tmp_path, intake, countries=provider.countries, model_version="phase4-test",
        search_adapters=SearchAdapters(selector, provider, pause=lambda _: None),
        analysis_adapter=review, limits=limits, **options,
    )


@pytest.mark.parametrize("budget", [3, 5])
def test_subset_selection_finishes_the_current_round_or_reports_missing_coverage(tmp_path, budget):
    def select(payload):
        return ModelResult(fixture_select(payload).payload[:1])

    def handler(query, _):
        return page(ad("alternate")) if query.title == "Analytics Analyst" else page()

    provider = Jobs(handler)
    with run_service(tmp_path, provider, selector=select, limits=Limits(target=2, jobs_calls=budget)) as service:
        pause = service.start(REQUEST, review_search_plan=True)
        assert not provider.calls
        run = service.review_plan(pause.run_id, pause.interrupt_id, ApprovePlan(action="approve"))
        brief = service.brief(run.run_id)
        notes = brief.run_notes
        assert notes.accepted_ads == 1 and notes.counts["approved_queries"] == 5
        assert notes.counts["retrieved_queries"] == notes.counts["exhausted_queries"] == budget
        assert len(provider.calls) == budget
        assert [q.days for q, _ in provider.calls] == [30, 30, 30, 60, 60][:budget]
        assert f"{budget} of 5 retrieved" in service.export(run.run_id, "md")
        if budget == 3:
            assert brief.status == "partial" and notes.search_stop_reason == "jobs_budget_exhausted"
            assert compare_briefs(brief, brief).blockers
        else:
            assert brief.status == "complete" and notes.search_stop_reason == "approved_scope_exhausted"
            assert notes.search_coverage.expansion_rounds == 2
            assert compare_briefs(brief, brief).blockers == ["Select two distinct saved searches"]


def test_provider_county_name_cannot_supply_a_city_match(tmp_path):
    def posting(city, county):
        return Adzuna._parse({
            "id": city, "title": "Data Analyst",
            "location": {"area": ["United States", "Texas", county, city],
                         "display_name": f"{city}, {county}"},
        }, "us")

    austin = posting("Austin", "Travis County")
    bellville = posting("Bellville", "Austin County")
    statewide = SCOPE.model_copy(update={"location": "Texas"})
    assert exclude_reason(bellville, statewide, datetime.now(UTC), 30) is None
    with run_service(tmp_path, Jobs(lambda *_: page(austin, bellville))) as service:
        brief = service.brief(service.start(REQUEST).run_id)
        assert brief.insights[0].posting_ids == [austin.posting_id]
        assert brief.run_notes.counts["location_mismatch"] == 1


@pytest.mark.parametrize("base", [False, True])
def test_training_budget_is_excluded_before_pay_aggregation_and_export(tmp_path, base):
    text = "Benefits include a training budget worth USD 6,000 per year."
    if base:
        text = "Base salary is USD 90,000 per year. " + text
    rows = [ad(i, snippet=text, employer=f"Employer {i}") for i in range(15)]
    with run_service(tmp_path, Jobs(lambda *_: page(*rows)), limits=Limits(target=15)) as service:
        run = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(run.run_id, "json"))
        markdown = service.export(run.run_id, "md")
        assert report.run_notes.counts["disclosed_pay_ads"] == (15 if base else 0)
        assert report.pay_benchmark.status == ("supported" if base else "insufficient")
        assert "USD 6,000" not in markdown
        assert ("USD 90,000" in markdown) == base
        for item in report.insights:
            if item.id in {"pay_q1", "pay_median", "pay_q3"}:
                assert item.value == (90_000 if base else None)


def test_target_is_checked_after_review_and_same_variant_continues(tmp_path):
    def provider_handler(_, number):
        if number == 1:
            return page(ad("a", title="Store Manager"), ad("b", title="Project Manager"),
                        exhausted=False)
        return page(ad("c"), ad("d"))

    provider = Jobs(provider_handler)
    with run_service(tmp_path, provider, limits=Limits(target=2)) as service:
        snapshot = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(snapshot.run_id, "json"))
        assert report.run_notes.counts["relevance_excluded"] == 2
        assert report.run_notes.counts["reviewed"] == 4
        assert report.insights[0].posting_ids == ["c", "d"]
    assert snapshot.status == "complete"
    assert snapshot.search_stop_reason == "accepted_target"
    assert [number for _, number in provider.calls] == [1, 2]
    assert {query.title for query, _ in provider.calls} == {"Data Analyst"}


@pytest.mark.parametrize(("mode", "title", "snippet", "reason"), [
    ("remote", "Data Analyst", "This is a 100% remote position.", None),
    ("onsite", "Data Analyst", "This is an office-based role.", None),
    ("hybrid", "Data Analyst", "Hybrid schedule. Work from home on Fridays.", None),
    ("remote", "Data Analyst", "This is not a remote position.", "work_mode_mismatch"),
    ("remote", "Data Analyst", "Hybrid schedule. Work from home on Fridays.", "work_mode_mismatch"),
    ("remote", "Data Analyst (Non-Remote)", "", "work_mode_mismatch"),
    ("remote", "Remote Data Analyst", "Remote work isn’t available.", "work_mode_unverified"),
    ("remote", "Remote Data Analyst", ("You must work on-site five days a week. "
     "Remote work is available only during onboarding."), "work_mode_unverified"),
    ("remote", "Remote Data Analyst", "Remote work only during onboarding.", "work_mode_unverified"),
    ("remote", "Data Analyst", "Work from home may be available.", "work_mode_unverified"),
    ("remote", "Remote Sensing Analyst", "", "work_mode_unverified"),
    ("remote", "Data Analyst", "", "work_mode_unverified"),
    ("remote", "Data Analyst", "Fully remote role. On-site only.", "work_mode_unverified"),
    ("remote", "Data Analyst", "Remote within Texas only.", None),
    ("remote", "Data Analyst", "Remote within California only.", "work_mode_region_unverified"),
])
def test_work_mode_requires_grounded_arrangement_and_eligibility(mode, title, snippet, reason):
    posting = ad("mode", title=title, snippet=snippet)
    assert exclude_reason(posting, SCOPE.model_copy(update={"work_mode": mode}), datetime.now(UTC), 30) == reason


def test_remote_brief_uses_only_verified_relevant_advertisements(tmp_path):
    remote = [ad(i, snippet=f"Fully remote. SQL is required. Salary: USD {amount:,} per year.")
              for i, amount in enumerate(range(60_000, 110_000, 10_000))]
    on_site = ad("onsite", snippet="This is not a remote position. Kubernetes is required. USD 400,000 yearly.")
    hybrid = ad("hybrid", snippet="Hybrid schedule. Work from home on Fridays. Kubernetes is required.")
    unknown = ad("unknown", snippet="Kubernetes is required.")
    provider = Jobs(lambda *_: page(*remote, on_site, hybrid, unknown))
    with run_service(
        tmp_path, provider, limits=Limits(target=5),
        intake=lambda _: ModelResult({"scope": SCOPE.model_copy(update={"work_mode": "remote"}).model_dump()}),
    ) as service:
        result = service.start("Remote Data Analyst, Austin, Texas")
        brief = service.brief(result.run_id)
        ids = [row.posting_id for row in remote]
        findings = {item.id: item for item in brief.insights}
        assert findings["observed_postings"].posting_ids == ids
        assert findings["pay_median"].posting_ids == ids and findings["pay_median"].value == 80_000
        assert any("SQL" in item.statement for item in brief.insights)
        assert not any("Kubernetes" in item.statement for item in brief.insights)
        notes = brief.run_notes
        assert notes.counts["work_mode_mismatch"] == 2 and notes.counts["work_mode_unverified"] == 1
        assert any("unverified arrangement" in text for text in notes.limitations)


def test_plan_location_edit_pins_filters_during_a_new_clarification(tmp_path):
    initial = SCOPE.model_copy(update={"work_mode": "remote", "seniority": "senior", "days": 14, "currency": "USD"})
    observed = ad("remote", title="Senior Data Analyst (Remote)").model_copy(update={"locations": ["Denver, Colorado"]})
    provider = Jobs(lambda *_: page(observed))

    def intake(payload):
        if "Denver" not in payload["request"]:
            return ModelResult({"scope": initial.model_dump()})
        if not payload["exchanges"]:
            return ModelResult({"questions": ["Which state should the Denver search cover?"]})
        return ModelResult({"scope": {
            "role": "Data Analyst", "location": "Denver, Colorado", "country": "us", "currency": "CAD",
        }})

    def review(payload):
        return ModelResult({"records": [{"posting_id": payload["postings"][0]["posting_id"], "relevant": True}]})

    with run_service(tmp_path, provider, intake=intake, review=review, limits=Limits(target=1)) as service:
        first = service.start("Senior " + REQUEST + ", remote, past 14 days, USD",
                              review_search_plan=True, preferred_currency="GBP")
        pending = service.review_plan(
            first.run_id, first.interrupt_id, EditPlanScope(action="edit_scope", location="Denver"),
        )
        assert pending.pending_questions and pending.pending_plan is None
        ready = service.resume(
            pending.run_id, pending.interrupt_id, {pending.pending_questions[0].id: "Colorado"},
        )
        expected = initial.model_copy(update={"location": "Denver, Colorado"})
        assert ready.pending_plan.scope == expected
        assert ready.pending_plan.initial_days == 14
        assert ready.interrupt_id != first.interrupt_id and not provider.calls
        approval = ApprovePlan(action="approve")
        with pytest.raises(ServiceError, match="stale_interrupt"):
            service.review_plan(first.run_id, first.interrupt_id, approval)
        result = service.review_plan(ready.run_id, ready.interrupt_id, approval)
        assert result.run_id == first.run_id and result.brief_available
        notes = service.brief(result.run_id).run_notes
        assert notes.currency_source == "request"
        assert len(notes.scope_revisions) == 1
        assert notes.scope_revisions[0].before == initial and notes.scope_revisions[0].after == expected
        assert notes.scope_revisions[0].after_clarifications == 1
    assert len(provider.calls) == 1 and provider.calls[0][0].days == 14


def test_review_repairs_only_unresolved_ids_and_rejects_unfounded_claims(tmp_path):
    calls = []

    def review(payload):
        ids = [row["posting_id"] for row in payload["postings"]]
        calls.append(ids)
        if payload["repair_missing_or_invalid"]:
            return ModelResult({"records": [{"posting_id": "b", "relevant": True}]})
        return ModelResult({"records": [
            {
                "posting_id": "a", "relevant": True,
                "skills": [{"label": "Java", "quote": "Java"}],
                "pay_quote": "Salary: $5,000,000 per year",
            },
            {"posting_id": "b", "relevant": True},
            {"posting_id": "b", "relevant": False},
            {"posting_id": "unknown", "relevant": True},
        ]})

    provider = Jobs(lambda *_: page(
        ad("a", snippet="JavaScript. Salary: $40,000–$60,000 per year."),
        ad("b"), ad("c"),
    ))
    with run_service(tmp_path, provider, review=review, limits=Limits(target=2)) as service:
        snapshot = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(snapshot.run_id, "json"))
        assert snapshot.status == "partial"
        assert report.run_notes.counts["unreviewed"] == 1
        assert report.run_notes.counts["accepted"] == 2
        assert {posting.posting_id for posting, _ in service.store.accepted(snapshot.run_id)} == {
            "a", "b",
        }
        # Posting b explicitly requires both skills. The invented Java claim remains excluded.
        assert report.recommendations.skills == ["Python", "SQL"]
        assert any("JavaScript was mentioned" in item.statement for item in report.insights)
        median = next(item for item in report.insights if item.id == "pay_median")
        assert median.value is None and "Insufficient sample" in median.statement
        internal = next(item for item in service.brief(snapshot.run_id).insights if item.id == "pay_median")
        assert internal.value == 50_000
        assert median.posting_ids == ["a"]
        trace = service.evidence(snapshot.run_id, "pay_median")
        assert trace["finding"]["value"] is None
        assert trace["postings"][0]["pay"]["annual_midpoint"] == internal.value
    assert calls == [["a", "b", "c"], ["b", "c"]]


def test_201_postings_use_multiple_batches_and_match_canonical_calculation(tmp_path):
    calls = []

    def review(payload):
        calls.append(len(payload["postings"]))
        return accept_review(payload)

    def handler(_, number):
        start = (number - 1) * 50
        rows = [
            ad(
                index, employer=f"Employer {index % 16}", salary_min=50_000 + index * 100,
                salary_max=50_000 + index * 100, salary_period="annual",
                salary_currency="USD", salary_predicted=False,
            )
            for index in range(start, min(start + 50, 201))
        ]
        return page(*rows, total=201, exhausted=number >= 5)

    reports = []
    for workers in (1, 2):
        calls.clear()
        with run_service(
            tmp_path / str(workers), Jobs(handler), review=review, review_workers=workers,
            limits=Limits(target=201, pages_per_variant=5, batch_size=25),
        ) as service:
            snapshot = service.start(REQUEST)
            report = MarketBrief.model_validate_json(service.export(snapshot.run_id, "json"))
            assert report.run_notes.accepted_ads == 201
            assert report.run_notes.analysed_ads == 201
            assert report.run_notes.retrieved_pages == 5
            evaluated = analyse_market(
                report.scope, list(reversed(service.store.accepted(snapshot.run_id))),
                at=parse_date(report.run_notes.as_of_utc), window_days=30, incomplete=False,
            )
            assert all(item.reference and item.reference.run_id == snapshot.run_id for item in report.insights)
            # Separate runs have distinct reference identities, even with identical evidence.
            findings = [item.model_copy(update={"reference": None}) for item in report.insights]
            assert evaluated.findings == findings
            assert evaluated.recommendations == report.recommendations
            assert evaluated.outlook == service.brief(snapshot.run_id).hiring_outlook
            assert report.hiring_outlook.qualification == f"{evaluated.outlook.confidence} confidence"
            reports.append((findings, report.recommendations, report.run_notes.usage))
        assert calls == [25] * 8 + [1]
    assert reports[0] == reports[1]


def test_parallel_review_recovers_one_failed_batch_without_repeating_the_other(tmp_path, monkeypatch):
    calls = []
    lock, committed = Lock(), Event()
    finish_call = EvidenceStore.finish_call

    def observe_receipt(store, run_id, key, outcome, receipt):
        finish_call(store, run_id, key, outcome, receipt)
        if [record["posting_id"] for record in receipt.get("records", [])] == ["b"]:
            committed.set()

    monkeypatch.setattr(EvidenceStore, "finish_call", observe_receipt)

    def review(payload):
        ident = payload["postings"][0]["posting_id"]
        with lock:
            calls.append(ident)
            first = calls.count(ident) == 1
        if ident == "a" and first:
            assert committed.wait(5), "The two batches should overlap."
            raise RuntimeError("test interruption")
        return accept_review(payload)

    provider = Jobs(lambda *_: page(ad("a"), ad("b")))
    limits = Limits(target=2, batch_size=1)
    run_id = str(uuid4())
    with (run_service(tmp_path, provider, review=review, limits=limits) as service,
          pytest.raises(RuntimeError, match="test interruption")):
        service.start(REQUEST, run_id=run_id)
    with run_service(tmp_path, provider, review=review, limits=limits) as restarted:
        recovered = restarted.recover(run_id)
        assert recovered.brief_available
        assert restarted.brief(run_id).insights[0].posting_ids == ["a", "b"]
    assert calls.count("a") == 2
    assert calls.count("b") == 1
    assert len(provider.calls) == 1


def test_parallel_review_respects_workspace_call_cap(tmp_path):
    config = SharedConfig("https://scout.test", model_calls_per_day=2)
    accounts = Accounts(tmp_path / "accounts.db")
    recorded = []

    def review(payload):
        recorded.append(payload["postings"][0]["posting_id"])
        return accept_review(payload)

    with run_service(
        tmp_path / "run", Jobs(lambda *_: page(ad("a"), ad("b"))), review=review,
        limits=Limits(target=2, batch_size=1),
        reserve_outbound=lambda kind: accounts.reserve_provider_call(kind, config),
    ) as service:
        result = service.start(REQUEST)
        assert result.status == "partial"
        assert service.store.usage(result.run_id)["model_calls"] == 2
        assert service.brief(result.run_id).run_notes.accepted_ads == 1
        assert len(recorded) == 1


def test_review_batch_respects_payload_allowance():
    postings = [ad(str(i), snippet="á" * 1000) for i in range(10)]
    limits = Limits(batch_chars=2600)
    batches, oversized = review_batches(postings, SCOPE, limits)
    assert not oversized
    assert sum(len(batch) for batch in batches) == len(postings)
    assert all(
        len(json.dumps({
            "scope": SCOPE.model_dump(mode="json"),
            "postings": [item.input_fields for item in batch], "repair_missing_or_invalid": False,
        }, ensure_ascii=True)) <= limits.batch_chars
        for batch in batches
    )
    assert len(batches) > 1
    assert review_batches(postings, SCOPE, Limits(batch_chars=15)) == (
        [], [posting.posting_id for posting in postings],
    )


def test_empty_results_get_zero_but_failed_review_cannot(tmp_path):
    empty = Jobs(lambda *_: page())
    with run_service(tmp_path / "empty", empty) as service:
        snapshot = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(snapshot.run_id, "json"))
        assert snapshot.status == "complete"
        assert report.insights[0].value == 0
        assert not report.hiring_outlook.assessed
        assert report.hiring_outlook.label == "Competitive"
        assert report.run_notes.search_coverage.shortfall.startswith("The search found 0 of 50")

    def broken_review(_):
        raise ModelError("synthetic failure")

    with run_service(tmp_path / "failed", Jobs(lambda *_: page(ad("a"))),
                     review=broken_review) as service:
        snapshot = service.start(REQUEST)
        assert snapshot.status == "failed"
        assert snapshot.error_code == "analysis_incomplete"
        assert not snapshot.brief_available
        with pytest.raises(ServiceError, match="brief_not_available"):
            service.export(snapshot.run_id, "md")


def test_budget_exhaustion_retains_a_partial_report(tmp_path):
    def missing(payload):
        return ModelResult({"records": [
            {"posting_id": payload["postings"][0]["posting_id"], "relevant": True}
        ]})

    provider = Jobs(lambda *_: page(ad("a"), ad("b"), exhausted=False))
    with run_service(
        tmp_path, provider, review=missing, limits=Limits(target=2, model_calls=2),
    ) as service:
        snapshot = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(snapshot.run_id, "json"))
        assert snapshot.status == "partial"
        assert snapshot.search_stop_reason == "analysis_budget_unavailable"
        assert report.run_notes.accepted_ads == 1
        assert report.run_notes.counts["unreviewed"] == 1
        assert report.run_notes.usage["model_calls"] == 2
        assert provider.calls[0][1] == 1
        assert len(provider.calls) == 1


def test_provider_error_after_review_preserves_only_verified_findings(tmp_path):
    def handler(_, number):
        if number == 1:
            return page(ad("a"), exhausted=False)
        raise ProviderError("jobs_rate_limited", transient=True, retry_after=600)

    provider = Jobs(handler)
    with run_service(tmp_path, provider, limits=Limits(target=2)) as service:
        run = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(run.run_id, "json"))
        assert run.status == "partial"
        assert report.run_notes.search_stop_reason == "jobs_rate_limited"
        assert report.run_notes.accepted_ads == 1
        assert report.insights[0].posting_ids == ["a"]
        assert not report.hiring_outlook.assessed
    assert len(provider.calls) == 2


def test_partial_directional_summary_and_below_target_explanation_share_the_same_export(tmp_path):
    def handler(_, number):
        if number == 1:
            return page(*[
                ad(i, salary_min=60_000 + i * 1_000, salary_max=60_000 + i * 1_000, salary_predicted=False,
                   salary_currency="USD", salary_period="annual") for i in range(20)
            ], exhausted=False)
        raise ProviderError("jobs_timeout")

    with run_service(tmp_path, Jobs(handler)) as service:
        run = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(run.run_id, "json"))
        markdown = service.export(run.run_id, "md")
        assert report.status == "partial" and report.pay_benchmark.status == "directional"
        assert len(report.summary.split(". ")) == 3 and "(directional estimate)." in report.summary
        assert escape_markdown(report.summary) in markdown
        assert report.hiring_outlook.qualification == "Provisional · Low confidence"
        assert "**Competitive** (Provisional · Low confidence)" in markdown
        assert report.run_notes.search_coverage.shortfall == (
            "The search found 20 of 50 targeted relevant postings. The jobs provider timed out."
        )
        assert report.run_notes.search_coverage.shortfall in markdown


def test_unfunded_broadening_does_not_count_as_an_attempted_expansion(tmp_path):
    provider = Jobs(lambda *_: page(ad("a")))
    with run_service(tmp_path, provider, limits=Limits(jobs_calls=1)) as service:
        run = service.start(REQUEST)
        report = service.brief(run.run_id)
        assert report.status == "partial"
        assert report.run_notes.search_stop_reason == "jobs_budget_exhausted"
        assert report.run_notes.search_coverage.expansion_rounds == 0
        assert len(provider.calls) == 1


def test_review_receipt_and_saved_brief_replay_without_paid_calls(tmp_path, monkeypatch):
    run_id = str(uuid4())
    provider = Jobs(lambda *_: page(ad("a")))
    calls = []

    def review(payload):
        calls.append(payload)
        return accept_review(payload)

    with run_service(tmp_path, provider, review=review, limits=Limits(target=1)) as service:
        finish_call = service.store.finish_call

        def commit_then_interrupt(run_id, key, *args):
            finish_call(run_id, key, *args)
            if key.startswith("model:review:"):
                raise RuntimeError("simulated halt after review receipt")

        monkeypatch.setattr(service.store, "finish_call", commit_then_interrupt)
        with pytest.raises(RuntimeError, match="after review receipt"):
            service.start(REQUEST, run_id=run_id)

    with run_service(tmp_path, provider, review=review, limits=Limits(target=1)) as reopened:
        snapshot = reopened.recover(run_id)
        assert snapshot.status == "complete"
        assert snapshot.progress_counts["accepted_ads"] == 1
        before = reopened.store.usage(run_id)
        assert reopened.recover(run_id) == snapshot
        assert reopened.store.usage(run_id) == before
    assert len(provider.calls) == 1
    assert len(calls) == 1


def test_saved_exports_and_evidence_are_read_only_and_sanitize_links(tmp_path, capsys, monkeypatch):
    provider = Jobs(lambda *_: page(
        ad("a", employer="![outside](https://example.com) <script>", url="https://example.com/4"),
        ad("b", employer="Fixture", url="https://www.adzuna.com/details/77?utm_source=fixture"),
    ))
    with run_service(tmp_path, provider, limits=Limits(target=2)) as service:
        snapshot = service.start(REQUEST)
        report = MarketBrief.model_validate_json(service.export(snapshot.run_id, "json"))
        markdown = service.export(snapshot.run_id, "md")
        evidence = service.evidence(snapshot.run_id, "observed_postings")
        assert report.run_notes.fixture
        assert "Synthetic fixture data" in markdown
        assert "<script>" not in markdown
        assert "https://example.com" not in markdown
        assert evidence["postings"][0]["url"] is None
        assert evidence["postings"][1]["url"] == "https://www.adzuna.com/details/77"
        assert service.store.usage(snapshot.run_id) == report.run_notes.usage

    def no_credentials():
        pytest.fail("Saved export must not load live credentials.")

    monkeypatch.setattr(Settings, "from_env", no_credentials)
    out = tmp_path / "brief.md"
    assert cli.main([
        "--live", "--data-dir", str(tmp_path), "export", snapshot.run_id, "--format", "md",
        "--output", str(out),
    ]) == 2
    assert json.loads(capsys.readouterr().out)["error_code"] == "run_not_found"
    assert not out.exists()
    assert cli.main([
        "--fixture-search", "--data-dir", str(tmp_path), "export", snapshot.run_id, "--format", "md",
        "--output", str(out),
    ]) == 0
    assert out.read_text(encoding="utf-8") == markdown
    assert str(out) == json.loads(capsys.readouterr().out)["output"]
    assert len(provider.calls) == 1


def test_atomic_write_keeps_previous_export_if_replace_fails(tmp_path, monkeypatch):
    path = tmp_path / "brief.md"
    path.write_text("old file", encoding="utf-8")

    def fail(*_):
        raise OSError("simulated failure")

    monkeypatch.setattr("scout.render.os.replace", fail)
    with pytest.raises(OSError, match="simulated failure"):
        write_export(path, "new file")
    assert path.read_text(encoding="utf-8") == "old file"
    assert sorted(file.name for file in tmp_path.iterdir()) == ["brief.md"]
