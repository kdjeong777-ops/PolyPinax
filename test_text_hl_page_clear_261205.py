# -*- coding: utf-8 -*-
"""261205-2(텍스트 창 SOT §6.1 '칠한 뒤 고름'·'이 쪽 하이라이트 모두 지우기', 입력 SOT §2.7 '색', 디자인 SOT 텍스트 창 단추 차례).

사용자 지시(2026-12-05):
  * 텍스트창 원문에서 하이라이트를 했는데, 앞과 뒤 단어만 노란색으로 되. 다른 줄을 선택하고 다시 돌아오면 제대로 표시되는데 — 수정
  * 하이라이트가 있는 곳에서 옵션항목을 열면 현재 페이지 전체 하이라이트를 지울수 있는 옵션 항목을 추가
  * 하이라이트했을 때 본뷰어도 노란색으로 (결정 '항상 노랑')
  * 텍스트창의 재OCR버튼을 워드저장 버튼의 왼쪽으로

A 원문 칸에서 줄 전체를 실제로 끌어 고르고 [하이라이트] → 고름이 풀리고, 그 줄 가운데가 노랑으로 보인다(그린 화면 픽셀)
B 본문 획 색은 펜 색과 상관없이 노랑(HL_STROKE)
C 원문 칸 실제 우클릭 — 칠이 있으면 '이 쪽 하이라이트 모두 지우기' → 그 쪽 칠이 모두 사라지고, 되돌리기로 돌아온다 · 칠이 없으면 항목 없음
D 번역창 실제 우클릭에도 같은 항목·같은 동작
E 본문 우클릭(블록 선택 없이)에도 같은 항목·같은 동작
F 셋째 줄 단추 차례 — 재OCR 이 Word 저장 바로 왼쪽
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QContextMenuEvent, QTextCursor, QColor
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_hl_page_clear_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "이 쪽 하이라이트 모두 지우기", echo=False)

fails = []
CLEAR = "이 쪽 하이라이트 모두 지우기"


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


LINES = ["Alpha line about asphalt mixtures.", "Bravo line about binder grades and mixture design.",
         "Charlie line about aggregate tests.", "Delta line about compaction methods.", "Echo line about rutting resistance."]

root = Path(tempfile.mkdtemp(prefix="polypdf_hlclear_"))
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
    from viewer.widgets import text_panel as _tpm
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

    def row_of(word):
        return next(i for i, r in enumerate(tp.rows()) if word in str(r.get("text", "")))

    def char_rect(view, i, k):
        blk = view.document().findBlockByNumber(i)
        c = QTextCursor(blk); c.setPosition(blk.position() + k)
        return view.cursorRect(c)

    def click_at(i, k):
        r = char_rect(te, i, k)
        QTest.mouseClick(te.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(r.left() + 1, r.center().y()))
        pump(80)

    def drag(i, a, b):
        click_at(i, 0)
        r0, r1 = char_rect(te, i, a), char_rect(te, i, b)
        vp = te.viewport()
        p0, p1 = QPoint(r0.left() + 1, r0.center().y()), QPoint(r1.left() + 1, r1.center().y())
        QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0)
        QTest.mouseMove(vp, p1)
        QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
        pump(100)
        return te.textCursor().selectedText()

    def yellow_share(view, x0, x1, y0, y1, hl):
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

    def right_click_items(view, i, k):
        """실제 우클릭(누름·메뉴 이벤트·뗌) → 뜬 메뉴 (항목 글 목록, 메뉴)."""
        r = char_rect(view, i, k)
        vp = view.viewport()
        pos = QPoint(r.left() + 2, r.center().y())
        QTest.mousePress(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        QApplication.sendEvent(vp, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, vp.mapToGlobal(pos)))
        QTest.mouseRelease(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
        pump(50)
        mn = QApplication.activePopupWidget()
        return mn

    def pick_and_close(mn, label):
        acts = [a for a in (mn.actions() if mn else []) if a.text().split("\t")[0] == label]
        ok = bool(acts and acts[0].isEnabled())
        if ok:
            acts[0].trigger()
        if mn:
            mn.close()
        pump(300)
        return ok

    def labels(mn):
        return [a.text().split("\t")[0] for a in (mn.actions() if mn else [])]

    # ── A 칠한 뒤 고름이 풀리고 줄 가운데가 노랑 ──
    i = row_of("Bravo"); t = tp.rows()[i]["text"]
    sel = drag(i, 0, len(t))
    chk(sel.strip() == t.strip(), "A 준비 — 줄 전체를 끌어 고름", repr(sel))
    press_hl()
    chk(len(strokes()) == 1, "A 칠함", str(len(strokes())))
    chk(not te.textCursor().hasSelection(), "A 칠한 뒤 원문 칸 고름이 풀린다")
    hl = QColor(_tpm.HL_COLOR)
    # 화면 줄마다(접힌 줄이면 여럿) 그 줄 글자의 가운데 1/3 — 줄 끝 너머(현재 줄 바탕만 있는 곳)는 재지 않는다
    blk = te.document().findBlockByNumber(i)
    lay = blk.layout()
    shares = []
    for kk in range(lay.lineCount()):
        ln = lay.lineAt(kk)
        s0, nn = ln.textStart(), ln.textLength()
        ra, rb = char_rect(te, i, s0 + nn // 3), char_rect(te, i, s0 + 2 * nn // 3)
        if rb.left() - ra.left() > 6 and ra.top() == rb.top():
            shares.append(round(yellow_share(te, ra.left() + 1, rb.left() - 1, ra.top() + 1, ra.bottom() - 1, hl), 2))
    chk(shares and min(shares) > 0.3, "A 칠한 줄(화면 줄마다) 가운데가 바로 노랑으로 보인다(다른 줄로 옮기지 않아도)",
        "노랑 비율 %r 칠 %r" % (shares, tp._hl_spans.get(i)))

    # ── B 본문 획 색 ──
    col = str((strokes() or [{}])[0].get("color", "")).lower()
    chk(col == str(getattr(_tpm, "HL_STROKE", "?")).lower() == "#ffd400", "B 본문 하이라이트 획은 노랑(#ffd400)", repr(col))

    # ── C 원문 칸 우클릭 '이 쪽 하이라이트 모두 지우기' ──
    j = row_of("Delta"); tj = tp.rows()[j]["text"]
    drag(j, 0, len(tj)); press_hl()
    chk(len(strokes()) == 2, "C 준비 — 두 줄 칠함", str(len(strokes())))
    k = row_of("Alpha")
    mw.bookmark_tree.btn_edit.setChecked(True); pump(300)          # 되돌리기는 편집 모드 기록(켤 때 비운다, 마스터 §4.6.8)
    mn = right_click_items(te, k, 2)
    chk(CLEAR in labels(mn), "C 칠이 있는 쪽 — 원문 칸 우클릭에 '이 쪽 하이라이트 모두 지우기'", str(labels(mn)))
    chk(pick_and_close(mn, CLEAR) and not strokes() and not tp._hl_own, "C 누르면 그 쪽 칠이 모두 사라진다",
        str((len(strokes()), tp._hl_own)))
    mw.action_edit_undo(); pump(300)
    chk(len(strokes()) == 2, "C 되돌리기(편집 모드) 한 번에 두 칠이 돌아온다", str(len(strokes())))
    mw.bookmark_tree.btn_edit.setChecked(False); pump(200)
    m._page_strokes[:] = [s for s in m._page_strokes if not (s.get("hl") and s.get("txt"))]
    m._save_page_strokes(); pump(300)
    mn = right_click_items(te, k, 2)
    chk(CLEAR not in labels(mn), "C 칠이 없으면 항목이 없다", str(labels(mn)))
    pick_and_close(mn, "")

    # ── D 번역창 ──
    drag(i, 0, len(t)); press_hl()
    tp.set_translate_enabled(True); pump(800)
    from viewer.widgets.translate_pane import PENDING
    pane = tp.tr_pane
    for _i, _o in enumerate(list(getattr(pane, "_out", []))):
        if _o == PENDING:
            pane._on_row(pane._gen, _i, "translated row %d text" % _i)
    pump(100)
    if pane.isVisible():
        mn = right_click_items(pane.view, k, 2)
        chk(CLEAR in labels(mn), "D 번역창 우클릭에도 항목", str(labels(mn)))
        chk(pick_and_close(mn, CLEAR) and not strokes(), "D 번역창에서 눌러도 그 쪽 칠이 모두 사라진다", str(len(strokes())))
    else:
        chk(False, "D 번역창이 보인다")
    tp.set_translate_enabled(False); pump(200)

    # ── E 본문 우클릭(블록 선택 없이) ──
    drag(i, 0, len(t)); press_hl()
    chk(len(strokes()) == 1 and not getattr(m, "_sel_text", ""), "E 준비 — 칠 하나, 본문 블록 선택 없음")
    seen = {}

    def _pick_body():
        mn2 = QApplication.activePopupWidget()
        if not isinstance(mn2, QMenu):
            QTimer.singleShot(30, _pick_body)
            return
        seen["labels"] = labels(mn2)
        acts = [a for a in mn2.actions() if a.text().split("\t")[0] == CLEAR]
        if acts:
            mn2.setActiveAction(acts[0])
            QTest.keyClick(mn2, Qt.Key.Key_Return)
        else:
            mn2.close()
    QTimer.singleShot(50, _pick_body)
    vpc = m.view.viewport()
    mw._on_viewer_context_menu(vpc.mapToGlobal(QPoint(vpc.width() // 2, vpc.height() // 2)))
    pump(300)
    chk(CLEAR in seen.get("labels", []), "E 본문 우클릭에 항목(블록 선택 없이)", str(seen.get("labels")))
    chk(not strokes(), "E 본문에서 눌러도 그 쪽 칠이 모두 사라진다", str(len(strokes())))

    # ── F 단추 차례 ──
    names = ["btn_hl", "btn_bm", "btn_apply", "btn_tr", "btn_ocr", "btn_word"]
    btns = [getattr(tp, n, None) for n in names]
    if all(b is not None and b.isVisible() for b in btns):
        xs = [b.mapTo(tp, QPoint(0, 0)).x() for b in btns]
        chk(xs == sorted(xs), "F 차례 하이라이트·책갈피로·PDF 내부 저장·번역·재OCR·Word 저장", str(dict(zip(names, xs))))
    else:
        chk(False, "F 여섯 단추가 보인다", str([n for n, b in zip(names, btns) if b is None or not b.isVisible()]))
finally:
    pass

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
try:
    shutil.rmtree(root, ignore_errors=True)
except Exception:
    pass
os._exit(1 if fails else 0)
