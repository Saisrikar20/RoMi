import json
import uuid
import asyncio
import sqlite3
from typing import AsyncGenerator, List
import ollama

from app.agent.a2ui_protocol import build_answer_surface
from app.agent.verifier import STANDARD_ABSTENTION_MESSAGE, verify_and_format_citations
from app.config import settings
from app.db.models import User
from app.rag.retriever import HybridRetriever

ROMI_SYSTEM_PROMPT = """You are RoMi, an Enterprise Manufacturing AI Knowledge Assistant.
Rules:
1. Answer ONLY using the provided approved context passages.
2. Never invent machine IDs, procedures, or specifications.
3. If the context does not contain the answer, state that clearly and abstain.
4. Cite sources by document title, version, and page number.
5. [DOC-08] If two approved documents disagree, explicitly report the conflict ("Conflict detected between ..."), state both values/procedures with their document titles, versions, and page numbers, and do not choose one over the other.
"""


class RoMiAgent:
    def __init__(self, retriever: HybridRetriever):
        self.retriever = retriever
        self.client = ollama.AsyncClient(host=settings.ollama_base_url)
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_chats)

    async def stream_chat(
        self,
        db: sqlite3.Connection,
        user: User,
        query: str,
        include_historical: bool = False,
    ) -> AsyncGenerator[str, None]:
        surface_id = f"romi-{uuid.uuid4().hex[:8]}"
        async with self._semaphore:
            chunks = await asyncio.to_thread(
                self.retriever.retrieve, db, user, query, top_k=5, include_historical=include_historical
            )

        if not chunks:
            messages = build_answer_surface(
                surface_id=surface_id,
                answer_text=STANDARD_ABSTENTION_MESSAGE,
                citations=[],
                abstained=True,
            )
            for msg in messages:
                yield f"data: {json.dumps(msg)}\n\n"
            return

        citations, warning = verify_and_format_citations(chunks)
        context_blocks = []
        for idx, c in enumerate(chunks, start=1):
            m = c["metadata"]
            context_blocks.append(
                f"[{idx}] {m.get('title')} (v{m.get('version_label')}, p.{m.get('page_number')}):\n{c['text']}"
            )
        context_str = "\n\n".join(context_blocks)

        prompt = f"Context:\n{context_str}\n\nQuestion: {query}\n\nAnswer:"
        full_answer = ""
        try:
            stream = await self.client.chat(
                model=settings.ollama_chat_model,
                messages=[
                    {"role": "system", "content": ROMI_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                stream=True,
            )
            async for part in stream:
                delta = part.get("message", {}).get("content", "")
                if delta:
                    full_answer += delta
                    lower_ans = full_answer.lower()
                    is_abstained = any(
                        phrase in lower_ans
                        for phrase in (
                            "does not contain",
                            "could not find",
                            "not mentioned in the provided context",
                        )
                    )
                    for msg in build_answer_surface(
                        surface_id=surface_id,
                        answer_text=full_answer,
                        citations=[] if is_abstained else citations,
                        abstained=is_abstained,
                        warning=None if is_abstained else warning,
                    ):
                        yield f"data: {json.dumps(msg)}\n\n"
        except Exception as exc:
            fallback = f"Error communicating with local Ollama model ({settings.ollama_chat_model}): {exc}"
            for msg in build_answer_surface(
                surface_id=surface_id,
                answer_text=fallback,
                citations=citations,
                abstained=True,
                warning=warning,
            ):
                yield f"data: {json.dumps(msg)}\n\n"
