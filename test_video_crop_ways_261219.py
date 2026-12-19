# -*- coding: utf-8 -*-
"""261211-189: 동영상에서 본문 툴바·단축키의 크롭 — 누르면 오류이던 것 (동영상 보기 SOT §4.21·§4.9).

-166 검사(`test_video_crop_261218.py`)는 메뉴 항목의 있음만 보고 `ui_crop` 을 바로 불러, 편집 모드 본문 툴바 단추(`btn_crop`)가
PDF 크롭 창으로 흘러가는 것을 놓쳤다. 여기서는 **실제 단추를 마우스로 누르고 실제 키를 친다**(오프스크린, 실제 설정 폴더를 쓰지 않는다).
표본은 화면 캡처 녹화와 같은 성질 — 소리 없음·가변 프레임·홀수 크기(ffmpeg.exe 가 만든다, 없으면 명시적 SKIP).
  A 편집 모드 크롭 단추 → 동영상 크롭 창 → 끝까지 잘려 원본 자리에(소리 없음·길이 그대로), 원본은 `_원본`
  B Ctrl+Shift+X 도 같은 창 · 책갈피창에서 동영상 둘을 고르면 안내만
  C 2단에서 오른쪽 창 단추 → 오른쪽 창의 동영상
  D 읽기 전용 사본(zip·휴대 장치)이면 창 없이 안내
  E 동영상에서 OCR·그리기 키·이미지 붙여넣기는 안내만 — 남긴 필기가 지워지거나 생기지 않음
  F 편집 모드에서 보이는 단추를 모두 눌러도 예외 없음
수정 전 코드로 실패한다(A 예외·창 없음, B 반응 없음, E 필기가 지워짐)."""
import os, sys, tempfile, shutil, time, subprocess
if "--new-window" in sys.argv:
    sys.exit(0)                          # '새 창' 이 이 파일을 다시 띄우면 바로 끝낸다(F 에서도 막지만 안전망)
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
QCoreApplication.setApplicationName("polypdf_video_cropw_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 크롭 길 261219", echo=False)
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
    print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vcropw_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0
    V = tmp / "가 캡처.mp4"; W = tmp / "나 둘째.mp4"
    r = subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=641x361:rate=30:duration=4",
                        "-vf", "select='lt(n,20)+not(mod(n,7))',format=yuv444p,scale=641:361", "-fps_mode", "vfr", "-c:v", "libx264", "-an", str(V)],
                       capture_output=True, creationflags=NOWIN, timeout=60)
    chk(V.is_file() and V.stat().st_size > 0, "표본 만듦", r.stderr.decode("utf-8", "replace")[:200])
    shutil.copy2(V, W)
    a0 = video_io.probe(V)
    chk((a0.width, a0.height) == (641, 361) and not a0.acodec, "표본 — 홀수 크기·소리 없음", str(a0))

    import traceback
    errs = []
    from viewer.app import MainWindow
    import viewer.modal_util as MU
    from PyQt6.QtTest import QTest
    from PyQt6.QtGui import QImage, QShortcut
    from PyQt6.QtWidgets import QDialog, QMessageBox, QAbstractButton, QMenu
    mw = MainWindow(); mw._skip_save_on_close = True
    sys.excepthook = lambda t, v, tb: errs.append("%s: %s @ %s" % (t.__name__, v, traceback.extract_tb(tb)[-1].name))
    mw.resize(1400, 800); mw.show(); pump(timeout=0.4)
    pic = mw._photo_prefs(); pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "warp_backup_dir"):
        pic.pop(k, None)
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp); pump(timeout=0.8)
    mv = mw.main_view

    def opened(v, p, t=8):
        return pump(lambda: str(getattr(getattr(v, "_doc", None), "path", "")) == str(p), t)
    mw._photo_open_file(str(V)); opened(mv, V)
    mw.bookmark_tree.set_edit_mode(True); pump(timeout=0.3)
    seen = []
    mode = {"ok": False}

    def fake(dlg):
        if isinstance(dlg, QMessageBox):
            return 0
        seen.append((dlg.objectName(), dlg.windowTitle()))
        if not mode["ok"] or dlg.objectName() != "videoCrop":
            return QDialog.DialogCode.Rejected
        dlg.show(); pump(timeout=0.2)
        cv = dlg.canvas; r = cv._img_rect(); y = int(r.center().y())
        QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(r.left()) + 1, y))
        QTest.mouseMove(cv, QPoint(int(r.left() + r.width() * 0.25), y))
        QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(r.left() + r.width() * 0.25), y))
        return QDialog.DialogCode.Accepted
    import viewer.app as APP
    MU.run_modal = fake; APP.run_modal = fake

    # ── A 실제 단추 ──
    mode["ok"] = True
    chk(mv.btn_crop.isVisible() and mv.btn_crop.isEnabled(), "A 편집 모드에 크롭 단추")
    QTest.mouseClick(mv.btn_crop, Qt.MouseButton.LeftButton)
    pump(lambda: (tmp / "_원본" / V.name).is_file(), 20)
    chk([s[0] for s in seen] == ["videoCrop"] and not errs, "A 단추 → 동영상 크롭 창, 예외 없음", "%s %s" % (seen, errs))
    bk = tmp / "_원본" / V.name
    ok = bk.is_file()
    b = video_io.probe(V)
    chk(ok and (video_io.probe(bk).width, video_io.probe(bk).height) == (641, 361), "A 원본은 '_원본' 에 처음 크기로")
    chk(470 <= b.width <= 490 and b.width % 2 == 0 and b.height == 360 and not b.acodec and abs(b.duration_s - a0.duration_s) < 0.4,
        "A 끝까지 잘림(짝수·소리 없음·길이 그대로)", "%s / %s" % (a0, b))
    chk(opened(mv, V), "A 본문이 다시 그 동영상")

    # ── B 실제 키 ──
    mode["ok"] = False; seen.clear()
    mw.activateWindow(); mv.setFocus(); pump(timeout=0.3)
    QTest.keyClick(QApplication.focusWidget() or mv, Qt.Key.Key_X, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    chk(pump(lambda: len(seen) == 1, 5) and seen[0][0] == "videoCrop", "B Ctrl+Shift+X → 동영상 크롭 창", str(seen))
    from viewer import key_actions as KA
    real = KA.target_paths; KA.target_paths = lambda m: [str(V), str(W)]; seen.clear()
    try:
        KA.crop(mw)
    finally:
        KA.target_paths = real
    chk(not seen and "하나만" in mw.status.currentMessage(), "B 둘이면 안내만", mw.status.currentMessage())

    # ── D 읽기 전용 ──
    from viewer import photo_zip
    rc = photo_zip.is_cached; photo_zip.is_cached = lambda p: str(p) == str(V); seen.clear()
    try:
        QTest.mouseClick(mv.btn_crop, Qt.MouseButton.LeftButton); pump(timeout=0.3)
    finally:
        photo_zip.is_cached = rc
    chk(not seen and "읽기 전용" in mw.status.currentMessage(), "D 꺼낸 사본이면 창 없이 안내", "%s %s" % (seen, mw.status.currentMessage()))

    # ── E 꾸밈 키·OCR·붙여넣기 ──
    mark = [{"color": "#ff0000", "width": 3, "alpha": 100, "points": [[0.5, 0.5], [0.7, 0.5]]}]
    mv._page_strokes = list(mark)
    seen.clear()
    pen = mv._pen_idx
    for n in ("Ctrl+Shift+1", "Ctrl+`", "Ctrl+E", "Ctrl+Shift+Backspace"):
        q = next((x for x in mw.findChildren(QShortcut) if x.key().toString() == n), None)
        chk(q is not None, "E 키 있음 " + n)
        if q is not None:
            q.activated.emit()
    chk(mv._page_strokes == mark and mv._pen_idx == pen and mv._draw_kind is None, "E 그리기 키는 듣지 않음(필기 그대로)", "%s %s" % (mv._page_strokes, mv._draw_kind))
    chk("꾸미기" in mw.status.currentMessage(), "E 안내", mw.status.currentMessage())
    mv._page_strokes = []
    next(x for x in mw.findChildren(QShortcut) if x.key().toString() == "Ctrl+Alt+O").activated.emit()
    chk(not seen and "자막" in mw.status.currentMessage(), "E OCR 은 창 없이 안내", "%s %s" % (seen, mw.status.currentMessage()))
    im = QImage(40, 30, QImage.Format.Format_RGB32); im.fill(0xff3366)
    QApplication.clipboard().setImage(im)
    chk(not mv.paste_image_from_clipboard(), "E 이미지 붙여넣기도 하지 않음")

    # ── C 2단 오른쪽 창 ──
    mw._view_as_split(); pump(timeout=0.5)
    mw._set_active_pane(1); pump(timeout=0.2)
    from viewer.history import HistoryItem
    from test_fixtures import wait_main_open
    mw._load_main(HistoryItem(W, 0, "", "bookmark")); wait_main_open(mw); chk(opened(mw._mv[1], W), "C 오른쪽 창에 둘째 동영상")
    mw._set_active_pane(0); pump(timeout=0.2); seen.clear()
    QTest.mouseClick(mw._mv[1].btn_crop, Qt.MouseButton.LeftButton); pump(timeout=0.3)
    chk(len(seen) == 1 and W.name in seen[0][1] and mw._active_pane == 1, "C 오른쪽 단추 → 오른쪽 동영상", "%s %s" % (seen, mw._active_pane))
    chk(not errs, "예외 없음(여기까지)", str(errs))
    mw._set_active_pane(0); mw._view_as_single(); pump(timeout=0.3)

    # ── F 보이는 단추 모두 ──
    from PyQt6.QtCore import QProcess
    from viewer import new_window
    new_window.launch = lambda args: True
    QProcess.startDetached = staticmethod(lambda *a, **k: (False, 0))
    os.startfile = lambda *a, **k: None
    from PyQt6.QtGui import QDesktopServices
    QDesktopServices.openUrl = staticmethod(lambda *a: True)
    QMenu.exec = lambda *a, **k: None; QMenu.popup = lambda *a, **k: None
    import viewer.widgets.region_capture as RC
    RC.RegionCaptureOverlay.grab = lambda self: None
    _P = subprocess.Popen

    class P(_P):
        def __init__(s, a, *k, **kw):
            if "ffmpeg" not in str(a[0] if isinstance(a, (list, tuple)) else a).lower():
                raise OSError("검사에서 막음")
            super().__init__(a, *k, **kw)
    subprocess.Popen = P
    n = 0
    skip = ("녹화", "닫기", "종료", "업데이트")
    for btn in list(mw.findChildren(QAbstractButton)):
        try:
            if not btn.isVisible() or not btn.isEnabled():
                continue
            name = (btn.text() + " " + btn.toolTip().split(chr(10))[0])[:60]
            if any(x in name for x in skip):
                continue
            if not mw._photo_mode:
                mw._set_photo_mode(True)
            if not mw.bookmark_tree.is_edit_mode():
                mw.bookmark_tree.set_edit_mode(True)
            if str(getattr(getattr(mw.main_view, "_doc", None), "path", "")) != str(V):
                mw._photo_open_file(str(V)); opened(mw.main_view, V, 4)
            k = len(errs); n += 1
            btn.click(); pump(timeout=0.05)
            for e in errs[k:]:
                print("  !!", name, "→", e)
        except RuntimeError:
            pass                                            # 앞 단추가 지운 단추
    pump(timeout=0.5)
    chk(n > 30 and not errs, "F 편집 모드 단추 %d개를 눌러도 예외 없음" % n, str(errs[:4]))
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
