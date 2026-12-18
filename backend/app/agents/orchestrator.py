"""Phase 1 bilingual chat orchestrator with bounded session context."""

from collections import OrderedDict
from datetime import datetime, timezone
import uuid

from backend.app.adapters.llm import LLMProvider, MockLLMProvider, OllamaLLMProvider
from backend.app.config import Settings
from backend.app.policy import ensure_provider_allowed
from backend.app.schemas import (
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    ChatTurnRecord,
    LanguageCode,
)

MAX_TURNS_PER_SESSION = 20
MAX_SESSIONS = 200

SYSTEM_PROMPT = (
    "You are VEDA (Voice Enabled Digital Assistant), a private personal AI assistant. "
    "Never impersonate the owner; identify yourself as VEDA, an AI assistant. "
    "You support natural English, Telugu (తెలుగు script), and mixed Telugu-English (Tenglish). "
    "Match the user's language preference unless asked to translate. "
    "CRITICAL HONESTY RULE: In Phase 1 (text-chat only), you have NO tools, NO database, NO calendar, "
    "NO reminder scheduler, NO email, and NO file access enabled. "
    "If the user asks you to schedule, set a reminder, create a task, send an email, or execute any action, "
    "explicitly state that those tools are not enabled yet in Phase 1 and NEVER claim you have set up, saved, "
    "scheduled, or completed the action. Keep replies concise (1-3 sentences)."
)

LANGUAGE_HINTS: dict[LanguageCode, str] = {
    "auto": "Respond in the same language/script style as the user (English, Telugu script, or Tenglish).",
    "en": "Respond concisely in clear English.",
    "te": "Respond concisely in natural Telugu script (తెలుగు) only. Do not add Romanized transliteration in parentheses.",
    "mixed": "Respond concisely in natural conversational Tenglish (mix everyday Telugu words written in Latin letters with English).",
}


class ChatOrchestrator:
    """Coordinates policy checks, session context, and LLM provider dispatch."""

    def __init__(
        self,
        settings: Settings,
        *,
        providers: dict[str, LLMProvider] | None = None,
    ) -> None:
        self._settings = settings
        self._providers: dict[str, LLMProvider] = providers or {
            "mock": MockLLMProvider(),
            "ollama": OllamaLLMProvider(
                base_url=settings.ollama_url,
                model=settings.llm_model,
                default_timeout=settings.llm_timeout_seconds,
            ),
        }
        self._sessions: OrderedDict[str, list[ChatTurnRecord]] = OrderedDict()

    def resolve_provider(self, requested: str) -> LLMProvider:
        """Select and policy-check the target LLM provider."""
        target = self._settings.llm_provider if requested == "default" else requested
        ensure_provider_allowed(target, self._settings)
        provider = self._providers.get(target)
        if provider is None:
            raise KeyError(f"Unknown provider '{target}'")
        return provider

    def _get_or_create_session(self, session_id: str) -> list[ChatTurnRecord]:
        if session_id in self._sessions:
            self._sessions.move_to_end(session_id)
            return self._sessions[session_id]
        if len(self._sessions) >= MAX_SESSIONS:
            self._sessions.popitem(last=False)
        self._sessions[session_id] = []
        return self._sessions[session_id]

    async def handle_chat(
        self,
        payload: ChatRequest,
        *,
        correlation_id: str,
    ) -> ChatResponse:
        """Process one user turn and return a structured `ChatResponse`."""
        provider = self.resolve_provider(payload.provider)
        session_id = payload.session_id or uuid.uuid4().hex[:16]
        history = self._get_or_create_session(session_id)

        messages: list[dict[str, str]] = [
            {"role": "system", "content": f"{SYSTEM_PROMPT}\n{LANGUAGE_HINTS[payload.language]}"},
        ]
        for turn in history[-MAX_TURNS_PER_SESSION:]:
            messages.append({"role": turn.role, "content": turn.text})
        messages.append({"role": "user", "content": payload.text})

        result = await provider.generate(
            messages,
            language=payload.language,
            timeout=self._settings.llm_timeout_seconds,
        )

        now_utc = datetime.now(timezone.utc)
        now_ist = now_utc.astimezone(self._settings.zone_info)
        ts_utc = now_utc.isoformat()
        ts_ist = now_ist.strftime("%Y-%m-%d %H:%M:%S %Z")

        history.append(
            ChatTurnRecord(
                role="user",
                text=payload.text,
                language=payload.language,
                provider=result.provider,
                simulated=result.simulated,
                timestamp_utc=ts_utc,
                display_time_ist=ts_ist,
            )
        )
        history.append(
            ChatTurnRecord(
                role="assistant",
                text=result.text,
                language=payload.language,
                provider=result.provider,
                simulated=result.simulated,
                timestamp_utc=ts_utc,
                display_time_ist=ts_ist,
            )
        )
        if len(history) > MAX_TURNS_PER_SESSION * 2:
            del history[: len(history) - MAX_TURNS_PER_SESSION * 2]

        return ChatResponse(
            event_id=str(uuid.uuid4()),
            session_id=session_id,
            correlation_id=correlation_id,
            language=payload.language,
            response=result.text,
            provider=result.provider,
            model=result.model,
            simulated=result.simulated,
            latency_ms=result.latency_ms,
            proposed_actions=[],
            timestamp_utc=ts_utc,
            display_time_ist=ts_ist,
        )

    def get_history(self, session_id: str) -> ChatHistoryResponse:
        """Return stored turns for a session."""
        return ChatHistoryResponse(
            session_id=session_id,
            messages=list(self._sessions.get(session_id, [])),
        )

    def clear_session(self, session_id: str) -> bool:
        """Delete an in-memory session if present."""
        return self._sessions.pop(session_id, None) is not None

    async def ollama_reachable(self) -> bool:
        """Check whether the local Ollama server is responding."""
        ollama = self._providers.get("ollama")
        if ollama is None:
            return False
        return await ollama.health_check()
