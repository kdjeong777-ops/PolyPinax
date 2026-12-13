# -*- coding: utf-8 -*-
"""261211-85(노트 SOT §14.2 '연결 안내'·구글 주소록 싱크 SOT §5.29, 사용자 지시) — 노트 구글 계정 연결.

사용자 원문: "구글계정연결 관련 설명 내용을 추가해.(필요한 API이름도) 구글 명함을 하지 않는 사람도 알 수 있게.
또한, 한번 ID를 잘못 입력하면, 이후 계속 같은 정보로 시도할 수 있고 새로운 ID로 입력할 수가 없어. 수정해."

A [구글 계정 연결] 의 첫 창은 ID 가 이미 있어도 뜨고, 지금 값이 채워져 있다 — 새 ID 를 넣으면 함께 보는 자리에 저장
B ID 꼴이 틀리면('….apps.googleusercontent.com' 이 아님) [연결] 꺼짐·경고 · 맞으면 켜짐
C 같은 ID·빈 비밀 칸 = 저장된 비밀 그대로 · [취소] = 아무것도 저장하지 않음
D 연결 실패 알림에 '다시 누르면 고칠 수 있음' · 실패 뒤 다시 누르면 그 (틀린) 값이 채워진 창 → 고쳐 연결
E 안내 글 — 켤 API 이름(Google Drive API)·범위 drive.appdata·콘솔 주소·명함 몰라도 · 환경설정·연결 창 [안내 보기] 가 그 글 창
F 명함 [도움말] 은 같은 콘솔 단계 조각을 쓴다(테스트 사용자 단계 글이 두 안내에 같게) · 명함 창 제목·PDF 이름 그대로
가짜 클라이언트 ID 만, 시험 설정 폴더, 네트워크·브라우저 없음. 수정 전 코드: 실패(A·B·D·E).
"""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_gconnect_85")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton, QLineEdit
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 구글 연결 85", echo=False)
TMP = Path(tempfile.mkdtemp(prefix="gconn85_"))
from viewer import settings_store
settings_store._DIR_OVERRIDE = str(TMP)
WARN = []
QMessageBox.warning = staticmethod(lambda *a, **k: (WARN.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Ok)[1])
fails = []
ID1 = "111-fakeone.apps.googleusercontent.com"
ID2 = "222-faketwo.apps.googleusercontent.com"
_ORIG_CD = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(t=0.2):
    e = time.monotonic() + t
    while time.monotonic() < e:
        app.processEvents()
        time.sleep(0.01)


def on_dialog(fn):
    """다음에 만드는 노트 클라이언트 창에 fn(창) — 모달 exec 대신(modal_guard 가 실제 모달을 막는다)."""
    from viewer.notes import sync_sched as _ss
    base = _ORIG_CD[0]

    class _CD(base):
        def __init__(self, parent):
            super().__init__(parent)
            dlg = self.dlg

            def _exec():
                SEEN.append(dlg)
                fn(dlg)
                _ss.ClientDialog = base
                return dlg.result()
            dlg.exec = _exec
    _ss.ClientDialog = _CD


def fill_and(w, cid=None, sec=None, press="ok"):
    ed_id = w.findChild(QLineEdit, "note_client_id")
    ed_sec = w.findChild(QLineEdit, "note_client_secret")
    STATE.append((ed_id.text() if ed_id else None, w.findChild(QPushButton, "note_client_ok")))
    if cid is not None and ed_id is not None:
        ed_id.setText(cid)
    if sec is not None and ed_sec is not None:
        ed_sec.setText(sec)
    pump(0.05)
    if press == "ok":
        b = w.findChild(QPushButton, "note_client_ok")
        if b is not None and b.isEnabled():
            b.click()
        else:
            w.reject()
    else:
        w.reject()


rc = 1
try:
    from viewer import gauth
    from viewer.notes import sync_sched, sync
    _ORIG_CD.append(sync_sched.ClientDialog)
    gauth.set_shared_client(ID1, "sec-one")
    chk(gauth.shared_client() == (ID1, "sec-one") or gauth.shared_client()[0] == ID1, "준비: 가짜 ID1 저장", str(gauth.shared_client()))
    old_sec = gauth.shared_client()[1]

    # ── A ──
    SEEN, STATE = [], []
    on_dialog(lambda w: fill_and(w, cid=ID2, sec="sec-two"))
    r = sync_sched.ask_client(None)
    chk(len(SEEN) == 1 and STATE and STATE[0][0] == ID1, "A1 ID 가 있어도 창이 뜨고 지금 값이 채워짐", str((len(SEEN), STATE[:1])))
    chk(r is True and gauth.shared_client()[0] == ID2, "A2 새 ID 를 넣으면 함께 보는 자리에 저장(명함과 같은 자리)", str(gauth.shared_client()[0]))

    # ── B ──
    c = sync_sched.ClientDialog(None)
    c.ed_id.setText("abc-wrong-id"); pump(0.05)
    chk(not c.btn_ok.isEnabled() and not c.warn.isHidden(), "B1 꼴이 틀린 ID 는 [연결] 꺼짐·경고")
    c.ed_id.setText(ID1); pump(0.05)
    chk(c.btn_ok.isEnabled() and c.warn.isHidden(), "B2 맞는 꼴이면 [연결] 켜짐·경고 없음")
    c.dlg.deleteLater()

    # ── C ──
    cur_id, cur_sec = gauth.shared_client()
    c = sync_sched.ClientDialog(None)
    chk(c.values() == (cur_id, cur_sec) and "비우면 그대로" in c.ed_sec.placeholderText(), "C1 같은 ID·빈 비밀 칸 = 저장된 비밀 그대로",
        str((c.values()[0], bool(c.values()[1]), c.ed_sec.placeholderText())))
    c.ed_id.setText(ID1)
    chk(c.values() == (ID1, ""), "C2 ID 를 바꾸고 비밀 칸이 비면 옛 비밀을 쓰지 않음")
    c.dlg.deleteLater()
    SEEN, STATE = [], []
    on_dialog(lambda w: fill_and(w, cid=ID1, press="cancel"))
    r = sync_sched.ask_client(None)
    chk(r is False and gauth.shared_client()[0] == ID2, "C3 [취소] 는 아무것도 저장하지 않음")

    # ── D ──
    import viewer.widgets.progress_dialog as pdm
    _PD, _auth = pdm.ProgressDialog, sync.auth
    TRIED = []

    class _A:
        def login(self, cid, sec, scopes, **k):
            TRIED.append(cid)
            if cid == "333-bad.apps.googleusercontent.com":
                raise gauth.AuthError("invalid_client")
            return "fake@example.invalid"
    sync.auth = lambda: _A()
    try:
        WARN.clear(); SEEN, STATE = [], []
        on_dialog(lambda w: fill_and(w, cid="333-bad.apps.googleusercontent.com"))
        em = sync_sched.connect_account(None)
        chk(em == "" and WARN and "다시 누르면" in WARN[-1] and "클라이언트 ID" in WARN[-1], "D1 실패 알림에 '다시 누르면 고칠 수 있음'", str(WARN[-1:]))
        SEEN, STATE = [], []
        on_dialog(lambda w: fill_and(w, cid=ID1, sec="sec-one"))
        em = sync_sched.connect_account(None)
        chk(STATE and STATE[0][0] == "333-bad.apps.googleusercontent.com", "D2 실패 뒤 다시 누르면 그 값이 채워진 창(고칠 수 있음)", str(STATE[:1]))
        chk(em == "fake@example.invalid" and TRIED[-1] == ID1 and gauth.shared_client()[0] == ID1, "D3 새 ID 로 연결을 시도", str((em, TRIED)))
    finally:
        sync.auth = _auth

    # ── E ──
    from viewer.widgets import google_help as GH
    txt = GH.note_help_text()
    chk(all(s in txt for s in ("Google Drive API", "drive.appdata", "console.cloud.google.com/apis/library/drive.googleapis.com",
                                "데스크톱 앱", "테스트 사용자", "명함 구글 싱크를 쓰지 않아도")),
        "E1 안내 글 — 켤 API·범위·콘솔 주소·데스크톱 앱·테스트 사용자·명함 몰라도")
    c = sync_sched.ClientDialog(None)
    c.btn_help.click(); pump(0.2)
    hd = sync_sched._HELP[0] if sync_sched._HELP else None
    chk(hd is not None and hd.isVisible() and "Google Drive API" in hd.browser.toPlainText(), "E2 연결 창 [안내 보기] = 안내 글 창")
    c.dlg.deleteLater()
    if hd is not None:
        hd.close()
    from viewer.widgets.settings_dialog import SettingsDialog
    sd = SettingsDialog({"notes": {"on": True}}, None)      # 261211-94: 노트 단추는 PolyNote 묶음을 켜야 쓸 수 있다
    b = sd.findChild(QPushButton, "btn_notes_help")
    chk(b is not None, "E3 환경설정 노트 동기화 줄에 [안내 보기]")
    if b is not None:
        b.click(); pump(0.2)
        hd2 = sync_sched._HELP[0] if sync_sched._HELP else None
        chk(hd2 is not None and hd2.isVisible() and "drive.appdata" in hd2.browser.toPlainText(), "E4 환경설정 [안내 보기] 도 그 글 창")
        hd2.close()
    sd.deleteLater()

    # ── F ──
    from viewer.widgets.bizcard_settings_dialog import GsyncHelpDialog, gsync_help_text
    from viewer.i18n import tr
    biz = gsync_help_text()
    step4 = tr(GH.STEP_TESTUSER)
    chk(step4 in biz and step4 in txt and "People API" in biz, "F1 명함 [도움말] 도 같은 콘솔 단계 조각(테스트 사용자 단계가 두 글에 같게)")
    chk(GsyncHelpDialog.TITLE == "구글 주소록 — 도움말" and GsyncHelpDialog.PDF_NAME == "PolyCardex_google_help.pdf"
        and "PolyCardex" in GsyncHelpDialog.html(), "F2 명함 창 제목·PDF 이름·본문 그대로")
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
