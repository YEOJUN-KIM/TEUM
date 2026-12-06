"""Offline report join: retrieval receipts + explicitly recorded browsing review scope.

Never infers approval from HTTP success. Run after review_sources.py.
"""
import json
import hashlib
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
ROOT = PROJECT / 'app' / 'seeds'  # seed data dir
sys.path.insert(0, str(PROJECT / 'app'))
import catalog
WEB = {
 'os-process': 'OSTEP chapter 4: running program, execution state and CPU time sharing; text extraction inspected.',
 'os-virtual-memory': 'OSTEP chapter 13: address spaces and isolation; text extraction inspected, no diagram verification.',
 'os-files': 'OSTEP chapter 39: byte-stream files, directories and persistence API; text extraction inspected.',
 'genai-subword': 'Sennrich et al. abstract: rare-word representation using subword units; full paper not reviewed.',
 'genai-transformer': 'Vaswani et al. abstract: attention-based sequence transduction without recurrence/convolution; full paper not reviewed.',
 'genai-rag': 'Lewis et al. abstract: parametric generation plus retrieved nonparametric memory; full paper not reviewed.',
 'physical-feedback': 'Modern Robotics 11.1 transcript: controller reads sensors and updates actuators toward a goal.',
 'physical-frames': 'Modern Robotics 3.3.1 transcript: 4x4 transforms, rotation/translation and order of composition.',
 'physical-sim2real': 'Tobin et al. abstract: randomized rendering and simulated-image detector transfer; full paper not reviewed.',
 'sql-select': 'PostgreSQL SELECT documentation: synopsis and locking clauses inspected; read-only wording is too broad.',
 'unique-constraint': 'PostgreSQL Constraints, unique section: NULL distinctness and NULLS NOT DISTINCT inspected.',
 'foreign-key': 'PostgreSQL Constraints, foreign-key section: non-NULL reference example inspected.',
 'authorization': 'OWASP Authorization recommendations inspected: least privilege, deny by default and per-request checks.',
 'git-merge': 'Git merge OPTIONS inspected: --ff, --no-ff, --ff-only explicitly change merge behavior.',
 'model-drift': 'scikit-learn common pitfalls page inspected; no drift match in extracted page. Not adequate support for drift claims.',
 'api-idempotency-key': 'IETF datatracker document status inspected: active Internet-Draft -09, updated 2026-11-21, not an RFC.',
}
ISSUES = {
 'sql-select': 'Qualify read-only: SELECT supports row-locking clauses and expressions can have side effects. Keep inert pending a reviewed correction.',
 'foreign-key': 'Explain nullable foreign keys and referenced unique keys; blanket requirement for every value to reference a parent is incomplete.',
 'unique-constraint': 'State engine-specific NULL semantics; PostgreSQL default permits multiple NULLs, NULLS NOT DISTINCT changes this.',
 'git-merge': 'Qualify defaults and flags: --no-ff can create a merge commit even when fast-forward is possible.',
 'model-drift': 'Replace the common-pitfalls reference with a primary drift source; concept/data drift and monitoring need direct support.',
 'least-privilege': 'Index-only source is too broad. OWASP Authorization (separately inspected) is a candidate replacement, not silently substituted.',
 'api-versioning': 'Content negotiation is not direct support for API version lifecycle/backward compatibility policy.',
 'api-pagination': 'PostgreSQL LIMIT/OFFSET alone does not establish API cursor design or consistency guarantees.',
 'api-idempotency-key': 'Reference is a work in progress, not a published standard; confirm request fingerprint, expiration, concurrency and provider contract.',
 'retry-backoff': 'RFC9110 supports retry/idempotency considerations, not every jitter/backoff implementation claim.',
 'linked-list': 'collections.deque is an indirect source for linked-list algorithms; replace with primary course or implementation documentation.',
 'graph-traversal': 'collections.deque documents a queue, not BFS/DFS proof and visited-set semantics.',
 'tree-traversal': 'Python data structures tutorial is too indirect for all claimed traversal complexity.',
 'sorting': 'Python sorting HOWTO does not directly establish every listed algorithm complexity.',
 'dynamic-programming': 'lru_cache documents memoization mechanics, not the general DP complexity criterion; not every DP is polynomial.',
 'recursion': 'Recursion-limit documentation is not a direct introduction to base cases and decreasing subproblems.',
 'atomic-operation': 'cppreference is a community reference, not the C++ standards author; primary-authority label needs replacement or explicit exception.',
 'deadlock': 'threading lock documentation is not sufficient support for all four Coffman conditions.',
 'optimistic-locking': 'Explicit locking documentation does not directly establish all version-column optimistic-concurrency claims.',
 'thread-safety': 'Thread-local storage alone does not establish all shared-state and synchronization guarantees.',
 'gradient-descent': 'Wording should distinguish the gradient from its negative; require formula theta <- theta - eta*gradient and learning-rate limitations.',
 'transaction-isolation': 'Higher isolation has workload/implementation-dependent costs; avoid claiming a universal monotonic performance tradeoff.',
 'nat': 'Distinguish basic NAT from NAPT/PAT; port translation is not universal to all NAT.',
 'ip-address': 'IPv6 claim needs a direct IPv6 specification in addition to IPv4/private-IPv4 RFCs.',
 'git-conflict': 'Text conflict markers are not universal (binary files and conflict styles differ).',
}


if __name__ == '__main__':
    p = json.loads((ROOT / 'catalog.v3.json').read_text(encoding='utf-8'))
    raw = json.loads((PROJECT / 'docs/phase4-source-retrieval.json').read_text(encoding='utf-8'))
    sources = {s['url']: s for s in raw['sources']}
    rows = []
    for c in p['concepts']:
        cid = c['id']
        legacy = cid in {x['id'] for x in p['concepts'][:20]}
        rows.append(dict(concept_id=cid, category=c['category'], title=c['lesson']['title'],
            payload_sha256=hashlib.sha256(catalog.canonical(c).encode()).hexdigest(),
            content_review_scope=('Preserved legacy payload, not re-reviewed.' if legacy else
                'All newly authored text/questions internally checked by author worker; independent review outstanding.' if cid in {x['id'] for x in p['concepts'][100:]} else
                'Summary screened for factual/source risks; complete lesson/question/rubric verification outstanding.'),
            browser_review=WEB.get(cid, 'No claim-level browser review recorded for this concept.'),
            sources=[dict(candidate=s, direct_retrieval=sources.get(s['url'], {'status':'not_attempted_legacy'}),
                          verification='not_independently_verified') for s in c['sources']],
            finding=ISSUES.get(cid, 'No specific issue established within this limited review; this is not a factual pass.'),
            decision='preserve_legacy_unreviewed' if legacy else 'hold_pending_independent_review',
            activated=False))
    out = dict(scope='AI worker source-review ledger, not human certification or a bulk approval receipt',
               retrieval_at=raw['generated_at'], counts=dict(concepts=len(p['concepts']), legacy_preserved=20,
               pending=sum(c['factual_review']['status'] == 'pending' for c in p['concepts']),
               new_foundations=len(p['concepts']) - 100, total_questions=len(p['questions']), actual_activations=0,
               candidate_urls=len(sources), direct_retrieved=sum(s['status'] == 'retrieved_not_fact_verified' for s in sources.values()),
               direct_failed=sum(s['status'] == 'retrieval_failed' for s in sources.values()),
               concepts_with_browser_scope=len(WEB), independently_verified=0), concepts=rows)
    (PROJECT / 'docs/phase4-concept-source-review.json').write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(out['counts']))
