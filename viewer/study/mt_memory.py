"""번역 기억 — 내부 번역(offline_mt)의 문장 단위 DB (텍스트 창 SOT §11.8, 261203-15 사용자 결정).

- 자리: 설정 폴더의 `mt_memory.db`(휴대용 판은 `Data\\`). 설정 폴더 이사·휴대용 판에 폴더째 따라간다.
- 열쇠: (방향, 후보 수, **모델 입력 문장**) → 모델 출력. 모델 입력은 이미 용어·번호·모르는 글자를 자리표시로 바꾼 글이고
  되돌리기는 번역 뒤에 그때의 단어장으로 하므로, 파일 이름·저장·줄 고침·단어장 바뀜과 엮이지 않는다.
- 무효화: `meta.model` 이 `model_id()` 와 다르면 열 때 통째로 비운다(모델 묶음 해시·`MEMORY_RULES`·디코딩 설정).
- 상한: `MEMORY_MAX_BYTES`(200MB) — 넘으면 오래 안 쓴 것(`used` — 마지막으로 쓴 날)부터 지워 `MEMORY_TRIM_RATIO` 로.
- ★ 배경 스레드 전용(응답성 SOT §4 ⑤) — 스레드마다 자기 연결(WAL·busy_timeout). 메인 스레드에서 부르면 아무것도 하지 않는다.
- 실패하면 그 호출만 기억 없이(번역은 계속) — 손상이면 파일을 지우고 한 번 새로, 잠김이면 `RETRY_S` 뒤 다시(261203-18).
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

MEMORY_NAME = "mt_memory.db"
MEMORY_MAX_BYTES = 200 * 1024 * 1024     # 사용자 결정 261203-15 '200MB'
MEMORY_TRIM_RATIO = 0.8                   # 넘으면 이만큼까지 줄인다(다시 넘기까지 여유)
MEMORY_RULES = 1                          # 같은 모델이라도 출력이 달라지게 엔진을 고치면 올린다 → 옛 기억을 버린다
CHECK_EVERY = 400                         # 이만큼 쓸 때마다 크기를 본다
BUSY_MS = 3000                            # 번역 일꾼이 기다릴 상한 — 못 얻으면 기억 없이
_CHUNK = 400                              # IN (...) 한 번에 묻는 개수(SQLite 변수 상한 아래)
RETRY_S = 10.0                            # 잠겨서 못 열었으면 이만큼 뒤 다시(그 사이 호출은 기억 없이 — 매번 3초 기다리지 않게)
_SIDECARS = ("", "-wal", "-shm", "-journal")


def _is_corrupt(e: BaseException) -> bool:
    from viewer import dbutil
    return isinstance(e, sqlite3.DatabaseError) and dbutil.is_corrupt_error(e)


def _is_busy(e: BaseException) -> bool:
    """잠김·바쁨 — 일시적이라 고장으로 두지 않는다(dbutil '손상만 재생성' 규칙)."""
    msg = str(e).lower()
    return isinstance(e, sqlite3.OperationalError) and ("locked" in msg or "busy" in msg)


def model_id() -> str:
    """기억이 맞는 조건 — 모델 묶음 해시 + 규칙 판 + 출력에 닿는 디코딩 설정."""
    from viewer.study import offline_mt as mt
    return "%s:%d:b%d:d%d:s%d" % (mt.MT_SHA256, MEMORY_RULES, mt.BEAM, mt.MAX_DECODE, mt.MAX_SRC_TOKENS)


def default_path() -> Path:
    from viewer.settings_store import settings_dir
    return Path(settings_dir()) / MEMORY_NAME


def _on_main_thread() -> bool:
    try:
        from PyQt6.QtCore import QCoreApplication, QThread
        app = QCoreApplication.instance()
        return app is not None and QThread.currentThread() is app.thread()
    except Exception:
        return False


def _today() -> int:
    return int(time.time() // 86400)


class MtMemory:
    def __init__(self, path=None, max_bytes: int | None = None, mid: str | None = None):
        self._path = Path(path) if path is not None else None
        self.max_bytes = int(max_bytes if max_bytes is not None else MEMORY_MAX_BYTES)
        self._mid = mid
        self._local = threading.local()
        self._lock = threading.Lock()
        self._open_lock = threading.Lock()   # 여는 일(새 파일 VACUUM·손상 파일 지우기)은 한 스레드씩
        self._written = 0
        self._retry_at = 0.0
        self.broken = False

    @property
    def path(self) -> Path:
        if self._path is None:
            self._path = default_path()
        return self._path

    # ── 연결 ──
    def _conn(self):
        """이 스레드의 연결 — 메인 스레드·고장·잠김 뒤 기다리는 중이면 None.

        261203-18(텍스트 창 SOT §11.8 '실패'): 종전에는 어떤 예외든 `broken` 이 되어 그 실행 내내 기억 없이 번역했다
        (잠깐 잠김·새 파일 VACUUM 경합만으로도). 손상은 지우고 한 번 새로, 잠김은 `RETRY_S` 뒤 다시, 그 밖만 고장."""
        if self.broken or _on_main_thread():
            return None
        c = getattr(self._local, "conn", None)
        if c is not None:
            return c
        if time.monotonic() < self._retry_at:
            return None
        with self._open_lock:
            try:
                c = self._open()
            except Exception as e:
                if not _is_corrupt(e):
                    return self._failed(e)
                if not self._remove_files():          # 다른 스레드가 쥐고 있으면(Windows) 못 지운다
                    self.broken = True
                    return None
                try:
                    c = self._open()
                except Exception as e2:
                    return self._failed(e2)
        self._local.conn = c
        return c

    def _open(self):
        from viewer import dbutil
        c = dbutil.connect(self.path, BUSY_MS, row_factory=False)   # WAL·busy_timeout(응답성 SOT §4 ⑤)
        try:
            if c.execute("PRAGMA auto_vacuum").fetchone()[0] != 2:
                # WAL 이 먼저 켜져 auto_vacuum 은 VACUUM 을 거쳐야 먹는다 — 새 파일(빈 DB)에서 한 번뿐(_open_lock 안)
                c.execute("PRAGMA auto_vacuum = INCREMENTAL")
                c.execute("VACUUM")
            c.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS mt(pair TEXT, nbest INTEGER, src TEXT, out TEXT, used INTEGER,"
                      " PRIMARY KEY(pair, nbest, src)) WITHOUT ROWID")
            c.execute("CREATE INDEX IF NOT EXISTS mt_used ON mt(used)")
            mid = self._mid or model_id()
            row = c.execute("SELECT v FROM meta WHERE k='model'").fetchone()
            if row is None or row[0] != mid:
                with c:
                    c.execute("DELETE FROM mt")                       # 모델·규칙이 바뀌었다 — 옛 기억은 버린다
                    c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('model', ?)", (mid,))
                try:
                    c.execute("PRAGMA incremental_vacuum")
                except sqlite3.Error:
                    pass
            c.commit()
        except BaseException:
            try:
                c.close()                     # 놓아야 손상 파일을 지울 수 있다(Windows)
            except Exception:
                pass
            raise
        return c

    def _failed(self, e: BaseException):
        if _is_busy(e):
            self._retry_at = time.monotonic() + RETRY_S
        else:
            self.broken = True
        return None

    def _remove_files(self) -> bool:
        """db·-wal·-shm·-journal 을 지운다 — 다 없어졌으면 True."""
        ok = True
        for suf in _SIDECARS:
            p = str(self.path) + suf
            try:
                os.remove(p)
            except FileNotFoundError:
                pass
            except OSError:
                ok = False
        return ok

    def _on_error(self, e: BaseException) -> None:
        """쓰는 중 실패 — 손상이면 이 연결을 놓고 파일을 지운다(다음 호출이 새로 연다). 잠김 등은 그 호출만 건너뜀."""
        if not _is_corrupt(e):
            return
        self.close()
        with self._open_lock:
            if not self._remove_files():
                self.broken = True

    def close(self) -> None:
        """이 스레드의 연결을 닫는다(일꾼이 끝날 때)."""
        c = getattr(self._local, "conn", None)
        self._local.conn = None
        if c is not None:
            try:
                c.close()
            except Exception:
                pass

    # ── 찾기·쓰기 ──
    def get_many(self, pair: str, nbest: int, srcs) -> dict:
        """있는 것만 {원문: 출력}. 쓴 날(`used`)을 오늘로."""
        c = self._conn()
        srcs = list(dict.fromkeys(srcs))
        if c is None or not srcs:
            return {}
        out: dict = {}
        today = _today()
        try:
            for k in range(0, len(srcs), _CHUNK):
                part = srcs[k:k + _CHUNK]
                q = "SELECT src, out, used FROM mt WHERE pair=? AND nbest=? AND src IN (%s)" % ",".join("?" * len(part))
                stale = []
                for src, o, used in c.execute(q, (pair, int(nbest), *part)):
                    v = json.loads(o)
                    out[src] = tuple(v) if int(nbest) > 1 else v
                    if used != today:
                        stale.append(src)
                if stale:
                    with c:
                        c.executemany("UPDATE mt SET used=? WHERE pair=? AND nbest=? AND src=?",
                                      [(today, pair, int(nbest), s) for s in stale])
        except Exception as e:
            self._on_error(e)
            return out
        return out

    def put_many(self, pair: str, nbest: int, items) -> None:
        """[(원문, 출력)] 을 한 트랜잭션에."""
        c = self._conn()
        items = [(s, o) for s, o in items if s]
        if c is None or not items:
            return
        today = _today()
        try:
            with c:
                c.executemany("INSERT OR REPLACE INTO mt(pair, nbest, src, out, used) VALUES(?,?,?,?,?)",
                              [(pair, int(nbest), s, json.dumps(list(o) if int(nbest) > 1 else o, ensure_ascii=False),
                                today) for s, o in items])
        except Exception as e:
            self._on_error(e)
            return
        with self._lock:
            self._written += len(items)
            due = self._written >= CHECK_EVERY
            if due:
                self._written = 0
        if due:
            self.trim()

    # ── 크기·상한·지우기 ──
    def size_bytes(self) -> int:
        """쓰는 쪽만(빈 쪽 뺌) — 연결이 없으면 파일 크기."""
        c = self._conn()
        if c is None:
            try:
                return self.path.stat().st_size
            except OSError:
                return 0
        try:
            pc = c.execute("PRAGMA page_count").fetchone()[0]
            fl = c.execute("PRAGMA freelist_count").fetchone()[0]
            ps = c.execute("PRAGMA page_size").fetchone()[0]
            return int((pc - fl) * ps)
        except Exception:
            return 0

    def count(self) -> int:
        c = self._conn()
        if c is None:
            return 0
        try:
            return int(c.execute("SELECT COUNT(*) FROM mt").fetchone()[0])
        except Exception:
            return 0

    def trim(self) -> int:
        """상한을 넘었으면 오래 안 쓴 것부터 지워 `MEMORY_TRIM_RATIO` 까지 — 지운 줄 수."""
        c = self._conn()
        if c is None:
            return 0
        removed = 0
        try:
            size = self.size_bytes()
            if size <= self.max_bytes:
                return 0
            target = int(self.max_bytes * MEMORY_TRIM_RATIO)
            n = self.count()
            if n <= 0:
                return 0
            per_row = max(1.0, size / n)
            drop = min(n, int((size - target) / per_row) + 1)
            while drop > 0:
                with c:                                   # WITHOUT ROWID 표 — 열쇠 셋으로 고른다
                    cur = c.execute("DELETE FROM mt WHERE (pair, nbest, src) IN "
                                    "(SELECT pair, nbest, src FROM mt ORDER BY used, src LIMIT ?)", (drop,))
                    removed += max(0, cur.rowcount)
                if self.size_bytes() <= target or self.count() == 0:
                    break
                drop = max(1, int(self.count() * 0.1))
            try:
                c.execute("PRAGMA incremental_vacuum")
            except sqlite3.Error:
                pass
        except Exception as e:
            self._on_error(e)
            return removed
        return removed

    def clear(self) -> bool:
        """모두 지운다(환경설정 [번역 기억 지우기]) — 비웠으면 True.

        보통은 파일은 두고 내용만(일꾼이 열어 둔 채여도 된다). 261203-18: 연결을 못 열면(손상·고장) 파일째 지운다 —
        종전에는 아무것도 안 하고 창에 '지웠습니다' 가 떴다. 비운 뒤에는 고장 표식도 풀어 다음 번역부터 다시 남긴다."""
        if _on_main_thread():
            return False
        self.broken = False
        self._retry_at = 0.0
        c = self._conn()
        if c is not None:
            try:
                with c:
                    c.execute("DELETE FROM mt")
                c.execute("PRAGMA incremental_vacuum")
                try:
                    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.Error:
                    pass
                return True
            except Exception as e:
                if not _is_corrupt(e):
                    return False
                self.close()
        with self._open_lock:
            ok = self._remove_files()
        if ok:
            self.broken = False
            self._retry_at = 0.0
        return ok


_default: MtMemory | None = None
_default_lock = threading.Lock()


def default() -> MtMemory:
    """앱 하나에 하나(스레드마다 연결은 따로)."""
    global _default
    with _default_lock:
        if _default is None:
            _default = MtMemory()
        return _default
