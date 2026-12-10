from dataclasses import dataclass
from typing import List
from app.rag.ocr import ExtractedPage


@dataclass
class TextChunk:
    chunk_id: str
    text: str
    document_id: str
    version_id: str
    title: str
    filename: str
    version_label: str
    department: str
    page_number: int
    ocr_applied: bool
    confidence: float


def chunk_pages(
    pages: List[ExtractedPage],
    document_id: str,
    version_id: str,
    title: str,
    filename: str,
    version_label: str,
    department: str,
    chunk_size: int = 800,
    overlap: int = 150,
) -> List[TextChunk]:
    chunks: List[TextChunk] = []
    for page in pages:
        text = page.text.strip()
        if not text:
            continue
        start = 0
        idx = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            piece = text[start:end].strip()
            if piece:
                chunks.append(
                    TextChunk(
                        chunk_id=f"{version_id}_p{page.page_number}_c{idx}",
                        text=piece,
                        document_id=document_id,
                        version_id=version_id,
                        title=title,
                        filename=filename,
                        version_label=version_label,
                        department=department,
                        page_number=page.page_number,
                        ocr_applied=page.ocr_applied,
                        confidence=page.confidence,
                    )
                )
                idx += 1
            if end == len(text):
                break
            start = max(0, end - overlap)
    return chunks
