# -*- coding: utf-8 -*-
"""두 목록 옮김 단추 — 왼쪽 목록에서 골라 오른쪽으로 넣고 빼는 창의 가운데 단추 줄 (디자인 SOT §4.9, 261205-21).

넣기 = 글 + 오른쪽 꺾쇠 `›`(그림이 가는 쪽), 빼기 = `‹` + 글 — 파란 라인(§4.8 ②). 넣기 무리는 위, 빼기 무리는 맨 아래에
`REMOVE_GAP` 만큼 떨어져, 단추 사이 `GAP`(잘못 누름 막기), 너비는 가장 긴 글에 맞춰 같게. 창 뜻에 따른 단추(모두 추가·구분선·순서)는 창이 더한다.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QPushButton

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
