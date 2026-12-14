"""Local, same-origin HTTP entry point for the React workspace."""

import mimetypes
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, StrictBool, StringConstraints, field_validator
from starlette.datastructures import MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import operations, policy
from .adzuna import CURRENCIES
from .batches import Approval, BatchRequest, allowance, list_queue, preview
from .brief_questions import QuestionAnswer
from .collaboration import Access, Action, Collaboration
from .compare import Comparison, compare_briefs
from .config import ModelProvider, ModelSettings
from .contracts import (
    ClaimReference,
    Contract,
    Finding,
    MarketBrief,
    PlanDecision,
    PublishedBrief,
    Translation,
)
from .decision import DecisionRequest, decide, decision_markdown
from .discovery import draft as discovery_draft
from .duplicates import review_page
from .evidence import InvalidSavedBrief, fingerprint
from .firebase_login import GoogleLogin
from .grounding import SKILL_ALIASES
from .india import CITIES, CITY_NAMES, GROUPS, METROS, ROLES
from .library import LibraryPage, list_briefs, list_needs_input
from .models import ModelError
from .policy import check_origin, check_report
from .projects import Edit, LinkRun, Market, NewProject, Pin, Project, Projects, Revision
from .render import ReportUnavailable, finding_evidence, publish_brief, read_report, render_export
from .retrieval.answer import Answer, Question, answer
from .retrieval.search import Sample
from .run_journal import RunAction, Source
from .runtime import ProviderSetupError, live_capabilities
from .search import CATALOG_VERSION
from .service import ServiceError
from .shared import (
    SESSION_COOKIE,
    SESSION_SECONDS,
    Accounts,
    SharedConfig,
    SharedError,
    single_web_worker,
)
from .signals import Verdict, decisions, review_items, signals
from .state import RunSnapshot
from .studio import Cohort, Drafts, SavedDocument, SaveDocument, cohort
from .watches import AddCapture, Controls, Review, Schedule, Watches
from .web_runtime import STORAGE_ERRORS, Activity, WebRuntime

API = "/api/v1"
_MUTATION_LIMIT = 65_536
_INTERRUPT = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
_ANSWER = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
_PREFERENCE_CURRENCIES = sorted(set(CURRENCIES.values()))
_ERROR_STATUS = {
    "run_not_found": 404,
    "brief_not_available": 404,
    "finding_not_found": 404,
    "run_in_progress": 409,
    "stale_interrupt": 409,
    "conflicting_request": 409,
    "run_configuration_changed": 409,
    "checkpoint_missing_with_provider_activity": 409,
    "invalid_answers": 422,
    "invalid_search_plan": 422,
    "invalid_request": 422,
    "invalid_input": 422,
    "invalid_saved_brief": 500,
    "source_policy_denied": 403,
}
_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
    "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/webp", ".webp")


class StartRequest(Contract):
    run_id: UUID
    request: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    review_search_plan: StrictBool = False


class AskBriefRequest(Contract):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=700)]
    use_ai: StrictBool = False


class CancelRequest(Contract):
    interrupt_id: _INTERRUPT


class ResumeRequest(CancelRequest):
    answers: dict[Annotated[str, StringConstraints(min_length=1, max_length=120)], _ANSWER] = Field(
        min_length=1, max_length=3,
    )


class PlanRequest(CancelRequest):
    plan: PlanDecision


class Accepted(Contract):
    run_id: str


class ProviderChoice(Contract):
    model_provider: ModelProvider


class SettingsView(Contract):
    model_provider: ModelProvider = "gemini"
    openai_available: bool = False
    live_configured: bool
    execution_mode: str | None = None
    model_review: bool | None = None
    setup_error: str | None = None


class PreferencesView(Contract):
    preferred_currency: str | None
    supported_currencies: list[str]


class PreferenceRequest(Contract):
    preferred_currency: str | None

    @field_validator("preferred_currency")
    @classmethod
    def supported_currency(cls, currency: str | None) -> str | None:
        if currency is not None and currency not in _PREFERENCE_CURRENCIES:
            raise ValueError("Unsupported currency.")
        return currency


class SignInRequest(Contract):
    access_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class GoogleRequest(Contract):
    google_token: Annotated[str, StringConstraints(min_length=64, max_length=8192)]


class SessionView(Contract):
    shared: bool
    user: str | None = None


class RunView(Contract):
    run: RunSnapshot | None = None
    activity: Activity
    read_only: bool = False


class EvidencePay(Contract):
    period: str | None
    comparable: bool
    components: list[str]
    quote: str | None
    disclosed: bool
    currency: str | None
    annual_midpoint: float | None
    source: str | None
    assumed_full_time_hours: int | None
    weekly_hours: float | None = None
    paid_weeks: int | None = None
    paid_months: int | None = None
    exclusion_reason: str | None


class EvidenceSkill(Contract):
    quote: str | None
    label: str
    requirement: Literal["required", "preferred", "mentioned"]


class EvidencePosting(Contract):
    employer_key: str | None
    reference: ClaimReference
    posting_id: str
    title: str
    employer: str | None
    posted_at: str | None
    url: str | None
    pay: EvidencePay | None = None
    verified_skills: list[EvidenceSkill] | None = None


class EvidenceResponse(Contract):
    currency: str | None
    captured: str
    relevant: int
    duplicate_rows: int | None
    run_id: str
    finding: Finding
    postings: list[EvidencePosting]


def _error(code: str, status: int) -> JSONResponse:
    return JSONResponse({"error": {"code": code}}, status_code=status)


def _check_mutation(request: Request, *, shared: bool = False, web: str = "") -> JSONResponse | None:
    if request.headers.get("x-scout-request") != "1":
        return _error("request_denied", 403)
    origin = request.headers.get("origin")
    if (shared or origin) and origin != f"{request.url.scheme}://{request.url.netloc}" and not (web and origin == web):
        return _error("request_denied", 403)
    content_type = request.headers.get("content-type", "").partition(";")[0]
    if content_type.lower().strip() != "application/json":
        return _error("json_required", 415)
    size = request.headers.get("content-length", "")
    if not size.isascii() or not size.isdecimal():
        return _error("length_required", 411)
    # A saved studio document can contain 30,000 Unicode characters across its fields.
    limit = 192_000 if request.url.path.endswith("/studio") else _MUTATION_LIMIT
    if len(size) > 6 or int(size) > limit:
        return _error("body_too_large", 413)
    return None


class Discovery(Translation):
    use_gemini: StrictBool = False  # legacy clients explicitly consented to Gemini only
    use_ai: StrictBool = False


class WebBoundary:
    """Apply the local HTTP boundary without buffering disconnected requests."""

    def __init__(self, app: ASGIApp, shared: SharedConfig | None, web: str = ""):
        self.web = web
        self.app = app
        self.shared = shared

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        is_api = path.startswith("/api/")

        async def send_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                if is_api:
                    scope["app"].state.monitor.record(message["status"])
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Content-Security-Policy"] = _CSP
                if is_api:
                    headers["Cache-Control"] = "no-store"
                elif message["status"] in {200, 304} and path.startswith("/assets/"):
                    headers["Cache-Control"] = "public, max-age=31536000, immutable"
            await send(message)

        http = Request(scope)
        if not policy.OFFLINE_TESTS and path.startswith(API + "/fixture/"):
            await _error("source_policy_denied", 403)(scope, receive, send_headers)
            return
        if self.shared is not None and f"{http.url.scheme}://{http.url.netloc}" != self.shared.origin:
            await _error("workspace_origin_required", 403)(scope, receive, send_headers)
            return
        if is_api and scope["method"] in {"POST", "PATCH", "DELETE"}:
            denial = _check_mutation(http, shared=self.shared is not None, web=self.web)
            if denial is not None:
                await denial(scope, receive, send_headers)
                return
        try:
            await self.app(scope, receive, send_headers)
        except Exception:
            if is_api:
                scope["app"].state.monitor.record(500)
            raise


def create_app(
    directory: Path | None = None, dist: Path | None = None, *, shared: SharedConfig | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.profile = operations.profile(shared)
        app.state.monitor = operations.Monitor()
        root = (directory or Path(os.environ.get("SCOUT_DATA_DIR", "data"))).resolve()
        if shared is not None:
            root /= "shared"

        with single_web_worker(root):
            if (root / "RESTORE_INCOMPLETE").exists() or (root / "snapshot.json").exists():
                raise RuntimeError("Use a verified restored workspace, never a snapshot or incomplete restore.")
            accounts = Accounts(root / "accounts.db") if shared is not None else None
            app.state.accounts = accounts
            app.state.projects = Projects(root / "projects.db")
            app.state.reviews = Collaboration(app.state.projects, accounts, bool(shared and shared.sharing))
            app.state.studio = Drafts(root / "projects.db")
            app.state.scout = WebRuntime(
                root, journal_path=accounts.path if accounts is not None else None,
                shared=shared,
            )
            try:
                app.state.watches = Watches(app.state.scout, accounts)
                if policy.OFFLINE_TESTS:
                    with app.state.watches.scheduler():
                        yield
                else:
                    yield
            finally:
                app.state.scout.close()

    app = FastAPI(
        title="Talent Market Scout", version="1", lifespan=lifespan,
        openapi_url="/api/openapi.json", docs_url=None, redoc_url=None,
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    google = GoogleLogin.from_env() if shared else None
    web_origin = os.getenv("SCOUT_WEB_ORIGIN", "").strip() if shared else ""
    app.add_middleware(WebBoundary, shared=shared, web=web_origin)
    if web_origin:
        if "*" in web_origin or SharedConfig(web_origin).origin == shared.origin:
            raise ValueError("Set one separate HTTPS frontend origin")
        app.add_middleware(
            CORSMiddleware, allow_origins=[web_origin], allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-Scout-Request"], expose_headers=["Retry-After"],
        )
    hosts = [shared.hostname] if shared is not None else ["127.0.0.1", "localhost"]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error_value):
        return _error("invalid_input", 422)

    @app.exception_handler(ServiceError)
    @app.exception_handler(ReportUnavailable)
    async def workflow_error(_request, error):
        code = str(error)
        return _error(code, _ERROR_STATUS.get(code, 409))

    @app.exception_handler(ProviderSetupError)
    async def configuration_error(_request, _error_value):
        return _error("live_unavailable", 503)

    @app.exception_handler(SharedError)
    async def shared_error(_request, error):
        if str(error) == "citation_changed":
            app.state.monitor.citation_error()
        response = _error(str(error), error.status)
        if str(error) in ("queue_full", "source_cooling_down"):
            response.headers["Retry-After"] = "3" if error.status == 429 else "30"
        return response

    @app.exception_handler(InvalidSavedBrief)
    async def saved_brief_error(_request, error):
        return _error(str(error), 500)

    async def storage_error(_request, _error_value):
        return _error("storage_unavailable", 503)

    for exception in STORAGE_ERRORS:
        app.add_exception_handler(exception, storage_error)

    def runtime(request: Request) -> WebRuntime:
        return request.app.state.scout

    def cookie_name(http: Request) -> str:
        if web_origin and http.headers.get("origin") == web_origin:
            return "__Host-scout_web"
        return SESSION_COOKIE

    def set_session(http: Request, response: Response, token: str = "") -> None:
        # Keep cross-site sessions partitioned by the exact hosting site (CHIPS).
        external = cookie_name(http) != SESSION_COOKIE
        response.set_cookie(
            cookie_name(http), token, max_age=SESSION_SECONDS if token else 0,
            secure=True, httponly=True, samesite="none" if external else "strict", path="/",
        )
        if external:
            response.headers["set-cookie"] += "; Partitioned"

    def current_account(http: Request) -> tuple[Accounts | None, str | None]:
        accounts: Accounts | None = http.app.state.accounts
        return (accounts, accounts.user_for(http.cookies.get(cookie_name(http)))) if accounts else (None, None)

    def authenticated(http: Request) -> tuple[Accounts | None, str | None]:
        accounts, user = current_account(http)
        if accounts is not None and user is None:
            raise SharedError("signin_required", 401)
        return accounts, user

    def authorized_run(http: Request, source: Source, run_id: UUID) -> WebRuntime:
        accounts, user = authenticated(http)
        if accounts is not None and accounts.owner_of(source, str(run_id)) != user:
            raise SharedError("run_not_found", 404)
        web = runtime(http)
        store = web.store_if_present(source)
        ident = str(run_id)
        if store is not None:
            try:
                manifest = store.manifest(ident)
            except KeyError:
                return web  # An admitted job may still be waiting for its first checkpoint.
            if report := store.brief(ident):
                check_report(report, "read", source=source, manifest=manifest)
            else:
                check_origin(source, manifest.get("provider", ""), manifest)
        return web

    def live_allowed() -> bool:
        return not app.state.scout.journal.killed()

    def check_provider_write(source: Source) -> None:
        if source == "live" and not live_allowed():
            raise SharedError("shared_live_disabled", 403)

    @app.get(API + "/health")
    def health():
        return {"ok": True}

    @app.get(API + "/ready")
    def readiness(http: Request):
        ok = operations.ready(runtime(http))
        return JSONResponse({"ok": ok}, status_code=200 if ok else 503)

    @app.get(API + "/operations")
    def operator_metrics(http: Request):
        accounts, user = authenticated(http)
        if accounts and user != os.getenv("SCOUT_OPERATOR"):
            raise SharedError("endpoint_not_found", 404)
        return app.state.monitor.report(runtime(http))

    @app.get(API + "/session")
    def session(http: Request) -> SessionView:
        accounts, user = current_account(http)
        return SessionView(shared=accounts is not None, user=user)

    @app.post(API + "/session")
    def sign_in(http: Request, response: Response, body: SignInRequest | GoogleRequest) -> SessionView:
        accounts: Accounts | None = http.app.state.accounts
        if accounts is None:
            raise SharedError("endpoint_not_found", 404)
        previous = http.cookies.get(cookie_name(http))
        if isinstance(body, GoogleRequest):
            if not google:
                raise SharedError("google_unavailable", 503)
            identity = google.verify(body.google_token)
            name, token = accounts.google_session(
                identity.account, identity.proof, identity.expires, previous,
            )
        else:
            name, token = accounts.sign_in(body.access_key, previous)
        set_session(http, response, token)
        return SessionView(shared=True, user=name)

    @app.post(API + "/session/end")
    def sign_out(http: Request, response: Response, _body: Contract) -> SessionView:
        accounts: Accounts | None = http.app.state.accounts
        if accounts is None:
            raise SharedError("endpoint_not_found", 404)
        accounts.sign_out(http.cookies.get(cookie_name(http)))
        set_session(http, response)
        return SessionView(shared=True)

    @app.get(API + "/settings", response_model_exclude_none=True)
    def settings(http: Request) -> SettingsView:
        user = authenticated(http)[1]
        provider = runtime(http).model_provider(user)
        if not live_allowed():
            return SettingsView(live_configured=False, model_provider=provider)
        alternative = live_capabilities(model_provider="openai")
        active = alternative if provider == "openai" else live_capabilities()
        return SettingsView(model_provider=provider, openai_available=alternative["model_review"], **active)

    @app.post(API + "/settings/provider", response_model_exclude_none=True)
    def choose_provider(http: Request, body: ProviderChoice) -> SettingsView:
        user = authenticated(http)[1]
        if body.model_provider == "openai" and not settings(http).openai_available:
            raise SharedError("openai_unavailable", 403)
        runtime(http).set_model_provider(user, body.model_provider)
        return settings(http)

    @app.get(API + "/india-catalog")
    def india_catalog(http: Request) -> dict:
        authenticated(http)
        return {
            "groups": {name: [role.title for role in roles] for name, roles in GROUPS.items()},
            "titles": {name: role.title for name, role in ROLES.items()},
            "locations": [*CITIES, *METROS, "India"],
            "states": CITIES, "metros": METROS, "version": CATALOG_VERSION,
            "skills": {r.title: r.skills for group in GROUPS.values() for r in group},
        }

    @app.get(API + "/discovery")
    def discovery_settings(http: Request):
        user = authenticated(http)[1]
        provider = runtime(http).model_provider(user)
        try:
            available = live_allowed() and bool(ModelSettings.from_env(provider).api_key)
        except ValueError:
            available = False
        return {provider: available, "model_review": available and policy.model_transfer_allowed(policy.ADZUNA)}

    @app.get(API + "/settings/preferences")
    def preferences(http: Request) -> PreferencesView:
        _, user = authenticated(http)
        return PreferencesView(
            preferred_currency=runtime(http).preferred_currency(user),
            supported_currencies=_PREFERENCE_CURRENCIES,
        )

    @app.post(API + "/settings/preferences")
    def update_preferences(http: Request, body: PreferenceRequest) -> PreferencesView:
        _, user = authenticated(http)
        runtime(http).set_preferred_currency(user, body.preferred_currency)
        return preferences(http)

    @app.get(API + "/{source}/library")
    def library(
        http: Request, source: Source,
        q: Annotated[str, Query(max_length=100)] = "",
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        before: Annotated[str | None, Query(max_length=80)] = None,
        view: Literal["briefs", "needs_input"] = "briefs",
    ) -> LibraryPage:
        accounts, user = authenticated(http)
        ids = accounts.run_ids(user, source) if accounts is not None and user is not None else None
        web = runtime(http)
        store = web.store_if_present(source)
        if view == "needs_input":
            return list_needs_input(
                store, web.checkpoint_path(source), source=source, query=q, limit=limit, before=before, owned_runs=ids,
            )
        return list_briefs(store, source=source, query=q, limit=limit, before=before, owned_runs=ids)

    @app.get(API + "/{source}/queue")
    def queue(http: Request, source: Source) -> dict:
        _, user = authenticated(http)
        return list_queue(runtime(http).journal, user or "@local", source)

    @app.post(API + "/{source}/batches/preview")
    def preview_cities(http: Request, source: Source, body: BatchRequest) -> dict:
        _, user = authenticated(http)
        return {**preview(source, body), "allowance": allowance(runtime(http).journal, user or "@local", source)}

    @app.post(API + "/{source}/batches", status_code=202)
    def approve_cities(http: Request, source: Source, body: Approval) -> dict:
        accounts, user = authenticated(http)
        web = runtime(http)
        batch = preview(source, body)
        if not body.approved or body.digest != batch["digest"]:
            raise ServiceError("invalid_search_plan")
        check_provider_write(source)
        provider = web.model_provider(user) if source == "live" else "gemini"
        service = web.service(source, provider)
        if source == "live" and "in" not in service._configuration["countries"]:
            raise SharedError("unsupported_country", 422)
        items = []
        for child in batch["children"]:
            ident = child["id"]
            exists = service.store.has_run(ident)
            payload = {"request": child["request"], "batch_plan": child["plan"]}
            if source == "live":
                payload["model_provider"] = provider

            def admit(db, run=ident, request=child["request"], present=exists):
                if accounts and user and shared:
                    accounts.claim_run_in(db, user, source, run, fingerprint(request), shared, evidence_exists=present)
                elif present:
                    raise ServiceError("conflicting_request")

            items.append(((source, ident), RunAction("start", payload), admit))
        web.enqueue(items, user or "@local", batch)
        return {"id": batch["id"], "runs": [child["id"] for child in batch["children"]]}

    @app.post(API + "/{source}/runs", status_code=202)
    def start(http: Request, source: Source, body: StartRequest) -> Accepted:
        accounts, user = authenticated(http)
        web = runtime(http)
        run_id = str(body.run_id)
        if accounts is not None and accounts.owner_of(source, run_id) not in (None, user):
            raise SharedError("run_not_found", 404)
        existing = web.store_if_present(source)
        if existing is not None and existing.has_run(run_id):
            authorized_run(http, source, body.run_id)
        check_provider_write(source)
        provider = web.run_provider(source, run_id, web.model_provider(user))
        service = web.service(source, provider)
        evidence_exists = accounts is not None and service.store.has_run(run_id)

        def admit(db) -> None:
            if accounts is not None and user is not None and shared is not None:
                accounts.claim_run_in(
                    db, user, source, run_id, fingerprint(body.request), shared,
                    evidence_exists=evidence_exists,
                )

        payload = {"request": body.request}
        if source == "live":
            payload["model_provider"] = provider
        if body.review_search_plan:
            payload["review_search_plan"] = True
        if currency := web.preferred_currency(user):
            payload["preferred_currency"] = currency
        web.submit((source, run_id), RunAction("start", payload),
                   owner=user or "@local", admit=admit if accounts is not None else None)
        return Accepted(run_id=run_id)

    @app.get(API + "/{source}/runs/{run_id}")
    def get_run(http: Request, source: Source, run_id: UUID) -> RunView:
        web = authorized_run(http, source, run_id)
        key = (source, str(run_id))
        activity = web.activity(key)
        writes_disabled = source == "live" and not live_allowed()
        if activity.active:
            return RunView(activity=activity)
        if activity.state == "cancelled":
            store = web.store_if_present(source)
            counts = store.usage(key[1]) if store else {}
            return RunView(activity=activity, run=RunSnapshot(
                run_id=key[1], status="cancelled", stage="cancelled", progress_counts=counts,
            ))
        try:
            run = web.service(source, web.run_provider(*key)).inspect(key[1])
        except ProviderSetupError:
            try:
                brief = web.store(source).brief(key[1])
            except ServiceError:
                brief = None
            if brief is None and activity.recoverable:
                return RunView(activity=activity, read_only=True)
            if brief is None:
                raise
            run = RunSnapshot(
                run_id=brief.run_id, status=brief.status, stage="brief_saved", scope=brief.scope,
                as_of_utc=brief.run_notes.as_of_utc, brief_available=True,
            )
            return RunView(run=run, activity=activity, read_only=True)
        except ServiceError as error:
            if (activity.recoverable or activity.error_code) and str(error) == "run_not_found":
                return RunView(activity=activity, read_only=writes_disabled)
            raise
        return RunView(run=run, activity=activity, read_only=writes_disabled)

    @app.post(API + "/{source}/runs/{run_id}/stop", status_code=202)
    def stop_run(http: Request, source: Source, run_id: UUID, _body: Contract) -> Accepted:
        web = authorized_run(http, source, run_id)
        web.journal.stop((source, str(run_id)))
        return Accepted(run_id=str(run_id))

    @app.post(API + "/{source}/runs/{run_id}/resume", status_code=202)
    def resume(http: Request, source: Source, run_id: UUID, body: ResumeRequest) -> Accepted:
        web = authorized_run(http, source, run_id)
        check_provider_write(source)
        ident = str(run_id)
        web.service(source, web.run_provider(source, ident))
        web.submit((source, ident), RunAction("resume", body.model_dump()), owner=authenticated(http)[1] or "@local")
        return Accepted(run_id=ident)

    @app.post(API + "/{source}/runs/{run_id}/plan", status_code=202)
    def review_plan(http: Request, source: Source, run_id: UUID, body: PlanRequest) -> Accepted:
        web = authorized_run(http, source, run_id)
        check_provider_write(source)
        ident = str(run_id)
        web.service(source, web.run_provider(source, ident))
        web.submit((source, ident), RunAction("resume", body.model_dump(mode="json")), owner=authenticated(http)[1] or "@local")
        return Accepted(run_id=ident)

    @app.post(API + "/{source}/runs/{run_id}/cancel", status_code=202)
    def cancel(http: Request, source: Source, run_id: UUID, body: CancelRequest) -> Accepted:
        web = authorized_run(http, source, run_id)
        ident = str(run_id)
        web.service(source, web.run_provider(source, ident))
        web.submit((source, ident), RunAction("cancel", body.model_dump()), owner=authenticated(http)[1] or "@local")
        return Accepted(run_id=ident)

    @app.post(API + "/{source}/runs/{run_id}/recover", status_code=202)
    def recover(http: Request, source: Source, run_id: UUID, _body: Contract) -> Accepted:
        web = authorized_run(http, source, run_id)
        check_provider_write(source)
        ident = str(run_id)
        web.service(source, web.run_provider(source, ident))
        web.submit((source, ident), RunAction("recover", {}), owner=authenticated(http)[1] or "@local")
        return Accepted(run_id=ident)

    def saved_brief(web: WebRuntime, source: Source, run_id: UUID) -> MarketBrief:
        return read_report(web.store(source), str(run_id), "read", source=source)

    def verify_delivery(http: Request, source: Source, run_id: UUID, expected: MarketBrief) -> None:
        # Preparing a response may overlap a revocation, sign-out or report replacement.
        current = saved_brief(authorized_run(http, source, run_id), source, run_id)
        if current != expected:
            raise SharedError("citation_changed", 409)

    def signal_view(http: Request, source: Source, run_id: UUID, verdict: Verdict | None = None):
        web = authorized_run(http, source, run_id)
        store = web.store(source)
        owner = authenticated(http)[1] or "@local"
        report = read_report(store, str(run_id), "evidence", source=source)
        info = signals(store, report)
        items = review_items(store, report)
        authorized_run(http, source, run_id)
        info["review"] = decisions(web.journal, owner, source, str(run_id), items, verdict)
        return info

    @app.get(API + "/{source}/runs/{run_id}/signals")
    def signal_report(http: Request, source: Source, run_id: UUID):
        return signal_view(http, source, run_id)

    @app.post(API + "/{source}/runs/{run_id}/signals/review")
    def signal_review(http: Request, source: Source, run_id: UUID, body: Verdict):
        return signal_view(http, source, run_id, body)

    @app.get(API + "/live/runs/{run_id}/duplicates")
    def duplicates(http: Request, run_id: UUID, offset: int = Query(default=0, ge=0, le=100000)):
        store = authorized_run(http, "live", run_id).store("live")
        read_report(store, str(run_id), "evidence", source="live")
        result = review_page(store, str(run_id), offset)
        authorized_run(http, "live", run_id)
        return result

    @app.get(API + "/{source}/runs/{run_id}/brief")
    def brief(http: Request, source: Source, run_id: UUID) -> PublishedBrief:
        web = authorized_run(http, source, run_id)
        report = saved_brief(web, source, run_id)
        result = publish_brief(report, manifest=web.store(source).manifest(str(run_id)))
        verify_delivery(http, source, run_id, report)
        return result

    def project_workspace(http: Request) -> tuple[Projects, str]:
        return http.app.state.projects, authenticated(http)[1] or "@local"

    def tracking(http: Request) -> tuple[Watches, str]:
        return http.app.state.watches, authenticated(http)[1] or "@local"

    @app.get(API + "/watches")
    def watches(http: Request):
        db, owner = tracking(http)
        return db.listing(owner)

    @app.post(API + "/watches")
    def add_capture(http: Request, body: AddCapture):
        db, owner = tracking(http)
        return db.add(owner, body)

    @app.get(API + "/watches/{ident}/captures")
    def watch_history(http: Request, ident: UUID):
        db, owner = tracking(http)
        return db.detail(owner, ident)

    @app.get(API + "/alerts")
    def alerts(http: Request):
        db, owner = tracking(http)
        return [dict(item, watch=w["id"]) for w in db.listing(owner)
                for item in db.detail(owner, w["id"])["alerts"] if not item["reviewed"]]

    @app.post(API + "/watches/{ident}/review")
    def review_alert(http: Request, ident: UUID, body: Review):
        db, owner = tracking(http)
        db.review(owner, ident, body.token)
        return {"ok": True}

    @app.patch(API + "/watches/{ident}")
    def watch_controls(http: Request, ident: UUID, body: Controls):
        db, owner = tracking(http)
        db.update(owner, ident, body)
        return {"ok": True}

    @app.post(API + "/watches/{ident}/schedule")
    def schedule_watch(http: Request, ident: UUID, body: Schedule):
        db, owner = tracking(http)
        db.schedule(owner, ident, body)
        return {"ok": True}

    @app.delete(API + "/watches/{ident}/schedule")
    def stop_schedule(http: Request, ident: UUID, body: Contract):
        db, owner = tracking(http)
        db.remove(owner, ident, schedule_only=True)
        return {"ok": True}

    @app.delete(API + "/watches/{ident}")
    def remove_watch(http: Request, ident: UUID, body: Contract):
        db, owner = tracking(http)
        db.remove(owner, ident)
        return {"ok": True}

    @app.get(API + "/reviews")
    def inbox(http: Request):
        return http.app.state.reviews.inbox(authenticated(http)[1] or "@local")

    @app.post(API + "/reviews/open")
    def review_link(http: Request, body: Access):
        return http.app.state.reviews.redeem(authenticated(http)[1] or "@local", body)

    @app.get(API + "/reviews/{ident}")
    def memo(http: Request, ident: UUID):
        return http.app.state.reviews.board(authenticated(http)[1] or "@local", ident)

    @app.post(API + "/reviews/{ident}")
    def revise_memo(http: Request, ident: UUID, body: Action):
        return http.app.state.reviews.board(authenticated(http)[1] or "@local", ident, body)

    @app.get(API + "/projects")
    def projects(http: Request) -> list[Project]:
        db, owner = project_workspace(http)
        return db.list_all(owner)

    @app.post(API + "/projects", status_code=201)
    def new_project(http: Request, body: NewProject) -> Project:
        db, owner = project_workspace(http)
        return db.create(owner, body)

    @app.get(API + "/projects/{ident}")
    def project(http: Request, ident: UUID) -> Project:
        db, owner = project_workspace(http)
        return db.get(owner, ident)

    @app.post(API + "/projects/{ident}/open")
    def open_project(http: Request, ident: UUID, _body: Contract) -> Project:
        db, owner = project_workspace(http)
        item = db.get(owner, ident)
        db.touch(owner, ident)
        return item

    @app.patch(API + "/projects/{ident}")
    def edit_project(http: Request, ident: UUID, body: Edit) -> Project:
        db, owner = project_workspace(http)
        item = db.get(owner, ident, body.revision)
        changes = body.model_dump(exclude_none=True, exclude={"revision"})
        return db.save(owner, item.model_copy(update=changes))

    @app.post(API + "/projects/{ident}/runs")
    def attach(http: Request, ident: UUID, body: LinkRun) -> Project:
        db, owner = project_workspace(http)
        item = db.get(owner, ident, body.revision)
        brief(http, item.source, body.run_id)
        if any(m.run_id == body.run_id for m in item.markets):
            return item
        if len(item.markets) >= 12:
            raise SharedError("market_limit", 409)
        item.markets.append(Market(run_id=body.run_id))
        return db.save(owner, item)

    @app.delete(API + "/projects/{ident}/runs/{run_id}")
    def detach(http: Request, ident: UUID, run_id: UUID, body: Revision) -> Project:
        db, owner = project_workspace(http)
        item = db.get(owner, ident, body.revision)
        item.markets.remove(item.market(run_id))
        return db.save(owner, item)

    @app.post(API + "/projects/{ident}/pins")
    def pin(http: Request, ident: UUID, body: Pin) -> Project:
        db, owner = project_workspace(http)
        item = db.get(owner, ident, body.revision)
        item.pin(body, brief(http, item.source, body.run_id))
        return db.save(owner, item)

    def language_budget(http: Request):
        accounts, user = authenticated(http)
        if accounts is None or user is None or shared is None:
            return None
        return lambda: accounts.reserve_question(
            user, shared.ai_questions_per_day, workspace_model_cap=shared.model_calls_per_day,
        )

    @app.post(API + "/{source}/discovery")
    def discover(http: Request, source: Source, body: Discovery):
        owner = authenticated(http)[1]
        if "@" in body.question or "://" in body.question:
            raise SharedError("discovery_unclear", 422)
        if not (body.use_ai or body.use_gemini):
            return discovery_draft(body.question)
        if source != "live" or not live_allowed():
            raise SharedError("translation_disabled", 403)
        try:
            assistant = runtime(http).assistant_for(owner)
            if body.use_gemini and assistant.provider != "gemini":
                raise SharedError("translation_disabled", 403)
            translated = assistant.translate(body.question, language_budget(http))
        except (ModelError, ValueError) as error:
            if str(error) in {"busy", "limit"}:
                raise SharedError("translation_limit", 429) from None
            raise SharedError("translation_unavailable", 503) from None
        if authenticated(http)[1] != owner:
            raise SharedError("signin_required", 401)
        draft = discovery_draft(body.question, translated)
        if assistant.provider == "openai":
            draft["method"] = "OpenAI"
        return draft

    @app.post(API + "/projects/{ident}/translate")
    def translate_question(http: Request, ident: UUID, body: Translation) -> Translation:
        db, owner = project_workspace(http)
        board = db.get(owner, ident)
        if board.source != "live" or not live_allowed():
            raise SharedError("translation_disabled", 403)
        try:
            draft = runtime(http).assistant_for(authenticated(http)[1]).translate(body.question, language_budget(http))
        except (ModelError, ValueError) as error:
            if isinstance(error, ModelError) and str(error) in {"busy", "limit"}:
                raise SharedError("translation_limit", 429) from None
            raise SharedError("translation_unavailable", 503) from None
        _, current = project_workspace(http)
        if owner != current:
            raise SharedError("project_not_found", 404)
        db.get(current, ident, board.revision)
        return draft

    @app.get(API + "/studio/vocabulary")
    def studio_vocabulary(http: Request):
        authenticated(http)
        return {"skills": SKILL_ALIASES, "cities": CITY_NAMES}

    def private_draft(http: Request, ident: UUID, **kwargs):
        db, owner = project_workspace(http)
        db.get(owner, ident)
        return http.app.state.studio.access(owner, ident, **kwargs)

    @app.get(API + "/projects/{ident}/studio")
    def studio_read(http: Request, ident: UUID) -> SavedDocument | None:
        return private_draft(http, ident)

    @app.post(API + "/projects/{ident}/studio")
    def studio_save(http: Request, ident: UUID, body: SaveDocument) -> SavedDocument:
        return private_draft(http, ident, save=body)

    @app.delete(API + "/projects/{ident}/studio/{version}")
    def studio_delete(http: Request, ident: UUID, version: UUID) -> None:
        private_draft(http, ident, delete=version)

    def project_samples(http: Request, ident: UUID, runs: list[UUID]):
        db, owner = project_workspace(http)
        board = db.get(owner, ident)
        source = board.source

        def permitted_samples() -> list[Sample]:
            accounts, user = authenticated(http)
            if (user or "@local") != owner:
                raise SharedError("project_not_found", 404)
            current = db.get(owner, ident, board.revision)
            for run in runs:
                current.market(run)
                if accounts is not None and accounts.owner_of(source, str(run)) != user:
                    raise SharedError("run_not_found", 404)
            samples = []
            for run in runs:
                store = authorized_run(http, source, run).store(source)
                key = str(run)
                report = read_report(store, key, "answer", source=source)
                manifest = store.manifest(key)
                policy = check_report(report, "evidence", source=source, manifest=manifest)
                public = publish_brief(report, manifest=manifest)
                samples.append(Sample(owner, public, policy, store.accepted(key)))
            return samples

        samples = permitted_samples()

        def recheck() -> None:
            if permitted_samples() != samples:
                raise SharedError("citation_changed", 409)

        return samples, recheck

    @app.get(API + "/projects/{ident}/studio/markets/{run}")
    def studio_market(http: Request, ident: UUID, run: UUID) -> Cohort:
        samples, recheck = project_samples(http, ident, [run])
        result = cohort(samples[0])
        recheck()
        return result

    @app.post(API + "/projects/{ident}/questions")
    def ask_markets(http: Request, ident: UUID, body: Question) -> Answer:
        samples, recheck = project_samples(http, ident, body.run_ids)
        result = answer(body.question, samples, validate=recheck)
        if body.use_ai:
            result.fallback = "External inference is disabled. Only verified local evidence was used."
        return result

    @app.post(API + "/decision/{kind}", response_class=Response)
    def decision(http: Request, body: DecisionRequest, kind: Literal["preview", "md", "json", "print"]) -> Response:
        reports, public = [], []
        for ref in body.markets:
            store = authorized_run(http, ref.source, ref.id).store(ref.source)
            ident = str(ref.id)
            report = read_report(store, ident, "compare", source=ref.source)
            manifest = store.manifest(ident)
            check_report(report, "evidence", source=ref.source, manifest=manifest)
            if kind != "preview":
                check_report(report, "export", source=ref.source, manifest=manifest)
            reports.append(report)
            public.append(publish_brief(report, manifest=manifest))
        memo = decide(body, reports, public)
        content = decision_markdown(memo) if kind == "md" else memo.model_dump_json(indent=2) + "\n"
        for ref, report in zip(body.markets, reports, strict=True):
            verify_delivery(http, ref.source, ref.id, report)
        headers = {}
        if kind in {"md", "json"}:
            headers["Content-Disposition"] = f'attachment; filename="market-decision.{kind}"'
        return Response(
            content,
            media_type="text/markdown" if kind == "md" else "application/json", headers=headers,
        )

    @app.get(API + "/compare")
    def compare(http: Request, left_source: Source, left_id: UUID, right_source: Source, right_id: UUID) -> Comparison:
        left = authorized_run(http, left_source, left_id)
        right = authorized_run(http, right_source, right_id)
        a, b = saved_brief(left, left_source, left_id), saved_brief(right, right_source, right_id)
        result = compare_briefs(
            a, b,
            same_source=left_source == right_source,
        )
        verify_delivery(http, left_source, left_id, a)
        verify_delivery(http, right_source, right_id, b)
        return result

    @app.post(API + "/{source}/runs/{run_id}/questions")
    def question(http: Request, source: Source, run_id: UUID, body: AskBriefRequest) -> QuestionAnswer:
        web = authorized_run(http, source, run_id)
        report = saved_brief(web, source, run_id)
        answer = web.assistant_for(authenticated(http)[1]).answer(
            report, body.question, use_ai=body.use_ai and source == "live" and live_allowed(),
            reserve_model_call=language_budget(http),
        )
        verify_delivery(http, source, run_id, report)
        return answer

    @app.get(API + "/{source}/runs/{run_id}/evidence/{finding_id}")
    def evidence(
        http: Request, source: Source, run_id: UUID, finding_id: str,
    ) -> EvidenceResponse:
        store = authorized_run(http, source, run_id).store(source)
        report = read_report(store, str(run_id), "evidence", source=source)
        response = EvidenceResponse.model_validate(finding_evidence(store, str(run_id), finding_id, source=source))
        verify_delivery(http, source, run_id, report)
        return response

    @app.get(API + "/{source}/runs/{run_id}/export/{format_name}", response_class=Response)
    def export(
        http: Request, source: Source, run_id: UUID, format_name: Literal["md", "json"],
    ) -> Response:
        store = authorized_run(http, source, run_id).store(source)
        report = read_report(store, str(run_id), "export", source=source)
        content = render_export(store, str(run_id), format_name, source=source)
        verify_delivery(http, source, run_id, report)
        mime = "text/markdown" if format_name == "md" else "application/json"
        return Response(
            content, media_type=mime,
            headers={"Content-Disposition": f'attachment; filename="talent-brief-{run_id}.{format_name}"'},
        )

    @app.get("/api/{unmatched:path}", include_in_schema=False)
    def unknown_api(unmatched: str) -> JSONResponse:
        return _error("endpoint_not_found", 404)

    build = dist or Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (build / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=build / "assets"), name="assets")

    @app.get("/scout.svg", include_in_schema=False)
    def mark() -> Response:
        path = build / "scout.svg"
        return FileResponse(path) if path.is_file() else Response(status_code=404)

    @app.get("/robots.txt", include_in_schema=False)
    def robots() -> Response:
        return Response("User-agent: *\nDisallow: /api/\nDisallow: /runs/\n", media_type="text/plain")

    @app.get("/{path:path}", include_in_schema=False)
    def workspace(path: str) -> Response:
        index = build / "index.html"
        if not index.is_file():
            return Response("Build the frontend or open the Vite dev server.", status_code=503)
        if policy.OFFLINE_TESTS:
            page = index.read_text("utf-8").replace("<head>", '<head><meta name="offline-test">', 1)
            return Response(page, media_type="text/html", headers={"Cache-Control": "no-store"})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app(shared=SharedConfig.from_env())
