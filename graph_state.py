from typing import TypedDict, Optional

class OmniBrainState(TypedDict):
    question: str            # the user's original question
    route: str                # which agent the supervisor chose: "search", "vision", "sql"
    retrieved_chunks: list    # results from the search agent
    answer: str                # final answer to return
    sql_query: Optional[str]  # the generated SQL, if sql route was used
    image_used: Optional[str] # which chart image was referenced, if vision route was used
    search_query: Optional[str]     #  current search query (may differ from original question after rewrite)
    is_relevant: Optional[bool]     #  grader's verdict
    retry_count: int                # how many retrieval attempts made so far
    in_scope: Optional[bool]
    source_pages: Optional[list]
    error_code: Optional[str]  # typed safety error, e.g. "SQL_REJECTED"