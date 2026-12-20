# -*- coding: utf-8 -*-
"""명함 병합과 'DB 잠김' (명함찾기 SOT §5.24.8 '되돌리기', 261211-234) — 가짜 명함·임시 DB 만(명함 SOT §2.1).

A. 변경 기록의 출처(`history.source`)가 거래를 열어 두지 않는다
B. 병합이 값을 읽고 쓰기 전에 다른 연결이 커밋해도 성공(종전 = 늘 'database is locked', SQLITE_BUSY_SNAPSHOT)
C. 여러 묶음은 한 거래 — 둘째 묶음에서 실패하면 첫 묶음도, 옮긴 사진도 그대로
D. 명함 DB 를 다른 연결이 쥔 채 상한이 지나면 — 병합·병합 되돌리기·명단 관리 되돌리기·명함 사진 삭제 모두 파일과 명단이 함께 그대로,
   창의 연결이 옛 내용에 묶이지 않는다
E. 제자리로 돌리지 못한 사진이 있으면 어디 있는지 알리고, [병합 되돌리기] 로 마저
F. 옮기는 도중·옮긴 직후에 프로그램이 꺼짐(다른 프로세스를 실제로 끝냄) — 다시 열면 알아보고 파일만 제자리로
G. 명함 DB 가 따라가기(`_bizcard_follow`)는 옮긴 차례대로
"""
import os, sys, tempfile, time, shutil, sqlite3, subprocess, threading, types
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path

CHILD = sys.argv[1] if len(sys.argv) > 2 else ""     # F: 이 파일을 다른 프로세스로 — <멈출 자리> <폴더>
import faulthandler
faulthandler.enable()
faulthandler.dump_traceback_later(80, exit=True)
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_mlock_%d" % os.getpid())
TMP = Path(sys.argv[2]) if CHILD else Path(tempfile.mkdtemp(prefix="bizcard_mlock_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
from PIL import Image
from viewer.bizcard import people as P, store as S, history as H
from viewer.widgets import bizcard_find_dialog as FD, bizcard_roster_dialog as RD
from viewer import dbutil
dbutil.BUSY_MS_BG = 400                                   # 잠금이 안 풀리는 경우를 짧게(제품 30초)
fails, said = [], []
DB = TMP / "local" / "bizcard.db"
CARDS = TMP / "cards"


T0 = time.monotonic()
sys.excepthook = lambda t, e, tb: print("   (슬롯 예외)", t.__name__, e)      # PyQt 는 슬롯 예외에 프로세스를 끝낸다 — 수정 전 코드도 끝까지 보게


def chk(cond, msg, extra=""):
    print("%5.1f" % (time.monotonic() - T0), ("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=20.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.2:
            return True
        time.sleep(0.005)
    return False


def note_box(*a, **k):
    said.append(str(a[2]) if len(a) > 2 else "")
    return QMessageBox.StandardButton.Yes


QMessageBox.warning = QMessageBox.information = QMessageBox.question = staticmethod(note_box)


def make(store, name, i, tag):
    (CARDS / "정리").mkdir(parents=True, exist_ok=True)
    o, f = CARDS / ("%s_%s.jpg" % (name, tag)), CARDS / "정리" / ("%s_가짜사%s.jpg" % (name, tag))
    for p in (o, f):
        Image.new("RGB", (340, 200), "white").save(p)
    cid = store.upsert({"front": str(f), "back": "", "src_key": str(o), "name": name, "company": "가짜사" + tag,
                        "phones": [("cell", "010-0000-%04d" % i)]})
    face = TMP / "face.jpg"
    Image.new("RGB", (120, 160), "red").save(face)
    P.save_person_photo(str(face), P.next_photo_path(P.photo_front(P.card_by_id(store, cid), "")))
    return cid


def fresh():
    """가짜 명함 두 사람 × 두 장, 명함찾기·중복 검토 창."""
    st = S.BizcardStore(DB)
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    P.src_init(st)                                   # 주소록 출처 표 — 병합이 처음 읽는 표(읽기 스냅샷이 여기서 잡힌다)
    ids = [make(st, n, i, t) for i, n in enumerate(("가짜가", "가짜나"), 1) for t in "AB"]
    st.close()
    return ids


def opened():
    fd = FD.BizcardFindDialog(None, db=DB)
    fd._bz_folder = str(CARDS)
    fd.show()
    pump()
    return fd


def files():
    return sorted(str(p.relative_to(CARDS)) for p in CARDS.rglob("*") if p.is_file())


def rows():
    con = sqlite3.connect(DB)
    try:
        return con.execute("SELECT id, front, src_key, name, company, phones FROM cards ORDER BY id").fetchall()
    finally:
        con.close()


def merge(dd):
    for k in dd.gchk if isinstance(dd.gchk, dict) else ():
        dd.gchk[k] = True
    n = dd.apply(ask=False)
    pump(lambda: not dd.working)
    return n


def wait(d):
    pump(lambda: not d.working)
    pump()


class Held:
    """다른 연결이 쓰기 잠금을 쥔 동안."""

    def __enter__(self):
        self.con = sqlite3.connect(DB, isolation_level=None)
        self.con.execute("PRAGMA busy_timeout = 5000")
        self.con.execute("BEGIN IMMEDIATE")

    def __exit__(self, *a):
        self.con.rollback()
        self.con.close()


if CHILD:
    fd = opened()
    dd = fd.open_dupes(exec_=False)
    pump(lambda: not dd.working)
    if CHILD == "mid":                               # 둘째 파일을 옮긴 직후 꺼짐
        real, n = fd._rename, [0]

        def rn(*a, **k):
            ok = real(*a, **k)
            n[0] += 1
            if n[0] == 2:
                os.kill(os.getpid(), 7)
            return ok
        fd._rename = rn
    else:                                            # 다 옮기고 명함 DB 를 쓰기 직전 꺼짐
        P.merge_db = lambda *a, **k: os.kill(os.getpid(), 7)
    merge(dd)
    os._exit(3)                                      # 여기 오면 멈추지 않은 것

try:
    print("=== A·B. 거래 ===")
    ids = fresh()
    st = S.BizcardStore(DB)
    with H.source(st, "merge"):
        a_in = st.con.in_transaction
    chk(not a_in and not st.con.in_transaction, "A 출처를 적어도 거래가 열리지 않는다", (a_in, st.con.in_transaction))
    P.update_card(st, ids[0], {"memo": "가짜 메모"})
    with H.source(st, "merge"):
        P.update_card(st, ids[0], {"title": "과장"})
    srcs = [r[0] for r in st.con.execute("SELECT src FROM card_history WHERE card_id=? ORDER BY id DESC LIMIT 2", (ids[0],))]
    chk(srcs == ["merge", "edit"], "A 변경 기록의 출처는 그대로 남는다", srcs)
    real_srcs, real_core, hit, armed = P.field_srcs, P._merge_db, [], []

    def core(*a, **k):                               # 병합 쓰기 안에서만(창의 계획 세우기도 field_srcs 를 읽는다)
        armed.append(1)
        return real_core(*a, **k)
    P._merge_db = core

    def barge(store, cid):
        out = real_srcs(store, cid)
        if armed and not hit:                                  # 병합이 읽은 바로 뒤 — 다른 연결이 커밋을 시도한다
            def other():
                c = sqlite3.connect(DB, timeout=10)
                c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('barge', '1')")
                c.commit()
                c.close()
            hit.append(threading.Thread(target=other))
            hit[0].start()
            hit[0].join(0.5)                         # 새 코드에서는 병합이 끝날 때까지 상대가 기다린다
        return out
    P.field_srcs = barge
    st.close()
    fd = opened()
    dd = fd.open_dupes(exec_=False); wait(dd)
    n0 = len(dd.groups)
    merge(dd); wait(dd)
    P.field_srcs, P._merge_db = real_srcs, real_core
    hit[0].join(10) if hit else None
    chk(hit and n0 == 2 and len(rows()) == 2 and not said, "B 읽고 쓰는 사이 다른 연결이 커밋해도 병합된다", (n0, len(rows()), said))
    chk(sum("병합 보관" in f for f in files()) >= 4, "B 뺀 명함의 사진은 '병합 보관' 으로", files())

    print("\n=== D. 쓸 수 없을 때 ===")
    f1, r1 = files(), rows()
    said.clear()
    with Held():
        dd.undo(ask=False); wait(dd)
        chk(files() == f1, "D 병합 되돌리기 — 명함 DB 를 못 쓰면 파일도 그대로", files())
    chk(rows() == r1 and said and dd.can_undo(), "D 되돌리기 실패를 알리고 다시 할 수 있다", said)
    dd.undo(ask=False); wait(dd)
    f0, r0 = files(), rows()
    chk(len(r0) == 4 and not any("병합 보관" in f for f in f0) and not dd.can_undo(), "D 잠금이 풀리면 되돌려진다", (len(r0), f0))

    said.clear()
    real_merge, gate = P.merge_db, []

    def locked(*a, **k):                             # 파일을 옮긴 뒤 명함 DB 를 쓰려는 순간 다른 연결이 쥐고 있다
        if not gate:
            gate.append(1)
        raise sqlite3.OperationalError("database is locked")
    P.merge_db = locked
    merge(dd); wait(dd)
    P.merge_db = real_merge
    chk(gate and files() == f0 and rows() == r0, "D 병합 — 명함 DB 쓰기 실패면 사진이 제자리로", files())
    chk(said and "제자리로 돌렸" in said[-1] and not dd.can_undo() and dd.isEnabled(), "D 병합 실패를 알린다", said)

    ui = S.BizcardStore(DB, ui=True)                 # 오래 사는 창의 연결
    fd._card = P.card_by_id(fd._store(), ids[0]); fd._recent_id = ids[0]
    slot = ""
    with Held():
        try:
            ui.con.execute("UPDATE cards SET memo='x' WHERE id=?", (ids[0],))
        except sqlite3.OperationalError:
            pass
        try:
            fd._recent_hit()
        except sqlite3.OperationalError as e:
            slot = str(e)
    ui.con.execute("SELECT * FROM cards").fetchall()
    con = sqlite3.connect(DB); con.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('later', '\"1\"')"); con.commit(); con.close()
    chk(not ui.con.in_transaction and ui.meta_get("later") == "1" and not slot,
        "D 쓰기가 잠겨 실패해도 창의 연결이 옛 내용에 묶이지 않고, '최근' 은 조용히 건너뛴다", (ui.con.in_transaction, ui.meta_get("later"), slot))
    ui.close()

    print("\n=== C. 한 거래 ===")
    said.clear()
    calls = []

    def second(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise sqlite3.OperationalError("disk I/O error")
        return real_merge(*a, **k)
    P.merge_db = second
    merge(dd); wait(dd)
    P.merge_db = real_merge
    chk(len(calls) == 2 and rows() == r0 and files() == f0, "C 둘째 묶음에서 실패하면 첫 묶음도 그대로", (len(calls), len(rows())))

    print("\n=== E. 제자리로 못 돌린 사진 ===")
    said.clear()
    grip = []

    def grab(*a, **k):
        p = next(p for p in (CARDS / P.HOLD_DIR).rglob("*") if p.is_file())
        grip.append(open(p, "rb"))                   # 다른 프로그램이 열고 있음
        raise sqlite3.OperationalError("database is locked")
    P.merge_db = grab
    merge(dd); wait(dd)
    P.merge_db = real_merge
    left = [f for f in files() if "병합 보관" in f]
    chk(len(left) == 1 and said and "병합 보관" in said[-1] and dd.can_undo(), "E 어디에 남았는지 알리고 [병합 되돌리기] 가 남는다", (left, said))
    grip[0].close()
    chk(merge(dd) == 0, "E 남은 것이 있으면 새 병합보다 먼저 제자리로")
    wait(dd)
    chk(files() == f0 and rows() == r0 and not dd.can_undo(), "E 모두 제자리·명단 그대로", files())
    dd.close()

    print("\n=== D. 명단 관리·사진 삭제 ===")
    fd.hold_on = False
    said.clear()
    with Held():
        n = fd.delete_cards([P.card_by_id(fd._store(), ids[0])], ask=False)
    chk(not n and files() == f0 and rows() == r0 and said, "D 명단 삭제 — 명함 DB 를 못 쓰면 사진도 그대로", (n, files()))
    ros = RD.RosterDialog(fd); ros.show(); pump()
    ros._record([ids[0]], lambda: fd.delete_cards([P.card_by_id(fd._store(), ids[0])], ask=False))
    f2, r2 = files(), rows()
    chk(len(r2) == 3 and len(ros.undo_stack) == 1, "D 명단 관리에서 지움", len(r2))
    with Held():
        try:
            ros.undo()
        except sqlite3.OperationalError:
            pass
    chk(files() == f2 and rows() == r2 and len(ros.undo_stack) == 1, "D 명단 관리 되돌리기 — 못 쓰면 파일·명단·차례 모두 그대로", files())
    ros.undo(); pump()
    chk(files() == f0 and [r[:3] for r in rows()] == [r[:3] for r in r0], "D 다시 누르면 되돌려진다", files())
    said.clear()

    def half():                                      # 사진을 옮긴 뒤 DB 쓰기가 실패
        fd._trash([os.path.realpath(P.card_by_id(fd._store(), ids[1])["front"])])
        raise sqlite3.OperationalError("database is locked")
    try:
        ros._record([ids[1]], half)
    except sqlite3.OperationalError:
        pass
    chk(files() == f0 and said, "D 명단 관리의 일이 도중에 실패하면 옮긴 사진이 제자리로", (files(), said))
    ros.close(); fd.close()

    print("\n=== F. 도중에 꺼짐 ===")
    for how in ("mid", "late"):
        rc = subprocess.run([sys.executable, os.path.abspath(__file__), how, str(TMP)], timeout=40,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        moved = files() != f0
        fd = opened()
        dd = fd.open_dupes(exec_=False)
        said.clear()
        if not dd.isVisible():
            dd.show()
        pump(lambda: files() == f0, timeout=5); wait(dd)
        chk(rc == 7 and moved and files() == f0 and any("멈췄" in s for s in said),
            "F %s — 다시 열면 멈춘 일을 알리고 제자리로" % how, (rc, moved, files(), said))
        chk([r[:3] for r in rows()] == [r[:3] for r in r0] and not dd.can_undo(), "F %s — 명단은 그대로" % how)
        dd.close(); fd.close()
        for f in files():                            # 수정 전 코드로 돌릴 때도 다음 차례가 이어지게
            p = CARDS / f
            if P.HOLD_DIR in f:
                q = next((CARDS / x for x in f0 if Path(x).name == p.name and not (CARDS / x).exists()), None)
                if q is not None:
                    shutil.move(p, q)

    print("\n=== G. 따라가기 차례 ===")
    from viewer.app import MainWindow
    me = types.SimpleNamespace()
    a = rows()[0][1]
    b = str(CARDS / P.HOLD_DIR / Path(a).name)
    bad = 0
    for _ in range(12):
        k0 = getattr(me, "_bizcard_follow_done", 0)
        MainWindow._bizcard_follow(me, [(a, b)])
        MainWindow._bizcard_follow(me, [(b, a)])
        pump(lambda: getattr(me, "_bizcard_follow_done", 0) >= k0 + 2, timeout=10)
        bad += os.path.normcase(rows()[0][1]) != os.path.normcase(a)
        con = sqlite3.connect(DB); con.execute("UPDATE cards SET front=? WHERE id=?", (a, rows()[0][0])); con.commit(); con.close()
    chk(bad == 0, "G 옮기자마자 되돌려도 명단의 경로가 제자리", bad)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
print("FAILURES: %d" % len(fails))
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
