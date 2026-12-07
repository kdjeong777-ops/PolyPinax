# -*- coding: utf-8 -*-
"""명단 메모 창 (명함 SOT §5.35, D35, 261207-18) — 넣은 명단 전체·고른 명단에 만난 일시·내용을 한 번에.

쓰는 곳은 명함의 메모 칸 맨 위 하나(`people.memo_entry`·`people.add_memo`). 이 창은 일시·내용만 받는다 — 쓰기는 부른 쪽.
★ 메모 글은 로그에 싣지 않는다(명함 SOT §2.1).
"""
from __future__ import annotations

from PyQt6.QtCore import QDateTime
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLabel, QDateTimeEdit, QPlainTextEdit, QDialogButtonBox,
                             QPushButton)

from viewer.i18n import tr
from viewer.bizcard import people as P

WHEN_FMT = "yyyy-MM-dd HH:mm"          # 메모 머리 `[일시]` 꼴(사람이 읽는 꼴 — 언어와 무관)


class MemoAddDialog(QDialog):
    """머리 글 · 일시(처음 = 지금) · 내용 · [넣기](내용이 비면 꺼짐) · [건너뛰기]/[취소]. accept 면 `entry()` 를 쓴다."""

    def __init__(self, parent, head: str, skip: bool = False):
        super().__init__(parent)
        self.setWindowTitle(tr("메모 추가"))
        self.resize(460, 300)
        v = QVBoxLayout(self)
        lbl = QLabel(head)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        form = QFormLayout()
        self.when = QDateTimeEdit(QDateTime.currentDateTime())
        self.when.setDisplayFormat(WHEN_FMT)
        self.when.setCalendarPopup(True)
        form.addRow(tr("일시"), self.when)
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText(tr("예: 기술 세미나에서 만남 — 다음 달 견적 요청"))
        form.addRow(tr("내용"), self.body)
        v.addLayout(form, 1)
        bb = QDialogButtonBox()
        self.btn_ok = bb.addButton(tr("넣기"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_no = QPushButton(tr("건너뛰기") if skip else tr("취소"))
        bb.addButton(self.btn_no, QDialogButtonBox.ButtonRole.RejectRole)
        for b in (self.btn_ok, self.btn_no):           # Enter 는 내용 줄바꿈 — 단추를 누르지 않는다
            b.setAutoDefault(False)
            b.setDefault(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.body.textChanged.connect(self._sync)
        self._sync()
        self.body.setFocus()

    def _sync(self):
        self.btn_ok.setEnabled(bool(self.body.toPlainText().strip()))

    def entry(self) -> str:
        """메모 맨 위에 넣을 글 — `[YYYY-MM-DD HH:MM] 내용`, 내용이 비면 ""."""
        return P.memo_entry(self.when.dateTime().toString(WHEN_FMT), self.body.toPlainText())


def ask_entry(parent, head: str, skip: bool = False) -> str:
    """창을 띄워 넣을 글을 받는다 — 닫거나 건너뛰면 ""."""
    from viewer.modal_util import run_modal
    dlg = MemoAddDialog(parent, head, skip=skip)
    if run_modal(dlg) != QDialog.DialogCode.Accepted:
        return ""
    return dlg.entry()
