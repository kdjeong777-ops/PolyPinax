# -*- coding: utf-8 -*-
"""리본 단추 잉크 재기(검사 도우미) — 261207-29(디자인 SOT §2.9.3 '단추 안 가운데').

`measure(b)` → (왼쪽 여백, 오른쪽 여백, 종류) 논리 px. 본체 = 테두리 안쪽(분할은 SC_ToolButtonMenu 왼쪽까지, 펼침은 ▾ 잉크와 그 오른쪽 빈 칸만큼 뺀다),
왼쪽 = 그림 상자 왼쪽(그림 안 투명 가장자리는 뺀다), 오른쪽 = 글 잉크 오른쪽. 쓰는 곳: test_design_ribbon_center_261207·test_design_split_center_261128."""
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QStyle, QStyleOptionToolButton, QToolButton

TOL = 3.0          # 잉크 가장자리 반올림·글자 모양 — 실측 대부분 ≤ 2
EDGE = 2           # margin 1 + border 1


def icon_inset(b):
    n = b.iconSize().width()
    img = b.icon().pixmap(n, n).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    dpr = img.devicePixelRatio() or 1.0
    for x in range(img.width()):
        if any(img.pixelColor(x, y).alpha() > 40 for y in range(img.height())):
            return x / dpr
    return 0.0


def measure(b):
    """(왼쪽 여백, 오른쪽 여백, 종류) — 논리 px. 잴 잉크가 없으면 None."""
    img = b.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    dpr = img.devicePixelRatio() or 1.0
    W, H = img.width(), img.height()
    bg = img.pixelColor(int(EDGE * dpr) + 1, H // 2).lightness()
    cols = [x for x in range(int((EDGE + 1) * dpr), W - int((EDGE + 1) * dpr))
            if any(abs(img.pixelColor(x, y).lightness() - bg) > 45 for y in range(int(4 * dpr), H - int(4 * dpr)))]
    if not cols:
        return None
    w = W / dpr
    a = b.defaultAction()
    has_menu = b.menu() is not None or (a is not None and a.menu() is not None)
    if has_menu and b.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup:
        opt = QStyleOptionToolButton(); b.initStyleOption(opt)
        body_r = b.style().subControlRect(QStyle.ComplexControl.CC_ToolButton, opt, QStyle.SubControl.SC_ToolButtonMenu, b).left()
        cols = [x for x in cols if x / dpr < body_r - 1]
        kind = "분할"
    elif has_menu:
        cl = []
        for x in cols:
            if cl and x - cl[-1][1] <= int(3 * dpr):
                cl[-1][1] = x
            else:
                cl.append([x, x])
        arrow = cl[-1]
        cols = [x for x in cols if x < arrow[0]]
        body_r = arrow[0] / dpr - ((w - EDGE) - (arrow[1] + 1) / dpr)      # ▾ 오른쪽 빈 칸만큼 왼쪽도 ▾ 자리
        kind = "펼침"
    else:
        body_r = w - EDGE
        kind = "보통"
    if not cols:
        return None
    left = cols[0] / dpr - EDGE
    if b.toolButtonStyle() == b.toolButtonStyle().ToolButtonTextBesideIcon and not b.icon().isNull():
        left -= icon_inset(b)
    return left, body_r - (cols[-1] + 1) / dpr, kind
