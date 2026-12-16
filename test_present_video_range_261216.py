# -*- coding: utf-8 -*-
"""261211-120·-121: 사진 모드 슬라이드쇼(발표 창) 조절 바 — '처음부터' 단추(Home) · '구간 설정'(구간 창 부품을 보기 전용으로)
(발표 SOT §6.4 '처음부터 단추·구간 설정', 동영상 보기 SOT §4.13 '슬라이드쇼 조절 바').

실제 MainWindow·F5 로(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
차례: V(6초) → P(사진)
  A -120 '처음부터' 단추를 누르면 처음으로 가서 재생, 키 Home 도(파일은 그대로)
  B -121 바에 A·B·구간 지움 단추가 없고 '구간 설정' 하나 — 누르면 구간 줄(시작·끝 칸·[ ] 단추·구간 지움)이 바 위에 펼쳐지고 탐색바에 처음~끝 표식
  C 탐색바의 ] 표식을 실제 마우스로 끌면 끝이 바뀌고(끝 칸도) 멈춘 채 그 자리 화면
  D 시작 칸(위 단추)을 바꾸면 시작 표식·그 자리 화면
  E 재생하면 그 구간만(시작부터, 끝에서 멈춤) — 새 파일을 만들지 않음 · 구간이 있으면 Home 은 구간 시작
  F 다시 누르면 줄을 접고 구간은 남음 · 다른 파일로 넘기면 구간 지움·줄 접힘
수정 전 코드로 실패한다."""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF, QEvent
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtGui import QMouseEvent
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_video_range_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "슬라이드쇼 구간 설정 261216", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_vrange_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0
    V = tmp / "가 영상.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
                    "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(V)], capture_output=True, creationflags=NOWIN, timeout=120)
    from PIL import Image
    P = tmp / "나 사진.jpg"
    Image.new("RGB", (400, 300), (60, 120, 200)).save(P, "JPEG")
    now = time.time()
    for i, f in enumerate((V, P)):
        os.utime(f, (now - i * 60, now - i * 60))

    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "slide_video_next", "slide_interval_s"):
        pic.pop(k, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    mw.activateWindow(); mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_F5)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pres.resize(1280, 720); pump(timeout=0.3)
    pp = pres.__dict__.get("_polyvid_present")
    pump(lambda: pp is not None and pp.playing() and pp.player.position() > 1500, 8)
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 715)); pump(timeout=0.3)
    bar = pres.findChild(QWidget, "presVideoBar")
    chk(bar is not None and bar.isVisible(), "바 보임")
    files0 = sorted(os.listdir(tmp))

    # ── A -120 ──
    brs = bar.findChild(QWidget, "presVideoRestart")
    chk(brs is not None and brs.isVisible(), "A '처음부터' 단추")
    if brs is not None:
        QTest.mouseClick(brs, Qt.MouseButton.LeftButton); pump(timeout=0.3)
    chk(pp.playing() and pp.player.position() < 900, "A 누르면 처음으로 가서 재생", str((pp.playing(), pp.player.position())))
    pump(lambda: pp.player.position() > 1500, 5)
    QTest.keyClick(pres, Qt.Key.Key_Home); pump(timeout=0.3)
    chk(pp.playing() and pp.player.position() < 900 and str(pres._path) == str(V), "A 키 Home 도 처음부터(파일 그대로)",
        str((pp.player.position(), pres._path)))

    # ── B -121 ──
    names = {w.objectName() for w in bar.findChildren(QWidget)}
    chk(not ({"presVideoA", "presVideoB"} & names), "B A·B 단추 없음", str(sorted(names)))
    brg = bar.findChild(QWidget, "presVideoRange")
    chk(brg is not None and brg.isVisible() and brg.isCheckable(), "B '구간 설정' 단추")
    if brg is None:
        raise SystemExit
    seek = bar.findChild(QWidget, "presVideoSeek")
    pump(lambda: seek.maximum() > 0, 3)
    dur = seek.maximum()
    h0 = bar.height()
    QTest.mouseClick(brg, Qt.MouseButton.LeftButton); pump(timeout=0.2)
    row = bar.findChild(QWidget, "presVideoRangeRow")
    ed_a, ed_b = bar.findChild(QWidget, "presVideoRangeStart"), bar.findChild(QWidget, "presVideoRangeEnd")
    chk(row is not None and row.isVisible() and bar.height() > h0, "B 누르면 구간 줄이 바 위에 펼쳐짐", str((h0, bar.height())))
    chk(ed_a is not None and ed_b is not None and abs(ed_a.value()) < 0.01 and abs(ed_b.value() * 1000 - dur) < 50
        and list(seek.marks) == [0, dur], "B 처음~끝 표식·시작·끝 칸", str((getattr(seek, "marks", None), dur)))
    for nm in ("presVideoSetStart", "presVideoSetEnd", "presVideoClear"):
        w = bar.findChild(QWidget, nm)
        chk(w is not None and w.isVisible(), "B 구간 줄 단추 %s" % nm)

    # ── C 실제 마우스로 ] 끌기 ──
    def mouse(kind, x, btns):
        y = seek.height() / 2.0
        ev = QMouseEvent(kind, QPointF(x, y), seek.mapToGlobal(QPointF(x, y)), Qt.MouseButton.LeftButton,
                         btns, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(seek, ev)
    x_end, x_to = seek.x_of(dur), seek.x_of(3000)
    mouse(QEvent.Type.MouseButtonPress, x_end, Qt.MouseButton.LeftButton)
    for i in range(1, 6):
        mouse(QEvent.Type.MouseMove, x_end + (x_to - x_end) * i / 5.0, Qt.MouseButton.LeftButton)
        pump(timeout=0.05)
    mouse(QEvent.Type.MouseButtonRelease, x_to, Qt.MouseButton.NoButton)
    pump(timeout=0.5)
    b = bar.mark_b
    chk(b is not None and abs(b - 3000) < 200 and abs(ed_b.value() * 1000 - b) < 5, "C ] 를 끌면 끝이 바뀜(끝 칸도)",
        str((b, ed_b.value())))
    chk(not pp.playing() and b is not None and abs(pp.player.position() - b) < 300, "C 멈춘 채 그 자리 화면",
        str((pp.playing(), pp.player.position())))

    # ── D 시작 칸 ──
    for _ in range(10):
        ed_a.stepUp()                                  # 위 단추 열 번 = 1초
    pump(timeout=0.4)
    chk(bar.mark_a is not None and abs(bar.mark_a - 1000) < 5 and list(seek.marks)[0] == bar.mark_a, "D 시작 칸 → 시작 표식",
        str((bar.mark_a, seek.marks)))
    chk(not pp.playing() and abs(pp.player.position() - 1000) < 300, "D 그 자리 화면", str(pp.player.position()))

    # ── E 구간만 재생·저장 없음 ──
    a, b = bar.range()
    seen = []
    pp.player.positionChanged.connect(seen.append)
    QTest.mouseClick(bar.findChild(QWidget, "presVideoPlay"), Qt.MouseButton.LeftButton)
    pump(lambda: pp.playing(), 3)
    pump(lambda: not pp.playing(), 5); pump(timeout=0.3)
    run = [x for x in seen if x > 50]
    chk(run and min(run) >= a - 300 and not pp.playing() and b - 300 <= pp.player.position() <= b + 400 and str(pres._path) == str(V),
        "E 재생하면 그 구간만(시작부터, 끝에서 멈춤)", "a=%s b=%s 처음=%s 멈춘 자리=%s" % (a, b, run[:3], pp.player.position()))
    pp.player.positionChanged.disconnect(seen.append)
    chk(sorted(os.listdir(tmp)) == files0, "E 새 파일을 만들지 않음(보기 전용)", str(sorted(os.listdir(tmp))))
    QTest.keyClick(pres, Qt.Key.Key_Home); pump(timeout=0.4)
    chk(pp.playing() and a - 200 <= pp.player.position() <= b, "E 구간이 있으면 Home 은 구간 시작", str(pp.player.position()))
    pp.player.pause(); pump(timeout=0.2)

    # ── F 접기·넘기기 ──
    QTest.mouseClick(brg, Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(not row.isVisible() and bar.height() == h0 and bar.range() == (a, b)
        and "[" in bar.findChild(QWidget, "presVideoTime").text(), "F 다시 누르면 줄을 접고 구간은 남음")
    QTest.mouseClick(brg, Qt.MouseButton.LeftButton); pump(timeout=0.2)
    QTest.keyClick(pres, Qt.Key.Key_Right); pump(lambda: str(pres._path) == str(P), 5)
    QTest.keyClick(pres, Qt.Key.Key_Left); pump(lambda: pp.path == str(V), 5); pump(timeout=0.3)
    chk(bar.range() is None and not brg.isChecked() and not row.isVisibleTo(bar), "F 다른 파일로 넘기면 구간 지움·줄 접힘")
    pres.close(); pump(timeout=0.5)
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
for m_ in fails:
    print(" -", m_)
sys.stdout.flush(); os._exit(1 if fails else 0)
