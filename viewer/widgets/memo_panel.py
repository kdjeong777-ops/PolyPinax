# -*- coding: utf-8 -*-
"""우측 '메모' 탭 — 이 PDF 에 남이 단 메모 목록 (텍스트 창 SOT §12, 261211-210). 읽기만 한다."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton,
                             QVBoxLayout, QWidget)

from viewer.doc_info import fmt_pdf_date
from viewer.i18n import tr, trp

ROLE = Qt.ItemDataRole.UserRole
TIP_MAX = 600                  # 풍선에 보이는 글자 수 — 나머지는 목록에서


def kind_name(k: str) -> str:
    return {"note": trp("pdf_memo", "메모"), "box": tr("글상자"), "highlight": tr("하이라이트"), "underline": tr("밑줄"),
            "strike": tr("취소선"), "insert": tr("끼워 넣기")}.get(k) or trp("pdf_memo", "표시")


def head(r: dict, page: bool = True) -> str:
    """'12쪽 · 메모 · 작성자 · 2026-01-02 10:20'."""
    bits = [tr("{n}쪽").format(n=r["page"] + 1)] if page else []
    bits.append(tr("답글") if r["level"] else kind_name(r["kind"]))
    bits += [b for b in (r["author"], fmt_pdf_date(r["date"]) if r["date"] else "") if b]
    return " · ".join(bits)


def as_text(rows: list) -> str:
    """복사·저장하는 글 — 메모마다 머리 한 줄과 글, 답글은 들여 쓴다."""
    out = []
    for r in rows:
        pad = "    " * r["level"]
        if out and not r["level"]:
            out.append("")
        out.append(pad + "[" + head(r) + "]")
        out += [pad + s for s in r["text"].split("\n") if r["text"]]
    return "\n".join(out) + ("\n" if out else "")


def tip(rows: list) -> str:
    """본문 풍선 — 글을 그대로 보이도록 모두 이스케이프한다(메모 글은 HTML 이 아니다)."""
    from html import escape
    s = "\n\n".join(head(r, page=False) + ("\n" + r["text"] if r["text"] else "") for r in rows)
    if len(s) > TIP_MAX:
        s = s[:TIP_MAX].rstrip() + " …"
    return "<div style='white-space:pre-wrap; max-width:420px'>" + escape(s) + "</div>"


class MemoPanel(QWidget):
    jumpRequested = pyqtSignal(dict)
    saveRequested = pyqtSignal(str)                     # 저장할 글
    shown = pyqtSignal()                                # 보이게 됐다 — 이때 읽는다

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        top.addWidget(self.info, 1)
        self.btn_copy = QPushButton(tr("복사"))
        self.btn_copy.setToolTip(tr("고른 메모(없으면 모두)를 글로 복사합니다"))
        self.btn_copy.clicked.connect(self.copy)
        self.btn_save = QPushButton(tr("텍스트 저장"))
        self.btn_save.setToolTip(tr("고른 메모(없으면 모두)를 텍스트 파일로 저장합니다"))
        self.btn_save.clicked.connect(lambda: self.saveRequested.emit(as_text(self.chosen())))
        top.addWidget(self.btn_copy)
        top.addWidget(self.btn_save)
        lay.addLayout(top)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSpacing(2)
        self.list.setUniformItemSizes(False)
        self.list.setAlternatingRowColors(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemClicked.connect(self._go)
        self.list.itemActivated.connect(self._go)
        self.list.installEventFilter(self)
        lay.addWidget(self.list, 1)
        from viewer.widgets.icons import bind_theme_refresh
        bind_theme_refresh(self, self._paint_icons)
        self.set_message("")

    def _paint_icons(self) -> None:
        from viewer.widgets.icons import BTN_ICON_PX, file_kind_icon, themed_icon
        for b, ico in ((self.btn_copy, themed_icon("copy", size=BTN_ICON_PX, dpr=2.0)), (self.btn_save, file_kind_icon("TXT", size=BTN_ICON_PX))):
            b.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
            b.setIcon(ico)

    def set_message(self, s: str) -> None:
        self.list.clear()
        self.info.setText(s)
        self.btn_copy.setEnabled(False)
        self.btn_save.setEnabled(False)

    def set_rows(self, rows: list, more: bool = False) -> None:
        self.set_message("")
        if not rows:
            self.info.setText(tr("이 PDF 에는 메모가 없습니다."))
            return
        self.list.setUpdatesEnabled(False)
        for r in rows:
            pad = "      " * r["level"]
            it = QListWidgetItem(pad + head(r) + "\n" + "\n".join(pad + s for s in (r["text"] or "—").split("\n")))
            it.setData(ROLE, r)
            self.list.addItem(it)
        self.list.setUpdatesEnabled(True)
        n = len(rows)
        self.info.setText(tr("메모 {n}개까지만 보입니다").format(n=n) if more else tr("메모 {n}개").format(n=n))
        self.btn_copy.setEnabled(True)
        self.btn_save.setEnabled(True)

    def chosen(self) -> list:
        """고른 것 — 없으면 모두. 목록 차례대로."""
        rows = [self.list.item(i) for i in range(self.list.count())]
        return [it.data(ROLE) for it in rows if it.isSelected()] or [it.data(ROLE) for it in rows]

    def copy(self) -> None:
        """클립보드는 한 길(스크린샷 SOT §8.4, 261211-255) — 다른 프로그램이 쥐고 있으면 다시 시도하고, 끝내 못 넣으면
        창 상태 표시줄에 쥔 프로그램 이름과 함께 알린다(`MainWindow._copy_image_to_clipboard` 와 같은 꼴)."""
        if not self.list.count():
            return
        from viewer import clipboard_util

        def done(ok):
            if ok:
                return
            who = clipboard_util.holder_name()
            msg = (tr("클립보드에 복사하지 못했습니다 — {name} 프로그램이 클립보드를 쓰고 있습니다.").format(name=who) if who
                   else tr("클립보드에 복사하지 못했습니다 — 다른 프로그램이 클립보드를 쓰고 있습니다."))
            try:
                sb = self.window().statusBar()
            except Exception:
                sb = None
            if sb is not None:
                sb.showMessage(msg, 6000)
            else:
                self.info.setText(msg)
        clipboard_util.set_text(as_text(self.chosen()), done)

    def _go(self, it) -> None:
        self.jumpRequested.emit(it.data(ROLE))

    def _menu(self, pos) -> None:
        if not self.list.count():
            return
        m = QMenu(self)
        m.addAction(tr("복사"), self.copy)
        m.addAction(tr("모두 선택"), self.list.selectAll)
        from viewer.modal_util import run_menu
        run_menu(m, self.list.viewport().mapToGlobal(pos))

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.list and ev.type() in (ev.Type.ShortcutOverride, ev.Type.KeyPress) and ev.matches(QKeySequence.StandardKey.Copy):
            if ev.type() == ev.Type.KeyPress:
                self.copy()
            ev.accept()
            return True
        return False

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self.shown.emit()
