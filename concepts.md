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

*(To be continued: setup_db.py, main.py, chat_ui.py)*