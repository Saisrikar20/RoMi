# RoMi — Enterprise Manufacturing Knowledge Intelligence System

**RoMi** is an on-premises, hybrid-RAG manufacturing knowledge assistant built with **A2UI (Agent-to-User Interface)**, **Docling + PyMuPDF + Tesseract OCR**, **ChromaDB + BM25 hybrid retrieval**, **PostgreSQL/SQLite RBAC & document governance**, and **local Ollama models**.

Designed following **PRD v2.0 (Production Specification)** using a **Waterfall** engineering workflow:
1. **Requirements & Specification** (`IMPLEMENTATION_PLAN.md` & PRD v2.0)
2. **System Design** ([`docs/SDD.md`](docs/SDD.md))
3. **Implementation** (`backend/` & `frontend/`)
4. **Verification & Testing** (`pytest` acceptance & security suites + `npm run build`)

---

## Key Capabilities

- **Zero External APIs (Self-Hosted)**: All inference, embeddings, and OCR run locally via Ollama, Docling, and PyMuPDF.
- **A2UI Generative UI**: RoMi streams declarative A2UI JSON surfaces (`surfaceUpdate`, `dataModelUpdate`, `beginRendering`) to a React A2UI renderer for interactive answer cards, citations, abstention notices, and follow-up actions.
- **Hybrid Retrieval + Defense-in-Depth RBAC**:
  - Vector search (ChromaDB) + keyword search (BM25) with department & approval-status filtering.
  - Pre-prompt PostgreSQL/SQLite policy re-verification (`AUTH-07`) and existence non-disclosure (`AUTH-08`).
- **Document Lifecycle & Governance**:
  - Full state machine: `Draft → Processing → Pending approval → Approved → Superseded | Obsolete | Withdrawn` (plus `Failed` / `Quarantined`).
  - Separation of duties (`AUTH-04`): uploaders cannot approve their own versions.
  - Atomic supersession (`DOC-03`) and conflict reporting (`DOC-08`).
- **Multi-Format Ingestion & Hybrid OCR**:
  - Supports **PDF** (Docling primary, PyMuPDF text-layer fallback, OCR for scanned pages), **DOCX**, **XLSX** (preserving sheet, header, unit, and formula context), and **PPTX**.
  - Deterministic answer verification, citation resolution, and safe abstention (`G02`, `US-05`).

---

## Quick Start

### Prerequisites
- **Python 3.11+**
- **Node.js 20+**
- **Ollama** running locally (`ollama serve`) with a chat model (e.g., `llama3.2`) and embedding model (`nomic-embed-text`).

### 1. Backend Setup
```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```

### 3. Run Automated Tests
```powershell
cd backend
pytest -v
```
