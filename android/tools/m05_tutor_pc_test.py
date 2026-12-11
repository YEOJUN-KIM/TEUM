"""ST-M05-G-TUTOR PC test of the Android AI-tutor glue in m05_gemini (request building, bounded context, response parsing, thread/save)
with canned provider payloads only: synthetic sandbox under android/out/m05tutorpc; no network, no API key, never touches data/study.sqlite3.
Run: .venv\\Scripts\\python.exe -I tools\\m05_tutor_pc_test.py   (exit 0 only if all pass)"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANDROID = HERE.parent
sys.path[:0] = [str(ANDROID.parent / 'app'), str(ANDROID / 'app/src/main/python')]
import m02_bridge as b  # noqa: E402
import m05_gemini as g  # noqa: E402
import tutor  # noqa: E402

REAL = ANDROID.parent / 'data' / 'study.sqlite3'
real_before = (REAL.stat().st_size, REAL.stat().st_mtime_ns) if REAL.exists() else None
root = ANDROID / 'out' / 'm05tutorpc'
shutil.rmtree(root, ignore_errors=True)
b.init(root)
st = b._ST
fails, n = [], 0


def expect(label, got, want=True):
    global n
    n += 1
    ok = got == want
    print(('PASS ' if ok else 'FAIL ') + label + ('' if ok else f': got {str(got)[:300]!r} want {str(want)[:300]!r}'))
    if not ok:
        fails.append(label)


def J(s):
    r = json.loads(s)
    return r['status'], r['body']


def cand(text, finish='STOP', **kw):
    return json.dumps({'candidates': [{'content': {'parts': [{'text': text}], 'role': 'model'}, 'finishReason': finish}], **kw}, ensure_ascii=False)


cid = sorted(st.BY_ID)[0]
other = sorted(st.BY_ID)[1]
title = st.BY_ID[cid]['title']

# --- prepare: explicit consent, validation, bounded content, no secrets
expect('confirm missing/false refused (400), executed false', J(g.tutor_prepare(cid, '질문', None, False))[0], 400)
expect('unknown concept refused', J(g.tutor_prepare('nope', '질문', None, True))[0], 409)
expect('empty question refused', J(g.tutor_prepare(cid, '   ', None, True))[0], 409)
expect('501-char question refused', J(g.tutor_prepare(cid, 'ㄱ' * 501, None, True))[0], 409)
expect('unknown thread refused', J(g.tutor_prepare(cid, '질문', 'f' * 32, True))[0], 409)
s, body = J(g.tutor_prepare(cid, 'REST가 뭐야?', None, True))
expect('prepare ok', s, 200)
req = json.loads(body['request'])
text = req['contents'][0]['parts'][0]['text']
expect('system instruction is the existing tutor prompt', req['systemInstruction']['parts'][0]['text'], tutor.INSTRUCTIONS)
expect('user message is exactly the existing bounded build_input', text, tutor.build_input(cid, 'REST가 뭐야?', [], content_store=st))
expect('selected concept only', f'[개념] {title}' in text and st.BY_ID[other]['title'] not in text)
expect('no tools/grounding/search/json mode', set(req) == {'systemInstruction', 'contents', 'generationConfig'} and set(req['generationConfig']) == {'maxOutputTokens'})
expect('request within bound', len(body['request'].encode()) <= g.TUTOR_MAX_REQUEST_BYTES)
expect('no api key or URL in request', 'AIza' not in body['request'] and 'https://' not in body['request'] and 'x-goog' not in body['request'])

# --- finish: success -> same shape as desktop /api/tutor/ask, sanitized, thread + save
ok = cand('REST는 자원을 HTTP로 다루는 방식입니다. <b>예시</b>: GET /users')
s, r = J(g.tutor_finish(cid, 'REST가 뭐야?', None, 200, ok))
expect('finish 200', s, 200)
expect('answer sanitized (no markup)', r['answer'], 'REST는 자원을 HTTP로 다루는 방식입니다. 예시: GET /users')
expect('shape matches the desktop ask contract', sorted(r), sorted(['source', 'reply_id', 'thread_id', 'concept_id', 'question', 'answer', 'model', 'turn', 'max_turns']))
expect('turn 1 of max', (r['turn'], r['max_turns'], r['concept_id']), (1, tutor.MAX_THREAD_TURNS, cid))
tid = r['thread_id']

# --- follow-up carries only server-held history (bounded to MAX_TURNS) and stays on the same concept
for i in range(2, 6):
    s, r2 = J(g.tutor_finish(cid, f'후속 {i}', tid, 200, cand(f'답변 {i}')))
    expect(f'follow-up {i} stored (turn {i})', (s, r2.get('turn')), (200, i))
s, body = J(g.tutor_prepare(cid, '마지막 질문', tid, True))
t2 = json.loads(body['request'])['contents'][0]['parts'][0]['text']
expect('follow-up context = last MAX_TURNS earlier turns only', t2.count('[이전 질문]'), tutor.MAX_TURNS)
expect('oldest turns are not resent', 'REST가 뭐야?' not in t2 and '후속 2' not in t2 and '후속 5' in t2)
expect('thread cannot be reused on another concept', J(g.tutor_prepare(other, 'q', tid, True))[0], 409)
for i in range(6, 9):
    J(g.tutor_finish(cid, f'후속 {i}', tid, 200, cand('ok')))
expect('thread limit enforced at prepare', J(g.tutor_prepare(cid, 'x', tid, True))[0], 409)
expect('... and at finish (no write)', J(g.tutor_finish(cid, 'x', tid, 200, cand('late')))[0], 409)

# --- failure paths: nothing stored, clear Korean text, 429 keeps its status
s0, rr = J(g.tutor_finish(cid, 'q', None, 200, cand('a')))
nthreads = len(tutor.get_tutor()._threads)
for http, payload, want, frag in [(429, '', 429, '429'), (401, '', 502, '401'), (500, '', 502, '서버 오류'), (0, 'timeout', 502, '시간이 초과'),
                                  (0, 'offline', 502, '인터넷'), (0, 'tls', 502, '안전한 연결'), (200, cand('x', finish='MAX_TOKENS'), 502, '사용할 수 없습니다'),
                                  (200, json.dumps({'promptFeedback': {'blockReason': 'SAFETY'}}), 502, '사용할 수 없습니다'), (200, 'not json', 502, '사용할 수 없습니다'),
                                  (200, cand('   '), 502, '사용할 수 없습니다')]:
    s, r = J(g.tutor_finish(cid, 'q', None, http, payload))
    expect(f'failure {http}/{payload[:12]!r}: status {want}, Korean message, nothing stored',
           (s, frag in r['detail'], '평가 대기' not in r['detail'], len(tutor.get_tutor()._threads)), (want, True, True, nthreads))
expect('secrets in model output redacted', 'sk-' not in J(g.tutor_finish(cid, 'q', None, 200, cand('키는 sk-ABCDEFGHIJKLMNOPQRSTUV 입니다')))[1]['answer'])

# --- save through the bridge route (existing note store); forged id refused
s, r = J(g.tutor_finish(cid, '저장할 질문', None, 200, cand('저장할 답변')))
sv = json.loads(b.handle('POST', '/api/tutor/save', json.dumps({'reply_id': r['reply_id']})))
expect('save own reply -> 200', sv['status'], 200)
notes = json.loads(b.handle('GET', '/api/tutor/notes/' + cid, None))['body']
expect('note stored', any(x['question'] == '저장할 질문' and x['answer'] == '저장할 답변' for x in notes))
expect('forged reply id refused (409)', json.loads(b.handle('POST', '/api/tutor/save', json.dumps({'reply_id': 'a' * 32})))['status'], 409)
expect('extra field refused (422)', json.loads(b.handle('POST', '/api/tutor/save', json.dumps({'reply_id': 'a', 'x': 1})))['status'], 422)

# --- the bridge itself still refuses the network-ish routes (they are native host actions only)
expect('bridge still 501 for tutor/ask and siwc/status', (json.loads(b.handle('POST', '/api/tutor/ask', '{}'))['status'], json.loads(b.handle('GET', '/api/siwc/status', None))['status']), (501, 501))
expect('real PC DB untouched', real_before is None or (REAL.stat().st_size, REAL.stat().st_mtime_ns) == real_before)
print(f'RESULT {"FAIL" if fails else "PASS"} checks={n} fails={fails}')
sys.exit(1 if fails else 0)
