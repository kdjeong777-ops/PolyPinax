# -*- coding: utf-8 -*-
"""명함에 추가 — 갈래 판정 일꾼·확인 표·문서 쪽 고르기 (명함 SOT §5.33, D33, 261205-12).

본 화면 책갈피창·사진 목록 우클릭 `명함에 추가` 로 넘어온 파일을 PolyCardex 가 받아 배경에서 펼치고 가른 뒤(`AddSortWorker`)
표(`AddSortDialog`)로 보이고, 문서는 쪽을 고른다(`AddPagesDialog`). 흐름은 명함찾기 `BizcardFindDialog.add_from_viewer`.
★ 경로·글은 로그에 싣지 않는다(명함 SOT §2.1 의 3).
"""
from __future__ import annotations

import os

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QComboBox,
                             QHeaderView, QDialogButtonBox, QRadioButton, QLineEdit, QPushButton, QButtonGroup)

from viewer.i18n import tr
from viewer.bizcard import addfiles as AF

SKIP = "skip"                       # 표에서 '빼기'


def kind_labels() -> list:
    """표 갈래 풀다운 — (값, 글)."""
    return [(AF.CARD, tr("명함")), (AF.PHOTO, tr("인물 사진")), (AF.DOC, tr("문서 → 그림")), (SKIP, tr("빼기"))]


class AddSortWorker(QObject):
    """펼치기·갈래 판정(배경 — OCR 포함). progress(한 것, 모두) · done([(경로, 갈래, 쪽 수)], 받지 않는 파일 수, 멈춤)."""
    progress = pyqtSignal(int, int)
    done = pyqtSignal(list, int, bool)
    finished = pyqtSignal()

    def __init__(self, paths):
        super().__init__()
        self._paths = list(paths or [])
        self.stopped = False

    def stop(self):
        self.stopped = True

    def run(self):
        out, skipped = [], 0
        try:
            files, skipped = AF.expand(self._paths, stop=lambda: self.stopped)
            self.progress.emit(0, len(files))
            for i, f in enumerate(files):
                if self.stopped:
                    break
                try:
                    k, n = AF.classify(f)
                except Exception:                        # 경로는 싣지 않는다
                    k, n = AF.PHOTO, 1
                out.append((f, k, int(n)))
                self.progress.emit(i + 1, len(files))
        except Exception:
            pass
        finally:
            self.done.emit(out, int(skipped), bool(self.stopped))
            self.finished.emit()


class AddSortDialog(QDialog):
    """갈래 확인 표 — 파일 이름·쪽 수·갈래 풀다운. [진행] = accept."""

    def __init__(self, parent, items, skipped=0):
        super().__init__(parent)
        self.setWindowTitle(tr("명함에 추가"))
        self._items = list(items)
        v = QVBoxLayout(self)
        self.lbl_head = QLabel()
        self.lbl_head.setWordWrap(True)
        v.addWidget(self.lbl_head)
        self.table = QTableWidget(len(self._items), 3)
        self.table.setHorizontalHeaderLabels([tr("파일"), tr("쪽"), tr("갈래")])
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._combos = []
        for r, (p, k, n) in enumerate(self._items):
            it = QTableWidgetItem(os.path.basename(p))
            it.setToolTip(p)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 0, it)
            itn = QTableWidgetItem(str(n))
            itn.setFlags(itn.flags() & ~Qt.ItemFlag.ItemIsEditable)
            itn.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r, 1, itn)
            cb = QComboBox()
            for val, text in kind_labels():
                cb.addItem(text, val)
            cb.setCurrentIndex(max(0, cb.findData(k)))
            cb.currentIndexChanged.connect(lambda _i: self._head())
            self.table.setCellWidget(r, 2, cb)
            self._combos.append(cb)
        v.addWidget(self.table, 1)
        self._skipped = int(skipped or 0)
        bb = QDialogButtonBox()
        self.btn_go = bb.addButton(tr("진행"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(560, min(640, 160 + 30 * max(3, len(self._items))))
        self._head()

    def _head(self):
        cnt = {AF.CARD: 0, AF.PHOTO: 0, AF.DOC: 0}
        for _p, k, _n in self.items():
            if k in cnt:
                cnt[k] += 1
        t = tr("명함 {c} · 사진 {p} · 문서 {d}").format(c=cnt[AF.CARD], p=cnt[AF.PHOTO], d=cnt[AF.DOC])
        if self._skipped:
            t += " — " + tr("받지 않는 파일 {n}개").format(n=self._skipped)
        self.lbl_head.setText(t + "\n" + tr("갈래가 틀리면 바꾼 뒤 [진행] — 명함은 명함 OCR 관리에서 확인하고, 사진·문서는 넣을 사람을 고릅니다."))
        self.btn_go.setEnabled(any(k != SKIP for _p, k, _n in self.items()))

    def items(self) -> list:
        """[(경로, 갈래, 쪽 수)] — 지금 풀다운 값."""
        return [(p, self._combos[r].currentData(), n) for r, (p, _k, n) in enumerate(self._items)]

    def set_kind(self, path, kind) -> bool:
        for r, (p, _k, _n) in enumerate(self._items):
            if os.path.normcase(p) == os.path.normcase(str(path)):
                self._combos[r].setCurrentIndex(max(0, self._combos[r].findData(kind)))
                return True
        return False


class AddPagesDialog(QDialog):
    """글자가 있는 문서 — 그림으로 바꿔 등록할지, 전체/쪽 범위. accept = 등록, reject = 빼기. 한 쪽(그림)이면 묻기만."""

    def __init__(self, parent, path, pages: int):
        super().__init__(parent)
        self._n = max(1, int(pages or 1))
        self.setWindowTitle(tr("명함에 추가 — 문서"))
        v = QVBoxLayout(self)
        lbl = QLabel(tr("'{name}' 은(는) 글자가 있는 문서입니다 — 그림으로 바꿔 인물 사진으로 등록할까요?").format(
            name=os.path.basename(str(path))))
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.rb_all = QRadioButton(tr("전체 ({n}쪽)").format(n=self._n))
        self.rb_range = QRadioButton(tr("쪽 범위"))
        self.ed_range = QLineEdit()
        self.ed_range.setPlaceholderText(tr("예: 1-3, 5"))
        grp = QButtonGroup(self)
        grp.addButton(self.rb_all)
        grp.addButton(self.rb_range)
        self.rb_all.setChecked(True)
        self.ed_range.textEdited.connect(lambda _t: self.rb_range.setChecked(True))
        v.addWidget(self.rb_all)
        row = QHBoxLayout()
        row.addWidget(self.rb_range)
        row.addWidget(self.ed_range, 1)
        v.addLayout(row)
        multi = self._n > 1
        for w in (self.rb_all, self.rb_range, self.ed_range):
            w.setVisible(multi)
        bb = QDialogButtonBox()
        b_ok = bb.addButton(tr("등록"), QDialogButtonBox.ButtonRole.AcceptRole)
        b_skip = QPushButton(tr("빼기"))
        bb.addButton(b_skip, QDialogButtonBox.ButtonRole.RejectRole)
        b_ok.setDefault(True)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def pages(self) -> list:
        """고른 쪽(0부터). 한 쪽짜리는 [0]."""
        if self._n <= 1:
            return [0]
        if self.rb_range.isChecked():
            return AF.parse_pages(self.ed_range.text(), self._n)
        return list(range(self._n))
