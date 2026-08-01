from typing import TypedDict

class OmniBrainState(TypedDict):
    question: str          # the user's original question
    route: str              # which agent the supervisor chose: "search", "vision", "sql"
    retrieved_chunks: list  # results from the search agent
    answer: str              # final answer to return