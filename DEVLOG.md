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