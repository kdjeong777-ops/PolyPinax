# -*- coding: utf-8 -*-
"""261205-71(발표 SOT §6.5 '메인 계산·보관'): 우측 패널 현재 줄 링크 밑줄이 옮긴 뒤 화면에 남아 쌓이지 않는다.
사용자 보고 "이전 이후 페이지(좌우 이동키), 위 아래 이동(상하 이동키)를 하다보면, 기존 줄이 사라지지 않고 남아서 … 줄이 더 생기는 경우".

실제 키(↑↓·←→·PageUp/Down)로 줄·반쪽·쪽을 옮기며, 화면 버퍼(실제로 화면에 남은 그림 — `QScreen.grabWindow`)의
파랑 밑줄 수가 새로 그린 그림(`grab`)의 수와 같은지 매번 본다. 핀 고정 + 상하 2분할, 흰색·검은색 바탕 둘 다.
수정 전 코드로 실패: 반쪽이 바뀐 다음 이동부터 옛 밑줄이 남았다(옛 변환으로 계산한 자리만 지움)."""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261206stale")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PyQt6.QtCore import QStandardPaths, QTimer, Qt, QRect
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "발표 밑줄 남음", echo=False)
import fitz

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin(s):
    t = time.time()
    while time.time() - t < s:
        app.processEvents(); time.sleep(0.01)


root = tempfile.mkdtemp(prefix="pressidestale261206_")
pdf = os.path.join(root, "a.pdf")
d = fitz.open()
for i in range(3):
    pg = d.new_page(width=595, height=842)
    for k in range(28):
        pg.insert_text((60, 50 + k * 27), "P%dL%d some text line here" % (i, k), fontsize=12)
d.save(pdf); d.close()


def rows_of(path, page0):
    dd = fitz.open(path); pg = dd[int(page0)]
    rows = []
    for b in pg.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(s["text"] for s in ln["spans"]).strip()
            if t:
                rows.append({"text": t, "rect": tuple(ln["bbox"])})
    dd.close()
    return rows


def blue_marks(img, xmax):
    """파랑 밑줄 묶음 수(세로로 붙은 줄은 하나)."""
    ys = set()
    for y in range(img.height()):
        for x in range(0, xmax, 7):
            c = img.pixelColor(x, y)
            if c.blue() > 150 and c.blue() - c.red() > 80 and c.blue() - c.green() > 40:
                ys.add(y // 4)
                break
    groups, last = 0, -9
    for y in sorted(ys):
        if y - last > 1:
            groups += 1
        last = y
    return groups


from viewer.widgets.presentation import PresentationWindow
K = Qt.Key
KEYS = ([K.Key_Down] * 6 + [K.Key_Right, K.Key_Down, K.Key_Down, K.Key_Up, K.Key_Left, K.Key_Up, K.Key_Down]
        + [K.Key_Down] * 18 + [K.Key_Up] * 18 + [K.Key_PageDown, K.Key_Down, K.Key_PageUp, K.Key_Up])
try:
    for pc in ("default", "dark"):
        w = PresentationWindow(pdf, 0, None, side_panel=True, side_kind="text", side_pin=True, page_color=pc,
                               side_text_resolver=lambda path, pg, done: QTimer.singleShot(30, lambda: done(rows_of(path, pg), True)),
                               side_vocab_resolver=lambda a, b: None)
        w.resize(1920, 1080); w.show(); spin(0.5); w._render(); spin(0.5)
        chk(w._page_is_split() and w._side_reserve() > 0, "%s 준비 — 핀 고정·상하 2분할" % pc)
        scr = app.primaryScreen()
        bad, halves, marked = [], set(), 0
        for n, k in enumerate(KEYS):
            QTest.keyClick(w, k); spin(0.25)
            xmax = w.width() - w._side_reserve()
            a = blue_marks(scr.grabWindow(w.winId()).toImage(), xmax)
            b = blue_marks(w.grab(QRect(0, 0, xmax, w.height())).toImage(), xmax)
            halves.add(w._split_half)
            marked += 1 if b else 0
            if a != b:
                bad.append((n, k.name, "화면 %d · 새로 %d" % (a, b)))
        chk(halves == {0, 1} and marked > 20, "%s 준비 — 두 반쪽을 오가며 밑줄을 그림" % pc, (halves, marked))
        chk(not bad, "%s 옮길 때마다 화면에 남은 밑줄 = 새로 그린 밑줄(옛 밑줄이 남지 않음)" % pc, bad[:6])
        w.close(); spin(0.2)
finally:
    import shutil
    shutil.rmtree(root, ignore_errors=True)

print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7.2 #26 — Qt 소멸 단계 충돌을 피한다
