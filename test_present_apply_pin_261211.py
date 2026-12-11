# -*- coding: utf-8 -*-
"""발표 SOT §5 '화면 → 쪽 변환은 그릴 당시 렌더의 실제 변환으로'(261211-26).
쪽의 알려진 자리에 빨간 점을 찍은 PDF 를 실제 발표 창에 띄워, 화면에서 그 점을 찾아 그 위에서 실제 마우스 이벤트로 선을 긋고,
'선 남김' 이 본문에 넘기는 정규화 좌표(_normalized_strokes)가 점의 쪽 자리와 맞는지(±0.01) 본다.
  핀 끔 · 핀 고정 패널 · 상하 2분할 위·아래 반쪽 · 2분할+핀 · 크롭 10% · 좌우 2쪽+핀
수정 전 코드로 핀 고정·2분할·크롭이 실패(종전은 창 전체 폭에 쪽 전체를 맞춘 사각형으로 되돌렸다)."""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QPointF, QEvent
from PyQt6.QtGui import QMouseEvent
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer.widgets.presentation import PresentationWindow
from viewer.widgets.main_view import MV_DEFAULT_PENS

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_apply_pin_"))
MARKS = [(0.30, 0.20), (0.62, 0.80)]


def mk(name, w, h, pages=1):
    d = fitz.open()
    for _ in range(pages):
        pg = d.new_page(width=w, height=h)
        for mx, my in MARKS:
            pg.draw_rect(fitz.Rect(mx * w - 4, my * h - 4, mx * w + 4, my * h + 4), color=(1, 0, 0), fill=(1, 0, 0))
    p = tmp / name
    d.save(str(p)); d.close()
    return str(p)


def red_spots(pw):
    img = pw.grab().toImage()
    groups = []
    for y in range(img.height()):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            if c.red() > 200 and c.green() < 60 and c.blue() < 60:
                for g in groups:
                    if abs(g[0][0] - x) < 30 and abs(g[0][1] - y) < 30:
                        g.append((x, y)); break
                else:
                    groups.append([(x, y)])
    return [(sum(p[0] for p in g) / len(g), sum(p[1] for p in g) / len(g)) for g in groups]


def mev(t, x, y, b=Qt.MouseButton.LeftButton, bs=Qt.MouseButton.LeftButton):
    return QMouseEvent(t, QPointF(x, y), b, bs, Qt.KeyboardModifier.NoModifier)


def case(label, path, pin, crop=None, half=0, dual=False):
    pw = PresentationWindow(path, 0, None, pens=[dict(p) for p in MV_DEFAULT_PENS], line_mode=2,
                            side_panel=pin, side_pin=pin, side_text_resolver=(lambda *a, **k: []) if pin else None,
                            crop_resolver=(lambda p, pg: crop) if crop else None)
    pw.resize(1280, 720); pw.show()
    for _ in range(10):
        app.processEvents()
    if dual:
        pw.set_dual(True)
        for _ in range(5):
            app.processEvents()
    if half and pw._page_is_split():
        pw._split_half = 1
        pw._render(); app.processEvents()
    pw._set_pen(0); pw.set_line_mode(2)
    if pin:
        chk(pw._side_reserve() > 0, label + " — 핀 고정 패널이 자리를 차지함", pw._side_reserve())
    spots = red_spots(pw)
    chk(len(spots) >= 1, label + " — 화면에서 점을 찾음", len(spots))
    for sx, sy in spots:
        pw._strokes.clear()
        pw.mousePressEvent(mev(QEvent.Type.MouseButtonPress, sx, sy))
        for dx in range(5, 45, 5):
            pw.mouseMoveEvent(mev(QEvent.Type.MouseMove, sx + dx, sy))
        pw.mouseReleaseEvent(mev(QEvent.Type.MouseButtonRelease, sx + 40, sy, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
        n = pw._normalized_strokes()
        p0 = next(iter(n.values()))[0]["points"][0] if n else None
        ok = p0 is not None and min(abs(p0[0] - mx) + abs(p0[1] - my) for mx, my in MARKS) <= 0.02
        chk(ok, label + " — 선 남김 좌표가 쪽의 점 자리", ("(%.3f, %.3f)" % tuple(p0)) if p0 else None)
    pw._apply_on_exit = False
    pw.hide(); pw.deleteLater(); app.processEvents()


land = mk("land.pdf", 800, 450)
port = mk("port.pdf", 400, 600)
two = mk("two.pdf", 800, 450, pages=2)
case("가로 쪽 핀 끔", land, False)
case("가로 쪽 핀 고정", land, True)
case("세로 쪽 2분할 위", port, False)
case("세로 쪽 2분할 아래", port, False, half=1)
case("세로 쪽 2분할 위 + 핀", port, True)
case("세로 쪽 2분할 아래 + 핀", port, True, half=1)
case("가로 쪽 크롭 10%", land, False, crop=(10, 10, 10, 10))
case("좌우 2쪽 + 핀", two, True, dual=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
