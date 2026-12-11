"""ST-M02 native<->Python bridge for the Android WebView shell.

Fixed, allow-listed route table over the REAL reused Store (no eval/getattr by name, no file/URL access).
Every request is a (method, path, json-body) triple coming from the trusted local WebView asset; anything
not in ROUTES is refused. Unsupported desktop features answer a clear, uniform 501 message.
Returns a JSON string: {"status": int, "body": <json>}.
"""
import json
import re
import sys
import threading
import traceback
from pathlib import Path
from urllib.parse import parse_qsl

MAX_BODY = 64 * 1024          # UTF-8 bytes
MAX_PATH = 300
MAX_DEPTH = 8                 # JSON nesting limit
_ST = None
_ROOT = None
_LOCK = threading.Lock()      # defence in depth: the native host already serialises calls on one thread
_PATH_OK = re.compile(r'^/api/[!-~]{1,%d}$' % (MAX_PATH - 5))   # printable ASCII only, no spaces/controls

UNSUPPORTED = ('모바일 앱에서는 아직 지원하지 않는 기능입니다. '
               '(AI 연결·교육과정 보충·AI 튜터는 이후 단계에서 제공됩니다. 백업 가져오기는 ZIP 교체 복원만 지원합니다.)')
# Still out of scope after ST-M04: AI auth/grading, tutor writes, curriculum, manual eval paste. ST-M04 adds ZIP restore import
# (backup/apply; file transfer itself is native SAF, never a JS-visible path) and the offline extra practice routes.
UNSUPPORTED_PREFIXES = ('siwc', 'tutor', 'backup', 'curriculum', 'extra', 'usage',
                        'next', 'lesson', 'quiz', 'evaluation', 'seed')


def init(files_dir):
    """Open the app-private persistent SQLite DB under files_dir. Never touches any PC path. Idempotent per process
    (an Activity re-create must not open a second Store on the same file)."""
    global _ST, _ROOT
    import store as store_mod
    root = (Path(files_dir) / 'm02').resolve()
    with _LOCK:
        if _ST is not None and _ROOT == root:
            return {'db': str(_ST.path), 'concepts': len(_ST.BY_ID), 'reused': True}
        saved = store_mod.ROOT
        store_mod.ROOT = root  # relocate the 'inside POC' guard (checked at construction) to the app-private sandbox
        try:
            st = store_mod.Store(root / 'data' / 'study.sqlite3')
        finally:
            store_mod.ROOT = saved
        _ST, _ROOT = st, root
        return {'db': str(st.path), 'concepts': len(st.BY_ID)}


class _Bad(Exception):
    pass


def _check(body, spec):
    """spec: field -> (check_fn, required). Mirrors the pydantic extra='forbid' StrictModels of server.py."""
    if not isinstance(body, dict):
        raise _Bad('JSON 객체가 필요합니다.')
    extra = set(body) - set(spec)
    if extra:
        raise _Bad('허용되지 않는 필드: ' + ', '.join(sorted(extra)))
    for k, (fn, req) in spec.items():
        if k not in body:
            if req:
                raise _Bad('필수 필드 누락: ' + k)
            continue
        if not fn(body[k]):
            raise _Bad('잘못된 값: ' + k)
    return body


def _str(n=200):
    return lambda v: type(v) is str and 0 < len(v) <= n and '\x00' not in v

def _enum(*vals):
    return lambda v: isinstance(v, str) and v in vals

def _int(v):
    return type(v) is int and -2**31 <= v < 2**31      # exact int (no bool/float), bounded

def _int_or_str(v):
    return _int(v) or (isinstance(v, str) and len(v) <= 4000)

def _deck(v):
    # ST-M02-DECK: same contract as the web StrictModel `deck: str | None`; unknown ids are refused by Store.resolve_deck (409).
    return v is None or (type(v) is str and len(v) <= 80 and '\x00' not in v)

def _opt_str(n=200):
    return lambda v: v is None or (type(v) is str and len(v) <= n and '\x00' not in v)

def _int_none(v):
    return v is None or _int(v)


def _settings_save(st, b):
    v = dict(b)
    if v.get('daily_new_limit') is None:
        v.pop('daily_new_limit', None)
    return st.save_settings(v)


def _settings_reset(st, b):
    from store import SETTING_DEFAULTS
    return st.save_settings(SETTING_DEFAULTS)


def _dict_views(st):
    return st.LESSONS, st.BY_ID, st.THEORY, st.DICTIONARY_META


def _dictionary_list(st, query):
    import dictionary
    lessons, _, theory, meta = _dict_views(st)
    q = query.get('q', '')
    try:
        page = int(query.get('page', 1))
        size = int(query.get('page_size', dictionary.PAGE_SIZE))
    except ValueError:
        raise _Bad('검색 조건을 확인해 주세요.')
    sort = query.get('sort') or None
    cat = query.get('category') or None
    if len(q) > dictionary.MAX_QUERY or not 1 <= page <= 100000 or not 1 <= size <= 50 or sort not in (None, 'name', 'date') \
            or (cat and len(cat) > 40):
        raise _Bad('검색 조건을 확인해 주세요.')
    return dictionary.search(cat, q, page, page_size=size, sort=sort,
                             entries=dictionary.build_entries(lessons, theory, meta))


def _dictionary_detail(st, entry_id):
    import dictionary
    lessons, _, theory, meta = _dict_views(st)
    return dictionary.detail(entry_id, entries=dictionary.build_entries(lessons, theory, meta), theory=theory, lessons=lessons)


def _bool(v):
    return type(v) is bool


def _backup_info(st, b):
    import backup
    return {'auto_backups': backup.list_auto_backups(st), 'formats': ['zip'], 'max_upload_bytes': backup.MAX_UPLOAD,
            'schema_version': backup.SCHEMA_VERSION, 'scopes': ['full']}


def _backup_apply(st, b):
    """ST-M04: the app UI restores (the backup is authoritative); merge stays reachable for the bridge only. Preview,
    apply, transaction/rollback and the verified pre-change safety backup are the unchanged desktop backup.apply."""
    import backup
    mode = b['mode']
    pid = b['preview_id']
    if backup._PREVIEWS.get(pid, {}).get('scoped') and 'policy' not in b:
        raise backup.BackupError('충돌 정책을 선택해 주세요.')
    if mode == 'restore' and b.get('confirm') is not True:
        raise backup.BackupError('복원은 확인이 필요합니다.')
    result = backup.apply(st, pid, mode, b.get('policy', 'keep_local'), b.get('confirm') is True)
    from m04_backup import prune_auto_backups
    prune_auto_backups(st.backup_dir, result['auto_backup'])
    return result


def _health(st, b):
    return {'ok': True, 'storage': 'sqlite', 'scheduler': 'py-fsrs', 'ai_connected': False,
            'instant_direct_call': False, 'host_bridge': 'android-webview-bridge', 'platform': 'android'}


# (method, anchored path regex, body spec, handler(store, body|arg|query), kind)
ROUTES = []

def _r(method, pattern, spec, fn, kind='body'):
    ROUTES.append((method, re.compile('^' + pattern + '$'), spec, fn, kind))

_ID = r'([A-Za-z0-9_.\-]{1,80})'
_r('GET', 'health', None, _health)
def _deck_query(query):
    """Single allow-listed `deck` query key (duplicates are already refused by _parse_query); no fallback on a bad deck."""
    extra = set(query) - {'deck'}
    if extra:
        raise _Bad('허용되지 않는 쿼리입니다.')
    deck = query.get('deck')
    if deck is not None and not _deck(deck):
        raise _Bad('잘못된 값: deck')
    return deck

_r('GET', 'stats', None, lambda st, q: st.stats(_deck_query(q)), 'query')
_r('GET', 'dashboard', None, lambda st, q: st.dashboard(_deck_query(q)), 'query')
_r('GET', 'history', None, lambda st, b: st.history())
_r('GET', 'pending', None, lambda st, b: st.pending())
_r('GET', 'catalog', None, lambda st, b: st.catalog())
_r('GET', 'settings', None, lambda st, b: st.settings())
_r('POST', 'settings', {'daily_new_limit': (_int_none, False), 'daily_review_limit': (_int_none, True)}, _settings_save)
_r('POST', 'settings/reset', {}, _settings_reset)
_r('POST', 'study', {'deck': (_deck, False)}, lambda st, b: st.study_state(deck=b.get('deck')))
_r('POST', 'batch/extra', {'after_batch_id': (_opt_str(), False), 'deck': (_deck, False)},
   lambda st, b: st.extra_new_batch(b.get('after_batch_id'), b.get('deck')))
_r('POST', 'problems', {'mode': (_enum('unified', 'today', 'review'), False)},
   lambda st, b: st.problem_state(b.get('mode', 'unified')))
_r('POST', 'batch/theory', {'batch_id': (_str(), True), 'concept_id': (_str(), True),
                            'action': (_enum('understood', 'not_understood', 'continue'), True)},
   lambda st, b: st.batch_theory(**b))
_r('POST', 'batch/quiz', {'batch_id': (_str(), True)}, lambda st, b: st.batch_start_quiz(b['batch_id']))
_r('POST', 'answer', {'attempt_id': (_str(), True), 'answer': (_int_or_str, True)}, lambda st, b: st.answer(**b))
_r('GET', 'theory/' + _ID, None, lambda st, a: st.theory(a), 'arg')
_r('GET', 'attempt/' + _ID, None, lambda st, a: st.get_attempt(a), 'arg')
_r('GET', 'tutor/notes', None, lambda st, b: st.all_tutor_notes())
_r('GET', 'tutor/notes/' + _ID, None, lambda st, a: st.tutor_notes(a), 'arg')
_r('POST', 'tutor/save', {'reply_id': (_str(64), True)}, lambda st, b: __import__('m05_gemini').tutor_save(st, b['reply_id']))   # explicit save of an AI tutor reply (existing note store)
_r('GET', 'backup', None, _backup_info)
_r('POST', 'backup/apply', {'preview_id': (_str(64), True), 'mode': (_enum('merge', 'restore'), True),
                            'policy': (_enum('keep_local', 'prefer_backup'), False), 'confirm': (_bool, False)}, _backup_apply)
_r('GET', 'extra', None, lambda st, b: st.extra_status())
_r('POST', 'extra/start', {'quota': (_int, True), 'mode': (_enum('review', 'applied', 'new'), False)},
   lambda st, b: st.extra_start(**b))
_r('POST', 'extra/next', {'session_id': (_str(), True)}, lambda st, b: st.extra_next(b['session_id']))
_r('GET', 'dictionary', None, _dictionary_list, 'query')
_r('GET', r'dictionary/([^/]{1,60})', None, _dictionary_detail, 'arg')


def _no_dups(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise _Bad('중복된 필드가 있습니다.')
        d[k] = v
    return d


def _no_const(name):
    raise _Bad('허용되지 않는 값입니다.')    # NaN / Infinity / -Infinity


def _depth_ok(o, d=0):
    if d > MAX_DEPTH:
        return False
    if isinstance(o, dict):
        return all(_depth_ok(v, d + 1) for v in o.values())
    if isinstance(o, list):
        return all(_depth_ok(v, d + 1) for v in o)
    return True


def _parse_body(body_json):
    if body_json is None or body_json == '':
        return {}
    try:
        body = json.loads(body_json, object_pairs_hook=_no_dups, parse_constant=_no_const)
    except RecursionError:
        raise _Bad('요청 구조가 너무 깊습니다.')
    if not _depth_ok(body):
        raise _Bad('요청 구조가 너무 깊습니다.')
    return body


def _parse_query(qs):
    try:
        pairs = parse_qsl(qs, keep_blank_values=True, strict_parsing=bool(qs), max_num_fields=10, errors='strict')
    except ValueError:
        raise _Bad('검색 조건을 확인해 주세요.')
    q = {}
    for k, v in pairs:
        if k in q:
            raise _Bad('검색 조건을 확인해 주세요.')
        q[k] = v
    return q


def _resp(status, body):
    return json.dumps({'status': status, 'body': body}, ensure_ascii=False)


def handle(method, path, body_json):
    """Single entry point called by the native host. Never raises; never executes unlisted functionality."""
    try:
        if _ST is None:
            return _resp(503, {'detail': '저장소가 아직 준비되지 않았습니다.'})
        if not isinstance(method, str) or not isinstance(path, str) or not _PATH_OK.match(path):
            return _resp(400, {'detail': '잘못된 요청입니다.'})
        if body_json is not None and (not isinstance(body_json, str) or len(body_json.encode('utf-8', 'surrogatepass')) > MAX_BODY):
            return _resp(413, {'detail': '요청이 너무 큽니다.'})
        if method not in ('GET', 'POST'):         # exact, upper-case only: no case-folding of attacker input
            return _resp(405, {'detail': '허용되지 않는 메서드입니다.'})
        if method == 'GET' and body_json is not None:
            return _resp(400, {'detail': 'GET 요청에는 본문을 둘 수 없습니다.'})
        route, _, qs = path[5:].partition('?')
        for m, rx, spec, fn, kind in ROUTES:
            mt = rx.match(route)
            if m != method or not mt:
                continue
            try:
                if kind == 'arg':
                    if qs:
                        raise _Bad('허용되지 않는 쿼리입니다.')
                    with _LOCK:
                        return _resp(200, fn(_ST, mt.group(1)))
                if kind == 'query':
                    query = _parse_query(qs)
                    with _LOCK:
                        return _resp(200, fn(_ST, query))
                if qs:
                    raise _Bad('허용되지 않는 쿼리입니다.')
                body = _parse_body(body_json) if method == 'POST' else {}
                if method == 'POST':
                    _check(body, spec)
                with _LOCK:
                    return _resp(200, fn(_ST, body))
            except _Bad as e:
                return _resp(422, {'detail': str(e)})
            except json.JSONDecodeError:
                return _resp(422, {'detail': '잘못된 JSON입니다.'})
            except ValueError as e:  # same mapping as server.py: domain errors -> 409
                return _resp(409, {'detail': str(e)})
            except KeyError:
                return _resp(404, {'detail': '찾을 수 없는 항목입니다.'})
        if any(route == p or route.startswith(p + '/') for p in UNSUPPORTED_PREFIXES):
            return _resp(501, {'detail': UNSUPPORTED, 'unsupported': True})
        return _resp(404, {'detail': '알 수 없는 경로입니다.'})
    except Exception:  # never leak a traceback to the WebView
        print('m02_bridge error:', traceback.format_exc(), file=sys.stderr)
        return _resp(500, {'detail': '내부 오류가 발생했습니다.'})
