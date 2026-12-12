# -*- coding: utf-8 -*-
"""261211-53: 새 판이 만든 자료를 옛 판 앱이 열어도 판을 낮추거나 모르는 칸을 지우지 않는다 — 릴리스 SOT §2.4 ③④⑤⑧.

  P  사진 색인(`photo_index.db`, 사진 보기 SOT §4.24): 더 큰 판(user_version·옛 meta 'schema' 둘 다)을 열면 판이 그대로·내용 그대로,
     옛 판(meta 3, people 열 없음)은 열 더하기 + user_version = SCHEMA, 같은 판을 다시 열면 쓰기 없음(261105-10)
  S  settings.json(마스터 §8.2): 판이 더 큰 파일을 MainWindow 가 읽고 실제 저장 길(`_save_settings_now`)로 쓰면
     판은 그 파일 판·새 판의 맨 위 키·preferences 키가 남고, 이 앱이 아는 키는 이 앱 값.
     같은 판 파일의 모르는 키는 종전대로 남지 않음(옮기기가 지운 키를 되살리지 않는다), 옛 판 파일은 CURRENT_SCHEMA 로 옮김
"""
import json
import os
import sqlite3
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

ok = True


def check(name, cond, extra=""):
    global ok
    print(("  OK  " if cond else " FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
    ok = ok and bool(cond)


from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)        # 검사 작성 SOT §14.7.2 — 사용자 실제 폴더를 쓰지 않는다
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_data_version_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "데이터 판", echo=False)                         # §14.7.2 의 6 — 메인 창 모달을 닫는다

from viewer import settings_store, photo_index, bg_write

SD = settings_store.settings_dir()
SD.mkdir(parents=True, exist_ok=True)


def _uv(path):
    c = sqlite3.connect(path)
    try:
        uv = c.execute("PRAGMA user_version").fetchone()[0]
        meta = c.execute("SELECT v FROM meta WHERE k='schema'").fetchone()
        cols = {r[1] for r in c.execute("PRAGMA table_info(photos)")}
        n = c.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        return uv, (meta[0] if meta else None), cols, n
    finally:
        c.close()


def _make_db(path, meta_v=None, uv=0, people=True, extra_col=False):
    for suf in ("", "-wal", "-shm"):
        try:
            os.remove(str(path) + suf)
        except OSError:
            pass
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE photos(key TEXT PRIMARY KEY, path TEXT NOT NULL, folder TEXT NOT NULL, name TEXT NOT NULL, ext TEXT,
            size INTEGER, mtime_ns INTEGER, width INTEGER, height INTEGER, taken TEXT, camera TEXT, tags TEXT, zip TEXT, member TEXT,
            ocr TEXT, at_ver INTEGER, kind TEXT);
        CREATE VIRTUAL TABLE photo_fts USING fts5(key UNINDEXED, body, tokenize='unicode61');
        CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
    """)
    if people:
        c.execute("ALTER TABLE photos ADD COLUMN people TEXT")
    if extra_col:
        c.execute("ALTER TABLE photos ADD COLUMN future TEXT")
    c.execute("INSERT INTO photos(key, path, folder, name) VALUES('k1', 'p1', 'f', 'a.jpg')")
    if meta_v is not None:
        c.execute("INSERT INTO meta(k, v) VALUES('schema', ?)", (str(meta_v),))
    c.execute("PRAGMA user_version = %d" % uv)
    c.commit()
    c.close()


try:
    S = photo_index.SCHEMA
    db = SD / "pi_test.db"

    # ---------- P 사진 색인 ----------
    _make_db(db, meta_v=S + 1, extra_col=True)          # 새 판 앱이 쓴 꼴(옛 meta 칸)
    photo_index.connect(db).close()
    uv, meta, cols, n = _uv(db)
    check("P1 meta 판이 더 큰 색인 — 판을 낮추지 않음", meta == str(S + 1) and uv in (0, S + 1), f"uv={uv} meta={meta}")
    check("P1 내용·새 열 그대로", n == 1 and "future" in cols)

    _make_db(db, meta_v=S, uv=S + 1, extra_col=True)     # 새 판 앱이 쓴 꼴(user_version)
    photo_index.connect(db).close()
    uv, meta, cols, n = _uv(db)
    check("P2 user_version 이 더 큰 색인 — 판 그대로", uv == S + 1, f"uv={uv}")

    _make_db(db, meta_v=3, people=False)                  # 옛 판(people 열 없음)
    con = photo_index.connect(db)
    check("P3 옛 판 열고 난 연결은 트랜잭션을 쥐지 않음", not con.in_transaction)
    con.close()
    uv, meta, cols, n = _uv(db)
    check("P3 옛 판 → 열 더하고 user_version = SCHEMA", uv == S and "people" in cols and n == 1, f"uv={uv}")
    check("P3 stored_version", photo_index.stored_version(sqlite3.connect(db)) == S)

    con = photo_index.connect(db)                         # 같은 판 — 쓰지 않는다
    check("P4 같은 판 다시 열기 — 쓰기 트랜잭션 없음", not con.in_transaction and con.total_changes == 0,
          f"changes={con.total_changes}")
    con.close()

    # ---------- S settings.json ----------
    CUR = settings_store.CURRENT_SCHEMA
    SP = settings_store.settings_path("settings.json")
    newer = {
        "schema_version": CUR + 1,
        "future_top": {"x": [1, 2]},
        "recent_folders": [],
        "preferences": {"theme": "dark", "future_pref": 7, "language": "ko"},
    }
    SP.write_text(json.dumps(newer, ensure_ascii=False), encoding="utf-8")
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw._prefs["theme"] = "light"                           # 이 앱이 아는 키는 이 앱 값
    mw._save_settings_now()
    bg_write.flush()
    d = json.loads(SP.read_text(encoding="utf-8"))
    check("S1 새 판 파일 — 판을 낮추지 않음", d.get("schema_version") == CUR + 1, f"v={d.get('schema_version')}")
    check("S1 새 판의 맨 위 키가 남음", d.get("future_top") == {"x": [1, 2]})
    pr = d.get("preferences") or {}
    check("S1 새 판의 preferences 키가 남음", pr.get("future_pref") == 7)
    check("S1 아는 키는 이 앱 값", pr.get("theme") == "light", f"theme={pr.get('theme')}")

    same = {"schema_version": CUR, "zz_stale_top": 1, "recent_folders": [],
            "preferences": {"zz_stale_pref": 1, "language": "ko"}}
    SP.write_text(json.dumps(same, ensure_ascii=False), encoding="utf-8")
    mw._restore_settings()
    mw._save_settings_now()
    bg_write.flush()
    d = json.loads(SP.read_text(encoding="utf-8"))
    check("S2 같은 판 — 모르는 키를 되살리지 않음", "zz_stale_top" not in d and "zz_stale_pref" not in (d.get("preferences") or {}))
    check("S2 판 = CURRENT_SCHEMA", d.get("schema_version") == CUR)

    old = {"schema_version": CUR - 1, "recent_folders": [], "preferences": {"language": "ko"}}
    SP.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    mw._restore_settings()
    mw._save_settings_now()
    bg_write.flush()
    d = json.loads(SP.read_text(encoding="utf-8"))
    check("S3 옛 판 → CURRENT_SCHEMA 로 옮김", d.get("schema_version") == CUR)
    mw.close()
finally:
    pass

print("ALL PASS" if ok else "SOME FAIL")
sys.stdout.flush()
os._exit(0 if ok else 1)                                # §14.7.2 의 26
