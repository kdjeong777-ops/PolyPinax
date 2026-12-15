# -*- coding: utf-8 -*-
"""동영상 응답성 점검 결함 (동영상 보기 SOT §4.6·§6.1·§6.2, 261211-112 — 전체 SOT 점검 V1·V4·V5·V6).

느린 드라이브·멈춘 ffmpeg 흉내: `video_io.probe` 를 1.5초 늦게. 실제 MainWindow·실제 열기 길(`_on_bookmark_activated` → `_load_main`).
A. 본문에서 처음 보는 동영상을 열 때 메인 최장 정지 < 1초(배경에서 정보를 먼저 읽고 연다)·열린 뒤 정보 그대로
B. 구간 창 — 메인에서 길이를 읽지 않는다(정지 < 1초), 끝 칸은 창 재생기 길이로 채워짐
C. 슬라이드쇼 앞뒤 동영상 정보 미리 읽기
D. 클라우드 전용 자막 파일은 읽지 않는다(V4)
E. 메인에서 캐시 키를 만들 때 폴더를 훑지 않는다(V5)
F. 받은 파일 표 상한(V6)
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_resp_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 응답성", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


class Beat:
    def __init__(self):
        self.t = QTimer(); self.t.timeout.connect(self._tick)
        self.last = time.perf_counter(); self.worst = 0.0

    def _tick(self):
        now = time.perf_counter()
        self.worst = max(self.worst, now - self.last)
        self.last = now

    def start(self):
        self.last = time.perf_counter(); self.worst = 0.0; self.t.start(20)

    def stop(self):
        self.t.stop(); return self.worst


from viewer import video_io, photo_io
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)
SLOW = 1.5
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_resp_"))
real_probe = video_io.probe
real_cloud = photo_io.cloud_only
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur=4):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(p)], capture_output=True, creationflags=NOWIN, timeout=120)
        return p
    V1, V2, V3, V4 = make("가.mp4"), make("나.mp4", 6), make("다.mp4"), make("라.mp4")
    chk(all(p.is_file() for p in (V1, V2, V3, V4)), "표본 만듦")

    def slow_probe(path, allow_download=False):
        time.sleep(SLOW)
        return real_probe(path, allow_download=allow_download)
    video_io.probe = slow_probe

    from viewer.app import MainWindow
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

    # A — 본문 열기
    b = Beat(); b.start()
    mw._on_bookmark_activated(str(V1), 0)
    from test_fixtures import wait_main_open           # 검사 작성 SOT §14.7.2 의 28 — 배경 열기를 기다린다
    wait_main_open(mw)
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V1), 8)
    worst = b.stop()
    doc = getattr(mv, "_doc", None)
    chk(str(getattr(doc, "path", "")) == str(V1), "A 동영상이 열림")
    chk(worst < 1.0, "A 처음 보는 동영상을 열 때 메인 최장 정지 < 1초(느린 정보 읽기 %.1f초)" % SLOW, "%.2f초" % worst)
    chk(getattr(getattr(doc, "info", None), "duration_s", 0) > 3, "A 열린 뒤 정보(길이) 그대로", str(getattr(doc, "info", None)))

    # B — 구간 창
    from viewer import video_edit as VE
    import viewer.modal_util as MU
    real_run = MU.run_modal
    got = {}

    def fake_run(dlg):
        from PyQt6.QtWidgets import QDialog, QMessageBox
        if isinstance(dlg, QMessageBox):
            return 0
        got["opened"] = time.perf_counter()
        pump(lambda: dlg.player is not None and dlg.player.duration() > 0, 5)
        pump(timeout=0.2)
        got["b"] = dlg.ed_b.value()
        return QDialog.DialogCode.Rejected
    MU.run_modal = fake_run
    t0 = time.perf_counter()
    VE.ui_cut(mw, str(V2))
    MU.run_modal = real_run
    took = got.get("opened", time.perf_counter()) - t0
    chk(took < 1.0, "B 구간 창 — 메인에서 길이를 읽지 않음(창까지 < 1초)", "%.2f초" % took)
    chk(abs(got.get("b", 0) - 6.0) < 0.3, "B 끝 칸은 창 재생기 길이로 채워짐", str(got.get("b")))

    # C — 슬라이드쇼 앞뒤 미리 읽기
    from viewer import video_doc
    from viewer.video_player import PresentPlayback

    class P:
        _sibling_list = staticmethod(lambda: [str(V1), str(V2), str(V3), str(V4)])
    pp = PresentPlayback.__new__(PresentPlayback)
    pp.pres = P()
    ok = hasattr(PresentPlayback, "_prefetch")
    if ok:
        pp._prefetch(str(V2))
        pump(lambda: video_doc.info_ready(V3) and video_doc.info_ready(V4), 6)
    chk(ok and video_doc.info_cached(V3) is not None and video_doc.info_cached(V4) is not None, "C 슬라이드쇼 앞뒤 동영상 정보를 배경에서 미리")

    # D — 클라우드 전용 자막
    S = tmp / "가.srt"
    S.write_text("1\n00:00:00,000 --> 00:00:03,000\n자막\n", encoding="utf-8")
    st = os.stat(S)
    photo_io.cloud_only = lambda s: (s.st_ino, s.st_dev) == (st.st_ino, st.st_dev)
    reads = []
    real_read = video_io.read_subs
    video_io.read_subs = lambda f: (reads.append(str(f)), real_read(f))[1]
    from viewer import video_subs
    files = video_subs.load_files(V1)
    video_io.read_subs = real_read
    photo_io.cloud_only = real_cloud
    chk(files == [] and not reads, "D 클라우드 전용 자막 파일은 읽지 않음", "%s %s" % (files, reads))

    # E — 메인 캐시 키
    from viewer.widgets import photo_strip
    sub = tmp / "새 폴더"; sub.mkdir()
    shutil.copy(V3, sub / "마.mp4")
    (sub / "마.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nx\n", encoding="utf-8")
    calls = []
    real_scandir = os.scandir
    os.scandir = lambda p=".": (calls.append(str(p)), real_scandir(p))[1]
    try:
        photo_strip.cache_key(str(sub / "마.mp4"))
    finally:
        os.scandir = real_scandir
    chk(not [c for c in calls if os.path.normcase(c) == os.path.normcase(str(sub))], "E 메인에서 캐시 키를 만들 때 폴더를 훑지 않음", str(calls))

    # F — 받은 파일 표 상한
    for i in range(700):
        f = tmp / ("f%d.bin" % i)
        f.write_bytes(b"x")
        video_io.mark_fetched(f)
    keep = getattr(video_io, "FETCHED_KEEP", None)
    chk(keep is not None and len(video_io._FETCHED) <= keep, "F 받은 파일 표 상한", "%d · %s" % (len(video_io._FETCHED), keep))

    mw._set_photo_mode(False)
    mw.close()
finally:
    video_io.probe = real_probe
    photo_io.cloud_only = real_cloud
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
