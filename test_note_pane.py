# -*- coding: utf-8 -*-
"""노트 P1 — 노트창(텍스트 왼쪽 탭)·쓰기 도구·지연 저장·날짜 한 줄·2단·문서 없음·읽기만 (261211-57, 노트 SOT §5·§6·§16 P1).

실제 MainWindow·실제 탭 누름·실제 키 입력으로(오프스크린, 시험 설정 폴더 — 검사 작성 SOT §14.7.2 의 3).
A. 끔 → 켬 — 노트 탭이 맨 왼쪽(0번)·탭 그림, 켜도 지금 탭은 그대로, 끄면 탭이 빠지고 텍스트로
B. 쓰기 — 노트 탭을 누르고 글을 치면 NOTE_SAVE_MS 뒤 저장·날짜 한 줄(수정한 날 1)·빈 노트는 만들지 않음
C. 도구 — Ctrl+1/2/0 제목·본문, Ctrl+Shift+C 할 일·체크 누르면 바뀜, 날짜 넣기, 바탕색·지우기, 실행 취소·다시 실행 단추
D. 문서 바꿈 — 다른 PDF 로 가면 쓰던 노트가 저장되고 빈 노트, 돌아오면 그 노트, 문서를 닫으면 안내만
E. 2단 — 활성 창의 문서를 따른다
F. rev 충돌 — 다른 곳이 먼저 저장했으면 그 판을 이력에 남기고 알림
G. 읽기만 — 새 판 DB 면 편집기 잠금·알림 한 줄
H. 메인 스레드는 notes.db 를 열지 않는다
"""
import os, sys, time, shutil, sqlite3, threading, tempfile, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_pane")
from PyQt6.QtCore import QStandardPaths, Qt, QDate, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest
from PyQt6.QtGui import QTextBlockFormat
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 P1", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="note_pane_"))
src = Path(fx.text_pdf())
pa, pb = tmp / "a.pdf", tmp / "b.pdf"
shutil.copy(src, pa)
shutil.copy(src, pb)
import fitz
d = fitz.open(str(pb)); d.set_metadata({"title": "other"}); d.saveIncr(); d.close()   # 지문이 다르게

from viewer import settings_store
from viewer.app import MainWindow
from viewer.notes import const
mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1400, 900)
mw.show()
tabs = mw.search_tabs
notes_db = Path(settings_store.settings_dir()) / "notes" / "notes.db"


def ctl():
    return getattr(mw, "_notes_ctl", None)


def click_tab(w):
    i = tabs.indexOf(w)
    r = tabs.tabBar().tabRect(i)
    QTest.mouseClick(tabs.tabBar(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())
    pump(timeout=0.2)


def db_note(path):
    from viewer.notes.store import NotesStore
    s = NotesStore(notes_db)
    try:
        dd = s.find_doc(path)
        return s.note_for_doc(dd["doc_id"]) if dd else None
    finally:
        s.close()


try:
    # ── A ──
    mw.act_toggle_search.setChecked(True); mw._sync_right_layout(); pump(timeout=0.2)   # 오른쪽 창(탭 줄)이 보이게
    n0 = tabs.count()
    mw.open_pdf(pa)
    fx.wait_main_open(mw)
    tabs.setCurrentWidget(mw.text_panel)
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}})
    c = ctl()
    pane = c.pane if c else None
    chk(c is not None and tabs.count() == n0 + 1 and tabs.indexOf(pane) == 0, "A. 켜면 노트 탭이 맨 왼쪽(0번)")
    chk(tabs.currentWidget() is mw.text_panel, "A. 켜도 지금 탭(텍스트)은 그대로")
    chk(not tabs.tabIcon(0).isNull() and tabs.tabText(0), "A. 노트 탭 그림·이름")
    chk(not notes_db.exists(), "A. 켜기만 해서는 notes.db 를 만들지 않는다(노트 탭을 보기 전)")

    # ── B ──
    click_tab(pane)
    chk(tabs.currentWidget() is pane, "B. 노트 탭을 누르면 노트창")
    pump(lambda: not pane.editor.isReadOnly(), 5)
    chk(pane.lbl_name.text() == "a.pdf" and pane.editor.isVisible(), "B. 머리에 파일 이름·편집기", pane.lbl_name.text())
    pane.editor.setFocus()
    QTest.keyClicks(pane.editor, "hello note")
    t0 = time.monotonic()
    pump(lambda: notes_db.exists() and db_note(pa) is not None, 10)
    el = time.monotonic() - t0
    n = db_note(pa)
    chk(n is not None and "hello note" in (n.get("body_text") or ""), "B. 지연 저장 — DB 에 노트", str(n and n.get("body_text")))
    chk(el >= const.NOTE_SAVE_MS / 1000.0 * 0.8, "B. 저장은 마지막 키 뒤 NOTE_SAVE_MS 쯤", "%.2fs" % el)
    pump(lambda: "1" in pane.lbl_dates.text(), 3)
    chk(pane.lbl_dates.text() != "", "B. 날짜 한 줄(처음 작성·마지막 수정·수정한 날)", pane.lbl_dates.text())

    # ── C ──
    ed = pane.editor
    QTest.keyClick(ed, Qt.Key.Key_Return)
    QTest.keyClicks(ed, "title")
    QTest.keyClick(ed, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
    chk(ed.heading_of_cursor() == 1, "C. Ctrl+1 → 제목 1")
    QTest.keyClick(ed, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
    chk(ed.heading_of_cursor() == 2, "C. Ctrl+2 → 제목 2")
    QTest.keyClick(ed, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
    chk(ed.heading_of_cursor() == 0, "C. Ctrl+0 → 본문")
    QTest.mouseClick(pane.buttons["h1"], Qt.MouseButton.LeftButton)
    chk(ed.heading_of_cursor() == 1, "C. [제목1] 단추")
    QTest.mouseClick(pane.buttons["body"], Qt.MouseButton.LeftButton)
    QTest.keyClick(ed, Qt.Key.Key_Return)
    QTest.keyClicks(ed, "task")
    QTest.keyClick(ed, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    blk = ed.textCursor().block()
    chk(ed.todo_state(blk) == QTextBlockFormat.MarkerType.Unchecked, "C. Ctrl+Shift+C → 할 일(빈 체크)")
    r = ed.cursorRect(ed.textCursor().__class__(blk))
    QTest.mouseClick(ed.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(max(1, r.left() - 8), r.center().y()))
    chk(ed.todo_state(ed.document().findBlock(blk.position())) == QTextBlockFormat.MarkerType.Checked, "C. 체크 표시를 누르면 체크됨")
    ed.moveCursor(ed.textCursor().MoveOperation.End)
    QTest.keyClick(ed, Qt.Key.Key_Return)
    pane.calendar.clicked.emit(QDate(2026, 12, 25))
    chk("2026-12-25" in ed.toPlainText(), "C. 날짜 넣기(달력에서 고른 날)")
    ed.selectAll()
    acts = pane.buttons["hilite"].menu().actions()
    acts[0].trigger()
    fmt = ed.textCursor().charFormat()
    chk(fmt.background().color().name().lower() == "#fff59d", "C. 바탕색", fmt.background().color().name())
    [a for a in acts if a.text()][-1].trigger()
    chk(ed.textCursor().charFormat().background().style() == Qt.BrushStyle.NoBrush, "C. 바탕색 지우기")
    ed.moveCursor(ed.textCursor().MoveOperation.End)
    before = ed.toPlainText()
    QTest.keyClicks(ed, "X")
    QTest.mouseClick(pane.buttons["undo"], Qt.MouseButton.LeftButton)
    chk(ed.toPlainText() == before, "C. 실행 취소 단추")
    QTest.mouseClick(pane.buttons["redo"], Qt.MouseButton.LeftButton)
    chk(ed.toPlainText() != before, "C. 다시 실행 단추")

    # ── D ──
    body_a = ed.toHtml()
    mw.open_pdf(pb)
    fx.wait_main_open(mw)
    pump(lambda: pane.lbl_name.text() == "b.pdf" and not ed.isReadOnly(), 5)
    na = db_note(pa)
    chk(na is not None and "task" in (na.get("body_text") or ""), "D. 다른 PDF 로 가면 쓰던 노트를 바로 저장")
    chk(ed.is_blank() and pane.lbl_dates.text() == "", "D. 노트 없는 PDF 는 빈 노트(만들지 않음)")
    chk(db_note(pb) is None, "D. 빈 노트는 DB 에 만들지 않는다")
    mw.open_pdf(pa)
    fx.wait_main_open(mw)
    pump(lambda: pane.lbl_name.text() == "a.pdf" and "task" in ed.toPlainText(), 5)
    chk("task" in ed.toPlainText(), "D. 돌아오면 그 노트")
    mw.main_view.close_document()
    pump(lambda: pane.lbl_empty.isVisible(), 3)
    chk(pane.lbl_empty.isVisible() and not ed.isVisible(), "D. 문서를 닫으면 안내만")

    # ── E ──
    mw.open_pdf(pa)
    fx.wait_main_open(mw)
    mw._toggle_split(True)
    mw._set_active_pane(1)
    mw.open_pdf(pb)
    fx.wait_main_open()
    pump(lambda: pane.lbl_name.text() == "b.pdf", 5)
    chk(pane.lbl_name.text() == "b.pdf", "E. 2단 — 오른쪽 창이 활성이면 그 문서", pane.lbl_name.text())
    mw._set_active_pane(0)
    pump(lambda: pane.lbl_name.text() == "a.pdf", 5)
    chk(pane.lbl_name.text() == "a.pdf", "E. 왼쪽 창으로 바꾸면 그 문서의 노트", pane.lbl_name.text())
    pump(lambda: "task" in ed.toPlainText(), 5)

    # ── F ──
    cur = db_note(pa)
    con = _orig_connect(str(notes_db))
    con.execute("UPDATE notes SET rev=rev+5, body_html='<p>elsewhere</p>' WHERE note_id=?", (cur["note_id"],))
    con.commit(); con.close()
    ed.moveCursor(ed.textCursor().MoveOperation.End)
    QTest.keyClicks(ed, " more")
    pump(lambda: (not pane.lbl_notice.isHidden()), 10)
    con = _orig_connect(str(notes_db))
    kinds = [r[0] for r in con.execute("SELECT kind FROM revisions WHERE note_id=?", (cur["note_id"],))]
    con.close()
    chk((not pane.lbl_notice.isHidden()) and "conflict" in kinds, "F. rev 충돌 — 그 판을 이력에 남기고 알림", str(kinds))

    # ── G ──
    c._close_store()
    c.queue.flush()
    con = _orig_connect(str(notes_db)); con.execute("PRAGMA user_version=99"); con.commit(); con.close()
    mw.open_pdf(pb)
    fx.wait_main_open()
    mw._set_active_pane(1)
    pump(lambda: pane.lbl_name.text() == "b.pdf" and (not pane.lbl_notice.isHidden()), 5)
    chk(ed.isReadOnly() and (not pane.lbl_notice.isHidden()) and not pane.buttons["h1"].isEnabled(), "G. 새 판 DB — 편집기 잠금·알림·도구 흐림")
    c._close_store(); c.queue.flush()
    con = _orig_connect(str(notes_db)); con.execute("PRAGMA user_version=%d" % const.NOTES_DB_VERSION); con.commit(); con.close()

    # ── A(끄기) ──
    mw._toggle_split(False)
    mw._apply_prefs({**mw._prefs, "notes": {"on": False}})
    pump(timeout=0.3)
    # 261211-70(노트 SOT §5.1): 컨트롤러는 남겨 다시 쓴다 — 노트창만 뺀다
    chk((ctl() is None or ctl().pane is None) and tabs.count() == n0 and tabs.currentWidget() is mw.text_panel, "A. 끄면 탭이 빠지고 텍스트로")

    # ── H ──
    chk(not _main_db, "H. 메인 스레드는 notes.db 를 열지 않는다", "\n".join(_main_db[:2]))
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
