# -*- coding: utf-8 -*-
"""이메일 보내기 — 고른 파일을 붙여 Gmail API 로 한 통 (명함 SOT §5.34, D34, 261205-13).

받는 사람 = 나, 고른 사람은 모두 숨은 참조. 첨부 합(메일에 실리는 크기 — base64 인코딩 뒤, `mail_size`)이 `ATTACH_MAX` 를 넘으면 큰 파일부터 드라이브(`drive.file`)에 올려
'링크가 있는 누구나 보기' 링크를 본문 끝에. Qt 없음 · 배경 스레드에서 부른다(`widgets/bizcard_mail_dialog.MailSendWorker`).
오류 글에 주소·파일 이름·토큰을 싣지 않는다(명함 SOT §2.1 의 3) — 갈래(`MailError.why`)와 HTTP 상태만.
"""
from __future__ import annotations

import mimetypes
import os
from email.message import EmailMessage
from email.policy import SMTP

from viewer.i18n import tr

GMAIL_BASE = "https://gmail.googleapis.com"      # 검사는 이 PC 안의 가짜 서버로 바꿔 끼운다
ATTACH_MAX = 25_000_000                          # 메일 한 통 상한(바이트, 인코딩 뒤) — 개인 Gmail 25MB, 넘으면 드라이브 링크
MSG_RESERVE = 100_000                            # 머리·본문·링크 몫으로 남겨 둠 — 첨부는 ATTACH_MAX - 이것까지(261205-59)
PART_HEAD = 500                                  # 첨부 한 개의 MIME 머리(이름·종류) 몫
MAX_RCPT = 100                                   # 한 통 받는 사람 상한(Gmail 500 보다 작게)
DRIVE_FOLDER = "PolyCardex 보낸 파일"             # 드라이브 링크로 올릴 폴더(이 앱이 만든 폴더)


class MailError(Exception):
    """보내기 실패 — why = drive(드라이브 권한 없음)·drive_off(Drive API 꺼짐)·perm(권한 없음)·api_off(Gmail API 꺼짐)·
    rate(한도)·net(연결 안 됨)·unknown(보냈는지 모름)·other."""

    def __init__(self, why: str, detail: str = ""):
        super().__init__(why)
        self.why = why
        self.detail = detail


def mail_size(n: int) -> int:
    """원본 n 바이트 첨부가 메일에 실리는 크기 — base64(3바이트 → 4글자)에 76글자마다 줄바꿈(CRLF), 머리 몫 더함.
    Gmail 25MB 는 인코딩 뒤 메일 크기라 원본 크기로 재면 원본 24MB 가 약 33MB 가 되어 막혔다(점검 261205-47 J1 사용자 결정 ①, 261205-59).
    실제로 인코딩하지 않고 같은 길이를 셈으로."""
    b64 = (max(0, int(n)) + 2) // 3 * 4
    return b64 + (b64 + 75) // 76 * 2 + PART_HEAD


def limit_mb() -> tuple:
    """화면 문구용 (메일 한도 MB, 원본으로 약 몇 MB 까지) — 문구의 숫자는 여기서만(점검 261205-47 L8)."""
    room = ATTACH_MAX - MSG_RESERVE - PART_HEAD
    raw = room * 3 // 4 * 76 // 78                     # mail_size 를 거꾸로(대략, 내림)
    return ATTACH_MAX // 1_000_000, raw // 1_000_000


def split_attach(files, limit: int = None, size=os.path.getsize) -> tuple:
    """(첨부, 드라이브 링크) — 메일에 실리는 크기(`mail_size`) 합이 limit 을 넘으면 큰 파일부터 링크로 돌린다. 둘 다 처음 차례 그대로.
    limit 기본 = ATTACH_MAX - MSG_RESERVE."""
    limit = ATTACH_MAX - MSG_RESERVE if limit is None else limit
    files = [str(f) for f in files or []]
    sz = {f: mail_size(size(f)) for f in files}
    total = sum(sz.values())
    link = set()
    for f in sorted(files, key=lambda x: -sz[x]):
        if total <= limit:
            break
        link.add(f)
        total -= sz[f]
    return [f for f in files if f not in link], [f for f in files if f in link]


def default_subject(files) -> str:
    files = [str(f) for f in files or []]
    if not files:
        return ""
    first = os.path.basename(files[0])
    return first if len(files) == 1 else tr("{name} 외 {n}개").format(name=first, n=len(files) - 1)


def build_message(sender: str, bcc, subject: str, body: str, attach, links) -> bytes:
    """MIME 한 통 — 받는 사람 = sender, 숨은 참조 = bcc 모두, 첨부 = attach(경로), 본문 끝에 links [(이름, 주소)]."""
    m = EmailMessage(policy=SMTP)
    m["From"] = sender
    m["To"] = sender
    m["Bcc"] = ", ".join(bcc)
    m["Subject"] = subject or ""
    text = (body or "").rstrip()
    if links:
        lines = [tr("큰 파일은 구글 드라이브 링크로 보냅니다:")] + ["%s: %s" % (n, u) for n, u in links]
        text = (text + "\n\n" if text else "") + "\n".join(lines)
    m.set_content(text + "\n")
    for p in attach or []:
        ctype, _enc = mimetypes.guess_type(str(p))
        main, sub = (ctype or "application/octet-stream").split("/", 1)
        with open(p, "rb") as f:
            m.add_attachment(f.read(), maintype=main, subtype=sub, filename=os.path.basename(str(p)))
    return m.as_bytes()


API_OFF = ("accessNotConfigured", "SERVICE_DISABLED")   # 403 — 콘솔에서 Gmail API 를 켜지 않음(261205-15)


def _why(e, sending: bool = False, drive: bool = False) -> str:
    """갈래 — sending = Gmail 보내기 요청 중(응답을 못 받으면 보냈는지 모른다, 261205-15),
    drive = 드라이브 올림 단계(폴더·올리기·공유) — 그 403 은 Gmail 이 아니라 드라이브 갈래(점검 261205-27 M1, 261205-40)."""
    st = getattr(e, "status", 0) or 0
    if st == 403 and getattr(e, "reason", "") in API_OFF:
        return "drive_off" if drive else "api_off"
    if st == 403 and drive:
        return "drive"
    if st in (401, 403):
        return "perm"
    if st == 429:
        return "rate"
    if sending and (st == 0 or st >= 500):
        return "unknown"
    if st == 0:
        return "net"
    return "other"


def _detail(e) -> str:
    st = getattr(e, "status", 0) or 0
    r = getattr(e, "reason", "") or ""
    return ("HTTP %d" % st + (" · " + r if r else "")) if st else str(e)


def _drop(api, fids, why: str) -> None:
    """보내기가 실패하면 이번에 올린 '링크가 있는 누구나' 파일을 지운다(점검 261205-27 H1, 261205-29) —
    메일 없이 공개 파일만 남거나 다시 보낼 때마다 쌓이지 않게. 보냈는지 모르는 `unknown` 은 메일이 갔을 수 있어 그대로.
    지우기 실패는 넘어간다(본래 오류를 가리지 않게)."""
    if why == "unknown":
        return
    for fid in fids:
        try:
            api.delete_file(fid)
        except Exception:                        # noqa: BLE001
            pass


def send(api, sender: str, bcc, subject: str, body: str, files, drive_ok: bool, progress=None) -> dict:
    """보내기 — api = `gsync_api.Api`(접근 토큰을 주는 함수가 든). 반환 {'attached': n, 'links': m, 'rcpt': k}.
    progress(i, n) = 드라이브 올림·보내기 단계. 실패는 MailError."""
    from viewer.bizcard.gsync_api import ApiError, drive_link
    from viewer.bizcard.gsync_auth import AuthError
    attach, big = split_attach(files)
    if big and not drive_ok:
        raise MailError("drive")
    n = len(big) + 1
    links = []
    fids = []                                          # 이번에 올린 드라이브 파일 — 보내기가 실패하면 지운다(261205-29)
    sending = False
    drive = bool(big)                                  # 드라이브 올림 단계 — 오류 갈래를 가른다(261205-40)
    try:
        if big:
            folder = api.ensure_folder(DRIVE_FOLDER)
            for i, p in enumerate(big):
                if progress:
                    progress(i, n)
                mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
                fid = api.upload_big(p, os.path.basename(p), folder, mime)
                fids.append(fid)
                api.share_anyone(fid)
                links.append((os.path.basename(p), drive_link(fid)))
        drive = False
        if progress:
            progress(n - 1, n)
        raw = build_message(sender, list(bcc), subject, body, attach, links)
        sending = True                                 # ★ 한 번만 — 다시 보내면 같은 메일이 여러 통(261205-15)
        api._req("POST", GMAIL_BASE + "/upload/gmail/v1/users/me/messages/send?uploadType=media", raw=raw,
                 ctype="message/rfc822", retry=False)
    except ApiError as e:
        why = _why(e, sending, drive)
        _drop(api, fids, why)
        raise MailError(why, _detail(e))
    except AuthError as e:                       # 토큰을 받지 못함(연결 끊김·철회)
        _drop(api, fids, "perm")
        raise MailError("perm", str(e))
    except BaseException:                        # 이 PC 에서 난 예외(파일 읽기 등) — 메일은 나가지 않았다
        _drop(api, fids, "other")
        raise
    if progress:
        progress(n, n)
    return {"attached": len(attach), "links": len(links), "rcpt": len(list(bcc))}
