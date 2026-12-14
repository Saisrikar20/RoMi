# RoMi — Enterprise Manufacturing Knowledge Intelligence System

**RoMi** is a 100% self-hosted, on-premises **hybrid-RAG** knowledge assistant built for manufacturing and technical documentation. It combines the **AG-UI streaming protocol**, declarative **A2UI (Agent-to-User Interface)** components, **hybrid OCR (PyMuPDF + Docling)**, **parent-child chunking with contextual metadata**, **persistent SQLite FTS5 BM25 + ChromaDB**, **HyDE + query rewriting + reranking**, and **local Ollama models**.

---

## Architecture

```mermaid
flowchart LR
    U[User Browser] --> FE[React + TypeScript + Vite\nAG-UI Client & A2UI Renderer]
    FE -- "POST /api/agui/chat (SSE)" --> API[FastAPI Backend]
    FE -- "POST /api/documents/upload" --> API
    WF[Watch Inbox\nbackend/data/watch_inbox] --> ING

    subgraph Retrieval Pipeline
        API --> RET[HybridRetriever]
        RET --> QR[QueryRewriter + HyDE]
        QR --> VDB[(ChromaDB Vectors)]
        QR --> FTS[(SQLite FTS5 BM25)]
        VDB & FTS --> RRF[RRF Fusion + DB Policy Check]
        RRF --> MS[(SQLite MetadataStore\nParent Expansion)]
        MS --> RR[Reranker]
        RR --> LLM[RoMi Agent · Ollama]
    end

    subgraph Ingestion Pipeline
        API --> ING[IngestionPipeline]
        ING --> OCR[Hybrid OCR\nPyMuPDF + Docling + Office]
        OCR --> PC[Parent-Child Chunker\n+ Contextual Metadata]
        PC --> VDB & FTS & MS
    end
```

---

## Key Features

### 1. Modern AG-UI + A2UI Chat Workspace
- **AG-UI Protocol (`/api/agui/chat`)**: Streams `RUN_STARTED`, `TEXT_MESSAGE_*`, `STATE_SNAPSHOT`, `CUSTOM` (`a2ui`), `RUN_FINISHED`, and `RUN_ERROR` events over SSE.
- **Declarative A2UI Rendering**: Renders structured Markdown (`react-markdown`) answer cards, inline/card citations, abstention notices, and `Flag Answer` actions.
- **White Glossy Blur UI**: Built with React, `lucide-react` icons, and React Bits–style animated components (`AuroraBackground`, `BlurText`, `SpotlightCard`, `ThinkingOrbs`), plus a collapsible sidebar.
- **Lazy On-Demand Citation Page Viewer**: Clicking any citation renders that exact PDF page to PNG at 150 DPI via `GET /api/documents/{version_id}/page/{page_number}` (`pymupdf`) with zero pre-render storage overhead.

### 2. Separate Ingestion & Retrieval Pipelines
- **Ingestion (`backend/app/rag/ingestion.py`)**:
  - Staged, SHA-256 idempotent pipeline (`validate → extract → normalize → parent-child chunk → index`).
  - Supports **PDF** (PyMuPDF fast text-layer + Docling OCR for scanned pages), **DOCX**, **XLSX** (sheet/header/unit context), **PPTX**, **TXT**, and **MD**.
  - **Hot-Folder Watcher (`backend/app/rag/watcher.py`)**: Dropping supported files into `backend/data/watch_inbox/` automatically ingests and indexes them (moving processed files to `processed/` or `failed/`).
  - Includes an optional P2 **`ColPaliIndex`** adapter (`backend/app/rag/colpali.py`) behind `ENABLE_COLPALI=false`.
- **Retrieval (`backend/app/rag/retriever.py`)**:
  - **Query Rewriting & HyDE (`query_rewriter.py`)**: Expands manufacturing abbreviations (`SOP`, `LOTO`, `OEE`, `CNC`, `PLC`, etc.) and generates hypothetical passages for vector retrieval.
  - **Hybrid Search**: Fuses **ChromaDB** dense vector search + **persistent SQLite FTS5 BM25** (`data/bm25_fts.db`) with Reciprocal Rank Fusion (RRF).
  - **Parent-Child Expansion & Reranking**: Indexes 400-char child chunks (with `[Document | Dept | Version | Page]` prepended), verifies status in SQLite, expands to 1,600-char parent chunks via `MetadataStore`, and re-scores with `Reranker`.

### 3. Document Lifecycle, Admin Portal & Governance
- **Admin Page**: Dedicated management view for all documents, including **Preview**, **Delete (3-day grace)**, **Restore** (with live countdown), **Delete Now** (`?permanent=true`), and **Purge Expired** (`POST /api/admin/purge-expired`).
- **Feedback & Audit**: Flag answers (`POST /api/feedback`), review/update flag statuses (`GET/PATCH /api/feedback`), inspect audit trails (`GET /api/audit`), and toggle `Include Historical` (`Superseded`) versions.
- **Zero-SQLAlchemy Pure `sqlite3` Persistence**: Runs natively on Windows (including environments with Application Control policies) without compiled SQLAlchemy `.pyd` extensions.
- **PRD v2.0 Concurrency & Evaluation**: Non-blocking `asyncio.to_thread` retrieval + `asyncio.Semaphore(15)` (`G04`) and Golden Evaluation Suite (`backend/eval/run_eval.py`).

---

## Project Structure

```text
RoMi-chatbot/
├── backend/
│   ├── app/
│   │   ├── agent/          # RoMiAgent, AG-UI SSE streamer, A2UI builder, verifier
│   │   ├── auth/           # JWT sessions, RBAC, audit logging
│   │   ├── db/             # Pure sqlite3 connection, schema & migrations, models
│   │   ├── rag/            # OCR, ingestion, watcher, chunker, vector_store, bm25 (FTS5),
│   │   │                   # metadata_store, query_rewriter (HyDE), reranker, retriever, colpali
│   │   ├── config.py       # Pydantic settings (.env)
│   │   ├── lifecycle.py    # Document status transitions & separation of duties
│   │   └── main.py         # FastAPI endpoints
│   ├── eval/               # Golden RAG evaluation runner (Recall@5, MRR, Citations)
│   ├── scripts/            # bulk_upload.py for batch folder ingestion
│   ├── tests/              # Unit test suite (11 tests)
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── a2ui/           # Declarative A2UI surface renderer
│   │   ├── agui/           # AG-UI SSE client
│   │   ├── components/     # ReactBits (AuroraBackground, BlurText, SpotlightCard, ThinkingOrbs)
│   │   ├── App.tsx         # Workspace, Admin portal, Modals, Auth
│   │   └── index.css       # White glossy blur UI styles
│   └── package.json
└── docs/
    ├── SDD.md              # System Design Document
    └── UI-REVIEW.md        # 6-pillar visual audit
```

---

## Quick Start

### Prerequisites
- **Python 3.13** (`py -3.13`) and **`uv`**
- **Node.js 20+** and **`npm`**
- **[Ollama](https://ollama.com/)** running locally (`ollama serve`) with:
  ```powershell
  ollama pull llama3:latest
  ollama pull nomic-embed-text
  ```

### 1. Backend Setup
```powershell
cd backend
uv pip install --python "C:\Users\saisr\AppData\Local\Programs\Python\Python313\python.exe" -r requirements.txt
copy .env.example .env
py -3.13 -m uvicorn app.main:app --port 8000
```
Edit `backend/.env` to switch models (e.g., `OLLAMA_CHAT_MODEL=gemma4:latest` or `qwen3:8b`, `OLLAMA_EMBED_MODEL=bge-m3`).

### 2. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open **`http://localhost:5173/`** in your browser.

### 3. Batch Upload / Watch Folder
- **CLI Batch Upload**:
  ```powershell
  cd backend
  py -3.13 scripts/bulk_upload.py "C:\path\to\pdfs" --department Manufacturing
  ```
- **Hot-Folder Auto-Ingestion**: Drop `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.txt`, or `.md` files directly into `backend/data/watch_inbox/`.

---

## Verification

### Backend Unit Tests
```powershell
cd backend
py -3.13 -m unittest discover -s tests -v
```
Runs 11 unit tests covering ingestion stages/idempotency, query rewriting, parent-child chunking & SQLite `MetadataStore`, Admin soft-delete/restore/purge, 15-concurrent AG-UI requests, and golden RAG evaluation metrics.

### Frontend Production Build
```powershell
cd frontend
npm run build
```

---

## Branches
- **`main`**: Auto-approves uploaded documents for immediate Q&A across all authenticated users.
- **`approval`**: Enforces the manual approval workflow (`Pending approval → Approved / Draft`) with separation of duties (`AUTH-04`).
