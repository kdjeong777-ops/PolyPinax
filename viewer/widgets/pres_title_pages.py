# -*- coding: utf-8 -*-
"""발표 타이틀 — PDF 에서 보여줄 쪽 고르기(발표 SOT §6.11, 261211-180). 썸네일은 배경에서 보이는 칸부터."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QAbstractItemView, QDialog, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from viewer.i18n import tr
from viewer.widgets.tag_apply_dialog import ThumbWorker

BOX = 150
_THREADS: list = []                                            # 도는 일의 참조 — 창이 먼저 지워져도 스레드가 끝까지


class _PageThumbWorker(ThumbWorker):
    """한 PDF 의 쪽 그림 — 달라는 칸만. 문서는 이 스레드에서 한 번 연다."""

    def __init__(self, path, count: int, box: int):
        super().__init__(range(count), box)
        self._path, self._doc = str(path), None

    def run(self):
        try:
            super().run()
        finally:
            if self._doc is not None:
                self._doc.close()
                self._doc = None

    def _one(self, i):
        import fitz
        if self._doc is not None and self.made % 32 == 0:      # MuPDF 저장소가 쌓이지 않게 다시 연다(응답성 SOT §4.4)
            self._doc.close()
            self._doc = None
        if self._doc is None:
            self._doc = fitz.open(self._path)
        pg = self._doc.load_page(i)
        z = self.box / max(1.0, pg.rect.width, pg.rect.height)
        pm = pg.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
        return QImage(pm.samples, pm.width, pm.height, pm.stride, QImage.Format.Format_RGB888).copy()


class TitlePagesDialog(QDialog):
    """누를 때마다 켬·끔. 하나도 고르지 않으면 모든 쪽. `pages()` 는 1부터."""

    def __init__(self, path, name: str, count: int, selected=(), parent=None):
        super().__init__(parent)
        self.setObjectName("presTitlePages")
        self.setWindowTitle(tr("보여줄 쪽 고르기"))
        v = QVBoxLayout(self)
        lb = QLabel(tr("{name} — 타이틀에 보여줄 쪽을 누르세요. 고르지 않으면 모든 쪽을 보입니다.").format(name=name))
        lb.setTextFormat(Qt.TextFormat.PlainText)
        lb.setWordWrap(True)
        v.addWidget(lb)
        ls = self.ls = QListWidget()
        ls.setObjectName("title_pages")
        ls.setViewMode(QListView.ViewMode.IconMode)
        ls.setMovement(QListView.Movement.Static)
        ls.setResizeMode(QListView.ResizeMode.Adjust)
        ls.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        ls.setUniformItemSizes(True)
        self._dpr = self.devicePixelRatioF()
        ls.setIconSize(QSize(BOX, BOX))
        ls.setGridSize(QSize(BOX + 16, BOX + 34))
        ls.setMinimumSize(4 * (BOX + 16) + 30, 2 * (BOX + 34) + 10)
        blank = QPixmap(BOX, BOX)
        blank.fill(Qt.GlobalColor.transparent)
        blank = QIcon(blank)
        want = set(selected)
        for i in range(count):
            it = QListWidgetItem(blank, str(i + 1))
            ls.addItem(it)
            if i + 1 in want:
                it.setSelected(True)
        ls.itemSelectionChanged.connect(self._sync)
        v.addWidget(ls, 1)
        h = QHBoxLayout()
        self.lb_n = QLabel()
        self.lb_n.setObjectName("title_pages_n")
        h.addWidget(self.lb_n, 1)
        for text, slot, obj in ((tr("선택 해제"), ls.clearSelection, "title_pages_clear"), (tr("확인"), self.accept, "title_pages_ok"),
                                (tr("취소"), self.reject, "title_pages_cancel")):
            b = QPushButton(text)
            b.setObjectName(obj)
            b.setDefault(obj == "title_pages_ok")
            b.clicked.connect(lambda _=False, f=slot: f())
            h.addWidget(b)
        v.addLayout(h)
        self._sync()
        from viewer.workers import run_in_thread
        self._worker = _PageThumbWorker(path, count, int(BOX * self._dpr))
        self._worker.image.connect(self._on_image)
        run_in_thread(self._worker, _THREADS)
        self._t = QTimer(self)                                 # 스크롤·크기 바꿈을 모아 보이는 칸을 달라고 한다
        self._t.setSingleShot(True)
        self._t.setInterval(60)
        self._t.timeout.connect(self._want)
        bar = ls.verticalScrollBar()
        bar.valueChanged.connect(lambda _v: self._t.start())
        bar.rangeChanged.connect(lambda _a, _b: self._t.start())
        self._t.start()

    def pages(self) -> list:
        return sorted(self.ls.row(it) + 1 for it in self.ls.selectedItems())

    def _sync(self) -> None:
        p = self.pages()
        self.lb_n.setText(tr("고른 쪽 {n}개").format(n=len(p)) if p else tr("모든 쪽"))

    def _want(self) -> None:
        """보이는 칸 앞뒤 한 화면."""
        if self._worker is None:
            return
        r = self.ls.viewport().rect()
        r.adjust(0, -r.height(), 0, r.height())
        self._worker.want([i for i in range(self.ls.count()) if self.ls.visualItemRect(self.ls.item(i)).intersects(r)])

    def _on_image(self, i: int, img) -> None:
        it = self.ls.item(i)
        if it is not None:
            side = int(BOX * self._dpr)                        # 칸 가운데 + 테두리(흰 쪽이 흰 바탕에 묻히지 않게)
            pm = QPixmap(side, side)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            x, y = (side - img.width()) // 2, (side - img.height()) // 2
            p.drawImage(x, y, img)
            p.setPen(QColor("#9a9a9a"))
            p.drawRect(max(0, x), max(0, y), min(side, img.width()) - 1, min(side, img.height()) - 1)
            p.end()
            pm.setDevicePixelRatio(self._dpr)
            it.setIcon(QIcon(pm))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if "_t" in self.__dict__:
            self._t.start()

    def done(self, r):
        if self._worker is not None:
            self._worker.request_cancel()
            self._worker = None
        super().done(r)
