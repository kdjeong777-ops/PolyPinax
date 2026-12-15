# -*- coding: utf-8 -*-
"""동영상 회전 — 썸네일 가로세로·본문 맞춤·재생 면 다시 그리기·보기 회전 (동영상 보기 SOT §4.4, 261211-104).

손 확인 결함: 회전 메타(displaymatrix)가 든 아이폰 동영상을 재생하면 위가 검고 아래 띠에만 영상(실제 화면). 까닭 — Qt 의 `QGraphicsVideoItem`
은 회전 메타 동영상의 그릴 범위(boundingRect)를 회전 전 가로 띠로 잡아, 보기가 바뀐 범위만 다시 그리면(기본) 그 띠만 새 프레임이 된다.
그리고 방향이 틀리게 적힌 동영상(휴대폰을 아래로 향해 찍음)을 바로잡을 '보기 회전' 이 동영상에는 막혀 있었다.

표본은 검사가 만든다(320×180 가로로 담은 그림 + displaymatrix 0·90·180·270). ffmpeg.exe 가 없으면 명시적 SKIP.
A. 회전 넷 — probe 보이는 가로세로 · 포스터 가로세로 · 본문 쪽 가로세로가 메타대로
B. 재생 면(본문·발표 창·전체 화면 겹·구간 창) — 회전 메타 동영상에서 Qt 그릴 범위가 면보다 작아도 면 전체를 다시 그림
C. 실제 Ctrl+] 로 동영상 보기 회전 → 본문 쪽·목록 썸네일 가로세로가 바뀜, 다시 열어도 기억, Ctrl+[ 로 되돌림
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QGraphicsView
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_rot_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 회전", echo=False)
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

FULL = QGraphicsView.ViewportUpdateMode.FullViewportUpdate
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_rot_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0
    base = tmp / "_base.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=4",
                    "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(base)], capture_output=True, creationflags=NOWIN, timeout=120)
    S = {}
    for r in (0, 90, 180, 270):
        p = tmp / ("r%03d.mov" % r)
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-display_rotation", str(r), "-i", str(base), "-c", "copy", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=60)
        S[r] = p
    base.unlink()
    chk(all(p.is_file() for p in S.values()), "표본 넷 만듦")

    # A — probe·포스터
    from PIL import Image
    from io import BytesIO
    for r, p in S.items():
        vi = video_io.probe(p)
        tall = r in (90, 270)
        with Image.open(BytesIO(video_io.poster(p, box=256))) as im:
            pw, ph = im.size
        chk((vi.height > vi.width) == tall and (ph > pw) == tall, "A %d° probe·포스터 가로세로가 메타대로" % r, "%dx%d poster %dx%d" % (vi.width, vi.height, pw, ph))

    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "video_subs"):
        pic.pop(k, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.open_folder(tmp)                              # 앱의 폴더 열기 한 길 — 보기 회전 사이드카가 그 폴더에
    pump(timeout=1.0)
    mv = mw.main_view

    def open_(p):
        mw._photo_open_file(str(p))
        pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(p))
        pump(timeout=0.3)

    def page_tall():
        r = mv._page_item.sceneBoundingRect()
        return r.height() > r.width()

    for r, p in S.items():
        open_(p)
        chk(page_tall() == (r in (90, 270)), "A %d° 본문 쪽 가로세로가 메타대로" % r)

    # B — 재생 면 다시 그리기
    open_(S[90])
    pb = mv.__dict__.get("_polyvid")
    pb.play(); pump(lambda: pb.playing() and pb.player.position() > 300, 6); pb.pause(); pump(timeout=0.3)
    br = pb.item.boundingRect()
    sz = pb.surface.viewport().size()
    print("  (참고) 90° Qt 그릴 범위 %.0fx%.0f · 면 %dx%d" % (br.width(), br.height(), sz.width(), sz.height()))
    chk(pb.surface.viewportUpdateMode() == FULL, "B 본문 재생 면은 면 전체를 다시 그림(Qt 그릴 범위 %.0f×%.0f < 면 %d×%d)" % (br.width(), br.height(), sz.width(), sz.height()))
    pb.release()
    from viewer.widgets.media_overlay import MediaOverlay
    ov = MediaOverlay(mw)
    gv = getattr(ov, "_gview", None)
    chk(gv is not None and gv.viewportUpdateMode() == FULL, "B 전체 화면 겹도 면 전체를 다시 그림")
    try:
        ov.close(); ov.deleteLater()
    except RuntimeError:
        pass
    mv.view.setFocus(); QTest.keyClick(mv.view, Qt.Key.Key_F5)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    chk(pp is not None and pp.surface.viewportUpdateMode() == FULL, "B 발표 창 재생 면도 면 전체를 다시 그림")
    if pres is not None:
        pres.close(); pump(lambda: getattr(mw, "_present", None) is None, 3)
    import viewer.modal_util as MU
    from viewer import video_edit as VE
    real_run = MU.run_modal
    seen = {}

    def fake_run(dlg):
        v = getattr(dlg, "view", None)
        seen["mode"] = v.viewportUpdateMode() if v is not None else None
        return 0
    MU.run_modal = fake_run
    open_(S[90])
    VE.ui_cut(mw, str(S[90]))
    MU.run_modal = real_run
    chk(seen.get("mode") == FULL, "B 구간 창 미리보기도 면 전체를 다시 그림")

    # C — 실제 키로 동영상 보기 회전
    open_(S[0])
    chk(not page_tall(), "C 가로 동영상 — 쪽이 가로")
    strip = mw._photo_strip_widget(create=False)

    def thumb_tall(p):
        """목록 썸네일 칸의 그림 부분(칸 바탕과 다른 픽셀의 둘레)이 세로인가 — None 이면 아직 없음."""
        it = strip._items.get(str(p)) if strip is not None else None
        if it is None or str(p) not in strip._iconed:
            return None
        im = it.icon().pixmap(strip.iconSize()).toImage()
        bg = im.pixel(0, 0)
        xs, ys = [], []
        for y in range(0, im.height(), 2):
            for x in range(0, im.width(), 2):
                if im.pixel(x, y) != bg:
                    xs.append(x); ys.append(y)
        if not xs:
            return None
        return (max(ys) - min(ys)) > (max(xs) - min(xs))

    if strip is not None:
        strip.scrollToItem(strip._items[str(S[0])]); strip._restart_from_visible()
        pump(lambda: thumb_tall(S[0]) is not None, 6)
    t0 = thumb_tall(S[0])
    chk(t0 is False, "C 목록 썸네일 — 가로", str(t0))
    mw.activateWindow(); mv.view.setFocus()
    pump(timeout=0.3)
    QTest.keyClick(mw, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.ControlModifier)
    pump(lambda: page_tall(), 4)
    chk(page_tall() and getattr(mv._doc, "rotation", 0) == 90, "C Ctrl+] → 보기 회전 90°, 쪽이 세로", str(getattr(mv._doc, "rotation", None)))
    pump(lambda: thumb_tall(S[0]) is True, 6)
    chk(thumb_tall(S[0]) is True, "C 목록 썸네일도 세로로 바뀜")
    open_(S[180]); open_(S[0])
    chk(page_tall(), "C 다시 열어도 보기 회전 기억")
    from viewer.photo_doc import _view_rotation
    chk(_view_rotation(str(S[0])) == 90, "C 사이드카에 남음(동영상 파일은 그대로)")
    mv.view.setFocus()
    QTest.keyClick(mw, Qt.Key.Key_BracketLeft, Qt.KeyboardModifier.ControlModifier)
    pump(lambda: not page_tall(), 4)
    chk(not page_tall(), "C Ctrl+[ 로 되돌림")
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
