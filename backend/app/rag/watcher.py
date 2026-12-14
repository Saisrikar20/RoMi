import asyncio
import hashlib
import shutil
from pathlib import Path
from app.config import settings
from app.db.database import get_db
from app.db.models import Document, DocumentVersion
from app.rag.ocr import SUPPORTED_EXTENSIONS

_watcher_task: asyncio.Task | None = None


def _process_watch_file(
    file_path: Path,
    vector_store,
    bm25_index,
    metadata_store=None,
    department: str = "Manufacturing",
) -> None:
    from app.rag.ingestion import IngestionPipeline

    content = file_path.read_bytes()
    checksum = hashlib.sha256(content).hexdigest()
    db = next(get_db())
    try:
        dup = db.query(DocumentVersion).filter(DocumentVersion.sha256_checksum == checksum).first()
        if dup:
            processed_dir = file_path.parent / "processed"
            processed_dir.mkdir(exist_ok=True)
            shutil.move(str(file_path), str(processed_dir / file_path.name))
            return

        doc = Document(title=file_path.stem, department=department, document_type="SOP")
        db.add(doc)
        db.commit()
        db.refresh(doc)

        version = DocumentVersion(
            document_id=doc.id,
            version_label="1.0",
            original_filename=file_path.name,
            storage_path=str(file_path),
            sha256_checksum=checksum,
            source_format=file_path.suffix.lower().lstrip("."),
            approval_status="Processing",
            access_policy={"departments": [department]},
            uploaded_by="watch-folder",
        )
        db.add(version)
        db.commit()
        db.refresh(version)

        pipeline = IngestionPipeline(
            vector_store=vector_store,
            bm25_index=bm25_index,
            metadata_store=metadata_store,
            max_bytes=settings.max_upload_mb * 1024 * 1024,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        res = pipeline.run(
            file_path=file_path,
            document_id=doc.id,
            version_id=version.id,
            title=doc.title,
            department=department,
            version_label=version.version_label,
            checksum=checksum,
        )
        if res.status == "success":
            processed_dir = file_path.parent / "processed"
            processed_dir.mkdir(exist_ok=True)
            dest = processed_dir / file_path.name
            shutil.move(str(file_path), str(dest))
            version.storage_path = str(dest)
            version.page_count = res.page_count
            version.ocr_applied = res.ocr_applied
            version.extraction_quality = res.extraction_quality
            version.approval_status = "Approved"
            db.commit()
        else:
            failed_dir = file_path.parent / "failed"
            failed_dir.mkdir(exist_ok=True)
            dest = failed_dir / file_path.name
            shutil.move(str(file_path), str(dest))
            version.storage_path = str(dest)
            version.approval_status = "Failed"
            version.failure_reason = res.error
            db.commit()
    finally:
        db.close()


async def _watch_loop(watch_dir: Path, vector_store, bm25_index, metadata_store=None, interval: float = 3.0) -> None:
    watch_dir.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            for item in sorted(watch_dir.iterdir()):
                if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS:
                    await asyncio.to_thread(_process_watch_file, item, vector_store, bm25_index, metadata_store)
        except Exception:
            pass
        await asyncio.sleep(interval)


def start_watch_folder(vector_store, bm25_index, metadata_store=None) -> None:
    global _watcher_task
    watch_dir = Path(getattr(settings, "watch_folder_dir", "./data/watch_inbox"))
    watch_dir.mkdir(parents=True, exist_ok=True)
    if _watcher_task is None or _watcher_task.done():
        _watcher_task = asyncio.create_task(_watch_loop(watch_dir, vector_store, bm25_index, metadata_store))
