from dataclasses import dataclass
from typing import Any, Callable, Dict, List


@dataclass
class EvalCase:
    query: str
    expected_doc_id: str | None  # None when abstention is expected
    should_abstain: bool = False


@dataclass
class EvalMetrics:
    recall_at_5: float
    mrr: float
    citation_correctness: float
    abstention_accuracy: float
    total_cases: int


def evaluate_rag(
    cases: List[EvalCase],
    retrieve_fn: Callable[[str], List[Dict[str, Any]]],
    answer_fn: Callable[[str, List[Dict[str, Any]]], Dict[str, Any]],
) -> EvalMetrics:
    """Run golden evaluation suite over retrieval + answer/citation/abstention."""
    if not cases:
        return EvalMetrics(0.0, 0.0, 0.0, 0.0, 0)

    answerable = [c for c in cases if not c.should_abstain]
    abstain_cases = [c for c in cases if c.should_abstain]

    recall_hits = 0
    rr_sum = 0.0
    citation_hits = 0
    abstention_hits = 0

    for case in answerable:
        hits = retrieve_fn(case.query)[:5]
        doc_ids = [h.get("metadata", {}).get("document_id") for h in hits]
        if case.expected_doc_id in doc_ids:
            recall_hits += 1
            rank = doc_ids.index(case.expected_doc_id) + 1
            rr_sum += 1.0 / rank

        ans = answer_fn(case.query, hits)
        cited_docs = {c.get("document_id") for c in ans.get("citations", [])}
        if not ans.get("abstained", False) and case.expected_doc_id in cited_docs:
            citation_hits += 1

    for case in abstain_cases:
        hits = retrieve_fn(case.query)[:5]
        ans = answer_fn(case.query, hits)
        if ans.get("abstained", False) and len(ans.get("citations", [])) == 0:
            abstention_hits += 1

    n_ans = max(len(answerable), 1)
    n_abs = max(len(abstain_cases), 1)
    return EvalMetrics(
        recall_at_5=recall_hits / n_ans,
        mrr=rr_sum / n_ans,
        citation_correctness=citation_hits / n_ans,
        abstention_accuracy=abstention_hits / n_abs if abstain_cases else 1.0,
        total_cases=len(cases),
    )
