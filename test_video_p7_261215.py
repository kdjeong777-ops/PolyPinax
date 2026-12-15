# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P7 — GIF 로 저장 · 자막 · 지도에 동영상 (동영상 보기 SOT §4.14, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
A. 순수 — SRT·VTT 읽기(시각·여러 줄·태그 뺌·CP949)·그 시각 글·옆 파일 찾기(이름·언어 꼬리)·GIF 이름
B. 동영상 메뉴 'GIF 로 저장…'·'지도에서 위치 보기' → GIF(실제 ui_gif 길 — 창이 처음부터 15초로 채워짐·길이 ≤ 15초·긴 변 ≤ 480·여러 장·원본 그대로)
C. 옆 .srt — 재생 중 그 시각 글자가 장면 위에 보이고 지나면 사라짐, CC 단추 보임
D. 들어 있는 자막 트랙 — 켬이면 첫 트랙을 고름, 끄면 기억해 다음에 열 때도 끔
E. 지도 — 일꾼이 동영상 위치를 읽고(위치 없는 사진은 셈), 페이지 자료에 ▶ 표식
"""
import os, sys, tempfile, shutil, time, subprocess, hashlib, json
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
QCoreApplication.setApplicationName("polypdf_video_p7_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 P7", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# A — 순수
from viewer import video_io, video_edit as VE
VE.offer_open = lambda *a, **k: False   # 저장 뒤 '열까요?'(§4.15 P8)는 test_video_p8 이 본다 — 여기서는 묻지 않게
SRT = "1\n00:00:01,000 --> 00:00:02,000\n첫 <i>줄</i>\n둘째 줄\n\n2\n00:00:03,500 --> 00:00:04,250\n{\\an8}다음\n"
cues = video_io.parse_subs("\ufeff" + SRT)
chk(cues == [(1000, 2000, "첫 줄\n둘째 줄"), (3500, 4250, "다음")], "A SRT 읽기 — 시각·여러 줄·태그 뺌", str(cues))
vtt = video_io.parse_subs("WEBVTT\n\n01:00:00.500 --> 01:00:01.000 align:start\nhi\n")
chk(vtt == [(3600500, 3601000, "hi")], "A VTT 읽기(시 포함·점)", str(vtt))
chk(video_io.sub_at(cues, 1500) == "첫 줄\n둘째 줄" and video_io.sub_at(cues, 2500) == "" and video_io.sub_at(cues, 3600) == "다음"
    and video_io.sub_at(cues, 10) == "" and video_io.sub_at([], 5) == "", "A 그 시각 글(사이·앞·없음)")
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다) — 이하")
    print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_p7_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0
    (tmp / "가 현장.srt").write_text(SRT, encoding="utf-8")
    (tmp / "가 현장.ko.srt").write_bytes("1\n00:00:00,000 --> 00:00:01,000\n한글 자막\n".encode("cp949"))
    (tmp / "가 현장 2.srt").write_text(SRT, encoding="utf-8")
    subs = [Path(x).name for x in video_io.find_subs(tmp / "가 현장.mov")]
    chk(subs == ["가 현장.srt", "가 현장.ko.srt"], "A 옆 자막 찾기 — 꼭 맞는 이름 먼저·언어 꼬리, 다른 이름은 뺌", str(subs))
    chk(video_io.read_subs(tmp / "가 현장.ko.srt") == [(0, 1000, "한글 자막")], "A CP949 자막 읽기")

    def make(name, dur, size="640x360", extra=(), inputs=()):
        p = tmp / name
        r = subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30:duration=%g" % (size, dur),
                            *inputs, "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", *extra, str(p)],
                           capture_output=True, creationflags=NOWIN, timeout=120)
        return p if r.returncode == 0 else Path(str(p) + ".fail")

    V = make("가 현장.mov", 6, extra=("-movflags", "use_metadata_tags", "-metadata", "com.apple.quicktime.location.ISO6709=+37.5665+126.9780+038.000/",
                                     "-metadata", "com.apple.quicktime.creationdate=2026-12-01T10:20:30+0900"))
    LONG = make("나 긴 영상.mov", 20, "640x360")
    emb_srt = tmp / "emb.txt"
    emb_srt.write_text("1\n00:00:00,000 --> 00:00:05,000\nEMBEDDED\n", encoding="utf-8")
    EMB = make("다 자막 든.mp4", 3, "320x240", extra=("-map", "0:v", "-map", "1:s", "-c:s", "mov_text"), inputs=("-f", "srt", "-i", str(emb_srt)))
    emb_srt.unlink()
    from PIL import Image
    P = tmp / "라 위치 없는 사진.jpg"
    Image.new("RGB", (64, 48), (20, 30, 40)).save(P, "JPEG")
    chk(V.is_file() and LONG.is_file() and EMB.is_file(), "표본 만듦", str(os.listdir(tmp)))
    g = VE.gif_target(LONG)
    chk(g.name == "나 긴 영상.gif", "A GIF 이름 '<이름>.gif'", g.name)
    hL = sha(LONG)

    from viewer.app import MainWindow
    from viewer.widgets.ctx_menu import CtxMenu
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

    # B — 메뉴·GIF
    m1 = CtxMenu(mw); mw._photo_menu_fill(m1, [str(LONG)], "strip")
    en = {a.text().split("\t")[0]: a.isEnabled() for a in m1.actions() if a.text()}
    chk(en.get("GIF 로 저장…") and "지도에서 위치 보기" in en, "B 동영상 메뉴 'GIF 로 저장…'·'지도에서 위치 보기'", str(list(en)))
    import viewer.modal_util as MU
    seen = {}
    real_run = MU.run_modal

    def fake_run(dlg):
        from PyQt6.QtWidgets import QAbstractSpinBox, QDialog
        from PyQt6.QtWidgets import QMessageBox
        if isinstance(dlg, QMessageBox):          # §4.15(P8) 저장 뒤 '열까요?' — 닫기
            return 0
        seen["a"] = dlg.findChild(QAbstractSpinBox, "videoGifStart").text()
        seen["b"] = dlg.findChild(QAbstractSpinBox, "videoGifEnd").text()
        return QDialog.DialogCode.Accepted
    MU.run_modal = fake_run
    out = VE.ui_gif(mw, str(LONG))
    MU.run_modal = real_run
    chk(VE.parse_time(seen.get("a")) == 0 and abs(VE.parse_time(seen.get("b") or "x") - VE.GIF_MAX_S) < 0.2,
        "B 창이 처음부터 15초로 채워짐(20초 동영상)", str(seen))
    chk(out is not None and Path(out).name == "나 긴 영상.gif", "B GIF 파일", str(out))
    if out:
        with Image.open(out) as im:
            n = getattr(im, "n_frames", 1)
            size = im.size
            total = 0
            for i in range(n):
                im.seek(i)
                total += im.info.get("duration", 0)
        chk(n > 10 and max(size) <= VE.GIF_BOX and size == (480, 270), "B 여러 장·긴 변 ≤ 480(비율 그대로)", "%d장 %s" % (n, size))
        chk(total <= VE.GIF_MAX_S * 1000 + 300, "B 길이 ≤ 15초", "%d ms" % total)
    chk(sha(LONG) == hL and not [x for x in os.listdir(tmp) if x.startswith("~")], "B 원본 그대로·임시 파일 없음")

    # C — 옆 .srt
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(timeout=0.3)
    pb = mv.__dict__.get("_polyvid")
    chk(pb is not None and len(pb._side_subs) == 2 and pb._sub_choice == ("file", 0) and pb.btn_subs.isVisibleTo(pb.bar),
        "C 옆 자막 둘 읽음·첫 파일 고름·CC 단추 보임", str((len(pb._side_subs) if pb else -1, pb._sub_choice if pb else None)))
    pb.play(); pump(lambda: pb.playing(), 5)
    pb.player.setPosition(1300)
    pump(lambda: pb.sub_text() != "", 5)
    chk(pb.sub_text() == "첫 줄\n둘째 줄" and pb._sub_txt.isVisible() and pb._sub_bg.isVisible(), "C 그 시각 글자가 장면 위에", repr(pb.sub_text()))
    r = pb._scene.sceneRect()
    tr_ = pb._sub_txt.sceneBoundingRect()
    chk(tr_.bottom() <= r.bottom() and tr_.top() > r.height() / 2, "C 글자는 장면 아래쪽 안", "%s %s" % (tr_, r))
    pb.player.setPosition(2600)
    pump(lambda: pb.sub_text() == "", 5)
    chk(pb.sub_text() == "" and not pb._sub_txt.isVisible(), "C 지나면 사라짐")
    opts = [t for t, _c in pb.subs_options()]
    chk(opts[0] == "끔" and "가 현장.ko.srt" in opts, "C CC 메뉴 — 끔·옆 파일들", str(opts))
    pb.pause()

    # D — 들어 있는 트랙
    mw._photo_open_file(str(EMB))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(EMB))
    pump(timeout=0.3)
    pb.play()
    pump(lambda: pb.player is not None and pb.player.activeSubtitleTrack() == 0, 6)
    chk(pb.player is not None and pb.player.activeSubtitleTrack() == 0 and pb._sub_choice == ("track", 0) and pb.btn_subs.isChecked(),
        "D 켬이면 들어 있는 첫 트랙", str(pb._sub_choice))
    pb.subs_choose(None)
    chk(pb.player.activeSubtitleTrack() == -1 and pic.get("video_subs") is False and not pb.btn_subs.isChecked(), "D 끄면 트랙 끔·기억")
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    mw._photo_open_file(str(EMB))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(EMB))
    pump(timeout=0.3)
    pb.play(); pump(lambda: pb.playing(), 5); pump(timeout=0.8)
    chk(pb._sub_choice is None and pb.player.activeSubtitleTrack() == -1, "D 다음에 열 때도 끔")
    pb.pause()
    pic["video_subs"] = True

    # E — 지도
    from viewer import photo_map
    w = photo_map.PhotoMapWorker([str(V), str(P)])
    got = []
    w.done.connect(got.append)
    w.run()
    pump(lambda: bool(got), 5)
    res = got[0] if got else {}
    pts = res.get("points") or []
    chk(res.get("shown") == 1 and res.get("no_gps") == 1 and pts and pts[0].get("video") is True
        and abs(pts[0]["lat"] - 37.5665) < 1e-3 and abs(pts[0]["lon"] - 126.978) < 1e-3, "E 일꾼이 동영상 위치를 읽음(위치 없는 사진은 셈)", str(res)[:300])
    html = photo_map.page_html(pts)
    m = html.split("const D = ", 1)[1].split(";\n", 1)[0] if "const D = " in html else "{}"
    D = json.loads(m)
    chk(D["pts"] and D["pts"][0][5] == 1 and "'<i></i>'" in html, "E 페이지 자료에 ▶ 표식", str(D.get("pts")))
    m2 = CtxMenu(mw); mw._photo_menu_fill(m2, [str(V), str(P)], "strip")
    act = [a for a in m2.actions() if a.text().startswith("지도에서 위치 보기")]
    called = []
    real_show = mw._photo_map_show
    mw._photo_map_show = lambda ps: called.append(list(ps))
    if act:
        act[0].trigger(); pump(timeout=0.2)
    mw._photo_map_show = real_show
    chk(called and str(V) in called[0] and str(P) in called[0], "E 섞어 고른 사진 메뉴의 지도도 동영상까지", str(called))
    photo_map.stop_server()
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
