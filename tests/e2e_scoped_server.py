"""Disposable data-management browser fixture on 8801; never opens the learner DB."""
import os
import sys
import threading
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
sys.path.insert(0,str(ROOT/'tests'))
directory=ROOT/'data'/('scoped-browser-'+uuid.uuid4().hex)
directory.mkdir()
os.environ['STUDY_DB']=str(directory/'fixture.sqlite3')
import backup
import server
import uvicorn

server.store.study_state()
server.store.add_tutor_note('http','Synthetic browser question','Synthetic browser saved answer')
server.store.record_usage('tutor','offline-browser-fixture',True,1,{'total_tokens':2})
for scope in ('content','learner','full'):
    (directory/(scope+'.json')).write_bytes(backup.build(server.store,'json',scope)[0])
srv=uvicorn.Server(uvicorn.Config(server.app,host='127.0.0.1',port=8801,log_level='warning'))


@server.app.post('/__scoped/stop')
def stop():
    srv.should_exit=True
    return {'stopped':True}


if __name__=='__main__':
    expiry=threading.Timer(900,lambda:setattr(srv,'should_exit',True))
    expiry.daemon=True;expiry.start()
    print('SCOPED_BROWSER_FIXTURE '+str(directory),flush=True)
    try:srv.run()
    finally:expiry.cancel()
