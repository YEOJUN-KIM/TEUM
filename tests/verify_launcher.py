"""start.cmd / scripts/start.ps1 behaviour on isolated ports and throwaway folders. Never touches the real DB or port 8765.
Real-app cases run the project's own app\\server.py against a temp STUDY_DB (testguard); stub cases use a throw-away folder
with spaces + non-ASCII, a --without-pip venv and a stub server. Each launcher gets its own hidden console because the
graceful stop sends CTRL_C to the launcher's console."""
import testguard  # noqa: F401  (must be first: points STUDY_DB at a temp DB)
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = testguard.ROOT
PS = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
STUB = (
    "import http.server, os, sys, time\n"
    "mode = os.environ.get('STUB_MODE', 'ok')\n"
    "if mode == 'crash':\n    print('stub crash'); sys.exit(3)\n"
    "if mode == 'hang':\n    time.sleep(600)\n"
    "class H(http.server.BaseHTTPRequestHandler):\n"
    "    def do_GET(self):\n"
    "        b = b'{\"ok\": true}'\n"
    "        self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)\n"
    "    def log_message(self, *a): pass\n"
    "http.server.ThreadingHTTPServer(('127.0.0.1', int(os.environ['STUDY_PORT'])), H).serve_forever()\n"
)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def listeners(port):
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select -Expand OwningProcess) -join ','"],
                       capture_output=True, text=True, errors="replace")
    return [int(x) for x in r.stdout.strip().split(",") if x]


def alive(pid):
    r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace")
    return str(pid) in r.stdout


class Launcher:
    def __init__(self, ps1, args, env, tmp):
        self.out = Path(tmp) / f"out-{time.monotonic_ns()}.txt"
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        self.f = open(self.out, "wb")
        self.p = subprocess.Popen(PS + [str(ps1)] + args, env=env, stdout=self.f, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=si)

    def text(self):
        return self.out.read_text(encoding="utf-8", errors="replace")

    def wait(self, t=60):
        rc = self.p.wait(timeout=t)
        self.f.close()
        return rc

    def wait_for(self, needle, t=60):
        end = time.time() + t
        while time.time() < end:
            if needle in self.text():
                return True
            if self.p.poll() is not None:
                return needle in self.text()
            time.sleep(0.3)
        return False

    def kill_tree(self):  # cleanup of our own launcher only
        if self.p.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.p.pid)], capture_output=True)
        try:
            self.f.close()
        except Exception:
            pass


class LauncherBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="launcher ")
        self.launchers = []
        self.port = free_port()
        self.openlog = Path(self.tmp.name) / "open.log"
        self.stop = Path(self.tmp.name) / "stop.flag"
        self.env = dict(os.environ, STUDY_LAUNCHER_OPENLOG=str(self.openlog), STUDY_LAUNCHER_STOPFILE=str(self.stop))
        self.env.pop("STUDY_PORT", None)

    def tearDown(self):
        self.stop.write_text("x")
        for l in self.launchers:
            try:
                l.p.wait(timeout=20)
            except Exception:
                pass
            l.kill_tree()
        time.sleep(0.5)
        try:
            self.tmp.cleanup()
        except OSError:
            pass

    def launch(self, ps1, args=(), env=None):
        l = Launcher(ps1, list(args), env or self.env, self.tmp.name)
        self.launchers.append(l)
        return l

    def opens(self):
        return self.openlog.read_text().split() if self.openlog.exists() else []


class RealApp(LauncherBase):
    ps1 = ROOT / "scripts" / "start.ps1"

    def health(self):
        return json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/health", timeout=3))

    def test_start_twice_reuse_and_graceful_stop(self):
        a = self.launch(self.ps1, ["-Port", str(self.port)])
        self.assertTrue(a.wait_for("종료하려면"), a.text())
        self.assertTrue(self.health()["ok"])
        self.assertEqual(self.opens(), [f"http://127.0.0.1:{self.port}/"])
        pids = listeners(self.port)
        self.assertEqual(len(pids), 1)
        time.sleep(21)  # a server younger than 20 s is assumed to be opened by the launcher that just started it
        b = self.launch(self.ps1, ["-Port", str(self.port)])
        self.assertEqual(b.wait(60), 0, b.text())
        self.assertEqual(listeners(self.port), pids, "second launch must not start another server")
        self.assertEqual(len(self.opens()), 2, "reuse opens the browser only")
        self.assertIn(str(pids[0]), b.text())
        self.stop.write_text("x")  # same as pressing Q
        self.assertEqual(a.wait(40), 0, a.text())
        self.assertIn("정상 종료", a.text())
        time.sleep(1)
        self.assertEqual(listeners(self.port), [])
        self.assertFalse(alive(pids[0]), "server must be gone after graceful stop")

    def test_concurrent_launch_single_server_single_browser(self):
        ls = [self.launch(self.ps1, ["-Port", str(self.port)]) for _ in range(3)]
        end = time.time() + 60
        while time.time() < end and not listeners(self.port):
            time.sleep(0.3)
        time.sleep(4)
        self.assertEqual(len(listeners(self.port)), 1)
        self.assertEqual(len(self.opens()), 1, f"exactly one browser open expected: {self.opens()}")
        self.stop.write_text("x")
        rcs = [l.wait(40) for l in ls]
        self.assertEqual(rcs, [0, 0, 0], [l.text() for l in ls])

    def test_unrelated_port_owner_is_not_touched(self):
        s = socket.socket()
        s.bind(("127.0.0.1", self.port))
        s.listen(1)
        try:
            a = self.launch(self.ps1, ["-Port", str(self.port)])
            self.assertEqual(a.wait(40), 1, a.text())
            self.assertIn("아무것도 종료하지 않았습니다", a.text())
            self.assertEqual(self.opens(), [])
            s.getsockname()  # our socket survived
        finally:
            s.close()


class StubProject(LauncherBase):
    """Throw-away project folder (spaces + non-ASCII) with a venv and a stub app\\server.py."""

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.TemporaryDirectory(prefix="스터디 런처 ")
        cls.proj = Path(cls.base.name) / "Study POC 틈"
        (cls.proj / "app").mkdir(parents=True)
        shutil.copytree(ROOT / "scripts", cls.proj / "scripts")
        (cls.proj / "app" / "server.py").write_text(STUB, encoding="utf-8")
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(cls.proj / ".venv")], check=True, capture_output=True)
        cls.ps1 = cls.proj / "scripts" / "start.ps1"

    @classmethod
    def tearDownClass(cls):
        try:
            cls.base.cleanup()
        except OSError:
            pass

    def test_spaces_unicode_path_start_open_stop(self):
        a = self.launch(self.ps1, ["-Port", str(self.port)])
        self.assertTrue(a.wait_for("종료하려면"), a.text())
        self.assertEqual(self.opens(), [f"http://127.0.0.1:{self.port}/"])
        self.stop.write_text("x")
        self.assertEqual(a.wait(40), 0, a.text())
        self.assertIn("정상 종료", a.text())

    def test_missing_setup_gives_korean_guidance(self):
        d = Path(self.tmp.name) / "no setup 폴더"
        shutil.copytree(self.proj / "scripts", d / "scripts")
        (d / "app").mkdir()
        (d / "app" / "server.py").write_text(STUB, encoding="utf-8")
        a = self.launch(d / "scripts" / "start.ps1", ["-Port", str(self.port)])
        self.assertEqual(a.wait(40), 1, a.text())
        self.assertIn("setup.cmd", a.text())
        self.assertIn("설치가 아직 안 되어", a.text())
        self.assertEqual(listeners(self.port), [])

    def test_server_crash_on_startup(self):
        env = dict(self.env, STUB_MODE="crash")
        a = self.launch(self.ps1, ["-Port", str(self.port)], env)
        self.assertEqual(a.wait(40), 1, a.text())
        self.assertIn("종료 코드 3", a.text())
        self.assertEqual(self.opens(), [])

    def test_startup_timeout_kills_only_own_child(self):
        env = dict(self.env, STUB_MODE="hang")
        a = self.launch(self.ps1, ["-Port", str(self.port), "-TimeoutSec", "6"], env)
        self.assertEqual(a.wait(40), 1, a.text())
        self.assertIn("6초 안에 준비되지 않아", a.text())
        self.assertEqual(self.opens(), [])


class FinalizeLayout(unittest.TestCase):
    """scripts\finalize-layout.ps1 in a throw-away root rebuilt from git baseline blobs (no real data, nothing deleted)."""

    def setUp(self):
        self.skipTest("port 8765 busy: finalize refuses while the real server runs") if listeners(8765) else None
        self.tmp = tempfile.TemporaryDirectory(prefix="finalize 폴더 ")
        self.r = Path(self.tmp.name)
        shutil.copytree(ROOT / "scripts", self.r / "scripts")
        shutil.copytree(ROOT / "app", self.r / "app", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "tests", self.r / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "tools", self.r / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        (self.r / "docs").mkdir()
        shutil.copy(ROOT / "docs" / "LAYOUT_MIGRATION.json", self.r / "docs")
        self.man = json.loads((ROOT / "docs" / "LAYOUT_MIGRATION.json").read_text(encoding="utf-8"))
        items = [x.strip() for x in (ROOT / "scripts" / "legacy-root-items.txt").read_text(encoding="utf-8").splitlines() if x.strip()]
        self.legacy = []
        for rec in self.man["moved_or_edited"]:
            if rec["old"].split("/")[0] in items and rec["old"] != rec["new"]:
                blob = subprocess.run(["git", "show", f"{self.man['baseline_commit']}:{rec['old']}"], cwd=ROOT, capture_output=True).stdout
                if hashlib.sha256(blob).hexdigest() != rec["old_sha256"]:
                    blob = blob.replace(bytes([10]), bytes([13, 10]))  # manifest hashes are of CRLF working copies (core.autocrlf=true)
                self.assertEqual(hashlib.sha256(blob).hexdigest(), rec["old_sha256"], rec["old"])
                dst = self.r / rec["old"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(blob)
                self.legacy.append((rec["old"], rec["old_sha256"]))
        # the manifest maps a few legacy files to docs/ copies that only exist in the real tree
        for rec in self.man["moved_or_edited"]:
            n = ROOT / rec["new"]
            if n.exists() and not (self.r / rec["new"]).exists():
                (self.r / rec["new"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(n, self.r / rec["new"])

    def tearDown(self):
        if hasattr(self, "tmp"):
            self.tmp.cleanup()

    def run_ps(self, *args):
        return subprocess.run(PS + [str(self.r / "scripts" / "finalize-layout.ps1"), *args], capture_output=True, text=True, errors="replace", timeout=120)

    def files(self):
        return sorted(str(p.relative_to(self.r)) for p in self.r.rglob("*") if p.is_file())

    def test_dry_run_then_apply_verified_and_nothing_deleted(self):
        self.assertTrue(self.legacy)
        before = self.files()
        dry = self.run_ps("-DryRun")
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertEqual(self.files(), before, "dry run must not change anything")
        real = self.run_ps()
        self.assertEqual(real.returncode, 0, real.stdout + real.stderr)
        backups = list((self.r / "data" / "backups").glob("legacy-root-layout-*"))
        self.assertEqual(len(backups), 1, real.stdout[-1500:])
        ledger = json.loads((backups[0] / "moved-manifest.json").read_text(encoding="utf-8"))
        import hashlib
        by = {x["file"]: x for x in ledger}
        for rel, sha in self.legacy:
            self.assertFalse((self.r / rel).exists(), f"{rel} should have left the root")
            self.assertEqual(hashlib.sha256((backups[0] / rel).read_bytes()).hexdigest(), sha)
            self.assertTrue(by[rel]["backup_verified"])
        after = [f for f in self.files() if "legacy-root-layout" not in f]
        self.assertEqual(len(before), len(after) + len(self.legacy), "every legacy file moved, none deleted or added")

    def test_locally_edited_legacy_file_is_kept(self):
        victim = next(rel for rel, _ in self.legacy if rel.endswith(".py"))
        with open(self.r / victim, "ab") as f:
            f.write(b"# local edit")
        out = self.run_ps()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue((self.r / victim).exists(), "edited legacy item must be kept in place")
        self.assertIn("kept", out.stdout)


if __name__ == "__main__":
    unittest.main()
