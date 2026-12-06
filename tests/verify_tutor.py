"""ST-11 tutor / usage / saved-notes checks. EVERY model request here is a MOCK (httpx.MockTransport);
no real OpenAI/ChatGPT request, no real credentials. Temporary DBs only."""
import json
import re
import tempfile
import time
import unittest
from pathlib import Path

import testguard  # isolation first
import httpx
from fastapi.testclient import TestClient
import siwc, server, tutor
from content import BY_ID, THEORY
from store import Store, ROOT, APP, SCHEMA_VERSION


def tearDownModule():
    testguard.assert_real_db_unchanged()


def sse(*events):
    return httpx.Response(200, content="".join("data: " + json.dumps(e) + "\n\n" for e in events).encode(),
                          headers={"content-type": "text/event-stream"})


def completed(usage=True):
    ev = {"type": "response.completed"}
    if usage:
        ev["response"] = {"usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150}}
    return ev


class Mock:
    def __init__(self):
        self.queue, self.bodies, self.calls = [], [], 0

    def handler(self, req):
        u = str(req.url).split("?")[0]
        if u != siwc.RESPONSES_URL:
            raise AssertionError("unexpected network call " + u)
        self.calls += 1
        self.bodies.append(json.loads(req.content))
        return self.queue.pop(0)

    def text(self, t, usage=True):
        self.queue.append(sse({"type": "response.output_text.delta", "delta": t}, completed(usage)))


def connected_store(scopes=None, model="m-a"):
    st = siwc.MemorySecretStore()
    st.save({"client_id": "c", "host_id": "h", "issuer": siwc.ISSUER, "subject": "s", "email": "e@example.com",
             "scopes": scopes or ["openid", siwc.PLAN_SCOPE], "id_token": "x", "access_token": "SECRET-ACCESS-TOKEN",
             "refresh_token": "SECRET-REFRESH", "expires_at": int(time.time()) + 9999, "model": model, "welcomed": True})
    return st


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="verify-tutor-", dir=ROOT / "data")
        server.store._inst = Store(Path(self.tmp.name) / "t.sqlite3")
        self.mock = Mock()
        siwc._provider = siwc.SiwcProvider(connected_store(), http=lambda: httpx.Client(transport=httpx.MockTransport(self.mock.handler)))
        tutor._tutor = tutor.Tutor()
        self.c = TestClient(server.app, base_url="http://127.0.0.1")

    def tearDown(self):
        siwc._provider = None
        server.store._inst = None
        self.tmp.cleanup()

    def ask(self, q="트랜잭션이 뭐예요?", cid="transaction", thread=None, confirm=True):
        return self.c.post("/api/tutor/ask", json={"concept_id": cid, "question": q, "thread_id": thread, "confirm": confirm})


class Sanitize(unittest.TestCase):
    def test_strips_markup_secrets_controls_and_caps(self):
        raw = "안녕 <script>alert(1)</script><b>굵게</b> \x00\x07 [링크](javascript:alert(1)) [ok](https://example.com) " \
              "Bearer abcdefghijklmnop1234 sk-abcdefghijklmnopqrstuv eyJabcdefgh.eyJabcdefgh.sig"
        out = tutor.sanitize(raw)
        for bad in ("<script", "<b>", "\x00", "javascript:", "abcdefghijklmnop1234", "sk-abcdef", "eyJabcdefgh"):
            self.assertNotIn(bad, out)
        self.assertIn("[ok](https://example.com)", out)
        self.assertIn("굵게", out)
        self.assertLessEqual(len(tutor.sanitize("가" * 10000)), tutor.MAX_ANSWER + 1)
        self.assertEqual(tutor.sanitize(None), "")


class Local(Base):
    def test_local_basic_explanations_free(self):
        for topic in tutor.TOPICS:
            r = self.c.post("/api/tutor/local", json={"concept_id": "cors", "topic": topic}).json()
            self.assertEqual((r["source"], r["text"]), ("local", THEORY["cors"][topic]))
        r = self.c.post("/api/tutor/local", json={"concept_id": "cors", "question": "쉽게 설명해 주세요"}).json()
        self.assertEqual((r["topic"], r["source"]), ("easy", "local"))
        self.assertEqual(self.c.post("/api/tutor/local", json={"concept_id": "cors", "question": "예시 알려줘"}).json()["topic"], "example")
        self.assertEqual(self.c.post("/api/tutor/local", json={"concept_id": "nope", "topic": "easy"}).status_code, 409)
        self.assertEqual(self.mock.calls, 0)
        self.assertEqual(self.c.get("/api/usage").json()["total"]["calls"], 0)   # local answers are not model calls


class Ask(Base):
    def test_confirm_required_and_exactly_one_request(self):
        self.assertEqual(self.ask(confirm=False).status_code, 400)
        self.assertEqual(self.c.post("/api/tutor/ask", json={"concept_id": "transaction", "question": "x", "confirm": "yes"}).status_code, 422)
        self.assertEqual(self.mock.calls, 0)
        self.mock.text("트랜잭션은 묶음입니다.")
        r = self.ask()
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.mock.calls, 1)
        j = r.json()
        self.assertEqual((j["source"], j["model"], j["turn"]), ("siwc_chatgpt_plan", "m-a", 1))
        b = self.mock.bodies[0]
        self.assertEqual((b["store"], b["stream"], b["model"]), (False, True, "m-a"))
        self.assertNotIn("max_output_tokens", b)
        self.assertNotIn("tools", b)

    def test_not_connected_never_sends(self):
        siwc._provider = siwc.SiwcProvider(siwc.MemorySecretStore(), http=lambda: httpx.Client(transport=httpx.MockTransport(self.mock.handler)))
        r = self.ask()
        self.assertEqual(r.status_code, 400)
        self.assertIn("연결", r.json()["detail"])
        self.assertEqual(self.mock.calls, 0)

    def test_context_is_bounded_and_credential_free(self):
        self.mock.text("답")
        self.ask(q="가" * 500)
        body = json.dumps(self.mock.bodies[0], ensure_ascii=False)
        sent = self.mock.bodies[0]["input"][0]["content"]
        self.assertLess(len(sent), 4500)
        self.assertIn("트랜잭션", sent)
        for other in ("DNS", "해시 테이블", "경쟁 상태", BY_ID["http"]["note"]):
            self.assertNotIn(other, sent)
        for secret in ("SECRET-ACCESS-TOKEN", "SECRET-REFRESH", "e@example.com"):
            self.assertNotIn(secret, body)
        self.assertEqual(self.ask(q="가" * 501).status_code, 409)             # too long: rejected before any request
        self.assertEqual(self.ask(q="   ").status_code, 409)
        self.assertEqual(self.mock.calls, 1)
        src = Path(tutor.__file__).read_text(encoding="utf-8")
        for forbidden in ("win32cred", "access_token", "refresh_token", "SecretStore", "keyring", "os.environ"):
            self.assertNotIn(forbidden, src)

    def test_output_is_sanitized(self):
        self.mock.text("정답 <img src=x onerror=alert(1)> Bearer abcdefghijklmnopqrstu1234 끝")
        a = self.ask().json()["answer"]
        self.assertNotIn("<img", a)
        self.assertNotIn("abcdefghijklmnopqrstu1234", a)
        self.assertIn("정답", a)

    def test_followup_uses_server_held_history_and_is_not_forgeable(self):
        self.mock.text("첫 답변 본문")
        j1 = self.ask(q="첫 질문입니다").json()
        self.mock.text("둘째 답변")
        j2 = self.ask(q="후속 질문입니다", thread=j1["thread_id"]).json()
        self.assertEqual((j2["thread_id"], j2["turn"]), (j1["thread_id"], 2))
        sent = self.mock.bodies[1]["input"][0]["content"]
        self.assertIn("첫 질문입니다", sent)
        self.assertIn("첫 답변 본문", sent)
        self.assertEqual(self.mock.calls, 2)
        self.assertEqual(self.ask(thread="forged").status_code, 409)             # unknown thread
        self.assertEqual(self.ask(cid="http", thread=j1["thread_id"]).status_code, 409)  # thread bound to its concept
        self.assertEqual(self.c.post("/api/tutor/save", json={"reply_id": "forged"}).status_code, 409)
        self.assertEqual(self.mock.calls, 2)

    def test_history_window_and_thread_cap(self):
        j = None
        for i in range(tutor.MAX_THREAD_TURNS):
            self.mock.text(f"답{i}")
            j = self.ask(q=f"질문{i}", thread=j and j["thread_id"]).json()
        sent = self.mock.bodies[-1]["input"][0]["content"]
        self.assertEqual(sent.count("[이전 질문]"), tutor.MAX_TURNS)
        self.assertNotIn("질문0", sent)
        self.assertEqual(self.ask(q="너무 많음", thread=j["thread_id"]).status_code, 409)
        self.assertEqual(self.mock.calls, tutor.MAX_THREAD_TURNS)

    def test_error_no_retry_no_fallback_and_counted(self):
        self.mock.queue.append(httpx.Response(429, json={"error": {"code": "subscription_sharing_usage_limit_exceeded"}}))
        r = self.ask()
        self.assertEqual(r.status_code, 400)
        self.assertIn("자동으로 재시도하지 않습니다", r.json()["detail"])
        self.assertEqual(self.mock.calls, 1)                                     # exactly one request, no retry
        u = self.c.get("/api/usage").json()
        self.assertEqual((u["by_feature"]["tutor"]["calls"], u["by_feature"]["tutor"]["errors"]), (1, 1))
        self.assertEqual(u["error_codes"], {"subscription_sharing_usage_limit_exceeded": 1})
        self.mock.queue.append(sse({"type": "response.output_text.delta", "delta": "일부"}))      # stream ends without completed
        self.assertEqual(self.ask().status_code, 400)
        self.assertEqual(self.mock.calls, 2)
        self.assertEqual(self.c.get("/api/usage").json()["error_codes"]["incomplete"], 1)

    def test_empty_answer_is_error_not_retried(self):
        self.mock.text("<b></b>")
        self.assertEqual(self.ask().status_code, 400)
        self.assertEqual(self.mock.calls, 1)
        self.assertEqual(self.c.get("/api/usage").json()["error_codes"], {"empty": 1})

    def test_concurrent_request_rejected_while_in_flight(self):
        self.assertTrue(server._grading.acquire(blocking=False))
        try:
            self.assertEqual(self.ask().status_code, 409)
            self.assertEqual(self.mock.calls, 0)
        finally:
            server._grading.release()


class Usage(Base):
    def test_tokens_latency_and_unavailable_metadata(self):
        self.mock.text("a", usage=True)
        self.mock.text("b", usage=False)
        self.ask()
        self.ask(q="NOUSAGE?")
        u = self.c.get("/api/usage").json()
        t = u["by_feature"]["tutor"]
        self.assertEqual((t["calls"], t["ok"], t["errors"]), (2, 2, 0))
        self.assertEqual((t["tokens_reported_calls"], t["tokens_unavailable_calls"], t["total_tokens"]), (1, 1, 150))
        self.assertEqual((t["input_tokens"], t["output_tokens"]), (100, 50))      # unavailable call adds nothing (no estimate)
        self.assertIsNotNone(t["avg_latency_ms"])
        self.assertEqual(u["by_feature"]["grading"]["calls"], 0)
        self.assertEqual(u["scope"], "local_counter")
        self.assertTrue(any("공유" in n for n in u["notes"]))
        self.assertEqual({r["token_meta"] for r in u["recent"]}, {"reported", "unavailable"})
        self.assertEqual(self.c.get("/api/stats").json()["app_ai_calls"], 2)

    def test_grading_calls_are_tracked_separately(self):
        store = server.store
        cid = "http"
        q = store.next_question(True, cid, "written")
        store.answer(q["id"], "멱등성은 같은 요청을 여러 번 보내도 결과가 같다는 뜻입니다.")
        self.mock.text(json.dumps({"level": 3, "feedback": "좋아요"}, ensure_ascii=False))
        r = self.c.post("/api/siwc/grade", json={"attempt_id": q["id"], "confirm": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["source"], "siwc_chatgpt_plan")
        u = self.c.get("/api/usage").json()
        self.assertEqual((u["by_feature"]["grading"]["calls"], u["by_feature"]["grading"]["total_tokens"]), (1, 150))
        self.assertEqual(u["by_feature"]["tutor"]["calls"], 0)
        q2 = store.next_question(True, "index", "written")
        store.answer(q2["id"], "인덱스는 빠른 조회를 돕습니다.")
        self.mock.text("JSON 아님")
        r = self.c.post("/api/siwc/grade", json={"attempt_id": q2["id"], "confirm": True})
        self.assertEqual(r.status_code, 400)
        g = self.c.get("/api/usage").json()["by_feature"]["grading"]
        self.assertEqual((g["calls"], g["errors"]), (2, 1))                       # unparseable reply counted as an error
        self.assertEqual(self.mock.calls, 2)

    def test_no_automatic_limit_or_removal(self):
        for i in range(300):
            server.store.record_usage("tutor", "m", True, 10, {"total_tokens": 1000})
        self.mock.text("여전히 동작")
        self.assertEqual(self.ask().status_code, 200)
        u = self.c.get("/api/usage").json()
        self.assertEqual(u["by_feature"]["tutor"]["calls"], 301)
        self.assertLessEqual(len(u["recent"]), 20)                                # display is bounded; stored rows are not removed
        src = Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn("quota_exceeded_local", src)

    def test_record_usage_validation(self):
        with self.assertRaises(ValueError):
            server.store.record_usage("other", "m", True, 1)
        server.store.record_usage("tutor", "m", True, 5, {"input_tokens": 3, "output_tokens": 4})
        self.assertEqual(server.store.usage_summary()["total"]["total_tokens"], 7)
        server.store.record_usage("tutor", "m", True, 5, {"total_tokens": -1})
        self.assertEqual(server.store.usage_summary()["total"]["tokens_unavailable_calls"], 1)


class Notes(Base):
    def test_explicit_save_per_concept_separate_from_theory(self):
        self.mock.text("저장할 답변")
        j = self.ask(q="질문 A").json()
        self.assertEqual(self.c.get("/api/tutor/notes/transaction").json(), [])   # nothing saved automatically
        n = self.c.post("/api/tutor/save", json={"reply_id": j["reply_id"]}).json()
        self.assertEqual((n["concept_id"], n["question"], n["answer"]), ("transaction", "질문 A", "저장할 답변"))
        again = self.c.post("/api/tutor/save", json={"reply_id": j["reply_id"]}).json()
        self.assertEqual(again["id"], n["id"])                                     # idempotent
        self.assertEqual(len(self.c.get("/api/tutor/notes/transaction").json()), 1)
        self.assertEqual(self.c.get("/api/tutor/notes/http").json(), [])
        d = self.c.get("/api/dictionary/transaction").json()
        self.assertNotIn("저장할 답변", json.dumps(d, ensure_ascii=False))          # theory text is never edited by notes
        self.assertEqual(self.c.get("/api/theory/transaction").json()["summary"], THEORY["transaction"]["summary"])
        self.assertEqual(self.c.post("/api/tutor/notes/delete", json={"note_id": n["id"]}).json(), {"deleted": True})
        self.assertEqual(self.c.get("/api/tutor/notes/transaction").json(), [])
        self.assertEqual(self.c.post("/api/tutor/notes/delete", json={"note_id": n["id"]}).status_code, 409)

    def test_aggregate_notes_for_my_notes_menu(self):
        self.assertEqual(self.c.get("/api/tutor/notes").json(), [])                # clear empty state, read-only
        server.store.add_tutor_note("dns", "q1", "a1")
        server.store.add_tutor_note("transaction", "q2", "a2")
        dup = server.store.add_tutor_note("dns", "q1", "a1")                       # dedupe is unchanged
        rows = self.c.get("/api/tutor/notes").json()
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["concept_id"] for r in rows], ["transaction", "dns"])  # newest first
        self.assertTrue(all(r["concept_title"] and r["category"] for r in rows))
        self.assertEqual(dup["id"], rows[1]["id"])
        self.assertEqual(len(self.c.get("/api/tutor/notes/dns").json()), 1)       # per-concept endpoint untouched

    def test_per_concept_cap(self):
        for i in range(20):
            server.store.add_tutor_note("dns", f"q{i}", f"a{i}")
        with self.assertRaises(ValueError):
            server.store.add_tutor_note("dns", "q-extra", "a")
        server.store.add_tutor_note("http", "q", "a")


class BackupNotes(Base):
    def test_backup_roundtrip_and_old_schema_archive(self):
        import backup, hashlib
        server.store.add_tutor_note("dns", "질문", "답변")
        blob, _, _ = backup.build(server.store, "zip")
        manifest, data = backup.parse_archive(blob)
        self.assertEqual((manifest["schema_version"], len(data["tutor_notes"])), (SCHEMA_VERSION, 1))
        other = Store(Path(self.tmp.name) / "other.sqlite3")
        p = backup.preview(other, blob)
        self.assertEqual(p["merge"]["keep_local"]["report"]["tutor_notes"]["new"], 1)
        backup.apply(other, p["preview_id"], "merge")
        self.assertEqual(other.tutor_notes("dns")[0]["answer"], "답변")
        p = backup.preview(other, blob)
        self.assertEqual(p["merge"]["keep_local"]["report"]["tutor_notes"]["duplicate"], 1)
        # a schema-2 archive from the previous app version (no tutor_notes anywhere) still imports
        legacy = {k: v for k, v in data.items() if k != "tutor_notes"}
        legacy['settings'] = {'daily_new_limit': data['settings']['daily_new_limit']}
        m2 = {"format": backup.FORMAT, "format_version": 1, "schema_version": 2, "created": "2026-12-02T00:00:00+00:00",
              "counts": {**{t: len(legacy[t]) for t in ("cards", "attempts", "theory_views", "extra_sessions")}, "settings": 1},
              "data_sha256": hashlib.sha256(backup.canonical(legacy)).hexdigest()}
        import io, zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("manifest.json", json.dumps(m2))
            z.writestr("data.json", backup.canonical(legacy))
        fresh = Store(Path(self.tmp.name) / "fresh.sqlite3")
        pv = backup.preview(fresh, buf.getvalue())
        backup.apply(fresh, pv["preview_id"], "restore", confirm=True)
        self.assertEqual(len(fresh.catalog()), 20)
        self.assertEqual(fresh.tutor_notes("dns"), [])
        self.assertEqual(fresh.settings()['daily_review_limit'], None)
        self.assertEqual(fresh.settings()['daily_new_limit'], legacy['settings']['daily_new_limit'])


class Static(unittest.TestCase):
    def test_ui_has_no_quiz_in_dictionary_and_single_merged_nav(self):
        html = (APP / "static" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('data-view="library"', html)
        self.assertEqual(html.count('data-view="dictionary"'), 1)
        self.assertLess(html.index("learn.js"), html.index("app.js"))
        import re
        views = re.findall(r'data-view="(\w+)"(?: class="active")?>(\d\d) ', html)
        self.assertEqual(views, [("study", "01"), ("problems", "02"), ("dictionary", "03"), ("notes", "04"),
                                 ("history", "05"), ("backup", "06"), ("settings", "07")])
        self.assertNotIn("GPT 평가</span>", html)
        app = (APP / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("if(v==='bridge')v='settings'", app)  # legacy route lands in settings
        self.assertIn("id='bridge-slot'", (APP / "static" / "settings.js").read_text(encoding="utf-8"))
        learn = (APP / "static" / "learn.js").read_text(encoding="utf-8")
        dict_fn = learn[learn.index("async function dictionary()"):]
        for forbidden in ("api('answer'", "api('quiz'", "api('next'", "퀴즈 시작", "객관식 연습"):
            self.assertNotIn(forbidden, dict_fn)
        for src in ("learn.js", "app.js"):
            self.assertNotIn("innerHTML", (APP / "static" / src).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
