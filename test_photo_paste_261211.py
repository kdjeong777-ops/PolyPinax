# -*- coding: utf-8 -*-
"""261211-99: 사진 메뉴 '사진 붙여넣기' — 사진 복사 바로 아래, 그 사진의 폴더에 파일로, 같은 이름은 (1)·(2) (사진 보기 SOT §4.20).

사용자 지시 "옵션버튼의 사진 복사 아래에 사진 붙여넣기 추가(동일한 파일이름이 있으면 (1), (2) 등 추가)".
실제 MainWindow·실제 메뉴 채우기(`_photo_menu_fill`)·실제 클립보드(오프스크린).
  A 메뉴 자리 — 썸네일 줄·본문 모두 '사진 복사' 바로 아래
  B 앱 '사진 복사' 뒤 붙여넣기 → 원본 파일 그대로 'a (1).jpg', 한 번 더 → 'a (2).jpg' · 목록에 들어온다
  C 탐색기식 파일 URL → 그 파일 이름 그대로, 같은 이름이면 (1)
  D 그림만 → '붙여넣은 사진.png'
  E 클립보드가 비면 꺼진다
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QMimeData, QUrl
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QImage, QColor
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photopaste261211_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "사진 붙여넣기", echo=False)
import test_fixtures as _fx
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=8.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


QMessageBox.information = staticmethod(lambda *a, **k: None)
tmp = Path(tempfile.mkdtemp(prefix="polypdf_photopaste_"))
folder, other = tmp / "f", tmp / "o"
folder.mkdir(); other.mkdir()
try:
    from PIL import Image
    Image.new("RGB", (320, 200), (200, 60, 60)).save(folder / "a.jpg", "JPEG", quality=90)
    Image.new("RGB", (300, 180), (60, 160, 60)).save(folder / "c.jpg", "JPEG")
    Image.new("RGB", (120, 90), (60, 60, 200)).save(other / "b.png", "PNG")
    _fx.autotag_off()
    from viewer.app import MainWindow
    from viewer.widgets.ctx_menu import CtxMenu
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._set_photo_mode(True)
    mw.open_folder(folder)
    chk(pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == 2), "준비 — 사진 2장")
    A = str(folder / "a.jpg")
    mw._on_bookmark_activated(A, 0)
    _fx.wait_main_open(mw); pump(timeout=0.3)                            # §14.7.2 의 28
    names = lambda: sorted(p.name for p in folder.iterdir() if not p.name.startswith("~"))
    listed = lambda: sorted(Path(str(it.data(0, bt.DATA_FILE))).name for it in bt._iter_file_nodes())

    def menu_texts(where):
        m = CtxMenu(mw)
        mw._photo_menu_fill(m, [A], where, ok=True, all_paths=[A])
        return m, [a.text().split("\t")[0].replace("&", "") for a in m.actions()]

    def paste():
        m, t = menu_texts("strip")
        act = next(a for a in m.actions() if a.text().split("\t")[0].replace("&", "") == "사진 붙여넣기")
        en = act.isEnabled()
        act.trigger()
        pump(timeout=1.0)
        return en

    # A — 자리
    for where in ("strip", "body"):
        _m, t = menu_texts(where)
        i = t.index("사진 복사") if "사진 복사" in t else -9
        chk(i >= 0 and i + 1 < len(t) and t[i + 1] == "사진 붙여넣기", "A %s — 사진 복사 바로 아래" % where, str(t[max(0, i - 1):i + 3]))

    # E — 빈 클립보드
    QApplication.clipboard().clear(); pump(timeout=0.2)
    m, _t = menu_texts("strip")
    act = next((a for a in m.actions() if a.text().split("\t")[0].replace("&", "") == "사진 붙여넣기"), None)
    chk(act is not None and not act.isEnabled(), "E 클립보드가 비면 꺼진다")

    # B — 앱 사진 복사 뒤
    mw._photo_action("copy_image", [A])
    chk(pump(lambda: (lambda m: m is not None and m.hasImage())(QApplication.clipboard().mimeData()), 6), "B 준비 — 사진 복사로 클립보드에 그림")
    en = paste()
    chk(en and pump(lambda: (folder / "a (1).jpg").exists(), 5) and
        (folder / "a (1).jpg").read_bytes() == (folder / "a.jpg").read_bytes(),
        "B 원본 파일 그대로 'a (1).jpg'", str(names()))
    paste()
    chk(pump(lambda: (folder / "a (2).jpg").exists(), 5), "B 한 번 더 → 'a (2).jpg'", str(names()))
    chk(pump(lambda: "a (1).jpg" in listed() and "a (2).jpg" in listed(), 5), "B 목록에 들어온다", str(listed()))

    # C — 파일 URL
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(other / "b.png"))])
    QApplication.clipboard().setMimeData(md); pump(timeout=0.2)
    paste(); pump(lambda: (folder / "b.png").exists(), 5)
    paste(); pump(lambda: (folder / "b (1).png").exists(), 5)
    chk((folder / "b.png").exists() and (folder / "b (1).png").exists(), "C 파일 URL — 이름 그대로, 같은 이름이면 (1)", str(names()))

    # D — 그림만
    im = QImage(50, 40, QImage.Format.Format_RGB32); im.fill(QColor(10, 200, 200))
    QApplication.clipboard().setImage(im); pump(timeout=0.2)
    paste()
    chk(pump(lambda: (folder / "붙여넣은 사진.png").exists(), 5), "D 그림만 → '붙여넣은 사진.png'", str(names()))
    mw.close(); pump()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
