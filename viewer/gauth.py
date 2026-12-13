# -*- coding: utf-8 -*-
"""구글 OAuth 2.0 공용 — 설치 앱 루프백 + PKCE, 갱신 토큰 DPAPI 보관 (구글 싱크 SOT §5.29 '연결'·'토큰', 노트 SOT §14.2, 261211-57 P6).

명함(`viewer.bizcard.gsync_auth`)과 노트(`viewer.notes.sync`)가 함께 쓴다 — 쓰는 쪽마다 `Client`(토큰 파일·범위·완료 문구·
주소)를 하나씩 만든다. 앱은 구글 비밀번호를 보지 않는다. 갱신 토큰은 DPAPI 로 잠가 설정 폴더에 — 못 잠그면 저장하지 않는다(평문 금지).
네트워크는 모두 배경 일꾼에서 부른다(응답성 SOT §4). 오류 글에 토큰·값을 싣지 않는다.

클라이언트 ID 는 한 번 넣으면 명함·노트가 함께 본다 — 설정 폴더 `google_client.json`(비밀은 DPAPI). 명함은 옛 자리(명함 DB meta)를 먼저 본다.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPE_ID = ("openid", "email")                 # 연결한 계정 메일을 보이려고만
LOGIN_TIMEOUT = 300                            # 로그인을 이 초 안에 마치지 않으면 그만둔다
HTTP_TIMEOUT = 20
CLIENT_FILE = "google_client.json"             # 명함·노트가 함께 보는 클라이언트 ID 자리
BUILT_CLIENT_ID = ""                           # 검증받은 ID 를 빌드에 넣는 자리(§5.29 '클라이언트 ID' — 지금은 비어 있음)
BUILT_CLIENT_SECRET = ""


class AuthError(Exception):
    """연결 실패 — 글은 갈래만(값·토큰 없음)."""


def settings_dir():
    from viewer import settings_store
    return settings_store.settings_dir()


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def jwt_email(id_token: str) -> str:
    """id_token 의 메일(표시용만 — 서명 확인은 하지 않는다, 구글 토큰 응답에서 바로 받은 것)."""
    try:
        part = id_token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return str(json.loads(base64.urlsafe_b64decode(part)).get("email") or "")
    except Exception:
        return ""


def post(url: str, data: dict, timeout: float = HTTP_TIMEOUT) -> dict:
    body = urllib.parse.urlencode(data).encode("ascii")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raise AuthError("http %d" % e.code)
    except Exception as e:
        raise AuthError(type(e).__name__)


def granted(tok: dict, asked) -> list:
    """토큰 응답의 `scope`(빈칸으로 나눈 실제 범위) — 없으면 요청한 것(261205-15)."""
    v = str(tok.get("scope") or "").split()
    return v if v else list(asked or [])


# ── 함께 보는 클라이언트 ID ──
def shared_client() -> tuple:
    """(id, secret) — 설정 폴더 google_client.json, 비면 빌드에 넣은 값. 잠긴 비밀이 다른 PC 것이면 비밀은 빈 값."""
    cid = sec = ""
    try:
        d = json.loads((settings_dir() / CLIENT_FILE).read_text(encoding="utf-8")) or {}
        cid = str(d.get("id") or "").strip()
        sec = str(d.get("secret") or "")
        if sec:
            from viewer import secure_store
            sec = secure_store.unprotect_text(sec)
            if sec.startswith(secure_store.DPAPI_PREFIX):
                sec = ""
    except Exception:
        pass
    return (cid or BUILT_CLIENT_ID), (sec if cid else BUILT_CLIENT_SECRET)


def set_shared_client(cid: str, secret: str) -> bool:
    """google_client.json 에 — 비밀은 DPAPI 로 잠가, 잠글 수 없으면 비밀은 저장하지 않는다(False)."""
    from viewer import secure_store
    locked, ok = "", True
    if secret:
        locked = secure_store.protect_text(secret)
        if not str(locked).startswith(secure_store.DPAPI_PREFIX):
            locked, ok = "", False
    p = settings_dir() / CLIENT_FILE
    text = json.dumps({"id": (cid or "").strip(), "secret": locked})

    def write():
        tmp = p.with_name(p.name + ".part")
        tmp.write_text(text, encoding="utf-8")
        os.replace(str(tmp), str(p))
    try:
        off_main(write)
    except OSError:
        return False
    return ok


def off_main(fn):
    """261211-73 K21(응답성 SOT §4.8): 메인 스레드에서 부르면 fn(파일 쓰기·os.replace)을 배경 스레드로 돌리고 지역 루프로 기다린다 —
    백신이 바꿔 끼운 파일을 붙들어도 창이 서지 않게. 배경에서 부르면 그대로. 예외는 그대로 던진다."""
    import threading
    try:
        from PyQt6.QtCore import QCoreApplication
        on_main = QCoreApplication.instance() is not None and threading.current_thread() is threading.main_thread()
    except Exception:
        on_main = False
    if not on_main:
        return fn()
    from viewer.notes.sync_sched import run_waiting
    r, e = run_waiting(fn)
    if e is not None:
        raise e
    return r


def client_fp(cid: str) -> str:
    """클라이언트 ID 의 지문 앞 8자 — 노트 앱 폴더 manifest(§14.3, 다른 클라이언트로 연결됐는지 알아보기)."""
    return hashlib.sha256((cid or "").encode("utf-8")).hexdigest()[:8]


class Client:
    """한 쓰는 쪽(명함·노트)의 연결 — 토큰 파일·기본 범위·완료 문구.
    `conf()` 는 부를 때마다 주소·HTTP 함수를 돌려준다(검사가 모듈 값을 바꿔 끼울 수 있게): {"auth","token","revoke","post","token_path"}."""

    def __init__(self, conf, base_scopes, done_msg):
        self.conf = conf
        self.base_scopes = list(base_scopes)
        self.done_msg = done_msg               # 부를 때 글을 돌려주는 함수(언어가 바뀌어도 맞게)
        self.mem = {}                          # DPAPI 를 못 쓸 때의 갱신 토큰·접근 토큰(이 실행만)
        self.lock = threading.Lock()

    # ── 토큰 파일 ──
    def load_state(self) -> dict:
        try:
            return json.loads(self.conf()["token_path"]().read_text(encoding="utf-8")) or {}
        except Exception:
            return {}

    def connected(self) -> bool:
        return bool(self.load_state().get("refresh"))

    def account_email(self) -> str:
        return str(self.load_state().get("email") or "")

    def _write(self, st: dict) -> None:
        p = self.conf()["token_path"]()
        tmp = p.with_name(p.name + ".part")
        tmp.write_text(json.dumps(st), encoding="utf-8")
        os.replace(str(tmp), str(p))

    def save_state(self, refresh: str, email: str, scopes) -> bool:
        from viewer import secure_store
        locked = secure_store.protect_text(refresh)
        if not str(locked).startswith(secure_store.DPAPI_PREFIX):
            return False                       # 평문 저장 금지 — 이번 실행 동안만 메모리에
        self._write({"refresh": locked, "email": email or "", "scopes": list(scopes or [])})
        return True

    def refresh_token(self) -> str:
        v = self.load_state().get("refresh") or ""
        if not v:
            return self.mem.get("refresh", "")
        from viewer import secure_store
        t = secure_store.unprotect_text(v)
        return "" if t.startswith(secure_store.DPAPI_PREFIX) else t

    def set_scopes(self, sc) -> None:
        """토큰 파일의 `scopes` 만 고친다(잠긴 갱신 토큰·메일은 그대로)."""
        st = self.load_state()
        if not st.get("refresh") or list(st.get("scopes") or []) == list(sc):
            return
        st["scopes"] = list(sc)
        try:
            self._write(st)
        except OSError:
            pass

    def has_scope(self, scope: str) -> bool:
        return scope in (self.load_state().get("scopes") or [])

    # ── 로그인·토큰 ──
    def login(self, cid: str, secret: str, scopes, open_url=None, timeout: float = LOGIN_TIMEOUT, cancel=None) -> str:
        """루프백 로그인 — 브라우저를 열고 인가 코드를 받아 토큰으로 바꿔 보관. 반환 = 연결한 계정 메일. 배경에서 부른다."""
        from http.server import BaseHTTPRequestHandler, HTTPServer
        if not cid:
            raise AuthError("no client id")
        c = self.conf()
        verifier = b64(secrets.token_bytes(48))
        challenge = b64(hashlib.sha256(verifier.encode("ascii")).digest())
        state = secrets.token_urlsafe(16)
        got = {}
        done_msg = self.done_msg

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if q.get("state", [""])[0] == state and ("code" in q or "error" in q):
                    got["code"] = q.get("code", [""])[0]
                    got["error"] = q.get("error", [""])[0]
                    msg = done_msg()
                else:
                    msg = "..."
                b = ("<html><meta charset='utf-8'><body style='font-family:sans-serif'>%s</body></html>" % msg).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def log_message(self, *a):         # 콘솔·로그에 주소(코드)를 남기지 않는다
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        srv.timeout = 0.5
        redirect = "http://127.0.0.1:%d" % srv.server_address[1]
        sc = list(scopes)
        url = c["auth"] + "?" + urllib.parse.urlencode({
            "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(sc),
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
            "access_type": "offline", "prompt": "consent"})
        if open_url is None:
            import webbrowser
            open_url = webbrowser.open
        try:
            open_url(url)
            t0 = time.monotonic()
            while "code" not in got and time.monotonic() - t0 < timeout:
                if cancel is not None and cancel():
                    raise AuthError("cancelled")
                srv.handle_request()
        finally:
            srv.server_close()
        if not got.get("code"):
            raise AuthError(got.get("error") or "timeout")
        tok = c["post"](c["token"], {"code": got["code"], "client_id": cid, "client_secret": secret or "",
                                     "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier})
        refresh = tok.get("refresh_token") or ""
        if not refresh:
            raise AuthError("no refresh token")
        email = jwt_email(tok.get("id_token") or "")
        got_sc = granted(tok, sc)
        with self.lock:
            self.mem["access"] = (tok.get("access_token") or "", time.time() + float(tok.get("expires_in") or 0) - 60)
            if not self.save_state(refresh, email, got_sc):
                self.mem["refresh"] = refresh
        return email

    def access_token(self, cid: str, secret: str) -> str:
        """접근 토큰 — 메모리에 살아 있으면 그것, 아니면 갱신 토큰으로 새로(배경에서)."""
        with self.lock:
            a = self.mem.get("access")
            if a and a[0] and a[1] > time.time():
                return a[0]
        rt = self.refresh_token()
        if not rt:
            raise AuthError("not connected")
        c = self.conf()
        tok = c["post"](c["token"], {"refresh_token": rt, "client_id": cid, "client_secret": secret or "",
                                     "grant_type": "refresh_token"})
        at = tok.get("access_token") or ""
        if not at:
            raise AuthError("no access token")
        with self.lock:
            self.mem["access"] = (at, time.time() + float(tok.get("expires_in") or 0) - 60)
            if tok.get("scope"):
                self.set_scopes(granted(tok, []))
        return at

    def disconnect(self) -> bool:
        """[연결 끊기] — 구글에 철회 요청(실패해도) + 토큰 파일·메모리 지움. 반환 = 철회 요청이 받아들여졌는지."""
        rt = self.refresh_token()
        ok = False
        c = self.conf()
        if rt:
            try:
                c["post"](c["revoke"], {"token": rt})
                ok = True
            except AuthError:
                ok = False
        with self.lock:
            self.mem.clear()
        try:
            c["token_path"]().unlink()
        except OSError:
            pass
        return ok
