# ADR 0001: Voice Pipeline Framework Selection

**Status:** Accepted (Owner Approved on 2026-12-18)  
**Date:** 2026-12-17  
**Phase:** Phase 0 — Architecture & Reuse Audit  

## Context

VEDA requires a Windows-first, local-first, bilingual (English + Telugu + code-switching) voice pipeline (`VAD -> STT -> LLM -> TTS`) integrated with a Python FastAPI backend (`POST /api/chat`, `WebSocket /ws/voice`) and a React + TypeScript PWA, operating at a target ₹0 additional software cost.

Per Section 4 and Section 12 of `VEDA-Blueprint.docx`, two candidate voice frameworks were audited and benchmarked on the target machine (Windows 11, Intel Core i7-1355U CPU-only, 16 GB RAM, Python 3.12.10):
1. **Pipecat (`pipecat-ai==1.18.0`)** — primary candidate
2. **LiveKit Agents (`livekit-agents==1.9.4`)** — alternative candidate

## Decision

**Recommend selecting Pipecat (`pipecat-ai==1.18.0`)** as VEDA's sole voice pipeline orchestration framework (with a clean `VoicePipeline` / provider adapter boundary so STT, LLM, and TTS backends remain swappable).

## Evidence & Rationale

1. **License Clarity:** Pipecat is pure **BSD-2-Clause**, including its bundled Silero VAD and Local Smart Turn v3 ONNX weights. LiveKit Agents uses Apache-2.0 for SDK code, but enforces a proprietary **`MODEL_LICENSE`** restricting LiveKit models exclusively to the LiveKit Agents framework.
2. **Native Local-First Stack:** Pipecat ships first-party support for `WhisperSTTService` (`faster-whisper`), `OLLamaLLMService`, `PiperTTSService`/`PiperHttpTTSService`, `SileroVADAnalyzer`, `LocalAudioTransport`, `SmallWebRTCTransport`, and **`FastAPIWebsocketTransport`**. LiveKit Agents lacks native `faster-whisper` and `piper-tts` plugins and primarily expects a LiveKit WebRTC SFU server (`rtc.Room`).
3. **Lower Memory Footprint on 16 GB RAM:** In Phase 0 benchmarks with `gemma3:4b`, Pipecat ran the complete local pipeline (Silero VAD + LocalSmartTurn v3 + Faster-Whisper + Ollama + Piper `te_IN`) at **`349.0–370.7 MB` RSS** with **`8.56–9.59 ms` interruption propagation**. LiveKit Agents consumed **`577.3 MB` RSS** for a text-only `AgentSession` turn without STT or TTS models loaded.
4. **Windows Python 3.12 Compatibility:** `pipecat-ai[whisper,silero,ollama,websocket,local]` installed cleanly via `py -3.12` using prebuilt Windows wheels (`PyAudio-0.2.14`, `onnxruntime-1.32.0`, `ctranslate2-4.9.3`).
5. **Phase 5–6 Alignment:** `pipecat-examples` already provides BSD-2-Clause reference patterns for `exotel-chatbot` (India telephony WebSocket streaming) and `whatsapp` (Cloud API WebRTC), avoiding a framework rewrite later.

## Consequences & Mitigations

* **GPL-3.0 Isolation for Piper TTS:** In-process `piper-tts` is GPL-3.0. We will keep TTS behind an adapter and support `PiperHttpTTSService` (local subprocess) if redistribution compliance is required.
* **PyAV Pinning:** Pin `av<17` if file-based `faster-whisper` decoding is used, due to `av==19.1.0` breaking `faster_whisper.audio.decode_audio()`.
* **Telugu STT Adapter:** Because standard `faster-whisper` (`tiny`/`base`/`small`) underperforms on Telugu script on CPU, Phase 2 will abstract STT behind VEDA's `transcribe(audio)` interface so English (`faster-whisper`) and Telugu/Tenglish (Indic ONNX ASR or owner-approved free-tier cloud quota) can be routed cleanly.
* **Python Pin:** Standardize on Python `3.12` (`py -3.12`) rather than `3.11`, as `3.12.10` is installed and officially recommended by Pipecat.

## Approval Gate

Approved by owner on 2026-12-18 to use **Pipecat (`pipecat-ai==1.18.0`)** starting in Phase 2, following the Phase 1 text vertical slice.
