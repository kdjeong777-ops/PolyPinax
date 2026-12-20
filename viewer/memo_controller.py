# -*- coding: utf-8 -*-
"""우측 '메모' 탭의 앱 쪽 — 배경에서 읽기·그 자리로 가기·텍스트 저장 (텍스트 창 SOT §12, 261211-210)."""
from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from viewer.i18n import tr


class MemoWorker(QObject):
    done = pyqtSignal(int, object)                    # 세대, 결과(None = 읽지 못함)
    finished = pyqtSignal()

    def __init__(self, gen: int, path: str):
        super().__init__()
        self.gen, self.path = gen, path
        self._cancel = False

    def request_cancel(self):
        self._cancel = True

    def run(self):
        res = None
        try:
            from viewer import pacing, pdf_memo, secure_store
            res = pdf_memo.read_all(self.path, secure_store.get_session(self.path), cancelled=lambda: self._cancel,
                                    pace=lambda: pacing.pace(self))
        except Exception:
            pass
        finally:
            if not self._cancel:
                self.done.emit(self.gen, res)
            self.finished.emit()


class MemoMixin:
    """`MainWindow` 에 섞는다. 탭이 보일 때만 읽는다 — 안 볼 때는 파일을 열지 않는다(응답성 SOT §4 ⑥)."""

    def _memo_init(self) -> None:
        from viewer.widgets.memo_panel import MemoPanel
        self.memo_panel = MemoPanel()
        self._memo_gen, self._memo_key, self._memo_worker, self._memo_keep = 0, None, None, []
        self.memo_panel.shown.connect(self._memo_refresh)
        self.memo_panel.jumpRequested.connect(self._memo_jump)
        self.memo_panel.saveRequested.connect(self._memo_save)

    def _memo_refresh(self) -> None:
        """본문 문서가 바뀌었거나 탭이 보이게 됐다."""
        p = getattr(self, "memo_panel", None)
        if p is None or not p.isVisible():
            return
        mv = self.main_view
        f = str(mv.current_file() or "") if mv is not None and getattr(mv, "_doc", None) is not None else ""
        if not f.lower().endswith(".pdf"):
            key = ("", 0, 0)
        else:
            try:
                st = os.stat(f)
                key = (os.path.normcase(f), st.st_size, st.st_mtime_ns)
            except OSError:
                key = (os.path.normcase(f), 0, 0)
        if key == self._memo_key:
            return
        self._memo_key = key
        self._memo_gen += 1
        if self._memo_worker is not None:
            self._memo_worker.request_cancel()
            self._memo_worker = None
        if not key[0]:
            p.set_message(tr("PDF 를 먼저 여세요."))
            return
        p.set_message(tr("메모를 읽는 중…"))
        from viewer.workers import run_in_thread
        w = self._memo_worker = MemoWorker(self._memo_gen, f)
        w.done.connect(self._memo_done)
        run_in_thread(w, self._memo_keep)

    def _memo_close(self) -> None:
        if self._memo_worker is not None:
            self._memo_worker.request_cancel()

    def _memo_done(self, gen: int, res) -> None:
        if gen != self._memo_gen:
            return
        self._memo_worker = None
        if res is None:
            self.memo_panel.set_message(tr("메모를 읽지 못했습니다."))
            self._memo_key = None                     # 다음에 탭을 열면 다시 읽는다
        elif res["locked"]:
            self.memo_panel.set_message(tr("암호로 보호된 PDF 라 메모를 읽지 못했습니다."))
            self._memo_key = None
        else:
            self.memo_panel.set_rows(res["rows"], res["more"])

    def _memo_jump(self, r: dict) -> None:
        mv = self.main_view
        if mv is None or getattr(mv, "_doc", None) is None:
            return

        def go():
            if mv.current_page() != r["page"]:
                mv.go_to_page(int(r["page"]))
            if mv.current_page() == r["page"]:
                mv.highlight_word_groups([([r["rect"]], "select")], src="memo")      # 본문을 누르면 지워지는 강조(입력 SOT §2.6)
        mv.jump("memo", go)                           # 뒤로 가기(입력 SOT §3.2.8)로 돌아온다

    def _memo_save(self, text: str) -> None:
        from PyQt6.QtWidgets import QFileDialog, QMessageBox
        f = str(self.main_view.current_file() or "")
        if not text or not f:
            return
        p = Path(f)
        out, _ = QFileDialog.getSaveFileName(self, tr("메모를 텍스트로 저장"), str(p.with_name(tr("{name}_메모").format(name=p.stem) + ".txt")),
                                             tr("텍스트 파일 (*.txt)"))
        if not out:
            return
        err = self._file_op_bg(lambda: Path(out).write_text(text, encoding="utf-8-sig"), tr("메모를 저장하는 중…"), tr("메모를 텍스트로 저장"))
        if err is not None:
            QMessageBox.warning(self, tr("저장 실패"), str(err))
            return
        self.status.showMessage(tr("저장했습니다: {name}").format(name=Path(out).name), 6000)
