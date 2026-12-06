"""Small maintenance helper used by update.ps1 (stdlib + store only). Never prints learner text.

  python -I -X utf8 dbtool.py backup  --db <file> --dest <dir>   consistent copy (sqlite backup API) + verification
  python -I -X utf8 dbtool.py migrate --db <file>                open with the current Store (runs schema migration) + verify
  python -I -X utf8 dbtool.py check   --db <file>                integrity_check + counts only (read-only)

Exit code 0 = OK, 1 = verification failed, 2 = usage/other error. Output is one JSON object on stdout.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"  # app modules live in app/
TABLES = ("cards", "attempts", "extra_sessions", "settings", "theory_views")


def counts(conn):
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES if t in have}


def inspect(path, readonly=True):
    uri = "file:" + urllib.parse.quote(Path(path).as_posix(), safe="/:") + "?mode=ro" if readonly else str(path)
    conn = sqlite3.connect(uri, uri=readonly, timeout=10)
    try:
        return {"integrity": conn.execute("PRAGMA integrity_check").fetchone()[0],
                "user_version": conn.execute("PRAGMA user_version").fetchone()[0],
                "counts": counts(conn)}
    finally:
        conn.close()


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cmd_backup(db, dest):
    db, dest = Path(db), Path(dest)
    if not db.exists():
        return {"ok": True, "skipped": "no database yet"}
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"pre-update-{datetime.now().strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}.sqlite3"
    src = sqlite3.connect("file:" + urllib.parse.quote(db.as_posix(), safe="/:") + "?mode=ro", uri=True, timeout=10)
    try:
        before = counts(src)
        tgt = sqlite3.connect(out)
        try:
            src.backup(tgt)
            tgt.execute("PRAGMA journal_mode=DELETE")  # self-contained single file, no -wal/-shm leftovers
        finally:
            tgt.close()
    finally:
        src.close()
    after = inspect(out)
    ok = after["integrity"] == "ok" and after["counts"] == before
    return {"ok": ok, "backup": str(out), "sha256": sha256(out), "counts": before, "backup_check": after}


def cmd_migrate(db):
    db = Path(db)
    before = inspect(db) if db.exists() else None
    sys.path.insert(0, str(APP))  # -I does not add the script directory
    import os
    os.environ["STUDY_DB"] = str(db)
    from store import Store, SCHEMA_VERSION
    Store(db)
    after = inspect(db)
    ok = after["integrity"] == "ok" and after["user_version"] == SCHEMA_VERSION
    if before:  # migration may add tables/columns but must never lose rows
        ok = ok and all(after["counts"].get(t, 0) >= n for t, n in before["counts"].items())
    return {"ok": ok, "before": before, "after": after, "schema_version": SCHEMA_VERSION}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("backup", "migrate", "check"))
    p.add_argument("--db", required=True)
    p.add_argument("--dest")
    a = p.parse_args()
    try:
        if a.action == "backup":
            if not a.dest:
                p.error("--dest required")
            res = cmd_backup(a.db, a.dest)
        elif a.action == "migrate":
            res = cmd_migrate(a.db)
        else:
            res = {"ok": True, **inspect(a.db)}
    except Exception as exc:  # report, never traceback with data
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(json.dumps(res, ensure_ascii=True))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
