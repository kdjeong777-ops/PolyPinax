# -*- coding: utf-8 -*-
"""261204-6(텍스트 창 SOT §6.1, 입력 SOT §2.5·§2.7, 책갈피창·저장 SOT §4.7.16 '하이라이트'): 하이라이트 세 곳 연동.

사용자 지시(2026-12-04): "본화면, 텍스트창(번역 포함)에서 한 곳에서 하이라이트시 다른 창 및 화면에서도 해당 문구 하이라이트".
결정 — PDF 표준 하이라이트 주석 · 걸친 줄 전체 · 지우면 함께 · '본문에도 표시' 없앰(항상) · [저장] 때 한 번에 · 본문 형광펜도 글줄 위면.

실제 MainWindow · 실제 단추 누름(QTest)·본문 끌기(마우스 이벤트)·되돌리기·💾 저장 길(`_op_save`)로 본다.
H 옛 텍스트 창 하이라이트(text_fix_store)가 그 쪽을 보일 때 본문 획으로 옮겨지고 지워진다
A 원문 칸 [하이라이트] → 본문 글줄 획(txt) 하나 · 원문 칸·번역창 같은 줄 칠(노랑 바탕) · 체크상자 없음
B 번역창에서 골라 [하이라이트] → 같은 번호 원문 줄
C 본문 형광펜으로 글줄 위를 끌면 → txt 획 · 두 칸에 칠
D '하이라이트 지우기'(커서가 든 칠 — 261204-9 에 [칠 지우기] 단추 대신) → 그 획만 사라지고 두 칸에서도 · 되돌리기로 돌아온다
E 다른 프로그램의 하이라이트 주석 → 두 칸에 칠 · '하이라이트 지우기' 로 지우지 않는다
F 💾 저장 → PolyPDF:hl Highlight 주석(획 수만큼, /OC=PolyPDF 레이어) · 다른 프로그램 주석 그대로 · pdfium(다른 뷰어)에 노랑,
  PolyPDF 화면 문서(레이어 끔)에는 주석이 그려지지 않는다(옆 파일 획과 두 번 아님) · 다시 저장해도 주석이 늘지 않는다
G 저장해 다시 연 뒤에도 두 칸에 같은 줄
I 평탄화·인쇄 굽기 — 여러 줄 하이라이트가 줄마다 사각형(종전 첫 줄 하나)
J 칠한 줄이 현재 줄이면 칠이 위(ExtraSelection 차례) — 261204-35 사용자 결정 '노랑을 현재 줄 위에'(종전 현재 줄이 위)
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QEvent, QPointF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QMouseEvent, QColor
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_hl_sync_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "하이라이트 세 곳", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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

root = Path(tempfile.mkdtemp(prefix="polypdf_hlsync_"))
try:
    import fitz
    src = root / "A.pdf"
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    for i, t in enumerate(LINES):
        pg.insert_text((72, 120 + i * 48), t, fontsize=14)
    # 다른 프로그램이 넣은 하이라이트(Foxtrot 줄) — /NM 이 PolyPDF:hl 이 아니다
    fr = [b for b in pg.get_text("blocks") if "Foxtrot" in b[4]][0]
    fa = pg.add_highlight_annot(fitz.Rect(fr[:4]))
    fa.set_info(title="Other app"); fa.update()
    d.save(str(src)); d.close()
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")

    fx.autotag_off()
    # 261205-84(점검 261205-81 J4 ⑥, 검사 작성 SOT #30): 번역기를 가짜로 — 모델이 없는 기계에서도 번역창에 줄이 있어 A·B 가 실제로 본다
    from viewer.study import offline_mt

    class FakeMt:
        remember = False
        memory = None

        def loaded(self):
            return {"en-ko", "ko-en"}

        def unload(self):
            pass

        def translate_text(self, text, pair, terms=None):
            return "번역 " + text

    offline_mt.Engine = FakeMt
    offline_mt.engine_importable = lambda: True
    offline_mt.model_ready = lambda pair=None, d=None: True
    from viewer.widgets import translate_pane as _tpm
    from viewer.app import MainWindow
    from viewer.widgets import main_view as mvm
    from viewer.widgets.text_panel import HL_COLOR
    HLNM = "PolyPDF:hl"                  # 사본 표시(책갈피창·저장 SOT §4.7.16 '하이라이트') — 모듈 값과 같아야 한다

    def is_ours(nm):                     # 261204-13: `/NM` = PolyPDF:hl:<고유값>(종전 사본은 PolyPDF:hl 그대로)
        return nm == HLNM or str(nm).startswith(HLNM + ":")
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    # H 준비 — 옛 텍스트 창 하이라이트(Charlie 줄 = 줄 2) 를 저장소에
    mw._text_store().add_highlight(A, 0, 2, 0, 7, "#ffe680")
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
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 20 and not (pane._out and all(o != _tpm.PENDING for o in pane._out)):
        pump(30)
    chk(len(pane._out) == 6 and all(o.startswith("번역 ") for o in pane._out), "준비 — 번역창에 여섯 줄(가짜 번역기)", str(pane._out))
    row_of = {}
    for i, r in enumerate(tp.rows()):
        for k, t in enumerate(LINES):
            if t.split()[0] in str(r.get("text", "")):
                row_of[k] = i
    chk(len(row_of) == 6 and len(tp.rows()) == 6, "준비 — 여섯 줄이 따로 보인다", str([r.get("text") for r in tp.rows()]))

    def hlr():
        """원문 칸에 칠한 줄(수정 전 코드에는 없다 — 검사가 멈추지 않고 실패로 세게)."""
        f = getattr(tp, "hl_rows", None)
        return set(f()) if f else set()

    def click(name):
        b = getattr(tp, name, None)
        if b is not None:
            QTest.mouseClick(b, Qt.MouseButton.LeftButton)
        pump(120)

    def txt_strokes():
        return [s for s in m._page_strokes if s.get("hl") and s.get("txt")]

    def pane_rows():
        return set(getattr(pane, "_hl_rows", set()))

    def painted(edit, i):
        """그 블록에 노랑 바탕 ExtraSelection 이 있는가."""
        for s in edit.extraSelections():
            if s.cursor.block().blockNumber() == i and s.format.background().color() == QColor(HL_COLOR):
                return True
        return False

    # ── H 옛 기록 옮기기 ──
    pump(100)
    chk(not mw._text_store().get_highlights(A, 0), "H 옛 텍스트 창 하이라이트를 저장소에서 지웠다(한 번 옮김)")
    chk(len(txt_strokes()) == 1 and row_of.get(2) in hlr(), "H 그 줄이 본문 글줄 획이 되어 원문 칸에 칠해진다",
        str((len(txt_strokes()), hlr())))

    # ── A 원문 칸 [하이라이트] ──
    # 261204-9(SOT §6.1): [칠 지우기] 단추는 없앴다 — 우클릭 '하이라이트 지우기'(`cut_highlight`)가 대신한다
    chk(not hasattr(tp, "cb_mark_pdf") and not hasattr(tp, "btn_hl_clear") and hasattr(tp, "cut_highlight"),
        "A '본문에도 표시'·[칠 지우기] 가 없고 '하이라이트 지우기' 길이 있다")
    i0 = row_of[0]
    blk = te.document().findBlockByNumber(i0)
    c = te.textCursor(); c.setPosition(blk.position() + 2); c.setPosition(blk.position() + 9, c.MoveMode.KeepAnchor)
    te.setTextCursor(c); te.setFocus(); pump(20)
    n_before = len(txt_strokes())
    QTest.mouseClick(tp.btn_hl, Qt.MouseButton.LeftButton); pump(120)
    chk(len(txt_strokes()) == n_before + 1, "A [하이라이트] 가 본문에 글줄 획 하나를 얹는다", str(len(txt_strokes())))
    chk(i0 in hlr() and i0 in pane_rows(), "A 원문 칸·번역창에 같은 줄", str((hlr(), pane_rows())))
    chk(painted(te, i0), "A 원문 칸에 노랑 바탕으로 칠해진다")
    chk(painted(pane.view, i0), "A 번역창 같은 블록도 노랑", str(pane.view.document().blockCount()))

    # ── B 번역창에서 골라 ──
    i3 = row_of[3]
    pv = pane.view
    chk(pv.document().blockCount() > i3, "B 준비 — 번역창에 그 줄이 있다", str(pv.document().blockCount()))
    b3 = pv.document().findBlockByNumber(i3)
    c = pv.textCursor(); c.setPosition(b3.position()); c.setPosition(b3.position() + max(1, b3.length() - 1), c.MoveMode.KeepAnchor)
    pv.setTextCursor(c); pv.setFocus(); pump(20)
    te_c = te.textCursor(); te_c.clearSelection(); te.setTextCursor(te_c)
    pv.setFocus(); pump(20)
    QTest.mouseClick(tp.btn_hl, Qt.MouseButton.LeftButton); pump(120)
    chk(i3 in hlr() and i3 in pane_rows(), "B 번역창에서 고른 줄이 같은 번호 원문 줄로 칠해진다", str((hlr(), pane_rows())))

    # ── C 본문 형광펜(글줄 위 끌기) ──
    lines = m._hl_lines()
    pr = m._page_view_rect()
    i4 = row_of[4]
    tgt = [ln for ln in lines if abs(((ln[1] + ln[3]) / 2) - (120 + 4 * 48 - 5) / 842.0) < 0.02]
    if pr is not None and tgt:
        lx0, ly0, lx1, ly1 = tgt[0]
        m.set_draw_line_mode(1); m._draw_kind = "line"; m._pen_idx = 0; m._apply_tool()
        ov = m._draw_overlay
        p0 = m._norm_to_view(lx0 + 0.01, (ly0 + ly1) / 2, pr)
        p1 = m._norm_to_view(lx1 - 0.02, (ly0 + ly1) / 2, pr)
        ov.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(p0), Qt.MouseButton.LeftButton,
                                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        ov.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, QPointF(p1), Qt.MouseButton.NoButton,
                                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        ov.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(p1), Qt.MouseButton.LeftButton,
                                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        pump(120)
        m._draw_kind = None; m._pen_idx = None; m._apply_tool()
    chk(bool(m._page_strokes) and m._page_strokes[-1].get("txt") is True, "C 본문 형광펜으로 글줄 위를 칠하면 글줄 획(txt)",
        str(m._page_strokes[-1:] if m._page_strokes else None))
    chk(i4 in hlr() and i4 in pane_rows(), "C 원문 칸·번역창에도 그 줄", str((hlr(), pane_rows())))

    # ── E 다른 프로그램의 하이라이트 ──
    i5 = row_of[5]
    chk(i5 in hlr() and i5 in pane_rows(), "E 다른 프로그램의 하이라이트 주석도 두 칸에 칠한다", str(hlr()))
    # 261204-24(SOT §6.1 '눌림'): 눌림은 PolyPDF 획만 센다 — 토글이 남의 칠 위에서 우리 획을 얹으니 눌린 모양이면 안 된다
    # 병렬 부하에서는 창이 늦게 활성된다 — 초점이 번역창(B)에 남은 채 고르면 그 칸 선택으로 판정된다. 활성·초점을 기다린 뒤 고른다
    mw.activateWindow(); mw.raise_()
    t0 = time.perf_counter()
    while not (mw.isActiveWindow() and te.hasFocus()) and time.perf_counter() - t0 < 10.0:
        te.setFocus(); pump(20)
    blk = te.document().findBlockByNumber(i5)
    c = te.textCursor(); c.setPosition(blk.position()); c.setPosition(blk.position() + blk.length() - 1, c.MoveMode.KeepAnchor)
    te.setTextCursor(c); pump(60)
    chk(not tp.btn_hl.isChecked(), "E 다른 프로그램 하이라이트 줄을 골라도 단추는 눌리지 않는다(누르면 칠하니까)",
        str((tp._pick() if hasattr(tp, "_pick") else None, getattr(tp, "_hl_own", None), hlr(), [s.get("bands") for s in txt_strokes()])))
    c = te.textCursor(); c.setPosition(blk.position() + 3); te.setTextCursor(c); pump(60)
    chk(not tp.btn_hl.isChecked(), "E 커서만 그 줄에 있어도 눌리지 않는다")

    # ── D [칠 지우기] — 현재 줄(Alpha). 되돌리기는 편집 모드의 편집 기록(편집 꾸밈 SOT) — 그 안에서 ──
    mw.bookmark_tree.btn_edit.setChecked(True); pump(150)
    blk = te.document().findBlockByNumber(i0)
    c = te.textCursor(); c.setPosition(blk.position() + 1); te.setTextCursor(c); te.setFocus(); pump(60)
    n_before = len(txt_strokes())
    tp.cut_highlight(); pump(120)                    # 우클릭 '하이라이트 지우기' 항목이 부르는 것(커서가 든 칠)
    chk(len(txt_strokes()) == n_before - 1, "D '하이라이트 지우기' 가 그 칠의 획 하나만 지운다", "%d → %d" % (n_before, len(txt_strokes())))
    chk(i0 not in hlr() and i0 not in pane_rows() and i3 in hlr(),
        "D 두 칸에서도 함께 사라지고 다른 줄은 남는다", str((hlr(), pane_rows())))
    mw.action_edit_undo(); pump(150)
    chk(i0 in hlr() and i0 in pane_rows(), "D 되돌리기로 세 곳에 돌아온다", str((hlr(), pane_rows())))
    mw.bookmark_tree.btn_edit.setChecked(False); pump(200)
    blk = te.document().findBlockByNumber(i5)
    c = te.textCursor(); c.setPosition(blk.position() + 1); te.setTextCursor(c); te.setFocus(); pump(60)
    n_before = len(txt_strokes())
    tp.cut_highlight(); pump(120)
    chk(len(txt_strokes()) == n_before and i5 in hlr(), "E 다른 프로그램의 하이라이트는 '하이라이트 지우기' 로 지우지 않는다(알림)",
        tp.info.text())

    # ── J 현재 줄이 칠한 줄이면 칠이 위(261204-35 — 그린 화면은 test_text_hl_fix_261204 D) ──
    blk = te.document().findBlockByNumber(i3)
    c = te.textCursor(); c.setPosition(blk.position() + 1); te.setTextCursor(c); pump(80)
    sels = te.extraSelections()
    k_hl = [k for k, s in enumerate(sels) if s.cursor.block().blockNumber() == i3 and s.format.background().color() == QColor(HL_COLOR)]
    k_cur = [k for k, s in enumerate(sels) if s.cursor.block().blockNumber() == i3
             and s.format.property(s.format.Property.FullWidthSelection)]
    chk(k_hl and k_cur and max(k_cur) < min(k_hl), "J 칠한 줄이 현재 줄이면 칠이 현재 줄 표시 위(뒤 차례)", str((k_hl, k_cur)))

    # ── F 💾 저장 → PDF 주석 ──
    n_txt = len(txt_strokes())
    mw.bookmark_tree._op_save(str(A)); pump(1500)

    def annots(path):
        out = []
        with fitz.open(str(path)) as f:
            for x, t, *_ in f[0].annot_xrefs():
                if int(t) == 8:
                    out.append((f.xref_get_key(x, "NM")[1], f.xref_get_key(x, "OC")[0]))
        return out
    an = annots(A)
    ours = [a for a in an if is_ours(a[0])]
    chk(n_txt >= 4 and len(ours) == n_txt and all(a[1] == "xref" for a in ours), "F 저장이 글줄 획마다 PolyPDF:hl 하이라이트 주석(/OC 레이어)을 넣는다",
        "%s (획 %d)" % (an, n_txt))
    chk(len([a for a in an if not is_ours(a[0])]) == 1, "F 다른 프로그램의 하이라이트 주석은 그대로", str(an))
    def yellow(get, w, h, k):
        """k 번째 줄(Delta = 우리 주석만 있는 줄) 띠 안의 **색 있는** 화소 수(펜 색이 무엇이든 — 글자는 검정, 바탕은 흰색)."""
        y0, y1 = int((120 + k * 48 - 14) / 842.0 * h), int((120 + k * 48 + 2) / 842.0 * h)
        n = 0
        for y in range(y0, y1):
            for x in range(int(80 / 595.0 * w), int(250 / 595.0 * w)):
                r, g, b = get(x, y)[:3]
                n += (max(r, g, b) - min(r, g, b) > 60)
        return n
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(A))
        img = pdf[0].render(scale=1).to_pil().convert("RGB")
        ny = yellow(lambda x, y: img.getpixel((x, y)), img.width, img.height, 3)
        chk(ny > 200, "F 다른 뷰어(pdfium)에 우리 하이라이트가 보인다(노랑 화소)", str(ny))
        pdf.close()
    except ImportError:
        print("SKIP - pypdfium2 없음")
    from viewer.pdf_doc import PdfDocument
    pdv = PdfDocument(str(A))
    pix = pdv.doc[0].get_pixmap(dpi=72)
    nq = yellow(pix.pixel, pix.width, pix.height, 3)
    pdv.close()
    chk(nq == 0, "F PolyPDF 화면 문서는 우리 주석을 그리지 않는다(레이어 끔 — 옆 파일 획과 두 번 아님)", str(nq))
    m0 = Path(A).stat().st_mtime_ns
    mw.bookmark_tree._op_save(str(A)); pump(800)
    chk(len([a for a in annots(A) if is_ours(a[0])]) == n_txt, "F 다시 저장해도 주석이 늘지 않는다", str(annots(A)))

    # ── G 다시 연 뒤 ──
    chk(wait_text(), "G 저장 뒤 텍스트 창이 다시 p.1")
    pump(200)
    want = {row_of[0], row_of[2], row_of[3], row_of[4], row_of[5]}
    chk(want <= hlr() and want <= pane_rows(), "G 저장해 다시 연 뒤에도 두 칸에 같은 줄", str((hlr(), pane_rows(), want)))

    # ── I 굽기 — 여러 줄 띠 ──
    bd = fitz.open(); bd.new_page(width=400, height=400)
    st2 = {"hl": True, "txt": True, "color": "#ffcc00", "alpha": 100, "h": 0.04,
           "bands": [[0.1, 0.9, 0.2, 0.04], [0.1, 0.5, 0.3, 0.04]],
           "points": [[0.1, 0.2], [0.5, 0.3]]}
    mw._bake_drawings_into_doc(bd, {0: [st2]})
    rects = [dr["rect"] for dr in bd[0].get_drawings() if dr.get("fill")]
    chk(len(rects) == 2, "I 평탄화·인쇄 굽기 — 여러 줄 하이라이트가 줄마다 사각형", str(rects))
    bd.close()
finally:
    shutil.rmtree(root, ignore_errors=True)

print("=== FAILURE (%d) ===" % len(fails) if fails else "ALL PASS")
sys.stdout.flush()
os._exit(1 if fails else 0)
