# -*- coding: utf-8 -*-
"""260906-9: SQLite 연결의 **단일 표준** (응답성 SOT §4 ⑤ '어느 DB든').

배경(감사 260906-9): `index.db` 만 WAL 로 바꿔 두고 `dict.db`(21MB)·`study.db`(61MB)·
`user_study.db` 는 **SQLite 기본인 롤백 저널 모드 그대로**였다. 그 모드는 쓰는 쪽이 읽는
쪽을 막고, 파이썬 `sqlite3` 의 기본 대기 상한 **5.0초는 Windows 가 창을 '응답 없음' 으로
칠하는 시간과 같다**. 즉 `index.db` 에서 네 번 겪은 것과 **똑같은 사고**가 단어장·OCR
쪽에 그대로 남아 있었다(단어장 만들기 워커가 study.db 를 적는 동안 UI 가 읽으면 정지).

규칙 (응답성 SOT §4 ⑤)
  - **연결은 이 모듈로만 연다.** `sqlite3.connect` 를 직접 부르지 않는다.
  - **WAL** — 읽는 쪽이 쓰는 쪽을 기다리지 않는다. 저널 모드는 DB 파일에 새겨져 유지되고,
    못 바꾸는 위치(네트워크 드라이브 등)에서는 조용히 종전 모드로 남는다(동작 동일).
  - **대기 상한은 부르는 쪽이 정한다.** UI 스레드는 `BUSY_MS_UI`, 워커는 `BUSY_MS_BG`.
  - **손상만 재생성한다.** `OperationalError`("database is locked")도 `DatabaseError` 의
    하위라, 문구를 보지 않고 지우면 **잠깐 잠긴 것만으로 색인·사전을 통째로 잃는다**.
  - **끝내기 직전 WAL 을 비운다**(261122-3) — 앱은 `os._exit` 로 끝나 연결을 닫지 않는다. 이 프로세스가 쓰기로 연
    DB 마다 `checkpoint_all()`(main.py)이 새 연결로 `wal_checkpoint(TRUNCATE)` — 묵은 -wal 이 남아 다음 실행·다른
    프로세스에 얹히지 않게(명함 DB 손상 261123).
"""
from __future__ import annotations

import contextlib
import os
import sqlite3
import threading
import time
from pathlib import Path

__all__ = ["BUSY_MS_UI", "BUSY_MS_BG", "connect", "tune", "write_tx", "copy_db", "is_corrupt_error", "checkpoint_all"]

_WAL_PATHS: set = set()          # 이 프로세스가 쓰기로 연 DB 경로(끝낼 때 비울 것)
_WAL_LOCK = threading.Lock()
EXIT_BUDGET_S = 3.0              # 끝낼 때 비우기 전체 시간 상한(창은 이미 닫힌 뒤 — 프로세스가 늦게 끝나는 것만)
EXIT_BUSY_MS = 500               # DB 하나당 잠금 대기 상한


def register_wal(path) -> None:
    """`connect` 밖에서 WAL 로 쓰는 DB(ATTACH 한 것 — user_dict.db·보류 study 등)도 끝낼 때 비우게 적어 둔다."""
    try:
        with _WAL_LOCK:
            _WAL_PATHS.add(os.path.abspath(str(path)))
    except Exception:
        pass


def checkpoint_all(budget_s: float = EXIT_BUDGET_S, busy_ms: int = EXIT_BUSY_MS) -> int:
    """끝내기 직전(메인, 창이 닫힌 뒤) — 이 프로세스가 쓰기로 연 DB 마다 새 연결로 `wal_checkpoint(TRUNCATE)`.
    다른 연결이 읽는 중이면 그 DB 는 대기 상한 뒤 건너뛴다. 반환 = 비운 DB 수."""
    t0 = time.monotonic()
    with _WAL_LOCK:
        paths = sorted(_WAL_PATHS)
    n = 0
    for p in paths:
        if time.monotonic() - t0 > budget_s:
            break
        if not os.path.exists(p + "-wal"):
            continue
        try:
            c = sqlite3.connect(p, timeout=busy_ms / 1000.0)
            try:
                c.execute("PRAGMA busy_timeout = %d" % int(busy_ms))
                r = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if r is not None and r[0] == 0:
                    n += 1
            finally:
                c.close()
        except Exception:
            continue
    return n

BUSY_MS_UI = 200        # UI 스레드: 잠깐이라도 기다리지 않는다(못 읽으면 '모름')
BUSY_MS_BG = 30000      # 워커: 얼마든 기다려도 좋다(사용자를 막지 않는다)


def tune(conn: sqlite3.Connection, busy_ms: int = BUSY_MS_BG) -> None:
    """연결 하나에 거는 잠금 규칙 — WAL + 대기 상한 + 커밋 비용 완화.

    각 PRAGMA 는 **따로** 감싼다. 하나가 안 먹는 환경(네트워크 드라이브 등)에서
    나머지까지 건너뛰지 않게."""
    try:
        conn.execute(f"PRAGMA busy_timeout = {int(busy_ms)}")
    except Exception:
        pass
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except Exception:
        pass                      # 못 바꿔도 동작에는 지장 없다(느려질 뿐)
    try:
        # 이 DB 들은 모두 **다시 만들 수 있는 자료**다 — 매 커밋 fsync 는 과하다.
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA wal_autocheckpoint = 512")
    except Exception:
        pass


class Con(sqlite3.Connection):
    """쓰기가 실패하면 그 쓰기가 연 거래를 닫는 연결(261211-235, 응답성 SOT §4 ⑤ '읽고 쓰는 일').

    파이썬은 INSERT·UPDATE·DELETE 앞에 `BEGIN` 을 스스로 넣는데, 잠겨서 실패해도 그 거래는 열린 채 남는다 — 오래 사는 창의 연결이면
    그 뒤의 조회가 처음 본 내용에 묶여 다른 연결이 바꾼 것을 보지 못하고, 쓰기는 계속 'database is locked' 로 실패한다.
    이미 열려 있던 거래는 건드리지 않는다(부르는 쪽이 정한다)."""

    def _run(self, fn, *a):
        was = self.in_transaction
        try:
            return fn(*a)
        except sqlite3.Error:
            if not was and self.in_transaction:
                self.rollback()
            raise

    def execute(self, *a):
        return self._run(super().execute, *a)

    def executemany(self, *a):
        return self._run(super().executemany, *a)


def connect(db_path, busy_ms: int = BUSY_MS_BG,
            row_factory: bool = True,
            readonly: bool = False, factory=sqlite3.Connection) -> sqlite3.Connection:
    """표준 연결 — 부모 폴더 생성 + `timeout` + `tune()`.

    `busy_ms` 는 `sqlite3.connect(timeout=)` 와 `PRAGMA busy_timeout` 양쪽에 건다
    (앞의 것은 파이썬 쪽 대기, 뒤의 것은 SQLite 쪽 대기 — 둘 다 맞춰야 한다).

    260908-9(감사): `readonly=True` 는 **읽기만 하려는 곳**을 위한 것이다
    (예: 태그 워커가 `dict.db` 의 대역 맵을 훑을 때). 종전에는 그런 곳이
    `sqlite3.connect(... mode=ro ...)` 를 직접 불러 **대기 상한이 기본 5초**였다 —
    응답성 SOT §4 ⑤ 가 '어느 DB든' 이라고 못박은 바로 그 구멍이다.
    읽기 전용에서는 저널 모드를 바꿀 수 없으므로 대기 상한만 건다.
    """
    p = Path(db_path)
    if readonly:
        conn = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True,
                               timeout=int(busy_ms) / 1000.0)
        if row_factory:
            conn.row_factory = sqlite3.Row
        try:
            conn.execute(f"PRAGMA busy_timeout = {int(busy_ms)}")
        except Exception:
            pass
        return conn
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    conn = sqlite3.connect(p, timeout=int(busy_ms) / 1000.0, factory=factory)
    if row_factory:
        conn.row_factory = sqlite3.Row
    tune(conn, busy_ms)
    try:
        with _WAL_LOCK:
            _WAL_PATHS.add(os.path.abspath(str(p)))   # 끝낼 때 WAL 비울 것(checkpoint_all) — resolve 는 디스크를 봐서 쓰지 않음
    except Exception:
        pass
    return conn


@contextlib.contextmanager
def write_tx(con: sqlite3.Connection):
    """읽고 나서 쓰는 일을 **쓰기 잠금을 먼저 잡고**(`BEGIN IMMEDIATE`) 한 거래로 — 끝나면 커밋, 예외면 모두 되돌림(261211-234, 응답성 SOT §4 ⑤).

    읽기로 거래를 연 뒤 쓰면, 그 사이 다른 연결이 커밋했을 때 SQLite 는 대기 상한과 상관없이 **곧바로** `SQLITE_BUSY_SNAPSHOT`
    ("database is locked")을 낸다 — 잠금을 처음에 잡으면 대기 상한만큼 기다린다. 이미 열린 거래 안이면 그 거래에 얹는다(커밋은 바깥이)."""
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.rollback()
        raise
    con.commit()


def copy_db(src, dst) -> None:
    """SQLite 온라인 백업 src → dst(자기 연결 — 배경 스레드에서 부른다). 열린 dst 도 바꿔치지 않고 내용을 덮는다.

    파이썬의 `backup` 은 dst 가 잠겨 있으면 **끝없이** 다시 하므로, 대기 상한이 지나면 'database is locked' 로 그만둔다(261211-234)."""
    end = time.monotonic() + BUSY_MS_BG / 1000.0

    # 5·6 = SQLITE_BUSY·SQLITE_LOCKED — 이름은 파이썬 3.11 부터 있다(261211-247)
    def step(rc, _left, _total):
        if rc in (5, 6) and time.monotonic() > end:
            raise sqlite3.OperationalError("database is locked")
    a = connect(str(src), BUSY_MS_BG, row_factory=False)
    b = connect(str(dst), BUSY_MS_BG, row_factory=False)
    try:
        a.backup(b, progress=step)
    finally:
        b.close()
        a.close()


def is_corrupt_error(e: Exception) -> bool:
    """'손상' 인가 — 잠금·권한 등 일시적 실패와 구분한다(§4 ⑤ 마지막 규칙)."""
    msg = str(e).lower()
    # 261009-14: 데이터 쪽이 깨지면 'malformed' 대신 글자 복원 실패로도 드러난다(색인·사전은 UTF-8 만 쓴다)
    return ("malformed" in msg or "not a database" in msg
            or "file is encrypted" in msg or "corrupt" in msg
            or "could not decode to utf-8" in msg
            or _bare_constraint(msg))


def _bare_constraint(msg: str) -> bool:
    """261031-5(응답성 SOT §4 ⑤, 사용자 결정 '오류 문구 추가'): 꾸밈 없는 `constraint failed` — b-tree 가 깨진 색인에 쓰면
    SQLite 가 이 문구만 낸다(사용자 실제 index.db, `btreeInitPage() returns error code 11` — 색인 쓰기가 첫 새 파일에서 말없이
    멈췄다). 진짜 제약 위반은 종류와 자리를 붙인다(`UNIQUE constraint failed: files.path`·`NOT NULL constraint failed: …`) — 그것은
    손상이 아니다(손상으로 보면 멀쩡한 색인을 지운다)."""
    m = msg.strip().rstrip(".")
    if not m.endswith("constraint failed"):
        return False
    head = m[: -len("constraint failed")].rstrip()
    return head == "" or head.endswith(":")          # 'constraint failed' 또는 '<예외 이름>: constraint failed'
