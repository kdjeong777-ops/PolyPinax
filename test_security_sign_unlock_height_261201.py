# -*- coding: utf-8 -*-
"""261201-11: 전자서명 '본인 확인' 창(`SignUnlockDialog`) — 안내 글이 줄 수만큼 높이를 받는다(디자인 SOT §2.15, 보안 SOT §3.3 0).

종전 `resize(440, 0)` 만 해 최상위 창이 줄바꿈 높이(heightForWidth)를 받지 못해, 두 줄 안내가 한 줄 높이(22px, 필요 48px)로
위아래가 잘렸다(`scripts/ui_check.py` sign_unlock). ko·en, Hello 단추 있음·없음, 폭 440·좁은 폭에서 실제로 띄워 잰다(실제 글꼴).

A. 안내 라벨 높이 ≥ 그 폭에서 필요한 높이(heightForWidth)
B. 라벨이 아래 위젯(단추·비밀번호 칸)과 겹치지 않는다
C. 폭을 줄이면(줄 수가 늘면) 창이 다시 키운다
D. 서명 확정 창(SignDialog)도 같은 맞춤을 쓴다(_FitHeightMixin)
"""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ.pop("POLYPDF_LANG", None)
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QLabel, QWidget
from PyQt6.QtGui import QFont

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_sign_unlock_h_%d" % os.getpid())
app.setFont(QFont("Malgun Gothic", 9))
from viewer import i18n
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(sec=0.3):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def wrapped(dlg):
    return [w for w in dlg.findChildren(QLabel) if w.wordWrap() and w.isVisible() and w.text()]


def check(dlg, tag):
    labs = wrapped(dlg)
    chk(bool(labs), "%s 줄바꿈 안내 라벨이 있다" % tag)
    for lab in labs:
        need = lab.heightForWidth(lab.width())
        chk(lab.height() >= need, "%s A 안내 라벨이 줄 수만큼 높이를 받는다" % tag, "h=%d need=%d w=%d" % (lab.height(), need, lab.width()))
        r = lab.geometry()
        for w in dlg.findChildren(QWidget):
            if w is lab or not w.isVisible() or w.parentWidget() is not lab.parentWidget() or w.isAncestorOf(lab):
                continue
            if w.inherits("QLabel") and not w.text():
                continue
            g = w.geometry()
            if g.top() >= r.top() and g.intersects(r):
                chk(False, "%s B 안내 라벨이 아래 위젯과 겹치지 않는다" % tag, "%s %s %s" % (w.metaObject().className(), g, r))
                break


try:
    import viewer.widgets.sign_dialogs as sd
    for code in ("ko", "en"):
        i18n.install(None, code)
        for hello in (True, False):
            tag = "%s hello=%s" % (code, hello)
            dlg = sd.SignUnlockDialog(None, hello_ok=hello, hello_name="Test User" if hello else "", n_ids=3)
            dlg.show(); pump(0.4)
            check(dlg, tag)
            # C — 좁히면(줄 수가 늘면) 다시 키운다
            dlg.resize(300, dlg.height()); pump(0.4)
            check(dlg, tag + " 폭 300")
            dlg.close(); dlg.deleteLater(); pump(0.1)
    i18n.install(None, "ko")
    chk(issubclass(sd.SignDialog, sd._FitHeightMixin) and issubclass(sd.SignUnlockDialog, sd._FitHeightMixin),
        "D 서명 확정·본인 확인 창이 같은 높이 맞춤(_FitHeightMixin)")
except Exception as e:
    import traceback; traceback.print_exc()
    fails.append("예외 %r" % e)

print("=== %s ===" % ("ALL PASS" if not fails else "FAIL %d" % len(fails)))
for f in fails:
    print("  ", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
