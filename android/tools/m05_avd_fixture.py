"""ST-M05-G: synthetic app DB with ONE pending free-text attempt for the AVD run -> android/out/m05avd/study.sqlite3
(a sandbox built with the real Store; never the real data/study.sqlite3, never a real answer)."""
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANDROID = HERE.parent
sys.path[:0] = [str(ANDROID.parent / 'app'), str(ANDROID / 'app/src/main/python')]
import m02_bridge as b  # noqa: E402

out = ANDROID / 'out' / 'm05avd'
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
b.init(out / 'files')
st = b._ST
a = st.next_question(practice=True, kind='written')
r = json.loads(b.handle('POST', '/api/answer', json.dumps({'attempt_id': a['id'], 'answer': 'REST API는 HTTP로 자원을 주고받는 방식입니다.'})))
assert r['status'] == 200 and r['body']['status'] == 'pending', r
with closing(sqlite3.connect(st.path)) as c:
    c.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    mode = c.execute('PRAGMA journal_mode').fetchone()[0]
shutil.copyfile(st.path, out / 'study.sqlite3')
json.dump({'attempt_id': a['id'], 'concept_id': a['concept_id'], 'journal': mode}, open(out / 'meta.json', 'w'))
ok = json.dumps({'candidates': [{'content': {'parts': [{'text': json.dumps({'level': 3, 'feedback': '핵심은 맞았어요. 예시를 더해 보세요.'}, ensure_ascii=False)}], 'role': 'model'}, 'finishReason': 'STOP'}]}, ensure_ascii=False)
mocks = {
    'ok': {'status': 200, 'body': ok},
    'slow_ok': {'status': 200, 'body': ok, 'delay_ms': 4000},
    'very_slow_ok': {'status': 200, 'body': ok, 'delay_ms': 9000},
    '401': {'status': 401, 'body': '{"error":{"message":"API key not valid"}}'},
    '429': {'status': 429, 'body': '{"error":{"status":"RESOURCE_EXHAUSTED"}}'},
    '500': {'status': 500, 'body': ''},
    'timeout': {'error': 'timeout'},
    'offline': {'error': 'offline'},
    'malformed': {'status': 200, 'body': json.dumps({'candidates': [{'content': {'parts': [{'text': '3점입니다'}]}, 'finishReason': 'STOP'}]}, ensure_ascii=False)},
    'blocked': {'status': 200, 'body': json.dumps({'promptFeedback': {'blockReason': 'SAFETY'}})},
}
for k, v in mocks.items():
    (out / f'mock_{k}.json').write_text(json.dumps(v, ensure_ascii=False), encoding='utf-8')
print('journal', mode, 'attempt', a['id'], sorted(mocks))
