# -*- coding: utf-8 -*-
"""일괄 OCR 대상 창 — 현재 파일(기본) / 폴더 (책갈피창·저장 SOT §4.4.2 B3, 261205-1).

들어오는 길 모두(도구·탭 단추·책갈피창 파일 우클릭)가 먼저 이 창을 띄운다. 폴더면 하위 폴더 포함(폴더 OCR 창과 한 값
`ocr_folder.sub`)·책갈피도 모두 새로 만들기(기본 끔, 기억하지 않음)를 고른다. 세기·확인·실행은 `study_folder`.
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
                             QPushButton, QRadioButton, QVBoxLayout)

from viewer.i18n import tr


class BatchOcrTargetDialog(QDialog):
    def __init__(self, parent=None, *, file=None, folder=None, sub: bool = True):
        super().__init__(parent)
        self.setWindowTitle(tr("일괄 OCR"))
        self._file = str(file) if file else None
        self._folder = str(folder) if folder else ""
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("OCR 로 모든 쪽을 읽고 단어장과 책갈피를 만듭니다. 대상을 고르세요.")))

        self.rb_file = QRadioButton(tr("현재 파일: {name}").format(name=Path(self._file).name) if self._file
                                    else tr("현재 파일 (열린 PDF 없음)"))
        self.rb_file.setObjectName("bo_file")
        self.rb_file.setEnabled(bool(self._file))
        v.addWidget(self.rb_file)

        row = QHBoxLayout()
        self.rb_folder = QRadioButton(tr("폴더"))
        self.rb_folder.setObjectName("bo_folder")
        row.addWidget(self.rb_folder)
        self.lbl_folder = QLabel()
        self.lbl_folder.setWordWrap(True)
        row.addWidget(self.lbl_folder, 1)
        self.btn_pick = QPushButton(tr("폴더 고르기"))
        self.btn_pick.setObjectName("bo_pick")
        self.btn_pick.clicked.connect(self._pick)
        row.addWidget(self.btn_pick)
        v.addLayout(row)
        grp = QButtonGroup(self)
        grp.addButton(self.rb_file)
        grp.addButton(self.rb_folder)

        self.chk_sub = QCheckBox(tr("하위 폴더 포함"))
        self.chk_sub.setObjectName("bo_sub")
        self.chk_sub.setChecked(bool(sub))
        self.chk_renew = QCheckBox(tr("책갈피도 모두 새로 만들기"))
        self.chk_renew.setObjectName("bo_renew")
        self.chk_renew.setToolTip(tr("끄면 책갈피가 이미 있는 PDF 는 책갈피를 그대로 두고 OCR·단어장만 만듭니다."))
        self.chk_renew.setChecked(False)                 # 사용자 결정: 기본 끔, 기억하지 않는다
        for w in (self.chk_sub, self.chk_renew):             # 폴더 아래 들여 쓴 두 체크 — 글 폭만큼만(줄 전체가 눌리지 않게)
            w.setContentsMargins(24, 0, 0, 0)
            v.addWidget(w, 0, Qt.AlignmentFlag.AlignLeft)
        note = QLabel(tr("폴더는 파일마다 원본 PDF 에 책갈피를 써서 저장합니다(처음 덮어쓸 때 원본을 백업). "
                         "시작 전에 파일 수와 대략 걸릴 시간을 알려 드립니다."))
        note.setWordWrap(True)
        v.addWidget(note)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("시작"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("취소"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

        (self.rb_file if self._file else self.rb_folder).setChecked(True)
        self.rb_file.toggled.connect(self._sync)
        self.rb_folder.toggled.connect(self._sync)
        self._sync()

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, tr("일괄 OCR 할 폴더"), self._folder or "")
        if d:
            self._folder = d
            self.rb_folder.setChecked(True)
        self._sync()

    def _sync(self, *_a):
        folder = self.rb_folder.isChecked()
        self.lbl_folder.setText(self._folder or tr("(고르지 않음)"))
        for w in (self.chk_sub, self.chk_renew):
            w.setEnabled(folder)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            bool(self._folder) if folder else bool(self._file))

    def values(self) -> dict:
        if self.rb_folder.isChecked():
            return {"mode": "folder", "folder": self._folder, "sub": self.chk_sub.isChecked(),
                    "renew": self.chk_renew.isChecked()}
        return {"mode": "file", "file": self._file}
