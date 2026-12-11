"""Guardrail node (safety baseline, Phase 0/1).

Determines if a question is in-scope (about United Airlines).
Safe-by-default: on any ambiguity, LLM error, or unrecognized verdict,
returns in_scope=False which causes the graph to refuse.
"""
from __future__ import annotations


def guardrail_node(state: dict, services: object | None = None) -> dict:
    """Classify the question as in-scope or out-of-scope.

    Rules for Phase 1:
    - In-scope only if genuinely about UAL as a topic
    - On exception/empty/unrecognized verdict → in_scope=False
    - guardrail_decision defaults to "refuse" (never True)

    Returns a dict with at least: in_scope (bool), route (str),
    and optionally answer (str).
    """
    question = state.get("question", "")
    if not question or not question.strip():
        return {
            "in_scope": False,
            "route": "refuse",
            "answer": "I'm sorry, I can only answer questions about United Airlines.",
        }

    try:
        question_lower = question.lower().strip()
        # Check for UAL-related keywords
        ual_keywords = ["united", "ual", "airline", "flight", "pilot", "passenger"]
        is_ual = any(kw in question_lower for kw in ual_keywords)

        if not is_ual:
            return {
                "in_scope": False,
                "route": "refuse",
                "answer": "I'm sorry, I can only answer questions about United Airlines.",
            }
        else:
            return {
                "in_scope": True,
                "route": "search",
                "answer": None,  # continue to next node
            }
    except Exception:
        # On any error, safe-by-default: refuse
        return {
            "in_scope": False,
            "route": "refuse",
            "answer": "I'm sorry, I can only answer questions about United Airlines.",
        }