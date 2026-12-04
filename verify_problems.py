"""Unified Problems regressions. Synthetic databases only; no AI calls."""
import testguard
import json
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from fsrs import Card, State
import store as module
from store import Store, ROOT, KST
from ux_fixtures import seed_legacy


class Problems(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='problems-', dir=ROOT/'data')
        self.path = Path(self.tmp.name)/'fixture.sqlite3'
        self.clock = datetime(2026, 12, 4, 3, tzinfo=timezone.utc)
        self.mock = patch.object(module, 'now', side_effect=lambda: self.clock)
        self.mock.start()
        self.s = Store(self.path)

    def tearDown(self):
        self.mock.stop()
        self.tmp.cleanup()
        testguard.assert_real_db_unchanged()

    def theory(self):
        state = self.s.study_state()
        while state['stage'] == 'theory':
            state = self.s.batch_theory(state['batch']['id'], state['theory']['concept_id'], 'understood')
        return state

    def learned(self, cid, days, level=1):
        card = Card(state=State.Review,step=None,stability=5,difficulty=5); card.due = self.clock-timedelta(days=days)
        with self.s.connect() as db:
            db.execute('UPDATE cards SET reviews=1,first_seen=?,level=?,fsrs=? WHERE id=?',
                       ((self.clock-timedelta(days=10)).isoformat(), level, card.to_json(), cid))

    def answer(self, state):
        a = state['attempt']
        if a['kind'] == 'mcq':
            with self.s.connect() as db:
                row=db.execute('SELECT * FROM attempts WHERE id=?',(a['id'],)).fetchone()
                correct=self.s._attempt_lesson(row)['correct']
            self.s.answer(a['id'], correct)
        else:
            self.s.answer(a['id'], 'Synthetic answer')
            self.s.evaluate(a['id'], 3, 'Synthetic evaluation')

    def test_order_backlog_reload_counts_and_no_daily_duplicates(self):
        self.learned('http', 8); self.learned('dns', 3); self.learned('tcp-udp', 0)
        gate = self.theory()
        state = self.s.problem_state()
        self.assertEqual(state['kind'], 'new')
        self.assertEqual(state['counts']['new'], 5)
        self.assertEqual((state['counts']['overdue'],state['counts']['today']), (2,1))
        self.assertEqual(Store(self.path).problem_state()['attempt']['id'], state['attempt']['id'])
        seen = []
        while state['stage'] == 'quiz':
            seen.append((state['kind'], state['attempt']['concept_id']))
            self.answer(state)
            state = Store(self.path).problem_state()
        self.assertEqual([k for k,c in seen], ['new']*5+['overdue']*2+['today'])
        self.assertEqual([c for k,c in seen][-3:], ['http','dns','tcp-udp'])
        self.assertEqual(len(set(c for k,c in seen)),len(seen))
        self.assertEqual(state['counts']['waiting'],5)
        self.assertEqual(state['stage'],'waiting')
        self.assertFalse(state['extra_allowed'])
        # A due review is no longer suppressed just because it was graded today.
        self.learned('http', 0)
        self.assertEqual(self.s.problem_state()['attempt']['concept_id'],'http')
        self.clock += timedelta(days=4)
        self.assertEqual(self.s.problem_state()['attempt']['concept_id'], 'http')

    def test_previous_learned_batch_not_dropped_and_today_first(self):
        old = self.theory()['batch']['id']
        first = self.s.problem_state(); self.answer(first)
        self.clock += timedelta(days=3)
        new = self.theory()['batch']['id']
        self.assertNotEqual(old,new)
        self.assertEqual(self.s.problem_state()['batch']['id'],new)
        self.assertEqual(self.s.stats()['problems']['new'],9)
        ids=[]
        while True:
            state=self.s.problem_state()
            if state['stage']!='quiz':break
            ids.append(state.get('batch',{}).get('id')); self.answer(state)
        self.assertEqual(ids[:5],[new]*5)
        self.assertEqual(ids[5:9],[old]*4)

    def test_pending_failed_grading_resume_rollover_and_immutable_history(self):
        self.learned('http',4,3)
        state=self.s.problem_state(); a=state['attempt']
        pending=self.s.answer(a['id'],'Synthetic answer')
        self.assertEqual(pending['status'],'pending')
        before=self.s.history()
        self.clock += timedelta(days=2)
        state=Store(self.path).problem_state()
        self.assertEqual(state['attempt']['id'],a['id'])
        self.assertEqual((state['counts']['pending'],state['counts']['remaining']),(1,0))
        with self.assertRaises(ValueError):self.s.evaluate(a['id'],5,'invalid')
        self.assertEqual(self.s.history(),before)
        self.s.evaluate(a['id'],3,'Synthetic evaluation')
        self.assertEqual(self.s.stats()['problems']['pending'],0)
        self.assertEqual(self.s.problem_state()['stage'],'done')

    def test_incomplete_theory_allows_due_and_never_unlocks_partial_batch(self):
        self.learned('http',2)
        s=self.s.study_state()
        self.s.batch_theory(s['batch']['id'],s['theory']['concept_id'],'understood')
        q=self.s.problem_state()
        self.assertEqual(q['attempt']['concept_id'],'http')
        self.assertTrue(q['counts']['theory_incomplete'])
        self.answer(q)
        done=self.s.problem_state()
        self.assertFalse(done['extra_allowed'])
        self.assertEqual(done['counts']['total'],0)
        self.assertEqual(self.s.study_state()['stage'],'theory')

    def test_kst_midnight_overdue_and_no_backlog_cap(self):
        self.clock=datetime(2026,12,3,15,1,tzinfo=timezone.utc)
        for i,lesson in enumerate(self.s.LESSONS[:15]):self.learned(lesson['id'],i+1)
        state=self.s.problem_state()
        self.assertEqual(state['counts']['overdue'],15)
        self.assertEqual(state['counts']['day'],'2026-12-04')
        # 23:59 KST yesterday is overdue, even though UTC date is today.
        with self.s.connect() as db:
            card=Card(state=State.Review,step=None,stability=5,difficulty=5);card.due=self.clock-timedelta(minutes=2)
            db.execute("UPDATE cards SET fsrs=? WHERE id='http'",(card.to_json(),))
        self.assertEqual(self.s.stats()['problems']['overdue'],15)

    def test_fresh_legacy_and_http_contract(self):
        self.assertEqual(self.s.problem_state()['stage'],'done')
        self.assertEqual(self.s.stats()['problems']['total'],0)
        legacy=Path(self.tmp.name)/'legacy.sqlite3';seed_legacy(legacy)
        self.s=Store(legacy)
        before=self.s.history()
        self.assertEqual(self.s.problem_state()['stage'],'done')
        self.theory()
        q=self.s.problem_state()
        self.assertEqual(q['attempt']['id'],'old-http')
        self.assertEqual(self.s.history(),before)
        import server
        from fastapi.testclient import TestClient
        previous=server.store;server.store=self.s
        try:
            # API routes need no MCP startup. Its process-wide manager is single-use;
            # close the HTTP client without consuming the shared application lifespan.
            with closing(TestClient(server.app,base_url='http://127.0.0.1')) as client:
                self.assertEqual(client.post('/api/problems',json={}).json()['attempt']['id'],'old-http')
                self.assertIn('problems',client.get('/api/stats').json())
        finally:server.store=previous


if __name__=='__main__':unittest.main()
