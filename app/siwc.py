"""Sign in with ChatGPT (SIWC) evaluation provider -- ChatGPT plan usage for open-source/local apps.

Implements only what the official docs describe (https://developers.openai.com/siwc/token-sharing-open-source):
  * first-time registration via the authorize endpoint with client_id=dynamic_agent_client (no separate
    registration endpoint is documented or published in the discovery document),
  * authorization-code + PKCE(S256) + state + nonce on a 127.0.0.1 loopback listener,
  * ID token verified (RS256, JWKS from the discovery document, iss, aud=issued client_id, exp, nonce),
  * chatgpt.tokens.use.direct scope required before any inference,
  * credentials kept only in the OS credential store (Windows Credential Manager); no file fallback,
  * Responses API with store=false, stream=true, no retries, one explicit user-triggered request per grading.
Nothing here touches Codex credentials, ChatGPT backend-api, or any paid API-key path. Tokens are never logged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlencode, urlsplit

import grading
import httpx
import jwt

ISSUER = "https://auth.openai.com"
DISCOVERY_URL = ISSUER + "/.well-known/openid-configuration"
AUTHORIZE_URL = ISSUER + "/api/accounts/authorize"
TOKEN_URL = ISSUER + "/api/accounts/oauth/token"
RESOURCE = "https://api.openai.com/v1"
MODELS_URL = RESOURCE + "/models"
RESPONSES_URL = RESOURCE + "/responses"
USAGE_URL = "https://chatgpt.com/settings/usage"
FIRST_CLIENT_ID = "dynamic_agent_client"
# Display name sent ONLY on first-time registration (agent_name_hint). Official docs: "your app's actual name, used consistently
# across installations"; display metadata, not identity; the user may edit it before approval. Existing registrations keep the
# name they were issued with (never re-registered for branding).
AGENT_NAME = "틈 (Teum)"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
LOOPBACK_HOST = "127.0.0.1"
LOOPBACK_PORT = 1455          # documented example; only the port may vary
CALLBACK_PATH = "/auth/callback"
LOGIN_TIMEOUT = 300
HTTP_TIMEOUT = 120
DEFAULT_MODEL = "gpt-6-luna"   # recommended runtime fallback only when the user has not selected a model (never persisted)
STRICT_SCHEMA_MODELS = frozenset({"gpt-6-luna", "gpt-6.2-sol"})  # benchmark-verified for text.format json_schema(strict)
ALLOWED_HTTPS_HOSTS = {"auth.openai.com", "api.openai.com"}


class _ExclusiveHTTPServer(ThreadingHTTPServer):
    """Loopback listener that refuses to share its port (no SO_REUSEADDR; exclusive bind on Windows).
    Threaded on purpose: browsers open speculative idle connections to a loopback redirect target; a single-threaded server
    would block on such a connection and never serve the real callback (and keep the port bound for the next attempt)."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if sys.platform == "win32":
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


# login stages shown to the user (never contain URLs/tokens/email)
STAGE_LABELS = {"starting": "시작", "waiting": "브라우저 로그인 대기", "callback": "콜백 수신", "exchange": "토큰 교환",
                "verify": "ID 토큰 검증", "save": "자격 증명 저장", "done": "완료", "failed": "실패", "cancelled": "취소됨"}


class SiwcError(ValueError):
    """User-facing error (message is safe to show; never contains tokens). `code` is a short machine-readable
    label used only for local usage counters."""
    def __init__(self, message="", code=None):
        super().__init__(message)
        self.code = code


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _check_url(url: str) -> str:
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname not in ALLOWED_HTTPS_HOSTS:
        raise SiwcError("허용되지 않은 엔드포인트입니다.")
    return url


_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{2,127}$")


def _valid_client_id(v) -> bool:
    """An issued client id (e.g. oaiapp_...). The registration entrypoint dynamic_agent_client is never a valid issued id."""
    return isinstance(v, str) and bool(_CLIENT_ID_RE.match(v)) and v != FIRST_CLIENT_ID


# ---------------------------------------------------------------- secret storage
class SecretStoreError(SiwcError):
    """The credential store could not be read/written reliably. `kind`: 'unavailable' (OS/API error, access denied, ...) or
    'corrupt' (a record exists but is incomplete / not valid). Both mean "state unknown": callers must FAIL CLOSED -- never
    treat them as 'no registration' (that would register a brand-new client) and never overwrite the existing record.
    Sanitized diagnostics (never the raw exception text, which could echo data): `reason` (fixed vocabulary, see REASON_LABELS),
    `op` (read/write/delete/verify/import), `target` (fixed record label n / c<i> / reg), `winerror` (number) and `error_type`
    (exception class name). They let the UI tell a genuine OS failure from an adapter/format defect without a new registration."""
    def __init__(self, message, kind="unavailable", *, reason=None, op=None, target=None, winerror=None, error_type=None):
        super().__init__(message, code="store_" + kind)
        self.kind = kind
        self.reason, self.op, self.target = reason, op, target
        self.winerror = winerror if isinstance(winerror, int) and not isinstance(winerror, bool) else None
        self.error_type = (error_type or "")[:60] or None

    def detail(self) -> dict:
        return {"kind": self.kind, "reason": self.reason, "op": self.op, "target": self.target,
                "winerror": self.winerror, "error_type": self.error_type}

    def detail_text(self) -> str:
        parts = []
        if self.reason: parts.append("원인: " + REASON_LABELS.get(self.reason, self.reason))
        if self.winerror is not None: parts.append("Win32 오류 %d" % self.winerror)
        if self.op: parts.append("작업: " + OP_LABELS.get(self.op, self.op))
        if self.target: parts.append("항목: " + self.target)
        if self.error_type and self.winerror is None: parts.append("종류: " + self.error_type)
        return " · ".join(parts)


REASON_LABELS = {
    "access_denied": "접근 거부(OS가 이 앱의 자격 증명 접근을 막음)",
    "no_logon_session": "로그온 세션 없음",
    "os_error": "Windows 자격 증명 API 오류",
    "adapter_error": "앱 내부 오류(OS 권한 문제 아님)",
    "backend_unavailable": "자격 증명 모듈(win32cred)을 불러오지 못함",
    "missing_chunk": "저장 항목 일부 없음",
    "bad_count": "저장 항목 개수 정보 이상",
    "bad_format": "저장 항목 형식 이상",
    "bad_encoding": "저장 항목 인코딩 이상",
    "bad_field": "저장 항목 필드 형식 이상",
    "readback_mismatch": "저장 후 다시 읽은 값이 다름",
}
OP_LABELS = {"read": "읽기", "write": "쓰기", "delete": "삭제", "verify": "저장 확인", "import": "모듈 불러오기"}
_WIN_REASONS = {5: "access_denied", 1312: "no_logon_session"}


def _win_code(e: BaseException) -> int | None:
    """Numeric Win32 code of a pywintypes.error (winerror attribute or args[0]); None for anything else. Never the message text."""
    w = getattr(e, "winerror", None)
    if isinstance(w, int) and not isinstance(w, bool):
        return w
    if e.args and isinstance(e.args[0], int) and not isinstance(e.args[0], bool) and type(e).__name__ == "error":
        return e.args[0]
    return None


def _api_failure(e: BaseException, op: str, target: str) -> "SecretStoreError":
    code = _win_code(e)
    # a numeric Win32 code = the OS API itself refused; anything else (TypeError/KeyError/AttributeError/...) is our bug or a changed API
    reason = _WIN_REASONS.get(code, "os_error") if code is not None else "adapter_error"
    verb = {"read": "읽지 못했습니다", "write": "쓰지 못했습니다", "delete": "지우지 못했습니다"}[op]
    return SecretStoreError("자격 증명 저장소를 " + verb + "(" + type(e).__name__ + ").", "unavailable",
                            reason=reason, op=op, target=target, winerror=code, error_type=type(e).__name__)


MSG_STORE_UNAVAILABLE = ("자격 증명 저장소(Windows 자격 증명 관리자)를 읽거나 쓸 수 없어 로그인을 시작하지 않았습니다. "
                         "새 앱 등록과 승인 메일이 반복 생성되는 것을 막기 위한 안전 조치입니다. 기존 연결/승인은 건드리지 않았습니다. "
                         "앱을 다시 실행해 보고, 계속되면 Windows 자격 증명 관리자 접근 권한(보안 프로그램/관리자 권한 여부)을 확인하세요.")
MSG_STORE_CORRUPT = ("저장된 ChatGPT 연결 정보가 손상되어 읽을 수 없어 로그인을 시작하지 않았습니다. 기존 기록을 덮어쓰지 않았고 새 앱 등록도 만들지 않았습니다. "
                     "자동으로 지우지 않습니다. 필요하면 Windows 자격 증명 관리자에서 이 앱 항목(DeveloperStudyPOC/SIWC)을 확인하세요.")


class SecretStore:
    """Two logical records:
      * session      -- tokens + account info (+ legacy copy of client_id/host_id)      : load/save/clear
      * registration -- {client_id, host_id, ...}: the dynamic-registration identity.  : load_registration/save_registration
        It survives failed logins and disconnects.
    load()/load_registration() return None ONLY when the record is verifiably absent; corrupt/unreadable -> SecretStoreError."""
    kind = "abstract"
    def load(self) -> dict | None: raise NotImplementedError
    def save(self, record: dict) -> None: raise NotImplementedError
    def clear(self) -> None: raise NotImplementedError
    def load_registration(self) -> dict | None: raise NotImplementedError
    def save_registration(self, reg: dict) -> None: raise NotImplementedError


class MemorySecretStore(SecretStore):
    """TEST ONLY (mock). Never selected by the application."""
    kind = "memory-test-only"
    def __init__(self): self._r = None; self._g = None
    def load(self): return json.loads(self._r) if self._r else None
    def save(self, record): self._r = json.dumps(record)
    def clear(self): self._r = None
    def load_registration(self): return json.loads(self._g) if self._g else None
    def save_registration(self, reg): self._g = json.dumps(reg)


_ERROR_NOT_FOUND = 1168


def _is_not_found(e: BaseException) -> bool:
    return getattr(e, "winerror", None) == _ERROR_NOT_FOUND or bool(e.args and e.args[0] == _ERROR_NOT_FOUND)


class WindowsCredentialStore(SecretStore):
    """Windows Credential Manager. Reads/writes/deletes ONLY this app's own targets (<service>/n, <service>/c<i>, <service>/reg).
    The session record is chunked because one credential blob is limited to 2560 bytes (legacy layout, kept for backward/rollback
    compatibility). The small registration record is ONE credential (a single CredWrite is atomic) so a partially written session
    record can never lose the registration identity. `api` is injectable (tests use a fake win32cred; never the real store)."""
    kind = "windows-credential-manager"
    CHUNK = 1000  # UTF-16 => 2000 bytes < 2560

    def __init__(self, service: str | None = None, api=None):
        if api is None:
            if sys.platform != "win32":
                raise SiwcError("이 플랫폼에는 안전한 OS 자격 증명 저장소 연동이 없어 SIWC를 사용할 수 없습니다.")
            try:
                import win32cred
            except Exception as e:      # ImportError / DLL load failure in a frozen build
                raise SecretStoreError("자격 증명 모듈(win32cred)을 불러오지 못했습니다(" + type(e).__name__ + ").", "unavailable",
                                       reason="backend_unavailable", op="import", error_type=type(e).__name__) from e
            api = win32cred
        self._w = api
        self.service = service or os.environ.get("STUDY_SIWC_SERVICE") or "DeveloperStudyPOC/SIWC/v1"

    def _write(self, name: str, value: str):
        try:
            self._w.CredWrite({"Type": self._w.CRED_TYPE_GENERIC, "TargetName": f"{self.service}/{name}",
                               "UserName": "study-poc", "CredentialBlob": value,
                               "Persist": self._w.CRED_PERSIST_LOCAL_MACHINE}, 0)
        except Exception as e:
            raise _api_failure(e, "write", name) from e

    def _read(self, name: str) -> str | None:
        """None = verifiably not found. Any other failure raises (unknown state is not 'absent')."""
        try:
            c = self._w.CredRead(f"{self.service}/{name}", self._w.CRED_TYPE_GENERIC, 0)
        except Exception as e:
            if _is_not_found(e):
                return None
            raise _api_failure(e, "read", name) from e
        try:
            blob = c["CredentialBlob"]
        except (KeyError, TypeError) as e:
            raise SecretStoreError("저장된 항목에 값이 없습니다.", "corrupt", reason="bad_field", op="read", target=name,
                                   error_type=type(e).__name__) from e
        try:
            if isinstance(blob, (bytes, bytearray)):
                return bytes(blob).decode("utf-16-le")
            if isinstance(blob, str):
                return blob
        except UnicodeDecodeError as e:
            raise SecretStoreError("저장된 항목을 해석하지 못했습니다.", "corrupt", reason="bad_encoding", op="read", target=name,
                                   error_type="UnicodeDecodeError") from e
        raise SecretStoreError("저장된 항목의 값 형식이 올바르지 않습니다.", "corrupt", reason="bad_field", op="read", target=name,
                               error_type=type(blob).__name__)

    def _delete(self, name: str):
        try:
            self._w.CredDelete(f"{self.service}/{name}", self._w.CRED_TYPE_GENERIC, 0)
        except Exception as e:
            if not _is_not_found(e):
                raise _api_failure(e, "delete", name) from e

    def _count(self) -> int:
        n = self._read("n")
        if n is None:
            return 0
        if not n.isdigit() or not 0 < int(n) < 200:
            raise SecretStoreError("저장 항목 개수 정보가 올바르지 않습니다.", "corrupt", reason="bad_count", op="read", target="n")
        return int(n)

    def load(self):
        n = self._count()
        if not n:
            return None
        parts = [self._read(f"c{i}") for i in range(n)]
        for i, p in enumerate(parts):
            if p is None:
                raise SecretStoreError("저장 항목 일부가 없습니다.", "corrupt", reason="missing_chunk", op="read", target=f"c{i}")
        try:
            rec = json.loads("".join(parts))
        except ValueError as e:
            raise SecretStoreError("저장 항목이 올바른 형식이 아닙니다.", "corrupt", reason="bad_format", op="read", target="c*") from e
        if not isinstance(rec, dict):
            raise SecretStoreError("저장 항목이 올바른 형식이 아닙니다.", "corrupt", reason="bad_format", op="read", target="c*")
        return rec

    def save(self, record):
        data = json.dumps(record, separators=(",", ":"))
        chunks = [data[i:i + self.CHUNK] for i in range(0, len(data), self.CHUNK)]
        try:
            old = self._count()
        except SecretStoreError:
            old = 0   # an unreadable count never blocks an explicit, caller-approved write
        for i, c in enumerate(chunks):
            self._write(f"c{i}", c)
        self._write("n", str(len(chunks)))
        for i in range(len(chunks), old):
            try:
                self._delete(f"c{i}")
            except SecretStoreError:
                pass   # leftover tail chunks are ignored by load(); a successful save never fails because of them

    def clear(self):
        for i in range(self._count()):
            self._delete(f"c{i}")
        self._delete("n")

    def load_registration(self):
        raw = self._read("reg")
        if raw is None:
            return None
        try:
            reg = json.loads(raw)
        except ValueError as e:
            raise SecretStoreError("저장된 앱 등록 정보가 올바른 형식이 아닙니다.", "corrupt", reason="bad_format", op="read", target="reg") from e
        if not isinstance(reg, dict):
            raise SecretStoreError("저장된 앱 등록 정보가 올바른 형식이 아닙니다.", "corrupt", reason="bad_format", op="read", target="reg")
        return reg

    def save_registration(self, reg):
        self._write("reg", json.dumps(reg, separators=(",", ":")))


# ---------------------------------------------------------------- provider interface
@dataclass
class Grade:
    level: int
    feedback: str


class EvaluationProvider:
    """Replaceable evaluation provider. Implementations never write to the DB; the caller applies the grade."""
    name = "abstract"
    def _strict(self, model: str) -> bool:
        return model in STRICT_SCHEMA_MODELS if self.structured_output is None else bool(self.structured_output)

    def grade(self, packet: dict, model: str) -> Grade: raise NotImplementedError


def parse_grade(text: str, attempt_id: str | None = None) -> Grade:
    try:
        level, fb = grading.parse_grade(text, attempt_id)
    except grading.GradeFormatError as e:
        raise SiwcError(str(e))
    return Grade(level, fb)


ERROR_MESSAGES = {
    "subscription_sharing_usage_limit_exceeded": "ChatGPT 플랜 사용량 한도에 도달했습니다. 자동으로 재시도하지 않습니다. ChatGPT 설정에서 사용량을 확인하세요.",
    "subscription_sharing_usage_unavailable": "ChatGPT 플랜 사용량을 지금 확인할 수 없습니다. 자동 재시도 없이 중단했습니다. 나중에 다시 눌러 주세요.",
    "subscription_sharing_user_not_eligible": "이 계정·워크스페이스는 ChatGPT 플랜 사용 대상이 아닙니다. 로그인을 반복하지 마세요. 수동 평가를 사용하세요.",
    "subscription_sharing_unsupported_capability": "요청에 지원되지 않는 항목이 있습니다. 같은 요청을 반복하지 않았습니다.",
    "subscription_sharing_route_not_supported": "지원되지 않는 엔드포인트입니다.",
    "subscription_sharing_invalid_user": "인증이 거부되었습니다. 연결 해제 후 다시 로그인하세요.",
    "subscription_sharing_user_unavailable": "서비스를 일시적으로 사용할 수 없습니다. 자동 재시도 없이 중단했습니다.",
}


class SiwcProvider(EvaluationProvider):
    name = "siwc_chatgpt_plan"

    def __init__(self, secrets_store: SecretStore, http: Callable[[], httpx.Client] | None = None, structured_output: bool | None = None,
                 diag_path: str | os.PathLike | None = None):
        self.structured_output = structured_output  # None = automatic: strict schema only for STRICT_SCHEMA_MODELS; True/False forces
        self.secrets = secrets_store
        self.diag_path = Path(diag_path) if diag_path else None   # sanitized last-login outcome (no secrets); survives UI reload/restart
        self._http = http or (lambda: httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=False))
        self._lock = threading.RLock()       # serialises refresh (rotating refresh token) and login state
        self._login: dict | None = None
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._discovery: dict | None = None
        self.inference_calls = 0             # counted for tests / usage transparency
        self.last_call: dict = {}            # metadata of the most recent request (latency, provider-reported usage, error code)

    # ---- discovery / jwks
    def discovery(self) -> dict:
        if self._discovery:
            return self._discovery
        with self._http() as c:
            r = c.get(DISCOVERY_URL)
        if r.status_code != 200:
            raise SiwcError("OpenAI 로그인 서버 정보를 가져오지 못했습니다.")
        d = r.json()
        if d.get("issuer") != ISSUER or d.get("authorization_endpoint") != AUTHORIZE_URL or d.get("token_endpoint") != TOKEN_URL:
            raise SiwcError("OpenAI 로그인 서버 정보가 문서와 다릅니다. 안전을 위해 중단합니다.")
        _check_url(d["jwks_uri"])
        _check_url(d["revocation_endpoint"])
        self._discovery = d
        return d

    def verify_id_token(self, id_token: str, client_id: str, nonce: str) -> dict:
        d = self.discovery()
        header = jwt.get_unverified_header(id_token)
        if header.get("alg") != "RS256":
            raise SiwcError("ID 토큰 서명 알고리즘이 올바르지 않습니다.")
        with self._http() as c:
            r = c.get(d["jwks_uri"])
        if r.status_code != 200:
            raise SiwcError("ID 토큰 검증 키를 가져오지 못했습니다.")
        try:
            keys = [k for k in r.json().get("keys", []) if isinstance(k, dict) and k.get("kid") == header.get("kid")]
        except (ValueError, AttributeError):
            raise SiwcError("ID 토큰 검증 키 응답을 해석하지 못했습니다.")
        if not keys:
            raise SiwcError("ID 토큰 서명 키를 찾을 수 없습니다.")
        try:
            claims = jwt.decode(id_token, jwt.PyJWK(keys[0]).key, algorithms=["RS256"], audience=client_id,
                                issuer=ISSUER, options={"require": ["exp", "iss", "aud", "sub"]})
        except jwt.PyJWTError:
            raise SiwcError("ID 토큰 검증에 실패했습니다.")
        if not isinstance(claims.get("nonce"), str) or not hmac.compare_digest(claims["nonce"], nonce):
            raise SiwcError("ID 토큰 nonce가 일치하지 않습니다.")
        return claims

    # ---- registration identity (separate from the session/token record)
    @staticmethod
    def _reg_ok(reg) -> bool:
        return (isinstance(reg, dict) and isinstance(reg.get("host_id"), str) and bool(reg["host_id"])
                and (reg.get("client_id") is None or _valid_client_id(reg.get("client_id"))))

    def _resolve_registration(self) -> tuple[dict | None, bool]:
        """Returns (registration or None, from_legacy). None = verifiably no registration exists (first-time registration is allowed).
        Raises SecretStoreError when the stored state cannot be determined (fail closed: never 'register again' on doubt)."""
        reg = self.secrets.load_registration()
        if reg is not None and not self._reg_ok(reg):
            raise SecretStoreError("저장된 앱 등록 정보가 올바르지 않습니다.", "corrupt", reason="bad_field", op="read", target="reg")
        if reg and reg.get("client_id"):
            return reg, False
        main = self.secrets.load()   # may raise -> fail closed (a legacy record could still hold the issued client_id)
        if main is not None:
            cid = main.get("client_id")
            if cid is not None and not _valid_client_id(cid):
                raise SecretStoreError("저장된 client_id가 올바르지 않습니다.", "corrupt", reason="bad_field", op="read", target="c*")
            if cid:     # legacy layout: registration lived inside the session record
                return {"v": 1, "host_id": main.get("host_id") or (reg or {}).get("host_id") or "urn:uuid:" + str(uuid.uuid4()),
                        "client_id": cid, "confirmed": bool(main.get("access_token")), "subject": main.get("subject"),
                        "registered_at": None}, True
            if reg is None and isinstance(main.get("host_id"), str) and main["host_id"]:
                return {"v": 1, "host_id": main["host_id"], "client_id": None}, True
        return reg, False

    @staticmethod
    def _store_message(e: SecretStoreError) -> str:
        base = MSG_STORE_CORRUPT if e.kind == "corrupt" else MSG_STORE_UNAVAILABLE
        d = e.detail_text() if hasattr(e, "detail_text") else ""
        return base + (" [진단: " + d + "]" if d else "")

    def _store_failure(self, e: SecretStoreError) -> SiwcError:
        return SiwcError(self._store_message(e), code=e.code)

    def _persist_issued_client(self, st: dict, client_id: str):
        """Persist the issued client_id the moment the callback delivers it -- BEFORE the code exchange. Consent already happened;
        losing the id here would make every retry register (and email about) a brand-new client."""
        reg = {"v": 1, "host_id": st["host_id"], "client_id": client_id, "confirmed": False, "agent_name": AGENT_NAME,
               "registered_at": int(time.time())}
        try:
            with self._lock:
                self.secrets.save_registration(reg)
                back = self.secrets.load_registration()
        except SecretStoreError as e:
            raise SiwcError("앱 등록은 승인되었지만 발급된 등록 정보를 저장하지 못했습니다(" + e.kind + "). 로그인을 중단했습니다. "
                            + "저장소 문제를 해결하기 전에는 다시 시도하지 마세요(새 등록이 반복될 수 있습니다).", code="store_registration") from e
        if not back or back.get("client_id") != client_id:
            raise SiwcError("앱 등록 정보를 저장했지만 다시 읽어 확인하지 못했습니다. 로그인을 중단했습니다.", code="store_registration")
        st["client_id"] = client_id
        st["registration_saved"] = True

    # ---- last-login diagnostics (sanitized; no URL/code/state/token/email)
    def _save_diag(self, st: dict):
        if not self.diag_path:
            return
        try:
            d = {"v": 1, "at": int(time.time()), "state": st.get("state_name"), "stage": st.get("failed_stage") or st.get("stage"),
                 "error_class": (st.get("error_class") or "")[:80] or None, "error": (st.get("error") or "")[:400] or None,
                 "registration_saved": bool(st.get("registration_saved"))}
            tmp = self.diag_path.with_name(self.diag_path.name + ".tmp")
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.diag_path)      # atomic: a reader sees the old or the new file, never a half-written one
        except OSError:
            pass

    def _load_diag(self) -> dict | None:
        if not self.diag_path:
            return None
        try:
            d = json.loads(self.diag_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(d, dict) or d.get("v") != 1:
            return None
        return {k: d.get(k) for k in ("at", "state", "stage", "error_class", "error", "registration_saved")}

    # ---- status (never returns secrets)
    def status(self) -> dict:
        out = {"provider": self.name, "storage": self.secrets.kind, "usage_url": USAGE_URL, "connected": False,
               "login_pending": bool(self._login and self._login["state_name"] == "waiting"),
               "login_error": (self._login or {}).get("error"), "storage_state": "ok", "registration": "none"}
        try:
            rec = self.secrets.load()
        except SecretStoreError as e:
            rec = None
            out.update(storage_state=e.kind, storage_error=self._store_message(e), storage_detail=e.detail())
        try:
            reg = self.secrets.load_registration()
            out["registration"] = ("registered" if reg and reg.get("client_id") else "pending" if reg else
                                   "registered" if rec and rec.get("client_id") else "none")
        except SecretStoreError as e:
            out["registration"] = "unreadable"
            out.setdefault("storage_error", self._store_message(e))
            out.setdefault("storage_detail", e.detail())
            if out["storage_state"] == "ok":
                out["storage_state"] = e.kind
        lg = self._login
        if lg:
            out.update(login_stage=lg.get("stage"), login_stage_label=STAGE_LABELS.get(lg.get("stage")),
                       login_error_class=lg.get("error_class"), login_port=lg.get("port"),
                       login_port_fallback=bool(lg.get("fallback")), login_notice=lg.get("notice"),
                       login_callback_seen=bool(lg.get("callback_seen")),
                       login_failed_stage_label=STAGE_LABELS.get(lg.get("failed_stage")) if lg.get("failed_stage") else None)
        if rec and rec.get("access_token"):
            out.update(connected=True, email=rec.get("email"), model=rec.get("model") or DEFAULT_MODEL,
                       model_source="user" if rec.get("model") else "default", default_model=DEFAULT_MODEL,
                       strict_schema=self._strict(rec.get("model") or DEFAULT_MODEL),
                       plan_scope=PLAN_SCOPE in rec.get("scopes", []), welcomed=bool(rec.get("welcomed")),
                       access_expires_at=rec.get("expires_at"))
        elif not lg:
            d = self._load_diag()      # UI reload / app restart: show the last attempt's sanitized outcome instead of a silent "disconnected"
            if d and d.get("state") in ("failed", "cancelled") and (d.get("error") or d.get("error_class")):
                out.update(login_error=d.get("error"), login_error_class=d.get("error_class"), login_stage="failed",
                           login_stage_label=STAGE_LABELS["failed"], login_failed_stage_label=STAGE_LABELS.get(d.get("stage")),
                           login_last_at=d.get("at"))
        return out

    # ---- login
    def start_login(self) -> dict:
        with self._lock:
            self._stop_listener()
            old = self._thread
            if old is not None:                      # let the previous listener release its port before we bind again
                old.join(2.0)
            # Registration identity first, and FAIL CLOSED when its state is unknown: a first-time registration must never be
            # started on top of an unreadable/corrupt store (it would create another client and never be able to remember it).
            try:
                reg, legacy = self._resolve_registration()
                if reg is None or (legacy and not reg.get("client_id")) or not reg.get("host_id"):
                    reg = {"v": 1, "host_id": (reg or {}).get("host_id") or "urn:uuid:" + str(uuid.uuid4()), "client_id": None,
                           "created_at": int(time.time())}
                    self.secrets.save_registration(reg)          # persist the host id BEFORE the browser opens (docs) + proves store is writable
                    if (self.secrets.load_registration() or {}).get("host_id") != reg["host_id"]:
                        raise SecretStoreError("등록 정보를 다시 읽어 확인하지 못했습니다.", "unavailable", reason="readback_mismatch", op="verify", target="reg")
                elif legacy:
                    try:
                        self.secrets.save_registration(reg)      # additive migration copy; the legacy record is left untouched
                    except SecretStoreError:
                        pass
            except SecretStoreError as e:
                err = self._store_failure(e)
                self._login = {"state_name": "failed", "stage": "failed", "failed_stage": "starting", "error": str(err), "error_class": e.code,
                               "notice": None, "callback_seen": False, "port": None, "fallback": False, "lock": threading.Lock(),
                               "registration_saved": False}
                self._save_diag(self._login)
                raise err
            host_id, client_id = reg["host_id"], reg.get("client_id")  # issued id from an earlier registration, if any
            verifier = _b64url(secrets.token_bytes(48))
            st = {"state": _b64url(secrets.token_bytes(24)), "nonce": _b64url(secrets.token_bytes(24)),
                  "verifier": verifier, "host_id": host_id, "client_id": client_id, "state_name": "waiting",
                  "stage": "starting", "error": None, "error_class": None, "notice": None, "callback_seen": False,
                  "consumed": False, "busy": False, "cancelled": False, "port": None, "fallback": False, "lock": threading.Lock(),
                  "registration_saved": bool(client_id), "deadline": time.time() + LOGIN_TIMEOUT}
            self._login = st
            handler = self._make_handler(st)
            server = None
            for port in (LOOPBACK_PORT, 0):
                try:
                    server = _ExclusiveHTTPServer((LOOPBACK_HOST, port), handler)
                    st["fallback"] = port != LOOPBACK_PORT
                    break
                except OSError:
                    continue
            if server is None:
                self._fail(st, "로그인 콜백용 로컬 포트를 열 수 없습니다.", "port_unavailable")
                raise SiwcError(st["error"], code="port_unavailable")
            st["port"] = server.server_address[1]
            st["redirect_uri"] = f"http://{LOOPBACK_HOST}:{st['port']}{CALLBACK_PATH}"
            if st["fallback"]:
                st["notice"] = (f"기본 로컬 포트 {LOOPBACK_PORT}를 다른 프로그램이 사용 중이라 임시 포트 {st['port']}로 열었습니다. "
                                f"로그인이 거부되면 포트 {LOOPBACK_PORT}를 쓰는 프로그램(예: 다른 로그인 도구)을 종료한 뒤 다시 시도하세요.")
            self._server = server
            server.timeout = 0.25
            st["stage"] = "waiting"
            self._thread = threading.Thread(target=self._serve, args=(server, st), daemon=True)
            self._thread.start()
            q = {"client_id": client_id or FIRST_CLIENT_ID, "ext_agent_host_id": host_id, "response_type": "code",
                 "redirect_uri": st["redirect_uri"], "scope": SCOPES, "resource": RESOURCE, "state": st["state"],
                 "nonce": st["nonce"], "code_challenge_method": "S256",
                 "code_challenge": _b64url(hashlib.sha256(verifier.encode()).digest())}
            if not client_id:
                q["agent_name_hint"] = AGENT_NAME
            return {"authorize_url": AUTHORIZE_URL + "?" + urlencode(q), "expires_in": LOGIN_TIMEOUT}

    def _serve(self, server, st):
        try:
            # keep serving while waiting; a callback that is already being processed (token exchange) is never cut off
            while st["state_name"] == "waiting" and (time.time() < st["deadline"] or st["busy"]):
                server.handle_request()
            if st["state_name"] == "waiting":
                msg = "로그인 시간이 만료되었습니다."
                if not st["callback_seen"]:
                    msg += " 브라우저에서 로그인을 끝냈다면 콜백이 이 앱에 도착하지 못한 것입니다(포트 %s)." % st["port"]
                self._fail(st, msg, "timeout")
        finally:
            server.server_close()

    def _stop_listener(self):
        """Cancel the current login, INCLUDING one whose callback is already in flight (its token commit is then refused)."""
        lg = self._login
        if lg and lg.get("state_name") == "waiting":
            with lg["lock"]:
                if lg["state_name"] == "waiting":
                    lg["cancelled"] = True
                    lg["state_name"], lg["stage"], lg["error_class"] = "cancelled", "cancelled", "cancelled"
            self._save_diag(lg)
        self._server = None

    def cancel_login(self):
        with self._lock:
            self._stop_listener()

    def _fail(self, st, message, cls):
        with st["lock"]:
            if st["state_name"] in ("done", "cancelled"):      # a finished or cancelled attempt is never re-labelled as failed
                return
            if st.get("stage") not in ("failed", None):
                st["failed_stage"] = st["stage"]
            st["state_name"], st["stage"], st["error"], st["error_class"] = "failed", "failed", message, cls
        self._save_diag(st)

    def _make_handler(self, st):
        provider = self

        class H(BaseHTTPRequestHandler):
            timeout = 5   # idle/preconnected sockets are dropped instead of blocking a handler thread forever

            def log_message(self, *a): pass  # never log URLs (they carry the authorization code)

            def do_GET(self):
                u = urlsplit(self.path)
                if u.path != CALLBACK_PATH or st["state_name"] != "waiting":
                    return self._page(404, "이 주소는 사용할 수 없습니다.")
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if not q.get("state") or not hmac.compare_digest(q["state"], st["state"]):
                    # a stale tab / foreign request: reject it but keep the real login alive (the code is never exchanged)
                    st["notice"] = "이전 로그인 시도의 응답(state 불일치)이 도착해 무시했습니다. 현재 로그인 창에서 계속 진행하세요."
                    return self._page(400, "이 로그인 요청과 일치하지 않는 응답입니다. 학습 앱의 로그인 창을 사용하세요.")
                with st["lock"]:
                    if st["consumed"] or st["state_name"] != "waiting":
                        return self._page(404, "이 주소는 사용할 수 없습니다.")
                    st["consumed"] = st["busy"] = st["callback_seen"] = True
                    st["stage"] = "callback"
                try:
                    provider._finish_login(st, q)
                    self._page(200, "ChatGPT 연결이 완료되었습니다. 이 탭을 닫고 학습 앱으로 돌아가세요.")
                except SiwcError as e:
                    if e.code == "cancelled":
                        self._page(400, "로그인이 취소되었습니다. 학습 앱에서 다시 시도하세요.")
                    else:
                        provider._fail(st, str(e), e.code or "rejected")
                        self._page(400, "연결에 실패했습니다. 학습 앱에서 이유를 확인하세요.")
                except Exception as e:
                    provider._fail(st, "로그인 처리 중 오류가 발생했습니다(" + type(e).__name__ + ", 단계: "
                                   + STAGE_LABELS.get(st.get("stage"), "?") + ").", "internal:" + type(e).__name__)
                    self._page(500, "연결에 실패했습니다.")
                finally:
                    st["busy"] = False

            def _page(self, code, msg):
                body = f"<!doctype html><meta charset=utf-8><title>SIWC</title><p>{msg}</p>".encode()
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
        return H

    @staticmethod
    def _stage(st: dict, name: str):
        with st["lock"]:
            if st["state_name"] == "waiting":      # a cancelled/finished attempt keeps its final stage
                st["stage"] = name

    @staticmethod
    def _expires_in(tok: dict) -> int:
        v = tok.get("expires_in", 3600)
        if isinstance(v, bool) or not isinstance(v, (int, float, str)):
            raise SiwcError("토큰 응답의 만료 시간이 올바르지 않습니다.", code="token_expires")
        try:
            n = int(v)
        except ValueError:
            raise SiwcError("토큰 응답의 만료 시간이 올바르지 않습니다.", code="token_expires")
        if not 0 < n <= 31 * 86400:
            raise SiwcError("토큰 응답의 만료 시간이 올바르지 않습니다.", code="token_expires")
        return n

    def _finish_login(self, st: dict, q: dict):
        if q.get("error"):
            denied = q["error"] == "access_denied"
            raise SiwcError("ChatGPT 로그인이 취소되었거나 거부되었습니다." if denied else "ChatGPT 로그인 오류가 발생했습니다.",
                            code="provider_denied" if denied else "provider_error")
        code = q.get("code")
        if not code:
            raise SiwcError("인증 코드가 없습니다.", code="no_code")
        client_id = st["client_id"]
        if client_id:
            if q.get("client_id") and q["client_id"] != client_id:
                raise SiwcError("다른 client_id가 반환되어 거부했습니다.", code="client_id_mismatch")
        else:
            client_id = q.get("client_id")
            if not _valid_client_id(client_id):
                raise SiwcError("등록이 완료되지 않았습니다(발급된 client_id 없음 또는 형식 오류).", code="no_client_id")
            self._persist_issued_client(st, client_id)      # keep the issued registration even if everything after this fails
        reuse = " 앱 등록은 저장되어 있어 다시 시도해도 새 등록을 만들지 않습니다."
        self._stage(st, "exchange")
        try:
            with self._http() as c:
                r = c.post(TOKEN_URL, data={"grant_type": "authorization_code", "client_id": client_id, "code": code,
                                            "code_verifier": st["verifier"], "redirect_uri": st["redirect_uri"],
                                            "resource": RESOURCE})
        except httpx.HTTPError as e:
            raise SiwcError("토큰 교환 중 네트워크 오류가 발생했습니다(" + type(e).__name__ + "). 인터넷 연결/방화벽/인증서를 확인하세요." + reuse,
                            code="network:" + type(e).__name__)
        if r.status_code != 200:
            raise SiwcError("토큰 교환에 실패했습니다(HTTP %d). 로그인을 처음부터 다시 시작하세요." % r.status_code + reuse, code="token_http_%d" % r.status_code)
        try:
            tok = r.json()
        except ValueError:
            raise SiwcError("토큰 응답을 해석하지 못했습니다." + reuse, code="token_json")
        if not isinstance(tok, dict):
            raise SiwcError("토큰 응답을 해석하지 못했습니다." + reuse, code="token_json")
        self._stage(st, "verify")
        id_token = tok.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise SiwcError("토큰 응답에 ID 토큰이 없습니다." + reuse, code="id_token:missing")
        try:
            claims = self.verify_id_token(id_token, client_id, st["nonce"])
        except httpx.HTTPError as e:
            raise SiwcError("ID 토큰 검증 키를 가져오는 중 네트워크 오류가 발생했습니다(" + type(e).__name__ + ")." + reuse, code="network:" + type(e).__name__)
        except jwt.PyJWTError as e:
            raise SiwcError("ID 토큰을 검증하지 못했습니다(" + type(e).__name__ + ")." + reuse, code="id_token:" + type(e).__name__)
        scopes = sorted(set(str(tok.get("scope", "")).split()))
        if PLAN_SCOPE not in scopes:
            raise SiwcError("ChatGPT 플랜 사용 권한(chatgpt.tokens.use.direct)이 승인되지 않았습니다. 연결하지 않았습니다.", code="scope_missing")
        if not isinstance(tok.get("access_token"), str) or not tok["access_token"] or not isinstance(tok.get("refresh_token"), str) or not tok["refresh_token"]:
            raise SiwcError("토큰 응답이 불완전합니다.", code="tokens_incomplete")
        expires_in = self._expires_in(tok)
        self._stage(st, "save")
        with self._lock:                           # lock order: provider lock, then attempt lock (same as cancel/start)
            with st["lock"]:
                if st["cancelled"] or self._login is not st or st["state_name"] != "waiting":
                    raise SiwcError("로그인이 취소되어 연결하지 않았습니다.", code="cancelled")   # cancel vs in-flight exchange: nothing is stored
                try:
                    try:
                        old = self.secrets.load() or {}
                    except SecretStoreError as e:
                        if e.kind != "corrupt":      # corrupt tokens are unusable and superseded by this fresh login; unreadable is not
                            raise
                        old = {}
                    if old.get("subject") and old["subject"] != claims["sub"]:
                        old = {}  # a different account: do not carry over model / welcome state
                    rec = {"client_id": client_id, "host_id": st["host_id"], "issuer": ISSUER, "subject": claims["sub"],
                           "email": claims.get("email"), "scopes": scopes, "id_token": tok["id_token"],
                           "access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
                           "expires_at": int(time.time()) + expires_in,
                           "model": old.get("model"), "welcomed": old.get("welcomed", False)}
                    self.secrets.save(rec)
                    back = self.secrets.load()    # read-back: "saved" must mean "a fresh process can read it"
                    if not back or back.get("access_token") != rec["access_token"] or back.get("client_id") != client_id:
                        raise SecretStoreError("저장 후 다시 읽어 확인하지 못했습니다.", "unavailable", reason="readback_mismatch", op="verify", target="c*")
                except Exception as e:
                    raise SiwcError("자격 증명 저장소에 저장하지 못했습니다(" + type(e).__name__ + "). 연결하지 않았습니다." + reuse,
                                    code="store:" + (e.kind if isinstance(e, SecretStoreError) else type(e).__name__))
                try:    # the registration is now confirmed by a validated ID token; best effort (the session record also carries client_id)
                    prev = self.secrets.load_registration() or {}
                    prev = prev if prev.get("client_id") == client_id else {}
                    self.secrets.save_registration({"v": 1, "host_id": st["host_id"], "client_id": client_id, "confirmed": True,
                                                    "subject": claims["sub"], "agent_name": prev.get("agent_name") or AGENT_NAME,
                                                    "registered_at": prev.get("registered_at") or int(time.time())})
                except SecretStoreError:
                    pass
                st["state_name"], st["stage"] = "done", "done"
        self._save_diag(st)

    # ---- tokens
    def _access_token(self) -> tuple[str, dict]:
        with self._lock:
            rec = self.secrets.load()
            if not rec or not rec.get("access_token"):
                raise SiwcError("ChatGPT에 연결되어 있지 않습니다.")
            if PLAN_SCOPE not in rec.get("scopes", []):
                raise SiwcError("ChatGPT 플랜 사용 권한이 없습니다.")
            if rec["expires_at"] - 60 > time.time():
                return rec["access_token"], rec
            with self._http() as c:  # authentication refresh only (not an inference retry)
                r = c.post(TOKEN_URL, data={"grant_type": "refresh_token", "client_id": rec["client_id"],
                                            "refresh_token": rec["refresh_token"], "resource": RESOURCE})
            if r.status_code != 200:
                raise SiwcError("토큰 갱신에 실패했습니다. 연결을 해제하고 다시 로그인하세요.")
            tok = r.json()
            if not tok.get("access_token") or not tok.get("refresh_token"):
                raise SiwcError("토큰 갱신 응답이 불완전합니다.")
            scopes = sorted(set(str(tok.get("scope", "")).split())) or rec["scopes"]
            rec.update(access_token=tok["access_token"], refresh_token=tok["refresh_token"], scopes=scopes,
                       expires_at=int(time.time()) + int(tok.get("expires_in", 3600)),
                       id_token=tok.get("id_token", rec["id_token"]))
            self.secrets.save(rec)
            return rec["access_token"], rec

    def mark_welcomed(self):
        with self._lock:
            rec = self.secrets.load()
            if rec:
                rec["welcomed"] = True
                self.secrets.save(rec)

    def disconnect(self) -> dict:
        """Revoke the refresh token, then always clear local tokens. Keeps client_id/host_id (revocation does not delete the client)."""
        with self._lock:
            self._stop_listener()
            rec = self.secrets.load()
            revoked = None
            if rec and rec.get("refresh_token"):
                try:
                    with self._http() as c:
                        r = c.post(self.discovery()["revocation_endpoint"],
                                   data={"token": rec["refresh_token"], "token_type_hint": "refresh_token",
                                         "client_id": rec["client_id"]})
                    revoked = r.status_code == 200
                except Exception:
                    revoked = False
            if rec:
                keep = {k: rec[k] for k in ("client_id", "host_id", "issuer", "subject", "email", "model", "welcomed") if k in rec}
                self.secrets.save(keep)
            return {"disconnected": True, "revoked": revoked,
                    "message": None if revoked in (True, None) else
                    "서버 측 해제를 확인하지 못했습니다. 로컬 토큰은 삭제했습니다. ChatGPT 설정에서 앱 연결을 직접 해제해 주세요."}

    def set_model(self, slug: str):
        with self._lock:
            rec = self.secrets.load()
            if not rec:
                raise SiwcError("ChatGPT에 연결되어 있지 않습니다.")
            if not isinstance(slug, str) or not 1 <= len(slug) <= 100:
                raise SiwcError("모델 값이 올바르지 않습니다.")
            rec["model"] = slug
            self.secrets.save(rec)

    # ---- models / inference
    def models(self) -> list[dict]:
        token, _ = self._access_token()
        with self._http() as c:
            r = c.get(MODELS_URL, headers={"Authorization": "Bearer " + token})
        if r.status_code != 200:
            raise SiwcError(f"모델 목록을 가져오지 못했습니다(HTTP {r.status_code}).")
        return [{"slug": m["slug"], "display_name": m.get("display_name") or m["slug"]}
                for m in r.json().get("models", []) if m.get("visibility") == "list" and isinstance(m.get("slug"), str)]

    def _strict(self, model: str) -> bool:
        return model in STRICT_SCHEMA_MODELS if self.structured_output is None else bool(self.structured_output)

    def grade(self, packet: dict, model: str) -> Grade:
        text = self._respond(model, grading.INSTRUCTIONS, grading.build_input(packet),
                             text_format=grading.TEXT_FORMAT if self._strict(model) else None)
        return parse_grade(text, None)  # identity is bound by the caller, never by the model

    def complete(self, model: str, instructions: str, user_input: str) -> str:
        """One explicit free-text request (tutor). Same transport, no retries, no structured output."""
        return self._respond(model, instructions, user_input)

    def complete_content(self, model, instructions, user_input, max_output_tokens, max_bytes):
        """One explicitly requested content proposal with bounded output. No retries."""
        return self._respond(model, instructions, user_input,
                             limits=dict(max_output_tokens=max_output_tokens, max_bytes=max_bytes))

    def _respond(self, model: str, instructions: str, user_input: str, text_format=None, limits=None) -> str:
        """The single place that sends a model request. Exactly one HTTP request per call; never retried.
        Records `self.last_call` (latency, usage if the server reports it, error code) for local counters."""
        self.last_call = {"latency_ms": None, "usage": None, "error_code": None, "ok": False}
        started = time.monotonic()
        try:
            text = (self._stream_once(model, instructions, user_input, text_format, limits=limits) if limits
                    else self._stream_once(model, instructions, user_input, text_format))
            self.last_call["ok"] = True
            return text
        except SiwcError as e:
            self.last_call["error_code"] = e.code or "error"
            raise
        finally:
            self.last_call["latency_ms"] = int((time.monotonic() - started) * 1000)

    def _stream_once(self, model, instructions, user_input, text_format, limits=None) -> str:
        token, _ = self._access_token()
        body = {"model": model, "store": False, "stream": True, "instructions": instructions,
                "input": [{"role": "user", "content": user_input}]}
        if text_format:  # verified models only; untested models use the strict local parser; a 400 is never retried
            body["text"] = text_format
        if limits:
            body['max_output_tokens'] = limits['max_output_tokens']
        self.inference_calls += 1
        text, done, size = [], False, 0
        try:
            with self._http() as c, c.stream("POST", RESPONSES_URL, json=body, headers={"Authorization": "Bearer " + token}) as r:
                if r.status_code != 200:
                    r.read()
                    code = None
                    try:
                        code = (r.json().get("error") or {}).get("code")
                    except Exception:
                        pass
                    raise SiwcError(ERROR_MESSAGES.get(code) or {
                        401: "인증이 거부되었습니다. 연결 해제 후 다시 로그인하세요.",
                        403: "정책 또는 권한 때문에 요청이 거부되었습니다.",
                        429: ERROR_MESSAGES["subscription_sharing_usage_limit_exceeded"],
                        503: "서비스를 사용할 수 없습니다. 자동 재시도 없이 중단했습니다."}.get(r.status_code, f"요청이 실패했습니다(HTTP {r.status_code})."),
                        code=(code if isinstance(code, str) else f"http_{r.status_code}")[:80])
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        continue
                    try:
                        ev = json.loads(payload)
                    except ValueError:
                        continue
                    t = ev.get("type")
                    if t == "response.output_text.delta" and isinstance(ev.get("delta"), str):
                        size += len(ev['delta'].encode())
                        if limits and size > limits['max_bytes']:
                            raise SiwcError('Content response exceeds size limit.', code='output_limit')
                        text.append(ev["delta"])
                    elif t == "response.completed":
                        done = True
                        u = (ev.get("response") or {}).get("usage")
                        if isinstance(u, dict):
                            self.last_call["usage"] = {k: u.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")}
                        break
                    elif t in ("response.failed", "error", "response.incomplete"):
                        err = (ev.get("response") or {}).get("error") or ev.get("error") or {}
                        c_ = err.get("code") if isinstance(err.get("code"), str) else t
                        raise SiwcError(ERROR_MESSAGES.get(err.get("code")) or "모델 응답이 실패했습니다. 결과는 저장하지 않았습니다.", code=c_[:80])
        except httpx.HTTPError:
            raise SiwcError("네트워크 오류로 중단했습니다. 자동 재시도하지 않았습니다.", code="network")
        if not done:
            raise SiwcError("응답이 완료되지 않았습니다(response.completed 없음). 결과는 저장하지 않았습니다.", code="incomplete")
        return "".join(text)


_provider: SiwcProvider | None = None
_plock = threading.Lock()


def get_provider() -> SiwcProvider:
    global _provider
    with _plock:
        if _provider is None:
            db = Path(os.environ.get("STUDY_DB") or Path(__file__).resolve().parent.parent / "data" / "study.sqlite3")
            _provider = SiwcProvider(WindowsCredentialStore(), diag_path=db.parent / "siwc_last_login.json")
        return _provider
