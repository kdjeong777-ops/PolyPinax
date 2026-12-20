# -*- coding: utf-8 -*-
"""비정상 종료 뒤 '저장하지 않은 편집' 되살리기 확인 창 (261211-208, 책갈피창·저장 SOT §4.7.32)."""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                             QVBoxLayout)

from viewer.i18n import tr, tr_noop
from viewer.widgets.sign_dialogs import _FitHeightMixin

KIND_NAMES = (("meta", tr_noop("꾸밈")), ("links", tr_noop("하이퍼링크")), ("rotation", tr_noop("회전")),
              ("crop", tr_noop("크롭")), ("pages", tr_noop("쪽 편집")), ("bookmarks", tr_noop("책갈피")),
              ("info", tr_noop("문서 정보")), ("form", tr_noop("서식 값")))


class RecoverDialog(_FitHeightMixin, QDialog):
    """결과 `choice` = "restore" | "later" | "discard". 닫기(Esc·✕)는 '나중에' — 남긴 것을 지우지 않는다."""

    def __init__(self, left, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("저장하지 않은 편집 되살리기"))
        self.resize(560, 330)
        self.choice = "later"
        v = QVBoxLayout(self)
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(left.data.get("time") or 0)))
        lab = QLabel(tr("지난번에 프로그램이 비정상으로 끝나면서 저장하지 않은 편집이 남아 있습니다({when} 에 남김).\n"
                        "되살려도 원본 PDF 는 [저장] 을 누를 때까지 바뀌지 않습니다. 고르지 않은 파일의 편집은 버립니다.").format(when=when))
        lab.setWordWrap(True)
        v.addWidget(lab)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        changed = False
        for k, r in left.data.get("files", {}).items():
            kinds = ", ".join(tr(n) for key, n in KIND_NAMES if r.get(key))
            text = "%s — %s" % (Path(r["path"]).name, kinds)
            state = r.get("state")
            if state == "changed":
                text += "\n" + tr("⚠ 그사이 원본이 바뀌었습니다 — 되살리면 자리가 어긋날 수 있습니다.")
                changed = True
            elif state == "missing":
                text += "\n" + tr("원본을 찾을 수 없어 되살릴 수 없습니다.")
            it = QListWidgetItem(text)
            it.setToolTip(str(r["path"]))
            it.setData(Qt.ItemDataRole.UserRole, k)
            if state == "missing":
                it.setFlags(Qt.ItemFlag.NoItemFlags)
            else:
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked if state == "ok" else Qt.CheckState.Unchecked)
            self.list.addItem(it)
        self.has_changed = changed
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.btn_discard = QPushButton(tr("버리기"))
        self.btn_later = QPushButton(tr("나중에"))
        self.btn_later.setToolTip(tr("남겨 두고 다음에 켤 때 다시 묻습니다."))
        self.btn_restore = QPushButton(tr("되살리기"))
        self.btn_restore.setDefault(True)
        for b in (self.btn_discard, self.btn_later):
            b.setAutoDefault(False)
        row.addWidget(self.btn_discard)
        row.addStretch(1)
        row.addWidget(self.btn_restore)
        row.addWidget(self.btn_later)
        v.addLayout(row)
        self.btn_restore.clicked.connect(self._restore)
        self.btn_later.clicked.connect(self.reject)
        self.btn_discard.clicked.connect(self._discard)
        self.list.itemChanged.connect(lambda _i: self._sync())
        self._sync()

    def picked(self) -> list:
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and it.checkState() == Qt.CheckState.Checked:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out

    def _sync(self) -> None:
        self.btn_restore.setEnabled(bool(self.picked()))

    def _restore(self) -> None:
        self.choice = "restore"
        self.accept()

    def _discard(self) -> None:
        if QMessageBox.question(self, tr("버리기"), tr("저장하지 않은 편집을 버립니다. 되돌릴 수 없습니다. 버릴까요?"),
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.choice = "discard"
        self.accept()
