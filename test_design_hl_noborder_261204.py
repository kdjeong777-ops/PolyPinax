# -*- coding: utf-8 -*-
"""261204-40(디자인 SOT §2.8.8): 본문 초록 강조(`select` — 텍스트 창 현재 줄·단어 클릭)에 테두리가 없다.

사용자 지시(2026-12-04) '초록색 하이라이트에서 테두리를 없게해' — 줄 상자 둘레에 진한 초록 선이 보였다.
실제 MainWindow 로 파일을 열고 실제 강조 함수(`MainView.highlight_word_rects`)로 칠한 뒤
A 장면에 놓인 상자의 펜이 '없음'
B 장면을 그림으로 그려 상자 둘레 픽셀이 안쪽 칠과 같은 옅은 초록(진한 선 없음)
C 네 스타일 모두 테두리 없음(`_HL_STYLES` 값)
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QRectF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtWidgets import QApplication, QGraphicsRectItem

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_hl_noborder_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "본문 강조 테두리", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


from viewer.widgets.main_view import MainView
for name, (bg, border) in MainView._HL_STYLES.items():
    chk(border is None, "C '%s' 스타일 테두리 없음" % name, str(border))

root = Path(tempfile.mkdtemp(prefix="polypdf_hlnb_"))
try:
    shutil.copy(fx.text_pdf(), root / "A.pdf")
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1400, 900); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mv = mw.main_view
    pg = mv._doc.doc.load_page(mv.current_page())
    pw, ph = float(pg.rect.width), float(pg.rect.height)
    # 글이 없는 아래 여백 — 픽셀이 칠과 테두리만 보이게
    rect = (pw * 0.2, ph * 0.90, pw * 0.6, ph * 0.93)
    mv.highlight_word_rects([rect], style="select", scroll=False, src="text_panel")
    pump(50)
    items = [it for it in mv._word_hl_items if isinstance(it, QGraphicsRectItem)]
    chk(len(items) == 1, "A 강조 상자 하나가 장면에", str(len(items)))
    if items:
        it = items[0]
        chk(it.pen().style() == Qt.PenStyle.NoPen, "A 강조 상자 펜 없음(테두리 없음)",
            str((it.pen().style(), it.pen().color().getRgb())))
        chk(it.brush().color().alpha() > 0, "A 칠은 남는다", str(it.brush().color().getRgb()))
        r = it.rect()
        pad = 4
        src = r.adjusted(-pad, -pad, pad, pad)
        img = QImage(int(src.width()), int(src.height()), QImage.Format.Format_ARGB32)
        img.fill(QColor(255, 255, 255))
        p = QPainter(img)
        mv.scene.render(p, QRectF(0, 0, img.width(), img.height()), src)
        p.end()
        cy = img.height() // 2
        inner = QColor(img.pixel(img.width() // 2, cy))
        # 왼·오른 끝 열과 위·아래 끝 줄 둘레(±1 px)의 가장 진한 픽셀
        edge = []
        for dx in (-1, 0, 1):
            for x in (pad + dx, img.width() - 1 - pad + dx):
                edge.append(QColor(img.pixel(x, cy)))
        for dy in (-1, 0, 1):
            for y in (pad + dy, img.height() - 1 - pad + dy):
                edge.append(QColor(img.pixel(img.width() // 2, y)))
        darkest = min(c.red() for c in edge)
        chk(darkest >= inner.red() - 8,
            "B 상자 둘레에 진한 선 없음(둘레 빨강 성분이 안쪽 칠보다 진하지 않음)",
            str((darkest, inner.getRgb())))
        chk(inner.blue() > inner.red() + 10, "B 안쪽은 옅은 파랑 칠(261204-48 — 종전 초록)", str(inner.getRgb()))
    mw.close(); pump(50)
finally:
    shutil.rmtree(root, ignore_errors=True)

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
