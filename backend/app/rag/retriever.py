from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.auth.security import log_audit, user_can_access_policy
from app.db.models import DocumentVersion, User
from app.rag.bm25 import BM25Index
from app.rag.vector_store import VectorStore


class HybridRetriever:
    def __init__(self, vector_store: VectorStore, bm25_index: BM25Index):
        self.vector_store = vector_store
        self.bm25_index = bm25_index

    def retrieve(
        self,
        db: Session,
        user: User,
        query: str,
        top_k: int = 5,
        include_historical: bool = False,
    ) -> List[Dict[str, Any]]:
        user_depts = list(user.departments or [])
        if not user_depts:
            return []

        vec_hits = self.vector_store.query(query, departments=user_depts, top_k=top_k * 2)
        bm25_hits = self.bm25_index.query(query, departments=user_depts, top_k=top_k * 2)

        # Reciprocal Rank Fusion (RRF)
        rrf_scores: Dict[str, float] = {}
        hit_map: Dict[str, Dict[str, Any]] = {}
        for rank_list in (vec_hits, bm25_hits):
            for rank, item in enumerate(rank_list, start=1):
                cid = item["chunk_id"]
                hit_map[cid] = item
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (60.0 + rank)

        fused = sorted(hit_map.values(), key=lambda x: rrf_scores[x["chunk_id"]], reverse=True)

        # AUTH-07: Defense-in-depth — re-verify each chunk's document_version policy in DB
        verified: List[Dict[str, Any]] = []
        allowed_statuses = {"Approved", "Superseded"} if include_historical else {"Approved"}
        for item in fused:
            vid = item["metadata"].get("version_id")
            version = db.query(DocumentVersion).filter(DocumentVersion.id == vid).first()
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
            verified.append(item)
            if len(verified) >= top_k:
                break

        return verified
