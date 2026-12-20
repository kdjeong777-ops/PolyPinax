# -*- coding: utf-8 -*-
"""사진 파일 공통 — 머리만 읽기·EXIF 방향·GPS 지우기·PDF 에 넣을 그림 (사진 보기 SOT 4.14 G6·G7, D14·D16).

사진을 다루는 길(이미지→PDF 창·썸네일 사진 끼우기·사진 모드)이 **같은 규칙**을 쓰게 한 곳에 모은다:

- **방향**: 보이는 대로가 맞다(G7). 쪽 크기는 EXIF 방향을 적용한 뒤의 픽셀(D14). JPEG 은 다시 압축하지 않고
  그대로 넣은 뒤 PDF 쪽에서 돌려 세운다(방향 3·6·8). 거울 방향(2·4·5·7)만 다시 그린다.
- **GPS**: 사진 → PDF 에는 촬영 위치를 넣지 않는다(D16). JPEG 의 EXIF 안 GPS 묶음만 그 자리에서 비운다 —
  길이가 바뀌지 않아 다른 EXIF(시각·기기)와 그림 바이트는 그대로다(다시 압축하지 않는다).

Qt 를 쓰지 않는다(배경 스레드·자식 프로세스에서 부른다). `read_scaled`·`shell_thumb_cached` 만 QImage 를 돌려주므로 그 안에서 Qt 를 불러온다.
"""
from __future__ import annotations

import io
import os
import struct
import threading
from pathlib import Path

ORIENT_TAG = 0x0112
GPS_TAG = 0x8825
# EXIF 방향 → PyMuPDF `insert_image(rotate=)`(반시계, 261104-1 실측). 거울 방향은 None — 다시 그린다
ROTATE_FOR = {1: 0, 3: 180, 6: 270, 8: 90}
MIRRORED = {2, 4, 5, 7}
REENCODE_QUALITY = 95                         # 거울 방향·HEIC — 다시 그릴 때 JPEG 화질
HEIF_EXTS = (".heic", ".heif")
_HEIF_STATE = {"tried": False, "ok": False}


# 아이폰은 HEIC 를 **.JPG 이름으로** 내보내기도 한다(사용자 표본 `_samples\pix` 51장 중 25장, 261104-2) — 확장자가 아니라 머리를 본다
_HEIF_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1")


def is_heif(path) -> bool:
    """HEIC/HEIF 인가 — 확장자 또는 **파일 머리**(ISO BMFF `ftyp` 의 HEIF 상표). 머리는 16바이트만 읽는다."""
    if Path(str(path)).suffix.lower() in HEIF_EXTS:
        return True
    try:
        with open(str(path), "rb") as fh:
            head = fh.read(16)
    except OSError:
        return False
    return len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS


def heif_ready() -> bool:
    """HEIC 해독기(pi-heif, 읽기 전용 — 사진 보기 SOT 4.9·D5)를 **처음 만날 때 한 번** Pillow 에 등록한다.
    시작·PDF 모드에는 불러오지 않는다(§6.1). 없으면(휴대용 판에서 빠졌을 때 등) False — 목록에는 보이고 열 때 알린다."""
    if not _HEIF_STATE["tried"]:
        _HEIF_STATE["tried"] = True
        try:
            import pi_heif
            pi_heif.register_heif_opener()
            _HEIF_STATE["ok"] = True
        except Exception:
            _HEIF_STATE["ok"] = False
    return _HEIF_STATE["ok"]


def _prep(path) -> None:
    if is_heif(path):
        heif_ready()


def orientation(path) -> int:
    """EXIF 방향(1~8). 없거나 못 읽으면 1."""
    _prep(path)
    try:
        from PIL import Image
        with Image.open(str(path)) as im:
            o = int(im.getexif().get(ORIENT_TAG, 1) or 1)
        return o if 1 <= o <= 8 else 1
    except Exception:
        return 1


def oriented_size(path) -> tuple:
    """보이는 대로의 (폭, 높이) 픽셀 — **머리만** 읽는다. 못 읽으면 (0, 0)."""
    _prep(path)
    try:
        from PIL import Image
        with Image.open(str(path)) as im:
            w, h = im.size
            o = int(im.getexif().get(ORIENT_TAG, 1) or 1)
        return (h, w) if o in (5, 6, 7, 8) else (w, h)
    except Exception:
        return (0, 0)


def _exif_when(im) -> tuple:
    """EXIF 촬영 시각(DateTimeOriginal, 없으면 DateTime) → ('YYYY-MM-DD', 초). 없으면 ('', 0)."""
    import time as _t
    try:
        ex = im.getexif()
        v = ""
        try:
            v = (ex.get_ifd(0x8769) or {}).get(0x9003) or ""
        except Exception:
            v = ""
        v = str(v or ex.get(0x0132) or "").strip("\x00 ")
        if len(v) >= 10 and v[4] in ":-" and v[7] in ":-":
            d = v[:4] + "-" + v[5:7] + "-" + v[8:10]
            try:
                hh, mm, ss = (int(x) for x in (v[11:13] or 0, v[14:16] or 0, v[17:19] or 0))
            except ValueError:
                hh = mm = ss = 0
            try:
                ts = _t.mktime((int(v[:4]), int(v[5:7]), int(v[8:10]), hh, mm, ss, 0, 0, -1))
            except (ValueError, OverflowError):
                ts = 0
            return d, float(ts)
    except Exception:
        pass
    return "", 0.0


def _exif_date(im) -> str:
    return _exif_when(im)[0]


def _file_date(path) -> str:
    import time as _t
    try:
        return _t.strftime("%Y-%m-%d", _t.localtime(os.path.getmtime(str(path))))
    except (OSError, ValueError, OverflowError):
        return ""


# 클라우드에만 있는 파일(iCloud·OneDrive '필요할 때 내려받기') — 머리를 읽으면 Windows 가 통째로 내려받는다(사진 보기 SOT §4.37, 261105-10)
CLOUD_ATTRS = 0x400000 | 0x40000 | 0x1000            # RECALL_ON_DATA_ACCESS · RECALL_ON_OPEN · OFFLINE


def cloud_only(st) -> bool:
    """`os.stat` 결과가 클라우드에만 있는 파일이면 True(Windows 밖에서는 늘 False)."""
    return bool(int(getattr(st, "st_file_attributes", 0) or 0) & CLOUD_ATTRS)


# 261201-10(사진 보기 SOT §4.37·§6.3, 사용자 결정 '셸 캐시만 + 없으면 자리표시'): 클라우드에만 있는 사진의 썸네일 —
#   Windows 썸네일 캐시에 **이미 있는 것만**. `SIIGBF_INCACHEONLY` 는 캐시에 없으면 만들지 않고 실패한다(파일·네트워크를
#   건드리지 않는다 — 실측 사진 아카이브 §4.37). 제공자에게 썸네일을 받게 하는 길(그 플래그 없이)은 파일을 통째로 받을 수 있어 쓰지 않는다.
SIIGBF_THUMBNAILONLY, SIIGBF_INCACHEONLY = 0x08, 0x10
SHELL_THUMB_FLAGS = SIIGBF_THUMBNAILONLY | SIIGBF_INCACHEONLY
_SHELL = {}


def _shell_api():
    """ctypes 준비 한 번(전역 windll 의 argtypes 를 바꾸지 않게 따로 연다). Windows 가 아니면 None."""
    if "api" in _SHELL:
        return _SHELL["api"]
    api = None
    try:
        import ctypes
        from ctypes import wintypes as W
        ole32, shell32 = ctypes.OleDLL("ole32"), ctypes.OleDLL("shell32")
        gdi32, user32 = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")

        class GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

        class SIZE(ctypes.Structure):
            _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

        class BITMAP(ctypes.Structure):
            _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long), ("bmHeight", ctypes.c_long),
                        ("bmWidthBytes", ctypes.c_long), ("bmPlanes", W.WORD), ("bmBitsPixel", W.WORD), ("bmBits", ctypes.c_void_p)]

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", W.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long), ("biPlanes", W.WORD),
                        ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                        ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", W.DWORD),
                        ("biClrImportant", W.DWORD)]
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, W.DWORD]
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None
        ole32.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(GUID)]
        shell32.SHCreateItemFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(GUID),
                                                        ctypes.POINTER(ctypes.c_void_p)]
        gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        gdi32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]
        gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
        user32.GetDC.argtypes = [ctypes.c_void_p]
        user32.GetDC.restype = ctypes.c_void_p
        user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        iid = GUID()
        ole32.CLSIDFromString("{bcc18b79-ba16-442f-80c4-8a59c30c463b}", ctypes.byref(iid))   # IID_IShellItemImageFactory
        api = dict(ct=ctypes, ole32=ole32, shell32=shell32, gdi32=gdi32, user32=user32, iid=iid, SIZE=SIZE, BITMAP=BITMAP,
                   BIH=BITMAPINFOHEADER,
                   GetImage=ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, SIZE, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
                   Release=ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p))
    except Exception:
        api = None
    _SHELL["api"] = api
    return api


def _hbitmap_to_qimage(api, hb):
    from PyQt6.QtGui import QImage
    ct = api["ct"]
    bm = api["BITMAP"]()
    if not api["gdi32"].GetObjectW(hb, ct.sizeof(bm), ct.byref(bm)) or bm.bmWidth <= 0 or bm.bmHeight == 0:
        return QImage()
    w, h = int(bm.bmWidth), abs(int(bm.bmHeight))
    bih = api["BIH"](ct.sizeof(api["BIH"]), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)     # 위에서 아래로, BGRA 32비트
    buf = ct.create_string_buffer(w * h * 4)
    dc = api["user32"].GetDC(None)
    try:
        got = api["gdi32"].GetDIBits(dc, hb, 0, h, buf, ct.byref(bih), 0)
    finally:
        api["user32"].ReleaseDC(None, dc)
    if got != h:
        return QImage()
    raw = buf.raw
    # 셸 그림은 알파가 있는 것(투명 PNG — 미리 곱한 값)과 알파가 늘 0 인 것(JPEG)이 있다 — 0 뿐이면 알파를 무시한다
    fmt = QImage.Format.Format_ARGB32_Premultiplied if any(raw[3::4]) else QImage.Format.Format_RGB32
    return QImage(raw, w, h, w * 4, fmt).copy()


_COM = threading.local()


def shell_com_release() -> None:
    """이 스레드에서 `shell_thumb_cached` 가 켠 COM 을 끈다 — 워커가 일을 마칠 때 한 번(부를 때마다 끄면 셸 DLL 을
    매번 다시 올려 한 장 0.3초였다, 261201-10 실측). 켠 적 없으면 아무것도 하지 않는다."""
    _COM.tried = False
    if getattr(_COM, "on", False):
        _COM.on = False
        try:
            _SHELL["api"]["ole32"].CoUninitialize()
        except Exception:
            pass


def shell_thumb_cached(path, box: int = 256):
    """Windows 썸네일 캐시에 이미 있는 그 파일의 썸네일(QImage) — 없거나 Windows 가 아니면 빈 QImage.
    배경 스레드에서 부른다(ctypes 호출 중 GIL 을 놓는다). 그 스레드의 COM 은 처음 부를 때 켜고 켜 둔다 —
    다 쓰면 `shell_com_release()`."""
    from PyQt6.QtGui import QImage
    api = _shell_api()
    if api is None:
        return QImage()
    ct = api["ct"]
    if not getattr(_COM, "tried", False):
        _COM.tried = True
        try:
            api["ole32"].CoInitializeEx(None, 0x2 | 0x4)        # 아파트(셸) · OLE1 DDE 끔 — 이미 켜져 있으면 S_FALSE(그래도 짝을 맞춘다)
            _COM.on = True
        except OSError:
            pass                                                 # 다른 모드로 이미 켜졌다 — 그대로 쓴다(끄지 않는다)
    p = ct.c_void_p()
    hb = ct.c_void_p()
    try:
        try:
            api["shell32"].SHCreateItemFromParsingName(str(path), None, ct.byref(api["iid"]), ct.byref(p))
        except OSError:
            return QImage()
        if not p.value:
            return QImage()
        vt = ct.cast(ct.cast(p, ct.POINTER(ct.c_void_p))[0], ct.POINTER(ct.c_void_p))
        try:
            api["GetImage"](vt[3])(p, api["SIZE"](int(box), int(box)), SHELL_THUMB_FLAGS, ct.byref(hb))
        except OSError:
            return QImage()                                      # 캐시에 없다(만들지 않는다)
        finally:
            api["Release"](vt[2])(p)
        return _hbitmap_to_qimage(api, hb) if hb.value else QImage()
    except Exception:
        return QImage()
    finally:
        if hb.value:
            api["gdi32"].DeleteObject(hb)


def photo_when(path) -> tuple:
    """사진의 날짜·시각 `('YYYY-MM-DD', 초)` — 촬영 시각(EXIF), 없으면 파일 수정 시각(사진 보기 SOT §4.18·§4.37).
    책갈피창 이름 앞 날짜와 '수정일 순' 정렬이 **같은 값**을 쓴다. **머리만** 읽는다. 배경에서."""
    _prep(path)
    try:
        from PIL import Image
        with Image.open(str(path)) as im:
            d, ts = _exif_when(im)
        if d:
            return d, ts
    except Exception:
        pass
    try:
        return _file_date(path), float(os.path.getmtime(str(path)))
    except OSError:
        return "", 0.0


def photo_meta(path) -> tuple:
    """`(날짜, 정렬 시각 초, 보이는 폭, 높이)` — `photo_when` 과 같은 기준, 한 번 열어(머리만). 배경에서."""
    _prep(path)
    try:
        from PIL import Image
        with Image.open(str(path)) as im:
            w, h = im.size
            o = int(im.getexif().get(ORIENT_TAG, 1) or 1)
            d, ts = _exif_when(im)
        if o in (5, 6, 7, 8):
            w, h = h, w
        if d:
            return d, ts, w, h
        return _file_date(path), float(os.path.getmtime(str(path))), w, h
    except Exception:
        try:
            return _file_date(path), float(os.path.getmtime(str(path))), 0, 0
        except OSError:
            return "", 0.0, 0, 0


def photo_date(path) -> str:
    """사진의 날짜 'YYYY-MM-DD' — `photo_when` 의 날짜."""
    return photo_when(path)[0]


def size_and_date(path) -> tuple:
    """`(보이는 폭, 높이, 날짜)` — 썸네일 줄이 한 번 열어 둘 다(머리만). 못 읽으면 (0, 0, 파일 날짜)."""
    _prep(path)
    try:
        from PIL import Image
        with Image.open(str(path)) as im:
            w, h = im.size
            o = int(im.getexif().get(ORIENT_TAG, 1) or 1)
            d = _exif_date(im)
        return ((h, w) if o in (5, 6, 7, 8) else (w, h)) + (d or _file_date(path),)
    except Exception:
        return (0, 0, _file_date(path))


# ── GPS 지우기(JPEG, 다시 압축하지 않음) ─────────────────────────────
_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}


def _blank_gps_in_tiff(t: bytearray) -> bool:
    """TIFF(EXIF 본체) 안 GPS IFD 를 그 자리에서 비운다 — 항목 수 0, 항목·값 바이트는 0 으로. 비웠으면 True."""
    if len(t) < 8 or t[:2] not in (b"II", b"MM"):
        return False
    e = "<" if t[:2] == b"II" else ">"
    try:
        ifd0 = struct.unpack_from(e + "I", t, 4)[0]
        n = struct.unpack_from(e + "H", t, ifd0)[0]
        gps_off = None
        for k in range(n):
            tag = struct.unpack_from(e + "H", t, ifd0 + 2 + 12 * k)[0]
            if tag == GPS_TAG:
                gps_off = struct.unpack_from(e + "I", t, ifd0 + 2 + 12 * k + 8)[0]
                break
        if not gps_off or gps_off + 2 > len(t):
            return False
        cnt = struct.unpack_from(e + "H", t, gps_off)[0]
        for k in range(cnt):
            at = gps_off + 2 + 12 * k
            typ, num = struct.unpack_from(e + "HI", t, at + 2)
            size = _TYPE_SIZE.get(typ, 1) * num
            if size > 4:                                  # 값이 다른 곳에 있다 — 그 바이트도 0 으로
                off = struct.unpack_from(e + "I", t, at + 8)[0]
                if 0 < off and off + size <= len(t):
                    t[off:off + size] = bytes(size)
            t[at:at + 12] = bytes(12)
        struct.pack_into(e + "H", t, gps_off, 0)
        return True
    except struct.error:
        return False


def jpeg_strip_gps(data: bytes) -> bytes:
    """JPEG 바이트에서 EXIF 의 GPS 만 비운다(D16). 길이·그림·다른 EXIF 는 그대로. GPS 가 없으면 받은 그대로."""
    if data[:2] != b"\xff\xd8":
        return data
    buf = bytearray(data)
    i = 2
    while i + 4 <= len(buf) and buf[i] == 0xFF:
        marker = buf[i + 1]
        if marker in (0xD9, 0xDA):                         # 그림 시작 — 머리 끝
            break
        seg = struct.unpack_from(">H", buf, i + 2)[0]
        if marker == 0xE1 and buf[i + 4:i + 10] == b"Exif\x00\x00":
            tiff = bytearray(buf[i + 10:i + 2 + seg])
            if _blank_gps_in_tiff(tiff):
                buf[i + 10:i + 2 + seg] = tiff
        i += 2 + seg
    return bytes(buf)


# ── 방향 저장(D17, 사진 보기 SOT 4.17 — 다시 압축하지 않음) ─────────────────────
# 방향 = (거울?, 시계 방향 회전) — 거울 방향은 '좌우 뒤집은 뒤 돌리기' 로 본다(EXIF 2·7·4·5 = 뒤집기 + 0·90·180·270)
_ORIENT_PARTS = {1: (False, 0), 6: (False, 90), 3: (False, 180), 8: (False, 270),
                 2: (True, 0), 7: (True, 90), 4: (True, 180), 5: (True, 270)}
_PARTS_ORIENT = {v: k for k, v in _ORIENT_PARTS.items()}


def compose_orientation(orient: int, rot_cw: int) -> int:
    """지금 EXIF 방향 다음에 시계 방향 `rot_cw` 도를 더 돌린 EXIF 방향."""
    mirror, r = _ORIENT_PARTS.get(int(orient) if orient else 1, (False, 0))
    return _PARTS_ORIENT[(mirror, (r + int(rot_cw)) % 360)]


def _jpeg_segments(buf):
    """(표지, 시작, 끝) — 머리 묶음들(SOS 전까지). SOS 는 (0xDA, 시작, None)."""
    i = 2
    while i + 4 <= len(buf) and buf[i] == 0xFF:
        marker = buf[i + 1]
        if marker == 0xFF:                                  # 채움 바이트
            i += 1
            continue
        if marker == 0xDA:
            yield marker, i, None
            return
        if marker == 0xD9:
            return
        seg = struct.unpack_from(">H", buf, i + 2)[0]
        yield marker, i, i + 2 + seg
        i += 2 + seg


def jpeg_scan_data(data: bytes) -> bytes:
    """그림 자료(SOS 부터 끝까지) — 방향 저장 뒤 픽셀이 그대로인지 견줄 때."""
    for marker, start, _end in _jpeg_segments(data):
        if marker == 0xDA:
            return bytes(data[start:])
    return b""


def _patch_orient_in_tiff(t: bytearray, value: int) -> bool:
    """TIFF(EXIF 본체) IFD0 의 방향 항목 값을 그 자리에서 바꾼다. 항목이 있으면 True."""
    if len(t) < 8 or t[:2] not in (b"II", b"MM"):
        return False
    e = "<" if t[:2] == b"II" else ">"
    try:
        ifd0 = struct.unpack_from(e + "I", t, 4)[0]
        n = struct.unpack_from(e + "H", t, ifd0)[0]
        for k in range(n):
            at = ifd0 + 2 + 12 * k
            tag, typ, num = struct.unpack_from(e + "HHI", t, at)
            if tag == ORIENT_TAG:
                if typ != 3 or num != 1:                    # SHORT 하나가 아니면 손대지 않는다(다시 짓는다)
                    return False
                struct.pack_into(e + "HH", t, at + 8, int(value), 0)
                return True
    except struct.error:
        return False
    return False


def jpeg_set_orientation(data: bytes, value: int) -> bytes | None:
    """JPEG 바이트의 EXIF 방향만 `value` 로(D17). 그림 자료·다른 묶음은 그대로. JPEG 이 아니면 None.
    태그가 있으면 그 자리에서 값만(길이 그대로), EXIF 는 있는데 태그가 없으면 그 EXIF 묶음만 다시 짓고, EXIF 가 없으면 새로 넣는다."""
    if data[:2] != b"\xff\xd8" or not 1 <= int(value) <= 8:
        return None
    buf = bytearray(data)
    app1 = None
    after_app0 = 2
    for marker, start, end in _jpeg_segments(buf):
        if end is None:
            break
        if marker == 0xE0 and start == after_app0:
            after_app0 = end                                 # JFIF 뒤에 넣는다(JFIF 는 맨 앞이어야 한다)
        if marker == 0xE1 and buf[start + 4:start + 10] == b"Exif\x00\x00":
            app1 = (start, end)
            break
    if app1 is not None:
        start, end = app1
        tiff = bytearray(buf[start + 10:end])
        if _patch_orient_in_tiff(tiff, value):
            buf[start + 10:end] = tiff
            return bytes(buf)
    from PIL import Image
    ex = Image.Exif()
    if app1 is not None:
        try:
            ex.load(bytes(buf[app1[0] + 4:app1[1]]))
        except Exception:
            return None                                      # 읽을 수 없는 EXIF — 망가뜨리지 않는다
    ex[ORIENT_TAG] = int(value)
    payload = ex.tobytes()
    if not payload.startswith(b"Exif\x00\x00"):
        payload = b"Exif\x00\x00" + payload
    if len(payload) + 2 > 0xFFFF:
        return None
    seg = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    if app1 is not None:
        return bytes(buf[:app1[0]]) + seg + bytes(buf[app1[1]:])
    return bytes(buf[:after_app0]) + seg + bytes(buf[after_app0:])


_META_MARKERS = (0xE1, 0xED, 0xFE)        # APP1(EXIF·XMP)·APP13(IPTC·포토샵)·COM(주석) — 공유용 사본에서 뺀다(사진 보기 SOT 4.22)


def jpeg_strip_meta(data: bytes, orientation: int = 1) -> bytes | None:
    """JPEG 의 정보 묶음(EXIF·XMP·IPTC·주석)을 모두 뺀다 — 그림 자료·색 프로필(APP2)·JFIF 는 그대로, 다시 압축 없음.
    `orientation` 이 1 이 아니면 방향 태그 하나만 든 EXIF 를 새로 넣는다(빼면 세로 사진이 눕는다). JPEG 이 아니면 None."""
    if data[:2] != b"\xff\xd8":
        return None
    out = bytearray(b"\xff\xd8")
    for marker, start, end in _jpeg_segments(data):
        if end is None:                                      # SOS — 그림 자료부터 끝까지 그대로
            out += data[start:]
            break
        if marker in _META_MARKERS:
            continue
        out += data[start:end]
    res = bytes(out)
    if int(orientation or 1) != 1:
        res = jpeg_set_orientation(res, int(orientation)) or res
    return res


def is_jpeg_file(path) -> bool:
    """진짜 JPEG 인가(머리 FF D8 FF) — `.JPG` 이름의 HEIC·동영상을 거른다."""
    try:
        with open(str(path), "rb") as f:
            return f.read(3) == b"\xff\xd8\xff"
    except OSError:
        return False


# ── 읽을 수 없는 파일의 까닭·사진 정보 (사진 보기 SOT 4.18, 261104-3 사용자 지시) ─────────────
UNREADABLE_VIDEO = "video"         # 동영상(QuickTime·MP4)이 그림 이름으로 — 아이폰 라이브 포토의 영상 등
UNREADABLE_EMPTY = "empty"         # 빈 파일
UNREADABLE_TRUNCATED = "truncated"  # 그림 머리는 맞는데 자료가 잘림·깨짐
UNREADABLE_OTHER = "other"         # 그림 형식이 아니거나 알 수 없는 까닭
_QT_ATOMS = (b"wide", b"mdat", b"moov", b"free", b"skip", b"pnot")
_VIDEO_BRANDS = (b"qt  ", b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"3gp4", b"3gp5")


def unreadable_reason(path) -> str:
    """그림으로 열리지 않는 파일의 까닭(위 상수 중 하나) — 머리 몇 바이트만 본다."""
    try:
        with open(str(path), "rb") as f:
            head = f.read(32)
    except OSError:
        return UNREADABLE_OTHER
    if not head:
        return UNREADABLE_EMPTY
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in _VIDEO_BRANDS:
        return UNREADABLE_VIDEO
    if len(head) >= 8 and head[4:8] in _QT_ATOMS:            # ftyp 없이 시작하는 QuickTime(사용자 표본 IMG_9298 — 'wide' 다음 'mdat')
        return UNREADABLE_VIDEO
    if head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n":
        return UNREADABLE_TRUNCATED
    return UNREADABLE_OTHER


_EXIF_IFD = 0x8769
_TAG_NAMES = {0x010F: "Make", 0x0110: "Model", 0x0131: "Software", 0x0132: "DateTime", 0x9003: "DateTimeOriginal",
              0x829A: "ExposureTime", 0x829D: "FNumber", 0x8827: "ISOSpeedRatings", 0x920A: "FocalLength",
              0xA405: "FocalLengthIn35mmFilm", 0xA434: "LensModel", 0x9209: "Flash", 0xA402: "ExposureMode",
              0xA403: "WhiteBalance", 0x0112: "Orientation", 0xA001: "ColorSpace",
              0x9204: "ExposureBiasValue"}          # 261111-22 — 노출 보정(표기는 photo_controller.exif_display)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        try:
            return float(v[0]) / float(v[1])
        except Exception:
            return None


def photo_info(path, data: bytes | None = None) -> dict:
    """사진 정보 — 배경에서 부른다(머리만 읽는다). 키: taken·width·height·bytes·camera·format·exif(태그 이름 → 값 글)·gps((위도, 경도) 또는 None)·icc(프로필 이름).
    `data` 를 주면 파일 대신 그 바이트(zip 안 사진, 사진 보기 SOT 4.24) — `path` 는 이름(확장자)으로만 쓴다."""
    info = {"taken": "", "width": 0, "height": 0, "bytes": 0, "camera": "", "format": "", "exif": {}, "gps": None, "icc": "",
            "file_time": ""}
    if data is None:
        try:                                     # 촬영 정보가 없는 사진(메신저로 받은 JPG·화면 캡처 PNG)의 일시 — 파일 날짜(사진 보기 SOT 4.18).
            import time as _t                    #   장치에서 복사한 사진은 셸 복사가 장치의 날짜를, zip 에서 꺼낸 사진은 zip 의 날짜를 남긴다
            info["file_time"] = _t.strftime("%Y:%m:%d %H:%M:%S", _t.localtime(os.path.getmtime(str(path))))
        except (OSError, ValueError, OverflowError):
            pass
    if data is not None:
        info["bytes"] = len(data)
        heif = Path(str(path)).suffix.lower() in HEIF_EXTS or (len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in _HEIF_BRANDS)
        if heif:
            heif_ready()
        src = io.BytesIO(data)
    else:
        try:
            info["bytes"] = os.path.getsize(str(path))
        except OSError:
            pass
        _prep(path)
        heif = is_heif(path)
        src = str(path)
    from PIL import Image
    with Image.open(src) as im:
        info["format"] = "HEIC" if heif else (im.format or "")
        ex = im.getexif()
        o = int(ex.get(ORIENT_TAG, 1) or 1)
        w, h = im.size
        info["width"], info["height"] = ((h, w) if o in (5, 6, 7, 8) else (w, h))
        sub = {}
        try:
            sub = ex.get_ifd(_EXIF_IFD) or {}
        except Exception:
            pass
        for src in (ex, sub):
            for tag, name in _TAG_NAMES.items():
                v = src.get(tag)
                if v not in (None, "", b""):
                    info["exif"][name] = str(v).strip("\x00 ")
        info["taken"] = (info["exif"].get("DateTimeOriginal") or info["exif"].get("DateTime") or "")
        info["camera"] = " ".join(x for x in (info["exif"].get("Make", ""), info["exif"].get("Model", "")) if x).strip()
        try:
            g = ex.get_ifd(GPS_TAG) or {}
            if g.get(2) and g.get(4):
                def dms(t):
                    d, m, s = (_num(x) or 0.0 for x in t)
                    return d + m / 60.0 + s / 3600.0
                lat = dms(g[2]) * (-1 if g.get(1) == "S" else 1)
                lon = dms(g[4]) * (-1 if g.get(3) == "W" else 1)
                info["gps"] = (round(lat, 6), round(lon, 6))
            alt = _num(g.get(6)) if g.get(6) is not None else None
            if alt is not None:                  # 261111-22 — 고도(m), 기준 1 = 해수면 아래
                ref = g.get(5)
                below = (ref[0] if isinstance(ref, (bytes, bytearray)) and ref else ref) == 1
                info["exif"]["GPSAltitude"] = str(-alt if below else alt)
        except Exception:
            pass
        icc = im.info.get("icc_profile")
        if icc:
            try:
                from PIL import ImageCms
                info["icc"] = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc))).strip()
            except Exception:
                info["icc"] = "ICC"
    return info


def has_gps(path) -> bool:
    try:
        from PIL import Image
        with Image.open(str(path)) as im:
            ex = im.getexif()
            return bool(ex.get_ifd(GPS_TAG))
    except Exception:
        return False


# ── PDF 에 넣을 그림 ────────────────────────────────────────────────
def pdf_image(path):
    """사진을 PDF 쪽에 넣을 재료 → (stream 바이트 또는 None, rotate, 보이는 폭, 보이는 높이).

    stream 이 None 이면 파일을 그대로 넣는다(`filename=`). JPEG 은 GPS 를 비운 바이트를 다시 압축 없이,
    방향 3·6·8 은 `rotate` 로 세운다. 거울 방향은 Pillow 로 바로 세워 다시 그린다. 못 읽으면 (None, 0, 0, 0)."""
    p = str(path)
    w, h = oriented_size(p)
    if w <= 0 or h <= 0:
        return None, 0, 0, 0
    o = orientation(p)
    is_jpeg = Path(p).suffix.lower() in (".jpg", ".jpeg")
    if is_heif(p):
        # PyMuPDF 는 HEIC 를 못 연다(사진 보기 SOT §8.1 ④) — 바로 세워 JPEG 으로 다시 그린다(EXIF·GPS 는 싣지 않는다)
        from PIL import Image, ImageOps
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            out = io.BytesIO()
            im.save(out, "JPEG", quality=REENCODE_QUALITY)
        return out.getvalue(), 0, w, h
    if o in MIRRORED:
        from PIL import Image, ImageOps
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im)
            out = io.BytesIO()
            if is_jpeg and im.mode in ("RGB", "L", "CMYK"):
                im.save(out, "JPEG", quality=REENCODE_QUALITY)    # EXIF 를 싣지 않는다 — GPS 도 없다
            else:
                im.save(out, "PNG")
        return out.getvalue(), 0, w, h
    rot = ROTATE_FOR.get(o, 0)
    if is_jpeg:
        try:
            data = Path(p).read_bytes()
        except OSError:
            return None, 0, 0, 0
        return jpeg_strip_gps(data), rot, w, h
    return None, rot, w, h


def insert_photo(page, rect, path) -> bool:
    """`pdf_image` 로 사진 한 장을 쪽의 `rect` 에 넣는다 — 사진 → PDF 의 두 길이 함께 쓴다. 넣었으면 True."""
    import fitz
    stream, rot, w, h = pdf_image(path)
    if w <= 0:
        return False
    if stream is not None:
        page.insert_image(fitz.Rect(*rect), stream=stream, rotate=rot)
    else:
        page.insert_image(fitz.Rect(*rect), filename=str(path), rotate=rot)
    return True


# ── 색 관리 — 사진에 든 ICC 프로필을 화면용 sRGB 로 (사진 보기 SOT §5.1 F2) ───────────
_CMS: dict = {}                 # 프로필 해시 → 변환(또는 None = sRGB 라 그대로) — 같은 프로필은 한 번만 짓는다
_CMS_LOCK = None


def upright_with_exif(im, drop_gps: bool = False):
    """EXIF 방향을 적용해 화소를 세운 그림과, 그 그림에 붙일 EXIF 바이트(방향 태그 1, `drop_gps` 면 GPS 뺌)를 돌려준다.
    ★ 순서가 중요하다(261106-17 결함): Pillow 의 `im.getexif()` 는 그림이 **쥔 바로 그 객체**라, 거기서 방향을 1 로 먼저 바꾸면
    `ImageOps.exif_transpose` 가 돌릴 것이 없다고 보고 그대로 둔다 — 휴대폰 세로 사진(방향 6)이 가로 화소 그대로 남아,
    보이는 방향 좌표로 고른 크롭·펴기가 엉뚱한 곳에 걸리고 90° 돈 결과가 나왔다. 세우기를 **먼저**, EXIF 는 그 뒤에 만든다."""
    from PIL import ImageOps
    up = ImageOps.exif_transpose(im)
    exif = None
    try:
        ex = im.getexif()
        if drop_gps:
            ex.pop(0x8825, None)
        ex[ORIENT_TAG] = 1
        exif = ex.tobytes()
    except Exception:
        exif = None
    return up, exif


def flat_exif(ex, size) -> bytes | None:
    """평탄화 사본에 실을 EXIF 바이트(사진 보기 SOT §4.21, 261111-32) — 원본 EXIF(촬영일·장비·GPS …) 그대로에
    방향 1(화소는 이미 세웠다 — 이중 회전 막기)·크기 태그는 새 그림(`size` = 폭, 높이)·EXIF 썸네일(IFD1)은 뺀다.
    `ex` 는 원본 `im.getexif()` — ★ 세우기(`exif_transpose`)를 **먼저** 한 뒤 부른다(`upright_with_exif` 와 같은 까닭). 못 만들면 None."""
    try:
        from PIL import Image
        sub = dict(ex.get_ifd(_EXIF_IFD) or {})
        gps = dict(ex.get_ifd(GPS_TAG) or {})
        out = Image.Exif()
        for k, v in ex.items():
            if k in (_EXIF_IFD, GPS_TAG, 0x0100, 0x0101, 0xA005):    # 하위 묶음은 아래에서 · IFD0 크기 태그는 뺀다
                continue
            out[k] = v
        out[ORIENT_TAG] = 1
        if sub:
            sub.pop(0xA005, None)                                     # 호환 IFD 오프셋 — 다시 쓰면 틀린 자리를 가리킨다
            sub[0xA002], sub[0xA003] = int(size[0]), int(size[1])
            out[_EXIF_IFD] = sub
        if gps:
            out[GPS_TAG] = gps
        return out.tobytes()
    except Exception:
        return None


def to_srgb(im, icc: bytes | None = None):
    """Pillow 그림을 sRGB 로 — 프로필이 없거나 sRGB 면 받은 그대로. Adobe RGB·넓은 색역 사진이 물빠져 보이지 않게.
    줄인 뒤의 그림에 부른다(변환 비용은 픽셀 수만큼 — 줄인 그림이면 짧다). 새 의존성 없음(Pillow 동봉 littlecms)."""
    global _CMS_LOCK
    icc = icc if icc is not None else im.info.get("icc_profile")
    if not icc or im.mode not in ("RGB", "RGBA", "CMYK"):
        return im
    import hashlib
    import threading
    from PIL import ImageCms
    if _CMS_LOCK is None:
        _CMS_LOCK = threading.Lock()
    key = (hashlib.sha1(icc).hexdigest(), im.mode)
    with _CMS_LOCK:
        got = _CMS.get(key, False)
    if got is False:
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            desc = (ImageCms.getProfileDescription(src) or "").lower()
            if "srgb" in desc and im.mode != "CMYK":
                got = None                                   # 이미 sRGB — 바꾸지 않는다
            else:
                out_mode = "RGBA" if im.mode == "RGBA" else "RGB"
                got = ImageCms.buildTransform(src, ImageCms.createProfile("sRGB"), im.mode, out_mode)
        except Exception:
            got = None                                       # 깨진 프로필 — 그대로 보인다
        with _CMS_LOCK:
            _CMS[key] = got
    if got is None:
        return im
    try:
        return ImageCms.applyTransform(im, got)
    except Exception:
        return im


# ── 아이폰 사진(HEIC) 안의 작은 그림 (사진 보기 SOT §4.9, 261211-236·-237) ───────────────────
# 원본(5712×4284)을 푸는 데 한 장 1~2초가 든다. 폰은 같은 파일 안에 긴 변 416(옛 기기 320) 작은 그림(`thmb`)을 함께 넣는다.
# 해독기(pi-heif)에는 그것만 푸는 길이 없어, 파일에서 **앞 머리(meta)와 작은 그림·EXIF 바이트만** 읽어 작은 그림 한 장짜리
# HEIC 를 메모리에 짓고 그것을 연다. 파일에는 쓰지 않는다. 조금이라도 다르면 None — 부르는 쪽은 종전대로 원본을 푼다.
_HEIF_META_MAX, _HEIF_ITEM_MAX = 4 << 20, 4 << 20            # 깨진 길이에 메모리를 내주지 않게
_HEIF_CUTS = (b"clap", b"iscl", b"rloc")                     # 보이는 자리·크기를 바꾸는 성질(자르기 등) — 있으면 원본에서
_HEIF_TURNS = (b"irot", b"imir")                             # 돌림·뒤집음 — 작은 그림과 원본이 같아야 한다


class _HeifOdd(Exception):
    """모르는 짜임 — 원본을 푼다."""


def _bmff(b, s: int, e: int):
    """ISO BMFF 상자들 (이름, 본문 시작, 끝). 길이가 밖을 가리키면 `_HeifOdd`."""
    while s + 8 <= e:
        n, t = struct.unpack_from(">I4s", b, s)
        h = 8
        if n == 1:
            if s + 16 > e:
                raise _HeifOdd("box")
            n, h = struct.unpack_from(">Q", b, s + 8)[0], 16
        elif n == 0:
            n = e - s
        if n < h or s + n > e:
            raise _HeifOdd("box")
        yield t, s + h, s + n
        s += n


def _box(t: bytes, *parts) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", len(body) + 8, t) + body


def _heif_meta(fh, size: int) -> bytes:
    """맨 앞 `ftyp` 다음의 `meta` 본문 — 그 부분만 읽는다(64비트 길이 포함). 다른 상자는 건너뛴다."""
    at = 0
    for _ in range(64):
        fh.seek(at)
        head = fh.read(16)
        if len(head) < 8:
            break
        n, t = struct.unpack_from(">I4s", head, 0)
        h = 8
        if n == 1 and len(head) == 16:
            n, h = struct.unpack_from(">Q", head, 8)[0], 16
        elif n == 0:
            n = size - at
        if n < h or at + n > size:
            break
        if t == b"meta":
            if n - h > _HEIF_META_MAX:
                break
            fh.seek(at + h)
            b = fh.read(n - h)
            if len(b) == n - h:
                return b
            break
        at += n
    raise _HeifOdd("meta")


def _heif_parse(b: bytes) -> dict:
    """`meta` 본문 → 대표 그림 번호, 항목 종류, 작은 그림·EXIF 번호, 성질, 자리. 범위를 벗어나면 예외(struct.error·IndexError·_HeifOdd)."""
    sub = {}
    for t, s, e in _bmff(b, 4, len(b)):
        sub.setdefault(t, (s, e))
    s = sub[b"pitm"][0]
    prim = struct.unpack_from(">H" if b[s] == 0 else ">I", b, s + 4)[0]
    kinds = {}                                               # 번호 → (종류, infe 상자 바이트)
    s, e = sub[b"iinf"]
    for t, x, y in _bmff(b, s + (6 if b[s] == 0 else 8), e):
        if t == b"infe" and b[x] in (2, 3):
            w = 2 if b[x] == 2 else 4
            kinds[int.from_bytes(b[x + 4:x + 4 + w], "big")] = (b[x + 6 + w:x + 10 + w], _box(b"infe", b[x:y]))
    s, e = sub[b"iref"]
    w = 2 if b[s] == 0 else 4
    small, exif = [], None
    for t, x, y in _bmff(b, s + 4, e):
        frm = int.from_bytes(b[x:x + w], "big")
        n = struct.unpack_from(">H", b, x + w)[0]
        if x + w + 2 + n * w > y:
            raise _HeifOdd("iref")
        if prim in (int.from_bytes(b[k:k + w], "big") for k in range(x + w + 2, x + w + 2 + n * w, w)):
            if t == b"thmb":
                small.append(frm)
            elif t == b"cdsc" and kinds.get(frm, (b"",))[0] == b"Exif":
                exif = frm
    props, links = [], {}                                    # 성질 [(종류, 본문)], 번호 → ([성질 번호], ipma 줄 바이트)
    s, e = sub[b"iprp"]
    ipco = ipma = None
    for t, x, y in _bmff(b, s, e):
        if t == b"ipco":
            ipco = _box(t, b[x:y])
            props = [(k, b[p:q]) for k, p, q in _bmff(b, x, y)]
        elif t == b"ipma":
            if ipma is not None:
                raise _HeifOdd("ipma")                       # 둘 이상 — 쓰는 기기를 본 적 없다
            ipma = b[x:x + 4]
            wi, wp = (2 if b[x] < 1 else 4), (2 if b[x + 3] & 1 else 1)
            q = x + 8
            for _ in range(struct.unpack_from(">I", b, x + 4)[0]):
                n = b[q + wi]
                end = q + wi + 1 + n * wp
                if end > y:
                    raise _HeifOdd("ipma")
                nos = [int.from_bytes(b[k:k + wp], "big") & (0x7FFF if wp == 2 else 0x7F) for k in range(q + wi + 1, end, wp)]
                links[int.from_bytes(b[q:q + wi], "big")] = (nos, b[q:end])
                q = end
    return dict(sub=sub, prim=prim, kinds=kinds, small=small, exif=exif, props=props, links=links, ipco=ipco, ipma=ipma)


def _heif_where(b: bytes, s: int, e: int, want) -> dict:
    """`iloc` 에서 `want` 번호들의 자리 {번호: [(파일 안 자리, 길이)…]} — 파일에서 바로 읽는 것만."""
    v, a, c = b[s], b[s + 4], b[s + 5]
    if v > 2:
        raise _HeifOdd("iloc")
    so, sl, sb, si = a >> 4, a & 15, c >> 4, (c & 15 if v else 0)
    w = 2 if v < 2 else 4
    q = s + 6
    count = int.from_bytes(b[q:q + w], "big")
    q += w
    out = {}

    def num(k):
        nonlocal q
        if q + k > e:
            raise _HeifOdd("iloc")
        q += k
        return int.from_bytes(b[q - k:q], "big")
    for _ in range(count):
        i = num(w)
        how = num(2) & 15 if v else 0
        dref, base = num(2), num(sb)
        ext = []
        for _ in range(num(2)):
            num(si)
            off = num(so)
            ext.append((base + off, num(sl)))
        if i in want:
            if how or dref or not ext or sum(n for _o, n in ext) > _HEIF_ITEM_MAX or any(n <= 0 for _o, n in ext):
                raise _HeifOdd("iloc")
            out[i] = ext
    return out


def _heif_small_bytes(path, need: int):
    """(작은 그림 한 장짜리 HEIC 바이트, 원본의 보이는 폭, 높이) — 쓸 수 없으면 예외. `need` = 작은 그림 긴 변의 하한."""
    size = os.path.getsize(str(path))
    with open(str(path), "rb") as fh:
        b = _heif_meta(fh, size)
        m = _heif_parse(b)

        def look(i):
            nos = m["links"][i][0]
            if any(not 0 <= k <= len(m["props"]) for k in nos):
                raise _HeifOdd("prop")
            ps = [m["props"][k - 1] for k in nos if k]
            if any(t in _HEIF_CUTS for t, _v in ps):
                raise _HeifOdd("cut")
            wh = [struct.unpack_from(">II", v, 4) for t, v in ps if t == b"ispe"]
            if len(wh) != 1 or not all(wh[0]):
                raise _HeifOdd("ispe")
            return wh[0], [(t, v) for t, v in ps if t in _HEIF_TURNS], [v for t, v in ps if t == b"colr"]
        (w, h), turns, colour = look(m["prim"])
        if m["kinds"][m["prim"]][0] not in (b"grid", b"hvc1"):
            raise _HeifOdd("kind")
        best = None
        for i in m["small"]:
            (tw, th), t2, c2 = look(i)
            # 비율이 다르면 검은 띠·잘린 그림, 돌림이 다르면 방향이 어긋난 그림, 색 정보(프로파일)가 다르면 색이 달라 보인다 — 원본에서
            if m["kinds"][i][0] == b"hvc1" and t2 == turns and c2 == colour and need <= max(tw, th) <= 2048 \
                    and abs(tw * h - th * w) <= 2 * max(w, h) and (best is None or tw < best[1]):
                best = (i, tw)
        if best is None:
            raise _HeifOdd("small")
        ids = [best[0]] + ([m["exif"]] if m["exif"] is not None else [])
        where = _heif_where(b, *m["sub"][b"iloc"], set(ids))
        data = []
        for i in ids:
            part = b""
            for off, n in where[i]:
                if off + n > size:
                    raise _HeifOdd("iloc")
                fh.seek(off)
                part += fh.read(n)
            data.append(part)
    wide = max(ids) > 0xFFFF
    no = (lambda i: struct.pack(">I" if wide else ">H", i))
    full = (lambda v: struct.pack(">I", v << 24))
    x, y = m["sub"][b"hdlr"]
    head = _box(b"ftyp", b"heic", bytes(4), b"mif1heic")

    def meta(at):
        iloc, off = [], at
        for i, d in zip(ids, data):
            iloc.append(no(i) + struct.pack(">HHHII", 0, 0, 1, off, len(d)))
            off += len(d)
        ref = [_box(b"iref", full(int(wide)), _box(b"cdsc", no(ids[1]), struct.pack(">H", 1), no(ids[0])))] if len(ids) > 1 else []
        return _box(b"meta", full(0), _box(b"hdlr", b[x:y]), _box(b"pitm", full(int(wide)), no(ids[0])),
                    _box(b"iloc", full(2 if wide else 1), b"\x44\x00", struct.pack(">I" if wide else ">H", len(ids)), *iloc),
                    _box(b"iinf", full(0), struct.pack(">H", len(ids)), *(m["kinds"][i][1] for i in ids)), *ref,
                    _box(b"iprp", m["ipco"], _box(b"ipma", m["ipma"], struct.pack(">I", 1), m["links"][ids[0]][1])))
    body = meta(len(head) + len(meta(0)) + 8)
    if sum(v[0] & 1 for t, v in turns if t == b"irot") & 1:          # irot 본문 = 1바이트(90° 단위)
        w, h = h, w
    return head + body + _box(b"mdat", *data), int(w), int(h)


def heif_small(path, need: int = 256):
    """HEIC 안의 작은 그림 → (Pillow 그림 — 바로 선 것, 원본의 보이는 폭, 높이). 원본을 풀지 않는다(EXIF 도 이 그림에서 읽는다).
    작은 그림이 없거나 긴 변이 `need` 보다 작거나, 원본과 비율·돌림이 다르거나, 짜임을 모르거나 풀지 못하면 None. 배경에서."""
    try:
        if not is_heif(path) or not heif_ready():
            return None
        data, w, h = _heif_small_bytes(path, need)
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        return None
    if (im.width > im.height) != (w > h) and abs(im.width - im.height) > 2:
        return None                                          # 세운 방향이 어긋남 — 믿지 않는다
    return im, w, h


# ── 화면용 줄여 읽기(배경 스레드) ───────────────────────────────────
def read_scaled(path: str, box: int, auto_transform: bool = False):
    """그림을 **긴 변 `box` 안으로 줄여 읽는다** → (QImage, 원래 폭, 원래 높이). `auto_transform` 이면 EXIF 방향을 적용하고
    폭·높이도 보이는 대로.

    **Pillow 로 읽는다** — Qt 의 `QImageReader.read` 는 디코드하는 동안 GIL 을 쥐어 배경에서도 메인이 섰다
    (24 MP 20장 최장 1.28초, 응답성 SOT §6). Pillow 해독기는 GIL 을 놓고 JPEG 은 draft 로 디코드 단계에서 줄인다.
    Pillow 가 모르는 형식만 Qt 로."""
    _prep(path)
    try:
        small = heif_small(path, box) if auto_transform and is_heif(path) else None      # 261211-237: 안의 작은 그림이 `box` 이상이면 그것으로
        if small is not None:
            return _scaled_qimage(small[0], box, small[0].info.get("icc_profile")), small[1], small[2]
        return _read_scaled_pil(path, box, auto_transform)
    except Exception:
        pass
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QImageReader, QImageIOHandler
    r = QImageReader(str(path))
    r.setAutoTransform(bool(auto_transform))
    sz = r.size()
    w, h = sz.width(), sz.height()
    if w > 0 and h > 0:
        if auto_transform and r.transformation() & QImageIOHandler.Transformation.TransformationRotate90:
            w, h = h, w
        k = min(1.0, float(box) / max(sz.width(), sz.height()))
        if k < 1.0:
            r.setScaledSize(QSize(max(1, int(sz.width() * k)), max(1, int(sz.height() * k))))
    return r.read(), w, h


def _read_scaled_pil(path: str, box: int, auto_transform: bool):
    from PIL import Image, ImageOps
    with Image.open(str(path)) as im:
        w, h = im.size
        icc = im.info.get("icc_profile")
        if auto_transform and int(im.getexif().get(ORIENT_TAG, 1) or 1) in (5, 6, 7, 8):
            w, h = h, w
        im.draft("RGB", (box, box))                      # JPEG: 디코드 단계에서 줄인다
        im = ImageOps.exif_transpose(im) if auto_transform else im
        return _scaled_qimage(im, box, icc, auto_transform), w, h


def _scaled_qimage(im, box: int, icc, srgb: bool = True):
    from PyQt6.QtGui import QImage
    im.thumbnail((box, box))
    if srgb:
        im = to_srgb(im, icc)                            # 화면용(방향을 세우는 길)이면 색 관리(F2) — 썸네일·본문·이미지→PDF 창 미리보기
    im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
    fmt = QImage.Format.Format_RGBA8888 if im.mode == "RGBA" else QImage.Format.Format_RGB888
    data = im.tobytes()
    return QImage(data, im.width, im.height, im.width * len(im.mode), fmt).copy()
