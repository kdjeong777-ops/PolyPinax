# -*- coding: utf-8 -*-
"""261211-197: 다른 프로그램의 전체 화면(PPT 슬라이드쇼 등)이 우리 전체 화면을 덮으면 영상·음악을 멈춘다(발표 SOT §6.13).

  W 실제 Windows 창 — 다른 프로세스의 전체 화면 창(거의 투명)이 앞이면 참, 닫히면 거짓, 작업 표시줄을 남긴 창·우리 프로세스의 전체 화면·활성화되지 않는 겹 창은 거짓
  이하 덮임만 값으로 바꾸고 나머지는 실제 길(오프스크린, 실제 재생기):
  T 타이틀 음악·동영상이 멈추고 다시 보이면 이어짐 · 한 번 스치면 그대로 · 남은 시간 0:00 은 소리 없이 미뤘다가 다시 보일 때 닫음
  S 슬라이드쇼 동영상 — 설정이 꺼져 있어도 멈춤·이어짐, 손으로 멈춘 것은 그대로
  L PDF 위 링크 동영상 · 그 위에 타이틀이 있으면 타이틀이 닫힐 때 이어짐
  R 본문 읽기는 멈추고 다시 읽지 않는다 · 자동 넘김은 덮인 동안 쉰다
수정 전 코드로 실패한다(감시가 없다)."""
import os, sys, time
if len(sys.argv) > 2 and sys.argv[1] == "--foreign":                # 다른 프로그램 노릇 — 창 하나를 띄우고 stdin 이 닫히면 끝
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import QApplication, QWidget
    a = QApplication([])
    f = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
    if sys.argv[2] == "overlay":
        f |= Qt.WindowType.WindowDoesNotAcceptFocus
    w = QWidget(None, f)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowOpacity(0.02)
    s = a.primaryScreen()
    w.setGeometry(s.availableGeometry() if sys.argv[2] == "max" else s.geometry())
    w.show()
    QTimer.singleShot(300, lambda: print("ready", flush=True))
    QTimer.singleShot(int(sys.argv[3]), a.quit)
    a.exec()
    sys.stdout.flush(); os._exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "--real":                    # 우리 창 노릇(실제 Windows 창)
    import subprocess
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication, QWidget
    from viewer import video_cover as VC
    a = QApplication([])
    w = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    w.setWindowOpacity(0.02); w.setGeometry(100, 100, 80, 60); w.show()
    for _ in range(20):
        a.processEvents(); time.sleep(0.01)
    h = int(w.winId())
    print("none", VC.foreign_full(h))
    for kind in ("full", "max", "overlay"):
        p = subprocess.Popen([sys.executable, __file__, "--foreign", kind, "700"], stdout=subprocess.PIPE, text=True,
                             env=dict(os.environ, QT_QPA_PLATFORM="windows"), creationflags=0x08000000)
        p.stdout.readline(); a.processEvents()
        t0 = time.perf_counter()
        for _ in range(20):
            r = VC.foreign_full(h)
        print(kind, r, "%.2fms" % ((time.perf_counter() - t0) * 50))
        p.wait(10)
    o = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    o.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    o.setWindowOpacity(0.02); o.setGeometry(a.primaryScreen().geometry()); o.show()
    for _ in range(20):
        a.processEvents(); time.sleep(0.01)
    print("own", VC.foreign_full(h))
    sys.stdout.flush(); os._exit(0)
import os, sys, time, shutil, tempfile, subprocess, wave
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
from PyQt6.QtWidgets import QApplication, QWidget
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_full_%d" % os.getpid())
import test_fixtures as TF
import modal_guard
modal_guard.install(label=lambda: "다른 전체 화면 261219", echo=False, watch_ms=60000)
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



tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_full_"))
mw = None
try:
    from viewer import video_cover as VC, video_io, title_styles as TS
    # ── W ──
    if os.name == "nt":
        r = subprocess.run([sys.executable, "-W", "ignore", __file__, "--real"], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, QT_QPA_PLATFORM="windows"), creationflags=0x08000000)
        got = {l.split()[0]: l.split()[1] for l in r.stdout.splitlines() if l.strip()}
        print("   ", r.stdout.replace("\n", " · "))
        if got.get("none") == "True":
            print("SKIP - W 지금 다른 프로그램의 전체 화면이 떠 있다")
        else:
            chk(got.get("full") == "True", "W 다른 프로세스의 전체 화면 창이 덮음", str(got) + r.stderr[-300:])
            chk(got.get("max") == "False", "W 작업 표시줄을 남긴 창은 아니다", str(got))
            chk(got.get("overlay") == "False", "W 활성화되지 않는 겹 창은 아니다", str(got))
            chk(got.get("own") == "False", "W 우리 프로세스의 전체 화면은 아니다", str(got))
    FF = video_io.find_ffmpeg()
    if not FF:
        print("SKIP - ffmpeg 없음")
    else:
        import pymupdf
        NOWIN = 0x08000000 if os.name == "nt" else 0
        V = tmp / "영상.mp4"
        subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=40", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=40", "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(V)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        with wave.open(str(tmp / "음악.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000 * 30)
        A = tmp / "가.pdf"
        d = pymupdf.open()
        for i in range(3):
            d.new_page().insert_text((72, 72), "p%d" % i)
        d.save(str(A)); d.close()
        st = TS.create(tmp / "T", "휴식")
        TS.import_files(st.folder, [V, tmp / "음악.wav"]); st.items = [V.name]; st.music = "음악.wav"; st.save()

        full = [False]
        VC.foreign_full = lambda h: full[0]
        from viewer.app import MainWindow
        from PyQt6.QtMultimedia import QMediaPlayer
        mw = MainWindow(); mw._skip_save_on_close = True
        mw._prefs["presentation_title_dir"] = str(tmp / "T"); mw._prefs["open_edit_mode"] = False
        mw._photo_prefs()["video_volume"] = 0.0; mw._photo_prefs()["video_muted"] = True
        mw.resize(1200, 800); mw.show(); pump(timeout=0.6)
        mw.open_folder(tmp); mw._on_bookmark_activated(str(A), 0); TF.wait_main_open(mw); pump(timeout=0.2)
        mw.act_present.trigger(); pump(lambda: mw.__dict__.get("_present") is not None, 5); pump(timeout=0.3)
        pr = mw._present
        on = lambda p: p is not None and p.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        cov = lambda: pr._covers.cover

        # ── T ──
        pr._covers.title.show_title(); pump(lambda: cov() is not None and on(cov()._player) and on(cov()._music), 12)
        c = cov()
        chk(on(c._player) and on(c._music), "T 준비 — 타이틀 동영상·음악 재생")
        sc = pr.__dict__.get("_stage_cover")
        if sc is not None:
            sc.timer.stop(); full[0] = True; sc.tick(); full[0] = False
            chk(on(c._music), "T 한 번 스치면 그대로"); sc.tick(); sc.timer.start()
        full[0] = True
        chk(pump(lambda: not on(c._player) and not on(c._music), 3), "T 덮이면 동영상·음악이 멈춘다")
        at = c._music.position()
        full[0] = False
        chk(pump(lambda: on(c._player) and on(c._music), 4) and c._music.position() - at < 1500, "T 다시 보이면 그 자리부터 이어진다")
        rang = []
        pr._tone.play = lambda *a: rang.append(a)
        pr._timer_cfg.setdefault("alarm", {}).setdefault("end", {})["sound"] = "beep"
        full[0] = True; pump(lambda: not on(c._music), 3)
        pr._covers.title._time_up(); pump(timeout=0.5)
        chk(cov() is c and not rang, "T 덮인 동안 0:00 — 소리 없이 미룬다", str(rang))
        full[0] = False
        chk(pump(lambda: cov() is None, 3) and not rang, "T 다시 보이면 닫힌다")

        # ── L ──
        from viewer.widgets.media_overlay import MediaOverlay
        mw._show_media_overlay([{"type": "video", "path": str(V), "name": V.name}], 0)
        ov = next(iter(pr.findChildren(MediaOverlay)))
        if ov._audio is not None:
            ov._audio.setMuted(True)
        pump(lambda: on(ov._player), 12)
        full[0] = True
        chk(pump(lambda: not on(ov._player), 3), "L 링크 동영상이 멈춘다")
        full[0] = False
        chk(pump(lambda: on(ov._player), 3), "L 다시 보이면 이어진다")
        full[0] = True; pump(lambda: not on(ov._player), 3)
        pr._covers.show_black(); pump(timeout=0.1)
        full[0] = False; pump(timeout=0.9)
        chk(not on(ov._player), "L 검은 화면이 덮고 있으면 아직 잇지 않는다")
        cov().close_cover()
        chk(pump(lambda: on(ov._player), 3), "L 검은 화면이 걷히면 이어진다")
        ov.close(); pump(timeout=0.2)

        # ── R ──
        class RT:
            on, n = True, 0
            def _mine(self): return self.on
            def toggle(self): self.on = not self.on; self.n += 1
            def close(self): pass
        old_rt, rt = pr._read_target, RT()
        pr._read_target = rt
        full[0] = True
        chk(pump(lambda: not rt.on, 3), "R 본문 읽기가 멈춘다")
        chk(not pr._auto_free(), "R 덮인 동안 자동 넘김을 쉰다")
        chk(pr._stage_cover.timer.isActive() if sc is not None else False, "R 덮인 동안에도 잰다")
        full[0] = False; pump(timeout=0.8)
        chk(not rt.on and rt.n == 1 and pr._auto_free(), "R 다시 보여도 읽기는 그대로, 자동 넘김은 다시", str(rt.n))
        pr._read_target = old_rt
        tm = sc.timer if sc is not None else None
        pr.close(); pump(timeout=0.4)
        from PyQt6 import sip
        chk(tm is not None and (sip.isdeleted(tm) or not tm.isActive()), "R 닫으면 재지 않는다")

        # ── S ──
        mw._photo_prefs()["view_kind"] = "mixed"; mw._photo_prefs().pop("slide_video_cover_pause", None)
        mw._photo_apply_view_kind(); mw._set_photo_mode(True); mw.bookmark_tree.load_folder(tmp); pump(timeout=0.8)
        mw._photo_open_file(str(V)); pump(lambda: str(mw.main_view.current_file() or "") == str(V), 5)
        mw._open_presentation(); pump(lambda: mw.__dict__.get("_present") is not None, 5)
        pp = mw._present.__dict__["_polyvid_present"]
        pump(pp.playing, 12)
        chk(pp.playing(), "S 준비 — 슬라이드쇼 동영상 재생")
        full[0] = True
        chk(pump(lambda: not pp.playing(), 3), "S 설정이 꺼져 있어도 멈춘다")
        full[0] = False
        chk(pump(pp.playing, 3), "S 다시 보이면 이어진다")
        pp.toggle(); pump(lambda: not pp.playing(), 2)
        full[0] = True; pump(timeout=0.9); full[0] = False; pump(timeout=0.9)
        chk(not pp.playing(), "S 손으로 멈춘 것은 그대로")
except Exception:
    import traceback
    traceback.print_exc(); fails.append("예외")
finally:
    try:
        if mw is not None:
            if mw.__dict__.get("_present") is not None:
                mw._present.close()
            mw.close(); pump(timeout=0.3)
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
