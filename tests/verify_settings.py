"""Settings and real intraday FSRS regression tests; synthetic DBs and clock only."""
import testguard
import json
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from fsrs import Card, State
from fastapi.testclient import TestClient
import backup
import server
import store as module
from store import Store, ROOT, SETTING_DEFAULTS
from ux_fixtures import seed_legacy


class SettingsRelearning(unittest.TestCase):
    def setUp(self):
        self.directory = ROOT/'data'/('settings-test-'+uuid.uuid4().hex)
        self.directory.mkdir()
        self.clock = datetime(2026,12,4,3,tzinfo=timezone.utc)
        self.mock = patch.object(module,'now',side_effect=lambda:self.clock)
        self.mock.start()
        self.s = Store(self.directory/'fresh.sqlite3')

    def tearDown(self):
        self.mock.stop()
        testguard.assert_real_db_unchanged()

    def learned(self,cid,days=2,level=1):
        card=Card(state=State.Review,step=None,stability=5,difficulty=5)
        card.due=self.clock-timedelta(days=days)
        card.last_review=self.clock-timedelta(days=10)
        with self.s.connect() as db:
            db.execute('UPDATE cards SET fsrs=?,reviews=1,first_seen=?,last_review=?,level=? WHERE id=?',
                       (card.to_json(),card.last_review.isoformat(),card.last_review.isoformat(),level,cid))

    def grade(self,state,level=3):
        a=state['attempt']
        if a['kind']=='mcq':
            with self.s.connect() as db:
                row=db.execute('SELECT * FROM attempts WHERE id=?',(a['id'],)).fetchone()
                right=self.s._attempt_lesson(row)['correct']
            return self.s.answer(a['id'],right if level==3 else (right+1)%4)
        self.s.answer(a['id'],'Synthetic answer')
        return self.s.evaluate(a['id'],level,'Synthetic feedback')

    def theory(self):
        st=self.s.study_state()
        while st['stage']=='theory':
            st=self.s.batch_theory(st['batch']['id'],st['theory']['concept_id'],'understood')
        return st

    def test_settings_bounds_api_persistence_reset_and_batch(self):
        self.assertEqual(self.s.settings(),SETTING_DEFAULTS)
        with self.assertRaises(ValueError):self.s.save_settings(dict(daily_new_limit=1))  # review limit required
        for n,r in [(-1,None),(31,None),(True,None),(1,0),(1,1001),(1,True),(1,2.5)]:
            with self.assertRaises(ValueError):self.s.save_settings(dict(daily_new_limit=n,daily_review_limit=r))
        self.s.save_settings(dict(daily_review_limit=2))
        self.assertEqual(self.s.settings(),dict(daily_new_limit=5,daily_review_limit=2))
        self.s.save_settings(dict(daily_new_limit=0,daily_review_limit=None))  # legacy key: validated, ignored
        initial=self.s.study_state();self.assertEqual(initial['batch']['total'],5)
        self.s.save_settings(dict(daily_new_limit=1,daily_review_limit=3))
        self.assertEqual(Store(self.s.path).study_state()['batch']['id'],initial['batch']['id'])
        self.assertEqual(Store(self.s.path).study_state()['batch']['total'],5)
        with patch.object(server,'store',self.s):
            client=TestClient(server.app)
            self.assertEqual(client.get('/api/settings').json(),dict(daily_new_limit=5,daily_review_limit=3))
            self.assertEqual(client.post('/api/settings',json=dict(daily_review_limit=4)).json()['daily_review_limit'],4)
            for body in [dict(daily_new_limit=2,daily_review_limit=False),dict(daily_new_limit=1,daily_review_limit=None,retention=.8)]:
                self.assertEqual(client.post('/api/settings',json=body).status_code,422)
            self.assertEqual(client.post('/api/settings',json=dict(daily_new_limit=30,daily_review_limit=1000)).status_code,200)
            self.assertEqual(client.post('/api/settings/reset',json={}).json(),SETTING_DEFAULTS)

    def test_again_interleaving_delay_repeated_again_good_and_idempotency(self):
        self.learned('http',5);self.learned('dns',2)
        first=self.s.problem_state();failed=self.grade(first,1)
        due=datetime.fromisoformat(failed['due'])
        self.assertEqual(due-self.clock,timedelta(minutes=10))
        self.assertEqual(self.s.get_attempt(failed['id'])['due'],failed['due'])
        # Same transport retry cannot make another grade.
        self.s.answer(failed['id'],int(failed['answer']))
        self.assertEqual(self.s.stats()['graded'],1)
        next_st=self.s.problem_state();self.assertEqual(next_st['attempt']['concept_id'],'dns')
        self.grade(next_st)
        wait=Store(self.s.path).problem_state()
        self.assertEqual(wait['stage'],'waiting');self.assertFalse(wait['done'])
        self.assertEqual(wait['next_due'],failed['due'])
        self.assertFalse(wait['extra_allowed'])
        self.clock=due-timedelta(seconds=1)
        self.assertEqual(self.s.problem_state()['stage'],'waiting')
        self.clock=due
        again=self.s.problem_state();self.assertNotEqual(again['attempt']['id'],failed['id'])
        self.assertEqual(Store(self.s.path).problem_state()['attempt']['id'],again['attempt']['id'])
        failed2=self.grade(again,1)
        self.assertEqual(self.s.problem_state()['stage'],'waiting')
        self.clock=datetime.fromisoformat(failed2['due'])
        passed=self.grade(self.s.problem_state(),3)
        self.assertGreater(datetime.fromisoformat(passed['due'])-self.clock,timedelta(hours=1))
        self.assertEqual(self.s.problem_state()['stage'],'done')

    def test_learning_steps_new_first_no_starvation_and_future_batch(self):
        self.s.save_settings(dict(daily_review_limit=1))
        self.learned('http',7);self.learned('dns',3)
        self.theory()
        first=self.s.problem_state();self.assertEqual(first['kind'],'new')
        failed=self.grade(first,1)
        self.clock+=timedelta(minutes=2)
        second=self.s.problem_state();self.assertEqual(second['kind'],'new');self.grade(second)
        for _ in range(3):  # the fixed batch holds 5 new concepts; all of them precede reviews
            nxt=self.s.problem_state();self.assertEqual(nxt['kind'],'new');self.grade(nxt)
        review=self.s.problem_state();self.assertEqual(review['kind'],'overdue');self.grade(review,1)
        st=self.s.problem_state();self.assertEqual(st['kind'],'relearning')
        self.assertEqual(st['attempt']['concept_id'],first['attempt']['concept_id'])
        self.grade(st)
        waiting=self.s.problem_state()
        self.assertEqual(waiting['stage'],'waiting');self.assertEqual(waiting['counts']['deferred'],1)
        self.assertEqual(waiting['counts']['overdue'],1)

    def test_cap_prospective_resume_pending_rollover_and_all_levels(self):
        self.s.save_settings(dict(daily_new_limit=0,daily_review_limit=1))
        self.learned('http',6,3);self.learned('dns',4);self.learned('tcp-udp',1)
        st=self.s.problem_state();a=st['attempt']
        self.s.answer(a['id'],'Synthetic pending')
        self.s.save_settings(dict(daily_new_limit=0,daily_review_limit=1))
        self.assertEqual(self.s.problem_state()['attempt']['id'],a['id'])
        result=self.s.evaluate(a['id'],1,'Synthetic feedback')
        self.assertEqual(self.s.evaluate(a['id'],1,'Synthetic feedback')['due'],result['due'])
        limited=self.s.problem_state();self.assertEqual(limited['stage'],'waiting')
        self.assertEqual(limited['counts']['deferred'],2)
        self.clock=datetime.fromisoformat(result['due'])
        passed=self.grade(self.s.problem_state(),3)
        self.assertEqual(passed['level'],3)
        limited=self.s.problem_state();self.assertEqual(limited['stage'],'limited')
        self.assertEqual(limited['counts']['remaining'],2)
        self.s.save_settings(dict(daily_new_limit=0,daily_review_limit=2))
        self.assertEqual(self.s.problem_state()['attempt']['concept_id'],'dns')
        self.clock+=timedelta(days=1)
        self.assertEqual(Store(self.s.path).problem_state()['attempt']['concept_id'],'dns')
        self.grade(self.s.problem_state())
        self.assertEqual(self.s.problem_state()['attempt']['concept_id'],'tcp-udp')

    def test_written_hard_and_easy_use_library_ratings(self):
        for cid,level in [('http',2),('dns',4)]:
            self.learned(cid,2,3)
            a=self.s.next_question(True,cid,'written')
            self.s.answer(a['id'],'Synthetic answer')
            result=self.s.evaluate(a['id'],level,'Synthetic feedback')
            self.assertEqual(json.loads(result['fsrs_log'])['rating'],level)
            self.assertEqual(result['level'],level)

    def test_legacy_and_settings_archives_pending_restore(self):
        path=self.directory/'legacy.sqlite3';seed_legacy(path)
        legacy=Store(path)
        with legacy.connect() as db:
            history=[tuple(r) for r in db.execute("SELECT id,answer,status,level,feedback,completed FROM attempts ORDER BY id")]
        with legacy.connect() as db:db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('daily_new_limit','10')")
        legacy.save_settings(dict(daily_review_limit=4))
        self.assertEqual(Store(path).settings(),dict(daily_new_limit=5,daily_review_limit=4))
        with legacy.connect() as db:self.assertEqual(db.execute("SELECT value FROM settings WHERE key='daily_new_limit'").fetchone()[0],'10')
        with legacy.connect() as db:
            self.assertEqual(history,[tuple(r) for r in db.execute("SELECT id,answer,status,level,feedback,completed FROM attempts ORDER BY id")])
        self.learned('http',2,3)
        st=self.s.problem_state();self.s.answer(st['attempt']['id'],'Synthetic pending')
        self.s.save_settings(dict(daily_new_limit=7,daily_review_limit=9))
        for scope in ('learner','full'):
            blob=backup.build(self.s,'json',scope)[0]
            target=Store(self.directory/(scope+'.sqlite3'))
            preview=backup.preview(target,blob)
            backup.apply(target,preview['preview_id'],'restore','prefer_backup',confirm=True)
            self.assertEqual(target.settings(),self.s.settings())
            self.assertEqual(target.problem_state()['attempt']['id'],st['attempt']['id'])
            self.assertEqual(target.pending(),self.s.pending())
        old=backup.snapshot(self.s);old['settings']={'daily_new_limit':5}
        self.assertEqual(backup.validate_data(old,6)['settings'],SETTING_DEFAULTS)
        old_blob=backup.canonical(dict(manifest=backup.make_manifest(old),data=old))
        self.assertEqual(backup.parse_archive(old_blob)[1]['settings'],SETTING_DEFAULTS)

    def test_pending_midnight_and_short_step_across_midnight(self):
        self.clock=datetime(2026,12,4,14,59,tzinfo=timezone.utc)
        self.learned('http',4,3)
        st=self.s.problem_state();a=st['attempt']
        self.s.answer(a['id'],'Synthetic pending')
        self.clock+=timedelta(minutes=2)
        self.assertEqual(Store(self.s.path).problem_state()['attempt']['id'],a['id'])
        failed=self.s.evaluate(a['id'],1,'Synthetic feedback')
        self.s.save_settings(dict(daily_new_limit=0,daily_review_limit=1))
        self.assertEqual(self.s.problem_state()['stage'],'waiting')
        self.clock=datetime.fromisoformat(failed['due'])
        again=self.s.problem_state()
        self.assertEqual(again['kind'],'relearning')
        self.assertEqual(again['counts']['day'],'2026-12-05')
        self.assertEqual(again['counts']['review_admitted'],0)


if __name__=='__main__':unittest.main()
