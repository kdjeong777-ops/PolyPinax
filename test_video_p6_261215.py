# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P6 — A-B 반복 · 탐색바 미리보기 · 슬라이드쇼에서 재생 (동영상 보기 SOT §4.13, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
A. 순수 — 띠 간격(길이/100, 하한 1초)·mjpeg 묶음 나누기
B. 실제 클릭 '반복' + 실제 키 I·O → 재생이 구간 밖으로 나가지 않고 되돌아감, 시간 글 ↻, 반복을 끄면 지나감
C. 실제 마우스 이동으로 탐색바 미리보기 — 상자·시각, 띠가 오면 그림, 띠 장수 ≤ 상한·크기 상한, 다른 파일이면 띠 버림
D. 사진 모드 동영상에서 F5(실제 키) → 발표 창에서 재생 · Space 멈춤·다시 · 본문 재생기는 놓음 · → 로 넘기면 멈추고 놓음
E. 자동 넘김 — 재생 중에는 넘기지 않고, 끝나면 다음으로
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_p6_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 P6", echo=False)   # 검사 작성 SOT §14.7.2 의 6
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.01)
    return cond is None


# A — 순수
from viewer import video_io
chk(video_io.scrub_step(3600) == 36.0 and video_io.scrub_step(30) == 1.0 and video_io.scrub_step(0) == 1.0,
    "A 띠 간격 = 길이/100, 하한 1초", str((video_io.scrub_step(3600), video_io.scrub_step(30))))
j = b"\xff\xd8abc\xff\xd9"
chk(video_io.split_jpegs(j + j + b"\xff\xd8x") == [j, j], "A mjpeg 묶음 나누기(덜 온 끝은 버림)")
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다) — B 이하")
    print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_p6_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur, size="640x360"):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30:duration=%g" % (size, dur),
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p

    from PIL import Image
    V = make("가 영상.mov", 6)
    V2 = make("나 짧은.mov", 1.5, "320x240")
    P = tmp / "다 사진.jpg"
    Image.new("RGB", (320, 240), (200, 120, 40)).save(P, "JPEG")
    chk(V.is_file() and V2.is_file() and P.is_file(), "표본 만듦")
    now = time.time()
    for i, f in enumerate((P, V2, V)):          # 목록은 최근 것 먼저 — 차례 가 영상 → 나 짧은 → 다 사진
        os.utime(f, (now - 300 + i * 60, now - 300 + i * 60))
    step, fr = video_io.scrub_frames(V, 6.0, n=3)
    chk(0 < len(fr) <= 3 and all(f[:2] == b"\xff\xd8" for f in fr), "A 띠 장수 ≤ n", str(len(fr)))

    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter"):
        pic.pop(k, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(timeout=0.3)
    pb = mv.__dict__.get("_polyvid")
    chk(pb is not None and pb.path == str(V), "재생기 붙음")

    # B — A-B 반복
    mv.view.setFocus()
    QTest.mouseClick(pb.btn_loop, Qt.MouseButton.LeftButton)
    chk(pb.btn_loop.isChecked(), "B '반복' 켬(실제 클릭)")
    pb.play(); pump(lambda: pb.playing(), 5)
    pb.player.setPosition(1000); pump(lambda: abs(pb.player.position() - 1000) < 150, 5)
    QTest.keyClick(mv.view, Qt.Key.Key_I); pump(timeout=0.1)
    pb.player.setPosition(2500); pump(lambda: abs(pb.player.position() - 2500) < 150, 5)
    QTest.keyClick(mv.view, Qt.Key.Key_O); pump(timeout=0.1)
    chk(pb.ab_range() is not None and "↻[" in pb.lbl_time.text(), "B I·O + 반복 → 구간 반복(시간 글 ↻)", pb.lbl_time.text())
    seen = []
    pb.player.positionChanged.connect(seen.append)
    pb.player.setPosition(1000)
    pump(timeout=3.5)
    a, b = pb.ab_range()
    over = [x for x in seen if x > b + 400]
    back = any(seen[i] > b - 600 and seen[i + 1] < a + 400 for i in range(len(seen) - 1))
    chk(seen and not over and back, "B 재생이 구간 밖으로 나가지 않고 시작으로 되돌아감", "a=%s b=%s max=%s n=%d back=%s" % (a, b, max(seen or [0]), len(seen), back))
    QTest.mouseClick(pb.btn_loop, Qt.MouseButton.LeftButton)
    seen.clear()
    pb.player.setPosition(2000)
    pump(lambda: any(x > 3200 for x in seen), 5)
    chk(any(x > 3200 for x in seen) and "↻" not in pb.lbl_time.text(), "B 반복을 끄면 구간을 지나감", str(max(seen or [0])))
    pb.player.positionChanged.disconnect(seen.append)
    pb.pause(); pump(timeout=0.3)

    # C — 탐색바 미리보기(실제 마우스 이동)
    pb._show_bar(True); pump(timeout=0.1)
    sl = pb.slider
    QTest.mouseMove(sl, QPoint(sl.width() // 2, sl.height() // 2)); pump(timeout=0.05)
    chk(pb._tip.isVisible() and ":" in pb._tip_time.text(), "C 탐색바에 마우스 → 상자·시각", pb._tip_time.text())
    pump(lambda: pb._scrub is not None, 20)
    chk(pb._scrub is not None, "C 띠가 배경에서 옴")
    if pb._scrub:
        st, frames = pb._scrub
        chk(0 < len(frames) <= video_io.SCRUB_MAX and st >= video_io.SCRUB_STEP_MIN and sum(len(f) for f in frames) < 2_000_000,
            "C 띠 상한(장수·크기)", "%d장 %d바이트 간격 %.2f" % (len(frames), sum(len(f) for f in frames), st))
        QTest.mouseMove(sl, QPoint(sl.width() * 3 // 4, sl.height() // 2)); pump(timeout=0.05)
        pm = pb._tip_img.pixmap()
        chk(pb._tip_img.isVisibleTo(pb._tip) and pm is not None and not pm.isNull() and max(pm.width(), pm.height()) <= video_io.SCRUB_BOX,
            "C 띠가 오면 그 자리 장면(긴 변 ≤ 160)")
    mw._photo_open_file(str(P))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(P))
    pump(timeout=0.2)
    chk(pb._scrub is None and pb._scrub_for is None and not pb._tip.isVisible(), "C 다른 파일이면 띠 버림")

    # D — 슬라이드쇼
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pb.play(); pump(lambda: pb.playing(), 5)
    lst = [str(Path(x)) for x in mw._photo_list()]
    chk(lst.index(str(V)) < len(lst) - 1, "D 표본 차례 — 동영상 뒤에 다음이 있음", str([Path(x).name for x in lst]))
    mw.activateWindow(); mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_F5)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = getattr(mw, "_present", None)
    chk(pres is not None, "D 동영상에서 F5 → 슬라이드쇼(종전 'PDF 를 먼저')")
    if pres is not None:
        pp = pres.__dict__.get("_polyvid_present")
        pump(lambda: pp is not None and pp.playing(), 8)
        chk(pp is not None and pp.playing() and pp.path == str(V), "D 발표 창에서 처음부터 재생")
        chk(pb.player is None, "D 본문 재생기는 놓음(소리 둘이 겹치지 않게)")
        pump(lambda: pp.surface.isVisible(), 5)
        chk(pp.surface.isVisible() and pp.surface.geometry() == pres._label.rect(), "D 재생 면이 그림 칸에")
        QTest.keyClick(pres, Qt.Key.Key_Space); pump(timeout=0.3)
        chk(not pp.playing() and str(pres._path) == str(V), "D Space → 멈춤(넘기지 않음)")
        QTest.keyClick(pres, Qt.Key.Key_Space); pump(lambda: pp.playing(), 3)
        chk(pp.playing(), "D Space → 다시 재생")
        QTest.keyClick(pres, Qt.Key.Key_Right); pump(timeout=0.5)
        chk(str(pres._path) == str(V2) and pp.path == str(V2), "D → 넘기면 앞 것을 놓고 다음 동영상을 처음부터", str(pres._path))
        QTest.keyClick(pres, Qt.Key.Key_Right); pump(timeout=0.5)
        chk(str(pres._path) == str(P) and pp.player is None and pp.path is None and not pp.surface.isVisible(), "D 사진 차례면 재생기 놓음", str(pres._path))
        QTest.keyClick(pres, Qt.Key.Key_Left); pump(timeout=0.3)
        QTest.keyClick(pres, Qt.Key.Key_Left); pump(lambda: pp.playing(), 5)
        chk(pp.path == str(V) and pp.playing(), "D ← 돌아오면 다시 처음부터 재생")
        # E — 자동 넘김
        pp.player.setPosition(3000)
        pres.set_auto_interval(1)
        t0 = time.monotonic()
        pump(timeout=1.6)
        chk(str(pres._path) == str(V), "E 재생 중에는 간격이 지나도 넘기지 않음")
        pump(lambda: str(pres._path) != str(V), 8)
        chk(str(pres._path) != str(V) and time.monotonic() - t0 >= 2.0, "E 끝나면 다음으로", "%s %.1f초" % (Path(str(pres._path)).name, time.monotonic() - t0))
        pres.set_auto_interval(0)
        rel = []
        _orig = pp.release
        pp.release = lambda: (rel.append(1), _orig())
        pres.close(); pump(timeout=0.5)
        chk(bool(rel), "E 닫으면 재생기 놓음")
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
