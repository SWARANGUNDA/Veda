# VEDA Phase 0 Audit Report

**Date:** 2026-12-17  
**Auditor:** Antigravity  
**Scope:** Hardware & tool inspection, candidate repository/license/compatibility audit, Telugu/English/mixed benchmarks, and voice framework recommendation.  
**Cost Incurred:** ₹0 (`ALLOW_PAID_SERVICES=false`)

---

## 1. Local Hardware & Environment Inspection

| Component | Observed Value | Implications for VEDA |
|---|---|---|
| **OS** | Microsoft Windows 11 Home Single Language (64-bit, `10.0.26300`) | Windows-first target confirmed. |
| **CPU** | 13th Gen Intel Core i7-1355U (10 cores, 12 logical processors) | Good single/multi-core CPU, but no discrete AI accelerator. |
| **RAM** | ~15.69 GB total (`16,454,352` KB); ~4.1 GB free at idle | Tight when running LLM + STT + TTS + browser concurrently; must keep models lean and avoid heavy PyTorch diffusion stacks alongside 4B+ LLMs. |
| **GPU** | Intel Iris Xe Graphics (~2 GB shared); `nvidia-smi` not found (no CUDA) | **CPU-only inference** (`ctranslate2` `int8`, ONNX Runtime CPU, Ollama CPU/iGPU). |
| **Disk** | `C:` 151.19 GB free / 303.44 GB used | Sufficient for models, local SQLite, and workspace. |
| **Audio Hardware** | Realtek Audio (Microphone & Speakers), Intel Smart Sound USB/BT, Bluetooth headsets | Local mic/speaker and BT endpoints present. |
| **Windows TTS Voices** | SAPI: David (`en-US`), Hazel (`en-GB`), Zira (`en-US`); OneCore: Heera & Ravi (`en-IN`), Mark, George, Susan | **No built-in `te-IN` (Telugu) offline Windows voice** installed. |
| **Git** | `2.52.0.windows.1` | Workspace initialized locally (`origin` set to `https://github.com/SWARANGUNDA/Veda.git`). |
| **Python** | `3.12.10` via `py -3.12` (`C:\Users\swara\AppData\Local\Programs\Python\Python312\python.exe`) | **Python 3.11 is NOT installed.** Both Pipecat (`>=3.11`) and LiveKit Agents (`>=3.10`) support Python 3.12. **Pitfall:** bare `python` resolves to `WindowsApps\python.exe` stub and hung `pip` in venvs; always use `py -3.12`. |
| **Node / npm** | Node `v22.18.0`, npm `10.9.3` | Ready for Phase 1 React + TypeScript PWA. |
| **Ollama** | `0.19.0` installed; `gemma3:4b` cached locally | Server was stopped by default; started cleanly on `127.0.0.1:11434`. |
| **Missing Tools** | `ffmpeg` (NOT FOUND), `uv` (NOT FOUND) | `faster-whisper` bundles PyAV (`av`), and `pip` works natively; `ffmpeg` will still be helpful later for media conversion. |
| **OneDrive Pitfall** | Workspace is inside `C:\Users\swara\OneDrive\...` | Creating `.venv` inside OneDrive causes heavy file-sync overhead. Ensure `.venv/` is gitignored and consider keeping heavy caches outside OneDrive. |

---

## 2. Candidate Repository & License Audit

All 10 repositories from the specification were shallow-cloned into `vendor-audit/` (gitignored).

| Candidate | Commit SHA (Audited Date) | Code License | Model / Data License & Obligations | Python / Win11 Compatibility | Audit Verdict |
|---|---|---|---|---|---|
| [`pipecat-ai/pipecat`](https://github.com/pipecat-ai/pipecat) | `595cbf52ccb3d824f4f62a8fea482811d4ad407f` (2026-12-17) | **BSD-2-Clause** | Bundled Silero VAD & Smart Turn v3 ONNX weights included under open-source terms. | `>=3.11`; `pipecat-ai[whisper,silero,ollama,websocket,local]==1.18.0` installed cleanly on Win11 Py3.12 with prebuilt `PyAudio` wheel. | **Recommended** voice pipeline framework. |
| [`pipecat-ai/pipecat-examples`](https://github.com/pipecat-ai/pipecat-examples) | `5cb8e38c92dd7fb3bd2878fbed9e16af66dd5a31` (2026-12-16) | **BSD-2-Clause** | N/A | Includes `websocket`, `push-to-talk`, `p2p-webrtc`, `exotel-chatbot`, and `whatsapp` WebRTC examples. | **Approved reference** for Phases 2, 5, 6. |
| [`livekit/agents`](https://github.com/livekit/agents) | `943593942577bd69c90c52b7ca1bcba577c9f38f` (2026-12-17) | **Apache-2.0** | **Proprietary `MODEL_LICENSE`**: LiveKit models may *only* be used with LiveKit Agents (no standalone/other framework use). | `>=3.10`; `livekit-agents[silero,openai]==1.9.4` installed on Win11 Py3.12, but lacks native `faster-whisper` and `piper-tts` plugins; assumes LiveKit RTC room/SFU. | **Not selected** (heavier footprint, no local Whisper/Piper plugins, proprietary model license). |
| [`SYSTRAN/faster-whisper`](https://github.com/SYSTRAN/faster-whisper) | `6cb639e70786aea42b9233006ae60eaf07190bdb` (2026-11-12) | **MIT** | Whisper weights are **MIT**. | `faster-whisper==1.2.1` has an **unbounded `av>=11` dependency**: `av==19.1.0` breaks `decode_audio()` (`TypeError: open() got an unexpected keyword argument 'metadata_errors'`). Passing raw PCM/numpy arrays (as Pipecat does) works; file decoding requires pinning `av<17`. | **Approved for English STT**; **insufficient alone for Telugu on CPU** (see Section 3). |
| [`AI4Bharat/IndicF5`](https://github.com/AI4Bharat/IndicF5) | `13f7c4d627cc10111aea8fe9c0039462cacacdc7` (2025-09-24) | **No `LICENSE` file in GitHub repo** | HuggingFace `ai4bharat/IndicF5` states **MIT**; trained on Rasa, IndicTTS, LIMMITS, IndicVoices-R (check dataset notices before redistribution). | **Dependency conflict:** `setup.py` pins `numpy<=1.26.4` (conflicts with Pipecat/LiveKit `numpy==2.5.5`), requires full PyTorch + `transformers`, and diffusion inference is too slow on CPU-only i7-1355U. | **Deferred** (incompatible with `numpy 2.x` and CPU latency budget). Replace initially with **Piper TTS**. |
| `rhasspy/piper-voices` (`te_IN-padmavathi-medium`) + `piper-tts` | Evaluated via `pipecat-ai[piper]` (`1.9.2`) | **`piper-tts` Python package is GPL-3.0** | `te_IN-padmavathi-medium` & `venkatesh`: **CC-BY-4.0** (IndicVoices-R). `te_IN-maya`: **IITM IndicTTS** (non-resale/notice restrictions). | `piper-tts==1.9.2` installs cleanly on Win11 Py3.12 (`onnxruntime`). **License isolation:** Pipecat recommends `PiperHttpTTSService` (local HTTP subprocess) if distributing VEDA, to avoid GPL-3.0 copyleft propagation. | **Recommended local Telugu TTS** for Phase 2 (`padmavathi-medium` CC-BY-4.0). |
| [`ollama/ollama`](https://github.com/ollama/ollama) | `24ed293117bcd7f38404b8ad4d9db3fdc35febe2` (2026-12-16) | **MIT** | Model-dependent (e.g., Gemma Terms of Use for `gemma3:4b`; Apache-2.0 for `qwen2.5:3b`). | Local `0.19.0` server works via OpenAI-compatible `/v1` endpoint. | **Approved** local LLM runtime. |
| [`dscripka/openWakeWord`](https://github.com/dscripka/openWakeWord) | `368c03716d1e92591906a84949bc477f3a834455` (2025-12-30) | **Apache-2.0** | Check individual wake-word model weights. | `>=3.10`; uses `onnxruntime` and `PyAudioWPatch` on Windows x86_64 (skips Linux-only `speexdsp-ns` and `ai-edge-litert`). | **Deferred to Phase 2b** (after push-to-talk is stable). |
| [`mem0ai/mem0`](https://github.com/mem0ai/mem0) | `01e71093f862b7a76d83384433f7be3a955da06e` (2026-12-16) | **Apache-2.0** | N/A | `2.2.1` pulls `qdrant-client`, `openai`, and **`posthog>=7.14.0` telemetry** by default. | **Not needed in MVP**; use SQLite + keyword search first (Phase 3). |
| [`microsoft/playwright`](https://github.com/microsoft/playwright) | `d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0` (2026-12-16) | **Apache-2.0** | Chromium/browser binaries carry respective licenses. | Mature Node/Python Windows support. | **Approved for Phase 7** (allowlisted browser tasks). |
| [`fbsamples/whatsapp-api-examples`](https://github.com/fbsamples/whatsapp-api-examples) | `de70ee908a67026e642aaee3703d20464e2a9466` (2023-06-06) | **Meta Platform License** | Restricted to Facebook/Meta platform APIs; subject to Meta Platform Policy. | Stale (2023); reference only. | **Reference only**; use Pipecat/custom typed adapter + local simulator in Phase 6. |

---

## 3. Empirical Benchmarks (Windows 11, i7-1355U CPU-Only, 16 GB RAM)

All tests ran in isolated venvs under `%LOCALAPPDATA%\veda-audit-venvs` with `gemma3:4b` on local Ollama `0.19.0`.

### 3.1 Local LLM (`ollama` + `gemma3:4b`)

| Prompt | Cold / Warm | TTFT | Total Time | Throughput | Output Quality |
|---|---|---|---|---|---|
| English intro (`en`) | Cold load | `14.57s` | `18.50s` | `6.4 tok/s` | Accurate |
| Telugu intro (`te`) | Warm | `3.95s` | `7.52s` | `5.4 tok/s` | Clean grammatical Telugu (`నేను VEDA...`) |
| Mixed Tenglish (`mixed`) | Warm | `3.66s` | `8.10s` | `6.6 tok/s` | Understands intent; slight awkward filler |

**Finding:** On CPU-only hardware, `gemma3:4b` warm TTFT alone (`3.66–3.95s`) already exceeds the aspirational `<= 3.0s` end-to-end voice response target. Phase 1 should benchmark a smaller local model (`qwen2.5:1.5b` / `qwen2.5:3b` / `gemma3:1b`) alongside `gemma3:4b`.

### 3.2 Local Telugu TTS (`piper-tts==1.9.2`, `te_IN-padmavathi-medium.onnx`, CPU)

Model load time: `1.387s` (`164.1 MB` RSS).

| Utterance | First-Chunk Latency | Total Synthesis Time | Generated Audio Length |
|---|---|---|---|
| `te_1` (warmup) | `5341.9 ms` | `5342.7 ms` | `4.67s` |
| `te_2` (warm) | **`288.1 ms`** | `288.3 ms` | `4.53s` |
| `mixed_1` (warm) | **`492.8 ms`** | `493.2 ms` | `4.01s` |
| `mixed_2` (warm) | **`328.4 ms`** | `328.6 ms` | `3.51s` |

**Finding:** Warm CPU Telugu TTS is **~0.29–0.49s** (~10x–15x faster than real-time), making Piper `te_IN-padmavathi-medium` viable on CPU at ₹0 cost.

### 3.3 Local STT (`faster-whisper==1.2.1`, CPU `int8`, `beam_size=1`)

Tested on 6 standardized WAV clips (2 English via SAPI, 2 Telugu + 2 Tenglish via Piper `te_IN`):

| Model | Load Time | Peak RSS | English (`en_1`, `en_2`) | Pure Telugu (`te_1`, `te_2`) | Mixed Tenglish (`mixed_1`, `mixed_2`) |
|---|---|---|---|---|---|
| **`tiny`** | `2.02s` | `150.7 MB` | **1.30–1.44s**, exact English | `0.74–7.59s`; auto-detected `si`/`te`, Romanized/Japanese/Tamil hallucinations | `7.87–12.55s`; garbled Latin/Thai output |
| **`base`** | `24.51s` (incl. DL) | `229.7 MB` | **2.51–2.63s**, exact English | `1.38–5.91s`; Romanized / Devanagari / Tamil script drift | `1.29–6.25s`; Devanagari / Tamil / Arabic script drift |
| **`small`** | `145.90s` (incl. DL) | **~928 MB** | `12.65–13.60s`, exact English | **`51.4–134.0s`**; severe hallucinations (Sinhala/Devanagari/gibberish) | **`44.6–59.2s`**; Devanagari/mixed hallucinations |

**Critical Finding:** Standard `faster-whisper` (`tiny`/`base`/`small`) on CPU is **excellent for English (`tiny`/`base`: 1.3–2.6s)**, **unusable for Telugu script or Tenglish** (wrong scripts, hallucinations, and `small` takes >44s/clip). In **Phase 2**, VEDA should use a **pluggable STT adapter**—`faster-whisper tiny/base` for local English, and evaluate an Indic-fine-tuned Telugu ASR model (e.g., AI4Bharat IndicWhisper/IndicConformer) or an owner-approved free-tier cloud STT quota for Telugu/mixed speech.

### 3.4 Voice Pipeline Framework Comparison (`Pipecat` vs `LiveKit Agents`)

| Metric | Pipecat `1.18.0` (`SileroVAD + LocalSmartTurn v3 + Whisper + Ollama + Piper te_IN`) | LiveKit Agents `1.9.4` (`SileroVAD + OpenAI/Ollama`, no local STT/TTS) |
|---|---|---|
| **Import + VAD Init** | `16.47s` import; `0.46s` Silero VAD (`135.7 MB` RSS) | `20.63s` import; `0.62s` Silero VAD (`173.3 MB` RSS) |
| **Pipeline / Session Init** | `3.19–6.05s` (`316.7 MB` RSS, all 4 local models loaded) | `0.54s` (`174.8 MB` RSS, VAD+LLM client only) |
| **Warm Turn First-Audio Latency** | **`5.97s`** (includes ~1.0s turn-stop delay + `gemma3:4b` CPU + Piper `0.25s` Telugu TTS) | `5.58s` text-only turn (no TTS synthesis) |
| **Interruption Propagation** | **`8.56–9.59 ms`** (`InterruptionFrame` broadcast) | Supported via `AgentSession` (requires RTC room or console audio) |
| **Peak RSS Memory** | **`349.0–370.7 MB`** (full pipeline) | **`577.3 MB`** (without STT or TTS loaded) |
| **FastAPI Integration** | Native `FastAPIWebsocketTransport` on `/ws/voice` + `SmallWebRTCTransport` + `LocalAudioTransport` | Designed around LiveKit WebRTC SFU server (`rtc.Room`) |
| **Native Local Plugins** | Built-in Whisper, Ollama, Piper, Silero | No native `faster-whisper` or `piper-tts` plugin |

---

## 4. Cost & Risk Decision

* **Current Cost:** **₹0**. All audited components run locally (`ALLOW_PAID_SERVICES=false`).
* **Key Risks Identified:**
  1. **CPU Latency Budget:** `gemma3:4b` + CPU STT cannot meet `< 3s` median response for Telugu without either a smaller/faster local LLM + Indic ONNX STT or explicit owner approval of a zero-cost free cloud tier (with strict daily rate limits and billing disabled).
  2. **Whisper `av` Incompatibility:** Pin `av<17` if calling `faster_whisper` on audio files.
  3. **Piper GPL-3.0 Isolation:** Use `PiperHttpTTSService` (separate local process) rather than in-process `piper-tts` if VEDA is ever distributed.
  4. **Python Version:** Use `py -3.12` (installed) instead of `py -3.11` (not installed) and avoid the `WindowsApps\python.exe` stub.

---

## 5. Recommendation

Select **Pipecat (`pipecat-ai==1.18.0`)** as VEDA's single voice pipeline framework. See [ADR 0001](file:///c:/Users/swara/OneDrive/Desktop/PDOCS/VEDA/docs/decisions/0001-voice-framework.md) for the formal decision record awaiting owner approval before Phase 1 begins.
