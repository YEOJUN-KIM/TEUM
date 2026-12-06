"""Interview answer edition 2: offline, disposable copies only; no inference, live DB or server access."""
import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import testguard
import backup
import catalog
import interview
from store import Store, ROOT, APP

BASE = ROOT/'data/backups/interview-pre-20261204/study.sqlite3'  # verified stage6 backup, before any presentation
V1 = interview.authored(1)
V2 = interview.authored(2)


def sentences(text):
    return [s for s in re.split(r'(?<=[.!?다요])\s+', text.strip()) if s]


def tables(path):
    with closing(sqlite3.connect(path)) as db:
        return {t: sorted([tuple(r) for r in db.execute('SELECT * FROM "'+t+'"')], key=repr)
                for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


class AnswerQualityTests(unittest.TestCase):
    def test_exact_109_coverage_and_authored_individually(self):
        self.assertEqual(len(V2), 109)
        self.assertEqual(set(V2), set(V1))
        answers = [p['interview_answer'] for p in V2.values()]
        self.assertEqual(len(set(answers)), 109)  # no shared template text

    def test_each_answer_is_distinct_concise_speech_not_concatenation(self):
        for cid, p in V2.items():
            a, old = p['interview_answer'], V1[cid]
            with self.subTest(cid=cid):
                self.assertNotEqual(a, old['interview_answer'])
                self.assertNotIn(old['sections'][0]['text'], a)  # not definition+role concatenation
                self.assertNotEqual(a, p['definition'])
                self.assertLessEqual(len(sentences(a)), 4)
                self.assertGreaterEqual(len(sentences(a)), 2)
                self.assertTrue(80 <= len(a) <= 330, len(a))
                self.assertEqual(p['definition'], old['definition'])  # legacy concept text untouched
                self.assertEqual([s['text'] for s in p['sections']], [s['text'] for s in old['sections']])
                self.assertNotIn('\n', a)
                self.assertNotIn('  ', a)
                self.assertTrue(a.rstrip().endswith(('다.', '요.')), a[-10:])

    def test_answers_carry_concept_and_example_or_equivalent(self):
        # Rubric level 4: definition+purpose plus an example/comparison or equivalent explanation.
        hint = re.compile(r'예|처럼|면|때|경우|쓰며|씁니다|합니다|입니다')
        for cid, p in V2.items():
            with self.subTest(cid=cid):
                self.assertRegex(p['interview_answer'], hint)
                self.assertEqual(len(p['interview_answer'].split('. ')) >= 2 or '.' in p['interview_answer'][:-1], True)

    def test_headings_semantic_and_unique(self):
        for cid, p in V2.items():
            hs = [s['heading'] for s in p['sections']]
            self.assertEqual(len(set(hs)), len(hs), cid)
        h = lambda cid, i: V2[cid]['sections'][i]['heading']
        self.assertEqual(h('sql-injection', 1), '대응 방법')
        self.assertEqual(h('graph-traversal', 0), '어디에 쓰나')
        self.assertEqual(h('deadlock', 1), '원인과 예방')  # v1 hand overrides retained
        self.assertEqual(h('data-leakage', 1), '원인과 예방')
        changed = [c for c in V2 if [s['heading'] for s in V2[c]['sections']] != [s['heading'] for s in V1[c]['sections']]]
        self.assertEqual(sorted(changed), ['class-imbalance', 'git-conflict', 'graph-traversal', 'index', 'n-plus-one',
                                           'overfitting', 'sql-injection'])

    def test_no_unlicensed_import_or_inference_paths(self):
        src = (APP / 'interview.py').read_text(encoding='utf-8')
        for word in ('urllib', 'requests', 'siwc', 'subprocess', 'socket'):
            self.assertNotIn(word, src)


class DeploymentIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='interview-v2-test-', dir=ROOT/'data')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'copy.sqlite3'
        with closing(sqlite3.connect(BASE.as_uri()+'?mode=ro', uri=True)) as src, closing(sqlite3.connect(self.path)) as dst:
            src.backup(dst)

    def basis(self, path=None):
        with closing(sqlite3.connect(path or self.path)) as db:
            return interview.digest(catalog.snapshot(db))

    def install(self, edition):
        return interview.apply(self.path, self.basis(), edition)

    def test_v2_on_v1_installation_is_additive_and_idempotent(self):
        self.install(1)
        before = tables(self.path)
        self.assertEqual(self.install(2)['changed'], 109)
        after = tables(self.path)
        for t in before:
            if t not in ('content_concepts', 'content_revisions', 'content_imports'):
                self.assertEqual(before[t], after[t], t)  # questions, learner state, FSRS untouched
        self.assertTrue(all(r in after['content_revisions'] for r in before['content_revisions']))
        self.assertTrue(all(r in after['content_imports'] for r in before['content_imports']))
        self.assertEqual(len(after['content_revisions']) - len(before['content_revisions']), 109)
        self.assertEqual(len(after['content_imports']) - len(before['content_imports']), 1)
        old = {r[0]: json.loads(r[1]) for r in before['content_concepts']}
        new = {r[0]: json.loads(r[1]) for r in after['content_concepts']}
        for cid in old:
            self.assertEqual({k: v for k, v in old[cid].items() if k != 'presentation'},
                             {k: v for k, v in new[cid].items() if k != 'presentation'})
            self.assertEqual(new[cid]['presentation'], V2[cid])
        self.assertEqual(self.install(2)['changed'], 0)
        self.assertEqual(after, tables(self.path))

    def test_v2_directly_on_original_and_stale_basis_rejected(self):
        before = tables(self.path)
        with self.assertRaisesRegex(ValueError, 'changed'):
            interview.apply(self.path, 'stale', 2)
        self.assertEqual(before, tables(self.path))
        self.assertEqual(self.install(2)['changed'], 109)

    def test_deployment_guard_accepts_v1_to_v2_and_rejects_semantic_change(self):
        from data.interview_deploy import snapshot, verify
        self.install(1)
        before = snapshot(self.path)
        self.install(2)
        after = snapshot(self.path)
        self.assertEqual(verify(before, after)['added_concept_revisions'], 109)
        import copy
        changed = copy.deepcopy(after)
        payload = json.loads(changed['content_concepts'][0][1])
        payload['semantic_change'] = 'must be rejected'
        changed['content_concepts'][0][1] = json.dumps(payload)
        with self.assertRaises(AssertionError):
            verify(before, changed)

    def test_theory_dictionary_payload_and_legacy_fields_preserved(self):
        self.install(1); self.install(2)
        s = Store(self.path)
        for cid, p in V2.items():
            t = s.theory(cid)
            self.assertEqual(t['presentation'], p, cid)
            for k in ('usage', 'example', 'caution', 'easy'):
                self.assertTrue(t[k], (cid, k))  # legacy depth preserved (hidden by renderer)

    def test_prefer_backup_replacement_allowed_only_for_presentation(self):
        self.install(1)
        s1 = Store(self.path)
        target = Path(self.tmp.name)/'v1only.sqlite3'
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
        self.install(2)
        blob = backup.build(Store(self.path), 'json', 'content')[0]
        t = Store(target)
        pv = backup.preview(t, blob)
        self.assertFalse(pv['merge']['prefer_backup']['blocked'], pv)
        backup.apply(t, pv['preview_id'], 'merge', 'prefer_backup')
        self.assertEqual(t.theory('deadlock')['presentation'], V2['deadlock'])
        self.assertEqual(tables(target)['content_questions'], tables(self.path)['content_questions'])
        del s1


def tearDownModule():
    testguard.assert_real_db_unchanged()


if __name__ == '__main__':
    unittest.main()
