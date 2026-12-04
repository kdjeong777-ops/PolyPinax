# -*- coding: utf-8 -*-
"""261204-51(디자인 SOT §4.2·§4.5): 단어장 그림 = 사전(덮은 책 + 오른쪽 색인 탭 셋, `vocab`), 도움말 '사용법' 은 펼친 책 `book` 그대로.

사용자 지시(2026-12-04): '단어장 아이콘이 직관적이지 않아 다른 아이콘을 제안해'. 결정: 시안 '다 사전(색인 탭)'.

A 실제 MainWindow — 도구 탭 단어장·보기 탭 단어장(모음에도 같은 액션)·오른쪽 '단어장' 탭 그림 = vocab, 사용법 = book
B vocab 그림: 오른쪽 끝(색인 탭 자리)에 잉크가 띄엄띄엄 셋 · book·translate 와 다르다 · 다른 라인 그림과 모두 다르다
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
QCoreApplication.setApplicationName("polypdf_vocab_icon_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "단어장 그림", echo=False)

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
chk("vocab" in I._DRAW and "book" in I._DRAW, "B1 그림 표에 vocab 이 있고 book(사용법)도 남는다")
v = img(I.themed_icon("vocab", False, 32, dpr=1.0))
col = [ink(v, 27, y, 30, y + 1) for y in range(32)]                 # 책 테두리(x≈24) 바깥 탭 띠(x 27~29) 줄마다 잉크
runs, on = 0, False
for n in col:
    if n > 0 and not on:
        runs += 1
    on = n > 0
chk(runs == 3, "B2 오른쪽 끝에 색인 탭 셋(띄엄띄엄 잉크 세 덩이)", str(col))
chk(v != img(I.themed_icon("book", False, 32, dpr=1.0)) and v != img(I.color_icon("translate", False, 32, dpr=1.0)),
    "B3 펼친 책 book·번역 translate 와 다르다")
same = [n for n in I._DRAW if n != "vocab" and img(I.themed_icon(n, False, 32, dpr=1.0)) == v]
chk(not same, "B4 다른 라인 그림과 다르다", str(same))

# ---- A ----
fx.autotag_off()
from viewer.app import MainWindow
from viewer.widgets.icons import FAV_ICON_PX
mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
tools = {n: a for a, n, _c in getattr(mw, "_tools_icon_acts", ())}
chk("vocab" in tools and "book" not in tools, "A1 도구 탭 단어장 그림 이름 = vocab", str(list(tools)))
want = img(I.themed_icon("vocab", False, FAV_ICON_PX, dpr=2.0), 26)
if "vocab" in tools:
    chk(img(tools["vocab"].icon(), 26) == want, "A2 도구 탭 단어장 단추 그림 화소 = vocab")
chk(mw._tab_icon_cmds.get("view.study") == ("vocab", False), "A3 보기 탭 단어장 = vocab", str(mw._tab_icon_cmds.get("view.study")))
a = mw._cmds.get("view.study")
chk(a is not None and img(a.icon(), 26) == want, "A4 보기 탭 단어장 단추 그림 화소 = vocab")
st = mw.search_tabs
k = st.indexOf(mw.study_panel)
chk(k >= 0 and img(st.tabIcon(k), 16) == img(I.themed_icon("vocab", dpr=2.0), 16), "A5 오른쪽 '단어장' 탭 그림 = vocab", str(k))
chk(mw._tab_icon_cmds.get("help.usage") == ("book", False), "A6 도움말 사용법은 펼친 책 book 그대로", str(mw._tab_icon_cmds.get("help.usage")))

# ---- C ----
mw.apply_theme("dark"); app.processEvents()
im = img(a.icon(), 26)
cs = [im.pixelColor(x, y) for y in range(im.height()) for x in range(im.width()) if im.pixelColor(x, y).alpha() > 160]
lt = sum(c.lightness() for c in cs) / len(cs) if cs else -1
chk(lt > 180, "C1 다크로 바꾸면 밝게 다시 칠함", str(lt))
chk(img(st.tabIcon(k), 16) == img(I.themed_icon("vocab", dark=True, dpr=2.0), 16), "C2 오른쪽 탭도 다크 그림")
mw.apply_theme("light"); app.processEvents()

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
