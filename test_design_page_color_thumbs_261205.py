# -*- coding: utf-8 -*-
"""261205-42(점검 261205-39 M8): 바탕색을 바꾼 뒤 썸네일이 옛 색으로 남지 않는다 — 디자인 SOT §2.26 '썸네일 목록'.

  T1 배경 썸네일이 옛 바탕색으로 그린 뒤(바꾸는 사이) 넘어와도 빈 칸에 들어가지 않고, 새 색으로 다시 그린 그림이 들어간다
  T2 본문이 넘긴 표지 그림(`_seed_pix`, 옛 색)은 바탕색을 바꾸면 버린다
실제 길: 배경 스레드(`ThumbRenderer`)가 진짜로 그리고, 바꾸기는 `page_color_ui.apply_screen`.
**수정 전 코드로 실패**(T1 첫 쪽 썸네일이 흰 종이로 남음, T2 `_seed_pix` 가 남음).
"""
import os, sys, time, tempfile, shutil, threading, types
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261205pct")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QPixmap, QColor
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard                       # 검사 작성 SOT §14.7.2 의 6
modal_guard.install(label=lambda: "바탕색 썸네일", echo=False)
QCoreApplication.setApplicationName("polypdf_pcthumbs261205_%d" % os.getpid())
fails = []
MAIN = threading.get_ident()


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def wait(cond, sec=10.0):
    t0 = time.time()
    while time.time() - t0 < sec:
        if cond():
            return True
        app.processEvents(); time.sleep(0.01)
    return cond()


def icon_lum(pt, page):
    """그 쪽 썸네일 아이콘 가운데 띠의 밝기(0~255), 아이콘이 없으면 None."""
    it = pt.list.item(pt.row_of_page(page))
    if it is None or it.icon().isNull():
        return None
    sz = it.icon().availableSizes()
    pm = it.icon().pixmap(sz[0] if sz else pt.list.iconSize())
    img = pm.toImage()
    w, h = img.width(), img.height()
    vals = []
    for fx in (0.3, 0.5, 0.7):
        for fy in (0.75, 0.85):
            c = QColor(img.pixel(int(w * fx), int(h * fy)))
            vals.append((c.red() + c.green() + c.blue()) / 3.0)
    return sum(vals) / len(vals)


root = Path(tempfile.mkdtemp(prefix="pcthumbs261205_"))
try:
    pdf = root / "doc.pdf"
    d = fitz.open()
    for k in range(3):
        p = d.new_page(width=595, height=842)
        p.insert_text((50, 60), "page %d" % (k + 1), fontsize=14)
    d.save(str(pdf)); d.close()

    from viewer import page_color as PC
    from viewer import page_color_ui as PCUI
    from viewer.pdf_doc import PdfDocument
    from viewer.widgets.thumbs_list import PageThumbs
    PC.set_screen("default")

    # 배경 스레드의 첫 쪽 그리기를 '그린 뒤 넘기기 전' 에 붙든다 — 그 사이 바탕색을 바꾼다(경합을 그대로 만든다)
    orig = PdfDocument.render_thumbnail
    gate = {"armed": True, "held": threading.Event(), "go": threading.Event()}

    def held_render(self, page_index, dpi=48):
        rp = orig(self, page_index, dpi=dpi)
        if threading.get_ident() != MAIN and gate["armed"] and int(page_index) == 0:
            gate["armed"] = False
            gate["held"].set()
            gate["go"].wait(10)
        return rp
    PdfDocument.render_thumbnail = held_render

    pt = PageThumbs(); pt.resize(260, 900); pt.show()
    pt.load_document(str(pdf))
    chk(wait(lambda: gate["held"].is_set()), "준비 — 배경이 첫 쪽을 (흰 종이로) 그림")
    win = types.SimpleNamespace(_prefs={"page_color": "dark"}, _mv=[], page_thumbs=pt, page_thumbs_right=None)
    PCUI.apply_screen(win, dark=False)
    chk(PC.screen() == "dark", "준비 — 바탕색이 검은색")
    gate["go"].set()
    import test_fixtures
    spin(0.3)
    test_fixtures.wait_thumbs(pt)
    wait(lambda: all(icon_lum(pt, k) is not None for k in range(3)), 8)
    spin(0.3)
    lums = [icon_lum(pt, k) for k in range(3)]
    print("  밝기", lums)
    chk(all(v is not None for v in lums), "T1 세 쪽 썸네일이 모두 참", str(lums))
    chk(lums[0] is not None and lums[0] < 100, "T1 바꾸는 사이 그린 첫 쪽도 어두운 바탕(옛 흰 그림이 들어가지 않음)", str(lums))
    chk(all(v is not None and v < 100 for v in lums[1:]), "T1 나머지 쪽도 어두운 바탕", str(lums))
    PdfDocument.render_thumbnail = orig

    # T2 — 본문이 넘긴 표지 그림은 바탕색을 바꾸면 버린다
    pm = QPixmap(40, 56); pm.fill(QColor("white"))
    pt.seed_page(0, pm)
    chk(bool(pt._seed_pix), "준비 — 표지 그림을 받음")
    win._prefs["page_color"] = "sepia"
    PCUI.apply_screen(win, dark=False)
    chk(not pt._seed_pix, "T2 바탕색을 바꾸면 옛 색 표지 그림을 버림")
    PC.set_screen("default")
    pt._bg.set_document(None)
    spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("실패 %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
