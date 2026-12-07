"""Phase-one catalog/adaptive regression checks. Disposable DBs and mock transports only."""
import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from datetime import timedelta

import testguard  # Must precede Store/server imports.
import backup
import catalog
from store import Store, ROOT, now, SCHEMA_VERSION
from fsrs import Card


def tearDownModule():
    testguard.assert_real_db_unchanged()


def addition(cid='dynamic-concept', status='approved'):
    seed = catalog.load_seed()
    c = copy.deepcopy(seed['concepts'][0])
    c.update(id=cid, order=100, prerequisites=[], related_terms=['dynamic'])
    c['lesson']['id'] = cid
    c['lesson']['title'] = 'Dynamic concept'
    c['meta']['en'] = 'Dynamic concept'
    c['factual_review'] = dict(status=status, reviewer='fixture-reviewer', reviewed_at='2026-12-03T00:00:00+00:00')
    c['sources'][0]['verification'] = 'verified'  # Synthetic approval, not a claim of a real review.
    qs = copy.deepcopy(seed['questions'][:3])
    for q in qs:
        q.update(id=f'{cid}:{q["kind"]}:v1', concept_id=cid, factual_review=copy.deepcopy(c['factual_review']))
    return dict(schema_version=1, release='synthetic-addition', version=1, categories=[], concepts=[c], questions=qs)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='catalog-test-', dir=ROOT / 'data')
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'test.sqlite3'
        self.store = Store(self.path)

    def sql(self, sql, params=()):
        with self.store.connect() as db:
            return [tuple(r) for r in db.execute(sql, params)]

    def test_fresh_seed_stable_ids_and_idempotent_restart(self):
        self.assertEqual(set(self.store.BY_ID), catalog.LEGACY_IDS)
        self.assertEqual(len(self.store.questions), 327)  # 60 legacy + 267 pending, inert
        self.assertEqual(len(self.store.content_package['concepts']), 109)
        self.assertEqual(self.sql('PRAGMA user_version')[0][0], SCHEMA_VERSION)
        before = self.sql('SELECT * FROM content_imports')
        self.assertFalse(self.store.import_content(catalog.load_seed()))
        Store(self.path)
        self.assertEqual(self.sql('SELECT * FROM content_imports'), before)
        self.assertFalse(self.store.backup_dir.exists())

    def test_addition_survives_restart_and_is_available_without_code_changes(self):
        self.assertTrue(self.store.import_content(addition()))
        s = Store(self.path)
        self.assertIn('dynamic-concept', s.BY_ID)
        self.assertEqual(s.theory('dynamic-concept')['title'], 'Dynamic concept')
        self.assertIn('dynamic-concept', {e['id'] for e in s.dictionary_entries()})
        s.set_curriculum_priority('dynamic-concept', 100)
        self.assertEqual(s.study_state()['theory']['concept_id'], 'dynamic-concept')
        self.assertFalse(s.import_content(addition()))

    def test_invalid_import_rolls_back_whole_package(self):
        before = self.sql('SELECT * FROM content_concepts')
        cases = []
        p = addition(); p['concepts'].append(copy.deepcopy(p['concepts'][0])); cases.append(p)
        p = addition(); p['questions'].append(copy.deepcopy(p['questions'][0])); cases.append(p)
        p = addition(); p['questions'][0]['concept_id'] = 'missing'; cases.append(p)
        p = addition(); p['concepts'][0]['prerequisites'] = ['missing']; cases.append(p)
        p = addition(); p['concepts'][0]['prerequisites'] = ['dynamic-concept']; cases.append(p)
        p = addition(); p['concepts'][0]['difficulty'] = True; cases.append(p)
        p = addition(); p['concepts'][0]['category'] = 'missing'; cases.append(p)
        p = addition(); p['questions'][0]['correct'] = 99; cases.append(p)
        p = addition(); p['questions'][1]['rubric'] = ''; cases.append(p)
        p = addition(); p['concepts'][0]['factual_review']['status'] = 'unexamined'; cases.append(p)
        p = addition(); p['concepts'][0]['provenance'] = {'origin': 'third_party'}; cases.append(p)
        p = addition(); p['concepts'][0]['factual_review']['status'] = 'legacy_unreviewed'; cases.append(p)
        p = addition(); p['concepts'][0]['surprise'] = 'bad'; cases.append(p)
        p = addition(); p['questions'][0]['options'] = ['same', 'same']; cases.append(p)
        p = addition(); p['concepts'][0]['prerequisites'] = [{}]; cases.append(p)
        for package in cases:
            with self.subTest(package=package):
                with self.assertRaises(ValueError):
                    self.store.import_content(package)
                self.assertEqual(self.sql('SELECT * FROM content_concepts'), before)
                self.assertEqual(len(self.store.catalog()), 20)

    def test_cycle_across_existing_and_new_nodes_is_rejected(self):
        p = addition()
        existing = copy.deepcopy(catalog.load_seed()['concepts'][0])
        existing['prerequisites'] = ['dynamic-concept']
        p['concepts'][0]['prerequisites'] = ['transaction']
        p['concepts'].append(existing)
        with self.assertRaisesRegex(ValueError, 'cycle'):
            self.store.import_content(p)

    def test_version_conflict_and_question_id_reuse_rejected(self):
        p = addition()
        self.store.import_content(p)
        p['concepts'][0]['lesson']['note'] += ' Changed'
        with self.assertRaisesRegex(ValueError, 'different bytes'):
            self.store.import_content(p)
        p['version'] = 2
        p['questions'][0]['prompt'] += ' changed'
        with self.assertRaisesRegex(ValueError, 'immutable'):
            self.store.import_content(p)

    def test_new_question_revision_keeps_open_attempt_options_and_grading(self):
        a = self.store.next_question(True, 'transaction', 'mcq')
        self.assertEqual(a['question_id'], 'transaction:mcq:v1')
        q = copy.deepcopy(self.store.questions[a['question_id']])
        q.update(id='transaction:mcq:v2', revision=2, prompt='A replacement question', correct=1,
                 factual_review=dict(status='approved', reviewer='fixture', reviewed_at=now().isoformat()))
        p = dict(schema_version=1, release='question-revision', version=1, categories=[], concepts=[], questions=[q])
        self.store.import_content(p)
        resumed = Store(self.path).get_attempt(a['id'])
        self.assertEqual(resumed['question'], a['question'])
        correct = a['options'].index(self.store.questions[a['question_id']]['options'][0])
        graded = self.store.answer(a['id'], correct)
        self.assertEqual(graded['level'], 3)
        self.assertEqual(graded['correct_index'], correct)
        later = self.store.next_question(True, 'transaction', 'mcq')
        self.assertEqual(later['question_id'], 'transaction:mcq:v2')
        self.assertEqual(later['question'], q['prompt'])

    def test_prerequisite_mastery_priority_and_difficulty(self):
        p = addition()
        c = p['concepts'][0]
        c['prerequisites'] = ['transaction']
        c['difficulty'] = 3
        self.store.import_content(p)
        self.store.set_curriculum_priority('dynamic-concept', 100)
        with self.store.connect() as db:
            self.assertNotIn('dynamic-concept', self.store._unseen(db))
        self.sql("UPDATE cards SET reviews=1,first_seen=?,level=2 WHERE id='transaction'", (now().isoformat(),))
        with self.store.connect() as db:
            self.assertNotIn('dynamic-concept', self.store._unseen(db))
        self.sql("UPDATE cards SET level=3 WHERE id='transaction'")
        with self.store.connect() as db:
            self.assertEqual(self.store._unseen(db)[0], 'dynamic-concept')
        self.assertEqual(self.store.study_state()['theory']['concept_id'], 'dynamic-concept')

    def test_category_priority_and_determinism(self):
        self.store.set_curriculum_priority('Security', 50)
        with self.store.connect() as db:
            picks = self.store._unseen(db)
            self.assertEqual(picks[:2], ['sql-injection', 'password-hashing'])
        state = self.store.study_state()
        self.assertEqual(state['batch']['total'], 5)
        self.store.set_curriculum_priority('Tools', 100)
        self.assertEqual(Store(self.path).study_state()['batch']['concepts'], state['batch']['concepts'])

    def test_pending_content_never_selected_and_incomplete_active_questions_rejected(self):
        p = addition(status='pending')
        self.store.import_content(p)
        self.store.set_curriculum_priority('dynamic-concept', 100)
        with self.store.connect() as db:
            self.assertNotIn('dynamic-concept', self.store._unseen(db))
        p['version'] = 2
        p['concepts'][0]['factual_review']['status'] = 'approved'
        with self.assertRaisesRegex(ValueError, 'reviewed questions'):
            self.store.import_content(p)

    def test_adaptive_review_uses_only_learned_due_cards(self):
        self.assertEqual([catalog.adaptive_kind(n) for n in (1, 2, 3, 4)], ['mcq', 'mcq', 'written', 'application'])
        self.sql("UPDATE cards SET level=4 WHERE id='http'")  # unlearned and due remains ineligible
        self.assertTrue(self.store.problem_state('review')['done'])
        # Level 4 right after a single success is still 'low' evidence: understanding (written), not yet practical.
        for level, kind in ((1, 'mcq'), (2, 'mcq'), (3, 'written'), (4, 'written')):
            c = Card(); c.due = now() - timedelta(days=1)
            # Intent draw is keyed by (concept, reviews, last_review): fix last_review so the 25/5 written/application mix is deterministic.
            self.sql("UPDATE cards SET reviews=1,first_seen=?,fsrs=?,level=?,last_review='2026-01-01T00:00:00+00:00' WHERE id='transaction'",
                     (now().isoformat(), c.to_json(), level))
            a = self.store.problem_state('review')['attempt']
            self.assertEqual(a['concept_id'], 'transaction')
            self.assertEqual(a['kind'], kind)
            if kind == 'mcq':
                # Option order is shuffled: index 0 is right only by chance, which randomly lifted the tier. Answer wrong on purpose.
                with self.store.connect() as db:
                    wrong = (self.store._attempt_lesson(db.execute('SELECT * FROM attempts WHERE id=?', (a['id'],)).fetchone())['correct'] + 1) % 4
                self.assertEqual(self.store.answer(a['id'], wrong)['level'], 1)
            else:
                self.store.answer(a['id'], 'fixture answer')
                self.store.evaluate(a['id'], 4, 'fixture evaluation')
        self.assertTrue(self.store.problem_state('review')['done'])  # FSRS now schedules in future

    def test_incomplete_daily_batch_is_stable_across_restart_and_content_import(self):
        state = self.store.study_state()
        bid = state['batch']['id']
        self.store.batch_theory(bid, state['theory']['concept_id'], 'understood')
        self.store.import_content(addition())
        self.store.set_curriculum_priority('dynamic-concept', 100)
        resumed = Store(self.path).study_state()
        self.assertEqual(resumed['batch']['id'], bid)
        self.assertEqual(resumed['batch']['pos'], 2)
        self.assertEqual(resumed['batch']['concepts'], state['batch']['concepts'])
        while resumed['stage'] == 'theory':
            resumed = self.store.batch_theory(bid, resumed['theory']['concept_id'], 'understood')
        self.store.batch_start_quiz(bid)
        a = self.store.problem_state()['attempt']
        self.assertEqual(Store(self.path).problem_state()['attempt']['id'], a['id'])
        self.assertEqual(len(self.sql('SELECT * FROM attempts')), 1)

    def test_v3_migration_preserves_all_history_and_verified_backup(self):
        a = self.store.next_question(True, 'transaction', 'mcq')
        self.store.answer(a['id'], 0)
        self.store.study_state()
        self.sql("INSERT INTO tutor_notes VALUES ('note','transaction','q','a',?)", (now().isoformat(),))
        self.sql("INSERT INTO usage_log VALUES ('use',?,'tutor','fixture',1,1,1,1,2,'{}',NULL)", (now().isoformat(),))
        self.sql("INSERT INTO settings VALUES ('daily_new_limit','4')")
        tables = ['cards', 'attempts', 'batches', 'batch_items', 'theory_views', 'extra_sessions', 'tutor_notes', 'usage_log', 'settings']
        before, schemas = {}, {}
        for table in tables:
            cols = [r[1] for r in self.sql(f'PRAGMA table_info({table})') if r[1] != 'question_id']
            before[table] = self.sql(f'SELECT {",".join(cols)} FROM {table}')
            schemas[table] = (self.sql('SELECT sql FROM sqlite_master WHERE name=?', (table,))[0][0], cols)
        # Build an actual v3 shape with no catalog tables and no question_id column.
        self.path = Path(self.temp.name) / 'legacy-v3.sqlite3'
        with closing(sqlite3.connect(self.path)) as db:
            for table, (schema, cols) in schemas.items():
                schema = schema.replace(', question_id TEXT', '')
                self.assertNotIn('question_id', schema)
                db.execute(schema)
                db.executemany(f'INSERT INTO {table}({",".join(cols)}) VALUES ({",".join("?" for _ in cols)})', before[table])
            db.execute('PRAGMA user_version=3')
            db.commit()
        migrated = Store(self.path)
        self.store = migrated
        for table in tables:
            cols = [r[1] for r in self.sql(f'PRAGMA table_info({table})') if r[1] != 'question_id']
            self.assertEqual(self.sql(f'SELECT {",".join(cols)} FROM {table}'), before[table])
        files = list(migrated.backup_dir.glob('pre-migrate-*.sqlite3'))
        self.assertEqual(len(files), 1)
        with closing(sqlite3.connect(files[0])) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 3)
            for table in tables:
                self.assertEqual(db.execute(f'SELECT * FROM {table}').fetchall(), before[table])
        Store(self.path)
        self.assertEqual(len(list(migrated.backup_dir.glob('pre-migrate-*.sqlite3'))), 1)

    def test_migration_invalid_seed_rolls_back_and_retains_backup(self):
        self.sql('ALTER TABLE attempts DROP COLUMN question_id')
        self.sql('PRAGMA user_version=3')
        bad = catalog.load_seed(); bad['concepts'][0]['prerequisites'] = ['missing']
        with patch('catalog.load_seed', return_value=bad):
            with self.assertRaises(ValueError):
                Store(self.path)
        self.assertEqual(self.sql('PRAGMA user_version')[0][0], 3)
        self.assertNotIn('question_id', {r[1] for r in self.sql('PRAGMA table_info(attempts)')})
        self.assertEqual(len(list(self.store.backup_dir.glob('pre-migrate-*.sqlite3'))), 1)

    def test_backup_verification_failure_prevents_migration(self):
        from types import SimpleNamespace
        self.sql('ALTER TABLE attempts DROP COLUMN question_id')
        self.sql('PRAGMA user_version=3')
        real_connect = sqlite3.connect
        class BadBackup(sqlite3.Connection):
            def execute(self, query, *args, **kwargs):
                if query == 'PRAGMA integrity_check':
                    return SimpleNamespace(fetchone=lambda: ('synthetic integrity failure',))
                return super().execute(query, *args, **kwargs)
        def connect(path, *args, **kwargs):
            if Path(path).name.startswith('pre-migrate-'):
                kwargs['factory'] = BadBackup
            return real_connect(path, *args, **kwargs)
        with patch('store.sqlite3.connect', side_effect=connect):
            with self.assertRaisesRegex(ValueError, 'backup integrity'):
                Store(self.path)
        self.assertEqual(self.sql('PRAGMA user_version')[0][0], 3)
        self.assertNotIn('question_id', {r[1] for r in self.sql('PRAGMA table_info(attempts)')})

    def test_difficulty_four_root_requires_learned_high_readiness(self):
        package = addition()
        package['concepts'][0]['difficulty'] = 4
        self.store.import_content(package)
        self.store.set_curriculum_priority('dynamic-concept', 100)
        with self.store.connect() as db:
            self.assertNotIn('dynamic-concept', self.store._unseen(db))
        self.sql("UPDATE cards SET reviews=1,level=4,first_seen=? WHERE id='transaction'", (now().isoformat(),))
        with self.store.connect() as db:
            self.assertEqual(self.store._unseen(db)[0], 'dynamic-concept')

    def test_dynamic_backup_roundtrip_and_reference_validation(self):
        self.store.import_content(addition())
        a = self.store.next_question(True, 'dynamic-concept', 'written')
        self.store.answer(a['id'], 'fixture')
        raw, _, _ = backup.build(self.store, 'json')
        fresh = Store(Path(self.temp.name) / 'restored.sqlite3')
        preview = backup.preview(fresh, raw)
        backup.apply(fresh, preview['preview_id'], 'restore', confirm=True)
        self.assertEqual(backup.snapshot(fresh), backup.snapshot(self.store))
        self.assertIn('dynamic-concept', fresh.BY_ID)
        self.assertEqual(fresh.get_attempt(a['id'])['question_id'], 'dynamic-concept:written:v1')
        body = json.loads(raw)
        body['data']['content_extension']['question_refs'][a['id']] = 'missing'
        body['manifest']['data_sha256'] = __import__('hashlib').sha256(backup.canonical(body['data'])).hexdigest()
        with self.assertRaises(backup.BackupError):
            backup.parse_archive(json.dumps(body).encode())

    def test_dictionary_http_and_tutor_local_use_persisted_dynamic_catalog(self):
        from fastapi.testclient import TestClient
        import server
        self.store.import_content(addition())
        old = server.store._inst
        server.store._inst = self.store
        try:
            # Route-only test: leave the single-use MCP lifespan to integration tests.
            from contextlib import closing
            with closing(TestClient(server.app, base_url='http://127.0.0.1')) as client:
                r = client.get('/api/dictionary/dynamic-concept')
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()['title'], 'Dynamic concept')
                r = client.post('/api/tutor/local', json={'concept_id': 'dynamic-concept', 'topic': 'easy'})
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.json()['text'])
        finally:
            server.store._inst = old


if __name__ == '__main__':
    unittest.main()
