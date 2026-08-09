# Dev Log

## Day 1 — Environment Setup
- Set up Python venv, hit PowerShell execution policy block, fixed with 
  Set-ExecutionPolicy RemoteSigned.
- Hit AppLocker blocking pip.exe directly — worked around using 
  `python -m pip install` instead.
- Decided to use Google Gemini free tier instead of OpenAI to keep 
  project cost at $0. Chose gemini-3.5-flash since it's multimodal 
  (handles both text and chart images with one model).
- google-generativeai package is deprecated — switched to new 
  google-genai SDK.
- First successful Gemini API call confirmed working.
- Built extract.py using PyMuPDF — successfully pulls text per page. Test PDF (SEC filing) has no embedded images, will need a chart-heavy PDF for testing the vision pipeline later."

## Day 2 — Full RAG Pipeline (Extraction → Chunking → Embedding → Retrieval)

**What I built:**
- extract.py: pulls text + images per page from a PDF using PyMuPDF
- chunk.py: splits text into 500-char chunks with 50-char overlap
- embed.py: converts chunks into 384-dim vectors using sentence-transformers 
  (all-MiniLM-L6-v2), fully local/free
- store.py: cosine-similarity search over embeddings, built manually with 
  NumPy instead of a vector DB library

**Problems hit:**
- Qdrant's grpcio dependency got blocked by Windows Application Control 
  (compiled DLL, no workaround without a full Windows reset). Solved by 
  implementing vector search manually with NumPy cosine similarity instead — 
  no native dependencies, and a good exercise in understanding what a vector 
  DB actually does under the hood.
- Test PDF (SEC filing) has zero embedded images — fine for testing the text 
  pipeline, but will need a chart-heavy PDF later for the vision agent.

**Decisions made:**
- Chose local NumPy retrieval over Qdrant for now due to the AppLocker 
  restriction — will reconsider Qdrant/Docker later on a less locked-down 
  environment if needed.

**Next up:**
- Week 2: LangGraph supervisor agent to route between specialist agents

- Built first LangGraph pipeline: 
  supervisor node (LLM decides route) → search node (retrieval + answer synthesis). 
  Hit two bugs: (1) node names must match exactly
  across add_node/edges/routing dict — LangGraph doesn't fuzzy-match; 
  (2) newer langchain-google-genai returns response.content as a list of blocks, 
  not a plain string — wrote an extract_text() helper to handle both formats safely. 
  Full pipeline tested end-to-end with a real question, correct grounded answer returned.

- Decided SQL agent should query a real market data API (yfinance) rather than extracting numbers from the PDF — 
  historical price data isn't something a filing contains, and this mirrors how real financial analysis systems 
  separate document reasoning from structured data querying."

- Considered extracting stock data from the PDF, but realized historical price data isn't something a filing contains — 
  it lives in structured market data feeds. Switched to yfinance (free, no API key) to pull real UAL data, which better 
  reflects how a real system would separate document reasoning (search/vision agents) from structured data querying (SQL agent).

## Day 3 — SQL Agent + Reasoning Audit (Mid-Project Review milestone)

**What I built:**
- Real UAL stock data via yfinance (dropped NaN rows for incomplete trading days)
- sql_node: Text-to-SQL agent — LLM writes SQL from schema + question, executes 
  against SQLite, second LLM call explains result in plain English
- Wired sql_node into the graph's conditional routing alongside search_node

**Problems hit:**
- Most recent trading day had NULL close_price — Yahoo Finance returns NaN for 
  incomplete/in-progress trading days. Fixed with history.dropna(subset=["Close"]) 
  before inserting into SQLite.
- Copy-paste typo: wrote add_node instead of add_edge for connecting sql_node to END.

**Milestone: Mid-Project Review — Reasoning Audit**
- Tested two questions: one document-based, one numeric.
- Supervisor correctly routed "what did UAL request from the SEC?" -> search
- Supervisor correctly routed "what was UAL's closing stock price..." -> sql
- Both returned accurate, grounded answers. Agentic routing proven end-to-end.

**Next up:**
- Streamlit chat UI (full-stack track, Week 2's other half)
- Vision agent (chart reading) — need a chart-heavy PDF


## Note — .gitignore doesn't retroactively untrack files
Learned that adding a pattern to .gitignore only prevents *new* files from 
being tracked — files already committed stay tracked regardless. Fixed 
accidentally-committed PNGs with `git rm --cached <files>` (removes from 
Git tracking without deleting the local files), then committed that removal.

## Day 4 — Vision Agent Proof of Concept

**What I built:**
- rasterize.py: renders each PDF page to a high-res PNG using PyMuPDF's 
  get_pixmap() — sidesteps the vector-graphics-vs-raster-image extraction 
  problem entirely by treating each page as a picture
- vision_test.py: sends a rasterized page + text prompt to Gemini 3.5 Flash 
  together, tests chart-reading accuracy

**Key finding:**
- Discovered charts in PowerPoint-exported PDFs are often drawn as vector 
  graphics, not embedded raster images — get_images() found 0 images on 
  chart-heavy pages even though charts were clearly visible when rendered. 
  Standard production approach: rasterize the full page and let a 
  multimodal LLM read it directly.

**Verification:**
- Tested against page 8 (two bar charts). Gemini reported exact figures: 
  31->53 (+~75%) and 104->~134 (+~30%) — matched the source image perfectly, 
  including subtitle text and superscript notation. Confirms genuine 
  chart-reading, not hallucination.

**Next up:**
- Wire vision capability into agent_graph.py as a real vision_node
- Update supervisor routing to send chart questions there

## Day 5 — FastAPI Backend

**What I built:**
- main.py: FastAPI server with a POST /ask endpoint that wraps agent_graph.py's 
  compiled LangGraph app. Takes a question, runs it through the full 
  supervisor/search/sql/vision routing, returns {answer, route} as JSON.
- Learned FastAPI fundamentals first with a throwaway toy_api.py (GET vs POST, 
  pydantic BaseModel for request/response shape validation, auto-generated 
  /docs testing UI) before touching the real project — made the real 
  integration a small, understood step instead of copy-pasting unfamiliar code.

**Verification:**
- Sent a real POST request via /docs, confirmed full pipeline runs (supervisor 
  routing + SQL agent) and returns correct, accurate data through the API layer.

**Next up:**
- Streamlit chat UI that calls this /ask endpoint


## Day 6 — Streamlit UI Connected to Full Stack

**What I built:**
- chat_ui.py: Streamlit interface with a text input, calls FastAPI's /ask 
  endpoint via requests.post(), displays the answer + which agent route 
  was used.
- Learned Streamlit's rerun-on-interaction model with a tiny standalone 
  example before connecting real logic.
- Ran FastAPI (uvicorn) and Streamlit as two separate concurrent processes 
  in separate terminals - first time working with a real two-service 
  local architecture (frontend + backend as separate processes).

**Milestone:** Full stack working end-to-end - browser -> Streamlit -> 
FastAPI -> LangGraph agent (supervisor/search/sql/vision) -> real data -> 
back to browser. Verified with a real SQL-routed question, correct answer 
returned and displayed.

