# -*- coding: utf-8 -*-
"""261211-190: 동영상 크롭 창에서 전체 구간을 옮겨 가며 보기 (동영상 보기 SOT §4.21).

실제 MainWindow·실제 크롭 창(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다 — 시간마다 색이 바뀌고, 한 자리에 흰 상자.
  A 창이 본문에서 보던 자리로 열리고, 막대를 실제 마우스로 옮기면 장면이 그 시각 것으로 바뀌고 **틀은 그대로** · 시각 글
  B 빠르게 끌어도 마지막 자리의 장면 · 10초 단추(실제 누름)·←→ · Space 재생·멈춤, 재생 중에도 틀 끌기
  C 처음은 소리 출력 없음(소리 없는 파일이면 단추 꺼짐, 있으면 눌러 켬) · '잘린 결과만 보기'
  D 이어 보기 기억에 안 적힘 · 본문 재생은 멈춤 · [크롭] 하면 파일을 놓아 끝까지 잘림
  E 화면의 틀 = 잘린 결과 — 회전 메타가 있는 세로·홀수 크기·화소 비율 2:1 에서 흰 상자에 맞춘 틀로 자르면 흰색만 남는다
  F 구간 창(§4.11)도 표시한 시작 자리의 장면으로 열린다(종전 처음 장면)
수정 전 코드로 실패한다(창에 막대가 없다)."""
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
QCoreApplication.setApplicationName("polypdf_video_cropv_%d" % os.getpid())
import modal_guard
GUARD = modal_guard.install(label=lambda: "동영상 크롭 창 보기 261219", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, 52)     # DeferredDelete — 앱(exec)처럼
        if cond is not None and cond():
            return True
        time.sleep(0.01)
    return cond is None


from viewer import video_edit as VE
from viewer import video_io
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vcropv_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0
    def make(name, *vf, size="320x240", dur=24, audio=False, meta=(), pix="yuv420p", sar=None, box=(80, 60, 160, 120)):
        """0~8초 빨강, 8~16초 초록, 16~24초 파랑 — 가운데 흰 상자 box=(x, y, w, h)."""
        p = tmp / name
        bx = "drawbox=x=%d:y=%d:w=%d:h=%d:color=white:t=fill" % box
        fc = ("color=red:s={s}:r=10:d={d},format={p}[a];color=green:s={s}:r=10:d={d},format={p}[b];color=blue:s={s}:r=10:d={d},format={p}[c];"
              "[a][b][c]concat=n=3:v=1,{b}{x}[v]").format(s=size, d=dur / 3.0, p=pix, b=bx, x=(",setsar=%s" % sar if sar else ""))
        args = [FF, "-y", "-hide_banner", "-loglevel", "error"]
        if audio:
            args += ["-f", "lavfi", "-i", "sine=frequency=440:duration=%d" % dur]
        args += ["-filter_complex", fc, "-map", "[v]"] + (["-map", "0:a", "-c:a", "aac"] if audio else [])
        args += ["-c:v", "libx264", "-preset", "ultrafast", "-g", "250"] + list(meta) + [str(p)]
        r = subprocess.run(args, capture_output=True, creationflags=NOWIN, timeout=60)
        if not p.is_file():
            print(r.stderr.decode("utf-8", "replace")[:300])
        return p

    V = make("가 색.mp4", audio=True)
    Q = make("나 소리없음.mp4", dur=6)
    ODD = make("다 홀수.mp4", size="321x241", pix="yuv444p", dur=3, box=(81, 61, 160, 120))
    SAR = make("라 화소비.mp4", size="160x240", sar="2", dur=3, box=(40, 60, 80, 120))
    R0 = make("마 누운.mp4", dur=3, box=(40, 60, 80, 60))
    ROT = tmp / "바 세로.mp4"
    subprocess.run([FF, "-y", "-loglevel", "error", "-display_rotation", "90", "-i", str(R0), "-c", "copy", str(ROT)], capture_output=True, creationflags=NOWIN, timeout=30)
    R0.unlink()
    chk(all(p.is_file() for p in (V, Q, ODD, SAR, ROT)) and video_io.probe(ROT).rotation % 180 == 90, "표본 만듦", str(video_io.probe(ROT)) if ROT.is_file() else "세로 없음")

    import viewer.modal_util as MU
    from viewer import video_resume
    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog, QMessageBox
    from PyQt6.QtMultimedia import QMediaPlayer
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 760); mw.show(); pump(timeout=0.4)
    pic = mw._photo_prefs(); pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "warp_backup_dir"):
        pic.pop(k, None)
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp); pump(timeout=0.8)
    mv = mw.main_view

    def show(p):
        mw._photo_open_file(str(p))
        return pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(p), 8)
    show(V)
    pb = mv.__dict__["_polyvid"]
    pb.play(); pump(lambda: pb.player is not None and pb.player.position() > 300, 10)
    pb.player.setPosition(10_000); pump(lambda: pb.player.position() >= 10_000, 5)
    LB, NO = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier

    def color(cv):
        """틀·상자에 걸리지 않는 왼쪽 위 구석의 색 이름."""
        im = cv._img
        c = im.pixelColor(int(im.width() * 0.05), int(im.height() * 0.05))
        v = {"빨강": c.red(), "초록": c.green(), "파랑": c.blue()}
        return max(v, key=v.get)
    out = {}

    def body(dlg):
        if isinstance(dlg, QMessageBox):
            return 0
        if "fn" not in out:
            return QDialog.DialogCode.Rejected
        dlg.show(); pump(timeout=0.1)
        return out["fn"](dlg)
    MU.run_modal = body

    def at(sl, ms):
        return QPoint(int(round(sl.x_of(ms))), sl.height() // 2)

    notes = []
    _note = video_resume.note
    video_resume.note = lambda *a, **k: (notes.append(a[1:]), _note(*a, **k))[-1]

    def step1(d):
        cv, sl = d.canvas, getattr(d, "slider", None)
        chk(sl is not None, "A 창에 탐색 막대")
        if sl is None:
            return QDialog.DialogCode.Rejected
        chk(pump(lambda: d.shown > 0, 5), "A 재생기의 장면이 온다")
        chk(not pb.player or pb.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState, "D 본문 재생은 멈춤")
        chk(pump(lambda: color(cv) == "초록", 4) and 9500 <= d.position_ms() <= 11500, "A 본문에서 보던 자리(10초)로 열림", "%s %s" % (color(cv), d.position_ms()))
        d.set_margins([10.0, 10.0, 12.5, 12.5]); m = d.margins()
        notes.clear()
        QTest.mouseClick(sl, LB, NO, at(sl, 20_000))
        chk(pump(lambda: color(cv) == "파랑", 5) and d.margins() == m, "A 막대를 눌러 20초 — 장면만 바뀌고 틀 그대로", "%s %s" % (color(cv), d.margins()))
        chk(d.lbl_time.text().startswith("0:20") and "0:24" in d.lbl_time.text(), "A 지금·전체 시각", d.lbl_time.text())
        # B 빠르게 끌기
        QTest.mousePress(sl, LB, NO, at(sl, sl.value()))
        for i in range(40):
            QTest.mouseMove(sl, at(sl, 20_000 - i * 450)); pump(timeout=0.012)
        QTest.mouseMove(sl, at(sl, 2_000)); QTest.mouseRelease(sl, LB, NO, at(sl, 2_000))
        chk(pump(lambda: color(cv) == "빨강" and d._want is None, 4) and d.margins() == m and abs(d.position_ms() - 2000) < 400,
            "B 빠르게 끌어도 마지막 자리 장면", "%s %s" % (color(cv), d.position_ms()))
        QTest.mouseClick(d.btn_fwd, LB)
        chk(pump(lambda: color(cv) == "초록", 4) and abs(d.position_ms() - 12_000) < 500, "B 10초 앞으로", str(d.position_ms()))
        QTest.keyClick(cv, Qt.Key.Key_Right)
        chk(pump(lambda: color(cv) == "파랑", 4), "B → 키")
        QTest.mouseClick(d.btn_back, LB); QTest.mouseClick(d.btn_back, LB)
        chk(pump(lambda: color(cv) == "빨강", 4), "B 10초 뒤로 두 번(기다리지 않고)", "%s %s" % (color(cv), d.position_ms()))
        p0 = d.position_ms(); n0 = d.shown
        QTest.keyClick(cv, Qt.Key.Key_Space)
        chk(pump(lambda: d.playing() and d.shown > n0 + 5 and d.position_ms() > p0 + 500, 6), "B Space 재생", str(d.position_ms()))
        r = cv._img_rect(); x = int(r.left() + r.width() * 0.125); y = int(r.center().y())
        QTest.mousePress(cv, LB, NO, QPoint(x, y)); QTest.mouseMove(cv, QPoint(x + int(r.width() * 0.125), y)); pump(timeout=0.1)
        QTest.mouseRelease(cv, LB, NO, QPoint(x + int(r.width() * 0.125), y))
        chk(d.playing() and 23 <= d.margins()[2] <= 27, "B 재생 중에도 틀을 끈다", str(d.margins()))
        QTest.mouseClick(d.btn_play, LB); chk(pump(lambda: not d.playing(), 3), "B 단추로 멈춤")
        # C 소리·결과만
        chk(d.audio is None and d.btn_mute.isEnabled(), "C 처음은 소리 없음(켤 수 있음)")
        QTest.mouseClick(d.btn_mute, LB); chk(d.audio is not None and not d.audio.isMuted(), "C 눌러 켬")
        d.audio.setVolume(0.0)
        QTest.mouseClick(d.btn_mute, LB); chk(d.audio.isMuted(), "C 다시 눌러 끔")
        d.set_margins([25.0, 25.0, 25.0, 25.0])
        d.chk_result.setChecked(True); pump(timeout=0.1)
        g = cv.grab().toImage(); c = g.pixelColor(g.width() // 2, g.height() // 2); e = g.pixelColor(g.width() // 2, 6)
        chk(min(c.red(), c.green(), c.blue()) > 230 and min(e.red(), e.green(), e.blue()) > 230, "C 잘린 결과만 — 흰 상자가 가득", "%s %s" % (c.getRgb(), e.getRgb()))
        chk(cv._hit(cv._img_rect().center()) is None and not cv._inside_box(cv._img_rect().center()), "C 결과만 볼 때는 틀을 고치지 않음")
        d.chk_result.setChecked(False)
        chk(not notes, "D 창에서 본 자리는 이어 보기 기억에 안 적힘", str(notes))
        return QDialog.DialogCode.Accepted
    out["fn"] = step1
    r = VE.ui_crop(mw, str(V))
    chk(r == str(V) and (tmp / "_원본" / V.name).is_file(), "D [크롭] — 파일을 놓아 끝까지 잘림", "%s %s %s" % (r, GUARD.seen[-2:], mw.status.currentMessage()))
    b = video_io.probe(V)
    chk((b.width, b.height) == (160, 120) and b.acodec, "D 잘린 크기·소리", str(b))

    def white(p):
        """잘린 결과의 장면에서 가장 어두운 곳(네 구석·가운데) — 흰 상자만 남았나."""
        from PyQt6.QtGui import QImage
        im = QImage.fromData(VE.frame_jpeg(str(p), 1.0))
        w, h = im.width(), im.height()
        ps = [(5, 5), (w - 6, 5), (5, h - 6), (w - 6, h - 6), (w // 2, h // 2)]
        return min(min(im.pixelColor(*q).red(), im.pixelColor(*q).green(), im.pixelColor(*q).blue()) for q in ps), w, h

    # ── E 화면의 흰 상자에 틀을 맞춰 자른다 ──
    def fit(d):
        cv = d.canvas
        pump(lambda: d.shown > 0 and d._frame is None, 5); pump(timeout=0.2)
        im = cv._img; w, h = im.width(), im.height()
        out["shape"] = (w, h)

        def wh(x, y):
            c = im.pixelColor(x, y); return min(c.red(), c.green(), c.blue()) > 200
        xs = [x for x in range(2, w - 2) if any(wh(x, y) for y in range(4, h - 4, 4))]      # 맨 끝 줄은 뺀다 — 홀수 크기에서 Qt 변환이 남기는 한 줄
        ys = [y for y in range(2, h - 2) if any(wh(x, y) for x in range(4, w - 4, 4))]
        d.set_margins([(ys[0] + 2) * 100.0 / h, (h - ys[-1] + 1) * 100.0 / h, (xs[0] + 2) * 100.0 / w, (w - xs[-1] + 1) * 100.0 / w])
        out["q"] = (d.audio is None, d.btn_mute.isEnabled())
        return QDialog.DialogCode.Accepted
    out["fn"] = fit
    for p, nm, portrait in ((ODD, "홀수 크기", False), (SAR, "화소 비율 2:1", False), (ROT, "회전 메타 세로", True)):
        show(p)
        r = VE.ui_crop(mw, str(p))
        lo, w, h = white(p) if r else (0, 0, 0)
        chk(r == str(p) and lo > 200 and (out["shape"][0] < out["shape"][1]) == portrait, "E %s — 화면의 틀과 결과가 같은 자리" % nm, "%s 어두운 곳 %s %dx%d 화면 %s" % (r, lo, w, h, out.get("shape")))
    chk(out["q"] == (True, False), "C 소리 없는 파일이면 소리 단추 꺼짐", str(out["q"]))

    # ── F 같은 결함이던 구간 창 — 표시한 시작 자리로 열린다 ──
    rd = VE.RangeDialog(mw, str(tmp / "_원본" / V.name), "videoCut", "구간", "", 10.0, 20.0, 24.0)
    rd.show()
    chk(pump(lambda: abs(rd.position_s() - 10.0) < 0.3, 5), "F 구간 창이 표시한 시작(10초)으로 열림", str(rd.position_s()))
    rd.release(); rd.close(); rd.deleteLater(); pump(timeout=0.2)

    # ── 취소 ──
    show(Q)
    out["fn"] = lambda d: (pump(lambda: d.shown > 0, 5), out.update(d=d), QDialog.DialogCode.Rejected)[-1]
    r = VE.ui_crop(mw, str(Q))
    chk(r is None and out["d"].player is None and not (tmp / "_원본" / Q.name).exists(), "D [취소]면 그대로·재생기 놓음")
    chk(pump(lambda: not [x for x in app.findChildren(QMediaPlayer) + mw.findChildren(QMediaPlayer) if Path(x.source().toLocalFile()).name == Q.name], 6), "D 재생기가 남지 않음")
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
