# -*- coding: utf-8 -*-
"""261211-50(단어학습 SOT §4, 릴리스 SOT §2.4 ①③④⑤⑥⑧) study.db 판 — `PRAGMA user_version`, 새 판은 읽기만, 올리기는 한 트랜잭션.

실제 `StudyStore` 를 임시 폴더의 study.db 로 연다(사용자 설정 폴더는 쓰지 않는다):
A. 옛 DB(판 0, `vocab_page.pos` 없음) — 판 1·열 더함·내용 그대로·읽기만 아님·백업 없음(0 → 1 은 내용을 바꾸지 않는다)
B. 새 파일 — 판 1·표 있음
C. 새 판(+1) DB — 판 그대로·없는 표를 만들지 않음·읽기는 됨·쓰기(쪽·만든 상태·뜻·[저장]·파일 따라가기)는 아무것도 안 함·보류 안 붙임·error.log 한 줄
D. 연 뒤 다른 프로세스가 판을 올림 — 다음 쓰기부터 읽기만(§2.4 ⑥)
E. 올리기 중간 실패 — 되돌려 판 0·만든 표 없음·읽기만(newer 아님)·생성자는 계속
F. 백업 단계 — 올리기 직전 `study.db.v1.bak`(옛 판·내용 그대로), 백업은 최근 STUDY_DB_BACKUP_KEEP 벌만
G. 앱 시작 배경 준비(`prepare_main_db`)가 이미 있는 옛 DB 의 판을 올린다(메인이 올리지 않게)
H. 화면 — 새 판이면 단어장 첫 연결 때 상태 줄 한 줄(묻는 창 없음)
"""
import os, sys, sqlite3, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication, QStatusBar

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)            # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_study_db_version_%d" % os.getpid())
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra if not c else "")
    if not c:
        fails.append(m)


from viewer import settings_store
logged = []
settings_store._log_error = lambda text: logged.append(text)      # error.log 대신 모은다
from viewer.study import study_store as SS
from viewer.study.study_store import StudyStore

CUR = getattr(SS, "STUDY_DB_VERSION", 1)


def uv(p):
    c = sqlite3.connect(str(p))
    try:
        return c.execute("PRAGMA user_version").fetchone()[0]
    finally:
        c.close()


def tables(p):
    c = sqlite3.connect(str(p))
    try:
        return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        c.close()


def count(p, sql):
    c = sqlite3.connect(str(p))
    try:
        return c.execute(sql).fetchone()[0]
    finally:
        c.close()


def old_db(p, version=0, with_pos=False, defs=True):
    """옛 꼴 study.db — 쪽 하나·쪽 어휘 하나."""
    c = sqlite3.connect(str(p))
    c.executescript(f"""
        CREATE TABLE ocr_page(file_key TEXT, page INTEGER, text TEXT, dpi INTEGER,
            engine TEXT, source TEXT, conf REAL, done_at TEXT, PRIMARY KEY(file_key, page));
        CREATE TABLE ocr_word(file_key TEXT, page INTEGER, lemma TEXT, surface TEXT, lang TEXT,
            x0 REAL, y0 REAL, x1 REAL, y1 REAL, conf REAL);
        CREATE TABLE vocab(file_key TEXT, lemma TEXT, lang TEXT, level TEXT, zipf REAL, freq_in_book INTEGER,
            PRIMARY KEY(file_key, lemma, lang));
        CREATE TABLE vocab_page(file_key TEXT, page INTEGER, lemma TEXT, lang TEXT, count INTEGER,
            {'pos INTEGER DEFAULT 0,' if with_pos else ''} PRIMARY KEY(file_key, page, lemma, lang));
        CREATE TABLE study_meta(file_key TEXT PRIMARY KEY, path TEXT, page_count INTEGER, lang TEXT, updated_at TEXT);
        {'CREATE TABLE vocab_def(lemma TEXT, lang TEXT, sense INTEGER, definition TEXT, source TEXT, PRIMARY KEY(lemma, lang, sense));' if defs else ''}
        {'CREATE TABLE vocab_example(lemma TEXT, lang TEXT, example TEXT, source TEXT, PRIMARY KEY(lemma, lang, source, example));' if defs else ''}
        INSERT INTO ocr_page VALUES('k1', 0, '옛 글', 300, 'tess', 'ocr', 90.0, '2026-01-01');
        INSERT INTO vocab_page(file_key, page, lemma, lang, count) VALUES('k1', 0, 'asphalt', 'en', 3);
        PRAGMA user_version = {int(version)};
    """)
    c.commit()
    c.close()


def reset_log():
    logged.clear()
    if hasattr(SS, "_RO_LOGGED"):
        SS._RO_LOGGED["done"] = False


def words():
    return [{"surface": "new", "lemma": "new", "x0": 0, "y0": 0, "x1": 1, "y1": 1}]


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    td = Path(td)

    # A. 옛 DB(판 0)
    reset_log()
    pa = td / "a" / "study.db"; pa.parent.mkdir()
    old_db(pa, 0, with_pos=False)
    st = StudyStore(pa)
    cols = {r[1] for r in st.conn.execute("PRAGMA table_info(vocab_page)")}
    chk(uv(pa) == CUR == 1, "A1 옛 DB(판 0) → 판 1", f"uv={uv(pa)}")
    chk("pos" in cols, "A2 vocab_page.pos 열 더함")
    chk(st.get_page_text("k1", 0) == "옛 글" and count(pa, "SELECT count FROM vocab_page") == 3, "A3 내용 그대로")
    chk(not getattr(st, "readonly", True), "A4 읽기만 아님")
    st.close()
    chk(not list(pa.parent.glob("*.bak")), "A5 0 → 1 은 백업 없음", str(list(pa.parent.glob("*.bak"))))
    st = StudyStore(pa); st.close()
    chk(uv(pa) == 1, "A6 다시 열어도 판 1")

    # B. 새 파일
    pb = td / "b" / "study.db"
    st = StudyStore(pb); st.close()
    chk(uv(pb) == 1 and {"ocr_page", "vocab_def", "study_meta"} <= tables(pb), "B 새 파일 — 판 1·표 있음", f"uv={uv(pb)}")

    # C. 새 판(+1) DB — 읽기만
    reset_log()
    pc = td / "c" / "study.db"; pc.parent.mkdir()
    old_db(pc, CUR + 1, with_pos=True, defs=False)
    SS.enable_pending(True, path=td / "c" / "pending.db")
    try:
        st = StudyStore(pc)
        chk(getattr(st, "readonly", False) and getattr(st, "newer", False), "C1 readonly·newer")
        chk(uv(pc) == CUR + 1, "C2 판 그대로(낮추지 않음)", f"uv={uv(pc)}")
        chk("vocab_def" not in tables(pc), "C3 없는 표를 만들지 않음", str(sorted(tables(pc))))
        chk(st.get_page_text("k1", 0) == "옛 글", "C4 읽기는 됨")
        chk(not getattr(st, "_pend", True), "C5 보류 저장소를 붙이지 않음")
        err = None
        try:
            st.save_page("k1", 1, "새 글", dpi=300, engine="t", source="ocr", conf=1.0, words=words(), lang="en")
            st.set_meta("k1", "x.pdf", 2, "en")
            st.save_vocab("k1", [{"lemma": "b", "lang": "en", "level": "B1"}])
            st.save_page_lemmas("k1", [{"page": 0, "lemma": "b", "lang": "en"}])
            st.clear_file("k1")
            r1 = st.commit_pending("k1")
            r2 = st.carry_file("k1", "k2", "y.pdf")
            r3 = st.remap_pages("k1", [("k1", 0)])
        except Exception as e:
            err = e
        chk(err is None, "C6 쓰기 함수는 예외 없이 아무것도 안 함", repr(err))
        chk(count(pc, "SELECT COUNT(*) FROM ocr_page") == 1 and count(pc, "SELECT COUNT(*) FROM study_meta") == 0
            and count(pc, "SELECT file_key FROM ocr_page") == "k1", "C7 내용 그대로")
        chk(err is None and not (r1 or r2 or r3), "C8 [저장]·따라가기·쪽 옮기기는 False")
        st.close()
        chk(len(logged) == 1 and "study.db" in logged[0], "C9 error.log 한 줄", str(logged))
        StudyStore(pc).close()
        chk(len(logged) == 1, "C10 프로세스마다 한 번", str(logged))
    finally:
        SS.enable_pending(False)

    # D. 연 뒤 다른 프로세스가 판을 올림
    reset_log()
    pd = td / "d" / "study.db"
    st = StudyStore(pd)
    c = sqlite3.connect(str(pd)); c.execute(f"PRAGMA user_version = {CUR + 1}"); c.commit(); c.close()
    st.save_page("k9", 0, "늦은 글", dpi=0, engine="t", source="ocr", conf=1.0, words=words(), lang="en")
    chk(count(pd, "SELECT COUNT(*) FROM ocr_page") == 0 and getattr(st, "readonly", False), "D 다른 프로세스가 올린 뒤 쓰기 안 함·읽기만")
    st.close()

    # E. 올리기 중간 실패
    reset_log()
    pe = td / "e" / "study.db"; pe.parent.mkdir()
    old_db(pe, 0)
    steps = getattr(SS, "_STEPS", None)
    if steps is None:
        chk(False, "E 단계 표 _STEPS 없음")
    else:
        keep = dict(steps)

        def boom(c):
            c.execute("CREATE TABLE half_done(x)")
            raise RuntimeError("검사 — 중간 실패")
        steps[0] = (boom, False)
        err = None
        try:
            st = StudyStore(pe)
        except Exception as e:
            err = e
        finally:
            steps.clear(); steps.update(keep)
        chk(err is None, "E1 생성자는 계속", repr(err))
        chk(uv(pe) == 0 and "half_done" not in tables(pe), "E2 되돌려 판 0·만든 표 없음", f"uv={uv(pe)} {sorted(tables(pe))}")
        if err is None:
            chk(st.readonly and not st.newer and st.get_page_text("k1", 0) == "옛 글", "E3 읽기만(newer 아님)·읽기는 됨")
            st.close()
        chk(any("실패" in t for t in logged), "E4 error.log 에 까닭", str(logged))

    # F. 백업 단계(판 1 → 2 를 검사에서만)
    reset_log()
    pf = td / "f" / "study.db"
    st = StudyStore(pf)
    st.save_page("kf", 0, "백업 글", dpi=0, engine="t", source="ocr", conf=1.0, words=words(), lang="en")
    st.close()
    for i, name in enumerate(("study.db.v97.bak", "study.db.v98.bak", "study.db.v99.bak")):
        f = pf.parent / name
        f.write_bytes(b"x")
        t = time.time() - 1000 + i
        os.utime(f, (t, t))
    if steps is not None and hasattr(SS, "STUDY_DB_BACKUP_KEEP"):
        keep_v, keep_s = SS.STUDY_DB_VERSION, dict(steps)

        def add_col(c):
            if "extra" not in {r[1] for r in c.execute("PRAGMA table_info(study_meta)")}:
                c.execute("ALTER TABLE study_meta ADD COLUMN extra TEXT")
        SS.STUDY_DB_VERSION = 2
        steps[1] = (add_col, True)
        try:
            st = StudyStore(pf); st.close()
        finally:
            SS.STUDY_DB_VERSION = keep_v
            steps.clear(); steps.update(keep_s)
        bak = pf.parent / "study.db.v1.bak"
        chk(uv(pf) == 2, "F1 판 2 로", f"uv={uv(pf)}")
        chk(bak.exists() and uv(bak) == 1 and count(bak, "SELECT text FROM ocr_page") == "백업 글", "F2 study.db.v1.bak — 옛 판·내용 그대로")
        baks = sorted(f.name for f in pf.parent.glob("study.db.v*.bak"))
        chk(len(baks) == SS.STUDY_DB_BACKUP_KEEP == 2 and "study.db.v1.bak" in baks, "F3 백업은 최근 두 벌만", str(baks))
    else:
        chk(False, "F 백업 상수·단계 표 없음")

    # G. 앱 시작 배경 준비가 옛 DB 판을 올린다
    pg = td / "g" / "study.db"; pg.parent.mkdir()
    old_db(pg, 0)
    keep_def = SS.default_db_path
    SS.default_db_path = lambda: pg
    try:
        SS.prepare_main_db()
    finally:
        SS.default_db_path = keep_def
    chk(uv(pg) == 1, "G 배경 준비(prepare_main_db)가 이미 있는 옛 DB 를 판 1 로", f"uv={uv(pg)}")

    # H. 화면 — 상태 줄 한 줄
    reset_log()
    ph = td / "h" / "study.db"; ph.parent.mkdir()
    old_db(ph, CUR + 1, with_pos=True)
    from viewer.study_controller import StudyMixin

    class _W(StudyMixin):
        pass
    w = _W()
    w._study_store = None
    w.status = QStatusBar()
    SS.default_db_path = lambda: ph
    try:
        st = w._study_get_store()
    finally:
        SS.default_db_path = keep_def
    msg = w.status.currentMessage()
    chk(getattr(st, "readonly", False) and "읽기만" in msg, "H 새 판이면 상태 줄 한 줄", repr(msg))
    st.close()

print("ALL PASS" if not fails else f"FAIL {len(fails)}: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)                         # 검사 작성 SOT §14.7.2-26
