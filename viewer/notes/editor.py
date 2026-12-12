# -*- coding: utf-8 -*-
"""NoteEditor — 노트 본문 편집기(노트 SOT §6, 261211-57 P1).

쓰기 도구: 제목1·제목2·본문(`headingLevel` 1·2·0 + 글자 크기)·할 일(체크 목록 — 체크 표시를 누르면 바뀜)·날짜(달력에서 고른 날)·
바탕색(몇 색 + 지움)·실행 취소·다시 실행. 단축키는 편집기에 포커스가 있을 때만(`WidgetWithChildrenShortcut`).
붙여 넣는 HTML 은 꼴(글꼴·크기·색)을 걷어 낸 글로 — 노트마다 모양이 달라지지 않게(§6.2). 그림·쪽 넣기는 P3.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QDate, pyqtSignal
from PyQt6.QtGui import (QColor, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextFormat, QTextListFormat,
                         QFont)
from PyQt6.QtWidgets import QTextEdit

HEAD_PT = {1: 1.6, 2: 1.3}          # 제목 글자 = 본문 글자 × 배율
HILITE = ("#fff59d", "#c8e6c9", "#bbdefb", "#ffccbc", "#e1bee7")   # 바탕색(다크 테마에서도 검은 글이 읽히는 밝은 색 — 디자인 SOT 토큰 밖 고정 팔레트)


class NoteEditor(QTextEdit):
    """노트 편집기. `changed` — 사용자가 고쳤다(불러오기는 내지 않음)."""
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("note_editor")
        self.setAcceptRichText(True)
        self.setTabChangesFocus(False)
        self._loading = False
        self._base_pt = float(self.font().pointSizeF() if self.font().pointSizeF() > 0 else 10.0)
        self.textChanged.connect(self._on_changed)
        # 단축키는 편집기에 포커스가 있을 때만 — 창 전체 단축키(Ctrl+0 배율 등)보다 먼저 받는다(ShortcutOverride, 입력 장치 SOT 와 겹치지 않게)
        C, S = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
        self._keys = {(int(Qt.Key.Key_1), C): lambda: self.set_heading(1), (int(Qt.Key.Key_2), C): lambda: self.set_heading(2),
                      (int(Qt.Key.Key_0), C): lambda: self.set_heading(0), (int(Qt.Key.Key_C), C | S): self.toggle_todo}

    def _key_fn(self, e):
        mods = e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
                                | Qt.KeyboardModifier.AltModifier)
        return self._keys.get((int(e.key()), mods))

    def event(self, e):
        from PyQt6.QtCore import QEvent
        if e.type() == QEvent.Type.ShortcutOverride and self._key_fn(e) is not None:
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        fn = self._key_fn(e)
        if fn is not None:
            fn()
            return
        super().keyPressEvent(e)

    # ── 불러오기 ──
    def load_html(self, html: str) -> None:
        self._loading = True
        try:
            if html:
                self.setHtml(html)
            else:
                self.clear()
            self.document().clearUndoRedoStacks()       # 노트를 바꾸면 되돌리기 쌓임을 비운다(§6.1)
            self.document().setModified(False)
        finally:
            self._loading = False

    def _on_changed(self):
        if not self._loading and not self.isReadOnly():
            self.changed.emit()

    def is_blank(self) -> bool:
        return not self.toPlainText().strip()

    # ── 도구 ──
    def set_heading(self, level: int) -> None:
        if self.isReadOnly():
            return
        c = self.textCursor()
        c.beginEditBlock()
        bf = QTextBlockFormat()
        bf.setHeadingLevel(level)
        c.mergeBlockFormat(bf)
        cf = QTextCharFormat()
        cf.setFontPointSize(self._base_pt * HEAD_PT.get(level, 1.0))
        cf.setFontWeight(QFont.Weight.Bold if level else QFont.Weight.Normal)
        sel = QTextCursor(c)
        sel.select(QTextCursor.SelectionType.BlockUnderCursor)
        sel.mergeCharFormat(cf)
        c.mergeBlockCharFormat(cf)
        c.endEditBlock()
        self.setTextCursor(c)

    def heading_of_cursor(self) -> int:
        return int(self.textCursor().blockFormat().headingLevel())

    def toggle_todo(self) -> None:
        """지금 문단을 체크 목록으로(이미 체크 목록이면 목록에서 뺀다)."""
        if self.isReadOnly():
            return
        c = self.textCursor()
        c.beginEditBlock()
        bf = c.blockFormat()
        if bf.marker() != QTextBlockFormat.MarkerType.NoMarker and c.currentList() is not None:
            lst = c.currentList()
            lst.remove(c.block())
            nb = QTextBlockFormat()
            nb.setMarker(QTextBlockFormat.MarkerType.NoMarker)
            nb.setIndent(0)
            c.mergeBlockFormat(nb)
        else:
            if c.currentList() is None:
                lf = QTextListFormat()
                lf.setStyle(QTextListFormat.Style.ListDisc)
                c.createList(lf)
            nb = QTextBlockFormat()
            nb.setMarker(QTextBlockFormat.MarkerType.Unchecked)
            c.mergeBlockFormat(nb)
        c.endEditBlock()

    def todo_state(self, block=None):
        b = block if block is not None else self.textCursor().block()
        return b.blockFormat().marker()

    def set_checked(self, block, checked: bool) -> None:
        c = QTextCursor(block)
        bf = QTextBlockFormat()
        bf.setMarker(QTextBlockFormat.MarkerType.Checked if checked else QTextBlockFormat.MarkerType.Unchecked)
        c.mergeBlockFormat(bf)

    def mouseReleaseEvent(self, e):
        """체크 표시(문단 왼쪽 여백)를 누르면 체크가 바뀐다."""
        if e.button() == Qt.MouseButton.LeftButton and not self.isReadOnly():
            c = self.cursorForPosition(e.position().toPoint())
            b = c.block()
            mk = b.blockFormat().marker()
            if mk != QTextBlockFormat.MarkerType.NoMarker and b.textList() is not None:
                r = self.cursorRect(QTextCursor(b))
                if e.position().x() < r.left():
                    self.set_checked(b, mk == QTextBlockFormat.MarkerType.Unchecked)
                    return
        super().mouseReleaseEvent(e)

    def insert_date(self, d: QDate = None) -> None:
        if self.isReadOnly():
            return
        d = d or QDate.currentDate()
        self.textCursor().insertText(d.toString("yyyy-MM-dd"))

    def set_highlight(self, color) -> None:
        """고른 글의 바탕색 — None 이면 지움."""
        if self.isReadOnly():
            return
        c = self.textCursor()
        if not c.hasSelection():
            c.select(QTextCursor.SelectionType.WordUnderCursor)
        cf = QTextCharFormat()
        if color:
            cf.setBackground(QColor(color))
            c.mergeCharFormat(cf)
        else:
            c.beginEditBlock()
            cur = c.charFormat()
            cur.clearProperty(QTextFormat.Property.BackgroundBrush)
            c.setCharFormat(cur)
            c.endEditBlock()

    # ── 붙여넣기 (§6.2 — 꼴은 걷어 낸다; 그림·쪽·파일은 P3) ──
    def insertFromMimeData(self, src):
        if src is not None and src.hasHtml() and not src.hasImage():
            self.textCursor().insertText(src.text())
            return
        super().insertFromMimeData(src)
