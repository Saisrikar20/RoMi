from contextlib import closing
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Union


class MetadataStore:
    """SQLite-backed store for parent-child chunk metadata and parent text."""

    def __init__(self, db_path: Union[str, Path] = "rag_metadata.db"):
        self.db_path = str(db_path)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS parent_chunks (
                    parent_id TEXT PRIMARY KEY,
                    version_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS child_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    parent_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    metadata_json TEXT NOT NULL,
                    FOREIGN KEY (parent_id) REFERENCES parent_chunks(parent_id)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_parent_version ON parent_chunks(version_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_child_version ON child_chunks(version_id)"
            )
            conn.commit()

    @staticmethod
    def _to_dict(item: Any) -> Dict[str, Any]:
        if isinstance(item, dict):
            return item
        return item.__dict__

    def upsert_chunks(
        self,
        parents: Iterable[Any],
        children: Iterable[Any],
    ) -> None:
        with closing(self._connect()) as conn:
            for p in parents:
                d = self._to_dict(p)
                meta = {
                    "document_id": d.get("document_id", ""),
                    "version_id": d.get("version_id", ""),
                    "title": d.get("title", ""),
                    "filename": d.get("filename", ""),
                    "version_label": d.get("version_label", ""),
                    "department": d.get("department", ""),
                    "page_number": d.get("page_number", 1),
                    "ocr_applied": d.get("ocr_applied", False),
                    "confidence": d.get("confidence", 1.0),
                }
                conn.execute(
                    """
                    INSERT INTO parent_chunks (parent_id, version_id, document_id, page_number, text, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(parent_id) DO UPDATE SET
                        version_id=excluded.version_id,
                        document_id=excluded.document_id,
                        page_number=excluded.page_number,
                        text=excluded.text,
                        metadata_json=excluded.metadata_json
                    """,
                    (
                        d["parent_id"],
                        meta["version_id"],
                        meta["document_id"],
                        int(meta["page_number"]),
                        d["text"],
                        json.dumps(meta),
                    ),
                )

            for c in children:
                d = self._to_dict(c)
                meta = {
                    "parent_id": d["parent_id"],
                    "document_id": d.get("document_id", ""),
                    "version_id": d.get("version_id", ""),
                    "title": d.get("title", ""),
                    "filename": d.get("filename", ""),
                    "version_label": d.get("version_label", ""),
                    "department": d.get("department", ""),
                    "page_number": d.get("page_number", 1),
                    "ocr_applied": d.get("ocr_applied", False),
                    "confidence": d.get("confidence", 1.0),
                }
                conn.execute(
                    """
                    INSERT INTO child_chunks (chunk_id, parent_id, version_id, document_id, page_number, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chunk_id) DO UPDATE SET
                        parent_id=excluded.parent_id,
                        version_id=excluded.version_id,
                        document_id=excluded.document_id,
                        page_number=excluded.page_number,
                        metadata_json=excluded.metadata_json
                    """,
                    (
                        d["chunk_id"],
                        d["parent_id"],
                        meta["version_id"],
                        meta["document_id"],
                        int(meta["page_number"]),
                        json.dumps(meta),
                    ),
                )
            conn.commit()

    def get_parent(self, parent_id: str) -> Optional[Dict[str, Any]]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT parent_id, version_id, document_id, page_number, text, metadata_json FROM parent_chunks WHERE parent_id = ?",
                (parent_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "parent_id": row["parent_id"],
                "version_id": row["version_id"],
                "document_id": row["document_id"],
                "page_number": row["page_number"],
                "text": row["text"],
                "metadata": json.loads(row["metadata_json"]),
            }

    def get_children_by_version(self, version_id: str) -> List[Dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT chunk_id, parent_id, version_id, document_id, page_number, metadata_json FROM child_chunks WHERE version_id = ? ORDER BY page_number, chunk_id",
                (version_id,),
            ).fetchall()
            return [
                {
                    "chunk_id": r["chunk_id"],
                    "parent_id": r["parent_id"],
                    "version_id": r["version_id"],
                    "document_id": r["document_id"],
                    "page_number": r["page_number"],
                    "metadata": json.loads(r["metadata_json"]),
                }
                for r in rows
            ]

    def delete_by_version(self, version_id: str) -> None:
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM child_chunks WHERE version_id = ?", (version_id,))
            conn.execute("DELETE FROM parent_chunks WHERE version_id = ?", (version_id,))
            conn.commit()
