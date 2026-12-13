# -*- coding: utf-8 -*-
"""노트 P5 — PolyNote 부속 프로그램(261211-57, 노트 SOT §12·§15.3 test_note_app).

실제 `NoteAppWindow`·본 `MainWindow` 를 오프스크린으로, 시험 설정 폴더(노트 DB·열람 이력 DB 는 검사가 만든 가짜).
A. 날짜 탭 — 오늘이 맨 위, 노트 고친 날·(열람 이력이 켜져 있으면) 본 날도
B. 가운데 — 그날 고친 노트 파일 + '본 기록만'(흐림), 고르면 오른쪽에 그 노트(본 뷰어와 같은 노트창)
C. PolyNote 에서 쓴 글이 notes.db 에 저장
D. 프로젝트 탭 — 프로젝트·그 프로젝트 파일, [새로]
E. 파일명 탭 — 노트 있는 파일, 가운데 없음
F. 찾기 칸 — 본문 낱말로 찾기
G. 끝에서 한 번 더 아래로(PageDown) → 묻고 다음 파일, cross_file_nav 끄면 넘어가지 않음
H. [원본 보기] — 본 뷰어 실행 파일에 경로를 넘김
I. 묶음 내보내기(PDF) — 차례 + 파일마다 장
J. 단일 실행 말 — v1 show·v1 open, 더 큰 판·모르는 말은 무시
K. 본 창 [노트] 아이콘 — [모드][노트][명함], '노트 사용' 끄면 숨김, 누르면 --note <지금 PDF>
L. 닫으면 쓰던 노트를 저장
M. 메인 스레드는 notes.db 를 열지 않음
N. F5 전체 화면 — 노트 본문만(왼쪽·가운데·머리 줄·노트 머리 숨김), 쓰기·다음 파일 그대로, Esc·F5 로 되살림(§12.4)
O. 확대·축소 — Ctrl+=·Ctrl+-·Ctrl+휠(보기만: 저장 HTML 그대로·글 높이만 커짐), 창 아래 [확대]·[원래 크기]·[축소](261211-84 — 보통 창에서도), 전체 화면 배율은 polynote.json 에 기억(§12.4)
"""
import os, sys, time, shutil, tempfile, threading, traceback, sqlite3
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_app")
from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QInputMethodEvent
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "PolyNote", echo=False)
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


tmp = Path(tempfile.mkdtemp(prefix="note_app_"))
pa, pb, pc, ps = tmp / "na.pdf", tmp / "nb.pdf", tmp / "nc.pdf", tmp / "seen.pdf"
for p in (pa, pb, pc, ps):
    shutil.copy(fx.text_pdf(), p)

# ── 가짜 자료: 노트 둘(오늘), 노트 하나(어제), 프로젝트, 열람 이력 ──
from viewer.notes.store import NotesStore, day_of
from viewer.notes import standalone
st = NotesStore()
now = time.time()
yday = now - 86400
for p, txt, at in ((pa, "alpha first note", now - 60), (pb, "bravo second note", now - 30), (pc, "charlie older note", yday)):
    did = st.ensure_doc(str(p))
    st.save_note(did, "<p>%s</p>" % txt, txt, 0, at=at)
pid = st.add_project("ProjX")
st.set_note_projects(st.note_for_doc(st.find_doc(str(pa))["doc_id"])["note_id"], [pid])
st.close()
from viewer import read_history
cs = read_history.CentralStore()
key = read_history.norm(str(ps))
cs.conn.execute("INSERT INTO files(key, path, fp, pages, last_page, last_at, last_user) VALUES(?,?,?,?,?,?,?)",
                (key, str(ps), "", 1, 0, now, "u"))
cs.conn.execute("INSERT INTO sessions(uid, key, user, host, opened, closed, start_page, end_page, pages_seen, active_s, deco_pages) "
                "VALUES('s1', ?, 'u', 'h', ?, ?, 0, 0, 1, 10, 0)", (key, now - 100, now - 90))
cs.conn.commit()
cs.close()
sqlite3.connect = _spy_connect

win = None
mw = None
try:
    win = standalone.NoteAppWindow()
    win.host._prefs["read_history"] = {"on": True}
    win.show()
    win.refresh_left()
    today = day_of(now)
    pump(lambda: win.lst_days.count() >= 2, 8)
    days = [win.lst_days.item(k).data(Qt.ItemDataRole.UserRole) for k in range(win.lst_days.count())]
    chk(days and days[0] == today, "A. 오늘이 맨 위", str(days))
    chk(day_of(yday) in days, "A. 노트 고친 날(어제)도", str(days))
    # ── B ──
    pump(lambda: win.lst_mid.count() >= 3, 8)
    mids = [win.lst_mid.item(k).text() for k in range(win.lst_mid.count())]
    chk(mids[:2] == ["na.pdf", "nb.pdf"], "B. 그날 고친 노트 파일(시각 차례)", str(mids))
    seen = [win.lst_mid.item(k) for k in range(win.lst_mid.count()) if win.lst_mid.item(k).data(standalone.SEEN_ROLE)]
    chk(len(seen) == 1 and "seen.pdf" in seen[0].text() and seen[0].font().italic(), "B. 본 기록만 — 흐린 기울임", str(mids))
    ed = win.ctl.pane.editor
    pump(lambda: "alpha first note" in ed.toPlainText(), 8)
    chk(win.ctl.pane.lbl_name.text() == "na.pdf" and "alpha first note" in ed.toPlainText(), "B. 고르면 오른쪽에 그 노트")
    chk(win.ctl.pane.apa is not None and win.ctl.pane.history is not None and "export" in win.ctl.pane.buttons,
        "B. 본 뷰어와 같은 노트창(APA·이력·내보내기)")

    # ── C ──
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)
    ev = QInputMethodEvent(); ev.setCommitString(" typed in polynote"); QApplication.sendEvent(ed, ev)
    win.ctl.save_now(); win.ctl.queue.flush(); pump(timeout=0.3)
    box = {}
    win.ctl.queue.submit(lambda: win.ctl._store().note_for_doc(win.ctl._store().find_doc(str(pa))["doc_id"])["body_text"],
                         lambda r: box.setdefault("t", r))
    pump(lambda: "t" in box, 5)
    chk("typed in polynote" in str(box.get("t")), "C. PolyNote 에서 쓴 글이 저장")

    # ── G ──
    asked = []
    _q = QMessageBox.question
    QMessageBox.question = lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Yes)[1]
    ed.setFocus()
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)
    QTest.keyClick(ed, Qt.Key.Key_PageDown)
    pump(lambda: win.ctl.pane.lbl_name.text() == "nb.pdf", 6)
    chk(asked and win.ctl.pane.lbl_name.text() == "nb.pdf", "G. 끝에서 PageDown → 묻고 다음 파일", str(asked))
    win.host._prefs["cross_file_nav"] = False
    asked.clear()
    pump(lambda: "bravo" in ed.toPlainText(), 6)
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)
    QTest.keyClick(ed, Qt.Key.Key_PageDown)
    pump(timeout=0.3)
    chk(not asked and win.ctl.pane.lbl_name.text() == "nb.pdf", "G. cross_file_nav 끄면 넘어가지 않음")
    win.host._prefs["cross_file_nav"] = True

    # ── N (§12.4 전체 화면) ──
    pn = win.ctl.pane
    left0, mid0 = win.split.widget(0), win.split.widget(1)
    sizes0 = win.split.sizes()
    ed.setFocus()
    QTest.keyClick(ed, Qt.Key.Key_F5)
    pump(lambda: win.isFullScreen(), 3)
    chk(win.isFullScreen() and not left0.isVisible() and not mid0.isVisible() and not win.btn_open.isVisible(),
        "N. F5 — 전체 화면, 왼쪽·가운데·[원본 보기] 숨김", str((win.isFullScreen(), left0.isVisible(), mid0.isVisible())))
    chk(ed.isVisible() and pn.lbl_name.isVisible() and pn.buttons["h1"].isVisible()
        and not any(w.isVisible() for w in (pn.lbl_dates, pn.apa, getattr(pn, "meta", None) or pn.tags, pn.history)),
        "N. 노트 본문만 — 파일 이름·도구 줄·편집기 남고 날짜·APA·태그·프로젝트·이력 숨김")
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)
    QTest.keyClicks(ed, " fullview")
    chk("fullview" in ed.toPlainText(), "N. 전체 화면에서도 쓰기")
    asked.clear()
    win.step_file(-1)
    pump(lambda: pn.lbl_name.text() == "na.pdf", 6)
    chk(pn.lbl_name.text() == "na.pdf" and not pn.apa.isVisible() and win.isFullScreen(), "N. 다음·앞 파일로 넘겨도 본문만", pn.lbl_name.text())
    QTest.keyClick(ed, Qt.Key.Key_Escape)
    pump(lambda: not win.isFullScreen(), 3)
    chk(not win.isFullScreen() and left0.isVisible() and mid0.isVisible() and win.btn_open.isVisible() and pn.apa.isVisible() and pn.history.isVisible(),
        "N. Esc — 전 모양으로(칸·머리 되살림)")
    pump(timeout=0.2)
    chk(all(abs(a - b) <= 2 for a, b in zip(win.split.sizes(), sizes0)), "N. 칸 너비 되살림", str((win.split.sizes(), sizes0)))
    QTest.keyClick(ed, Qt.Key.Key_F5)
    pump(lambda: win.isFullScreen(), 3)
    QTest.keyClick(ed, Qt.Key.Key_F5)
    pump(lambda: not win.isFullScreen(), 3)
    chk(not win.isFullScreen() and left0.isVisible(), "N. F5 다시 → 돌아감")
    QTest.keyClick(ed, Qt.Key.Key_Escape)
    chk(not win.isFullScreen() and left0.isVisible(), "N. 전체 화면 아닐 때 Esc 는 아무 일 없음")

    # ── O (§12.4 전체 화면 확대·축소) ──
    from PyQt6.QtGui import QWheelEvent
    from PyQt6.QtCore import QPointF, QPoint
    from viewer import settings_store
    zf = settings_store.settings_path("polynote.json")
    if zf.exists():
        zf.unlink()
    html0 = ed.toHtml()
    QTest.keyClick(ed, Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier)
    pump(timeout=0.1)
    # 261211-84: 보통 창에서도 확대·축소(창 아래 오른쪽 [확대]·[원래 크기]·[축소]) — 보통 창 배율은 따로 기억
    chk(not win.isFullScreen() and abs(getattr(ed, "view_zoom", lambda: 1.0)() - 1.15) < 0.01, "O. 보통 창에서도 Ctrl+= 로 배율")
    zb = {b.objectName(): b for b in getattr(win, "zoom_btns", [])}
    chk(set(zb) == {"polynote_zoom_zoom_in", "polynote_zoom_zoom_reset", "polynote_zoom_zoom_out"}
        and [b.objectName() for b in win.zoom_btns] == ["polynote_zoom_zoom_in", "polynote_zoom_zoom_reset", "polynote_zoom_zoom_out"],
        "O. 창 아래 오른쪽 [확대]·[원래 크기]·[축소](본 뷰어와 같은 차례)", str(list(zb)))
    btn = zb.get("polynote_zoom_zoom_reset")
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    chk(ed.view_zoom() == 1.0 and ed.hasFocus(), "O. [원래 크기] → 100%, 편집기 포커스 그대로")
    QTest.mouseClick(zb["polynote_zoom_zoom_in"], Qt.MouseButton.LeftButton)
    chk(abs(ed.view_zoom() - 1.15) < 0.01, "O. [확대] → 1.15배", str(ed.view_zoom()))
    QTest.mouseClick(zb["polynote_zoom_zoom_out"], Qt.MouseButton.LeftButton)
    chk(abs(ed.view_zoom() - 1.0) < 0.01, "O. [축소] → 1.0배", str(ed.view_zoom()))
    QTest.keyClick(ed, Qt.Key.Key_F5)
    pump(lambda: win.isFullScreen(), 3)
    pump(timeout=0.2)
    h1 = ed.document().size().height()
    QTest.keyClick(ed, Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(ed, Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier)
    pump(timeout=0.2)
    z2 = getattr(ed, "view_zoom", lambda: 1.0)()
    h2 = ed.document().size().height()
    chk(abs(z2 - 1.15 ** 2) < 0.01 and h2 > h1 * 1.2, "O. Ctrl+= 두 번 → 1.32배, 글 높이 커짐", str((z2, h1, h2)))
    chk(ed.toHtml() == html0, "O. 보기만 — 저장 HTML 그대로")
    chk(btn is not None and btn.isVisible(), "O. 전체 화면에도 창 아래 단추")
    QTest.keyClick(ed, Qt.Key.Key_Minus, Qt.KeyboardModifier.ControlModifier)
    pump(timeout=0.1)
    chk(abs(ed.view_zoom() - 1.15) < 0.01, "O. Ctrl+- 한 번 → 1.15배", str(ed.view_zoom()))
    vp = ed.viewport()
    we = QWheelEvent(QPointF(20, 20), QPointF(vp.mapToGlobal(QPoint(20, 20))), QPoint(0, 0), QPoint(0, 240),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(vp, we)
    pump(timeout=0.1)
    chk(abs(ed.view_zoom() - 1.15 ** 3) < 0.01, "O. Ctrl+휠 두 칸 → 1.15³배", str(ed.view_zoom()))
    QTest.keyClick(ed, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
    chk(abs(ed.view_zoom() - 1.15 ** 3) < 0.01, "O. Ctrl+0 은 '본문' 키 — 배율은 그대로")
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    chk(ed.view_zoom() == 1.0, "O. [원래 크기] 누르면 100%")
    QTest.keyClick(ed, Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(ed, Qt.Key.Key_Escape)
    pump(lambda: not win.isFullScreen(), 3)
    chk(ed.view_zoom() == 1.0, "O. 전체 화면을 나가면 보통 창 배율(1.0)")
    import json as _json
    chk(zf.exists() and abs(_json.loads(zf.read_text(encoding="utf-8"))["full_zoom"] - 1.15) < 0.01, "O. polynote.json 에 전체 화면 배율", zf.read_text(encoding="utf-8") if zf.exists() else "없음")
    QTest.keyClick(ed, Qt.Key.Key_F5)
    pump(lambda: win.isFullScreen(), 3)
    chk(abs(ed.view_zoom() - 1.15) < 0.01, "O. 다시 F5 → 기억한 배율", str(ed.view_zoom()))
    QTest.keyClick(ed, Qt.Key.Key_F5)
    pump(lambda: not win.isFullScreen(), 3)
    win.step_file(1)
    pump(lambda: pn.lbl_name.text() == "nb.pdf", 6)
    QMessageBox.question = _q

    # ── H ──
    cmds = []
    _det = standalone._detached
    standalone._detached = lambda cmd, popen=None: (cmds.append(cmd), object())[1]
    QTest.mouseClick(win.btn_open, Qt.MouseButton.LeftButton)
    standalone._detached = _det
    chk(cmds and cmds[-1][-1] == str(pb) and standalone.ARG not in cmds[-1], "H. [원본 보기] — 본 뷰어에 경로", str(cmds))

    # ── D ──
    win.tabs.setCurrentIndex(1)
    pump(lambda: win.lst_projects.count() >= 1 and win.lbl_mid.text().startswith("ProjX"), 8)
    chk(win.lst_projects.item(0).text().startswith("ProjX") and [win.lst_mid.item(k).text() for k in range(win.lst_mid.count())] == ["na.pdf"],
        "D. 프로젝트와 그 파일", str([win.lst_projects.item(k).text() for k in range(win.lst_projects.count())]) + str([win.lst_mid.item(k).text() for k in range(win.lst_mid.count())]))
    from PyQt6.QtWidgets import QInputDialog
    _gt = QInputDialog.getText
    QInputDialog.getText = staticmethod(lambda *a, **k: ("ProjY", True))
    win.project_new()
    QInputDialog.getText = _gt
    pump(lambda: win.lst_projects.count() == 2, 6)
    chk(win.lst_projects.count() == 2, "D. [새로] 로 프로젝트")

    # ── E ──
    win.tabs.setCurrentIndex(2)
    pump(lambda: win.lst_files.count() == 3, 6)
    names = [win.lst_files.item(k).text() for k in range(win.lst_files.count())]
    chk(names == ["na.pdf", "nb.pdf", "nc.pdf"] and not win.mid.isVisible(), "E. 파일명 탭 — 노트 있는 파일, 가운데 없음", str(names))

    # ── F ──
    win.ed_find.setText("charlie")
    pump(lambda: win.lbl_mid.text().startswith("찾기") and win.mid.isVisible(), 6)
    chk(win.lst_mid.count() == 1 and win.lst_mid.item(0).text() == "nc.pdf", "F. 찾기 — 본문 낱말", str([win.lst_mid.item(k).text() for k in range(win.lst_mid.count())]) + win.lbl_mid.text())
    win.ed_find.setText("")
    pump(timeout=0.5)

    # ── I ──
    win.tabs.setCurrentIndex(0)
    pump(lambda: win.lst_mid.count() >= 2, 6)
    outdir = tmp / "batch"; outdir.mkdir()
    win.batch_export("pdf", folder=str(outdir))
    pump(lambda: any(outdir.glob("*_note.pdf")), 20)
    outs = list(outdir.glob("*_note.pdf"))
    chk(len(outs) == 1 and outs[0].name == today + "_note.pdf", "I. 묶음 PDF — <날짜>_note.pdf", str(outs))
    if outs:
        import fitz
        d = fitz.open(str(outs[0]))
        txt = "".join(p.get_text() for p in d)
        n = d.page_count
        d.close()
        chk("차례" in txt and "na.pdf" in txt and "nb.pdf" in txt and "seen.pdf" not in txt, "I. 차례·파일마다 장(본 기록만은 빼고)", txt[:120])
        chk(n >= 3, "I. 장마다 새 쪽", str(n))

    # ── J ──
    chk(standalone.parse_msg(standalone.show_msg()) == ("show", ""), "J. v1 show")
    chk(standalone.parse_msg(standalone.open_msg(str(pa))) == ("open", str(pa)), "J. v1 open <경로>")
    chk(standalone.parse_msg(b"v99 show") == ("", "") and standalone.parse_msg(b"zzz") == ("", ""), "J. 더 큰 판·모르는 말 무시")
    chk(standalone.path_of_argv(["--note", str(pa)]) == str(pa) and standalone.path_of_argv(["--note"]) == "", "J. --note <경로>")

    # ── J2 바로가기·아이콘 (릴리스 SOT §14.2) ──
    here = os.path.dirname(os.path.abspath(__file__))
    iss = open(os.path.join(here, "installer", "PolyPDF.iss"), encoding="utf-8-sig").read()
    chk('#define MyNoteName "%s"' % standalone.APP_TITLE in iss and 'Parameters: "--note"' in iss
        and 'AppUserModelID: "LocalTools.{#MyAppId}.Note"' in iss and "polynote.ico" in iss, "J2. 시작 메뉴 바로가기 --note·자기 앱 ID·아이콘")
    from PIL import Image
    ico = os.path.join(here, "resources", "polynote.ico")
    chk(os.path.exists(ico) and len(Image.open(ico).info.get("sizes", ())) >= 4
        and os.path.exists(os.path.join(here, "resources", "polynote.png")), "J2. polynote.ico(여러 크기)·png")
    mp = open(os.path.join(here, "main.py"), encoding="utf-8").read()
    chk('".Note" if note' in mp, "J2. main.py 작업 표시줄 앱 ID '.Note'")

    # ── L ──
    win.tabs.setCurrentIndex(2)
    pump(lambda: win.ctl.pane.lbl_name.text() == "na.pdf" and not ed.isReadOnly(), 6)
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)
    ev = QInputMethodEvent(); ev.setCommitString(" closing words"); QApplication.sendEvent(ed, ev)
    win.close()
    pump(timeout=0.3)
    st2 = NotesStore(create=False)
    chk("closing words" in st2.note_for_doc(st2.find_doc(str(pa))["doc_id"])["body_text"], "L. 닫으면 쓰던 노트를 저장")
    st2.close()
    win = None

    # ── K ──
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1300, 850)
    mw.show()
    pump(timeout=0.5)
    nb, ph, bz = getattr(mw, "_note_btn", None), getattr(mw, "_photo_btn", None), getattr(mw, "_bizcard_btn", None)
    lay = mw._ribbon.left_fill.layout()
    ph = getattr(mw, "_photo_other_btn", None) or ph       # 261211-95(사진 SOT §4.1): [모드][다른 모드][노트][명함]
    chk(nb is not None and lay.indexOf(nb) == lay.indexOf(ph) + 1 and (bz is None or lay.indexOf(bz) == lay.indexOf(nb) + 1),
        "K. [모드][다른 모드][노트][명함] 자리")
    chk(not nb.isVisible(), "K. '노트 사용' 끄면 숨김")
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}})
    pump(timeout=0.2)
    chk(nb.isVisible() and not nb.icon().isNull(), "K. 켜면 보임·그림 있음")
    mw.open_pdf(pc)
    fx.wait_main_open(mw)
    sent = []
    _l = standalone.launch
    standalone.launch = lambda path="", popen=None: (sent.append(path), object())[1]
    QTest.mouseClick(nb, Qt.MouseButton.LeftButton)
    standalone.launch = _l
    chk(sent and os.path.normcase(sent[-1]) == os.path.normcase(str(pc)), "K. 누르면 --note <지금 PDF>", str(sent))
    cmd = standalone.main_cmd([standalone.ARG, str(pc)])
    chk(cmd[-2:] == ["--note", str(pc)], "K. 같은 실행 파일을 --note 로")

    # ── M ──
    chk(not _main_db, "M. 메인 스레드는 notes.db 를 열지 않는다", "\n".join(_main_db[:2]))
finally:
    sqlite3.connect = _orig_connect
    for w in (win, mw):
        try:
            if w is not None:
                if hasattr(w, "_skip_save_on_close"):
                    w._skip_save_on_close = True
                w.close()
        except Exception:
            pass

shutil.rmtree(tmp, ignore_errors=True)
print("\n결과:", "실패 %d" % len(fails) if fails else "ALL PASS")
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
