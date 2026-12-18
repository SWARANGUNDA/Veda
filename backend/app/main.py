"""FastAPI entrypoint for VEDA Phase 1 (health + authenticated bilingual chat)."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import secrets
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.adapters.llm import LLMProviderError
from backend.app.agents.orchestrator import ChatOrchestrator
from backend.app.config import Settings, get_settings
from backend.app.db import ensure_data_dir
from backend.app.policy import PolicyViolationError, redact_secrets
from backend.app.schemas import (
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
)

logger = logging.getLogger("veda.api")


def _error_json(
    *,
    status_code: int,
    code: str,
    message: str,
    correlation_id: str,
    detail: object | None = None,
    retryable: bool = False,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            detail=detail,
            correlation_id=correlation_id,
            retryable=retryable,
        )
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


async def _run_with_disconnect_cancellation(request: Request, coro):
    """Cancel an in-flight async coroutine if the HTTP client disconnects."""
    task = asyncio.create_task(coro)
    try:
        while not task.done():
            if await request.is_disconnected():
                task.cancel()
                break
            done, _ = await asyncio.wait({task}, timeout=0.15)
            if done:
                break
        return await task
    except asyncio.CancelledError:
        if not task.done():
            task.cancel()
        raise


def create_app(
    settings: Settings | None = None,
    orchestrator: ChatOrchestrator | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    orch = orchestrator or ChatOrchestrator(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        ensure_data_dir(cfg.database_url)
        yield

    app = FastAPI(
        title="VEDA API",
        version="0.1.0",
        description="Voice Enabled Digital Assistant — Phase 1 Local Text Slice",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.orchestrator = orch

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
    )

    @app.middleware("http")
    async def attach_correlation_id(request: Request, call_next):
        corr_id = request.headers.get("X-Correlation-ID") or uuid.uuid4().hex[:12]
        request.state.correlation_id = corr_id
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = corr_id
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        corr_id = getattr(request.state, "correlation_id", uuid.uuid4().hex[:12])
        return _error_json(
            status_code=422,
            code="invalid_payload",
            message="Request validation failed.",
            detail=jsonable_encoder(exc.errors()),
            correlation_id=corr_id,
            retryable=False,
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        corr_id = getattr(request.state, "correlation_id", uuid.uuid4().hex[:12])
        code = "unauthorized" if exc.status_code == 401 else "http_error"
        return _error_json(
            status_code=exc.status_code,
            code=code,
            message=str(exc.detail),
            correlation_id=corr_id,
            retryable=False,
        )

    @app.exception_handler(PolicyViolationError)
    async def policy_exception_handler(request: Request, exc: PolicyViolationError):
        corr_id = getattr(request.state, "correlation_id", uuid.uuid4().hex[:12])
        return _error_json(
            status_code=403,
            code=exc.code,
            message=exc.message,
            correlation_id=corr_id,
            retryable=False,
        )

    @app.exception_handler(LLMProviderError)
    async def llm_exception_handler(request: Request, exc: LLMProviderError):
        corr_id = getattr(request.state, "correlation_id", uuid.uuid4().hex[:12])
        return _error_json(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            correlation_id=corr_id,
            retryable=exc.retryable,
        )

    def require_local_auth(authorization: str | None = Header(default=None)) -> None:
        expected = cfg.veda_auth_token.strip()
        if not expected:
            raise HTTPException(
                status_code=503,
                detail="Server local authentication token (VEDA_AUTH_TOKEN) is not configured.",
            )
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing Bearer authentication token.")
        provided = authorization[len("Bearer ") :].strip()
        if not secrets.compare_digest(provided, expected):
            raise HTTPException(status_code=401, detail="Invalid authentication token.")

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        ollama_ok = await orch.ollama_reachable()
        status = "ok" if (cfg.llm_provider == "mock" or ollama_ok) else "degraded"
        return HealthResponse(
            status=status,
            mode=cfg.veda_mode,
            llm_provider=cfg.llm_provider,
            llm_model=cfg.llm_model,
            ollama_reachable=ollama_ok,
            paid_services_enabled=cfg.allow_paid_services,
            auth_configured=bool(cfg.veda_auth_token.strip()),
            timezone=cfg.timezone,
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
        )

    @app.post(
        "/api/chat",
        response_model=ChatResponse,
        dependencies=[Depends(require_local_auth)],
    )
    async def chat(request: Request, payload: ChatRequest) -> ChatResponse:
        corr_id = getattr(request.state, "correlation_id", uuid.uuid4().hex[:12])
        logger.info(
            "chat_request",
            extra={
                "meta": redact_secrets(
                    {
                        "correlation_id": corr_id,
                        "session_id": payload.session_id,
                        "language": payload.language,
                        "provider": payload.provider,
                    }
                )
            },
        )
        return await _run_with_disconnect_cancellation(
            request,
            orch.handle_chat(payload, correlation_id=corr_id),
        )

    @app.get(
        "/api/chat/{session_id}",
        response_model=ChatHistoryResponse,
        dependencies=[Depends(require_local_auth)],
    )
    async def get_chat_history(session_id: str) -> ChatHistoryResponse:
        return orch.get_history(session_id)

    @app.delete(
        "/api/chat/{session_id}",
        dependencies=[Depends(require_local_auth)],
    )
    async def delete_chat_session(session_id: str) -> dict[str, object]:
        deleted = orch.clear_session(session_id)
        return {"session_id": session_id, "deleted": deleted}

    return app


app = create_app()
