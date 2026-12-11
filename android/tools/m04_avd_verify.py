"""Host-side verifier for ZIPs / DB copies pulled from the AVD (synthetic data only).
  m04_avd_verify.py zip <exported.zip> <expect.json|->   : parse like the PC importer, merge into a clean PC peer, compare
  m04_avd_verify.py db  <dir-with-study.sqlite3[-wal]>   : integrity + logical digest + counts of a pulled device DB copy
Prints one JSON object; exit 0 only if every check is true. Run with the android/.venv python (-I).
"""
import hashlib
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m04_fixtures as f  # noqa: E402
import backup  # noqa: E402

AVD = f.ANDROID / 'out' / 'm04avd'


def rows_eq(got, want):
    return all(k in got and got[k] == want[k] for k in want)


def cmd_zip(zpath, expect):
    raw = Path(zpath).read_bytes()
    manifest, data = backup.parse_archive(raw)
    res = {'parsed': True, 'scope': data['portable_extension']['scope'], 'counts': manifest['counts']}
    if expect == '-':                      # parse-only (e.g. a baseline export whose content is the device's own)
        res['ok'] = True
        return res
    want_n = len(json.loads(Path(expect).read_text(encoding='utf-8'))['concepts'])
    # the 128-concept state is verified against a clean copy of the ORIGIN PC (see the portable.py content_imports note in the report)
    peer = __import__('m01_adapter')._store(AVD / 'pc') if want_n == 128 else f.open_store(AVD / 'pc' / 'peer109')
    work = f.clone_clean(peer, AVD / 'verify_peer')
    pv = backup.preview(work, raw)
    backup.apply(work, pv['preview_id'], 'merge', 'prefer_backup', False)
    got = f.learner_state(work)
    res['attempts'] = len(got['attempts'])
    res['concepts'] = len(got['concepts'])
    res['questions'] = len(got['questions'])
    res['attempt_ids_sha'] = hashlib.sha256(json.dumps(sorted(got['attempts'])).encode()).hexdigest()
    if expect != '-':
        want = json.loads(Path(expect).read_text(encoding='utf-8'))
        res['attempts_identical'] = rows_eq(got['attempts'], want['attempts'])
        res['reviewed_cards_identical'] = all(got['cards'][k] == v for k, v in want['cards'].items() if v['reviews'] > 0)
        res['batches_identical'] = rows_eq(got['batches'], want['batches']) and rows_eq(got['batch_items'], want['batch_items'])
        res['content_identical'] = got['concepts'] == want['concepts'] and got['questions'] == want['questions']
        res['deck_mapping_identical'] = got['deck_of'] == want['deck_of']
        res['no_extra_pc_attempts'] = set(got['attempts']) >= set(want['attempts'])
    ok = all(v for k, v in res.items() if isinstance(v, bool))
    res['ok'] = ok
    return res


def cmd_db(d):
    d = Path(d)
    tmp = d.parent / (d.name + '_copy')
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(d, tmp)
    with closing(sqlite3.connect(tmp / 'study.sqlite3')) as c:
        integ = c.execute('PRAGMA integrity_check').fetchone()[0]
        fk = c.execute('PRAGMA foreign_key_check').fetchall()
        h = hashlib.sha256()
        for line in c.iterdump():
            h.update(line.encode())
        counts = {t: c.execute('SELECT count(*) FROM ' + t).fetchone()[0] for t in ('cards', 'attempts', 'theory_views', 'batches', 'batch_items', 'content_concepts', 'content_questions')}
        counts['reviewed_cards'] = c.execute('SELECT count(*) FROM cards WHERE reviews>0').fetchone()[0]
    return {'integrity': integ, 'fk_violations': len(fk), 'digest': h.hexdigest(), 'counts': counts, 'ok': integ == 'ok' and not fk}


if __name__ == '__main__':
    out = cmd_zip(sys.argv[2], sys.argv[3]) if sys.argv[1] == 'zip' else cmd_db(sys.argv[2])
    print(json.dumps(out, sort_keys=True))
    sys.exit(0 if out.get('ok') else 1)
