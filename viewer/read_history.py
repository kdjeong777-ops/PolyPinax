# -*- coding: utf-8 -*-
"""열람 이력 — 본 위치·세션 기록의 저장(열람 이력 SOT, 261205-54).

| 무엇 | 어디 |
| --- | --- |
| 중앙 DB `history.db`(설정 폴더) — `files`(본 위치·지문)·`sessions`(세션 행) | `CentralStore` |
| 앱 밖에서 옮긴 파일 찾기 — 내용 지문 | `fingerprint` · `CentralStore.find_by_fp` |
| 외장 드라이브의 암호화 기록 `<루트>\\.PolyPinax\\history-<이름 열쇠>.phx` | `drive_*` · `DriveLocked` |
| 이 컴퓨터가 기억하는 이력 암호·복구 키(DPAPI) | `keyring_get` · `keyring_set` |
| 배경 줄 하나(DB·파일·scrypt 는 모두 여기서) | `HistoryQueue` |

Qt 없는 부분(위 함수·클래스)은 배경 스레드에서 불러도 된다. 메인은 `HistoryQueue.submit` 만 부른다.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import queue
import secrets
import threading
import time
import uuid
from pathlib import Path

IDLE_S = 300                 # 입력이 이만큼 없으면 본 시간을 세지 않는다
TICK_MS = 5000               # 본 시간을 재는 간격
MIN_SESSION_S = 10           # 본 시간이 이보다 짧고 꾸민 쪽이 없으면 행을 남기지 않는다
MIN_RATE_S = 60              # 본 시간이 이보다 짧으면 시간당 쪽은 '—'
SAVE_EVERY_S = 60            # 열린 동안 본 위치·진행 중 행을 갈아 쓰는 간격
MAX_SESSIONS_PER_FILE = 500  # 파일마다 행 상한(넘으면 오래된 것부터)
MAX_FILES = 20000            # 중앙 DB files(본 위치·지문) 행 상한 — 넘으면 가장 오래 안 본 파일 행부터(세션 행은 남김), 261205-63
FP_CHUNK = 65536             # 지문 — 앞·뒤에서 읽는 바이트
SCRYPT_N = 2 ** 17           # 이력 암호 → 열쇠(scrypt, r 8, p 1) — 261205-63(J1), 종전 2^14. 머리에 감쌀 때의 n 을 적는다
SCRYPT_N_OLD = 2 ** 14       # 머리에 n 이 없는 옛 파일
SCRYPT_N_MAX = 2 ** 18       # 머리의 n 상한(만든 파일로 메모리를 크게 쓰게 하지 못하게)
MIN_PW_LEN = 8               # 이력 암호 최소 길이 — 261205-63(J1), 종전 4
EXIT_FLUSH_S = 2.0           # 끝낼 때 배경 줄을 비우는 시간 상한

DRIVE_DIR = ".PolyPinax"
DRIVE_EXT = ".phx"
_MAGIC = b"PPXH1\n"
DRIVE_V = 1                  # 외장 이력 파일 머리의 판 — 이보다 큰 파일은 새 판 것: 읽거나 쓰지 않는다(§5.2 '방식', 점검 261205-86 U4)
DB_VERSION = 1               # history.db `PRAGMA user_version` — 이보다 크면 새 판 DB: 열지 않는다(같은 규칙)
EXTRA_DRIVE_ROOTS: list = []  # 검사용 — 이 폴더 아래 파일은 그 폴더를 루트로 한 외장 드라이브로 본다


# ---- 사람·컴퓨터 -----------------------------------------------------------------------------

def login_id() -> str:
    """윈도우 로그인 ID — `도메인\\` 앞부분은 뗀다."""
    v = os.environ.get("USERNAME") or ""
    if not v:
        try:
            import getpass
            v = getpass.getuser()
        except Exception:
            v = ""
    return v.split("\\")[-1].strip()


def user_name(pref_name: str = "") -> str:
    """이력 이름(§6) — 설정 값, 비면 로그인 ID."""
    return (str(pref_name or "").strip() or login_id() or "user")


def host_name() -> str:
    return (os.environ.get("COMPUTERNAME") or "").strip()


def name_key(name: str) -> str:
    return hashlib.sha256(str(name).strip().lower().encode("utf-8")).hexdigest()[:16]


def new_uid() -> str:
    return uuid.uuid4().hex


# ---- 지문 ------------------------------------------------------------------------------------

def fingerprint(path) -> str:
    """`크기:sha1(앞 FP_CHUNK + 뒤 FP_CHUNK)` — 못 읽으면 ''."""
    try:
        size = os.path.getsize(path)
        h = hashlib.sha1()
        with open(path, "rb") as f:
            h.update(f.read(FP_CHUNK))
            if size > FP_CHUNK:
                f.seek(max(FP_CHUNK, size - FP_CHUNK))
                h.update(f.read(FP_CHUNK))
        return "%d:%s" % (size, h.hexdigest())
    except Exception:
        return ""


def norm(p) -> str:
    from viewer.pathutil import norm_key
    return norm_key(str(p))


# ---- 중앙 DB ---------------------------------------------------------------------------------

def central_path() -> Path:
    from viewer.settings_store import settings_dir
    return settings_dir() / "history.db"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
    key TEXT PRIMARY KEY, path TEXT, fp TEXT, pages INTEGER,
    last_page INTEGER, last_at REAL, last_user TEXT);
CREATE INDEX IF NOT EXISTS files_fp ON files(fp);
CREATE TABLE IF NOT EXISTS sessions(
    uid TEXT PRIMARY KEY, key TEXT, user TEXT, host TEXT, opened REAL, closed REAL,
    start_page INTEGER, end_page INTEGER, pages_seen INTEGER, active_s REAL, deco_pages INTEGER);
CREATE INDEX IF NOT EXISTS sessions_key ON sessions(key);
"""

_SESS_COLS = ("uid", "key", "user", "host", "opened", "closed", "start_page", "end_page",
              "pages_seen", "active_s", "deco_pages")


class HistoryNewer(Exception):
    """새 판 PolyPinax 가 만든 열람 이력(외장 파일 머리 `v` > `DRIVE_V`, history.db `user_version` > `DB_VERSION`) — 건드리지 않는다.
    `DriveLocked` 가 아니므로 묻는 창을 띄우지 않고([새로 시작]으로 지우지 않게) 그 기록만 건너뛴다."""


class CentralStore:
    def __init__(self, db_path=None):
        from viewer import dbutil
        self.conn = dbutil.connect(db_path or central_path(), busy_ms=dbutil.BUSY_MS_BG)
        uv = int(self.conn.execute("PRAGMA user_version").fetchone()[0] or 0)
        if uv > DB_VERSION:                          # 새 판이 만든 DB — 표를 만들거나 고치지 않는다(§5.2 '방식', 점검 261205-86 U4)
            self.close()
            raise HistoryNewer("db %d" % uv)
        self.conn.executescript(_SCHEMA)
        if uv < DB_VERSION:
            self.conn.execute("PRAGMA user_version=%d" % DB_VERSION)
        self.conn.commit()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    # 본 위치
    def positions(self) -> dict:
        """{key: {"page", "at", "fp", "path"}} — 메인 캐시."""
        out = {}
        for r in self.conn.execute("SELECT key, path, fp, last_page, last_at FROM files"):
            out[r["key"]] = {"page": int(r["last_page"] or 0), "at": float(r["last_at"] or 0),
                             "fp": r["fp"] or "", "path": r["path"] or ""}
        return out

    def position(self, key):
        r = self.conn.execute("SELECT path, fp, last_page, last_at FROM files WHERE key=?", (key,)).fetchone()
        if r is None:
            return None
        return {"page": int(r["last_page"] or 0), "at": float(r["last_at"] or 0), "fp": r["fp"] or "", "path": r["path"] or ""}

    def touch(self, key, path, page, at, user, fp=None, pages=None):
        cur = self.conn.execute("SELECT fp, pages FROM files WHERE key=?", (key,)).fetchone()
        fp = fp if fp else (cur["fp"] if cur is not None else "")
        pages = pages if pages else (cur["pages"] if cur is not None else 0)
        self.conn.execute(
            "INSERT INTO files(key, path, fp, pages, last_page, last_at, last_user) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET path=excluded.path, fp=excluded.fp, pages=excluded.pages, "
            "last_page=excluded.last_page, last_at=excluded.last_at, last_user=excluded.last_user",
            (key, str(path), fp or "", int(pages or 0), int(page or 0), float(at), user))
        if cur is None:                              # 새 파일 행 — 상한(§8 'files 상한', 261205-63)
            self._trim_files(key)
        self.conn.commit()

    def _trim_files(self, keep_key) -> None:
        """files 행이 MAX_FILES 를 넘으면 가장 오래 안 본 행부터 지운다(세션 행은 남김) — touch·carry 공용(§8, 점검 261205-66 L12)."""
        n = self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        if n > MAX_FILES:
            self.conn.execute("DELETE FROM files WHERE key IN (SELECT key FROM files WHERE key<>? "
                              "ORDER BY last_at ASC LIMIT ?)", (keep_key, n - MAX_FILES))

    # 세션
    def put_session(self, rec: dict):
        vals = tuple(rec.get(c) for c in _SESS_COLS)
        self.conn.execute("INSERT OR REPLACE INTO sessions(%s) VALUES(%s)"
                          % (",".join(_SESS_COLS), ",".join("?" * len(_SESS_COLS))), vals)
        n = self.conn.execute("SELECT COUNT(*) FROM sessions WHERE key=?", (rec["key"],)).fetchone()[0]
        if n > MAX_SESSIONS_PER_FILE:
            self.conn.execute("DELETE FROM sessions WHERE uid IN (SELECT uid FROM sessions WHERE key=? "
                              "ORDER BY opened ASC LIMIT ?)", (rec["key"], n - MAX_SESSIONS_PER_FILE))
        self.conn.commit()

    def sessions(self, key) -> list:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM sessions WHERE key=? ORDER BY opened DESC", (key,))]

    def delete_sessions(self, uids) -> int:
        n = 0
        for u in uids:
            n += self.conn.execute("DELETE FROM sessions WHERE uid=?", (u,)).rowcount
        self.conn.commit()
        return n

    def delete_all(self) -> None:
        self.conn.execute("DELETE FROM sessions")
        self.conn.execute("DELETE FROM files")
        self.conn.commit()

    # 이동·복사·지문
    def carry(self, old_key, new_key, new_path, copy: bool) -> bool:
        if old_key == new_key:
            return False
        r = self.conn.execute("SELECT * FROM files WHERE key=?", (old_key,)).fetchone()
        rows = self.sessions(old_key)
        if r is None and not rows:
            return False
        if r is not None:
            self.conn.execute("DELETE FROM files WHERE key=?", (new_key,))
            self.conn.execute(
                "INSERT INTO files(key, path, fp, pages, last_page, last_at, last_user) VALUES(?,?,?,?,?,?,?)",
                (new_key, str(new_path), r["fp"], r["pages"], r["last_page"], r["last_at"], r["last_user"]))
            if not copy:
                self.conn.execute("DELETE FROM files WHERE key=?", (old_key,))
            else:
                self._trim_files(new_key)            # 복사는 행이 늘어난다 — adopt_by_fp 도 이 길(§8 'files 상한')
        if copy:
            for s in rows:
                s = dict(s, uid=new_uid(), key=new_key)
                self.conn.execute("INSERT OR REPLACE INTO sessions(%s) VALUES(%s)"
                                  % (",".join(_SESS_COLS), ",".join("?" * len(_SESS_COLS))),
                                  tuple(s.get(c) for c in _SESS_COLS))
        else:
            self.conn.execute("UPDATE sessions SET key=? WHERE key=?", (new_key, old_key))
        self.conn.commit()
        return True

    def find_by_fp(self, fp) -> list:
        if not fp:
            return []
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM files WHERE fp=? ORDER BY last_at DESC", (fp,))]


def carry_central(pairs, copy: bool = False, db_path=None) -> int:
    """`file_carry.carry_records` 가 부른다(배경) — 앱 안 이동·이름 변경·복사(§4.2)."""
    pairs = [(str(a), str(b)) for a, b in (pairs or []) if a and b]
    if not pairs:
        return 0
    p = Path(db_path) if db_path else central_path()
    if not p.exists():
        return 0                                     # 이력을 한 번도 쓰지 않았다 — DB 를 만들지 않는다
    st = CentralStore(p)
    n = 0
    try:
        for a, b in pairs:
            try:
                if st.carry(norm(a), norm(b), b, copy):
                    n += 1
            except Exception:
                pass
    finally:
        st.close()
    return n


def adopt_by_fp(st: CentralStore, path, fp):
    """캐시에 없는 경로 — 지문이 같은 기록을 찾아 이동(옛 파일 없음)·복사(있음)로 잇는다(§4.3). 이은 본 위치 또는 None."""
    key = norm(path)
    cands = [r for r in st.find_by_fp(fp) if r["key"] != key]
    if not cands:
        return None
    # 같은 내용이 여럿이면 옛 파일이 사라진 것(= 옮긴 것)을 먼저, 없으면 가장 최근 것을 복사로
    gone = [r for r in cands if not (r["path"] and os.path.exists(r["path"]))]
    r = gone[0] if gone else cands[0]
    st.carry(r["key"], key, str(path), copy=not gone)
    return st.position(key)


# ---- 외장 드라이브 ---------------------------------------------------------------------------

def drive_root(path):
    """외장으로 볼 드라이브 루트(§5.1) 또는 None."""
    sp = os.path.normcase(os.path.abspath(str(path)))
    for r in EXTRA_DRIVE_ROOTS:
        rr = os.path.normcase(os.path.abspath(str(r)))
        if sp.startswith(rr.rstrip("\\/") + os.sep):
            return str(r)
    if os.name != "nt":
        return None
    drive = os.path.splitdrive(os.path.abspath(str(path)))[0]
    if not drive or len(drive) != 2 or drive[1] != ":":
        return None                                  # UNC(네트워크) 경로
    sysd = (os.environ.get("SystemDrive") or "C:").upper()
    if drive.upper() == sysd:
        return None
    try:
        import ctypes
        t = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
    except Exception:
        return None
    if t in (2, 3):                                  # DRIVE_REMOVABLE · DRIVE_FIXED(시스템 드라이브 아님)
        return drive + "\\"
    return None


def drive_rel(root, path) -> str:
    rel = os.path.relpath(os.path.abspath(str(path)), os.path.abspath(str(root)))
    return rel.replace("/", "\\").lower()


def drive_file(root, name) -> Path:
    return Path(root) / DRIVE_DIR / ("history-" + name_key(name) + DRIVE_EXT)


class DriveLocked(Exception):
    """이 컴퓨터가 아는 암호·복구 키로 그 드라이브 이력을 풀지 못했다."""


def _kdf(secret: str, salt: bytes, n: int = SCRYPT_N) -> bytes:
    n = int(n)
    if n < 2 or n > SCRYPT_N_MAX or n & (n - 1):
        raise DriveLocked("n")
    return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=n, r=8, p=1, dklen=32,
                          maxmem=160 * 8 * n + (1 << 20))       # scrypt 는 128·r·n 바이트를 쓴다


_KDF_CACHE: dict = {}          # (sha256(비밀), 소금, n) → 열쇠 — 메모리에만, 기억한 암호가 바뀌면 비운다(§5.2 '열쇠 재사용', 261205-63)
_KDF_LOCK = threading.Lock()
KDF_CACHE_MAX = 16


def _kdf_cached(secret: str, salt: bytes, n: int = SCRYPT_N) -> bytes:
    """같은 머리(소금·n)·같은 비밀이면 scrypt 를 다시 돌리지 않는다 — 열린 동안 SAVE_EVERY_S 마다 쓰는 외장 기록이 매번 0.6초씩 쓰지 않게."""
    k = (hashlib.sha256(secret.encode("utf-8")).digest(), bytes(salt), int(n))
    with _KDF_LOCK:
        v = _KDF_CACHE.get(k)
    if v is not None:
        return v
    v = _kdf(secret, salt, n)
    with _KDF_LOCK:
        if len(_KDF_CACHE) >= KDF_CACHE_MAX:
            _KDF_CACHE.clear()
        _KDF_CACHE[k] = v
    return v


def kdf_cache_clear() -> None:
    with _KDF_LOCK:
        _KDF_CACHE.clear()


def kdf_cache_forget(*secrets_) -> None:
    """풀리지 않은 비밀(틀린 암호·복구 키)의 열쇠를 캐시에서 버린다(§5.2 '열쇠 재사용', 점검 261205-66 L9)."""
    hs = {hashlib.sha256(s.encode("utf-8")).digest() for s in secrets_ if s}
    if not hs:
        return
    with _KDF_LOCK:
        for k in [k for k in _KDF_CACHE if k[0] in hs]:
            del _KDF_CACHE[k]


def _head_n(head: dict, which: str) -> int:
    """감싼 열쇠 하나(`pw`·`rk`)의 n — `n_pw`·`n_rk`, 없으면 옛 머리 `n`, 그것도 없으면 2^14."""
    return int(head.get("n_" + which) or head.get("n") or SCRYPT_N_OLD)


def _wrap(key: bytes, data: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    return base64.b64encode(nonce + AESGCM(key).encrypt(nonce, data, None)).decode("ascii")


def _unwrap(key: bytes, blob: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = base64.b64decode(blob)
    return AESGCM(key).decrypt(raw[:12], raw[12:], None)


def new_recovery_key() -> str:
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"            # 헷갈리는 0/O·1/I 없음
    s = "".join(secrets.choice(alpha) for _ in range(24))
    return "-".join(s[i:i + 4] for i in range(0, 24, 4))


def norm_recovery(rk: str) -> str:
    s = "".join(ch for ch in str(rk or "").upper() if ch.isalnum())
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


class DriveDoc:
    """외장 이력 파일 하나를 푼 것 — `data`(내용)·`dk`(데이터 열쇠)·`head`(머리, 새 파일이면 None)."""

    def __init__(self, data, dk=None, head=None):
        self.data, self.dk, self.head = data, dk, head
        self.opened_by = ""                          # 무엇으로 풀었나 — "pw" | "rk" | ""(새 파일)


def drive_load(fpath, pw: str, rk: str) -> DriveDoc:
    """파일이 없으면 빈 `DriveDoc`. 암호로, 안 되면 복구 키로 푼다. 못 풀면 DriveLocked."""
    p = Path(fpath)
    if not p.exists():
        return DriveDoc({"files": {}, "sessions": []})
    raw = p.read_bytes()
    if not raw.startswith(_MAGIC):
        raise DriveLocked("format")
    head_line, _, body = raw[len(_MAGIC):].partition(b"\n")
    head = json.loads(head_line.decode("utf-8"))
    if int(head.get("v") or 0) > DRIVE_V:
        raise HistoryNewer("drive v %s" % head.get("v"))   # 새 판 파일 — 읽거나 다시 쓰지 않는다(점검 261205-86 U4)
    dk, opened = None, ""
    for secret, which in ((pw, "pw"), (norm_recovery(rk) if rk else "", "rk")):
        if not secret or dk is not None:
            continue
        try:
            dk = _unwrap(_kdf_cached(secret, base64.b64decode(head["salt_" + which]), _head_n(head, which)), head["wrap_" + which])
            opened = which
        except Exception:
            dk = None
    if dk is None:
        raise DriveLocked("key")
    data = json.loads(_unwrap(dk, body.decode("ascii")).decode("utf-8"))
    data.setdefault("files", {})
    data.setdefault("sessions", [])
    doc = DriveDoc(data, dk, head)
    doc.opened_by = opened
    return doc


def drive_save(fpath, doc: DriveDoc, pw: str, pw_at: float, rk: str) -> None:
    """내용을 데이터 열쇠로 감싸 임시 파일 → `os.replace`(숨은 폴더).

    머리의 '암호로 감싼 열쇠' 는 **이 컴퓨터의 암호가 파일의 것보다 늦게 정해졌을 때만** 새로 감싼다(`pw_at`) — 다른 컴퓨터에 남은
    옛 암호가 새 암호를 덮지 않게(§5.3 '바꾸기'). 복구 키 열쇠는 복구 키를 알면 새로, 모르면 옛 머리 것을 그대로. 복구 키는 내용 안(`_rk`)에도
    둔다 — 암호로 푼 다른 컴퓨터가 복구 키를 배워 새 드라이브에도 쓸 수 있게(내용은 데이터 열쇠로 암호화)."""
    old = doc.head or {}
    if not doc.dk:
        if not pw or not rk:
            raise DriveLocked("nokey")
        doc.dk = secrets.token_bytes(32)
    old_rk = norm_recovery(doc.data.get("_rk") or "")   # 머리의 ② 는 늘 내용의 `_rk` 로 감싼 것
    if old and not old_rk and doc.opened_by != "rk":
        rk = ""                                      # `_rk` 없는 옛 파일 — 기억 키는 이 파일로 시험하지 않았다: ②·`_rk` 를 바꾸지 않는다(§5.2 '다른 컴퓨터', 점검 261205-81 J4 ④)
    if rk:
        doc.data["_rk"] = norm_recovery(rk)
    head = {"v": DRIVE_V, "kdf": "scrypt"}               # n 은 감싼 열쇠마다(n_pw·n_rk, §5.2 '머리의 n' — 261205-63)
    at_new, at_old = float(pw_at or 0), float(old.get("pw_at") or 0)
    same_pw = doc.opened_by == "pw" and at_new == at_old and _head_n(old, "pw") == SCRYPT_N
    if pw and (not old or at_new > at_old or (at_new == at_old and not same_pw)):   # 같은 암호·같은 n 이면 다시 감싸지 않는다(scrypt 한 번 아낌)
        s1 = secrets.token_bytes(16)
        head.update(salt_pw=base64.b64encode(s1).decode("ascii"), wrap_pw=_wrap(_kdf_cached(pw, s1), doc.dk), pw_at=float(pw_at or 0),
                    n_pw=SCRYPT_N)
    else:
        head.update(salt_pw=old["salt_pw"], wrap_pw=old["wrap_pw"], pw_at=float(old.get("pw_at") or 0),
                    n_pw=_head_n(old, "pw"))
    rkn = norm_recovery(rk or doc.data.get("_rk") or "")
    if rkn and (not old or (rk and norm_recovery(rk) != old_rk) or _head_n(old, "rk") != SCRYPT_N):
        s2 = secrets.token_bytes(16)
        head.update(salt_rk=base64.b64encode(s2).decode("ascii"), wrap_rk=_wrap(_kdf_cached(rkn, s2), doc.dk), n_rk=SCRYPT_N)
    else:
        head.update(salt_rk=old["salt_rk"], wrap_rk=old["wrap_rk"], n_rk=_head_n(old, "rk"))
    p = Path(fpath)
    p.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(p.parent), 0x02)   # FILE_ATTRIBUTE_HIDDEN
        except Exception:
            pass
    body = _wrap(doc.dk, json.dumps(doc.data, ensure_ascii=False).encode("utf-8"))
    tmp = p.with_name(_tmp_name(p.name))           # 고유 임시 이름 — 앱 둘이 같은 드라이브에 써도 겹치지 않게(점검 261205-66 L10)
    try:
        tmp.write_bytes(_MAGIC + json.dumps(head).encode("utf-8") + b"\n" + body.encode("ascii"))
        os.replace(tmp, p)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    doc.head = head


def _tmp_name(name: str) -> str:
    return "%s.%d-%d-%s.tmp" % (name, os.getpid(), threading.get_ident(), secrets.token_hex(4))


def drive_merge_session(data: dict, rel: str, fp: str, rec: dict, pos: dict) -> None:
    """세션 하나·본 위치를 내용에 합친다(같은 uid 는 덮어씀, 상한)."""
    f = data["files"].setdefault(rel, {})
    f.update({"fp": fp or f.get("fp", ""), "page": int(pos.get("page", 0)), "at": float(pos.get("at", 0)),
              "user": pos.get("user", "")})
    if rec:
        ss = [s for s in data["sessions"] if s.get("uid") != rec.get("uid")]
        ss.append(dict(rec, rel=rel))
        mine = [s for s in ss if s.get("rel") == rel]
        if len(mine) > MAX_SESSIONS_PER_FILE:
            drop = {s["uid"] for s in sorted(mine, key=lambda s: s.get("opened", 0))[:len(mine) - MAX_SESSIONS_PER_FILE]}
            ss = [s for s in ss if s.get("uid") not in drop]
        data["sessions"] = ss


def drive_find(data: dict, rel: str, fp: str):
    """(rel, 기록) — 상대 경로로, 없으면 지문으로(그 rel 로 옮겨 적는다)."""
    f = data["files"].get(rel)
    if f is not None:
        return rel, f
    if fp:
        for r, v in data["files"].items():
            if v.get("fp") == fp:
                return r, v
    return None, None


# ---- 이 컴퓨터의 기억(DPAPI) -----------------------------------------------------------------

def _keys_path() -> Path:
    from viewer.settings_store import settings_dir
    return settings_dir() / "history_keys.json"


_MEM_KEYS: dict = {}     # DPAPI 를 못 쓸 때 — 이번 실행 동안만(디스크에 쓰지 않는다)
_KEYS_LOCK = threading.Lock()


def keyring_get():
    """(암호, 복구 키, 암호 정한 시각) — 없거나 못 풀면 ''·0."""
    if _MEM_KEYS:
        return _MEM_KEYS.get("pw", ""), _MEM_KEYS.get("rk", ""), float(_MEM_KEYS.get("pw_at", 0))
    try:
        d = json.loads(_keys_path().read_text(encoding="utf-8"))
    except Exception:
        return "", "", 0.0
    from viewer import secure_store
    out = []
    for k in ("pw", "rk"):
        v = d.get(k) or ""
        t = secure_store.unprotect_text(v) if v else ""
        out.append("" if (not t or t.startswith(secure_store.DPAPI_PREFIX)) else t)
    return out[0], out[1], float(d.get("pw_at") or 0)


def keyring_set(pw: str, rk: str, pw_at: float) -> bool:
    """DPAPI 로 보호해 저장. DPAPI 를 못 쓰면 디스크에 쓰지 않고 이번 실행 동안만 기억하고 False(평문 저장 금지, §5.2)."""
    with _KEYS_LOCK:                                   # 배경 줄(save_job)과 메인(암호 창)이 함께 쓴다 — 읽고 고쳐 쓰기 전체(§5.2 '기억 파일 쓰기', 261205-63·점검 261205-66 L11)
        return _keyring_set_locked(pw, rk, pw_at)


def _keyring_set_locked(pw: str, rk: str, pw_at: float) -> bool:
    from viewer import secure_store
    if keyring_get()[:2] != (pw or "", rk or ""):
        kdf_cache_clear()                              # 암호·복구 키가 바뀌면 옛 열쇠를 버린다(§5.2 '열쇠 재사용')
    a, b = secure_store.protect_text(pw or ""), secure_store.protect_text(rk or "")
    for v, src in ((a, pw), (b, rk)):
        if src and not str(v).startswith(secure_store.DPAPI_PREFIX):
            _MEM_KEYS.update(pw=pw or "", rk=rk or "", pw_at=float(pw_at or 0))
            return False
    _MEM_KEYS.clear()
    p = _keys_path()
    tmp = p.with_name(_tmp_name(p.name))
    try:
        tmp.write_text(json.dumps({"pw": a, "rk": b, "pw_at": float(pw_at or 0)}), encoding="utf-8")
        os.replace(tmp, p)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return True


def keyring_set_password(pw: str, rk=None):
    """정하기 창의 [확인] — 기억한 복구 키 다시 읽기·없으면 새 키·쓰기를 한 잠금 안에서(점검 261205-81 J4 ⑤).
    `rk` = 확인한 복구 키, "" = 새로 만들기, None = 지금 기억한 것(없으면 새로). 반환 (기억함, 복구 키, 새로 만듦)."""
    with _KEYS_LOCK:
        if rk is None:
            rk = keyring_get()[1]
        new = not rk
        if new:
            rk = new_recovery_key()
        stored = _keyring_set_locked(pw, rk, now())
    return stored, rk, new


def keyring_learn_rk(rk: str) -> None:
    """배경 줄이 이력 파일에서 복구 키를 배운다 — 잠금 안에서 지금 기억을 다시 읽어 복구 키만 채운다
    (그 사이 메인이 정한 새 암호를 옛 값으로 덮지 않게, 점검 261205-66 L11)."""
    with _KEYS_LOCK:
        pw, krk, at = keyring_get()
        if krk or not rk:
            return
        _keyring_set_locked(pw, rk, at)


def keyring_clear() -> None:
    kdf_cache_clear()
    with _KEYS_LOCK:
        _MEM_KEYS.clear()
        try:
            _keys_path().unlink()
        except Exception:
            pass


def drive_roots() -> list:
    """지금 붙어 있는 외장 대상 드라이브 루트(§5.1) + 검사용 루트."""
    out = [str(r) for r in EXTRA_DRIVE_ROOTS]
    if os.name == "nt":
        try:
            import ctypes
            mask = ctypes.windll.kernel32.GetLogicalDrives()
        except Exception:
            mask = 0
        for i in range(26):
            if mask & (1 << i):
                d = "%s:\\" % chr(65 + i)
                if drive_root(d + "x") == d:
                    out.append(d)
    return out


def verify_recovery(rk: str):
    """복구 키 확인(§5.3 '복구 키 확인') — 붙어 있는 드라이브의 이력 파일 중 그 키로 ② 가 풀리는 것이 있으면 True,
    파일은 있는데 하나도 안 풀리면 False, 파일이 없으면 None. scrypt 를 파일마다 한 번 — 배경에서 부른다."""
    rkn = norm_recovery(rk)
    seen = False
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadErrorMode(1, None)   # SEM_FAILCRITICALERRORS — 빈 카드 슬롯이 '디스크 넣기' 창을 띄우지 않게
        except Exception:
            pass
    for root in drive_roots():
        d = Path(root) / DRIVE_DIR
        try:
            files = sorted(d.glob("history-*" + DRIVE_EXT))
        except OSError:
            continue
        for f in files:
            try:
                raw = f.read_bytes()
                if not raw.startswith(_MAGIC):
                    continue
                head = json.loads(raw[len(_MAGIC):].partition(b"\n")[0].decode("utf-8"))
                if int(head.get("v") or 0) > DRIVE_V:
                    continue                         # 새 판 파일은 확인에 쓰지 않는다(U4)
                seen = True
                _unwrap(_kdf(rkn, base64.b64decode(head["salt_rk"]), _head_n(head, "rk")), head["wrap_rk"])
                return True
            except Exception:
                continue
    return False if seen else None


def drive_unlock(fpath, pw: str = "", rk: str = "") -> DriveDoc:
    """묻는 창의 [풀기] — 실제로 파일을 푼 비밀만 이 컴퓨터에 기억한다(§5.2 '다른 컴퓨터'): 암호로 풀렸으면 그 암호와 내용 안 `_rk`
    (없으면 기억 값 그대로 — 새로 배우지 않음), 복구 키로 풀렸으면 그 복구 키(암호는 이 컴퓨터 것 그대로). 틀리거나 파일이 없으면 DriveLocked.
    반환한 `doc.opened_by` 로 창이 '복구 키로 풀었다' 를 알린다."""
    if not Path(fpath).exists():
        raise DriveLocked("nofile")                  # 없는 파일을 '풀어' 확인 없이 기억하지 않는다(§5.1 '복구 키만 기억한 때', 점검 261205-66 H1)
    try:
        doc = drive_load(fpath, pw, rk)
    except DriveLocked:
        kdf_cache_forget(pw, norm_recovery(rk) if rk else "")   # 풀리지 않은 비밀은 캐시에 두지 않는다(L9)
        raise
    if doc.opened_by == "rk" and pw:
        kdf_cache_forget(pw)                         # 암호는 틀렸고 복구 키로 풀렸다
    # 실제로 파일을 푼 비밀만 기억한다(§5.2 '다른 컴퓨터', 점검 261205-75 H1·H2) — 읽고 고쳐 쓰기는 한 잠금 안(J4 ③)
    with _KEYS_LOCK:
        kpw, krk, kat = keyring_get()
        if doc.opened_by == "pw":                    # 넣은 복구 키는 시험하지 않았다 — 내용 안 `_rk` 를 배운다
            at = float((doc.head or {}).get("pw_at") or 0) if kpw != pw else kat
            _keyring_set_locked(pw, norm_recovery(doc.data.get("_rk") or "") or krk, at)
        elif doc.opened_by == "rk":                  # 넣은 암호는 틀렸거나 없다 — 이 컴퓨터 암호 그대로
            _keyring_set_locked(kpw, norm_recovery(rk), kat)
    return doc


# ---- 한 번의 기록·찾기(배경 줄에서 부른다) -------------------------------------------------

def save_job(path, rec, pos: dict, drive_on: bool, db_path=None):
    """본 위치(+ 세션 행)를 중앙에, 켜져 있으면 외장에도. 반환 = 외장을 못 풀었으면 그 루트, 아니면 None."""
    key = norm(path)
    fp = fingerprint(path)
    st = CentralStore(db_path)
    try:
        st.touch(key, path, pos.get("page", 0), pos.get("at", now()), pos.get("user", ""), fp=fp, pages=pos.get("pages"))
        if rec:
            st.put_session(dict(rec, key=key))
    finally:
        st.close()
    if not drive_on:
        return None
    root = drive_root(path)
    if not root:
        return None
    pw, rk, at = keyring_get()
    if not pw and not rk:
        return None                                  # 이력 암호를 정하지 않았다 — 외장은 쓰지 않는다
    f = drive_file(root, pos.get("user", ""))
    if not pw and not f.exists():
        return None                                  # 복구 키만 기억 = 이력 암호 없음 — 새 파일은 묻지 않고 쓰지 않는다(§5.1, 점검 261205-66 H1)
    try:
        doc = drive_load(f, pw, rk)
        if not rk and doc.data.get("_rk"):
            keyring_learn_rk(doc.data["_rk"])        # 암호로 푼 컴퓨터가 복구 키를 배운다(잠금 안에서 다시 읽고 — L11)
        drive_merge_session(doc.data, drive_rel(root, path), fp, (dict(rec) if rec else None), pos)
        drive_save(f, doc, pw, at, rk)
    except DriveLocked as e:
        if e.args and e.args[0] == "nokey":
            return None                              # 새 파일을 감쌀 열쇠가 없다 — 물어도 풀 파일이 없다(H1)
        return root
    except Exception:
        return None
    return None


def lookup_job(path, user: str, drive_on: bool, db_path=None) -> dict:
    """본 위치 찾기 — 중앙(경로, 없으면 지문으로 잇기) + 외장(상대 경로·지문). {"page","at"} 와 "locked"(못 푼 루트)."""
    key = norm(path)
    st = CentralStore(db_path)
    fp = ""
    try:
        pos = st.position(key)
        if pos is None:
            fp = fingerprint(path)
            pos = adopt_by_fp(st, path, fp)
    finally:
        st.close()
    out = {"page": None, "at": 0.0, "locked": None}
    if pos is not None:
        out.update(page=pos["page"], at=pos["at"])
    root = drive_root(path) if drive_on else None
    if root:
        pw, rk, _at = keyring_get()
        f = drive_file(root, user)
        if f.exists():
            if not pw and not rk:
                out["locked"] = root
            else:
                try:
                    doc = drive_load(f, pw, rk)
                    _rel, rec = drive_find(doc.data, drive_rel(root, path), fp or fingerprint(path))
                    if rec is not None and float(rec.get("at", 0)) > out["at"]:
                        out.update(page=int(rec.get("page", 0)), at=float(rec.get("at", 0)))
                except DriveLocked:
                    out["locked"] = root
                except Exception:
                    pass
    return out


def sessions_job(path, user: str, drive_on: bool, db_path=None) -> dict:
    """문서 정보 창 '이력' — 중앙 + 외장(같은 uid 는 하나), 새 것이 위."""
    key = norm(path)
    rows = {}
    p = Path(db_path) if db_path else central_path()
    if p.exists():
        st = CentralStore(p)
        try:
            for r in st.sessions(key):
                rows[r["uid"]] = r
        finally:
            st.close()
    locked = None
    root = drive_root(path) if drive_on else None
    if root:
        pw, rk, _at = keyring_get()
        f = drive_file(root, user)
        if f.exists():
            try:
                doc = drive_load(f, pw, rk)
                rel = drive_rel(root, path)
                rel2, _rec = drive_find(doc.data, rel, fingerprint(path))
                for s in doc.data["sessions"]:
                    if s.get("rel") in (rel, rel2) and s.get("uid") not in rows:
                        rows[s["uid"]] = dict(s, key=key)
            except DriveLocked:
                locked = root
            except Exception:
                pass
    return {"rows": sorted(rows.values(), key=lambda r: -float(r.get("opened") or 0)), "locked": locked}


def delete_job(path, uids, user: str, drive_on: bool, db_path=None) -> int:
    uids = list(uids or [])
    n = 0
    p = Path(db_path) if db_path else central_path()
    if p.exists():
        st = CentralStore(p)
        try:
            n = st.delete_sessions(uids)
        finally:
            st.close()
    root = drive_root(path) if drive_on else None
    if root:
        pw, rk, at = keyring_get()
        f = drive_file(root, user)
        if f.exists() and (pw or rk):
            try:
                doc = drive_load(f, pw, rk)
                before = len(doc.data["sessions"])
                doc.data["sessions"] = [s for s in doc.data["sessions"] if s.get("uid") not in set(uids)]
                if len(doc.data["sessions"]) != before:
                    drive_save(f, doc, pw, at, rk)
                    n = max(n, before - len(doc.data["sessions"]))
            except Exception:
                pass
    return n


# ---- 배경 줄 ---------------------------------------------------------------------------------

try:
    from PyQt6.QtCore import QObject, pyqtSignal
except Exception:                                      # pragma: no cover — Qt 없는 자식 프로세스
    QObject = object
    pyqtSignal = None


if pyqtSignal is not None:
    class HistoryQueue(QObject):
        """한 스레드·한 줄. `submit(fn, cb)` — fn 은 배경, cb(결과)는 메인(신호)."""
        _done = pyqtSignal(object, object)

        def __init__(self, parent=None):
            super().__init__(parent)
            self._q: queue.Queue = queue.Queue()
            self._busy = 0
            self._lock = threading.Lock()
            self._idle = threading.Event()
            self._idle.set()
            self._done.connect(self._deliver)
            self._th = threading.Thread(target=self._loop, name="read-history", daemon=True)
            self._th.start()

        def submit(self, fn, cb=None) -> None:
            with self._lock:
                self._busy += 1
                self._idle.clear()
            self._q.put((fn, cb))

        def _loop(self):
            while True:
                fn, cb = self._q.get()
                try:
                    res = fn()
                except Exception as e:                 # 기록 실패는 앱을 막지 않는다
                    res = e
                try:
                    if cb is not None:
                        self._done.emit(cb, res)
                except RuntimeError:
                    pass
                with self._lock:
                    self._busy -= 1
                    if self._busy <= 0:
                        self._busy = 0
                        self._idle.set()

        def _deliver(self, cb, res):
            try:
                cb(res)
            except Exception:
                pass

        def flush(self, timeout: float = EXIT_FLUSH_S) -> bool:
            """줄이 빌 때까지(상한) — 끝낼 때·검사."""
            return self._idle.wait(timeout)


def now() -> float:
    return time.time()
