# -*- coding: utf-8 -*-
"""명함에 사진·문서 추가 — 문서를 구글 드라이브에 원본 그대로 올려 링크를 명함 웹 주소 칸에 (명함 SOT §5.33, D37, 261207-32).

폴더 `DRIVE_FOLDER`(이 앱이 만든 폴더 — `drive.file` 범위), 공유 '링크가 있는 누구나 보기'(D37 사용자 결정), 링크 끝 `?s=doc`
(구글 싱크의 면 이름표 front·back·photo<n> 과 겹치지 않는 이 앱 표시). Qt 없음 · 배경 스레드에서 부른다(`DocUploadWorker`).
실패하면 이번에 올린 파일을 지운다(공개 파일만 남지 않게 — `mailsend._drop` 과 같은 규칙). 오류 글에 파일 이름·토큰을 싣지 않는다(§2.1 의 3).
"""
from __future__ import annotations

import mimetypes
import os

DRIVE_FOLDER = "PolyCardex 명함 문서"           # 이 앱이 만든 폴더 — 구글 싱크 사진 폴더·이메일 'PolyCardex 보낸 파일' 과 따로
DOC_SIDE = "doc"                                 # 링크 끝 `?s=doc`


def doc_link(file_id: str) -> str:
    from viewer.bizcard.gsync_api import drive_link
    return drive_link(file_id) + "?s=" + DOC_SIDE


def merge_urls(urls, links) -> list:
    """웹 주소 칸 끝에 링크를 더한다 — 같은 드라이브 파일 id 는 한 번(이미 있으면 그대로)."""
    from viewer.bizcard.gsync import parse_drive_url
    out = [str(u) for u in urls or [] if u]
    have = {(parse_drive_url(u) or ("",))[0] for u in out}
    have.discard("")
    for u in links or []:
        fid = (parse_drive_url(u) or ("",))[0]
        if fid and fid in have:
            continue
        out.append(u)
        have.add(fid)
    return out


def upload(api, files, progress=None) -> list:
    """문서들을 올리고 공유 — 반환 = 링크들(차례 그대로). 실패는 `mailsend.MailError`(갈래 drive·drive_off·perm·rate·net·other),
    그때는 이번에 올린 파일을 지운다."""
    from viewer.bizcard.gsync_api import ApiError
    from viewer.bizcard.gsync_auth import AuthError
    from viewer.bizcard import mailsend as MS
    files = [str(f) for f in files or []]
    links, fids = [], []
    try:
        folder = api.ensure_folder(DRIVE_FOLDER)
        for i, p in enumerate(files):
            if progress:
                progress(i, len(files))
            mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
            fid = api.upload_big(p, os.path.basename(p), folder, mime)
            fids.append(fid)
            api.share_anyone(fid)
            links.append(doc_link(fid))
    except ApiError as e:
        why = MS._why(e, False, True)
        MS._drop(api, fids, why)
        raise MS.MailError(why, MS._detail(e))
    except AuthError as e:
        MS._drop(api, fids, "perm")
        raise MS.MailError("perm", str(e))
    except BaseException:
        MS._drop(api, fids, "other")
        raise
    if progress:
        progress(len(files), len(files))
    return links
