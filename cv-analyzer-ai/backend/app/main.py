"""FastAPI application entry point: `uvicorn app.main:app --reload`."""

import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.agents.cache import AgentResultCache
from app.api import api_router
from app.config import get_settings
from app.exceptions import AnalysisError, AppError
from app.ml.catalog import load_role_catalog
from app.ml.role_model import load_or_train
from app.models.analysis import ErrorDetail, ErrorResponse
from app.services.ai_service import AIService
from app.utils.logger import configure_logging, get_logger, request_id_var

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger("app")


class RequestContextMiddleware:
    """Assigns a request ID, logs request start/finish and exposes `X-Request-ID`."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        logger.info("request_started", extra={"method": scope["method"], "path": scope["path"]})

        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                message.setdefault("headers", [])
                message["headers"].append((b"x-request-id", request_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            # Handled here (inside the CORS middleware) so the browser still receives CORS
            # headers and a sanitized JSON body instead of an opaque network error.
            logger.exception("unhandled_error", extra={"error_type": type(exc).__name__})
            if not response_started:
                generic = AppError()
                response = _error_response(500, generic.code, generic.message)
                await response(scope, receive, send_wrapper)
        finally:
            logger.info(
                "request_finished",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status_code": status_code,
                    "duration_ms": int((time.perf_counter() - started) * 1000),
                },
            )
            request_id_var.reset(token)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.ai_service = AIService(settings)
    app.state.agent_cache = AgentResultCache(settings.agent_cache_ttl_seconds, settings.agent_cache_max_entries)
    # Load the persisted ML model, or train it (milliseconds) if missing/stale.
    app.state.role_model = load_or_train(settings.ml_model_dir, load_role_catalog())
    if not settings.ai_configured:
        logger.warning("ai_not_configured", extra={"hint": "Set ANTHROPIC_API_KEY in backend/.env"})
    logger.info("application_started", extra={"model": settings.anthropic_model, "cors_origins": settings.cors_origins})
    yield
    await app.state.ai_service.close()


def _error_response(status_code: int, code: str, message: str, **extra: object) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message), request_id=request_id_var.get(), **extra)  # type: ignore[arg-type]
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json", exclude_none=True))


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "AI-powered CV and job description matching by six cooperating agents: CV Parsing, "
            "Job Description Analysis, Matching and Evaluation, Machine Learning (scikit-learn), "
            "Career Development and Export System (PDF/DOCX), coordinated by an orchestrator. "
            "The match score is computed deterministically from the agents' structured output."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # Middleware added last runs first: CORS wraps everything, including error responses.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )

    @app.exception_handler(AnalysisError)
    async def analysis_error_handler(_: Request, exc: AnalysisError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, agent_statuses=exc.agent_statuses)

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        logger.info("request_rejected", extra={"error_code": exc.code, "status_code": exc.status_code})
        return _error_response(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({str(err["loc"][-1]) for err in exc.errors() if err.get("loc")})
        message = f"Invalid request. Please check: {', '.join(fields)}." if fields else "Invalid request."
        return _error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error", message)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error_response(exc.status_code, "http_error", str(exc.detail))

    app.include_router(api_router)
    return app


app = create_app()
