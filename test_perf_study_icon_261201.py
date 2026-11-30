# -*- coding: utf-8 -*-
"""261201-20 (단어장 SOT §11, 응답성 SOT §6 '그림 파일을 원본 크기로'):
단어장 창의 단어 그림 아이콘 — 원본 크기로 풀지 않고 아이콘 크기로 줄여 읽고, 다시 채우면 기억한 것을 쓴다.

A 큰 사진(3000×2000)을 단 단어 — 아이콘 그림이 88px 안(수정 전: 원본 크기 그림)
B 같은 쪽을 다시 채우면 파일을 다시 풀지 않음
C 그림 파일을 바꾸면(수정 시각) 새로 읽음
D 기억 상한
"""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6 import QtGui
from PyQt6.QtGui import QImage, QColor, QPainter

fails = []
def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra)
    if not c:
        fails.append(m)

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_study_icon_%d" % os.getpid())

from viewer.study.image_fetch import dict_images_dir
import viewer.widgets.study_panel as sp
from viewer.widgets.study_panel import StudyPanel

N = 8
ddir = dict_images_dir()
names = []
def make(fn, shade):
    im = QImage(3000, 2000, QImage.Format.Format_RGB32); im.fill(QColor(shade, 120, 200))
    p = QPainter(im); p.drawEllipse(200, 200, 1500, 1000); p.end()
    im.save(str(ddir / fn), "JPG", 85)
for i in range(N):
    fn = f"t261201_20_w{i}.jpg"; make(fn, 20 + i * 20); names.append(fn)

# QImageReader.read 를 세는 껍데기(새 코드가 함수 안에서 PyQt6.QtGui 에서 가져온다)
reads = {"n": 0}
class CountingReader(QtGui.QImageReader):
    def read(self, *a):
        reads["n"] += 1
        return super().read(*a)
QtGui.QImageReader = CountingReader

rows = [{"lemma": f"word{i}", "image": names[i], "pos": i, "count": 1, "definitions": [],
         "examples": [], "level": "고급", "lang": "eng"} for i in range(N)]
panel = StudyPanel(); panel.resize(400, 600); panel.show(); app.processEvents()
for lv in getattr(sp, "_LEVELS", []):
    try:
        panel._chk[lv].setChecked(True)
    except Exception:
        pass

def icons():
    out = []
    for k in range(panel.tree.topLevelItemCount()):
        ic = panel.tree.topLevelItem(k).icon(0)
        out.append(ic)
    return out

t = time.perf_counter(); panel.set_page_words(0, rows); t1 = time.perf_counter() - t
ics = icons()
chk(len(ics) == N and all(not ic.isNull() for ic in ics), "단어마다 그림 아이콘", f"n={len(ics)}")
big = 0
for ic in ics:
    for s in ic.availableSizes():
        big = max(big, s.width(), s.height())
    if not ic.availableSizes():
        pm = ic.pixmap(4000, 4000)
        big = max(big, pm.width(), pm.height())
chk(0 < big <= 88, "A 아이콘 그림이 88px 안(원본 3000×2000 을 풀지 않음)", f"(가장 큰 변 {big}px, 첫 채우기 {t1*1000:.0f}ms)")

r0 = reads["n"]
t = time.perf_counter(); panel.set_page_words(1, []); panel.set_page_words(0, rows); t2 = time.perf_counter() - t
chk(reads["n"] == r0 and r0 == N, "B 다시 채우면 파일을 다시 풀지 않음", f"(읽기 {r0} → {reads['n']}, 다시 채우기 {t2*1000:.0f}ms)")

time.sleep(0.05)
make(names[0], 250)
st = os.stat(ddir / names[0]); os.utime(ddir / names[0], ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
panel.set_page_words(0, rows)
chk(reads["n"] == r0 + 1, "C 그림 파일을 바꾸면 새로 읽음", f"(읽기 {reads['n'] - r0})")

old_max = sp._ICON_CACHE_MAX
sp._ICON_CACHE_MAX = 3
sp._icon_cache.clear()
panel.set_page_words(0, rows)
chk(len(sp._icon_cache) <= 3, "D 기억 상한", f"(기억 {len(sp._icon_cache)}개)")
sp._ICON_CACHE_MAX = old_max

for fn in names:
    try:
        (ddir / fn).unlink()
    except OSError:
        pass
print("\n" + ("ALL PASS" if not fails else f"FAILS: {fails}"))
sys.stdout.flush()
os._exit(1 if fails else 0)
