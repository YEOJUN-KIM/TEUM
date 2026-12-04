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
import secrets
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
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
AGENT_NAME = "Developer Study POC"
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


class _ExclusiveHTTPServer(HTTPServer):
    """Loopback listener that refuses to share its port (no SO_REUSEADDR; exclusive bind on Windows)."""
    allow_reuse_address = False

    def server_bind(self):
        if sys.platform == "win32":
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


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


# ---------------------------------------------------------------- secret storage
class SecretStore:
    def load(self) -> dict | None: raise NotImplementedError
    def save(self, record: dict) -> None: raise NotImplementedError
    def clear(self) -> None: raise NotImplementedError
    kind = "abstract"


class MemorySecretStore(SecretStore):
    """TEST ONLY (mock). Never selected by the application."""
    kind = "memory-test-only"
    def __init__(self): self._r = None
    def load(self): return json.loads(self._r) if self._r else None
    def save(self, record): self._r = json.dumps(record)
    def clear(self): self._r = None


class WindowsCredentialStore(SecretStore):
    """Windows Credential Manager. Reads/writes/deletes ONLY this app's own targets (<service>/n, <service>/<i>).
    The record is chunked because one credential blob is limited to 2560 bytes."""
    kind = "windows-credential-manager"
    CHUNK = 1000  # UTF-16 => 2000 bytes < 2560

    def __init__(self, service: str | None = None):
        if sys.platform != "win32":
            raise SiwcError("이 플랫폼에는 안전한 OS 자격 증명 저장소 연동이 없어 SIWC를 사용할 수 없습니다.")
        import win32cred
        self._w = win32cred
        self.service = service or os.environ.get("STUDY_SIWC_SERVICE") or "DeveloperStudyPOC/SIWC/v1"

    def _write(self, name: str, value: str):
        self._w.CredWrite({"Type": self._w.CRED_TYPE_GENERIC, "TargetName": f"{self.service}/{name}",
                           "UserName": "study-poc", "CredentialBlob": value,
                           "Persist": self._w.CRED_PERSIST_LOCAL_MACHINE}, 0)

    def _read(self, name: str) -> str | None:
        try:
            c = self._w.CredRead(f"{self.service}/{name}", self._w.CRED_TYPE_GENERIC, 0)
        except Exception:
            return None
        blob = c["CredentialBlob"]
        return blob.decode("utf-16-le") if isinstance(blob, (bytes, bytearray)) else str(blob)

    def _delete(self, name: str):
        try:
            self._w.CredDelete(f"{self.service}/{name}", self._w.CRED_TYPE_GENERIC, 0)
        except Exception:
            pass

    def _count(self) -> int:
        n = self._read("n")
        return int(n) if n and n.isdigit() and int(n) < 200 else 0

    def load(self):
        n = self._count()
        if not n:
            return None
        parts = [self._read(f"c{i}") for i in range(n)]
        if any(p is None for p in parts):
            return None
        try:
            return json.loads("".join(parts))
        except ValueError:
            return None

    def save(self, record):
        data = json.dumps(record, separators=(",", ":"))
        chunks = [data[i:i + self.CHUNK] for i in range(0, len(data), self.CHUNK)]
        old = self._count()
        for i, c in enumerate(chunks):
            self._write(f"c{i}", c)
        self._write("n", str(len(chunks)))
        for i in range(len(chunks), old):
            self._delete(f"c{i}")

    def clear(self):
        for i in range(self._count()):
            self._delete(f"c{i}")
        self._delete("n")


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

    def __init__(self, secrets_store: SecretStore, http: Callable[[], httpx.Client] | None = None, structured_output: bool | None = None):
        self.structured_output = structured_output  # None = automatic: strict schema only for STRICT_SCHEMA_MODELS; True/False forces
        self.secrets = secrets_store
        self._http = http or (lambda: httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=False))
        self._lock = threading.RLock()       # serialises refresh (rotating refresh token) and login state
        self._login: dict | None = None
        self._server: HTTPServer | None = None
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
        keys = [k for k in r.json().get("keys", []) if k.get("kid") == header.get("kid")]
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

    # ---- status (never returns secrets)
    def status(self) -> dict:
        rec = self.secrets.load()
        out = {"provider": self.name, "storage": self.secrets.kind, "usage_url": USAGE_URL,
               "login_pending": bool(self._login and self._login["state_name"] == "waiting"),
               "login_error": (self._login or {}).get("error"), "connected": False}
        if rec and rec.get("access_token"):
            out.update(connected=True, email=rec.get("email"), model=rec.get("model") or DEFAULT_MODEL,
                       model_source="user" if rec.get("model") else "default", default_model=DEFAULT_MODEL,
                       strict_schema=self._strict(rec.get("model") or DEFAULT_MODEL),
                       plan_scope=PLAN_SCOPE in rec.get("scopes", []), welcomed=bool(rec.get("welcomed")),
                       access_expires_at=rec.get("expires_at"))
        return out

    # ---- login
    def start_login(self) -> dict:
        with self._lock:
            self._stop_listener()
            rec = self.secrets.load() or {}
            host_id = rec.get("host_id") or "urn:uuid:" + str(uuid.uuid4())
            client_id = rec.get("client_id")  # issued id from an earlier registration, if any
            verifier = _b64url(secrets.token_bytes(48))
            st = {"state": _b64url(secrets.token_bytes(24)), "nonce": _b64url(secrets.token_bytes(24)),
                  "verifier": verifier, "host_id": host_id, "client_id": client_id, "state_name": "waiting",
                  "error": None, "deadline": time.time() + LOGIN_TIMEOUT}
            self._login = st
            handler = self._make_handler(st)
            server = None
            for port in (LOOPBACK_PORT, 0):
                try:
                    server = _ExclusiveHTTPServer((LOOPBACK_HOST, port), handler)
                    break
                except OSError:
                    continue
            if server is None:
                raise SiwcError("로그인 콜백용 로컬 포트를 열 수 없습니다.")
            st["redirect_uri"] = f"http://{LOOPBACK_HOST}:{server.server_address[1]}{CALLBACK_PATH}"
            self._server = server
            server.timeout = 1
            threading.Thread(target=self._serve, args=(server, st), daemon=True).start()
            q = {"client_id": client_id or FIRST_CLIENT_ID, "ext_agent_host_id": host_id, "response_type": "code",
                 "redirect_uri": st["redirect_uri"], "scope": SCOPES, "resource": RESOURCE, "state": st["state"],
                 "nonce": st["nonce"], "code_challenge_method": "S256",
                 "code_challenge": _b64url(hashlib.sha256(verifier.encode()).digest())}
            if not client_id:
                q["agent_name_hint"] = AGENT_NAME
            return {"authorize_url": AUTHORIZE_URL + "?" + urlencode(q), "expires_in": LOGIN_TIMEOUT}

    def _serve(self, server, st):
        try:
            while st["state_name"] == "waiting" and time.time() < st["deadline"]:
                server.handle_request()
            if st["state_name"] == "waiting":
                st["state_name"], st["error"] = "failed", "로그인 시간이 만료되었습니다."
        finally:
            server.server_close()

    def _stop_listener(self):
        if self._login and self._login["state_name"] == "waiting":
            self._login["state_name"] = "cancelled"
        self._server = None

    def cancel_login(self):
        with self._lock:
            self._stop_listener()

    def _make_handler(self, st):
        provider = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass  # never log URLs (they carry the authorization code)

            def do_GET(self):
                u = urlsplit(self.path)
                if u.path != CALLBACK_PATH or st["state_name"] != "waiting":
                    return self._page(404, "이 주소는 사용할 수 없습니다.")
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                try:
                    provider._finish_login(st, q)
                    st["state_name"] = "done"
                    self._page(200, "ChatGPT 연결이 완료되었습니다. 이 탭을 닫고 학습 앱으로 돌아가세요.")
                except SiwcError as e:
                    st["state_name"], st["error"] = "failed", str(e)
                    self._page(400, "연결에 실패했습니다. 학습 앱에서 이유를 확인하세요.")
                except Exception:
                    st["state_name"], st["error"] = "failed", "로그인 처리 중 오류가 발생했습니다."
                    self._page(500, "연결에 실패했습니다.")

            def _page(self, code, msg):
                body = f"<!doctype html><meta charset=utf-8><title>SIWC</title><p>{msg}</p>".encode()
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
        return H

    def _finish_login(self, st: dict, q: dict):
        if not q.get("state") or not hmac.compare_digest(q["state"], st["state"]):
            raise SiwcError("로그인 state가 일치하지 않아 중단했습니다.")
        if q.get("error"):
            raise SiwcError("ChatGPT 로그인이 취소되었거나 거부되었습니다." if q["error"] == "access_denied"
                            else "ChatGPT 로그인 오류가 발생했습니다.")
        code = q.get("code")
        if not code:
            raise SiwcError("인증 코드가 없습니다.")
        client_id = st["client_id"]
        if client_id:
            if q.get("client_id") and q["client_id"] != client_id:
                raise SiwcError("다른 client_id가 반환되어 거부했습니다.")
        else:
            client_id = q.get("client_id")
            if not client_id or client_id == FIRST_CLIENT_ID:
                raise SiwcError("등록이 완료되지 않았습니다(발급된 client_id 없음).")
        with self._http() as c:
            r = c.post(TOKEN_URL, data={"grant_type": "authorization_code", "client_id": client_id, "code": code,
                                        "code_verifier": st["verifier"], "redirect_uri": st["redirect_uri"],
                                        "resource": RESOURCE})
        if r.status_code != 200:
            raise SiwcError("토큰 교환에 실패했습니다. 로그인을 처음부터 다시 시작하세요.")
        tok = r.json()
        claims = self.verify_id_token(tok.get("id_token", ""), client_id, st["nonce"])
        scopes = sorted(set(str(tok.get("scope", "")).split()))
        if PLAN_SCOPE not in scopes:
            raise SiwcError("ChatGPT 플랜 사용 권한(chatgpt.tokens.use.direct)이 승인되지 않았습니다. 연결하지 않았습니다.")
        if not tok.get("access_token") or not tok.get("refresh_token"):
            raise SiwcError("토큰 응답이 불완전합니다.")
        old = self.secrets.load() or {}
        if old.get("subject") and old["subject"] != claims["sub"]:
            old = {}  # a different account: do not carry over model / welcome state
        self.secrets.save({"client_id": client_id, "host_id": st["host_id"], "issuer": ISSUER, "subject": claims["sub"],
                           "email": claims.get("email"), "scopes": scopes, "id_token": tok["id_token"],
                           "access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
                           "expires_at": int(time.time()) + int(tok.get("expires_in", 3600)),
                           "model": old.get("model"), "welcomed": old.get("welcomed", False)})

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
            _provider = SiwcProvider(WindowsCredentialStore())
        return _provider
