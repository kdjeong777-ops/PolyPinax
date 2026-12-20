# -*- coding: utf-8 -*-
"""261205-70(발표 SOT §4·§6.5, 디자인 SOT §2.26 '발표 겹침 띠'): 상하 2분할 중앙 겹침.
실제 발표 창(1920×1080, 세로 쪽)으로 두 반쪽이 쪽의 어디를 보이는지(잘라 낸 자리)와 칠한 띠를 재어:
  A 핀 풀기 — 실제 겹침 = 설정 ov, 띠 = ov
  B 핀 고정(반쪽을 화면 높이까지 늘림) — 띠 두께 = 실제 겹침(위 반쪽 끝 − 아래 반쪽 시작), 두 반쪽 같음
  E 겹침 설정 0% + 핀 고정 — 실제로 겹치면 띠(261205-79, 점검 261205-75 J2), 핀 풀면 띠 없음
  F 핀 고정으로 늘린 높이가 쪽 전체면 나누지 않음 — 띠 없음·다음은 다음 쪽(261205-82, 점검 261205-81 J1)
  C 핀 고정 + 화면 채움 — 늘리지 않음: 실제 겹침 = 설정 ov
  D 바탕색 검은색 — 띠가 옅은 회색(밝음), 하부가 상부보다 진함 · 흰색 바탕은 검은 띠
수정 전 코드로 실패(B 띠 189 ≠ 실제 265 · C 실제 겹침이 늘어남 · D 검은 띠)."""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261206ov")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPixmap, QPainter

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "2분할 겹침", echo=False)
import fitz

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin(s):
    t = time.time()
    while time.time() - t < s:
        app.processEvents(); time.sleep(0.01)


root = tempfile.mkdtemp(prefix="presov261206_")
pdf = os.path.join(root, "a.pdf")
d = fitz.open()
for i in range(3):
    d.new_page(width=595, height=842).insert_text((60, 60), "page %d" % i)
d.save(pdf); d.close()

from viewer.widgets.presentation import PresentationWindow

_copy, _fill = QPixmap.copy, QPainter.fillRect


def measure(w):
    """반쪽 둘을 그려 (H, top_h, y0, 띠[0], 띠[1], 색[0], 색[1])."""
    out = {}
    for half in (0, 1):
        cuts, bands = [], []

        def cp(self, *a):
            r = _copy(self, *a)
            if len(a) == 4:
                cuts.append((self.height(), a))
            return r

        def fr(self, *a):
            if len(a) == 5:
                bands.append((a[3], a[4]))
            return _fill(self, *a)
        QPixmap.copy, QPainter.fillRect = cp, fr
        try:
            w._split_half = half
            sw = max(1, w.width() - w._side_reserve())
            w._current_pixmap_fit(sw, w.height())
        finally:
            QPixmap.copy, QPainter.fillRect = (lambda self, *a: _copy(self, *a)), (lambda self, *a: _fill(self, *a))
        out[half] = (cuts[-1], bands[-1] if bands else (0, None))
    (H, a0), b0 = out[0]
    (_, a1), b1 = out[1]
    return H, a0[3], a1[1], b0[0], b1[0], b0[1], b1[1]


def open_win(pin, fill=False, pcolor=None):
    w = PresentationWindow(pdf, 0, None, side_panel=True, side_pin=pin, page_color=pcolor,
                           side_text_resolver=lambda pg, g, done: done([], False))
    w.resize(1920, 1080); w.show(); spin(0.4)
    if pin:
        w._side_show(); spin(0.4)
    w._fill_screen = bool(fill)
    return w


def lum(c):
    return 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()


try:
    # A
    w = open_win(False)
    H, top_h, y0, b0, b1, c0, c1 = measure(w)
    ov = int(H * w._overlap_frac)
    chk(w._page_is_split() and w._side_reserve() == 0, "A 준비 — 2분할·핀 풀림")
    chk(abs((top_h - y0) - ov) <= 1, "A 핀 풀기 — 실제 겹침 = 설정 ov", (top_h - y0, ov))
    chk(b0 == b1 == top_h - y0, "A 띠 = 실제 겹침(두 반쪽)", (b0, b1, top_h - y0))
    w.close(); spin(0.2)

    # B
    w = open_win(True)
    H, top_h, y0, b0, b1, c0, c1 = measure(w)
    ov = int(H * w._overlap_frac)
    chk(w._side_reserve() > 0 and top_h - y0 > ov, "B 준비 — 핀 고정으로 반쪽이 늘어 더 겹침", (w._side_reserve(), top_h - y0, ov))
    chk(b0 == b1 == top_h - y0, "B 핀 고정 — 띠 두께 = 실제 겹침(두 반쪽)", (b0, b1, top_h - y0))
    w.close(); spin(0.2)

    # E — 261205-79(점검 261205-75 J2 '실제로 겹치면 늘 띠'): 겹침 설정 0% 여도 핀 고정으로 실제 겹치면 띠
    w = open_win(True)
    w.set_overlap_pct(0); spin(0.3)
    H, top_h, y0, b0, b1, c0, c1 = measure(w)
    chk(w._overlap_frac == 0 and top_h - y0 > 0, "E 준비 — 겹침 0% · 핀 고정으로 실제 겹침", (w._overlap_frac, top_h - y0))
    chk(b0 == b1 == top_h - y0, "E 겹침 0% 여도 띠 = 실제 겹침(두 반쪽)", (b0, b1, top_h - y0))
    w.close(); spin(0.2)
    w = open_win(False)
    w.set_overlap_pct(0); spin(0.3)
    H, top_h, y0, b0, b1, c0, c1 = measure(w)
    chk(top_h - y0 == 0 and b0 == b1 == 0, "E 핀 풀고 겹침 0% — 겹침도 띠도 없음", (top_h - y0, b0, b1))
    w.close(); spin(0.2)

    # F — 261205-82(점검 261205-81 J1 '나누지 않고 한 번에'): 핀 고정으로 늘린 높이가 쪽 전체면 나누지 않음
    w = PresentationWindow(pdf, 0, None, side_panel=True, side_pin=True,
                           side_text_resolver=lambda pg, g, done: done([], False))
    w.resize(900, 1600); w.show(); spin(0.4)          # 세로 모니터 — 줄어든 폭에 맞춘 쪽 높이 < 화면 높이
    w._side_show(); spin(0.4)
    sw = max(1, w.width() - w._side_reserve())
    vw, vh = w._crop_points()
    chk(w._side_reserve() > 0 and vh * sw / vw < w.height(), "F 준비 — 핀 고정·쪽 전체가 화면 높이 안", (w._side_reserve(), vh * sw / vw, w.height()))
    chk(not w._page_is_split(), "F 쪽 전체가 들어가면 나누지 않음")
    bands = []

    def fr(self, *a):
        if len(a) == 5:
            bands.append(a)
        return _fill(self, *a)
    QPixmap.copy, QPainter.fillRect = (lambda self, *a: _copy(self, *a)), fr   # measure 와 같게(되돌린 copy 를 그대로 부르면 깨진다)
    try:
        pm_f = w._current_pixmap_fit(sw, w.height())
    finally:
        QPixmap.copy, QPainter.fillRect = (lambda self, *a: _copy(self, *a)), (lambda self, *a: _fill(self, *a))
    chk(pm_f is not None and not bands, "F 띠 없음", (pm_f is not None, len(bands)))
    from PyQt6.QtCore import Qt as _Qt
    from PyQt6.QtTest import QTest as _QT
    w.setFocus(); _QT.keyClick(w, _Qt.Key.Key_PageDown); spin(0.3)   # 다음(↓ 는 패널이 펼쳐져 있으면 패널 줄 — §6.5)
    chk(w._page == 1, "F 다음은 다음 쪽(아래 반쪽으로 가지 않음)", (w._page, w._split_half))
    w.close(); spin(0.2)

    # C
    w = open_win(True, fill=True)
    H, top_h, y0, b0, b1, c0, c1 = measure(w)
    ov = int(H * w._overlap_frac)
    chk(abs((top_h - y0) - ov) <= 1, "C 핀 고정 + 화면 채움 — 실제 겹침 = 설정 ov(늘리지 않음)", (top_h - y0, ov))
    chk(b0 == b1 == top_h - y0, "C 띠 = 실제 겹침", (b0, b1, top_h - y0))
    w.close(); spin(0.2)

    # D
    w = open_win(False, pcolor="dark")
    H, top_h, y0, b0, b1, c0, c1 = measure(w)
    chk(c0 is not None and c1 is not None and lum(c0) > 150 and lum(c1) > 150,
        "D 검은색 바탕 — 띠가 옅은 회색", (c0 and c0.name(), c1 and c1.name()))
    chk(c0 is not None and c1 is not None and c1.alpha() > c0.alpha(), "D 하부 띠가 상부보다 진함",
        (c0 and c0.alpha(), c1 and c1.alpha()))
    w.close(); spin(0.2)
    w = open_win(False, pcolor="default")
    H, top_h, y0, b0, b1, c0, c1 = measure(w)
    chk(c0 is not None and lum(c0) < 10 and c1.alpha() > c0.alpha(), "D 흰색 바탕 — 종전 검은 띠",
        (c0 and c0.name(),))
    w.close(); spin(0.2)
finally:
    import shutil
    shutil.rmtree(root, ignore_errors=True)

print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7.2 #26 — Qt 소멸 단계 충돌을 피한다
