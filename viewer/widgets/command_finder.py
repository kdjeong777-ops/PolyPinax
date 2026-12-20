# -*- coding: utf-8 -*-
"""명령 찾기 — 이름 일부로 탭·메뉴 명령을 찾아 실행하는 작은 창 (261211-213, 입력 SOT §3.2.9).

목록을 따로 두지 않는다 — 리본 카탈로그(`ribbon_catalog`)와 단축키 표(`_sc_defs`)를 열 때마다 읽는다. 실행도 그 액션·단축키 그대로다.
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QEvent, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (QApplication, QDialog, QHeaderView, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout)

from viewer.i18n import tr

# 편집 모드가 아니면 아무 일도 하지 않는 단축키(`_draw_sc_*`·되돌리기) — 손바닥(draw_pan)은 두 모드 모두
EDIT_ONLY = ("draw_pen_", "draw_mode", "draw_erase", "draw_clear", "edit_undo", "edit_redo")
# 사진 모드에서 할 일이 없는 단축키(리본 명령이 없어 `PHOTO_OFF_CMDS` 로 가려지지 않는 것)
PDF_ONLY = ("bm_expand_all", "bm_collapse_all", "add_bookmark", "new_page", "hyperlink", "next_match", "prev_match")

_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_PAIR = {"ㄳ": "ㄱㅅ", "ㄵ": "ㄴㅈ", "ㄶ": "ㄴㅎ", "ㄺ": "ㄹㄱ", "ㄻ": "ㄹㅁ", "ㄼ": "ㄹㅂ", "ㄽ": "ㄹㅅ", "ㄾ": "ㄹㅌ",
         "ㄿ": "ㄹㅍ", "ㅀ": "ㄹㅎ", "ㅄ": "ㅂㅅ"}          # 입력기가 이어 친 두 초성을 묶은 글자


def squash(s: str) -> str:
    return "".join((s or "").split()).casefold()


def initials(s: str) -> str:
    """한글은 초성, 나머지는 그대로."""
    return "".join(_CHO[(ord(c) - 0xAC00) // 588] if "가" <= c <= "힣" else c for c in s)


class Command:
    """한 줄 — `run` 은 그 액션·단축키와 같은 길, `ok` 는 지금 쓸 수 있나(실행 직전에도 다시 묻는다)."""

    def __init__(self, cid, name, place, key, ok, run, tip="", menu=None):
        self.cid, self.name, self.place, self.key, self.tip = cid, name, place, key, tip
        self.ok, self.run, self.menu = ok, run, menu
        self._name = squash(name)
        self._hay = squash(name + " " + tip + " " + place)
        self._cho = initials(self._name)

    def rank(self, words) -> int | None:
        """낱말이 모두 맞으면 0(이름 앞)·1(이름 안)·2(툴팁·탭), 아니면 None."""
        worst = 0
        for w in words:
            if all(c in _CHO for c in w):
                i = self._cho.find(w)
                if i < 0:
                    return None
            else:
                i = self._name.find(w)
                if i < 0:
                    if w not in self._hay:
                        return None
                    worst = 2
                    continue
            worst = max(worst, 0 if i == 0 else 1)
        return worst


def collect(mw) -> list:
    """지금 이 창의 명령 — 리본 카탈로그 차례 뒤에 단축키만 있는 것. 숨은 명령은 넣지 않는다."""
    from viewer.widgets.ribbon import short_text
    out, seen, taken = [], set(), {"command_find"}
    cmds, defs, objs = mw._cmds, mw._sc_defs, mw._sc_objs
    by_act = {id(o): sid for sid, (k, o) in objs.items() if k == "action"}
    for cid, a in cmds.items():                  # 단추가 있는 단축키는 그 줄 하나로(숨은 명령의 단축키도 따로 내지 않는다)
        sid = a.property("keySid") or by_act.get(id(a))
        if sid:
            taken.add(str(sid))
    cat, _labels = mw.ribbon_catalog()
    for tab, ids in cat:
        place = short_text(tab)
        for cid in ids:
            a = cmds.get(cid)                    # 그룹 표시(mark.*)는 명령이 아니다
            if a is None or cid in seen or not a.isVisible():
                continue
            seen.add(cid)
            sid = a.property("keySid") or by_act.get(id(a))
            key = mw._sc_key(str(sid)) if sid else QKeySequence(a.shortcut()).toString(
                QKeySequence.SequenceFormat.NativeText)
            name, m = short_text(a.text()) or a.iconText(), a.menu()
            if name.replace(" ", "") != a.iconText().replace(" ", "") and a.iconText() not in name:
                name = "%s (%s)" % (name, a.iconText())        # 탭 단추 글과 메뉴 이름이 다르면 둘 다
            opens = m is not None and not a.property("ribbonSplit")
            out.append(Command(cid, name, place, key, a.isEnabled, a.trigger, a.toolTip(), m if opens else None))
            if m is None or cid.startswith("fav."):            # 최근·즐겨찾기 목록은 파일 이름이라 펼치지 않는다
                continue
            for b in m.actions():                # 하위 메뉴 안 명령 — id 가 있는 것은 카탈로그가 이미 준다
                t = short_text(b.text())
                if t and not b.isSeparator() and b.isVisible() and b.menu() is None and not b.property("cmd_id"):
                    out.append(Command(cid + ">" + t, short_text(a.iconText()) + " › " + t, place, "",
                                       lambda a=a, b=b: a.isEnabled() and b.isEnabled(), b.trigger, b.toolTip()))
    photo = bool(getattr(mw, "_photo_mode", False))
    for sid, (label, _key, group) in defs.items():
        kind, o = objs.get(sid, (None, None))
        if sid in taken or o is None:
            continue
        if kind == "action" and not o.isVisible():
            continue

        def ok(sid=sid, o=o):
            if not o.isEnabled():
                return False
            if sid.startswith(EDIT_ONLY) and not mw._in_edit():
                return False
            return not (photo and sid in PDF_ONLY)
        out.append(Command("key:" + sid, label, group, mw._sc_key(sid), ok,
                           o.trigger if kind == "action" else o.activated.emit))
    return out


class _Edit(QLineEdit):
    """한글 조합 중인 글자도 바로 거른다."""
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pre = ""
        self.textChanged.connect(lambda _t: self.changed.emit())

    def inputMethodEvent(self, e):
        super().inputMethodEvent(e)
        if e.preeditString() != self._pre:
            self._pre = e.preeditString()
            self.changed.emit()

    def query(self) -> str:
        i = self.cursorPosition()
        return self.text()[:i] + self._pre + self.text()[i:]


class CommandFinder(QDialog):
    WIDTH, HEIGHT = 560, 420
    FOCUS_WAIT_S = 0.4            # 커서가 앞 자리로 돌아오기를 기다리는 상한

    def __init__(self, mw):
        super().__init__(mw, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(tr("명령 찾기"))
        self.setObjectName("commandFinder")
        self.setStyleSheet("QDialog#commandFinder{border:1px solid palette(mid);}")
        self._mw = mw
        self._back = QApplication.focusWidget()
        self._done = False
        self.commands = collect(mw)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 6)
        v.setSpacing(6)
        self.edit = _Edit(self)
        self.edit.setPlaceholderText(tr("명령 이름 — 일부나 초성(ㅎㄱㅅㅈ)"))
        self.edit.setClearButtonEnabled(True)
        v.addWidget(self.edit)
        self.list = t = QTreeWidget(self)
        t.setColumnCount(3)
        t.setHeaderHidden(True)
        t.setRootIsDecorated(False)
        t.setUniformRowHeights(True)
        t.setFocusPolicy(Qt.FocusPolicy.NoFocus)          # 커서는 늘 찾기 칸
        t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        h = t.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        fm = t.fontMetrics()
        t.setColumnWidth(1, min(170, 20 + max([fm.horizontalAdvance(c.place) for c in self.commands] or [60])))
        t.setColumnWidth(2, min(170, 20 + max([fm.horizontalAdvance(c.key) for c in self.commands] or [60])))
        v.addWidget(t, 1)
        self.note = QLabel("")
        v.addWidget(self.note)
        self.edit.changed.connect(self.refill)
        self.edit.returnPressed.connect(self.run_current)
        t.itemClicked.connect(lambda it, _c: self.run_item(it))
        self.edit.installEventFilter(self)
        self.refill()

    @classmethod
    def open_for(cls, mw):
        old = mw.__dict__.get("_command_finder")
        if old is not None:
            try:
                if old.isVisible():
                    old.edit.setFocus()
                    return old
            except RuntimeError:                           # 이미 지워진 창
                pass
        d = cls(mw)
        mw._command_finder = d
        d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        d.resize(min(cls.WIDTH, max(320, mw.width() - 40)), min(cls.HEIGHT, max(220, mw.height() - 120)))
        d.move(mw.mapToGlobal(QPoint((mw.width() - d.width()) // 2, 70)))
        d.show()
        d.activateWindow()
        d.edit.setFocus()
        return d

    # ---- 목록 ----
    def refill(self) -> None:
        words = ["".join(_PAIR.get(ch, ch) for ch in w).casefold() for w in self.edit.query().split()]
        hits = []
        for i, c in enumerate(self.commands):
            r = c.rank(words)
            if r is not None:
                hits.append((r, i, c))
        hits.sort(key=lambda x: x[:2])
        t = self.list
        t.clear()
        first, rows = None, []
        for _r, _i, c in hits:
            it = QTreeWidgetItem([c.name, c.place, c.key])
            it.setData(0, Qt.ItemDataRole.UserRole, c)
            it.setToolTip(0, c.tip or c.name)
            if not c.ok():
                it.setDisabled(True)                      # 흐리게 · 고를 수 없음
            elif first is None:
                first = it
            rows.append(it)
        t.addTopLevelItems(rows)
        if first is not None:
            t.setCurrentItem(first)
            t.scrollToItem(first)
        if not rows:
            self.note.setText(tr("맞는 명령이 없습니다."))
        elif first is None:
            self.note.setText(tr("지금은 쓸 수 없는 명령입니다."))
        else:
            self.note.setText(tr("Enter 실행 · ↑↓ 고르기 · Esc 닫기 — 흐린 명령은 지금 쓸 수 없습니다"))

    def _step(self, n: int) -> None:
        t = self.list
        ok = [i for i in range(t.topLevelItemCount()) if not t.topLevelItem(i).isDisabled()]
        if not ok:
            return
        cur = t.indexOfTopLevelItem(t.currentItem()) if t.currentItem() is not None else -1
        k = ok.index(cur) if cur in ok else 0
        it = t.topLevelItem(ok[max(0, min(len(ok) - 1, k + n))])
        t.setCurrentItem(it)
        t.scrollToItem(it)

    def eventFilter(self, obj, e):
        if obj is self.edit and e.type() == QEvent.Type.KeyPress:
            page = max(1, self.list.viewport().height() // max(1, self.list.sizeHintForRow(0)) - 1)
            n = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: page, Qt.Key.Key_PageUp: -page}.get(e.key())
            if n is not None:
                self._step(n)
                return True
        return super().eventFilter(obj, e)

    def changeEvent(self, e):
        super().changeEvent(e)
        if (e.type() == QEvent.Type.ActivationChange and self.isVisible() and not self.isActiveWindow()
                and QApplication.activeWindow() is not None and not self._done):
            self._done = True
            QTimer.singleShot(0, self.close)              # 앱의 다른 창을 눌렀다(다른 프로그램으로 간 것은 그대로 둔다)

    def reject(self) -> None:
        """Esc — 본 창을 다시 활성으로(커서는 그 창이 기억한 앞 자리)."""
        self._done = True
        super().reject()
        self._mw.activateWindow()

    # ---- 실행 ----
    def run_current(self) -> None:
        self.run_item(self.list.currentItem())

    def run_item(self, it) -> None:
        c = it.data(0, Qt.ItemDataRole.UserRole) if it is not None and not it.isDisabled() else None
        if c is None or self._done or not c.ok():
            return
        self._done = True
        mw, back, at = self._mw, self._back, self.mapToGlobal(QPoint(8, 8))
        self.close()
        mw.activateWindow()
        try:
            if back is not None and back.window() is mw:
                back.setFocus()
        except RuntimeError:                               # 그 사이 지워진 칸
            back = None
        end = time.monotonic() + self.FOCUS_WAIT_S

        def go():
            # 포커스를 따라가는 명령(§3.2.3)의 대상이 열기 전과 같게 — 창이 다시 활성이 된 뒤에
            if QApplication.focusWidget() is None and time.monotonic() < end:
                QTimer.singleShot(15, go)
                return
            if not c.ok():
                return
            if c.menu is not None:
                c.menu.popup(at)                           # 본체 동작이 없는 ▾ 단추 — 그 메뉴를 편다
            else:
                c.run()
        QTimer.singleShot(0, go)
