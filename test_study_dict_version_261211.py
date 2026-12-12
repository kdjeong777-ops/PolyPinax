# -*- coding: utf-8 -*-
"""261211-49(단어장 SOT §3.2, 릴리스 SOT §2.4 ③④⑤⑧) 단어장 사전 판 — 새 판은 읽기만, 판은 낮추지 않음, 올리기 전 백업·한 트랜잭션.

실제 `DictStore` 를 임시 폴더의 dict.db·user_dict.db 로 연다(사용자 설정 폴더는 쓰지 않는다):
A. 새 판 dict.db(user_version·meta 판 +1) — 판·meta 칸이 그대로, `newer`·`read_only`, 읽기는 되고 쓰기는 막히며 내용 그대로, error.log 한 줄
B. 새 판 user_dict.db(user_version +1) — 판 그대로, 읽기만, 사용자 뜻 그대로
C. 옛 판(meta 6) — 올리기 직전 `dict.db.v6.bak`(옛 판 그대로)·판 7, 백업은 최근 BAK_KEEP 벌만
D. 지금 판(meta 7·user_version 0 — 이 판 전 파일) — 판 표시를 user_version 으로 옮기되 dict.db 백업은 만들지 않음
E. 옮기기 중간 실패 — 되돌려 옛 판·옛 표 그대로, 읽기만, 앱(생성자)은 계속
F. 새 파일 — dict.db 판 7·user_dict.db 판 1, 백업 없음
G. 화면 — 새 판 사전이면 동봉 용어집을 넣지 않고 상태 줄에 한 줄(묻는 창 없음)
"""
import os, sys, sqlite3, tempfile, time, contextlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)            # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_dict_version_%d" % os.getpid())
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra if not c else "")
    if not c:
        fails.append(m)


from viewer import settings_store
logged = []
settings_store._log_error = lambda text: logged.append(text)      # error.log 대신 모은다
from viewer.study import dict_store as DS
from viewer.study.dict_store import DictStore


@contextlib.contextmanager
def raw(p):
    """확정하고 **닫는** 연결(sqlite3 의 with 는 닫지 않아 임시 폴더를 못 지운다)."""
    c = sqlite3.connect(str(p))
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def meta_v(p):
    with raw(p) as c:
        r = c.execute("SELECT value FROM dict_meta WHERE key='schema_version'").fetchone()
        return r[0] if r else None


def uv(p):
    with raw(p) as c:
        return c.execute("PRAGMA user_version").fetchone()[0]


def make(td):
    p = Path(td) / "dict.db"
    s = DictStore(p)
    s.add_source("base_x", "검사 사전", priority=50)
    s.add_entry(source_id="base_x", term_en="asphalt", def_ko="아스팔트")
    s.add_entry(source_id=DS.USER_SOURCE_ID, term_en="binder", def_ko="결합재")
    s.conn.commit()
    s.close()
    return p


def count(p, table="dict_entry"):
    with raw(p) as c:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def reset_log():
    logged.clear()
    if hasattr(DS, "_RO_LOGGED"):
        DS._RO_LOGGED = False


# ---- A 새 판 dict.db ----
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    p = make(td)
    NEW = DS.SCHEMA_VERSION + 1
    with raw(p) as c:
        c.execute(f"PRAGMA user_version = {NEW}")
        c.execute("UPDATE dict_meta SET value=? WHERE key='schema_version'", (str(NEW),))
    n0 = count(p)
    reset_log()
    s = DictStore(p)
    chk(getattr(s, "newer", False) and getattr(s, "read_only", False), "A1 새 판 사전 — newer·read_only")
    hits = [r["def_ko"] for r in s.conn.execute("SELECT def_ko FROM dict_entry WHERE norm_en='asphalt'")]
    chk(hits == ["아스팔트"], "A2 새 판 사전도 읽기는 된다(겹쳐 보기)", str(hits))
    wrote = True
    try:
        s.add_entry(source_id="base_x", term_en="tack", def_ko="택")
    except sqlite3.OperationalError:
        wrote = False
    chk(not wrote, "A3 새 판 사전에 쓰지 않는다(query_only)")
    s.close()
    chk(uv(p) == NEW and meta_v(p) == str(NEW), "A4 판 칸(user_version·meta)을 자기 판으로 덮어쓰지 않는다",
        f"uv={uv(p)} meta={meta_v(p)}")
    chk(count(p) == n0, "A5 내용 그대로", f"{count(p)} vs {n0}")
    chk(len(logged) == 1 and "새 판" in logged[0], "A6 error.log 에 한 줄", str(logged))
    s2 = DictStore(p)
    s2.close()
    chk(len(logged) == 1, "A7 같은 프로세스에서 다시 열어도 줄은 한 번", str(len(logged)))
    chk(not list(Path(td).glob("*.bak")), "A8 새 판은 백업도 옮기기도 하지 않는다")

# ---- B 새 판 user_dict.db ----
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    p = make(td)
    up = Path(td) / "user_dict.db"
    UNEW = getattr(DS, "USER_SCHEMA_VERSION", 1) + 1
    with raw(up) as c:
        c.execute(f"PRAGMA user_version = {UNEW}")
    reset_log()
    s = DictStore(p)
    ro = getattr(s, "read_only", False)
    s.close()
    chk(ro, "B1 새 판 사용자 사전 — 읽기만")
    chk(uv(up) == UNEW and count(up) == 1, "B2 사용자 사전 판·뜻 그대로", f"uv={uv(up)} n={count(up)}")

# ---- C 옛 판(meta 6) → 백업 뒤 올림 ----
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    p = make(td)
    with raw(p) as c:
        c.execute("PRAGMA user_version = 0")
        c.execute("UPDATE dict_meta SET value='6' WHERE key='schema_version'")
    keep = getattr(DS, "BAK_KEEP", 2)
    for i, old in enumerate((3, 4, 5)):                 # 더 오래된 백업 셋
        f = Path(td) / f"dict.db.v{old}.bak"
        f.write_bytes(b"x")
        t = time.time() - 1000 + i
        os.utime(f, (t, t))
    s = DictStore(p)
    s.close()
    bak = Path(td) / "dict.db.v6.bak"
    chk(bak.exists() and meta_v(bak) == "6", "C1 올리기 직전 dict.db.v6.bak(옛 판 그대로)")
    chk(uv(p) == DS.SCHEMA_VERSION and meta_v(p) == str(DS.SCHEMA_VERSION), "C2 판 7 로 올림", f"uv={uv(p)}")
    baks = sorted(x.name for x in Path(td).glob("dict.db.v*.bak"))
    chk(len(baks) == keep and "dict.db.v6.bak" in baks, f"C3 백업은 최근 {keep} 벌만", str(baks))
    chk(bak.exists() and count(bak) == count(p), "C4 백업에 내용이 다 있다")

# ---- D 지금 판, 판 표시만 옛 meta ----
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    p = make(td)
    with raw(p) as c:
        c.execute("PRAGMA user_version = 0")
    s = DictStore(p)
    s.close()
    chk(uv(p) == DS.SCHEMA_VERSION, "D1 판 표시를 user_version 으로 옮김", str(uv(p)))
    chk(not list(Path(td).glob("dict.db.v*.bak")), "D2 같은 판이면 dict.db 백업을 만들지 않는다")

# ---- E 옮기기 중간 실패 → 되돌림·읽기만 ----
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    p = Path(td) / "dict.db"
    with raw(p) as c:                                   # 판 6 옛 파일 — 표는 meta·출처뿐
        c.execute("CREATE TABLE dict_meta(key TEXT PRIMARY KEY, value TEXT)")
        c.execute("INSERT INTO dict_meta VALUES('schema_version','6')")
        c.execute("CREATE TABLE dict_source(source_id TEXT PRIMARY KEY, name TEXT, kind TEXT, reference TEXT,"
                  " enabled INTEGER, priority INTEGER, created_at TEXT)")
    orig = getattr(DictStore, "_set_versions", None)

    def boom(self, *a, **k):
        raise sqlite3.OperationalError("검사 — 옮기기 중간 실패")
    ok_ctor, ro = True, None
    if orig is not None:
        DictStore._set_versions = boom
    reset_log()
    try:
        s = DictStore(p)
        ro = getattr(s, "read_only", None)
        s.close()
    except Exception as e:                              # noqa: BLE001
        ok_ctor = False
        print("   생성자 예외:", type(e).__name__, e)
    finally:
        if orig is not None:
            DictStore._set_versions = orig
    chk(orig is not None, "E0 판 쓰기가 한 곳(_set_versions)")
    chk(ok_ctor and ro is True, "E1 실패해도 생성자는 끝나고 읽기만", f"ro={ro}")
    with raw(p) as c:
        tabs = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        cols = {r[1] for r in c.execute("PRAGMA table_info(dict_source)")}
    chk(meta_v(p) == "6" and uv(p) == 0, "E2 옛 판 그대로", f"meta={meta_v(p)} uv={uv(p)}")
    chk("dict_entry" not in tabs and "version" not in cols, "E3 만든 표·더한 열이 되돌려짐(한 트랜잭션)", f"{tabs} {cols}")
    chk(any("실패" in x for x in logged), "E4 error.log 에 까닭", str(logged))

# ---- F 새 파일 ----
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    p = Path(td) / "dict.db"
    s = DictStore(p)
    s.close()
    chk(uv(p) == DS.SCHEMA_VERSION and uv(Path(td) / "user_dict.db") == getattr(DS, "USER_SCHEMA_VERSION", -1),
        "F1 새 파일 — dict.db 판 7·user_dict.db 판 1", f"{uv(p)} {uv(Path(td) / 'user_dict.db')}")
    chk(not list(Path(td).glob("*.bak")), "F2 새 파일은 백업 없음")

# ---- G 화면: 새 판이면 넣지 않고 상태 줄 한 줄 ----
from viewer.settings_store import settings_dir
from viewer.study import glossary_import as GI
from viewer.study_controller import StudyMixin
real = DS.default_db_path()
real.parent.mkdir(parents=True, exist_ok=True)
chk("polypdf_dict_version" in str(real) or "qttest" in str(real).lower(), "G0 시험 설정 폴더", str(real))
s = DictStore(real)
s.close()
with raw(real) as c:
    c.execute(f"PRAGMA user_version = {DS.SCHEMA_VERSION + 1}")
    c.execute("DELETE FROM dict_source WHERE kind='base'")
    c.execute("DELETE FROM dict_entry")


class FakeStatus:
    def __init__(self):
        self.msgs = []

    def showMessage(self, m, t=0):
        self.msgs.append(m)


class Fake:
    _dict_store = None
    _prefs = {}

    def __init__(self):
        self.status = FakeStatus()

    def _sync_dict_file_sel(self):
        pass


GI._PREP.update(ev=None, seeded=None)
f = Fake()
reset_log()
ds = StudyMixin._study_get_dict(f)
nbase = ds.conn.execute("SELECT COUNT(*) FROM dict_source WHERE kind='base'").fetchone()[0]
chk(nbase == 0, "G1 새 판 사전에 동봉 용어집을 넣지 않는다", str(nbase))
chk(any("새 판" in m for m in f.status.msgs), "G2 상태 줄에 한 줄", str(f.status.msgs))
ds.close()
chk(uv(real) == DS.SCHEMA_VERSION + 1, "G3 판 그대로", str(uv(real)))

print()
print("ALL PASS" if not fails else f"FAIL {len(fails)}: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)
