# -*- coding: utf-8 -*-
"""261211-209: 발표(전체화면) 일부분 확대 — Ctrl+휠·끌어서 이동·Esc 원래 크기 (발표 SOT §4.3).

실제 휠·마우스·키 이벤트로 본다(검사 작성 SOT §14.7.2). 배율은 렌더가 기록한 쪽 → 화면 변환(`_page_xf`)으로 잰다.
A. Ctrl+휠: 마우스가 가리키던 쪽 자리가 그대로, 한 칸 1.15배, 위 끝 8배, 축소하면 1배(더 작아지지 않음), 쪽은 안 넘어감
B. 끌면 이동(선 안 그어짐·쪽 안 넘어감·빈 곳 안 생김) · 끌지 않은 누르기는 넘김
C. Esc 는 확대 중이면 원래 크기(창 열림), 다시 Esc 는 닫기 · 우클릭 항목 · 쪽을 넘기면 원래 크기 · Ctrl 뗀 뒤 남은 휠은 버림
D. 펜을 고르면 끌기는 그리기 — 확대해 그은 선이 저장(정규화)에서 쪽의 그 자리·굵기, 지우개도 그 자리
E. 밑줄(단어장·읽는 문장) 자리가 확대를 따라감 · 읽기는 확대로 안 보이는 줄 때문에 반쪽을 안 넘김
F. 배경에서 또렷하게 — 확대한 화면이 그 배율로 바로 그린 쪽과 같은 그림, 부탁하는 동안 메인 정지 짧음
H. 확대하기 전에 고른 펜·지우개·선 종류는 끌기를 바꾸지 않는다(261211-228) — 도구는 그대로, 확대한 뒤에 고르면 그리기
G. 상하 2분할(반쪽 안)·좌우 2쪽(함께)·사진·사진 두 장·바탕색 · 동영상·화면 숨기기에서는 안 함 · 자동 넘김은 쉼
수정 전 코드: Ctrl+휠이 아무 일도 하지 않아 A~G 실패.
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, QPointF, QRectF, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtGui import QContextMenuEvent, QImage, QWheelEvent
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_preszoom261220_%d" % os.getpid())
fails = []
import faulthandler; faulthandler.enable()
faulthandler.dump_traceback_later(60, exit=True)
CTRL, NOMOD, LEFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.NoModifier, Qt.MouseButton.LeftButton


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def spin(sec=0.05):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.005)


def until(fn, sec=15.0):
    t0 = time.time()
    while time.time() - t0 < sec:
        if fn():
            return True
        spin(0.02)
    return False


class _Wheel(QWheelEvent):
    ts = 0

    def timestamp(self):
        return self.ts


LAST = [0]


def wheel(w, dy, mods=CTRL, at=(700, 300), gap=None):
    at = QPoint(*at)
    ev = _Wheel(QPointF(at), QPointF(w.mapToGlobal(at)), QPoint(0, 0), QPoint(0, dy), Qt.MouseButton.NoButton, mods,
                Qt.ScrollPhase.NoScrollPhase, False)
    # gap = 앞 칸을 굴린 뒤 몇 ms 만에 굴렸나(처리가 늦어도 굴린 때는 그대로)
    ev.ts = LAST[0] = LAST[0] + gap if gap else int(time.perf_counter() * 1000) & 0xFFFFFFFF
    QApplication.sendEvent(w, ev)


def drag(w, a, b, n=6):
    QTest.mousePress(w, LEFT, NOMOD, QPoint(*a))
    for i in range(1, n + 1):
        p = QPoint(a[0] + (b[0] - a[0]) * i // n, a[1] + (b[1] - a[1]) * i // n)
        from PyQt6.QtGui import QMouseEvent
        from PyQt6.QtCore import QEvent
        QApplication.sendEvent(w, QMouseEvent(QEvent.Type.MouseMove, QPointF(p), QPointF(w.mapToGlobal(p)), Qt.MouseButton.NoButton, LEFT, NOMOD))
    QTest.mouseRelease(w, LEFT, NOMOD, QPoint(*b))


def xf(w, pg=None):
    return w._page_xf[w._page if pg is None else pg][0]


def at_page(w, pos, pg=None):
    """화면 자리 → 쪽 pt."""
    return xf(w, pg).inverted()[0].map(QPointF(*pos))


def near(a, b, tol=0.6):
    return abs(a.x() - b.x()) <= tol and abs(a.y() - b.y()) <= tol


def diff(img, ref):
    """두 그림의 화소 차 평균(0~255)."""
    from PIL import Image, ImageChops, ImageStat
    def pil(q):
        q = q.convertToFormat(QImage.Format.Format_RGB888)
        return Image.frombytes("RGB", (q.width(), q.height()), bytes(q.constBits().asarray(q.sizeInBytes())), "raw", "RGB", q.bytesPerLine())
    return sum(ImageStat.Stat(ImageChops.difference(pil(img), pil(ref))).mean) / 3


def sharp(w):
    z = getattr(w, "_zoom", None)
    return z is not None and until(lambda: not z._idle.isActive() and not z._todo and z._parts)


root = Path(tempfile.mkdtemp(prefix="preszoom261220_"))
wins = []
try:
    from viewer.widgets.presentation import PresentationWindow

    def make(path, page=0, size=(1200, 800), **kw):
        kw.setdefault("split_mode", False)
        w = PresentationWindow(str(path), page, None, **kw)
        w.resize(*size)
        w.show(); spin(0.1)
        w._hide_topbar()
        wins.append(w)
        return w

    land, port = root / "land.pdf", root / "port.pdf"
    d = fitz.open()
    for p in range(4):
        pg = d.new_page(width=900, height=600)
        for k in range(28):
            pg.insert_text((40, 30 + k * 20), "P%d line %02d " % (p, k) + "small table text 0123456789 " * 5, fontsize=8)
        pg.draw_rect(fitz.Rect(500, 200, 560, 240), color=(1, 0, 0), width=0.6)
    d.save(str(land)); d.close()
    d = fitz.open()
    for p in range(3):
        pg = d.new_page(width=600, height=900)
        for k in range(40):
            pg.insert_text((40, 30 + k * 21), "P%d line %02d " % (p, k) + "portrait text " * 8, fontsize=9)
    d.save(str(port)); d.close()

    # ---------- A ----------
    w = make(land)
    s0, at = xf(w).m11(), (700, 300)
    before = at_page(w, at)
    wheel(w, 120, at=at)
    chk(abs(xf(w).m11() / s0 - 1.15) < 1e-6, "A 한 칸 1.15배", xf(w).m11() / s0)
    for _ in range(5):
        wheel(w, 120, at=at)
    chk(xf(w).m11() / s0 > 2.2 and near(at_page(w, at), before), "A 마우스 자리 중심", (xf(w).m11() / s0, before, at_page(w, at)))
    chk(w._page == 0, "A 쪽 그대로")
    for _ in range(30):
        wheel(w, 120, at=at)
    chk(abs(xf(w).m11() / s0 - 8.0) < 1e-6, "A 위 끝 8배", xf(w).m11() / s0)
    for _ in range(40):
        wheel(w, -120, at=at)
    chk(abs(xf(w).m11() - s0) < 1e-9 and near(at_page(w, at), before, 1e-6), "A 축소 끝은 원래 크기·자리")
    for _ in range(9):
        wheel(w, 13, at=at)
    chk(abs(xf(w).m11() / s0 - 1.15 ** (117 / 120)) < 1e-6, "A 집기(작은 값)는 비례", xf(w).m11() / s0)
    QTest.keyClick(w, Qt.Key.Key_Escape)

    # ---------- B ----------
    for _ in range(6):
        wheel(w, 120, at=at)
    k, p0 = xf(w).m11(), at_page(w, at)
    drag(w, at, (600, 260))
    chk(near(at_page(w, (600, 260)), p0) and abs(xf(w).m11() - k) < 1e-9, "B 끌면 그 자리가 따라옴")
    chk(not w._strokes and w._page == 0 and w._cur_stroke is None, "B 선·넘김 없음")
    drag(w, (100, 100), (1190, 790)); drag(w, (100, 100), (1190, 790))
    r = xf(w).mapRect(QRectF(0, 0, 900, 600))
    chk(abs(r.left()) < 0.5 and abs(r.top()) < 0.5, "B 왼쪽 위 끝에서 멈춤(빈 곳 없음)", r)
    QTest.mouseClick(w, LEFT, NOMOD, QPoint(800, 400)); spin()
    chk(w._page == 1 and abs(xf(w).m11() - s0) < 1e-9, "B 누르기는 넘김 + 원래 크기", (w._page, xf(w).m11() / s0))

    # ---------- C ----------
    for _ in range(4):
        wheel(w, 120)
    QTest.keyClick(w, Qt.Key.Key_Right); spin()
    chk(w._page == 2 and abs(xf(w).m11() - s0) < 1e-9, "C 넘기면 원래 크기")
    w._go(1)
    for _ in range(4):
        wheel(w, 120)
    pg = w._page
    for _ in range(3):
        wheel(w, -120, NOMOD, gap=60); spin(0.03)
    chk(w._page == pg and xf(w).m11() > s0 * 1.5, "C Ctrl 뗀 직후 남은 휠은 버림", w._page)
    spin(0.5)
    wheel(w, -120, NOMOD); spin()
    chk(w._page == pg + 1 and abs(xf(w).m11() - s0) < 1e-9, "C 멈췄다 굴리면 종전대로 넘김", w._page)
    for _ in range(4):
        wheel(w, 120)

    seen = {}

    def pick():
        m = QApplication.activePopupWidget()
        if isinstance(m, QMenu):
            seen["names"] = [a.objectName() for a in m.actions()][:2]
            a = next((a for a in m.actions() if a.objectName() == "pres_zoom_reset_act"), None)
            if a is not None:
                a.trigger()
            m.close()
    QTimer.singleShot(250, pick)
    QApplication.sendEvent(w, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(600, 400), w.mapToGlobal(QPoint(600, 400))))
    chk(seen.get("names") == ["pres_zoom_reset_act", "pres_zoom_hand_act"] and abs(xf(w).m11() - s0) < 1e-9, "C 우클릭 '원래 크기로'", seen)
    for _ in range(4):
        wheel(w, 120)
    QTest.keyClick(w, Qt.Key.Key_Escape); spin()
    chk(w.isVisible() and abs(xf(w).m11() - s0) < 1e-9 and w._page == pg + 1, "C Esc 먼저 원래 크기(창 그대로)")
    QTest.keyClick(w, Qt.Key.Key_Escape); spin()
    chk(not w.isVisible(), "C 다시 Esc 는 닫기")

    # ---------- D ----------
    w = make(land, pens=[{"color": "#ff0000", "width": 6, "alpha": 100}], line_mode=2)
    for _ in range(8):
        wheel(w, 120, at=at)
    QTest.keyClick(w, Qt.Key.Key_1, CTRL | Qt.KeyboardModifier.ShiftModifier)
    a, b = (500, 300), (800, 420)
    pa, pb, z = at_page(w, a), at_page(w, b), xf(w).m11() / s0
    drag(w, a, b)
    st = (w._strokes.get(0) or [None])[0]
    chk(st is not None and w._page == 0, "D 펜을 고르면 끌기는 그리기")
    if st is not None and z > 1.5:
        img = w.grab().toImage()
        mid = img.pixelColor(650, 360)
        chk(mid.red() > 200 and mid.green() < 60, "D 선이 그은 자리에 보임", mid.name())
        tall = sum(1 for y in range(340, 381) if img.pixelColor(650, y).green() < 60 and img.pixelColor(650, y).red() > 180)
        chk(5 <= tall <= 9, "D 화면에서 펜 굵기 그대로", tall)
        n = w._normalized_strokes()[0][0]
        q0, q1 = n["points"][0], n["points"][-1]
        chk(abs(q0[0] * 900 - pa.x()) < 0.3 and abs(q0[1] * 600 - pa.y()) < 0.3 and abs(q1[0] * 900 - pb.x()) < 0.3
            and abs(q1[1] * 600 - pb.y()) < 0.3, "D 저장 자리 = 쪽의 그 자리", (q0, q1, pa, pb))
        chk(n["width"] == max(1, round(6 / z)), "D 저장 굵기", n["width"])
        QTest.keyClick(w, Qt.Key.Key_Escape)
        m = xf(w).map(QPointF((pa.x() + pb.x()) / 2, (pa.y() + pb.y()) / 2))
        c = w.grab().toImage().pixelColor(round(m.x()), round(m.y()))
        chk(c.red() > 180 and c.green() < 130, "D 원래 크기에서도 쪽의 같은 자리", c.name())
        for _ in range(8):
            wheel(w, 120, at=at)
        chk(w._zoom.hand, "D 새로 확대하면 다시 옮기기")
        w._set_eraser(0)
        m = xf(w).map(QPointF((pa.x() + pb.x()) / 2, (pa.y() + pb.y()) / 2))
        far = (int(m.x()), int(m.y()) + 60)
        drag(w, far, (far[0] + 8, far[1] + 8))
        chk(len(w._strokes[0]) == 1, "D 지우개 — 떨어진 곳은 안 지움")
        drag(w, (int(m.x()), int(m.y()) + 10), (int(m.x()), int(m.y()) - 10))
        chk(not w._strokes[0], "D 지우개 — 선 위는 지움")
        w._set_pen(0)
        w.set_line_mode(1, emit=True)
        drag(w, (400, 300), (700, 300))
        h = w._strokes[0][-1]
        chk(h.get("hl") and abs(w._zoom.view().map(QPointF(h["points"][0])).y() - 300) < 0.6, "D 하이라이트 띠도 누른 높이에")
    else:
        chk(False, "D 확대해 그린 선")
    w.close()

    # ---------- H ---------- 확대하기 전에 고른 도구 — 그래도 옮기기로 시작(261211-228)
    SH = CTRL | Qt.KeyboardModifier.ShiftModifier
    for name, choose in (("펜(Ctrl+Shift+1)", lambda w: QTest.keyClick(w, Qt.Key.Key_1, SH)), ("지우개", lambda w: w._set_eraser(0)),
                         ("선 종류", lambda w: w._cycle_line_mode())):
        w = make(land, pens=[{"color": "#ff0000", "width": 6, "alpha": 100}], line_mode=2)
        drag(w, (200, 500), (400, 520))                        # 원래 크기에서 그은 선 하나
        choose(w)
        tool = (w._tool, w._pen_active, w._line_mode)
        for _ in range(6):
            wheel(w, 120, at=at)
        p0, n0 = at_page(w, at), len(w._strokes.get(0) or [])
        drag(w, at, (600, 260))
        chk(n0 == 1 and near(at_page(w, (600, 260)), p0) and len(w._strokes.get(0) or []) == 1 and w._page == 0,
            "H 확대 전에 고른 %s — 끌면 옮기기" % name, (n0, p0, at_page(w, (600, 260)), len(w._strokes.get(0) or [])))
        QTest.keyClick(w, Qt.Key.Key_Escape)
        chk((w._tool, w._pen_active, w._line_mode) == tool, "H 고른 %s 는 그대로" % name, (tool, w._tool))
        if name.startswith("펜"):
            drag(w, (200, 600), (400, 620))
            chk(len(w._strokes.get(0) or []) == 2, "H 원래 크기에서는 앞서 고른 펜으로 그리기")
            for _ in range(6):
                wheel(w, 120, at=at)
            choose(w); drag(w, (500, 300), (700, 380))
            chk(len(w._strokes.get(0) or []) == 3, "H 확대한 뒤에 고르면 그리기")
            QTest.keyClick(w, Qt.Key.Key_Escape)
        w.close(); spin()

    # ---------- E ----------
    marks = {"marks": [(200.0, 100.0, 260.0, 112.0, "table", 1)], "tips": {"table": "표"}}
    w = make(land, vocab=True, vocab_resolver=lambda p, pg: marks)
    for _ in range(5):
        wheel(w, 120, at=(400, 200))
    r = w._vocab_boxes()
    want = xf(w).mapRect(QRectF(200, 100, 60, 12))
    chk(len(r) == 1 and r[0][3] == want and want.width() > 60 * s0 * 1.9, "E 단어장 밑줄이 확대를 따라감", (r, want))
    w.close()
    w = make(port, split_mode=True)
    wheel(w, 120, at=(600, 700)); [wheel(w, 120, at=(600, 700)) for _ in range(8)]
    s1 = xf(w).m11()
    w.read_mark(0, [(40.0, 40.0, 300.0, 52.0)]); spin()
    chk(w._split_half == 0 and abs(xf(w).m11() - s1) < 1e-9 and s1 > 4, "E 읽기 — 확대로 안 보이는 줄 때문에 반쪽을 안 넘김", (w._split_half, s1))

    # ---------- G1 상하 2분할 ----------
    for _ in range(3):
        drag(w, (100, 790), (110, 10))
    clip, full = w._page_xf[0][1], xf(w).mapRect(QRectF(0, 0, 600, 900))
    chk(full.bottom() > 820 and clip.bottom() >= 799, "G 2분할은 반쪽 안에서만 이동", (full, clip))
    QTest.keyClick(w, Qt.Key.Key_Right); spin()
    chk(w._page == 0 and w._split_half == 1 and xf(w).m11() < s1 / 3, "G 다른 반쪽으로 가면 원래 크기", (w._split_half, xf(w).m11()))
    w.close()

    # ---------- F ----------
    def ref(path, page, w, pg=None, mode=None):
        """확대 변환 그대로 쪽을 바로 그린 화면."""
        t = xf(w, pg)
        dd = fitz.open(str(path)); p = dd[page]
        pm = p.get_pixmap(matrix=fitz.Matrix(t.m11(), t.m22()), clip=fitz.Rect(-t.dx() / t.m11(), -t.dy() / t.m22(),
                          (w.width() - t.dx()) / t.m11(), (w.height() - t.dy()) / t.m22()), alpha=False)
        if mode:
            from viewer import page_color
            page_color.apply(pm, p, fitz.Matrix(t.m11(), t.m22()), mode)
        return QImage(pm.samples, pm.width, pm.height, pm.stride, QImage.Format.Format_RGB888).copy()

    def same(w, path, page, name, box=(100, 120, 900, 500), mode=None, lim=6.0):
        z = getattr(w, "_zoom", None)
        if z is None or not z.active:
            chk(False, name + " (확대 안 됨)"); return
        z._idle.stop(); z._parts = []; z.layer.update()
        soft = diff(w.grab().toImage().copy(*box), ref(path, page, w, mode=mode).copy(*box))
        z._idle.start()
        ok = sharp(w)
        z._hint.hide()
        got, want = w.grab().toImage(), ref(path, page, w, mode=mode)
        if os.environ.get("KEEP"):
            got.save(os.path.join(os.environ["KEEP"], "got_%s.png" % name[2:5].strip())); want.save(os.path.join(os.environ["KEEP"], "want_%s.png" % name[2:5].strip()))
        # 바로 그린 쪽은 화소 격자에 맞추느라 한 화소까지 밀릴 수 있다 — 가장 가까운 자리로
        d1, at_ = min((diff(got.copy(*box), want.copy(box[0] + i, box[1] + j, box[2], box[3])), (i, j)) for i in (-1, 0, 1) for j in (-1, 0, 1))
        chk(ok and d1 < lim and d1 < soft * 0.5, name, "조각 %s · 늘린 그림과 차 %.2f → %.2f %s" % (ok, soft, d1, at_))
    w = make(land)
    worst = 0.0
    for i in range(10):
        t0 = time.perf_counter(); wheel(w, 120, at=at); app.processEvents()
        worst = max(worst, time.perf_counter() - t0)
    same(w, land, 0, "F PDF — 그 배율로 바로 그린 것과 같음")
    chk(worst < 0.3, "F 휠 한 칸 메인 정지 짧음", "%.3f초" % worst)
    t0 = time.perf_counter(); gap = 0.0; last = t0
    drag(w, (700, 400), (500, 300))
    while time.perf_counter() - t0 < 1.0:
        app.processEvents(); n = time.perf_counter(); gap = max(gap, n - last); last = n; time.sleep(0.002)
    chk(gap < 0.3, "F 다시 그리는 동안 메인 정지 짧음", "%.3f초" % gap)
    z = getattr(w, "_zoom", None)
    proc = z._painter._proc if z is not None and z._painter is not None else None
    chk(proc is not None, "F 자식 프로세스에서 그림")
    w.close()
    chk(proc is not None and until(lambda: proc.poll() is not None, 5), "F 닫으면 자식도 끝남")

    # 저장 전 회전 — 발표 창이 연 문서와 같은 모양
    from viewer import page_rotate
    page_rotate.set_provider(lambda p: {0: 180} if Path(str(p)).name == "land.pdf" else {})
    w = make(land)
    page_rotate.set_provider(None)
    for _ in range(8):
        wheel(w, 120, at=at)
    if getattr(w, "_zoom", None) is not None:
        rot = root / "rot.pdf"
        dd = fitz.open(str(land)); dd[0].set_rotation(180); dd.save(str(rot)); dd.close()
        same(w, rot, 0, "F 저장 전 회전도 같은 모양")
    else:
        chk(False, "F 저장 전 회전도 같은 모양")
    w.close()
    w = make(land, page_color="sepia")
    for _ in range(8):
        wheel(w, 120, at=at)
    same(w, land, 0, "F 바탕색(세피아)도 같은 색", mode="sepia")
    w.close()

    # ---------- G2 좌우 2쪽 ----------
    w = make(land, dual_mode=True)
    a0, b0 = xf(w, 0).m11(), xf(w, 1).m11()
    for _ in range(6):
        wheel(w, 120, at=(600, 400))
    chk(xf(w, 0).m11() / a0 > 2.2 and abs(xf(w, 1).m11() / b0 - xf(w, 0).m11() / a0) < 1e-9, "G 좌우 2쪽이 함께 커짐")
    chk(sharp(w) and len(w._zoom._parts) == 2, "G 두 쪽 다 다시 그림")
    w.close()

    # ---------- G3 사진 ----------
    from PIL import Image, ImageDraw
    pics = []
    for i in range(3):
        im = Image.new("RGB", (3600, 2400), (200, 220, 255))
        dr = ImageDraw.Draw(im)
        for x in range(0, 3600, 24):
            dr.line((x, 0, x, 2400), fill=(20, 20, 60 + i * 60), width=6)
        for y in range(0, 2400, 40):
            dr.line((0, y, 3600, y), fill=(180, 40, 40), width=4)
        f = root / ("p%d.png" % i); im.save(str(f)); pics.append(str(f))
    from viewer import photo_doc
    photo_doc.preload(pics[0], 3600)
    w = make(pics[0], photo=True, sibling_list=lambda: pics)
    f0 = xf(w).m11()
    for _ in range(8):
        wheel(w, 120, at=at)
    chk(xf(w).m11() / f0 > 3, "G 사진도 확대")
    if getattr(w, "_zoom", None) is not None:
        t = xf(w)
        ok = sharp(w); w._zoom._hint.hide()
        box = (200, 200, 700, 400)
        src = Image.open(pics[0])
        c = [(box[0] - t.dx()) / t.m11(), (box[1] - t.dy()) / t.m22(), (box[0] + box[2] - t.dx()) / t.m11(), (box[1] + box[3] - t.dy()) / t.m22()]
        rr = src.resize((box[2], box[3]), Image.Resampling.LANCZOS, box=tuple(c))
        rq = QImage(rr.tobytes(), box[2], box[3], box[2] * 3, QImage.Format.Format_RGB888).copy()
        dv = diff(w.grab().toImage().copy(*box), rq)
        chk(ok and dv < 12, "G 사진 — 원본 화소로 또렷하게", "%s %.2f" % (ok, dv))
    w.close()
    w = make(pics[0], photo=True, sibling_list=lambda: pics, dual_mode=True)
    for _ in range(6):
        wheel(w, 120, at=(600, 400))
    chk(sharp(w) and len(w._zoom._parts) == 2, "G 사진 두 장 다 다시 그림")
    w.close()

    # ---------- G4 안 하는 곳 ----------
    w = make(land, auto_s=1)
    w._is_video_now = lambda: True
    wheel(w, 120); wheel(w, 120)
    chk(abs(xf(w).m11() - s0) < 1e-9, "G 동영상에서는 안 함")
    del w._is_video_now
    QTest.keyClick(w, Qt.Key.Key_0, CTRL); spin()
    tgt = w._covers.cover
    wheel(tgt, 120); spin()
    chk(abs(xf(w).m11() - s0) < 1e-9, "G 화면 숨기기에서는 안 함")
    QTest.keyClick(tgt, Qt.Key.Key_A); spin(0.1)
    wheel(w, 120); wheel(w, 120)
    pg = w._page
    spin(2.3)
    chk(w._page == pg and xf(w).m11() > s0 * 1.2, "G 자동 넘김은 확대하는 동안 쉼", (w._page, pg))
    QTest.keyClick(w, Qt.Key.Key_Escape)
    spin(1.4)
    chk(w._page == pg + 1, "G 원래 크기로 돌아오면 다시 넘김", w._page)
    w.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    for x in wins:
        try:
            x._apply_on_exit = False
            x.close()
        except Exception:
            pass
    spin(0.2)
    shutil.rmtree(root, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
