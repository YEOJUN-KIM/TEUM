"""Isolated harness for the 'ChatGPT connection lives in Settings' check. Disposable DB, mocked SIWC (no network),
graceful shutdown via POST /__fixture/stop.  python e2e_connection_server.py [port]  (default 8805)"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT / 'tests'))
import e2e_server as base  # noqa: E402  (sets STUDY_DB to a throwaway DB and a mocked connected provider)
import httpx  # noqa: E402
import siwc  # noqa: E402

server = base.server
orig = base.handler
revoked = {"n": 0}


def handler(req):
    if "revoke" in str(req.url):
        revoked["n"] += 1
        return httpx.Response(200, json={})
    return orig(req)


siwc._provider = siwc.SiwcProvider(base.store, http=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
GOOD = dict(base.store.load())


@server.app.post("/__fixture/state/{name}")
def state(name: str):
    if name == "disconnected":
        base.store.clear()
    elif name == "connected":
        base.store.save(dict(GOOD))
    elif name == "noscope":
        base.store.save({**GOOD, "scopes": ["openid"]})
    return siwc.get_provider().status()


@server.app.post("/__fixture/note")
def note():
    return server.store.add_tutor_note("dns", "합성 질문", "합성 노트 답변")


@server.app.post("/__fixture/pending")
def pending():
    """Turn the currently open synthetic attempt into a pending (written) answer awaiting evaluation."""
    with server.store.connect() as db:
        row = db.execute("SELECT id FROM attempts WHERE status='open' ORDER BY created LIMIT 1").fetchone()
        if not row:
            return {"pending": 0}
        db.execute("UPDATE attempts SET status='pending', answer='합성 서술형 답변입니다.' WHERE id=?", (row["id"],))
    return {"pending": len(server.store.pending())}


@server.app.get("/__fixture/revokes")
def revokes():
    return revoked


runner = None


@server.app.post("/__fixture/stop")
def stop():
    runner.should_exit = True
    return {"stopped": True}


if __name__ == "__main__":
    import uvicorn
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8805
    runner = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning"))
    print("SYNTHETIC CONNECTION", os.environ["STUDY_DB"], port, flush=True)
    runner.run()
