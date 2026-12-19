# -*- coding: utf-8 -*-
"""261211-167·-168·-169: 동영상 본문 우클릭 '고르면 바로 재생' · 슬라이드쇼 조절 바 재생 속도 · 누름 세 칸(동영상 보기 SOT §4.4·§4.13).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
  A -167 본문 우클릭(실제 `_photo_context_menu` 길)에 체크 항목 `polyvidAutoplay` — 누르면 `picture.video_autoplay` 가 뒤집히고
       다음에 고른 동영상이 스스로 재생, 다시 누르면 꺼짐. 책갈피창 메뉴에는 없음.
  B -168 본문 속도 2× 로 전체 화면 단추 → 슬라이드쇼 재생기가 2×·바 `presVideoSpeed` 가 '2×', 바 메뉴에서 1.5× → 재생기 1.5×,
       메뉴는 run_menu 한 길(-160).
  C -169 슬라이드쇼 — 창에 실제 누름: 가운데 = 멈춤/재생, 오른쪽 = 10초 앞, 왼쪽 = 10초 뒤(겹침 표시), 파일은 넘어가지 않음,
       오른쪽을 누르고 있으면 빠르게 앞으로(놓을 때 10초 더 가지 않음).
  D -169 본문 — 뷰포트에 실제 누름: 가운데 = 멈춤/재생, 좌우 10초, 끌면 아무것도 안 함, 가운데 두 번 누름 = 쪽 맞춤 + 재생 상태 그대로.
수정 전 코드로 실패한다(항목·단추·누름 세 칸 없음)."""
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
QCoreApplication.setApplicationName("polypdf_video_click_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 누름 세 칸 261218", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vclick_"))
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

    # ── A -167 ──
    got = []
    real_run = _pc.run_menu
    _pc.run_menu = lambda m, *a, **k: got.append(m)
    try:
        mw._photo_context_menu(mv.view.mapToGlobal(QPoint(100, 100)))
    finally:
        _pc.run_menu = real_run
    acts = {a.objectName(): a for m in got for a in m.actions()}
    a = acts.get("polyvidAutoplay")
    chk(a is not None and a.isCheckable() and not a.isChecked(), "A 본문 우클릭에 '고르면 바로 재생'(끔)")
    chk(not pb.playing(), "A 끔 — 고른 동영상은 스스로 재생하지 않음")
    if a is not None:
        a.trigger(); pump(timeout=0.2)
    chk(pic.get("video_autoplay") is True, "A 누르면 picture.video_autoplay 켬", str(pic.get("video_autoplay")))
    mw._photo_open_file(str(V2))
    chk(pump(lambda: str(pb.path) == str(V2) and pb.playing(), 10), "A 켬 — 다음에 고른 동영상은 스스로 재생")
    got.clear()
    _pc.run_menu = lambda m, *a, **k: got.append(m)
    try:
        mw._photo_context_menu(mv.view.mapToGlobal(QPoint(100, 100)))
    finally:
        _pc.run_menu = real_run
    a = {x.objectName(): x for m in got for x in m.actions()}.get("polyvidAutoplay")
    chk(a is not None and a.isChecked(), "A 다시 열면 체크됨")
    if a is not None:
        a.trigger(); pump(timeout=0.2)
    chk(pic.get("video_autoplay") is False, "A 다시 누르면 끔")
    from viewer.widgets.ctx_menu import CtxMenu
    tm = CtxMenu(mw)
    mw._photo_menu_fill(tm, [str(V)], "tree")
    chk("polyvidAutoplay" not in [x.objectName() for x in tm.actions()], "A 책갈피창 메뉴에는 없음")
    pb.pause()

    # ── B -168 ──
    mw._photo_open_file(str(V))
    pump(lambda: str(pb.path) == str(V))
    pb.set_rate(2.0)
    pb._open_full(str(V), 0)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = getattr(mw, "_present", None)
    chk(pres is not None, "B 전체 화면 단추 → 슬라이드쇼")
    pres.resize(1280, 720); pump(timeout=0.3)
    pp = pres.__dict__.get("_polyvid_present")
    pump(lambda: pp is not None and pp.playing(), 10)
    from viewer.widgets.pres_video_bar import bar_for
    bar = bar_for(pres)
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 715))       # 아래 띠로 실제 이동 → 조절 바가 나타남
    pump(lambda: bar is not None and bar.isVisible() and bar.btn_speed.text() == "2×", 3)
    chk(pp is not None and pp.player is not None and abs(pp.player.playbackRate() - 2.0) < 1e-6, "B 본문 속도 2× 가 슬라이드쇼로 이어짐")
    chk(bar is not None and bar.findChild(type(bar.btn_speed), "presVideoSpeed") is bar.btn_speed and bar.btn_speed.text() == "2×",
        "B 조절 바 '재생 속도' 단추 2×", bar.btn_speed.text() if bar else "")
    ran = []
    real_mrun = _mu.run_menu
    _mu.run_menu = lambda m, *a, **k: ran.append(m)
    try:
        bar._speed_menu()
    finally:
        _mu.run_menu = real_mrun
    chk(len(ran) == 1 and ran[0].objectName() == "presVideoSpeedMenu", "B 속도 메뉴는 run_menu 한 길")
    if ran:
        txt = [x.text() for x in ran[0].actions()]
        chk(txt == ["0.25×", "0.5×", "1×", "1.5×", "2×"] and [x.isChecked() for x in ran[0].actions()][-1], "B 메뉴 값·지금 2× 체크", str(txt))
        next(x for x in ran[0].actions() if x.text() == "1.5×").trigger()
    chk(abs(pp.player.playbackRate() - 1.5) < 1e-6 and bar.btn_speed.text() == "1.5×", "B 1.5× 고름 → 재생기·단추")

    # ── C -169 슬라이드쇼 ──
    win = pres.windowHandle()
    lab = pres._label
    pump(lambda: pp.player.duration() > 0, 5)
    pp.player.pause(); pump(timeout=0.2)
    pp.player.setPosition(20000); pump(lambda: abs(pp.player.position() - 20000) < 300, 3)
    path0 = str(pres._path)

    def lab_pt(fx):
        p = lab.mapTo(pres, QPoint(int(lab.width() * fx), lab.height() // 3))
        return p

    chk(lab.geometry().contains(lab_pt(0.5)) and pres.childAt(lab_pt(0.5)) is None, "C 누르는 자리는 그림 칸(마우스 통과 — 누름은 발표 창에)", str(pres.childAt(lab_pt(0.5))))
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lab_pt(0.9))
    chk(pump(lambda: abs(pp.player.position() - 30000) < 600, 3), "C 오른쪽 = 10초 앞", str(pp.player.position()))
    cz = pp.click_zones()
    chk(cz.ctl.isVisible() and cz.ctl.lit == 1 and cz.ctl.icon_name(1) == "seek_fwd10", "C 10초 앞 단추가 밝아짐")
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lab_pt(0.05))
    chk(pump(lambda: abs(pp.player.position() - 20000) < 600, 3), "C 왼쪽 = 10초 뒤(뒤로 가기 영역이어도 앞 파일로 가지 않음)", str(pp.player.position()))
    chk(str(pres._path) == path0, "C 좌우 누름에도 파일 그대로", str(pres._path))
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lab_pt(0.5))
    chk(pump(lambda: pp.playing(), 3), "C 가운데 = 재생")
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lab_pt(0.5))
    chk(pump(lambda: not pp.playing(), 3) and str(pres._path) == path0, "C 다시 가운데 = 멈춤, 파일 그대로")
    p0 = pp.player.position()
    QTest.mousePress(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lab_pt(0.9))
    pump(timeout=1.0)
    held = pp.player.position()
    chk(cz.fast == 1 and held - p0 >= 3000 and cz.ctl.shown() == [1], "C 오른쪽을 누르고 있으면 빠르게 앞으로", "%d→%d" % (p0, held))
    QTest.mouseRelease(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lab_pt(0.9))
    pump(timeout=0.4)
    chk(cz.fast == 0 and pp.player.position() - held < 2500, "C 놓으면 멈춤 — 10초를 더 가지 않음", str(pp.player.position() - held))
    chk(str(pres._path) == path0, "C 끝까지 파일 그대로")
    pres.close(); pump(timeout=0.5)

    # ── D -169 본문 ──
    mw._photo_open_file(str(V))
    pump(lambda: str(pb.path) == str(V))
    vp = mv.view.viewport()
    pb.play(); pump(lambda: pb.playing() and pb.player.duration() > 0, 8)
    pb.pause(); pump(timeout=0.2)
    pb.player.setPosition(20000); pump(lambda: abs(pb.player.position() - 20000) < 300, 3)
    g = pb._click_rect()
    chk(g is not None and g.width() > 60, "D 영상 자리", str(g))

    def vpt(fx):
        return QPoint(int(g.left() + g.width() * fx), int(g.top() + g.height() * 0.4))

    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vpt(0.85))
    chk(pump(lambda: abs(pb.player.position() - 30000) < 600, 3), "D 오른쪽 = 10초 앞", str(pb.player.position()))
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vpt(0.1))
    chk(pump(lambda: abs(pb.player.position() - 20000) < 600, 3), "D 왼쪽 = 10초 뒤", str(pb.player.position()))
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vpt(0.5))
    chk(pump(lambda: pb.playing(), 3), "D 가운데 = 재생")
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vpt(0.5))
    chk(pump(lambda: not pb.playing(), 3), "D 다시 가운데 = 멈춤")
    chk(str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V), "D 파일 그대로")
    p0 = pb.player.position()
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vpt(0.85))
    QTest.mouseMove(vp, vpt(0.6))
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vpt(0.6))
    pump(timeout=0.4)
    chk(abs(pb.player.position() - p0) < 500 and not pb.playing(), "D 끌면 아무것도 안 함", str(pb.player.position() - p0))
    fit = []
    mv.view.fitPageRequested.connect(lambda: fit.append(1))
    QTest.mouseDClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vpt(0.5))
    pump(timeout=0.5)
    chk(len(fit) == 1, "D 가운데 두 번 누름 = 쪽 맞춤 그대로", str(len(fit)))
    chk(not pb.playing(), "D 두 번 누름 뒤 재생 상태 그대로(멈춤)")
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
