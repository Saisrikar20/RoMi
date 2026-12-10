from typing import Any, Dict, List, Tuple

STANDARD_ABSTENTION_MESSAGE = (
    "I could not find an approved, authorized document covering this question. "
    "Please verify the machine/document name or contact your Document Manager."
)


def verify_and_format_citations(
    retrieved_chunks: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], str | None]:
    citations: List[Dict[str, Any]] = []
    warnings: List[str] = []

    for c in retrieved_chunks:
        meta = c.get("metadata", {})
        citations.append(
            {
                "chunk_id": c["chunk_id"],
                "document_id": meta.get("document_id"),
                "version_id": meta.get("version_id"),
                "title": meta.get("title"),
                "version_label": meta.get("version_label"),
                "page_number": meta.get("page_number"),
                "ocr_applied": meta.get("ocr_applied", False),
                "confidence": meta.get("confidence", 1.0),
                "snippet": c["text"][:220],
            }
        )
        if meta.get("ocr_applied") and float(meta.get("confidence", 1.0)) < 0.7:
            warnings.append(
                f"Low OCR confidence ({meta.get('confidence')}) on {meta.get('title')} p.{meta.get('page_number')}."
            )

    warning_msg = " ".join(warnings) if warnings else None
    return citations, warning_msg
