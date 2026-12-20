# -*- coding: utf-8 -*-
"""261204-43(디자인 SOT §2.9.7): 메뉴 탭에 그림만인 단추가 없다 — 파일 탭 새 창·폴더 열기·파일 열기·인쇄·종료도 그림 + 글자.

사용자 지시(2026-12-04): '메뉴에 아이콘만 있는것을 항목명도 간단히 붙임'. 결정: '명령 이름 그대로'(새 창·폴더 열기·파일 열기·인쇄·종료),
모음 탭의 같은 단추는 그림만(사용자 결정 '모음은 그림만' — 글자를 붙이면 모음 기본 줄이 1920px 창도 넘친다).

실제 MainWindow 의 리본 줄(RibbonRow) 단추로 본다.
A 파일 탭 다섯 단추 = TextBesideIcon, 글자 = 명령 이름, 그림 있음
B 모음을 뺀 모든 탭 줄에 그림만(IconOnly) 단추가 없다(예외 = 액션 속성 `ribbonIconAlone`, §2.9.5 — 그림과 툴팁의 이름은 있어야 한다, 261211-250) · 모음 줄의 같은 단추(기본: 폴더 열기·파일 열기·인쇄)는 그림만
C 다크로 바꿔도 그대로 그림 + 글자(테마 바꿈이 그림만으로 되돌리지 않는다)
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_file_icon_text_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "파일 탭 그림 + 글자", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


fx.autotag_off()
from viewer.app import MainWindow
from viewer.widgets.ribbon import COLLECTION
mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
rb = mw._ribbon
WANT = {"file.new_window": "새 창", "file.open_folder": "폴더 열기", "file.open_file": "파일 열기", "file.print": "인쇄", "file.quit": "종료"}


def check_all(tag):
    rb.select("file"); app.processEvents()
    row = rb._rows["file"]
    for cid, name in WANT.items():
        a = mw._cmds.get(cid)
        w = row.widgetForAction(a) if a is not None else None
        chk(isinstance(w, QToolButton), "%s A %s 단추가 파일 탭에 있다" % (tag, cid))
        if not isinstance(w, QToolButton):
            continue
        chk(w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon and w.text() == name and not a.icon().isNull(),
            "%s A %s = 그림 + '%s'" % (tag, cid, name), "%s %r" % (w.toolButtonStyle(), w.text()))
    only, alone, bad = [], [], []
    for key in rb._order:
        rb.select(key); app.processEvents()
        r = rb._rows[key]
        for a in r.actions():
            w = r.widgetForAction(a)
            if a.isSeparator() or not isinstance(w, QToolButton) or w.property("ribbonSpacer") or not w.isVisible():
                continue
            if key == COLLECTION:
                continue
            if w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly or not w.text().strip():
                name = "%s:%s" % (key, a.text())
                if not a.property("ribbonIconAlone"):
                    only.append(name)
                    continue
                alone.append(name)                       # 일부러 그림만(§2.9.5) — 이름은 툴팁이 알린다
                if a.icon().isNull() or not a.text().strip() or a.text() not in w.toolTip():
                    bad.append("%s 툴팁 %r" % (name, w.toolTip()))
    chk(not only, "%s B 모음을 뺀 메뉴 탭에 그림만 단추가 없다(`ribbonIconAlone` 은 뺌)" % tag, str(only))
    chk(alone and not bad, "%s B `ribbonIconAlone` 단추는 그림이 있고 툴팁에 이름이 있다" % tag, "본 것 %s · 어긋남 %s" % (alone, bad))
    rb.select(COLLECTION); app.processEvents()
    cr = rb._rows[COLLECTION]
    seen = []
    for cid in WANT:
        a = mw._cmds.get(cid)
        w = cr.widgetForAction(a) if a is not None else None
        if isinstance(w, QToolButton):
            seen.append(cid)
            chk(w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, "%s B 모음 %s = 그림만" % (tag, cid), str(w.toolButtonStyle()))
    chk({"file.open_folder", "file.open_file", "file.print"} <= set(seen), "%s B 모음 기본 줄에 폴더 열기·파일 열기·인쇄" % tag, str(seen))


check_all("라이트")
mw.apply_theme("dark"); app.processEvents()
check_all("다크")
mw.apply_theme("light"); app.processEvents()

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
