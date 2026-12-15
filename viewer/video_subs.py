"""옆 자막 글자 층 한 길 (동영상 보기 SOT §4.14, 261211-110).

같은 이름 자막 파일(.srt·.vtt·.smi·.ass — `video_io.find_subs`·`read_subs`)을 재생 면 장면 아래쪽에 글자로 그린다.
본문 재생(`VideoPlayback`)·슬라이드쇼(`PresentPlayback`)·전체 화면 겹(`MediaOverlay`)·구간 창(`_RangeDialog`)이 이 층 하나를 쓴다.
동영상 안 자막 트랙은 Qt 재생 면이 스스로 그린다(트랙만 고름) — 이 층은 옆 파일만.
켬·끔은 `picture.video_subs`(기본 켬) 하나 — 어느 보기에서 바꿔도 같은 값.
"""
from __future__ import annotations

from pathlib import Path


def enabled(mw) -> bool:
    """자막 켬(기억, 기본 켬) — 설정을 못 읽으면 켬."""
    try:
        return bool(mw._photo_prefs().get("video_subs", True))
    except Exception:
        return True


def load_files(path, cloud: bool = False) -> list:
    """[(파일, [(시작 ms, 끝 ms, 글)])] — 같은 이름 자막을 읽는다(작은 글자 파일, 메인에서 한 번). 클라우드 전용 동영상은 읽지 않는다."""
    from viewer import video_io
    out = []
    if not path or cloud:
        return out
    for f in video_io.find_subs(path):
        if video_io._cloud_only(f):                    # 261211-112: 클라우드 전용 자막 파일은 읽지 않는다(메인에서 받기를 기다린다)
            continue
        cues = video_io.read_subs(f)
        if cues:
            out.append((f, cues))
    return out


class SubLayer:
    """장면 위 글자 층 — 흰 글자 + 반투명 검은 띠, 글자 크기 = 맞출 칸 높이의 1/20, 아래 가운데."""

    def __init__(self, scene):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QBrush, QColor, QPen
        from PyQt6.QtWidgets import QGraphicsRectItem, QGraphicsSimpleTextItem
        self.scene = scene
        self.files: list = []
        self.index = None             # 보이는 옆 파일 차례(None = 끔)
        self._shown = ""
        self._rect = None
        self.bg = QGraphicsRectItem()
        self.bg.setBrush(QBrush(QColor(0, 0, 0, 150)))
        self.bg.setPen(QPen(Qt.PenStyle.NoPen))
        self.bg.setZValue(10)
        self.txt = QGraphicsSimpleTextItem()
        self.txt.setBrush(QBrush(QColor(255, 255, 255)))
        self.txt.setZValue(11)
        for it in (self.bg, self.txt):
            it.hide()
            scene.addItem(it)

    def load(self, path, on: bool = True, cloud: bool = False) -> None:
        """그 동영상의 옆 자막을 읽고, 켬이면 첫 파일을 고른다."""
        self.files = load_files(path, cloud)
        self.index = 0 if (self.files and on) else None
        self.set_text("")

    def clear(self) -> None:
        self.files, self.index = [], None
        self.set_text("")

    def choose(self, index) -> None:
        self.index = index if (index is not None and 0 <= index < len(self.files)) else None
        if self.index is None:
            self.set_text("")

    def update(self, ms) -> None:
        """그 시각 글(재생기 positionChanged 에서)."""
        from viewer import video_io
        if self.index is None:
            self.set_text("")
            return
        self.set_text(video_io.sub_at(self.files[self.index][1], int(ms)))

    def text(self) -> str:
        return self._shown

    def set_text(self, text: str) -> None:
        if text == self._shown:
            return
        self._shown = text
        self.txt.setText(text)
        self.layout(self._rect)

    def layout(self, rect=None) -> None:
        """`rect`(장면 좌표 — 없으면 장면 전체) 아래쪽 가운데에 놓는다."""
        from PyQt6.QtGui import QFont
        self._rect = rect
        on = bool(self._shown)
        self.bg.setVisible(on)
        self.txt.setVisible(on)
        if not on:
            return
        r = rect if rect is not None else self.scene.sceneRect()
        x0, y0 = r.x(), r.y()
        w, h = max(1.0, r.width()), max(1.0, r.height())
        f = QFont(self.txt.font())
        f.setPixelSize(max(12, int(h / 20)))
        self.txt.setFont(f)
        br = self.txt.boundingRect()
        x = x0 + (w - br.width()) / 2.0
        y = y0 + h - br.height() - h * 0.05
        self.txt.setPos(x, y)
        pad = f.pixelSize() * 0.3
        self.bg.setRect(x - pad, y - pad * 0.5, br.width() + 2 * pad, br.height() + pad)

    def names(self) -> list:
        return [Path(f).name for f, _c in self.files]
