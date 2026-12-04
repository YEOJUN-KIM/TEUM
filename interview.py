"""Optional portable interview presentation, with an explicit additive deployment path.

No automatic learner migration, model calls, question edits, or historical regrading.
"""
import copy
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RELEASE = 'interview-presentation-20261204'
RELEASE_V2 = 'interview-presentation-20261204b'
RELEASES = {1: RELEASE, 2: RELEASE_V2}
TYPES = {'phenomenon', 'technique', 'principle', 'mechanism', 'structure', 'comparison'}
LABELS = {
    'phenomenon': ('왜 문제인가', '발생 사례와 대응'),
    'technique': ('왜 쓰나', '간단한 활용'),
    'principle': ('왜 중요한가', '예로 이해하기'),
    'mechanism': ('어떤 역할인가', '작동 예'),
    'structure': ('어디에 유용한가', '간단한 예'),
    'comparison': ('왜 구분하나', '차이와 예'),
}


def validate_presentation(p):
    if not isinstance(p, dict) or set(p) - {'interview_answer'} != {'version', 'goal', 'type', 'definition', 'sections'}:
        raise ValueError('Invalid presentation fields')
    if type(p['version']) is not int or p['version'] != 1 or p['goal'] != 'foundational-interview' or p['type'] not in TYPES:
        raise ValueError('Invalid presentation version/goal/type')
    def text(value, limit):
        return isinstance(value, str) and bool(value.strip()) and len(value) <= limit
    if not text(p['definition'], 260) or not isinstance(p['sections'], list) or len(p['sections']) > 5:
        raise ValueError('Invalid presentation definition/sections')
    headings = set()
    for s in p['sections']:
        if not isinstance(s, dict) or set(s) != {'heading', 'text'} or not text(s['heading'], 40) or not text(s['text'], 400):
            raise ValueError('Invalid presentation section')
        if s['heading'] in headings:
            raise ValueError('Duplicate presentation heading')
        headings.add(s['heading'])
    if 'interview_answer' in p and not text(p['interview_answer'], 600):
        raise ValueError('Invalid optional interview answer')
    return p


def authored(edition=1):
    """Edition 1 is the original deployed text; edition 2 overlays individually authored answers/headings."""
    if edition not in RELEASES:
        raise ValueError('Unknown presentation edition')
    rows = {}
    for line in (ROOT / 'seeds/authoring/interview.v1.tsv').read_text(encoding='utf-8').splitlines():
        cid, kind, definition, role, example = line.split('\t')
        if cid in rows:
            raise ValueError('Duplicate authored concept')
        a, b = LABELS[kind]
        p = dict(version=1, goal='foundational-interview', type=kind, definition=definition,
                 sections=[dict(heading=a, text=role), dict(heading=b, text=example)])
        if cid in ('data-leakage', 'deadlock', 'db-deadlock'):
            p['sections'][1]['heading'] = '원인과 예방'
        # A short speakable answer is optional and collapsed by the shared renderer.
        p['interview_answer'] = definition + ' ' + role
        rows[cid] = validate_presentation(p)
    if edition == 2:
        v2 = json.loads((ROOT / 'seeds/authoring/interview.v2.json').read_text(encoding='utf-8'))
        if v2.get('version') != 2 or v2.get('release') != RELEASE_V2 or set(v2['answers']) != set(rows) or not set(v2['headings']) <= set(rows):
            raise ValueError('Edition 2 answers must cover exactly the 109 authored concepts')
        for cid, p in rows.items():
            p['interview_answer'] = v2['answers'][cid]
            for i, key in enumerate(('first', 'second')):
                heading = v2['headings'].get(cid, {}).get(key)
                if heading:
                    p['sections'][i]['heading'] = heading
            validate_presentation(p)
    return rows


def digest(value):
    import catalog
    return hashlib.sha256(catalog.canonical(value).encode()).hexdigest()


def plan(package, edition=1):
    """Build a reviewable full candidate. All nonpresentation payloads remain exact."""
    import catalog
    rows = authored(edition)
    if set(rows) != {c['id'] for c in package['concepts']}:
        raise ValueError('Presentation coverage must match all 109 current concepts')
    candidate = copy.deepcopy(package)
    for c in candidate['concepts']:
        c['presentation'] = rows[c['id']]
    catalog.validate(candidate)
    return candidate


def apply(path, expected_sha256, edition=1):
    """Explicit deployment after caller verifies backup/dry-run; transaction rechecks basis.

    Changes only optional concept metadata, adds complete revisions and an import receipt.
    Existing questions, revisions, theory, prerequisites and all learner tables are untouched.
    """
    import catalog
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        before = catalog.snapshot(db)
        release = RELEASES[edition]
        candidate = plan(before, edition)
        fingerprint = digest(candidate)
        row = db.execute('SELECT sha256 FROM content_imports WHERE release=? AND version=1', (release,)).fetchone()
        if row:
            if row[0] != fingerprint:
                raise ValueError('Presentation release already differs')
            return dict(changed=0, sha256=fingerprint)
        if digest(before) != expected_sha256:
            raise ValueError('Catalog changed after dry-run; re-review required')
        for c in candidate['concepts']:
            db.execute('UPDATE content_concepts SET payload=? WHERE id=?', (catalog.canonical(c), c['id']))
            db.execute('INSERT INTO content_revisions VALUES (?,?,?,?)', (c['id'], release, 1, catalog.canonical(c)))
        db.execute('INSERT INTO content_imports VALUES (?,?,?)', (release, 1, fingerprint))
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('Integrity validation failed')
    return dict(changed=len(candidate['concepts']), sha256=fingerprint)
