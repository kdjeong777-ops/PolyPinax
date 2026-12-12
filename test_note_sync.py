# -*- coding: utf-8 -*-
"""노트 P6 — 구글 드라이브 동기화(261211-57, 노트 SOT §14·§15.3 test_note_sync).

실제 구글은 부르지 않는다 — 가짜 드라이브 `FolderTransport`(폴더 하나)를 두 'PC'(서로 다른 notes.db·그림 폴더)가 함께 쓴다.
A. 올리기 — 노트·프로젝트·그림(그림 먼저), manifest
B. 받기 — 다른 PC 에 노트·프로젝트·그림, 원본 없음 → 같은 지문 PDF 를 열면 이어짐
C. 그림은 한 번만 — 바뀐 것이 없으면 아무것도 올리지 않음, 다시 고쳐도 그림은 다시 올리지 않음
D. 충돌 — 양쪽에서 고침: 늦은 판이 노트, 다른 판은 이력 'conflict'(상대 PC 이름), 다음 차례에 두 PC 가 같아짐
E. 지움 vs 고침 — 고친 쪽이 이김
F. 같은 PDF 에 두 PC 가 따로 처음 노트 — 하나로 합쳐짐(오가지 않음)
G. 클라이언트 바뀜 — 동기화한 적 있는 PC 가 빈 앱 폴더를 보면 멈추고 올리지 않음, 묻고 나서(accept_new_client) 올림
H. 더 큰 판 기록은 받지 않고 건너뜀
I. 끄면 네트워크 없음 — 연결·가짜 폴더가 없으면 transport() 는 None, 컨트롤러는 동기화 모듈을 들여오지 않음
J. 잠금 — 다른 프로세스가 동기화 중이면 이번 차례는 건너뜀
K. zip 백업 — 내보내기·불러오기 왕복, 더 큰 판·zip slip 거부
L. 켜면 컨트롤러가 차례 일꾼을 붙이고, 저장 뒤 동기화, 메인 스레드는 notes.db 를 열지 않음
"""
import os, sys, time, json, shutil, tempfile, threading, traceback, sqlite3, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("POLYPDF_FAKE_NOTE_DRIVE", None)
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_sync")
from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "note_sync", echo=False)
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


from viewer.notes import sync, const
from viewer.notes.store import NotesStore
from viewer.file_fp import fingerprint

tmp = Path(tempfile.mkdtemp(prefix="note_sync_"))
drive = sync.FolderTransport(tmp / "drive")
pdf = tmp / "doc1.pdf"
shutil.copy(fx.text_pdf(), pdf)
fp = fingerprint(str(pdf))
A = NotesStore(tmp / "pcA" / "notes.db")
B = NotesStore(tmp / "pcB" / "notes.db")


def body(st, nid):
    r = st.conn.execute("SELECT body_html FROM notes WHERE note_id=?", (nid,)).fetchone()
    return r[0] if r else None


def run(st, now=None):
    s = sync.Syncer(st, drive, "fp000001", now=(lambda: now) if now else time.time)
    return s.run(), s


try:
    # ── A ──
    img = QImage(40, 30, QImage.Format.Format_RGB32)
    img.fill(QColor(200, 30, 30))
    m = A.put_media(img)
    did = A.ensure_doc(str(pdf), fp=fp, pages=1)
    html = '<p>alpha</p><p><img src="note-media:%s"></p>' % m["sha"]
    t0 = time.time() - 1000
    r = A.save_note(did, html, "alpha", 0, at=t0)
    nid = r["note_id"]
    pid = A.add_project("ProjS")
    A.set_note_projects(nid, [pid])
    st_a, _ = run(A)
    names = [f["name"] for f in drive.list_all()]
    chk(st_a["up"] == 2 and st_a["media_up"] == 1, "A. 노트·프로젝트·그림 올림", str(st_a))
    chk(sync.MANIFEST in names and ("note-%s.json" % nid) in names and any(n.startswith("media-") for n in names), "A. 앱 폴더 기록 이름", str(names))
    order = [c for c in drive.calls if c.startswith("create:")]
    chk(order.index("create:media-%s.%s" % (m["sha"], m["ext"])) < order.index("create:note-%s.json" % nid), "A. 그림 먼저, 노트 나중", str(order))
    rec = json.loads(drive.get([f["id"] for f in drive.list_all() if f["name"] == "note-%s.json" % nid][0]))
    chk(rec["fmt"] == const.NOTE_SYNC_FMT and rec["doc"]["fp"] == fp and "path" not in json.dumps(rec["doc"]) and str(pdf) not in json.dumps(rec),
        "A. 기록에 경로를 싣지 않음(지문·이름·쪽 수)")

    # ── B ──
    st_b, sb = run(B)
    chk(st_b["down"] >= 2 and st_b["media_down"] == 1, "B. 받음(노트·프로젝트·그림)", str(st_b))
    chk(body(B, nid) == html, "B. 같은 본문")
    chk((tmp / "pcB" / "media" / ("%s.%s" % (m["sha"], m["ext"]))).exists(), "B. 그림 파일")
    chk([p["name"] for p in B.list_projects()] == ["ProjS"] and B.note_projects(nid) == [pid], "B. 프로젝트와 연결")
    d = B.conn.execute("SELECT * FROM docs d JOIN notes n ON n.doc_id=d.doc_id WHERE n.note_id=?", (nid,)).fetchone()
    chk(d["path"] == "" and d["missing"] == 1, "B. 원본 없음 노트")
    pdf_b = tmp / "elsewhere" / "renamed.pdf"
    pdf_b.parent.mkdir()
    shutil.copy(pdf, pdf_b)
    dB = B.find_doc(str(pdf_b))
    chk(dB is not None and (B.note_for_doc(dB["doc_id"]) or {}).get("note_id") == nid, "B. 같은 지문 PDF 를 열면 이어짐")

    # ── C ──
    drive.calls.clear()
    st_a2, _ = run(A)
    chk(st_a2["up"] == 0 and not [c for c in drive.calls if c.startswith("create") or c == "update"], "C. 바뀐 것 없으면 올리지 않음", str(drive.calls))
    r = A.save_note(did, html + "<p>more</p>", "alpha more", r["rev"], at=t0 + 10)
    drive.calls.clear()
    st_a3, _ = run(A)
    chk(st_a3["up"] == 1 and st_a3["media_up"] == 0 and not [c for c in drive.calls if c.startswith("create:media")], "C. 다시 고쳐도 그림은 다시 올리지 않음", str(drive.calls))
    run(B)
    chk("more" in body(B, nid), "C. 고친 판이 B 로")

    # ── D ── 양쪽 고침: B 가 늦음
    ra = A.save_note(did, "<p>from A</p>", "from A", r["rev"], at=t0 + 100)
    nb = B.note_for_doc(dB["doc_id"])
    rb = B.save_note(dB["doc_id"], "<p>from B</p>", "from B", nb["rev"], at=t0 + 200)
    run(A)
    st_bd, _ = run(B)
    chk(st_bd["conflict"] == 1 and body(B, nid) == "<p>from B</p>", "D. 늦은 판(B)이 노트", str(st_bd))
    revs = B.conn.execute("SELECT kind, device FROM revisions WHERE note_id=? AND kind='conflict'", (nid,)).fetchall()
    chk(len(revs) == 1 and revs[0]["device"], "D. 다른 판은 이력 conflict(상대 PC 이름)")
    chk(any("from A" in B.revision_body(x["rev_id"]) for x in B.revision_list(nid) if x["kind"] == "conflict"), "D. 이력에 A 판 글")
    run(A)
    chk(body(A, nid) == "<p>from B</p>", "D. 다음 차례에 두 PC 가 같아짐")
    # 반대 — 받은 판이 늦음
    ra = A.save_note(did, "<p>A later</p>", "A later", A.note_for_doc(did)["rev"], at=t0 + 400)
    rb = B.save_note(dB["doc_id"], "<p>B earlier</p>", "B earlier", B.note_for_doc(dB["doc_id"])["rev"], at=t0 + 300)
    run(A)
    run(B)
    chk(body(B, nid) == "<p>A later</p>" and any("B earlier" in B.revision_body(x["rev_id"]) for x in B.revision_list(nid) if x["kind"] == "conflict"),
        "D. 받은 판이 늦으면 그것이 노트, 이 PC 판은 이력")

    # ── E ── 지움 vs 고침
    A.conn.execute("UPDATE notes SET deleted=1, updated_at=? WHERE note_id=?", (t0 + 900, nid))
    A.mark_dirty("note:" + nid)
    A.conn.commit()
    B.save_note(dB["doc_id"], "<p>B edits</p>", "B edits", B.note_for_doc(dB["doc_id"])["rev"], at=t0 + 500)
    run(A)
    run(B)
    chk(body(B, nid) == "<p>B edits</p>" and B.note_for_doc(dB["doc_id"]) is not None, "E. 지움 vs 고침 — 고친 쪽(B)")
    run(A)
    nA = A.conn.execute("SELECT deleted, body_html FROM notes WHERE note_id=?", (nid,)).fetchone()
    chk(nA["deleted"] == 0 and nA["body_html"] == "<p>B edits</p>", "E. 지운 PC 에서도 되살아남")

    # ── F ── 같은 PDF 에 따로 처음 노트
    pdf2 = tmp / "doc2.pdf"
    shutil.copy(fx.text_pdf(), pdf2)
    with open(pdf2, "ab") as f:
        f.write(b"\n%extra\n")                            # 지문을 다르게
    fp2 = fingerprint(str(pdf2))
    dA2 = A.ensure_doc(str(pdf2), fp=fp2)
    dB2 = B.ensure_doc(str(pdf2), fp=fp2)
    n1 = A.save_note(dA2, "<p>A own</p>", "A own", 0, at=t0 + 600)["note_id"]
    n2 = B.save_note(dB2, "<p>B own</p>", "B own", 0, at=t0 + 700)["note_id"]
    for _ in range(3):
        run(A)
        run(B)
    la, lb = A.note_for_doc(dA2), B.note_for_doc(dB2)
    keep = min(n1, n2)
    chk(la and lb and la["note_id"] == lb["note_id"] == keep, "F. 작은 id 하나로 합침", "%s %s" % (la and la["note_id"], lb and lb["note_id"]))
    chk(la["body_html"] == lb["body_html"] == "<p>B own</p>", "F. 본문은 늦은 판")
    kept_revs = A.revision_list(keep) + B.revision_list(keep)
    chk(any(x["kind"] == "conflict" for x in kept_revs), "F. 다른 판은 이력에")
    drive.calls.clear()
    run(A); run(B)
    chk(not [c for c in drive.calls if c == "update" or c.startswith("create")], "F. 합친 뒤 오가지 않음", str(drive.calls))

    # ── G ── 클라이언트 바뀜
    other = sync.FolderTransport(tmp / "drive_other")
    try:
        sync.Syncer(A, other, "fp000002").run()
        chk(False, "G. 빈 앱 폴더에서 멈춤")
    except sync.ClientChanged:
        chk(not [c for c in other.calls if c.startswith("create")], "G. 빈 앱 폴더 — 멈추고 올리지 않음", str(other.calls))
    sync.accept_new_client(A)
    s = sync.Syncer(A, other, "fp000002")
    sg = s.run()
    chk(sg["up"] >= 3, "G. 묻고 나서 전부 올림", str(sg))

    # ── H ── 더 큰 판
    big = dict(json.loads(drive.get([f["id"] for f in drive.list_all() if f["name"] == "note-%s.json" % nid][0])))
    big.update(fmt=const.NOTE_SYNC_FMT + 1, body_html="<p>from future</p>", updated_at=time.time() + 99)
    fid = [f["id"] for f in drive.list_all() if f["name"] == "note-%s.json" % nid][0]
    drive.update(fid, json.dumps(big).encode("utf-8"))
    sh, _ = run(B)
    chk(sh["skipped_newer"] == 1 and body(B, nid) != "<p>from future</p>", "H. 더 큰 판 기록은 받지 않음", str(sh))

    # ── I ──
    chk(sync.transport() is None and not sync.connected(), "I. 연결·가짜 폴더가 없으면 드라이브 없음")
    chk(sync.run_once(tmp / "pcA" / "notes.db") == {"offline": True}, "I. run_once — 네트워크 없이 끝")

    # ── J ──
    from PyQt6.QtCore import QLockFile
    lk = QLockFile(str(tmp / "pcA" / sync.LOCK_NAME))
    chk(lk.tryLock(0), "J. 잠금 잡기")
    box = {}
    th = threading.Thread(target=lambda: box.setdefault("r", sync.run_once(tmp / "pcA" / "notes.db", drive)))
    th.start(); th.join(10)
    chk(box.get("r") == {"busy": True}, "J. 다른 프로세스가 동기화 중이면 건너뜀", str(box))
    lk.unlock()

    # ── K ── zip
    zp = tmp / "notes.zip"
    out = sync.export_zip(A, zp)
    chk(zp.exists() and out["media"] == 1, "K. zip 내보내기(그림 1)", str(out))
    with zipfile.ZipFile(zp) as z:
        chk(set(z.namelist()) >= {"manifest.json", "notes.db"}, "K. manifest·notes.db")
    C_path = tmp / "pcC" / "notes.db"
    sync.import_zip(zp, C_path)
    C = NotesStore(C_path)
    chk(body(C, nid) == body(A, nid) and (tmp / "pcC" / "media" / ("%s.%s" % (m["sha"], m["ext"]))).exists(), "K. 불러오기 왕복")
    C.close()
    sync.import_zip(zp, C_path)
    chk((tmp / "pcC" / "backup" / "notes.before-zip.bak").exists(), "K. 불러오기 전 노트는 백업")
    newer = tmp / "newer.zip"
    with zipfile.ZipFile(newer, "w") as z:
        z.writestr("manifest.json", json.dumps({"fmt": const.NOTE_ZIP_FMT + 1, "db": 1}))
        z.writestr("notes.db", b"x")
    slip = tmp / "slip.zip"
    with zipfile.ZipFile(slip, "w") as z:
        z.writestr("manifest.json", json.dumps({"fmt": const.NOTE_ZIP_FMT, "db": 1}))
        z.writestr("notes.db", b"x")
        z.writestr("media/../../evil.png", b"x")
    for p, why in ((newer, "newer"), (slip, "bad")):
        try:
            sync.import_zip(p, tmp / "pcD" / "notes.db")
            chk(False, "K. 거부 " + why)
        except sync.ZipRefused as e:
            chk(str(e) == why and not (tmp / "pcD" / "notes.db").exists() and not (tmp / "evil.png").exists(), "K. 거부 — " + why)

    # ── L ── 컨트롤러
    A.close(); B.close()
    _main_db = []
    _orig = sqlite3.connect

    def spy(*a, **k):
        if threading.current_thread() is threading.main_thread() and "notes.db" in str(a[:1]):
            st = traceback.extract_stack()[:-1]
            for fr in reversed(st):
                b = os.path.basename(fr.filename)
                if b in ("dbutil.py", "store.py", "sync.py"):
                    continue
                if b != os.path.basename(__file__):
                    _main_db.append("".join(traceback.format_list(st[-6:])))
                break
        return _orig(*a, **k)
    sqlite3.connect = spy
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1300, 850)
    mw.show()
    pump(timeout=0.5)
    mw._apply_prefs({**mw._prefs, "notes": {"on": True, "sync": False}})
    pump(timeout=0.3)
    ctl = mw._notes_ctl
    chk(ctl is not None and ctl.sync is None and "viewer.notes.sync_sched" not in sys.modules, "L. 끄면 차례 일꾼 없음·모듈 안 들여옴")
    os.environ[sync.FAKE_ENV] = str(tmp / "drive")
    mw._apply_prefs({**mw._prefs, "notes": {"on": True, "sync": True}})
    pump(timeout=0.2)
    chk(ctl.sync is not None, "L. 켜면 차례 일꾼")
    ctl.sync.t_save.setInterval(50)
    mw.open_pdf(pdf_b)
    fx.wait_main_open(mw)
    mw.search_tabs.setCurrentWidget(ctl.pane)
    ed = ctl.pane.editor
    pump(lambda: ctl._loaded_for is not None and not ed.isReadOnly(), 8)
    pump(timeout=0.5)
    from PyQt6.QtGui import QInputMethodEvent
    ed.setFocus()
    c = ed.textCursor(); c.movePosition(c.MoveOperation.End); ed.setTextCursor(c)
    ev = QInputMethodEvent(); ev.setCommitString(" synced words"); QApplication.sendEvent(ed, ev)
    ctl.save_now()
    pump(lambda: ctl.sync.last is not None and not ctl.sync.running, 15)
    last = ctl.sync.last or {}
    chk(last.get("up", 0) >= 1, "L. 저장 뒤 동기화로 올림", str(last))
    chk(ctl.pane.lbl_sync.isVisibleTo(ctl.pane) and ctl.pane.lbl_sync.text(), "L. 노트창 상태 한 줄")
    D = NotesStore(tmp / "pcD2" / "notes.db")
    sync.Syncer(D, sync.FolderTransport(tmp / "drive"), "x").run()
    chk(any("synced words" in (r[0] or "") for r in D.conn.execute("SELECT body_html FROM notes")), "L. 다른 PC 가 받음")
    D.close()
    mw._apply_prefs({**mw._prefs, "notes": {"on": True, "sync": False}})
    pump(timeout=0.2)
    chk(ctl.sync is None and not ctl.pane.lbl_sync.isVisibleTo(ctl.pane), "L. 다시 끄면 멈춤·상태 숨김")
    sqlite3.connect = _orig
    chk(not _main_db, "L. 메인 스레드는 notes.db 를 열지 않는다", "\n".join(_main_db[:2]))
    mw.close()
finally:
    os.environ.pop(sync.FAKE_ENV, None)
    for s in ("A", "B"):
        try:
            globals()[s].close()
        except Exception:
            pass

shutil.rmtree(tmp, ignore_errors=True)
print("\n결과:", "실패 %d" % len(fails) if fails else "ALL PASS")
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
