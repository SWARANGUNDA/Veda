"""Typed Text-to-Speech adapters: Mock, local Piper (EN/TE), and Piper HTTP."""

import asyncio
from pathlib import Path
import re
import time
from dataclasses import dataclass
from typing import Protocol

import httpx
import numpy as np

from backend.app.voice.audio import float32_to_pcm16, pcm16_to_wav_bytes

TELUGU_SPAN_RE = re.compile(r"([\u0c00-\u0c7f][\u0c00-\u0c7f\s,.;!?0-9-]*)")


@dataclass(frozen=True)
class TTSResult:
    """Normalized audio output returned by any TTS provider."""

    pcm16: bytes
    wav_bytes: bytes
    sample_rate: int
    locale: str
    provider: str
    voice: str
    simulated: bool
    latency_ms: float


class TTSProvider(Protocol):
    """Contract implemented by all VEDA TTS adapters."""

    name: str
    simulated: bool

    async def synthesize(
        self,
        text: str,
        *,
        locale: str = "auto",
        speech_rate: float = 1.0,
    ) -> TTSResult:
        """Synthesize `text` into 16-bit mono PCM & WAV audio."""


def detect_text_locale(text: str, requested_locale: str = "auto") -> str:
    """Choose `te` when Telugu Unicode characters are present, otherwise `en`."""
    if requested_locale in ("en", "te"):
        return requested_locale
    if any("\u0c00" <= ch <= "\u0c7f" for ch in text):
        return "te"
    return "en"


def split_bilingual_spans(text: str) -> list[tuple[str, str]]:
    """Split text into `(locale, substring)` spans so Telugu & English use native voices."""
    spans: list[tuple[str, str]] = []
    pos = 0
    for match in TELUGU_SPAN_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            en_part = text[pos:start].strip()
            if en_part:
                spans.append(("en", en_part))
        te_part = match.group(1).strip()
        if te_part:
            spans.append(("te", te_part))
        pos = end
    if pos < len(text):
        tail = text[pos:].strip()
        if tail:
            spans.append(("en", tail))
    return spans or [("en", text.strip())]


class MockTTSProvider:
    """Deterministic offline TTS mock generating a clean tone WAV envelope."""

    name = "mock"
    simulated = True

    def __init__(self, sample_rate: int = 22050) -> None:
        self.sample_rate = sample_rate

    async def synthesize(
        self,
        text: str,
        *,
        locale: str = "auto",
        speech_rate: float = 1.0,
    ) -> TTSResult:
        t0 = time.perf_counter()
        resolved = detect_text_locale(text, locale)
        duration = max(0.15, min(1.5, len(text) * 0.015 / max(0.5, speech_rate)))
        t = np.linspace(0.0, duration, int(self.sample_rate * duration), endpoint=False)
        freq = 520.0 if resolved == "te" else 440.0
        tone = (0.18 * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)
        pcm16 = float32_to_pcm16(tone)
        wav = pcm16_to_wav_bytes(pcm16, self.sample_rate)
        return TTSResult(
            pcm16=pcm16,
            wav_bytes=wav,
            sample_rate=self.sample_rate,
            locale=resolved,
            provider=self.name,
            voice=f"mock-{resolved}",
            simulated=True,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


class PiperTTSAdapter:
    """Local neural CPU TTS using Piper voices (`en_US-kristin-medium`, `te_IN-padmavathi-medium`)."""

    name = "piper"
    simulated = False

    def __init__(
        self,
        *,
        models_dir: str | Path,
        en_voice: str = "en_US-kristin-medium",
        te_voice: str = "te_IN-padmavathi-medium",
    ) -> None:
        self.models_dir = Path(models_dir)
        self.voice_ids = {"en": en_voice, "te": te_voice}
        self._voices: dict[str, object] = {}

    def _load_voice(self, locale: str):
        if locale in self._voices:
            return self._voices[locale]
        from piper_tts import PiperVoice
        from piper_tts.download_voices import download_voice

        self.models_dir.mkdir(parents=True, exist_ok=True)
        voice_id = self.voice_ids.get(locale, self.voice_ids["en"])
        onnx_path = self.models_dir / f"{voice_id}.onnx"
        if not onnx_path.exists():
            download_voice(voice_id, self.models_dir)
        voice = PiperVoice.load(str(onnx_path))
        self._voices[locale] = voice
        return voice

    def _synthesize_sync(self, text: str, locale: str, speech_rate: float) -> TTSResult:
        t0 = time.perf_counter()
        from piper_tts import SynthesisConfig

        length_scale = round(1.0 / max(0.6, min(1.8, speech_rate)), 3)
        syn_config = SynthesisConfig(length_scale=length_scale)
        spans = split_bilingual_spans(text) if locale == "auto" else [(locale, text)]

        pcm_parts: list[bytes] = []
        sample_rate = 22050
        used_voices: list[str] = []

        for span_locale, span_text in spans:
            if not span_text:
                continue
            voice = self._load_voice(span_locale)
            sample_rate = int(voice.config.sample_rate)
            used_voices.append(self.voice_ids[span_locale])
            for chunk in voice.synthesize(span_text, syn_config=syn_config):
                pcm_parts.append(chunk.audio_int16_bytes)

        pcm16 = b"".join(pcm_parts)
        wav = pcm16_to_wav_bytes(pcm16, sample_rate)
        resolved = detect_text_locale(text, locale)
        return TTSResult(
            pcm16=pcm16,
            wav_bytes=wav,
            sample_rate=sample_rate,
            locale=resolved,
            provider=self.name,
            voice="+".join(dict.fromkeys(used_voices)) or self.voice_ids[resolved],
            simulated=False,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    async def synthesize(
        self,
        text: str,
        *,
        locale: str = "auto",
        speech_rate: float = 1.0,
    ) -> TTSResult:
        cleaned = text.strip()
        if not cleaned:
            return TTSResult(
                pcm16=b"",
                wav_bytes=pcm16_to_wav_bytes(b"", 22050),
                sample_rate=22050,
                locale="en",
                provider=self.name,
                voice=self.voice_ids["en"],
                simulated=False,
                latency_ms=0.0,
            )
        return await asyncio.to_thread(self._synthesize_sync, cleaned, locale, speech_rate)


class PiperHttpTTSAdapter:
    """GPL-isolated Piper client talking to an external local Piper HTTP server."""

    name = "piper_http"
    simulated = False

    def __init__(self, *, base_url: str, sample_rate: int = 22050) -> None:
        self.base_url = base_url.rstrip("/")
        self.sample_rate = sample_rate

    async def synthesize(
        self,
        text: str,
        *,
        locale: str = "auto",
        speech_rate: float = 1.0,
    ) -> TTSResult:
        t0 = time.perf_counter()
        resolved = detect_text_locale(text, locale)
        async with httpx.AsyncClient(base_url=self.base_url, timeout=15.0) as client:
            resp = await client.post(
                "/",
                json={"text": text, "length_scale": round(1.0 / max(0.6, speech_rate), 3)},
            )
            resp.raise_for_status()
            wav = resp.content
        pcm16 = wav[44:] if len(wav) > 44 else b""
        return TTSResult(
            pcm16=pcm16,
            wav_bytes=wav,
            sample_rate=self.sample_rate,
            locale=resolved,
            provider=self.name,
            voice="piper-http",
            simulated=False,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
