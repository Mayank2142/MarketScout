from uuid import uuid4

import pytest

from scout.config import Limits
from scout.contracts import HiringRequest, Intake
from scout.evidence import EvidenceStore
from scout.graph import FetchOutcome, fixture_intake
from scout.models import ModelError, ModelResult
from scout.ports import ProviderError
from scout.service import RunService, ServiceError


def service(tmp_path, *, intake=fixture_intake, fetch=None, **options):
    return RunService(
        tmp_path, intake, countries=frozenset({"us", "in"}), model_version="fixture",
        fetch_page=fetch, **options,
    )


def answers(snapshot, first, second):
    return dict(zip((q.id for q in snapshot.pending_questions), (first, second), strict=True))


@pytest.mark.parametrize(("request_text", "role", "place"), [
    ("Engineer, Texas", "Mechanical Engineer", "Austin, Texas"),
    ("Data Analyst, Austin, Texas", "Data Analyst", "Dallas, Texas"),
    ("Data Analyst, Springfield, Illinois", "Data Analyst", "Springfield, Massachusetts"),
])
def test_unconfirmed_market_pauses_before_jobs_even_with_valid_model_output(tmp_path, request_text, role, place):
    fetched = []

    def intake(payload):
        if payload["exchanges"]:
            return ModelResult({"scope": {"role": "Data Analyst", "location": "Austin, Texas", "country": "us"}})
        return ModelResult({"scope": {"role": role, "location": place, "country": "us"}})

    def fetch(scope, _):
        fetched.append(scope.location)
        return FetchOutcome("ok")

    with service(tmp_path, intake=intake, fetch=fetch) as runs:
        pause = runs.start(request_text)
        assert pause.status == "waiting_input" and 1 <= len(pause.pending_questions) <= 3
        assert not fetched
    with service(tmp_path, intake=intake, fetch=fetch) as reopened:
        reply = {q.id: "Data Analyst, Austin, Texas" for q in pause.pending_questions}
        result = reopened.resume(pause.run_id, pause.interrupt_id, reply)
        assert result.run_id == pause.run_id and fetched == ["Austin, Texas"]


def test_unsupported_fixture_window_can_be_corrected_before_retrieval(tmp_path):
    with service(tmp_path) as runs:
        paused = runs.start("Data Analyst, Austin, Texas, past 120 days")
        assert paused.status == "waiting_input" and paused.progress_counts["jobs_calls"] == 0
        question = paused.pending_questions[0]
        assert "1–90 days" in question.text and "replace" in question.text
        ready = runs.resume(paused.run_id, paused.interrupt_id, {
            question.id: "Senior Data Analyst, Austin, Texas, remote only, past 14 days",
        })
        assert ready.scope.days == 14 and ready.scope.seniority == "senior"
        assert ready.scope.work_mode == "remote"


def test_pending_pre_search_run_can_resume_under_new_pay_rules(tmp_path):
    with service(tmp_path) as runs:
        runs._configuration["formula_version"] = "v1"
        paused = runs.start("Engineer, Texas")
    with service(tmp_path) as runs:
        result = runs.resume(paused.run_id, paused.interrupt_id, answers(paused, "Mechanical", "Austin, Texas"))
        assert result.status == "ready_to_search"
        assert runs.store.manifest(result.run_id)["formula_version"] == "v2"


def test_clear_request_and_repeated_start(tmp_path):
    calls = []

    def intake(payload):
        calls.append(payload)
        return fixture_intake(payload)

    with service(tmp_path, intake=intake) as runs:
        run_id = str(uuid4())
        result = runs.start("Data Analyst, Bangalore", run_id=run_id)
        assert result.status == "ready_to_search"
        assert result.scope.location == "Bengaluru"
        assert result.as_of_utc is not None
        assert result.pending_questions == []
        assert runs.start("Data Analyst, Bangalore", run_id=run_id) == result
        with pytest.raises(ServiceError, match="conflicting_request"):
            runs.start("Engineer, Texas", run_id=run_id)
    assert len(calls) == 1


@pytest.mark.parametrize(("failure", "budget", "called", "searched"), [
    ("schema", 2, 2, True),
    ("invalid_window", 2, 2, True),
    ("twice", 2, 2, False),
    ("invalid_window", 1, 1, False),
    ("provider", 2, 1, False),
])
def test_intake_repairs_only_malformed_output_within_the_budget(
    tmp_path, failure, budget, called, searched,
):
    attempts, fetches = [], []

    def intake(payload):
        assert not fetches
        attempts.append(payload.get("repair_feedback"))
        if len(attempts) == 1:
            if failure == "schema":
                raise ModelError("model_schema_invalid")
            if failure == "provider":
                raise ModelError("model_request_failed")
        if len(attempts) == 1 or failure == "twice":
            return ModelResult({"scope": {
                "role": "Data Analyst", "location": "Austin, Texas", "country": "us", "days": 999,
            }})
        return fixture_intake(payload)

    def fetch(scope, _):
        fetches.append(scope.location)
        return FetchOutcome("ok")

    with service(
        tmp_path, intake=intake, fetch=fetch, paid_intake=True, limits=Limits(model_calls=budget),
    ) as runs:
        result = runs.start("Data Analyst, Austin, Texas")
        assert result.status == ("ready_for_analysis" if searched else "failed")
        assert result.progress_counts["model_calls"] == called
    assert fetches == (["Austin, Texas"] if searched else [])
    assert len(attempts) == called
    assert attempts[0] is None
    if called == 2:
        assert "invalid" in attempts[1]


def test_intake_recovery_uses_saved_schema_failure_to_send_only_the_repair(tmp_path, monkeypatch):
    attempts = []
    finish_call = EvidenceStore.finish_call

    def intake(payload):
        attempts.append(payload.get("repair_feedback"))
        return fixture_intake(payload) if payload.get("repair_feedback") else ModelResult({"scope": 1})

    def stop_after_receipt(store, run_id, call_key, outcome, receipt):
        finish_call(store, run_id, call_key, outcome, receipt)
        if receipt.get("code") == "intake_invalid_schema":
            raise OSError("stop after intake receipt")

    run_id = str(uuid4())
    with (service(tmp_path, intake=intake, paid_intake=True) as runs,
          monkeypatch.context() as stopped):
        stopped.setattr(EvidenceStore, "finish_call", stop_after_receipt)
        with pytest.raises(OSError, match="stop after intake receipt"):
            runs.start("Data Analyst, Austin, Texas", run_id=run_id)
    with service(tmp_path, intake=intake, paid_intake=True) as reopened:
        result = reopened.recover(run_id)
        assert result.status == "ready_to_search"
        assert result.progress_counts["model_calls"] == 2
    assert len(attempts) == 2
    assert attempts[0] is None and attempts[1]


@pytest.mark.parametrize(
    ("hiring_request", "role", "location", "country", "question", "status"),
    [
        ("Data Analyst, Bangalore", "Data Analyst", "Bengaluru", "in",
         "What seniority level are you looking for?", "ready_to_search"),
        ("Data Analyst, Bangalore", "Data Analyst", "Bengaluru", "in",
         "Which city and currency should the search cover?", "waiting_input"),
        ("Engineer, Texas", "Mechanical Engineer", "Austin, Texas", "us",
         "Is this position remote, onsite, or hybrid?", "waiting_input"),
    ],
)
def test_optional_questions_do_not_block_an_explicit_scope(
    tmp_path, hiring_request, role, location, country, question, status,
):
    decision = Intake(
        scope=HiringRequest(role=role, location=location, country=country), questions=[question],
    )
    with service(tmp_path, intake=lambda _: ModelResult(decision.model_dump())) as runs:
        assert runs.start(hiring_request).status == status


@pytest.mark.parametrize(
    ("reply", "expected"),
    [("All work modes.", "Chicago, Illinois"), ("Search statewide instead.", "Illinois")],
)
def test_optional_answers_do_not_silently_broaden_an_explicit_city(tmp_path, reply, expected):
    def intake(payload):
        if not payload["exchanges"]:
            return ModelResult({"questions": ["Is onsite or remote required?"]})
        return ModelResult({"scope": {"role": "Registered Nurse", "location": "Illinois", "country": "us"}})

    with service(tmp_path, intake=intake) as runs:
        pause = runs.start("Registered Nurse, Chicago, Illinois")
        assert pause.status == "waiting_input"
        resume = runs.resume(pause.run_id, pause.interrupt_id, {pause.pending_questions[0].id: reply})
        assert resume.status == "ready_to_search"
        assert resume.scope.location == expected


def test_restart_and_resume_without_repeating_question_generation(tmp_path):
    calls = []

    def intake(payload):
        calls.append(payload)
        return fixture_intake(payload)

    with service(tmp_path, intake=intake) as runs:
        paused = runs.start("Engineer, Texas")
        assert paused.status == "waiting_input"
        assert paused.progress_counts["jobs_calls"] == 0
        assert paused.as_of_utc is None

    with service(tmp_path, intake=intake) as reopened:
        stored = reopened.inspect(paused.run_id)
        assert stored.interrupt_id == paused.interrupt_id
        assert stored.pending_questions == paused.pending_questions
        reply = answers(stored, "Mechanical engineer", "Austin, Texas")
        ready = reopened.resume(stored.run_id, stored.interrupt_id, reply)
        assert ready.status == "ready_to_search"
        assert ready.scope.role == "Mechanical Engineer"
        assert ready.scope.location == "Austin, Texas"
        with pytest.raises(ServiceError, match="stale_interrupt"):
            reopened.resume(stored.run_id, stored.interrupt_id, reply)

    assert len(calls) == 2
    assert calls[1]["exchanges"][0]["answers"] == reply


def test_vague_answers_stop_after_two_and_bad_shape_does_not_consume_pause(tmp_path):
    with service(tmp_path) as runs:
        first = runs.start("Engineer, Texas")
        with pytest.raises(ServiceError, match="invalid_answers"):
            runs.resume(first.run_id, first.interrupt_id, {"r1-q1": "   "})
        second = runs.resume(first.run_id, first.interrupt_id, answers(first, "any", "anywhere"))
        assert second.status == "waiting_input"
        assert second.interrupt_id != first.interrupt_id
        done = runs.resume(second.run_id, second.interrupt_id, answers(second, "any", "Texas"))
        assert done.status == "needs_input"
        assert done.clarification_round == 2
        assert done.progress_counts["jobs_calls"] == 0


def test_cancel_finishes_pause_without_search(tmp_path):
    def fetch(*_):
        pytest.fail("Cancellation cannot reach provider boundary")

    with service(tmp_path, fetch=fetch) as runs:
        paused = runs.start("Engineer, Texas")
        result = runs.cancel(paused.run_id, paused.interrupt_id)
        assert result.status == "cancelled"
        assert result.progress_counts["jobs_calls"] == 0


@pytest.mark.parametrize("code", ["jobs_credentials", "jobs_rate_limited"])
def test_provider_terminal_failure_exits_before_analysis(tmp_path, code):
    fetched = []

    def fetch(scope, cutoff):
        fetched.append((scope.location, cutoff))
        raise ProviderError(code)

    with service(tmp_path, fetch=fetch) as runs:
        paused = runs.start("Engineer, Texas")
        assert fetched == []
        result = runs.resume(
            paused.run_id, paused.interrupt_id, answers(paused, "Mechanical", "Austin, Texas")
        )
        assert result.stage == "provider_failed"
        assert result.status == "failed"
        assert result.error_code == code
        assert not result.brief_available
        assert len(fetched) == 1
