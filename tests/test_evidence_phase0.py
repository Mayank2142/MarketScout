"""Reproducible, network-free release gates for evidence and permissions."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from scout.brief_questions import BriefAssistant, _model_catalogue
from scout.compare import compare_briefs
from scout.config import Limits
from scout.contracts import ApprovePlan, ProviderPage
from scout.fixtures import FixtureJobs, fixture_review
from scout.graph import fixture_intake
from scout.policy import (
    ADZUNA,
    FIXTURE,
    ReportUnavailable,
    check_report,
    model_transfer_allowed,
    source_policy,
)
from scout.ports import ProviderError
from scout.render import publish_brief, render_markdown
from scout.runtime import open_runtime
from scout.search import SearchAdapters, fixture_select
from scout.service import RunService, ServiceError

PACK = json.loads((Path(__file__).parents[1] / "benchmarks/evidence-phase0.json").read_text(encoding="utf-8"))


class ScenarioJobs(FixtureJobs):
    def __init__(self, scenario):
        self.scenario = scenario

    def fetch_page(self, query, page):
        if self.scenario == "fail":
            raise ProviderError("jobs_timeout")
        if self.scenario == "empty":
            return ProviderPage(postings=[], returned_rows=0, exhausted=True)
        result = super().fetch_page(query, page)
        for i, row in enumerate(result.postings):
            if self.scenario == "stale":
                row.posted_at = "2000-01-01T00:00:00Z"
            if self.scenario == "conflict":
                row.description = "Python experience is not required. Experience with SQL is required."
            if self.scenario == "sparse" and i >= 5:
                row.salary_min = row.salary_max = None
                row.description = "Experience with SQL is required."
        return result


def test_synthetic_release_pack(tmp_path):
    assert PACK["source"] == "fixture"
    reports = {}
    for case in PACK["cases"]:
        provider = ScenarioJobs(case.get("rows"))
        with RunService(
            tmp_path / case["id"], fixture_intake, model_version="offline-test",
            countries=provider.countries, limits=Limits(jobs_calls=case.get("jobs_calls", 18)),
            search_adapters=SearchAdapters(fixture_select, provider), analysis_adapter=fixture_review,
        ) as service:
            run = service.start(case["request"])
            manifest = service.store.manifest(run.run_id)
            brief = service.store.brief(run.run_id)
            if not brief:
                assert [run.status, None, None, None] == case["expected"], case["id"]
                assert manifest["attempted_variants"] and manifest["executed_variants"] == []
                assert not run.brief_available
                continue
            public = publish_brief(brief, manifest=manifest)
            reports[case["id"]] = public
            pay = public.pay_benchmark
            assert [run.status, pay.status, pay.observations, pay.eligible] == case["expected"], case["id"]
            assert public.run_notes.fixture
            assert set(case.get("skills", [])) <= set(public.recommendations.skills)
            assert not set(case.get("excluded_skills", [])) & set(public.recommendations.skills)
            if "scope" in case:
                assert [public.scope.role, public.scope.location] == case["scope"]
            if case.get("rows") == "stale":
                assert public.run_notes.counts["scope_excluded"] > 0
            if pay.status == "insufficient":
                assert not public.recommendations.salary_band
                assert all(item["id"] != "pay_median" for item in _model_catalogue(brief))
            if pay.status == "directional":
                assert "directional estimate" in public.summary
    for a, b, reason in PACK["comparisons"]:
        result = compare_briefs(reports[a], reports[b])
        assert reason in result.blockers + result.pay_blockers
        assert result.median_difference is None


def test_pinned_manifest_tracks_approved_and_observed_variants(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as service:
        pending = service.start("Data Analyst, Austin, Texas", review_search_plan=True)
        before = service.store.manifest(pending.run_id)
        assert "approved_plan" not in before
        done = service.review_plan(pending.run_id, pending.interrupt_id, ApprovePlan(
            action="approve", target_ads=5, alternate_titles=[], allow_window_expansion=False,
        ))
        manifest = service.store.manifest(done.run_id)
        brief = service.brief(done.run_id)
        assert manifest["approved_plan"] == brief.run_notes.search_plan.approved.model_dump(mode="json")
        assert manifest["attempted_variants"] == manifest["executed_variants"] == [
            brief.run_notes.searches[0]["query"]
        ]
        assert manifest["as_of_utc"] == brief.run_notes.as_of_utc
        assert brief.run_notes.versions.data_policy == manifest["policy_version"]
        assert brief.run_notes.versions.catalog == manifest["catalog_version"]
        for key in ("catalog_version", "normalization_version", "policy_version", "model_config",
                    "prompt_versions", "formula_version", "provider", "model"):
            assert manifest[key] and manifest[key] == before[key]
        assert "api_key" not in json.dumps(manifest)
        with pytest.raises(RuntimeError, match="outside"):
            service.store.begin_call(done.run_id, "unapproved", "jobs", 18, query={"title": "Other"})
        assert not service.store.calls(done.run_id, "unapproved")


def test_metadata_drift_at_resume_is_rejected(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as service:
        pause = service.start("Engineer, Texas")
        service._configuration["catalog_version"] = "changed"
        with pytest.raises(ServiceError, match="configuration_changed"):
            service.resume(pause.run_id, pause.interrupt_id, {})
        assert service.store.usage(pause.run_id)["jobs_calls"] == 0


def test_references_stable_scoped_content_bound_and_never_grant_access(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as service:
        run = service.start("Data Analyst, Austin, Texas")
        old = service.brief(run.run_id)
        public = publish_brief(old)
        first = public.insights[0]
        ref = first.reference
        assert ref.run_id == run.run_id and ref.finding_id == first.id and ref.posting_id is None
        assert ref.source == "fixture" and ref.formula_version == first.formula_version
        assert publish_brief(public).insights[0].reference == ref
        assert not old.insights[0].reference
        data = service.evidence(run.run_id, first.id)
        assert data["finding"]["reference"] == ref.model_dump()
        row = data["postings"][0]
        assert row["reference"]["posting_id"] == row["posting_id"]
        assert row["reference"]["content_digest"] != ref.content_digest
        other = old.model_copy(update={"run_id": str(uuid4())})
        assert publish_brief(other).insights[0].reference.content_digest != ref.content_digest
        old.insights[0].statement += " Changed."
        assert publish_brief(old).insights[0].reference.content_digest != ref.content_digest
        with pytest.raises(ReportUnavailable):
            check_report(public, "read", source="live")
        with pytest.raises(ReportUnavailable):
            check_report(public, "export", manifest={"policy_version": "revoked"})


def test_sparse_raw_pay_does_not_escape_or_influence_public_digest(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as service:
        brief = service.brief(service.start("Senior Data Analyst, Austin, Texas, remote only").run_id)
        original = publish_brief(brief)
        secret = "987654321"
        for item in brief.insights:
            if item.id in {"pay_q1", "pay_median", "pay_q3"}:
                item.value, item.statement, item.caveat = int(secret), secret, secret
        brief.recommendations.salary_note = brief.summary = secret
        visible = publish_brief(brief)
        assert visible == original
        assert secret not in render_markdown(brief) + visible.model_dump_json() + json.dumps(_model_catalogue(brief))
        assert compare_briefs(brief, brief).median_difference is None
        assert not BriefAssistant().answer(brief, "Median pay", use_ai=False).finding_ids
        assert service.evidence(brief.run_id, "pay_median")["postings"][0]["pay"]["annual_midpoint"]


def test_inconsistent_quartile_suppresses_the_entire_benchmark(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as service:
        brief = service.brief(service.start("Data Analyst, Denver, Colorado").run_id)
        quartile = next(item for item in brief.insights if item.id == "pay_q1")
        quartile.posting_ids.pop()
        public = publish_brief(brief)
        assert public.pay_benchmark.status == "insufficient"
        assert public.recommendations.salary_band is None
        assert not any(item.value for item in public.insights if item.id in {"pay_q1", "pay_q3", "pay_median"})
        assert "69,500" not in render_markdown(brief)
        assert compare_briefs(brief, brief).median_difference is None


def test_unknown_and_restricted_actions_fail_closed(monkeypatch):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "0")
    assert not model_transfer_allowed(ADZUNA)
    for permission in ("embed", "redistribute", "auto_refresh", "new_operation"):
        with pytest.raises(ReportUnavailable):
            ADZUNA.require(permission)
    assert FIXTURE.permits("embed")
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    assert model_transfer_allowed(ADZUNA)
    assert not model_transfer_allowed(FIXTURE)
    for source, provider in (("live", "FixtureJobs"), ("fixture", "Adzuna"), ("live", "unknown")):
        with pytest.raises(ReportUnavailable):
            source_policy(source, provider)
