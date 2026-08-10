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

*(To be continued: agent_graph.py, graph_state.py, setup_db.py, main.py, 
chat_ui.py)*