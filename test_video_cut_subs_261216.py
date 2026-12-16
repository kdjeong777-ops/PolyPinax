# -*- coding: utf-8 -*-
"""구간 잘라 새 파일로 — 자막도 그 구간만 함께 (동영상 보기 SOT §4.11, 261211-128).

표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP). 실제 MainWindow 는 D 에서만(오프스크린, 실제 설정 폴더를 쓰지 않는다).
A. 순수 `cut_cues` — 구간 밖 줄 빠짐·걸친 줄은 잘라 맞춤·실제 시작(키프레임)만큼 앞당김·빈 결과
B. 옆 자막 — 키프레임 1초 간격 표본을 1.5~3.0초로 자르면, 어긋남(원본 − 새 파일 시각)이 **같은 장면**으로 맞는다(새 파일 0.5초 그림 = 원본 0.5+어긋남 그림 —
   길이로 짐작한 종전 값은 0.17초 틀렸다) · `<새 이름>.srt`·`<새 이름>.ko.srt`(.smi 에서)가 그 구간만 · 이미 있는 이름은 덮지 않음 · 구간에 자막이 없으면 만들지 않음
C. 들어 있는 글 자막 트랙 — mp4(mov_text)·mkv(subrip) 를 잘라 다시 담으면 트랙 하나·그 구간 글만·동영상 시간은 그대로(같은 장면)
D. 실제 '구간 잘라 새 파일로'(ui_cut) — 새 동영상 옆에 .srt, 상태 글 '(자막 함께)'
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
QCoreApplication.setApplicationName("polypdf_video_cut_subs_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막 함께 자르기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


def near(cues, want, tol=80):
    return len(cues) == len(want) and all(abs(a - x) <= tol and abs(b - y) <= tol and t == z
                                          for (a, b, t), (x, y, z) in zip(cues, want))


from viewer import video_edit as VE, video_io
VE.offer_open = lambda *a, **k: False   # 저장 뒤 '열까요?' 는 test_video_p8 이 본다

# A — 순수
CUES = [(500, 1200, "one"), (1300, 2600, "two"), (2700, 3500, "three"), (3600, 3900, "four")]
got = VE.cut_cues(CUES, 1000, 3000)
chk(got == [(0, 200, "one"), (300, 1600, "two"), (1700, 2000, "three")], "A 걸친 줄 잘라 맞춤·실제 시작만큼 앞당김·밖 줄 빠짐", str(got))
chk(VE.cut_cues(CUES, 4000, 5000) == [], "A 구간에 자막이 없으면 빈 결과")
chk(VE.cut_cues([(1000, 1000, "x")], 0, 2000) == [], "A 길이 0 줄은 버림")

FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다) — B 이하")
    print()
    print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

NOWIN = 0x08000000 if os.name == "nt" else 0
SRT = ("1\n00:00:00,500 --> 00:00:01,200\none\n\n2\n00:00:01,300 --> 00:00:02,600\ntwo\n\n"
       "3\n00:00:02,700 --> 00:00:03,500\nthree\n\n4\n00:00:03,600 --> 00:00:03,900\nfour\n\n")
SMI = ("<SAMI><BODY>\n<SYNC Start=1300><P Class=KRCC>둘\n<SYNC Start=2600><P Class=KRCC>&nbsp;\n"
       "<SYNC Start=3600><P Class=KRCC>넷\n<SYNC Start=3900><P Class=KRCC>&nbsp;\n</BODY></SAMI>\n")

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_cut_subs_"))
try:
    def ff(*args):
        return subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, creationflags=NOWIN, timeout=120)

    def make(name, sub_codec=None):
        """4초·25fps·키프레임 1초마다(-g 25, 장면 바뀜으로 더 넣지 않음) — 1.5초에서 자르면 실제 시작은 1.0초."""
        p = tmp / name
        args = ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=4", "-f", "lavfi", "-i", "sine=frequency=440:duration=4"]
        if sub_codec:
            (tmp / "_in.srt").write_text(SRT, encoding="utf-8")
            args += ["-i", str(tmp / "_in.srt"), "-map", "0:v", "-map", "1:a", "-map", "2:s", "-c:s", sub_codec]
        args += ["-c:v", "libx264", "-g", "25", "-keyint_min", "25", "-sc_threshold", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)]
        r = ff(*args)
        return p if p.is_file() else r.stderr.decode("utf-8", "replace")[:300]

    def frame(p, at):
        r = subprocess.run([FF, "-hide_banner", "-nostdin", "-loglevel", "error", "-ss", "%.3f" % at, "-i", str(p), "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, creationflags=NOWIN, timeout=60)
        return r.stdout

    def same_scene(o, off, at=0.5):
        a, b = frame(o, at), frame(V, at + off)
        return bool(a) and len(a) == len(b) and sum(abs(x - y) for x, y in zip(a, b)) / len(a) < 1.0

    def sub_streams(p):
        r = subprocess.run([FF, "-hide_banner", "-nostdin", "-i", str(p)], capture_output=True, creationflags=NOWIN, timeout=60)
        return [l for l in r.stderr.decode("utf-8", "replace").splitlines() if "Subtitle:" in l]

    # B — 옆 자막
    V = make("sample clip.mp4")
    chk(isinstance(V, Path), "표본 만듦", str(V))
    (tmp / "sample clip.srt").write_text(SRT, encoding="utf-8")
    (tmp / "sample clip.ko.smi").write_text(SMI, encoding="utf-8")
    dst = tmp / "sample clip_cut.mp4"
    out = VE.cut(V, 1.5, 3.0, dst)
    k = VE.cut_offset(V, out, 1.5) if out else -1
    chk(out is not None and 0.5 < k <= 1.0 and same_scene(out, k), "B 어긋남 = 같은 장면(새 파일 0.5초 = 원본 0.5+어긋남)", "k=%s" % k)
    chk(out is not None and not same_scene(out, 3.0 - video_io.probe(out).duration_s), "B (대조) 길이로 짐작한 값은 다른 장면")
    km = int(round(k * 1000))
    made = VE.cut_subs(V, out, k, 3.0) if out else []
    names = sorted(p.name for p in made)
    chk(names == ["sample clip_cut.ko.srt", "sample clip_cut.srt"], "B 새 이름 .srt·언어 꼬리 그대로 .ko.srt", str(names))
    c1 = video_io.read_subs(tmp / "sample clip_cut.srt")
    chk(near(c1, [(0, 1200 - km, "one"), (1300 - km, 2600 - km, "two"), (2700 - km, 3000 - km, "three")]), "B .srt — 그 구간만·어긋남만큼 앞당김", str(c1))
    c2 = video_io.read_subs(tmp / "sample clip_cut.ko.srt")
    chk(near(c2, [(1300 - km, 2600 - km, "둘")]), "B .smi → .ko.srt — 그 구간만", str(c2))
    before = (tmp / "sample clip_cut.srt").read_bytes()
    again = VE.cut_subs(V, out, 0.0, 3.0)
    chk(not again and (tmp / "sample clip_cut.srt").read_bytes() == before, "B 이미 있는 이름은 덮지 않음", str(again))
    out2 = VE.cut(V, 3.95, 4.0, tmp / "late.mp4")
    none = VE.cut_subs(V, out2, 3.95, 4.0) if out2 else ["?"]
    chk(not none and not (tmp / "late.srt").exists(), "B 구간에 자막이 없으면 만들지 않음", str(none))

    # C — 들어 있는 자막 트랙
    for nm, codec in (("inner.mp4", "mov_text"), ("inner.mkv", "subrip")):
        src = make(nm, codec)
        if not isinstance(src, Path):
            chk(False, "C 표본 " + nm, str(src))
            continue
        o = VE.cut(src, 1.5, 3.0, tmp / ("cut_" + nm))
        off = VE.cut_offset(src, o, 1.5) if o else 0
        n = VE.cut_inner_subs(src, o, off, 3.0) if o else 0
        chk(n == 1 and len(sub_streams(o)) == 1, "C %s 잘라 다시 담으면 자막 트랙 하나" % nm, "n=%s %s" % (n, sub_streams(o) if o else None))
        if o:
            ff("-i", str(o), "-map", "0:s:0", str(tmp / ("x_" + nm + ".srt")))
            cs = video_io.read_subs(tmp / ("x_" + nm + ".srt"))
            om = int(round(off * 1000))
            chk(near(cs, [(0, 1200 - om, "one"), (1300 - om, 2600 - om, "two"), (2700 - om, 3000 - om, "three")]),
                "C %s 트랙 글도 그 구간만·어긋남만큼 앞당김" % nm, "off=%s %s" % (off, cs))
            a, b = frame(o, 0.5), frame(src, 0.5 + off)
            chk(a and len(a) == len(b) and sum(abs(x - y) for x, y in zip(a, b)) / len(a) < 1.0, "C %s 다시 담아도 동영상 시간 그대로(같은 장면)" % nm)

    # D — 실제 ui_cut
    from viewer import modal_util as MU
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1000, 700); mw.show(); pump(timeout=0.5)
    real_run = MU.run_modal

    def fake_run(dlg):
        from PyQt6.QtWidgets import QAbstractSpinBox, QDialog, QMessageBox
        if isinstance(dlg, QMessageBox):
            return 0
        dlg.findChild(QAbstractSpinBox, "videoCutStart").setValue(1.5) if hasattr(dlg.findChild(QAbstractSpinBox, "videoCutStart"), "setValue") else None
        dlg.findChild(QAbstractSpinBox, "videoCutEnd").setValue(3.0) if hasattr(dlg.findChild(QAbstractSpinBox, "videoCutEnd"), "setValue") else None
        return QDialog.DialogCode.Accepted
    MU.run_modal = fake_run
    msgs = []
    mw.status.messageChanged.connect(lambda s: msgs.append(s))
    o = VE.ui_cut(mw, str(V))
    MU.run_modal = real_run
    side = Path(str(o)).with_suffix(".srt") if o else None
    chk(o is not None and side.is_file() and video_io.read_subs(side), "D ui_cut — 새 동영상 옆에 그 구간 .srt", str(o))
    chk(any("자막 함께" in m for m in msgs), "D 상태 글 '(자막 함께)'", str(msgs[-3:]))
    chk(not [p.name for p in tmp.iterdir() if p.name.startswith("~")], "D 임시 파일 남지 않음", str(os.listdir(tmp)))
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
