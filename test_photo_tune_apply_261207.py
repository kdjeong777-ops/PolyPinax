# -*- coding: utf-8 -*-
"""사진 모드 꾸미기 줄 [다듬기] — 지금 사진의 '다듬기' 창, [적용] = 같은 이름으로 쓰고 원본은 백업 (사진 보기 SOT §4.46·§4.17 D17,
디자인 SOT §2.10, 261207-31 사용자 지시·결정).

실제 MainWindow(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3)·실제 꾸미기 줄 단추·실제 창 단추 누름(QTest).
A. PDF 모드 편집에서는 [다듬기] 단추가 안 보이고, 사진 모드 편집에서는 보인다 — 체크 오른쪽·'개체 선택' 바로 왼쪽(전자서명은 숨음)
B. 단추를 누르면 지금 사진 한 장의 창 — 제목 '다듬기', [적용] 보임, '문서로' 묶음 없음
C. 저장하지 않은 편집이 있으면 [적용] 은 알리고 멈춘다(파일·백업 그대로)
D. [적용] — 같은 이름·형식(JPEG)에 다듬은 그림(회색조, 보기 회전이 화소에), 촬영 정보(EXIF) 남고 방향 1, 원본은 `_원본`(짝 기록),
   사이드카 보기 회전 지움·꾸밈은 보이는 자리 그대로, 창은 열려 있고 [적용 되돌리기] 보임
E. 다시 [적용] — 백업한 원래 그림에서 다시 만든다(겹쳐 다듬지 않음)·백업은 한 벌
F. [적용 되돌리기] — 원래 파일·사이드카(회전·꾸밈) 그대로, 다듬은 파일은 휴지통으로(백업 자리 비움)
G. 같은 이름으로 쓸 수 없는 형식(BMP)은 [적용] 이 꺼지고 툴팁에 까닭
"""
import os, sys, tempfile, shutil, time, hashlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_tune_apply_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "사진 다듬기 적용", echo=False)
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
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


def wait_idle(dlg, timeout_s=20.0):
    return pump(lambda: not dlg.busy() and not dlg._busy, timeout_s)


def click(b):
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)


def md5(p):
    return hashlib.md5(Path(p).read_bytes()).hexdigest()


tmp = Path(tempfile.mkdtemp(prefix="polypdf_photo_tune_apply_"))
try:
    import fitz
    from PIL import Image
    a = tmp / "사진.jpg"
    im = Image.new("RGB", (300, 200), (200, 100, 50))
    ex = Image.Exif()
    ex[0x010F] = "PolyTestCam"                         # Make
    ex[0x0112] = 1                                     # 방향
    im.save(a, "JPEG", quality=95, exif=ex.tobytes())
    bmp = tmp / "그림.bmp"
    Image.new("RGB", (120, 80), (30, 160, 60)).save(bmp, "BMP")
    pdf = tmp / "문서.pdf"
    d = fitz.open(); d.new_page(width=595, height=842).insert_text((72, 100), "PAGE1"); d.save(str(pdf)); d.close()
    h0 = md5(a)
    a = str(a)

    from viewer import photo_backup as pb
    from viewer.app import MainWindow
    from viewer.widgets.image_tune_dialog import ImageTuneDialog
    mw = MainWindow(); mw._skip_save_on_close = True
    mw._confirm_close_edit = lambda: True
    mw._confirm_edit_save = lambda switching=False: "discard"
    mw.resize(1300, 900); mw.show(); pump()
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind()
    mw.open_folder(str(tmp)); pump(timeout=0.6)
    mw.open_pdfs([str(pdf)])
    from test_fixtures import wait_main_open
    wait_main_open(mw)                                 # 검사 작성 SOT §14.7.2 의 28
    mv = mw.main_view
    mw.bookmark_tree.btn_edit.setChecked(True); pump(timeout=0.3)

    # A — PDF 모드
    tb = getattr(mv, "_tune_btn", None)
    chk(tb is not None and not tb.isVisibleTo(mw), "A PDF 모드 편집 — [다듬기] 단추 안 보임")
    mw.bookmark_tree.btn_edit.setChecked(False); pump(timeout=0.2)
    mw._set_photo_mode(True); pump(timeout=0.5)
    # 사이드카 — 보기 회전 90·선 하나(회전 0 판 쪽 비율)
    st = mw._meta_store_for(a)
    stroke = {"points": [[0.1, 0.2], [0.3, 0.4]], "color": "#ff0000", "width": 2.0}
    st.set_photo_rotation(a, 90)
    st.set_drawings(a, 0, [stroke])
    st.save(); pump(timeout=0.3)
    mw._on_bookmark_activated(a, 0); pump(timeout=0.8)
    mv = mw.main_view
    chk(getattr(mv._doc, "is_photo", False), "준비 — 사진 본문")
    mw.bookmark_tree.btn_edit.setChecked(True); pump(timeout=0.3)
    tb = getattr(mv, "_tune_btn", None)
    bx = lambda w: w.mapTo(mw, w.rect().topLeft()).x()
    chk(tb is not None and tb.isVisibleTo(mw), "A 사진 모드 편집 — [다듬기] 단추 보임")
    if tb is not None:
        chk(bx(mv._check_btn) < bx(tb) < bx(mv._draw_select_btn) and not mv.btn_sign.isVisibleTo(mw)
            and bx(mv._draw_select_btn) - (bx(tb) + tb.width()) < 12,
            "A 자리 — 체크 오른쪽·'개체 선택' 바로 왼쪽(전자서명 숨음)", "%s %s %s" % (bx(mv._check_btn), bx(tb), bx(mv._draw_select_btn)))
    expect = mw._photo_deco_in(a, [stroke])            # 지금 보이는 자리(돌린 판) — [적용] 뒤 새 판의 꾸밈

    box = {}
    _orig_exec = ImageTuneDialog.exec

    def scen(dlg):
        dlg.show(); wait_idle(dlg)
        try:
            box["title"] = dlg.windowTitle()
            box["paths"] = list(dlg._paths)
            box["apply_vis"] = dlg.btn_apply.isVisible()
            box["nodoc"] = not dlg.doc_buttons
            # C — 저장하지 않은 편집
            dlg.rb_none.click(); dlg.cmb_gray.setCurrentIndex(1); wait_idle(dlg)
            mw._edit_dirty = True
            n0 = len(guard.seen)
            click(dlg.btn_apply); wait_idle(dlg)
            box["dirty"] = (md5(a), (Path(a).parent / pb.BACKUP_DIRNAME).exists(), len(guard.seen) > n0)
            mw._edit_dirty = False
            # D
            click(dlg.btn_apply); wait_idle(dlg)
            pump(lambda: not mw.__dict__.get("_photo_orig_busy"), 10)
            with Image.open(a) as o:
                box["d_fmt"] = o.format
                box["d_size"] = o.size
                px = o.convert("RGB").getpixel((50, 50))
                box["d_gray"] = abs(px[0] - px[2]) < 6
                exf = o.getexif()
                box["d_exif"] = (exf.get(0x010F), exf.get(0x0112))
            bk = pb.find_backup(a)
            box["d_bk"] = (bk, md5(bk) if bk and Path(bk).exists() else None)
            box["d_meta"] = (st.photo_rotation(a), st.get_drawings(a, 0))
            box["d_open"] = (dlg.isVisible(), dlg.btn_undo.isVisible(), dlg.lb_status.text())
            # E — 다시 [적용](흑백 끄고 밝기만): 백업한 원래 그림에서
            dlg.cmb_gray.setCurrentIndex(0); dlg.sl_bri.setValue(20); wait_idle(dlg)
            click(dlg.btn_apply); wait_idle(dlg)
            pump(lambda: not mw.__dict__.get("_photo_orig_busy"), 10)
            with Image.open(a) as o:
                px = o.convert("RGB").getpixel((50, 50))
                box["e_color"] = px[0] - px[2] > 60
            bdir = Path(a).parent / pb.BACKUP_DIRNAME
            box["e_bk"] = sorted(p.name for p in bdir.iterdir() if not p.name.startswith("."))
            # F — 되돌리기
            click(dlg.btn_undo); wait_idle(dlg)
            pump(lambda: not mw.__dict__.get("_photo_orig_busy"), 10)
            box["f"] = (md5(a), pb.find_backup(a), st.photo_rotation(a), st.get_drawings(a, 0), dlg.btn_undo.isVisible())
        finally:
            dlg.hide()
        return 0
    ImageTuneDialog.exec = scen
    try:
        if tb is not None:
            click(tb); pump(timeout=0.3)
    finally:
        ImageTuneDialog.exec = _orig_exec

    chk(box.get("title") == "다듬기" and box.get("paths") == [a], "B 지금 사진 한 장의 '다듬기' 창", "%s %s" % (box.get("title"), box.get("paths")))
    chk(box.get("apply_vis") and box.get("nodoc"), "B [적용] 보임·'문서로' 묶음 없음")
    dr = box.get("dirty") or (None, True, False)
    chk(dr[0] == h0 and not dr[1] and dr[2], "C 저장 안 한 편집 — 알리고 멈춤(파일·백업 그대로)", str(dr))
    chk(box.get("d_fmt") == "JPEG" and box.get("d_size") == (200, 300) and box.get("d_gray"),
        "D 같은 이름·JPEG 에 다듬은 그림(회색조·보기 회전이 화소에)", "%s %s %s" % (box.get("d_fmt"), box.get("d_size"), box.get("d_gray")))
    chk(box.get("d_exif") == ("PolyTestCam", 1), "D 촬영 정보 남고 방향 1", str(box.get("d_exif")))
    dbk = box.get("d_bk") or (None, None)
    chk(dbk[0] and pb.BACKUP_DIRNAME in str(dbk[0]) and dbk[1] == h0, "D 원본은 _원본 백업(짝 기록으로 찾힘)", str(dbk))
    dm = box.get("d_meta") or (None, None)
    chk(dm[0] == 0, "D 사이드카 보기 회전 지움", str(dm[0]))
    got = (dm[1] or [{}])[0].get("points") if dm[1] else None
    want = expect[0].get("points") if expect else None
    chk(got is not None and want is not None and all(abs(x - y) < 1e-4 for p, q in zip(got, want) for x, y in zip(p, q)),
        "D 꾸밈은 보이는 자리 그대로 새 판으로", "%s / %s" % (got, want))
    do = box.get("d_open") or (False, False, "")
    chk(do[0] and do[1] and "1" in do[2], "D 창은 열려 있고 [적용 되돌리기]·결과 알림", str(do))
    chk(box.get("e_color"), "E 다시 [적용] 은 백업한 원래 그림에서(회색조가 겹치지 않음)")
    chk(box.get("e_bk") == ["사진.jpg"], "E 백업은 한 벌", str(box.get("e_bk")))
    f = box.get("f") or (None,) * 5
    chk(f[0] == h0 and f[1] is None, "F [적용 되돌리기] — 원래 파일·백업 자리 비움", str(f[:2]))
    chk(f[2] == 90 and (f[3] or [{}])[0].get("points") == stroke["points"] and not f[4],
        "F 사이드카(보기 회전·꾸밈)도 [적용] 전으로·[적용 되돌리기] 숨김", str(f[2:]))

    # G — BMP
    mw._on_bookmark_activated(str(bmp), 0); pump(timeout=0.8)
    g = {}

    def scen_g(dlg):
        dlg.show(); wait_idle(dlg)
        dlg.rb_thr.click(); wait_idle(dlg)
        g["state"] = (dlg.btn_apply.isVisible(), dlg.btn_apply.isEnabled(), dlg.btn_apply.toolTip())
        dlg.hide()
        return 0
    ImageTuneDialog.exec = scen_g
    try:
        tb = mw.main_view._tune_btn
        click(tb); pump(timeout=0.3)
    finally:
        ImageTuneDialog.exec = _orig_exec
    gs = g.get("state") or (False, True, "")
    chk(gs[0] and not gs[1] and "JPEG·PNG·WebP" in gs[2], "G BMP 는 [적용] 꺼짐·툴팁에 까닭", str(gs))
    mw.close(); pump(timeout=0.2)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
