"""Phase 2/3 checks: throwaway DBs, actual SIWC transport with synthetic SSE only."""
import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import testguard
import catalog
import refill
import siwc
import httpx
import server
from fastapi.testclient import TestClient
from store import Store, ROOT, APP
from verify_catalog import addition


def tearDownModule():
    testguard.assert_real_db_unchanged()


class RefillTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='refill-test-', dir=ROOT / 'data')
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / 'offline.sqlite3')
        self.id = 'gen-' + 'a' * 32
        self.calls = []
        self.output = None
        self.error = False
        self.partial = False
        secrets = siwc.MemorySecretStore()
        secrets.save(dict(access_token='fixture-access', refresh_token='fixture-refresh', expires_at=int(time.time()) + 36000,
                          scopes=[siwc.PLAN_SCOPE], model='fixture-model'))
        def handler(req):
            self.calls.append(json.loads(req.content))
            if self.error:
                return httpx.Response(429, json={'error': {'code': 'subscription_sharing_usage_limit_exceeded'}})
            text = self.output if self.output is not None else json.dumps(self.package())
            ev = [{'type': 'response.output_text.delta', 'delta': text}]
            if not self.partial:
                ev.append({'type': 'response.completed', 'response': {'usage': {'input_tokens': 12, 'output_tokens': 30, 'total_tokens': 42}}})
            return httpx.Response(200, text=''.join('data: ' + json.dumps(e) + '\n\n' for e in ev))
        self.provider = siwc.SiwcProvider(secrets, http=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
        refill.settings(self.store, dict(refill.DEFAULTS, batch=1))

    def package(self):
        p = addition(self.id + '-01', status='pending')
        p['release'] = self.id
        return p

    def generate(self):
        return refill.generate(self.store, self.provider, self.id, 'Database', True)

    def approve(self, p, **kw):
        args = dict(request_id=p['id'], sha256=p['sha256'], reviewer='Synthetic reviewer',
                    source_evidence={s['url']: 'Fixture source evidence, not a real verification.' for c in p['package']['concepts'] for s in c['sources']},
                    acknowledge_flags=True, confirm=True)
        args.update(kw)
        return refill.approve(self.store, **args)

    def test_defaults_planner_and_settings_are_inert(self):
        j = refill.inventory(self.store)
        self.assertEqual(j['settings']['threshold'], 15)
        self.assertFalse(j['settings']['auto_enabled'])
        self.assertEqual(refill.DEFAULTS['batch'], 20)
        self.assertEqual(sum(c['total'] for c in j['categories']), 109)  # 20 active + 89 pending
        self.assertEqual(j['eligible_unseen'], 14)
        self.assertTrue(j['shortage'])
        self.assertEqual(self.calls, [])
        refill.settings(self.store, dict(refill.DEFAULTS, auto_enabled=True, max_calls_per_day=1))
        self.assertEqual(refill.inventory(self.store)['auto_executor'], 'not_installed')
        self.assertEqual(self.calls, [])
        for key, value in [('threshold', True), ('batch', 21), ('max_calls_per_day', 0), ('auto_enabled', 1)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                refill.settings(self.store, dict(refill.DEFAULTS, **{key: value}))

    def test_v4_upgrade_has_verified_backup_and_preserves_rows(self):
        self.store.set_curriculum_priority('Database', 50)
        with self.store.connect() as db:
            db.execute('PRAGMA user_version=4')
            before = {name: [tuple(r) for r in db.execute('SELECT * FROM ' + name)]
                      for name in ('cards', 'content_concepts', 'curriculum_priorities', 'settings')}
        reopened = Store(self.store.path)
        backups = list(reopened.backup_dir.glob('pre-migrate-*.sqlite3'))
        self.assertEqual(len(backups), 1)
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(backups[0])) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 4)
        with reopened.connect() as db:
            from store import SCHEMA_VERSION
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
            for name, rows in before.items():
                self.assertEqual([tuple(r) for r in db.execute('SELECT * FROM ' + name)], rows)

    def test_trackable_seed_plan_has_exact_counts_and_legacy_values(self):
        plan = json.loads((APP / 'seeds/plan.v2.json').read_text())
        ids = [x for c in plan['categories'] for x in c['existing'] + c['new']]
        self.assertEqual(len(ids), 100)
        self.assertEqual(len(set(ids)), 100)
        self.assertEqual(sum(len(c['new']) for c in plan['categories']), 80)
        self.assertTrue(all(c['target'] == len(c['existing']) + len(c['new']) for c in plan['categories']))
        self.assertEqual({x for c in plan['categories'] for x in c['existing']}, catalog.LEGACY_IDS)
        self.assertFalse(str(catalog.SEED.relative_to(ROOT)).startswith('data'))
        self.assertEqual(catalog.load_seed(APP / 'seeds/catalog.v1.json'), catalog.load_seed(ROOT / 'data/catalog.seed.json'))
        self.assertEqual(catalog.SEED.name, 'catalog.v3.json')
        self.assertTrue(set(ids) <= {c['id'] for c in catalog.load_seed()['concepts']})

    def test_generation_is_inert_bounded_pending_and_usage_separate(self):
        p = self.generate()
        self.assertEqual(p['label'], 'AI-unverified')
        self.assertEqual(len(self.store.catalog()), 20)
        self.assertEqual(p['package']['concepts'][0]['sources'][0]['verification'], 'pending')
        self.assertIsNone(p['package']['concepts'][0]['factual_review']['reviewer'])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]['max_output_tokens'], 24000)
        self.assertLess(len(self.calls[0]['input'][0]['content']), 100000)
        self.assertEqual(self.store.usage_summary()['by_feature']['content_generation']['calls'], 1)
        self.assertEqual(self.store.usage_summary()['by_feature']['grading']['calls'], 0)
        self.assertTrue(p['flags'])
        with self.assertRaises(Exception): self.generate()
        self.assertEqual(len(self.calls), 1)

    def test_human_evidence_and_digest_required_then_atomic_import(self):
        p = self.generate()
        for overrides in [dict(sha256='bad'), dict(source_evidence={}), dict(acknowledge_flags=False), dict(confirm=False)]:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError): self.approve(p, **overrides)
        self.assertEqual(len(self.store.catalog()), 20)
        self.assertTrue(self.approve(p)['imported'])
        reopened = Store(self.store.path)
        self.assertEqual(len(reopened.catalog()), 21)
        self.assertEqual(refill.preview(reopened, self.id)['status'], 'imported')
        self.assertEqual(reopened._question(self.id + '-01', 'mcq')['factual_review']['reviewer'], 'Synthetic reviewer')
        with self.assertRaises(ValueError): self.approve(p)

    def test_approval_failure_rolls_back_receipt_and_cards(self):
        p = self.generate()
        real = catalog.import_package
        def fail(db, package):
            real(db, package)
            raise ValueError('Synthetic failure after content writes')
        with patch.object(catalog, 'import_package', side_effect=fail), self.assertRaises(ValueError): self.approve(p)
        self.assertEqual(refill.preview(self.store, self.id)['status'], 'pending')
        self.assertEqual(len(Store(self.store.path).catalog()), 20)
        self.approve(p)

    def test_stale_catalog_refuses_import(self):
        p = self.generate()
        self.store.import_content(addition('another-fixture'))
        with self.assertRaisesRegex(ValueError, 'Catalog changed'): self.approve(p)

    def test_provider_failure_no_retry_or_content_change(self):
        self.error = True
        with self.assertRaises(ValueError): self.generate()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(refill.preview(self.store, self.id)['status'], 'failed')
        self.assertEqual(len(self.store.catalog()), 20)
        self.assertEqual(self.store.usage_summary()['by_feature']['content_generation']['errors'], 1)

    def test_incomplete_stream_is_not_staged(self):
        self.partial = True
        with self.assertRaises(ValueError): self.generate()
        self.assertEqual(refill.preview(self.store, self.id)['status'], 'failed')
        self.assertEqual(len(self.calls), 1)

    def test_partial_malformed_or_oversize_response_fails_closed(self):
        for idx, text in enumerate(['not JSON', '{"x":1,"x":2}', 'x' * (refill.MAX_BYTES + 1)]):
            self.id = 'gen-' + str(idx) * 32
            self.output = text
            with self.assertRaises(ValueError): self.generate()
            self.assertEqual(len(self.store.catalog()), 20)
        self.assertEqual(len(self.calls), 3)

    def test_daily_budget_and_explicit_consent(self):
        refill.settings(self.store, dict(refill.DEFAULTS, batch=1, max_calls_per_day=1))
        with self.assertRaises(ValueError): refill.generate(self.store, self.provider, self.id, 'Database', False)
        self.assertEqual(self.calls, [])
        self.generate()
        self.id = 'gen-' + 'b' * 32
        with self.assertRaisesRegex(ValueError, 'Daily'): self.generate()
        self.assertEqual(len(self.calls), 1)

    def test_invalid_fields_questions_dag_and_source_metadata(self):
        base = self.package()
        cases = []
        p = copy.deepcopy(base); p['concepts'][0]['theory']['extra'] = 'bad'; cases.append(p)
        p = copy.deepcopy(base); p['concepts'][0]['sources'][0]['extra'] = 'bad'; cases.append(p)
        p = copy.deepcopy(base); p['concepts'][0]['factual_review']['extra'] = 'bad'; cases.append(p)
        p = copy.deepcopy(base); p['concepts'][0]['prerequisites'] = [self.id + '-01']; cases.append(p)
        p = copy.deepcopy(base); p['questions'][0]['correct'] = True; cases.append(p)
        p = copy.deepcopy(base); p['questions'][0]['rubric'] = ''; cases.append(p)
        p = copy.deepcopy(base); p['questions'][0]['concept_id'] = 'missing'; cases.append(p)
        for p in cases:
            with self.subTest(p=p), self.assertRaises(ValueError):
                refill.stage(self.store, self.id, p, {'origin': 'siwc'}, 1, 'Database')
        self.assertEqual(len(self.store.catalog()), 20)

    def test_full_100_seed_stage_does_not_rewrite_legacy(self):
        seed = catalog.load_seed(APP / 'seeds/catalog.v1.json')
        legacy = copy.deepcopy(seed)
        for idx in range(80):
            p = addition('seed-fixture-' + str(idx), status='pending')
            seed['concepts'] += p['concepts']; seed['questions'] += p['questions']
        seed['version'] = 2
        p = refill.stage(self.store, 'seed-fixture', seed, {'origin': 'repository_seed'})
        self.assertEqual(len(p['package']['concepts']), 80)
        self.assertEqual(len(self.store.catalog()), 20)
        with self.assertRaisesRegex(ValueError, 'individual concept review'):
            self.approve(p)
        self.assertEqual(len(Store(self.store.path).catalog()), 20)
        self.assertEqual([c for c in self.store.content_package['concepts'] if c['id'] in catalog.LEGACY_IDS],
                         sorted(legacy['concepts'], key=lambda c: c['id']))

    def test_api_strict_payload_and_preview_flow(self):
        c = TestClient(server.app)
        self.addCleanup(c.close)
        with patch.object(server, 'store', self.store), patch.object(server, '_siwc', return_value=self.provider):
            self.assertEqual(c.get('/api/curriculum').status_code, 200)
            self.assertEqual(c.post('/api/curriculum/generate', json=dict(request_id=self.id, category='Database', confirm='yes')).status_code, 422)
            p = c.post('/api/curriculum/generate', json=dict(request_id=self.id, category='Database', confirm=True)).json()
            self.assertEqual(p['label'], 'AI-unverified')
            self.assertEqual(c.get('/api/curriculum/proposal/' + self.id).status_code, 200)
            self.assertEqual(c.post('/api/curriculum/priority', json=dict(target='Database', priority=90)).status_code, 200)
            self.assertEqual(c.post('/api/curriculum/seed-preview', json={'invalid': True}).status_code, 409)
            self.assertEqual(c.post('/api/curriculum/seed-preview', content='{"id":1,"id":2}',
                                    headers={'Content-Type': 'application/json'}).status_code, 409)


if __name__ == '__main__': unittest.main()
