# OmniBrain — Agentic Multi-Modal RAG Orchestrator

An agentic RAG system that reasons over complex, multi-modal documents 
(text, tables, charts) using a LangGraph supervisor that routes queries 
to specialized agents: vector search, vision (chart reading), and SQL.

## Status
🚧 In active development — Week 1: Multi-modal ingestion pipeline

## Tech Stack
- LangGraph (agent orchestration)
- Google Gemini (LLM + vision reasoning)
- Qdrant / FAISS (vector search)
- FastAPI + Streamlit (backend + UI)

## Setup
1. `python -m venv venv`
2. `venv\Scripts\activate`
3. `pip install -r requirements.txt`
4. Add your `GOOGLE_API_KEY` to a `.env` file