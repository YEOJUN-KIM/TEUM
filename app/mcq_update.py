"""Pending MCQ quality revisions (mcq-quality.v1.json) as new immutable question revisions.

Frozen catalog.v3 and every existing question row stay unchanged. Each applicable concept gains one new
pending `<concept>:mcq:v2` question (options/explanation, and for a few engine/language-dependent items an optional clarified `prompt`; rubric and
correct index are always kept).
Pending revisions are inert: they are never served and nothing is approved here. Pending concepts are
activated later through seedreview. By default active/legacy concepts and any concept with learner references,
a changed base, or a newer revision are held back with a stated reason.

`--active` (explicit opt-in) additionally stages a pending `<concept>:mcq:v<max+1>` revision for approved and
legacy_unreviewed concepts. The served question, concept, FSRS card, attempts and statistics are untouched;
attempts keep pointing at the immutable question they were drawn from. Such a staged revision is served only
after `activate`, which needs a local human reviewer, confirm=true and specific evidence, and creates yet
another immutable approved revision (never edits the pending row). Preview never initializes a Store.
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
PATCH = ROOT / 'seeds/review/mcq-quality.v1.json'
REFS = (('cards', 'id'), ('attempts', 'concept_id'), ('theory_views', 'concept_id'),
        ('batch_items', 'concept_id'), ('tutor_notes', 'concept_id'))
FIELDS = {'question_id', 'concept_id', 'base_sha256', 'prompt', 'options', 'explanation', 'reason'}


def load_patch():
    patch = json.loads(PATCH.read_text(encoding='utf-8'))
    base = catalog.load_seed(ROOT / 'seeds/catalog.v3.json')
    if patch.get('schema') != 'study-mcq-quality/v1' or seedreview.digest(base) != patch['basis']['sha256']:
        raise ValueError('MCQ quality patch does not match the frozen v3 seed')
    deferred = {d['concept_id'] for d in patch['deferred_concepts']}
    by_id = {q['id']: q for q in base['questions']}
    seen = set()
    for ch in patch['changes']:
        q = by_id.get(ch['question_id'])
        if (set(ch) - FIELDS or not q or q['kind'] != 'mcq' or q['concept_id'] != ch['concept_id']
                or ch['concept_id'] in deferred or ch['concept_id'] in seen or seedreview.digest(q) != ch['base_sha256']
                or not ({'options', 'explanation', 'prompt'} & set(ch))
                or ('prompt' in ch and (not isinstance(ch['prompt'], str) or not ch['prompt'].strip() or ch['prompt'] == q['prompt']))
                or ('options' in ch and (len(ch['options']) != len(q['options']) or len(set(ch['options'])) != len(ch['options'])))):
            raise ValueError('Invalid MCQ quality change: ' + str(ch.get('question_id')))
        seen.add(ch['concept_id'])
    return patch, by_id


def _content(q):
    """Question content that must match across revisions (identity and review metadata excluded)."""
    return {k: v for k, v in q.items() if k not in ('id', 'revision', 'factual_review', 'provenance')}


def _rank(q):
    return (q.get('revision', 1), q['id'])


def _revision(q, ch, revision=None):
    out = copy.deepcopy(q)
    out['prompt'] = ch.get('prompt', q['prompt'])
    out['options'] = list(ch.get('options', q['options']))
    out['explanation'] = ch.get('explanation', q['explanation'])
    out['revision'] = revision or q.get('revision', 1) + 1
    out['id'] = f"{q['concept_id']}:mcq:v{out['revision']}"
    out['factual_review'] = dict(status='pending', reviewer=None, reviewed_at=None)
    return out


def preview_db(db, patch=None, active=False):
    patch, base_q = load_patch() if patch is None else patch
    package = catalog.snapshot(db)
    concepts = {c['id']: c for c in package['concepts']}
    questions = package['questions']
    apply_items, hold = [], []
    for ch in patch['changes']:
        cid = ch['concept_id']
        def held(reason):
            hold.append(dict(concept_id=cid, reason=reason))
        if cid not in concepts:
            held('concept_absent'); continue
        c = concepts[cid]
        new = _revision(base_q[ch['question_id']], ch)
        mine = [q for q in questions if q['concept_id'] == cid and q['kind'] == 'mcq']
        if any(q['id'] == new['id'] and q == new for q in mine):
            held('already_applied'); continue
        if cid in catalog.LEGACY_IDS or c['factual_review']['status'] != 'pending':
            if not (active and catalog.is_active(c)):
                held('active_or_legacy_concept_needs_real_review_not_forged'); continue
            served = [q for q in mine if q['factual_review']['status'] in catalog.ACTIVE]
            if not served:
                held('no_active_mcq'); continue
            current, top = max(served, key=_rank), max(mine, key=_rank)
            target = _revision(base_q[ch['question_id']], ch, top.get('revision', 1) + 1)
            if any(_content(q) == _content(target) for q in mine):
                held('already_applied'); continue
            if _content(current) != _content(base_q[ch['question_id']]):
                held('served_content_differs_from_patch_base'); continue
            if top['id'] != current['id']:
                held('newer_inactive_revision_exists'); continue
            apply_items.append(dict(concept_id=cid, base_question_id=current['id'], new_question=target,
                                    reason=ch['reason'], scope='active_revision'))
            continue
        old = next((q for q in mine if q['id'] == ch['question_id']), None)
        if old is None or seedreview.digest(old) != ch['base_sha256'] or any(q['id'] != old['id'] for q in mine):
            held('base_changed_or_newer_revision_exists'); continue
        if any(db.execute(f'SELECT 1 FROM {t} WHERE {col}=? LIMIT 1', (cid,)).fetchone() for t, col in REFS):
            held('learner_references'); continue
        apply_items.append(dict(concept_id=cid, base_question_id=old['id'], new_question=new, reason=ch['reason']))
    result = dict(patch_sha256=seedreview.digest(patch), catalog_sha256=seedreview.digest(package),
                  active=bool(active), apply=apply_items, held=hold)
    result['sha256'] = seedreview.digest(result)
    return result


def preview(store, active=False):
    with store.connect() as db:
        db.execute('BEGIN')
        return preview_db(db, active=active)


def apply(store, sha256, reviewer, evidence, confirm=False, active=False):
    if confirm is not True or not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError('Explicit confirmation and reviewer required')
    seedreview._evidence(evidence, 'MCQ quality update')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        p = preview_db(db, active=active)
        if p['sha256'] != sha256:
            raise ValueError('Stale MCQ quality preview')
        if not p['apply']:
            return dict(updated=False, activated=False, applied=0, held=p['held'])
        questions = [i['new_question'] for i in p['apply']]
        rid = 'mcq-quality-' + p['sha256'][:32]
        package = dict(schema_version=1, release=rid, version=1, categories=[], concepts=[], questions=questions)
        catalog.import_package(db, package)
        after = seedreview.digest(catalog.snapshot(db))
        created = datetime.now(timezone.utc).isoformat()
        for i in p['apply']:
            receipt = dict(action='pending_mcq_quality_update', reviewer=reviewer.strip(), evidence=evidence,
                           preview_sha256=sha256, patch_sha256=p['patch_sha256'], activated=False,
                           scope=i.get('scope', 'pending_concept'),
                           base_question_id=i['base_question_id'], new_question_id=i['new_question']['id'])
            db.execute('INSERT INTO seed_reviews VALUES (?,?,?,?,?,?)',
                       (f"{rid}:{i['concept_id']}:{uuid.uuid4().hex[:8]}", i['concept_id'], created,
                        p['catalog_sha256'], after, catalog.canonical(receipt)))
    with store.connect() as db:
        store._load_content(db)
    return dict(updated=True, activated=False, applied=len(questions), held=p['held'], release=rid)


def review_preview_db(db, concept_id):
    """Exact payload a human reviews before one staged MCQ revision of an approved/legacy concept is served."""
    package = catalog.snapshot(db)
    concept = next((c for c in package['concepts'] if c['id'] == concept_id), None)
    if not concept or not catalog.is_active(concept):
        raise ValueError('Only an approved/legacy concept can receive an MCQ revision review; pending concepts use seedreview')
    mine = [q for q in package['questions'] if q['concept_id'] == concept_id and q['kind'] == 'mcq']
    served = max((q for q in mine if q['factual_review']['status'] in catalog.ACTIVE), key=_rank)
    top = max(mine, key=_rank)
    if top['factual_review']['status'] != 'pending' or top['id'] == served['id']:
        raise ValueError('No staged pending MCQ revision is waiting for review')
    patch, base_q = load_patch()
    change = next((c for c in patch['changes'] if c['concept_id'] == concept_id), None)
    if not change:
        raise ValueError('No MCQ quality change exists for this concept')
    expected = _revision(base_q[change['question_id']], change, top.get('revision', 1))
    expected['id'], expected['factual_review'] = top['id'], top['factual_review']
    if top != expected or _content(served) != _content(base_q[change['question_id']]):
        raise ValueError('Staged revision or served question differs from the reviewed patch; reconcile manually')
    receipts = [json.loads(r[0]) for r in db.execute('SELECT receipt FROM seed_reviews WHERE concept_id=?', (concept_id,))]
    staged = [r for r in receipts if r.get('action') == 'pending_mcq_quality_update' and r.get('scope') == 'active_revision'
              and r.get('new_question_id') == top['id'] and r.get('base_question_id') == served['id']
              and r.get('patch_sha256') == seedreview.digest(patch)]
    if not staged:
        raise ValueError('Pending revision was not staged by the audited MCQ quality update')
    payload = dict(concept_id=concept_id, concept_status=concept['factual_review']['status'], served=served,
                   pending=top, change=dict(reason=change['reason'], prompt_changed='prompt' in change), patch_sha256=seedreview.digest(patch),
                   catalog_sha256=seedreview.digest(package))
    return dict(payload, sha256=seedreview.digest(payload))


def review_preview(store, concept_id):
    with store.connect() as db:
        db.execute('BEGIN')
        return review_preview_db(db, concept_id)


def activate(store, concept_id, sha256, reviewer, evidence, confirm=False):
    """Serve a staged MCQ revision after a local human review of its options, answer position and explanation.

    The reviewer assertion is auditable local evidence, not authenticated certification, and it does not assert
    that any external source was checked. The staged pending row stays immutable; a new approved revision is
    added, so earlier attempts keep their question and the FSRS card/statistics are untouched.
    """
    if confirm is not True or not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 100:
        raise ValueError('Explicit confirmation and reviewer identity required')
    seedreview._evidence(evidence, 'MCQ revision')
    stamp = datetime.now(timezone.utc)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        p = review_preview_db(db, concept_id)
        if p['sha256'] != sha256:
            raise ValueError('Stale or mismatched MCQ review preview; review again')
        q = copy.deepcopy(p['pending'])
        q['revision'] = p['pending']['revision'] + 1
        q['id'] = f"{concept_id}:mcq:v{q['revision']}"
        q['factual_review'] = dict(status='approved', reviewer=reviewer.strip(), reviewed_at=stamp.isoformat())
        rid = 'mcq-review-' + uuid.uuid4().hex
        catalog.import_package(db, dict(schema_version=1, release=rid, version=1, categories=[], concepts=[], questions=[q]))
        receipt = dict(action='approved_mcq_revision', reviewer=reviewer.strip(), reviewed_at=stamp.isoformat(),
                       evidence=evidence, preview_sha256=sha256, patch_sha256=p['patch_sha256'], activated=True,
                       external_sources_checked=False, base_question_id=p['served']['id'], prompt_changed=p['pending']['prompt'] != p['served']['prompt'],
                       pending_question_id=p['pending']['id'], new_question_id=q['id'])
        db.execute('INSERT INTO seed_reviews VALUES (?,?,?,?,?,?)',
                   (rid, concept_id, stamp.isoformat(), p['catalog_sha256'], seedreview.digest(catalog.snapshot(db)),
                    catalog.canonical(receipt)))
    with store.connect() as db:
        store._load_content(db)
    return dict(activated=True, concept_id=concept_id, receipt_id=rid, question_id=q['id'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preview', 'apply', 'review-preview', 'activate'))
    parser.add_argument('concept_id', nargs='?', help='required for review-preview and activate')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--review', type=Path)
    parser.add_argument('--active', action='store_true', help='also stage pending revisions for approved/legacy concepts')
    args = parser.parse_args()
    if args.action in ('review-preview', 'activate') and not args.concept_id:
        parser.error(args.action + ' requires a concept id')
    if args.action in ('preview', 'review-preview'):
        with closing(sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            if args.action == 'preview':
                result = preview_db(db, active=args.active)
                result = dict(result, apply=[i['concept_id'] for i in result['apply']])
            else:
                result = review_preview_db(db, args.concept_id)
    else:
        if not args.review:
            parser.error(args.action + ' requires --review with sha256, reviewer, evidence, confirm:true')
        from store import Store
        review = json.loads(args.review.read_text(encoding='utf-8'))
        if args.action == 'apply':
            result = apply(Store(args.db), active=args.active, **review)
        else:
            result = activate(Store(args.db), args.concept_id, **review)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
