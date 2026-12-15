# -*- coding: utf-8 -*-
"""클라우드 전용 동영상 — 재생기에 주지 않고 확인 뒤 배경 내려받기 (동영상 보기 SOT §4.7, 261211-105 사용자 보고 '응답 없음').

까닭(실측 §4.7): Qt 재생기는 setSource 는 곧바로 돌아오지만 자기 스레드에서 파일을 여는 동안 iCloud 가 통째로 받고,
그 사이 재생기를 놓으면(다른 파일로 넘김) 메인이 기다렸다. 클라우드 전용은 흉내 낸다 — `photo_io.cloud_only` 바꿔치기 +
늦게 열리는 읽기(`video_fetch.open` 바꿔치기). 실제 MainWindow·실제 키·실제 단추(오프스크린, 실제 설정 폴더를 쓰지 않는다).
A. 자동 재생 켠 채 클라우드 전용 동영상을 골라도 재생기를 만들지 않는다
B. 실제 Space → '내려받을까요?' → [닫기] 면 재생기 없음
C. [내려받기] → 진행 일(받는 동안 메인 최장 정지 < 1초) → 다시 열어 포스터·정보 → 곧바로 재생, 다시 묻지 않음
D. 받는 중 [취소] → 곧바로 돌아오고 재생기 없음·여전히 클라우드 전용
E. 전체 화면 단추·LIVE 단추(짝 .mov 가 클라우드 전용)·구간 잘라 새 파일·프레임 저장·접촉 시트 → 먼저 묻고, [닫기] 면 아무것도 열지 않음
F. 슬라이드쇼(F5)에서 Space → 안내만, 재생기 없음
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
QCoreApplication.setApplicationName("polypdf_video_cloud_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 클라우드", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_io, photo_io, video_edit as VE
try:
    from viewer import video_fetch as VF
except ImportError:
    VF = None
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)
chk(VF is not None, "내려받기 한 길 viewer.video_fetch 가 있다")

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_cloud_"))
real_cloud = photo_io.cloud_only
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur=4, size="320x240"):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30:duration=%g" % (size, dur),
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p

    from PIL import Image
    C1 = make("가 구름.mov")
    C2 = make("나 구름.mov")
    LOC = make("다 로컬.mov")
    LP = tmp / "라 라이브.jpg"
    Image.new("RGB", (320, 240), (90, 140, 200)).save(LP, "JPEG")
    LM = make("라 라이브.mov", 2)
    chk(all(p.is_file() for p in (C1, C2, LOC, LM)), "표본 만듦")

    cloud = {(os.stat(p).st_ino, os.stat(p).st_dev) for p in (C1, C2, LM)}
    photo_io.cloud_only = lambda st: (st.st_ino, st.st_dev) in cloud     # 클라우드 전용 속성 흉내

    DELAY = [2.5]
    real_open = open

    class SlowFile:
        """iCloud 의 첫 읽기 — 다 받을 때까지 막힌다."""
        def __init__(self, p):
            self.f = real_open(p, "rb")
            self.first = True

        def read(self, n=-1):
            if self.first:
                self.first = False
                time.sleep(DELAY[0])
            return self.f.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()
    if VF is not None:
        VF.open = lambda p, mode="rb", buffering=-1: SlowFile(p)
        VF.on_disk = lambda p: 0

    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QMessageBox, QPushButton, QDialog
    import viewer.modal_util as MU
    real_run = MU.run_modal
    log = {"answer": "닫기"}
    asks, dialogs = [], []

    def fake_run(dlg):
        if isinstance(dlg, QMessageBox):
            asks.append((dlg.objectName(), dlg.text()))
            for b in dlg.buttons():
                if b.text() == log["answer"]:
                    b.click()
                    break
            return 0
        dialogs.append(dlg)
        return QDialog.DialogCode.Rejected
    MU.run_modal = fake_run

    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_filter", "video_subs"):
        pic.pop(k, None)
    pic["video_muted"] = True
    pic["video_autoplay"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    pb = None

    def open_(p):
        global pb
        mw._photo_open_file(str(p))
        pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(p))
        pump(timeout=0.5)
        pb = mv.__dict__.get("_polyvid")

    def fetch_asks():
        return [a for a in asks if a[0] == "videoFetchAsk"]

    # A — 자동 재생이어도 받지 않는다
    open_(C1)
    chk(getattr(mv._doc, "cloud", False), "A 클라우드 전용 안내 쪽(흉내가 걸림)")
    pump(timeout=1.0)
    chk(pb is not None and pb.player is None, "A 자동 재생 켬 — 클라우드 전용은 재생기를 만들지 않음", "player=%s" % (pb.player if pb else None))
    pic["video_autoplay"] = False

    # B — Space → 묻기 → 닫기
    n0 = len(fetch_asks())
    mw.activateWindow(); mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_Space); pump(timeout=0.6)
    chk(len(fetch_asks()) == n0 + 1 and "내려받" in (fetch_asks() or [("", "")])[-1][1], "B Space → '내려받을까요?'", str(asks[-1:]))
    chk(pb.player is None, "B [닫기] → 재생기 없음")

    # C — 내려받기 → 진행 → 다시 열어 재생
    beat = {"last": time.perf_counter(), "worst": 0.0, "on": False}

    def tick():
        now = time.perf_counter()
        if beat["on"]:
            beat["worst"] = max(beat["worst"], now - beat["last"])
        beat["last"] = now
    hb = QTimer(); hb.timeout.connect(tick); hb.start(20)
    log["answer"] = "내려받기"
    beat["on"] = True; beat["last"] = time.perf_counter()
    t0 = time.perf_counter()
    mv.view.setFocus(); QTest.keyClick(mv.view, Qt.Key.Key_Space)
    pump(lambda: pb is not None and mv.__dict__["_polyvid"].playing(), 15)
    took = time.perf_counter() - t0
    beat["on"] = False
    pb = mv.__dict__.get("_polyvid")
    chk(pb.playing(), "C [내려받기] → 받은 뒤 곧바로 재생", "%.1fs" % took)
    chk(took >= DELAY[0] - 0.3, "C 받기를 기다렸다(늦게 열리는 읽기)", "%.2fs" % took)
    chk(beat["worst"] < 1.0, "C 받는 동안 메인 최장 정지 < 1초", "%.2fs" % beat["worst"])
    chk(not getattr(mv._doc, "cloud", True) and getattr(mv._doc, "info", None) is not None, "C 다시 열어 포스터·정보(안내 쪽 아님)")
    chk(video_io.is_cloud(C1) is False, "C 받은 파일은 이 세션 동안 로컬로 봄")
    n1 = len(fetch_asks())
    pb.pause(); pump(timeout=0.2); pb.play(); pump(lambda: pb.playing(), 5)
    chk(len(fetch_asks()) == n1, "C 다시 재생할 때 묻지 않음")
    pb.pause()

    # D — 받는 중 취소
    open_(C2)
    DELAY[0] = 30.0
    clicked = {}

    def cancel_soon():
        from viewer.widgets.progress_dialog import ProgressDialog
        for w in app.topLevelWidgets():
            if isinstance(w, ProgressDialog) and w.isVisible():
                for b in w.findChildren(QPushButton):
                    if b.text() == "취소" and b.isEnabled():
                        clicked["t"] = time.perf_counter()
                        b.click()
                        return
        QTimer.singleShot(100, cancel_soon)
    QTimer.singleShot(800, cancel_soon)
    mv.view.setFocus(); QTest.keyClick(mv.view, Qt.Key.Key_Space)
    pump(lambda: "t" in clicked, 10)
    pump(lambda: not getattr(mw, "_merge_busy", 0), 5)
    back = time.perf_counter() - clicked.get("t", time.perf_counter())
    pump(timeout=0.3)
    pb = mv.__dict__.get("_polyvid")
    chk("t" in clicked and back < 1.5, "D [취소] → 곧바로 돌아옴(막힌 읽기를 기다리지 않음)", "%.2fs" % back)
    chk(pb.player is None and video_io.is_cloud(C2), "D 취소 뒤 재생기 없음·여전히 클라우드 전용")
    hb.stop()

    # E — 다른 길은 먼저 묻는다([닫기])
    log["answer"] = "닫기"
    open_(C2)
    n = len(fetch_asks())
    pb._show_bar(True)
    QTest.mouseClick(pb.btn_full, Qt.MouseButton.LeftButton); pump(timeout=0.5)
    chk(len(fetch_asks()) == n + 1 and mw.__dict__.get("_polyvid_full") is None, "E 전체 화면 단추 → 먼저 묻고 겹을 열지 않음")
    n = len(fetch_asks())
    out = VE.ui_cut(mw, str(C2))
    chk(out is None and not dialogs and len(fetch_asks()) == n + 1, "E 구간 잘라 새 파일 → 먼저 묻고 구간 창을 열지 않음", "dialogs=%d" % len(dialogs))
    n = len(fetch_asks())
    before = set(os.listdir(tmp))
    shot = VE.ui_save_frame(mw, str(C2), 1.0)
    chk(shot is None and set(os.listdir(tmp)) == before and len(fetch_asks()) == n + 1, "E 프레임 저장 → 먼저 묻고 아무것도 만들지 않음")
    n = len(fetch_asks())
    sheet = VE.ui_contact_sheet(mw, [str(LOC), str(C2)])
    chk(sheet is None and len(fetch_asks()) == n + 1 and "나 구름" in fetch_asks()[-1][1], "E 접촉 시트 → 클라우드 전용인 것만 묻고 [닫기] 면 만들지 않음")
    open_(LP)
    pump(lambda: pb.btn_live.isVisible(), 3)
    n = len(fetch_asks())
    QTest.mouseClick(pb.btn_live, Qt.MouseButton.LeftButton); pump(timeout=0.5)
    chk(pb.btn_live.isVisible() and len(fetch_asks()) == n + 1 and pb.player is None and not pb.live_for,
        "E LIVE(짝 .mov 가 클라우드 전용) → 먼저 묻고 재생기 없음", "live=%s" % pb.live_for)

    # F — 슬라이드쇼 Space 는 안내만
    open_(C2)
    mw.activateWindow(); mv.view.setFocus()
    mw.act_present.trigger()                       # F5 의 동작(단축키 대상은 입력 SOT — 여기서는 발표 창이 열리기만 하면 된다)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = getattr(mw, "_present", None)
    chk(pres is not None, "F 슬라이드쇼 열림")
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    pump(timeout=0.5)
    n = len(asks)
    if pres is not None:
        pres.activateWindow(); pres.setFocus()
        QTest.keyClick(pres, Qt.Key.Key_Space); pump(timeout=0.5)
    from PyQt6.QtWidgets import QLabel
    hint = pres.findChild(QLabel, "polyvidPresentCloud") if pres is not None else None
    chk(pp is not None and pp.player is None and len(asks) == n, "F 슬라이드쇼 Space → 재생기 없음·묻지 않음")
    chk(hint is not None and hint.isVisible(), "F 슬라이드쇼 Space → '본문에서 내려받은 뒤' 안내")
    if pres is not None:
        pres.close(); pump(lambda: getattr(mw, "_present", None) is None, 3)
    MU.run_modal = real_run
    mw._set_photo_mode(False)
    mw.close()
finally:
    photo_io.cloud_only = real_cloud
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
