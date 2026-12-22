"""Versioned HTTP boundary around the shared synchronous analysis service.

Run: uvicorn services.api.app:create_app --factory --host 127.0.0.1 --port 8000
"""

import os
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from typing import Annotated, Any, Literal, cast
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Select, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from services.api.analysis import analyze_call
from services.api.analytics.router import analytics_router
from services.api.auth import Authenticator, Principal
from services.api.datasets.router import datasets_router
from services.api.db.models import Base, Call, Job
from services.api.db.repository import erase_call
from services.api.model_deploy.contracts import ServingPlan
from services.api.model_deploy.router import model_deploy_router
from services.api.model_deploy.service import serving_plan
from services.api.model_families.router import model_families_router
from services.api.review_queue.router import review_queue_router
from services.api.routes.call_reviews import call_reviews_router
from services.api.routes.jobs import jobs_router
from services.api.routes.reviews import reviews_router
from services.api.routes.workspace import workspace_router
from services.api.schemas import (
    CallItem,
    CallPage,
    Dashboard,
    ErrorResponse,
    Health,
    Identity,
    JobStatus,
    Report,
)
from services.api.security.ratelimit import Limiter
from services.api.security.redaction import install_log_redaction
from services.api.security.router import security_router
from services.api.settings import ApiSettings
from services.api.training.router import training_router
from services.coaching.router import coaching_router
from services.observability.router import observability_router
from services.observability.tracing import bind_tenant, correlation, record
from services.serving.asr import AsrServing, CallSelection, batch_serving
from services.streaming.asr import ASRPort, GovernedWhisper, LocalWhisper
from services.streaming.assistant import AssistFactory, assist_factory_from_env
from services.streaming.broker import LiveBroker
from services.streaming.contracts import LiveEvent, SocketAuth, SocketMessage
from services.streaming.routes import live_routers
from services.streaming.settings import LiveSettings
from services.workers.jobs import owned_job
from services.workers.settings import QueueSettings
from services.workers.storage import AudioStore
from src.agents.coaching import Coach, LLMCoach, TemplateCoach
from src.database.connection import get_engine, init_db, session_scope
from src.database.models import CallRecord
from src.database.scope import database_identity
from src.graph.state import CallReport, QAScoreResult, TranscriptionResult
from src.services.asr_selection import asr_selection
from src.services.contracts import AnalysisPort, AnalysisRequest
from src.services.job_execution import JobExecution, job_execution
from src.utils.audio import detect_audio_format, validate_audio_file
from src.utils.audio_workspace import audio_workspace

ERROR_MESSAGES = {
    409: ("conflict", "This request conflicts with the current resource state"),
    400: ("invalid_request", "The request could not be read"),
    401: ("unauthenticated", "A valid bearer token is required"),
    403: ("forbidden", "User access has not been enabled"),
    404: ("not_found", "The requested resource was not found"),
    405: ("method_not_allowed", "This method is not supported"),
    413: ("upload_too_large", "The audio upload exceeds the configured limit"),
    415: ("unsupported_audio", "A supported audio file is required"),
    422: ("invalid_input", "Request fields did not pass validation"),
    429: ("analysis_busy", "Analysis is busy; try again later"),
    500: ("internal_error", "The request could not be completed"),
    502: ("analysis_failed", "Analysis could not be completed"),
    503: ("unavailable", "The required service is not ready"),
}


CSP_POLICY = (
    "default-src 'self'; script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; connect-src 'self' ws: wss:; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
PERMISSIONS_POLICY = "microphone=(self), camera=(), geolocation=()"


def security_headers(*, hsts_enabled: bool) -> dict[str, str]:
    """The one definition of the hardening headers on every HTTP response of this API."""
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": CSP_POLICY,
        "Permissions-Policy": PERMISSIONS_POLICY,
    }
    if hsts_enabled:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return headers


# Set only by the boundary, so a route can neither duplicate nor weaken them.
_OWNED_HEADERS = frozenset(
    name.lower().encode() for name in (*security_headers(hsts_enabled=True), "X-Request-ID")
)


def error_response(status: int, request_id: str, retry_after: int = 1) -> JSONResponse:
    code, message = ERROR_MESSAGES.get(status, ERROR_MESSAGES[500])
    headers = {"Cache-Control": "no-store", "X-Request-ID": request_id}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if status in {429, 503}:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id,
                "retryable": status in {429, 502, 503},
            }
        },
        status_code=status,
        headers=headers,
    )


class RateLimitError(Exception):
    def __init__(self, wait: int) -> None:
        super().__init__(wait)
        self.wait = wait


class Boundary:
    """Authenticate before multipart parsing; cap even chunked request bodies."""

    def __init__(
        self,
        app: ASGIApp,
        auth: Authenticator,
        max_body: int,
        limiter: Limiter,
        *,
        hsts_enabled: bool = False,
    ) -> None:
        self.app, self.auth, self.max_body, self.limiter = app, auth, max_body, limiter
        self.hsts_enabled = hsts_enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                address = str((scope.get("client") or ("unknown",))[0])
                if self.limiter.blocked_address(address):
                    await send({"type": "websocket.close", "code": 1008})
                    return
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        state["request_id"] = str(uuid4())
        if not (scope["path"] == "/api/v1" or scope["path"].startswith("/api/v1/")):
            await self._handle(scope, receive, send, state)
            return
        # STEP_39: one content-free request span; the correlation ID is the request ID unless
        # the handler adopts a durable job ID so the worker continues the same trace.
        seen = {"code": 500}

        async def observed_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                seen["code"] = int(message["status"])
            await send(message)

        started_wall, started_clock = time.time(), time.perf_counter()
        with correlation(state["request_id"]):
            try:
                await self._handle(scope, receive, observed_send, state)
            finally:
                route = getattr(scope.get("route"), "path", None)
                record(
                    "request",
                    "http",
                    (time.perf_counter() - started_clock) * 1000,
                    status="error" if seen["code"] >= 500 else "ok",
                    started_at=started_wall,
                    route=route if isinstance(route, str) else "unmatched",
                    method=scope["method"],
                    http_status=seen["code"],
                    request_id=state["request_id"],
                )

    async def _handle(
        self, scope: Scope, receive: Receive, send: Send, state: dict[str, Any]
    ) -> None:
        started = False

        async def checked_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() not in _OWNED_HEADERS
                ]
                headers += [
                    (name.lower().encode(), value.encode())
                    for name, value in security_headers(hsts_enabled=self.hsts_enabled).items()
                ]
                headers.append((b"x-request-id", state["request_id"].encode()))
                message["headers"] = headers
            await send(message)

        consumed = 0

        async def checked_receive() -> Message:
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > self.max_body:
                    raise HTTPException(413)
            return message

        try:
            if scope["path"] == "/api/v1" or scope["path"].startswith("/api/v1/"):
                request = Request(scope)
                address = str((scope.get("client") or ("unknown",))[0])
                if wait := self.limiter.blocked_address(address):
                    raise RateLimitError(wait)
                try:
                    identity = await run_in_threadpool(
                        self.auth.authenticate, request.headers.get("authorization", "")
                    )
                except StarletteHTTPException as exc:
                    if exc.status_code == 401:
                        self.limiter.failed_auth(address)
                    raise
                if wait := self.limiter.request(
                    identity.tenant_id, identity.user_id, scope["method"]
                ):
                    raise RateLimitError(wait)
                state["principal"] = identity
                bind_tenant(identity.tenant_id)
                length = request.headers.get("content-length")
                if length is not None:
                    try:
                        size = int(length)
                    except ValueError as exc:
                        raise HTTPException(400) from exc
                    if size < 0:
                        raise HTTPException(400)
                    if size > self.max_body:
                        raise HTTPException(413)
            await self.app(scope, checked_receive, checked_send)
        # Early errors use checked_send too: a refused request is as hardened as an answered one.
        except RateLimitError as exc:
            await error_response(429, state["request_id"], exc.wait)(scope, receive, checked_send)
        except StarletteHTTPException as exc:
            if started:
                raise
            await error_response(exc.status_code, state["request_id"])(scope, receive, checked_send)
        except SQLAlchemyError:
            if started:
                raise
            await error_response(503, state["request_id"])(scope, receive, checked_send)
        except Exception:
            if started:
                raise
            await error_response(500, state["request_id"])(scope, receive, checked_send)


_bearer = HTTPBearer(auto_error=False)


def principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    # The ASGI boundary verifies the token before any request body is parsed.
    return cast(Principal, request.state.principal)


PrincipalDependency = Annotated[Principal, Depends(principal)]


def coach_from_env() -> Coach:
    """Template coach by default; COACHING_DRAFTER=llm uses the verified-local Ollama model."""
    if os.getenv("COACHING_DRAFTER", "template") == "llm":
        from src.utils.llm_factory import get_llm

        return LLMCoach(lambda: get_llm("ollama", timeout=60), provider="ollama")
    return TemplateCoach()


def create_app(
    settings: ApiSettings | None = None,
    engine: Engine | None = None,
    analysis_factory: Callable[[], AnalysisPort] | None = None,
    queue_settings: QueueSettings | None = None,
    live_settings: LiveSettings | None = None,
    live_asr: ASRPort | None = None,
    live_assist: AssistFactory | None = None,
    coaching_coach: Callable[[], Coach] | None = None,
) -> FastAPI:
    settings = settings or ApiSettings.from_env()
    owned_engine = engine is None
    if engine is None and settings.database_url:
        engine = get_engine(settings.database_url)
    if engine is not None and engine.dialect.name != "postgresql":
        raise ValueError("The authenticated API requires PostgreSQL tenant isolation")
    auth = Authenticator(settings, engine)
    analysis: AnalysisPort | None = None
    gate = BoundedSemaphore(1)
    live_settings = live_settings or LiveSettings.from_env()
    batch_asr: AsrServing | None = None
    governed: GovernedWhisper | None = None

    def asr_plan(tenant: str) -> ServingPlan:
        if engine is None:
            return ServingPlan(family="asr")
        with session_scope(engine, tenant_id=tenant) as session:
            return serving_plan(session, tenant, "asr")

    if live_asr is None and live_settings.enabled and live_settings.model_path:
        local = LocalWhisper(
            live_settings.model_path,
            device=live_settings.asr_device,
            language=live_settings.asr_language,
        )
        # Without a database there is no ledger to follow, so the configured model serves.
        governed = GovernedWhisper(
            local,
            asr_plan,
            refresh_seconds=float(os.getenv("ASR_PLAN_REFRESH_SECONDS", "15")),
        )
    if live_assist is None and live_settings.enabled and live_settings.assist_enabled:
        live_assist = assist_factory_from_env()
    live = LiveBroker(live_settings, live_asr or governed, live_assist)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await live.close()
            if engine is not None and owned_engine:
                engine.dispose()

    openapi_url = (
        None if (settings.auth_configured and not settings.expose_openapi) else "/openapi.json"
    )
    app = FastAPI(
        title="Adaptive Call Center Intelligence",
        version="0.9.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    install_log_redaction()
    limiter = Limiter(settings.rate_limits)
    app.add_middleware(
        Boundary,
        auth=auth,
        max_body=settings.max_upload_bytes + 65536,
        limiter=limiter,
        hsts_enabled=settings.hsts_enabled,
    )
    app.state.live_broker = live

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error_response(exc.status_code, request.state.request_id)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(422, request.state.request_id)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        return error_response(503, request.state.request_id)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return error_response(500, request.state.request_id)

    @app.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok")

    @app.get("/ready", response_model=Health, responses={503: {"model": ErrorResponse}})
    def ready() -> Health:
        if engine is None or not settings.auth_configured:
            raise HTTPException(503)
        try:
            init_db(engine)
        except RuntimeError as exc:
            raise HTTPException(503) from exc
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return Health(status="ready")

    router = APIRouter(
        prefix="/api/v1", responses={status: {"model": ErrorResponse} for status in ERROR_MESSAGES}
    )

    def db() -> Engine:
        if engine is None:
            raise HTTPException(503)
        return engine

    live_http, live_sockets = live_routers(live, db, settings.platform_operator_ids, limiter)
    router.include_router(live_http, dependencies=[Depends(principal)])
    app.include_router(live_sockets)

    def call_query(identity: Principal) -> Select[tuple[Call]]:
        query = select(Call).where(Call.tenant_id == identity.tenant_id)
        if identity.owner_filter:
            query = query.where(Call.owner_user_id == identity.owner_filter)
        return query

    def read_report(call_id: UUID, identity: Principal) -> CallReport:
        with session_scope(db(), tenant_id=identity.tenant_id) as session:
            call = session.scalar(call_query(identity).where(Call.id == str(call_id)))
            if call is None:
                raise HTTPException(404)
            record = session.scalar(
                select(CallRecord).where(CallRecord.call_id == call.legacy_call_id)
            )
            if record is None or record.report_json is None:
                raise HTTPException(404)
            return CallReport.model_validate_json(record.report_json)

    @router.get("/me", response_model=Identity)
    def me(identity: PrincipalDependency) -> Identity:
        return Identity(
            tenant_id=UUID(identity.tenant_id),
            user_id=UUID(identity.user_id),
            role=cast(Any, identity.role),
        )

    @router.get("/calls", response_model=CallPage)
    def calls(
        identity: PrincipalDependency,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
        status: Literal["completed", "failed", "flagged_for_review"] | None = None,
        language: Annotated[str | None, Query(max_length=30)] = None,
        sort: Literal["processed_at", "qa_score"] = "processed_at",
        direction: Literal["asc", "desc"] = "desc",
    ) -> CallPage:
        with session_scope(db(), tenant_id=identity.tenant_id) as session:
            query = call_query(identity)
            if status is not None:
                query = query.where(Call.status == status)
            if language is not None:
                query = query.where(Call.language == language)
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            column = Call.qa_score if sort == "qa_score" else Call.processed_at
            ordering = column.asc() if direction == "asc" else column.desc()
            items = session.scalars(
                query.order_by(ordering.nulls_last(), Call.id).limit(limit).offset(offset)
            )
            return CallPage(
                items=[CallItem.model_validate(item) for item in items],
                total=total,
                limit=limit,
                offset=offset,
            )

    @router.get("/calls/{call_id}", response_model=CallItem)
    def call_detail(call_id: UUID, identity: PrincipalDependency) -> CallItem:
        with session_scope(db(), tenant_id=identity.tenant_id) as session:
            call = session.scalar(call_query(identity).where(Call.id == str(call_id)))
            if call is None:
                raise HTTPException(404)
            return CallItem.model_validate(call)

    effective_queue_settings = queue_settings or QueueSettings.from_env()

    @router.delete("/calls/{call_id}", status_code=204)
    def delete_call(call_id: UUID, identity: PrincipalDependency) -> Response:
        if identity.role != "admin":
            raise HTTPException(403)
        storage = AudioStore(effective_queue_settings) if effective_queue_settings else None
        with session_scope(db(), tenant_id=identity.tenant_id) as session:
            call = session.scalar(
                select(Call)
                .where(Call.id == str(call_id), Call.tenant_id == identity.tenant_id)
                .with_for_update()
            )
            if call is None:
                raise HTTPException(404)
            if call.legal_hold:
                raise HTTPException(409)
            result = erase_call(session, identity.tenant_id, call, storage=storage)
            # Metadata-only audit event: never include transcript or caller PII.
            import json as _json
            from datetime import datetime as _datetime

            audit_table = Base.metadata.tables["audit_log"]
            session.execute(
                audit_table.insert().values(
                    tenant_id=identity.tenant_id,
                    call_id=str(call_id),
                    action="call_erased",
                    user=identity.user_id,
                    timestamp=_datetime.now(),
                    details=_json.dumps(
                        {
                            "deleted_objects": len(result.deleted_object_keys),
                            "failed_objects": len(result.failed_objects),
                            "scrubbed_eval_items": result.scrubbed_eval_items,
                        }
                    ),
                )
            )
        if result.failed_objects:
            raise HTTPException(502)
        return Response(status_code=204)

    @router.get("/calls/{call_id}/transcript", response_model=TranscriptionResult)
    def transcript(call_id: UUID, identity: PrincipalDependency) -> TranscriptionResult:
        return read_report(call_id, identity).transcription

    @router.get("/calls/{call_id}/qa", response_model=QAScoreResult)
    def qa(call_id: UUID, identity: PrincipalDependency) -> QAScoreResult:
        return read_report(call_id, identity).qa_scores

    @router.get("/calls/{call_id}/report", response_model=Report)
    def report(call_id: UUID, identity: PrincipalDependency) -> Report:
        return Report.from_report(
            read_report(call_id, identity), include_synthetic_emotion=settings.synthetic_data
        )

    @router.get(
        "/calls/{call_id}/report.pdf",
        response_class=Response,
        responses={200: {"content": {"application/pdf": {}}}},
    )
    def pdf(call_id: UUID, identity: PrincipalDependency) -> Response:
        from src.agents.report import generate_report_pdf

        return Response(
            generate_report_pdf(read_report(call_id, identity)),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="report-{call_id}.pdf"'},
        )

    @router.get("/dashboard", response_model=Dashboard)
    def dashboard(identity: PrincipalDependency) -> Dashboard:
        with session_scope(db(), tenant_id=identity.tenant_id) as session:
            rows = session.execute(
                select(
                    Call.status, func.count(), func.sum(Call.qa_score), func.count(Call.qa_score)
                )
                .where(Call.id.in_(call_query(identity).with_only_columns(Call.id)))
                .group_by(Call.status)
            ).all()
            counts = {row[0]: row[1] for row in rows}
            count_scores = sum(row[3] for row in rows)
            return Dashboard(
                total_calls=sum(counts.values()),
                completed=counts.get("completed", 0),
                failed=counts.get("failed", 0),
                flagged_for_review=counts.get("flagged_for_review", 0),
                average_qa_score=sum(row[2] or 0 for row in rows) / count_scores
                if count_scores
                else None,
                scope="owned_calls" if identity.owner_filter else "tenant",
            )

    @router.get("/jobs/{job_id}", response_model=JobStatus)
    def job(job_id: UUID, identity: PrincipalDependency) -> JobStatus:
        durable = owned_job(db(), identity, str(job_id))
        if durable is not None:
            return durable
        with session_scope(db(), tenant_id=identity.tenant_id) as session:
            item = session.scalar(
                select(Job).where(
                    Job.id == str(job_id),
                    Job.tenant_id == identity.tenant_id,
                    Job.call_id.in_(call_query(identity).with_only_columns(Call.id)),
                )
            )
            if item is None:
                raise HTTPException(404)
            return JobStatus(
                id=UUID(item.id),
                call_id=UUID(item.call_id),
                status=item.status,
                attempts=item.attempts,
            )

    def invoke(
        path: Path, caller: str | None, department: str | None, identity: Principal
    ) -> Report:
        nonlocal analysis, batch_asr
        if not gate.acquire(blocking=False):
            raise HTTPException(429)
        try:
            # One governed model at a time: this process has a smaller memory limit than a worker.
            batch_asr = batch_asr or batch_serving(max_loaded=1)
            call_id = uuid4()
            selection = CallSelection(
                batch_asr,
                asr_plan(identity.tenant_id),
                tenant=identity.tenant_id,
                routing_key=str(call_id),
            )

            def keep_model(session: Session, report: CallReport) -> None:
                call = session.get(Call, str(call_id))
                if call is not None and selection.current is not None:
                    call.model_version_id = selection.current.model_version_id

            with (
                database_identity(identity.tenant_id, identity.user_id),
                audio_workspace(path.parent),
                job_execution(JobExecution(call_id, keep_model)),
                asr_selection(selection),
            ):
                if analysis is None:
                    if analysis_factory is not None:
                        analysis = analysis_factory()
                    else:
                        from src.graph.workflow import compile_workflow
                        from src.security.audit import AuditLogger
                        from src.services.analysis import AnalysisService
                        from src.utils.config import load_config

                        analysis = AnalysisService(
                            compile_workflow(load_config(), db_engine=db()),
                            db(),
                            AuditLogger(engine=db()),
                        )
                result = analyze_call(
                    analysis, AnalysisRequest(path, caller, department, downloads=False)
                )
                return Report.from_report(result)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(502) from exc
        finally:
            gate.release()

    @router.post("/calls/analyze", response_model=Report, status_code=201)
    async def analyze(
        identity: PrincipalDependency,
        audio: Annotated[UploadFile, File()],
        caller_id: Annotated[str | None, Form(max_length=255)] = None,
        department: Annotated[str | None, Form(max_length=255)] = None,
    ) -> Report:
        try:
            data = await audio.read(settings.max_upload_bytes + 1)
            if len(data) > settings.max_upload_bytes:
                raise HTTPException(413)
            if not validate_audio_file(data, "upload").is_valid:
                raise HTTPException(415)
            with TemporaryDirectory(prefix="project28-api-") as folder:
                path = Path(folder) / f"{uuid4()}.{detect_audio_format(data)}"
                path.write_bytes(data)
                return await run_in_threadpool(invoke, path, caller_id, department, identity)
        finally:
            await audio.close()

    router.include_router(
        jobs_router(db, effective_queue_settings, settings.max_upload_bytes),
        dependencies=[Depends(principal)],
    )
    router.include_router(reviews_router(db), dependencies=[Depends(principal)])
    router.include_router(call_reviews_router(db), dependencies=[Depends(principal)])
    router.include_router(
        workspace_router(db, call_query, settings.synthetic_data, live_settings.enabled),
        dependencies=[Depends(principal)],
    )
    router.include_router(analytics_router(db, call_query), dependencies=[Depends(principal)])
    router.include_router(
        coaching_router(db, coaching_coach or coach_from_env), dependencies=[Depends(principal)]
    )
    router.include_router(review_queue_router(db), dependencies=[Depends(principal)])
    router.include_router(datasets_router(db), dependencies=[Depends(principal)])
    router.include_router(training_router(db), dependencies=[Depends(principal)])
    router.include_router(model_deploy_router(db), dependencies=[Depends(principal)])
    router.include_router(model_families_router(db), dependencies=[Depends(principal)])
    router.include_router(security_router(db, settings), dependencies=[Depends(principal)])
    router.include_router(
        observability_router(db, settings.platform_operator_ids),
        dependencies=[Depends(principal)],
    )
    app.include_router(router)
    review_assets = Path(__file__).resolve().parents[2] / "apps/web/dist"
    if review_assets.is_dir():
        app.mount("/review-ui", StaticFiles(directory=review_assets, html=True), name="review-ui")
    workspace_assets = Path(__file__).resolve().parents[2] / "apps/web/dist-workspace"
    if workspace_assets.is_dir():
        app.mount(
            "/workspace", StaticFiles(directory=workspace_assets, html=True), name="workspace"
        )
    # WebSocket frames are not inferred by OpenAPI; publish their actual Pydantic contracts.
    schema = app.openapi()
    for contract in (LiveEvent, SocketAuth, SocketMessage):
        definition = contract.model_json_schema(ref_template="#/components/schemas/{model}")
        schema["components"]["schemas"].update(definition.pop("$defs", {}))
        schema["components"]["schemas"][contract.__name__] = definition
    schema["x-live-websocket"] = {
        "path": "/api/v1/live/socket/{room_id}",
        "authentication": "SocketAuth: single-use HTTP-issued ticket in first text frame",
        "client_frame": "SocketMessage",
        "server_frame": "LiveEvent",
        "media": "WebRTC peer audio; separate authorized HTTP PCM capture; no binary WS media",
    }
    return app
