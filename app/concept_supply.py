"""Supplemental concept-form MCQs (concept-mcq-candidates.v2.json) for first learning. Minimal, additive.

Why: first learning is concept-only (intent.py). A concept whose only MCQ is situational/understanding is held until
an approved concept-form question exists; it is never quizzed with a scenario instead. This module is the formal
way to supply those questions after a human has reviewed their exact text.

Design (no schema/engine change):
- Candidates live only in the reviewed seed file (never in the DB), so they are inert: nothing pending can be served.
- `activate` needs a local human reviewer, confirm=true, specific evidence and the exact preview digest. It adds ONE new
  immutable approved row `<concept>:mcq:concept-v1` (new ID). Existing questions, attempts, FSRS cards and statistics
  are untouched; frozen catalog.v3 is untouched. The serving ladder ignores it as a default (catalog.serving_rank) and
  intent.py classifies it as `concept`.
- The reviewer assertion is auditable local evidence, not authenticated certification, and it does not claim that any
  external source was checked (`external_sources_checked` is recorded false).
- The concept itself must already be approved/legacy (fresh-install concepts go through seedreview first).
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
import intent
import seedreview

ROOT = Path(__file__).resolve().parent
PATH = ROOT / 'seeds/review/concept-mcq-candidates.v2.json'
FIELDS = ('id', 'concept_id', 'kind', 'revision', 'prompt', 'options', 'correct', 'explanation', 'rubric')
SCHEMA = 'study-concept-mcq-candidates/v2'


def _row(q):
    return {k: copy.deepcopy(q[k]) for k in FIELDS}


def load(path=PATH):
    """Validate the candidate file against frozen v3 and its own hashes; returns {concept_id: candidate}."""
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if doc.get('schema') != SCHEMA or doc.get('status') != 'pending_human_review_NOT_ACTIVE':
        raise ValueError('Unsupported or already-activated candidate file')
    base = catalog.load_seed(ROOT / 'seeds/catalog.v3.json')
    concepts = {c['id'] for c in base['concepts']}
    out = {}
    for q in doc['questions']:
        cid = q['concept_id']
        if (q['id'] != f'{cid}:mcq:concept-v1' or q['kind'] != 'mcq' or q['revision'] != 1 or cid not in concepts or cid in out
                or q['factual_review'] != dict(status='pending', reviewer=None, reviewed_at=None)
                or seedreview.digest(_row(q)) != q['candidate']['content_sha256']
                or len(q['options']) != 4 or len(set(q['options'])) != 4 or type(q['correct']) is not int
                or not 0 <= q['correct'] < 4 or not q['explanation'].strip() or not q['rubric'].strip()):
            raise ValueError('Invalid concept-form candidate: ' + str(q.get('id')))
        out[cid] = q
    if doc['candidate_count'] != len(out) or seedreview.digest([q['candidate']['content_sha256'] for q in doc['questions']]) != doc['packet_sha256']:
        raise ValueError('Candidate packet hash mismatch')
    return out


def has_concept_form(questions, cid):
    """Approved/legacy concept-intent MCQ for the concept (what first learning needs)."""
    doc = intent.load()
    return any(q['concept_id'] == cid and q['kind'] == 'mcq' and q['factual_review']['status'] in catalog.ACTIVE
               and intent.intent_of(q, doc) == 'concept' for q in questions)


def status_db(db):
    """Read-only availability of a concept-form first question for every concept in this DB."""
    package = catalog.snapshot(db)
    cands = load()
    rows = []
    for c in package['concepts']:
        cid = c['id']
        active = catalog.is_active(c)
        served = has_concept_form(package['questions'], cid)
        if served:
            state = 'ready'
        elif cid in cands:
            state = 'candidate_awaiting_human_approval' if active else 'candidate_awaiting_concept_approval'
        else:
            state = 'no_concept_form_question'
        rows.append(dict(concept_id=cid, concept_active=active, concept_form_served=served, state=state))
    return rows


def preview_db(db, concept_id):
    """Exact payload a human reviews (text, options, answer, source evidence). Binds activation via sha256."""
    cands = load()
    q = cands.get(concept_id)
    if q is None:
        raise ValueError('No concept-form candidate exists for this concept')
    package = catalog.snapshot(db)
    concept = next((c for c in package['concepts'] if c['id'] == concept_id), None)
    if concept is None or not catalog.is_active(concept):
        raise ValueError('Concept must be approved/legacy first (fresh installs: seedreview), then review its concept-form question')
    if any(x['id'] == q['id'] for x in package['questions']):
        raise ValueError('Concept-form question already activated')
    payload = dict(concept_id=concept_id, concept_status=concept['factual_review']['status'], question=_row(q),
                   candidate=q['candidate'], catalog_sha256=seedreview.digest(package))
    return dict(payload, sha256=seedreview.digest(payload))


def preview(store, concept_id):
    with store.connect() as db:
        db.execute('BEGIN')
        return preview_db(db, concept_id)


def activate(store, concept_id, sha256, reviewer, evidence, confirm=False):
    if confirm is not True or not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 100:
        raise ValueError('Explicit confirmation and reviewer identity required')
    seedreview._evidence(evidence, 'Concept-form MCQ')
    stamp = datetime.now(timezone.utc)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        p = preview_db(db, concept_id)
        if p['sha256'] != sha256:
            raise ValueError('Stale or mismatched concept-form preview; review the exact text again')
        q = copy.deepcopy(p['question'])
        q['factual_review'] = dict(status='approved', reviewer=reviewer.strip(), reviewed_at=stamp.isoformat())
        rid = 'concept-supply-' + uuid.uuid4().hex
        catalog.import_package(db, dict(schema_version=1, release=rid, version=1, categories=[], concepts=[], questions=[q]))
        receipt = dict(action='approved_concept_form_mcq', reviewer=reviewer.strip(), reviewed_at=stamp.isoformat(),
                       evidence=evidence, preview_sha256=sha256, content_sha256=p['candidate']['content_sha256'],
                       source_url=p['candidate']['source']['url'], external_sources_checked=False, activated=True,
                       new_question_id=q['id'])
        db.execute('INSERT INTO seed_reviews VALUES (?,?,?,?,?,?)',
                   (rid, concept_id, stamp.isoformat(), p['catalog_sha256'], seedreview.digest(catalog.snapshot(db)),
                    catalog.canonical(receipt)))
    with store.connect() as db:
        store._load_content(db)
    return dict(activated=True, concept_id=concept_id, receipt_id=rid, question_id=q['id'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'preview', 'activate'))
    parser.add_argument('concept_id', nargs='?', help='required for preview and activate')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--review', type=Path, help='activate: JSON with sha256, reviewer, evidence, confirm:true')
    args = parser.parse_args()
    if args.action != 'status' and not args.concept_id:
        parser.error(args.action + ' requires a concept id')
    if args.action in ('status', 'preview'):
        with closing(sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True)) as db:  # no Store init, no DDL
            db.execute('BEGIN')
            result = status_db(db) if args.action == 'status' else preview_db(db, args.concept_id)
    else:
        if not args.review:
            parser.error('activate requires --review')
        from store import Store
        result = activate(Store(args.db), args.concept_id, **json.loads(args.review.read_text(encoding='utf-8')))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
