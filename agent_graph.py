import os
from dotenv import load_dotenv
from langgraph.graph import StateGraph, END
from langchain_google_genai import ChatGoogleGenerativeAI
from graph_state import OmniBrainState
from store import search

load_dotenv()

llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash", google_api_key=os.getenv("GOOGLE_API_KEY"))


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


# --- Node 1: Supervisor decides the route ---
def supervisor_node(state: OmniBrainState) -> dict:
    question = state["question"]

    prompt = f"""You are a routing supervisor. Given the user's question, decide which agent should handle it.
    Reply ONLY with one word: 
    -"search" if it's a general question answerable from the document text
    -"vision" if it requires reading a chart or an image
    -"sql" if it requires querying structured/numeric data 

    Question: {question}

    Your answer (one word only):    
"""

    response = llm.invoke(prompt)
    route = extract_text(response).strip().lower()

    print(f"[Supervisor] Routed to : {route}")
    return {"route": route}


# --- Node 2: Search agent (our existing retrieval) ---
def search_node(state: OmniBrainState) -> dict:
    question = state["question"]
    results = search(question, top_k=3)
    chunks = [text for text, score in results]

    context = "\n\n".join(chunks)
    prompt = f"""Answer the question using ONLY the context below. Be concise.
    
    Context: {context}

    Question: {question}
    Answer:"""

    response = llm.invoke(prompt)
    return {"retrieved_chunks": chunks, "answer": extract_text(response)}




# --- Node 3: SQL agent ---
import sqlite3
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

    response = llm.invoke(sql_prompt)
    sql_query = extract_text(response).strip()

    #clean up in case the LLM wraps it in markdown code fences anyway
    sql_query = sql_query.replace("```sql", "").replace("```", "").strip()

    print(f"[SQL Agent] Generated SQL Query: {sql_query}")

    # Execute the SQL query against the SQLite database
    conn = sqlite3.connect("stock_data.db")
    cursor = conn.cursor()
    try:
        cursor.execute(sql_query)
        rows = cursor.fetchall()
        col_names = [description[0] for description in cursor.description]
        print(f"[SQL Agent] Raw rows: {rows}")   # <-- add this line
        print(f"[SQL Agent] Columns: {col_names}")  # <-- add this line 
    except Exception as e:
        conn.close()
        return {"answer": f"SQL execution failed: {e}"}
    conn.close()

    # turn the raw rows into a readable answer
    result_text = f"columns: {col_names}\nRows: {rows}"

    answer_prompt = f"""given the SQL query result, answer the user's question in plain English.
    Question: {question}
    Query Result: {result_text}
    Answer:"""

    response = llm.invoke(answer_prompt)
    return {"answer": extract_text(response)}


# --- Routing logic: where does the supervisor send traffic? ---
def route_decision(state: OmniBrainState) -> str:
    route = state["route"]
    if route == "search":
        return "search_node"
    elif route == "vision":
        return "search_node"  # placeholder until vision agent exists
    elif route == "sql":
        return "sql_node"  # placeholder until sql agent exists
    else:
        return "search_node"


# --- Build the graph ---
graph = StateGraph(OmniBrainState)

graph.add_node("supervisor", supervisor_node)
graph.add_node("search_node", search_node)
graph.add_node("sql_node", sql_node)
#graph.add_node("sql_node", END)

graph.set_entry_point("supervisor")
graph.add_conditional_edges(
    "supervisor",
    route_decision,
    {
        "search_node": "search_node",
        # "vision_node": "vision_node",
        "sql_node": "sql_node",
    }
)
graph.add_edge("search_node", END)
graph.add_edge("sql_node", END)
app = graph.compile()



if __name__ == "__main__":
    questions = [
        "what did UAL request from the SEC?",
        "what was UAL's closing stock price on the most recent trading day in the data?"
    ]

    for q in questions:
        print(f"\n{'='*60}\nQUESTION: {q}\n{'='*60}")
        result = app.invoke({"question": q})
        print(f"\nFINAL ANSWER: {result['answer']}")