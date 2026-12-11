"""Meta route - app metadata (safety baseline, Phase 0/1).

GET /v1/meta — app metadata, routes, model info.
This is a shim that will be fully implemented in Phase 4.
"""
from fastapi import APIRouter

router = APIRouter(prefix="/v1", tags=["meta"])


@router.get("/meta", include_in_schema=False)
def meta():
    """App metadata endpoint."""
    return {
        "name": "OmniBrain",
        "version": "0.1.0",
        "description": "Agentic RAG system for United Airlines SEC filings and stock data",
        "routes": ["/health", "/ask", "/ask/stream"],
        "models": {
            "llm": "Gemini 1.5 Flash Lite",
            "embedding": "Google Gemini embeddings (768-dim)",
        },
    }