"""Temporary DB regressions for pending review and additive foundation install. No inference."""
import copy
import json
import sqlite3
import tempfile
import unittest
import io
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import testguard
import catalog
import seedreview
from store import ROOT, APP, Store


def tearDownModule():
    testguard.assert_real_db_unchanged()


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='seed-review-', dir=ROOT / 'data')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'db.sqlite3'
        self.store = Store(self.path)

    def request(self, cid):
        p = seedreview.preview(self.store, cid)
        return dict(sha256=p['sha256'], reviewer='fixture reviewer', confirm=True,
                    concept_evidence='Fixture only: reviewed all theory fields and limitations for this concept.',
                    source_reviews={s['url']: dict(status='checked', checked_at='2026-12-01T00:00:00+00:00',
                        evidence='Fixture only: checked primary source claims against the exact reviewed theory.') for s in p['concept']['sources']},
                    question_reviews={q['id']: 'Fixture only: checked prompt, answer, alternatives and required rubric reasoning.' for q in p['questions']})

    def rows(self):
        with self.store.connect() as db:
            return {t: [tuple(r) for r in db.execute(f'SELECT * FROM {t} ORDER BY 1,2')]
                    for t in ('cards', 'attempts', 'batches', 'batch_items', 'content_concepts', 'content_questions',
                              'content_revisions', 'content_imports', 'seed_reviews')}

    def test_frozen_seeds_and_build(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_v3', ROOT / 'tools/seeds/build_v3.py')
        build_v3 = importlib.util.module_from_spec(spec); spec.loader.exec_module(build_v3); build = build_v3.build
        v1 = catalog.load_seed(APP / 'seeds/catalog.v1.json')
        v2 = catalog.load_seed(APP / 'seeds/catalog.v2.json')
        v3 = catalog.load_seed()
        self.assertEqual(v3, build())
        self.assertEqual(v3['concepts'][:100], v2['concepts'])
        self.assertEqual(v3['questions'][:300], v2['questions'])
        self.assertEqual(v3['concepts'][:20], v1['concepts'])
        self.assertEqual((len(v3['concepts']), len(v3['questions'])), (109, 327))
        self.assertEqual(len(self.store.catalog()), 20)
        self.assertEqual(sum(c['factual_review']['status'] == 'pending' for c in v3['concepts']), 89)

    def test_api_preview_strict_confirmation_and_activation(self):
        import server
        from fastapi.testclient import TestClient
        client = TestClient(server.app)
        self.addCleanup(client.close)
        # Route tests do not start the process-wide MCP lifespan a second time.
        with patch.object(server, 'store', self.store):
            url = '/api/curriculum/seed-review/os-process'
            before = self.rows()
            self.assertEqual(client.get(url).status_code, 200)
            self.assertEqual(self.rows(), before)
            args = self.request('os-process')
            self.assertEqual(client.post(url + '/activate', json=dict(args, confirm='true')).status_code, 422)
            self.assertEqual(client.post(url + '/activate', json=dict(args, question_reviews={})).status_code, 409)
            self.assertEqual(self.rows(), before)
            self.assertEqual(client.post(url + '/activate', json=args).status_code, 200)
            self.assertEqual(client.get(url).status_code, 409)

    def test_cli_preview_does_not_initialize_or_write(self):
        before = self.rows()
        output = io.StringIO()
        with patch('sys.argv', ['seedreview.py', 'preview', 'os-process', '--db', str(self.path)]), \
                patch('store.Store', side_effect=AssertionError('Preview must never initialize Store')), redirect_stdout(output):
            seedreview.main()
        self.assertEqual(json.loads(output.getvalue())['concept']['id'], 'os-process')
        self.assertEqual(self.rows(), before)

    def test_activation_preserves_questions_and_reopen(self):
        before = self.rows()
        p = seedreview.preview(self.store, 'os-process')
        out = seedreview.activate(self.store, 'os-process', **self.request('os-process'))
        self.assertTrue(out['activated'])
        after = self.rows()
        oldq = {r[0]: r for r in after['content_questions']}
        for row in before['content_questions']:
            self.assertEqual(row, oldq[row[0]])
        self.assertEqual(len(after['content_questions']), 330)
        self.assertEqual(len(after['cards']), 21)
        self.assertEqual(len(after['seed_reviews']), 1)
        self.assertEqual(self.store._question('os-process', 'mcq')['id'], 'os-process:mcq:v2')
        self.assertEqual(seedreview.digest(p['concept']), seedreview.digest(json.loads(after['seed_reviews'][0][5])['original']['concept']))
        Store(self.path)
        self.assertEqual(self.rows(), after)
        with self.assertRaises(ValueError):
            seedreview.activate(self.store, 'os-process', **self.request('os-process'))

    def test_rejects_missing_and_unverified_evidence_without_writes(self):
        good = self.request('os-process')
        bads = [dict(confirm=False), dict(sha256='bad'), dict(reviewer=''), dict(source_reviews={'unknown': {}}),
                dict(question_reviews={}), dict(concept_evidence='ok')]
        r = copy.deepcopy(good['source_reviews'])
        r[next(iter(r))]['status'] = 'known_url'
        bads.append(dict(source_reviews=r))
        r = copy.deepcopy(good['source_reviews'])
        r[next(iter(r))]['checked_at'] = '2099-01-01T00:00:00+00:00'
        bads.append(dict(source_reviews=r))
        before = self.rows()
        for change in bads:
            with self.assertRaises(ValueError):
                seedreview.activate(self.store, 'os-process', **dict(good, **change))
            self.assertEqual(self.rows(), before)

    def test_prerequisite_and_stale_preview(self):
        before = self.rows()
        with self.assertRaisesRegex(ValueError, 'prerequisites'):
            seedreview.activate(self.store, 'os-virtual-memory', **self.request('os-virtual-memory'))
        self.assertEqual(self.rows(), before)
        stale = self.request('os-virtual-memory')
        seedreview.activate(self.store, 'os-process', **self.request('os-process'))
        with self.assertRaisesRegex(ValueError, 'Stale'):
            seedreview.activate(self.store, 'os-virtual-memory', **stale)
        seedreview.activate(self.store, 'os-virtual-memory', **self.request('os-virtual-memory'))
        self.assertEqual(len(self.store.catalog()), 22)

    def test_placeholder_evidence_and_missing_prerequisite_are_clean_rejections(self):
        # Independent-review hardening: documented <placeholders> are never evidence; a missing
        # prerequisite is a ValueError (HTTP 4xx), not a KeyError (HTTP 500).
        before = self.rows()
        good = self.request('os-process')
        for text in ('<30..4000 characters comparing theory, example, caveats and prerequisites>', 'checked ' * 10):
            with self.assertRaisesRegex(ValueError, 'placeholder'):
                seedreview.activate(self.store, 'os-process', **dict(good, concept_evidence=text))
        self.assertEqual(self.rows(), before)
        real = seedreview.preview_db

        def ghost(db, cid):
            out = real(db, cid)
            out['concept']['prerequisites'] = ['ghost-prerequisite']
            return out
        request = self.request('os-virtual-memory')
        with patch.object(seedreview, 'preview_db', ghost), self.assertRaisesRegex(ValueError, 'prerequisites'):
            seedreview.activate(self.store, 'os-virtual-memory', **request)
        self.assertEqual(self.rows(), before)

    def test_atomic_rollback_on_audit_failure(self):
        before = self.rows()
        with self.store.connect() as db:
            db.execute("CREATE TRIGGER fail_review BEFORE INSERT ON seed_reviews BEGIN SELECT RAISE(ABORT,'audit failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            seedreview.activate(self.store, 'os-process', **self.request('os-process'))
        self.assertEqual(self.rows(), before)
        self.assertEqual(len(self.store.catalog()), 20)

    def test_referenced_pending_and_legacy_rejected(self):
        with self.assertRaises(ValueError):
            seedreview.preview(self.store, 'transaction')
        with self.store.connect() as db:
            db.execute("INSERT INTO tutor_notes VALUES ('fixture','os-process','old question','old answer','fixture')")
        before = self.rows()
        with self.assertRaisesRegex(ValueError, 'references'):
            seedreview.activate(self.store, 'os-process', **self.request('os-process'))
        self.assertEqual(self.rows(), before)

    def test_additive_install_keeps_existing_pending_changes_and_history(self):
        # An established v2 DB is simulated separately. New seed must not overwrite local changes.
        other = Path(self.tmp.name) / 'upgrade.sqlite3'
        load = catalog.load_seed
        with patch.object(catalog, 'load_seed', lambda: load(APP / 'seeds/catalog.v2.json')):
            old = Store(other)
        with old.connect() as db:
            c = json.loads(db.execute("SELECT payload FROM content_concepts WHERE id='sql-select'").fetchone()[0])
            c['theory']['caution'] = 'Locally retained pending correction; must survive the repository seed upgrade.'
            db.execute('UPDATE content_concepts SET payload=? WHERE id=?', (catalog.canonical(c), c['id']))
            db.execute("UPDATE cards SET level=3,reviews=9 WHERE id='http'")
            original = {t: [tuple(r) for r in db.execute(f'SELECT * FROM {t} ORDER BY 1,2')]
                        for t in ('cards', 'attempts', 'batch_items', 'content_questions', 'content_imports')}
        upgraded = Store(other)
        with upgraded.connect() as db:
            self.assertEqual(json.loads(db.execute("SELECT payload FROM content_concepts WHERE id='sql-select'").fetchone()[0]), c)
            for t in ('cards', 'attempts', 'batch_items'):
                self.assertEqual([tuple(r) for r in db.execute(f'SELECT * FROM {t} ORDER BY 1,2')], original[t])
            for t in ('content_questions', 'content_imports'):
                self.assertTrue(set(original[t]) <= {tuple(r) for r in db.execute(f'SELECT * FROM {t}')})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM content_concepts').fetchone()[0], 109)


if __name__ == '__main__':
    unittest.main()
