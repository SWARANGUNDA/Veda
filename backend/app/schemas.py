"""Pydantic request, response, and structured error schemas."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LanguageCode = Literal["auto", "en", "te", "mixed"]
ProviderChoice = Literal["default", "mock", "ollama"]


class ErrorDetail(BaseModel):
    """Structured API error payload."""

    code: str
    message: str
    detail: Any | None = None
    correlation_id: str
    retryable: bool = False


class ErrorResponse(BaseModel):
    """Envelope returned for all API errors."""

    error: ErrorDetail


class ProposedAction(BaseModel):
    """Typed action proposal returned by the orchestrator (executed only after approval)."""

    id: str
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    status: Literal["pending", "approved", "rejected"] = "pending"


class ChatRequest(BaseModel):
    """Payload for `POST /api/chat`."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    text: str = Field(..., min_length=1, max_length=4000)
    language: LanguageCode = "auto"
    provider: ProviderChoice = "default"

    @field_validator("text")
    @classmethod
    def _validate_non_blank_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("text must not be empty or whitespace")
        return cleaned


class ChatResponse(BaseModel):
    """Response returned by `POST /api/chat`."""

    event_id: str
    session_id: str
    correlation_id: str
    language: LanguageCode
    response: str
    provider: str
    model: str
    simulated: bool
    latency_ms: float
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    timestamp_utc: str
    display_time_ist: str


class ChatTurnRecord(BaseModel):
    """Single message turn stored in a session."""

    role: Literal["user", "assistant"]
    text: str
    language: LanguageCode
    provider: str
    simulated: bool
    timestamp_utc: str
    display_time_ist: str


class ChatHistoryResponse(BaseModel):
    """Conversation history for a session."""

    session_id: str
    messages: list[ChatTurnRecord]


class HealthResponse(BaseModel):
    """Response returned by `GET /health`."""

    status: Literal["ok", "degraded"]
    mode: str
    llm_provider: str
    llm_model: str
    ollama_reachable: bool
    voice_framework: str = "pipecat"
    stt_provider: str = "bilingual"
    tts_provider: str = "piper"
    paid_services_enabled: bool
    auth_configured: bool
    timezone: str
    timestamp_utc: str
