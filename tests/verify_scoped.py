"""Scoped roadmap validation: isolated disposable databases, no inference."""
import copy
import json
import sqlite3
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import testguard
import backup
import catalog
import portable
import question_import
import refill
import reviewed_update
import seedreview
from store import ROOT, APP, Store, SCHEMA_VERSION


def tearDownModule():
    testguard.assert_real_db_unchanged()


class Scoped(unittest.TestCase):
    def setUp(self):
        self.directory = ROOT/'data'/('scoped-test-'+uuid.uuid4().hex)
        self.directory.mkdir()
        self.s = self.store('source')

    def store(self,name):
        return Store(self.directory/(name+'.sqlite3'))

    def fixture(self):
        state=self.s.study_state()
        with self.s.connect() as db:
            items=[dict(r) for r in db.execute('SELECT * FROM batch_items WHERE batch_id=? ORDER BY pos',(state['batch']['id'],))]
        for item in items:
            self.s.batch_theory(state['batch']['id'],item['concept_id'],'understood')
        self.s.batch_start_quiz(state['batch']['id'])
        self.s.problem_state()
        self.s.add_tutor_note('http','Synthetic fixture question','Synthetic fixture answer')
        self.s.record_usage('tutor','fixture-model',True,12,dict(input_tokens=2,output_tokens=3))
        p=json.loads((APP / 'seeds/question-import.synthetic.json').read_text(encoding='utf-8'))
        with self.s.connect() as db:
            pv=question_import.preview_db(db,p,True)
        question_import.apply(self.s,p,pv['sha256'],'fixture reviewer',
            {r['id']:dict(single_correct=True,evidence='Synthetic review: distinguish colliding keys; discarding data or replacing unrelated keys is incorrect.') for r in p['items']},True,True)

    def archive(self,scope='full',fmt='json'):
        return backup.build(self.s,fmt,scope)[0]

    def import_archive(self,target,blob,mode='merge',policy='keep_local',**kw):
        p=backup.preview(target,blob)
        return backup.apply(target,p['preview_id'],mode,policy,confirm=mode=='restore',**kw)

    def encode(self,data):
        return backup.canonical(dict(manifest=backup.make_manifest(data),data=data))

    def test_all_three_scopes_json_zip_and_dedup(self):
        self.fixture()
        for scope in portable.SCOPES:
            for fmt in ('zip','json'):
                with self.subTest(scope=scope,fmt=fmt):
                    target=self.store(scope+fmt)
                    before=backup.snapshot(target)
                    blob=self.archive(scope,fmt)
                    _,data=backup.parse_archive(blob)
                    self.assertEqual(data['portable_extension']['scope'],scope)
                    if scope=='learner':self.assertNotIn('content_extension',data)
                    if scope=='content':self.assertTrue(all(not data[t] for t in backup.TABLES))
                    self.import_archive(target,blob,'restore')
                    after=portable.snapshot(target,'full')
                    if scope=='content':
                        self.assertEqual(backup.snapshot(target)['attempts'],before['attempts'])
                    else:
                        for t in backup.TABLES:self.assertEqual(after[t],portable.snapshot(self.s,'full')[t])
                        for t in portable.LEARNER:self.assertEqual(after['portable_extension']['tables'][t],portable.snapshot(self.s,'full')['portable_extension']['tables'][t])
                    self.import_archive(target,blob)
                    again=portable.snapshot(target,'full')
                    self.assertEqual(again,after)

    def test_original_cards_preserved_on_content_import(self):
        self.approve('os-process')
        t=self.store('target')
        before=backup.snapshot(t)
        self.import_archive(t,self.archive('content'),policy='prefer_backup')
        after=backup.snapshot(t)
        self.assertTrue(all(r in after['cards'] for r in before['cards']))
        self.assertEqual(before['attempts'],after['attempts'])

    def approve(self,cid):
        c=next(c for c in self.s.content_package['concepts'] if c['id']==cid)
        if catalog.is_active(c):return
        for pid in c['prerequisites']:self.approve(pid)
        p=seedreview.preview(self.s,cid)
        seedreview.activate(self.s,cid,p['sha256'],'synthetic reviewer',
            'Fixture review: verify the exact theory and prerequisite behavior before allowing learner access.',{},
            {q['id']:'Fixture review: check exact '+q['kind']+' prompt and rubric: '+q['rubric'] for q in p['questions']},True)

    def test_cross_pc_missing_content_warns_and_blocks_until_content_imported(self):
        self.approve('os-process')
        a=self.s.next_question(True,'os-process','mcq')
        blob=self.archive('learner'); t=self.store('other-pc')
        before=portable.snapshot(t,'full')
        p=backup.preview(t,blob)
        self.assertTrue(any('os-process' in w for w in p['warnings']))
        with self.assertRaisesRegex(ValueError,'content first'):
            backup.apply(t,p['preview_id'],'merge','keep_local')
        self.assertEqual(portable.snapshot(t,'full'),before)
        self.import_archive(t,self.archive('content'),policy='prefer_backup')
        self.import_archive(t,blob)
        self.assertEqual(t.get_attempt(a['id']),a)

    def test_stale_preview_and_expiry(self):
        blob=self.archive(); t=self.store('target')
        p=backup.preview(t,blob)
        t.study_state()
        with self.assertRaisesRegex(ValueError,'changed'):
            backup.apply(t,p['preview_id'],'merge','keep_local')
        p=backup.preview(t,blob)
        backup._PREVIEWS[p['preview_id']]['expires']=0
        with self.assertRaisesRegex(ValueError,'expired'):
            backup.apply(t,p['preview_id'],'merge','keep_local')

    def test_atomic_rollback_all_scopes_and_modes(self):
        self.fixture()
        for scope in portable.SCOPES:
            for mode in ('merge','restore'):
                t=self.store(scope+mode); before=portable.snapshot(t,'full')
                saved_before=set(t.backup_dir.glob('pre-*.zip'))
                p=backup.preview(t,self.archive(scope))
                def fail(step):
                    if step=='before-commit':raise RuntimeError('injected')
                with self.assertRaisesRegex(RuntimeError,'injected'):
                    backup.apply(t,p['preview_id'],mode,'keep_local',True,_fault=fail)
                self.assertEqual(portable.snapshot(t,'full'),before)
                saved_path=(set(t.backup_dir.glob('pre-*.zip'))-saved_before).pop()
                _,saved=backup.parse_archive(saved_path.read_bytes())
                self.assertEqual(saved,before)

    def test_backup_verification_failure_blocks_writes(self):
        t=self.store('target'); before=portable.snapshot(t,'full')
        p=backup.preview(t,self.archive())
        with patch('backup.build_zip',return_value=b'not-a-backup'),self.assertRaises(ValueError):
            backup.apply(t,p['preview_id'],'restore','keep_local',True)
        self.assertEqual(portable.snapshot(t,'full'),before)

    def test_conflict_policy_tutor_notes_and_usage(self):
        self.fixture(); t=self.store('target')
        blob=self.archive(); self.import_archive(t,blob)
        with t.connect() as db:
            db.execute("UPDATE tutor_notes SET answer='locally changed'")
        p=backup.preview(t,blob)
        self.assertGreater(p['merge']['keep_local']['conflict_total'],0)
        backup.apply(t,p['preview_id'],'merge','keep_local')
        self.assertEqual(t.tutor_notes('http')[0]['answer'],'locally changed')
        self.import_archive(t,blob,policy='prefer_backup')
        self.assertEqual(t.tutor_notes('http')[0]['answer'],'Synthetic fixture answer')

    def test_immutable_question_conflict_is_never_overwritten(self):
        data=portable.snapshot(self.s,'full')
        q=data['content_extension']['catalog']['questions'][0]
        q['rubric']+=' Changed historical question'
        data['portable_extension']['dependencies']['questions'][q['id']]['sha256']=portable.digest(q)
        blob=self.encode(data); t=self.store('target')
        p=backup.preview(t,blob)
        for policy in ('keep_local','prefer_backup'):
            self.assertTrue(p['merge'][policy]['blocked'])
            with self.assertRaisesRegex(ValueError,'Immutable question'):
                backup.apply(t,p['preview_id'],'merge',policy)

    def test_malicious_scoped_input(self):
        self.fixture()
        base=portable.snapshot(self.s,'full')
        for attack in ('scope','table','batch','credential','usage','refs','duplicate','deps','audit'):
            with self.subTest(attack=attack):
                d=copy.deepcopy(base); e=d['portable_extension']
                if attack=='scope':e['scope']='other'
                if attack=='table':e['tables']['sqlite_master']=[]
                if attack=='batch':e['tables']['batch_items'][0]['batch_id']='missing'
                if attack=='credential':e['tables']['question_import_receipts'][0]['payload']='{"access_token":"FAKE"}'
                if attack=='usage':e['tables']['usage_log'][0]['token_meta']='FAKE_SECRET'
                if attack=='refs':e['question_refs']['missing']='missing'
                if attack=='duplicate':e['tables']['batch_items'].append(e['tables']['batch_items'][0])
                if attack=='deps':e['dependencies']['concepts'].pop('http')
                if attack=='audit':e['tables']['content_revisions'][0]['payload']='not json'
                with self.assertRaises(ValueError):backup.parse_archive(self.encode(d))

    def test_settings_credentials_and_provider_files_excluded(self):
        with self.s.connect() as db:
            db.execute("INSERT INTO settings VALUES ('access_token','\"FAKE_SECRET\"')")
            db.execute("INSERT INTO settings VALUES ('provider_config','\"FAKE_PROVIDER\"')")
        for scope in portable.SCOPES:
            blob=self.archive(scope)
            self.assertNotIn(b'FAKE_SECRET',blob);self.assertNotIn(b'FAKE_PROVIDER',blob)

    def test_legacy_database_migration_and_scoped_roundtrip(self):
        q=self.s.next_question(True,'http','written'); self.s.answer(q['id'],'Synthetic pending answer')
        with self.s.connect() as db:
            original=[tuple(r) for r in db.execute('SELECT id,answer,status FROM attempts')]
            db.execute('PRAGMA user_version=5')
            db.execute('ALTER TABLE attempts DROP COLUMN variant')
        reopened=Store(self.s.path)
        with reopened.connect() as db:
            self.assertEqual(original,[tuple(r) for r in db.execute('SELECT id,answer,status FROM attempts')])
        self.assertEqual(len(list(reopened.backup_dir.glob('pre-migrate-*.sqlite3'))),1)
        for scope in portable.SCOPES:
            t=self.store('legacy-'+scope)
            self.import_archive(t,self.archive(scope),'restore')
            if scope!='content':self.assertEqual(t.get_attempt(q['id'])['answer'],'Synthetic pending answer')

    def test_http_scope_validation_and_explicit_policy(self):
        import server
        from fastapi.testclient import TestClient
        with patch.object(server,'store',self.s):
            c=TestClient(server.app)
            self.assertEqual(c.get('/api/backup/export?scope=evil').status_code,422)
            raw=c.get('/api/backup/export?scope=full&format=json').content
            p=c.post('/api/backup/preview',content=raw,headers={'Content-Type':'application/octet-stream'}).json()
            self.assertEqual(p['scope'],'full')
            self.assertEqual(c.post('/api/backup/apply',json=dict(preview_id=p['preview_id'],mode='merge')).status_code,422)
            self.assertEqual(c.post('/api/backup/apply',json=dict(preview_id=p['preview_id'],mode='merge',policy='keep_local')).status_code,200)

    def test_remaining_review_exact_payloads_and_correction_gates(self):
        report=json.loads((APP / 'seeds/review/remaining-review.json').read_text(encoding='utf-8'))
        candidate=catalog.load_seed(APP / 'seeds/review/catalog.remaining.candidate.json')
        self.assertEqual(len(report['rows']),7)
        self.assertEqual(len(report['corrections']),29)
        original=backup.snapshot(self.s)
        for row in report['rows']:
            cid=row['concept_id']
            c=next(c for c in candidate['concepts'] if c['id']==cid)
            qs=[q for q in candidate['questions'] if q['concept_id']==cid]
            self.assertEqual(seedreview.digest(dict(concept=c,questions=qs)),row['candidate_payload_sha256'])
            self.assertEqual(set(row['question_reviews']),{q['id'] for q in qs})
            for evidence in row['question_reviews'].values():seedreview._evidence(evidence,'Question')
            if cid=='thread-safety':continue
            p=reviewed_update.preview(self.s,cid)
            with self.assertRaises(ValueError):reviewed_update.apply(self.s,cid,p['sha256'],'fixture','x',True)
            with self.assertRaisesRegex(ValueError,'Stale'):reviewed_update.apply(self.s,cid,'stale','fixture',row['reason'],True)
            reviewed_update.apply(self.s,cid,p['sha256'],'fixture',row['reason'],True)
        self.assertEqual(backup.snapshot(self.s)['cards'],original['cards'])
        self.assertFalse(any(catalog.is_active(c) for c in self.s.content_package['concepts'] if c['id'] in {r['concept_id'] for r in report['rows']}))

    def test_full_preview_reports_incoming_learner_content_mismatch(self):
        self.approve('os-process')
        self.s.next_question(True,'os-process','mcq')
        t=self.store('target')
        p=backup.preview(t,self.archive('full'))
        self.assertTrue(p['merge']['keep_local']['blocked'])
        self.assertFalse(p['merge']['prefer_backup']['blocked'])
        self.assertEqual(p['warnings'],[])

    def test_refill_policy_preview_and_local_provider_settings_survive_restore(self):
        refill.settings(self.s,dict(refill.DEFAULTS,threshold=25))
        t=self.store('target')
        with t.connect() as db:
            db.execute("INSERT INTO settings VALUES ('access_token','\"FAKE_LOCAL_SECRET\"')")
        blob=self.archive('full')
        p=backup.preview(t,blob)
        self.assertEqual(p['merge']['keep_local']['report']['refill_settings']['conflict'],1)
        backup.apply(t,p['preview_id'],'restore','keep_local',True)
        self.assertEqual(refill.settings(t)['threshold'],refill.DEFAULTS['threshold'])
        with t.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='access_token'").fetchone()[0],'"FAKE_LOCAL_SECRET"')
        self.import_archive(t,blob,policy='prefer_backup')
        self.assertEqual(refill.settings(t)['threshold'],25)

    def test_legacy_restore_cannot_leave_dangling_batch_state(self):
        blob=backup.build(self.s,'json')[0]
        self.s.study_state()
        before=portable.snapshot(self.s,'full')
        p=backup.preview(self.s,blob)
        self.assertTrue(p['legacy_restore_blocked'])
        with self.assertRaisesRegex(ValueError,'Legacy archive'):
            backup.apply(self.s,p['preview_id'],'restore',confirm=True)
        self.assertEqual(portable.snapshot(self.s,'full'),before)
        # Legacy merge remains supported and its pre-change backup is now full.
        result=backup.apply(self.s,p['preview_id'],'merge')
        _,saved=backup.parse_archive((self.s.backup_dir/result['auto_backup']).read_bytes())
        self.assertEqual(saved,before)


if __name__=='__main__':unittest.main()
