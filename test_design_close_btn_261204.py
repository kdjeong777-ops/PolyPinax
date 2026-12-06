# -*- coding: utf-8 -*-
"""261204-45(디자인 SOT §2.5·§2.7): 다크 테마 닫기(✕) 단추 — 바탕 투명·흰 ✕, 테두리 없음, 높이는 옆 [전체화면] 과 같게.

사용자 지시(2026-12-04) '다크모드에서 닫기버튼의 바탕이 하얀게 이상해. 흰색 테두리와 흰색 x로 바꿔',
후속 '닫기 버튼이 뭔가 이상해. 바깥 테두리를 없애.'(흰 테두리 결정을 바꿈 — 옆 단추보다 크고 흰 사각형이 떴다).
실제 세 창(법령·건설기준·특허 — 빈 키라 인터넷을 부르지 않는다)을 실제 테마 함수(`theme.apply_app`)로 바꿔 가며
단추를 그림으로 떠서 본다.
A 다크: 단추 안쪽 빈 자리가 어둡다(흰 바탕 아님) · 위 테두리 줄이 밝지 않다(테두리 없음) · ✕ 가 흰 픽셀 · 빨간 픽셀 없음
  · 높이가 옆 [전체화면] 과 같다
B 라이트로 바꾸면(테마 바뀜만으로 다시 칠함): 안쪽 밝은 박스 · 빨간 ✕ — 종전 꼴(옆 단추처럼 옅은 회색 테) · 높이 같음
C 다시 다크로 바꾸면 다시 A
"""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_close_btn_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "닫기 단추", echo=False)   # 검사 작성 SOT §14.7.2 의 6

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(ms=0):
    t0 = time.perf_counter()
    while True:
        app.processEvents()
        if (time.perf_counter() - t0) * 1000 >= ms:
            break
        time.sleep(0.005)


def look(btn):
    """(안쪽 빈 자리 색, 테두리 줄 가장 밝은 값, 흰 픽셀 수, 빨간 픽셀 수). 창에서 단추 자리를 떠 줄 바탕까지 보이게."""
    from PyQt6.QtCore import QRect, QPoint
    host = btn.window()
    img = host.grab(QRect(btn.mapTo(host, QPoint(0, 0)), btn.size())).toImage()
    w, h = img.width(), img.height()
    dpr = img.devicePixelRatio() or 1.0
    m = int(round(4 * dpr))
    inner = QColor(img.pixel(m, h // 2))                    # 왼쪽 안쪽 — ✕ 와 떨어진 빈 자리
    top = max((QColor(img.pixel(x, int(round(1 * dpr)) - 1 if dpr > 1 else 0)).lightness()
               for x in range(w // 3, 2 * w // 3)), default=0)
    white = red = 0
    for y in range(h // 4, 3 * h // 4):
        for x in range(w // 4, 3 * w // 4):
            c = QColor(img.pixel(x, y))
            if c.red() > 247 and c.green() > 247 and c.blue() > 247:     # 종전 연회색 바탕 #f2f2f2(242) 는 세지 않는다
                white += 1
            if c.red() > 170 and c.green() < 100 and c.blue() < 100:
                red += 1
    return inner, top, white, red


from viewer import theme
from viewer.widgets.law_search_dialog import LawSearchPanel
from viewer.widgets.kcsc_search_dialog import KcscSearchPanel
from viewer.widgets.kipo_search_dialog import KipoSearchPanel

theme.apply_app("dark")
panels = {"법령": LawSearchPanel(""), "건설기준": KcscSearchPanel(""), "특허": KipoSearchPanel("")}
for p in panels.values():
    p.resize(700, 500); p.show()
pump(100)


def check_dark(tag):
    for name, p in panels.items():
        inner, top, white, red = look(p.btn_close)
        chk(inner.lightness() < 110, "%s %s 다크 단추 안쪽이 어둡다(흰 바탕 아님)" % (tag, name), str(inner.getRgb()))
        chk(top < 110, "%s %s 다크 테두리 없음(위 줄이 밝지 않다)" % (tag, name), str(top))
        chk(p.btn_close.height() == p.btn_full.height(), "%s %s 다크 높이 = [전체화면]" % (tag, name),
            str((p.btn_close.height(), p.btn_full.height())))
        chk(white >= 6, "%s %s 다크 ✕ 가 흰색" % (tag, name), str(white))
        chk(red == 0, "%s %s 다크 빨간 ✕ 없음" % (tag, name), str(red))


check_dark("A")

theme.apply_app("light"); pump(100)
for name, p in panels.items():
    inner, top, white, red = look(p.btn_close)
    chk(inner.lightness() > 200, "B %s 라이트 단추 안쪽 밝은 박스" % name, str(inner.getRgb()))
    chk(red >= 6, "B %s 라이트 ✕ 빨강(종전 꼴)" % name, str(red))
    chk(p.btn_close.height() == p.btn_full.height(), "B %s 라이트 높이 = [전체화면]" % name,
        str((p.btn_close.height(), p.btn_full.height())))

theme.apply_app("dark"); pump(100)
check_dark("C")

for p in panels.values():
    p.close()
pump(50)
print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
