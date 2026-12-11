"""Search node (safety baseline, Phase 0/1).

Queries Qdrant for relevant documents (placeholder for Phase 2/3).
In Phase 1, just acknowledges and passes through.
"""
from __future__ import annotations


def search_node(state: dict, services: object | None = None) -> dict:
    """Perform search via Qdrant vector store.

    Phase 1 behavior: sets a placeholder answer and keeps the route as 'search'.
    Full RAG pipeline (embedding → Qdrant → citation) is implemented in Phase 2/3.
    """
    question = state.get("question", "")

    # Placeholder: in a real implementation, this would:
    # 1. Generate embedding for the question
    # 2. Query Qdrant for relevant chunks
    # 3. Return citations with page numbers and scores
    # 4. Synthesize answer from retrieved context

    return {
        **state,
        "answer": f"Search results for '{question[:50]}...' would be returned here (Phase 2+).",
        "route": "search",
    }