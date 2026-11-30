# -*- coding: utf-8 -*-
"""썸네일 줄이 클라우드에만 있는 사진을 열지 않는다 (사진 보기 SOT §4.37·§6.3, 261201-10, 사용자 결정 '셸 캐시만 + 없으면 자리표시').

종전 `PhotoThumbWorker` 는 '보이는 칸만' 이라며 보이는 칸의 클라우드 전용 사진을 Pillow 로 열고(머리 읽기도) 통째로 내려받았다.
가짜 특성(`photo_io.cloud_only` 바꿔치기)으로 실제 PhotoStrip 길을 돌린다 — 이 PC 실측은 사진 아카이브 §4.37.
A. 클라우드 전용 사진은 원본을 열지 않는다(read_scaled·size_and_date·PIL 열기 없음), 로컬 사진은 종전대로
B. 셸 캐시에 있으면 그 그림(칸 아이콘이 자리표시가 아님), 없으면 자리표시 + 둘째 줄 '클라우드' · 도움말
C. 우리 썸네일 캐시에 있으면 셸도 묻지 않고 그것
D. 본문에 열어 받아지면(`recheck_cloud`) 그 칸만 다시 — 이제 원본으로
E. 실제 셸 함수 — 캐시에 없는 새 파일은 빈 그림(만들지 않는다), 플래그에 INCACHEONLY
실제 설정 폴더를 쓰지 않는다(검사 작성 SOT §14.7.2 의 3).
"""
import os
import sys
import time
import shutil
import tempfile
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtWidgets import QApplication

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


app = QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_cloud_thumb_%d" % os.getpid())
from PIL import Image

tmp = Path(tempfile.mkdtemp(prefix="polypdf_photo_cloud_thumb_"))
try:
    pix = tmp / "pix"
    pix.mkdir()
    names = ("local.jpg", "cloud.jpg", "shellhit.jpg", "ourcache.jpg")
    for i, nm in enumerate(names):
        Image.new("RGB", (320, 240), (40 * i, 120, 200)).save(pix / nm, "JPEG")
    L, CL, SH, OC = (str(pix / n) for n in names)

    from viewer import photo_io
    from viewer.widgets import photo_strip as PS
    PS.load_thumb(OC)                                  # C — 로컬이던 때 우리 캐시에 남았다

    cloud = {os.path.normcase(p) for p in (CL, SH, OC)}
    opened, shell_asked = [], []
    _orig = (photo_io.cloud_only, photo_io.read_scaled, photo_io.size_and_date, getattr(photo_io, "shell_thumb_cached", None),
             Image.open)
    by_ino = {(os.stat(p).st_ino, os.stat(p).st_dev): os.path.normcase(p) for p in (L, CL, SH, OC)}
    photo_io.cloud_only = lambda st: by_ino.get((st.st_ino, st.st_dev)) in cloud

    def spy_read_scaled(path, *a, **k):
        opened.append(Path(str(path)).name)
        return _orig[1](path, *a, **k)

    def spy_size_and_date(path, *a, **k):
        opened.append(Path(str(path)).name)
        return _orig[2](path, *a, **k)

    def spy_open(fp, *a, **k):
        if isinstance(fp, (str, os.PathLike)) and Path(str(fp)).parent == pix:
            opened.append(Path(str(fp)).name)
        return _orig[4](fp, *a, **k)

    def fake_shell(path, box=256):
        shell_asked.append(Path(str(path)).name)
        if Path(str(path)).name == "shellhit.jpg":
            img = QImage(64, 48, QImage.Format.Format_RGB32)
            img.fill(QColor(255, 0, 0))
            return img
        return QImage()
    photo_io.read_scaled, photo_io.size_and_date, photo_io.shell_thumb_cached = spy_read_scaled, spy_size_and_date, fake_shell
    Image.open = spy_open

    strip = PS.PhotoStrip(130)
    strip.resize(220, 900)
    strip.show()

    def spin_until(cond, sec=15):
        end = time.monotonic() + sec
        while time.monotonic() < end and not cond():
            app.processEvents()
            time.sleep(0.01)

    strip.set_paths([L, CL, SH, OC], current=L)
    spin_until(lambda: len(strip._done) >= 4)
    chk(len(strip._done) == 4, "썸네일 넷이 끝났다", str(strip._done))

    # A
    chk(not ({"cloud.jpg", "shellhit.jpg", "ourcache.jpg"} & set(opened)), "A 클라우드 전용 사진은 원본을 열지 않는다(그림·머리 모두)",
        str(sorted(set(opened))))
    chk("local.jpg" in opened, "A 로컬 사진은 종전대로 읽는다", str(opened))

    ph = strip._placeholder.pixmap(strip.iconSize()).toImage()

    def icon_is_placeholder(p):
        return strip._items[p].icon().pixmap(strip.iconSize()).toImage() == ph

    def line2(p):
        return strip._items[p].text().split("\n")[1]
    # B
    chk(not icon_is_placeholder(SH), "B 셸 캐시에 있으면 그 그림")
    chk(icon_is_placeholder(CL) and line2(CL) == "클라우드", "B 셸 캐시에도 없으면 자리표시 + 둘째 줄 '클라우드'", repr(line2(CL)))
    chk("클라우드에만 있는 사진" in strip._items[CL].toolTip(), "B 칸 도움말 — 열면 내려받는다", strip._items[CL].toolTip())
    chk(line2(SH) != "클라우드" and line2(SH)[:2] == "20", "B 그림이 있으면 둘째 줄은 날짜(파일 날짜 — stat)", repr(line2(SH)))
    chk("열 수 없음" not in strip._items[CL].text(), "B 클라우드 칸은 '열 수 없음' 이 아니다")
    # C
    chk("ourcache.jpg" not in shell_asked and not icon_is_placeholder(OC), "C 우리 캐시에 있으면 셸도 묻지 않고 그것", str(shell_asked))
    # 보기설정 스타일을 바꿔도 '클라우드' 그대로
    strip.set_label_style(None)
    chk(line2(CL) == "클라우드", "B 스타일 다시 잇기에도 '클라우드'")

    # D — 본문에 열어 받아졌다
    opened.clear()
    cloud.discard(os.path.normcase(CL))
    ok = hasattr(strip, "recheck_cloud") and strip.recheck_cloud(CL)
    spin_until(lambda: CL in strip._done)
    chk(bool(ok) and "cloud.jpg" in opened and not icon_is_placeholder(CL) and line2(CL) != "클라우드",
        "D 받아진 뒤 recheck_cloud — 그 칸만 원본으로 다시", str((ok, opened, line2(CL))))
    chk(not (hasattr(strip, "recheck_cloud") and strip.recheck_cloud(L)), "D 로컬 칸은 다시 만들지 않는다")
    strip.stop()

    photo_io.cloud_only, photo_io.read_scaled, photo_io.size_and_date = _orig[0], _orig[1], _orig[2]
    if _orig[3] is not None:
        photo_io.shell_thumb_cached = _orig[3]
    Image.open = _orig[4]

    # E — 실제 셸 함수(Windows): 처음 만든 파일은 셸 캐시에 없다 → 빈 그림(만들지 않는다)
    fresh = tmp / "fresh_never_seen.jpg"
    Image.new("RGB", (300, 200), (10, 200, 10)).save(fresh, "JPEG")
    chk(getattr(photo_io, "SHELL_THUMB_FLAGS", 0) & 0x10 and getattr(photo_io, "SHELL_THUMB_FLAGS", 0) & 0x08,
        "E 셸 묻기 플래그 = THUMBNAILONLY | INCACHEONLY(캐시에 없으면 만들지 않는다)")
    if sys.platform == "win32" and _orig[3] is not None:
        t0 = time.perf_counter()
        img = _orig[3](str(fresh), 256)
        chk(isinstance(img, QImage) and img.isNull(), "E 셸 캐시에 없는 새 파일 — 빈 그림", "%.0fms" % ((time.perf_counter() - t0) * 1000))
        chk(_orig[3](str(tmp / "no_such.jpg"), 256).isNull(), "E 없는 파일 — 예외 없이 빈 그림")
    elif _orig[3] is None:
        chk(False, "E photo_io.shell_thumb_cached 가 있다")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
