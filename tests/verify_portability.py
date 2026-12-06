"""ST-09 portability checks: install/run/update scripts. Never opens the real learning DB.
Default run is offline and fast (parse checks, generated MCP config, update.ps1 refusals/dry-run in a temp copy whose path
has spaces + non-ASCII). Set STUDY_PORTABILITY_FULL=1 to also run a real fresh install (network, ~1 min) in a temp folder."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testguard  # isolation first
from store import ROOT

PS = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass"]
SCRIPTS = [f"scripts/{n}" for n in ("_common.ps1", "setup.ps1", "start.ps1", "update.ps1", "make-mcp-config.ps1")]
LAUNCHERS = ["setup.cmd", "start.cmd", "update.cmd"]  # root launchers
CODE_GLOBS = ("*.cmd", "*.md")  # project-root files that belong to a release
CODE_NAMES = ("requirements.txt", "requirements.lock.txt", "VERSION", ".gitignore")
CODE_DIRS = ("app", "tests", "tools", "scripts", "docs")  # release folders (static/ and seeds/ live inside app/)


def run(args, cwd=None, timeout=240):
    p = subprocess.run(PS + args, capture_output=True, timeout=timeout, cwd=cwd)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")


def code_copy(dest: Path, version=None):
    dest.mkdir(parents=True)
    for pat in CODE_GLOBS:
        for f in ROOT.glob(pat):
            shutil.copy2(f, dest)
    for n in CODE_NAMES:
        shutil.copy2(ROOT / n, dest)
    for d in CODE_DIRS:
        shutil.copytree(ROOT / d, dest / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if version:
        (dest / "VERSION").write_text(version, encoding="ascii")
    return dest


class Portability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="포터블 테스트 ")  # spaces + non-ASCII, outside the project
        cls.base = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        testguard.assert_real_db_unchanged()

    def test_scripts_are_ascii_and_parse(self):
        for name in SCRIPTS + LAUNCHERS:
            (ROOT / name).read_bytes().decode("ascii")  # PS 5.1 reads BOM-less files as ANSI: keep ASCII
        code, out = run(["-Command", "$e=$null; foreach($f in @(%s)){ [void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path '%s' $f),[ref]$null,[ref]$e); if($e){ $e | %% { $_.Message } } }; if($e){exit 1}" % (",".join(f"'{s}'" for s in SCRIPTS), ROOT)])
        self.assertEqual(code, 0, out)

    def test_no_machine_specific_paths(self):
        pat = re.compile(r"[A-Za-z]:\\(?:Users|SourceBank)\b|[A-Za-z]:\\\\(?:Users|SourceBank)\b", re.I)
        for name in SCRIPTS + LAUNCHERS + ["scripts/mcp-config.example.json", "tools/dbtool.py", "app/server.py", "app/store.py"]:
            self.assertIsNone(pat.search((ROOT / name).read_text(encoding="utf-8")), f"absolute path in {name}")
        example = (ROOT / "scripts" / "mcp-config.example.json").read_text(encoding="utf-8")
        json.loads(example)  # must stay valid JSON
        self.assertIn("<PROJECT_DIR>", example)

    def test_release_includes_runtime_seed_pool_and_review_inputs(self):
        code,out=run(['-Command', ". '%s'; Get-ReleaseFiles $Root | ForEach-Object { $_.Rel }" % (ROOT/'scripts'/'_common.ps1')])
        self.assertEqual(code,0,out)
        for path in ('app\\seeds\\catalog.v3.json','app\\seeds\\answer-pool.v1.json','app\\seeds\\review\\catalog.v3-reviewed.candidate.json','app\\static\\index.html','tools\\dbtool.py','scripts\\update.ps1','tests\\verify_portability.py','setup.cmd'):
            self.assertIn(path,out)

    def test_pinned_dependencies(self):
        lock = (ROOT / "requirements.lock.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue(all(re.match(r"^[A-Za-z0-9_.\-]+==[^=\s]+(; .+)?$", l) for l in lock if l.strip()), "unpinned line in lock file")
        direct = {l.split("==")[0].lower() for l in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if l.strip()}
        self.assertTrue(direct <= {l.split("==")[0].lower() for l in lock})
        self.assertTrue(all("==" in l for l in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if l.strip()))

    def test_mcp_config_generated_for_actual_location(self):
        d = code_copy(self.base / "mcp cfg 폴더")
        code, out = run(["-File", str(d / "scripts" / "make-mcp-config.ps1")])
        self.assertEqual(code, 0, out)
        cfg = json.loads((d / "mcp-config.json").read_text(encoding="utf-8"))["mcpServers"]["Study_Poc"]
        self.assertEqual(Path(cfg["command"]), d / ".venv" / "Scripts" / "python.exe")
        self.assertEqual(Path(cfg["args"][0]), d / "app" / "server.py")
        self.assertEqual(cfg["args"][1], "--stdio")
        before = (d / "mcp-config.json").read_text(encoding="utf-8")
        (d / "mcp-config.json").write_text(before.replace("Study_Poc", "Mine"), encoding="utf-8")
        run(["-File", str(d / "scripts" / "make-mcp-config.ps1")])  # differing file is kept without -Force
        self.assertIn("Mine", (d / "mcp-config.json").read_text(encoding="utf-8"))

    def make_install(self, name):
        d = code_copy(self.base / name, "0.9.0")
        py = d / ".venv" / "Scripts"
        py.mkdir(parents=True)
        (py / "python.exe").write_bytes(b"")  # placeholder: refusal / dry-run paths never execute Python without a DB
        code, out = run(["-Command", ". '%s'; Save-Manifest $Root" % (d / "scripts" / "_common.ps1")])
        self.assertEqual(code, 0, out)
        return d

    def update(self, d, src, *flags):
        return run(["-File", str(d / "scripts" / "update.ps1"), "-Source", str(src), *flags])

    def test_update_refusals_and_dry_run(self):
        d = self.make_install("upd 설치")
        (d / "data").mkdir()
        db = d / "data" / "study.sqlite3"
        db.write_bytes(b"not a real db, must stay byte-identical")
        before = db.read_bytes()
        rel = code_copy(self.base / "release 새버전", "0.9.1")
        (rel / "docs" / "USER_GUIDE.md").write_text("changed\n", encoding="utf-8")
        (rel / "data").mkdir()
        (rel / "data" / "study.sqlite3").write_bytes(b"MUST NOT BE COPIED")

        # older version
        old = code_copy(self.base / "release old", "0.8.0")
        code, out = self.update(d, old, "-DryRun")
        self.assertEqual(code, 1); self.assertIn("OLDER", out)
        # equal version
        code, out = self.update(d, code_copy(self.base / "release same", "0.9.0"), "-DryRun")
        self.assertEqual(code, 1); self.assertIn("equals the installed version", out)
        # source inside install / not a release
        code, out = self.update(d, d / "app" / "static")
        self.assertEqual(code, 1); self.assertIn("separate folder", out)
        bad = self.base / "bad release"; bad.mkdir(); (bad / "server.py").write_text("x")
        code, out = self.update(d, bad)
        self.assertEqual(code, 1); self.assertIn("not a valid release", out)
        self.assertIn("app\\server.py", out)  # a legacy flat-layout release is rejected by the new layout's required-file check
        # locally edited file is not overwritten
        (d / "docs" / "USER_GUIDE.md").write_text("my own note\n", encoding="utf-8")
        code, out = self.update(d, rel, "-DryRun")
        self.assertEqual(code, 1); self.assertIn("Locally modified", out); self.assertIn("USER_GUIDE.md", out)
        self.assertEqual((d / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8"), "my own note\n")
        # unsafe zip entry
        import zipfile
        z = self.base / "evil.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("../../escaped.txt", "x")
        code, out = self.update(d, z)
        self.assertEqual(code, 1); self.assertIn("Unsafe path", out)
        self.assertFalse((self.base.parent / "escaped.txt").exists())
        # clean dry run (skip when a real server happens to hold the default port)
        (d / "docs" / "USER_GUIDE.md").write_bytes((ROOT / "docs" / "USER_GUIDE.md").read_bytes())
        code, out = self.update(d, rel, "-DryRun")
        if "Port 8765 is in use" not in out:
            self.assertEqual(code, 0, out); self.assertIn("Dry run: nothing was changed", out)
        self.assertEqual(db.read_bytes(), before)
        self.assertNotIn("MUST NOT", db.read_text(errors="ignore"))
        self.assertFalse((d / "data" / "backups").exists(), "dry run / refusals must not create backups")

    @unittest.skipUnless(os.environ.get("STUDY_PORTABILITY_FULL") == "1", "set STUDY_PORTABILITY_FULL=1 (needs network)")
    def test_full_fresh_install_and_start(self):
        d = code_copy(self.base / "full 설치 테스트")
        code, out = run(["-File", str(d / "scripts" / "setup.ps1")], timeout=900)
        self.assertEqual(code, 0, out[-2000:])
        self.assertTrue((d / "mcp-config.json").exists() and (d / ".install-manifest.json").exists())
        srv = subprocess.Popen(PS + ["-File", str(d / "scripts" / "start.ps1"), "-Port", "8878"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            import time, urllib.request
            for _ in range(40):
                try:
                    body = urllib.request.urlopen("http://127.0.0.1:8878/api/health", timeout=2).read()
                    break
                except OSError:
                    time.sleep(1)
            else:
                self.fail("server did not start")
            self.assertTrue(json.loads(body)["ok"])
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(srv.pid)], capture_output=True)
        self.assertTrue((d / "data" / "study.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
