# -*- coding: utf-8 -*-
"""261128-17(디자인 SOT §2.9.5, 사용자 지시): 리본 분할 단추(`2단` ▾)의 글은 ▾ 칸을 뺀 본체 폭의 가운데.

종전: 스타일시트 단추가 글을 ▾ 칸까지 포함한 전체 폭 가운데에 놓아 `2단` 이 ▾ 쪽으로 붙어 보였다. 수정 전 코드로 A 가 실패한다.
실제 단추 그림(grab)에서 글 잉크의 가로 가운데를 재고, ▾ 칸(SC_ToolButtonMenu) 왼쪽 끝까지를 본체로 본다. 밝게·다크 둘 다.

보기 탭의 분할 단추 모두(`2단`·`타이틀 보기`, 261211-192)를 잰다 — `2단` 은 명령 id 로 찾는다(261211-250).

A. 그림 + 글 묶음 좌우 여백 차 ≤ ribbon_ink.TOL(본체 = ▾ 칸 왼쪽까지 — 261207-29 부터 §2.9.3 '단추 안 가운데' 공용 재기)
B. ▾ 화살표 잉크는 ▾ 칸 안
C. 모음 줄에 넣은 `2단` 도 같은 규칙
"""
import os, sys, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")   # 261207-29: 실제 글꼴로 잰다(글꼴 없으면 글이 네모)
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(180, exit=True)

from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication, QToolButton, QStyleOptionToolButton, QStyle
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
from PyQt6.QtCore import QCoreApplication as _QCA
_QCA.setApplicationName("polypdf_split_center_%d" % os.getpid())     # 검사 작성 SOT §14.7.2 의 3
import modal_guard
import ribbon_ink                                                      # 261207-29: 좌우 여백 재기 공용
modal_guard.install(label=lambda: "분할 단추 가운데", echo=False)     # §14.7.2 의 6
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def split_buttons(row):
    return [b for b in row.findChildren(QToolButton)
            if b.isVisible() and b.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup]


def btn_of(row, cid):
    """명령 id 의 분할 단추 — 없거나 분할이 아니면 None."""
    a = mw._cmds.get(cid)
    w = row.widgetForAction(a) if a is not None else None
    return w if w in split_buttons(row) else None


def measure(b):
    """(글 잉크 가운데 x, 본체 가운데 x, ▾ 칸 왼쪽, 화살표 잉크 [x0, x1]) — 논리 px."""
    opt = QStyleOptionToolButton(); b.initStyleOption(opt)
    mr = b.style().subControlRect(QStyle.ComplexControl.CC_ToolButton, opt, QStyle.SubControl.SC_ToolButtonMenu, b)
    img = b.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    dpr = img.devicePixelRatio() or 1.0
    bg = img.pixelColor(int(4 * dpr), img.height() // 2).lightness()
    cols = []
    for x in range(int(3 * dpr), img.width() - int(3 * dpr)):
        if any(abs(img.pixelColor(x, y).lightness() - bg) > 90 for y in range(int(5 * dpr), img.height() - int(5 * dpr))):
            cols.append(x / dpr)
    text = [x for x in cols if x < mr.left() - 1]
    arrow = [x for x in cols if x >= mr.left() - 1]
    tc = (text[0] + text[-1] + 1 / dpr) / 2 if text else -1
    return tc, mr.left() / 2.0, mr.left(), (arrow[0], arrow[-1]) if arrow else None, mr


from viewer.app import MainWindow
mw = MainWindow()
mw.resize(1600, 900); mw.show(); QTest.qWait(150)
for dark in (False, True):
    # 261204-46 보완: 테마 전체로 — `2단` 에 그림이 붙은 뒤(261204-37) 리본 스타일만 바꾸면 그림은 라이트 색(#444)이라
    #   다크 바탕에서 잉크로 잡히지 않아 글만 재게 된다
    mw.apply_theme("dark" if dark else "light"); QTest.qWait(50)
    mw._ribbon.select("view"); QTest.qWait(80)
    bs = split_buttons(mw._ribbon.row("view"))
    for cid in ("view.split", "view.title"):
        chk(btn_of(mw._ribbon.row("view"), cid) is not None, "보기 탭의 %s 는 분할 단추" % cid, [b.text() for b in bs])
    chk(all(b.defaultAction().property("ribbonSplit") for b in bs), "보기 탭 분할 단추는 모두 `ribbonSplit`", [b.text() for b in bs])
    for b in bs:
        tc, bc, ml, arr, mr = measure(b)
        tag = ("다크" if dark else "밝게") + " `%s`" % b.text()
        # 261207-29(§2.9.3 '단추 안 가운데'): 그림 + 글 묶음 좌우 여백(그림 상자 기준)으로 — 글 잉크만의 가운데는 그림이 붙은 뒤 맞지 않는다
        L, R, _k = ribbon_ink.measure(b)
        chk(abs(L - R) <= ribbon_ink.TOL, f"A {tag} 그림 + 글이 ▾ 칸을 뺀 본체 가운데(좌우 여백 차 ≤ {ribbon_ink.TOL:.0f}px)",
            f"왼쪽 {L:.1f} 오른쪽 {R:.1f} 폭 {b.width()} ▾ {mr}")
        chk(arr is not None and arr[0] >= ml - 1 and arr[1] <= b.width(), f"B {tag} 화살표는 ▾ 칸 안", (arr, mr))

# C 모음
from viewer.widgets.ribbon import COLLECTION
split_act = mw._cmds["view.split"]
mw._ribbon.row(COLLECTION).icon_only_all = False     # 261204-46: '그림만 보기'(기본 켬)면 글이 없다 — 글 자리는 끈 꼴로 본다
mw._ribbon.set_collection([split_act]); mw._ribbon.select(COLLECTION); QTest.qWait(80)
bs = split_buttons(mw._ribbon.row(COLLECTION))
chk(len(bs) == 1, "C 모음 줄에도 분할 단추", len(bs))
for b in bs:
    L, R, _k = ribbon_ink.measure(b)
    chk(abs(L - R) <= ribbon_ink.TOL, "C 모음 `2단` 도 본체 가운데", f"왼쪽 {L:.1f} 오른쪽 {R:.1f}")
mw.close()

print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
