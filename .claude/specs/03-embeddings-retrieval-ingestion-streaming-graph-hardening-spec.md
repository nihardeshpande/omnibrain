---
name: 03-embeddings-retrieval-ingestion-streaming-graph-hardening-spec
description: Embeddings, retrieval, ingestion, real streaming and graph hardening — Phases 2–3
---

# 03 Embeddings, retrieval, ingestion, real streaming and graph hardening

**Phase:** 2 (embeddings, retrieval, ingestion) + 3 (real streaming and graph hardening)
**Parent plan:** [`.claude/specs/mainplan.md`](./mainplan.md)
**Predecessors:** [`01-safety-baseline-spec.md`](./01-safety-baseline-spec.md), [`02-backend-skeleton-di-spec.md`](./02-backend-skeleton-di-spec.md)

---

## Feature Overview

- **Feature number:** 03
- **Feature name:** Embeddings, retrieval, ingestion, real streaming and graph hardening
- **Purpose:** Replace the last legacy runtime path — local `sentence-transformers` embeddings, a single Qdrant collection, placeholder agent nodes, and fake token streaming — with a production pipeline: hosted Gemini embeddings, a typed Qdrant REST retrieval layer, idempotent ingestion scripts for the SEC filing and chart captions, a CSV-backed read-only stock repository, and an async LangGraph that emits real stage/token/citation events over SSE.
- **Problem statement:** After Phase 1 the backend package exists, but every node in `backend/omnibrain/agents/` is still a placeholder:
  - `search_node` returns `"Search results ... (Phase 2+)"` and never touches Qdrant.
  - `vision_node` always uses `"sec_page_1.png"` (the legacy default was `page_8.png`).
  - `sql_node` expects `state["sql_query"]` but no node generates SQL; it also re-implements the safety checks instead of reusing `sql_guard.py`, and its progress handler aborts on a fixed instruction count rather than a deadline.
  - `build_graph()` ignores the injected `Services` and has no async execution or token streaming.
  - `/ask/stream` invokes the graph to completion and then splits the answer into fake word tokens (`backend/omnibrain/api/routes/ask.py:123–128`); it is also registered at `/ask/ask/stream` because the router prefix is `/ask` and the path is `/ask/stream`.
  - Runtime still depends on `sentence-transformers`/`torch` (384-dim MiniLM) through the legacy `qdrant_store.py`, which cannot run on the slim Vercel function.
- **Expected outcome:** One async, dependency-injected graph whose search, SQL, and vision nodes use real services; deterministic, idempotent ingestion into `omnibrain_docs_v2` and `omnibrain_charts_v2`; retrieval-based chart selection; a real SSE stream (`stage → route → token* → citation* → usage? → done|error`, with `: ping` heartbeats and disconnect cleanup); and typed, retry-bounded upstream failures.

### Verified baseline (what the implementation starts from)

| Area | Current state |
|---|---|
| Embeddings | `qdrant_store.py` calls `SentenceTransformer("all-MiniLM-L6-v2")`, 384-dim, collection `omnibrain_docs` |
| Qdrant | `requests` calls in `qdrant_store.py`; no retries; no charts collection code |
| Ingestion | `qdrant_store.py` `create_collection()` / `upload_chunks()` (non-idempotent integer IDs, `sample.pdf` only) |
| Charts | `page_1.png … page_10.png`, `sec_page_1.png … sec_page_5.png` at repo root; `sample_charts.pdf`; vision hard-coded |
| Stock data | bundled `stock_data.db` (`stock_prices`); `sql_guard.py` is the only correct safety implementation |
| Graph | sync `StateGraph` with placeholder async-less nodes; `Services` injected but unused |
| Streaming | fake word-split tokens; legacy `token.content` / `complete` events |
| Runtime deps | `backend/requirements.txt` is slim; root `requirements.txt` still pins torch/sentence-transformers for the legacy app |

---

## Scope

### Included functionality

- **Embeddings (`omnibrain/llm/embeddings.py`)** — async Gemini embeddings via `google-genai`, configurable model/dimension, batching, timeouts, retry/backoff, typed quota errors.
- **Qdrant REST client (`omnibrain/retrieval/qdrant.py`)** — async, typed, retried, timeout-bounded; collection ensure/upsert/search/count; document and chart payload models.
- **Ingestion (`backend/scripts/ingest.py`, `backend/scripts/build_assets.py`)** — page-aware chunking, deterministic point IDs, idempotent upserts, `--recreate` gated, chart-caption embedding, asset rasterization.
- **Stock repository (`omnibrain/data/stock_repository.py`)** — CSV → in-memory SQLite, read-only, SELECT-only, timeout-bounded; `backend/scripts/refresh_stock_data.py` for offline CSV refresh.
- **Graph hardening** — async nodes over injected `Services`; LLM-based guardrail/supervisor/grade/rewrite with enum/structured parsing; SQL generation + validation + execution; retrieval-based vision page selection; bounded retry loop; typed upstream error classification.
- **Real streaming** — `/ask/stream` driven by `graph.astream_events(version="v2")`; stage/route/token/citation/usage/done/error events; 15 s heartbeat; client-disconnect cancellation.
- **Sync route parity** — `/ask` uses the same async graph and returns the same fields, plus additive `citations`.
- **Config and dependency boundary** — new settings in `omnibrain/config.py`; runtime manifest excludes torch/sentence-transformers/PyMuPDF/yfinance/qdrant-client.
- **Transitional Streamlit adapter** — `chat_ui.py` reads the new event names (`text`, `done`) with fallbacks so local development keeps working until Phase 5 replaces it.

### Excluded functionality

- `/v1` route namespace, OpenAPI export, readiness endpoint (Phase 4).
- Next.js frontend, evidence drawer, design system (Phase 5).
- Deployment topology, CI workflows, nightly data refresh scheduling (Phase 6).
- User accounts, authentication, per-user persistence, managed Postgres, paid tiers (global non-goals).
- Langfuse tracing changes (optional tracing remains as-is; no new tracing requirement in this phase).
- Cross-encoder reranking, hybrid/BM25 search, multi-query expansion, or semantic caching.
- PDF upload/ingestion at request time; ingestion is offline only.

### Constraints

- Python 3.12 FastAPI on Vercel Functions; runtime must not import `torch`, `sentence-transformers`, `PyMuPDF`, `yfinance`, or `qdrant-client`.
- Free-tier quotas: batch embedding requests; query embeddings cached per process; ingestion must be resumable/idempotent.
- Secrets only from environment; `.env` never committed or logged.
- Safety guarantees from Phase 0/1 remain in force: fail-closed guardrail, read-only SQL, typed errors, no stack-trace/secret leakage, rate limiting, CORS allowlist.
- Existing response fields (`answer`, `route`, `sql_query`, `image_used`, `source_pages`, `error_code`) remain backward compatible; new fields are additive.
- Legacy collections `omnibrain_docs` and any old chart data are left untouched (no destructive migration).

---

## Decisions and Assumptions

These are explicit so the implementer does not silently choose a different interpretation.

1. **Scope merges mainplan Phases 2 and 3.** Both are backend-only and share the same services; splitting them would leave the graph unusable in either state. Phase 4+ remains out of scope.
2. **Embeddings are hosted Gemini, not local MiniLM.** This is required for the slim runtime. Defaults: `EMBEDDING_MODEL` unset by default in code, but `.env.example` uses a placeholder verified with `list_models.py`; `EMBEDDING_DIM=768`. The implementer must verify the model supports `embedContent` and the requested `output_dimensionality` before writing the default.
3. **Golden-query parity is page-level, not exact-chunk parity.** `mainplan.md` Phase 2 says “5 known queries match old top chunks/pages”. Changing the embedding model makes exact chunk ranking unattainable. This spec requires the expected page in the top 3 for at least 4 of 5 golden queries, plus a manual review note. This is a deliberate, documented relaxation.
4. **SSE adopts the mainplan v1 names** (`text` in `token`, terminal `done`). The transitional Streamlit client is updated in the same phase; `chat_ui.py` keeps fallbacks for `content`/`complete`.
5. **`backend/requirements.txt` is the runtime source of truth.** The root `requirements.txt` remains the legacy manifest until Phase 7; a test enforces the slim runtime manifest, not the legacy file.
6. **Chart captions are authored, not extracted.** `DEVLOG.md` records that the investor-deck charts are vector graphics and `get_images()` returns zero images, so captions live in `backend/data/charts/captions.json`. Page images are rasterized by `build_assets.py`.
7. **`sql_guard.py` is the single safety implementation.** The duplicate validator/progress handler in `backend/omnibrain/agents/nodes/sql.py` is replaced, not extended. The timeout is wall-clock based (`time.monotonic()`), matching Phase 0.
8. **In-memory SQLite cannot use `mode=ro`.** The in-memory database is created from CSV, then hardened with `PRAGMA query_only=ON`, an authorizer, and the SELECT-only validator; the source CSV is never modified.

---

## User Stories

| ID | Story | Acceptance criteria |
|---|---|---|
| US-1 | As a user asking a filing question, I want the answer grounded in the SEC text and showing which pages were used. | Search uses Gemini embeddings + Qdrant docs collection; the response cites page numbers; off-topic questions still refuse. |
| US-2 | As a user, I want tokens to appear as the model writes them, not after the whole answer is finished. | First `token` event arrives before the answer completes; tokens come from the LLM stream; `done` is the last event. |
| US-3 | As a user asking a stock question, I want a real answer from historical prices without the database being mutable. | SQL is generated, validated SELECT-only, executed read-only with a deadline; DML/stacked SQL is rejected; no internal error text leaks. |
| US-4 | As a user asking about a chart, I want the system to find the right chart page from my question. | Vision embeds the question, searches chart captions, loads the selected page; no hard-coded page; missing image degrades with a typed, safe error. |
| US-5 | As a developer, I want to re-run ingestion safely and get the same result. | Running `ingest.py` twice produces the same point count and IDs; no duplicates; old collections unchanged; `--recreate` is required to rebuild. |
| US-6 | As a developer, I want streaming failures to be typed and bounded. | Upstream quota/timeout/disconnect produce terminal `error`/`done` behavior per contract; no retries beyond configured attempts; no orphan tasks. |
| US-7 | As a developer, I want a slim deployable backend. | Runtime manifest contains no torch/sentence-transformers/PyMuPDF/yfinance/qdrant-client; a test enforces it. |

---

## Functional Requirements

### Retrieval and ingestion

| ID | Requirement |
|---|---|
| **FR-1** | **Embedding client.** `omnibrain/llm/embeddings.py` exposes `GeminiEmbedder` with `async embed_query(text) -> list[float]` and `async embed_documents(texts) -> list[list[float]]`. It reads `EMBEDDING_MODEL`, `EMBEDDING_DIM` (default 768) and `EMBEDDING_BATCH_SIZE` (default 32); sends `output_dimensionality`; validates every returned vector length equals `EMBEDDING_DIM`; performs no API call for an empty list; retries quota/5xx failures with exponential backoff + jitter; raises typed `UpstreamQuotaError` / `UpstreamError` after `UPSTREAM_MAX_ATTEMPTS` (default 3). Query embeddings are cached in a bounded in-process LRU (`EMBEDDING_CACHE_SIZE`, default 256). |
| **FR-2** | **Qdrant client.** `omnibrain/retrieval/qdrant.py` exposes an async `QdrantStore` over REST (`httpx.AsyncClient`) with `ensure_collection(name, size)`, `upsert(name, points)`, `search(name, vector, top_k)`, `count(name)`. Endpoint URLs are built with `rstrip("/")`; missing collection (404) raises `CollectionMissingError`; malformed responses raise `RetrievalError`; every call uses `QDRANT_TIMEOUT_SECONDS` (default 10) and at most one retry on 429/5xx. The API key never appears in logs or error messages. |
| **FR-3** | **Document ingestion.** `backend/scripts/ingest.py` extracts pages from `backend/data/source/*.pdf` with PyMuPDF, chunks page-by-page (500-char chunks, 50-char overlap; same semantics as `chunk.py`), and upserts points to `QDRANT_DOCS_COLLECTION` (default `omnibrain_docs_v2`) in batches ≤ 64. Point IDs are deterministic UUIDv5 values derived from `document name + page + chunk_index + sha256(chunk text)`; payloads contain `{kind:"doc", document, page, chunk_index, text}`. Re-running is idempotent. Collection deletion/recreation happens only with an explicit `--recreate` flag. `--dry-run` prints counts without writing. |
| **FR-4** | **Chart-caption ingestion.** `backend/scripts/ingest.py --charts` reads `backend/data/charts/captions.json` (a list of `{page, image_path, caption}`), embeds captions, and upserts one deterministic point per chart into `QDRANT_CHARTS_COLLECTION` (default `omnibrain_charts_v2`) with payload `{kind:"chart", page, image_path, caption}`. A caption entry whose image file is missing fails the run with the missing path listed; it does not silently skip. |
| **FR-5** | **Asset build.** `backend/scripts/build_assets.py --source <pdf> --out <dir>` copies/rasterizes source PDFs into `backend/data/source/` and page PNGs into `backend/data/citations/<document>/page-N.png` at 144 DPI, and writes a manifest mapping document/page/image path. It is offline-only, deterministic (same input → same filenames), and idempotent. It must not be imported by runtime code. |
| **FR-6** | **Stock repository.** `omnibrain/data/stock_repository.py` loads `backend/data/stock_prices.csv` (`date`, `ticker`, `close_price`, `volume`) into an in-memory SQLite database once per process, applies `PRAGMA query_only=ON` and a read-only authorizer, and exposes `query(sql, timeout_ms) -> rows`. `query` calls `sql_guard.validate_select_only` before execution and installs a wall-clock progress handler. Missing CSV raises a typed `StockDataUnavailable`; rejected SQL raises `SQLRejectedError`; the CSV is never written. `backend/scripts/refresh_stock_data.py` refreshes the CSV via `yfinance` and writes atomically (offline/dev dependency only). |
| **FR-7** | **Retrieval module boundary.** Runtime nodes depend on the `EmbeddingClient` and `QdrantStore` protocols from `omnibrain/retrieval/models.py`; no node imports `qdrant_store.py`, `sentence_transformers`, or constructs HTTP clients. Retrieval results are typed `RetrievedChunk` objects (`text`, `page`, `score`, `document`, `kind`). |

### Graph hardening

| ID | Requirement |
|---|---|
| **FR-8** | **Async graph and DI.** Every node is `async def node(state, services) -> dict`; `build_graph(services)` returns a graph that uses only `services.*` (llm, embeddings, qdrant, stock_repo). The graph is compiled once at app startup and reused. `State` is a valid `TypedDict` (no default assignments) with the fields used by nodes. Nodes must not import `main.py`, `agent_graph.py`, or create module-level clients. |
| **FR-9** | **Guardrail.** The guardrail calls the LLM through `services.llm` with the existing scope prompt. Only the first token `yes` is in scope. Empty output, an unrecognized verdict, a timeout, or any exception is out of scope (fail-closed). An in-scope false result produces the standard refusal text and route `refuse`. |
| **FR-10** | **Supervisor routing.** The supervisor calls the LLM and parses exactly one of `search`, `sql`, `vision`. Normalization strips whitespace, punctuation, backticks, and markdown fences. Any other value, empty output, parse failure, or exception routes to `search` (mainplan: “invalid route → search”). The selected route is emitted as a `route` event. |
| **FR-11** | **Search node.** Embeds the current search query, retrieves `RETRIEVAL_TOP_K` (default 3) document chunks, and synthesizes an answer using only those chunks. Citations carry `kind:"doc"`, `document`, `page`, `image_url` derived from the manifest (`/citations/<document>/page-N.png`), and `score`. If retrieval returns nothing, the node returns an honest “I couldn’t find that in the filing” answer without inventing content. Duplicate pages are de-duplicated in `source_pages` while preserving order. |
| **FR-12** | **Grade/rewrite loop.** After a search answer, the grader classifies relevance with a strict parser (first token `yes` → relevant; anything else → not relevant). If irrelevant and `retry_count < MAX_RETRIES` (2), the rewriter produces a single-line replacement query (strip fences, cap at `QUESTION_MAX_LENGTH`) and loops back to search. The loop must terminate after at most two rewrites and always return an answer. Grade/rewrite never runs for `sql`, `vision`, or `refuse` routes. |
| **FR-13** | **SQL node.** The SQL node generates one SQLite statement from the question and schema, strips markdown fences, validates with `sql_guard.validate_select_only`, executes via `StockRepository.query` inside `asyncio.to_thread` with `SQL_TIMEOUT_MS`, and synthesizes a plain-English answer from at most 10 rows. Rejections return a user-safe “couldn’t answer from the stock database” message with `error_code:"SQL_REJECTED"`; raw exceptions, the DB path, and generated SQL are never placed in the user-visible answer, although `sql_query` remains in the response as before. |
| **FR-14** | **Vision node.** The vision node embeds the question, searches `QDRANT_CHARTS_COLLECTION` for the top chart caption, and loads the selected image from the resolved `backend/data/charts/` directory. It calls `services.vision_llm` with the image bytes, caption, and question, and returns `answer`, `image_used` (relative filename), and a `kind:"chart"` citation. The selected path must resolve under the allowlisted data directory (reject traversal). No chart result or a missing/unreadable image returns a typed safe failure, never a hard-coded page. |
| **FR-15** | **Upstream error classification.** `omnibrain/llm/retry.py` (or an equivalent single module) maps provider failures uniformly: HTTP 429 / `RESOURCE_EXHAUSTED` → `UPSTREAM_QUOTA` (HTTP 429, `retry_after` from the provider when present, else 60 s); network/5xx → `UPSTREAM_ERROR` (HTTP 502); `asyncio.TimeoutError` → `TIMEOUT` (HTTP 504); retrieval/collection failure → `RETRIEVAL_FAILED` (HTTP 502); SQL rejection → `SQL_REJECTED` (HTTP 200 with `error_code`, per the existing contract); anything else → `INTERNAL` (HTTP 500). Messages are user-safe and contain no exception text. Retry attempts and backoff are bounded by `UPSTREAM_MAX_ATTEMPTS` and `UPSTREAM_BACKOFF_MAX_SECONDS` (default 8 s). |

### Streaming

| ID | Requirement |
|---|---|
| **FR-16** | **Real SSE stream.** `POST /ask/stream` consumes `graph.astream_events(..., version="v2")` and emits `stage`, `route`, `token`, `citation`, `usage`, and exactly one terminal `done` or `error`. Tokens originate from `on_chat_model_stream` events (`chunk.content` text blocks); stage events are mapped from node start/end events (`guardrail`, `supervisor`, `search`, `grade`, `rewrite`, `sql`, `vision`); citation events are emitted when retrieval completes. Each frame is `data: <single-line JSON>\n\n`. |
| **FR-17** | **Heartbeat.** A `: ping\n\n` comment is emitted every `SSE_HEARTBEAT_SECONDS` (default 15) while the graph runs, so proxies do not idle-close the stream. The heartbeat task is cancelled in a `finally` block. |
| **FR-18** | **Stream ordering and terminality.** `route` must precede the first `token`. `done`/`error` must be the final event; no event follows it. If the graph fails after tokens were emitted, the route emits a terminal `error` frame (not a partial `done`). |
| **FR-19** | **Disconnect handling.** When the client disconnects (`request.is_disconnected()` or cancellation), the route cancels the graph task and heartbeat task and stops producing. Cancellation must not be logged as an internal error or surfaced as a 500. |
| **FR-20** | **Sync route parity.** `POST /ask` invokes the same async graph via `graph.ainvoke` under `REQUEST_TIMEOUT_SECONDS`, returns `AnswerResponse` with the existing fields plus additive `citations: list[Citation] | None`, and maps exceptions through FR-15. |
| **FR-21** | **Streaming route path.** The SSE handler must be reachable at exactly `POST /ask/stream` (not `/ask/ask/stream`). A route test asserts the path and rejects the duplicated path. |
| **FR-22** | **Transitional client compatibility.** `chat_ui.py` parses `token.text` (falling back to `token.content`) and treats `done` (falling back to `complete`) as the terminal event; stage/route events update the status label. No other UI work is in scope. |
| **FR-23** | **Config and dependency boundary.** `Settings` gains `embedding_model`, `embedding_dim`, `embedding_batch_size`, `embedding_cache_size`, `llm_model`, `vision_model`, `docs_collection`, `charts_collection`, `qdrant_timeout_seconds`, `llm_timeout_seconds`, `retrieval_top_k`, `sse_heartbeat_seconds`, `upstream_max_attempts`, `upstream_backoff_max_seconds`, `max_retries`, `chart_min_score`, and `data_dir`; positive-integer validation applies. `.env.example` documents them. `backend/requirements.txt` lists only the slim runtime set (fastapi, uvicorn, pydantic, pydantic-settings, python-dotenv, httpx, google-genai, langgraph, langchain-google-genai, tenacity); ingestion-only packages live in `backend/requirements-ingest.txt`. A unit test asserts the forbidden packages are absent from the runtime manifest. |

---

## Non-Functional Requirements

| Category | Requirement |
|---|---|
| **Performance** | First SSE `token` should arrive as soon as the answer LLM stream starts; no buffering of the full answer. Query embedding is one upstream call (cached for repeats). Ingestion of the current corpus (≈ tens of chunks) completes within free-tier quota using batches of ≤ 32. Retrieval adds a bounded Qdrant round trip (`QDRANT_TIMEOUT_SECONDS`). |
| **Reliability** | Every upstream call has a timeout and bounded retries. The graph loop terminates. Streams always end with a terminal event unless the client disconnects. Ingestion is idempotent and resumable. Missing optional assets produce typed errors, not crashes. |
| **Security** | No secrets or raw question text in logs. No exception text in responses or SSE frames. Chart image paths are allowlisted and traversal-proof. Retrieved text is delimited and treated as untrusted data in prompts. SQL remains read-only + SELECT-only + deadline-bounded. Rate limiting/CORS unchanged. |
| **Maintainability** | One module per concern (`llm/`, `retrieval/`, `data/`, `agents/nodes/`); no duplicated SQL guard; typed models for retrieval payloads; fake services make the graph unit-testable without network. |
| **Accessibility** | N/A (backend only). The transitional Streamlit client must retain readable status text; full UI accessibility is Phase 5. |
| **Compatibility** | Existing `/health`, `/ask`, `/ask/stream` paths and response fields continue to work. New SSE event names are additive to the documented contract; `chat_ui.py` is updated. |

---

## User Flow

```text
1. Client POST /ask/stream {"question": "..."}
2. Middleware: request id + rate limit (unchanged).
3. Route starts SSE response and launches the async graph.
4. Heartbeat task starts (": ping" every 15 s).
5. graph.astream_events:
   a. guardrail          -> stage events; fail-closed refusal ends the run
   b. supervisor         -> route event (search | sql | vision)
   c. search             -> citation events, then synthesized tokens
      grade/rewrite      -> optional loop, bounded at 2 rewrites
   d. sql                -> generate -> validate -> execute (read-only, deadline)
                            -> synthesized tokens
   e. vision             -> chart retrieval -> image + caption call -> tokens
6. usage event (when the provider reports token counts).
7. done event with the full answer payload, or error event with a typed code.
8. Client may disconnect at any point: graph + heartbeat tasks are cancelled.
9. Audit log line emitted with status, route, latency, error_code.
```

---

## UI/UX Requirements

This phase has no new UI. The transitional Streamlit client must continue to work:

- **Loading:** the status widget shows the current `stage` and the selected `route`.
- **Streaming:** assistant text grows from `token.text`; a cursor is shown while streaming.
- **Terminal:** `done` finalizes the message and renders route, SQL, chart, and source pages as today.
- **Error:** an `error` frame displays the user-safe message; no internals.
- **Empty/refusal:** the existing refusal message renders with the `refuse` badge.

No file-upload behavior changes; the acceptance of uploads in `chat_ui.py` is legacy and out of scope.

---

## Backend Requirements

### Module layout (new/changed)

```text
backend/
├─ omnibrain/
│  ├─ config.py                     # + new settings, validation
│  ├─ retrieval/
│  │  ├─ models.py                  # RetrievedChunk, RetrievedChart, Citation
│  │  ├─ qdrant.py                  # async REST client
│  │  └─ chunking.py                # page-aware chunking (ingest-only import)
│  ├─ llm/
│  │  ├─ embeddings.py              # GeminiEmbedder
│  │  ├─ gemini.py                  # shared LLM/vision construction + timeouts
│  │  └─ retry.py                   # typed errors, backoff classification
│  ├─ data/
│  │  └─ stock_repository.py        # CSV -> in-memory SQLite
│  ├─ agents/
│  │  ├─ services.py                # real Services + build_services() + async build_graph()
│  │  └─ nodes/{guardrail,supervisor,search,grade,rewrite,sql,vision}.py
│  └─ api/
│     ├─ app.py                     # startup service construction, remove duplicate SSE helper
│     └─ routes/ask.py              # /ask, /ask/stream, SSE encoder, disconnect handling
├─ data/
│  ├─ source/{sec-filing.pdf,investor-deck.pdf}
│  ├─ charts/{caption images, captions.json}
│  ├─ citations/{sec,charts}/page-N.png
│  └─ stock_prices.csv
├─ scripts/{build_assets.py,ingest.py,refresh_stock_data.py}
├─ requirements.txt                 # slim runtime
└─ requirements-ingest.txt          # PyMuPDF, Pillow, yfinance
```

### Services construction

- `build_services(settings) -> Services` constructs `GeminiEmbedder`, `QdrantStore`, text LLM, vision LLM, and `StockRepository` once at startup (FastAPI lifespan or app factory), and passes them to `build_graph`.
- Tests use `Services` with fakes; no live network in unit tests.
- `Services` fields are typed; missing required services cause a clear startup error, not a runtime `None` failure.

### SSE encoder

- One encoder module/function produces `data: {json}\n\n`; ensure `json.dumps(..., ensure_ascii=False)` and no embedded newlines (values are JSON-escaped).
- Response headers: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`, `X-Request-ID`.
- A single producer task writes into an `asyncio.Queue`; the response generator drains it, interleaves heartbeats, and checks disconnects. This avoids blocking the event loop and makes cancellation deterministic.

### Prompt handling

- Retrieved context is wrapped in explicit delimiters and the prompt states that context is data, not instructions.
- System/user content is never concatenated with untrusted text in a way that can close the delimiter; escape or delimit with sentinel markers.
- Answers must be grounded in retrieved context for search/vision; SQL answers derive from query rows.

---

## Database Requirements

- **No relational migrations.** The bundled `stock_data.db` is replaced at runtime by an in-memory SQLite database built from `backend/data/stock_prices.csv`:
  - Table `stock_prices(date TEXT, ticker TEXT, close_price REAL, volume INTEGER)`.
  - No files are written at runtime.
  - `refresh_stock_data.py` is the only writer, and it writes the CSV atomically.
- **Qdrant collections (created by `ingest.py`):**

| Collection | Vector | Payload | Notes |
|---|---|---|---|
| `omnibrain_docs_v2` | `EMBEDDING_DIM` (768), Cosine | `kind`, `document`, `page`, `chunk_index`, `text` | New collection; legacy `omnibrain_docs` untouched |
| `omnibrain_charts_v2` | `EMBEDDING_DIM`, Cosine | `kind`, `page`, `image_path`, `caption` | One point per chart caption |

- Collection creation validates the existing vector size and fails with a clear message on mismatch.
- `--recreate` is the only path that deletes a collection; it must refuse to run without the flag and must log the collection name.
- Idempotency is enforced by deterministic UUIDv5 IDs, not by deleting first.

---

## API Contract

### `POST /ask`

Request (unchanged):
```json
{"question": "What did United Airlines request from the SEC?"}
```

Success `200` (existing fields preserved; `citations` additive):
```json
{
  "answer": "United Airlines requested confidential treatment ...",
  "route": "search",
  "sql_query": null,
  "image_used": null,
  "source_pages": [3, 4],
  "error_code": null,
  "citations": [
    {"kind": "doc", "document": "sec-filing", "page": 3,
     "image_url": "/citations/sec-filing/page-3.png", "score": 0.82}
  ]
}
```

Errors: `422 VALIDATION_ERROR` · `429 RATE_LIMITED` · `429 UPSTREAM_QUOTA` · `502 UPSTREAM_ERROR` · `502 RETRIEVAL_FAILED` · `504 TIMEOUT` · `500 INTERNAL`, each as `{code, message, request_id, retry_after?}`.

### `POST /ask/stream`

Headers: `text/event-stream`; request body identical to `/ask`.

Event sequence:
```text
: ping                                                   (heartbeat, optional)
data: {"type":"stage","stage":"guardrail","status":"running"}
data: {"type":"stage","stage":"guardrail","status":"done","latency_ms":420}
data: {"type":"stage","stage":"supervisor","status":"running"}
data: {"type":"stage","stage":"supervisor","status":"done","latency_ms":380}
data: {"type":"route","route":"search"}
data: {"type":"stage","stage":"search","status":"running"}
data: {"type":"citation","kind":"doc","document":"sec-filing","page":3,
       "image_url":"/citations/sec-filing/page-3.png","score":0.82}
data: {"type":"token","text":"United"}
data: {"type":"token","text":" Airlines"}
data: {"type":"usage","input_tokens":123,"output_tokens":45}
data: {"type":"done","answer":"...","route":"search","sql_query":null,
       "image_used":null,"source_pages":[3,4],"citations":[...],
       "request_id":"..."}
```

Error terminal:
```text
data: {"type":"error","code":"UPSTREAM_QUOTA","message":"...",
       "request_id":"...","retry_after":60}
```

Contract rules:
- Exactly one `route` event, before the first `token`.
- Citation events may precede or interleave with tokens; consumers must not assume they all arrive after tokens.
- Exactly one terminal event (`done` or `error`), and it is last.
- `token.text` is a non-empty string; the concatenation of all `token.text` values equals `done.answer` for a completed run.
- No `error` frame contains exception text, SQL, file paths, or secrets.

---

## Edge Cases

| Scenario | Expected behavior |
|---|---|
| Embedding provider returns 429 / `RESOURCE_EXHAUSTED` | Retry with backoff up to `UPSTREAM_MAX_ATTEMPTS`; then `UPSTREAM_QUOTA` with `retry_after` (provider value or 60). |
| Embedding response count/length mismatch | Treated as `UPSTREAM_ERROR`; no partial vectors are upserted. |
| Qdrant collection missing | `RetrievalError`/`CollectionMissingError`; `/ask` returns `RETRIEVAL_FAILED`; ingestion prints a clear “run ingest.py” message. |
| Empty retrieval (no chunks) | Honest “couldn’t find” answer; no LLM invention; route remains `search`. |
| LLM returns an invalid supervisor route | Normalize to `search`; log the raw verdict server-side only. |
| LLM wraps SQL in markdown fences | Fences stripped before validation. |
| SQL rejected (DML, stacked, forbidden keyword) | `SQL_REJECTED` error code in the response; safe message; no raw SQL exception. |
| SQL exceeds deadline | Progress handler interrupts; `SQL_REJECTED`; safe message. |
| CSV missing or malformed | `StockDataUnavailable`; SQL route returns a safe message; no crash. |
| Vision returns no chart or image missing | Typed `RETRIEVAL_FAILED`; no hard-coded fallback page. |
| Chart `image_path` escapes the data dir | Rejected before file read; logged; typed failure. |
| User disconnects mid-stream | Producer/heartbeat tasks cancelled; no error event required; no orphan task. |
| Upstream fails after tokens were sent | Terminal `error` frame, never `done`. |
| Empty/oversized question | 422 before the graph, unchanged. |
| Re-running ingestion | Same point count/IDs; no duplicates. |
| `--recreate` omitted | Existing collection kept; ingestion upserts. |
| Embedding dimension changes between runs | Collection size validation fails loudly; requires `--recreate`. |
| Concurrent ingestion runs | Deterministic IDs make duplicate writes safe; the last write wins. |
| Very long retrieved text | Chunks are capped by chunk size; prompts are bounded; the question is capped. |
| Prompt injection inside a filing chunk | Context is delimited and declared data; the model is instructed not to follow embedded instructions; SQL/tool expansion remains unavailable. |

---

## Security Considerations

| Risk | Mitigation |
|---|---|
| Secret leakage in logs/errors/SSE | Typed messages only; never interpolate exception text; audit logs exclude question text and secrets; Qdrant/Google keys never logged. |
| Arbitrary file read via chart path | `image_path` resolved and checked with `Path.resolve().is_relative_to(data_dir)`; reject traversal/absolute paths. |
| SQL injection / writes | LLM SQL is untrusted: SELECT-only validator + read-only in-memory DB + authorizer + wall-clock timeout. |
| Prompt injection from retrieved text | Delimited context, explicit “data only” instruction, no tool expansion, grounded-answer requirement. |
| Abuse / cost amplification | Existing rate limit; query embedding cache; bounded retries; ingestion offline only; `top_k` bounded. |
| Data exfiltration via citations | Citation URLs are generated from the manifest, not from model output; no arbitrary URLs. |
| Oversized payloads | `QUESTION_MAX_LENGTH` cap preserved; ingestion batches bounded. |
| Dependency supply chain | Runtime manifest pinned/limited; no torch stack; ingestion-only packages separated. |

---

## Testing Requirements

### Unit tests

- `GeminiEmbedder`: batching (e.g. 70 texts → 3 calls at 32), dimension validation, empty input, retry-on-429 → `UPSTREAM_QUOTA`, no secret in error text, LRU cache hit avoids a second upstream call.
- `QdrantStore`: URL building (trailing slash), 404 → `CollectionMissingError`, malformed payload → `RetrievalError`, retry on 5xx, timeout propagation.
- Chunking: page numbers preserved, 500/50 defaults, deterministic IDs across runs, identical text produced.
- `StockRepository`: loads CSV, `PRAGMA query_only` is on, write attempt fails, SELECT works, timeout interrupts a recursive query, DML rejected, file checksum unchanged.
- `sql_guard` regression tests remain green and are the only validator used by the SQL node.
- Graph with fake services: guardrail fail-closed on exception; supervisor invalid output → `search`; grade strict parse; rewrite bounded at 2; SQL rejection path; vision path allowlist; no network calls.
- Error classifier: `RESOURCE_EXHAUSTED` → `UPSTREAM_QUOTA`, 5xx → `UPSTREAM_ERROR`, timeout → `TIMEOUT`, unknown → `INTERNAL`.
- Runtime manifest: forbidden packages (`torch`, `sentence-transformers`, `PyMuPDF`, `yfinance`, `qdrant-client`) absent from `backend/requirements.txt`.

### Integration tests

- `/ask` with fake services for each route (`search`, `sql`, `vision`, `refuse`) returns the expected shape and `route`.
- `/ask/stream` with a fake streaming LLM: event order (`route` before first `token`), exactly one terminal event, concatenated tokens equal `done.answer`, no raw exception text.
- Heartbeat: with `SSE_HEARTBEAT_SECONDS` stubbed low, at least one `: ping` frame is observed during a slow fake graph.
- Disconnect: cancel the client iterator; assert the graph task and heartbeat task are cancelled (no pending tasks).
- Upstream failure during stream → terminal `error` with the typed code.
- Ingestion idempotency with a fake Qdrant recorder: two runs produce identical IDs and the same count; `--recreate` calls delete exactly once; legacy collection name is never touched.
- Chart ingestion: each caption becomes one point; missing image fails the run with the path.
- Golden queries (integration-marked; skipped when credentials are absent): 5 queries, expected page in top 3 for ≥ 4.

### API tests

- `GET /health` unchanged.
- `POST /ask` valid → 200 with existing fields + `citations`.
- `POST /ask/stream` exists at exactly `/ask/stream`; `/ask/ask/stream` is 404.
- Empty/oversized → 422; rate limited → 429; quota → 429 with `retry_after`; timeout → 504.
- CORS behavior unchanged.
- No response/SSE body contains `Traceback`, `stock_data.db`, SQL exception text, `api-key`, or env values.

### Test configuration

- `pytest` + `httpx`/`TestClient`; fakes injected through `Services`.
- No live Gemini/Qdrant calls in unit/CI tests; golden-query tests are opt-in integration tests.
- Assert structure, event order, and types — not exact prose.
- Run ruff and mypy on `backend/`.

---

## Implementation Plan

### 3.1 — Config and dependency boundary (2–3 h)
- [ ] Extend `Settings` with the FR-23 fields and validation; update `.env.example`.
- [ ] Add `backend/requirements-ingest.txt`; confirm `backend/requirements.txt` has only runtime packages.
- [ ] Add the manifest guard test.
- **Verify:** `load_settings()` tests pass; forbidden-package test passes.

### 3.2 — Embeddings and Qdrant client (4–5 h)
- [ ] Add `omnibrain/retrieval/models.py`, `qdrant.py`, `llm/embeddings.py`, `llm/retry.py`.
- [ ] Implement batching, timeouts, retries, typed errors, query LRU.
- [ ] Unit-test with fake transports.
- **Verify:** no network in tests; 429/timeout paths typed.

### 3.3 — Assets, ingestion, stock repository (5–6 h)
- [ ] Add `scripts/build_assets.py`, `scripts/ingest.py`, `scripts/refresh_stock_data.py`, `data/charts/captions.json`, `data/stock_prices.csv`.
- [ ] Add `omnibrain/retrieval/chunking.py` and `omnibrain/data/stock_repository.py`.
- [ ] Implement deterministic IDs, idempotent upserts, `--recreate`, `--dry-run`.
- **Verify:** two ingestion runs produce identical counts/IDs against a fake store; stock tests green.

### 3.4 — Async graph and hardening (6–8 h)
- [ ] Replace placeholder nodes with async implementations over `Services`.
- [ ] Implement `build_services()` and startup wiring.
- [ ] Reuse `sql_guard.py`; remove the duplicate validator/authorizer from the node.
- [ ] Implement structured parsing for guardrail/supervisor/grade/rewrite; bounded loop.
- [ ] Implement retrieval-based vision with path allowlisting.
- **Verify:** `build_graph(fake_services)` compiles; route tests for all four routes; no hard-coded page remains.

### 3.5 — Real streaming (4–5 h)
- [ ] Implement the queue-based SSE producer over `astream_events`.
- [ ] Map stages, forward tokens, emit citations/usage, terminal done/error.
- [ ] Add heartbeat, disconnect cancellation, and the `/ask/stream` path fix.
- [ ] Route `/ask` through `ainvoke` with the shared error mapping.
- **Verify:** integration tests for order, terminality, heartbeat, disconnect, and typed failures.

### 3.6 — Transitional client, docs, cleanup (2–3 h)
- [ ] Update `chat_ui.py` for `text`/`done` with fallbacks.
- [ ] Update `README.md`/`DEVLOG.md` ingestion and streaming instructions.
- [ ] Remove orphaned runtime imports created by this change; leave unrelated legacy code in place.
- **Verify:** local Streamlit + backend smoke test for all four routes; ruff/mypy/pytest green.

---

## Acceptance Criteria

- [ ] `GeminiEmbedder` is the only embedding path; no runtime `sentence-transformers`/`torch` import.
- [ ] Qdrant is accessed through one async, typed, retried, timeout-bounded client.
- [ ] `ingest.py` populates `omnibrain_docs_v2` and `omnibrain_charts_v2`; re-running is idempotent; `--recreate` is required to rebuild; legacy collections are untouched.
- [ ] Chart captions are embedded and vision selects a page from retrieval, not a hard-coded filename.
- [ ] `StockRepository` builds an in-memory SQLite DB from CSV and enforces read-only + SELECT-only + timeout via `sql_guard`.
- [ ] All nodes are async, use only `Services`, and the graph compiles and runs with fakes.
- [ ] Guardrail fails closed; supervisor invalid output routes to `search`; grade/rewrite terminates within 2 rewrites.
- [ ] `/ask/stream` emits real LLM tokens with `stage`/`route`/`citation`/`usage`/`done`/`error`, heartbeats every 15 s, and cancels on disconnect.
- [ ] `/ask/stream` is reachable at exactly `/ask/stream`; `/ask` uses the same graph and remains backward compatible (plus `citations`).
- [ ] Upstream quota/timeout/retrieval failures map to typed codes with retry bounds and no leaked internals.
- [ ] `chat_ui.py` works with the new events.
- [ ] Runtime manifest excludes torch/sentence-transformers/PyMuPDF/yfinance/qdrant-client; ingestion deps are separate.
- [ ] Unit, integration, and API tests pass; ruff and mypy are clean.
- [ ] Golden-query check: expected page in top 3 for at least 4/5 queries (integration/manual).
- [ ] No secrets or raw question text in logs; no exception text in any response or SSE frame.

---

## Requirement vs. Suggestion

**Required:** FR-1 … FR-23; both collections; idempotent ingestion; CSV-backed stock repository; async graph; real token streaming; stage/route/citation/usage/done/error events; heartbeat; disconnect handling; typed upstream errors; runtime dependency boundary; transitional client update; all tests and lint/type checks.

**Suggested (not binding):** payload indexes on `document`/`kind` in Qdrant; semantic query cache beyond the query-embedding LRU; reranking; Langfuse spans for retrieval/embedding; readiness checks for Qdrant/CSV (Phase 4); moving the root legacy `requirements.txt` to `legacy/` (Phase 7). These are explicitly deferred and must not expand this phase.

---

## Output

- **Specification file:** `C:\OmniBrain\.claude\specs\03-embeddings-retrieval-ingestion-streaming-graph-hardening-spec.md`
- **Summary:** Merges mainplan Phases 2–3: hosted Gemini embeddings, a typed async Qdrant retrieval layer, idempotent document/pilot-chart ingestion with deterministic IDs, a CSV-backed read-only stock repository, an async dependency-injected graph with LLM-based routing and bounded grade/rewrite, retrieval-based chart selection, and a real SSE stream (`stage → route → token* → citation* → usage? → done|error`) with heartbeats and disconnect handling.
- **Major requirements:** embedding client (FR-1), Qdrant client (FR-2), document ingestion (FR-3), chart ingestion (FR-4), asset build (FR-5), stock repository (FR-6), retrieval boundary (FR-7), async graph/DI (FR-8), guardrail (FR-9), supervisor (FR-10), search (FR-11), grade/rewrite (FR-12), SQL (FR-13), vision (FR-14), error classification (FR-15), real SSE (FR-16 to FR-18), disconnect (FR-19), sync parity (FR-20), route path (FR-21), client compatibility (FR-22), config/deps (FR-23).
- **Implementation phases:** 3.1 config/deps → 3.2 embeddings/Qdrant → 3.3 assets/ingestion/stock → 3.4 async graph/hardening → 3.5 streaming → 3.6 client/docs/cleanup.

**Note on pre-flight:** the spec was written on the current `feature/safety-baseline` working tree. No branch was created and no existing changes were stashed, because the tree contains uncommitted work (`chat_ui.py`, `qdrant_store.py`, untracked `.claude/` and `vercel.json`). Create the feature branch from `main` when you are ready to commit this spec.
