"""261211-95(사진 보기 SOT §4.1·디자인 SOT §4.5 '지금 모드 표시', 사용자 지시): 지금 모드 아이콘 아래의 은은한 빛.

모양 네 가지(설정 키 `mode_mark`) — `dot` 빛 점(기본)·`line` 빛 밑줄·`ring` 작은 원·`none` 표시 안 함.
색은 강조 파랑 `icons.ACCENT["play"]`(라이트·다크 토큰). 단추 `ModeButton` 이 아이콘을 그린 뒤 아래 가장자리에 그린다.
"""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QRadialGradient, QLinearGradient
from PyQt6.QtWidgets import QToolButton

from viewer.i18n import tr_noop

SHAPES = ("dot", "line", "ring", "none")
DEFAULT = "dot"
NAMES = {"dot": tr_noop("빛 점"), "line": tr_noop("빛 밑줄"), "ring": tr_noop("작은 원"), "none": tr_noop("표시 안 함")}
CORE_A = 0.85                       # 알맹이 불투명도
GLOW_A = 0.35                       # 번짐 시작 불투명도(바깥으로 0)


def norm(shape) -> str:
    return shape if shape in SHAPES else DEFAULT


def _color(dark) -> QColor:
    from viewer.widgets.icons import ACCENT
    if dark is None:
        try:
            from viewer import theme
            dark = theme.is_dark()
        except Exception:
            dark = False
    return QColor(ACCENT["play"][bool(dark)])


def _alpha(c: QColor, a: float) -> QColor:
    c = QColor(c)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def paint(p: QPainter, cx: float, cy: float, shape: str, dark=None) -> None:
    """(cx, cy) 를 가운데로 모양 하나를 그린다 — 단추·콤보 그림이 함께 쓴다."""
    shape = norm(shape)
    if shape == "none":
        return
    c = _color(dark)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    if shape == "dot":
        g = QRadialGradient(QPointF(cx, cy), 3.5)
        g.setColorAt(0.0, _alpha(c, GLOW_A))
        g.setColorAt(1.0, _alpha(c, 0.0))
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), 3.5, 3.5)
        p.setBrush(_alpha(c, CORE_A))
        p.drawEllipse(QPointF(cx, cy), 1.5, 1.5)
    elif shape == "line":
        g = QLinearGradient(QPointF(cx - 7, cy), QPointF(cx + 7, cy))
        g.setColorAt(0.0, _alpha(c, 0.0))
        g.setColorAt(0.5, _alpha(c, GLOW_A))
        g.setColorAt(1.0, _alpha(c, 0.0))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(cx - 7, cy - 1.5, 14, 3), 1.5, 1.5)
        g2 = QLinearGradient(QPointF(cx - 6, cy), QPointF(cx + 6, cy))
        g2.setColorAt(0.0, _alpha(c, 0.0))
        g2.setColorAt(0.5, _alpha(c, CORE_A))
        g2.setColorAt(1.0, _alpha(c, 0.0))
        p.setBrush(g2)
        p.drawRoundedRect(QRectF(cx - 6, cy - 0.75, 12, 1.5), 0.75, 0.75)
    else:                                   # ring
        g = QRadialGradient(QPointF(cx, cy), 4.0)
        g.setColorAt(0.5, _alpha(c, GLOW_A))
        g.setColorAt(1.0, _alpha(c, 0.0))
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), 4.0, 4.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_alpha(c, CORE_A), 1.0))
        p.drawEllipse(QPointF(cx, cy), 2.5, 2.5)
    p.restore()


def mark_icon(shape: str, dark=None, w: int = 20, h: int = 10, dpr: float = 2.0) -> QIcon:
    """환경설정 콤보 항목 그림 — 그 모양 하나."""
    pm = QPixmap(int(w * dpr), int(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    try:
        paint(p, w / 2.0, h / 2.0, shape, dark)
    finally:
        p.end()
    return QIcon(pm)


class ModeButton(QToolButton):
    """지금 모드 아이콘 — 아이콘을 그린 뒤 아래 가운데에 빛(`mark`). 탭 줄 높이는 그대로(가장자리 3px 안)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mark = DEFAULT

    def mark(self) -> str:
        return self._mark

    def set_mark(self, shape) -> None:
        shape = norm(shape)
        if shape != self._mark:
            self._mark = shape
            self.update()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self._mark == "none":
            return
        p = QPainter(self)
        try:
            paint(p, self.width() / 2.0, self.height() - 2.5, self._mark)
        finally:
            p.end()
