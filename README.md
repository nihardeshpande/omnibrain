# OmniBrain — Agentic Multi-Modal RAG Orchestrator

An agentic RAG system that reasons over complex, multi-modal financial 
documents using a LangGraph supervisor that routes queries to specialized 
agents: vector search, vision (chart reading), and SQL — each backed by 
a real, distinct data source.

## Status
✅ Complete — all planned features implemented and verified end-to-end.

## What it does
Ask a question about United Airlines, and OmniBrain:
1. Checks the question is actually in scope (guardrail)
2. Routes it to the right specialist agent based on where the answer 
   actually lives — SEC filing text, real stock price data, or investor 
   presentation charts
3. If retrieval comes up empty, rewrites its own search query and tries 
   again before giving up (Self-RAG)
4. Answers with real citations — the actual PDF page or chart it used
5. Traces every step (tokens, latency, execution flow) via Langfuse

## Tech Stack
- **LangGraph** — agentic orchestration (supervisor + specialist agents 
  + self-correction loop)
- **Google Gemini** (flash-lite) — LLM reasoning + native multimodal 
  chart reading
- **Qdrant Cloud** — vector search via REST API
- **Gemini embeddings** — hosted, batched embeddings for retrieval
- **FastAPI** — backend API
- **Streamlit** — chat UI with reasoning transparency (route, SQL query, 
  chart, or source page shown per answer)
- **Langfuse** — observability and tracing
- **SQLite + yfinance** — real historical stock data
- **PyMuPDF** — PDF text/image extraction and page rasterization

## Architecture

```mermaid
flowchart TD
    A[User question] --> B{Guardrail: in scope?}
    B -- no --> C[Refuse]
    B -- yes --> D[Supervisor]
    D --> E[Search Agent]
    D --> F[SQL Agent]
    D --> G[Vision Agent]
    E --> H{Grade: relevant?}
    H -- no, retry --> I[Rewrite Query]
    I --> E
    H -- yes --> J[Answer + cited pages]
    F --> K[Answer + SQL query shown]
    G --> L[Answer + chart shown]
```

## Setup
1. `python -m venv venv`
2. `venv\Scripts\activate`
3. `pip install -r requirements.txt`
4. Add to `.env`: `GOOGLE_API_KEY`, `LANGFUSE_PUBLIC_KEY`, 
   `LANGFUSE_SECRET_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`
5. `python setup_db.py` — populate real stock data
6. `python qdrant_store.py` — create Qdrant collection + upload embeddings
7. Run backend: `uvicorn main:api --reload`
8. Run UI (separate terminal): `streamlit run chat_ui.py`

## Retrieval pipeline (backend Phase 2)

The backend package has its own slim runtime and offline ingestion scripts:

```bash
pip install -r backend/requirements.txt -r backend/requirements-ingest.txt

# Build PDF page images + chart assets (one-time, offline)
python backend/scripts/build_assets.py

# Refresh the stock CSV (or use the committed backend/data/stock_prices.csv)
python backend/scripts/refresh_stock_data.py

# Populate omnibrain_docs_v2 and omnibrain_charts_v2 (idempotent)
python backend/scripts/ingest.py --all
python backend/scripts/ingest.py --all --dry-run   # counts only
python backend/scripts/ingest.py --docs --recreate # rebuild a collection

# Verify the golden query set against live credentials
python backend/scripts/eval_retrieval.py
```

Point IDs are deterministic, so re-running ingestion overwrites the same
points instead of creating duplicates. Runtime code never imports PyMuPDF or
yfinance; those live in `backend/requirements-ingest.txt`.

## Deploy the API to Vercel

Vercel serves the FastAPI backend; the Streamlit UI remains a separate service.
The API exposes `GET /health` and `POST /ask`.

1. Import this repository into Vercel or run `npx vercel login` followed by
   `npx vercel --prod` from the project directory.
2. Add these environment variables to the Vercel project (Production and
   Preview as needed): `GOOGLE_API_KEY`, `LANGFUSE_PUBLIC_KEY`,
   `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`, `QDRANT_URL`, and
   `QDRANT_API_KEY`. Never commit `.env`.
3. Deploy, then check `/health` on the assigned domain. Send questions to
   `/ask` as JSON, for example `{"question":"What did United Airlines request from the SEC?"}`.

Embeddings run through the Gemini API, so the runtime needs outbound access
and the `EMBEDDING_MODEL`/`EMBEDDING_DIM` values must match the ingested
collection. Configure the Streamlit UI separately and point it at the
deployed API instead of localhost.

## Documentation
- `DEVLOG.md` — full engineering journal, decisions and debugging history
- `CONCEPTS.md` — file-by-file technical reference

## Notable engineering decisions
- Swapped Qdrant's native Python client for direct REST calls after its 
  `grpcio` dependency conflicted with Windows Application Control — 
  documented in `DEVLOG.md`.
- Built a NumPy-based vector store from scratch (`store.py`) before 
  integrating real Qdrant, to demonstrate understanding of the underlying 
  retrieval math, not just library usage.
- Sourced stock data from a real market API (yfinance) rather than the 
  PDF — historical prices aren't something a filing contains; this 
  mirrors how real systems separate document reasoning from structured 
  data querying.

## Safety baseline

The API applies a safety layer (spec: `.claude/specs/01-safety-baseline-spec.md`):

- **Fail-safe guardrail** — off-domain or ambiguous questions are refused;
  a guardrail error refuses rather than proceeding.
- **Read-only, SELECT-only SQL** — LLM-generated SQL runs on `stock_data.db`
  opened read-only (`PRAGMA query_only`), only single `SELECT`/`WITH`
  statements are allowed, and a progress-handler timeout bounds runtime.
- **Typed errors, no leakage** — failures return `{code, message, request_id}`
  with no tracebacks, raw SQL errors, or secrets.
- **Input caps + rate limiting** — question length is capped; requests are
  rate-limited per IP (HTTP 429 with `Retry-After`).
- **Restricted CORS** — allowlist via `ALLOWED_ORIGINS` (no wildcard in prod).
- **Structured audit logging** — one secret-free JSON line per request.
- **Fail-fast config** — startup fails clearly if required env keys are missing.

Safety/limits are configurable via env: `RATE_LIMIT_PER_MINUTE` (10),
`REQUEST_TIMEOUT_SECONDS` (120), `QUESTION_MAX_LENGTH` (2000),
`SQL_TIMEOUT_MS` (5000), `ALLOWED_ORIGINS`. See `.env.example`.

Run the safety tests with `pip install -r requirements-dev.txt && pytest`.
