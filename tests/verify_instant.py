"""ST-10: what can be verified WITHOUT a logged-in ChatGPT host. Synthetic temp DB only; no network, no AI, no account.
Proves: (a) official MCP SDK client round trip (pending -> save -> history) and its latency, (b) the app never claims Instant,
(c) the manual-import local fallback works. It does NOT and cannot prove GPT Instant grading (BLOCKED, see docs/INSTANT_FEASIBILITY.md)."""
import asyncio
import json
import os
import statistics
import sys
import tempfile
import time
import unittest
from pathlib import Path

import testguard  # isolation first
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from fastapi.testclient import TestClient
from store import Store, ROOT, APP

EVIDENCE = {"evaluation_fixture": "synthetic; NOT GPT Instant output", "mcp_roundtrip_ms": [], "fallback_ms": []}


def unpack(res):
    if res.structuredContent is not None:
        sc = res.structuredContent
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    return json.loads(res.content[0].text)


class Instant(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="instant-", dir=ROOT / "data")
        self.db = Path(self.tmp.name) / "test.sqlite3"
        self.store = Store(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mcp_roundtrip_and_no_instant_claim(self):
        q = self.store.next_question(True, "transaction", "written")
        self.store.answer(q["id"], "모두 성공하면 커밋하고 실패하면 롤백합니다.")

        async def go():
            params = StdioServerParameters(command=sys.executable, args=[str(APP / "server.py"), "--stdio"],
                                           env={**os.environ, "STUDY_DB": str(self.db)})
            async with stdio_client(params) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    check = unpack(await s.call_tool("study_connection_check", {}))
                    self.assertEqual(check["instant_direct_call"], "unavailable")
                    self.assertFalse(check["ai_request_sent"])
                    for _ in range(5):  # repeated reads: latency distribution of a local official-SDK round trip
                        t = time.perf_counter(); await s.call_tool("study_pending", {})
                        EVIDENCE["mcp_roundtrip_ms"].append(round((time.perf_counter() - t) * 1000, 2))
                    pending = unpack(await s.call_tool("study_pending", {}))
                    self.assertEqual(len(pending), 1)
                    t = time.perf_counter()
                    saved = unpack(await s.call_tool("study_save_evaluation", {"attempt_id": q["id"], "level": 3, "feedback": "합성 평가(Instant 아님)"}))
                    hist = unpack(await s.call_tool("study_history", {}))
                    EVIDENCE["save_and_history_ms"] = round((time.perf_counter() - t) * 1000, 2)
                    self.assertEqual(saved["source"], "mcp_client_unverified")
                    self.assertTrue(any(h["id"] == q["id"] for h in hist))
        asyncio.run(go())
        self.assertEqual(Store(self.db).get_attempt(q["id"])["source"], "mcp_client_unverified")
        self.assertNotEqual(Store(self.db).get_attempt(q["id"])["source"], "gpt_instant")

    def test_manual_import_fallback(self):
        os.environ["STUDY_DB"] = str(self.db)
        import server
        server.store._inst = self.store  # the app's own HTTP surface on the temp DB
        c = TestClient(server.app, base_url="http://127.0.0.1")
        q = self.store.next_question(True, "http", "written")
        self.store.answer(q["id"], "같은 요청을 여러 번 보내도 결과가 한 번과 같습니다.")
        t = time.perf_counter()
        res = c.post("/api/evaluation", json={"attempt_id": q["id"], "level": 4, "feedback": "합성 가져오기"})
        EVIDENCE["fallback_ms"].append(round((time.perf_counter() - t) * 1000, 2))
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["source"], "manual_import_unverified")
        self.assertFalse(c.get("/api/health").json()["ai_connected"])
        self.assertFalse(c.get("/api/health").json()["instant_direct_call"])
        server.store._inst = None

    @classmethod
    def tearDownClass(cls):
        testguard.assert_real_db_unchanged()
        ms = EVIDENCE["mcp_roundtrip_ms"]
        if ms:
            EVIDENCE["mcp_read_median_ms"] = statistics.median(ms)
        # Imported regression suites must not overwrite an existing workspace report.
        target = os.environ.get('STUDY_INSTANT_REPORT')
        if target or __name__ == '__main__':
            Path(target or ROOT / "instant-verification.json").write_text(json.dumps(EVIDENCE, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
