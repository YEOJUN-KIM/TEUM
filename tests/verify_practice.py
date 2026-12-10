"""ST-PRACTICE-FINAL: 19 new practice-deck concepts (candidate package). Synthetic temp DBs only; no AI calls, no real DB.

The candidate (`app/seeds/review/catalog.practice.v1.candidate.json`) is additive and pending. Frozen catalog.v3 is never
edited. These checks import it into a synthetic DB, approve it with a synthetic reviewer (never a real approval), and check
decks, first-learning supply, prerequisite gating, the study/question flow and backup compatibility."""
import hashlib
import json
import re
import shutil
import sqlite3
import statistics
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import testguard  # isolation first
import backup
import catalog
import decks
import intent as question_intent
import seedreview
import store as store_mod
import verify_concept_supply as supply
from store import Store, ROOT, APP

CANDIDATE = APP / "seeds" / "review" / "catalog.practice.v1.candidate.json"
V3 = APP / "seeds" / "catalog.v3.json"
NEW_IDS = ["git-hosting", "pull-request", "code-review", "docker-container", "docker-compose", "wsl", "virtual-environment",
           "dependency-management", "environment-variables", "deploy-environments", "on-prem-cloud", "build-artifact",
           "cd-deployment", "deploy-rollback", "hotfix", "issue-tracker", "agile-scrum", "legacy-tech-debt", "poc-mvp"]
DUPLICATES = {"git-branch", "git-merge", "git-rebase", "git-conflict"}  # excluded: already exist
_TMP = tempfile.TemporaryDirectory(prefix="verify-practice-", dir=ROOT / "data")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def norm(text):
    return re.sub(r"\s+", "", text).lower()


def tearDownModule():
    testguard.assert_real_db_unchanged()
    _TMP.cleanup()


class Package(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v3, cls.pkg = load(V3), load(CANDIDATE)
        cls.byq = {}
        for q in cls.pkg["questions"]:
            cls.byq.setdefault(q["concept_id"], {})[q["kind"]] = q

    def test_schema_and_frozen_baseline(self):
        catalog.validate(self.pkg, self.v3)
        # catalog.v3 is untouched: same fingerprint the reviewed MCQ patch is pinned to.
        basis = load(APP / "seeds" / "review" / "mcq-quality.v1.json")["basis"]["sha256"]
        self.assertEqual(seedreview.digest(self.v3), basis)
        self.assertEqual((len(self.v3["concepts"]), len(self.v3["questions"])), (109, 327))
        self.assertEqual([c["id"] for c in self.pkg["concepts"]], NEW_IDS)
        self.assertEqual(len(self.pkg["questions"]), 57)
        self.assertFalse(set(NEW_IDS) & {c["id"] for c in self.v3["concepts"]})
        self.assertFalse({q["id"] for q in self.pkg["questions"]} & {q["id"] for q in self.v3["questions"]})
        self.assertFalse(DUPLICATES & set(NEW_IDS))

    def test_all_pending_original_with_no_false_receipts(self):
        for c in self.pkg["concepts"]:
            self.assertEqual(c["factual_review"], {"status": "pending", "reviewer": None, "reviewed_at": None})
            self.assertEqual(c["category"], "Tools")
            self.assertNotIn("provenance", c)
            for s in c["sources"]:
                self.assertEqual(s["verification"], "pending")  # no source was checked by this change
        for q in self.pkg["questions"]:
            self.assertEqual(q["factual_review"], {"status": "pending", "reviewer": None, "reviewed_at": None})

    def test_each_concept_has_theory_example_interview_and_three_question_forms(self):
        for c in self.pkg["concepts"]:
            cid = c["id"]
            self.assertEqual({k: bool(v.strip()) for k, v in c["theory"].items()},
                             {k: True for k in ("summary", "purpose", "usage", "example", "caution", "easy")})
            self.assertTrue(c["presentation"]["interview_answer"].strip())
            self.assertEqual(set(self.byq[cid]), {"mcq", "written", "application"})
            self.assertEqual(self.byq[cid]["mcq"]["id"], f"{cid}:mcq:v1")
            self.assertTrue(set(c["prerequisites"]) <= set(NEW_IDS) | {"git-commit", "git-merge", "git-branch", "ci-basics"})

    def test_mcq_quality_no_length_cue_duplicate_or_multi_answer(self):
        mcqs = [q for q in self.pkg["questions"] if q["kind"] == "mcq"]
        ratios, strict, positions = [], 0, set()
        for q in mcqs:
            opts = q["options"]
            self.assertEqual(len(opts), 4)
            self.assertEqual(len({norm(o) for o in opts}), 4)
            lens = [len(o) for o in opts]
            ratios.append(lens[q["correct"]] / statistics.mean(l for i, l in enumerate(lens) if i != q["correct"]))
            strict += lens[q["correct"]] == max(lens) and lens.count(max(lens)) == 1
            self.assertLessEqual(max(lens) / min(lens), 1.5, q["id"])
            self.assertGreaterEqual(len(q["explanation"]), 55)
            positions.add(q["correct"])
            self.assertNotIn(q["options"][q["correct"]], " ".join(o for i, o in enumerate(opts) if i != q["correct"]))
        self.assertTrue(0.9 <= statistics.mean(ratios) <= 1.15, statistics.mean(ratios))
        self.assertLessEqual(strict, 8, "the correct answer must not be the longest option in most items")
        self.assertEqual(positions, {0, 1, 2, 3})

    def test_no_duplicate_prompts_or_titles_with_existing_content(self):
        old = {norm(q["prompt"]) for q in self.v3["questions"]}
        new = [norm(q["prompt"]) for q in self.pkg["questions"]]
        self.assertEqual(len(set(new)), len(new))
        self.assertFalse(old & set(new))
        titles = {c["lesson"]["title"] for c in self.v3["concepts"]}
        self.assertFalse(titles & {c["lesson"]["title"] for c in self.pkg["concepts"]})
        self.assertFalse({"Git Branch", "Git Merge", "Git Rebase", "Git Conflict"} & {c["meta"]["en"] for c in self.pkg["concepts"]})

    def test_intent_data_classifies_every_new_mcq_as_concept_form(self):
        doc = question_intent.load()
        for c in self.pkg["concepts"]:
            qs = self.byq[c["id"]]
            self.assertEqual(question_intent.intent_of(qs["mcq"], doc), "concept")
            self.assertEqual(question_intent.intent_of(qs["written"], doc), "understanding")
            self.assertEqual(question_intent.intent_of(qs["application"], doc), "practical")
        # the existing 109 classifications are unchanged
        self.assertEqual(set(doc["mcq_by_concept"]), {c["id"] for c in self.v3["concepts"]})

    def test_decks_classify_all_new_as_practice_and_legacy_counts_unchanged(self):
        m = decks.classify(self.pkg)
        self.assertEqual(set(m.values()), {"practice"})
        legacy = decks.classify(self.v3)
        self.assertEqual({d: list(legacy.values()).count(d) for d in ("theory", "practice", "ai")},
                         {"theory": 83, "practice": 8, "ai": 18})


class Imported(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkg = load(CANDIDATE)
        cls.fresh = Path(_TMP.name) / "fresh.sqlite3"
        Store(cls.fresh)
        cls.base109 = Path(_TMP.name) / "base109.sqlite3"  # live-shaped install before the extension: all 109 approved/legacy
        shutil.copy(cls.fresh, cls.base109)
        supply.approve_all(Store(cls.base109))
        cls.pending = Path(_TMP.name) / "pending.sqlite3"
        shutil.copy(cls.base109, cls.pending)
        cls.before = {r[0]: r[1] for r in cls._rows(cls.pending, "SELECT id,payload FROM content_concepts")}
        cls.imported = Store(cls.pending).import_content(cls.pkg)
        cls.all = Path(_TMP.name) / "all.sqlite3"
        shutil.copy(cls.pending, cls.all)
        s = Store(cls.all)
        for cid in cls.pkg and [c["id"] for c in cls.pkg["concepts"]]:  # synthetic approval, dependency order (authoring order)
            pv = seedreview.preview(s, cid)
            seedreview.activate(s, cid, pv["sha256"], "synthetic reviewer", supply.REVIEW_EVIDENCE, {},
                                {q["id"]: supply.REVIEW_EVIDENCE for q in pv["questions"]}, True)

    @staticmethod
    def _rows(path, q, *a):
        with sqlite3.connect(path) as c:
            return c.execute(q, a).fetchall()

    def setUp(self):
        self.addCleanup(supply.os.environ.__setitem__, "STUDY_INTENT_GAP_POLICY", "serve_existing")
        supply.os.environ.pop("STUDY_INTENT_GAP_POLICY", None)  # default 'hold' policy

    def test_import_is_additive_and_inert(self):
        self.assertTrue(self.imported)
        after = {r[0]: r[1] for r in self._rows(self.pending, "SELECT id,payload FROM content_concepts")}
        self.assertEqual(len(after), 128)
        self.assertEqual(self._rows(self.pending, "SELECT COUNT(*) FROM attempts")[0][0], 0)
        self.assertTrue(all(after[k] == v for k, v in self.before.items()))  # the 109 are byte-identical
        s = Store(self.pending)
        self.assertEqual(len(s.content_package["concepts"]), 128)
        active = {c["id"] for c in s.content_package["concepts"] if catalog.is_active(c)}
        self.assertEqual(len(active), 109)  # nothing new is active/served
        self.assertFalse(set(NEW_IDS) & active)
        self.assertFalse(set(NEW_IDS) & set(s.BY_ID))
        self.assertEqual(self._rows(self.pending, f"SELECT COUNT(*) FROM cards WHERE id IN ({','.join('?' * 19)})", *NEW_IDS)[0][0], 0)
        self.assertEqual(self._rows(self.pending, "SELECT COUNT(*) FROM content_questions")[0][0],
                         self._rows(self.base109, "SELECT COUNT(*) FROM content_questions")[0][0] + 57)
        again = Store(self.pending).import_content(self.pkg)  # idempotent
        self.assertFalse(again)

    def test_reimport_with_other_bytes_is_rejected(self):
        changed = json.loads(json.dumps(self.pkg))
        changed["concepts"][0]["theory"]["summary"] += " 변경"
        with self.assertRaises(ValueError):
            Store(self.pending).import_content(changed)

    def test_decks_after_approval(self):
        s = Store(self.all)
        self.assertEqual({s.DECK_OF[i] for i in NEW_IDS}, {"practice"})
        counts = {d: list(s.DECK_OF.values()).count(d) for d in ("theory", "practice", "ai")}
        self.assertEqual(counts, {"theory": 83, "practice": 27, "ai": 18})
        self.assertEqual([d["id"] for d in s.deck_list()], ["theory", "practice", "ai"])

    def test_every_new_concept_approved_with_synthetic_receipts_only(self):
        s = Store(self.all)
        self.assertEqual(set(NEW_IDS) - set(s.BY_ID), set())
        rows = self._rows(self.all, "SELECT receipt FROM seed_reviews")
        self.assertTrue(rows and all("synthetic reviewer" in r[0] for r in rows))

    def test_first_learning_supply_covers_all_three_intents(self):
        s = Store(self.all)
        with s.connect() as db:
            for cid in NEW_IDS:
                sup = s._supply(cid)
                self.assertEqual(set(sup), {"concept", "understanding", "practical"}, cid)
                self.assertFalse(s._first_learning_blocked(cid, 0), cid)
                card = dict(db.execute("SELECT * FROM cards WHERE id=?", (cid,)).fetchone())
                pick = s._pick(db, card)
                self.assertEqual((pick["intent"], pick["question"]["kind"], pick["fallback"]), ("concept", "mcq", None), cid)
                self.assertEqual(pick["question"]["id"], f"{cid}:mcq:v2")  # approval mints the reviewed revision
            waiting = {r["concept_id"] for r in s.intent_report() if r["waiting_for_concept_question"]}
            self.assertFalse(waiting & set(NEW_IDS))
        # every tier draws only from intents that have supply, and across the new concepts all three occur at 'high'
        seen = {question_intent.choose_intent("high", {"concept", "understanding", "practical"}, f"{cid}|{n}|") for cid in NEW_IDS for n in range(5)}
        self.assertEqual(seen, {"concept", "understanding", "practical"})

    def test_lesson_default_mcq_stays_main_lineage_and_options_shuffle_snapshot(self):
        s = Store(self.all)
        for cid in NEW_IDS:
            q = s._question(cid, "mcq")
            self.assertEqual(q["id"], f"{cid}:mcq:v2")
        a = s.next_question(True, "wsl", "mcq")
        with s.connect() as db:
            v = json.loads(db.execute("SELECT variant FROM attempts WHERE id=?", (a["id"],)).fetchone()[0])
        self.assertEqual(sorted(v["options"]), sorted(s.questions["wsl:mcq:v2"]["options"]))
        self.assertNotIn("correct", a)  # public attempt never exposes the key

    def _correct(self, s, attempt_id):
        with s.connect() as db:
            return json.loads(db.execute("SELECT variant FROM attempts WHERE id=?", (attempt_id,)).fetchone()[0])["correct"]

    def test_study_flow_serves_every_new_concept_in_prerequisite_order(self):
        path = Path(_TMP.name) / "flow.sqlite3"
        shutil.copy(self.all, path)
        s = Store(path)
        prereq = {c["id"]: c["prerequisites"] for c in s.content_package["concepts"]}
        learned_at = {}
        served = []
        for day in range(0, 14):
            with patch.object(store_mod, "now", lambda d=day, real=store_mod.now: real() + timedelta(days=d)):
                st = s.study_state(deck="practice")
                while st["stage"] == "theory":
                    cid = st["theory"]["concept_id"]
                    for pre in prereq[cid]:
                        self.assertIn(pre, learned_at, f"{cid} was offered before prerequisite {pre}")
                    served.append(cid)
                    st = s.batch_theory(st["batch"]["id"], cid, "understood")
                for cid in [c for c in served if c not in learned_at]:
                    a = s.next_question(True, cid)
                    self.assertEqual(a["kind"], "mcq")  # first learning is concept-form only
                    out = s.answer(a["id"], self._correct(s, a["id"]))
                    self.assertEqual(out["level"], 3)
                    learned_at[cid] = day
            if set(NEW_IDS) <= set(served):
                break
        self.assertTrue(set(NEW_IDS) <= set(served), sorted(set(NEW_IDS) - set(served)))
        self.assertTrue(all(served.index(a) < served.index(b) for a, b in
                            [("git-hosting", "pull-request"), ("pull-request", "code-review"), ("docker-container", "docker-compose"),
                             ("virtual-environment", "dependency-management"), ("environment-variables", "deploy-environments"),
                             ("cd-deployment", "deploy-rollback"), ("deploy-rollback", "hotfix")]))
        # unified problem queue and written/application kinds work for a learned new concept
        w = s.next_question(True, "pull-request", "written")
        self.assertEqual(w["kind"], "written")
        ap = s.next_question(True, "hotfix", "application")
        self.assertEqual(ap["kind"], "application")

    def test_backup_roundtrip_full_and_content_scopes_keep_new_concepts(self):
        s = Store(self.all)
        for scope in ("content", "full"):
            blob = backup.build(s, "json", scope)[0]
            target = Path(_TMP.name) / f"restore-{scope}.sqlite3"
            shutil.copy(self.base109, target)  # an install that only has the 109 (approved) concepts
            t = Store(target)
            p = backup.preview(t, blob)
            backup.apply(t, p["preview_id"], "merge" if scope == "content" else "restore", "keep_local", confirm=scope != "content")
            t2 = Store(target)
            self.assertEqual(len(t2.content_package["concepts"]), 128, scope)
            self.assertTrue(set(NEW_IDS) <= set(t2.BY_ID), scope)
            self.assertEqual({t2.DECK_OF[i] for i in NEW_IDS}, {"practice"})
        # legacy (unscoped) archive from before the extension restores into an extended install without losing new content
        old_blob = backup.build(Store(self.base109), "json", "full")[0]
        t = Store(Path(_TMP.name) / "restore-full.sqlite3")
        p = backup.preview(t, old_blob)
        backup.apply(t, p["preview_id"], "merge", "keep_local")
        self.assertTrue(set(NEW_IDS) <= set(Store(t.path).BY_ID))

    def test_existing_catalog_and_real_seed_pointer_unchanged(self):
        self.assertEqual(catalog.SEED.name, "catalog.v3.json")
        self.assertEqual(len(catalog.load_seed()["concepts"]), 109)


if __name__ == "__main__":
    unittest.main()
