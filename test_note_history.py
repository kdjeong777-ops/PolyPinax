# -*- coding: utf-8 -*-
"""노트 P4 — 이력(261211-57, 노트 SOT §10·§15.3 test_note_history).

실제 MainWindow·노트창에 실제 이벤트로(오프스크린, 시험 설정 폴더).
A. 그날 첫 저장 직전 판이 이력 'day' 에
B. 전체 삭제 전 판 'clear'·넣기(AI 요약) 전 판 'import'
C. 하단 목록 — 펼치면 판 수만큼, 머리만 읽음(본문 BLOB 을 풀지 않음)·날짜·저장 수·글자 ±·까닭
D. 판을 누르면 읽기 전용으로 보임(고치는 단추 잠김·저장 안 함) → [돌아가기] 면 지금 판
E. [이 판으로 되돌리기] — 그 판이 지금 판, 되돌리기 전 판이 'restore' 로
F. 옛 판 그림은 정리되지 않음 — 지운 뒤에도 그림 파일이 남고, 되돌리면 그림이 다시
G. [그 판 복사] — 그 판 글이 클립보드에
H. NOTE_MAX_REVS 상한 — 오래된 'day' 부터, clear·conflict 는 남김
I. 메인 스레드는 notes.db 를 열지 않음
"""
import os, sys, time, shutil, tempfile, threading, traceback, sqlite3
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_history")
from PyQt6.QtCore import QStandardPaths, Qt, QMimeData, QUrl, QPointF, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QImage, QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QInputMethodEvent
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 이력", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


_main_db = []
_orig_connect = sqlite3.connect
_ME = os.path.basename(__file__)


def _spy_connect(*a, **k):
    if threading.current_thread() is threading.main_thread() and "notes.db" in str(a[:1]):
        st = traceback.extract_stack()[:-1]
        for fr in reversed(st):
            b = os.path.basename(fr.filename)
            if b in ("dbutil.py", "store.py"):
                continue
            if b != _ME:
                _main_db.append("".join(traceback.format_list(st[-6:])))
            break
    return _orig_connect(*a, **k)


sqlite3.connect = _spy_connect

tmp = Path(tempfile.mkdtemp(prefix="note_hist_"))
pa = tmp / "ha.pdf"
shutil.copy(fx.text_pdf(), pa)

from viewer.app import MainWindow
from viewer.notes import const
mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1400, 900)
mw.show()


def type_text(s):
    ev = QInputMethodEvent()
    ev.setCommitString(s)
    QApplication.sendEvent(ed, ev)


def to_end():
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)


def drop(md):
    vp = ed.viewport()
    pt = QPointF(20, max(10, vp.height() - 20))
    acts = Qt.DropAction.CopyAction
    for ev in (QDragEnterEvent(pt.toPoint(), acts, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
               QDragMoveEvent(pt.toPoint(), acts, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)):
        QApplication.sendEvent(vp, ev)
    QApplication.sendEvent(vp, QDropEvent(pt, acts, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


def bg(fn):
    """노트 배경 줄에서 fn(st) — 검사가 메인에서 DB 를 열지 않게."""
    box = {}
    c.queue.submit(lambda: fn(c._store()), lambda r: box.setdefault("r", r))
    pump(lambda: "r" in box, 10)
    r = box.get("r")
    if isinstance(r, Exception):
        raise r
    return r


def kinds():
    def f(st):
        n = st.note_for_doc(st.find_doc(str(pa))["doc_id"])
        return [r[0] for r in st.conn.execute("SELECT kind FROM revisions WHERE note_id=? ORDER BY at", (n["note_id"],))]
    return bg(f)


def save():
    c.save_now(); c.queue.flush(); pump(timeout=0.2)


def click_item(row):
    lst = hb.list
    it = lst.item(row)
    r = lst.visualItemRect(it)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())


try:
    mw.act_toggle_search.setChecked(True); mw._sync_right_layout()
    mw.open_pdf(pa)
    fx.wait_main_open(mw)
    mw._apply_prefs({**mw._prefs, "notes": {"on": True, "img_drop": "embed"}})
    c = mw._notes_ctl
    mw.search_tabs.setCurrentWidget(c.pane)
    pump(lambda: c.pane.lbl_name.text() == "ha.pdf" and not c.pane.editor.isReadOnly(), 8)
    ed = c.pane.editor
    hb = c.pane.history
    ed.setFocus()

    # ── A ──
    to_end(); type_text("first day text")
    save()
    chk(kinds() == [], "A. 첫날 저장은 이력을 남기지 않음")

    def yesterday(st):
        y = time.time() - 86400
        from viewer.notes.store import day_of
        st.conn.execute("UPDATE notes SET updated_at=?", (y,))
        st.conn.execute("UPDATE note_days SET day=?, first_at=?, last_at=?", (day_of(y), y, y))
        st.conn.commit()
        return True
    bg(yesterday)
    to_end(); type_text(" second day")
    save()
    chk(kinds() == ["day"], "A. 그날 첫 저장 직전 판이 'day' 로", str(kinds()))

    # ── B ──
    big = QImage(400, 300, QImage.Format.Format_RGB32); big.fill(QColor("#4477aa"))
    md = QMimeData(); md.setImageData(big)
    to_end(); drop(md)
    pump(lambda: "note-media:" in ed.toHtml(), 8)
    save()
    from viewer.notes.store import notes_dir
    media_before = sorted((notes_dir() / "media").glob("*.*"))
    _q = QMessageBox.question
    QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
    c.clear_all()
    QMessageBox.question = _q
    c.queue.flush(); pump(timeout=0.3)
    chk(ed.is_blank() and kinds()[-1] == "clear", "B. 전체 삭제 전 판이 'clear' 로", str(kinds()))
    s_txt = tmp / "sum.txt"; s_txt.write_text("summary body", encoding="utf-8")
    to_end(); type_text("before import")
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(s_txt))])
    to_end(); drop(md)
    pump(lambda: "summary body" in ed.toPlainText(), 8)
    save()
    chk("import" in kinds(), "B. 넣기(AI 요약) 전 판이 'import' 로", str(kinds()))

    # ── C ──
    import viewer.notes.store as store_mod
    _dec = store_mod.zlib.decompress
    decs = []

    class _Z:
        def __getattr__(self, k):
            return getattr(__import__("zlib"), k)

        @staticmethod
        def decompress(*a, **k):
            decs.append(1)
            return _dec(*a, **k)
    store_mod.zlib = _Z()
    QTest.mouseClick(hb.btn_toggle, Qt.MouseButton.LeftButton)
    n_rev = len(kinds())
    pump(lambda: hb.list.count() == n_rev, 6)
    store_mod.zlib = __import__("zlib")
    chk(hb.expanded() and hb.list.isVisible() and hb.list.count() == n_rev, "C. 펼치면 판 수만큼", "%d/%d" % (hb.list.count(), n_rev))
    chk(not decs, "C. 목록은 머리만 읽음(본문을 풀지 않음)", str(len(decs)))
    texts = [hb.list.item(i).text() for i in range(hb.list.count())]
    from viewer.notes.store import day_of
    yday = day_of(time.time() - 86400)
    chk(any(t.startswith(yday) and "저장 1번" in t for t in texts), "C. 'day' 판은 그 글의 날(어제)·그날 저장 수", str(texts))
    chk(any("(지우기 전)" in t for t in texts) and any("(넣기 전)" in t for t in texts), "C. 까닭 표시(지우기 전·넣기 전)")
    chk(all("글자 +" in t for t in texts), "C. 글자 ± 표시")
    chk("(%d)" % n_rev in hb.btn_toggle.text(), "C. 단추 글에 판 수", hb.btn_toggle.text())

    # ── D ── (지우기 전 판 = 그림 있는 판)
    row = next(i for i, t in enumerate(texts) if "(지우기 전)" in t)
    cur_text = ed.toPlainText()
    click_item(row)
    pump(lambda: hb.view_bar.isVisible(), 6)
    chk(hb.view_bar.isVisible() and ed.isReadOnly() and "second day" in ed.toPlainText(), "D. 판을 누르면 읽기 전용으로 그 판")
    chk(not c.pane.buttons["clear"].isEnabled() and not c.pane.buttons["h1"].isEnabled() and c.pane.buttons["export"].isEnabled(),
        "D. 보는 동안 고치는 단추 잠김(내보내기는 됨)")
    chk(bool(ed._media), "D. 옛 판의 그림을 배경에서 읽어 보임")
    rev_before = c._rev
    c._dirty = True; c.save_now(); c.queue.flush(); pump(timeout=0.2)
    chk(c._rev == rev_before, "D. 보는 동안은 저장하지 않음")
    c._dirty = False
    QTest.mouseClick(hb.btn_back, Qt.MouseButton.LeftButton)
    pump(lambda: not hb.view_bar.isVisible() and not ed.isReadOnly() and "summary body" in ed.toPlainText(), 8)
    chk(not hb.view_bar.isVisible() and ed.toPlainText() == cur_text and not ed.isReadOnly(), "D. [돌아가기] 면 지금 판")

    # ── G ──
    pump(lambda: hb.list.count() > row, 4)
    click_item(row)
    pump(lambda: hb.view_bar.isVisible(), 6)
    QApplication.clipboard().clear()
    QTest.mouseClick(hb.btn_copy, Qt.MouseButton.LeftButton)
    pump(lambda: "second day" in (QApplication.clipboard().text() or ""), 4)
    chk("second day" in (QApplication.clipboard().text() or ""), "G. [그 판 복사] — 그 판 글이 클립보드에")

    # ── E·F ──
    n0 = len(kinds())
    QTest.mouseClick(hb.btn_restore, Qt.MouseButton.LeftButton)
    pump(lambda: not hb.view_bar.isVisible() and "second day" in ed.toPlainText() and not ed.isReadOnly(), 8)
    k = kinds()
    chk("second day" in ed.toPlainText() and "summary body" not in ed.toPlainText(), "E. 그 판이 지금 판으로", ed.toPlainText()[:60])
    chk(len(k) == n0 + 1 and k[-1] == "restore", "E. 되돌리기 전 판이 'restore' 로", str(k[-3:]))
    media_after = sorted((notes_dir() / "media").glob("*.*"))
    chk(media_before and all(p in media_after for p in media_before), "F. 지운 판의 그림 파일이 정리되지 않음")
    chk("note-media:" in ed.toHtml() and bool(ed._media), "F. 되돌리면 그림이 다시 보임")

    # ── H ──
    def flood(st):
        n = st.note_for_doc(st.find_doc(str(pa))["doc_id"])
        st.add_revision(n["note_id"], "conflict", "<p>keep me</p>", at=time.time() - 3600)
        for i in range(const.NOTE_MAX_REVS + 5):
            st.add_revision(n["note_id"], "day", "<p>r%d</p>" % i, at=time.time() + i)
        st.conn.commit()
        rows = [r[0] for r in st.conn.execute("SELECT kind FROM revisions WHERE note_id=?", (n["note_id"],))]
        return rows
    rows = bg(flood)
    chk(len(rows) == const.NOTE_MAX_REVS, "H. 노트마다 NOTE_MAX_REVS 까지", "%d" % len(rows))
    chk("conflict" in rows and "clear" in rows, "H. clear·conflict 는 기한 전에 남김", str(sorted(set(rows))))

    # ── I ──
    chk(not _main_db, "I. 메인 스레드는 notes.db 를 열지 않는다", "\n".join(_main_db[:2]))
finally:
    sqlite3.connect = _orig_connect
    try:
        mw.close()
    except Exception:
        pass

shutil.rmtree(tmp, ignore_errors=True)
print("\n결과:", "실패 %d" % len(fails) if fails else "ALL PASS")
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
