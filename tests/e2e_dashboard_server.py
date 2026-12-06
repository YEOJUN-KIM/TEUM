"""Isolated harness for the learner dashboard / settings / backup layout. Disposable DB, mocked SIWC (no network), fixed
KST-boundary clock, graceful shutdown via POST /__fixture/stop.  python e2e_dashboard_server.py [port] [--zero]"""
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT / 'tests'))

import e2e_connection_server as base  # throwaway DB under temp + mocked connected provider
import store as module
from dashboard_fixture import CLOCK, seed

server = base.server
module.now = lambda: CLOCK
path = ROOT / 'data' / ('dash-browser-' + uuid.uuid4().hex) / 'fixture.sqlite3'
path.parent.mkdir()
server.store = module.Store(path)
if '--zero' not in sys.argv:
    seed(server.store)


@server.app.post('/__fixture/pending')
def pending_fixture():
    with server.store.connect() as db:
        db.execute("UPDATE attempts SET answer='합성 서술형 답변입니다.' WHERE status='pending'")
    return {'pending': len(server.store.pending())}


if __name__ == '__main__':
    import uvicorn
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    port = int(args[0]) if args else 8821
    base.runner = uvicorn.Server(uvicorn.Config(server.app, host='127.0.0.1', port=port, log_level='warning'))
    print('SYNTHETIC DASHBOARD', path, port, flush=True)
    base.runner.run()
