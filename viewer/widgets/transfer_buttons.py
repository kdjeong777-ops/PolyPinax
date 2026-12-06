# -*- coding: utf-8 -*-
"""두 목록 옮김 단추 — 왼쪽 목록에서 골라 오른쪽으로 넣고 빼는 창의 가운데 단추 줄 (디자인 SOT §4.9, 261205-21).

넣기 = 글 + 오른쪽 꺾쇠 `›`(그림이 가는 쪽), 빼기 = `‹` + 글 — 파란 라인(§4.8 ②). 넣기 무리는 위, 빼기 무리는 맨 아래에
`REMOVE_GAP` 만큼 떨어져, 단추 사이 `GAP`(잘못 누름 막기), 너비는 가장 긴 글에 맞춰 같게. 창 뜻에 따른 단추(모두 추가·구분선·순서)는 창이 더한다.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QObject, QEvent
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QPushButton, QLabel

from viewer.i18n import tr

GAP = 10            # 단추 사이
REMOVE_GAP = 32     # 넣기 무리 ↔ 빼기 무리(빼기는 맨 아래, 조금 떨어지게 — 사용자 결정)


class TransferButtons(QWidget):
    """가운데 단추 줄. `btn_add`·`btn_remove` 를 늘 갖고, `extra_in`·`extra_out`·`tail` 로 창별 단추를 더한다."""

    def __init__(self, parent=None, add_text: str = "", remove_text: str = "", add_tip: str = "", remove_tip: str = ""):
        super().__init__(parent)
        self._ins, self._outs, self._tails = [], [], []
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 0, 4, 0)
        v.setSpacing(0)
        v.addStretch(1)
        self._in_box = QVBoxLayout()
        self._in_box.setSpacing(GAP)
        v.addLayout(self._in_box)
        v.addSpacing(REMOVE_GAP)
        self._out_box = QVBoxLayout()
        self._out_box.setSpacing(GAP)
        v.addLayout(self._out_box)
        self._tail_gap = QWidget()
        self._tail_gap.setFixedHeight(GAP * 2)
        self._tail_gap.setVisible(False)
        v.addWidget(self._tail_gap)
        self._tail_box = QVBoxLayout()
        self._tail_box.setSpacing(GAP)
        v.addLayout(self._tail_box)
        v.addStretch(1)
        self.btn_add = self.extra_in(add_text or tr("추가"), add_tip)
        self.btn_remove = self.extra_out(remove_text or tr("빼기"), remove_tip)

    # ── 단추 더하기 ──
    def _button(self, text: str, tip: str, icon: str | None, rtl: bool) -> QPushButton:
        b = QPushButton(text, self)
        if icon:
            from viewer.widgets.icons import set_button_icon
            set_button_icon(b, icon, "accent")             # 파란 라인·테마 바뀌면 다시 칠함(§4.8 ②)
        b.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        if tip:
            b.setToolTip(tip)
        b.setAccessibleName(text or tip)
        return b

    def extra_in(self, text: str, tip: str = "", arrow: bool = True) -> QPushButton:
        """넣기 무리에 단추 — 글 오른쪽에 `›`(arrow=False 면 그림 없음, 예: 구분선)."""
        b = self._button(text, tip, "chevron_right" if arrow else None, True)
        self._ins.append(b)
        self._in_box.addWidget(b)
        self._even()
        return b

    def extra_out(self, text: str, tip: str = "") -> QPushButton:
        """빼기 무리에 단추 — `‹` + 글."""
        b = self._button(text, tip, "chevron_left", False)
        self._outs.append(b)
        self._out_box.addWidget(b)
        self._even()
        return b

    def tail(self, button: QPushButton) -> QPushButton:
        """맨 아래 무리(순서 ∧ ∨ 등 — 오른쪽 목록 일)."""
        button.setParent(self)
        self._tails.append(button)
        self._tail_box.addWidget(button)
        self._tail_gap.setVisible(True)
        self._even()
        return button

    def in_buttons(self) -> list:
        return list(self._ins)

    def out_buttons(self) -> list:
        return list(self._outs)

    def _even(self):
        bs = self._ins + self._outs + self._tails
        w = max((b.sizeHint().width() for b in bs), default=0) + 8
        for b in bs:
            b.setFixedWidth(w)

    # ── 두 목록 잇기 — 창 틀 §4.9.1 (261205-26) ──
    def bind(self, left, right, add, remove, empty_text: str = "", left_key=None, right_key=None, count=None):
        """두 번 누르기(왼쪽 = 넣기, 오른쪽 = 빼기)·Enter(왼쪽)·Delete(오른쪽)·오른쪽 빈 안내.
        left_key·right_key(줄 → 열쇠) 를 주면 오른쪽에 있는 것을 왼쪽에서 숨긴다(QListWidget 왼쪽만).
        count = (QLabel·QGroupBox, n → 글) 이면 오른쪽 개수를 제목에. 창은 두 번 누르기를 따로 잇지 않는다."""
        left.itemDoubleClicked.connect(lambda *_a: add())
        right.itemDoubleClicked.connect(lambda *_a: remove())
        self._keys = _ListKeys(left, right, add, remove, self)
        left.installEventFilter(self._keys)
        right.installEventFilter(self._keys)
        if empty_text:
            self.empty_hint = EmptyHint(right, empty_text)
        sync = []
        if left_key is not None and right_key is not None:
            sync.append(lambda: hide_chosen(left, right, left_key, right_key))
        if count is not None:
            w, fmt = count
            set_t = w.setTitle if hasattr(w, "setTitle") else w.setText
            sync.append(lambda: set_t(fmt(right.count())))
        if sync:
            def run(*_a):
                try:
                    for f in sync:
                        f()
                except RuntimeError:                  # 창을 지우는 중(목록이 먼저 지워짐) — 슬롯 예외는 PyQt 에서 치명이다
                    pass
            for m in (right.model(), left.model()):
                for sig in (m.rowsInserted, m.rowsRemoved, m.rowsMoved, m.modelReset, m.layoutChanged):
                    sig.connect(run)
            run()


class _ListKeys(QObject):
    """왼쪽 Enter = 넣기, 오른쪽 Delete = 빼기(§4.9.1 '키')."""

    def __init__(self, left, right, add, remove, parent=None):
        super().__init__(parent)
        self._left, self._right, self._add, self._remove = left, right, add, remove

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.KeyPress and not ev.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            k = ev.key()
            if obj is self._left and k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._add()
                return True
            if obj is self._right and k == Qt.Key.Key_Delete:
                self._remove()
                return True
        return False


class EmptyHint(QLabel):
    """오른쪽 목록이 비면 목록 안에 흐린 안내 한 줄(§4.9.1 '빈 상태') — 누르기·끌어 놓기는 목록이 그대로 받는다."""

    def __init__(self, view, text: str):
        super().__init__(text, view.viewport())
        self._view = view
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.setContentsMargins(12, 12, 12, 12)
        view.viewport().installEventFilter(self)
        m = view.model()
        for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset, m.layoutChanged):
            sig.connect(self._update)
        self._update()

    def _count(self) -> int:
        v = self._view
        return v.count() if hasattr(v, "count") else v.topLevelItemCount()

    def _update(self, *_a):
        try:
            self.setGeometry(self._view.viewport().rect())
            self.setVisible(self._count() == 0)
        except RuntimeError:                          # 창을 지우는 중 — 슬롯 예외는 PyQt 에서 치명이다
            pass

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Resize:
            self.setGeometry(obj.rect())
        return False


def hide_chosen(left, right, left_key, right_key) -> None:
    """오른쪽에 있는 것을 왼쪽에서 숨긴다(§4.9.1 '이미 고른 것') — 숨긴 줄은 고름도 푼다."""
    have = set()
    for i in range(right.count()):
        k = right_key(right.item(i))
        if k is not None:
            have.add(k)
    for i in range(left.count()):
        it = left.item(i)
        hid = left_key(it) in have
        if it.isHidden() != hid:
            it.setHidden(hid)
        if hid and it.isSelected():
            it.setSelected(False)


def remember_window(dlg, prefs, name: str):
    """따로 뜨는 두 목록 창의 크기·최대화를 기억(§4.9.1 '비율·크기') — 설정 `two_list_windows[name]`.
    prefs 가 dict 가 아니면 아무것도 안 한다(검사·호스트 없는 창). 반환 = 지금 크기를 prefs 에 적는 함수(닫을 때 창이 부른다)."""
    if not isinstance(prefs, dict):
        return lambda *_a: None
    allw = prefs.get("two_list_windows")
    st = allw.get(name) if isinstance(allw, dict) else None
    if not isinstance(st, dict):            # 261205-89(점검 261205-86 U3): 손으로 고친 꼴(목록·숫자)이면 기본
        st = {}
    dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)
    try:
        w, h = int(st.get("w", 0)), int(st.get("h", 0))
        if w > 0 and h > 0:
            dlg.resize(max(w, dlg.minimumWidth()), max(h, dlg.minimumHeight()))
    except (TypeError, ValueError):
        pass
    if st.get("max"):
        dlg.setWindowState(dlg.windowState() | Qt.WindowState.WindowMaximized)

    def save(*_a):                           # 닫을 때 시그널에서 불린다 — 예외가 나가면 앱이 죽는다(qFatal)
        try:
            mx = dlg.isMaximized()
            g = dlg.normalGeometry() if mx and dlg.normalGeometry().isValid() else dlg.geometry()
            box = prefs.get("two_list_windows")
            if not isinstance(box, dict):        # 없거나 None(설정 저장 허용 목록이 None 을 적을 수 있다)
                box = prefs["two_list_windows"] = {}
            box[name] = {"w": g.width(), "h": g.height(), "max": mx}
        except (RuntimeError, TypeError, AttributeError):
            pass
    dlg.finished.connect(save)
    return save


def count_title(base: str):
    """오른쪽 제목 끝에 개수 — `{title} {n}개`(§4.9.1 '제목')."""
    return lambda n: tr("{title} {n}개").format(title=base, n=n)
