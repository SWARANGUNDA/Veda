"""Audio normalization, resampling, WAV packaging, and VAD helpers."""

import io
import wave
from typing import Literal

import numpy as np

TARGET_SAMPLE_RATE = 16000


def pcm16_to_float32(pcm_bytes: bytes) -> np.ndarray:
    """Convert little-endian signed 16-bit mono PCM bytes to normalized float32 [-1, 1]."""
    if not pcm_bytes:
        return np.zeros(0, dtype=np.float32)
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    arr = np.frombuffer(pcm_bytes[:usable], dtype="<i2").astype(np.float32)
    return arr / 32768.0


def float32_to_pcm16(samples: np.ndarray) -> bytes:
    """Convert float32 [-1, 1] audio samples to little-endian 16-bit PCM bytes."""
    if samples.size == 0:
        return b""
    clipped = np.clip(samples, -1.0, 1.0)
    return (clipped * 32767.0).astype("<i2").tobytes()


def resample_float32(samples: np.ndarray, src_rate: int, dst_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray:
    """Resample mono float32 audio using linear interpolation."""
    if samples.size == 0 or src_rate == dst_rate or src_rate <= 0:
        return samples.astype(np.float32, copy=False)
    n_out = max(1, int(round(samples.size * dst_rate / src_rate)))
    x_old = np.arange(samples.size, dtype=np.float64)
    x_new = np.linspace(0.0, samples.size - 1, n_out, dtype=np.float64)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def normalize_pcm16(pcm_bytes: bytes, src_rate: int, dst_rate: int = TARGET_SAMPLE_RATE) -> bytes:
    """Normalize mono PCM16 audio to `dst_rate`."""
    if src_rate == dst_rate:
        return pcm_bytes
    arr = pcm16_to_float32(pcm_bytes)
    resampled = resample_float32(arr, src_rate, dst_rate)
    return float32_to_pcm16(resampled)


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int) -> bytes:
    """Wrap raw mono 16-bit PCM bytes in a standard RIFF WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def compute_rms(pcm_bytes: bytes) -> float:
    """Compute normalized RMS amplitude [0, 1] for a PCM16 chunk."""
    arr = pcm16_to_float32(pcm_bytes)
    if arr.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(arr))))


class StreamingVAD:
    """Voice Activity Detector wrapping Pipecat's Silero ONNX model with RMS fallback."""

    def __init__(
        self,
        *,
        sample_rate: int = TARGET_SAMPLE_RATE,
        use_silero: bool = True,
        confidence_threshold: float = 0.55,
        rms_threshold: float = 0.02,
        silence_chunks_to_stop: int = 18,
    ) -> None:
        self.sample_rate = sample_rate
        self.confidence_threshold = confidence_threshold
        self.rms_threshold = rms_threshold
        self.silence_chunks_to_stop = silence_chunks_to_stop
        self.in_speech = False
        self._silent_chunks = 0
        self._silero = None
        if use_silero:
            try:
                from pipecat.audio.vad.silero import SileroVADAnalyzer
                from pipecat.audio.vad.vad_analyzer import VADParams

                analyzer = SileroVADAnalyzer(
                    sample_rate=sample_rate,
                    params=VADParams(confidence=confidence_threshold),
                )
                self._silero = analyzer
            except Exception:
                self._silero = None

    def process_chunk(self, pcm_bytes: bytes) -> Literal["speech_start", "speech_continue", "speech_end", "silence"]:
        """Evaluate a PCM16 chunk and return VAD state transition."""
        is_voice = self._is_voice_chunk(pcm_bytes)
        if is_voice:
            self._silent_chunks = 0
            if not self.in_speech:
                self.in_speech = True
                return "speech_start"
            return "speech_continue"

        if self.in_speech:
            self._silent_chunks += 1
            if self._silent_chunks >= self.silence_chunks_to_stop:
                self.in_speech = False
                self._silent_chunks = 0
                return "speech_end"
            return "speech_continue"
        return "silence"

    def _is_voice_chunk(self, pcm_bytes: bytes) -> bool:
        if not pcm_bytes:
            return False
        rms = compute_rms(pcm_bytes)
        if self._silero is not None and len(pcm_bytes) >= 1024:
            try:
                prob = float(self._silero.voice_confidence(pcm_bytes[:1024]))
                return prob >= self.confidence_threshold and rms >= (self.rms_threshold * 0.4)
            except Exception:
                pass
        return rms >= self.rms_threshold

    def reset(self) -> None:
        """Reset active speech tracking."""
        self.in_speech = False
        self._silent_chunks = 0
