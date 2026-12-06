# -*- coding: utf-8 -*-
"""261205-90(사진 보기 SOT §6.5, 점검 261205-86 D2 사용자 결정 'SOT 대로 코드 고침'): 사진 썸네일 줄 메모리 상한.

종전 `PhotoStrip` 은 보이는 칸부터 폴더 끝까지 모든 썸네일을 칸 아이콘으로 만들어 들고 있었다(5000장이면 수백 MB).
실제 `PhotoStrip` 에 사진 400장을 넣고 배경 워커가 끝날 때까지 기다려 **실제 그림 아이콘을 단 칸 수**(자리표와 다른 아이콘)를 센다.

A 다 만든 뒤 그림 아이콘을 단 칸이 `ICON_KEEP_MAX`(150) 이하 — 400장 모두가 아니다
B 보이는 칸은 모두 그림 아이콘이다(비운 것은 화면 밖만)
C 맨 아래로 내리면 거기 보이는 칸이 디스크 캐시에서 다시 그림이 되고, 여전히 상한 이하
D 칸 글(날짜·크기 값)은 비운 칸에도 남는다
"""
import os
import sys
import time
import shutil
import tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_strip_mem_%d" % os.getpid())
fails = []
N = 400
KEEP = 150


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(sec=0.05):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.005)


root = Path(tempfile.mkdtemp(prefix="polypdf_stripmem_"))
try:
    paths = []
    for i in range(N):
        img = QImage(160, 120, QImage.Format.Format_RGB32)
        img.fill(QColor((i * 37) % 255, (i * 91) % 255, (i * 13) % 255))
        p = root / ("p%04d.jpg" % i)
        img.save(str(p), "JPG", 70)
        paths.append(str(p))

    from viewer.widgets import photo_strip as PS
    s = PS.PhotoStrip()
    s.resize(180, 600); s.show(); pump(0.1)
    ph_key = s._placeholder.cacheKey()

    def real_items():
        return [s.item(i) for i in range(s.count()) if s.item(i).icon().cacheKey() != ph_key]

    def visible_items():
        vr = s.viewport().rect()
        return [s.item(i) for i in range(s.count()) if s.visualItemRect(s.item(i)).intersects(vr)]

    def wait_idle(timeout=60.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            pump(0.05)
            w = s._worker
            if w is None or (len(s._done) >= N and not s._rescan.isActive()):
                pump(0.3)
                return True
        return False

    s.set_paths(paths, paths[0])
    chk(wait_idle(), "준비 — 배경 워커가 400장을 마쳤다", str(len(s._done)))
    n_real = len(real_items())
    chk(n_real <= KEEP, "A 다 만든 뒤 그림 아이콘을 단 칸이 상한(150) 이하", "%d칸" % n_real)
    vis = visible_items()
    chk(vis and all(it.icon().cacheKey() != ph_key for it in vis), "B 보이는 칸은 모두 그림이다",
        str(sum(1 for it in vis if it.icon().cacheKey() == ph_key)))

    # ── C 맨 아래로 ──
    sb = s.verticalScrollBar()
    sb.setValue(sb.maximum())
    t0 = time.time()
    ok = False
    while time.time() - t0 < 20:
        pump(0.1)
        vis = visible_items()
        if vis and all(it.icon().cacheKey() != ph_key for it in vis):
            ok = True
            break
    chk(ok, "C 맨 아래로 내리면 거기 보이는 칸이 다시 그림이 된다",
        str(sum(1 for it in visible_items() if it.icon().cacheKey() == ph_key)))
    pump(0.5)
    chk(len(real_items()) <= KEEP, "C 내린 뒤에도 그림 아이콘 칸이 상한 이하", "%d칸" % len(real_items()))

    # ── D ──
    emp = [s.item(i) for i in range(s.count()) if s.item(i).icon().cacheKey() == ph_key]
    chk(len(emp) >= N - KEEP and all((it.data(PS._INFO_ROLE) or {}).get("w") and it.text() for it in emp),
        "D 아이콘을 비운 칸에도 칸 글·크기 값은 남는다", "%d칸" % len(emp))
    s.stop()
    s.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(str(root), ignore_errors=True)

print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
