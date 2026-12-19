"""슬라이드쇼가 다른 창에 가려지면 동영상을 멈춘다 — 동영상 보기 SOT §4.24 (261211-173).

사용자 지시: *"동영상이 전체화면으로 있을 때 다른 화면이 앞으로 오면(뒤로 숨게될 경우) 영상을 지금과 같이 그냥 플레이하거나, 영상이 멈추도록 하는
마우스 옵션을 포함해"* — 결정 '실제로 절반 넘게 덮일 때'·'이어서 재생'. 기본 끔(계속 재생).

Win32 로 앞 창들의 자리만 읽는다(파일·디스크 없음). 켜져 있고 동영상 차례일 때만 `POLL_MS` 마다.

`StageCover`(261211-197, 발표 SOT §6.13) — 다른 프로그램의 **전체 화면**(PPT 슬라이드쇼 등)이 우리 전체 화면을 덮으면 영상·음악을 모두 멈추고,
다시 보이면 재생 중이던 것만 잇는다. 설정 없이 늘 한다. 보통 창이 덮는 것은 위 옵션(`CoverWatch`)만."""
from __future__ import annotations

import sys

from PyQt6.QtCore import QEvent, QObject, QRect, QTimer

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
                              (u.GetWindowThreadProcessId, [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
                              (u.MonitorFromWindow, [w.HWND, w.DWORD], w.HANDLE),
                              (u.GetMonitorInfoW, [w.HANDLE, ctypes.c_void_p], w.BOOL),
                              (u.GetLayeredWindowAttributes, [w.HWND, ctypes.c_void_p, ctypes.POINTER(w.BYTE), ctypes.POINTER(w.DWORD)], w.BOOL),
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


def foreign_full(hwnd: int) -> bool:
    """다른 프로그램의 창이 `hwnd` 앞에서 그 모니터를 다 덮고 있나(전체 화면). 작업 표시줄을 남긴 최대화 창은 아니다.
    세지 않는 창: 우리 프로세스 · 숨은 창 · 마우스를 통과시키거나 활성화되지 않는 겹 창(녹화·성능 표시) · 완전히 투명한 창."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import os
        u, d, ctypes, w = _win32()
        if not u.IsWindow(hwnd):
            return False

        class MI(ctypes.Structure):
            _fields_ = [("cb", w.DWORD), ("mon", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
        mi = MI()
        mi.cb = ctypes.sizeof(MI)
        if not u.GetMonitorInfoW(u.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):   # 최소화된 창이면 그 전 자리의 모니터
            return False
        m, h, me = mi.mon, hwnd, os.getpid()
        for _ in range(2000):
            h = u.GetWindow(h, 3)                                   # 바로 앞 창
            if not h:
                return False
            if not u.IsWindowVisible(h) or u.IsIconic(h):
                continue
            rc = w.RECT()
            if not u.GetWindowRect(h, ctypes.byref(rc)) or rc.left > m.left or rc.top > m.top or rc.right < m.right or rc.bottom < m.bottom:
                continue
            ex = u.GetWindowLongW(h, -20)
            if ex & 0x08000020:                                     # WS_EX_NOACTIVATE | WS_EX_TRANSPARENT
                continue
            pid = w.DWORD(0)
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value == me:
                continue
            cl = w.DWORD(0)
            if d.DwmGetWindowAttribute(h, 14, ctypes.byref(cl), 4) == 0 and cl.value:
                continue
            al, fl = w.BYTE(255), w.DWORD(0)
            if ex & 0x80000 and u.GetLayeredWindowAttributes(h, None, ctypes.byref(al), ctypes.byref(fl)) and fl.value & 2 and al.value == 0:
                continue
            if d.DwmGetWindowAttribute(h, 9, ctypes.byref(rc), ctypes.sizeof(rc)) == 0 and (
                    rc.left > m.left or rc.top > m.top or rc.right < m.right or rc.bottom < m.bottom):
                continue                                            # 최대화 창은 GetWindowRect 가 화면 밖까지 나간다 — 보이는 자리로 다시
            return True
        return False
    except Exception:
        return False


FULL_POLL_MS = 300


class StageCover(QObject):
    """전체 화면 창(발표 창·타이틀만의 창·본문에서 연 링크 겹) 하나에 하나 — 보이는 동안만 잰다."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.covered, self._n = win, False, 0
        self._held, self._later = [], []                            # 멈춘 (재생기, 겹) · 다시 보일 때 할 일
        self.timer = QTimer(self)
        self.timer.setInterval(FULL_POLL_MS)
        self.timer.timeout.connect(self.tick)
        win.installEventFilter(self)

    def eventFilter(self, _o, ev):
        t = ev.type()
        if t == QEvent.Type.Show:
            self.timer.start()
        elif t == QEvent.Type.Hide and not ev.spontaneous():
            self.timer.stop()
        return False

    def tick(self) -> None:
        if foreign_full(int(self.win.winId())):
            self._n += 1
            if self._n >= NEED:
                self.covered = True
                self._hold()                                        # 되풀이 — 덮인 동안 새로 틀린 것도
        else:
            self._n = 0
            if self.covered:
                self.covered = False
                self._release()

    def defer(self, fn) -> bool:
        """덮여 있으면 `fn` 을 다시 보일 때로 미루고 True(타이틀 남은 시간 0:00)."""
        if self.covered:
            self._later.append(fn)
        return self.covered

    def _overlays(self) -> list:
        from viewer.widgets.media_overlay import MediaOverlay
        return [self.win] if isinstance(self.win, MediaOverlay) else self.win.findChildren(MediaOverlay)

    def _cover(self):
        return getattr(getattr(self.win, "_covers", None), "cover", None)

    def _hold(self) -> None:
        from viewer import video_warm
        pb = self.win.__dict__.get("_polyvid_present")
        if pb is not None:
            pb.hold("full")
        for o in self._overlays() + [self._cover()]:
            for p in (getattr(o, "_player", None), getattr(o, "_music", None)):
                if p is not None and video_warm.hold(p):
                    self._held.append((p, o))
        rt = getattr(self.win, "_read_target", None)
        if rt is not None and rt._mine():
            rt.toggle()                                             # 본문 읽기는 멈추고 저절로 다시 읽지 않는다(발표 SOT §6.11 과 같게)

    def _release(self) -> None:
        pb = self.win.__dict__.get("_polyvid_present")
        if pb is not None:
            pb.unhold("full")
        held, self._held = self._held, []
        c = self._cover()
        for p, o in held:
            if p is not getattr(o, "_player", None) and p is not getattr(o, "_music", None):
                continue                                            # 그사이 놓은 재생기
            if c is not None and o is not c:                        # 링크 겹 위에 타이틀·검은 화면 — 그것이 닫힐 때
                self.win._covers._resume.append(p.play)
            else:
                p.play()
        later, self._later = self._later, []
        for fn in later:
            fn()
        fn = getattr(self.win, "_auto_restart", None)
        if fn is not None:
            fn()


def follow(win) -> None:
    win._stage_cover = StageCover(win)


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
              tr("다른 창이 이 화면을 절반 넘게 덮거나 최소화하면 동영상을 멈추고, 다시 보이면 이어서 재생합니다. 끄면 가려져도 계속 재생합니다(다른 프로그램의 전체 화면이 덮으면 늘 멈춥니다)."))
    a.setObjectName("pres_video_cover")
