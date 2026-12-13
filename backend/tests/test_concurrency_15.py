import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent.agui import AGUIMessage, AGUIRunRequest, stream_agui_chat
from app.agent.romi import RoMiAgent
from app.db.models import User


class _MockRetriever:
    def retrieve(self, db, user, query, top_k=5, include_historical=False):
        return [
            {
                "chunk_id": "c1",
                "text": "LOTO requires locking out all energy sources.",
                "metadata": {
                    "title": "LOTO SOP",
                    "version_label": "1.0",
                    "page_number": 1,
                    "version_id": "v1",
                    "approval_status": "Approved",
                },
            }
        ]


class _MockOllamaClient:
    async def chat(self, **kwargs):
        async def _gen():
            yield {"message": {"content": "LOTO requires locking out all energy sources."}}

        return _gen()


class TestConcurrency15(unittest.IsolatedAsyncioTestCase):
    async def test_15_concurrent_agui_requests_succeed(self):
        agent = RoMiAgent(retriever=_MockRetriever())
        agent.client = _MockOllamaClient()
        user = User(username="op1", password_hash="x", roles=["Employee"], departments=["Safety"])

        async def _run_one(idx: int):
            req = AGUIRunRequest(
                threadId=f"t-{idx}",
                runId=f"r-{idx}",
                messages=[AGUIMessage(role="user", content=f"What is LOTO? ({idx})")],
            )
            events = []
            async for raw in stream_agui_chat(agent, None, user, req):
                if raw.startswith("data: "):
                    events.append(json.loads(raw[6:].strip()))
            return events

        results = await asyncio.gather(*[_run_one(i) for i in range(15)])
        self.assertEqual(len(results), 15)
        for events in results:
            types = [e["type"] for e in events]
            self.assertIn("RUN_STARTED", types)
            self.assertIn("TEXT_MESSAGE_CONTENT", types)
            self.assertIn("RUN_FINISHED", types)
            self.assertNotIn("RUN_ERROR", types)


if __name__ == "__main__":
    unittest.main()
