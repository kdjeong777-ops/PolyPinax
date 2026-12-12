# -*- coding: utf-8 -*-
"""NoteEditor — 노트 본문 편집기(노트 SOT §6, 261211-57 P1).

쓰기 도구: 제목1·제목2·본문(`headingLevel` 1·2·0 + 글자 크기)·할 일(체크 목록 — 체크 표시를 누르면 바뀜)·날짜(달력에서 고른 날)·
바탕색(몇 색 + 지움)·실행 취소·다시 실행. 단축키는 편집기에 포커스가 있을 때만(`event` 의 ShortcutOverride 로 먼저 받아 `keyPressEvent` 에서 —
창 전체 단축키보다 먼저).
붙여 넣는 HTML 은 꼴(글꼴·크기·색)을 걷어 낸 글로 — 노트마다 모양이 달라지지 않게(§6.2).
넣기(P3, §9): 끌어 놓기·붙여넣기는 `insertFromMimeData` 한 곳에서 `drop_handler`(컨트롤러)에 먼저 묻는다.
그림은 `note-media:<sha>` 자원 — 배경에서 미리 읽어 둔 것만 보이고(`set_media`), 없는 것은 자리표시(메인이 파일을 읽지 않음).
링크는 Ctrl+누르기(읽기 전용이면 그냥 누르기)로 `link_clicked`.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QDate, QUrl, pyqtSignal
from PyQt6.QtGui import (QColor, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextFormat, QTextListFormat,
                         QFont, QImage, QTextDocument)
from PyQt6.QtWidgets import QTextEdit

HEAD_PT = {1: 1.6, 2: 1.3}          # 제목 글자 = 본문 글자 × 배율
HILITE = ("#fff59d", "#c8e6c9", "#bbdefb", "#ffccbc", "#e1bee7")   # 바탕색(다크 테마에서도 검은 글이 읽히는 밝은 색 — 디자인 SOT 토큰 밖 고정 팔레트)


class NoteEditor(QTextEdit):
    """노트 편집기. `changed` — 사용자가 고쳤다(불러오기는 내지 않음)."""
    changed = pyqtSignal()
    link_clicked = pyqtSignal(str)
    focused = pyqtSignal()                  # 포커스를 받음 — 컨트롤러가 다른 편집기가 저장한 판인지 본다(§6.3, 261211-67 K10)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("note_editor")
        self.setAcceptRichText(True)
        self.setTabChangesFocus(False)
        self._loading = False
        self.drop_handler = None            # callable(mime, pos) -> bool — True 면 컨트롤러가 넣었다(§9)
        self._media = {}                    # sha → QImage(노트를 열 때 배경에서 읽은 것·방금 넣은 것)
        self._base_pt = float(self.font().pointSizeF() if self.font().pointSizeF() > 0 else 10.0)
        self._zoom = 1.0                    # 보기 배율(노트 SOT §12.4 — PolyNote 전체 화면) — 문서·저장 HTML 은 그대로
        self._zoom_dev = None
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

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.focused.emit()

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
        if self._zoom != 1.0:
            self._apply_zoom()

    # ── 보기 배율(§12.4) ──
    ZOOM_MIN, ZOOM_MAX = 0.5, 4.0

    def view_zoom(self) -> float:
        return self._zoom

    def set_view_zoom(self, f: float) -> float:
        """보기만 키운다 — 글자 줄 배치의 장치 해상도를 배율만큼(documentLayout().setPaintDevice). 저장 HTML·되돌리기 그대로."""
        f = max(self.ZOOM_MIN, min(self.ZOOM_MAX, float(f)))
        if abs(f - 1.0) < 0.005:
            f = 1.0
        if f != self._zoom:
            self._zoom = f
            self._apply_zoom()
        return self._zoom

    def _apply_zoom(self) -> None:
        from PyQt6.QtGui import QImage
        lay = self.document().documentLayout()
        if self._zoom == 1.0:
            self._zoom_dev = None
            lay.setPaintDevice(None)
        else:
            img = QImage(1, 1, QImage.Format.Format_ARGB32)
            dpm = int(round(self.logicalDpiX() * self._zoom / 0.0254))
            img.setDotsPerMeterX(dpm)
            img.setDotsPerMeterY(int(round(self.logicalDpiY() * self._zoom / 0.0254)))
            self._zoom_dev = img                         # 배치가 쓰는 동안 붙잡아 둔다
            lay.setPaintDevice(img)
        doc = self.document()
        doc.markContentsDirty(0, max(0, doc.characterCount()))
        self.viewport().update()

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
        """체크 표시(문단 왼쪽 여백)를 누르면 체크가 바뀐다. 링크는 Ctrl+누르기(읽기 전용이면 그냥)."""
        if e.button() == Qt.MouseButton.LeftButton:
            href = self.anchorAt(e.position().toPoint())
            if href and (self.isReadOnly() or e.modifiers() & Qt.KeyboardModifier.ControlModifier):
                self.link_clicked.emit(href)
                return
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

    # ── 그림 자원 (§6.2) ──
    @staticmethod
    def media_max_w() -> int:
        """줄인 그림의 폭 상한 — 가장 넓은 화면 폭(물리 화소, §13.1 '화면 폭에 맞춘'). 메인에서 불러 배경 일에 넘긴다."""
        from PyQt6.QtGui import QGuiApplication
        from viewer.notes.const import NOTE_IMG_MAX_PX
        w = 0
        for s in QGuiApplication.screens():
            w = max(w, int(s.geometry().width() * s.devicePixelRatio()))
        return min(w, NOTE_IMG_MAX_PX) if w else NOTE_IMG_MAX_PX

    @staticmethod
    def _placeholder() -> QImage:
        ph = QImage(48, 36, QImage.Format.Format_RGB32)               # 아직 안 읽은 그림·캐시 상한을 넘은 그림(§13.1)
        ph.fill(QColor("#d0d0d0"))
        return ph

    def media_bytes(self) -> int:
        return sum(i.sizeInBytes() for i in self._media.values())

    def _put(self, sha: str, img: QImage) -> None:
        self._media.pop(sha, None)
        self._media[sha] = img                                       # 맨 뒤 = 가장 최근
        self.document().addResource(QTextDocument.ResourceType.ImageResource.value, QUrl("note-media:" + sha), img)

    def _evict(self, keep: str = "") -> None:
        """`NOTE_IMG_CACHE_MAX_BYTES` 를 넘으면 오래 안 쓴 것부터 버린다(그 자리는 자리표시, 261211-67 K9)."""
        from viewer.notes.const import NOTE_IMG_CACHE_MAX_BYTES
        used = self.media_bytes()
        for sha in list(self._media):
            if used <= NOTE_IMG_CACHE_MAX_BYTES:
                break
            if sha == keep:
                continue
            used -= self._media.pop(sha).sizeInBytes()
            self.document().addResource(QTextDocument.ResourceType.ImageResource.value, QUrl("note-media:" + sha),
                                        self._placeholder())

    def set_media(self, images: dict) -> None:
        """sha → QImage(배경에서 줄인 것). 문서 자원에도 올린다(불러오기 전에 부른다) — 노트를 바꾸면 그 노트 것만 남는다."""
        self._media = {}
        for sha, img in (images or {}).items():
            self._put(sha, img)
        self._evict()

    def add_media(self, sha: str, img: QImage) -> None:
        """방금 넣은 그림 — 화면 폭으로 줄여 들고, 상한을 넘으면 오래 안 쓴 것부터 버린다(K9: 종전엔 상한이 없었다)."""
        from viewer.notes import media
        self._put(sha, media.fit_img(img, self.media_max_w()))
        self._evict(keep=sha)

    def loadResource(self, rtype, url):
        s = url.toString()
        if s.startswith("note-media:"):
            sha = s.split(":", 1)[1]
            img = self._media.pop(sha, None)
            if img is not None:
                self._media[sha] = img                               # 쓴 차례를 맨 뒤로(LRU)
                return img
            return self._placeholder()
        return super().loadResource(rtype, url)

    def fit_width(self, w: int) -> int:
        """편집기 안 그림 폭 — 창 폭에 맞춤(§9.5)."""
        return max(40, min(int(w), self.viewport().width() - 24))

    def _cursor_at(self, pos):
        c = self.textCursor()
        if pos is not None:
            c.setPosition(max(0, min(int(pos), self.document().characterCount() - 1)))
        return c

    def insert_image(self, sha: str, img: QImage, pos=None, caption_html: str = "") -> int:
        """그림(+ 아래 캡션) 넣기 — 넣은 뒤 커서 자리를 돌려준다(이어 넣기)."""
        self.add_media(sha, img)
        c = self._cursor_at(pos)
        c.insertHtml('<img src="note-media:%s" width="%d">' % (sha, self.fit_width(img.width())))
        if caption_html:
            c.insertBlock()
            c.insertHtml(caption_html)
        c.insertBlock()
        self.setTextCursor(c)
        return c.position()

    def insert_html_at(self, html: str, pos=None) -> int:
        c = self._cursor_at(pos)
        c.insertHtml(html)
        self.setTextCursor(c)
        return c.position()

    # ── 붙여넣기·끌어 놓기 (§6.2·§9) ──
    def canInsertFromMimeData(self, src):
        if src is not None and (src.hasUrls() or src.hasImage() or src.hasFormat("application/x-polypdf-pages")):
            return not self.isReadOnly()
        return super().canInsertFromMimeData(src)

    def insertFromMimeData(self, src):
        if self.isReadOnly():
            return
        if self.drop_handler is not None and src is not None:
            if self.drop_handler(src, self.textCursor().position()):
                return
        if src is not None and src.hasHtml() and not src.hasImage():
            self.textCursor().insertText(src.text())
            return
        super().insertFromMimeData(src)
