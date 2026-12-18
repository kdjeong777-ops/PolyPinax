"""동영상 누름 세 칸 — 본문·슬라이드쇼 공용 (동영상 보기 SOT §4.4, 261211-169).

사용자 지시: *"유튜브나 브레이브 처럼 동영상모드 본화면이나 전체모드에서는 마우스로 가운데 클릭시 동영상 재생/정지로 토글되도록 해.
오른 쪽 부분을 누르면 10초 전진, 왼쪽 부분이면 10초 후진을 표시 및 실행하고, 해당부분을 마우스로 누르고 있으면 빠르게 전진, 후진하도록 해
(전체화면에서 다른 파일로 넘어가지 않도록 해)"* — 결정 '세 칸, 한 번 클릭'.

- 영상 자리를 폭으로 셋: 왼쪽 1/3 = `SEEK_CLICK_S`초 뒤로 · 가운데 = 재생/멈춤 · 오른쪽 1/3 = `SEEK_CLICK_S`초 앞으로(`zone`).
- 좌우를 `HOLD_MS` 넘게 누르고 있으면 놓을 때까지 `FAST_TICK_MS` 마다 `FAST_STEP_MS` 씩 — 10배 빠르기로 감기·되감기.
- 누른 자리에 겹침 표시(`polyvidClickHint` — 아이콘 + 글, 금지 글리프 없음 디자인 SOT §4.8)가 `HINT_MS` 동안.
- 끌었으면(`MOVE_TOL` 넘게) 아무것도 하지 않는다 — 본문 끌기 이동은 그대로.
- 두 번 누름: Qt 는 누름·놓음·두 번 누름·놓음 — 두 번째도 한 번 누름처럼 센다(좌우 = 20초, 가운데 = 두 번 뒤집어 그대로).
  본문 가운데 두 번 누름은 보기에도 넘겨 쪽 맞춤(§4.4 '두 번 클릭 = 쪽 맞춤')이 그대로 된다.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, QPoint, QSize, Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget

from viewer.i18n import tr

SEEK_CLICK_S = 10
HOLD_MS = 500
FAST_TICK_MS = 100
FAST_STEP_MS = 1000
MOVE_TOL = 6
HINT_MS = 700


def zone(x: float, left: float, width: float) -> int:
    """-1 왼쪽 1/3 · 0 가운데 · 1 오른쪽 1/3."""
    if width <= 0:
        return 0
    f = (float(x) - float(left)) / float(width)
    return -1 if f < 1.0 / 3.0 else (1 if f >= 2.0 / 3.0 else 0)


class _Hint(QWidget):
    def __init__(self, host):
        super().__init__(host)
        self.setObjectName("polyvidClickHint")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("#polyvidClickHint{background:rgba(0,0,0,150);border-radius:22px;}"
                           "QLabel{color:#fff;font-size:15px;font-weight:600;background:transparent;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 16, 8)
        lay.setSpacing(4)
        self.icons = [QLabel(self), QLabel(self)]
        self.text = QLabel(self)
        self.text.setObjectName("polyvidClickHintText")
        lay.addWidget(self.icons[0])
        lay.addWidget(self.icons[1])
        lay.addWidget(self.text)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_at(self, icon: str, n: int, text: str, cx: int, cy: int, stay: bool = False) -> None:
        from viewer.widgets.icons import themed_icon
        pm = themed_icon(icon, True, 22, dpr=2.0).pixmap(QSize(22, 22))
        for k, lab in enumerate(self.icons):
            lab.setPixmap(pm)
            lab.setVisible(k < n)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        self.adjustSize()
        host = self.parentWidget()
        x = max(0, min(host.width() - self.width(), cx - self.width() // 2))
        y = max(0, min(host.height() - self.height(), cy - self.height() // 2))
        self.move(x, y)
        self.show()
        self.raise_()
        if stay:
            self.timer.stop()
        else:
            self.timer.start(HINT_MS)


class ClickZones(QObject):
    """누름 세 칸 — `host`(겹침 표시를 띄우는 위젯)·`rect_fn()`(host 좌표의 영상 자리, None 이면 쉼)·`toggle()`·`seek(ms)`·`playing()`."""

    def __init__(self, parent, host, rect_fn, toggle, seek, playing):
        super().__init__(parent)
        self.host, self.rect_fn = host, rect_fn
        self._toggle, self._seek, self._playing = toggle, seek, playing
        self._press = None              # (QPoint, zone)
        self._moved = False
        self.fast = 0                   # 누르고 있어 빠르게 가는 쪽(-1·1) — 0 = 아님
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.timeout.connect(self._start_fast)
        self._tick = QTimer(self)
        self._tick.setInterval(FAST_TICK_MS)
        self._tick.timeout.connect(self._fast_step)
        self._hint = None

    # ── 표시 ──
    def hint(self):
        if self._hint is None:
            self._hint = _Hint(self.host)
        return self._hint

    def _show(self, z: int, stay: bool = False) -> None:
        r = self.rect_fn()
        if r is None:
            return
        cx = int(r.left() + r.width() * (z + 1) / 3.0 + r.width() / 6.0)
        cy = int(r.top() + r.height() / 2.0)
        if z == 0:
            icon, n, text = ("play_line" if self._playing() else "pause"), 1, ""
        elif self.fast:
            icon, n, text = ("chevron_left" if z < 0 else "chevron_right"), 2, tr("빠르게")
        else:
            icon, n = ("chevron_left" if z < 0 else "chevron_right"), 1
            text = tr("{n}초").format(n=SEEK_CLICK_S)
        self.hint().show_at(icon, n, text, cx, cy, stay)

    # ── 누름 ──
    def _zone_at(self, pos):
        r = self.rect_fn()
        if r is None or r.width() <= 0 or not r.contains(QPoint(int(pos.x()), int(pos.y()))):
            return None
        return zone(pos.x(), r.left(), r.width())

    def press(self, pos) -> bool:
        """누름(두 번 누름도) — 영상 자리 안이면 True(받음)."""
        z = self._zone_at(pos)
        self.cancel()
        if z is None:
            return False
        self._press = (QPoint(int(pos.x()), int(pos.y())), z)
        self._moved = False
        if z:
            self._hold.start(HOLD_MS)
        return True

    def move(self, pos) -> None:
        if self._press is None or self._moved or self.fast:
            return
        p0 = self._press[0]
        if abs(pos.x() - p0.x()) + abs(pos.y() - p0.y()) > MOVE_TOL:
            self._moved = True
            self._hold.stop()

    def release(self, pos) -> bool:
        """놓음 — 누름을 받았으면 True. 끌지 않았고 빠르게 가던 것도 아니면 그 칸의 일을 한다."""
        if self._press is None:
            return False
        z = self._press[1]
        fast, moved = self.fast, self._moved
        self._press = None
        self._hold.stop()
        self._tick.stop()
        self.fast = 0
        if fast:
            if self._hint is not None:
                self._hint.timer.start(HINT_MS // 2)
            return True
        if moved:
            return True
        if z == 0:
            self._toggle()
        else:
            self._seek(z * SEEK_CLICK_S * 1000)
        self._show(z)
        return True

    def cancel(self) -> None:
        self._press = None
        self._hold.stop()
        self._tick.stop()
        self.fast = 0

    def _start_fast(self) -> None:
        if self._press is None or self._moved or not self._press[1]:
            return
        self.fast = self._press[1]
        self._fast_step()
        self._tick.start()

    def _fast_step(self) -> None:
        if not self.fast:
            self._tick.stop()
            return
        self._seek(self.fast * FAST_STEP_MS)
        self._show(self.fast, stay=True)
