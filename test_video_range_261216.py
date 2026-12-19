# -*- coding: utf-8 -*-
"""구간 창 손보기 (동영상 보기 SOT §4.11, 261211-107 사용자 지시).

A. 영상이 칸에 꽉 차게(비율 유지) — 종전 띄우기 전 칸 크기(98×28)로 한 번만 맞춰 작은 조각으로 보였다
B. 탐색바 위 [ ] 표식 — 실제 마우스로 시작 표식을 끌면 시작 칸이 따라가고, 멈춘 채 그 자리 화면을 보인다
C. 시작·끝 칸은 위·아래 단추 칸 — 위 화살표 키 0.1초, 표식이 따라감, 그 자리 화면
D. 재생하지 않은 채 탐색바를 누르면 그 자리로 곧바로 옮기고 그 화면을 그린다
E. 재생·멈춤 단추는 아이콘(글자 '❚❚' 아님)
실제 위젯·실제 마우스·키 이벤트(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 ffmpeg 로 만든다.
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QAbstractSpinBox
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_range_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "구간 창", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_io, video_edit as VE
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)


from PyQt6.QtWidgets import QWidget


class MW(QWidget):
    def _photo_prefs(self):
        return {"video_muted": True}


def shown_box(view):
    """칸에서 검정이 아닌 곳의 상자(영상이 그려진 자리)."""
    img = view.viewport().grab().toImage()
    xs, ys = [], []
    for y in range(0, img.height(), 3):
        for x in range(0, img.width(), 3):
            c = img.pixelColor(x, y)
            if c.red() + c.green() + c.blue() > 60:
                xs.append(x); ys.append(y)
    return (img.width(), img.height(), (max(xs) - min(xs)) if xs else 0, (max(ys) - min(ys)) if ys else 0), img


HOST = MW()
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_range_"))
try:
    V = tmp / "구간.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=8",
                    "-c:v", "libx264", "-g", "10", "-pix_fmt", "yuv420p", str(V)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    chk(V.is_file(), "표본 만듦")

    d = VE.RangeDialog(HOST, V, "videoCut", "구간", "안내", 1.0, 6.0, 8.0)
    d.resize(900, 650); d.show()
    pump(lambda: d.player.duration() > 0, 5); pump(lambda: shown_box(d.view)[0][2] > 0, 5); pump(timeout=0.8)

    # A — 꽉 차게
    (W, H, bw, bh), img0 = shown_box(d.view)
    chk(bw >= 0.9 * W or bh >= 0.9 * H, "A 영상이 칸에 꽉 참(비율 유지 — 한 변이 칸의 90% 이상)", "칸 %dx%d · 영상 %dx%d" % (W, H, bw, bh))
    chk(abs(bw / max(1, bh) - 16 / 9) < 0.12, "A 비율 유지(16:9)", "%dx%d" % (bw, bh))
    d.resize(700, 560); pump(timeout=0.5)
    (W2, H2, bw2, bh2), _ = shown_box(d.view)
    chk(bw2 >= 0.9 * W2 or bh2 >= 0.9 * H2, "A 창 크기를 바꿔도 다시 맞춤", "칸 %dx%d · 영상 %dx%d" % (W2, H2, bw2, bh2))
    d.resize(900, 650); pump(timeout=0.5)

    # E — 아이콘
    b = d.btn_play
    chk(b.text() == "" and not b.icon().isNull(), "E 재생 단추는 아이콘(글자 없음)", repr(b.text()))
    k0 = b.icon().cacheKey()
    QTest.mouseClick(b, Qt.MouseButton.LeftButton); pump(lambda: d.playing(), 3); pump(timeout=0.2)
    chk(d.playing() and b.text() == "" and b.icon().cacheKey() != k0, "E 재생 중 멈춤 아이콘(글자 '❚❚' 아님)", repr(b.text()))
    QTest.mouseClick(b, Qt.MouseButton.LeftButton); pump(lambda: not d.playing(), 3)

    # B — 표식 끌기
    s = d.slider
    marks = getattr(s, "marks", None)
    chk(marks is not None and abs(marks[0] - 1000) < 60 and abs(marks[1] - 6000) < 60, "B 탐색바에 [ ] 표식(시작·끝 자리)", str(marks))
    if marks is not None:
        y = s.height() // 2
        x0 = int(round(s.x_of(1000)))
        x1 = int(round(s.x_of(3000)))
        _, before = shown_box(d.view)
        QTest.mousePress(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(x0, y))
        for x in range(x0, x1 + 1, 6):
            QTest.mouseMove(s, QPoint(x, y)); pump(timeout=0.02)
        QTest.mouseMove(s, QPoint(x1, y))
        pump(timeout=0.6)
        QTest.mouseRelease(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(x1, y))
        pump(timeout=0.4)
        va = d.ed_a.value() if hasattr(d.ed_a, "value") else VE.parse_time(d.ed_a.text())
        chk(va is not None and abs(va - 3.0) < 0.15, "B 시작 표식을 끌면 시작 칸이 따라감", str(va))
        chk(not d.playing() and abs(d.player.position() - 3000) < 200, "B 끄는 동안 그 자리(멈춘 채)", str(d.player.position()))
        _, after = shown_box(d.view)
        chk(after != before, "B 그 자리 화면을 보임(그림이 바뀜)")
        chk(abs(s.marks[0] - int(va * 1000)) < 60, "B 표식 자리 = 시작 칸", str(s.marks))
        # 시작이 끝을 넘지 못함
        QTest.mousePress(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(x1, y))
        QTest.mouseMove(s, QPoint(s.width() - 2, y)); pump(timeout=0.2)
        QTest.mouseRelease(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(s.width() - 2, y))
        chk(d.ed_a.value() < d.ed_b.value(), "B 시작은 끝을 넘지 못함", "%s %s" % (d.ed_a.value(), d.ed_b.value()))
        d.ed_a.setValue(3.0); pump(timeout=0.3)

    # C — 위·아래 단추 칸
    chk(isinstance(d.ed_a, QAbstractSpinBox) and isinstance(d.ed_b, QAbstractSpinBox), "C 시작·끝은 위·아래 단추 칸")
    if isinstance(d.ed_b, QAbstractSpinBox):
        e0 = d.ed_b.value()
        d.ed_b.setFocus(); pump(timeout=0.1)
        QTest.keyClick(d.ed_b, Qt.Key.Key_Up); pump(timeout=0.4)
        chk(abs(d.ed_b.value() - (e0 + 0.1)) < 0.01, "C 위 화살표 = 0.1초 뒤로", "%s → %s" % (e0, d.ed_b.value()))
        chk(abs(s.marks[1] - int(d.ed_b.value() * 1000)) < 60 and abs(d.player.position() - d.ed_b.value() * 1000) < 200,
            "C 표식·화면이 칸을 따라감", "%s %s" % (s.marks, d.player.position()))
        QTest.keyClick(d.ed_b, Qt.Key.Key_Down); QTest.keyClick(d.ed_b, Qt.Key.Key_Down); pump(timeout=0.2)
        chk(abs(d.ed_b.value() - (e0 - 0.1)) < 0.01, "C 아래 화살표 = 0.1초 앞으로", str(d.ed_b.value()))
    d.release(); d.close(); pump(timeout=0.3)

    # D — 재생하지 않은 채 누르기
    d = VE.RangeDialog(HOST, V, "videoCut", "구간", "안내", 0.0, 8.0, 8.0)
    d.resize(900, 650); d.show()
    pump(lambda: d.player.duration() > 0, 5); pump(lambda: shown_box(d.view)[0][2] > 0, 5); pump(timeout=0.8)
    (_, _, bw0, _), img_open = shown_box(d.view)
    chk(bw0 > 0, "D 연 채(재생 전) 첫 화면이 보임", str(bw0))
    s = d.slider
    x = int(s.width() * 0.7)
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(x, s.height() // 2))
    pump(timeout=0.8)
    want = s.minimum() + (s.maximum() - s.minimum()) * 0.7
    chk(not d.playing() and abs(d.player.position() - want) < 600, "D 누른 자리로 곧바로(재생 없이)", "%d vs %d" % (d.player.position(), want))
    _, img_after = shown_box(d.view)
    chk(img_after != img_open, "D 그 자리 화면을 그림")
    d.release(); d.close(); pump(timeout=0.3)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
