"""Regressions for the two independent-review findings (F1 stale content after approval in another process,
F2 extra review widening past zero-weight intents). Synthetic disposable DBs only; never a factual approval."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testguard  # Must precede Store imports.
import concept_supply
import intent
from store import Store, ROOT, now

EVIDENCE = 'Synthetic review fixture only: compared question text, options, answer and explanation for test execution.'


def tearDownModule():
    testguard.assert_real_db_unchanged()


class ReviewFixes(unittest.TestCase):
    def setUp(self):
        os.environ.pop('STUDY_INTENT_GAP_POLICY', None)
        self._tmp = tempfile.TemporaryDirectory(prefix='review-fixes-', dir=ROOT / 'data')
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / 'synthetic.sqlite3'
        self.live = Store(self.path)

    def _approve_in_other_process(self, cid):
        code = ('import sys; sys.path.insert(0,sys.argv[1]); from store import Store; import concept_supply; '
                's=Store(sys.argv[2]); p=concept_supply.preview(s,sys.argv[4]); '
                'concept_supply.activate(s,sys.argv[4],p["sha256"],"SYNTHETIC process fixture",sys.argv[3],True)')
        child = subprocess.run([sys.executable, '-c', code, str(ROOT / 'app'), str(self.path), EVIDENCE, cid],
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(child.returncode, 0, child.stderr)

    def test_f1_live_store_sees_approval_from_another_process(self):
        live = self.live
        with live.connect() as db:
            db.execute('INSERT INTO batches(id,day,phase,created) VALUES (?,?,?,?)',
                       ('synthetic-batch', now().date().isoformat(), 'quiz', now().isoformat()))
            db.execute('INSERT INTO batch_items(batch_id,pos,concept_id,theory) VALUES (?,?,?,?)',
                       ('synthetic-batch', 0, 'transaction', 'understood'))
        before = live.problem_state()
        self.assertTrue(before['counts']['content_needed'] >= 1)
        self._approve_in_other_process('transaction')
        after = live.problem_state()
        self.assertEqual(after['stage'], 'quiz')
        self.assertEqual(after['counts']['content_needed'], 0)
        self.assertEqual(after['attempt']['question_id'], 'transaction:mcq:concept-v1')
        # The open attempt stays frozen: a later approval elsewhere never swaps its question.
        self._approve_in_other_process('index')
        again = live.problem_state()
        self.assertEqual(again['attempt']['id'], after['attempt']['id'])
        self.assertEqual(again['attempt']['question_id'], 'transaction:mcq:concept-v1')

    def test_f1_study_state_and_extra_sync_content(self):
        live = self.live
        self.assertNotIn('transaction:mcq:concept-v1', live.questions)
        self._approve_in_other_process('transaction')
        live.study_state()
        self.assertIn('transaction:mcq:concept-v1', live.questions)
        self._approve_in_other_process('index')
        self.assertNotIn('index:mcq:concept-v1', live.questions)
        try:
            live.extra_start(1, 'review')
        except ValueError:
            pass
        self.assertIn('index:mcq:concept-v1', live.questions)

    def test_f2_extra_review_after_again_never_widens_to_zero_weight_intent(self):
        live = self.live
        q = live.next_question(True, 'big-o', 'mcq')
        src = live.questions[q['question_id']]
        correct = q['options'].index(src['options'][src['correct']])
        self.assertEqual(live.answer(q['id'], (correct + 1) % 4)['level'], 1)
        with live.connect() as db:
            card = dict(db.execute('SELECT * FROM cards WHERE id=?', ('big-o',)).fetchone())
            self.assertEqual(live._concept_tier(db, card), 'none')
        doc = intent.load()
        try:
            started = live.extra_start(1, 'review')
            if started.get('done'):  # exhausted is a normal empty state now (no session, nothing offered)
                self.assertEqual((started['session'], started['reason']), (None, 'exhausted'))
                return
            res = live.extra_next(started['session']['id'])
        except ValueError:
            return  # nothing offered at all is acceptable; widening is not
        if 'attempt' in res:
            chosen = live.questions[res['attempt']['question_id']]
            self.assertEqual(intent.intent_of(chosen, doc), 'concept')
        else:
            self.assertTrue(res.get('done'))
        # Every concept offered in the review pool is concept-only while its tier is none.
        with live.connect() as db:
            for card, kind in live._extra_pool(db, 'review'):
                if live._concept_tier(db, card) == 'none' and live._supply(card['id']):
                    self.assertEqual(intent.intent_of(live._pick(db, card, kinds=[kind])['question'], doc), 'concept')


if __name__ == '__main__':
    unittest.main()
