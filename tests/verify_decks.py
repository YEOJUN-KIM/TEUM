"""ST-DECK-01 deck system checks. Synthetic temp DBs only (inside data/, removed afterwards); no AI calls."""
import hashlib
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import testguard  # isolation first
from fastapi.testclient import TestClient
import backup
import decks
import server
import shutil
import store as store_mod
import verify_concept_supply as supply
from store import Store, ROOT, APP, NEW_BATCH_SIZE

_TPL = tempfile.TemporaryDirectory(prefix="verify-decks-tpl-", dir=ROOT / "data")
TEMPLATE = Path(_TPL.name) / "all.sqlite3"  # synthetic: every one of the 109 concepts approved (serving-shaped DB)
supply.approve_all(Store(TEMPLATE))
_s = Store(TEMPLATE)
with _s.connect() as _db:
    AVAIL = {d: len(_s._unseen(_db, d)) for d in ("theory", "practice", "ai")}  # prerequisite-gated real supply


def tearDownModule():
    testguard.assert_real_db_unchanged()
    _TPL.cleanup()


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-decks-", dir=ROOT / "data")
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "t.sqlite3"
        shutil.copy(TEMPLATE, self.db)
        self.store = Store(self.db)

    def sql(self, q, *a, path=None):
        with closing(sqlite3.connect(path or self.db)) as c:
            c.row_factory = sqlite3.Row
            rows = [dict(r) for r in c.execute(q, a)]
            c.commit()
            return rows

    def items(self, bid):
        return [r["concept_id"] for r in self.sql("SELECT concept_id FROM batch_items WHERE batch_id=? ORDER BY pos", bid)]

    def finish(self, deck, store=None):
        store = store or self.store
        s = store.study_state(deck=deck)
        while s["stage"] == "theory":
            s = store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood")
        return s

    def shift_days(self, days):
        real = store_mod.now
        return patch.object(store_mod, "now", lambda: real() + timedelta(days=days))


class Classification(Base):
    def test_exactly_109_concepts_one_deck_each_and_ids_frozen(self):
        pkg = self.store.content_package
        ids = [c["id"] for c in pkg["concepts"]]
        v3 = json.loads((APP / "seeds" / "catalog.v3.json").read_text(encoding="utf-8"))
        self.assertEqual(set(ids), {c["id"] for c in v3["concepts"]})
        self.assertEqual(len(ids), 109)
        mapping = decks.classify(pkg)
        self.assertEqual(set(mapping), set(ids))
        self.assertTrue(set(mapping.values()) <= {"theory", "practice", "ai"})
        counts = {d: list(mapping.values()).count(d) for d in ("theory", "practice", "ai")}
        self.assertEqual(counts, {"theory": 83, "practice": 8, "ai": 18})
        self.assertEqual(sum(counts.values()), 109)
        assigned = json.loads((APP / "seeds" / "decks.v1.json").read_text(encoding="utf-8"))["assignments"]
        self.assertEqual(set(assigned), set(ids))  # every legacy id explicitly classified

    def test_rules(self):
        m = self.store.DECK_OF
        self.assertEqual(m["git-rebase"], "practice")
        self.assertEqual(m["secret-management"], "theory")      # theory+practice -> theory
        self.assertEqual(m["genai-rag"], "ai")
        self.assertEqual(m["overfitting"], "ai")                 # AI-specific -> AI
        self.assertEqual(m["binary-search"], "theory")           # generic theory -> theory

    def test_new_deck_and_concept_override_are_data_driven(self):
        c = {"id": "x", "category": "Tools", "deck": "ai"}
        self.assertEqual(decks.deck_of(c), "ai")
        self.assertEqual(decks.deck_of({"id": "x2", "category": "Zzz"}), "theory")
        self.assertEqual(decks.unclassified({"concepts": [{"id": "x2", "category": "Zzz"}]}), ["x2"])
        names = [d["title"] for d in self.store.deck_list()]
        self.assertEqual(names, ["개발 이론", "개발 실무", "AI 개발"])

    def test_cards_and_catalog_untouched_by_decks(self):
        self.assertEqual(len(self.sql("SELECT * FROM cards")), 109)
        self.assertEqual(self.sql("PRAGMA user_version")[0]["user_version"], store_mod.SCHEMA_VERSION)


class Admission(Base):
    def test_each_deck_gets_its_own_five_single_deck_batch_per_day(self):
        for d in ("theory", "practice", "ai"):
            s = self.store.study_state(deck=d)
            self.assertEqual(s["deck"], d)
            self.assertEqual(s["batch"]["total"], min(5, AVAIL[d]))
            self.assertTrue(all(self.store.DECK_OF[c["id"]] == d for c in s["batch"]["concepts"]))
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 3)
        cards = {c["id"]: c for c in self.store.study_state(deck="ai")["decks"]}
        self.assertEqual(cards["practice"]["remaining_new"], AVAIL["practice"])
        self.assertEqual(cards["ai"]["remaining_new"], AVAIL["ai"])
        self.assertEqual(cards["theory"]["pending_theory"], 5)

    def test_repeated_calls_and_deck_switching_do_not_create_or_change_anything(self):
        a = self.store.study_state(deck="theory")
        snap = {t: self.sql(f"SELECT * FROM {t}") for t in ("batches", "batch_items", "cards", "attempts")}
        for d in ("practice", "theory", "ai", "theory"):
            self.store.study_state(deck=d, create=False)
        b = self.store.study_state(deck="theory")
        self.assertEqual(a["batch"]["id"], b["batch"]["id"])
        for t in ("cards", "attempts"):
            self.assertEqual(snap[t], self.sql(f"SELECT * FROM {t}"))
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)  # create=False created nothing for other decks

    def test_unknown_deck_rejected_without_side_effect(self):
        with self.assertRaises(ValueError):
            self.store.study_state(deck="nope")
        self.assertEqual(self.sql("SELECT id FROM batches"), [])

    def test_unfinished_batch_kept_across_days_without_topup_or_accumulation(self):
        first = self.store.study_state(deck="theory")
        s = self.store.batch_theory(first["batch"]["id"], first["theory"]["concept_id"], "understood")  # 1 of 5 done
        before = self.sql("SELECT * FROM batch_items WHERE batch_id=?", first["batch"]["id"])
        for days in (1, 2, 5):
            with self.shift_days(days):
                s = self.store.study_state(deck="theory")
                self.assertEqual(s["batch"]["id"], first["batch"]["id"])
                self.assertEqual(s["batch"]["total"], 5)
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)
        self.assertEqual(self.sql("SELECT * FROM batch_items WHERE batch_id=?", first["batch"]["id"]), before)

    def test_next_local_date_gives_new_five_only_after_completion(self):
        s = self.finish("theory")
        self.assertEqual(s["stage"], "quiz_gate")
        again = self.store.study_state(deck="theory")
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)  # same day: no second default batch
        self.assertEqual(again["stage"], "quiz_gate")
        with self.shift_days(1):
            nxt = self.store.study_state(deck="theory")
            self.assertEqual(nxt["stage"], "theory")
            self.assertEqual(nxt["batch"]["total"], 5)
            self.assertNotEqual(nxt["batch"]["id"], s["batch"]["id"])
        done = set(self.items(s["batch"]["id"]))
        self.assertTrue(done.isdisjoint(c["id"] for c in nxt["batch"]["concepts"]))

    def test_other_decks_unaffected_by_one_decks_unfinished_theory(self):
        self.store.study_state(deck="theory")
        self.finish("practice")
        with self.shift_days(1):
            self.assertEqual(self.store.study_state(deck="practice")["stage"], "quiz_gate")  # prerequisites keep the rest locked
            self.assertEqual(self.store.study_state(deck="theory")["batch"]["total"], 5)

    def test_extra_batches_repeat_real_remainder_and_stop(self):
        s = self.finish("ai")
        rest = AVAIL["ai"] - 5
        self.assertGreater(rest, 0)
        self.assertEqual((s["batch"]["extra_new"]["available"], s["batch"]["extra_new"]["count"]), (True, rest))
        r = self.store.extra_new_batch(s["batch"]["id"], "ai")
        self.assertTrue(r["created"])
        self.assertEqual((r["stage"], r["batch"]["total"]), ("theory", rest))
        s2 = self.finish("ai")
        self.assertFalse(s2["batch"]["extra_new"]["available"])  # prerequisites (graded) keep the others locked
        r2 = self.store.extra_new_batch(s2["batch"]["id"], "ai")
        self.assertFalse(r2["created"])
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 2)

    def test_extra_requires_completed_deck_batch_and_is_five_repeatable(self):
        s = self.store.study_state(deck="theory")
        r = self.store.extra_new_batch(s["batch"]["id"], "theory")
        self.assertFalse(r["created"])                                    # unfinished theory blocks
        s = self.finish("theory")
        r = self.store.extra_new_batch(s["batch"]["id"], "theory")
        self.assertTrue(r["created"] and r["batch"]["total"] == 5)
        s = self.finish("theory")
        r = self.store.extra_new_batch(s["batch"]["id"], "theory")
        self.assertTrue(r["created"] and r["batch"]["total"] == 5)       # repeatable
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 3)

    def test_retry_and_stale_extra_do_not_duplicate(self):
        s = self.finish("theory")
        bid = s["batch"]["id"]
        first = self.store.extra_new_batch(bid, "theory")
        retry = self.store.extra_new_batch(bid, "theory")
        self.assertTrue(first["created"])
        self.assertFalse(retry["created"])
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 2)

    def test_concurrent_extra_requests_create_exactly_one(self):
        s = self.finish("theory")
        bid = s["batch"]["id"]
        results = []
        stores = [Store(self.db) for _ in range(6)]
        barrier = threading.Barrier(len(stores))

        def go(st):
            barrier.wait()
            try:
                results.append(st.extra_new_batch(bid, "theory")["created"])
            except Exception as e:  # lock timeouts must not duplicate either
                results.append(repr(e))
        ts = [threading.Thread(target=go, args=(st,)) for st in stores]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sum(r is True for r in results), 1, results)
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 2)

    def test_concurrent_default_admission_creates_one_batch_per_deck(self):
        stores = [Store(self.db) for _ in range(6)]
        barrier = threading.Barrier(len(stores))

        def go(st):
            barrier.wait()
            st.study_state(deck="ai")
        ts = [threading.Thread(target=go, args=(st,)) for st in stores]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)

    def test_batch_theory_returns_state_of_the_batchs_own_deck(self):
        s = self.store.study_state(deck="ai")
        r = self.store.batch_theory(s["batch"]["id"], s["theory"]["concept_id"], "understood")
        self.assertEqual(r["deck"], "ai")


class UnifiedQueueAndStats(Base):
    def test_problem_queue_still_unified_across_decks(self):
        for d in ("theory", "practice"):
            self.finish(d)
        p = self.store.problem_state()
        self.assertEqual(p["stage"], "quiz")
        self.assertEqual(p["counts"]["new"] + p["counts"]["overdue"] + p["counts"]["today"], 5 + AVAIL["practice"])
        with self.store.connect() as db:
            kinds = {self.store.DECK_OF[x["concept_id"]] for x in self.store._problem_queue(db)[0]}
        self.assertEqual(kinds, {"theory", "practice"})

    def test_unstarted_deck_never_blocks_problems_or_is_auto_created(self):
        self.finish("theory")                                   # only one deck chosen; practice/ai never opened
        before = self.sql("SELECT id,day FROM batches")
        p = self.store.problem_state()
        self.assertEqual(p["stage"], "quiz")                    # solving is not held by unstarted decks
        self.assertFalse(p["counts"]["theory_incomplete"])
        with self.store.connect() as db:
            self.assertTrue(self.store._unseen(db, "practice"))  # unstarted decks still have unseen theory
        self.assertEqual(self.sql("SELECT id,day FROM batches"), before)  # and nothing was auto-created for them

    def test_unstarted_decks_are_no_obligation_when_nothing_is_due(self):
        d = self.store.problem_state()                          # nothing learned at all, no deck opened
        self.assertEqual((d["stage"], d["done"]), ("done", True))
        self.assertFalse(d["counts"]["theory_incomplete"])
        self.assertTrue(d["extra_allowed"])
        self.assertEqual(self.sql("SELECT id FROM batches"), [])
        self.store.study_state(deck="ai")                       # an opened-but-unfinished deck is an obligation again
        self.assertTrue(self.store.problem_state()["counts"]["theory_incomplete"])

    def test_stats_theory_remaining_counts_every_decks_default_admission(self):
        total = 5 + AVAIL["practice"] + 5
        self.assertEqual(self.store.stats()["theory_remaining_all"], total)
        self.store.study_state(deck="theory")
        self.assertEqual(self.store.stats()["theory_remaining_all"], total)
        self.assertEqual(self.store.stats("practice")["theory_remaining"], AVAIL["practice"])

    def test_dashboard_all_and_deck_filters_are_consistent(self):
        self.finish("practice")
        self.finish("theory")
        allv = self.store.dashboard()
        pr = self.store.dashboard("practice")
        th = self.store.dashboard("theory")
        self.assertEqual(allv["total"], 109)
        self.assertEqual((pr["total"], pr["seen"], th["total"], th["seen"]), (8, AVAIL["practice"], 83, 5))
        by = {d["id"]: d for d in allv["decks"]}
        self.assertEqual((by["practice"]["seen"], by["theory"]["seen"], by["ai"]["seen"]), (AVAIL["practice"], 5, 0))
        self.assertEqual(sum(d["total"] for d in allv["decks"]), 109)
        self.assertEqual(allv["outside_catalog_records"], 0)
        self.assertEqual(pr["outside_catalog_records"], 0)
        with self.assertRaises(ValueError):
            self.store.dashboard("nope")


class LegacyMixed(Base):
    STATES = ["understood", None, "not_understood", "review_easy", None]
    CONCEPTS = ["binary-search", "git-commit", "overfitting", "dns", "genai-rag"]

    def make_mixed(self, states=None, phase="theory", day="2026-12-09"):
        """Fabricate a pre-deck mixed batch (what the old app created) in a DB, then re-open it."""
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO batches(id,day,phase,created) VALUES ('legacy1',?,?,'2026-12-09T01:00:00+00:00')", (day, phase))
            for pos, (cid, th) in enumerate(zip(self.CONCEPTS, states or self.STATES)):
                c.execute("INSERT INTO batch_items(batch_id,pos,concept_id,theory) VALUES ('legacy1',?,?,?)", (pos, cid, th))
            c.commit()

    def test_unfinished_mixed_batch_is_viewed_per_deck_without_rewriting_any_row(self):
        self.make_mixed()
        before = {t: self.sql(f"SELECT * FROM {t}") for t in ("batches", "batch_items", "cards", "attempts")}
        s2 = Store(self.db)
        t = s2.study_state(deck="theory")      # binary-search done; dns (review_easy) is current
        self.assertEqual((t["stage"], t["batch"]["id"], t["batch"]["total"], t["theory"]["concept_id"]), ("theory", "legacy1", 2, "dns"))
        self.assertEqual([c["id"] for c in t["batch"]["concepts"]], ["binary-search", "dns"])
        p = s2.study_state(deck="practice")
        self.assertEqual((p["stage"], p["batch"]["id"], p["batch"]["total"], p["theory"]["concept_id"]), ("theory", "legacy1", 1, "git-commit"))
        a = s2.study_state(deck="ai")
        self.assertEqual((a["batch"]["total"], a["theory"]["concept_id"]), (2, "genai-rag"))
        for t_ in ("batches", "batch_items", "cards", "attempts"):
            self.assertEqual(self.sql(f"SELECT * FROM {t_}"), before[t_] if t_ != "batch_items" else before[t_])
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)  # nothing stacked on the unfinished legacy batch

    def test_decks_progress_independently_inside_a_mixed_batch(self):
        self.make_mixed(day=store_mod.now().astimezone(store_mod.KST).date().isoformat())
        s = Store(self.db)
        r = s.batch_theory("legacy1", "git-commit", "understood")        # practice finishes; ai/theory still pending
        self.assertEqual((r["deck"], r["stage"]), ("practice", "quiz_gate"))
        r = s.batch_theory("legacy1", "dns", "continue")
        self.assertEqual((r["deck"], r["stage"]), ("theory", "quiz_gate"))
        with self.assertRaises(ValueError):                              # not the current concept of its deck
            s.batch_theory("legacy1", "overfitting", "understood")
        r = s.batch_theory("legacy1", "genai-rag", "understood")
        self.assertEqual((r["deck"], r["stage"]), ("ai", "quiz_gate"))
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)

    def test_finished_deck_of_a_mixed_batch_opens_its_own_problem_without_waiting_for_other_decks(self):
        self.make_mixed(day=store_mod.now().astimezone(store_mod.KST).date().isoformat())
        s = Store(self.db)
        r = s.batch_theory("legacy1", "git-commit", "understood")        # practice done; theory/ai still unread
        self.assertEqual((r["stage"], r["batch"]["phase"], r["batch"]["total"]), ("quiz_gate", "theory", 1))
        self.assertNotIn("waiting_decks", r["batch"])
        before = self.sql("SELECT * FROM batch_items ORDER BY pos")
        q = s.problem_state()                                            # eligible: practice item only
        self.assertEqual((q["stage"], q["attempt"]["concept_id"]), ("quiz", "git-commit"))
        self.assertEqual((q["batch"]["total"], q["batch"]["pos"]), (1, 1))
        self.assertEqual(s.batch_start_quiz("legacy1")["stage"], "quiz")  # explicit start no longer needs the other decks
        self.assertEqual(self.sql("SELECT phase FROM batches")[0]["phase"], "theory")  # the other decks can still read
        self.assertEqual([r_["theory"] for r_ in self.sql("SELECT theory FROM batch_items ORDER BY pos")],
                         [r_["theory"] for r_ in before])
        ids = {x["concept_id"] for x in self.sql("SELECT concept_id FROM attempts")}
        self.assertEqual(ids, {"git-commit"})                            # no question of unread concepts
        r = s.batch_theory("legacy1", "dns", "continue")                 # other decks still progress normally
        self.assertEqual((r["deck"], r["stage"]), ("theory", "quiz_gate"))
        r = s.batch_theory("legacy1", "genai-rag", "understood")
        self.assertEqual(r["stage"], "quiz_gate")
        s.problem_state()
        self.assertEqual(self.sql("SELECT phase FROM batches")[0]["phase"], "quiz")     # every deck done: phase flips once
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)

    def test_all_unfinished_mixed_batch_start_quiz_is_still_rejected(self):
        self.make_mixed([None] * 5)
        with self.assertRaises(ValueError):
            Store(self.db).batch_start_quiz("legacy1")

    def test_screenshot_repro_old_mixed_batch_deck_finish_counts_and_continuation(self):
        """User report: practice deck, one old mixed-batch item read -> '이론 1개 모두 확인', top/deck card 'new theory 2'
        (an admission preview the held gate could never serve) and the problem button disabled by other decks."""
        self.make_mixed()                                                 # yesterday-or-earlier mixed batch
        s = Store(self.db)
        pre = s.stats("practice")
        self.assertEqual(pre["theory_remaining"], 1)                      # unfinished theory kept exactly; no top-up
        self.assertEqual(next(d for d in pre["decks"] if d["id"] == "practice")["theory_remaining"], 1)
        r = s.batch_theory("legacy1", "git-commit", "understood")
        st = s.stats("practice")
        # the counter must equal what the deck actually serves next: either an admitted batch of that size or nothing
        if r["stage"] == "theory":
            self.assertEqual((st["theory_remaining"], r["batch"]["total"]), (r["batch"]["total"], st["theory_remaining"]))
            self.assertNotEqual(r["batch"]["id"], "legacy1")
        else:
            self.assertEqual(st["theory_remaining"], 0)
        self.assertEqual(s.problem_state()["attempt"]["concept_id"], "git-commit")   # never held by theory/ai items
        self.assertEqual({r_["concept_id"]: r_["theory"] for r_ in self.sql("SELECT concept_id,theory FROM batch_items WHERE batch_id='legacy1'")},
                         {"binary-search": "understood", "git-commit": "understood", "overfitting": "not_understood",
                          "dns": "review_easy", "genai-rag": None})   # other decks' progress untouched
        self.assertEqual(len(self.sql("SELECT * FROM batch_items WHERE batch_id='legacy1'")), 5)  # legacy rows never split/rewritten

    def test_counters_equal_what_each_deck_serves_and_never_add_admission_to_pending(self):
        self.make_mixed()
        s = Store(self.db)
        st = s.stats()
        by = {d["id"]: d["theory_remaining"] for d in st["decks"]}
        self.assertEqual(by, {"theory": 1, "practice": 1, "ai": 1})      # pending only, no admission stacked on top
        self.assertEqual(st["theory_remaining_all"], 3)
        for deck, n in by.items():
            b = s.study_state(deck=deck)["batch"]
            self.assertEqual(b["total"] - b["theory_done"], n)

    def test_old_mixed_batch_finished_deck_continues_into_its_own_next_batch_or_zero(self):
        self.make_mixed()
        s = Store(self.db)
        r = s.batch_theory("legacy1", "git-commit", "understood")
        # nothing else pending for practice: today's default batch of the deck (or zero) follows, never the other decks' items
        if r["stage"] == "theory":
            self.assertTrue(all(store_mod.deck_system.deck_of(s.BY_ID[c["id"]]) == "practice" for c in r["batch"]["concepts"]))
        self.assertEqual(s.stats("practice")["theory_remaining"], r["batch"]["total"] if r["stage"] == "theory" else 0)
        # other decks keep their own unfinished legacy theory untouched
        self.assertEqual(s.study_state(deck="theory")["batch"]["id"], "legacy1")
        self.assertEqual(s.study_state(deck="ai")["batch"]["id"], "legacy1")

    def test_backup_roundtrip_keeps_mixed_batch_rows_after_deck_completion(self):
        self.make_mixed()
        s = Store(self.db)
        s.batch_theory("legacy1", "git-commit", "understood")
        s.problem_state()
        blob, *_ = backup.build(s, "zip", "full")
        import portable
        path = Path(self.temp.name) / "fresh.sqlite3"
        shutil.copy(TEMPLATE, path)
        fresh = Store(path)
        p = backup.preview(fresh, blob)
        backup.apply(fresh, p["preview_id"], "restore", confirm=True)
        self.assertEqual(portable.snapshot(fresh, "full"), portable.snapshot(s, "full"))

    def test_deck_today_counter_sums_extra_batches_of_the_day(self):
        s = self.store
        self.finish("ai")
        st = s.study_state(deck="ai")
        s.extra_new_batch(st["batch"]["id"], "ai")
        a = s.stats("ai")
        self.assertEqual(a["daily_theory_total_deck"], a["daily_theory_done_deck"] + (a["daily_theory_total_deck"] - 5))
        self.assertEqual(a["daily_theory_done_deck"], 5)
        self.assertGreater(a["daily_theory_total_deck"], 5)
        self.assertEqual(a["daily_theory_total_all"], a["daily_theory_total_deck"])

    def test_stats_today_counters_follow_the_selected_scope(self):
        self.make_mixed(day=store_mod.now().astimezone(store_mod.KST).date().isoformat())
        s = Store(self.db)
        s.batch_theory("legacy1", "git-commit", "understood")
        a, p = s.stats(), s.stats("practice")
        self.assertEqual((a["daily_theory_done_all"], a["daily_theory_total_all"]), (3, 5))  # distinct concepts, no double count
        self.assertEqual((p["daily_theory_done"], p["daily_theory_total"]), (1, 1))
        self.assertEqual((p["daily_theory_done_deck"], p["daily_theory_total_deck"]), (1, 1))
        self.assertEqual(p["remaining_catalog_deck"], AVAIL["practice"] - 1)  # git-commit was just confirmed
        self.assertLess(p["remaining_catalog_deck"], p["remaining_catalog"])

    def test_finished_mixed_batch_is_untouched_and_counts_for_each_deck_it_holds(self):
        self.make_mixed(["understood"] * 5, phase="quiz", day=store_mod.now().astimezone(store_mod.KST).date().isoformat())
        before = self.sql("SELECT * FROM batch_items")
        s = Store(self.db)
        self.assertEqual(self.sql("SELECT * FROM batch_items"), before)
        for d in ("theory", "practice", "ai"):
            self.assertEqual(s.study_state(deck=d)["stage"], "quiz_gate")   # that day's admission already happened
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 1)

    def test_attempts_notes_and_theory_views_survive(self):
        self.make_mixed([None] * 5)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO tutor_notes(id,concept_id,question,answer,created) VALUES ('n1','dns','q','a','2026-12-09T00:00:00+00:00')")
            c.execute("INSERT INTO theory_views(id,concept_id,attempt_id,started) VALUES ('v1','dns',NULL,'2026-12-09T00:00:00+00:00')")
            c.commit()
        s = Store(self.db)
        s.study_state(deck="theory")
        self.assertEqual((len(self.sql("SELECT * FROM tutor_notes")), len(self.sql("SELECT * FROM theory_views"))), (1, 1))


class BackupRoundTrip(Base):
    def clone(self, name):
        path = Path(self.temp.name) / f"{name}.sqlite3"
        shutil.copy(TEMPLATE, path)  # same approved content, empty learner state
        return Store(path)

    def snap(self, store):
        import portable
        return portable.snapshot(store, "full")

    def test_full_archive_roundtrip_with_deck_batches_and_no_schema_change(self):
        for d in ("theory", "practice", "ai"):
            self.finish(d)
        self.store.extra_new_batch(self.store.study_state(deck="ai")["batch"]["id"], "ai")  # the one remaining ai concept
        blob, name, ctype = backup.build(self.store, "zip", "full")
        manifest, data = backup.parse_archive(blob)
        self.assertEqual(manifest["schema_version"], store_mod.SCHEMA_VERSION)
        batch_rows = data["portable_extension"]["tables"]["batches"]
        self.assertTrue(batch_rows and all("deck" not in r for r in batch_rows))
        fresh = self.clone("fresh")
        p = backup.preview(fresh, blob)
        backup.apply(fresh, p["preview_id"], "restore", confirm=True)
        self.assertEqual(self.snap(fresh), self.snap(self.store))
        for d in ("theory", "practice", "ai"):  # decks continue exactly where they were
            a, b = self.store.study_state(deck=d, create=False), fresh.study_state(deck=d, create=False)
            self.assertEqual((a["stage"], a["batch"]["id"]), (b["stage"], b["batch"]["id"]))
        # re-import of the same archive (merge, keep_local) is a no-op
        before = self.snap(fresh)
        p = backup.preview(fresh, blob)
        backup.apply(fresh, p["preview_id"], "merge")
        self.assertEqual(self.snap(fresh), before)

    def test_legacy_mixed_archive_imports_views_per_deck_and_reimport_is_stable(self):
        old = self.clone("old")
        with closing(sqlite3.connect(old.path)) as c:
            c.execute("INSERT INTO batches(id,day,phase,created) VALUES ('lg','2026-12-01','theory','2026-12-01T00:00:00+00:00')")
            for pos, cid in enumerate(["dns", "git-commit", "genai-rag"]):
                c.execute("INSERT INTO batch_items(batch_id,pos,concept_id) VALUES ('lg',?,?)", (pos, cid))
            c.commit()
        blob, *_ = backup.build(old, "zip", "full")
        fresh = self.clone("fresh2")
        p = backup.preview(fresh, blob)
        backup.apply(fresh, p["preview_id"], "restore", confirm=True)
        s = fresh.study_state(deck="practice")
        self.assertEqual((s["stage"], s["batch"]["id"], s["theory"]["concept_id"]), ("theory", "lg", "git-commit"))
        before = self.snap(fresh)
        for _ in range(2):  # re-import is a stable no-op (legacy rows were never rewritten)
            p = backup.preview(fresh, blob)
            backup.apply(fresh, p["preview_id"], "merge")
            self.assertEqual(self.snap(fresh), before)
        self.assertEqual(len(self.sql("SELECT id FROM batches", path=fresh.path)), 1)

    def test_legacy_v1_archive_without_batches_still_imports(self):
        for d in ("theory",):
            self.finish(d)
        blob, *_ = backup.build(self.store, "zip")          # legacy-format archive: attempts/cards only, no batch state
        fresh = Store(Path(self.temp.name) / "fresh3.sqlite3")
        p = backup.preview(fresh, blob)
        backup.apply(fresh, p["preview_id"], "restore", confirm=True)
        self.assertEqual(fresh.study_state(deck="theory")["deck"], "theory")

    def test_failed_import_leaves_deck_state_unchanged(self):
        self.finish("theory")
        before = self.snap(self.store)
        blob, *_ = backup.build(self.store, "zip", "full")
        bad = bytearray(blob)
        bad[len(bad) // 2] ^= 0xFF
        with self.assertRaises(Exception):
            backup.preview(self.store, bytes(bad))
        self.assertEqual(self.snap(self.store), before)


class HttpAndUi(Base):
    def setUp(self):
        super().setUp()
        self.client = TestClient(server.app)
        self.patch = patch.object(server, "store", self.store)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_study_api_deck_param_and_cards(self):
        r = self.client.post("/api/study", json={"deck": "practice"}).json()
        self.assertEqual((r["deck"], r["batch"]["total"]), ("practice", AVAIL["practice"]))
        self.assertEqual([d["id"] for d in r["decks"]], ["theory", "practice", "ai"])
        self.assertEqual({d["id"]: d["remaining_new"] for d in r["decks"]}["practice"], AVAIL["practice"])
        legacy = self.client.post("/api/study", json={}).json()  # old clients: default deck, still valid
        self.assertEqual(legacy["deck"], "theory")
        bad = self.client.post("/api/study", json={"deck": "zzz"})
        self.assertGreaterEqual(bad.status_code, 400)
        self.assertEqual(len(self.sql("SELECT id FROM batches")), 2)

    def test_extra_and_dashboard_api(self):
        s = self.client.post("/api/study", json={"deck": "practice"}).json()
        for _ in range(AVAIL["practice"]):
            s = self.client.post("/api/batch/theory", json={"batch_id": s["batch"]["id"], "concept_id": s["theory"]["concept_id"], "action": "understood"}).json()
        self.assertEqual(s["stage"], "quiz_gate")
        r = self.client.post("/api/batch/extra", json={"after_batch_id": s["batch"]["id"], "deck": "practice"}).json()
        self.assertFalse(r["created"])  # prerequisite-locked: nothing to add, no duplicate batch
        d = self.client.get("/api/dashboard", params={"deck": "practice"}).json()
        self.assertEqual((d["total"], d["seen"], d["deck"]), (8, AVAIL["practice"], "practice"))
        self.assertEqual(self.client.get("/api/dashboard").json()["total"], 109)

    def test_ui_assets_wire_decks_and_keep_seven_menus(self):
        html = (APP / "static" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("<button data-view="), 7)
        self.assertIn('id="decks"', html)
        js = (APP / "static" / "learn.js").read_text(encoding="utf-8") + (APP / "static" / "app.js").read_text(encoding="utf-8")
        for needle in ("deck-card", "localStorage.getItem('study.deck')", "theory_remaining", "deck-back", "dash-tab", "deckPicked"):
            self.assertIn(needle, js)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_stats_decks_are_read_only_current_bundle_counts(self):
        before = self.sql("SELECT count(*) FROM batches")
        st = self.client.get("/api/stats").json()
        self.assertEqual(self.sql("SELECT count(*) FROM batches"), before)  # chooser data creates nothing
        self.assertEqual([d["id"] for d in st["decks"]], [d["id"] for d in self.store.deck_list()])
        for d in st["decks"]:
            self.assertLessEqual(d["theory_remaining"], 5)  # current bundle, never the catalog backlog
            self.assertEqual(self.client.get("/api/stats", params={"deck": d["id"]}).json()["theory_remaining"], d["theory_remaining"])


if __name__ == "__main__":
    unittest.main()
