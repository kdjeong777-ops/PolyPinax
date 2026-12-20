# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 창 (사진 보기 SOT §4.49, 261211-212·-217·-219~-221·-239~-241).

찾기는 `viewer/photo_similar.find`(배경 일감), 지우기는 앱의 사진 지우기 한 길(`PhotoMixin._photo_delete`) — 이 창은 고르기만 한다.
저절로 지우지 않고 처음에는 아무것도 체크하지 않는다. 남길 사진은 프로그램의 제안이고 사람이 우클릭으로 바꾼다 —
바꾼 묶음만 나머지가 저절로 체크된다. 남길 사진으로 표시된 사진은 체크되지 않는다.
묶음은 미처리·정리함·적용 제외로 나뉜다(`photo_similar_marks`). 정한 묶음(뒤의 둘)은 체크하지도 지우지도 않는다 — 미처리로 되돌린 뒤에.
"""
from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict, deque

from PyQt6.QtCore import QAbstractListModel, QEvent, QEventLoop, QItemSelectionModel, QModelIndex, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem,
                             QMessageBox, QPushButton, QSizePolicy, QSplitter, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout, QWidget)

from viewer.i18n import tr
from viewer.wheel_latch import wheel_dy
from viewer.wheel_step import FitPageWheel

SAME = -1                         # 닮은 정도 '똑같은 파일만'
THUMB_PX = 112
THUMB_KEEP = 600                  # 들고 있는 썸네일 수(한 장 0.2MB 안팎) — 넘으면 오래 안 쓴 것부터
CELL_W = 128                      # 묶음 썸네일 보기의 가장 좁은 칸 — 남는 폭은 칸이 나눠 갖는다
LIST, GRID = "list", "thumb"      # 묶음 목록의 보기(`picture.similar_view`)
VIEW_BOX = 2400                   # 나란히 보기의 긴 변 — 더 확대해도 흐려질 뿐 멈추지 않게
ZOOM_MAX = 16.0
ZOOM_STEP = 1.15                  # Ctrl+휠 한 칸(본문과 같다, 입력 장치 SOT §2.3 규칙 7)
ZOOM_TAIL_MS = 300                # Ctrl 을 뗀 뒤 이만큼은 남은 휠로 사진을 넘기지 않는다
BIG_KEEP = 4                      # 읽어 둔 큰 그림 수(한 장 20MB 안팎)
MARK = Qt.ItemDataRole.UserRole + 1   # 사진 줄의 남길 표시 — 0 없음 · 1 제안 · 2 사람이 정함
TODO, TIDY, SKIPPED, ALL = range(4)    # 보기 — 미처리 · 정리함 · 적용 제외 · 전체
# 고른 보기가 다크에서도 드러나게(눌린 모양만으로는 구별되지 않았다) — 색은 모두 팔레트에서
VIEW_CSS = ("QPushButton{background:palette(button);color:palette(button-text);border:1px solid palette(mid);border-radius:3px;padding:3px 12px;}"
            "QPushButton:hover,QPushButton:focus{border-color:palette(highlight);}"
            "QPushButton:checked{background:palette(highlight);color:palette(highlighted-text);border-color:palette(highlight);}")

# 이 창의 고정 키(입력 장치 SOT §3.2.10) — 새로 고침·확대·축소·기본 크기는 앱의 단축키 설정을 따른다
KEY_ALL, KEY_NONE, KEY_DEL = "Ctrl+Shift+A", "Ctrl+Shift+D", "Del"
KEY_GROUP, KEY_SKIP, KEY_KEEP = "Ctrl+Shift+G", "Ctrl+Shift+H", "Ctrl+Shift+K"


def level_items() -> list:
    return [(tr("똑같은 파일만"), SAME), (tr("거의 같은 것만"), 0), (tr("비슷한 것"), 1), (tr("느슨하게"), 2)]


def _key_map(items) -> dict:
    from viewer.pathutil import norm_key
    return {norm_key(it.path): i for i, it in enumerate(items)}


class SimilarViewWorker(QObject):
    """나란히 보기의 큰 그림을 배경에서 읽는다 — 묶음·줄을 바꾸면 앞의 것은 취소, 늦은 결과는 세대로 버린다."""
    done = pyqtSignal(int, str, QImage)
    finished = pyqtSignal()

    def __init__(self, gen: int, paths):
        super().__init__()
        self.gen, self.paths, self._cancel = gen, list(paths), False

    def request_cancel(self):
        self._cancel = True

    def run(self):
        from viewer.photo_io import cloud_only, read_scaled
        try:
            for p in self.paths:
                if self._cancel:
                    break
                try:
                    img = QImage() if cloud_only(os.stat(p)) else read_scaled(p, VIEW_BOX, True)[0]
                except Exception:
                    img = QImage()
                self.done.emit(self.gen, p, img)
        finally:
            self.finished.emit()


class SimilarMarkWorker(QObject):
    """정리함·적용 제외를 파일에 적는다 — 적을 것은 한 줄로 서서 차례대로(창을 닫아도 남은 것을 마저 적는다)."""
    failed = pyqtSignal()
    finished = pyqtSignal()
    _queue: deque = deque()
    _lock = threading.Lock()

    def request_cancel(self):
        pass                                                       # 짧은 쓰기 — 끝까지 적는다

    def run(self):
        from viewer import photo_similar_marks
        try:
            with self._lock:
                while self._queue:
                    photo_similar_marks.save(*self._queue.popleft())
        except Exception:
            self.failed.emit()
        finally:
            self.finished.emit()


class PairView(QWidget):
    """두 사진을 같은 배율·같은 자리로 나란히. 휠 = 앞·뒤 사진(`stepAsked`), Ctrl+휠 = 확대, 끌기 = 이동, 두 번 누르기 = 맞춤."""
    stepAsked = pyqtSignal(int)                # +1 아래 사진 · -1 위 사진
    menuAsked = pyqtSignal(int, QPoint)        # (0 왼쪽 · 1 오른쪽, 화면 자리)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._p = ["", ""]
        self._img = [QImage(), QImage()]
        self._low = [None, None]               # 큰 그림이 올 때까지 보일 썸네일
        self._mark = [False, False]            # 남길 사진 — 테두리로 표시
        self._cap = ["", ""]
        self._wheel = FitPageWheel(self.stepAsked.emit)
        self._zoom_ms = -1e18
        self.zoom = 1.0
        self.center = QPointF(0.5, 0.5)
        self._drag = None
        self.setMinimumSize(320, 220)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)            # 누른 뒤에도 키(↑↓·Space)가 듣게
        self.setToolTip(tr("휠로 위·아래 사진을 보고, Ctrl+휠로 확대합니다. 끌면 두 사진이 함께 움직이고, 두 번 누르면 창에 맞춥니다.\n우클릭하면 남길 사진으로 정할 수 있습니다."))

    def set_pair(self, left, right, caps, marks=(False, False), low=(None, None)):
        if self._p != [left, right]:
            keep = dict(zip(self._p, self._img))
            self._img = [keep.get(left, QImage()), keep.get(right, QImage())]
            if self._p[0] != left:
                self.reset_view()
            self._p = [left, right]
        self._cap, self._mark, self._low = list(caps), list(marks), list(low)
        self.update()

    def _pic(self, k):
        """그릴 그림 — 큰 그림, 아직이면 썸네일, 둘 다 없으면 None."""
        if not self._img[k].isNull():
            return self._img[k]
        lo = self._low[k]
        return lo if lo is not None and not lo.isNull() else None

    def missing(self) -> list:
        return [p for p, i in zip(self._p, self._img) if p and i.isNull()]

    def set_image(self, path, img):
        for k in (0, 1):
            if self._p[k] == path:
                self._img[k] = img
        self.update()

    def reset_view(self):
        self.zoom, self.center = 1.0, QPointF(0.5, 0.5)
        self.update()

    def _cells(self):
        h = self.fontMetrics().height() * 3 + 8
        w = (self.width() - 6) / 2
        return [QRectF(0, 0, w, self.height() - h), QRectF(w + 6, 0, w, self.height() - h)], h

    def _scale(self, img, cell) -> float:
        return min(cell.width() / img.width(), cell.height() / img.height()) * self.zoom

    def _clamp(self):
        cells, _ = self._cells()
        lo = [1.0, 1.0]
        for k, c in enumerate(cells):
            img = self._pic(k)
            if img is not None:
                s = self._scale(img, c)
                lo[0] = min(lo[0], c.width() / max(1e-6, img.width() * s) / 2)
                lo[1] = min(lo[1], c.height() / max(1e-6, img.height() * s) / 2)
        x, y = (0.5 if m >= 0.5 else min(1 - m, max(m, v)) for m, v in zip(lo, (self.center.x(), self.center.y())))
        self.center = QPointF(x, y)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pal = self.palette()
        cells, h = self._cells()
        for k, c in enumerate(cells):
            p.fillRect(c, pal.base())
            img = self._pic(k)
            if img is not None:
                s = self._scale(img, c)
                w2, h2 = img.width() * s, img.height() * s
                p.save()
                p.setClipRect(c)
                to = QRectF(c.center().x() - self.center.x() * w2, c.center().y() - self.center.y() * h2, w2, h2)
                if isinstance(img, QPixmap):
                    p.drawPixmap(to, img, QRectF(img.rect()))
                else:
                    p.drawImage(to, img)
                p.restore()
            if self._mark[k]:                                      # 남길 사진
                p.setPen(QPen(pal.highlight().color(), 3))
                p.drawRect(c.adjusted(1.5, 1.5, -1.5, -1.5))
            p.setPen(pal.windowText().color())
            fm, y = self.fontMetrics(), c.bottom() + 4
            for ln in self._cap[k].split("\n")[:3]:
                p.drawText(QRectF(c.left(), y, c.width(), fm.height()), int(Qt.AlignmentFlag.AlignHCenter),
                           fm.elidedText(ln, Qt.TextElideMode.ElideMiddle, int(c.width())))
                y += fm.height()

    def wheelEvent(self, ev):
        now = time.monotonic() * 1000.0
        if ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._zoom_ms, self._wheel.edge_sum = now, 0
            self._zoom_at(ev.position(), ZOOM_STEP ** (wheel_dy(ev) / 120.0))
        elif now - self._zoom_ms > ZOOM_TAIL_MS:                   # 확대하고 남은 휠은 버린다 — 시각을 늘리지 않으므로 스스로 풀린다
            self._wheel.feed(ev)                                   # 한 칸 = 한 장, 터치패드는 한 손짓 = 한 장(입력 장치 SOT §2.13 갈래 A)
        ev.accept()

    def _zoom_at(self, pos, f):
        """마우스 밑의 자리를 그대로 두고 `f` 배."""
        z = min(ZOOM_MAX, max(1.0, self.zoom * f))
        if z == self.zoom:
            return
        cells, _ = self._cells()
        k = self._side(pos)
        img, c = self._pic(k), cells[k]
        if img is not None:
            s0 = self._scale(img, c)
            s1, off = s0 * z / self.zoom, pos - c.center()
            self.center += QPointF(off.x() / img.width() * (1 / s0 - 1 / s1), off.y() / img.height() * (1 / s0 - 1 / s1))
        self.zoom = z
        self._clamp()
        self.update()

    def zoom_by(self, f):
        """키로 확대·축소 — 보이는 자리의 가운데를 두고."""
        self._zoom_at(self._cells()[0][1].center(), f)

    def _side(self, pos) -> int:
        return 1 if pos.x() > self._cells()[0][1].left() else 0

    def contextMenuEvent(self, ev):
        self.menuAsked.emit(self._side(ev.pos()), ev.globalPos())

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self._drag = ev.position()

    def mouseMoveEvent(self, ev):
        if self._drag is None:
            return
        cells, _ = self._cells()
        k = self._side(self._drag)
        img = self._pic(k) or self._pic(1 - k)
        if img is not None:
            s, d = self._scale(img, cells[k]), ev.position() - self._drag
            self.center -= QPointF(d.x() / (img.width() * s), d.y() / (img.height() * s))
            self._clamp()
            self.update()
        self._drag = ev.position()

    def mouseReleaseEvent(self, _ev):
        self._drag = None

    def mouseDoubleClickEvent(self, _ev):
        self.reset_view()


class _GroupModel(QAbstractListModel):
    """묶음 목록 — 수천 묶음도 줄을 만들지 않는다. 줄 앞 체크 = 남길 사진을 뺀 나머지 모두(일부면 반 체크)."""

    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.dlg.groups)

    def data(self, ix, role=Qt.ItemDataRole.DisplayRole):
        if not ix.isValid() or ix.row() >= len(self.dlg.groups):
            return None
        g = self.dlg.groups[ix.row()]
        if role == Qt.ItemDataRole.CheckStateRole:
            return None if g[0] in self.dlg.decided else self.dlg.group_state(g)
        if role == Qt.ItemDataRole.DisplayRole:
            n = sum(1 for i in g if i in self.dlg.checked)
            name = os.path.basename(self.dlg.res.items[self.dlg.keepers(g)[0]].path)
            txt = tr("{name}\n사진 {n}장").format(name=name, n=len(g))
            st = self.dlg.decided.get(g[0])
            if st and self.dlg.view == ALL:
                return txt + " · " + self.dlg.state_name(st)
            return txt + (" · " + tr("체크 {n}장").format(n=n) if n else "")
        if role == Qt.ItemDataRole.ToolTipRole:
            return self.dlg.res.items[self.dlg.keepers(g)[0]].path
        if role == Qt.ItemDataRole.SizeHintRole:
            return self.dlg.cell_size() if self.dlg.grid else QSize(0, self.dlg.fontMetrics().height() * 2 + 10)
        return None

    def cell_text(self, g) -> list:
        """썸네일 칸의 글 두 줄 — 장수·비울 용량(남길 사진을 뺀 크기), 상태."""
        from viewer.doc_info import fmt_bytes
        d = self.dlg
        st = d.decided.get(g[0])
        if st:
            return [tr("사진 {n}장").format(n=len(g)), d.state_name(st)]
        kp, n = d.keepers(g), sum(1 for i in g if i in d.checked)
        free = sum(d.res.items[i].size for i in g if i not in kp)
        return [tr("사진 {n}장").format(n=len(g)) + " · " + fmt_bytes(free), tr("체크 {n}장").format(n=n) if n else ""]

    def flags(self, ix):
        f = super().flags(ix)
        g = self.dlg.groups[ix.row()] if ix.isValid() and ix.row() < len(self.dlg.groups) else None
        return f | Qt.ItemFlag.ItemIsUserCheckable if g and g[0] not in self.dlg.decided else f

    def setData(self, ix, value, role=Qt.ItemDataRole.EditRole):
        if role != Qt.ItemDataRole.CheckStateRole or not ix.isValid():
            return False
        self.dlg.check_group(self.dlg.groups[ix.row()], Qt.CheckState(value) == Qt.CheckState.Checked)
        self.dataChanged.emit(ix, ix)
        return True


class _CheckEdge(QStyledItemDelegate):
    """체크 칸의 테두리를 글자색으로 한 번 더 — 다크에서 꺼진 칸이 바탕에 묻혀 체크할 자리가 보이지 않았다. 남길 사진은 왼쪽에 굵은 띠."""

    def paint(self, p, opt, ix):
        super().paint(p, opt, ix)
        if ix.data(Qt.ItemDataRole.CheckStateRole) is None:        # 정한 묶음 — 체크할 것이 없다
            return
        o = QStyleOptionViewItem(opt)
        self.initStyleOption(o, ix)
        st = o.widget.style() if o.widget is not None else QApplication.style()
        r = st.subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, o, o.widget)
        c = o.palette.highlightedText().color() if o.state & QStyle.StateFlag.State_Selected else o.palette.text().color()
        c.setAlpha(170)
        p.save()
        p.setPen(c)
        p.drawRect(r.adjusted(0, 0, -1, -1))
        if ix.data(MARK):
            on = o.state & QStyle.StateFlag.State_Selected
            p.fillRect(QRect(opt.rect.left(), opt.rect.top() + 1, 4, opt.rect.height() - 2),
                       o.palette.highlightedText() if on else o.palette.highlight())
        p.restore()


class _GroupCell(_CheckEdge):
    """묶음 목록의 칸 — 목록 보기는 보통 줄, 썸네일 보기(261211-240)는 남길 사진 그림 + 글 두 줄 + 왼쪽 위 체크 칸."""

    def __init__(self, dlg, view):
        super().__init__(view)
        self.dlg = dlg

    def _box(self, opt) -> QRect:
        st = opt.widget.style() if opt.widget is not None else QApplication.style()
        w, h = (st.pixelMetric(k, opt, opt.widget) for k in (QStyle.PixelMetric.PM_IndicatorWidth, QStyle.PixelMetric.PM_IndicatorHeight))
        return QRect(opt.rect.left() + 6, opt.rect.top() + 6, w, h)

    def paint(self, p, opt, ix):
        if not self.dlg.grid:
            super().paint(p, opt, ix)
            return
        o = QStyleOptionViewItem(opt)
        self.initStyleOption(o, ix)
        o.text, o.icon = "", QIcon()
        st = o.widget.style() if o.widget is not None else QApplication.style()
        p.save()
        st.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, o, p, o.widget)
        g, on = self.dlg.groups[ix.row()], bool(o.state & QStyle.StateFlag.State_Selected)
        if on:
            p.fillRect(o.rect.adjusted(1, 1, -1, -1), o.palette.highlight())
        fm = o.fontMetrics
        pic = o.rect.adjusted(4, 4, -4, -(fm.height() * 2 + 6))
        pm = self.dlg._thumbs.get(self.dlg.keepers(g)[0])
        if pm is not None:
            s = pm.size().scaled(pic.size(), Qt.AspectRatioMode.KeepAspectRatio)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QRect(pic.center().x() - s.width() // 2, pic.center().y() - s.height() // 2, s.width(), s.height()), pm)
        else:
            p.setPen(o.palette.mid().color())
            p.drawRect(pic.adjusted(8, 8, -8, -8))
        fg = o.palette.highlightedText().color() if on else o.palette.text().color()
        p.setPen(fg)
        y = pic.bottom() + 2
        for ln in self.dlg.model.cell_text(g):
            p.drawText(QRect(o.rect.left() + 2, y, o.rect.width() - 4, fm.height()), int(Qt.AlignmentFlag.AlignHCenter),
                       fm.elidedText(ln, Qt.TextElideMode.ElideRight, o.rect.width() - 4))
            y += fm.height()
        c = ix.data(Qt.ItemDataRole.CheckStateRole)
        if c is not None:                                          # 사진 위라 바탕을 깔고 테두리를 두른다
            b = QStyleOptionViewItem(o)
            b.rect = self._box(opt)
            p.fillRect(b.rect.adjusted(-2, -2, 2, 2), o.palette.base())
            b.state &= ~(QStyle.StateFlag.State_On | QStyle.StateFlag.State_Off | QStyle.StateFlag.State_NoChange | QStyle.StateFlag.State_HasFocus)
            b.state |= {Qt.CheckState.Checked: QStyle.StateFlag.State_On, Qt.CheckState.Unchecked: QStyle.StateFlag.State_Off}.get(
                Qt.CheckState(c), QStyle.StateFlag.State_NoChange)
            st.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorItemViewItemCheck, b, p, o.widget)
            p.setPen(o.palette.text().color())
            p.drawRect(b.rect.adjusted(-2, -2, 1, 1))
        if on and g[0] == self.dlg._shown and len(self.dlg.lst_groups.selectionModel().selectedIndexes()) > 1:
            p.setPen(QPen(fg, 2))                                  # 여럿 고른 가운데 크게 보는 묶음
            p.drawRect(o.rect.adjusted(3, 3, -4, -4))
        p.restore()

    def editorEvent(self, ev, model, opt, ix):
        if not self.dlg.grid:
            return super().editorEvent(ev, model, opt, ix)
        t = ev.type()
        if t not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick) \
                or ev.button() != Qt.MouseButton.LeftButton or not self._box(opt).adjusted(-4, -4, 4, 4).contains(ev.position().toPoint()):
            return False
        c = ix.data(Qt.ItemDataRole.CheckStateRole)
        if c is None:
            return False
        if t == QEvent.Type.MouseButtonRelease:
            on = Qt.CheckState(c) != Qt.CheckState.Checked
            return model.setData(ix, (Qt.CheckState.Checked if on else Qt.CheckState.Unchecked).value, Qt.ItemDataRole.CheckStateRole)
        return True


class PhotoSimilarDialog(QDialog):
    """`mw` = 앱 창(`PhotoMixin`)."""

    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.setWindowTitle(tr("비슷한 사진 찾기"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.folder, self.res, self.groups = "", None, []
        self.only = None                                           # 고른 사진만 찾을 때 {경로 열쇠: 경로}(261211-241), None 이면 폴더 전체
        self._next = None                                          # 찾는 중에 다시 부른 것 — 지금 것을 멈추고 이어서
        self.todo, self.tidy, self.skips = [], [], []              # 묶음 셋(photo_similar_marks.split)
        self.decided: dict = {}                                    # 정한 묶음의 사진 번호 → DONE·SKIP
        self.view = TODO
        self.checked: set = set()
        self.kept: set = set()                                     # 사람이 정한 남길 사진 — 한 장이라도 있는 묶음은 제안을 쓰지 않는다
        self._big: OrderedDict = OrderedDict()                     # 읽어 둔 큰 그림(경로 → QImage)
        self._pair_gen = 0
        self._want = None                                          # 지금 읽는 큰 그림들
        self._closed = self._busy = False
        self._gen = 0                                              # 썸네일·큰 그림의 세대
        self._works: list = []
        self._wired: list = []
        self._thumbs: OrderedDict = OrderedDict()                   # 번호 → 썸네일(THUMB_KEEP 장까지)
        self._no_thumb: set = set()                                # 그림을 얻지 못한 사진 — 스크롤할 때마다 다시 읽지 않게
        self._grid_gen = 0                                         # 묶음 썸네일의 세대
        self._deleting = False
        self._shown = None                                         # 지금 보이는 묶음의 기준 번호
        self._keys: dict = {}                                      # 경로 → 번호(`norm_key`)
        self._pending = False
        pic = mw._photo_prefs()
        self.grid = pic.get("similar_view") == GRID                # 묶음 목록을 썸네일로

        self.lbl_folder = QLabel()
        self.lbl_folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_folder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)   # 긴 경로가 창을 넓히지 않게
        self.chk_sub = QCheckBox(tr("하위 폴더 포함"))
        self.chk_sub.setChecked(bool(pic.get("similar_sub", True)))
        self.chk_sub.toggled.connect(self._sub_changed)
        self.cmb_level = QComboBox()
        for t, v in level_items():
            self.cmb_level.addItem(t, v)
        self.cmb_level.setCurrentIndex(max(0, self.cmb_level.findData(pic.get("similar_level", 1))))
        self.cmb_level.setToolTip(tr("바꾸면 바로 다시 묶습니다. 사진을 다시 읽지 않습니다."))
        self.cmb_level.currentIndexChanged.connect(self._level_changed)
        self.btn_again = self._btn(tr("다시 찾기"), self._again)
        self.btn_wide = self._btn(tr("폴더 전체에서 찾기"), lambda: self.start(getattr(self.mw, "_folder", None) or self.folder),
                                  tr("고른 사진만이 아니라 지금 연 폴더의 모든 사진을 견줍니다."))
        self.btn_wide.hide()
        top = QHBoxLayout()
        top.addWidget(self.lbl_folder, 1)
        top.addWidget(self.btn_wide)
        top.addWidget(self.chk_sub)
        top.addWidget(QLabel(tr("닮은 정도")))
        top.addWidget(self.cmb_level)
        top.addWidget(self.btn_again)
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)

        self.views = QButtonGroup(self)
        vrow = QHBoxLayout()
        for k, tip in ((TODO, tr("아직 정리하지 않은 묶음입니다.")),
                       (TIDY, tr("이 창에서 지워 정리한 묶음에 남은 사진입니다. 다시 찾아도 미처리에 나오지 않습니다.")),
                       (SKIPPED, tr("비슷한 사진 찾기를 적용하지 않기로 한 묶음입니다. 모든 묶음 체크와 지우기에서 빠집니다.")),
                       (ALL, tr("세 가지를 모두 봅니다. 지운 사진은 없습니다."))):
            b = self._btn("", lambda _k=k: self.set_view(_k), tip)
            b.setCheckable(True)
            b.setStyleSheet(VIEW_CSS)
            b.setChecked(k == TODO)
            self.views.addButton(b, k)
            vrow.addWidget(b)
        vrow.addStretch(1)

        self.model = _GroupModel(self)
        self.lst_groups = QListView()
        self.lst_groups.setModel(self.model)
        self.lst_groups.setUniformItemSizes(True)
        self.lst_groups.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.lst_groups.setAlternatingRowColors(True)
        self.lst_groups.setItemDelegate(_GroupCell(self, self.lst_groups))
        self.lst_groups.setToolTip(tr("앞의 칸을 켜면 남길 사진만 빼고 그 묶음을 모두 체크합니다.") + "\n"
                                   + tr("적용 제외는 우클릭하거나 [적용 제외]를 누릅니다."))
        self.lst_groups.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)   # 여러 묶음을 한꺼번에 제외
        self.lst_groups.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.lst_groups.customContextMenuRequested.connect(self._groups_menu)
        self.lst_groups.selectionModel().selectionChanged.connect(lambda *_a: self._show_group())   # 강조가 바뀌면 보이는 것도 따라간다(261211-245)
        self._grid_timer = QTimer(self)                            # 스크롤·폭이 멈추면 보이는 칸의 그림만
        self._grid_timer.setSingleShot(True)
        self._grid_timer.setInterval(60)
        self._grid_timer.timeout.connect(self._grid_thumbs)
        self.lst_groups.verticalScrollBar().valueChanged.connect(lambda _v: self._grid_timer.start())
        self.lst_groups.viewport().installEventFilter(self)
        self.lst_groups.selectionModel().currentChanged.connect(lambda *_a: self._show_group())
        self.lst_photos = QListWidget()
        self.lst_photos.setIconSize(QSize(THUMB_PX, THUMB_PX))
        self.lst_photos.setUniformItemSizes(True)
        self.lst_photos.setItemDelegate(_CheckEdge(self.lst_photos))
        self.lst_photos.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lst_photos.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)   # 남길 사진을 여러 장 한꺼번에
        self.lst_photos.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.lst_photos.customContextMenuRequested.connect(self._list_menu)
        self.lst_photos.itemChanged.connect(self._item_changed)
        self.lst_photos.currentRowChanged.connect(lambda _r: self._show_pair())
        self.pair = PairView()
        self.pair.stepAsked.connect(self.step)
        self.pair.menuAsked.connect(self._pair_menu)
        self.split = sp = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.looks = QButtonGroup(self)                            # 묶음 목록 보기(261211-240)
        lrow = QHBoxLayout()
        for k, t, tip in ((0, tr("목록"), tr("묶음을 이름 목록으로 봅니다.")), (1, tr("썸네일"), tr("묶음을 남길 사진의 썸네일로 봅니다."))):
            b = self._btn(t, lambda _k=k: self.set_look(GRID if _k else LIST), tip)
            b.setCheckable(True)
            b.setStyleSheet(VIEW_CSS)
            b.setChecked(bool(k) == self.grid)
            self.looks.addButton(b, k)
            lrow.addWidget(b)
        lrow.addStretch(1)
        lv.addLayout(lrow)
        lv.addWidget(self.lst_groups, 1)
        for w in (left, self.lst_photos, self.pair):
            sp.addWidget(w)
        sp.setStretchFactor(0, 0)
        sp.setStretchFactor(1, 0)
        sp.setStretchFactor(2, 1)
        self._sizes = {False: [210, 360, 560], True: [420, 330, 400]}   # 보기마다 나눈 폭(창이 열린 동안)
        sp.setSizes(self._sizes[self.grid])
        sp.setChildrenCollapsible(False)

        self.btn_group = self._btn(tr("이 묶음 체크"), self.toggle_group,
                                   tr("지금 보는 묶음에서 남길 사진만 빼고 체크합니다. 이미 모두 체크했으면 풉니다. 체크만 하고 지우지 않습니다."))
        self.btn_all = self._btn(tr("모든 묶음 체크"), self._check_all, tr("묶음마다 남길 사진만 빼고 체크합니다. 체크만 하고 지우지 않습니다."))
        self.btn_none = self._btn(tr("체크 모두 해제"), self._uncheck_all)
        self.btn_skip = self._btn(tr("적용 제외"), self.toggle_skip)
        self.btn_whole = self._btn(tr("묶음째 지우기"), self.delete_groups,
                                   tr("고른 묶음의 사진을 남길 사진까지 모두 휴지통으로 보냅니다. 지우기 전에 묻습니다."))
        self.lbl_sel = QLabel()
        self.btn_del = self._btn(tr("체크한 사진 지우기"), self.delete_checked, tr("휴지통으로 보냅니다. 지우기 전에 한 번 더 묻습니다."))
        self.btn_close = self._btn(tr("닫기"), self.close)
        bot = QHBoxLayout()
        for w in (self.btn_group, self.btn_all, self.btn_none, self.btn_skip, self.btn_whole):
            bot.addWidget(w)
        bot.addStretch(1)
        for w in (self.lbl_sel, self.btn_del, self.btn_close):
            bot.addWidget(w)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.lbl_info)
        lay.addLayout(vrow)
        lay.addWidget(sp, 1)
        lay.addLayout(bot)
        self.resize(1160, 680)
        scr = mw.screen()
        if scr is not None:
            a = scr.availableGeometry()
            self.resize(min(1160, a.width() - 40), min(680, a.height() - 60))
        self._keys_on()
        self._apply_look()
        self._regroup()

    @staticmethod
    def _btn(text, fn, tip=""):
        b = QPushButton(text)
        b.setAutoDefault(False)                                    # Enter 로 지우기·닫기가 눌리지 않게(디자인 SOT §2.7)
        b.setDefault(False)
        b.setToolTip(tip)
        b.clicked.connect(lambda _c=False: fn())
        return b

    # ── 키 ──────────────────────────────────────────
    def _keys_on(self):
        """이 창 안에서만 듣는 키(입력 장치 SOT §3.2.10). 단추가 있는 일은 단추를 누른다 — 꺼진 단추의 키는 아무 일도 하지 않는다."""
        from viewer.widgets import key_hints
        win, area, me = (Qt.ShortcutContext.WindowShortcut, Qt.ShortcutContext.WidgetWithChildrenShortcut, Qt.ShortcutContext.WidgetShortcut)
        taken = []

        def on(keys, fn, ctx=win, host=self, again=False):
            ks = [k for k in (QKeySequence(x) for x in keys) if not k.isEmpty() and (host is not self or k not in taken)]
            if host is self:
                taken.extend(ks)
            if ks:
                s = QShortcut(host)
                s.setKeys(ks)
                s.setContext(ctx)
                s.setAutoRepeat(again)
                s.activated.connect(fn)
            return bool(ks)

        for b, k in ((self.btn_group, KEY_GROUP), (self.btn_all, KEY_ALL), (self.btn_none, KEY_NONE), (self.btn_del, KEY_DEL), (self.btn_skip, KEY_SKIP)):
            on([k], b.click)
            key_hints.bind(b, fixed=k)
        on([KEY_KEEP], self.keep_key)
        on(["Ctrl+PgUp"], lambda: self.step_group(-1), again=True)
        on(["Ctrl+PgDown"], lambda: self.step_group(1), again=True)
        sc = getattr(self.mw, "_sc_key", lambda _s: "")            # 같은 뜻의 앱 키 — 사용자가 바꾼 키도 따른다

        def app(sid, fn, again=False):
            return on(self.mw._sc_with_alt(sid, QKeySequence(sc(sid))) if sc(sid) else [], fn, again=again)

        if app("refresh", self.btn_again.click):
            key_hints.bind(self.btn_again, "refresh")
        app("zoom_in", lambda: self.pair.zoom_by(ZOOM_STEP), True)
        app("zoom_out", lambda: self.pair.zoom_by(1 / ZOOM_STEP), True)
        app("zoom_reset", self.pair.reset_view)
        # 목록·크게 보기에 초점이 있을 때만 — 콤보·체크 칸·단추의 화살표와 Space 는 그대로 둔다
        side = (lambda d: self.step_group(d) if self.grid and self.lst_groups.hasFocus() else self.step(d))   # 썸네일 보기의 묶음 칸 = 옆 묶음
        on(["Left"], lambda: side(-1), area, self.split, True)
        on(["Right"], lambda: side(1), area, self.split, True)
        on(["Space"], self.toggle_group, me, self.lst_groups)
        on(["Up"], lambda: self.step(-1), me, self.pair, True)
        on(["Down"], lambda: self.step(1), me, self.pair, True)
        on(["Space"], self._toggle_right, me, self.pair)

    def _targets(self) -> list:
        """키가 가리키는 사진 — 사진 줄에 초점이 있으면 고른 것들, 아니면 크게 보기의 오른쪽."""
        g = self._current_group()
        if not g:
            return []
        sel = [x.data(Qt.ItemDataRole.UserRole) for x in self.lst_photos.selectedItems()] if self.lst_photos.hasFocus() else []
        return sel or [self._right(g)]

    def _open_group(self) -> list:
        """지금 묶음 — 정한 묶음이면 빈 것(체크·남길 사진을 바꾸지 않는다)."""
        g = self._current_group()
        return [] if not g or g[0] in self.decided else g

    def keep_key(self):
        if self._open_group():
            self.set_keep(self._open_group(), self._targets())

    def _open_chosen(self) -> list:
        """강조된 묶음 가운데 아직 정하지 않은 것(체크·지우기를 할 수 있는 것)."""
        return [g for g in self._selected_groups() if g[0] not in self.decided]

    def toggle_group(self):
        """[이 묶음 체크] 단추·Ctrl+Shift+G·묶음 목록의 Space — 남길 사진만 빼고 체크, 모두 체크돼 있으면 해제(261211-239)."""
        gs = self._open_chosen()
        if gs and not self._deleting:
            self._check(gs, any(self.group_state(g) != Qt.CheckState.Checked for g in gs))

    def _toggle_right(self):
        g = self._open_group()
        if g:
            w = self.lst_photos.item(g.index(self._right(g)))
            w.setCheckState(Qt.CheckState.Unchecked if w.checkState() == Qt.CheckState.Checked else Qt.CheckState.Checked)

    def _go(self, r):
        """`r` 번째 묶음 하나만 강조하고 그리로 간다 — Qt 의 `setCurrentIndex` 는 Ctrl 을 누른 채면 강조를 더하거나 뺀다(261211-245)."""
        ix = self.model.index(r)
        self.lst_groups.setCurrentIndex(ix)                        # Shift 로 이어 고르는 시작 자리도 옮긴다
        self.lst_groups.selectionModel().setCurrentIndex(ix, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def step_group(self, d):
        k = self._row()
        r = (self.lst_groups.currentIndex().row() if k < 0 else k) + d
        if 0 <= r < len(self.groups):
            self._go(r)

    # ── 묶음 목록의 보기 (261211-240) ──────────────────────────
    def set_look(self, v):
        """목록 ↔ 썸네일 — 고른 묶음·체크·지금 묶음은 그대로, 보던 자리도 그대로 보이게."""
        grid = v == GRID
        self.looks.button(int(grid)).setChecked(True)
        if grid == self.grid:
            return
        self.mw._photo_prefs()["similar_view"] = v
        self._sizes[self.grid] = self.split.sizes()
        vp, cur = self.lst_groups.viewport().rect(), self.lst_groups.currentIndex()
        keep = cur if cur.isValid() and vp.intersects(self.lst_groups.visualRect(cur)) else self.model.index(next(iter(self._rows_seen()), 0))
        self.grid = grid
        self.split.setSizes(self._sizes[grid])
        self._apply_look()
        if keep.isValid():
            self.lst_groups.scrollTo(keep, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _apply_look(self):
        v = self.lst_groups
        v.setViewMode(QListView.ViewMode.IconMode if self.grid else QListView.ViewMode.ListMode)
        v.setMovement(QListView.Movement.Static)                   # 보기를 바꾸면 Qt 가 다시 정하는 것들
        v.setResizeMode(QListView.ResizeMode.Adjust)
        v.setDragEnabled(False)
        v.setSpacing(0)
        v.setAlternatingRowColors(not self.grid)
        # 세로 막대가 생기고 없어지며 칸 폭이 흔들리지 않게 썸네일 보기에서는 늘 둔다
        v.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn if self.grid else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        v.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._cell = None
        self._fit_cells()
        self._grid_timer.start()

    def cell_size(self) -> QSize:
        w = max(80, self.lst_groups.viewport().width() - 2)
        w //= max(1, w // CELL_W)
        return QSize(w, int(w * 0.8) + self.fontMetrics().height() * 2 + 10)

    def _fit_cells(self):
        """칸 폭을 목록 폭에 맞춘다 — 바뀌었을 때만 다시 놓는다."""
        s = self.cell_size() if self.grid else QSize()
        if s != self._cell:
            self._cell = s
            self.lst_groups.setGridSize(s)
            self.lst_groups.scheduleDelayedItemsLayout()

    def eventFilter(self, o, ev):
        if ev.type() == QEvent.Type.Resize and not self._closed and self.grid:
            QTimer.singleShot(0, lambda: None if self._closed or not self.grid else (self._fit_cells(), self._grid_timer.start()))
        return super().eventFilter(o, ev)

    def _rows_seen(self) -> range:
        """지금 보이는 묶음 줄 번호 — 앞뒤로 나눠 찾는다(수천 묶음이어도 짧다)."""
        n, v = len(self.groups), self.lst_groups
        h = v.viewport().height()

        def first(ok):
            a, b = 0, n
            while a < b:
                m = (a + b) // 2
                a, b = (a, m) if ok(v.visualRect(self.model.index(m))) else (m + 1, b)
            return a
        return range(first(lambda r: r.bottom() >= 0), first(lambda r: r.top() >= h))

    def _grid_thumbs(self):
        """썸네일 보기 — 보이는 칸의 그림만 배경에서 읽는다(스크롤하면 앞의 것은 버린다)."""
        if self._closed or not self.grid or self.res is None:
            return
        need = []
        for r in self._rows_seen():
            i = self.keepers(self.groups[r])[0]
            if i in self._thumbs:
                self._thumbs.move_to_end(i)
            elif i not in self._no_thumb:
                need.append(self.res.items[i].path)
        self._grid_gen += 1
        self._cancel_works(grid=True)
        if need:
            from viewer.widgets.photo_strip import PhotoThumbWorker
            w = PhotoThumbWorker(self._grid_gen, need)
            w.done.connect(self._grid_got)
            self._run(w, True)

    def _grid_got(self, gen, path, img, *_a):
        from viewer.pathutil import norm_key
        i = None if self._closed else self._keys.get(norm_key(path))
        if i is None or gen != self._grid_gen:
            return
        if img.isNull():
            self._no_thumb.add(i)
            return
        self._keep_thumb(i, img)
        self.lst_groups.viewport().update()

    def _keep_thumb(self, i, img) -> QPixmap:
        pm = QPixmap.fromImage(img.scaled(THUMB_PX * 2, THUMB_PX * 2, Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        self._thumbs[i] = pm
        while len(self._thumbs) > THUMB_KEEP:
            self._thumbs.popitem(last=False)
        return pm

    # ── 찾기 ─────────────────────────────────────────
    def _again(self):
        self.start(self.folder, None if self.only is None else list(self.only.values()))

    def wants(self, folder, only=None) -> bool:
        """이 범위로 새로 찾아야 하나 — 같은 범위의 결과가 있으면 앞으로 나오기만 한다."""
        return self.res is None or not self._same(folder, only)

    def _same(self, folder, only) -> bool:
        from viewer.pathutil import norm_key
        if only is not None:
            return self.only is not None and {norm_key(p) for p in only} == set(self.only)
        return self.only is None and self.folder == str(folder)

    def start(self, folder, only=None):
        """`folder` 전체 또는 `only`(고른 사진 경로들)끼리의 비슷한 사진을 찾는다 — 진행창([취소]·[아래로])이 끝날 때까지 돌아오지 않는다(화면은 살아 있다)."""
        if self._closed or self._deleting or not folder and not only:
            return
        if self._busy:
            if self._next is not None or not self._same(folder, only):                       # 같은 것을 찾는 중이면 그대로 기다린다
                self._next = (folder, only)
            return
        from viewer import photo_similar
        from viewer.pathutil import norm_key
        self._wire()
        self.folder, self._next = str(folder or ""), None
        self.only = None if only is None else {norm_key(p): str(p) for p in only}
        sub, box = self.chk_sub.isChecked(), {}
        self._busy = True
        self._set_result(None)
        self._say(tr("사진을 견주는 중입니다."))

        def job(progress):
            r = photo_similar.find(self.folder, sub, lambda d, t, s: (not self._closed and self._next is None) and progress(d, t, s),
                                   only)
            box["k"] = _key_map(r.items)
            box["r"] = r

        try:
            out = self.mw._run_merge_job(job, tr("비슷한 사진 찾기"), lower=True)
        finally:
            self._busy = False
        if self._closed:
            self.deleteLater()
            return
        if self._next is not None:                                 # 찾는 사이 다른 사진으로 다시 불렀다
            nx, self._next = self._next, None
            self._sync()
            QTimer.singleShot(0, lambda: self.start(*nx))
            return
        if box.get("r") is not None and out.get("ok"):
            self._set_result(box["r"], box["k"])
            self.lst_groups.setFocus()                             # 곧바로 ↑↓ 묶음 · ←→ 사진
            return
        self._sync()
        if out.get("busy"):
            self._say(tr("다른 작업이 돌고 있습니다. 끝난 뒤에 [다시 찾기] 를 누르세요."))
        elif out.get("cancelled"):
            self._say(tr("찾기를 멈췄습니다. [다시 찾기] 를 누르면 살핀 사진 다음부터 이어집니다."))
        else:
            self._say(tr("찾지 못했습니다: {err}").format(err=out.get("err") or ""))

    def _set_result(self, res, keys=None):
        self.res, self._keys = res, keys or {}
        self.checked.clear()
        self.kept.clear()
        self._thumbs.clear()
        self._no_thumb.clear()
        self._big.clear()
        self._pair_gen += 1
        self._want = None
        self._regroup()

    def _level(self) -> int:
        v = self.cmb_level.currentData()
        return 1 if v is None else int(v)

    def _regroup(self, stay=False):
        """닮은 정도·지운 사진에 맞춰 묶음을 다시 — 사진을 읽지 않는다. `stay` = 보던 묶음에 머문다(없어졌으면 바로 아래, 아래가 없으면 위)."""
        from viewer import photo_similar_marks as pm
        res, g = self.res, []
        k = self._row()
        r = max(0, self.lst_groups.currentIndex().row() if k < 0 else k)
        near = self.groups[r:] + self.groups[:r][::-1] if stay else []
        if res is not None:
            lv = self._level()
            for x in (res.same if lv == SAME else res.groups[lv]):
                y = [i for i in x if not res.items[i].gone]
                if len(y) > 1:
                    g.append(y)
            self.todo, self.tidy, self.skips = pm.split(res.items, g, res.marks)
        else:
            self.todo, self.tidy, self.skips = [], [], []
        self.decided = {i: st for st, gs in ((pm.DONE, self.tidy), (pm.SKIP, self.skips)) for x in gs for i in x}
        g = self._view_groups(self.view)
        self.model.beginResetModel()
        self.groups = g
        self.model.endResetModel()
        self._shown = None
        if res is not None:
            self.kept = {i for i in self.kept if not res.items[i].gone}
        self.checked &= {i for x in self.todo for i in x}          # 묶음에서 빠진 사진의 체크는 남기지 않는다 — 모르는 사이 지워지지 않게
        at = {i: k for k, x in enumerate(g) for i in x} if near else {}
        row = next((at[i] for x in near for i in x if i in at), 0)
        if g:
            self._go(row)
        self._grid_timer.start()
        self._show_group()
        self._info()
        self._sync()

    def _view_groups(self, v) -> list:
        return {TODO: self.todo, TIDY: self.tidy, SKIPPED: self.skips}.get(v) if v != ALL else self.todo + self.tidy + self.skips

    @staticmethod
    def state_name(st) -> str:
        from viewer.photo_similar_marks import DONE
        return tr("정리함") if st == DONE else tr("적용 제외")

    def set_view(self, v):
        """보기 나누기 — 체크는 그대로 둔다(미처리가 보이는 보기에서만 지울 수 있다)."""
        self.views.button(v).setChecked(True)
        if v != self.view:
            self.view = v
            self._regroup(True)

    def _info(self):
        r = self.res
        gone = sum(1 for i in r.items if i.gone) if r is not None else 0
        self.lbl_folder.setText(self.folder if self.only is None else tr("고른 사진 {n}장").format(n=r.total - gone if r is not None else sum(1 for p in self.only.values() if self.mw._is_photo_path(p))))
        self.lbl_folder.setToolTip(self.folder)
        self.btn_wide.setVisible(self.only is not None)
        if r is None:
            return
        n = sum(len(g) for g in self.todo)
        t = (tr("사진 {total}장에서 {g}묶음, {n}장을 찾았습니다.").format(total=r.total - gone, g=len(self.todo), n=n) if self.todo
             else tr("정리할 묶음이 더 없습니다.") if gone or self.tidy or self.skips
             else tr("고른 사진 {total}장 가운데 비슷한 사진이 없습니다.").format(total=r.total) if self.only is not None
             else tr("사진 {total}장에서 비슷한 사진을 찾지 못했습니다.").format(total=r.total))
        if r.other:
            t += " " + tr("고른 것 가운데 {n}개는 견주지 않았습니다(사진이 아니거나 zip·휴대 장치 안의 사진).").format(n=r.other)
        if r.cloud:
            t += " " + tr("클라우드에만 있는 사진 {n}장은 내려받지 않고 건너뛰었습니다.").format(n=r.cloud)
        if r.bad:
            t += " " + tr("읽지 못한 사진 {n}장은 뺐습니다.").format(n=r.bad)
        if r.capped:
            t += " " + tr("닮은 사진이 너무 많아 일부만 묶었습니다. 하위 폴더를 빼고 나눠서 찾아 보세요.")
        if r.marks_state == 1:
            t += " " + tr("정리함·적용 제외 기록이 손상되어 새로 시작했습니다. 옛 기록은 .bad 파일로 남겼습니다.")
        elif r.marks_state:
            t += " " + tr("정리함·적용 제외 기록을 쓸 수 없습니다. 지금 정한 것은 창을 닫으면 사라집니다.")
        self._say(t)

    def _say(self, text):
        self.lbl_info.setText(text)
        self._fit_info()

    def _fit_info(self):
        """줄바꿈 라벨의 높이를 지금 폭에 맞춘다(디자인 SOT §2.15 — 최상위 창은 스스로 맞추지 않는다)."""
        w = self.lbl_info.width()
        self.lbl_info.setMinimumHeight(max(self.fontMetrics().height(), self.lbl_info.heightForWidth(w)) + 4)

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() == QEvent.Type.PaletteChange and "views" in self.__dict__:   # 창을 연 채 테마를 바꿨다 — palette() 색은 스타일을 다시 넣어야 바뀐다
            for b in self.views.buttons() + self.looks.buttons():
                b.setStyleSheet("")
                b.setStyleSheet(VIEW_CSS)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        QTimer.singleShot(0, lambda: None if self._closed else self._fit_info())

    def _sub_changed(self, on):
        self.mw._photo_prefs()["similar_sub"] = bool(on)
        if self.res is not None or self.folder:
            self._again()

    def _level_changed(self, _i):
        self.mw._photo_prefs()["similar_level"] = self._level()
        self._regroup(True)

    # ── 보이기 ────────────────────────────────────────
    def _row(self) -> int:
        """크게 보기·사진 줄에 보이는 묶음의 줄 — **강조된 것 가운데서만**: Qt 의 지금 줄, 그 줄이 강조에서 빠졌으면 보던 것, 아니면 가장 가까운 것. 없으면 -1.
        지금 줄은 Ctrl+클릭으로 빼거나 Ctrl+방향키로 옮기면 강조되지 않은 줄일 수 있다(261211-245)."""
        v, sm, n = self.lst_groups.currentIndex(), self.lst_groups.selectionModel(), len(self.groups)
        if v.isValid() and v.row() < n and sm.isSelected(v):
            return v.row()
        rows = self._selected_rows()
        return next((r for r in rows if self.groups[r][0] == self._shown), min(rows, key=lambda r: abs(r - v.row()), default=-1))

    def _current_group(self) -> list:
        r = self._row()
        return self.groups[r] if r >= 0 else []

    def suggest(self, g) -> int:
        """프로그램이 제안하는 남길 사진."""
        return g[0]

    def keepers(self, g) -> list:
        """남길 사진 번호들(목록 차례) — 사람이 정한 것, 없으면 제안 한 장. 첫째가 크게 보기의 왼쪽."""
        return [i for i in g if i in self.kept] or [self.suggest(g)]

    def _mark(self, i, kp) -> int:
        """0 없음 · 1 제안 · 2 사람이 정함. `kp` = 그 묶음의 `keepers`. 체크한 사진은 남길 사진이 아니다."""
        return 0 if i in self.decided or i in self.checked or i not in kp else 2 if i in self.kept else 1

    def _text(self, i, kp) -> str:
        from viewer.doc_info import fmt_bytes
        it = self.res.items[i]
        when = (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(it.taken)) if it.taken
                else tr("파일 날짜 {d}").format(d=time.strftime("%Y-%m-%d", time.localtime(it.mtime_ns / 1e9))))
        ln = [os.path.basename(it.path), "%d × %d · %s" % (it.w, it.h, fmt_bytes(it.size)), when]
        try:
            rel = os.path.relpath(os.path.dirname(it.path), self.folder)
        except ValueError:
            rel = os.path.dirname(it.path)
        if rel != ".":
            ln.append(rel)
        m, b = self._mark(i, kp), self.res.items[kp[0]]
        if i in self.decided:
            ln.insert(0, self.state_name(self.decided[i]))
        elif m:
            ln.insert(0, tr("남길 사진") if m == 2 else tr("남길 사진 제안"))
        elif it is not b and it.sha and it.sha == b.sha:
            ln.insert(0, tr("똑같은 파일"))
        else:
            ln.insert(0, tr("비슷한 사진"))
        return "\n".join(ln)

    def _show_group(self):
        g = self._current_group()
        if g and self._shown == g[0] and self.lst_photos.count() == len(g):
            self._sync_skip()
            return
        self._gen += 1
        self._cancel_works(grid=False)                             # 앞 묶음의 그림 — 묶음 목록의 썸네일은 그대로 읽는다
        self.lst_photos.blockSignals(True)
        self.lst_photos.clear()
        blank = QPixmap(THUMB_PX, THUMB_PX)
        blank.fill(Qt.GlobalColor.transparent)
        hint = QSize(0, max(THUMB_PX + 10, self.fontMetrics().height() * 5 + 10))
        kp = self.keepers(g) if g else []
        for i in g:
            w = QListWidgetItem(QIcon(self._thumbs.get(i) or blank), "")
            w.setData(Qt.ItemDataRole.UserRole, i)
            fl, chk = w.flags(), Qt.ItemFlag.ItemIsUserCheckable
            w.setFlags(fl & ~chk if i in self.decided else fl | chk)
            self._fill_row(w, kp)
            w.setToolTip(self.res.items[i].path)
            w.setSizeHint(hint)
            self.lst_photos.addItem(w)
        self._shown = g[0] if g else None
        self.lst_photos.setCurrentRow(g.index(self._others(g)[0]) if len(g) > 1 else len(g) - 1)   # 남길 사진 옆에 그다음 사진부터 견준다
        self.lst_photos.blockSignals(False)
        need = [self.res.items[i].path for i in g if i not in self._thumbs]
        if need:
            from viewer.widgets.photo_strip import PhotoThumbWorker
            w = PhotoThumbWorker(self._gen, need)
            w.done.connect(self._thumb_got)
            self._run(w)
        self._show_pair()
        self._sync()

    def _fill_row(self, w, kp):
        i = w.data(Qt.ItemDataRole.UserRole)
        m = self._mark(i, kp)
        w.setText(self._text(i, kp))
        w.setData(MARK, m)
        f = w.font()
        f.setBold(bool(m))
        w.setFont(f)
        if i not in self.decided:
            w.setCheckState(Qt.CheckState.Checked if i in self.checked else Qt.CheckState.Unchecked)

    def _others(self, g) -> list:
        """크게 보기의 오른쪽에 차례로 올 사진 — 왼쪽(첫 남길 사진)을 뺀 나머지."""
        k = self.keepers(g)[0]
        return [i for i in g if i != k]

    def _thumb_got(self, gen, path, img, *_a):
        if self._closed or gen != self._gen or img.isNull():
            return
        for r in range(self.lst_photos.count()):
            w = self.lst_photos.item(r)
            i = w.data(Qt.ItemDataRole.UserRole)
            if self.res.items[i].path == path:
                pm = self._keep_thumb(i, img)
                self.lst_photos.blockSignals(True)
                w.setIcon(QIcon(pm))
                self.lst_photos.blockSignals(False)
                self._show_pair()
                return

    def _right(self, g) -> int:
        r, o = self.lst_photos.currentRow(), self._others(g)
        return g[r] if 0 <= r < len(g) and g[r] in o else o[0] if o else g[0]

    def _show_pair(self):
        g = self._current_group()
        if not g:
            self.pair.set_pair("", "", ("", ""))
            return
        o, kp = self._others(g), self.keepers(g)
        two = (kp[0], self._right(g)) if o else (kp[0],)           # 정리함에는 한 장만 남은 묶음도 있다

        def cap(i):
            a = self._text(i, kp).split("\n")
            if i in self.checked:
                a[0] += " · " + tr("체크함")
            if self.res.items[i].cloud:                            # 큰 그림 대신 작은 그림이 보이는 까닭
                a[0] += " · " + tr("클라우드에만 있음")
            return "\n".join(a[:3])

        it = self.res.items
        paths, none = [it[i].path for i in two], 2 - len(two)
        self.pair.set_pair(*paths, *[""] * none, [cap(i) for i in two] + [""] * none, [bool(self._mark(i, kp)) for i in two] + [False] * none,
                           [self._thumbs.get(i) for i in two] + [None] * none)
        for p in self.pair.missing():
            if p in self._big:
                self._big.move_to_end(p)
                self.pair.set_image(p, self._big[p])
        want = self.pair.missing()
        k = o.index(two[1]) + 1 if o else 0
        if k < len(o) and it[o[k]].path not in self._big:          # 휠로 이어 볼 다음 사진을 미리
            want.append(it[o[k]].path)
        if want and want != self._want:                            # 같은 것을 읽는 중이면 그대로 둔다
            self._want = want
            self._cancel_works(SimilarViewWorker)
            w = SimilarViewWorker(self._pair_gen, want)
            w.done.connect(self._image_got)
            w.finished.connect(lambda _w=want: setattr(self, "_want", None) if self._want is _w else None)
            self._run(w)

    def _image_got(self, gen, path, img):
        if self._closed or gen != self._pair_gen:
            return
        self._big[path] = img
        while len(self._big) > BIG_KEEP:
            self._big.popitem(last=False)
        self.pair.set_image(path, img)

    def step(self, d):
        """크게 보기에서 휠 — 오른쪽을 목록의 위·아래 사진으로, 묶음의 끝에서 더 굴리면 앞·뒤 묶음으로."""
        g = self._current_group()
        if not g:
            return
        o = self._others(g)
        k = o.index(self._right(g)) + d if o else d
        if 0 <= k < len(o):
            self.lst_photos.setCurrentRow(g.index(o[k]))
            return
        r = self._row() + d
        if 0 <= r < len(self.groups):
            self._go(r)
            g = self.groups[r]
            if d < 0 and len(g) > 1:
                self.lst_photos.setCurrentRow(g.index(self._others(g)[-1]))

    def _run(self, w, grid=False):
        from viewer.workers import run_in_thread
        w.for_grid = grid
        self._works.append(w)
        w.finished.connect(lambda _w=w: self._works.remove(_w) if _w in self._works else None)
        run_in_thread(w, self.mw.__dict__.setdefault("_photo_keep", []))   # 앱을 닫을 때 `_photo_close_workers` 가 함께 멈춘다

    def _cancel_works(self, kind=QObject, grid=None):
        """`grid` = 묶음 목록의 썸네일 일감만(True)·그것만 빼고(False)."""
        for w in list(self._works):                                # 끝난 일감은 Qt 쪽이 먼저 사라질 수 있다 — 파이썬 속성만 본다
            if isinstance(w, kind) and grid in (None, w.for_grid):
                w.request_cancel()

    # ── 남길 사진 ──────────────────────────────────────
    def set_keep(self, g, ids, add=False):
        """`g` 의 남길 사진을 `ids` 로(`add` 면 지금 것에 더해) — 나머지는 저절로 체크한다."""
        new = set(ids) & set(g)
        if add:
            new |= set(self.keepers(g)) - self.checked             # 손으로 체크한 제안 사진은 지우려는 것이다(261211-248)
        if not new:
            return
        self.kept.difference_update(g)
        self.kept |= new
        self.checked |= set(g) - new
        self.checked -= new
        self._checks_to_rows()

    def drop_keep(self, g, ids):
        """남길 사진에서 뺀다(뺀 사진은 체크) — 마지막 한 장은 빼지 않는다."""
        self.set_keep(g, set(self.keepers(g)) - set(ids))

    def reset_keep(self, g):
        """제안으로 되돌린다 — 손대지 않은 묶음처럼 체크도 모두 푼다."""
        self.kept.difference_update(g)
        self.checked.difference_update(g)
        self._checks_to_rows()

    def keep_menu(self, ids):
        """사진 `ids` 의 우클릭 메뉴."""
        from viewer.widgets.ctx_menu import CtxMenu
        g, ids = self._open_group(), list(ids)
        m = CtxMenu(self)
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        m.group("edit")
        kp = set(self.keepers(g)) - self.checked if g else set()

        def act(text, fn, on, tip, key=""):
            a = m.addAction(self.mw._kt(text, key))
            a.setEnabled(bool(g and ids and on))
            a.setToolTip(tip)
            # 메뉴를 연 사이 묶음이 바뀌었으면 하지 않는다
            a.triggered.connect(lambda _c=False: fn() if self._open_group() is g and not self._closed else None)

        mine = set(ids)
        act(tr("남길 사진으로"), lambda: self.set_keep(g, ids), mine != {i for i in g if i in self.kept},
            tr("이 사진을 남기고 묶음의 나머지는 모두 체크합니다."), KEY_KEEP if ids and set(ids) == set(self._targets()) else "")
        act(tr("남길 사진에 더하기"), lambda: self.set_keep(g, ids, add=True), mine - kp, tr("지금 남길 사진에 이 사진도 더합니다."))
        act(tr("남길 사진에서 빼기"), lambda: self.drop_keep(g, ids), (mine & kp) and (kp - mine), tr("이 사진을 지울 사진으로 체크합니다."))
        act(tr("제안으로 되돌리기"), lambda: self.reset_keep(g), any(i in self.kept for i in g),
            tr("바꾼 남길 사진을 버리고 이 묶음의 체크를 모두 풉니다."))
        self._skip_act(m, [self._current_group()])
        return m

    def _skip_act(self, m, gs):
        """우클릭 메뉴의 '적용 제외'·'미처리로 되돌리기' 한 줄."""
        m.group("tool")
        back = self._decided_all(gs)
        a = m.addAction(self.mw._kt(tr("미처리로 되돌리기") if back else tr("적용 제외"), KEY_SKIP))
        a.setToolTip(self._skip_tip(back))
        a.triggered.connect(lambda _c=False: self.set_skip(gs, not back) if self._still(gs) else None)

    def _still(self, gs) -> bool:
        """메뉴를 띄운 사이 목록이 바뀌지 않았나."""
        have = {id(g) for g in self.groups}
        return not self._closed and all(id(x) in have for x in gs)

    def _groups_menu(self, pos):
        ix = self.lst_groups.indexAt(pos)
        if not ix.isValid():
            return
        from viewer.widgets.ctx_menu import CtxMenu
        if not self.lst_groups.selectionModel().isSelected(ix):    # Ctrl+우클릭 — 메뉴가 다룰 묶음을 먼저 강조한다
            self._go(ix.row())
        gs = self._selected_groups()
        m = CtxMenu(self)
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        todo = [g for g in gs if g[0] not in self.decided]
        if todo:
            on = any(self.group_state(g) != Qt.CheckState.Checked for g in todo)
            m.group("edit")
            a = m.addAction(self.mw._kt(tr("묶음 체크") if on else tr("묶음 체크 해제"), KEY_GROUP))
            a.triggered.connect(lambda _c=False: self._check(todo, on) if self._still(todo) else None)
            a = m.addAction(tr("묶음째 지우기"))
            a.setToolTip(self.btn_whole.toolTip())
            a.setEnabled(self.btn_whole.isEnabled())
            a.triggered.connect(lambda _c=False: self.delete_groups(todo) if self._still(todo) else None)
        self._skip_act(m, gs)
        m.popup(self.lst_groups.viewport().mapToGlobal(pos))

    # ── 적용 제외·정리함 (photo_similar_marks) ───────────────────
    def _selected_rows(self) -> list:
        return sorted(r for r in (ix.row() for ix in self.lst_groups.selectionModel().selectedRows()) if r < len(self.groups))

    def _selected_groups(self) -> list:
        """단추·키·메뉴가 다룰 묶음 — **화면에 강조된 것 그대로**. 없으면 빈 것이다(지금 줄로 넘어가지 않는다, 261211-245)."""
        return [self.groups[r] for r in self._selected_rows()]

    def _decided_all(self, gs) -> bool:
        return bool(gs) and all(g and g[0] in self.decided for g in gs)

    @staticmethod
    def _skip_tip(back) -> str:
        return (tr("정리함·적용 제외에서 꺼내 다시 미처리로 보냅니다. 닮은 사진이 없으면 목록에서 빠집니다.") if back
                else tr("이 묶음에는 비슷한 사진 찾기를 적용하지 않습니다. 다시 찾아도 미처리에 나오지 않습니다."))

    def toggle_skip(self):
        gs = self._selected_groups()
        if gs:
            self.set_skip(gs, not self._decided_all(gs))

    def set_skip(self, gs, on):
        """묶음들을 적용 제외로(`on`) 또는 미처리로 되돌린다 — 체크와 남길 사진은 푼다. 사진 파일은 건드리지 않는다."""
        from viewer.photo_similar_marks import SKIP, rows_for
        put, drop = {}, set()
        for g in gs:
            self.checked.difference_update(g)
            self.kept.difference_update(g)
            ks = [self.res.items[i].key for i in g]
            if on:
                put.update(rows_for(SKIP, ks))
            else:
                drop.update(ks)
                drop.update(o for k in ks for o in self.res.olds.get(k, ()))   # 아직 옮기지 않은 옛 열쇠도 — 다음에 되살아나지 않게
        self._save_marks(put, drop)

    def _save_marks(self, put, drop=()):
        """정한 것을 바로 화면에 쓰고 파일에는 배경에서 적는다 — 못 적으면 알린다."""
        from viewer import photo_similar_marks as pm
        for k in drop:
            self.res.marks.pop(k, None)
        self.res.marks.update(put)
        self._regroup(True)
        if self.res.marks_state == pm.OFF:
            return                                                 # 쓸 수 없는 기록 — 안내 줄에 이미 적었다
        SimilarMarkWorker._queue.append((put, set(drop)))
        w = SimilarMarkWorker()
        w.failed.connect(self._save_failed)
        self._run(w)

    def _save_failed(self):
        from viewer import photo_similar_marks as pm
        if not self._closed and self.res is not None:
            self.res.marks_state = pm.OFF
            self._info()

    def _sync_skip(self):
        gs = self._selected_groups()
        back = self._decided_all(gs)
        self.btn_skip.setText(tr("미처리로 되돌리기") if back else tr("적용 제외"))
        self.btn_skip.setToolTip(self._skip_tip(back))
        idle = not self._busy and not self._deleting
        self.btn_skip.setEnabled(bool(gs) and idle)
        todo = self._open_chosen()
        many = len(todo) > 1
        off = bool(todo) and all(self.group_state(g) == Qt.CheckState.Checked for g in todo)
        self.btn_group.setText((tr("고른 묶음 체크 해제") if off else tr("고른 묶음 체크")) if many else
                               tr("이 묶음 체크 해제") if off else tr("이 묶음 체크"))
        self.btn_group.setEnabled(bool(todo) and idle)
        self.btn_whole.setEnabled(bool(todo) and idle)

    def _list_menu(self, pos):
        w = self.lst_photos.itemAt(pos)
        if w is None:
            return
        sel = self.lst_photos.selectedItems()
        ids = [x.data(Qt.ItemDataRole.UserRole) for x in (sel if any(x is w for x in sel) else [w])]
        self.keep_menu(ids).popup(self.lst_photos.viewport().mapToGlobal(pos))

    def _pair_menu(self, side, gpos):
        g = self._current_group()
        if g:
            self.keep_menu([self._right(g) if side else self.keepers(g)[0]]).popup(gpos)

    # ── 체크 ─────────────────────────────────────────
    def _item_changed(self, w):
        i = w.data(Qt.ItemDataRole.UserRole)
        if w.checkState() == Qt.CheckState.Checked:
            self.checked.add(i)
            self.kept.discard(i)                                   # 지울 사진으로 바꿨다 — 남길 사진이 아니다
        else:
            self.checked.discard(i)
        self._checks_to_rows()

    def group_state(self, g):
        n = sum(1 for i in g if i in self.checked)
        return (Qt.CheckState.Unchecked if not n else
                Qt.CheckState.Checked if n >= len(g) - len(self.keepers(g)) else Qt.CheckState.PartiallyChecked)

    def check_group(self, g, on):
        """묶음 줄의 체크 — 켜면 남길 사진을 뺀 나머지 모두(남길 사진은 체크하지 않는다), 끄면 모두 해제."""
        self._check([g], on)

    def _check_all(self):
        self._check(self.todo, True)

    def _check(self, groups, on):
        for g in groups:
            self.checked.difference_update(g)
            if on and g[0] not in self.decided:
                self.checked.update(g)
                self.checked.difference_update(self.keepers(g))
        self._checks_to_rows()

    def _uncheck_all(self):
        self.checked.clear()
        self._checks_to_rows()

    def _checks_to_rows(self):
        g = self._current_group()
        kp = self.keepers(g) if g else []
        self.lst_photos.blockSignals(True)
        for r in range(self.lst_photos.count()):
            self._fill_row(self.lst_photos.item(r), kp)
        self.lst_photos.blockSignals(False)
        self.lst_photos.viewport().update()                        # 신호를 막은 동안의 바뀜도 그린다
        self._show_pair()
        self._sync()

    def _sync(self):
        from viewer.doc_info import fmt_bytes
        n, here = len(self.checked), self.view in (TODO, ALL)      # 체크가 보이지 않는 보기에서는 지우지 않는다
        for v, name in ((TODO, tr("미처리")), (TIDY, tr("정리함")), (SKIPPED, tr("적용 제외")), (ALL, tr("전체"))):
            self.views.button(v).setText("%s %d" % (name, len(self._view_groups(v))))
        size = sum(self.res.items[i].size for i in self.checked) if self.res else 0
        self.lbl_sel.setText(tr("체크한 사진 {n}장 · {size}").format(n=n, size=fmt_bytes(size)) if n else tr("체크한 사진이 없습니다."))
        idle = not self._busy and not self._deleting
        self.btn_del.setEnabled(n > 0 and here and idle)
        self.btn_none.setEnabled(n > 0 and here and idle)
        self.btn_all.setEnabled(bool(self.todo) and here and idle)
        self.btn_again.setEnabled(idle)
        self.chk_sub.setEnabled(idle and self.only is None)        # 고른 사진만 볼 때는 폴더를 훑지 않는다
        self.btn_wide.setEnabled(idle and bool(getattr(self.mw, "_folder", None) or self.folder))
        self.lst_groups.viewport().update()
        self._sync_skip()

    # ── 지우기 ────────────────────────────────────────
    def _drop_changed(self, ids) -> int:
        """`ids` 가운데 창을 띄운 뒤 바뀌거나 없어진 사진을 빼고 체크도 푼다 → 그 장수. stat 은 배경에서(네트워크 폴더).
        같은 묶음에 남길 사진이 없어졌는지도 본다 — 없어졌으면 지우려는 것이 마지막 한 장일 수 있다(261211-248)."""
        want = [(i, self.res.items[i].path, self.res.items[i].size, self.res.items[i].mtime_ns) for i in ids]
        rest = [(i, self.res.items[i].path) for g in self.todo if not ids.isdisjoint(g) for i in g if i not in ids]
        bad, gone = [], []

        def job():
            for i, p in rest:
                try:
                    os.stat(p)
                except FileNotFoundError:
                    gone.append(i)
                except OSError:
                    pass
            for i, p, size, mt in want:
                try:
                    st = os.stat(p)
                    if int(st.st_size) != size or int(st.st_mtime_ns) != mt:
                        bad.append(i)
                except FileNotFoundError:
                    gone.append(i)
                except OSError:
                    bad.append(i)

        err = self.mw._file_op_bg(job, tr("사진을 확인하는 중"), tr("비슷한 사진 찾기"))
        if err is not None:                                        # 확인하지 못했으면 지우지 않는다
            bad[:] = [w[0] for w in want]
        for i in gone:
            self.res.items[i].gone = True
        ids.difference_update(bad, gone)
        self.checked.difference_update(bad, gone)
        return len(bad) + len(gone)

    def delete_checked(self):
        """체크한 사진만 휴지통으로 — 앱의 사진 지우기 한 길."""
        self._delete(self.checked)

    def delete_groups(self, gs=None):
        """고른 묶음의 사진을 남길 사진까지 모두 휴지통으로(261211-240) — 확인은 사진 지우기의 창 하나에 모은다. 체크는 바꾸지 않는다."""
        gs = self._open_chosen() if gs is None else gs
        self._delete({i for g in gs if g[0] not in self.decided for i in g}, len(gs))

    def _delete(self, ids, whole=0):
        if not ids or self._busy or self._deleting or self.res is None:
            return
        self._deleting = True
        self._sync()
        try:
            self._delete_now(set(ids), whole)
        finally:
            self._deleting = False
            if not self._closed:
                self._sync()

    def _delete_now(self, ids, whole):
        """`ids` 를 지운다. `whole` = 묶음째 지우는 묶음 수(0 이면 체크한 사진)."""
        from viewer.pathutil import norm_key
        res, skipped, src = self.res, 0, list(self.todo)           # 묶음째면 처음 고른 묶음으로 센다 — 한 장만 남아 목록에서 빠져도
        n = self._drop_changed(ids)
        if self._closed or self.res is not res:
            return
        if n:
            self._regroup(True)
            QMessageBox.information(self, self.windowTitle(),
                                    (tr("찾은 뒤에 바뀌었거나 없어진 사진 {n}장은 지우지 않습니다. [다시 찾기] 로 다시 견줄 수 있습니다.") if whole else
                                     tr("찾은 뒤에 바뀌었거나 없어진 사진 {n}장은 체크를 풀었습니다. [다시 찾기] 로 다시 견줄 수 있습니다.")).format(n=n))
            if not whole:
                ids &= self.checked                                # 묶음에서 혼자 남아 체크가 풀린 사진은 지우지 않는다 — 화면에 없는 것을 지우고 '0묶음' 이라 물었다(261211-248)
            if not ids:
                return
        full = 0 if whole else sum(1 for g in self.todo if all(i in ids for i in g))
        if full:
            yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
            if QMessageBox.warning(self, self.windowTitle(),
                                   tr("{n}묶음은 사진을 모두 체크했습니다. 지우면 그 사진은 한 장도 남지 않습니다.\n그래도 지울까요?").format(n=full),
                                   yes | no, no) != yes:
                return
        bt = self.mw.bookmark_tree
        paths = [res.items[i].path for i in sorted(ids)]
        have = {norm_key(str(it.data(0, bt.DATA_FILE))) for it in bt._iter_file_nodes()}
        out = [p for p in paths if norm_key(p) not in have]
        if out:
            lost, skipped = set(out), len(out)
            paths = [p for p in paths if p not in lost]
            if not paths:
                QMessageBox.information(self, self.windowTitle(), self._skip_text(skipped))
                return
        if not bt.ensure_edit_mode(tr("사진 지우기")):
            return
        todo = set(paths)
        hit = [[i for i in (self.keepers(g) + g) if i in ids and res.items[i].path in todo] for g in (src if whole else self.todo)]
        hit = [x for x in hit if x]
        n, what = len(hit), ""
        if whole and hit:                                          # 무엇을 지우는지 확인 창에서 알아보게(261211-245)
            name = os.path.basename(res.items[hit[0][0]].path)
            what = "\n" + tr("지울 묶음: {name}").format(name=name if n == 1 else tr("{name} 외 {n}묶음").format(name=name, n=n - 1))
        was = {norm_key(res.items[i].path): i for i in ids if res.items[i].path in todo}
        rep: dict = {}
        try:
            self.mw._photo_delete(paths, permanent=False, report=rep, careful=bool(whole), note=(
                tr("비슷한 사진 {n}묶음을 남길 사진까지 모두 지웁니다.") if whole else tr("비슷한 사진 {n}묶음에서 체크한 사진입니다.")).format(n=n) + what)
        finally:                                                   # 도중에 무엇이 잘못돼도 지운 것은 목록에서 뺀다(261211-220)
            if not self._closed and self.res is res:
                self._after_delete(was, rep, skipped, ids)

    @staticmethod
    def _skip_text(n) -> str:
        return tr("사진 {n}장은 지금 책갈피창 목록에 없어 지우지 않았습니다. 사진 모드에서 그 폴더를 열고 다시 지우세요.").format(n=n)

    def _after_delete(self, was, rep, skipped, aim):
        """디스크에서 정말 없어진 것만 빼고 → 목록·썸네일·크게 보기를 새로 → 그다음 결과를 알린다. `was` = {경로 열쇠: 번호}, `aim` = 지우려던 번호들."""
        from viewer.doc_info import fmt_bytes
        from viewer.pathutil import norm_key
        from viewer.photo_similar_marks import DONE, rows_for, settled
        from viewer.widgets.bookmark_tree import _trash_fail_text
        items, gone = self.res.items, []
        freed = rep.get("freed")
        if freed is not None:                                      # 'PC 공간만 비우기'(261211-222) — 사진은 iCloud 에 그대로라 정리함으로 보내지 않는다
            from viewer import icloud_photos
            done = {norm_key(p) for p, (why, _b) in freed.items() if why in (icloud_photos.FREED, icloud_photos.ALREADY)}
            for k, i in was.items():
                items[i].cloud = items[i].cloud or k in done
            self._show_pair()
            QMessageBox.information(self, self.windowTitle(), "\n\n".join(
                [icloud_photos.result_text(freed)] + ([self._skip_text(skipped)] if skipped else [])))
            return
        groups, kept = [set(g) for g in self.todo], set(self.kept)

        def look():
            gone.extend(i for i in was.values() if not os.path.lexists(items[i].path))

        self.mw._file_op_bg(look, tr("사진을 확인하는 중"), tr("비슷한 사진 찾기"))
        if self._closed or not gone and not rep:                   # 확인 창에서 [아니요]
            return
        for i in gone:
            items[i].gone = True
        # 남은 것이 한 장이거나 모두 사람이 남기기로 한 사진이면 정리한 묶음이다(다른 닮은 사진이 남았으면 미처리에 그대로)
        put = {}
        for g in groups:
            rest = g - set(gone)
            if rest and settled(self.res.marks, [items[i].key for i in rest]):     # 이미 정한 묶음의 사진만 남았다 — 적용 제외를 정리함으로 덮지 않는다(261211-248)
                continue
            if rest and rest != g and not rest & aim and (len(rest) == 1 or rest <= kept):
                put.update(rows_for(DONE, [items[i].key for i in rest]))
        if put:
            self._save_marks(put)
            if self._closed or self.res is None:
                return
        else:
            self._regroup(True)
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)   # 새 목록을 먼저 그린 뒤에 알린다
        if self._closed:
            return
        ln, hit = [], set(gone)
        if gone:
            ln.append(tr("{g}묶음에서 사진 {n}장({size})을 휴지통으로 보냈습니다.").format(
                g=sum(1 for g in groups if g & hit), n=len(gone), size=fmt_bytes(sum(items[i].size for i in gone))))
        failed = rep.get("failed") or []
        if failed:
            ln.append(_trash_fail_text(failed))
        if skipped:
            ln.append(self._skip_text(skipped))
        if ln:
            (QMessageBox.warning if failed or not gone else QMessageBox.information)(self, self.windowTitle(), "\n\n".join(ln))

    # ── 창을 연 동안의 파일 바뀜 ────────────────────────────
    def _wire(self):
        for bt in (self.mw.bookmark_tree, getattr(self.mw, "bookmark_tree_right", None)):
            if bt is not None and not any(bt is b for b in self._wired):
                self._wired.append(bt)
                bt.fileOpCompleted.connect(self._file_op)
                bt.filesRelocated.connect(self._relocated)
                bt.folderRelocated.connect(self._folder_moved)

    def _file_op(self, old, new):
        if not self._closed and old and new != old:
            self._apply({old: new})

    def _relocated(self, pairs):
        if not self._closed:
            self._apply({str(a): str(b or "") for a, b in (pairs or []) if a and a != b})

    def _folder_moved(self, old, new):
        if self._closed or not old or not new:
            return
        pre = os.path.normcase(os.path.normpath(old))

        def moved(p):
            q = os.path.normcase(os.path.normpath(p))
            return os.path.normpath(p)[len(pre):] if q == pre or q.startswith(pre.rstrip(os.sep) + os.sep) else None

        rest = moved(self.folder)
        if rest is not None:
            self.folder = os.path.normpath(new) + rest
        if self.only is not None:
            from viewer.pathutil import norm_key
            ps = [(p, moved(p)) for p in self.only.values()]
            self.only = {norm_key(q): q for q in (p if r is None else os.path.normpath(new) + r for p, r in ps)}
        if self.res is not None:
            for it in self.res.items:
                rest = moved(it.path)
                if rest is not None:
                    it.path = os.path.normpath(new) + rest
            self._keys = _key_map(self.res.items)
            self._later()

    def _apply(self, moves):
        """{옛 경로: 새 경로(빈 글 = 지움)}"""
        from viewer.pathutil import norm_key
        hit = False
        if self.only is not None:
            for a, b in moves.items():
                if self.only.pop(norm_key(a), None) is not None and b:
                    self.only[norm_key(b)] = b
        if self.res is None:
            return
        for a, b in moves.items():
            i = self._keys.pop(norm_key(a), None)
            if i is None or self.res.items[i].gone:
                continue
            hit = True
            if b:
                self.res.items[i].path = b
                self._keys[norm_key(b)] = i
            else:
                self.res.items[i].gone = True
        if hit:
            self._later()

    def _later(self):
        """여러 장을 지우면 신호가 장마다 온다 — 다시 묶기는 한 번만."""
        if not self._pending:
            self._pending = True
            QTimer.singleShot(0, self._refresh)

    def _refresh(self):
        self._pending = False
        if not self._closed:
            self._regroup(True)

    # ── 닫기 ─────────────────────────────────────────
    def done(self, r):                                             # Esc·[닫기]·제목줄 ✕ 모두 이 길
        if not self._closed:
            self._closed = True
            self._cancel_works()
            for bt in self._wired:
                for sig, fn in ((bt.fileOpCompleted, self._file_op), (bt.filesRelocated, self._relocated),
                                (bt.folderRelocated, self._folder_moved)):
                    try:
                        sig.disconnect(fn)
                    except (TypeError, RuntimeError):
                        pass
            if self.mw.__dict__.get("_photo_similar") is self:
                self.mw._photo_similar = None
            if not self._busy:                                     # 찾는 중이면 `start` 가 끝나며 지운다
                self.deleteLater()
        super().done(r)
