import re
from pathlib import Path
from typing import Any, Dict, List
import chromadb
import ollama
from app.config import settings
from app.rag.chunker import TextChunk


class VectorStore:
    def __init__(self, persist_dir: str | None = None):
        path = Path(persist_dir or settings.chroma_persist_dir)
        path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(path))
        safe_model = re.sub(r"[^a-zA-Z0-9_-]", "_", settings.ollama_embed_model)
        self.collection = self.client.get_or_create_collection(name=f"romi_chunks_{safe_model}")
        self.ollama_client = ollama.Client(host=settings.ollama_base_url)

    def _embed(self, texts: List[str]) -> List[List[float]]:
        embeddings: List[List[float]] = []
        for t in texts:
            resp = self.ollama_client.embeddings(model=settings.ollama_embed_model, prompt=t)
            embeddings.append(resp["embedding"])
        return embeddings

    def add_chunks(self, chunks: List[TextChunk]) -> None:
        if not chunks:
            return
        texts = [c.text for c in chunks]
        embeddings = self._embed(texts)
        self.collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=texts,
            embeddings=embeddings,
            metadatas=[
                {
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
                for c in chunks
            ],
        )

    def delete_version(self, version_id: str) -> None:
        self.collection.delete(where={"version_id": version_id})

    def query(self, query_text: str, departments: List[str] | None, top_k: int = 8) -> List[Dict[str, Any]]:
        count = self.collection.count()
        if count == 0:
            return []
        n_results = min(top_k, count)
        q_emb = self._embed([query_text])[0]
        if departments is None:
            res = self.collection.query(query_embeddings=[q_emb], n_results=n_results)
        elif not departments:
            return []
        else:
            where_filter: Dict[str, Any] = (
                {"department": departments[0]}
                if len(departments) == 1
                else {"department": {"$in": departments}}
            )
            res = self.collection.query(
                query_embeddings=[q_emb],
                n_results=n_results,
                where=where_filter,
            )
        hits: List[Dict[str, Any]] = []
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]
        for cid, doc, meta, dist in zip(ids, docs, metas, dists):
            hits.append(
                {
                    "chunk_id": cid,
                    "text": doc,
                    "metadata": meta,
                    "score": max(0.0, 1.0 - float(dist)),
                }
            )
        return hits
