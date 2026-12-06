"""SIWC registration / session persistence lifecycle (ST-SIWC-REGISTRATION-LIFECYCLE-20261206).

100% synthetic: a fake Windows Credential Manager API injected into WindowsCredentialStore (the real store is never touched),
httpx.MockTransport instead of auth.openai.com (the mock ISSUES A NEW CLIENT FOR EVERY dynamic_agent_client AUTHORIZATION, like the
real provider, and counts them), a mock browser opener (no real browser). 'Fresh process' = new store + new provider object on the
same fake credential memory.  Registration count is what produces a new 'Developer Study POC' consent mail in real life."""
import json, sys, tempfile, threading, time, unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import testguard  # noqa: F401  isolation first
import httpx
import siwc
from verify_siwc import MockOpenAI, DISC  # noqa: F401

SVC = "SYNTHETIC-TEST/SIWC/v1"


class FakeCredError(Exception):
    def __init__(self, winerror, func="Cred"):
        super().__init__(winerror, func, "synthetic")
        self.winerror = winerror


class FakeWin32Cred:
    """Dict-backed stand-in for win32cred with the real blob limit and the real 'not found' code (1168)."""
    CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE = 1, 2

    def __init__(self):
        self.items, self.writes, self.reads = {}, [], []
        self.fail_read = lambda target: False
        self.fail_write = lambda target: False

    def CredWrite(self, c, flags):
        t = c["TargetName"]
        if self.fail_write(t):
            raise FakeCredError(5, "CredWrite")
        blob = c["CredentialBlob"].encode("utf-16-le")
        if len(blob) > 2560:
            raise FakeCredError(1783, "CredWrite")
        self.items[t] = blob
        self.writes.append(t)

    def CredRead(self, t, typ, flags):
        self.reads.append(t)
        if self.fail_read(t):
            raise FakeCredError(5, "CredRead")
        if t not in self.items:
            raise FakeCredError(1168, "CredRead")
        return {"CredentialBlob": self.items[t]}

    def CredDelete(self, t, typ, flags):
        if t not in self.items:
            raise FakeCredError(1168, "CredDelete")
        del self.items[t]

    def snapshot(self):
        return dict(self.items)


class Provider(MockOpenAI):
    """[MOCK] auth.openai.com that issues a new client per dynamic registration and rejects unknown clients."""
    def __init__(self):
        super().__init__()
        self.registrations = 0
        self.issued = set()
        self.token_forms = []
        self.enter = threading.Event()
        self.gate = None
        self.script = []          # per-exchange overrides: callable(form)->httpx.Response | None

    def issue(self):
        self.registrations += 1
        cid = "oaiapp_SYN%03d" % self.registrations
        self.issued.add(cid)
        return cid

    def handler(self, req):
        u = str(req.url).split("?")[0]
        if u == siwc.TOKEN_URL:
            form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            self.token_forms.append(form)
            if form.get("grant_type") == "authorization_code":
                if form.get("client_id") not in self.issued:
                    return httpx.Response(400, json={"error": "invalid_client"})
                self.aud = form["client_id"]
                self.enter.set()
                if self.gate is not None:
                    self.gate.wait(10)
                if self.script:
                    r = self.script.pop(0)(form)
                    if r is not None:
                        return r
        return super().handler(req)


class World:
    """Credential memory + provider + diag dir that outlive any number of 'processes'."""
    def __init__(self):
        self.api = FakeWin32Cred()
        self.mock = Provider()
        self.tmp = tempfile.TemporaryDirectory()
        self.diag = Path(self.tmp.name) / "siwc_last_login.json"
        self.live = []

    def process(self, **kw):
        p = siwc.SiwcProvider(siwc.WindowsCredentialStore(SVC, api=self.api),
                              http=lambda: httpx.Client(transport=httpx.MockTransport(self.mock.handler)), diag_path=self.diag, **kw)
        self.live.append(p)
        return p

    def authorize(self, p):
        """start_login + the 'browser' (mock opener): returns (query, callback params builder)."""
        info = p.start_login()
        q = {k: v[0] for k, v in parse_qs(urlsplit(info["authorize_url"]).query).items()}
        self.mock.nonce = q["nonce"]
        if q["client_id"] == siwc.FIRST_CLIENT_ID:
            issued = self.mock.issue()          # the provider registers a NEW client on every first-time authorization
            returned = issued
        else:
            self.assertion_known(q["client_id"])
            returned = None                      # docs: reauthorization callback may omit client_id
        return q, returned

    def assertion_known(self, cid):
        if cid not in self.mock.issued:
            raise AssertionError("authorize with unknown client " + cid)

    def callback(self, q, returned, **kw):
        params = {"code": "CODE", "state": q["state"], "scope": self.mock.scope}
        if returned:
            params["client_id"] = returned
        params.update(kw)
        params = {k: v for k, v in params.items() if v is not None}
        return httpx.get(q["redirect_uri"], params=params, timeout=15)

    def run(self, p, **kw):
        q, returned = self.authorize(p)
        r = self.callback(q, returned, **kw)
        self.settle(p)
        return q, r

    def settle(self, p, n=200):
        for _ in range(n):
            if not p.status()["login_pending"]:
                return
            time.sleep(0.03)

    def close(self):
        for p in self.live:
            p.cancel_login()
            if p._thread:
                p._thread.join(3)
        self.tmp.cleanup()


class Base(unittest.TestCase):
    def setUp(self):
        self.w = World()
    def tearDown(self): self.w.close()


class Lifecycle(Base):
    def test_full_registration_then_fresh_process_reuses_client_without_registering(self):
        p1 = self.w.process()
        q, r = self.w.run(p1)
        self.assertEqual(r.status_code, 200)
        self.assertEqual((q["client_id"], q["agent_name_hint"]), (siwc.FIRST_CLIENT_ID, "틈 (Teum)"))
        self.assertTrue(p1.status()["connected"])
        p2 = self.w.process()                                    # fresh process
        st = p2.status()
        self.assertTrue(st["connected"]); self.assertEqual(st["registration"], "registered")
        q2, r2 = self.w.run(p2)                                  # re-login after restart
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(q2["client_id"], "oaiapp_SYN001"); self.assertNotIn("agent_name_hint", q2)
        self.assertEqual(q2["ext_agent_host_id"], q["ext_agent_host_id"])
        self.assertEqual(self.w.mock.registrations, 1)

    def test_exchange_failures_do_not_lose_the_issued_registration(self):
        """THE root-cause defect: every failure after the callback used to drop the freshly issued client_id -> next try registered again."""
        for label, script in (("http500", lambda f: httpx.Response(500, json={})), ("badjson", lambda f: httpx.Response(200, content=b"nope")),
                              ("list", lambda f: httpx.Response(200, json=[1])), ("noid", lambda f: httpx.Response(200, json={"access_token": "a", "refresh_token": "r"}))):
            with self.subTest(label):
                w = World()
                try:
                    p = w.process(); w.mock.script = [script]
                    q, r = w.run(p); self.assertEqual(r.status_code, 400); self.assertFalse(p.status()["connected"])
                    self.assertEqual(p.status()["registration"], "registered")
                    for _ in range(3):                                         # three more retries, one in a fresh process each time
                        q2, r2 = w.run(w.process())
                        self.assertEqual(q2["client_id"], "oaiapp_SYN001")
                    self.assertEqual(w.mock.registrations, 1, label)
                    self.assertTrue(w.process().status()["connected"])
                finally:
                    w.close()

    def test_network_error_and_tls_style_failure_keep_registration(self):
        def boom(req):
            if str(req.url).startswith(siwc.TOKEN_URL):
                raise httpx.ConnectError("synthetic tls")
            return self.w.mock.handler(req)
        p = self.w.process(); p._http = lambda: httpx.Client(transport=httpx.MockTransport(boom))
        q, r = self.w.run(p)
        st = p.status(); self.assertEqual(st["login_error_class"], "network:ConnectError"); self.assertEqual(st["registration"], "registered")
        self.assertIn("새 등록을 만들지 않습니다", st["login_error"])
        q2, r2 = self.w.run(self.w.process()); self.assertEqual(r2.status_code, 200); self.assertEqual(self.w.mock.registrations, 1)

    def test_provider_success_then_local_persistence_failure(self):
        """Tokens issued, local save of the session record fails: nothing connected, registration kept, retry reuses it."""
        api = self.w.api
        api.fail_write = lambda t: t == SVC + "/n"            # session commit marker cannot be written
        p = self.w.process(); q, r = self.w.run(p)
        self.assertEqual(r.status_code, 400)
        st = p.status()
        self.assertFalse(st["connected"]); self.assertTrue(st["login_error"]); self.assertEqual(st["login_error_class"], "store:unavailable")
        self.assertEqual(st["registration"], "registered")
        api.fail_write = lambda t: False
        q2, r2 = self.w.run(self.w.process())
        self.assertEqual((r2.status_code, q2["client_id"]), (200, "oaiapp_SYN001")); self.assertEqual(self.w.mock.registrations, 1)

    def test_session_saved_but_not_readable_is_not_reported_as_connected(self):
        """Read-back after save: a record a fresh process could not read must be an explicit error, never a silent 'disconnected'."""
        api = self.w.api
        api.fail_read = lambda t: t == SVC + "/c0" and any(w.endswith("/n") for w in api.writes)
        p = self.w.process(); q, r = self.w.run(p)
        st = p.status()
        self.assertFalse(st["connected"]); self.assertEqual(st["login_error_class"], "store:unavailable"); self.assertTrue(st["login_error"])
        self.assertEqual(st["storage_state"], "unavailable"); self.assertTrue(st["storage_error"])

    def test_registration_survives_when_session_record_is_corrupt(self):
        p = self.w.process(); self.w.run(p)
        self.w.api.items[SVC + "/c0"] = "{garbage".encode("utf-16-le")   # damage the session record only
        p2 = self.w.process(); st = p2.status()
        self.assertFalse(st["connected"]); self.assertEqual(st["storage_state"], "corrupt"); self.assertEqual(st["registration"], "registered")
        q, r = self.w.run(p2)                                             # allowed: registration known, session tokens unusable anyway
        self.assertEqual((r.status_code, q["client_id"]), (200, "oaiapp_SYN001")); self.assertEqual(self.w.mock.registrations, 1)
        self.assertTrue(self.w.process().status()["connected"])


class FailClosed(Base):
    def test_unreadable_store_blocks_first_time_registration(self):
        self.w.api.fail_read = lambda t: True
        p = self.w.process()
        with self.assertRaises(siwc.SiwcError) as cm:
            p.start_login()
        self.assertEqual(cm.exception.code, "store_unavailable"); self.assertIn("새 앱 등록", str(cm.exception))
        self.assertEqual(self.w.mock.registrations, 0); self.assertEqual(self.w.api.writes, [])
        self.assertIsNone(p._server); self.assertFalse(p.status()["login_pending"])
        for _ in range(5):                                               # repeated attempts never register or write
            with self.assertRaises(siwc.SiwcError): p.start_login()
        self.assertEqual((self.w.mock.registrations, self.w.api.writes), (0, []))

    def test_unwritable_store_blocks_before_browser_and_registration(self):
        self.w.api.fail_write = lambda t: True
        p = self.w.process()
        with self.assertRaises(siwc.SiwcError) as cm: p.start_login()
        self.assertEqual(cm.exception.code, "store_unavailable"); self.assertIsNone(p._server)
        self.assertEqual(self.w.mock.registrations, 0)

    def test_corrupt_or_incomplete_records_fail_closed_and_are_never_overwritten(self):
        self.w.api.items[SVC + "/n"] = "2".encode("utf-16-le")           # count says 2 chunks, none exist
        before = self.w.api.snapshot()
        p = self.w.process()
        with self.assertRaises(siwc.SiwcError) as cm: p.start_login()
        self.assertEqual(cm.exception.code, "store_corrupt"); self.assertIn("덮어쓰지 않았", str(cm.exception))
        self.assertEqual(self.w.api.snapshot(), before); self.assertEqual(self.w.api.writes, [])
        for bad in ("abc", "0", "999"):
            self.w.api.items[SVC + "/n"] = bad.encode("utf-16-le")
            with self.assertRaises(siwc.SiwcError): self.w.process().start_login()
        self.w.api.items[SVC + "/n"] = "1".encode("utf-16-le"); self.w.api.items[SVC + "/c0"] = "{not json".encode("utf-16-le")
        with self.assertRaises(siwc.SiwcError) as cm: self.w.process().start_login()
        self.assertEqual(cm.exception.code, "store_corrupt")
        self.assertEqual(self.w.mock.registrations, 0)

    def test_corrupt_registration_record_fails_closed(self):
        self.w.api.items[SVC + "/reg"] = '{"host_id":"","client_id":"x"}'.encode("utf-16-le")
        before = self.w.api.snapshot()
        with self.assertRaises(siwc.SiwcError) as cm: self.w.process().start_login()
        self.assertEqual(cm.exception.code, "store_corrupt"); self.assertEqual(self.w.api.snapshot(), before)

    def test_status_never_raises_on_store_errors(self):
        self.w.api.fail_read = lambda t: True
        st = self.w.process().status()
        self.assertEqual((st["connected"], st["storage_state"], st["registration"]), (False, "unavailable", "unreadable")); self.assertTrue(st["storage_error"])

    def test_not_found_vs_access_denied_are_distinguished_by_the_adapter(self):
        s = siwc.WindowsCredentialStore(SVC, api=self.w.api)
        self.assertIsNone(s.load()); self.assertIsNone(s.load_registration())
        self.w.api.fail_read = lambda t: True
        with self.assertRaises(siwc.SecretStoreError) as cm: s.load()
        self.assertEqual(cm.exception.kind, "unavailable")


class Legacy(Base):
    def legacy_record(self, with_tokens=True):
        rec = {"client_id": "oaiapp_LEGACY1", "host_id": "urn:uuid:11111111-1111-4111-8111-111111111111", "issuer": siwc.ISSUER,
               "subject": "sub-1", "email": "legacy@example.invalid", "scopes": siwc.SCOPES.split(),
               "id_token": "x", "access_token": "LEGACY-ACCESS", "refresh_token": "LEGACY-REFRESH", "expires_at": int(time.time()) + 3600,
               "model": "m-a", "welcomed": True}
        if not with_tokens:
            rec = {k: rec[k] for k in ("client_id", "host_id", "issuer", "subject", "email", "model", "welcomed")}
        data = json.dumps(rec, separators=(",", ":")); ch = [data[i:i + 1000] for i in range(0, len(data), 1000)]
        for i, c in enumerate(ch): self.w.api.items[f"{SVC}/c{i}"] = c.encode("utf-16-le")
        self.w.api.items[SVC + "/n"] = str(len(ch)).encode("utf-16-le")
        return rec

    def test_legacy_single_record_is_read_and_its_client_reused(self):
        rec = self.legacy_record(); legacy_before = {k: v for k, v in self.w.api.items.items()}
        self.w.mock.issued.add(rec["client_id"])
        p = self.w.process(); st = p.status()
        self.assertTrue(st["connected"]); self.assertEqual((st["registration"], st["email"], st["model"]), ("registered", rec["email"], "m-a"))
        q, returned = self.w.authorize(p)
        self.assertEqual((q["client_id"], q["ext_agent_host_id"]), (rec["client_id"], rec["host_id"])); self.assertNotIn("agent_name_hint", q)
        for k, v in legacy_before.items(): self.assertEqual(self.w.api.items[k], v)          # legacy record untouched (additive migration only)
        self.assertEqual(json.loads(self.w.api.items[SVC + "/reg"].decode("utf-16-le"))["client_id"], rec["client_id"])
        self.assertEqual(self.w.mock.registrations, 0)

    def test_legacy_disconnected_record_without_tokens_still_pins_client(self):
        rec = self.legacy_record(with_tokens=False); self.w.mock.issued.add(rec["client_id"])
        p = self.w.process(); self.assertFalse(p.status()["connected"])
        q, r = self.w.run(p); self.assertEqual((r.status_code, q["client_id"]), (200, rec["client_id"])); self.assertEqual(self.w.mock.registrations, 0)

    def test_rollback_compatibility_new_session_record_keeps_legacy_fields(self):
        """Old code only reads <svc>/n + c<i> with client_id/host_id inside: the new code still writes exactly that layout."""
        self.w.run(self.w.process())
        n = int(self.w.api.items[SVC + "/n"].decode("utf-16-le"))
        rec = json.loads("".join(self.w.api.items[f"{SVC}/c{i}"].decode("utf-16-le") for i in range(n)))
        self.assertEqual((rec["client_id"], rec["access_token"] != ""), ("oaiapp_SYN001", True)); self.assertIn("host_id", rec)

    def test_atomic_registration_record_is_a_single_write(self):
        self.w.run(self.w.process())
        self.assertGreaterEqual(self.w.api.writes.count(SVC + "/reg"), 3)   # pending host id, issued client, confirmed -- each ONE credential write
        self.assertLess(len(self.w.api.items[SVC + "/reg"]), 2560)


class Races(Base):
    def test_cancel_during_inflight_exchange_stores_nothing_but_keeps_registration(self):
        self.w.mock.gate = threading.Event()
        p = self.w.process(); q, returned = self.w.authorize(p)
        res = {}
        t = threading.Thread(target=lambda: res.update(r=self.w.callback(q, returned))); t.start()
        self.assertTrue(self.w.mock.enter.wait(10))
        p.cancel_login()                                           # cancel while the token exchange is in flight
        self.w.mock.gate.set(); t.join(15)
        st = p.status()
        self.assertFalse(st["connected"]); self.assertEqual(st["login_stage"], "cancelled"); self.assertFalse(st["login_pending"])
        self.assertEqual(st["registration"], "registered")
        self.assertFalse(any(k.startswith(SVC + "/c") for k in self.w.api.items))
        self.w.mock.gate = None; self.w.mock.enter.clear()
        q2, r2 = self.w.run(self.w.process())
        self.assertEqual((r2.status_code, q2["client_id"]), (200, "oaiapp_SYN001")); self.assertEqual(self.w.mock.registrations, 1)

    def test_new_login_supersedes_inflight_one_which_can_no_longer_commit(self):
        self.w.mock.gate = threading.Event()
        p = self.w.process(); q, returned = self.w.authorize(p)
        t = threading.Thread(target=lambda: self.w.callback(q, returned)); t.start()
        self.assertTrue(self.w.mock.enter.wait(10))
        info = p.start_login()                                     # user clicks "connect" again while the first exchange is in flight
        self.w.mock.gate.set(); t.join(15)
        self.assertFalse(p.status()["connected"])                  # the superseded attempt did not commit
        q2 = {k: v[0] for k, v in parse_qs(urlsplit(info["authorize_url"]).query).items()}
        self.assertEqual(q2["client_id"], "oaiapp_SYN001")         # the new attempt reuses the registration persisted at the first callback
        self.assertEqual(self.w.mock.registrations, 1)

    def test_stale_or_wrong_state_never_exchanges_and_keeps_pending(self):
        p = self.w.process(); q, returned = self.w.authorize(p)
        r = httpx.get(q["redirect_uri"], params={"code": "C", "state": "WRONG", "client_id": "oaiapp_EVIL"}, timeout=10)
        self.assertEqual(r.status_code, 400); self.assertTrue(p.status()["login_pending"]); self.assertEqual(self.w.mock.token_forms, [])
        reg = json.loads(self.w.api.items[SVC + "/reg"].decode("utf-16-le")); self.assertIsNone(reg["client_id"])   # foreign client_id not adopted
        self.assertEqual(self.w.callback(q, returned).status_code, 200)

    def test_invalid_issued_client_ids_are_not_persisted(self):
        for bad in (None, "dynamic_agent_client", "x", "a b", "oaiapp_" + "A" * 200):
            with self.subTest(bad=bad):
                w = World()
                try:
                    p = w.process(); q, returned = w.authorize(p)
                    r = w.callback(q, None, **({"client_id": bad} if bad else {}))
                    w.settle(p)
                    self.assertEqual(r.status_code, 400); self.assertEqual(p.status()["login_error_class"], "no_client_id")
                    self.assertIsNone(json.loads(w.api.items[SVC + "/reg"].decode("utf-16-le"))["client_id"]); self.assertEqual(w.mock.token_forms, [])
                finally:
                    w.close()

    def test_registration_save_failure_after_consent_stops_before_exchange(self):
        p = self.w.process(); q, returned = self.w.authorize(p)     # pending host id already persisted (store was writable)
        self.w.api.fail_write = lambda t: t == SVC + "/reg"
        r = self.w.callback(q, returned); self.w.settle(p)
        st = p.status(); self.assertEqual((r.status_code, st["login_error_class"]), (400, "store_registration")); self.assertEqual(self.w.mock.token_forms, [])
        self.assertIn("다시 시도하지 마세요", st["login_error"])


class Validation(Base):
    def test_id_token_and_scope_validation_still_enforced_and_registration_kept(self):
        cases = (("aud", dict(aud="someone_else")), ("scope", dict(scope="openid profile email offline_access resource.invoke")),
                 ("nonce", dict(nonce="attacker")))
        for label, kw in cases:
            with self.subTest(label):
                w = World()
                try:
                    p = w.process(); q, returned = w.authorize(p)
                    if "aud" in kw:
                        w.mock.script = [lambda f: (setattr(w.mock, "aud", "someone_else"), None)[1]]
                    if "scope" in kw: w.mock.scope = kw["scope"]
                    if "nonce" in kw: w.mock.nonce = kw["nonce"]
                    r = w.callback(q, returned); w.settle(p)
                    self.assertEqual(r.status_code, 400); self.assertFalse(p.status()["connected"])
                    self.assertFalse(any(k.startswith(SVC + "/c") for k in w.api.items))      # never stored
                    self.assertEqual(p.status()["registration"], "registered")
                finally:
                    w.close()

    def test_bad_expires_in_is_rejected_not_crashing(self):
        for v in ("soon", -5, 0, None, [1], 10 ** 12):
            with self.subTest(v=v):
                w = World()
                try:
                    orig = w.mock.handler
                    def h(req, orig=orig, v=v):
                        resp = orig(req)
                        if str(req.url).startswith(siwc.TOKEN_URL) and resp.status_code == 200:
                            d = json.loads(resp.content); d["expires_in"] = v; return httpx.Response(200, json=d)
                        return resp
                    p = w.process(); p._http = lambda: httpx.Client(transport=httpx.MockTransport(h))
                    q, r = w.run(p)
                    self.assertEqual(r.status_code, 400); self.assertEqual(p.status()["login_error_class"], "token_expires"); self.assertFalse(p.status()["connected"])
                finally:
                    w.close()


class Diagnostics(Base):
    def test_failure_diagnostics_survive_reload_and_restart_and_are_sanitized(self):
        self.w.mock.script = [lambda f: httpx.Response(500, json={})]
        p = self.w.process(); q, r = self.w.run(p)
        for proc in (p, self.w.process()):                              # same process (UI reload) and a fresh process (app reopen)
            st = proc.status()
            self.assertFalse(st["connected"]); self.assertEqual(st["login_error_class"], "token_http_500")
            self.assertEqual(st["login_failed_stage_label"], siwc.STAGE_LABELS["exchange"]); self.assertTrue(st["login_error"])
        blob = json.dumps(self.w.process().status()) + self.w.diag.read_text(encoding="utf-8")
        for bad in ("CODE", q["state"], q["nonce"], q["code_challenge"], "http://", "https://auth", "MOCK-ACCESS", "MOCK-REFRESH", "mock@example.com", "oaiapp_"):
            self.assertNotIn(bad, blob.replace("https://chatgpt.com/settings/usage", ""))

    def test_success_clears_stale_failure_and_connected_comes_only_from_store(self):
        self.w.mock.script = [lambda f: httpx.Response(500, json={})]
        self.w.run(self.w.process()); self.w.run(self.w.process())
        st = self.w.process().status(); self.assertTrue(st["connected"]); self.assertNotIn("login_error_class", st)
        self.assertTrue(self.w.process().status()["connected"])
        self.w.api.fail_read = lambda t: True                          # store becomes unreadable -> UI must not claim connected
        st = self.w.process().status(); self.assertFalse(st["connected"]); self.assertEqual(st["storage_state"], "unavailable")

    def test_cancel_is_recorded_and_diag_file_is_written_atomically(self):
        p = self.w.process(); self.w.authorize(p); p.cancel_login()
        d = json.loads(self.w.diag.read_text(encoding="utf-8")); self.assertEqual((d["state"], d["error_class"]), ("cancelled", "cancelled"))
        self.assertFalse(list(self.w.diag.parent.glob("*.tmp")))
        self.w.diag.write_text("{broken", encoding="utf-8")
        self.assertFalse(self.w.process().status()["connected"])      # unreadable diag file never breaks status


class Branding(Base):
    def test_display_name_only_on_first_registration_and_existing_clients_are_not_renamed(self):
        self.assertEqual(siwc.AGENT_NAME, "틈 (Teum)")
        p = self.w.process(); q, r = self.w.run(p); self.assertEqual(q["agent_name_hint"], "틈 (Teum)")
        info = self.w.process().start_login()
        self.assertNotIn("agent_name_hint", parse_qs(urlsplit(info["authorize_url"]).query))
        w2 = World()
        try:
            self.assertIn("agent_name_hint=%ED%8B%88+%28Teum%29", w2.process().start_login()["authorize_url"])   # fresh store => first-time registration
        finally:
            w2.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
