# -*- coding: utf-8 -*-
"""261205-9: 발표(전체화면) 휠 위아래 이동 · 띠 '우측 패널' (발표 SOT §3 휠·§6.5).

실제 휠 이벤트·실제 마우스 이동·누르기로 본다(검사 작성 SOT §14.7.2).
W. 휠 아래/위 = ↓/↑ — 보통 휠 한 칸 한 쪽, 넘긴 직후 칸은 버림, Ctrl+휠은 그대로, 터치패드 쓸기 한 번 = 한 쪽, 상하 2분할은 반쪽부터
S1. 띠 '우측 패널' 단추(기본 꺼짐) — 꺼져 있으면 오른쪽 끝에서도 안 펼치고 공급자도 안 부름, 누르면 켜짐·sidePanelChanged
S2. 켜면 오른쪽 끝에서 펼침, 기본 내용 '번역', '텍스트' 로 바꾸면 그 쪽 줄, 고른 것 기억(sideOptionsChanged)
S3. 핀 없으면 패널 밖으로 나가 잠시 뒤 접힘 · 핀이면 안 접히고 발표 화면이 패널 왼쪽 자리에(가리지 않음)
S4. 마우스 구역의 줄 — 2단 쪽 오른쪽 단 줄 위면 그 줄, 왼쪽 단이면 그 줄 · 상하 2분할은 보이는 반쪽의 줄만
S5. ‹ › 로 패널만 다음 쪽(발표 쪽 그대로) · 패널 줄을 누르면 발표 화면이 그 쪽으로 · 상하 2분할이면 그 줄이 보이는 반쪽으로
S6. 현재 줄이 바뀌면 발표 화면 그림도 바뀜(261205-24 링크 밑줄 — 종전 '표시 없음' 을 바꿈, 자세히는 test_present_side_mark_261205) · 패널 위 휠은 글 스크롤·끝까지 스크롤된 뒤는 다음 쪽(261205-28) · 패널은 NoFocus · 글 크기 단추
S7. 실제 공급 길 — PresentMixin._presentation_side_text(TextPageWorker·고침 얹기) / _presentation_side_vocab(단어장 행 → '단어 — 뜻')
수정 전 코드: 발표 창에 wheelEvent·우측 패널이 없어 W·S 모두 실패.
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, QPointF, QRect, QRectF, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_preswheelside261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def _perf_ms():
    return time.perf_counter() * 1000.0


class _Wheel(QWheelEvent):
    """OS 가 붙이는 이벤트 시각 — PyQt6 엔 setTimestamp 가 없어 timestamp() 를 바꾼다(검사 작성 SOT 함정 표)."""
    ts = 0

    def timestamp(self):
        return self.ts


def wheel(target, dy, mods=Qt.KeyboardModifier.NoModifier, at=QPoint(300, 300)):
    ev = _Wheel(QPointF(at), QPointF(target.mapToGlobal(at)), QPoint(0, 0), QPoint(0, dy),
                Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.NoScrollPhase, False)
    ev.ts = int(_perf_ms()) & 0xFFFFFFFF
    QApplication.sendEvent(target, ev)


root = Path(tempfile.mkdtemp(prefix="preswheelside261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow
    try:
        from viewer.widgets import pres_side_panel as SP
    except ImportError:                            # 수정 전 코드 — 패널 부품이 없다(휠 W 는 그래도 돌린다)
        SP = None

    # --- 가로 쪽 4장(2단: 왼쪽 단 L, 오른쪽 단 R) ---
    pa = root / "land.pdf"
    d = fitz.open()
    for p in range(4):
        pg = d.new_page(width=842, height=595)
        for k in range(6):
            pg.insert_text((60, 90 + k * 80), "P%dL%d left column" % (p, k), fontsize=20)
            pg.insert_text((470, 90 + k * 80), "P%dR%d right column" % (p, k), fontsize=20)
    d.save(str(pa)); d.close()
    # --- 세로 쪽 2장(상하 2분할): 위 TOP, 아래 BOT ---
    pb = root / "port.pdf"
    d = fitz.open()
    for p in range(2):
        pg = d.new_page(width=595, height=842)
        for k in range(3):
            pg.insert_text((60, 80 + k * 60), "P%dTOP%d" % (p, k), fontsize=22)
            pg.insert_text((60, 620 + k * 60), "P%dBOT%d" % (p, k), fontsize=22)
    d.save(str(pb)); d.close()

    tcalls, vcalls = [], []

    def rows_of(path, page0):
        dd = fitz.open(str(path)); pg = dd[int(page0)]
        rows = []
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                t = "".join(s["text"] for s in ln["spans"]).strip()
                if t:
                    rows.append({"text": t, "rect": tuple(ln["bbox"])})
        dd.close()
        return rows

    def text_resolver(path, page0, done):
        tcalls.append((Path(path).name, page0))
        rows = rows_of(path, page0)
        QTimer.singleShot(20, lambda: done(rows, True))          # 배경에서 오는 것처럼 — 나중에

    def vocab_resolver(path, page0):
        vcalls.append((Path(path).name, page0))
        if Path(path).name != "land.pdf":
            return None
        return [{"lemma": "column", "text": "column — 단", "rect": rows_of(path, page0)[1]["rect"]}]

    def open_pres(path, **kw):
        if SP is not None:                         # 수정 전 코드에는 이 인자가 없다 — W 만 돈다
            kw.setdefault("side_text_resolver", text_resolver)
            kw.setdefault("side_vocab_resolver", vocab_resolver)
        w = PresentationWindow(str(path), 0, None, **kw)
        w.resize(1280, 720); w.show(); spin(0.3)
        w._render(); spin(0.2)
        return w

    def row_screen(w, page0, text):
        key = (str(w._path), page0)
        for i, (t, r) in enumerate(w._side_rows.get(key) or []):
            if t.startswith(text):
                return i, w._page_xf[page0][0].mapRect(r)
        return None, None

    # ===== W. 휠 =====
    w = open_pres(pa)
    chk(w._page == 0, "W 준비 첫 쪽")
    wheel(w, -120); spin(0.3)
    chk(w._page == 1, "W 휠 아래 한 칸 = 다음 쪽", str(w._page))
    wheel(w, -120); spin(0.3)
    chk(w._page == 2, "W 한 칸 더 = 그다음 쪽", str(w._page))
    wheel(w, 120); spin(0.3)
    chk(w._page == 1, "W 휠 위 = 이전 쪽", str(w._page))
    wheel(w, -120); wheel(w, -120); spin(0.3)
    chk(w._page == 2, "W 넘긴 직후 들어온 칸은 버린다(입력 SOT §2.2 규칙 5)", str(w._page))
    wheel(w, -120, mods=Qt.KeyboardModifier.ControlModifier); spin(0.3)
    chk(w._page == 2, "W Ctrl+휠은 쪽을 넘기지 않는다", str(w._page))
    p0 = w._page
    for v in (12, 30, 55, 70, 60, 45, 30, 20, 12, 8, 5, 3, 2, 1):   # 터치패드 쓸기 한 번(작은 값·관성)
        wheel(w, -v); spin(0.012)
    spin(0.4)
    chk(w._page == p0 + 1, "W 터치패드 쓸기 한 번 = 한 쪽(한 손짓 한 걸음)", str((p0, w._page)))
    w.close(); spin(0.2)

    w = open_pres(pb)
    chk(w._page_is_split() and w._split_half == 0, "W 준비 세로 쪽 상하 2분할 상부")
    wheel(w, -120); spin(0.3)
    chk(w._page == 0 and w._split_half == 1, "W 상하 2분할: 휠 아래 = 하부(↓ 와 같다)", str((w._page, w._split_half)))
    wheel(w, -120); spin(0.3)
    chk(w._page == 1 and w._split_half == 0, "W 하부에서 한 칸 더 = 다음 쪽 상부", str((w._page, w._split_half)))
    w.close(); spin(0.2)

    # ===== S1. 단추·꺼짐 =====
    if SP is None:
        raise SystemExit("FAIL - 우측 패널 부품(pres_side_panel) 없음 — W FAIL %d" % len(fails))
    tcalls.clear(); vcalls.clear()
    w = open_pres(pa)
    b = getattr(w, "_tb_side", None)
    chk(b is not None and not b.isChecked(), "S1 띠에 '우측 패널' 단추, 기본 꺼짐")
    sp = getattr(w, "_side", None)
    QTest.mouseMove(w, QPoint(w.width() - 2, 360)); spin(0.3)
    chk(sp is not None and not sp.isVisible() and not tcalls and not vcalls,
        "S1 꺼져 있으면 오른쪽 끝에서도 안 펼치고 공급자도 안 부름", str((tcalls, vcalls)))
    got = []
    w.sidePanelChanged.connect(got.append)
    w._show_topbar(); spin(0.1)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton); spin(0.1)
    chk(got == [True] and w._side_on, "S1 단추를 누르면 켜짐·sidePanelChanged(True)", str(got))
    w._hide_topbar()

    # ===== S2. 펼침·내용 =====
    opts = []
    w.sideOptionsChanged.connect(opts.append)
    QTest.mouseMove(w, QPoint(w.width() // 2, 400)); spin(0.05)
    QTest.mouseMove(w, QPoint(w.width() - 2, 400)); spin(0.4)
    chk(sp.isVisible() and sp.geometry().right() >= w.width() - 2 and sp.width() >= 240,
        "S2 오른쪽 끝으로 가면 패널이 오른쪽에 펼쳐짐", str(sp.geometry()))
    chk(sp.kind() == "translate" and sp._kind_btns["translate"].isChecked(), "S2 기본 내용은 번역(사용자 결정)")
    chk(("land.pdf", 0) in tcalls and sp.page() == 0, "S2 지금 쪽 줄을 받음", str(tcalls))
    QTest.mouseClick(sp._kind_btns["text"], Qt.MouseButton.LeftButton); spin(0.2)
    txt = sp.text_view.toPlainText()
    chk(sp.kind() == "text" and "P0L0" in txt and "P0R5" in txt, "S2 '텍스트' — 그 쪽 줄이 패널에", txt[:80])
    chk(opts and opts[-1].get("kind") == "text", "S2 고른 내용을 기억(sideOptionsChanged)", str(opts))
    QTest.mouseClick(sp._kind_btns["vocab"], Qt.MouseButton.LeftButton); spin(0.2)
    chk("column — 단" in sp.vocab_view.toPlainText(), "S2 '단어장' — 그 쪽 단어·뜻", sp.vocab_view.toPlainText())
    QTest.mouseClick(sp._kind_btns["text"], Qt.MouseButton.LeftButton); spin(0.1)

    # ===== S3. 접힘·핀 =====
    QTest.mouseMove(w, QPoint(200, 400)); spin(SP.SIDE_HIDE_MS / 1000.0 + 0.4)
    chk(not sp.isVisible(), "S3 핀 없으면 패널 밖으로 나가 잠시 뒤 접힘")
    QTest.mouseMove(w, QPoint(w.width() - 2, 400)); spin(0.3)
    QTest.mouseClick(sp._b_pin, Qt.MouseButton.LeftButton); spin(0.3)
    chk(sp.pinned() and opts and opts[-1].get("pin") is True, "S3 핀 켜짐·기억", str(opts[-1:]))
    QTest.mouseMove(w, QPoint(200, 400)); spin(SP.SIDE_HIDE_MS / 1000.0 + 0.4)
    chk(sp.isVisible(), "S3 핀이면 밖으로 나가도 안 접힘")
    clip = w._page_xf[0][1]
    chk(clip.right() <= w.width() - sp.width() + 1, "S3 핀이면 발표 화면이 패널 왼쪽 자리에(가리지 않음)",
        str((clip, w.width(), sp.width())))

    # ===== S4. 마우스 구역 =====
    spin(0.2)
    i_r2, r_r2 = row_screen(w, 0, "P0R2")
    i_l4, r_l4 = row_screen(w, 0, "P0L4")
    chk(i_r2 is not None and i_l4 is not None, "S4 준비 줄 자리")
    if i_r2 is not None:
        QTest.mouseMove(w, r_r2.center().toPoint()); spin(0.2)
        chk(sp.current() == i_r2, "S4 오른쪽 단 줄 위 → 그 줄이 패널 현재 줄", str((sp.current(), i_r2)))
        QTest.mouseMove(w, r_l4.center().toPoint() + QPoint(0, 3)); spin(0.2)
        chk(sp.current() == i_l4, "S4 왼쪽 단 줄 위 → 그 줄", str((sp.current(), i_l4)))

    # ===== S6. 현재 줄 링크 밑줄(261205-24 — 종전 '표시 없음') =====
    area = QRect(0, 0, w.width() - sp.width(), w.height())
    QTest.mouseMove(w, QPoint(5, 5)); spin(0.15)
    w._hide_topbar(); spin(0.1)
    img_a = w.grab(area).toImage()
    sp.set_current(i_r2 if i_r2 is not None else 3); spin(0.1)
    img_b = w.grab(area).toImage()
    chk(img_a != img_b, "S6 패널 현재 줄이 바뀌면 발표 화면에 링크 밑줄(261205-24)")
    pg0 = w._page
    sb = sp.text_view.verticalScrollBar()
    if sb.maximum() > 0:
        sb.setValue(0); spin(0.05)
        wheel(sp.text_view.viewport(), -120, at=QPoint(20, 20)); spin(0.2)
        chk(w._page == pg0, "S6 패널 위 휠은 글을 스크롤(끝이 아니면 쪽 그대로)", str(w._page))
    sb.setValue(sb.maximum()); spin(0.05)
    wheel(sp.text_view.viewport(), -120, at=QPoint(20, 20)); spin(0.3)
    chk(w._page == pg0 + 1, "S6 글이 끝까지 스크롤된 뒤 휠 아래는 다음 쪽(261205-28)", str((pg0, w._page)))
    w._go(pg0); spin(0.3)                     # 아래 S5 를 위해 제자리로
    chk(sp.text_view.focusPolicy() == Qt.FocusPolicy.NoFocus and sp._b_pin.focusPolicy() == Qt.FocusPolicy.NoFocus,
        "S6 패널 글 칸·단추는 NoFocus(방향키는 발표 창)")
    f0 = sp.font_pt()
    QTest.mouseClick(sp._b_big, Qt.MouseButton.LeftButton); spin(0.1)
    chk(sp.font_pt() == f0 + SP.SIDE_FONT_STEP and sp.text_view.font().pointSize() == f0 + SP.SIDE_FONT_STEP
        and opts[-1].get("font") == f0 + SP.SIDE_FONT_STEP, "S6 글자 크게 — 패널 글 크기·기억", str((f0, sp.font_pt())))
    QTest.mouseClick(sp._b_small, Qt.MouseButton.LeftButton); spin(0.1)
    chk(sp.font_pt() == f0, "S6 글자 작게")

    # ===== S5. 넘겨 보기·누르기 =====
    QTest.mouseClick(sp._b_next, Qt.MouseButton.LeftButton); spin(0.3)
    chk(sp.page() == 1 and w._page == 0, "S5 › 로 패널만 다음 쪽(발표 쪽 그대로)", str((sp.page(), w._page)))
    chk("P1L0" in sp.text_view.toPlainText(), "S5 패널에 다음 쪽 글", sp.text_view.toPlainText()[:40])

    def click_block(view, n):
        blk = view.document().findBlockByNumber(n)
        r = view.document().documentLayout().blockBoundingRect(blk)
        y = int(r.top() + r.height() / 2) - view.verticalScrollBar().value()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(12, y))

    rows1 = [t for t, _r in w._side_rows[(str(pa), 1)]]
    n3 = next(i for i, t in enumerate(rows1) if t.startswith("P1R3"))
    click_block(sp.text_view, n3); spin(0.3)
    chk(w._page == 1, "S5 패널 줄을 누르면 발표 화면이 그 쪽으로", str(w._page))
    chk(sp.current() == n3, "S5 누른 줄이 패널 현재 줄로 남음", str((sp.current(), n3)))
    w.close(); spin(0.2)

    # 상하 2분할 + 핀으로 다시 열기 — 보이는 반쪽 줄만, 누르면 그 반쪽으로
    w = open_pres(pb, side_panel=True, side_kind="text", side_pin=True)
    sp = w._side
    spin(0.3)
    chk(sp.isVisible() and sp.pinned() and sp.kind() == "text", "S4 핀·내용 기억대로 펼친 채 열림")
    rows0 = [t for t, _r in w._side_rows.get((str(pb), 0)) or []]
    QTest.mouseMove(w, QPoint(5, w.height() - 5)); spin(0.2)
    cur = rows0[sp.current()] if 0 <= sp.current() < len(rows0) else ""
    chk(w._split_half == 0 and "TOP" in cur, "S4 상하 2분할 상부 — 보이는 반쪽의 줄만", cur)
    nb = next(i for i, t in enumerate(rows0) if t.startswith("P0BOT1"))
    click_block(sp.text_view, nb); spin(0.3)
    chk(w._page == 0 and w._split_half == 1, "S5 상부에서 아래 줄을 누르면 그 줄이 보이는 하부로", str((w._page, w._split_half)))
    QTest.mouseMove(w, QPoint(5, w.height() - 5)); spin(0.2)
    cur = rows0[sp.current()] if 0 <= sp.current() < len(rows0) else ""
    chk("BOT" in cur, "S4 하부에선 하부 줄", cur)
    w.close(); spin(0.2)

    # ===== S7. 실제 공급 길 =====
    from viewer.present_controller import PresentMixin

    class _Host:
        _present = None
        main_view = None
        text_panel = None
        _index_workers = None
        _thread_keep = []
        _text_force_ocr = set()

        def _ocr_page_text(self, path, page):
            return ""

        def _ocr_page_words(self, path, page):
            return []

        def _ocr_page_dpi(self, path, page):
            return 0

        def _text_store(self):
            from viewer.text_fix_store import store
            return store()

    for name in ("_pres_side_doc", "_pres_side_ocr_words", "_presentation_side_text", "_presentation_side_vocab",
                 "_pres_side_start", "_pres_side_next", "_pres_side_cancel"):     # 뒤 셋은 261205-18(일꾼 하나)
        if hasattr(PresentMixin, name):
            setattr(_Host, name, getattr(PresentMixin, name))
    from viewer.app import MainWindow as _MW          # 261205-32: 일꾼 인자 도우미는 앱 한 곳(텍스트 창과 공용)
    for name in ("_text_page_worker_args", "_ocr_words_in"):
        if hasattr(_MW, name):
            setattr(_Host, name, getattr(_MW, name))
    h = _Host()
    w = open_pres(pa)
    h._present = w
    out = []
    h._presentation_side_text(str(pa), 2, lambda rows, remember: out.append((rows, remember)))
    t0 = time.time()
    while not out and time.time() - t0 < 20:
        spin(0.05)
    texts = [r.get("text", "") for r in (out[0][0] if out else [])]
    chk(out and any("P2L3" in t for t in texts) and all(r.get("rect") for r in out[0][0]) and out[0][1] is True,
        "S7 _presentation_side_text — 배경 TextPageWorker 가 그 쪽 줄·자리를 줌", str(texts[:4]))

    class _Panel:
        def filter_rows(self, rows):
            return [r for r in rows if r.get("lemma") != "skip"]

        def tip_html(self, r):
            return "<b>%s</b><br>뜻: %s" % (r["lemma"], r["lemma"].upper())

    class _Store:
        def vocab_count(self, fkey):
            return 2

    h._study_pdf = str(pa)
    h.study_panel = _Panel()
    h._study_get_store = lambda: _Store()
    h._study_page_rows = lambda st, fkey, page: ([{"lemma": "alpha"}, {"lemma": "skip"}], {})
    h._study_page_rects = lambda page, rows, tr: [(1, 2, 3, 4, "alpha"), (5, 6, 7, 8, "alpha"), (9, 9, 9, 9, "skip")]
    v = h._presentation_side_vocab(str(pa), 0)
    chk(v and len(v) == 1 and v[0]["lemma"] == "alpha" and v[0]["rect"] == (1, 2, 3, 4)
        and v[0]["text"].startswith("alpha — ") and "ALPHA" in v[0]["text"],
        "S7 _presentation_side_vocab — 거른 행·첫 자리·'단어 — 뜻' 한 줄", str(v))
    chk(h._presentation_side_vocab(str(pb), 0) is None, "S7 단어장을 보는 PDF 가 아니면 None")
    w.close(); spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
