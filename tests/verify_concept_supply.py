"""Concept-form supplement (concept-mcq-candidates.v2.json + app/concept_supply.py). Synthetic temp DBs only; no real
learner data, no network, no inference. Reviewer identities below are fixtures, not human approvals."""
import collections
import copy
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import testguard  # Must precede Store imports.
import backup
import catalog
import concept_supply
import intent
import mcq_update
import seedreview
from fsrs import Card, State
from store import Store, ROOT, now

EVID = 'Fixture only: a synthetic reviewer compared the exact text, options, answer and explanation with the packet.'
REVIEW_EVIDENCE = 'Fixture only: a synthetic reviewer approved this pending concept to build a real-shaped test database.'
V1 = ROOT / 'app/seeds/review/concept-mcq-candidates.v1.json'
V2 = ROOT / 'app/seeds/review/concept-mcq-candidates.v2.json'
REVISED_DRAFTS = {'cors', 'tcp-udp', 'n-plus-one', 'cross-validation', 'sql-injection', 'race-condition'}


def tearDownModule():
    testguard.assert_real_db_unchanged()


def digest_rows(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, default=str).encode()).hexdigest()


class CandidateFile(unittest.TestCase):
    def setUp(self):
        self.cands = concept_supply.load()
        self.doc = json.loads(V2.read_text(encoding='utf-8'))
        self.seed = catalog.load_seed()
        self.intents = intent.load()

    def test_exactly_41_and_cover_every_concept_that_lacks_a_concept_form_question(self):
        all_ids = {c['id'] for c in self.seed['concepts']}
        have = {c for c, v in self.intents['mcq_by_concept'].items() if v == 'concept'}
        self.assertEqual((len(all_ids), len(have), len(self.cands)), (109, 68, 41))
        self.assertFalse(have & set(self.cands))
        self.assertEqual(have | set(self.cands), all_ids)  # every one of the 109 concepts gets a concept-form first question
        v1 = json.loads(V1.read_text(encoding='utf-8'))
        self.assertEqual(set(self.cands), {q['concept_id'] for q in v1['questions']} | {r['concept_id'] for r in v1['remaining_needed']})

    def test_v1_drafts_are_kept_and_only_documented_edits_differ(self):
        v1 = {q['concept_id']: q for q in json.loads(V1.read_text(encoding='utf-8'))['questions']}
        self.assertEqual(len(v1), 15)
        changed = set()
        for cid, old in v1.items():
            new = self.cands[cid]
            self.assertEqual(new['candidate']['origin'], 'draft_v1_reviewed')
            self.assertEqual((new['prompt'], new['correct'], new['explanation'], new['rubric']),
                             (old['prompt'], old['correct'], old['explanation'], old['rubric']))
            if new['options'] != old['options']:
                changed.add(cid)
                self.assertTrue(new['candidate']['review_notes'])
            else:
                self.assertIsNone(new['candidate']['review_notes'])
        self.assertEqual(changed, REVISED_DRAFTS)

    def test_schema_valid_inert_and_additive(self):
        merged = copy.deepcopy(self.seed)
        merged['questions'] += [{k: v for k, v in q.items() if k != 'candidate'} for q in self.cands.values()]
        catalog.validate(merged)  # exact catalog fields only, no unknown keys
        for cid, q in self.cands.items():
            self.assertEqual(q['factual_review'], dict(status='pending', reviewer=None, reviewed_at=None))
            self.assertEqual(q['id'], f'{cid}:mcq:concept-v1')
            self.assertEqual(intent.intent_of(q, self.intents), 'concept')
            self.assertFalse(q['candidate']['source']['human_verified'])

    def test_question_quality_metrics(self):
        pos = collections.Counter(q['correct'] for q in self.cands.values())
        self.assertEqual(set(pos), {0, 1, 2, 3})
        self.assertGreaterEqual(min(pos.values()), 8)  # answer position is not guessable
        existing = {q['concept_id']: q for q in self.seed['questions'] if q['kind'] == 'mcq'}
        prompts = [q['prompt'] for q in self.cands.values()]
        self.assertEqual(len(set(prompts)), 41)
        for cid, q in self.cands.items():
            o, c = q['options'], q['correct']
            lens = [len(x) for x in o]
            self.assertLess(lens[c] / max(1, sorted(lens)[-2]) if lens[c] == max(lens) else 1, 1.6, cid)  # no 'longest is right' cue
            self.assertNotEqual(q['prompt'], existing[cid]['prompt'])
            self.assertNotEqual(o[c], existing[cid]['options'][existing[cid]['correct']])
            self.assertTrue(all(len(x.strip()) >= 2 for x in o))
            self.assertGreaterEqual(len(q['explanation']), 40)
            src = q['candidate']['source']
            self.assertTrue(src['url'].startswith('https://') and src['claim_to_verify'] and src['authority'])
            self.assertIn(src['automated_fetch']['status'], {'fetched_keyword_match', 'fetched_no_keyword', 'fetch_failed', 'not_fetched'})
            self.assertEqual(q['candidate']['intent'], 'concept')

    def test_tampering_with_text_or_packet_is_rejected(self):
        for mutate in (lambda d: d['questions'][0].__setitem__('correct', (d['questions'][0]['correct'] + 1) % 4),
                       lambda d: d['questions'][3]['options'].__setitem__(0, 'edited'),
                       lambda d: d['questions'].pop(),
                       lambda d: d['questions'][5]['factual_review'].update(status='approved')):
            doc = copy.deepcopy(self.doc)
            mutate(doc)
            with tempfile.TemporaryDirectory(prefix='cs-tamper-', dir=ROOT / 'data') as t:
                p = Path(t) / 'x.json'
                p.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
                with self.assertRaises(ValueError):
                    concept_supply.load(p)

    def test_authoritative_ratios_and_theory_rule_are_unchanged(self):
        self.assertEqual(intent.RATIOS, {'none': (100, 0, 0), 'low': (70, 25, 5), 'mid': (40, 40, 20), 'high': (20, 35, 45)})
        self.assertEqual(intent.tier([], 0, False, 0), 'none')  # theory understood/not understood never reaches a graded attempt


def approve_all(store):
    """Synthetic: make every one of the 109 concepts approved (dependency order) as a real-shaped serving DB."""
    by_id = {c['id']: c for c in store.content_package['concepts']}
    order, seen = [], set()

    def visit(cid):
        if cid in seen or cid in catalog.LEGACY_IDS:
            return
        seen.add(cid)
        for pre in by_id[cid]['prerequisites']:
            visit(pre)
        order.append(cid)
    for cid in by_id:
        visit(cid)
    for cid in order:
        pv = seedreview.preview(store, cid)
        seedreview.activate(store, cid, pv['sha256'], 'synthetic reviewer', REVIEW_EVIDENCE, {},
                            {q['id']: REVIEW_EVIDENCE for q in pv['questions']}, True)
    return order


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='concept-supply-', dir=ROOT / 'data')
        cls.fresh_tpl = Path(cls.tmp.name) / 'fresh.sqlite3'  # new install: 20 legacy active, 89 pending
        Store(cls.fresh_tpl)
        cls.all_tpl = Path(cls.tmp.name) / 'all.sqlite3'  # every concept approved/legacy
        shutil.copy(cls.fresh_tpl, cls.all_tpl)
        cls.approved = approve_all(Store(cls.all_tpl))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        os.environ.pop('STUDY_INTENT_GAP_POLICY', None)
        self.addCleanup(os.environ.__setitem__, 'STUDY_INTENT_GAP_POLICY', 'serve_existing')
        self.path = Path(self.tmp.name) / (self.id().split('.')[-1] + '.sqlite3')
        shutil.copy(self.TEMPLATE, self.path)
        self.store = Store(self.path)

    def sql(self, query, args=(), store=None):
        with (store or self.store).connect() as db:
            return [tuple(r) for r in db.execute(query, args)]

    def waiting(self):
        return {r['concept_id'] for r in self.store.intent_report() if r['waiting_for_concept_question']}

    def pick(self, cid):
        with self.store.connect() as db:
            card = dict(db.execute('SELECT * FROM cards WHERE id=?', (cid,)).fetchone())
            return self.store._pick(db, card)

    def activate(self, cid, reviewer='synthetic reviewer'):
        pv = concept_supply.preview(self.store, cid)
        return concept_supply.activate(self.store, cid, pv['sha256'], reviewer, EVID, True)

    def learner(self):
        return {t: self.sql(f'SELECT * FROM {t} ORDER BY 1,2') for t in
                ('cards', 'attempts', 'theory_views', 'batches', 'batch_items', 'tutor_notes', 'settings')}

    def questions(self):
        return {r[0]: r[1] for r in self.sql('SELECT id,payload FROM content_questions')}

    def set_card(self, cid, levels, state=State.Review, stability=30.0, due_ago_days=1):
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


class AllConceptsServing(Base):
    """Real-shaped DB: all 109 concepts approved/legacy (pre-existing serving state plus fully reviewed fresh install)."""
    TEMPLATE = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.TEMPLATE = cls.all_tpl

    def test_before_approval_exactly_the_41_are_held_and_nothing_is_faked(self):
        self.assertEqual(len(self.store.content_package['concepts']), 109)
        self.assertEqual(self.waiting(), set(concept_supply.load()))
        st = concept_supply.status_db(sqlite3.connect(self.path))
        self.assertEqual(collections.Counter(r['state'] for r in st), {'ready': 68, 'candidate_awaiting_human_approval': 41})
        for cid in self.waiting():
            self.assertEqual(self.store._supply(cid).get('concept'), None)  # pending/unapproved candidates are never supply
            with self.store.connect() as db:
                self.assertIsNone(self.store._candidate(db, True, cid))
        with self.store.connect() as db:
            self.assertFalse(set(self.store._unseen(db)) & self.waiting())

    def test_every_one_of_109_concepts_starts_concept_only_after_41_human_approvals(self):
        before_q, before_l = self.questions(), self.learner()
        for cid in concept_supply.load():
            self.activate(cid)
        self.assertEqual(self.waiting(), set())
        doc, seen = intent.load(), collections.Counter()
        for c in self.store.content_package['concepts']:
            p = self.pick(c['id'])
            q = p['question']
            self.assertEqual((p['tier'], p['intent'], q['kind'], p['fallback']), ('none', 'concept', 'mcq', None), c['id'])
            self.assertEqual(intent.intent_of(q, doc), 'concept')
            self.assertIn(q['factual_review']['status'], catalog.ACTIVE)
            seen[':mcq:concept-v' in q['id']] += 1
        self.assertEqual(seen, {True: 41, False: 68})
        # additive: every pre-existing question row is byte-identical; learner tables untouched
        after_q = self.questions()
        self.assertTrue(before_q.items() <= after_q.items())
        self.assertEqual(len(after_q) - len(before_q), 41)
        self.assertEqual(before_l, self.learner())
        self.assertEqual(len(self.sql("SELECT 1 FROM seed_reviews WHERE receipt LIKE '%approved_concept_form_mcq%'")), 41)
        self.assertEqual({r['state'] for r in concept_supply.status_db(sqlite3.connect(self.path))}, {'ready'})

    def test_existing_default_question_and_lesson_view_are_not_replaced(self):
        lessons_before = {l['id']: (l['question'], l['options'], l['correct']) for l in catalog.views(self.store.content_package)[0]}
        for cid in ('transaction', 'index', 'foreign-key', 'dns-caching'):
            self.activate(cid)
            self.assertEqual(self.store._question(cid, 'mcq')['id'], f'{cid}:mcq:' + ('v2' if cid not in catalog.LEGACY_IDS else 'v1'))
        lessons_after = {l['id']: (l['question'], l['options'], l['correct']) for l in catalog.views(self.store.content_package)[0]}
        self.assertEqual(lessons_before, lessons_after)

    def test_mcq_quality_update_is_unaffected_by_concept_rows(self):
        a = mcq_update.preview(self.store, active=True)
        for cid in ('transaction', 'index', 'mvcc'):
            self.activate(cid)
        b = mcq_update.preview(self.store, active=True)
        strip = lambda p: (sorted(i['concept_id'] for i in p['apply']), sorted((h['concept_id'], h['reason']) for h in p['held']))
        self.assertEqual(strip(a), strip(b))

    def test_mix_uses_the_supplement_at_the_authoritative_ratios(self):
        expect = {'none': (100, 0, 0), 'low': (70, 25, 5), 'mid': (40, 40, 20), 'high': (20, 35, 45)}
        for cid in ('index', 'transaction-isolation'):
            self.activate(cid)
            available = set(self.store._supply(cid))
            self.assertEqual(available, set(intent.INTENTS))  # concept (new) + understanding + practical all present
            for tier, levels in (('none', [1]), ('low', [3]), ('mid', [3, 3]), ('high', [3, 3, 3])):
                self.set_card(cid, levels, State.Relearning if tier == 'none' else State.Review, 1.0 if tier == 'none' else 30.0)
                with self.store.connect() as db:  # the real store sees the right tier and supply for this card
                    card = dict(db.execute('SELECT * FROM cards WHERE id=?', (cid,)).fetchone())
                    self.assertEqual(self.store._pick(db, card)['tier'], tier)
                seen = collections.Counter(intent.choose_intent(tier, available, f'{cid}|{n + 5}|2026-01-{n}') for n in range(4000))
                for name, w in zip(intent.INTENTS, expect[tier]):
                    self.assertAlmostEqual(seen[name] / 40, w, delta=4, msg=(cid, tier, name))
            self.set_card(cid, [1], State.Relearning, 1.0)  # Again: concept-form only, served from the supplement
            for n in range(40):
                with self.store.connect() as db:
                    card = dict(db.execute('SELECT * FROM cards WHERE id=?', (cid,)).fetchone())
                    card.update(reviews=n + 3, last_review=str(n))
                    p = self.store._pick(db, card)
                self.assertEqual((p['intent'], p['question']['id']), ('concept', f'{cid}:mcq:concept-v1'))

    def test_guards_reject_without_review_and_leave_the_db_unchanged(self):
        before = self.questions()
        pv = concept_supply.preview(self.store, 'index')
        good = dict(concept_id='index', sha256=pv['sha256'], reviewer='synthetic reviewer', evidence=EVID, confirm=True)
        for bad in (dict(confirm=False), dict(confirm='yes'), dict(reviewer=' '), dict(evidence='short'), dict(evidence='<paste evidence here>'),
                    dict(sha256='0' * 64)):
            with self.assertRaises(ValueError):
                concept_supply.activate(self.store, **{**good, **bad})
        self.assertEqual(before, self.questions())
        with self.assertRaises(ValueError):
            concept_supply.preview(self.store, 'big-o')  # has no candidate: never invented
        concept_supply.activate(self.store, **good)
        with self.assertRaises(ValueError):
            concept_supply.preview(self.store, 'index')  # already activated; replay impossible
        with self.assertRaises(ValueError):
            concept_supply.activate(self.store, **good)

    def test_preview_is_read_only_and_shows_exact_text_source_and_hash(self):
        raw = self.path.read_bytes()
        with closing(sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            pv = concept_supply.preview_db(db, 'mvcc')
        self.assertEqual(self.path.read_bytes(), raw)
        cand = concept_supply.load()['mvcc']
        self.assertEqual(pv['question']['options'], cand['options'])
        self.assertEqual(pv['candidate']['content_sha256'], seedreview.digest({k: cand[k] for k in concept_supply.FIELDS}))
        self.assertTrue(pv['candidate']['source']['url'].startswith('https://www.postgresql.org/'))
        self.activate('mvcc')
        rec = json.loads(self.sql("SELECT receipt FROM seed_reviews WHERE concept_id='mvcc' AND receipt LIKE '%approved_concept_form_mcq%'")[0][0])
        self.assertFalse(rec['external_sources_checked'])  # no claim that a primary source was verified
        self.assertEqual(rec['content_sha256'], pv['candidate']['content_sha256'])


class LegacyDatabaseShape(Base):
    """Existing user DB shape: 20 legacy concepts active with real history, 89 concepts still pending (fresh install)."""
    TEMPLATE = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.TEMPLATE = cls.fresh_tpl

    def test_new_install_holds_exactly_the_15_legacy_gaps_and_pending_concepts_cannot_be_reviewed_yet(self):
        legacy_gap = {q['concept_id'] for q in json.loads(V1.read_text(encoding='utf-8'))['questions']}
        self.assertEqual(self.waiting(), legacy_gap)
        self.assertEqual(len(legacy_gap), 15)
        with self.assertRaises(ValueError):
            concept_supply.preview(self.store, 'foreign-key')  # concept still pending: seedreview first
        for cid in legacy_gap:
            self.activate(cid)
        self.assertEqual(self.waiting(), set())
        with self.store.connect() as db:
            batch_pool = set(self.store._unseen(db))
        self.assertTrue(batch_pool)  # new learning is not starved

    def test_history_open_attempt_fsrs_and_statistics_survive_activation(self):
        self.set_card('transaction', [3, 1], State.Relearning, 1.0)
        a = self.store.problem_state('review')['attempt']
        self.assertEqual((a['concept_id'], a['question_id']), ('transaction', 'transaction:mcq:v1'))
        snapshot = {t: self.sql(f'SELECT * FROM {t} ORDER BY 1,2') for t in ('cards', 'attempts', 'settings', 'batches')}
        q_before = self.questions()
        self.activate('transaction')
        self.assertEqual(snapshot, {t: self.sql(f'SELECT * FROM {t} ORDER BY 1,2') for t in snapshot})
        self.assertTrue(q_before.items() <= self.questions().items())
        again = Store(self.path).problem_state('review')['attempt']  # restart: the open attempt resumes unchanged
        self.assertEqual((again['id'], again['question_id'], again['question']), (a['id'], 'transaction:mcq:v1', a['question']))
        q = self.store.questions[a['question_id']]
        shown = a['options'].index(q['options'][q['correct']])
        graded = self.store.answer(a['id'], shown)
        self.assertEqual(graded['level'], 3)
        self.assertEqual(self.sql("SELECT reviews FROM cards WHERE id='transaction'")[0][0], 3)
        # the next draw at the new tier is made from the enlarged supply, still frozen once created
        p = self.pick('transaction')
        self.assertIn(p['intent'], intent.INTENTS)
        self.assertIsNone(p['fallback'])

    def test_activation_works_through_backup_and_restore(self):
        self.activate('index')
        self.set_card('index', [1], State.Relearning, 1.0)
        a = self.store.problem_state('review')['attempt']
        self.assertEqual(a['question_id'], 'index:mcq:concept-v1')
        blob, _, _ = backup.build(self.store, 'zip')
        other = Path(self.tmp.name) / 'restore.sqlite3'
        shutil.copy(self.fresh_tpl, other)
        target = Store(other)
        self.assertNotIn('index:mcq:concept-v1', target.questions)
        p = backup.preview(target, blob)
        backup.apply(target, p['preview_id'], 'restore', confirm=True)
        restored = Store(other)
        self.assertEqual(restored.questions['index:mcq:concept-v1']['factual_review']['status'], 'approved')
        self.assertEqual(restored.questions['index:mcq:concept-v1'], self.store.questions['index:mcq:concept-v1'])
        got = self.sql('SELECT id,question_id,question FROM attempts WHERE id=?', (a['id'],), restored)  # synthetic graded rows are not content-bound
        self.assertEqual(got, [(a['id'], 'index:mcq:concept-v1', a['question'])])


if __name__ == '__main__':
    unittest.main()
