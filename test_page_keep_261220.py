# -*- coding: utf-8 -*-
"""다른 파일을 저장·이름 변경해도 본문 파일의 쪽 편집이 남고, 고치지 않은 낡은 책갈피 줄이 원본을 덮지 않는다
(261211-246, 책갈피창·저장 SOT §4.7.13·§4.7.14·§4.7.33).

A. 본문 a 에서 쪽을 지운 채 b 의 책갈피를 [저장] — a 의 쪽 편집과 본문이 그대로, b 에는 고친 책갈피. 이어서 a 를 저장하면 한 번만 들어간다
B. 저장이 끝까지 실패하면 — 본문이 다시 열리고 쪽 편집이 남는다, 다시 저장하면 들어간다
C. 2단(왼쪽 a 활성 + 오른쪽 b) — b 의 이름 변경·이동·폴더 이름 변경·지우기·저장 뒤에도 a 의 쪽 편집이 남는다
D. 펼쳐 둔 뒤 다른 곳(다른 창·프로그램)에서 더한 책갈피 — 쪽만 지우고 저장·[저장]만 눌러도 사라지지 않고, 낡은 줄은 새로 보인다
F. 책갈피창에서 다른 파일을 '돌려 저장' 해도 본문과 쪽 편집이 남는다
G. 아래 책갈피창에서만 고친 파일을 위 창에서 목록 밖으로 옮길 때 묻고, [버리기] 면 다른 파일의 버린 고침도 화면·저장에서 사라진다
H. '이 파일은 다시 묻지 않음' 답(글자층 넣기·읽기 전 OCR)이 이름 변경을 따라간다
E. 사람이 책갈피를 고치는 길마다 '고침' 표시가 남고 저장에 들어간다(D 때문에 거꾸로 잃지 않게)
"""
import os, shutil, sys, tempfile, time, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QDialog, QInputDialog, QLineEdit, QMessageBox
app = QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pagekeep_%d" % os.getpid())
import fitz
import modal_guard
import test_fixtures as TF
modal_guard.install(label=lambda: "page_keep", echo=False)
TF.autotag_off()
fails, asked = [], []


def chk(c, msg, extra=""):
    print(("PASS" if c else "FAIL"), "-", msg, extra if not c else "", flush=True)
    if not c:
        fails.append(msg)


QMessageBox.exec = lambda box, *a, **k: asked.append(box.text()) or 0
QMessageBox.clickedButton = lambda b: None
QMessageBox.question = staticmethod(lambda *a, **k: asked.append(str(a[2])) or QMessageBox.StandardButton.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: asked.append("경고: " + str(a[2])) or QMessageBox.StandardButton.Ok)


def spin(s):
    t = time.monotonic()
    while time.monotonic() - t < s:
        app.processEvents(); time.sleep(0.005)


def until(f, sec=15):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        if f():
            return True
        time.sleep(0.005)
    return False


root = Path(tempfile.mkdtemp(prefix="polypdf_pagekeep_"))
try:
    import viewer.widgets.bookmark_tree as BT
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 850); mw.show(); spin(0.3)
    bt = mw.bookmark_tree
    real_modal = BT.run_modal
    serial = [0]
    TOC = [[1, "One", 1], [2, "One-sub", 2], [1, "Two", 3]]

    def settle():
        spin(0.4); TF.wait_main_open(mw); spin(0.3)

    def load(p, pane=None):
        if pane is not None:
            mw._set_active_pane(pane)
        mw._load_main(HistoryItem(str(p), 0, "", "bookmark")); TF.wait_main_open(mw); spin(0.2)

    def fresh(split=False):
        for b in (bt, mw.bookmark_tree_right):
            b._dirty = False
        mw._pages_drop_kept(); mw._edit_dirty = False; mw.page_thumbs.clear_document()
        serial[0] += 1
        top = root / ("t%d" % serial[0]); sub = top / "sub"
        sub.mkdir(parents=True); (top / "dst").mkdir()
        d = fitz.open()
        for i in range(4):
            d.new_page(width=420, height=595).insert_text((50, 70), "page %d" % (i + 1))
        d.set_toc(TOC)
        d.save(str(top / "a.pdf")); d.save(str(sub / "b.pdf")); d.close()
        if getattr(mw, "_split_on", False) and not split:
            mw._toggle_split(False); spin(0.2)
        mw._set_active_pane(0)
        mw.open_folder(top); until(lambda: bt.has_file(str(top / "a.pdf")))
        load(top / "a.pdf")
        if split:
            if not mw._split_on:
                mw._toggle_split(True); spin(0.2)
            load(sub / "b.pdf", 1); mw._set_active_pane(0); spin(0.2)
        if not bt.is_edit_mode():
            bt.btn_edit.click(); spin(0.2)
        del asked[:]
        return top, str(top / "a.pdf"), str(sub / "b.pdf")

    def drop_last():
        pt = mw.page_thumbs; n = pt.list.count()
        pt.list.clearSelection(); pt.list.setCurrentRow(n - 1); pt.list.item(n - 1).setSelected(True)
        pt._delete_selected(); spin(0.1)

    def unit(p):
        u = bt._unit_for_path(p); u.setExpanded(True)
        until(lambda: u.childCount() and u.data(0, bt.DATA_TOC_LOADED))
        return u

    def quiet_select(it):                         # 우클릭처럼 — 선택만 바뀌고 본문은 그대로(260902-3)
        with bt._quiet_tree():
            bt.tree.clearSelection(); bt.tree.setCurrentItem(it); it.setSelected(True)

    def retitle(p, t="고친 책갈피"):
        u = unit(p); quiet_select(u.child(0)); u.child(0).setText(0, t); bt._mark_dirty([u]); spin(0.05)

    def body():
        f = mw._mv[0].current_file() if getattr(mw._mv[0], "_doc", None) is not None else None
        return os.path.normcase(str(f)) if f else None

    def pages_left(a):
        """(화면 썸네일 쪽 수, 저장 안 됨으로 세나)"""
        d = getattr(mw.page_thumbs, "_doc", None)
        on = d is not None and os.path.normcase(str(d.path)) == os.path.normcase(a)
        return (mw.page_thumbs.list.count() if on else None, [os.path.normcase(p) for p in mw._page_edit_paths()] == [os.path.normcase(a)])

    def in_file(p):
        with fitz.open(p) as d:
            return d.page_count, [t[1] for t in d.get_toc()]

    def save_a_once(a, name):
        ok = mw._save_edits_for_close(); settle()
        chk(ok and in_file(a) == (3, ["One", "One-sub", "Two"]) and not mw._edit_unsaved(), "%s — 이어서 저장하면 a 에 들어간다" % name,
            (ok, in_file(a), mw._edit_unsaved_parts()))
        bt._op_save(a, quiet=True); settle()
        chk(in_file(a)[0] == 3 and mw.page_thumbs.list.count() == 3 and not mw.__dict__.get("_pages_kept"),
            "%s — 저장된 편집이 되살아나 두 번 적용되지 않는다" % name, (in_file(a), mw.page_thumbs.list.count()))

    # ── A
    top, a, b = fresh()
    drop_last(); retitle(b)
    bt._op_save(b); settle()
    chk(in_file(b) == (4, ["고친 책갈피", "One-sub", "Two"]), "A b 에 고친 책갈피가 들어간다", in_file(b))
    chk(pages_left(a) == (3, True), "A b 를 저장해도 a 의 쪽 편집이 남는다", pages_left(a))
    chk(body() == os.path.normcase(a), "A 본문은 보던 파일 그대로", body())
    chk(mw._edit_unsaved() and not asked, "A 종료 때 묻고, 저장할 때는 묻지 않았다", asked)
    save_a_once(a, "A")

    # ── B
    top, a, b = fresh(); drop_last()
    real = mw._file_op_bg

    def broken(fn, label, title=None):             # 원본에도 새 이름에도 쓰지 못함(디스크 가득·읽기 전용 폴더)
        return OSError("가짜 실패") if ("놓는 중" in label or "쓰는 중" in label or "새 이름으로 저장" in label) else real(fn, label, title)
    mw._file_op_bg = broken
    ok = mw._save_page_edits_for(a); mw._file_op_bg = real; settle()
    chk(ok is False and in_file(a)[0] == 4 and any("가짜 실패" in t for t in asked), "B 저장 실패를 알리고 원본은 그대로", (ok, asked))
    chk(pages_left(a) == (3, True) and body() == os.path.normcase(a), "B 실패해도 본문이 열려 있고 쪽 편집이 남는다", (pages_left(a), body()))
    save_a_once(a, "B")

    # ── C
    def rename(top, b):
        BT.run_modal = lambda d, *x, **k: (d.findChildren(QLineEdit)[0].setText("새이름"), QDialog.DialogCode.Accepted)[1]
        bt._edit_file_node(bt._unit_for_path(b)); BT.run_modal = real_modal
        return str(top / "sub" / "새이름.pdf")

    def move(top, b):
        bt._transfer_files([b], top / "dst", move=True)
        return str(top / "dst" / "b.pdf")

    def folder(top, b):
        QInputDialog.getText = staticmethod(lambda *x, **k: ("새폴더", True))
        bt._rename_folder(top / "sub")
        return str(top / "새폴더" / "b.pdf")

    def delete(top, b):
        import send2trash
        was, send2trash.send2trash = send2trash.send2trash, lambda p: os.remove(p)
        quiet_select(bt._unit_for_path(b))
        try:
            bt._op_delete()
            until(lambda: not os.path.exists(b), 8)
        finally:
            send2trash.send2trash = was
        return None

    def save_b(top, b):
        retitle(b); mw._set_active_pane(0); spin(0.1)
        bt._op_save(b)
        return b

    for name, act in (("이름 변경", rename), ("이동", move), ("폴더 이름 변경", folder), ("지우기", delete), ("저장", save_b)):
        top, a, b = fresh(split=True)
        drop_last()
        chk(pages_left(a) == (3, True), "C %s 준비" % name, pages_left(a))
        new = act(top, b); settle()
        chk(new is None or os.path.exists(new), "C %s 됨" % name, new)
        right = mw._mv[1].current_file()
        mw._set_active_pane(0); settle()
        chk(pages_left(a) == (3, True) and body() == os.path.normcase(a), "C 옆 창 파일 %s — a 의 쪽 편집이 남는다" % name, (pages_left(a), body()))
        chk(new is None or os.path.normcase(str(right)) == os.path.normcase(new), "C 옆 창 파일 %s — 옆 창은 그 파일을 보인다" % name, right)
        save_a_once(a, "C " + name)

    # 활성 창이 보던 파일을 목록 밖으로 — 본문은 다음 파일(따라가지 않는다), 옆 창은 보던 파일 그대로
    top, a, b = fresh(split=True)
    c = str(top / "c.pdf"); shutil.copy2(a, c); far = root / "먼곳"; far.mkdir()
    bt.refresh(); until(lambda: bt.has_file(c)); load(a, 0)
    bt._transfer_files([a], far, move=True); settle(); until(lambda: body(), 5)
    chk(body() is not None and body() != os.path.normcase(str(far / "a.pdf")) and os.path.normcase(str(top)) in body(), "C 보던 파일을 목록 밖으로 — 목록의 다른 파일이 열린다", body())
    chk(mw._mv[1]._doc is not None and os.path.normcase(str(mw._mv[1].current_file())) == os.path.normcase(b), "C 옆 창은 보던 파일 그대로", mw._mv[1].current_file())

    # ── F
    from viewer import rotate_files_flow as RF
    top, a, b = fresh(); drop_last()
    RF._confirm = lambda *a: True
    RF.run(mw, [b], 90); settle()
    with fitz.open(b) as d:
        chk(d[0].rotation == 90, "F b 가 돌아 저장됐다", d[0].rotation)
    chk(pages_left(a) == (3, True) and body() == os.path.normcase(a), "F 다른 파일 돌려 저장 — a 의 본문과 쪽 편집이 남는다", (pages_left(a), body()))
    save_a_once(a, "F")

    # ── D
    def outside(p):                                # 다른 PolyPinax 창·다른 프로그램의 저장
        with fitz.open(p) as d:
            d.set_toc(TOC + [[1, "밖에서 더함", 1]]); d.save(p + ".tmp")
        mw._on_instance_request("release", p) if not mw._edit_unsaved() else mw._close_main_view_doc()
        os.replace(p + ".tmp", p)
    top, a, b = fresh(); unit(a); outside(a); load(a)
    chk([r[0] for r in bt.bookmarks_of(a)] == ["One", "One-sub", "Two"] and not bt.is_edited(a), "D 준비 — 이 창의 줄은 낡았고 고치지 않았다", bt.bookmarks_of(a))
    drop_last()
    ok = mw._save_page_edits_for(a); settle()
    chk(ok and in_file(a) == (3, ["One", "One-sub", "Two", "밖에서 더함"]), "D 쪽만 지운 저장(다른 파일로 옮길 때·종료) — 더해진 책갈피가 남는다", in_file(a))
    top, a, b = fresh(); unit(a); outside(a); load(a); drop_last()
    bt._op_save(a); settle()
    chk(in_file(a) == (3, ["One", "One-sub", "Two", "밖에서 더함"]), "D 쪽만 지운 [저장] — 더해진 책갈피가 남는다", in_file(a))
    top, a, b = fresh(); unit(b); outside(b)
    bt._op_save(b); settle()
    chk(in_file(b) == (4, ["One", "One-sub", "Two", "밖에서 더함"]), "D 고친 것 없이 [저장] — 더해진 책갈피가 남는다", in_file(b))
    unit(b); chk([r[0] for r in bt.bookmarks_of(b)][-1] == "밖에서 더함", "D 낡은 줄이 원본의 것으로 바뀐다", bt.bookmarks_of(b))

    # ── G
    from viewer.pathutil import norm_key
    top, a, b = fresh()
    c = str(top / "sub" / "c.pdf"); shutil.copy2(b, c); out = root / "밖"; out.mkdir(exist_ok=True)
    mw.open_folder(top); until(lambda: bt.has_file(c)); load(a)
    br = mw.bookmark_tree_right
    if not mw._split_on:
        mw._toggle_split(True); spin(0.2)
    mw._set_pane_folder(1, top / "sub"); until(lambda: br.has_file(b) and br.has_file(c)); mw._set_active_pane(0); spin(0.2)
    if not bt.is_edit_mode():
        bt.btn_edit.click()
    if not br.is_edit_mode():
        br.btn_edit.click()
    spin(0.2)

    def retitle_in(t, p):
        u = t._unit_for_path(p); u.setExpanded(True); until(lambda: u.childCount() and u.data(0, t.DATA_TOC_LOADED))
        with t._quiet_tree():
            t.tree.clearSelection(); t.tree.setCurrentItem(u.child(0))
        u.child(0).setText(0, "버릴 고침"); t._mark_dirty([u]); spin(0.05)
    retitle_in(br, b); retitle_in(br, c)
    chk(br.is_edited(b) and not bt.is_edited(b), "G 준비 — 아래 창에서만 고쳤다", (br.edited_paths(), bt.edited_paths()))
    real_ask, calls = mw._confirm_edit_save, []
    mw._confirm_edit_save = lambda *x, **k: calls.append(1) or "cancel"
    bt._transfer_files([b], out, move=True); settle()
    chk(len(calls) == 1 and os.path.exists(b) and br.is_edited(b), "G 묻고, [취소] 면 옮기지 않는다", (calls, os.path.exists(b)))
    mw._confirm_edit_save = lambda *x, **k: calls.append(1) or "discard"
    bt._transfer_files([b], out, move=True); settle()
    mw._confirm_edit_save = real_ask
    chk(len(calls) == 2 and not os.path.exists(b), "G [버리기] 면 옮긴다", calls)
    uc = br._unit_for_path(c); uc.setExpanded(True); until(lambda: uc.childCount() and uc.data(0, br.DATA_TOC_LOADED))
    chk(uc.child(0).text(0).startswith("One") and not br.edited_paths(), "G 다른 파일의 버린 고침이 화면에 남지 않는다", (uc.child(0).text(0), br.edited_paths()))
    br._op_save(c, quiet=True); settle()
    chk(in_file(c)[1][0] == "One", "G 버린 고침이 나중 저장에 들어가지 않는다", in_file(c))
    mw._toggle_split(False); spin(0.2)

    # ── H
    top, a, b = fresh()
    mw._prefs["ocr_layer_save"] = {norm_key(b): {"put": False, "replace": True}}; mw._prefs["read_ocr_offer"] = {norm_key(b): "read"}
    nb = rename(top, b); settle()
    chk(mw._prefs["ocr_layer_save"] == {norm_key(nb): {"put": False, "replace": True}} and mw._prefs["read_ocr_offer"] == {norm_key(nb): "read"},
        "H 다시 묻지 않음 답이 새 이름을 따라간다", (mw._prefs["ocr_layer_save"], mw._prefs["read_ocr_offer"]))

    # ── E
    def e_up(u): quiet_select(u.child(1)); bt._op_move_up()
    def e_indent(u): quiet_select(u.child(1)); bt._op_indent()
    def e_outdent(u): quiet_select(u.child(0).child(0)); bt._op_outdent()
    def e_delete(u): quiet_select(u.child(1)); bt._op_delete()
    def e_add(u): bt.add_bookmark(str(u.data(0, bt.DATA_FILE)), 4, "더함")
    def e_replace(u): bt.replace_file_bookmarks(str(u.data(0, bt.DATA_FILE)), [("통째로", 1, 0)])
    def e_keep(u): quiet_select(u.child(1)); bt._op_keep_selected()
    def e_put(u): bt.put_bookmarks(str(u.data(0, bt.DATA_FILE)), [["되살림", 2, 0]])

    def e_sort(u):
        with bt._quiet_tree():
            u.insertChild(0, u.takeChild(1))
        quiet_select(bt._unit_for_path(str(top / "a.pdf")))          # 현재 줄은 다른 파일
        bt._op_sort_by_page(u)

    def e_drop(u):                                  # 끌어 놓기 — 놓은 뒤 현재 줄이 이웃 파일로 간 나쁜 경우까지
        with bt._quiet_tree():
            u.insertChild(0, u.takeChild(1))
        quiet_select(bt._unit_for_path(str(top / "a.pdf")))
        bt.tree.dropped.emit()

    def e_edit(u):
        quiet_select(u.child(0))
        BT.run_modal = lambda d, *x, **k: (d.findChildren(QLineEdit)[0].setText("이름 고침"), QDialog.DialogCode.Accepted)[1]
        bt._op_edit_single(); BT.run_modal = real_modal

    for name, act in (("위로", e_up), ("들여쓰기", e_indent), ("내어쓰기", e_outdent), ("삭제", e_delete), ("추가", e_add), ("통째로 바꾸기", e_replace),
                      ("선택한 것만 남기기", e_keep), ("되살리기", e_put), ("끌어 놓기", e_drop), ("이름 고치기", e_edit), ("쪽 순 정렬", e_sort)):
        top, a, b = fresh()
        u = unit(b); u.child(0).setExpanded(True); bt._bm_cache_unit(u)
        act(u); spin(0.1)
        rows = [tuple(r) for r in (bt.bookmarks_of(b) or [])]
        if name != "쪽 순 정렬":                      # 정렬은 결과가 원본과 같다 — 표시만 본다
            chk(rows and rows != [("One", 1, 0), ("One-sub", 2, 1), ("Two", 3, 0)], "E %s 준비 — 줄이 바뀌었다" % name, rows)
        if name != "끌어 놓기":
            chk(bt.is_edited(b) and not bt.is_edited(a), "E %s — 그 파일에 '고침' 표시" % name, bt.edited_paths())
        bt._op_save(b, quiet=True); settle()
        with fitz.open(b) as d:
            got = [(t, p, lv - 1) for lv, t, p in d.get_toc()]
        chk(got == rows, "E %s — 저장에 들어간다" % name, (rows, got))
except Exception:
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILURES: %d %s" % (len(fails), fails))
sys.stdout.flush()
shutil.rmtree(root, ignore_errors=True)
os._exit(1 if fails else 0)
