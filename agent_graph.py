import os
from dotenv import load_dotenv
from langgraph.graph import StateGraph, END
from langchain_google_genai import ChatGoogleGenerativeAI
from graph_state import OmniBrainState
#from store import search
from qdrant_store import search
from sql_guard import SQLRejectedError, connect_readonly, validate_select_only
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type
from google.genai.errors import ClientError

# Safety: hard limit on how long a generated SQL query may run (milliseconds).
SQL_TIMEOUT_MS = int(os.getenv("SQL_TIMEOUT_MS", "5000"))


def is_rate_limit_error(exception):
    return isinstance(exception, ClientError) and "RESOURCE_EXHAUSTED" in str(exception)

@retry(
    wait = wait_exponential(multiplier=1, min=15, max=60),
    stop = stop_after_attempt(4),
    retry= retry_if_exception_type(ClientError)
)

def safe_generate_content(client, **kwargs):
    return client.models.generate_content(**kwargs)


load_dotenv()

from langfuse import get_client, observe
from langfuse.langchain import CallbackHandler

langfuse = get_client()
langfuse_handler = CallbackHandler()


llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key=os.getenv("GOOGLE_API_KEY"))
from google import genai
client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))

def extract_text(response) -> str:
    """Handles both old-style (string) and new-style (list of blocks) LLM responses."""
    content = response.content
    if isinstance(content, str):
        return content
    elif isinstance(content, list):
        # Newer LangChain versions return a list of content blocks
        texts = [block.get("text", "") for block in content if isinstance(block, dict)]
        return "".join(texts)
    return str(content)


# --- Node 0: Guardrail (Topical check, runs Before the supervisor) ---
def guardrail_node(state: OmniBrainState)-> dict:
    question= state["question"]

    guard_prompt = f"""You are a scope-checking filter for a financial assistant 
focused on United Airlines (UAL).

This assistant is in scope for ANY question genuinely about United Airlines as 
a company or business — its filings, financials, stock, operations, safety, 
business metrics, etc. — even if the specific answer isn't available in the 
assistant's current data. Being unable to find an answer is NOT the same as 
being out of scope.

This assistant is OUT of scope only for questions that have nothing to do with 
United Airlines at all — general knowledge questions, creative writing 
requests, questions about other companies, or unrelated topics.

Question: {question}

Is this question about United Airlines as a topic (regardless of whether the 
specific data is available)? Reply with ONLY one word: "yes" or "no".

Your answer (one word only):"""
    try:
        response = llm.invoke(guard_prompt, config={"callbacks": [langfuse_handler]})
        verdict = extract_text(response)
    except Exception as exc:
        # Safe-by-default: if scope can't be determined, refuse.
        print(f"[Guardrail] Classification failed, refusing by default: {exc}")
        return {"in_scope": False}

    tokens = verdict.strip().lower().replace(".", " ").split()
    in_scope = bool(tokens) and tokens[0] == "yes"

    print(f"[Guardrail] In scope: {in_scope}")
    return {"in_scope" : in_scope}

def guardrail_decision(state: OmniBrainState)->str :
    # Fail safe: only an explicit True proceeds; anything else refuses.
    return "proceed" if state.get("in_scope") is True else "refuse"

def refuse_node(state: OmniBrainState)->dict:
    return {
        "answer": "I'm only able to answer questions about United Airlines' "
        "SEC filings, stock price data, or business metrics from their investor presentation. "
        "That question is outside my scope.",
        "route": "refuse"
    }


# --- Node 1: Supervisor decides the route ---
def supervisor_node(state: OmniBrainState) -> dict:
    question = state["question"]

    prompt = f"""You are a routing supervisor for a document analysis system. 
Route the user's question to exactly ONE of these three agents, based on 
what data each agent can actually access:

- "search": has access to the TEXT of an SEC filing about United Airlines 
  requesting confidential treatment. Use for questions about filings, 
  legal/regulatory content, or general document text.

- "sql": has access to a DATABASE of UAL's real historical daily stock 
  prices (date, close_price, volume) from the last 6 months. Use ONLY for 
  questions about stock price, trading volume, or trading dates.

- "vision": has access to CHART IMAGES from a United Airlines investor 
  presentation, showing business metrics like booking trends, seat counts, 
  capacity, fleet composition. Use for any question about business metrics, 
  seat counts, fleet numbers, or anything that sounds like it's describing 
  a chart or graph, even without the word "chart" in the question.

Reply with ONLY one word: search, sql, or vision.

Question: {question}

Your answer (one word only):"""

    response = llm.invoke(prompt, config={"callbacks": [langfuse_handler]})
    route = extract_text(response).strip().lower()

    print(f"[Supervisor] Routed to : {route}")
    return {"route": route}


# --- Node 2: Search agent (our existing retrieval) ---
def search_node(state: OmniBrainState) -> dict:
    question = state["question"]
    search_query = state.get("search_query", question)
    results = search(search_query, top_k=3)
    chunks = [text for text, score, page_num in results]
    source_pages = sorted(set(page_num for text, score, page_num in results))

    context = "\n\n".join(chunks)
    prompt = f"""Answer the question using ONLY the context below. Be concise.
    
    Context: {context}

    Question: {question}
    Answer:"""

    response = llm.invoke(prompt, config={"callbacks": [langfuse_handler]})
    return {"retrieved_chunks": chunks, "answer": extract_text(response), "search_query": search_query, "source_pages": source_pages}


# --- Node: Grader (Judges retrieval quality) ---
def grade_node(state: OmniBrainState)->dict:
    question = state["question"]
    chunks = state["retrieved_chunks"]

    context = "\n\n".join(chunks)
    grade_prompt = f"""You are  a strict grader. Given a question and retrieved context
    , decide if the context actually contains information that answers the question.
    
    Question: {question}
    
    Retrieved context: {context}

    Reply with ONLY one word: "Yes" if the context is relevant and sufficient to answer the question
    , Or "No" if it is not relevant or insufficient.

    Your answer (one word only):
    """

    response= llm.invoke(grade_prompt, config={"callbacks": [langfuse_handler]})
    verdict = extract_text(response).strip().lower()
    is_relevant = "yes" in verdict

    print(f"[Grader] Relevant: {is_relevant}")
    return {"is_relevant": is_relevant}


# --- Node: Query Rewriter ---
def rewrite_query_node(state: OmniBrainState)-> dict:
    question = state["question"]
    current_query = state.get("search_query", question)
    retry_count = state.get("retry_count",0)

    rewrite_prompt = f""" The following search query did not retrieve relevant results
    for this question. Rewrite this question. Rewrite the search query to be more 
    effective - try different phrasing, more specific keywords, or a different angle.
    
    Original question: {question}
    Previous search query: {current_query}
    Reply wiht ONLY the new search query, nothing else.
    
    New search query: 
    """

    response = llm.invoke(rewrite_prompt, config={"callbacks": [langfuse_handler]})
    new_query = extract_text(response).strip()

    print(f"[Rewriter] New query: {new_query}")
    return {"search_query": new_query, "retry_count": retry_count + 1} 





# --- Node 3: SQL agent ---
import sqlite3
from pathlib import Path
def sql_node(state: OmniBrainState) -> dict:
    question = state["question"]

    schema = """
Table: stock_prices
Columns: 
- date (TEXT, format YYYY-MM-DD)
- ticker (TEXT)
- close_price (REAL)
- volume (INTEGER)
"""

    sql_prompt = f""""You are a SQL expert. Given this schema: 
    {schema}
    Write a single SQLite query to answer this qestion
    Reply with ONLY the raw SQL query, no explanations no markdown formatting.
    Question: {question}
    SQL Query:"""

    response = llm.invoke(sql_prompt, config={"callbacks": [langfuse_handler]})
    sql_query = extract_text(response).strip()

    #clean up in case the LLM wraps it in markdown code fences anyway
    sql_query = sql_query.replace("```sql", "").replace("```", "").strip()

    print(f"[SQL Agent] Generated SQL Query: {sql_query}")

    # Safety: validate SELECT-only, open read-only, and bound runtime.
    db_path = Path(__file__).resolve().parent / "stock_data.db"
    try:
        safe_sql = validate_select_only(sql_query)
        conn = connect_readonly(db_path, SQL_TIMEOUT_MS)
        try:
            cursor = conn.cursor()
            cursor.execute(safe_sql)
            rows = cursor.fetchall()
            col_names = [description[0] for description in cursor.description] if cursor.description else []
            print(f"[SQL Agent] Raw rows: {rows}")   # <-- add this line
            print(f"[SQL Agent] Columns: {col_names}")  # <-- add this line
        finally:
            conn.close()
    except (SQLRejectedError, sqlite3.Error) as e:
        # Never surface the raw error to the user; log it server-side only.
        print(f"[SQL Agent] Query rejected or failed: {e}")
        return {
            "answer": "I couldn't answer that from the stock database. This question "
                      "might be about a different data source (e.g., a chart or document).",
            "sql_query": sql_query,
            "error_code": "SQL_REJECTED",
        }

    # turn the raw rows into a readable answer
    result_text = f"columns: {col_names}\nRows: {rows}"

    answer_prompt = f"""given the SQL query result, answer the user's question in plain English.
    Question: {question}
    Query Result: {result_text}
    Answer:"""

    response = llm.invoke(answer_prompt, config={"callbacks": [langfuse_handler]})
    return {"answer": extract_text(response), "sql_query": sql_query}


# --- Node 4: Vision agent (chart reading) ---
def vision_node(state: OmniBrainState) -> dict:
    question = state["question"]

    #for now, hardcode which page to look at -we'll make this smarter later
    image_path = Path(__file__).resolve().parent / "page_8.png"

    with open(image_path, "rb")as f:
        image_bytes = f.read()

    from google.genai import types

    prompt = f"""Look at this chart image and answer the question using ONLY 
    what's visible in the image. Be plrecise with any numbers.
    
    Question: {question}
    Answer:"""

    with langfuse.start_as_current_observation(as_type="generation", name="vision_agent_call", model="gemini-3.5-flash-lite") as span:
        response = safe_generate_content(
            client,
            model = "models/gemini-3.5-flash-lite",
            contents = [
                types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                prompt
            ]
        )
        span.update(input=prompt, output=response.text)

    return {"answer": response.text, "image_used": image_path.name}



# --- Routing logic: where does the supervisor send traffic? ---
def route_decision(state: OmniBrainState) -> str:
    route = state["route"]
    if route == "search":
        return "search_node"
    elif route == "vision":
        return "vision_node"  # placeholder until vision agent exists
    elif route == "sql":
        return "sql_node"  # placeholder until sql agent exists
    else:
        return "search_node"

# --- Routing logic: after grading, what next? ---
MAX_RETRIES = 2
def grading_decision(state: OmniBrainState) -> str:
    is_relevant = state.get("is_relevant", False)
    retry_count = state.get("retry_count", 0)

    if is_relevant:
        return "end"
    elif retry_count < MAX_RETRIES:
        return "retry"
    else:
        return "end" #give up after MAX_RETRIES, answer with what we have

# --- Build the graph ---
graph = StateGraph(OmniBrainState)

graph.add_node("guardrail_node", guardrail_node)
graph.add_node("refuse_node", refuse_node)
graph.add_node("supervisor", supervisor_node)
graph.add_node("search_node", search_node)
graph.add_node("grade_node", grade_node)
graph.add_node("rewrite_query_node", rewrite_query_node)
graph.add_node("sql_node", sql_node)
graph.add_node("vision_node", vision_node)

graph.set_entry_point("guardrail_node")

graph.add_conditional_edges(
    "guardrail_node",
    guardrail_decision,
    {
        "proceed": "supervisor",
        "refuse": "refuse_node",
    }
)
graph.add_edge("refuse_node", END)

graph.add_conditional_edges(
    "supervisor",
    route_decision,
    {
        "search_node": "search_node",
        "vision_node": "vision_node",
        "sql_node": "sql_node",
    }
)

# After search, go grade the results (instead of straight to END)
graph.add_edge("search_node","grade_node")

# After grading, either finish or loop back through the rewriter
graph.add_conditional_edges(
    "grade_node",
    grading_decision,
    {
        "end": END,
        "retry": "rewrite_query_node",
    }
)

# After rewriting the query, Loop back to search again
graph.add_edge("rewrite_query_node", "search_node")

graph.add_edge("sql_node", END)
graph.add_edge("vision_node", END)
app = graph.compile()


##test block
@observe()
def ask_omnibrain(question: str)-> dict:
    return app.invoke({"question": question})

if __name__ == "__main__":
    questions = [
        "What did United Airlines request from the SEC?",
    ]
    
    for q in questions:
        print(f"\n{'='*60}\nQUESTION: {q}\n{'='*60}")
        result = ask_omnibrain(q)
        print(f"\nFINAL ANSWER: {result['answer']}")
        print(f"SOURCE PAGES: {result.get('source_pages')}")

    langfuse.flush()
