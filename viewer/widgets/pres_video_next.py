# -*- coding: utf-8 -*-
"""사진 모드 슬라이드쇼 — '동영상 끝나면 다음 파일' 걸음과 가운데 이름 상자 (261211-116, 발표 SOT §6.4).

동영상이 끝나면(발표 창 `_video_next` 가 켜져 있을 때 — 자동 넘김 간격과 상관없이) 넘김 차례의 **다음 파일**로 간다.
클라우드 전용 동영상은 건너뛰고(내려받지 않음), 마지막 뒤에는 처음 파일로. 새 차례가 동영상이면 첫 화면에서 멈춘 채
가운데 둥근 상자에 `이름(확장자 없이)  i / n` 을 `NAME_BOX_MS` 보인 뒤 재생한다(사진이면 상자만 — 그 뒤는 자동 넘김 규칙)."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QLabel

from viewer.theme import MEDIA_TRACK

NAME_BOX_MS = 1000
BOX_CSS = ("#presNameBox{background:rgba(18,18,22,0.86);color:#fff;border:1px solid %s;"
           "border-radius:12px;padding:10px 22px;}") % MEDIA_TRACK


class NameBox(QLabel):
    """가운데 이름 상자(디자인 SOT §2.5 '이름 상자') — 마우스를 막지 않는다."""

    def __init__(self, pres):
        super().__init__(pres)
        self.setObjectName("presNameBox")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(BOX_CSS)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.hide)
        self.hide()

    def flash(self, text: str, ms: int = NAME_BOX_MS) -> None:
        pres = self.parentWidget()
        f = self.font()
        f.setPixelSize(max(16, pres.height() // 24))
        self.setFont(f)
        self.setText(text)
        self.adjustSize()
        self.move(max(0, (pres.width() - self.width()) // 2), max(0, (pres.height() - self.height()) // 2))
        self.show()
        self.raise_()
        self._t.start(int(ms))


def _box(pres) -> NameBox:
    b = pres.__dict__.get("_name_box")
    if b is None:
        b = pres.__dict__["_name_box"] = NameBox(pres)
    return b


def _order(pres) -> list:
    fn = getattr(pres, "_sibling_list", None)
    try:
        return [str(Path(p)) for p in (fn() or [])] if callable(fn) else []
    except Exception:
        return []


def next_path(pres):
    """차례대로 다음 파일 — 클라우드 전용 동영상은 건너뛰고, 마지막 뒤에는 처음으로. 갈 곳이 없으면 None."""
    from viewer import video_io
    lst = _order(pres)
    if not lst:
        return None
    cur = str(Path(str(pres._path)))
    i = lst.index(cur) if cur in lst else -1
    n = len(lst)
    for k in range(1, n + 1):
        p = lst[(i + k) % n]
        if p == cur:
            return None
        try:
            if video_io.is_video(p) and video_io.is_cloud(p):
                continue                                   # 받지 않은 동영상 — 건너뜀(동영상 보기 SOT §4.7)
        except Exception:
            pass
        return p
    return None


def label_for(pres, path: str) -> str:
    lst = _order(pres)
    p = str(Path(path))
    name = Path(p).stem
    return "%s  %d / %d" % (name, lst.index(p) + 1, len(lst)) if p in lst else name


def step(pres) -> bool:
    """동영상이 끝났다 — 다음 파일로 가서 (동영상이면 첫 화면에서 멈춘 채) 이름 상자 뒤 재생. 갔으면 True."""
    from viewer import video_io
    p = next_path(pres)
    if p is None:
        return False
    is_vid = video_io.is_video(p)
    pres.__dict__["_video_hold"] = is_vid           # PresentPlayback.sync 가 보고 곧바로 재생하지 않는다
    try:
        pres._switch_file(p, to_end=False)
    finally:
        pres.__dict__["_video_hold"] = False
    pres._auto_restart()
    _box(pres).flash(label_for(pres, p))
    if is_vid:
        QTimer.singleShot(NAME_BOX_MS, lambda: _play_if_still(pres, p))
    return True


def _play_if_still(pres, path: str) -> None:
    """상자를 보인 뒤 — 그 사이 다른 파일로 넘어가지 않았으면 재생."""
    try:
        if str(Path(str(pres._path))) != str(Path(path)):
            return
        pb = pres.__dict__.get("_polyvid_present")
        if pb is not None and pb.path and not pb.playing():
            pb.play()
    except RuntimeError:
        pass                                          # 창이 닫혔다
