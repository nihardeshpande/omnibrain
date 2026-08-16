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


## Day 6 (cont.) — Rate Limiting: Two Failure Modes

**Problem hit:**
- Per-minute rate limit (5 req/min free tier) hit during heavy testing 
  across FastAPI + Streamlit + script all sharing one API key's quota.
- Fixed with tenacity-based exponential backoff retry (wait_exponential, 
  stop_after_attempt) wrapping the raw genai client call.
- Then hit a SEPARATE daily quota (20 req/day for gemini-3.5-flash specifically) 
  -- retry/backoff correctly failed after 4 attempts since a daily cap 
  doesn't resolve on a short retry delay. Different failure mode, needed 
  a different fix.
- Fixed by switching to gemini-3.5-flash-lite, a separate model with its 
  own quota pool.

**Lesson:** rate limit errors aren't all the same -- per-minute limits are 
transient (retry helps), daily/quota caps are not (retry just wastes 
attempts). Production systems would need model fallback chains, caching, 
or paid tiers to handle this robustly.

**Also completed:**
- graph_state.py: added sql_query and image_used fields to state, so 
  each agent's "reasoning trail" is captured, not just the final answer.
- sql_node and vision_node now populate these new fields.

## Day 6 (final) — Week 2 Complete

**Verified across all three routes:**
- search: correct answer, route shown
- sql: correct answer, route + actual generated SQL query shown
- vision: correct answer, route + actual referenced chart image rendered inline

**Note — verifying edits actually landed:**
Hit the same issue three times in a row: described a code change, but the 
file on disk didn't reflect it (chat_ui.py, main.py, graph_state.py all 
had stale versions during this UI polish step). The graph_state.py miss 
was the most instructive -- LangGraph silently drops any field a node 
returns that isn't declared in the TypedDict state schema, which produced 
a confusing "field is null" symptom two files downstream (in the API 
response) from the actual root cause (missing field in the state 
definition). Lesson: after any multi-file change, verify each file's 
actual content directly rather than assuming an edit was applied, and 
when a "null" appears in output nobody expected, trace backward through 
every layer the field passes through, not just the layer displaying it.

## MILESTONE: Week 2 fully complete
- Full agentic architecture: supervisor -> {search, sql, vision} agents, 
  all LLM-routed based on concrete knowledge of each agent's real data source
- FastAPI backend wrapping the LangGraph app
- Streamlit UI with full reasoning transparency (route + supporting artifact)
- All verified against real data (SEC filing text, real UAL stock prices 
  via yfinance, real investor deck charts)


  ## Day 7 — Debugging Stale Files + Full Concept Review

**What happened:**
- Debugged a subtle three-file chain of stale edits (chat_ui.py, main.py, 
  graph_state.py) where instructions were given but files weren't actually 
  saved -- traced a "null field" symptom in the API response all the way 
  back to a missing field in the LangGraph TypedDict state schema.
- Confirmed the full stack works end-to-end for all 3 agent routes, 
  including UI display of the agent's reasoning trail (SQL query shown 
  for sql route, chart image rendered for vision route).
- Started a file-by-file concept review (CONCEPTS.md) to consolidate 
  everything learned so far -- covers env/git setup, Phase 0 (proving 
  the LLM connection), and the full Week 1 ingestion pipeline 
  (extract -> chunk -> embed -> store) in interview-explainable depth.

**Milestone:** Week 2 fully verified and complete.

**Next up:**
- Finish concept review (agent_graph.py, graph_state.py, setup_db.py, 
  main.py, chat_ui.py)
- Week 3: Self-RAG self-correction loop + NeMo Guardrails


## Day 8 — Self-RAG Self-Correction Loop

**What I built:**
- grade_node: second LLM call that judges whether retrieved chunks 
  actually answer the question (separate from the answering call itself)
- rewrite_query_node: if grading fails, rewrites the search query with 
  different phrasing/keywords
- grading_decision: conditional routing after grading - proceed to end 
  if relevant, retry (loop back through rewriter -> search -> grade 
  again) if not, up to MAX_RETRIES=2, then give up and answer honestly 
  with whatever was found
- Rewired search_node -> grade_node -> (loop) instead of search_node -> END, 
  a genuine cycle in the graph (only possible because LangGraph is a 
  graph, not a linear chain)

**Verification:**
- Good retrieval (SEC filing question): graded relevant on first try, 
  no retry needed, correct answer.
- Deliberately bad retrieval (asked about "Q3 2015 safety incidents," 
  not covered in the document): grader correctly flagged irrelevant 
  THREE times (initial + 2 retries), rewriter tried genuinely different 
  phrasings each attempt, and after exhausting retries the system 
  answered honestly ("no mention of safety incidents") instead of 
  hallucinating a plausible-sounding but fake answer.

**Problem hit:** typo (rewrite_qeury_node vs rewrite_query_node) in the 
conditional edges mapping -- same category of bug as before (LangGraph 
node name strings have zero autocomplete/validation until compile-time, 
and the error message names the exact bad string).

**Milestone:** Self-RAG loop working and verified against both a 
relevant and a genuinely irrelevant question -- proves the system can 
recognize its own retrieval failures and prevents hallucination on 
out-of-scope questions, rather than confidently answering wrong.

## Day 9 — Guardrails (Custom Implementation)

**Attempted NeMo Guardrails first:**
- Installing it requires Annoy, a C++ library needing Microsoft C++ Build 
  Tools -- installed the ~7GB toolchain, Annoy compiled successfully.
- BUT nemoguardrails' install silently downgraded langchain-core to a 
  version incompatible with LangGraph, breaking the entire project 
  (ModuleNotFoundError deep in langgraph_sdk's import chain).
- Real lesson: pip's dependency resolver doesn't always catch conflicts 
  between packages that share a transitive dependency (langchain-core, 
  in this case) -- installing one library silently broke unrelated, 
  already-working code.
- Fixed by uninstalling nemoguardrails and its conflicting deps, then 
  reinstalling langchain-core/langgraph/langchain-google-genai fresh.
- Real-world path forward if ever needed: run NeMo Guardrails as an 
  isolated service (its own venv, its own server process) called over 
  HTTP -- same reasoning as microservice architecture, avoids sharing a 
  dependency tree entirely.

**Built a custom guardrail instead:**
- guardrail_node: new true entry point of the graph. LLM call judging 
  whether a question is topically about United Airlines at all, before 
  the supervisor even runs.
- Initial version conflated "off-topic" with "answer not in our data" -- 
  a safety-incidents question (genuinely about UAL, just not covered by 
  our documents) got incorrectly blocked as out-of-scope.
- Fixed by sharpening the prompt to explicitly separate the two 
  questions: "is this about UAL" vs "can I answer it" -- these are 
  different judgments and need to be asked separately.

**Milestone: Week 3 fully complete.** Two-layer defense verified: 
guardrail blocks genuinely off-topic questions at the front door; 
Self-RAG catches on-topic questions the data can't actually answer, and 
responds honestly rather than hallucinating. Confirmed both work 
correctly and don't interfere with each other.

## Day 10 — Langfuse Observability

**What I built:**
- Initialized Langfuse client + LangChain CallbackHandler in agent_graph.py
- Threaded config={"callbacks": [langfuse_handler]} into every llm.invoke() 
  call (supervisor, search, grade, rewrite, sql, guardrail nodes)
- Wrapped the top-level graph invocation with @observe() to get one 
  parent trace per question, with all node LLM calls nested underneath

**Problem hit:** langfuse's LangChain integration requires the `langchain` 
package itself (separate from langchain-core, which was already installed 
as a LangGraph/Gemini-wrapper dependency). Verified before installing 
that langchain's version requirement was already satisfied by the 
existing langchain-core -- no downgrade/conflict this time, unlike the 
nemoguardrails incident.

**Milestone:** first real trace confirmed in the Langfuse dashboard -- 
full nested execution flow, per-call token usage and latency, visible 
for every question run through the pipeline.

**Not yet covered:** vision_node uses the raw google.genai client 
(not LangChain), so its calls aren't automatically traced by the 
CallbackHandler -- needs manual instrumentation.

## Day 10 (cont.) — Vision Agent Tracing Fix

**Problem hit:** used outdated API guesses for Langfuse's manual span 
creation (start_as_current_span, which doesn't exist in the v4 SDK). 
Since langfuse v4 was released in March 2026, after available training 
data, verified the correct current method via a live search rather than 
guessing again.

**Fix:** langfuse.start_as_current_observation(as_type="generation", ...) 
is the correct v4 API -- "generation" is the semantically correct type 
for an LLM call specifically (vs. a generic "span"), and gets richer 
dashboard data (model name, etc.) as a result. Also switched from 
manually passing public_key/secret_key to get_client(), which reads 
credentials from environment variables automatically -- the current 
recommended pattern.

**Milestone: Langfuse observability fully complete.** All agent types 
now traced: search/sql/supervisor/grader/rewriter/guardrail via automatic 
LangChain CallbackHandler, vision_node via manual generation-type span. 
Full nested trace per question visible in the Langfuse dashboard, 
including token usage and latency per call.

## Day 11 — Citation Tracking (Search Route)

**What I built:**
- extract_pages() / chunk_pages() in chunk.py: page-tagged text extraction 
  and chunking, added alongside (not replacing) the original functions to 
  avoid breaking the working pipeline mid-change
- store.py's search() now returns (chunk, score, page_num) triples instead 
  of pairs, propagating page numbers through retrieval
- search_node now collects source_pages (deduplicated, sorted list of 
  pages the answer drew from) into the graph state

**Problem hit:** graph_state.py had `source_pages = Optional[list]` 
(assignment) instead of `source_pages: Optional[list]` (type annotation) 
-- a single-character typo that silently prevented the field from being 
registered in the TypedDict schema at all, causing the same "field comes 
back as None" symptom as the earlier missing-field bug, but with a 
different root cause this time (wrong syntax, not a missing declaration).

**Also hit:** test block edits not landing on first attempt (again) -- 
now standard practice to verify file contents via Get-Content immediately 
after any edit, before running.

**Milestone:** real, traceable citation data (page numbers) flows from 
PDF extraction through to the final answer for the search route.

**Next up:** vision route already has image_used (built earlier); need 
to display both source_pages and image_used as clickable/visible 
citations in the Streamlit UI.

## Day 11 (cont.) — Citation UI Complete

**What I built:**
- main.py: source_pages added to AnswerResponse, passed through from 
  agent state
- chat_ui.py: search-route answers now show the actual rendered SEC 
  filing page image(s) inline in the "thought process" expander, using 
  the sec_page_N.png rasterizations
- rasterize_sec_filing.py: separate rasterization script for sample.pdf 
  (the SEC filing), distinctly prefixed from the investor deck's 
  page_N.png files to avoid citing the wrong document's page

**Problem hit:** the for loop wrapping the image display code was 
missing entirely after an edit -- page_num was referenced outside any 
loop, causing a NameError. Also caught the filename still pointing at 
the wrong document's rasterized pages before it became a silent, 
harder-to-notice bug (would have shown a page image, just the wrong 
one). Verified via Get-Content before retesting.

**Milestone: Week 4 fully complete.** All routes now show real, 
verifiable evidence for their answers: search shows the actual cited PDF 
page image, sql shows the generated query, vision shows the referenced 
chart image. Full doc checklist (Weeks 1-4, Mid-Project Review) complete.


## Day 12 — Real Qdrant via REST API

**What I built:**
- qdrant_store.py: standalone module using raw REST calls (requests) to 
  Qdrant Cloud's free tier -- deliberately avoided the qdrant-client 
  Python library, since it eagerly imports grpc at module load time, 
  which is what got blocked by Windows Application Control originally.
- Same function signature as store.py's search() -- (text, score, page) 
  tuples -- for a clean drop-in swap later.
- create_collection(), upload_chunks(), search() implemented as direct 
  HTTP calls: PUT to create a collection, PUT points to upload vectors + 
  metadata payload (text, page number), POST to /points/search for 
  nearest-neighbor retrieval.

**Verification:** ran against the same SEC filing and same test query 
used throughout the project. Results matched the NumPy implementation 
almost exactly (same top chunks, same page numbers, same similarity 
scores) -- confirms the REST-based approach is a correct, faithful 
replacement, not just "a different tool that also works."

**Next up:** swap agent_graph.py / search_node to import from 
qdrant_store instead of store, verify the full pipeline still works.


## Day 12 (cont.) — Qdrant Swapped Into Production Pipeline

**What I built:**
- Changed one import in agent_graph.py: `from store import search` -> 
  `from qdrant_store import search`

**Verification:** full pipeline retested -- guardrail, supervisor 
routing, grading, citation source_pages all worked identically with zero 
other code changes. Confirms the value of designing qdrant_store.py's 
search() with an identical function signature to the original -- the 
swap was a true drop-in replacement, exactly as planned.

**Milestone: Qdrant Cloud is now the production vector store**, 
replacing the hand-built NumPy version. The NumPy implementation 
(store.py) is kept in the repo as a documented fallback/learning 
artifact -- not deleted, since it demonstrates understanding of the 
underlying retrieval math, which the REST-based Qdrant version doesn't 
show as directly.

## Day 12 (final) — Full Stack Verified with Qdrant

All three routes tested through the complete UI (browser -> Streamlit -> 
FastAPI -> agent graph -> real data source -> back to browser):
- search: correct answer, Qdrant-backed retrieval, real cited page 
  images (page 1, page 5) rendered correctly
- sql: correct answer, generated query displayed
- vision: correct answer, referenced chart image displayed

**MILESTONE: Entire OmniBrain project complete**, including the optional 
Qdrant upgrade. Every item from the original project spec (Weeks 1-4, 
Mid-Project Review) is built, tested, and verified working.
