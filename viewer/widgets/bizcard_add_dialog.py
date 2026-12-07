# -*- coding: utf-8 -*-
"""새 명함 추가·명함에 사진·문서 추가 — 펼치기·갈래 판정 일꾼·확인 표·문서 드라이브 올리기 (명함 SOT §5.33, D33·D37, 261205-12·261207-32).

본 화면 책갈피창·사진 목록 우클릭으로 넘어온 파일을 PolyCardex 가 받아 배경에서 펼치고(`AddSortWorker`) —
`새 명함 추가` 는 펼치기만 하고 새 명함 추가 단계 창으로, `명함에 사진·문서 추가` 는 가른 뒤 표(`AddSortDialog` — 사진·문서)로 보이고
문서는 드라이브에 올린다(`DocUploadWorker`). 흐름은 명함찾기 `BizcardFindDialog.cards_from_viewer`·`add_from_viewer`.
★ 경로·글은 로그에 싣지 않는다(명함 SOT §2.1 의 3).
"""
from __future__ import annotations

import os

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QComboBox,
                             QHeaderView, QDialogButtonBox)

from viewer.i18n import tr
from viewer.bizcard import addfiles as AF

SKIP = "skip"                       # 표에서 '빼기'


def kind_labels() -> list:
    """표 갈래 풀다운 — (값, 글). 명함 판정도 사진으로(새 명함은 '새 명함 추가' 몫, D37)."""
    return [(AF.PHOTO, tr("사진")), (AF.DOC, tr("문서 → 드라이브")), (SKIP, tr("빼기"))]


class AddSortWorker(QObject):
    """펼치기·갈래 판정(배경 — OCR 포함). progress(한 것, 모두) · done([(경로, 갈래, 쪽 수)], 받지 않는 파일 수, 멈춤).
    sort=False = 펼치기만('새 명함 추가' — 갈래는 모두 명함, 쪽 수 1). any_ext = 그림·PDF 밖 파일도 받아 판정 없이 문서로."""
    progress = pyqtSignal(int, int)
    done = pyqtSignal(list, int, bool)
    finished = pyqtSignal()

    def __init__(self, paths, sort: bool = True, any_ext: bool = False):
        super().__init__()
        self._paths = list(paths or [])
        self._sort = bool(sort)
        self._any = bool(any_ext)
        self.stopped = False

    def stop(self):
        self.stopped = True

    def run(self):
        out, skipped = [], 0
        try:
            files, skipped = AF.expand(self._paths, stop=lambda: self.stopped, any_ext=self._any)
            self.progress.emit(0, len(files))
            for i, f in enumerate(files):
                if self.stopped:
                    break
                if not self._sort:
                    k, n = AF.CARD, 1
                elif AF.is_other(f):
                    k, n = AF.DOC, 1
                else:
                    try:
                        k, n = AF.classify(f)
                    except Exception:                    # 경로는 싣지 않는다
                        k, n = AF.PHOTO, 1
                out.append((f, k, int(n)))
                self.progress.emit(i + 1, len(files))
        except Exception:
            pass
        finally:
            self.done.emit(out, int(skipped), bool(self.stopped))
            self.finished.emit()


class AddSortDialog(QDialog):
    """갈래 확인 표 — 파일 이름·쪽 수·갈래 풀다운(사진·문서 → 드라이브·빼기). [진행] = accept."""

    def __init__(self, parent, items, skipped=0):
        super().__init__(parent)
        self.setWindowTitle(tr("명함에 사진·문서 추가"))
        self._items = [(p, AF.PHOTO if k == AF.CARD else k, n) for p, k, n in items]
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
                if val == AF.PHOTO and AF.is_other(p):
                    continue                                 # 그림·PDF 가 아닌 파일은 사진으로 넣을 수 없다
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
        cnt = {AF.PHOTO: 0, AF.DOC: 0}
        for _p, k, _n in self.items():
            if k in cnt:
                cnt[k] += 1
        t = tr("사진 {p} · 문서 {d}").format(p=cnt[AF.PHOTO], d=cnt[AF.DOC])
        if self._skipped:
            t += " — " + tr("받지 않는 파일 {n}개").format(n=self._skipped)
        self.lbl_head.setText(t + "\n" + tr("갈래가 틀리면 바꾼 뒤 [진행] — 넣을 사람을 고릅니다. 사진은 인물 사진으로, "
                                           "문서는 구글 드라이브에 그대로 올려 링크를 그 사람의 웹 주소 칸에 넣습니다."))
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


class DocUploadWorker(QObject):
    """배경 문서 올리기(토큰·드라이브 폴더·올리기·공유 — `docdrive.upload`) · done({'links': [...]} 또는 {'error': 갈래, 'detail': ...})."""
    done = pyqtSignal(dict)
    finished = pyqtSignal()

    def __init__(self, cid, secret, files):
        super().__init__()
        self._a = (cid, secret, list(files or []))

    def run(self):
        from viewer.bizcard import gsync_auth as A
        from viewer.bizcard import docdrive as DD
        from viewer.bizcard import mailsend as MS
        from viewer.bizcard.gsync_api import Api
        cid, sec, files = self._a
        try:
            api = Api(lambda: A.access_token(cid, sec))
            res = {"links": DD.upload(api, files)}
        except MS.MailError as e:
            res = {"error": e.why, "detail": e.detail}
        except Exception as e:                            # noqa: BLE001 — 이 PC 에서 난 예외(파일 읽기 등)
            res = {"error": "other", "detail": type(e).__name__}
        self.done.emit(res)
        self.finished.emit()
