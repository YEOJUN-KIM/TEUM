"""Versioned local content supply. No inference, network calls, or learner-state mutations."""
import hashlib
import json
import re
from datetime import datetime, date
from pathlib import Path
from urllib.parse import urlparse

SEED = Path(__file__).resolve().parent / 'seeds/catalog.v3.json'  # Additive foundations; v1/v2 remain frozen baselines.
KINDS = ('mcq', 'written', 'application')
ID = re.compile(r'^[A-Za-z0-9_.:-]{1,100}$')
REVIEW = {'draft', 'pending', 'approved', 'rejected', 'legacy_unreviewed'}
LEGACY_IDS = frozenset(('transaction', 'http', 'index', 'react-state', 'data-leakage',
                        'normalization', 'n-plus-one', 'rest', 'cors', 'event-loop',
                        'overfitting', 'cross-validation', 'sql-injection', 'password-hashing',
                        'dns', 'tcp-udp', 'big-o', 'hash-table', 'git-branch', 'race-condition'))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def load_seed(path=SEED):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _review(value, legacy=False):
    if not isinstance(value, dict) or value.get('status') not in REVIEW:
        raise ValueError('Invalid factual-review status')
    if set(value) != {'status', 'reviewer', 'reviewed_at'}:
        raise ValueError('Invalid factual-review schema')
    if value['reviewer'] is not None and (not isinstance(value['reviewer'], str) or not value['reviewer'].strip()):
        raise ValueError('Invalid reviewer')
    if value['reviewed_at'] is not None:
        if not isinstance(value['reviewed_at'], str) or datetime.fromisoformat(value['reviewed_at']).tzinfo is None:
            raise ValueError('Reviewed timestamp must include timezone')
    if value['status'] == 'legacy_unreviewed' and not legacy:
        raise ValueError('Only frozen legacy IDs may be grandfathered')
    if value['status'] == 'approved' and not all(value.get(k) for k in ('reviewer', 'reviewed_at')):
        raise ValueError('Approval requires reviewer and reviewed_at')


def _unique(rows, label):
    if not isinstance(rows, list) or any(not isinstance(x, dict) or not isinstance(x.get('id'), str)
                                         or not x['id'] for x in rows):
        raise ValueError(f'Invalid {label} rows')
    ids = [x['id'] for x in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f'Duplicate {label} ID')
    return set(ids)


def validate(package, existing=None):
    try:
        return _validate(package, existing)
    except (TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise ValueError('Malformed content schema') from exc


def _validate(package, existing=None):
    """Validate a full package or additive proposal against the persisted union."""
    if not isinstance(package, dict) or type(package.get('schema_version')) is not int or package['schema_version'] != 1:
        raise ValueError('Unsupported content schema')
    if set(package) != {'schema_version', 'release', 'version', 'categories', 'concepts', 'questions'}:
        raise ValueError('Unknown/missing package fields')
    if type(package.get('version')) is not int or package['version'] < 1 or not ID.fullmatch(package.get('release', '')):
        raise ValueError('Invalid release/version')
    categories = _unique(package.get('categories'), 'category')
    _unique(package.get('concepts'), 'concept')
    _unique(package.get('questions'), 'question')
    for category in package['categories']:
        if set(category) != {'id', 'title'} or not isinstance(category['title'], str) or not category['title'].strip():
            raise ValueError('Invalid category schema')
    frozen = LEGACY_IDS
    old = existing or {'concepts': [], 'questions': [], 'categories': []}
    categories |= {x['id'] for x in old['categories']}
    concepts = {x['id']: x for x in old['concepts']}
    concepts.update({x['id']: x for x in package['concepts']})
    questions = {x['id']: x for x in old['questions']}
    questions.update({x['id']: x for x in package['questions']})
    for c in concepts.values():
        if set(c) - {'provenance', 'presentation'} != {'id', 'lesson', 'theory', 'meta', 'category', 'difficulty', 'order',
                      'prerequisites', 'related_terms', 'sources', 'factual_review'}:
            raise ValueError('Unknown/missing concept fields')
        if 'presentation' in c:
            from interview import validate_presentation
            validate_presentation(c['presentation'])
        cid = c['id']
        if not ID.fullmatch(cid) or c.get('category') not in categories:
            raise ValueError('Invalid concept/category reference')
        if type(c.get('difficulty')) is not int or not 1 <= c['difficulty'] <= 4 or type(c.get('order')) is not int:
            raise ValueError('Invalid difficulty/order')
        if not isinstance(c.get('prerequisites'), list) or len(c['prerequisites']) != len(set(c['prerequisites'])):
            raise ValueError('Invalid prerequisites')
        if any(p not in concepts or p == cid for p in c['prerequisites']):
            raise ValueError('Missing/self prerequisite')
        if not isinstance(c.get('related_terms'), list) or any(not isinstance(t, str) for t in c['related_terms']):
            raise ValueError('Invalid related terms')
        _review(c.get('factual_review'), cid in frozen)
        if not isinstance(c.get('sources'), list):
            raise ValueError('Source metadata required')
        for source in c['sources']:
            if (not isinstance(source, dict) or set(source) - {'url'} != {'title', 'authority', 'verification'}
                    or not isinstance(source.get('title'), str) or not source['title'].strip() or source.get('authority') != 'primary'):
                raise ValueError('Primary authoritative source required')
            url = urlparse(source.get('url', ''))
            if (source.get('url') and (url.scheme != 'https' or not url.netloc)) or source.get('verification') not in ('pending', 'verified'):
                raise ValueError('Invalid source reference')
        import rights
        rights.validate(c.get('provenance'), c['factual_review']['status'] == 'approved')
        l, t, m = c.get('lesson', {}), c.get('theory', {}), c.get('meta', {})
        if (set(l) - {'id', 'category', 'title', 'note', 'question', 'options', 'correct', 'explanation', 'written', 'application', 'rubric'}
                or set(t) != {'summary', 'purpose', 'usage', 'example', 'caution', 'easy'}
                or set(m) != {'en', 'abbr', 'aliases', 'added'}):
            raise ValueError('Unknown nested content fields')
        if l.get('id') != cid or l.get('category') != c['category']:
            raise ValueError('Lesson identity mismatch')
        for key in ('title', 'note'):
            if not isinstance(l.get(key), str) or not l[key].strip():
                raise ValueError('Missing lesson text')
        for key in ('summary', 'purpose', 'usage', 'example', 'caution', 'easy'):
            if not isinstance(t.get(key), str) or not t[key].strip():
                raise ValueError('Missing theory text')
        if not isinstance(m, dict) or not isinstance(m.get('en'), str) or not m['en'].strip():
            raise ValueError('Invalid dictionary metadata')
        for field in ('abbr', 'aliases'):
            if not isinstance(m.get(field), list) or any(not isinstance(v, str) for v in m[field]):
                raise ValueError('Invalid dictionary terms')
        date.fromisoformat(m['added'])
    visiting, visited = set(), set()
    def visit(cid):
        if cid in visiting:
            raise ValueError('Prerequisite cycle')
        if cid in visited:
            return
        visiting.add(cid)
        for p in concepts[cid]['prerequisites']:
            visit(p)
        visiting.remove(cid)
        visited.add(cid)
    for cid in concepts:
        visit(cid)
    for q in questions.values():
        required = {'id', 'concept_id', 'kind', 'prompt', 'rubric', 'factual_review'}
        if q.get('kind') == 'mcq':
            required |= {'options', 'correct', 'explanation'}
        if not required <= set(q) or set(q) - required - {'revision', 'provenance'}:
            raise ValueError('Unknown/missing question fields')
        if type(q.get('revision', 1)) is not int or q.get('revision', 1) < 1:
            raise ValueError('Invalid question revision')
        if not ID.fullmatch(q['id']) or q.get('concept_id') not in concepts or q.get('kind') not in KINDS:
            raise ValueError('Invalid question identity/reference/type')
        _review(q.get('factual_review'), q['id'] in {f'{cid}:{k}:v1' for cid in LEGACY_IDS for k in KINDS})
        rights.validate(q.get('provenance'), q['factual_review']['status'] == 'approved')
        if any(not isinstance(q.get(k), str) or not q[k].strip() for k in ('prompt', 'rubric')):
            raise ValueError('Question prompt/rubric required')
        if q['kind'] == 'mcq':
            opts = q.get('options')
            if not isinstance(opts, list) or len(opts) < 2 or any(not isinstance(v, str) or not v.strip() for v in opts) or len(opts) != len(set(opts)):
                raise ValueError('Invalid MC options')
            if type(q.get('correct')) is not int or not 0 <= q['correct'] < len(opts) or not isinstance(q.get('explanation'), str) or not q['explanation'].strip():
                raise ValueError('Invalid MC answer')
    for cid in concepts:
        if not all(any(q['concept_id'] == cid and q['kind'] == k for q in questions.values()) for k in KINDS):
            raise ValueError('Every concept requires all three question types')
        if concepts[cid]['factual_review']['status'] in ('approved', 'legacy_unreviewed'):
            if not all(any(q['concept_id'] == cid and q['kind'] == k and q['factual_review']['status'] in ('approved', 'legacy_unreviewed')
                           for q in questions.values()) for k in KINDS):
                raise ValueError('Active concept requires reviewed questions in all three types')
    return package


DDL = """
CREATE TABLE IF NOT EXISTS content_categories(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS content_concepts(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS content_revisions(concept_id TEXT NOT NULL, release TEXT NOT NULL,
    version INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(concept_id,release,version));
CREATE TABLE IF NOT EXISTS content_questions(id TEXT PRIMARY KEY, concept_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('mcq','written','application')), payload TEXT NOT NULL,
    FOREIGN KEY(concept_id) REFERENCES content_concepts(id));
CREATE TABLE IF NOT EXISTS content_prerequisites(concept_id TEXT NOT NULL, prerequisite_id TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY(concept_id,prerequisite_id), CHECK(concept_id!=prerequisite_id),
    FOREIGN KEY(concept_id) REFERENCES content_concepts(id),
    FOREIGN KEY(prerequisite_id) REFERENCES content_concepts(id));
CREATE TABLE IF NOT EXISTS content_imports(release TEXT NOT NULL, version INTEGER NOT NULL,
    sha256 TEXT NOT NULL, PRIMARY KEY(release,version));
CREATE TABLE IF NOT EXISTS curriculum_priorities(target TEXT PRIMARY KEY, priority INTEGER NOT NULL CHECK(priority BETWEEN 0 AND 100));
"""


def snapshot(db):
    return dict(schema_version=1, release='snapshot', version=1,
                **{name: [json.loads(r[0]) for r in db.execute(f'SELECT payload FROM {table} ORDER BY id')]
                   for name, table in (('categories', 'content_categories'), ('concepts', 'content_concepts'),
                                       ('questions', 'content_questions'))})


def install_seed(db, package):
    """Install only absent seed IDs; never overwrite locally activated/referenced content.

    The receipt fingerprints the full repository seed, independent of the installed delta.
    Caller owns transaction. Existing import namespaces and question payloads stay intact.
    """
    validate(package)
    fingerprint = hashlib.sha256(canonical(package).encode()).hexdigest()
    row = db.execute('SELECT sha256 FROM content_imports WHERE release=? AND version=?',
                     (package['release'], package['version'])).fetchone()
    if row:
        if row[0] != fingerprint:
            raise ValueError('Seed release/version changed; mint a new release')
        return False
    delta = dict(package)
    for key, table in (('categories', 'content_categories'), ('concepts', 'content_concepts'),
                       ('questions', 'content_questions')):
        present = {r[0] for r in db.execute(f'SELECT id FROM {table}')}
        delta[key] = [r for r in package[key] if r['id'] not in present]
    # Do not attach missing seed questions to an existing, possibly revised concept.
    new_ids = {c['id'] for c in delta['concepts']}
    delta['questions'] = [q for q in delta['questions'] if q['concept_id'] in new_ids]
    import_package(db, delta)
    db.execute('UPDATE content_imports SET sha256=? WHERE release=? AND version=?',
               (fingerprint, package['release'], package['version']))
    return True


def import_package(db, package):
    """Caller owns transaction. Validate before any writes; immutable question IDs, additive concepts."""
    if not isinstance(package, dict) or not isinstance(package.get('release'), str) or type(package.get('version')) is not int:
        raise ValueError('Invalid package identity')
    digest = hashlib.sha256(canonical(package).encode()).hexdigest()
    row = db.execute('SELECT sha256 FROM content_imports WHERE release=? AND version=?',
                     (package['release'], package['version'])).fetchone()
    if row:
        if row[0] != digest:
            raise ValueError('Release/version already imported with different bytes')
        return False
    validate(package, snapshot(db))
    latest = db.execute('SELECT MAX(version) FROM content_imports WHERE release=?', (package['release'],)).fetchone()[0]
    if latest is not None and package['version'] <= latest:
        raise ValueError('Content version rollback rejected')
    for q in package['questions']:
        old = db.execute('SELECT payload FROM content_questions WHERE id=?', (q['id'],)).fetchone()
        if old and old[0] != canonical(q):
            raise ValueError('Question IDs are immutable: mint a new ID')
    for c in package['categories']:
        db.execute('INSERT INTO content_categories VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload', (c['id'], canonical(c)))
    for c in package['concepts']:
        db.execute('INSERT INTO content_concepts VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload', (c['id'], canonical(c)))
        db.execute('INSERT INTO content_revisions VALUES (?,?,?,?)', (c['id'], package['release'], package['version'], canonical(c)))
        # Edges belong to this concept revision, not learner history.
        db.execute('UPDATE content_prerequisites SET active=0 WHERE concept_id=?', (c['id'],))
    for c in package['concepts']:
        for p in c['prerequisites']:
            db.execute('INSERT INTO content_prerequisites VALUES (?,?,1) ON CONFLICT(concept_id,prerequisite_id) DO UPDATE SET active=1', (c['id'], p))
    for q in package['questions']:
        db.execute('INSERT OR IGNORE INTO content_questions VALUES (?,?,?,?)', (q['id'], q['concept_id'], q['kind'], canonical(q)))
    db.execute('INSERT INTO content_imports VALUES (?,?,?)', (package['release'], package['version'], digest))
    return True


ACTIVE = ('approved', 'legacy_unreviewed')


def serving_rank(q):
    """Newest revision wins, but a supplemental concept-form MCQ (`<id>:mcq:concept-v<N>`) never replaces the main lineage
    as the concept's default question (explicit practice, lesson view, fallback); it is reachable only via the intent mix."""
    return (':mcq:concept-v' not in q['id'], q.get('revision', 1), q['id'])


def is_active(concept):
    return concept['factual_review']['status'] in ACTIVE


def views(package):
    """Learner-facing views contain only reviewed/grandfathered concepts; pending seed content stays inert."""
    active = [c for c in package['concepts'] if is_active(c)]
    lessons = [dict(c['lesson']) for c in sorted(active, key=lambda c: (c['order'], c['id']))]
    by_id = {l['id']: l for l in lessons}
    for q in sorted(package['questions'], key=serving_rank):
        if q['factual_review']['status'] not in ACTIVE or q['concept_id'] not in by_id:
            continue
        l = by_id[q['concept_id']]
        l['question' if q['kind'] == 'mcq' else q['kind']] = q['prompt']
        l['rubric'] = q['rubric']
        if q['kind'] == 'mcq':
            l.update({k: q[k] for k in ('options', 'correct', 'explanation')})
    return lessons, by_id, {c['id']: dict(c['theory'], **({'presentation': c['presentation']} if 'presentation' in c else {}))
                            for c in active}, {c['id']: c['meta'] for c in active}


def adaptive_kind(level):
    return 'mcq' if level <= 2 else 'written' if level == 3 else 'application'


def select_new(package, cards, learned, excluded=(), priorities=None):
    """Stable ordering: explicit concept/category priority, readiness, difficulty, authored order, ID.
    Prerequisites must already be learned with level >=3; same-day picks never unlock one another.
    """
    priorities = priorities or {}
    root_readiness = max([3] + [cards[cid]['level'] for cid in learned if cid in cards])
    candidates = []
    for c in package['concepts']:
        cid = c['id']
        if cid not in cards or cid in learned or cid in excluded or cards[cid]['reviews']:
            continue
        if c['factual_review']['status'] not in ('approved', 'legacy_unreviewed'):
            continue
        prereqs = c['prerequisites']
        if any(p not in learned or cards[p]['level'] < 3 for p in prereqs):
            continue
        readiness = min((cards[p]['level'] for p in prereqs), default=root_readiness)
        if c['difficulty'] > readiness:
            continue
        # Only the new interview presentation opts in. Explicit priorities win;
        # prerequisite/readiness checks above and existing batches are unchanged.
        foundational = 10 if (c.get('presentation', {}).get('goal') == 'foundational-interview' and
                              c['category'] not in ('Machine Learning', 'Generative AI', 'Physical AI')) else 0
        priority = priorities.get(cid, priorities.get(c['category'], foundational))
        candidates.append((-priority, -readiness, c['difficulty'], c['order'], cid))
    return [r[-1] for r in sorted(candidates)]
