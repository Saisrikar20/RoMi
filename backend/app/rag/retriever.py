import sqlite3
from typing import Any, Dict, List, Optional
from app.auth.security import log_audit, user_can_access_policy
from app.db.models import DocumentVersion, User
from app.rag.bm25 import BM25Index
from app.rag.metadata_store import MetadataStore
from app.rag.query_rewriter import QueryRewriter
from app.rag.vector_store import VectorStore


class HybridRetriever:
    def __init__(
        self,
        vector_store: VectorStore,
        bm25_index: BM25Index,
        query_rewriter: Optional[QueryRewriter] = None,
        metadata_store: Optional[MetadataStore] = None,
    ):
        self.vector_store = vector_store
        self.bm25_index = bm25_index
        self.query_rewriter = query_rewriter or QueryRewriter(use_llm=False)
        self.metadata_store = metadata_store

    def retrieve(
        self,
        db: sqlite3.Connection,
        user: User,
        query: str,
        top_k: int = 5,
        include_historical: bool = False,
    ) -> List[Dict[str, Any]]:
        user_depts = list(user.departments or [])
        if not user_depts:
            return []

        queries = self.query_rewriter.rewrite(query) or [query]
        rank_lists: List[List[Dict[str, Any]]] = []
        for q in queries:
            rank_lists.append(self.vector_store.query(q, departments=user_depts, top_k=top_k * 2))
            rank_lists.append(self.bm25_index.query(q, departments=user_depts, top_k=top_k * 2))

        # Reciprocal Rank Fusion (RRF)
        rrf_scores: Dict[str, float] = {}
        hit_map: Dict[str, Dict[str, Any]] = {}
        for rank_list in rank_lists:
            for rank, item in enumerate(rank_list, start=1):
                cid = item["chunk_id"]
                hit_map[cid] = item
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (60.0 + rank)

        fused = sorted(hit_map.values(), key=lambda x: rrf_scores[x["chunk_id"]], reverse=True)

        # AUTH-07: Defense-in-depth — re-verify each chunk's document_version policy in DB
        verified: List[Dict[str, Any]] = []
        seen_parents: set[str] = set()
        allowed_statuses = {"Approved", "Superseded"} if include_historical else {"Approved"}
        for item in fused:
            vid = item["metadata"].get("version_id")
            row = db.execute("SELECT * FROM document_versions WHERE id = ?", (vid,)).fetchone()
            version = DocumentVersion.from_row(row) if row else None
            if not version or version.approval_status not in allowed_statuses:
                continue
            if not user_can_access_policy(user, version.access_policy):
                log_audit(
                    db,
                    user.id,
                    "SECURITY_POLICY_MISMATCH",
                    "DocumentVersion",
                    str(vid),
                    {"chunk_id": item["chunk_id"]},
                )
                continue
            item["metadata"]["approval_status"] = version.approval_status
            item["metadata"]["safety_critical"] = version.safety_critical

            parent_id = item["metadata"].get("parent_id")
            if self.metadata_store is not None and parent_id:
                if parent_id in seen_parents:
                    continue
                parent = self.metadata_store.get_parent(parent_id)
                if parent:
                    item["child_text"] = item["text"]
                    item["text"] = parent["text"]
                    seen_parents.add(parent_id)

            verified.append(item)
            if len(verified) >= top_k:
                break

        return verified
