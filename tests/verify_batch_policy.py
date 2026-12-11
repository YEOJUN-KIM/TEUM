"""New-theory batch size policy (ST-UX-20261211): PC and Android share one rule: every default and extra batch is NEW_BATCH_SIZE (5),
concepts first seen today never shrink it. Only an
unfinished remainder (kept exactly as it is) or a shortage of eligible unseen concepts yields fewer; nothing is topped up
or refilled. Synthetic temp DBs only; FSRS and records are never rewritten."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import testguard  # isolation first
from store import Store, ROOT, NEW_BATCH_SIZE, now


def tearDownModule():
    testguard.assert_real_db_unchanged()


class BatchPolicy(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-batchpolicy-", dir=ROOT / "data")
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

    def unseen(self, deck):
        with self.store.connect() as db:
            return self.store._unseen(db, deck)

    def first_deck_with(self, n):
        for d in self.store.deck_list():
            if len(self.unseen(d["id"])) >= n:
                return d["id"]
        self.skipTest("no deck with enough unseen synthetic concepts")

    def test_default_batch_is_five_per_deck_or_the_supply(self):
        sizes = {}
        for d in self.store.deck_list():
            want = min(NEW_BATCH_SIZE, len(self.unseen(d["id"])))
            s = self.store.study_state(deck=d["id"])
            sizes[d["id"]] = (s["batch"]["total"] if s["stage"] == "theory" else 0, want)
        self.assertTrue(all(got == want for got, want in sizes.values()), sizes)
        self.assertTrue(any(got == NEW_BATCH_SIZE for got, _ in sizes.values()), sizes)

    def _graded_today(self, deck, n):
        stamp = now().isoformat()
        for cid in self.unseen(deck)[:n]:
            self.sql("UPDATE cards SET reviews=1, level=3, first_seen=?, last_review=? WHERE id=?", stamp, stamp, cid)

    def test_same_day_records_do_not_shrink_the_default_batch(self):
        deck = self.first_deck_with(NEW_BATCH_SIZE + 3)
        self._graded_today(deck, 3)   # concepts of the deck first graded today (imported/restored state)
        s = self.store.study_state(deck=deck)
        self.assertEqual((s["stage"], s["batch"]["total"]), ("theory", NEW_BATCH_SIZE))
        self.assertEqual(self.store.stats(deck=deck)["theory_remaining"], NEW_BATCH_SIZE)

    def test_counter_follows_active_batch_remaining(self):
        deck = self.first_deck_with(NEW_BATCH_SIZE)
        s = self.store.study_state(deck=deck)
        b = s["batch"]
        self.store.batch_theory(b["id"], s["theory"]["concept_id"], "understood")
        left = self.store.stats(deck=deck)["theory_remaining"]
        s2 = self.store.study_state(deck=deck)
        self.assertEqual(left, s2["batch"]["total"] - s2["batch"]["theory_done"])

    def test_default_then_extra_are_five_each_and_disjoint(self):
        deck = self.first_deck_with(2 * NEW_BATCH_SIZE)
        s = self.store.study_state(deck=deck)
        first = [c["id"] for c in s["batch"]["concepts"]]
        while s["stage"] == "theory":
            s = self.store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood")
        r = self.store.extra_new_batch(s["batch"]["id"], deck)
        self.assertTrue(r["created"])
        second = [c["id"] for c in r["batch"]["concepts"]]
        self.assertEqual((len(first), len(second), set(first) & set(second)), (5, 5, set()))

    def test_unfinished_remainder_is_carried_over_never_topped_up(self):
        deck = self.first_deck_with(NEW_BATCH_SIZE)
        s = self.store.study_state(deck=deck)
        for _ in range(3):
            s = self.store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood")
        left = [c["id"] for c in s["batch"]["concepts"]][3:]
        self.assertEqual(len(left), 2)
        self.sql("UPDATE batches SET day='2000-01-01'")      # the next day: yesterday's remainder is still pending
        s2 = self.store.study_state(deck=deck)
        self.assertEqual((s2["stage"], s2["batch"]["id"] == s["batch"]["id"], s2["theory"]["concept_id"]), ("theory", True, left[0]))
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)             # no second batch while theory is unfinished
        self.assertEqual(self.store.stats()["theory_remaining"] >= 2, True)
        self.assertEqual(len(self.sql("SELECT * FROM batch_items")), 5)          # no top-up of the remainder

    def test_supply_shortage_gives_fewer_without_artificial_refill(self):
        deck = self.first_deck_with(NEW_BATCH_SIZE)
        short = self.unseen(deck)[:3]
        with patch.object(Store, "_unseen", lambda self_, db, d=None: [c for c in short if d is None or self_.DECK_OF.get(c) == d]):
            s = self.store.study_state(deck=deck)
        self.assertEqual((s["stage"], s["batch"]["total"]), ("theory", 3))
        self.assertEqual({c["id"] for c in s["batch"]["concepts"]}, set(short))

    def test_remaining_drops_only_on_first_completion_and_backward_reads_never_undo(self):
        deck = self.first_deck_with(NEW_BATCH_SIZE)
        self.store.DEDUCT_FIRST_SEEN_TODAY = False
        s = self.store.study_state(deck=deck)
        ids = [c["id"] for c in s["batch"]["concepts"]]
        seen = []
        for k in range(NEW_BATCH_SIZE):
            self.assertEqual((s["batch"]["pos"], s["batch"]["theory_done"], self.store.stats(deck=deck)["theory_remaining"]),
                             (k + 1, k, NEW_BATCH_SIZE - k))
            for cid in ids[:k]:                      # paging backward = read-only theory fetches
                self.store.theory(cid)
            self.assertEqual(self.store.stats(deck=deck)["theory_remaining"], NEW_BATCH_SIZE - k)
            s = self.store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood") if s["stage"] == "theory" else s
            if k == 2:                               # reopen the app mid-batch: same position, same counts
                reopened = Store(self.db)
                reopened.DEDUCT_FIRST_SEEN_TODAY = False
                r = reopened.study_state(create=False, deck=deck)
                self.assertEqual((r["batch"]["pos"], r["batch"]["theory_done"], reopened.stats(deck=deck)["theory_remaining"]), (4, 3, 2))
        self.assertEqual(self.sql("SELECT count(*) n FROM batch_items WHERE theory='understood'")[0]["n"], NEW_BATCH_SIZE)

    def test_fsrs_and_records_are_not_touched_by_admission(self):
        deck = self.first_deck_with(NEW_BATCH_SIZE)
        before = (self.sql("SELECT * FROM cards ORDER BY id"), self.sql("SELECT * FROM attempts"))
        self.store.study_state(deck=deck)
        self.assertEqual((self.sql("SELECT * FROM cards ORDER BY id"), self.sql("SELECT * FROM attempts")), before)


if __name__ == "__main__":
    unittest.main()
