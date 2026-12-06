"""Lean content workflow tests: disposable databases, no network or inference."""
import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import testguard
import answerpool
import backup
import catalog
import lean_review
import question_import
import refill
import reviewed_update
import seedreview
from store import ROOT, APP, Store, now


def tearDownModule():
    testguard.assert_real_db_unchanged()


class LeanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='lean-', dir=ROOT / 'data')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'test.sqlite3'
        self.store = Store(self.path)

    def sql(self, query, args=()):
        with self.store.connect() as db:
            return [tuple(r) for r in db.execute(query, args)]

    def approve(self, cid):
        c = next(c for c in self.store.content_package['concepts'] if c['id'] == cid)
        if catalog.is_active(c):
            return
        for pid in c['prerequisites']:
            self.approve(pid)
        p = seedreview.preview(self.store, cid)
        return seedreview.activate(self.store, cid, sha256=p['sha256'], reviewer='synthetic test reviewer',
                concept_evidence='Fixture only: compare theory, example, prerequisites and all limitations.',
                source_reviews={}, question_reviews={q['id']: 'Fixture only: compare this prompt, answer choices and exact grading rubric.' for q in p['questions']}, confirm=True)

    def fixture(self):
        return json.loads((APP / 'seeds/question-import.synthetic.json').read_text(encoding='utf-8'))

    def import_preview(self, p):
        with self.store.connect() as db:
            return question_import.preview_db(db, p, True)

    def import_request(self, p):
        return dict(sha256=self.import_preview(p)['sha256'], reviewer='fixture reviewer',
                    item_reviews={r['id']:dict(single_correct=True, evidence='Fixture only: collision resolution distinguishes different keys; the other choices lose data or reject valid keys.') for r in p['items']},
                    confirm=True, allow_synthetic=True)

    def test_original_factual_approval_without_source_access_and_optional_url(self):
        self.approve('os-process')
        c = next(c for c in self.store.content_package['concepts'] if c['id']=='os-process')
        self.assertTrue(catalog.is_active(c))
        self.assertEqual(c['sources'][0]['verification'], 'pending')
        package = copy.deepcopy(catalog.load_seed())
        package['concepts'][20]['sources'] = []
        catalog.validate(package)
        package['concepts'][20]['sources'] = [dict(title='Internal factual review',authority='primary',verification='pending')]
        catalog.validate(package)
        package['concepts'][20]['provenance'] = {'origin':'third_party'}
        with self.assertRaises(ValueError):
            catalog.validate(package)
        self.assertNotIn('sources', self.store.catalog()[0])
        self.assertNotIn('sources', self.store.theory('http'))
        self.assertNotIn('sources', self.store.dictionary_entries()[0])

    def test_original_proposal_without_urls_requires_exact_factual_reviews(self):
        from verify_catalog import addition
        p=addition('lean-original')
        p['concepts'][0]['sources']=[]
        preview=refill.stage(self.store,'lean-no-url',p,{'origin':'local_original'})
        request=dict(request_id=preview['id'],sha256=preview['sha256'],reviewer='fixture reviewer',
                     source_evidence={},acknowledge_flags=True,confirm=True)
        with self.assertRaisesRegex(ValueError,'Review every original'):
            refill.approve(self.store,**request)
        facts={r['id']:'Fixture only: independently compared the factual claims, limitations and exact answer or grading requirements.'
               for r in [*preview['package']['concepts'],*preview['package']['questions']]}
        refill.approve(self.store,**request,factual_evidence=facts)
        self.assertIn('lean-original',self.store.BY_ID)

    def test_reviewed_updates_all_prepared_preserve_history_and_old_questions(self):
        a = self.store.next_question(True, 'http', 'written')
        self.store.answer(a['id'], 'Legacy pending text must survive corrections and reopen.')
        cards = self.sql('SELECT * FROM cards ORDER BY id')
        attempts = self.sql('SELECT * FROM attempts ORDER BY id')
        oldqs = set(self.sql('SELECT * FROM content_questions'))
        ids = sorted({f['concept_id'] for f in json.loads((APP / 'seeds/review/corrections.v1.json').read_text(encoding='utf-8'))['corrections']})
        for cid in ids:
            p = reviewed_update.preview(self.store, cid)
            reviewed_update.apply(self.store, cid, p['sha256'], 'local review',
                                  'Compared each prepared old/new field with the independent findings and exact pending payload.', True)
        self.assertEqual(len(ids), 23)
        self.assertEqual(cards, self.sql('SELECT * FROM cards ORDER BY id'))
        self.assertEqual(attempts, self.sql('SELECT * FROM attempts ORDER BY id'))
        self.assertTrue(oldqs <= set(self.sql('SELECT * FROM content_questions')))
        p = seedreview.preview(self.store, 'stack')
        rubric = next(q['rubric'] for q in p['questions'] if q['kind']=='application')
        self.assertIn("']'", rubric)
        self.assertIn("'('", rubric)
        self.assertEqual(len(self.store.catalog()),20)
        self.approve('stack')
        self.assertEqual(self.store._question('stack','application')['rubric'],rubric)
        self.assertEqual(Store(self.path).get_attempt(a['id'])['answer'], 'Legacy pending text must survive corrections and reopen.')

    def test_update_stale_local_edits_and_atomic_audit_failure(self):
        p = reviewed_update.preview(self.store, 'stack')
        before = self.sql('SELECT * FROM content_questions')
        with self.assertRaisesRegex(ValueError, 'Stale'):
            reviewed_update.apply(self.store,'stack','bad','reviewer','Specific correction review checks the bracket mismatch and correct stack order.',True)
        with self.store.connect() as db:
            db.execute("CREATE TRIGGER reject_update BEFORE INSERT ON seed_reviews BEGIN SELECT RAISE(ABORT,'injected'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            reviewed_update.apply(self.store,'stack',p['sha256'],'reviewer','Specific correction review checks the bracket mismatch and correct stack order.',True)
        self.assertEqual(before,self.sql('SELECT * FROM content_questions'))
        with self.store.connect() as db:
            c = json.loads(db.execute("SELECT payload FROM content_concepts WHERE id='stack'").fetchone()[0])
            c['theory']['caution'] += ' Locally retained edit.'
            db.execute('UPDATE content_concepts SET payload=? WHERE id=?',(catalog.canonical(c),'stack'))
        with self.assertRaisesRegex(ValueError,'Local pending changes'):
            reviewed_update.preview(self.store,'stack')

    def test_pool_single_correct_same_domain_lengths_and_shuffle(self):
        package = copy.deepcopy(catalog.load_seed())
        for c in package['concepts']:
            c['factual_review']['status']='approved'  # In-memory fixture only.
        modes, permutations = set(), set()
        rows = answerpool.validate(answerpool.load(), package)
        for cid in ('stack','queue','authentication','authorization','dom','css-box-model','html-semantics','git-commit','feature-scaling','unique-constraint'):
            q = next(q for q in package['questions'] if q['concept_id']==cid and q['kind']=='mcq')
            target = next(r for r in rows if r['concept_id']==cid)
            for i in range(50):
                aid = f'fixture-{cid}-{i}'
                v = answerpool.build(q,package,aid)
                self.assertEqual(v, answerpool.build(q,package,aid))
                self.assertEqual(len(v['options']),len(set(v['options'])))
                self.assertEqual(len(v['option_ids']),len(set(v['option_ids'])))
                if v['pool_mode']!='fixed':
                    mode=v['pool_mode']; modes.add(mode)
                    self.assertEqual(v['options'][v['correct']],target[mode])
                    self.assertLessEqual(max(map(len,v['options']))/min(map(len,v['options'])),1.6)
                    group = [r for r in rows if r['group']==target['group']]
                    self.assertTrue(set(v['options']) <= {r[mode] for r in group})
                    if mode=='name':
                        self.assertNotIn(target['name'],v['prompt'])
                    permutations.add(tuple(v['option_ids']))
        self.assertEqual(modes,{'name','definition','purpose'})
        self.assertGreater(len(permutations),20)
        q = next(q for q in package['questions'] if q['id']=='transaction:mcq:v1')
        self.assertEqual(answerpool.build(q,package,'fixed')['prompt'],q['prompt'])
        inactive = catalog.load_seed()
        q = next(q for q in inactive['questions'] if q['id']=='authentication:mcq:v1')
        self.assertEqual(answerpool.build(q,inactive,'fallback')['pool_mode'],'fixed')
        advanced=copy.deepcopy(next(q for q in package['questions'] if q['id']=='stack:mcq:v1'))
        advanced.update(id='stack:mcq:v99',revision=99,prompt='Custom advanced scenario requiring a specific stack trace')
        self.assertEqual(answerpool.build(advanced,package,'advanced')['pool_mode'],'fixed')

    def test_pending_snapshot_reopen_grading_no_key_leak_and_backup(self):
        a=self.store.next_question(True,'transaction','mcq')
        self.assertNotIn('variant',a)
        self.assertNotIn('correct',a)
        self.assertNotIn('explanation',a)
        self.assertEqual(Store(self.path).next_question(True,'transaction','mcq'),a)
        with self.store.connect() as db:
            frozen=json.loads(db.execute('SELECT variant FROM attempts WHERE id=?',(a['id'],)).fetchone()[0])
        with patch.object(answerpool,'build',side_effect=AssertionError('Never regenerate pending')):
            result=self.store.answer(a['id'],frozen['correct'])
        self.assertEqual(result['level'],3)
        data=backup.snapshot(self.store)
        self.assertEqual(backup.validate_data(data,6)['attempts'][0]['variant'],catalog.canonical(frozen))

    def test_name_question_hides_identity_and_uses_opaque_option_ids(self):
        for cid in ('stack','queue','heap'):self.approve(cid)
        q=self.store._question('stack','mcq')
        aid=next('name-fixture-'+str(i) for i in range(100)
                 if answerpool.build(q,self.store.content_package,'name-fixture-'+str(i))['pool_mode']=='name')
        with patch('store.uuid.uuid4',return_value=aid):
            a=self.store.next_question(True,'stack','mcq')
        self.assertEqual(a['title'],'기본 개념 확인')
        self.assertNotIn('concept_id',a)
        self.assertNotIn('question_id',a)
        self.assertNotIn('correct',a)
        self.assertTrue(all(v.startswith('opt-') and 'stack' not in v for v in a['option_ids']))
        self.assertEqual(Store(self.path).get_attempt(aid),a)

    def test_schema5_attempt_migration_preserves_fsrs_and_legacy_order(self):
        q=self.store.questions['transaction:mcq:v1']
        with self.store.connect() as db:
            db.execute("INSERT INTO attempts(id,concept_id,kind,question,status,created,card_version,question_id) VALUES ('old','transaction','mcq',?,'open',?,0,NULL)",(q['prompt'],now().isoformat()))
            db.execute('PRAGMA user_version=5')
        cards=self.sql('SELECT * FROM cards ORDER BY id')
        reopened=Store(self.path)
        a=reopened.get_attempt('old')
        self.assertEqual(a['options'],q['options'])
        self.assertNotIn('option_ids',a)
        self.assertEqual(reopened.answer('old',q['correct'])['level'],3)
        # All other learner card fields remain unchanged until explicit grading.
        self.assertEqual([r for r in cards if r[0]!='transaction'],[r for r in self.sql('SELECT * FROM cards ORDER BY id') if r[0]!='transaction'])
        self.assertEqual(len(list(reopened.backup_dir.glob('pre-migrate-*.sqlite3'))),1)

    def test_pool_backup_restore_keeps_question_reference_options_and_grading(self):
        for cid in ('stack','queue','heap'):self.approve(cid)
        a=self.store.next_question(True,'stack','mcq')
        with self.store.connect() as db:
            original=dict(db.execute('SELECT * FROM attempts WHERE id=?',(a['id'],)).fetchone())
        self.assertNotEqual(json.loads(original['variant'])['pool_mode'],'fixed')
        blob,_,_=backup.build(self.store,'json')
        fresh=Store(Path(self.tmp.name)/'restore.sqlite3')
        p=backup.preview(fresh,blob)
        backup.apply(fresh,p['preview_id'],'restore',confirm=True)
        self.assertEqual(fresh.get_attempt(a['id']),a)
        with fresh.connect() as db:
            restored=dict(db.execute('SELECT * FROM attempts WHERE id=?',(a['id'],)).fetchone())
        self.assertEqual(restored['question_id'],original['question_id'])
        self.assertEqual(restored['variant'],original['variant'])
        self.assertEqual(fresh.answer(a['id'],json.loads(original['variant'])['correct'])['level'],3)

    def test_import_mapping_duplicate_validation_and_preserved_pending(self):
        a=self.store.next_question(True,'hash-table','mcq')
        p=self.fixture();p['items'][0]['concept']='Hash Table'
        request=self.import_request(p)
        out=question_import.apply(self.store,p,**request)
        self.assertEqual((out['imported'],out['synthetic']),(1,1))
        self.assertEqual(Store(self.path).get_attempt(a['id']),a)
        q=self.store._question('hash-table','mcq')
        self.assertEqual(q['id'],out['question_ids'][0])
        with self.assertRaisesRegex(ValueError,'Duplicate|duplicate'):
            self.import_preview(p)

    def test_import_bad_rights_answers_duplicates_stale_and_atomic(self):
        p=self.fixture()
        with self.store.connect() as db, self.assertRaisesRegex(ValueError,'Synthetic'):
            question_import.preview_db(db,p)
        for mutation in ('answer','option','mapping','rights'):
            bad=copy.deepcopy(p)
            if mutation=='answer':bad['items'][0]['answer_id']='absent'
            if mutation=='option':bad['items'][0]['options'][1]['text']=bad['items'][0]['options'][0]['text']
            if mutation=='mapping':bad['items'][0]['concept']='not-a-concept'
            if mutation=='rights':bad['items'][0]['provenance']={'origin':'third_party'}
            with self.assertRaises(ValueError):self.import_preview(bad)
        request=self.import_request(p)
        with self.assertRaisesRegex(ValueError,'Stale'):
            question_import.apply(self.store,p,**dict(request,sha256='bad'))
        with self.store.connect() as db:
            db.execute(question_import.DDL)
            db.execute("CREATE TRIGGER reject_import BEFORE INSERT ON question_import_receipts BEGIN SELECT RAISE(ABORT,'injected'); END")
        before=self.sql('SELECT * FROM content_questions')
        with self.assertRaises(sqlite3.IntegrityError):question_import.apply(self.store,p,**request)
        self.assertEqual(before,self.sql('SELECT * FROM content_questions'))

    def test_review_eligibility_is_separate_from_source_access_and_activation(self):
        ledger=lean_review.build()
        self.assertEqual((ledger['factual_reviewed'],ledger['eligible'],ledger['pending_substantive']),(89,83,6))
        self.assertEqual(ledger['real_imported_items'],0)
        self.assertEqual(len(self.store.catalog()),20)
        self.assertEqual(len(self.store.content_package['concepts']),109)


if __name__=='__main__':unittest.main()
