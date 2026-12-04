# -*- coding: utf-8 -*-
"""단축키 표기 한 곳 (261201-1·-2, 화면 디자인 SOT §2.9.2 '단추 툴팁의 키'·'글 칸 표준 메뉴').

- 단추 툴팁: 단추에 단축키가 있으면 툴팁 첫 줄 끝에 지금 키를 **키캡**으로(메뉴 오른쪽 칸과 같은 그림 `keycaps`).
  키를 찾는 차례 — 단추 속성 `keySid`(단축키 id 또는 id 를 돌려주는 함수, `bind`) → `keyFixed`(바꿀 수 없는 키 'Del') →
  단추의 기본 액션의 같은 두 속성 → `QAction.shortcut()` → 액션 글의 `\\t` 칸. 단축키 id 는 툴팁이 뜰 때마다 창의
  `_sc_key` 로 읽는다(설정에서 바꾼 키·테마 색을 따른다). 단추의 니모닉(`&글자`)은 키로 보지 않는다.
- 글 칸 표준 메뉴: Qt 는 앱에 같은 키의 창 단축키가 있으면(`edit_undo` Ctrl+Z·`edit_redo` Ctrl+Y) 표준 메뉴 키 칸을 비우고,
  `삭제` 에는 처음부터 적지 않는다 — 메뉴가 뜨기 전(Polish) Qt 액션 **객체 이름**으로 빈 칸만 채운다. 액션에 키를 걸지 않는다(모호한 단축키 없음).

앱 이벤트 필터 하나(`install`) — 툴팁·Polish 두 이벤트만 본다(휠 래치와 같은 꼴, 입력 SOT §2.11).
"""
from __future__ import annotations

import html as _html

from PyQt6.QtCore import QEvent, QObject
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QAbstractButton, QApplication, QMenu, QToolTip

SID_PROP = "keySid"         # 단축키 설정 id(str) 또는 () -> id
FIXED_PROP = "keyFixed"     # 바꿀 수 없는 키 글('Del')

# Qt 표준 편집 메뉴(QLineEdit·QTextEdit·QPlainTextEdit)의 액션 객체 이름 → 표준 키
STD_EDIT_KEYS = {
    "edit-undo": QKeySequence.StandardKey.Undo,
    "edit-redo": QKeySequence.StandardKey.Redo,
    "edit-cut": QKeySequence.StandardKey.Cut,
    "edit-copy": QKeySequence.StandardKey.Copy,
    "edit-paste": QKeySequence.StandardKey.Paste,
    "edit-delete": QKeySequence.StandardKey.Delete,
    "select-all": QKeySequence.StandardKey.SelectAll,
}


def _native(seq) -> str:
    return QKeySequence(seq).toString(QKeySequence.SequenceFormat.NativeText)


def bind(widget, sid=None, fixed: str = "") -> None:
    """단추에 키를 단다 — `sid` 는 단축키 id 또는 id 를 돌려주는 함수, `fixed` 는 바꿀 수 없는 키 글."""
    if sid is not None:
        widget.setProperty(SID_PROP, sid)
    if fixed:
        widget.setProperty(FIXED_PROP, fixed)


def _sc_owner(obj):
    """단축키 설정을 가진 창(`_sc_key`) — 단추의 창부터 위로."""
    w = obj.window() if hasattr(obj, "window") else None
    while w is not None:
        if hasattr(w, "_sc_key"):
            return w
        w = w.parentWidget()
    for w in QApplication.topLevelWidgets():
        if hasattr(w, "_sc_key") and w.isVisible():
            return w
    return None


def _prop_key(holder, owner) -> str | None:
    """`keySid`·`keyFixed` 속성의 키 — 속성이 없으면 None(다음 자리를 본다), 있는데 키가 없으면 ''."""
    sid = holder.property(SID_PROP)
    if sid is not None:
        if callable(sid):
            sid = sid()
        if not sid:
            return ""
        return owner._sc_key(sid) if owner is not None else ""
    fixed = holder.property(FIXED_PROP)
    if fixed:
        return str(fixed)
    return None


def key_for(obj) -> str:
    """단추의 지금 키(화면 표기) — 없으면 ''."""
    owner = _sc_owner(obj)
    k = _prop_key(obj, owner)
    if k is not None:
        return k
    a = obj.defaultAction() if hasattr(obj, "defaultAction") else None
    if a is None:
        return ""
    k = _prop_key(a, owner)
    if k is not None:
        return k
    if not a.shortcut().isEmpty():
        return _native(a.shortcut())
    t = a.text() or ""
    return t.split("\t", 1)[1].strip() if "\t" in t else ""


def base_tip(obj) -> str:
    """키를 붙이기 전 툴팁 글 — 액션 글의 `\\t` 키 칸은 뗀다(261201-1: 종전 `인쇄\\tCtrl+P` 가 그대로 보였다)."""
    a = obj.defaultAction() if hasattr(obj, "defaultAction") else None
    tip = (a.toolTip() or a.iconText()) if a is not None else obj.toolTip()
    return (tip or "").split("\t", 1)[0]


def tip_html(obj, tip: str, key: str) -> str:
    """툴팁 글 + 키캡 — 첫 줄 끝에 키캡, 나머지 줄은 아래로. 그림을 못 만들면 `(키)` 글."""
    if not key:
        return tip
    from viewer.widgets.keycaps import keycap_html
    pal = obj.palette()
    img = keycap_html(key, obj.font(), pal.color(pal.ColorRole.ToolTipText))
    if not img:
        return f"{tip} ({key})" if tip else key
    if tip.lstrip().startswith("<"):                  # 이미 서식 글 — 끝에 붙인다
        return tip + "&nbsp;&nbsp;" + img
    lines = tip.split("\n") if tip else [""]
    head = "<span>%s</span>&nbsp;&nbsp;%s" % (_html.escape(lines[0]), img) if lines[0] else img
    rest = "".join("<br>" + _html.escape(x) for x in lines[1:])
    return "<p style='white-space:pre'>" + head + rest + "</p>" if rest else head


def fill_std_menu(menu) -> int:
    """Qt 표준 편집 메뉴의 빈 키 칸을 채운다 — 채운 줄 수."""
    n = 0
    for a in menu.actions():
        std = STD_EDIT_KEYS.get(a.objectName())
        if std is None or "\t" in (a.text() or ""):
            continue
        k = _native(std)
        if k:
            a.setText(a.text() + "\t" + k)
            n += 1
    return n


class KeyHints(QObject):
    """앱 이벤트 필터 — 단추 툴팁의 키캡·표준 편집 메뉴의 키 칸."""

    def eventFilter(self, obj, ev):
        try:
            t = ev.type()
            if t == QEvent.Type.ToolTip:
                # 261204-18(디자인 SOT §2.20): `keySid` 를 단 위젯이면 단추가 아니어도(쪽 번호 칸 — Ctrl+G)
                if isinstance(obj, QAbstractButton) or (hasattr(obj, "property") and obj.property(SID_PROP) is not None):
                    key = key_for(obj)
                    if key:
                        QToolTip.showText(ev.globalPos(), tip_html(obj, base_tip(obj), key), obj)
                        return True
            elif t == QEvent.Type.Polish and isinstance(obj, QMenu):
                fill_std_menu(obj)
        except Exception:
            return False
        return False


_INSTANCE = None


def install(app=None) -> KeyHints:
    """앱에 한 번만 건다(창이 둘이어도 하나)."""
    global _INSTANCE
    app = app or QApplication.instance()
    if _INSTANCE is None:
        _INSTANCE = KeyHints(app)
        app.installEventFilter(_INSTANCE)
    return _INSTANCE
