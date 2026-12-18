"""Phase 2 tests: audio normalization, STT/TTS adapters, Pipecat wiring, /ws/voice, and barge-in."""

import asyncio
import base64
import time

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.adapters.llm import LLMProvider, LLMResult, MockLLMProvider
from backend.app.adapters.stt import MockSTTProvider
from backend.app.adapters.tts import MockTTSProvider, detect_text_locale, split_bilingual_spans
from backend.app.agents.orchestrator import ChatOrchestrator
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.policy import PolicyViolationError, ensure_provider_allowed
from backend.app.schemas import LanguageCode
from backend.app.voice.audio import (
    StreamingVAD,
    float32_to_pcm16,
    normalize_pcm16,
    pcm16_to_wav_bytes,
)
from backend.app.voice.pipeline import VoiceRegistry, VoiceSessionController, build_pipecat_voice_pipeline
from backend.app.voice.wakeword import WakeWordGate


class SlowMockLLM:
    """Simulates slow streaming LLM generation for deterministic barge-in tests."""

    name = "mock"
    model = "slow-mock-v1"
    simulated = True

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        language: LanguageCode = "auto",
        timeout: float | None = None,
    ) -> LLMResult:
        await asyncio.sleep(2.0)
        return LLMResult(
            text="This slow reply should have been cancelled.",
            provider="mock",
            model=self.model,
            simulated=True,
            latency_ms=2000.0,
        )

    async def health_check(self) -> bool:
        return True


def _make_sine_pcm16(seconds: float = 0.4, sample_rate: int = 16000, amp: float = 0.3) -> bytes:
    t = np.linspace(0.0, seconds, int(sample_rate * seconds), endpoint=False)
    samples = (amp * np.sin(2.0 * np.pi * 300.0 * t)).astype(np.float32)
    return float32_to_pcm16(samples)


def _build_voice_test_client(
    *,
    llm_override: LLMProvider | None = None,
    stt_canned: str | None = None,
    auth_token: str = "voice-secret",
) -> TestClient:
    settings = Settings(
        _env_file=None,
        llm_provider="mock",
        stt_provider="mock",
        tts_provider="mock",
        veda_auth_token=auth_token,
        allow_paid_services=False,
        database_url="sqlite:///:memory:",
    )
    providers: dict[str, LLMProvider] = {"mock": llm_override or MockLLMProvider()}
    orch = ChatOrchestrator(settings, providers=providers)
    vreg = VoiceRegistry(
        stt_providers={"mock": MockSTTProvider(canned_text=stt_canned)},
        tts_providers={"mock": MockTTSProvider()},
    )
    app = create_app(settings=settings, orchestrator=orch, voice_registry=vreg)
    return TestClient(app)


def test_audio_normalization_and_wav_header():
    pcm_48k = _make_sine_pcm16(seconds=0.5, sample_rate=48000)
    pcm_16k = normalize_pcm16(pcm_48k, src_rate=48000, dst_rate=16000)
    assert abs(len(pcm_16k) - 16000) < 64  # 0.5s * 16000 samples * 2 bytes
    wav = pcm16_to_wav_bytes(pcm_16k, 16000)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"


def test_bilingual_tts_span_splitting_and_locale():
    assert detect_text_locale("Hello VEDA") == "en"
    assert detect_text_locale("నమస్కారం వేదా") == "te"
    spans = split_bilingual_spans("Hello, నేను వేదా speaking.")
    assert spans[0][0] == "en"
    assert spans[1][0] == "te"
    assert spans[2][0] == "en"


def test_wake_word_and_voice_policy_gate():
    gate_off = WakeWordGate(enabled=False)
    assert gate_off.matches_transcript("schedule a meeting") is True

    gate_on = WakeWordGate(enabled=True)
    assert gate_on.matches_transcript("Hey VEDA what is my schedule") is True
    assert gate_on.matches_transcript("వేదా రేపు మీటింగ్") is True
    assert gate_on.matches_transcript("random background speech") is False

    settings = Settings(_env_file=None, allow_paid_services=False, veda_auth_token="tok")
    with pytest.raises(PolicyViolationError):
        ensure_provider_allowed("elevenlabs", settings)
    with pytest.raises(PolicyViolationError):
        ensure_provider_allowed("deepgram", settings)


def test_ws_voice_rejects_bad_auth():
    client = _build_voice_test_client()

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/voice", headers={"Authorization": "Bearer wrong"}) as ws:
            ws.receive_json()

    with client.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "auth", "token": "wrong"})
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["code"] == "unauthorized"


def test_ws_voice_ptt_bilingual_roundtrip():
    client = _build_voice_test_client(stt_canned="నమస్కారం వేదా")
    audio = _make_sine_pcm16(seconds=0.4, sample_rate=16000)

    with client.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "auth", "token": "voice-secret"})
        assert ws.receive_json()["type"] == "auth_ok"
        assert ws.receive_json()["state"] == "idle"

        ws.send_json({"type": "config", "language": "te", "mode": "ptt", "provider": "mock"})
        ws.send_json({"type": "start_listening", "sample_rate": 16000})
        assert ws.receive_json()["state"] == "listening"

        ws.send_bytes(audio)
        ws.send_json({"type": "stop_listening"})

        events = []
        for _ in range(12):
            ev = ws.receive_json()
            events.append(ev)
            if ev.get("type") == "state" and ev.get("state") == "idle":
                break

        types = [e["type"] for e in events]
        assert "transcript" in types
        assert "assistant_text" in types
        assert "audio_chunk" in types

        tr = next(e for e in events if e["type"] == "transcript")
        assert tr["text"] == "నమస్కారం వేదా"
        assert tr["simulated"] is True

        chunk = next(e for e in events if e["type"] == "audio_chunk")
        wav = base64.b64decode(chunk["wav_b64"])
        assert wav[:4] == b"RIFF"
        assert chunk["simulated"] is True


@pytest.mark.asyncio
async def test_voice_controller_vad_and_barge_in_under_500ms():
    settings = Settings(
        _env_file=None,
        llm_provider="mock",
        stt_provider="mock",
        tts_provider="mock",
        veda_auth_token="tok",
        database_url="sqlite:///:memory:",
    )
    orch = ChatOrchestrator(settings, providers={"mock": SlowMockLLM()})
    vreg = VoiceRegistry(
        stt_providers={"mock": MockSTTProvider(canned_text="Tell me a long story")},
        tts_providers={"mock": MockTTSProvider()},
    )
    emitted: list[dict] = []

    async def emit(msg: dict) -> None:
        emitted.append(msg)

    vad = StreamingVAD(use_silero=False, rms_threshold=0.05, silence_chunks_to_stop=2)
    ctrl = VoiceSessionController(
        settings=settings,
        orchestrator=orch,
        voice_registry=vreg,
        emit=emit,
        vad=vad,
    )
    await ctrl.configure({"mode": "vad", "provider": "mock", "stt_provider": "mock", "tts_provider": "mock"})

    # Feed speech chunk followed by 2 silent chunks to trigger VAD speech_end
    speech = _make_sine_pcm16(seconds=0.3, sample_rate=16000, amp=0.4)
    silence = bytes(1600)
    await ctrl.push_audio(speech)
    await ctrl.push_audio(silence)
    await ctrl.push_audio(silence)

    # Give the turn task time to enter SlowMockLLM
    await asyncio.sleep(0.05)
    assert ctrl.state == "thinking"

    t0 = time.perf_counter()
    new_turn = await ctrl.cancel(reason="barge_in_test")
    cancel_ms = (time.perf_counter() - t0) * 1000.0
    assert cancel_ms < 500.0
    assert new_turn >= 2
    assert not any(e.get("type") == "audio_chunk" for e in emitted)
    assert any(e.get("type") == "interrupted" for e in emitted)
    await ctrl.close()


def test_pipecat_pipeline_builder_constructs_valid_pipeline():
    settings = Settings(_env_file=None, veda_auth_token="tok", database_url="sqlite:///:memory:")
    pipeline, worker = build_pipecat_voice_pipeline(stt=MockSTTProvider(), settings=settings)
    assert pipeline is not None
    assert worker is not None
