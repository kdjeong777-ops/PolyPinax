# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P5 — 지금 프레임을 사진으로 · 구간 무손실 자르기 · 접촉 시트 PDF (동영상 보기 SOT §4.10~§4.12, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
A. 순수 — 이름 꼬리·시각 읽기·장면 자리·쪽 칸(겹치지 않고 쪽 안)·EXIF 조각(촬영 시각 + 자리·장비·위치를 사진 머리로 다시 읽음)
B. 동영상 메뉴에 세 항목(하나 고르면 셋, 여럿이면 접촉 시트만)
C. 조작 줄 카메라 단추(실제 클릭) → 원본 해상도 사진·촬영 시각 = 동영상 시각 + 자리, 재생기는 그대로
D. 실제 키 I·O 로 구간 표시 → 시간 글에 구간 → '구간 잘라' 창이 그 구간으로 채워짐 → 새 파일(재인코딩 없음 — 코덱·크기 그대로, 길이 ≈ 구간)
E. 접촉 시트 — 동영상 둘 → 두 쪽, 쪽마다 장면 12장·이름 글
F. 세 일 모두 원본 바이트 그대로·임시 파일(~) 남지 않음
"""
import os, sys, tempfile, shutil, time, subprocess, hashlib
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
QCoreApplication.setApplicationName("polypdf_video_edit_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 편집", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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
from viewer import video_edit as VE, video_io
VE.offer_open = lambda *a, **k: False   # 저장 뒤 '열까요?'(§4.15 P8)는 test_video_p8 이 본다 — 여기서는 묻지 않게
chk(VE.stamp(12.7) == "0m12s" and VE.stamp(3725) == "1h02m05s", "A 프레임 이름 꼬리", VE.stamp(12.7))
chk(VE.parse_time("1:02.5") == 62.5 and VE.parse_time("62,5") == 62.5 and VE.parse_time("1:00:01") == 3601
    and VE.parse_time("x") is None and VE.parse_time("-1") is None, "A 시각 읽기")
chk(VE.parse_time(VE.fmt_time(83.4)) == 83.4, "A 시각 쓰기 ↔ 읽기", VE.fmt_time(83.4))
ts = VE.sheet_times(12.0, 12)
chk(len(ts) == 12 and ts[0] == 0.5 and ts[-1] == 11.5, "A 장면 자리 — 칸 가운데", str(ts))
W, H = 841.89, 595.28
cells = VE.sheet_layout(W, H, 12)
ok = all(0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H for x0, y0, x1, y1 in cells)
ov = any(not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]) for i, a in enumerate(cells) for b in cells[i + 1:])
chk(ok and not ov, "A 쪽 칸 — 쪽 안·겹치지 않음")
vi = video_io.VideoInfo(created="2026-12-01 10:20:30", make="Apple", model="iPhone 15", lat=37.5665, lon=126.978)
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다) — B 이하")
    print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_edit_"))
try:
    from PIL import Image
    import io
    buf = io.BytesIO(); Image.new("RGB", (64, 48), (10, 20, 30)).save(buf, "JPEG")
    jx = tmp / "exif.jpg"
    jx.write_bytes(VE.with_exif(buf.getvalue(), VE.exif_app1(vi, 75)))
    from viewer.photo_io import photo_info
    inf = photo_info(jx)
    chk(inf.get("taken", "").startswith("2026:12:01 10:21:45") and "iPhone 15" in inf.get("camera", "")
        and inf.get("gps") and abs(inf["gps"][0] - 37.5665) < 1e-3 and abs(inf["gps"][1] - 126.978) < 1e-3,
        "A EXIF 조각 — 촬영 시각 + 자리(75초)·장비·위치를 사진 머리로 다시 읽음", str({k: inf.get(k) for k in ("taken", "camera", "gps")}))
    jx.unlink()

    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur, size="640x360"):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30:duration=%g" % (size, dur),
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "-movflags", "use_metadata_tags",
                        "-metadata", "com.apple.quicktime.make=Apple", "-metadata", "com.apple.quicktime.model=iPhone 15",
                        "-metadata", "com.apple.quicktime.creationdate=2026-12-01T10:20:30+0900",
                        "-metadata", "com.apple.quicktime.location.ISO6709=+37.5665+126.9780+038.000/", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p

    V = make("현장 기록.mov", 6)
    V2 = make("둘째.mov", 3, "320x240")
    chk(V.is_file() and V2.is_file(), "표본 만듦")
    h0, h20 = sha(V), sha(V2)

    from viewer.app import MainWindow
    from viewer.widgets.ctx_menu import CtxMenu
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
    # B
    m1 = CtxMenu(mw); mw._photo_menu_fill(m1, [str(V)], "strip")
    t1 = [a.text().split("\t")[0] for a in m1.actions() if a.text()]
    want = ("지금 프레임을 사진으로", "구간 잘라 새 파일로…", "접촉 시트 PDF 만들기")
    chk(all(w in t1 for w in want), "B 동영상 메뉴에 세 항목", str(t1))
    m2 = CtxMenu(mw); mw._photo_menu_fill(m2, [str(V), str(V2)], "strip")
    en = {a.text().split("\t")[0]: a.isEnabled() for a in m2.actions() if a.text()}
    chk(en.get("접촉 시트 PDF 만들기") and not en.get("지금 프레임을 사진으로") and not en.get("구간 잘라 새 파일로…"),
        "B 여럿이면 접촉 시트만", str(en))

    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(timeout=0.3)
    pb = mv.__dict__.get("_polyvid")
    chk(pb is not None and pb.btn_frame.isVisibleTo(pb.bar), "C 조작 줄에 카메라 단추")
    from PyQt6.QtTest import QTest
    pb.play(); pump(lambda: pb.playing(), 5)
    pb.player.setPosition(2000); pump(lambda: abs(pb.player.position() - 2000) < 150, 5)
    pb.pause(); pump(timeout=0.3)
    at = pb.player.position() / 1000.0
    QTest.mouseClick(pb.btn_frame, Qt.MouseButton.LeftButton)
    shot = [p for p in tmp.iterdir() if "_프레임_" in p.name]
    pump(lambda: bool([p for p in tmp.iterdir() if "_프레임_" in p.name and p.suffix == ".jpg"]), 15)
    shot = [p for p in tmp.iterdir() if "_프레임_" in p.name and p.suffix == ".jpg"]
    chk(len(shot) == 1 and shot[0].name == "현장 기록_프레임_%s.jpg" % VE.stamp(at), "C 사진 이름 '<이름>_프레임_0m02s.jpg'",
        str([p.name for p in tmp.iterdir()]))
    if shot:
        fi = photo_info(shot[0])
        with Image.open(shot[0]) as im:
            sz = im.size
        chk(sz == (640, 360), "C 원본 해상도", str(sz))
        chk(fi.get("taken", "").startswith("2026:12:01 10:20:3"), "C 촬영 시각 = 동영상 시각 + 자리", fi.get("taken"))
    chk(pb.player is not None and pb.path == str(V), "C 재생기는 그대로(파일 작업 입구를 지나지 않는다)")

    # D — 실제 키
    mv.view.setFocus()
    pb.player.setPosition(1000); pump(lambda: abs(pb.player.position() - 1000) < 150, 5)
    QTest.keyClick(mv.view, Qt.Key.Key_I); pump(timeout=0.2)
    pb.player.setPosition(3500); pump(lambda: abs(pb.player.position() - 3500) < 150, 5)
    QTest.keyClick(mv.view, Qt.Key.Key_O); pump(timeout=0.2)
    chk(pb.mark_in is not None and abs(pb.mark_in - 1000) < 150 and abs(pb.mark_out - 3500) < 150 and "[" in pb.lbl_time.text(),
        "D I·O 로 구간 표시·시간 글에", "%s %s %s" % (pb.mark_in, pb.mark_out, pb.lbl_time.text()))
    import viewer.modal_util as MU
    seen = {}
    real_run = MU.run_modal

    def fake_run(dlg):
        from PyQt6.QtWidgets import QAbstractSpinBox, QDialog
        from PyQt6.QtWidgets import QMessageBox
        if isinstance(dlg, QMessageBox):          # §4.15(P8) 저장 뒤 '열까요?' — 닫기
            return 0
        seen["a"] = dlg.findChild(QAbstractSpinBox, "videoCutStart").text()
        seen["b"] = dlg.findChild(QAbstractSpinBox, "videoCutEnd").text()
        return QDialog.DialogCode.Accepted
    MU.run_modal = fake_run
    out = VE.ui_cut(mw, str(V))
    MU.run_modal = real_run
    chk(VE.parse_time(seen.get("a")) is not None and abs(VE.parse_time(seen["a"]) - 1.0) < 0.2
        and abs(VE.parse_time(seen["b"]) - 3.5) < 0.2, "D 잘라 창이 표시한 구간으로 채워짐", str(seen))
    chk(out is not None and Path(out).name == "현장 기록_잘라냄.mov", "D 새 파일 '<이름>_잘라냄.mov'", str(out))
    if out:
        a, b = video_io.probe(V), video_io.probe(out)
        chk(b.vcodec == a.vcodec and (b.width, b.height) == (a.width, a.height) and b.acodec == a.acodec,
            "D 재인코딩 없음 — 코덱·크기 그대로", "%s %s" % (a, b))
        chk(2.0 <= b.duration_s <= 3.2, "D 길이 ≈ 구간(키프레임 맞춤 허용)", str(b.duration_s))
        chk(b.make == "Apple" and b.created.startswith("2026-12-01"), "D 머리(촬영일·장비) 옮김", "%s %s" % (b.make, b.created))
    # E
    pdf = VE.ui_contact_sheet(mw, [str(V), str(V2)])
    chk(pdf is not None and Path(pdf).name == "현장 기록_접촉시트.pdf", "E 접촉 시트 이름", str(pdf))
    if pdf:
        import fitz
        d = fitz.open(str(pdf))
        imgs = [len(pg.get_images()) for pg in d]
        txt = d[0].get_text() + d[1].get_text()
        d.close()
        chk(len(imgs) == 2 and all(n == 12 for n in imgs), "E 동영상 둘 → 두 쪽·쪽마다 장면 12장", str(imgs))
        first = VE.fmt_time(VE.sheet_times(video_io.probe(V).duration_s)[0])
        chk("현장 기록.mov" in txt and "둘째.mov" in txt and first in txt, "E 이름·장면 시각 글", first + " | " + txt[:200].replace("\n", " "))
    # F
    chk(sha(V) == h0 and sha(V2) == h20, "F 원본 바이트 그대로")
    chk(not [p.name for p in tmp.iterdir() if p.name.startswith("~")], "F 임시 파일 남지 않음", str(os.listdir(tmp)))
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
