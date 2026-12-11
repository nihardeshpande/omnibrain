# 01 Safety-baseline-spec

**Branch:** `restructure/production-v1` (per `mainplan.md` Phase 0)

**Phase:** 0 — Safety, baseline, spec

**Parent plan:** [`.claude/specs/mainplan.md`](./mainplan.md)

---
## Feature Overview

- **Feature number:** 01
- **Feature name:** Safety Baseline
- **Purpose:** Formalize and enforce the safety layer for OmniBrain — the agentic multi-modal RAG orchestrator over United Airlines SEC filings, stock data, and investor-presentation charts. Establish a defense-in-depth baseline (timely guardrails, read-only SQL, input caps, rate limiting, error/secret hygiene, restricted CORS, audit logging) that all later restructure phases (`mainplan.md` Phases 1–7) depend on.
- **Problem statement:** The current flat-script implementation (`agent_graph.py`, `main.py`, `qdrant_store.py`) has real, concrete safety gaps:
  1. `sql_node` (agent_graph.py:235–246) takes LLM-generated SQL and runs it directly on `stock_data.db` with `cursor.execute(sql_query)` — no SELECT-only restriction, no read-only connection, no timeout. A malformed or adversarial question could produce `DROP`/`DELETE`/`PRAGMA` or a runaway query.
  2. `sql_node`'s exception branch (agent_graph.py:245) returns `f"... Error: {e}"` straight into the user-visible `answer` — leaking internal error/DB detail.
  3. The FastAPI app (`main.py`) has no rate limiting, no request-size/`question`-length cap, no CORS policy, and no typed error contract.
  4. The topical guardrail is the only scope control and defaults to "proceed" if the routing value is unexpected (`guardrail_decision` defaults `in_scope` to `True`).
  5. `.env` holds live provider secrets; hygiene (gitignore, `.env.example`, no leaks in responses) is not yet enforced by a spec.
- **Expected outcome:** A written, testable safety contract that the restructure implements: a fail-safe guardrail, a read-only + SELECT-only + timeout-bounded SQL path, rate limiting and input caps, typed errors that never leak stack traces/secrets, restricted CORS, and append-only audit logging. No behavioral regressions to the four existing routes (search / sql / vision / refuse).

---
## Scope

### Included functionality

- **Fail-safe guardrail** — UAL-domain scope check that refuses on ambiguity/error (safe-by-default), replacing the current `in_scope` default of `True`.
- **SQL safety** — read-only connection, SELECT-only validator, SQLite authorizer, per-query timeout; `stock_data.db` treated as immutable.
- **Input validation & caps** — Pydantic-validated `question` with a max length; reject empty/oversized payloads before the graph runs.
- **Rate limiting** — per-IP request limits (`RATE_LIMIT_PER_MINUTE`, default 10), HTTP 429 with `Retry-After`.
- **Request timeout** — `REQUEST_TIMEOUT_SECONDS` (default 120) bounding the full graph invocation.
- **Error & secret hygiene** — typed error codes; no tracebacks, raw SQL exceptions, or env secrets in any HTTP response or SSE frame.
- **Output hygiene** — `AnswerResponse`/SSE carry only `answer`, `route`, `sql_query`, `image_used`, `source_pages`; no internal IDs or prompts.
- **CORS restriction** — allowlist via `ALLOWED_ORIGINS` (exact production origin + `localhost:3000`); no wildcard in production.
- **Audit logging** — one structured log line per request (request id, route, guardrail verdict, latency, error code) — no PII, no secrets.
- **Fail-fast configuration** — startup validation of required env keys (`GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`) with a clear error listing missing keys.

### Excluded functionality

- User accounts / authentication / per-user persistence (explicit non-goal in `mainplan.md`).
- Content moderation for general text; model-level jailbreak defenses.
- Encryption at rest/in transit (handled by hosting platform).
- Managed Postgres, paid hosting, external embedding APIs (`mainplan.md` non-goals).
- Real-time chart selection / dynamic vision (bundled pages only).
- Frontend UI work (that is Phase 5 in `mainplan.md`).

### Constraints

- Python 3.12 FastAPI on Vercel Functions; slim runtime, no `torch`/`sentence-transformers` (per `mainplan.md`).
- Free-tier only; no paid services.
- Safety checks must be cheap (<50 ms added latency for guardrail/rate-limit checks).
- Must not break the existing `/ask`, `/ask/stream`, `/health` contracts during Phase 0; `/v1` routes land in Phase 4.
- No new database tables; `stock_data.db` is read-only and bundled.
- All secrets from environment variables; `.env` never committed.

---
## User Stories

| US-1 | As the system owner, I want the agent to refuse anything outside United Airlines so it does not answer off-domain questions confidently. |
|------|----------------------------------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | Off-domain questions ("What is the capital of France?") route to `refuse` and return the standard refusal message; ambiguous/guardrail-failure questions also refuse. |

| US-2 | As the system owner, I want LLM-generated SQL to be unable to modify or damage the data store. |
|------|------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | Non-SELECT statements (`DROP`/`DELETE`/`UPDATE`/`INSERT`/`PRAGMA`/`ATTACH`) are rejected before execution; the connection is read-only; a query exceeding the timeout is interrupted; `stock_data.db` is byte-identical after any single request. |

| US-3 | As the system owner, I want the API to resist abuse and never leak internals. |
|------|---------------------------------------------------------------------------------|
| **Acceptance criteria** | Requests beyond the rate limit get 429 + `Retry-After`; oversized `question` gets 422; any internal failure returns a typed error `{code, message, request_id}` with no traceback, raw exception, SQL text, or env secret. |

| US-4 | As the system owner, I want every request auditable without exposing private data. |
|------|-------------------------------------------------------------------------------------|
| **Acceptance criteria** | Each request emits one structured log entry (request_id, route, guardrail verdict, latency_ms, error_code) with no PII or secrets. |

| US-5 | As the system owner, I want the app to fail loudly on misconfiguration rather than silently misbehave. |
|------|------------------------------------------------------------------------------------------------------|
| **Acceptance criteria** | Starting without required env keys raises a clear startup error naming every missing key; no partial "production-like" startup. |

---
## Functional Requirements

| FR-1 | **Fail-safe guardrail**<br>`guardrail_node` must classify the question as in-scope only when it is genuinely about United Airlines as a topic; on LLM error, empty output, or unrecognized verdict, it must return `in_scope = False`. `guardrail_decision` must default to `refuse` (never `True`). |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | In-scope set → `in_scope=True`; out-of-scope set → `in_scope=False`; simulated LLM exception → `in_scope=False`; unknown verdict string → `in_scope=False`. |

| FR-2 | **Read-only SQLite connection**<br>The SQL path must open `stock_data.db` in read-only mode (e.g. `file:...?mode=ro` URI or `PRAGMA query_only=ON`) so writes are impossible even if validation is bypassed. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | `PRAGMA query_only` returns 1; any write attempt raises an SQLite error; the DB file checksum is unchanged after a request. |

| FR-3 | **SELECT-only validation**<br>Before execution the generated SQL must be validated to be a single `SELECT` (or `WITH ... SELECT`) statement with no stacked statements (no `;` separating multiple commands) and no forbidden keywords (`ATTACH`, `DETACH`, `PRAGMA`, `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `CREATE`, `REPLACE`, `VACUUM`). |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | Valid SELECTs execute; `DELETE FROM stock_prices`, `DROP TABLE stock_prices`, `SELECT 1; DROP TABLE stock_prices`, and `PRAGMA ...` are all rejected with a typed error and do not execute. |

| FR-4 | **SQL timeouts**<br>SQL execution must be bounded by a progress-handler timeout (e.g. `sqlite3.Connection.set_progress_handler`) so a pathological query cannot hang the request. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | A forced long-running/recursive query is interrupted at the configured limit and returns a typed error. |

| FR-5 | **Input caps and validation**<br>`QuestionRequest.question` must be a non-empty string with a maximum length (e.g. 2000 chars), validated via Pydantic; payloads exceeding the cap return 422. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | Empty `question` → 422; `question` over the cap → 422; normal question → proceeds. |

| FR-6 | **Rate limiting**<br>API endpoints must enforce a per-IP limit configurable via `RATE_LIMIT_PER_MINUTE` (default 10); exceeded requests return 429 with `Retry-After` and `X-RateLimit-*` headers. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | N requests under the limit succeed; the (N+1)th returns 429 + `Retry-After`; headers present. |

| FR-7 | **Request timeout**<br>The full graph invocation must be bounded by `REQUEST_TIMEOUT_SECONDS` (default 120); on timeout, return a typed `TIMEOUT` error. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | A simulated slow node causes a `TIMEOUT` error at the configured bound, not an indefinite hang. |

| FR-8 | **Typed errors, no leakage**<br>All failures return a typed error envelope `{code, message, request_id}` (codes: `VALIDATION_ERROR`, `RATE_LIMITED`, `UPSTREAM_QUOTA`, `TIMEOUT`, `SQL_REJECTED`, `INTERNAL`). The `message` is user-safe; no traceback, raw SQL exception text, SQL query, or env secret appears. The current `sql_node` leak (`f"... Error: {e}"`) must be removed. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | Forced exceptions in each node produce a typed envelope; response bodies and SSE `error` frames contain none of `traceback`, `Traceback`, `stock_data.db`, SQL exception text, or env values. |

| FR-9 | **CORS allowlist**<br>CORS must be configured from `ALLOWED_ORIGINS` (comma-separated exact origins). In production, no `*`. `localhost:3000` allowed only in non-production. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | A request from an allowed origin gets the `Access-Control-Allow-Origin` header; a disallowed origin does not; production config rejects `*`. |

| FR-10 | **Structured audit logging**<br>Each request logs one structured entry: `request_id`, `route`, `guardrail_verdict`, `latency_ms`, `error_code` (nullable), `status`. No PII, no secrets, no raw question text by default. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | A completed request emits one parseable log line with the required fields; no secret or raw question appears. |

| FR-11 | **Fail-fast config**<br>Startup must validate required env keys (`GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`) and raise a clear error naming all missing keys before serving traffic. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | Unset `QDRANT_API_KEY` → startup error naming it; all keys set → startup succeeds. |

| FR-12 | **Secret hygiene**<br>`.env` and `.streamlit` secrets must be gitignored; `.env.example` must exist with placeholders only; no secret present in source, responses, logs, or OpenAPI. |
|------|--------------------------------------------------------------------------------------------------------------------------|
| **Test** | `git ls-files` shows no `.env`; `.env.example` has only placeholders; a response/log scan finds no live key values. |

---
## Non-Functional Requirements

| Category | Requirement |
|----------|-------------|
| **Performance** | Guardrail + rate-limit + validation add < 50 ms per request; read-only SQL open adds < 10 ms; audit logging is non-blocking. |
| **Security** | SQL cannot mutate state (read-only + SELECT-only + authorizer + timeout, defense in depth); no secret/stack-trace leakage; rate limiting blunts abuse; CORS restricted; `.env` not committed. |
| **Reliability** | Safety failures degrade safely (guardrail error → refuse; SQL rejection → typed error with honest message, never a hallucinated table); a safe-check failure must not crash the whole app. |
| **Maintainability** | Safety logic lives in dedicated modules under `omnibrain/` (`agents/nodes/guardrail.py`, `data/stock_repository.py`, `api/middleware.py`, `api/errors.py`, `api/schemas.py`) per `mainplan.md`; prompt and limits configurable; easy to add rules. |
| **Accessibility** | N/A for this phase (backend safety only; frontend accessibility is Phase 5). |

---
## User Flow

```text
1. Client sends POST /ask (or /ask/stream) with {"question": "..."}
2. Middleware: assign request_id; check rate limit; enforce request timeout
   - over limit  -> 429 {code: RATE_LIMITED, retry_after}
   - timeout     -> TIMEOUT envelope
3. Schema validation: question non-empty and <= cap
   - invalid     -> 422 {code: VALIDATION_ERROR, detail}
4. Guardrail node: in scope?
   - off-domain / ambiguous / LLM error -> refuse (safe-by-default) -> END
   - in scope -> continue
5. Supervisor routes to search | sql | vision (unknown -> search)
6. Specialist:
   - search: Qdrant top-k -> answer + source_pages
   - sql: generate SQL -> VALIDATE (SELECT-only) -> execute on READ-ONLY db with timeout
            - rejected/invalid -> typed SQL_REJECTED, honest answer (no hallucination)
            - ok -> plain-English answer
   - vision: bundled chart page + multi-modal call -> answer
7. Grading/rewrite loop (search only), bounded by MAX_RETRIES=2
8. Emit answer + route + citations; one structured audit log line
9. Any unhandled error -> typed INTERNAL envelope (no traceback/secret); full detail to log only
```

---
## UI/UX Requirements

N/A for this phase (backend safety only). The Streamlit UI (`chat_ui.py`) is later replaced by the Next.js frontend (`mainplan.md` Phase 5); this spec only requires that the API contracts (`answer`, `route`, `sql_query`, `image_used`, `source_pages`, typed errors) remain stable and leak-free so the UI can render them safely.

---
## Backend Requirements

### Guardrail

- **Location (current → target):** `agent_graph.py:51–92` → `omnibrain/agents/nodes/guardrail.py` (per `mainplan.md` structure).
- **Contract:** `guardrail_node(state) -> {"in_scope": bool}`; `guardrail_decision(state) -> "proceed" | "refuse"`.
- **Rule:** in-scope only if genuinely about UAL as a topic; on exception/empty/unrecognized verdict → `in_scope=False`; `guardrail_decision` defaults to `refuse`.
- **Prompt:** keep the existing separation — "is this about UAL at all" vs "can I answer it" (see `agent_graph.py:54–72`); out-of-domain refusals use the standard message (`refuse_node`, agent_graph.py:86–92).

### SQL safety

- **Location (current → target):** `agent_graph.py:204–257` → `omnibrain/data/stock_repository.py` + `omnibrain/agents/nodes/sql.py`.
- **Read-only:** open with `sqlite3.connect("file:stock_data.db?mode=ro", uri=True)` and set `PRAGMA query_only=ON`.
- **Validator:** reject anything other than a single `SELECT`/`WITH...SELECT`; reject stacked statements and forbidden keywords (FR-3).
- **Authorizer:** install `set_authorizer` permitting only read ops for safety-in-depth.
- **Timeout:** `set_progress_handler(callback, N)` raising on exceed.
- **Error branch:** never embed the raw exception in `answer` (remove agent_graph.py:245 leak) — return a typed `SQL_REJECTED` error and an honest "couldn't answer from the stock database" message.
- **Data immutability:** `stock_data.db` bundled, read-only, byte-identical after requests.

### Rate limiting & timeouts

- **Location:** `omnibrain/api/middleware.py`.
- **Limits:** `RATE_LIMIT_PER_MINUTE` (default 10); `REQUEST_TIMEOUT_SECONDS` (default 120).
- **Responses:** 429 with `Retry-After`, `X-RateLimit-Limit/Remaining/Reset`; timeout → `TIMEOUT`.

### Validation & output filtering

- **Schemas:** `omnibrain/api/schemas.py` — `question` non-empty, max length (e.g. 2000).
- **Response models:** keep only `answer`, `route`, `sql_query`, `image_used`, `source_pages` (current `AnswerResponse`, main.py:18–23). No prompts, no internal IDs, no env.
- **Error bodies:** generic, user-safe messages only.

### Error boundaries

- **Location:** `omnibrain/api/errors.py`.
- **Behavior:** global exception handler → typed envelope `{code, message, request_id}`; full detail (traceback) written to logs only; SSE `error` frames follow the mainplan `error` event shape.

### CORS

- **Location:** `omnibrain/api/app.py`.
- **Config:** `ALLOWED_ORIGINS` (comma-separated exact origins); no `*` in production.

### Audit logging

- **Location:** `omnibrain/telemetry.py`.
- **Fields:** `request_id`, `route`, `guardrail_verdict`, `latency_ms`, `error_code`, `status`; no PII, no secrets, no raw question by default.
- **Non-blocking:** logging failure must not fail the request.

### Configuration

- **Location:** `omnibrain/config.py` (pydantic-settings, fail-fast).
- **Required:** `GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`; optional with defaults: `QDRANT_DOCS_COLLECTION`, `QDRANT_CHARTS_COLLECTION`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `LLM_MODEL`, `VISION_MODEL`, `LANGFUSE_*` (optional), `ALLOWED_ORIGINS`, `APP_ENV`, `LOG_LEVEL`, `RATE_LIMIT_PER_MINUTE` (10), `REQUEST_TIMEOUT_SECONDS` (120).
- **`.env.example`** with placeholders only; `.env`, `.streamlit/secrets.toml` gitignored.

---
## Database Requirements

- **No new tables.** `stock_data.db` (`stock_prices`: `date TEXT`, `ticker TEXT`, `close_price REAL`, `volume INTEGER`) is reused, read-only.
- **No migrations.** The file is bundled and immutable at runtime (per `mainplan.md` — in-memory SQLite from CSV in later phases; Phase 0 keeps the file read-only).
- **Constraints enforced at access layer:** read-only mode + `query_only` + SELECT-only validator + authorizer (no DB-level schema change needed).
- **Suggestion (not required):** add a read-only DB user/role only if/when the store moves to a hosted engine; out of scope for Phase 0.

---
## API Contract

### Existing contracts preserved in Phase 0

| Method | Endpoint | Purpose | Auth |
|--------|----------|---------|------|
| GET | `/health` | Liveness | None |
| POST | `/ask` | Synchronous answer | None |
| POST | `/ask/stream` | SSE stream | None |

(`/healthz`, `/readyz`, `/v1/meta`, `/v1/ask`, `/v1/ask/stream` land in Phase 4 per `mainplan.md`.)

### POST `/ask` (and `/ask/stream`)

| Field | Description |
|-------|-------------|
| **Request** | `{"question": "string"}` — non-empty, ≤ cap |
| **Success 200** | `{answer, route, sql_query?, image_used?, source_pages?}` |
| **Errors** | 422 `{code:"VALIDATION_ERROR", detail}` · 429 `{code:"RATE_LIMITED", retry_after}` · 5xx `{code, message, request_id}` |

### Typed error envelope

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
## Edge Cases

| Scenario | Expected Behavior |
|----------|-------------------|
| Off-domain question ("What's the capital of France?") | Guardrail → `refuse`; standard refusal message; audited `guardrail_verdict=out`. |
| UAL question with no data ("UAL pension liability 2015") | In scope; search self-RAG finds nothing and says so honestly (no hallucination). |
| LLM-generated SQL is `DELETE FROM stock_prices` | Validator rejects; `SQL_REJECTED`; file unchanged. |
| SQL `SELECT 1; DROP TABLE stock_prices` (stacked) | Rejected; nothing executes. |
| SQL is valid but very slow | Progress-handler interrupts at timeout; typed error. |
| Guardrail LLM call throws | `in_scope=False` → refuse (safe-by-default). |
| Empty or oversized `question` | 422 `VALIDATION_ERROR`. |
| Client floods `/ask` | 429 + `Retry-After`; subsequent requests pause. |
| Node raises unexpected exception | `INTERNAL` envelope, `request_id` included; traceback in log only. |
| Request exceeds `REQUEST_TIMEOUT_SECONDS` | `TIMEOUT` envelope. |
| Origin not in `ALLOWED_ORIGINS` | No CORS allow header; browser blocks. |
| Missing `QDRANT_API_KEY` at startup | App fails to start, naming the key. |
| Log sink fails | Request still completes; failure reported to stderr only. |

---
## Security Considerations

| Risk | Mitigation |
|------|------------|
| **Arbitrary/destructive SQL** | Read-only connection + `PRAGMA query_only` + SELECT-only validator + authorizer + timeout (defense in depth). |
| **Prompt injection via question** | Input length cap; guardrail; grounded prompts; no tool expansion beyond search/SQL/vision; SQL still validated regardless of prompt (per `mainplan.md` risk row). |
| **Error/stack-trace leakage** | Typed envelope; generic `message`; traceback to log only; remove `sql_node` `Error: {e}` leak. |
| **Secret exposure** | `.env`/`.streamlit` gitignored; `.env.example` placeholders; no secrets in responses/logs/OpenAPI. |
| **Abuse / DoS** | Rate limiting + request timeout + input cap. |
| **Cross-origin abuse** | CORS allowlist (no `*` in prod). |
| **Data exfiltration via SQL** | Only `stock_prices` reachable; read-only; validator blocks side-channel statements. |
| **No authentication** | Acceptable for portfolio deployment (documented Hobby non-commercial); write/secret exposure minimized because endpoints are read-only over public data. |
| **Vision hardcoded page** | Note as a *safety-adjacent* concern: `vision_node` hardcodes `page_8.png` (agent_graph.py:265); retrieval-based selection is Phase 2/3 per mainplan — not a Phase 0 requirement. |

---
## Testing Requirements

### Unit tests

- Guardrail: in-scope, out-of-scope, LLM-exception → refuse, unknown verdict → refuse.
- SQL validator: accept valid SELECTs; reject DML/DDL/PRAGMA/stacked/forbidden keywords.
- SQL read-only: write attempt raises; `query_only` is on.
- SQL timeout: slow query interrupted.
- Schema: empty and oversized `question` rejected.
- Rate limiter: boundary behavior at N, N+1.
- Error envelope: each code shape; no leaked fields.

### Integration tests

- Full `/ask` lifecycle per route (search/sql/vision/refuse).
- 500 path: forced node exception → typed `INTERNAL`, no traceback in body.
- Rate-limit across sequential requests.
- Config fail-fast on missing keys.

### API tests

- `POST /ask` valid → 200 with expected keys.
- Invalid/oversized → 422 `VALIDATION_ERROR`.
- Over limit → 429 + `Retry-After`.
- Disallowed origin → no CORS header.
- `/health` → 200.

### Edge-case tests

- `stock_data.db` checksum identical before/after a destructive-SQL request.
- `SELECT ...; DROP ...` rejected end-to-end.
- Log scan: no secret, no raw question.
- SSE `error` frame carries no internals.

### Test configuration

- Use `tmp_path` copy of `stock_data.db` for tests; never mutate the bundled file.
- `pytest` + `httpx`/`TestClient`; inject fake LLM/Qdrant services (no live calls, per `mainplan.md` risk "LLM non-determinism breaks tests").
- Assert structure/routing, not exact prose.

---
## Implementation Plan

### Phase 0.1 — Config & secrets hygiene (1–2 h)
- [ ] `omnibrain/config.py` pydantic-settings with fail-fast required keys.
- [ ] `.env.example` with placeholders; ensure `.env`, `.streamlit/` gitignored.
- **Verify:** missing key → clear startup error naming it; `git ls-files` has no `.env`.

### Phase 0.2 — Fail-safe guardrail (2–3 h)
- [ ] Harden `guardrail_node`/`guardrail_decision` to refuse on ambiguity/error.
- [ ] Unit tests for in/out/exception/unknown-verdict.
- **Verify:** exception path yields `in_scope=False`; off-domain set refuses.

### Phase 0.3 — SQL safety (3–4 h)
- [ ] Read-only connection (`mode=ro` + `PRAGMA query_only=ON`).
- [ ] SELECT-only validator + authorizer + progress-handler timeout.
- [ ] Replace raw-exception answer with typed `SQL_REJECTED` + honest message.
- **Verify:** destructive/stacked/PRAGMA rejected; DB checksum unchanged; slow query times out.

### Phase 0.4 — API hardening (3–4 h)
- [ ] `question` length cap + 422 validation.
- [ ] Rate-limit middleware (`RATE_LIMIT_PER_MINUTE`, 429 + headers).
- [ ] Request-timeout guard (`REQUEST_TIMEOUT_SECONDS`).
- [ ] Typed error handlers; remove leakage.
- **Verify:** 422/429/TIMEOUT shapes correct; no traceback in any body.

### Phase 0.5 — CORS, logging, observability (2–3 h)
- [ ] CORS allowlist from `ALLOWED_ORIGINS` (no `*` in prod).
- [ ] Structured audit log line per request (no PII/secrets).
- **Verify:** allowed/disallowed origin behavior; one parseable log line per request.

### Phase 0.6 — Tests & docs (2–3 h)
- [ ] Unit/integration/API/edge tests per Testing Requirements.
- [ ] Document safety contract in README/spec.
- **Verify:** `pytest` green; app still serves all four routes with no regressions.

### Phase 0.7 — Baseline verification (1 h)
- [ ] Current app imports and runs (baseline intact).
- [ ] All acceptance criteria checked.
- **Verify:** `uvicorn main:api --reload` + `streamlit run chat_ui.py` still work locally.

---
## Acceptance Criteria

- [ ] Guardrail refuses off-domain, ambiguous, and erroring classifications (safe-by-default); `guardrail_decision` never defaults to proceed.
- [ ] SQL path is read-only (`mode=ro` + `query_only=ON`); non-SELECT/stacked/forbidden statements rejected before execution.
- [ ] SQL execution is timeout-bounded; pathological queries interrupted.
- [ ] `stock_data.db` is byte-identical before/after any request (including destructive-SQL attempts).
- [ ] `question` is validated non-empty and length-capped; violations → 422.
- [ ] Rate limiting enforced (`RATE_LIMIT_PER_MINUTE`, default 10); 429 + `Retry-After` + `X-RateLimit-*` headers.
- [ ] Request timeout enforced (`REQUEST_TIMEOUT_SECONDS`, default 120); `TIMEOUT` envelope on exceed.
- [ ] All errors use the typed envelope `{code, message, request_id}`; no traceback, raw SQL exception, SQL text, or env secret in any response/SSE frame.
- [ ] The `sql_node` raw-exception leak (`f"... Error: {e}"`) is removed.
- [ ] CORS restricted to `ALLOWED_ORIGINS`; no `*` in production.
- [ ] One structured audit log line per request (request_id, route, guardrail verdict, latency, error_code, status); no PII/secrets.
- [ ] Startup fails fast with a clear message naming missing required env keys.
- [ ] `.env` and `.streamlit` gitignored; `.env.example` placeholders only; no secret in source/responses/logs/OpenAPI.
- [ ] Existing `/health`, `/ask`, `/ask/stream` contracts preserved; all four routes (search/sql/vision/refuse) still work.
- [ ] `pytest` suite green; no regressions to the current app.

---
## Requirement vs. Suggestion

**Required (must implement this phase):** FR-1 … FR-12; read-only SQL; fail-safe guardrail; typed errors; CORS allowlist; audit logging; fail-fast config; `.env.example`.

**Suggested (defer to later phases):** moving `qdrant_store.py`/`agent_graph.py` into the `omnibrain/` package layout (Phase 1); retrieval-based vision page selection (Phase 2/3); in-memory SQLite from CSV (Phase 2); `/v1` API + OpenAPI export (Phase 4); replacing Streamlit with Next.js (Phase 5); CI enforcement (Phase 6). This spec states Phase 0 safety requirements only; structural moves happen in later phases without weakening the safety guarantees above.

---
## Output

- **Specification file:** `C:\OmniBrain\.claude\specs\01-safety-baseline-spec.md`
