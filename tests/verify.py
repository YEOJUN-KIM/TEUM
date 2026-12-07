"""Real local integration checks. Synthetic evaluation fixtures are never represented as AI output."""
import asyncio
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import testguard  # isolation first: must precede store/server imports
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from fsrs import Card
from store import Store, ROOT, APP

EVIDENCE = {"evaluation_fixture": "synthetic; NOT GPT Instant output", "checks": [], "metrics": {}}

class Checks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-", dir=ROOT / "data")
        self.db = Path(self.temp.name) / "test.sqlite3"
        self.store = Store(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_mcq_fsrs_and_atomic_duplicates(self):
        q = self.store.next_question()
        self.assertEqual(q["kind"], "mcq")
        self.assertNotIn("correct_index", q)
        self.assertNotIn("note", q)
        correct=q['options'].index(self.store.questions[q['question_id']]['options'][self.store.questions[q['question_id']]['correct']])
        timings=[]
        def submit():
            t=time.perf_counter()
            result=self.store.answer(q["id"], correct)
            timings.append((time.perf_counter()-t)*1000)
            return result
        with ThreadPoolExecutor(max_workers=5) as pool:
            results=list(pool.map(lambda _: submit(), range(5)))
        self.assertTrue(all(r["level"] == 3 for r in results))
        self.assertEqual(self.store.catalog()[0]["reviews"], 1)
        self.assertEqual(self.store.stats()["graded"], 1)
        card=self.store.catalog()[0]
        self.assertGreater(datetime.fromisoformat(card["due"]), datetime.now(timezone.utc))
        self.assertEqual(Store(self.db).get_attempt(q["id"])["status"], "graded")
        self.assertNotEqual(self.store.next_question()["concept_id"], q["concept_id"])
        with self.assertRaises(ValueError): self.store.answer(q["id"], (correct+1)%4)
        EVIDENCE["metrics"]["sqlite_mcq_concurrent_ms"]=timings

    def test_pending_evaluation_and_adaptive_selection(self):
        q=self.store.next_question(True,"transaction","written")
        self.store.answer(q["id"], "모두 성공하면 커밋하고 실패하면 롤백합니다.")
        self.assertEqual(len(self.store.pending()),1)
        # Pending answers survive a Store restart and cannot be answered twice.
        self.assertEqual(Store(self.db).next_question()["id"],q["id"])
        self.assertEqual(self.store.catalog()[0]["reviews"],0)
        result=self.store.evaluate(q["id"],4,"합성 검증 평가: 핵심과 활용을 설명함")
        self.assertEqual(result["source"],"manual_import_unverified")
        self.store.evaluate(q["id"],4,"합성 검증 평가: 핵심과 활용을 설명함")
        self.assertEqual(self.store.catalog()[0]["reviews"],1)
        with self.assertRaises(ValueError): self.store.evaluate(q["id"],3,"충돌 평가")
        with self.store.connect() as db:
            c=Card.from_json(db.execute("SELECT fsrs FROM cards WHERE id='transaction'").fetchone()[0])
            c.due=datetime.now(timezone.utc)-timedelta(seconds=1)
            db.execute("UPDATE cards SET fsrs=? WHERE id='transaction'",(c.to_json(),))
        adaptive=self.store.next_question()
        self.assertEqual(adaptive["concept_id"],"transaction")
        self.assertEqual(adaptive["kind"],"written")  # one graded success is low evidence: understanding form, not yet applied

    def test_validation_and_wrong_answer(self):
        q=self.store.next_question()
        for value in [-1,4,True,"0",None]:
            with self.assertRaises(ValueError): self.store.answer(q["id"],value)
        source=self.store.questions[q['question_id']]
        correct=q['options'].index(source['options'][source['correct']])
        r=self.store.answer(q["id"],(correct+1)%len(q['options']))
        self.assertEqual(r["level"],1)
        q=self.store.next_question(True,"http","written")
        for value in ["", " " ,"가"*4001,0]:
            with self.assertRaises(ValueError): self.store.answer(q["id"],value)
        with self.assertRaises(ValueError): self.store.evaluate(q["id"],4,"답변 제출 전")
        with self.assertRaises(ValueError): self.store.next_question(True,"unknown")
        with self.assertRaises(ValueError): Store(ROOT.parent/"outside.sqlite3")

    def test_real_http_server_restart(self):
        env=dict(os.environ,STUDY_DB=str(self.db))
        import httpx
        durations=[]
        attempt_id=None
        for iteration in range(2):
            process=subprocess.Popen([sys.executable,"-m","uvicorn","server:app","--app-dir",str(APP),"--host","127.0.0.1","--port","8876"],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                with httpx.Client(base_url="http://127.0.0.1:8876",timeout=2,trust_env=False) as client:
                    for _ in range(80):
                        try:
                            if client.get("/api/health").status_code==200: break
                        except httpx.HTTPError: pass
                        time.sleep(.1)
                    else: self.fail("Test server failed to start")
                    if iteration==0:
                        self.assertEqual(client.get("/").status_code,200)
                        self.assertEqual(client.get("/static/app.js").status_code,200)
                        q=client.post("/api/next",json={}).json()
                        attempt_id=q["id"]
                        t=time.perf_counter()
                        source=self.store.questions[q['question_id']]
                        correct=q['options'].index(source['options'][source['correct']])
                        response=client.post("/api/answer",json={"attempt_id":attempt_id,"answer":correct})
                        durations.append((time.perf_counter()-t)*1000)
                        self.assertEqual(response.status_code,200)
                        self.assertEqual(response.json()["level"],3)
                        self.assertEqual(client.post("/api/next",json={},headers={"Origin":"https://evil.example"}).status_code,403)
                        self.assertEqual(client.post("/api/next",content='{}',headers={"Content-Type":"text/plain"}).status_code,415)
                        self.assertEqual(client.get("/api/health",headers={"Host":"evil.example"}).status_code,400)
                        self.assertEqual(client.post("/api/answer",json={"attempt_id":attempt_id,"answer":True}).status_code,422)
                    else:
                        self.assertEqual(client.get("/api/attempt/"+attempt_id).json()["status"],"graded")
                        self.assertEqual(client.get("/api/stats").json()["graded"],1)
                        self.assertFalse(client.get("/api/health").json()["instant_direct_call"])
            finally:
                process.terminate()
                process.wait(timeout=10)
        EVIDENCE["metrics"]["real_http_mcq_ms"]=durations

    def test_official_mcp_stdio_roundtrip(self):
        q=self.store.next_question(True,"http","written")
        self.store.answer(q["id"],"같은 요청을 재시도해도 서버의 의도한 상태 변화가 같아야 합니다.")
        async def check():
            params=StdioServerParameters(command=sys.executable,args=[str(APP/"server.py"),"--stdio"],env={**os.environ,"STUDY_DB":str(self.db)})
            async with stdio_client(params) as (read,write):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    names=[t.name for t in (await session.list_tools()).tools]
                    self.assertIn("study_save_evaluation",names)
                    self.assertTrue((await session.list_resources()).resources)
                    def unpack(r):
                        self.assertFalse(r.isError)
                        return json.loads(r.content[0].text)
                    result=unpack(await session.call_tool("study_pending",{}))
                    # List output may be emitted as one JSON item per text block.
                    text=json.dumps(result,ensure_ascii=False)
                    self.assertIn(q["id"],text)
                    connection=unpack(await session.call_tool("study_connection_check",{}))
                    self.assertFalse(connection["ai_request_sent"])
                    self.assertEqual(connection["instant_direct_call"],"unavailable")
                    EVIDENCE["mcp_connection"]=connection
                    t=time.perf_counter()
                    saved=unpack(await session.call_tool("study_save_evaluation",{"attempt_id":q["id"],"level":3,"feedback":"합성 테스트 평가: 멱등성의 의미를 설명함"}))
                    self.assertEqual(saved["source"],"mcp_client_unverified")
                    hist=await session.call_tool("study_history",{})
                    self.assertIn(q["id"],str(hist))
                    EVIDENCE["metrics"]["mcp_save_and_read_ms"]=(time.perf_counter()-t)*1000
        asyncio.run(check())
        self.assertEqual(Store(self.db).get_attempt(q["id"])["level"],3)

    def test_official_mcp_streamable_http(self):
        # Exercise the real mounted HTTP transport separately from stdio.
        from mcp.client.streamable_http import streamable_http_client
        import httpx
        env=dict(os.environ,STUDY_DB=str(self.db))
        process=subprocess.Popen([sys.executable,"-m","uvicorn","server:app","--app-dir",str(APP),"--host","127.0.0.1","--port","8877"],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(timeout=1,trust_env=False) as client:
                for _ in range(80):
                    try:
                        if client.get("http://127.0.0.1:8877/api/health").status_code==200: break
                    except httpx.HTTPError: pass
                    time.sleep(.1)
                else: self.fail("HTTP MCP test server failed to start")
            async def check():
                async with streamable_http_client("http://127.0.0.1:8877/mcp/mcp") as (read,write,_):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        result=await session.call_tool("study_stats",{})
                        self.assertFalse(result.isError)
                        self.assertIn('"concepts"',result.content[0].text)
            asyncio.run(check())
        finally:
            process.terminate()
            process.wait(timeout=10)

def tearDownModule():
    testguard.assert_real_db_unchanged()

if __name__ == "__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    EVIDENCE.update(tests_run=result.testsRun,failures=len(result.failures),errors=len(result.errors),success=result.wasSuccessful(),recorded_at=datetime.now(timezone.utc).isoformat())
    (ROOT/"verification.json").write_text(json.dumps(EVIDENCE,ensure_ascii=False,indent=2),encoding="utf-8")
    sys.exit(0 if result.wasSuccessful() else 1)
