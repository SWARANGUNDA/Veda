# VEDA Phase 1 Architecture (Working Text Vertical Slice)

**Phase:** 1 (Text Vertical Slice)  
**Cost Mode:** ₹0 local-only (`ALLOW_PAID_SERVICES=false`)

## Flow

`React + TypeScript PWA (127.0.0.1:5173)` -> `Vite /api proxy` -> `FastAPI (127.0.0.1:8000)` -> `Bearer Auth & Policy Gate` -> `ChatOrchestrator` -> `OllamaLLMProvider (127.0.0.1:11434)` or `MockLLMProvider`

## Implemented Contracts

* `GET /health` -> returns real `ollama_reachable`, `llm_provider`, `llm_model`, `paid_services_enabled`, `auth_configured`, `timezone`, and UTC timestamp.
* `POST /api/chat` (Bearer auth) -> accepts `{ session_id?, text, language, provider }`, enforces `ALLOW_PAID_SERVICES=false`, streams from Ollama with client-disconnect & timeout cancellation, and returns `{ event_id, session_id, correlation_id, language, response, provider, model, simulated, latency_ms, proposed_actions, timestamp_utc, display_time_ist }`.
* `GET /api/chat/{session_id}` & `DELETE /api/chat/{session_id}` (Bearer auth) -> inspect or clear bounded in-memory session context (`MAX_TURNS_PER_SESSION=20`).
* Structured error envelope (`ErrorResponse`) across `401`, `403`, `422`, `502`, `503`, `504` with `correlation_id` and `retryable`.

## Security & Honesty Controls

* `VEDA_AUTH_TOKEN` validated with `secrets.compare_digest` (stored in `.env`, entered into browser `sessionStorage` at runtime, never bundled in frontend code).
* Exact CORS origins from `.env` (`http://127.0.0.1:5173,http://localhost:5173`).
* Secret redaction helper (`redact_secrets`) applied to diagnostic metadata logs.
* Simulated mock mode explicitly marks `simulated=True` and renders a `SIMULATED` badge in the UI.
