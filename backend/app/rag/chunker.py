from dataclasses import dataclass
from typing import Any, List, Tuple, Union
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


@dataclass
class ParentChunk:
    parent_id: str
    text: str
    document_id: str
    version_id: str
    title: str
    filename: str
    version_label: str
    department: str
    page_number: int
    ocr_applied: bool = False
    confidence: float = 1.0


@dataclass
class ChildChunk:
    chunk_id: str
    parent_id: str
    text: str
    document_id: str
    version_id: str
    title: str
    filename: str
    version_label: str
    department: str
    page_number: int
    ocr_applied: bool = False
    confidence: float = 1.0


def _split_windows(text: str, size: int, overlap: int) -> List[str]:
    pieces: List[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end == len(text):
            break
        start = max(0, end - overlap)
    return pieces


def chunk_parent_child(
    pages: List[Union[ExtractedPage, dict[str, Any]]],
    document_id: str,
    version_id: str,
    title: str,
    filename: str,
    version_label: str,
    department: str,
    parent_size: int = 1600,
    parent_overlap: int = 200,
    child_size: int = 400,
    child_overlap: int = 80,
) -> Tuple[List[ParentChunk], List[ChildChunk]]:
    parents: List[ParentChunk] = []
    children: List[ChildChunk] = []

    for page in pages:
        if isinstance(page, dict):
            raw_text = str(page.get("text", "")).strip()
            page_number = int(page.get("page_number", 1))
            ocr_applied = bool(page.get("ocr_applied", False))
            confidence = float(page.get("confidence", 1.0))
        else:
            raw_text = page.text.strip()
            page_number = page.page_number
            ocr_applied = page.ocr_applied
            confidence = page.confidence

        if not raw_text:
            continue

        parent_texts = _split_windows(raw_text, parent_size, parent_overlap)
        for p_idx, p_text in enumerate(parent_texts):
            parent_id = f"{version_id}_p{page_number}_par{p_idx}"
            parents.append(
                ParentChunk(
                    parent_id=parent_id,
                    text=p_text,
                    document_id=document_id,
                    version_id=version_id,
                    title=title,
                    filename=filename,
                    version_label=version_label,
                    department=department,
                    page_number=page_number,
                    ocr_applied=ocr_applied,
                    confidence=confidence,
                )
            )
            child_texts = _split_windows(p_text, child_size, child_overlap)
            prefix = f"[Document: {title} | Dept: {department} | v{version_label} | Page {page_number}] "
            for c_idx, c_text in enumerate(child_texts):
                children.append(
                    ChildChunk(
                        chunk_id=f"{parent_id}_c{c_idx}",
                        parent_id=parent_id,
                        text=f"{prefix}{c_text}",
                        document_id=document_id,
                        version_id=version_id,
                        title=title,
                        filename=filename,
                        version_label=version_label,
                        department=department,
                        page_number=page_number,
                        ocr_applied=ocr_applied,
                        confidence=confidence,
                    )
                )

    return parents, children
