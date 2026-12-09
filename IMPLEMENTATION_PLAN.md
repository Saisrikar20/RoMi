# RoMi Chatbot — A2UI + RAG + Hybrid OCR Implementation Plan

## Goal Description
Build **RoMi**, an intelligent chatbot powered by the **A2UI (Agent-to-User Interface)** declarative UI protocol (`a2ui-project/a2ui`), a **RAG (Retrieval-Augmented Generation)** pipeline with **hybrid OCR** (**PyMuPDF** + **Docling**), **ChromaDB** for persistent vector storage, and **local Ollama models** for chat and embeddings.

Instead of returning only plain text, RoMi streams **A2UI JSON surfaces** to a **React (TypeScript + Vite)** frontend so the agent can dynamically render rich, interactive UI components—such as structured answer cards, expandable source citations, document upload/status widgets, and follow-up action buttons—alongside conversational responses.

---

## Architecture Overview

```mermaid
flowchart LR
    U[User] --> FE[React + Vite Frontend\nA2UI Renderer]
    FE -- "POST /api/chat (SSE)" --> API[FastAPI Backend]
    FE -- "POST /api/documents/upload" --> API

    subgraph Backend
        API --> RoMi[RoMi Agent\nOllama Chat + A2UI Builder]
        RoMi --> RET[RAG Retriever]
        RET --> VDB[(ChromaDB\nPersistent Vector Store)]

        API --> ING[Ingestion Pipeline]
        ING --> OCR[Hybrid OCR\nPyMuPDF + Docling]
        OCR --> CHK[Markdown-Aware Chunker]
        CHK --> EMB[Ollama Embeddings]
        EMB --> VDB
    end
```

---

## Proposed Changes

### 1. Project & Configuration (`backend/`)

#### [NEW] [`.env.example`](file:///g:/RoMi-chatbot/backend/.env.example)
Environment configuration for local Ollama models and storage paths:
- `OLLAMA_BASE_URL=http://localhost:11434`
- `OLLAMA_CHAT_MODEL=llama3.2` (configurable to any local Ollama model, e.g. `qwen2.5`, `deepseek-r1`)
- `OLLAMA_EMBED_MODEL=nomic-embed-text`
- `CHROMA_PERSIST_DIR=./data/chroma`
- `UPLOAD_DIR=./data/uploads`

#### [NEW] [`requirements.txt`](file:///g:/RoMi-chatbot/backend/requirements.txt)
- `fastapi`, `uvicorn[standard]`, `python-multipart`, `pydantic-settings`
- `pymupdf` (fast digital PDF text & image detection)
- `docling` (layout-aware parsing, table extraction, and OCR for scanned PDFs/images)
- `chromadb`, `ollama`
- `pytest`, `httpx` (for automated tests)

#### [NEW] [`app/config.py`](file:///g:/RoMi-chatbot/backend/app/config.py)
Pydantic `BaseSettings` class loading `.env` with sensible defaults.

---

### 2. Hybrid OCR & RAG Pipeline (`backend/app/rag/`)

#### [NEW] [`app/rag/ocr.py`](file:///g:/RoMi-chatbot/backend/app/rag/ocr.py)
Hybrid document & OCR extractor:
1. **Digital PDF Fast Path (PyMuPDF)**: Inspects each page with `fitz`. If the page has sufficient selectable text (e.g. > 50 chars and low image-to-page ratio), extracts text directly in milliseconds.
2. **Scanned PDF / Image / Complex Layout Path (Docling)**: If a PDF page is scanned (little/no selectable text) or the input is an image (`.png`, `.jpg`, `.jpeg`, `.tiff`, `.webp`), routes it through **Docling** (`DocumentConverter`) to perform layout-aware OCR and preserve tables/headings as clean Markdown.
3. **Plain Text / Markdown**: Reads `.txt` and `.md` files directly.

#### [NEW] [`app/rag/chunker.py`](file:///g:/RoMi-chatbot/backend/app/rag/chunker.py)
- Splits extracted Markdown/text into overlapping chunks (default `chunk_size=800`, `overlap=150`) while preserving metadata: `doc_id`, `filename`, `page_number`, `ocr_engine` (`pymupdf` | `docling` | `text`).

#### [NEW] [`app/rag/vector_store.py`](file:///g:/RoMi-chatbot/backend/app/rag/vector_store.py)
- Wraps `chromadb.PersistentClient` and `ollama.Client().embeddings(...)`.
- Provides `add_chunks()`, `query(text, top_k=5)`, `list_documents()`, and `delete_document(doc_id)`.

#### [NEW] [`app/rag/retriever.py`](file:///g:/RoMi-chatbot/backend/app/rag/retriever.py)
- Queries ChromaDB, formats retrieved chunks with relevance scores and source metadata, and returns structured `SourceCitation` objects for both the LLM context and A2UI citation cards.

---

### 3. RoMi Agent & A2UI Protocol (`backend/app/agent/`)

#### [NEW] [`app/agent/a2ui_protocol.py`](file:///g:/RoMi-chatbot/backend/app/agent/a2ui_protocol.py)
Helper builders for **A2UI** declarative JSON messages:
- `surfaceUpdate` (components from the standard catalog: `Column`, `Row`, `Card`, `Text`, `Button`, `List`, `Divider`)
- `dataModelUpdate` (populating bound values like answer text, citation list, document status)
- `beginRendering` (signaling the client to render a surface)
- `deleteSurface` (cleanup)

#### [NEW] [`app/agent/romi.py`](file:///g:/RoMi-chatbot/backend/app/agent/romi.py)
The **RoMi** agent:
- System prompt defining RoMi's persona (helpful, grounded in retrieved documents, transparent about sources).
- Retrieves top-k relevant chunks from `Retriever` for the user's query.
- Streams the response from Ollama (`ollama.AsyncClient.chat(..., stream=True)`), emitting A2UI `dataModelUpdate` / `surfaceUpdate` events over SSE so the UI updates live, followed by a structured **Sources & Citations** A2UI card and **Suggested Follow-up** action buttons.
- Handles A2UI `userAction` payloads (e.g., clicking a follow-up button or "Show full chunk" button).

---

### 4. FastAPI Server (`backend/app/main.py`)

#### [NEW] [`app/main.py`](file:///g:/RoMi-chatbot/backend/app/main.py)
- `GET /api/health` — checks Ollama connectivity and ChromaDB status.
- `POST /api/documents/upload` — accepts PDF, image, TXT, or MD files; runs hybrid OCR + chunking + embedding; returns document metadata.
- `GET /api/documents` — lists indexed documents.
- `DELETE /api/documents/{doc_id}` — removes document chunks from ChromaDB.
- `POST /api/chat` — accepts `{ message, surface_action?, history }` and returns an `EventSourceResponse` (SSE) streaming A2UI JSON messages.

---

### 5. React + A2UI Frontend (`frontend/`)

#### [NEW] `frontend/` (Vite + React + TypeScript)
- `src/a2ui/A2UIRenderer.tsx`: Lightweight, spec-compliant A2UI React renderer mapping A2UI component definitions (`Column`, `Row`, `Card`, `Text`, `Button`, `List`, `Divider`) and `dataModel` bindings to styled React components, dispatching `userAction` events back to RoMi.
- `src/components/ChatPanel.tsx`: Conversational UI for **RoMi** with streaming A2UI surface rendering.
- `src/components/DocumentSidebar.tsx`: Drag-and-drop file upload (PDFs, images, docs), OCR/indexing status, and indexed document management.
- `src/App.tsx`: Main layout combining the Document Sidebar and RoMi Chat Panel.

---

## Verification Plan

### Automated Tests
1. **Backend Unit & Integration Tests**:
   ```powershell
   cd g:\RoMi-chatbot\backend
   pytest -v
   ```
   - Test `chunker.py` metadata preservation and overlap logic.
   - Test `a2ui_protocol.py` message structure (`surfaceUpdate`, `dataModelUpdate`, `beginRendering`).
   - Test `ocr.py` routing (digital PDF -> PyMuPDF, image/scanned -> Docling).
   - Test FastAPI endpoints (`/api/health`, `/api/documents`) with `TestClient`.
2. **Frontend Build**:
   ```powershell
   cd g:\RoMi-chatbot\frontend
   npm run build
   ```

### Manual Verification
1. Start Ollama locally (`ollama serve`) and ensure a chat model (e.g. `llama3.2`) and embedding model (`nomic-embed-text`) are pulled.
2. Start the backend (`uvicorn app.main:app --reload`) and frontend (`npm run dev`).
3. Upload a digital PDF and a scanned PDF/image via the Document Sidebar, verify OCR extraction succeeds, and ask RoMi questions about the uploaded content.
4. Verify RoMi streams A2UI answer cards, clickable source citations, and follow-up action buttons.
