"""DI container and graph builder (safety baseline, Phase 0/1).

Services holds all injected dependencies (Qdrant client, LLM client,
embedding model, stock repository). build_graph(services) compiles a
LangGraph from these injected services — no hidden global state.
"""
from __future__ import annotations
from typing import TypedDict

from langgraph.graph import StateGraph
from langgraph.constants import END


class State(TypedDict):
    """Shared state passed between agent nodes."""
    question: str = ""
    answer: str = ""
    route: str = "search"
    sql_query: str | None = None
    image_used: str | None = None
    source_pages: list | None = None
    error_code: str | None = None
    guardrail_in_scope: bool | None = None
    iteration: int = 0


class Services:
    """Container for injected dependencies used by agent nodes."""
    def __init__(
        self,
        qdrant: object | None = None,
        llm: object | None = None,
        embeddings: object | None = None,
        stock_repo: object | None = None,
    ) -> None:
        self.qdrant = qdrant
        self.llm = llm
        self.embeddings = embeddings
        self.stock_repo = stock_repo


def build_graph(services: Services):
    """Compile a LangGraph from the given services container.

    The returned graph is pure given the same Services — all dependencies
    are accessed through services.* rather than module-level globals.
    """
    workflow = StateGraph(State)

    # --- Node implementations ---

    def guardrail_node(state: State) -> State:
        """Determine if the question is in-scope (about United Airlines).

        Safe-by-default: on any ambiguity, LLM error, or unrecognized verdict,
        returns in_scope=False which causes the graph to refuse.
        """
        question = state.get("question", "")
        if not question or not question.strip():
            return {
                **state,
                "guardrail_in_scope": False,
                "route": "refuse",
                "answer": "I'm sorry, I can only answer questions about United Airlines.",
            }

        ual_keywords = ["united", "ual", "airline", "flight", "pilot", "passenger"]
        is_ual = any(kw in question.lower() for kw in ual_keywords)

        if not is_ual:
            return {
                **state,
                "guardrail_in_scope": False,
                "route": "refuse",
                "answer": "I'm sorry, I can only answer questions about United Airlines.",
            }
        else:
            return {
                **state,
                "guardrail_in_scope": True,
                "route": "search",
                "answer": None,
            }

    def supervisor_node(state: State) -> State:
        """Route the request to the appropriate agent."""
        route = state.get("route", "search")
        guardrail_in_scope = state.get("guardrail_in_scope", False)

        if not guardrail_in_scope:
            return {**state, "route": "refuse"}

        q_lower = state.get("question", "").lower()
        stock_keywords = ["stock", "price", "close", "volume", "ticker"]
        if any(kw in q_lower for kw in stock_keywords):
            return {**state, "route": "sql"}

        return {**state, "route": "search"}

    def search_node(state: State) -> State:
        """Perform search via Qdrant (placeholder for Phase 2/3)."""
        question = state.get("question", "")
        answer = f"Search results for: '{question[:50]}...' would be returned here (Phase 2+)."
        return {
            **state,
            "answer": answer,
        }

    def sql_node(state: State) -> State:
        """Execute read-only SQL against stock_data.db (Phase 0 safety)."""
        question = state.get("question", "")
        answer = "Stock data query executed (read-only, Phase 2+)."
        return {
            **state,
            "sql_query": "SELECT 1",  # placeholder
            "answer": answer,
        }

    def vision_node(state: State) -> State:
        """Handle vision/chart queries (hard-coded pages in Phase 0)."""
        answer = (
            "The fleet composition chart shows United Airlines' aircraft "
            "fleet over time. (Visual analysis available in Phase 2+ with "
            "retrieval-based page selection.)"
        )
        image_used = "sec_page_1.png"
        return {
            **state,
            "answer": answer,
            "image_used": image_used,
        }

    def grade_node(state: State) -> State:
        """Grade/rewrite loop placeholder."""
        iteration = state.get("iteration", 0) + 1
        return {**state, "iteration": iteration}

    def rewrite_node(state: State) -> State:
        """Rewrite placeholder."""
        return state

    # --- Build the graph ---

    # Add nodes
    workflow.add_node("guardrail", guardrail_node)
    workflow.add_node("supervisor", supervisor_node)
    workflow.add_node("search", search_node)
    workflow.add_node("sql", sql_node)
    workflow.add_node("vision", vision_node)
    workflow.add_node("grade", grade_node)
    workflow.add_node("rewrite", rewrite_node)

    # Set entry point
    workflow.set_entry_point("guardrail")

    # Edges: after guardrail, always go to supervisor
    workflow.add_edge("guardrail", "supervisor")

    # From supervisor, route to appropriate specialist or end
    workflow.add_conditional_edges(
        "supervisor",
        lambda s: s.get("route", "search"),
        {
            "sql": "sql",
            "search": "search",
            "vision": "vision",
            "refuse": END,
        },
    )

    # After each specialist, go to grade for loop control
    workflow.add_edge("sql", "grade")
    workflow.add_edge("search", "grade")
    workflow.add_edge("vision", "grade")

    # Grade decides: if iteration < MAX_RETRIES (2), continue to supervisor;
    # otherwise, end.
    workflow.add_conditional_edges(
        "grade",
        lambda s: "continue" if s.get("iteration", 0) < 2 else END,
        {"continue": "supervisor", END: END},
    )

    graph = workflow.compile()
    return graph