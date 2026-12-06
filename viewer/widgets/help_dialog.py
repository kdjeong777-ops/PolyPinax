"""사용법 다이얼로그 (v1.6.22 — 전면 현행화). 본문은 261008 부터 언어별 리소스 `resources/help/`.
261204-27(다국어 SOT §8 '사용법 도움말'): [PDF 로 열기]·[PDF 로 저장] — 누를 때 지금 언어의 HTML 을 PDF 로 만든다(따로 둔 PDF 파일 없음)."""
from __future__ import annotations

import os
import re
import tempfile

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QTextBrowser, QDialogButtonBox, QPushButton, QFileDialog, QMessageBox,
)
from viewer.i18n import tr
from viewer.help_pdf import html_pdf, HtmlPdfWorker     # 261205-93: 위젯 밖·배경 스레드(html_pdf 는 usage_pdf 가 씀)


def usage_html() -> str:
    """사용법 본문 — `resources/help/help_<코드>.html` 을 대체 사슬 차례로 찾는다(다국어 SOT §8).
    한국어가 아닌 도움말은 숨긴 한국 전용 기능(§7)을 빼고 쓴다."""
    return _usage()[1]


def _usage() -> tuple:
    """(언어 코드, HTML) — PDF 이름에 실제로 찾은 언어를 쓰려고 함께 돌려준다."""
    from viewer.i18n import resource_chain
    from viewer.resources_path import resource_path
    for code in resource_chain():
        try:
            p = resource_path("help/help_%s.html" % code)
            with open(p, encoding="utf-8") as f:
                return code, f.read()
        except OSError:
            continue
    return "", "<p>%s</p>" % tr("사용법 파일을 찾지 못했습니다.")


def pdf_name(code: str) -> str:
    """기본 파일 이름 — 이름을 다시 읽는 코드는 없지만 언어 코드를 붙여 두 언어 판이 겹치지 않게."""
    return "PolyPinax_help_%s.pdf" % (code or "ko")


TEMP_SUBDIR = "PolyPinax_help"


def temp_pdf_path(name: str) -> str:
    """[PDF 로 열기] 가 쓸 임시 경로 — `%TEMP%\\PolyPinax_help\\` 한 곳(261205-43, 점검 261205-27 L6).
    ① 지난번에 연 임시 PDF 들을 지운다 — 리더가 아직 잡고 있으면 못 지워 그대로 두고, 놓은 것은 이때 정리된다(쌓이지 않게).
    ② 같은 이름이 남아 있으면(리더가 잡음) `이름 (2).pdf` 처럼 새 이름 — 잡힌 파일에 다시 써서 '만들지 못했습니다' 가 나지 않게.
    사용법·명함 구글 도움말이 함께 쓰는 한 길. 파일 몇 개 지우기라 메인에서 한다."""
    d = os.path.join(tempfile.gettempdir(), TEMP_SUBDIR)
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass                                # 리더가 잡고 있음 — 다음에 지운다
    stem, ext = os.path.splitext(name)
    p, i = os.path.join(d, name), 2
    while os.path.exists(p):
        p = os.path.join(d, "%s (%d)%s" % (stem, i, ext))
        i += 1
    return p


_URL_RE = re.compile(r"(?<![\w/\"'>])((?:https?://)?console\.cloud\.google\.com(?:/[\w./?=&%-]*[\w/])?)")


def linkify(text: str) -> str:
    """글 → HTML — 이스케이프하고 줄바꿈을 `<br>` 로, 구글 클라우드 콘솔 주소는 눌리는 링크로
    (구글 싱크 SOT §5.29 '[도움말] 창'·명함 SOT §5.34 '권한', 261205-20)."""
    import html as _h
    s = _h.escape(str(text or ""), quote=False)

    def _a(m):
        u = m.group(1)
        href = u if u.startswith("http") else "https://" + u
        return '<a href="%s">%s</a>' % (href, u)
    return _URL_RE.sub(_a, s).replace("\n", "<br>")


def usage_pdf(path: str) -> int:
    """지금 언어의 사용법을 A4 PDF 로 `path` 에 쓰고 `<h3>` 절을 책갈피로 단다. 쪽 수를 돌려준다(검사·배경에서 부르는 동기 판).
    Qt 의 HTML 그리기(`QTextDocument.print`)를 써서 사용법 창과 같은 모양 — 새 의존성 없음.
    실측(261204-27): ko 15쪽·약 210KB, 글꼴 읽은 뒤 0.5~0.6초·처음 한 번 2~3.8초 → 사용법 창은 배경(`HtmlPdfWorker`, 261205-93)."""
    return html_pdf(_usage()[1], path, tr("PolyPinax — 사용법"))


class HelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("PolyPinax — 사용법"))
        self.resize(760, 680)

        layout = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setHtml(usage_html())
        browser.setOpenExternalLinks(True)
        layout.addWidget(browser, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.btn_pdf_open = QPushButton(tr("PDF 로 열기"))
        self.btn_pdf_open.setToolTip(tr("이 사용법을 PDF 로 만들어 새 창에 엽니다(책갈피 포함)"))
        self.btn_pdf_save = QPushButton(tr("PDF 로 저장"))
        self.btn_pdf_save.setToolTip(tr("이 사용법을 PDF 파일로 저장합니다(책갈피 포함)"))
        btns.addButton(self.btn_pdf_open, QDialogButtonBox.ButtonRole.ActionRole)
        btns.addButton(self.btn_pdf_save, QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_pdf_open.clicked.connect(self._open_pdf)
        self.btn_pdf_save.clicked.connect(self._save_pdf)
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        layout.addWidget(btns)

    def _make(self, path: str, then) -> bool:
        """PDF 를 배경 스레드에서 만들고, 다 되면 메인에서 `then(path)` (261205-93 — 처음 한 번 글꼴 읽기로 2~3.8초 서던 것).
        만드는 동안 두 단추를 끈다(겹쳐 누르지 않게). 이미 만드는 중이면 False.
        끝은 창의 메서드(`_pdf_done`)로 받는다 — 그 사이 창을 닫아 지우면(`run_modal` 의 deleteLater) Qt 가 연결을 끊어
        늦은 결과가 지운 단추를 건드리지 않는다(261207-5, 점검 261205-99 F1 — 종전 클로저는 RuntimeError, 명함 도움말 창 261205-98 과 같은 꼴).
        스레드·일꾼 참조는 `help_pdf.start` 가 모듈에서 잡는다 — 창에 두면 창과 함께 거둬져 도는 QThread 가 지워져 죽는다."""
        if getattr(self, "_busy", False):
            return False
        from viewer import help_pdf
        self._busy = True
        self._then = then
        for b in (self.btn_pdf_open, self.btn_pdf_save):
            b.setEnabled(False)
        self.setCursor(Qt.CursorShape.BusyCursor)
        w = HtmlPdfWorker(_usage()[1], path, tr("PolyPinax — 사용법"))   # 글 읽기·tr 은 메인에서
        w.done.connect(self._pdf_done)
        help_pdf.start(w)          # 스레드 참조는 창 밖에서 — 창이 먼저 지워져도 도는 QThread 를 지우지 않게(261207-5)
        return True

    def _pdf_done(self, p: str, err: str):
        then, self._then = getattr(self, "_then", None), None
        self._busy = False
        for b in (self.btn_pdf_open, self.btn_pdf_save):
            b.setEnabled(True)
        self.unsetCursor()
        if err:
            QMessageBox.warning(self, tr("사용법 PDF"), tr("PDF 를 만들지 못했습니다.\n{e}").format(e=err))
            return
        if then:
            then(p)

    def _open_pdf(self):
        """임시 폴더에 만들어 새 PolyPinax 창으로 연다 — 지금 창의 폴더·편집은 그대로(new_window 한 길)."""
        path = temp_pdf_path(pdf_name(_usage()[0]))         # 261205-43: 잡힌 임시 파일에 다시 쓰지 않게

        def _launch(p):
            from viewer import new_window
            if not new_window.launch(new_window.build_args(file=p)):
                QMessageBox.warning(self, tr("사용법 PDF"), tr("새 창을 열지 못했습니다."))
        self._make(path, _launch)

    def _save_pdf(self):
        start = os.path.join(os.path.expanduser("~"), "Documents", pdf_name(_usage()[0]))
        path, _ = QFileDialog.getSaveFileName(self, tr("PDF 로 저장"), start, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        self._make(path, lambda p: QMessageBox.information(
            self, tr("사용법 PDF"), tr("저장했습니다.\n{path}").format(path=p)))
