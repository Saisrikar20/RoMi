import contextlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List
from app.rag.chunker import TextChunk


class BM25Index:
    """Persistent SQLite FTS5 BM25 keyword index honoring department filters."""

    def __init__(self, db_path: str = "./data/bm25_fts.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), check_same_thread=False)

    def _init_db(self) -> None:
        with contextlib.closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    version_id UNINDEXED,
                    department UNINDEXED,
                    metadata_json UNINDEXED,
                    text,
                    tokenize='porter unicode61'
                )
                """
            )
            conn.commit()

    def add_chunks(self, chunks: List[TextChunk]) -> None:
        if not chunks:
            return
        with contextlib.closing(self._connect()) as conn:
            for c in chunks:
                conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (c.chunk_id,))
                meta = {
                    "document_id": c.document_id,
                    "version_id": c.version_id,
                    "title": c.title,
                    "filename": c.filename,
                    "version_label": c.version_label,
                    "department": c.department,
                    "page_number": c.page_number,
                    "ocr_applied": c.ocr_applied,
                    "confidence": c.confidence,
                    "parent_id": getattr(c, "parent_id", "") or "",
                }
                conn.execute(
                    "INSERT INTO chunks_fts (chunk_id, version_id, department, metadata_json, text) VALUES (?, ?, ?, ?, ?)",
                    (c.chunk_id, c.version_id, c.department, json.dumps(meta), c.text),
                )
            conn.commit()

    def delete_version(self, version_id: str) -> None:
        with contextlib.closing(self._connect()) as conn:
            conn.execute("DELETE FROM chunks_fts WHERE version_id = ?", (version_id,))
            conn.commit()

    def query(self, query_text: str, departments: List[str] | None, top_k: int = 8) -> List[Dict[str, Any]]:
        if departments is not None and not departments:
            return []

        tokens = re.findall(r"[A-Za-z0-9_]+", query_text.lower())
        if not tokens:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in tokens[:12])

        sql = (
            "SELECT chunk_id, text, metadata_json, bm25(chunks_fts) AS rank "
            "FROM chunks_fts WHERE chunks_fts MATCH ? "
        )
        params: List[Any] = [fts_query]
        if departments is not None:
            placeholders = ",".join("?" for _ in departments)
            sql += f"AND department IN ({placeholders}) "
            params.extend(departments)
        sql += "ORDER BY rank LIMIT ?"
        params.append(top_k)

        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()

        hits: List[Dict[str, Any]] = []
        for cid, text, meta_json, rank in rows:
            hits.append(
                {
                    "chunk_id": cid,
                    "text": text,
                    "metadata": json.loads(meta_json),
                    "score": float(-rank) if rank is not None else 0.0,
                }
            )
        return hits
