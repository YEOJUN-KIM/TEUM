"""Isolated browser harness for '추가 새 학습' (port 8805). Synthetic temp DB under data/, never the real DB."""
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT / 'tests'))
directory = ROOT / 'data' / ('extra-new-browser-' + uuid.uuid4().hex)
directory.mkdir()
path = directory / 'fixture.sqlite3'
os.environ['STUDY_DB'] = str(path)
os.environ.setdefault('STUDY_INTENT_GAP_POLICY', 'serve_existing')  # supply available; hold policy is covered by unit tests
import store as module
import server
import uvicorn

s = module.Store(path)
server.store = s
with s.connect() as db:  # legacy stored admission 10 must behave as 5
    db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('daily_new_limit','10')")
st = s.study_state()
while st['stage'] == 'theory':
    st = s.batch_theory(st['batch']['id'], st['theory']['concept_id'], 'understood')
runner = uvicorn.Server(uvicorn.Config(server.app, host='127.0.0.1', port=8805, log_level='warning'))


@server.app.post('/__fixture/stop')
def stop():
    runner.should_exit = True
    return dict(stopped=True)


print('SYNTHETIC EXTRA-NEW', path, 8805, flush=True)
runner.run()
