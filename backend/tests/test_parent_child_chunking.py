import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag.chunker import ChildChunk, ParentChunk, chunk_parent_child
from app.rag.ingestion import IngestionPipeline
from app.rag.metadata_store import MetadataStore


class _DummyStore:
    def __init__(self):
        self.chunks = []

    def add_chunks(self, chunks):
        self.chunks.extend(chunks)


class TestParentChildChunking(unittest.TestCase):
    def test_chunk_parent_child_produces_linked_hierarchy(self):
        long_text = " ".join(f"word{i}" for i in range(400))
        pages = [{"page_number": 1, "text": long_text}]

        parents, children = chunk_parent_child(
            pages=pages,
            document_id="doc1",
            version_id="v1",
            title="CNC SOP",
            filename="cnc.pdf",
            version_label="1.0",
            department="Manufacturing",
            parent_size=1000,
            parent_overlap=100,
            child_size=300,
            child_overlap=50,
        )

        self.assertGreater(len(parents), 1)
        self.assertGreater(len(children), len(parents))
        self.assertIsInstance(parents[0], ParentChunk)
        self.assertIsInstance(children[0], ChildChunk)
        parent_ids = {p.parent_id for p in parents}
        self.assertTrue(all(c.parent_id in parent_ids for c in children))

    def test_metadata_store_crud_and_ingestion_wiring(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "meta.db"
            doc_path = Path(tmpdir) / "sop.txt"
            doc_path.write_text("Step 1: Lockout Tagout. " * 40, encoding="utf-8")

            store = MetadataStore(db_path=db_path)
            vec = _DummyStore()
            bm25 = _DummyStore()

            def extractor(path: Path):
                return ([{"page_number": 1, "text": path.read_text(encoding="utf-8")}], False, 1.0)

            def chunker(pages, metadata):
                return chunk_parent_child(
                    pages=pages,
                    document_id=metadata["document_id"],
                    version_id=metadata["version_id"],
                    title=metadata["title"],
                    filename=metadata["filename"],
                    version_label=metadata["version_label"],
                    department=metadata["department"],
                    parent_size=500,
                    parent_overlap=50,
                    child_size=200,
                    child_overlap=30,
                )

            pipeline = IngestionPipeline(
                extractor=extractor,
                chunker=chunker,
                vector_store=vec,
                bm25_index=bm25,
                metadata_store=store,
            )

            res = pipeline.run(
                doc_path,
                {
                    "document_id": "doc-loto",
                    "version_id": "v-loto-1",
                    "title": "LOTO SOP",
                    "filename": "sop.txt",
                    "version_label": "1.0",
                    "department": "Safety",
                },
            )
            self.assertEqual(res.status, "completed")
            self.assertGreater(res.chunk_count, 1)

            children = store.get_children_by_version("v-loto-1")
            self.assertEqual(len(children), res.chunk_count)

            parent = store.get_parent(children[0]["parent_id"])
            self.assertIsNotNone(parent)
            self.assertIn("Lockout Tagout", parent["text"])

            store.delete_by_version("v-loto-1")
            self.assertEqual(store.get_children_by_version("v-loto-1"), [])
            self.assertIsNone(store.get_parent(children[0]["parent_id"]))


if __name__ == "__main__":
    unittest.main()
