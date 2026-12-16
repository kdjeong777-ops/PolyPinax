# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P2 — 사진 모드 본문 재생 (동영상 보기 SOT §4.4·§4.5·§4.7, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본 동영상은 ffmpeg.exe 로 직접 만든다
(없으면 명시적 SKIP). 키는 실제 키 이벤트(QTest)로 본문 뷰에 보낸다.
A. 동영상을 고르면 조작 줄만 — 재생기를 만들지 않는다(파일을 열지 않음, 자동 재생 기본 끔)
B. Space → 재생, 첫 프레임이 오면 재생 면이 **쪽 자리**에 보인다
C. 키 — L·J 5초 앞·뒤, `.` 멈추고 한 프레임, `]` 속도 1.5배, M 소리 끔(설정 `picture.video_muted` 에 남음)
D. 창 단축키보다 먼저 — 같은 키(M)의 창 단축키가 있어도 동영상을 볼 때는 재생 키
E. 확대를 바꾸면 재생 면이 새 쪽 자리를 따라온다
F. 다른 파일로 넘기면 재생기를 놓는다 — 그 동영상 파일 이름을 바로 바꿀 수 있다(손잡이를 쥐지 않음), 키는 다시 창 몫
G. 세로 동영상(회전 메타 90°) — 쪽·재생 면이 세로, 그린 그림도 세로(Qt 가 회전을 맞춘다 — §3.1 실측)
H. `picture.video_autoplay` 를 켜면 고르자마자 재생
I. 사진 모드를 끄면 재생기를 놓는다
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
QCoreApplication.setApplicationName("polypdf_video_play_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 재생", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_io
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_play_"))
try:
    from PIL import Image
    Image.new("RGB", (64, 48), (90, 120, 200)).save(tmp / "가 사진.jpg")
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def ff(*a):
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error"] + list(a), capture_output=True, creationflags=NOWIN, timeout=120)

    land = tmp / "나 가로.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=12", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(land))
    base = tmp / "_base.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(base))
    port = tmp / "다 세로.mov"
    ff("-display_rotation", "90", "-i", str(base), "-c", "copy", str(port))
    base.unlink()
    chk(land.is_file() and port.is_file(), "표본 동영상 둘")

    from PyQt6.QtTest import QTest
    from PyQt6.QtGui import QShortcut, QKeySequence
    from viewer.app import MainWindow
    from viewer import video_player
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    pic.pop("video_autoplay", None)
    pic.pop("video_muted", None)
    mw._photo_apply_view_kind()
    bt = mw.bookmark_tree
    bt.load_folder(tmp)
    mw._set_photo_mode(True)
    pump(lambda: len(list(bt._iter_file_nodes())) >= 3)
    mv = mw.main_view

    def open_(p):
        mw._photo_open_file(str(p))
        pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(p))
        pump(timeout=0.3)

    def page_rect():
        return mv.view.mapFromScene(mv._page_item.sceneBoundingRect()).boundingRect()

    def near(a, b, tol=3):
        return all(abs(x - y) <= tol for x, y in ((a.x(), b.x()), (a.y(), b.y()), (a.width(), b.width()), (a.height(), b.height())))

    # A
    open_(land)
    pb = mv.__dict__.get("_polyvid")
    chk(pb is not None and pb.bar.isVisible(), "A 동영상을 고르면 조작 줄")
    chk(pb is not None and pb.player is None and not pb.surface.isVisible(), "A 재생기는 아직 없다(파일을 열지 않음)")
    # B
    mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_Space)
    stall, last, t0 = 0.0, time.monotonic(), time.monotonic()
    while time.monotonic() - t0 < 8 and not (pb.player is not None and pb.surface.isVisible()):
        app.processEvents(); n = time.monotonic(); stall = max(stall, n - last); last = n; time.sleep(0.005)
    chk(stall < 1.0, "B 재생 시작 동안 메인 최장 정지 < 1초(응답성 SOT)", "%.3f" % stall)
    print("    재생 시작 최장 정지 %.3f초 · 첫 프레임까지 %.2f초" % (stall, time.monotonic() - t0))
    chk(pb.playing(), "B Space → 재생")
    chk(pb.surface.isVisible() and near(pb.surface.geometry(), page_rect()), "B 재생 면이 쪽 자리에",
        "%s vs %s" % (pb.surface.geometry(), page_rect()))
    # C
    pump(lambda: pb.player.position() > 300, 5)
    p0 = pb.player.position()
    QTest.keyClick(mv.view, Qt.Key.Key_L)
    pump(lambda: pb.player.position() >= p0 + 4500, 3)
    chk(pb.player.position() >= p0 + 4500, "C L → 5초 앞", "%d → %d" % (p0, pb.player.position()))
    p1 = pb.player.position()
    QTest.keyClick(mv.view, Qt.Key.Key_J)
    pump(lambda: pb.player.position() <= p1 - 4000, 3)
    chk(pb.player.position() <= p1 - 4000, "C J → 5초 뒤", "%d → %d" % (p1, pb.player.position()))
    QTest.keyClick(mv.view, Qt.Key.Key_Period)
    pump(lambda: not pb.playing(), 2)
    chk(not pb.playing(), "C . → 멈추고 한 프레임")
    QTest.keyClick(mv.view, Qt.Key.Key_BracketRight)
    chk(abs(pb.player.playbackRate() - 1.5) < 1e-6 and pb.btn_speed.text() == "1.5×", "C ] → 1.5배", pb.btn_speed.text())
    # D — 창에 같은 키 단축키가 있어도
    hit = []
    sc = QShortcut(QKeySequence(Qt.Key.Key_M), mw)
    sc.activated.connect(lambda: hit.append(1))
    QTest.keyClick(mv.view, Qt.Key.Key_M)
    pump(timeout=0.2)
    chk(pic.get("video_muted") is True and pb.audio.isMuted(), "C M → 소리 끔·설정에 남음")
    chk(not hit, "D 동영상을 볼 때 M 은 창 단축키가 아니라 재생 키")
    # E
    before = page_rect()
    mv._zoom_by(1.5)
    pump(timeout=0.5)
    chk(page_rect().width() > before.width() * 1.2, "E 확대가 쪽 자리를 바꿨다", "%s → %s" % (before, page_rect()))
    chk(near(pb.surface.geometry(), page_rect()), "E 확대 뒤에도 재생 면 = 쪽 자리", "%s vs %s" % (pb.surface.geometry(), page_rect()))
    # E2 — 261211-118(입력 장치 SOT·동영상 보기 SOT §4.4): 확대한 뒤 본문을 두 번 누르면 쪽 맞춤(PDF·사진과 같은 규칙) — 재생 중에도
    pb.play(); pump(lambda: pb.playing(), 3)
    _vp = mv.view.viewport()
    QTest.mouseDClick(_vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(_vp.width() // 2, _vp.height() // 2))
    pump(timeout=0.5)
    chk(mv.shown_fit() == mv.FIT_PAGE and near(pb.surface.geometry(), page_rect()), "E2 확대 뒤 두 번 클릭 → 쪽 맞춤(재생 중)·재생 면 따라감", str(mv.shown_fit()))
    pb.pause(); pump(timeout=0.2)
    # F0 — 파일 작업(지우기·이동·이름 바꾸기) 앞 핸들 놓기 한 길(`_on_release_file`)이 재생기도 놓는다(R3)
    pb.play(); pump(lambda: pb.playing(), 3)
    mw._on_release_file(str(land))                 # 261211-117: 놓기는 줄 세운 호출 — 실제 파일 작업처럼 이벤트 고리를 한 번 돌린 뒤
    from PyQt6.QtCore import QEventLoop, QTimer
    _lp = QEventLoop(); QTimer.singleShot(300, _lp.quit); _lp.exec()
    moved = tmp / "나 가로 바꿈.mp4"
    try:
        os.rename(land, moved); os.rename(moved, land); ok = True
    except OSError as e:
        ok = False; print("   ", e)
    chk(pb.player is None and ok, "F 재생 중 파일 작업 앞 핸들 놓기 → 재생기도 놓아 이름을 바꿀 수 있다", "player=%r path=%r" % (pb.player, pb.path))
    open_(land)
    # F
    pb.play(); pump(timeout=0.3)
    open_(tmp / "가 사진.jpg")
    chk(pb.player is None and not pb.surface.isVisible() and not pb.bar.isVisible(), "F 다른 파일로 넘기면 재생기를 놓는다")
    _lp = QEventLoop(); QTimer.singleShot(500, _lp.quit); _lp.exec()   # 261211-117: 놓은 재생기는 deleteLater — 앱처럼 이벤트 고리를 돌린 뒤
    moved = tmp / "나 가로 바꿈.mp4"
    try:
        os.rename(land, moved); os.rename(moved, land); ok = True
    except OSError as e:
        ok = False; print("   ", e)
    chk(ok, "F 놓은 뒤 그 동영상 이름을 바로 바꿀 수 있다(손잡이 없음)")
    QTest.keyClick(mv.view, Qt.Key.Key_M)
    pump(timeout=0.2)
    chk(hit, "F 사진일 때 M 은 다시 창 단축키")
    sc.setEnabled(False)
    # G
    open_(port)
    r = page_rect()
    chk(r.height() > r.width(), "G 세로 동영상 — 쪽이 세로", "%dx%d" % (r.width(), r.height()))
    pb.play()
    pump(lambda: pb.surface.isVisible(), 8)
    pump(timeout=0.6)
    img = pb.surface.grab().toImage()
    xs, ys = [], []
    for y in range(0, img.height(), 3):
        for x in range(0, img.width(), 3):
            c = img.pixelColor(x, y)
            if c.red() + c.green() + c.blue() > 60:
                xs.append(x); ys.append(y)
    bw, bh = (max(xs) - min(xs), max(ys) - min(ys)) if xs else (0, 0)
    chk(bh > bw * 1.3, "G 그린 그림도 세로(회전 메타를 Qt 가 맞춤)", "%dx%d" % (bw, bh))
    # H
    pic["video_autoplay"] = True
    open_(tmp / "가 사진.jpg")
    open_(land)
    pump(lambda: pb.playing(), 8)
    chk(pb.playing(), "H 자동 재생을 켜면 고르자마자 재생")
    # I
    mw._set_photo_mode(False)
    pump(timeout=0.5)
    chk(pb.player is None and not pb.bar.isVisible(), "I 사진 모드를 끄면 재생기를 놓는다")
    pic["video_autoplay"] = False
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
