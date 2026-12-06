"""ST-08 portable backup / restore / merge.

Archive: ZIP (manifest.json + data.json [+ attempts.csv, summary.md for humans]) or a single JSON file
{"manifest":..., "data":...}. The importer NEVER extracts anything to disk: it reads at most two whitelisted
members into memory with hard size caps, validates the schema strictly, and applies changes to SQLite through
parameterised SQL in one transaction. The only files this module ever writes are automatic pre-change backups,
under <db folder>/backups/ with names generated here (never taken from the archive).
"""
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import time
import uuid
import zipfile
import zlib
from datetime import date, datetime, timezone

from fsrs import Card
from content import BY_ID, LESSONS
import catalog as content_catalog
from store import (EXTRA_MODES, EXTRA_QUOTAS, KINDS, LEVELS, SCHEMA_VERSION, SETTING_DEFAULTS, now)

FORMAT = "study-poc-backup"
FORMAT_VERSION = 1
MAX_UPLOAD = 20 * 1024 * 1024        # bytes accepted from the browser (compressed / raw)
MAX_MEMBER = 50 * 1024 * 1024        # uncompressed bytes per ZIP member (zip-bomb guard)
MAX_ZIP_ENTRIES = 8
MAX_ROWS = 100_000                   # per table
ZIP_ALLOWED = ("manifest.json", "data.json", "attempts.csv", "summary.md")
PREVIEW_TTL = 15 * 60
AUTO_RE = re.compile(r"^(pre-restore|pre-merge)-\d{8}T\d{6}Z-[0-9a-f]{6}\.zip$")

TABLES = {
    "cards": ["id", "fsrs", "level", "reviews", "first_seen", "last_review"],
    "attempts": ["id", "concept_id", "kind", "question", "answer", "status", "level", "feedback", "source",
                 "created", "completed", "card_version", "fsrs_log", "origin", "extra_session", "variant"],
    "theory_views": ["id", "concept_id", "attempt_id", "started"],
    "extra_sessions": ["id", "day", "mode", "quota", "created"],
    "tutor_notes": ["id", "concept_id", "question", "answer", "created"],  # schema 3 (ST-11); absent in older archives
}
V1_DEFAULTS = {"origin": "base", "extra_session": None}  # attempts columns absent from schema_version 1
RANK = {"open": 0, "pending": 1, "graded": 2}
SOURCES = (None, "local_mcq", "manual_import_unverified", "mcp_client_unverified", "siwc_chatgpt_plan")
ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")

class BackupError(ValueError):
    """Invalid / unsafe archive or request. Mapped to HTTP 422."""

# ---------------------------------------------------------------- snapshot & export ----------------------------
def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

def read_snapshot(conn):
    conn.row_factory = sqlite3.Row
    data = {t: [{c: r[c] for c in cols} for r in conn.execute(f"SELECT {','.join(cols)} FROM {t} ORDER BY id")]
            for t, cols in TABLES.items()}
    settings = dict(SETTING_DEFAULTS)
    for r in conn.execute("SELECT key,value FROM settings"):
        if r["key"] in SETTING_DEFAULTS:
            settings[r["key"]] = json.loads(r["value"])
    data["settings"] = settings
    package = content_catalog.snapshot(conn)
    seed = content_catalog.load_seed()
    changed = any({x['id']: x for x in package[k]} != {x['id']: x for x in seed[k]}
                  for k in ('concepts', 'questions', 'categories'))
    attempts_by_id = {a['id']: a for a in data['attempts']}
    refs = {r[0]: r[1] for r in conn.execute('SELECT id,question_id FROM attempts WHERE question_id IS NOT NULL')
            if attempts_by_id[r[0]]['concept_id'] not in content_catalog.LEGACY_IDS or
            r[1] != f"{attempts_by_id[r[0]]['concept_id']}:{attempts_by_id[r[0]]['kind']}:v1"}
    if changed or refs:
        data['content_extension'] = {'catalog': package, 'question_refs': refs}
    return data

def _content_ids(data):
    if 'portable_extension' in data and 'content_extension' not in data:
        return data['portable_extension']['dependencies']['concepts']
    package = data.get('content_extension', {}).get('catalog')
    return content_catalog.views(package)[1] if package else BY_ID

def snapshot(store):
    conn = sqlite3.connect(store.path, timeout=10, isolation_level=None)
    try:
        conn.execute("BEGIN")  # one consistent read snapshot
        try:
            return read_snapshot(conn)
        finally:
            conn.execute("ROLLBACK")
    finally:
        conn.close()

def counts_of(data):
    out = {**{t: len(data[t]) for t in TABLES}, "settings": len(data["settings"])}
    if 'portable_extension' in data:
        out.update({t: len(rows) for t, rows in data['portable_extension']['tables'].items()})
        for k in ('concepts', 'questions'):
            out[k] = len(data.get('content_extension', {}).get('catalog', {}).get(k, []))
    return out

def make_manifest(data):
    return {"format": FORMAT, "format_version": FORMAT_VERSION, "schema_version": SCHEMA_VERSION,
            "app": "Study_Poc", "created": now().isoformat(), "counts": counts_of(data),
            "data_sha256": hashlib.sha256(canonical(data)).hexdigest()}

def _cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # CSV/formula-injection guard

def attempts_csv(data):
    by_id = _content_ids(data)
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["id", "concept_id", "title", "kind", "status", "level", "level_label", "origin", "question",
                "answer", "feedback", "source", "created", "completed"])
    for a in sorted(data["attempts"], key=lambda a: a["created"]):
        w.writerow([_cell(x) for x in (a["id"], a["concept_id"], by_id[a["concept_id"]]["title"], a["kind"], a["status"],
                                       a["level"], LEVELS.get(a["level"], ""), a["origin"], a["question"], a["answer"],
                                       a["feedback"], a["source"], a["created"], a["completed"])])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel reads Korean text correctly

def _md(v):
    return re.sub(r"([\\`*_\[\]<>|#~&])", r"\\\1", str(v if v is not None else "").replace("\r", " ").replace("\n", " "))

def summary_md(data, manifest):
    by_id = _content_ids(data)
    lines = ["# 학습 요약 (Study_Poc 내보내기)", "",
             f"- 내보낸 시각: {_md(manifest['created'])}", f"- 형식: {FORMAT} v{manifest['format_version']} / 스키마 {manifest['schema_version']}",
             "- 이 파일은 읽기용입니다. 가져오기에는 ZIP 또는 JSON 백업만 사용합니다.", "", "## 개념별 현황", "",
             "| 개념 | 분야 | 이해도 | 복습 횟수 | 다음 복습 |", "|---|---|---|---|---|"]
    for c in data["cards"]:
        l = by_id[c["id"]]
        due = Card.from_json(c["fsrs"]).due.isoformat() if c["reviews"] else "-"
        lines.append(f"| {_md(l['title'])} | {_md(l['category'])} | {_md(LEVELS[c['level']] if c['reviews'] else '평가 전')} | {c['reviews']} | {_md(due)} |")
    lines += ["", "## 최근 기록 (최대 100개)", ""]
    for a in sorted(data["attempts"], key=lambda a: a["created"], reverse=True)[:100]:
        lines.append(f"- {_md(a['created'])} · {_md(by_id[a['concept_id']]['title'])} · {a['kind']} · {a['status']}"
                     f"{' · ' + LEVELS[a['level']] if a['level'] else ''} · {'추가' if a['origin'] == 'extra' else '기본'}")
        lines.append(f"  - 문제: {_md(a['question'])}")
        if a["answer"] is not None:
            lines.append(f"  - 답변: {_md(a['answer'])}")
    return ("\n".join(lines) + "\n").encode("utf-8")

def build_zip(data):
    manifest = make_manifest(data)
    out = io.BytesIO()
    t = time.gmtime()[:6]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in (("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode()),
                           ("data.json", canonical(data)), ("attempts.csv", attempts_csv(data)),
                           ("summary.md", summary_md(data, manifest))):
            z.writestr(zipfile.ZipInfo(name, t), blob, zipfile.ZIP_DEFLATED)
    return out.getvalue()

def build(store, fmt, scope=None):
    """-> (bytes, filename, content_type). zip/json are importable; csv/md are one-way human exports."""
    if scope is not None:
        import portable
        data = portable.snapshot(store, scope)
    else:
        data = snapshot(store)
    stamp = now().strftime("%Y%m%d-%H%M%S")
    if scope:
        stamp = scope + '-' + stamp
    if fmt == "zip":
        return build_zip(data), f"study-backup-{stamp}.zip", "application/zip"
    if fmt == "json":
        body = json.dumps({"manifest": make_manifest(data), "data": data}, ensure_ascii=False).encode("utf-8")
        return body, f"study-backup-{stamp}.json", "application/json"
    if fmt == "csv":
        return attempts_csv(data), f"study-attempts-{stamp}.csv", "text/csv; charset=utf-8"
    if fmt == "md":
        return summary_md(data, make_manifest(data)), f"study-summary-{stamp}.md", "text/markdown; charset=utf-8"
    raise BackupError("지원하지 않는 내보내기 형식입니다.")

# ---------------------------------------------------------------- parsing & validation -------------------------
def _no_dupes(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise BackupError("JSON에 중복 키가 있습니다.")
        d[k] = v
    return d

def _loads(raw, what):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dupes,
                          parse_constant=lambda c: (_ for _ in ()).throw(BackupError("NaN/Infinity는 허용하지 않습니다.")))
    except BackupError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise BackupError(f"{what}을(를) 읽을 수 없습니다(JSON 형식 오류).")

def _read_zip(raw):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise BackupError("ZIP 파일이 손상되었습니다.")
    with z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(infos) > MAX_ZIP_ENTRIES:
            raise BackupError("ZIP 항목이 너무 많습니다.")
        if len(set(names)) != len(names):
            raise BackupError("ZIP에 중복 항목이 있습니다.")
        for i in infos:
            if i.filename not in ZIP_ALLOWED:  # exact whitelist => no traversal, absolute paths, dirs or odd names
                raise BackupError("허용되지 않는 ZIP 항목이 있습니다: 경로·이름이 올바르지 않습니다.")
            if i.flag_bits & 0x1:
                raise BackupError("암호화된 ZIP은 지원하지 않습니다.")
            if i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise BackupError("지원하지 않는 ZIP 압축 방식입니다.")
            if i.file_size > MAX_MEMBER:
                raise BackupError("ZIP 항목이 너무 큽니다.")
        blobs = {}
        for need in ("manifest.json", "data.json"):
            if need not in names:
                raise BackupError(f"백업에 {need}가 없습니다.")
            try:
                with z.open(need) as f:
                    blob = f.read(MAX_MEMBER + 1)  # real decompressed size is enforced, not the header's claim
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError, zlib.error):
                raise BackupError("ZIP 항목을 읽을 수 없습니다(손상).")
            if len(blob) > MAX_MEMBER:
                raise BackupError("ZIP 항목이 너무 큽니다(압축 해제 크기 초과).")
            blobs[need] = blob
    return _loads(blobs["manifest.json"], "manifest.json"), _loads(blobs["data.json"], "data.json")

def parse_archive(raw):
    """bytes -> (manifest, validated data). Raises BackupError for anything unsafe or malformed."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise BackupError("빈 파일입니다.")
    if len(raw) > MAX_UPLOAD:
        raise BackupError("파일이 너무 큽니다(최대 20MB).")
    if raw[:4] == b"PK\x03\x04":
        manifest, data = _read_zip(bytes(raw))
    elif raw.lstrip()[:1] == b"{":
        doc = _loads(bytes(raw), "백업 JSON")
        if not isinstance(doc, dict) or set(doc) != {"manifest", "data"}:
            raise BackupError("백업 JSON은 manifest와 data만 가져야 합니다.")
        manifest, data = doc["manifest"], doc["data"]
    else:
        raise BackupError("ZIP 또는 JSON 백업 파일이 아닙니다.")
    manifest = check_manifest(manifest)
    raw_settings = data.get('settings', {}) if isinstance(data, dict) else {}
    had_review_limit = isinstance(raw_settings, dict) and 'daily_review_limit' in raw_settings
    data = validate_data(data, manifest["schema_version"])
    expected = counts_of(data)
    if not had_review_limit and 'daily_review_limit' in data.get('settings', {}):
        expected['settings'] -= 1
    if manifest["schema_version"] < 3:
        expected.pop("tutor_notes")  # older apps did not export this table
    if manifest["counts"] != expected:
        raise BackupError("manifest의 개수와 실제 데이터가 다릅니다.")
    hash_data = data_raw_for_hash(data, manifest)
    if not had_review_limit and 'settings' in hash_data:
        hash_data = {**hash_data, 'settings': {k: v for k, v in hash_data['settings'].items() if k != 'daily_review_limit'}}
    if manifest["data_sha256"] != hashlib.sha256(canonical(hash_data)).hexdigest():
        raise BackupError("체크섬이 일치하지 않습니다(파일이 변경되었거나 손상됨).")
    return manifest, data

def data_raw_for_hash(data, manifest):
    """The hash covers the data exactly as exported. For schema 1 archives the normalised (default-filled) rows
    differ from the original, so strip the default-filled fields again before hashing."""
    if manifest["schema_version"] >= 3:
        return data
    if manifest["schema_version"] == 2:
        return {k: v for k, v in data.items() if k != "tutor_notes"}
    d = {k: v for k, v in data.items() if k not in ("extra_sessions", "settings", "tutor_notes")}
    d["attempts"] = [{k: v for k, v in a.items() if k not in V1_DEFAULTS} for a in data["attempts"]]
    return d

def check_manifest(m):
    if not isinstance(m, dict):
        raise BackupError("manifest 형식이 올바르지 않습니다.")
    if m.get("format") != FORMAT:
        raise BackupError("이 앱의 백업 파일이 아닙니다.")
    if type(m.get("format_version")) is not int or m["format_version"] != FORMAT_VERSION:
        raise BackupError(f"지원하지 않는 백업 형식 버전입니다(지원: {FORMAT_VERSION}).")
    sv = m.get("schema_version")
    if type(sv) is not int or sv < 1:
        raise BackupError("스키마 버전이 올바르지 않습니다.")
    if sv > SCHEMA_VERSION:
        raise BackupError(f"더 새로운 앱에서 만든 백업입니다(스키마 {sv} > {SCHEMA_VERSION}). 앱을 업데이트한 뒤 가져오세요.")
    if not isinstance(m.get("counts"), dict) or not isinstance(m.get("data_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", m["data_sha256"]):
        raise BackupError("manifest에 counts 또는 data_sha256이 없습니다.")
    if not isinstance(m.get("created"), str):
        raise BackupError("manifest에 created가 없습니다.")
    return {k: m[k] for k in ("format", "format_version", "schema_version", "counts", "data_sha256", "created")}

def _id(v, what):
    if not isinstance(v, str) or not ID_RE.fullmatch(v):
        raise BackupError(f"{what}: ID 형식이 올바르지 않습니다.")
    return v

def _ts(v, what, nullable=False):
    if v is None and nullable:
        return None
    try:
        if isinstance(v, str) and len(v) <= 40 and datetime.fromisoformat(v).tzinfo is not None:
            return v
    except ValueError:
        pass
    raise BackupError(f"{what}: 시간 형식(ISO, 시간대 포함)이 올바르지 않습니다.")

def _int(v, what, lo, hi, nullable=False):
    if v is None and nullable:
        return None
    if type(v) is not int or not lo <= v <= hi:
        raise BackupError(f"{what}: {lo}~{hi} 범위의 정수여야 합니다.")
    return v

def _text(v, what, maxlen, nullable=False, minlen=0):
    if v is None and nullable:
        return None
    if not isinstance(v, str) or not minlen <= len(v) <= maxlen:
        raise BackupError(f"{what}: 길이가 올바르지 않습니다.")
    return v

def _rows(data, table, schema_version):
    older = (table == "extra_sessions" and schema_version < 2) or (table == "tutor_notes" and schema_version < 3)
    rows = data.get(table, [] if older else None)
    if not isinstance(rows, list):
        raise BackupError(f"{table} 목록이 없습니다.")
    if len(rows) > MAX_ROWS:
        raise BackupError(f"{table} 행이 너무 많습니다.")
    return rows

def _exact(row, cols, table, defaults=None):
    if not isinstance(row, dict):
        raise BackupError(f"{table}: 행 형식이 올바르지 않습니다.")
    defaults = defaults or {}
    unknown = set(row) - set(cols)
    missing = [c for c in cols if c not in row and c not in defaults]
    if unknown or missing:
        raise BackupError(f"{table}: 알 수 없거나 빠진 필드가 있습니다.")
    return {c: row.get(c, defaults.get(c)) for c in cols}

def validate_data(data, schema_version, known_override=None):
    if isinstance(data, dict) and 'portable_extension' in data:
        import portable
        return portable.validate(data, schema_version)
    if not isinstance(data, dict):
        raise BackupError("data 형식이 올바르지 않습니다.")
    allowed = set(TABLES) | {"settings"} | ({'content_extension'} if schema_version >= 4 else set())
    if set(data) - allowed:
        raise BackupError("data에 알 수 없는 항목이 있습니다.")
    out = {}
    known = BY_ID if known_override is None else known_override
    extension = data.get('content_extension')
    if extension is not None:
        try:
            if not isinstance(extension, dict) or set(extension) != {'catalog', 'question_refs'}:
                raise ValueError('Invalid content extension')
            content_catalog.validate(extension['catalog'])
            if not isinstance(extension['question_refs'], dict):
                raise ValueError('Invalid stable question references')
            known = content_catalog.views(extension['catalog'])[1]
        except (ValueError, TypeError, KeyError) as exc:
            raise BackupError(str(exc)) from exc
        out['content_extension'] = extension
    seen = set()
    for r in _rows(data, "cards", schema_version):
        r = _exact(r, TABLES["cards"], "cards")
        if r["id"] not in known:
            raise BackupError("cards: 이 앱에 없는 개념입니다.")
        if r["id"] in seen:
            raise BackupError("cards: 중복 ID입니다.")
        seen.add(r["id"])
        _text(r["fsrs"], "cards.fsrs", 4000, minlen=2)
        try:
            Card.from_json(r["fsrs"])
        except Exception:
            raise BackupError("cards: FSRS 상태를 해석할 수 없습니다.")
        _int(r["level"], "cards.level", 1, 4)
        _int(r["reviews"], "cards.reviews", 0, 1_000_000)
        _ts(r["first_seen"], "cards.first_seen", True)
        _ts(r["last_review"], "cards.last_review", True)
        out.setdefault("cards", []).append(r)
    out.setdefault("cards", [])
    seen, open_by_concept, attempts = set(), {}, []
    for r in _rows(data, "attempts", schema_version):
        defaults = dict(V1_DEFAULTS if schema_version < 2 else {})
        if schema_version < 6:
            defaults['variant'] = None
        r = _exact(r, TABLES["attempts"], "attempts", defaults)
        if r['variant'] is not None:
            try:
                import answerpool
                v = answerpool.validate_snapshot(json.loads(r['variant']))
                if r['kind'] != 'mcq' or v['concept_id'] != r['concept_id'] or v['prompt'] != r['question']:
                    raise ValueError('Attempt snapshot mismatch')
            except (ValueError, KeyError, TypeError) as exc:
                raise BackupError('Invalid attempt option snapshot') from exc
        _id(r["id"], "attempts.id")
        if r["id"] in seen:
            raise BackupError("attempts: 중복 ID입니다.")
        seen.add(r["id"])
        if r["concept_id"] not in known:
            raise BackupError("attempts: 이 앱에 없는 개념입니다.")
        if r["kind"] not in KINDS or r["status"] not in RANK or r["origin"] not in ("base", "extra") or r["source"] not in SOURCES:
            raise BackupError("attempts: kind/status/origin/source 값이 올바르지 않습니다.")
        _text(r["question"], "attempts.question", 4000, minlen=1)
        _text(r["answer"], "attempts.answer", 4000, True)
        _text(r["feedback"], "attempts.feedback", 4000, True)
        _int(r["level"], "attempts.level", 1, 4, True)
        _ts(r["created"], "attempts.created")
        _ts(r["completed"], "attempts.completed", True)
        _int(r["card_version"], "attempts.card_version", 0, 1_000_000)
        if r["extra_session"] is not None:
            _id(r["extra_session"], "attempts.extra_session")
        if r["fsrs_log"] is not None:
            _text(r["fsrs_log"], "attempts.fsrs_log", 4000)
            if not isinstance(_loads(r["fsrs_log"].encode(), "fsrs_log"), dict):
                raise BackupError("attempts.fsrs_log가 올바르지 않습니다.")
        if (r["status"] == "graded") != (r["level"] is not None and r["completed"] is not None):
            raise BackupError("attempts: 상태와 평가 값이 일치하지 않습니다.")
        if r["origin"] == "extra" and r["extra_session"] is None:
            raise BackupError("attempts: 추가 학습 기록에 세션 ID가 없습니다.")
        if r["status"] in ("open", "pending"):
            if r["concept_id"] in open_by_concept:
                raise BackupError("attempts: 한 개념에 진행 중인 문제가 둘 이상입니다.")
            open_by_concept[r["concept_id"]] = r["id"]
        attempts.append(r)
    out["attempts"] = attempts
    seen, views = set(), []
    for r in _rows(data, "theory_views", schema_version):
        r = _exact(r, TABLES["theory_views"], "theory_views")
        _id(r["id"], "theory_views.id")
        if r["id"] in seen or r["concept_id"] not in known:
            raise BackupError("theory_views: 중복이거나 알 수 없는 개념입니다.")
        seen.add(r["id"])
        if r["attempt_id"] is not None:
            _id(r["attempt_id"], "theory_views.attempt_id")
        _ts(r["started"], "theory_views.started")
        views.append(r)
    out["theory_views"] = views
    seen, sessions = set(), []
    for r in _rows(data, "extra_sessions", schema_version):
        r = _exact(r, TABLES["extra_sessions"], "extra_sessions")
        _id(r["id"], "extra_sessions.id")
        if r["id"] in seen or r["mode"] not in EXTRA_MODES or type(r["quota"]) is not int or r["quota"] not in EXTRA_QUOTAS:
            raise BackupError("extra_sessions: 값이 올바르지 않습니다.")
        seen.add(r["id"])
        try:
            if not isinstance(r["day"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["day"]):
                raise ValueError
            date.fromisoformat(r["day"])
        except ValueError:
            raise BackupError("extra_sessions.day가 올바르지 않습니다.")
        _ts(r["created"], "extra_sessions.created")
        sessions.append(r)
    out["extra_sessions"] = sessions
    seen, notes = set(), []
    for r in _rows(data, "tutor_notes", schema_version):
        r = _exact(r, TABLES["tutor_notes"], "tutor_notes")
        _id(r["id"], "tutor_notes.id")
        if r["id"] in seen or r["concept_id"] not in known:
            raise BackupError("tutor_notes: 중복이거나 알 수 없는 개념입니다.")
        seen.add(r["id"])
        _text(r["question"], "tutor_notes.question", 600, minlen=1)
        _text(r["answer"], "tutor_notes.answer", 4000, minlen=1)
        _ts(r["created"], "tutor_notes.created")
        notes.append(r)
    out["tutor_notes"] = notes
    st = data.get("settings", {} if schema_version < 2 else None)
    if not isinstance(st, dict) or set(st) - set(SETTING_DEFAULTS):
        raise BackupError("settings가 올바르지 않습니다.")
    # Archives predating the review control have only daily_new_limit.
    settings = dict(SETTING_DEFAULTS) if schema_version < 2 else {'daily_review_limit': None}
    for k, v in st.items():
        if k == "daily_new_limit":
            _int(v, "settings.daily_new_limit", 0, 30)
        if k == 'daily_review_limit' and v is not None:
            _int(v, 'settings.daily_review_limit', 1, 1000)
        settings[k] = v
    if schema_version >= 2 and set(settings) != set(SETTING_DEFAULTS):
        raise BackupError("settings에 필수 항목이 없습니다.")
    out["settings"] = settings
    if extension is not None:
        questions = {q['id']: q for q in extension['catalog']['questions']}
        attempts_by_id = {a['id']: a for a in attempts}
        for aid, qid in extension['question_refs'].items():
            a, q = attempts_by_id.get(aid), questions.get(qid) if isinstance(qid, str) else None
            if not a or not q or q['concept_id'] != a['concept_id'] or q['kind'] != a['kind'] or (not a.get('variant') and q['prompt'] != a['question']):
                raise BackupError('Invalid stable question reference')
            if a.get('variant') and json.loads(a['variant'])['id'] != qid:
                raise BackupError('Snapshot and stable question reference differ')
    return out

# ---------------------------------------------------------------- merge planning (pure) ------------------------
def _brief(table, r):
    if table == "attempts":
        return {k: r[k] for k in ("status", "level", "answer", "feedback", "completed")}
    if table == "cards":
        return {k: r[k] for k in ("level", "reviews", "last_review")}
    return dict(r) if isinstance(r, dict) else r

def plan_merge(local, inc, policy):
    """Decide, without touching the DB, what a merge would do. policy: keep_local | prefer_backup.
    Records match on their stable IDs (concept id for cards, UUIDs elsewhere)."""
    if policy not in ("keep_local", "prefer_backup"):
        raise BackupError("알 수 없는 충돌 정책입니다.")
    prefer = policy == "prefer_backup"
    actions, conflicts = [], []
    rep = {t: {"new": 0, "duplicate": 0, "updated": 0, "conflict": 0, "skipped": 0} for t in (*TABLES, "settings")}

    def conflict(table, rid, reason, local_row, inc_row, resolution):
        rep[table]["conflict"] += 1
        conflicts.append({"table": table, "id": rid, "reason": reason, "resolution": resolution,
                          "local": _brief(table, local_row), "backup": _brief(table, inc_row)})

    lc = {r["id"]: r for r in local["cards"]}
    for r in inc["cards"]:
        l = lc.get(r["id"])
        if l is None:
            actions.append(("insert", "cards", r)); rep["cards"]["new"] += 1
        elif l == r:
            rep["cards"]["duplicate"] += 1
        elif r["reviews"] > l["reviews"]:
            actions.append(("replace", "cards", r)); rep["cards"]["updated"] += 1  # more study progress wins
        elif r["reviews"] < l["reviews"]:
            rep["cards"]["skipped"] += 1                                         # local is further along
        elif prefer:
            actions.append(("replace", "cards", r)); conflict("cards", r["id"], "복습 횟수가 같지만 FSRS 상태가 다름", l, r, "백업 값 사용")
        else:
            conflict("cards", r["id"], "복습 횟수가 같지만 FSRS 상태가 다름", l, r, "내 기기 값 유지")

    la = {r["id"]: r for r in local["attempts"]}
    open_slot = {r["concept_id"]: r for r in local["attempts"] if r["status"] in ("open", "pending")}
    planned_ids = set()
    for r in inc["attempts"]:
        l = la.get(r["id"])
        if l is None:
            clash = open_slot.get(r["concept_id"]) if r["status"] in ("open", "pending") else None
            if clash:
                conflict("attempts", r["id"], "같은 개념에 진행 중인 다른 문제가 이미 있음", clash, r, "가져오지 않음")
                continue
            if r["status"] in ("open", "pending"):
                open_slot[r["concept_id"]] = r
            actions.append(("insert", "attempts", r)); planned_ids.add(r["id"]); rep["attempts"]["new"] += 1
        elif l == r:
            rep["attempts"]["duplicate"] += 1
        elif RANK[r["status"]] < RANK[l["status"]]:
            rep["attempts"]["skipped"] += 1  # local copy is further along
        elif RANK[r["status"]] > RANK[l["status"]]:
            if (l["concept_id"], l["kind"], l["question"], l.get('variant')) == (r["concept_id"], r["kind"], r["question"], r.get('variant')):
                actions.append(("replace", "attempts", r)); rep["attempts"]["updated"] += 1
                if r["status"] == "graded":
                    open_slot.pop(r["concept_id"], None)
            else:
                conflict("attempts", r["id"], "같은 ID지만 문제 내용이 다름", l, r, "백업 값 사용" if prefer else "내 기기 값 유지")
                if prefer:
                    actions.append(("replace", "attempts", r))
        else:
            conflict("attempts", r["id"], "같은 ID·같은 진행 상태지만 내용이 다름", l, r, "백업 값 사용" if prefer else "내 기기 값 유지")
            if prefer:
                actions.append(("replace", "attempts", r))
    known = set(la) | planned_ids
    lv = {r["id"] for r in local["theory_views"]}
    for r in inc["theory_views"]:
        if r["id"] in lv:
            rep["theory_views"]["duplicate"] += 1
        elif r["attempt_id"] is not None and r["attempt_id"] not in known:
            rep["theory_views"]["skipped"] += 1  # its attempt was not imported
        else:
            actions.append(("insert", "theory_views", r)); rep["theory_views"]["new"] += 1
    ls = {r["id"]: r for r in local["extra_sessions"]}
    for r in inc["extra_sessions"]:
        l = ls.get(r["id"])
        if l is None:
            actions.append(("insert", "extra_sessions", r)); rep["extra_sessions"]["new"] += 1
        elif l == r:
            rep["extra_sessions"]["duplicate"] += 1
        elif prefer:
            actions.append(("replace", "extra_sessions", r)); conflict("extra_sessions", r["id"], "같은 ID의 세션 내용이 다름", l, r, "백업 값 사용")
        else:
            conflict("extra_sessions", r["id"], "같은 ID의 세션 내용이 다름", l, r, "내 기기 값 유지")
    ln = {r["id"]: r for r in local["tutor_notes"]}
    for r in inc["tutor_notes"]:
        l = ln.get(r["id"])
        if l is None:
            actions.append(("insert", "tutor_notes", r)); rep["tutor_notes"]["new"] += 1
        elif l == r:
            rep["tutor_notes"]["duplicate"] += 1
        elif prefer:
            actions.append(("replace", "tutor_notes", r)); conflict("tutor_notes", r["id"], "같은 ID의 노트 내용이 다름", l, r, "백업 값 사용")
        else:
            conflict("tutor_notes", r["id"], "같은 ID의 노트 내용이 다름", l, r, "내 기기 값 유지")
    for k, v in inc["settings"].items():
        l = local["settings"].get(k)
        if l == v:
            rep["settings"]["duplicate"] += 1
        elif prefer:
            actions.append(("setting", k, v)); conflict("settings", k, "설정 값이 다름", {"value": l}, {"value": v}, "백업 값 사용")
        else:
            conflict("settings", k, "설정 값이 다름", {"value": l}, {"value": v}, "내 기기 값 유지")
    return actions, rep, conflicts

def restore_report(local, inc):
    ids = lambda d, t: {r["id"] for r in d[t]}
    return {"replaces": {t: {"local": len(local[t]), "backup": len(inc[t])} for t in TABLES},
            "local_only_attempts_lost": len(ids(local, "attempts") - ids(inc, "attempts")),
            "local_only_tutor_notes_lost": len(ids(local, "tutor_notes") - ids(inc, "tutor_notes")),
            "local_only_extra_sessions_lost": len(ids(local, "extra_sessions") - ids(inc, "extra_sessions")),
            "settings_replaced": local["settings"] != inc["settings"]}

# ---------------------------------------------------------------- previews ------------------------------------
_PREVIEWS = {}

def preview(store, raw):
    manifest, inc = parse_archive(raw)
    if 'portable_extension' in inc:
        import portable
        return portable.preview(store, manifest, inc)
    local = snapshot(store)
    with store.connect() as db:
        legacy_restore_blocked = bool(db.execute('SELECT 1 FROM batches LIMIT 1').fetchone())
    out = {}
    for policy in ("keep_local", "prefer_backup"):
        _, rep, conflicts = plan_merge(local, inc, policy)
        out[policy] = {"report": rep, "conflicts": conflicts[:100], "conflict_total": len(conflicts)}
    pid = uuid.uuid4().hex
    for k in [k for k, v in _PREVIEWS.items() if v["expires"] < time.time()]:
        _PREVIEWS.pop(k)
    while len(_PREVIEWS) >= 4:
        _PREVIEWS.pop(min(_PREVIEWS, key=lambda k: _PREVIEWS[k]["expires"]))
    _PREVIEWS[pid] = {"expires": time.time() + PREVIEW_TTL, "data": inc, "store": str(store.path)}
    return {"preview_id": pid, "expires_in": PREVIEW_TTL,
            "manifest": {k: manifest[k] for k in ("format_version", "schema_version", "created", "counts")},
            "local_counts": counts_of(local), "merge": out, "restore": restore_report(local, inc),
            "legacy_restore_blocked": legacy_restore_blocked,
            "notes": ["병합은 같은 ID의 기록을 중복 없이 합치고, 충돌은 선택한 정책대로 처리합니다.",
                      "복원은 현재 학습 기록 전체를 백업 내용으로 바꿉니다. 적용 직전에 자동 백업이 만들어집니다."]}

# ---------------------------------------------------------------- applying ------------------------------------
def _insert(conn, table, row, replace=False):
    cols = TABLES[table]
    conn.execute(f"INSERT {'OR REPLACE ' if replace else ''}INTO {table}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                 [row[c] for c in cols])

def _auto_backup(store, data, label):
    store.backup_dir.mkdir(parents=True, exist_ok=True)
    name = f"{label}-{now().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}.zip"
    final = store.backup_dir / name
    tmp = store.backup_dir / (name + ".tmp")
    blob = build_zip(data)
    tmp.write_bytes(blob)
    # Read the persisted bytes back and validate before allowing any mutation.
    _, verified = parse_archive(tmp.read_bytes())
    if verified != data:
        raise BackupError('Pre-change backup verification failed')
    os.replace(tmp, final)
    if final.read_bytes() != blob:
        raise BackupError('Pre-change backup persistence verification failed')
    return name

def apply(store, preview_id, mode, policy="keep_local", confirm=False, _fault=None):
    """Apply a previously previewed archive. One SQLite transaction: any error rolls everything back.
    `_fault(step)` is a test hook used to prove rollback."""
    if _PREVIEWS.get(preview_id, {}).get('scoped'):
        import portable
        return portable.apply(store, preview_id, mode, policy, confirm, _fault)
    if mode not in ("merge", "restore"):
        raise BackupError("모드는 merge 또는 restore여야 합니다.")
    if mode == "restore" and confirm is not True:
        raise BackupError("복원은 확인(confirm)이 필요합니다.")
    p = _PREVIEWS.get(preview_id)
    if not p or p["expires"] < time.time() or p["store"] != str(store.path):
        raise ValueError("미리보기가 없거나 만료되었습니다. 파일을 다시 선택해 주세요.")
    inc = p["data"]
    fault = _fault or (lambda step: None)
    conn = sqlite3.connect(store.path, timeout=10, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            local = read_snapshot(conn)
            if mode == 'restore' and conn.execute('SELECT 1 FROM batches LIMIT 1').fetchone():
                raise BackupError('Legacy archive has no batch state; use merge or a scoped full archive')
            # Older archive imports must still protect newer local auxiliary records.
            auxiliary = any(conn.execute('SELECT 1 FROM ' + t + ' LIMIT 1').fetchone()
                            for t in ('batches', 'usage_log', 'seed_reviews'))
            if auxiliary:
                import portable
                protected = portable.read(conn, 'full')
            else:
                protected = local
            backup_name = _auto_backup(store, protected, "pre-restore" if mode == "restore" else "pre-merge")
            fault("after-backup")
            if 'content_extension' in inc:
                package = dict(inc['content_extension']['catalog'])
                if mode == 'merge' and policy == 'keep_local':
                    current = content_catalog.snapshot(conn)
                    for key in ('concepts', 'categories'):
                        have = {row['id'] for row in current[key]}
                        package[key] = [row for row in package[key] if row['id'] not in have]
                package['release'] = 'backup-' + hashlib.sha256(canonical(package)).hexdigest()[:32]
                package['version'] = 1
                content_catalog.import_package(conn, package)
            if mode == "restore":
                for t in ("theory_views", "attempts", "extra_sessions", "tutor_notes", "cards"):
                    conn.execute(f"DELETE FROM {t}")
                conn.execute("DELETE FROM settings")
                fault("after-delete")
                for t in ("cards", "attempts", "theory_views", "extra_sessions", "tutor_notes"):
                    for i, r in enumerate(inc[t]):
                        _insert(conn, t, r)
                        if i == 0:
                            fault("mid-insert-" + t)
                for k, v in inc["settings"].items():
                    conn.execute("INSERT INTO settings(key,value) VALUES (?,?)", (k, json.dumps(v)))
                for cid, payload in conn.execute('SELECT id,payload FROM content_concepts').fetchall():
                    # Pending (unreviewed) seed content stays inert: no study card until it is approved.
                    if content_catalog.is_active(json.loads(payload)):
                        conn.execute("INSERT OR IGNORE INTO cards(id,fsrs) VALUES (?,?)", (cid, Card().to_json()))
                report = restore_report(local, inc)
                after = read_snapshot(conn)
                for t in ("attempts", "theory_views", "extra_sessions", "tutor_notes"):
                    if after[t] != sorted(inc[t], key=lambda r: r["id"]):
                        raise RuntimeError(f"복원 검증 실패: {t}")
                incoming_cards = {r["id"]: r for r in inc["cards"]}
                if any(after_c != incoming_cards.get(after_c["id"], after_c) for after_c in after["cards"]):
                    raise RuntimeError("복원 검증 실패: cards")
            else:
                actions, report, conflicts = plan_merge(local, inc, policy)  # re-planned under the write lock
                report = {"report": report, "conflict_total": len(conflicts)}
                for n, act in enumerate(actions):
                    if act[0] == "setting":
                        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (act[1], json.dumps(act[2])))
                    else:
                        _insert(conn, act[1], act[2], replace=act[0] == "replace")
                    if n == 0:
                        fault("mid-merge")
                after = read_snapshot(conn)
            for aid, qid in inc.get('content_extension', {}).get('question_refs', {}).items():
                # Only bind the incoming reference when its row actually survived merge policy.
                q = conn.execute('SELECT payload FROM content_questions WHERE id=?', (qid,)).fetchone()
                a = conn.execute('SELECT * FROM attempts WHERE id=?', (aid,)).fetchone()
                payload = json.loads(q[0])
                local_attempt = next((row for row in local['attempts'] if row['id'] == aid), None)
                incoming_attempt = next(row for row in inc['attempts'] if row['id'] == aid)
                selected_incoming = mode == 'restore' or local_attempt is None or (
                    policy == 'prefer_backup' and a and {k: a[k] for k in TABLES['attempts']} == incoming_attempt)
                matches = a and (a['concept_id'], a['kind']) == (payload['concept_id'], payload['kind'])
                if matches and a['variant']:
                    v = json.loads(a['variant'])
                    matches = v['id'] == qid and v['prompt'] == a['question']
                else:
                    matches = matches and a['question'] == payload['prompt']
                if selected_incoming and matches:
                    conn.execute('UPDATE attempts SET question_id=? WHERE id=?', (qid, aid))
            if conn.execute("PRAGMA foreign_key_check").fetchall() or conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("무결성 검사 실패")
            fault("before-commit")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    _PREVIEWS.pop(preview_id, None)
    with store.connect() as db:
        store._load_content(db)
    return {"mode": mode, "policy": policy if mode == "merge" else None, "auto_backup": backup_name,
            "result": report, "counts": counts_of(after)}

def list_auto_backups(store):
    d = store.backup_dir
    if not d.is_dir():
        return []
    files = [f for f in d.iterdir() if f.is_file() and AUTO_RE.fullmatch(f.name)]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"name": f.name, "bytes": f.stat().st_size} for f in files[:50]]
