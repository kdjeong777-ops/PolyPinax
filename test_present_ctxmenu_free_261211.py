# -*- coding: utf-8 -*-
"""261211-33(전체 SOT 점검 — 메모리, 발표 SOT §3·§6.9): 발표 창 우클릭 메뉴는 닫히면 놓인다.

종전 `PresentationWindow.contextMenuEvent` 는 `QMenu(self)` 를 만들고 `exec` 뒤 지우지 않아, 한 발표 안에서 우클릭할 때마다
메뉴·숫자칸 둘·하위 메뉴 셋이 발표 창 자식으로 쌓였다(톱니 메뉴는 deleteLater 로 놓았다 — 같은 꼴로).
실제 발표 창·실제 우클릭 이벤트로 다섯 번 열고 닫은 뒤 창의 QMenu 자식 수가 처음과 같은지 본다. 수정 전 코드로 실패."""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtCore import QPoint, QTimer, QCoreApplication, QEvent
from PyQt6.QtGui import QContextMenuEvent
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer.widgets.presentation import PresentationWindow

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def flush_deletes():
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


tmp = Path(tempfile.mkdtemp(prefix="polypdf_ctxfree_"))
d = fitz.open()
for i in range(3):
    d.new_page(width=595, height=842).insert_text((60, 100), "page %d" % (i + 1), fontsize=30)
pdf = tmp / "p.pdf"
d.save(str(pdf)); d.close()

pw = PresentationWindow(str(pdf), 0, None)
pw.resize(1280, 720); pw.show()
spin(0.3)
flush_deletes()
n0 = len(pw.findChildren(QMenu))


def close_popup():
    m = QApplication.activePopupWidget()
    if m is not None:
        m.close()


opened = 0
for _ in range(5):
    QTimer.singleShot(150, close_popup)
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(640, 360), pw.mapToGlobal(QPoint(640, 360)))
    pw.contextMenuEvent(ev)
    opened += 1
    spin(0.05)
flush_deletes()
n1 = len(pw.findChildren(QMenu))
chk(opened == 5, "전제: 우클릭 메뉴를 다섯 번 열고 닫음")
chk(n1 == n0, "우클릭 메뉴 다섯 번 뒤 창의 QMenu 자식 수가 그대로(쌓이지 않음)", (n0, n1))

pw.close()
spin(0.2)
print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)          # 검사 작성 SOT §14.7.2-26
