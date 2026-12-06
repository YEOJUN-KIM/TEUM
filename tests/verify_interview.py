"""Interview refinement: offline, disposable copies, no inference or real DB writes."""
import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import testguard
import backup
import catalog
import grading
import interview
import dictionary
import portable
import tutor
from store import Store, ROOT

BASE = ROOT/'data/backups/interview-pre-20261204/study.sqlite3'


def tables(path):
    with closing(sqlite3.connect(path)) as db:
        return {t: sorted([tuple(r) for r in db.execute('SELECT * FROM "'+t+'"')], key=repr)
                for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


class InterviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='interview-test-', dir=ROOT/'data')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'copy.sqlite3'
        with closing(sqlite3.connect(BASE.as_uri()+'?mode=ro', uri=True)) as src, closing(sqlite3.connect(self.path)) as dst:
            src.backup(dst)

    def install(self):
        with closing(sqlite3.connect(self.path)) as db:
            basis = interview.digest(catalog.snapshot(db))
        return interview.apply(self.path, basis)

    def test_all_109_schema_and_legacy_seed_compatibility(self):
        catalog.validate(catalog.load_seed())
        with closing(sqlite3.connect(self.path)) as db:
            original = catalog.snapshot(db)
        candidate = interview.plan(original)
        self.assertEqual(len(candidate['concepts']), 109)
        self.assertEqual(candidate['questions'], original['questions'])
        for old, new in zip(original['concepts'], candidate['concepts']):
            self.assertEqual(old, {k:v for k,v in new.items() if k != 'presentation'})
            p = new['presentation']
            self.assertLessEqual(len(p['definition']), 260)
            self.assertTrue(all(s['text'].strip() for s in p['sections']))
        for bad in [dict(candidate['concepts'][0]['presentation'], sections=[{'heading':'x','text':''}]),
                    dict(candidate['concepts'][0]['presentation'], version=True),
                    dict(candidate['concepts'][0]['presentation'], definition='x'*261)]:
            p = copy.deepcopy(candidate); p['concepts'][0]['presentation'] = bad
            with self.assertRaises(ValueError): catalog.validate(p)
        p=copy.deepcopy(candidate);p['concepts'][0]['presentation']['sections']=[]
        del p['concepts'][0]['presentation']['interview_answer']
        catalog.validate(p)  # Neither optional sections nor an answer are forced.

    def test_representative_semantics_and_shared_payload(self):
        self.install();s=Store(self.path)
        rows = interview.authored()
        for cid, kind in [('data-leakage','phenomenon'),('deadlock','phenomenon'),('stack','structure'),
                          ('tcp-udp','comparison'),('authentication','principle'),('dns','mechanism'),('sql-join','technique')]:
            with self.subTest(cid=cid):
                t=s.theory(cid); detail=dictionary.detail(cid,s.dictionary_entries(),s.THEORY,s.LESSONS)
                self.assertEqual(t['presentation'], detail['presentation'])
                self.assertEqual(t['presentation']['type'], kind)
                self.assertEqual(t['presentation'],rows[cid])
        self.assertIn('원인과 예방',str(rows['data-leakage']))
        self.assertIn('LIFO',rows['stack']['definition'])
        self.assertIn('FIFO',rows['queue']['definition'])
        self.assertIn('원인과 예방',tutor.local_explain('data-leakage','usage',s)['label'])
        self.assertIn(rows['data-leakage']['definition'], tutor.build_input('data-leakage','설명해줘',[],s))

    def test_exact_history_questions_and_fsrs_preserved_and_idempotent(self):
        before=tables(self.path);result=self.install();after=tables(self.path)
        self.assertEqual(result['changed'],109)
        for t in before:
            if t not in ('content_concepts','content_revisions','content_imports'):
                self.assertEqual(before[t],after[t],t)
        for t in ('content_revisions','content_imports'):
            self.assertTrue(all(row in after[t] for row in before[t]))
        self.assertEqual(len(after['content_questions']),681)
        self.assertEqual(len(after['content_revisions'])-len(before['content_revisions']),109)
        self.assertEqual(self.install()['changed'],0)
        self.assertEqual(after,tables(self.path))
        s=Store(self.path)
        self.assertEqual(s.settings()['daily_new_limit'],5)
        self.assertEqual(before['attempts'],tables(self.path)['attempts'])

    def test_stale_basis_rejected_atomically(self):
        before=tables(self.path)
        with self.assertRaisesRegex(ValueError,'changed'): interview.apply(self.path,'stale')
        self.assertEqual(before,tables(self.path))

    def test_fundamentals_priority_still_respects_prerequisites(self):
        p=interview.plan(catalog.load_seed())
        for c in p['concepts']:c['factual_review']['status']='legacy_unreviewed'
        cards={c['id']:dict(level=1,reviews=0) for c in p['concepts']}
        ids=catalog.select_new(p,cards,set())
        self.assertTrue(ids)
        self.assertNotIn('deadlock',ids)  # mutex gate remains
        categories={c['id']:c['category'] for c in p['concepts']}
        self.assertNotIn(categories[ids[0]],('Machine Learning','Generative AI','Physical AI'))

    def test_metadata_portability_full_and_content_and_learner(self):
        self.install();s=Store(self.path)
        for scope in ('full','content','learner'):
            with self.subTest(scope=scope):
                blob=backup.build(s,'json',scope)[0]
                _,data=backup.parse_archive(blob)
                if scope!='learner':
                    self.assertEqual(len([c for c in data['content_extension']['catalog']['concepts'] if 'presentation' in c]),109)
                target=Path(self.tmp.name)/(scope+'.sqlite3')
                with closing(sqlite3.connect(BASE.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(target)) as dst:src.backup(dst)
                t=Store(target)
                if scope=='learner':
                    with t.connect() as db:basis=interview.digest(catalog.snapshot(db))
                    interview.apply(target,basis); t=Store(target)
                pv=backup.preview(t,blob)
                self.assertFalse(pv['merge']['prefer_backup']['blocked'],pv)
                backup.apply(t,pv['preview_id'],'merge','prefer_backup')
                self.assertEqual(t.theory('deadlock')['presentation'],s.theory('deadlock')['presentation'])
                self.assertEqual(tables(target)['attempts'],tables(self.path)['attempts'])
                self.assertEqual(tables(target)['content_questions'],tables(self.path)['content_questions'])

    def test_mock_grading_levels_and_no_regrade(self):
        self.install();s=Store(self.path);before=tables(self.path)['attempts']
        # Mock outputs verify the future rubric and transport contract, not model calibration.
        for level in (1,2,3,4):
            packet=dict(question='스택이 무엇이고 왜 쓰나요? 간단한 예를 드세요.',rubric='LIFO',answer='학습자 설명')
            text=grading.build_input(packet)
            self.assertIn('자기 말로',text);self.assertIn('무관한 상세 지식 누락',text)
            self.assertEqual(grading.parse_grade(json.dumps(dict(level=level,feedback='모의 평가')))[0],level)
        pending=s.pending()
        if pending:
            self.assertIn('간단한 예시',pending[0]['prompt'])
        self.assertEqual(before,tables(self.path)['attempts'])

    def test_mock_generation_receives_interview_contract(self):
        from verify_refill import RefillTests
        fixture=RefillTests('test_generation_is_inert_bounded_pending_and_usage_separate')
        fixture.setUp()
        try:
            package=fixture.package()
            package['concepts'][0]['presentation']=interview.authored()['transaction']
            fixture.output=json.dumps(package)
            result=fixture.generate()
            self.assertEqual(result['package']['concepts'][0]['presentation'],package['concepts'][0]['presentation'])
            self.assertEqual(len(fixture.calls),1)
            sent=json.dumps(fixture.calls[0],ensure_ascii=False)
            self.assertIn('breadth over expert depth',sent)
            self.assertIn('causes/prevention',sent)
            self.assertIn('foundational-interview',sent)
        finally:
            fixture.doCleanups()


def tearDownModule():
    testguard.assert_real_db_unchanged()


if __name__=='__main__':unittest.main()
