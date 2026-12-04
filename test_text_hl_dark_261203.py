# -*- coding: utf-8 -*-
"""261203-22·-23(텍스트 창 SOT §2·§6, 디자인 SOT §2.6·§2.8.4): 다크 하이라이트 대비 · 넓으면 도구 한 줄 · 단추 이름.

사용자 보고(2026-12-03): "다크모드에서 텍스트창 하이라이트시 문제"(노랑 바탕에 흰 글자),
"폭이 넓을 경우 스타일, 볼드, 자간, 줄간격, 표생략, 문장잇기를 한줄로", 'OCR 다시 읽기 → 재OCR', 'Word 저장 → 저장', 'PDF에 반영 → PDF 내부 저장'.

실제 TextPanel 에 실제 마우스 누름·[하이라이트] 누름·창 크기 바꿈으로, 그린 화면(viewport grab)의 픽셀로 잰다:
A 다크: 칠한 줄(현재 줄 아님)의 글자/바탕 대비 ≥ 4.5 (종전 흰 글자/노랑 ≈ 1.2)
B 다크: 칠한 줄에 커서를 두어 현재 줄 표시가 겹쳐도 대비 ≥ 4.5
C 밝은 테마도 칠한 줄 대비 ≥ 4.5
D 넓은 창: 자간·줄간격·표 생략·문장 잇기가 스타일 칸과 같은 줄(가운데 y), 칸이 잘리지 않음(제 폭) · 좁은 창: 둘째 줄로
E 다시 넓혔다 좁혀도 따라간다(한 줄/두 줄이 바뀔 때만 옮김)
F 단추 이름 — 재OCR · PDF 내부 저장 · 저장(풍선 도움말에 Word)
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from collections import Counter

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_hl_dark_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "텍스트 창 다크 하이라이트", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


def lum(c):
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def ratio(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


root = Path(tempfile.mkdtemp(prefix="polypdf_hldark_"))
try:
    import fitz
    from viewer import theme
    from viewer import text_extract2 as tx
    from viewer.widgets.text_panel import TextPanel
    pdf = root / "doc.pdf"
    shutil.copy(Path(fx.text_pdf()), pdf)
    doc = fitz.open(str(pdf))
    rows = tx.page_lines(doc, str(pdf), 0, join_lines=False)
    doc.close()
    chk(len(rows) >= 4, "준비 — 줄 넷 이상", str(len(rows)))

    def make_panel(w=520):
        tp = TextPanel(); tp.resize(w, 760); tp.show(); pump(50)
        tp.btn_tr.setChecked(False); pump(20)
        tp.set_page(str(pdf), 0, rows); pump(100)
        # 261204-6(SOT §6.1): 창은 본문 획을 얹으라고 알릴 뿐 — 앱 `_sync_text_hl` 자리에 '그 자리 줄을 칠한다' 를 잇는다
        #   261204-9: 신호는 `highlightToggled`(토글), 자리는 고른 낱말 띠 — 같은 글줄이면 그 줄
        from viewer.text_hl_map import same_line as _same_line
        tp.highlightToggled.connect(lambda _pg, rs, _tp=tp: _tp.set_hl_rows(
            _tp.hl_rows() | {i for i in range(_tp.row_count())
                             if any(_same_line(r, rr) for r in rs for rr in _tp.row_rects(i))}))
        return tp

    def click_line(tp, i):
        te = tp.edit
        blk = te.document().findBlockByNumber(i)
        c = te.textCursor(); c.setPosition(blk.position() + 1)
        QTest.mouseClick(te.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, te.cursorRect(c).center())
        pump(40)

    def highlight_line(tp, i):
        te = tp.edit
        blk = te.document().findBlockByNumber(i)
        c = te.textCursor()
        c.setPosition(blk.position()); c.setPosition(blk.position() + blk.length() - 1, c.MoveMode.KeepAnchor)
        te.setTextCursor(c); pump(20)
        QTest.mouseClick(tp.btn_hl, Qt.MouseButton.LeftButton); pump(40)

    def line_contrast(tp, i):
        """그린 화면에서 그 줄 글자 칸 — 가장 흔한 색(바탕) 대비 가장 먼 색(글자)."""
        te = tp.edit
        blk = te.document().findBlockByNumber(i)
        c = te.textCursor(); c.setPosition(blk.position())
        r0 = te.cursorRect(c)
        c.setPosition(blk.position() + max(1, blk.length() - 1))
        r1 = te.cursorRect(c)
        img = te.viewport().grab().toImage()
        x0, x1 = max(0, r0.left()), min(img.width() - 1, max(r1.right(), r0.left() + 40))
        y0, y1 = max(0, r0.top() + 1), min(img.height() - 1, r0.bottom() - 1)
        cols = Counter()
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                q = img.pixelColor(x, y)
                cols[(q.red(), q.green(), q.blue())] += 1
        if not cols:
            return 0.0, None, None
        bg = cols.most_common(1)[0][0]
        fg = max(cols, key=lambda k: ratio(k, bg))
        return ratio(fg, bg), bg, fg

    # ── 다크 ──
    theme.apply_app("dark"); pump(30)
    tp = make_panel()
    highlight_line(tp, 2)
    click_line(tp, 3)                                     # 현재 줄은 다른 줄
    r, bg, fg = line_contrast(tp, 2)
    print("  측정 대비 %.2f (바탕 %s · 글자 %s)" % (r, bg, fg))
    chk(r >= 4.5 and bg is not None and bg[0] > 200 and bg[1] > 200,
        "A 다크 — 칠한 줄 노랑 바탕 위 글자 대비 ≥ 4.5", "ratio=%.2f bg=%s fg=%s" % (r, bg, fg))
    click_line(tp, 2)                                     # 칠한 줄이 현재 줄
    r, bg, fg = line_contrast(tp, 2)
    print("  측정 대비 %.2f (바탕 %s · 글자 %s)" % (r, bg, fg))
    chk(r >= 4.5, "B 다크 — 현재 줄 표시가 겹쳐도 대비 ≥ 4.5", "ratio=%.2f bg=%s fg=%s" % (r, bg, fg))
    tp.close(); tp.deleteLater(); pump(20)

    # ── 밝음 ──
    theme.apply_app("light"); pump(30)
    tp = make_panel()
    highlight_line(tp, 2)
    click_line(tp, 3)
    r, bg, fg = line_contrast(tp, 2)
    print("  측정 대비 %.2f (바탕 %s · 글자 %s)" % (r, bg, fg))
    chk(r >= 4.5, "C 밝은 테마 — 칠한 줄 대비 ≥ 4.5", "ratio=%.2f bg=%s fg=%s" % (r, bg, fg))

    # ── 도구 줄 ──
    def cy(w):
        g = w.mapTo(tp, w.rect().center())
        return g.y()

    def same_row(a, b):
        return abs(cy(a) - cy(b)) <= 6

    def full_width(ws):
        return all(w.width() >= w.sizeHint().width() - 1 for w in ws)

    # 261204-31(SOT §2): 줄은 스타일 묶음(스타일 칸·표 생략·문장 잇기) + 그림 단추 묶음 — 좁으면 그림 단추 묶음이 아래 줄
    two = (tp.btn_ocr, tp.btn_hl, tp.btn_tr, tp.btn_word)
    tp.resize(1500, 760); pump(80)
    chk(all(same_row(tp.cmb_style, w) for w in two + (tp.cb_omit, tp.cb_join)) and full_width(two + (tp.cb_omit, tp.cb_join)),
        "D 넓은 창 — 표 생략·문장 잇기·그림 단추가 스타일 칸과 한 줄, 잘리지 않음",
        str([cy(w) for w in (tp.cmb_style,) + two]))
    tp.resize(430, 760); pump(80)
    chk(all(not same_row(tp.cmb_style, w) for w in two) and cy(tp.btn_ocr) > cy(tp.cmb_style),
        "D 좁은 창 — 그림 단추는 둘째 줄로", str([cy(w) for w in (tp.cmb_style,) + two]))
    need = tp.one_line_width() if hasattr(tp, "one_line_width") else 10 ** 6
    tp.resize(need + 2, 760); pump(80)
    ok_wide = all(same_row(tp.cmb_style, w) for w in two)
    tp.resize(max(300, need - 30), 760); pump(80)
    ok_narrow = all(not same_row(tp.cmb_style, w) for w in two)
    chk(ok_wide and ok_narrow, "E 문턱(실제 칸 폭 합 %d) 위·아래로 오가도 따라간다" % need, str((ok_wide, ok_narrow)))
    tp.resize(520, 760); pump(40)

    # ── 단추 이름 ──
    # 261204-8(SOT §2 '셋째 줄은 그림 단추'): 이름은 보이지 않고 접근 이름·풍선으로 — Word 저장도 'Word 저장'
    chk(tp.btn_ocr.accessibleName() == "재OCR" and tp.btn_apply.accessibleName() == "PDF 내부 저장"
        and tp.btn_word.accessibleName() == "Word 저장" and "Word" in tp.btn_word.toolTip()
        and all(b.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly for b in (tp.btn_ocr, tp.btn_apply, tp.btn_word)),
        "F 단추 이름(접근 이름) — 재OCR · PDF 내부 저장 · Word 저장, 그림만",
        str((tp.btn_ocr.accessibleName(), tp.btn_apply.accessibleName(), tp.btn_word.accessibleName(), tp.btn_word.toolTip())))
finally:
    shutil.rmtree(root, ignore_errors=True)

print("=== FAILURE (%d) ===" % len(fails) if fails else "ALL PASS")
sys.stdout.flush()
os._exit(1 if fails else 0)
