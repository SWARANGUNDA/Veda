"""Wake-word detection hooks (disabled by default until push-to-talk is active).

Note: `openWakeWord` ships pre-trained models (`hey_jarvis`, `alexa`, `hey_mycroft`,
`hey_rhasspy`) on Windows via `onnxruntime`, but does NOT ship a pre-trained `"VEDA"`
model. Custom `"VEDA"` wake-word weights must be trained separately; until then,
an available openWakeWord keyword or transcript prefix gate is used when enabled.
"""

from typing import Iterable

DEFAULT_WAKE_PHRASES = ("hey veda", "ok veda", "veda", "వేదా", "హే వేదా")


class WakeWordGate:
    """Evaluates transcript wake phrases or optional openWakeWord scores."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        keyword_model: str = "hey_jarvis",
        phrases: Iterable[str] = DEFAULT_WAKE_PHRASES,
    ) -> None:
        self.enabled = enabled
        self.keyword_model = keyword_model
        self.phrases = tuple(p.lower() for p in phrases)

    def matches_transcript(self, transcript: str) -> bool:
        """Return True if wake gating is disabled or transcript begins with a wake phrase."""
        if not self.enabled:
            return True
        norm = transcript.strip().lower()
        return any(norm == p or norm.startswith(f"{p} ") or norm.startswith(f"{p},") for p in self.phrases)
