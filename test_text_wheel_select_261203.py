# -*- coding: utf-8 -*-
"""261203-11(텍스트 창 SOT §4.1·§11.5): 텍스트 창 휠 쪽 넘김이 '될 때도 있고 안 될 때도' 있던 것.

사용자 보고(2026-12-03): "텍스트창에서 위/아래 스크롤시 될 때도 있는데, 스트롤이 안될 때도 있어. 주로 아래 내용을 선택한 상태에서
다음장으로, 위 내용이 선택된 상태이서 이전장으로 스크롤이 잘 안되". 원인 셋(실측):
 ① 나란히 보기의 번역창 휠은 스크롤만 했다 — 두 칸이 서로 따라 스크롤하니 번역 칸에서 굴리면 쪽이 넘어가지 않았다
 ② 번역만 보기에서 다시 배치(번역 채움·배율)로 현재 줄을 다시 칠할 때 번역창을 고른 줄로 끌어가 끝에 닿지 못했다
 ③ 넘긴 흐름의 남은 휠을 쉬지 않는 한 끝없이 버려, 계속 굴리면 새 쪽이 움직이지 않았다

실제 MainWindow · 실제 휠(`QWheelEvent` → 뷰포트)·마우스로:
A 나란히 — 번역창에서 굴려 끝까지(원문 칸이 따라 끝), 쉬고 한 칸 → 다음 쪽
B 번역만 — 첫 줄을 고른 채 끝까지 굴린 뒤 다시 배치가 일어나도 번역창은 끝에 그대로, 쉬고 한 칸 → 다음 쪽
C 넘긴 뒤 쉬지 않고 계속 굴리면 0.8초 뒤부터는 새 쪽이 스크롤된다
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QWheelEvent, QTextCursor
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_wheel_sel_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "텍스트 창 휠 고른 줄", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


from viewer.study import offline_mt as _mt
from viewer.widgets import translate_pane as _tpm
if not (_mt.engine_importable() and all(_mt.model_ready(p) for p in _mt.PAIRS)):
    print("SKIP - 번역 모델(public\\mt)·엔진이 없다 — 나란히·번역만 보기가 번역을 채우지 못한다")
    print("\n=== ALL PASS ===")
    sys.stdout.flush()
    os._exit(0)

root = Path(tempfile.mkdtemp(prefix="polypdf_wheelsel_"))
try:
    shutil.copy(fx.text_pdf(), root / "A.pdf")
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1500, 900); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    mw._vm_text(); pump(300)
    tp = mw.text_panel; te = tp.edit; pane = tp.tr_pane
    esb, psb = te.verticalScrollBar(), pane.view.verticalScrollBar()
    tp.set_view_scale(2.5); pump(200)

    def filled(timeout=60.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            pump(30)
            if pane._out and all(o != _tpm.PENDING for o in pane._out):
                pump(100)
                return True
        return False

    def wheel(view, dy):
        vp = view.viewport(); c = QPointF(vp.rect().center())
        QApplication.sendEvent(vp, QWheelEvent(c, QPointF(vp.mapToGlobal(c.toPoint())), QPoint(0, 0), QPoint(0, dy),
                                               Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                               Qt.ScrollPhase.NoScrollPhase, False))
        app.processEvents()

    def wait_page(p, timeout=4.0):
        t0 = time.perf_counter()
        while tp._page != p and time.perf_counter() - t0 < timeout:
            pump(30)
        pump(100)
        return tp._page == p

    # ── A 나란히 — 번역창에서 굴려 쪽 넘김 ──
    tp.set_translate_mode("side"); tp.set_translate_enabled(True); pump(100)
    chk(filled(), "A 준비 — 번역이 채워졌다")
    start = tp._page
    for _ in range(400):
        if esb.value() >= esb.maximum():
            break
        wheel(pane.view, -120); pump(30)
    chk(esb.value() >= esb.maximum(), "A 번역창 휠이 원문 칸을 끝까지 굴린다(번역창은 따라옴)", str((esb.value(), esb.maximum())))
    pump(400)
    for _ in range(2):
        wheel(pane.view, -120); pump(30)
    chk(wait_page(start + 1), "A 나란히 — 번역창에서 쉬고 한 칸 더 굴리면 다음 쪽", str((start, tp._page)))
    chk(tp._page == start + 1, "A 한 쪽만(두 쪽 넘어가지 않는다)", str(tp._page))

    # ── B 번역만 — 첫 줄을 고른 채 끝까지 ──
    tp.set_translate_mode("only"); pump(200)
    chk(filled(), "B 준비 — 번역이 채워졌다")
    pump(400)
    blk = pane.view.document().findBlockByNumber(0)
    QTest.mouseClick(pane.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     pane.view.cursorRect(QTextCursor(blk)).center())
    pump(80)
    chk(tp.current_line() == 0, "B 첫 줄을 골랐다", str(tp.current_line()))
    for _ in range(400):
        if psb.value() >= psb.maximum():
            break
        wheel(pane.view, -120); pump(30)
    chk(psb.maximum() > 0 and psb.value() >= psb.maximum(), "B 번역창 끝까지", str((psb.value(), psb.maximum())))
    v_end = psb.value()
    tp.set_view_scale(2.6); pump(300)                 # 다시 배치 — 종전에는 고른 첫 줄로 번역창을 끌어올렸다
    chk(psb.value() >= v_end - 5, "B 다시 배치돼도 번역창이 고른 첫 줄로 끌려 올라가지 않는다",
        str((v_end, psb.value(), psb.maximum())))
    for _ in range(400):                              # 늘어난 만큼 끝까지(같은 흐름)
        if psb.value() >= psb.maximum():
            break
        wheel(pane.view, -120); pump(30)
    start = tp._page
    pump(400)
    for _ in range(2):
        wheel(pane.view, -120); pump(30)
    chk(wait_page(start + 1), "B 번역만 — 쉬고 한 칸 더 굴리면 다음 쪽", str((start, tp._page)))

    # ── C 넘긴 뒤 쉬지 않고 계속 굴림 ──
    tp.set_translate_enabled(False); pump(200)
    tp.set_view_scale(3.0); pump(200)
    start = tp._page
    for _ in range(600):
        if esb.value() >= esb.maximum():
            break
        wheel(te, -120); pump(30)
    pump(400)
    t0 = time.perf_counter()
    flipped_at = None
    while time.perf_counter() - t0 < 3.0:           # 한 흐름 — 30ms 마다(쉬지 않는다)
        wheel(te, -120); pump(30)
        if flipped_at is None and tp._page == start + 1 and tp._rows:
            flipped_at = time.perf_counter()
        if flipped_at is not None and time.perf_counter() - flipped_at > 1.6:
            break
    chk(flipped_at is not None, "C 다음 쪽으로 넘어갔다", str(tp._page))
    chk(esb.value() > esb.minimum(), "C 넘긴 뒤 쉬지 않고 계속 굴리면 0.8초 뒤부터 새 쪽이 스크롤된다", str(esb.value()))
    chk(tp._page == start + 1, "C 계속 굴려도 한 흐름에 한 쪽", str(tp._page))
    pane.shutdown()
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
