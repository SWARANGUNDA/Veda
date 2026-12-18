# VEDA Phase 2 Architecture (Bilingual Voice Pipeline)

**Phase:** 2 (Voice Pipeline via Pipecat)  
**Cost Mode:** ₹0 local-only (`ALLOW_PAID_SERVICES=false`)

## Audio & Session Pipeline

`Browser Mic (16 kHz mono PCM16)` -> `WebSocket /ws/voice (first-frame token auth)` -> `VoiceSessionController` (`idle -> listening -> thinking -> speaking -> idle`) -> `SileroVADAnalyzer` / `PTT` -> `BilingualSTTAdapter` -> `ChatOrchestrator (Ollama / Mock)` -> `PiperTTSAdapter` (sentence-chunked `audio_chunk` WAV) -> `WebAudio Playback Queue`

## Provider Routing & Contracts

* **STT (`backend/app/adapters/stt.py`):**
  * `en` -> `FasterWhisperSTTAdapter` (`tiny`, CPU `int8`, `initial_prompt="VEDA, Swaran, Hyderabad, Telugu."`)
  * `te` / `mixed` -> `IndicConformerSTTAdapter` (`sherpa-onnx`, `te/model.int8.onnx`, MIT)
  * `auto` -> `FasterWhisperSTTAdapter` English confidence check (`>= 0.78`), automatically falling back to `IndicConformerSTTAdapter` for Telugu script preservation.
  * `mock` -> `MockSTTProvider` (`simulated=True`).
* **TTS (`backend/app/adapters/tts.py`):**
  * `PiperTTSAdapter` automatically splits mixed Telugu/English text spans so Telugu segments synthesize with `te_IN-padmavathi-medium` (`CC-BY-4.0`) and English segments with `en_US-kristin-medium` (`Public Domain`), supporting runtime `speech_rate`.
  * `PiperHttpTTSAdapter` supports external local HTTP isolation for GPL-3.0 `piper-tts`.
* **Pipecat Integration (`backend/app/voice/pipeline.py`):**
  * `build_pipecat_voice_pipeline` wires `SileroVADAnalyzer`, `VedaPipecatSTTProcessor`, `OLLamaLLMService`, and `PipelineWorker(allow_interruptions=True)`.
  * Turn-ID monotonicity (`active_turn_id`) cancels in-flight LLM/TTS tasks on `cancel` or VAD barge-in and discards stale audio chunks on both backend and browser client.
* **Wake Word (`backend/app/voice/wakeword.py`):**
  * Disabled by default (`WAKE_WORD_ENABLED=false`) until push-to-talk is verified; notes `openWakeWord` lacks a built-in `"VEDA"` model without custom training.
