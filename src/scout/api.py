"""Local, same-origin HTTP entry point for the React workspace."""

import mimetypes
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, StringConstraints
from starlette.datastructures import MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .contracts import Contract, Finding, MarketBrief
from .evidence import InvalidSavedBrief, fingerprint
from .render import ReportUnavailable, finding_evidence, render_export
from .runtime import ProviderSetupError
from .service import ServiceError
from .state import RunSnapshot
from .web_runtime import STORAGE_ERRORS, Activity, Source, WebRuntime

API = "/api/v1"
_MUTATION_LIMIT = 65_536
_INTERRUPT = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
_ANSWER = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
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
    "invalid_request": 422,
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


class CancelRequest(Contract):
    interrupt_id: _INTERRUPT


class ResumeRequest(CancelRequest):
    answers: dict[Annotated[str, StringConstraints(min_length=1, max_length=120)], _ANSWER] = Field(
        min_length=1, max_length=3,
    )


class Accepted(Contract):
    run_id: str


class SettingsView(Contract):
    live_configured: bool


class RunView(Contract):
    run: RunSnapshot | None = None
    activity: Activity
    read_only: bool = False


class EvidencePay(Contract):
    disclosed: bool
    currency: str | None
    annual_midpoint: float | None
    source: str | None
    assumed_full_time_hours: int | None
    exclusion_reason: str | None


class EvidenceSkill(Contract):
    label: str
    requirement: Literal["required", "preferred", "mentioned"]


class EvidencePosting(Contract):
    posting_id: str
    title: str
    employer: str | None
    posted_at: str | None
    url: str | None
    pay: EvidencePay | None = None
    verified_skills: list[EvidenceSkill] | None = None


class EvidenceResponse(Contract):
    run_id: str
    finding: Finding
    postings: list[EvidencePosting]


def _error(code: str, status: int) -> JSONResponse:
    return JSONResponse({"error": {"code": code}}, status_code=status)


def _check_mutation(request: Request) -> JSONResponse | None:
    if request.headers.get("x-scout-request") != "1":
        return _error("request_denied", 403)
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        return _error("request_denied", 403)
    content_type = request.headers.get("content-type", "").partition(";")[0]
    if content_type.lower().strip() != "application/json":
        return _error("json_required", 415)
    size = request.headers.get("content-length", "")
    if not size.isascii() or not size.isdecimal():
        return _error("length_required", 411)
    if len(size) > 6 or int(size) > _MUTATION_LIMIT:
        return _error("body_too_large", 413)
    return None


class WebBoundary:
    """Apply the local HTTP boundary without buffering disconnected requests."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        is_api = path.startswith("/api/")

        async def send_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Content-Security-Policy"] = _CSP
                if is_api:
                    headers["Cache-Control"] = "no-store"
                elif message["status"] in {200, 304} and path.startswith("/assets/"):
                    headers["Cache-Control"] = "public, max-age=31536000, immutable"
            await send(message)

        if is_api and scope["method"] == "POST":
            denial = _check_mutation(Request(scope))
            if denial is not None:
                await denial(scope, receive, send_headers)
                return
        await self.app(scope, receive, send_headers)


def create_app(directory: Path | None = None, dist: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        root = directory or Path(os.environ.get("SCOUT_DATA_DIR", "data")).resolve()
        app.state.scout = WebRuntime(root)
        try:
            yield
        finally:
            app.state.scout.close()

    app = FastAPI(
        title="Talent Market Scout", version="1", lifespan=lifespan,
        openapi_url="/api/openapi.json", docs_url=None, redoc_url=None,
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    app.add_middleware(WebBoundary)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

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

    @app.exception_handler(InvalidSavedBrief)
    async def saved_brief_error(_request, error):
        return _error(str(error), 500)

    async def storage_error(_request, _error_value):
        return _error("storage_unavailable", 503)

    for exception in STORAGE_ERRORS:
        app.add_exception_handler(exception, storage_error)

    def runtime(request: Request) -> WebRuntime:
        return request.app.state.scout

    @app.get(API + "/settings")
    def settings(http: Request) -> SettingsView:
        return SettingsView(live_configured=runtime(http).live_configured())

    @app.post(API + "/{source}/runs", status_code=202)
    def start(http: Request, source: Source, body: StartRequest) -> Accepted:
        web = runtime(http)
        run_id = str(body.run_id)
        service = web.service(source)
        web.submit(
            (source, run_id), "start", fingerprint(body.request),
            lambda progress: service.start(body.request, run_id=run_id, on_progress=progress),
        )
        return Accepted(run_id=run_id)

    @app.get(API + "/{source}/runs/{run_id}")
    def get_run(http: Request, source: Source, run_id: UUID) -> RunView:
        web = runtime(http)
        key = (source, str(run_id))
        activity = web.activity(key)
        if activity.active:
            return RunView(activity=activity)
        try:
            run = web.service(source).inspect(key[1])
        except ProviderSetupError:
            try:
                brief = web.store(source).brief(key[1])
            except ServiceError:
                brief = None
            if brief is None:
                raise
            run = RunSnapshot(
                run_id=brief.run_id, status=brief.status, stage="brief_saved", scope=brief.scope,
                as_of_utc=brief.run_notes.as_of_utc, brief_available=True,
            )
            return RunView(run=run, activity=activity, read_only=True)
        except ServiceError as error:
            if activity.error_code and str(error) == "run_not_found":
                return RunView(activity=activity)
            raise
        return RunView(run=run, activity=activity)

    @app.post(API + "/{source}/runs/{run_id}/resume", status_code=202)
    def resume(http: Request, source: Source, run_id: UUID, body: ResumeRequest) -> Accepted:
        web = runtime(http)
        ident = str(run_id)
        service = web.service(source)
        web.submit(
            (source, ident), "resume", fingerprint(body.model_dump()),
            lambda progress: service.resume(
                ident, body.interrupt_id, body.answers, on_progress=progress,
            ),
        )
        return Accepted(run_id=ident)

    @app.post(API + "/{source}/runs/{run_id}/cancel", status_code=202)
    def cancel(http: Request, source: Source, run_id: UUID, body: CancelRequest) -> Accepted:
        web = runtime(http)
        ident = str(run_id)
        service = web.service(source)
        web.submit(
            (source, ident), "cancel", fingerprint(body.interrupt_id),
            lambda _progress: service.cancel(ident, body.interrupt_id),
        )
        return Accepted(run_id=ident)

    @app.post(API + "/{source}/runs/{run_id}/recover", status_code=202)
    def recover(http: Request, source: Source, run_id: UUID, _body: Contract) -> Accepted:
        web = runtime(http)
        ident = str(run_id)
        service = web.service(source)
        web.submit(
            (source, ident), "recover", "recover",
            lambda progress: service.recover(ident, on_progress=progress),
        )
        return Accepted(run_id=ident)

    @app.get(API + "/{source}/runs/{run_id}/brief")
    def brief(http: Request, source: Source, run_id: UUID) -> MarketBrief:
        report = runtime(http).store(source).brief(str(run_id))
        if report is None:
            raise ServiceError("brief_not_available")
        return report

    @app.get(API + "/{source}/runs/{run_id}/evidence/{finding_id}")
    def evidence(
        http: Request, source: Source, run_id: UUID, finding_id: str,
    ) -> EvidenceResponse:
        store = runtime(http).store(source)
        return EvidenceResponse.model_validate(finding_evidence(store, str(run_id), finding_id))

    @app.get(API + "/{source}/runs/{run_id}/export/{format_name}", response_class=Response)
    def export(
        http: Request, source: Source, run_id: UUID, format_name: Literal["md", "json"],
    ) -> Response:
        content = render_export(runtime(http).store(source), str(run_id), format_name)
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
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
