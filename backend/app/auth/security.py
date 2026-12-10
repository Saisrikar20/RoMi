from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import get_db
from app.db.models import AuditLog, User, UserSession

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)

VALID_ROLES = {
    "Employee",
    "Department manager",
    "Document manager",
    "Approver",
    "System administrator",
    "Auditor",
}


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_session_token(db: Session, user: User) -> str:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=settings.session_absolute_hours)
    session = UserSession(
        user_id=user.id,
        created_at=now,
        last_active_at=now,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    payload = {
        "sub": user.id,
        "sid": session.id,
        "pv": user.policy_version,
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def revoke_session(db: Session, session_id: str) -> None:
    session = db.query(UserSession).filter(UserSession.id == session_id).first()
    if session:
        session.revoked = True
        db.commit()


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not creds:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=["HS256"])
        user_id = payload.get("sub")
        session_id = payload.get("sid")
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    session = db.query(UserSession).filter(UserSession.id == session_id).first()
    now = datetime.now(timezone.utc)
    if not session or session.revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session revoked")

    expires_at = session.expires_at.replace(tzinfo=timezone.utc) if session.expires_at.tzinfo is None else session.expires_at
    last_active = session.last_active_at.replace(tzinfo=timezone.utc) if session.last_active_at.tzinfo is None else session.last_active_at

    if now > expires_at or (now - last_active) > timedelta(minutes=settings.session_idle_minutes):
        session.revoked = True
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()  # noqa: E712
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive or not found")

    session.last_active_at = now
    db.commit()
    return user


def require_roles(*required: str):
    def _checker(user: User = Depends(get_current_user)) -> User:
        user_roles = set(user.roles or [])
        if not user_roles.intersection(required):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user

    return _checker


def user_can_access_policy(user: User, access_policy: dict | None) -> bool:
    """AUTH-05: Default deny. Cross-department access exists only where policy grants it."""
    if not access_policy:
        return False
    allowed_depts = set(access_policy.get("departments") or [])
    if not allowed_depts:
        return False
    user_depts = set(user.departments or [])
    return bool(user_depts.intersection(allowed_depts))


def log_audit(db: Session, actor_id: str, action: str, target_type: str, target_id: str, details: dict | None = None):
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
    )
    db.add(entry)
    db.commit()
