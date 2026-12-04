"""Review one persisted pending concept at a time. No inference or implicit DB target.

CLI preview is read-only; activate requires the exact preview and explicit evidence.
Question text/IDs remain immutable: approval creates a new reviewed question revision.
"""
import argparse
import copy
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import catalog

DDL = '''CREATE TABLE IF NOT EXISTS seed_reviews(
    id TEXT PRIMARY KEY, concept_id TEXT NOT NULL, created TEXT NOT NULL,
    before_sha256 TEXT NOT NULL, after_sha256 TEXT NOT NULL, receipt TEXT NOT NULL)'''


def digest(value):
    import hashlib
    return hashlib.sha256(catalog.canonical(value).encode()).hexdigest()


def preview_db(db, concept_id):
    package = catalog.snapshot(db)
    concept = next((c for c in package['concepts'] if c['id'] == concept_id), None)
    if not concept or concept_id in catalog.LEGACY_IDS or concept['factual_review']['status'] != 'pending':
        raise ValueError('Only an existing nonlegacy pending concept can be reviewed')
    questions = [q for q in package['questions'] if q['concept_id'] == concept_id]
    questions = [max((q for q in questions if q['kind'] == k), key=lambda q: (q.get('revision', 1), q['id']))
                 for k in catalog.KINDS]
    if (len(questions) != 3 or {q['kind'] for q in questions} != set(catalog.KINDS)
            or any(q['factual_review']['status'] != 'pending' for q in questions)):
        raise ValueError('Review requires exactly three pending questions')
    payload = dict(concept=concept, questions=questions, catalog_sha256=digest(package))
    return dict(payload, sha256=digest(payload))


def preview(store, concept_id):
    with store.connect() as db:
        db.execute('BEGIN')
        return preview_db(db, concept_id)


def _evidence(value, label):
    if not isinstance(value, str) or not 30 <= len(value.strip()) <= 4000:
        raise ValueError(label + ' requires 30..4000 characters of specific review evidence')
    text = value.strip()
    # The documented argument schema uses <angle-bracket placeholders>; they must never be stored as evidence.
    if (text.startswith('<') and text.endswith('>')) or len(set(text.lower().split())) < 4:
        raise ValueError(label + ' evidence looks like a placeholder or filler, not a specific review')


def activate(store, concept_id, sha256, reviewer, concept_evidence, source_reviews,
             question_reviews, confirm=False):
    """Local reviewer assertions are auditable evidence, not authenticated certification.

    Original factual review does not assert source access; reuse rights remain required.
    All prerequisites must already be active. Learning readiness remains a separate gate.
    """
    if confirm is not True or not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 100:
        raise ValueError('Explicit confirmation and reviewer identity required')
    _evidence(concept_evidence, 'Concept')
    timestamp = datetime.now(timezone.utc)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        p = preview_db(db, concept_id)
        if p['sha256'] != sha256:
            raise ValueError('Stale or mismatched preview; review again')
        c, questions = copy.deepcopy(p['concept']), copy.deepcopy(p['questions'])
        existing = catalog.snapshot(db)
        by_id = {x['id']: x for x in existing['concepts']}
        if any(pid not in by_id or not catalog.is_active(by_id[pid]) for pid in c['prerequisites']):
            raise ValueError('Review and activate prerequisites first')
        # Pending content must never have been used. Refuse a surprising state rather than rewrite it.
        for table, column in (('cards', 'id'), ('attempts', 'concept_id'), ('theory_views', 'concept_id'),
                              ('batch_items', 'concept_id'), ('tutor_notes', 'concept_id')):
            if db.execute(f'SELECT 1 FROM {table} WHERE {column}=? LIMIT 1', (concept_id,)).fetchone():
                raise ValueError('Pending concept already has learner references; manual reconciliation required')
        urls = {s['url'] for s in c['sources'] if s.get('url')}
        if not isinstance(source_reviews, dict) or not set(source_reviews) <= urls:
            raise ValueError('Source reviews must reference existing source URLs')
        for url, record in source_reviews.items():
            if not isinstance(record, dict) or set(record) != {'status', 'checked_at', 'evidence'} or record['status'] != 'checked':
                raise ValueError('Unverified or malformed source review')
            _evidence(record['evidence'], 'Source ' + url)
            try:
                checked = datetime.fromisoformat(record['checked_at'])
                if checked.tzinfo is None or checked > timestamp:
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValueError('Source check needs a nonfuture timezone timestamp') from None
        qids = {q['id'] for q in questions}
        if not isinstance(question_reviews, dict) or set(question_reviews) != qids:
            raise ValueError('Review every exact question ID, answer and rubric')
        for evidence in question_reviews.values():
            _evidence(evidence, 'Question')
        review = dict(status='approved', reviewer=reviewer.strip(), reviewed_at=timestamp.isoformat())
        c['factual_review'] = dict(review)
        for source in c['sources']:
            if source.get('url') in source_reviews:
                source['verification'] = 'verified'
        qmap = {}
        for q in questions:
            original = q['id']
            revision = max(x.get('revision', 1) for x in existing['questions'] if x['concept_id'] == concept_id and x['kind'] == q['kind']) + 1
            q['id'] = f"{concept_id}:{q['kind']}:v{revision}"
            q['revision'] = revision
            q['factual_review'] = dict(review)
            qmap[original] = q['id']
            if any(x['id'] == q['id'] for x in existing['questions']):
                raise ValueError('Reviewed revision ID collision')
        receipt_id = 'seed-review-' + uuid.uuid4().hex
        package = dict(schema_version=1, release=receipt_id, version=1,
                       categories=[], concepts=[c], questions=questions)
        catalog.import_package(db, package)
        from fsrs import Card
        db.execute('INSERT INTO cards(id,fsrs) VALUES (?,?)', (concept_id, Card().to_json()))
        after_sha = digest(catalog.snapshot(db))
        receipt = dict(reviewer=reviewer.strip(), reviewed_at=timestamp.isoformat(), concept_id=concept_id,
                       preview_sha256=sha256, concept_evidence=concept_evidence,
                       source_reviews=source_reviews, question_reviews=question_reviews,
                       question_revisions=qmap, original=p, approved_package=package)
        db.execute('INSERT INTO seed_reviews VALUES (?,?,?,?,?,?)',
                   (receipt_id, concept_id, timestamp.isoformat(), p['catalog_sha256'], after_sha, catalog.canonical(receipt)))
    with store.connect() as db:
        store._load_content(db)
    return dict(activated=True, concept_id=concept_id, receipt_id=receipt_id, question_revisions=qmap)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preview', 'activate'))
    parser.add_argument('concept_id')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--review', type=Path, help='Exact activation arguments as JSON, including confirm:true')
    args = parser.parse_args()
    if args.action == 'preview':
        # No Store initialization, migration, imports or DDL during CLI preview.
        with closing(sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            result = preview_db(db, args.concept_id)
    else:
        if not args.review:
            parser.error('activate requires --review with per-concept source and question evidence')
        from store import Store
        result = activate(Store(args.db), args.concept_id, **json.loads(args.review.read_text(encoding='utf-8')))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
