"""ST-05 theory-first flow checks. Uses only an isolated temporary DB; never data/study.sqlite3."""
import sqlite3
from contextlib import closing
import os
import tempfile
import unittest
from pathlib import Path

import testguard  # isolation first: must precede server/store imports
from fastapi.testclient import TestClient
from content import LESSONS, THEORY
from store import Store, ROOT

def tearDownModule():
    testguard.assert_real_db_unchanged()

class TheoryFlow(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-theory-", dir=ROOT / "data")
        self.db = Path(self.temp.name) / "test.sqlite3"
        self.assertNotEqual(self.db.resolve(), (ROOT / "data" / "study.sqlite3").resolve())
        self.store = Store(self.db)
    def tearDown(self):
        self.temp.cleanup()

    def test_theory_content_complete_korean(self):
        for l in LESSONS:
            t = self.store.theory(l["id"])
            for k in ("summary", "purpose", "usage", "example", "caution"):
                self.assertTrue(t[k].strip(), (l["id"], k))
                self.assertRegex(t[k], r"[가-힣]")
        self.assertEqual(set(THEORY), {l["id"] for l in LESSONS})
        with self.assertRaises(ValueError): self.store.theory("nope")

    def test_theory_before_quiz_and_explicit_start(self):
        lesson = self.store.next_lesson()
        self.assertEqual(lesson["stage"], "theory")
        self.assertNotIn("question", lesson["theory"])
        # Viewing theory (even repeatedly) creates no attempt.
        self.store.next_lesson()
        self.assertEqual(self.store.history(), [])
        cid = lesson["theory"]["concept_id"]
        q = self.store.start_quiz(cid)
        self.assertEqual((q["concept_id"], q["kind"], q["status"]), (cid, "mcq", "open"))
        self.assertNotIn("correct_index", q)
        # Reloading resumes the single open question (one at a time), no second attempt.
        again = self.store.next_lesson()
        self.assertEqual((again["stage"], again["attempt"]["id"]), ("quiz", q["id"]))
        self.assertEqual(self.store.start_quiz(cid)["id"], q["id"])
        self.assertEqual(len(self.store.history()), 1)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM theory_views").fetchone()[0], 1)

    def test_grade_feedback_then_next_concept(self):
        first = self.store.next_lesson()["theory"]["concept_id"]
        q = self.store.start_quiz(first)
        graded = self.store.answer(q["id"], 0)
        self.assertEqual(graded["status"], "graded")
        self.assertTrue(graded["feedback"] and graded["note"] and "correct_index" in graded)
        nxt = self.store.next_lesson()
        self.assertEqual(nxt["stage"], "theory")
        self.assertNotEqual(nxt["theory"]["concept_id"], first)
        self.assertEqual(self.store.catalog()[[l["id"] for l in LESSONS].index(first)]["reviews"], 1)

    def test_daily_limit_done_and_practice(self):
        for _ in range(5):
            cid = self.store.next_lesson()["theory"]["concept_id"]
            q = self.store.start_quiz(cid)
            self.store.answer(q["id"], 0)
        self.assertEqual(self.store.next_lesson()["stage"], "done")
        self.assertEqual(self.store.next_lesson(practice=True)["stage"], "theory")
        with self.assertRaises(ValueError): self.store.next_lesson(concept_id="unknown")
        with self.assertRaises(ValueError): self.store.start_quiz("unknown")

    def test_written_flow_and_fsrs_unchanged(self):
        t = self.store.next_lesson(practice=True, concept_id="http")
        self.assertEqual(t["theory"]["concept_id"], "http")
        q = self.store.next_question(True, "http", "written")  # existing API still works
        self.store.answer(q["id"], "같은 요청을 반복해도 상태가 같습니다.")
        self.assertEqual(self.store.next_lesson(concept_id="http")["stage"], "quiz")
        self.assertEqual(self.store.evaluate(q["id"], 4, "합성 평가")["level"], 4)

    def test_http_api_isolated(self):
        import server
        self.assertIsNone(server.store._inst)  # importing server opened no DB
        self.addCleanup(setattr, server, "store", server.store)  # restore the lazy store afterwards
        server.store = self.store
        c = TestClient(server.app, base_url="http://127.0.0.1")
        r = c.post("/api/lesson", json={}).json()
        self.assertEqual(r["stage"], "theory")
        cid = r["theory"]["concept_id"]
        self.assertEqual(c.get("/api/theory/" + cid).status_code, 200)
        q = c.post("/api/quiz", json={"concept_id": cid}).json()
        self.assertEqual(q["status"], "open")
        a = c.post("/api/answer", json={"attempt_id": q["id"], "answer": 0}).json()
        self.assertEqual(a["status"], "graded")
        self.assertEqual(c.post("/api/lesson", json={}).json()["stage"], "theory")
        self.assertEqual(c.post("/api/lesson", json={"bad": 1}).status_code, 422)
        self.assertEqual(c.post("/api/quiz", json={"concept_id": "x"}).status_code, 409)
        self.assertEqual(c.get("/api/theory/x").status_code, 409)

    def test_import_has_no_db_side_effect(self):
        import importlib, server
        before = testguard.fingerprint()
        importlib.reload(server)
        self.assertIsNone(server.store._inst)
        self.assertEqual(testguard.fingerprint(), before)
        self.assertNotEqual(os.environ["STUDY_DB"], str(testguard.REAL))

    def test_migration_from_old_db(self):
        old = Path(self.temp.name) / "old.sqlite3"
        s = Store(old)
        q = s.next_question(); s.answer(q["id"], 0)
        with closing(sqlite3.connect(old)) as c:
            c.execute("DROP TABLE theory_views")
            c.commit()
        s2 = Store(old)  # reopening an older schema adds the table without losing data
        self.assertEqual(s2.stats()["graded"], 1)
        self.assertEqual(s2.next_lesson()["stage"], "theory")

if __name__ == "__main__":
    unittest.main(verbosity=2)
