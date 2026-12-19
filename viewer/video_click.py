"""동영상 누름 세 칸과 영상 위 둥근 단추 — 본문·슬라이드쇼 공용 (동영상 보기 SOT §4.4·§4.23, 261211-169·-172).

사용자 지시(-169): *"유튜브나 브레이브 처럼 동영상모드 본화면이나 전체모드에서는 마우스로 가운데 클릭시 동영상 재생/정지로 토글되도록 해.
오른 쪽 부분을 누르면 10초 전진, 왼쪽 부분이면 10초 후진을 표시 및 실행하고, 해당부분을 마우스로 누르고 있으면 빠르게 전진, 후진하도록 해
(전체화면에서 다른 파일로 넘어가지 않도록 해)"* — 결정 '세 칸, 한 번 클릭'.

- 영상 자리를 폭으로 셋: 왼쪽 1/3 = `SEEK_CLICK_S`초 뒤로 · 가운데 = 재생/멈춤 · 오른쪽 1/3 = `SEEK_CLICK_S`초 앞으로(`zone`).
- 좌우를 `HOLD_MS` 넘게 누르고 있으면 놓을 때까지 `FAST_TICK_MS` 마다 `FAST_STEP_MS` 씩 — 10배 빠르기로 감기·되감기.
- 끌었으면(`MOVE_TOL` 넘게) 아무것도 하지 않는다 — 본문 끌기 이동은 그대로.
- 두 번 누름: Qt 는 누름·놓음·두 번 누름·놓음 — 두 번째도 한 번 누름처럼 센다(좌우 = 20초, 가운데 = 두 번 뒤집어 그대로).
  본문 가운데 두 번 누름은 보기에도 넘겨 쪽 맞춤(§4.4 '두 번 클릭 = 쪽 맞춤')이 그대로 된다.
- 둥근 단추(`Controls`, 261211-172): 그림일 뿐 마우스를 통과시킨다 — 누름은 위 세 칸이 받는다(원은 늘 자기 칸 안, `circles`).
  영상 위에서 움직이면 보이고(`wake`) `CTRL_HIDE_MS` 뒤 숨는다(멈춤이어도). 아직 재생하지 않은 첫 화면(`idle`)에서는 계속.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from viewer.i18n import tr

SEEK_CLICK_S = 10                  # 바꾸면 아이콘 `seek_back10`·`seek_fwd10` 의 숫자도 함께
HOLD_MS = 500
FAST_TICK_MS = 100
FAST_STEP_MS = 1000
MOVE_TOL = 6
HINT_MS = 700                      # 누른 단추가 밝은 동안 · 재생을 시작한 뒤 겹이 남는 동안
CTRL_HIDE_MS = 3000                # 움직임이 없으면 숨기기까지(재생·멈춤 모두)
CTRL_MAX = 100                     # 가운데 원 지름의 위끝(px) — 261211-200: 비율·위끝·아래끝 모두 처음(1/4·1/5·150·34)의 2/3
CTRL_H, CTRL_W = 1.0 / 6.0, 2.0 / 15.0   # 가운데 원 지름 = 영상 높이·폭의 이 비율 가운데 작은 값
CTRL_MIN = 34 * 2.0 / 3.0          # 가운데 원이 이보다 작아지는 자리에는 그리지 않는다(나타나는 영상 크기는 종전과 같다)
ICON_MIN = 13                      # 안쪽 그림의 아래끝(px) — '10' 을 읽을 수 있게(원의 86% 는 넘지 않는다)
SIDE_FRAC = 2.0 / 3.0
DIM_ALPHA = 70


def zone(x: float, left: float, width: float) -> int:
    """-1 왼쪽 1/3 · 0 가운데 · 1 오른쪽 1/3."""
    if width <= 0:
        return 0
    f = (float(x) - float(left)) / float(width)
    return -1 if f < 1.0 / 3.0 else (1 if f >= 2.0 / 3.0 else 0)


def circles(w: float, h: float) -> dict:
    """{-1·0·1: QRectF} — 영상 자리(w×h) 안 원 셋. 좌우 원은 좌우 1/3 칸 안, 가운데 원은 가운데 칸 안. 좁으면 {}."""
    d = min(h * CTRL_H, w * CTRL_W, CTRL_MAX)
    if d < CTRL_MIN - 1e-6:
        return {}
    sd = d * SIDE_FRAC
    gap = max(2.0, w * 0.02)
    cy = h / 2.0
    lx = max(sd / 2.0 + 2, w / 3.0 - gap - sd / 2.0)
    return {-1: QRectF(lx - sd / 2.0, cy - sd / 2.0, sd, sd),
            0: QRectF((w - d) / 2.0, cy - d / 2.0, d, d),
            1: QRectF(w - lx - sd / 2.0, cy - sd / 2.0, sd, sd)}


def icon_px(z: int, d: float) -> int:
    """지름 d 인 원 안쪽 그림의 한 변(px)."""
    return int(round(max(d * (0.46 if z == 0 else 0.58), min(ICON_MIN, d * 0.86))))


class Controls(QWidget):
    """영상 자리를 덮는 겹 하나 — 어둡게 + 원 셋(`polyvidControls`). 마우스를 통과시킨다."""

    def __init__(self, host):
        super().__init__(host)
        self.setObjectName("polyvidControls")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.is_playing = False
        self.dim = True
        self.lit = None                 # 밝게 할 칸(-1·0·1)
        self.only = None                # 누르고 있는 동안 그 칸 원만
        self.hide()

    def shown(self) -> list:
        """지금 그리는 원의 칸들."""
        c = circles(self.width(), self.height())
        return [z for z in c if self.only is None or z == self.only]

    def icon_name(self, z: int) -> str:
        return ("pause" if self.is_playing else "play_solid") if z == 0 else ("seek_back10" if z < 0 else "seek_fwd10")

    def paintEvent(self, _e):
        from viewer.widgets.icons import themed_icon
        cs = circles(self.width(), self.height())
        if not cs:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.dim and self.only is None:
            p.fillRect(self.rect(), QColor(0, 0, 0, DIM_ALPHA))
        dpr = self.devicePixelRatioF()
        for z in self.shown():
            r = cs[z]
            lit = self.lit == z or self.only == z
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            g.setColorAt(0.0, QColor(110, 114, 120, 165) if lit else QColor(58, 60, 66, 135))
            g.setColorAt(1.0, QColor(70, 74, 80, 165) if lit else QColor(22, 23, 27, 135))
            p.setBrush(g)
            p.setPen(QPen(QColor(255, 255, 255, 150 if lit else 80), 1.2))
            p.drawEllipse(r)
            n = icon_px(z, r.width())
            pm = themed_icon(self.icon_name(z), True, n, dpr=dpr).pixmap(QSize(n, n), dpr)
            p.drawPixmap(QPointF(r.center().x() - n / 2.0, r.center().y() - n / 2.0), pm)
        if self.only in cs:
            r = cs[self.only]
            f = p.font()
            f.setPixelSize(15)
            f.setBold(True)
            p.setFont(f)
            t = tr("빠르게")
            tw = p.fontMetrics().horizontalAdvance(t) + 20
            b = QRectF(r.center().x() - tw / 2.0, r.bottom() + 8, tw, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(b, 13, 13)
            p.setPen(QColor(255, 255, 255))
            p.drawText(b, int(Qt.AlignmentFlag.AlignCenter), t)
        p.end()


class ClickZones(QObject):
    """누름 세 칸 + 둥근 단추 — `host`(겹을 띄우는 위젯)·`rect_fn()`(host 좌표의 영상 자리, None 이면 쉼)·`toggle()`·`seek(ms)`·`playing()`.
    `idle()` — 아직 재생하지 않은 첫 화면(계속 보임) · `blocked()` — 겹을 띄우지 않을 때(자막 고침·클라우드 안내)."""

    def __init__(self, parent, host, rect_fn, toggle, seek, playing, idle=None, blocked=None):
        super().__init__(parent)
        self.host, self.rect_fn = host, rect_fn
        self._toggle, self._seek, self._playing = toggle, seek, playing
        self._idle = idle or (lambda: False)
        self._blocked = blocked or (lambda: False)
        self._press = None              # (QPoint, zone)
        self._moved = False
        self._last = None               # 마지막 마우스 자리 — 같은 자리 되풀이는 움직임이 아니다
        self.fast = 0                   # 누르고 있어 빠르게 가는 쪽(-1·1) — 0 = 아님
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.timeout.connect(self._start_fast)
        self._tick = QTimer(self)
        self._tick.setInterval(FAST_TICK_MS)
        self._tick.timeout.connect(self._fast_step)
        self._ctl = None
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.timeout.connect(self._timeout)
        self._unlit = QTimer(self)
        self._unlit.setSingleShot(True)
        self._unlit.timeout.connect(self._unlight)

    # ── 둥근 단추(§4.23) ──
    @property
    def ctl(self):
        """겹 — 처음 쓸 때 만든다. 생성자에서 만들면 host 의 ChildAdded 가 본문 이벤트 거르개로 돌아와 이 개체를 끝없이 다시 만든다."""
        if self._ctl is None:
            self._ctl = Controls(self.host)
        return self._ctl

    def _show(self, ms: int) -> None:
        r = self.rect_fn()
        if r is None or self._blocked():
            self.hide()
            return
        c = self.ctl
        c.setGeometry(QRect(r))
        c.is_playing = bool(self._playing())
        c.dim = not self._idle()
        c.only = self.fast or None
        c.show()
        c.raise_()
        c.update()
        self._hide.start(ms)

    def wake(self, pos=None) -> None:
        """영상 위에서 마우스가 움직였다 — 보이고 숨김을 다시 잰다. 끄는 중이면 아무것도 안 함."""
        if pos is not None:
            p = (int(pos.x()), int(pos.y()))
            if p == self._last:
                return
            self._last = p
            if self._zone_at(pos) is None:
                return
        if self.fast or self._moved:
            return
        self._show(CTRL_HIDE_MS)

    def sync(self) -> None:
        """재생 상태·자리가 바뀌었다 — 보이는 겹을 맞추고, 첫 화면이면 띄운다."""
        r = self.rect_fn()
        if r is None or self._blocked():
            self.hide()
            return
        if self._idle() and not self.ctl.isVisible():
            self._show(CTRL_HIDE_MS)
        elif self.ctl.isVisible():
            self.ctl.setGeometry(QRect(r))
            self.ctl.is_playing = bool(self._playing())
            self.ctl.dim = not self._idle()
            self.ctl.raise_()
            self.ctl.update()

    def hide(self) -> None:
        self._hide.stop()
        if self._ctl is None:
            return
        self.ctl.lit = self.ctl.only = None
        self.ctl.hide()

    def _timeout(self) -> None:
        if self.fast:
            return
        if self._idle() and self.rect_fn() is not None and not self._blocked():
            return                                # 첫 화면 — 계속 보인다(재생을 시작하면 sync·누름이 다시 잰다)
        self.hide()

    def _unlight(self) -> None:
        self.ctl.lit = None
        self.ctl.update()

    def _light(self, z: int) -> None:
        self.ctl.lit = z
        self._show(HINT_MS if z == 0 and self._playing() else CTRL_HIDE_MS)
        self._unlit.start(HINT_MS)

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
        self.cancel()
        if fast:
            self._show(HINT_MS)
            return True
        if moved:
            return True
        if z == 0:
            self._toggle()
        else:
            self._seek(z * SEEK_CLICK_S * 1000)
        self._light(z)
        return True

    def cancel(self) -> None:
        self._press = None
        self._moved = False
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
        self._show(CTRL_HIDE_MS)
