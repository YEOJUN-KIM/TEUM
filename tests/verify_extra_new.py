"""'추가 새 학습': explicit extra new-theory batches (5 concepts each). Synthetic temp DBs only; no AI calls."""
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import testguard  # isolation first
from fastapi.testclient import TestClient
import server
from store import Store, ROOT, NEW_BATCH_SIZE


def tearDownModule():
    testguard.assert_real_db_unchanged()


class ExtraNew(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-extranew-", dir=ROOT / "data")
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

    def finish_theory(self, store=None, n=None):
        store = store or self.store
        s = store.study_state()
        done = 0
        while s["stage"] == "theory" and (n is None or done < n):
            s = store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood")
            done += 1
        return s

    def batches(self):
        return self.sql("SELECT id,day,phase FROM batches ORDER BY created,rowid")

    def items(self, bid):
        return [r["concept_id"] for r in self.sql("SELECT concept_id FROM batch_items WHERE batch_id=? ORDER BY pos", bid)]

    def snapshot(self):
        return {t: self.sql(f"SELECT * FROM {t}") for t in ("batches", "batch_items", "attempts", "cards")}

    def test_legacy_ten_is_five_and_extra_adds_five_disjoint_then_repeats(self):
        self.sql("INSERT INTO settings(key,value) VALUES ('daily_new_limit','10')")
        s = self.finish_theory()
        self.assertEqual((s["stage"], s["batch"]["total"]), ("quiz_gate", 5))
        x = s["batch"]["extra_new"]
        self.assertEqual((x["available"], x["count"]), (True, 5))
        first = self.items(s["batch"]["id"])
        before = self.snapshot()
        r = self.store.extra_new_batch(s["batch"]["id"])
        self.assertTrue(r["created"])
        self.assertEqual((r["stage"], r["batch"]["total"], r["batch"]["theory_done"]), ("theory", NEW_BATCH_SIZE, 0))
        self.assertEqual(self.store.stats()["theory_remaining"], 5)  # counter equals the real unfinished count at once
        second = self.items(r["batch"]["id"])
        self.assertFalse(set(first) & set(second))
        after = self.snapshot()
        for t in ("batches", "batch_items", "attempts", "cards"):  # nothing existing is deleted/reassigned/rewritten
            for row in before[t]:
                self.assertIn(row, after[t])
        self.assertEqual(self.sql("SELECT value FROM settings WHERE key='daily_new_limit'")[0]["value"], "10")
        # counter follows confirmations, then repeat once more
        r = self.finish_theory(n=2)
        self.assertEqual(self.store.stats()["theory_remaining"], 3)
        s = self.finish_theory()
        self.assertEqual((s["stage"], s["batch"]["id"]), ("quiz_gate", r["batch"]["id"]))
        self.assertEqual(self.store.stats()["theory_remaining"], 0)
        r3 = self.store.extra_new_batch(s["batch"]["id"])
        self.assertTrue(r3["created"])
        third = self.items(r3["batch"]["id"])
        self.assertFalse(set(third) & (set(first) | set(second)))
        self.assertEqual(len(self.batches()), 3)

    def test_duplicate_stale_and_unfinished_requests_create_nothing(self):
        s = self.finish_theory()
        bid = s["batch"]["id"]
        self.assertTrue(self.store.extra_new_batch(bid)["created"])
        again = self.store.extra_new_batch(bid)  # double click / retry
        self.assertFalse(again["created"])
        self.assertEqual(again["stage"], "theory")
        self.assertEqual(len(self.batches()), 2)
        s = self.finish_theory()  # the extra batch is now complete; the retry of the OLD request is stale
        stale = self.store.extra_new_batch(bid)
        self.assertFalse(stale["created"])
        self.assertEqual(len(self.batches()), 2)
        self.assertTrue(self.store.extra_new_batch(s["batch"]["id"])["created"])
        # unfinished theory: any id is refused
        self.assertFalse(self.store.extra_new_batch(s["batch"]["id"])["created"])
        self.assertEqual(len(self.batches()), 3)

    def test_concurrent_requests_and_restart_create_one_batch(self):
        s = self.finish_theory()
        bid, results = s["batch"]["id"], []

        def go():
            try:
                results.append(Store(self.db).extra_new_batch(bid)["created"])
            except Exception as e:  # noqa
                results.append(repr(e))
        ts = [threading.Thread(target=go) for _ in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(results, key=str), [False] * 5 + [True], results)  # no exceptions
        self.assertEqual(len(self.batches()), 2)
        restarted = Store(self.db)
        self.assertFalse(restarted.extra_new_batch(bid)["created"])
        self.assertEqual(restarted.study_state()["batch"]["id"], self.batches()[1]["id"])
        self.assertEqual(len(self.batches()), 2)

    def test_shortage_and_exhaustion(self):
        s = self.finish_theory()
        with patch.object(Store, "_unseen", lambda self_, db, deck=None: ["transaction", "http", "index"]):
            self.assertEqual(self.store.study_state()["batch"]["extra_new"]["count"], 3)
            r = self.store.extra_new_batch(s["batch"]["id"])
            self.assertEqual((r["created"], r["batch"]["total"]), (True, 3))
        s = self.finish_theory()
        with patch.object(Store, "_unseen", lambda self_, db, deck=None: []):
            x = self.store.study_state()["batch"]["extra_new"]
            self.assertEqual((x["available"], x["reason"]), (False, "exhausted"))
            r = self.store.extra_new_batch(s["batch"]["id"])
            self.assertFalse(r["created"])
            self.assertEqual(r["stage"], "quiz_gate")
            self.assertTrue(r["message"])
        self.assertEqual(len(self.batches()), 2)

    def test_previous_day_unfinished_queue_blocks_extra_and_orders_first(self):
        self.finish_theory(n=2)  # 3 left unfinished
        self.sql("UPDATE batches SET day='2000-01-01'")
        old = self.batches()[0]["id"]
        r = self.store.extra_new_batch(old)
        self.assertFalse(r["created"])
        self.assertEqual((r["stage"], r["batch"]["id"]), ("theory", old))  # older unfinished batch is served first
        self.assertEqual(len(self.batches()), 1)
        s = self.finish_theory(n=3)  # finishing the old batch makes today's daily batch appear (not extra)
        self.assertEqual(s["stage"], "theory")
        self.assertEqual(self.sql("SELECT day FROM batches ORDER BY created,rowid")[0]["day"], "2000-01-01")
        today = s["batch"]["id"]
        self.assertNotEqual(today, old)
        s = self.finish_theory()
        r = self.store.extra_new_batch(today)
        self.assertTrue(r["created"])
        self.assertEqual([b["phase"] for b in self.batches()], ["theory", "theory", "theory"])

    def test_rejected_request_has_no_side_effects_and_midnight_gate(self):
        s = self.finish_theory()
        r = self.store.extra_new_batch("bogus-id")  # invalid anchor
        self.assertFalse(r["created"])
        self.assertEqual(len(self.batches()), 1)
        self.sql("UPDATE batches SET day='2000-01-01'")  # midnight passed; yesterday fully confirmed
        with self.store.connect() as db:
            db.execute("UPDATE cards SET first_seen='2026-12-09T00:00:00+09:00' WHERE id IN (SELECT concept_id FROM batch_items)")
        stale = self.store.extra_new_batch("bogus-id")
        self.assertFalse(stale["created"])
        self.assertEqual(len(self.batches()), 1)  # a rejected explicit request never admits a daily batch
        r = self.store.extra_new_batch(s["batch"]["id"])
        self.assertTrue(r["created"])  # explicit request gets the full 5 even if first-seen today >= 5
        self.assertEqual(r["batch"]["total"], 5)

    def test_open_attempt_fsrs_and_five_unit_quiz_gate_preserved(self):
        s = self.finish_theory()
        b1 = s["batch"]["id"]
        q = self.store.batch_start_quiz(b1)
        self.assertEqual(q["stage"], "quiz")
        attempt = q["attempt"]["id"]
        cards_before = self.sql("SELECT * FROM cards")
        r = self.store.extra_new_batch(b1)  # batch 1's quiz was started; extra is still allowed (theory is finished)
        self.assertTrue(r["created"])
        b2 = r["batch"]["id"]
        self.assertEqual(self.sql("SELECT * FROM cards"), cards_before)
        p = self.store.problem_state()
        self.assertEqual((p["stage"], p["attempt"]["id"]), ("quiz", attempt))  # open attempt resumes unchanged
        self.assertTrue(set(self.items(b2)).isdisjoint({p["attempt"]["concept_id"]}))
        self.finish_theory()
        self.assertEqual(self.sql("SELECT phase FROM batches WHERE id=?", b2)[0]["phase"], "theory")  # own gate per batch
        started = self.store.batch_start_quiz(b2)
        self.assertEqual(started["stage"], "quiz")
        self.assertEqual(self.sql("SELECT phase FROM batches WHERE id=?", b2)[0]["phase"], "quiz")

    def test_unfinished_extra_theory_questions_stay_locked(self):
        s = self.finish_theory()
        r = self.store.extra_new_batch(s["batch"]["id"])
        extra_ids = set(self.items(r["batch"]["id"]))
        p = self.store.problem_state()
        if p["stage"] == "quiz":
            self.assertNotIn(p["attempt"]["concept_id"], extra_ids)
        self.assertTrue(p["counts"]["theory_incomplete"])

    def test_http_endpoint_and_settings_ui_contract(self):
        with patch.object(server, "store", self.store):
            c = TestClient(server.app)
            s = self.finish_theory()
            self.assertEqual(c.post("/api/batch/extra", json={"after_batch_id": s["batch"]["id"], "x": 1}).status_code, 422)
            r = c.post("/api/batch/extra", json={"after_batch_id": s["batch"]["id"]}).json()
            self.assertTrue(r["created"])
            self.assertEqual(c.post("/api/batch/extra", json={"after_batch_id": s["batch"]["id"]}).json()["created"], False)
            self.assertEqual(c.get("/api/stats").json()["theory_remaining"], 5)
            self.assertEqual(c.get("/api/settings").json(), {"daily_new_limit": 5, "daily_review_limit": None})
            self.assertEqual(c.post("/api/settings", json={"daily_review_limit": 7}).json()["daily_review_limit"], 7)


if __name__ == "__main__":
    unittest.main()
