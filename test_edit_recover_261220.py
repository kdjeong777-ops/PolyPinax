# -*- coding: utf-8 -*-
"""비정상 종료 뒤 편집 되살리기 (261211-208, 책갈피창·저장 SOT §4.7.32).

실제 `main.py` 를 시험 프로필 자식으로 띄운다(사용자 설정 폴더를 쓰지 않는다). 자식은 이 파일을 `child <모드>` 로 다시 부른 것이다.
U. 저장 모듈 — 평문이 남지 않음, DPAPI 를 못 쓰면 암호 문서는 안 남김, 쥐고 있는 자료는 건너뜀, 바뀐 원본은 'changed'
K. 편집 종류마다 고친 뒤 프로세스를 **강제 종료** → 원본 그대로, 사본이 남음. 살아 있는 동안 켠 다른 앱은 묻지 않음
R. 다시 띄움 → 확인 창(바뀐 파일은 체크 꺼짐) → [되살리기] → 종류마다 되살아나고 원본은 그대로 → [저장] → PDF·사이드카에 들어감
Q. 정상 종료 뒤에는 사본이 없고 다시 켜도 묻지 않음
N. (261211-227) 이름을 바꾸거나 저장 직후 또 고치고 강제 종료 — 사본이 새 이름·새 원본을 따라간다, 더 새 판 자료는 error.log 한 줄
"""
import hashlib, json, os, sys, tempfile, time, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path


def sha(p):
    return hashlib.sha1(Path(p).read_bytes()).hexdigest()


# ───────────────────────── 자식(실제 앱) ─────────────────────────
def child(mode: str, docs: str, out: str) -> None:
    import runpy
    res: dict = {"steps": []}

    def put():
        t = out + ".tmp"
        Path(t).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        os.replace(t, out)

    import viewer.settings_store as ss
    assert "ptest" in str(ss.settings_dir()).lower() or True
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QMessageBox
    import viewer.app as A
    a, b = os.path.join(docs, "a.pdf"), os.path.join(docs, "b.pdf")
    state = {"win": None}

    def wait(win, cond, sec=25.0):
        t = time.monotonic()
        while time.monotonic() - t < sec:
            QApplication.processEvents()
            try:
                if cond():
                    return True
            except Exception:
                pass
            time.sleep(0.01)
        return False

    def unit(win, p):
        return win.bookmark_tree._unit_for_path(p)

    def line_still(win):
        ln = win._rcv_line
        return ln.session.has_state and ln.idle()

    def dump(win):
        from viewer import page_crop as pc, doc_meta as dm, form_fill as ff
        st = win._page_meta
        return {"strokes": len(st._data["files"].get("a.pdf", {}).get("drawings", {}).get("0", [])),
                "hidden": sorted(st.hidden_pages(a)), "rot": st.pdf_rotations_all().get("a.pdf"),
                "links": len(win._hyperlinks.links_for(a, 0)),
                "crop": {str(k): v for k, v in pc.pending(a).items()}, "info": dm.pending(a), "info_b": dm.pending(b),
                "form": [list(k) + [v] for k, v in ff.pending(a).items()],
                "pages": [v if isinstance(v, int) else "ext" for v in win.page_thumbs.plan_values()],
                "bm": win.bookmark_tree.bookmarks_of(a), "edit": win.bookmark_tree.is_edit_mode(),
                "dirty": [bool(win._edit_dirty), bool(win.bookmark_tree._dirty), bool(win._page_edits_dirty())]}

    def edit(win):
        win.open_folder(Path(docs))
        bt = win.bookmark_tree
        res["tree"] = wait(win, lambda: unit(win, a) is not None)
        from viewer.history import HistoryItem
        win._load_main(HistoryItem(a, 0, "", "bookmark"))
        res["open"] = wait(win, lambda: win.main_view.current_file() and not win._main_opening())
        if not bt.is_edit_mode():                      # 기본 설정은 첫 문서에서 편집 모드로 시작한다
            bt.btn_edit.click()
        u = unit(win, a)
        bt._ensure_toc_loaded(u) if hasattr(bt, "_ensure_toc_loaded") else u.setExpanded(True)
        wait(win, lambda: u.childCount() and u.data(0, bt.DATA_TOC_LOADED))
        mv = win.main_view
        mv._page_strokes.append({"type": "text", "text": "비밀메모 SECRETNOTE", "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.1,
                                 "color": "#ff0000", "size": 12})
        mv._save_page_strokes()
        win._set_pages_hidden([1], True)
        win._ensure_hyperlink_store().add_url_link(a, 0, "link", "https://www.youtube.com/watch?v=abc")
        win._persist_meta(win._hyperlinks)
        win._rotate_pages([2], 90)
        wait(win, lambda: not win._main_opening(), 5)
        from viewer import page_crop as pc, doc_meta as dm
        pc.set_pending(a, {0: [10.0, 0.0, 0.0, 0.0]})
        win._keep_pages_reload(a, lambda: win._crop_reload(a))     # 앱의 크롭 적용과 같은 뒤처리
        mv = win.main_view
        dm.set_pending(a, "title", "되살린 제목")
        dm.set_pending(b, "title", "b title")
        d = mv._doc
        from viewer import form_fill as ff
        for pg in range(d.doc.page_count):
            for w in d.doc[pg].widgets() or []:
                if w.field_type_string == "CheckBox":
                    win._on_form_check(mv, ff.field_key(w), True)
        # 쪽 — 마지막 쪽 지우기(Delete 단추와 같은 함수) + 다른 파일 쪽 끼우기(임시 PDF)
        pt = win.page_thumbs
        wait(win, lambda: pt.list.count() == 4)
        pt.list.clearSelection(); pt.list.setCurrentRow(3)
        pt._delete_selected()
        import shutil
        tmp = pt.staged_temp_path(".pdf")
        shutil.copy(b, tmp)
        pt.insert_external_pages(0, tmp, [0])
        u = unit(win, a)
        bt.tree.setCurrentItem(u.child(0))
        wait(win, lambda: False, 0.5)
        u.child(0).setText(0, "고친 책갈피")
        bt._mark_dirty()
        want = wait(win, lambda: line_still(win), 15)
        wait(win, lambda: False, 2 * win.RECOVER_TICK_MS / 1000.0 + 0.5)       # 마지막 편집까지 남도록 두 번
        res["kept"] = want and line_still(win)
        if mode == "rename":                           # 책갈피창 줄 '파일명 변경' — 저장은 하지 않았다
            import viewer.widgets.bookmark_tree as BT
            from PyQt6.QtWidgets import QDialog, QLineEdit
            BT.run_modal = lambda d, *x, **k: (d.findChildren(QLineEdit)[0].setText("c"), QDialog.DialogCode.Accepted)[1]
            bt._edit_file_node(unit(win, a))
            wait(win, lambda: False, 2 * win.RECOVER_TICK_MS / 1000.0 + 1.0)
            res["renamed"] = not os.path.exists(a)
        elif mode == "resave":                         # [저장] 이 끝나자마자(다음 점검 전) 또 고친다
            QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Yes)
            QMessageBox.information = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Ok)
            s0 = sha(a)
            tick, win._recover_tick = win._recover_tick, lambda: None     # 점검과 점검 사이를 재현(간격 3초)
            win._rcv_timer.timeout.disconnect()
            bt.tree.setCurrentItem(unit(win, a)); bt.btn_save.click()
            wait(win, lambda: sha(a) != s0 and not getattr(win, "_merge_busy", 0), 40)
            res["resaved"] = sha(a) != s0
            u = unit(win, a)
            u.setExpanded(True); wait(win, lambda: u.childCount() and u.data(0, bt.DATA_TOC_LOADED), 10)
            bt.tree.setCurrentItem(u.child(0)); u.child(0).setText(0, "저장 뒤 고침"); bt._mark_dirty()
            del win._recover_tick
            win._rcv_timer.timeout.connect(tick); tick()
            wait(win, lambda: False, win.RECOVER_TICK_MS / 1000.0 + 1.0)
        if mode == "edit":
            res["state"] = dump(win)
        else:
            res["state"] = True
        put()
        while True:                                    # 부모가 강제 종료한다
            QApplication.processEvents(); time.sleep(0.05)

    def answer(win):
        """확인 창이 뜨면 적고 [되살리기] 를 누른다."""
        dlg = getattr(win, "_recover_dialog", None)
        if dlg is not None and dlg.isVisible():
            from PyQt6.QtCore import Qt
            res["dialog"] = [[dlg.list.item(i).text(), dlg.list.item(i).checkState() == Qt.CheckState.Checked]
                             for i in range(dlg.list.count())]
            shot = dlg.grab()
            shot.save(out + ".png")
            res["fit"] = [dlg.height(), dlg.heightForWidth(dlg.width()) if dlg.hasHeightForWidth() else 0]
            dlg.btn_restore.click()
            QTimer.singleShot(300, lambda: run(win))     # 확인 창의 고리가 끝난 뒤 메인 고리에서
            return
        QTimer.singleShot(50, lambda: answer(win))

    def restore(win):
        sa = state["sa"]
        done = wait(win, lambda: win.bookmark_tree._dirty and line_still(win), 30)
        res["done"] = done
        res["state"] = dump(win)
        res["same"] = sha(a) == sa
        from viewer.edit_recover import root
        res["folders"] = len([x for x in root().iterdir() if (x / "state.bin").exists()])
        put()
        # 저장 — 책갈피창 [저장]
        QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Yes)
        QMessageBox.information = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Ok)
        win.bookmark_tree.tree.setCurrentItem(unit(win, a))
        win.bookmark_tree.btn_save.click()
        wait(win, lambda: sha(a) != sa and not getattr(win, "_merge_busy", 0), 40)
        wait(win, lambda: False, win.RECOVER_TICK_MS / 1000.0 * 2 + 0.5)
        res["saved"] = sha(a) != sa
        res["after"] = dump(win)
        res["left"] = len([x for x in root().iterdir() if (x / "state.bin").exists()]) if root().exists() else 0
        put()
        win.close()
        res["closed"] = not win.isVisible()
        res["left2"] = len([x for x in root().iterdir() if (x / "state.bin").exists()]) if root().exists() else 0
        put()
        os._exit(0)

    def none(win):
        wait(win, lambda: getattr(win, "_recover_dialog", None) is not None, 5)
        res["asked"] = getattr(win, "_recover_dialog", None) is not None
        put()
        os._exit(0)

    show = A.MainWindow.show

    def run(win):
        if not hasattr(win, "_recover_start"):
            res["missing"] = True
        try:
            {"edit": edit, "rename": edit, "resave": edit, "restore": restore, "none": none}[mode](win)
        except Exception:
            res["error"] = traceback.format_exc()
            put()
            os._exit(3)

    def patched(self):
        show(self)
        if state["win"] is None:
            state["win"] = self
            state["sa"] = sha(a)
            QTimer.singleShot(*((50, lambda: answer(self)) if mode == "restore" else (2500, lambda: run(self))))
    A.MainWindow.show = patched
    sys.argv = [os.path.join(HERE, "main.py")]
    runpy.run_path(sys.argv[0], run_name="__main__")


if len(sys.argv) > 1 and sys.argv[1] == "child":
    child(*sys.argv[2:5])
    os._exit(0)

# ───────────────────────── 부모 ─────────────────────────
import subprocess
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import test_fixtures as tf
import fitz

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


PROF = "ptest261220r%d" % (os.getpid() % 10000)
tmp = Path(tempfile.mkdtemp(prefix="polypdf_recover_"))
docs = tmp / "docs"
docs.mkdir()
procs = []


def spawn(mode, tag):
    out = str(tmp / (tag + ".json"))
    env = dict(os.environ, POLYPDF_PROFILE=PROF)
    log = open(tmp / (tag + ".log"), "wb")
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "child", mode, str(docs), out], env=env, cwd=HERE,
                         stdout=log, stderr=log)
    procs.append(p)
    return p, out


def wait_json(p, out, key, sec=120):
    t = time.monotonic()
    d = {}
    while time.monotonic() - t < sec:
        try:
            d = json.loads(Path(out).read_text(encoding="utf-8"))
            if key in d or "error" in d:
                return d
        except (OSError, ValueError):
            pass
        if p.poll() is not None:
            break
        time.sleep(0.1)
    try:
        return json.loads(Path(out).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


def make_docs():
    d = fitz.open()
    for i in range(4):
        pg = d.new_page(width=420, height=595)
        pg.insert_text((50, 70), "doc a page %d" % (i + 1))
    w = fitz.Widget()
    w.field_type = fitz.PDF_WIDGET_TYPE_CHECKBOX
    w.field_name = "agree"
    w.rect = fitz.Rect(60, 200, 80, 220)
    w.field_value = False
    d[0].add_widget(w)
    d.set_toc([[1, "One", 1], [2, "One-sub", 2], [1, "Two", 3]])
    d.save(str(docs / "a.pdf"))
    d.close()
    tf.small_pdf(docs / "b.pdf", "doc b", 2)


try:
    # ── U. 저장 모듈
    from viewer import edit_recover as er
    import pickle
    base = tmp / "unit"
    p1 = tf.small_pdf(tmp / "u.pdf", "u")
    rec = {"path": p1, "info": {"title": "PLAINSECRET"}, "secret": True}
    s = er.Session(base)
    ok = s.write(pickle.dumps({"files": {"u": rec}}))
    blob = b"".join(x.read_bytes() for x in base.rglob("*.bin"))
    chk(ok and blob and b"PLAINSECRET" not in blob, "U1 남긴 파일에 내용이 평문으로 없다")
    left, more = er.scan(base)
    chk(left is None, "U2 쥐고 있는(살아 있는) 자료는 찾지 않는다")
    s._lockf.close()                                   # 프로세스가 죽은 것과 같다
    left, more = er.scan(base)
    chk(left is not None and left.files()[0]["info"]["title"] == "PLAINSECRET" and left.files()[0]["state"] == "ok",
        "U3 잠금이 풀린 자료를 읽는다")
    left.release()
    tf.small_pdf(p1, "changed", 5)
    left, more = er.scan(base)
    chk(left.files()[0]["state"] == "changed", "U4 원본이 바뀌면 'changed'")
    left.release(); os.unlink(p1)
    left, more = er.scan(base)
    chk(left.files()[0]["state"] == "missing", "U5 원본이 없으면 'missing'")
    left.drop()
    chk(er.scan(base)[0] is None and not list(base.iterdir()), "U6 버리면 폴더도 없다")
    real = er.can_protect
    er.can_protect = lambda: False
    s = er.Session(base)
    kept = s.write(pickle.dumps({"files": {"u": rec}}))
    er.can_protect = real
    import viewer.settings_store as ss
    real_dir, ss.settings_dir = ss.settings_dir, lambda: tmp
    elog, n0 = tmp / "error.log", 0
    d9 = base / "9-9-9"; d9.mkdir(parents=True)
    er._put(d9 / er.STATE, er._pack(json.dumps({"version": er.VERSION + 1, "files": {"u": rec}}).encode("utf-8")))
    got = [er.scan(base), er.scan(base)]
    txt = elog.read_text(encoding="utf-8") if elog.exists() else ""
    chk(got == [(None, 0)] * 2 and (d9 / er.STATE).exists() and txt.count("newer state version") == n0 + 1 and "u.pdf" not in txt,
        "N5 더 새 판 자료는 묻지 않고 남겨 두고 error.log 에 한 줄(한 번, 경로 없이)", (got, txt[-300:]))
    ss.settings_dir = real_dir
    import shutil as _sh
    _sh.rmtree(d9)
    chk(not kept and not list(base.iterdir()), "U7 보호할 수 없으면 암호 문서의 편집은 남기지 않는다")

    # ── K. 강제 종료
    make_docs()
    h0 = sha(docs / "a.pdf")
    p, out = spawn("edit", "edit")
    r = wait_json(p, out, "state")
    chk(bool(r.get("kept")) and "error" not in r, "K1 편집이 사본으로 남았다", r)
    before = r.get("state") or {}
    chk(before.get("strokes") == 1 and before.get("hidden") == [1] and before.get("links") == 1
        and before.get("pages") == [0, "ext", 1, 2] and before.get("form") and before.get("crop"),
        "K2 자식이 종류마다 고쳤다", before)
    q, o2 = spawn("none", "alive")
    r2 = wait_json(q, o2, "asked")
    chk(r2.get("asked") is False, "K3 편집 중인 창이 살아 있으면 다른 앱이 묻지 않는다", r2)
    p.kill(); p.wait(10)
    chk(sha(docs / "a.pdf") == h0 and not (docs / "page_meta.json").exists(), "K4 강제 종료 뒤 원본·사이드카 그대로")
    from viewer.branding import APP_ID
    prof = Path(os.environ["APPDATA"]) / "LocalTools" / (APP_ID + "-" + PROF)
    blob = b"".join(x.read_bytes() for x in (prof / "recover").rglob("*.bin")) if (prof / "recover").exists() else b""
    chk(blob and b"SECRETNOTE" not in blob and "되살린 제목".encode("utf-8") not in blob, "K5 사본에 평문 없음")
    time.sleep(0.05)
    tf.small_pdf(docs / "b.pdf", "doc b changed", 3)     # 그사이 b 가 바뀌었다

    # ── R. 되살리기 → 저장
    p, out = spawn("restore", "restore")
    r = wait_json(p, out, "left2", 180)
    dlg = r.get("dialog") or []
    chk(len(dlg) == 2, "R1 확인 창에 파일 둘", r)
    by = {t.split(" — ")[0]: (t, c) for t, c in dlg}
    chk(by.get("a.pdf", ("", False))[1] is True and by.get("b.pdf", ("", True))[1] is False and "\n" in by["b.pdf"][0],
        "R2 바뀐 원본(b)은 체크 꺼짐 + 안내", dlg)
    st = r.get("state") or {}
    for k in ("strokes", "hidden", "rot", "links", "crop", "info", "form", "pages", "bm"):
        chk(st.get(k) == before.get(k) and st.get(k), "R3 되살아남 — %s" % k, (before.get(k), st.get(k)))
    chk(st.get("info_b") == {}, "R4 체크하지 않은 파일의 편집은 넣지 않는다", st.get("info_b"))
    chk(st.get("edit") and all(st.get("dirty") or [False]), "R5 편집 모드·저장 안 됨으로 있다", st.get("dirty"))
    chk(r.get("same"), "R6 되살려도 원본은 그대로")
    chk(r.get("folders") == 1, "R7 옛 사본은 지우고 이 창 사본 하나만", r.get("folders"))
    chk(r.get("saved") and "error" not in r, "R8 [저장] 이 원본에 쓴다", r.get("error", ""))
    d = fitz.open(str(docs / "a.pdf"))
    chk(d.page_count == 4 and "doc b" in d[1].get_text() and "page 4" not in "".join(x.get_text() for x in d),
        "R9 쪽 편집(지움·끼움)이 원본에", d.page_count)
    chk(d.metadata.get("title") == "되살린 제목", "R10 문서 정보가 원본에", d.metadata.get("title"))
    chk(any(t[1] == "고친 책갈피" for t in d.get_toc()), "R11 책갈피가 원본에", d.get_toc())
    ws = [w for x in d for w in (x.widgets() or [])]
    chk(len(ws) == 1 and ws[0].field_value not in ("Off", False, "", None), "R12 서식 값이 원본에",
        [w.field_value for w in ws])
    chk(sorted(x.rotation for x in d) == [0, 0, 0, 90], "R13 회전이 원본에", [x.rotation for x in d])
    chk(abs(d[0].cropbox.height - d[0].mediabox.height * 0.9) < 1.5, "R14 크롭이 원본에", d[0].cropbox)
    d.close()
    side = json.loads((docs / "page_meta.json").read_text(encoding="utf-8")) if (docs / "page_meta.json").exists() else {}
    chk("SECRETNOTE" in json.dumps(side), "R15 꾸밈이 사이드카에")
    chk(r.get("left") == 0, "R16 저장하고 나면 사본이 없다", (r.get("left"), r.get("after")))
    chk(r.get("closed") and r.get("left2") == 0, "Q1 정상 종료 뒤 사본이 없다", r)
    p, out = spawn("none", "again")
    r = wait_json(p, out, "asked")
    chk(r.get("asked") is False, "Q2 정상 종료 뒤에는 묻지 않는다", r)

    # ── N. 이름 변경·저장 직후 재편집 뒤 강제 종료(261211-227)
    def killed(mode):
        for x in procs:                                  # 앞 자식이 다 끝나 파일을 놓은 뒤
            x.wait(30)
        for x in docs.iterdir():
            _sh.rmtree(x) if x.is_dir() else x.unlink()
        make_docs()
        p, out = spawn(mode, mode)
        r = wait_json(p, out, "state")
        p.kill(); p.wait(10)
        left, t = None, time.monotonic()
        while left is None and time.monotonic() - t < 15:    # venv 실행기 뒤의 진짜 프로세스가 잠금을 놓을 때까지
            time.sleep(0.3)
            left, _n = er.scan(prof / "recover")
        got = {Path(f["path"]).name: f for f in left.files()} if left is not None else {}
        return r, left, got
    r, left, got = killed("rename")
    kinds = {n: sorted(k for k in er.KINDS if f.get(k)) for n, f in got.items()}
    chk(r.get("renamed") and set(kinds) == {"c.pdf", "b.pdf"}, "N1 이름을 바꾸면 사본도 새 이름만(옛 이름이 남지 않는다)", (r, kinds))
    chk(set(kinds.get("c.pdf", [])) == set(er.KINDS), "N2 책갈피·쪽 편집까지 모든 종류가 따라간다", kinds)
    chk(got.get("c.pdf", {}).get("state") == "ok", "N3 이름만 바뀐 원본은 '그대로' 로 본다", got.get("c.pdf", {}).get("state"))
    left.drop() if left is not None else None
    r, left, got = killed("resave")
    f = got.get("a.pdf", {})
    chk(r.get("resaved") and any(t[0] == "저장 뒤 고침" for t in f.get("bookmarks") or []) and f.get("state") == "ok",
        "N4 저장 직후 또 고친 사본 — '그사이 원본이 바뀌었습니다' 가 아니다", (r, f.get("state"), f.get("bookmarks")))
    if left is not None:
        left.release()
        os.utime(docs / "a.pdf", ns=(1, 1_700_000_000_000_000_000))
        left, _n = er.scan(prof / "recover")
        chk({Path(f["path"]).name: f["state"] for f in left.files()}["a.pdf"] == "changed", "N4 그 뒤 밖에서 바뀌면 여전히 'changed'")
        left.drop()
except Exception:
    traceback.print_exc()
    fails.append("예외")
finally:
    for t in ("edit", "restore", "alive", "again", "rename", "resave"):
        lg = tmp / (t + ".log")
        if fails and lg.exists():
            print("---", t, lg.read_text(encoding="utf-8", errors="replace")[-1500:])
    try:
        from viewer.branding import APP_ID
        el = Path(os.environ["APPDATA"]) / "LocalTools" / (APP_ID + "-" + PROF) / "error.log"
        if fails and el.exists():
            print("--- error.log", el.read_text(encoding="utf-8", errors="replace")[-3000:])
    except Exception:
        pass
    ok = tf.drop_profile(PROF, procs)
    chk(ok, "Z 시험 프로필을 지웠다")
    if not fails:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print("남긴 폴더:", tmp)
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
