# -*- coding: utf-8 -*-
"""발표 화면을 덮는 겹 — '화면 숨기기'(검은 화면)와 '타이틀'(발표 SOT §6.11, 261211-174·-175).

`PresCover` 는 창(발표 창·링크 겹) 전체를 덮고 키·마우스를 모두 먹는다. 아무 키·누름이면 닫히고, 닫은 그 키의 되풀이·놓음과
두 번째 누름까지 삼켜 발표로 새지 않게 한다(쪽이 넘어가지 않게)."""
from __future__ import annotations

import time

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

K = Qt.Key
BLACK_KEY, TITLE_KEY = K.Key_0, K.Key_1                       # Ctrl+0 · Ctrl+1 (사용자 결정)
_QUIET = {K.Key_Shift, K.Key_Control, K.Key_Alt, K.Key_AltGr, K.Key_Meta, K.Key_Super_L, K.Key_Super_R, K.Key_CapsLock,
          K.Key_NumLock, K.Key_ScrollLock, K.Key_unknown, K.Key_VolumeUp, K.Key_VolumeDown, K.Key_VolumeMute,
          K.Key_MediaPlay, K.Key_MediaStop, K.Key_MediaPause, K.Key_MediaTogglePlayPause, K.Key_MediaNext, K.Key_MediaPrevious}
_PRESS = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
_MOUSE = _PRESS + (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseMove, QEvent.Type.ContextMenu, QEvent.Type.Wheel)

# 261211-191(§6.11·§7): 겹 위 포인터 — 발표 포인터와 같은 모양에 튀지 않는 회색. 테두리(옅은 흰)는 회색 바탕에서 보이게
GRAY_POINTER = {"fill": "#8c8c8c", "border": "#a0ffffff"}
MOVE_PX = 12                                                   # 이만큼 옮겨야 '움직임' — 손 떨림·책상 진동은 아니다
MOVE_GAP_S = 0.5                                               # 이보다 띄엄띄엄이면 처음부터 다시 잰다


def is_key(e, key) -> bool:
    """`Ctrl+key` 인가(키패드 숫자도)."""
    return e.key() == key and (e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier) == Qt.KeyboardModifier.ControlModifier


class _Swallow(QObject):
    """겹을 닫은 입력의 나머지를 창에서 삼킨다 — 키: 되풀이·놓음까지, 마우스: 두 번 누르기 시간 동안의 누름."""

    def __init__(self, host, key=None):
        super().__init__(host)
        self.host, self.key, self._down = host, key, False
        host.installEventFilter(self)                          # 나중에 건 거르개가 먼저 — 동영상 거르개보다 앞
        if key is None:
            QTimer.singleShot(QApplication.doubleClickInterval(), self._timeout)

    def _timeout(self):
        if not self._down:                                     # 누른 채면 놓음까지
            self.done()

    def done(self):
        try:
            self.host.removeEventFilter(self)
        except RuntimeError:
            return
        self.deleteLater()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if self.key is None:
            if t in _PRESS:
                self._down = True
                return True
            if t == QEvent.Type.MouseButtonRelease and self._down:
                self.done()
                return True
            return False
        if t in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride, QEvent.Type.KeyRelease):
            if ev.key() == self.key and (ev.isAutoRepeat() or t == QEvent.Type.KeyRelease):
                if not ev.isAutoRepeat():
                    self.done()
                ev.accept()
                return True
            if t == QEvent.Type.KeyPress and not ev.isAutoRepeat():
                self.done()                                    # 놓음을 놓쳤다(창이 바뀜 등) — 새 키는 그대로 보낸다
        return False


class PresCover(QWidget):
    """창 전체를 덮는 겹. 바탕은 검정, 하위 클래스가 그림을 얹는다. 닫히면 `on_closed()` 한 번."""

    def __init__(self, host, on_closed=None):
        super().__init__(host)
        self.setObjectName("presCover")
        self.host, self._on_closed, self._open = host, on_closed, True
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self._from, self._moved_at = None, 0.0                 # 움직임을 재는 시작 자리(화면 좌표)·마지막 움직임 때
        self._ptr_timer = QTimer(self)
        self._ptr_timer.setSingleShot(True)
        self._ptr_timer.timeout.connect(lambda: self.setCursor(Qt.CursorShape.BlankCursor))
        self._back = host.focusWidget()
        host.installEventFilter(self)
        self.setGeometry(host.rect())
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def paintEvent(self, _e):
        QPainter(self).fillRect(self.rect(), QColor("#000000"))

    def nav(self, _step: int) -> bool:
        """화살표 — 겹이 쓰면 True(타이틀). 검은 화면에서는 '아무 키'."""
        return False

    def release(self) -> None:
        """놓을 것(재생기 등)."""

    def close_cover(self, key=None, mouse: bool = False) -> None:
        if not self._open:
            return
        self._open = False
        self.host.removeEventFilter(self)
        if key is not None or mouse:
            _Swallow(self.host, key)
        self.release()
        self.hide()
        back = self.host
        try:
            if self._back is not None and self._back.isVisible():
                back = self._back
        except RuntimeError:                                   # 그사이 지워진 위젯
            pass
        back.setFocus(Qt.FocusReason.OtherFocusReason)
        self.deleteLater()
        if self._on_closed is not None:
            self._on_closed()

    def _key(self, e) -> None:
        k = e.key()
        e.accept()
        if e.modifiers() & Qt.KeyboardModifier.AltModifier:
            if k == K.Key_F4:
                e.ignore()                                     # 종전대로 창 닫기 — 다른 Alt 조합은 먹기만(Alt+→ 가 발표로 새지 않게)
            return
        if k in _QUIET:
            return
        step = 1 if k in (K.Key_Right, K.Key_Down, K.Key_PageDown) else -1 if k in (K.Key_Left, K.Key_Up, K.Key_PageUp) else 0
        if step and self.nav(step):
            return
        if not e.isAutoRepeat():                               # Ctrl+0 을 누르고 있어도 바로 닫히지 않게
            self.close_cover(key=k)

    def _mouse_moved(self, at) -> None:
        now = time.monotonic()
        if self._from is None or now - self._moved_at > MOVE_GAP_S:
            self._from = at
        self._moved_at = now
        if (at - self._from).manhattanLength() < MOVE_PX:
            return
        self._from = at
        from viewer.widgets.presentation import POINTER_HIDE_MS, pointer_cursor
        if not self._ptr_timer.isActive():
            self.setCursor(pointer_cursor(GRAY_POINTER))
        self._ptr_timer.start(POINTER_HIDE_MS)

    def event(self, e):
        t = e.type()
        if t == QEvent.Type.ShortcutOverride:
            e.accept()                                         # 본 창·발표 창 단축키가 먼저 받지 않게
            return True
        if t == QEvent.Type.KeyPress:                          # Tab 도 — 포커스 옮기기보다 먼저
            self._key(e)
            return True
        if t in _MOUSE:
            e.accept()
            if t == QEvent.Type.MouseMove:
                self._mouse_moved(e.globalPosition())
            if t == QEvent.Type.MouseButtonRelease:            # 놓을 때 닫는다 — 놓음·우클릭 메뉴가 발표로 새지 않게
                self.close_cover(mouse=True)
            return True
        return super().event(e)

    def eventFilter(self, obj, ev):
        if obj is self.host and self._open:
            t = ev.type()
            if t == QEvent.Type.Resize:
                self.setGeometry(self.host.rect())
            elif t in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):   # 포커스가 창에 남아 있어도 겹이 받는다
                if t == QEvent.Type.KeyPress:
                    self._key(ev)
                    return ev.isAccepted()
                ev.accept()
                return True
        return False


class CoverControl(QObject):
    """발표 창의 겹 하나를 띄우고, 뜬 동안 멈출 것(동영상·본문 읽기·자동 넘김)을 다룬다."""
    changed = pyqtSignal()                                     # 겹이 떴다·닫혔다(261211-192 — 본 창 하단 안내)

    def __init__(self, pres):
        super().__init__(pres)
        self.pres, self.cover, self.title = pres, None, None   # title = pres_title.TitleControl(attach 가 건다)
        self._resume = []

    def active(self) -> bool:
        return self.cover is not None

    def key(self, e, host=None) -> bool:
        """발표 창·링크 겹의 keyPress — 우리 키면 True."""
        if is_key(e, BLACK_KEY):
            if not e.isAutoRepeat():
                self.show_black(host)
            return True
        if is_key(e, TITLE_KEY) and self.title is not None:
            if not e.isAutoRepeat():
                self.title.show_title(host=host)
            return True
        return False

    def show_black(self, host=None) -> None:
        self.put(lambda h, done: PresCover(h, done), host)

    def put(self, make, host=None) -> None:
        if self.cover is not None:
            return
        self._pause()
        self.pres._hide_topbar()
        self.cover = make(host or self.pres, self._closed)
        self.changed.emit()

    def close(self) -> None:
        if self.cover is not None:
            self._resume = []
            self.cover.close_cover()

    def _pause(self) -> None:
        """재생 중인 것만 멈추고 기억한다. 본문 읽기는 멈추고 다시 읽지 않는다."""
        self._resume = []
        pb = self.pres.__dict__.get("_polyvid_present")
        if pb is not None:                                     # 붙잡기 한 길(동영상 보기 SOT §4.24) — 다른 창에 가려 멈춘 것과 겹쳐도 맞다
            pb.hold("screen")
            self._resume.append(lambda: pb.unhold("screen"))
        from viewer import video_warm
        from viewer.widgets.media_overlay import MediaOverlay
        for ov in self.pres.findChildren(MediaOverlay):
            p = ov._player
            if p is not None and video_warm.hold(p):           # 소리 장치를 기다리던 중이어도(261211-188)
                self._resume.append(lambda o=ov, q=p: o._player is q and q.play())
        rt = getattr(self.pres, "_read_target", None)
        if rt is not None and rt._mine():
            rt.toggle()

    def _closed(self) -> None:
        self.cover = None
        for fn in self._resume:
            try:
                fn()
            except RuntimeError:                               # 그사이 닫힌 링크 겹
                pass
        self._resume = []
        self.pres._auto_restart()
        self.pres._apply_pointer()
        self.pres._ptr_timer.start()
        self.changed.emit()
