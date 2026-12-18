"""Phase 1 tests: health, auth, bilingual chat, malformed payloads, and provider errors."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.adapters.llm import MockLLMProvider, OllamaLLMProvider
from backend.app.agents.orchestrator import ChatOrchestrator
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.policy import redact_secrets


def _build_test_client(
    *,
    llm_provider: str = "mock",
    ollama_transport: httpx.AsyncBaseTransport | None = None,
    auth_token: str = "test-secret-token",
    allow_paid_services: bool = False,
) -> TestClient:
    settings = Settings(
        _env_file=None,
        llm_provider=llm_provider,  # type: ignore[arg-type]
        llm_model="gemma3:4b",
        llm_timeout_seconds=2.0,
        veda_auth_token=auth_token,
        allow_paid_services=allow_paid_services,
        database_url="sqlite:///:memory:",
    )
    providers = {
        "mock": MockLLMProvider(),
        "ollama": OllamaLLMProvider(
            base_url=settings.ollama_url,
            model=settings.llm_model,
            default_timeout=settings.llm_timeout_seconds,
            transport=ollama_transport,
        ),
    }
    orch = ChatOrchestrator(settings, providers=providers)
    app = create_app(settings=settings, orchestrator=orch)
    return TestClient(app)


def test_health_ok_with_mock_and_unreachable_ollama():
    def unreachable(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = _build_test_client(
        llm_provider="mock",
        ollama_transport=httpx.MockTransport(unreachable),
    )
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["llm_provider"] == "mock"
    assert data["ollama_reachable"] is False
    assert data["paid_services_enabled"] is False
    assert data["auth_configured"] is True
    assert data["timezone"] == "Asia/Kolkata"


def test_health_degraded_when_ollama_primary_is_down():
    def unreachable(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = _build_test_client(
        llm_provider="ollama",
        ollama_transport=httpx.MockTransport(unreachable),
    )
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "degraded"
    assert data["ollama_reachable"] is False


def test_chat_requires_valid_bearer_token():
    client = _build_test_client(llm_provider="mock")

    no_auth = client.post("/api/chat", json={"text": "Hello"})
    assert no_auth.status_code == 401
    assert no_auth.json()["error"]["code"] == "unauthorized"

    bad_auth = client.post(
        "/api/chat",
        headers={"Authorization": "Bearer wrong-token"},
        json={"text": "Hello"},
    )
    assert bad_auth.status_code == 401
    assert bad_auth.json()["error"]["code"] == "unauthorized"


def test_chat_mock_bilingual_and_session_history():
    client = _build_test_client(llm_provider="mock")
    headers = {"Authorization": "Bearer test-secret-token"}

    r1 = client.post(
        "/api/chat",
        headers=headers,
        json={"session_id": "sess-1", "text": "Hello VEDA", "language": "en"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["session_id"] == "sess-1"
    assert d1["simulated"] is True
    assert d1["provider"] == "mock"
    assert d1["proposed_actions"] == []
    assert "IST" in d1["display_time_ist"] or "+05" in d1["display_time_ist"]

    r2 = client.post(
        "/api/chat",
        headers=headers,
        json={"session_id": "sess-1", "text": "నమస్కారం వేదా", "language": "te"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert "నమస్కారం" in d2["response"]

    hist = client.get("/api/chat/sess-1", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()["messages"]) == 4

    deleted = client.delete("/api/chat/sess-1", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_chat_ollama_streaming_adapter_success():
    captured_payload: dict = {}

    def ok_ollama(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "gemma3:4b"}]})
        captured_payload.update(json.loads(request.content.decode("utf-8")))
        stream_lines = "\n".join(
            [
                json.dumps({"message": {"role": "assistant", "content": "నమస్కారం! "}, "done": False}),
                json.dumps({"message": {"role": "assistant", "content": "నేను VEDA."}, "done": True}),
            ]
        )
        return httpx.Response(200, content=stream_lines.encode("utf-8"))

    client = _build_test_client(
        llm_provider="ollama",
        ollama_transport=httpx.MockTransport(ok_ollama),
    )
    headers = {"Authorization": "Bearer test-secret-token"}

    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["ollama_reachable"] is True

    resp = client.post(
        "/api/chat",
        headers=headers,
        json={"text": "మీరు ఎవరు?", "language": "te"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["response"] == "నమస్కారం! నేను VEDA."
    assert data["provider"] == "ollama"
    assert data["simulated"] is False
    assert captured_payload["model"] == "gemma3:4b"
    assert captured_payload["stream"] is True


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"text": ""},
        {"text": "   "},
        {"text": "hi", "language": "fr"},
        {"text": "hi", "session_id": "bad session!"},
        {"text": "hi", "extra_field": 123},
        {"text": "hi", "provider": "openai"},
    ],
)
def test_chat_malformed_payload_returns_structured_422(payload: dict):
    client = _build_test_client(llm_provider="mock")
    headers = {"Authorization": "Bearer test-secret-token"}
    resp = client.post("/api/chat", headers=headers, json=payload)
    assert resp.status_code == 422
    err = resp.json()["error"]
    assert err["code"] == "invalid_payload"
    assert err["retryable"] is False
    assert err["correlation_id"]


def test_chat_provider_failures_return_structured_errors():
    headers = {"Authorization": "Bearer test-secret-token"}

    # 1. Connection error -> 503 retryable
    def connect_fail(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    c1 = _build_test_client(llm_provider="ollama", ollama_transport=httpx.MockTransport(connect_fail))
    r1 = c1.post("/api/chat", headers=headers, json={"text": "hello"})
    assert r1.status_code == 503
    assert r1.json()["error"]["code"] == "provider_unavailable"
    assert r1.json()["error"]["retryable"] is True

    # 2. Timeout -> 504 retryable
    def timeout_fail(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    c2 = _build_test_client(llm_provider="ollama", ollama_transport=httpx.MockTransport(timeout_fail))
    r2 = c2.post("/api/chat", headers=headers, json={"text": "hello"})
    assert r2.status_code == 504
    assert r2.json()["error"]["code"] == "provider_timeout"
    assert r2.json()["error"]["retryable"] is True

    # 3. Upstream 500 -> 502 retryable
    def server_err(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal model crash")

    c3 = _build_test_client(llm_provider="ollama", ollama_transport=httpx.MockTransport(server_err))
    r3 = c3.post("/api/chat", headers=headers, json={"text": "hello"})
    assert r3.status_code == 502
    assert r3.json()["error"]["code"] == "provider_upstream_error"
    assert r3.json()["error"]["retryable"] is True


def test_policy_blocks_paid_provider_and_redacts_secrets():
    from backend.app.policy import PolicyViolationError, ensure_provider_allowed

    settings = Settings(_env_file=None, allow_paid_services=False, veda_auth_token="secret")
    with pytest.raises(PolicyViolationError):
        ensure_provider_allowed("openai", settings)

    redacted = redact_secrets({"authorization": "Bearer abc", "nested": {"api_key": "xyz", "ok": 1}})
    assert redacted["authorization"] == "[REDACTED]"
    assert redacted["nested"]["api_key"] == "[REDACTED]"
    assert redacted["nested"]["ok"] == 1


@pytest.mark.asyncio
async def test_ollama_provider_supports_task_cancellation():
    started = asyncio.Event()

    class HangingStream(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            started.set()
            await asyncio.sleep(10.0)
            return httpx.Response(200, content=b"")

    provider = OllamaLLMProvider(
        base_url="http://127.0.0.1:11434",
        model="gemma3:4b",
        default_timeout=10.0,
        transport=HangingStream(),
    )
    task = asyncio.create_task(provider.generate([{"role": "user", "content": "hi"}]))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
