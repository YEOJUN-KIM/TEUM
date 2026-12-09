"""stats()['theory_remaining']: read-only count of required unconfirmed theory. Synthetic temp DB only."""
import tempfile, unittest
from pathlib import Path
import testguard
from store import Store, ROOT


class TheoryRemaining(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='verify-trem-', dir=ROOT / 'data')
        self.path = Path(self.tmp.name) / 't.sqlite3'

    def tearDown(self):
        self.tmp.cleanup()
        testguard.assert_real_db_unchanged()

    def test_counts_pending_not_total_unseen(self):
        s = Store(self.path)
        st = s.stats()
        self.assertEqual(st['theory_remaining'], 5)          # today's target, batch not created yet
        self.assertGreater(st['remaining_catalog'], 5)        # not reused
        self.assertEqual(s.stats()['theory_remaining'], 5)    # stats() is read-only (idempotent)
        state = s.study_state()
        self.assertEqual(s.stats()['theory_remaining'], 5)
        want = 5
        while state['stage'] == 'theory':
            state = s.batch_theory(state['batch']['id'], state['theory']['concept_id'], 'understood')
            want -= 1
            self.assertEqual(s.stats()['theory_remaining'], max(want, 0))
        self.assertEqual(s.stats()['theory_remaining'], 0)

    def test_previous_incomplete_batch_included_without_duplicates(self):
        s = Store(self.path)
        s.study_state()
        with s.connect() as db:
            db.execute("UPDATE batches SET day='2000-01-01'")  # becomes a previous-day unfinished batch
        st = s.stats()
        self.assertEqual(st['theory_remaining'], 5)  # old batch pending; today's not double counted

    def test_batch_transition_does_not_reset_and_history_preserved(self):
        s = Store(self.path)
        state = s.study_state()
        for _ in range(3):  # 3 of 5 confirmed -> 2 left, then the batch day rolls over
            state = s.batch_theory(state['batch']['id'], state['theory']['concept_id'], 'understood')
        with s.connect() as db:
            db.execute("UPDATE batches SET day='2000-01-01'")
            before = db.execute("SELECT concept_id,theory FROM batch_items ORDER BY pos").fetchall()
        st = s.stats()
        self.assertEqual(st['theory_remaining'], 5)  # 2 unfinished + today's admission (3 new), dedup, no zero reset
        self.assertEqual(s.stats()['theory_remaining'], 5)
        state = s.study_state()
        self.assertEqual(state['stage'], 'theory')
        self.assertEqual(state['theory']['concept_id'], before[3][0])  # confirmed theory is not shown again
        with s.connect() as db:
            self.assertEqual(db.execute("SELECT concept_id,theory FROM batch_items ORDER BY pos").fetchall()[:3], before[:3])
        self.assertLessEqual(s.stats()['theory_remaining'], 5)

    def test_zero_when_all_confirmed(self):
        s = Store(self.path)
        state = s.study_state()
        while state['stage'] == 'theory':
            state = s.batch_theory(state['batch']['id'], state['theory']['concept_id'], 'understood')
        self.assertEqual(s.stats()['theory_remaining'], 0)
        self.assertEqual(s.stats()['theory_remaining'], 0)  # revisit stays 0


if __name__ == '__main__':
    unittest.main()
