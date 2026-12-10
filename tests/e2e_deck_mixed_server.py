"""Isolated browser harness: legacy mixed batch (port 8822). Synthetic temp DB under data/, never the real DB."""
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT / 'tests'))
directory = ROOT / 'data' / ('deck-mixed-browser-' + uuid.uuid4().hex)
directory.mkdir()
path = directory / 'fixture.sqlite3'
os.environ['STUDY_DB'] = str(path)
os.environ.setdefault('STUDY_INTENT_GAP_POLICY', 'serve_existing')
import store as module
import server
import uvicorn

import verify_concept_supply as supply
supply.approve_all(module.Store(path))  # synthetic: every concept approved (serving-shaped)
s = module.Store(path)
server.store = s
import sqlite3
from contextlib import closing
with closing(sqlite3.connect(path)) as c:  # pre-deck mixed batch from an earlier day: practice item unread, other decks partly read
    c.execute("INSERT INTO batches(id,day,phase,created) VALUES ('legacy1','2026-12-01','theory','2026-12-01T01:00:00+00:00')")
    for pos, (cid, th) in enumerate(zip(["binary-search", "git-commit", "overfitting", "dns", "genai-rag"], ["understood", None, "not_understood", "review_easy", None])):
        c.execute("INSERT INTO batch_items(batch_id,pos,concept_id,theory) VALUES ('legacy1',?,?,?)", (pos, cid, th))
    c.commit()
runner = uvicorn.Server(uvicorn.Config(server.app, host='127.0.0.1', port=8822, log_level='warning'))


@server.app.post('/__fixture/stop')
def stop():
    runner.should_exit = True
    return dict(stopped=True)


print('SYNTHETIC DECK-UI', path, 8822, flush=True)
runner.run()
