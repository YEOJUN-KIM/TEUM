"""ST-M04 synthetic fixtures (shared by the PC test and the AVD scripts). NEVER touches data/study.sqlite3 or any real ZIP:
every store lives under android/out/m04*/ and the real DB is only stat()-ed (size/mtime), never opened.

make_pc(root, expanded)  -> a synthetic "PC" Store with real FSRS reviews; expanded=True also activates the 19 user-approved
practice concepts (catalog.practice.v1.candidate.json: 19 concepts / 57 questions) through the real seedreview.activate path
with synthetic reviewer evidence (the real approval receipts are personal data and are not used).
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANDROID = HERE.parent
APP = ANDROID.parent / 'app'
sys.path[:0] = [str(APP), str(ANDROID / 'app/src/debug/python'), str(ANDROID / 'app/src/main/python')]

import m01_adapter as m01  # noqa: E402  (debug-source-set helper, PC use only)

REAL_DB = ANDROID.parent / 'data' / 'study.sqlite3'
CANDIDATE = APP / 'seeds' / 'review' / 'catalog.practice.v1.candidate.json'


def real_db_stat():
    out = {}
    for suffix in ('', '-wal', '-shm'):
        p = Path(str(REAL_DB) + suffix)
        out[p.name] = None if not p.exists() else (p.stat().st_size, p.stat().st_mtime_ns)   # stat only: never opened/read
    return out


def _activate(st, concepts):
    """Approve pending concepts (prerequisites first) through the real seedreview.activate path with synthetic evidence."""
    import seedreview
    done, todo = [], list(concepts)
    while todo:                                   # seedreview refuses an inactive prerequisite
        ready = [c for c in todo if all(pid in st.BY_ID for pid in c['prerequisites'])]
        assert ready, ('unsatisfiable prerequisites in fixture', [(c['id'], [x for x in c['prerequisites'] if x not in st.BY_ID]) for c in todo])
        c = ready[0]
        todo.remove(c)
        p = seedreview.preview(st, c['id'])
        qev = {q['id']: 'Synthetic M04 reviewer verified answer key and rubric for fixture question ' + q['id'] for q in p['questions']}
        seedreview.activate(st, c['id'], p['sha256'], 'synthetic-m04-reviewer',
                            'Synthetic M04 reviewer verified lesson theory and example for fixture ' + c['id'], {}, qev, confirm=True)
        done.append(c['id'])
    return done


def activate_base109(st):
    """A fresh Store serves 20 concepts; the real PC DB has all 109 approved. Approve the other 89 (synthetic evidence)."""
    pend = [c for c in st.content_package['concepts'] if c['factual_review']['status'] == 'pending']
    return _activate(st, pend)


def activate_practice(st):
    """Import the pending practice19 candidate (19 concepts / 57 questions) and approve every concept."""
    import catalog
    pkg = json.loads(CANDIDATE.read_text(encoding='utf-8'))
    with st.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        catalog.import_package(db, dict(pkg, release='m04-synthetic-' + pkg['release']))
    with st.connect() as db:
        st._load_content(db)
    return _activate(st, pkg['concepts'])


def review_concepts(st, ids):
    """Real graded FSRS reviews through Store for the given concept ids (kind rotates mcq/written/application; a
    self-chosen practice kind bypasses the prerequisite gate); returns the attempt ids."""
    out = []
    for i, cid in enumerate(ids):
        kind = ('mcq', 'written', 'application')[i % 3]
        q = st.next_question(True, cid, kind)
        if q.get('done'):
            continue
        if q['kind'] == 'mcq':
            st.answer(q['id'], 0)
        else:
            st.answer(q['id'], 'synthetic answer for M04 verification ' + cid)
            st.evaluate(q['id'], 3, 'synthetic evaluation ' + cid)
        out.append(q['id'])
    return out


def build_pc(root, reviews=4):
    """One synthetic PC store evolving like the real one: phase 1 = 109 approved concepts + real reviews/batches (-> zip109),
    phase 2 = + the 19 practice concepts (57 questions) + more reviews (-> zip128). Same DB, so the 109 content is byte-identical."""
    import shutil
    shutil.rmtree(root, ignore_errors=True)
    st = m01._store(root)
    activate_base109(st)
    assert len(st.BY_ID) == 109
    base = sorted(st.BY_ID)[:reviews]
    attempts109 = review_concepts(st, base)
    for deck in ('theory', 'practice', 'ai'):
        st.study_state(deck=deck)                         # creates today's batches/batch_items per deck
    st.save_settings({'daily_review_limit': 33})
    out = {'peer109': clone_clean(st, Path(root) / 'peer109'), 'st': st, 'base': base, 'attempts109': attempts109, 'zip109': export_full(st, Path(root) / 'pc109.zip'),
           'state109': learner_state(st)}
    new_ids = activate_practice(st)
    out['practice_ids'] = new_ids
    out['attempts128'] = review_concepts(st, new_ids[:3])
    st.study_state(deck='practice')
    out['zip128'] = export_full(st, Path(root) / 'pc128.zip')
    out['state128'] = learner_state(st)
    return out


def open_store(root):
    """Re-open a store created by clone_copy/clone_clean (data/study.sqlite3) under its own sandbox root."""
    import store as store_mod
    saved = store_mod.ROOT
    store_mod.ROOT = Path(root).resolve()
    try:
        return store_mod.Store(Path(root) / 'data' / 'study.sqlite3')
    finally:
        store_mod.ROOT = saved


def clone_copy(src, root):
    """An exact peer copy of a store (content AND learner state) that can then diverge."""
    import shutil
    import sqlite3
    from contextlib import closing
    shutil.rmtree(root, ignore_errors=True)
    (Path(root) / 'data').mkdir(parents=True)
    dst = Path(root) / 'data' / 'study.sqlite3'
    with closing(sqlite3.connect(src.path)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b)
    import store as store_mod
    saved = store_mod.ROOT
    store_mod.ROOT = Path(root).resolve()
    try:
        return store_mod.Store(dst)
    finally:
        store_mod.ROOT = saved


def clone_clean(src, root):
    """A 'second PC': same content (byte-identical catalog + receipts) but NO learner state."""
    import shutil
    import sqlite3
    from contextlib import closing
    from fsrs import Card
    shutil.rmtree(root, ignore_errors=True)
    (Path(root) / 'data').mkdir(parents=True)
    dst = Path(root) / 'data' / 'study.sqlite3'
    with closing(sqlite3.connect(src.path)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b)
    with closing(sqlite3.connect(dst)) as c:
        for t in ('theory_views', 'attempts', 'batch_items', 'batches', 'tutor_notes', 'extra_sessions', 'usage_log', 'settings'):
            c.execute('DELETE FROM ' + t)
        c.execute('UPDATE cards SET fsrs=?, level=1, reviews=0, first_seen=NULL, last_review=NULL', (Card().to_json(),))
        c.commit()
    import store as store_mod
    saved = store_mod.ROOT
    store_mod.ROOT = Path(root).resolve()
    try:
        return store_mod.Store(dst)
    finally:
        store_mod.ROOT = saved


def export_full(st, path):
    import backup
    blob, name, _ = backup.build(st, 'zip', 'full')
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(blob)
    return blob


def learner_state(st):
    """Comparable learner state: every table row of the real backup snapshot (cards incl. FSRS JSON, attempts incl.
    fsrs_log history, theory_views, extra_sessions, tutor_notes, settings) + batches/items + deck mapping + content ids."""
    import backup
    import portable
    snap = portable.snapshot(st, 'full')
    pe = snap['portable_extension']['tables']
    pkg = snap['content_extension']['catalog']
    return {
        'cards': {c['id']: c for c in snap['cards']},
        'attempts': {a['id']: a for a in snap['attempts']},
        'theory_views': {r['id']: r for r in snap['theory_views']},
        'extra_sessions': {r['id']: r for r in snap['extra_sessions']},
        'tutor_notes': {r['id']: r for r in snap['tutor_notes']},
        'settings': snap['settings'],
        'batches': {r['id']: r for r in pe['batches']},
        'batch_items': {f"{r['batch_id']}|{r['pos']}": r for r in pe['batch_items']},
        'concepts': sorted(c['id'] for c in pkg['concepts']),
        'questions': sorted(q['id'] for q in pkg['questions']),
        'deck_of': dict(st.DECK_OF),
    }
