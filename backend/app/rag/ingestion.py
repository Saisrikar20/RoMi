import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".md"}


@dataclass
class StageResult:
    stage: str
    status: str  # "completed" | "skipped" | "failed"
    duration_ms: float
    detail: Optional[str] = None


@dataclass
class IngestionResult:
    version_id: str
    checksum: str
    status: str  # "completed" | "skipped" | "failed"
    chunk_count: int = 0
    stages: List[StageResult] = field(default_factory=list)
    error: Optional[str] = None


class IngestionPipeline:
    """Staged, idempotent document ingestion pipeline:
    validate -> extract -> normalize -> chunk -> index
    """

    def __init__(
        self,
        extractor: Callable[[Path], tuple[List[Dict[str, Any]], bool, float]],
        chunker: Callable[[List[Dict[str, Any]], Dict[str, Any]], Any],
        vector_store: Any,
        bm25_index: Any,
        indexed_checksums: Optional[Set[str]] = None,
        metadata_store: Optional[Any] = None,
    ):
        self.extractor = extractor
        self.chunker = chunker
        self.vector_store = vector_store
        self.bm25_index = bm25_index
        self.indexed_checksums: Set[str] = indexed_checksums if indexed_checksums is not None else set()
        self.metadata_store = metadata_store

    @staticmethod
    def compute_checksum(file_path: Path) -> str:
        h = hashlib.sha256()
        with file_path.open("rb") as f:
            for block in iter(lambda: f.read(65536), b""):
                h.update(block)
        return h.hexdigest()

    @staticmethod
    def normalize_pages(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        normalized: List[Dict[str, Any]] = []
        for p in pages:
            text = p.get("text", "")
            # Collapse excessive whitespace while preserving paragraph breaks
            text = re.sub(r"[ \t]+", " ", text)
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            if text:
                normalized.append({**p, "text": text})
        return normalized

    def run(
        self,
        file_path: Path,
        metadata: Dict[str, Any],
        checksum: Optional[str] = None,
    ) -> IngestionResult:
        version_id = str(metadata.get("version_id", ""))
        stages: List[StageResult] = []
        resolved_checksum = checksum or ""

        # 1. Validate
        t0 = time.perf_counter()
        if not file_path.exists() or not file_path.is_file():
            stages.append(StageResult("validate", "failed", (time.perf_counter() - t0) * 1000, "File does not exist"))
            return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="failed", stages=stages, error="File does not exist")

        if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            stages.append(StageResult("validate", "failed", (time.perf_counter() - t0) * 1000, f"Unsupported extension: {file_path.suffix}"))
            return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="failed", stages=stages, error=f"Unsupported extension: {file_path.suffix}")

        if not resolved_checksum:
            resolved_checksum = self.compute_checksum(file_path)

        if resolved_checksum in self.indexed_checksums:
            stages.append(StageResult("validate", "completed", (time.perf_counter() - t0) * 1000, "Valid (already indexed)"))
            for stage_name in ("extract", "normalize", "chunk", "index"):
                stages.append(StageResult(stage_name, "skipped", 0.0, "Idempotent skip: checksum already indexed"))
            return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="skipped", chunk_count=0, stages=stages)

        stages.append(StageResult("validate", "completed", (time.perf_counter() - t0) * 1000))

        # 2. Extract
        t0 = time.perf_counter()
        try:
            pages, ocr_applied, quality = self.extractor(file_path)
            stages.append(StageResult("extract", "completed", (time.perf_counter() - t0) * 1000, f"pages={len(pages)}, ocr={ocr_applied}, quality={quality:.2f}"))
        except Exception as exc:
            stages.append(StageResult("extract", "failed", (time.perf_counter() - t0) * 1000, str(exc)))
            return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="failed", stages=stages, error=str(exc))

        # 3. Normalize
        t0 = time.perf_counter()
        norm_pages = self.normalize_pages(pages)
        if not norm_pages:
            stages.append(StageResult("normalize", "failed", (time.perf_counter() - t0) * 1000, "No extractable text"))
            return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="failed", stages=stages, error="No extractable text")
        stages.append(StageResult("normalize", "completed", (time.perf_counter() - t0) * 1000, f"pages={len(norm_pages)}"))

        # 4. Chunk
        t0 = time.perf_counter()
        parents: List[Any] = []
        try:
            chunk_output = self.chunker(norm_pages, metadata)
            if isinstance(chunk_output, tuple) and len(chunk_output) == 2:
                parents, chunks = chunk_output
            else:
                chunks = chunk_output
            if not chunks:
                stages.append(StageResult("chunk", "failed", (time.perf_counter() - t0) * 1000, "No chunks produced"))
                return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="failed", stages=stages, error="No chunks produced")
            stages.append(StageResult("chunk", "completed", (time.perf_counter() - t0) * 1000, f"parents={len(parents)}, chunks={len(chunks)}"))
        except Exception as exc:
            stages.append(StageResult("chunk", "failed", (time.perf_counter() - t0) * 1000, str(exc)))
            return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="failed", stages=stages, error=str(exc))

        # 5. Index
        t0 = time.perf_counter()
        try:
            if self.metadata_store is not None and parents:
                self.metadata_store.upsert_chunks(parents, chunks)
            self.vector_store.add_chunks(chunks)
            self.bm25_index.add_chunks(chunks)
            self.indexed_checksums.add(resolved_checksum)
            stages.append(StageResult("index", "completed", (time.perf_counter() - t0) * 1000, f"indexed={len(chunks)}"))
        except Exception as exc:
            stages.append(StageResult("index", "failed", (time.perf_counter() - t0) * 1000, str(exc)))
            return IngestionResult(version_id=version_id, checksum=resolved_checksum, status="failed", stages=stages, error=str(exc))

        return IngestionResult(
            version_id=version_id,
            checksum=resolved_checksum,
            status="completed",
            chunk_count=len(chunks),
            stages=stages,
        )
