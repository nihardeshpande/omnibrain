"""Grade node (safety baseline, Phase 0/1).

Grade/rewrite loop placeholder. In Phase 1, just passes through.
The full grade-rewrite cycle with LLM evaluation is Phase 3+.
"""
from __future__ import annotations


def grade_node(state: dict, services: object | None = None) -> dict:
    """Grade the current answer and decide if a rewrite is needed.

    Phase 1 behavior: always passes through without rewriting.
    MAX_RETRIES=2 is enforced by the graph's conditional edges,
    not by the grade node itself.
    """
    # In Phase 1, no grading/rewrite - just pass through
    return {
        **state,
        "iteration": state.get("iteration", 0) + 1,
    }