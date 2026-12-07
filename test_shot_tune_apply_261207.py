# -*- coding: utf-8 -*-
"""캡처창 '다듬기' 창 — 아래 단추 줄 [적용]·[클립보드로 복사]·[새 파일로 저장]·[닫기], 형식은 저장 때 (스크린샷 SOT §4.1·사진 보기 SOT §4.46·
디자인 SOT §2.22, 261207-23 사용자 지시·결정).

실제 MainWindow(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3)의 실제 캡처창과 실제 단추 누름(QTest).
A. 단추 줄 차례 — 오른쪽 [적용] [클립보드로 복사] [새 파일로 저장], BAR_GAP 떼어 [닫기] · 형식 칸·'그림으로 저장' 묶음 없음 ·
   바꿀 설정이 없으면 [적용] 꺼짐 · [적용 되돌리기] 숨김
B. [적용] — 캡처창의 같은 자리 컷이 새 PNG(투명)로, 이름 글 그대로, 원본 PDF 메타 뗌, 원래 PNG 그대로, 창은 열려 있음 →
   [적용 되돌리기] 로 원래 PNG·메타
C. [클립보드로 복사] — 클립보드 그림 + 원래 컷 바로 오른쪽에 새 컷('<이름> 다듬기'), 원래 컷 그대로
D. 한 장 [새 파일로 저장] — 저장 창 파일 형식 칸으로 형식(투명이면 JPEG 칸 없음), 확장자 없는 이름 + WebP 칸 → .webp
E. 여러 장 [새 파일로 저장] — 단추 아래 형식 메뉴(실제 키로 JPEG) → 폴더에 장마다 .jpg
F. 사진 '변환' 창에는 [적용] 없음
G. 여러 장 [적용] 중 일부 실패 — 알림에 바꾼 수·'못 한 {m}개'(261207-26, 디자인 SOT §2.7 ④), 못 한 컷은 그대로
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QFileDialog, QGroupBox
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_shot_tune_apply_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "다듬기 적용", echo=False)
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


def wait_idle(dlg, timeout_s=15.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout_s:
        QApplication.processEvents()
        if not dlg.busy():
            return True
        time.sleep(0.01)
    return False


def click(b):
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_shot_tune_apply_"))
out = tmp / "out"
out.mkdir()
_gs, _gd = QFileDialog.getSaveFileName, QFileDialog.getExistingDirectory
try:
    from PIL import Image, ImageDraw
    shots = []
    for name in ("컷1.png", "컷2.png"):
        im = Image.new("RGBA", (300, 200), (255, 255, 255, 255))
        ImageDraw.Draw(im).rectangle((100, 60, 200, 140), fill=(10, 10, 10, 255))
        im.save(tmp / name, "PNG")
        shots.append(str(tmp / name))
    raw = {s: Path(s).read_bytes() for s in shots}
    from viewer.app import MainWindow
    from viewer.widgets import image_tune_dialog as itd
    from viewer.widgets.image_tune_dialog import ImageTuneDialog
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1300, 900); mw.show(); pump()
    strip = mw.shot_strip
    for s in shots:
        strip.add_item(s, kind="image", label=Path(s).stem, src_pdf=str(tmp / "원본.pdf"), src_page=3, prepend=False)
    pump(lambda: strip.list.count() == 2)
    L = strip.list
    c1 = shots[0]

    _orig = ImageTuneDialog.exec
    box = {}

    def run(paths, fn):
        def scen(dlg):
            dlg.show()
            wait_idle(dlg)
            try:
                fn(dlg)
            finally:
                dlg.hide()
            return 0
        ImageTuneDialog.exec = scen
        try:
            mw._shot_tune(paths)
        finally:
            ImageTuneDialog.exec = _orig

    # A·B·C — 한 창에서
    def abc(dlg):
        bx = lambda b: b.mapTo(dlg, b.rect().topLeft()).x()
        order = [dlg.btn_apply, dlg.btn_copy, dlg.btn_save, dlg.btn_close]
        xs = [bx(b) for b in order]
        box["order"] = xs == sorted(xs) and all(b.isVisible() for b in order)
        box["gap"] = bx(dlg.btn_close) - (bx(dlg.btn_save) + dlg.btn_save.width())
        box["nofmt"] = not hasattr(dlg, "cmb_fmt") and not any(g.title() == "그림으로 저장" for g in dlg.findChildren(QGroupBox))
        box["off0"] = not dlg.btn_apply.isEnabled() and not dlg.btn_undo.isVisible()
        box["nodef"] = not any(b.autoDefault() or b.isDefault() for b in order)
        click(dlg.rb_thr); wait_idle(dlg)
        box["on1"] = dlg.btn_apply.isEnabled()
        # B
        click(dlg.btn_apply); wait_idle(dlg)
        pump(lambda: L.item(0).data(strip.DATA_PATH) != c1, timeout=5)
        it0 = L.item(0)
        box["new"] = it0.data(strip.DATA_PATH)
        box["label"] = it0.data(strip.DATA_LABEL)
        box["meta"] = it0.data(strip.DATA_SRC_PDF)
        box["open"] = dlg.isVisible()
        box["undo_vis"] = dlg.btn_undo.isVisible()
        box["status"] = dlg.lb_status.text()
        # C — 복사(원래 컷 오른쪽에 새 컷)
        QApplication.clipboard().clear()
        click(dlg.btn_copy); wait_idle(dlg)
        pump(lambda: L.count() == 3, timeout=5)
        box["after_copy"] = [(L.item(r).data(strip.DATA_PATH), L.item(r).data(strip.DATA_LABEL)) for r in range(L.count())]
        pump(timeout=0.3)
        md = QApplication.clipboard().mimeData()
        box["clip"] = md is not None and md.hasImage()
        # B 되돌리기
        click(dlg.btn_undo); pump(timeout=0.2)
        box["undone"] = (L.item(0).data(strip.DATA_PATH), L.item(0).data(strip.DATA_SRC_PDF), dlg.btn_undo.isVisible())

    run([c1], abc)
    chk(box.get("order"), "A 아래 줄 차례 — [적용] [클립보드로 복사] [새 파일로 저장] … [닫기]")
    chk((box.get("gap") or 0) >= itd.BAR_GAP, "A [닫기] 는 BAR_GAP 떼어", str(box.get("gap")))
    chk(box.get("nofmt"), "A 형식 칸·'그림으로 저장' 묶음 없음")
    chk(box.get("off0"), "A 바꿀 설정이 없으면 [적용] 꺼짐·[적용 되돌리기] 숨김")
    chk(box.get("nodef"), "A 아래 단추는 기본 단추가 아님(Enter 규칙)")
    chk(box.get("on1"), "A 바탕 지우기를 켜면 [적용] 켜짐")
    new = box.get("new") or ""
    chk(new.endswith(itd.TUNE_SUFFIX + ".png") and Path(new).exists(), "B [적용] — 같은 자리 컷이 새 PNG", new)
    chk(box.get("label") == "컷1" and box.get("meta") in (None, ""), "B 이름 글 그대로·원본 PDF 메타 뗌", "%s %s" % (box.get("label"), box.get("meta")))
    if Path(new).exists():
        with Image.open(new) as o:
            o = o.convert("RGBA")
            chk(o.getpixel((5, 5))[3] == 0 and o.getpixel((150, 100))[3] == 255, "B 새 컷은 다듬은 그림(바탕 투명)")
    chk(Path(c1).read_bytes() == raw[c1], "B 원래 PNG 는 덮지 않음")
    chk(box.get("open") and box.get("undo_vis"), "B 창은 열려 있고 [적용 되돌리기] 보임")
    chk("1" in (box.get("status") or ""), "B 결과 한 번 알림", str(box.get("status")))
    ac = box.get("after_copy") or []
    chk(len(ac) == 3 and ac[0][0] == new and ac[1][1] == "컷1 다듬기" and ac[1][0] != new
        and ac[1][0].endswith(".png") and ac[2][0] == shots[1], "C [클립보드로 복사] — 원래 컷 바로 오른쪽에 새 컷", str(ac))
    chk(box.get("clip"), "C 클립보드에 그림")
    chk(box.get("undone") == (c1, str(tmp / "원본.pdf"), False), "B [적용 되돌리기] — 원래 PNG·메타로", str(box.get("undone")))

    # D — 한 장 저장: 저장 창 파일 형식 칸
    seenf = {}

    def fake_save(*a, **k):
        seenf["filter"] = a[3] if len(a) > 3 else k.get("filter")
        return str(out / "한장"), "WebP (*.webp)"
    QFileDialog.getSaveFileName = staticmethod(fake_save)

    def d(dlg):
        click(dlg.rb_thr); wait_idle(dlg)
        click(dlg.btn_save); wait_idle(dlg, 20)
    run([c1], d)
    chk("JPEG" not in (seenf.get("filter") or "JPEG") and "PNG" in seenf.get("filter", ""), "D 투명이면 저장 창 형식 칸에 JPEG 없음", str(seenf.get("filter")))
    chk((out / "한장.webp").exists(), "D 형식 칸 WebP → .webp", str(os.listdir(out)))

    # E — 여러 장: 형식 메뉴(실제 키)
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(out))
    menu_seen = {}

    def press_menu():
        m = QApplication.activePopupWidget()
        menu_seen["items"] = [(a.text(), a.isEnabled()) for a in m.actions()] if m else None
        if m is None:
            return
        for _ in range(3):
            QTest.keyClick(m, Qt.Key.Key_Down)
        QTest.keyClick(m, Qt.Key.Key_Return)

    def e(dlg):
        click(dlg.rb_none); wait_idle(dlg)
        QTimer.singleShot(300, press_menu)
        click(dlg.btn_save); wait_idle(dlg, 20)
    run(shots, e)
    chk(menu_seen.get("items") == [("PNG", True), ("WebP", True), ("JPEG", True)], "E 여러 장 — 단추 아래 형식 메뉴", str(menu_seen.get("items")))
    chk((out / "컷1.jpg").exists() and (out / "컷2.jpg").exists(), "E 메뉴에서 JPEG → 폴더에 장마다 .jpg", str(os.listdir(out)))

    # G — 261207-26(디자인 SOT §2.7 ④, 점검 261207-24 U6): 여러 장 [적용] 중 일부 실패 → '바꾼 n · 못 한 m' 한 번에
    bad = tmp / "깨진.png"
    bad.write_bytes(b"not a png")
    strip.add_item(str(bad), kind="image", label="깨진", prepend=False)
    pump(lambda: strip.index_of_path(str(bad)) >= 0)

    def g(dlg):
        click(dlg.rb_thr); wait_idle(dlg)
        click(dlg.btn_apply); wait_idle(dlg, 20)
        box["g_status"] = dlg.lb_status.text()
        box["g_paths"] = (L.item(strip.index_of_path(str(bad))).data(strip.DATA_PATH) if strip.index_of_path(str(bad)) >= 0 else None)
        click(dlg.btn_undo); pump(timeout=0.2)
    run([shots[1], str(bad)], g)
    gs = box.get("g_status") or ""
    chk("1개를 바꿨습니다" in gs and "못 한 1개" in gs, "G 일부 실패 — 바꾼 수·못 한 수를 한 번에", gs)
    chk(box.get("g_paths") == str(bad), "G 못 한 컷은 캡처창에 그대로", str(box.get("g_paths")))

    # F — 사진 '변환' 창
    dlg = ImageTuneDialog(mw, [c1], kind="photo")
    dlg.show(); wait_idle(dlg)
    chk(not dlg.btn_apply.isVisible() and dlg.btn_copy.isVisible() and dlg.btn_save.isVisible(), "F 사진 '변환' 에는 [적용] 없음")
    dlg.reject()
    mw.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    QFileDialog.getSaveFileName, QFileDialog.getExistingDirectory = _gs, _gd
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
