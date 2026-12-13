# -*- coding: utf-8 -*-
"""노트 쪽 코드 결함 고침(261211-73, 점검 261211-72 의 K15~K17·K19~K21·K23) — 노트 SOT §15.3 test_note_fixes_261211_73.

실제 `NotesController`(PolyNote 의 `NoteHost` 위)·`NotesStore`·`Syncer`(가짜 드라이브 FolderTransport) 를 오프스크린으로, 시험 설정 폴더.
실제 구글·Crossref 는 부르지 않는다(Crossref 는 `cite.crossref_csl` 을 가짜로 바꾼다).
K15. 온라인 서지 조회는 노트 배경 줄이 아닌 네트워크 줄(notes-net) — 조회 동안에도 배경 줄이 바로 일한다, 결과는 서지에 들어감
K16. 받기는 HTTP(get) 동안 트랜잭션을 열어 두지 않는다 · 노트 저장이 실패하면 고친 것(dirty)·기준 rev 를 되돌린다
K17. HEIC 는 사진 모드와 같은 해독(photo_io.heif_ready)을 거치고, 못 읽은 그림은 링크로 넣으며 알린다
K19. 취소 뒤 남은 결과는 CANCEL_LEFT_WAIT_S 동안 다시 지워 보고, 그래도 남으면 그 이름을 돌려준다
K20. 노트 PDF 쓰기가 실패하면 .part 가 남지 않는다
K21. 클라이언트 파일·전체 화면 배율 쓰기, 명함 [연결 끊기] 철회는 메인 스레드가 아니다
K23. SyncScheduler.stop 은 남은 다음 차례(_again)도 지운다
수정 전 코드: K15·K16·K17·K19·K20·K21·K23 실패.
"""
import os, sys, time, shutil, tempfile, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_fixes_73")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtGui import QImage, QColor
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "note_fixes_73", echo=False)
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


from viewer.notes import sync, cite, export, media
from viewer.notes.store import NotesStore

tmp = Path(tempfile.mkdtemp(prefix="note_fix73_"))
pdf = tmp / "a.pdf"
shutil.copy(fx.text_pdf(), pdf)
rc = 1
try:
    # ── K15 ──
    from viewer.notes import standalone
    from viewer.notes.pane import NotesController
    host_w = QWidget()
    host = standalone.NoteHost(host_w)
    host.text_panel = QWidget()
    host.search_tabs.addTab(host.text_panel, "t")
    host._prefs["notes"] = {"on": True, "online_cite": True}
    seen = {}
    _off, _cr = cite.offline_csl, cite.crossref_csl

    def fake_offline(path):
        return {"type": "article-journal", "title": "Offline title", "DOI": "10.1234/fake"}

    def fake_crossref(doi, timeout=None, opener=None):
        seen["thread"] = threading.current_thread().name
        time.sleep(1.5)
        return {"title": "Online title"}
    cite.offline_csl, cite.crossref_csl = fake_offline, fake_crossref
    nc = NotesController(host)
    nc.attach(); pump(timeout=0.1)
    host.cur_path = str(pdf)
    host.search_tabs.setCurrentWidget(nc.pane)
    nc.doc_changed()
    pump(lambda: "thread" in seen, 8)
    t0 = time.monotonic()
    probe = {}
    nc.queue.submit(lambda: probe.setdefault("ran", time.monotonic()))
    pump(lambda: "ran" in probe, 3)
    lag = probe.get("ran", 99) - t0
    chk(seen.get("thread") == "notes-net", "K15. Crossref 조회는 네트워크 줄(notes-net)", str(seen.get("thread")))
    chk(lag < 0.8, "K15. 조회 중에도 노트 배경 줄은 바로 일한다(저장이 뒤에 줄 서지 않음)", "%.2fs" % lag)
    pump(lambda: (nc._csl or {}).get("title") == "Online title", 5)
    chk((nc._csl or {}).get("title") == "Online title" and nc._csl.get("_online") == "ok", "K15. 받은 칸은 서지에 들어간다", str(nc._csl))
    cite.offline_csl, cite.crossref_csl = _off, _cr

    # ── K16 (노트창 저장 실패) ──
    pump(lambda: not nc.pane.editor.isReadOnly(), 5)
    nc.pane.editor.setPlainText("first")
    nc._dirty = True
    nc.save_now()
    nc.queue.flush(); pump(lambda: nc._rev >= 1, 5)
    rev1 = nc._rev
    _sn = NotesStore.save_note

    def locked(*a, **k):
        import sqlite3
        raise sqlite3.OperationalError("database is locked")
    NotesStore.save_note = locked
    nc.pane.editor.setPlainText("second")
    nc._dirty = True
    nc.save_now()
    nc.queue.flush(); pump(timeout=0.3)
    chk(nc._dirty and nc._rev == rev1, "K16. 저장 실패 — 고친 것(dirty)·기준 rev 를 되돌린다", str((nc._dirty, nc._rev, rev1)))
    NotesStore.save_note = _sn
    nc.save_now()
    nc.queue.flush(); pump(timeout=0.3)
    chk(not nc._dirty and nc._rev == rev1 + 1, "K16. 다음 저장에 다시 쓴다", str((nc._dirty, nc._rev)))

    # ── K16 (받기 트랜잭션) ──
    drive = sync.FolderTransport(tmp / "drive")
    A = NotesStore(tmp / "pcA" / "notes.db")
    B = NotesStore(tmp / "pcB" / "notes.db")
    q = QImage(30, 20, QImage.Format.Format_RGB32); q.fill(QColor("#cc3333"))
    m = A.put_media(q)
    did = A.ensure_doc(str(pdf))
    A.save_note(did, '<p>x</p><p><img src="note-media:%s"></p>' % m["sha"], "x", 0)
    A.add_project("P1")
    sync.Syncer(A, drive, "fp000001").run()
    in_tx = []
    _get = drive.get

    def spy_get(fid):
        in_tx.append(B.conn.in_transaction)
        return _get(fid)
    drive.get = spy_get
    r = sync.Syncer(B, drive, "fp000001").run()
    drive.get = _get
    chk(in_tx and not any(in_tx) and r.get("media_down") == 1, "K16. 받기 — HTTP(get) 동안 트랜잭션이 열려 있지 않다", str((in_tx, r)))
    A.close(); B.close()

    # ── K17 ──
    from viewer import photo_io
    bad = tmp / "broken.heic"
    bad.write_bytes(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64)
    calls = []
    _hr = photo_io.heif_ready
    photo_io.heif_ready = lambda: (calls.append(1), _hr())[1]
    im = media.load_image_file(bad)
    photo_io.heif_ready = _hr
    chk(im.isNull() and calls, "K17. HEIC 는 사진 모드와 같은 해독(photo_io.heif_ready)을 거친다", str(calls))
    nc.pane.notice("")
    nc.ins._run_ops([("bad_img", "broken.heic")], 0)
    chk("broken.heic" in nc.pane.lbl_notice.text(), "K17. 못 읽은 그림은 알린다", nc.pane.lbl_notice.text())

    # ── K19 ──
    held = tmp / "held.docx"
    fh = open(held, "wb"); fh.write(b"x")
    t0 = time.monotonic()
    left = export.drop_left([str(held), str(held) + ".part"])
    el = time.monotonic() - t0
    fh.close()
    from viewer.convert import CANCEL_LEFT_WAIT_S
    chk(left == [str(held)] and el >= CANCEL_LEFT_WAIT_S * 0.9, "K19. 쥐고 있는 파일은 상한 동안 다시 해 보고 남은 이름을 돌려준다", str((left, round(el, 1))))
    fh = open(held, "wb"); fh.write(b"x")
    threading.Timer(0.5, fh.close).start()
    left = export.drop_left([str(held)])
    chk(left == [] and not held.exists(), "K19. 그사이 놓으면 지운다", str(left))

    # ── K20 ──
    dst = tmp / "as_dir.pdf"
    dst.mkdir()                                            # 디렉터리라 바꿔 달기가 실패한다
    try:
        export.write_pdf("<p>x</p>", {}, dst, "t")
    except Exception:
        pass
    chk(not Path(str(dst) + ".part").exists(), "K20. 노트 PDF 쓰기가 실패하면 .part 가 남지 않는다")

    # ── K21 ──
    from viewer import gauth
    th = []
    _rep = os.replace

    def spy_replace(a, b):
        th.append(threading.current_thread() is threading.main_thread())
        return _rep(a, b)
    os.replace = spy_replace
    try:
        gauth.set_shared_client("cid-for-test", "")
        standalone.save_full_zoom(1.5)
    finally:
        os.replace = _rep
    chk(len(th) == 2 and not any(th), "K21. 클라이언트 파일·전체 화면 배율 쓰기는 메인 스레드가 아니다", str(th))
    from viewer.bizcard import gsync_auth as GA
    from viewer.widgets.bizcard_settings_dialog import BizcardSettingsDialog
    dis = []
    _dc = GA.disconnect
    GA.disconnect = lambda: dis.append(threading.current_thread() is threading.main_thread()) or True

    class FakeDlg(QWidget):
        _st = None

        def _gsync_status(self):
            pass
    try:
        BizcardSettingsDialog.gsync_disconnect(FakeDlg())
    finally:
        GA.disconnect = _dc
    chk(dis == [False], "K21. 명함 [연결 끊기] 철회는 메인 스레드가 아니다", str(dis))

    # ── K23 ──
    from viewer.notes.sync_sched import SyncScheduler
    sc = SyncScheduler(nc, start_s=3600)
    sc._again = True
    sc.stop()
    chk(not sc._again and not sc.t_save.isActive(), "K23. stop 은 남은 다음 차례도 지운다")
    nc.detach()
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
