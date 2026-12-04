# -*- coding: utf-8 -*-
"""261204-44(디자인 SOT §4.2·§4.5): 건설기준 그림 = 원근 도로 + 끊긴 차선(`road`), 종전 `building`(건물)은 없앰.

사용자 지시(2026-12-04): '건설기준 아이콘을 도로나 빌딩으로 만들어서 제안해'. 결정: 시안 '가 원근 도로 + 차선'.

A 실제 보기 탭 '건설기준' 단추 그림 = road, 즐겨찾기 관리 창의 건설기준 항목 그림 이름 = road
B road 그림: 양쪽 도로 끝이 아래 두 귀퉁이까지 닿고(건물 그림은 가운데 상자), 가운데 세로 차선이 있다 · 다른 라인 그림과 모두 다르다
C 다크로 바꾸면 밝게 다시 칠한다
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_kcsc_road_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "건설기준 그림", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


from viewer.widgets import icons as I


def img(icon, px=32):
    return icon.pixmap(px, px).toImage()


def ink(im, x0, y0, x1, y1):
    return sum(1 for y in range(y0, y1) for x in range(x0, x1) if im.pixelColor(x, y).alpha() > 120)


# ---- B ----
chk("road" in I._DRAW and "building" not in I._DRAW, "B1 그림 표에 road 가 있고 building 은 없다")
r = img(I.themed_icon("road", False, 32, dpr=1.0))
chk(ink(r, 0, 26, 6, 32) > 3 and ink(r, 26, 26, 32, 32) > 3, "B2 도로 양쪽 끝이 아래 두 귀퉁이에 닿는다",
    "%d %d" % (ink(r, 0, 26, 6, 32), ink(r, 26, 26, 32, 32)))
chk(ink(r, 14, 4, 18, 30) > 15 and ink(r, 14, 10, 18, 11) == 0, "B3 가운데 끊긴 세로 차선", "%d %d" % (ink(r, 14, 4, 18, 30), ink(r, 14, 10, 18, 11)))
others = [n for n in I._DRAW if n != "road"]
same = [n for n in others if img(I.themed_icon(n, False, 32, dpr=1.0)) == r]
chk(not same, "B4 다른 라인 그림과 다르다", str(same))

# ---- A ----
fx.autotag_off()
from viewer.app import MainWindow
from viewer.widgets.icons import FAV_ICON_PX
mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
a = mw._cmds.get("view.kcsc")
chk(a is not None and mw._tab_icon_cmds.get("view.kcsc") == ("road", False), "A1 보기 탭 건설기준 = road", str(mw._tab_icon_cmds.get("view.kcsc")))
if a is not None:
    chk(img(a.icon(), 26) == img(I.themed_icon("road", False, FAV_ICON_PX, dpr=2.0), 26), "A2 단추 그림 화소 = road")
from viewer.widgets import favorites_dialog as FD
chk(FD.KIND_ICON.get("kcsc") == "road", "A3 즐겨찾기 관리 건설기준 항목 그림 = road", str(FD.KIND_ICON.get("kcsc")))

# ---- C ----
mw.apply_theme("dark"); app.processEvents()
im = img(a.icon(), 26)
cs = [im.pixelColor(x, y) for y in range(im.height()) for x in range(im.width()) if im.pixelColor(x, y).alpha() > 160]
lt = sum(c.lightness() for c in cs) / len(cs) if cs else -1
chk(lt > 180, "C1 다크로 바꾸면 밝게 다시 칠함", str(lt))
mw.apply_theme("light"); app.processEvents()

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
