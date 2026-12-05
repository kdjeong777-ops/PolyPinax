"""사용법 다이얼로그 (v1.6.22 — 전면 현행화). 본문은 261008 부터 언어별 리소스 `resources/help/`.
261204-27(다국어 SOT §8 '사용법 도움말'): [PDF 로 열기]·[PDF 로 저장] — 누를 때 지금 언어의 HTML 을 PDF 로 만든다(따로 둔 PDF 파일 없음)."""
from __future__ import annotations

import os
import re
import tempfile

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QTextBrowser, QDialogButtonBox, QPushButton, QFileDialog, QMessageBox, QApplication,
)
from viewer.i18n import tr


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


def html_pdf(html: str, path: str, title: str = "") -> int:
    """HTML → A4 PDF(`path`), `<h3>` 절은 책갈피. 쪽 수를 돌려준다 — 사용법·명함 구글 도움말이 함께 쓰는 한 길(261205-20)."""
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


def usage_pdf(path: str) -> int:
    """지금 언어의 사용법을 A4 PDF 로 `path` 에 쓰고 `<h3>` 절을 책갈피로 단다. 쪽 수를 돌려준다.
    Qt 의 HTML 그리기(`QTextDocument.print`)를 써서 사용법 창과 같은 모양 — 새 의존성 없음.
    실측(261204-27): ko 15쪽·약 210KB, 앱 안(글꼴 읽은 뒤) 0.5~0.6초 → 메인 스레드(응답성 SOT 상한 1초 안)."""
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

    def _make(self, path: str) -> bool:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            usage_pdf(path)
            return True
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, tr("사용법 PDF"), tr("PDF 를 만들지 못했습니다.\n{e}").format(e=e))
            return False
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

    def _open_pdf(self):
        """임시 폴더에 만들어 새 PolyPinax 창으로 연다 — 지금 창의 폴더·편집은 그대로(new_window 한 길)."""
        path = temp_pdf_path(pdf_name(_usage()[0]))         # 261205-43: 잡힌 임시 파일에 다시 쓰지 않게
        if not self._make(path):
            return
        from viewer import new_window
        if not new_window.launch(new_window.build_args(file=path)):
            QMessageBox.warning(self, tr("사용법 PDF"), tr("새 창을 열지 못했습니다."))

    def _save_pdf(self):
        start = os.path.join(os.path.expanduser("~"), "Documents", pdf_name(_usage()[0]))
        path, _ = QFileDialog.getSaveFileName(self, tr("PDF 로 저장"), start, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if self._make(path):
            QMessageBox.information(self, tr("사용법 PDF"), tr("저장했습니다.\n{path}").format(path=path))
