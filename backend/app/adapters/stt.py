"""Typed Speech-to-Text adapters: Mock, Faster Whisper, and IndicConformer Telugu."""

import asyncio
import time
from dataclasses import dataclass
from typing import Protocol

from backend.app.schemas import LanguageCode
from backend.app.voice.audio import TARGET_SAMPLE_RATE, normalize_pcm16, pcm16_to_float32


@dataclass(frozen=True)
class STTResult:
    """Normalized transcription output returned by any STT provider."""

    text: str
    detected_language: str
    confidence: float
    provider: str
    model: str
    simulated: bool
    latency_ms: float


class STTProvider(Protocol):
    """Contract implemented by all VEDA STT adapters."""

    name: str
    simulated: bool

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = TARGET_SAMPLE_RATE,
        *,
        language: LanguageCode = "auto",
    ) -> STTResult:
        """Transcribe mono PCM16 audio into text while preserving script."""


class MockSTTProvider:
    """Deterministic offline STT mock for tests and offline verification."""

    name = "mock"
    simulated = True

    def __init__(self, canned_text: str | None = None) -> None:
        self._canned_text = canned_text

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = TARGET_SAMPLE_RATE,
        *,
        language: LanguageCode = "auto",
    ) -> STTResult:
        t0 = time.perf_counter()
        norm = normalize_pcm16(audio_pcm16, sample_rate, TARGET_SAMPLE_RATE)
        duration_s = round(len(norm) / (2 * TARGET_SAMPLE_RATE), 2)
        if self._canned_text is not None:
            text = self._canned_text
        elif language == "te":
            text = "నమస్కారం వేదా, ఇది పరీక్ష సందేశం."
        elif language == "mixed":
            text = "Hello VEDA, repu morning 9 AM meeting schedule cheyyi."
        else:
            text = f"Hello VEDA, simulated voice check ({duration_s}s audio)."
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return STTResult(
            text=text,
            detected_language="te" if language == "te" else "en",
            confidence=1.0,
            provider=self.name,
            model="mock-stt-v1",
            simulated=True,
            latency_ms=latency_ms,
        )


class FasterWhisperSTTAdapter:
    """Local Faster Whisper adapter for English and multilingual audio."""

    name = "faster_whisper"
    simulated = False

    def __init__(
        self,
        *,
        model_name: str = "tiny",
        device: str = "cpu",
        compute_type: str = "int8",
        initial_prompt: str = "VEDA, Swaran, Hyderabad, Telugu.",
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self.initial_prompt = initial_prompt
        self._model = None

    def _get_model(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_name,
                device=self.device,
                compute_type=self.compute_type,
            )
        return self._model

    def _transcribe_sync(self, pcm16_16k: bytes, language: LanguageCode) -> STTResult:
        t0 = time.perf_counter()
        audio_f32 = pcm16_to_float32(pcm16_16k)
        if audio_f32.size < 1600:
            return STTResult(
                text="",
                detected_language="unknown",
                confidence=0.0,
                provider=self.name,
                model=self.model_name,
                simulated=False,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        lang_hint = "en" if language == "en" else ("te" if language == "te" else None)
        model = self._get_model()
        segments, info = model.transcribe(
            audio_f32,
            language=lang_hint,
            beam_size=1,
            initial_prompt=self.initial_prompt if lang_hint != "te" else None,
        )
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return STTResult(
            text=text,
            detected_language=getattr(info, "language", lang_hint or "unknown"),
            confidence=float(getattr(info, "language_probability", 0.0)),
            provider=self.name,
            model=self.model_name,
            simulated=False,
            latency_ms=latency_ms,
        )

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = TARGET_SAMPLE_RATE,
        *,
        language: LanguageCode = "auto",
    ) -> STTResult:
        norm = normalize_pcm16(audio_pcm16, sample_rate, TARGET_SAMPLE_RATE)
        return await asyncio.to_thread(self._transcribe_sync, norm, language)


class IndicConformerSTTAdapter:
    """Local AI4Bharat IndicConformer Telugu ASR via sherpa-onnx (MIT, CPU INT8)."""

    name = "indic_conformer"
    simulated = False

    def __init__(
        self,
        *,
        repo_id: str = "parismitaglobalsolutions/indicconformer-sherpa-onnx",
        num_threads: int = 4,
    ) -> None:
        self.repo_id = repo_id
        self.num_threads = num_threads
        self._recognizer = None

    def _get_recognizer(self):
        if self._recognizer is None:
            import sherpa_onnx
            from huggingface_hub import hf_hub_download

            model_path = hf_hub_download(self.repo_id, "te/model.int8.onnx")
            tokens_path = hf_hub_download(self.repo_id, "tokens.txt")
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=model_path,
                tokens=tokens_path,
                num_threads=self.num_threads,
                provider="cpu",
                decoding_method="greedy_search",
            )
        return self._recognizer

    def _transcribe_sync(self, pcm16_16k: bytes) -> STTResult:
        t0 = time.perf_counter()
        audio_f32 = pcm16_to_float32(pcm16_16k)
        if audio_f32.size < 1600:
            return STTResult(
                text="",
                detected_language="te",
                confidence=0.0,
                provider=self.name,
                model="indicconformer-te-int8",
                simulated=False,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        rec = self._get_recognizer()
        stream = rec.create_stream()
        stream.accept_waveform(TARGET_SAMPLE_RATE, audio_f32)
        rec.decode_stream(stream)
        text = stream.result.text.strip()
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return STTResult(
            text=text,
            detected_language="te",
            confidence=0.95 if text else 0.0,
            provider=self.name,
            model="indicconformer-te-int8",
            simulated=False,
            latency_ms=latency_ms,
        )

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = TARGET_SAMPLE_RATE,
        *,
        language: LanguageCode = "auto",
    ) -> STTResult:
        norm = normalize_pcm16(audio_pcm16, sample_rate, TARGET_SAMPLE_RATE)
        return await asyncio.to_thread(self._transcribe_sync, norm)


class BilingualSTTAdapter:
    """Routes English to Faster Whisper and Telugu/code-switching to IndicConformer."""

    name = "bilingual"
    simulated = False

    def __init__(
        self,
        *,
        whisper: FasterWhisperSTTAdapter,
        indic: IndicConformerSTTAdapter,
        english_confidence_threshold: float = 0.78,
    ) -> None:
        self.whisper = whisper
        self.indic = indic
        self.english_confidence_threshold = english_confidence_threshold

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = TARGET_SAMPLE_RATE,
        *,
        language: LanguageCode = "auto",
    ) -> STTResult:
        norm = normalize_pcm16(audio_pcm16, sample_rate, TARGET_SAMPLE_RATE)
        if language == "en":
            return await self.whisper.transcribe(norm, TARGET_SAMPLE_RATE, language="en")
        if language == "te":
            return await self.indic.transcribe(norm, TARGET_SAMPLE_RATE, language="te")

        # Mixed mode: IndicConformer preserves Telugu syntax & phonetic English quickly (~0.5-1s).
        if language == "mixed":
            indic_res = await self.indic.transcribe(norm, TARGET_SAMPLE_RATE, language="te")
            if indic_res.text:
                return STTResult(
                    text=indic_res.text,
                    detected_language="mixed",
                    confidence=indic_res.confidence,
                    provider=f"{self.name}({indic_res.provider})",
                    model=indic_res.model,
                    simulated=False,
                    latency_ms=indic_res.latency_ms,
                )

        # Auto mode: check English confidence first, route Telugu/uncertain to IndicConformer
        whisper_res = await self.whisper.transcribe(norm, TARGET_SAMPLE_RATE, language="auto")
        if (
            whisper_res.detected_language == "en"
            and whisper_res.confidence >= self.english_confidence_threshold
            and whisper_res.text
        ):
            return whisper_res

        indic_res = await self.indic.transcribe(norm, TARGET_SAMPLE_RATE, language="te")
        if indic_res.text:
            return STTResult(
                text=indic_res.text,
                detected_language="te",
                confidence=indic_res.confidence,
                provider=f"{self.name}({indic_res.provider})",
                model=indic_res.model,
                simulated=False,
                latency_ms=round(whisper_res.latency_ms + indic_res.latency_ms, 2),
            )
        return whisper_res
