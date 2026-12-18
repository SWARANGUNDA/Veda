"""FastAPI entrypoint for VEDA Phase 1 (health + authenticated bilingual chat)."""

import asyncio
import base64
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import secrets
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.websockets import WebSocketState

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
from backend.app.voice.pipeline import VoiceRegistry, VoiceSessionController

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
    voice_registry: VoiceRegistry | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    orch = orchestrator or ChatOrchestrator(cfg)
    vreg = voice_registry or VoiceRegistry.from_settings(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        ensure_data_dir(cfg.database_url)
        yield

    app = FastAPI(
        title="VEDA API",
        version="0.2.0",
        description="Voice Enabled Digital Assistant — Phase 2 Bilingual Voice & Text",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.orchestrator = orch
    app.state.voice_registry = vreg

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
            voice_framework="pipecat",
            stt_provider=cfg.stt_provider,
            tts_provider=cfg.tts_provider,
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

    def _is_valid_token(candidate: str | None) -> bool:
        expected = cfg.veda_auth_token.strip()
        if not expected or not candidate:
            return False
        return secrets.compare_digest(candidate.strip(), expected)

    @app.websocket("/ws/voice")
    async def voice_ws(websocket: WebSocket) -> None:
        auth_header = websocket.headers.get("authorization")
        header_token: str | None = None
        if auth_header and auth_header.startswith("Bearer "):
            header_token = auth_header[len("Bearer ") :]

        if auth_header is not None and not _is_valid_token(header_token):
            await websocket.close(code=4401)
            return

        await websocket.accept()
        send_lock = asyncio.Lock()

        async def emit(payload: dict[str, object]) -> None:
            async with send_lock:
                if websocket.client_state == WebSocketState.CONNECTED:
                    await websocket.send_json(payload)

        authenticated = _is_valid_token(header_token)
        controller: VoiceSessionController | None = None

        try:
            if not authenticated:
                raw_auth = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
                auth_msg = json.loads(raw_auth)
                if auth_msg.get("type") != "auth" or not _is_valid_token(auth_msg.get("token")):
                    await emit(
                        {
                            "type": "error",
                            "code": "unauthorized",
                            "message": "Invalid or missing VEDA_AUTH_TOKEN.",
                        }
                    )
                    await websocket.close(code=4401)
                    return

            controller = VoiceSessionController(
                settings=cfg,
                orchestrator=orch,
                voice_registry=vreg,
                emit=emit,
            )
            await emit({"type": "auth_ok", "session_id": controller.session_id})
            await emit({"type": "state", "state": "idle", "turn_id": controller.active_turn_id})

            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    await controller.push_audio(message["bytes"])
                    continue
                text_data = message.get("text")
                if not text_data:
                    continue
                data = json.loads(text_data)
                msg_type = data.get("type")
                if msg_type == "config":
                    await controller.configure(data)
                elif msg_type == "start_listening":
                    await controller.start_listening(sample_rate=data.get("sample_rate"))
                elif msg_type == "audio":
                    b64 = data.get("pcm16_b64", "")
                    sr = data.get("sample_rate")
                    await controller.push_audio(base64.b64decode(b64), sample_rate=sr)
                elif msg_type == "stop_listening":
                    await controller.stop_listening()
                elif msg_type == "cancel":
                    await controller.cancel(reason="client_cancel")
                elif msg_type == "ping":
                    await emit({"type": "pong"})
        except WebSocketDisconnect:
            pass
        except (asyncio.TimeoutError, json.JSONDecodeError):
            await emit({"type": "error", "code": "invalid_ws_frame", "message": "Invalid or timed-out frame."})
            await websocket.close(code=4400)
        except PolicyViolationError as exc:
            await emit({"type": "error", "code": exc.code, "message": exc.message})
            await websocket.close(code=4403)
        finally:
            if controller is not None:
                await controller.close()

    return app


app = create_app()
