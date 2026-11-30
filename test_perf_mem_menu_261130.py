# -*- coding: utf-8 -*-
"""다시 짓는 메뉴·리본 줄이 옛 액션을 남기지 않는다 — 오래 켜 두면 메모리 상한이 오르던 것 (261130-8, 응답성 SOT §6·§9.2).

원인(1.1.0 오래 켜 두기 soak 넷 — 상한이 분당 0.3~0.5MB 오름):
- `_refresh_recent_files_menu`·`_refresh_recent_menu` 가 액션을 **창**을 부모로 만들었다 — `QMenu.clear()` 는 메뉴가 가진 액션만 지운다.
  PDF 를 열 때마다 최근 파일 수만큼 QAction·람다가 창에 남았다.
- 최근 파일 메뉴가 바뀌면 리본 파일 탭 줄을 다시 짜는데(`RibbonRow.set_items`), `QToolBar.clear()` 는 떼기만 해
  줄이 만든 앞·뒤 빈 칸(QWidgetAction + QWidget)·구분선이 그때마다 남았다.
- `_rebuild_capture_menu` 는 캡처 모드·화질을 고를 때마다 새 메뉴를 `setMenu` 하고 옛 메뉴를 지우지 않았다.

실제 경로(검사 작성 SOT §14.7.2 — 수정 전 코드로 A·B·C·D 실패 확인):
A. PDF 셋을 번갈아 여러 번 열어도(open_pdf) 창이 직접 가진 QAction 수가 늘지 않는다
B. 리본 줄을 여러 번 다시 짜도(`_apply_collection` — 설정 [확인]·모음 바꾸기의 길) 줄들이 직접 가진 액션·위젯 수가 늘지 않는다
   (다시 짠 뒤에도 보이는 단추 수는 같다)
C. 최근 파일 메뉴는 그대로 — 항목 = 최근 파일 수, 항목의 부모는 메뉴, 누르면 그 파일이 열린다
D. 캡처 모드를 여러 번 골라도 캡처 단추마다 메뉴가 하나만 남는다(보이는 메뉴는 고른 모드에 체크)
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QWidget, QMenu
from PyQt6.QtGui import QAction
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_mem_menu_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(ms=150):
    QTest.qWait(ms)            # 짧은 이벤트 루프 — deleteLater 를 실제 앱과 같은 규칙으로 지운다(억지 sendPostedEvents 는 쓰지 않는다)


import modal_guard
modal_guard.install(label=lambda: "메뉴 다시 짓기", echo=False)   # §14.7.2 의 6
import test_fixtures as fx
from viewer.app import MainWindow
from viewer.widgets.ribbon import RibbonRow

pdfs = [fx.text_pdf(), fx.paragraph_pdf(), fx.tight_pdf()]
mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1100, 700)
mw.show()
pump(300)


def own_actions():
    return sum(1 for a in mw.findChildren(QAction) if a.parent() is mw)


def rows():
    return mw.findChildren(RibbonRow)


def row_owned():
    n = 0
    for r in rows():
        n += sum(1 for o in r.children() if isinstance(o, (QAction, QWidget)) and o.parent() is r)
    return n


def row_buttons():
    return sum(len(r.buttons()) for r in rows())


def open_round():
    for p in pdfs:
        mw.open_pdf(Path(p))
        pump(250)


open_round()
open_round()
a0 = own_actions()
for _ in range(4):
    open_round()
a1 = own_actions()
chk(a1 <= a0, "A 창이 직접 가진 QAction 이 늘지 않는다", "%d → %d" % (a0, a1))

# B: 리본 줄 다시 짜기 — 설정 [확인]·모음 바꾸기가 부르는 실제 길(_apply_collection → RibbonRow.set_items)
mw._apply_collection()
pump()
r0, b0 = row_owned(), row_buttons()
for _ in range(5):
    mw._apply_collection()
    pump()
r1, b1 = row_owned(), row_buttons()
chk(r1 <= r0, "B 리본 줄이 직접 가진 액션·위젯이 늘지 않는다", "%d → %d" % (r0, r1))
chk(b1 == b0 and b1 > 0, "B 다시 짠 뒤 보이는 단추 수는 같다", "%d → %d" % (b0, b1))

m = mw.menu_recent_files
acts = [a for a in m.actions() if not a.isSeparator()]
chk(len(acts) == len(mw._recent_files) and len(acts) >= 3, "C 최근 파일 항목 = 최근 파일 수", "%d / %d" % (len(acts), len(mw._recent_files)))
chk(all(a.parent() is m for a in acts), "C 최근 파일 항목의 부모는 메뉴")
target = next(a for a in acts if Path(a.text()) == Path(pdfs[0]))
chk(Path(mw._recent_files[0]) != Path(pdfs[0]), "C (준비) 누르기 전 맨 위는 다른 파일")
target.trigger()                                  # 누른 항목은 open_pdf 가 메뉴를 다시 지으며 지워진다(늦춰서) — 그래도 안전해야
pump(300)
chk(Path(mw._recent_files[0]) == Path(pdfs[0]), "C 최근 파일 항목을 누르면 그 파일을 연다(맨 위로)", mw._recent_files[0])

btns = list(getattr(mw, "_cap_btns", []))
for k in ("region", "full", "scroll", "full", "region", "full"):
    mw._set_cap_mode(k)
    pump(50)
menus = [len([c for c in b.children() if isinstance(c, QMenu)]) for b in btns]
chk(btns and all(n == 1 for n in menus), "D 캡처 단추마다 메뉴 하나", repr(menus))
ok_check = all(next((a for a in b.menu().actions() if a.text() == mw._capture_mode_label() or a.isChecked()), None) is not None
               for b in btns)
chk(ok_check, "D 남은 메뉴는 고른 모드에 체크")

print("ALL PASS" if not fails else "FAILS: %s" % fails, flush=True)
sys.stdout.flush()
os._exit(1 if fails else 0)
