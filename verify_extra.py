"""ST-07 extra learning checks. Uses only isolated temporary DBs; never data/study.sqlite3."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import testguard  # isolation first: must precede server/store imports
from fastapi.testclient import TestClient
from fsrs import Card
from content import LESSONS
from store import Store, ROOT

def tearDownModule():
    testguard.assert_real_db_unchanged()

class ExtraLearning(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-extra-", dir=ROOT / "data")
        self.db = Path(self.temp.name) / "test.sqlite3"
        self.assertNotEqual(self.db.resolve(), testguard.REAL.resolve())
        self.store = Store(self.db)
    def tearDown(self):
        self.temp.cleanup()

    def base_day(self, n=5):
        for _ in range(n):
            cid = self.store.next_lesson()["theory"]["concept_id"]
            self.store.answer(self.store.start_quiz(cid)["id"], 0)

    def finish(self, attempt):
        if attempt["kind"] == "mcq":
            return self.store.answer(attempt["id"], 0)
        self.store.answer(attempt["id"], "내 말로 설명한 답변입니다.")
        return self.store.evaluate(attempt["id"], 3, "합성 평가")

    def run_session(self, quota, mode="review"):
        sid = self.store.extra_start(quota, mode)["session"]["id"]
        served = []
        while True:
            r = self.store.extra_next(sid)
            if r.get("done"):
                return sid, served, r
            served.append(r["attempt"])
            self.finish(r["attempt"])

    def test_requires_studied_concepts_and_valid_quota(self):
        for mode in ("review", "applied", "new"):
            with self.assertRaises(ValueError): self.store.extra_start(5, mode)
        self.base_day(1)
        for bad in (0, 2, 3, 11, "5", True, None):
            with self.assertRaises(ValueError): self.store.extra_start(bad, "review")
        with self.assertRaises(ValueError): self.store.extra_start(1, "bogus")

    def test_quota_1_5_10_separate_stats_no_duplicate_questions(self):
        self.base_day()
        self.assertEqual(self.store.next_lesson()["stage"], "done")  # base default of 5 reached
        base_before = self.store.stats()["base"]
        self.assertEqual((base_before["graded"], self.store.stats()["extra"]["graded"]), (5, 0))
        _, one, _ = self.run_session(1)
        self.assertEqual(len(one), 1)
        _, five, d5 = self.run_session(5)
        self.assertEqual((len(five), d5["reason"]), (5, "quota"))
        sid, ten, d10 = self.run_session(10)
        # 5 concepts x 3 question kinds = 15 per day; 5 base + 1 + 5 already used -> only 4 left, never repeated
        self.assertEqual((len(ten), d10["reason"]), (4, "exhausted"))
        s = self.store.stats()
        self.assertEqual(s["base"]["graded"], 5)           # base untouched by extra work
        self.assertEqual(s["extra"]["graded"], 10)
        self.assertEqual(s["graded"], 15)
        self.assertEqual(s["daily_new_limit"], 5)
        with closing(sqlite3.connect(self.db)) as c:
            pairs = c.execute("SELECT concept_id,kind FROM attempts").fetchall()
            self.assertEqual(len(pairs), len(set(pairs)))
            self.assertEqual(c.execute("SELECT count(*) FROM attempts WHERE origin='extra'").fetchone()[0], 10)
        self.assertEqual(self.store.next_lesson()["stage"], "done")  # extra never raises the base limit

    def test_full_quota_10_when_pool_allows(self):
        self.base_day()
        _, ten, d = self.run_session(10)
        self.assertEqual((len(ten), d["reason"]), (10, "quota"))
        self.assertEqual(len({(a["concept_id"], a["kind"]) for a in ten}), 10)

    def test_applied_mode_only_application_questions(self):
        self.base_day(2)
        _, served, _ = self.run_session(5, "applied")
        self.assertTrue(served and all(a["kind"] == "application" and a["origin"] == "extra" for a in served))
        self.assertEqual(len(served), 2)  # only the 2 studied concepts, each application question once

    def test_fsrs_preserved_for_extra_review(self):
        self.base_day()
        cid = LESSONS[0]["id"]
        before = {c["id"]: c for c in self.store.catalog()}
        sid = self.store.extra_start(1)["session"]["id"]
        a = self.store.extra_next(sid)["attempt"]
        # An unfinished extra question is resumed, never duplicated.
        self.assertEqual(self.store.extra_next(sid)["attempt"]["id"], a["id"])
        graded = self.finish(a)
        self.assertEqual(graded["status"], "graded")
        after = {c["id"]: c for c in self.store.catalog()}
        self.assertEqual(after[a["concept_id"]]["reviews"], before[a["concept_id"]]["reviews"] + 1)
        self.assertNotEqual(after[a["concept_id"]]["due"], before[a["concept_id"]]["due"])
        with closing(sqlite3.connect(self.db)) as c:
            log = json.loads(c.execute("SELECT fsrs_log FROM attempts WHERE id=?", (a["id"],)).fetchone()[0])
            self.assertIn("rating", log)
            Card.from_json(c.execute("SELECT fsrs FROM cards WHERE id=?", (a["concept_id"],)).fetchone()[0])
        others = [i for i in after if i != a["concept_id"]]
        self.assertTrue(all(after[i] == before[i] for i in others))  # other cards untouched
        self.assertTrue(cid)

    def test_extra_new_only_after_base_limit(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO settings(key,value) VALUES ('daily_new_limit','2')")
            c.commit()
        self.assertEqual(self.store.stats()["daily_new_limit"], 2)
        self.base_day(1)
        with self.assertRaises(ValueError): self.store.extra_start(1, "new")  # base limit not reached yet
        self.base_day(1)
        self.assertEqual(self.store.next_lesson()["stage"], "done")           # base limit 2 respected
        sid, served, _ = self.run_session(5, "new")
        self.assertEqual(len(served), 3)                                      # the 3 remaining new concepts
        self.assertTrue(all(a["kind"] == "mcq" and a["card_version"] == 0 for a in served))
        self.assertEqual(self.store.stats()["base"]["graded"], 2)

    def test_open_other_question_blocks_extra_and_session_validation(self):
        self.base_day()
        sid = self.store.extra_start(5)["session"]["id"]
        with self.assertRaises(ValueError): self.store.extra_next("nope")
        a = self.store.extra_next(sid)["attempt"]
        sid2 = self.store.extra_start(1)["session"]["id"]
        with self.assertRaises(ValueError): self.store.extra_next(sid2)  # a different unfinished question exists
        self.finish(a)
        self.assertEqual(self.store.extra_next(sid2)["attempt"]["origin"], "extra")

    def test_legacy_db_migrates_with_backup(self):
        old = Path(self.temp.name) / "old.sqlite3"
        with closing(sqlite3.connect(old)) as c:
            c.executescript("""CREATE TABLE cards(id TEXT PRIMARY KEY, fsrs TEXT NOT NULL, level INTEGER NOT NULL DEFAULT 1,
                reviews INTEGER NOT NULL DEFAULT 0, first_seen TEXT, last_review TEXT);
                CREATE TABLE attempts(id TEXT PRIMARY KEY, concept_id TEXT NOT NULL, kind TEXT NOT NULL, question TEXT NOT NULL,
                answer TEXT, status TEXT NOT NULL, level INTEGER, feedback TEXT, source TEXT, created TEXT NOT NULL,
                completed TEXT, card_version INTEGER NOT NULL, fsrs_log TEXT);
                INSERT INTO attempts(id,concept_id,kind,question,status,created,card_version) VALUES ('a1','http','mcq','q','open','2026-01-01T00:00:00+00:00',0);""")
            c.commit()
        s = Store(old)
        self.assertEqual(s.get_attempt("a1")["origin"], "base")
        self.assertEqual(len(list(Path(self.temp.name, "backups").glob("pre-migrate-*.sqlite3"))), 1)
        Store(old)  # second open: nothing to migrate, no second backup
        self.assertEqual(len(list(Path(self.temp.name, "backups").glob("pre-migrate-*.sqlite3"))), 1)

    def test_http_api(self):
        import server
        self.addCleanup(setattr, server, "store", server.store)
        server.store = self.store
        c = TestClient(server.app, base_url="http://127.0.0.1")
        self.assertEqual(c.get("/api/extra").json()["available"], {"review": 0, "applied": 0, "new": 0})
        self.assertEqual(c.post("/api/extra/start", json={"quota": 5}).status_code, 409)  # nothing studied yet
        self.base_day()
        self.assertEqual(c.post("/api/extra/start", json={"quota": 3}).status_code, 409)
        self.assertEqual(c.post("/api/extra/start", json={"quota": 1, "mode": "x"}).status_code, 422)
        self.assertEqual(c.post("/api/extra/start", json={"quota": 1, "extra": 1}).status_code, 422)
        sid = c.post("/api/extra/start", json={"quota": 5, "mode": "review"}).json()["session"]["id"]
        r = c.post("/api/extra/next", json={"session_id": sid}).json()
        self.assertEqual((r["attempt"]["origin"], r["session"]["remaining"]), ("extra", 4))
        a = r["attempt"]
        self.assertEqual(c.post("/api/answer", json={"attempt_id": a["id"], "answer": 0 if a["kind"] == "mcq" else "답"}).status_code, 200)
        st = c.get("/api/stats").json()
        self.assertEqual((st["base"]["graded"], st["extra"]["today_started"]), (5, 1))

if __name__ == "__main__":
    unittest.main(verbosity=2)
