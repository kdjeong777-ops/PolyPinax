# -*- coding: utf-8 -*-
"""261211-191: 화면 숨기기·타이틀에서 마우스를 움직이면 회색 포인터 (발표 SOT §6.11). 실제 발표 창·창 시스템 길의 마우스 움직임(오프스크린).

  A 검은 화면: 띄운 순간·떨림(몇 px)·띄엄띄엄 밀림에는 안 보임 → 움직이면 회색(빨강 아님), 겹은 그대로 → 멈추면 다시 숨음, 떨림은 숨기를 늦추지 않음
  B 검정·흰색·중간 회색 바탕 모두에서 보이는 색, 크기는 발표 포인터와 같음
  C 닫으면 발표의 종전 포인터 · 창을 옮겨도(화면2) 같음
  D 동영상 타이틀 위에서도 창에 실제로 걸린 커서가 그 포인터 · 남은 시간 글 위도
수정 전 코드로 실패한다(늘 숨김)."""
import os, sys, tempfile, shutil, subprocess, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_cover_ptr_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "겹 포인터 261219", echo=False)
fails = []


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


BLANK = Qt.CursorShape.BlankCursor
tmp = Path(tempfile.mkdtemp(prefix="polypdf_cptr_"))
try:
    import test_fixtures as TF
    from viewer.widgets import presentation as P
    from viewer.widgets.pres_title import TitleCover
    from viewer import title_styles as TS, video_io
    pdf = tmp / "a.pdf"
    shutil.copy(str(TF.text_pdf()), str(pdf))
    pres = P.PresentationWindow(str(pdf), 0)
    pres.resize(1280, 720); pres.show(); pres.activateWindow(); pump(timeout=0.2)
    win = pres.windowHandle()

    def move(x, y, wait=0.02):
        QTest.mouseMove(win, QPoint(x, y)); pump(timeout=wait)

    def cover():
        return next((w for w in pres.findChildren(QWidget, "presCover") if w.isVisible()), None)

    def shape():
        return cover().cursor().shape()

    def mid(cur):
        im = cur.pixmap().toImage()
        return QColor(im.pixelColor(im.width() // 2, im.height() // 2)), im

    def sweep(x, y):
        for i in range(1, 7):
            move(x + i * 10, y)

    # A
    move(600, 300)
    pres._covers.show_black(); pump(timeout=0.1)
    chk(cover() is not None and shape() == BLANK, "A 띄운 순간에는 안 보임")
    for i in range(12):
        move(600 + (i % 2) * 3, 300 + (i % 3))
    chk(shape() == BLANK, "A 떨림에는 안 보임")
    for i in range(5):
        move(604 + i * 4, 300, 0.6)
    chk(shape() == BLANK, "A 띄엄띄엄 조금씩 밀려도 안 보임")
    sweep(620, 300)
    chk(cover() is not None and shape() != BLANK, "A 움직이면 보임, 겹은 그대로")
    if shape() != BLANK:
        c, im = mid(cover().cursor())
        chk(c.saturation() < 20 and c.alpha() > 200, "A 회색(빨강 아님)", c.name())
        red = pres._make_pointer_cursor(P.DEFAULT_POINTERS[0])
        chk(im.size() == red.pixmap().size() and cover().cursor().hotSpot() == red.hotSpot(), "B 크기·가운데는 발표 포인터와 같음")
        rim = QColor(im.pixelColor(im.width() // 2, 4))
        for bg in ("#000000", "#ffffff", c.name()):
            b = QColor(bg)
            d = max(abs(x.lightness() * x.alphaF() + b.lightness() * (1 - x.alphaF()) - b.lightness()) for x in (c, rim))
            chk(d >= 40, "B %s 바탕에서도 보임" % bg, "%.0f" % d)
        t0 = time.monotonic()
        while time.monotonic() - t0 < P.POINTER_HIDE_MS / 1000 + 0.4:
            move(680 + int(time.monotonic() * 20) % 2 * 2, 300, 0.05)
        chk(shape() == BLANK, "A 멈추면 다시 숨음(떨림은 늦추지 않음)")
        sweep(690, 320)
        chk(shape() != BLANK, "A 다시 움직이면 다시")
        pres.move(300, 150); pump(timeout=0.1); sweep(300, 400)
        chk(cover() is not None and shape() != BLANK, "C 창을 옮겨도 같음")
    pres._covers.close(); pump(timeout=0.2)
    c, _ = mid(pres.cursor())
    chk(cover() is None and c.name() == QColor(P.DEFAULT_POINTERS[0]["fill"]).name() and pres._ptr_timer.isActive(), "C 닫으면 발표의 종전 포인터", c.name())

    # D
    FF = video_io.find_ffmpeg()
    if not FF:
        print("SKIP - D ffmpeg.exe 없음")
    else:
        subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=4", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", str(tmp / "v.mp4")], capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=60)
        st = TS.Style(tmp, {"items": [{"file": "v.mp4"}]})
        pres._covers.put(lambda h, done: TitleCover(h, done, st, "v.mp4", 0.0, lambda: 300.0))
        pump(lambda: cover()._player.position() > 200, 8)
        chk(win.cursor().shape() == BLANK or shape() == BLANK, "D 동영상 타이틀 — 처음엔 안 보임")
        sweep(500, 350)
        chk(shape() != BLANK and win.cursor().shape() == Qt.CursorShape.BitmapCursor and mid(win.cursor())[0].saturation() < 20,
            "D 동영상 위 — 창에 걸린 커서가 회색 포인터", str(win.cursor().shape()))
        tm = cover().time
        p = tm.mapTo(pres, tm.rect().center())
        sweep(p.x() - 30, p.y())
        chk(win.cursor().shape() == Qt.CursorShape.BitmapCursor, "D 남은 시간 글 위도")
        pump(timeout=P.POINTER_HIDE_MS / 1000 + 0.3)
        chk(win.cursor().shape() == BLANK, "D 멈추면 창의 커서도 숨음", str(win.cursor().shape()))
        pres._covers.close(); pump(timeout=0.2)
    pres.close(); pump(timeout=0.2)
except Exception:                                              # noqa: BLE001 — 본문이 도중에 끝나도 판정은 낸다
    import traceback
    traceback.print_exc(file=sys.stdout); fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
