# Phase 1 Test & Verification Results

**Date:** 2026-12-18  
**Commit Scope:** Phase 1 — Working Text Vertical Slice (FastAPI + Ollama + React/TypeScript)

## 1. Automated Backend Unit & Integration Tests

Command:
```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```

Result: **15 passed in 3.47s** (`test_phase1.py`):
* `test_health_ok_with_mock_and_unreachable_ollama` — PASSED
* `test_health_degraded_when_ollama_primary_is_down` — PASSED
* `test_chat_requires_valid_bearer_token` — PASSED
* `test_chat_mock_bilingual_and_session_history` — PASSED
* `test_chat_ollama_streaming_adapter_success` — PASSED
* `test_chat_malformed_payload_returns_structured_422` (7 invalid payload cases) — PASSED
* `test_chat_provider_failures_return_structured_errors` (`503` ConnectError, `504` ReadTimeout, `502` HTTP 500) — PASSED
* `test_policy_blocks_paid_provider_and_redacts_secrets` — PASSED
* `test_ollama_provider_supports_task_cancellation` — PASSED

## 2. Frontend Type Check & Production Build

Command:
```powershell
cd frontend; npm run build
```

Result: **PASSED** (`tsc -b && vite build`, 34 modules transformed, `dist/assets/index-Mzz2g-BM.js 236.01 kB`, `built in 1.95s`, 0 vulnerabilities from `npm install`).

## 3. Live End-to-End Verification (Local Uvicorn + Local Ollama `gemma3:4b`)

| Check | Outcome | Observed Details |
|---|---|---|
| `GET /health` | **PASSED** (`200`) | `status: ok`, `ollama_reachable: true`, `paid_services_enabled: false`, `timezone: Asia/Kolkata` |
| Unauthorized `POST /api/chat` | **PASSED** (`401`) | Structured `error.code = "unauthorized"` |
| Mock Mode (`provider="mock"`) | **PASSED** (`200`) | `simulated: true`, `[Simulated Mock] Hello, I am VEDA...` |
| Live Ollama English (`en`) | **PASSED** (`200`) | `13.26s`, `simulated: false`, clean English VEDA intro |
| Live Ollama Telugu (`te`) | **PASSED** (`200`) | `15.15s`, `simulated: false`, clean Telugu script (`నేను వేదా...`, no garbled transliteration) |
| Live Ollama Mixed (`mixed`) | **PASSED** (`200`) | `19.10s`, `simulated: false`, honestly refused reminder action because Phase 1 tools are not enabled |

## Unresolved Limitations

1. **CPU Response Time (`gemma3:4b`):** Live full-reply generation took `13.3–19.1s` on i7-1355U CPU (`34.4s` on cold load). Pulling and testing a smaller model (`qwen2.5:1.5b` / `qwen2.5:3b`) remains recommended before Phase 2 voice.
2. **Mixed-Script Tenglish Bias:** Under `language="mixed"`, `gemma3:4b` respected tool honesty cleanly, though it replied in English rather than Latin-script Tenglish words.
3. **Browser UI Live Click-Through:** Built bundle verified (`tsc -b && vite build`), backend endpoints verified live; interactive browser UI click-through with the user's `VEDA_AUTH_TOKEN` can be tested directly after launching both terminals.
4. **Persistence:** Phase 1 session history is bounded in-memory (`20` turns/session); SQLite persistence arrives in Phase 3.
