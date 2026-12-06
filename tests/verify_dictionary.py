"""ST-06 searchable dictionary checks. Pure content + HTTP via TestClient; never opens data/study.sqlite3."""
import unittest

import testguard  # isolation first
from fastapi.testclient import TestClient
import dictionary
from content import LESSONS, THEORY

def tearDownModule():
    testguard.assert_real_db_unchanged()

def synthetic(n, categories=("A", "B")):
    """n synthetic entries with distinct dates for pagination/recency tests."""
    lessons = [dict(id=f"e{i:03d}", title=f"용어{i:03d}", category=categories[i % len(categories)], note=f"노트{i}") for i in range(n)]
    theory = {l["id"]: dict(summary=f"요약{l['id']}", purpose="p", usage="u", example="e", caution="c") for l in lessons}
    meta = {l["id"]: dict(en=f"Term{i:03d}", abbr=[f"T{i}"], aliases=[], added=f"2026-01-{1 + i // 10:02d}") for i, l in enumerate(lessons)}
    return lessons, theory, meta

class Dictionary(unittest.TestCase):
    def test_entries_reuse_theory_content(self):
        self.assertEqual({e["id"] for e in dictionary.ENTRIES}, {l["id"] for l in LESSONS})
        for e in dictionary.ENTRIES:
            self.assertEqual(e["summary"], THEORY[e["id"]]["summary"])
            d = dictionary.detail(e["id"])
            for k in ("purpose", "usage", "example", "caution"):
                self.assertEqual(d[k], THEORY[e["id"]][k])
        with self.assertRaises(ValueError): dictionary.detail("nope")

    def test_default_is_recent_10_without_paging(self):
        ents = dictionary.build_entries(*synthetic(45))
        r = dictionary.search(entries=ents)
        self.assertEqual((r["mode"], len(r["items"]), r["pages"], r["total"]), ("recent", 10, 1, 10))
        self.assertEqual(r["items"][0]["id"], "e044")  # newest first
        self.assertEqual(dictionary.search(entries=ents, page=3)["page"], 1)  # no paging in recent mode
        self.assertEqual(len(dictionary.search().get("items")), 10)  # real content (20 concepts) is capped at the recent limit

    def test_category_tabs_and_pagination_20(self):
        ents = dictionary.build_entries(*synthetic(100))
        r = dictionary.search("A", entries=ents)
        self.assertEqual((r["mode"], r["total"], r["pages"], len(r["items"])), ("category", 50, 3, 20))
        self.assertTrue(all(i["category"] == "A" for i in r["items"]))
        last = dictionary.search("A", page=3, entries=ents)
        self.assertEqual(len(last["items"]), 10)
        ids = [i["id"] for p in (1, 2, 3) for i in dictionary.search("A", page=p, entries=ents)["items"]]
        self.assertEqual(len(ids), len(set(ids)))  # no overlap between pages
        self.assertEqual(dictionary.search("A", page=99, entries=ents)["page"], 3)  # clamped
        self.assertEqual([c["name"] for c in r["categories"]], ["A", "B"])
        with self.assertRaises(ValueError): dictionary.search("Z", entries=ents)

    def test_search_korean_english_abbreviation(self):
        def ids(q, **kw): return [i["id"] for i in dictionary.search(q=q, **kw)["items"]]
        self.assertEqual(ids("트랜잭션"), ["transaction"])      # Korean
        self.assertEqual(ids("Transaction"), ["transaction"])    # English
        self.assertEqual(ids("idempotency"), ["http"])           # English alias, case-insensitive
        self.assertEqual(ids("멱등"), ["http"])
        self.assertEqual(ids("ACID"), ["transaction"])           # abbreviation
        self.assertEqual(ids("acid"), ["transaction"])
        self.assertEqual(ids("idx"), ["index"])
        self.assertEqual(ids("usestate"), ["react-state"])
        self.assertEqual(ids("데이터 누수"), ["data-leakage"])
        self.assertEqual(ids("b-tree"), ["index"])
        self.assertEqual(ids("  TRANSACTION  "), ["transaction"])
        self.assertEqual(ids("zzzz없음"), [])
        self.assertEqual(sorted(ids("Database", category="Database")), ["index", "n-plus-one", "normalization", "transaction"])
        self.assertEqual(ids("트랜잭션", category="API"), [])    # query is filtered by category too

    def test_ranking_exact_before_substring(self):
        lessons, theory, meta = synthetic(3)
        meta["e000"]["abbr"] = ["XYZ"]; meta["e001"]["aliases"] = ["abxyzcd"]; meta["e002"]["aliases"] = ["xyzabc"]
        r = dictionary.search(q="xyz", entries=dictionary.build_entries(lessons, theory, meta))
        self.assertEqual([i["id"] for i in r["items"]], ["e000", "e002", "e001"])  # exact, prefix, substring

    def test_validation(self):
        for bad in ({"q": "가" * 101}, {"page": 0}, {"page": True}, {"q": "!!!"}):
            with self.assertRaises(ValueError, msg=bad): dictionary.search(**bad)
        self.assertEqual(dictionary.search(q="")["mode"], "recent")

class DictionaryHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.server = server
        cls.c = TestClient(server.app, base_url="http://127.0.0.1")

    def test_import_and_dictionary_never_initialize_learner_store(self):
        self.assertIsNone(self.server.store._inst)
        self.assertEqual(self.c.get("/api/dictionary").status_code, 200)
        self.assertEqual(self.c.get("/api/dictionary/http").status_code, 200)
        self.assertIsNone(self.server.store._inst)  # content-only read; no migration or card seeding

    def test_endpoints(self):
        r = self.c.get("/api/dictionary").json()
        self.assertEqual((r["mode"], r["page_size"]), ("recent", 20))
        self.assertNotIn("purpose", r["items"][0])  # list is lightweight; detail is lazy
        r = self.c.get("/api/dictionary", params={"q": "트랜잭션"}).json()
        self.assertEqual([i["id"] for i in r["items"]], ["transaction"])
        d = self.c.get("/api/dictionary/transaction").json()
        self.assertTrue(all(d[k] for k in ("purpose", "usage", "example", "caution", "note")))
        self.assertEqual(self.c.get("/api/dictionary", params={"category": "Nope"}).status_code, 409)
        self.assertEqual(self.c.get("/api/dictionary", params={"page": 0}).status_code, 422)
        self.assertEqual(self.c.get("/api/dictionary", params={"q": "x" * 101}).status_code, 422)
        self.assertEqual(self.c.get("/api/dictionary/nope").status_code, 409)
        self.assertEqual(self.c.get("/api/dictionary", params={"q": "<script>"}).json()["items"], [])

    def test_no_ai_or_network(self):
        src = (testguard.APP / "dictionary.py").read_text(encoding="utf-8")
        for word in ("httpx", "requests", "openai", "anthropic", "urllib", "socket"):
            self.assertNotIn(word, src)

class DictionaryBrowse(unittest.TestCase):
    def ents(self, n=45):
        return dictionary.build_entries(*synthetic(n))

    def test_sort_browses_all_with_10_per_page_no_duplicates(self):
        for sort in ("name", "date"):
            seen = []
            first = dictionary.search(entries=self.ents(), sort=sort, page_size=10)
            self.assertEqual((first["mode"], first["total"], first["pages"]), ("all", 45, 5))
            for pg in range(1, 6):
                seen += [i["id"] for i in dictionary.search(entries=self.ents(), sort=sort, page=pg, page_size=10)["items"]]
            self.assertEqual(sorted(seen), sorted(e["id"] for e in self.ents()))
            self.assertEqual(len(seen), len(set(seen)))
            self.assertEqual(dictionary.search(entries=self.ents(), sort=sort, page=99, page_size=10)["page"], 5)

    def test_date_sort_latest_first_undated_last_ties_stable(self):
        lessons, theory, meta = synthetic(6)
        meta["e000"].pop("added"); meta["e001"]["added"] = "bad"; meta["e002"]["added"] = "2026-05-01"
        meta["e003"]["added"] = "2026-05-01"; meta["e004"]["added"] = "2026-06-01"; meta["e005"]["added"] = "2026-01-01"
        ents = dictionary.build_entries(lessons, theory, meta)
        ids = [i["id"] for i in dictionary.search(entries=ents, sort="date")["items"]]
        self.assertEqual(ids[:4], ["e004", "e003", "e002", "e005"])  # latest first, equal dates newest-registered first
        self.assertEqual(set(ids[4:]), {"e000", "e001"}); self.assertEqual(ids[4:], ["e001", "e000"])
        self.assertEqual(ids, [i["id"] for i in dictionary.search(entries=ents, sort="date")["items"]])

    def test_name_sort_latin_before_hangul_case_insensitive_id_tiebreak(self):
        lessons = [dict(id=i, title=t, category="A", note="") for i, t in [("a", "트랜잭션"), ("b", "api"), ("c", "가나다"), ("d", "Zebra"), ("e", "Api"), ("f", "나비")]]
        theory = {l["id"]: dict(summary="s") for l in lessons}
        ents = dictionary.build_entries(lessons, theory, {l["id"]: {} for l in lessons})
        ids = [i["id"] for i in dictionary.search(entries=ents, sort="name")["items"]]
        self.assertEqual(ids, ["b", "e", "d", "c", "f", "a"])

    def test_search_with_sort_covers_all_pages_and_validates(self):
        ents = self.ents()
        r = dictionary.search(q="term04", entries=ents, sort="name", page_size=10)
        self.assertEqual(r["total"], 5)
        r = dictionary.search(q="용어", entries=ents, sort="date", page_size=10, page=2)
        self.assertEqual((r["total"], r["page"], len(r["items"])), (45, 2, 10))
        self.assertEqual(dictionary.search(q="zzz", entries=ents, sort="name")["items"], [])
        with self.assertRaises(ValueError): dictionary.search(entries=ents, sort="x")
        with self.assertRaises(ValueError): dictionary.search(entries=ents, page_size=0)
        with TestClient(__import__("server").app) as c:
            self.assertEqual(c.get("/api/dictionary", params={"sort": "bad"}).status_code, 422)
            j = c.get("/api/dictionary", params={"sort": "name", "page_size": 10}).json()
            self.assertEqual((j["mode"], j["page_size"], len(j["items"]), j["total"]), ("all", 10, 10, len(dictionary.ENTRIES)))
            self.assertEqual(c.get("/api/dictionary").json()["mode"], "recent")  # legacy default unchanged

if __name__ == "__main__":
    unittest.main(verbosity=2)
