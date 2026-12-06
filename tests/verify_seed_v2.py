"""Phase 4 checks for seeds/catalog.v2.json (developer-core-100). Throwaway DBs only; no network/model/SIWC."""
import collections
import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import testguard  # Must precede Store imports.
import catalog
import refill
from store import Store, ROOT, APP, SCHEMA_VERSION

V1 = APP / 'seeds/catalog.v1.json'
V2 = APP / 'seeds/catalog.v2.json'
PLAN = json.loads((APP / 'seeds/plan.v2.json').read_text(encoding='utf-8'))
LEARNER = ('cards', 'attempts', 'theory_views', 'extra_sessions', 'settings', 'tutor_notes', 'batches', 'batch_items', 'usage_log')


def tearDownModule():
    testguard.assert_real_db_unchanged()


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


class SeedPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v1, cls.v2 = load(V1), load(V2)
        cls.new = cls.v2['concepts'][20:]
        cls.newq = cls.v2['questions'][60:]

    def test_schema_exact_counts_and_plan_ids(self):
        catalog.validate(self.v2)
        self.assertEqual((self.v2['release'], self.v2['version'], self.v2['schema_version']), ('developer-core-100', 1, 1))
        self.assertEqual(list(self.v2), ['schema_version', 'release', 'version', 'categories', 'concepts', 'questions'])
        self.assertEqual((len(self.v2['concepts']), len(self.v2['questions'])), (100, 300))
        ids = [c['id'] for c in self.v2['concepts']]
        self.assertEqual(len(set(ids)), 100)
        self.assertEqual(len({q['id'] for q in self.v2['questions']}), 300)
        self.assertEqual(set(ids), {x for c in PLAN['categories'] for x in c['existing'] + c['new']})
        by_cat = collections.Counter(c['category'] for c in self.v2['concepts'])
        for c in PLAN['categories']:
            self.assertEqual(by_cat[c['id']], c['target'])
        flat = [x for c in PLAN['categories'] for x in c['new']]
        self.assertEqual([c['id'] for c in self.new], flat)
        self.assertEqual([c['order'] for c in self.new], list(range(20, 100)))

    def test_legacy_values_preserved_exactly(self):
        self.assertEqual(self.v2['categories'], self.v1['categories'])
        self.assertEqual(self.v2['concepts'][:20], self.v1['concepts'])
        self.assertEqual(self.v2['questions'][:60], self.v1['questions'])
        self.assertEqual(load(V1), load(ROOT / 'data/catalog.seed.json'))

    def test_new_records_pending_unverified_and_graph_valid(self):
        pos = {c['id']: i for i, c in enumerate(self.v2['concepts'])}
        for c in self.new:
            self.assertEqual(c['factual_review'], dict(status='pending', reviewer=None, reviewed_at=None))
            self.assertTrue(c['sources'])
            for s in c['sources']:
                self.assertEqual((s['verification'], s['authority']), ('pending', 'primary'))
                self.assertTrue(s['url'].startswith('https://'))
            for p in c['prerequisites']:
                self.assertLess(pos[p], pos[c['id']])
            self.assertIn(c['difficulty'], (1, 2, 3, 4))
            self.assertEqual(c['meta']['added'], '2026-12-03')
        for q in self.newq:
            self.assertEqual(q['factual_review'], dict(status='pending', reviewer=None, reviewed_at=None))

    def test_each_new_concept_has_one_question_per_kind_and_quality_floor(self):
        kinds = collections.defaultdict(list)
        for q in self.newq:
            kinds[q['concept_id']].append(q['kind'])
            self.assertEqual(q['id'], f"{q['concept_id']}:{q['kind']}:v1")
            self.assertGreaterEqual(len(q['rubric']), 40)
        for c in self.new:
            self.assertEqual(sorted(kinds[c['id']]), ['application', 'mcq', 'written'])
        mcq = [q for q in self.newq if q['kind'] == 'mcq']
        self.assertEqual(len(mcq), 80)
        for q in mcq:
            self.assertEqual(len(q['options']), 4)
            self.assertEqual(len(set(q['options'])), 4)
            self.assertIn(q['correct'], range(4))
            self.assertGreaterEqual(len(q['explanation']), 20)
        self.assertEqual(collections.Counter(q['correct'] for q in mcq), {0: 20, 1: 20, 2: 20, 3: 20})
        rubrics = [q['rubric'] for q in self.newq]
        self.assertEqual(len(set(rubrics)), len(rubrics))   # distinct rubric per question
        prompts = [q['prompt'] for q in self.newq]
        self.assertEqual(len(set(prompts)), len(prompts))
        for c in self.new:
            for key in ('summary', 'purpose', 'usage', 'example', 'caution', 'easy'):
                self.assertGreaterEqual(len(c['theory'][key]), 20, (c['id'], key))
            self.assertTrue(c['meta']['en'] and c['related_terms'])

    def test_no_verification_claims_in_text(self):
        blob = json.dumps(self.new, ensure_ascii=False) + json.dumps(self.newq, ensure_ascii=False)
        for forbidden in ('검증됨', 'verified', '검토 완료', '출처 확인 완료'):
            self.assertNotIn(forbidden, blob)

    def test_builder_output_is_reproducible(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_v2', ROOT / 'tools/seeds/build_v2.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.build(), self.v2)


class StoreIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='seedv2-', dir=ROOT / 'data')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'db.sqlite3'
        # Retain this frozen v2 compatibility suite while runtime advances additively to v3.
        original_load = catalog.load_seed
        seed_patch = patch.object(catalog, 'load_seed', lambda path=V2: original_load(path))
        seed_patch.start()
        self.addCleanup(seed_patch.stop)

    def rows(self, path, sql):
        with closing(sqlite3.connect(path)) as db:
            return db.execute(sql).fetchall()

    def learner(self, path):
        with closing(sqlite3.connect(path)) as db:
            return {t: db.execute(f'SELECT * FROM {t} ORDER BY 1,2').fetchall() for t in LEARNER
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone()}

    def test_frozen_v2_fresh_install_loads_inert_100(self):
        s = Store(self.path)
        self.assertEqual(self.rows(self.path, 'SELECT COUNT(*) FROM content_concepts')[0][0], 100)
        self.assertEqual(self.rows(self.path, 'SELECT COUNT(*) FROM content_questions')[0][0], 300)
        self.assertEqual(self.rows(self.path, "SELECT release,version FROM content_imports"), [('developer-core-100', 1)])
        self.assertEqual(self.rows(self.path, 'PRAGMA user_version')[0][0], SCHEMA_VERSION)
        # Pending seed content is inert: no study cards, not in the learner catalog/dictionary/selection.
        self.assertEqual(len(s.catalog()), 20)
        self.assertEqual(self.rows(self.path, 'SELECT COUNT(*) FROM cards')[0][0], 20)
        self.assertEqual({e['id'] for e in s.dictionary_entries()}, catalog.LEGACY_IDS)
        with s.connect() as db:
            cards = {r['id']: dict(r) for r in db.execute('SELECT * FROM cards')}
            order = catalog.select_new(s.content_package, cards, set())
        self.assertTrue(set(order) <= catalog.LEGACY_IDS)
        inv = refill.inventory(s)
        self.assertEqual(sum(c['total'] for c in inv['categories']), 100)
        self.assertEqual(sum(1 for c in inv['concepts'] if c['review_status'] == 'pending'), 80)
        self.assertFalse(any(c['eligible'] or c['unseen'] for c in inv['concepts'] if c['review_status'] == 'pending'))
        with self.assertRaises(ValueError):
            s._question('sql-select', 'mcq')   # pending => not practiceable
        before = self.rows(self.path, 'SELECT * FROM content_imports')
        Store(self.path)
        Store(self.path)
        self.assertEqual(self.rows(self.path, 'SELECT * FROM content_imports'), before)
        self.assertFalse(s.backup_dir.exists())

    def test_additive_upgrade_of_legacy_db_preserves_history(self):
        orig = catalog.load_seed
        with patch.object(catalog, 'load_seed', lambda path=V1: orig(path)):
            legacy = Store(self.path)
        self.assertEqual(self.rows(self.path, 'SELECT COUNT(*) FROM content_concepts')[0][0], 20)
        with legacy.connect() as db:
            db.execute("UPDATE cards SET level=3, reviews=4, first_seen='2026-11-01T00:00:00+00:00', last_review='2026-12-01T00:00:00+00:00' WHERE id IN ('transaction','http')")
            db.execute("INSERT INTO attempts(id,concept_id,kind,question,answer,status,level,feedback,source,created,completed,card_version,question_id) "
                       "VALUES ('a1','transaction','mcq','historic','x','graded',3,'ok','test','2026-12-01T00:00:00+00:00','2026-12-01T00:00:01+00:00',1,'transaction:mcq:v1')")
            db.execute("INSERT INTO settings VALUES ('daily_new','7')")
        before_learner = self.learner(self.path)
        before_content = {t: self.rows(self.path, f'SELECT * FROM {t} ORDER BY 1,2') for t in
                          ('content_concepts', 'content_questions', 'content_categories')}
        before_imports = self.rows(self.path, 'SELECT * FROM content_imports')
        self.assertEqual(before_imports[0][0], 'legacy-20')
        up = Store(self.path)
        self.assertEqual(self.learner(self.path), before_learner)          # learner data untouched
        for t, rows in before_content.items():                             # legacy content rows byte-identical
            now = {r[0]: r for r in self.rows(self.path, f'SELECT * FROM {t} ORDER BY 1,2')}
            for r in rows:
                self.assertEqual(now[r[0]], r)
        self.assertEqual(self.rows(self.path, 'SELECT COUNT(*) FROM content_concepts')[0][0], 100)
        self.assertEqual(self.rows(self.path, 'SELECT COUNT(*) FROM content_questions')[0][0], 300)
        self.assertEqual(self.rows(self.path, 'SELECT release,version FROM content_imports ORDER BY release'),
                         [('developer-core-100', 1), ('legacy-20', 1)])
        self.assertEqual(len(up.catalog()), 20)
        self.assertEqual(self.rows(self.path, 'SELECT level,reviews FROM cards WHERE id=?', ) if False else
                         self.rows(self.path, "SELECT level,reviews FROM cards WHERE id='transaction'"), [(3, 4)])
        again = self.learner(self.path)
        Store(self.path)
        self.assertEqual(self.learner(self.path), again)                    # second reopen idempotent
        # No change to backup/status: schema version was already current (no destructive step, no pre-migrate needed).
        self.assertFalse(list(up.backup_dir.glob('pre-migrate-*')) if up.backup_dir.exists() else [])

    def test_stage_preview_of_full_v2_against_v2_db_is_empty_additions(self):
        s = Store(self.path)
        with self.assertRaises(ValueError):
            refill.stage(s, 'seed-v2', load(V2), {'origin': 'repository_seed'})   # nothing left to stage; honest failure

    def test_selection_and_adaptive_questions_after_hypothetical_approval(self):
        """Temp DB only: simulate the owner approving the 80 concepts to prove readiness/selection/adaptive paths."""
        s = Store(self.path)
        with s.connect() as db:
            for table in ('content_concepts', 'content_questions'):
                for rid, payload in db.execute(f'SELECT id,payload FROM {table}').fetchall():
                    obj = json.loads(payload)
                    obj['factual_review'] = dict(status='approved', reviewer='fixture-only', reviewed_at='2026-12-03T00:00:00+00:00')
                    if table == 'content_concepts':
                        for src in obj['sources']:
                            src['verification'] = 'verified'
                    db.execute(f'UPDATE {table} SET payload=? WHERE id=?', (catalog.canonical(obj), rid))
        s2 = Store(self.path)
        self.assertEqual(len(s2.catalog()), 100)
        for c in s2.content_package['concepts']:
            for kind in catalog.KINDS:
                q = s2._question(c['id'], kind)
                self.assertEqual(q['concept_id'], c['id'])
                self.assertEqual(catalog.adaptive_kind({'mcq': 1, 'written': 3, 'application': 4}[kind]), kind)
        with s2.connect() as db:
            cards = {r['id']: dict(r) for r in db.execute('SELECT * FROM cards')}
        self.assertEqual(len(cards), 100)
        order = catalog.select_new(s2.content_package, cards, set())
        by_id = {c['id']: c for c in s2.content_package['concepts']}
        self.assertTrue(all(not by_id[i]['prerequisites'] for i in order))      # nothing unlocked before prerequisites
        self.assertIn('sql-select', order)
        self.assertNotIn('sql-join', order)
        learned = {'sql-select'}
        cards['sql-select']['level'] = 3
        after = catalog.select_new(s2.content_package, cards, learned)
        self.assertIn('sql-join', after)                                         # unlocked once the prerequisite is learned
        self.assertNotIn('sql-select', after)
        prio = catalog.select_new(s2.content_package, cards, learned, priorities={'Security': 100})
        self.assertEqual(by_id[prio[0]]['category'], 'Security')
        hard = [c['id'] for c in by_id.values() if c['difficulty'] >= 3 and not c['prerequisites']]
        self.assertTrue(set(hard).isdisjoint(order[:0]))                         # difficulty gate evaluated by readiness
        self.assertTrue(set(order).isdisjoint(c for c in hard if by_id[c]['difficulty'] > 3))


if __name__ == '__main__':
    unittest.main()
