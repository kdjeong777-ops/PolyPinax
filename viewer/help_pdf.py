"""도움말 HTML → A4 PDF 한 길(다국어 SOT §8 '사용법 도움말', 응답성 SOT §4 ⑥).

261205-93: 종전 `help_dialog.html_pdf` 를 위젯 모듈 밖으로 옮기고, 사용법 창은 배경 스레드(`HtmlPdfWorker`)로 부른다 —
처음 한 번 글꼴을 읽느라 2~3.8초 메인이 섰다(261204-27 실측). 여기 함수는 위젯을 쓰지 않아 배경 스레드에서 불러도 된다
(`QTextDocument`·`QPdfWriter` 는 GUI 스레드가 아니어도 그린다). 명함 구글 [도움말] 창(`bizcard_settings_dialog.GsyncHelpDialog`)도
같은 일꾼으로 부른다(261205-98) — 메인에서 `html_pdf` 를 부르는 창은 없다."""
from __future__ import annotations

import os
import re

from PyQt6.QtCore import QObject, pyqtSignal


def html_pdf(html: str, path: str, title: str = "") -> int:
    """HTML → A4 PDF(`path`), `<h3>` 절은 책갈피. 쪽 수를 돌려준다 — 사용법·명함 구글 도움말이 함께 쓰는 한 길(261205-20).
    `.part` 에 쓴 뒤 책갈피를 달아 `path` 로 저장하고 `.part` 는 지운다."""
    from PyQt6.QtCore import QMarginsF
    from PyQt6.QtGui import QTextDocument, QPdfWriter, QPageSize, QPageLayout
    import fitz
    doc = QTextDocument()
    doc.setHtml(html)
    tmp = path + ".part"
    w = QPdfWriter(tmp)
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    w.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
    w.setResolution(300)
    w.setTitle(title)
    w.setCreator("PolyPinax")
    doc.print(w)
    del w                                   # 닫혀야 파일이 끝까지 써진다
    heads = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", h)).strip()
             for h in re.findall(r"<h3[^>]*>(.*?)</h3>", html, flags=re.S)]
    d = fitz.open(tmp)
    try:
        toc, start = [], 0
        for h in heads:                     # 절은 차례대로 나오므로 앞 절이 있던 쪽부터 찾는다
            key = h[:14]
            for i in range(start, d.page_count):
                if d[i].search_for(key):
                    toc.append([1, h, i + 1])
                    start = i
                    break
        d.set_toc(toc)
        n = d.page_count
        d.save(path, garbage=3, deflate=True)
    finally:
        d.close()
        try:
            os.remove(tmp)
        except OSError:
            pass
    return n


_KEEP: list = []      # 도는 스레드·일꾼 — 창이 아니라 여기서 잡는다(261207-5: 창의 `_keep` 에 두면 창이 지워져 파이썬 객체가 거둬질 때 도는 QThread 도 함께 지워져 프로그램이 죽었다)


def start(worker: "HtmlPdfWorker"):
    """일꾼을 배경 스레드로 띄운다(`workers.run_in_thread`) — 참조는 이 모듈이 끝날 때까지 잡고 끝나면 놓는다.
    창은 끝을 자기 메서드로 받는다 — 창이 먼저 지워지면 Qt 가 그 연결을 끊는다."""
    from viewer.workers import run_in_thread
    return run_in_thread(worker, _KEEP)


class HtmlPdfWorker(QObject):
    """`html_pdf` 를 배경 스레드에서 — `workers.run_in_thread` 로 띄운다. done(경로, 오류 글 — 성공이면 "")."""
    done = pyqtSignal(str, str)
    finished = pyqtSignal()

    def __init__(self, html: str, path: str, title: str = ""):
        super().__init__()
        self._args = (html, path, title)

    def run(self):
        err = ""
        try:
            html_pdf(*self._args)
        except Exception as e:              # 창이 메인에서 알린다
            err = str(e) or e.__class__.__name__
        self.done.emit(self._args[1], err)
        self.finished.emit()
