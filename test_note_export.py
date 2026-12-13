# -*- coding: utf-8 -*-
"""노트 P4 — 내보내기(261211-57, 노트 SOT §11·§15.3 test_note_export).

A. `_note` 이름·폴더 규칙 — 지정 폴더, 없는 폴더면 원본 폴더, 있으면 ' (2)'
B. 전체 복사 — HTML(APA·본문·원본 file 링크·그림 파일 주소)과 평문, Windows 'HTML Format' 머리 위치가 맞음
C. PDF — APA·본문·태그·프로젝트·그림, 원본·쪽 링크가 살아 있는 하이퍼링크(file:///…), polynote 링크는 '파일 p.N'
D. Word — 보조 프로세스로(진행 창), 제목·APA·본문·그림·'원본: 경로'·링크는 '글 (주소)'
E. HWPX — 같은 항목(글·그림)
F. [내보내기 ▾] 메뉴 아래 개인정보 한 줄(눌리지 않음)
G. 메인 스레드는 notes.db 를 열지 않음
"""
import os, sys, time, shutil, tempfile, json, threading, traceback, sqlite3, re
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")     # 오프스크린 Qt 는 글꼴이 없어 PDF 에 글자가 빠진다(test_i18n_help_pdf 와 같음)
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_export")
from PyQt6.QtCore import QStandardPaths, Qt, QMimeData, QPointF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QInputMethodEvent
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 내보내기", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="note_exp_"))
pa = tmp / "ea.pdf"
shutil.copy(fx.text_pdf(), pa)
import fitz
d = fitz.open(str(pa)); d.set_metadata({"title": "Export Probe Title", "author": "Kim, Minsu"}); d.saveIncr(); d.close()

from viewer.app import MainWindow
from viewer.notes import export, media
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


def trigger(label_part):
    act = next(a for a in c.pane.export_menu.actions() if label_part in a.text())
    act.trigger()


try:
    # ── A ──
    src = tmp / "x.pdf"; src.write_bytes(b"%PDF-1.4")
    ed_dir = tmp / "outdir"; ed_dir.mkdir()
    chk(export.out_path(str(src), "docx", str(ed_dir)) == ed_dir / "x_note.docx", "A. 지정 폴더에 <원본>_note.docx")
    chk(export.out_path(str(src), "pdf", str(tmp / "gone")) == tmp / "x_note.pdf", "A. 없는 폴더면 원본 폴더")
    (tmp / "x_note.pdf").write_bytes(b"x")
    chk(export.out_path(str(src), "pdf", "") == tmp / "x_note (2).pdf", "A. 있으면 ' (2)' — 덮어쓰지 않음")
    from viewer.clipboard_util import cf_html
    raw = cf_html("<b>가</b>")
    hd = raw.decode("utf-8", "replace")
    sf = int(re.search(r"StartFragment:(\d+)", hd).group(1)); ef = int(re.search(r"EndFragment:(\d+)", hd).group(1))
    chk(raw[sf:ef].decode("utf-8") == "<b>가</b>", "B. 'HTML Format' 머리의 조각 위치가 맞음(바이트)")

    mw.act_toggle_search.setChecked(True); mw._sync_right_layout()
    mw.open_pdf(pa)
    fx.wait_main_open(mw)
    mw._apply_prefs({**mw._prefs, "notes": {"on": True, "img_drop": "embed", "export_dir": ""}})
    c = mw._notes_ctl
    mw.search_tabs.setCurrentWidget(c.pane)
    pump(lambda: c.pane.lbl_name.text() == "ea.pdf" and not c.pane.editor.isReadOnly(), 8)
    pump(lambda: "Export Probe Title" in c.pane.apa.text(), 8) if hasattr(c.pane.apa, "text") else pump(timeout=1)
    ed = c.pane.editor
    ed.setFocus()
    to_end(); type_text("body words for export")
    mw.main_view._current_page = 1
    md = QMimeData(); md.setText("quoted line")
    md.setData(media.SRC_MIME, json.dumps({"file": str(pa), "page": 1}).encode("utf-8"))
    to_end(); drop(md)
    pump(lambda: "(p. 2)" in ed.toPlainText(), 6)
    img = QImage(300, 200, QImage.Format.Format_RGB32); img.fill(QColor("#cc5500"))
    md = QMimeData(); md.setImageData(img)
    to_end(); drop(md)
    pump(lambda: "note-media:" in ed.toHtml(), 8)
    mw.bookmark_tree._tags.set(str(pa), ["probe_tag"])
    c.pick_projects([])
    c.save_now(); c.queue.flush(); pump(timeout=0.5)

    # ── B ──
    QApplication.clipboard().clear()
    trigger("전체 복사")
    pump(lambda: "body words" in (QApplication.clipboard().text() or ""), 8)
    mdc = QApplication.clipboard().mimeData()
    h = mdc.html() if mdc is not None else ""
    t = QApplication.clipboard().text() or ""
    chk("Export Probe Title" in h and "body words" in h and "file:///" in h, "B. 전체 복사 HTML — APA·본문·원본 링크", h[:200])
    chk("ea.pdf p.2" in h and "polynote:" not in h, "B. polynote 링크는 '파일 p.N' file 링크로")
    chk(re.search(r'<img[^>]+src="file:///[^"]+\.(png|jpg)"', h) is not None, "B. 그림은 그림 파일 주소로")
    chk("body words" in t and "Export Probe Title" in t and "<" not in t, "B. 평문도 함께")

    # ── C ──
    trigger("PDF")
    pump(lambda: (tmp / "ea_note.pdf").exists() and "ea_note.pdf" in c.pane.last_notice, 20)   # 261211-78: 한 일은 상태 줄(last_notice)
    out = tmp / "ea_note.pdf"
    chk(out.exists(), "C. ea_note.pdf 를 원본 폴더에")
    if out.exists():
        dd = fitz.open(str(out))
        txt = "".join(p.get_text() for p in dd)
        links = [l for p in dd for l in p.get_links()]      # file:// 링크는 PyMuPDF 가 실행 링크(file·page)로 읽는다
        uris = [(l.get("uri") or l.get("file") or "", l.get("page")) for l in links]
        nimg = sum(len(p.get_images()) for p in dd)
        dd.close()
        chk("Export Probe Title" in txt and "body words" in txt and "#probe_tag" in txt, "C. APA·본문·태그", txt[:200])
        chk(any(u.lower().endswith("ea.pdf") and pg in (None, -1) for u, pg in uris), "C. 원본 하이퍼링크(file)", str(uris))
        chk(any(u.lower().endswith("ea.pdf") and pg == 1 for u, pg in uris), "C. 쪽 링크(#page=2 → 쪽 2)", str(uris))
        chk("ea.pdf p.2" in txt, "C. polynote 링크는 '파일 p.N' 으로")
        chk(nimg >= 1, "C. 그림이 들어감", str(nimg))

    # ── D ──
    trigger("Word")
    pump(lambda: (tmp / "ea_note.docx").exists(), 60)
    pump(lambda: "ea_note.docx" in c.pane.last_notice, 10)
    out = tmp / "ea_note.docx"
    chk(out.exists() and not Path(str(out) + ".part").exists(), "D. ea_note.docx (보조 프로세스)")
    if out.exists():
        import docx
        dx = docx.Document(str(out))
        paras = [p.text for p in dx.paragraphs]
        allt = "\n".join(paras)
        chk(paras and paras[0] == "ea.pdf", "D. 첫 줄 제목(파일 이름)", str(paras[:2]))
        chk("Export Probe Title" in allt and "body words" in allt, "D. APA·본문")
        chk(re.search(r"ea\.pdf p\.2 \(file:///[^)]+#page=2\)", allt) is not None, "D. 링크는 '글 (주소)'", allt[-300:])
        chk(any(p.startswith("원본:") and p.endswith("ea.pdf") for p in paras) or any("ea.pdf" in p and ":" in p for p in paras[-2:]),
            "D. 끝에 '원본: 경로'")
        chk(len(dx.inline_shapes) >= 1, "D. 그림", str(len(dx.inline_shapes)))

    # ── E ──
    trigger("hwpx")
    pump(lambda: (tmp / "ea_note.hwpx").exists(), 60)
    out = tmp / "ea_note.hwpx"
    chk(out.exists(), "E. ea_note.hwpx (보조 프로세스)")
    if out.exists():
        from hwpx import HwpxDocument
        hx = HwpxDocument.open(str(out))
        ht = hx.text.plain() if hasattr(hx, "text") and hasattr(hx.text, "plain") else hx.export_text()
        nimg = len(hx.list_images()) if hasattr(hx, "list_images") else 0
        chk("Export Probe Title" in ht and "body words" in ht and "ea.pdf p.2" in ht, "E. APA·본문·링크 글", ht[:200])
        chk(nimg >= 1, "E. 그림", str(nimg))

    # ── F ──
    last = c.pane.export_menu.actions()[-1]
    chk("이 PC 경로" in last.text() and not last.isEnabled(), "F. 메뉴 아래 개인정보 한 줄", last.text())

    # ── G ──
    chk(not _main_db, "G. 메인 스레드는 notes.db 를 열지 않는다", "\n".join(_main_db[:2]))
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
