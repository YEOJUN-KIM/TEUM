"""Theory/Problems separation regressions. Only synthetic temporary DBs; no inference."""
import json
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import testguard  # must precede server/store
from fsrs import Card
from content import BY_ID, LESSONS
from store import Store, ROOT, now


from ux_fixtures import seed_legacy


class Separation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='verify-ux-',dir=ROOT/'data')
        self.path=Path(self.tmp.name)/'ux.sqlite3'

    def tearDown(self):
        self.tmp.cleanup()
        testguard.assert_real_db_unchanged()

    def snapshot(self, store, table):
        with store.connect() as db:
            return [tuple(r) for r in db.execute('SELECT * FROM '+table+' ORDER BY 1')]

    def finish_theory(self, store):
        s=store.study_state()
        while s['stage']=='theory':
            s=store.batch_theory(s['batch']['id'],s['theory']['concept_id'],'understood')
        return s

    def test_representative_legacy_default_and_resume_preserve_all_history(self):
        seed_legacy(self.path)
        store=Store(self.path)
        self.assertEqual((store.stats()['new'],store.stats()['due']),(19,0))
        cards=self.snapshot(store,'cards'); attempts=self.snapshot(store,'attempts')
        self.assertEqual(len(cards),20); self.assertEqual(len(attempts),4)
        s=store.study_state()
        self.assertEqual((s['stage'],s['theory']['concept_id']),('theory','http'))
        self.assertEqual(Store(self.path).study_state()['stage'],'theory')
        self.assertNotIn('attempt',s)
        self.assertEqual(store.problem_state('review')['stage'],'done')
        gate=self.finish_theory(store)
        self.assertEqual(gate['stage'],'quiz_gate')
        self.assertEqual(store.stats()['daily_theory_done'],5)
        self.assertEqual(self.snapshot(store,'cards'),cards)
        self.assertEqual(self.snapshot(store,'attempts'),attempts)
        q=store.batch_start_quiz(gate['batch']['id'])
        self.assertEqual(q['attempt']['id'],'old-http')
        self.assertEqual(Store(self.path).study_state()['stage'],'quiz_gate')
        self.assertEqual(Store(self.path).problem_state()['attempt']['id'],'old-http')

    def test_fresh_review_extra_never_offer_seeded_unlearned(self):
        store=Store(self.path)
        self.assertEqual(store.problem_state('review')['stage'],'done')
        self.assertEqual(store.extra_status()['available'],{'review':0,'applied':0})
        with self.assertRaises(ValueError): store.extra_start(1,'new')
        s=store.study_state()
        with self.assertRaises(ValueError): store.batch_start_quiz(s['batch']['id'])
        gate=self.finish_theory(store)
        q=store.batch_start_quiz(gate['batch']['id'])
        n=0
        while q['stage']=='quiz':
            a=q['attempt']; store.answer(a['id'],BY_ID[a['concept_id']]['correct']); n+=1
            self.assertEqual(store.study_state()['stage'],'quiz_gate')
            q=store.problem_state()
        self.assertEqual(n,5)
        self.assertEqual(store.study_state()['batch']['quiz_done'],5)
        self.assertEqual(len(self.snapshot(store,'attempts')),5)
        batch_ids={c['id'] for c in store.study_state()['batch']['concepts']}  # ST-DECK-01: the batch is the default deck's five
        self.assertTrue(all(x[0] in batch_ids for x in self.snapshot(store,'cards') if x[3]))

    def test_due_and_pending_are_explicit_and_today_never_grades(self):
        store=Store(self.path)
        a=store.next_question(True,'http','mcq'); store.answer(a['id'],1)
        with store.connect() as db:
            card=Card();card.due=now()-timedelta(days=1)
            db.execute("UPDATE cards SET fsrs=? WHERE id='http'",(card.to_json(),))
            db.execute("UPDATE attempts SET completed='2000-01-01T00:00:00+00:00' WHERE id=?",(a['id'],))
        cards=self.snapshot(store,'cards')
        self.assertEqual(store.study_state()['stage'],'theory')
        r=store.problem_state('review')
        self.assertEqual(r['attempt']['concept_id'],'http')
        self.assertEqual(store.study_state()['stage'],'theory')
        self.assertEqual(self.snapshot(store,'cards'),cards)

    def test_legacy_pending_is_preserved_without_replacing_today(self):
        seed_legacy(self.path)
        store=Store(self.path)
        with store.connect() as db:
            db.execute("UPDATE attempts SET kind='written',status='pending',answer='기존 답변' WHERE id='old-http'")
        attempts=self.snapshot(store,'attempts');cards=self.snapshot(store,'cards')
        for _ in range(2): self.assertEqual(Store(self.path).study_state()['stage'],'theory')
        gate=self.finish_theory(store)
        # Pending grading never blocks ready work; the original row stays exact.
        self.assertEqual(self.snapshot(store,'attempts'),attempts)
        self.assertEqual(self.snapshot(store,'cards'),cards)
        q=store.problem_state('review')
        self.assertNotEqual(q['attempt']['id'],'old-http')
        self.assertEqual(q['attempt']['status'],'open')
        ready_id=q['attempt']['id']
        q=store.batch_start_quiz(gate['batch']['id'])
        self.assertEqual(q['attempt']['id'],ready_id)  # resume before creating another
        self.assertEqual(store.study_state()['stage'],'quiz_gate')
        while q['attempt']['status']=='open':
            a=q['attempt']
            with store.connect() as db:
                row=db.execute('SELECT * FROM attempts WHERE id=?',(a['id'],)).fetchone()
                correct=store._attempt_lesson(row)['correct']
            store.answer(a['id'],correct)
            q=store.problem_state()
        self.assertEqual((q['attempt']['id'],q['attempt']['status']),('old-http','pending'))
        original=next(r for r in attempts if r[0]=='old-http')
        self.assertEqual(next(r for r in self.snapshot(store,'attempts') if r[0]=='old-http'),original)
        # Completing other work must never grade the pending card.
        self.assertEqual(next(r for r in self.snapshot(store,'cards') if r[0]=='http'),
                         next(r for r in cards if r[0]=='http'))

    def test_http_default_and_legacy_questions_are_separate(self):
        import server
        from fastapi.testclient import TestClient
        previous=server.store; server.store=Store(self.path)
        try:
            c=TestClient(server.app,base_url='http://127.0.0.1')
            a=c.post('/api/next',json={'practice':True,'concept_id':'http','kind':'mcq'}).json()
            self.assertIn('question',a)
            for _ in range(2):
                s=c.post('/api/study',json={}).json()
                self.assertEqual(s['stage'],'theory');self.assertNotIn('attempt',s)
            self.assertEqual(c.post('/api/problems',json={'mode':'review'}).json()['stage'],'done')
            self.assertEqual(c.post('/api/problems',json={'mode':'invalid'}).status_code,422)
        finally:
            server.store=previous


class HiddenLevelLabelTest(unittest.TestCase):
    def test_result_ui_hides_level_label_keeps_correctness_and_feedback(self):
        js=(ROOT/'app'/'static'/'app.js').read_text(encoding='utf-8')
        line=next(l for l in js.splitlines() if "a.status==='graded'" in l and "'feedback'" in l)
        self.assertNotIn('level_label',line)
        self.assertIn('정답이에요',line); self.assertIn('오답이에요',line); self.assertIn('a.feedback',line)


if __name__=='__main__': unittest.main()
