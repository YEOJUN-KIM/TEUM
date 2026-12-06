"""Mock server for browser end-to-end tests (ST-11). NEVER touches data/study.sqlite3 and NEVER talks to OpenAI.

  python e2e_server.py [port]      -> serves the real app on 127.0.0.1:<port> (default 8791)

* DB: a throwaway SQLite file in data/e2e-<random>/ (inside the project, as Store requires).
* SIWC provider: an in-memory secret store pre-seeded with a fake 'connected' record and an httpx.MockTransport
  that answers /responses with canned SSE text. A question containing 'FAIL' gets a 429 (to test error handling),
  one containing 'NOUSAGE' omits token usage metadata. Every mock request is counted at GET /__mock/stats.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT / 'tests'))
TMP = tempfile.TemporaryDirectory(prefix="e2e-", dir=ROOT / "data")
os.environ["STUDY_DB"] = str(Path(TMP.name) / "e2e.sqlite3")

import httpx  # noqa: E402
import siwc  # noqa: E402
import server  # noqa: E402

CALLS = {"responses": 0, "bodies": []}


def _sse(events):
    return httpx.Response(200, content="".join("data: " + json.dumps(e) + "\n\n" for e in events).encode(),
                          headers={"content-type": "text/event-stream"})


def handler(req: httpx.Request):
    url = str(req.url).split("?")[0]
    if url == siwc.RESPONSES_URL:
        CALLS["responses"] += 1
        body = json.loads(req.content)
        CALLS["bodies"].append(body)
        text = body["input"][0]["content"]
        if "FAIL" in text:
            return httpx.Response(429, json={"error": {"code": "subscription_sharing_usage_limit_exceeded"}})
        answer = f"[모의 답변 {CALLS['responses']}] 실무 예: 주문 API에서 이 개념을 적용합니다. <b>굵게</b> Bearer abcdefghijklmnopqrstuvwxyz123456"
        done = {"type": "response.completed"}
        if "NOUSAGE" not in text:
            done["response"] = {"usage": {"input_tokens": 120, "output_tokens": 45, "total_tokens": 165}}
        time.sleep(0.05)
        return _sse([{"type": "response.output_text.delta", "delta": answer[:20]},
                     {"type": "response.output_text.delta", "delta": answer[20:]}, done])
    if url == siwc.MODELS_URL:
        return httpx.Response(200, json={"models": [{"slug": "mock-model", "display_name": "Mock Model", "visibility": "list"}]})
    raise AssertionError("unexpected network call to " + url)


store = siwc.MemorySecretStore()
store.save({"client_id": "oaiapp_MOCK", "host_id": "urn:uuid:mock", "issuer": siwc.ISSUER, "subject": "s", "email": "mock@example.com",
            "scopes": ["openid", siwc.PLAN_SCOPE], "id_token": "x", "access_token": "MOCK-ACCESS", "refresh_token": "MOCK-REFRESH",
            "expires_at": int(time.time()) + 36000, "model": "mock-model", "welcomed": True})
siwc._provider = siwc.SiwcProvider(store, http=lambda: httpx.Client(transport=httpx.MockTransport(handler)))


@server.app.get("/__mock/stats")
def mock_stats():
    return {"responses": CALLS["responses"], "last_body": CALLS["bodies"][-1] if CALLS["bodies"] else None,
            "db": os.environ["STUDY_DB"]}


@server.app.post("/__mock/reset/{scenario}")
def mock_reset(scenario: str):
    """Synthetic test state only. This endpoint exists only in this mock runner."""
    import uuid
    from store import Store
    if scenario not in ('fresh', 'legacy'):
        raise ValueError('unknown mock scenario')
    path=Path(TMP.name)/(scenario+'-'+uuid.uuid4().hex+'.sqlite3')
    if scenario=='legacy':
        from ux_fixtures import seed_legacy
        seed_legacy(path)
    os.environ['STUDY_DB']=str(path)
    server.store=Store(path)
    CALLS['responses']=0;CALLS['bodies'].clear()
    return {'scenario':scenario,'stats':server.store.stats()}


if __name__ == "__main__":
    import uvicorn
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
    uvicorn.run(server.app, host="127.0.0.1", port=port, log_level="warning")
