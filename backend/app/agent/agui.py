import asyncio
import json
import sqlite3
import uuid
from typing import Any, AsyncGenerator, Dict, List, Optional

from pydantic import BaseModel, Field

from app.agent.a2ui_protocol import build_answer_surface
from app.agent.romi import GREETING_RESPONSE, ROMI_SYSTEM_PROMPT, RoMiAgent, is_greeting
from app.agent.verifier import STANDARD_ABSTENTION_MESSAGE, verify_and_format_citations
from app.config import settings
from app.db.models import User


class AGUIMessage(BaseModel):
    id: Optional[str] = None
    role: str
    content: str


class AGUIRunRequest(BaseModel):
    threadId: Optional[str] = None
    runId: Optional[str] = None
    messages: List[AGUIMessage] = Field(default_factory=list)
    message: Optional[str] = None
    include_historical: bool = False
    state: Optional[Dict[str, Any]] = None

    def extract_query(self) -> str:
        if self.message and self.message.strip():
            return self.message.strip()
        for msg in reversed(self.messages):
            if msg.role == "user" and msg.content.strip():
                return msg.content.strip()
        return ""


def format_sse_event(event: Dict[str, Any]) -> str:
    return f"data: {json.dumps(event)}\n\n"


async def stream_agui_chat(
    agent: RoMiAgent,
    db: sqlite3.Connection,
    user: User,
    req: AGUIRunRequest,
) -> AsyncGenerator[str, None]:
    thread_id = req.threadId or f"thread-{uuid.uuid4().hex[:8]}"
    run_id = req.runId or f"run-{uuid.uuid4().hex[:8]}"
    message_id = f"msg-{uuid.uuid4().hex[:8]}"
    surface_id = f"romi-{uuid.uuid4().hex[:8]}"

    yield format_sse_event(
        {
            "type": "RUN_STARTED",
            "threadId": thread_id,
            "runId": run_id,
        }
    )

    query = req.extract_query()
    if not query:
        yield format_sse_event(
            {
                "type": "RUN_ERROR",
                "message": "No user message provided.",
                "code": "EMPTY_QUERY",
            }
        )
        return

    try:
        if is_greeting(query):
            yield format_sse_event(
                {
                    "type": "TEXT_MESSAGE_START",
                    "messageId": message_id,
                    "role": "assistant",
                }
            )
            yield format_sse_event(
                {
                    "type": "TEXT_MESSAGE_CONTENT",
                    "messageId": message_id,
                    "delta": GREETING_RESPONSE,
                }
            )
            yield format_sse_event(
                {
                    "type": "TEXT_MESSAGE_END",
                    "messageId": message_id,
                }
            )
            a2ui_messages = build_answer_surface(
                surface_id=surface_id,
                answer_text=GREETING_RESPONSE,
                citations=[],
                abstained=False,
            )
            yield format_sse_event(
                {
                    "type": "STATE_SNAPSHOT",
                    "snapshot": {
                        "surfaceId": surface_id,
                        "abstained": False,
                        "citations": [],
                        "a2ui": a2ui_messages,
                    },
                }
            )
            for a2ui_msg in a2ui_messages:
                yield format_sse_event(
                    {
                        "type": "CUSTOM",
                        "name": "a2ui",
                        "value": a2ui_msg,
                    }
                )
            yield format_sse_event(
                {
                    "type": "RUN_FINISHED",
                    "threadId": thread_id,
                    "runId": run_id,
                }
            )
            return

        async with agent._semaphore:
            chunks = await asyncio.to_thread(
                agent.retriever.retrieve,
                db,
                user,
                query,
                top_k=5,
                include_historical=req.include_historical,
            )

        yield format_sse_event(
            {
                "type": "TEXT_MESSAGE_START",
                "messageId": message_id,
                "role": "assistant",
            }
        )

        if not chunks:
            yield format_sse_event(
                {
                    "type": "TEXT_MESSAGE_CONTENT",
                    "messageId": message_id,
                    "delta": STANDARD_ABSTENTION_MESSAGE,
                }
            )
            yield format_sse_event(
                {
                    "type": "TEXT_MESSAGE_END",
                    "messageId": message_id,
                }
            )

            a2ui_messages = build_answer_surface(
                surface_id=surface_id,
                answer_text=STANDARD_ABSTENTION_MESSAGE,
                citations=[],
                abstained=True,
            )
            yield format_sse_event(
                {
                    "type": "STATE_SNAPSHOT",
                    "snapshot": {
                        "surfaceId": surface_id,
                        "abstained": True,
                        "citations": [],
                        "a2ui": a2ui_messages,
                    },
                }
            )
            for a2ui_msg in a2ui_messages:
                yield format_sse_event(
                    {
                        "type": "CUSTOM",
                        "name": "a2ui",
                        "value": a2ui_msg,
                    }
                )
            yield format_sse_event(
                {
                    "type": "RUN_FINISHED",
                    "threadId": thread_id,
                    "runId": run_id,
                }
            )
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
        abstained = False
        try:
            stream = await agent.client.chat(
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
                    yield format_sse_event(
                        {
                            "type": "TEXT_MESSAGE_CONTENT",
                            "messageId": message_id,
                            "delta": delta,
                        }
                    )
        except Exception as exc:
            abstained = True
            full_answer = (
                f"Error communicating with local Ollama model "
                f"({settings.ollama_chat_model}): {exc}"
            )
            yield format_sse_event(
                {
                    "type": "TEXT_MESSAGE_CONTENT",
                    "messageId": message_id,
                    "delta": full_answer,
                }
            )

        yield format_sse_event(
            {
                "type": "TEXT_MESSAGE_END",
                "messageId": message_id,
            }
        )

        if not abstained:
            lower_ans = full_answer.lower()
            abstained = any(
                phrase in lower_ans
                for phrase in (
                    "does not contain",
                    "could not find",
                    "not mentioned in the provided context",
                )
            )

        a2ui_messages = build_answer_surface(
            surface_id=surface_id,
            answer_text=full_answer,
            citations=[] if abstained else citations,
            abstained=abstained,
            warning=None if abstained else warning,
        )
        yield format_sse_event(
            {
                "type": "STATE_SNAPSHOT",
                "snapshot": {
                    "surfaceId": surface_id,
                    "abstained": abstained,
                    "warning": None if abstained else warning,
                    "citations": [] if abstained else citations,
                    "a2ui": a2ui_messages,
                },
            }
        )
        for a2ui_msg in a2ui_messages:
            yield format_sse_event(
                {
                    "type": "CUSTOM",
                    "name": "a2ui",
                    "value": a2ui_msg,
                }
            )

        yield format_sse_event(
            {
                "type": "RUN_FINISHED",
                "threadId": thread_id,
                "runId": run_id,
            }
        )
    except Exception as exc:
        yield format_sse_event(
            {
                "type": "RUN_ERROR",
                "message": str(exc),
                "code": "INTERNAL_ERROR",
            }
        )
