# -*- coding: utf-8 -*-
"""261205-33(사용자 지시·결정): 쪽 색 — 디자인 SOT §2.26 · 발표 SOT §6.7.

검사가 만든 PDF(1쪽: 검은 글 + 빨간 사진 / 2쪽: 쪽 전체 사진 = 스캔 쪽)로:
  P1 기본(default)은 흰 종이 그대로 — 렌더가 get_pixmap 과 같다
  P2 어둡게: 바탕이 어둡고 글이 밝다, 사진 자리는 원래 색, 스캔 쪽은 바뀐다 · 세피아는 바탕이 세피아 종이
  P3 렌더 캐시 키가 쪽 색마다 갈린다(바꾼 뒤 옛 그림이 나오지 않는다)
  P4 스크린샷 길(render_page_png)은 쪽 색과 무관하게 흰 종이
  M1 보기 탭(리본)에 '쪽 색' 메뉴 단추 — 기본 동작 없음, 세 값
  M2 메뉴에서 '어둡게' → 본문 그림 바탕이 어두워지고 설정 page_color 에 남음 · '기본' 으로 되돌림
  M3 page_color 가 None(고르기 전)이면 테마 다크에서 어둡게, 라이트에서 기본
  S1 발표 띠 '쪽 색' 메뉴에서 어둡게 → 발표 화면 바탕이 어둡고, 설정 presentation_page_color 에 남고, 본화면 쪽 색은 그대로
  S2 발표 쪽 색이 어둡게면 우측 패널 링크 밑줄은 다크 짝 파랑
**수정 전 코드로 실패**(viewer.page_color 가 없다).
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261205pc")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard                       # 검사 작성 SOT §14.7.2 의 6: 모달은 닫는다
guard = modal_guard.install(label=lambda: "쪽 색", echo=False)
QCoreApplication.setApplicationName("polypdf_pagecolor261205_%d" % os.getpid())
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def lum(rgb):
    return sum(rgb[:3]) / 3.0


root = Path(tempfile.mkdtemp(prefix="pagecolor261205_"))
try:
    pdf = root / "doc.pdf"
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    for k in range(20):
        pg.insert_text((50, 60 + k * 22), "Sample line %02d" % k, fontsize=14)
    red = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
    red.set_rect(red.irect, (210, 30, 30))
    pg.insert_image(fitz.Rect(300, 300, 450, 450), pixmap=red)
    pg2 = d.new_page(width=595, height=842)
    scan = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 80), False)
    scan.set_rect(scan.irect, (250, 250, 250))
    pg2.insert_image(pg2.rect, pixmap=scan)
    d.save(str(pdf)); d.close()

    try:
        from viewer import page_color as PC
    except Exception as e:
        PC = None
        chk(False, "준비 — viewer.page_color 모듈", repr(e))
    from viewer.pdf_doc import PdfDocument

    if PC is not None:
        dpi = 72
        z = dpi / 72.0
        # 쪽 좌표 → 72dpi 픽셀
        CORNER, IMG = (8, 8), (375, 375)
        doc = PdfDocument(str(pdf))
        raw = fitz.open(str(pdf)).load_page(0).get_pixmap(matrix=fitz.Matrix(z, z), alpha=False, colorspace=fitz.csRGB)

        def px(rp, xy):
            x, y = xy
            i = (y * rp.width + x) * 3
            return tuple(rp.samples[i:i + 3])

        # P1
        PC.set_screen("default")
        doc.page_color = None
        r0 = doc.render(0, dpi=dpi, cache=False)
        chk(bytes(r0.samples) == bytes(raw.samples), "P1 기본은 흰 종이 그대로(get_pixmap 과 같음)")
        # P2
        doc.page_color = "dark"
        rd = doc.render(0, dpi=dpi)
        chk(lum(px(rd, CORNER)) < 60, "P2 어둡게 — 바탕이 어둡다", str(px(rd, CORNER)))
        ink = [px(rd, (x, y)) for y in range(48, 62) for x in range(50, 160)]
        chk(max(lum(c) for c in ink) > 150, "P2 어둡게 — 글이 밝다", str(max(lum(c) for c in ink)))
        chk(px(rd, IMG) == (210, 30, 30), "P2 사진 자리는 원래 색", str(px(rd, IMG)))
        rs = doc.render(1, dpi=dpi)
        chk(lum(px(rs, (300, 400))) < 60, "P2 스캔 쪽(쪽 전체 사진)은 함께 바뀐다", str(px(rs, (300, 400))))
        doc.page_color = "sepia"
        rp_ = doc.render(0, dpi=dpi)
        c = px(rp_, CORNER)
        chk(c[0] > c[2] + 15 and lum(c) > 180, "P2 세피아 — 바탕이 누런 종이", str(c))
        # P3
        doc.page_color = None
        PC.set_screen("default")
        a = doc.render_scaled(0, 1.0)
        PC.set_screen("dark")
        b = doc.render_scaled(0, 1.0)
        chk(lum(px(a, CORNER)) > 240 and lum(px(b, CORNER)) < 60, "P3 캐시 키가 쪽 색마다 갈림(render_scaled)",
            str((px(a, CORNER), px(b, CORNER))))
        t1 = doc.render_thumbnail(0, dpi=24)
        chk(lum(px(t1, (2, 2))) < 60, "P3 썸네일도 본화면 쪽 색", str(px(t1, (2, 2))))
        # P4
        from viewer import screenshot as SS
        (root / "shot").mkdir(exist_ok=True)
        png = SS.render_page_png(str(pdf), 0, dpi=72, folder=root / "shot")
        sp = fitz.Pixmap(str(png))
        chk(lum(sp.pixel(8, 8)) > 240, "P4 스크린샷 길은 흰 종이", str(sp.pixel(8, 8)))
        PC.set_screen("default")
        doc.close()

        # ---- 본화면 ----
        from viewer.app import MainWindow
        mw = MainWindow(); mw.show(); spin(0.3)
        mw.apply_theme("light"); spin(0.1)
        mw._prefs["page_color"] = None
        mw.open_pdf(pdf)
        from test_fixtures import wait_main_open   # 검사 작성 SOT §14.7.2 의 28
        wait_main_open(mw); spin(0.3)
        act = getattr(mw, "_page_color_act", None)
        chk(act is not None and act.menu() is not None, "M1 보기 메뉴에 '쪽 색 ▾'")
        btn = None
        try:
            mw._ribbon.select("view"); spin(0.3)
            row = mw._ribbon.row("view")
            for b_ in row.findChildren(QToolButton):
                if b_.defaultAction() is act:
                    btn = b_
        except Exception:
            pass
        chk(btn is not None and btn.isVisible(), "M1 보기 탭에 '쪽 색' 단추가 보임")
        if btn is not None:
            chk(btn.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup, "M1 기본 동작 없는 메뉴 단추(R1)",
                str(btn.popupMode()))
        m = act.menu() if act is not None else None
        names = sorted(a_.objectName() for a_ in (m.actions() if m else []) if a_.isCheckable())
        chk(len(names) == 3, "M1 세 값(기본·세피아·어둡게)", str(names))

        def body_corner():
            it = mw.main_view._page_item
            img = it.pixmap().toImage()
            col = img.pixelColor(6, 6)
            return (col.red(), col.green(), col.blue())

        chk(lum(body_corner()) > 240, "M2 준비 — 라이트·고르기 전은 흰 종이", str(body_corner()))
        if m is not None:
            for a_ in m.actions():
                if a_.objectName().endswith("_dark"):
                    a_.trigger()
            spin(0.4)
        chk(lum(body_corner()) < 60 and mw._prefs.get("page_color") == "dark",
            "M2 '어둡게' → 본문 바탕 어둡고 설정에 남음", str((body_corner(), mw._prefs.get("page_color"))))
        if m is not None:
            for a_ in m.actions():
                if a_.objectName().endswith("_default"):
                    a_.trigger()
            spin(0.4)
        chk(lum(body_corner()) > 240 and mw._prefs.get("page_color") == "default", "M2 '기본' 으로 되돌림",
            str(body_corner()))
        # M3
        mw._prefs["page_color"] = None
        mw.apply_theme("dark"); spin(0.4)
        chk(PC.screen() == "dark" and lum(body_corner()) < 60, "M3 고르기 전 + 다크 테마 → 어둡게",
            str((PC.screen(), body_corner())))
        mw.apply_theme("light"); spin(0.4)
        chk(PC.screen() == "default" and lum(body_corner()) > 240, "M3 고르기 전 + 라이트 → 기본",
            str((PC.screen(), body_corner())))

        # ---- 발표 ----
        from viewer.widgets.presentation import PresentationWindow
        w = PresentationWindow(str(pdf), 0, None, side_text_resolver=lambda p, g, done: done([], False),
                               page_color=mw._prefs.get("presentation_page_color"))
        w.pageColorChanged.connect(mw._on_present_page_color)
        w.resize(1280, 720); w.show(); spin(0.3); w._render(); spin(0.3)
        tb = getattr(w, "_tb_pcolor", None)
        chk(tb is not None and tb.menu() is not None, "S1 발표 띠에 '쪽 색' 메뉴 단추")
        pm0 = w._render_cropped(96, 0).toImage()
        chk(lum((pm0.pixelColor(5, 5).red(), pm0.pixelColor(5, 5).green(), pm0.pixelColor(5, 5).blue())) > 240,
            "S1 준비 — 처음은 본화면 쪽 색(기본)")
        if tb is not None:
            for a_ in tb.menu().actions():
                if a_.objectName().endswith("_dark"):
                    a_.trigger()
            spin(0.3)
        pm1 = w._render_cropped(96, 0).toImage()
        c1 = pm1.pixelColor(5, 5)
        chk(lum((c1.red(), c1.green(), c1.blue())) < 60, "S1 발표 화면 바탕이 어두움", str((c1.red(), c1.green(), c1.blue())))
        chk(mw._prefs.get("presentation_page_color") == "dark", "S1 설정 presentation_page_color 에 남음",
            str(mw._prefs.get("presentation_page_color")))
        chk(PC.screen() == "default" and lum(body_corner()) > 240, "S1 본화면 쪽 색은 그대로", str(PC.screen()))
        # S2
        from viewer.theme import LINK_BLUE_ON_DARK
        got = []

        class _P:
            def save(self): pass
            def restore(self): pass
            def setPen(self, pen): got.append(pen.color().name())
            def setClipRect(self, *a): pass
            def setClipping(self, *a): pass
            def drawLine(self, *a): pass
        from PyQt6.QtCore import QRectF
        w._side_mark_rects = lambda: [((QRectF(10, 10, 100, 20)), QRectF(0, 0, 500, 500))]
        try:
            w._paint_side_mark(_P())
        except Exception as e:
            got.append("err " + repr(e))
        chk(bool(got) and got[0].lower() == LINK_BLUE_ON_DARK.lower(), "S2 어두운 쪽 위 링크 밑줄은 다크 짝 파랑", str(got))
        w.close(); spin(0.2)
        mw.close(); spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.exit(1 if fails else 0)
