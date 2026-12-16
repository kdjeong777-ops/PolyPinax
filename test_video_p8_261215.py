# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P8 손보기 — 작은 동영상 맞춤 · 이중 소리 · 구간 창 재생 · 저장 뒤 열기 (동영상 보기 SOT §4.15, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
A. 작은 동영상(160×120)은 쪽·폭 맞춤으로 커지고, 작은 사진은 원본 크기 그대로(사진 보기 SOT D8)
B. 자동 재생 켠 채 실제 F5(슬라이드쇼)·전체 화면 단추 → 본문 재생기는 재생하지 않는다(소리 하나)
C. 구간 창 — 창을 열면 본문 멈춤, 실제 클릭으로 재생·'[ 시작으로'·'끝으로 ]'·I·O 키 → 칸, 구간 재생이 끝에서 멈춤, 닫으면 창 재생기 놓음, 저장 구간 = 정한 구간
D. 저장 뒤 '열까요?' — 열기면 본문에 그 파일·목록에 보임, 닫기면 그대로, 접촉 시트 PDF 는 새 창 길
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_p8_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 P8", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_io, video_edit as VE
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_p8_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur, size):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30:duration=%g" % (size, dur),
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p

    from PIL import Image
    SMALL = make("가 작은.mov", 2, "160x120")
    V = make("나 영상.mov", 8, "640x360")
    PH = tmp / "다 작은 사진.jpg"
    Image.new("RGB", (160, 120), (200, 100, 50)).save(PH, "JPEG")
    chk(SMALL.is_file() and V.is_file(), "표본 만듦")

    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QMessageBox, QPushButton, QDialog, QAbstractSpinBox
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "video_subs"):
        pic.pop(k, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view

    def open_(p):
        mw._photo_open_file(str(p))
        pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(p))
        pump(timeout=0.3)

    def shown_w():
        it = getattr(mv, "_page_item", None)
        return it.sceneBoundingRect().width() if it is not None else 0

    # A — 맞춤
    open_(SMALL)
    mv._show_fit(mv.FIT_PAGE); pump(timeout=0.4)
    wv = shown_w()
    mv._show_fit(mv.FIT_WIDTH); pump(timeout=0.4)
    ww = shown_w()
    open_(PH)
    mv._show_fit(mv.FIT_PAGE); pump(timeout=0.4)
    wp = shown_w()
    chk(wv > 400 and ww > 400, "A 작은 동영상이 쪽·폭 맞춤으로 커짐", "%.0f %.0f" % (wv, ww))
    chk(abs(wp - 160) < 8, "A 작은 사진은 원본 크기 그대로(D8)", "%.0f" % wp)

    # B — 자동 재생 + 슬라이드쇼·전체 화면
    pic["video_autoplay"] = True
    open_(V)
    pb = mv.__dict__.get("_polyvid")
    pump(lambda: pb.playing(), 5)
    chk(pb.playing(), "B 자동 재생 켬 — 본문 재생")
    mw.activateWindow(); mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_F5)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    pump(lambda: pp is not None and pp.playing(), 6)
    pump(timeout=1.5)
    chk(pp is not None and pp.playing() and not pb.playing(), "B 슬라이드쇼 재생 중 본문은 재생하지 않음(소리 하나)",
        "pres=%s main=%s" % (pp.playing() if pp else None, pb.playing()))
    pres.close(); pump(lambda: getattr(mw, "_present", None) is None, 3); pump(timeout=0.5)
    open_(SMALL); open_(V)
    pump(lambda: pb.playing(), 5)
    pb._show_bar(True)
    # 261211-126(§4.4): 전체 화면 단추는 조작 줄 맨 오른쪽, 누르면 F5 와 같은 슬라이드쇼(발표 창)가 그 재생 자리부터
    lay = pb.bar.layout()
    last = [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget() is not None][-1]
    chk(last is pb.btn_full, "B 전체 화면 단추가 조작 줄 맨 오른쪽", getattr(last, "objectName", lambda: "?")())
    pb.player.setPosition(2500); pump(lambda: pb.position_ms() >= 2400, 3)
    QTest.mouseClick(pb.btn_full, Qt.MouseButton.LeftButton)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = getattr(mw, "_present", None)
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    pump(lambda: pp is not None and pp.playing(), 6)
    pump(timeout=0.8)
    pos = pp.player.position() if pp is not None and pp.player is not None else -1
    chk(pres is not None and pres.isVisible() and pp is not None and pp.path == str(V) and pos >= 2300,
        "B 전체 화면 단추 → 슬라이드쇼가 그 동영상·그 자리(2.5초)부터", "pres=%s pos=%s" % (pres is not None, pos))
    chk(mw.__dict__.get("_polyvid_full") is None, "B 종전 전체 화면 겹(MediaOverlay)은 열지 않음")
    chk(not pb.playing(), "B 전체 화면 중 본문은 재생하지 않음", "main=%s" % pb.playing())
    mv.view.setFocus(); QTest.keyClick(mv.view, Qt.Key.Key_Space); pump(timeout=0.5)
    chk(not pb.playing(), "B 전체 화면 중 본문 Space 도 재생하지 않음")
    if pres is not None:
        pres.close(); pump(lambda: getattr(mw, "_present", None) is None, 3)
    pump(timeout=0.5)
    pic["video_autoplay"] = False
    pb.pause()

    # C — 구간 창
    import viewer.modal_util as MU
    real_run = MU.run_modal
    log = {}
    asks = []

    def answer(box, which):
        for b in box.buttons():
            if b.text() == which:
                b.click()
                return

    def fake_run(dlg):
        if isinstance(dlg, QMessageBox):
            asks.append(dlg.text())
            answer(dlg, log.get("answer", "닫기"))
            return 0
        log["dlg"] = dlg
        log["main_paused"] = not pb.playing()
        f = lambda n: dlg.findChild(QPushButton, "videoCut" + n)
        pump(lambda: dlg.player.duration() > 0, 5)
        QTest.mouseClick(f("Play"), Qt.MouseButton.LeftButton)
        pump(lambda: dlg.player.position() > 1000, 5)
        QTest.mouseClick(f("Play"), Qt.MouseButton.LeftButton)
        pump(timeout=0.2)
        a = dlg.player.position() / 1000.0
        QTest.mouseClick(f("SetStart"), Qt.MouseButton.LeftButton)
        dlg.player.setPosition(4200); pump(lambda: abs(dlg.player.position() - 4200) < 150, 5)
        dlg.setFocus()
        QTest.keyClick(dlg, Qt.Key.Key_O)
        b = dlg.player.position() / 1000.0
        ea, eb = dlg.findChild(QAbstractSpinBox, "videoCutStart"), dlg.findChild(QAbstractSpinBox, "videoCutEnd")
        log["ab"] = (a, b, VE.parse_time(ea.text()), VE.parse_time(eb.text()))
        QTest.mouseClick(f("PlayRange"), Qt.MouseButton.LeftButton)
        pump(lambda: dlg.playing(), 3)
        pump(lambda: not dlg.playing(), 8)
        log["range_stop"] = dlg.player.position() / 1000.0
        return QDialog.DialogCode.Accepted
    MU.run_modal = fake_run
    open_(V)
    pb.play(); pump(lambda: pb.playing(), 5)
    log["answer"] = "열기"
    out = VE.ui_cut(mw, str(V))
    a, b, fa, fb = log.get("ab", (0, 0, None, None))
    chk(log.get("main_paused"), "C 창을 열면 본문 재생 멈춤")
    chk(fa is not None and abs(fa - a) < 0.15 and fb is not None and abs(fb - b) < 0.15 and 0.8 < a < 2.5 and abs(b - 4.2) < 0.2,
        "C 재생하며 '[ 시작으로'(클릭)·O 키 → 시작·끝 칸", str(log.get("ab")))
    chk(abs(log.get("range_stop", 0) - b) < 0.4, "C 구간 재생이 끝에서 멈춤", "%s vs %s" % (log.get("range_stop"), b))
    dlg = log.get("dlg")
    chk(dlg is not None and dlg.player is None, "C 닫으면 창 재생기 놓음")
    chk(out is not None and abs(video_io.probe(out).duration_s - (b - a)) < 0.8, "C 저장 구간 = 정한 구간(키프레임 맞춤 허용)",
        "%s %.2f" % (out, video_io.probe(out).duration_s if out else -1))
    # D — 저장 뒤 열기
    chk(asks and "열까요?" in asks[-1], "D 저장 뒤 '열까요?'", str(asks[-1:]))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(out), 5)
    chk(str(getattr(getattr(mv, "_doc", None), "path", "")) == str(out) and str(out) in [str(Path(x)) for x in mw._photo_list()],
        "D 열기 → 본문에 그 파일·목록에 보임")
    open_(V)
    log["answer"] = "닫기"
    shot = VE.ui_save_frame(mw, str(V), 1.0)
    pump(timeout=0.3)
    chk(shot is not None and str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V) and str(shot) in [str(Path(x)) for x in mw._photo_list()],
        "D 닫기 → 본문 그대로·새 사진은 목록에", str(shot))
    from viewer import new_window
    launched = []
    real_launch = new_window.launch
    new_window.launch = lambda args: (launched.append(list(args)), True)[1]
    log["answer"] = "새 창에서 열기"
    pdf = VE.ui_contact_sheet(mw, [str(V)])
    new_window.launch = real_launch
    chk(pdf is not None and launched and any(str(pdf) in x for x in launched[0]), "D 접촉 시트 PDF → 새 창에서 열기", str(launched))
    MU.run_modal = real_run
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
