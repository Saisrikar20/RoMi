import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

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
from app.db.models import AuditLog, Document, DocumentVersion, FeedbackFlag, User
from app.lifecycle import transition_version_status
from app.rag.bm25 import BM25Index
from app.rag.chunker import chunk_pages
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
retriever = HybridRetriever(vector_store=vector_store, bm25_index=bm25_index)
romi_agent = RoMiAgent(retriever=retriever)


@app.on_event("startup")
def on_startup():
    init_db()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)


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


@app.get("/api/health")
def health():
    return {"status": "ok", "agent": "RoMi", "model": settings.ollama_chat_model}


@app.post("/api/auth/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == req.username).first():
        raise HTTPException(status_code=400, detail="Username already exists")
    user = User(
        username=req.username,
        password_hash=hash_password(req.password),
        roles=req.roles,
        departments=req.departments,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"id": user.id, "username": user.username, "roles": user.roles, "departments": user.departments}


@app.post("/api/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == req.username).first()
    now = datetime.now(timezone.utc)
    if user and user.locked_until:
        locked_until = user.locked_until.replace(tzinfo=timezone.utc) if user.locked_until.tzinfo is None else user.locked_until
        if now < locked_until:
            raise HTTPException(status_code=429, detail="Account locked due to repeated failed logins")

    if not user or not verify_password(req.password, user.password_hash):
        if user:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                log_audit(db, user.id, "ACCOUNT_LOCKOUT", "User", user.id, {"attempts": user.failed_login_attempts})
            db.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials")

    user.failed_login_attempts = 0
    user.locked_until = None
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
    db: Session = Depends(get_db),
):
    content = await file.read()
    checksum = hashlib.sha256(content).hexdigest()
    dup = db.query(DocumentVersion).filter(DocumentVersion.sha256_checksum == checksum).first()
    if dup:
        raise HTTPException(status_code=409, detail=f"Duplicate document checksum (matches version {dup.id})")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{checksum[:12]}_{Path(file.filename or 'doc').name}"
    dest = upload_dir / safe_name
    dest.write_bytes(content)

    doc = Document(title=title, department=department, document_type=document_type)
    db.add(doc)
    db.commit()
    db.refresh(doc)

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
    db.add(version)
    db.commit()
    db.refresh(version)

    try:
        extraction = extract_document(dest, max_bytes=settings.max_upload_mb * 1024 * 1024)
        chunks = chunk_pages(
            pages=extraction.pages,
            document_id=doc.id,
            version_id=version.id,
            title=doc.title,
            filename=version.original_filename,
            version_label=version.version_label,
            department=department,
            chunk_size=settings.chunk_size,
            overlap=settings.chunk_overlap,
        )
        vector_store.add_chunks(chunks)
        bm25_index.add_chunks(chunks)

        version.page_count = extraction.page_count
        version.ocr_applied = extraction.ocr_applied
        version.extraction_quality = extraction.extraction_quality
        version.approval_status = "Pending approval"
        db.commit()
        log_audit(db, user.id, "INGEST_SUCCESS", "DocumentVersion", version.id, {"chunks": len(chunks)})
    except Exception as exc:
        version.approval_status = "Failed"
        version.failure_stage = "extraction"
        version.failure_reason = str(exc)
        db.commit()
        log_audit(db, user.id, "INGEST_FAILED", "DocumentVersion", version.id, {"error": str(exc)})
        raise HTTPException(status_code=422, detail=f"Ingestion failed: {exc}") from exc

    return {
        "document_id": doc.id,
        "version_id": version.id,
        "approval_status": version.approval_status,
        "page_count": version.page_count,
        "ocr_applied": version.ocr_applied,
        "extraction_quality": version.extraction_quality,
    }


@app.get("/api/documents")
def list_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    versions = db.query(DocumentVersion).all()
    visible = []
    for v in versions:
        if user_can_access_policy(user, v.access_policy):
            visible.append(
                {
                    "version_id": v.id,
                    "document_id": v.document_id,
                    "title": v.document.title if v.document else "",
                    "department": v.document.department if v.document else "",
                    "version_label": v.version_label,
                    "approval_status": v.approval_status,
                    "ocr_applied": v.ocr_applied,
                    "extraction_quality": v.extraction_quality,
                    "uploaded_by": v.uploaded_by,
                }
            )
    return {"documents": visible}


@app.post("/api/documents/{version_id}/transition")
def transition_document(
    version_id: str,
    req: TransitionRequest,
    user: User = Depends(require_roles("Approver", "Document manager", "Department manager")),
    db: Session = Depends(get_db),
):
    version = db.query(DocumentVersion).filter(DocumentVersion.id == version_id).first()
    if not version or not user_can_access_policy(user, version.access_policy):
        # AUTH-08: Existence non-disclosure
        raise HTTPException(status_code=404, detail="Document version not found")
    updated = transition_version_status(db, version, req.new_status, actor_id=user.id, reason=req.reason)
    return {"version_id": updated.id, "approval_status": updated.approval_status}


@app.delete("/api/documents/{version_id}")
def delete_document_version(
    version_id: str,
    user: User = Depends(require_roles("Document manager", "System administrator")),
    db: Session = Depends(get_db),
):
    version = db.query(DocumentVersion).filter(DocumentVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Document version not found")
    vector_store.delete_version(version_id)
    bm25_index.delete_version(version_id)
    p = Path(version.storage_path)
    if p.exists():
        p.unlink()
    db.delete(version)
    db.commit()
    log_audit(db, user.id, "DELETE_VERSION", "DocumentVersion", version_id)
    return {"deleted": version_id}


@app.post("/api/chat")
async def chat(req: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log_audit(db, user.id, "CHAT_QUERY", "RoMi", user.id, {"query_len": len(req.message)})
    return StreamingResponse(
        romi_agent.stream_chat(db, user, req.message, include_historical=req.include_historical),
        media_type="text/event-stream",
    )


@app.post("/api/agui/chat")
async def agui_chat(req: AGUIRunRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = req.extract_query()
    log_audit(db, user.id, "CHAT_QUERY", "RoMi", user.id, {"query_len": len(query), "protocol": "ag-ui"})
    return StreamingResponse(
        stream_agui_chat(romi_agent, db, user, req),
        media_type="text/event-stream",
    )


@app.post("/api/feedback")
def submit_feedback(req: FeedbackRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    flag = FeedbackFlag(
        user_id=user.id,
        question=req.question,
        answer=req.answer,
        citations=req.citations,
        reason=req.reason,
    )
    db.add(flag)
    db.commit()
    db.refresh(flag)
    return {"flag_id": flag.id, "status": flag.status}


@app.get("/api/audit")
def get_audit_logs(
    user: User = Depends(require_roles("Auditor", "System administrator")),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(200).all()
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
