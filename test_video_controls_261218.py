# -*- coding: utf-8 -*-
"""261211-172: 영상 위 둥근 반투명 단추 셋(동영상 보기 SOT §4.23) — 본문·슬라이드쇼.

  A 순수 — 원 셋이 늘 자기 누름 칸 안(가로·세로 영상), 좁으면 없음.
  B 본문(실제 마우스 움직임·누름) — 첫 화면은 계속 보이고 어둡지 않음 → 원을 눌러 재생 → 잠시 뒤 숨음 → 움직이면 보임(어둡게) →
    멈춰 있어도 시간이 지나면 숨음 → 좌우 원 누름 = 10초 → 누르고 있으면 그쪽만 → 자막 고침 중 없음 · 뒤 영상이 비침(픽셀) · 닫으면 없음.
  C 슬라이드쇼 — 같은 겹, 아래 조절 바를 가리지 않음, 원을 눌러도 파일 그대로.
  D 크기(261211-200) — 실제로 그려진 원·안쪽 그림이 처음 크기의 2/3(1080p·4K·작은 창, 배율 100%·150%), 나타나는 영상 크기는 그대로, 작은 창의 그림은 읽을 수 있는 아래끝.
수정 전 코드로 실패한다(둥근 단추 없음 · D 는 처음 크기)."""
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
QCoreApplication.setApplicationName("polypdf_video_controls_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 둥근 단추 261218", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vctl_"))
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


    from viewer import video_click as VC
    from PyQt6.QtGui import QColor
    VC.CTRL_HIDE_MS = 900                       # 검사를 짧게 — 규칙은 같다
    VC.HINT_MS = 300

    # ── A ──
    ok = True
    for w, h in ((1920, 1080), (1280, 720), (640, 360), (420, 740), (300, 530), (2560, 1080)):
        c = VC.circles(w, h)
        ok = ok and set(c) == {-1, 0, 1}
        for z, r in c.items():
            ok = ok and VC.zone(r.left(), 0, w) == z and VC.zone(r.right(), 0, w) == z and r.left() >= 0 and r.right() <= w
        ok = ok and c[0].width() > c[1].width() and abs(c[1].width() - c[-1].width()) < 1e-6
    chk(ok, "A 원 셋이 자기 칸 안, 가운데가 가장 큼")
    chk(VC.circles(120, 90) == {}, "A 좁은 자리에는 없음")

    # ── D 크기(261211-200) ── 겹을 투명 그림에 그려 가운데 줄에서 원과 흰 그림의 폭을 잰다
    from PyQt6.QtGui import QImage, QRegion
    from PyQt6.QtWidgets import QWidget

    def drawn(w, h, dpr):
        """{칸: (원 지름, 안쪽 흰 그림 높이)} — 논리 px."""
        c = VC.Controls(None); c.resize(w, h); c.dim = False
        im = QImage(int(w * dpr), int(h * dpr), QImage.Format.Format_ARGB32); im.setDevicePixelRatio(dpr); im.fill(0)
        c.render(im, QPoint(0, 0), QRegion(), QWidget.RenderFlag(0))
        res, y = {}, im.height() // 2
        for z, (a, b) in {-1: (0, 1), 0: (1, 2), 1: (2, 3)}.items():
            xs = [x for x in range(im.width() * a // 3, im.width() * b // 3) if im.pixelColor(x, y).alpha() > 40]
            if not xs:
                continue
            ys = [v for v in range(im.height()) if any(im.pixelColor(x, v).alpha() > 235 and im.pixelColor(x, v).red() > 190 for x in range(xs[0], xs[-1], 2))]
            res[z] = ((xs[-1] - xs[0] + 1) / dpr, (ys[-1] - ys[0] + 1) / dpr if ys else 0)
        c.deleteLater()
        return res

    for w, h in ((1920, 1080), (3840, 2160), (1280, 720), (640, 360)):
        d0 = min(h * 0.25, w * 0.2, 150)                  # 처음(-172) 지름
        for dpr in (1.0, 1.5):
            q = drawn(w, h, dpr)
            want = {0: d0 * 2 / 3, 1: d0 * 4 / 9, -1: d0 * 4 / 9}
            chk(set(q) == {-1, 0, 1} and all(abs(q[z][0] - want[z]) < 2.6 for z in q), "D %dx%d 배율 %d%% — 그려진 원이 처음의 2/3" % (w, h, dpr * 100), "%s 바람 %s" % (q, want))
            chk(all(0.2 * q[z][0] < q[z][1] < 0.75 * q[z][0] for z in q), "D %dx%d 배율 %d%% — 안쪽 그림도 원을 따라 줄어듦" % (w, h, dpr * 100), str(q))
    edge = [(w, h) for w in range(100, 260, 3) for h in range(90, 220, 3) if bool(VC.circles(w, h)) != (min(h * 0.25, w * 0.2, 150) >= 34)]
    chk(not edge, "D 단추가 나타나는 영상 크기는 종전과 같음", str(edge[:4]))
    chk(VC.icon_px(1, VC.circles(180, 140)[1].width()) >= 13, "D 가장 작은 자리의 '10' 그림도 13px 이상")

    # ── B 본문 ──
    vp = mv.view.viewport()
    cz = pb.click_zones()
    pump(lambda: cz.ctl.isVisible(), 3)
    chk(cz.ctl.isVisible() and cz.ctl.dim is False and cz.ctl.icon_name(0) == "play_solid", "B 첫 화면 — 재생 단추, 어둡게 하지 않음")
    pump(timeout=1.4)
    chk(cz.ctl.isVisible(), "B 첫 화면은 시간이 지나도 계속 보임")
    g = pb._click_rect()
    chk(cz.ctl.geometry() == g, "B 겹 자리 = 영상 자리", "%s %s" % (cz.ctl.geometry(), g))

    def at(z):
        c = VC.circles(g.width(), g.height())[z].center()
        return QPoint(int(g.left() + c.x()), int(g.top() + c.y()))

    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(0))
    chk(pump(lambda: pb.playing(), 8), "B 가운데 원을 누르면 재생")
    chk(pump(lambda: not cz.ctl.isVisible(), 4), "B 재생을 시작하면 곧 사라짐")
    QTest.mouseMove(vp, at(0) + QPoint(9, 60)); pump(timeout=0.1)
    QTest.mouseMove(vp, at(0) + QPoint(14, 70))
    chk(pump(lambda: cz.ctl.isVisible(), 2) and cz.ctl.dim and cz.ctl.icon_name(0) == "pause", "B 재생 중 움직이면 보임 — 멈춤 아이콘·어둡게")
    chk(pump(lambda: not cz.ctl.isVisible(), 4), "B 움직임이 없으면 숨음(재생 중)")
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(0))
    chk(pump(lambda: not pb.playing(), 3) and cz.ctl.isVisible(), "B 멈추면 단추가 보임")
    chk(pump(lambda: not cz.ctl.isVisible(), 4), "B 멈춰 있어도 잠시 뒤 숨음(사용자 결정)")
    pb.player.setPosition(20000); pump(lambda: abs(pb.player.position() - 20000) < 300, 3)
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(1))
    chk(pump(lambda: abs(pb.player.position() - 30000) < 600, 3) and cz.ctl.lit == 1, "B 오른쪽 원 = 10초 앞, 밝아짐", str(pb.player.position()))
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(-1))
    chk(pump(lambda: abs(pb.player.position() - 20000) < 600, 3) and cz.ctl.lit == -1, "B 왼쪽 원 = 10초 뒤", str(pb.player.position()))

    # 비침 — 같은 장면을 겹 없이·겹 있게 잡아 견준다
    pump(lambda: pb.surface.isVisible(), 3)
    cz.hide(); pump(timeout=0.2)
    bare = vp.grab(g).toImage()
    cz.wake(); pump(timeout=0.1)
    over = vp.grab(g).toImage()
    k = bare.width() / float(g.width())
    r = VC.circles(g.width(), g.height())[0]
    pts = [(r.center().x() + dx * r.width(), r.center().y() + dy * r.width()) for dx, dy in ((-.36, 0), (0, -.36), (0, .36), (.36, .1), (-.2, .33), (-.25, -.3))]
    A = [QColor(bare.pixel(int(x * k), int(y * k))) for x, y in pts]
    B = [QColor(over.pixel(int(x * k), int(y * k))) for x, y in pts]
    lum = lambda c: c.red() + c.green() + c.blue()
    chk(all(a.rgb() != b.rgb() for a, b in zip(A, B)), "B 원이 그려짐(원 안 색이 바뀜)")
    ia = sorted(range(len(A)), key=lambda i: lum(A[i]))
    chk(lum(A[ia[-1]]) - lum(A[ia[0]]) > 60 and lum(B[ia[-1]]) - lum(B[ia[0]]) > 12, "B 뒤 영상이 비침(밝은 곳은 원 안에서도 더 밝음)",
        "%s → %s" % ([lum(a) for a in A], [lum(b) for b in B]))

    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(1))
    pump(timeout=0.9)
    chk(cz.fast == 1 and cz.ctl.isVisible() and cz.ctl.shown() == [1], "B 누르고 있으면 그쪽 원만", str(cz.ctl.shown()))
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(1))
    chk(cz.ctl.shown() == [-1, 0, 1], "B 놓으면 셋")
    pb.__dict__["_inline"] = (None,)
    cz.wake()
    chk(not cz.ctl.isVisible(), "B 자막 바로 고침 중에는 없음")
    pb.__dict__["_inline"] = None
    cz.wake()
    chk(cz.ctl.isVisible(), "B 고침이 끝나면 다시")
    pb.release()
    chk(not cz.ctl.isVisible(), "B 동영상을 놓으면 없음")
    pb.refresh(); pump(timeout=0.2)

    # ── C 슬라이드쇼 ──
    pb._open_full(str(V), 0)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pres.resize(1280, 720); pump(timeout=0.3)
    pp = pres.__dict__["_polyvid_present"]
    pump(lambda: pp.playing() and pp.surface.isVisible(), 10)
    win, lab, cz2 = pres.windowHandle(), pres._label, pp.click_zones()
    path0 = str(pres._path)
    c = VC.circles(lab.width(), lab.height())

    def lat(z, dy=0):
        q = c[z].center()
        return lab.mapTo(pres, QPoint(int(q.x()), int(q.y()) + dy))

    QTest.mouseMove(win, lat(0, 120)); pump(timeout=0.1)
    QTest.mouseMove(win, lat(0, 126))
    chk(pump(lambda: cz2.ctl.isVisible(), 2) and cz2.ctl.size() == lab.size(), "C 움직이면 보임")
    chk(pump(lambda: not cz2.ctl.isVisible(), 4), "C 잠시 뒤 숨음")
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lat(0))
    chk(pump(lambda: not pp.playing(), 3) and cz2.ctl.isVisible() and cz2.ctl.icon_name(0) == "play_solid", "C 가운데 원 = 멈춤")
    p0 = pp.player.position()
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lat(1))
    chk(pump(lambda: pp.player.position() - p0 > 9000, 3) and str(pres._path) == path0, "C 오른쪽 원 = 10초 앞, 파일 그대로", str(pp.player.position() - p0))
    from viewer.widgets.pres_video_bar import bar_for
    QTest.mouseMove(win, QPoint(640, 715))
    bar = bar_for(pres)
    chk(pump(lambda: bar.isVisible(), 3), "C 아래 조절 바가 함께 나옴")
    q = bar.btn_play.mapTo(pres, bar.btn_play.rect().center())
    chk(pres.childAt(q) is bar.btn_play, "C 겹이 조절 바 단추를 가리지 않음", str(pres.childAt(q)))
    pres.close(); pump(timeout=0.4)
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
