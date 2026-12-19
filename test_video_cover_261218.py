# -*- coding: utf-8 -*-
"""261211-173: 슬라이드쇼가 다른 창에 가려지면 동영상 멈춤(동영상 보기 SOT §4.24).

가려진 몫(Win32)만 값으로 바꿔 넣고 나머지는 실제 길 — 실제 MainWindow·발표 창·재생기·메뉴·타이머.
  A 순수 — 겹친 창은 한 번만 세고 창 밖은 세지 않음 · 손잡이가 없으면 0.
  B 기본 끔 — 다 가려져도 계속 재생, 재지 않음.
  C 실제 보기 묶음 메뉴 체크 → 기억 · 절반 이하면 계속 · 한 번 스치면 계속 · 잇달아 가려지면 멈춤(media_busy 참) · 보이면 이어서.
  D 손으로 멈춘 것은 보여도 그대로 · 까닭 둘이면 모두 풀릴 때 · 붙잡힌 동안 다음 동영상으로 넘기면 멈춘 채 있다가 풀리면 재생 · 끄면 곧바로 풀림.
수정 전 코드로 실패한다(모듈 없음)."""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_cover_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 가려짐 261218", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vcov_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=%g" % dur,
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=180)
        return p

    V = make("가 긴 영상.mp4", 60)
    V2 = make("나 둘째.mp4", 40)
    chk(V.is_file() and V2.is_file(), "표본 만듦")
    now = time.time()
    for i, f in enumerate((V2, V)):
        os.utime(f, (now - 300 + i * 60, now - 300 + i * 60))

    from viewer.app import MainWindow
    from viewer import modal_util as _mu, photo_controller as _pc
    from viewer.video_player import for_view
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
    pb = for_view(mv, mw)


    from PyQt6.QtCore import QRect
    from viewer import video_cover as VC
    from PyQt6.QtMultimedia import QMediaPlayer

    # ── A ──
    R0 = QRect(0, 0, 1000, 500)
    chk(VC.overlap_fraction(R0, []) == 0.0, "A 앞 창 없음 = 0")
    chk(abs(VC.overlap_fraction(R0, [QRect(0, 0, 500, 500), QRect(0, 0, 500, 500), QRect(250, 0, 250, 500)]) - 0.5) < 1e-6, "A 겹친 창은 한 번만")
    chk(abs(VC.overlap_fraction(R0, [QRect(900, 0, 4000, 500)]) - 0.1) < 1e-6, "A 창 밖(다른 모니터)은 세지 않음")
    chk(VC.covered_fraction(0) == 0.0, "A 손잡이 없음 = 0")

    cov, asked = [0.0], []
    VC.covered_fraction = lambda h: (asked.append(h), cov[0])[1]
    VC.POLL_MS = 120
    pic.pop(VC.KEY, None)
    pb._open_full(str(V), 0)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pp = pres.__dict__["_polyvid_present"]
    pump(lambda: pp.playing(), 10)
    chk(pp.playing(), "B 슬라이드쇼 재생")

    # ── B ──
    cov[0] = 1.0
    pump(timeout=0.6)
    chk(pp.playing() and not asked and not pp.cover.timer.isActive(), "B 기본 끔 — 가려져도 계속 재생, 재지 않음")
    cov[0] = 0.0

    # ── C ──
    def item():
        m = pres._build_settings_menu()
        return m, {a.objectName(): a for a in m.actions()}.get("pres_video_cover")

    m, a = item()
    chk(a is not None and a.isCheckable() and not a.isChecked(), "C 보기 묶음에 '가려지면 멈춤' 체크(끔)")
    if a is not None:
        names = [x.objectName() for x in m.actions()]
        chk(names.index("pres_video_cover") == names.index("pres_video_next") + 1, "C '끝나면 다음 파일' 바로 아래")
        a.trigger()
    chk(pic.get(VC.KEY) is True and pp.cover.timer.isActive(), "C 켜면 기억하고 재기 시작")
    m, a = item()
    chk(a is not None and a.isChecked(), "C 다시 열면 체크됨")
    pp.cover.timer.setInterval(120)
    cov[0] = 0.45
    pump(timeout=0.6)
    chk(pp.playing() and bool(asked), "C 절반 이하면 계속 재생")
    pp.cover.timer.stop(); cov[0] = 0.9; pp.cover._n = 0
    pp.cover.tick()
    chk(pp.playing(), "C 한 번 스치면 계속 재생")
    cov[0] = 0.0; pp.cover.tick(); pp.cover.timer.start()
    cov[0] = 0.9
    chk(pump(lambda: not pp.playing(), 4), "C 절반 넘게 덮이면 멈춤")
    chk(pp.player.playbackState() == QMediaPlayer.PlaybackState.PausedState and pres.media_busy(), "C 멈춘 동안 자동 넘김이 지나치지 않음")
    at0 = pp.player.position()
    cov[0] = 0.0
    chk(pump(lambda: pp.playing(), 4) and pp.player.position() - at0 < 1500, "C 다시 보이면 그 자리부터 이어서")

    # ── D ──
    pp.toggle(); pump(lambda: not pp.playing(), 3)
    cov[0] = 0.9; pump(timeout=0.6)
    cov[0] = 0.0; pump(timeout=0.6)
    chk(not pp.playing() and not pres.media_busy(), "D 손으로 멈춘 것은 보여도 그대로")
    pp.toggle(); pump(lambda: pp.playing(), 3)
    pp.hold("blank"); cov[0] = 0.9
    pump(lambda: "cover" in pp._holds, 3)
    pp.unhold("blank"); pump(timeout=0.3)
    chk(not pp.playing(), "D 까닭 둘 — 하나만 풀리면 그대로 멈춤")
    cov[0] = 0.0
    chk(pump(lambda: pp.playing(), 4), "D 모두 풀리면 이어서")
    cov[0] = 0.9
    pump(lambda: not pp.playing(), 4)
    pres._next()
    pump(lambda: str(pp.path) == str(V2), 5)
    pump(timeout=0.6)
    if str(pp.path) != str(V2):
        pres._prev(); pump(lambda: str(pp.path) == str(V2), 5); pump(timeout=0.6)
    chk(str(pp.path) == str(V2) and not pp.playing() and pp.player is not None, "D 붙잡힌 동안 넘긴 동영상은 멈춘 채", str(pp.path))
    cov[0] = 0.0
    chk(pump(lambda: pp.playing(), 5), "D 풀리면 그 동영상을 재생")
    cov[0] = 0.9
    pump(lambda: not pp.playing(), 4)
    m, a = item()
    if a is not None:
        a.trigger()
    chk(pump(lambda: pp.playing(), 3) and not pp.cover.timer.isActive() and pic.get(VC.KEY) is False, "D 끄면 곧바로 풀려 재생, 더 재지 않음")
    pres.close(); pump(timeout=0.4)
    from PyQt6 import sip
    chk(sip.isdeleted(pp.cover.timer) or not pp.cover.timer.isActive(), "D 닫으면 재지 않음")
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
