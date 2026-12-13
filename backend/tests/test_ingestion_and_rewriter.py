import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag.ingestion import IngestionPipeline
from app.rag.query_rewriter import QueryRewriter


class _DummyStore:
    def __init__(self):
        self.chunks = []

    def add_chunks(self, chunks):
        self.chunks.extend(chunks)


class TestIngestionPipeline(unittest.TestCase):
    def _make_pipeline(self, indexed_checksums=None):
        vec = _DummyStore()
        bm25 = _DummyStore()

        def extractor(path: Path):
            return ([{"page_number": 1, "text": "  LOTO   procedure   steps. \n\n\n Step 1. "}], False, 1.0)

        def chunker(pages, metadata):
            return [
                {
                    "chunk_id": f"{metadata['version_id']}-c1",
                    "text": pages[0]["text"],
                    "metadata": metadata,
                }
            ]

        pipeline = IngestionPipeline(
            extractor=extractor,
            chunker=chunker,
            vector_store=vec,
            bm25_index=bm25,
            indexed_checksums=indexed_checksums,
        )
        return pipeline, vec, bm25

    def test_full_pipeline_stages_and_idempotency(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            doc_path = Path(tmpdir) / "sop.txt"
            doc_path.write_text("LOTO procedure", encoding="utf-8")

            pipeline, vec, bm25 = self._make_pipeline()
            res1 = pipeline.run(doc_path, {"version_id": "v1"})

            self.assertEqual(res1.status, "completed")
            self.assertEqual(res1.chunk_count, 1)
            self.assertEqual([s.stage for s in res1.stages], ["validate", "extract", "normalize", "chunk", "index"])
            self.assertTrue(all(s.status == "completed" for s in res1.stages))
            self.assertTrue(all(s.duration_ms >= 0.0 for s in res1.stages))
            self.assertEqual(len(vec.chunks), 1)
            self.assertEqual(len(bm25.chunks), 1)

            # Second run with same file should be idempotently skipped
            res2 = pipeline.run(doc_path, {"version_id": "v1"})
            self.assertEqual(res2.status, "skipped")
            self.assertEqual(res2.chunk_count, 0)
            self.assertEqual(res2.stages[0].status, "completed")
            self.assertTrue(all(s.status == "skipped" for s in res2.stages[1:]))
            self.assertEqual(len(vec.chunks), 1)

    def test_rejects_missing_and_unsupported_files(self):
        pipeline, _, _ = self._make_pipeline()

        missing = pipeline.run(Path("nonexistent_file.pdf"), {"version_id": "v2"})
        self.assertEqual(missing.status, "failed")
        self.assertEqual(missing.stages[0].stage, "validate")
        self.assertEqual(missing.stages[0].status, "failed")

        with tempfile.TemporaryDirectory() as tmpdir:
            bad_ext = Path(tmpdir) / "image.png"
            bad_ext.write_bytes(b"png")
            rejected = pipeline.run(bad_ext, {"version_id": "v3"})
            self.assertEqual(rejected.status, "failed")
            self.assertIn("Unsupported extension", rejected.error)


class TestQueryRewriter(unittest.TestCase):
    def test_abbreviation_expansion_and_deterministic_fallback(self):
        rewriter = QueryRewriter(ollama_client=None, use_llm=False)
        variants = rewriter.rewrite("What is the LOTO procedure for CNC?")
        self.assertGreaterEqual(len(variants), 2)
        self.assertEqual(variants[0], "What is the LOTO procedure for CNC?")
        self.assertTrue(any("Lockout Tagout" in v and "Computer Numerical Control" in v for v in variants))

    def test_ollama_failure_falls_back_cleanly(self):
        class _FailingClient:
            def chat(self, **kwargs):
                raise RuntimeError("Ollama offline")

        rewriter = QueryRewriter(ollama_client=_FailingClient(), use_llm=True)
        variants = rewriter.rewrite("How do I check PPE?")
        self.assertTrue(any("Personal Protective Equipment" in v for v in variants))

    def test_empty_query(self):
        rewriter = QueryRewriter(use_llm=False)
        self.assertEqual(rewriter.rewrite("   "), [])


if __name__ == "__main__":
    unittest.main()
