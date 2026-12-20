# -*- coding: utf-8 -*-
"""편집 모드에서 창을 닫거나 폴더를 바꿀 때 저장하지 않은 편집을 잃지 않는다 (261211-214, 책갈피창·저장 SOT §4.7.33).

결함 ⓐ 종료 확인이 쪽 편집(썸네일 쪽 삭제·이동, 저장 전 크롭·회전)을 세지 않아 묻지 않고 닫혔다. [저장 후 종료] 가 실패해도 닫혔다.
결함 ⓑ 편집 중 폴더를 바꾸면 [취소] 의 기준이 앞 폴더 것이라, 새 폴더 꾸밈이 [취소] 에 지워졌다(앞 폴더 꾸밈은 묻지 않고 사라졌다).
실제 MainWindow·닫기 이벤트(`mw.close()`)·`open_folder`·책갈피창 [취소] 로(오프스크린, 시험 설정 — 검사 작성 SOT §14.7.2).
A 바뀐 것이 없으면 닫을 때 묻지 않는다 · B 쪽 삭제 · C 저장 전 회전 — 묻고, [취소] 면 창·편집이 남는다
D 저장이 실패하면 닫지 않고 편집·되살리기 사본이 남는다 · E [저장 후 종료] 면 PDF 에 들어가고 닫힌다
F 편집 중 폴더 바꾸기 — 묻는다, [계속 편집] 이면 그대로, [저장] 이면 앞 폴더에 저장, [되돌리기] 면 버린다
D3 다른 파일로 옮길 때·편집 모드를 끌 때도 저장이 실패하면 그대로 남는다
G 새 폴더에서 [취소] 해도 새 폴더의 꾸밈·링크는 그대로(같은 이름 파일이 앞 폴더 것으로 바뀌지도 않는다)
J 2단에서 옆 창을 눌러도 지운·끼운 쪽이 남는다(보관 → 되넣기·되돌리기·되살리기 사본·저장·[취소]) · K 편집 모드를 끌 때 지운 쪽도 묻는다
H 파일 ↔ 폴더 모드로 사이드카 자리가 바뀌어도 같다
"""
import os, sys, time, json, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_edit_leave_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "편집 떠나기", echo=False)
import test_fixtures as TF
TF.autotag_off()
fails = []
ANSWER = {"pick": None}          # 확인 창에서 누를 단추 글자
ASKED = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def spin(sec):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def wait(cond, sec=15.0):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def _exec(box, *a, **k):
    """확인 창 — 정해 둔 단추를 누른 것으로(없으면 취소 쪽)."""
    ASKED.append(box.text())
    box._clicked = next((b for b in box.buttons() if b.text() == ANSWER["pick"]), None) or next(
        (b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.RejectRole), None)
    return 0


QMessageBox.exec = _exec
QMessageBox.clickedButton = lambda box: getattr(box, "_clicked", None)
YES = QMessageBox.StandardButton.Yes


def asked():
    return [t for t in ASKED if "저장하지 않은" in t]


def meta_of(folder):
    f = Path(folder) / "page_meta.json"
    return json.loads(f.read_text(encoding="utf-8"))["files"] if f.exists() else {}


def pages_of(p):
    import fitz
    with fitz.open(str(p)) as d:
        return d.page_count, [pg.rotation for pg in d]


STROKE = {"type": "text", "text": "가짜 글", "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.1, "color": "#ff0000", "size": 12}


def entry(text):
    return {"crop_global": None, "crop_pages": {}, "hidden": [1], "rotation": {}, "drawings": {"0": [dict(STROKE, text=text)]}}


root = Path(tempfile.mkdtemp(prefix="polypdf_leave_"))
try:
    one, two = root / "one", root / "two"
    for d in (one, two):
        d.mkdir()
    src = TF.text_pdf()
    for p in (one / "a.pdf", one / "c.pdf", two / "a.pdf", two / "b.pdf"):
        shutil.copyfile(src, p)
    sub = two / "sub"
    sub.mkdir()
    shutil.copyfile(src, sub / "s.pdf")
    (one / "page_meta.json").write_text(json.dumps({"version": 2, "files": {"a.pdf": entry("앞 폴더 글")}}, ensure_ascii=False), encoding="utf-8")
    (two / "page_meta.json").write_text(json.dumps({"version": 2, "files": {"a.pdf": entry("새 폴더 a"), "b.pdf": entry("새 폴더 b")}}, ensure_ascii=False), encoding="utf-8")
    (sub / "page_meta.json").write_text(json.dumps({"version": 2, "files": {"s.pdf": entry("하위 글")}}, ensure_ascii=False), encoding="utf-8")
    from viewer.app import MainWindow
    from viewer import bg_write, page_rotate
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 850); mw.show(); spin(0.3)
    bt, pt = mw.bookmark_tree, mw.page_thumbs

    def folder(d):
        mw.open_folder(d); spin(0.8)

    def go(p):
        mw._on_bookmark_activated(str(p), 0); spin(0.2)
        TF.wait_main_open(mw); spin(0.3)

    def cur():
        f = mw.main_view.current_file()
        return Path(f) if f else None

    def texts(p):
        st = mw._meta_store_for(str(p))
        return [s.get("text") for s in (st._data["files"].get(st._key(str(p))) or {}).get("drawings", {}).get("0", [])]

    def deco(text):
        mw.main_view._page_strokes.append(dict(STROKE, text=text))
        mw.main_view._save_page_strokes(); spin(0.1)

    def drop_last():
        n = pt.list.count()
        pt.list.clearSelection(); pt.list.item(n - 1).setSelected(True); pt.list.setCurrentRow(n - 1)
        pt._delete_selected(); spin(0.2)

    def close(pick):
        ASKED.clear(); ANSWER["pick"] = pick
        r = mw.close(); spin(0.2)
        return r

    folder(one); go(one / "a.pdf")
    if not bt.is_edit_mode():
        bt.btn_edit.setChecked(True); spin(0.3)
    chk(mw._in_edit(), "준비 — 편집 모드")
    n0 = pages_of(one / "a.pdf")[0]

    # A — 판정(닫으면 검사가 끝나므로 확인 길만)
    ASKED.clear()
    chk(mw._confirm_close_edit() is True and not ASKED, "A 바뀐 것이 없으면 묻지 않는다", str(ASKED))

    # B·C
    real_edit, real_pend = mw._confirm_close_edit, mw._confirm_close_pending
    state = {"through": 0}

    def _stop():                      # 편집 확인을 지나왔다 — 창을 실제로 닫지 않고 여기서 멈춘다(다음 묶음을 이어서 보려고)
        state["through"] += 1
        return False
    mw._confirm_close_pending = _stop
    drop_last()
    chk(pt.is_page_dirty(), "B 준비 — 썸네일에서 쪽을 지웠다")
    r = close("취소")
    chk(bool(asked()) and not state["through"] and not r, "B 쪽을 지운 채 닫으면 묻고, [취소] 면 닫지 않는다", "%s %s" % (ASKED, state))
    chk(pt.is_page_dirty() and cur() == one / "a.pdf", "B [취소] 뒤 쪽 편집이 남는다")
    mw._discard_page_edits(str(one / "a.pdf")); spin(0.3)
    state["through"] = 0
    mw._rotate_pages([0], 90); spin(0.3)
    chk(page_rotate.has_pending(str(one / "a.pdf")), "C 준비 — 저장 전 회전")
    close("취소")
    chk(bool(asked()) and not state["through"], "C 저장 전 회전도 묻는다", "%s %s" % (ASKED, state))

    # D — 저장 실패(원본을 놓을 수 없음)
    drop_last()
    deco("저장 전 글")
    if getattr(mw, "_rcv_line", None) is None and hasattr(mw, "_recover_start"):
        mw._recover_start(); spin(0.5)
    real_fin = mw._finalize_save

    def _boom(*a, **k):
        raise OSError("가짜 쓰기 실패")
    mw._finalize_save = _boom
    state["through"] = 0
    close("저장 후 종료")
    chk(not state["through"], "D 저장이 실패하면 닫지 않는다", str(state))
    chk(pt.is_page_dirty() and mw._page_edits_dirty(), "D 실패 뒤 쪽 편집이 남는다")
    chk(pages_of(one / "a.pdf") == (n0, [0] * n0), "D 원본은 그대로", str(pages_of(one / "a.pdf")))
    chk(bool(mw._edit_unsaved()), "D 여전히 저장할 것이 있다(되살리기 사본을 지우는 자리에 닿지 않음)")
    mw._finalize_save = real_fin

    # D2 — 책갈피도 고친 채 실패: 책갈피 고침 표시가 꺼지지 않는다
    bt._dirty = True
    mw._finalize_save = _boom
    close("저장 후 종료")
    chk(bt._dirty and not state["through"], "D2 쪽 편집 저장이 실패하면 책갈피 고침 표시도 남는다", "%s %s" % (bt._dirty, state))
    bt._dirty = False

    # D3 — 옮기기·편집 모드 끄기
    ASKED.clear(); ANSWER["pick"] = "저장"
    mw._on_bookmark_activated(str(one / "c.pdf"), 0); spin(0.3); TF.wait_main_open(mw); spin(0.3)
    chk(cur() == one / "a.pdf" and pt.is_page_dirty(), "D3 옮길 때 저장이 실패하면 옮기지 않는다", "%s %s" % (cur(), ASKED))
    if cur() != one / "a.pdf":
        go(one / "a.pdf"); drop_last()
    bt.btn_edit.setChecked(False); spin(0.3)
    chk(mw._in_edit() and page_rotate.has_pending(str(one / "a.pdf")), "D3 편집 모드를 끌 때 저장이 실패하면 편집 모드에 남는다", str(mw._in_edit()))
    if not mw._in_edit():
        bt.btn_edit.setChecked(True); spin(0.3)
    mw._finalize_save = real_fin

    # E — 저장 후 종료(확인 길을 지나온 데까지)
    state["through"] = 0
    close("저장 후 종료")
    chk(state["through"] == 1, "E [저장 후 종료] 면 저장하고 닫는 길로 간다", "%s %s" % (state, ASKED))
    got = pages_of(one / "a.pdf")
    chk(got[0] == n0 - 1 and got[1][0] == 90, "E 쪽 삭제·회전이 PDF 에 들어갔다", str(got))
    bg_write.flush()
    chk("저장 전 글" in json.dumps(meta_of(one), ensure_ascii=False), "E 꾸밈도 저장됐다", str(meta_of(one)))
    spin(0.5); TF.wait_main_open(mw); spin(0.3)

    # F — 폴더 바꾸기
    go(one / "c.pdf")
    deco("c 에 쓴 글")
    ASKED.clear(); ANSWER["pick"] = "계속 편집"
    folder(two)
    chk(bool(asked()) and cur() == one / "c.pdf" and Path(mw._folder) == one, "F 꾸민 채 폴더를 바꾸면 묻고, [계속 편집] 이면 그대로",
        "%s %s %s" % (ASKED, cur(), mw._folder))
    if cur() != one / "c.pdf":                         # 수정 전 코드 — 뒤 묶음을 이어서 보려고 되돌린다
        folder(one); go(one / "c.pdf")
    chk("c 에 쓴 글" in texts(one / "c.pdf"), "F 꾸밈이 남아 있다", str(texts(one / "c.pdf")))
    if "c 에 쓴 글" not in texts(one / "c.pdf"):
        deco("c 에 쓴 글")
    ASKED.clear(); ANSWER["pick"] = "저장"
    folder(two); bg_write.flush()
    chk(Path(mw._folder) == two and "c 에 쓴 글" in json.dumps(meta_of(one), ensure_ascii=False), "F [저장] 이면 앞 폴더에 저장하고 옮긴다",
        "%s %s" % (mw._folder, meta_of(one)))

    # G — 새 폴더에서 [취소]
    _q = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *a, **k: YES)
    go(two / "b.pdf")
    chk(texts(two / "b.pdf") == ["새 폴더 b"], "G 준비 — 새 폴더 꾸밈", str(texts(two / "b.pdf")))
    deco("취소할 글")
    mw._ensure_hyperlink_store().add_url_link(str(two / "b.pdf"), 0, "link", "https://www.youtube.com/watch?v=abc")
    bt.btn_cancel.click(); spin(0.3)
    chk(texts(two / "b.pdf") == ["새 폴더 b"], "G [취소] 하면 새 폴더 꾸밈은 처음대로(지워지지 않는다)", str(texts(two / "b.pdf")))
    folder(one); bt.btn_cancel.click(); spin(0.2)          # 기준 = 앞 폴더
    folder(two); go(two / "a.pdf")
    bt.btn_cancel.click(); spin(0.3)
    chk(texts(two / "a.pdf") == ["새 폴더 a"], "G 같은 이름 파일이 앞 폴더 꾸밈으로 바뀌지 않는다", str(texts(two / "a.pdf")))

    # H — 폴더 모드 → 파일 모드(사이드카가 하위 폴더 것으로 바뀐다)
    mw.open_folder(two); spin(0.8)
    go(sub / "s.pdf")
    bt._select_top_file(str(sub / "s.pdf")); spin(0.2)
    ASKED.clear(); ANSWER["pick"] = "계속 편집"
    bt._toggle_view_mode(); spin(0.5); TF.wait_main_open(mw)
    print("INFO - 파일 모드 폴더:", Path(mw._folder).name, "기준:", bt._is_file_mode())
    was = texts(sub / "s.pdf")
    deco("취소할 글 2")
    bt.btn_cancel.click(); spin(0.3)
    chk(was == ["하위 글"] and texts(sub / "s.pdf") == was, "H 파일 모드로 바꾼 뒤 [취소] 해도 꾸밈이 남는다", "%s → %s" % (was, texts(sub / "s.pdf")))
    QMessageBox.question = _q

    # F2 — 되돌리기
    folder(two); go(two / "b.pdf")
    deco("버릴 글")
    ASKED.clear(); ANSWER["pick"] = "되돌리기(저장 안 함)"
    folder(one); bg_write.flush()
    chk(bool(asked()) and Path(mw._folder) == one and "버릴 글" not in json.dumps(meta_of(two), ensure_ascii=False)
        and "새 폴더 b" in json.dumps(meta_of(two), ensure_ascii=False), "F [되돌리기] 면 버리고 옮긴다(저장돼 있던 꾸밈은 그대로)", "%s %s" % (ASKED, meta_of(two)))
    ASKED.clear()
    folder(two)
    chk(not asked(), "F 바뀐 것이 없으면 폴더를 바꿀 때 묻지 않는다", str(ASKED))
    bt._dirty = True
    ASKED.clear(); ANSWER["pick"] = "계속 편집"
    folder(one)
    chk(bool(asked()) and Path(mw._folder) == two and bt._dirty, "F 저장 안 한 책갈피 고침도 묻는다(계속 편집 → 그대로)", "%s %s" % (ASKED, mw._folder))
    bt._dirty = False

    # I — 2단: 옆 창 파일의 저장 전 회전도 세고, 저장 후 종료면 들어간다
    go(two / "a.pdf")
    mw._view_as_split(); spin(0.4); TF.wait_main_open(mw)
    mw._set_active_pane(1); mw._on_bookmark_activated_right(str(two / "b.pdf"), 0); spin(0.3); TF.wait_main_open(mw); spin(0.3)
    mw._rotate_pages([1], 90); spin(0.3)
    mw._set_active_pane(0); spin(0.2)
    chk(page_rotate.has_pending(str(two / "b.pdf")) and cur() == two / "a.pdf", "I 준비 — 옆 창의 저장 전 회전", str(cur()))
    state["through"] = 0
    close("저장 후 종료")
    got = pages_of(two / "b.pdf")[1]
    chk(state["through"] == 1 and got[1] == 90, "I 옆 창의 회전도 저장하고 닫는다", "%s %s" % (state, got[:3]))
    spin(0.5); TF.wait_main_open(mw); spin(0.3)

    # K — 편집 모드 끄기: 썸네일에서 지운 쪽도 묻는다
    folder(one); go(one / "c.pdf")
    n1 = pages_of(one / "c.pdf")[0]
    drop_last()
    ASKED.clear(); ANSWER["pick"] = "계속 편집"
    bt.btn_edit.setChecked(False); spin(0.3)
    chk(bool(asked()) and mw._in_edit() and pt.is_page_dirty(), "K 쪽을 지운 채 편집 모드를 끄면 묻고, [계속 편집] 이면 그대로", "%s %s" % (ASKED, mw._in_edit()))
    if not mw._in_edit():
        bt.btn_edit.setChecked(True); spin(0.2)
    ANSWER["pick"] = "되돌리기(저장 안 함)"
    bt.btn_edit.setChecked(False); spin(0.5); TF.wait_main_open(mw); spin(0.3)
    chk(not mw._in_edit() and not pt.is_page_dirty() and pt.list.count() == n1, "K [되돌리기] 면 썸네일이 파일대로", "%s %s" % (pt.list.count(), n1))
    bt.btn_edit.setChecked(True); spin(0.3)

    # J — 2단: 옆 창을 눌러도 쪽 편집이 남는다
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import Qt

    def click_pane(i):
        QTest.mouseClick(mw._mv[i].view.viewport(), Qt.MouseButton.LeftButton); spin(0.4)
    go(two / "a.pdf") if mw._folder == two else go(one / "c.pdf")
    left = cur()
    nl0 = pages_of(left)[0]
    mw._view_as_split(); spin(0.4); TF.wait_main_open(mw)
    right = two / "b.pdf"
    mw._set_active_pane(1); mw._on_bookmark_activated_right(str(right), 0); spin(0.3); TF.wait_main_open(mw); spin(0.3)
    nr0 = pages_of(right)[0]
    click_pane(0)
    drop_last()
    tmp1 = root / "ins.pdf"; shutil.copyfile(src, tmp1)
    own = pt.staged_temp_path(".pdf"); shutil.copyfile(tmp1, own)          # 끼운 쪽의 임시 파일
    pt.insert_external_pages(0, own, [0]); spin(0.2)
    plan = pt.plan_values()
    click_pane(1)
    chk(mw._active_pane == 1 and not pt.is_page_dirty() and mw._edit_unsaved(), "J 옆 창을 누르면 그 파일 썸네일, 편집은 세어진다", str(mw._page_edit_paths()))
    chk(os.path.exists(own), "J 끼운 쪽의 임시 파일이 남아 있다")
    drop_last()
    click_pane(0)
    chk(pt.plan_values() == plan and os.path.exists(own), "J 돌아오면 지운 쪽·끼운 쪽이 그대로", str(pt.list.count()))
    mw.action_edit_undo(); spin(0.2)
    chk(mw._active_pane == 1 and cur() == right and not pt.is_page_dirty(), "J 되돌리기 — 마지막 편집이 옆 창 것이면 그 창으로 가서 되돌린다", "%s %s" % (mw._active_pane, pt.list.count()))
    mw.action_edit_redo(); spin(0.2)
    chk(pt.is_page_dirty(), "J 다시실행")
    click_pane(0)
    chk(pt.plan_values() == plan, "J 그 뒤에도 왼쪽 편집은 그대로")
    chk({Path(p).name for p in mw._page_edit_paths()} == {left.name, right.name}, "J 두 파일 모두 저장할 것으로 센다", str(mw._page_edit_paths()))
    snap = mw._recover_collect() if hasattr(mw, "_recover_collect") else {"files": {}}
    chk(sum(1 for r in snap["files"].values() if r.get("pages")) == 2, "J 되살리기 사본에도 두 파일", str([list(r) for r in snap["files"].values()]))
    # 옆 창 파일을 닫는 판정은 그 파일 것만, [취소] 는 모두
    click_pane(1); mw._toggle_split(False); spin(0.3)
    chk(mw._active_pane == 0 and pt.plan_values() == plan and len(mw._page_edit_paths()) == 2, "J 1단으로 바꿔도 숨은 창의 편집을 센다", str(mw._page_edit_paths()))
    state["through"] = 0
    close("저장 후 종료"); spin(0.5); TF.wait_main_open(mw); spin(0.3)
    chk(state["through"] == 1 and pages_of(left)[0] == nl0 and pages_of(right)[0] == nr0 - 1, "J [저장 후 종료] 면 두 파일에 각각 제 편집이 들어간다",
        "%s %s/%s %s/%s" % (state, pages_of(left)[0], nl0, pages_of(right)[0], nr0))
    chk(cur() == left and not mw._edit_unsaved(), "J 보던 파일로 돌아와 있고 남은 것이 없다", "%s %s" % (cur(), mw._edit_unsaved_parts()))
    # [취소] 는 옆 창 것도 되돌린다
    mw._view_as_split(); spin(0.4); TF.wait_main_open(mw); spin(0.2)
    mw._set_active_pane(1); spin(0.2); drop_last(); click_pane(0)
    QMessageBox.question = staticmethod(lambda *a, **k: YES)
    bt.btn_cancel.click(); spin(0.4); TF.wait_main_open(mw)
    QMessageBox.question = _q
    chk(not mw._edit_unsaved(), "J [취소] 는 옆 창의 쪽 편집도 되돌린다", str(mw._edit_unsaved_parts()))
    mw._toggle_split(False); spin(0.2)

    # E2 — 실제로 닫힘
    mw._confirm_close_pending = real_pend
    r = close("취소")
    chk(r and not mw.isVisible() and not asked(), "A 바뀐 것이 없으면 묻지 않고 닫힌다", "%s %s" % (r, ASKED))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    try:
        from viewer import bg_write as _bw
        _bw.flush()
    except Exception:
        pass
    shutil.rmtree(str(root), ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
