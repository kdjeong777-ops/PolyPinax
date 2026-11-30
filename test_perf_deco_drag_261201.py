# -*- coding: utf-8 -*-
"""261201-20 (편집 꾸밈 SOT §4.6.15, 응답성 SOT §6 '끄는 동안 마우스 이동마다'):
꾸밈 오버레이 — 끄는 동안 확정된 꾸밈은 한 번 그린 그림, 이동마다 지금 획만(그 둘레만) 다시.

A 획 많은 쪽에서 실제 마우스로 투명 펜을 끄는 동안(확정 획과 떨어진 곳) 이동 한 번에 확정 획을 다시 그리지 않음
  (수정 전: 이동마다 투명 확정 획 수만큼 `_paint_line_geom`)
B 투명 펜(같은 색·투명도 확정 획과 겹침)·하이라이트·불투명 펜·반투명 채움 도형·끄는 중 확대 —
  끄는 중 화면이 종전 그리기(DRAG_CACHE 끔)와 같다(픽셀)
C 손을 떼면 그려 둔 그림을 버린다, 새 획이 확정 목록에 들어간다
"""
import os, sys, json, tempfile, random, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
import numpy as np
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QPointF, QEvent, QStandardPaths, QCoreApplication
from PyQt6.QtGui import QMouseEvent, QImage

fails = []
def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra)
    if not c:
        fails.append(m)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_decodrag_"))
d = fitz.open(); pg = d.new_page(width=400, height=600); pg.insert_text((40, 80), "hello world")
d.save(str(tmp / "P.pdf")); d.close()
(tmp / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
    {"title": "P", "file": "P.pdf", "children": []}]}), encoding="utf-8")

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_decodrag_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "꾸밈 끌기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1100, 800); mw.show(); app.processEvents()
mw.open_folder(tmp); app.processEvents()
mw._on_bookmark_activated(mw.bookmark_tree.ordered_pdf_files()[0], 0); app.processEvents()
mv = mw._mv[0]
mv.set_draw_mode(True); app.processEvents()
pr = None
for _ in range(300):
    app.processEvents(); pr = mv._page_view_rect()
    if pr is not None:
        break
    time.sleep(0.02)
mv._position_draw_overlay()
ov = mv._draw_overlay

# 확정 획 — 위쪽 60% 에. 펜 3(#ffd400, 40) 과 같은 묶음·다른 묶음·불투명·하이라이트·반투명 도형
random.seed(7)
cols = [("#ffd400", 40), ("#a050ff", 40), ("#30a0ff", 60), ("#ff3030", 100)]
strokes = []
for i in range(80):
    c, a = cols[i % 4]
    x, y = random.uniform(0.1, 0.9), random.uniform(0.05, 0.55); pts = []
    for _k in range(25):
        x = min(.95, max(.05, x + random.uniform(-.02, .02)))
        y = min(.58, max(.03, y + random.uniform(-.02, .02)))
        pts.append([x, y])
    strokes.append({"color": c, "width": 10, "alpha": a, "points": pts})
for j in range(6):
    yc = 0.1 + j * 0.08
    strokes.append({"hl": True, "color": "#ffd400", "width": 3, "alpha": 100, "h": 0.02,
                    "points": [[0.15, yc], [0.8, yc]], "bands": [[0.15, 0.8, yc, 0.02]]})
strokes.append({"shape": "rect", "fill": "semi", "color": "#30a0ff", "width": 3, "alpha": 60,
                "rect": [0.3, 0.2, 0.6, 0.45], "cx": 0.3, "cy": 0.2, "r": 0.0, "rot": 0.0})
mv._page_strokes[:] = strokes
n_flat = sum(1 for s in strokes if not s.get("shape") and (s.get("hl") or s["alpha"] < 100))

vp = mv.view.viewport()
def send(t, x, y, b=Qt.MouseButton.LeftButton):
    QApplication.sendEvent(vp, QMouseEvent(t, QPointF(x, y), Qt.MouseButton.LeftButton, b,
                                           Qt.KeyboardModifier.NoModifier))
    app.processEvents()

def X(fx): return pr.left() + pr.width() * fx
def Y(fy): return pr.top() + pr.height() * fy

def as_arr(img):
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    b = img.constBits(); b.setsize(img.sizeInBytes())
    return np.frombuffer(bytes(b), dtype=np.uint8).reshape(img.height(), img.bytesPerLine())

def same_as_old(tag):
    """지금(끄는 중) 화면과 종전 그리기 화면을 비교."""
    new = as_arr(ov.grab().toImage())
    type(ov).DRAG_CACHE = False
    try:
        old = as_arr(ov.grab().toImage())
    finally:
        type(ov).DRAG_CACHE = True
    diff = np.abs(new.astype(np.int16) - old.astype(np.int16))
    mx = int(diff.max()); nbad = int((diff > 2).sum())
    chk(nbad == 0, f"B {tag}: 끄는 중 화면 = 종전 그리기", f"(최대 차 {mx}, 2 넘는 바이트 {nbad})")

# ── A: 확정 획과 떨어진 곳(아래)에서 투명 펜을 끄는 동안 다시 그리는 확정 획 수 ──
calls = {"n": 0}
orig_geom = ov._paint_line_geom
def counted(painter, st, prr, color):
    if st is not ov._cur:
        calls["n"] += 1
    return orig_geom(painter, st, prr, color)
ov._paint_line_geom = counted
mv.set_draw_line_mode(2); mv.set_draw_tool(("pen", 2)); app.processEvents()
send(QEvent.Type.MouseButtonPress, X(0.2), Y(0.8))
per_move = []
for k in range(1, 25):
    calls["n"] = 0
    send(QEvent.Type.MouseMove, X(0.2) + k * 6, Y(0.8) + (k % 5))
    ov.repaint()
    per_move.append(calls["n"])
later = per_move[3:]
print("확정 투명 획", n_flat, "· 이동마다 다시 그린 확정 획:", per_move)
chk(max(later) <= 2, "A 끄는 동안 이동마다 확정 획을 다시 그리지 않음", f"(최대 {max(later)}, 확정 투명 {n_flat})")
same_as_old("투명 펜(떨어진 곳)")
send(QEvent.Type.MouseButtonRelease, X(0.2) + 150, Y(0.8), Qt.MouseButton.NoButton)
ov._paint_line_geom = orig_geom
app.processEvents(); ov.repaint()
chk(getattr(ov, "_base", None) is None, "C 손을 떼면 그려 둔 그림을 버림")
chk(len(mv._page_strokes) == len(strokes) + 1, "C 새 획이 확정 목록에", f"n={len(mv._page_strokes)}")

# ── B: 겹치는 투명 펜(같은 묶음) — 확정 획 사이를 지나며, 중간에 확대 ──
send(QEvent.Type.MouseButtonPress, X(0.15), Y(0.15))
for k in range(1, 30):
    send(QEvent.Type.MouseMove, X(0.15) + k * 9, Y(0.15) + k * 7)
same_as_old("투명 펜(같은 묶음 획과 겹침)")
mv._zoom_by(1.15); app.processEvents()
for _ in range(30):
    app.processEvents()
pr = mv._page_view_rect(); mv._position_draw_overlay(); app.processEvents()
send(QEvent.Type.MouseMove, X(0.5), Y(0.4))
same_as_old("끄는 중 확대 뒤")
send(QEvent.Type.MouseButtonRelease, X(0.5), Y(0.4), Qt.MouseButton.NoButton)

# 하이라이트(모드 1)
mv.set_draw_line_mode(1); mv.set_draw_tool(("pen", 2)); app.processEvents()
send(QEvent.Type.MouseButtonPress, X(0.1), Y(0.26))
for k in range(1, 12):
    send(QEvent.Type.MouseMove, X(0.1) + k * 25, Y(0.26) + k * 4)
same_as_old("하이라이트")
send(QEvent.Type.MouseButtonRelease, X(0.6), Y(0.3), Qt.MouseButton.NoButton)

# 불투명 펜(자유곡선)
mv.set_draw_line_mode(2); mv.set_draw_tool(("pen", 0)); app.processEvents()
send(QEvent.Type.MouseButtonPress, X(0.2), Y(0.3))
for k in range(1, 20):
    send(QEvent.Type.MouseMove, X(0.2) + k * 12, Y(0.3) + (k % 4) * 5)
same_as_old("불투명 펜")
send(QEvent.Type.MouseButtonRelease, X(0.5), Y(0.3), Qt.MouseButton.NoButton)

# 반투명 채움 도형(투명 펜 색)
mv.set_draw_tool(("pen", 4)); mv._draw_kind = "shape"; mv._shape_kind = "rect"; mv._shape_fill = "semi"
app.processEvents()
send(QEvent.Type.MouseButtonPress, X(0.25), Y(0.1))
for k in range(1, 10):
    send(QEvent.Type.MouseMove, X(0.25) + k * 15, Y(0.1) + k * 12)
same_as_old("반투명 채움 도형")
send(QEvent.Type.MouseButtonRelease, X(0.5), Y(0.3), Qt.MouseButton.NoButton)

print("\n" + ("ALL PASS" if not fails else f"FAILS: {fails}"))
sys.stdout.flush()
os._exit(1 if fails else 0)
