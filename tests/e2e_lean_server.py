"""Isolated lean workflow browser fixture. No inference, real DB, or port 8795 access."""
import os
import sys
import threading
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
sys.path.insert(0,str(ROOT/'tests'))
directory=ROOT/'data'/('lean-browser-'+uuid.uuid4().hex)
directory.mkdir()
os.environ['STUDY_DB']=str(directory/'fixture.sqlite3')
import server
import reviewed_update
import seedreview
import catalog
import uvicorn


def approve(cid):
    c=next(c for c in server.store.content_package['concepts'] if c['id']==cid)
    if catalog.is_active(c):return
    for pid in c['prerequisites']:approve(pid)
    if cid=='stack':
        p=reviewed_update.preview(server.store,cid)
        reviewed_update.apply(server.store,cid,p['sha256'],'browser fixture',
                              'Fixture only: apply the independently prepared stack mismatch correction before testing the learner view.',True)
    p=seedreview.preview(server.store,cid)
    seedreview.activate(server.store,cid,p['sha256'],'browser fixture',
        'Fixture only: this isolated browser scenario enables a basic concept and its exact question set.',{},
        {q['id']:'Fixture only: enable the exact prompt, alternatives and rubric for browser behavior verification.' for q in p['questions']},True)


for cid in ('stack','queue','heap'):approve(cid)
# Prefer stack for the theory card and prepare an independent pending pool quiz.
server.store.set_curriculum_priority('stack',100)
attempt=server.store.next_question(True,'stack','mcq')
app_server=uvicorn.Server(uvicorn.Config(server.app,host='127.0.0.1',port=8798,log_level='warning'))


@server.app.post('/__lean/stop')
def stop():
    app_server.should_exit=True
    return {'stopped':True}


@server.app.get('/__lean/fixture')
def fixture():
    return {'db':str(server.store.path),'attempt_id':attempt['id'],'inference_calls':0}


if __name__=='__main__':
    expiry=threading.Timer(600,lambda:setattr(app_server,'should_exit',True))
    expiry.daemon=True
    expiry.start()
    print('ISOLATED_BROWSER http://127.0.0.1:8798 DB '+str(server.store.path),flush=True)
    try:app_server.run()
    finally:expiry.cancel()
