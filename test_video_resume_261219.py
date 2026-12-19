# -*- coding: utf-8 -*-
"""261211-179: 동영상 이어 보기 — 보던 자리부터 다시 재생 (동영상 보기 SOT §4.25).

실제 MainWindow·실제 재생기로(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
  A 순수 — 맨 앞·짧은 동영상은 적지 않음, 끝 가까이면 지움, 길이가 달라졌으면 0, 이름 변경은 따라가고 상한을 넘으면 오래된 것부터,
    기억 파일에 경로·이름이 없음
  B 본문 — 보다가 다른 파일로 갔다 돌아와 재생 → 그 자리부터 + '이어서 … 처음부터', 실제 누름으로 처음부터 → 기억 지움
  C 슬라이드쇼 — 본문과 같은 기억에서 이어지고, 닫은 자리가 본문으로, '동영상 끝나면 다음'·자동 넘김으로 온 것은 처음부터(기억은 그대로)
  D 반복이 켜져 있으면 적지 않음 · 메뉴 켬·끔(끄면 잇지도 적지도 않음)·기억 지우기 · 끝까지 본 것은 지움 · 지운 파일은 지움
수정 전 코드로 실패한다(`video_resume` 없음 — 늘 처음부터)."""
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
QCoreApplication.setApplicationName("polypdf_video_resume_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 이어 보기 261219", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, 52)     # DeferredDelete — 앱(exec)처럼 놓은 재생기를 지운다(안 하면 쌓여 함께 돈다)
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vresume_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=%g" % dur,
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=180)
        return p

    V = make("가 긴 영상.mp4", 90)
    V2 = make("나 둘째.mp4", 90)
    V3 = make("다 짧은.mp4", 20)
    chk(V.is_file() and V2.is_file(), "표본 만듦")
    now = time.time()
    for i, f in enumerate((V3, V2, V)):
        os.utime(f, (now - 300 + i * 60, now - 300 + i * 60))

    from viewer.app import MainWindow
    from viewer import photo_controller as _pc
    from viewer.video_player import for_view
    from PyQt6.QtTest import QTest
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "video_resume", "slide_video_next", "slide_interval_s"):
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

    from viewer import video_resume as R, bg_write
    import json
    # ── A ──
    R.clear()
    L = 600_000
    R.note("x/a.mp4", 3000, L); R.note("x/b.mp4", 20000, 30000)
    chk(not R._load(), "A 맨 앞·짧은 동영상은 적지 않음", str(R._load()))
    R.note("x/a.mp4", 120_000, L, True)
    chk(R.get("x/a.mp4", L) == 120_000 and R.get("x/a.mp4", L + 900) == 120_000, "A 적은 자리")
    chk(R.get("x/a.mp4", L - 60_000) == 0 and R.get("x/a.mp4", 100_000) == 0, "A 길이가 달라졌으면 처음부터")
    bg_write.flush()
    raw = R._path().read_text(encoding="utf-8")
    chk("a.mp4" not in raw and "x/" not in raw and "x\\" not in raw, "A 기억 파일에 경로·이름 없음", raw[:120])
    R._data = None
    chk(R.get("x/a.mp4", L) == 120_000, "A 디스크에서 다시 읽음")
    _real = R._path().read_text(encoding="utf-8")
    R._path().write_text('{"version": 99, "pos": {}}', encoding="utf-8"); R._data = None
    R.note("x/z.mp4", 100_000, L, True); bg_write.flush()
    chk(json.loads(R._path().read_text(encoding="utf-8"))["version"] == 99, "A 더 새 판이 쓴 파일은 덮어쓰지 않음")
    R._path().write_text(_real, encoding="utf-8"); R._data = None
    R.relocated([["x/a.mp4", "y/c.mp4"], ["", "y/d.mp4"]])
    chk(R.get("y/c.mp4", L) == 120_000 and R.get("x/a.mp4", L) == 0, "A 이름 변경·이동은 따라감")
    R.note("y/c.mp4", L - 10_000, L)
    chk(R.get("y/c.mp4", L) == 0 and not R._load(), "A 끝 가까이면 지움")
    for i in range(R.KEEP + 20):
        R._load()["k%d" % i] = [9000, L, float(i)]
    R._dirty = True; R.save(True)
    chk(len(R._load()) == R.KEEP and "k0" not in R._load() and "k%d" % (R.KEEP + 19) in R._load(), "A 상한 — 오래된 것부터")
    R.clear()

    # ── B 본문 ──
    def open_(p):
        mw._photo_open_file(str(p))
        return pump(lambda: str(pb.path) == str(p))
    pb.play()
    chk(pump(lambda: pb.player is not None and pb.player.position() > 200, 10) and pb.player.position() < 5000 and
        (pb.resume.toast is None or not pb.resume.toast.isVisible()), "B 처음 보는 것은 처음부터, 알림 없음")
    pb.player.setPosition(40_000); pump(lambda: pb.resume.pos > 39_000, 5)
    open_(V2)
    at = R.get(str(V), 90_000)
    chk(39_000 < at < 48_000, "B 다른 파일로 가면 그 자리를 적음", str(at))
    open_(V); pb.play()
    chk(pump(lambda: pb.player is not None and pb.player.position() >= at - 300, 10) and pb.player.position() < at + 6000,
        "B 다시 재생하면 그 자리부터", str(pb.player.position() if pb.player else None))
    from PyQt6.QtWidgets import QPushButton, QLabel
    t = pb.resume.toast
    chk(t is not None and t.isVisible() and t.findChild(QLabel, "polyvidResumeText").text() == "이어서 0:%02d" % (at // 1000), "B '이어서 0:40' 알림",
        t.findChild(QLabel, "polyvidResumeText").text() if t else "없음")
    QTest.mouseClick(t.findChild(QPushButton, "polyvidResumeStart"), Qt.MouseButton.LeftButton)
    chk(pump(lambda: pb.player.position() < 5000, 5) and pb.playing() and not t.isVisible(), "B [처음부터] → 처음으로·재생 그대로", str(pb.player.position()))
    chk(R.get(str(V), 90_000) == 0, "B 처음부터면 기억도 지움")
    open_(V2); open_(V)
    pb._seek_to(60_000); pb.play(); pump(timeout=0.6)
    chk(not pb.resume.toast.isVisible(), "B 자리를 직접 고르면 이어 보기 알림 없음")

    # ── C 슬라이드쇼 ──
    pb.release(); pb.refresh(); R.clear()
    R.note(str(V), 30_000, 90_000, True); R.note(str(V2), 50_000, 90_000, True)

    def show():
        pb._open_full(str(V), 0)
        pump(lambda: getattr(mw, "_present", None) is not None, 5)
        w = mw._present
        w.resize(1280, 720); pump(timeout=0.2)
        return w, w.__dict__.get("_polyvid_present")
    pres, pp = show()
    chk(pump(lambda: pp.player is not None and pp.player.position() >= 29_700, 10) and pp.player.position() < 37_000, "C 슬라이드쇼도 같은 자리부터",
        str(pp.player.position() if pp.player else None))
    chk(pp.resume.toast is not None and pp.resume.toast.isVisible() and pp.resume.toast.parentWidget() is pres, "C 슬라이드쇼에도 알림")
    pres._switch_file(str(V2), to_end=False)
    chk(pump(lambda: pp.path == str(V2) and pp.player is not None and pp.player.position() >= 49_700, 10), "C 직접 넘긴 동영상은 이어서",
        str(pp.player.position() if pp.player else None))
    from viewer.widgets import pres_video_next as N
    pres._switch_file(str(V), to_end=False); pump(lambda: pp.path == str(V), 5)
    R.note(str(V2), 50_000, 90_000, True)
    _np = N.next_path; N.next_path = lambda _p: str(V2)
    try:
        N.step(pres)
    finally:
        N.next_path = _np
    chk(pump(lambda: pp.path == str(V2) and pp.playing() and pp.player.position() > 100, 10) and pp.player.position() < 5000, "C '끝나면 다음' 으로 온 것은 처음부터",
        str(pp.player.position() if pp.player else None))
    chk(R.get(str(V2), 90_000) == 50_000, "C 앞부분만 지나간 것은 기억 그대로", str(R.get(str(V2), 90_000)))
    pres._switch_file(str(V), to_end=False); pump(lambda: pp.path == str(V) and pp.player is not None, 5)
    pump(lambda: pp.playing(), 8); pp.player.pause(); pump(lambda: not pp.playing(), 5)
    pres._sibling_resolver = lambda _p, d, *a: str(V2) if d > 0 else None
    pres._auto_tick()                          # 실제 자동 넘김 걸음(presentation.py 의 `_auto_stepping` 까지)
    chk(pump(lambda: pp.path == str(V2) and pp.playing() and pp.player.position() > 100, 10) and pp.player.position() < 5000, "C 자동 넘김으로 온 것도 처음부터",
        str(pp.player.position() if pp.player else None))
    pp.seek_by(70_000); pump(lambda: pp.resume.pos > 69_000, 5)
    pres.close(); pump(lambda: mw.__dict__.get("_present") is None, 5); pump(timeout=0.4)
    chk(69_000 < R.get(str(V2), 90_000) < 76_000, "C 닫은 자리가 적힘(본문에서 이어짐)", str(R.get(str(V2), 90_000)))

    # ── C2 놓은 재생기가 지워지기 전에 낸 늦은 신호 — 다른 파일의 기억에 닿지 않는다 ──
    from PyQt6.QtMultimedia import QMediaPlayer

    def late(old):
        old.positionChanged.emit(66_000)
        old.mediaStatusChanged.emit(QMediaPlayer.MediaStatus.LoadedMedia)
        old.mediaStatusChanged.emit(QMediaPlayer.MediaStatus.EndOfMedia)
    pb = for_view(mv, mw)
    R.clear(); open_(V); pb.play(); pump(lambda: pb.player is not None and pb.player.position() > 100, 8)
    old = pb.player
    R.note(str(V2), 50_000, 90_000, True)
    mw._photo_open_file(str(V2))
    t0 = time.monotonic()
    while str(pb.path) != str(V2) and time.monotonic() - t0 < 10:
        app.processEvents()
    pb.play(); late(old)
    chk(R.get(str(V2), 90_000) == 50_000 and pb.resume.start_ms == 50_000, "C2 본문 — 놓은 재생기의 늦은 신호는 무시", "%s %s" % (R.get(str(V2), 90_000), pb.resume.start_ms))
    pb.release(); open_(V); R.clear()
    pres, pp = show()
    chk(pump(lambda: pp.player is not None and pp.player.position() > 100, 8) and pp.path == str(V), "C2 슬라이드쇼 시작 파일", str(pp.path))
    old = pp.player
    R.note(str(V2), 50_000, 90_000, True)
    pres._switch_file(str(V2), to_end=False)
    chk(pp.path == str(V2) or pump(lambda: pp.path == str(V2), 5), "C2 슬라이드쇼 넘김")
    late(old)
    chk(pp.player is not old and R.get(str(V2), 90_000) == 50_000, "C2 슬라이드쇼 — 놓은 재생기의 늦은 신호는 무시", str(R.get(str(V2), 90_000)))
    pres.close(); pump(lambda: mw.__dict__.get("_present") is None, 5); pump(timeout=0.4)

    # ── D ──
    pb = for_view(mv, mw)
    open_(V); R.clear()
    pb.btn_loop.setChecked(True); pb._loop_toggled()
    pb.play(); pump(lambda: pb.player is not None and pb.player.position() > 100, 8)
    pb.player.setPosition(40_000); pump(lambda: pb.player.position() > 39_900, 5); pump(timeout=0.3)
    open_(V2)
    chk(not R._load(), "D 반복이면 적지 않음", str(R._load()))
    pb.btn_loop.setChecked(False); pb._loop_toggled()
    R.note(str(V2), 50_000, 90_000, True)

    def menu():
        got = []
        real = _pc.run_menu
        _pc.run_menu = lambda m, *a, **k: got.append(m)
        try:
            mw._photo_context_menu(mv.view.mapToGlobal(QPoint(100, 100)))
        finally:
            _pc.run_menu = real
        return {a.objectName(): a for m in got for a in m.actions()}
    a = menu().get("polyvidResumeOn")
    chk(a is not None and a.isCheckable() and a.isChecked(), "D 본문 메뉴 '보던 자리부터 이어 보기' — 기본 켬")
    a.trigger(); pump(timeout=0.2)
    chk(pic.get("video_resume") is False, "D 누르면 끔", str(pic.get("video_resume")))
    pb.play()
    chk(pump(lambda: pb.player is not None and pb.player.position() > 200, 8) and pb.player.position() < 5000, "D 끄면 처음부터")
    menu()["polyvidResumeOn"].trigger(); pump(timeout=0.2)
    c = menu().get("polyvidResumeClear")
    chk(pic.get("video_resume") is True and c is not None and c.isEnabled(), "D 다시 켬 · '기억 지우기' 있음")
    c.trigger(); pump(timeout=0.2)
    chk(not R._load(), "D 기억 지우기")
    pb.player.setPosition(75_000); pump(lambda: pb.resume.pos > 74_000, 5); pb.pause(); pump(timeout=0.2)
    chk(R.get(str(V2), 90_000) > 74_000, "D 멈추면 적음")
    pb.play(); pb.player.setPosition(89_300)
    chk(pump(lambda: not pb.playing(), 10) and R.get(str(V2), 90_000) == 0, "D 끝까지 보면 지움")
    R.note(str(V2), 50_000, 90_000, True)
    mw._on_file_op_completed(str(V2), "")
    chk(R.get(str(V2), 90_000) == 0, "D 지운 파일의 기억은 지움")
    R.note(str(V2), 50_000, 90_000, True)
    mw._on_files_relocated([[str(V2), str(tmp / "새 이름.mp4")]])
    chk(R.get(str(tmp / "새 이름.mp4"), 90_000) == 50_000, "D 앱의 이름 변경 길에서 따라감")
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
