# -*- coding: utf-8 -*-
"""발표 타이틀의 '남은 시간'(발표 SOT §6.11, 261211-181) — 겹 위 표시 `TitleTime`, 메뉴 `fill_time_menu`, 관리 창 한 줄 `TimeRow`.

값은 스타일의 `timer`(title_styles). 발표 시간(pres_timer)과는 글꼴·종료 알림 소리만 같이 쓰고 값·흐름은 따로다."""
from __future__ import annotations

import time
from datetime import datetime

from PyQt6.QtCore import QObject, QRectF, Qt, QTime, QTimer
from PyQt6.QtGui import QActionGroup, QColor, QFont, QFontMetricsF, QPainter
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSpinBox, QTimeEdit, QWidget

from viewer import title_styles as TS
from viewer.i18n import tr


def mode_names() -> dict:
    return {"off": tr("끄기"), "clock": tr("목표 시각까지"), "minutes": tr("보이는 시간(분)")}


def pos_names() -> dict:
    return {"bottom-right": tr("오른쪽 아래"), "bottom-left": tr("왼쪽 아래"), "top-right": tr("오른쪽 위"), "top-left": tr("왼쪽 위"),
            "center": tr("가운데")}


def size_names() -> dict:
    return {"normal": tr("보통"), "large": tr("크게"), "huge": tr("아주 크게")}


class TitleRuns:
    """'분' 으로 센 시간들 — 타이틀을 닫아도, 발표를 나갔다 와도 앱이 켜져 있는 동안 이어진다(사용자 결정)."""

    def __init__(self):
        self._end = {}                                         # 스타일 폴더 → 끝나는 때(monotonic)

    def start(self, st: TS.Style):
        """띄울 때 부른다 → 남은 초를 주는 함수. 끄기면 None."""
        t = st.timer()
        if t["mode"] == "clock":
            return lambda: TS.clock_left(t["at"], datetime.now())
        if t["mode"] != "minutes":
            return None
        k, now = str(st.folder), time.monotonic()
        if self._end.get(k, 0) <= now:                         # 처음이거나 지난번 것이 끝났다
            self._end[k] = now + t["minutes"] * 60
        end = self._end[k]
        return lambda: end - time.monotonic()

    def reset(self, st: TS.Style) -> None:
        self._end.pop(str(st.folder), None)

    def moved(self, old, new) -> None:
        if str(old) in self._end:
            self._end[str(new)] = self._end.pop(str(old))


class TitleTime(QWidget):
    """남은 시간 글 — 겹의 자식. 누름은 겹으로 지나간다. 0 이 되면 `on_end()` 한 번(띄울 때 이미 지났으면 부르지 않는다)."""

    def __init__(self, cover, left, pos: str, size: str, family: str, on_end):
        super().__init__(cover)
        self.setObjectName("presTitleTime")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._left, self._pos, self._size, self._family, self._on_end = left, pos, size, family, on_end
        s = left()
        self._live = s > 0
        self.text = TS.fmt_left(s)
        self._t = QTimer(self)
        self._t.setInterval(100)
        self._t.timeout.connect(self._tick)
        self.place()
        if self._live:
            self._t.start()

    def stop(self) -> None:
        self._live = False
        self._t.stop()

    def _tick(self) -> None:
        s = self._left()
        tx = TS.fmt_left(s)
        if tx != self.text:
            wide = len(tx) != len(self.text)
            self.text = tx
            if wide:
                self.place()
            self.update()
        if s <= 0 and self._live:
            self.stop()
            self._on_end()

    def _font(self, px: float) -> QFont:
        f = QFont(self._family) if self._family else QFont()
        f.setBold(True)
        f.setPixelSize(max(12, int(px)))
        return f

    def place(self) -> None:
        """겹 크기에 맞춘 글자·자리 — 숫자가 바뀌어도 흔들리지 않게 가장 넓은 숫자로 잰다."""
        c = self.parentWidget()
        w, h = max(1, c.width()), max(1, c.height())
        px = h * TS.TIMER_SIZES.get(self._size, 0.14)
        wide = "".join("8" if ch.isdigit() else ch for ch in self.text)
        tw = QFontMetricsF(self._font(px)).horizontalAdvance(wide)
        if tw > w * 0.85:                                      # 좁고 긴 창
            px *= w * 0.85 / tw
            tw = w * 0.85
        self._f = self._font(px)
        bw, bh, m = int(tw + px * 0.5), int(px * 1.25), int(h * 0.03)
        x = (w - bw) // 2 if self._pos == "center" else m if self._pos.endswith("left") else w - bw - m
        y = (h - bh) // 2 if self._pos == "center" else m if self._pos.startswith("top") else h - bh - m
        self.setGeometry(x, y, bw, bh)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        r = QRectF(self.rect())
        p.drawRoundedRect(r, r.height() * 0.15, r.height() * 0.15)
        p.setPen(QColor("#ffffff"))
        p.setFont(self._f)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text)


def _timer_of(st) -> dict:
    return (st if st is not None else TS.Style(".")).timer()


def _editors(st, put, prefix: str):
    """목표 시각·분 입력칸 — 바꾸면 그 방식이 켜진다(한 번에 끝나게)."""
    t = _timer_of(st)
    te = QTimeEdit()
    te.setDisplayFormat("HH:mm")
    te.setTime(QTime(*TS.parse_at(t["at"] or TS.suggest_at(datetime.now()))))
    te.setObjectName(prefix + "at")
    te.timeChanged.connect(lambda v: put(mode="clock", at=v.toString("HH:mm")))
    sp = QSpinBox()
    sp.setRange(1, TS.MINUTES_MAX)
    sp.setValue(t["minutes"])
    sp.setSuffix(tr(" 분"))
    sp.setObjectName(prefix + "min")
    sp.valueChanged.connect(lambda v: put(mode="minutes", minutes=v))
    for w in (te, sp):
        w.setFixedWidth(92)
    return te, sp


def _mode_values(mode: str, te) -> dict:
    """방식만 골랐을 때 저장할 것 — 목표 시각은 지금 칸에 보이는 시각을 함께."""
    return {"mode": mode, "at": te.time().toString("HH:mm")} if mode == "clock" else {"mode": mode}


def _choose(menu, names, cur, slot, prefix) -> dict:
    """하나만 고르는 항목들."""
    g, out = QActionGroup(menu), {}
    for k, text in names.items():
        a = menu.addAction(text)
        a.setObjectName(prefix + k)
        a.setCheckable(True)
        g.addAction(a)
        a.setChecked(k == cur)
        a.triggered.connect(lambda _=False, k=k: slot(k))
        out[k] = a
    return out


class _InRow(QObject):
    """메뉴 항목 줄의 오른쪽에 입력칸을 얹는다(261211-195) — 체크·글은 보통 항목 그대로라 글 시작이 저절로 맞는다."""
    GAP, RIGHT = 24, 10

    def __init__(self, menu, pairs):
        super().__init__(menu)
        self.menu, self.pairs = menu, pairs
        fm = menu.fontMetrics()
        from viewer.widgets.presentation import MENU_TEXT_INDENT, _MENU_INDENT_CACHE
        x = _MENU_INDENT_CACHE.get("x", MENU_TEXT_INDENT) + 16                 # 체크 칸은 OS 스타일마다 달라 넉넉히
        menu.setMinimumWidth(max(x + fm.horizontalAdvance(a.text()) + self.GAP + w.width() + self.RIGHT for a, w in pairs))
        for _a, w in pairs:
            w.setParent(menu)
            if menu.styleSheet():                                               # 발표 창의 어두운 메뉴 — 본 창 메뉴는 앱 테마 그대로
                w.setStyleSheet("color:#f0f0f0;background:#3a3a3d;")
        menu.aboutToShow.connect(self.place)
        menu.aboutToShow.connect(lambda: QTimer.singleShot(0, self.place))

    def place(self) -> None:
        for a, w in self.pairs:
            r = self.menu.actionGeometry(a)
            w.setGeometry(r.right() - w.width() - self.RIGHT, r.top() + 2, w.width(), r.height() - 4)
            w.show()
            w.raise_()


def fill_time_menu(menu, ctl, st) -> None:
    """`남은 시간 ▸` — 방식 셋(값은 그 줄 오른쪽에), 자리·크기."""
    acts, t = {}, st.timer()

    def put(**kv):
        ctl.set_timer(st, **kv)
        acts[st.timer()["mode"]].setChecked(True)
    te, sp = _editors(st, put, "title_time_")
    acts.update(_choose(menu, mode_names(), t["mode"], lambda k: put(**_mode_values(k, te)), "title_time_"))
    _InRow(menu, ((acts["clock"], te), (acts["minutes"], sp)))
    menu.addSeparator()
    for text, names, key in ((tr("자리"), pos_names(), "pos"), (tr("크기"), size_names(), "size")):
        sub = menu.addMenu(text)
        sub.setStyleSheet(menu.styleSheet())
        _choose(sub, names, t[key], lambda k, key=key: ctl.set_timer(st, **{key: k}), "title_time_%s_" % key)


class TimeRow(QWidget):
    """타이틀 관리 창의 '남은 시간' 한 줄 — 바꾸면 `put(값들)`."""

    def __init__(self, put, parent=None):
        super().__init__(parent)
        self._put = put
        h = self._h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel(tr("남은 시간")))
        self.at = self.mins = None
        self.mode = self._combo(mode_names(), "title_row_mode", lambda k: self._put(**_mode_values(k, self.at)))
        self.pos = self._combo(pos_names(), "title_row_pos", lambda k: self._put(pos=k))
        self.size_box = self._combo(size_names(), "title_row_size", lambda k: self._put(size=k))
        h.addStretch(1)

    def _combo(self, names, obj, slot):
        c = QComboBox()
        c.setObjectName(obj)
        for k, text in names.items():
            c.addItem(text, k)
        c.activated.connect(lambda _i: slot(c.currentData()))
        self._h.addWidget(c)
        return c

    def load(self, st, editable: bool) -> None:
        """다른 스타일 — 입력칸을 그 값으로 새로 만든다(신호 없이)."""
        for w in (self.at, self.mins):
            if w is not None:
                self._h.removeWidget(w)
                w.hide()
                w.deleteLater()
        self.at, self.mins = _editors(st, self._put, "title_row_")
        self._h.insertWidget(2, self.at)
        self._h.insertWidget(3, self.mins)
        self.sync(st)
        self.setEnabled(editable)

    def sync(self, st) -> None:
        t = _timer_of(st)
        for c, k in ((self.mode, "mode"), (self.pos, "pos"), (self.size_box, "size")):
            c.setCurrentIndex(c.findData(t[k]))
        self.at.setVisible(t["mode"] == "clock")
        self.mins.setVisible(t["mode"] == "minutes")
        for c in (self.pos, self.size_box):
            c.setEnabled(t["mode"] != "off")
