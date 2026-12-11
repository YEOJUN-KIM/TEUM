"""PC check of m02_bridge against a synthetic sandbox inside android/out (never touches data/study.sqlite3).
Positive flow + strict negative cases (typed/bounded/duplicate/NaN/depth/query/method/path). Exit 0 only if all pass.
Run with the android/.venv python (has fsrs).
"""
import json
import shutil
import sys
from pathlib import Path

here = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(here.parent / 'app'), str(here / 'app/src/main/python')]
import m02_bridge as b  # noqa: E402
import store as store_mod  # noqa: E402

ROOT_BEFORE = store_mod.ROOT
root = here / 'out' / 'm02pc_files'
shutil.rmtree(root, ignore_errors=True)
info = b.init(root)
print('init', {k: v for k, v in info.items() if k != 'db'})
assert store_mod.ROOT == ROOT_BEFORE, 'init must not leave the process-global Store ROOT changed'
assert b.init(root).get('reused') is True, 'init must be idempotent'

fails = []


def call(m, p, body=None, raw=False):
    r = json.loads(b.handle(m, p, body if raw or body is None else json.dumps(body)))
    return r['status'], r['body']


def expect(label, got, want):
    ok = got == want
    print(('PASS ' if ok else 'FAIL ') + f'{label}: {got} (want {want})')
    if not ok:
        fails.append(label)


# ---- positive
s, st = call('POST', '/api/study', {}); expect('study', s, 200)
expect('stats', call('GET', '/api/stats')[0], 200)
expect('dashboard', call('GET', '/api/dashboard')[0], 200)
s, x = call('GET', '/api/catalog'); expect('catalog', s, 200)
cid = x[0]['id']
expect('theory', call('GET', '/api/theory/' + cid)[0], 200)
expect('dictionary', call('GET', '/api/dictionary?q=api&page=1')[0], 200)
expect('problems', call('POST', '/api/problems', {})[0], 200)
expect('settings get', call('GET', '/api/settings')[0], 200)
expect('settings save', call('POST', '/api/settings', {'daily_review_limit': 20})[0], 200)
expect('settings reset', call('POST', '/api/settings/reset', {})[0], 200)

# ---- unsupported (501) / unknown (404)
for p in ('/api/siwc/status', '/api/backup/export', '/api/curriculum', '/api/tutor/ask'):
    expect('unsupported ' + p, call('GET', p)[0], 501)
expect('ST-M04: GET /api/backup now supported (info)', call('GET', '/api/backup')[0], 200)
expect('unknown route', call('GET', '/api/nope')[0], 404)
# ---- request-shape rejections
expect('non-/api path', call('GET', '/etc/passwd')[0], 400)
expect('path traversal', call('GET', '/api/../x')[0], 404)
expect('encoded traversal', call('GET', '/api/theory/..%2F..%2Fetc')[0], 404)
expect('control char in path', call('GET', '/api/stats\x00')[0], 400)
expect('space in path', call('GET', '/api/sta ts')[0], 400)
expect('non-ascii path', call('GET', '/api/dictionary?q=틈')[0], 400)
expect('overlong path', call('GET', '/api/' + 'a' * 400)[0], 400)
expect('PUT', call('PUT', '/api/stats')[0], 405)
expect('lower-case method', call('get', '/api/stats')[0], 405)
expect('GET with body', call('GET', '/api/stats', '{}', raw=True)[0], 400)
expect('non-str method', json.loads(b.handle(None, '/api/stats', None))['status'], 400)
expect('non-str body', json.loads(b.handle('POST', '/api/study', 5))['status'], 413)
# ---- body strictness
A = '/api/answer'
expect('unknown field', call('POST', A, '{"attempt_id":"x","answer":1,"evil":1}', raw=True)[0], 422)
expect('duplicate key', call('POST', A, '{"attempt_id":"x","attempt_id":"y","answer":1}', raw=True)[0], 422)
expect('NaN', call('POST', A, '{"attempt_id":"x","answer":NaN}', raw=True)[0], 422)
expect('Infinity', call('POST', A, '{"attempt_id":"x","answer":Infinity}', raw=True)[0], 422)
expect('float answer', call('POST', A, {'attempt_id': 'x', 'answer': 1.5})[0], 422)
expect('bool answer', call('POST', A, {'attempt_id': 'x', 'answer': True})[0], 422)
expect('huge int', call('POST', A, {'attempt_id': 'x', 'answer': 2 ** 40})[0], 422)
expect('null attempt_id', call('POST', A, {'attempt_id': None, 'answer': 1})[0], 422)
expect('empty attempt_id', call('POST', A, {'attempt_id': '', 'answer': 1})[0], 422)
expect('overlong attempt_id', call('POST', A, {'attempt_id': 'a' * 201, 'answer': 1})[0], 422)
expect('NUL in attempt_id', call('POST', A, {'attempt_id': 'a\x00b', 'answer': 1})[0], 422)
expect('array body', call('POST', A, '[1]', raw=True)[0], 422)
expect('bad json', call('POST', '/api/study', '{bad', raw=True)[0], 422)
expect('deep nesting', call('POST', A, '{"attempt_id":"x","answer":' + '[' * 5000 + ']' * 5000 + '}', raw=True)[0], 422)
expect('nested ok-depth but wrong type', call('POST', A, {'attempt_id': 'x', 'answer': [1]})[0], 422)
expect('oversize body', call('POST', A, json.dumps({'attempt_id': 'x', 'answer': 'a' * 66000}), raw=True)[0], 413)
expect('oversize body multibyte', call('POST', A, '{"attempt_id":"x","answer":"' + '틈' * 30000 + '"}', raw=True)[0], 413)
expect('query on POST', call('POST', '/api/study?x=1', {})[0], 422)
expect('query on arg route', call('GET', '/api/theory/' + cid + '?x=1')[0], 422)
expect('answer unknown attempt (domain 409)', call('POST', A, {'attempt_id': 'nope', 'answer': 1})[0], 409)
expect('settings out of range', call('POST', '/api/settings', {'daily_review_limit': 5000})[0], 409)
expect('settings bool', call('POST', '/api/settings', {'daily_review_limit': True})[0], 422)
expect('settings extra', call('POST', '/api/settings', {'daily_review_limit': 5, 'x': 1})[0], 422)
expect('settings missing required', call('POST', '/api/settings', {})[0], 422)
# ---- query strictness
D = '/api/dictionary'
expect('dup query key', call('GET', D + '?q=a&q=b')[0], 422)
expect('query bad page', call('GET', D + '?page=0')[0], 422)
expect('query non-int page', call('GET', D + '?page=x')[0], 422)
expect('query huge size', call('GET', D + '?page_size=999')[0], 422)
expect('query bad sort', call('GET', D + '?sort=zzz')[0], 422)
expect('query malformed', call('GET', D + '?q')[0], 422)

# ---- not-initialised fail-closed
b._ST = None
expect('uninitialised store -> 503', call('GET', '/api/stats')[0], 503)
print('RESULT', 'FAIL' if fails else 'PASS', fails)
sys.exit(1 if fails else 0)
