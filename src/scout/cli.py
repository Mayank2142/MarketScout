"""Terminal entry point for checkpointed search and evidence-backed reports."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from pydantic import ValidationError

from . import policy
from .config import data_root, live_disabled
from .contracts import ApprovePlan, EditPlanScope, RevisePlanScope
from .evidence import EvidenceStore, IncompatibleEvidenceSchema, InvalidSavedBrief
from .render import ReportUnavailable, finding_evidence, read_report, render_export, write_export
from .runtime import ProviderSetupError, open_runtime
from .sample import reverify, write_sample
from .service import ServiceError


def _answer(value: str) -> tuple[str, str]:
    key, sep, text = value.partition("=")
    if not sep or not key or not text.strip():
        raise argparse.ArgumentTypeError("Answers use QUESTION_ID=ANSWER.")
    return key, text


def _read_report(args, directory: Path) -> int:
    try:
        path = directory / "evidence.db"
        if not path.is_file():
            raise ReportUnavailable("brief_not_available")
        store = EvidenceStore(path)
        source = "live" if args.live or args.live_intake else "fixture"
        if args.command == "revoke-report":
            read_report(store, args.run_id, "read", source=source)
            if not store.revoke_report(args.run_id):
                raise ReportUnavailable("brief_not_available")
            print(json.dumps({"run_id": args.run_id, "revoked": True}))
        elif args.command == "evidence":
            print(json.dumps(finding_evidence(store, args.run_id, args.finding, source=source), indent=2))
        elif args.command == "reverify":
            current = reverify(store, args.run_id, source=source)
            revision = current.run_notes.revision
            print(json.dumps({"run_id": current.run_id, "revision": revision.number if revision else 0}))
        elif args.command == "sample":
            receipt = write_sample(
                store, args.run_id, request=args.request, journey=args.journey,
                expected_fixture=not (args.live or args.live_intake), directory=args.output_dir,
                recheck_skills=args.recheck_skills,
            )
            print(json.dumps(receipt, indent=2))
        else:
            report = render_export(store, args.run_id, args.format, source=source, revision=args.revision)
            if args.output is None:
                print(report, end="")
            else:
                write_export(args.output, report)
                print(json.dumps({"output": str(args.output)}))
        return 0
    except (ReportUnavailable, InvalidSavedBrief) as error:
        print(json.dumps({"error_code": str(error)}))
        return 2
    except IncompatibleEvidenceSchema:
        print(json.dumps({"error_code": "incompatible_evidence_schema"}))
        return 2
    except (OSError, sqlite3.DatabaseError):
        print(json.dumps({"error_code": "local_storage_unavailable"}))
        return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument(
        "--search-only", action="store_true",
        help="Stop after evidence collection. Use for in-progress Phase 3 search checkpoints.",
    )
    parser.add_argument("--assessment", action="store_true", help="Require authorized Gemini search and review.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--live-intake", action="store_true",
        help="Use Google Gemini for intake. The workflow stops before jobs retrieval.",
    )
    modes.add_argument("--live", action="store_true", help="Search Adzuna with local rules or authorized Gemini.")
    modes.add_argument(
        "--fixture-search", action="store_true", help="Exercise search with synthetic postings.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--request", required=True)
    run.add_argument("--run-id", help="Reuse a UUID to inspect an existing submission.")
    run.add_argument("--review-search-plan", action="store_true", help="Pause before retrieving jobs.")
    inspect = commands.add_parser("inspect")
    inspect.add_argument("run_id")
    recover = commands.add_parser("recover")
    recover.add_argument("run_id")
    resume = commands.add_parser("resume")
    resume.add_argument("run_id")
    resume.add_argument("--interrupt", required=True)
    resume.add_argument("--answer", action="append", required=True, type=_answer)
    plan = commands.add_parser("review-plan", help="Approve or revise a pending search plan.")
    plan.add_argument("run_id")
    plan.add_argument("--interrupt", required=True)
    plan.add_argument("--target", type=int, help="Lower the target shown on the proposed plan.")
    titles = plan.add_mutually_exclusive_group()
    titles.add_argument("--alternate-title", action="append", help="Keep this proposed alternate title.")
    titles.add_argument("--primary-title-only", action="store_true")
    plan.add_argument("--keep-initial-window", action="store_true")
    plan.add_argument("--role", help="Revise the hiring role while keeping the other filters.")
    plan.add_argument("--location", help="Revise the location while keeping the other filters.")
    plan.add_argument("--revise-request", help="Replace and resolve the hiring request before approval.")
    cancel = commands.add_parser("cancel")
    cancel.add_argument("run_id")
    cancel.add_argument("--interrupt", required=True)
    export = commands.add_parser("export")
    export.add_argument("run_id")
    export.add_argument("--revision", type=int, help="Saved revision number. Zero selects the original.")
    verify = commands.add_parser("reverify", help="Recheck saved pay and skills offline, retaining the original.")
    verify.add_argument("run_id")
    export.add_argument("--format", required=True, choices=["json", "md"])
    export.add_argument("--output", type=Path)
    evidence = commands.add_parser("evidence")
    evidence.add_argument("run_id")
    evidence.add_argument("--finding", required=True)
    revoke = commands.add_parser("revoke-report", help="Block access to a saved report. Preserve local audit data.")
    revoke.add_argument("run_id")
    sample = commands.add_parser("sample", help="Verify and package a saved run.")
    sample.add_argument("run_id")
    sample.add_argument("--request", required=True, help="The original hiring request.")
    sample.add_argument("--journey", required=True, choices=["clear", "ambiguous"])
    sample.add_argument("--output-dir", required=True, type=Path)
    sample.add_argument("--recheck-skills", action="store_true",
                        help="Save an offline pay and skills revision before packaging. The original remains available.")
    args = parser.parse_args(argv)

    if args.assessment and (not args.live or args.search_only):
        parser.error("--assessment requires --live and a full report")
    paid = args.live or args.live_intake
    if not paid and not policy.OFFLINE_TESTS:
        parser.error("Use --live for Adzuna. Synthetic sources are restricted to offline tests.")
    fixture_path = "data/search-fixtures" if args.fixture_search else "data/fixtures"
    directory = args.data_dir or (data_root() if paid else Path(fixture_path))
    if args.command in {"export", "evidence", "sample", "revoke-report", "reverify"}:
        return _read_report(args, directory)
    if paid and args.command not in {"inspect", "cancel"} and live_disabled(directory):
        print(json.dumps({"error_code": "live_disabled"}))
        return 2
    try:
        with open_runtime(
            directory, live=paid, search=args.live or args.fixture_search,
            report=not args.search_only, assessment=args.assessment,
        ) as service:
            if args.command == "run":
                result = service.start(
                    args.request, run_id=args.run_id, review_search_plan=args.review_search_plan,
                )
            elif args.command == "inspect":
                result = service.inspect(args.run_id)
            elif args.command == "recover":
                result = service.recover(args.run_id)
            elif args.command == "cancel":
                result = service.cancel(args.run_id, args.interrupt)
            elif args.command == "review-plan":
                if args.role is not None or args.location is not None:
                    if args.revise_request is not None:
                        raise ServiceError("invalid_search_plan")
                    decision = EditPlanScope(action="edit_scope", role=args.role, location=args.location)
                elif args.revise_request is not None:
                    decision = RevisePlanScope(action="revise_scope", request=args.revise_request)
                else:
                    decision = ApprovePlan(
                        action="approve", target_ads=args.target,
                        alternate_titles=[] if args.primary_title_only else args.alternate_title,
                        allow_window_expansion=not args.keep_initial_window,
                    )
                result = service.review_plan(args.run_id, args.interrupt, decision)
            else:
                answers = dict(args.answer)
                if len(answers) != len(args.answer):
                    raise ServiceError("duplicate_question_id")
                result = service.resume(args.run_id, args.interrupt, answers)
    except ProviderSetupError as error:
        details = {"detail": error.detail} if error.detail else {}
        print(json.dumps({"error_code": error.code, **details}))
        return 2
    except (ServiceError, InvalidSavedBrief) as error:
        print(json.dumps({"error_code": str(error)}))
        return 2
    except ValidationError:
        print(json.dumps({"error_code": "invalid_input"}))
        return 2
    except IncompatibleEvidenceSchema:
        print(json.dumps({"error_code": "incompatible_evidence_schema"}))
        return 2
    except (OSError, sqlite3.DatabaseError):
        print(json.dumps({"error_code": "local_storage_unavailable"}))
        return 2
    payload = result.model_dump(mode="json")
    payload["fixture"] = not paid
    print(json.dumps(payload, indent=2))
    return 1 if result.status == "failed" else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
