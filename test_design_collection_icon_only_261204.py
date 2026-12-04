# -*- coding: utf-8 -*-
"""261204-46(디자인 SOT §2.9.4): 모음 메뉴 관리 체크 '그림만 보기'(`ribbon_collection_icon_only`, 기본 켬).

사용자 지시(2026-12-04): '모음 메뉴에서는 전체 항목에 대해 아이콘만 보이게하는 걸 모음메뉴관리에 추가'.
결정: 기본 켬 · 그림 없는 명령은 글자로 남김 · 그룹 표시는 그대로.

실제 길: 리본 우클릭 '모음 메뉴 관리'(`_manage_collection` → `open_settings(page="ribbon")`) 창에서 체크를 마우스로 누르고 [적용].
A 기본(설정 키 없음) = 모음 줄의 그림 있는 단추 모두 그림만, 그룹 표시(QLabel)는 그대로 보인다, 다른 탭(보기) 같은 액션은 그림 + 글자
B 체크를 눌러 끄고 [적용] → 설정 False · 모음 단추가 그림 + 글자(파일 탭 그림 단추 셋만 그림만 — 261204-43 종전 꼴)
C 다시 켜고 [적용] → 그림만 · 그림 없는 명령을 모음에 넣으면 글자로 남는다
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QToolButton, QDialog
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_coll_icon_only_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "모음 그림만 보기", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


fx.autotag_off()
from viewer.app import MainWindow
from viewer.widgets.ribbon import COLLECTION
from viewer.widgets import settings_dialog as sd
mw = MainWindow(); mw.resize(1920, 900); mw.show(); app.processEvents()
mw._save_settings_now = lambda *a, **k: None          # 실제 설정 파일을 쓰지 않는다
mw._prefs.pop("ribbon_collection_icon_only", None)
mw._apply_collection(); app.processEvents()
rb = mw._ribbon
IO, TB = Qt.ToolButtonStyle.ToolButtonIconOnly, Qt.ToolButtonStyle.ToolButtonTextBesideIcon
FILE3 = {"file.open_folder", "file.open_file", "file.print"}


def coll_buttons():
    rb.select(COLLECTION); app.processEvents()
    r = rb._rows[COLLECTION]
    out, marks = [], 0
    for a in r.actions():
        w = r.widgetForAction(a)
        if a.isSeparator() or w is None or w.property("ribbonSpacer"):
            continue
        if isinstance(w, QToolButton):
            out.append((a, w))
        elif w.isVisible():
            marks += 1
    return out, marks


def cid_of(a):
    return next((k for k, v in mw._cmds.items() if v is a), "")


def set_check_and_apply(want: bool):
    """우클릭 '모음 메뉴 관리' 실제 길로 창을 열고 체크를 마우스로 눌러 [적용] 한 뒤 닫는다."""
    seen = {}
    orig = sd.SettingsDialog.exec

    def _run(self):
        cb = self.chk_collection_icon_only
        seen["page"] = self._scrolls["ribbon"].widget().isAncestorOf(cb)
        if cb.isChecked() != want:
            self._scrolls["ribbon"].ensureWidgetVisible(cb)
            QTest.mouseClick(cb, Qt.MouseButton.LeftButton, pos=QPoint(8, cb.height() // 2))   # 체크 칸
        app.processEvents()
        seen["checked"] = cb.isChecked()
        seen["apply_on"] = self.btn_apply.isEnabled()
        QTest.mouseClick(self.btn_apply, Qt.MouseButton.LeftButton)
        app.processEvents()
        self.reject()
        return QDialog.DialogCode.Rejected
    sd.SettingsDialog.exec = _run
    try:
        mw._manage_collection()
    finally:
        sd.SettingsDialog.exec = orig
    app.processEvents()
    return seen


# ---- A 기본 = 켬 ----
btns, marks = coll_buttons()
chk(btns, "A 모음 단추 있음")
bad = [a.text() for a, w in btns if not a.icon().isNull() and w.toolButtonStyle() != IO]
chk(not bad, "A1 기본(키 없음): 그림 있는 모음 단추는 모두 그림만", str(bad))
chk(marks >= 1, "A2 그룹 표시는 그대로 보인다", str(marks))
vr = rb._rows["view"]
vw = None
for a in vr.actions():
    if a in [x for x, _w in btns] and isinstance(vr.widgetForAction(a), QToolButton):
        vw = (a, vr.widgetForAction(a))
        break
chk(vw is not None and vw[1].toolButtonStyle() == TB, "A3 보기 탭의 같은 액션은 그림 + 글자 그대로",
    str(vw and vw[1].toolButtonStyle()))

# ---- B 끄고 적용 ----
seen = set_check_and_apply(False)
chk(seen.get("page") is True, "B0 체크는 리본 메뉴 쪽에 있다")
chk(seen.get("checked") is False and seen.get("apply_on") is True, "B1 체크를 누르면 꺼지고 [적용] 이 켜진다", str(seen))
chk(mw._prefs.get("ribbon_collection_icon_only") is False, "B2 설정 = False", str(mw._prefs.get("ribbon_collection_icon_only")))
btns, marks = coll_buttons()
wrong = [(cid_of(a), w.toolButtonStyle().value) for a, w in btns
         if not a.icon().isNull() and w.toolButtonStyle() != (IO if cid_of(a) in FILE3 else TB)]
chk(not wrong, "B3 끄면 종전 꼴(그림 + 글자, 파일 그림 단추 셋만 그림만)", str(wrong))

# ---- C 다시 켜고 적용 · 그림 없는 명령 ----
seen = set_check_and_apply(True)
chk(seen.get("checked") is True and mw._prefs.get("ribbon_collection_icon_only") is True, "C1 다시 켜면 설정 True", str(seen))
btns, marks = coll_buttons()
bad = [a.text() for a, w in btns if not a.icon().isNull() and w.toolButtonStyle() != IO]
chk(not bad, "C2 다시 그림만", str(bad))
noicon = next((cid for cid, a in mw._cmds.items() if a.icon().isNull() and a.menu() is None and a.isVisible()
               and cid not in mw._collection_ids()), None)
chk(noicon is not None, "C3 그림 없는 명령이 있다(검사 재료)")
if noicon:
    mw._prefs["ribbon_collection"] = mw._collection_ids() + [noicon]
    mw._apply_collection(); app.processEvents()
    btns, _m = coll_buttons()
    w = next((w for a, w in btns if a is mw._cmds[noicon]), None)
    chk(w is not None and w.toolButtonStyle() != IO and w.text().strip(), "C4 그림 없는 명령은 글자로 남는다",
        "%s %r" % (w and w.toolButtonStyle(), w and w.text()))

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
