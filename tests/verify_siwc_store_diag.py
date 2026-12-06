"""SIWC credential-store diagnostics (ST-SIWC-STORE-ERROR-20261206).

Synthetic only: a fake win32cred that raises GENUINE pywintypes.error objects (same class/args/winerror/funcname/strerror as the
OS API; constructing them does not touch the OS). The real credential store is never used here. Goal: the UI/diag must tell an
OS refusal (numeric Win32 code) from an adapter/format defect, with no raw exception text, and fail-closed behaviour must be kept."""
import json, sys, unittest

import testguard  # noqa: F401  isolation first
import pywintypes
import siwc
from verify_siwc_registration import World, Base, FakeWin32Cred, SVC


def werr(code, func="CredRead", msg="SECRET-LOOKING-OS-TEXT"):
    return pywintypes.error(code, func, msg)


class ShapedFake(FakeWin32Cred):
    """Raises genuine pywintypes.error instead of the older hand-made exception."""
    def CredRead(self, t, typ, flags):
        self.reads.append(t)
        if self.fail_read(t):
            raise self.read_exc
        if t not in self.items:
            raise werr(1168)
        return {"CredentialBlob": self.items[t]}

    def CredWrite(self, c, flags):
        if self.fail_write(c["TargetName"]):
            raise self.write_exc
        return super().CredWrite(c, flags)

    read_exc = werr(5)
    write_exc = werr(5, "CredWrite")


def store(api): return siwc.WindowsCredentialStore(SVC, api=api)


def legacy_session(api, rec=None, chunk=1000):
    data = json.dumps(rec or {"client_id": "oaiapp_LEGACY1", "host_id": "urn:uuid:11111111-1111-1111-1111-111111111111",
                              "access_token": "DUMMY" * 500, "refresh_token": "R", "scopes": [siwc.PLAN_SCOPE],
                              "subject": "s", "expires_at": 1}, separators=(",", ":"))
    parts = [data[i:i + chunk] for i in range(0, len(data), chunk)]
    for i, c in enumerate(parts):
        api.items[f"{SVC}/c{i}"] = c.encode("utf-16-le")
    api.items[f"{SVC}/n"] = str(len(parts)).encode("utf-16-le")
    return len(parts)


class Shape(unittest.TestCase):
    def test_genuine_pywintypes_error_shape(self):
        e = werr(1168)
        self.assertEqual((type(e).__name__, e.winerror, e.funcname, e.args[0]), ("error", 1168, "CredRead", 1168))
        self.assertTrue(siwc._is_not_found(e)); self.assertFalse(siwc._is_not_found(werr(5)))
        self.assertTrue(siwc._is_not_found(OSError(1168, "x")) in (True, False))     # no crash on other shapes

    def test_missing_entry_is_absent_not_an_error(self):
        api = ShapedFake(); s = store(api)
        self.assertIsNone(s.load()); self.assertIsNone(s.load_registration())


class Classification(unittest.TestCase):
    def check(self, exc, reason, win, op="read", fn="load_registration", target="reg"):
        api = ShapedFake(); api.fail_read = lambda t: True; api.read_exc = exc
        with self.assertRaises(siwc.SecretStoreError) as cm: getattr(store(api), fn)()
        e = cm.exception
        self.assertEqual((e.kind, e.reason, e.winerror, e.op), ("unavailable", reason, win, op))
        txt = str(e) + e.detail_text() + json.dumps(e.detail())
        self.assertNotIn("SECRET-LOOKING", txt)                                       # raw OS/exception text never surfaces
        return e

    def test_access_denied(self):
        e = self.check(werr(5), "access_denied", 5); self.assertIn("Win32 오류 5", e.detail_text())
    def test_no_logon_session(self): self.check(werr(1312), "no_logon_session", 1312)
    def test_other_os_error(self): self.check(werr(87), "os_error", 87)
    def test_adapter_bug_is_not_blamed_on_the_os(self):
        e = self.check(TypeError("SECRET-LOOKING"), "adapter_error", None); self.assertEqual(e.error_type, "TypeError")
        self.assertIn("OS 권한 문제 아님", e.detail_text())
    def test_target_label_for_session_count(self):
        e = self.check(werr(5), "access_denied", 5, fn="load"); self.assertEqual(e.target, "n")

    def test_write_failure_has_stage_and_target(self):
        api = ShapedFake(); api.fail_write = lambda t: True; api.write_exc = werr(5, "CredWrite")
        with self.assertRaises(siwc.SecretStoreError) as cm: store(api).save_registration({"host_id": "h"})
        e = cm.exception
        self.assertEqual((e.reason, e.op, e.target, e.winerror), ("access_denied", "write", "reg", 5))
        self.assertNotIn(SVC, e.detail_text() + str(e))                                # service name/target path not echoed

    def test_delete_failure(self):
        api = ShapedFake(); api.items[SVC + "/n"] = b"1\x00"[:0] + "1".encode("utf-16-le")
        def bad(*a): raise werr(5, "CredDelete")
        api.CredDelete = bad
        with self.assertRaises(siwc.SecretStoreError) as cm: store(api)._delete("c0")
        self.assertEqual((cm.exception.op, cm.exception.reason), ("delete", "access_denied"))

    def test_backend_unavailable(self):
        saved = sys.modules.get("win32cred"); sys.modules["win32cred"] = None          # makes `import win32cred` raise ImportError
        try:
            if sys.platform == "win32":
                with self.assertRaises(siwc.SecretStoreError) as cm: siwc.WindowsCredentialStore(SVC)
                self.assertEqual((cm.exception.reason, cm.exception.op, cm.exception.error_type), ("backend_unavailable", "import", "ModuleNotFoundError"))
        finally:
            if saved is None: sys.modules.pop("win32cred", None)
            else: sys.modules["win32cred"] = saved


class Corruption(unittest.TestCase):
    def test_missing_chunk_names_the_chunk(self):
        api = ShapedFake(); api.items[SVC + "/n"] = "3".encode("utf-16-le"); api.items[SVC + "/c0"] = "{".encode("utf-16-le")
        with self.assertRaises(siwc.SecretStoreError) as cm: store(api).load()
        self.assertEqual((cm.exception.kind, cm.exception.reason, cm.exception.target), ("corrupt", "missing_chunk", "c1"))

    def test_bad_count(self):
        for v in ("x", "0", "500"):
            api = ShapedFake(); api.items[SVC + "/n"] = v.encode("utf-16-le")
            with self.assertRaises(siwc.SecretStoreError) as cm: store(api).load()
            self.assertEqual((cm.exception.reason, cm.exception.target), ("bad_count", "n"))

    def test_blob_shapes(self):
        cases = {"odd-length bytes": (b"\x31\x00\x32", "bad_encoding"), "lone surrogate": (b"\x00\xd8", "bad_encoding"),
                 "int blob": (5, "bad_field"), "None blob": (None, "bad_field")}
        for label, (blob, reason) in cases.items():
            with self.subTest(label):
                api = ShapedFake(); api.CredRead = lambda t, ty, f, b=blob: {"CredentialBlob": b}
                with self.assertRaises(siwc.SecretStoreError) as cm: store(api)._read("n")
                self.assertEqual((cm.exception.kind, cm.exception.reason), ("corrupt", reason))
        api = ShapedFake(); api.CredRead = lambda t, ty, f: {}
        with self.assertRaises(siwc.SecretStoreError) as cm: store(api)._read("n")
        self.assertEqual(cm.exception.reason, "bad_field")
        api = ShapedFake(); api.CredRead = lambda t, ty, f: {"CredentialBlob": "12"}   # str blob (alternate binding) is accepted
        self.assertEqual(store(api)._read("n"), "12")

    def test_registration_bad_json(self):
        api = ShapedFake(); api.items[SVC + "/reg"] = "{bad".encode("utf-16-le")
        with self.assertRaises(siwc.SecretStoreError) as cm: store(api).load_registration()
        self.assertEqual((cm.exception.reason, cm.exception.target), ("bad_format", "reg"))


class Flows(Base):
    def setUp(self):
        self.w = World(); self.w.api = ShapedFake()

    def test_clean_install_logs_in_and_registers_exactly_once(self):
        p = self.w.process(); q, r = self.w.run(p)
        self.assertEqual((r.status_code, self.w.mock.registrations), (200, 1))
        self.assertTrue(p.status()["connected"]); self.assertEqual(p.status()["storage_state"], "ok")

    def test_legacy_valid_multichunk_session_without_registration_record(self):
        n = legacy_session(self.w.api); self.assertGreater(n, 1)
        self.w.mock.issued.add("oaiapp_LEGACY1")
        p = self.w.process(); st = p.status()
        self.assertEqual((st["storage_state"], st["registration"], st["connected"]), ("ok", "registered", True))
        snap = self.w.api.snapshot()
        info = p.start_login()                                     # migration copy creates 'reg'; legacy chunks untouched; no new client
        self.assertEqual(self.w.api.snapshot(), {**snap, SVC + "/reg": self.w.api.items[SVC + "/reg"]})
        self.assertIn("client_id=oaiapp_LEGACY1", info["authorize_url"]); self.assertEqual(self.w.mock.registrations, 0)
        q, r = self.w.run(self.w.process())
        self.assertEqual((q["client_id"], r.status_code, self.w.mock.registrations), ("oaiapp_LEGACY1", 200, 0))

    def test_legacy_session_survives_migration_write_denied(self):
        legacy_session(self.w.api); self.w.mock.issued.add("oaiapp_LEGACY1")
        self.w.api.fail_write = lambda t: t.endswith("/reg"); self.w.api.write_exc = werr(5, "CredWrite")
        q, r = self.w.run(self.w.process())
        self.assertEqual((q["client_id"], self.w.mock.registrations), ("oaiapp_LEGACY1", 0))      # registration reuse preserved

    def test_denied_read_message_carries_numeric_code_and_blocks_everything(self):
        self.w.api.fail_read = lambda t: True; self.w.api.read_exc = werr(5)
        p = self.w.process()
        with self.assertRaises(siwc.SiwcError) as cm: p.start_login()
        msg = str(cm.exception)
        self.assertEqual(cm.exception.code, "store_unavailable")
        self.assertIn("새 앱 등록", msg); self.assertIn("Win32 오류 5", msg); self.assertIn("접근 거부", msg); self.assertIn("읽기", msg)
        self.assertNotIn("SECRET-LOOKING", msg)
        st = p.status()
        self.assertEqual(st["storage_detail"]["reason"], "access_denied"); self.assertEqual(st["storage_detail"]["winerror"], 5)
        self.assertEqual((self.w.mock.registrations, self.w.api.writes), (0, []))
        for _ in range(4):                                                              # retries: stable, nothing created
            with self.assertRaises(siwc.SiwcError): p.start_login()
        self.assertEqual((self.w.mock.registrations, self.w.api.writes), (0, []))

    def test_adapter_bug_is_distinguishable_in_the_ui_message(self):
        self.w.api.fail_read = lambda t: True; self.w.api.read_exc = KeyError("CredentialBlob")
        with self.assertRaises(siwc.SiwcError) as cm: self.w.process().start_login()
        self.assertIn("OS 권한 문제 아님", str(cm.exception)); self.assertIn("KeyError", str(cm.exception))

    def test_write_denied_before_registration_names_write_stage(self):
        self.w.api.fail_write = lambda t: True
        with self.assertRaises(siwc.SiwcError) as cm: self.w.process().start_login()
        self.assertIn("쓰기", str(cm.exception)); self.assertIn("reg", str(cm.exception)); self.assertEqual(self.w.mock.registrations, 0)

    def test_readback_failure_is_reported_as_verify_stage(self):
        api = self.w.api
        api.fail_read = lambda t: t.endswith("/reg") and bool(api.writes)               # write succeeds, readback is denied
        api.read_exc = werr(5)
        with self.assertRaises(siwc.SiwcError) as cm: self.w.process().start_login()
        self.assertIn("Win32 오류 5", str(cm.exception)); self.assertEqual(self.w.mock.registrations, 0)

    def test_corrupt_legacy_is_corrupt_not_unavailable_and_untouched(self):
        legacy_session(self.w.api); del self.w.api.items[SVC + "/c1"]
        before = self.w.api.snapshot()
        with self.assertRaises(siwc.SiwcError) as cm: self.w.process().start_login()
        self.assertEqual(cm.exception.code, "store_corrupt"); self.assertIn("c1", str(cm.exception))
        self.assertEqual(self.w.api.snapshot(), before)

    def test_diag_file_persists_sanitized_detail_without_registration(self):
        self.w.api.fail_read = lambda t: True; self.w.api.read_exc = werr(5)
        p = self.w.process()
        with self.assertRaises(siwc.SiwcError): p.start_login()
        raw = self.w.diag.read_text(encoding="utf-8")
        self.assertIn("Win32 오류 5", raw); self.assertNotIn("SECRET-LOOKING", raw); self.assertNotIn(SVC, raw)
        st = self.w.process().status()                                                  # after restart the reason is still visible
        self.assertIn("Win32 오류 5", st["login_error"] if st.get("login_error") else st["storage_error"])

    def test_no_secret_in_any_detail_for_a_connected_user(self):
        p = self.w.process(); self.w.run(p)
        self.w.api.fail_read = lambda t: t.endswith("/c0"); self.w.api.read_exc = werr(5)
        st = self.w.process().status()
        blob = json.dumps(st)
        self.assertNotIn("MOCK-", blob); self.assertNotIn("access_token", blob); self.assertEqual(st["storage_detail"]["target"], "c0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
