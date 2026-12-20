# -*- coding: utf-8 -*-
"""비정상 종료 뒤 편집 되살리기 — 남긴 자료의 저장·잠금·읽기 (261211-208, 책갈피창·저장 SOT §4.7.32).

- 창(프로세스의 창 하나)마다 설정 폴더 `recover\\<이름>\\` 하나. 안에 `owner.lock`(창이 살아 있는 동안 바이트 잠금),
  `state.bin`(남긴 편집), `t_*.bin`(끼운 쪽이 가리키는 앱 임시 PDF 사본).
- **잠금이 '살아 있음' 의 판정**이다 — 프로세스가 죽거나 PC 가 꺼지면 Windows 가 잠금을 놓는다(pid 를 다시 쓰는 일에 속지 않는다).
  잠금을 얻은 창이 그 자료의 새 주인이라, 두 창이 같은 자료를 함께 묻지 않는다.
- 내용은 모두 DPAPI(이 Windows 사용자만)로 보호한다. DPAPI 를 쓸 수 없으면 암호 걸린 문서는 남기지 않는다(`allow_secret`).
- Qt 를 쓰지 않는다. `write`·`drop`·`scan`·`load` 는 파일을 만지므로 **배경 스레드에서** 부른다.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import os
import pickle
import shutil
import time
import zlib
from pathlib import Path

VERSION = 1
STATE = "state.bin"
LOCK = "owner.lock"
TEMP_MAX = 300 * 1024 * 1024          # 끼운 쪽 임시 PDF 사본의 합 상한 — 넘으면 그 쪽 편집은 남기지 않는다
_MAGIC_DP, _MAGIC_RAW = b"PPRD1\n", b"PPRR1\n"
_seq = itertools.count(1)


# ── 보호 ────────────────────────────────────────────────────────────
def can_protect() -> bool:
    try:
        import win32crypt  # noqa: F401
        return True
    except Exception:
        return False


def _pack(data: bytes) -> bytes:
    data = zlib.compress(data, 1)
    if can_protect():
        import win32crypt
        return _MAGIC_DP + win32crypt.CryptProtectData(data, "PolyPDF recover", None, None, None, 0)
    return _MAGIC_RAW + data


def _unpack(blob: bytes) -> bytes:
    if blob.startswith(_MAGIC_DP):
        import win32crypt
        data = win32crypt.CryptUnprotectData(blob[len(_MAGIC_DP):], None, None, None, 0)[1]
    elif blob.startswith(_MAGIC_RAW):
        data = blob[len(_MAGIC_RAW):]
    else:
        raise ValueError("recover: 모르는 꼴")
    return zlib.decompress(data)


def _put(path: Path, blob: bytes) -> None:
    """임시 이름에 다 쓴 뒤 바꿔 끼운다 — 쓰는 도중 꺼져도 앞 자료가 남는다."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    for i in range(5):
        try:
            os.replace(tmp, path)
            return
        except OSError:                       # 백신이 잠깐 쥠
            if i == 4:
                raise
            time.sleep(0.05 * (i + 1))


# ── 잠금 ────────────────────────────────────────────────────────────
def _lock(folder: Path):
    """잠근 파일 객체(들고 있는 동안 잠김). 다른 창이 쥐고 있으면 None."""
    f = None
    try:
        f = open(folder / LOCK, "a+b")
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        if f is not None:
            f.close()
        return None


def root(create: bool = False) -> Path:
    from viewer.settings_store import settings_dir
    d = settings_dir() / "recover"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


# ── 원본 지문·기록 비교 ───────────────────────────────────────────────
def file_sig(path):
    try:
        st = os.stat(str(path))
        return [int(st.st_size), int(st.st_mtime_ns)]
    except OSError:
        return None


def entry_norm(e) -> dict:
    """꾸밈 기록의 비교용 꼴 — 회전(따로 남긴다)·빈 칸을 뺀다."""
    out = {}
    for k, v in (e or {}).items():
        if k in ("rotation", "blobs"):
            continue
        if k == "crop_global" and not any(v or ()):
            continue
        if isinstance(v, dict):
            v = {a: b for a, b in v.items() if b}
        if v:
            out[k] = v
    return out


def entry_hash(e) -> str:
    return hashlib.sha1(json.dumps(entry_norm(e), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def disk_entry(base, key):
    """디스크의 `page_meta.json` 에서 그 파일 기록(맡겨 둔 쓰기가 있으면 그 글)."""
    from viewer.page_meta import PageMetaStore
    return (PageMetaStore(base)._data.get("files") or {}).get(key)


def disk_links(base, key):
    from viewer.hyperlinks import HyperlinkStore
    return (HyperlinkStore(base)._data.get("links") or {}).get(key)


KINDS = ("meta", "links", "rotation", "crop", "pages", "bookmarks", "info", "form")


class Session:
    """이 창이 남기는 자료 하나. `write`·`drop` 은 한 스레드(배경 줄)에서만."""

    def __init__(self, base: Path | None = None):
        self._base = Path(base) if base is not None else None
        self.folder: Path | None = None
        self._lockf = None
        self._sigs: dict = {}                # 경로 → 그 파일 편집을 처음 남길 때의 원본 지문
        self.has_state = False

    def _open(self) -> None:
        if self._lockf is not None:
            return
        base = self._base or root(create=True)
        d = base / ("%d-%d-%d" % (os.getpid(), int(time.time() * 1000), next(_seq)))
        d.mkdir(parents=True, exist_ok=True)
        self._lockf = _lock(d)
        self.folder = d

    def write(self, blob: bytes) -> bool:
        """`blob` = 메인이 pickle 한 모음(`{"files": {키: 기록}, …}`). 남길 것이 없으면 지운다. 남겼으면 True."""
        data = pickle.loads(blob)
        for what, a, b in data.get("notes") or ():   # 일어난 차례대로: 앱이 저장함(새 지문) · 이름이 바뀜(지문은 그대로)
            if a in self._sigs:
                if what == "saved":
                    self._sigs[a] = b
                else:
                    self._sigs[b] = self._sigs.pop(a)
        files = {}
        for k, r in data.get("files", {}).items():
            r = self._trim(dict(r))
            if r is not None:
                files[k] = r
        self._sigs = {k: v for k, v in self._sigs.items() if k in files}
        if not files:
            self.drop()
            return False
        self._open()
        used = set()
        total = 0
        for k, r in files.items():
            if k not in self._sigs:
                self._sigs[k] = file_sig(r["path"])
            r["sig"] = self._sigs[k]
            pg = r.get("pages")
            if pg:
                names = {}
                for t in pg.pop("temps", []):
                    try:
                        sz = os.path.getsize(t)
                        total += sz
                        if total > TEMP_MAX:
                            raise OSError("too big")
                        n = "t_%s.bin" % hashlib.sha1(("%s|%d" % (t, sz)).encode("utf-8")).hexdigest()[:20]
                        if not (self.folder / n).exists():
                            _put(self.folder / n, _pack(Path(t).read_bytes()))
                        names[t] = n
                    except OSError:
                        names = None
                        break
                if names is None:
                    r.pop("pages")
                else:
                    pg["temps"] = names
                    used.update(names.values())
        files = {k: r for k, r in files.items() if any(r.get(x) for x in KINDS)}
        if not files:
            self.drop()
            return False
        out = {"version": VERSION, "time": time.time(), "ctx": data.get("ctx") or {}, "files": files}
        _put(self.folder / STATE, _pack(json.dumps(out, ensure_ascii=False).encode("utf-8")))
        self.has_state = True
        for f in self.folder.glob("t_*.bin"):
            if f.name not in used:
                f.unlink(missing_ok=True)
        return True

    @staticmethod
    def _trim(r):
        """디스크와 같은 것은 뺀다. 남길 것이 없거나 안전하게 못 남기면 None."""
        if r.pop("secret", False) and not can_protect():
            return None
        m = r.get("meta")
        if m:
            disk = disk_entry(m["base"], m["key"])
            m["disk"] = entry_hash(disk)
            if m["disk"] == entry_hash(m["entry"]):
                r.pop("meta")
        ln = r.get("links")
        if ln:
            disk = disk_links(ln["base"], ln["key"])
            if (disk or {}) == (ln["entry"] or {}):
                r.pop("links")
        return r if any(r.get(x) for x in KINDS) else None

    def drop(self) -> None:
        """남긴 것을 지운다(저장·버림·정상 종료). 내용 파일부터 — 폴더가 남아도 다음에 묻지 않게."""
        self.has_state = False
        self._sigs = {}
        if self.folder is None:
            return
        _remove(self.folder, self._lockf)
        self._lockf = self.folder = None


def _remove(folder: Path, lockf) -> None:
    for i in range(5):
        try:
            (folder / STATE).unlink(missing_ok=True)
            break
        except OSError:
            time.sleep(0.05 * (i + 1))
    if lockf is not None:
        try:
            lockf.close()
        except OSError:
            pass
    shutil.rmtree(folder, ignore_errors=True)


class Left:
    """지난 실행이 비정상 종료로 남긴 자료 하나 — 잠금을 쥐고 있다(다른 창이 함께 묻지 않게)."""

    def __init__(self, folder: Path, lockf, data: dict):
        self.folder, self._lockf, self.data = folder, lockf, data

    def files(self) -> list:
        return list(self.data.get("files", {}).values())

    def release(self) -> None:
        """'나중에' — 남겨 두고 잠금만 놓는다."""
        if self._lockf is not None:
            self._lockf.close()
            self._lockf = None

    def drop(self) -> None:
        _remove(self.folder, self._lockf)
        self._lockf = None

    def unpack_temp(self, name: str, dst) -> bool:
        try:
            Path(dst).write_bytes(_unpack((self.folder / Path(name).name).read_bytes()))
            return True
        except Exception:
            return False


_NEWER_LOGGED: set = set()


def _log_newer(ver: int) -> None:
    """더 새 판이 남긴 자료 — error.log 에 한 줄(판마다 프로세스에 한 번, 이름·경로 없이). 릴리스 SOT §2.4 ③."""
    if ver in _NEWER_LOGGED:
        return
    _NEWER_LOGGED.add(ver)
    try:
        from viewer import settings_store
        settings_store._log_error("[recover] newer state version %d > %d — left as is" % (ver, VERSION))
    except Exception:                              # noqa: BLE001 — 기록은 못 해도 묻기는 된다
        pass


def scan(base: Path | None = None):
    """(가장 최근에 비정상 종료한 창의 자료 `Left` 또는 None, 더 남은 수). 살아 있는 창의 것은 잠겨 있어 건너뛴다."""
    base = Path(base) if base is not None else root()
    try:
        dirs = [d for d in base.iterdir() if d.is_dir()]
    except OSError:
        return None, 0
    found = []
    for d in dirs:
        lf = _lock(d)
        if lf is None:
            continue
        st = d / STATE
        if not st.exists():
            _remove(d, lf)                         # 쓰다 만 빈 폴더
            continue
        try:
            data = json.loads(_unpack(st.read_bytes()).decode("utf-8"))
        except Exception:
            lf.close()                             # 못 읽는다(다른 계정 등) — 지우지 않는다
            continue
        if int(data.get("version", 0)) > VERSION:
            _log_newer(int(data["version"]))
        if int(data.get("version", 0)) > VERSION or not data.get("files"):
            lf.close()
            continue
        for r in data["files"].values():
            r["state"] = check(r)
        found.append(Left(d, lf, data))
    found.sort(key=lambda x: -float(x.data.get("time") or 0))
    for x in found[1:]:
        x.release()
    return (found[0], len(found) - 1) if found else (None, 0)


def check(r: dict) -> str:
    """원본이 남길 때 그대로인가 — 'ok' · 'changed'(크기·수정 시각 또는 저장된 꾸밈이 다르다) · 'missing'."""
    sig = file_sig(r["path"])
    if sig is None:
        return "missing"
    if r.get("sig") != sig:
        return "changed"
    m = r.get("meta")
    if m and m.get("disk") != entry_hash(disk_entry(m["base"], m["key"])):
        return "changed"
    return "ok"
