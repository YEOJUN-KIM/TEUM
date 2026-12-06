"""Reconcile the independent factual ledger with prepared corrections and lean policy.

This creates a review artifact only. It never opens a learner DB or activates rows.
Eligibility is a per-payload recommendation, not external source-access certification.
"""
import json
from pathlib import Path
import catalog
import seedreview

ROOT = Path(__file__).resolve().parent  # app/ (seeds/); docs/ is ROOT.parent/docs
HOLDS = {
 'api-pagination': 'Cursor/keyset performance and consistency are stated categorically; qualify index coverage and concurrent sort-key changes before activation.',
 'webhook': 'The purpose promises receipt without delay and the security wording treats signatures as universal; qualify delivery latency and provider-specific authentication.',
 'retry-backoff': '401 is classified as permanent without the token-refresh exception; qualify status-based retry advice and retry safety before activation.',
 'linked-list': 'Middle insertion/deletion benefits omit the cost of locating the predecessor; add the known-position condition before activation.',
 'atomic-operation': 'The rubric requires atomics to be lighter than locks and theory implies lock-free execution; neither is universal across implementations.',
 'optimistic-locking': 'Zero affected rows is equated solely with a changed version; deletion or an absent row is another cause and needs explicit handling.'
}


def build():
    independent = json.loads((ROOT.parent / 'docs/phase4-independent-review.json').read_text(encoding='utf-8'))
    original = catalog.load_seed(ROOT / 'seeds/catalog.v3.json')
    candidate = catalog.load_seed(ROOT / 'seeds/review/catalog.v3-reviewed.candidate.json')
    if seedreview.digest(original) != independent['basis_sha256']:
        raise ValueError('Independent review baseline changed')
    fixes = json.loads((ROOT / 'seeds/review/corrections.v1.json').read_text(encoding='utf-8'))['corrections']
    rows = []
    for old in independent['rows']:
        cid = old['concept_id']
        c = next(c for c in candidate['concepts'] if c['id'] == cid)
        qs = [q for q in candidate['questions'] if q['concept_id'] == cid]
        changes = [f for f in fixes if f['concept_id'] == cid]
        rows.append(dict(concept_id=cid, decision='pending_substantive' if cid in HOLDS else 'factual_review_eligible',
                         reason=HOLDS.get(cid) or ('Prepared exact corrections resolve the independent findings: ' + '; '.join(f['reason'] for f in changes)
                            if changes else 'Independent review found no factual defect in theory, answer keys, distractors and rubrics. ' + old['source_notes']),
                         reviewed_claim=c['theory']['summary'],
                         independent_evidence={k:old[k] for k in ('decision','factual_internal_review','external_claim_checks','defects','source_notes')},
                         source_access='unchanged; see independent evidence, no URL verification inferred',
                         correction_count=len(changes), candidate_payload_sha256=seedreview.digest(dict(concept=c, questions=qs))))
    return dict(scope='Local reconciliation of independent Claude factual review and prepared original-content corrections; not a bulk activation receipt or authenticated certification.',
                original_concepts=20, additions=89, factual_reviewed=89,
                eligible=sum(r['decision']=='factual_review_eligible' for r in rows), pending_substantive=len(HOLDS),
                real_imported_items=0, rows=rows)


if __name__ == '__main__':
    result = build()
    (ROOT.parent / 'docs/lean-factual-review.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k != 'rows'}))
