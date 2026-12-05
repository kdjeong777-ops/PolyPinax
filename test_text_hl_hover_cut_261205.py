# -*- coding: utf-8 -*-
"""261205-8(텍스트 창 SOT §6.1 '마우스 아래 칠'): 우클릭한 자리의 하이라이트를 고르지 않아도 '하이라이트 지우기' 로 지운다.

사용자 지시(2026-12-05): "텍스트창의 하이라이트 위에서 마우스를 올리고 옵션으로 하이라이트 제거를 누를 경우 해당 하이라이트가
제거되도록 함(해당 하이라이트를 클릭하여 선택되지 않아도 제거되도록 함)"

실제 MainWindow · 실제 끌기·단추·우클릭(누름·메뉴 이벤트·뗌)으로 본다.
A 낱말을 칠하고 커서를 다른 줄에 둔 채(고른 것 없음) 칠 위 우클릭 '하이라이트 지우기' → 그 칠이 지워진다(세 곳 — 본문 획도)
B 한 줄에 칠 둘 → 한쪽 위 우클릭 → 그 칠만 지워지고 다른 칠은 남는다
C 두 줄에 걸친 칠 → 아랫줄 위 우클릭 → 두 줄 모두 지워진다
D 다른 글을 고른 채 칠 위 우클릭 → 고른 글이 아니라 마우스 아래 칠이 지워진다(고른 글은 그대로)
E 번역창 — 칠한 줄 위 우클릭 → 그 줄 칠이 지워진다
F 칠 밖 우클릭(고른 것 없음) → 아무것도 지우지 않는다
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QContextMenuEvent, QTextCursor, QColor
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_hl_hover_cut_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "하이라이트 우클릭 지우기", echo=False)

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


LINES = ["Alpha line about asphalt mixtures.", "Bravo line about binder grades.", "Charlie line about aggregate tests.",
         "Delta line about compaction methods.", "Echo line about rutting resistance."]

root = Path(tempfile.mkdtemp(prefix="polypdf_hlhover_"))
try:
    import fitz
    d = fitz.open()
    for _ in range(3):
        pg = d.new_page(width=595, height=842)
        for i, t in enumerate(LINES):
            pg.insert_text((72, 120 + i * 48), t, fontsize=14)
    d.save(str(root / "A.pdf")); d.close()
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")

    fx.autotag_off()
    from viewer.app import MainWindow
    from viewer import theme
    from viewer.widgets.text_panel import HL_COLOR
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    m = mw.main_view
    tp = mw.text_panel
    te = tp.edit

    def wait_text(page=0, timeout=10.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            app.processEvents()
            if norm(tp._path) == norm(A) and tp._page == page and tp._rows:
                pump(60)
                return True
            time.sleep(0.01)
        return False

    def settle(timeout=30.0):
        """색인·표 인식 다시 뽑기가 끝날 때까지(검사 도중 줄이 새로 깔리지 않게 — test_text_hl_toggle 과 같은 까닭)."""
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            pump(50)
            if (not getattr(mw, "_index_workers", None) and getattr(mw, "_text_worker", None) is None
                    and not getattr(mw, "_text_tables_deferred", False)):
                pump(900)
                if getattr(mw, "_text_worker", None) is None and not getattr(mw, "_index_workers", None):
                    return True
        return False

    mw._vm_text(); pump(200)
    chk(wait_text() and settle() and wait_text(), "준비 — 텍스트 창이 p.1", str((tp._path, tp._page)))
    mw.activateWindow(); pump(50)

    def strokes():
        return [s for s in m._page_strokes if s.get("hl") and s.get("txt")]

    def clear_all():
        m._page_strokes[:] = [s for s in m._page_strokes if not (s.get("hl") and s.get("txt"))]
        m._save_page_strokes(); pump(200)

    def row_of(word):
        return next(i for i, r in enumerate(tp.rows()) if word in str(r.get("text", "")))

    def char_rect(i, k):
        blk = te.document().findBlockByNumber(i)
        c = QTextCursor(blk); c.setPosition(blk.position() + k)
        return te.cursorRect(c)

    def click_at(i, k):
        r = char_rect(i, k)
        QTest.mouseClick(te.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(r.left() + 1, r.center().y()))
        pump(80)

    def drag(i, a, b):
        """먼저 빈 곳을 눌러 옛 선택을 없앤다(선택 안을 누르면 글 끌기가 시작된다) → 실제 끌기로 고른다."""
        click_at(i, 0)
        r0, r1 = char_rect(i, a), char_rect(i, b)
        vp = te.viewport()
        p0, p1 = QPoint(r0.left() + 1, r0.center().y()), QPoint(r1.left() + 1, r1.center().y())
        QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0)
        QTest.mouseMove(vp, p1)
        QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
        pump(100)
        return te.textCursor().selectedText()

    def yellow_share(view, x0, x1, y0, y1, hl):
        """그린 화면(viewport grab)의 그 칸에서 칠 색(노랑)에 가까운 픽셀 비율 — 글자 획은 어둡고 바탕이 노랑이어야 한다."""
        img = view.viewport().grab().toImage()
        dpr = img.devicePixelRatio() or 1
        n = hit = 0
        for y in range(int(y0 * dpr), int(y1 * dpr)):
            for x in range(int(x0 * dpr), int(x1 * dpr)):
                p = img.pixelColor(x, y)
                n += 1
                if abs(p.red() - hl.red()) + abs(p.green() - hl.green()) + abs(p.blue() - hl.blue()) < 40:
                    hit += 1
        return hit / n if n else 0.0

    def press_hl():
        QTest.mouseClick(tp.btn_hl, Qt.MouseButton.LeftButton); pump(300)

    def right_click_pick(i, k, label):
        """실제 우클릭(누름·메뉴 이벤트·뗌) → 뜬 메뉴에서 그 항목."""
        r = char_rect(i, k)
        vp = te.viewport()
        pos = QPoint(r.left() + 2, r.center().y())
        QTest.mousePress(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        QApplication.sendEvent(vp, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, vp.mapToGlobal(pos)))
        QTest.mouseRelease(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        pump(50)
        mn = QApplication.activePopupWidget()
        acts = [a for a in (mn.actions() if mn else []) if a.text().split("\t")[0] == label]
        ok = bool(acts and acts[0].isEnabled())
        if ok:
            acts[0].trigger()
        if mn:
            mn.close()
        pump(300)
        return ok

    def right_click_view(view, pos, label):
        vp = view.viewport()
        QTest.mousePress(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        QApplication.sendEvent(vp, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, vp.mapToGlobal(pos)))
        QTest.mouseRelease(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        pump(50)
        mn = QApplication.activePopupWidget()
        acts = [a for a in (mn.actions() if mn else []) if a.text().split("\t")[0] == label]
        ok = bool(acts and acts[0].isEnabled())
        if ok:
            acts[0].trigger()
        if mn:
            mn.close()
        pump(300)
        return ok

    def spans(i):
        return sorted(tp._hl_own.get(i, ()))

    def park_cursor(i):
        """커서를 칠 없는 줄 처음에 두고 고름을 없앤다 — '고르지 않음'."""
        click_at(i, 0)
        c = te.textCursor(); c.clearSelection(); te.setTextCursor(c); pump(30)

    def paint(i, a, b):
        chk(drag(i, a, b) != "", "준비 — 줄 %d 글자 %d~%d 를 끌어 골랐다" % (i, a, b))
        press_hl()

    iA, iB, iC, iD, iE = (row_of(w) for w in ("Alpha", "Bravo", "Charlie", "Delta", "Echo"))

    # ── A 고르지 않고 칠 위 우클릭 ──
    t = tp.rows()[iB]["text"]; a = t.find("about"); b = a + len("about binder")
    paint(iB, a, b)
    chk(len(strokes()) == 1 and spans(iB), "A 준비 — 칠했다", str((len(strokes()), spans(iB))))
    park_cursor(iE)
    chk(not te.textCursor().hasSelection() and te.textCursor().block().blockNumber() == iE, "A 준비 — 고른 것 없이 커서는 다른 줄")
    r = char_rect(iB, a + 3)
    chk(right_click_view(te, QPoint(r.left() + 2, r.center().y()), "하이라이트 지우기"), "A 칠 위 우클릭 — '하이라이트 지우기' 켜짐")
    chk(not strokes() and not spans(iB), "A 고르지 않아도 마우스 아래 칠이 지워진다(본문 획도)", str((len(strokes()), spans(iB))))

    # ── B 한 줄에 칠 둘 ──
    clear_all()
    t = tp.rows()[iA]["text"]; w1 = t.find("Alpha"); w2 = t.find("mixtures")
    paint(iA, w1, w1 + len("Alpha"))
    paint(iA, w2, w2 + len("mixtures"))
    chk(len(spans(iA)) == 2, "B 준비 — 한 줄에 칠 둘", str(spans(iA)))
    park_cursor(iE)
    r = char_rect(iA, w2 + 3)
    right_click_view(te, QPoint(r.left() + 2, r.center().y()), "하이라이트 지우기")
    sp = spans(iA)
    chk(len(sp) == 1 and sp[0][0] <= w1 + 1 and sp[0][1] < w2, "B 우클릭한 칠만 지워지고 다른 칠은 남는다", str(sp))

    # ── C 두 줄에 걸친 칠 ──
    clear_all()
    tC = tp.rows()[iC]["text"]; tD = tp.rows()[iD]["text"]
    click_at(iC, 0)
    c = te.textCursor()
    c.setPosition(te.document().findBlockByNumber(iC).position())
    c.setPosition(te.document().findBlockByNumber(iD).position() + len(tD), QTextCursor.MoveMode.KeepAnchor)
    te.setTextCursor(c); te.setFocus(); pump(30)
    press_hl()
    chk(spans(iC) and spans(iD), "C 준비 — 두 줄에 걸쳐 칠했다", str((spans(iC), spans(iD))))
    park_cursor(iA)
    r = char_rect(iD, 3)
    right_click_view(te, QPoint(r.left() + 2, r.center().y()), "하이라이트 지우기")
    chk(not spans(iC) and not spans(iD) and not strokes(), "C 아랫줄 위 우클릭 → 두 줄 칠이 함께 지워진다",
        str((spans(iC), spans(iD), len(strokes()))))

    # ── D 다른 글을 고른 채 칠 위 우클릭 ──
    clear_all()
    t = tp.rows()[iB]["text"]; a = t.find("about"); b = a + len("about")
    paint(iB, a, b)
    tE = tp.rows()[iE]["text"]
    drag(iE, 0, len("Echo"))
    chk(te.textCursor().hasSelection(), "D 준비 — 다른 줄 글을 골랐다")
    r = char_rect(iB, a + 2)
    right_click_view(te, QPoint(r.left() + 2, r.center().y()), "하이라이트 지우기")
    chk(not spans(iB) and not spans(iE), "D 마우스 아래 칠이 지워지고 고른 글은 칠하지도 지우지도 않는다", str((spans(iB), spans(iE))))

    # ── E 번역창 ──
    clear_all()
    tp.set_translate_enabled(True); pump(200)
    pane = tp.tr_pane
    from viewer.widgets.translate_pane import PENDING
    for _ in range(40):
        if getattr(pane, "_out", None):
            break
        pump(50)
    for _i, _o in enumerate(list(getattr(pane, "_out", []))):
        if _o == PENDING:
            pane._on_row(pane._gen, _i, "translated row %d text" % _i)
    pump(80)
    t = tp.rows()[iB]["text"]; a = t.find("about"); b = a + len("about binder")
    paint(iB, a, b)
    park_cursor(iE)
    pv = pane.view
    blk = pv.document().findBlockByNumber(iB)
    cc = QTextCursor(blk); cc.setPosition(blk.position() + 2)
    rr = pv.cursorRect(cc)
    chk(pv.isVisible() and spans(iB), "E 준비 — 번역창이 보이고 줄이 칠해졌다", str((pv.isVisible(), spans(iB))))
    right_click_view(pv, QPoint(rr.left() + 2, rr.center().y()), "하이라이트 지우기")
    chk(not spans(iB) and not strokes(), "E 번역창 칠한 줄 위 우클릭 → 그 줄 칠이 지워진다", str((spans(iB), len(strokes()))))
    tp.set_translate_enabled(False); pump(100)

    # ── F 칠 밖 우클릭 ──
    clear_all()
    t = tp.rows()[iB]["text"]; a = t.find("about"); b = a + len("about")
    paint(iB, a, b)
    park_cursor(iE)
    r = char_rect(iD, 2)
    right_click_view(te, QPoint(r.left() + 2, r.center().y()), "하이라이트 지우기")
    chk(spans(iB) and len(strokes()) == 1, "F 칠 밖 우클릭은 아무 칠도 지우지 않는다", str((spans(iB), len(strokes()))))
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
