"""Shared test isolation: import this BEFORE server/store in every test module.
Points STUDY_DB at a throwaway DB (safety net so an accidental Store() never opens the real DB)
and fingerprints the real DB files so tests can prove they were not touched."""
import atexit
import hashlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # project root (data/ lives here)
APP = ROOT / "app"  # application package dir: server.py, store.py, static/, seeds/
for _p in (str(ROOT / "tools"), str(APP)):  # app modules (and maintenance tools) import as top-level modules
    if _p not in sys.path:
        sys.path.insert(0, _p)
# Pre-intent suites assume every legacy concept can be introduced. Until concept-form candidates are approved, they run with
# the explicit rollout escape hatch; tests/verify_intent_mix.py clears it to exercise the default 'hold' policy.
os.environ.setdefault("STUDY_INTENT_GAP_POLICY", "serve_existing")
REAL = ROOT / "data" / "study.sqlite3"
_SAFE = tempfile.TemporaryDirectory(prefix="guard-", dir=ROOT / "data") if (ROOT / "data").exists() else None
if _SAFE:
    atexit.register(_SAFE.cleanup)
    os.environ["STUDY_DB"] = str(Path(_SAFE.name) / "guard.sqlite3")

def fingerprint():
    out = {}
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(REAL) + suffix)
        out[p.name] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) if p.exists() else None
    return out

BEFORE = fingerprint()

def assert_real_db_unchanged():
    assert fingerprint() == BEFORE, "real learning DB was touched by tests"
