# -*- coding: utf-8 -*-
"""261203-3(텍스트 창 SOT §11.5·§11.6·§4.1): 번역창 보기·현재 위치 세 곳·쪽 넘긴 뒤 남은 휠.

사용자 지시(2026-12-03) — ① 본화면·텍스트 창·번역의 현재 위치를 같이 하이라이트, ② 다른 쪽으로 넘어간 뒤 남은 스크롤은
무시하고 쪽의 처음/끝을 보이게, ③ 번역만도 보이게(원문/번역 토글 또는 나란히). 결정 — [번역] 분할 단추(본체 = 기억한 보기로
켜기·끄기, ▾ = 나란히·번역만, 기본 나란히), 현재 위치 = 고른 줄 + 쪽 열 때 첫 줄, 본화면을 눌러도 그 줄.

실제 MainWindow · 실제 마우스(`QTest.mouseClick`)·휠(`QWheelEvent` → 편집기 뷰포트) 이벤트로 본다.
A [번역] 본체: 끔 → 나란히(기본)로 켬 → 끔 · ▾ 메뉴(실제 팝업 항목 누름)로 번역만 → 원문 칸 숨김 · 본체로 끄고 다시 켜면 번역만(기억) · 설정
B 쪽을 열면 첫 줄이 세 곳(원문 칸·번역창 바탕, 본문 강조 사각형)
C 번역창의 줄을 누르면 그 줄이 원문 칸 커서·본문 강조
D 본문(본화면)의 줄을 누르면 그 줄이 현재 위치(원문 칸·번역창·본문)
E 끝에서 쉰 뒤 한 칸으로 넘긴 뒤 같은 흐름의 남은 휠은 새 쪽을 움직이지 않는다(맨 위·첫 줄 그대로) · 쉰 뒤 새 흐름은 스크롤한다
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QWheelEvent, QTextCursor
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_tr_view_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "번역창 보기", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


root = Path(tempfile.mkdtemp(prefix="polypdf_trview_"))
try:
    shutil.copy(fx.text_pdf(), root / "A.pdf")       # 30쪽, 쪽마다 글 11줄
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1500, 950); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    mw._vm_text(); pump(100)
    tp = mw.text_panel
    te = tp.edit
    pane = tp.tr_pane
    sb = te.verticalScrollBar()
    mv = mw.main_view

    def wait_text(page, timeout=10.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            app.processEvents()
            if norm(tp._path) == norm(A) and tp._page == page and tp._rows:
                pump(40)
                return True
            time.sleep(0.01)
        return False

    def sel_block(edit):
        """칠한 블록 번호들 — 261203-5 부터 블록의 화면 줄마다 하나씩이라 겹친 것은 하나로."""
        s = edit.extraSelections()
        return sorted({x.cursor.blockNumber() for x in s})

    def mv_rects():
        if getattr(mv, "_word_hl_src", None) != "text_panel" or not getattr(mv, "_word_hl_groups", None):
            return []
        return [tuple(round(v, 1) for v in r) for r in mv._word_hl_groups[0][0]]

    def row_rects(i):
        return [tuple(round(float(v), 1) for v in r) for r in tp._row_rects(i)]

    def click_main(btn):
        """분할 단추 본체(▾ 칸이 아닌 왼쪽) 누르기."""
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(max(4, btn.width() // 4), btn.height() // 2))
        pump(60)

    def pick_menu(btn, text):
        """▾ 를 실제로 눌러 열린 팝업에서 항목을 누른다."""
        def _go():
            m = QApplication.activePopupWidget()
            if isinstance(m, QMenu):
                for a in m.actions():
                    if a.text() == text:
                        QTest.mouseClick(m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                                         m.actionGeometry(a).center())
                        return
                m.close()
        QTimer.singleShot(150, _go)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(btn.width() - 5, btn.height() // 2))
        pump(120)

    chk(wait_text(0), "준비 — 텍스트 창이 p.1 줄을 보인다", str((tp._path, tp._page)))
    tp.cb_join.setChecked(False)                     # 문장 잇기를 끄면 쪽마다 줄 11개(켜면 이은 문단 2개)
    t0 = time.perf_counter()
    while len(tp._rows) < 8 and time.perf_counter() - t0 < 10:
        pump(50)
    chk(len(tp._rows) >= 8, "준비 — 줄 여럿", str(len(tp._rows)))
    tp.set_translate_enabled(False); tp.set_translate_mode("side"); pump(30)

    # ── A 분할 단추 ──
    click_main(tp.btn_tr)
    chk(tp.translate_enabled() and pane.isVisible() and te.isVisible(), "A 본체를 누르면 나란히(기본)로 켠다",
        str((tp.translate_enabled(), pane.isVisible(), te.isVisible())))
    click_main(tp.btn_tr)
    chk(not tp.translate_enabled() and not pane.isVisible() and te.isVisible(), "A 다시 누르면 끈다(원문만)")
    pick_menu(tp.btn_tr, "번역만")
    chk(tp.translate_enabled() and pane.isVisible() and not te.isVisible() and tp.translate_mode() == "only",
        "A ▾ 메뉴에서 '번역만' — 켜고 원문 칸을 숨긴다", str((tp.translate_enabled(), te.isVisible(), tp.translate_mode())))
    click_main(tp.btn_tr); click_main(tp.btn_tr)
    chk(tp.translate_enabled() and not te.isVisible(), "A 끄고 다시 본체를 누르면 기억한 보기(번역만)로 켠다")
    chk(mw._text_prefs_snapshot().get("text_translate_mode") == "only", "A 고른 보기가 설정 묶음에 남는다")
    mw._apply_prefs(dict(mw._prefs))
    chk(mw._prefs.get("text_translate_mode") == "only", "A 설정 적용(허용 목록)을 지나도 남는다")
    pick_menu(tp.btn_tr, "나란히 (원문 + 번역)")
    chk(tp.translate_enabled() and te.isVisible() and pane.isVisible() and tp.translate_mode() == "side",
        "A ▾ '나란히' — 원문·번역 둘 다")

    # ── B 쪽을 열면 첫 줄이 세 곳 ──
    mv.go_to_page(3)
    chk(wait_text(3), "B 본문이 p.4 로 — 텍스트 창도", str(tp._page))
    pump(150)
    chk(tp.current_line() == 0 and sel_block(te) == [0], "B 원문 칸 — 첫 줄이 현재 줄로 칠해진다", str(sel_block(te)))
    chk(sel_block(pane.view) == [0], "B 번역창 — 같은 첫 줄", str(sel_block(pane.view)))
    chk(mv_rects() == row_rects(0) and mv.current_page() == 3, "B 본문 — 첫 줄 사각형이 칠해지고 쪽은 그대로",
        str((mv_rects(), row_rects(0))))

    # ── C 번역창 줄을 누르면 ──
    blk = pane.view.document().findBlockByNumber(4)
    r = pane.view.cursorRect(QTextCursor(blk))
    QTest.mouseClick(pane.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())
    pump(80)
    chk(tp.current_line() == 4 and sel_block(te) == [4] and sel_block(pane.view) == [4],
        "C 번역창 다섯째 줄을 누르면 원문 칸·번역창 현재 줄이 그 줄", str((tp.current_line(), sel_block(pane.view))))
    chk(mv_rects() == row_rects(4), "C 본문도 그 줄 사각형", str(mv_rects()))

    # ── D 본문을 누르면 ──
    x0, y0, x1, y1 = tp._row_rects(7)[0][:4]
    z = getattr(mv, "_zoom", 1.0) or 1.0
    vp_pt = mv.view.mapFromScene(QPointF((x0 + x1) / 2 * z, (y0 + y1) / 2 * z))
    QTest.mouseClick(mv.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp_pt)
    pump(120)
    chk(tp.current_line() == 7 and sel_block(pane.view) == [7], "D 본문의 여덟째 줄을 누르면 텍스트 창·번역창 현재 줄이 그 줄",
        str((tp.current_line(), sel_block(pane.view))))
    chk(mv_rects() == row_rects(7), "D 본문도 그 줄 사각형으로 다시 칠한다", str(mv_rects()))

    # ── E 넘긴 뒤 남은 휠 ──
    pick_menu(tp.btn_tr, "나란히 (원문 + 번역)")
    tp.set_translate_enabled(False); pump(30)        # 원문 칸 폭을 넓혀도 스크롤 자리가 있게 글자를 키운다
    tp.set_view_scale(3.0); pump(80)
    chk(sb.maximum() > sb.minimum() + 50, "E 준비 — 스크롤할 자리", str((sb.minimum(), sb.maximum())))

    def wheel(dy):
        vp = te.viewport()
        c = QPointF(vp.rect().center())
        ev = QWheelEvent(c, QPointF(vp.mapToGlobal(c.toPoint())), QPoint(0, 0), QPoint(0, dy),
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(vp, ev)
        app.processEvents()

    start = tp._page
    sb.setValue(sb.maximum()); pump(350)              # 끝에서 쉰다
    t0 = time.perf_counter()
    arrived = False
    while time.perf_counter() - t0 < 4.0:            # 한 흐름 — 30ms 마다 계속 굴린다(넘김 + 새 쪽이 온 뒤에도 남은 휠)
        wheel(-120)
        pump(30)
        if tp._page == start + 1 and tp._rows and not arrived:
            arrived = True
            t_arr = time.perf_counter()
        # 261203-11: 남은 휠을 버리는 것은 넘긴 뒤 SWALLOW_MAX_MS(0.8초)까지 — 그 안(0.4초)만 굴린다
        if arrived and time.perf_counter() - t_arr > 0.4:
            break
    chk(arrived, "E 끝에서 쉰 뒤 굴리면 다음 쪽으로", str(tp._page))
    chk(sb.value() <= sb.minimum() and te.textCursor().blockNumber() == 0,
        "E 넘긴 흐름의 남은 휠은 버린다 — 새 쪽은 맨 위·첫 줄 그대로", str((sb.value(), te.textCursor().blockNumber())))
    pump(350)                                         # 쉰다 → 새 흐름
    for _ in range(3):
        wheel(-120); pump(30)
    chk(sb.value() > sb.minimum() and tp._page == start + 1, "E 쉰 뒤 새 흐름은 새 쪽 안을 스크롤한다",
        str((sb.value(), tp._page)))

    # ── F 번역만 보기 — 번역창 휠로 쪽 넘김(261203-4) ──
    from viewer.study import offline_mt as _mt
    from viewer.widgets import translate_pane as _tpm
    if not (_mt.engine_importable() and all(_mt.model_ready(p) for p in _mt.PAIRS)):
        print("SKIP - F 번역만 보기 휠 — 번역 모델(public\\mt)·엔진이 없다")
    else:
        pick_menu(tp.btn_tr, "번역만")
        psb = pane.view.verticalScrollBar()

        def filled(timeout=60.0):
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < timeout:
                pump(30)
                if pane._out and all(o != _tpm.PENDING for o in pane._out):
                    pump(80)
                    return True
            return False

        def pwheel(dy):
            vp = pane.view.viewport()
            c = QPointF(vp.rect().center())
            ev = QWheelEvent(c, QPointF(vp.mapToGlobal(c.toPoint())), QPoint(0, 0), QPoint(0, dy),
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
            QApplication.sendEvent(vp, ev)
            app.processEvents()

        chk(tp._translation_only() and not te.isVisible() and filled(), "F 준비 — 번역만 보기, 번역이 다 채워졌다")
        chk(psb.maximum() > psb.minimum() + 50, "F 준비 — 번역창에 스크롤할 자리", str((psb.minimum(), psb.maximum())))
        start = tp._page
        psb.setValue(psb.maximum()); pump(350)
        t0 = time.perf_counter()
        arrived = False
        while time.perf_counter() - t0 < 4.0:        # 한 흐름 — 넘김 + 새 쪽이 온 뒤에도 남은 휠
            pwheel(-120)
            pump(30)
            if tp._page == start + 1 and tp._rows and not arrived:
                arrived = True
                t_arr = time.perf_counter()
            if arrived and time.perf_counter() - t_arr > 0.4:     # 261203-11: 버리는 상한 0.8초 안에서만
                break
        chk(arrived and mv.current_page() == start + 1, "F 번역창 끝에서 쉰 뒤 굴리면 다음 쪽(본문도)", str((tp._page, mv.current_page())))
        chk(psb.value() <= psb.minimum() and tp.current_line() == 0,
            "F 넘긴 흐름의 남은 휠은 버린다 — 번역창은 새 쪽 맨 위·첫 줄", str((psb.value(), tp.current_line())))
        filled()
        pump(350)
        for _ in range(3):
            pwheel(-120); pump(30)
        chk(psb.value() > psb.minimum() and tp._page == start + 1, "F 쉰 뒤 새 흐름은 번역창 안을 스크롤한다",
            str((psb.value(), tp._page)))
        psb.setValue(psb.minimum()); pump(350)
        pwheel(+120)
        t0 = time.perf_counter()
        while tp._page != start and time.perf_counter() - t0 < 10:
            pump(30)
        chk(tp._page == start, "F 번역창 맨 위에서 쉰 뒤 위로 — 앞 쪽", str(tp._page))
        chk(filled() and psb.value() >= psb.maximum() and tp.current_line() == len(tp._rows) - 1,
            "F 앞 쪽은 번역이 다 채워진 뒤에도 번역창 끝·끝 줄", str((psb.value(), psb.maximum(), tp.current_line())))
        pick_menu(tp.btn_tr, "나란히 (원문 + 번역)")
        vb = psb.value()
        psb.setValue(psb.maximum()); pump(350)
        pg = tp._page
        for _ in range(8):
            pwheel(-120); pump(30)
        pump(300)
        # 261203-11(사용자 보고 '스크롤이 될 때도 있는데 안될 때도'): 나란히 보기의 번역창 휠도 쪽을 넘긴다(원문 칸 판정) — 한 쪽만
        chk(tp._page == pg + 1, "F 나란히 보기의 번역창 휠도 쪽을 넘긴다(261203-11, 한 쪽)", str((pg, tp._page)))
    tp.tr_pane.shutdown()
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
