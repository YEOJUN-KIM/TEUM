"""ST-M01 minimal adapter (DEBUG BUILD / PC HARNESS ONLY - lives in src/debug, never packaged in release): drives the REAL store/backup/portable/fsrs code against a synthetic DB.

Runs identically on PC (Python 3.14) and Android (Chaquopy). Never touches data/study.sqlite3.
"""
import hashlib
import json
import sys
import time
from pathlib import Path


def _store(root):
    """Open the synthetic Store. The 'inside POC' root guard is overridden ONLY while constructing, then restored
    (no lasting process-global change)."""
    import store as store_mod
    root = Path(root).resolve()
    saved = store_mod.ROOT
    store_mod.ROOT = root  # relocate the 'inside POC' DB guard to the synthetic sandbox (checked at construction)
    try:
        return store_mod.Store(root / 'data' / 'synth.sqlite3')
    finally:
        store_mod.ROOT = saved


def _canon(o):
    return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def state(st):
    """Digest of the learner-visible state (cards/FSRS JSON + attempts) for cross-platform comparison."""
    import portable
    snap = portable.snapshot(st, 'full')
    with st.connect() as db:
        cards = {r['id']: [r['fsrs'], r['level'], r['reviews']] for r in db.execute('SELECT * FROM cards')}
    graded = sorted(a['id'] for a in snap['attempts'] if a['status'] == 'graded')
    reviewed = {k: v for k, v in cards.items() if v[2] > 0}
    return {'attempts': len(snap['attempts']), 'graded_ids': graded, 'reviewed_cards': reviewed,
            'reviewed_sha256': hashlib.sha256(_canon(reviewed)).hexdigest(),
            'attempts_sha256': hashlib.sha256(_canon(sorted(snap['attempts'], key=lambda r: r['id']))).hexdigest()}


def review(st, n, skip=()):
    """Run n real FSRS reviews through Store (start_quiz -> answer -> evaluate)."""
    done = []
    for cid in sorted(st.BY_ID):
        if len(done) >= n:
            break
        if cid in skip:
            continue
        q = st.start_quiz(cid)
        if q.get('done'):
            continue
        if q['kind'] == 'mcq':
            res = st.answer(q['id'], 0)
        else:
            st.answer(q['id'], 'synthetic answer for M01 verification')
            res = st.evaluate(q['id'], 3, 'synthetic evaluation')
        done.append({'concept': cid, 'attempt': q['id'], 'kind': q['kind'], 'due': res.get('due')})
    return done


def export_zip(st, path):
    import backup
    blob, _, _ = backup.build(st, 'zip', scope='full')
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(blob)
    return hashlib.sha256(blob).hexdigest()


def import_zip(st, path, mode='merge', policy='keep_local'):
    import backup
    pv = backup.preview(st, Path(path).read_bytes())
    res = backup.apply(st, pv['preview_id'], mode, policy, confirm=(mode == 'restore'))
    return {'mode': mode, 'counts': res.get('counts')}


def run_pc_seed(root, zip_out, n=2):
    st = _store(root)
    done = review(st, n)
    return {'role': 'pc_seed', 'reviews': done, 'zip_sha256': export_zip(st, zip_out), 'state': state(st)}


def run_pc_import(root, zip_in):
    st = _store(root)
    imp = import_zip(st, zip_in)
    return {'role': 'pc_import', 'import': imp, 'state': state(st)}


def run_android(files_dir):
    t0 = time.time()
    root = Path(files_dir) / 'sandbox'
    inbox = Path(files_dir) / 'inbox' / 'pc.zip'
    outbox = Path(files_dir) / 'outbox'
    out = {'role': 'android', 'python': sys.version.split()[0], 'platform': sys.platform}
    import fsrs
    out['fsrs'] = getattr(fsrs, '__version__', None) or 'import-ok'
    try:
        from importlib.metadata import version
        out['fsrs'] = version('fsrs')
    except Exception:
        pass
    st = _store(root)
    if inbox.exists():
        out['pc_state_before'] = state(st)['reviewed_sha256']
        out['import'] = import_zip(st, inbox)
        out['state_after_import'] = state(st)
        out['reviews'] = review(st, 1, skip=set(out['state_after_import']['reviewed_cards']))
    else:
        out['reviews'] = review(st, 2)
    out['zip_sha256'] = export_zip(st, outbox / 'android.zip')
    out['state'] = state(st)
    out['elapsed_s'] = round(time.time() - t0, 2)
    (outbox / 'result.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return json.dumps({k: v for k, v in out.items() if k not in ('state', 'state_after_import')} |
                      {'reviewed_sha256': out['state']['reviewed_sha256'],
                       'attempts_sha256': out['state']['attempts_sha256']}, ensure_ascii=False)
