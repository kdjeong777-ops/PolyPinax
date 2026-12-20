# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 사람이 정한 묶음의 상태 '정리함'·'적용 제외' (사진 보기 SOT §4.49.6, 261211-221).

지문 캐시(`photo_similar.db`)와 다른 파일이다: 캐시는 손상되면 지우지만 이것은 사용자의 결정이라 지우지 않고 옆으로 옮겨 둔다.

- 사진은 **그림의 지문**으로 알아본다(`key_of`) — 파일 이름·폴더를 적지 않는다. 이름·폴더를 바꾸거나 사진 정보만 고쳐도 남고,
  그림을 고치면(자르기·돌리기) 다른 사진이다.
- 줄 = 사진 지문 → (상태, 묶음 번호, 장수). 닮은 묶음의 사진이 **모두 같은 묶음 번호**이고 같은 그림이 적어 둔 장수보다 많지 않을 때만
  정한 묶음이다 — 새로 닮은 사진이나 사본이 하나라도 들어오면 다시 '미처리' 로 나온다.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import time
from collections import Counter
from pathlib import Path

DB_NAME = "photo_similar_marks.db"
SCHEMA = 1
DONE, SKIP = 1, 2                 # 정리함 · 적용 제외
OK, RESET, OFF = 0, 1, 2          # 읽은 결과 — 정상 · 손상이라 새로 시작(옛 파일은 .bad) · 쓸 수 없음(더 새 판·권한)


_newer_logged: set = set()


def _log_newer(v: int) -> None:
    """더 새 판의 자료 — error.log 에 한 번만(프로세스마다, 릴리스 SOT §2.4 ③)."""
    if v not in _newer_logged:
        _newer_logged.add(v)
        from viewer import settings_store
        settings_store._log_error("[photo_similar_marks] newer schema %d > %d — not read, not overwritten" % (v, SCHEMA))


def key_of(hsh: bytes, tile: bytes) -> bytes:
    """지문 → 사진 열쇠. 지문 규칙(`photo_similar.FP_VER`)을 바꾸면 열쇠도 바뀐다 — 옛 결정은 `carry` 로 옮긴다."""
    return hashlib.blake2b(hsh + tile, digest_size=12).digest()


def db_path() -> Path:
    from viewer.settings_store import settings_dir
    return settings_dir() / DB_NAME


def connect(path=None) -> tuple:
    """(연결 또는 None, OK·RESET·OFF). 손상이면 `.bad` 로 옮기고 새로 시작한다."""
    from viewer import dbutil
    p = Path(path) if path else db_path()
    state = OK
    for again in (False, True):
        con = None
        try:
            con = dbutil.connect(p, busy_ms=dbutil.BUSY_MS_BG, row_factory=False)
            con.execute("PRAGMA synchronous = FULL")                # 다시 만들 수 없는 자료
            v = int(con.execute("PRAGMA user_version").fetchone()[0])
            if v > SCHEMA:
                con.close()
                _log_newer(v)
                return None, OFF
            if v < SCHEMA:
                con.execute("CREATE TABLE IF NOT EXISTS mark(key BLOB PRIMARY KEY, state INTEGER NOT NULL, gid INTEGER NOT NULL, "
                            "n INTEGER NOT NULL, at REAL NOT NULL) WITHOUT ROWID")
                con.execute("PRAGMA user_version = %d" % SCHEMA)
                con.commit()
            con.execute("SELECT key, state, gid, n FROM mark LIMIT 1").fetchone()
            return con, state
        except (sqlite3.Error, OSError) as e:
            if con is not None:
                con.close()
            if again or not dbutil.is_corrupt_error(e):
                return None, OFF
            try:
                os.replace(str(p), str(p) + ".bad")
            except OSError:
                return None, OFF
            for suf in ("-wal", "-shm", "-journal"):
                try:
                    os.remove(str(p) + suf)
                except OSError:
                    pass
            state = RESET
    return None, OFF


def load() -> tuple:
    """({열쇠: (상태, 묶음 번호, 장수)}, OK·RESET·OFF) — 배경에서."""
    if not db_path().exists():
        return {}, OK
    con, state = connect()
    if con is None:
        return {}, state
    try:
        return {bytes(k): (s, g, n) for k, s, g, n in con.execute("SELECT key, state, gid, n FROM mark")}, state
    except sqlite3.Error:
        return {}, OFF
    finally:
        con.close()


def save(rows: dict, drop=()) -> None:
    """`rows` = {열쇠: (상태, 묶음 번호, 장수)} 를 적고 `drop` 열쇠를 지운다 — 배경에서. 못 적으면 예외."""
    con, _state = connect()
    if con is None:
        raise OSError(DB_NAME)
    try:
        now = time.time()
        con.executemany("DELETE FROM mark WHERE key=?", [(k,) for k in drop])
        con.executemany("INSERT OR REPLACE INTO mark VALUES(?,?,?,?,?)", [(k, s, g, n, now) for k, (s, g, n) in rows.items()])
        con.commit()
    finally:
        con.close()


_last_gid = 0


def rows_for(state: int, keys) -> dict:
    """한 묶음(사진 열쇠들, 같은 그림이면 여러 번)을 `state` 로 적을 줄들."""
    global _last_gid
    _last_gid = max(_last_gid + 1, time.time_ns())
    return {k: (state, _last_gid, n) for k, n in Counter(keys).items()}


def carry(marks, olds) -> dict:
    """지문 규칙이 바뀐 사진의 정한 상태를 새 열쇠로 — 더 적을 줄들(261211-226). `olds` = {새 열쇠: 옛 열쇠들}.
    옛 지문으로는 서로 달랐던 똑같은 그림이 한 열쇠로 모이면 장수를 더한다. 옛 줄은 남긴다(다른 폴더·클라우드에만 있는 사본이 아직 쓴다)."""
    out = {}
    for new, ks in olds.items():
        ms = [marks[k] for k in ks if k in marks]
        if ms and new not in marks:
            s, g, _n = max(ms, key=lambda m: m[1])
            out[new] = (s, g, sum(m[2] for m in ms if m[1] == g))
    return out


def settled(marks, keys) -> bool:
    """사진들(같은 그림이면 여러 번)이 통째로 이미 정한 한 묶음의 것인가 — 하나라도 안 정했거나 다른 묶음이거나 적어 둔 장수보다 많으면 아니다."""
    c = Counter(keys)
    ms = [marks.get(k) for k in c]
    return bool(ms) and all(ms) and len({m[1] for m in ms}) == 1 and all(n <= m[2] for n, m in zip(c.values(), ms))


def split(items, groups, marks) -> tuple:
    """지금 있는 닮은 묶음 → (미처리, 정리함, 적용 제외). 정한 묶음은 닮은 정도와 상관없이 적어 둔 번호로 모은다(1장이어도)."""
    if not marks:
        return list(groups), [], []
    todo, used = [], set()
    for g in groups:
        if not settled(marks, [items[i].key for i in g]):
            todo.append(g)
            used.update(g)
    by: dict = {}
    for i, it in enumerate(items):
        m = marks.get(it.key) if not it.gone and i not in used else None
        if m is not None:
            by.setdefault((m[0], m[1]), []).append(i)
    newest = sorted(by.items(), key=lambda x: -x[0][1])
    return todo, [g for (s, _), g in newest if s == DONE], [g for (s, _), g in newest if s == SKIP]
