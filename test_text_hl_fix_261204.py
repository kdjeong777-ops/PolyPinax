# -*- coding: utf-8 -*-
"""261204-35(텍스트 창 SOT §6.1·§11.6, 디자인 SOT §2.6): 하이라이트 손보기 — 실제 마우스·우클릭·단추로 본다.

사용자 지시(2026-12-04):
  * '하이라이트 지우기'가 안됨 — 하이라이트가 있는 글자에서 선택시 지워지지 않음
  * 하이라이트되어 있을 때 하이라이트를 다시 선택시 지워지지 않음
  * 문장 선택없이 하이라이트시 현재 문장 전체 하이라이트
  * 하이라이트 후 그 문장을 보고 있으면 하이라이트됐는지 구분 안 됨
  * 텍스트창이 안 보일 때 본문 쪽 이동시 첫 부분에 녹색 하이라이트
결정: 노랑을 현재 줄 위에 · 고른 것이 없으면 현재 문장 전체 토글.

A 끌어 고른 글 → [하이라이트] → 같은 글을 다시 끌어 고르고 [하이라이트] → 지워진다(토글)
B 칠한 글을 끌어 고르고 그 위 우클릭 '하이라이트 지우기' → 지워진다
C 고른 것 없이(커서만) [하이라이트] → 현재 줄 전체가 칠해지고 단추가 눌린다 → 다시 누르면 지워진다
D 커서가 칠한 줄에 있을 때(현재 줄 표시 위) 칠한 글자 자리가 노랑으로 보인다 — 라이트·다크, 원문 칸·번역창(그린 화면 픽셀)
E 텍스트 창이 숨어 있을 때(텍스트 탭 그대로) 쪽을 넘기면 본문에 텍스트 창 현재 줄(녹색)이 칠해지지 않는다 · 보이면 칠해진다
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
QCoreApplication.setApplicationName("polypdf_text_hl_fix_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "하이라이트 손보기", echo=False)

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

root = Path(tempfile.mkdtemp(prefix="polypdf_hlfix_"))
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

    # ── A 다시 고르고 단추 → 지움 ──
    i = row_of("Bravo"); t = tp.rows()[i]["text"]
    a = t.find("about"); b = a + len("about binder")
    chk(drag(i, a, b) == "about binder", "A 준비 — 끌어 고름", repr(te.textCursor().selectedText()))
    press_hl()
    chk(len(strokes()) == 1 and tp._hl_own.get(i), "A 칠함", str((len(strokes()), tp._hl_own)))
    drag(i, a, b)
    chk(tp.btn_hl.isChecked(), "A 같은 글을 다시 고르면 단추 눌림")
    press_hl()
    chk(not strokes() and not tp._hl_own, "A 다시 누르면 지워진다(토글)", str((len(strokes()), tp._hl_own)))

    # ── B 우클릭 '하이라이트 지우기' ──
    drag(i, a, b); press_hl()
    chk(len(strokes()) == 1, "B 준비 — 칠함")
    drag(i, a, b)
    chk(right_click_pick(i, a + 2, "하이라이트 지우기"), "B 칠한 글 위 우클릭 — '하이라이트 지우기' 켜짐")
    chk(not strokes() and not tp._hl_own, "B '하이라이트 지우기' 로 지워진다", str((len(strokes()), tp._hl_own)))
    clear_all()

    # ── C 고른 것 없이 → 현재 줄 전체 토글 ──
    j = row_of("Charlie"); tj = tp.rows()[j]["text"]
    click_at(j, 3)
    chk(not te.textCursor().hasSelection() and tp.current_line() == j, "C 준비 — 고른 것 없이 커서만")
    press_hl()
    full = tp._hl_own.get(j) or []
    covered = sum(e - s for s, e in full)
    chk(len(strokes()) == 1 and covered >= len(tj.strip()) - 1, "C 고른 것 없이 누르면 현재 줄 전체가 칠해진다",
        str((len(strokes()), full, len(tj), tp.info.text())))
    chk(tp.btn_hl.isChecked(), "C 줄 전체가 칠해져 단추가 눌린다")
    press_hl()
    chk(not strokes() and not tp._hl_own, "C 다시 누르면 줄 전체가 지워진다", str((len(strokes()), tp._hl_own)))
    clear_all()

    # ── D 현재 줄 위에서도 칠이 보인다 ──
    k = row_of("Delta"); tk = tp.rows()[k]["text"]
    a2 = tk.find("compaction"); b2 = a2 + len("compaction")
    drag(k, a2, b2); press_hl()
    click_at(k, a2 + 3)                                  # 커서가 칠한 줄 = 현재 줄
    tp.set_translate_enabled(True); pump(1500)
    # 번역 모델(설치 폴더 mt/, 저장소 밖)이 없는 기계에서도 같게 — 아직 '…' 인 줄은 창의 받는 길(_on_row)로 채운다
    from viewer.widgets.translate_pane import PENDING
    trp = tp.tr_pane
    for i, o in enumerate(list(getattr(trp, "_out", []))):
        if o == PENDING:
            trp._on_row(trp._gen, i, "translated row %d text" % i)
    pump(100)
    for mode in ("light", "dark"):
        theme.apply_app(mode); pump(150)
        click_at(k, a2 + 3); pump(100)
        chk(tp.current_line() == k and tp._hl_own.get(k), f"D 준비 {mode} — 현재 줄이 칠한 줄")
        hl = QColor(HL_COLOR)
        r0, r1 = char_rect(k, a2), char_rect(k, b2)
        share = yellow_share(te, r0.left() + 1, r1.left() - 1, r0.top() + 1, r0.bottom() - 1, hl)
        chk(share > 0.3, f"D {mode} 원문 칸 — 현재 줄 위에서도 칠한 글자 자리가 노랑", "노랑 비율 %.2f" % share)
        pv = tp.tr_pane.view
        if tp.tr_pane.isVisible():
            tp.tr_pane.set_current(k); pump(100)
            blk = pv.document().findBlockByNumber(k)
            c = QTextCursor(blk); c.setPosition(blk.position() + 1)
            r2 = pv.cursorRect(c)
            c.setPosition(blk.position() + max(1, blk.length() - 2)); r3 = pv.cursorRect(c)
            share2 = yellow_share(pv, r2.left() + 1, max(r2.left() + 4, r3.left() - 1), r2.top() + 1, r2.bottom() - 1, hl)
            chk(blk.text() != "" and share2 > 0.3, f"D {mode} 번역창 — 현재 줄 위에서도 칠한 줄이 노랑",
                "노랑 비율 %.2f %r" % (share2, blk.text()[:20]))
    theme.apply_app("light"); tp.set_translate_enabled(False); pump(200)
    clear_all()

    # ── E 숨은 텍스트 창 ──
    mw.act_toggle_search.setChecked(False); mw.act_toggle_shot.setChecked(False); mw._sync_right_layout(); pump(200)
    chk(mw.search_tabs.currentWidget() is tp and not tp.isVisible(), "E 준비 — 텍스트 탭인 채 창이 숨었다",
        str((mw.search_tabs.currentWidget() is tp, tp.isVisible())))
    m.clear_word_highlights(); pump(50)
    m.go_to_page(1); pump(400); wait_text(1, 6.0); pump(300)
    painted = getattr(m, "_word_hl_src", None) == "text_panel" and bool(getattr(m, "_word_hl_groups", None))
    chk(not painted, "E 창이 숨어 있으면 쪽을 넘겨도 본문에 현재 줄을 칠하지 않는다",
        str((getattr(m, "_word_hl_src", None), getattr(m, "_word_hl_groups", None))))
    mw._vm_text(); pump(300)
    m.go_to_page(2); pump(400)
    chk(wait_text(2, 8.0), "E 창을 다시 켜고 p.3", str(tp._page))
    pump(300)
    chk(getattr(m, "_word_hl_src", None) == "text_panel" and bool(getattr(m, "_word_hl_groups", None)),
        "E 창이 보이면 쪽을 넘길 때 본문에 현재 줄을 칠한다(종전 그대로)", str(getattr(m, "_word_hl_src", None)))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(root, ignore_errors=True)

print("=== FAILURE (%d) ===" % len(fails) if fails else "=== ALL PASS ===")
sys.stdout.flush()
os._exit(1 if fails else 0)
