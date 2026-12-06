"""Isolated browser harness, synthetic records and deterministic clock; never real DB."""
import os
import sys
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from fsrs import Card, State

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
sys.path.insert(0,str(ROOT/'tests'))
directory=ROOT/'data'/('settings-browser-'+uuid.uuid4().hex);directory.mkdir()
path=directory/'fixture.sqlite3'
os.environ['STUDY_DB']=str(path)
import store as module
clock=datetime(2026,12,4,3,tzinfo=timezone.utc)
module.now=lambda:clock
if '--legacy' in sys.argv:
    from ux_fixtures import seed_legacy
    seed_legacy(path)
import server
import uvicorn
s=module.Store(path);server.store=s
s.save_settings(dict(daily_new_limit=2,daily_review_limit=None))
with s.connect() as db:
    # Preserve the legacy open attempt, but regard all previously reviewed cards
    # as ordinary reviews so the synthetic backlog has meaningful categories.
    for cid in ('http','dns','transaction'):
        c=Card(state=State.Review,step=None,stability=5,difficulty=5)
        c.due=clock-timedelta(days=3 if cid=='http' else 1)
        c.last_review=clock-timedelta(days=9)
        db.execute('UPDATE cards SET fsrs=?,reviews=1,level=1,first_seen=?,last_review=? WHERE id=?',
                   (c.to_json(),c.last_review.isoformat(),c.last_review.isoformat(),cid))
    # The legacy open-http carries an obsolete version in that fixture.
    db.execute("UPDATE attempts SET card_version=1 WHERE id='old-http'")
st=s.study_state()
while st['stage']=='theory':st=s.batch_theory(st['batch']['id'],st['theory']['concept_id'],'understood')
port=8804 if '--legacy' in sys.argv else 8803
runner=uvicorn.Server(uvicorn.Config(server.app,host='127.0.0.1',port=port,log_level='warning'))

@server.app.get('/__fixture/answer/{aid}')
def answer(aid:str):
    with s.connect() as db:
        a=db.execute('SELECT * FROM attempts WHERE id=?',(aid,)).fetchone()
        return dict(correct=s._attempt_lesson(a)['correct'],kind=a['kind'])

@server.app.post('/__fixture/advance')
def advance():
    global clock
    clock+=timedelta(minutes=11)
    return dict(now=clock.isoformat())

@server.app.post('/__fixture/stop')
def stop():
    runner.should_exit=True
    return dict(stopped=True)

print('SYNTHETIC SETTINGS',path,port,flush=True)
runner.run()
