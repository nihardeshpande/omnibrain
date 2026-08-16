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
- **sentence-transformers** — local, free text embeddings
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