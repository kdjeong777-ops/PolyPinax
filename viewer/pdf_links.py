# -*- coding: utf-8 -*-
"""본문 PDF 안의 웹·메일 주소 링크 — 주소 거르기와 확인 창 (261211-206, 입력 SOT §4.2 '웹 주소').

`viewer/hyperlinks.py`(앱이 거는 하이퍼링크 — https·허용 도메인, 확인 없이 열림)와 **다른 규칙**이다. 여기는 남이 만든 PDF 의
링크라 도메인을 가리지 않는 대신, 실제로 열 주소 전체를 보이고 사용자가 [열기] 를 눌러야만 연다.
보이는 주소 = 여는 주소: 풍선·확인 창·열기가 모두 `web_target` 이 돌려준 글 하나를 쓴다.
"""
from __future__ import annotations

import re
import unicodedata

from viewer.i18n import tr

MAX_URL = 4096                    # 이보다 긴 주소는 링크로 치지 않는다(확인 창에서 다 읽을 수 없다)
TIP_MAX = 120                     # 풍선에 보일 글 수 — 전체는 확인 창
SCHEMES = ("http", "https", "mailto")


def web_target(uri):
    """열어도 되는 주소면 깨끗한 ASCII 글 하나, 아니면 None. 파일·스크립트·프로그램·앱 표식(`polypdf-resign:`)은 None."""
    from PyQt6.QtCore import QUrl
    if not isinstance(uri, str):
        return None
    # 제어(Cc)·서식(Cf — 양방향 뒤집기·폭 없는 글자)·줄 나눔(Zl·Zp)은 보이는 글을 속일 수 있다
    s = "".join(c for c in uri if unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp", "Cs")).strip()
    m = re.match(r"([A-Za-z][A-Za-z0-9+.\-]*):", s)
    if not s or len(s) > MAX_URL or not m or m.group(1).lower() not in SCHEMES:
        return None
    q = QUrl(s, QUrl.ParsingMode.TolerantMode)
    if not q.isValid() or q.scheme().lower() not in SCHEMES:
        return None
    if q.scheme().lower() == "mailto":
        if not q.path().strip() or re.search(r"[?&]attach(ment)?=", s, re.I):
            return None
    elif not q.host() or "@" in q.authority(QUrl.ComponentFormattingOption.FullyEncoded):
        return None
    out = bytes(q.toEncoded(QUrl.ComponentFormattingOption.FullyEncoded)).decode("ascii", "ignore")
    return out if out and len(out) <= MAX_URL else None


def site_of(url: str) -> str:
    """확인 창에 굵게 보일 곳 — 사이트 이름 또는 받는 사람."""
    from PyQt6.QtCore import QUrl
    q = QUrl(url)
    if q.scheme().lower() == "mailto":
        return q.path(QUrl.ComponentFormattingOption.FullyEncoded)
    return q.host(QUrl.ComponentFormattingOption.FullyEncoded)


def tip_text(url: str) -> str:
    """풍선 글 — 길면 가운데를 줄인다(앞 = 사이트, 뒤 = 파일 이름이 보이게)."""
    if len(url) <= TIP_MAX:
        return url
    head = TIP_MAX * 2 // 3
    return url[:head] + " … " + url[-(TIP_MAX - head):]


def open_external(url: str) -> bool:
    """기본 브라우저·메일 프로그램으로 — 검사는 이 함수를 가짜로 바꾼다."""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices
    return bool(QDesktopServices.openUrl(QUrl(url, QUrl.ParsingMode.StrictMode)))


def build_dialog(parent, url: str):
    """확인 창 — 사이트 이름 + 주소 전체. 처음 초점·Enter = [취소](문서를 만든 사람이 정한 곳으로 나가는 일)."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QTextOption
    from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout
    mail = url.lower().startswith("mailto:")
    dlg = QDialog(parent)
    dlg.setWindowTitle(tr("링크 열기"))
    v = QVBoxLayout(dlg)
    lb = QLabel(tr("메일 프로그램으로 엽니다.") if mail else tr("이 문서의 링크를 웹 브라우저로 엽니다."))
    v.addWidget(lb)
    site = QLabel(site_of(url))
    site.setObjectName("linkSite")
    site.setTextFormat(Qt.TextFormat.PlainText)
    site.setWordWrap(True)
    f = site.font()
    f.setBold(True)
    site.setFont(f)
    v.addWidget(site)
    ed = QPlainTextEdit(url)                       # 길어도 전부 읽을 수 있게(스크롤) — 글만, 고치지 못함
    ed.setObjectName("linkUrl")
    ed.setReadOnly(True)
    ed.setTabChangesFocus(True)
    ed.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
    ed.setFixedHeight(ed.fontMetrics().lineSpacing() * 4 + 14)
    v.addWidget(ed)
    row = QHBoxLayout()
    row.addStretch(1)
    ok = QPushButton(tr("열기"))
    ok.setObjectName("linkOpen")
    ok.setAutoDefault(False)
    no = QPushButton(tr("취소"))
    no.setDefault(True)
    ok.clicked.connect(dlg.accept)
    no.clicked.connect(dlg.reject)
    row.addWidget(ok)
    row.addWidget(no)
    v.addLayout(row)
    dlg.resize(460, dlg.sizeHint().height())
    no.setFocus()
    return dlg


def ask_and_open(parent, url: str) -> bool:
    """확인 창을 거쳐 연다. 열었으면 True."""
    from PyQt6.QtWidgets import QDialog, QMessageBox
    from viewer.modal_util import run_modal
    url = web_target(url)                          # 누가 부르든 여기서 다시 거른다
    if url is None:
        return False
    if run_modal(build_dialog(parent, url)) != QDialog.DialogCode.Accepted:
        return False
    if not open_external(url):
        QMessageBox.warning(parent, tr("열 수 없음"), tr("링크를 여는 중 문제가 발생했습니다."))
        return False
    return True
