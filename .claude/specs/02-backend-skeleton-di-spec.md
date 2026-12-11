---
name: 02-backend-skeleton-di-spec
description: Backend skeleton, config, DI (behavior-preserving) — Phase 1
---

# 02 Backend skeleton, config, DI (behavior-preserving)

**Branch:** `restructure/production-v1` (per `mainplan.md` Phase 1)

**Phase:** 1 — Backend skeleton, config, DI

**Parent plan:** [`.claude/specs/mainplan.md`](./mainplan.md)

---

## Feature Overview

- **Feature number:** 02
- **Feature name:** Backend skeleton, config, DI (behavior-preserving)
- **Purpose:** Transform the current flat‑script implementation (`main.py`, `config.py`, `errors.py`, `audit.py`) into a typed Python package with dependency injection, so the backend can be cleanly deployed on Vercel Functions and integrated with a Next.js frontend. All changes are behavior‑preserving: existing routes (`/health`, `/ask`, `/ask/stream`) and their contracts must remain identical.
- **Problem statement:** The current implementation is a single `main.py` file with all logic inline. There is no package structure, no DI, no modular nodes/agents, and no separation of concerns. As the project grows to include embeddings, retrieval, streaming, and a frontend, the flat structure will become unmainable. Phase 1 establishes the package layout, configuration, and DI container that all later phases (2–7) will build on.
- **Expected outcome:** A `backend/` package with `omnibrain/` sub‑package containing `config.py`, `telemetry.py`, `errors.py`, `schemas.py`, `api/` (routes, middleware), `agents/nodes/`, `agents/services.py` with `build_graph(services)`, and a thin `backend/main.py` that creates the FastAPI app via `create_app()`. All existing behavioral contracts are preserved; no functional changes.

---

## Scope

### Included functionality

- **Package layout:** `backend/omnibrain/` with `config.py`, `telemetry.py`, `errors.py`, `schemas.py`, `api/` (routes, middleware, app factory), `agents/`, `data/`.
- **Configuration (`config.py`):** Pydantic‑settings `Settings` class with fail‑fast validation of required keys (`GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`). Tunable limits with safe defaults (`rate_limit_per_minute`, `request_timeout_seconds`, `question_max_length`, `sql_timeout_ms`, `allowed_origins`). Startup validates all required env keys and lists any missing.
- **Telemetry (`telemetry.py`)** — request ID generation, structured audit logging (one JSON line per request, excluding raw question text, PII, secrets), Langfuse init (optional, disabled if LANFUSE_* keys absent).
- **Error types (`errors.py`)** — `ApiError` with `code`, `message`, `status_code`, `retry_after`; global exception handlers (`ApiError`, `RequestValidationError`, `Exception`) that return typed envelopes `{code, message, request_id}` with no traceback/secret leakage.
- **Schemas (`schemas.py`)** — `QuestionRequest` (non‑empty string, max length), `AnswerResponse` (`answer`, `route`, `sql_query?`, `image_used?`, `source_pages?`, `error_code?`).
- **DI container / services (`agents/services.py`)** — `Services` holding optional/injected dependencies (Qdrant client, embedding model, LLM client, stock repository). `build_graph(services) -> Graph` that compiles a LangGraph/FastAPI‑compatible graph from injected services. The graph is pure given the same `Services`; no hidden global state.
- **Agent nodes moved into `omnibrain/agents/nodes/`** — guardrail, supervisor, search, sql, vision, grade, rewrite. Each node accepts `(state, services)` and returns a plain‑dict state update. No node imports from `main.py` or creates its own clients; everything comes through `services`.
- **Temporary compatibility shim** — `backend/main.py` still supports the old `/ask` contract (imports `agent_graph.app` as a fallback) so the transition is transparent. The shim is removed in Phase 2.
- **Ruff / mypy clean** — no lint or type errors on the new package; `graph compiles` without errors.
- **Fake‑service tests pass** — unit tests can substitute fake Qdrant/LLM clients via the `Services` container.

### Excluded functionality

- User accounts / authentication / per‑user persistence (non‑goal, per `mainplan.md`).
- Moving `qdrant_store.py`/`agent_graph.py` into the new `omnibrain/` layout (Phase 1 only establishes the layout; the actual module moves happen in Phase 2).
- Retrieval‑based vision page selection (hard‑coded bundled pages remain until Phase 2/3).
- `/v1` API routes (Phase 4).
- Replacing Streamlit with Next.js (Phase 5).
- CI enforcement (Phase 6).

### Constraints

- Python 3.12 FastAPI on Vercel Functions; slim runtime, no `torch`/`sentence-transformers` (per `mainplan.md`).
- Free‑tier only; no paid services.
- Safety checks must be cheap (<50 ms added latency for guardrail/rate‑limit checks).
- Must not break the existing `/health`, `/ask`, `/ask/stream` contracts during Phase 1; old `/ask` must continue to work identically.
- No new database tables; `stock_data.db` is read‑only and bundled.
- All secrets from environment variables; `.env` never committed.

---

## User Stories

| US-1 | As a developer, I want a clean `backend/` package layout so that the codebase is modular and easier to navigate. |
|------|------------------------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | `backend/` directory exists with `omnibrain/` sub‑package; `backend/main.py` imports and calls `create_app()`; ruff and mypy pass with no errors on the new code. |

| US-2 | As a developer, I want configuration centralized in `config.py` with fail‑fast startup validation so the app cannot silently run half‑configured. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | `config.py` raises a clear `RuntimeError` naming every missing required key at import; `backend/main.py` calls `load_settings()` at startup; `.env.example` exists with placeholders only. |

| US-3 | As a developer, I want a DI container (`Services`) so that agent nodes receive their dependencies rather than creating them globally. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | `agents/services.py` defines `Services` with typed fields (qdrant, llm, embeddings, stock_repo); `build_graph(services)` returns a graph that uses `services.*` instead of module‑level clients; a test can pass fake services and the graph still compiles. |

| US-4 | As a developer, I want agent nodes modularized under `omnibrain/agents/nodes/` so each node is self‑contained and testable in isolation. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | Nodes `guardrail`, `supervisor`, `search`, `sql`, `vision`, `grade`, `rewrite` exist under `omnibrain/agents/nodes/;` each accepts `(state, services)` and returns a dict; no node imports from `main.py`. |

| US-5 | As a user, I want the API behavior to be unchanged so my existing integrations continue to work without modification. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | `POST /ask` returns the same `AnswerResponse` shape; `POST /ask/stream` delivers the same SSE events in the same order; `GET /health` returns `{"status":"ok"};` all three routes produce identical outputs for the same inputs as before the refactor. |

---

## Functional Requirements

| FR-1 | **Package layout**<br>`backend/` directory exists with `omnibrain/` sub‑package containing `__init__.py`, `config.py`, `telemetry.py`, `errors.py`, `schemas.py`, `api/`, `agents/`, `data/`.<br>`backend/main.py` creates the app via `create_app()`. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Test** | `ls backend/omnibrain/` lists expected files; `import backend.main` succeeds; `create_app()` returns a FastAPI instance. |

| FR-2 | **Fail‑fast config**<br>`config.py` `load_settings()` validates required env keys (`GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`) and raises a clear error naming all missing keys before serving traffic. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Test** | Unset `QDRANT_API_KEY` → `ImportError`/`RuntimeError` naming it; all keys set → import succeeds. |

| FR-3 | **Error hygiene**<br>All global exception handlers return typed envelopes `{code, message, request_id}`; no traceback, raw SQL exception, or env secret in any response body. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Test** | Forced exceptions in each handler produce the typed envelope; response bodies scanned for disallowed fields. |

| FR-4 | **Schemas**<br>`QuestionRequest.question` validated non‑empty and ≤ cap; `AnswerResponse` carries only the defined fields. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Test** | Empty `question` → 422; oversized → 422; valid question → proceeds with correct response shape. |

| FR-5 | **DI container**<br>`Services` holds injected dependencies; `build_graph(services)` compiles a graph that uses `services.*` instead of module‑level clients. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Test** | `build_graph(fake_services)` compiles without error; `build_graph()` with no args raises a clear error listing what’s missing. |

| FR-6 | **Node modularity**<br>Each agent node under `omnibrain/agents/nodes/` accepts `(state, services)` and returns a plain‑dict state update. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Test** | Each node can be imported and called with a minimal state dict + services; no import of `main.py` or creation of global clients inside nodes. |

| FR-7 | **Compatibility shim**<br>`backend/main.py` provides a temporary shim so the old `/ask` contract continues to work identically during the transition. |
|------|----------------------------------------------------------------------------------------------------------------------------------|
| **Test** | `POST /ask` with the old payload format returns the same response; the shim imports and delegates to the new graph internals. |

---

## Non-Functional Requirements

| Category | Requirement |
|----------|-------------|
| **Performance** | Package import and `create_app()` add < 100 ms latency at startup. Guardrail + rate‑limit + validation add < 50 ms per request (same as Phase 0). |
| **Security** | No secrets in source code; `.env` gitignored; `.env.example` placeholders only; typed error envelopes prevent leakage; CORS restricted via `ALLOWED_ORIGINS`. |
| **Reliability** | Fail‑fast config prevents half‑configured startup; DI container makes dependencies explicit; graph compilation failure is a hard startup error, not a silent misbehavior. |
| **Maintainability** | Safety logic lives in dedicated modules under `omnibrain/` (`config.py`, `telemetry.py`, `errors.py`, `schemas.py`, `api/`, `agents/nodes/`); prompts and limits configurable via env; easy to add nodes by extending `Services` and adding a node file. |
| **Accessibility** | N/A for this phase (backend safety only; frontend accessibility is Phase 5). |

---

## User Flow

```text
1. Uvicorn/Vercel loads backend/main.py → create_app() → load_settings() (fail‑fast if keys missing)
2. FastAPI app built with middleware (CORS, rate limit), exception handlers, routes.
3. Request comes in → enforce_safety assigns request_id, checks rate limit.
4. Question validated via Pydantic schemas.
5. Graph invoked via build_graph(services) → nodes receive (state, services) via DI.
6. Graph result returned as AnswerResponse / SSE stream.
7. One structured audit log line emitted (no PII, no secrets).
8. Any unhandled error → typed INTERNAL envelope (no traceback/secret in body).
```

---

## UI/UX Requirements

N/A for this phase (backend skeleton and DI; frontend integration is Phase 4–5). The API contracts (`AnswerResponse` shape, SSE event types, error codes) must remain stable so the UI can render them safely.

---

## Backend Requirements

### Package Structure

```
backend/
├─ main.py                   # thin: creates app via create_app()
├─ pyproject.toml            # minimal deps, ruff/mypo, entry point
├─ requirements.txt          # runtime‑only, pinned
├─ Dockerfile
├─ vercel.json
├─ .vercelignore
└─ omnibrain/
   ├─ __init__.py
   ├─ config.py             # pydantic-settings, fail-fast validation
   ├─ telemetry.py          # request IDs, audit logging, Langfuse init
   ├─ errors.py             # ApiError, typed envelopes, global handlers
   ├─ schemas.py             # QuestionRequest, AnswerResponse
   ├─ api/
   │  ├─ __init__.py
   │  ├─ app.py             # create_app() factory
   │  ├─ middleware.py      # rate limit, request ID injection
   │  ├─ routes/
   │  │  ├─ __init__.py
   │  │  ├─ health.py       # GET /health
   │  │  ├─ ask.py          # POST /ask (compatibility shim + new graph)
   │  │  └─ meta.py         # GET /v1/meta (Phase 4, shim only)
   ├─ agents/
   │  ├─ __init__.py
   │  ├─ state.py            # shared state dict type/protocol
   │  ├─ services.py         # Services container + build_graph(services)
   │  ├─ prompts.py          # shared prompt strings
   │  └─ nodes/
   │     ├─ __init__.py
   │     ├─ guardrail.py
   │     ├─ supervisor.py
   │     ├─ search.py
   │     ├─ sql.py
   │     ├─ vision.py
   │     ├─ grade.py
   │     └─ rewrite.py
   └─ data/
      └─ stock_repository.py  # CSV → in‑memory SQLite, read‑only
```

### Routes (compatibility shim preserves old `/ask`)

- `GET /health` — liveness, unchanged.
- `POST /ask` — accepts `{"question": "string"}`, returns `AnswerResponse`. Shim imports old `agent_graph.app` logic temporarily; once Phase 2 completes, the shim is removed and the new graph‑based handler takes over.
- `POST /ask/stream` — SSE stream, unchanged event format.

### API Contract (preserved from existing)

| Method | Endpoint | Purpose | Auth |
|---|---|---|---|
| GET | `/health` | Liveness | None |
| POST | `/ask` | Synchronous answer | None |
| POST | `/ask/stream` | SSE stream | None |

**POST `/ask` request:** `{"question": "string"}` — non‑empty, ≤ cap.

**POST `/ask` success 200:** `{answer, route, sql_query?, image_used?, source_pages?}`.

**Errors:** 422 `{code:"VALIDATION_ERROR", detail}` · 429 `{code:"RATE_LIMITED", retry_after}` · 5xx `{code, message, request_id}`.

**Typed error envelope:**
```json
{
  "code": "VALIDATION_ERROR | RATE_LIMITED | UPSTREAM_QUOTA | TIMEOUT | SQL_REJECTED | INTERNAL",
  "message": "user-safe message",
  "request_id": "string",
  "retry_after": 0
}
```

SSE `error` frame mirrors `{"type":"error","code":...,"message":...,"request_id":...,"retry_after":...}`.

---

## Database Requirements

- **No new tables.** `stock_data.db` reused, read‑only.
- **No migrations.** The file is bundled and immutable at runtime.
- **Access layer enforced:** read‑only mode + `query_only` + SELECT-only validator + authorizer + timeout (all in Phase 0/1 code; Phase 1 only reorganizes the access layer into `omnibrain/data/stock_repository.py`).

---

## API Contract

See the "Backend Requirements > Routes" section above. The existing `/health`, `/ask`, `/ask/stream` contracts are preserved exactly. No new endpoints are added in Phase 1.

---

## Edge Cases

| Scenario | Expected Behavior |
|---|---|
| Missing `GOOGLE_API_KEY` at startup | `RuntimeError` naming the key; app does not start. |
| Missing `QDRANT_URL` or `QDRANT_API_KEY` at startup | `RuntimeError` naming the key; app does not start. |
| Graph compilation fails (missing service) | Startup error listing what services are required; no partial start. |
| Node raises unexpected exception | Global `Exception` handler → typed `INTERNAL` envelope, `request_id` included; traceback to log only. |
| Rate limit exceeded | 429 + `Retry-After` + `X-RateLimit-*` headers. |
| Question empty or oversized | 422 `VALIDATION_ERROR`. |
| Origin not in `ALLOWED_ORIGINS` | No CORS allow header; browser blocks. |
| `build_graph()` called without required services | Clear error naming which services are missing. |
| Fake services passed to `build_graph()` | Graph compiles and runs with fake dependencies (unit‑test friendly). |

---

## Security Considerations

| Risk | Mitigation |
|---|---|
| **Arbitrary SQL execution** | Read‑only connection + `query_only` + SELECT-only validator + authorizer + timeout (defense in depth; carried forward from Phase 0). |
| **Error/stack‑trace leakage** | Typed envelope; generic `message`; traceback to log only; remove any `sql_node` `Error: {e}` leak. |
| **Secret exposure** | `.env` gitignored; `.env.example` placeholders; no secrets in responses/logs/OpenAPI; config raises if keys missing. |
| **Abuse / DoS** | Rate limiting + request timeout + input cap (carried forward from Phase 0). |
| **Cross-origin abuse** | CORS allowlist from `ALLOWED_ORIGINS`; no `*` in production. |
| **DI container misconfiguration** | Fail‑fast startup validates required keys; `Services` makes dependencies explicit; no implicit global state. |
| **Graph compilation failure** | Hard startup error; no silent degradation. |

---

## Testing Requirements

### Unit tests

- Config: fail‑fast on missing keys; defaults applied correctly.
- Error handlers: each code shape; no leaked fields.
- Schemas: empty and oversized `question` rejected.
- DI container: `build_graph(fake_services)` compiles; `build_graph()` missing services raises.
- Each node: importable; accepts `(state, services)`; returns dict; no `main.py` import.

### Integration tests

- Full `/ask` lifecycle per route (search/sql/vision/refuse) with real (or fake) services.
- 500 path: forced node exception → typed `INTERNAL`, no traceback in body.
- Config fail‑fast on missing keys.
- Rate‑limit across sequential requests.

### API tests

- `GET /health` → 200 with `{"status":"ok"}`.
- `POST /ask` valid → 200 with expected keys.
- Invalid/oversized → 422 `VALIDATION_ERROR`.
- Over limit → 429 + `Retry-After`.
- Disallowed origin → no CORS header.
- `/ask/stream` → SSE stream with stage/token/complete events.

### Edge‑case tests

- `stock_data.db` checksum identical before/after a destructive‑SQL request (read‑only guard).
- `SELECT ...; DROP ...` rejected end‑to‑end.
- Log scan: no secret, no raw question.
- SSE `error` frame carries no internals.
- Node with fake services produces deterministic output.

### Test configuration

- Use `pytest` + `httpx`/`TestClient`.
- Inject fake Qdrant/LLM services via `Services` container (no live calls, per `mainplan.md` risk "LLM non‑determinism breaks tests").
- Assert structure/routing, not exact prose.
- Run ruff and mypy as CI steps; require zero errors on the `backend/` package.

---

## Implementation Plan

### Phase 1.1 — Package skeleton and config (2–3 h)

- [ ] Create `backend/` directory with `pyproject.toml`, `requirements.txt`, `Dockerfile`, `vercel.json`, `.vercelignore`.
- [ ] Create `backend/omnibrain/` with `__init__.py`, `config.py` (pydantic‑settings, fail‑fast), `telemetry.py` (request IDs, audit logging, Langfuse init), `errors.py` (ApiError, global handlers), `schemas.py` (QuestionRequest, AnswerResponse).
- [ ] Create `backend/omnibrain/api/` with `__init__.py`, `app.py` (create_app() factory), `middleware.py` (rate limit, request ID), `routes/health.py`, `routes/ask.py` (compatibility shim), `routes/meta.py`.
- [ ] Create `backend/omnibrain/agents/` with `__init__.py`, `state.py`, `services.py` (Services container, build_graph), `prompts.py`.
- [ ] Create `backend/omnibrain/agents/nodes/` with `__init__.py`, guardrail.py, supervisor.py, search.py, sql.py, vision.py, grade.py, rewrite.py.
- [ ] Verify `import backend.main` succeeds; ruff clean; mypy clean.
- **Verify:** `create_app()` returns FastAPI instance; missing required key → clear error.

### Phase 1.2 — DI container and graph (2–3 h)

- [ ] Implement `Services` in `agents/services.py` with typed fields (qdrant, llm, embeddings, stock_repo).
- [ ] Implement `build_graph(services)` that compiles a LangGraph from injected services.
- [ ] Move node logic into `omnibrain/agents/nodes/` so each node accepts `(state, services)`.
- [ ] Update `routes/ask.py` to use the new graph via `build_graph(services)`.
- [ ] Verify the graph compiles and produces identical outputs to the old `agent_graph.app` for a set of test questions.
- **Verify:** `build_graph(fake_services)` compiles; graph output matches old behavior for test questions.

### Phase 1.3 — Compatibility shim and tests (2–3 h)

- [ ] Ensure `POST /ask` with the old contract returns the same `AnswerResponse` shape.
- [ ] Ensure `POST /ask/stream` delivers the same SSE events in the same order.
- [ ] Ensure `GET /health` returns `{"status":"ok"}`.
- [ ] Write unit/integration tests for the new package structure.
- [ ] Run the existing pytest suite; verify no regressions to the four existing routes.
- **Verify:** all three routes produce identical outputs for the same inputs as before; `pytest` green.

### Phase 1.4 — Baseline verification and cleanup (1 h)

- [ ] Confirm `uvicorn backend.main:api --reload` + `streamlit run chat_ui.py` still work locally.
- [ ] Verify git diff shows only the new package skeleton; no behavioral changes.
- [ ] Update `.gitignore` if needed (ensure `.env`, `.streamlit/` are gitignored).
- **Verify:** local dev server starts; all four routes (search/sql/vision/refuse) still work.

---

## Acceptance Criteria

- [ ] `backend/` package exists with `omnibrain/` sub‑package containing `config.py`, `telemetry.py`, `errors.py`, `schemas.py`, `api/`, `agents/`, `data/`.
- [ ] `backend/main.py` is thin and calls `create_app()`; ruff/mypo clean on new code.
- [ ] `config.py` raises a clear `RuntimeError` naming every missing required key at import; `.env.example` exists with placeholders only; `.env`, `.streamlit/` gitignored.
- [ ] `errors.py` defines `ApiError`; global handlers return typed envelopes `{code, message, request_id}` with no leakage.
- [ ] `schemas.py` defines `QuestionRequest` (validated) and `AnswerResponse` (limited fields).
- [ ] `agents/services.py` defines `Services` container; `build_graph(services)` compiles a graph from injected services.
- [ ] Nodes under `omnibrain/agents/nodes/` accept `(state, services)` and return dict; no node imports from `main.py`.
- [ ] `POST /ask` returns the same `AnswerResponse` shape; `POST /ask/stream` delivers same SSE events; `GET /health` returns `{"status":"ok"}` — all identical to pre‑refactor behavior.
- [ ] `build_graph(fake_services)` compiles and runs; fake‑service tests pass.
- [ ] `pytest` suite green; no regressions to the current app.
- [ ] Local dev: `uvicorn backend.main:api --reload` works; `streamlit run chat_ui.py` works.

---

## Requirement vs. Suggestion

**Required (must implement this phase):** FR‑1 … FR‑7; package layout; fail‑fast config; error hygiene; schemas; DI container; node modularity; compatibility shim; ruff/mypo clean; existing route contracts preserved; pytest green.

**Suggested (defer to later phases):** moving `qdrant_store.py`/`agent_graph.py` into the `omnibrain/` package layout beyond the skeleton (Phase 2); retrieval‑based vision page selection (Phase 2/3); `/v1` API + OpenAPI export (Phase 4); replacing Streamlit with Next.js (Phase 5); CI enforcement (Phase 6). This spec states Phase 1 requirements only; structural moves happen in later phases without weakening the guarantees above.

---

## Output

- **Specification file:** `C:\OmniBrain\.claude\specs\02-backend-skeleton-di-spec.md`
- **A short summary of the feature:** Backend skeleton, config, DI (behavior‑preserving) — Phase 1 of the production restructure plan. Establishes the `backend/` package, centralized config with fail‑fast validation, typed error envelopes, schemas, DI container (`Services` + `build_graph`), modular agent nodes, and a compatibility shim so all existing routes (`/health`, `/ask`, `/ask/stream`) continue to work identically.
- **The major requirements identified:** Package layout (FR‑1), fail‑fast config (FR‑2), error hygiene (FR‑3), schemas (FR‑4), DI container / build_graph (FR‑5), node modularity (FR‑6), compatibility shim (FR‑7).
- **The implementation phases:** Phase 1.1 — Package skeleton and config; Phase 1.2 — DI container and graph; Phase 1.3 — Compatibility shim and tests; Phase 1.4 — Baseline verification and cleanup.