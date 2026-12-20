# -*- coding: utf-8 -*-
"""iCloud 사진 폴더 알아보기와 'PC 공간만 비우기' (사진 보기 SOT §4.25.2, 261211-222). Qt 를 쓰지 않는다.

- **알아보기** `pick(경로들)` — 폴더 이름으로 짐작하지 않는다. Windows 가 등록해 둔 동기화 루트(`SyncRootManager\\iCloudPhotos!…\\UserSyncRoots`)
  안인지로 보고, 그 자리가 지금도 동기화 루트인지 Cloud Files API 에 묻는다(iCloud 사진을 끄고 남은 폴더는 해당 없음). 못 읽으면 빈 답 = 종전 동작.
- **비우기** `free(경로)` — 탐색기 '공간 확보' 와 같은 공식 길(`CfDehydratePlaceholder`). 파일은 목록에 남고 내용만 이 PC 에서 빠진다.
  ★ 내려받은 것이 **유일한 사본일 수 있으면 비우지 않는다**: iCloud 가 맡은 파일(자리표시)이고 '동기화됨' 표시가 있고 고친 바이트가 0 일 때만,
  다른 프로그램이 쓰지 못하게 연 채로 다시 확인하고 비운다. 확인하지 못하면 건너뛰고 까닭을 돌려준다. 파일을 읽지 않는다(읽으면 내려받는다).
"""
from __future__ import annotations

import os
import shutil
import threading
import time

from viewer.i18n import tr
from viewer.pathutil import norm_key

KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager"
PROVIDER = "icloudphotos!"
LOOK_WAIT_S = 0.6             # 알아보기를 메인이 기다리는 상한 — 넘으면 경로 글자만으로 견준다
BUSY_WAIT_S, BUSY_STEP_S = 1.5, 0.15
FREED, ALREADY, NOT_SYNCED, NOT_CLOUD, BUSY, FAILED = "freed", "already", "unsynced", "unknown", "busy", "failed"

_PINNED, _UNPINNED, _IN_SYNC = 1, 2, 1
_E_NOT_CLOUD, _E_NOT_IN_SYNC, _E_NOT_ROOT = 376, 377, 390
_E_BUSY = (32, 33, 391)
_api_box: dict = {}


class CloudError(OSError):
    def __init__(self, hr):
        super().__init__("0x%08X" % (hr & 0xFFFFFFFF))
        self.code = hr & 0xFFFF


class _Api:
    """cldapi.dll 얇은 껍데기 — 검사는 같은 꼴의 흉내로 바꾼다."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as W
        self.c = ctypes
        self.cf = cf = ctypes.WinDLL("cldapi.dll")
        self.k = k = ctypes.WinDLL("kernel32", use_last_error=True)
        I64 = ctypes.c_longlong

        class Info(ctypes.Structure):                              # CF_PLACEHOLDER_STANDARD_INFO
            _fields_ = [("on_disk", I64), ("validated", I64), ("modified", I64), ("props", I64), ("pin", ctypes.c_int), ("sync", ctypes.c_int),
                        ("file_id", I64), ("root_id", I64), ("id_len", W.DWORD), ("ident", ctypes.c_ubyte * 4100)]
        self.Info = Info
        H, P = ctypes.c_void_p, ctypes.c_void_p
        for fn, args in (("CfGetSyncRootInfoByPath", [W.LPCWSTR, ctypes.c_int, P, W.DWORD, P]), ("CfGetPlaceholderInfo", [H, ctypes.c_int, P, W.DWORD, P]),
                         ("CfOpenFileWithOplock", [W.LPCWSTR, ctypes.c_int, P]), ("CfSetPinState", [H, ctypes.c_int, ctypes.c_int, P]),
                         ("CfDehydratePlaceholder", [H, I64, I64, ctypes.c_int, P])):
            getattr(cf, fn).argtypes, getattr(cf, fn).restype = args, ctypes.c_long
        cf.CfCloseHandle.argtypes, cf.CfCloseHandle.restype = [H], None
        k.CreateFileW.argtypes, k.CreateFileW.restype = [W.LPCWSTR, W.DWORD, W.DWORD, P, W.DWORD, W.DWORD, P], H
        k.CloseHandle.argtypes = [H]

    def is_root(self, path) -> bool:
        buf, n = self.c.create_string_buffer(64), self.c.c_ulong()
        hr = self.cf.CfGetSyncRootInfoByPath(str(path), 0, buf, 64, self.c.byref(n))
        return not (hr and hr & 0xFFFF == _E_NOT_ROOT)             # 다른 오류는 모르는 것 — 등록을 믿고 경고한다

    def _info(self, h):
        i, n = self.Info(), self.c.c_ulong()
        hr = self.cf.CfGetPlaceholderInfo(h, 1, self.c.byref(i), self.c.sizeof(i), self.c.byref(n))
        if hr:
            raise CloudError(hr)
        return {"on_disk": i.on_disk, "modified": i.modified, "pin": i.pin, "sync": i.sync}

    def look(self, path) -> dict:
        """상태만 읽는다 — 속성 읽기로만 열어 내려받지 않는다."""
        h = self.k.CreateFileW(str(path), 0x80, 7, None, 3, 0x00200000, None)   # FILE_READ_ATTRIBUTES · OPEN_REPARSE_POINT
        if h in (None, self.c.c_void_p(-1).value):
            raise CloudError(self.c.get_last_error())
        try:
            return self._info(h)
        finally:
            self.k.CloseHandle(h)

    def open(self, path):
        h = self.c.c_void_p()
        hr = self.cf.CfOpenFileWithOplock(str(path), 3, self.c.byref(h))        # EXCLUSIVE | WRITE_ACCESS
        if hr:
            raise CloudError(hr)
        return h

    def info(self, h) -> dict:
        return self._info(h)

    def set_pin(self, h, state) -> None:
        hr = self.cf.CfSetPinState(h, state, 0, None)
        if hr:
            raise CloudError(hr)

    def dehydrate(self, h) -> None:
        hr = self.cf.CfDehydratePlaceholder(h, 0, -1, 0, None)     # 동기화되지 않았으면 Windows 도 거부한다
        if hr:
            raise CloudError(hr)

    def close(self, h) -> None:
        self.cf.CfCloseHandle(h)


def _api():
    if "api" not in _api_box:
        try:
            _api_box["api"] = _Api() if os.name == "nt" else None
        except Exception:                                          # 옛 Windows — 기능 없음
            _api_box["api"] = None
    return _api_box["api"]


# ── 알아보기 ────────────────────────────────────────────
def roots() -> list:
    """지금 살아 있는 iCloud 사진 동기화 루트들. 공유 앨범·iCloud Drive·OneDrive 는 뜻이 달라 넣지 않는다."""
    out = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                name = winreg.EnumKey(k, i)
                if not name.lower().startswith(PROVIDER):
                    continue
                try:
                    with winreg.OpenKey(k, name + r"\UserSyncRoots") as u:
                        out += [winreg.EnumValue(u, j)[1] for j in range(winreg.QueryInfoKey(u)[1])]
                except OSError:
                    continue
    except Exception:
        return []
    api = _api()
    return [str(p) for p in out if p and (api is None or api.is_root(p))]


def pick(paths) -> list:
    """`paths` 가운데 iCloud 사진 폴더 안의 것(받은 글자 그대로, 차례 유지). 메인에서 불러도 된다 — 디스크는 옆 스레드에서, `LOOK_WAIT_S` 까지만 기다린다."""
    paths = [str(p) for p in paths]
    box = {"roots": [], "real": {}}

    def look():
        try:
            box["roots"] = [norm_key(r) for r in roots()]
            if box["roots"]:                                       # 바로가기 폴더(연결 지점)로 들어온 길도 알아본다
                real = {d: norm_key(os.path.realpath(d)) for d in {os.path.dirname(p) for p in paths}}
                box["roots"] += [norm_key(os.path.realpath(r)) for r in list(box["roots"])]
                box["real"] = real
        except Exception:
            pass

    th = threading.Thread(target=look, name="icloud-look", daemon=True)
    th.start()
    th.join(LOOK_WAIT_S)
    rs, real = tuple(r.rstrip(os.sep) + os.sep for r in list(box["roots"])), box["real"]
    if not rs:
        return []
    return [p for p in paths if norm_key(p).startswith(rs) or (real.get(os.path.dirname(p), "") + os.sep).startswith(rs)]


def leaving(paths, dst) -> list:
    """`paths` 를 폴더 `dst` 로 옮기면 iCloud 사진 폴더를 **벗어나는** 것(261211-232). 안에서 옮기는 것은 넣지 않는다."""
    out = pick(paths)
    return out if out and not pick([os.path.join(str(dst), "x")]) else []


def move_out(src, dst) -> None:
    """iCloud 사진 폴더 밖으로 옮기기 — 배경에서. 이름 바꾸기로 끌어내지 않고 **사본을 다 쓰고 확인한 뒤에만** 원본을 지운다
    (지우면 아이폰에서도 지워진다). 덜 쓰였거나 그 사이 원본이 바뀌었거나 원본을 못 지우면 사본을 거두고 예외 — 원본은 그대로."""
    src, dst = str(src), str(dst)
    tmp = os.path.join(os.path.dirname(dst), "~" + os.path.basename(dst) + ".polypix-tmp")
    a = os.stat(src)
    try:
        shutil.copy2(src, tmp)
        b = os.stat(src)
        if os.path.getsize(tmp) != a.st_size or (b.st_size, b.st_mtime_ns) != (a.st_size, a.st_mtime_ns):
            raise OSError("copy mismatch: " + os.path.basename(src))
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    end = time.monotonic() + BUSY_WAIT_S
    while True:
        try:
            os.remove(src)
            return
        except FileNotFoundError:
            return
        except OSError:
            if time.monotonic() >= end:
                os.remove(dst)
                raise
        time.sleep(BUSY_STEP_S)


# ── 비우기(배경 일에서) ──────────────────────────────────
def _why(e) -> str:
    code = getattr(e, "code", 0)
    return NOT_CLOUD if code == _E_NOT_CLOUD else NOT_SYNCED if code == _E_NOT_IN_SYNC else BUSY if code in _E_BUSY else FAILED


def _safe(i) -> str:
    """비워도 되면 "", 아니면 까닭."""
    if i["sync"] != _IN_SYNC or i["modified"] > 0:
        return NOT_SYNCED
    return "" if i["on_disk"] > 0 else ALREADY


def free(path) -> tuple:
    """한 파일 비우기 → (결과, 비운 바이트)."""
    api = _api()
    if api is None:
        return NOT_CLOUD, 0
    end = time.monotonic() + BUSY_WAIT_S
    while True:
        try:
            why = _safe(api.look(path))
            if why:
                return why, 0
            h = api.open(path)                                     # 이 뒤로는 다른 프로그램이 고칠 수 없다
            try:
                i = api.info(h)
                why = _safe(i)
                if why:
                    return why, 0
                pinned = i["pin"] == _PINNED
                if pinned:                                         # '항상 이 장치에 유지' 는 공간 확보처럼 풀린다
                    api.set_pin(h, _UNPINNED)
                try:
                    api.dehydrate(h)
                except Exception:
                    if pinned:
                        api.set_pin(h, _PINNED)
                    raise
                left = api.info(h)["on_disk"]
                return (FREED, i["on_disk"]) if left < i["on_disk"] else (FAILED, 0)
            finally:
                api.close(h)
        except OSError as e:
            why = _why(e)
            if why != BUSY or time.monotonic() >= end:
                return why, 0
        time.sleep(BUSY_STEP_S)


def free_many(paths) -> dict:
    """{경로: (결과, 바이트)} — 배경에서."""
    out = {}
    for p in paths:
        try:
            out[str(p)] = free(p)
        except Exception:                                          # 한 파일 때문에 나머지를 멈추지 않는다
            out[str(p)] = (FAILED, 0)
    return out


# ── 글 ──────────────────────────────────────────────────
def warn_text(n, total, permanent=False, free=True) -> str:
    """지우기 확인 창에 더할 글 — 지울 것 `total` 가운데 iCloud 사진이 `n`. `permanent` = Shift+Del(PC 휴지통을 거치지 않는다).
    `free` = 'PC 공간만 비우기' 단추가 있는 창(명함 창은 없다 — 명함 SOT §5.20)."""
    ln = [(tr("⚠ 모두 iCloud 사진입니다. 지우면 아이폰과 iCloud 에서도 지워집니다.") if n >= total
           else tr("⚠ 이 가운데 {n}개는 iCloud 사진입니다. 지우면 아이폰과 iCloud 에서도 지워집니다. 나머지 {m}개는 iCloud 사진이 아닙니다.").format(n=n, m=total - n)),
          tr("30일 안에 iCloud 사진의 '최근 삭제된 항목' 에서 되살릴 수 있습니다. 공유 보관함의 사진이면 참여한 사람 모두에게서 지워집니다."),
          *([tr("iCloud 사진이 아닌 {m}개는 되살릴 수 없습니다.").format(m=total - n)] if permanent and n < total else [])]
    if not free:
        return "\n".join(ln)
    ln += ["", tr("'PC 공간만 비우기' 는 아이폰과 iCloud 의 사진은 그대로 두고 이 PC 에 내려받은 것만 비웁니다.")]
    if n < total:
        ln.append(tr("iCloud 사진이 아닌 것은 그대로 둡니다."))
    return "\n".join(ln)


def move_text(n, total, fetch_n=0, fetch_size=0, copy=True) -> str:
    """iCloud 사진 폴더 밖으로 옮기기 확인 창에 더할 글(261211-232). `fetch_n` = 아직 받지 않아 먼저 내려받을 수.
    `copy` = '대신 복사' 단추가 있는 창(명함 폴더 이전에는 없다 — 명함 SOT §5.12)."""
    from viewer.doc_info import fmt_bytes
    ln = [(tr("⚠ 모두 iCloud 사진입니다. 옮기면 아이폰과 iCloud 에서는 지워지고 옮긴 폴더에만 남습니다.") if n >= total
           else tr("⚠ 이 가운데 {n}개는 iCloud 사진입니다. 옮기면 아이폰과 iCloud 에서는 지워지고 옮긴 폴더에만 남습니다. 나머지 {m}개는 iCloud 사진이 아닙니다.").format(n=n, m=total - n)),
          tr("30일 안에 iCloud 사진의 '최근 삭제된 항목' 에서 되살릴 수 있습니다. 공유 보관함의 사진이면 참여한 사람 모두에게서 지워집니다.")]
    if copy:
        ln += ["", tr("'대신 복사' 는 iCloud 사진을 그대로 두고 사본을 만듭니다.") + (" " + tr("iCloud 사진이 아닌 것은 옮깁니다.") if n < total else "")]
    if fetch_n:
        ln.append(tr("{n}개({size})는 아직 이 PC 에 받지 않아 먼저 내려받습니다.").format(n=fetch_n, size=fmt_bytes(fetch_size)))
    return "\n".join(ln)


def result_text(res) -> str:
    """비운 뒤 결과 창 글."""
    from viewer.doc_info import fmt_bytes
    n = {}
    for why, _b in res.values():
        n[why] = n.get(why, 0) + 1
    ln = []
    if n.get(FREED):
        ln.append(tr("{n}개를 비워 이 PC 에 {size} 공간이 생겼습니다. 아이폰과 iCloud 의 사진은 그대로입니다.").format(
            n=n[FREED], size=fmt_bytes(sum(b for _w, b in res.values()))))
    else:
        ln.append(tr("비운 것이 없습니다."))
    if n.get(ALREADY):
        ln.append(tr("이미 iCloud 에만 있던 것: {n}개").format(n=n[ALREADY]))
    skip = [(NOT_SYNCED, tr("아직 iCloud 와 동기화가 끝나지 않았습니다")), (NOT_CLOUD, tr("iCloud 에 올라갔는지 확인할 수 없습니다")),
            (BUSY, tr("다른 프로그램이 쓰고 있습니다")), (FAILED, tr("비우지 못했습니다"))]
    rows = ["· " + tr("{why}: {n}개").format(why=t, n=n[k]) for k, t in skip if n.get(k)]
    if rows:
        ln.append(tr("건너뛴 것 — 파일은 그대로입니다.") + "\n" + "\n".join(rows))
    return "\n\n".join(ln)
