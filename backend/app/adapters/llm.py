"""Typed LLM provider interface and local adapters (Mock and Ollama)."""

import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from backend.app.schemas import LanguageCode


@dataclass(frozen=True)
class LLMResult:
    """Normalized output returned by any LLM provider."""

    text: str
    provider: str
    model: str
    simulated: bool
    latency_ms: float


class LLMProviderError(Exception):
    """Structured error raised by an LLM adapter."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "llm_error",
        status_code: int = 502,
        retryable: bool = True,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.retryable = retryable


class LLMUnavailableError(LLMProviderError):
    """Raised when the configured LLM backend cannot be reached."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="provider_unavailable", status_code=503, retryable=True)


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM request exceeds the configured timeout."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="provider_timeout", status_code=504, retryable=True)


class LLMUpstreamError(LLMProviderError):
    """Raised when an LLM backend returns an invalid or error response."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="provider_upstream_error", status_code=502, retryable=True)


class LLMProvider(Protocol):
    """Contract implemented by all VEDA LLM adapters."""

    name: str
    model: str
    simulated: bool

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        language: LanguageCode = "auto",
        timeout: float | None = None,
    ) -> LLMResult:
        """Generate an assistant response from chat messages."""

    async def health_check(self) -> bool:
        """Return True if the provider is reachable and ready."""


class MockLLMProvider:
    """Deterministic bilingual echo/mock LLM for offline testing without Ollama."""

    name = "mock"
    model = "echo-mock-v1"
    simulated = True

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        language: LanguageCode = "auto",
        timeout: float | None = None,
    ) -> LLMResult:
        t0 = time.perf_counter()
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        if language == "te" or any("\u0c00" <= ch <= "\u0c7f" for ch in last_user):
            reply = f"[Simulated Mock] నమస్కారం! నేను VEDA. మీరు ఇలా అన్నారు: {last_user}"
        elif language == "mixed":
            reply = f"[Simulated Mock] Hi! Nenu VEDA (simulation mode). Mee message: {last_user}"
        else:
            reply = f"[Simulated Mock] Hello, I am VEDA (simulation mode). You said: {last_user}"
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return LLMResult(
            text=reply,
            provider=self.name,
            model=self.model,
            simulated=True,
            latency_ms=latency_ms,
        )

    async def health_check(self) -> bool:
        return True


class OllamaLLMProvider:
    """Local Ollama adapter using streaming `/api/chat` for timeout and cancel support."""

    name = "ollama"
    simulated = False

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        default_timeout: float = 45.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.default_timeout = default_timeout
        self._transport = transport

    def _make_client(self, timeout_seconds: float) -> httpx.AsyncClient:
        timeout = httpx.Timeout(timeout_seconds, connect=min(5.0, timeout_seconds))
        return httpx.AsyncClient(base_url=self.base_url, timeout=timeout, transport=self._transport)

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        language: LanguageCode = "auto",
        timeout: float | None = None,
    ) -> LLMResult:
        effective_timeout = timeout if timeout is not None else self.default_timeout
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        t0 = time.perf_counter()
        chunks: list[str] = []

        try:
            async with self._make_client(effective_timeout) as client:
                async with client.stream("POST", "/api/chat", json=payload) as response:
                    if response.status_code >= 400:
                        raw = (await response.aread()).decode("utf-8", errors="replace")
                        raise LLMUpstreamError(
                            f"Ollama returned HTTP {response.status_code}: {raw[:300]}"
                        )
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise LLMUpstreamError("Ollama returned malformed JSON stream") from exc
                        if event.get("error"):
                            raise LLMUpstreamError(f"Ollama error: {event['error']}")
                        content = event.get("message", {}).get("content")
                        if content:
                            chunks.append(content)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(
                f"Ollama request timed out after {effective_timeout:.1f}s"
            ) from exc
        except httpx.ConnectError as exc:
            raise LLMUnavailableError(
                f"Cannot reach local Ollama server at {self.base_url}"
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMUpstreamError(f"Ollama transport error: {exc}") from exc

        text = "".join(chunks).strip()
        if not text:
            raise LLMUpstreamError("Ollama returned an empty response")

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            simulated=False,
            latency_ms=latency_ms,
        )

    async def health_check(self) -> bool:
        try:
            async with self._make_client(2.5) as client:
                resp = await client.get("/api/tags")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False
