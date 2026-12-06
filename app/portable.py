"""Scoped portable archives. SQL identifiers come only from the allowlists below.

Approval receipts are historical local assertions, never a fresh approval. No auth
files, provider configuration, environment variables or arbitrary settings export.
"""
import copy
import hashlib
import json
import sqlite3
import time
import uuid

import backup as b
import catalog
import refill
import question_import
from store import SETTING_DEFAULTS, USAGE_FEATURES

SCOPES = ('content', 'learner', 'full')
LEARNER = {
    'batches': ['id', 'day', 'phase', 'created', 'quiz_started', 'completed'],
    'batch_items': ['batch_id', 'pos', 'concept_id', 'theory', 'attempt_id'],
    'usage_log': ['id', 'ts', 'feature', 'model', 'ok', 'latency_ms', 'input_tokens',
                  'output_tokens', 'total_tokens', 'token_meta', 'error_code'],
}
CONTENT = {
    'seed_reviews': ['id', 'concept_id', 'created', 'before_sha256', 'after_sha256', 'receipt'],
    'question_import_receipts': ['id', 'created', 'payload'],
    'content_revisions': ['concept_id', 'release', 'version', 'payload'],
    'content_imports': ['release', 'version', 'sha256'],
    'curriculum_priorities': ['target', 'priority'],
}
EXTRA = dict(LEARNER, **CONTENT)
KEYS = {'batch_items': ('batch_id', 'pos'), 'content_revisions': ('concept_id', 'release', 'version'),
        'content_imports': ('release', 'version'), 'curriculum_priorities': ('target',)}
SENSITIVE = {'access_token', 'refresh_token', 'id_token', 'api_key', 'password', 'client_secret',
             'authorization', 'credentials', 'credential', 'secret', 'cookie', 'cookies'}


def digest(obj):
    return hashlib.sha256(b.canonical(obj)).hexdigest()


def safe_json(value):
    if isinstance(value, dict):
        if any(str(k).lower() in SENSITIVE and not (isinstance(v, dict) and
               set(v) == {'title', 'category', 'sha256', 'active'}) for k,v in value.items()):
            raise b.BackupError('Credential fields are not portable')
        for v in value.values():
            safe_json(v)
    elif isinstance(value, list):
        for v in value:
            safe_json(v)
    return value


def key(table, row):
    return tuple(row[k] for k in KEYS.get(table, ('id',)))


def read(db, scope):
    if scope not in SCOPES:
        raise b.BackupError('Unknown export scope')
    core = b.read_snapshot(db)
    package = catalog.snapshot(db)
    refs = {r[0]: r[1] for r in db.execute('SELECT id,question_id FROM attempts WHERE question_id IS NOT NULL')}
    # Metadata and hashes allow a learner archive to warn without shipping content.
    deps = dict(concepts={c['id']: dict(title=c['lesson']['title'], category=c['category'],
                                     sha256=digest(c), active=catalog.is_active(c)) for c in package['concepts']},
                questions={q['id']: dict(concept_id=q['concept_id'], kind=q['kind'], sha256=digest(q))
                           for q in package['questions']})
    if scope == 'content':
        core = {t: [] for t in b.TABLES}
        core['settings'] = {}
        refs = {}
    core.pop('content_extension', None)
    if scope != 'learner':
        core['content_extension'] = dict(catalog=package, question_refs=refs)
    available = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    tables = {t: [dict(r) for r in db.execute('SELECT ' + ','.join(cols) + ' FROM ' + t)]
              if t in available else [] for t, cols in EXTRA.items()
              if (t in LEARNER and scope != 'content') or (t in CONTENT and scope != 'learner')}
    for t in tables:
        tables[t].sort(key=lambda r: key(t, r))
    refill_settings = dict(refill.DEFAULTS)
    row = db.execute("SELECT value FROM settings WHERE key='content_refill'").fetchone()
    if row:
        refill_settings = json.loads(row[0])
    core['portable_extension'] = dict(version=1, scope=scope, dependencies=deps,
                                      question_refs=refs, tables=tables,
                                      refill_settings=refill_settings if scope != 'learner' else None)
    safe_json(core)
    return core


def snapshot(store, scope):
    with store.connect() as db:
        db.execute('BEGIN')
        return validate(read(db, scope), b.SCHEMA_VERSION)


def validate(data, sv):
    try:
        return _validate(data, sv)
    except b.BackupError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError) as exc:
        raise b.BackupError('Malformed scoped archive') from exc


def _validate(data, sv):
    e = data['portable_extension']
    if (not isinstance(e, dict) or set(e) != {'version', 'scope', 'dependencies', 'question_refs', 'tables', 'refill_settings'}
            or type(e['version']) is not int or e['version'] != 1 or e['scope'] not in SCOPES):
        raise b.BackupError('Invalid portable extension')
    safe_json(data)
    scope, deps = e['scope'], e['dependencies']
    if not isinstance(deps, dict) or set(deps) != {'concepts', 'questions'}:
        raise b.BackupError('Invalid dependencies')
    for kind in deps:
        if not isinstance(deps[kind], dict) or len(deps[kind]) > b.MAX_ROWS:
            raise b.BackupError('Invalid dependency rows')
        for rid, row in deps[kind].items():
            if not isinstance(rid, str) or not catalog.ID.fullmatch(rid) or not isinstance(row, dict):
                raise b.BackupError('Invalid dependency ID')
            expected = {'title', 'category', 'sha256', 'active'} if kind == 'concepts' else {'concept_id', 'kind', 'sha256'}
            if set(row) != expected or not isinstance(row['sha256'], str) or not b.re.fullmatch('[a-f0-9]{64}', row['sha256']):
                raise b.BackupError('Invalid dependency fingerprint')
            if kind == 'concepts':
                b._text(row['title'], 'dependency title', 1000, minlen=1)
                b._text(row['category'], 'dependency category', 100, minlen=1)
                if type(row['active']) is not bool:
                    raise b.BackupError('Invalid dependency status')
            elif row['concept_id'] not in deps['concepts'] or row['kind'] not in catalog.KINDS:
                raise b.BackupError('Invalid question dependency')
    core = {k: v for k, v in data.items() if k != 'portable_extension'}
    if scope == 'content':
        if any(core.get(t) != [] for t in b.TABLES) or core.get('settings') != {}:
            raise b.BackupError('Content archive contains learner records')
        core['settings'] = dict(SETTING_DEFAULTS)
    if (scope == 'learner') == ('content_extension' in core):
        raise b.BackupError('Archive content does not match scope')
    clean = b.validate_data(core, sv, deps['concepts'])
    if scope == 'content':
        clean['settings'] = {}
    if 'content_extension' in clean:
        package = clean['content_extension']['catalog']
        if clean['content_extension']['question_refs'] != e['question_refs']:
            raise b.BackupError('Conflicting stable question reference maps')
        if ({c['id']: digest(c) for c in package['concepts']} != {k: v['sha256'] for k, v in deps['concepts'].items()}
                or {q['id']: digest(q) for q in package['questions']} != {k: v['sha256'] for k, v in deps['questions'].items()}):
            raise b.BackupError('Dependency metadata differs from content')
    expected = {t for t in EXTRA if (t in LEARNER and scope != 'content') or (t in CONTENT and scope != 'learner')}
    if not isinstance(e['tables'], dict) or set(e['tables']) != expected:
        raise b.BackupError('Invalid scoped tables')
    for t, rows in e['tables'].items():
        if not isinstance(rows, list) or len(rows) > b.MAX_ROWS:
            raise b.BackupError('Invalid portable row count')
        seen = set()
        for r in rows:
            b._exact(r, EXTRA[t], t)
            for col in ('id', 'batch_id', 'concept_id', 'release'):
                if col in r and (not isinstance(r[col],str) or not catalog.ID.fullmatch(r[col])):
                    raise b.BackupError('Invalid portable identity: '+t+'.'+col)
            identity = key(t, r)
            if identity in seen:
                raise b.BackupError('Duplicate portable row')
            seen.add(identity)
            for col, value in r.items():
                if col in ('version', 'pos', 'priority', 'ok', 'latency_ms', 'input_tokens', 'output_tokens', 'total_tokens'):
                    b._int(value, t + '.' + col, 0, 10**12, col in ('latency_ms', 'input_tokens', 'output_tokens', 'total_tokens'))
                elif value is not None:
                    b._text(value, t + '.' + col, 4_000_000)
            if t == 'batches':
                b.date.fromisoformat(r['day'])
                if r['phase'] not in ('theory', 'quiz', 'done'):
                    raise b.BackupError('Invalid batch phase')
                for col in ('created', 'quiz_started', 'completed'):
                    b._ts(r[col], col, col != 'created')
            if t == 'batch_items':
                if r['concept_id'] not in deps['concepts'] or r['theory'] not in (None, 'review_easy', 'understood', 'not_understood'):
                    raise b.BackupError('Invalid batch item')
            if t == 'usage_log':
                b._ts(r['ts'], 'usage timestamp')
                if r['feature'] not in USAGE_FEATURES or r['ok'] not in (0, 1):
                    raise b.BackupError('Invalid usage record')
                if r['token_meta'] not in ('reported', 'unavailable'):
                    raise b.BackupError('Invalid usage token metadata')
            if t == 'seed_reviews':
                if r['concept_id'] not in deps['concepts']:
                    raise b.BackupError('Audit references missing concept')
                for col in ('before_sha256', 'after_sha256'):
                    if not isinstance(r[col], str) or not b.re.fullmatch('[a-f0-9]{64}', r[col]):
                        raise b.BackupError('Invalid audit hash')
            if t in ('seed_reviews','question_import_receipts'):
                b._ts(r['created'],t+'.created')
            if t == 'content_imports' and (r['version'] < 1 or not isinstance(r['sha256'],str) or not b.re.fullmatch('[a-f0-9]{64}',r['sha256'])):
                raise b.BackupError('Invalid content import receipt')
            if t == 'content_revisions' and (r['version'] < 1 or r['concept_id'] not in deps['concepts']):
                raise b.BackupError('Missing historical concept dependency')
            if t == 'curriculum_priorities':
                categories={r['category'] for r in deps['concepts'].values()}
                if not isinstance(r['target'],str) or r['target'] not in set(deps['concepts'])|categories or r['priority'] > 100:
                    raise b.BackupError('Invalid curriculum priority')
            if t in ('seed_reviews', 'question_import_receipts', 'content_revisions'):
                col = 'receipt' if t == 'seed_reviews' else 'payload'
                parsed=safe_json(b._loads(r[col].encode(), col))
                if not isinstance(parsed, dict):
                    raise b.BackupError('Invalid historical JSON')
                if t == 'content_revisions' and parsed.get('id') != r['concept_id']:
                    raise b.BackupError('Historical concept identity mismatch')
    refs = e['question_refs']
    if not isinstance(refs, dict):
        raise b.BackupError('Invalid question references')
    attempts = {a['id']: a for a in clean['attempts']}
    sessions={r['id'] for r in clean['extra_sessions']}
    for a in attempts.values():
        if (a['variant'] or a['concept_id'] not in catalog.LEGACY_IDS) and a['id'] not in refs:
            raise b.BackupError('Attempt requires a stable question dependency')
        if a['extra_session'] is not None and a['extra_session'] not in sessions:
            raise b.BackupError('Missing extra session dependency')
    for view in clean['theory_views']:
        if view['attempt_id'] is not None:
            a=attempts.get(view['attempt_id'])
            if not a or a['concept_id'] != view['concept_id']:
                raise b.BackupError('Missing theory view attempt dependency')
    for aid, qid in refs.items():
        if aid not in attempts or not isinstance(qid, str) or qid not in deps['questions']:
            raise b.BackupError('Missing stable question dependency')
        a, q = attempts[aid], deps['questions'][qid]
        if (a['concept_id'], a['kind']) != (q['concept_id'], q['kind']):
            raise b.BackupError('Question reference mismatch')
        if a['variant'] and json.loads(a['variant'])['id'] != qid:
            raise b.BackupError('Snapshot question reference mismatch')
    batches = {r['id'] for r in e['tables'].get('batches', [])}
    for item in e['tables'].get('batch_items', []):
        a = attempts.get(item['attempt_id'])
        if item['batch_id'] not in batches or (item['attempt_id'] is not None and (not a or a['concept_id'] != item['concept_id'])):
            raise b.BackupError('Missing batch dependency')
        if item['pos'] >= 5:
            raise b.BackupError('Invalid batch position')
    rs = e['refill_settings']
    if scope != 'learner':
        if not isinstance(rs, dict) or set(rs) != set(refill.DEFAULTS) or type(rs['auto_enabled']) is not bool:
            raise b.BackupError('Invalid refill settings')
        for col, lo, hi in [('threshold',1,100),('batch',1,20),('max_calls_per_day',1,10),('max_output_tokens',1000,24000)]:
            b._int(rs[col], col, lo, hi)
    elif rs is not None:
        raise b.BackupError('Learner archive contains content settings')
    clean['portable_extension'] = e
    return clean


def plan(local, inc, policy):
    if policy not in ('keep_local', 'prefer_backup'):
        raise b.BackupError('Choose an explicit conflict policy')
    scope = inc['portable_extension']['scope']
    actions, report, conflicts = b.plan_merge(local, inc, policy) if scope != 'content' else ([], {}, [])
    blocked = []
    lp = local['content_extension']['catalog']
    ip = inc.get('content_extension', {}).get('catalog')
    current = {k: {r['id']: r for r in lp[k]} for k in ('concepts', 'questions', 'categories')}
    if ip:
        for kind in current:
            report[kind]=dict(new=0,duplicate=0,updated=0,conflict=0,skipped=0)
            for row in ip[kind]:
                old = current[kind].get(row['id'])
                if old is not None and old != row:
                    report[kind]['conflict']+=1
                    conflicts.append(dict(table=kind, id=row['id'], reason='Same stable ID has different content', resolution=policy))
                    if kind == 'questions':
                        blocked.append('Immutable question collision: ' + row['id'])
                    elif policy == 'prefer_backup':
                        # Existing learner content and original IDs must remain interpretable.
                        # An additive display-only field cannot reinterpret attempts or FSRS.
                        # Still block semantic rewrites and removal of existing metadata.
                        # Edition 2 may replace a previously valid presentation; every other field must be identical.
                        presentation_addition = (kind == 'concepts' and 'presentation' in row and
                                                 {k:v for k,v in old.items() if k != 'presentation'} == {k:v for k,v in row.items() if k != 'presentation'})
                        if kind == 'concepts' and not presentation_addition and any(r['id'] == row['id'] for r in local['cards']):
                            blocked.append('Referenced concept cannot be overwritten: ' + row['id'])
                        else:
                            current[kind][row['id']] = row
                            report[kind]['updated']+=1
                    elif kind != 'questions':
                        report[kind]['skipped']+=1
                elif old is None:
                    current[kind][row['id']] = row
                    report[kind]['new']+=1
                else:
                    report[kind]['duplicate']+=1
        ls=local['portable_extension']['refill_settings']
        rs=inc['portable_extension']['refill_settings']
        report['refill_settings']=dict(new=0,duplicate=int(ls==rs),updated=int(ls!=rs and policy=='prefer_backup'),conflict=int(ls!=rs),skipped=int(ls!=rs and policy=='keep_local'))
        if ls!=rs:
            conflicts.append(dict(table='refill_settings',id='content_refill',reason='Content generation settings differ',resolution=policy))
    if scope != 'content':
        deps = inc['portable_extension']['dependencies']
        needed = {r['id'] for r in inc['cards']} | {r['concept_id'] for t in ('attempts','theory_views','tutor_notes') for r in inc[t]}
        needed |= {r['concept_id'] for r in inc['portable_extension']['tables']['batch_items']}
        for cid in sorted(needed):
            c = current['concepts'].get(cid)
            if c is None or not catalog.is_active(c) or digest(c) != deps['concepts'][cid]['sha256']:
                blocked.append('Missing or different concept: ' + cid + '; import matching content first')
        for qid in set(inc['portable_extension']['question_refs'].values()):
            if qid not in current['questions'] or digest(current['questions'][qid]) != deps['questions'][qid]['sha256']:
                blocked.append('Missing or different question: ' + qid + '; import matching content first')
    merged = dict(schema_version=1, release='portable-plan', version=1,
                  **{k: list(v.values()) for k, v in current.items()})
    try:
        catalog.validate(merged)
        for c in merged['concepts']:
            if catalog.is_active(c) and any(not catalog.is_active(current['concepts'][pid]) for pid in c['prerequisites']):
                blocked.append('Inactive prerequisite for ' + c['id'])
    except ValueError as exc:
        blocked.append(str(exc))
    for t, rows in inc['portable_extension']['tables'].items():
        have = {key(t, r): r for r in local['portable_extension']['tables'][t]}
        report[t] = dict(new=0, duplicate=0, updated=0, conflict=0, skipped=0)
        for r in rows:
            old = have.get(key(t, r))
            if old == r:
                report[t]['duplicate'] += 1
            elif old is None:
                actions.append(('insert', t, r)); report[t]['new'] += 1
            else:
                report[t]['conflict'] += 1
                conflicts.append(dict(table=t, id=str(key(t,r)), reason='Different stable record', resolution=policy))
                if t in CONTENT and t != 'curriculum_priorities':
                    blocked.append('Immutable audit collision: ' + t + ' ' + str(key(t, r)))
                elif policy == 'prefer_backup':
                    actions.append(('replace', t, r)); report[t]['updated'] += 1
    for t in b.TABLES:
        report.setdefault(t, dict(new=0, duplicate=0, updated=0, conflict=0, skipped=0))
    report.setdefault('settings', dict(new=0, duplicate=0, updated=0, conflict=0, skipped=0))
    return actions, merged, dict(report=report, conflicts=conflicts[:100], conflict_total=len(conflicts), blocked=sorted(set(blocked)))


def preview(store, manifest, inc):
    local = snapshot(store, 'full')
    policies = {p: plan(local, inc, p)[2] for p in ('keep_local', 'prefer_backup')}
    pid = uuid.uuid4().hex
    for old in list(b._PREVIEWS):
        if b._PREVIEWS[old]['expires'] < time.time():
            b._PREVIEWS.pop(old)
    while len(b._PREVIEWS) >= 4:
        b._PREVIEWS.pop(min(b._PREVIEWS, key=lambda k: b._PREVIEWS[k]['expires']))
    b._PREVIEWS[pid] = dict(scoped=True, expires=time.time()+b.PREVIEW_TTL, data=inc,
                           store=str(store.path), local_sha256=digest(local))
    scope = inc['portable_extension']['scope']
    return dict(preview_id=pid, expires_in=b.PREVIEW_TTL, manifest=manifest, scope=scope,
                local_counts=b.counts_of(local), merge=policies, restore=b.restore_report(local, inc),
                warnings=sorted(set(policies['keep_local']['blocked']) & set(policies['prefer_backup']['blocked'])),
                notes=['Content is additive; immutable question and audit collisions require manual reconciliation.',
                       'Restore replaces only the selected learner scope; content and audit history stay additive.'])


def put(db, t, row, replace=False):
    cols = EXTRA.get(t) or b.TABLES[t]
    db.execute('INSERT ' + ('OR REPLACE ' if replace else '') + 'INTO ' + t + '(' + ','.join(cols) +
               ') VALUES (' + ','.join('?' for _ in cols) + ')', [row[c] for c in cols])


def apply(store, pid, mode, policy, confirm, fault=None):
    if mode not in ('merge', 'restore') or policy not in ('keep_local', 'prefer_backup'):
        raise b.BackupError('Invalid apply mode or conflict policy')
    if mode == 'restore' and confirm is not True:
        raise b.BackupError('Restore requires explicit confirmation')
    p = b._PREVIEWS.get(pid)
    if not p or p['expires'] < time.time() or p['store'] != str(store.path):
        raise b.BackupError('Preview expired; preview again')
    inc = p['data']; scope = inc['portable_extension']['scope']
    fault = fault or (lambda step: None)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        local = read(db, 'full')
        if digest(local) != p['local_sha256']:
            raise b.BackupError('Local data changed; preview again')
        actions, merged, result = plan(local, inc, policy)
        if result['blocked']:
            raise b.BackupError('; '.join(result['blocked'][:10]))
        backup_name = b._auto_backup(store, local, 'pre-restore' if mode == 'restore' else 'pre-merge')
        fault('after-backup')
        db.execute(question_import.DDL)
        if scope != 'learner':
            delta = dict(merged)
            before = local['content_extension']['catalog']
            for k in ('categories', 'concepts', 'questions'):
                have = {r['id']: r for r in before[k]}
                delta[k] = [r for r in merged[k] if have.get(r['id']) != r]
            delta['release'] = 'portable-' + digest(delta)[:32]
            if any(delta[k] for k in ('categories','concepts','questions')):
                catalog.import_package(db, delta)
            rs = inc['portable_extension']['refill_settings']
            if policy == 'prefer_backup':
                db.execute("INSERT OR REPLACE INTO settings VALUES ('content_refill',?)", (catalog.canonical(rs),))
        if mode == 'restore' and scope != 'content':
            for t in ('batch_items','batches','usage_log','theory_views','attempts','extra_sessions','tutor_notes','cards'):
                db.execute('DELETE FROM ' + t)
            for k in SETTING_DEFAULTS:
                db.execute('DELETE FROM settings WHERE key=?', (k,))
            fault('after-delete')
            actions = [a for a in actions if a[1] not in b.TABLES and a[1] not in LEARNER and a[0] != 'setting']
            actions += [('insert',t,r) for t in b.TABLES for r in inc[t]]
            actions += [('insert',t,r) for t in LEARNER for r in inc['portable_extension']['tables'][t]]
            actions += [('setting',k,v) for k,v in inc['settings'].items()]
        for i, (action,t,r) in enumerate(actions):
            if action == 'setting':
                db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (t, json.dumps(r)))
            else:
                put(db,t,r,action == 'replace')
            if i == 0:
                fault('mid-merge' if mode == 'merge' else 'mid-insert')
        # Bind only exact retained incoming attempts, preserving local references otherwise.
        for aid,qid in inc['portable_extension']['question_refs'].items():
            row = db.execute('SELECT * FROM attempts WHERE id=?',(aid,)).fetchone()
            incoming = next(a for a in inc['attempts'] if a['id'] == aid)
            if row and {k:row[k] for k in b.TABLES['attempts']} == incoming:
                db.execute('UPDATE attempts SET question_id=? WHERE id=?',(qid,aid))
        # Active catalog entries always need cards; existing cards remain byte-identical.
        from fsrs import Card
        for c in merged['concepts']:
            if catalog.is_active(c):
                db.execute('INSERT OR IGNORE INTO cards(id,fsrs) VALUES (?,?)',(c['id'],Card().to_json()))
        after = read(db,'full')
        validate(after,b.SCHEMA_VERSION)
        if mode == 'restore' and scope != 'content':
            for t in ('attempts','theory_views','extra_sessions','tutor_notes'):
                if after[t] != sorted(inc[t],key=lambda r:r['id']):
                    raise b.BackupError('Restore verification failed: '+t)
            for t in LEARNER:
                if after['portable_extension']['tables'][t] != sorted(inc['portable_extension']['tables'][t],key=lambda r:key(t,r)):
                    raise b.BackupError('Restore verification failed: '+t)
        if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise b.BackupError('Restore integrity verification failed')
        fault('before-commit')
    b._PREVIEWS.pop(pid,None)
    with store.connect() as db:
        store._load_content(db)
    return dict(mode=mode,policy=policy,scope=scope,auto_backup=backup_name,result=result,counts=b.counts_of(after))
