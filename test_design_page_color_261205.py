# -*- coding: utf-8 -*-
"""261205-33·-44·-68(사용자 지시·결정): 바탕색 — 디자인 SOT §2.26 · 발표 SOT §6.7.

검사가 만든 PDF(1쪽: 검은 글 + 빨간 사진 / 2쪽: 쪽 전체 사진 = 스캔 쪽)로:
  P1 기본(default)은 흰 종이 그대로 — 렌더가 get_pixmap 과 같다
  P2 검은색: 바탕이 어둡고 글이 밝다, 사진 자리는 원래 색, 스캔 쪽은 바뀐다 · 세피아는 바탕이 세피아 종이
  P3 렌더 캐시 키가 바탕색마다 갈린다(바꾼 뒤 옛 그림이 나오지 않는다)
  P4 스크린샷 길(render_page_png)은 바탕색과 무관하게 흰 종이
  M1 보기 탭(리본)에 '바탕색' 메뉴 단추 — 기본 동작 없음, 네 값(맨 위 자동)
  M2 메뉴에서 '검은색' → 본문 그림 바탕이 어두워지고 설정 page_color 에 남음 · '흰색' 으로 되돌림
  M3 261205-44: 기본(설정 기본값 "default")·옛 None 은 다크 테마여도 흰색, '자동' 일 때만 다크면 검은색·라이트면 흰색
  B  261205-44: PDF 우클릭 메뉴 셋(책갈피창 PDF 줄·썸네일·본문)의 보기 묶음 맨 위(2단 보기 위)에 '바탕색 ▸' — 고르면 본화면 바탕색
  J0 261205-68(점검 261205-66 J3): 발표 설정 null 이면 흰색 — 본화면이 세피아·자동이어도 이어받지 않는다
  S1 발표 띠 '바탕색' 메뉴에서 검은색 → 발표 화면 바탕이 어둡고, 설정 presentation_page_color 에 남고, 본화면 바탕색은 그대로
  S2 발표 바탕색이 검은색이면 우측 패널 링크 밑줄은 다크 짝 파랑
**수정 전 코드로 실패**(-33: viewer.page_color 가 없다 · -44: 이름 '쪽 색'·세 값·None+다크=어둡게·우클릭 메뉴에 없음 · -68: 발표 null 이 본화면 값을 이어받음).
"""
import os, re, sys, tempfile, shutil, time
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
guard = modal_guard.install(label=lambda: "바탕색", echo=False)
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
        chk(lum(px(rd, CORNER)) < 60, "P2 검은색 — 바탕이 어둡다", str(px(rd, CORNER)))
        ink = [px(rd, (x, y)) for y in range(48, 62) for x in range(50, 160)]
        chk(max(lum(c) for c in ink) > 150, "P2 검은색 — 글이 밝다", str(max(lum(c) for c in ink)))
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
        chk(lum(px(a, CORNER)) > 240 and lum(px(b, CORNER)) < 60, "P3 캐시 키가 바탕색마다 갈림(render_scaled)",
            str((px(a, CORNER), px(b, CORNER))))
        t1 = doc.render_thumbnail(0, dpi=24)
        chk(lum(px(t1, (2, 2))) < 60, "P3 썸네일도 본화면 바탕색", str(px(t1, (2, 2))))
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
        chk(act is not None and act.menu() is not None and act.text() == "바탕색", "M1 보기 메뉴에 '바탕색 ▾'",
            act.text() if act is not None else "")
        btn = None
        try:
            mw._ribbon.select("view"); spin(0.3)
            row = mw._ribbon.row("view")
            for b_ in row.findChildren(QToolButton):
                if b_.defaultAction() is act:
                    btn = b_
        except Exception:
            pass
        chk(btn is not None and btn.isVisible(), "M1 보기 탭에 '바탕색' 단추가 보임")
        if btn is not None:
            chk(btn.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup, "M1 기본 동작 없는 메뉴 단추(R1)",
                str(btn.popupMode()))
        m = act.menu() if act is not None else None
        names = [a_.objectName().rsplit("_", 1)[-1] for a_ in (m.actions() if m else []) if a_.isCheckable()]
        texts = [a_.text() for a_ in (m.actions() if m else []) if a_.isCheckable()]
        chk(names == ["auto", "default", "sepia", "dark"] and texts == ["자동", "흰색", "세피아", "검은색"],
            "M1 네 값 — 맨 위 자동·흰색·세피아·검은색", str((names, texts)))
        chk(mw._prefs.get("page_color") is None or mw._prefs.get("page_color") == "default", "준비 — 설정")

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
            "M2 '검은색' → 본문 바탕 어둡고 설정에 남음", str((body_corner(), mw._prefs.get("page_color"))))
        if m is not None:
            for a_ in m.actions():
                if a_.objectName().endswith("_default"):
                    a_.trigger()
            spin(0.4)
        chk(lum(body_corner()) > 240 and mw._prefs.get("page_color") == "default", "M2 '흰색' 으로 되돌림",
            str(body_corner()))
        # M3 (261205-44)
        _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer", "app.py"), encoding="utf-8").read()
        chk(re.search(r'^\s*"page_color":\s*"default",', _src, re.M) is not None, "M3 설정 기본값 page_color = \"default\"(흰색)")
        mw._prefs["page_color"] = None
        mw.apply_theme("dark"); spin(0.4)
        chk(PC.screen() == "default" and lum(body_corner()) > 240, "M3 옛 None + 다크 테마 → 흰색(기본은 테마 무관)",
            str((PC.screen(), body_corner())))
        mw._prefs["page_color"] = "default"
        mw.apply_theme("light"); spin(0.2); mw.apply_theme("dark"); spin(0.4)
        chk(PC.screen() == "default" and lum(body_corner()) > 240, "M3 흰색 + 다크 테마 → 흰색", str(PC.screen()))
        if m is not None:
            for a_ in m.actions():
                if a_.objectName().endswith("_auto"):
                    a_.trigger()
            spin(0.4)
        chk(mw._prefs.get("page_color") == "auto" and PC.screen() == "dark" and lum(body_corner()) < 60,
            "M3 '자동' + 다크 테마 → 검은색, 설정 auto", str((mw._prefs.get("page_color"), PC.screen())))
        mw.apply_theme("light"); spin(0.4)
        chk(PC.screen() == "default" and lum(body_corner()) > 240, "M3 '자동' + 라이트 → 흰색", str(PC.screen()))
        if m is not None:
            m._pc_sync()
            chk([a_.objectName().rsplit("_", 1)[-1] for a_ in m.actions() if a_.isChecked()] == ["auto"],
                "M3 메뉴 체크는 고른 값(자동)", "")

        # B (261205-44) — PDF 우클릭 메뉴 셋의 보기 묶음 맨 위 '바탕색 ▸'
        from PyQt6.QtWidgets import QMenu as _QMenu
        seen = {}
        _oexec = _QMenu.exec

        def _fake(self_, *a, **k):
            seen["m"] = self_
            return None

        def _view_run(menu_):
            acts = [a_ for a_ in menu_.actions() if not a_.isSeparator()]
            return [a_ for a_ in acts if a_.property("ctx_group") == "view"]

        _QMenu.exec = _fake
        try:
            menus = {}
            bt = mw.bookmark_tree
            it = next((n for n in bt._iter_file_nodes() if Path(str(n.data(0, bt.DATA_FILE))).name == pdf.name), None)
            if it is not None:
                bt.tree.scrollToItem(it); seen.clear()
                bt._on_tree_context_menu(bt.tree.visualItemRect(it).center()); menus["책갈피창"] = seen.get("m")
            pt = mw.page_thumbs
            it0 = pt.list.item(0)
            if it0 is not None:
                pt.list.clearSelection(); it0.setSelected(True); seen.clear()
                pt._on_list_menu(pt.list.visualItemRect(it0).center()); menus["썸네일"] = seen.get("m")
            mv = mw.main_view; seen.clear()
            mw._on_viewer_context_menu(mv.mapToGlobal(mv.rect().center())); menus["본문"] = seen.get("m")
        finally:
            _QMenu.exec = _oexec
        for nm in ("책갈피창", "썸네일", "본문"):
            mm = menus.get(nm)
            vr = _view_run(mm) if mm is not None else []
            first = vr[0] if vr else None
            ok = (first is not None and first.text().split("\t")[0] == "바탕색" and first.menu() is not None
                  and len(vr) > 1 and vr[1].text().split("\t")[0] in ("2단 보기", "1단 보기", "옆 창에 열기"))
            chk(ok, "B %s 보기 묶음 맨 위(2단 보기 위)에 '바탕색 ▸'" % nm,
                str([a_.text() for a_ in vr][:3]))
            if ok and nm == "본문":
                subs = [a_ for a_ in first.menu().actions() if a_.isCheckable()]
                chk([a_.text() for a_ in subs] == ["자동", "흰색", "세피아", "검은색"], "B 하위 = 같은 네 값",
                    str([a_.text() for a_ in subs]))
                for a_ in subs:
                    if a_.text() == "세피아":
                        a_.trigger()
                spin(0.4)
                chk(mw._prefs.get("page_color") == "sepia" and PC.screen() == "sepia", "B 우클릭 '세피아' → 본화면 바탕색·설정",
                    str((mw._prefs.get("page_color"), PC.screen())))
        mw._prefs["page_color"] = "default"
        _pcui_mod = __import__("viewer.page_color_ui", fromlist=["x"])
        _pcui_mod.apply_screen(mw); spin(0.3)

        # ---- 발표 ----
        from viewer.widgets.presentation import PresentationWindow
        # J0 261205-68(점검 261205-66 J3): 발표 바탕색은 본화면과 따로 — 설정 null 이면 흰색(본화면이 세피아·자동이어도)
        for main_pc in ("sepia", "auto"):
            mw._prefs["page_color"] = main_pc
            _pcui_mod.apply_screen(mw, dark=True); spin(0.1)
            w0 = PresentationWindow(str(pdf), 0, None, side_text_resolver=lambda p, g, done: done([], False),
                                    page_color=None)
            chk(w0._pchoice == "default" and w0._pcolor == "default",
                "J0 본화면 %s · 발표 설정 null → 발표는 흰색" % main_pc, str((w0._pchoice, w0._pcolor)))
            w0.close(); w0.deleteLater(); spin(0.1)
        mw._prefs["page_color"] = "default"
        _pcui_mod.apply_screen(mw); spin(0.2)
        w = PresentationWindow(str(pdf), 0, None, side_text_resolver=lambda p, g, done: done([], False),
                               page_color=mw._prefs.get("presentation_page_color"))
        w.pageColorChanged.connect(mw._on_present_page_color)
        w.resize(1280, 720); w.show(); spin(0.3); w._render(); spin(0.3)
        # 261211-40(발표 SOT §6.7·§6.9): 띠 '바탕색' 단추 → 톱니 메뉴 맨 위 '바탕색 설정 ▸'
        _gm = w._build_settings_menu()
        _first = [a_ for a_ in _gm.actions() if not a_.isSeparator()][:1]
        tb = _first[0] if _first and _first[0].menu() is not None and _first[0].text() == "바탕색 설정" else None
        chk(tb is not None, "S1 발표 톱니 메뉴 맨 위 '바탕색 설정' 하위 메뉴",
            [a_.text() for a_ in _first])
        pm0 = w._render_cropped(96, 0).toImage()
        chk(lum((pm0.pixelColor(5, 5).red(), pm0.pixelColor(5, 5).green(), pm0.pixelColor(5, 5).blue())) > 240,
            "S1 준비 — 처음은 발표 기본 흰색(설정 null)")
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
        chk(PC.screen() == "default" and lum(body_corner()) > 240, "S1 본화면 바탕색은 그대로", str(PC.screen()))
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
sys.stdout.flush(); os._exit(1 if fails else 0)
