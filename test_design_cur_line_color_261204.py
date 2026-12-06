# -*- coding: utf-8 -*-
"""261204-48(디자인 SOT §2.8.8, 텍스트 창 SOT §11.6): 현재 줄 색 한 곳 — 본문·텍스트 창·번역창이 같은 파랑 계열.

사용자 지시(2026-12-04) '현재 보고있는 텍스트에 대하여 본화면과 텍스트창의 하이라이트 색상을 통일해. 초록톤이나, 파란톤으로 통일',
결정 '나 파랑 톤'. 실제 MainWindow·실제 테마 바꿈(`apply_theme`)·실제 줄 고르기(`TextPanel.select_line`)로 본다.
A 라이트: 텍스트 창 원문 칸 현재 줄 바탕 = 본문 줄 상자 칠 = (38,110,200,40)
B 다크: 텍스트 창 현재 줄 바탕 = (24,69,125) · 본문(흰 종이)은 그대로 (38,110,200,40)
C 번역창이 줄을 칠했으면 원문 칸과 같은 색
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QGraphicsRectItem

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_cur_line_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "현재 줄 색", echo=False)   # 검사 작성 SOT §14.7.2 의 6

LIGHT = (38, 110, 200, 40)        # 디자인 SOT §2.8.8 현재 줄 색 표 — 검사는 값을 따로 적어 SOT 와 대조한다
DARK = (24, 69, 125, 255)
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


def norm(p):
    return os.path.normcase(os.path.abspath(str(p or "")))


def sel_colors(view):
    return sorted({tuple(x.format.background().color().getRgb()) for x in view.extraSelections()})


def body_colors(mv):
    return sorted({tuple(it.brush().color().getRgb()) for it in getattr(mv, "_word_hl_items", [])
                   if isinstance(it, QGraphicsRectItem)})


root = Path(tempfile.mkdtemp(prefix="polypdf_curline_"))
try:
    shutil.copy(fx.text_pdf(), root / "A.pdf")
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.apply_theme("light"); pump(50)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    tp = mw.text_panel
    mw._vm_text(); pump(200)
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 10 and not (norm(tp._path) == norm(A) and tp._rows):
        pump(20)
    chk(bool(tp._rows), "준비 — 텍스트 창에 줄", str(len(tp._rows)))

    tp.select_line(0); pump(120)
    te_c = sel_colors(tp.edit)
    bd_c = body_colors(mw.main_view)
    chk(te_c == [LIGHT], "A 라이트 텍스트 창 현재 줄 = 옅은 파랑 (38,110,200,40)", str(te_c))
    chk(bd_c == [LIGHT], "A 본문 줄 상자 = 같은 옅은 파랑", str(bd_c))
    pv_c = sel_colors(tp.tr_pane.view)
    chk(not pv_c or pv_c == te_c, "C 라이트 번역창 현재 줄 = 원문 칸과 같은 색", str((pv_c, te_c)))

    mw.apply_theme("dark"); pump(100)
    tp.select_line(1 if len(tp._rows) > 1 else 0); pump(120)
    te_c = sel_colors(tp.edit)
    bd_c = body_colors(mw.main_view)
    chk(te_c == [DARK], "B 다크 텍스트 창 현재 줄 = 짙은 파랑 (24,69,125)", str(te_c))
    chk(bd_c == [LIGHT], "B 다크에서도 본문(흰 종이) 줄 상자는 옅은 파랑", str(bd_c))
    pv_c = sel_colors(tp.tr_pane.view)
    chk(not pv_c or pv_c == te_c, "C 다크 번역창 현재 줄 = 원문 칸과 같은 색", str((pv_c, te_c)))
    mw.apply_theme("light"); pump(50)
    mw.close(); pump(50)
finally:
    shutil.rmtree(root, ignore_errors=True)

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
