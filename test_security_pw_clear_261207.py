# -*- coding: utf-8 -*-
"""261207-11(점검 261207-9 F8·U2) — 암호 칸은 확인·취소 어느 길로 끝나도 비운다 (문서 보안 SOT §6.4).

종전에는 확인 길에서만 비워, 취소하면 입력한 암호가 창이 지워질 때까지 칸에 남았다(암호화 창은 기억에서 미리 채운 암호).
실제 함수를 부르고 창 띄우기(`run_modal`·`exec`)만 가짜로 바꿔 칸에 암호를 넣은 뒤 취소한다 — 창은 지우지 않아 칸을 볼 수 있다.
A `_ask_password` 취소·확인(확인은 값을 돌려주고 칸은 빔)
B 디지털 ID 만들기 `DigitalIdDialog._create` 취소
C 공동인증서 `DigitalIdDialog._import_npki` 취소
D PDF 열기 암호 창 `MainView._prompt_pdf_password` 취소
E 암호화 창 `MainWindow.action_encrypt_pdf` 취소(실제 MainWindow·열린 PDF)
수정 전 코드로 A(취소)·B·C·D·E 실패.
"""
import os, sys, time, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QDialog, QLineEdit, QWidget

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pw_clear_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "암호 칸 비우기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
fails = []
SECRET = "s3cret-PW-261207"


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def pw_edits(dlg):
    return [e for e in dlg.findChildren(QLineEdit) if e.echoMode() == QLineEdit.EchoMode.Password]


class Fake:
    """창 띄우기 대신 — 암호 칸에 SECRET 을 넣고 code 로 끝낸다. 창은 지우지 않는다(칸을 나중에 보려고)."""
    def __init__(self, code):
        self.code, self.seen = code, []

    def __call__(self, dlg, *a, **k):
        eds = pw_edits(dlg)
        for e in eds:
            e.setText(SECRET)
        self.seen += eds
        return self.code

    def left(self):
        return [e.text() for e in self.seen if e.text()]


REJ, ACC = QDialog.DialogCode.Rejected, QDialog.DialogCode.Accepted
tmp = Path(tempfile.mkdtemp(prefix="polypdf_pwclear_"))
try:
    from viewer.widgets import sign_dialogs as SD
    real_rm = SD.run_modal
    # ── A ──
    host = QWidget()
    for code, name in ((REJ, "취소"), (ACC, "확인")):
        f = Fake(code); SD.run_modal = f
        got = SD._ask_password(host, "t", "x")
        chk(f.seen and not f.left(), "A _ask_password %s 뒤 칸이 비었다" % name, str(f.left()))
        if code == ACC:
            chk(got == SECRET, "A 확인이면 입력한 값을 돌려준다", repr(got))
    # ── B ──
    dd = SD.DigitalIdDialog(None, runner=lambda fn, label="": fn())
    f = Fake(REJ); SD.run_modal = f
    dd._create()
    chk(len(f.seen) >= 2 and not f.left(), "B 디지털 ID 만들기 창을 취소해도 두 암호 칸이 빈다", str((len(f.seen), f.left())))
    SD.run_modal = real_rm
    # ── C ──
    f = Fake(REJ)
    real_exec = SD.NpkiDialog.exec
    SD.NpkiDialog.exec = lambda self: f(self)
    real_dl = SD.NpkiDialog.deleteLater
    SD.NpkiDialog.deleteLater = lambda self: None     # 칸을 보려고 지우지 않는다(함정 #31 — 가짜 exec 는 deleteLater 도 막는다)
    try:
        dd._import_npki()
    finally:
        SD.NpkiDialog.exec, SD.NpkiDialog.deleteLater = real_exec, real_dl
    chk(f.seen and not f.left(), "C 공동인증서 창을 취소해도 칸이 빈다", str((len(f.seen), f.left())))
    dd.deleteLater()

    # ── D ──
    import fitz
    pdf = tmp / "A.pdf"
    d = fitz.open(); d.new_page(width=400, height=600).insert_text((40, 80), "page one"); d.save(str(pdf)); d.close()
    from viewer.widgets import main_view as MV
    real_mv = MV.run_modal
    f = Fake(REJ); MV.run_modal = f
    try:
        doc = fitz.open(str(pdf))
        MV.MainView._prompt_pdf_password(host, str(pdf), doc)
        doc.close()
    finally:
        MV.run_modal = real_mv
    chk(f.seen and not f.left(), "D PDF 열기 암호 창을 취소해도 칸이 빈다", str((len(f.seen), f.left())))

    # ── E ──
    fx.autotag_off()
    from viewer import app as APP
    mw = APP.MainWindow(); mw._skip_save_on_close = True
    fx.autotag_off(mw)
    mw.open_pdf(pdf); pump(0.5)
    fx.wait_main_open(mw)
    real_app = APP.run_modal
    f = Fake(REJ); APP.run_modal = f
    try:
        mw.action_encrypt_pdf()
    finally:
        APP.run_modal = real_app
    chk(len(f.seen) >= 2 and not f.left(), "E 암호화 창을 취소해도 두 암호 칸이 빈다", str((len(f.seen), f.left())))
    mw.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(str(tmp), ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
