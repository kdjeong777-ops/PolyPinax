# -*- coding: utf-8 -*-
"""261211-16(발표 SOT §4 '★ 앞 화면의 띠는 아주 옅게', 디자인 SOT §2.26 '발표 겹침 띠'): 상하 2분할 겹침 띠 농도.
실제 발표 창(1920×1080, 세로 쪽)으로 위·아래 반쪽을 그려 칠한 띠 색의 알파를 잰다(흰색 바탕·검은색 바탕).
  A 앞 화면(위 반쪽) 띠는 아주 옅게 — 알파 ≤ 16(흰색 12·검은색 16)이지만 0 은 아님(살짝은 보임)
  B 뒤 화면(아래 반쪽) 띠는 종전대로 또렷하게 — 흰색 51·검은색 64
  C 뒤 > 앞 — 차이 ≥ 2.5배
수정 전 코드로 A·C 실패(위 30·40)."""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261211ovl")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QPainter

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "겹침 농도", echo=False)
import fitz

fails = []


def chk(ok, msg, extra=""):
    print(("PASS" if ok else "FAIL"), "-", msg, extra)
    if not ok:
        fails.append(msg)


def spin(s):
    t = time.time()
    while time.time() - t < s:
        app.processEvents(); time.sleep(0.01)


root = tempfile.mkdtemp(prefix="presovl261211_")
pdf = os.path.join(root, "a.pdf")
d = fitz.open()
for i in range(2):
    d.new_page(width=595, height=842).insert_text((60, 60), "page %d" % i)
d.save(pdf); d.close()

from viewer.widgets.presentation import PresentationWindow
_fill = QPainter.fillRect


def band_alpha(w, half):
    got = []

    def fr(self, *a):
        if len(a) == 5 and hasattr(a[4], "alpha"):
            got.append(a[4])
        return _fill(self, *a)
    QPainter.fillRect = fr
    try:
        w._split_half = half
        w._current_pixmap_fit(w.width(), w.height())
    finally:
        QPainter.fillRect = lambda self, *a: _fill(self, *a)   # 되돌린 원본을 그대로 두면 다음 호출이 깨진다
    return got[-1].alpha() if got else None


try:
    for pcolor, up_max in ((None, 12), ("dark", 16)):
        w = PresentationWindow(pdf, 0, None, page_color=pcolor)
        w.resize(1920, 1080); w.show(); spin(0.4)
        w.set_overlap_pct(10); spin(0.2)
        nm = pcolor or "흰색"
        chk(w._page_is_split(), "준비 %s — 상하 2분할" % nm)
        up, lo = band_alpha(w, 0), band_alpha(w, 1)
        chk(up is not None and 0 < up <= up_max, "A %s 앞 화면(위) 띠 아주 옅게 ≤ %d" % (nm, up_max), up)
        chk(lo == (64 if pcolor else 51), "B %s 뒤 화면(아래) 띠 또렷하게(종전 값)" % nm, lo)
        chk(up and lo and lo >= 2.5 * up, "C %s 뒤 ≥ 앞 × 2.5" % nm, (up, lo))
        w.close(); spin(0.2)
finally:
    print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
