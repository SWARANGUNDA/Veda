# Third-Party Notices

This project integrates or references open-source components audited in Phase 0 ([docs/audit/report.md](docs/audit/report.md)).

## Phase 1 Runtime Dependencies

| Component | License | Notes |
|---|---|---|
| FastAPI | MIT | Web & API framework |
| Uvicorn | BSD-3-Clause | ASGI server |
| Pydantic / pydantic-settings | MIT | Schema validation & configuration |
| SQLAlchemy | MIT | Database toolkit |
| HTTPX | BSD-3-Clause | Async HTTP client for local Ollama |
| Python-dotenv | BSD-3-Clause | Local `.env` loading |
| React / TypeScript / Vite | MIT / Apache-2.0 | Frontend PWA client |
| Ollama (external local daemon) | MIT | Local LLM inference (`gemma3:4b` subject to Gemma Terms of Use) |

## Planned Phase 2+ Dependencies (Audited in Phase 0)

| Component | License | Obligations / Notes |
|---|---|---|
| Pipecat (`pipecat-ai`) | BSD-2-Clause | Voice pipeline orchestration, Silero VAD & Smart Turn v3 ONNX |
| Faster Whisper (`faster-whisper`) | MIT | Speech recognition (Whisper weights MIT) |
| Piper TTS (`piper-tts`) | GPL-3.0 (package) | Isolate via `PiperHttpTTSService` if distributing |
| `te_IN-padmavathi-medium` voice | CC-BY-4.0 | Attribution required (`ai4bharat/indicvoices_r`, PravalX) |
