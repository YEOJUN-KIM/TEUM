"""ST-M04 manual PC<->Android ZIP exchange: the Python half of the native SAF flows.

The user picks / creates the file with the Android Storage Access Framework (native code only). The bytes travel through
two FIXED app-private staging files; neither JS nor the archive can name a path. Parsing, validation, preview and apply are
the unchanged desktop backup.py / portable.py (strict ZIP whitelist, size caps, schema + checksum validation, one SQLite
transaction, verified pre-merge safety backup). This module handles bounded staging reads, export self-checks, the full-scope
restriction, staging cleanup, and retention after a successful merge. The preview and export return bridge envelopes. The app UI then applies the previewed archive as a restore (backup is authoritative).
"""
import hashlib
import json
import os
import sys
import traceback
from pathlib import Path

import backup
import m02_bridge as bridge

STAGE_DIR = 'm04'                       # under <filesDir>/m02 ; the native side builds the identical constants
IMPORT_FILE = 'import.zip'
EXPORT_FILE = 'export.zip'
STAGING = (IMPORT_FILE, IMPORT_FILE + '.part', EXPORT_FILE, EXPORT_FILE + '.part', EXPORT_FILE + '.tmp')
AUTO_LIMIT = 3


def _dir():
    return Path(bridge._ROOT) / STAGE_DIR


def _resp(status, body):
    return json.dumps({'status': status, 'body': body}, ensure_ascii=False)


def cleanup():
    """Delete any leftover staging files (process died while a picker/export was open). Never touches the DB."""
    d = _dir()
    for n in STAGING:
        try:
            (d / n).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def _guard():
    return backup, bridge._ST


def prune_auto_backups(directory, current_name):
    """Keep the verified snapshot of the committed import and the two newest older snapshots of the same kind
    (pre-restore or pre-merge)."""
    prefix = current_name.split('-', 2)[0] + '-' + current_name.split('-', 2)[1] + '-'
    try:
        current = directory / current_name
        if current.is_symlink() or not current.is_file():
            return
        older = sorted(
            (p for p in directory.iterdir()
             if p != current and p.name.startswith(prefix) and backup.AUTO_RE.fullmatch(p.name)
             and not p.is_symlink() and p.is_file()),
            key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True,
        )
        for path in older[AUTO_LIMIT - 1:]:
            path.unlink()
    except OSError as e:
        # A cleanup failure must not turn a committed import into a failed response.
        print('m04 auto-backup cleanup:', e, file=sys.stderr)


prune_pre_merge_backups = prune_auto_backups     # compatibility alias for the earlier name


def preview_staged(display_name, size):
    """Read import.zip (bounded), validate and preview it. Nothing is written to the learning DB; the staged file is
    always deleted. `display_name` is only echoed back for the UI (text), `size` must equal the staged length."""
    path = _dir() / IMPORT_FILE
    try:
        backup, st = _guard()
        if st is None:
            return _resp(503, {'detail': '저장소가 아직 준비되지 않았습니다.', 'executed': False})
        if not isinstance(display_name, str) or not isinstance(size, int) or not 0 < size <= backup.MAX_UPLOAD:
            return _resp(422, {'detail': '백업 파일을 확인해 주세요.'})
        with open(path, 'rb') as f:
            raw = f.read(backup.MAX_UPLOAD + 1)
        if len(raw) != size:
            return _resp(422, {'detail': '백업 파일을 읽는 도중 변경되었습니다. 다시 선택해 주세요.'})
        if raw[:4] != b'PK\x03\x04':
            return _resp(422, {'detail': '전체 백업 ZIP 파일만 가져올 수 있어요.'})
        with bridge._LOCK:
            pv = backup.preview(st, raw)
            scope = pv.get('scope')
            if scope not in (None, 'full'):           # content/learner scoped archives are not importable on Android
                backup._PREVIEWS.pop(pv['preview_id'], None)
        return _resp(200, {'file': {'name': display_name[:80], 'bytes': size}, 'preview': pv})
    except backup.BackupError as e:
        return _resp(422, {'detail': str(e)})
    except FileNotFoundError:
        return _resp(422, {'detail': '선택한 파일을 읽을 수 없습니다.'})
    except Exception:
        print('m04 preview error:', traceback.format_exc(), file=sys.stderr)
        return _resp(500, {'detail': '내부 오류가 발생했습니다.'})
    finally:
        try:
            path.unlink()
        except OSError:
            pass


def build_export():
    """Build the full-scope backup ZIP, self-verify it, stage it as export.zip. Read-only on the DB."""
    d = _dir()
    try:
        backup, st = _guard()
        if st is None:
            return _resp(503, {'detail': '저장소가 아직 준비되지 않았습니다.', 'executed': False})
        d.mkdir(parents=True, exist_ok=True)
        with bridge._LOCK:
            blob, name, _ = backup.build(st, 'zip', 'full')
            if len(blob) > backup.MAX_UPLOAD:
                return _resp(413, {'detail': '백업이 20MB를 넘어 내보낼 수 없습니다.'})
            backup.parse_archive(blob)                  # the exact bytes must be importable before we offer them
        tmp, final = d / (EXPORT_FILE + '.tmp'), d / EXPORT_FILE
        tmp.write_bytes(blob)
        os.replace(tmp, final)
        return _resp(200, {'name': name, 'bytes': len(blob), 'sha256': hashlib.sha256(blob).hexdigest()})
    except Exception as e:
        print('m04 export error:', traceback.format_exc(), file=sys.stderr)
        return _resp(500, {'detail': '내보내기 파일을 만들지 못했습니다.'})
