# -*- coding: utf-8 -*-
"""261201-2(화면 디자인 SOT §2.9.2 '글 칸 표준 메뉴와 우클릭 줄의 빠진 키'): 키가 같은 일을 하는 메뉴 줄에 키 칸.

A. 글 칸 표준 메뉴(검색 칸·책갈피창 찾기 칸·텍스트 창 편집기) — 실제 우클릭으로 뜬 메뉴의 되돌리기·다시 실행·잘라내기·복사·붙여넣기·삭제·모두 선택에
   키 칸(Ctrl+Z·Ctrl+Y·Ctrl+X·Ctrl+C·Ctrl+V·Del·Ctrl+A). 액션 자체에는 키를 걸지 않는다(모호한 단축키 없음).
B. 그 키가 글 칸에서 실제로 일한다 — Ctrl+Z 되돌리기·Ctrl+Y 다시·Del 지우기, 창 단축키 되돌리기(edit_undo)는 불리지 않는다.
C. 본문 우클릭(편집 모드, 고른 꾸밈 없음) — '텍스트 복사' Ctrl+C(실제 Ctrl+C 가 같은 글을 클립보드에), '복사'(쪽)에는 키 없음.
D. 꾸밈을 복사한 뒤 본문 우클릭 — '붙여넣기' Ctrl+V, 실제 Ctrl+V 가 꾸밈을 붙인다 · 그림을 복사한 뒤 — '클립보드 붙여넣기' Ctrl+V·'붙여넣기' 키 없음, 실제 Ctrl+V 가 그림을 넣는다.
E. 쪽 썸네일 — 그림이 나중이면 '클립보드 붙여넣기 — …' Ctrl+V, 실제 Ctrl+V 가 그 줄과 같은 신호.
F. 서명 자리 우클릭 '지우기' Del, 실제 Del 이 자리를 지운다 · 목차 검토 표 '책갈피 삭제' Del, 실제 Del 이 행을 지운다.
G. 사진 본문 메뉴 '텍스트 복사' Ctrl+C.
종전 코드로 실패한다(표준 메뉴 되돌리기·다시·삭제와 C~G 의 줄에 키 칸이 없다).
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox, QLineEdit, QTextEdit, QWidget
from PyQt6.QtGui import QContextMenuEvent, QImage, QColor, QPixmap
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_menustdkeys261201_%d" % os.getpid())     # 검사 작성 SOT §14.7.2 의 3
import modal_guard
modal_guard.install(label=lambda: "메뉴 키 261201", watch_ms=0, echo=False)           # §14.7.2 의 6

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


seen = []


def _rows(menu, out):
    for x in menu.actions():
        if x.isSeparator():
            continue
        base, _, key = x.text().partition("\t")
        out.setdefault(base, key)
        if x.menu() is not None:
            _rows(x.menu(), out)
    return out


def fake_exec(self, *a, **k):
    seen.append(_rows(self, {}))
    return None


def key_of(R, prefix):
    for t, k in R.items():
        if t.startswith(prefix):
            return k
    return None


def std_menu(w, target=None):
    """실제 우클릭 이벤트 → Qt 가 띄운 표준 메뉴(팝업)."""
    target = target or w
    for m in [x for x in QApplication.topLevelWidgets() if isinstance(x, QMenu) and x.isVisible()]:
        m.close()
    p = QPoint(5, 5)
    QApplication.sendEvent(target, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p, target.mapToGlobal(p)))
    spin(0.1)
    ms = [x for x in QApplication.topLevelWidgets() if isinstance(x, QMenu) and x.isVisible()]
    return ms[-1] if ms else None


WANT = {"edit-undo": "Ctrl+Z", "edit-redo": "Ctrl+Y", "edit-cut": "Ctrl+X", "edit-copy": "Ctrl+C",
        "edit-paste": "Ctrl+V", "edit-delete": "Del", "select-all": "Ctrl+A"}

root = Path(tempfile.mkdtemp(prefix="menustdkeys261201_"))
_orig_exec = QMenu.exec
try:
    folder = root / "f"; folder.mkdir()
    a = folder / "a.pdf"
    d = fitz.open()
    for i in range(3):
        d.new_page(width=595, height=842).insert_text((72, 400), "Hello keys P%d" % (i + 1))
    d.set_toc([[1, "one", 1]]); d.save(str(a)); d.close()
    png = folder / "c.png"
    pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 30), False); pm.clear_with(200); pm.save(str(png)); pm = None
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1400, 900); mw.show(); mw.activateWindow(); spin(0.3)
    mw.open_folder(str(folder)); spin(0.8)
    mw._on_bookmark_activated(str(a), 0); spin(1.0)
    QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a_, **k: None)
    mw._confirm_edit_save = lambda *a_, **k: "discard"
    bt, mv, pt = mw.bookmark_tree, mw.main_view, mw.page_thumbs

    # A — 글 칸 표준 메뉴
    undo_hits = []
    mw._sc_objs["edit_undo"][1].activated.connect(lambda: undo_hits.append(1))
    fields = [("검색 칸", mw.search_bar.findChildren(QLineEdit)[0], None),
              ("책갈피창 찾기 칸", bt.search_edit, None)]
    # 261203-5: 텍스트 창 안에는 번역창(읽기 전용 QTextEdit)도 있다 — 찾기 차례에 기대지 않고 원문 칸을 바로 쓴다
    te = [mw.text_panel.edit] if isinstance(getattr(mw.text_panel, "edit", None), QTextEdit) else []
    if te:
        fields.append(("텍스트 창 편집기", te[0], te[0].viewport()))
    for name, w, tgt in fields:
        w.setFocus(); spin(0.05)
        if isinstance(w, QLineEdit):
            w.setText("abc"); w.selectAll()
        m = std_menu(w, tgt)
        chk(m is not None, "A %s — 우클릭하면 표준 메뉴가 뜬다" % name)
        if m is None:
            continue
        got = {x.objectName(): x.text().partition("\t")[2] for x in m.actions() if x.objectName() in WANT}
        for on, k in WANT.items():
            chk(got.get(on) == k, "A %s — '%s' 키 칸 %s" % (name, on, k), repr(got.get(on)))
        chk(all(x.shortcut().isEmpty() for x in m.actions()), "A %s — 액션에 키를 걸지 않는다(글만)" % name)
        m.close(); spin(0.05)

    # B — 그 키가 글 칸에서 일한다
    le = mw.search_bar.findChildren(QLineEdit)[0]
    le.setFocus(); le.clear(); spin(0.05)
    QTest.keyClicks(le, "abc")
    QTest.keyClick(le, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    chk(le.text() == "" and not undo_hits, "B 검색 칸 Ctrl+Z = 그 칸 되돌리기(창 되돌리기는 불리지 않는다)", repr((le.text(), undo_hits)))
    QTest.keyClick(le, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    chk(le.text() == "abc", "B 검색 칸 Ctrl+Y = 다시 실행", repr(le.text()))
    le.selectAll(); QTest.keyClick(le, Qt.Key.Key_Delete)
    chk(le.text() == "", "B 검색 칸 Del = 고른 글 지우기(메뉴 '삭제' 와 같다)", repr(le.text()))
    le.clear()

    # C — 본문 우클릭(편집 모드)
    mw.open_pdfs([str(a)]); spin(1.0)                   # 쪽 한 장 그림(test_deco_copy_paste 와 같은 준비)
    mv = mw.main_view
    mv.go_to_page(0); spin(0.2)
    if not bt.is_edit_mode():
        bt.btn_edit.setChecked(True); spin(0.3)
    QMenu.exec = fake_exec
    vp = mv.view.viewport()
    pr = None
    for _ in range(60):                         # 편집 모드로 바꾸면 쪽을 다시 그린다 — 그림이 놓일 때까지
        pr = mv._page_view_rect()
        if pr is not None:
            break
        spin(0.1)
    chk(pr is not None, "C 본문 쪽이 그려졌다")
    corner = vp.mapToGlobal(QPoint(int(pr.left()) + 12, int(pr.top()) + 12))
    mw._on_viewer_context_menu(corner); spin(0.1)
    R = seen[-1] if seen else {}
    chk(key_of(R, "텍스트 복사") == "Ctrl+C", "C 본문 '텍스트 복사' 키 칸 Ctrl+C", repr(key_of(R, "텍스트 복사")))
    chk(key_of(R, "복사") == "", "C 본문 '복사'(쪽)에는 키가 없다 — 본문 Ctrl+C 는 글", repr(key_of(R, "복사")))
    QApplication.clipboard().setText("zzz")
    mv.view.setFocus(); spin(0.05)
    want_txt = mv._apply_text_fixes(mv._region_text(None)) if hasattr(mv, "_apply_text_fixes") else ""
    QTest.keyClick(mv.view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier); spin(0.1)
    got_txt = QApplication.clipboard().text()
    chk("Hello keys" in got_txt and got_txt == want_txt, "C 실제 Ctrl+C = '텍스트 복사' 와 같은 글(지금 쪽)", repr(got_txt[:40]))

    # D — 꾸밈 복사 뒤 · 그림 복사 뒤
    qp = QPixmap(30, 20); qp.fill(QColor(30, 120, 200))
    mv.add_image_from_pixmap(qp); spin(0.1)
    n0 = len(mv._img_objects)
    if mv._img_selected < 0 and n0:
        mv._img_selected = n0 - 1
    chk(mv.copy_decorations() > 0, "D 넣은 그림 꾸밈을 복사한다")
    mv._multi_clear(); mv._img_selected = -1; mv._stroke_selected = -1
    mw._on_viewer_context_menu(corner); spin(0.1)
    R = seen[-1] if seen else {}
    chk(key_of(R, "붙여넣기") == "Ctrl+V", "D 꾸밈을 복사했으면 본문 '붙여넣기' 키 칸 Ctrl+V", repr(key_of(R, "붙여넣기")))
    chk(key_of(R, "클립보드 붙여넣기") == "", "D 그때 '클립보드 붙여넣기' 에는 키가 없다", repr(key_of(R, "클립보드 붙여넣기")))
    mv.view.setFocus(); spin(0.05)
    QTest.keyClick(mv.view, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier); spin(0.1)
    chk(len(mv._img_objects) == n0 + 1, "D 실제 Ctrl+V 가 꾸밈을 붙인다", "%d → %d" % (n0, len(mv._img_objects)))
    mv._multi_clear(); mv._img_selected = -1; mv._stroke_selected = -1
    img = QImage(24, 16, QImage.Format.Format_RGB32); img.fill(QColor(200, 30, 30))
    QApplication.clipboard().setImage(img); spin(0.05)
    mw._on_viewer_context_menu(corner); spin(0.1)
    R = seen[-1] if seen else {}
    chk(key_of(R, "클립보드 붙여넣기") == "Ctrl+V", "D 그림을 복사했으면 본문 '클립보드 붙여넣기' 키 칸 Ctrl+V", repr(key_of(R, "클립보드 붙여넣기")))
    chk(key_of(R, "붙여넣기") == "", "D 그때 '붙여넣기'(쪽·꾸밈)에는 키가 없다", repr(key_of(R, "붙여넣기")))
    n1 = len(mv._img_objects)
    mv.view.setFocus(); spin(0.05)
    QTest.keyClick(mv.view, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier); spin(0.1)
    chk(len(mv._img_objects) == n1 + 1, "D 실제 Ctrl+V 가 클립보드 그림을 넣는다", "%d → %d" % (n1, len(mv._img_objects)))

    # E — 쪽 썸네일
    got_sig = []
    try:
        pt.addImagePagesRequested.disconnect()
    except TypeError:
        pass
    pt.addImagePagesRequested.connect(lambda *x: got_sig.append(x))
    pt.list.clearSelection(); pt.list.item(1).setSelected(True); pt.list.setCurrentRow(1)
    pt._on_list_menu(pt.list.visualItemRect(pt.list.item(1)).center()); spin(0.1)
    R = seen[-1] if seen else {}
    chk(key_of(R, "클립보드 붙여넣기") == "Ctrl+V", "E 썸네일 — 그림이 나중이면 '클립보드 붙여넣기' 키 칸 Ctrl+V", repr(key_of(R, "클립보드 붙여넣기")))
    pt.list.setFocus(); spin(0.05)
    QTest.keyClick(pt.list, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier); spin(0.2)
    chk(bool(got_sig), "E 실제 썸네일 Ctrl+V 가 그 줄과 같은 신호(그림을 새 쪽으로)", repr(got_sig))

    # F — 서명 자리 · 목차 검토 표
    from viewer import sign_drafts
    cur = mv.current_file()
    sign_drafts.set_drafts(cur, [{"id": "d1key", "page": 0, "rect": [100, 100, 220, 160], "kind": "sign"}])
    mw._sign_drafts_sync(mv); spin(0.3)
    try:
        mw._sign_draft_menu(mv, "d1key", QPoint(0, 0)); spin(0.05)
        R = seen[-1] if seen else {}
        chk(key_of(R, "지우기") == "Del", "F 서명 자리 '지우기' 키 칸 Del", repr(key_of(R, "지우기")))
    except Exception as e:
        chk(False, "F 서명 자리 메뉴를 연다", repr(e))
    boxes = [w for w in mv.findChildren(QWidget) if type(w).__name__ == "_DraftBox"]
    if boxes:
        boxes[0].setFocus(); spin(0.05)
        QTest.keyClick(boxes[0], Qt.Key.Key_Delete); spin(0.1)
        chk(not sign_drafts.drafts(cur), "F 실제 Del 이 서명 자리를 지운다(메뉴 '지우기' 와 같다)", repr(sign_drafts.drafts(cur)))
    else:
        chk(False, "F 서명 자리 상자가 본문에 있다")
    sign_drafts.clear(cur)
    from viewer.widgets import toc_review_dialog as _trd
    rows = [{"title": "One", "toc_page": None, "page": 1, "level": 0, "src": "font"},
            {"title": "Two", "toc_page": None, "page": 2, "level": 0, "src": "font"}]
    dlg = _trd.TocReviewDialog(str(a), rows, method="font", parent=mw)
    dlg.show(); spin(0.2)
    dlg.table.setCurrentCell(0, 0); dlg.table.selectRow(0)
    dlg._on_table_menu(dlg.table.visualItemRect(dlg.table.item(0, 0)).center()); spin(0.05)
    R = seen[-1] if seen else {}
    chk(key_of(R, "책갈피 삭제") == "Del", "F 목차 검토 표 '책갈피 삭제' 키 칸 Del", repr(key_of(R, "책갈피 삭제")))
    n_rows = dlg.table.rowCount()
    dlg.table.setFocus(); spin(0.05)
    QTest.keyClick(dlg.table, Qt.Key.Key_Delete); spin(0.1)
    chk(dlg.table.rowCount() == n_rows - 1, "F 실제 Del 이 표 행을 지운다", "%d → %d" % (n_rows, dlg.table.rowCount()))
    dlg.close(); dlg.deleteLater()

    # G — 사진 본문 메뉴
    from viewer.widgets.ctx_menu import CtxMenu
    m = CtxMenu(mw)
    try:
        mw._photo_menu_fill(m, [str(png)], "body", ok=True)
        R = _rows(m, {})
        chk(key_of(R, "텍스트 복사") == "Ctrl+C", "G 사진 본문 '텍스트 복사' 키 칸 Ctrl+C", repr(key_of(R, "텍스트 복사")))
        chk(key_of(R, "사진 복사") == "", "G 사진 '사진 복사' 에는 키가 없다(그 키가 없다)", repr(key_of(R, "사진 복사")))
    except Exception as e:
        chk(False, "G 사진 본문 메뉴를 채운다", repr(e))
    QMenu.exec = _orig_exec
    mw.close()
finally:
    QMenu.exec = _orig_exec
    shutil.rmtree(root, ignore_errors=True)

print("\nRESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)          # 창 정리 중 종료 깨짐을 피한다(다른 검사와 같은 끝)
