"""Exact per-concept pending corrections, with immutable questions and audit receipts.

Preview never initializes a Store. Apply needs an exact preview digest and review.
This does not approve or activate content; seedreview is the separate factual gate.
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
import seedreview

ROOT = Path(__file__).resolve().parent


def preview_db(db, concept_id):
    current = seedreview.preview_db(db, concept_id)
    baseline = catalog.load_seed(ROOT / 'seeds/catalog.v3.json')
    remaining = json.loads((ROOT / 'seeds/review/remaining-review.json').read_text(encoding='utf-8'))
    use_remaining = any(f['concept_id'] == concept_id for f in remaining['corrections'])
    candidate = catalog.load_seed(ROOT / ('seeds/review/catalog.remaining.candidate.json' if use_remaining
                                          else 'seeds/review/catalog.v3-reviewed.candidate.json'))
    old = next(c for c in baseline['concepts'] if c['id'] == concept_id)
    if current['concept'] != old or current['questions'] != [next(q for q in baseline['questions']
            if q['concept_id'] == concept_id and q['kind'] == kind) for kind in catalog.KINDS]:
        raise ValueError('Local pending changes differ from reviewed baseline; reconcile without overwriting')
    corrections = remaining if use_remaining else json.loads((ROOT / 'seeds/review/corrections.v1.json').read_text(encoding='utf-8'))
    changes = [f for f in corrections['corrections'] if f['concept_id'] == concept_id]
    if not changes:
        raise ValueError('No prepared correction for this concept')
    result = dict(original=current, concept=next(c for c in candidate['concepts'] if c['id'] == concept_id),
                  questions=[q for q in candidate['questions'] if q['concept_id'] == concept_id], changes=changes)
    result['sha256'] = seedreview.digest(result)
    return result


def preview(store, concept_id):
    with store.connect() as db:
        db.execute('BEGIN')
        return preview_db(db, concept_id)


def apply(store, concept_id, sha256, reviewer, evidence, confirm=False):
    if confirm is not True or not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError('Explicit confirmation and reviewer required')
    seedreview._evidence(evidence, 'Correction')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        p = preview_db(db, concept_id)
        if p['sha256'] != sha256:
            raise ValueError('Stale correction preview')
        for table, column in (('cards','id'), ('attempts','concept_id'), ('theory_views','concept_id'),
                              ('batch_items','concept_id'), ('tutor_notes','concept_id')):
            if db.execute(f'SELECT 1 FROM {table} WHERE {column}=?', (concept_id,)).fetchone():
                raise ValueError('Pending concept has learner references; reconcile manually')
        concept, questions = copy.deepcopy(p['concept']), copy.deepcopy(p['questions'])
        # Original provenance is explicit; old sources/questions remain in the receipt and revisions.
        concept['provenance'] = {'origin': 'original'}
        qmap = {}
        for q in questions:
            old = q['id']
            q['revision'] = q.get('revision', 1) + 1
            q['id'] = f"{concept_id}:{q['kind']}:v{q['revision']}"
            qmap[old] = q['id']
        rid = 'reviewed-update-' + uuid.uuid4().hex
        package = dict(schema_version=1, release=rid, version=1, categories=[], concepts=[concept], questions=questions)
        catalog.import_package(db, package)
        receipt = dict(action='pending_reviewed_update', reviewer=reviewer.strip(), evidence=evidence,
                       preview_sha256=sha256, original=p, updated_package=package, question_revisions=qmap)
        db.execute('INSERT INTO seed_reviews VALUES (?,?,?,?,?,?)',
                   (rid, concept_id, datetime.now(timezone.utc).isoformat(), p['original']['catalog_sha256'],
                    seedreview.digest(catalog.snapshot(db)), catalog.canonical(receipt)))
    with store.connect() as db:
        store._load_content(db)
    return dict(updated=True, activated=False, receipt_id=rid, question_revisions=qmap)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preview', 'apply'))
    parser.add_argument('concept_id')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--review', type=Path)
    args = parser.parse_args()
    if args.action == 'preview':
        with closing(sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            result = preview_db(db, args.concept_id)
    else:
        if not args.review:
            parser.error('apply requires --review with sha256, reviewer, evidence, confirm:true')
        from store import Store
        result = apply(Store(args.db), args.concept_id, **json.loads(args.review.read_text(encoding='utf-8')))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
