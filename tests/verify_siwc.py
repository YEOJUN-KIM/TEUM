"""SIWC checks. EVERYTHING that talks to OpenAI here is a MOCK (httpx.MockTransport + a locally generated RSA key).
No real OpenAI/ChatGPT request is made, no real account is used. Only the loopback listener and the real
Windows Credential Manager (dummy data under a unique throwaway service name) are exercised for real."""
import json, sys, tempfile, time, unittest, uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import testguard  # isolation first
import httpx, jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import siwc, server
from store import Store, ROOT, APP

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())); JWK.update(kid="k1", alg="RS256", use="sig")
CID = "oaiapp_MOCKCLIENT"
DISC = {"issuer": siwc.ISSUER, "authorization_endpoint": siwc.AUTHORIZE_URL, "token_endpoint": siwc.TOKEN_URL,
        "revocation_endpoint": siwc.ISSUER + "/api/accounts/oauth/revoke", "jwks_uri": siwc.ISSUER + "/.well-known/jwks.json"}

class MockOpenAI:
    """[MOCK] stands in for auth.openai.com and api.openai.com."""
    def __init__(self):
        self.calls = []; self.nonce = None; self.aud = CID; self.scope = siwc.SCOPES; self.responses = []
        self.revoke_status = 200; self.token_status = 200
    def idtoken(self):
        return jwt.encode({"iss": siwc.ISSUER, "aud": self.aud, "sub": "sub-1", "email": "mock@example.com",
                           "exp": int(time.time()) + 600, "nonce": self.nonce}, KEY, algorithm="RS256", headers={"kid": "k1"})
    def handler(self, req: httpx.Request):
        u = str(req.url).split("?")[0]; self.calls.append((req.method, u))
        if u.endswith("openid-configuration"): return httpx.Response(200, json=DISC)
        if u.endswith("jwks.json"): return httpx.Response(200, json={"keys": [JWK]})
        if u == siwc.TOKEN_URL:
            form = parse_qs(req.content.decode())
            self.last_token_form = {k: v[0] for k, v in form.items()}
            if self.token_status != 200: return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "MOCK-ACCESS", "refresh_token": "MOCK-REFRESH", "id_token": self.idtoken(),
                                             "token_type": "Bearer", "expires_in": 3600, "scope": self.scope})
        if u.endswith("/oauth/revoke"): return httpx.Response(self.revoke_status)
        if u == siwc.MODELS_URL:
            return httpx.Response(200, json={"models": [{"slug": "m-a", "display_name": "Model A", "visibility": "list"},
                                                         {"slug": "hidden", "visibility": "hide"}]})
        if u == siwc.RESPONSES_URL:
            self.last_body = json.loads(req.content)
            return self.responses.pop(0)
        raise AssertionError("unexpected network call to " + u)
    def n_inference(self): return len([c for c in self.calls if c[1] == siwc.RESPONSES_URL])

PK = {"question": "Q?", "rubric": "R", "answer": "A"}

def sse(*events):
    return httpx.Response(200, content="".join("data: " + json.dumps(e) + "\n\n" for e in events).encode(),
                          headers={"content-type": "text/event-stream"})

def ok_events(aid, level=3):
    txt = json.dumps({"level": level, "feedback": "근거"}, ensure_ascii=False)
    return sse({"type": "response.output_text.delta", "delta": txt[:10]}, {"type": "response.output_text.delta", "delta": txt[10:]},
               {"type": "response.completed"})

def drive_login(p, mock, **cb):
    """Real loopback listener; the 'browser' is a plain GET issued by the test (no browser automation of OpenAI)."""
    info = p.start_login(); q = {k: v[0] for k, v in parse_qs(urlsplit(info["authorize_url"]).query).items()}
    mock.nonce = q["nonce"]
    params = {"code": "CODE", "state": q["state"], "client_id": CID, "scope": mock.scope}; params.update(cb)
    params = {k: v for k, v in params.items() if v is not None}
    r = httpx.get(q["redirect_uri"] + "?" + "&".join(f"{k}={v}" for k, v in params.items()))
    for _ in range(50):
        if not p.status()["login_pending"]: break
        time.sleep(0.05)
    return info, q, r

def mk(mock, store):
    return siwc.SiwcProvider(store, http=lambda: httpx.Client(transport=httpx.MockTransport(mock.handler)))

class Siwc(unittest.TestCase):
    def setUp(self):
        self.mock = MockOpenAI(); self.store = siwc.MemorySecretStore(); self.p = mk(self.mock, self.store)
    def tearDown(self): self.p.cancel_login()

    def test_authorize_url_and_full_login(self):
        info, q, r = drive_login(self.p, self.mock)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(info["authorize_url"].startswith(siwc.AUTHORIZE_URL + "?"))
        self.assertEqual(q["client_id"], "dynamic_agent_client"); self.assertEqual(q["agent_name_hint"], siwc.AGENT_NAME)
        self.assertEqual((q["code_challenge_method"], q["response_type"], q["resource"], q["scope"]), ("S256", "code", siwc.RESOURCE, siwc.SCOPES))
        self.assertTrue(q["redirect_uri"].startswith("http://127.0.0.1:")); self.assertTrue(q["redirect_uri"].endswith("/auth/callback"))
        self.assertTrue(q["ext_agent_host_id"].startswith("urn:uuid:"))
        for k in ("state", "nonce", "code_challenge"): self.assertTrue(q[k])
        f = self.mock.last_token_form
        self.assertEqual((f["client_id"], f["grant_type"], f["resource"]), (CID, "authorization_code", siwc.RESOURCE)); self.assertIn("code_verifier", f)
        st = self.p.status(); self.assertTrue(st["connected"] and st["plan_scope"]); self.assertEqual(st["email"], "mock@example.com")
        self.assertNotIn("MOCK-ACCESS", json.dumps(st)); self.assertNotIn("MOCK-REFRESH", json.dumps(st))
        info2 = self.p.start_login(); q2 = {k: v[0] for k, v in parse_qs(urlsplit(info2["authorize_url"]).query).items()}
        self.assertEqual(q2["client_id"], CID); self.assertNotIn("agent_name_hint", q2); self.assertEqual(q2["ext_agent_host_id"], q["ext_agent_host_id"])

    def _rejected(self, **kw):
        for k in ("aud", "scope"):
            if k in kw: setattr(self.mock, k, kw.pop(k))
        _, _, r = drive_login(self.p, self.mock, **kw)
        self.assertEqual(r.status_code, 400); self.assertFalse(self.p.status()["connected"]); self.assertIsNone(self.store.load())
        self.assertTrue(self.p.status()["login_error"])

    def test_wrong_state(self):
        # a callback with a foreign/stale state is never exchanged, and no tokens are stored; the live login is NOT killed by it
        info = self.p.start_login(); q = {k: v[0] for k, v in parse_qs(urlsplit(info["authorize_url"]).query).items()}
        r = httpx.get(q["redirect_uri"] + f"?code=C&state=WRONG&client_id={CID}")
        self.assertEqual(r.status_code, 400); self.assertIsNone(self.store.load())
        st = self.p.status(); self.assertTrue(st["login_pending"]); self.assertTrue(st["login_notice"])
        self.assertFalse([c for c in self.mock.calls if c[1] == siwc.TOKEN_URL])
    def test_access_denied(self): self._rejected(error="access_denied", code=None)
    def test_wrong_audience(self): self._rejected(aud="someone_else")
    def test_missing_plan_scope(self): self._rejected(scope="openid profile email offline_access resource.invoke")
    def test_missing_client_id(self): self._rejected(client_id=None)
    def test_dynamic_client_id_not_accepted(self): self._rejected(client_id="dynamic_agent_client")
    def test_token_exchange_failure(self): self.mock.token_status = 400; self._rejected()

    def test_nonce_mismatch(self):
        info = self.p.start_login(); q = {k: v[0] for k, v in parse_qs(urlsplit(info["authorize_url"]).query).items()}
        self.mock.nonce = "attacker-nonce"
        r = httpx.get(q["redirect_uri"] + f"?code=C&state={q['state']}&client_id={CID}")
        self.assertEqual(r.status_code, 400); self.assertIsNone(self.store.load())

    def test_unsigned_or_wrong_key_id_token_rejected(self):
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.mock.idtoken = lambda: jwt.encode({"iss": siwc.ISSUER, "aud": CID, "sub": "s", "exp": int(time.time()) + 600,
                                                "nonce": self.mock.nonce}, other, algorithm="RS256", headers={"kid": "k1"})
        self._rejected()

    def test_listener_closes_after_success(self):
        _, q, _ = drive_login(self.p, self.mock)
        time.sleep(1.5)  # listener loop exits and closes its socket
        with self.assertRaises(httpx.HTTPError): httpx.get(q["redirect_uri"] + "?code=x&state=y")

    def _connect(self):
        drive_login(self.p, self.mock); self.p.set_model("m-a")

    def test_models_filter_and_grade_success_no_retry(self):
        self._connect()
        self.assertEqual(self.p.models(), [{"slug": "m-a", "display_name": "Model A"}])
        self.mock.responses = [ok_events("A1", 4)]
        g = self.p.grade(PK, "m-a")
        self.assertEqual((g.level, g.feedback), (4, "근거")); self.assertEqual(self.p.inference_calls, 1)
        b = self.mock.last_body
        self.assertIs(b["store"], False); self.assertIs(b["stream"], True)
        for banned in ("temperature", "max_output_tokens", "previous_response_id", "metadata", "user", "tools"): self.assertNotIn(banned, b)
        self.assertEqual(b["input"][0]["role"], "user")

    def test_grade_failures_never_retry(self):
        self._connect()
        cases = [httpx.Response(429, json={"error": {"code": "subscription_sharing_usage_limit_exceeded"}}),
                 sse({"type": "response.failed", "response": {"error": {"code": "subscription_sharing_usage_unavailable"}}}),
                 sse({"type": "response.output_text.delta", "delta": "{}"}),
                 sse({"type": "response.output_text.delta", "delta": "not json"}, {"type": "response.completed"}),
                 sse({"type": "response.output_text.delta", "delta": json.dumps({"attempt_id": "OTHER", "level": 3, "feedback": "x"})}, {"type": "response.completed"}),
                 sse({"type": "response.output_text.delta", "delta": json.dumps({"level": 3, "feedback": "x", "extra": 1})}, {"type": "response.completed"}),
                 sse({"type": "response.output_text.delta", "delta": json.dumps({"level": 5, "feedback": "x"})}, {"type": "response.completed"}),
                 sse({"type": "response.output_text.delta", "delta": json.dumps({"level": True, "feedback": "x"})}, {"type": "response.completed"})]
        for resp in cases:
            before, n = self.p.inference_calls, self.mock.n_inference()
            self.mock.responses = [resp]
            with self.assertRaises(siwc.SiwcError): self.p.grade(PK, "m-a")
            self.assertEqual(self.p.inference_calls, before + 1); self.assertEqual(self.mock.n_inference(), n + 1)

    def test_refresh_then_disconnect(self):
        self._connect(); rec = self.store.load(); rec["expires_at"] = int(time.time()) - 5; self.store.save(rec)
        self.mock.responses = [ok_events("A1")]
        self.p.grade(PK, "m-a")
        self.assertEqual(self.mock.last_token_form["grant_type"], "refresh_token"); self.assertEqual(self.mock.last_token_form["client_id"], CID)
        r = self.p.disconnect(); self.assertTrue(r["revoked"])
        rec = self.store.load(); self.assertNotIn("access_token", rec); self.assertNotIn("refresh_token", rec); self.assertEqual(rec["client_id"], CID)
        self.assertFalse(self.p.status()["connected"])
        self.mock.revoke_status = 500; drive_login(self.p, self.mock)
        r = self.p.disconnect(); self.assertFalse(r["revoked"]); self.assertTrue(r["message"]); self.assertFalse(self.p.status()["connected"])

    def test_not_connected_blocks_inference(self):
        with self.assertRaises(siwc.SiwcError): self.p.grade(PK, "m")
        self.assertEqual(self.mock.calls, [])

class GradingRubric(unittest.TestCase):
    def test_input_has_no_attempt_id_and_isolates_answer(self):
        import bench_siwc, grading
        for c in bench_siwc.load_cases():
            t = grading.build_input(bench_siwc.packet(c))
            self.assertNotIn("attempt_id", t.replace(json.dumps(c["answer"], ensure_ascii=False), ""))  # (injection answers may mention it)
            self.assertIn("질문과 무관한 항목", t)  # no penalty for unrelated omissions
            self.assertIn(json.dumps(c["answer"], ensure_ascii=False), t)  # answer only as JSON-escaped data

    def test_schema_and_strict_parse(self):
        import grading
        s = grading.GRADE_SCHEMA
        self.assertEqual(set(s["required"]), {"level", "feedback"}); self.assertIs(s["additionalProperties"], False)
        self.assertNotIn("attempt_id", s["properties"])
        self.assertEqual(grading.parse_grade('```json\n{"level":2,"feedback":"f"}\n```'), (2, "f"))
        self.assertEqual(grading.parse_grade('{"attempt_id":"A","level":2,"feedback":"f"}', "A"), (2, "f"))
        for bad in ('{"attempt_id":"B","level":2,"feedback":"f"}', '{"level":2}', '{"level":"2","feedback":"f"}', "x", "[1]"):
            with self.assertRaises(grading.GradeFormatError): grading.parse_grade(bad, "A")

    def test_default_model_and_automatic_strict_schema(self):
        mock = MockOpenAI(); p = mk(mock, siwc.MemorySecretStore()); drive_login(p, mock)
        st = p.status(); self.assertEqual((st["model"], st["model_source"]), ("gpt-6-luna", "default")); self.assertTrue(st["strict_schema"])
        p.set_model("m-a"); st = p.status(); self.assertEqual((st["model"], st["model_source"], st["strict_schema"]), ("m-a", "user", False))
        p.structured_output = None
        for m, strict in (("gpt-6-luna", True), ("gpt-6.2-sol", True), ("m-a", False)):
            mock.responses = [ok_events("A1")]; p.grade(PK, m)
            self.assertEqual("text" in mock.last_body, strict, m)
        p.cancel_login()

    def test_structured_output_is_opt_in(self):
        mock = MockOpenAI(); p = mk(mock, siwc.MemorySecretStore()); drive_login(p, mock); p.set_model("m-a")
        mock.responses = [ok_events("A1")]; p.grade(PK, "m-a"); self.assertNotIn("text", mock.last_body)
        p.structured_output = True; mock.responses = [ok_events("A1")]; p.grade(PK, "m-a")
        self.assertIs(mock.last_body["text"]["format"]["strict"], True); self.assertEqual(mock.last_body["text"]["format"]["type"], "json_schema")
        for banned in ("temperature", "max_output_tokens", "previous_response_id", "metadata", "user", "tools"): self.assertNotIn(banned, mock.last_body)
        self.assertNotIn("attempt_id", mock.last_body["input"][0]["content"])
        p.cancel_login()

class Benchmark(unittest.TestCase):
    def test_fixture_valid_diverse_and_identical_inputs(self):
        import bench_siwc
        from collections import Counter
        from content import BY_ID
        cs = bench_siwc.load_cases(); self.assertGreaterEqual(len(cs), 24)
        self.assertEqual(set(Counter(c["expected_level"] for c in cs)), {1, 2, 3, 4})
        tags = {t for c in cs for t in c["tags"]}
        for need in ("injection", "boundary", "partial-credit", "unrelated-omission", "synonym", "misconception"): self.assertIn(need, tags)
        self.assertGreaterEqual(len({c["concept_id"] for c in cs}), 5)
        self.assertEqual(len({c["id"] for c in cs}), len(cs))
        for c in cs:
            self.assertEqual(c["question"], BY_ID[c["concept_id"]][c["kind"]]); self.assertEqual(c["rubric"], BY_ID[c["concept_id"]]["rubric"])
            self.assertTrue(c["rationale"].strip())
        self.assertEqual(bench_siwc.inputs(), bench_siwc.inputs())
        r = bench_siwc.score({c["id"]: c["expected_level"] for c in cs})
        self.assertEqual((r["exact"], r["failed"], r["mismatches"]), (len(cs), 0, []))
        r = bench_siwc.score({c["id"]: max(1, c["expected_level"] - 1) for c in cs}); self.assertGreater(r["harsh"], 0); self.assertEqual(r["lenient"], 0)

class ServerFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="verify-siwc-", dir=ROOT / "data")
        server.store._inst = Store(Path(self.tmp.name) / "t.sqlite3")
        self.mock = MockOpenAI(); self.secrets = siwc.MemorySecretStore(); self.p = mk(self.mock, self.secrets)
        siwc._provider = self.p
        self.c = TestClient(server.app, base_url="http://127.0.0.1")
    def tearDown(self):
        self.p.cancel_login(); siwc._provider = None; server.store._inst = None; self.tmp.cleanup()

    def pending(self, i=0):
        cid = [c["id"] for c in server.store.catalog()][i]
        q = server.store.next_question(True, cid, "written")
        self.assertEqual(self.c.post("/api/answer", json={"attempt_id": q["id"], "answer": "내 답"}).status_code, 200)
        return q["id"]

    def test_status_ui_endpoints_and_grade(self):
        self.assertFalse(self.c.get("/api/siwc/status").json()["connected"])
        self.assertEqual(self.c.post("/api/siwc/grade", json={"attempt_id": "x", "confirm": True}).status_code, 400)
        r = self.c.post("/api/siwc/connect", json={}); self.assertIn("authorize_url", r.json())
        q = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["authorize_url"]).query).items()}; self.mock.nonce = q["nonce"]
        httpx.get(f"{q['redirect_uri']}?code=C&state={q['state']}&client_id={CID}")
        for _ in range(50):
            if self.c.get("/api/siwc/status").json()["connected"]: break
            time.sleep(0.05)
        st = self.c.get("/api/siwc/status").json(); self.assertTrue(st["connected"]); self.assertNotIn("MOCK-", json.dumps(st))
        self.assertEqual(self.c.post("/api/siwc/models", json={}).json()["models"][0]["slug"], "m-a")
        self.assertEqual(self.c.post("/api/siwc/model", json={"model": "m-a"}).status_code, 200)
        aid = self.pending()
        self.assertEqual(self.c.post("/api/siwc/grade", json={"attempt_id": aid, "confirm": False}).status_code, 400)
        self.assertEqual(self.p.inference_calls, 0)
        self.mock.responses = [ok_events(aid, 3)]
        g = self.c.post("/api/siwc/grade", json={"attempt_id": aid, "confirm": True}); self.assertEqual(g.status_code, 200, g.text)
        self.assertEqual(g.json()["level"], 3); self.assertEqual(self.p.inference_calls, 1)
        with server.store.connect() as db:
            self.assertEqual(db.execute("SELECT source FROM attempts WHERE id=?", (aid,)).fetchone()[0], "siwc_chatgpt_plan")
        self.assertEqual(self.c.post("/api/siwc/grade", json={"attempt_id": aid, "confirm": True}).status_code, 400)
        self.assertEqual(self.p.inference_calls, 1)
        aid2 = self.pending(1)  # manual fallback unchanged
        self.assertEqual(self.c.post("/api/evaluation", json={"attempt_id": aid2, "level": 2, "feedback": "수동"}).status_code, 200)
        aid3 = self.pending(2)  # quota failure: stays pending, exactly one request
        self.mock.responses = [httpx.Response(429, json={"error": {"code": "subscription_sharing_usage_limit_exceeded"}})]
        n = self.p.inference_calls
        self.assertEqual(self.c.post("/api/siwc/grade", json={"attempt_id": aid3, "confirm": True}).status_code, 400)
        self.assertEqual(self.p.inference_calls, n + 1)
        self.assertIn(aid3, [x["attempt_id"] for x in self.c.get("/api/pending").json()])
        self.assertEqual(self.c.post("/api/siwc/disconnect", json={}).status_code, 200)
        self.assertEqual(self.c.post("/api/siwc/grade", json={"attempt_id": aid3, "confirm": True}).status_code, 400)

class ServerBinding(ServerFlow):
    def _connect_all(self):
        r = self.c.post("/api/siwc/connect", json={})
        q = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["authorize_url"]).query).items()}; self.mock.nonce = q["nonce"]
        httpx.get(f"{q['redirect_uri']}?code=C&state={q['state']}&client_id={CID}")
        for _ in range(50):
            if self.c.get("/api/siwc/status").json()["connected"]: break
            time.sleep(0.05)
        self.c.post("/api/siwc/model", json={"model": "m-a"})

    def test_model_never_chooses_identity_and_mismatch_is_rejected(self):
        self._connect_all(); a, b = self.pending(0), self.pending(1)
        self.mock.responses = [sse({"type": "response.output_text.delta", "delta": json.dumps({"attempt_id": b, "level": 4, "feedback": "x"})}, {"type": "response.completed"})]
        self.assertEqual(self.c.post("/api/siwc/grade", json={"attempt_id": a, "confirm": True}).status_code, 400)
        self.assertEqual({x["attempt_id"] for x in self.c.get("/api/pending").json()}, {a, b})  # nothing saved
        self.mock.responses = [ok_events(a, 2)]  # no id from the model -> bound to the requested pending attempt
        g = self.c.post("/api/siwc/grade", json={"attempt_id": a, "confirm": True}); self.assertEqual(g.status_code, 200, g.text)
        self.assertEqual({x["attempt_id"] for x in self.c.get("/api/pending").json()}, {b})
        body = self.mock.last_body["input"][0]["content"]; self.assertNotIn(a, body); self.assertNotIn(b, body)

    def test_concurrent_requests_and_graded_midflight_conflict(self):
        import threading
        self._connect_all(); a = self.pending(0)
        gate, entered = threading.Event(), threading.Event(); orig = self.p.grade
        def slow(packet, model):
            entered.set(); gate.wait(5); return orig(packet, model)
        self.p.grade = slow; self.mock.responses = [ok_events(a, 3)]; res = {}
        t = threading.Thread(target=lambda: res.setdefault("r", self.c.post("/api/siwc/grade", json={"attempt_id": a, "confirm": True})))
        t.start(); self.assertTrue(entered.wait(5))
        self.assertEqual(self.c.post("/api/siwc/grade", json={"attempt_id": a, "confirm": True}).status_code, 409)
        self.assertEqual(self.c.post("/api/evaluation", json={"attempt_id": a, "level": 1, "feedback": "수동 먼저"}).status_code, 200)
        gate.set(); t.join(10)
        self.assertEqual(res["r"].status_code, 409)  # a different grade is already stored: must not overwrite
        with server.store.connect() as db:
            row = db.execute("SELECT level,source FROM attempts WHERE id=?", (a,)).fetchone()
        self.assertEqual((row[0], row[1]), (1, "manual_import_unverified")); self.assertEqual(self.mock.n_inference(), 1)

class RealCredentialStore(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_roundtrip_dummy_data_unique_service(self):
        s = siwc.WindowsCredentialStore("StudyPocTest-" + uuid.uuid4().hex)
        try:
            self.assertIsNone(s.load())
            rec = {"access_token": "DUMMY" * 700, "refresh_token": "한글" * 300, "n": 1}  # > 2560 bytes: forces chunking
            s.save(rec); self.assertEqual(s.load(), rec)
            s.save({"a": 1}); self.assertEqual(s.load(), {"a": 1})
        finally:
            s.clear()
        self.assertIsNone(s.load())

class Static(unittest.TestCase):
    def test_no_secret_logging_or_unofficial_endpoints(self):
        src = (APP / "siwc.py").read_text(encoding="utf-8")
        self.assertNotIn("chatgpt.com/backend", src); self.assertNotIn(".codex", src)
        self.assertNotIn("print(", src); self.assertNotIn("import logging", src)

if __name__ == "__main__":
    try: unittest.main(exit=False, verbosity=2)
    finally: testguard.assert_real_db_unchanged(); print("real DB unchanged")
