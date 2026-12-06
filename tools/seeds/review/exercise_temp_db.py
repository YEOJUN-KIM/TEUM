"""Exercise the explicit seed-approval path on THROWAWAY databases only, and prove the real DB is untouched.

    .venv\\Scripts\\python.exe seeds\\review\\exercise_temp_db.py [--out result.json]

No network, no inference, no Git. Temp DBs live in the project's data/ directory (Store requires that) and are removed by
TemporaryDirectory. Approval evidence below is the reviewer's actual, narrow claim-level check recorded in
docs/phase4-independent-review.json; it is written into the TEMP DB only. Nothing here is an approval of the real catalog.
"""
import argparse
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'app'))

import testguard  # noqa: E402  (isolates STUDY_DB, fingerprints the real DB)
import catalog  # noqa: E402
import seedreview  # noqa: E402
from store import Store  # noqa: E402

REAL = ROOT / 'data' / 'study.sqlite3'
SHA_BEFORE = hashlib.sha256(REAL.read_bytes()).hexdigest()
NOW = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

EVIDENCE = {
    'unique-constraint': dict(
        concept='Reviewed theory, example and caution against the PostgreSQL constraints page: unique definition, default NULL-distinct behaviour, and the select-then-insert race all consistent. Prerequisites: none.',
        source='https://www.postgresql.org/docs/current/ddl-constraints.html',
        src_ev='ddl-constraints page section 5.5 Unique Constraints: "By default, two null values are not considered equal in this comparison"; matches the lesson caution that NULL handling is DB specific. Limits: concurrency race is standard knowledge, not stated on this page.'),
    'authentication': dict(
        concept='Reviewed against OWASP Authentication cheat sheet: generic error message for unknown user versus wrong password, MFA, rate limiting. Lesson separates authN from authZ correctly. No prerequisites.',
        source='https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html',
        src_ev='Cheat sheet section "Authentication Responses": application must respond with a generic error message regardless of whether the user ID or password was incorrect or the account does not exist. MFA section present. Limits: password-hash storage detail not independently checked.'),
    'authorization': dict(
        concept='Reviewed against OWASP Authorization cheat sheet: deny by default, validate permissions on every request, IDOR. Prerequisite authentication must already be approved.',
        source='https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html',
        src_ev='Table of contents and body: Enforce Least Privileges, Deny by Default, Validate the Permissions on Every Request, Insecure Direct Object Reference discussion. Limits: ABAC/RBAC comparison not independently checked.'),
}


def review(store, cid, **override):
    p = seedreview.preview(store, cid)
    ev = EVIDENCE[cid]
    assert [s['url'] for s in p['concept']['sources']] == [ev['source']], p['concept']['sources']
    body = dict(sha256=p['sha256'], reviewer='independent-claude-review (TEMP DB exercise)', confirm=True,
                concept_evidence=ev['concept'],
                source_reviews={ev['source']: dict(status='checked', checked_at=NOW, evidence=ev['src_ev'])},
                question_reviews={q['id']: f"Temp-DB exercise: read {q['kind']} prompt, answer key/rubric against the reviewed theory; no contradiction found, wording unambiguous." for q in p['questions']})
    body.update(override)
    return body


def dump(store):
    with store.connect() as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")]
        return {t: [tuple(r) for r in db.execute(f'SELECT * FROM "{t}" ORDER BY 1,2')] for t in tables}


def rejects(fn, store, contains=None):
    before = dump(store)
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - we assert on the type below
        assert isinstance(exc, ValueError), type(exc)
        if contains:
            assert contains in str(exc), str(exc)
        assert dump(store) == before, 'rejected activation changed the database'
        return str(exc)
    raise AssertionError('activation was accepted but must be rejected')


@contextmanager
def failing_audit(store):
    original = store.connect

    class Proxy:
        def __init__(self, db):
            self._db = db

        def __getattr__(self, name):
            return getattr(self._db, name)

        def execute(self, sql, *args):
            if sql.startswith('INSERT INTO seed_reviews'):
                raise RuntimeError('injected audit failure')
            return self._db.execute(sql, *args)

    @contextmanager
    def patched():
        with original() as db:
            yield Proxy(db)
    store.connect = patched
    try:
        yield
    finally:
        store.connect = original


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path)
    out = parser.parse_args().out
    r = {}
    with tempfile.TemporaryDirectory(prefix='review-exercise-', dir=ROOT / 'data') as tmp:
        path = Path(tmp) / 'db.sqlite3'
        store = Store(path)
        pend = lambda: [c['id'] for c in store.content_package['concepts'] if c['factual_review']['status'] == 'pending']
        r['fresh'] = dict(pending=len(pend()), learner_cards=len(store.catalog()), question_rows=len(store.content_package['questions']))
        assert r['fresh'] == dict(pending=89, learner_cards=20, question_rows=327), r['fresh']

        # ---- gates that must reject without any write
        neg = {}
        neg['too_short_evidence'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **review(store, 'unique-constraint', concept_evidence='ok')), store, '30..4000')
        neg['placeholder_evidence'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **review(store, 'unique-constraint', concept_evidence='<30..4000 characters comparing theory, example, caveats and prerequisites>')), store, 'placeholder')
        neg['filler_evidence'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **review(store, 'unique-constraint', concept_evidence='checked ' * 10)), store, 'placeholder')
        neg['confirm_false'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **review(store, 'unique-constraint', confirm=False)), store, 'confirmation')
        neg['stale_hash'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **review(store, 'unique-constraint', sha256='0' * 64)), store, 'Stale')
        b = review(store, 'unique-constraint'); url = list(b['source_reviews'])[0]
        bad = copy.deepcopy(b); bad['source_reviews'][url]['status'] = 'unverified'
        neg['unverified_source'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **bad), store, 'source review')
        bad = copy.deepcopy(b); bad['source_reviews'] = {}
        neg['missing_source'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **bad), store, 'source')
        bad = copy.deepcopy(b); bad['source_reviews'][url]['checked_at'] = '2099-01-01T00:00:00+00:00'
        neg['future_check'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **bad), store, 'timestamp')
        bad = copy.deepcopy(b); bad['source_reviews'][url]['checked_at'] = '2026-12-03T00:00:00'
        neg['naive_timestamp'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **bad), store, 'timestamp')
        bad = copy.deepcopy(b); bad['question_reviews'].popitem()
        neg['missing_question_review'] = rejects(lambda: seedreview.activate(store, 'unique-constraint', **bad), store, 'question')
        neg['legacy_concept'] = rejects(lambda: seedreview.preview(store, 'transaction'), store, 'nonlegacy')
        neg['unknown_concept'] = rejects(lambda: seedreview.preview(store, 'no-such'), store, 'pending')
        neg['prerequisite_not_active'] = rejects(lambda: seedreview.activate(store, 'authorization', **review(store, 'authorization')), store, 'prerequisites')
        # query-plan depends on pending sql-select
        p = seedreview.preview(store, 'query-plan')
        assert p['concept']['prerequisites'] == ['sql-select', 'index']
        r['negative_cases'] = neg

        # ---- atomicity: audit-insert failure rolls back concept, questions, card, receipt
        before = dump(store)
        body = review(store, 'unique-constraint')
        with failing_audit(store):
            try:
                seedreview.activate(store, 'unique-constraint', **body)
                raise AssertionError('injected failure was not raised')
            except RuntimeError as exc:
                assert 'injected audit failure' in str(exc)
        assert dump(store) == before, 'audit failure left partial writes'
        r['atomic_rollback_on_audit_failure'] = 'all tables byte-identical after injected failure'

        # ---- explicit approval of verified candidates
        before_questions = {q['id'] for q in store.content_package['questions']}
        res = seedreview.activate(store, 'unique-constraint', **review(store, 'unique-constraint'))
        assert res['activated'] and set(res['question_revisions'].values()) == {f'unique-constraint:{k}:v2' for k in catalog.KINDS}
        res_a_body = review(store, 'authentication')
        res_a = seedreview.activate(store, 'authentication', **res_a_body)
        neg_dup = rejects(lambda: seedreview.preview(store, 'authentication'), store, 'pending')
        neg_dup2 = rejects(lambda: seedreview.activate(store, 'authentication', **dict(res_a_body)), store)
        res_z = seedreview.activate(store, 'authorization', **review(store, 'authorization'))  # prerequisite now active
        r['approvals'] = [res['concept_id'], res_a['concept_id'], res_z['concept_id']]
        r['duplicate_activation_rejected'] = [neg_dup, neg_dup2]
        with store.connect() as db:
            audits = db.execute('SELECT id,concept_id,before_sha256,after_sha256,receipt FROM seed_reviews ORDER BY created').fetchall()
            assert len(audits) == 3 and [a['concept_id'] for a in audits] == r['approvals']
            rc = json.loads(audits[0]['receipt'])
            assert rc['original']['concept']['factual_review']['status'] == 'pending'
            assert rc['approved_package']['concepts'][0]['factual_review']['status'] == 'approved'
            assert all(s['verification'] == 'verified' for s in rc['approved_package']['concepts'][0]['sources'])
            assert audits[0]['before_sha256'] != audits[0]['after_sha256']
            assert audits[1]['before_sha256'] == audits[0]['after_sha256'], 'audit chain of catalog hashes broken'
            assert audits[2]['before_sha256'] == audits[1]['after_sha256']
            cards = {x[0] for x in db.execute('SELECT id FROM cards')}
            assert {'unique-constraint', 'authentication', 'authorization'} <= cards and len(cards) == 23
            v1 = {q['id']: q for q in store.content_package['questions'] if q['id'].endswith(':v1') and q['concept_id'] == 'unique-constraint'}
            assert all(q['factual_review']['status'] == 'pending' for q in v1.values()), 'original :v1 revisions must stay pending'
        assert len(pend()) == 86, len(pend())
        assert len(store.content_package['questions']) == 327 + 9
        assert len(store.catalog()) == 23
        r['after'] = dict(pending=len(pend()), learner_concepts=len(store.catalog()), question_rows=len(store.content_package['questions']), audit_rows=len(audits),
                          catalog_hash_chain_ok=True, original_v1_still_pending=True)
        # ---- reopen preserves approvals and does not re-pend them
        again = Store(path)
        assert len(again.catalog()) == 23 and len(pend()) == 86
        assert {c['id'] for c in again.content_package['concepts'] if c['factual_review']['status'] == 'approved'} == {'unique-constraint', 'authentication', 'authorization'}
        r['reopen_preserves'] = True

        # ---- CLI: preview is read-only, activate works on an explicit temp copy
        cli_db = Path(tmp) / 'cli.sqlite3'
        Store(cli_db)
        h0 = hashlib.sha256(cli_db.read_bytes()).hexdigest()
        py = sys.executable
        proc = subprocess.run([py, str(ROOT / 'app' / 'seedreview.py'), 'preview', 'unique-constraint', '--db', str(cli_db)], capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
        assert proc.returncode == 0, proc.stderr
        assert hashlib.sha256(cli_db.read_bytes()).hexdigest() == h0, 'CLI preview modified the DB file'
        review_file = Path(tmp) / 'review.json'
        review_file.write_text(json.dumps(review(Store(cli_db), 'unique-constraint'), ensure_ascii=False), encoding='utf-8')
        proc = subprocess.run([py, str(ROOT / 'app' / 'seedreview.py'), 'activate', 'unique-constraint', '--db', str(cli_db), '--review', str(review_file)],
                              capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
        assert proc.returncode == 0 and '"activated": true' in proc.stdout, proc.stderr
        r['cli'] = 'preview left the file hash unchanged; activate with explicit --db and --review succeeded on the temp copy'

        # ---- code fix: a prerequisite missing from the catalog is a clean ValueError, not KeyError/HTTP 500
        from unittest.mock import patch
        real_preview_db = seedreview.preview_db
        fresh = Store(Path(tmp) / 'ghost.sqlite3')
        body = review(fresh, 'authorization')

        def ghost(db, cid):
            out = real_preview_db(db, cid)
            out['concept']['prerequisites'] = ['ghost-prerequisite']
            return out
        with patch.object(seedreview, 'preview_db', ghost):
            r['missing_prerequisite_error'] = rejects(lambda: seedreview.activate(fresh, 'authorization', **body), fresh, 'prerequisites')

    sha_after = hashlib.sha256(REAL.read_bytes()).hexdigest()
    testguard.assert_real_db_unchanged()
    assert SHA_BEFORE == sha_after
    r['real_db_sha256_before_after'] = [SHA_BEFORE, sha_after]
    r['result'] = 'PASS'
    text = json.dumps(r, ensure_ascii=False, indent=1)
    if out:
        out.write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
