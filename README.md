# RoMi — Enterprise Manufacturing Knowledge Intelligence System

**RoMi** is an on-premises, hybrid-RAG manufacturing knowledge assistant built with the **AG-UI protocol**, **A2UI (Agent-to-User Interface)** declarative surfaces, **Docling + PyMuPDF OCR**, **ChromaDB + BM25 + Reranker**, **Parent-Child Chunking + HyDE**, and **local Ollama models**.

---

## Key Capabilities

- **100% Self-Hosted (Zero External APIs)**: All LLM inference, embeddings, OCR, and vector storage run locally via Ollama, Docling, PyMuPDF, ChromaDB, and SQLite.
- **AG-UI + A2UI Modern Chat UI**:
  - `/api/agui/chat` streams standard AG-UI SSE events (`RUN_STARTED`, `TEXT_MESSAGE_*`, `STATE_SNAPSHOT`, `CUSTOM` A2UI surfaces, `RUN_FINISHED`).
  - React + TypeScript + Vite frontend with white glassmorphism styling, `lucide-react` icons, `react-markdown` formatting, Document Preview modal, and Feedback & Audit viewer.
- **Separate Ingestion & Retrieval Pipelines**:
  - **Ingestion** (`backend/app/rag/ingestion.py`): Staged, SHA-256 idempotent pipeline (`validate → extract → normalize → parent-child chunk → index`) supporting **PDF** (PyMuPDF + Docling OCR), **DOCX**, **XLSX**, **PPTX**, **TXT**, and **MD**, plus an optional P2 `ColPaliIndex` adapter.
  - **Retrieval** (`backend/app/rag/retriever.py`): `QueryRewriter` + **HyDE** → **ChromaDB** + **BM25** (RRF fusion) → **Reranker** → Parent-chunk expansion via SQLite `MetadataStore`.
- **PRD v2.0 Concurrency & Evaluation**:
  - Non-blocking `asyncio.to_thread` retrieval + `asyncio.Semaphore(15)` for 15 concurrent active requests (`G04`).
  - Golden Evaluation Suite (`backend/eval/run_eval.py`) measuring Recall@5, MRR, Citation Correctness, and Abstention Accuracy.
- **Repository Branches**:
  - `main`: Auto-approves uploaded documents for immediate Q&A across all authenticated users.
  - `approval`: Full document approval workflow (`Pending approval → Approved / Draft`) with separation of duties (`AUTH-04`).

---

## Quick Start

### Prerequisites
- **Python 3.13** (`py -3.13`) and **`uv`**
- **Node.js 20+**
- **Ollama** running locally (`ollama serve`) with `llama3:latest` and `nomic-embed-text`

### 1. Backend Setup
```powershell
cd backend
uv pip install --python "C:\Users\saisr\AppData\Local\Programs\Python\Python313\python.exe" -r requirements.txt
copy .env.example .env
py -3.13 -m uvicorn app.main:app --port 8000
```

### 2. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173/` in your browser.

### 3. Run Automated Tests
```powershell
cd backend
python -m unittest tests/test_rag_eval.py tests/test_concurrency_15.py tests/test_parent_child_chunking.py tests/test_ingestion_and_rewriter.py -v
```
