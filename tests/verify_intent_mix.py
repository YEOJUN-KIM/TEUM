"""Concept / understanding / practical mix regressions. Disposable synthetic DBs only: no real learner data,
no network, no inference. Authoritative ratios: none 100/0/0, low 70/25/5, mid 40/40/20, high 20/35/45."""
import collections
import copy
import json
import os
import tempfile
import unittest
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import testguard  # Must precede Store imports.
import catalog
import intent
from fsrs import Card, State
from store import Store, ROOT, now


def tearDownModule():
    testguard.assert_real_db_unchanged()


class Pure(unittest.TestCase):
    def test_overlay_covers_every_mcq_and_counts_are_recorded(self):
        doc = intent.load()
        seed = catalog.load_seed()
        mcq = {q['concept_id'] for q in seed['questions'] if q['kind'] == 'mcq'}
        self.assertEqual(set(doc['mcq_by_concept']), mcq)
        c = collections.Counter(doc['mcq_by_concept'].values())
        self.assertEqual((c['concept'], c['understanding'], c['practical']), (68, 22, 19))
        # revisions (v2+) inherit the lineage entry; written/application follow their kind
        self.assertEqual(intent.intent_of({'id': 'big-o:mcq:v7', 'kind': 'mcq'}, doc), 'concept')
        self.assertEqual(intent.intent_of({'id': 'x:written:v1', 'kind': 'written'}, doc), 'understanding')
        self.assertEqual(intent.intent_of({'id': 'x:application:v1', 'kind': 'application'}, doc), 'practical')
        self.assertIsNone(intent.intent_of({'id': 'new:mcq:v1', 'kind': 'mcq'}, doc))  # unclassified stays legacy

    def test_tiers_ignore_theory_and_overestimation(self):
        T = intent.tier
        self.assertEqual(T([], 0, False, 0), 'none')                  # never reviewed
        self.assertEqual(T([3], 0, False, 0), 'none')                 # reviews==0 even with a stray row
        self.assertEqual(T([3, 3, 1], 3, True, 30), 'none')           # Again resets to concept-only
        self.assertEqual(T([2], 1, True, 5), 'low')
        self.assertEqual(T([3], 1, False, 0.4), 'low')                # a single success, still Learning
        self.assertEqual(T([1, 3, 3], 3, False, 2), 'low')            # (Re)Learning card is never mid
        self.assertEqual(T([3, 3], 2, True, 3), 'mid')
        self.assertEqual(T([3, 3, 3], 3, True, 13.9), 'mid')          # stable enough? not yet
        self.assertEqual(T([3, 3, 3], 3, True, 14), 'high')
        self.assertEqual(T([4, 3, 3, 4], 4, True, 40), 'high')
        self.assertEqual(T([3, 3, 3, 2], 4, True, 40), 'low')         # a Hard breaks the streak

    def test_ratios_match_table_and_never_widen_into_zero_weight_intents(self):
        self.assertEqual(intent.RATIOS, {'none': (100, 0, 0), 'low': (70, 25, 5), 'mid': (40, 40, 20), 'high': (20, 35, 45)})
        everything = set(intent.INTENTS)
        for t, want in intent.RATIOS.items():
            got = collections.Counter(intent.choose_intent(t, everything, f'k{i}') for i in range(6000))
            for name, w in zip(intent.INTENTS, want):
                self.assertAlmostEqual(got[name] / 6000 * 100, w, delta=2.5, msg=(t, name))
        self.assertIsNone(intent.choose_intent('none', {'practical', 'understanding'}, 'k'))  # gap stays a gap
        self.assertEqual(intent.choose_intent('low', {'concept'}, 'k'), 'concept')
        self.assertEqual(intent.choose_intent('high', {'practical'}, 'k'), 'practical')
        self.assertEqual(intent.choose_intent('mid', {'concept', 'practical'}, 'a'), intent.choose_intent('mid', {'concept', 'practical'}, 'a'))

    def test_open_formats_need_demonstrated_level(self):
        self.assertEqual(min(intent.format_rank('understanding', 2), key=intent.format_rank('understanding', 2).get), 'mcq')
        self.assertEqual(min(intent.format_rank('understanding', 3), key=intent.format_rank('understanding', 3).get), 'written')
        self.assertEqual(min(intent.format_rank('practical', 3), key=intent.format_rank('practical', 3).get), 'mcq')
        self.assertEqual(min(intent.format_rank('practical', 4), key=intent.format_rank('practical', 4).get), 'application')
        self.assertEqual(list(intent.format_rank('concept', 4)), ['mcq'])


class Flow(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='intent-test-', dir=ROOT / 'data')
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 't.sqlite3'
        self.store = Store(self.path)
        os.environ.pop('STUDY_INTENT_GAP_POLICY', None)

    def sql(self, sql, params=()):
        with self.store.connect() as db:
            return [tuple(r) for r in db.execute(sql, params)]

    def set_card(self, cid, levels, state=State.Review, stability=30.0, due_ago_days=1):
        """Synthetic history: graded attempts with the given levels (oldest first) and a matching FSRS card."""
        c = Card()
        c.state, c.stability, c.difficulty = state, stability, 5.0
        c.due = now() - timedelta(days=due_ago_days)
        c.last_review = now() - timedelta(days=due_ago_days + 5)
        with self.store.connect() as db:
            db.execute('DELETE FROM attempts WHERE concept_id=?', (cid,))
            for n, lv in enumerate(levels):
                t = (now() - timedelta(days=30 - n)).isoformat()
                db.execute("INSERT INTO attempts(id,concept_id,kind,question,status,level,created,completed,card_version,question_id)"
                           " VALUES (?,?,?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), cid, 'mcq', 'q', 'graded', lv, t, t, n, f'{cid}:mcq:v1'))
            db.execute('UPDATE cards SET fsrs=?,level=?,reviews=?,first_seen=?,last_review=? WHERE id=?',
                       (c.to_json(), levels[-1] if levels else 1, len(levels), now().isoformat() if levels else None,
                        c.last_review.isoformat() if levels else None, cid))

    def pick(self, cid, **kw):
        with self.store.connect() as db:
            card = dict(db.execute('SELECT * FROM cards WHERE id=?', (cid,)).fetchone())
            return self.store._pick(db, card, **kw)

    def add_concept_question(self, cid):
        """Synthetic, locally 'approved' concept-form MCQ for a concept that only has a situational MCQ."""
        base = self.store.questions[f'{cid}:mcq:v1']
        q = copy.deepcopy(base)
        q.update(id=f'{cid}:mcq:concept-v1', prompt='합성 개념형 문항?', revision=1)
        q['factual_review'] = dict(status='approved', reviewer='fixture-reviewer', reviewed_at='2026-12-07T00:00:00+00:00')
        with self.store.connect() as db:
            db.execute('INSERT INTO content_questions VALUES (?,?,?,?)', (q['id'], cid, 'mcq', catalog.canonical(q)))
            self.store._load_content(db)
        doc = intent.load()
        doc['by_question'][q['id']] = 'concept'
        self.store._intent_doc = doc
        return q

    def test_first_learning_is_concept_only_and_gap_concepts_are_held_not_faked(self):
        r = {x['concept_id']: x for x in self.store.intent_report()}
        waiting = {c for c, x in r.items() if x['waiting_for_concept_question']}
        self.assertEqual(waiting, {c for c, x in r.items() if x['supply']['concept'] == 0})
        self.assertIn('transaction', waiting)
        self.assertNotIn('big-o', waiting)
        with self.store.connect() as db:
            unseen = self.store._unseen(db)
        self.assertTrue(unseen)
        self.assertFalse(set(unseen) & waiting)
        p = self.pick('big-o')
        self.assertEqual((p['tier'], p['intent'], p['question']['kind'], p['fallback']), ('none', 'concept', 'mcq', None))
        with self.store.connect() as db:
            self.assertEqual(self.store._candidate(db, True, 'transaction'), None)  # held in free practice too

    def test_theory_buttons_are_not_mastery_evidence(self):
        state = self.store.study_state()
        bid, cid = state['batch']['id'], state['theory']['concept_id']
        self.store.batch_theory(bid, cid, 'understood')
        self.assertEqual(self.pick(cid)['tier'], 'none')
        self.assertEqual(self.pick(cid)['intent'], 'concept')

    def test_each_tier_from_real_history_and_fsrs_state(self):
        cid = 'big-o'
        cases = [('none', [1], State.Relearning, 1.0), ('low', [2], State.Review, 20.0), ('low', [3], State.Review, 20.0),
                 ('mid', [3, 3], State.Review, 20.0), ('high', [3, 3, 4], State.Review, 20.0)]
        for want, levels, state, stab in cases:
            self.set_card(cid, levels, state, stab)
            self.assertEqual(self.pick(cid)['tier'], want, (want, levels))
        self.set_card(cid, [3, 3, 3, 1], State.Relearning, 2.0)  # Again after a streak
        p = self.pick(cid)
        self.assertEqual((p['tier'], p['intent']), ('none', 'concept'))
        self.set_card(cid, [], State.Learning, 0.0)  # no history at all
        self.assertEqual(self.pick(cid)['tier'], 'none')

    def test_mix_over_time_for_a_concept_with_full_supply(self):
        cid = 'transaction'
        self.add_concept_question(cid)  # concept + practical mcq, understanding written, practical application
        for want_tier, levels, expect in (('low', [3], {'concept': 70, 'understanding': 25, 'practical': 5}),
                                          ('mid', [3, 3], {'concept': 40, 'understanding': 40, 'practical': 20}),
                                          ('high', [3, 3, 3], {'concept': 20, 'understanding': 35, 'practical': 45})):
            self.set_card(cid, levels, State.Review, 30.0)
            seen = collections.Counter()
            for n in range(1200):  # each grade changes (reviews,last_review) => a new draw
                with self.store.connect() as db:
                    card = dict(db.execute('SELECT * FROM cards WHERE id=?', (cid,)).fetchone())
                card.update(reviews=n + 5, last_review=f'2026-01-{n}')
                with self.store.connect() as db:
                    p = self.store._pick(db, card)
                self.assertEqual(p['tier'], want_tier)
                self.assertIsNone(p['fallback'])
                seen[p['intent']] += 1
            for name, pct in expect.items():
                self.assertAlmostEqual(seen[name] / 12, pct, delta=4, msg=(want_tier, name))

    def test_none_tier_never_gets_non_concept_even_when_other_intents_exist(self):
        cid = 'transaction'
        self.add_concept_question(cid)
        self.set_card(cid, [1], State.Relearning, 1.0)
        for n in range(300):
            with self.store.connect() as db:
                card = dict(db.execute('SELECT * FROM cards WHERE id=?', (cid,)).fetchone())
                card.update(reviews=n + 2, last_review=str(n))
                p = self.store._pick(db, card)
            self.assertEqual((p['intent'], p['question']['id']), ('concept', 'transaction:mcq:concept-v1'))

    def test_reviewed_card_with_supply_gap_is_flagged_not_silent(self):
        self.set_card('transaction', [1], State.Relearning, 1.0)
        p = self.pick('transaction')
        self.assertEqual(p['fallback'], 'no_supply_for_tier')
        self.assertEqual(p['question']['id'], 'transaction:mcq:v1')
        state = self.store.problem_state('review')  # still serves (resume of an already reviewed card), no crash
        self.assertEqual(state['attempt']['concept_id'], 'transaction')

    def test_gap_policy_serve_existing_is_explicit_opt_in(self):
        with patch.dict(os.environ, {'STUDY_INTENT_GAP_POLICY': 'serve_existing'}):
            self.assertFalse(self.store._first_learning_blocked('transaction', 0))
            p = self.pick('transaction')
            self.assertEqual(p['fallback'], 'no_supply_for_tier')
        self.assertTrue(self.store._first_learning_blocked('transaction', 0))

    def test_open_attempt_is_frozen_across_tier_change_and_restart(self):
        self.set_card('big-o', [3, 3], State.Review, 20.0)
        a = self.store.problem_state('review')['attempt']
        self.assertEqual(a['concept_id'], 'big-o')
        with self.store.connect() as db:  # the learner's tier rises/falls after the attempt exists
            for lv in (1, 3, 3, 3):
                t = now().isoformat()
                db.execute("INSERT INTO attempts(id,concept_id,kind,question,status,level,created,completed,card_version,question_id)"
                           " VALUES (?,?,?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), 'big-o', 'mcq', 'q', 'graded', lv, t, t, 0, 'big-o:mcq:v1'))
        again = Store(self.path).problem_state('review')['attempt']
        self.assertEqual((again['id'], again['question_id'], again['question']), (a['id'], a['question_id'], a['question']))
        self.assertEqual(len(self.sql("SELECT id FROM attempts WHERE concept_id='big-o' AND status IN ('open','pending')")), 1)
        with self.store.connect() as db:
            db.execute("DELETE FROM attempts WHERE status='graded'")
        self.assertEqual(self.store.problem_state('review')['attempt']['id'], a['id'])

    def test_grading_fsrs_and_duplicate_guard_are_unchanged(self):
        self.set_card('big-o', [3, 1], State.Relearning, 1.0, due_ago_days=1)  # Again => concept-form MCQ
        a = self.store.problem_state('review')['attempt']
        self.assertEqual(self.store.problem_state('review')['attempt']['id'], a['id'])  # no duplicate attempt
        before = self.sql('SELECT reviews FROM cards WHERE id="big-o"')[0][0]
        right = self.store.questions[a['question_id']]['correct']
        shown = a['options'].index(self.store.questions[a['question_id']]['options'][right])
        r = self.store.answer(a['id'], shown)
        self.assertEqual(r['level'], 3)
        self.assertEqual(self.sql('SELECT reviews FROM cards WHERE id="big-o"')[0][0], before + 1)
        self.assertEqual(self.store.answer(a['id'], shown)['id'], a['id'])  # idempotent resubmission
        self.assertEqual(len(self.sql("SELECT 1 FROM attempts WHERE concept_id='big-o' AND status='graded' AND id=?", (a['id'],))), 1)

    def test_explicit_practice_kind_and_applied_extra_mode_keep_old_behaviour(self):
        q = self.store.next_question(True, 'transaction', 'application')
        self.assertEqual((q['kind'], q['question_id']), ('application', 'transaction:application:v1'))
        self.store.answer(q['id'], '합성 답변')
        self.store.evaluate(q['id'], 4, 'synthetic')
        self.set_card('transaction', [3, 3, 3], State.Review, 30.0)
        s = self.store.extra_start(1, 'applied')
        n = self.store.extra_next(s['id'] if 'id' in s else s['session']['id'])
        self.assertEqual(n['attempt']['kind'], 'application')

    def test_fresh_flow_end_to_end_serves_only_concept_form_on_first_quiz(self):
        for _ in range(3):
            state = self.store.study_state()
            if 'batch' not in state or not state.get('theory'):
                break
            bid = state['batch']['id']
            self.store.batch_theory(bid, state['theory']['concept_id'], 'understood')
        state = self.store.study_state()
        self.store.batch_start_quiz(state['batch']['id']) if state.get('stage') == 'quiz_gate' else None
        doc = intent.load()
        for _ in range(8):
            p = self.store.problem_state()
            if p.get('stage') != 'quiz':
                break
            q = self.store.questions[p['attempt']['question_id']]
            self.assertEqual(intent.intent_of(q, doc), 'concept', q['id'])
            self.assertEqual(q['kind'], 'mcq')
            right = q['correct']
            shown = p['attempt']['options'].index(q['options'][right])
            self.store.answer(p['attempt']['id'], shown)


class Candidates(unittest.TestCase):
    PATH = Path(__file__).resolve().parents[1] / 'app/seeds/review/concept-mcq-candidates.v1.json'

    def test_candidates_are_inert_valid_and_cover_exactly_the_gap(self):
        doc = json.loads(self.PATH.read_text(encoding='utf-8'))
        seed = catalog.load_seed()
        intents = intent.load()
        have_concept = {c for c, v in intents['mcq_by_concept'].items() if v == 'concept'}
        gap = {q['concept_id'] for q in seed['questions'] if q['kind'] == 'mcq'} - have_concept
        legacy_gap = gap & catalog.LEGACY_IDS
        got = {q['concept_id'] for q in doc['questions']}
        self.assertEqual(got, legacy_gap)                                   # 15 active concepts
        self.assertEqual({r['concept_id'] for r in doc['remaining_needed']}, gap - legacy_gap)  # 26 more
        self.assertEqual((len(got), len(doc['remaining_needed'])), (15, 26))
        merged = copy.deepcopy(seed)
        merged['questions'] += doc['questions']
        catalog.validate(merged)  # schema-valid additions
        for q in doc['questions']:
            self.assertEqual(q['factual_review']['status'], 'pending')    # never served before human approval
            self.assertEqual(len(set(q['options'])), 4)
            self.assertTrue(0 <= q['correct'] < 4)
            self.assertEqual(q['id'], f"{q['concept_id']}:mcq:concept-v1")
        self.assertGreater(len({q['correct'] for q in doc['questions']}), 2)  # answer position is not constant
        # sort order keeps the legacy single-question lookup on the existing question
        for q in doc['questions']:
            self.assertLess((q['revision'], q['id']), (1, f"{q['concept_id']}:mcq:v1"))

    def test_pending_candidates_never_enter_supply(self):
        with tempfile.TemporaryDirectory(prefix='cand-', dir=ROOT / 'data') as t:
            store = Store(Path(t) / 's.sqlite3')
            doc = json.loads(self.PATH.read_text(encoding='utf-8'))
            with store.connect() as db:
                for q in doc['questions']:
                    db.execute('INSERT INTO content_questions VALUES (?,?,?,?)', (q['id'], q['concept_id'], 'mcq', catalog.canonical(q)))
                store._load_content(db)
            self.assertEqual(store._supply('transaction').get('concept'), None)
            self.assertTrue(store._first_learning_blocked('transaction', 0) if os.environ.get('STUDY_INTENT_GAP_POLICY') != 'serve_existing' else True)


if __name__ == '__main__':
    unittest.main()
