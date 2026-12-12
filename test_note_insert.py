# -*- coding: utf-8 -*-
"""노트 P3 — 넣기(261211-57, 노트 SOT §9·§15.3 test_note_insert).

실제 MainWindow·편집기에 실제 끌어 놓기 이벤트(QDragEnter/Move/Drop)로(오프스크린, 시험 설정 폴더).
A. 본문 복사 출처 — MainView 복사가 출처 mime 을 싣고, 그 글을 놓으면 끝에 '(p. N)' 원본 링크
B. 클립보드 그림 — 그림으로 들어가고 긴 변이 NOTE_IMG_MAX_PX 이하로 줄어 그림 폴더에(내용 해시 이름)
C. 캡처 컷 — 캡처창 임시 PNG 를 놓으면 묻지 않고 그림으로, 임시 파일을 지운 뒤 다시 열어도 그림이 남음·캡처해 넣기는 출처 링크
D. 썸네일 쪽 — 쪽마다 그림 + 캡션 '파일 p.N'(원본 링크), NOTE_MAX_DROP_PAGES 를 넘으면 묻고 아니오면 넣지 않음
E. PDF 끌기 → 원본 링크, 링크를 따라가면 그 PDF 를 연다(쪽 링크면 그 쪽)
F. 그림 파일 — 묻는 창(그림/링크·다음부터 묻지 않음 기억), embed·link 기억이면 묻지 않음
G. AI 요약 — txt(cp949)·md·html·docx 는 'AI 요약 — 이름 (날짜)' 제목2 아래 내용째, pdf 는 링크, 넣기 전 판이 이력(import)에
H. 메인 스레드는 notes.db 를 열지 않음
"""
import os, sys, time, shutil, tempfile, json, threading, traceback, sqlite3
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_insert")
from PyQt6.QtCore import QStandardPaths, Qt, QMimeData, QUrl, QPoint, QPointF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QImage, QColor, QPixmap, QDragEnterEvent, QDragMoveEvent, QDropEvent
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 넣기", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="note_ins_"))
src = Path(fx.text_pdf())
pa, pb = tmp / "ia.pdf", tmp / "ib.pdf"
shutil.copy(src, pa)
shutil.copy(src, pb)
import fitz
d = fitz.open(str(pb)); d.set_metadata({"title": "other"}); d.saveIncr(); d.close()

from viewer.app import MainWindow
from viewer.notes import const, media
mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1400, 900)
mw.show()


def drop(md, w=None):
    """편집기 viewport 에 실제 끌어 놓기 이벤트."""
    vp = (w or ed).viewport()
    pt = QPointF(20, max(10, vp.height() - 20))
    acts = Qt.DropAction.CopyAction
    for ev in (QDragEnterEvent(pt.toPoint(), acts, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
               QDragMoveEvent(pt.toPoint(), acts, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)):
        QApplication.sendEvent(vp, ev)
    ev = QDropEvent(pt, acts, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(vp, ev)
    return ev.isAccepted()


def to_end():
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)


def html():
    return ed.toHtml()


def media_files():
    from viewer.notes.store import notes_dir
    m = notes_dir() / "media"
    return sorted(m.glob("*.*")) if m.exists() else []


def note_of(p):
    from viewer.notes.store import NotesStore, db_path
    if not db_path().exists():
        return None
    s = NotesStore(create=False)
    try:
        dd = s.find_doc(str(p))
        return s.note_for_doc(dd["doc_id"]) if dd else None
    finally:
        s.close()


try:
    mw.act_toggle_search.setChecked(True); mw._sync_right_layout()
    mw.open_pdf(pa)
    fx.wait_main_open(mw)
    mw._apply_prefs({**mw._prefs, "notes": {"on": True, "img_drop": "ask"}})
    c = mw._notes_ctl
    mw.search_tabs.setCurrentWidget(c.pane)
    pump(lambda: c.pane.lbl_name.text() == "ia.pdf" and not c.pane.editor.isReadOnly(), 8)
    ed = c.pane.editor
    ed.setFocus()

    # ── A ──
    from viewer.widgets.main_view import COPY_SRC_MIME
    chk(COPY_SRC_MIME == media.SRC_MIME, "A. 본문 복사 mime 과 노트 mime 이 같다")
    mw.main_view._current_page = 2
    ex = mw.main_view._copy_src_extra()
    j = json.loads(bytes(ex.get(media.SRC_MIME, b"{}")).decode("utf-8"))
    chk(os.path.normcase(j.get("file", "")) == os.path.normcase(str(pa)) and j.get("page") == 2, "A. MainView 복사가 출처(파일·쪽)를 싣는다", str(j))
    md = QMimeData(); md.setText("quoted words"); md.setData(media.SRC_MIME, bytes(ex[media.SRC_MIME]))
    to_end()
    chk(drop(md), "A. 놓기 받음")
    pump(lambda: "p. 3" in ed.toPlainText(), 6)
    chk("quoted words" in ed.toPlainText() and "(p. 3)" in ed.toPlainText() and "polynote://open?doc=" in html(),
        "A. 글 + 끝에 '(p. N)' 원본 링크", ed.toPlainText()[-60:])

    # ── B ──
    big = QImage(3000, 1000, QImage.Format.Format_RGB32); big.fill(QColor("#3366aa"))
    md = QMimeData(); md.setImageData(big)
    n0 = len(media_files())
    to_end(); drop(md)
    pump(lambda: len(media_files()) > n0 and "note-media:" in html(), 8)
    mf = media_files()
    chk(len(mf) == n0 + 1 and "note-media:" in html(), "B. 클립보드 그림 → 그림 폴더(내용 해시 이름)", str(mf[-1:]))
    if mf:
        q = QImage(str(mf[-1]))
        chk(max(q.width(), q.height()) <= const.NOTE_IMG_MAX_PX, "B. 긴 변 NOTE_IMG_MAX_PX 이하", "%dx%d" % (q.width(), q.height()))
        chk(len(Path(mf[-1]).stem) == 40, "B. 이름은 내용 해시")

    # ── C ──
    from viewer.screenshot import temp_screenshot_dir
    tdir = Path(temp_screenshot_dir()); tdir.mkdir(parents=True, exist_ok=True)
    cut = tdir / "note_test_cut.png"
    ci = QImage(200, 120, QImage.Format.Format_RGB32); ci.fill(QColor("#aa3333")); ci.save(str(cut))
    asked = []
    _q = QMessageBox.exec
    QMessageBox.exec = lambda self: (asked.append(self.text()), 0)[1]
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(cut))])
    n0 = len(media_files())
    to_end(); drop(md)
    pump(lambda: len(media_files()) > n0, 8)
    QMessageBox.exec = _q
    chk(not asked and len(media_files()) == n0 + 1, "C. 캡처 컷은 묻지 않고 그림으로", str(asked))
    cut.unlink()
    pm = QPixmap(160, 90); pm.fill(QColor("#22aa22"))
    mw.main_view._current_page = 4
    to_end(); c.ins.insert_pixmap(pm, ed.textCursor().position())
    pump(lambda: "ia.pdf p.5" in ed.toPlainText(), 8)
    chk("ia.pdf p.5" in ed.toPlainText(), "C. 캡처해 넣기 — 그림 + 출처 '파일 p.N'", ed.toPlainText()[-40:])
    c.save_now(); c.queue.flush()
    pump(lambda: (note_of(pa) or {}).get("body_html", "").count("note-media:") >= 3, 6)
    shas = media.shas_in((note_of(pa) or {}).get("body_html", ""))
    mw.open_pdf(pb); fx.wait_main_open(mw)
    pump(lambda: c.pane.lbl_name.text() == "ib.pdf", 6)
    mw.open_pdf(pa); fx.wait_main_open(mw)
    pump(lambda: c.pane.lbl_name.text() == "ia.pdf" and "quoted" in ed.toPlainText(), 8)
    chk(len(shas) >= 3 and all(s in ed._media for s in shas), "C. 임시 컷을 지운 뒤 다시 열어도 그림이 남음(배경에서 미리 읽음)", "%d/%d" % (len(ed._media), len(shas)))

    # ── D ──
    def pages_md(pairs):
        m = QMimeData()
        m.setData("application/x-polypdf-pages", json.dumps({"src": str(pb), "pages": [[str(pb), p] for p in pairs]}).encode("utf-8"))
        return m
    n0 = len(ed._media)
    to_end(); drop(pages_md([0, 2]))
    pump(lambda: "ib.pdf p.3" in ed.toPlainText(), 10)
    chk("ib.pdf p.1" in ed.toPlainText() and "ib.pdf p.3" in ed.toPlainText() and len(ed._media) == n0 + 2,
        "D. 썸네일 쪽 둘 → 그림 둘 + 캡션 '파일 p.N'")
    asked = []
    _qq = QMessageBox.question
    QMessageBox.question = lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.No)[1]
    before = html()
    to_end(); drop(pages_md(list(range(const.NOTE_MAX_DROP_PAGES + 1))))
    pump(timeout=1.0)
    QMessageBox.question = _qq
    chk(len(asked) == 1 and html() == before, "D. NOTE_MAX_DROP_PAGES 를 넘으면 묻고, 아니오면 넣지 않음", str(asked))

    # ── E ──
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(pb))])
    to_end(); drop(md)
    pump(lambda: ed.toPlainText().rstrip().endswith("ib.pdf"), 6)
    import re
    links = re.findall(r'href="(polynote://open\?doc=[^"&]+)"', html())
    chk(bool(links), "E. PDF 끌기 → 원본 링크", str(links[-1:]))
    if links:
        c.ins.follow(links[-1])
        pump(lambda: mw.main_view.current_file() and os.path.normcase(str(mw.main_view.current_file())) == os.path.normcase(str(pb)), 8)
        chk(os.path.normcase(str(mw.main_view.current_file())) == os.path.normcase(str(pb)), "E. 링크를 따라가면 그 PDF 를 연다")
        page_links = re.findall(r'href="(polynote://open\?doc=[^"]+page=3)"', ed.toHtml().replace("&amp;", "&"))
        mw.open_pdf(pa); fx.wait_main_open(mw)
        pump(lambda: c.pane.lbl_name.text() == "ia.pdf" and not ed.isReadOnly(), 8)
        page_links = re.findall(r'href="(polynote://open\?doc=[^"]+?page=3)"', ed.toHtml().replace("&amp;", "&"))
        if page_links:
            c.ins.follow(page_links[0])
            pump(lambda: os.path.normcase(str(mw.main_view.current_file())) == os.path.normcase(str(pb))
                 and mw.main_view.current_page() == 2, 8)
        chk(bool(page_links) and mw.main_view.current_page() == 2, "E. 쪽 링크면 그 쪽(p.3)", str(mw.main_view.current_page()))
        mw.open_pdf(pa); fx.wait_main_open(mw)
        pump(lambda: c.pane.lbl_name.text() == "ia.pdf" and not ed.isReadOnly(), 8)

    # ── F ──
    photo = tmp / "photo.png"
    pi = QImage(300, 200, QImage.Format.Format_RGB32); pi.fill(QColor("#ffaa00")); pi.save(str(photo))
    asked = []

    def fake_exec(self):
        asked.append(self.text())
        self.checkBox().setChecked(True)
        btn = next(b for b in self.buttons() if b.text() == "그림으로 넣기" or b.text() == "Insert as image")
        self._picked = btn
        return 0
    _ex, _cb = QMessageBox.exec, QMessageBox.clickedButton
    QMessageBox.exec = fake_exec
    QMessageBox.clickedButton = lambda self: getattr(self, "_picked", None)
    n0 = len(media_files())
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(photo))])
    to_end(); drop(md)
    pump(lambda: len(media_files()) > n0, 6)
    chk(len(asked) == 1 and len(media_files()) == n0 + 1, "F. 그림 파일 — 묻고 그림으로", str(asked))
    chk(mw._prefs["notes"].get("img_drop") == "embed", "F. '다음부터 묻지 않음' 이면 기억(embed)")
    asked.clear()
    pi.fill(QColor("#00aaff")); pi.save(str(photo))
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(photo))])
    n0 = len(media_files())
    to_end(); drop(md)
    pump(lambda: len(media_files()) > n0, 6)
    chk(not asked and len(media_files()) == n0 + 1, "F. 기억한 뒤에는 묻지 않음")
    mw._prefs["notes"]["img_drop"] = "link"
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(photo))])
    to_end(); drop(md)
    pump(lambda: "photo.png" in ed.toPlainText(), 6)
    chk("photo.png" in ed.toPlainText() and 'href="file:' in html(), "F. link 기억이면 파일 링크로")
    QMessageBox.exec, QMessageBox.clickedButton = _ex, _cb

    # ── G ──
    c.save_now(); c.queue.flush(); pump(timeout=0.3)
    s_txt = tmp / "sum.txt"; s_txt.write_bytes("요약 첫 줄\n둘째 줄".encode("cp949"))
    s_md = tmp / "sum.md"; s_md.write_text("# 큰 제목\n\n- 항목 하나\n- 항목 둘\n", encoding="utf-8")
    s_html = tmp / "sum.html"; s_html.write_text('<p style="font-size:40px;color:red">html 요약</p><script>x()</script>', encoding="utf-8")
    import docx
    dd = docx.Document(); dd.add_heading("Docx Head", 1); dd.add_paragraph("docx body line"); dd.save(str(tmp / "sum.docx"))
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(p)) for p in (s_txt, s_md, s_html, tmp / "sum.docx", pb)])
    to_end(); drop(md)
    pump(lambda: "docx body line" in ed.toPlainText(), 10)
    pt = ed.toPlainText()
    day = time.strftime("%Y-%m-%d")
    chk("AI 요약 — sum.txt (%s)" % day in pt and "요약 첫 줄" in pt, "G. txt(cp949) — 제목 아래 내용째", pt[-200:])
    chk("항목 하나" in pt and "큰 제목" in pt, "G. md — 마크다운을 꼴로")
    chk("html 요약" in pt and "x()" not in pt and "font-size:40px" not in html(), "G. html — 꼴·스크립트 걷음")
    chk("Docx Head" in pt and "docx body line" in pt, "G. docx — 제목·문단")
    blk = ed.document().begin()
    heads = []
    while blk.isValid():
        if blk.text().startswith("AI 요약 — "):
            heads.append(blk.blockFormat().headingLevel())
        blk = blk.next()
    chk(heads == [2, 2, 2, 2], "G. 요약 제목은 제목2", str(heads))
    chk(pt.rstrip().endswith("ib.pdf"), "G. pdf 는 링크")
    c.save_now(); c.queue.flush(); pump(timeout=0.3)
    n = note_of(pa)
    con = _orig_connect(str(Path(n and __import__("viewer.notes.store", fromlist=["db_path"]).db_path())))
    kinds = [r[0] for r in con.execute("SELECT kind FROM revisions WHERE note_id=?", (n["note_id"],))]
    con.close()
    chk("import" in kinds, "G. 넣기 전 판이 이력(import)에", str(kinds))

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
