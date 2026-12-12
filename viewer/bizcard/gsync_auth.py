# -*- coding: utf-8 -*-
"""구글 주소록 싱크 — OAuth 2.0 설치 앱 루프백 + PKCE, 토큰 보관 (구글 싱크 SOT §5.29 '연결'·'토큰', §2.1 의 7).

앱은 구글 비밀번호를 보지 않는다: 기본 브라우저로 구글 로그인 화면을 열고, 구글이 `127.0.0.1:<빈 포트>` 로 넘긴 인가 코드를
토큰으로 바꾼다. 갱신 토큰만 DPAPI(`secure_store.protect_text`)로 잠가 설정 폴더에 — DPAPI 를 못 쓰면 저장하지 않는다(평문 금지).
네트워크는 모두 배경 일꾼에서 부른다(응답성 SOT §4). 오류 글에 토큰·명함 값을 싣지 않는다(§2.1 의 3).
261211-57(노트 SOT §14.2): 로그인·토큰 보관의 실체는 공용 `viewer.gauth`(노트 동기화와 함께) — 이 모듈은 명함 몫(토큰 파일·범위·
완료 문구·명함 DB meta 의 클라이언트 칸)만 정하고 이름은 그대로 둔다(부르는 쪽·검사가 바꿔 끼우는 주소·`_post`·`token_path`).
"""
from __future__ import annotations

from viewer import gauth
from viewer.i18n import tr

from viewer.bizcard.gsync_api import HTTP_TIMEOUT     # 요청 시간 상한은 한 곳(gsync_api)

# 서버 주소 — 검사는 이 PC 안의 가짜 서버로 바꿔 끼운다(§5.29 '서버 주소')
AUTH_URL = gauth.AUTH_URL
TOKEN_URL = gauth.TOKEN_URL
REVOKE_URL = gauth.REVOKE_URL

SCOPE_CONTACTS = "https://www.googleapis.com/auth/contacts"
SCOPE_DRIVE = "https://www.googleapis.com/auth/drive.file"      # 이 앱이 만든 파일만(비민감 범위)
SCOPE_GMAIL = "https://www.googleapis.com/auth/gmail.send"    # 파일 메일 보내기만(메일함을 읽지 않음, 명함 SOT §5.34, 261205-13)
SCOPE_ID = gauth.SCOPE_ID                                       # 연결한 계정 메일을 보이려고만
LOGIN_TIMEOUT = gauth.LOGIN_TIMEOUT
BUILT_CLIENT_ID = gauth.BUILT_CLIENT_ID            # 검증받은 ID 를 빌드에 넣는 자리는 gauth 한 곳(§5.29 '클라이언트 ID')
BUILT_CLIENT_SECRET = gauth.BUILT_CLIENT_SECRET
TOKEN_FILE = "bizcard_google.json"

META_ID, META_SECRET = "gsync_client_id", "gsync_client_secret"   # 명함 DB meta — 비밀은 DPAPI 로 잠가

AuthError = gauth.AuthError


def _dir():
    from viewer import settings_store
    return settings_store.settings_dir()


def token_path():
    return _dir() / TOKEN_FILE


def _post(url: str, data: dict) -> dict:
    return gauth.post(url, data, HTTP_TIMEOUT)


def _conf() -> dict:
    """부를 때마다 이 모듈의 값을 읽는다 — 검사가 주소·`_post`·`token_path` 를 바꿔 끼우면 그대로 따른다."""
    g = globals()
    return {"auth": g["AUTH_URL"], "token": g["TOKEN_URL"], "revoke": g["REVOKE_URL"],
            "post": lambda u, d: g["_post"](u, d), "token_path": lambda: g["token_path"]()}


_CL = gauth.Client(_conf, (SCOPE_CONTACTS,), lambda: tr("로그인이 끝났습니다 — 이 창을 닫고 PolyCardex 로 돌아가세요."))
_MEM = _CL.mem                  # DPAPI 를 못 쓸 때의 갱신 토큰·접근 토큰(이 실행만)


# ── 클라이언트 ID ──
def client(store=None) -> tuple:
    """(id, secret) — 명함 환경설정 칸(명함 DB meta)이 먼저, 비면 명함·노트가 함께 보는 자리(gauth.shared_client — 그것도 비면 빌드 값)."""
    cid = sec = ""
    if store is not None:
        cid = str(store.meta_get(META_ID, "") or "").strip()
        sec = str(store.meta_get(META_SECRET, "") or "")
        if sec:
            from viewer import secure_store
            sec = secure_store.unprotect_text(sec)
            if sec.startswith(secure_store.DPAPI_PREFIX):
                sec = ""                               # 다른 PC·계정에서 온 잠긴 값 — 다시 넣어야 함
    if cid:
        return cid, sec
    return gauth.shared_client()


def set_client(store, cid: str, secret: str) -> bool:
    """칸 값을 명함 DB meta 에 — 비밀은 DPAPI 로 잠가, 잠글 수 없으면 비밀은 저장하지 않는다(False).
    함께 보는 자리(google_client.json)에도 — 노트 동기화가 같은 값을 쓴다(노트 SOT §14.2)."""
    from viewer import secure_store
    store.meta_set(META_ID, (cid or "").strip())
    gauth.set_shared_client(cid, secret)
    if not secret:
        store.meta_set(META_SECRET, "")
        return True
    locked = secure_store.protect_text(secret)
    if not str(locked).startswith(secure_store.DPAPI_PREFIX):
        store.meta_set(META_SECRET, "")
        return False
    store.meta_set(META_SECRET, locked)
    return True


# ── 토큰 파일 ──
def load_state() -> dict:
    """{'refresh': 잠긴 값, 'email': 연결한 계정 메일, 'scopes': [...]} — 없으면 {}."""
    return _CL.load_state()


def connected() -> bool:
    return _CL.connected()


def account_email() -> str:
    return _CL.account_email()


def scopes(drive: bool = False, gmail: bool = False) -> list:
    return [SCOPE_CONTACTS] + ([SCOPE_DRIVE] if drive else []) + ([SCOPE_GMAIL] if gmail else []) + list(SCOPE_ID)


def login(cid: str, secret: str, drive: bool = False, open_url=None, timeout: float = LOGIN_TIMEOUT,
          cancel=None, gmail: bool = False) -> str:
    """루프백 로그인 — 브라우저를 열고 인가 코드를 받아 토큰으로 바꿔 보관. 반환 = 연결한 계정 메일. 배경에서 부른다.
    open_url = 브라우저 열기(기본 webbrowser.open — 검사는 바꿔 끼운다). cancel() 이 True 면 그만둔다."""
    return _CL.login(cid, secret, scopes(drive, gmail), open_url=open_url, timeout=timeout, cancel=cancel)


def access_token(cid: str, secret: str) -> str:
    """접근 토큰 — 메모리에 살아 있으면 그것, 아니면 갱신 토큰으로 새로(배경에서)."""
    return _CL.access_token(cid, secret)


def granted_drive() -> bool:
    return _CL.has_scope(SCOPE_DRIVE)


def granted_gmail() -> bool:
    """연결이 Gmail 보내기 범위를 받았는지(명함 SOT §5.34) — 토큰 파일의 `scopes` 만 본다(네트워크 없음)."""
    return _CL.has_scope(SCOPE_GMAIL)


def disconnect() -> bool:
    """[연결 끊기] — 구글에 철회 요청(실패해도) + 토큰 파일·메모리 지움. 반환 = 철회 요청이 받아들여졌는지."""
    return _CL.disconnect()
