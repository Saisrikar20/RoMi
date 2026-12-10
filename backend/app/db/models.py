import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    roles = Column(JSON, default=list)  # e.g. ["Employee", "Approver"]
    departments = Column(JSON, default=list)  # e.g. ["Manufacturing", "Quality"]
    is_active = Column(Boolean, default=True)
    failed_login_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    policy_version = Column(Integer, default=1)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    revoked = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    last_active_at = Column(DateTime(timezone=True), default=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    user = relationship("User")


class Document(Base):
    __tablename__ = "documents"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String, nullable=False)
    department = Column(String, nullable=False, index=True)
    document_type = Column(String, default="SOP")
    created_at = Column(DateTime(timezone=True), default=utcnow)

    versions = relationship("DocumentVersion", back_populates="document", cascade="all, delete-orphan")


class DocumentVersion(Base):
    __tablename__ = "document_versions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    version_label = Column(String, nullable=False)
    original_filename = Column(String, nullable=False)
    storage_path = Column(String, nullable=False)
    sha256_checksum = Column(String, nullable=False, index=True)
    source_format = Column(String, nullable=False)
    machine_ids = Column(JSON, default=list)
    approval_status = Column(String, default="Draft", index=True)
    # Allowed: Draft, Processing, Pending approval, Approved, Superseded, Obsolete, Withdrawn, Quarantined, Failed
    effective_date = Column(DateTime(timezone=True), nullable=True)
    review_date = Column(DateTime(timezone=True), nullable=True)
    supersedes_version_id = Column(String, nullable=True)
    safety_critical = Column(Boolean, default=False)
    confidentiality_class = Column(String, default="Internal")
    access_policy = Column(JSON, default=dict)  # {"departments": [...], "roles": [...]}
    uploaded_by = Column(String, nullable=False)
    uploaded_at = Column(DateTime(timezone=True), default=utcnow)
    approved_by = Column(String, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    page_count = Column(Integer, default=0)
    ocr_applied = Column(Boolean, default=False)
    extraction_quality = Column(Float, default=1.0)
    failure_stage = Column(String, nullable=True)
    failure_reason = Column(String, nullable=True)

    document = relationship("Document", back_populates="versions")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    timestamp = Column(DateTime(timezone=True), default=utcnow, index=True)
    actor_id = Column(String, nullable=False)
    action = Column(String, nullable=False)
    target_type = Column(String, nullable=False)
    target_id = Column(String, nullable=False)
    details = Column(JSON, default=dict)


class FeedbackFlag(Base):
    __tablename__ = "feedback_flags"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, nullable=False)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    citations = Column(JSON, default=list)
    reason = Column(Text, nullable=True)
    status = Column(String, default="Open")
    created_at = Column(DateTime(timezone=True), default=utcnow)
