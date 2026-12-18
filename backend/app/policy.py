"""Deterministic policy gate and secret redaction enforced outside the LLM."""

from typing import Any

from backend.app.config import Settings

LOCAL_ONLY_PROVIDERS = frozenset(
    {
        "mock",
        "ollama",
        "bilingual",
        "whisper",
        "faster_whisper",
        "indic",
        "indic_conformer",
        "piper",
        "piper_http",
    }
)
SENSITIVE_KEYS = frozenset({"authorization", "token", "api_key", "apikey", "password", "secret"})


class PolicyViolationError(Exception):
    """Raised when a requested provider or action violates VEDA policy."""

    def __init__(self, message: str, *, code: str = "policy_denied") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def ensure_provider_allowed(provider_name: str, settings: Settings) -> None:
    """Block paid or non-local providers unless `ALLOW_PAID_SERVICES=true`."""
    normalized = provider_name.strip().lower()
    if normalized not in LOCAL_ONLY_PROVIDERS and not settings.allow_paid_services:
        raise PolicyViolationError(
            f"Provider '{provider_name}' is blocked while ALLOW_PAID_SERVICES=false.",
            code="paid_service_blocked",
        )


def redact_secrets(payload: Any) -> Any:
    """Recursively mask sensitive fields before writing audit or diagnostic logs."""
    if isinstance(payload, dict):
        return {
            k: ("[REDACTED]" if k.lower() in SENSITIVE_KEYS else redact_secrets(v))
            for k, v in payload.items()
        }
    if isinstance(payload, list):
        return [redact_secrets(item) for item in payload]
    return payload
