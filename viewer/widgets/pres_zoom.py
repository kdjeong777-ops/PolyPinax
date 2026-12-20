# -*- coding: utf-8 -*-
"""발표 중 일부분 확대 — Ctrl+휠·끌어서 이동·Esc 원래 크기 (발표 SOT §4.3, 261211-209).

`PresZoom` 이 배율·자리를 갖고, `_ZoomLayer` 가 쪽 맞춤 그림을 늘려 그린 위에 배경에서 다시 그린 또렷한 조각을 얹는다.
좌표는 둘뿐이다: **맞춤 좌표**(확대하지 않은 화면 — 선·지우개·반쪽 판정)와 **화면 좌표**(확대까지 — 밑줄·풍선·패널)."""
from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap, QTransform
from PyQt6.QtWidgets import QLabel, QWidget

from viewer.i18n import tr

ZOOM_STEP = 1.15            # 휠 한 칸(120) — 본문 확대와 같은 배수(입력 SOT §2.3 규칙 7)
ZOOM_MAX = 8.0
ZOOM_IDLE_MS = 120          # 확대·이동이 이만큼 멈추면 또렷하게 다시 그린다
ZOOM_TAIL_MS = 250          # Ctrl 을 뗀 뒤 남은 휠(관성·이어 굴린 칸)을 버리는 틈
ZOOM_HINT_MS = 1200
ZOOM_MARGIN = 0.15          # 보이는 곳 둘레로 더 그려 두는 몫 — 조금 옮길 때 흐려지지 않게


class _ZoomLayer(QWidget):
    """확대한 그림 — 라벨 위, 그리기 오버레이 아래. 확대하지 않으면 숨는다."""

    def __init__(self, zoom, owner):
        super().__init__(owner)
        self._zoom = zoom
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.hide()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000"))
        self._zoom.paint(p)
        p.end()


class PresZoom(QObject):
    _ready = pyqtSignal(int, object)                           # 배경 스레드 → 메인: (부탁 번호, 조각 | None)

    def __init__(self, owner):
        super().__init__(owner)
        self._o = owner
        self.z, self.tx, self.ty = 1.0, 0.0, 0.0               # 화면 = 맞춤 × z + (tx, ty)
        self.hand = True                                       # 끌기 = 옮기기. 펜·지우개를 고르면 거짓(그리기 먼저)
        self._key = None
        self._fit = {}                                         # {쪽: (쪽 pt → 맞춤 px, 보이는 사각형)} — 확대 전 `_page_xf`
        self._pan_from = None
        self._ctrl_ms = -1e18
        self._parts, self._todo, self._token = [], [], 0       # 또렷한 조각들 · 아직 부탁하지 않은 것 · 부탁 번호
        self._painter = None
        self._closed = False
        self._ready.connect(self._on_ready)
        self.layer = _ZoomLayer(self, owner)
        self._hint = QLabel(owner)
        self._hint.setObjectName("pres_zoom_hint")
        self._hint.setStyleSheet("background:rgba(0,0,0,0.6);color:#fff;font-size:18px;padding:6px 12px;border-radius:8px;")
        self._hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._hint.hide()
        self._idle = self._timer(ZOOM_IDLE_MS, self._sharpen)
        self._hint_timer = self._timer(ZOOM_HINT_MS, self._hint.hide)

    def _timer(self, ms, slot):
        t = QTimer(self)
        t.setSingleShot(True)
        t.setInterval(ms)
        t.timeout.connect(slot)
        return t

    # ── 상태 ──
    @property
    def active(self) -> bool:
        return self.z > 1.0

    def allowed(self) -> bool:
        o = self._o
        return not (o._armed or o._is_video_now() or o._covers.active() or o._timer_ctl.state == o._timer_ctl.STANDBY
                    or o._label.pixmap().isNull())

    def view(self) -> QTransform:
        """맞춤 좌표 → 화면 좌표."""
        return QTransform(self.z, 0.0, 0.0, self.z, self.tx, self.ty)

    def to_fit(self, pos):
        """화면 좌표 → 맞춤 좌표. 확대 중이 아니면 받은 점 그대로(정수)."""
        return QPointF((pos.x() - self.tx) / self.z, (pos.y() - self.ty) / self.z) if self.active else pos

    def fit_xf(self, page0):
        return self._fit.get(int(page0))

    def _area(self) -> tuple:
        """그림이 놓이는 칸(핀 고정 패널 자리는 뺀 창) 크기."""
        o = self._o
        return max(1, o.width() - o._side_reserve()), max(1, o.height())

    def _base_rect(self) -> QRectF:
        """쪽 맞춤 그림이 놓인 자리 — 라벨은 그림을 가운데에 둔다(`_current_pixmap_fit` 과 같은 식)."""
        sw, sh = self._area()
        pm = self._o._label.pixmap()
        return QRectF((sw - pm.width()) // 2, (sh - pm.height()) // 2, pm.width(), pm.height())

    # ── 렌더 뒤 ──
    def rebase(self) -> None:
        """발표 창이 렌더를 마쳤다 — 보이는 것이 바뀌었으면 원래 크기로(§4.3 '돌아가는 곳은 한 곳'), 같으면 확대를 지킨다."""
        o = self._o
        key = (str(o._path), o._page, o._split_half, o._page_is_split(), o._dual_mode, o._facing, o._fill_screen, o._armed, self._area())
        if self._key is not None and key[0] != self._key[0]:
            self._drop_painter()                               # 앞 파일을 쥐고 있지 않게
        self._fit = dict(o._page_xf)
        if key != self._key or not self.allowed():
            self._key = key
            self._home()
            return
        self._parts = []                                       # 같은 화면을 다시 그렸다(바탕색·사진 해독 끝) — 조각은 옛 그림이다
        if self.active:
            self._apply()

    def _home(self) -> None:
        """배율을 1 로(그리기만 — 다시 렌더하지 않는다)."""
        was = self.active
        self.z, self.tx, self.ty, self.hand, self._pan_from = 1.0, 0.0, 0.0, True, None
        self._parts, self._todo = [], []
        self._token += 1                                       # 오는 중인 조각은 버린다
        self._idle.stop()
        self._hint.hide()
        self.layer.hide()
        if was:
            self._o._auto_restart()                            # 확대하는 동안 쉬었다 — 간격을 처음부터(§6.9)

    def reset(self) -> bool:
        """원래 크기로 — 확대 중이었으면 참."""
        if not self.active:
            return False
        dragging = self._pan_from is not None
        self._home()
        if dragging:
            self._o._apply_pointer()
        self._sync()
        return True

    def _apply(self) -> None:
        """배율·자리가 바뀌었다 — 겹·좌표를 맞추고 잠시 뒤 또렷하게."""
        sw, sh = self._area()
        r = self._base_rect()
        for ax, n, lo, size in (("tx", sw, r.x(), r.width()), ("ty", sh, r.y(), r.height())):
            t, big = getattr(self, ax), self.z * size
            # 그림이 칸보다 작으면 가운데, 크면 빈 곳이 생기지 않게
            t = (n - big) / 2.0 - self.z * lo if big <= n else max(n - self.z * (lo + size), min(-self.z * lo, t))
            setattr(self, ax, t)
        if self.layer.size().width() != sw or self.layer.size().height() != sh:
            self.layer.setGeometry(0, 0, sw, sh)
        self.layer.stackUnder(self._o._draw_overlay)
        self.layer.show()
        self._sync()
        self._idle.start()

    def _sync(self) -> None:
        o = self._o
        if self.active:
            v, box = self.view(), QRectF(0, 0, *self._area())
            o._page_xf = {p: (t * v, v.mapRect(c).intersected(box)) for p, (t, c) in self._fit.items()}
        else:
            o._page_xf = dict(self._fit)
        o._vocab_hover(None)
        self.layer.update()
        o._draw_overlay.update()

    # ── 입력 ──
    def wheel(self, e) -> None:
        from viewer.wheel_latch import wheel_dy
        self._ctrl_ms = self._when(e)
        dy = wheel_dy(e)
        if dy and self._pan_from is None and self._o._cur_stroke is None and self.allowed():
            self.zoom_at(e.position(), ZOOM_STEP ** (dy / 120.0))

    @staticmethod
    def _when(e) -> float:
        """굴린 때(ms) — 처리한 때가 아니라 이벤트 시각으로 잰다. 느린 PC 에서 앞 칸을 그리느라 늦어도 틈으로 세지 않게."""
        try:
            ts = float(e.timestamp())
        except Exception:                                      # noqa: BLE001
            ts = 0.0
        return ts if ts > 0 else time.monotonic() * 1000.0

    def eat_tail(self, e) -> bool:
        """Ctrl 을 막 뗀 휠 — 멈출 때까지 버린다(쪽이 넘어가지 않게)."""
        now = self._when(e)
        if not 0 <= now - self._ctrl_ms < ZOOM_TAIL_MS:
            return False
        self._ctrl_ms = now
        return True

    def zoom_at(self, pos, factor: float) -> None:
        """`pos`(화면 좌표)가 가리키는 곳을 그 자리에 두고 `factor` 배."""
        z = max(1.0, min(ZOOM_MAX, self.z * factor))
        if z < 1.005:                                          # 축소 끝 — 나눗셈 찌꺼기로 1 보다 조금 큰 값이 남지 않게
            self.reset()
            return
        if z == self.z:
            self._show_hint()
            return
        if not self.active:
            self.hand = True                                   # 확대 전에 고른 펜·지우개는 세지 않는다 — 늘 옮기기로 시작(261211-228)
        k = z / self.z
        self.tx, self.ty = pos.x() - (pos.x() - self.tx) * k, pos.y() - (pos.y() - self.ty) * k
        self.z = z
        self._apply()
        self._show_hint()

    def press(self, pos) -> bool:
        """왼쪽 단추 누름 — 옮기기가 맡으면 참(끌지 않고 놓으면 넘김은 종전대로)."""
        if not (self.active and self.hand):
            return False
        self._pan_from = (pos.x(), pos.y(), self.tx, self.ty)
        return True

    def drag(self, pos, moved: bool) -> bool:
        if self._pan_from is None:
            return False
        if moved:
            x, y, tx, ty = self._pan_from
            self.tx, self.ty = tx + pos.x() - x, ty + pos.y() - y
            self._o.setCursor(Qt.CursorShape.ClosedHandCursor)
            self._apply()
        return True

    def release(self) -> bool:
        if self._pan_from is None:
            return False
        self._pan_from = None
        self._o._apply_pointer()
        self._o._ptr_timer.start()
        return True

    def fill_menu(self, menu, first) -> None:
        """우클릭 메뉴 맨 위(`first` 앞) — 확대 중에만."""
        from PyQt6.QtGui import QAction
        if not self.active:
            return
        a = QAction(tr("원래 크기로") + "\tEsc", menu)
        a.setObjectName("pres_zoom_reset_act")
        a.triggered.connect(lambda _=False: self.reset())
        h = QAction(tr("끌어서 이동"), menu)
        h.setObjectName("pres_zoom_hand_act")
        h.setCheckable(True)
        h.setChecked(self.hand)
        h.toggled.connect(lambda on: setattr(self, "hand", bool(on)))
        menu.insertAction(first, a)
        menu.insertAction(first, h)
        menu.insertSeparator(first)

    def _show_hint(self) -> None:
        sw, sh = self._area()
        self._hint.setText(tr("{n} % · Esc 원래 크기").format(n=round(self.z * 100)))
        self._hint.adjustSize()
        self._hint.move((sw - self._hint.width()) // 2, sh - self._hint.height() - 24)
        self._hint.show()
        self._hint.raise_()
        self._hint_timer.start()

    # ── 그림 ──
    def paint(self, p) -> None:
        o = self._o
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        v = self.view()
        r = v.mapRect(self._base_rect())
        pm = o._label.pixmap()
        p.drawPixmap(r, pm, QRectF(pm.rect()))
        band = o._ov_band_rect
        for img, to_pt, t, clip in self._parts:
            p.save()
            p.setClipRect(v.mapRect(clip))
            m = to_pt * t * v
            dpr = self.layer.devicePixelRatioF() or 1.0
            if abs(m.m12()) < 1e-9 and abs(m.m21()) < 1e-9 and abs(m.m11() * dpr - 1) < 0.01 and abs(m.m22() * dpr - 1) < 0.01:
                w, h = img.width() / dpr, img.height() / dpr   # 화소가 1:1 — 자리를 화소에 맞춰 흐려지지 않게
                at = QRectF(round(m.dx() * dpr) / dpr, round(m.dy() * dpr) / dpr, w, h)
                p.drawPixmap(at, img, QRectF(img.rect()))
            else:
                at = m.mapRect(QRectF(img.rect()))
                p.setTransform(m, True)
                p.drawPixmap(0, 0, img)
                p.resetTransform()
            if band is not None:                               # 겹침 띠(§4)는 쪽 맞춤 그림에만 칠해져 있다 — 조각 위에도
                rgb, up, lo = o._overlap_style()
                p.fillRect(v.mapRect(band).intersected(at), QColor(*rgb, up if o._split_half == 0 else lo))
            p.restore()

    def _sources(self) -> list:
        """지금 화면의 쪽·사진마다 (연 문서, 쪽, 쪽 pt → 맞춤 px, 보이는 사각형)."""
        o = self._o
        pair = getattr(o, "_pair_fit", None)
        if pair:
            out = []
            for path, t, clip in pair:                         # 사진 두 장(§4.1.1) — 파일이 다르다
                with o._as_doc(path):
                    out.append((o._doc, 0, t, clip))
            return out
        return [(o._doc, p, t, c) for p, (t, c) in self._fit.items()]

    def _sharpen(self) -> None:
        """보이는 곳만 이 배율로 다시 — 부탁만 한다. 오는 동안에는 늘린 그림과 앞 조각."""
        if not self.active or self._closed:
            return
        sw, sh = self._area()
        v, dpr = self.view(), self.layer.devicePixelRatioF() or 1.0
        mx, my = sw * ZOOM_MARGIN, sh * ZOOM_MARGIN
        seen = v.inverted()[0].mapRect(QRectF(-mx, -my, sw + 2 * mx, sh + 2 * my))
        self._token += 1
        self._todo, self._next = [], []
        for doc, page, t, clip in self._sources():
            if getattr(doc, "is_broken", False):
                continue
            r = clip.intersected(seen)
            inv, ok = t.inverted()
            if r.isEmpty() or not ok:
                continue
            m = t * v
            scale = max((m.m11() ** 2 + m.m12() ** 2) ** 0.5, (m.m21() ** 2 + m.m22() ** 2) ** 0.5) * dpr
            self._todo.append((doc, page, inv.mapRect(r), scale, t, clip))
        self._ask()

    def _ask(self) -> None:
        if not self._todo:
            return
        doc, page, r, scale, _t, _c = self._todo[0]
        clip = (r.left(), r.top(), r.right(), r.bottom())
        tok = self._token
        try:
            if getattr(doc, "is_photo", False):
                threading.Thread(target=self._photo, args=(tok, doc, clip, scale), name="pres-zoom-photo", daemon=True).start()
                return
            from viewer.title_pdf import PagePainter, region_spec
            spec = region_spec(doc, page, clip, scale)
        except Exception:                                      # noqa: BLE001 — 그릴 수 없는 쪽: 늘린 그림 그대로
            self._todo = []
            return
        if self._painter is None:
            self._painter = PagePainter(self._send)
        self._painter.ask_region(tok, spec)

    def _photo(self, tok, doc, clip, scale) -> None:
        try:
            out = doc.render_region(clip, scale)
        except Exception:                                      # noqa: BLE001 — 못 푸는 사진
            out = None
        self._send(tok, out)

    def _send(self, tok, out) -> None:                         # 배경 스레드
        try:
            self._ready.emit(tok, out)
        except RuntimeError:                                   # 창이 먼저 지워졌다
            pass

    def _on_ready(self, tok: int, out) -> None:
        if tok != self._token or not self._todo or self._closed:
            return
        _doc, _page, _r, scale, t, clip = self._todo.pop(0)
        if out:
            x, y, w, h, stride, px = out
            if w > 0 and h > 0:
                img = QPixmap.fromImage(QImage(px, w, h, stride, QImage.Format.Format_RGB888))
                to_pt = QTransform.fromTranslate(x, y) * QTransform.fromScale(1.0 / scale, 1.0 / scale)
                self._next.append((img, to_pt, t, clip))
        if self._todo:
            self._ask()
        if not self._todo and self._next:
            self._parts = self._next                           # 다 왔을 때 한 번에 바꾼다 — 2쪽에서 한쪽만 흐려지지 않게
            self.layer.update()

    # ── 정리 ──
    def _drop_painter(self) -> None:
        p, self._painter = self._painter, None
        if p is not None:
            p.close()

    def close(self) -> None:
        self._closed = True
        self._idle.stop()
        self._hint_timer.stop()
        self._parts, self._todo = [], []
        self._drop_painter()
