"""MCQ quality proposal regressions. Synthetic temp DBs only; no inference, network or real learner data."""
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import testguard
import backup
import catalog
import mcq_update
import seedreview
from store import ROOT, Store


def tearDownModule():
    testguard.assert_real_db_unchanged()


def _tool():
    spec = importlib.util.spec_from_file_location('mcq_quality', ROOT / 'tools/seeds/mcq_quality.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class McqQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = _tool()
        cls.base = catalog.load_seed(cls.tool.BASE)
        cls.patch = cls.tool.load_patch()
        cls.patched = cls.tool.apply(cls.base, cls.patch)

    def test_patch_is_bound_to_frozen_v3_and_validates(self):
        self.assertEqual((self.base['release'], self.base['version']), ('developer-foundations-109', 1))
        self.assertEqual(self.patch['basis']['sha256'], self.tool.digest(self.base))
        catalog.validate(self.patched)
        self.assertNotEqual(self.patched, self.base)
        self.assertEqual(self.tool.digest(self.base), self.patch['basis']['sha256'])  # input never mutated
        stale = json.loads(json.dumps(self.patch))
        stale['basis']['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.tool.apply(self.base, stale)

    PROMPT_REVISED = {'sql-select', 'foreign-key', 'query-plan', 'mvcc', 'transaction-isolation', 'mutex'}

    def test_only_options_explanation_and_six_premise_prompts_change_and_identity_is_kept(self):
        old = {q['id']: q for q in self.base['questions']}
        changed = []
        for q in self.patched['questions']:
            o = old[q['id']]
            ignore = ('options', 'explanation') + (('prompt',) if q['concept_id'] in self.PROMPT_REVISED else ())
            self.assertEqual({k: v for k, v in o.items() if k not in ignore}, {k: v for k, v in q.items() if k not in ignore})
            if q != o:
                changed.append(q['id'])
                self.assertEqual(q['kind'], 'mcq')
                self.assertEqual((len(q['options']), len(set(q['options']))), (4, 4))
                self.assertEqual(q['correct'], o['correct'])
        self.assertEqual(len(changed), len(self.patch['changes']))
        self.assertEqual([c['id'] for c in self.patched['concepts']], [c['id'] for c in self.base['concepts']])
        self.assertEqual(self.patched['concepts'], self.base['concepts'])
        self.assertEqual({q['factual_review']['status'] for q in self.patched['questions']}, {'pending', 'legacy_unreviewed'})
        self.assertEqual(sum(q['factual_review']['status'] == 'pending' for q in self.patched['questions']), 267)

    def test_exactly_six_prompts_state_their_engine_language_premise(self):
        old = {q['id']: q for q in self.base['questions']}
        revised = {c['concept_id']: c for c in self.patch['changes'] if 'prompt' in c}
        self.assertEqual(set(revised), self.PROMPT_REVISED)
        for cid, c in revised.items():
            o = old[c['question_id']]
            self.assertNotEqual(c['prompt'], o['prompt'])
            q = next(x for x in self.patched['questions'] if x['id'] == o['id'])
            self.assertEqual((q['correct'], q['rubric'], q['kind']), (o['correct'], o['rubric'], o['kind']))
        premise = {'foreign-key': ('즉시', 'foreign_keys=ON'), 'query-plan': ('PostgreSQL',), 'mvcc': ('PostgreSQL', '잠금 없는'),
                   'transaction-isolation': ('PostgreSQL',), 'sql-select': ('LIMIT',), 'mutex': ('threading.Lock',)}
        for cid, words in premise.items():
            for w in words:
                self.assertIn(w, revised[cid]['prompt'])
        # The runtime validator rejects empty, unchanged and non-string prompt edits (and still accepts the shipped patch).
        original = mcq_update.PATCH
        try:
            with tempfile.TemporaryDirectory(prefix='mcq-badpatch-', dir=ROOT / 'data') as tmp:
                for bad in ('', '   ', old[revised['mutex']['question_id']]['prompt'], 7):
                    broken = json.loads(json.dumps(self.patch))
                    next(c for c in broken['changes'] if c['concept_id'] == 'mutex')['prompt'] = bad
                    mcq_update.PATCH = Path(tmp) / 'bad.json'
                    mcq_update.PATCH.write_text(json.dumps(broken, ensure_ascii=False), encoding='utf-8')
                    with self.assertRaisesRegex(ValueError, 'Invalid MCQ quality change: mutex'):
                        mcq_update.load_patch()
        finally:
            mcq_update.PATCH = original
        mcq_update.load_patch()

    def test_prepared_correction_concepts_are_left_to_reviewed_update(self):
        deferred = {d['concept_id'] for d in self.patch['deferred_concepts']}
        self.assertEqual(len(deferred), 15)
        old = {q['id']: q for q in self.base['questions']}
        for q in self.patched['questions']:
            if q['concept_id'] in deferred:
                self.assertEqual(q, old[q['id']])

    def test_length_cue_and_short_explanation_metrics_improve(self):
        before, after = self.tool.metrics(self.base), self.tool.metrics(self.patched)
        self.assertEqual((before['longest_correct_strict'], before['longest_correct_including_ties']), (68, 74))
        self.assertLessEqual(after['longest_correct_strict'], 12)
        self.assertLessEqual(after['longest_correct_including_ties'], 30)
        self.assertLess(after['mean_correct_to_wrong_length_ratio'], 1.15)
        self.assertEqual(after['correct_positions'], before['correct_positions'])
        self.assertLessEqual(after['explanation_under_55_chars'], 1)
        deferred = {d['concept_id'] for d in self.patch['deferred_concepts']}
        self.assertTrue(set(after['strict_ids']) <= deferred)  # every remaining cue is in a deferred concept

    def test_in_place_seed_edit_would_break_existing_databases_but_patch_is_inert(self):
        with tempfile.TemporaryDirectory(prefix='mcq-quality-', dir=ROOT / 'data') as tmp:
            store = Store(Path(tmp) / 'db.sqlite3')
            with store.connect() as db:
                before = catalog.snapshot(db)
                imports = db.execute('SELECT * FROM content_imports ORDER BY release,version').fetchall()
            self.assertEqual((len(before['concepts']), len(before['questions'])), (109, 327))
            # Same release/version with different bytes is rejected: this is why frozen v3 must not be edited in place.
            with store.connect() as db:
                db.execute('BEGIN')
                with self.assertRaises(ValueError):
                    catalog.install_seed(db, self.patched)
            # The proposal itself touches nothing: reopening the DB with the unchanged runtime seed is a no-op.
            reopened = Store(Path(tmp) / 'db.sqlite3')
            with reopened.connect() as db:
                self.assertEqual(catalog.snapshot(db), before)
                self.assertEqual(db.execute('SELECT * FROM content_imports ORDER BY release,version').fetchall(), imports)
            self.assertEqual(len(reopened.catalog()), 20)


EVIDENCE = 'Fixture only: compared each prepared option and explanation against the unchanged answer position and rubric.'


class McqQualityUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mcq-update-', dir=ROOT / 'data')
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / 'a.sqlite3')

    def sql(self, store, query, args=()):
        with store.connect() as db:
            return [tuple(r) for r in db.execute(query, args)]

    def state(self, store):
        return {t: self.sql(store, f'SELECT * FROM {t} ORDER BY 1,2') for t in
                ('cards', 'attempts', 'theory_views', 'batches', 'batch_items', 'tutor_notes', 'settings', 'content_concepts')}

    def do_apply(self, store):
        p = mcq_update.preview(store)
        return p, mcq_update.apply(store, p['sha256'], 'synthetic reviewer', EVIDENCE, True)

    def test_preview_separates_pending_from_legacy_and_is_read_only(self):
        before = self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id')
        p = mcq_update.preview(self.store)
        self.assertEqual((len(p['apply']), len(p['held'])), (49, 14))
        changed = {c['concept_id'] for c in mcq_update.load_patch()[0]['changes']}
        self.assertEqual({h['concept_id'] for h in p['held']}, set(catalog.LEGACY_IDS) & changed)
        self.assertEqual(before, self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id'))
        self.assertTrue(all(i['new_question']['factual_review'] == dict(status='pending', reviewer=None, reviewed_at=None)
                            for i in p['apply']))

    def test_apply_adds_inert_revisions_only_and_is_idempotent(self):
        a = self.store.next_question(True, 'http', 'written')
        self.store.answer(a['id'], 'Legacy answer text that must survive the quality update unchanged.')
        learner, questions = self.state(self.store), self.sql(self.store, 'SELECT * FROM content_questions')
        active = [c['id'] for c in self.store.content_package['concepts'] if catalog.is_active(c)]
        served = [self.store._question(c, 'mcq')['id'] for c in active]
        p, r = self.do_apply(self.store)
        self.assertEqual((r['applied'], r['activated']), (49, False))
        self.assertEqual(self.state(self.store), learner)
        after = self.sql(self.store, 'SELECT * FROM content_questions')
        self.assertTrue(set(questions) <= set(after))
        self.assertEqual(len(after), len(questions) + 49)
        for cid in (i['concept_id'] for i in p['apply']):
            q = self.store.questions[f'{cid}:mcq:v2']
            self.assertEqual((q['factual_review']['status'], q['revision']), ('pending', 2))
        self.assertEqual(served, [self.store._question(c, 'mcq')['id'] for c in active])
        self.assertEqual(len(self.store.catalog()), 20)
        self.assertEqual(len(self.sql(self.store, "SELECT * FROM seed_reviews WHERE receipt LIKE '%pending_mcq_quality_update%'")), 49)
        again = mcq_update.preview(self.store)
        self.assertEqual((len(again['apply']), len(again['held'])), (0, 63))
        self.assertEqual(mcq_update.apply(self.store, again['sha256'], 'r', EVIDENCE, True)['applied'], 0)
        self.assertEqual(self.sql(Store(self.store.path), 'SELECT * FROM content_questions'), after)
        self.assertEqual(Store(self.store.path).get_attempt(a['id'])['answer'],
                         'Legacy answer text that must survive the quality update unchanged.')

    def test_guards_stale_confirm_and_atomic_rollback(self):
        p = mcq_update.preview(self.store)
        before = (self.sql(self.store, 'SELECT * FROM content_questions'), self.sql(self.store, 'SELECT * FROM content_imports'))
        with self.assertRaises(ValueError):
            mcq_update.apply(self.store, p['sha256'], 'r', EVIDENCE, False)
        with self.assertRaisesRegex(ValueError, 'Stale'):
            mcq_update.apply(self.store, 'bad', 'r', EVIDENCE, True)
        with self.store.connect() as db:
            db.execute("CREATE TRIGGER reject_update BEFORE INSERT ON seed_reviews BEGIN SELECT RAISE(ABORT,'injected'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            mcq_update.apply(self.store, p['sha256'], 'r', EVIDENCE, True)
        self.assertEqual(before, (self.sql(self.store, 'SELECT * FROM content_questions'), self.sql(self.store, 'SELECT * FROM content_imports')))
        self.assertEqual(self.sql(self.store, 'SELECT * FROM seed_reviews'), [])

    def test_held_for_learner_reference_and_prepared_correction_concepts_untouched(self):
        import reviewed_update
        p = reviewed_update.preview(self.store, 'webhook')
        reviewed_update.apply(self.store, 'webhook', p['sha256'], 'r',
                              'Compared the prepared webhook correction with the pending payload exactly.', True)
        prev = mcq_update.preview(self.store)
        self.assertEqual(len(prev['apply']), 49)
        target = prev['apply'][0]['concept_id']
        with self.store.connect() as db:
            db.execute('INSERT INTO cards(id,fsrs) VALUES (?,?)', (target, '{}'))
        held = {h['concept_id']: h['reason'] for h in mcq_update.preview(self.store)['held']}
        self.assertEqual(held[target], 'learner_references')
        self.assertNotIn('webhook', held)

    def test_later_real_review_activates_the_improved_revision(self):
        p, _ = self.do_apply(self.store)
        cid = next(i['concept_id'] for i in p['apply'] if not self.store.BY_ID.get(i['concept_id'])
                   and not next(c for c in self.store.content_package['concepts'] if c['id'] == i['concept_id'])['prerequisites'])
        preview = seedreview.preview(self.store, cid)
        mcq = next(q for q in preview['questions'] if q['kind'] == 'mcq')
        self.assertEqual(mcq['id'], f'{cid}:mcq:v2')
        seedreview.activate(self.store, cid, preview['sha256'], 'synthetic test reviewer',
                            'Fixture only: compare theory, example, prerequisites and all limitations.', {},
                            {q['id']: 'Fixture only: compare this prompt, answer choices and exact grading rubric.'
                             for q in preview['questions']}, True)
        self.assertEqual(self.store._question(cid, 'mcq')['options'], mcq['options'])
        held = {h['concept_id']: h['reason'] for h in mcq_update.preview(self.store)['held']}
        self.assertIn(cid, held)

    def test_old_and_new_backups_cross_restore_merge_and_fail_closed(self):
        old = Store(Path(self.tmp.name) / 'old.sqlite3')
        new = self.store
        self.do_apply(new)
        old_blob, _, _ = backup.build(old, 'json')
        new_blob, _, _ = backup.build(new, 'json')
        new_q = self.sql(new, 'SELECT * FROM content_questions ORDER BY id')
        p = backup.preview(new, old_blob)
        backup.apply(new, p['preview_id'], 'merge')
        self.assertEqual(self.sql(new, 'SELECT * FROM content_questions ORDER BY id'), new_q)
        before = self.sql(old, 'SELECT * FROM content_questions ORDER BY id')
        p = backup.preview(old, new_blob)
        backup.apply(old, p['preview_id'], 'merge')
        after = self.sql(old, 'SELECT * FROM content_questions ORDER BY id')
        self.assertTrue(set(before) <= set(after))
        self.assertEqual(len(after), len(before) + 49)
        self.assertEqual(len(old.catalog()), 20)
        third = Store(Path(self.tmp.name) / 'third.sqlite3')
        p = backup.preview(third, new_blob)
        backup.apply(third, p['preview_id'], 'restore', confirm=True)
        self.assertEqual(self.sql(third, 'SELECT * FROM content_questions ORDER BY id'), new_q)
        other = Store(Path(self.tmp.name) / 'other.sqlite3')
        cid = mcq_update.preview(other)['apply'][0]['concept_id']
        with other.connect() as db:
            q = json.loads(db.execute('SELECT payload FROM content_questions WHERE id=?', (cid + ':mcq:v1',)).fetchone()[0])
            q.update(id=cid + ':mcq:v2', revision=2, explanation=q['explanation'] + ' Different local revision text.',
                     factual_review=dict(status='pending', reviewer=None, reviewed_at=None))
            db.execute('INSERT INTO content_questions VALUES (?,?,?,?)', (q['id'], cid, 'mcq', catalog.canonical(q)))
        snapshot = self.state(other), self.sql(other, 'SELECT * FROM content_questions ORDER BY id')
        p = backup.preview(other, new_blob)
        with self.assertRaises(ValueError):
            backup.apply(other, p['preview_id'], 'merge')
        self.assertEqual((self.state(other), self.sql(other, 'SELECT * FROM content_questions ORDER BY id')), snapshot)


REVIEW_EVIDENCE = 'Fixture only: compared theory, example, prerequisites and every limitation of this synthetic concept.'
HUMAN_EVIDENCE = ('Fixture only: a synthetic human reviewer compared each option, the unchanged answer position and '
                  'the explanation against the concept rubric.')


class McqActiveRevisionTests(unittest.TestCase):
    """Real-DB shape on a synthetic DB: 49 approved (36 two-revision, 13 three-revision) + 14 legacy_unreviewed."""

    @classmethod
    def setUpClass(cls):
        import reviewed_update
        cls.tmp = tempfile.TemporaryDirectory(prefix='mcq-active-', dir=ROOT / 'data')
        cls.template = Path(cls.tmp.name) / 'template.sqlite3'
        store = Store(cls.template)
        patch, _ = mcq_update.load_patch()
        cls.patch_ids = [c['concept_id'] for c in patch['changes']]
        pending = [c for c in cls.patch_ids if c not in catalog.LEGACY_IDS]
        corrections = {c['concept_id'] for c in json.loads(
            (ROOT / 'app/seeds/review/corrections.v1.json').read_text(encoding='utf-8'))['corrections']}
        cls.corrected = [c for c in pending if c in corrections]
        for cid in cls.corrected:  # prepared corrections may change prerequisites: apply before ordering
            p = reviewed_update.preview(store, cid)
            reviewed_update.apply(store, cid, p['sha256'], 'synthetic reviewer',
                                  'Fixture only: compared the prepared correction with the pending payload exactly.', True)
        by_id = {c['id']: c for c in store.content_package['concepts']}
        order, seen = [], set()
        def visit(cid):
            if cid in seen or cid in catalog.LEGACY_IDS:
                return
            seen.add(cid)
            for pre in by_id[cid]['prerequisites']:
                visit(pre)
            order.append(cid)
        for cid in pending:
            visit(cid)
        for cid in order:
            pv = seedreview.preview(store, cid)
            seedreview.activate(store, cid, pv['sha256'], 'synthetic reviewer', REVIEW_EVIDENCE, {},
                                {q['id']: REVIEW_EVIDENCE for q in pv['questions']}, True)
        cls.approved = pending

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.path = Path(self.tmp.name) / (self.id().split('.')[-1] + '.sqlite3')
        shutil_copy(self.template, self.path)
        self.store = Store(self.path)

    def sql(self, store, query, args=()):
        with store.connect() as db:
            return [tuple(r) for r in db.execute(query, args)]

    def learner(self, store):
        return {t: self.sql(store, f'SELECT * FROM {t} ORDER BY 1,2') for t in
                ('cards', 'attempts', 'theory_views', 'batches', 'batch_items', 'tutor_notes', 'settings', 'content_concepts')}

    def stage(self, store):
        p = mcq_update.preview(store, active=True)
        return p, mcq_update.apply(store, p['sha256'], 'synthetic reviewer', EVIDENCE, True, active=True)

    def mcq_rows(self, store, cid):
        return sorted((q.get('revision', 1), q['factual_review']['status']) for q in store.questions.values()
                      if q['concept_id'] == cid and q['kind'] == 'mcq')

    def test_fixture_matches_the_real_layout_and_default_mode_still_holds_all(self):
        self.assertEqual(len(self.approved), 49)
        self.assertEqual(len(self.corrected), 13)
        layouts = {self.mcq_rows(self.store, c).__repr__() for c in self.approved if c not in self.corrected}
        self.assertEqual(layouts, {repr([(1, 'pending'), (2, 'approved')])})
        self.assertEqual({repr(self.mcq_rows(self.store, c)) for c in self.corrected},
                         {repr([(1, 'pending'), (2, 'pending'), (3, 'approved')])})
        p = mcq_update.preview(self.store)
        self.assertEqual((len(p['apply']), len(p['held'])), (0, 63))
        self.assertEqual({h['reason'] for h in p['held']}, {'active_or_legacy_concept_needs_real_review_not_forged'})

    def test_active_stage_is_inert_and_leaves_learner_state_and_served_questions_unchanged(self):
        # Attempts/FSRS exist before staging: one graded MCQ and one open (frozen) attempt on another concept.
        graded = self.store.next_question(True, 'stack', 'mcq')
        self.store.answer(graded['id'], 0)
        open_attempt = self.store.next_question(True, 'queue', 'mcq')
        before, rows = self.learner(self.store), self.sql(self.store, 'SELECT * FROM content_questions')
        served = {c: self.store._question(c, 'mcq')['id'] for c in self.patch_ids}
        ro_before = self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id')
        p = mcq_update.preview(self.store, active=True)
        self.assertEqual(ro_before, self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id'))  # preview read-only
        self.assertEqual((len(p['apply']), len(p['held'])), (63, 0))
        ids = {i['concept_id']: i['new_question']['id'] for i in p['apply']}
        for cid in self.patch_ids:
            top = max(r for r, _ in self.mcq_rows(self.store, cid))
            self.assertEqual(ids[cid], f'{cid}:mcq:v{top + 1}')
        self.assertTrue(all(i['new_question']['factual_review'] == dict(status='pending', reviewer=None, reviewed_at=None)
                            for i in p['apply']))
        _, r = self.stage(self.store)
        self.assertEqual((r['applied'], r['activated']), (63, False))
        self.assertEqual(self.learner(self.store), before)
        self.assertEqual(len(self.sql(self.store, 'SELECT * FROM content_questions')), len(rows) + 63)
        self.assertTrue(set(rows) <= set(self.sql(self.store, 'SELECT * FROM content_questions')))
        self.assertEqual(served, {c: self.store._question(c, 'mcq')['id'] for c in self.patch_ids})
        self.assertEqual(len(self.sql(self.store, "SELECT * FROM seed_reviews WHERE receipt LIKE '%pending_mcq_quality_update%'")), 63)
        again = mcq_update.preview(self.store, active=True)
        self.assertEqual((len(again['apply']), len(again['held'])), (0, 63))
        self.assertEqual({h['reason'] for h in again['held']}, {'already_applied'})
        self.assertEqual(self.store.get_attempt(open_attempt['id'])['id'], open_attempt['id'])

    def test_human_activation_serves_new_revision_but_keeps_history_fsrs_and_statistics(self):
        graded = self.store.next_question(True, 'stack', 'mcq')
        old_options = list(graded['options'])
        self.store.answer(graded['id'], 0)
        pending_attempt = self.store.next_question(True, 'queue', 'mcq')
        self.stage(self.store)
        before = self.learner(self.store)
        stats = self.store.stats()
        for cid in ('mvcc', 'transaction'):  # one corrected/approved concept, one legacy concept
            pv = mcq_update.review_preview(self.store, cid)
            self.assertEqual(pv['concept_status'], 'approved' if cid == 'mvcc' else 'legacy_unreviewed')
            old = self.store._question(cid, 'mcq')
            r = mcq_update.activate(self.store, cid, pv['sha256'], 'synthetic human reviewer', HUMAN_EVIDENCE, True)
            new = self.store._question(cid, 'mcq')
            self.assertEqual(new['id'], r['question_id'])
            self.assertGreater(new['revision'], pv['pending']['revision'])
            self.assertEqual((new['options'], new['explanation'], new['correct'], new['prompt'], new['rubric']),
                             (pv['pending']['options'], pv['pending']['explanation'], old['correct'], pv['pending']['prompt'], old['rubric']))
            self.assertEqual(new['prompt'] != old['prompt'], cid == 'mvcc')
            self.assertEqual(pv['change']['prompt_changed'], cid == 'mvcc')
            self.assertEqual(new['factual_review']['status'], 'approved')
            self.assertEqual(new['factual_review']['reviewer'], 'synthetic human reviewer')
            self.assertIn(pv['pending']['id'], self.store.questions)  # staged row kept, immutable
            self.assertEqual(self.store.questions[pv['pending']['id']], pv['pending'])
            self.assertEqual(self.store.questions[old['id']], old)
        self.assertEqual(self.store.BY_ID['transaction']['options'], self.store._question('transaction', 'mcq')['options'])
        legacy = next(c for c in self.store.content_package['concepts'] if c['id'] == 'transaction')
        self.assertEqual(legacy['factual_review']['status'], 'legacy_unreviewed')  # concept itself not re-certified
        # Learner/FSRS/stat tables and history are byte-identical; only content/audit tables grew.
        after = self.learner(self.store)
        after.pop('content_concepts'), before.pop('content_concepts')
        self.assertEqual(after, before)
        self.assertEqual(self.store.stats(), stats)
        self.assertEqual(self.store.get_attempt(graded['id'])['options'], old_options)
        # An already-open attempt keeps its frozen question; a new one uses the reviewed revision.
        self.assertEqual(self.store.get_attempt(pending_attempt['id'])['options'], pending_attempt['options'])
        self.store.answer(pending_attempt['id'], 0)
        fresh = self.store.next_question(True, 'mvcc', 'mcq')
        self.assertEqual(self.sql(self.store, 'SELECT question_id FROM attempts WHERE id=?', (fresh['id'],))[0][0],
                         self.store._question('mvcc', 'mcq')['id'])
        self.store.answer(fresh['id'], 0)
        self.assertEqual(len(self.sql(self.store, 'SELECT * FROM attempts')), 3)
        reopened = Store(self.path)
        self.assertEqual(reopened._question('mvcc', 'mcq')['id'], self.store._question('mvcc', 'mcq')['id'])
        self.assertEqual(len(self.sql(self.store, "SELECT * FROM seed_reviews WHERE receipt LIKE '%approved_mcq_revision%'")), 2)
        with self.assertRaisesRegex(ValueError, 'No staged pending'):
            mcq_update.review_preview(self.store, 'mvcc')  # nothing left to review for this concept
        again = mcq_update.preview(self.store, active=True)
        self.assertEqual({h['reason'] for h in again['held'] if h['concept_id'] in ('mvcc', 'transaction')}, {'already_applied'})

    def test_six_premise_prompts_activate_with_old_attempts_fsrs_and_open_attempts_intact(self):
        six = ('sql-select', 'foreign-key', 'query-plan', 'mvcc', 'transaction-isolation', 'mutex')
        old = {c: self.store._question(c, 'mcq') for c in six}
        opened = {c: self.store.next_question(True, c, 'mcq') for c in six[:3]}   # open, frozen before the change
        graded = self.store.next_question(True, 'mutex', 'mcq')
        self.store.answer(graded['id'], 2)
        self.stage(self.store)
        before = self.learner(self.store)
        before.pop('content_concepts')
        stats = self.store.stats()
        for cid in six:
            pv = mcq_update.review_preview(self.store, cid)
            self.assertTrue(pv['change']['prompt_changed'])
            self.assertNotEqual(pv['pending']['prompt'], pv['served']['prompt'])
            mcq_update.activate(self.store, cid, pv['sha256'], 'synthetic human reviewer', HUMAN_EVIDENCE, True)
            new = self.store._question(cid, 'mcq')
            self.assertEqual((new['prompt'], new['correct'], new['rubric']), (pv['pending']['prompt'], old[cid]['correct'], old[cid]['rubric']))
            self.assertEqual(self.store.questions[old[cid]['id']], old[cid])      # frozen v3 row untouched
        after = self.learner(self.store)
        after.pop('content_concepts')
        self.assertEqual(after, before)                                           # attempts, cards (FSRS), settings identical
        self.assertEqual(self.store.stats(), stats)
        for cid, a in opened.items():                                             # open attempts keep the old prompt/options
            self.assertEqual(self.store.get_attempt(a['id'])['options'], a['options'])
            self.assertEqual(self.sql(self.store, 'SELECT question FROM attempts WHERE id=?', (a['id'],))[0][0], old[cid]['prompt'])
        self.assertEqual(self.sql(self.store, 'SELECT question FROM attempts WHERE id=?', (graded['id'],))[0][0], old['mutex']['prompt'])
        self.store.answer(opened['foreign-key']['id'], 3)
        fresh = self.store.next_question(True, 'mutex', 'mcq')                    # new attempt = new prompt
        new_prompt = self.sql(self.store, 'SELECT question FROM attempts WHERE id=?', (fresh['id'],))[0][0]
        self.assertEqual(new_prompt, self.store._question('mutex', 'mcq')['prompt'])
        self.assertIn('threading.Lock', new_prompt)
        self.assertEqual(len(self.sql(self.store, "SELECT * FROM seed_reviews WHERE receipt LIKE '%\"prompt_changed\":true%'")), 6)

    @staticmethod
    def raw_backup(src, dst):
        """Consistent online copy (WAL-safe; never a plain file copy of a live DB)."""
        import contextlib
        with contextlib.closing(sqlite3.connect(src)) as a, contextlib.closing(sqlite3.connect(dst)) as b:
            a.backup(b)

    @staticmethod
    def fingerprint(path):
        import contextlib
        import hashlib
        with contextlib.closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as db:
            ok = db.execute('PRAGMA integrity_check').fetchall()
            fk = db.execute('PRAGMA foreign_key_check').fetchall()
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            digest = {t: hashlib.sha256(json.dumps(sorted(map(repr, db.execute(f'SELECT * FROM {t}'))), ensure_ascii=False).encode()).hexdigest()
                      for t in tables}
            return dict(ok=ok, fk=fk, tables=digest, version=db.execute('PRAGMA user_version').fetchone()[0])

    def test_raw_backup_is_verified_restorable_and_loses_only_post_backup_history(self):
        self.store.answer(self.store.next_question(True, 'stack', 'mcq')['id'], 0)
        live = Store(self.path)  # service process that stays running until restarted
        backup_path = Path(self.tmp.name) / 'pre-change.sqlite3'
        self.raw_backup(self.path, backup_path)
        before = self.fingerprint(self.path)
        saved = self.fingerprint(backup_path)
        self.assertEqual(saved['ok'], [('ok',)])
        self.assertEqual(saved['fk'], [])
        self.assertEqual(saved, before)  # every table byte-for-byte equal in content, same schema version
        # A damaged or truncated backup is detectable before it could ever be trusted.
        bad = Path(self.tmp.name) / 'truncated.sqlite3'
        bad.write_bytes(backup_path.read_bytes()[:len(backup_path.read_bytes()) // 2])
        try:
            trusted = self.fingerprint(bad)['ok'] == [('ok',)]
        except sqlite3.DatabaseError:
            trusted = False
        self.assertFalse(trusted)
        self.stage(self.store)
        pv = mcq_update.review_preview(self.store, 'mvcc')
        mcq_update.activate(self.store, 'mvcc', pv['sha256'], 'synthetic human reviewer', HUMAN_EVIDENCE, True)
        changed = self.fingerprint(self.path)
        diff = {t for t in changed['tables'] if changed['tables'][t] != before['tables'][t]}
        self.assertTrue({'content_questions', 'seed_reviews'} <= diff)
        self.assertTrue(all(t.startswith('content_') or t == 'seed_reviews' for t in diff), diff)  # only content/audit tables grew
        for t in ('cards', 'attempts', 'theory_views', 'settings', 'tutor_notes'):
            self.assertEqual(changed['tables'][t], before['tables'][t], t)  # learner tables untouched by stage+activate
        # Restart procedure: a restarted service (new Store = new process) serves the revision everywhere.
        restarted = Store(self.path)
        self.assertEqual(restarted._question('mvcc', 'mcq')['prompt'], pv['pending']['prompt'])
        self.assertEqual(restarted.BY_ID['mvcc']['options'], restarted._question('mvcc', 'mcq')['options'])
        self.assertNotEqual(live._content_fp, restarted._content_fp)  # the not-yet-synced service is the stale one
        # Recovery rehearsal: restore the verified backup over a copy; it opens and serves the old revision unchanged.
        restored = Path(self.tmp.name) / 'restored.sqlite3'
        self.raw_backup(backup_path, restored)
        self.assertEqual(self.fingerprint(restored), before)
        back = Store(restored)
        self.assertEqual(back._question('mvcc', 'mcq')['id'], 'mvcc:mcq:v%d' % max(
            q.get('revision', 1) for q in back.questions.values() if q['concept_id'] == 'mvcc' and q['factual_review']['status'] == 'approved'))
        self.assertEqual(self.fingerprint(restored)['tables']['attempts'], before['tables']['attempts'])
        # Honest limit: learning done after the backup is NOT in a full-file restore.
        restarted.answer(restarted.next_question(True, 'mvcc', 'mcq')['id'], 0)
        self.assertNotEqual(self.fingerprint(self.path)['tables']['attempts'], saved['tables']['attempts'])

    def test_already_running_store_serves_latest_revision_after_activation_elsewhere(self):
        live = Store(self.path)  # long-lived service Store created before activation
        admin = Store(self.path)
        open_attempt = live.next_question(True, 'queue', 'mcq')
        frozen = live.get_attempt(open_attempt['id'])['options']
        self.stage(admin)
        pv = mcq_update.review_preview(admin, 'mvcc')
        r = mcq_update.activate(admin, 'mvcc', pv['sha256'], 'synthetic human reviewer', HUMAN_EVIDENCE, True)
        self.assertNotEqual(live._question('mvcc', 'mcq')['id'], r['question_id'])  # stale until the next sync point
        # The open attempt is resumed unchanged (no second attempt, original frozen options).
        self.assertEqual(live.next_question(True, 'queue', 'mcq')['id'], open_attempt['id'])
        self.assertEqual(live.get_attempt(open_attempt['id'])['options'], frozen)
        cards = self.sql(live, 'SELECT * FROM cards ORDER BY id')
        live.answer(open_attempt['id'], 0)
        fresh = live.next_question(True, 'mvcc', 'mcq')
        self.assertEqual(self.sql(live, 'SELECT question_id FROM attempts WHERE id=?', (fresh['id'],))[0][0], r['question_id'])
        self.assertEqual(live._question('mvcc', 'mcq')['id'], r['question_id'])
        # Old revision rows are intact and every other card but the answered one is unchanged.
        self.assertIn(pv['pending']['id'], live.questions)
        changed = [a for a, b in zip(cards, self.sql(live, 'SELECT * FROM cards ORDER BY id')) if a != b]
        self.assertEqual([c[0] for c in changed], ['queue'])
        self.assertEqual(len(self.sql(live, "SELECT * FROM seed_reviews WHERE receipt LIKE '%approved_mcq_revision%'")), 1)

    def test_review_gate_rejects_forgery_stale_placeholder_and_unstaged_or_tampered_rows(self):
        self.stage(self.store)
        pv = mcq_update.review_preview(self.store, 'dns')
        snapshot = self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id')
        for kwargs in (dict(confirm=False), dict(confirm='yes')):
            with self.assertRaises(ValueError):
                mcq_update.activate(self.store, 'dns', pv['sha256'], 'reviewer', HUMAN_EVIDENCE, **kwargs)
        for bad in ('short', '<specific review evidence>', 'ok ok ok ok ok ok ok ok ok ok ok ok ok ok ok ok', None):
            with self.assertRaises(ValueError):
                mcq_update.activate(self.store, 'dns', pv['sha256'], 'reviewer', bad, True)
        for reviewer in ('', '   ', None, 'x' * 101):
            with self.assertRaises(ValueError):
                mcq_update.activate(self.store, 'dns', pv['sha256'], reviewer, HUMAN_EVIDENCE, True)
        with self.assertRaisesRegex(ValueError, 'Stale'):
            mcq_update.activate(self.store, 'dns', '0' * 64, 'reviewer', HUMAN_EVIDENCE, True)
        # Pending concepts are not handled here, nor is a concept without a staged revision.
        with self.assertRaises(ValueError):
            mcq_update.review_preview(self.store, 'stack-does-not-exist')
        other = Store(Path(self.tmp.name) / 'fresh-never-staged.sqlite3')
        with self.assertRaises(ValueError):
            mcq_update.review_preview(other, 'dns')
        # A pending row inserted without the audited receipt cannot be approved.
        with self.store.connect() as db:
            db.execute("DELETE FROM seed_reviews WHERE concept_id='dns' AND receipt LIKE '%pending_mcq_quality_update%'")
        with self.assertRaisesRegex(ValueError, 'not staged'):
            mcq_update.review_preview(self.store, 'dns')
        # A tampered staged row (explanation edited after staging) cannot be approved.
        with self.store.connect() as db:
            row = db.execute("SELECT id,payload FROM content_questions WHERE concept_id='http' AND kind='mcq' ORDER BY id DESC").fetchall()
        newest = max(((json.loads(p).get('revision', 1), i, p) for i, p in row))
        tampered = json.loads(newest[2])
        tampered['explanation'] += ' Tampered.'
        with self.store.connect() as db:
            db.execute('UPDATE content_questions SET payload=? WHERE id=?', (catalog.canonical(tampered), newest[1]))
        with self.assertRaisesRegex(ValueError, 'differs from the reviewed patch'):
            mcq_update.review_preview(self.store, 'http')
        self.assertEqual(self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id').__len__(), len(snapshot))
        self.assertEqual(self.sql(self.store, "SELECT * FROM seed_reviews WHERE receipt LIKE '%approved_mcq_revision%'"), [])

    def test_activation_and_stage_are_atomic(self):
        p = mcq_update.preview(self.store, active=True)
        rows = (self.sql(self.store, 'SELECT * FROM content_questions'), self.sql(self.store, 'SELECT * FROM content_imports'))
        with self.store.connect() as db:
            db.execute("CREATE TRIGGER reject_review BEFORE INSERT ON seed_reviews BEGIN SELECT RAISE(ABORT,'injected'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            mcq_update.apply(self.store, p['sha256'], 'r', EVIDENCE, True, active=True)
        self.assertEqual(rows, (self.sql(self.store, 'SELECT * FROM content_questions'), self.sql(self.store, 'SELECT * FROM content_imports')))
        with self.store.connect() as db:
            db.execute('DROP TRIGGER reject_review')
        mcq_update.apply(self.store, p['sha256'], 'r', EVIDENCE, True, active=True)
        pv = mcq_update.review_preview(self.store, 'cors')
        staged = (self.sql(self.store, 'SELECT * FROM content_questions'), self.sql(self.store, 'SELECT * FROM content_imports'))
        with self.store.connect() as db:
            db.execute("CREATE TRIGGER reject_review BEFORE INSERT ON seed_reviews BEGIN SELECT RAISE(ABORT,'injected'); END")
        served = self.store._question('cors', 'mcq')['id']
        with self.assertRaises(sqlite3.IntegrityError):
            mcq_update.activate(self.store, 'cors', pv['sha256'], 'r', HUMAN_EVIDENCE, True)
        self.assertEqual(staged, (self.sql(self.store, 'SELECT * FROM content_questions'), self.sql(self.store, 'SELECT * FROM content_imports')))
        self.assertEqual(Store(self.path)._question('cors', 'mcq')['id'], served)

    def test_changed_base_and_newer_revision_are_held_in_active_mode(self):
        with self.store.connect() as db:
            q = json.loads(db.execute("SELECT payload FROM content_questions WHERE id='dns:mcq:v1'").fetchone()[0])
            q.update(id='dns:mcq:v2', revision=2, explanation=q['explanation'] + ' Locally edited.',
                     factual_review=dict(status='pending', reviewer=None, reviewed_at=None))
            db.execute('INSERT INTO content_questions VALUES (?,?,?,?)', (q['id'], 'dns', 'mcq', catalog.canonical(q)))
            r = json.loads(db.execute("SELECT payload FROM content_questions WHERE id='dom:mcq:v2'").fetchone()[0])
            r['explanation'] += ' Locally edited after approval.'
            db.execute('UPDATE content_questions SET payload=? WHERE id=?', (catalog.canonical(r), 'dom:mcq:v2'))
            ids = {x[0] for x in db.execute("SELECT id FROM content_questions WHERE id LIKE 'http:mcq:v%'")}
        held = {h['concept_id']: h['reason'] for h in mcq_update.preview(self.store, active=True)['held']}
        self.assertEqual(held['dns'], 'newer_inactive_revision_exists')
        self.assertIn(self.store.questions['dns:mcq:v1']['factual_review']['status'], ('legacy_unreviewed',))
        self.assertEqual(held['dom'], 'served_content_differs_from_patch_base')
        self.assertNotIn('http', held)
        self.assertTrue(ids)

    def test_backup_restore_and_merge_keep_revisions_and_do_not_downgrade(self):
        before_blob, _, _ = backup.build(self.store, 'json')
        original = self.store._question('mvcc', 'mcq')['id']
        self.stage(self.store)
        pv = mcq_update.review_preview(self.store, 'mvcc')
        mcq_update.activate(self.store, 'mvcc', pv['sha256'], 'synthetic human reviewer', HUMAN_EVIDENCE, True)
        after_blob, _, _ = backup.build(self.store, 'json')
        rows = self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id')
        served = self.store._question('mvcc', 'mcq')['id']
        p = backup.preview(self.store, before_blob)  # older archive merged into newer DB never downgrades
        backup.apply(self.store, p['preview_id'], 'merge')
        self.assertEqual(self.sql(self.store, 'SELECT * FROM content_questions ORDER BY id'), rows)
        self.assertEqual(self.store._question('mvcc', 'mcq')['id'], served)
        third = Store(Path(self.tmp.name) / 'restored.sqlite3')
        p = backup.preview(third, after_blob)
        backup.apply(third, p['preview_id'], 'restore', confirm=True)
        self.assertEqual(self.sql(third, 'SELECT * FROM content_questions ORDER BY id'), rows)
        self.assertEqual(third._question('mvcc', 'mcq')['id'], served)
        # Rolling back means restoring the pre-staging archive over a copy: the old question is served again.
        old = Store(Path(self.tmp.name) / 'rolled-back.sqlite3')
        p = backup.preview(old, before_blob)
        backup.apply(old, p['preview_id'], 'restore', confirm=True)
        self.assertEqual(old._question('mvcc', 'mcq')['id'], original)


def shutil_copy(src, dst):
    import shutil
    shutil.copyfile(src, dst)


if __name__ == '__main__':
    unittest.main()
