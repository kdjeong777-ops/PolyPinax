# -*- coding: utf-8 -*-
"""261211-95: 모드 아이콘 줄·지금 모드 표시 (사진 보기 SOT §4.1 '모드 아이콘 줄', 디자인 SOT §4.5 '지금 모드 표시').

사용자 지시(요약): PDF 모드 아이콘 오른쪽에 사진 모드 아이콘(누르면 그 프로그램을 별도 창으로), 사진 모드에서는 반대 ·
맨 왼쪽 아이콘으로 그 창에서 모드 바꾸기는 그대로 · 지금 모드 아이콘 밑에 은은한 빛(모양을 골라서) ·
보충 '해당 모드가 꺼져 있으면 아이콘이 안 보이는 것은 그대로'. 결정(사용자): 같은 앱 새 창 · 지금 폴더.
  A 줄 차례 [지금 모드][다른 모드][노트][명함]
  B 다른 모드 아이콘 그림 = 다른 모드 TV, 모드를 바꾸면 서로 바뀜(맨 왼쪽은 이 창에서 바꾸기 그대로)
  C 다른 모드 아이콘 → 새 창 명령줄: PDF 모드면 --photo + 지금 폴더, 사진 모드면 PDF(--photo 없음) + 지금 폴더, 폴더 없으면 모드만
  D 끈 모드 아이콘 숨김 — 사진 보기를 끄면 두 모드 아이콘 다 숨음, 노트·주소록도 사용 체크를 따름
  E 지금 모드 표시 — 맨 왼쪽 단추 아래 가운데에 강조 파랑 빛(dot·line·ring), none 이면 없음, 다른 모드 아이콘에는 없음 ·
    환경설정 '리본 메뉴' 의 '지금 모드 표시' 콤보(그림 넷) → [적용] 하면 곧바로 단추에, 저장 허용목록에 mode_mark
수정 전 코드로 실패한다(다른 모드 아이콘·mode_mark 가 없다)."""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox, QToolButton
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_mode_icons_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "모드 아이콘 261211-95", watch_ms=0, echo=False)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def spin(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def img(icon):
    return icon.pixmap(40, 40).toImage()


def blue_near_bottom(btn, dark=False):
    """단추 아래 가장자리 4px 띠 가운데에 강조 파랑 쪽 픽셀이 있나."""
    from viewer.widgets.icons import ACCENT
    t = QColor(ACCENT["play"][dark])
    im = btn.grab().toImage()
    w, h = im.width(), im.height()
    n = 0
    for y in range(max(0, h - 5), h):
        for x in range(w // 2 - 6, w // 2 + 7):
            c = im.pixelColor(x, y)
            if c.blue() > c.red() + 40 and c.blue() > 90:
                n += 1
    return n


tmp = Path(tempfile.mkdtemp(prefix="polypdf_modeicons_"))
try:
    doc = fitz.open(); doc.new_page().insert_text((60, 100), "x"); doc.save(str(tmp / "a.pdf")); doc.close()
    from viewer.app import MainWindow
    from viewer import new_window
    from viewer.widgets import icons
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.show(); QTest.qWait(200)
    mw._save_settings_now = lambda *a, **k: None
    pic = mw._prefs.setdefault("picture", {})
    pic["view_kind"] = "mixed"
    mw._photo_apply_view_kind()
    mw._prefs.setdefault("notes", {})["on"] = True
    mw._notes_prefs_changed()
    pic["bizcard_folder"] = str(tmp); pic["bizcard_on"] = True
    mw._gate_api_dependent_ui(mw._prefs)
    if mw._photo_mode:
        mw._set_photo_mode(False)
    spin(0.2)

    # ── A ──
    lay = mw._ribbon.left_fill.layout()
    names = [lay.itemAt(i).widget().objectName() for i in range(lay.count()) if lay.itemAt(i).widget() is not None]
    chk(names[:4] == ["modeToggle", "modeOther", "noteApp", "bizcardApp"], "A 줄 차례 [지금 모드][다른 모드][노트][명함]", str(names))
    other = mw._ribbon.left_fill.findChild(QToolButton, "modeOther")
    mode = mw._photo_btn

    # ── B ──
    from viewer.photo_controller import MODE_ICON_PX
    chk(other is not None and img(other.icon()) == img(icons.mode_tv_icon(True, None, MODE_ICON_PX)),
        "B PDF 모드 — 오른쪽 아이콘 = 사진 TV")
    chk(img(mode.icon()) == img(icons.mode_tv_icon(False, None, MODE_ICON_PX)), "B 맨 왼쪽 = 지금 모드(PDF) TV")
    mode.click(); spin(0.3)
    chk(mw._photo_mode, "B 맨 왼쪽을 누르면 이 창에서 사진 모드(종전 그대로)")
    chk(other is not None and img(other.icon()) == img(icons.mode_tv_icon(False, None, MODE_ICON_PX))
        and img(mode.icon()) == img(icons.mode_tv_icon(True, None, MODE_ICON_PX)), "B 사진 모드 — 왼쪽 사진 TV·오른쪽 PDF TV")

    # ── C ──
    got = []
    new_window.launch = lambda args: (got.append(list(args)), True)[1]
    mw.bookmark_tree.view_base = lambda: tmp
    if other is not None:
        other.click(); spin(0.1)
    chk(got and "--photo" not in got[-1] and "--folder" in got[-1] and got[-1][got[-1].index("--folder") + 1] == str(tmp)
        and mw._photo_mode, "C 사진 모드에서 누르면 PDF 새 창(지금 폴더)·이 창은 그대로", str(got))
    mw._set_photo_mode(False); spin(0.3)
    if other is not None:
        other.click(); spin(0.1)
    chk(len(got) > 1 and "--photo" in got[-1] and got[-1][got[-1].index("--folder") + 1] == str(tmp) and not mw._photo_mode,
        "C PDF 모드에서 누르면 사진 새 창(지금 폴더)", str(got[-1:]))
    mw.bookmark_tree.view_base = lambda: None
    if other is not None:
        other.click(); spin(0.1)
    chk(len(got) > 2 and got[-1] == [new_window.FLAG, "--photo"], "C 폴더가 없으면 모드만", str(got[-1:]))
    opts, rest = new_window.parse(got[-1])
    chk(opts is not None and opts["photo"] and not rest, "C 새 창 쪽이 읽는 명령줄")

    # ── D ──
    pic["view_kind"] = "pdf"; mw._photo_apply_view_kind(); spin(0.1)
    chk(mode.isHidden() and (other is None or other.isHidden()), "D 사진 보기를 끄면 두 모드 아이콘 다 숨음")
    pic["view_kind"] = "mixed"; mw._photo_apply_view_kind(); spin(0.1)
    chk(not mode.isHidden() and other is not None and not other.isHidden(), "D 켜면 다시 보임")
    mw._prefs["notes"]["on"] = False; mw._notes_prefs_changed()
    pic["bizcard_on"] = False; mw._gate_api_dependent_ui(mw._prefs); spin(0.1)
    chk(mw._note_btn.isHidden() and mw._bizcard_btn.isHidden(), "D 노트·주소록 사용 체크를 끄면 그 아이콘 숨음")

    # ── E ──
    from viewer.widgets import mode_mark
    chk(hasattr(mode, "set_mark") and mode.mark() == "dot", "E 기본 모양 = 빛 점")
    mw.resize(1400, 900); spin(0.2)
    d0 = blue_near_bottom(mode)
    chk(d0 > 0, "E 맨 왼쪽 단추 아래 가운데에 파란 빛", str(d0))
    chk(other is not None and blue_near_bottom(other) == 0, "E 다른 모드 아이콘에는 표시 없음")
    for k in ("line", "ring"):
        mode.set_mark(k); spin(0.05)
        chk(blue_near_bottom(mode) > 0, "E 모양 %s 도 그린다" % k)
    mode.set_mark("none"); spin(0.05)
    chk(blue_near_bottom(mode) == 0, "E none = 표시 안 함")
    from viewer.widgets import settings_dialog as sd
    d = sd.SettingsDialog(dict(mw._prefs), parent=mw, host=mw, page="view"); d.show(); QTest.qWait(30)
    cmb = getattr(d, "cmb_mode_mark", None)
    chk(cmb is not None and [cmb.itemData(i) for i in range(cmb.count())] == list(mode_mark.SHAPES)
        and all(not cmb.itemIcon(i).isNull() for i in range(cmb.count())), "E 환경설정 콤보 — 모양 넷, 항목마다 그림")
    chk(cmb is not None and d._scrolls["view"].widget().isAncestorOf(cmb), "E 콤보는 보기·넘김 쪽")
    if cmb is not None:
        cmb.setCurrentIndex(cmb.findData("ring")); QTest.qWait(10)
        chk(d.btn_apply.isEnabled(), "E 바꾸면 [적용] 켜짐")
        d.btn_apply.click(); spin(0.2)
        chk(mw._prefs.get("mode_mark") == "ring" and mode.mark() == "ring", "E [적용] 하면 곧바로 단추에", str((mw._prefs.get("mode_mark"), mode.mark())))
    d.done(0)
    import inspect
    from viewer.app import MainWindow as _MW
    src = inspect.getsource(_MW)
    chk('"mode_mark": _mode_mark_norm(' in src, "E 저장 허용목록에 mode_mark(모양 목록은 mode_mark.norm 한 곳)")
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
