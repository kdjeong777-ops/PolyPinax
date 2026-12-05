# -*- coding: utf-8 -*-
"""명함 환경설정 '구글 주소록' — 도움말 창·드라이브 폴더 들여쓰기·콘솔 API 안내 (261205-20, 구글 싱크 SOT §5.29·명함 SOT §5.34).
가짜 값·임시 명함 DB·시험 프로필만(명함 SOT §2.1), 네트워크·실제 브라우저 없음.

사용자 원문: "도움말 하단에 pdf저장 및 pdf리더로 열기를 추가해 · 좀더 세부 설명을 추가해 · 구글 클라우드 콘솔을 누르면 웹페이지에서 열수 있도록 해 ·
설정에서 '드라이버 폴더'를 좀더 안쪽으로 배치하여 윗항목 관련임을 알 수 있도록 해 · … 구글 콘솔에서도 관련 항목을 '사용'으로 추가했는지 확인하도록 안내해"

A [도움말] = 글 창(정보 상자 아님) — 콘솔 주소가 눌리는 링크(외부 브라우저)·API 를 콘솔에서 [사용] 해야 한다는 글·'안 될 때' 절
B [PDF 로 저장] — PDF 가 생기고 그 안에 글 · [PDF 리더로 열기] — 임시 PDF 를 기본 프로그램으로(openUrl)
C '드라이브 폴더:' 줄은 드라이브 체크보다 안쪽 · 체크를 끄면 칸도 꺼짐
D Gmail '권한 없음'·'Gmail API 꺼짐' 글과 싱크 실패 글(accessNotConfigured)에 콘솔 [사용] 확인 안내·눌리는 링크
수정 전 코드: 정보 상자·링크·PDF 단추·들여쓰기·안내가 없어 실패.
"""
import os, sys, tempfile, time, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")   # 오프스크린도 글꼴을 읽어 PDF 글자를 꺼낼 수 있게(test_i18n_help_pdf_261204 와 같게)
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton, QFileDialog, QTextBrowser, QDialog
from PyQt6.QtGui import QDesktopServices

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_gsync_help_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="gsync_help_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
(TMP / "local").mkdir()
INFO = []
QMessageBox.information = staticmethod(lambda *a, **k: (INFO.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Ok)[1])
QMessageBox.warning = QMessageBox.information
OPENED = []
QDesktopServices.openUrl = staticmethod(lambda u: (OPENED.append(u), True)[1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=lambda: False, timeout=5.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


from viewer.bizcard import store as S
from viewer.widgets.bizcard_settings_dialog import BizcardSettingsDialog
st = S.BizcardStore(TMP / "local" / "bizcard.db", ui=True)
sd = BizcardSettingsDialog(None, host=None, store=st)
sd.resize(700, 900)
sd.show()
pump(timeout=0.3)

# ════════ A 도움말 창 ════════
print("=== A 도움말 창 ===")
helps = [b for b in sd.findChildren(QPushButton) if b.text() == "도움말"]
chk(len(helps) == 1, "A (준비) 구글 주소록 [도움말] 단추", str(len(helps)))
before = set(QApplication.topLevelWidgets())
if helps:
    helps[0].click()
pump(timeout=0.3)
chk(not INFO, "A [도움말] 은 정보 상자가 아님", str(INFO[:1])[:80])
new = [w for w in QApplication.topLevelWidgets() if w not in before and isinstance(w, QDialog) and w.isVisible()]
hd = new[0] if new else None
chk(hd is not None, "A [도움말] 이 글 창을 띄움")
br = hd.findChild(QTextBrowser) if hd else None
html = br.toHtml() if br else ""
plain = br.toPlainText() if br else ""
chk(br is not None and br.openExternalLinks(), "A 링크는 외부 브라우저로")
chk('href="https://console.cloud.google.com' in html, "A 콘솔 주소가 눌리는 링크", html[:0])
chk("apis/library/gmail.googleapis.com" in html and "apis/library/drive.googleapis.com" in html and "apis/library/people.googleapis.com" in html,
    "A API 라이브러리 바로가기(People·Drive·Gmail)")
chk("Gmail API" in plain and "[사용]" in plain and "만으로는" in plain, "A API 는 콘솔에서 [사용] 해야 한다(앱 체크·연결만으로는 안 됨)")
chk("안 될 때" in plain and "accessNotConfigured" in plain, "A '안 될 때' 절")

# ════════ B PDF ════════
print("=== B PDF 저장·리더로 열기 ===")
bt = {b.text(): b for b in (hd.findChildren(QPushButton) if hd else [])}
chk("PDF 로 저장" in bt and "PDF 리더로 열기" in bt, "B 아래 단추 [PDF 로 저장]·[PDF 리더로 열기]", str(list(bt)))
out = TMP / "도움말.pdf"
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(out), "PDF (*.pdf)"))
INFO.clear()
if "PDF 로 저장" in bt:
    bt["PDF 로 저장"].click()
pump(lambda: out.exists(), 10)
import fitz
txt = ""
if out.exists():
    with fitz.open(str(out)) as d:
        txt = "".join(p.get_text() for p in d)
chk(out.exists() and "Gmail API" in txt and "console.cloud.google.com" in txt, "B 저장한 PDF 에 도움말 글", str((out.exists(), len(txt), INFO[-1:], txt[:200])))
OPENED.clear()
if "PDF 리더로 열기" in bt:
    bt["PDF 리더로 열기"].click()
pump(lambda: OPENED, 10)
f = OPENED[0].toLocalFile() if OPENED else ""
chk(f.lower().endswith(".pdf") and os.path.exists(f) and os.path.getsize(f) > 1000, "B 임시 PDF 를 기본 PDF 프로그램으로 엶", f)
if hd:
    hd.close()

# ════════ C 드라이브 폴더 들여쓰기 ════════
print("=== C 드라이브 폴더 ===")
x_chk = sd.chk_gdrive.mapTo(sd, QPoint(0, 0)).x()
lab = [w for w in sd.findChildren(type(sd.lbl_gsync)) if w.text() == "드라이브 폴더:"]
x_lab = lab[0].mapTo(sd, QPoint(0, 0)).x() if lab else -1
chk(lab and x_lab >= x_chk + 15, "C '드라이브 폴더:' 가 드라이브 체크보다 안쪽", str((x_chk, x_lab)))
sd.chk_gdrive.setChecked(True)
pump(timeout=0.1)
on = sd.ed_gfolder.isEnabled()
sd.chk_gdrive.setChecked(False)
pump(timeout=0.1)
chk(on and not sd.ed_gfolder.isEnabled(), "C 드라이브 체크를 끄면 폴더 칸도 꺼짐")
sd.close()

# ════════ D 콘솔 [사용] 안내 ════════
print("=== D 콘솔 안내 ===")
from viewer.widgets import bizcard_mail_dialog as MD
for why in ("perm", "api_off"):
    t = MD._why_text(why, "HTTP 403 · x")
    chk("Gmail API" in t and "콘솔" in t, "D 보내기 '%s' 글 — 콘솔에서 Gmail API [사용] 확인" % why, t)
from viewer.bizcard import people as P
P.fav_init(st, "즐겨찾기")
md = MD.MailDialog(None, st, [], "me@example.com", False)
md._done({"error": "perm", "detail": "HTTP 403 · insufficientPermissions"})
chk(md.lbl_status.openExternalLinks() and 'href="https://console.cloud.google.com' in md.lbl_status.text(), "D 보내기 창 글의 콘솔 주소가 눌리는 링크",
    md.lbl_status.text()[:120])
md.close()
from viewer.widgets.bizcard_gsync_dialog import fail_text
ft = fail_text({"done": 0, "failed": 2, "reasons": {"auth": 2}, "details": {"HTTP 403 · accessNotConfigured": 2}})
chk("콘솔" in ft and "[사용]" in ft, "D 싱크 실패 글(accessNotConfigured) — 콘솔에서 API [사용] 확인", ft)
ft2 = fail_text({"done": 0, "failed": 1, "reasons": {"net": 1}, "details": {"HTTP 0": 1}})
chk("콘솔" not in ft2, "D 다른 까닭엔 콘솔 안내 없음")
st.close()
print("FAILURES: %d" % len(fails))
for x in fails:
    print("  -", x)
sys.stdout.flush()
os._exit(1 if fails else 0)
