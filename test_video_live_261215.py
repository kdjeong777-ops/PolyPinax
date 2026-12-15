# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P3 — 목록 거름·라이브 포토 묶기·움직임 재생·짝 파일 작업 (동영상 보기 SOT §4.1·§4.4·§4.8, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본은 검사가 만든다(그림은 Pillow,
동영상은 ffmpeg.exe — 없으면 명시적 SKIP). 휴지통은 검사 폴더로 돌린다(실제 휴지통을 쓰지 않는다).
A. `group_live` — 모두(짝 동영상 숨김·사진이 라이브)·사진만·동영상만, 대소문자 무시, HEIC 가 JPG 보다 앞
B. 사진 모드 '사진·동영상' — 책갈피창에 짝 .MOV 줄이 없고 그 사진 줄은 LIVE 아이콘
C. 거름 콤보(사진 모드·동영상 켬일 때만 보임) — '동영상만'·'사진만' 으로 바꾸면 바로 목록이 바뀌고 설정 `picture.video_filter` 에 남는다
D. 라이브 사진을 열면 LIVE 단추(동영상 조작 줄은 없음) — 누르면 그 자리에서 짝 동영상, 끝나면 사진으로(재생기 놓음)
E. Shift 를 누르는 동안 움직임, 떼면 멈춤 — 다른 사진이면 LIVE 단추 없음
F. 짝은 늘 함께(사용자 결정) — 이름 바꾸기·폴더로 옮기기·지우기에 숨은 .MOV 도 함께(확인 글에 한 줄)
G. 사진 모드 지우기는 핸들 놓기를 건너뛴다 — 재생 중인 동영상을 지워도 파일 작업 입구(`_file_op_bg`)가 재생기를 놓아 지워진다
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_live_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "라이브 포토", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


# A — 순수 함수(ffmpeg 없어도)
from viewer import video_io
P = Path(r"C:\x")
paths = [P / "IMG_1.HEIC", P / "IMG_1.JPG", P / "img_1.mov", P / "IMG_2.JPG", P / "clip.mp4", P / "sub" / "IMG_1.MOV", P / "a.zip"]
k, live = video_io.group_live(paths, "all")
chk([q.name for q in k] == ["IMG_1.HEIC", "IMG_1.JPG", "IMG_2.JPG", "clip.mp4", "IMG_1.MOV", "a.zip"], "A 모두 — 짝 .mov 만 숨김(다른 폴더 것은 짝 아님)", str([q.name for q in k]))
chk(live == {str(P / "IMG_1.HEIC"): str(P / "img_1.mov")}, "A 짝 = HEIC 가 JPG 보다 앞·대소문자 무시", str(live))
k, live = video_io.group_live(paths, "photo")
chk([q.name for q in k] == ["IMG_1.HEIC", "IMG_1.JPG", "IMG_2.JPG", "a.zip"] and len(live) == 1, "A 사진만 — 동영상 빼고 짝은 라이브", str([q.name for q in k]))
k, live = video_io.group_live(paths, "video")
chk([q.name for q in k] == ["img_1.mov", "clip.mp4", "IMG_1.MOV"] and not live, "A 동영상만 — 짝도 따로, 묶지 않음", str([q.name for q in k]))

FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다) — B 이하")
    print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
asked = []
_orig_q = QMessageBox.question


def _q(*a, **k):
    asked.append(" ".join(str(x) for x in a[1:3]))
    return QMessageBox.StandardButton.Yes


QMessageBox.question = staticmethod(_q)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_live_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_video_live_trash_"))
out = Path(tempfile.mkdtemp(prefix="polypdf_video_live_out_"))
try:
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda p: os.replace(p, str(trash / Path(p).name)))   # 실제 휴지통을 쓰지 않는다
    from PIL import Image
    for nm, col in (("IMG_0001.JPG", (200, 80, 60)), ("IMG_0002.JPG", (60, 160, 90))):
        Image.new("RGB", (320, 240), col).save(tmp / nm)
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def ff(*a):
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error"] + list(a), capture_output=True, creationflags=NOWIN, timeout=120)

    ff("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=1.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-f", "mov", str(tmp / "IMG_0001.MOV"))
    ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp / "clip.mp4"))
    chk((tmp / "IMG_0001.MOV").is_file() and (tmp / "clip.mp4").is_file(), "표본 만듦")

    from PyQt6.QtTest import QTest
    from viewer.app import MainWindow
    from viewer.widgets.icons import file_kind_icon
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for kk in ("video_filter", "video_autoplay", "video_muted"):
        pic.pop(kk, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    bt = mw.bookmark_tree
    bt.load_folder(tmp)
    mw._set_photo_mode(True)

    def names():
        return sorted(Path(str(it.data(0, bt.DATA_FILE))).name for it in bt._iter_file_nodes() if it.data(0, bt.DATA_FILE))

    pump(lambda: names() == ["IMG_0001.JPG", "IMG_0002.JPG", "clip.mp4"], 8)
    # B
    chk(names() == ["IMG_0001.JPG", "IMG_0002.JPG", "clip.mp4"], "B 사진·동영상 — 짝 .MOV 줄 없음", str(names()))
    node = next((it for it in bt._iter_file_nodes() if str(it.data(0, bt.DATA_FILE)).endswith("IMG_0001.JPG")), None)
    chk(node is not None and node.icon(0).cacheKey() == file_kind_icon("LIVE").cacheKey(), "B 라이브 사진 줄은 LIVE 아이콘")
    # C
    c = bt._vfilter_combo
    chk(c.isVisible(), "C 거름 콤보가 사진 모드에서 보인다")
    c.setCurrentIndex(c.findData("video")); pump(timeout=0.3)
    chk(names() == ["IMG_0001.MOV", "clip.mp4"] and pic.get("video_filter") == "video", "C 동영상만 → 바로 목록·설정에 남음", str(names()))
    c.setCurrentIndex(c.findData("photo")); pump(timeout=0.3)
    chk(names() == ["IMG_0001.JPG", "IMG_0002.JPG"], "C 사진만", str(names()))
    c.setCurrentIndex(c.findData("all")); pump(timeout=0.3)
    mw._set_photo_mode(False); pump(timeout=0.3)
    chk(not c.isVisible(), "C PDF 모드에서는 거름 콤보 숨김")
    mw._set_photo_mode(True)
    pump(lambda: names() == ["IMG_0001.JPG", "IMG_0002.JPG", "clip.mp4"], 8)
    mv = mw.main_view

    def open_(p):
        mw._photo_open_file(str(p))
        pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(p))
        pump(timeout=0.3)

    # D
    open_(tmp / "IMG_0001.JPG")
    pb = mv.__dict__.get("_polyvid")
    chk(pb is not None and pb.btn_live.isVisible() and not pb.bar.isVisible(), "D 라이브 사진 → LIVE 단추(조작 줄 없음)")
    QTest.mouseClick(pb.btn_live, Qt.MouseButton.LeftButton)
    pump(lambda: pb.surface.isVisible(), 6)
    r = mv.view.mapFromScene(mv._page_item.sceneBoundingRect()).boundingRect()
    chk(pb.live_for and pb.surface.isVisible() and abs(pb.surface.geometry().width() - r.width()) <= 3,
        "D 누르면 그 자리에서 짝 동영상")
    pump(lambda: pb.player is None, 6)
    chk(pb.player is None and not pb.surface.isVisible() and pb.btn_live.isVisible(), "D 끝나면 사진으로(재생기 놓음·LIVE 단추 그대로)")
    # E
    mv.view.setFocus()
    QTest.keyPress(mv.view, Qt.Key.Key_Shift)
    pump(lambda: pb.playing(), 4)
    chk(pb.playing() and bool(pb.live_for), "E Shift 누르는 동안 움직임")
    QTest.keyRelease(mv.view, Qt.Key.Key_Shift)
    pump(lambda: pb.player is None, 2)
    chk(pb.player is None, "E 떼면 멈춤")
    open_(tmp / "IMG_0002.JPG")
    chk(not pb.btn_live.isVisible(), "E 라이브가 아닌 사진은 LIVE 단추 없음")
    # F — 이름 바꾸기(책갈피창 이름 변경 길과 같은 짝 따라가기)
    bt._live_follow([(str(tmp / "IMG_0001.JPG"), str(tmp / "여행.JPG"))], rename=True)
    os.rename(tmp / "IMG_0001.JPG", tmp / "여행.JPG")
    chk((tmp / "여행.MOV").is_file() and not (tmp / "IMG_0001.MOV").exists(), "F 이름 바꾸면 짝 .MOV 도 같은 이름")
    bt.load_folder(tmp); pump(lambda: "여행.JPG" in names(), 8)
    chk(bt.live_partner_of(str(tmp / "여행.JPG")).endswith("여행.MOV"), "F 바꾼 이름도 라이브로 묶임")
    # 폴더로 옮기기
    res = mw._photo_transfer([str(tmp / "여행.JPG")], str(out), True)
    pump(timeout=0.5)
    chk((out / "여행.JPG").is_file() and (out / "여행.MOV").is_file() and not (tmp / "여행.MOV").exists(),
        "F 폴더로 옮기면 짝 .MOV 도 함께", str(sorted(os.listdir(out))))
    # 지우기 — 되돌려 놓고
    shutil.move(str(out / "여행.JPG"), str(tmp / "여행.JPG")); shutil.move(str(out / "여행.MOV"), str(tmp / "여행.MOV"))
    bt.load_folder(tmp); pump(lambda: "여행.JPG" in names(), 8)
    bt.set_edit_mode(True); pump(timeout=0.2)
    asked.clear()
    mw._photo_delete([str(tmp / "여행.JPG")], permanent=False); pump(timeout=0.8)
    chk(not (tmp / "여행.JPG").exists() and not (tmp / "여행.MOV").exists() and (trash / "여행.MOV").is_file(),
        "F 지우면 짝 .MOV 도 함께(휴지통)", str(sorted(os.listdir(tmp))))
    chk(any("라이브 포토 동영상 1개도 함께" in a for a in asked), "F 확인 글에 짝 한 줄", str(asked))
    # G — 재생 중인 동영상 지우기(사진 모드 지우기는 핸들 놓기를 건너뛴다)
    open_(tmp / "clip.mp4")
    pb.play(); pump(lambda: pb.playing(), 5)
    mw._photo_delete([str(tmp / "clip.mp4")], permanent=False); pump(timeout=0.8)
    chk(not (tmp / "clip.mp4").exists(), "G 재생 중인 동영상도 지워진다(파일 작업 입구가 재생기를 놓음)", str(sorted(os.listdir(tmp))))
    bt.set_edit_mode(False)
    mw._set_photo_mode(False)
    mw.close()
finally:
    QMessageBox.question = _orig_q
    for d in (tmp, trash, out):
        shutil.rmtree(d, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
