import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag.chunker import chunk_parent_child
from app.rag.query_rewriter import QueryRewriter
from eval.run_eval import EvalCase, evaluate_rag


class TestRagEval(unittest.TestCase):
    def test_contextual_metadata_prepending_and_hyde(self):
        _, children = chunk_parent_child(
            pages=[{"page_number": 2, "text": "Verify spindle lock before maintenance."}],
            document_id="doc-cnc",
            version_id="v1",
            title="CNC Maintenance SOP",
            filename="cnc.pdf",
            version_label="2.1",
            department="Manufacturing",
        )
        self.assertEqual(len(children), 1)
        self.assertTrue(
            children[0].text.startswith("[Document: CNC Maintenance SOP | Dept: Manufacturing | v2.1 | Page 2] ")
        )

        rewriter = QueryRewriter(ollama_client=None, use_llm=False)
        hyde = rewriter.generate_hyde_passage("What is LOTO?")
        self.assertIn("Lockout Tagout", hyde)

    def test_golden_eval_metrics(self):
        corpus = {
            "loto": {
                "chunk_id": "c1",
                "text": "Lockout Tagout requires isolating all energy sources.",
                "metadata": {"document_id": "doc-loto", "title": "LOTO SOP"},
            },
            "ppe": {
                "chunk_id": "c2",
                "text": "Wear safety glasses and steel-toe boots.",
                "metadata": {"document_id": "doc-ppe", "title": "PPE SOP"},
            },
        }

        def retrieve_fn(query: str):
            q = query.lower()
            if "loto" in q:
                return [corpus["loto"]]
            if "ppe" in q:
                return [corpus["ppe"]]
            return []

        def answer_fn(query: str, hits):
            if not hits:
                return {"abstained": True, "citations": []}
            return {
                "abstained": False,
                "citations": [{"document_id": h["metadata"]["document_id"]} for h in hits],
            }

        cases = [
            EvalCase(query="What is LOTO?", expected_doc_id="doc-loto", should_abstain=False),
            EvalCase(query="What PPE is required?", expected_doc_id="doc-ppe", should_abstain=False),
            EvalCase(query="What is the cafeteria menu?", expected_doc_id=None, should_abstain=True),
        ]
        metrics = evaluate_rag(cases, retrieve_fn, answer_fn)
        self.assertEqual(metrics.recall_at_5, 1.0)
        self.assertEqual(metrics.mrr, 1.0)
        self.assertEqual(metrics.citation_correctness, 1.0)
        self.assertEqual(metrics.abstention_accuracy, 1.0)
        self.assertEqual(metrics.total_cases, 3)


if __name__ == "__main__":
    unittest.main()
