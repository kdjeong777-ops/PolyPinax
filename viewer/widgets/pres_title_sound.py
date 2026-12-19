# -*- coding: utf-8 -*-
"""발표 타이틀의 소리(발표 SOT §6.11, 261211-199·-201) — 스타일마다 소리 크기(`fill_sound_menu`·`SoundRow`), 항목마다 음악(`ItemList`·`fill_item_music`).

값은 `title_styles.Style` 의 `level`·`muted`·`music_of`. 크기를 바꾸면 떠 있는 타이틀에 바로 들리고, 저장은 막대를 놓을 때 한다."""
from __future__ import annotations

from functools import partial

from PyQt6.QtCore import QItemSelectionModel, QRect, QSize, Qt, QTimer
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QLabel, QListWidget, QMenu, QSlider, QStyle, QStyledItemDelegate,
                             QWidget)

from viewer.i18n import tr


class LevelBar(QWidget):
    """막대와 값 — `put(level, save)`. 끄는 동안은 저장하지 않고(save=False) 놓을 때 한 번."""

    def __init__(self, put, name: str, width: int = 150):
        super().__init__()
        self._put = put
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation, True)   # 메뉴 줄에 얹었을 때 누름이 그 줄을 고르지 않게
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 0, 6, 0)
        self.bar = QSlider(Qt.Orientation.Horizontal)
        self.bar.setObjectName(name)
        self.bar.setRange(0, 100)
        self.bar.setPageStep(10)
        self.bar.setAccessibleName(tr("소리 크기"))
        self.val = QLabel()
        self.val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.val.setFixedWidth(self.val.fontMetrics().horizontalAdvance("100%") + 6)
        h.addWidget(self.bar, 1)
        h.addWidget(self.val)
        self.setFixedWidth(width)
        self.show_level(0)
        self.bar.valueChanged.connect(self._moved)
        self.bar.sliderReleased.connect(lambda: self._put(self.bar.value(), True))

    def show_level(self, v: int) -> None:
        self.bar.blockSignals(True)
        self.bar.setValue(v)
        self.bar.blockSignals(False)
        self.val.setText("%d%%" % v)

    def _moved(self, v: int) -> None:
        self.val.setText("%d%%" % v)
        self._put(v, not self.bar.isSliderDown())


def fill_sound_menu(menu, ctl, st) -> None:
    """`소리 ▸` — 크기 막대(그 줄 오른쪽)와 음소거."""
    from viewer.widgets.pres_title_time import _InRow

    def put(v, save):
        ctl.set_volume(st, level=v, save=save)
        mute.setChecked(st.muted())
    row = menu.addAction(tr("소리 크기"))
    bar = LevelBar(put, "title_vol")
    bar.show_level(ctl.level(st))
    mute = menu.addAction(tr("음소거"))
    mute.setObjectName("title_mute")
    mute.setCheckable(True)
    mute.setChecked(st.muted())
    mute.triggered.connect(lambda on: ctl.set_volume(st, mute=on))
    _InRow(menu, ((row, bar),))


class SoundRow(QWidget):
    """타이틀 관리 창의 '소리 크기' 한 줄."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl, self.st = ctl, None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        lb = QLabel(tr("소리 크기"))
        h.addWidget(lb)
        self.bar = LevelBar(self._level, "title_row_vol", 240)
        h.addWidget(self.bar)
        self.mute = QCheckBox(tr("음소거"))
        self.mute.setObjectName("title_row_mute")
        self.mute.clicked.connect(lambda on: self.st is not None and self.ctl.set_volume(self.st, mute=on))
        h.addWidget(self.mute)
        h.addStretch(1)
        self.setToolTip(tr("타이틀 음악과 타이틀 동영상의 소리 크기입니다. 다른 동영상의 소리 크기와 따로입니다."))

    def load(self, st, editable: bool) -> None:
        self.st = st
        self.bar.show_level(self.ctl.level(st) if st is not None else 0)
        self.mute.setChecked(st is not None and st.muted())
        self.setEnabled(editable)

    def _level(self, v: int, save: bool) -> None:
        if self.st is not None:
            self.ctl.set_volume(self.st, level=v, save=save)
            self.mute.setChecked(self.st.muted())


# ── 항목마다 음악(261211-201) ───────────────────────────────────────────
def music_text(st, name: str) -> str:
    """항목 이름표의 글."""
    m = st.music_of(name)
    if m is None:
        return tr("스타일 음악") if st.music else tr("음악 없음")
    if not m:
        return tr("음악 없음")
    return m if st.path(m).is_file() else tr("{name} (없음)").format(name=m)


def fill_item_music(menu, dlg, rows) -> None:
    """고른 항목들의 음악 — 스타일 음악 · 담긴 음악들 · 음악 없음 · 다른 음악 고르기."""
    menu.clear()
    st = dlg.st
    names = [st.items[r] for r in rows]
    cur = {st.music_of(n) for n in names}

    def add(text, value, obj):
        a = menu.addAction(text.replace("&", "&&"))
        a.setObjectName(obj)
        a.setCheckable(True)
        a.setChecked(cur == {value})
        a.triggered.connect(lambda _=False: QTimer.singleShot(0, partial(dlg.put_item_music, names, value)))
    add(tr("스타일 음악 ({name})").format(name=st.music or tr("없음")), None, "title_item_music_style")
    for m in st.musics():
        add(m, m, "title_item_music_file")
    add(tr("음악 없음"), "", "title_item_music_none")
    menu.addSeparator()
    a = menu.addAction(tr("다른 음악 고르기"))
    a.setObjectName("title_item_music_pick")
    a.triggered.connect(lambda _=False: QTimer.singleShot(0, partial(dlg.pick_item_music, names)))


class _ItemDelegate(QStyledItemDelegate):
    """줄 왼쪽은 이름(고칠 수 있음), 오른쪽은 음악 이름표."""

    def initStyleOption(self, opt, index):
        super().initStyleOption(opt, index)
        w = opt.rect.width() - self.parent().tag_width() - 12
        opt.text = opt.fontMetrics.elidedText(opt.text, Qt.TextElideMode.ElideRight, max(20, w))

    def updateEditorGeometry(self, editor, opt, _index):
        editor.setGeometry(opt.rect.adjusted(0, 0, -self.parent().tag_width(), 0))

    def sizeHint(self, opt, index):
        s = super().sizeHint(opt, index)
        return QSize(s.width(), max(s.height(), opt.fontMetrics.height() + 10))

    def paint(self, p, opt, index):
        super().paint(p, opt, index)
        ls = self.parent()
        st = ls.dlg.st
        if st is None or not 0 <= index.row() < len(st.items):
            return
        from viewer.widgets.icons import themed_icon
        n = st.items[index.row()]
        m = st.music_of(n)
        on = bool(st.music if m is None else m)
        sel = bool(opt.state & QStyle.StateFlag.State_Selected)
        r = ls.tag_rect(opt.rect)
        col = opt.palette.color(opt.palette.ColorRole.HighlightedText if sel else opt.palette.ColorRole.Text)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        line = type(col)(col)
        line.setAlpha(90)
        p.setPen(line)
        p.drawRoundedRect(r.adjusted(0, 0, -1, -1), 4, 4)
        themed_icon("music" if on else "music_off", col.lightness() > 128, 16, dpr=2.0).paint(p, QRect(r.left() + 4, r.center().y() - 7, 16, 16))
        p.setPen(col)
        t = r.adjusted(24, 0, -6, 0)
        p.drawText(t, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   opt.fontMetrics.elidedText(music_text(st, n), Qt.TextElideMode.ElideMiddle, t.width()))
        p.restore()


class ItemList(QListWidget):
    """타이틀 항목 목록 — 줄 오른쪽 이름표를 누르면 그 항목(고른 줄이면 고른 것 모두)의 음악을 고른다."""

    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg, self._press = dlg, -1
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setItemDelegate(_ItemDelegate(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def tag_width(self) -> int:
        return max(110, min(240, self.viewport().width() * 2 // 5))

    def tag_rect(self, row: QRect) -> QRect:
        return QRect(row.right() - self.tag_width() + 1, row.top() + 2, self.tag_width() - 3, row.height() - 4)

    def setCurrentRow(self, row: int) -> None:
        """그 줄만 고른다 — 기본은 여러 줄 고르기에서 앞에 고른 것을 남긴다."""
        super().setCurrentRow(row, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def rows(self) -> list:
        return sorted(i.row() for i in self.selectedIndexes())

    def _tag_at(self, pos) -> int:
        i = self.indexAt(pos)
        return i.row() if i.isValid() and self.tag_rect(self.visualRect(i)).contains(pos) else -1

    def _free(self) -> bool:
        return self.dlg.st is not None and not self.dlg.st.read_only

    def mousePressEvent(self, e):
        self._press = self._tag_at(e.position().toPoint()) if e.button() == Qt.MouseButton.LeftButton and self._free() else -1
        if self._press < 0:
            super().mousePressEvent(e)
        elif self._press not in self.rows():                   # 고른 줄이 여럿이면 그대로 둔다
            self.setCurrentRow(self._press)

    def mouseMoveEvent(self, e):
        if self._press < 0:
            super().mouseMoveEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self._tag_at(e.position().toPoint()) < 0:           # 이름표는 이름 고치기가 아니다
            super().mouseDoubleClickEvent(e)

    def mouseReleaseEvent(self, e):
        r, self._press = self._press, -1
        if r < 0:
            super().mouseReleaseEvent(e)
            return
        if self._tag_at(e.position().toPoint()) == r:
            m = QMenu(self)
            m.setObjectName("title_item_music")
            m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            fill_item_music(m, self.dlg, self.rows() or [r])
            m.popup(self.viewport().mapToGlobal(self.tag_rect(self.visualRect(self.model().index(r, 0))).bottomLeft()))
