---
name: omnibus-brain-production-restructure
description: Production-grade restructure plan for OmniBrain agentic RAG system
metadata:
  type: project
---

# OmniBrain — Production Restructuring Plan (v1.0)

## Goal
Transform the current flat-scripts project into a production-ready, portfolio-grade system with a Next.js + TypeScript frontend, a typed Python backend package with DI and SSE streaming, all deployable on Vercel free tier.

## Non-Goals
- User accounts, authentication, or per-user persistence
- Full PostgreSQL or managed vector store
- Paid-tier hosting or external embedding APIs
- Real-time chart selection (vision agent uses bundled chart pages)

## Architecture Overview
- **Backend:** Python 3.12 FastAPI on Vercel Functions (slim runtime, no torch/sentence-transformers)
- **Frontend:** Next.js 16 App Router on Vercel (TypeScript, Tailwind, real SSE)
- **Vector store:** Qdrant Cloud REST API (inference endpoint)
- **Embeddings:** Gemini embeddings (same key as LLM), 768-dim
- **LLM:** Gemini 1.5 Flash Lite (text + vision)
- **SQL:** In-memory SQLite from bundled CSV; read-only + SELECT-only + timeout
- **Citations:** PDF page images + chart thumbnails, served from static frontend paths
- **Tracing:** Langfuse (automatic LangChain + manual generation spans)
- **Deployment:** Two Vercel projects — `backend/` and `frontend/` — each with `.vercelignore`

## Key Contracts

### HTTP API (v1)
| Method | Path | Purpose |
|---|---|---|
| GET | `/healthz` | Liveness check |
| GET | `/readyz` | Readiness check (config + Qdrant) |
| GET | `/v1/meta` | App metadata, routes, model info |
| POST | `/v1/ask` | Synchronous JSON answer |
| POST | `/v1/ask/stream` | SSE stream (`text/event-stream`) |

Events: `stage` → `route` → `token*` → `citation?` → `usage?` → `done` / `error`

### Environment Variables
- `GOOGLE_API_KEY` (required)
- `QDRANT_URL`, `QDRANT_API_KEY` (required)
- `QDRANT_DOCS_COLLECTION` (default: `omnibrain_docs_v2`)
- `QDRANT_CHARTS_COLLECTION` (default: `omnibrain_charts_v2`)
- `EMBEDDING_MODEL`, `EMBEDDING_DIM` (verify with `list_models.py`)
- `LLM_MODEL`, `VISION_MODEL`
- `LANGFUSE_*` (optional — tracing disabled if absent)
- `ALLOWED_ORIGINS` (production, comma-separated)
- `APP_ENV`, `LOG_LEVEL`
- `RATE_LIMIT_PER_MINUTE` (default 10)
- `REQUEST_TIMEOUT_SECONDS` (default 120)

### SSE Events
```
stage    {"stage":"guardrail","status":"running"}
stage    {"stage":"guardrail","status":"done","latency_ms":420}
route    {"route":"search"}
token    {"text":"United"}
citation {"kind":"doc","document":"sec-filing","page":3,"image_url":"/citations/sec/page-3.png","score":0.82}
usage    {"input_tokens":123,"output_tokens":45}
done     {...AnswerPayload}
error    {"code":"UPSTREAM_QUOTA","message":"...","request_id":"...","retry_after":60}
:ping     (heartbeat comment every 15s)
```

### Data Flow
1. User types question → SSE `/v1/ask/stream`
2. Frontend displays tokens as they arrive
3. Backend LangGraph: guardrail → supervisor → agent (search/sql/vision)
4. Each node emits `stage` event
5. Search agent queries Qdrant, returns citations with page URLs
6. SQL agent executes read-only SELECT against in-memory SQLite from CSV
7. Vision agent sends selected chart PNG + caption to Gemini, returns chart text
8. Grade/rewrite loop if needed, bounded by `MAX_RETRIES=2`
9. Final `done` event carries `AnswerPayload` with answer, route, citations

## Repository Structure (Target)
```
OmniBrain/
├─ .claude/
│  ├─ CLAUDE.md
│  └─ specs/mainplan.md          # this file
├─ backend/
│  ├─ main.py                    # app = create_app()
│  ├─ omnibrain/
│  │  ├─ config.py               # pydantic-settings, fail-fast validation
│  │  ├─ telemetry.py            # logging, request IDs, Langfuse init
│  │  ├─ api/
│  │  │  ├─ app.py
│  │  │  ├─ schemas.py
│  │  │  ├─ errors.py
│  │  │  ├─ middleware.py
│  │  │  ├─ sse.py
│  │  │  └─ routes/{health.py,ask.py,meta.py}
│  │  ├─ agents/
│  │  │  ├─ state.py
│  │  │  ├─ services.py
│  │  │  ├─ graph.py
│  │  │  ├─ routing.py
│  │  │  ├─ prompts.py
│  │  │  └─ nodes/{guardrail,supervisor,search,grade,rewrite,sql,vision}.py
│  │  ├─ llm/{gemini.py,embeddings.py,retry.py}
│  │  ├─ retrieval/{qdrant.py,models.py,indexer.py,chart_index.py}
│  │  └─ data/stock_repository.py
│  ├─ data/
│  │  ├─ source/{sec-filing.pdf,investor-deck.pdf}
│  │  ├─ stock_prices.csv
│  │  └─ charts/page-*.png
│  ├─ scripts/{ingest.py,build_assets.py,refresh_stock_data.py,export_openapi.py}
│  ├─ tests/{unit,api,agents}/
│  ├─ pyproject.toml
│  ├─ requirements.txt           # runtime-only, pinned
│  ├─ Dockerfile
│  ├─ vercel.json
│  └─ .vercelignore
├─ frontend/
│  ├─ app/{layout.tsx,page.tsx,globals.css}
│  ├─ components/{ChatShell,MessageList,MessageBubble,Composer,TraceTimeline,
│  │              RouteBadge,EvidenceDrawer,CitationCard,SqlCard,ChartCard,EmptyState}.tsx
│  ├─ lib/{api.ts,sse.ts,types.ts}
│  ├─ public/citations/{sec/page-*.png,charts/page-*.png}
│  ├─ package.json / next.config.ts / tailwind.config.ts
│  ├─ vercel.json
│  └─ .vercelignore
├─ legacy/{numpy_store.py,diagnostics/*}
├─ .github/workflows/{ci.yml,refresh-data.yml}
├─ .env.example
├─ .editorconfig
├─ README.md
└─ .gitignore
```

## Phased Task Checklist (Acceptance Criteria)

### Phase 0 — Safety, baseline, spec
- [ ] `.claude/specs/mainplan.md` exists and matches this spec
- [ ] `.gitignore` updated; `.env.example` added; `.editorconfig` added
- [ ] Stray `C:OmniBrain.streamlit` removed; reports/PDFs moved to `docs/`
- [ ] Branch `restructure/production-v1` created; no breaking commits yet
- [ ] Current app still imports and runs (baseline verified)

### Phase 1 — Backend skeleton, config, DI (behavior-preserving)
- [ ] `backend/` package created; thin `backend/main.py`
- [ ] `config.py`, `telemetry.py`, `errors.py`, `schemas.py` exist
- [ ] Prompts/nodes moved into `omnibrain/agents/`; `Services` + `build_graph(services)`
- [ ] Temporary compatibility shim for old `/ask` contract
- [ ] `ruff`/`mypy` clean; graph compiles; fake-service tests pass; old `/ask` works

### Phase 2 — Embeddings, retrieval, ingestion
- [ ] Gemini embeddings + Qdrant REST client (retries, timeouts)
- [ ] `scripts/build_assets.py` and `scripts/ingest.py` exist; `_v2` collections populated
- [ ] Chart captions embedded into `omnibrain_charts_v2`
- [ ] `StockRepository` (CSV → in-memory SQLite); `refresh_stock_data.py`
- [ ] `sentence-transformers`/`torch` removed from runtime `requirements.txt`
- [ ] 5 known queries match old top chunks/pages; ingestion idempotent

### Phase 3 — Real streaming and graph hardening
- [ ] Async graph, `astream_events`, SSE encoder with stage/token/citation/done events
- [ ] Heartbeat `: ping` every 15s; disconnect handling
- [ ] Uniform retry/timeouts, structured output parsing with enums
- [ ] SQL read-only + authorizer + SELECT-only validator + progress-handler timeout
- [ ] Quota errors map to `UPSTREAM_QUOTA`; invalid route → `search`

### Phase 4 — API productionization
- [ ] `/v1` routes: health/ready/meta, CORS, rate limiting, request IDs
- [ ] Exception handlers map to typed error codes; no stack traces leaked
- [ ] OpenAPI export; CI verifies it is current
- [ ] API test suite green (httpx/TestClient)

### Phase 5 — Next.js frontend
- [ ] `frontend/` scaffolded (Next.js 16 TS, Tailwind, design system)
- [ ] SSE client; chat state; trace timeline; evidence rail/drawer
- [ ] Citation/SQL/chart cards; responsive; accessibility (AA contrast, reduced-motion)
- [ ] No raw HTML injection; no file-upload control
- [ ] `npm run build`, lint, typecheck, Vitest all pass
- [ ] Manual checks: all four routes render correctly; mobile layout; keyboard walkthrough

### Phase 6 — Deployment and CI
- [ ] Two Vercel projects: `backend/` and `frontend/` with their `.vercelignore`
- [ ] CORS allowlist: exact prod origin + `localhost:3000`
- [ ] Env vars: `NEXT_PUBLIC_API_BASE_URL` points at backend prod domain
- [ ] `ci.yml` (Python 3.12: ruff/mypo/pytest; Node 22/24: lint/typecheck/vitest/build)
- [ ] `refresh-data.yml` (nightly cron; refresh CSV; Vercel redeploy if changed)
- [ ] Preview and production smoke tests green; `/readyz` green

### Phase 7 — Cleanup and documentation
- [ ] `store.py`, diagnostics moved to `legacy/`; Streamlit frontend removed after UI verified
- [ ] Root assets cleaned: no PDFs/PNGs at repo root except `docs/`
- [ ] `README.md`, `docs/architecture.md`, `docs/CONCEPTS.md`, `docs/DEVLOG.md` updated
- [ ] No unused runtime dependencies; ruff/mypy/CI clean
- [ ] README documents local dev, ingestion, data refresh, deployment, rollback

## Definition of Done
- [ ] Backend is a typed package with fail-fast config and injected services
- [ ] Runtime has no local ML/Streamlit/Qdrant-client/PyMuPDF dependencies
- [ ] Real SSE streaming: stage → route → tokens → citations → done
- [ ] Chart page selection is retrieval-based, not hard-coded
- [ ] SQL is read-only, SELECT-only, and timeout-bounded
- [ ] API is versioned, CORS-restricted, rate-limited, returns typed errors
- [ ] Next.js UI is responsive, accessible, and renders all citations
- [ ] Backend/frontend tests, lint, type-check, and CI all green
- [ ] Both Vercel projects deploy from documented setup; `/readyz` green
- [ ] No secrets in the repo; `.env.example` complete
- [ ] README documents all phases from scratch

## Risks & Mitigations
| Risk | Mitigation |
|---|---|
| Gemini free-tier quota | Batch ingestion; cache per instance; verify model/dimension |
| Vercel cold start / bundle size | Remove torch; lazy clients; measure cold start; keep only CSV+PNGs in includeFiles |
| Qdrant free-tier limits | Small corpus; batched upserts; `--recreate` script; document limits |
| LangGraph/Next.js API drift | Pin versions; verify against installed package docs |
| Serverless FS ephemeral | In-memory SQLite from CSV; no writes; assets bundled or frontend-static |
| LLM non-determinism breaks tests | Inject fake services; assert structure/routing, not exact prose |
| SSE buffering on Vercel | `text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no` |
| Prompt injection via questions | Input caps; guardrail; grounded prompts; no tool expansion beyond SQL/vision |
| Hobby plan non-commercial | Document explicitly; this is a portfolio deployment |
| `settings.local.json` token leak | Gitignore + rotate token if shared/committed |

## Decision Log
- Frontend: Next.js + TypeScript (App Router) — strongest portfolio signal; real SSE streaming
- Backend host: Vercel Functions — matches user's free-tier constraint; requires hosted embeddings
- Scope: Portfolio-grade — tests, lint/type-check, CI, Docker for local parity, structured logging
- Cost: Free tier only — no paid hosting, no managed Postgres, no external embedding APIs
