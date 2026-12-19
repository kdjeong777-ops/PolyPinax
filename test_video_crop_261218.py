# -*- coding: utf-8 -*-
"""261211-166: 동영상 크롭 — 영상 전체를 틀로 잘라 다시 압축, 원본 자리에·원본은 `_원본` (동영상 보기 SOT §4.21).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
  A 순수 `crop_box` — 짝수 크기·자리, 최소 크기
  B 동영상 메뉴(본문·책갈피창)에 '크롭'(하나일 때만 켜짐)
  C 창에서 [취소] → 아무것도 바뀌지 않음(원본 크기·`_원본` 없음)
  D 창의 틀을 실제 마우스로 끈 뒤 [크롭] → 원본 자리 파일이 잘린 크기·소리 그대로·촬영 머리 유지, 원본은 `_원본/<이름>`(처음 크기),
    `_원본` 은 사진 목록에 안 보임, 잠금 풀림, 본문이 다시 그 동영상
  E (261211-177) 슬라이드쇼 보기 크롭·남긴 필기 — [취소]면 그대로, 크롭한 뒤 보기 크롭은 지워지고 필기는 잘린 화면의 같은 자리
  F (261211-178) '원본으로 되돌리기' — 백업이 있을 때만 메뉴에(본문·책갈피창, 여럿이면 '(n개)'), [취소]면 그대로, 재생 중에도
    원본 바이트로 되돌아오고 지금 파일은 제 이름으로 휴지통·사이드카 지움·본문이 처음 크기로 다시, 같은 이름 사진의 옛 백업은 짝이 아님
수정 전 코드로 실패한다(`crop_box`·메뉴 항목 없음 · E 보기 크롭이 남음 · F 메뉴 없음)."""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_crop_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 크롭 261218", echo=False)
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


from viewer import video_edit as VE
# ── A ──
chk(VE.crop_box(320, 240, [0, 0, 0, 0]) == (320, 240, 0, 0), "A 여백 없음 = 그대로")
chk(VE.crop_box(320, 240, [10, 10, 25, 25]) == (160, 192, 80, 24), "A 여백 % → 짝수 폭·높이·자리", str(VE.crop_box(320, 240, [10, 10, 25, 25])))
bx = VE.crop_box(321, 241, [3.3, 7.1, 11.9, 2.2])
chk(all(v % 2 == 0 for v in bx) and bx[0] + bx[2] <= 321 and bx[1] + bx[3] <= 241, "A 홀수 크기에서도 짝수·안쪽", str(bx))
chk(VE.crop_box(320, 240, [49, 49, 49, 49])[:2] == (VE.CROP_MIN_PX, VE.CROP_MIN_PX), "A 최소 크기")

from viewer import video_io
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_vcrop_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0
    V = tmp / "가 현장.mov"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=3",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    "-metadata", "creation_time=2026-12-01T09:00:00Z", "-metadata", "make=Apple", "-movflags", "use_metadata_tags", str(V)],
                   capture_output=True, creationflags=NOWIN, timeout=120)
    chk(V.is_file(), "표본 만듦")
    a0 = video_io.probe(V)

    from viewer.app import MainWindow
    from viewer.widgets.ctx_menu import CtxMenu
    import viewer.modal_util as MU
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog, QMessageBox
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 760); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "warp_backup_dir"):
        pic.pop(k, None)
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))

    # ── B ──
    for where in ("body", "tree"):
        m = CtxMenu(mw)
        mw._photo_menu_fill(m, [str(V)], where)
        a = next((x for x in m.actions() if x.text() == "크롭"), None)
        chk(a is not None and a.isEnabled(), "B %s 메뉴에 '크롭'" % where)
    m = CtxMenu(mw)
    mw._photo_menu_fill(m, [str(V), str(V)], "tree")
    a = next((x for x in m.actions() if x.text() == "크롭"), None)
    chk(a is not None and not a.isEnabled(), "B 여럿이면 '크롭' 흐림")

    # 261211-177: 슬라이드쇼 보기 크롭(경로 열쇠)·옆 값 — 크롭이 성공한 뒤에만 지운다
    st = mw._meta_store_for(str(V))
    st.set_global_crop(str(V), 5, 5, 20, 10)
    st.set_page_crop(str(V), 0, 5, 5, 20, 10)
    chk(tuple(mw._crop_for(str(V), 0)) == (5.0, 5.0, 20.0, 10.0), "E 보기 크롭이 걸려 있음(준비)", str(mw._crop_for(str(V), 0)))
    st.set_drawings(str(V), 0, [{"color": "#ff0000", "width": 3, "alpha": 100, "points": [[0.5, 0.5], [0.75, 0.5]]}])

    # ── C 취소 ──
    real_run = MU.run_modal
    seen = {}

    def fake_cancel(dlg):
        if isinstance(dlg, QMessageBox):
            return 0
        seen["dlg"] = dlg.objectName()
        return QDialog.DialogCode.Rejected
    MU.run_modal = fake_cancel
    try:
        r = VE.ui_crop(mw, str(V))
    finally:
        MU.run_modal = real_run
    chk(seen.get("dlg") == "videoCrop" and r is None, "C 크롭 창이 열리고 [취소]", str(seen))
    chk((video_io.probe(V).width, video_io.probe(V).height) == (320, 240) and not (tmp / "_원본").exists(), "C 취소면 그대로")

    chk(tuple(mw._crop_for(str(V), 0)) == (5.0, 5.0, 20.0, 10.0), "E 취소면 보기 크롭 그대로", str(mw._crop_for(str(V), 0)))

    # ── D 실제 끌기 → [크롭] ──
    info = {}

    def fake_ok(dlg):
        if isinstance(dlg, QMessageBox):
            return 0
        dlg.show(); pump(timeout=0.2)
        cv = dlg.canvas
        r = cv._img_rect()
        y = int(r.center().y())
        QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(r.left()) + 1, y))
        QTest.mouseMove(cv, QPoint(int(r.left() + r.width() * 0.25), y))
        QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(r.left() + r.width() * 0.25), y))
        pump(timeout=0.1)
        info["m"] = dlg.margins()
        info["size"] = dlg.lbl_size.text()
        info["ok"] = dlg.btn_ok.isEnabled()
        return QDialog.DialogCode.Accepted
    MU.run_modal = fake_ok
    try:
        r = VE.ui_crop(mw, str(V))
    finally:
        MU.run_modal = real_run
    m = info.get("m") or [0, 0, 0, 0]
    chk(20 <= m[2] <= 30 and m[0] == 0 and m[3] == 0 and info.get("ok"), "D 왼쪽 변을 끌어 25% 안팎", str(info))
    chk(r == str(V), "D 원본 자리에 넣음", str(r))
    b = video_io.probe(V)
    cw, ch, _x, _y = VE.crop_box(320, 240, m)
    chk((b.width, b.height) == (cw, ch) and b.width < 320 and b.height == 240, "D 잘린 크기", "%dx%d (%dx%d)" % (b.width, b.height, cw, ch))
    chk(info.get("size", "").endswith("%d×%d" % (cw, ch)), "D 창의 결과 크기 글", info.get("size", ""))
    chk(b.acodec == a0.acodec and abs(b.duration_s - a0.duration_s) < 0.4, "D 소리·길이 그대로", "%s %s" % (a0, b))
    chk(b.make == "Apple" and b.created.startswith("2026-12-01"), "D 촬영 머리 유지", "%s %s" % (b.make, b.created))
    chk(not any(mw._crop_for(str(V), 0)), "E 크롭한 뒤 보기 크롭은 지워짐(두 번 걸리지 않게)", str(mw._crop_for(str(V), 0)))
    pts = (st.get_drawings(str(V), 0) or [{}])[0].get("points") or [[0, 0], [0, 0]]
    fx = (_x / 320.0, cw / 320.0)
    chk(abs(pts[0][0] - (0.5 - fx[0]) / fx[1]) < 0.01 and abs(pts[1][0] - (0.75 - fx[0]) / fx[1]) < 0.01 and abs(pts[0][1] - 0.5) < 0.01,
        "E 남긴 필기는 잘린 화면의 같은 자리로", str(pts))
    bk = tmp / "_원본" / V.name
    chk(bk.is_file() and (video_io.probe(bk).width, video_io.probe(bk).height) == (320, 240), "D 원본은 '_원본' 에 처음 크기로")
    chk(not any("~" in p.name for p in tmp.iterdir()), "D 임시 파일 남지 않음")
    lst = [str(Path(x)) for x in mw._photo_list()]
    chk(lst == [str(V)], "D '_원본' 은 목록에 안 보임", str(lst))
    chk(not mw.__dict__.get("_photo_orig_busy"), "D 잠금 풀림")
    chk(pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V), 5), "D 본문이 다시 그 동영상")

    # ── F 원본으로 되돌리기 ──
    import send2trash as _s2t
    trash = Path(str(tmp) + "_trash"); trash.mkdir()
    trashed = []

    def fake_trash(p):
        trashed.append(Path(p).name)
        shutil.move(str(p), str(trash / Path(p).name))
    _s2t.send2trash = fake_trash
    W = tmp / "나 짝.mov"; shutil.copy2(V, W)
    (tmp / "_원본" / "나 짝.HEIC").write_bytes(b"photo")     # 기록 없는 같은 이름 사진 백업 — 동영상 짝이 아니다

    def item(paths, where="body"):
        m = CtxMenu(mw); mw._photo_menu_fill(m, paths, where)
        return next((x for x in m.actions() if x.text().startswith("원본으로 되돌리기")), None)
    for where in ("body", "tree", "strip"):
        a = item([str(V)], where)
        chk(a is not None and a.isEnabled() and a.text() == "원본으로 되돌리기" and "동영상" in a.toolTip(), "F %s 메뉴에 '원본으로 되돌리기'" % where)
    chk(item([str(W)]) is None, "F 백업이 없으면 메뉴에 없음(같은 이름 사진 백업은 짝이 아님)")
    from viewer import photo_backup
    W2 = tmp / "다 둘째.mov"; shutil.copy2(V, W2); photo_backup.move_to_backup(str(W2)); shutil.copy2(V, W2)
    a = item([str(V), str(W2)])
    chk(a is not None and a.text() == "원본으로 되돌리기 (2개)", "F 여럿이면 '(2개)'", a.text() if a else "없음")
    orig = bk.read_bytes()
    now = V.read_bytes()
    asked = []

    def ans(role):
        def f(box):
            asked.append(box.text())
            b = next((x for x in box.buttons() if box.buttonRole(x) == role), None)
            b.click()
            return 0
        return f
    import viewer.photo_controller as PC
    real_pc = PC.run_modal
    try:
        PC.run_modal = ans(QMessageBox.ButtonRole.RejectRole)
        mw._photo_restore([str(V)])
        chk(len(asked) == 1 and "동영상" in asked[0] and V.read_bytes() == now and bk.is_file(), "F 묻고 [취소]면 그대로", str(asked))
        pb = mv.__dict__.get("_polyvid")
        pb.toggle(); pump(lambda: pb.player is not None and pb.player.position() > 100, 8)
        chk(pb.player is not None, "F 재생 중(준비)")
        PC.run_modal = ans(QMessageBox.ButtonRole.AcceptRole)
        mw._photo_restore([str(V)])
        chk(pump(lambda: not mw.__dict__.get("_photo_orig_busy"), 25), "F 끝남·잠금 풀림")
    finally:
        PC.run_modal = real_pc
    chk(V.read_bytes() == orig and not bk.exists(), "F 원본 바이트가 제자리로")
    chk(trashed == [V.name] and (trash / V.name).read_bytes() == now, "F 지금 파일은 제 이름으로 휴지통에", str(trashed))
    chk(not any(mw._crop_for(str(V), 0)) and not st.get_drawings(str(V), 0), "F 사이드카 기록 지움")
    pump(lambda: getattr(getattr(mv, "_doc", None), "info", None) is not None and mv._doc.info.width == 320, 5)
    chk(str(mv._doc.path) == str(V) and mv._doc.info.width == 320, "F 본문이 처음 크기로 다시", str(getattr(mv._doc, "info", None)))
    chk(item([str(V)]) is None, "F 되돌린 뒤에는 메뉴에 없음")
    shutil.rmtree(trash, ignore_errors=True)
finally:
    try:
        for w in QApplication.topLevelWidgets():
            w.close()
        pump(timeout=0.3)
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
