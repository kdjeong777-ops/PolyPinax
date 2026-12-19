# -*- coding: utf-8 -*-
"""261211-188: 타이틀 동영상·링크 동영상 겹도 소리 장치가 열린 뒤 재생 (발표 SOT §6.11·§6.10, 동영상 보기 SOT §6.1).

장치를 여는 시간은 PC 마다 달라 늘어짐은 재지 않는다(실측은 SOT) — 소리 없는 표본으로 차례만 본다. ffmpeg.exe 없으면 명시적 SKIP.
  A 타이틀 동영상 — 첫 화면으로 서 있다가 무음 재생기가 돌기 시작한 뒤 재생 · 되풀이 · 재생 중에는 놓지 않음
  B 음악이 있으면 동영상에 소리 출력을 붙이지 않는다(늘어질 일이 없다) · 음악은 바로
  C 링크 겹 — 같은 길 · 기다리는 동안 ⏸·화면 숨기기(붙잡기)·닫기
  D 장치가 끝내 안 열려도 READY_WAIT_S 뒤에는 재생 · 이미 깨어 있으면 바로
수정 전 코드로 실패한다(바로 재생했다)."""
import os, sys, tempfile, shutil, time, subprocess, wave
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_title_warm_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "타이틀 소리 장치 261219", echo=False, watch_ms=0)    # 링크 겹은 앱 모달 — 감시가 닫지 않게
fails, errs = [], []


def _hook(t, e, tb):
    import traceback
    errs.append("%s: %s" % (t.__name__, e))
    traceback.print_exception(t, e, tb, file=sys.stdout)


sys.excepthook = _hook


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, 52)
        if cond is not None and cond():
            return True
        time.sleep(0.005)
    return cond is None


from viewer import video_io, video_warm as W, title_styles as TS
from viewer.widgets.pres_title import TitleCover
from viewer.widgets.media_overlay import MediaOverlay
from PyQt6.QtMultimedia import QMediaPlayer
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)
ST = QMediaPlayer.PlaybackState
W.READY_WAIT_S = 20.0                                          # 차례를 보는 동안은 장치가 바빠 늦게 열려도 기다린다(한도는 D)
d = Path(tempfile.mkdtemp(prefix="polypdf_twarm_"))
try:
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=3", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=stereo", "-t", "3", "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", str(d / "v.mp4")],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=60)
    with wave.open(str(d / "m.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(bytes(8000 * 2 * 5))
    host = QWidget(); host.resize(960, 540); host.show()

    def warm_on():
        return W._warm is not None and W._warm.player is not None and W._warm.player.position() > 0

    def cover(music=False):
        return TitleCover(host, None, TS.Style(d, {"items": [{"file": "v.mp4"}], "music": {"file": "m.wav"} if music else None}), "v.mp4")

    def early(p):
        """무음 재생기가 돌기 전에 재생을 시작했나."""
        t = time.monotonic()
        while time.monotonic() - t < 18:
            app.processEvents(); QCoreApplication.sendPostedEvents(None, 52)
            on = warm_on()
            if p.playbackState() == ST.PlayingState:
                print('      재생까지 %.2f초' % (time.monotonic() - t))
                return not on
            time.sleep(0.002)
        return None

    # A
    c = cover()
    chk(early(c._player) is False, "A 타이틀 동영상은 소리 장치가 열린 뒤 재생")
    chk(pump(lambda: c._player.position() > 2000, 8) and pump(lambda: c._player.position() < 1000, 5), "A 끝나면 되풀이")
    if W._warm is not None and W._warm.player is not None:
        W._warm.last -= W.IDLE_S + 1
        pump(lambda: W._warm.last > time.monotonic() - 5, 3); W._warm.check()
    chk(warm_on(), "A 재생 중에는 놓지 않는다")
    c.close_cover(); pump(timeout=0.3)
    c = cover(); t0 = time.monotonic()
    chk(early(c._player) is False and time.monotonic() - t0 < 0.5, "D 이미 깨어 있으면 바로 재생")
    c.close_cover(); pump(timeout=0.3)
    if W._warm is not None:
        W._warm.drop(); pump(timeout=0.3)

    # B
    c = cover(True)
    chk(c._player.audioOutput() is None and c._music.audioOutput() is not None, "B 음악이 있으면 동영상에 소리 출력이 없다")
    t0 = time.monotonic()
    chk(pump(lambda: c._player.playbackState() == ST.PlayingState and c._music.playbackState() == ST.PlayingState, 5) and time.monotonic() - t0 < 1.0
        and not c._player.findChild(QTimer, "polyvidAwaitAudio"), "B 둘 다 기다리지 않고 재생")
    c.close_cover(); pump(timeout=0.3)

    # C
    it = [{"type": "video", "path": str(d / "v.mp4"), "name": "v"}]
    o = MediaOverlay(host); o.show_items(it)
    chk(early(o._player) is False, "C 링크 겹도 소리 장치가 열린 뒤 재생")
    o.close(); pump(timeout=0.3)
    if W._warm is not None:
        W._warm.drop(); pump(timeout=0.3)
    o = MediaOverlay(host); o.show_items(it); pump(timeout=0.1); o._toggle_play(); pump(timeout=2.5)
    chk(o._player.playbackState() != ST.PlayingState and o._player.position() == 0, "C 기다리는 동안 ⏸ 를 누르면 재생하지 않는다")
    o._toggle_play()
    chk(pump(lambda: o._player.position() > 200, 6), "C 다시 ▶ 를 누르면 재생")
    o.close(); pump(timeout=0.3)
    if W._warm is not None:
        W._warm.drop(); pump(timeout=0.3)
    o = MediaOverlay(host); o.show_items(it); o.close(); pump(timeout=2.0)
    chk(o._player is None and not errs, "C 기다리는 동안 닫아도 조용", str(errs))

    if hasattr(W, "hold"):
        W._warm.drop(); pump(timeout=0.3)
        o = MediaOverlay(host); o.show_items(it); pump(timeout=0.1)
        had = W.hold(o._player); pump(timeout=2.5)
        chk(had and o._player.playbackState() != ST.PlayingState and not W.hold(o._player), "C 기다리는 동안 붙잡으면 장치가 열려도 재생하지 않는다")
        o.close(); pump(timeout=0.3)
    src = (Path(__file__).resolve().parent / "viewer" / "widgets" / "pres_cover.py").read_text(encoding="utf-8")
    chk("video_warm.hold(p)" in src, "C 화면 숨기기도 같은 붙잡기")

    # D — 끝내 안 열림
    if hasattr(W, "play"):
        W._warm.drop(); pump(timeout=0.3)
        real, W.ready, W.READY_WAIT_S = W.ready, (lambda: False), 0.6
        c = cover(); t0 = time.monotonic()
        ok = pump(lambda: c._player.playbackState() == ST.PlayingState, 5)
        chk(ok and time.monotonic() - t0 > 0.5, "D 장치가 안 열려도 기다림 한도 뒤에는 재생")
        W.ready = real; c.close_cover(); pump(timeout=0.3)
    else:
        chk(False, "D 기다렸다 재생하는 길이 있다")
except Exception:                                              # noqa: BLE001 — 본문이 도중에 끝나도 판정은 낸다
    _hook(*sys.exc_info())
finally:
    shutil.rmtree(d, ignore_errors=True)

chk(not errs, "예외 없음", str(errs))
print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
