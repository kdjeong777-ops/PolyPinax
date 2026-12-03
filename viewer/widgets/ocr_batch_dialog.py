# -*- coding: utf-8 -*-
"""OCR 글자층 일괄 창 (텍스트 창 SOT §5.5, 261014-16) — 파일 수·언어·뒷배경 워터마크만 고른다.

언어 목록과 기억은 [OCR 다시 읽기](`OcrOptionsDialog`)와 같다(같은 `LANGS`, 같은 `_ocr_opts`).
261202-4(§5.5.1): [폴더…] 로 폴더 모드 — 하위 폴더 포함·시작 방식(지금 / 자리를 비우면)·수식도 찾기(단어학습 SOT §14.26).
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGroupBox,
                             QHBoxLayout, QLabel, QPushButton, QRadioButton, QVBoxLayout)

from viewer.i18n import tr
from viewer.widgets.ocr_options_dialog import LANGS


class OcrBatchDialog(QDialog):
    def __init__(self, parent=None, *, files=(), last=None, folder=None, folder_prefs=None):
        super().__init__(parent)
        self.setWindowTitle(tr("OCR 글자층 넣기"))
        last = last or {}
        fp = folder_prefs if isinstance(folder_prefs, dict) else {}
        files = list(files)
        self._files = files
        self._folder = None
        v = QVBoxLayout(self)
        if len(files) == 1:
            head = tr('{name} 의 글자층 없는 쪽을 OCR 로 읽어 보이지 않는 글자층을 넣습니다.').format(name=Path(files[0]).name)
        else:
            head = tr('PDF {n}개의 글자층 없는 쪽을 OCR 로 읽어 보이지 않는 글자층을 넣습니다.').format(n=len(files))
        row_t = QHBoxLayout()
        self.lbl_head = QLabel(head)
        self.lbl_head.setWordWrap(True)
        row_t.addWidget(self.lbl_head, 1)
        self.btn_folder = QPushButton(tr("폴더 고르기"))
        self.btn_folder.setObjectName("ocr_folder")
        self.btn_folder.setToolTip(tr("폴더 안 PDF 를 한 번에 — 하위 폴더까지."))
        self.btn_folder.clicked.connect(self._pick_folder)
        row_t.addWidget(self.btn_folder)
        v.addLayout(row_t)
        from viewer.photo_backup import BACKUP_DIRNAME     # 261107-29(마스터 §4.7.5): 처음 원본은 저장 길이 `_원본` 에 한 번
        note = QLabel(tr("원본 PDF 에 덮어씁니다 — 처음 덮어쓸 때 손대지 않은 원본을 '{name}' 폴더(또는 환경설정의 원본 백업 폴더)에 남깁니다. "
                         "이미 읽은 쪽은 다시 읽지 않습니다. 서명된 PDF·암호 PDF 는 건너뜁니다.").format(name=BACKUP_DIRNAME))
        note.setWordWrap(True)
        v.addWidget(note)

        row = QHBoxLayout()
        row.addWidget(QLabel(tr("언어")))
        self.cmb_lang = QComboBox()
        for name, code in LANGS:
            self.cmb_lang.addItem(tr(name), code)
        i = self.cmb_lang.findData(last.get("lang", "kor+eng"))
        self.cmb_lang.setCurrentIndex(i if i >= 0 else 0)
        row.addWidget(self.cmb_lang, 1)
        v.addLayout(row)

        self.cb_wm = QCheckBox(tr("뒷배경 워터마크는 읽지 않기"))
        self.cb_wm.setChecked(bool(last.get("watermark", True)))
        v.addWidget(self.cb_wm)

        from viewer.widgets.ocr_math_check import make_check     # 261202-4(단어학습 SOT §14.26): 기본 끔
        self.cb_math = make_check(bool(last.get("math", False)))
        v.addWidget(self.cb_math)

        # ── 폴더 모드(§5.5.1) ──
        self.g_folder = QGroupBox(tr("폴더"))
        fl = QVBoxLayout(self.g_folder)
        self.chk_sub = QCheckBox(tr("하위 폴더 포함"))
        self.chk_sub.setChecked(bool(fp.get("sub", True)))
        fl.addWidget(self.chk_sub)
        self.rb_now = QRadioButton(tr("지금 시작"))
        self.rb_idle = QRadioButton(tr("자리를 비우면 시작 (입력이 없을 때 파일마다)"))
        self.rb_idle.setObjectName("ocr_idle")
        from viewer.folder_batch import IDLE_START_MIN
        self.rb_idle.setToolTip(tr("마우스·키보드 입력이 {m}분 없으면 다음 파일을 시작합니다. 하던 파일은 끝냅니다.").format(m=IDLE_START_MIN))
        grp = QButtonGroup(self.g_folder)
        grp.addButton(self.rb_now)
        grp.addButton(self.rb_idle)
        (self.rb_idle if fp.get("idle") else self.rb_now).setChecked(True)
        fl.addWidget(self.rb_now)
        fl.addWidget(self.rb_idle)
        self.g_folder.setVisible(False)
        v.addWidget(self.g_folder)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        for b in bb.buttons():
            b.setAutoDefault(False)     # 디자인 §2.7 — Enter 로 닫히지 않게
            b.setDefault(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        if folder:
            self.set_folder(folder)

    # ── 폴더 모드 ──
    def set_folder(self, path) -> None:
        self._folder = str(path)
        self.lbl_head.setText(tr("폴더 {name} 안 PDF 의 글자층 없는 쪽을 OCR 로 읽어 보이지 않는 글자층을 넣습니다.").format(
            name=Path(self._folder).name or self._folder))
        self.lbl_head.setToolTip(self._folder)
        self.g_folder.setVisible(True)

    def _pick_folder(self):
        start = self._folder or (str(Path(self._files[0]).parent) if self._files else "")
        d = QFileDialog.getExistingDirectory(self, tr("OCR 할 폴더"), start)
        if d:
            self.set_folder(d)

    def folder(self):
        return self._folder

    def values(self) -> dict:
        return {"lang": self.cmb_lang.currentData() or "", "watermark": self.cb_wm.isChecked(),
                "math": self.cb_math.isChecked(), "folder": self._folder,
                "sub": self.chk_sub.isChecked(), "idle": self.rb_idle.isChecked()}
