import sqlite3
from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.auth.security import log_audit
from app.db.models import DocumentVersion, _fmt_dt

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
    db: sqlite3.Connection,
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
        if not version.effective_date:
            version.effective_date = now

        # DOC-03: Atomic supersession of previous approved version
        if version.supersedes_version_id:
            prev_row = db.execute(
                "SELECT * FROM document_versions WHERE id = ?",
                (version.supersedes_version_id,),
            ).fetchone()
            if prev_row and prev_row["approval_status"] == "Approved":
                db.execute(
                    "UPDATE document_versions SET approval_status = 'Superseded' WHERE id = ?",
                    (prev_row["id"],),
                )
                log_audit(db, actor_id, "SUPERSEDE", "DocumentVersion", prev_row["id"], {"superseded_by": version.id})

    db.execute(
        "UPDATE document_versions SET approval_status = ?, effective_date = ? WHERE id = ?",
        (version.approval_status, _fmt_dt(version.effective_date), version.id),
    )
    db.commit()

    log_audit(
        db,
        actor_id,
        f"STATUS_{new_status.upper().replace(' ', '_')}",
        "DocumentVersion",
        version.id,
        {"from": old_status, "to": new_status, "reason": reason},
    )
    return version
