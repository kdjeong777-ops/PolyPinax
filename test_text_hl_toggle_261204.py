# -*- coding: utf-8 -*-
"""261204-8·-9(텍스트 창 SOT §2·§3.4·§6.1, 입력 SOT §2.7·§3.2.3·§4.1, 디자인 SOT §4.5): 그림 단추·고른 글자만 하이라이트·토글·스페이스바 손바닥.

사용자 지시(2026-12-04): 셋째 줄 단추는 그림만 · [스타일 적용] 없앰(칸에서 고르면 바로) · 고른 글자만 칠함 ·
하이라이트는 토글(전부 칠해졌으면 지움) · [칠 지우기] 대신 우클릭 '하이라이트 지우기'(잘라 지움) · 단축키 Ctrl+Alt+H ·
스페이스바를 누르고 있는 동안만 손바닥 끌기.

실제 MainWindow · 실제 단추 누름·키(QTest)·뷰포트 마우스 이벤트(sendEvent — 이벤트 필터를 지난다)·우클릭 메뉴로 본다.
A 셋째 줄 여섯 단추가 그림만(IconOnly)·풍선·접근 이름, 차례 재OCR·하이라이트·책갈피로·PDF 내부 저장·번역·Word 저장 · 옛 단추 없음
B 스타일 칸에서 고르면(키 ↑ = activated) 고른 줄 스타일이 바로 바뀐다
C 줄 가운데 몇 글자만 골라 [하이라이트] → 획 하나, 띠는 그 낱말 자리만(줄 전체보다 좁다) · 원문 칸은 그 글자만 · 번역창은 줄 전체
D 같은 범위 → 단추 눌림 · 줄 전체를 고르면(일부만 칠함) 눌림 아님
E 줄 전체 → 누르면 칠함(덮이지 않음) → 다시 누르면 지움(전부 덮임)
F 줄 전체를 칠한 뒤 가운데 낱말을 우클릭 '하이라이트 지우기' → 띠가 둘로 갈린다
G 번역창에서 고르면 줄 전체
H 본문 블록 선택(끌기) + Ctrl+Alt+H → 칠함, 다시 고르고 Ctrl+Alt+H → 지움
I 스페이스바를 누른 채 끌면 손바닥(스크롤), 뗄 때 넘기지 않는다 · 끌지 않고 떼면 종전처럼 한 화면 내려간다 · 누르는 동안 넘김 없음
J 도구 탭 OCR·단어장·책갈피 단추는 그림 + 글
K 설정 이관(v17) — 사용자가 다른 id 에 Ctrl+Alt+H 를 줬으면 하이라이트 키를 비운다
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QEvent, QPointF, QPoint, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QMouseEvent, QColor
from PyQt6.QtWidgets import QApplication, QToolButton, QMenu
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_hl_toggle_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "하이라이트 토글", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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
         "Delta line about compaction methods.", "Echo line about rutting resistance.", "Foxtrot line about fatigue cracking."]

root = Path(tempfile.mkdtemp(prefix="polypdf_hltoggle_"))
try:
    import fitz
    src = root / "A.pdf"
    d = fitz.open()
    for _ in range(2):
        pg = d.new_page(width=595, height=842)
        for i, t in enumerate(LINES):
            pg.insert_text((72, 120 + i * 48), t, fontsize=14)
    d.save(str(src)); d.close()
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")

    fx.autotag_off()
    from viewer.app import MainWindow
    from viewer.widgets.text_panel import HL_COLOR
    from viewer.widgets.main_view import hl_bands
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    m = mw.main_view
    tp = mw.text_panel
    te = tp.edit
    pane = tp.tr_pane

    def wait_text(page=0, timeout=10.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            app.processEvents()
            if norm(tp._path) == norm(A) and tp._page == page and tp._rows:
                pump(60)
                return True
            time.sleep(0.01)
        return False

    mw.act_toggle_search.setChecked(False); mw._sync_right_layout(); pump(80)
    mw._vm_text(); pump(200)
    chk(wait_text(), "준비 — 텍스트 창이 p.1", str((tp._path, tp._page)))
    tp.set_translate_enabled(True); pump(100)

    def settle(timeout=30.0):
        """색인이 도는 동안 텍스트 창은 표 인식을 미뤘다가 색인이 끝나면 **다시 뽑는다**(`_text_tables_deferred`) —
        그 다시 뽑기가 검사 도중에 오면 고른 글·칠이 새로 깔린다(병렬 부하에서 실제로 겪음). 다 끝날 때까지 기다린다."""
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            pump(50)
            if (not getattr(mw, "_index_workers", None) and getattr(mw, "_text_worker", None) is None
                    and not getattr(mw, "_text_tables_deferred", False)):
                pump(900)                            # 색인 끝 → 600ms 뒤 다시 뽑기(app `QTimer.singleShot(600, …)`)
                if getattr(mw, "_text_worker", None) is None and not getattr(mw, "_index_workers", None):
                    return True
        return False
    chk(settle() and wait_text(), "준비 — 색인·텍스트 창 다시 뽑기가 끝났다",
        str((getattr(mw, "_index_workers", None), getattr(mw, "_text_worker", None))))
    row_of = {}
    for i, r in enumerate(tp.rows()):
        for k, t in enumerate(LINES):
            if t.split()[0] in str(r.get("text", "")):
                row_of[k] = i
    chk(len(row_of) == 6, "준비 — 여섯 줄이 따로 보인다", str([r.get("text") for r in tp.rows()]))

    def txt_strokes():
        return [s for s in m._page_strokes if s.get("hl") and s.get("txt")]

    # 진단 — 병렬 부하에서 첫 동작이 사라진 적이 있다: 부른 차례를 적어 실패 때 함께 보인다
    trace = []

    def _wrap(obj, name):
        f = getattr(obj, name, None)
        if f is None:                                # 수정 전 코드 — 검사가 멈추지 않고 실패로 세게
            return

        def g(*a, **k):
            try:
                r = f(*a, **k)
            except Exception as e:
                trace.append((name, "예외", repr(e)))
                raise
            trace.append((name, r if name != "_load_page_strokes" else len(txt_strokes())))
            return r
        setattr(obj, name, g)
    _wrap(mw, "_hl_toggle"); _wrap(m, "_load_page_strokes")
    if hasattr(tp, "highlightToggled"):
        tp.highlightToggled.connect(lambda p, rs: trace.append(("창 신호", p, len(rs), m.current_page(), len(txt_strokes()))))
        tp.btn_hl.clicked.connect(lambda *_: trace.append(("단추", tp._page, bool(tp._pick()))))

    def bands_on(k):
        """k 번째 글줄(y) 위의 띠 [(x0, x1)] (정규화)."""
        yc = (120 + k * 48 - 5) / 842.0
        out = []
        for s in txt_strokes():
            for b in hl_bands(s):
                if abs(b[2] - yc) < 0.02:
                    out.append((b[0], b[1]))
        return sorted(out)

    def select(edit, i, a, b):
        blk = edit.document().findBlockByNumber(i)
        c = edit.textCursor(); c.setPosition(blk.position() + a)
        c.setPosition(blk.position() + min(b, blk.length() - 1), c.MoveMode.KeepAnchor)
        edit.setTextCursor(c); edit.setFocus(); pump(30)

    def press_hl():
        QTest.mouseClick(tp.btn_hl, Qt.MouseButton.LeftButton); pump(150)

    def spans(i):
        f = getattr(tp, "hl_spans", None)
        return (f() if f else {}).get(i, [])

    def painted_chars(edit, i):
        """그 블록에 노랑 바탕 ExtraSelection 이 덮은 블록 안 글자 수(줄 전체면 줄 길이)."""
        n = 0
        for s in edit.extraSelections():
            if s.cursor.block().blockNumber() == i and s.format.background().color() == QColor(HL_COLOR):
                if s.cursor.hasSelection():
                    n += s.cursor.selectionEnd() - s.cursor.selectionStart()
                elif s.format.property(s.format.Property.FullWidthSelection):
                    n += s.cursor.block().length() - 1
        return n

    # ── A 그림 단추 ──
    names = ["btn_hl", "btn_bm", "btn_apply", "btn_tr", "btn_ocr", "btn_word"]   # 261205-2: 재OCR 은 Word 저장 바로 왼쪽
    btns = [getattr(tp, n, None) for n in names]
    chk(all(b is not None for b in btns), "A 여섯 단추가 있다", str([n for n, b in zip(names, btns) if b is None]))
    if all(b is not None for b in btns):
        def style_of(b):
            f = getattr(b, "toolButtonStyle", None)     # 수정 전에는 글자 단추(QPushButton)
            return f() if f else None
        chk(all(style_of(b) == Qt.ToolButtonStyle.ToolButtonIconOnly and not b.icon().isNull() for b in btns),
            "A 여섯 단추가 그림만", str([(n, style_of(b), b.icon().isNull()) for n, b in zip(names, btns)]))
        chk(all(b.toolTip() and b.accessibleName() for b in btns), "A 풍선·접근 이름이 있다",
            str([(b.toolTip(), b.accessibleName()) for b in btns]))
        xs = [b.mapTo(tp, QPoint(0, 0)).x() for b in btns]
        ys = {b.mapTo(tp, QPoint(0, 0)).y() for b in btns}
        chk(xs == sorted(xs) and len(ys) == 1, "A 차례 하이라이트·책갈피로·PDF 내부 저장·번역·재OCR·Word 저장(한 줄)", str((xs, ys)))
        chk(tp.btn_hl.isCheckable(), "A 하이라이트 단추는 눌림 표시가 된다(checkable)")
    chk(not hasattr(tp, "btn_style_apply") and not hasattr(tp, "btn_hl_clear"), "A [스타일 적용]·[칠 지우기] 가 없다")

    # ── B 스타일 칸 activated ──
    i1 = row_of[1]
    select(te, i1, 0, 3)
    chk(tp.rows()[i1].get("style") != "title", "B 준비 — 내용 줄", str(tp.rows()[i1].get("style")))
    cmb = tp.cmb_style
    ti = cmb.findData("title")
    cmb.setFocus(); pump(20)
    QTest.keyClick(cmb, Qt.Key.Key_Up if cmb.currentIndex() > ti else Qt.Key.Key_Down); pump(80)
    chk(tp.rows()[i1].get("style") == "title", "B 스타일 칸에서 고르면 바로 그 줄이 제목", str(tp.rows()[i1].get("style")))

    # ── C 고른 글자만 ──
    i0 = row_of[0]
    t0 = tp.rows()[i0]["text"]
    k_about = t0.index("about")
    select(te, i0, k_about + 1, k_about + 4)        # 'bou' — 낱말 'about' 하나
    n0 = len(txt_strokes())
    press_hl()
    chk(len(txt_strokes()) == n0 + 1, "C [하이라이트] 가 획 하나를 얹는다", str(len(txt_strokes())))
    bs = bands_on(0)
    full_w = 0.0
    try:
        with fitz.open(str(A)) as f:
            ws = f[0].get_text("words")
        lw = [w for w in ws if abs((w[1] + w[3]) / 2 - (120 - 5)) < 10]
        full_w = (max(w[2] for w in lw) - min(w[0] for w in lw)) / 595.0
        ab = [w for w in lw if w[4] == "about"][0]
    except Exception as e:
        ab = None
        print("준비 실패", e)
    chk(len(bs) == 1 and ab is not None and abs(bs[0][0] - ab[0] / 595.0) < 0.01 and abs(bs[0][1] - ab[2] / 595.0) < 0.01,
        "C 띠는 고른 글자가 든 낱말 자리만", str((bs, ab, full_w)))
    sp = spans(i0)
    chk(sp == [(k_about, k_about + 5)], "C 원문 칸은 그 낱말 글자만 칠한다", str((sp, k_about)))
    chk(painted_chars(te, i0) == 5, "C 원문 칸 노랑 바탕이 다섯 글자", str(painted_chars(te, i0)))
    chk(i0 in set(getattr(pane, "_hl_rows", set())), "C 번역창은 그 줄 전체", str(getattr(pane, "_hl_rows", None)))

    # ── D 눌림 ──
    select(te, i0, k_about + 1, k_about + 3)
    chk(tp.btn_hl.isChecked(), "D 전부 칠해진 범위를 고르면 단추가 눌림")
    select(te, i0, 0, len(t0))
    chk(not tp.btn_hl.isChecked(), "D 일부만 칠해진 줄 전체를 고르면 눌림 아님")

    # ── E 토글 ──
    i2 = row_of[2]
    t2 = tp.rows()[i2]["text"]
    select(te, i2, 0, len(t2))
    n0 = len(txt_strokes())
    press_hl()
    chk(len(txt_strokes()) == n0 + 1 and len(bands_on(2)) == 1, "E 덮이지 않은 줄 → 칠함", str((bands_on(2), trace[-6:])))
    select(te, i2, 0, len(t2))
    chk(tp.btn_hl.isChecked(), "E 다시 고르면 눌림")
    press_hl()
    chk(not bands_on(2) and not spans(i2), "E 전부 칠해진 줄 → 다시 누르면 지움", str((bands_on(2), spans(i2))))

    # ── F 우클릭 '하이라이트 지우기' = 잘라 지움 ──
    i3 = row_of[3]
    t3 = tp.rows()[i3]["text"]
    select(te, i3, 0, len(t3))
    press_hl()
    k_ab3 = t3.index("about")
    select(te, i3, k_ab3 + 1, k_ab3 + 2)
    picked = []

    def pick_cut():
        mn = QApplication.activePopupWidget()
        if isinstance(mn, QMenu):
            for a in mn.actions():
                if a.text().startswith("하이라이트 지우기"):
                    picked.append(a.text())
                    a.trigger()
                    break
            mn.close()
    QTimer.singleShot(150, pick_cut)
    r = te.cursorRect()
    te.customContextMenuRequested.emit(r.center()) if te.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu \
        else QApplication.sendEvent(te.viewport(), __import__("PyQt6.QtGui", fromlist=["QContextMenuEvent"]).QContextMenuEvent(
            __import__("PyQt6.QtGui", fromlist=["QContextMenuEvent"]).QContextMenuEvent.Reason.Mouse, r.center()))
    pump(250)
    b3 = bands_on(3)
    chk(picked and len(b3) == 2, "F 우클릭 '하이라이트 지우기' 가 그 낱말만 잘라 띠가 둘", str((picked, b3)))
    chk(len(spans(i3)) == 2, "F 원문 칸 칠도 둘로 갈린다", str(spans(i3)))

    # ── G 번역창 = 줄 전체 ──
    i4 = row_of[4]
    pv = pane.view
    # 병렬 부하에서는 번역이 아직 '…'(한 글자)라 1~3 글자를 고르면 다음 줄까지 걸쳐 두 줄이 칠해졌다 — 그러면 H 의
    #   줄이 미리 칠해져 첫 Ctrl+Alt+H 가 '지움' 이 된다(261204 병렬 첫 회 실패). 남은 '…' 는 창의 받는 길로 채우고, 고름은 그 줄 안에서만.
    from viewer.widgets.translate_pane import PENDING
    for _i, _o in enumerate(list(getattr(pane, "_out", []))):
        if _o == PENDING:
            pane._on_row(pane._gen, _i, "translated row %d text" % _i)
    pump(50)
    # 점검 261205-86(검사 작성 SOT #30): 건너뛰는 `if` 대신 chk — 번역창에 그 줄이 없으면 실패로 센다
    chk(pv.document().blockCount() > i4, "G 준비 — 번역창에 그 줄이 있다", str(pv.document().blockCount()))
    blk = pv.document().findBlockByNumber(i4)
    c = pv.textCursor(); c.setPosition(blk.position() + 1)
    c.setPosition(blk.position() + max(1, min(3, blk.length() - 1)), c.MoveMode.KeepAnchor)
    pv.setTextCursor(c)
    tc = te.textCursor(); tc.clearSelection(); te.setTextCursor(tc)
    pv.setFocus(); pump(30)
    press_hl()
    t4 = tp.rows()[i4]["text"]
    chk(spans(i4) and spans(i4)[0][0] == 0 and spans(i4)[-1][1] >= len(t4.rstrip(". ")) - 1,
        "G 번역창에서 고르면 그 줄 전체를 칠한다", str((spans(i4), len(t4))))

    # ── H 본문 블록 선택 + Ctrl+Alt+H ──
    v = m.view
    vp = v.viewport()
    z = getattr(m, "_zoom", 1.0) or 1.0

    def vpos(px, py):
        return v.mapFromScene(QPointF(px * z, py * z))

    def drag_select(k):
        hs, vs = v.horizontalScrollBar(), v.verticalScrollBar()
        last = None
        for _ in range(40):                          # 스크롤이 멈출 때까지(텍스트 창을 따라 움직이는 중일 수 있다)
            cur = (hs.value(), vs.value())
            if cur == last:
                break
            last = cur
            pump(50)
        y = 120 + k * 48 - 5
        p0, p1 = vpos(74, y), vpos(300, y)
        QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0); pump(20)
        for t in (0.3, 0.6, 1.0):
            pp = QPoint(int(p0.x() + (p1.x() - p0.x()) * t), p0.y())
            QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseMove, QPointF(pp), QPointF(vp.mapToGlobal(pp)),
                                                   Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                                                   Qt.KeyboardModifier.NoModifier))
            pump(10)
        QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1); pump(30)

    i5 = row_of[5]
    act = []                                       # 누를 때 (창 활성, 본문 초점, 블록 선택) — 실패하면 함께 보인다

    def key_hl():
        """Ctrl+Alt+H — 창 단축키는 창이 활성일 때만 듣는다(병렬 부하에서는 늦게 활성된다) → 활성을 기다린 뒤 누른다."""
        mw.activateWindow(); mw.raise_()
        t0 = time.perf_counter()
        while not mw.isActiveWindow() and time.perf_counter() - t0 < 10.0:
            pump(20)
        v.setFocus(); pump(20)
        act.append((mw.isActiveWindow(), v.hasFocus(), bool(getattr(m, "_sel_text", "")),
                    QApplication.activeWindow() is mw, QApplication.focusWidget() is v))
        try:
            pg = m.current_page(); got = mw._hl_view_for(pg, m)
            act.append(("쪽", pg, [tuple(round(x) for x in r) for r in m.selection_line_rects()],
                        [tuple(round(x) for x in r) for r in mw._hl_own_marks(*got)] if got else None))
        except Exception as e:
            act.append(("진단 예외", repr(e)))
        QTest.keyClick(v, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier); pump(150)

    def wait_for(cond, timeout=5.0):
        """병렬 부하에서는 단축키 처리·띠 반영이 150ms 를 넘긴다(261204 병렬 첫 회 실패) — 결과가 나올 때까지 기다린다."""
        t0 = time.perf_counter()
        while not cond() and time.perf_counter() - t0 < timeout:
            pump(50)
        return cond()

    _wrap(mw, "_main_sel_highlight"); _wrap(tp, "toggle_highlight")
    _sc = (getattr(mw, "_sc_objs", {}) or {}).get("text_highlight")
    if _sc and _sc[0] == "shortcut":
        _sc[1].activated.connect(lambda: trace.append(("단축키", mw.statusBar().currentMessage()[:12])))
    mw.statusBar().messageChanged.connect(lambda s: s and trace.append(("상태", s[:12])))
    drag_select(5)
    chk("Foxtrot" in getattr(m, "_sel_text", "") and "Echo" not in getattr(m, "_sel_text", ""),
        "H 준비 — 본문 끌기로 그 줄 낱말을 골랐다", repr(getattr(m, "_sel_text", "")))
    key_hl()
    wait_for(lambda: len(bands_on(5)) == 1 and spans(i5) and not getattr(m, "_sel_text", ""))
    chk(len(bands_on(5)) == 1 and spans(i5), "H Ctrl+Alt+H 가 본문 고른 곳을 칠한다(텍스트 창에도)", str((bands_on(5), spans(i5), act, trace[-6:])))
    chk(not getattr(m, "_sel_text", ""), "H 칠한 뒤 블록 선택은 지운다")
    drag_select(5)
    key_hl()
    wait_for(lambda: not bands_on(5) and not spans(i5))
    chk(not bands_on(5) and not spans(i5), "H 같은 곳을 다시 Ctrl+Alt+H → 지움", str((bands_on(5), spans(i5))))

    # ── I 스페이스바 손바닥 ──
    v.setFocus()
    for _ in range(5):
        mw._zoom_step(+1); pump(80)
    vsb = v.verticalScrollBar()
    room = vsb.maximum() > vsb.minimum() + 300
    chk(room, "I 준비 — 확대해 세로 스크롤 자리가 있다", str((vsb.minimum(), vsb.maximum())))
    vsb.setValue(vsb.minimum() + 100); pump(30)
    page0, val0 = m.current_page(), vsb.value()
    v.setFocus(); pump(10)
    QTest.keyPress(v, Qt.Key.Key_Space); pump(20)
    QTest.keyPress(v, Qt.Key.Key_Space)             # 자동 반복이 아닌 누름이 또 와도 넘기지 않는다
    for _ in range(3):
        QApplication.sendEvent(v, __import__("PyQt6.QtGui", fromlist=["QKeyEvent"]).QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ", True))   # 자동 반복
    pump(20)
    chk(vsb.value() == val0 and m.current_page() == page0, "I 누르고 있는 동안은 넘기지 않는다", str((val0, vsb.value())))
    chk(vp.cursor().shape() == Qt.CursorShape.OpenHandCursor, "I 누르는 동안 펼친 손 포인터", str(vp.cursor().shape()))
    c0 = QPoint(vp.width() // 2, vp.height() // 2)
    c1 = QPoint(c0.x(), c0.y() - 120)
    QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(c0), QPointF(vp.mapToGlobal(c0)),
                                           Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    for t in (0.5, 1.0):
        pp = QPoint(c0.x(), int(c0.y() + (c1.y() - c0.y()) * t))
        QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseMove, QPointF(pp), QPointF(vp.mapToGlobal(pp)),
                                               Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(c1), QPointF(vp.mapToGlobal(c1)),
                                           Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    pump(30)
    moved = vsb.value() - val0
    chk(110 <= moved <= 130, "I 누른 채 위로 120 끌면 120 만큼 내려 본다(손바닥)", str(moved))
    chk(not getattr(m, "_sel_text", ""), "I 손바닥 끌기는 글 고르기를 하지 않는다", repr(getattr(m, "_sel_text", "")))
    v1 = vsb.value()
    QTest.keyRelease(v, Qt.Key.Key_Space); pump(30)
    chk(vsb.value() == v1 and m.current_page() == page0, "I 끌었으면 뗄 때 넘기지 않는다", str((v1, vsb.value())))
    chk(vp.cursor().shape() != Qt.CursorShape.OpenHandCursor, "I 떼면 포인터가 돌아온다", str(vp.cursor().shape()))
    v1 = vsb.value()
    QTest.keyPress(v, Qt.Key.Key_Space); pump(10)
    QTest.keyRelease(v, Qt.Key.Key_Space); pump(30)
    chk(vsb.value() > v1 + 100, "I 끌지 않고 떼면 종전처럼 한 화면 내려간다", str((v1, vsb.value())))
    chk(m._draw_kind != "pan", "I 손바닥 도구(단추)는 켜지지 않는다", str(m._draw_kind))
    QTest.keyPress(v, Qt.Key.Key_Space); pump(10)
    mw.text_panel.edit.setFocus(); pump(30)             # 초점을 잃으면 끝
    chk(not getattr(v, "_space_held", False) and vp.cursor().shape() != Qt.CursorShape.OpenHandCursor,
        "I 초점을 잃으면 손바닥이 끝난다")

    # ── J 도구 탭 그림 + 글 ──
    acts = getattr(mw, "_tools_icon_acts", ())
    chk(len(acts) == 3, "J 도구 탭 OCR·단어장·책갈피 세 단추", str(len(acts)))
    # 261204-46(디자인 SOT §2.9.4): 같은 액션이 모음 줄에도 있으면 거기서는 '그림만 보기'(기본 켬)로 그림만 — 꼴은 줄이 정한다
    from viewer.widgets.ribbon import COLLECTION
    rows = mw._ribbon._rows
    for a, name, _c in acts:
        w = rows["tools"].widgetForAction(a)
        chk(not a.icon().isNull() and isinstance(w, QToolButton) and w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            and a.text(), "J %s 도구 탭 단추는 그림 + 글" % name, str(w and (w.toolButtonStyle(), a.text())))
        wc = rows[COLLECTION].widgetForAction(a)
        if isinstance(wc, QToolButton):
            chk(wc.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, "J %s 모음 줄에서는 그림만(그림만 보기 기본 켬)" % name,
                str(wc.toolButtonStyle()))

    # ── K 설정 이관 — 사용자 키를 빼앗지 않는다(입력 SOT §3.2.3, v17) ──
    from viewer import settings_store as ss
    k1 = ss._migrate({"schema_version": 16, "preferences": {"shortcuts": {"search_focus": "Ctrl+Alt+H"}}})
    chk(k1["preferences"]["shortcuts"].get("text_highlight") == "", "K 다른 id 가 Ctrl+Alt+H 면 하이라이트 키를 비운다", repr(k1))
    k2 = ss._migrate({"schema_version": 16, "preferences": {"shortcuts": {"search_focus": "Ctrl+F"}}})
    chk("text_highlight" not in k2["preferences"]["shortcuts"], "K 겹치지 않으면 손대지 않는다(기본 Ctrl+Alt+H)", repr(k2))
finally:
    shutil.rmtree(root, ignore_errors=True)

print("=== FAILURE (%d) ===" % len(fails) if fails else "ALL PASS")
sys.stdout.flush()
os._exit(1 if fails else 0)
