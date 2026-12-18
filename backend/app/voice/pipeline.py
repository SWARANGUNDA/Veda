"""Pipecat pipeline factory and WebSocket voice session controller."""

import asyncio
import base64
from dataclasses import dataclass
import re
import time
from typing import Any, Awaitable, Callable, Literal
import uuid

from backend.app.adapters.llm import LLMProviderError
from backend.app.adapters.stt import (
    BilingualSTTAdapter,
    FasterWhisperSTTAdapter,
    IndicConformerSTTAdapter,
    MockSTTProvider,
    STTProvider,
)
from backend.app.adapters.tts import (
    MockTTSProvider,
    PiperHttpTTSAdapter,
    PiperTTSAdapter,
    TTSProvider,
)
from backend.app.agents.orchestrator import ChatOrchestrator
from backend.app.config import Settings
from backend.app.policy import ensure_provider_allowed
from backend.app.schemas import ChatRequest, LanguageCode, ProviderChoice
from backend.app.voice.audio import StreamingVAD, TARGET_SAMPLE_RATE, normalize_pcm16
from backend.app.voice.wakeword import WakeWordGate

ConversationState = Literal["idle", "listening", "thinking", "speaking", "error"]
VoiceMode = Literal["ptt", "vad"]
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")


@dataclass
class VoiceRegistry:
    """Holds instantiated STT and TTS providers for the FastAPI app."""

    stt_providers: dict[str, STTProvider]
    tts_providers: dict[str, TTSProvider]

    @classmethod
    def from_settings(cls, settings: Settings) -> "VoiceRegistry":
        whisper = FasterWhisperSTTAdapter(model_name=settings.whisper_model)
        indic = IndicConformerSTTAdapter(repo_id=settings.indic_stt_repo)
        bilingual = BilingualSTTAdapter(whisper=whisper, indic=indic)
        stt_providers: dict[str, STTProvider] = {
            "mock": MockSTTProvider(),
            "whisper": whisper,
            "indic": indic,
            "bilingual": bilingual,
        }
        tts_providers: dict[str, TTSProvider] = {
            "mock": MockTTSProvider(),
            "piper": PiperTTSAdapter(
                models_dir=settings.piper_models_dir,
                en_voice=settings.tts_en_voice,
                te_voice=settings.tts_te_voice,
            ),
        }
        if settings.piper_http_url:
            tts_providers["piper_http"] = PiperHttpTTSAdapter(base_url=settings.piper_http_url)
        return cls(stt_providers=stt_providers, tts_providers=tts_providers)


def split_sentences_for_tts(text: str) -> list[str]:
    """Split a reply into short speakable chunks for low-latency streaming playback."""
    parts = [p.strip() for p in SENTENCE_SPLIT_RE.split(text.strip()) if p.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def build_pipecat_stt_processor(stt: STTProvider, language: LanguageCode = "auto"):
    """Wrap VEDA's bilingual STT adapter as a Pipecat FrameProcessor."""
    from pipecat.frames.frames import Frame, TranscriptionFrame, UserAudioRawFrame
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    class VedaPipecatSTTProcessor(FrameProcessor):
        def __init__(self) -> None:
            super().__init__()
            self._buf = bytearray()

        async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
            await super().process_frame(frame, direction)
            if isinstance(frame, UserAudioRawFrame):
                self._buf.extend(frame.audio)
                if len(self._buf) >= TARGET_SAMPLE_RATE * 2:
                    audio = bytes(self._buf)
                    self._buf.clear()
                    res = await stt.transcribe(audio, frame.sample_rate, language=language)
                    if res.text:
                        await self.push_frame(
                            TranscriptionFrame(text=res.text, user_id="owner", timestamp=""),
                            direction,
                        )
                    return
            await self.push_frame(frame, direction)

    return VedaPipecatSTTProcessor()


def build_pipecat_voice_pipeline(
    *,
    stt: STTProvider,
    settings: Settings,
    language: LanguageCode = "auto",
):
    """Build a Pipecat Pipeline using Silero VAD, VEDA STT, and local Ollama LLM."""
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.worker import PipelineParams, PipelineWorker
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.aggregators.llm_response_universal import (
        LLMContextAggregatorPair,
        LLMUserAggregatorParams,
    )
    from pipecat.services.ollama.llm import OLLamaLLMService

    vad = SileroVADAnalyzer()
    stt_proc = build_pipecat_stt_processor(stt, language=language)
    llm = OLLamaLLMService(
        settings=OLLamaLLMService.Settings(model=settings.llm_model),
        base_url=f"{settings.ollama_url}/v1",
    )
    context = LLMContext()
    user_agg, assistant_agg = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=vad),
    )
    pipeline = Pipeline([stt_proc, user_agg, llm, assistant_agg])
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(allow_interruptions=True, enable_metrics=True),
    )
    return pipeline, worker


class VoiceSessionController:
    """Manages one authenticated `/ws/voice` session with turn-ID barge-in cancellation."""

    def __init__(
        self,
        *,
        settings: Settings,
        orchestrator: ChatOrchestrator,
        voice_registry: VoiceRegistry,
        emit: Callable[[dict[str, Any]], Awaitable[None]],
        session_id: str | None = None,
        vad: StreamingVAD | None = None,
    ) -> None:
        self.settings = settings
        self.orchestrator = orchestrator
        self.voice_registry = voice_registry
        self.emit = emit
        self.session_id = session_id or f"voice-{uuid.uuid4().hex[:12]}"

        self.language: LanguageCode = "auto"
        self.mode: VoiceMode = "ptt"
        self.llm_provider: ProviderChoice = "default"
        self.stt_provider_name: str = settings.stt_provider
        self.tts_provider_name: str = settings.tts_provider
        self.speech_rate: float = 1.0
        self.wake_gate = WakeWordGate(enabled=settings.wake_word_enabled)

        self.state: ConversationState = "idle"
        self.active_turn_id: int = 0
        self._listening: bool = False
        self._audio_buffer = bytearray()
        self._input_sample_rate: int = TARGET_SAMPLE_RATE
        self._turn_task: asyncio.Task[None] | None = None
        self._vad = vad or StreamingVAD(use_silero=True)

    async def _set_state(self, state: ConversationState, turn_id: int | None = None) -> None:
        self.state = state
        await self.emit(
            {
                "type": "state",
                "state": state,
                "turn_id": self.active_turn_id if turn_id is None else turn_id,
            }
        )

    def _resolve_stt(self) -> STTProvider:
        target = self.stt_provider_name
        if self.llm_provider == "mock" and target not in ("mock",):
            # Keep simulated toggle consistent if user explicitly selected mock unless overridden
            pass
        ensure_provider_allowed(target, self.settings)
        return self.voice_registry.stt_providers[target]

    def _resolve_tts(self) -> TTSProvider:
        target = self.tts_provider_name
        ensure_provider_allowed(target, self.settings)
        return self.voice_registry.tts_providers[target]

    async def configure(self, msg: dict[str, Any]) -> None:
        """Update session language, mode, provider, or speech rate."""
        if msg.get("language") in ("auto", "en", "te", "mixed"):
            self.language = msg["language"]
        if msg.get("mode") in ("ptt", "vad"):
            self.mode = msg["mode"]
            self._vad.reset()
        if msg.get("provider") in ("default", "ollama", "mock"):
            self.llm_provider = msg["provider"]
        if isinstance(msg.get("stt_provider"), str) and msg["stt_provider"] in self.voice_registry.stt_providers:
            ensure_provider_allowed(msg["stt_provider"], self.settings)
            self.stt_provider_name = msg["stt_provider"]
        if isinstance(msg.get("tts_provider"), str) and msg["tts_provider"] in self.voice_registry.tts_providers:
            ensure_provider_allowed(msg["tts_provider"], self.settings)
            self.tts_provider_name = msg["tts_provider"]
        if isinstance(msg.get("speech_rate"), (int, float)):
            self.speech_rate = max(0.6, min(1.6, float(msg["speech_rate"])))
        if isinstance(msg.get("sample_rate"), int) and 8000 <= msg["sample_rate"] <= 96000:
            self._input_sample_rate = msg["sample_rate"]

    async def start_listening(self, *, sample_rate: int | None = None) -> None:
        """Start capturing speech; interrupts any active speaking/thinking turn."""
        if self._turn_task and not self._turn_task.done():
            await self.cancel(reason="barge_in")
        if sample_rate and 8000 <= sample_rate <= 96000:
            self._input_sample_rate = sample_rate
        self._audio_buffer.clear()
        self._listening = True
        await self._set_state("listening")

    async def push_audio(self, pcm_bytes: bytes, *, sample_rate: int | None = None) -> None:
        """Receive PCM16 audio frames from the client microphone."""
        if not pcm_bytes:
            return
        sr = sample_rate or self._input_sample_rate
        norm = normalize_pcm16(pcm_bytes, sr, TARGET_SAMPLE_RATE)

        if self.mode == "ptt":
            if self._listening:
                self._audio_buffer.extend(norm)
            return

        # Continuous VAD mode
        vad_event = self._vad.process_chunk(norm)
        if vad_event == "speech_start":
            if self._turn_task and not self._turn_task.done():
                await self.cancel(reason="vad_barge_in")
            self._audio_buffer.clear()
            self._audio_buffer.extend(norm)
            self._listening = True
            await self._set_state("listening")
        elif vad_event == "speech_continue" and self._listening:
            self._audio_buffer.extend(norm)
        elif vad_event == "speech_end" and self._listening:
            self._audio_buffer.extend(norm)
            await self.stop_listening()

    async def stop_listening(self) -> None:
        """Finalize captured utterance and launch the STT -> LLM -> TTS turn task."""
        if not self._listening:
            return
        self._listening = False
        audio = bytes(self._audio_buffer)
        self._audio_buffer.clear()

        if len(audio) < 1600:
            await self._set_state("idle")
            return

        self.active_turn_id += 1
        turn_id = self.active_turn_id
        self._turn_task = asyncio.create_task(self._process_turn(turn_id, audio))

    async def cancel(self, *, reason: str = "user_cancel") -> int:
        """Immediately cancel active generation/TTS and advance turn_id so stale chunks drop."""
        self.active_turn_id += 1
        cancelled_turn = self.active_turn_id
        self._listening = False
        self._audio_buffer.clear()
        self._vad.reset()

        if self._turn_task and not self._turn_task.done():
            self._turn_task.cancel()
            try:
                await self._turn_task
            except asyncio.CancelledError:
                pass
        self._turn_task = None

        await self.emit({"type": "interrupted", "turn_id": cancelled_turn, "reason": reason})
        await self._set_state("idle", turn_id=cancelled_turn)
        return cancelled_turn

    async def close(self) -> None:
        """Cancel background tasks cleanly when the WebSocket disconnects."""
        if self._turn_task and not self._turn_task.done():
            self._turn_task.cancel()
            try:
                await self._turn_task
            except asyncio.CancelledError:
                pass

    async def _process_turn(self, turn_id: int, audio_pcm16: bytes) -> None:
        t_turn = time.perf_counter()
        try:
            await self._set_state("thinking", turn_id=turn_id)
            stt = self._resolve_stt()
            stt_res = await stt.transcribe(audio_pcm16, TARGET_SAMPLE_RATE, language=self.language)

            if turn_id != self.active_turn_id:
                return
            if not stt_res.text:
                await self._set_state("idle", turn_id=turn_id)
                return
            if not self.wake_gate.matches_transcript(stt_res.text):
                await self._set_state("idle", turn_id=turn_id)
                return

            await self.emit(
                {
                    "type": "transcript",
                    "turn_id": turn_id,
                    "text": stt_res.text,
                    "detected_language": stt_res.detected_language,
                    "confidence": stt_res.confidence,
                    "provider": stt_res.provider,
                    "model": stt_res.model,
                    "simulated": stt_res.simulated,
                    "latency_ms": stt_res.latency_ms,
                }
            )

            effective_lang: LanguageCode = self.language
            if effective_lang == "auto" and stt_res.detected_language in ("en", "te"):
                effective_lang = stt_res.detected_language  # type: ignore[assignment]

            chat_res = await self.orchestrator.handle_chat(
                ChatRequest(
                    session_id=self.session_id,
                    text=stt_res.text,
                    language=effective_lang,
                    provider=self.llm_provider,
                ),
                correlation_id=f"v-{turn_id}-{uuid.uuid4().hex[:6]}",
            )
            if turn_id != self.active_turn_id:
                return

            await self.emit(
                {
                    "type": "assistant_text",
                    "turn_id": turn_id,
                    "text": chat_res.response,
                    "provider": chat_res.provider,
                    "model": chat_res.model,
                    "simulated": chat_res.simulated,
                    "latency_ms": chat_res.latency_ms,
                    "display_time_ist": chat_res.display_time_ist,
                }
            )

            await self._set_state("speaking", turn_id=turn_id)
            tts = self._resolve_tts()
            sentences = split_sentences_for_tts(chat_res.response)
            first_audio_sent = False

            for idx, sentence in enumerate(sentences):
                if turn_id != self.active_turn_id:
                    return
                tts_res = await tts.synthesize(
                    sentence,
                    locale="auto" if self.language in ("auto", "mixed") else self.language,
                    speech_rate=self.speech_rate,
                )
                if turn_id != self.active_turn_id:
                    return
                first_audio_ms = None
                if not first_audio_sent:
                    first_audio_ms = round((time.perf_counter() - t_turn) * 1000.0, 2)
                    first_audio_sent = True
                await self.emit(
                    {
                        "type": "audio_chunk",
                        "turn_id": turn_id,
                        "chunk_index": idx,
                        "sample_rate": tts_res.sample_rate,
                        "locale": tts_res.locale,
                        "provider": tts_res.provider,
                        "voice": tts_res.voice,
                        "simulated": tts_res.simulated,
                        "first_audio_ms": first_audio_ms,
                        "wav_b64": base64.b64encode(tts_res.wav_bytes).decode("ascii"),
                    }
                )

            if turn_id == self.active_turn_id:
                await self._set_state("idle", turn_id=turn_id)

        except asyncio.CancelledError:
            raise
        except LLMProviderError as exc:
            if turn_id == self.active_turn_id:
                await self.emit(
                    {
                        "type": "error",
                        "turn_id": turn_id,
                        "code": exc.code,
                        "message": exc.message,
                        "retryable": exc.retryable,
                    }
                )
                await self._set_state("error", turn_id=turn_id)
        except Exception as exc:
            if turn_id == self.active_turn_id:
                await self.emit(
                    {
                        "type": "error",
                        "turn_id": turn_id,
                        "code": "voice_pipeline_error",
                        "message": str(exc),
                        "retryable": True,
                    }
                )
                await self._set_state("error", turn_id=turn_id)
