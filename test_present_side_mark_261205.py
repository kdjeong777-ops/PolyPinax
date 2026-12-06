# -*- coding: utf-8 -*-
"""261205-24: 발표 우측 패널 — 현재 줄 링크 밑줄 · 핀 고정 때 상하 2분할 위아래 빈 공간 없음 (발표 SOT §6.5).

실제 마우스 이동·단추 누르기·키로 보고, 판정은 그린 화면 픽셀·쪽 변환으로 한다(검사 작성 SOT §14.7.2).
M1. 패널(핀) 현재 줄 = 마우스 아래 줄 → 그 줄 바로 아래 파랑 밑줄 픽셀, 다른 줄로 옮기면 밑줄도 옮김
M2. 이은 줄(rects 둘)은 글줄마다 밑줄
M3. ‹ › 로 패널이 다른 쪽을 보면 발표 화면에 밑줄 없음 · 패널이 접히면 없음
F1. 핀 고정 + 상하 2분할: 위 반쪽은 쪽 맨 위가 화면 위에, 아래 반쪽은 쪽 끝이 화면 아래에 — 위아래 검은 빈 공간 없음
F2. 핀을 풀면 종전 반쪽 높이(§4 그대로)
수정 전 코드: 밑줄을 긋지 않고(261205-9 '표시 없음'), 핀 고정 반쪽은 위아래가 비어 M·F1 실패.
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
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pressidemark261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def is_blue(c):
    """하이퍼링크 파랑(#1565c0) 근처 — 검은 글·흰 바탕·회색 겹침 띠와 구별."""
    return c.blue() > 150 and c.blue() - c.red() > 80 and c.blue() - c.green() > 40


def blue_near(img, x0, x1, y0, y1):
    n = 0
    for y in range(max(0, int(y0)), min(img.height(), int(y1) + 1)):
        for x in range(max(0, int(x0)), min(img.width(), int(x1) + 1), 2):
            if is_blue(img.pixelColor(x, y)):
                n += 1
    return n


def blue_all(img):
    return blue_near(img, 0, img.width() - 1, 0, img.height() - 1)


root = Path(tempfile.mkdtemp(prefix="pressidemark261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow
    from viewer.widgets import pres_side_panel as SP

    # --- 가로 쪽 2장(2단) ---
    pa = root / "land.pdf"
    d = fitz.open()
    for p in range(2):
        pg = d.new_page(width=842, height=595)
        for k in range(6):
            pg.insert_text((60, 90 + k * 80), "P%dL%d left column" % (p, k), fontsize=20)
            pg.insert_text((470, 90 + k * 80), "P%dR%d right column" % (p, k), fontsize=20)
    d.save(str(pa)); d.close()
    # --- 낮은 세로 쪽(상하 2분할 — 줄어든 폭에 폭 맞춤하면 반쪽이 화면보다 낮다) ---
    pb = root / "port.pdf"
    d = fitz.open()
    for p in range(2):
        pg = d.new_page(width=595, height=700)
        pg.draw_rect(fitz.Rect(0, 0, 595, 700), color=None, fill=(1, 1, 1))
        pg.insert_text((60, 40), "P%dTOP" % p, fontsize=22)
        pg.insert_text((60, 680), "P%dBOT" % p, fontsize=22)
    d.save(str(pb)); d.close()

    def rows_of(path, page0):
        dd = fitz.open(str(path)); pg = dd[int(page0)]
        rows = []
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                t = "".join(s["text"] for s in ln["spans"]).strip()
                if t:
                    rows.append({"text": t, "rect": tuple(ln["bbox"])})
        dd.close()
        # 이은 줄 하나: 왼쪽 단 L0 + L1 (텍스트 창 '줄 잇기' — rects 에 원래 줄 둘)
        i0 = next((i for i, r in enumerate(rows) if r["text"].startswith("P%dL0" % page0)), None)
        i1 = next((i for i, r in enumerate(rows) if r["text"].startswith("P%dL1" % page0)), None)
        if i0 is not None and i1 is not None:
            a, b = rows[i0]["rect"], rows[i1]["rect"]
            j = {"text": rows[i0]["text"] + " " + rows[i1]["text"],
                 "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])),
                 "rects": [a, b]}
            rows = [r for k, r in enumerate(rows) if k not in (i0, i1)] + [j]
        return rows

    def text_resolver(path, page0, done):
        rows = rows_of(path, page0)
        QTimer.singleShot(20, lambda: done(rows, True))

    def open_pres(path, **kw):
        kw.setdefault("side_text_resolver", text_resolver)
        kw.setdefault("side_vocab_resolver", lambda p, g: None)
        w = PresentationWindow(str(path), 0, None, **kw)
        w.resize(1280, 720); w.show(); spin(0.3)
        w._render(); spin(0.3)
        return w

    def row_screen(w, page0, text):
        for i, (t, r) in enumerate(w._side_rows.get((str(w._path), page0)) or []):
            if t.startswith(text):
                return i, w._page_xf[page0][0].mapRect(r)
        return None, None

    def page_img(w):
        sp = w._side
        w._hide_topbar(); spin(0.1)
        return w.grab(QRect(0, 0, w.width() - (sp.width() if sp.isVisible() else 0), w.height())).toImage()

    # ===== M. 링크 밑줄 =====
    w = open_pres(pa, side_panel=True, side_kind="text", side_pin=True)
    sp = w._side
    spin(0.3)
    chk(sp.isVisible() and sp.pinned(), "M 준비 — 핀 고정 패널이 펼친 채 열림")
    i_r2, r_r2 = row_screen(w, 0, "P0R2")
    i_r4, r_r4 = row_screen(w, 0, "P0R4")
    chk(i_r2 is not None and i_r4 is not None, "M 준비 줄 자리")
    if i_r2 is not None and i_r4 is not None:
        QTest.mouseMove(w, r_r2.center().toPoint()); spin(0.25)
        chk(sp.current() == i_r2, "M1 준비 — 마우스 아래 줄이 패널 현재 줄", str((sp.current(), i_r2)))
        img = page_img(w)
        under = blue_near(img, r_r2.left() + 4, r_r2.right() - 4, r_r2.bottom() - 1, r_r2.bottom() + 6)
        chk(under > 20, "M1 현재 줄 바로 아래 파랑 밑줄", str(under))
        other = blue_near(img, r_r4.left() + 4, r_r4.right() - 4, r_r4.bottom() - 1, r_r4.bottom() + 6)
        chk(other == 0, "M1 다른 줄 아래에는 밑줄 없음", str(other))
        above = blue_near(img, r_r2.left() + 4, r_r2.right() - 4, r_r2.top() + 2, r_r2.bottom() - 3)
        chk(above == 0, "M1 글 위는 칠하지 않음(밑줄만)", str(above))
        QTest.mouseMove(w, r_r4.center().toPoint()); spin(0.25)
        img = page_img(w)
        chk(blue_near(img, r_r4.left() + 4, r_r4.right() - 4, r_r4.bottom() - 1, r_r4.bottom() + 6) > 20
            and blue_near(img, r_r2.left() + 4, r_r2.right() - 4, r_r2.bottom() - 1, r_r2.bottom() + 6) == 0,
            "M1 다른 줄로 옮기면 밑줄도 옮김")

    # M2. 이은 줄 — 글줄마다
    key = (str(pa), 0)
    rows = w._side_rows.get(key) or []
    ij = next((i for i, (t, _r) in enumerate(rows) if t.startswith("P0L0") and "P0L1" in t), None)
    chk(ij is not None, "M2 준비 이은 줄")
    if ij is not None:
        a = rows_of(pa, 0)[-1]["rects"]
        t = w._page_xf[0][0]
        s0 = t.mapRect(QRectF(a[0][0], a[0][1], a[0][2] - a[0][0], a[0][3] - a[0][1]))
        s1 = t.mapRect(QRectF(a[1][0], a[1][1], a[1][2] - a[1][0], a[1][3] - a[1][1]))
        QTest.mouseMove(w, s1.center().toPoint()); spin(0.25)
        chk(sp.current() == ij, "M2 준비 — 이은 줄이 현재 줄", str((sp.current(), ij)))
        img = page_img(w)
        b0 = blue_near(img, s0.left() + 4, s0.right() - 4, s0.bottom() - 1, s0.bottom() + 6)
        b1 = blue_near(img, s1.left() + 4, s1.right() - 4, s1.bottom() - 1, s1.bottom() + 6)
        gap = blue_near(img, s0.left() + 4, s0.right() - 4, s0.bottom() + 10, s1.top() - 4)
        chk(b0 > 20 and b1 > 20 and gap == 0, "M2 이은 줄은 글줄마다 밑줄(사이는 칠하지 않음)", str((b0, b1, gap)))

    # M3. 다른 쪽을 보면 없음 · 접히면 없음
    QTest.mouseClick(sp._b_next, Qt.MouseButton.LeftButton); spin(0.3)
    chk(sp.page() == 1 and w._page == 0, "M3 준비 — 패널만 다음 쪽", str((sp.page(), w._page)))
    sp.set_current(0); spin(0.1)
    chk(blue_all(page_img(w)) == 0, "M3 패널이 다른 쪽을 보면 발표 화면에 밑줄 없음")
    QTest.mouseMove(w, r_r2.center().toPoint() if r_r2 is not None else QPoint(300, 300)); spin(0.3)   # 발표 화면으로 — 다시 따라감
    QTest.mouseClick(sp._b_prev, Qt.MouseButton.LeftButton); spin(0.3)
    QTest.mouseMove(w, r_r2.center().toPoint() if r_r2 is not None else QPoint(300, 300)); spin(0.3)
    chk(blue_all(page_img(w)) > 0, "M3 준비 — 다시 이 쪽이면 밑줄")
    QTest.mouseClick(sp._b_pin, Qt.MouseButton.LeftButton); spin(0.2)
    QTest.mouseMove(w, QPoint(200, 400)); spin(SP.SIDE_HIDE_MS / 1000.0 + 0.5)
    chk(not sp.isVisible(), "M3 준비 — 핀 풀고 밖으로 나가 접힘")
    chk(blue_all(page_img(w)) == 0, "M3 패널이 접히면 밑줄 없음")
    w.close(); spin(0.2)

    # ===== F. 핀 고정 상하 2분할 — 위아래 빈 공간 없음 =====
    w = open_pres(pb, side_panel=True, side_kind="text", side_pin=True)
    sp = w._side
    spin(0.3)
    chk(sp.isVisible() and sp.pinned() and w._page_is_split(), "F 준비 — 핀 고정·상하 2분할",
        str((sp.isVisible(), sp.pinned(), w._page_is_split())))
    H = w.height()
    t, clip = w._page_xf[0]
    top_y = t.map(QPointF(0, 0)).y()
    chk(w._split_half == 0 and clip.top() <= 1 and clip.bottom() >= H - 2,
        "F1 위 반쪽 — 화면 위·아래 끝까지(빈 공간 없음)", str((clip, H)))
    chk(abs(top_y - clip.top()) <= 2, "F1 위 반쪽 — 쪽 맨 위가 화면 위에", str((top_y, clip.top())))
    QTest.keyClick(w, Qt.Key.Key_PageDown); spin(0.3)   # 261205-25: 패널이 펼쳐져 있으면 ↓ 는 패널 줄 — 넘김은 PageDown
    t, clip = w._page_xf[0]
    bot_y = t.map(QPointF(0, 700)).y()
    chk(w._page == 0 and w._split_half == 1 and clip.top() <= 1 and clip.bottom() >= H - 2,
        "F1 아래 반쪽 — 화면 위·아래 끝까지", str((w._page, w._split_half, clip, H)))
    chk(abs(bot_y - clip.bottom()) <= 2, "F1 아래 반쪽 — 쪽 끝이 화면 아래에", str((bot_y, clip.bottom())))
    QTest.keyClick(w, Qt.Key.Key_PageDown); spin(0.3)
    chk(w._page == 1 and w._split_half == 0, "F1 넘김은 그대로 두 걸음(다음 쪽 위 반쪽)", str((w._page, w._split_half)))
    # F2. 핀을 풀면 종전 반쪽 높이
    QTest.mouseClick(sp._b_pin, Qt.MouseButton.LeftButton); spin(0.3)
    sp.hide(); w._render(); spin(0.2)
    t, clip = w._page_xf[1]
    full_h = t.mapRect(QRectF(0, 0, 595, 700)).height()
    want = full_h / 2 + int(full_h * w._overlap_frac) / 2
    chk(abs(clip.height() - min(H, want)) <= 3, "F2 핀을 풀면 종전 반쪽 높이", str((clip.height(), want, H)))
    w.close(); spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
