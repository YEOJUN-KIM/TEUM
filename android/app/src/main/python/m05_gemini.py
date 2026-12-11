"""ST-M05-G: Gemini free-tier grading of ONE pending free-text answer (Android only).

Python never sees the API key and never opens a socket: the native host owns the key and the single HTTPS call.
This module only (1) builds the request body from the EXISTING grading rubric for an existing pending attempt and
(2) turns the raw HTTP result into a stored grade via the EXISTING parser (grading.parse_grade) and Store.evaluate.
Nothing is written unless the attempt is still pending; a duplicate / late / mismatching result never changes a grade.
"""
import json

import grading

MODEL = 'gemini-3.5-flash-lite'      # stable Flash-Lite with a free tier (ai.google.dev pricing + deprecations pages)
MAX_REQUEST_BYTES = 16 * 1024        # question + rubric + <=4000-char answer must fit; larger is refused, never truncated
MAX_RESPONSE_BYTES = 64 * 1024
SOURCE = 'manual_import_unverified'  # existing whitelisted source (backup.SOURCES): a new value would break ZIP export/import

_MSG = {
    'timeout': '응답 시간이 초과되었습니다. 답변은 평가 대기 상태로 남아 있습니다. (자동 재시도 없음)',
    'offline': '인터넷에 연결할 수 없습니다. 답변은 평가 대기 상태로 남아 있습니다. 오프라인 학습은 그대로 사용할 수 있어요.',
    'tls': '안전한 연결을 확인하지 못해 요청을 중단했습니다. 답변은 평가 대기 상태로 남아 있습니다.',
    'too_large': 'Gemini 응답이 너무 커서 버렸습니다. 답변은 평가 대기 상태로 남아 있습니다.',
    'io': '네트워크 오류가 발생했습니다. 답변은 평가 대기 상태로 남아 있습니다. (자동 재시도 없음)',
    'redirect': '예상하지 못한 리디렉션 응답을 거부했습니다. 답변은 평가 대기 상태로 남아 있습니다.',
}
_HTTP = {
    400: 'Gemini가 요청을 거부했습니다(400). API 키와 지역/요금제 설정을 확인해 주세요. 답변은 평가 대기 상태입니다.',
    401: 'API 키가 올바르지 않습니다(401). 설정에서 키를 다시 입력해 주세요. 답변은 평가 대기 상태입니다.',
    403: 'API 키에 권한이 없거나 이 키로는 사용할 수 없습니다(403). 키 설정을 확인해 주세요. 답변은 평가 대기 상태입니다.',
    404: '평가 모델을 찾을 수 없습니다(404). 앱 업데이트가 필요할 수 있습니다. 답변은 평가 대기 상태입니다.',
    429: '무료 사용 한도를 초과했습니다(429). 잠시 뒤 다시 눌러 주세요. 답변은 평가 대기 상태로 남아 있습니다. (자동 재시도 없음)',
}


class _Refuse(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


def _res(status, body):
    return json.dumps({'status': status, 'body': body}, ensure_ascii=False)


def _pending_packet(st, attempt_id):
    if not isinstance(attempt_id, str) or not 0 < len(attempt_id) <= 200:
        raise _Refuse(422, '잘못된 요청입니다.')
    with st.connect() as db:
        row = db.execute('SELECT status,kind FROM attempts WHERE id=?', (attempt_id,)).fetchone()
    if row is None:
        raise _Refuse(404, '답변을 찾을 수 없습니다.')
    if row['status'] == 'graded':
        raise _Refuse(409, '이미 평가가 저장된 답변입니다.')
    if row['status'] != 'pending' or row['kind'] == 'mcq':
        raise _Refuse(409, '평가 대기 중인 주관식 답변이 아닙니다.')
    packet = next((x for x in st.pending() if x['attempt_id'] == attempt_id), None)
    if packet is None:
        raise _Refuse(409, '평가 대기 중인 답변을 찾을 수 없습니다.')
    return packet


def request_body(packet):
    """Exactly the existing rubric prompt; no tools, no grounding, no search, no sampling params."""
    body = {
        'systemInstruction': {'parts': [{'text': grading.INSTRUCTIONS}]},
        'contents': [{'role': 'user', 'parts': [{'text': grading.build_input(packet)}]}],
        'generationConfig': {'responseMimeType': 'application/json', 'maxOutputTokens': 1024},
    }
    return json.dumps(body, ensure_ascii=False, separators=(',', ':'))


def _prepare(st, attempt_id, confirm):
    """Returns {status, body:{attempt_id, model, request}}. Only an explicit, consented request for a pending free-text
    answer is prepared; the sent content is limited to question + rubric + the learner's own answer."""
    try:
        if confirm is not True:
            raise _Refuse(400, '평가 요청 동의가 필요합니다.')
        packet = _pending_packet(st, attempt_id)
        req = request_body(packet)
        if len(req.encode('utf-8')) > MAX_REQUEST_BYTES:
            raise _Refuse(413, '답변이 너무 길어 평가 요청을 만들 수 없습니다.')
        return _res(200, {'attempt_id': attempt_id, 'model': MODEL, 'request': req})
    except _Refuse as e:
        return _res(e.status, {'detail': e.detail, 'executed': False})


def _extract_text(raw):
    """candidates[0].content.parts[*].text of a successful generateContent reply; None when absent/blocked/truncated."""
    try:
        obj = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(obj, dict):
        return None
    fb = obj.get('promptFeedback')
    if isinstance(fb, dict) and fb.get('blockReason'):
        return None
    cands = obj.get('candidates')
    if not isinstance(cands, list) or not cands or not isinstance(cands[0], dict):
        return None
    c = cands[0]
    if c.get('finishReason') not in (None, 'STOP'):
        return None
    parts = (c.get('content') or {}).get('parts')
    if not isinstance(parts, list) or not parts:
        return None
    texts = [p.get('text') for p in parts if isinstance(p, dict) and not p.get('thought')]
    if not texts or any(not isinstance(t, str) for t in texts):
        return None
    return ''.join(texts)


def _finish(st, attempt_id, http_status, payload):
    """http_status 0 = transport failure and `payload` is its kind. Otherwise `payload` is the (bounded) response text.
    A pending attempt stays pending on every failure path. Idempotent: a repeated identical result stores nothing new."""
    try:
        if not isinstance(attempt_id, str) or not isinstance(http_status, int) or not isinstance(payload, str):
            raise _Refuse(422, '잘못된 요청입니다.')
        if http_status == 0:
            raise _Refuse(502, _MSG.get(payload, _MSG['io']))
        if http_status != 200:
            raise _Refuse(502 if http_status != 429 else 429,
                          _HTTP.get(http_status, 'Gemini 서버 오류입니다(%d). 답변은 평가 대기 상태입니다. (자동 재시도 없음)' % http_status))
        if len(payload.encode('utf-8', 'replace')) > MAX_RESPONSE_BYTES:
            raise _Refuse(502, _MSG['too_large'])
        _pending_packet(st, attempt_id)               # late / duplicate result for an attempt that is no longer pending -> 409, no write
        text = _extract_text(payload)
        if text is None:
            raise _Refuse(502, 'Gemini 응답을 사용할 수 없습니다(차단·잘림·빈 응답). 점수는 저장하지 않았고 답변은 평가 대기 상태입니다.')
        try:
            level, feedback = grading.parse_grade(text, attempt_id)
        except grading.GradeFormatError as e:
            raise _Refuse(502, str(e) + ' 답변은 평가 대기 상태입니다.')
        try:
            r = st.evaluate(attempt_id, level, feedback, source=SOURCE)
        except ValueError as e:
            raise _Refuse(409, str(e))
        return _res(200, r)
    except _Refuse as e:
        return _res(e.status, {'detail': e.detail, 'executed': False})


def _store():
    import m02_bridge
    return m02_bridge._ST, m02_bridge._LOCK


def prepare(attempt_id, confirm):
    """Entry for the native host (Python worker thread)."""
    st, lock = _store()
    if st is None:
        return _res(503, {'detail': '저장소가 아직 준비되지 않았습니다.', 'executed': False})
    with lock:
        return _prepare(st, attempt_id, confirm)


def finish(attempt_id, http_status, payload):
    st, lock = _store()
    if st is None:
        return _res(503, {'detail': '저장소가 아직 준비되지 않았습니다.', 'executed': False})
    with lock:
        return _finish(st, attempt_id, http_status, payload)


# ---------------------------------------------------------------------------------------------------------------------
# AI tutor (existing floating chat) on top of the same native transport. Reuses the EXISTING tutor module unchanged:
# INSTRUCTIONS, build_input (selected concept theory + at most MAX_TURNS earlier turns held here, never client-supplied +
# the question), sanitize, and the in-memory thread/reply cache that makes follow-ups and "save" unforgeable.
# One explicit send = at most one request; no retry, no fallback; nothing is written to the DB except an explicit "save".
# ---------------------------------------------------------------------------------------------------------------------
TUTOR_MAX_REQUEST_BYTES = 32 * 1024     # worst case: 2400-char theory + 3 earlier turns + question (all Korean) stays below this
TUTOR_MAX_OUTPUT_TOKENS = 2048
_TUTOR_HTTP = {
    400: 'Gemini가 요청을 거부했습니다(400). API 키와 지역/요금제 설정을 확인해 주세요. 자동으로 다시 요청하지 않았습니다.',
    401: 'API 키가 올바르지 않습니다(401). 설정에서 키를 다시 입력해 주세요. 자동으로 다시 요청하지 않았습니다.',
    403: 'API 키에 권한이 없거나 이 키로는 사용할 수 없습니다(403). 키 설정을 확인해 주세요. 자동으로 다시 요청하지 않았습니다.',
    404: '튜터 모델을 찾을 수 없습니다(404). 앱 업데이트가 필요할 수 있습니다. 자동으로 다시 요청하지 않았습니다.',
    429: '무료 사용 한도를 초과했습니다(429). 잠시 뒤 다시 보내 주세요. 자동으로 다시 요청하지 않았습니다.',
}


def _tutor_msg(kind):
    return _MSG.get(kind, _MSG['io']).replace('답변은 평가 대기 상태로 남아 있습니다.', '질문은 그대로 남아 있습니다.')


def _tutor_history(st, concept_id, question, thread_id):
    """Same validation as tutor.Tutor.ask (without the ChatGPT provider); returns the server-held earlier turns."""
    import tutor
    if not isinstance(concept_id, str) or concept_id not in st.BY_ID:
        raise _Refuse(409, '알 수 없는 개념입니다.')
    if not isinstance(question, str) or not question.strip():
        raise _Refuse(409, '질문을 입력해 주세요.')
    if len(question) > tutor.MAX_QUESTION:
        raise _Refuse(409, '질문은 %d자 이하로 입력해 주세요.' % tutor.MAX_QUESTION)
    if thread_id is not None and (not isinstance(thread_id, str) or len(thread_id) > 64):
        raise _Refuse(422, '잘못된 요청입니다.')
    t = tutor.get_tutor()
    with t._lock:
        if thread_id is None:
            return []
        th = t._threads.get(thread_id)
        if not th or th['concept_id'] != concept_id:
            raise _Refuse(409, '이어갈 대화를 찾을 수 없습니다. 새 질문으로 시작해 주세요.')
        if len(th['turns']) >= tutor.MAX_THREAD_TURNS:
            raise _Refuse(409, '한 대화에서는 후속 질문을 최대 %d번까지 할 수 있습니다. 새 대화를 시작해 주세요.' % tutor.MAX_THREAD_TURNS)
        return list(th['turns'])


def _tutor_prepare(st, concept_id, question, thread_id, confirm):
    try:
        if confirm is not True:
            raise _Refuse(400, '질문 전송 확인이 필요합니다.')
        import tutor
        history = _tutor_history(st, concept_id, question, thread_id)
        prompt = tutor.build_input(concept_id, question.strip(), history, content_store=st)
        body = {
            'systemInstruction': {'parts': [{'text': tutor.INSTRUCTIONS}]},
            'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
            'generationConfig': {'maxOutputTokens': TUTOR_MAX_OUTPUT_TOKENS},
        }
        req = json.dumps(body, ensure_ascii=False, separators=(',', ':'))
        if len(req.encode('utf-8')) > TUTOR_MAX_REQUEST_BYTES:
            raise _Refuse(413, '질문이 너무 길어 요청을 만들 수 없습니다.')
        return _res(200, {'model': MODEL, 'request': req})
    except _Refuse as e:
        return _res(e.status, {'detail': e.detail, 'executed': False})


def _tutor_finish(st, concept_id, question, thread_id, http_status, payload):
    """http_status 0 = transport failure (payload = kind). Success returns the same shape as the desktop /api/tutor/ask."""
    try:
        import tutor
        import uuid
        if not isinstance(http_status, int) or not isinstance(payload, str):
            raise _Refuse(422, '잘못된 요청입니다.')
        if http_status == 0:
            raise _Refuse(502, _tutor_msg(payload))
        if http_status != 200:
            raise _Refuse(429 if http_status == 429 else 502,
                          _TUTOR_HTTP.get(http_status, 'Gemini 서버 오류입니다(%d). 자동으로 다시 요청하지 않았습니다.' % http_status))
        if len(payload.encode('utf-8', 'replace')) > MAX_RESPONSE_BYTES:
            raise _Refuse(502, _tutor_msg('too_large'))
        _tutor_history(st, concept_id, question, thread_id)          # re-validate (thread may have changed): no write on refusal
        text = _extract_text(payload)
        answer = tutor.sanitize(text) if text is not None else ''
        if not answer:
            raise _Refuse(502, 'Gemini 응답을 사용할 수 없습니다(차단·잘림·빈 응답). 자동으로 다시 요청하지 않았습니다.')
        q = question.strip()
        t = tutor.get_tutor()
        reply_id = uuid.uuid4().hex
        with t._lock:
            tid = thread_id or uuid.uuid4().hex
            th = t._threads.get(tid) or {'concept_id': concept_id, 'turns': []}
            th['turns'].append((q, answer))
            t._put(t._threads, tid, th, tutor.CACHE_THREADS)
            t._put(t._replies, reply_id, {'concept_id': concept_id, 'question': q, 'answer': answer}, tutor.CACHE_REPLIES)
            turn = len(th['turns'])
        return _res(200, {'source': 'gemini_free', 'reply_id': reply_id, 'thread_id': tid, 'concept_id': concept_id,
                          'question': q, 'answer': answer, 'model': MODEL, 'turn': turn, 'max_turns': tutor.MAX_THREAD_TURNS})
    except _Refuse as e:
        return _res(e.status, {'detail': e.detail, 'executed': False})


def tutor_prepare(concept_id, question, thread_id, confirm):
    st, lock = _store()
    if st is None:
        return _res(503, {'detail': '저장소가 아직 준비되지 않았습니다.', 'executed': False})
    with lock:
        return _tutor_prepare(st, concept_id, question, thread_id, confirm)


def tutor_finish(concept_id, question, thread_id, http_status, payload):
    st, lock = _store()
    if st is None:
        return _res(503, {'detail': '저장소가 아직 준비되지 않았습니다.', 'executed': False})
    with lock:
        return _tutor_finish(st, concept_id, question, thread_id, http_status, payload)


def tutor_save(st, reply_id):
    """Explicit 'save to my notes' of a reply this process really produced (existing Store.add_tutor_note)."""
    import tutor
    return tutor.get_tutor().save(st, reply_id)
