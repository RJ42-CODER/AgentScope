# backend — API server and schema adapter (Owner: Soham)

## Modules

- `main.py` — FastAPI application (`/health`, `/ingest`, `/evaluate`, `/traces`, `/metrics`, `/replay`, `/chat`).
- `adapter.py` — 3-stage trace normalization (deterministic aliases first; conditional schema-only Adaption Responses API fallback with `4.5s` timeout and `store: false`).
- `database.py` — SQLite persistence (`traces` and `customer_memory`) in `backend/agentscope.db`.
- `models.py` — Pydantic v2 schemas (`CanonicalTrace`, `EvaluationResult`).
- `config.py` — `python-dotenv` environment loader (`backend/.env` then root `.env`) and CORS configuration.
- `tests/test_adapter_adaption.py` — Focused mocked tests for deterministic mapping and Adaption fallback.
