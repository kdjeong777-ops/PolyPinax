# -*- coding: utf-8 -*-
"""261203-13(텍스트 창 SOT §3.4): '스타일' 칸이 커서·선택이 놓인 줄의 스타일을 보인다.

사용자 지시(2026-12-03): "텍스트창의 '스타일'에 보여지는 스타일은 현재 선택한 단어나 문장의 스타일이 보여지도록 해.
즉, 일반적으로 '내용'". 결정: 선택이 여러 스타일에 걸치면 **빈칸**.

실제 TextPanel 에 실제 마우스 누름·Shift+누름·키(↓)로:
A 내용 줄을 누르면 칸이 '내용', 아래 크기 칸도 내용 크기
B 제목 줄을 누르면 칸이 '제목', 크기 칸도 제목 크기 — 칸이 따라가도 줄의 스타일·스타일 값은 그대로
C 키 ↓ 로 내용 줄로 옮기면 '내용'
D 제목~내용을 Shift+누름으로 고르면 빈칸 — 그때 크기를 바꿔도 어느 스타일도 바뀌지 않고, [스타일 적용]도 줄을 바꾸지 않는다
E 내용 줄만 고르고 칸에서 '제목' 을 골라 적용 → 그 줄들이 제목, 칸은 '제목' 그대로
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_style_follow_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "텍스트 창 스타일 칸", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


root = Path(tempfile.mkdtemp(prefix="polypdf_stylefollow_"))
try:
    import fitz
    from viewer import text_extract2 as tx
    from viewer.widgets.text_panel import TextPanel
    pdf = root / "doc.pdf"
    shutil.copy(Path(fx.text_pdf()), pdf)
    doc = fitz.open(str(pdf))
    rows = tx.page_lines(doc, str(pdf), 0, join_lines=False)
    doc.close()
    chk(len(rows) >= 4 and rows[0]["style"] == "title" and all(r["style"] == "body" for r in rows[1:]),
        "준비 — 첫 줄 제목, 나머지 내용", str([r["style"] for r in rows]))

    tp = TextPanel(); tp.resize(520, 760); tp.show(); pump(50)
    tp.btn_tr.setChecked(False); pump(20)
    tp.set_page(str(pdf), 0, rows); pump(100)
    st = tp.styles()
    st["title"]["size_pt"] = 20.0; st["body"]["size_pt"] = 11.0
    tp.set_styles(st); pump(50)
    te = tp.edit; vp = te.viewport()

    def click_line(i, mods=Qt.KeyboardModifier.NoModifier):
        blk = te.document().findBlockByNumber(i)
        c = te.textCursor(); c.setPosition(blk.position() + 1)
        r = te.cursorRect(c)
        QTest.mouseClick(vp, Qt.MouseButton.LeftButton, mods, r.center())
        pump(30)

    def combo():
        return tp.cmb_style.currentData() if tp.cmb_style.currentIndex() >= 0 else ""

    # ── A 내용 줄 ──
    click_line(2)
    chk(te.textCursor().blockNumber() == 2, "준비 — 누른 줄로 커서", str(te.textCursor().blockNumber()))
    chk(combo() == "body", "A 내용 줄을 누르면 칸이 '내용'", combo())
    chk(abs(tp.sp_size.value() - 11.0) < 0.01, "A 크기 칸도 내용 크기", str(tp.sp_size.value()))

    # ── B 제목 줄 ──
    click_line(0)
    chk(combo() == "title", "B 제목 줄을 누르면 칸이 '제목'", combo())
    chk(abs(tp.sp_size.value() - 20.0) < 0.01, "B 크기 칸도 제목 크기", str(tp.sp_size.value()))
    chk([r["style"] for r in tp.rows()] == [r["style"] for r in rows], "B 칸이 따라가도 줄의 스타일은 그대로",
        str([r["style"] for r in tp.rows()]))
    chk(tp.styles()["title"]["size_pt"] == 20.0 and tp.styles()["body"]["size_pt"] == 11.0,
        "B 칸이 따라가도 스타일 값은 그대로", str((tp.styles()["title"]["size_pt"], tp.styles()["body"]["size_pt"])))

    # ── C 키 ↓ ──
    te.setFocus(); pump(10)
    for _ in range(6):
        if te.textCursor().blockNumber() >= 1:
            break
        QTest.keyClick(te, Qt.Key.Key_Down); pump(20)
    chk(te.textCursor().blockNumber() >= 1 and combo() == "body", "C 키 ↓ 로 내용 줄 → '내용'",
        str((te.textCursor().blockNumber(), combo())))

    # ── D 섞인 선택 → 빈칸 ──
    click_line(0)
    click_line(2, Qt.KeyboardModifier.ShiftModifier)
    c = te.textCursor()
    chk(c.hasSelection() and te.document().findBlock(c.selectionStart()).blockNumber() == 0,
        "준비 — 제목~내용을 Shift+누름으로 골랐다", str((c.selectionStart(), c.selectionEnd())))
    chk(tp.cmb_style.currentIndex() == -1, "D 제목·내용이 섞이면 칸이 빈칸", combo())
    tp.sp_size.setValue(30.0); pump(30)
    chk(tp.styles()["title"]["size_pt"] == 20.0 and tp.styles()["body"]["size_pt"] == 11.0,
        "D 빈칸에서 크기를 바꿔도 어느 스타일도 바뀌지 않는다",
        str((tp.styles()["title"]["size_pt"], tp.styles()["body"]["size_pt"])))
    tp.apply_style_to_selection(); pump(30)
    chk([r["style"] for r in tp.rows()] == [r["style"] for r in rows], "D 빈칸에서 [스타일 적용]은 줄을 바꾸지 않는다",
        str([r["style"] for r in tp.rows()]))

    # ── E 내용 줄만 골라 '제목' 적용 ──
    click_line(1)
    click_line(2, Qt.KeyboardModifier.ShiftModifier)
    chk(combo() == "body", "E 내용 줄만 고르면 '내용'", combo())
    tp.cmb_style.setCurrentIndex(tp.cmb_style.findData("title")); pump(20)
    tp.apply_style_to_selection(); pump(30)
    chk([r["style"] for r in tp.rows()][:3] == ["title", "title", "title"], "E 고른 내용 줄이 제목이 된다",
        str([r["style"] for r in tp.rows()]))
    chk(combo() == "title", "E 적용 뒤 칸은 '제목' 그대로", combo())
    click_line(3)
    chk(combo() == "body", "E 다른 내용 줄을 누르면 다시 '내용'", combo())
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
