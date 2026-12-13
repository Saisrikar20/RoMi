from typing import Any, Dict, List
from rank_bm25 import BM25Okapi
from app.rag.chunker import TextChunk


class BM25Index:
    """In-memory BM25 keyword index honoring department authorization filters."""

    def __init__(self):
        self._chunks: Dict[str, TextChunk] = {}

    def add_chunks(self, chunks: List[TextChunk]) -> None:
        for c in chunks:
            self._chunks[c.chunk_id] = c

    def delete_version(self, version_id: str) -> None:
        to_del = [cid for cid, c in self._chunks.items() if c.version_id == version_id]
        for cid in to_del:
            del self._chunks[cid]

    def query(self, query_text: str, departments: List[str] | None, top_k: int = 8) -> List[Dict[str, Any]]:
        if departments is None:
            allowed = list(self._chunks.values())
        elif not departments:
            return []
        else:
            allowed = [c for c in self._chunks.values() if c.department in departments]
        if not allowed:
            return []

        tokenized_corpus = [c.text.lower().split() for c in allowed]
        bm25 = BM25Okapi(tokenized_corpus)
        scores = bm25.get_scores(query_text.lower().split())

        ranked = sorted(zip(allowed, scores), key=lambda x: x[1], reverse=True)[:top_k]
        hits: List[Dict[str, Any]] = []
        for chunk, score in ranked:
            if score <= 0:
                continue
            hits.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "text": chunk.text,
                    "metadata": {
                        "document_id": chunk.document_id,
                        "version_id": chunk.version_id,
                        "title": chunk.title,
                        "filename": chunk.filename,
                        "version_label": chunk.version_label,
                        "department": chunk.department,
                        "page_number": chunk.page_number,
                        "ocr_applied": chunk.ocr_applied,
                        "confidence": chunk.confidence,
                    },
                    "score": float(score),
                }
            )
        return hits
