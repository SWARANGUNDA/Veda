# Third-Party Notices

This project integrates or references open-source components audited in Phase 0 ([docs/audit/report.md](docs/audit/report.md)) and Phase 2.

## Runtime Dependencies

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
| Pipecat (`pipecat-ai==1.18.0`) | BSD-2-Clause | Voice pipeline orchestration, Silero VAD & Smart Turn v3 ONNX |
| Faster Whisper (`faster-whisper==1.2.1`) | MIT | Speech recognition (`av` pinned `<17` for `decode_audio` compatibility) |
| Sherpa-ONNX (`sherpa-onnx==2.0.4`) | Apache-2.0 | Local CPU ONNX ASR runtime |
| IndicConformer Telugu (`te/model.int8.onnx`) | MIT | AI4Bharat IndicConformer exported via `parismitaglobalsolutions/indicconformer-sherpa-onnx` |
| Piper TTS (`piper-tts==1.9.2`) | GPL-3.0 (package) | In-process by default for local dev; `PiperHttpTTSAdapter` isolates GPL via HTTP if distributing |
| `te_IN-padmavathi-medium` voice | CC-BY-4.0 | Attribution: `ai4bharat/indicvoices_r`, PravalX |
| `en_US-kristin-medium` voice | Public Domain | LibriVox public domain dataset (Bryce Beattie) |
