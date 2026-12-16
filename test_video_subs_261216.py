# -*- coding: utf-8 -*-
"""같은 이름 자막 함께 보기 (동영상 보기 SOT §4.14, 261211-110 사용자 지시).

A. 형식·인코딩 — .smi(두 언어·&nbsp; 끝·UTF-16 BOM)·.ass(꾸밈 뺌·\\N)·CP949 .srt, 이름 변형 '<이름>.ko.smi'
B. 목록 — 자막 있는 동영상 썸네일 캐시 키가 달라지고(넣으면 새로) 길이 표에 'CC'
C. 본문 — 따로 켜지 않아도 .smi 글이 그 시각에 보임
D. 전체 화면(본문 ⛶ → MediaOverlay) — 같은 글
E. 슬라이드쇼(F5 발표 창) — 같은 글, 끔이면 안 보임(본문 CC 와 같은 값)
F. 구간 창 — 같은 글
실제 MainWindow·실제 열기 길(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 ffmpeg 로 만든다.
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
QCoreApplication.setApplicationName("polypdf_video_subs_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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
SMI = """<SAMI><HEAD><STYLE TYPE="text/css"><!--
.KRCC {Name:Korean; lang:ko-KR;}
.ENCC {Name:English; lang:en-US;}
--></STYLE></HEAD><BODY>
<SYNC Start=300><P Class=ENCC>Hello
<SYNC Start=300><P Class=KRCC>안녕하세요<br>둘째 줄
<SYNC Start=5500><P Class=KRCC>&nbsp;
</BODY></SAMI>
"""
WANT = "안녕하세요\n둘째 줄"
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_subs_"))
try:
    # A — 형식·인코딩
    a1 = tmp / "a.smi"; a1.write_bytes(SMI.encode("utf-16"))
    chk(video_io.read_subs(a1) == [(300, 5500, WANT)], "A .smi(UTF-16 BOM·두 언어 중 한국어·&nbsp; 끝·<br>)", str(video_io.read_subs(a1)))
    a2 = tmp / "b.smi"; a2.write_bytes(SMI.encode("cp949"))
    chk(video_io.read_subs(a2) == [(300, 5500, WANT)], "A .smi CP949")
    a3 = tmp / "c.ass"
    a3.write_text("[Script Info]\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                  "Dialogue: 0,0:00:01.50,0:00:03.00,Default,,0,0,0,,{\\an8}첫째, 쉼표\\N둘째\n", encoding="utf-8-sig")
    chk(video_io.read_subs(a3) == [(1500, 3000, "첫째, 쉼표\n둘째")], "A .ass(꾸밈 뺌·쉼표 든 글·\\N)", str(video_io.read_subs(a3)))
    for f in (a1, a2, a3):
        f.unlink()

    if not FF:
        print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다) — 이하")
        raise SystemExit
    V = tmp / "현장 영상.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
                    "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(V)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    chk(V.is_file(), "표본 만듦")

    # B — 목록
    from viewer.widgets import photo_strip
    from viewer import video_doc
    import threading

    def bg_key(p):                                     # 썸네일 일꾼처럼 배경 스레드에서(메인은 폴더를 훑지 않는다 — 261211-112 V5)
        out = []
        th = threading.Thread(target=lambda: out.append(photo_strip.cache_key(str(p))))
        th.start(); th.join()
        return out[0]
    k0 = bg_key(V)
    S = tmp / "현장 영상.ko.smi"
    S.write_bytes(SMI.encode("utf-16"))
    os.utime(tmp, None)
    k1 = bg_key(V)
    chk([Path(x).name for x in video_io.find_subs(V)] == [S.name], "A 이름 변형 '<이름>.ko.smi' 찾음")
    chk(getattr(video_io, "has_subs", lambda p: False)(V) and k0 != k1, "B 자막을 넣으면 목록 썸네일을 새로(캐시 키가 달라짐)")
    seen = {}
    real_badge = video_doc.badge
    video_doc.badge = lambda img, d, *a, **k: (seen.update(cc=(a[0] if a else k.get("cc"))), real_badge(img, d, *a, **k))[1]
    video_doc.thumb_qimage(str(V), 128)
    video_doc.badge = real_badge
    chk(seen.get("cc") is True, "B 썸네일 길이 표에 CC", str(seen))

    from viewer.app import MainWindow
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

    # C — 본문
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(timeout=0.3)
    pb = mv.__dict__.get("_polyvid")
    pb.play(); pump(lambda: pb.playing(), 5)
    pb.player.setPosition(1500)
    pump(lambda: pb.sub_text() != "", 5)
    chk(pb.sub_text() == WANT and pb._sub_txt.isVisible(), "C 본문 — 따로 켜지 않아도 .smi 글이 보임", repr(pb.sub_text()))
    pb.pause()

    # D — 전체 화면 단추(261211-126: F5 와 같은 슬라이드쇼를 그 자리부터)
    pb.player.setPosition(2000); pump(lambda: pb.position_ms() >= 1900, 3)
    pb.fullscreen(); pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = getattr(mw, "_present", None)
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    if pp is not None:
        pump(lambda: pp.playing(), 5)
        pump(lambda: getattr(pp, "sub_text", lambda: "")() != "", 5)
    chk(pp is not None and pp.sub_text() == WANT, "D 전체 화면(슬라이드쇼)에도 자막",
        repr(pp.sub_text()) if pp else "발표 재생 없음")
    if pres is not None:
        pres.close(); pump(lambda: getattr(mw, "_present", None) is None, 3)

    # E — 슬라이드쇼
    mw._open_presentation(); pump(timeout=0.8)
    pres = getattr(mw, "_present", None)
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    if pp is not None:
        pump(lambda: pp.playing(), 5)
        pump(lambda: getattr(pp, "sub_text", lambda: "")() != "", 5)
    chk(pp is not None and getattr(pp, "sub_text", lambda: "")() == WANT, "E 슬라이드쇼에도 옆 자막",
        repr(getattr(pp, "sub_text", lambda: "?")()) if pp else "발표 재생 없음")
    if pp is not None and hasattr(pp, "subs_choose"):
        pp.subs_choose(None); pump(timeout=0.3)
        chk(pp.sub_text() == "" and mw._photo_prefs().get("video_subs") is False, "E 끔 → 안 보이고 본문과 같은 값으로 기억")
        pp.subs_choose(("file", 0))
    if pres is not None:
        pres.close(); pump(lambda: getattr(mw, "_present", None) is None, 3)

    # F — 구간 창
    from viewer import video_edit as VE
    import viewer.modal_util as MU
    real_run = MU.run_modal
    got = {}

    def fake_run(dlg):
        from PyQt6.QtWidgets import QDialog, QMessageBox
        if isinstance(dlg, QMessageBox):
            return 0
        pump(lambda: dlg.player.duration() > 0, 5)
        dlg.player.setPosition(2500); dlg.player.play()
        pump(lambda: dlg.__dict__.get("_subs") is not None and dlg._subs.text() != "", 5)
        got["t"] = dlg._subs.text() if dlg.__dict__.get("_subs") is not None else None
        return QDialog.DialogCode.Rejected
    MU.run_modal = fake_run
    VE.ui_cut(mw, str(V))
    MU.run_modal = real_run
    chk(got.get("t") == WANT, "F 구간 창에도 자막", repr(got.get("t")))
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
