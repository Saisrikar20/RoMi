# RoMi System Design Document (SDD)

## 1. Overview
This System Design Document translates **PRD v2.0** into the concrete architecture for **RoMi**, an on-premises, hybrid-RAG manufacturing knowledge assistant with A2UI streaming.

## 2. Architecture
- **Frontend (`frontend/`)**: React + TypeScript + Vite with an A2UI declarative renderer (`Column`, `Row`, `Card`, `Text`, `Button`, `List`, `Divider`, `Badge`), JWT session auth, chat interface, document upload/lifecycle management, and audit log viewer.
- **Backend (`backend/`)**: FastAPI with:
  - **Auth & RBAC (`app/auth/`)**: Short-lived JWT sessions with server-side revocation (`AUTH-02`), 6 roles (`Employee`, `Department manager`, `Document manager`, `Approver`, `System administrator`, `Auditor`), separation of duties (`AUTH-04`), and rate limiting/lockout (`AUTH-10`).
  - **Database (`app/db/`)**: SQLAlchemy async/sync models (PostgreSQL in production, SQLite for local/test) storing `users`, `sessions`, `documents`, `document_versions`, `audit_logs`, and `feedback_flags`.
  - **Ingestion & Hybrid OCR (`app/rag/ocr.py`, `app/rag/chunker.py`)**:
    - Validation (file type, size, empty/corrupt/password-protected/macro-enabled rejection `ING-04`).
    - Multi-format extraction: PDF (PyMuPDF fast text-layer + Docling layout/OCR fallback), DOCX, XLSX (sheet/header/unit preservation `ING-07`), PPTX (`ING-08`).
    - Page-level OCR confidence tracking (`ING-05`).
  - **Hybrid Retrieval (`app/rag/vector_store.py`, `app/rag/bm25.py`, `app/rag/retriever.py`)**:
    - ChromaDB vector search + BM25 keyword search, both filtered by `approval_status == "Approved"` and user's authorized departments.
    - Defense-in-depth (`AUTH-07`): Every retrieved chunk's `version_id` is re-verified against the database before prompt assembly.
  - **RoMi Agent & A2UI (`app/agent/romi.py`, `app/agent/a2ui_protocol.py`, `app/agent/verifier.py`)**:
    - Deterministic verification: checks that citations resolve to retrieved passages, enforces abstention when no approved/relevant context exists (`US-05`), and reports conflicts when two approved documents disagree (`US-12`).
    - Streams A2UI JSONL/SSE events to the frontend.

## 3. Document Lifecycle State Machine
```
Draft -> Processing -> Pending approval -> Approved -> Superseded | Obsolete | Withdrawn
                   \-> Failed | Quarantined
Pending approval --(reject)--> Draft
```
