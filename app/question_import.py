"""Lean local exam/interview MCQ import. No downloader, scraping or inference.

preview: read-only explicit DB. import: exact preview hash, per-item factual review,
rights assertions and confirmation. Synthetic fixtures require --allow-synthetic.
"""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import catalog
import refill
import rights
import seedreview

DDL = '''CREATE TABLE IF NOT EXISTS question_import_receipts(
 id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL)'''


def fingerprint(prompt, options):
    return seedreview.digest([refill.normalize(prompt), sorted(refill.normalize(o) for o in options)])


def preview_db(db, package, allow_synthetic=False):
    if (not isinstance(package, dict) or set(package) != {'format', 'id', 'items'}
            or package['format'] != 'study-question-import/v1' or not isinstance(package['id'], str) or not catalog.ID.fullmatch(package['id'])
            or not isinstance(package['items'], list) or not 1 <= len(package['items']) <= 100):
        raise ValueError('Invalid question import format')
    if len(catalog.canonical(package).encode()) > 600_000:
        raise ValueError('Question import exceeds size limit')
    existing = catalog.snapshot(db)
    aliases = {}
    for c in existing['concepts']:
        for name in [c['id'], c['lesson']['title'], c['meta']['en'], *c['meta']['aliases'], *c['meta']['abbr']]:
            aliases.setdefault(refill.normalize(name), set()).add(c['id'])
    old = {fingerprint(q['prompt'], q.get('options', [])) for q in existing['questions'] if q['kind'] == 'mcq'}
    seen, ids, rows = set(), set(), []
    for item in package['items']:
        if not isinstance(item, dict) or set(item) != {'id', 'concept', 'prompt', 'options', 'answer_id', 'explanation', 'provenance'}:
            raise ValueError('Invalid question item fields')
        if not isinstance(item['id'], str) or not catalog.ID.fullmatch(item['id']) or item['id'] in ids:
            raise ValueError('Duplicate or invalid item ID')
        ids.add(item['id'])
        for field in ('concept', 'prompt', 'explanation'):
            if not isinstance(item[field], str) or not 1 <= len(item[field].strip()) <= 4000:
                raise ValueError('Invalid item text')
        mapping = aliases.get(refill.normalize(item['concept']), set())
        if len(mapping) != 1:
            raise ValueError('Concept must map uniquely to an existing ID or alias')
        cid = next(iter(mapping))
        if not catalog.is_active(next(c for c in existing['concepts'] if c['id'] == cid)):
            raise ValueError('Review and activate mapped concept first')
        opts = item['options']
        if (not isinstance(opts, list) or not 2 <= len(opts) <= 8
                or any(not isinstance(o, dict) or set(o) != {'id', 'text'}
                       or not isinstance(o['id'], str) or not catalog.ID.fullmatch(o['id'])
                       or not isinstance(o['text'], str) or not 1 <= len(o['text'].strip()) <= 2000 for o in opts)):
            raise ValueError('Invalid options')
        if len({o['id'] for o in opts}) != len(opts) or len({refill.normalize(o['text']) for o in opts}) != len(opts):
            raise ValueError('Duplicate option ID or answer text')
        if not isinstance(item['answer_id'], str) or item['answer_id'] not in {o['id'] for o in opts}:
            raise ValueError('Exactly one valid unique answer ID required')
        provenance = item['provenance']
        rights.validate(provenance, True)
        if not isinstance(provenance, dict) or provenance['origin'] not in ('third_party', 'synthetic'):
            raise ValueError('Question imports require third-party rights or explicit synthetic fixture')
        if provenance['origin'] == 'synthetic' and not allow_synthetic:
            raise ValueError('Synthetic fixture requires explicit allow_synthetic')
        key = fingerprint(item['prompt'], [o['text'] for o in opts])
        if key in old or key in seen:
            raise ValueError('Duplicate question content')
        # Also reject near-duplicate prompts; lexical check is not a semantic certification.
        from difflib import SequenceMatcher
        if any(SequenceMatcher(None, refill.normalize(item['prompt']), refill.normalize(q['prompt'])).ratio() >= .9
               for q in [*existing['questions'], *rows]):
            raise ValueError('Near-duplicate question prompt; review manually')
        seen.add(key)
        rows.append(dict(item, concept_id=cid, fingerprint=key))
    out = dict(package=package, items=rows, catalog_sha256=seedreview.digest(existing),
               allow_synthetic=allow_synthetic, duplicate_check='normalized content and lexical prompt similarity')
    out['sha256'] = seedreview.digest(out)
    return out


def apply(store, package, sha256, reviewer, item_reviews, confirm=False, allow_synthetic=False):
    if confirm is not True or not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError('Explicit confirmation and reviewer required')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        p = preview_db(db, package, allow_synthetic)
        if p['sha256'] != sha256:
            raise ValueError('Stale import preview')
        if not isinstance(item_reviews, dict) or set(item_reviews) != {r['id'] for r in p['items']}:
            raise ValueError('Review every exact imported item')
        timestamp = datetime.now(timezone.utc).isoformat()
        questions = []
        existing = catalog.snapshot(db)
        for row in p['items']:
            review = item_reviews[row['id']]
            if not isinstance(review, dict) or set(review) != {'single_correct', 'evidence'} or review['single_correct'] is not True:
                raise ValueError('Per-item single-correct factual review required')
            seedreview._evidence(review['evidence'], 'Imported question')
            cid = row['concept_id']
            rev = max(q.get('revision', 1) for q in [*existing['questions'], *questions] if q['concept_id'] == cid and q['kind'] == 'mcq') + 1
            qid = 'import:' + hashlib.sha256((package['id'] + ':' + row['id']).encode()).hexdigest()[:40]
            questions.append(dict(id=qid, concept_id=cid, kind='mcq', prompt=row['prompt'],
                                  options=[o['text'] for o in row['options']],
                                  correct=next(i for i,o in enumerate(row['options']) if o['id'] == row['answer_id']),
                                  explanation=row['explanation'], rubric=review['evidence'], revision=rev,
                                  provenance=row['provenance'], factual_review=dict(status='approved', reviewer=reviewer.strip(), reviewed_at=timestamp)))
        catalog.import_package(db, dict(schema_version=1, release='question-import-' + package['id'],
                                        version=1, categories=[], concepts=[], questions=questions))
        db.execute(DDL)
        db.execute('INSERT INTO question_import_receipts VALUES (?,?,?)',
                   (package['id'], timestamp, catalog.canonical(dict(preview=p, reviewer=reviewer,
                        item_reviews=item_reviews, question_ids=[q['id'] for q in questions]))))
    with store.connect() as db:
        store._load_content(db)
    return dict(imported=len(questions), synthetic=sum(q['provenance']['origin'] == 'synthetic' for q in questions), question_ids=[q['id'] for q in questions])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preview', 'import'))
    parser.add_argument('package', type=Path)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--review', type=Path)
    parser.add_argument('--allow-synthetic', action='store_true')
    args = parser.parse_args()
    package = refill.parse_json(args.package.read_text(encoding='utf-8'))
    if args.action == 'preview':
        with closing(sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            result = preview_db(db, package, args.allow_synthetic)
    else:
        if not args.review:
            parser.error('import requires --review')
        from store import Store
        result = apply(Store(args.db), package, allow_synthetic=args.allow_synthetic, **refill.parse_json(args.review.read_text(encoding='utf-8')))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
