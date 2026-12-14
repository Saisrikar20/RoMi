import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from app.agent.agui import AGUIRunRequest, stream_agui_chat
from app.agent.romi import RoMiAgent
from app.auth.security import (
    create_session_token,
    get_current_user,
    hash_password,
    log_audit,
    require_roles,
    revoke_session,
    user_can_access_policy,
    verify_password,
)
from app.config import settings
from app.db.database import get_db, init_db
from app.db.models import AuditLog, Document, DocumentVersion, FeedbackFlag, User, _fmt_dt
from app.lifecycle import transition_version_status
from app.rag.bm25 import BM25Index
from app.rag.chunker import chunk_pages, chunk_parent_child
from app.rag.metadata_store import MetadataStore
from app.rag.ocr import extract_document
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import VectorStore

app = FastAPI(title="RoMi — Enterprise Manufacturing Knowledge Intelligence System", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

vector_store = VectorStore()
bm25_index = BM25Index()
metadata_store = MetadataStore()
retriever = HybridRetriever(vector_store=vector_store, bm25_index=bm25_index, metadata_store=metadata_store)
romi_agent = RoMiAgent(retriever=retriever)


@app.on_event("startup")
async def on_startup():
    init_db()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    from app.rag.watcher import start_watch_folder
    start_watch_folder(vector_store, bm25_index, metadata_store)


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    roles: List[str] = ["Employee"]
    departments: List[str] = ["Manufacturing"]


class TransitionRequest(BaseModel):
    new_status: str
    reason: Optional[str] = None


class ChatRequest(BaseModel):
    message: str
    include_historical: bool = False


class FeedbackRequest(BaseModel):
    question: str
    answer: str
    citations: List[dict] = []
    reason: Optional[str] = None


class FeedbackUpdateRequest(BaseModel):
    status: str


@app.get("/api/health")
def health():
    return {"status": "ok", "agent": "RoMi", "model": settings.ollama_chat_model}


@app.post("/api/auth/register")
def register(req: RegisterRequest, db: sqlite3.Connection = Depends(get_db)):
    if db.execute("SELECT 1 FROM users WHERE username = ?", (req.username,)).fetchone():
        raise HTTPException(status_code=400, detail="Username already exists")
    user = User(
        username=req.username,
        password_hash=hash_password(req.password),
        roles=req.roles,
        departments=req.departments,
    )
    db.execute(
        """
        INSERT INTO users (id, username, password_hash, roles, departments, is_active, failed_login_attempts, locked_until, policy_version, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user.id,
            user.username,
            user.password_hash,
            json.dumps(user.roles),
            json.dumps(user.departments),
            1,
            0,
            None,
            user.policy_version,
            _fmt_dt(user.created_at),
        ),
    )
    db.commit()
    return {"id": user.id, "username": user.username, "roles": user.roles, "departments": user.departments}


@app.post("/api/auth/login")
def login(req: LoginRequest, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT * FROM users WHERE username = ?", (req.username,)).fetchone()
    user = User.from_row(row) if row else None
    now = datetime.now(timezone.utc)
    if user and user.locked_until:
        locked_until = user.locked_until.replace(tzinfo=timezone.utc) if user.locked_until.tzinfo is None else user.locked_until
        if now < locked_until:
            raise HTTPException(status_code=429, detail="Account locked due to repeated failed logins")

    if not user or not verify_password(req.password, user.password_hash):
        if user:
            attempts = user.failed_login_attempts + 1
            locked_until_val = _fmt_dt(now + timedelta(minutes=settings.lockout_minutes)) if attempts >= settings.max_failed_logins else _fmt_dt(user.locked_until)
            db.execute(
                "UPDATE users SET failed_login_attempts = ?, locked_until = ? WHERE id = ?",
                (attempts, locked_until_val, user.id),
            )
            if attempts >= settings.max_failed_logins:
                log_audit(db, user.id, "ACCOUNT_LOCKOUT", "User", user.id, {"attempts": attempts})
            db.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials")

    db.execute("UPDATE users SET failed_login_attempts = 0, locked_until = NULL WHERE id = ?", (user.id,))
    db.commit()
    token = create_session_token(db, user)
    log_audit(db, user.id, "LOGIN", "User", user.id)
    return {"access_token": token, "token_type": "bearer", "user": {"id": user.id, "username": user.username, "roles": user.roles, "departments": user.departments}}


@app.post("/api/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(...),
    department: str = Form(...),
    version_label: str = Form("1.0"),
    document_type: str = Form("SOP"),
    safety_critical: bool = Form(False),
    supersedes_version_id: Optional[str] = Form(None),
    user: User = Depends(require_roles("Document manager", "Department manager")),
    db: sqlite3.Connection = Depends(get_db),
):
    content = await file.read()
    checksum = hashlib.sha256(content).hexdigest()
    dup = db.execute("SELECT id FROM document_versions WHERE sha256_checksum = ?", (checksum,)).fetchone()
    if dup:
        raise HTTPException(status_code=409, detail=f"Duplicate document checksum (matches version {dup['id']})")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{checksum[:12]}_{Path(file.filename or 'doc').name}"
    dest = upload_dir / safe_name
    dest.write_bytes(content)

    doc = Document(title=title, department=department, document_type=document_type)
    db.execute(
        "INSERT INTO documents (id, title, department, document_type, created_at) VALUES (?, ?, ?, ?, ?)",
        (doc.id, doc.title, doc.department, doc.document_type, _fmt_dt(doc.created_at)),
    )

    version = DocumentVersion(
        document_id=doc.id,
        version_label=version_label,
        original_filename=file.filename or safe_name,
        storage_path=str(dest),
        sha256_checksum=checksum,
        source_format=dest.suffix.lower().lstrip("."),
        approval_status="Processing",
        supersedes_version_id=supersedes_version_id,
        safety_critical=safety_critical,
        access_policy={"departments": [department]},
        uploaded_by=user.id,
    )
    db.execute(
        """
        INSERT INTO document_versions (
            id, document_id, version_label, original_filename, storage_path, sha256_checksum,
            source_format, machine_ids, approval_status, supersedes_version_id, safety_critical,
            confidentiality_class, access_policy, ocr_applied, extraction_quality, uploaded_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            version.id,
            version.document_id,
            version.version_label,
            version.original_filename,
            version.storage_path,
            version.sha256_checksum,
            version.source_format,
            json.dumps(version.machine_ids),
            version.approval_status,
            version.supersedes_version_id,
            1 if version.safety_critical else 0,
            version.confidentiality_class,
            json.dumps(version.access_policy),
            0,
            1.0,
            version.uploaded_by,
            _fmt_dt(version.created_at),
        ),
    )
    db.commit()

    try:
        extraction = extract_document(dest, max_bytes=settings.max_upload_mb * 1024 * 1024)
        parents, children = chunk_parent_child(
            pages=extraction.pages,
            document_id=doc.id,
            version_id=version.id,
            title=doc.title,
            filename=version.original_filename,
            version_label=version.version_label,
            department=department,
        )
        metadata_store.upsert_chunks(parents, children)
        vector_store.add_chunks(children)
        bm25_index.add_chunks(children)
        chunks = children

        version.ocr_applied = extraction.ocr_applied
        version.extraction_quality = extraction.extraction_quality
        version.approval_status = "Approved"
        db.execute(
            "UPDATE document_versions SET ocr_applied = ?, extraction_quality = ?, approval_status = ? WHERE id = ?",
            (1 if version.ocr_applied else 0, version.extraction_quality, version.approval_status, version.id),
        )
        db.commit()
        log_audit(db, user.id, "INGEST_SUCCESS", "DocumentVersion", version.id, {"chunks": len(chunks)})
    except Exception as exc:
        version.approval_status = "Failed"
        db.execute("UPDATE document_versions SET approval_status = 'Failed' WHERE id = ?", (version.id,))
        db.commit()
        log_audit(db, user.id, "INGEST_FAILED", "DocumentVersion", version.id, {"error": str(exc)})
        raise HTTPException(status_code=422, detail=f"Ingestion failed: {exc}") from exc

    return {
        "document_id": doc.id,
        "version_id": version.id,
        "approval_status": version.approval_status,
        "page_count": extraction.page_count,
        "ocr_applied": version.ocr_applied,
        "extraction_quality": version.extraction_quality,
    }


@app.get("/api/documents")
def list_documents(user: User = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute(
        """
        SELECT dv.*, d.title AS doc_title, d.department AS doc_department
        FROM document_versions dv
        LEFT JOIN documents d ON d.id = dv.document_id
        WHERE dv.approval_status != 'Pending deletion'
        """
    ).fetchall()
    visible = []
    for row in rows:
        v = DocumentVersion.from_row(row)
        visible.append(
            {
                "version_id": v.id,
                "document_id": v.document_id,
                "title": row["doc_title"] or "",
                "department": row["doc_department"] or "",
                "version_label": v.version_label,
                "approval_status": v.approval_status,
                "ocr_applied": v.ocr_applied,
                "extraction_quality": v.extraction_quality,
                "uploaded_by": v.uploaded_by,
            }
        )
    return {"documents": visible}


@app.get("/api/documents/{version_id}/preview")
def preview_document(
    version_id: str,
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        """
        SELECT dv.*, d.title AS doc_title, d.department AS doc_department, d.document_type AS doc_type
        FROM document_versions dv
        LEFT JOIN documents d ON d.id = dv.document_id
        WHERE dv.id = ?
        """,
        (version_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document version not found")
    v = DocumentVersion.from_row(row)
    preview_chunks: List[dict] = []
    p = Path(v.storage_path)
    if p.exists():
        try:
            extraction = extract_document(p, max_bytes=settings.max_upload_mb * 1024 * 1024)
            chunks = chunk_pages(
                pages=extraction.pages,
                document_id=v.document_id,
                version_id=v.id,
                title=row["doc_title"] or "",
                filename=v.original_filename,
                version_label=v.version_label,
                department=row["doc_department"] or "",
                chunk_size=settings.chunk_size,
                overlap=settings.chunk_overlap,
            )
            preview_chunks = [
                {"chunk_id": c.chunk_id, "page_number": c.page_number, "text": c.text}
                for c in chunks[:5]
            ]
        except Exception:
            preview_chunks = []
    return {
        "version_id": v.id,
        "document_id": v.document_id,
        "title": row["doc_title"] or "",
        "department": row["doc_department"] or "",
        "document_type": row["doc_type"] or "SOP",
        "version_label": v.version_label,
        "original_filename": v.original_filename,
        "approval_status": v.approval_status,
        "ocr_applied": v.ocr_applied,
        "extraction_quality": v.extraction_quality,
        "chunks": preview_chunks,
    }


@app.get("/api/documents/{version_id}/download")
def download_document(
    version_id: str,
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute("SELECT * FROM document_versions WHERE id = ?", (version_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document version not found")
    v = DocumentVersion.from_row(row)
    p = Path(v.storage_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Stored file not found")
    return FileResponse(path=str(p), filename=v.original_filename)


@app.get("/api/documents/{version_id}/page/{page_number}")
def render_document_page(
    version_id: str,
    page_number: int,
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute("SELECT * FROM document_versions WHERE id = ?", (version_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document version not found")
    v = DocumentVersion.from_row(row)
    p = Path(v.storage_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Stored file not found")
    if v.source_format.lower() != "pdf" and p.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Page rendering is only supported for PDF documents")

    import pymupdf

    with pymupdf.open(str(p)) as doc:
        if page_number < 1 or page_number > len(doc):
            raise HTTPException(status_code=404, detail="Page number out of range")
        page = doc[page_number - 1]
        pix = page.get_pixmap(dpi=150)
        png_bytes = pix.tobytes("png")
    return Response(content=png_bytes, media_type="image/png")


@app.post("/api/documents/{version_id}/transition")
def transition_document(
    version_id: str,
    req: TransitionRequest,
    user: User = Depends(require_roles("Approver", "Document manager", "Department manager")),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute("SELECT * FROM document_versions WHERE id = ?", (version_id,)).fetchone()
    version = DocumentVersion.from_row(row) if row else None
    if not version or not user_can_access_policy(user, version.access_policy):
        # AUTH-08: Existence non-disclosure
        raise HTTPException(status_code=404, detail="Document version not found")
    updated = transition_version_status(db, version, req.new_status, actor_id=user.id, reason=req.reason)
    return {"version_id": updated.id, "approval_status": updated.approval_status}


def _hard_delete_version(db: sqlite3.Connection, version: DocumentVersion) -> None:
    vector_store.delete_version(version.id)
    bm25_index.delete_version(version.id)
    metadata_store.delete_by_version(version.id)
    p = Path(version.storage_path)
    if p.exists():
        p.unlink()
    db.execute("DELETE FROM document_versions WHERE id = ?", (version.id,))
    remaining = db.execute(
        "SELECT 1 FROM document_versions WHERE document_id = ? LIMIT 1",
        (version.document_id,),
    ).fetchone()
    if not remaining:
        db.execute("DELETE FROM documents WHERE id = ?", (version.document_id,))


@app.delete("/api/documents/{version_id}")
def delete_document_version(
    version_id: str,
    permanent: bool = False,
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute("SELECT * FROM document_versions WHERE id = ?", (version_id,)).fetchone()
    version = DocumentVersion.from_row(row) if row else None
    if not version:
        raise HTTPException(status_code=404, detail="Document version not found")
    if permanent:
        _hard_delete_version(db, version)
        db.commit()
        log_audit(db, user.id, "HARD_DELETE_VERSION", "DocumentVersion", version_id)
        return {"deleted": version_id, "permanent": True}

    vector_store.delete_version(version_id)
    bm25_index.delete_version(version_id)
    now = datetime.now(timezone.utc)
    purge_after = now + timedelta(days=3)
    db.execute(
        "UPDATE document_versions SET approval_status = 'Pending deletion', deleted_at = ?, purge_after = ? WHERE id = ?",
        (_fmt_dt(now), _fmt_dt(purge_after), version_id),
    )
    db.commit()
    log_audit(db, user.id, "SOFT_DELETE_VERSION", "DocumentVersion", version_id, {"purge_after": _fmt_dt(purge_after)})
    return {"deleted": version_id, "approval_status": "Pending deletion", "purge_after": _fmt_dt(purge_after)}


@app.post("/api/documents/{version_id}/restore")
def restore_document_version(
    version_id: str,
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        """
        SELECT dv.*, d.title AS doc_title, d.department AS doc_department
        FROM document_versions dv
        LEFT JOIN documents d ON d.id = dv.document_id
        WHERE dv.id = ?
        """,
        (version_id,),
    ).fetchone()
    version = DocumentVersion.from_row(row) if row else None
    if not version:
        raise HTTPException(status_code=404, detail="Document version not found")
    if version.approval_status != "Pending deletion":
        raise HTTPException(status_code=409, detail="Document is not pending deletion")
    now = datetime.now(timezone.utc)
    if version.purge_after and now > version.purge_after:
        raise HTTPException(status_code=410, detail="Grace period expired; document cannot be restored")

    p = Path(version.storage_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Stored file not found for re-indexing")

    extraction = extract_document(p, max_bytes=settings.max_upload_mb * 1024 * 1024)
    parents, children = chunk_parent_child(
        pages=extraction.pages,
        document_id=version.document_id,
        version_id=version.id,
        title=row["doc_title"] or "",
        filename=version.original_filename,
        version_label=version.version_label,
        department=row["doc_department"] or "",
    )
    metadata_store.upsert_chunks(parents, children)
    vector_store.add_chunks(children)
    bm25_index.add_chunks(children)

    db.execute(
        "UPDATE document_versions SET approval_status = 'Approved', deleted_at = NULL, purge_after = NULL WHERE id = ?",
        (version_id,),
    )
    db.commit()
    log_audit(db, user.id, "RESTORE_VERSION", "DocumentVersion", version_id)
    return {"restored": version_id, "approval_status": "Approved"}


@app.get("/api/admin/documents")
def admin_list_documents(
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        """
        SELECT dv.*, d.title AS doc_title, d.department AS doc_department
        FROM document_versions dv
        LEFT JOIN documents d ON d.id = dv.document_id
        ORDER BY dv.created_at DESC
        """
    ).fetchall()
    docs = []
    for row in rows:
        v = DocumentVersion.from_row(row)
        docs.append(
            {
                "version_id": v.id,
                "document_id": v.document_id,
                "title": row["doc_title"] or "",
                "department": row["doc_department"] or "",
                "version_label": v.version_label,
                "approval_status": v.approval_status,
                "deleted_at": _fmt_dt(v.deleted_at),
                "purge_after": _fmt_dt(v.purge_after),
                "uploaded_by": v.uploaded_by,
            }
        )
    return {"documents": docs}


@app.post("/api/admin/purge-expired")
def admin_purge_expired(
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    rows = db.execute(
        "SELECT * FROM document_versions WHERE approval_status = 'Pending deletion' AND purge_after IS NOT NULL"
    ).fetchall()
    purged_ids: List[str] = []
    for row in rows:
        v = DocumentVersion.from_row(row)
        if v.purge_after and v.purge_after <= now:
            _hard_delete_version(db, v)
            purged_ids.append(v.id)
    db.commit()
    log_audit(db, user.id, "PURGE_EXPIRED", "DocumentVersion", ",".join(purged_ids) or "none", {"count": len(purged_ids)})
    return {"purged": purged_ids, "count": len(purged_ids)}


@app.post("/api/chat")
async def chat(req: ChatRequest, user: User = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    log_audit(db, user.id, "CHAT_QUERY", "RoMi", user.id, {"query_len": len(req.message)})
    return StreamingResponse(
        romi_agent.stream_chat(db, user, req.message, include_historical=req.include_historical),
        media_type="text/event-stream",
    )


@app.post("/api/agui/chat")
async def agui_chat(req: AGUIRunRequest, user: User = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    query = req.extract_query()
    log_audit(db, user.id, "CHAT_QUERY", "RoMi", user.id, {"query_len": len(query), "protocol": "ag-ui"})
    return StreamingResponse(
        stream_agui_chat(romi_agent, db, user, req),
        media_type="text/event-stream",
    )


@app.post("/api/feedback")
def submit_feedback(req: FeedbackRequest, user: User = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    flag = FeedbackFlag(
        user_id=user.id,
        question=req.question,
        answer=req.answer,
        citations=req.citations,
        reason=req.reason,
    )
    db.execute(
        """
        INSERT INTO feedback_flags (id, user_id, question, answer, citations, reason, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            flag.id,
            flag.user_id,
            flag.question,
            flag.answer,
            json.dumps(flag.citations),
            flag.reason,
            flag.status,
            _fmt_dt(flag.created_at),
        ),
    )
    db.commit()
    return {"flag_id": flag.id, "status": flag.status}


@app.get("/api/feedback")
def list_feedback(user: User = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT * FROM feedback_flags ORDER BY created_at DESC LIMIT 200").fetchall()
    flags = [FeedbackFlag.from_row(r) for r in rows]
    return {
        "feedback": [
            {
                "id": f.id,
                "user_id": f.user_id,
                "question": f.question,
                "answer": f.answer,
                "citations": f.citations,
                "reason": f.reason,
                "status": f.status,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f in flags
        ]
    }


@app.patch("/api/feedback/{flag_id}")
def update_feedback_status(
    flag_id: str,
    req: FeedbackUpdateRequest,
    user: User = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    if req.status not in {"Open", "Resolved", "Dismissed"}:
        raise HTTPException(status_code=400, detail="Invalid status; must be Open, Resolved, or Dismissed")
    row = db.execute("SELECT id FROM feedback_flags WHERE id = ?", (flag_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Feedback flag not found")
    db.execute("UPDATE feedback_flags SET status = ? WHERE id = ?", (req.status, flag_id))
    db.commit()
    return {"flag_id": flag_id, "status": req.status}


@app.get("/api/metrics")
def get_metrics(user: User = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    req_count = db.execute("SELECT COUNT(*) FROM audit_logs WHERE action = 'CHAT_QUERY'").fetchone()[0]
    doc_count = db.execute("SELECT COUNT(*) FROM document_versions").fetchone()[0]
    fb_count = db.execute("SELECT COUNT(*) FROM feedback_flags").fetchone()[0]
    return {
        "request_count": req_count,
        "document_count": doc_count,
        "feedback_count": fb_count,
    }


@app.get("/api/audit")
def get_audit_logs(
    user: User = Depends(require_roles("Auditor", "System administrator")),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute("SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT 200").fetchall()
    logs = [AuditLog.from_row(r) for r in rows]
    return {
        "audit_logs": [
            {
                "id": l.id,
                "timestamp": l.timestamp.isoformat() if l.timestamp else None,
                "actor_id": l.actor_id,
                "action": l.action,
                "target_type": l.target_type,
                "target_id": l.target_id,
                "details": l.details,
            }
            for l in logs
        ]
    }
