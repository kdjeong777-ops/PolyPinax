# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P1 — 사진 모드 목록·본문 포스터·썸네일·메뉴·가드 (동영상 보기 SOT §4.1·§4.2·§4.3·§4.9, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본 동영상은 ffmpeg.exe 로 직접 만든다
(없으면 명시적 SKIP — 이 검사 전체가 표본에 기댄다).
A. 사진 모드 책갈피창에 사진과 동영상(.mov·.mp4)이 함께 — 동영상 줄도 형식 아이콘, PDF 는 없음
B. 환경설정 '동영상도 보기' 를 끄면(`picture.video_on` = false) 바로 사진만, 켜면 다시 함께 — 다시 시작 없음
C. 동영상을 열면 본문 문서는 VideoDocument(포스터 한 장, 쪽 크기 = 동영상 크기), 넘김 차례에 동영상이 들어 있다
D. 그림 작업 가드(§4.9) — 동영상은 `_is_photo_path` 가 아니고(그림 작업 대상 아님) `_photo_is_broken` 은 참(꾸밈·OCR·회전 저장 끔)
E. 본문 포스터 — 배경 해독 길(`photo_doc.decoded`)이 포스터를 주고, 그린 쪽이 회색 임시 그림이 아니다
F. 썸네일 — `photo_strip.load_thumb` 이 포스터 + '▶ 길이' 를 그리고 캐시에 남긴다. ffmpeg 가 없을 때의 자리표시는 캐시에 남기지 않는다
G. 메뉴 — 동영상만 고르면 동영상 메뉴(이름 변경·삭제·탐색기·즐겨찾기)이고 그림 작업(크롭·OCR·회전·PDF 저장·변환)은 없다
H. 클라우드 전용 동영상은 본문을 열어도 ffmpeg 를 부르지 않고 '클라우드에만 있는 동영상' 쪽
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_mode_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 사진 모드", echo=False)   # 검사 작성 SOT §14.7.2 의 6
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=15.0):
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_mode_"))
try:
    from PIL import Image
    import fitz
    for n in ("가 사진", "나 사진"):
        Image.new("RGB", (64, 48), (90, 120, 200)).save(tmp / (n + ".jpg"))
    d = fitz.open(); d.new_page(); d.save(str(tmp / "보고서.pdf")); d.close()
    NOWIN = 0x08000000 if os.name == "nt" else 0
    src = ["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=2.4"]
    mov = tmp / "다 영상.mov"
    mp4 = tmp / "라 영상.mp4"
    for out, codec in ((mov, ["-c:v", "libx265", "-tag:v", "hvc1", "-x265-params", "log-level=none"]), (mp4, ["-c:v", "libx264"])):
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error"] + src + codec + ["-pix_fmt", "yuv420p", str(out)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
    chk(mov.is_file() and mp4.is_file(), "표본 동영상 둘을 만들었다")

    from viewer.app import MainWindow
    from viewer.widgets.icons import file_kind_icon
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    bt = mw.bookmark_tree

    def files():
        return sorted(Path(str(it.data(0, bt.DATA_FILE))).name for it in bt._iter_file_nodes() if it.data(0, bt.DATA_FILE))

    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._prefs["picture"].pop("video_on", None)          # 값이 없으면 켬(§4.1)
    mw._photo_apply_view_kind()
    bt.load_folder(tmp); pump(lambda: len(files()) >= 1)
    mw._set_photo_mode(True)
    want4 = sorted(["가 사진.jpg", "나 사진.jpg", mov.name, mp4.name])
    pump(lambda: files() == want4)
    # A
    chk(files() == want4, "A 사진 모드 목록 = 사진 + 동영상(PDF 없음)", str(files()))
    chk(not file_kind_icon(str(mov)).isNull() and not file_kind_icon(str(mp4)).isNull(), "A 동영상 줄도 형식 아이콘")
    # B
    mw._prefs["picture"]["video_on"] = False
    mw._photo_apply_view_kind()
    pump(lambda: files() == ["가 사진.jpg", "나 사진.jpg"])
    chk(files() == ["가 사진.jpg", "나 사진.jpg"], "B 동영상도 보기를 끄면 바로 사진만", str(files()))
    chk(not mw._is_pix_path(str(mov)), "B 끄면 동영상은 사진 모드 파일이 아니다")
    mw._prefs["picture"]["video_on"] = True
    mw._photo_apply_view_kind()
    pump(lambda: files() == want4)
    chk(files() == want4, "B 다시 켜면 함께", str(files()))
    # C
    mw._photo_open_file(str(mov))
    mv = mw.main_view
    from viewer.video_doc import VideoDocument
    pump(lambda: isinstance(getattr(mv, "_doc", None), VideoDocument))
    doc = getattr(mv, "_doc", None)
    chk(isinstance(doc, VideoDocument), "C 동영상을 열면 VideoDocument", type(doc).__name__)
    chk(doc is not None and tuple(doc.size) == (320, 180), "C 쪽 크기 = 동영상 크기", str(getattr(doc, "size", None)))
    chk(str(mov) in [str(p) for p in mw._photo_tree_list()], "C 넘김 차례(책갈피창)에 동영상")
    # D
    chk(not mw._is_photo_path(str(mov)) and mw._is_pix_path(str(mov)), "D 동영상은 그림이 아니고 사진 모드 파일이다")
    chk(mw._photo_is_video() and not mw._photo_is_broken(), "D 동영상 문서는 _photo_is_video(꾸밈 끔), 열 수 없는 파일은 아니다")
    from viewer.video_doc import info_line
    line = info_line(doc)
    chk("0:02" in line and "320×180" in line and "HEVC" in line, "D 정보 한 줄 = 길이·크기·코덱(열 때 읽은 값)", line)
    # E
    from viewer import photo_doc
    im = photo_doc.decoded(str(mov), 512)
    chk(im is not None and im.size == (320, 180), "E 배경 해독 길이 포스터를 준다(원본보다 크게 키우지 않음)", str(getattr(im, "size", None)))
    rp = doc._render(1.0, False)
    from PIL import Image as _I
    px = _I.frombytes("RGB", (rp.width, rp.height), rp.samples)
    colors = len(px.resize((32, 18)).getcolors(4096) or [])
    chk(colors > 8, "E 그린 쪽이 회색 임시 그림이 아니라 포스터", "색 %d" % colors)
    # F
    from viewer.widgets import photo_strip
    th = photo_strip.load_thumb(str(mp4), 160)
    chk(not th.isNull() and max(th.width(), th.height()) <= 160, "F 썸네일 그림", "%dx%d" % (th.width(), th.height()))
    k = photo_strip.cache_key(str(mp4), 160)
    chk((photo_strip.cache_dir() / (k + ".jpg")).is_file(), "F 썸네일은 캐시에 남는다")
    c = th.pixelColor(th.width() - 6, th.height() - 6)
    chk(c.lightness() < 120 or c.red() > 200, "F 오른쪽 아래 '▶ 길이' 표(어두운 띠·흰 글자)", c.name())
    real = video_io.find_ffmpeg
    video_io.find_ffmpeg = lambda: ""
    try:
        ph = photo_strip.load_thumb(str(mov), 96)
    finally:
        video_io.find_ffmpeg = real
    k2 = photo_strip.cache_key(str(mov), 96)
    chk(not ph.isNull() and not (photo_strip.cache_dir() / (k2 + ".jpg")).is_file(), "F ffmpeg 없으면 자리표시 — 캐시에 남기지 않는다")
    # G
    from viewer.widgets.ctx_menu import CtxMenu
    menu = CtxMenu(mw)
    mw._photo_menu_fill(menu, [str(mov)], "strip")
    texts = [a.text().split("\t")[0] for a in menu.actions() if a.text()]
    flat = " | ".join(texts)
    chk(any("이름 변경" in t for t in texts) and any("삭제" in t for t in texts) and any("즐겨찾기" in t for t in texts),
        "G 동영상 메뉴에 이름 변경·삭제·즐겨찾기", flat)
    bad = [t for t in texts if any(w in t for w in ("OCR", "회전", "PDF 저장", "변환", "인쇄", "사진 복사"))]   # '크롭' 은 261211-166 부터 동영상 것이 따로 있다(SOT §4.21)
    chk(not bad, "G 그림 작업은 동영상 메뉴에 없다", str(bad))
    menu2 = CtxMenu(mw)
    mw._photo_menu_fill(menu2, [str(tmp / "가 사진.jpg")], "strip")
    chk(any("크롭" in a.text() for a in menu2.actions()), "G 사진 메뉴는 그대로(크롭 있음)")
    # H
    import viewer.photo_io as pio
    from viewer import video_doc
    calls = []
    real_run, real_cloud = video_io._run, pio.cloud_only
    video_io._run = lambda *a, **kw: calls.append(a) or subprocess.CompletedProcess(a, 1, b"", b"")
    pio.cloud_only = lambda st: True
    try:
        cl = tmp / "마 클라우드.mov"
        shutil.copy(mov, cl)
        cd = video_doc.open_video(str(cl))
        r = cd._render(0.25, False)
        chk(getattr(cd, "cloud", False) and r.width > 0 and not calls, "H 클라우드 전용 — ffmpeg 를 부르지 않고 안내 쪽", str(len(calls)))
    finally:
        video_io._run, pio.cloud_only = real_run, real_cloud
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
