import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    dt = datetime.fromisoformat(val)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _fmt_dt(val: Optional[datetime]) -> Optional[str]:
    if val is None:
        return None
    if val.tzinfo is None:
        val = val.replace(tzinfo=timezone.utc)
    return val.isoformat()


@dataclass
class User:
    username: str
    password_hash: str
    roles: List[str] = field(default_factory=list)
    departments: List[str] = field(default_factory=list)
    is_active: bool = True
    failed_login_attempts: int = 0
    locked_until: Optional[datetime] = None
    policy_version: int = 1
    created_at: datetime = field(default_factory=utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "User":
        return cls(
            id=row["id"],
            username=row["username"],
            password_hash=row["password_hash"],
            roles=json.loads(row["roles"] or "[]"),
            departments=json.loads(row["departments"] or "[]"),
            is_active=bool(row["is_active"]),
            failed_login_attempts=int(row["failed_login_attempts"]),
            locked_until=_parse_dt(row["locked_until"]),
            policy_version=int(row["policy_version"]),
            created_at=_parse_dt(row["created_at"]) or utcnow(),
        )


@dataclass
class UserSession:
    user_id: str
    expires_at: datetime
    revoked: bool = False
    created_at: datetime = field(default_factory=utcnow)
    last_active_at: datetime = field(default_factory=utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "UserSession":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            revoked=bool(row["revoked"]),
            created_at=_parse_dt(row["created_at"]) or utcnow(),
            last_active_at=_parse_dt(row["last_active_at"]) or utcnow(),
            expires_at=_parse_dt(row["expires_at"]) or utcnow(),
        )


@dataclass
class Document:
    title: str
    department: str
    document_type: str = "SOP"
    created_at: datetime = field(default_factory=utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Document":
        return cls(
            id=row["id"],
            title=row["title"],
            department=row["department"],
            document_type=row["document_type"],
            created_at=_parse_dt(row["created_at"]) or utcnow(),
        )


@dataclass
class DocumentVersion:
    document_id: str
    version_label: str
    original_filename: str
    storage_path: str
    sha256_checksum: str
    source_format: str
    machine_ids: List[str] = field(default_factory=list)
    approval_status: str = "Draft"
    effective_date: Optional[datetime] = None
    review_date: Optional[datetime] = None
    supersedes_version_id: Optional[str] = None
    safety_critical: bool = False
    confidentiality_class: str = "Internal"
    access_policy: Dict[str, Any] = field(default_factory=dict)
    ocr_applied: bool = False
    extraction_quality: float = 1.0
    uploaded_by: Optional[str] = None
    deleted_at: Optional[datetime] = None
    purge_after: Optional[datetime] = None
    created_at: datetime = field(default_factory=utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "DocumentVersion":
        return cls(
            id=row["id"],
            document_id=row["document_id"],
            version_label=row["version_label"],
            original_filename=row["original_filename"],
            storage_path=row["storage_path"],
            sha256_checksum=row["sha256_checksum"],
            source_format=row["source_format"],
            machine_ids=json.loads(row["machine_ids"] or "[]"),
            approval_status=row["approval_status"],
            effective_date=_parse_dt(row["effective_date"]),
            review_date=_parse_dt(row["review_date"]),
            supersedes_version_id=row["supersedes_version_id"],
            safety_critical=bool(row["safety_critical"]),
            confidentiality_class=row["confidentiality_class"],
            access_policy=json.loads(row["access_policy"] or "{}"),
            ocr_applied=bool(row["ocr_applied"]),
            extraction_quality=float(row["extraction_quality"]),
            uploaded_by=row["uploaded_by"],
            deleted_at=_parse_dt(row["deleted_at"]) if "deleted_at" in row.keys() else None,
            purge_after=_parse_dt(row["purge_after"]) if "purge_after" in row.keys() else None,
            created_at=_parse_dt(row["created_at"]) or utcnow(),
        )


@dataclass
class AuditLog:
    action: str
    actor_id: Optional[str] = None
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "AuditLog":
        return cls(
            id=row["id"],
            timestamp=_parse_dt(row["timestamp"]) or utcnow(),
            actor_id=row["actor_id"],
            action=row["action"],
            target_type=row["target_type"],
            target_id=row["target_id"],
            details=json.loads(row["details"] or "{}"),
        )


@dataclass
class FeedbackFlag:
    user_id: str
    question: str
    answer: str
    citations: List[Dict[str, Any]] = field(default_factory=list)
    reason: Optional[str] = None
    status: str = "Open"
    created_at: datetime = field(default_factory=utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "FeedbackFlag":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            question=row["question"],
            answer=row["answer"],
            citations=json.loads(row["citations"] or "[]"),
            reason=row["reason"],
            status=row["status"],
            created_at=_parse_dt(row["created_at"]) or utcnow(),
        )
