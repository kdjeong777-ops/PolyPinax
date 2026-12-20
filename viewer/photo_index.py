# -*- coding: utf-8 -*-
"""사진 정보 색인 (사진 보기 SOT 4.24, 결정 D19, 261104-4).

사진 모드의 색인 — PDF 색인(`index.db`, 검색창 SOT)과 **따로 된** `photo_index.db`(사용자 데이터 폴더, SQLite FTS5).
PDF 색인의 스키마·G2(PDF 만)는 그대로 둔다.

- 행: 사진마다 경로·폴더·이름·확장자·크기·수정 시각·보이는 크기·촬영일·카메라·태그. 머리만 읽는다(`photo_io.photo_info`).
  zip 안 사진은 `zip`(zip 경로)·`member`(안 이름)를 함께 두고 경로 칸은 `<zip 경로>|<안 이름>`.
- 글(FTS): 이름·촬영일(YYYY-MM-DD)·카메라·태그 + 확정한 OCR 글(`ocr` 칸 — 사진 보기 SOT §4.36, D15).
- 다시 훑기는 **바뀐 것만**(크기·수정 시각) — 폴더에서 사라진 사진의 행은 지운다.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DB_NAME = "photo_index.db"
SCHEMA = 4                       # 2: `ocr` 칸(261104-10 P4-c) · 3: `at_ver`·`kind` 칸(자동 태그 판정 표시, 태그 SOT §5.7, 261105-6) · 4: `people` 칸(인물, 261122-15) — `PRAGMA user_version`(261211-53)


def db_path() -> Path:
    from viewer.settings_store import settings_dir
    return Path(settings_dir()) / DB_NAME


def connect(path: Path | None = None, busy_ms: int | None = None) -> sqlite3.Connection:
    """표준 연결(대기 상한·WAL — 응답성 SOT §4 ⑤). 메인 스레드는 `dbutil.BUSY_MS_UI`, 워커는 기본(`BUSY_MS_BG`).
    손상됐으면 지우고 새로 만든다 — 이 DB 는 캐시다(마스터 §8.3.1, `index.db` 와 같은 규칙)."""
    from viewer import dbutil
    p = Path(path) if path else db_path()
    try:
        return _open(p, busy_ms)
    except sqlite3.DatabaseError as e:
        if not dbutil.is_corrupt_error(e):
            raise
        for suf in ("", "-wal", "-shm", "-journal"):
            try:
                os.remove(str(p) + suf)
            except OSError:
                pass
        return _open(p, busy_ms)


def connect_read(path: Path | None = None, busy_ms: int | None = None) -> sqlite3.Connection:
    """읽기만 하는 연결 — 스키마 맞추기(`_init` 의 쓰기)를 하지 않는다. 색인 훑기가 쓰기 트랜잭션을 쥐고 있어도 기다리지 않는다(WAL).
    `connect` 는 열 때마다 meta 행을 써서, 읽기만 하는 날짜 작업·검색이 색인 훑기 뒤에 대기 상한까지 섰다(261105-10).
    파일이 없으면 `sqlite3.OperationalError`."""
    from viewer import dbutil
    p = Path(path) if path else db_path()
    return dbutil.connect(p, busy_ms=busy_ms or dbutil.BUSY_MS_BG, row_factory=False, readonly=True)


def _open(p: Path, busy_ms: int | None) -> sqlite3.Connection:
    from viewer import dbutil
    con = dbutil.connect(p, busy_ms=busy_ms or dbutil.BUSY_MS_BG, row_factory=False)
    try:
        _init(con)
    except Exception:
        con.close()                      # 실패한 연결을 놓아야 손상 파일을 지울 수 있다(Windows)
        raise
    return con


def _init(con) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS photos(
            key TEXT PRIMARY KEY, path TEXT NOT NULL, folder TEXT NOT NULL, name TEXT NOT NULL, ext TEXT,
            size INTEGER, mtime_ns INTEGER, width INTEGER, height INTEGER,
            taken TEXT, camera TEXT, tags TEXT, zip TEXT, member TEXT);
        CREATE INDEX IF NOT EXISTS photos_folder ON photos(folder);
        CREATE VIRTUAL TABLE IF NOT EXISTS photo_fts USING fts5(key UNINDEXED, body, tokenize='unicode61');
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        """)
    # 261211-53(릴리스 SOT §2.4): 판은 `PRAGMA user_version` 하나 — 옛 판(1.1.2-beta.1 이전)이 쓴 meta 'schema' 는 user_version 이 0 일 때만 읽는다.
    #   더 큰 판(새 앱이 만든 색인)이면 판을 덮어쓰지 않는다(④ — 종전에는 옛 앱이 meta 를 자기 판으로 되썼다). 열은 더하기만 하므로
    #   옛 앱도 아는 열로 읽고 쓴다. 판 올리기는 열 더하기와 **한 트랜잭션**(⑤), 캐시라 백업 대신 손상 때 다시 만든다(§4.24).
    stored = stored_version(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(photos)")}
    missing = [c for c in _COLS if c[0] not in cols]
    uv = int(con.execute("PRAGMA user_version").fetchone()[0])
    if stored > SCHEMA:
        _log_newer(stored)
    if not missing and (uv == SCHEMA or stored > SCHEMA):
        return                                       # 같으면 쓰지 않는다 — 열 때마다 쓰면 그 연결이 쓰기 잠금을 쥔 채 남는다(261105-10)
    con.execute("BEGIN IMMEDIATE")
    try:
        for name, typ in missing:
            con.execute("ALTER TABLE photos ADD COLUMN %s %s" % (name, typ))
        if stored <= SCHEMA:
            con.execute("PRAGMA user_version = %d" % SCHEMA)
        con.commit()
    except Exception:
        con.rollback()
        raise


# 더한 열(이름, 꼴) — 차례대로. 새 열은 끝에 더하고 `SCHEMA` 를 올린다.
_COLS = (
    ("ocr", "TEXT"),        # 2: 확정한 OCR 글(§4.36)
    ("at_ver", "INTEGER"),  # 3: 사진 머리 자동 태그(meta)를 만든 규칙 판 — 다르면 다시(태그 SOT §5.7)
    ("kind", "TEXT"),       # 3: 종류 판정 '판:태그'('1:영수증'·'1:') — NULL 이면 아직(태그 SOT §5.7)
    ("people", "TEXT"),     # 4: 인물 판정 '판:태그 태그'('1:인물 인물1'·'1:') — NULL 이면 아직(태그 SOT §5.7, 261122-15)
)
_NEWER_LOGGED = set()


def stored_version(con) -> int:
    """색인의 판 — `user_version`, 0 이면 옛 판이 쓴 meta 'schema'(없으면 0)."""
    uv = int(con.execute("PRAGMA user_version").fetchone()[0])
    if uv:
        return uv
    try:
        row = con.execute("SELECT v FROM meta WHERE k='schema'").fetchone()
        return int(row[0]) if row else 0
    except (sqlite3.Error, TypeError, ValueError):
        return 0


def _log_newer(stored: int) -> None:
    """새 판 색인 — error.log 에 한 번만(프로세스마다). 묻는 창은 없다(캐시라 아는 열로 계속 쓴다)."""
    if stored in _NEWER_LOGGED:
        return
    _NEWER_LOGGED.add(stored)
    try:
        from viewer import settings_store
        settings_store._log_error("[photo_index] newer schema %d > %d — kept as is" % (stored, SCHEMA))
    except Exception:
        pass


def norm_folder(folder) -> str:
    return os.path.normcase(os.path.abspath(str(folder)))


def _taken_text(taken: str) -> str:
    t = (taken or "").strip()
    if len(t) >= 10 and t[4] == ":" and t[7] == ":":
        return t[:4] + "-" + t[5:7] + "-" + t[8:10]
    return t[:10]


def _body(name, taken, camera, tag_txt, ocr) -> str:
    return " ".join(x for x in (Path(name).stem, taken, camera, tag_txt, ocr) if x)


def upsert(con, key: str, path: str, folder: str, name: str, ext: str, size: int, mtime_ns: int, info: dict,
           tags: list, zip_path: str | None = None, member: str | None = None, ocr: str = "", at_ver=None) -> None:
    """`key` 는 비교용(소문자 경로), `path` 는 원래 글자 그대로의 경로(열 때 쓴다). `ocr` 은 **확정한** 글만(§4.36).
    `at_ver` = 이 행의 머리 자동 태그를 만든 규칙 판(태그 SOT §5.7). 행을 새로 쓰면 종류 판정(`kind`)은 비운다 — 사진이 바뀌었다."""
    taken = _taken_text(info.get("taken", ""))
    camera = info.get("camera", "") or ""
    tag_txt = " ".join("#" + t for t in tags or [])
    con.execute("INSERT OR REPLACE INTO photos(key, path, folder, name, ext, size, mtime_ns, width, height, taken, camera, tags, zip, member, ocr, at_ver) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (key, path, folder, name, ext, int(size), int(mtime_ns), int(info.get("width") or 0), int(info.get("height") or 0),
                 taken, camera, tag_txt, zip_path, member, ocr or "", at_ver))
    con.execute("DELETE FROM photo_fts WHERE key=?", (key,))
    con.execute("INSERT INTO photo_fts(key, body) VALUES(?, ?)", (key, _body(name, taken, camera, tag_txt, ocr)))


def set_ocr(con, path: str, ocr: str, tags=None) -> bool:
    """OCR 을 확정한 사진 — 그 행의 `ocr`(·태그) 칸과 검색 글을 바꾼다. 행이 없으면 False(다음 색인 훑기가 넣는다, §4.36)."""
    key = os.path.normcase(os.path.abspath(str(path)))
    row = con.execute("SELECT name, taken, camera, tags FROM photos WHERE key=?", (key,)).fetchone()
    if not row:
        return False
    name, taken, camera, tag_txt = row
    if tags is not None:
        tag_txt = " ".join("#" + t for t in tags)
    con.execute("UPDATE photos SET ocr=?, tags=? WHERE key=?", (ocr or "", tag_txt, key))
    con.execute("DELETE FROM photo_fts WHERE key=?", (key,))
    con.execute("INSERT INTO photo_fts(key, body) VALUES(?, ?)", (key, _body(name, taken, camera, tag_txt, ocr)))
    return True


def set_tags(con, key: str, tags, at_ver=None, kind=None, people=None) -> bool:
    """자동 태그를 정한 뒤(태그 SOT §5.7) — 그 행의 태그 글·검색 글을 바꾸고, 주면 `at_ver`·`kind`·`people` 도. 워커에서. 행이 없으면 False."""
    row = con.execute("SELECT name, taken, camera, ocr FROM photos WHERE key=?", (key,)).fetchone()
    if not row:
        return False
    name, taken, camera, ocr = row
    tag_txt = " ".join("#" + t for t in tags or [])
    con.execute("UPDATE photos SET tags=?, at_ver=COALESCE(?, at_ver), kind=COALESCE(?, kind), people=COALESCE(?, people) WHERE key=?",
                (tag_txt, at_ver, kind, people, key))
    con.execute("DELETE FROM photo_fts WHERE key=?", (key,))
    con.execute("INSERT INTO photo_fts(key, body) VALUES(?, ?)", (key, _body(name, taken, camera, tag_txt, ocr)))
    return True


def autotag_todo(con, folder: str, ver: int) -> set:
    """폴더(하위 포함)에서 머리 자동 태그가 아직이거나 옛 판인 사진 행의 key — zip 안 사진은 빼고(파일 태그가 없다)."""
    like = folder.rstrip("\\/") + os.sep + "%"
    rows = con.execute("SELECT key FROM photos WHERE (folder=? OR folder LIKE ?) AND zip IS NULL AND (at_ver IS NULL OR at_ver<>?)",
                       (folder, like, int(ver))).fetchall()
    return {r[0] for r in rows}


def kind_todo(con, folder: str, ver: int) -> list:
    """종류 판정이 아직이거나 옛 판인 사진 — [(key, path)]. zip 안 사진·스크린샷은 뺀다(태그 SOT §5.7).
    클라우드에만 있는 사진의 이름 행(수정 시각 0)도 뺀다 — 열면 통째로 내려받는다(사진 보기 SOT §4.37, 261105-20).
    PC 로 받아지면 다음 색인 훑기가 머리를 읽어 행을 새로 쓰고(수정 시각이 생긴다) 그때 판정한다."""
    like = folder.rstrip("\\/") + os.sep + "%"
    rows = con.execute("SELECT key, path, kind, tags FROM photos WHERE (folder=? OR folder LIKE ?) AND zip IS NULL AND mtime_ns<>0 "
                       "ORDER BY taken DESC, name",
                       (folder, like)).fetchall()
    pre = "%d:" % int(ver)
    return [(k, p) for k, p, kd, tg in rows if not (kd or "").startswith(pre) and "#스크린샷" not in (tg or "") and not _is_video(p)]


def _is_video(path) -> bool:
    """261211-103(동영상 보기 SOT §4.6) P4: 동영상 행은 종류(OCR)·인물 판정을 하지 않는다 — 그림 한 장을 전제로 한 판정."""
    from viewer.video_io import is_video
    return is_video(path)


def people_todo(con, folder: str, ver: int) -> list:
    """인물 판정이 아직이거나 옛 판인 사진 — [(key, path)]. 빼는 것은 `kind_todo` 와 같다(zip 안·스크린샷·클라우드 이름 행, 261122-15).
    행을 새로 쓰면(`upsert` — 사진이 바뀜) `people` 칸이 비어 다시 판정한다."""
    like = folder.rstrip("\\/") + os.sep + "%"
    rows = con.execute("SELECT key, path, people, tags FROM photos WHERE (folder=? OR folder LIKE ?) AND zip IS NULL AND mtime_ns<>0 "
                       "ORDER BY taken DESC, name",
                       (folder, like)).fetchall()
    pre = "%d:" % int(ver)
    return [(k, p) for k, p, pp, tg in rows if not (pp or "").startswith(pre) and "#스크린샷" not in (tg or "") and not _is_video(p)]


def known(con, folder: str) -> dict:
    """폴더(하위 포함) 아래 행 — key → (크기, 수정 시각)."""
    like = folder.rstrip("\\/") + os.sep + "%"
    rows = con.execute("SELECT key, size, mtime_ns FROM photos WHERE folder=? OR folder LIKE ?", (folder, like)).fetchall()
    return {k: (s, m) for k, s, m in rows}


def relocate(con, old: str, new: str, copy: bool = False) -> bool:
    """사진을 옮기거나 복사한 뒤(사진 보기 SOT §4.41) — 그 행을 새 경로로(복사면 새 행을 하나 더). OCR 확정 글·태그 글이 그대로 남는다.
    옛 행이 없으면 False(다음 색인 훑기가 넣는다)."""
    ko = os.path.normcase(os.path.abspath(str(old)))
    kn = os.path.normcase(os.path.abspath(str(new)))
    row = con.execute("SELECT name, taken, camera, tags, ocr FROM photos WHERE key=?", (ko,)).fetchone()
    if not row or ko == kn:
        return False
    p = Path(str(new))
    folder, name, ext = norm_folder(p.parent), p.name, p.suffix.lower()
    if copy:
        con.execute("INSERT OR REPLACE INTO photos(key, path, folder, name, ext, size, mtime_ns, width, height, taken, camera, tags, zip, member, ocr) "
                    "SELECT ?, ?, ?, ?, ?, size, mtime_ns, width, height, taken, camera, tags, zip, member, ocr FROM photos WHERE key=?",
                    (kn, str(p), folder, name, ext, ko))
    else:
        con.execute("DELETE FROM photos WHERE key=?", (kn,))
        con.execute("UPDATE photos SET key=?, path=?, folder=?, name=?, ext=? WHERE key=?", (kn, str(p), folder, name, ext, ko))
        con.execute("DELETE FROM photo_fts WHERE key=?", (ko,))
    _n, taken, camera, tag_txt, ocr = row
    con.execute("DELETE FROM photo_fts WHERE key=?", (kn,))
    con.execute("INSERT INTO photo_fts(key, body) VALUES(?, ?)", (kn, _body(name, taken, camera, tag_txt, ocr)))
    return True


def relocate_many(pairs, path: Path | None = None) -> int:
    """261211-205(책갈피창·저장 SOT §4.7.14): 이름 변경·이동한 파일들의 행을 새 경로로 — 배경에서. 색인이 없으면 만들지 않는다. 옮긴 수.
    `photo_fts` 의 key 는 색인이 없어 하나씩 지우면 짝 × 행 수라, 여럿이면 행 번호를 한 번에 받아 둔다."""
    p = Path(path) if path else db_path()
    if not p.exists():
        return 0
    nk = lambda x: os.path.normcase(os.path.abspath(str(x)))          # noqa: E731
    con = connect(p)
    try:
        have = {r[0] for r in con.execute("SELECT key FROM photos")}
        todo = [(str(o), str(n)) for o, n in pairs if o and n and nk(o) in have and nk(o) != nk(n)]
        if len(todo) <= 4:
            with con:
                return sum(1 for o, n in todo if relocate(con, o, n))
        rows = {}
        for rid, k in con.execute("SELECT rowid, key FROM photo_fts"):
            rows.setdefault(k, []).append(rid)
        with con:
            for o, n in todo:
                ko, kn = nk(o), nk(n)
                q = Path(n)
                con.execute("DELETE FROM photos WHERE key=?", (kn,))
                con.execute("UPDATE photos SET key=?, path=?, folder=?, name=?, ext=? WHERE key=?",
                            (kn, n, norm_folder(q.parent), q.name, q.suffix.lower(), ko))
                r = con.execute("SELECT name, taken, camera, tags, ocr FROM photos WHERE key=?", (kn,)).fetchone()
                con.executemany("DELETE FROM photo_fts WHERE rowid=?", [(i,) for i in rows.pop(ko, []) + rows.pop(kn, [])])
                if r:
                    rows[kn] = [con.execute("INSERT INTO photo_fts(key, body) VALUES(?, ?)", (kn, _body(*r))).lastrowid]
        return len(todo)
    finally:
        con.close()


def remove(con, keys) -> None:
    for k in keys:
        con.execute("DELETE FROM photos WHERE key=?", (k,))
        con.execute("DELETE FROM photo_fts WHERE key=?", (k,))


def search(query: str, folder=None, limit: int = 500, path: Path | None = None) -> list:
    """사진 모드 검색 — 이름·촬영일·카메라·태그. 낱말마다 앞부분 일치, 연산자는 검색창 SOT §4.2. 결과: dict(key, path, name, folder, taken, camera, width, height, zip, member)."""
    # 261117-30(검색창 SOT §4.2): 띄어쓰기 AND · | OR · -NOT · 괄호 · "구절" — FTS5 식으로(낱말 앞부분 일치·앞 '#' 떼기는 그대로)
    from viewer.query import parse
    fts = parse(query).fts(xform=lambda w: w.lstrip("#"))
    if not fts:
        return []
    from viewer import dbutil
    try:
        con = connect_read(path, busy_ms=dbutil.BUSY_MS_UI)   # 메인에서 부른다 — 읽기만, 오래 기다리지 않는다(못 읽으면 빈 결과)
    except sqlite3.Error:
        return []
    try:
        sql = ("SELECT p.key, p.path, p.name, p.folder, p.taken, p.camera, p.width, p.height, p.zip, p.member "
               "FROM photo_fts f JOIN photos p ON p.key=f.key WHERE photo_fts MATCH ?")
        args = [fts]
        if folder:
            nf = norm_folder(folder)
            sql += " AND (p.folder=? OR p.folder LIKE ?)"
            args += [nf, nf.rstrip("\\/") + os.sep + "%"]
        sql += " ORDER BY p.taken DESC, p.name LIMIT ?"
        args.append(int(limit))
        try:
            rows = con.execute(sql, args).fetchall()
        except sqlite3.OperationalError:
            return []
        keys = ("key", "path", "name", "folder", "taken", "camera", "width", "height", "zip", "member")
        return [dict(zip(keys, r)) for r in rows]
    finally:
        con.close()
