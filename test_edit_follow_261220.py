# -*- coding: utf-8 -*-
"""저장 안 한 편집이 이름 변경·이동·목록 다시 그리기를 따라간다 (261211-227, 책갈피창·저장 SOT §4.7.14·§4.7.21·§4.7.32).

A. 책갈피 고침 + 쪽 지우기 뒤 파일 이름 변경·폴더 이름 변경·같은 목록 안 이동·다른 파일 복사·보기(단일/트리)·정렬 바꿈 — 화면·되살리기 모음에 남고,
   '저장 후 종료' 의 저장이 **새 이름의 파일**에 들어간다
B. 버린 고침은 되살아나지 않는다 — [취소]·'버리고 새로고침'
C. 목록 밖으로 옮기면 먼저 묻는다 — 계속 편집이면 옮기지 않고, 저장이면 저장한 뒤 옮긴다
D. 파일을 지우면 보관한 쪽 편집도 버린다(없는 파일의 편집을 저장하려 하지 않는다)
F. 아래 책갈피창의 고침은 위 창에서 이름을 바꿔도 새 이름을 따라간다
E. 양식의 파일 고르기 칸을 누르면 '읽기 전용' 이 아니라 제 까닭을 말한다
"""
import os, shutil, sys, tempfile, time, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QDialog, QInputDialog, QLineEdit, QMessageBox
app = QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_editfollow_%d" % os.getpid())
import fitz
import modal_guard
import test_fixtures as TF
modal_guard.install(label=lambda: "edit_follow", echo=False)
TF.autotag_off()

fails, asked, want = [], [], {"btn": None}


def chk(c, msg, extra=""):
    print(("PASS" if c else "FAIL"), "-", msg, extra if not c else "", flush=True)
    if not c:
        fails.append(msg)


def _exec(box, *a, **k):                                   # 확인 창 — 누를 단추를 글자로
    asked.append(box.text())
    box._hit = next((b for b in box.buttons() if want["btn"] and want["btn"] in b.text()), None)
    return 0


QMessageBox.exec = _exec
QMessageBox.clickedButton = lambda b: getattr(b, "_hit", None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: asked.append("경고: " + str(a[2])) or QMessageBox.StandardButton.Ok)


def spin(s):
    t = time.monotonic()
    while time.monotonic() - t < s:
        app.processEvents(); time.sleep(0.005)


def _gone(p):                                  # 배경 읽기(썸네일·색인)가 잠깐 잡고 있으면 다시(261211-246 — 부하 때 실패)
    try:
        os.remove(p)
        return True
    except PermissionError:
        return False


def until(f, sec=15):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        if f():
            return True
        time.sleep(0.005)
    return False


root = Path(tempfile.mkdtemp(prefix="polypdf_follow_"))
try:
    import viewer.widgets.bookmark_tree as BT
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 850); mw.show(); spin(0.3)
    mw._recover_start(); spin(0.2)
    bt = mw.bookmark_tree
    serial = [0]

    def fresh():
        """새 폴더(top/sub/a.pdf·b.pdf, top/dst) — 앞 경우의 것을 모두 버리고 연다."""
        bt._dirty = False; mw._pages_drop_kept(); mw._edit_dirty = False
        mw.page_thumbs.clear_document()
        serial[0] += 1
        top = root / ("t%d" % serial[0]); sub = top / "sub"
        sub.mkdir(parents=True); (top / "dst").mkdir()
        d = fitz.open()
        for i in range(4):
            d.new_page(width=420, height=595).insert_text((50, 70), "page %d" % (i + 1))
        d.set_toc([[1, "One", 1], [2, "One-sub", 2], [1, "Two", 3]])
        d.save(str(sub / "a.pdf")); d.save(str(sub / "b.pdf")); d.close()
        mw.open_folder(top); until(lambda: bt.has_file(str(sub / "a.pdf")))
        mw._load_main(HistoryItem(str(sub / "a.pdf"), 0, "", "bookmark"))
        TF.wait_main_open(mw); spin(0.2)
        if not bt.is_edit_mode():
            bt.btn_edit.click(); spin(0.2)
        return top, str(sub / "a.pdf")

    def edit(a, pages=True):
        if pages:
            pt = mw.page_thumbs; n = pt.list.count()
            pt.list.clearSelection(); pt.list.setCurrentRow(n - 1); pt.list.item(n - 1).setSelected(True)
            pt._delete_selected(); spin(0.1)
        u = bt._unit_for_path(a); u.setExpanded(True)
        until(lambda: u.childCount() and u.data(0, bt.DATA_TOC_LOADED))
        u.child(0).setExpanded(True)
        bt.tree.setCurrentItem(u.child(0)); spin(0.1)
        u.child(0).setText(0, "고친 책갈피"); bt._mark_dirty(); spin(0.05)

    def titles(p):
        u = bt._unit_for_path(p)
        return [r[0] for r in (bt.bookmarks_of(p) or [])] if u is not None else None

    def rec():
        return {os.path.normcase(r["path"]): sorted(k for k in ("bookmarks", "pages") if r.get(k))
                for r in mw._recover_collect()["files"].values()}

    def in_file(p):
        with fitz.open(p) as d:
            return d.page_count, [t[1] for t in d.get_toc()]

    # ── A
    def rename(top, a):
        BT.run_modal = lambda d, *x, **k: (d.findChildren(QLineEdit)[0].setText("새이름"), QDialog.DialogCode.Accepted)[1]
        bt._edit_file_node(bt._unit_for_path(a))
        return str(top / "sub" / "새이름.pdf")

    def folder(top, a):
        QInputDialog.getText = staticmethod(lambda *x, **k: ("새폴더", True))
        bt._rename_folder(top / "sub")
        return str(top / "새폴더" / "a.pdf")

    def move(top, a):
        bt._transfer_files([a], top / "dst", move=True)
        return str(top / "dst" / "a.pdf")

    def copy(top, a):
        bt._transfer_files([str(top / "sub" / "b.pdf")], top / "dst", move=False)
        return a

    def view(top, a):
        bt._toggle_tree_view()
        return a

    def sort(top, a):
        c = bt._sort_combo
        c.setCurrentIndex((c.currentIndex() + 1) % c.count())
        return a

    real_modal = BT.run_modal
    for name, act in (("파일 이름 변경", rename), ("폴더 이름 변경", folder), ("목록 안 이동", move),
                      ("다른 파일 복사", copy), ("단일/트리 보기", view), ("정렬 바꿈", sort)):
        top, a = fresh()
        edit(a); del asked[:]
        want["btn"] = None
        new = act(top, a); BT.run_modal = real_modal
        spin(0.6); TF.wait_main_open(mw); spin(0.3)
        chk(titles(new) == ["고친 책갈피", "One-sub", "Two"] and bt.edited_paths() == [new], "A %s — 책갈피 고침이 남는다" % name,
            (titles(new), bt.edited_paths()))
        chk(rec() == {os.path.normcase(new): ["bookmarks", "pages"]}, "A %s — 되살리기 모음도 지금 경로로 둘 다" % name, rec())
        chk(mw._edit_unsaved(), "A %s — 종료 때 묻는다" % name)
        ok = mw._save_edits_for_close(); spin(0.5); TF.wait_main_open(mw)
        chk(ok and in_file(new) == (3, ["고친 책갈피", "One-sub", "Two"]) and not mw._edit_unsaved(),
            "A %s — 저장하면 그 파일에 들어간다" % name, (ok, in_file(new), mw._edit_unsaved_parts()))

    # ── B
    top, a = fresh(); edit(a, pages=False)
    bt._op_cancel()
    until(lambda: bt.has_file(a)); spin(0.4)
    u = bt._unit_for_path(a); u.setExpanded(True); until(lambda: u.data(0, bt.DATA_TOC_LOADED))
    chk(titles(a) == ["One", "One-sub", "Two"] and not bt._dirty, "B [취소] — 되살아나지 않는다", (titles(a), bt._dirty))
    top, a = fresh(); edit(a, pages=False)
    want["btn"] = "버리고 새로고침"; bt.refresh(); want["btn"] = None
    until(lambda: bt.has_file(a)); spin(0.4)
    u = bt._unit_for_path(a); u.setExpanded(True); until(lambda: u.data(0, bt.DATA_TOC_LOADED))
    chk(titles(a) == ["One", "One-sub", "Two"] and not bt._dirty, "B '버리고 새로고침' — 되살아나지 않는다", (titles(a), bt._dirty))

    # ── C
    top, a = fresh(); edit(a, pages=False)
    out = root / "밖"; out.mkdir()
    real = mw._confirm_edit_save
    ask = []
    mw._confirm_edit_save = lambda **k: ask.append(1) or "cancel"
    bt._transfer_files([a], out, move=True); spin(0.2)
    chk(ask == [1] and os.path.exists(a) and titles(a)[0] == "고친 책갈피" and bt._dirty, "C 목록 밖 이동 — 묻고, 계속 편집이면 옮기지 않는다", (ask, titles(a)))
    mw._confirm_edit_save = lambda **k: ask.append(1) or "save"
    bt._transfer_files([a], out, move=True); spin(0.4)
    chk(len(ask) == 2 and not os.path.exists(a) and in_file(str(out / "a.pdf"))[1][0] == "고친 책갈피" and not bt._dirty,
        "C 저장이면 저장한 뒤 옮긴다", (ask, bt._dirty))
    top, a = fresh(); edit(a, pages=False)
    mw._confirm_edit_save = lambda **k: ask.append(1) or "discard"
    out2 = root / "밖2"; out2.mkdir()
    bt._transfer_files([a], out2, move=True); spin(0.4)
    chk(len(ask) == 3 and in_file(str(out2 / "a.pdf"))[1][0] == "One" and not bt._dirty, "C 버리면 고침 없이 옮긴다", (ask, bt._dirty))
    top, a = fresh()
    bt._transfer_files([a], root / "밖3" if (root / "밖3").mkdir() is None else None, move=True); spin(0.3)
    chk(len(ask) == 3, "C 고침이 없으면 묻지 않는다", ask)
    mw._confirm_edit_save = real

    # ── D
    top, a = fresh(); edit(a)
    bt.releaseFileRequested.emit(a); until(lambda: _gone(a)); bt.fileOpCompleted.emit(a, ""); spin(0.2)
    chk(not mw._pages_kept_paths() and not mw.__dict__.get("_pages_kept"), "D 지운 파일의 쪽 편집은 버린다", mw.__dict__.get("_pages_kept"))

    # ── F
    top, a = fresh()
    b2 = mw.bookmark_tree_right
    b2.load_folder(top); until(lambda: b2.has_file(a))
    b2.btn_edit.setChecked(True); spin(0.2)
    u = b2._unit_for_path(a); u.setExpanded(True); until(lambda: u.childCount() and u.data(0, b2.DATA_TOC_LOADED))
    b2.tree.setCurrentItem(u.child(0)); u.child(0).setText(0, "아래 고침"); b2._mark_dirty(); spin(0.2)
    new = rename(top, a); BT.run_modal = real_modal
    spin(0.6); TF.wait_main_open(mw)
    chk(b2.edited_paths() == [new] and (b2.bookmarks_of(new) or [[""]])[0][0] == "아래 고침", "F 아래 창의 고침도 새 이름으로", b2.edited_paths())
    b2._render_flat(); until(lambda: b2.has_file(new), 3)
    chk(b2.edited_paths() == [new] and (b2.bookmarks_of(new) or [[""]])[0][0] == "아래 고침", "F 그 창 목록을 다시 그려도 남는다", b2.edited_paths())
    chk(b2.save_edited() and in_file(new)[1][0] == "아래 고침", "F 저장하면 새 이름의 파일에", in_file(new))

    # ── E
    top, a = fresh()
    with fitz.open(a) as d:
        w = fitz.Widget(); w.field_type = fitz.PDF_WIDGET_TYPE_TEXT; w.field_name = "첨부"; w.rect = fitz.Rect(60, 300, 260, 330)
        d[0].add_widget(w)
        x = next(iter(d[0].widgets())).xref
        par = d.xref_get_key(x, "Parent")                   # PyMuPDF 는 칸 깃발을 부모(필드)에 둔다
        d.xref_set_key(int(par[1].split()[0]) if par[0] == "xref" else x, "Ff", str(1 << 20))
        d.save(str(top / "form.pdf"))
    mw._load_main(HistoryItem(str(top / "form.pdf"), 0, "", "bookmark")); TF.wait_main_open(mw); spin(0.4)
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    mv = mw.main_view; pr = mv._page_view_rect(); seen = []
    mv.formNotice.connect(seen.append)
    r0 = mv._doc.doc[0].rect
    QTest.mouseClick(mv.view.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(
        round(pr.left() + 160 / r0.width * pr.width()), round(pr.top() + 315 / r0.height * pr.height())))
    spin(0.2)
    chk(len(seen) == 1 and "파일을 고르는 칸" in seen[0] and "읽기 전용" not in seen[0], "E 파일 고르기 칸은 제 까닭을 말한다",
        (seen, mw.main_view.current_file(), mv._img_edit, mv._doc.doc.is_form_pdf, pr, mv.view.viewport().size(), bt.is_edit_mode()))
except Exception:
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILURES: %d %s" % (len(fails), fails))
sys.stdout.flush()
shutil.rmtree(root, ignore_errors=True)
os._exit(1 if fails else 0)
