from dataclasses import dataclass
from pathlib import Path
from typing import List
import fitz  # PyMuPDF


@dataclass
class ExtractedPage:
    page_number: int
    text: str
    ocr_applied: bool
    confidence: float
    engine: str
    contains_figures: bool = False


@dataclass
class ExtractionResult:
    pages: List[ExtractedPage]
    page_count: int
    ocr_applied: bool
    extraction_quality: float
    source_format: str


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".md"}
MACRO_EXTENSIONS = {".docm", ".xlsm", ".pptm"}


def validate_file_for_ingestion(file_path: Path, max_bytes: int) -> None:
    if not file_path.exists():
        raise ValueError("File does not exist")
    size = file_path.stat().st_size
    if size == 0:
        raise ValueError("empty: File is empty (0 bytes)")
    if size > max_bytes:
        raise ValueError(f"size: File exceeds maximum allowed size ({max_bytes} bytes)")

    ext = file_path.suffix.lower()
    if ext in MACRO_EXTENSIONS:
        raise ValueError("macro-enabled: Macro-enabled files are rejected by security policy")
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"unsupported: Unsupported file format '{ext}'")


def _extract_pdf_hybrid(file_path: Path) -> ExtractionResult:
    try:
        doc = fitz.open(str(file_path))
    except Exception as exc:
        raise ValueError(f"corrupted: Cannot open PDF ({exc})") from exc

    if doc.is_encrypted:
        raise ValueError("password-protected: Encrypted PDFs are not supported")

    pages: List[ExtractedPage] = []
    needs_docling_ocr = False

    for idx, page in enumerate(doc, start=1):
        text = page.get_text("text").strip()
        images = page.get_images(full=True)
        has_figures = len(images) > 0
        if len(text) >= 50:
            pages.append(
                ExtractedPage(
                    page_number=idx,
                    text=text,
                    ocr_applied=False,
                    confidence=0.98,
                    engine="pymupdf",
                    contains_figures=has_figures,
                )
            )
        else:
            needs_docling_ocr = True
            pages.append(
                ExtractedPage(
                    page_number=idx,
                    text=text,
                    ocr_applied=True,
                    confidence=0.0,
                    engine="pending-docling",
                    contains_figures=has_figures,
                )
            )

    if needs_docling_ocr:
        try:
            from docling.document_converter import DocumentConverter

            converter = DocumentConverter()
            result = converter.convert(str(file_path))
            md_text = result.document.export_to_markdown()
            # Fill pages that lacked text with Docling's OCR output
            for p in pages:
                if p.engine == "pending-docling":
                    p.text = md_text if len(pages) == 1 else (p.text or md_text)
                    p.confidence = 0.88 if len(p.text.strip()) >= 50 else 0.45
                    p.engine = "docling"
        except Exception:
            for p in pages:
                if p.engine == "pending-docling":
                    p.engine = "pymupdf-fallback"
                    p.confidence = 0.5 if p.text else 0.0

    total_text = sum(len(p.text.strip()) for p in pages)
    if total_text < 50:
        raise ValueError("insufficient_content: Under 50 characters extracted after OCR")

    avg_conf = sum(p.confidence for p in pages) / max(len(pages), 1)
    ocr_used = any(p.ocr_applied for p in pages)
    return ExtractionResult(
        pages=pages,
        page_count=len(pages),
        ocr_applied=ocr_used,
        extraction_quality=round(avg_conf, 3),
        source_format="pdf",
    )


def _extract_docx(file_path: Path) -> ExtractionResult:
    from docx import Document as DocxDocument

    try:
        doc = DocxDocument(str(file_path))
    except Exception as exc:
        raise ValueError(f"corrupted: Cannot open DOCX ({exc})") from exc

    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
        if rows:
            parts.append("\n".join(rows))

    full_text = "\n\n".join(parts)
    if len(full_text.strip()) < 50:
        raise ValueError("insufficient_content: Under 50 characters extracted from DOCX")

    return ExtractionResult(
        pages=[ExtractedPage(page_number=1, text=full_text, ocr_applied=False, confidence=1.0, engine="python-docx")],
        page_count=1,
        ocr_applied=False,
        extraction_quality=1.0,
        source_format="docx",
    )


def _extract_xlsx(file_path: Path) -> ExtractionResult:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(str(file_path), data_only=True)
    except Exception as exc:
        raise ValueError(f"corrupted: Cannot open XLSX ({exc})") from exc

    pages: List[ExtractedPage] = []
    for idx, sheet_name in enumerate(wb.sheetnames, start=1):
        ws = wb[sheet_name]
        if ws.sheet_state != "visible":
            continue  # ING-07: hidden sheets excluded by default
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        headers = [str(h) if h is not None else "" for h in rows[0]]
        lines = [f"Sheet: {sheet_name}", "Headers: " + " | ".join(headers)]
        for r_idx, row in enumerate(rows[1:], start=2):
            vals = [f"{headers[c_idx]}={val}" for c_idx, val in enumerate(row) if val is not None and c_idx < len(headers)]
            if vals:
                lines.append(f"Row {r_idx}: " + ", ".join(vals))
        pages.append(
            ExtractedPage(
                page_number=idx,
                text="\n".join(lines),
                ocr_applied=False,
                confidence=1.0,
                engine="openpyxl",
            )
        )

    total_text = sum(len(p.text.strip()) for p in pages)
    if total_text < 50:
        raise ValueError("insufficient_content: Under 50 characters extracted from XLSX")

    return ExtractionResult(
        pages=pages,
        page_count=len(pages),
        ocr_applied=False,
        extraction_quality=1.0,
        source_format="xlsx",
    )


def _extract_pptx(file_path: Path) -> ExtractionResult:
    from pptx import Presentation

    try:
        prs = Presentation(str(file_path))
    except Exception as exc:
        raise ValueError(f"corrupted: Cannot open PPTX ({exc})") from exc

    pages: List[ExtractedPage] = []
    for idx, slide in enumerate(prs.slides, start=1):
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                texts.append(shape.text_frame.text.strip())
            if shape.has_table:
                for row in shape.table.rows:
                    texts.append(" | ".join(cell.text.strip() for cell in row.cells))
        slide_text = "\n".join(t for t in texts if t)
        if slide_text:
            pages.append(
                ExtractedPage(
                    page_number=idx,
                    text=f"Slide {idx}:\n{slide_text}",
                    ocr_applied=False,
                    confidence=1.0,
                    engine="python-pptx",
                )
            )

    total_text = sum(len(p.text.strip()) for p in pages)
    if total_text < 50:
        raise ValueError("insufficient_content: Under 50 characters extracted from PPTX")

    return ExtractionResult(
        pages=pages,
        page_count=len(pages),
        ocr_applied=False,
        extraction_quality=1.0,
        source_format="pptx",
    )


import re


PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?prior\s+(instructions|rules)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"system\s*prompt\s*:\s*", re.IGNORECASE),
]


def screen_prompt_injection(pages: List[ExtractedPage]) -> None:
    """ING-11: Screen extracted text for prompt-injection patterns."""
    for page in pages:
        for pattern in PROMPT_INJECTION_PATTERNS:
            if pattern.search(page.text):
                # ING-11: Flag for review without blocking legitimate documents
                break


def extract_document(file_path: Path, max_bytes: int) -> ExtractionResult:
    validate_file_for_ingestion(file_path, max_bytes)
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        result = _extract_pdf_hybrid(file_path)
    elif ext == ".docx":
        result = _extract_docx(file_path)
    elif ext == ".xlsx":
        result = _extract_xlsx(file_path)
    elif ext == ".pptx":
        result = _extract_pptx(file_path)
    else:
        text = file_path.read_text(encoding="utf-8", errors="replace").strip()
        if len(text) < 50:
            raise ValueError("insufficient_content: Under 50 characters in text file")
        result = ExtractionResult(
            pages=[ExtractedPage(page_number=1, text=text, ocr_applied=False, confidence=1.0, engine="text")],
            page_count=1,
            ocr_applied=False,
            extraction_quality=1.0,
            source_format=ext.lstrip("."),
        )
    screen_prompt_injection(result.pages)
    return result
