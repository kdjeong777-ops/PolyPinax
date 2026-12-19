# -*- coding: utf-8 -*-
"""261211-182: 소리 장치 깨워 두기 — 재생 시작·자리 옮김 때 소리가 늘어져 쇳소리가 나고 느려지던 것 (동영상 보기 SOT §6.1).

장치를 여는 시간은 PC 마다 달라 늘어짐 자체는 재지 않는다(실측은 SOT). 실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다),
표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
  A 동영상을 열면(재생 전) 소리 없는 재생기 하나가 돈다 · 메인을 세우지 않는다(< 0.2초) · 자료가 정말 무음
  B 재생·슬라이드쇼·다른 동영상에서도 하나만 · 재생이 멎은 지 `IDLE_S` 뒤에는 놓는다(절전을 막지 않게) · 다시 재생하면 다시 켠다
수정 전 코드로 실패한다(`video_warm` 없음)."""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_warm_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "소리 장치 깨워 두기 261219", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, 52)     # DeferredDelete — 앱(exec)처럼 놓은 재생기를 지운다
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vwarm_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=%g" % dur,
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=180)
        return p

    V = make("가 긴 영상.mp4", 20)
    V2 = make("나 둘째.mp4", 10)
    chk(V.is_file() and V2.is_file(), "표본 만듦")
    now = time.time()
    for i, f in enumerate((V2, V)):
        os.utime(f, (now - 300 + i * 60, now - 300 + i * 60))

    from viewer.app import MainWindow
    from viewer.video_player import for_view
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
    pb = for_view(mv, mw)

    from viewer import video_warm as W
    from PyQt6.QtMultimedia import QMediaPlayer

    def warms():
        return [p for p in app.findChildren(QMediaPlayer, "polyvidAudioWarm") if p.source().toString()]
    chk(pump(lambda: W._warm is not None and W._warm.player is not None and W._warm.player.isPlaying(), 5) and pb.player is None, "A 동영상을 열면 재생 전에 깨움")
    chk(not any(W.silence()[44:]) and len(W.silence()) == 44 + 8000 * 2 * W.SILENCE_S, "A 무음 자료")
    W._warm.drop(); pump(timeout=0.2)
    t0 = time.perf_counter(); W.touch(); dt = time.perf_counter() - t0
    chk(dt < 0.2, "A 켤 때 메인을 세우지 않음", "%.3f초" % dt)
    pb.play(); chk(pump(lambda: pb.player is not None and pb.player.position() > 300, 10), "B 본문 재생")
    w0 = W._warm.player
    pb.player.setPosition(8000); pump(lambda: pb.player.position() > 8000, 5)
    mw._photo_open_file(str(V2)); pump(lambda: str(pb.path) == str(V2)); pb.play(); pump(lambda: pb.player is not None and pb.player.position() > 300, 10)
    chk(W._warm.player is w0 and len(warms()) == 1, "B 자리 옮김·다른 동영상에도 하나", str(len(warms())))
    W._warm.last -= W.IDLE_S + 1
    pump(lambda: W._warm.last > time.monotonic() - 5, 3)
    W._warm.check(); chk(W._warm.player is not None, "B 재생 중에는 놓지 않음")
    pb.pause(); pump(timeout=0.4)
    W._warm.last -= W.IDLE_S + 1; W._warm.check()
    chk(W._warm.player is None and not W._warm._t.isActive(), "B 멎은 지 오래면 놓음(절전)")
    pb.play(); chk(pump(lambda: W._warm.player is not None, 5), "B 다시 재생하면 다시 켬")
    pb._open_full(str(V2), 0); pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pp = mw._present.__dict__.get("_polyvid_present")
    chk(pump(lambda: pp.player is not None and pp.player.position() > 300, 10) and W._warm.player is not None, "B 슬라이드쇼")
    mw._present.close(); pump(timeout=0.3)
finally:
    try:
        for w in QApplication.topLevelWidgets():
            w.close()
        pump(timeout=0.3)
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
