"""Realistic loopback OAuth callback checks for the desktop path. The 'browser' is a plain HTTP GET (or raw socket) against the
REAL ephemeral listener that siwc.start_login opens; the provider is a MOCK (httpx.MockTransport, local RSA key). No real
browser, no OpenAI traffic, no real credentials (in-memory store), isolated temp data."""
import json, socket, sys, time, unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import testguard  # noqa: F401  isolation first
import httpx
import siwc
from verify_siwc import MockOpenAI, CID, mk

# Desktop edition was abandoned (archived outside the repo); its bridge tests run only if the sources are present.
sys.path.insert(0, str(HERE.parent / "desktop"))
try:
    import browser_gate  # noqa: E402
except ImportError:
    browser_gate = None


def qs(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def wait(pred, n=100, dt=0.05):
    for _ in range(n):
        if pred():
            return True
        time.sleep(dt)
    return False


def port_closed(port):
    s = socket.socket()
    s.settimeout(0.5)
    try:
        return s.connect_ex(("127.0.0.1", port)) != 0
    finally:
        s.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.mock = MockOpenAI(); self.store = siwc.MemorySecretStore(); self.p = mk(self.mock, self.store)

    def tearDown(self):
        self.p.cancel_login()
        if self.p._thread:
            self.p._thread.join(3)

    def begin(self):
        info = self.p.start_login(); q = qs(info["authorize_url"]); self.mock.nonce = q["nonce"]; return info, q

    def cb(self, q, **kw):
        params = {"code": "CODE", "state": q["state"], "client_id": CID, "scope": self.mock.scope}; params.update(kw)
        params = {k: v for k, v in params.items() if v is not None}
        return httpx.get(q["redirect_uri"], params=params, timeout=10)

    def settle(self):
        return wait(lambda: not self.p.status()["login_pending"])

    def exchanges(self):
        return len([c for c in self.mock.calls if c[1] == siwc.TOKEN_URL])


class Loopback(Base):
    def test_idle_preconnect_does_not_block_real_callback(self):
        _, q = self.begin(); port = urlsplit(q["redirect_uri"]).port
        idle = [socket.create_connection(("127.0.0.1", port)) for _ in range(3)]    # browser speculative preconnects: no bytes sent
        try:
            r = self.cb(q)
            self.assertEqual(r.status_code, 200); self.assertTrue(self.settle())
            st = self.p.status(); self.assertTrue(st["connected"] and st["plan_scope"], st); self.assertEqual(st["login_stage"], "done")
        finally:
            for s in idle:
                s.close()

    def test_listener_closes_after_success_and_no_permanent_server(self):
        _, q = self.begin(); port = urlsplit(q["redirect_uri"]).port
        self.assertEqual(self.cb(q).status_code, 200); self.settle()
        self.assertTrue(wait(lambda: port_closed(port), 60))
        self.assertTrue(wait(lambda: not self.p._thread.is_alive(), 40))
        with self.assertRaises(httpx.HTTPError):
            httpx.get(q["redirect_uri"] + "?code=x&state=y", timeout=2)

    def test_replayed_callback_is_not_exchanged_twice(self):
        _, q = self.begin()
        self.assertEqual(self.cb(q).status_code, 200); self.settle()
        n = self.exchanges()
        try:
            self.cb(q)
        except httpx.HTTPError:
            pass
        self.assertEqual(self.exchanges(), n)

    def test_stale_state_ignored_then_real_callback_succeeds(self):
        _, q = self.begin()
        self.assertEqual(self.cb(q, state="STALE-OLD-TAB").status_code, 400)
        self.assertIsNone(self.store.load()); st = self.p.status(); self.assertTrue(st["login_pending"] and st["login_notice"])
        self.assertEqual(self.exchanges(), 0)
        self.assertEqual(self.cb(q).status_code, 200); self.settle(); self.assertTrue(self.p.status()["connected"])

    def test_timeout_reports_port_and_releases_it(self):
        old = siwc.LOGIN_TIMEOUT; siwc.LOGIN_TIMEOUT = 1
        try:
            _, q = self.begin()
        finally:
            siwc.LOGIN_TIMEOUT = old
        port = urlsplit(q["redirect_uri"]).port
        self.assertTrue(self.settle()); st = self.p.status()
        self.assertEqual(st["login_error_class"], "timeout"); self.assertIn(str(port), st["login_error"]); self.assertFalse(st["connected"])
        self.assertTrue(wait(lambda: port_closed(port), 40))

    def test_provider_denial_and_retry(self):
        _, q = self.begin()
        self.assertEqual(self.cb(q, error="access_denied", code=None).status_code, 400); self.settle()
        st = self.p.status(); self.assertEqual(st["login_error_class"], "provider_denied"); self.assertIn("거부", st["login_error"])
        self.assertIsNone(self.store.load())
        _, q2 = self.begin()                                   # retry works, state fresh
        self.assertNotEqual(q["state"], q2["state"]); self.assertEqual(self.cb(q2).status_code, 200); self.settle()
        self.assertTrue(self.p.status()["connected"])

    def test_cancel_releases_port_and_next_attempt_reuses_default_port(self):
        _, q = self.begin(); port = urlsplit(q["redirect_uri"]).port
        self.p.cancel_login(); st = self.p.status(); self.assertFalse(st["login_pending"]); self.assertEqual(st["login_error_class"], "cancelled")
        _, q2 = self.begin()
        self.assertEqual(urlsplit(q2["redirect_uri"]).port, port)          # the cancelled listener really released it (no stale holder)
        self.assertFalse(self.p.status()["login_port_fallback"])

    def test_occupied_default_port_falls_back_with_visible_notice(self):
        blocker = socket.socket(); blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            blocker.bind(("127.0.0.1", siwc.LOOPBACK_PORT)); blocker.listen(1)
        except OSError:
            blocker.close(); self.skipTest("port %d is held by another program on this machine" % siwc.LOOPBACK_PORT)
        try:
            _, q = self.begin(); st = self.p.status()
            self.assertNotEqual(urlsplit(q["redirect_uri"]).port, siwc.LOOPBACK_PORT)
            self.assertTrue(st["login_port_fallback"] and str(siwc.LOOPBACK_PORT) in st["login_notice"])
            self.assertEqual(self.cb(q).status_code, 200); self.settle(); self.assertTrue(self.p.status()["connected"])
        finally:
            blocker.close()

    def test_network_error_during_exchange_is_classified(self):
        def boom(req):
            raise httpx.ConnectError("no route")
        self.p._http = lambda: httpx.Client(transport=httpx.MockTransport(boom))
        _, q = self.begin(); self.assertEqual(self.cb(q).status_code, 400); self.settle()
        st = self.p.status(); self.assertEqual(st["login_error_class"], "network:ConnectError"); self.assertIn("ConnectError", st["login_error"])
        self.assertEqual(st["login_stage"], "failed")

    def test_token_http_error_and_store_failure_are_classified(self):
        self.mock.token_status = 400
        _, q = self.begin(); self.cb(q); self.settle(); self.assertEqual(self.p.status()["login_error_class"], "token_http_400")
        self.mock.token_status = 200

        class Bad(siwc.MemorySecretStore):
            def save(self, r):
                raise OSError("denied")
        self.p.secrets = Bad(); _, q = self.begin(); self.cb(q); self.settle()
        self.assertEqual(self.p.status()["login_error_class"], "store:OSError")

    def test_status_never_contains_secrets_or_urls(self):
        _, q = self.begin(); self.cb(q); self.settle()
        blob = json.dumps(self.p.status()).replace("https://chatgpt.com/settings/usage", "")
        for bad in ("MOCK-ACCESS", "MOCK-REFRESH", "CODE", q["state"], "http://", "https://auth"):
            self.assertNotIn(bad, blob)


@unittest.skipIf(browser_gate is None, "desktop edition archived")
class Bridge(Base):
    """Same in-process ASGI path the packaged EXE uses: the listener must outlive the request that started it."""
    def setUp(self):
        super().setUp()
        import desktop_bridge
        self.opened = []
        browser_gate.install(lambda u: self.opened.append(u) or True)
        siwc._provider = self.p
        self.d = desktop_bridge.Dispatcher()
        self.api = desktop_bridge.DesktopApi(self.d, None)

    def tearDown(self):
        browser_gate.uninstall(); siwc._provider = None
        super().tearDown()

    def call(self, method, path, body=None):
        r = self.d.handle(method, path, "application/json" if body is not None else None, json.dumps(body) if body is not None else None)
        return r["status"], json.loads(r["body_text"] or "null")

    def test_listener_outlives_bridge_request_and_connects(self):
        s, b = self.call("POST", "/api/siwc/connect", {}); self.assertEqual(s, 200)
        self.assertEqual(self.api.open_auth_url(b["authorize_url"]), {"opened": True})
        q = qs(b["authorize_url"]); self.mock.nonce = q["nonce"]
        time.sleep(1.2)                                         # the originating request is long gone (worker thread returned)
        s, st = self.call("GET", "/api/siwc/status"); self.assertTrue(st["login_pending"] and st["login_stage"] == "waiting")
        self.assertEqual(self.cb(q).status_code, 200)
        self.assertTrue(wait(lambda: not self.call("GET", "/api/siwc/status")[1]["login_pending"]))
        s, st = self.call("GET", "/api/siwc/status"); self.assertTrue(st["connected"] and st["plan_scope"], st)
        self.assertTrue(wait(lambda: port_closed(urlsplit(q["redirect_uri"]).port), 60))

    def test_launch_failure_is_reported_and_retry_works(self):
        s, b = self.call("POST", "/api/siwc/connect", {})
        def fail(u):
            raise OSError("no handler")
        browser_gate.uninstall(); browser_gate.install(fail)
        self.assertEqual(self.api.open_auth_url(b["authorize_url"]), {"opened": False, "reason": "launch_failed:OSError"})
        self.assertEqual(self.api.open_auth_url("https://auth.openai.com/other"), {"opened": False, "reason": "not_issued"})
        browser_gate.uninstall(); browser_gate.install(lambda u: self.opened.append(u) or True)
        self.assertEqual(self.api.open_auth_url(b["authorize_url"])["opened"], True)       # explicit reopen of the same issued URL
        q = qs(b["authorize_url"]); self.mock.nonce = q["nonce"]; self.assertEqual(self.cb(q).status_code, 200)
        self.assertTrue(wait(lambda: self.call("GET", "/api/siwc/status")[1]["connected"]))

    def test_gate_still_rejects_arbitrary_urls(self):
        s, b = self.call("POST", "/api/siwc/connect", {})
        for bad in ("https://evil.example/?x", b["authorize_url"].replace("auth.openai.com", "auth.openai.com.evil.test"),
                    b["authorize_url"] + "&x=1", "file:///C:/Windows/System32/calc.exe"):
            self.assertFalse(self.api.open_auth_url(bad)["opened"])
        self.assertEqual(self.opened, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
