"""ST-11 daily batch / migration / curriculum checks. Temporary DBs only; never data/study.sqlite3; no AI calls."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import testguard  # isolation first
from fastapi.testclient import TestClient
from fsrs import Card
from content import BY_ID, LESSONS, THEORY, DICTIONARY_META
from store import Store, ROOT, SCHEMA_VERSION, now

ORIGINAL_IDS = ["transaction", "http", "index", "react-state", "data-leakage"]
DECK_IDS = ["transaction", "http", "index", "react-state", "normalization"]  # first 5 of the default (theory) deck


def tearDownModule():
    testguard.assert_real_db_unchanged()


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-batch-", dir=ROOT / "data")
        self.db = Path(self.temp.name) / "t.sqlite3"
        self.store = Store(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def sql(self, q, *a):
        with closing(sqlite3.connect(self.db)) as c:
            c.row_factory = sqlite3.Row
            rows = [dict(r) for r in c.execute(q, a)]
            c.commit()
            return rows

    def cards(self):
        return {r["id"]: r for r in self.sql("SELECT * FROM cards")}

    def theory_pass(self, n=None, not_understood=()):
        s = self.store.study_state()
        seen = []
        while s["stage"] == "theory":
            cid, bid = s["theory"]["concept_id"], s["batch"]["id"]
            seen.append(cid)
            if cid in not_understood:
                s = self.store.batch_theory(bid, cid, "not_understood")
                self.assertTrue(s["easy_shown"] and s["theory"]["easy"])
                s = self.store.batch_theory(bid, cid, "continue")
            else:
                s = self.store.batch_theory(bid, cid, "understood")
        return s, seen

    def quiz_all(self, s, correct=True):
        n = 0
        while s["stage"] == "quiz":
            a = s["attempt"]
            self.assertEqual(a["kind"], "mcq")
            source=self.store.questions[a['question_id']]
            index=a['options'].index(source['options'][source['correct']])
            self.store.answer(a["id"], index if correct else (index+1)%len(a['options']))
            n += 1
            s = self.store.problem_state()
        return s, n


class Curriculum(Base):
    def test_ids_stable_and_content_complete(self):
        ids = [l["id"] for l in LESSONS]
        self.assertEqual(ids[:5], ORIGINAL_IDS)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 20)
        self.assertGreaterEqual(len({l["category"] for l in LESSONS}), 8)
        for l in LESSONS:
            self.assertEqual(len(l["options"]), 4)
            self.assertEqual(len(set(l["options"])), 4, l["id"])
            self.assertIn(l["correct"], range(4))
            t = THEORY[l["id"]]
            for k in ("summary", "purpose", "usage", "example", "caution", "easy"):
                self.assertRegex(t[k], r"[가-힣]", (l["id"], k))
            self.assertTrue(DICTIONARY_META[l["id"]]["en"])
            self.assertRegex(l["id"], r"^[a-z0-9]+(-[a-z0-9]+)*$")

    def test_original_lesson_text_unchanged(self):
        self.assertEqual(BY_ID["transaction"]["question"], "계좌 이체에서 출금만 저장되는 일을 막으려면?")
        self.assertEqual(BY_ID["transaction"]["correct"], 0)
        self.assertEqual(BY_ID["data-leakage"]["correct"], 2)

    def test_seed_does_not_overwrite_existing_records(self):
        card = Card()
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE cards SET reviews=4, level=4, first_seen='2026-01-01T00:00:00+00:00', fsrs=? WHERE id='http'", (card.to_json(),))
            c.commit()
        before = self.cards()["http"]
        again = Store(self.db)
        self.assertEqual(self.cards()["http"], before)
        self.assertEqual(len(again.catalog()), 20)


class Flow(Base):
    def test_batch_of_five_theory_only_no_grade(self):
        before = self.cards()
        s = self.store.study_state()
        self.assertEqual((s["stage"], s["batch"]["total"], s["batch"]["pos"]), ("theory", 5, 1))
        self.assertNotIn("easy", s["theory"])
        self.assertNotIn("question", json.dumps(s["theory"], ensure_ascii=False).lower() if False else s["theory"])
        s, seen = self.theory_pass()
        self.assertEqual(seen, DECK_IDS)                    # curriculum order, up to 5 unseen concepts
        self.assertEqual(s["stage"], "quiz_gate")
        self.assertEqual(self.cards(), before)                  # understanding theory never touches FSRS
        self.assertEqual(self.sql("SELECT count(*) n FROM attempts")[0]["n"], 0)
        self.assertEqual(self.store.study_state()["stage"], "quiz_gate")   # stays until explicit start

    def test_not_understood_reveals_easy_and_resumes(self):
        s = self.store.study_state()
        cid, bid = s["theory"]["concept_id"], s["batch"]["id"]
        s2 = self.store.batch_theory(bid, cid, "not_understood")
        self.assertTrue(s2["easy_shown"])
        self.assertEqual(s2["theory"]["easy"], THEORY[cid]["easy"])
        again = Store(self.db).study_state()                     # restart-safe: still on the same concept with the easy text
        self.assertEqual((again["theory"]["concept_id"], again["easy_shown"]), (cid, True))
        self.assertEqual(self.store.batch_theory(bid, cid, "not_understood")["easy_shown"], True)  # idempotent
        nxt = self.store.batch_theory(bid, cid, "continue")
        self.assertEqual((nxt["stage"], nxt["batch"]["pos"], nxt["easy_shown"]), ("theory", 2, False))
        with self.assertRaises(ValueError):                       # cannot skip ahead
            self.store.batch_theory(bid, DECK_IDS[3], "understood")

    def test_completed_theory_starts_one_at_a_time(self):
        s, _ = self.theory_pass(not_understood={"index"})
        bid = s["batch"]["id"]
        s = self.store.batch_start_quiz(bid)
        self.assertEqual((s["stage"], s["kind"], s["batch"]["pos"]), ("quiz", "new", 1))
        first = s["attempt"]
        self.assertEqual(self.store.problem_state()["attempt"]["id"], first["id"])   # no second question yet
        self.assertEqual(self.sql("SELECT count(*) n FROM attempts")[0]["n"], 1)
        s, n = self.quiz_all(s)
        self.assertEqual((n, s["stage"]), (5, "waiting"))
        self.assertEqual(s['counts']['waiting'],5)
        c = self.cards()
        self.assertTrue(all(c[i]["reviews"] == 1 for i in DECK_IDS))
        self.assertTrue(all(c[l["id"]]["reviews"] == 0 for l in LESSONS if l['id'] not in DECK_IDS and self.store.DECK_OF[l['id']] != 'ai'))
        self.assertEqual(self.sql("SELECT count(*) n FROM theory_views")[0]["n"], 5)
        self.assertEqual(self.store.stats()["base"]["graded"], 5)
        with self.assertRaises(ValueError):
            self.store.batch_theory(bid, "transaction", "understood")

    def test_start_quiz_before_theory_done_rejected(self):
        s = self.store.study_state()
        with self.assertRaises(ValueError):
            self.store.batch_start_quiz(s["batch"]["id"])

    def test_persistent_resume_mid_theory_and_mid_quiz(self):
        s = self.store.study_state()
        s = self.store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood")
        s = self.store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood")
        r = Store(self.db).study_state()
        self.assertEqual((r["stage"], r["batch"]["pos"], r["theory"]["concept_id"]), ("theory", 3, DECK_IDS[2]))
        s, _ = self.theory_pass()
        s = self.store.batch_start_quiz(s["batch"]["id"])
        s = self.store.problem_state()
        self.store.answer(s["attempt"]["id"], 0)
        r = Store(self.db).problem_state()
        self.assertEqual((r["stage"], r["batch"]["pos"]), ("quiz", 2))
        self.assertEqual(r["batch"]["quiz_done"], 1)

    def test_one_batch_per_day_and_next_day_picks_unseen(self):
        s, _ = self.theory_pass()
        s, _ = self.quiz_all(self.store.batch_start_quiz(s["batch"]["id"]))
        self.assertEqual(s["stage"], "waiting")
        self.assertEqual(self.store.study_state()["stage"], "quiz_gate")   # completion stays theory-only
        self.sql("UPDATE batches SET day='2000-01-01'")
        self.sql("UPDATE cards SET first_seen='2000-01-01T00:00:00+00:00' WHERE first_seen IS NOT NULL")
        with self.store.connect() as db:
            expected = self.store._unseen(db, "theory")[:5]
        s2 = self.store.study_state()
        self.assertEqual(s2["stage"], "theory")
        s2, seen = self.theory_pass()
        self.assertEqual(seen, expected)
        self.assertEqual(len(seen), 5)
        self.assertEqual(len(set(seen) & set(DECK_IDS)), 0)

    def test_legacy_daily_limit_setting_is_ignored_and_preserved(self):
        self.sql("INSERT INTO settings(key,value) VALUES ('daily_new_limit','10')")
        s = self.store.study_state()
        self.assertEqual(s["batch"]["total"], 5)  # fixed 5 per batch; legacy 10 is not an admission size
        self.assertEqual(self.sql("SELECT value FROM settings WHERE key='daily_new_limit'")[0]["value"], "10")

    def test_review_starts_with_question_no_theory(self):
        s, _ = self.theory_pass()
        s, _ = self.quiz_all(self.store.batch_start_quiz(s["batch"]["id"]))
        card = Card.from_json(self.cards()["http"]["fsrs"])
        card.due = now() - timedelta(days=1)
        self.sql("UPDATE cards SET fsrs=? WHERE id='http'", card.to_json())
        self.assertEqual(self.store.problem_state()['stage'], 'quiz')  # due short-step repetitions now resume
        self.sql("UPDATE attempts SET completed='2000-01-01T00:00:00+00:00'")  # synthetic previous-day history
        r = self.store.problem_state("review")
        self.assertEqual((r["stage"], r["kind"]), ("quiz", "relearning"))
        self.assertEqual(r["attempt"]["concept_id"], "http")
        self.assertNotIn("theory", r)
        self.assertEqual(self.store.problem_state("review")["attempt"]["id"], r["attempt"]["id"])
        self.assertEqual(self.sql("SELECT count(*) n FROM batches")[0]["n"], 1)

    def test_extra_learning_compatible(self):
        s, _ = self.theory_pass()
        s = self.store.batch_start_quiz(s["batch"]["id"])
        self.assertEqual(self.store.extra_status()["available"], {"review": 0, "applied": 0})
        s, _ = self.quiz_all(s)
        with self.assertRaises(ValueError):
            self.store.extra_start(5, "new")
        sid = self.store.extra_start(5, "review")["session"]["id"]
        got = self.store.extra_next(sid)
        self.assertIn(got["attempt"]["concept_id"], DECK_IDS)
        self.assertEqual(self.store.stats()["base"]["graded"], 5)

    def test_foreign_open_attempt_does_not_replace_today_theory(self):
        q = self.store.next_question(True, "http", "mcq")
        r = self.store.study_state()
        self.assertEqual(r["stage"], "theory")
        self.assertNotIn("attempt", r)
        self.assertEqual(self.store.get_attempt(q["id"])["status"], "open")

    def test_legacy_endpoints_still_work(self):
        self.assertEqual(self.store.next_lesson()["stage"], "theory")
        self.assertEqual(self.store.next_question(True, "http", "mcq")["kind"], "mcq")


class Migration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-migrate-", dir=ROOT / "data")
        self.db = Path(self.temp.name) / "old.sqlite3"

    def tearDown(self):
        self.temp.cleanup()

    def make_old(self, version):
        card = Card()
        card.due = now() + timedelta(days=30)
        fsrs = card.to_json()
        with closing(sqlite3.connect(self.db)) as c:
            c.executescript("""
            CREATE TABLE cards(id TEXT PRIMARY KEY, fsrs TEXT NOT NULL, level INTEGER NOT NULL DEFAULT 1, reviews INTEGER NOT NULL DEFAULT 0, first_seen TEXT, last_review TEXT);
            CREATE TABLE theory_views(id TEXT PRIMARY KEY, concept_id TEXT NOT NULL, attempt_id TEXT, started TEXT NOT NULL);
            """)
            extra = ", origin TEXT NOT NULL DEFAULT 'base', extra_session TEXT" if version >= 2 else ""
            c.execute("CREATE TABLE attempts(id TEXT PRIMARY KEY, concept_id TEXT NOT NULL, kind TEXT NOT NULL, question TEXT NOT NULL, answer TEXT, status TEXT NOT NULL, level INTEGER, feedback TEXT, source TEXT, created TEXT NOT NULL, completed TEXT, card_version INTEGER NOT NULL, fsrs_log TEXT" + extra + ")")
            if version >= 2:
                c.execute("CREATE TABLE extra_sessions(id TEXT PRIMARY KEY, day TEXT NOT NULL, mode TEXT NOT NULL, quota INTEGER NOT NULL, created TEXT NOT NULL)")
                c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                c.execute("INSERT INTO settings VALUES ('daily_new_limit','4')")
            for cid in DECK_IDS:
                c.execute("INSERT INTO cards(id,fsrs,level,reviews,first_seen,last_review) VALUES (?,?,3,2,'2026-12-01T00:00:00+00:00','2026-12-01T00:00:00+00:00')", (cid, fsrs))
            c.execute("INSERT INTO attempts(id,concept_id,kind,question,answer,status,level,feedback,source,created,completed,card_version) VALUES ('a1','http','mcq','Q','1','graded',3,'ok','local_mcq','2026-12-01T00:00:00+00:00','2026-12-01T00:00:00+00:00',1)")
            c.execute(f"PRAGMA user_version={version}")
            c.commit()

    def check(self, version):
        self.make_old(version)
        with closing(sqlite3.connect(self.db)) as c0:
            raw_before = {r[0]: r[1:] for r in c0.execute("SELECT id,fsrs,level,reviews,first_seen,last_review FROM cards")}
        s = Store(self.db)
        backups = list((self.db.parent / "backups").glob("pre-migrate-*.sqlite3"))
        self.assertEqual(len(backups), 1)                                    # backup taken before any change
        with closing(sqlite3.connect(backups[0])) as b:
            self.assertEqual(b.execute("SELECT count(*) FROM attempts").fetchone()[0], 1)
            self.assertEqual(b.execute("PRAGMA user_version").fetchone()[0], version)
            self.assertEqual(b.execute("SELECT name FROM sqlite_master WHERE name='batches'").fetchone(), None)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            after = {r[0]: r[1:] for r in c.execute("SELECT id,fsrs,level,reviews,first_seen,last_review FROM cards")}
            for cid, row in raw_before.items():
                self.assertEqual(after[cid], row)                            # existing FSRS rows byte-identical
            self.assertEqual(len(after), 20)                                 # only new cards were added
            self.assertEqual(c.execute("SELECT count(*) FROM attempts").fetchone()[0], 1)
            for t in ("batches", "batch_items", "tutor_notes", "usage_log"):
                self.assertTrue(c.execute("SELECT name FROM sqlite_master WHERE name=?", (t,)).fetchone(), t)
        self.assertEqual(len(s.history()), 1)
        Store(self.db)
        self.assertEqual(len(list((self.db.parent / "backups").glob("pre-migrate-*.sqlite3"))), 1)  # no repeat backup
        # the app keeps working: batch picks only never-studied concepts (the 5 old ones have reviews>0)
        st = s.study_state()
        self.assertEqual(st["stage"], "theory")
        self.assertNotIn(st["theory"]["concept_id"], DECK_IDS)

    def test_v2_to_v3(self):
        self.check(2)

    def test_v1_to_v3(self):
        self.check(1)

    def test_fresh_db_makes_no_backup(self):
        Store(self.db)
        self.assertFalse((self.db.parent / "backups").exists())


class Http(Base):
    def setUp(self):
        super().setUp()
        import server
        self.server = server
        server.store._inst = self.store
        self.c = TestClient(server.app, base_url="http://127.0.0.1")

    def tearDown(self):
        self.server.store._inst = None
        super().tearDown()

    def test_api_flow(self):
        s = self.c.post("/api/study", json={}).json()
        self.assertEqual(s["stage"], "theory")
        self.assertEqual(self.c.post("/api/batch/theory", json={"batch_id": s["batch"]["id"], "concept_id": s["theory"]["concept_id"], "action": "bad"}).status_code, 422)
        self.assertEqual(self.c.post("/api/study", data="{}", headers={"content-type": "text/plain"}).status_code, 415)
        self.assertEqual(self.c.post("/api/batch/quiz", json={"batch_id": s["batch"]["id"]}).status_code, 409)
        for _ in range(5):
            s = self.c.post("/api/batch/theory", json={"batch_id": s["batch"]["id"], "concept_id": s["theory"]["concept_id"], "action": "understood"}).json()
        self.assertEqual(s["stage"], "quiz_gate")
        q = self.c.post("/api/batch/quiz", json={"batch_id": s["batch"]["id"]}).json()
        self.assertEqual(q["stage"], "quiz")
        self.assertNotIn("correct_index", q["attempt"])

    def test_dictionary_detail_has_easy_and_no_quiz(self):
        d = self.c.get("/api/dictionary/cors").json()
        self.assertTrue(d["easy"])
        self.assertNotIn("question", d)
        self.assertNotIn("options", d)


if __name__ == "__main__":
    unittest.main()
