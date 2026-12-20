# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 — 지문·견주기·묶기·캐시 (사진 보기 SOT §4.49, 261211-212).

화면이 없는 모듈이다(창은 `widgets/photo_similar_dialog.py`). `find()` 하나가 배경 일감에서 끝까지 한다 —
폴더 훑기 → 지문(캐시) → 똑같은 파일(내용 해시) → 닮은 쌍 → 세 단계의 묶음. 원본 파일은 읽기만 한다.

- 지문 = EXIF 로 세운 그림의 128비트 차이 해시 + 16×16 색 판(확인용). 새 라이브러리 없이 Pillow·numpy.
- 모든 쌍을 견주지 않는다: 해시를 16칸씩 여덟 조각으로 나눠 한 조각이라도 1칸 이내로 같은 것만 본다(비둘기집 — 15칸까지 빠짐없음).
"""
from __future__ import annotations

import os
import re
import sqlite3
import stat
import threading
import time
from pathlib import Path

from viewer.i18n import tr

DB_NAME = "photo_similar.db"
SCHEMA = 1
FP_VER = 3                        # 지문 규칙의 판 — 만드는 법을 바꾸면 올린다(옛 행은 다시 만든다, 정한 묶음은 photo_similar_marks.carry 가 옮긴다). 2 = HEIC 도 원본에서(261211-226), 3 = HEIC 는 파일 안의 작은 그림에서(261211-236)
FP_THREADS = min(4, max(2, (os.cpu_count() or 4) // 2))
FP_DUTY = 0.85                    # 지문 스레드가 일하는 비율 — 사용자가 시켜 기다리는 일이라 배경 색인보다 높다

# 닮은 정도 — 0 거의 같은 것만 · 1 비슷한 것(기본) · 2 느슨하게: (해시 다른 칸, 밝기 상관, 색 차이). 셋을 모두 넘어야 닮았다.
#   261220 실측(사진 아카이브 §4.49): 다른 장면 7,140쌍의 상관 최대 0.866 · 크기 1/4·화질 25 는 해시 4칸 이내·상관 1.000 · 밝기 ±25% 7칸·0.988 · 3% 자름 15칸·0.951
LEVELS = ((6, 0.985, 9.0), (10, 0.96, 12.0), (15, 0.92, 16.0))
# 연사(촬영 시각이 이어진 사진) — 5% 흔들림+움직이는 것: 해시 중앙 12·95% 23·최대 33칸, 상관 5% 0.910·최소 0.791
BURST_LEVELS = ((10, 0.97, 10.0), (24, 0.90, 16.0), (34, 0.80, 20.0))
LEVEL_DEFAULT = 1
BURST_S = 10                      # 앞 사진과 이 초 안이면 이어진 연사
BURST_NEAR = 30                   # 촬영 시각 순으로 앞뒤 이만큼만 직접 견준다
AR_MAX = 0.12                     # 가로세로 비율(로그) 차이의 상한
FLAT_STD = 5.0                    # 16×16 밝기의 흩어짐이 이보다 작으면 민무늬 — 똑같은 파일만 본다
MAX_PAIRS = 8_000_000             # 닮은 쌍을 적어 두는 상한(메모리)
_CHUNK = 1_500_000                # 한 번에 견주는 후보 수
_NONE = 3                         # 어느 단계로도 닮지 않음

_COPY_RE = re.compile(r"복사본|사본|\bcopy\b|\(\d+\)\s*$|_\d+px$|_변환|_정보지움", re.I)
_LUMA = (0.299, 0.587, 0.114)


class Item:
    """사진 한 장. `same` = 똑같은 파일끼리 같은 값(없으면 빈 글)."""
    __slots__ = ("path", "size", "mtime_ns", "w", "h", "taken", "sha", "gone", "key", "cloud")

    def __init__(self, path, size, mtime_ns, w=0, h=0, taken=0.0, sha=""):
        self.path, self.size, self.mtime_ns = str(path), int(size), int(mtime_ns)
        self.w, self.h, self.taken, self.sha = int(w), int(h), float(taken), sha or ""
        self.gone = False
        self.cloud = False            # 내용이 클라우드에만 있다 — 기억해 둔 지문으로만 견준다(열지 않는다)
        self.key = b""                # 사람이 정한 것을 알아보는 열쇠(photo_similar_marks)


class Result:
    """찾은 결과. `groups[단계]` 와 `same` 은 `items` 번호 목록의 목록 — 각 묶음의 첫 번호가 기준(남길 사진 제안)."""

    def __init__(self, folder):
        self.folder = str(folder)
        self.items: list[Item] = []
        self.groups = {0: [], 1: [], 2: []}
        self.same: list = []
        self.total = self.cloud = self.bad = self.reused = 0
        self.other = 0                         # 고른 것 가운데 사진이 아니거나 zip·휴대 장치 안이라 뺀 수(261211-241)
        self.olds: dict = {}                   # 고른 사진만 볼 때 새 열쇠 → 옛 열쇠들 — 옮기는 것은 폴더 전체를 볼 때
        self.marks, self.marks_state = {}, 0   # 정리함·적용 제외(photo_similar_marks)
        self.capped = False
        self.times: dict = {}


# ── 지문 ────────────────────────────────────────────────
_PERM = None


def _perm():
    """해시 128칸을 흩는 차례(고정) — 이웃 칸은 서로 닮아서 그대로 조각내면 한 조각에 사진이 몰린다."""
    global _PERM
    if _PERM is None:
        import numpy as np
        _PERM = np.random.RandomState(212).permutation(128)
    return _PERM


def hash_of(im) -> tuple:
    """세워 놓은 RGB 그림 → (16바이트 해시, 768바이트 색 판)."""
    import numpy as np
    from PIL import Image
    box = Image.Resampling.BOX
    g = im.convert("L")
    a = np.asarray(g.resize((9, 8), box), dtype=np.int16)
    b = np.asarray(g.resize((8, 9), box), dtype=np.int16)
    bits = np.concatenate([(a[:, 1:] > a[:, :-1]).ravel(), (b[1:] > b[:-1]).ravel()])[_perm()]
    tile = np.asarray(im.resize((16, 16), box), dtype=np.uint8)
    return np.packbits(bits).tobytes(), tile.tobytes()


def fingerprint(path) -> tuple:
    """(해시, 색 판, 보이는 폭, 높이, 촬영 시각 초). 못 읽으면 예외. HEIC 는 파일 안의 작은 그림에서(없거나 원본과
    다르면 원본, 261211-236) — 썸네일 캐시는 쓰지 않는다: JPEG 로 다시 눌려 있어 캐시가 있고 없음에 따라 지문이 달라진다(261211-226)."""
    from PIL import Image, ImageOps
    from viewer.photo_io import ORIENT_TAG, _exif_when, _prep, heif_small
    small = heif_small(path)
    if small is not None:
        im, w, h = small
        return hash_of(im.convert("RGB")) + (w, h, float(_exif_when(im)[1] or 0))
    _prep(path)
    with Image.open(str(path)) as im:
        w, h = im.size
        if int(im.getexif().get(ORIENT_TAG, 1) or 1) in (5, 6, 7, 8):
            w, h = h, w
        taken = _exif_when(im)[1]
        im.draft("RGB", (256, 256))                       # JPEG: 해독 단계에서 줄인다
        if max(im.size) > 512:
            im.thumbnail((512, 512), Image.Resampling.BOX)   # 큰 PNG·HEIC — 돌리기·색 바꾸기 전에 줄인다
        im = ImageOps.exif_transpose(im)
        if "A" in im.getbands() or "transparency" in im.info:
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)                        # 투명한 자리는 흰색 — 보이는 그대로
            im = bg
        hsh, tile = hash_of(im.convert("RGB"))
    return hsh, tile, int(w), int(h), float(taken or 0)


def file_hash(path) -> str:
    """파일 내용 해시 — 크기와 지문이 같은 것끼리만 부른다."""
    import hashlib
    d = hashlib.blake2b(digest_size=16)
    with open(str(path), "rb") as fh:
        while True:
            b = fh.read(1 << 20)
            if not b:
                return d.hexdigest()
            d.update(b)


# ── 폴더 훑기 ────────────────────────────────────────────
def list_photos(folder, sub: bool = True, tick=None, unread=None) -> tuple:
    """(사진 [(경로, 크기, mtime_ns)], 클라우드에만 있는 사진 [같은 꼴]). `unread` 목록을 주면 읽지 못한 폴더·파일을 담는다. 빼는 폴더는 사진 색인과 같다(사진 보기 SOT §4.24·§4.49)."""
    from viewer.image_page import PHOTO_EXTS
    from viewer.pathutil import is_note_related_dir
    from viewer.photo_backup import is_backup_path
    from viewer.photo_io import cloud_only
    exts = tuple(PHOTO_EXTS)
    out, cloud, stack = [], [], [str(folder)]
    while stack:
        cur = stack.pop()
        if tick is not None:
            tick(len(out))
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        if e.name[:1] in (".", "~"):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if sub and not (getattr(e, "is_junction", None) or bool)() and not is_backup_path(os.path.join(e.path, "x")) \
                                    and not is_note_related_dir(e.path):
                                stack.append(e.path)
                        elif e.name.lower().endswith(exts):
                            st = e.stat()
                            if cloud_only(st):
                                cloud.append((e.path, int(st.st_size), int(st.st_mtime_ns)))
                            else:
                                out.append((e.path, int(st.st_size), int(st.st_mtime_ns)))
                    except OSError:
                        if unread is not None:
                            unread.append(e.path)
        except OSError:
            if unread is not None:
                unread.append(cur)
    return out, cloud


# ── 캐시 ────────────────────────────────────────────────
def pick_photos(paths, tick=None) -> tuple:
    """고른 사진만(261211-241) — (사진, 클라우드에만 있는 사진, 견주지 않는 파일 수). 없어진 파일은 세지 않는다. 사람이 고른 것이라 폴더로 거르지 않는다."""
    from viewer.image_page import PHOTO_EXTS
    from viewer.photo_io import cloud_only
    from viewer import photo_device, photo_zip
    exts, seen, inside = tuple(PHOTO_EXTS), set(), {}
    out, cloud, other = [], [], 0
    for p in paths:
        p = str(p)
        k = _key(p)
        if k in seen:
            continue
        seen.add(k)
        if tick is not None:
            tick(len(seen))
        try:
            st = os.stat(p)
        except OSError:
            continue
        d = os.path.dirname(p)
        if d not in inside:                                         # zip·휴대 장치에서 꺼내 둔 사본(읽기 전용)
            inside[d] = photo_zip.is_cached(p) or photo_device.is_cached(p)
        if inside[d] or not p.lower().endswith(exts) or stat.S_ISDIR(st.st_mode):
            other += 1
        else:
            (cloud if cloud_only(st) else out).append((p, int(st.st_size), int(st.st_mtime_ns)))
    return out, cloud, other


def db_path() -> Path:
    from viewer.settings_store import settings_dir
    return Path(settings_dir()) / DB_NAME


def connect(path=None):
    """지문 캐시 연결. 손상이면 지우고 새로(캐시다), 더 새 앱이 만든 판·열 수 없음이면 None — 캐시 없이 돈다."""
    from viewer import dbutil
    p = Path(path) if path else db_path()
    for again in (False, True):
        con = None
        try:
            con = dbutil.connect(p, busy_ms=dbutil.BUSY_MS_BG, row_factory=False)
            v = int(con.execute("PRAGMA user_version").fetchone()[0])
            if v > SCHEMA:
                con.close()
                return None
            if v < SCHEMA:
                con.execute("CREATE TABLE IF NOT EXISTS fp(key TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER, ver INTEGER, "
                            "w INTEGER, h INTEGER, taken REAL, hash BLOB, tile BLOB, sha TEXT) WITHOUT ROWID")
                con.execute("PRAGMA user_version = %d" % SCHEMA)
                con.commit()
            con.execute("SELECT key, sha FROM fp LIMIT 1").fetchone()
            return con
        except (sqlite3.Error, OSError) as e:
            if con is not None:
                con.close()
            if again or not dbutil.is_corrupt_error(e):
                return None
            for suf in ("", "-wal", "-shm", "-journal"):
                try:
                    os.remove(str(p) + suf)
                except OSError:
                    pass
    return None


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


class _Cache:
    """지문 캐시 한 판 — 일감 스레드에서만 쓴다. 쓰기가 실패해도 찾기는 계속한다."""

    def __init__(self, folder, only=None):
        """`only` = 고른 사진 경로들 — 그 줄만 읽고(여러 폴더에 걸쳐도) `prune` 은 아무것도 지우지 않는다(261211-241)."""
        self.con, self.part = connect(), only is not None
        self.buf: list = []
        self.t = time.monotonic()
        pre = _key(folder).rstrip("\\/") + os.sep
        self.lo, self.hi = pre, pre[:-1] + chr(ord(os.sep) + 1)
        self.rows: dict = {}
        if self.con is not None:
            try:
                sql = "SELECT key,size,mtime_ns,ver,w,h,taken,hash,tile,sha FROM fp WHERE "
                ks = [_key(p) for p in only or ()]
                for w, v in ([("key IN (%s)" % ",".join("?" * len(ks[i:i + 500])), ks[i:i + 500]) for i in range(0, len(ks), 500)]
                             if self.part else [("key>=? AND key<?", (self.lo, self.hi))]):
                    for r in self.con.execute(sql + w, v):
                        self.rows[r[0]] = r
            except sqlite3.Error:
                self._drop()

    def _drop(self):
        con, self.con = self.con, None
        if con is not None:
            try:
                con.close()
            except sqlite3.Error:
                pass

    def get(self, path, size, mtime_ns, old=False):
        """지금 규칙의 지문. `old` 면 옛 규칙(판 1·2)의 것도 — 열 수 없는 클라우드 사진, 정한 묶음 옮기기."""
        from viewer.photo_io import is_heif
        r = self.rows.get(_key(path))
        if r and r[1] == size and r[2] == mtime_ns and len(r[7] or b"") == 16 and len(r[8] or b"") == 768 \
                and (r[3] == FP_VER or r[3] in (1, 2) and (old or not is_heif(path))):      # 판 1·2 는 HEIC 만 만드는 법이 달랐다
            return r[7], r[8], r[4], r[5], r[6] or 0.0, r[9] or ""
        return None

    def put(self, path, size, mtime_ns, fp):
        self.buf.append((_key(path), size, mtime_ns, FP_VER, fp[2], fp[3], fp[4], fp[0], fp[1], ""))
        if len(self.buf) >= 400 or time.monotonic() - self.t > 3:
            self.flush()

    def _write(self, sql, rows):
        if self.con is None or not rows:
            return
        try:
            self.con.executemany(sql, rows)
            self.con.commit()
        except sqlite3.Error:
            self._drop()

    def flush(self):
        rows, self.buf, self.t = self.buf, [], time.monotonic()
        self._write("INSERT OR REPLACE INTO fp VALUES(?,?,?,?,?,?,?,?,?,?)", rows)

    def set_sha(self, rows):
        """[(경로, 크기, mtime_ns, 해시)…]"""
        self.flush()
        self._write("UPDATE fp SET sha=? WHERE key=? AND size=? AND mtime_ns=?", [(s, _key(p), z, m) for p, z, m, s in rows])

    def prune(self, seen, sub: bool, unread=()):
        """훑은 범위에서 없어진 사진의 줄을 지운다 — 고른 사진만 봤으면 나머지가 없어진 것이 아니다. `unread`(잠깐 못 읽은 폴더·파일) 안의 줄은 둔다(261211-248)."""
        if self.part:
            return
        seen = {_key(p) for p in seen}
        n = len(self.lo)
        un = tuple(_key(p).rstrip("\\/") + os.sep for p in unread)
        self._write("DELETE FROM fp WHERE key=?", [(k,) for k in self.rows if k not in seen and (sub or os.sep not in k[n:])
                                                   and not (un and (k + os.sep).startswith(un))])

    def close(self):
        self.flush()
        self._drop()


# ── 남길 차례 ────────────────────────────────────────────
def keep_key(it: Item) -> tuple:
    """작을수록 남길 만한 사진: 화소 → 촬영 시각 있음 → HEIC(폰 원본) → 큰 파일 → 사본 이름 아님 → 짧은 이름 → 먼저 만든 것."""
    stem, ext = os.path.splitext(os.path.basename(it.path))
    return (-(it.w * it.h), 0 if it.taken else 1, 0 if ext.lower() in (".heic", ".heif") else 1, -it.size,
            1 if _COPY_RE.search(stem) else 0, len(stem), it.mtime_ns, it.path.lower())


# ── 견주기 ──────────────────────────────────────────────
class _Pairs:
    """지문 배열과 닮은 쌍 모으기. 번호는 `keep_key` 차례(작은 번호 = 남길 만한 것)."""

    def __init__(self, hashes, tiles, w, h, taken, tick=None):
        import numpy as np
        self.np = np
        self.n = n = len(hashes)
        raw = np.frombuffer(b"".join(hashes), dtype=np.uint8).reshape(n, 16)
        self.H = raw.copy().view(np.uint64)                         # (n, 2)
        self.K = raw.copy().view(">u2").astype(np.uint16)           # (n, 8) — 조각
        self.T = np.frombuffer(b"".join(tiles), dtype=np.uint8).reshape(n, 256, 3)
        L = np.empty((n, 256), dtype=np.float32)
        self.flat = np.zeros(n, dtype=bool)
        lu = np.array(_LUMA, dtype=np.float32)
        for s in range(0, n, 20000):
            x = self.T[s:s + 20000].astype(np.float32) @ lu
            x -= x.mean(axis=1, keepdims=True)
            sd = np.sqrt((x * x).mean(axis=1))
            self.flat[s:s + 20000] = sd < FLAT_STD
            L[s:s + 20000] = x / (np.maximum(sd, 1e-3)[:, None] * 16.0)
        self.L, self.lu = L, lu
        self.ar = np.log(np.maximum(w, 1).astype(np.float64) / np.maximum(h, 1))
        self.taken = np.asarray(taken, dtype=np.float64)
        self.tick = tick or (lambda *_a: None)
        self.a, self.b, self.lv, self.count, self.capped = [], [], [], 0, False

    def level(self, a, b, levels):
        """쌍마다 닮기 시작하는 단계(0~2), 아니면 `_NONE`."""
        np = self.np
        out = np.full(len(a), _NONE, dtype=np.uint8)
        ham = np.bitwise_count(self.H[a] ^ self.H[b]).sum(axis=1)
        ok = (ham <= levels[-1][0]) & (np.abs(self.ar[a] - self.ar[b]) <= AR_MAX) & ~self.flat[a] & ~self.flat[b]
        idx = np.nonzero(ok)[0]
        for s in range(0, len(idx), 20000):                         # 색 판은 덩어리로 — 메모리
            i = idx[s:s + 20000]
            x, y, hd = a[i], b[i], ham[i]
            ncc = np.einsum("ij,ij->i", self.L[x], self.L[y])
            lv = np.full(len(i), _NONE, dtype=np.uint8)
            near = np.nonzero(ncc >= levels[-1][1])[0]
            if len(near):
                tx, ty = self.T[x[near]].astype(np.float32), self.T[y[near]].astype(np.float32)
                cx, cy = tx - (tx @ self.lu)[..., None], ty - (ty @ self.lu)[..., None]
                col = np.abs(cx - cy).mean(axis=(1, 2))
                for k in (2, 1, 0):
                    h_, n_, c_ = levels[k]
                    lv[near[(hd[near] <= h_) & (ncc[near] >= n_) & (col <= c_)]] = k
            out[i] = lv
        return out

    def add(self, a, b, levels):
        if self.capped or not len(a):
            return
        lv = self.level(a, b, levels)
        m = lv < _NONE
        k = int(m.sum())
        if k:
            self.a.append(a[m].astype(self.np.int32)); self.b.append(b[m].astype(self.np.int32)); self.lv.append(lv[m])
            self.count += k
            if self.count > MAX_PAIRS:
                self.capped = True

    def scan(self, nodes):
        """`nodes`(번호들) 사이의 닮은 쌍 — 여덟 조각의 1칸 이내 탐침."""
        np = self.np
        masks = [0] + [1 << i for i in range(16)]
        for band in range(8):
            key = self.K[nodes, band].astype(np.int64)
            order = np.argsort(key, kind="stable")
            start = np.searchsorted(key[order], np.arange(65537))
            node_sorted = nodes[order]
            for j, m in enumerate(masks):
                self.tick(band * 17 + j, 8 * 17 + 1)
                if self.capped:
                    return
                t = key ^ m
                lo, cnt = start[t], start[t + 1] - start[t]
                cum = np.cumsum(cnt)
                s = 0
                while s < len(nodes):                               # 후보가 `_CHUNK` 를 넘지 않게 끊는다
                    base = cum[s - 1] if s else 0
                    e = max(s + 1, int(np.searchsorted(cum, base + _CHUNK, side="right")))
                    c = cnt[s:e]
                    tot = int(c.sum())
                    if tot:
                        a = np.repeat(nodes[s:e], c)
                        off = np.arange(tot) - np.repeat(np.cumsum(c) - c, c)
                        b = node_sorted[np.repeat(lo[s:e], c) + off]
                        q = a < b                                   # 쌍마다 한 번
                        self.add(a[q], b[q], LEVELS)
                        self.tick(band * 17 + j, 8 * 17 + 1)
                    s = e

    def burst(self, rep):
        """촬영 시각이 이어진 이웃 — 느슨한 문턱. `rep` = 번호 → 대표."""
        np = self.np
        idx = np.nonzero(self.taken > 0)[0]
        if len(idx) < 2:
            return
        idx = idx[np.argsort(self.taken[idx], kind="stable")]
        t = self.taken[idx]
        seg = np.concatenate([[0], np.cumsum(np.diff(t) > BURST_S)])
        for k in range(1, min(BURST_NEAR, len(idx) - 1) + 1):
            m = seg[k:] == seg[:-k]
            if not m.any():
                break
            a, b = rep[idx[:-k][m]], rep[idx[k:][m]]
            a, b = np.minimum(a, b), np.maximum(a, b)
            q = a < b
            self.add(a[q], b[q], BURST_LEVELS)
        self.tick(8 * 17, 8 * 17 + 1)

    def result(self):
        """쌍마다 가장 닮은 단계 하나로 — (a, b, 단계)."""
        np = self.np
        if not self.a:
            z = np.zeros(0, dtype=np.int64)
            return z, z, z.astype(np.uint8)
        a, b, lv = np.concatenate(self.a).astype(np.int64), np.concatenate(self.b).astype(np.int64), np.concatenate(self.lv)
        o = np.lexsort((lv, a * self.n + b))
        a, b, lv = a[o], b[o], lv[o]
        first = np.ones(len(a), dtype=bool)
        first[1:] = (a[1:] != a[:-1]) | (b[1:] != b[:-1])
        return a[first], b[first], lv[first]


def _groups_at(np, n, units, rep, a, b, lv, level) -> list:
    """기준 사진 중심 묶기 — 번호가 작은(남길 만한) 것부터 기준이 되고, 기준과 직접 닮은 것만 들어간다."""
    m = lv <= level
    x, y = np.concatenate([a[m], b[m]]), np.concatenate([b[m], a[m]])
    o = np.argsort(x, kind="stable")
    x, y = x[o], y[o]
    start = np.searchsorted(x, np.arange(n + 1)).tolist()
    y = y.tolist()
    used, out = bytearray(n), []
    for i in range(n):
        if used[i] or rep[i] != i:
            continue
        mem = list(units.get(i) or (i,))
        for j in y[start[i]:start[i + 1]]:
            if not used[j]:
                used[j] = 1
                mem += units.get(j) or (j,)
        used[i] = 1
        if len(mem) > 1:
            out.append([i] + sorted(k for k in mem if k != i))
    return out


def group(items, hashes, tiles, tick=None) -> dict:
    """사진들 → {0·1·2: 묶음, "same": 똑같은 파일 묶음, "capped"}. `items` 는 `keep_key` 차례로 정렬돼 있고 `sha` 가 채워져 있어야 한다."""
    import numpy as np
    n = len(items)
    if n < 2:
        return {0: [], 1: [], 2: [], "same": [], "capped": False}
    P = _Pairs(hashes, tiles, np.array([i.w for i in items]), np.array([i.h for i in items]), [i.taken for i in items], tick)
    # 지문이 같은 것은 대표 하나로 — 똑같은 파일은 언제나, 나머지는 대표와 거의 같을 때만
    rep = np.arange(n)
    by_sha: dict = {}
    for i, it in enumerate(items):
        if it.sha:
            j = by_sha.setdefault(it.sha, [])
            j.append(i)
            rep[i] = j[0]
    _, inv = np.unique(P.H, axis=0, return_inverse=True)
    inv = np.asarray(inv).ravel()
    first = np.full(int(inv.max()) + 1, n, dtype=np.int64)
    np.minimum.at(first, inv, np.arange(n))
    cand = np.nonzero((first[inv] != np.arange(n)) & (rep == np.arange(n)))[0]
    if len(cand):
        ok = P.level(first[inv[cand]], cand, LEVELS) == 0
        rep[cand[ok]] = first[inv[cand[ok]]]
    rep = rep[rep]                                                  # 똑같은 파일의 대표가 다시 대표를 가질 때
    units: dict = {}
    for i in np.nonzero(rep != np.arange(n))[0].tolist():
        units.setdefault(int(rep[i]), [int(rep[i])]).append(i)
    nodes = np.nonzero((rep == np.arange(n)) & ~P.flat)[0]
    P.scan(nodes)
    P.burst(rep)
    a, b, lv = P.result()
    rl = rep.tolist()
    out = {k: _groups_at(np, n, units, rl, a, b, lv, k) for k in (0, 1, 2)}
    out["same"] = [g for g in by_sha.values() if len(g) > 1]
    out["capped"] = P.capped
    return out


def _by_saving(items, groups) -> list:
    """비울 수 있는 용량(기준을 뺀 나머지)이 큰 묶음부터."""
    return sorted(groups, key=lambda g: -sum(items[i].size for i in g[1:]))


# ── 한 번에 ─────────────────────────────────────────────
def find(folder, sub: bool = True, progress=None, only=None) -> Result:
    """지금 폴더(`only` 를 주면 그 사진들끼리만)의 비슷한 사진 — **배경 일감**에서 부른다. `progress(했음, 전체, 글)` 이 False 면 멈춘다(`MergeCancelled`)."""
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    from viewer.pacing import Pacer
    from viewer.twoup import MergeCancelled
    t_last = [0.0]

    def say(d, t, label):
        now = time.monotonic()
        if progress is None or now - t_last[0] < 0.08:
            return
        t_last[0] = now
        if progress(int(d), max(1, int(t)), label) is False:
            raise MergeCancelled()

    res, t0, unread = Result(folder), time.monotonic(), []
    look = lambda k: say(0, 1, tr("사진을 찾는 중"))     # noqa: E731
    if only is None:
        files, cloud = list_photos(folder, sub, look, unread)
    else:
        files, cloud, res.other = pick_photos(only, look)
    res.total, res.cloud = len(files) + len(cloud), len(cloud)
    res.times["list"] = time.monotonic() - t0
    t0 = time.monotonic()
    cache = _Cache(folder, None if only is None else [f[0] for f in files + cloud])
    got: list = []                                                  # (Item, 해시, 색 판)
    stop = threading.Event()
    local = threading.local()

    def one(f):
        if stop.is_set():
            return f, None
        pc = getattr(local, "p", None)
        if pc is None:
            pc = local.p = Pacer(FP_DUTY, min_s=0.001)
        pc.reset()
        try:
            fp = fingerprint(f[0])
        except Exception:                                           # 깨진 그림·모르는 형식 — 세어서 알린다
            fp = None
        pc.tick()
        return f, fp

    try:
        todo = []
        for f in files:
            c = cache.get(*f)
            if c is None:
                todo.append(f)
            else:
                got.append((Item(f[0], f[1], f[2], c[2], c[3], c[4], c[5]), c[0], c[1]))
        for f in cloud:                                             # 'PC 공간만 비우기' 뒤에도 묶음이 남게 — 기억한 지문이 있으면 열지 않고 견준다(261211-222)
            c = cache.get(*f, old=True)
            if c is not None:
                it = Item(f[0], f[1], f[2], c[2], c[3], c[4], c[5])
                it.cloud = True
                got.append((it, c[0], c[1]))
        res.cloud -= len(got) - (len(files) - len(todo))
        res.reused = len(got)
        label, done = tr("사진을 살피는 중"), len(files) - len(todo)
        from viewer import photo_similar_marks as pm
        olds, late = {}, []                                         # 지문 규칙이 바뀐 사진 — 정한 묶음을 옮긴 뒤에 캐시에 적는다
        marks0, st0 = pm.load() if any(cache.get(*f, old=True) for f in todo) else ({}, pm.OK)
        blind = st0 == pm.OFF                                       # 정한 묶음을 지금 못 읽는다(잠김) — 새 지문만 적으면 옛 결정을 옮길 길이 없어진다(261211-248)
        ex = ThreadPoolExecutor(FP_THREADS, thread_name_prefix="similar")
        try:
            it, live = iter(todo), set()
            while True:
                while len(live) < FP_THREADS * 4:
                    f = next(it, None)
                    if f is None:
                        break
                    live.add(ex.submit(one, f))
                if not live:
                    break
                ready, live = wait(live, timeout=0.2, return_when=FIRST_COMPLETED)
                for r in ready:
                    f, fp = r.result()
                    done += 1
                    if fp is None:
                        res.bad += 1
                        continue
                    was = cache.get(*f, old=True) if marks0 or blind else None
                    k0 = pm.key_of(was[0], was[1]) if was else None
                    if k0 in marks0 or blind and was:
                        olds.setdefault(pm.key_of(fp[0], fp[1]), set()).add(k0)
                        late.append((f, fp))
                    else:
                        cache.put(*f, fp)
                    got.append((Item(f[0], f[1], f[2], fp[2], fp[3], fp[4]), fp[0], fp[1]))
                say(done, len(files), label)
        finally:
            stop.set()
            ex.shutdown(wait=True, cancel_futures=True)
        if late and (only is not None or blind):                   # 일부만 봐서는 같은 그림이 몇 장인지 모른다 — 기록도 캐시도 옛것 그대로 두고 이번만 새 열쇠로
            res.olds = olds
        elif late:
            try:
                pm.save(pm.carry(marks0, olds))
                for f, fp in late:
                    cache.put(*f, fp)
            except (sqlite3.Error, OSError):                        # 못 적었으면 옛 지문을 둔다 — 다음에 다시 옮긴다
                pass
        res.times["fingerprint"] = time.monotonic() - t0
        t0 = time.monotonic()
        # 똑같은 파일 — 크기와 지문이 같은 것끼리만 내용을 읽는다
        twins: dict = {}
        far = {g[0].size for g in got if g[0].cloud}                # 이름이 .JPG 인 HEIC 도 — 클라우드 파일은 열어 볼 수 없으니 크기로(261211-248)
        for g in got:
            heic = g[0].path.lower().endswith((".heic", ".heif")) or g[0].size in far      # 클라우드에만 있는 것은 옛 규칙의 지문이라 몇 칸 다를 수 있다 — 크기만(261211-236)
            twins.setdefault((g[0].size, b"" if heic else g[1]), []).append(g[0])
        need = [i for v in twins.values() if len(v) > 1 for i in v if not i.sha and not i.cloud]
        new = []
        for k, i in enumerate(need):
            say(k, len(need), tr("똑같은 파일인지 확인하는 중"))
            try:
                i.sha = file_hash(i.path)
                new.append((i.path, i.size, i.mtime_ns, i.sha))
            except OSError:
                pass
        cache.set_sha(new)
        cache.prune([f[0] for f in files + cloud], sub, unread)
        res.times["same"] = time.monotonic() - t0
    finally:
        cache.close()
    t0 = time.monotonic()
    got.sort(key=lambda g: keep_key(g[0]))
    res.items = [g[0] for g in got]
    for it, h, tile in got:
        it.key = pm.key_of(h, tile)
    res.marks, res.marks_state = pm.load()
    for k, m in pm.carry(marks0 or res.marks, res.olds).items():
        res.marks.setdefault(k, m)
    lab = tr("사진을 견주는 중")
    r = group(res.items, [g[1] for g in got], [g[2] for g in got], lambda d, t: say(d, t, lab))
    for k in (0, 1, 2):
        res.groups[k] = _by_saving(res.items, r[k])
    res.same, res.capped = _by_saving(res.items, r["same"]), r["capped"]
    res.times["compare"] = time.monotonic() - t0
    return res
