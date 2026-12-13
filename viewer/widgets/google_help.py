# -*- coding: utf-8 -*-
"""구글 클라우드 콘솔 준비 안내 — 명함 구글 싱크와 노트 동기화가 함께 쓰는 글 조각과 글 창(261211-85).

노트 SOT §14.2 '연결 안내'·구글 주소록 싱크 SOT §5.29 '클라이언트 ID'. 콘솔 단계(프로젝트·인증 플랫폼·테스트 사용자·클라이언트)와
흔한 실패(403·7일)는 **이 한 곳**에 두고, 각 기능은 켤 API·앱 안 차례만 따로 쓴다(같은 글을 두 곳에 두지 않는다).
글 창 `GoogleHelpDialog` 은 종전 명함 [도움말] 창(261205-20)을 그대로 옮긴 것 — 콘솔 주소는 눌러 브라우저로,
[PDF 로 저장]·[PDF 리더로 열기](배경 `help_pdf.HtmlPdfWorker`, 261205-98·261207-5).
"""
from __future__ import annotations

import os

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QPushButton, QMessageBox
from PyQt6.QtCore import Qt
from viewer.i18n import tr, tr_noop

# ── 함께 쓰는 콘솔 단계(번호는 두 안내가 같다 — 2번 'API 켜기' 만 기능마다) ──
STEP_PROJECT = tr_noop("1. 프로젝트 만들기: 위쪽 프로젝트 고르기 → [새 프로젝트] → 이름(예: {app}) → [만들기]. "
                       "만든 뒤 위쪽에서 그 프로젝트가 골라져 있는지 확인합니다.")
STEP_CONSENT = tr_noop("3. 'Google 인증 플랫폼' 시작하기: 앱 이름(예: {app})·사용자 지원 이메일·연락처 이메일에 본인 Gmail. "
                       "대상은 '외부'(개인 Gmail 은 '내부' 를 고를 수 없습니다). 로고·홈페이지·개인정보처리방침·도메인은 비워 둡니다"
                       "(로고를 올리면 구글 검증 제출이 필요해집니다).")
STEP_TESTUSER = tr_noop("4. 테스트 사용자: 'Google 인증 플랫폼 → 대상 → 테스트 사용자 → [+ Add users]' 에 로그인할 본인 Gmail 을 넣습니다"
                        "(빠뜨리면 로그인 때 '403 오류: access_denied — 앱은 현재 테스트 중' 이 뜹니다). "
                        "테스트 상태에서는 7일마다 다시 연결해야 합니다.")
STEP_CLIENT = tr_noop("5. 클라이언트 만들기: 'Google 인증 플랫폼 → 클라이언트 → [클라이언트 만들기]' → 애플리케이션 유형 '데스크톱 앱', "
                      "이름(예: {app}), 'AI 기반 에이전트에 이 클라이언트 사용' 은 체크하지 않음 → [만들기] → "
                      "나온 클라이언트 ID·보안 비밀을 복사합니다.")
TROUBLE_403 = tr_noop("· '403 오류: access_denied' — 4번 테스트 사용자에 그 Gmail 이 없습니다.")
TROUBLE_7DAYS = tr_noop("· 7일이 지나 '연결 안 됨' — [구글 계정 연결] 만 다시 누르면 됩니다.")
FOOTER = tr_noop("콘솔에서 바꾼 설정은 반영되는 데 몇 분 걸릴 수 있습니다. 로그인은 구글 화면에서 하고, 이 앱은 구글 비밀번호를 보지 않습니다.")

CLIENT_SUFFIX = ".apps.googleusercontent.com"     # 데스크톱 앱 클라이언트 ID 의 끝(입력 창이 이것으로 잘못 넣은 값을 거른다)


def console_steps(app: str, api_step: str) -> str:
    """1~5번 — `api_step` 은 기능마다 쓰는 2번(이미 tr 한 글)."""
    return "\n".join((tr(STEP_PROJECT).format(app=app), api_step, tr(STEP_CONSENT).format(app=app),
                      tr(STEP_TESTUSER), tr(STEP_CLIENT).format(app=app)))


# ── 노트 동기화 안내(261211-85, 사용자 지시 '구글계정연결 관련 설명 … 필요한 API이름도 … 구글 명함을 하지 않는 사람도 알 수 있게') ──
NOTE_INTRO = tr_noop("노트를 구글 드라이브로 동기화하려면 처음 한 번, 구글 클라우드 콘솔(console.cloud.google.com)에서 내 'OAuth 클라이언트' 를 만듭니다. "
                     "명함 구글 싱크를 쓰지 않아도 아래 차례만 따라 하면 됩니다. 주소를 누르면 브라우저에서 열립니다.\n"
                     "\n"
                     "★ 켤 API 는 하나 — Google Drive API — console.cloud.google.com/apis/library/drive.googleapis.com\n"
                     "   노트는 내 드라이브의 '앱 전용 폴더' 에 둡니다(권한 범위 drive.appdata — 이 앱이 만든 파일만 보고, 내 드라이브의 다른 파일은 보지 않습니다). "
                     "연결한 계정 메일을 보이려고 openid·email 도 묻습니다.")
NOTE_STEP_API = tr_noop("2. API 켜기: 왼쪽 'API 및 서비스 → 라이브러리' 에서 'Google Drive API' 를 검색해 [사용]. 위 바로가기 주소로 가도 됩니다. "
                        "켜졌으면 [사용] 대신 [관리] 가 보이고 'API 및 서비스 → 사용 설정된 API 및 서비스' 목록에 나옵니다.")
NOTE_IN_APP = tr_noop("그다음 이 앱에서:\n"
                      "6. 환경설정 → 고급 › 추가 기능 → PolyNote :: 노트 → '구글 드라이브로 노트 동기화' 를 켜고 [구글 계정 연결] → 뜨는 창에 클라이언트 ID·보안 비밀을 붙여 넣고 [연결] → "
                      "브라우저에서 4번에 넣은 계정을 고르고, 'Google 에서 확인하지 않은 앱' 이 뜨면 [계속] → 권한(앱 전용 폴더)에 체크 → [계속]. "
                      "환경설정에 '연결됨: (메일)' 이 보이면 [확인] 으로 닫습니다. 노트는 저장할 때와 몇 분마다 올리고 받습니다.\n"
                      "7. 다른 PC 에서도 같은 클라이언트 ID 로 연결해야 같은 노트가 보입니다. 명함 구글 싱크도 쓰면 같은 클라이언트 ID 를 함께 씁니다"
                      "(그때는 People API 등 명함 쪽 API 도 같은 프로젝트에서 켭니다 — 명함 환경설정 [도움말]).")
NOTE_TROUBLE = tr_noop("안 될 때:\n"
                       "· 클라이언트 ID·보안 비밀을 잘못 넣었으면 — 브라우저에 'invalid_client'·'OAuth client was not found' 가 뜨고 연결이 끝나지 않습니다. "
                       "진행 창의 [취소] → [구글 계정 연결] 을 다시 누르면 입력 창에 지금 값이 채워져 나오니 고쳐 넣으세요.\n"
                       "· 드라이브 권한이 없다(accessNotConfigured·SERVICE_DISABLED) — 콘솔에서 Google Drive API 가 [사용] 인지 확인하고 몇 분 뒤 다시 연결합니다.")
NOTE_CLIENT_RISK = tr_noop("· 클라이언트 ID 를 바꾸면 — 드라이브의 앱 전용 폴더는 클라이언트 ID 마다 따로라 전에 올린 노트가 보이지 않습니다. "
                           "바꾸기 전에 환경설정의 [이 PC 노트 zip 으로 내보내기] 로 백업하세요.")


def note_help_text() -> str:
    """노트 동기화 안내 전문(지금 언어)."""
    return "\n".join((tr(NOTE_INTRO), "", console_steps("PolyPinax", tr(NOTE_STEP_API)), "", tr(NOTE_IN_APP), "",
                      tr(NOTE_TROUBLE), tr(TROUBLE_403), tr(TROUBLE_7DAYS), tr(NOTE_CLIENT_RISK), "", tr(FOOTER)))


class GoogleHelpDialog(QDialog):
    """콘솔 준비 안내 글 창 — 콘솔 주소는 눌러 기본 브라우저로, 아래 [PDF 로 저장]·[PDF 리더로 열기]·[닫기].
    PDF 는 누를 때 지금 언어의 글로 만든다(사용법 창과 같은 `help_pdf.HtmlPdfWorker` — 배경, 261205-98).
    기능마다 `TITLE`·`MSG_TITLE`·`PDF_NAME`·`body()` 를 바꾼다(명함 = `GsyncHelpDialog`, 노트 = `NoteGoogleHelpDialog`)."""

    TITLE = tr_noop("노트 동기화 — 구글 계정 연결 안내")
    MSG_TITLE = tr_noop("노트 동기화")
    PDF_NAME = "PolyPinax_note_google_help.pdf"

    @classmethod
    def body(cls) -> str:
        return note_help_text()

    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QTextBrowser, QDialogButtonBox
        self.setWindowTitle(tr(self.TITLE))
        self.resize(720, 640)
        v = QVBoxLayout(self)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setHtml(self.html())
        v.addWidget(self.browser, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.btn_pdf_save = QPushButton(tr("PDF 로 저장"))
        self.btn_pdf_save.setToolTip(tr("이 도움말을 PDF 파일로 저장합니다"))
        self.btn_pdf_open = QPushButton(tr("PDF 리더로 열기"))
        self.btn_pdf_open.setToolTip(tr("이 도움말을 PDF 로 만들어 이 PC 의 기본 PDF 프로그램으로 엽니다"))
        bb.addButton(self.btn_pdf_save, QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton(self.btn_pdf_open, QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_pdf_save.clicked.connect(lambda _c=False: self.save_pdf())
        self.btn_pdf_open.clicked.connect(lambda _c=False: self.open_pdf())
        bb.rejected.connect(self.close)
        v.addWidget(bb)

    @classmethod
    def html(cls) -> str:
        from viewer.widgets.help_dialog import linkify
        return "<h3>%s</h3><p>%s</p>" % (tr(cls.TITLE), linkify(cls.body()))

    def busy(self) -> bool:
        return bool(getattr(self, "_then", None))

    def _make(self, path: str, then) -> bool:
        """PDF 를 배경 스레드에서 만들고, 다 되면 메인에서 `then(path)` — 사용법 창과 같은 일꾼(`help_pdf.HtmlPdfWorker`,
        응답성 SOT §4 표, 261205-98: 종전엔 메인에서 만들어 처음 한 번 글꼴 읽기로 2~3.8초 섰다). 만드는 동안 두 단추를 끈다.
        끝은 창의 메서드(`_pdf_done`)로 받는다 — 그 사이 창이 지워지면 Qt 가 연결을 끊어 늦은 결과가 지운 창을 건드리지 않는다.
        스레드 참조는 `help_pdf.start`(모듈 목록) — 창의 목록에 두면 창이 거둬질 때 도는 QThread 가 지워져 프로그램이 죽는다.
        이미 만드는 중이면 False."""
        if self.busy():
            return False
        from viewer.help_pdf import HtmlPdfWorker, start
        self._then = then
        for b in (self.btn_pdf_save, self.btn_pdf_open):
            b.setEnabled(False)
        self.setCursor(Qt.CursorShape.BusyCursor)
        w = HtmlPdfWorker(self.html(), path, tr(self.TITLE))     # 글·tr 은 메인에서
        w.done.connect(self._pdf_done)
        start(w)                    # 스레드 참조는 창이 아니라 help_pdf 모듈 — 창이 먼저 지워져도 도는 스레드가 함께 지워지지 않게(261207-5)
        return True

    def _pdf_done(self, path: str, err: str):
        then, self._then = self._then, None
        for b in (self.btn_pdf_save, self.btn_pdf_open):
            b.setEnabled(True)
        self.unsetCursor()
        if err:
            QMessageBox.warning(self, tr(self.MSG_TITLE), tr("PDF 를 만들지 못했습니다.\n{e}").format(e=err))
            return
        if then:
            then(path)

    def save_pdf(self) -> str:
        from PyQt6.QtWidgets import QFileDialog
        if self.busy():
            return ""
        start = os.path.join(os.path.expanduser("~"), "Documents", self.PDF_NAME)
        path, _ = QFileDialog.getSaveFileName(self, tr("PDF 로 저장"), start, "PDF (*.pdf)")
        if not path:
            return ""
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if not self._make(path, lambda p: QMessageBox.information(
                self, tr(self.MSG_TITLE), tr("저장했습니다.\n{path}").format(path=p))):
            return ""
        return path                                     # 만들기 시작한 경로 — 다 되면 알림(배경, 261205-98)

    def open_pdf(self) -> str:
        """임시 폴더에 만들어 이 PC 의 기본 PDF 프로그램으로 연다(만들기는 배경, 다 되면 연다)."""
        from viewer.widgets.help_dialog import temp_pdf_path
        if self.busy():
            return ""
        path = temp_pdf_path(self.PDF_NAME)                 # 261205-43: 리더가 잡은 임시 파일에 다시 쓰지 않게(사용법과 한 길)

        def _launch(p):
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(p)):
                QMessageBox.warning(self, tr(self.MSG_TITLE), tr("PDF 를 열 프로그램을 찾지 못했습니다.\n{path}").format(path=p))
        return path if self._make(path, _launch) else ""


NoteGoogleHelpDialog = GoogleHelpDialog
