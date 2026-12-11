"""Rewrite node (safety baseline, Phase 0/1).

Rewrite placeholder. In Phase 1, just passes through without rewriting.
"""
from __future__ import annotations


def rewrite_node(state: dict, services: object | None = None) -> dict:
    """Rewrite the answer based on grade feedback.

    Phase 1 behavior: no-op - the graph's conditional edges
    (MAX_RETRIES=2) control the loop, not the rewrite logic.
    """
    # In Phase 1, no rewrite - just pass through
    return {
        **state,
    }