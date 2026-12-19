# -*- coding: utf-8 -*-
"""링크 사진·동영상 전체 화면 겹 — 클라우드 전용 파일 (발표 SOT §6.10, 261211-106 · 동영상 보기 SOT §4.7 한 길).

까닭(실측): 겹이 클라우드 전용 동영상을 Qt 재생기에 주면 재생기 스레드가 받는 동안 겹을 닫을 때 메인이 기다렸다
(6초 늦게 열리는 파일 흉내 — 닫기 4.9초 정지). 클라우드 전용은 흉내 낸다 — `photo_io.cloud_only` 바꿔치기 +
늦게 열리는 읽기(`video_fetch.open`). 실제 MainWindow·실제 `_launch_hyperlink`(오프스크린, 실제 설정 폴더를 쓰지 않는다).
A. 본문에서 동영상 링크 → '내려받을까요?' → [닫기] 면 겹 없음
B. 본문에서 사진 링크(클라우드 전용) → '파일' 로 묻고 [닫기] 면 겹 없음
C. [내려받기] → 받은 뒤 겹이 재생(받는 동안 메인 최장 정지 < 1초)
D. 발표 중 링크실행 → 묻지 않고 겹의 그 칸은 안내 글(재생기·그림 없음), → 로 넘긴 로컬 동영상은 재생
E. 겹을 바로 만들어도(`show_items`) 클라우드 전용은 재생기를 만들지 않음
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_media_cloud_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "링크 겹 클라우드", echo=False, watch_ms=8000)   # 검사 작성 SOT §14.7.2 의 6 · 겹은 앱 모달 — 소리 장치를 기다렸다 재생하기(261211-188) 전에 닫지 않게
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


from viewer import video_io, photo_io
try:
    from viewer import video_fetch as VF
except ImportError:
    VF = None
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_media_cloud_"))
real_cloud = photo_io.cloud_only
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur=4):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=%g" % dur,
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p

    import fitz
    from PIL import Image
    V1 = make("구름1.mp4")
    V2 = make("구름2.mp4")
    LOC = make("로컬.mp4")
    IMG = tmp / "구름 사진.jpg"
    Image.new("RGB", (640, 480), (30, 150, 90)).save(IMG, "JPEG")
    PDF = tmp / "a.pdf"
    d = fitz.open()
    for i in range(3):
        d.new_page(width=842, height=595).insert_text((72, 300), "P%d" % (i + 1))
    d.save(str(PDF)); d.close()
    chk(all(p.is_file() for p in (V1, V2, LOC, IMG, PDF)), "표본 만듦")

    cloud = {(os.stat(p).st_ino, os.stat(p).st_dev) for p in (V1, V2, IMG)}
    photo_io.cloud_only = lambda st: (st.st_ino, st.st_dev) in cloud     # 클라우드 전용 속성 흉내
    real_open = open

    class SlowFile:
        """iCloud 의 첫 읽기 — 다 받을 때까지 막힌다."""
        def __init__(self, p):
            self.f = real_open(p, "rb")
            self.first = True

        def read(self, n=-1):
            if self.first:
                self.first = False
                time.sleep(1.5)
            return self.f.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()
    if VF is not None:
        VF.open = lambda p, mode="rb", buffering=-1: SlowFile(p)
        VF.on_disk = lambda p: 0

    from viewer.app import MainWindow
    from PyQt6.QtWidgets import QMessageBox, QDialog
    from viewer.widgets.media_overlay import MediaOverlay
    import viewer.modal_util as MU
    real_run = MU.run_modal
    log = {"answer": "닫기"}
    asks = []

    def fake_run(dlg):
        if isinstance(dlg, QMessageBox):
            asks.append((dlg.objectName(), dlg.windowTitle(), dlg.text()))
            for b in dlg.buttons():
                if b.text() == log["answer"]:
                    b.click()
                    break
            return 0
        return QDialog.DialogCode.Rejected
    MU.run_modal = fake_run

    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.3)
    mw.open_folder(str(tmp)); pump(timeout=0.8)
    mw._on_bookmark_activated(str(PDF), 0)
    from test_fixtures import wait_main_open
    wait_main_open(mw); pump(timeout=0.3)

    def overlays():
        out = []
        for w in app.topLevelWidgets():
            try:
                if isinstance(w, MediaOverlay) and w.isVisible():
                    out.append(w)
            except RuntimeError:
                pass
        return out

    def close_all():
        for w in overlays():
            w.close()
        pump(timeout=0.3)

    def link(p):
        return {"kind": "file", "target": Path(p).name, "name": Path(p).name}

    # A — 동영상 링크
    n = len(asks)
    mw._launch_hyperlink(link(V1)); pump(timeout=0.5)
    chk(len(asks) == n + 1 and asks[-1][0] == "videoFetchAsk", "A 본문 동영상 링크(클라우드 전용) → '내려받을까요?'", str(asks[-1:]))
    chk(not overlays(), "A [닫기] → 겹을 열지 않음")
    close_all()

    # B — 사진 링크
    n = len(asks)
    mw._launch_hyperlink(link(IMG)); pump(timeout=0.5)
    chk(len(asks) == n + 1 and "파일" in asks[-1][1], "B 본문 사진 링크(클라우드 전용) → '파일' 로 묻기", str(asks[-1:]))
    chk(not overlays(), "B [닫기] → 겹을 열지 않음(메인에서 그림을 읽지 않음)")
    close_all()

    # C — 내려받기 → 재생
    beat = {"last": time.perf_counter(), "worst": 0.0}

    def tick():
        now = time.perf_counter()
        beat["worst"] = max(beat["worst"], now - beat["last"])
        beat["last"] = now
    hb = QTimer(); hb.timeout.connect(tick); hb.start(20)
    log["answer"] = "내려받기"
    beat["last"] = time.perf_counter(); beat["worst"] = 0.0
    t0 = time.perf_counter()
    mw._launch_hyperlink(link(V1))
    took = time.perf_counter() - t0
    worst = beat["worst"]
    hb.stop()
    ovs = overlays()
    ov = ovs[0] if ovs else None
    pump(lambda: ov is not None and ov._player is not None and ov._player.position() > 200, 6)
    chk(ov is not None and ov._player is not None and ov._player.position() > 200, "C [내려받기] → 받은 뒤 겹이 재생")
    chk(took >= 1.2 and worst < 1.0, "C 받기를 기다렸고(늦게 열리는 읽기) 그동안 메인 최장 정지 < 1초", "%.2fs · 최장 %.2fs" % (took, worst))
    close_all()

    # D — 발표 중 링크실행
    log["answer"] = "닫기"
    mw._open_presentation(); pump(timeout=0.6)
    pres = getattr(mw, "_present", None)
    chk(pres is not None, "D 발표 창 열림")
    n = len(asks)
    mw._show_media_overlay([{"type": "video", "path": str(V2), "name": V2.name},
                            {"type": "video", "path": str(LOC), "name": LOC.name}], 0)
    pump(timeout=0.5)
    ovs = overlays()
    ov = ovs[0] if ovs else None
    chk(len(asks) == n, "D 발표 중에는 묻지 않음")
    chk(ov is not None and ov._player is None and "클라우드" in ov._img.text(), "D 겹의 그 칸은 안내 글·재생기 없음",
        "player=%s text=%r" % (getattr(ov, "_player", "?"), ov._img.text() if ov else ""))
    if ov is not None:
        ov._advance(); pump(lambda: ov._player is not None, 3)
        chk(ov._player is not None, "D → 로 넘긴 로컬 동영상은 재생")
    close_all()
    if pres is not None:
        pres.close(); pump(lambda: getattr(mw, "_present", None) is None, 3)

    # E — 겹을 바로
    ov = MediaOverlay(mw)
    ov.show_items([{"type": "video", "path": str(V2), "name": V2.name}, {"type": "image", "path": str(IMG), "name": IMG.name}])
    pump(timeout=0.3)
    chk(ov._player is None, "E show_items — 클라우드 전용 동영상은 재생기를 만들지 않음")
    ov._advance(); pump(timeout=0.2)
    chk(getattr(ov, "_cur_pixmap", None) is None and "클라우드" in ov._img.text(), "E 클라우드 전용 사진은 그림을 읽지 않고 안내 글")
    close_all()

    MU.run_modal = real_run
    mw.close()
finally:
    photo_io.cloud_only = real_cloud
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
