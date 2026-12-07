# -*- coding: utf-8 -*-
"""261207-22(응답성 SOT §4.3 '새 파일을 만드는 일은 진행 창을 아래로', 디자인 SOT §2.18): [아래로] 단추가 있는 진행 창.

Qt 진행 창은 자리 배치가 내부(공개 레이아웃 없음)라 단추를 더할 수 없다 — [취소] 단추 왼쪽에 같은 높이로 놓고, 창 크기가 바뀔 때마다 다시 맞춘다.
누르면 `lowered` 신호만 낸다 — 숨기기·작업 창 올리기는 부른 쪽(`_run_merge_job`)이 한다.
"""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QPushButton

from viewer.i18n import tr, trp
from viewer.widgets.progress_dialog import ProgressDialog

GAP = 6        # [아래로] 와 [취소] 사이(px)


class LowerProgressDialog(ProgressDialog):   # [취소] 는 기본 단추가 아니다(261207-27)
    lowered = pyqtSignal()

    def __init__(self, label, cancel_text, lo, hi, parent=None):
        super().__init__(label, cancel_text, lo, hi, parent)
        self.btn_lower = QPushButton(trp("진행 창", "아래로"), self)   # 다른 곳의 '아래로'(이동)와 번역이 다르다
        self.btn_lower.setObjectName("progress_lower")
        self.btn_lower.setAutoDefault(False)
        self.btn_lower.setDefault(False)
        self.btn_lower.setToolTip(tr("이 창을 내리고 작업은 계속합니다 — 상태 표시줄 진행 막대를 누르고 [펼치기] 로 다시 봅니다"))   # 261207-25 U3: 막대는 작업 창을 연다
        self.btn_lower.clicked.connect(self.lowered)

    def _cancel_btn(self):
        for b in self.findChildren(QPushButton):
            if b is not self.btn_lower:
                return b
        return None

    def _place(self):
        c = self._cancel_btn()
        b = self.btn_lower
        if c is None or not c.isVisible():
            b.hide()
            return
        b.setEnabled(c.isEnabled())                     # '취소하는 중…' 에서 [취소] 가 꺼지면 같이
        w = max(b.sizeHint().width(), c.width())
        g = c.geometry()
        b.setGeometry(g.left() - GAP - w, g.top(), w, g.height())
        b.show()
        b.raise_()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place()

    def showEvent(self, ev):
        super().showEvent(ev)
        need = self._cancel_btn().sizeHint().width() * 2 + GAP + 40 if self._cancel_btn() is not None else 0
        if need and self.width() < need:
            self.resize(need, self.height())
        self._place()
