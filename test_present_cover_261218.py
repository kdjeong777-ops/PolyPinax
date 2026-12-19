# -*- coding: utf-8 -*-
"""261211-174: 발표 '화면 숨기기' — 검은 화면(발표 SOT §6.11). 실제 MainWindow 발표·실제 키·마우스 이벤트(오프스크린).

  A 띠: '화면 숨기기' 그림 단추가 펜 색 단추 왼쪽에 조금 띄워, 그 오른쪽 '타이틀' · 우클릭 메뉴 두 항목
  B Ctrl+0 → 온통 검은 겹, 수식 키 홀로·음량 키·되풀이·마우스 움직임·휠로는 안 닫힘, 겹 위로 띠가 뜨지 않음
  C 아무 키(→·Space·Esc·Ctrl+0)로 닫힘 — 쪽은 그대로, 발표는 그대로, 닫은 키의 되풀이도 새지 않음
  D 왼쪽·오른쪽 누름으로 닫힘 — 쪽 그대로, 두 번째 누름도 안 새고, 그 뒤에는 종전대로 넘어감
  E 단추를 눌러 띄움 · 자동 넘김은 거름 · 본문 읽기는 멈춤
  F 동영상 차례: 멈췄다가 이어 재생, 멈춰 둔 것은 그대로 · 링크 겹 위에서도 · 발표 창을 닫으면 정리
수정 전 코드로 실패한다."""
import os, sys, tempfile, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF, QEvent
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget, QMenu
from PyQt6.QtGui import QKeyEvent, QWheelEvent, QContextMenuEvent
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_cover_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "화면 숨기기 261218", echo=False)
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


K, M = Qt.Key, Qt.KeyboardModifier
L, R = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
from PyQt6.QtTest import QTest
tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_cover_"))
pres = None


def cover():
    return next((w for w in pres.findChildren(QWidget, "presCover") if w.isVisible()), None)


def focus():
    """실제처럼 — 키는 포커스를 가진 위젯이 받는다(창이 활성)."""
    return QApplication.focusWidget() or pres


def key(k, mod=M.NoModifier):
    QTest.keyClick(focus(), k, mod); pump(timeout=0.05)


def raw(t, k, mod=M.NoModifier, auto=False, to=None):
    app.sendEvent(to or focus(), QKeyEvent(t, k, mod, "", auto)); pump(timeout=0.02)


def click(btn=L, pos=None):
    QTest.mouseClick(pres.windowHandle(), btn, M.NoModifier, pos or QPoint(900, 400)); pump(timeout=0.05)


def rest():
    """두 번 누르기 시간이 지나게."""
    pump(timeout=QApplication.doubleClickInterval() / 1000 + 0.1)


try:
    import pymupdf
    from viewer.app import MainWindow
    from test_fixtures import wait_main_open
    pdf = tmp / "가 문서.pdf"
    d = pymupdf.open()
    for i in range(6):
        d.new_page(width=800, height=500).insert_text((60, 100), "page %d" % (i + 1), fontsize=40)
    d.save(str(pdf)); d.close()
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.3)
    mw.open_pdf(pdf)
    wait_main_open(mw)
    pump(lambda: mw.main_view.current_file() is not None, 8); pump(timeout=0.5)
    mw._open_presentation()
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pres.resize(1280, 720); pres.activateWindow(); pres.setFocus(); pump(timeout=0.3)
    pres._go(2); pump(timeout=0.2)

    # ── A ──
    row = pres._tb_row1
    hide = pres.findChild(QWidget, "pres_hide_screen")
    title = pres.findChild(QWidget, "pres_title")
    chk(hide is not None and title is not None, "A 띠에 '화면 숨기기'·'타이틀' 단추")
    if hide is not None and title is not None:
        pres._show_topbar(); pump(timeout=0.2)
        a, b, p1 = (w.mapTo(pres, QPoint(0, 0)).x() for w in (hide, title, pres._tb_pen_btns[0]))
        chk(a < b < p1, "A 차례: 화면 숨기기 → 타이틀 → 펜 색", str((a, b, p1)))
        chk(p1 - (b + title.width()) >= 16, "A 색 단추와 조금 띄움", str(p1 - b - title.width()))
        chk(not hide.text() and not hide.icon().isNull() and "Ctrl" not in hide.toolTip(), "A 그림 단추(키는 키캡으로)")
        for wd, full in ((1920, True), (1536, False)):
            pres.resize(wd, 800); pres._show_topbar(); pump(timeout=0.1)
            mh = pres._topbar.minimumSizeHint().width()
            chk(mh <= wd and bool(pres._tb_linkplay.text()) is full, "A 띠가 %dpx 에 들어간다(%s)" % (wd, "글" if full else "그림만"),
                str((mh, pres._tb_linkplay.text())))
        pres.resize(1280, 720); pump(timeout=0.1)
        pres._hide_topbar()
    seen = {}
    _exec = QMenu.exec

    def fake_exec(self, *a, **k):
        seen["t"] = [x.text() for x in self.actions()]
        for x in self.actions():
            if x.objectName() == seen.get("pick"):
                x.trigger()
                return x
        return None
    QMenu.exec = fake_exec
    app.sendEvent(pres, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(600, 400), pres.mapToGlobal(QPoint(600, 400))))
    txt = [t.split("\t")[0] for t in seen.get("t", [])]
    chk("화면 숨기기" in txt and "타이틀" in txt and txt.index("타이틀") == txt.index("화면 숨기기") + 1, "A 우클릭 메뉴에 두 항목", str(txt))
    seen["pick"] = "pres_hide_screen_act"
    app.sendEvent(pres, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(600, 400), pres.mapToGlobal(QPoint(600, 400))))
    pump(timeout=0.1)
    chk(cover() is not None, "A 우클릭 '화면 숨기기' 로 띄움")
    seen["pick"] = None
    QMenu.exec = _exec
    key(K.Key_A)
    chk(cover() is None, "A 아무 글자 키로 닫음")

    # ── B ──
    key(K.Key_0, M.ControlModifier)
    cv = cover()
    chk(cv is not None and cv.geometry() == pres.rect(), "B Ctrl+0 이 창 전체를 덮는다")
    if cv is None:
        raise SystemExit("겹이 없어 나머지를 볼 수 없다")
    im = pres.grab().toImage()
    chk(all(im.pixelColor(x, y).rgb() & 0xFFFFFF == 0 for x in range(0, im.width(), 37) for y in range(0, im.height(), 29)), "B 온통 검다")
    raw(QEvent.Type.KeyPress, K.Key_0, M.ControlModifier, True)
    chk(cover() is not None, "B Ctrl+0 을 누르고 있어도(되풀이) 닫히지 않음")
    for k in (K.Key_Control, K.Key_Shift, K.Key_Alt, K.Key_VolumeUp, K.Key_CapsLock):
        key(k)
    chk(cover() is not None, "B 수식 키 홀로·음량 키로는 닫히지 않음")
    key(K.Key_Right, M.AltModifier)
    chk(cover() is not None and pres._page == 2, "B Alt 조합은 닫지도 발표로 새지도 않음", str(pres._page))
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 5)); pump(timeout=0.2)
    QTest.mouseMove(pres.windowHandle(), QPoint(3, 300)); pump(timeout=0.2)
    chk(cover() is not None and not pres._topbar.isVisible() and not pres._thumb_panel.isVisible(), "B 마우스를 움직여도 띠·썸네일이 뜨지 않음")
    app.sendEvent(cover(), QWheelEvent(QPointF(600, 400), QPointF(600, 400), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
                                       M.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)); pump(timeout=0.1)
    chk(cover() is not None and pres._page == 2, "B 휠은 아무 일 없음")
    pres.resize(1000, 600); pump(timeout=0.1)
    chk(cover().geometry() == pres.rect(), "B 창 크기가 바뀌면 따라간다")
    pres.resize(1280, 720); pump(timeout=0.1)

    # ── C ──
    raw(QEvent.Type.KeyPress, K.Key_Right)
    chk(cover() is None and pres._page == 2, "C → 로 닫힘 — 쪽은 그대로", str(pres._page))
    raw(QEvent.Type.KeyPress, K.Key_Right, auto=True)
    chk(pres._page == 2, "C 닫은 키를 누르고 있어도 넘어가지 않음", str(pres._page))
    raw(QEvent.Type.KeyRelease, K.Key_Right)
    key(K.Key_Right)
    chk(pres._page == 3, "C 그다음 → 는 종전대로 넘어감", str(pres._page))
    for k, m, nm in ((K.Key_Space, M.NoModifier, "Space"), (K.Key_Escape, M.NoModifier, "Esc"), (K.Key_0, M.ControlModifier, "Ctrl+0"),
                     (K.Key_1, M.ControlModifier, "Ctrl+1"), (K.Key_Tab, M.NoModifier, "Tab")):
        key(K.Key_0, M.ControlModifier)
        on = cover() is not None
        key(k, m)
        chk(on and cover() is None and pres.isVisible() and pres._page == 3, "C %s 로 닫힘 — 발표·쪽 그대로" % nm, str((on, pres.isVisible(), pres._page)))

    # ── D ──
    for b, nm in ((L, "왼쪽"), (R, "오른쪽")):
        key(K.Key_0, M.ControlModifier)
        click(b)
        chk(cover() is None and pres._page == 3 and QApplication.activePopupWidget() is None, "D %s 누름으로 닫힘 — 쪽 그대로·메뉴 없음" % nm, str(pres._page))
        click(L)
        chk(pres._page == 3, "D 두 번째 누름도 새지 않음(%s)" % nm, str(pres._page))
        rest()
    click(L)
    chk(pres._page == 4, "D 그 뒤 누름은 종전대로 다음 쪽", str(pres._page))

    # ── E ──
    pres._show_topbar(); pump(timeout=0.1)
    QTest.mouseClick(hide, L); pump(timeout=0.1)
    chk(cover() is not None and not pres._topbar.isVisible(), "E 단추로 띄움")
    chk(pres._auto_free() is False, "E 자동 넘김은 거른다")
    key(K.Key_A)
    chk(cover() is None and pres._auto_free() is True, "E 닫으면 자동 넘김 다시")
    rt = pres._read_target
    calls = []
    rt._mine, rt.toggle = (lambda: True), (lambda: calls.append(1))
    key(K.Key_0, M.ControlModifier)
    chk(calls == [1], "E 본문 읽기는 멈춘다", str(calls))
    key(K.Key_A)
    chk(calls == [1], "E 저절로 다시 읽지 않는다")
    del rt._mine, rt.toggle

    # 링크 겹(§6.10) 위에서도 — 겹은 별도 창이라 그 창을 덮는다
    from PIL import Image
    from viewer.widgets.media_overlay import MediaOverlay
    Image.new("RGB", (200, 100), (9, 99, 200)).save(tmp / "링크.png")
    ov = MediaOverlay(pres)
    ov.show_items([{"path": str(tmp / "링크.png"), "type": "image", "name": "링크"}], 0); pump(timeout=0.3)
    QTest.keyClick(ov, K.Key_0, M.ControlModifier); pump(timeout=0.1)
    ocv = next((w for w in ov.findChildren(QWidget, "presCover") if w.isVisible()), None)
    chk(ocv is not None and ocv.geometry() == ov.rect(), "E 링크 겹 위에서도 Ctrl+0")
    QTest.keyClick(ocv or ov, K.Key_Escape); pump(timeout=0.1)
    chk(not pres._covers.active() and ov.isVisible(), "E Esc 는 검은 화면만 닫는다")
    ov.close(); pump(timeout=0.1)
    pres.activateWindow(); pres.setFocus()

    # ── F ──
    from viewer import video_io
    FF = video_io.find_ffmpeg()
    if not FF:
        print("SKIP - F: ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
        key(K.Key_0, M.ControlModifier)
        pres.close(); pump(timeout=0.3)
    else:
        pres.close(); pump(timeout=0.3)
        mdir = tmp / "m"; mdir.mkdir()
        V = mdir / "가 영상.mp4"
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=20",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(V)], capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
        pic = mw._photo_prefs(); pic["view_kind"] = "mixed"; pic["video_muted"] = True
        mw._photo_apply_view_kind(); mw._set_photo_mode(True)
        mw.bookmark_tree.load_folder(mdir); pump(timeout=1.0)
        mw._photo_open_file(str(V))
        pump(lambda: str(getattr(getattr(mw.main_view, "_doc", None), "path", "")) == str(V))
        mw._open_presentation(); pump(timeout=0.3)
        pres = mw._present
        pres.resize(1280, 720); pres.activateWindow(); pres.setFocus()
        pp = pres.__dict__.get("_polyvid_present")
        pump(lambda: pp is not None and pp.playing() and pp.player.position() > 300, 8)
        key(K.Key_0, M.ControlModifier)
        chk(cover() is not None and not pp.playing(), "F 동영상이 멈춘다")
        at = pp.player.position()
        key(K.Key_Space)
        pump(lambda: pp.playing() and pp.player.position() > at, 5)
        chk(cover() is None and pp.playing() and at <= pp.player.position() < at + 4000, "F 돌아오면 그 자리부터 이어 재생", str((at, pp.player.position())))
        pp.player.pause(); pump(timeout=0.2)
        key(K.Key_0, M.ControlModifier); click(L); pump(timeout=0.3)
        chk(cover() is None and not pp.playing(), "F 멈춰 둔 것은 그대로 멈춤(누름도 재생으로 새지 않음)")
        rest()
        pres.setFocus()
        key(K.Key_0, M.ControlModifier)
        pres.close(); pump(timeout=0.3)
        chk(pres._covers.cover is None if hasattr(pres, "_covers") else False, "F 발표 창을 닫으면 겹도 정리")
except BaseException as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % (e,))
finally:
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print("ALL PASS" if not fails else "FAILED %d" % len(fails))
    sys.stdout.flush()
    os._exit(1 if fails else 0)
