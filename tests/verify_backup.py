"""ST-08 backup / restore / merge checks. Isolated temp DBs only; never data/study.sqlite3."""
import copy
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
import warnings
import zipfile
from contextlib import closing
from pathlib import Path

import testguard  # isolation first: must precede server/store imports
from fastapi.testclient import TestClient
import backup
from backup import BackupError
from store import Store, ROOT, APP, SCHEMA_VERSION

def tearDownModule():
    testguard.assert_real_db_unchanged()

def tree(root):
    return sorted((str(p.relative_to(root)), p.stat().st_size) for p in Path(root).rglob("*") if p.is_file()
                  and "__pycache__" not in p.parts and ".venv" not in p.parts and ".playwright-mcp" not in p.parts)

def zip_of(entries):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z, warnings.catch_warnings():
        warnings.simplefilter("ignore")  # attack archives intentionally repeat names
        for name, blob in entries:
            z.writestr(name, blob)
    return out.getvalue()

def archive(data, schema=2, mutate_manifest=None, names=("manifest.json", "data.json")):
    m = backup.make_manifest(data)
    m["schema_version"] = schema
    if mutate_manifest:
        mutate_manifest(m)
    return zip_of([(names[0], json.dumps(m)), (names[1], backup.canonical(data))])

class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="verify-backup-", dir=ROOT / "data")
        self.addCleanup(self.temp.cleanup)
        self.store = self.new_store("a")

    def new_store(self, name):
        s = Store(Path(self.temp.name) / f"{name}.sqlite3")
        self.assertNotEqual(s.path, testguard.REAL.resolve())
        return s

    def right(self, store, attempt_id):
        with closing(sqlite3.connect(store.path)) as c:
            c.row_factory = sqlite3.Row
            return store._attempt_lesson(c.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone())["correct"]

    def study(self, store, n=5, extra=0, pending=False):
        for _ in range(n):
            cid = store.next_lesson()["theory"]["concept_id"]
            aid = store.start_quiz(cid)["id"]
            store.answer(aid, self.right(store, aid))  # option order is shuffled: answer correctly, not index 0
        if extra:
            started = store.extra_start(extra)
            sid = (started["session"] or {}).get("id")  # None = eligible pool exhausted (concept-form supply is bounded)
            for _ in range(extra if sid else 0):
                r = store.extra_next(sid)
                if r.get("done"):
                    break
                a = r["attempt"]
                if a["kind"] == "mcq":
                    store.answer(a["id"], self.right(store, a["id"]))
                else:
                    store.answer(a["id"], "=HYPERLINK(\"http://x\") 내 답변")
                    store.evaluate(a["id"], 3, "합성 평가")
        if pending:
            q = store.next_question(True, "http", "written")
            store.answer(q["id"], "대기 중인 답변")

    def snap(self, store):
        return backup.snapshot(store)

    def upload(self, store, raw):
        return backup.preview(store, raw)

class RoundTrip(Base):
    def test_zip_roundtrip_preserves_fsrs_settings_and_everything(self):
        self.study(self.store, 5, 5, pending=True)
        with closing(sqlite3.connect(self.store.path)) as c:
            c.execute("INSERT INTO settings(key,value) VALUES ('daily_new_limit','7')"); c.commit()
        blob, name, ctype = backup.build(self.store, "zip")
        self.assertTrue(name.endswith(".zip") and ctype == "application/zip")
        self.assertEqual(set(zipfile.ZipFile(io.BytesIO(blob)).namelist()), set(backup.ZIP_ALLOWED))
        manifest, data = backup.parse_archive(blob)
        self.assertEqual((manifest["format"], manifest["format_version"], manifest["schema_version"]), ("study-poc-backup", 1, SCHEMA_VERSION))
        self.assertEqual(data["settings"]["daily_new_limit"], 7)
        fresh = self.new_store("fresh")
        p = self.upload(fresh, blob)
        n_attempts = len(self.snap(self.store)["attempts"])
        # concept-form serving bounds the extra pool: 5 base + up to 5 extra + 1 pending, never more than requested
        self.assertTrue(5 + 1 <= n_attempts <= 11, n_attempts)
        self.assertEqual(p["restore"]["replaces"]["attempts"], {"local": 0, "backup": n_attempts})
        res = backup.apply(fresh, p["preview_id"], "restore", confirm=True)
        self.assertEqual(self.snap(fresh), self.snap(self.store))      # exact, incl. FSRS JSON strings
        self.assertEqual(fresh.settings()["daily_new_limit"], 5)  # effective admission is fixed; the stored 7 round-trips
        with closing(sqlite3.connect(fresh.path)) as c:
            self.assertEqual(c.execute("SELECT value FROM settings WHERE key='daily_new_limit'").fetchone()[0], "7")
        self.assertEqual(fresh.stats()["extra"]["graded"], self.store.stats()["extra"]["graded"])
        self.assertEqual(res["counts"], backup.counts_of(self.snap(self.store)))
        self.assertEqual(fresh.catalog(), self.store.catalog())

    def test_json_roundtrip_and_merge_idempotent_no_duplicates(self):
        self.study(self.store, 3, 0)
        blob, name, ctype = backup.build(self.store, "json")
        self.assertTrue(name.endswith(".json") and ctype == "application/json")
        self.assertEqual(set(json.loads(blob)), {"manifest", "data"})
        fresh = self.new_store("fresh")
        for round_no in (1, 2):
            p = self.upload(fresh, blob)
            r = backup.apply(fresh, p["preview_id"], "merge")
            self.assertEqual(self.snap(fresh)["attempts"], self.snap(self.store)["attempts"])
            if round_no == 2:  # second import of the same backup changes nothing
                rep = r["result"]["report"]
                self.assertEqual(rep["attempts"]["new"] + rep["cards"]["updated"] + rep["theory_views"]["new"], 0)
                self.assertEqual(rep["attempts"]["duplicate"], 3)
        self.assertEqual(len(self.snap(fresh)["attempts"]), 3)

    def test_csv_and_markdown_exports_are_safe(self):
        self.study(self.store, 5, 5)
        csv_blob, n1, t1 = backup.build(self.store, "csv")
        text = csv_blob.decode("utf-8-sig")
        self.assertIn("concept_id", text.splitlines()[0])
        self.assertNotIn(",=HYPERLINK", text)            # formula-injection neutralised
        self.assertIn("'=HYPERLINK", text)
        md_blob, n2, t2 = backup.build(self.store, "md")
        self.assertIn("개념별 현황", md_blob.decode())
        self.assertTrue(n1.endswith(".csv") and n2.endswith(".md"))
        with self.assertRaises(BackupError): backup.parse_archive(csv_blob)   # one-way exports are not importable
        with self.assertRaises(BackupError): backup.build(self.store, "exe")

    def test_legacy_schema1_archive_imports(self):
        self.study(self.store, 2)
        data = self.snap(self.store)
        v1 = {"cards": data["cards"],
              "attempts": [{k: v for k, v in a.items() if k not in backup.V1_DEFAULTS} for a in data["attempts"]],
              "theory_views": data["theory_views"]}
        m = {"format": backup.FORMAT, "format_version": 1, "schema_version": 1, "created": "2026-01-01T00:00:00+00:00",
             "counts": {"cards": len(data["cards"]), "attempts": 2, "theory_views": 2, "extra_sessions": 0, "settings": 1},
             "data_sha256": hashlib.sha256(backup.canonical(v1)).hexdigest()}
        fresh = self.new_store("fresh")
        p = self.upload(fresh, zip_of([("manifest.json", json.dumps(m)), ("data.json", backup.canonical(v1))]))
        backup.apply(fresh, p["preview_id"], "restore", confirm=True)
        self.assertEqual(self.snap(fresh)["attempts"], data["attempts"])
        self.assertEqual({a["origin"] for a in self.snap(fresh)["attempts"]}, {"base"})

class Malicious(Base):
    def setUp(self):
        super().setUp()
        self.study(self.store, 2)
        self.data = self.snap(self.store)

    def assert_rejected(self, raw, msg=None):
        before_db, before_files, before_root = self.snap(self.store), tree(self.temp.name), tree(APP / "static")
        with self.assertRaises(BackupError, msg=msg):
            self.upload(self.store, raw)
        self.assertEqual(self.snap(self.store), before_db)
        self.assertEqual(tree(self.temp.name), before_files)  # nothing written anywhere
        self.assertEqual(tree(APP / "static"), before_root)

    def test_path_traversal_and_foreign_members(self):
        good = [("manifest.json", json.dumps(backup.make_manifest(self.data))), ("data.json", backup.canonical(self.data))]
        for bad in ("../evil.py", "..\\evil.py", "/etc/passwd", "C:\\evil.txt", "sub/data.json", "data.json/", "static/app.js",
                    "DATA.JSON", "evil.exe", "data.json\x00.png", "attempts.csv.exe"):
            self.assert_rejected(zip_of(good + [(bad, b"x")]), bad)
        self.assertFalse((ROOT / "evil.py").exists() and (ROOT / "evil.py").stat().st_mtime > 0)
        # a traversal name in place of a required member is "missing", never extracted
        self.assert_rejected(zip_of([("../manifest.json", good[0][1]), ("data.json", good[1][1])]))

    def test_zip_limits_and_corruption(self):
        good = archive(self.data)
        self.assert_rejected(b"")
        self.assert_rejected(b"PK\x03\x04garbage")
        self.assert_rejected(good[: len(good) // 2])
        self.assert_rejected(b"MZ\x90\x00 not a backup")
        self.assert_rejected(good + b"\x00" * (backup.MAX_UPLOAD + 1))          # oversize upload
        bomb = zip_of([("manifest.json", json.dumps(backup.make_manifest(self.data))), ("data.json", b" " * (backup.MAX_MEMBER + 10))])
        self.assertLess(len(bomb), 200_000)                                      # tiny archive, huge expansion
        self.assert_rejected(bomb)
        many = zip_of([(f"n{i}.json", b"{}") for i in range(20)])
        self.assert_rejected(many)
        dup = io.BytesIO()
        with zipfile.ZipFile(dup, "w") as z:
            z.writestr("manifest.json", "{}")
            with self.assertWarns(UserWarning):
                z.writestr("manifest.json", "{}")
            z.writestr("data.json", "{}")
        self.assert_rejected(dup.getvalue())
        enc = bytearray(good)
        # set the "encrypted" general-purpose flag on the first local header and its central entry
        for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            i = enc.find(sig); enc[i + off] |= 1
        self.assert_rejected(bytes(enc))

    def test_invalid_schema_and_values(self):
        def tweak(fn, **kw):
            d = copy.deepcopy(self.data)
            fn(d)
            return archive(d, **kw)
        cases = {
            "unknown concept": lambda d: d["attempts"][0].update(concept_id="nope"),
            "bad level": lambda d: d["attempts"][0].update(level=9),
            "bool level": lambda d: d["attempts"][0].update(level=True),
            "bad status": lambda d: d["attempts"][0].update(status="hacked"),
            "graded w/o level": lambda d: d["attempts"][0].update(level=None),
            "unknown field": lambda d: d["attempts"][0].update(evil="x"),
            "missing field": lambda d: d["attempts"][0].pop("question"),
            "naive timestamp": lambda d: d["attempts"][0].update(created="2026-01-01T00:00:00"),
            "garbage fsrs": lambda d: d["cards"][0].update(fsrs="{not json"),
            "fsrs wrong shape": lambda d: d["cards"][0].update(fsrs="{}"),
            "huge answer": lambda d: d["attempts"][0].update(answer="x" * 5000),
            "bad id chars": lambda d: d["attempts"][0].update(id="a/../b"),
            "duplicate id": lambda d: d["attempts"].append(copy.deepcopy(d["attempts"][0])),
            "unknown table": lambda d: d.update(evil=[]),
            "bad setting key": lambda d: d["settings"].update(path="C:/x"),
            "setting out of range": lambda d: d["settings"].update(daily_new_limit=10_000),
            "orphan extra w/o session": lambda d: d["attempts"][0].update(origin="extra"),
            "sql-ish id": lambda d: d["theory_views"][0].update(id="x'; DROP TABLE cards;--"),
            "bad session mode": lambda d: d["extra_sessions"].append({"id": "s", "day": "2026-01-01", "mode": "x", "quota": 5, "created": "2026-01-01T00:00:00+00:00"}),
        }
        for label, fn in cases.items():
            self.assert_rejected(tweak(fn), label)
        # manifest problems
        for label, mm in {"wrong format": lambda m: m.update(format="other"), "bad version": lambda m: m.update(format_version=2),
                          "newer schema": lambda m: m.update(schema_version=99), "bad hash": lambda m: m.update(data_sha256="0" * 64),
                          "bad counts": lambda m: m["counts"].update(attempts=99), "no counts": lambda m: m.pop("counts")}.items():
            self.assert_rejected(archive(self.data, mutate_manifest=mm), label)
        # tampered data with an unchanged manifest hash
        m = backup.make_manifest(self.data)
        d = copy.deepcopy(self.data); d["attempts"][0]["feedback"] = "tampered"
        self.assert_rejected(zip_of([("manifest.json", json.dumps(m)), ("data.json", backup.canonical(d))]), "tampered")
        # JSON-level attacks
        self.assert_rejected(b'{"manifest":{},"data":{}}')
        self.assert_rejected(b'{"manifest":1,"manifest":2,"data":3}')
        self.assert_rejected(b'{"manifest":NaN,"data":{}}')
        self.assert_rejected(b"[" * 100000)
        self.assert_rejected(b'{"manifest":{}, "data":{}, "extra":1}')

    def test_open_attempt_uniqueness_and_row_cap(self):
        d = copy.deepcopy(self.data)
        a = copy.deepcopy(d["attempts"][0]); a.update(id="dup-open", status="open", level=None, completed=None, fsrs_log=None)
        b = copy.deepcopy(a); b.update(id="dup-open-2")
        d["attempts"] += [a, b]
        self.assert_rejected(archive(d))
        old = backup.MAX_ROWS
        backup.MAX_ROWS = 1
        self.addCleanup(setattr, backup, "MAX_ROWS", old)
        self.assert_rejected(archive(self.data))

class MergeAndRestore(Base):
    def make_pair(self):
        """Two devices that started from the same day-1 backup and then diverged."""
        self.study(self.store, 3)
        origin = backup.build(self.store, "zip")[0]
        other = self.new_store("other")
        p = self.upload(other, origin)
        backup.apply(other, p["preview_id"], "restore", confirm=True)
        return other

    def test_conflicts_are_explicit_and_policy_controlled(self):
        other = self.make_pair()
        aid = self.snap(self.store)["attempts"][0]["id"]
        with closing(sqlite3.connect(other.path)) as c:       # same attempt id, different feedback on the other device
            c.execute("UPDATE attempts SET feedback='다른 기기의 피드백' WHERE id=?", (aid,)); c.commit()
        self.study(other, 2)                                    # progress that only the other device has
        blob = backup.build(other, "zip")[0]
        local_before = self.snap(self.store)
        p = self.upload(self.store, blob)
        keep = p["merge"]["keep_local"]
        self.assertEqual(keep["report"]["attempts"]["new"], 2)
        self.assertEqual(keep["report"]["attempts"]["conflict"], 1)
        self.assertEqual(keep["conflict_total"], 1)
        c0 = keep["conflicts"][0]
        self.assertEqual((c0["table"], c0["id"], c0["resolution"]), ("attempts", aid, "내 기기 값 유지"))
        self.assertEqual(self.snap(self.store), local_before)   # preview never changes the DB
        res = backup.apply(self.store, p["preview_id"], "merge", "keep_local")
        after = self.snap(self.store)
        self.assertEqual(len(after["attempts"]), 5)
        self.assertNotEqual([a for a in after["attempts"] if a["id"] == aid][0]["feedback"], "다른 기기의 피드백")
        self.assertEqual(after["cards"], self.snap(other)["cards"])   # card with more reviews wins, FSRS strings intact
        self.assertTrue(res["auto_backup"].startswith("pre-merge-"))
        # now prefer_backup on a fresh preview
        store2 = self.new_store("c")
        p2 = self.upload(self.store, blob)
        self.assertEqual(p2["merge"]["prefer_backup"]["conflicts"][0]["resolution"], "백업 값 사용")
        backup.apply(self.store, p2["preview_id"], "merge", "prefer_backup")
        self.assertEqual([a for a in self.snap(self.store)["attempts"] if a["id"] == aid][0]["feedback"], "다른 기기의 피드백")
        self.assertEqual(len(self.snap(self.store)["attempts"]), 5)   # still no duplicates
        self.assertTrue(store2)

    def test_pending_to_graded_upgrade_and_open_clash(self):
        self.study(self.store, 0, 0)
        q = self.store.next_question(True, "http", "written"); self.store.answer(q["id"], "내 답")
        blob_pending = backup.build(self.store, "zip")[0]
        other = self.new_store("other")
        p = self.upload(other, blob_pending); backup.apply(other, p["preview_id"], "restore", confirm=True)
        other.evaluate(q["id"], 4, "평가 완료")
        # other has graded; self still pending -> importing other's backup upgrades, no conflict
        p = self.upload(self.store, backup.build(other, "zip")[0])
        self.assertEqual(p["merge"]["keep_local"]["report"]["attempts"]["updated"], 1)
        self.assertEqual(p["merge"]["keep_local"]["conflict_total"], 0)
        backup.apply(self.store, p["preview_id"], "merge")
        self.assertEqual(self.store.get_attempt(q["id"])["status"], "graded")
        self.assertEqual(self.snap(self.store)["cards"], self.snap(other)["cards"])
        # reverse direction: graded local ignores older pending backup
        p = self.upload(self.store, blob_pending)
        self.assertEqual(p["merge"]["keep_local"]["report"]["attempts"]["skipped"], 1)
        # open-attempt clash: different open attempts for the same concept on two devices
        a, b = self.new_store("x"), self.new_store("y")
        qa = a.next_question(True, "index", "written"); qb = b.next_question(True, "index", "written")
        self.assertNotEqual(qa["id"], qb["id"])
        p = self.upload(a, backup.build(b, "zip")[0])
        rep = p["merge"]["keep_local"]
        self.assertEqual((rep["report"]["attempts"]["conflict"], rep["report"]["attempts"]["new"]), (1, 0))
        backup.apply(a, p["preview_id"], "merge")
        self.assertEqual([x["id"] for x in a.history()], [qa["id"]])

    def test_restore_makes_pre_restore_backup_and_requires_confirm(self):
        self.study(self.store, 4)
        other = self.new_store("other"); self.study(other, 1)
        before = self.snap(self.store)
        p = self.upload(self.store, backup.build(other, "zip")[0])
        self.assertEqual(p["restore"]["local_only_attempts_lost"], 4)
        with self.assertRaises(BackupError): backup.apply(self.store, p["preview_id"], "restore")
        with self.assertRaises(BackupError): backup.apply(self.store, p["preview_id"], "restore", confirm="yes")
        self.assertEqual(self.snap(self.store), before)
        r = backup.apply(self.store, p["preview_id"], "restore", confirm=True)
        self.assertEqual(self.snap(self.store)["attempts"], self.snap(other)["attempts"])
        saved = Path(self.store.backup_dir, r["auto_backup"])
        self.assertTrue(saved.is_file() and backup.AUTO_RE.fullmatch(saved.name) and saved.parent.parent == self.store.path.parent)
        _, old = backup.parse_archive(saved.read_bytes())
        self.assertEqual(old, before)                              # the pre-restore backup restores the old state
        self.assertEqual([b["name"] for b in backup.list_auto_backups(self.store)], [r["auto_backup"]])
        with self.assertRaises(ValueError): backup.apply(self.store, p["preview_id"], "restore", confirm=True)  # used up
        # and rolling forward again from that auto backup works
        p2 = self.upload(self.store, saved.read_bytes())
        backup.apply(self.store, p2["preview_id"], "restore", confirm=True)
        self.assertEqual(self.snap(self.store), before)

    def test_transaction_rollback_on_any_failure(self):
        self.study(self.store, 3)
        other = self.new_store("other"); self.study(other, 5, 5)
        blob = backup.build(other, "zip")[0]
        for mode, steps in (("restore", ("after-backup", "after-delete", "mid-insert-cards", "mid-insert-attempts", "before-commit")),
                            ("merge", ("after-backup", "mid-merge", "before-commit"))):
            for step in steps:
                before = self.snap(self.store)
                digest = hashlib.sha256(self.store.path.read_bytes()).hexdigest()
                p = self.upload(self.store, blob)
                def boom(s, step=step):
                    if s == step:
                        raise RuntimeError("injected " + s)
                with self.assertRaises(RuntimeError, msg=(mode, step)):
                    backup.apply(self.store, p["preview_id"], mode, "prefer_backup", True, _fault=boom)
                self.assertEqual(self.snap(self.store), before, (mode, step))
                self.assertEqual(self.store.stats()["graded"], 3)
                with closing(sqlite3.connect(self.store.path)) as c:
                    self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                backup._PREVIEWS.pop(p["preview_id"], None)
        self.assertEqual(self.store.next_lesson()["stage"], "theory")   # DB still fully usable afterwards

    def test_backup_failure_aborts_before_any_change(self):
        self.study(self.store, 2)
        other = self.new_store("other"); self.study(other, 4)
        p = self.upload(self.store, backup.build(other, "zip")[0])
        before = self.snap(self.store)
        (Path(self.temp.name) / "backups").mkdir(exist_ok=True)
        old = backup._auto_backup
        backup._auto_backup = lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
        self.addCleanup(setattr, backup, "_auto_backup", old)
        with self.assertRaises(OSError): backup.apply(self.store, p["preview_id"], "restore", confirm=True)
        self.assertEqual(self.snap(self.store), before)

    def test_fsrs_state_identical_after_roundtrip_and_study_continues(self):
        self.study(self.store, 5, 5)
        fresh = self.new_store("fresh")
        p = self.upload(fresh, backup.build(self.store, "zip")[0]); backup.apply(fresh, p["preview_id"], "restore", confirm=True)
        with closing(sqlite3.connect(self.store.path)) as a, closing(sqlite3.connect(fresh.path)) as b:
            q = "SELECT id,fsrs,level,reviews,first_seen,last_review FROM cards ORDER BY id"
            self.assertEqual(a.execute(q).fetchall(), b.execute(q).fetchall())
            q = "SELECT id,fsrs_log FROM attempts ORDER BY id"
            self.assertEqual(a.execute(q).fetchall(), b.execute(q).fetchall())
        self.assertEqual(fresh.next_lesson()["stage"], "done")      # daily limit state survives
        self.assertEqual(fresh.stats()["extra"], self.store.stats()["extra"])

class HttpApi(Base):
    def setUp(self):
        super().setUp()
        import server
        self.addCleanup(setattr, server, "store", server.store)
        server.store = self.store
        self.c = TestClient(server.app, base_url="http://127.0.0.1")
        self.study(self.store, 3, 0)

    def test_export_endpoints_and_headers(self):
        for fmt, ext in (("zip", "zip"), ("json", "json"), ("csv", "csv"), ("md", "md")):
            r = self.c.get("/api/backup/export", params={"format": fmt})
            self.assertEqual(r.status_code, 200, fmt)
            self.assertRegex(r.headers["content-disposition"], r'^attachment; filename="study-[a-z]+-[0-9-]+\.' + ext + '"$')
            self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertEqual(self.c.get("/api/backup/export", params={"format": "exe"}).status_code, 422)
        info = self.c.get("/api/backup").json()
        self.assertEqual((info["schema_version"], info["auto_backups"]), (SCHEMA_VERSION, []))

    def test_upload_preview_apply_flow_and_guards(self):
        blob = self.c.get("/api/backup/export").content
        fresh_before = self.snap(self.store)
        up = lambda body, ctype="application/octet-stream", **kw: self.c.post("/api/backup/preview", content=body, headers={"Content-Type": ctype}, **kw)
        self.assertEqual(up(blob, "text/plain").status_code, 415)
        self.assertEqual(up(b"not json", "application/json").status_code, 422)
        self.assertEqual(up(b"junk").status_code, 422)
        self.assertEqual(up(b"x" * (backup.MAX_UPLOAD + 1)).status_code, 413)
        self.assertEqual(self.c.post("/api/backup/preview", content=blob, headers={"Content-Type": "application/octet-stream", "Origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(self.c.post("/api/answer", content=b"x", headers={"Content-Type": "application/octet-stream"}).status_code, 415)  # octet-stream only for preview
        r = up(blob)
        self.assertEqual(r.status_code, 200)
        pv = r.json()
        self.assertEqual(pv["merge"]["keep_local"]["report"]["attempts"]["duplicate"], 3)
        ap = lambda **b: self.c.post("/api/backup/apply", json=b)
        self.assertEqual(ap(preview_id=pv["preview_id"], mode="restore").status_code, 422)             # no confirm
        self.assertEqual(ap(preview_id=pv["preview_id"], mode="restore", confirm=True, extra=1).status_code, 422)
        self.assertEqual(ap(preview_id=pv["preview_id"], mode="drop").status_code, 422)
        self.assertEqual(ap(preview_id="nope", mode="merge").status_code, 409)
        self.assertEqual(self.snap(self.store), fresh_before)
        done = ap(preview_id=pv["preview_id"], mode="restore", confirm=True)
        self.assertEqual(done.status_code, 200)
        self.assertEqual(self.snap(self.store), fresh_before)
        self.assertEqual(len(self.c.get("/api/backup").json()["auto_backups"]), 1)
        self.assertEqual(self.c.get("/api/stats").json()["graded"], 3)

if __name__ == "__main__":
    unittest.main(verbosity=2)
