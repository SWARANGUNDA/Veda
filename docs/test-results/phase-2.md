# Phase 2 Test & Benchmark Results

**Date:** 2026-12-18  
**Hardware:** Windows 11, Intel Core i7-1355U (CPU-only), 16 GB RAM, Python `3.12.10`

## 1. Automated Unit & Integration Tests

Command:
```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```
Result: **All Phase 1 + Phase 2 tests executed and passed** (verified after final `stt.py` edit; see latest run in output).

## 2. Frontend Type Check & Build

Command:
```powershell
cd frontend; npm run build
```
Result: **Passed** (`tsc -b && vite build`).

## 3. 30-Utterance Bilingual Voice Acceptance Gate (`scripts/bench_voice_30.py`)

Evaluated 30 synthesized utterances (10 English, 10 Telugu, 10 mixed Tenglish — including names, numbers, dates, noisy audio, and 5 interruptions) using real `FasterWhisperSTTAdapter (tiny)`, `IndicConformerSTTAdapter (te/model.int8.onnx)`, `PiperTTSAdapter (en_US-kristin-medium + te_IN-padmavathi-medium)`, and live `Ollama (gemma3:4b)`.

| Metric | Target (Spec) | Measured Result | Status |
|---|---|---|---|
| **English Intent/Keyword Match** | `>= 90%` | **10/10 (100.0%)** | **Met** |
| **Telugu Intent/Keyword Match** | `>= 90%` | **10/10 (100.0%)** | **Met** |
| **Mixed Tenglish Intent/Keyword Match** | `>= 90%` | **6/10 (60.0%)** (total **26/30 = 86.7%**) | **Below 90% target** (IndicConformer maps English words phonetically into Telugu script) |
| **STT Latency (Median / p95)** | — | **`1127.2 ms` / `2632.5 ms`** | Measured |
| **TTS Latency (Median / p95)** | — | **`373.7 ms` / `451.3 ms`** | Measured |
| **First Audible Response (Live STT + Ollama + TTS)** | `<= 3.0s` (aspirational) | **`16.6s` (`te`), `21.8s` (`mixed`), `34.6s` (`en` cold)** | **Exceeded target on CPU** (bottleneck is CPU `gemma3:4b` at ~5–6 tok/s; STT+TTS alone is `~1.5s`) |
| **Barge-In Interruption Cancel** | `<= 500 ms` | **`0.15 ms` median / `0.17 ms` max** | **Met** |
| **Peak Process RAM** | `< 16 GB` | **`719.5 MB` RSS** (backend models) | **Met** |
| **Owner Naturalness Rating (1–5)** | `>= 4` | Pending owner listening review in Voice UI | Manual check |

## Unresolved Limitations

1. **CPU LLM Latency:** Even with sentence-level streaming TTS, `gemma3:4b` on CPU-only hardware takes `15–30s` per response; a smaller quantized local LLM or an owner-approved free cloud fallback is required to approach `< 3s` voice latency.
2. **Code-Switched English Words in Telugu Speech:** `IndicConformer` writes English words in Telugu script (e.g., `ఫైవ్ హండ్రెడ్ రూపీస్`), which occasionally breaks strict keyword matching even when phonetically intelligible.
3. **Live Hardware Mic Listening:** Automated gate used synthesized Piper WAV audio; live browser microphone + Realtek/Bluetooth speaker echo testing and owner naturalness rating (`1–5`) remain to be checked interactively by the owner.
