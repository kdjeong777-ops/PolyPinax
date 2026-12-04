# -*- coding: utf-8 -*-
"""261204-38(단어장 SOT §7, 디자인 SOT §2.9.5 — 사용자 지시·결정 '▾ 안에 체크 + 실행 둘 다'):
도구 탭 '단어장' 은 분할 단추 — 본체 = 단어장 생성, ▾ = '인터넷 사전 포함'(체크, online_dict_enabled)·'인터넷 사전 보강'(한 번 실행).

종전에는 '인터넷 사전 보강' 이 '단어장' 옆 따로 단추였고, 켜 두는 설정은 환경설정 '고급 › 사전' 에만 있었다 — 수정 전 코드로 A·B 가 실패한다.
A. 도구 탭 '단어장' 단추는 분할 단추(MenuButtonPopup), '인터넷 사전 보강' 따로 단추는 없다
B. ▾ 메뉴 = [인터넷 사전 포함(체크)] · [인터넷 사전 보강](명령 id tools.online_enrich 그대로 — 단축키·모음), 둘 다 한국 전용
C. ▾ 칸을 실제로 눌러 메뉴를 열고 체크를 눌러 끄면 online_dict_enabled = False · 바로 저장 — 다시 눌러 켬
D. 환경설정에서 바뀐 값(prefs)을 ▾ 를 열 때 따른다
E. 본체를 누르면 단어장 생성(tools.build_study) — 메뉴는 열리지 않는다
"""
import os, sys, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(180, exit=True)

from PyQt6.QtCore import Qt, QStandardPaths, QCoreApplication, QTimer, QPoint
QStandardPaths.setTestModeEnabled(True)                     # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QToolButton, QMessageBox, QMenu, QStyleOptionToolButton, QStyle
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_study_split_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "단어장 분할 단추", echo=False)   # §14.7.2 의 6
QMessageBox.information = staticmethod(lambda *a, **k: None)
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra if not c else "")
    if not c:
        fails.append(m)


from viewer.app import MainWindow
from viewer.widgets.ribbon import cmd_id
mw = MainWindow()
mw.resize(1600, 900); mw.show(); QTest.qWait(150)
mw._ribbon.select("tools"); QTest.qWait(80)
row = mw._ribbon.row("tools")
btns = {cmd_id(b.defaultAction()): b for b in row.findChildren(QToolButton)
        if b.isVisible() and b.defaultAction() is not None and cmd_id(b.defaultAction())}

# ---- A ----
b = btns.get("tools.build_study")
chk(b is not None and b.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup,
    "A1 도구 탭 '단어장' 은 분할 단추", None if b is None else b.popupMode())
chk("tools.online_enrich" not in btns, "A2 '인터넷 사전 보강' 따로 단추는 없다", sorted(btns))

# ---- B ----
act = mw._cmds["tools.build_study"]
m = act.menu()
items = [a for a in (m.actions() if m else []) if not a.isSeparator()]
chk(len(items) == 2 and items[0].text() == "인터넷 사전 포함" and items[0].isCheckable()
    and items[1] is mw._cmds.get("tools.online_enrich") and not items[1].isCheckable(),
    "B1 ▾ = 인터넷 사전 포함(체크) · 인터넷 사전 보강(tools.online_enrich)", [(a.text(), a.isCheckable()) for a in items])
ko = set(map(id, mw._ko_only_acts))
chk(id(act) in ko and id(mw._cmds.get("tools.online_enrich")) in ko, "B2 둘 다 한국 전용(다국어 SOT §7)")

saved = []
_orig_save = mw._save_settings_now
mw._save_settings_now = lambda *a, **k: (saved.append(dict(mw._prefs)), _orig_save(*a, **k))


def menu_rect(btn):
    opt = QStyleOptionToolButton(); btn.initStyleOption(opt)
    return btn.style().subControlRect(QStyle.ComplexControl.CC_ToolButton, opt, QStyle.SubControl.SC_ToolButtonMenu, btn)


def open_and_click(btn, text):
    """▾ 칸을 실제로 눌러 메뉴를 열고(모달 exec), 열린 메뉴에서 그 글자의 항목을 누른다. → 열렸을 때 그 항목의 체크 상태."""
    seen = {}

    def _pick():
        pm = QApplication.activePopupWidget()
        if not isinstance(pm, QMenu):
            seen["err"] = "메뉴가 안 열림"
            return
        a = next((x for x in pm.actions() if x.text() == text), None)
        if a is None:
            seen["err"] = "항목 없음"; pm.close(); return
        seen["checked"] = a.isChecked()
        QTest.mouseClick(pm, Qt.MouseButton.LeftButton, pos=pm.actionGeometry(a).center())

    QTimer.singleShot(250, _pick)
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton, pos=menu_rect(btn).center())
    QTest.qWait(100)
    return seen


if b is not None and m is not None:
    # ---- C ----
    mw._prefs["online_dict_enabled"] = True
    s = open_and_click(b, "인터넷 사전 포함")
    chk(s.get("checked") is True and mw._prefs.get("online_dict_enabled") is False,
        "C1 ▾ 체크를 눌러 끄면 online_dict_enabled = False", (s, mw._prefs.get("online_dict_enabled")))
    chk(bool(saved) and saved[-1].get("online_dict_enabled") is False, "C2 바꾸면 바로 저장", len(saved))
    s = open_and_click(b, "인터넷 사전 포함")
    chk(s.get("checked") is False and mw._prefs.get("online_dict_enabled") is True, "C3 다시 누르면 켬", s)
    # ---- D ----
    mw._prefs["online_dict_enabled"] = False                # 환경설정 [적용] 이 바꾼 값
    s = open_and_click(b, "인터넷 사전 포함")
    chk(s.get("checked") is False, "D ▾ 를 열 때 지금 설정 값을 따른다", s)
    # ---- E ----
    hit = []
    act.triggered.connect(lambda *_: hit.append(1))
    QTest.mouseClick(b, Qt.MouseButton.LeftButton, pos=QPoint(8, b.height() // 2))
    QTest.qWait(80)
    chk(hit == [1] and QApplication.activePopupWidget() is None, "E 본체를 누르면 단어장 생성, 메뉴는 안 열림", hit)
else:
    fails.append("C~E 분할 단추가 없어 건너뜀")
    print("FAIL - C~E 분할 단추가 없어 건너뜀")

mw._skip_save_on_close = True
mw.close()
print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
