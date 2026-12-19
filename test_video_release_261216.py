# -*- coding: utf-8 -*-
"""재생기 놓기 교착 (동영상 보기 SOT §6.1, 261211-117 — 사용자 보고 '영상 뷰어 작업 중 응답 없음').

멈춘 개발판 스택: 구간 창을 닫을 때 메인이 파이썬에서 부른 `QMediaPlayer.stop()` 안에서 Qt 잠금을 기다리고, FFmpeg 백엔드
스레드는 그 잠금을 쥔 채 GIL 을 기다렸다(교착). 고친 길: 놓을 때 `stop`·`setSource(QUrl())`·`setVideoOutput(None)` 을
파이썬에서 부르지 않고 `deleteLater` 만(`video_player.drop_player`).
A. 실제 구간 창 — 재생 중 닫기: 놓는 동안 파이썬에서 stop·setSource·setVideoOutput 을 부르지 않음 · 메인 최장 정지 < 0.6초(수정 전 1.0~1.4초)
B. 실제 본문 재생기(MainWindow·사진 모드) — 재생 중 다른 파일로 넘김·놓기도 같음
C. 앱처럼 — 이벤트 고리 안에서 놓고 파일 작업이 기다리는 중첩 고리(`_run_merge_job`) 안에서 이름 바꾸기가 된다(손잡이를 곧 놓음)
D. 배경 ffmpeg 우선순위(261211-183 — 사용자 보고 '시스템이 전반적으로 느려지는 느낌') · 소리 출력 만드는 길 하나
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QWidget
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_release_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "재생기 놓기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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
        time.sleep(0.005)
    return cond is None


class Beat:
    def __init__(self):
        self.t = QTimer(); self.t.timeout.connect(self._tick)
        self.last = time.perf_counter(); self.worst = 0.0

    def _tick(self):
        now = time.perf_counter()
        self.worst = max(self.worst, now - self.last)
        self.last = now

    def start(self):
        self.last = time.perf_counter(); self.worst = 0.0; self.t.start(10)

    def stop(self):
        self.t.stop(); return self.worst


from viewer import video_io
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)

from PyQt6.QtMultimedia import QMediaPlayer
calls = []
_real = {n: getattr(QMediaPlayer, n) for n in ("stop", "setSource", "setVideoOutput")}


def spy(name):
    real = _real[name]

    def f(self, *a):
        if name == "stop" or (name == "setSource" and (not a or a[0].isEmpty())) or (name == "setVideoOutput" and a and a[0] is None):
            calls.append(name)
        return real(self, *a)
    return f


for n in _real:
    setattr(QMediaPlayer, n, spy(n))

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_release_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur=8):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=%g" % dur,
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p
    V1, V2 = make("가.mp4"), make("나.mp4")
    chk(V1.is_file() and V2.is_file(), "표본 만듦")

    # A — 실제 구간 창
    from viewer import video_edit as VE
    host = QWidget(); host.resize(900, 650); host.show()
    RD = VE._range_dialog_class()
    worst_a, rel_calls = 0.0, []
    for i in range(3):
        d = RD(host, str(V1), "videoCut", "t", "", 0.0, 4.0, 8.0)
        d.show()
        pump(lambda: d.player is not None, 3)
        d.player.play()
        pump(lambda: d.player.position() > 300, 5)
        d.player.setPosition(3000); pump(timeout=0.1)
        calls.clear()
        b = Beat(); b.start()
        d.release(); d.close(); d.deleteLater()
        pump(timeout=1.5)
        worst_a = max(worst_a, b.stop())
        rel_calls += calls
    chk(not rel_calls, "A 구간 창을 닫을 때 파이썬에서 stop·setSource·setVideoOutput 을 부르지 않음", str(sorted(set(rel_calls))))
    chk(worst_a < 0.6, "A 재생 중 구간 창 닫기 — 메인 최장 정지 < 0.6초", "%.2f초" % worst_a)

    # B — 실제 본문 재생기
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_filter"):
        pic.pop(k, None)
    pic["video_muted"] = True
    pic["video_autoplay"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    from test_fixtures import wait_main_open           # 검사 작성 SOT §14.7.2 의 28
    mw._on_bookmark_activated(str(V1), 0)
    wait_main_open(mw)
    pump(lambda: mv.__dict__.get("_polyvid") is not None and mv.__dict__["_polyvid"].playing(), 8)
    pb = mv.__dict__.get("_polyvid")
    chk(pb is not None and pb.playing(), "B 본문 자동 재생")
    pump(timeout=0.4)
    calls.clear()
    b = Beat(); b.start()
    mw._on_bookmark_activated(str(V2), 0)              # 재생 중 다른 동영상으로 — 앞 재생기를 놓는다
    wait_main_open(mw)
    pump(timeout=1.5)
    worst_b = b.stop()
    chk(not calls, "B 재생 중 넘길 때 파이썬에서 stop·setSource·setVideoOutput 을 부르지 않음", str(sorted(set(calls))))
    chk(worst_b < 0.6, "B 재생 중 다른 동영상으로 넘기기 — 메인 최장 정지 < 0.6초", "%.2f초" % worst_b)

    # C — 놓은 뒤 이름 바꾸기
    pb = mv.__dict__.get("_polyvid")
    pump(lambda: pb is not None and pb.playing(), 8)
    from PyQt6.QtCore import QEventLoop
    res = {}

    def file_op():                                     # 앱의 파일 작업 입구(`_file_op_bg`): 놓기 → 중첩 고리에서 기다리며 이름 바꾸기
        from viewer import video_player
        video_player.release_all(mw)
        lp = QEventLoop(); QTimer.singleShot(500, lp.quit); lp.exec()
        try:
            os.rename(V2, tmp / "다.mp4"); res["ok"] = True
        except OSError as e:
            res["ok"] = False; res["e"] = e
        app.quit()
    QTimer.singleShot(0, file_op)
    QTimer.singleShot(5000, app.quit)
    app.exec()
    chk(res.get("ok") and (tmp / "다.mp4").is_file(), "C 놓은 뒤 중첩 고리 안에서 그 동영상 이름 바꾸기가 됨", str(res.get("e", "")))

    # D — 배경 ffmpeg 는 낮은 우선순위 · 소리 출력은 audio_output 한 길 (261211-183, 수정 전 실패)
    if os.name == "nt":
        import ctypes
        k32 = ctypes.WinDLL("kernel32"); k32.GetPriorityClass.argtypes = [ctypes.c_void_p]
        got = []
        video_io.scrub_frames(tmp / "다.mp4", 4.0, on_proc=lambda p: got.append(k32.GetPriorityClass(int(p._handle))))
        chk(got == [0x4000], "D 미리보기 띠 ffmpeg 가 낮은 우선순위로 돈다", str([hex(g) for g in got]))
    bad = [p.name for p in Path(video_io.__file__).parent.rglob("*.py") if "_vendor" not in p.parts
           and p.read_text(encoding="utf-8").count("QAudioOutput(") > (p.name == "video_player.py")]      # 261211-185: viewer 전체
    chk(not bad and "audio_output" in dir(__import__("viewer.video_player", fromlist=["x"])), "D 소리 출력은 video_player.audio_output 한 길(GIL 교착)", str(bad))

    mw._set_photo_mode(False)
    mw.close()
finally:
    for n, f in _real.items():
        setattr(QMediaPlayer, n, f)
    pump(timeout=0.3)
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
