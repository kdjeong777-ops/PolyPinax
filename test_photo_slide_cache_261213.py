# -*- coding: utf-8 -*-
"""261211-80 덧(종합 점검 K39, 사진 보기 SOT §4.12·응답성 SOT §9.2): 슬라이드쇼 꾸민 사진 1쪽 PDF 캐시에 상한.

꾸민 사진마다 임시 폴더·1쪽 PDF 가 끌 때까지 쌓였다(자동 넘김으로 계속 돌면 늘기만).
  A 서로 다른 꾸민 사진 12장을 차례로 구워도 캐시 항목은 SLIDE_KEEP(8) 개까지
  B 버린 항목의 임시 폴더는 지워진다(배경), 남은 것과 방금 것은 있다
  C 다시 본 사진은 가장 최근으로(먼저 버려지지 않는다)
수정 전 코드로 실패한다(상한이 없다)."""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_slide_cache_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "슬라이드 캐시 261213", watch_ms=0, echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_slidecache_"))
try:
    photos = []
    for i in range(12):
        im = QImage(64, 48, QImage.Format.Format_RGB32)
        im.fill(QColor(20 * i, 100, 200))
        p = tmp / ("사진%02d.jpg" % i)
        im.save(str(p), "JPG")
        photos.append(str(p))
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    QTest.qWait(100)
    mw._photo_needs_bake = lambda path: (0, True, None)          # 모두 꾸민 사진으로 본다
    mw._bake_decorations = lambda doc, path, **k: 0
    outs = [mw._photo_slide_src(p) for p in photos]
    cache = mw.__dict__.get("_photo_slide_cache", {})
    from viewer import photo_controller as pc
    keep = getattr(pc, "SLIDE_KEEP", None)
    chk(keep is not None and len(cache) <= keep, "A 캐시 항목은 상한까지", str((len(cache), keep)))
    chk(all(o.endswith(".pdf") for o in outs), "A 꾸민 사진은 1쪽 PDF")
    time.sleep(0.5)
    gone = [o for o in outs[:4] if not os.path.exists(o)]
    chk(len(gone) == 4, "B 버린 항목의 임시 폴더는 지워진다", str(len(gone)))
    chk(all(os.path.exists(o) for o in outs[-8:]), "B 남은 것·방금 것은 있다")
    again = mw._photo_slide_src(photos[4])                       # 남은 것 중 가장 오래된 것을 다시 본다
    chk(again == outs[4], "C 다시 보면 캐시에서")
    extra = tmp / "새사진.jpg"
    QImage(64, 48, QImage.Format.Format_RGB32).save(str(extra), "JPG")
    mw._photo_slide_src(str(extra))
    keys = [k[0] for k in cache]
    chk(photos[4] in keys and photos[5] not in keys, "C 다시 본 사진은 가장 최근 — 그다음 오래된 것이 버려진다", str([Path(k).name for k in keys]))
    mw.cleanup_print_tmpdirs()
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
