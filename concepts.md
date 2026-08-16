# OmniBrain — Concepts & File Reference

Personal reference for explaining this project's architecture and code, 
file by file. Built incrementally alongside the project itself.

---

## Configuration & Documentation Files

### .env
**Purpose:** stores the `GOOGLE_API_KEY` — the one secret the whole project 
depends on.

**Why it exists as a separate file:** secrets should never live in code. 
If hardcoded in a `.py` file and pushed to GitHub, anyone could steal the 
key and use up quota (or worse) on the account. `.env` files are the 
universal convention for this across virtually every language/framework.

**How it's used:** `load_dotenv()` (from `python-dotenv`) reads this file 
at runtime and injects its contents into `os.environ`, so 
`os.getenv("GOOGLE_API_KEY")` retrieves it anywhere in the code.

### .gitignore
**Purpose:** tells Git which files to never track/commit.

**Contents built up over time:** `venv/`, `.env`, `__pycache__/`, 
`sample.pdf`, `sample_charts.pdf`, `page_*.png`.

**Why each category matters:**
- `venv/` — machine-specific, huge, regeneratable from `requirements.txt`. 
  Never belongs in version control.
- `.env` — secrets (see above).
- `__pycache__/` — Python's compiled bytecode cache, auto-generated, 
  meaningless to track.
- Large PDFs/PNGs — bloat the repo; Git stores every version of a binary 
  file in full (unlike text, where it stores efficient diffs).

**Key lesson learned:** `.gitignore` only prevents *future* tracking — 
files already committed stay tracked until explicitly removed with 
`git rm --cached <file>`. Learned this after PNGs got accidentally 
committed before the gitignore entry was added.

### README.md
**Purpose:** the front page of the GitHub repo — what a recruiter or 
engineer sees first. States what the project is, current status, tech 
stack, and setup instructions.

**Why it matters for a portfolio:** distinguishes "I have code in a 
folder" from "I built and can explain a real project."

### DEVLOG.md
**Purpose:** running engineering journal — decisions made, bugs hit, why 
X was chosen over Y, in chronological order. The single most 
interview-useful file, since it's a timestamped record of actual 
reasoning, not just polished final code.

### requirements.txt
**Purpose:** exact snapshot of every installed package + version 
(`pip freeze > requirements.txt`), so the whole environment is 
reproducible on any machine with one command: 
`pip install -r requirements.txt`.

---

## Phase 0: Proving the LLM Connection

### list_models.py
**Purpose:** diagnostic script — queries Google's API for every model the 
current key can actually access right now, instead of hardcoding a model 
name that might not exist or might be deprecated.

**Key line:** `client.models.list()` — iterates available models; 
filtered for ones supporting `"generateContent"`.

**Why it mattered:** hit a real deprecation in practice 
(`gemini-2.5-flash` "no longer available to new users") — this script is 
what allowed self-diagnosis instead of guessing blindly.

### test_gemini.py
**Purpose:** smallest possible proof that the whole chain — API key → 
SDK → network call → model → response — works, before building anything 
on top of it.

**Core pattern reused everywhere after:**
```python
client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))
response = client.models.generate_content(model=MODEL_NAME, contents="...")
```

**Concept:** `genai.Client` is the authenticated connection handle to 
Google's API; `generate_content` is the actual request/response call — 
analogous to `requests.get(url)` but for an LLM instead of a webpage.

---

## Week 1: The Ingestion Pipeline

Four files, each one stage of turning a raw PDF into something an AI 
system can search: **extract → chunk → embed → store**.

### extract.py
**Purpose:** pulls raw text and (attempts to find) raster images from a 
PDF, page by page.

**Library:** `fitz` (PyMuPDF's import name — a naming quirk worth 
remembering).

**Key methods:**
- `fitz.open(path)` — loads the PDF as a navigable object
- `page.get_text()` — extracts the actual text layer (only works if the 
  PDF has real embedded text, not scanned pixels)
- `page.get_images(full=True)` — finds embedded raster (JPEG/PNG) images 
  only

**Key lesson:** not all "images" in a PDF are stored the same way — 
PowerPoint-exported PDFs often draw charts as vector graphics, invisible 
to `get_images()`. This directly led to the page-rasterization approach 
used later for the vision agent.

### chunk.py
**Purpose:** splits extracted text into overlapping fixed-size pieces — 
feeding an entire document into a search index as one blob makes 
retrieval useless (can't pinpoint a relevant passage).

**Core logic:**
```python
def chunk_text(text, chunk_size=500, overlap=50):
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += chunk_size - overlap
    return chunks
```

**Key insight:** `start += chunk_size - overlap` (not `+= chunk_size`) — 
makes each new chunk "rewind" and re-include the tail of the previous 
chunk, so a sentence sitting on a chunk boundary doesn't get sliced in 
half and lose meaning. Verified this worked by visually confirming chunk 
1's ending text reappeared at chunk 2's start.

**Also defines** `extract_text()`, imported by later files so extraction 
+ chunking logic lives in one place, not copy-pasted.

### embed.py
**Purpose:** converts each text chunk into a 384-number vector using a 
local, free, open-source embedding model.

**Library:** `sentence-transformers`, model `all-MiniLM-L6-v2`.

**Key line:** `model.encode(chunks)` — batch-converts a whole list of 
chunks into a NumPy array of vectors in one call, shape 
`(num_chunks, 384)`.

**Concept:** embeddings place semantically similar text near each other 
in a 384-dimensional space — this is what makes "search by meaning, not 
exact keywords" possible.

**Why local instead of an API call:** free, no rate limits, no network 
latency for this step — a deliberate architecture choice given the 
zero-budget constraint.

### store.py
**Purpose:** the actual retrieval engine — stores all chunk embeddings, 
and given a new question, finds the most semantically similar chunks.

**Originally planned around Qdrant**, pivoted to a hand-built NumPy 
vector store after Qdrant's `grpcio` dependency got blocked by Windows 
Application Control (a compiled native DLL, unlike the rest of the pure- 
Python stack).

**Core function — cosine_similarity:**
```python
def cosine_similarity(query_vec, doc_vecs):
    query_norm = query_vec / np.linalg.norm(query_vec)
    doc_norms = doc_vecs / np.linalg.norm(doc_vecs, axis=1, keepdims=True)
    return doc_norms @ query_norm
```
- Normalizes every vector to length 1 (`np.linalg.norm` = vector length; 
  dividing by it shrinks to unit length, preserving direction)
- Once normalized, a dot product (`@`) between two vectors equals the 
  cosine of the angle between them — the actual similarity measure
- Doing this as one matrix multiplication computes similarity against 
  *all* chunks simultaneously — no loop needed, which is why NumPy is 
  fast here

**search() function:** embeds the incoming question the same way, 
computes similarity against every stored chunk, returns the top-k 
highest-scoring ones via `np.argsort(scores)[::-1][:top_k]` (sort 
ascending → reverse → take the top).

**What this file demonstrates:** understanding of the core mechanism a 
real vector database (Qdrant, Pinecone, FAISS) provides as a product — 
not just calling a library function, but knowing *why* cosine similarity 
is the right metric for text embeddings specifically.

---


## Week 2: The Agent Architecture

### graph_state.py
**Purpose:** defines the shared data structure that flows through every 
node in the LangGraph pipeline — the "memory" of a single request as it 
moves through the system.

```python
from typing import TypedDict, Optional

class OmniBrainState(TypedDict):
    question: str
    route: str
    retrieved_chunks: list
    answer: str
    sql_query: Optional[str]
    image_used: Optional[str]
```

**Why `TypedDict` specifically:** at runtime it's just a plain 
dictionary — fast, simple, no special class machinery. But it gives type 
hints for tooling/readability, and critically, **LangGraph uses this 
definition as the schema for what fields it will track and pass between 
nodes.**

**The most important lesson this file taught, learned the hard way:** if 
a node's function returns a field not declared in this `TypedDict`, 
LangGraph silently drops it — no error, no warning. Real bug hit: 
`sql_node` correctly returned `sql_query`, but since `graph_state.py` 
hadn't been updated to declare that field, it vanished before ever 
reaching the API response, which came back `null`. The fix had to happen 
in *this* file, even though the symptom appeared two files downstream (in 
the API response). **Debugging lesson: when a field goes missing partway 
through a pipeline, trace every layer it passes through — the bug is 
often upstream of where the symptom shows up.**

**`Optional[str]`:** these two fields don't apply to every route (a 
search question has no SQL query; an SQL question has no image) — 
`Optional` signals "this can be a string or `None`."

---

### agent_graph.py — the core of the project

The biggest, most conceptually dense file. Broken into pieces:

**1. Rate limit handling (top of file)**
```python
@retry(
    wait=wait_exponential(multiplier=1, min=15, max=60),
    stop=stop_after_attempt(4),
    retry=retry_if_exception_type(ClientError)
)
def safe_generate_content(client, **kwargs):
    return client.models.generate_content(**kwargs)
```
- `@retry(...)` is a **decorator** — wraps a function with extra behavior 
  (automatic retrying) without changing the function's own code
- `wait_exponential` — if a call fails, wait progressively longer before 
  retrying (15s, then more, up to 60s) rather than hammering an already- 
  overloaded API immediately
- `stop_after_attempt(4)` — gives up after 4 tries rather than retrying 
  forever
- `retry_if_exception_type(ClientError)` — only retries on this specific 
  API error type, not on genuine bugs in the code, which should fail 
  loudly instead of being silently retried
- **Real lesson learned:** this handles *transient* per-minute rate 
  limits well, but not *daily* quota exhaustion — hit both in practice, 
  and they needed genuinely different fixes (wait-and-retry vs. switching 
  to a different model with a separate quota pool).

**2. The two different Gemini "clients" in this file**
```python
llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", ...)  # LangChain wrapper
client = genai.Client(api_key=...)                                  # raw Google SDK
```
- `llm` (LangChain's wrapper) is used for all *text-only* reasoning — 
  supervisor routing, search synthesis, SQL generation/explanation. 
  Integrates naturally with LangGraph's node pattern.
- `client` (the raw SDK) is used specifically in `vision_node`, because 
  sending images through LangChain's interface is more indirect/ 
  abstracted — using the raw client keeps the multimodal call explicit 
  and easy to reason about.
- **Named as a deliberate, acknowledged inconsistency in DEVLOG.md** 
  rather than hidden — a real engineering habit: know and name your 
  shortcuts, don't pretend they're not there.

**3. extract_text() — a defensive helper**
```python
def extract_text(response) -> str:
    content = response.content
    if isinstance(content, str):
        return content
    elif isinstance(content, list):
        texts = [block.get("text", "") for block in content if isinstance(block, dict)]
        return "".join(texts)
    return str(content)
```
**Why this exists:** LLM SDKs change their response *shape* over time as 
models add features (multi-part outputs, reasoning traces, etc.). Hit 
this directly — `response.content` came back as a plain string in older 
SDK versions, then as a list of content blocks in a newer one, breaking 
`.strip()` calls. One small helper function, used everywhere instead of 
accessing `.content` raw, means future SDK changes only need a fix in one 
place.

**4. supervisor_node — the router**
Takes the question, and via one LLM call, decides which of three agents 
should handle it. Critical lesson: **the first version of this prompt 
described agent categories abstractly** ("sql = numeric data"), which 
caused a real misrouting bug — a question about premium seat counts got 
sent to SQL (which only has stock price data) and crashed. **The fix was 
making the prompt describe each agent's actual, concrete data source** 
(the real schema, the real document content, the real chart topics) 
instead of vague categories. Genuine, explainable prompt engineering 
lesson: *routing/classification prompts work far better with concrete 
grounding than abstract labels.*

**5. search_node, sql_node, vision_node — the three specialists**
All three follow the same shape: take the question from state, do 
domain-specific work (vector search / SQL generation+execution / image 
analysis), return an `answer` plus any relevant "reasoning trail" field 
(`retrieved_chunks`, `sql_query`, `image_used`).

`sql_node` specifically does a **two-step LLM pattern**: one call to 
translate the question into SQL, execute that SQL for real against 
SQLite, then a second call to turn the raw query result into a plain- 
English answer. Also has a `try/except` around query execution — LLM- 
generated SQL can occasionally be invalid, and this fails gracefully with 
an explanatory message instead of crashing.

**6. route_decision + graph wiring**
```python
def route_decision(state: OmniBrainState) -> str:
    route = state["route"]
    if route == "sql":
        return "sql_node"
    elif route == "vision":
        return "vision_node"
    else:
        return "search_node"

graph = StateGraph(OmniBrainState)
graph.add_node("supervisor", supervisor_node)
graph.add_node("search_node", search_node)
graph.add_node("sql_node", sql_node)
graph.add_node("vision_node", vision_node)
graph.set_entry_point("supervisor")
graph.add_conditional_edges("supervisor", route_decision, {...})
graph.add_edge("search_node", END)
app = graph.compile()
```
**Terminology, precisely:**
- **Node** = a function registered with a name via `add_node(name, function)`
- **Edge** = a connection between nodes; `add_edge(from, to)` is fixed, 
  `add_conditional_edges(from, routing_fn, mapping)` is dynamic/branching
- **END** = a built-in sentinel meaning "the graph run is finished"
- **compile()** = turns the node/edge definitions into a runnable object
- **Real bug hit here, twice:** node names must match *exactly* across 
  `add_node`, `add_edge`, and the conditional routing dictionary — 
  LangGraph does zero fuzzy-matching. Also mixed up `add_node` vs 
  `add_edge` once (both take similar-looking arguments).

**Why a graph instead of if/else:** state tracking across the whole run 
gives a full audit trail (what set up Week 2's UI "thought process" 
display), and graphs natively support *loops* — an agent can route back 
to an earlier node (e.g., "retry if the answer looks bad"), which plain 
conditionals can't do cleanly. This is exactly what Week 3's self- 
correction loop will use.

---

## Data Sourcing

### setup_db.py
**Purpose:** populates a local SQLite database with real historical UAL 
stock data, giving the SQL agent something real to query.

**Key library — yfinance:**
```python
ticker = yf.Ticker("UAL")
history = ticker.history(period="6mo")
history = history.dropna(subset=["Close"])
```
- `yf.Ticker("UAL")` — creates a handle to Yahoo Finance's data for a 
  specific stock symbol
- `.history(period="6mo")` — fetches real daily OHLCV (open/high/low/ 
  close/volume) data as a pandas DataFrame, free, no API key required
- `.dropna(subset=["Close"])` — **real bug fixed here:** the most recent 
  trading day sometimes has a `NaN` close price (market hasn't fully 
  closed / data not finalized yet), which became a `NULL` in SQLite and 
  broke a downstream query. Filtering incomplete rows at the source, 
  rather than handling nulls everywhere downstream, is the cleaner fix.

**Key architectural decision, worth being able to explain out loud:** 
historical stock prices were deliberately sourced from a real market data 
API, *not* extracted from the PDF. Reasoning: no financial filing 
contains a full time series of daily closing prices — that data 
genuinely lives in structured market feeds in the real world. This 
mirrors how real financial analysis systems separate **document/ 
narrative reasoning** (search + vision agents, sourced from the PDF) from 
**structured data querying** (SQL agent, sourced from a live data feed) — 
it's not a shortcut, it's the architecturally correct separation of 
concerns.

**Why SQLite specifically:** Python's built-in database engine (the 
`sqlite3` module needs zero installation), file-based (no server 
process), and crucially, **no compiled native dependencies** — avoided a 
repeat of the Application Control blocking issue hit with Qdrant's 
`grpcio`.

---

## The API Layer

### main.py
**Purpose:** exposes the LangGraph agent pipeline as an HTTP API, so any 
client (a web UI, a mobile app, another service) can send it a question 
and get an answer back — without needing to know Python or import your 
code directly.

```python
from fastapi import FastAPI
from pydantic import BaseModel
from agent_graph import app as agent_app

api = FastAPI()

class QuestionRequest(BaseModel):
    question: str

class AnswerResponse(BaseModel):
    answer: str
    route: str
    sql_query: str | None = None
    image_used: str | None = None

@api.post("/ask", response_model=AnswerResponse)
def ask_question(request: QuestionRequest):
    result = agent_app.invoke({"question": request.question})
    return AnswerResponse(
        answer=result["answer"],
        route=result["route"],
        sql_query=result.get("sql_query"),
        image_used=result.get("image_used")
    )
```

**Core concepts:**
- **pydantic.BaseModel** — defines the *shape* of data going in 
  (`QuestionRequest`) and out (`AnswerResponse`). FastAPI uses these to 
  automatically validate incoming requests (reject malformed data before 
  your code even runs) and to auto-generate interactive API documentation 
  at `/docs`.
- **@api.post("/ask", ...)** — a decorator turning a plain function into 
  a live HTTP endpoint. `POST` is the HTTP method for when a client is 
  *sending* data to get a result back, as opposed to `GET` (simply 
  fetching data, no input needed — used for the health-check root 
  endpoint).
- **agent_app.invoke({"question": ...})** — the exact same call used 
  throughout testing in `agent_graph.py`'s own test block; the API layer 
  doesn't duplicate any logic, it just triggers the existing graph and 
  reshapes the result into a proper HTTP response.
- **.get("sql_query") instead of ["sql_query"]** — returns `None` if the 
  key doesn't exist rather than crashing, since only the SQL/vision 
  routes populate those specific fields.
- **Real architectural principle this file demonstrates:** separating a 
  **backend** (business/agent logic) from a **frontend** (whatever UI 
  calls it) through a clean API boundary. Any number of different 
  frontends could be built against this same `/ask` endpoint without 
  duplicating the agent logic — genuine loose coupling, a real production 
  pattern, not just "how you happen to connect two scripts."
- **uvicorn** — the actual server program that runs a FastAPI app and 
  listens for incoming requests; FastAPI defines *what* happens on a 
  request, uvicorn is *what's actually running* to receive it. 
  `--reload` auto-restarts the server on code changes during development.

---

## The Frontend

### chat_ui.py
**Purpose:** the actual chat interface a person interacts with — built 
entirely in Python (no HTML/CSS/JS needed), which calls the FastAPI 
backend and renders the response, including the agent's reasoning trail.

```python
import streamlit as st
import requests

question = st.text_input("Ask a question about United Airlines:")

if question:
    with st.spinner("Thinking..."):
        response = requests.post(
            "http://127.0.0.1:8000/ask",
            json={"question": question}
        )
        result = response.json()

    st.write(f"**Answer:** {result['answer']}")

    with st.expander("🧠 Agent's thought process"):
        st.write(f"**Routed to:** `{result['route']}`")
        if result.get("sql_query"):
            st.code(result["sql_query"], language="sql")
        if result.get("image_used"):
            st.image(result["image_used"])
```

**Core concepts:**
- **Streamlit's execution model** — unlike most web frameworks, 
  Streamlit reruns the *entire script top to bottom* every time the user 
  interacts with something (typing, clicking). `if question:` guards 
  against trying to use an empty input on that first automatic run before 
  anyone's typed anything.
- **requests library** — makes an HTTP call *from* Python code (the 
  opposite direction of FastAPI, which *receives* HTTP calls). 
  `requests.post(url, json={...})` sends data and gets a response back — 
  exactly what clicking "Execute" in `/docs` does, just done in code.
- **st.expander(...)** — a collapsible UI section, used here so the 
  reasoning detail doesn't clutter the main answer but stays one click 
  away — a real UX decision, not just a technical one.
- **st.code(..., language="sql")** — renders text with syntax 
  highlighting.
- **st.image(path)** — displays an actual image file directly from a 
  file path.
- **Two-process architecture:** Streamlit (frontend) and FastAPI 
  (backend) are **separate running programs**, each in its own terminal, 
  communicating over HTTP on localhost. Hit a very instructive bug here 
  (`ConnectionError: actively refused`) that taught the diagnostic signal 
  for "the other service isn't running" vs. an actual code bug.

**The three-stale-files lesson, worth repeating here since this file was 
directly involved:** an instruction to add the expander/reasoning-display 
code was given across three files (`chat_ui.py`, `main.py`, 
`graph_state.py`) but not all three edits were actually saved before 
testing — leading to a confusing symptom (fields showing as `null`) that 
required checking each file's *actual saved content* (`Get-Content`) to 
diagnose, rather than assuming a described change had taken effect. 
**General debugging principle reinforced project-wide: verify the file on 
disk, don't trust memory of what was supposed to be typed.**

---

## Full Project Summary (for a 60-second interview answer)

*"OmniBrain is a multi-modal, agentic RAG system for financial 
documents. A LangGraph supervisor routes each question to one of three 
specialist agents based on where the relevant data actually lives: a 
vector search agent over embedded PDF text, a Text-to-SQL agent over real 
historical stock data pulled from a market data API, and a vision agent 
that reads charts directly from rasterized PDF pages using a multimodal 
LLM. It's wrapped in a FastAPI backend and a Streamlit UI that shows the 
agent's reasoning — which route was chosen, the generated SQL, or the 
referenced chart — not just the final answer. Everything runs on 
free-tier infrastructure: local embeddings, a hand-built NumPy vector 
store, SQLite, and Gemini's free API tier, which forced some real 
engineering tradeoffs around rate limiting, native-dependency conflicts, 
and retry logic."*

## Week 3: Self-Correction & Guardrails

### The Self-RAG Loop (grade_node, rewrite_query_node)
**Purpose:** catches bad retrievals instead of confidently answering from 
irrelevant context.

**Core mechanism:** a second, independent LLM call (`grade_node`) judges 
whether retrieved chunks actually answer the question — separate from 
the call that generates the answer itself. If judged irrelevant, 
`rewrite_query_node` reformulates the search query and the graph loops 
back to `search_node`, up to `MAX_RETRIES` times.

**Why this needed a graph, not a chain:** this is a genuine cycle — 
`search_node -> grade_node -> rewrite_query_node -> search_node` — 
something a linear chain fundamentally can't express. This is the 
concrete payoff of choosing LangGraph back in Week 2.

**Verified behavior:** a genuinely irrelevant question (asking about 
data not in the document) correctly triggered 2 retries with distinctly 
reworded queries each time, then honestly reported it couldn't find the 
answer — rather than hallucinating a plausible-sounding but fake one. 
This is the core hallucination-resistance claim of the whole project, 
demonstrated concretely.

### Guardrails (guardrail_node)
**Purpose:** blocks questions that aren't about the system's actual 
domain at all (e.g., "what's the capital of France"), before the 
supervisor even runs.

**Attempted NeMo Guardrails first**, the originally suggested tool. It 
requires Annoy (a C++ library), needing the Microsoft C++ Build Tools 
installed. After installing that (~7GB), Annoy compiled successfully — 
but nemoguardrails' own install silently downgraded `langchain-core` to 
a version incompatible with LangGraph, breaking the entire project. 
**Real lesson:** pip's dependency resolver doesn't always catch conflicts 
between packages sharing a transitive dependency — installing one 
library can silently break unrelated, already-working code. Fixed by 
uninstalling and reinstalling the correct versions.

**Built a custom guardrail node instead** — one more LLM call, judging 
topical scope before the supervisor runs. Initial version conflated 
"off-topic" with "answer not in our data," incorrectly blocking a 
legitimate UAL question our documents just didn't cover. Fixed by 
sharpening the prompt to explicitly separate "is this about UAL at all" 
from "can I answer it" — two different judgments that need to be asked 
separately.

**Two-layer defense, working together:** guardrail catches genuinely 
off-topic questions at the front door; Self-RAG catches on-topic 
questions the data can't answer. Verified both work correctly without 
interfering with each other.

---

## Week 4: Observability & Citations

### Langfuse (tracing)
**Purpose:** automatic visibility into every LLM call's tokens, latency, 
and execution order — without manual print-statement logging.

**Two instrumentation methods used:**
- **Automatic**, via `CallbackHandler` from `langfuse.langchain`, passed 
  into every `llm.invoke(prompt, config={"callbacks": [langfuse_handler]})` 
  call — covers all LangChain-backed nodes (supervisor, search, grade, 
  rewrite, sql, guardrail) with zero manual span code.
- **Manual**, via `langfuse.start_as_current_observation(as_type="generation", ...)` 
  — needed for `vision_node`, since it uses the raw `google.genai` SDK 
  directly, which LangChain's callback hook doesn't see.

**`@observe()`** decorator wraps the top-level graph invocation, giving 
one parent trace per question with every node's calls nested underneath.

**Real lesson:** the SDK was rewritten in v4 (March 2026) — genuinely 
after available training data. First attempt used a guessed method name 
(`start_as_current_span`) that didn't exist; fixed by searching current 
docs rather than guessing twice, confirming the real method 
(`start_as_current_observation`, with an `as_type` parameter 
distinguishing a generic span from an LLM-specific "generation").

### Citation Tracking (extract_pages, chunk_pages, source_pages)
**Purpose:** ties every search-route answer to the exact PDF page(s) it 
came from — not just "the document," but a specific, viewable page.

**Mechanism:** `extract_pages()` (in `chunk.py`) returns 
`(page_number, text)` pairs instead of one flat string; `chunk_pages()` 
chunks each page separately, tagging every chunk with its source page. 
This tag rides along through embedding and retrieval, so `search()` 
returns `(text, score, page_number)` triples, and `search_node` collects 
the distinct pages into `source_pages` on the graph state.

**UI display:** pages are pre-rasterized to images (`sec_page_N.png`, 
via `rasterize_sec_filing.py`), and the UI displays the actual page 
image for any page an answer cites — the same rasterization technique 
originally built for the vision agent, reused here for a different 
purpose.

**Real bug worth remembering:** `graph_state.py` had 
`source_pages = Optional[list]` (assignment) instead of 
`source_pages: Optional[list]` (type annotation) — a single-character 
typo that silently prevented the field from being registered in the 
TypedDict schema, producing the same "field comes back as None" symptom 
as an earlier missing-field bug, but from a different root cause. 
Reinforces: when a field is unexpectedly `None`, check the exact syntax 
of its declaration, not just whether it's declared at all.

---

## Qdrant: From NumPy to Real Vector Database

### The problem with the native client, precisely
`qdrant-client` eagerly imports `grpc` (compiled C code) the moment 
you write `from qdrant_client import QdrantClient` — even before you 
try to use it. This import got blocked by Windows Application Control, 
which is a policy that blocks unrecognized compiled DLLs from loading. 
No config flag disables this eager import; it's baked into the library's 
own `__init__.py`.

### The fix: bypass the client library, use Qdrant's REST API directly
Every operation the client library does — create a collection, upload 
vectors, search — is fundamentally a JSON HTTP request. `qdrant_store.py` 
implements this directly with `requests` (pure Python, zero native 
dependency risk):
- `requests.put(f"{QDRANT_URL}/collections/{name}", json={"vectors": {"size": 384, "distance": "Cosine"}})` 
  — creates a collection with the schema matching the embedding model's 
  output
- `requests.put(f".../points", json={"points": [...]})` — uploads 
  vectors with payload metadata (text, page number) attached to each
- `requests.post(f".../points/search", json={"vector": query_vector, "limit": top_k})` 
  — server-side nearest-neighbor search, computed by Qdrant itself 
  rather than recomputed in-process every call like the NumPy version

**Deliberate design choice:** `qdrant_store.py`'s `search()` returns the 
exact same `(text, score, page_number)` shape as the original 
`store.py`'s `search()` — meaning swapping `agent_graph.py` over was a 
single import-line change (`from store import search` -> 
`from qdrant_store import search`), with zero changes needed anywhere 
downstream (grading, citation tracking, everything kept working). This 
is what a clean interface boundary buys you in practice.

**Verification:** ran the identical test query against both 
implementations — same top chunks, same page numbers, near-identical 
similarity scores — confirming the REST-based version is a faithful 
replacement, not just "a different tool that happens to also work."

**Why both implementations stay in the repo:** `store.py` demonstrates 
understanding of the underlying retrieval math (cosine similarity, 
manual vector operations) from first principles. `qdrant_store.py` 
demonstrates integrating a real, production-grade vector database when 
a native client library conflicts with the environment. Together they 
tell a more complete engineering story than either alone.

---

## Full Project Summary (updated, for a 60-90 second interview answer)

*"OmniBrain is a multi-modal, agentic RAG system for financial 
documents. A LangGraph supervisor routes each question to one of three 
specialist agents based on where the relevant data actually lives: 
vector search over embedded PDF text, backed by Qdrant Cloud via REST; 
a Text-to-SQL agent over real historical stock data from a market data 
API; and a vision agent that reads charts directly from rasterized PDF 
pages using a multimodal LLM. Two safety layers wrap the core reasoning: 
a topical guardrail blocks off-topic questions before they're even 
routed, and a Self-RAG loop lets the search agent recognize a bad 
retrieval, rewrite its own query, and retry — rather than hallucinating 
when it can't find real data. Every answer comes with a real citation — 
the actual cited PDF page or chart image, shown in the UI, not just 
claimed. The whole system is traced end-to-end with Langfuse for token 
usage, latency, and execution flow. Along the way I hit and solved 
several real environment constraints — a blocked native gRPC dependency, 
a silent dependency-version conflict from a heavier framework, Windows 
free-tier API rate limits — each documented with the reasoning behind 
the fix, not just the fix itself."*