# -*- coding: utf-8 -*-
"""노트 P0 — notes.db·판·옮기기·백업·이동/복사 따라감·설정 키 (261211-57, 노트 SOT §3·§4·§15·§16 P0).

시험 설정 폴더로(검사 작성 SOT §14.7.2 의 3 — 노트 DB 도 검사 모드에서는 설정 폴더 아래).
A. 기본 끔 — 앱을 띄우고 PDF 를 열고 앱 안에서 옮겨도 노트 패키지를 들여오지 않고 notes.db 를 만들지 않는다
B. 저장 — 처음 저장이 노트를 만듦·처음/마지막/수정한 날 수·그날 첫 저장 전 판이 이력 'day'·다른 편집기의 rev 충돌이 이력 'conflict'·찾기(FTS)
C. 따라감 — 앱 안 이동·복사(`file_carry.carry_records`)·탐색기 이동/복사(지문)
D. 새 판 — user_version 이 크면 읽기만(판·표 그대로, 쓰기 거절), 연 뒤 다른 프로세스가 판을 올리면 다음 쓰기부터 읽기만
E. 옮기기 — 실패하면 되돌리고 옛 판 그대로·읽기만, 옮기기 전 백업 notes.v<옛 판>.bak, 백업은 NOTE_BAK_KEEP 벌
F. 상한 — 노트 없는 docs 행·이력 판
G. 배경 줄 — NotesQueue 의 일은 메인 스레드가 아닌 곳에서
H. 설정 — 환경설정 '노트 사용' 기본 끔·결과에 모르는 안쪽 칸이 남음·허용목록이 안쪽 칸을 지우지 않음
"""
import os, sys, time, shutil, sqlite3, threading, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_store")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 P0", echo=False)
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


tmp = Path(tempfile.mkdtemp(prefix="note_store_"))
src = Path(fx.text_pdf())

# ── A. 기본 끔 ──
from viewer import settings_store
from viewer.app import MainWindow
mw = MainWindow()
mw._skip_save_on_close = True
notes_db = Path(settings_store.settings_dir()) / "notes" / "notes.db"
try:
    chk(not dict(mw._prefs.get("notes") or {}).get("on", False), "A. 기본값 notes.on = False")
    a_pdf = tmp / "a.pdf"
    shutil.copy(src, a_pdf)
    mw.open_pdf(a_pdf)
    fx.wait_main_open(mw)
    pump(timeout=0.5)
    chk("viewer.notes" not in sys.modules and "viewer.notes.store" not in sys.modules,
        "A. 끈 상태 — 시작·PDF 열기에서 노트 패키지를 들여오지 않는다")
    from viewer import file_carry
    a1 = tmp / "a1.pdf"                      # 연 파일은 잠겨 있다 — 다른 사본을 옮긴다
    shutil.copy(src, a1)
    a2 = tmp / "a_moved.pdf"
    shutil.move(str(a1), str(a2))
    file_carry.carry_records([(str(a1), str(a2))], copy=False)
    chk(not notes_db.exists(), "A. 끈 상태 — 앱 안 이동 뒤에도 notes.db 를 만들지 않는다", str(notes_db))
finally:
    try:
        mw.close()
    except Exception:
        pass

# ── B. 저장 ──
from viewer.notes import const, store as ns
chk(ns.db_path() == notes_db, "B. 검사 모드의 notes.db 자리는 시험 설정 폴더 아래", str(ns.db_path()))
if ns.db_path() != notes_db:                 # 실제 로컬 자료 폴더에 만들지 않게 여기서 멈춘다
    print("\n결과: 실패 — 실제 폴더를 쓸 뻔했다"); sys.stdout.flush(); os._exit(1)
st = ns.NotesStore()
b_pdf = tmp / "b.pdf"
shutil.copy(src, b_pdf)
d1 = 86400 * 3
t0 = time.mktime((2026, 12, 1, 10, 0, 0, 0, 0, -1))
did = st.ensure_doc(b_pdf, pages=3, at=t0)
chk(st.note_for_doc(did) is None, "B. 문서만 올리면 노트는 없다(빈 노트를 만들지 않음)")
r1 = st.save_note(did, "<p>첫 글</p>", "첫 글 alpha", base_rev=0, at=t0)
n = st.note_for_doc(did)
chk(n is not None and r1["rev"] == 1 and n["created_at"] == t0 and n["edit_days"] == 1, "B. 처음 저장 — 노트 만듦·rev 1·처음 작성·수정한 날 1", str(n and dict(n)))
r2 = st.save_note(did, "<p>같은 날</p>", "같은 날", base_rev=1, at=t0 + 60)
revs = st.conn.execute("SELECT kind FROM revisions WHERE note_id=?", (n["note_id"],)).fetchall()
chk(r2["rev"] == 2 and not revs, "B. 같은 날 다시 저장은 이력을 남기지 않는다", str([tuple(x) for x in revs]))
r3 = st.save_note(did, "<p>다음 날</p>", "다음 날 beta", base_rev=2, at=t0 + d1)
n = st.note_for_doc(did)
revs = st.conn.execute("SELECT rev_id, kind FROM revisions WHERE note_id=?", (n["note_id"],)).fetchall()
chk([x["kind"] for x in revs] == ["day"] and st.revision_body(revs[0]["rev_id"]) == "<p>같은 날</p>",
    "B. 다른 날 첫 저장 — 직전 판이 이력 'day'(압축 저장, 풀면 그대로)")
chk(n["edit_days"] == 2 and n["created_at"] == t0 and n["updated_at"] == t0 + d1, "B. 수정한 날 2·처음/마지막 시각", str(dict(n)))
r4 = st.save_note(did, "<p>다른 편집기</p>", "다른 편집기", base_rev=2, at=t0 + d1 + 5)   # 옛 rev 로 저장
kinds = [x[0] for x in st.conn.execute("SELECT kind FROM revisions WHERE note_id=? ORDER BY at", (n["note_id"],))]
chk(r4["conflict"] and "conflict" in kinds and st.note_for_doc(did)["body_html"] == "<p>다른 편집기</p>",
    "B. rev 가 어긋나면 지금 판을 쓰고 DB 의 판은 이력 'conflict' 로(잃지 않음)", str(kinds))
hit = st.conn.execute("SELECT note_id FROM notes_fts WHERE notes_fts MATCH ?", ("편집기",)).fetchall()
chk(len(hit) == 1, "B. 찾기(FTS)에 본문이 들어간다")

# ── C. 따라감 ──
from viewer import file_carry
st.close()
b2 = tmp / "sub"
b2.mkdir()
b_mv = b2 / "b.pdf"
shutil.move(str(b_pdf), str(b_mv))
file_carry.carry_records([(str(b_pdf), str(b_mv))], copy=False)
st = ns.NotesStore()
d = st.doc_by_key(ns.norm(b_mv))
chk(d is not None and d["doc_id"] == did and st.doc_by_key(ns.norm(b_pdf)) is None, "C. 앱 안 이동 — 같은 노트가 새 경로로")
b_cp = tmp / "b_copy.pdf"
shutil.copy(b_mv, b_cp)
st.close()
file_carry.carry_records([(str(b_mv), str(b_cp))], copy=True)
st = ns.NotesStore()
dc = st.doc_by_key(ns.norm(b_cp))
nc = st.note_for_doc(dc["doc_id"]) if dc else None
chk(dc is not None and dc["doc_id"] != did and nc and nc["body_html"] == "<p>다른 편집기</p>", "C. 앱 안 복사 — 노트 한 벌 더(따로)")
b_ex = tmp / "explorer_moved.pdf"
shutil.move(str(b_mv), str(b_ex))
fd = st.find_doc(b_ex)
chk(fd is not None and fd["doc_id"] == did and st.doc_by_key(ns.norm(b_mv)) is None, "C. 탐색기 이동 — 지문으로 같은 노트(옛 키는 새 경로로)")
b_ex2 = tmp / "explorer_copy.pdf"
shutil.copy(b_ex, b_ex2)
fd2 = st.find_doc(b_ex2)
chk(fd2 is not None and fd2["doc_id"] != did and st.note_for_doc(fd2["doc_id"]) is not None, "C. 탐색기 복사 — 옛 파일이 있으면 한 벌 더")
st.close()

# ── D. 새 판 ──
dpath = tmp / "newer" / "notes.db"
s = ns.NotesStore(dpath)
did_d = s.ensure_doc(src)
s.close()
c = sqlite3.connect(str(dpath)); c.execute("PRAGMA user_version=99"); c.commit(); c.close()
s = ns.NotesStore(dpath)
try:
    s.save_note(did_d, "<p>x</p>", "x", 0)
    wrote = True
except ns.NotesNewer:
    wrote = False
uv = s.conn.execute("PRAGMA user_version").fetchone()[0]
chk(s.readonly and s.reason == "newer" and not wrote and uv == 99, "D. 새 판 DB — 읽기만·쓰기 거절·판 그대로", "uv=%s" % uv)
chk(s.doc_by_key(ns.norm(src)) is not None, "D. 새 판 DB 도 읽기는 된다")
s.close()
dpath2 = tmp / "bump" / "notes.db"
s = ns.NotesStore(dpath2)
did_b = s.ensure_doc(src)
c = sqlite3.connect(str(dpath2)); c.execute("PRAGMA user_version=7"); c.commit(); c.close()
try:
    s.save_note(did_b, "<p>y</p>", "y", 0)
    wrote = True
except ns.NotesNewer:
    wrote = False
chk(not wrote and s.readonly, "D. 연 뒤 다른 프로세스가 판을 올리면 다음 쓰기부터 읽기만(옛 꼴로 쓰지 않음)")
s.close()

# ── E. 옮기기·백업 ──
epath = tmp / "mig" / "notes.db"
s = ns.NotesStore(epath)
did_e = s.ensure_doc(src)
s.save_note(did_e, "<p>v1</p>", "v1", 0)
s.close()
old_ver, old_mig = const.NOTES_DB_VERSION, dict(ns.MIGRATIONS)
try:
    def _bad(conn):
        conn.execute("ALTER TABLE notes ADD COLUMN half TEXT")
        raise RuntimeError("중간 실패")
    const.NOTES_DB_VERSION = 2
    ns.MIGRATIONS.clear(); ns.MIGRATIONS[1] = _bad
    s = ns.NotesStore(epath)
    cols = [r[1] for r in s.conn.execute("PRAGMA table_info(notes)")]
    uv = s.conn.execute("PRAGMA user_version").fetchone()[0]
    chk(s.readonly and s.reason == "migrate" and uv == 1 and "half" not in cols, "E. 옮기기 중간 실패 — 되돌리고 옛 판 그대로·읽기만", "uv=%s cols=%s" % (uv, cols))
    chk(s.note_for_doc(did_e)["body_html"] == "<p>v1</p>", "E. 실패 뒤에도 노트 그대로")
    s.close()
    bak = epath.parent / "backup" / "notes.v1.bak"
    chk(bak.exists(), "E. 옮기기 전 백업 notes.v1.bak")
    ns.MIGRATIONS[1] = lambda conn: conn.execute("ALTER TABLE notes ADD COLUMN extra TEXT")
    s = ns.NotesStore(epath)
    cols = [r[1] for r in s.conn.execute("PRAGMA table_info(notes)")]
    chk(not s.readonly and s.conn.execute("PRAGMA user_version").fetchone()[0] == 2 and "extra" in cols, "E. 옮기기 성공 — 판 2·새 칸")
    s.close()
    for v in (3, 4, 5):
        const.NOTES_DB_VERSION = v
        ns.MIGRATIONS[v - 1] = lambda conn: None
        time.sleep(0.05)
        ns.NotesStore(epath).close()
    baks = sorted(p.name for p in (epath.parent / "backup").glob("notes.v*.bak"))
    chk(len(baks) == const.NOTE_BAK_KEEP and "notes.v4.bak" in baks, "E. 백업은 최근 NOTE_BAK_KEEP 벌", str(baks))
finally:
    const.NOTES_DB_VERSION = old_ver
    ns.MIGRATIONS.clear(); ns.MIGRATIONS.update(old_mig)

# ── F. 상한 ──
fpath = tmp / "cap" / "notes.db"
old_docs, old_revs = const.NOTE_MAX_DOCS, const.NOTE_MAX_REVS
try:
    const.NOTE_MAX_DOCS, const.NOTE_MAX_REVS = 3, 3
    s = ns.NotesStore(fpath)
    keep = s.ensure_doc(tmp / "keep.pdf", fp="1:k", at=1.0)
    s.save_note(keep, "<p>k</p>", "k", 0, at=1.0)
    for i in range(6):
        s.ensure_doc(tmp / ("d%d.pdf" % i), fp="1:%d" % i, at=10.0 + i)
    bare = s.conn.execute("SELECT COUNT(*) FROM docs WHERE doc_id NOT IN (SELECT doc_id FROM notes)").fetchone()[0]
    chk(bare <= 3 and s.conn.execute("SELECT 1 FROM docs WHERE doc_id=?", (keep,)).fetchone(), "F. 노트 없는 docs 는 상한, 노트 있는 행은 남음", "bare=%d" % bare)
    nid = s.note_for_doc(keep)["note_id"]
    for i in range(6):
        s.add_revision(nid, "day", "<p>%d</p>" % i, at=100.0 + i)
    s.conn.commit()
    nr = s.conn.execute("SELECT COUNT(*) FROM revisions WHERE note_id=?", (nid,)).fetchone()[0]
    chk(nr == 3, "F. 이력 판은 NOTE_MAX_REVS", "n=%d" % nr)
    s.close()
finally:
    const.NOTE_MAX_DOCS, const.NOTE_MAX_REVS = old_docs, old_revs

# ── G. 배경 줄 ──
q = ns.NotesQueue()
seen = {}
q.submit(lambda: threading.current_thread() is threading.main_thread(), lambda r: seen.setdefault("main", r))
pump(lambda: "main" in seen, 5)
chk(seen.get("main") is False, "G. NotesQueue 의 일은 메인 스레드가 아닌 곳에서")
chk(q.flush(), "G. 끝낼 때 줄 비우기")

# ── H. 설정 ──
from viewer.widgets.settings_dialog import SettingsDialog
mw = MainWindow()
mw._skip_save_on_close = True
try:
    mw._prefs["notes"] = {"on": False, "future_key": 7}
    sd = SettingsDialog(dict(mw._prefs), mw, host=mw)
    chk(not sd.chk_notes_on.isChecked(), "H. 환경설정 '노트 사용' 기본 끔")
    sd.chk_notes_on.setChecked(True)
    rp = sd.result_prefs()
    chk(rp.get("notes") == {"on": True, "future_key": 7, "online_cite": False, "sync": False, "export_dir": ""}, "H. 결과는 아는 칸만 고친다(모르는 안쪽 칸 남음)", str(rp.get("notes")))
    sd.ed_notes_export.setText(r"C:\notes_out")                 # 261211-67 K10 — 환경설정 '노트 내보내기 폴더'(§11.3)
    chk(sd.result_prefs()["notes"].get("export_dir") == r"C:\notes_out", "H. '노트 내보내기 폴더' → notes.export_dir",
        str(sd.result_prefs().get("notes")))
    sd.deleteLater()
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}})
    chk(mw._prefs.get("notes") == {"on": True, "future_key": 7}, "H. 허용목록이 옛 값의 모르는 안쪽 칸을 지우지 않는다", str(mw._prefs.get("notes")))
finally:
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
