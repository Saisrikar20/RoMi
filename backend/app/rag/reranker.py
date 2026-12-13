import re
from typing import Any, Dict, List, Optional


class Reranker:
    """Reranks retrieved chunks using an optional CrossEncoder model,
    falling back to deterministic lexical + phrase + RRF-weighted scoring.
    """

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        use_cross_encoder: bool = False,
    ):
        self.model_name = model_name
        self._cross_encoder: Optional[Any] = None
        if use_cross_encoder:
            try:
                from sentence_transformers import CrossEncoder

                self._cross_encoder = CrossEncoder(model_name)
            except Exception:
                self._cross_encoder = None

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        return re.findall(r"[a-z0-9]+", text.lower())

    def _lexical_score(self, query: str, text: str, rrf_score: float = 0.0) -> float:
        q_tokens = set(self._tokenize(query))
        if not q_tokens:
            return rrf_score
        t_lower = text.lower()
        t_tokens = set(self._tokenize(t_lower))
        overlap = len(q_tokens.intersection(t_tokens)) / len(q_tokens)
        phrase_bonus = 0.25 if query.strip().lower() in t_lower else 0.0
        return (0.6 * overlap) + phrase_bonus + (0.4 * rrf_score)

    def rerank(
        self,
        query: str,
        items: List[Dict[str, Any]],
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        if not items:
            return []

        if self._cross_encoder is not None:
            try:
                pairs = [(query, item.get("text", "")) for item in items]
                scores = self._cross_encoder.predict(pairs)
                scored = [
                    {**item, "rerank_score": float(score)}
                    for item, score in zip(items, scores)
                ]
                scored.sort(key=lambda x: x["rerank_score"], reverse=True)
                return scored[:top_k] if top_k is not None else scored
            except Exception:
                pass

        scored = []
        for item in items:
            rrf = float(item.get("rrf_score", 0.0))
            score = self._lexical_score(query, item.get("text", ""), rrf_score=rrf)
            scored.append({**item, "rerank_score": score})

        scored.sort(key=lambda x: x["rerank_score"], reverse=True)
        return scored[:top_k] if top_k is not None else scored
