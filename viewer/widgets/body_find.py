"""법령·건설기준·특허 창의 '본문 검색' 칸 + 본문 복사 한 길 — 법령 SOT §4.1 (261211-100·-101).

- `BodyFind` — 검색줄(이름 검색 칸 오른쪽, 같은 줄)에 넣는 칸·`N/M`·이전/다음. 결과 목록 `results` 는
  패널이 검색줄 바로 아래 **레이아웃에** 따로 넣는다(본문 위에 떠서 덮지 않는다 — 종전 떠 있는 상자
  `content_find_overlay` 는 높이 고정이라 결과가 없으면 흰 빈 칸이 본문을 가렸다). 목록은 일치가 있을 때만,
  높이는 줄 수만큼(최대 `MAX_ROWS`).
- 칸에서 ↓/↑ = 결과 목록 다음/이전 항목 → 본문이 그 일치로 바로 이동. Enter = 다음·Shift+Enter = 이전,
  Esc = 칸 비우기(비어 있으면 패널의 Esc — 창 닫기).
- `install_copy(view)` — 본문 `QTextBrowser` 의 복사 키·우클릭 '복사' 를 `clipboard_util.set_html`(즉시 데이터) 로.
  Qt 기본 복사는 Windows 에서 지연 렌더링이라 다른 프로그램이 클립보드를 쥐면 조용히 실패하고, 앱이 바쁘면
  붙이는 쪽이 섰다(스크린샷 SOT §8.3·§8.4).
"""
from __future__ import annotations

import re

from PyQt6.QtCore import Qt, QEvent, QObject, QPoint, QTimer
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QLineEdit, QLabel, QToolButton, QListWidget, QListWidgetItem,
)

from viewer.widgets import content_find as cf
from viewer.i18n import tr

MAX_ROWS = 6          # 결과 목록이 보일 때 높이(줄) 상한 — 넘으면 목록 안에서 스크롤


class BodyFind(QWidget):
    """검색줄에 넣는 본문 검색 칸. 결과 목록은 `self.results`(패널이 레이아웃에 넣는다)."""

    def __init__(self, viewer, parent=None):
        super().__init__(parent)
        self.viewer = viewer
        self._state: dict = {}
        self._redo = False
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        self.edit = QLineEdit()
        self.edit.setObjectName("bodyFind")
        from viewer.widgets.search_ghost import SearchGhost   # 검색창 SOT §6.1: 찾은 글은 떠나면 흐리게
        SearchGhost(self.edit, instant=True)
        self.edit.setPlaceholderText(tr("본문 검색"))
        self.edit.setClearButtonEnabled(True)
        self.edit.setMinimumWidth(120)
        from viewer.widgets.icons import themed_icon, bind_theme_refresh
        self._lead = self.edit.addAction(themed_icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.count = QLabel("0/0")
        self.count.setStyleSheet("color:#888;")
        self.count.setMinimumWidth(36)
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 디자인 SOT §2.25 C2: 툴팁 글에 키를 박지 않고 키캡 — 칸에서 Shift+Enter = 이전·Enter = 다음
        from viewer.widgets import key_hints
        self.btn_prev = QToolButton()
        self.btn_prev.setToolTip(tr("이전 일치"))
        key_hints.bind(self.btn_prev, fixed="Shift+Enter")
        self.btn_next = QToolButton()
        self.btn_next.setToolTip(tr("다음 일치"))
        key_hints.bind(self.btn_next, fixed="Enter")
        h.addWidget(self.edit, 1)
        h.addWidget(self.count)
        h.addWidget(self.btn_prev)
        h.addWidget(self.btn_next)

        self.results = QListWidget()
        self.results.setObjectName("bodyFindResults")
        self.results.setUniformItemSizes(True)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.results.setVisible(False)

        self.edit.textChanged.connect(lambda *_: self._on_text())
        self.edit.returnPressed.connect(self._on_enter)
        self.btn_prev.clicked.connect(lambda: self.nav(True))
        self.btn_next.clicked.connect(lambda: self.nav(False))
        self.results.currentRowChanged.connect(self._goto_row)
        self.results.itemClicked.connect(lambda it: self._goto_row(self.results.row(it)))
        self.edit.installEventFilter(self)
        self.results.installEventFilter(self)
        # 본문이 바뀌면(다른 법령·기준을 불러옴) 같은 검색어로 다시 찾는다
        viewer.textChanged.connect(self._content_changed)

        def _paint():
            self.btn_prev.setIcon(themed_icon("chevron_up", accent=True))
            self.btn_next.setIcon(themed_icon("chevron_down", accent=True))
            self._lead.setIcon(themed_icon("search"))
        bind_theme_refresh(self, _paint)

    # ----- 밖에서 부르는 것 -----
    def activate(self, seed: str | None = None) -> None:
        """칸에 초점·글 전체 선택. `seed` 가 오면(메인 검색바 Enter) 그 글로 찾는다 — 같은 글이면 다음 일치."""
        if seed is not None and seed.strip():
            if seed.strip() == self.edit.text().strip():
                self.nav(False)
            else:
                self.edit.setText(seed.strip())
        self.edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.edit.selectAll()

    def has_query(self) -> bool:
        return bool(self.edit.text().strip())

    def reset(self) -> None:
        self.edit.clear()          # → _on_text: 강조·목록 지움

    def nav(self, backward: bool) -> None:
        q = self.edit.text().strip()
        if not q:
            return
        cur, tot = cf.search(self.viewer, q, backward, self._state)
        self.count.setText(f"{cur}/{tot}")
        if self.results.count() != tot:
            self._fill()
        else:
            self._select_row(self._state.get("idx", -1))

    # ----- 안 -----
    def _on_text(self) -> None:
        self._state.pop("query", None)          # 입력이 바뀌면 늘 첫 일치부터
        cur, tot = cf.search(self.viewer, self.edit.text().strip(), False, self._state)
        self.count.setText(f"{cur}/{tot}")
        self._fill()

    def _content_changed(self) -> None:
        if self._redo or not self.has_query():
            return
        self._redo = True                       # setHtml 이 textChanged 를 여러 번 낼 수 있다 — 한 번만

        def run():
            self._redo = False
            self._on_text()
        QTimer.singleShot(0, run)

    def _on_enter(self) -> None:
        from PyQt6.QtWidgets import QApplication
        self.nav(bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier))

    def _fill(self) -> None:
        lw = self.results
        lw.blockSignals(True)
        lw.clear()
        for i, snip in enumerate(cf.snippets(self.viewer, self._state)):
            lw.addItem(QListWidgetItem(f"{i + 1}.  {snip}"))
        n = lw.count()
        if n:
            rows = min(n, MAX_ROWS)
            lw.setFixedHeight(rows * max(1, lw.sizeHintForRow(0)) + 2 * lw.frameWidth() + 2)
        lw.setVisible(n > 0)                    # 결과가 없으면 목록 자리도 없다(흰 빈 칸 없음)
        idx = self._state.get("idx", -1)
        if 0 <= idx < n:
            lw.setCurrentRow(idx)
        lw.blockSignals(False)

    def _select_row(self, idx: int) -> None:
        lw = self.results
        if 0 <= idx < lw.count() and lw.currentRow() != idx:
            lw.blockSignals(True)
            lw.setCurrentRow(idx)
            lw.blockSignals(False)
        if 0 <= idx < lw.count():
            lw.scrollToItem(lw.item(idx))

    def _goto_row(self, row: int) -> None:
        if row < 0:
            return
        cur, tot = cf.goto(self.viewer, self._state, row)
        self.count.setText(f"{cur}/{tot}")
        self._select_row(row)

    def _step(self, step: int) -> None:
        n = self.results.count()
        if not n:
            return
        row = self.results.currentRow()
        new = 0 if row < 0 else max(0, min(n - 1, row + step))
        if new != row:
            self.results.setCurrentRow(new)     # → currentRowChanged → _goto_row(본문 이동)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if obj is self.edit and t in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            k = ev.key()
            plain = not (ev.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier))
            if k == Qt.Key.Key_Escape and self.has_query():
                if t == QEvent.Type.ShortcutOverride:
                    ev.accept()                 # 패널 Esc(창 닫기)보다 먼저 — 칸 비우기
                else:
                    self.reset()
                return True
            if plain and k in (Qt.Key.Key_Down, Qt.Key.Key_Up) and t == QEvent.Type.KeyPress:
                self._step(1 if k == Qt.Key.Key_Down else -1)
                return True
        return super().eventFilter(obj, ev)


# ===== 본문 복사 — 한 길(261211-101) =====================================================

def copy_selection(view) -> bool:
    """본문에서 고른 글을 클립보드에(글 + HTML, 즉시 데이터). 고른 게 없으면 False."""
    cur = view.textCursor()
    if not cur.hasSelection():
        return False
    frag = cur.selection()
    text = frag.toPlainText().replace(" ", "\n").replace(" ", "\n").replace("\xa0", " ")
    html = frag.toHtml()
    m = re.search(r"<body[^>]*>(.*)</body>", html, re.S)
    body = (m.group(1) if m else html).replace("<!--StartFragment-->", "").replace("<!--EndFragment-->", "")
    from viewer import clipboard_util            # 스크린샷 SOT §8.4: 클립보드는 한 길
    clipboard_util.set_html(body, text)
    return True


class _CopyKeys(QObject):
    """복사 키(Ctrl+C·Ctrl+Insert)를 본문이 먼저 받아 `copy_selection` 으로."""

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and ev.matches(QKeySequence.StandardKey.Copy):
            if t == QEvent.Type.ShortcutOverride:
                ev.accept()                     # 창의 다른 Ctrl+C 단축키보다 먼저
            else:
                copy_selection(obj)
            return True
        return False


def copy_menu(view, pos: QPoint):
    """우클릭 메뉴 — Qt 표준 메뉴에서 '복사' 만 `copy_selection` 으로 바꾼 것. `pos` 는 viewport 좌표."""
    doc_pos = pos + QPoint(view.horizontalScrollBar().value(), view.verticalScrollBar().value())
    menu = view.createStandardContextMenu(doc_pos)
    for a in list(menu.actions()):
        if a.objectName() == "edit-copy":
            na = QAction(a.text(), menu)
            na.setObjectName("edit-copy")
            na.setShortcut(a.shortcut())
            na.setEnabled(a.isEnabled())
            na.triggered.connect(lambda _=False, v=view: copy_selection(v))
            menu.insertAction(a, na)
            menu.removeAction(a)
            break
    return menu


def install_copy(view) -> None:
    """본문 `QTextBrowser` 의 복사 키·우클릭 '복사' 를 한 길로(법령 SOT §4.1)."""
    f = _CopyKeys(view)
    view.installEventFilter(f)
    view._copy_keys = f
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def show(pos, v=view):
        menu = copy_menu(v, pos)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        menu.popup(v.viewport().mapToGlobal(pos))
    view.customContextMenuRequested.connect(show)
