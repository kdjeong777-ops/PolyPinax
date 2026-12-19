"""슬라이드쇼가 다른 창에 가려지면 동영상을 멈춘다 — 동영상 보기 SOT §4.24 (261211-173).

사용자 지시: *"동영상이 전체화면으로 있을 때 다른 화면이 앞으로 오면(뒤로 숨게될 경우) 영상을 지금과 같이 그냥 플레이하거나, 영상이 멈추도록 하는
마우스 옵션을 포함해"* — 결정 '실제로 절반 넘게 덮일 때'·'이어서 재생'. 기본 끔(계속 재생).

Win32 로 앞 창들의 자리만 읽는다(파일·디스크 없음). 켜져 있고 동영상 차례일 때만 `POLL_MS` 마다."""
from __future__ import annotations

import sys

from PyQt6.QtCore import QObject, QRect, QTimer

from viewer.i18n import tr

KEY = "slide_video_cover_pause"
COVER_FRAC = 0.5
POLL_MS = 500
NEED = 2                          # 이만큼 잇달아 가려져야 멈춘다(잠깐 스치는 창)


def overlap_fraction(rect: QRect, others: list) -> float:
    """`rect` 가운데 `others` 가 덮은 넓이의 몫 0~1 — 서로 겹친 창은 한 번만 센다."""
    total = rect.width() * rect.height()
    if total <= 0:
        return 0.0
    rs = [r for r in (o.intersected(rect) for o in others) if not r.isEmpty()]
    xs = sorted({v for r in rs for v in (r.x(), r.x() + r.width())})
    area = 0
    for x0, x1 in zip(xs, xs[1:]):                       # 세로 띠마다 덮인 높이를 합친다
        end = None
        for y0, y1 in sorted((r.y(), r.y() + r.height()) for r in rs if r.x() <= x0 and r.x() + r.width() >= x1):
            if end is None or y0 > end:
                area += (x1 - x0) * (y1 - y0)
                end = y1
            elif y1 > end:
                area += (x1 - x0) * (y1 - end)
                end = y1
    return area / float(total)


_api = None


def _win32():
    """형을 매긴 user32·dwmapi(한 번만) — 64비트 손잡이가 잘리지 않게. `WinDLL` 새 손잡이라 다른 모듈의 형 선언과 섞이지 않는다."""
    global _api
    if _api is None:
        import ctypes
        from ctypes import wintypes as w
        u, d = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
        for fn, args, res in ((u.GetWindow, [w.HWND, w.UINT], w.HWND), (u.IsWindow, [w.HWND], w.BOOL),
                              (u.IsWindowVisible, [w.HWND], w.BOOL), (u.IsIconic, [w.HWND], w.BOOL),
                              (u.GetWindowRect, [w.HWND, ctypes.POINTER(w.RECT)], w.BOOL),
                              (u.GetWindowLongW, [w.HWND, ctypes.c_int], ctypes.c_long),
                              (d.DwmGetWindowAttribute, [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD], ctypes.c_long)):
            fn.argtypes, fn.restype = args, res
        _api = (u, d, ctypes, w)
    return _api


def covered_fraction(hwnd: int) -> float:
    """창 `hwnd` 가 앞 창들에 덮인 몫 — 최소화면 1.0. Windows 가 아니거나 잴 수 없으면 0.0(멈추지 않는다)."""
    if sys.platform != "win32" or not hwnd:
        return 0.0
    try:
        u, d, ctypes, w = _win32()
        if not u.IsWindow(hwnd):
            return 0.0
        if u.IsIconic(hwnd):
            return 1.0

        def rect_of(h):
            rc = w.RECT()
            if d.DwmGetWindowAttribute(h, 9, ctypes.byref(rc), ctypes.sizeof(rc)) != 0 and not u.GetWindowRect(h, ctypes.byref(rc)):
                return QRect()                                  # 9 = DWMWA_EXTENDED_FRAME_BOUNDS(그림자 뺀 자리)
            return QRect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)

        def owned(h):                                           # 발표 창이 주인인 창(메뉴·대화상자)
            for _ in range(16):
                h = u.GetWindow(h, 4)                           # GW_OWNER
                if not h:
                    return False
                if h == hwnd:
                    return True
            return False

        me, out, h = rect_of(hwnd), [], hwnd
        for _ in range(2000):
            h = u.GetWindow(h, 3)                               # GW_HWNDPREV — 바로 앞(위) 창
            if not h:
                break
            if not u.IsWindowVisible(h) or u.IsIconic(h) or u.GetWindowLongW(h, -20) & 0x20:   # WS_EX_TRANSPARENT
                continue
            cl = w.DWORD(0)
            if d.DwmGetWindowAttribute(h, 14, ctypes.byref(cl), 4) == 0 and cl.value:           # DWMWA_CLOAKED
                continue
            r = rect_of(h)
            if r.intersects(me) and not owned(h):
                out.append(r)
        return overlap_fraction(me, out)
    except Exception:
        return 0.0


class CoverWatch(QObject):
    """`PresentPlayback` 하나에 하나 — 가려지면 `hold("cover")`, 보이면 `unhold("cover")`."""

    def __init__(self, pb):
        super().__init__(pb)
        self.pb = pb
        self._n = 0
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.tick)

    def on(self) -> bool:
        try:
            return bool(self.pb.mw._photo_prefs().get(KEY, False))
        except Exception:
            return False

    def sync(self) -> None:
        """설정·차례가 바뀌었다 — 켜져 있고 동영상이면 재고, 아니면 멈추고 붙잡은 것을 푼다."""
        if self.on() and self.pb.path:
            if not self.timer.isActive():
                self.timer.start()
            return
        self.timer.stop()
        self._n = 0
        self.pb.unhold("cover")

    def tick(self) -> None:
        try:
            hwnd = int(self.pb.pres.winId())
        except RuntimeError:
            self.timer.stop()
            return
        if covered_fraction(hwnd) > COVER_FRAC:
            self._n += 1
            if self._n >= NEED:
                self.pb.hold("cover")
        else:
            self._n = 0
            self.pb.unhold("cover")


def add_menu(pres, check) -> None:
    """발표 창 보기 묶음('동영상 끝나면 다음 파일' 아래)의 체크 항목 — `check` 는 그 묶음의 항목 만들기."""
    pb = pres.__dict__.get("_polyvid_present")
    if pb is None:
        return

    def put(on):
        pb.mw._photo_prefs()[KEY] = bool(on)
        pb.cover.sync()

    a = check(tr("다른 창에 가려지면 동영상 멈춤"), pb.cover.on(), put,
              tr("다른 창이 이 화면을 절반 넘게 덮거나 최소화하면 동영상을 멈추고, 다시 보이면 이어서 재생합니다. 끄면 가려져도 계속 재생합니다."))
    a.setObjectName("pres_video_cover")
