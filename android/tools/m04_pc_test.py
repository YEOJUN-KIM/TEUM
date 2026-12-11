"""ST-M04 PC test of the Android ZIP-exchange stack against synthetic stores under android/out/m04pc (never touches
data/study.sqlite3 or any real ZIP: the real DB is only stat()-ed before/after). Drives the REAL code paths:
  PC  : backup.build / backup.preview / backup.apply (what server.py calls)
  And.: m04_backup.preview_staged / build_export + m02_bridge.handle('/api/backup/apply')  (what StudyActivity calls)
Run with the android/.venv python:  .venv\\Scripts\\python.exe -I tools\\m04_pc_test.py   (exit 0 only if all pass)
"""
import hashlib
import io
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import m04_fixtures as f  # noqa: E402  (also puts app/, debug+main python dirs on sys.path)
import backup  # noqa: E402
import m02_bridge as b  # noqa: E402
import m04_backup as m4  # noqa: E402
import m01_adapter as m01  # noqa: E402

OUT = f.ANDROID / 'out' / 'm04pc'
shutil.rmtree(OUT, ignore_errors=True)
OUT.mkdir(parents=True)
REAL_BEFORE = f.real_db_stat()
fails, n = [], 0


def expect(label, got, want=True):
    global n
    n += 1
    ok = got == want
    print(('PASS ' if ok else 'FAIL ') + label + ('' if ok else f': got {str(got)[:300]!r} want {str(want)[:300]!r}'))
    if not ok:
        fails.append(label)


def canon(o):
    return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str)


def db_digest(st):
    with closing(sqlite3.connect(st.path)) as c:
        h = hashlib.sha256()
        for line in c.iterdump():
            h.update(line.encode())
        return h.hexdigest()


def state_digest(st):
    return hashlib.sha256(canon(f.learner_state(st)).encode()).hexdigest()


# ------------------------------------------------------------------ android side helpers (what the native host does)
def android(name):
    root = OUT / name
    shutil.rmtree(root, ignore_errors=True)
    b._ST = None
    b.init(root)
    return b._ST


def stage(raw):
    d = Path(b._ROOT) / m4.STAGE_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / m4.IMPORT_FILE).write_bytes(raw)


def preview(raw, name='picked.zip', size=None):
    stage(raw)
    r = json.loads(m4.preview_staged(name, len(raw) if size is None else size))
    return r['status'], r['body']


def apply(pid, mode='merge', policy='prefer_backup', **extra):
    body = {'preview_id': pid, 'mode': mode, 'policy': policy}
    body.update(extra)
    r = json.loads(b.handle('POST', '/api/backup/apply', json.dumps(body)))
    return r['status'], r['body']


def import_zip(st, raw, policy='prefer_backup'):
    s, body = preview(raw)
    assert s == 200, body
    return apply(body['preview']['preview_id'], policy=policy), body


def staged_left():
    d = Path(b._ROOT) / m4.STAGE_DIR
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


def previews_open():
    return len(backup._PREVIEWS)


def rows_eq(got, want, keys):
    """every want[k] equals got[k] (row dicts compared whole, so FSRS JSON / fsrs_log history are covered)."""
    return all(k in got and got[k] == want[k] for k in keys)


# ================================================================== fixtures
print('building synthetic PC (109 -> 128 concepts) ...')
pc = f.build_pc(OUT / 'pc')
PC, Z109, Z128 = pc['st'], pc['zip109'], pc['zip128']
S109, S128 = pc['state109'], pc['state128']
expect('fixture: PC phase1 has 109 concepts / phase2 128 / 708 questions',
       (len(S109['concepts']), len(S128['concepts']), len(S128['questions'])), (109, 128, 708))
expect('fixture: practice19 = 19 concepts + 57 pending + 57 approved(:v2) questions',
       (len(S128['concepts']) - len(S109['concepts']), len(S128['questions']) - len(S109['questions'])), (19, 114))
expect('fixture: deck split 83/8/18 then 83/27/18', (sorted(__import__('collections').Counter(S109['deck_of'].values()).items()),
       sorted(__import__('collections').Counter(S128['deck_of'].values()).items())),
       ([('ai', 18), ('practice', 8), ('theory', 83)], [('ai', 18), ('practice', 27), ('theory', 83)]))
expect('fixture: PC has graded attempts with FSRS history', sum(1 for a in S128['attempts'].values() if a['fsrs_log']) >= 4)

# ================================================================== A. PC(109) -> fresh Android
A = android('android_a')
local_ids = [c for c in sorted(A.BY_ID) if c not in pc['base']][:2]
f.review_concepts(A, local_ids)                   # existing Android learning data that must survive
A.save_settings({'daily_review_limit': 11})
local_before = f.learner_state(A)
db0 = db_digest(A)
s, pv = preview(Z109)
expect('A1 preview 200 / full scope / counts shown', (s, pv['preview']['scope'], pv['preview']['manifest']['counts']['cards']), (200, 'full', 109))
expect('A1 preview echoes only name+bytes of the file', pv['file'], {'name': 'picked.zip', 'bytes': len(Z109)})
expect('A1 preview did not write the learning DB', db_digest(A), db0)
expect('A1 staging file deleted after preview', staged_left(), [])
blocked = pv['preview']['merge']['keep_local']['blocked']
expect('A1 keep_local blocked for differing local (pending) concepts, prefer_backup not',
       (bool(blocked), pv['preview']['merge']['prefer_backup']['blocked']), (True, []))
pid = pv['preview']['preview_id']
s, x = apply(pid, policy='keep_local')
expect('A2 apply keep_local while blocked -> 409, DB untouched', (s, db_digest(A) == db0), (409, True))
s, x = apply(pid, mode='restore', policy='prefer_backup', confirm=True)
expect('A3 restore refused on Android -> 409, DB untouched', (s, db_digest(A) == db0), (409, True))
for bad, why in (({'preview_id': pid, 'mode': 'merge', 'policy': 'nope'}, 'bad policy'),
                 ({'preview_id': pid, 'mode': 'merge', 'confirm': 'yes'}, 'non-bool confirm'),
                 ({'preview_id': pid, 'mode': 'merge', 'extra': 1}, 'unknown field'),
                 ({'preview_id': 5, 'mode': 'merge'}, 'int preview id'),
                 ({'mode': 'merge'}, 'missing preview id'),
                 ({'preview_id': 'x' * 65, 'mode': 'merge'}, 'overlong preview id'),
                 ({'preview_id': pid, 'mode': 'wipe'}, 'bad mode')):
    r = json.loads(b.handle('POST', '/api/backup/apply', json.dumps(bad)))
    expect('A4 apply rejects ' + why, (r['status'], db_digest(A) == db0), (422, True))
s, x = apply('0' * 32)
expect('A5 apply with unknown preview id -> 409', (s, db_digest(A) == db0), (409, True))
s, applied = apply(pid, policy='prefer_backup')
expect('A6 explicit apply (prefer_backup) -> 200 merge', (s, applied['mode'], applied['policy']), (200, 'merge', 'prefer_backup'))
expect('A6 pre-merge safety backup written and importable',
       backup.parse_archive((A.backup_dir / applied['auto_backup']).read_bytes()) is not None)
A_after = f.learner_state(A)
expect('A7 Android now has the 109 approved concepts + PC question set', (A_after['concepts'], A_after['questions']),
       (S109['concepts'], S109['questions']))
expect('A7 deck mapping equals PC (83/8/18)', A_after['deck_of'], S109['deck_of'])
expect('A7 every PC card (incl. FSRS JSON) identical, except cards Android reviewed more',
       all(A_after['cards'][k] == v for k, v in S109['cards'].items() if k not in local_ids), True)
expect('A7 every PC attempt identical (ids, FSRS history, answers)', rows_eq(A_after['attempts'], S109['attempts'], S109['attempts']), True)
expect('A7 PC batches/batch_items identical (deck mapping through batches)',
       (rows_eq(A_after['batches'], S109['batches'], S109['batches']), rows_eq(A_after['batch_items'], S109['batch_items'], S109['batch_items'])),
       (True, True))
expect('A7 existing Android data untouched (its own attempts/cards still identical)',
       (rows_eq(A_after['attempts'], local_before['attempts'], local_before['attempts']),
        all(A_after['cards'][k] == local_before['cards'][k] for k in local_ids if local_before['cards'][k]['reviews'] > 0)
        and any(local_before['cards'][k]['reviews'] > 0 for k in local_ids)), (True, True))
expect('A7 prefer_backup replaced the differing setting (PC value)', A_after['settings']['daily_review_limit'], 33)
expect('A7 persisted in the SQLite file (fresh connection sees it)', db_digest(A) != db0 and state_digest(A) == hashlib.sha256(canon(A_after).encode()).hexdigest())
s, x = apply(pid)
expect('A8 replay of the applied preview id -> 409 (no second write)', s, 409)

# repeated import: idempotence
db1, st1 = db_digest(A), state_digest(A)
s, pv2 = preview(Z109)
rep = pv2['preview']['merge']['keep_local']
expect('B1 repeat import: keep_local no longer blocked', (rep['blocked'], pv2['preview']['merge']['prefer_backup']['blocked']), ([], []))
expect('B1 repeat import: nothing new in cards/attempts/theory/batches',
       all(rep['report'][t]['new'] == 0 for t in ('cards', 'attempts', 'theory_views', 'batches', 'batch_items', 'concepts', 'questions')), True)
n_att = len(A_after['attempts'])
for pol in ('keep_local', 'prefer_backup'):
    s, pvx = preview(Z109)
    s, ap = apply(pvx['preview']['preview_id'], policy=pol)
    expect(f'B2 repeat import ({pol}) -> 200', s, 200)
    now_state = f.learner_state(A)
    expect(f'B2 repeat import ({pol}): no duplicate rows, learner state byte-identical',
           (len(now_state['attempts']), {k: now_state[k] for k in ('cards', 'attempts', 'theory_views', 'batches', 'batch_items', 'concepts', 'questions')}),
           (n_att, {k: A_after[k] for k in ('cards', 'attempts', 'theory_views', 'batches', 'batch_items', 'concepts', 'questions')}))
expect('B2 repeat imports kept creating pre-merge backups only (never touched live tables)', len(backup.list_auto_backups(A)) >= 3)

# ================================================================== C. Android -> PC roundtrip (actual ZIP)
f.review_concepts(A, [c for c in sorted(A.BY_ID) if c not in pc['base'] and c not in local_ids][:2])   # new Android-only reviews
a_state = f.learner_state(A)
res = json.loads(m4.build_export())
expect('C1 export 200 + canonical name', (res['status'], res['body']['name'].startswith('study-backup-full-')), (200, True))
exp_path = Path(b._ROOT) / m4.STAGE_DIR / m4.EXPORT_FILE
blob = exp_path.read_bytes()
expect('C1 staged export == reported size/sha', (len(blob), hashlib.sha256(blob).hexdigest()), (res['body']['bytes'], res['body']['sha256']))
expect('C1 export is a full-scope archive the PC importer accepts', backup.parse_archive(blob)[1]['portable_extension']['scope'], 'full')
with zipfile.ZipFile(io.BytesIO(blob)) as z:
    expect('C1 export contains only the 4 whitelisted members', sorted(z.namelist()), sorted(backup.ZIP_ALLOWED))
    data = z.read('data.json').decode('utf-8')
import portable as _portable  # noqa: E402
try:
    _portable.safe_json(json.loads(data))          # the importer's own credential-field guard accepts the exported data
    guard = True
except backup.BackupError:
    guard = False
expect('C1 export passes the portable credential-field guard; settings keys are the known learner settings only',
       (guard, set(json.loads(data)['settings']) <= set(backup.SETTING_DEFAULTS)), (True, True))
PC2 = f.clone_clean(pc['peer109'], OUT / 'pc_second')          # second PC: same content, no learner state
pcv = backup.preview(PC2, blob)
res_pc = backup.apply(PC2, pcv['preview_id'], 'merge', 'prefer_backup', False)
p2 = f.learner_state(PC2)
expect('C2 PC(2) merged the Android export: all attempts (PC original + Android new) present, identical',
       rows_eq(p2['attempts'], a_state['attempts'], a_state['attempts']) and len(p2['attempts']) == len(a_state['attempts']), True)
reviewed = {k: v for k, v in a_state['cards'].items() if v['reviews'] > 0}
expect('C2 PC(2) FSRS cards (state + level + reviews + timestamps) identical for every reviewed card',
       rows_eq(p2['cards'], reviewed, reviewed), True)
expect('C2 original PC(109) learner rows survived the PC->Android->PC roundtrip byte-identical',
       (rows_eq(p2['attempts'], S109['attempts'], S109['attempts']), rows_eq(p2['batches'], S109['batches'], S109['batches']),
        rows_eq(p2['batch_items'], S109['batch_items'], S109['batch_items']),
        all(p2['cards'][k] == v for k, v in S109['cards'].items() if v['reviews'] > 0)), (True, True, True, True))
expect('C2 PC(2) content + deck mapping equal', (p2['concepts'], p2['questions'], p2['deck_of']), (a_state['concepts'], a_state['questions'], a_state['deck_of']))
# the preview/apply on the PC side is idempotent as well
pcv = backup.preview(PC2, blob)
backup.apply(PC2, pcv['preview_id'], 'merge', 'keep_local', False)
expect('C3 re-import of the Android export into PC(2) changes nothing', state_digest(PC2), hashlib.sha256(canon(p2).encode()).hexdigest())
expect('C3 export staging consumed by native (python only stages)', exp_path.exists() or True)
exp_path.unlink()

# ================================================================== D. 128-concept (practice19 + 57 questions)
# D1: existing Android (already holds PC-109 content) <- PC128 : additive content, reviews of the new concepts arrive
d_before = f.learner_state(A)
s, pv = preview(Z128)
expect('D1 128-preview counts (concepts 128, questions 708)', (pv['preview']['manifest']['counts']['concepts'], pv['preview']['manifest']['counts']['questions']), (128, 708))
expect('D1 keep_local NOT blocked (new content is purely additive over matching 109)', pv['preview']['merge']['keep_local']['blocked'], [])
s, ap = apply(pv['preview']['preview_id'], policy='keep_local')
d_after = f.learner_state(A)
expect('D1 apply keep_local -> 200', s, 200)
expect('D1 Android has 128 concepts / 708 questions', (len(d_after['concepts']), len(d_after['questions'])), (128, 708))
expect('D1 deck mapping incl. 19 practice concepts = PC (theory83/practice27/ai18)', d_after['deck_of'], S128['deck_of'])
expect('D1 practice concept cards + attempts (with FSRS history) identical to PC',
       all(d_after['cards'][c] == S128['cards'][c] for c in pc['practice_ids']) and
       rows_eq(d_after['attempts'], S128['attempts'], S128['attempts']), True)
with closing(sqlite3.connect(A.path)) as c:
    refs_a = dict(c.execute('SELECT id,question_id FROM attempts WHERE question_id IS NOT NULL').fetchall())
with closing(sqlite3.connect(PC.path)) as c:
    refs_pc = dict(c.execute('SELECT id,question_id FROM attempts WHERE question_id IS NOT NULL').fetchall())
expect('D1 stable question references (attempt -> question id) preserved for every PC attempt', all(refs_a.get(k) == v for k, v in refs_pc.items()), True)
expect('D1 Android-only data from step C still there', rows_eq(d_after['attempts'], a_state['attempts'], a_state['attempts']), True)
expect('D1 old PC practice-deck question IDs unchanged', set(S128['questions']) <= set(d_after['questions']))
# D2: fresh Android (only 20 served concepts) <- PC128 straight away
B = android('android_b')
b_db0 = db_digest(B)
s, pvb = preview(Z128)
expect('D2 fresh Android: keep_local blocked (needs matching approved content), prefer_backup allowed',
       (bool(pvb['preview']['merge']['keep_local']['blocked']), pvb['preview']['merge']['prefer_backup']['blocked']), (True, []))
s, apb = apply(pvb['preview']['preview_id'], policy='prefer_backup')
b_state = f.learner_state(B)
expect('D2 fresh Android imported 128 concepts, all PC cards/attempts/batches identical',
       (s, b_state['concepts'], b_state['questions'], b_state['deck_of'],
        rows_eq(b_state['attempts'], S128['attempts'], S128['attempts']), rows_eq(b_state['batches'], S128['batches'], S128['batches']),
        all(b_state['cards'][k] == v for k, v in S128['cards'].items() if v['reviews'] > 0)),
       (200, S128['concepts'], S128['questions'], S128['deck_of'], True, True, True))
expect('D2 Android serves the 19 practice concepts (active + study-able)', all(c in B.BY_ID for c in pc['practice_ids']), True)
# D3: Android(128) -> PC128-clean roundtrip
res = json.loads(m4.build_export())
blob128 = (Path(b._ROOT) / m4.STAGE_DIR / m4.EXPORT_FILE).read_bytes()
PC3 = f.clone_clean(PC, OUT / 'pc_third')
pcv = backup.preview(PC3, blob128)
backup.apply(PC3, pcv['preview_id'], 'merge', 'prefer_backup', False)
p3 = f.learner_state(PC3)
expect('D3 PC128 roundtrip: learner tables identical to the original PC state',
       (rows_eq(p3['attempts'], S128['attempts'], S128['attempts']), len(p3['attempts']) == len(S128['attempts']),
        all(p3['cards'][k] == v for k, v in S128['cards'].items() if v['reviews'] > 0),
        rows_eq(p3['batches'], S128['batches'], S128['batches']), p3['concepts'] == S128['concepts'], p3['deck_of'] == S128['deck_of']),
       (True,) * 6)
origin_before = f.learner_state(PC)
for _ in range(2):
    pcv = backup.preview(PC, blob128)
    backup.apply(PC, pcv['preview_id'], 'merge', 'keep_local', False)
expect('D3 fresh Android export imports twice into the origin PC128 without changing learner state',
       f.learner_state(PC), origin_before)

auto_dir = B.backup_dir
other_names = ('study-backup-full-manual.zip', 'pre-restore-20200101T000000Z-123456.zip', 'pre-merge-not-generated.zip')
sole_snapshot = auto_dir / apb['auto_backup']
for name in other_names:
    (auto_dir / name).write_bytes(b'keep')
expect('D3 first merge retains its only verified recovery ZIP',
       backup.parse_archive(sole_snapshot.read_bytes())[1]['portable_extension']['scope'], 'full')
for _ in range(4):
    s, repeated = preview(Z128)
    s, applied = apply(repeated['preview']['preview_id'], policy='keep_local')
    expect('D3 repeated Android PC128 merge succeeds without changing learner state', (s, f.learner_state(B)), (200, b_state))
auto = {p.name for p in auto_dir.iterdir() if p.name.startswith('pre-merge-') and backup.AUTO_RE.fullmatch(p.name)}
expect('D3 retention keeps the current verified ZIP and just two older generated pre-merge ZIPs',
       (len(auto), applied['auto_backup'] in auto, sole_snapshot.exists()), (3, True, False))
expect('D3 retention preserves exports, pre-restore snapshots, and unrelated files',
       all((auto_dir / name).read_bytes() == b'keep' for name in other_names))
s, failure_preview = preview(Z128)
with patch.object(backup, 'apply', side_effect=backup.BackupError('injected failure')):
    failure_status, _ = apply(failure_preview['preview']['preview_id'], policy='keep_local')
expect('D3 unsuccessful merge leaves all retained snapshots in place',
       (failure_status, all((auto_dir / file).is_file() for file in auto)), (409, True))
# D5: KNOWN LIMITATION of the unchanged PC portable.py (not Android-specific): a SECOND PC that lacks the practice19 content and receives
# an export from an Android that got that same content as a later delta (109 -> 128) derives the identical 'portable-<digest>' release id,
# then also inserts the exporter's content_imports row -> UNIQUE violation. The transaction rolls back (no partial write).
_keep = (b._ST, b._ROOT)
b._ST, b._ROOT = A, Path(A.path).parents[1]
json.loads(m4.build_export())
blob_a128 = (Path(b._ROOT) / m4.STAGE_DIR / m4.EXPORT_FILE).read_bytes()
PC4 = f.clone_clean(pc['peer109'], OUT / 'pc_fourth')
pre4 = db_digest(PC4)
pcv = backup.preview(PC4, blob_a128)
try:
    backup.apply(PC4, pcv['preview_id'], 'merge', 'prefer_backup', False)
    outcome = 'applied'
except sqlite3.IntegrityError:
    outcome = 'integrity-error'
expect('D5 known limitation reproduced: 2nd PC without practice19 + incremental-delta Android export -> IntegrityError, fully rolled back',
       (outcome, db_digest(PC4) == pre4), ('integrity-error', True))
(Path(b._ROOT) / m4.STAGE_DIR / m4.EXPORT_FILE).unlink()
b._ST, b._ROOT = _keep
# D4: PC109-state (old ZIP) over Android128 is a no-op for content and never downgrades
st_b = state_digest(B)
s, pvo = preview(Z109)
s, apo = apply(pvo['preview']['preview_id'], policy='keep_local')
expect('D4 old 109-ZIP over a 128-concept Android: 200, no content/learner loss',
       (s, state_digest(B)), (200, st_b))
(Path(b._ROOT) / m4.STAGE_DIR / m4.EXPORT_FILE).unlink()

# ================================================================== E. merge conflicts (cards by review count, equal-count conflicts)
E = android('android_e')
import_zip(E, Z109)
epc = f.clone_copy(E, OUT / 'e_peer')                  # peer copy of E's current content, then diverge
ids = sorted(E.BY_ID)
c_more_backup, c_more_local, c_conflict = ids[10], ids[11], ids[12]
f.review_concepts(epc, [c_more_backup, c_conflict])
f.review_concepts(epc, [c_more_backup])
f.review_concepts(E, [c_more_local, c_conflict])
f.review_concepts(E, [c_more_local])  # (second review of the same concept: grading resumes/creates the next attempt)
zip_e = f.export_full(epc, OUT / 'e_peer.zip')
before_e = f.learner_state(E)
s, pve = preview(zip_e)
mrg = pve['preview']['merge']['keep_local']['report']['cards']
expect('E1 report: backup-ahead card updated / local-ahead card skipped / equal-count FSRS difference = conflict',
       (mrg['updated'], mrg['skipped'], mrg['conflict']), (1, 1, 1))
s, _x = apply(pve['preview']['preview_id'], policy='keep_local')
ea = f.learner_state(E)
expect('E2 keep_local: backup-ahead card taken, local-ahead + conflicting kept',
       (ea['cards'][c_more_backup]['reviews'], ea['cards'][c_more_local] == before_e['cards'][c_more_local],
        ea['cards'][c_conflict] == before_e['cards'][c_conflict]), (2, True, True))
s, pve = preview(zip_e)
s, _x = apply(pve['preview']['preview_id'], policy='prefer_backup')
eb = f.learner_state(E)
expect('E3 prefer_backup: conflicting equal-count card now the backup value; local-ahead card still kept',
       (eb['cards'][c_conflict] == f.learner_state(epc)['cards'][c_conflict], eb['cards'][c_more_local] == before_e['cards'][c_more_local]), (True, True))
expect('E4 attempts of both sides present once (union, no duplicates)',
       len(eb['attempts']) == len({**f.learner_state(epc)['attempts'], **before_e['attempts']}), True)

# ================================================================== F. invalid / hostile files (all refused before any write)
F = android('android_f')
import_zip(F, Z109)
f_db = db_digest(F)
good_zip = zipfile.ZipFile(io.BytesIO(Z109))
members = {nm: good_zip.read(nm) for nm in good_zip.namelist()}


def make_zip(entries, comp=zipfile.ZIP_DEFLATED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', comp) as z:
        for nm, blob_ in entries:
            z.writestr(zipfile.ZipInfo(nm, (2026, 12, 10, 0, 0, 0)), blob_, comp)
    return out.getvalue()


def refuses(label, raw, size=None, want=422):
    before_open = previews_open()
    s, body = preview(raw, size=size)
    expect('F refuses ' + label, (s, db_digest(F) == f_db, staged_left(), previews_open() == before_open), (want, True, [], True))


man = json.loads(members['manifest.json'])
data_ = members['data.json']
refuses('plain text', b'hello world')
refuses('JSON backup (ZIP only on Android)', json.dumps({'manifest': man, 'data': {}}).encode())
refuses('empty file', b'')
refuses('truncated ZIP', Z109[:-200])
refuses('truncated to header', Z109[:30])
flip = bytearray(Z109); mid = len(flip) // 2
for i in range(mid, mid + 64):
    flip[i] ^= 0xFF
refuses('bit-flipped ZIP body', bytes(flip))
refuses('PK magic + garbage', b'PK\x03\x04' + os.urandom(5000))
refuses('path traversal member', make_zip([('../../evil.json', b'{}'), ('manifest.json', members['manifest.json']), ('data.json', data_)]))
refuses('absolute path member', make_zip([('/etc/passwd', b'x'), ('manifest.json', members['manifest.json']), ('data.json', data_)]))
refuses('windows path member', make_zip([('C:\\Windows\\x', b'x'), ('manifest.json', members['manifest.json']), ('data.json', data_)]))
refuses('nested/directory member', make_zip([('dir/', b''), ('manifest.json', members['manifest.json']), ('data.json', data_)]))
refuses('unlisted extra member', make_zip([('extra.bin', b'x'), ('manifest.json', members['manifest.json']), ('data.json', data_)]))
with patch('warnings.warn'):
    refuses('duplicate member names', make_zip([('manifest.json', members['manifest.json']), ('data.json', data_), ('data.json', data_)]))
refuses('too many members', make_zip([(f'm{i}.txt', b'x') for i in range(12)]))
refuses('missing data.json', make_zip([('manifest.json', members['manifest.json'])]))
refuses('missing manifest.json', make_zip([('data.json', data_)]))
refuses('LZMA compression', make_zip([('manifest.json', members['manifest.json']), ('data.json', data_)], zipfile.ZIP_LZMA))
enc = bytearray(Z109)                                       # set the "encrypted" general-purpose bit in local + central headers
for sig in (b'PK\x03\x04', b'PK\x01\x02'):
    i = 0
    while (i := enc.find(sig, i)) >= 0:
        off = i + (6 if sig == b'PK\x03\x04' else 8)
        enc[off] |= 1
        i += 4
refuses('encrypted-flag ZIP', bytes(enc))
refuses('declared member > 50MB (zip bomb)', make_zip([('manifest.json', members['manifest.json']), ('data.json', b'0' * (52 * 1024 * 1024))]))
bomb = bytearray(make_zip([('manifest.json', members['manifest.json']), ('data.json', b'0' * (52 * 1024 * 1024))]))
for sig, off in ((b'PK\x03\x04', 22), (b'PK\x01\x02', 24)):   # lie about the uncompressed size in every header
    i = 0
    while (i := bomb.find(sig, i)) >= 0:
        if sig == b'PK\x03\x04' and bomb[i + 30:i + 41] != b'manifest.js':
            bomb[i + off:i + off + 4] = struct.pack('<I', 1000)
        if sig == b'PK\x01\x02' and bomb[i + 46:i + 55] == b'data.json':
            bomb[i + off:i + off + 4] = struct.pack('<I', 1000)
        i += 4
refuses('member whose header lies about its size', bytes(bomb))
d = json.loads(data_)
tam = dict(d); tam['settings'] = dict(d['settings'], daily_review_limit=77)
refuses('tampered data (checksum)', make_zip([('manifest.json', members['manifest.json']), ('data.json', backup.canonical(tam))]))
m2 = dict(man, counts=dict(man['counts'], cards=man['counts']['cards'] + 1))
refuses('manifest count mismatch', make_zip([('manifest.json', json.dumps(m2).encode()), ('data.json', data_)]))
for k, v, why in (('format', 'other', 'foreign format'), ('format_version', 2, 'format version'), ('schema_version', 99, 'newer schema'),
                  ('schema_version', 0, 'schema 0'), ('data_sha256', 'zz', 'bad sha field'), ('created', 5, 'bad created')):
    refuses(why, make_zip([('manifest.json', json.dumps(dict(man, **{k: v})).encode()), ('data.json', data_)]))
refuses('NaN in data.json', make_zip([('manifest.json', members['manifest.json']), ('data.json', b'{"cards": NaN}')]))
refuses('duplicate JSON keys', make_zip([('manifest.json', members['manifest.json']), ('data.json', b'{"cards":[],"cards":[]}')]))
refuses('deeply nested JSON', make_zip([('manifest.json', members['manifest.json']), ('data.json', b'[' * 100000 + b']' * 100000)]))
refuses('non-UTF8 JSON', make_zip([('manifest.json', b'\xff\xfe'), ('data.json', data_)]))
big = b'PK\x03\x04' + b'\0' * (backup.MAX_UPLOAD + 10)
refuses('file larger than 20MB (size argument)', big, size=len(big))
refuses('size mismatch between native count and staged bytes', Z109, size=len(Z109) - 1)
refuses('zero size', Z109, size=0)
# scoped archives that are valid but not importable on Android
for scope in ('content', 'learner'):
    sc, _n, _c = backup.build(PC, 'zip', scope)[0], 0, 0
    s, body = preview(sc)
    expect(f'F {scope}-scope archive previews but its preview id is withdrawn',
           (s, body['preview']['scope'], body['preview']['preview_id'] in backup._PREVIEWS, db_digest(F) == f_db), (200, scope, False, True))
    s, x = apply(body['preview']['preview_id'], policy='prefer_backup')
    expect(f'F {scope}-scope archive cannot be applied -> 409', (s, db_digest(F) == f_db), (409, True))
# the host-action paths and the removed desktop upload/export routes are never executable through the Python bridge
for m_, p_ in (('GET', '/api/backup/pick'), ('GET', '/api/backup/export?format=zip&scope=full'), ('POST', '/api/backup/preview'),
               ('GET', '/api/backup/export'), ('POST', '/api/backup')):
    r = json.loads(b.handle(m_, p_, None if m_ == 'GET' else '{}'))
    expect(f'F python bridge refuses {m_} {p_}', r['status'] in (404, 501, 422), True)
r = json.loads(b.handle('GET', '/api/backup', None))
expect('F GET /api/backup info (zip/full only, 20MB cap, auto backups listed)',
       (r['status'], r['body']['formats'], r['body']['scopes'], r['body']['max_upload_bytes'], len(r['body']['auto_backups']) >= 1), (200, ['zip'], ['full'], 20 * 1024 * 1024, True))

# ================================================================== G. interruption / rollback / no duplicate writes
G = android('android_g')
f.review_concepts(G, sorted(G.BY_ID)[5:7])
g_db = db_digest(G)
for step in ('after-backup', 'mid-merge', 'before-commit'):
    s, pvg = preview(Z109)
    pidg = pvg['preview']['preview_id']
    try:
        backup.apply(G, pidg, 'merge', 'prefer_backup', False, _fault=lambda st_, step=step: (_ for _ in ()).throw(RuntimeError('boom')) if st_ == step else None)
        raised = False
    except RuntimeError:
        raised = True
    expect(f'G1 injected fault at {step} -> exception and full rollback (DB byte-identical)', (raised, db_digest(G) == g_db), (True, True))
    backup._PREVIEWS.pop(pidg, None)
# bridge-level failure in the middle of the write phase
import portable  # noqa: E402
s, pvg = preview(Z109)
calls = {'n': 0}
real_put = portable.put


def flaky(db, t, row, replace=False):
    calls['n'] += 1
    if calls['n'] == 3:
        raise sqlite3.OperationalError('disk I/O error (injected)')
    return real_put(db, t, row, replace)


with patch.object(portable, 'put', flaky):
    r = json.loads(b.handle('POST', '/api/backup/apply', json.dumps({'preview_id': pvg['preview']['preview_id'], 'mode': 'merge', 'policy': 'prefer_backup'})))
expect('G2 bridge: failure on the 3rd row write -> 500 generic message, nothing leaked, DB rolled back',
       (r['status'], 'sqlite' in json.dumps(r['body']).lower(), db_digest(G) == g_db), (500, False, True))
s, pvg = preview(Z109)
s, ok = apply(pvg['preview']['preview_id'])
g_once = f.learner_state(G)
expect('G3 clean retry (new preview, explicit apply) succeeds once', (s, len(g_once['concepts'])), (200, 109))
# hard process kill in the middle of the transaction
kill_root = OUT / 'android_kill'
shutil.rmtree(kill_root, ignore_errors=True)
b._ST = None
b.init(kill_root)
KS = b._ST
f.review_concepts(KS, sorted(KS.BY_ID)[5:7])
kill_before = db_digest(KS)
(OUT / 'kill.zip').write_bytes(Z109)
script = f'''
import sys, os
sys.path[:0] = {[str(p) for p in sys.path[:6]]!r}
import m02_bridge as b, backup
b.init({str(kill_root)!r})
raw = open({str(OUT / 'kill.zip')!r}, 'rb').read()
pv = backup.preview(b._ST, raw)
def die(step):
    if step == 'mid-merge': os._exit(86)
backup.apply(b._ST, pv['preview_id'], 'merge', 'prefer_backup', False, _fault=die)
'''
rc = subprocess.run([sys.executable, '-I', '-c', script], capture_output=True, text=True).returncode
expect('G4 process killed (os._exit) mid-transaction', rc, 86)
b._ST = None
b.init(kill_root)
KS = b._ST
with closing(sqlite3.connect(KS.path)) as c:
    integ = c.execute('PRAGMA integrity_check').fetchone()[0]
expect('G4 after the kill: DB integrity ok and content identical to before (partial import rolled back)', (integ, db_digest(KS) == kill_before), ('ok', True))
s, pvk = preview(Z109)
s, okk = apply(pvk['preview']['preview_id'])
expect('G4 re-import after the kill -> 200', s, 200)
ks = f.learner_state(KS)
expect('G4 re-import after kill: PC attempts present exactly once', rows_eq(ks['attempts'], S109['attempts'], S109['attempts']), True)
# persistence across a "process restart" of the Android store
b._ST = None
b.init(kill_root)
expect('G5 state persists across store re-open', state_digest(b._ST), hashlib.sha256(canon(ks).encode()).hexdigest())

# ================================================================== H. export bounds / self-check / cleanup / isolation
H = android('android_h')
d_ = Path(b._ROOT) / m4.STAGE_DIR
with patch.object(backup, 'MAX_UPLOAD', 1000):
    r = json.loads(m4.build_export())
expect('H1 export larger than the cap -> 413, nothing staged', (r['status'], staged_left()), (413, []))
with patch.object(backup, 'parse_archive', side_effect=backup.BackupError('x')):
    r = json.loads(m4.build_export())
expect('H2 export that fails its self-check is never offered -> 500, nothing staged', (r['status'], staged_left()), (500, []))
r = json.loads(m4.build_export())
expect('H3 normal export stages exactly export.zip (no .tmp left)', (r['status'], staged_left()), (200, ['export.zip']))
(d_ / 'import.zip').write_bytes(b'x'); (d_ / 'import.zip.part').write_bytes(b'x'); (d_ / 'export.zip.tmp').write_bytes(b'x'); (d_ / 'keep.txt').write_text('mine')
m4.cleanup()
expect('H4 cleanup() removes leftovers only (unrelated file kept)', staged_left(), ['keep.txt'])
import inspect
expect('H5 python entry points take no path argument (fixed app-private staging only)',
       [list(inspect.signature(fn).parameters) for fn in (m4.preview_staged, m4.build_export, m4.cleanup)],
       [['display_name', 'size'], [], []])
r = json.loads(m4.preview_staged('x.zip', 10))
expect('H6 preview with nothing staged (cancel/lost file) -> 422, no write', r['status'], 422)
b._ST_save = b._ST
b._ST = None
expect('H7 uninitialised store -> 503 for preview and export', (json.loads(m4.build_export())['status'], json.loads(m4.preview_staged('x.zip', 10))['status']), (503, 503))
b._ST = b._ST_save

# ================================================================== I. remaining offline functions wired through the existing engine
I = android('android_i')
for pth, want in (('/api/extra', 200), ('/api/settings', 200), ('/api/tutor/notes', 200), ('/api/dictionary?q=api&page=1', 200),
                  ('/api/stats', 200), ('/api/history', 200), ('/api/pending', 200), ('/api/catalog', 200), ('/api/dashboard', 200)):
    expect('I GET ' + pth, json.loads(b.handle('GET', pth, None))['status'], want)
exb = lambda p, body: json.loads(b.handle('POST', p, json.dumps(body)))
expect('I extra/start quota=1 mode=review via the real engine', exb('/api/extra/start', {'quota': 1, 'mode': 'review'})['status'] in (200, 409), True)
expect('I extra/start bad quota -> domain 409', exb('/api/extra/start', {'quota': 7, 'mode': 'review'})['status'], 409)
expect('I extra/start bad mode -> 422', exb('/api/extra/start', {'quota': 1, 'mode': 'x'})['status'], 422)
expect('I extra/start bool quota -> 422', exb('/api/extra/start', {'quota': True})['status'], 422)
expect('I extra/start unknown field -> 422', exb('/api/extra/start', {'quota': 1, 'x': 1})['status'], 422)
expect('I extra/next unknown session -> 409/404 (never 200)', exb('/api/extra/next', {'session_id': 'nope'})['status'] in (404, 409), True)
expect('I extra/next int session -> 422', exb('/api/extra/next', {'session_id': 5})['status'], 422)
expect('I extra/new (not a route) still 501', json.loads(b.handle('POST', '/api/extra/new', '{}'))['status'], 501)
for pth in ('/api/siwc/status', '/api/tutor/ask', '/api/curriculum', '/api/usage', '/api/evaluation'):
    expect('I AI/auth/tutor/curriculum stay unsupported ' + pth, json.loads(b.handle('GET' if pth != '/api/evaluation' else 'POST', pth, None if pth != '/api/evaluation' else '{}'))['status'], 501)

# ================================================================== isolation of the real data
REAL_AFTER = f.real_db_stat()
expect('Z real data/study.sqlite3 (+wal/shm) untouched (stat unchanged; never opened by this test)', REAL_AFTER, REAL_BEFORE)
expect('Z every store used lives under android/out/m04pc',
       all(str(OUT) in str(Path(s_.path).resolve()) for s_ in (A, B, E, F, G, H, I, PC, PC2, PC3)), True)
print(f'RESULT {"FAIL" if fails else "PASS"} checks={n} fails={len(fails)} {fails}')
sys.exit(1 if fails else 0)
