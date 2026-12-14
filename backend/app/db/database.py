import sqlite3
from pathlib import Path
from typing import Generator

from app.config import settings


def _resolve_db_path() -> str:
    url = settings.database_url
    if url.startswith("sqlite:///"):
        p = Path(url.replace("sqlite:///", "", 1))
        p.parent.mkdir(parents=True, exist_ok=True)
        return str(p)
    return url


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(_resolve_db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> Generator[sqlite3.Connection, None, None]:
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    conn = get_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                roles TEXT NOT NULL DEFAULT '[]',
                departments TEXT NOT NULL DEFAULT '[]',
                is_active INTEGER NOT NULL DEFAULT 1,
                failed_login_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT NULL,
                policy_version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_active_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                department TEXT NOT NULL,
                document_type TEXT NOT NULL DEFAULT 'SOP',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS document_versions (
                id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                version_label TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                storage_path TEXT NOT NULL,
                sha256_checksum TEXT NOT NULL,
                source_format TEXT NOT NULL,
                machine_ids TEXT NOT NULL DEFAULT '[]',
                approval_status TEXT NOT NULL DEFAULT 'Draft',
                effective_date TEXT NULL,
                review_date TEXT NULL,
                supersedes_version_id TEXT NULL,
                safety_critical INTEGER NOT NULL DEFAULT 0,
                confidentiality_class TEXT NOT NULL DEFAULT 'Internal',
                access_policy TEXT NOT NULL DEFAULT '{}',
                ocr_applied INTEGER NOT NULL DEFAULT 0,
                extraction_quality REAL NOT NULL DEFAULT 1.0,
                uploaded_by TEXT NULL,
                deleted_at TEXT NULL,
                purge_after TEXT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                actor_id TEXT NULL,
                action TEXT NOT NULL,
                target_type TEXT NULL,
                target_id TEXT NULL,
                details TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS feedback_flags (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                citations TEXT NOT NULL DEFAULT '[]',
                reason TEXT NULL,
                status TEXT NOT NULL DEFAULT 'Open',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )
        conn.commit()
        for col in ("deleted_at TEXT NULL", "purge_after TEXT NULL"):
            try:
                conn.execute(f"ALTER TABLE document_versions ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass
        conn.commit()
    finally:
        conn.close()
