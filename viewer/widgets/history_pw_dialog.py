# -*- coding: utf-8 -*-
"""열람 이력 — 이력 암호 정하기·바꾸기·복구 키, 외장 드라이브 이력 풀기 (열람 이력 SOT §5.3, 261205-54)."""
from __future__ import annotations

from PyQt6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                             QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from viewer import read_history as rh
from viewer.i18n import tr


class PasswordDialog(QDialog):
    """[이력 암호…] — 이 컴퓨터가 암호를 기억하면 옛 암호 없이 바꾸기, 아니면 정하기. [복구 키로 다시 정하기] 로 복구 키를 넣을 수 있다."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("historyPwDialog")
        self.setWindowTitle(tr("이력 암호"))
        kpw, krk, _at = rh.keyring_get()
        self._has = bool(kpw)
        self._known_rk = krk
        lay = QVBoxLayout(self)
        intro = QLabel(tr("외장 드라이브에 남기는 열람 이력을 이 암호로 암호화합니다. 다른 컴퓨터에서 그 드라이브 이력을 처음 읽을 때 한 번 묻습니다.")
                       if not self._has else
                       tr("이 컴퓨터가 지금 암호를 기억하고 있어 옛 암호 없이 바꿀 수 있습니다."))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QFormLayout()
        self.ed_pw = QLineEdit(self)
        self.ed_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pw2 = QLineEdit(self)
        self.ed_pw2.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_rk = QLineEdit(self)
        self.ed_rk.setPlaceholderText("XXXX-XXXX-XXXX-XXXX-XXXX-XXXX")
        self.ed_rk.setVisible(False)
        self._rk_label = QLabel(tr("복구 키:"))
        self._rk_label.setVisible(False)
        form.addRow(tr("새 암호:"), self.ed_pw)
        form.addRow(tr("새 암호 확인:"), self.ed_pw2)
        form.addRow(self._rk_label, self.ed_rk)
        lay.addLayout(form)
        self.btn_rk = QPushButton(tr("복구 키로 다시 정하기"), self)
        self.btn_rk.setToolTip(tr("암호를 잊었으면 처음 정할 때 받은 복구 키와 새 암호를 넣습니다."))
        self.btn_rk.clicked.connect(self._show_rk)
        self.btn_rk.setVisible(not self._has)
        lay.addWidget(self.btn_rk)
        self.note = QLabel("", self)
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.recovery_shown = ""

    def _show_rk(self):
        self._rk_label.setVisible(True)
        self.ed_rk.setVisible(True)
        self.ed_rk.setFocus()

    def _accept(self):
        pw, pw2 = self.ed_pw.text(), self.ed_pw2.text()
        if len(pw) < rh.MIN_PW_LEN:
            self.note.setText(tr("암호는 {n}자 이상이어야 합니다.").format(n=rh.MIN_PW_LEN))
            return
        if pw != pw2:
            self.note.setText(tr("두 암호가 다릅니다."))
            return
        rk = rh.norm_recovery(self.ed_rk.text()) if self.ed_rk.isVisible() and self.ed_rk.text().strip() else self._known_rk
        new_rk = not rk
        if new_rk:
            rk = rh.new_recovery_key()
        stored = rh.keyring_set(pw, rk, rh.now())
        if new_rk:
            RecoveryKeyDialog(rk, self).exec()
            self.recovery_shown = rk
        if not stored:
            QMessageBox.warning(self, tr("이력 암호"),
                                tr("이 컴퓨터에 암호를 안전하게 기억하지 못했습니다(Windows 보호를 쓸 수 없음). 이번 실행 동안만 씁니다."))
        self.accept()


class RecoveryKeyDialog(QDialog):
    """복구 키를 한 번 보여 준다 — [복사]·[파일로 저장]."""

    def __init__(self, rk: str, parent=None):
        super().__init__(parent)
        self.setObjectName("historyRecoveryDialog")
        self.setWindowTitle(tr("복구 키"))
        lay = QVBoxLayout(self)
        msg = QLabel(tr("이력 암호를 잊었을 때 이 복구 키로 다시 정할 수 있습니다. 안전한 곳에 적어 두세요. 다시 보여 주지 않습니다."))
        msg.setWordWrap(True)
        lay.addWidget(msg)
        ed = QLineEdit(rk, self)
        ed.setReadOnly(True)
        ed.setObjectName("historyRecoveryKey")
        lay.addWidget(ed)
        row = QHBoxLayout()
        b1 = QPushButton(tr("복사"), self)
        b1.clicked.connect(lambda: QApplication.clipboard().setText(rk))
        b2 = QPushButton(tr("파일로 저장"), self)
        b2.clicked.connect(lambda: self._save(rk))
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch(1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok, self)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)

    def _save(self, rk):
        f, _ = QFileDialog.getSaveFileName(self, tr("복구 키 저장"), tr("PolyPinax 이력 복구 키.txt"), "Text (*.txt)")
        if f:
            try:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(rk + "\n")
            except OSError as e:
                QMessageBox.warning(self, tr("복구 키"), str(e))


class UnlockDialog(QDialog):
    """다른 컴퓨터에서 그 드라이브 이력을 처음 읽을 때 — 암호(또는 복구 키)로 풀기·건너뛰기·새로 시작(§5.2·§5.3)."""

    def __init__(self, fpath, parent=None):
        super().__init__(parent)
        self.setObjectName("historyUnlockDialog")
        self._fpath = fpath
        self.result_kind = "skip"                    # unlocked | skip | reset
        self.setWindowTitle(tr("열람 이력 — 외장 드라이브"))
        lay = QVBoxLayout(self)
        root = str(fpath)[:3]
        msg = QLabel(tr("{root} 드라이브에 이 사람의 열람 이력이 암호화되어 있습니다. 이력 암호를 넣으면 이 컴퓨터에서도 이어서 기록합니다.").format(root=root))
        msg.setWordWrap(True)
        lay.addWidget(msg)
        form = QFormLayout()
        self.ed_pw = QLineEdit(self)
        self.ed_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_rk = QLineEdit(self)
        self.ed_rk.setPlaceholderText("XXXX-XXXX-XXXX-XXXX-XXXX-XXXX")
        form.addRow(tr("이력 암호:"), self.ed_pw)
        form.addRow(tr("또는 복구 키:"), self.ed_rk)
        lay.addLayout(form)
        self.note = QLabel("", self)
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.btn_reset = QPushButton(tr("새로 시작"), self)
        self.btn_reset.setToolTip(tr("암호와 복구 키를 모두 잊었으면 이 드라이브의 이력을 지우고 새로 기록합니다."))
        self.btn_reset.clicked.connect(self._reset)
        row.addWidget(self.btn_reset)
        row.addStretch(1)
        b_ok = QPushButton(tr("풀기"), self)
        b_ok.setDefault(True)
        b_ok.clicked.connect(self._unlock)
        b_skip = QPushButton(tr("건너뛰기"), self)
        b_skip.clicked.connect(self.reject)
        row.addWidget(b_ok)
        row.addWidget(b_skip)
        lay.addLayout(row)

    def _unlock(self):
        pw, rk = self.ed_pw.text(), self.ed_rk.text().strip()
        if not pw and not rk:
            self.note.setText(tr("이력 암호나 복구 키를 넣으세요."))
            return
        try:
            rh.drive_unlock(self._fpath, pw, rk)       # 사용자가 누른 한 번 — scrypt 한 번과 작은 파일 하나(§10)
        except rh.DriveLocked:
            self.note.setText(tr("맞지 않습니다."))
            return
        except Exception as e:
            self.note.setText(str(e))
            return
        self.result_kind = "unlocked"
        self.accept()

    def _reset(self):
        ret = QMessageBox.question(self, tr("새로 시작"),
                                   tr("이 드라이브의 열람 이력을 지우고 새로 시작할까요? 되돌릴 수 없습니다.\n각 컴퓨터의 열람 이력은 그대로입니다."),
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ret != QMessageBox.StandardButton.Yes:
            return
        try:
            import os
            os.remove(self._fpath)
        except OSError as e:
            self.note.setText(str(e))
            return
        kpw, _krk, _at = rh.keyring_get()
        if not kpw:
            PasswordDialog(self).exec()
        self.result_kind = "reset"
        self.accept()
