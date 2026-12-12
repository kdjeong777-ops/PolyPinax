# -*- coding: utf-8 -*-
"""노트 코드 결함 고침(261211-67, 전체 SOT 점검 261211-65 의 K2·K3·K8~K14) — 노트 SOT §15.3 test_note_fixes_261211_67.

실제 `NotesStore`·`Syncer`(가짜 드라이브 FolderTransport)·`NotesController`·`NoteAppWindow` 를 오프스크린으로, 시험 설정 폴더.
K3. 새 notes.db 만들기가 중간에 끊겨도 반쪽 DB(판 0)가 남지 않고, 다시 열면 쓸 수 있다(한 트랜잭션)
K2. 동기화 중 다른 프로세스가 판을 올리면 그다음 쓰기 전에 멈추고 쓰지 않는다
K9. 그림 정리(노트·이력이 쓰는 그림은 남김)·화면 폭으로 줄여 읽기·상한에서 멈추지 않고 건너뜀·편집기 LRU·넣는 그림 상한·
    '노트가 큽니다'·묶음 내보내기 항목은 그림 바이트 대신 경로
K10. 노트 지우기·지운 노트 되살리기·기한 지나면 정리·원본 없음 표시·[원본 다시 잇기](지문 다르면 묻기)·같은 지문 파일은 저절로 이어짐·
    포커스 때 rev 다시 읽기·찾기 '더 보기'(환경설정 '노트 내보내기 폴더' 는 test_note_store H)
K11. 날짜 탭 쪽 넘김이 날을 건너뛰지 않음·파일명 탭 다음 쪽
K8. '노트 사용' 끄고 켜기를 되풀이해도 배경 줄(스레드)이 늘지 않음
K12. 새 판 DB 를 만나면 쓰던 글을 파일로 남김·'읽지 못했습니다' 알림을 덮지 않음
K13. 구글 계정 연결 창에 '클라이언트마다 앱 폴더 따로'·zip 백업 한 줄
K14. 편집기 머리 주석·'노트 사용' 풍선 도움말 문구
"""
import os, sys, time, shutil, tempfile, threading, sqlite3
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_fixes_67")
from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog, QWidget
from PyQt6.QtGui import QImage, QColor, QInputMethodEvent, QFocusEvent
from PyQt6.QtCore import QEvent
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "note_fixes_67", echo=False)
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


from viewer.notes import store as S, const, sync, media
from viewer.notes.store import NotesStore, NotesNewer, day_of

tmp = Path(tempfile.mkdtemp(prefix="note_fix67_"))
src = Path(fx.text_pdf())
pdfs = []
for k in range(6):
    p = tmp / ("f%d.pdf" % k)
    shutil.copy(src, p)
    if k:
        import fitz
        d = fitz.open(str(p)); d.set_metadata({"title": "t%d" % k}); d.saveIncr(); d.close()   # 지문이 서로 다르게
    pdfs.append(p)
VER = const.NOTES_DB_VERSION


def bump(path, v):
    c = sqlite3.connect(str(path))
    c.execute("PRAGMA user_version=%d" % v)
    c.commit()
    c.close()


def img(w, h, color="#3366cc"):
    q = QImage(w, h, QImage.Format.Format_RGB32)
    q.fill(QColor(color))
    return q


win = win2 = None
try:
    # ── K3 ──
    p3 = tmp / "k3" / "notes.db"
    good = S._SCHEMA
    S._SCHEMA = good + "\nCREATE TABLE broken_by_test(;\n"
    try:
        NotesStore(p3)
        chk(False, "K3. 끊긴 만들기는 예외")
    except Exception:
        pass
    S._SCHEMA = good
    c = sqlite3.connect(str(p3))
    left = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    uv = c.execute("PRAGMA user_version").fetchone()[0]
    c.close()
    chk(not left and uv == 0, "K3. 끊기면 표가 하나도 남지 않는다(되돌림)", str((left, uv)))
    s3 = NotesStore(p3)
    chk(not s3.readonly and s3._uv() == VER, "K3. 다시 열면 만들어지고 쓸 수 있다", str((s3.readonly, s3.reason, s3._uv())))
    s3.close()
    p3b = tmp / "k3b" / "notes.db"                         # 종전 코드가 남긴 꼴: 표는 있고 판 0
    p3b.parent.mkdir(parents=True)
    c = sqlite3.connect(str(p3b)); c.executescript(good); c.commit(); c.close()
    s3 = NotesStore(p3b)
    ok = not s3.readonly and s3._uv() == VER
    if ok:
        s3.save_note(s3.ensure_doc(str(pdfs[0])), "<p>x</p>", "x", 0)
    chk(ok, "K3. 판 0 인 반쪽 DB 도 다시 열면 고쳐서 쓴다", str((s3.readonly, s3.reason, s3._uv())))
    s3.close()

    # ── K2 ──
    p2 = tmp / "k2" / "notes.db"
    s2 = NotesStore(p2)
    s2.save_note(s2.ensure_doc(str(pdfs[0])), "<p>sync me</p>", "sync me", 0)
    drive = sync.FolderTransport(tmp / "drive")
    calls = {"n": 0}
    _la = drive.list_all

    def list_all_bump():
        calls["n"] += 1
        if calls["n"] == 2:                                 # 받기 목록을 읽는 사이 다른 프로세스가 판을 올림
            bump(p2, VER + 1)
        return _la()
    drive.list_all = list_all_bump
    raised = None
    try:
        sync.Syncer(s2, drive, "fp000001").run()
    except sync.SyncError as e:
        raised = str(e)
    tok = s2.conn.execute("SELECT value FROM meta WHERE key=?", (sync.META_TOKEN,)).fetchone()
    up = [f for f in _la() if f["name"].startswith("note-")]
    chk(raised == "readonly", "K2. 판이 오르면 그다음 쓰기 전에 멈춘다", str(raised))
    chk(tok is None and not up, "K2. 오른 뒤에는 받기 표시·올리기를 쓰지 않는다", str((tok, len(up))))
    chk(s2._uv() == VER + 1 and s2.readonly, "K2. 판을 덮어쓰지 않고 읽기만으로", str((s2._uv(), s2.readonly)))
    s2.close()

    # ── K9 그림 정리 ──
    p9 = tmp / "k9" / "notes.db"
    s9 = NotesStore(p9)
    m_used = s9.put_media(img(30, 20, "#ff0000"))["sha"]
    m_rev = s9.put_media(img(31, 20, "#00ff00"))["sha"]
    m_gone = s9.put_media(img(32, 20, "#0000ff"))["sha"]
    m_new = s9.put_media(img(33, 20, "#ffff00"))["sha"]
    did = s9.ensure_doc(str(pdfs[1]))
    r = s9.save_note(did, '<p><img src="note-media:%s"></p>' % m_rev, "a", 0)
    s9.save_note(did, '<p><img src="note-media:%s"></p>' % m_used, "b", r["rev"])
    nid = s9.note_for_doc(did)["note_id"]
    s9.add_revision(nid, "day", '<p><img src="note-media:%s"></p>' % m_rev, "")
    s9.conn.commit()
    old = time.time() - 7200
    s9.conn.execute("UPDATE media SET added_at=? WHERE sha<>?", (old, m_new))
    s9.conn.commit()
    for f in s9.media_dir().iterdir():
        if not f.name.startswith(m_new):
            os.utime(f, (old, old))
    n = s9.cleanup_media()
    have = {f.stem for f in s9.media_dir().iterdir()}
    chk(n == 1 and have == {m_used, m_rev, m_new}, "K9. 그림 정리 — 노트·이력 판·방금 넣은 그림은 남기고 안 쓰는 것만",
        str((n, sorted(have))))
    chk(s9.conn.execute("SELECT COUNT(*) FROM media WHERE sha=?", (m_gone,)).fetchone()[0] == 0, "K9. 지운 그림의 media 행도")

    # ── K10 지운 노트·정리 ──
    s9.delete_note(nid)
    chk(s9.note_for_doc(did) is None and [t["note_id"] for t in s9.trash()] == [nid], "K10. 노트 지우기 → 지운 노트")
    chk(s9.conn.execute("SELECT dirty FROM sync WHERE item=?", ("note:" + nid,)).fetchone()[0] == 1, "K10. 동기화에 지움 표시")
    chk(s9.restore_note(nid) and s9.note_for_doc(did) is not None, "K10. 되살리기")
    s9.delete_note(nid, at=time.time() - (const.NOTE_TRASH_DAYS + 1) * 86400)
    out = s9.housekeep()
    have = {f.stem for f in s9.media_dir().iterdir()}
    chk(out["trash"] == 1 and s9.conn.execute("SELECT COUNT(*) FROM notes WHERE note_id=?", (nid,)).fetchone()[0] == 0,
        "K10. 기한 지난 지운 노트는 행 정리", str(out))
    chk(m_used not in have and m_rev not in have and m_new in have, "K10. 그 노트만 쓰던 그림도 정리", str(sorted(have)))
    # 원본 없음·다시 잇기
    gone = tmp / "gone.pdf"
    shutil.copy(pdfs[2], gone)
    dg = s9.ensure_doc(str(gone))
    s9.save_note(dg, "<p>orphan</p>", "orphan", 0)
    os.remove(gone)
    rows = s9.mark_missing(s9.noted_docs())
    chk([r["missing"] for r in rows if r["doc_id"] == dg] == [1]
        and s9.conn.execute("SELECT missing FROM docs WHERE doc_id=?", (dg,)).fetchone()[0] == 1, "K10. 원본 지움 → docs.missing=1")
    moved = tmp / "moved.pdf"
    shutil.copy(pdfs[2], moved)
    chk(s9.relink_doc(dg, str(moved)) and s9.find_doc(str(moved))["doc_id"] == dg
        and s9.mark_missing(s9.noted_docs())[0]["missing"] == 0, "K10. 원본 다시 잇기 — 경로 바뀌고 원본 있음")
    # 다른 PC 에서 받은 노트(원본 없음) → 같은 지문 파일을 처음 열면 저절로 이어짐(§4.4)
    from viewer.file_fp import fingerprint
    s9.conn.execute("INSERT INTO docs(doc_id, key, path, fp, name, pages, missing, seen_at) VALUES('far', 'x:/elsewhere/f3.pdf', "
                    "'X:/elsewhere/f3.pdf', ?, 'f3.pdf', 0, 1, 0)", (fingerprint(str(pdfs[3])),))
    s9.conn.commit()
    s9.save_note("far", "<p>from other pc</p>", "from other pc", 0)
    chk((s9.find_doc(str(pdfs[3])) or {}).get("doc_id") == "far", "K10. 같은 지문 파일을 처음 열면 저절로 이어짐")
    s9.close()

    # ── K9 읽기·편집기 캐시 ──
    p9m = tmp / "k9m"
    p9m.mkdir()
    big = media.encode(img(1500, 1000, "#123456"))
    small = media.encode(img(100, 80, "#654321"))
    for data, ext, w, h, sha in (big, small):
        media.write_media(p9m, data, ext, sha)
    got = media.load_media(p9m, [big[4], small[4]], cap=100 * 80 * 4 + 10)
    chk(small[4] in got and big[4] not in got, "K9. 상한을 넘는 그림은 건너뛰고 다음 그림은 읽는다(멈추지 않음)", str(list(got)))
    got = media.load_media(p9m, [big[4]], max_w=400)
    chk(got and got[big[4]].width() == 400, "K9. 화면 폭에 맞춰 줄여 읽는다", str([g.width() for g in got.values()]))
    from viewer.notes.editor import NoteEditor
    ed = NoteEditor()
    ed.resize(600, 400)
    _cap = const.NOTE_IMG_CACHE_MAX_BYTES
    const.NOTE_IMG_CACHE_MAX_BYTES = 3 * 200 * 100 * 4
    try:
        for k in range(6):
            ed.add_media("s%d" % k, img(200, 100, "#%02x0000" % (k * 30)))
            ed.loadResource(2, __import__("PyQt6.QtCore", fromlist=["QUrl"]).QUrl("note-media:s0"))   # s0 은 계속 씀
        chk(ed.media_bytes() <= const.NOTE_IMG_CACHE_MAX_BYTES, "K9. 넣는 그림에도 상한", str(ed.media_bytes()))
        chk("s0" in ed._media and "s5" in ed._media and "s1" not in ed._media, "K9. 오래 안 쓴 것부터 버림(LRU)",
            str(list(ed._media)))
    finally:
        const.NOTE_IMG_CACHE_MAX_BYTES = _cap
    ed.add_media("wide", img(5000, 100))
    chk(ed._media["wide"].width() <= ed.media_max_w(), "K9. 넣는 그림도 화면 폭으로 줄여 든다", str(ed._media["wide"].width()))
    # 묶음 내보내기 항목 — 그림은 경로, 바이트는 보조 프로세스가
    from viewer.notes import export
    b = {"path": str(pdfs[0]), "name": "f0.pdf", "html": '<p>t</p><p><img src="note-media:%s" width="50"></p>' % small[4],
         "apa": "", "dates": "", "tags": [], "projects": [], "docs": {}, "images": {small[4]: str(media.find_media(p9m, small[4]))}}
    items = export.items_many([b, b])
    figs = [it for it in items if it[0] == "fig"]
    chk(len(figs) == 2 and all(isinstance(f[1][0], dict) for f in figs), "K9. 묶음 내보내기 항목에 그림 바이트를 모으지 않음",
        str([type(f[1][0]).__name__ for f in figs]))
    export._read_figs(items)
    chk(all(isinstance(it[1][0], bytes) for it in items if it[0] == "fig"), "K9. 보조 프로세스에서 바이트로 바꿈")

    # ── PolyNote 창(기본 notes.db) ──
    st = NotesStore()
    now = time.time()
    for k in range(5):                                      # 다섯 날(오늘 빼고), 파일 다섯
        dd = st.ensure_doc(str(pdfs[k]))
        st.save_note(dd, "<p>needle %d</p>" % k, "needle %d" % k, 0, at=now - (k + 1) * 86400)
    st.close()
    from viewer.notes import standalone
    _lp, _sm = const.NOTE_LIST_PAGE, const.NOTE_SEARCH_MAX
    const.NOTE_LIST_PAGE, const.NOTE_SEARCH_MAX = 2, 2
    win = standalone.NoteAppWindow()
    win.host._prefs["read_history"] = {"on": False}
    win.show()
    win.refresh_left()
    pump(lambda: win.lst_days.count() >= 2, 8)
    for _ in range(6):
        win._load_days()
        win.ctl.queue.flush(); pump(timeout=0.2)
    days = [win.lst_days.item(k).data(Qt.ItemDataRole.UserRole) for k in range(win.lst_days.count())]
    want = [day_of(now)] + [day_of(now - (k + 1) * 86400) for k in range(5)]
    chk(days == want, "K11. 날짜 탭 쪽 넘김 — 날을 건너뛰지 않음", str(days))
    win.tabs.setCurrentIndex(2)
    pump(lambda: win.lst_files.count() >= 2, 8)
    for _ in range(4):
        win._load_files()
        win.ctl.queue.flush(); pump(timeout=0.2)
    chk(win.lst_files.count() == 5, "K11. 파일명 탭 — 다음 쪽도 읽음", str(win.lst_files.count()))
    # 찾기 '더 보기'
    win.ed_find.setText("needle")
    pump(timeout=0.6)                                       # 찾기 칸 타이머(250ms)가 먼저 돌게
    pump(lambda: win.lst_mid.count() >= 3, 8)
    last = win.lst_mid.item(win.lst_mid.count() - 1)
    chk(win.lst_mid.count() == 3 and last.data(standalone.MORE_ROLE), "K10. 찾기 — 상한을 넘으면 '더 보기'",
        str([win.lst_mid.item(k).text() for k in range(win.lst_mid.count())]))
    win.lst_mid.setCurrentItem(last)

    def rows_mid():
        return [k for k in range(win.lst_mid.count()) if not win.lst_mid.item(k).data(standalone.MORE_ROLE)]
    pump(lambda: len(rows_mid()) >= 4, 8)
    chk(len(rows_mid()) == 4, "K10. '더 보기' 를 누르면 상한만큼 더 읽음(2 → 4)", str(win.lst_mid.count()))
    win.ed_find.setText("")
    pump(timeout=0.5)
    # 노트 지우기 → 지운 노트 탭 → 되살리기
    win.tabs.setCurrentIndex(2)
    pump(lambda: win.lst_files.count() >= 2, 8)
    win.lst_files.setCurrentRow(0)
    target = win.lst_files.currentItem().data(Qt.ItemDataRole.UserRole)
    pump(lambda: win.ctl.pane.lbl_name.text() == Path(target).name, 5)
    _q = QMessageBox.question
    QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
    try:
        chk(win.btn_delete.isEnabled(), "K10. [노트 지우기] 단추")
        win.btn_delete.click()
        win.ctl.queue.flush(); pump(timeout=0.5)
        paths = [win.lst_files.item(k).data(Qt.ItemDataRole.UserRole) for k in range(win.lst_files.count())]
        chk(target not in paths, "K10. 지운 노트는 파일명 탭에서 빠짐", str(paths))
        win.tabs.setCurrentIndex(3)
        pump(lambda: win.lst_trash.count() >= 1, 5)
        chk(win.tabs.tabText(3) == "지운 노트" and win.lst_trash.count() == 1
            and win.lst_trash.item(0).data(Qt.ItemDataRole.UserRole) == target, "K10. '지운 노트' 탭에 보임")
        win.btn_restore.click()
        win.ctl.queue.flush(); pump(timeout=0.5)
        pump(lambda: win.lst_trash.count() == 0, 5)
        chk(win.lst_trash.count() == 0, "K10. 되살리면 지운 노트에서 빠짐")
    finally:
        QMessageBox.question = _q
    # 원본 없음 → [원본 다시 잇기](지문 다르면 묻기)
    win.tabs.setCurrentIndex(2)
    win.refresh_left()
    pump(lambda: win.lst_files.count() >= 5, 8)
    for _ in range(3):
        win._load_files(); win.ctl.queue.flush(); pump(timeout=0.2)
    lost = str(pdfs[4])
    hold = tmp / "hold.pdf"
    shutil.move(lost, hold)
    win.refresh_left()
    for _ in range(4):
        pump(timeout=0.2); win._load_files(); win.ctl.queue.flush()
    pump(timeout=0.3)
    row = [k for k in range(win.lst_files.count()) if win.lst_files.item(k).data(Qt.ItemDataRole.UserRole) == lost]
    chk(row and win.lst_files.item(row[0]).data(standalone.MISSING_ROLE) and "원본 없음" in win.lst_files.item(row[0]).text(),
        "K10. PolyNote 목록에 '원본 없음'", str([win.lst_files.item(k).text() for k in range(win.lst_files.count())]))
    if row:
        win.lst_files.setCurrentRow(row[0])
        pump(timeout=0.3)
        chk(win.btn_relink.isVisible(), "K10. 원본 없음 노트에 [원본 다시 잇기]")
        other = tmp / "different.pdf"
        shutil.copy(pdfs[0], other)                          # 지문이 다른 파일
        asked = []
        _gf = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = lambda *a, **k: (str(other), "")
        QMessageBox.question = lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Yes)[1]
        try:
            win.btn_relink.click()
            for _ in range(5):
                win.ctl.queue.flush(); pump(timeout=0.2)
        finally:
            QFileDialog.getOpenFileName = _gf
            QMessageBox.question = _q
        chk(asked and "내용이 다른 파일입니다" in asked[0], "K10. 지문이 다르면 묻는다", str(asked))
        pump(lambda: win.host.cur_path == str(other), 5)
        chk(win.host.cur_path == str(other) and not win.btn_relink.isVisible(), "K10. 이으면 그 파일 노트로", str(win.host.cur_path))
    shutil.move(hold, lost)
    # 포커스 때 rev 다시 읽기 — 두 편집기(같은 DB)
    win.tabs.setCurrentIndex(2)
    win.refresh_left()
    pump(lambda: win.lst_files.count() >= 2, 8)
    win.lst_files.setCurrentRow(0)
    p0 = win.lst_files.currentItem().data(Qt.ItemDataRole.UserRole)
    pump(lambda: win.ctl._loaded_for == p0 and win.ctl._rev > 0, 5)
    pump(timeout=0.5)
    win2 = standalone.NoteAppWindow()
    win2.show()
    win2.tabs.setCurrentIndex(2)
    pump(lambda: win2.lst_files.count() >= 1, 8)
    win2.open_path(p0)
    pump(lambda: win2.ctl._loaded_for == p0 and win2.ctl._rev > 0, 5)
    pump(timeout=0.5)
    e2 = win2.ctl.pane.editor
    c = e2.textCursor(); c.movePosition(c.MoveOperation.End); e2.setTextCursor(c)
    ev = QInputMethodEvent(); ev.setCommitString(" from second"); QApplication.sendEvent(e2, ev)
    win2.ctl.save_now(); win2.ctl.queue.flush(); pump(timeout=0.3)
    e1 = win.ctl.pane.editor
    chk("from second" not in e1.toPlainText(), "K10. (앞) 다른 편집기 글은 아직 안 보임")
    QApplication.sendEvent(e1, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.ActiveWindowFocusReason))
    pump(lambda: "from second" in e1.toPlainText(), 5)
    chk("from second" in e1.toPlainText(), "K10. 포커스를 받으면 바뀐 rev 를 새로 읽음")
    win2.close(); win2 = None
    # K12 — 읽기 실패 알림은 덮지 않는다
    win.ctl._loaded(RuntimeError("x"), win.ctl._gen, win.ctl._path)
    chk("읽지 못했습니다" in win.ctl.pane.lbl_notice.text(), "K12. '읽지 못했습니다' 알림을 새 판 알림이 덮지 않음",
        win.ctl.pane.lbl_notice.text())
    win.ctl._loaded_for = None
    win.ctl.doc_changed()
    pump(lambda: not win.ctl._readonly, 5)
    # K12 — 새 판 DB 를 만나면 쓰던 글을 파일로
    e1.setFocus()
    c = e1.textCursor(); c.movePosition(c.MoveOperation.End); e1.setTextCursor(c)
    ev = QInputMethodEvent(); ev.setCommitString(" keep this text"); QApplication.sendEvent(e1, ev)
    bump(S.db_path(), VER + 1)
    win.ctl.save_now(); win.ctl.queue.flush(); pump(timeout=0.5)
    ud = S.notes_dir() / S.UNSAVED_DIR
    saved = list(ud.glob("*.html")) if ud.exists() else []
    chk(saved and "keep this text" in saved[0].read_text(encoding="utf-8"), "K12. 쓰지 못한 글을 notes\\unsaved 에 남김",
        str(saved))
    chk(win.ctl._readonly and str(ud) in win.ctl.pane.lbl_notice.text(), "K12. 읽기만 + 남긴 자리를 알림",
        win.ctl.pane.lbl_notice.text())
    bump(S.db_path(), VER)
    const.NOTE_LIST_PAGE, const.NOTE_SEARCH_MAX = _lp, _sm
    win.close(); win = None

    # ── K8 ──
    from viewer.notes.pane import NotesController
    host_w = QWidget()
    host = standalone.NoteHost(host_w)
    host.text_panel = QWidget()
    host.search_tabs.addTab(host.text_panel, "t")
    nc = NotesController(host)
    before = len([t for t in threading.enumerate() if t.name == "notes"])
    for _ in range(3):
        nc.attach(); pump(timeout=0.1)
        nc.detach(); pump(timeout=0.1)
    nc.attach(); pump(timeout=0.1)
    names = [t.name for t in threading.enumerate() if t.name == "notes"]
    chk(len(names) - before == 1, "K8. 끄고 켜기를 되풀이해도 배경 줄 하나", str((before, len(names))))
    nc.shutdown()

    # ── K13 ──
    from viewer.notes import sync_sched
    seen = []
    import viewer.widgets.progress_dialog as pdm
    _PD = pdm.ProgressDialog

    class _Spy(_PD):
        def __init__(self, label, *a, **k):
            seen.append(label)
            super().__init__(label, *a, **k)
    pdm.ProgressDialog = _Spy
    _ask = sync_sched.ask_client
    sync_sched.ask_client = lambda parent: True
    _auth = sync.auth

    class _A:
        def login(self, *a, **k):
            raise RuntimeError("cancelled")
    sync.auth = lambda: _A()
    from viewer import gauth
    _sc = gauth.shared_client
    gauth.shared_client = lambda: ("cid", "")
    try:
        sync_sched.connect_account(None)
    finally:
        pdm.ProgressDialog, sync_sched.ask_client, sync.auth, gauth.shared_client = _PD, _ask, _auth, _sc
    chk(seen and "클라이언트 ID 마다 따로" in seen[0] and "zip" in seen[0], "K13. 연결 창에 앱 폴더·zip 백업 한 줄", str(seen))

    # ── K14 ──
    src_ed = (Path(__file__).parent / "viewer" / "notes" / "editor.py").read_text(encoding="utf-8")
    src_sd = (Path(__file__).parent / "viewer" / "widgets" / "settings_dialog.py").read_text(encoding="utf-8")
    chk("WidgetWithChildrenShortcut" not in src_ed, "K14. 편집기 머리 주석이 지금 단축키 방식")
    chk("탭만 숨습니다" not in src_sd and "노트 탭을 뺍니다" in src_sd, "K14. '노트 사용' 풍선 도움말 — 뺀다")

except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    for w in (win, win2):
        try:
            if w is not None:
                w.close()
        except Exception:
            pass

shutil.rmtree(tmp, ignore_errors=True)
print("\n결과:", "실패 %d" % len(fails) if fails else "ALL PASS")
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
