# -*- coding: utf-8 -*-
"""261207-27(디자인 SOT §2.7 '진행 창 [취소] 는 기본 단추가 아니다'): 앱의 모든 진행 창은 이 `ProgressDialog` 로 만든다.

Qt 의 `QProgressDialog(글, '취소', …)` 가 만드는 [취소] 는 자동 기본 단추라 Enter 한 번에 긴 일이 취소됐다(261207-24 점검 U5·261207-27 사용자 지시
"엔터로 바로 취소되는 것 수정 보완해"). 여기서 [취소] 를 기본·자동 기본이 아닌 단추로 바꿔 끼운다 — Esc·창 닫기·단추 누르기 취소는 그대로.
Qt 는 `setCancelButton` 으로 바꿔 끼울 때마다 Esc 단축키를 하나 더 만든다 — 둘이 겹치면 Esc 가 아무 일도 하지 않는다(실측, 261207-25 의 손수 끼우기가
그랬다). 그래서 바꿔 끼운 뒤 Esc 단축키는 마지막 하나만 남긴다(`_one_escape`).
새 진행 창이 다시 어긋나지 않게 `QProgressDialog(` 를 직접 만들지 않는다(검사 `test_progress_enter_261207.py` 가 코드 전체를 본다).
"""
from __future__ import annotations

from PyQt6.QtGui import QShortcut
from PyQt6.QtWidgets import QProgressDialog, QPushButton


def plain_cancel_button(text: str) -> QPushButton:
    """Enter 로 눌리지 않는 [취소] 단추."""
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.setDefault(False)
    return b


class ProgressDialog(QProgressDialog):
    """`QProgressDialog` 와 같다 — 단 [취소] 는 기본 단추가 아니다(`cancel_text` 가 비면 단추 없음, Qt 와 같음)."""

    def __init__(self, label, cancel_text, lo=0, hi=100, parent=None):
        super().__init__(label, cancel_text, lo, hi, parent)
        if cancel_text:
            self.setCancelButton(plain_cancel_button(cancel_text))

    def setCancelButton(self, button):
        super().setCancelButton(button)
        self._one_escape()

    def _one_escape(self):
        """겹친 Esc 단축키 가운데 마지막 것만 남긴다(단추가 없으면 Qt 가 쓰는 것도 없다)."""
        scs = [s for s in self.findChildren(QShortcut) if s.parent() is self]
        for s in scs[:-1]:
            s.setEnabled(False)
            s.setParent(None)
            s.deleteLater()

    def _cancel_button(self):
        return next((w for w in self.children() if isinstance(w, QPushButton) and w.objectName() != "progress_lower"), None)

    def setCancelButtonText(self, text):
        """Qt 는 단추가 없을 때 이 호출로 기본 [취소] 를 새로 만든다 — 그때도 기본 아닌 단추로."""
        if text and self._cancel_button() is None:
            self.setCancelButton(plain_cancel_button(text))
        else:
            super().setCancelButtonText(text)
