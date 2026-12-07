# -*- coding: utf-8 -*-
"""새 명함 추가·주소록에 사진 추가 — 펼치기 일꾼 (명함 SOT §5.33, D33·D37·D40, 261205-12·261207-32·261207-37).

본 화면 책갈피창·사진 목록 우클릭으로 넘어온 파일을 PolyCardex 가 받아 배경에서 펼친다(`ExpandWorker`) —
`새 명함 추가` 는 새 명함 추가 단계 창 1단계로, `주소록에 사진 추가` 는 그림 파일만 받아 바로 사람 고르기로
(갈래 확인 표·판정 OCR·문서 드라이브 올리기는 없앰 — D40, 종전 D37). 흐름은 명함찾기 `BizcardFindDialog.cards_from_viewer`·`add_from_viewer`.
★ 경로·글은 로그에 싣지 않는다(명함 SOT §2.1 의 3).
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal

from viewer.bizcard import addfiles as AF


class ExpandWorker(QObject):
    """펼치기(배경) — exts 의 파일만. progress(한 것, 모두) · done([경로], 받지 않는 파일 수, 멈춤)."""
    progress = pyqtSignal(int, int)
    done = pyqtSignal(list, int, bool)
    finished = pyqtSignal()

    def __init__(self, paths, exts=AF.EXTS):
        super().__init__()
        self._paths = list(paths or [])
        self._exts = tuple(exts)
        self.stopped = False

    def stop(self):
        self.stopped = True

    def run(self):
        out, skipped = [], 0
        try:
            out, skipped = AF.expand(self._paths, stop=lambda: self.stopped, exts=self._exts)
            self.progress.emit(len(out), len(out))
        except Exception:                                   # 경로는 싣지 않는다
            pass
        finally:
            self.done.emit(list(out), int(skipped), bool(self.stopped))
            self.finished.emit()
