import re
from typing import Any, Dict, List, Optional


MANUFACTURING_ABBREVIATIONS: Dict[str, str] = {
    "SOP": "Standard Operating Procedure",
    "PPE": "Personal Protective Equipment",
    "LOTO": "Lockout Tagout",
    "CNC": "Computer Numerical Control",
    "PLC": "Programmable Logic Controller",
    "OEE": "Overall Equipment Effectiveness",
    "QA": "Quality Assurance",
    "QC": "Quality Control",
    "MTBF": "Mean Time Between Failures",
    "MTTR": "Mean Time To Repair",
    "BOM": "Bill of Materials",
    "CAPA": "Corrective and Preventive Action",
    "FMEA": "Failure Mode and Effects Analysis",
    "SPC": "Statistical Process Control",
    "KPI": "Key Performance Indicator",
    "HMI": "Human Machine Interface",
    "VFD": "Variable Frequency Drive",
    "RPM": "Revolutions Per Minute",
    "PSI": "Pounds per Square Inch",
}


class QueryRewriter:
    """Expands manufacturing abbreviations and generates search query variants
    using Ollama when available, with a deterministic fallback.
    """

    def __init__(
        self,
        ollama_client: Optional[Any] = None,
        model: str = "llama3.1:8b",
        use_llm: bool = True,
    ):
        self.ollama_client = ollama_client
        self.model = model
        self.use_llm = use_llm

    @staticmethod
    def expand_abbreviations(query: str) -> str:
        expanded = query
        for abbr, full in MANUFACTURING_ABBREVIATIONS.items():
            pattern = rf"\b{re.escape(abbr)}\b"
            if re.search(pattern, expanded, flags=re.IGNORECASE):
                if full.lower() not in expanded.lower():
                    expanded = re.sub(pattern, f"{abbr} ({full})", expanded, flags=re.IGNORECASE)
        return expanded

    def _deterministic_variants(self, query: str) -> List[str]:
        variants: List[str] = [query.strip()]
        expanded = self.expand_abbreviations(query).strip()
        if expanded and expanded != query.strip():
            variants.append(expanded)

        # Add a keyword-focused variant by stripping common question prefixes
        stripped = re.sub(
            r"^(what is|what are|how do i|how to|explain|describe|tell me about)\s+",
            "",
            query.strip(),
            flags=re.IGNORECASE,
        ).rstrip("?").strip()
        if stripped and stripped not in variants:
            variants.append(stripped)

        return variants

    def rewrite(self, query: str, max_variants: int = 3) -> List[str]:
        if not query or not query.strip():
            return []

        variants = self._deterministic_variants(query)

        if self.use_llm and self.ollama_client is not None:
            try:
                resp = self.ollama_client.chat(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Rewrite the user's manufacturing question into 2 concise search queries. "
                                "Return one query per line, no numbering or bullets."
                            ),
                        },
                        {"role": "user", "content": query},
                    ],
                )
                content = resp.get("message", {}).get("content", "")
                for line in content.splitlines():
                    cleaned = line.strip().lstrip("-*0123456789. ")
                    if cleaned and cleaned not in variants:
                        variants.append(cleaned)
            except Exception:
                # Deterministic fallback already populated
                pass

        return variants[:max_variants]

    def generate_hyde_passage(self, query: str) -> str:
        """Generate a hypothetical manufacturing document passage for HyDE retrieval."""
        if not query or not query.strip():
            return ""

        if self.use_llm and self.ollama_client is not None:
            try:
                resp = self.ollama_client.chat(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Write a concise, factual 2-sentence manufacturing SOP excerpt "
                                "that directly answers the user's question."
                            ),
                        },
                        {"role": "user", "content": query},
                    ],
                )
                content = resp.get("message", {}).get("content", "").strip()
                if content:
                    return content
            except Exception:
                pass

        expanded = self.expand_abbreviations(query).strip()
        return (
            f"Standard Operating Procedure Reference: {expanded}. "
            "Follow approved safety, quality, and equipment verification steps."
        )
