# -*- coding: utf-8 -*-
"""모니터 꺼짐·절전 막기 한 곳 — 발표 SOT §3.2(전체 화면)·응답성 SOT §4.10(일괄 작업), 261211-186.

Windows 의 이 값(`SetThreadExecutionState`)은 **부른 스레드마다 하나**라, 스레드마다 건 까닭들을 모아 합친 값을 건다 —
하나가 끝나도 남은 까닭의 값은 풀리지 않는다. 거는 것과 푸는 것은 같은 스레드에서 한다. 프로세스가 끝나면 Windows 가 스스로 푼다."""
from __future__ import annotations

import sys
import threading

from PyQt6.QtCore import QEvent, QObject

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002
_mine = threading.local()                                      # .holds — 까닭 → 화면도 켜 두나


def _set_state(flags: int) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))
    except Exception:                                          # noqa: BLE001 — 못 막아도 하던 일은 된다
        pass


def hold(key, display: bool = False) -> None:
    """`key` 때문에 절전을 막는다(`display` 면 모니터 꺼짐도). 같은 `key` 로 다시 불러도 하나."""
    h = _mine.__dict__.setdefault("holds", {})
    if h.get(key) is not bool(display):
        h[key] = bool(display)
        _apply(h)


def release(key) -> None:
    h = _mine.__dict__.setdefault("holds", {})
    if h.pop(key, None) is not None:
        _apply(h)


def _apply(h: dict) -> None:
    _set_state(_ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if h else 0) | (_ES_DISPLAY_REQUIRED if any(h.values()) else 0))


class _Follow(QObject):
    def __init__(self, w):
        super().__init__(w)
        self._key = key = object()
        w.installEventFilter(self)
        w.destroyed.connect(lambda *_a: release(key))          # 닫히지 않고 지워져도

    def eventFilter(self, w, ev):
        t = ev.type()
        if t == QEvent.Type.Hide:
            release(self._key)
        elif t in (QEvent.Type.Show, QEvent.Type.WindowStateChange):
            if w.isMinimized() or (t == QEvent.Type.WindowStateChange and not w.isVisible()):
                release(self._key)
            else:
                hold(self._key, True)
        return False


def follow(w) -> None:
    """창 `w` 가 보이는 동안(최소화 빼고) 모니터와 시스템을 깨워 둔다."""
    _Follow(w)
