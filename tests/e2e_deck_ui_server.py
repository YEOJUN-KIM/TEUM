"""Isolated browser harness for the deck chooser UI (port 8821). Synthetic temp DB under data/, never the real DB."""
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT / 'tests'))
directory = ROOT / 'data' / ('deck-ui-browser-' + uuid.uuid4().hex)
directory.mkdir()
path = directory / 'fixture.sqlite3'
os.environ['STUDY_DB'] = str(path)
os.environ.setdefault('STUDY_INTENT_GAP_POLICY', 'serve_existing')
import store as module
import server
import uvicorn

s = module.Store(path)
server.store = s
st = s.study_state(deck='ai')  # AI deck: one batch, partially finished (2 of 5 confirmed) -> pending theory in one deck only
for _ in range(2):
    st = s.batch_theory(st['batch']['id'], st['theory']['concept_id'], 'understood')
st = s.study_state(deck='theory')
runner = uvicorn.Server(uvicorn.Config(server.app, host='127.0.0.1', port=8821, log_level='warning'))


@server.app.post('/__fixture/stop')
def stop():
    runner.should_exit = True
    return dict(stopped=True)


print('SYNTHETIC DECK-UI', path, 8821, flush=True)
runner.run()
