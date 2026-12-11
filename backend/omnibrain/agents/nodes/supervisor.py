"""Supervisor node (safety baseline, Phase 0/1).

Routes the request to the appropriate agent based on the guardrail verdict
and question type.
"""
from __future__ import annotations


def supervisor_node(state: dict, services: object | None = None) -> dict:
    """Route the request to the appropriate agent.

    Phase 1 routing logic:
    - If not in_scope → refuse
    - If stock/price question → sql
    - Otherwise → search
    """
    route = state.get("route", "")
    in_scope = state.get("in_scope", False)

    if not in_scope:
        return {
            **state,
            "route": "refuse",
        }

    question = state.get("question", "").lower()

    # Check if this is a stock/price query
    stock_keywords = ["stock", "price", "close", "volume", "ticker"]
    if any(kw in question for kw in stock_keywords):
        return {
            **state,
            "route": "sql",
        }

    return {
        **state,
        "route": "search",
    }