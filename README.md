# RoMi — Enterprise Manufacturing Knowledge Intelligence

**RoMi** is an on-premises, hybrid-RAG knowledge assistant built for manufacturing and technical documentation. Designed for zero external API dependencies, it pairs a **declarative A2UI + AG-UI streaming interface** with **layout-aware OCR**, **hybrid semantic + keyword retrieval**, and **local Ollama models**.

---

## Architecture

```mermaid
flowchart LR
    U[Web UI · React + A2UI / AG-UI] --> API[FastAPI Backend]
    WF[Watch Folder] --> ING[Ingestion Pipeline]
    API --> ING
    API --> RET[Retrieval Pipeline]

    ING --> OCR[PyMuPDF + Docling OCR]
    OCR --> CHUNK[Parent-Child Chunking]
    CHUNK --> DB[(ChromaDB · SQLite FTS5 · MetadataStore)]

    RET --> QR[Query Rewriting + HyDE]
    QR --> DB
    DB --> RR[RRF Fusion + Reranker]
    RR --> LLM[Local Ollama LLM]
```

---

## Core Capabilities

- **100% Self-Hosted & Private**: All inference (`qwen3:8b`), embeddings (`bge-m3`), OCR, and storage run locally with zero external API calls.
- **AG-UI + A2UI Generative Interface**: Real-time SSE streaming with structured Markdown responses, clickable source citations, and on-demand PDF page rendering.
- **Multi-Format Ingestion & Hybrid OCR**: Supports PDF (PyMuPDF + Docling OCR), DOCX, XLSX, PPTX, TXT, and MD via manual upload, batch CLI, or automatic hot-folder ingestion.
- **Precision Hybrid Retrieval**: Combines query rewriting, HyDE, ChromaDB vector search, persistent SQLite FTS5 BM25, parent-child context expansion, and reranking.
- **Governance & Lifecycle Management**: Includes an Admin retention portal (3-day soft-delete & restore), audit logging, and answer feedback tracking.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | React, TypeScript, Vite, A2UI, AG-UI SSE |
| **Backend** | FastAPI, Python 3.13, SQLite (`sqlite3` + FTS5) |
| **RAG & OCR** | ChromaDB, PyMuPDF, Docling, `rank-bm25`, `Reranker` |
| **Models (Local)** | Ollama (`qwen3:8b`, `bge-m3`) |

---

## Quick Start

### 1. Pull Local Models
```powershell
ollama pull bge-m3
ollama pull qwen3:8b
```

### 2. Start Backend
```powershell
cd backend
uv pip install --python "C:\Users\saisr\AppData\Local\Programs\Python\Python313\python.exe" -r requirements.txt
copy .env.example .env
py -3.13 -m uvicorn app.main:app --port 8000
```

### 3. Start Frontend
```powershell
cd frontend
npm install
npm run dev
```
Open **`http://localhost:5173/`** in your browser.

---

## Branches
- **`main`**: Auto-approves uploaded documents for immediate Q&A.
- **`approval`**: Enforces manual document approval with separation of duties.
