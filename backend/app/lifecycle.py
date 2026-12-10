from datetime import datetime, timezone
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.auth.security import log_audit
from app.db.models import DocumentVersion

ALLOWED_TRANSITIONS = {
    "Draft": {"Processing"},
    "Processing": {"Pending approval", "Failed", "Quarantined"},
    "Pending approval": {"Approved", "Draft"},
    "Approved": {"Superseded", "Obsolete", "Withdrawn"},
    "Failed": {"Processing", "Draft"},
    "Quarantined": set(),
    "Superseded": set(),
    "Obsolete": set(),
    "Withdrawn": set(),
}


def transition_version_status(
    db: Session,
    version: DocumentVersion,
    new_status: str,
    actor_id: str,
    reason: str | None = None,
) -> DocumentVersion:
    allowed = ALLOWED_TRANSITIONS.get(version.approval_status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid lifecycle transition: {version.approval_status} -> {new_status}",
        )

    # AUTH-04: Separation of duties — uploader cannot approve their own version
    if new_status == "Approved" and version.uploaded_by == actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Separation of duties: uploader cannot approve their own version",
        )

    old_status = version.approval_status
    version.approval_status = new_status

    if new_status == "Approved":
        now = datetime.now(timezone.utc)
        version.approved_by = actor_id
        version.approved_at = now
        if not version.effective_date:
            version.effective_date = now

        # DOC-03: Atomic supersession of previous approved version
        if version.supersedes_version_id:
            prev = db.query(DocumentVersion).filter(DocumentVersion.id == version.supersedes_version_id).first()
            if prev and prev.approval_status == "Approved":
                prev.approval_status = "Superseded"
                log_audit(db, actor_id, "SUPERSEDE", "DocumentVersion", prev.id, {"superseded_by": version.id})

    db.commit()
    db.refresh(version)
    log_audit(
        db,
        actor_id,
        f"STATUS_{new_status.upper().replace(' ', '_')}",
        "DocumentVersion",
        version.id,
        {"from": old_status, "to": new_status, "reason": reason},
    )
    return version
