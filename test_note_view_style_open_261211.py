# -*- coding: utf-8 -*-
"""261211-77(노트 SOT §5.1·§6.1.1·§11.4, 입력 SOT §3.2, 사용자 지시·결정): 노트창 확대·축소 · 스타일 바꾸기 · 내보낸 뒤 열기 묻기.

실제 `MainWindow`(노트 켬)·`NotesController`·`NoteEditor`·`Exporter` 를 오프스크린으로, 시험 설정 폴더.
A. 노트 편집기에 포커스가 있으면 상태 줄 확대·원래대로 단추와 Ctrl+휠이 노트 보기 배율을 바꾸고(본문 배율 그대로), `view_scales.note` 에 기억
   — 포커스가 본문이면 본문 배율. 노트창을 다시 만들어도 기억한 배율
B. 스타일 — 제목1 단추 오른쪽 누르기 → '스타일 수정'(제목1·제목2·본문·글자색, 자간 없음) → [확인] 하면 지금 노트의 제목1·본문이 바뀌고
   따로 바꾼 글자는 그대로, `note_styles.json` 에 기억, 다른 노트는 열 때 맞춤(meta 없는 종전 노트도), 내보내기 항목 크기·굵게
C. 내보낸 뒤 열기 — PDF 는 [2창에 열기]·[다른 리더로 열기]·[열지 않음]: 2창이면 2단이 켜지고 오른쪽 창에 그 PDF, 다른 리더면 시스템 열기.
   Word 는 [열기]·[열지 않음]. 창 사이 `open_right` 요청도 2창에. PolyNote 는 받는 창이 없으면 본 뷰어를 띄운다
수정 전 코드: A·B·C 실패(노트창은 확대 대상이 아님·오른쪽 누르기 없음·묻지 않음).
"""
import os, sys, time, shutil, tempfile, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_view_style_77")
from PyQt6.QtCore import QStandardPaths, Qt, QPoint, QPointF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QWheelEvent, QTextCursor, QColor, QTextCharFormat
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 보기·스타일·열기", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=8.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


def wheel(w, dy, mods=Qt.KeyboardModifier.ControlModifier):
    pos = QPointF(w.width() / 2, w.height() / 2)
    ev = QWheelEvent(pos, w.mapToGlobal(pos), QPoint(0, 0), QPoint(0, dy), Qt.MouseButton.NoButton, mods,
                     Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(w, ev)


tmp = Path(tempfile.mkdtemp(prefix="note77_"))
pdf = tmp / "doc77.pdf"
shutil.copy(fx.text_pdf(), pdf)
rc = 1
try:
    from viewer.app import MainWindow
    from viewer.notes import styles as S, export
    from viewer import settings_store
    sp = settings_store.settings_path(S.STYLE_FILE)
    if sp.exists():
        sp.unlink()
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1500, 900); mw.show(); mw.activateWindow(); pump()
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
    ctl = mw._notes_ctl

    def show_note():
        mw.act_toggle_search.setChecked(True)
        mw.search_tabs.setCurrentWidget(mw._notes_ctl.pane)
        pump()
    mw.open_pdf(pdf)
    fx.wait_main_open(mw)                                  # 검사 작성 SOT §14.7.2 의 28
    show_note()
    ctl.doc_changed()
    ed = ctl.pane.editor
    pump(lambda: ctl._loaded_for == str(pdf) and not ed.isReadOnly(), 8)

    try:
        # ── A ──
        ed.setFocus(); pump(lambda: QApplication.focusWidget() is ed, 2)
        z_main = getattr(mw.main_view, "_zoom", None)
        mw._zoom_step(+1); pump(timeout=0.1)
        chk(ed.view_zoom() > 1.01, "A1 노트에 포커스 — 확대가 노트 보기 배율을 키운다", str(ed.view_zoom()))
        chk(z_main is None or abs(mw.main_view._zoom - z_main) < 1e-6, "A2 본문 배율은 그대로")
        chk(abs((mw._prefs.get("view_scales") or {}).get("note", 1.0) - ed.view_zoom()) < 1e-6, "A3 view_scales.note 에 기억",
            str(mw._prefs.get("view_scales")))
        z1 = ed.view_zoom()
        wheel(ed.viewport(), 120); pump(timeout=0.1)
        chk(ed.view_zoom() > z1 + 0.01, "A4 편집기 안 Ctrl+휠도 노트 배율", str((z1, ed.view_zoom())))
        html_before = ed.toHtml()
        mw._zoom_step(0); pump(timeout=0.1)
        chk(abs(ed.view_zoom() - 1.0) < 1e-6 and ed.toHtml() == html_before, "A5 원래대로 = 100%, 저장 HTML 그대로", str(ed.view_zoom()))
        mw._zoom_step(+1); pump(timeout=0.1)
        zk = ed.view_zoom()
        mw.main_view.setFocus(); mw.main_view.view.setFocus() if hasattr(mw.main_view, "view") else None
        pump(timeout=0.1)
        zm = getattr(mw.main_view, "_zoom", None)
        mw._zoom_step(+1); pump(timeout=0.2)
        chk(abs(ed.view_zoom() - zk) < 1e-6 and (zm is None or mw.main_view._zoom > zm), "A6 포커스가 본문이면 본문 배율", str((zk, ed.view_zoom(), zm)))
        mw._apply_prefs({**mw._prefs, "notes": {"on": False}}); pump()
        mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
        chk(ctl.pane is not None and abs(ctl.pane.editor.view_zoom() - zk) < 1e-6, "A7 노트창을 다시 만들어도 기억한 배율",
            str(ctl.pane.editor.view_zoom() if ctl.pane else None))
        ctl.pane.editor.set_view_zoom(1.0)
        show_note()
        ctl.doc_changed()
        ed = ctl.pane.editor
        pump(lambda: ctl._loaded_for == str(pdf) and not ed.isReadOnly(), 8)

    except Exception:
        import traceback; traceback.print_exc()
        fails.append('A 예외')
    try:
        # ── B ──
        ed.setFocus()
        ed.setPlainText("Head line\nbody plain text big")
        c = ed.textCursor(); c.movePosition(QTextCursor.MoveOperation.Start); ed.setTextCursor(c)
        ed.set_heading(1)
        blk = ed.document().findBlockByNumber(1)
        c = QTextCursor(blk); c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor, 0)
        c.setPosition(blk.position() + blk.text().index("big")); c.setPosition(blk.position() + len(blk.text()), QTextCursor.MoveMode.KeepAnchor)
        f = QTextCharFormat(); f.setFontPointSize(30.0); f.setForeground(QColor("#00aa00")); c.mergeCharFormat(f)
        ctl._dirty = True; ctl.save_now(); ctl.queue.flush(); pump(timeout=0.3)

        from viewer.widgets import text_style_dialog as TSD
        import viewer.modal_util as MU
        seen = {}
        _rm = MU.run_modal

        def fake_modal(dlg):
            if isinstance(dlg, TSD.TextStyleDialog):
                seen["keys"] = [dlg.cmb_key.itemData(k) for k in range(dlg.cmb_key.count())]
                seen["start"] = dlg.current_key()
                seen["color_btn"] = dlg.btn_color is not None
                seen["spacing_hidden"] = not dlg.sp_sp.isVisibleTo(dlg)
                dlg._vals["h1"].update({"size_pt": 22.0, "color": "#cc0000", "family": "Batang"})
                dlg._vals["body"].update({"size_pt": 12.0})
                return 1
            return _rm(dlg)
        MU.run_modal = fake_modal
        try:
            b = ctl.pane.buttons["h1"]
            b.customContextMenuRequested.emit(QPoint(3, 3)); pump(timeout=0.2)
        finally:
            MU.run_modal = _rm
        chk(seen.get("keys") == ["h1", "h2", "body"] and seen.get("start") == "h1" and seen.get("color_btn") and seen.get("spacing_hidden"),
            "B1 제목1 오른쪽 누르기 → '스타일 수정'(제목1·제목2·본문·글자색, 자간·줄간격 없음)", str(seen))

        def frag_fmt(block_no, text):
            bl = ed.document().findBlockByNumber(block_no)
            it = bl.begin()
            while not it.atEnd():
                fr = it.fragment()
                if text in fr.text():
                    return fr.charFormat()
                it += 1
            return None
        h = frag_fmt(0, "Head")
        chk(h is not None and abs(h.fontPointSize() - 22.0) < 0.1 and h.foreground().color().name() == "#cc0000",
            "B2 지금 노트의 제목1 문단이 새 크기·색", str(h and (h.fontPointSize(), h.foreground().color().name())))
        bp = frag_fmt(1, "plain")
        bg = frag_fmt(1, "big")
        bsz = (bp.fontPointSize() or ed.document().defaultFont().pointSizeF()) if bp is not None else 0   # 칸이 없으면 문서 기본 글꼴(= 본문)
        chk(abs(bsz - 12.0) < 0.1, "B3 본문도 새 크기", str(bsz))
        chk(bg is not None and abs(bg.fontPointSize() - 30.0) < 0.1 and bg.foreground().color().name() == "#00aa00",
            "B4 따로 키운 글자·색은 그대로", str(bg and (bg.fontPointSize(), bg.foreground().color().name())))
        chk(ctl._dirty or ctl._timer.isActive(), "B5 고친 것으로 저장된다")
        pump(lambda: sp.exists(), 3)
        st = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
        chk(st.get("styles", {}).get("h1", {}).get("size_pt") == 22.0, "B6 note_styles.json 에 기억", str(st))
        ctl.save_now(); ctl.queue.flush(); pump(timeout=0.3)
        saved = ed.html_for_save()
        chk('name="note-styles"' in saved, "B7 저장 HTML 머리에 그때의 스타일")
        # 다른 노트(옛 스타일로 저장된 것) — 열 때 맞춤
        from viewer.notes.editor import NoteEditor
        old = S.defaults()
        e_old = NoteEditor()
        e_old.set_styles(old, restyle=False)
        e_old.setPlainText("T\nbody")
        cc = e_old.textCursor(); cc.movePosition(QTextCursor.MoveOperation.Start); e_old.setTextCursor(cc); e_old.set_heading(1)
        legacy = e_old.toHtml()                                 # meta 없는 종전 노트
        e_new = NoteEditor()
        e_new.set_styles(ctl.styles(), restyle=False)
        e_new.load_html(legacy)
        f0 = e_new.document().findBlockByNumber(0).begin().fragment().charFormat()
        f1 = e_new.document().findBlockByNumber(1).begin().fragment().charFormat()
        chk(abs(f0.fontPointSize() - 22.0) < 0.1 and abs(f1.fontPointSize() - 12.0) < 0.1 and not e_new.document().isModified(),
            "B8 다른 노트(meta 없는 종전 노트)는 열 때 새 스타일로 보인다", str((f0.fontPointSize(), f1.fontPointSize())))
        items = export.to_items({"name": "n", "path": str(pdf), "html": legacy, "apa": "", "dates": "", "tags": [], "projects": [],
                                 "docs": {}, "images": {}, "styles": ctl.styles()})
        heads = [it[1] for it in items if it[0] == "text" and it[1].get("text") == "T"]
        chk(heads and heads[0].get("size") == 22.0 and heads[0].get("color") == 0xCC0000, "B9 Word·HWPX 항목에 크기·색", str(heads))
        html2 = S.restyle_html(legacy, ctl.styles())
        chk('name="note-styles"' in html2 and "22pt" in html2, "B10 내보낼 HTML 도 새 스타일")

    except Exception:
        import traceback; traceback.print_exc()
        fails.append('B 예외')
    try:
        # ── C ──
        exp = ctl.exp
        pdf_out = tmp / "out_note.pdf"
        shutil.copy(pdf, pdf_out)
        got = {}

        _mx = QMessageBox.exec

        def click_later(label):
            def fake_exec(box, *a, **k):                         # 묻는 창의 단추를 사람처럼 누른다(modal_guard 대신)
                got["buttons"] = [bb.text() for bb in box.buttons()]
                for bb in box.buttons():
                    if bb.text() == label:
                        bb.click()
                return 0
            QMessageBox.exec = fake_exec
        click_later("2창에 열기")
        how = exp.ask_open(str(pdf_out))
        chk(how == "right" and got.get("buttons") == ["2창에 열기", "다른 리더로 열기", "열지 않음"], "C1 PDF — 세 단추, [2창에 열기]",
            str((how, got)))
        docx_out = tmp / "out_note.docx"
        docx_out.write_bytes(b"x")
        got.clear()
        click_later("열지 않음")
        how = exp.ask_open(str(docx_out))
        chk(how == "" and got.get("buttons") == ["열기", "열지 않음"], "C2 Word — [열기]·[열지 않음]", str((how, got)))
        QMessageBox.exec = _mx
        exp.ask_open = lambda d: "right"
        exp._finished(str(pdf_out)); pump(timeout=1.0)
        cur1 = mw._mv[1].current_file() if len(mw._mv) > 1 else None
        chk(mw.act_split.isChecked() and cur1 and Path(cur1).name == pdf_out.name, "C3 내보낸 뒤 [2창에 열기] — 2단 켜고 오른쪽 창에", str(cur1))
        opened = []
        from PyQt6.QtGui import QDesktopServices
        _ou = QDesktopServices.openUrl
        QDesktopServices.openUrl = staticmethod(lambda u: opened.append(u.toLocalFile()) or True)
        try:
            exp.ask_open = lambda d: "ext"
            exp._finished(str(docx_out))
        finally:
            QDesktopServices.openUrl = _ou
        chk(opened and Path(opened[0]).name == docx_out.name, "C4 [열기]/[다른 리더로 열기] — 시스템 기본 프로그램", str(opened))
        mw.act_split.setChecked(False); pump(timeout=0.5)
        pdf2 = tmp / "peer77.pdf"
        shutil.copy(pdf, pdf2)
        r = mw._on_instance_request("open_right", str(pdf2)); pump(timeout=1.0)
        cur1 = mw._mv[1].current_file() if len(mw._mv) > 1 else None
        chk(r.get("ok") and mw.act_split.isChecked() and cur1 and Path(cur1).name == pdf2.name, "C5 창 사이 open_right — 2창에 연다", str((r, cur1)))
        from viewer.notes import standalone
        import viewer.instance_link as IL
        launched = []
        _siv, _sor = standalone.open_in_viewer, IL.send_open_right
        standalone.open_in_viewer = lambda p, popen=None: launched.append(p)
        IL.send_open_right = lambda p: False
        try:
            from PyQt6.QtWidgets import QWidget
            hw = QWidget()
            host = standalone.NoteHost(hw)
            ok = host.open_in_right_pane(str(pdf2))
        finally:
            standalone.open_in_viewer, IL.send_open_right = _siv, _sor
        chk(ok is False and launched == [str(pdf2)], "C6 PolyNote — 받는 창이 없으면 본 뷰어를 띄워 연다", str((ok, launched)))
    except Exception:
        import traceback; traceback.print_exc()
        fails.append('C 예외')
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
