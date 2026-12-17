# Phase 0 Test & Benchmark Results

**Date:** 2026-12-17  
**Environment:** Windows 11 Home (`10.0.26300`), Intel Core i7-1355U, 16 GB RAM, CPU-only, Python `3.12.10`, Ollama `0.19.0` (`gemma3:4b`)

## Commands Executed

1. **Hardware & Tool Inspection**
   - `Get-CimInstance Win32_OperatingSystem / Win32_Processor / Win32_VideoController / Win32_SoundDevice`
   - `git --version`, `py -0p`, `node --version`, `npm --version`, `ollama serve`
2. **Candidate Clone & Metadata Audit**
   - Shallow-cloned all 10 candidate repos into `vendor-audit/` and verified commit SHAs and `LICENSE`/`pyproject.toml`/`setup.py` files.
3. **Isolated Dependency Compatibility Installs (`py -3.12`)**
   - `pipecat-ai[whisper,silero,ollama,websocket,local]==1.18.0` + `piper-tts==1.9.2` + `psutil==7.2.2` -> **PASSED** (exit code 0).
   - `livekit-agents[silero,openai]==1.9.4` + `faster-whisper==1.2.1` -> **PASSED** (exit code 0).
4. **Benchmarks**
   - Ollama `gemma3:4b` EN/TE/mixed streaming test -> **PASSED** (`14.57s` cold TTFT, `3.66–3.95s` warm TTFT, `5.4–6.6 tok/s`).
   - Piper `te_IN-padmavathi-medium` TTS -> **PASSED** (`1.39s` load, `288–493 ms` warm synthesis, `164.1 MB` RSS).
   - `faster-whisper==1.2.1` (`tiny`, `base`, `small`) on 6 WAVs (`en_1`, `en_2`, `te_1`, `te_2`, `mixed_1`, `mixed_2`):
     - File-path mode crashed with `av==19.1.0` (`TypeError: open() got an unexpected keyword argument 'metadata_errors'`).
     - Numpy array mode (`16 kHz float32`) **PASSED** execution: English accurate (`1.3–2.6s` on `tiny`/`base`), Telugu/mixed failed script accuracy across `tiny`/`base`/`small` on CPU (`small` took `44.6–134.0s` per clip at `~928 MB` RAM).
   - Pipecat minimal pipeline (`WhisperSTTService + OLLamaLLMService + PiperTTSService + SileroVADAnalyzer`) -> **PASSED** (`3.19–6.05s` init, `5.97s` warm Telugu LLM+TTS first-audio, `8.56–9.59 ms` interruption propagation, `349 MB` RSS).
   - LiveKit Agents minimal session (`silero.VAD + openai.LLM.with_ollama`) -> **PASSED** (`0.54s` init, `5.58s` text-only turn without TTS/STT, `577.3 MB` RSS).

## Unresolved Issues for Phase 1 / Phase 2

1. `ffmpeg` is not installed on the system (note: `av` handles in-Python decoding if pinned `<17`, or install `ffmpeg` if needed in Phase 2).
2. `gemma3:4b` warm TTFT (`~3.7–4.0s`) and CPU `faster-whisper` Telugu limitations mean Phase 1 should also benchmark a faster local LLM (`qwen2.5:1.5b` / `qwen2.5:3b`) and Phase 2 must benchmark Indic-specific Telugu STT.
3. No built-in Windows `te-IN` voice is installed; Piper `te_IN-padmavathi-medium` covers local Telugu TTS.
