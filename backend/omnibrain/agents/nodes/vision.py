"""Vision node (safety baseline, Phase 0/1).

Handles chart/question queries with hard-coded bundled chart pages.
In Phase 0, vision always uses the same bundled page (page_1.png).
Retrieval-based page selection is Phase 2/3.
"""
from __future__ import annotations


def vision_node(state: dict, services: object | None = None) -> dict:
    """Handle vision/chart queries with bundled chart pages.

    Phase 1 behavior:
    - Always uses the same bundled chart page (page_1.png)
    - Sends the page caption + image to the LLM for analysis
    - Retrieval-based page selection is implemented in Phase 2/3 per mainplan.md

    Returns a dict with at least: answer (str), image_used (str),
    route (str).
    """
    # In Phase 1, use the first bundled chart page
    # In production, this will be replaced by retrieval-based selection in Phase 2/3
    image_used = "sec_page_1.png"

    # Placeholder answer - in Phase 2/3, this will use multi-modal LLM
    # to analyze the actual chart image
    answer = (
        "The fleet composition chart shows United Airlines' aircraft "
        "fleet over time. (Visual analysis available in Phase 2+ with "
        "retrieval-based page selection.)"
    )

    return {
        "answer": answer,
        "image_used": image_used,
        "route": "vision",
    }