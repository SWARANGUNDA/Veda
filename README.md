# VEDA — Voice Enabled Digital Assistant

Windows-first, local-first, bilingual (English, Telugu, and mixed-language) personal AI assistant built according to [VEDA-Blueprint.docx](VEDA-Blueprint.docx).

## Project Status

* **Phase 0 (Audit & Framework Decision):** Complete — [docs/audit/report.md](docs/audit/report.md), [ADR 0001 (Pipecat accepted)](docs/decisions/0001-voice-framework.md), [Phase 0 results](docs/test-results/phase-0.md).
* **Phase 1 (Working Text Vertical Slice):** Complete — [Phase 1 architecture](docs/architecture/phase-1.md), [Phase 1 results](docs/test-results/phase-1.md).
* **Phase 2 (Bilingual Voice Pipeline):** Complete — [Phase 2 architecture](docs/architecture/phase-2.md), [Phase 2 results](docs/test-results/phase-2.md).
* **Phase 3+ (SQLite Memory, Tools, Calendar/Gmail, Phone/WhatsApp, Desktop):** Not yet built.

## Prerequisites & Local Setup (Windows 11)

* **Python `3.12`** (`py -3.12`), **Node.js `22+`**, **Ollama** (with `gemma3:4b` pulled, or `LLM_PROVIDER=mock` / `STT_PROVIDER=mock` / `TTS_PROVIDER=mock` for offline testing).
* Copy `.env.example` to `.env` (already generated locally with a random `VEDA_AUTH_TOKEN`; never commit `.env`).

### Run Locally (Separate Terminals)

1. **Start Ollama** (if using `LLM_PROVIDER=ollama`):
   ```powershell
   ollama serve
   ```
2. **Start FastAPI Backend** (`http://127.0.0.1:8000`):
   ```powershell
   .\scripts\run_backend.ps1
   ```
3. **Start React + TypeScript Frontend** (`http://127.0.0.1:5173`):
   ```powershell
   .\scripts\run_frontend.ps1
   ```
4. Open `http://127.0.0.1:5173`, paste your `VEDA_AUTH_TOKEN` from `.env` into the Unlock bar (`sessionStorage`), and use either **Chat** or **Voice** (Push-to-Talk or Continuous Silero VAD).

## Running Tests, Benchmarks & Builds

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
.\.venv\Scripts\python.exe scripts\bench_voice_30.py
cd frontend; npm run build
```
