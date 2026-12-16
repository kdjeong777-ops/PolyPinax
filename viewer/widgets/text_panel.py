# -*- coding: utf-8 -*-
"""260908-2: 우측 '텍스트' 창 (텍스트 창 SOT).

현재 쪽의 본문을 글로 보여 주고, 고치고, 칠하고, 내보낸다.
  - 표시 범위는 **현재 쪽**(사용자 결정 260908) — 수백 쪽 문서에서도 즉시 뜬다.
  - 스타일은 **제목 / 내용** 둘. 글꼴·굵기·크기·자간·줄간격을 스타일마다 정한다.
  - 고친 줄은 교정 저장소에 남고(즉시 반영), [PDF 에 반영] 을 누르면 OCR 텍스트층까지 적는다.
  - 줄을 고르거나 고치면 **본문 뷰어의 그 자리를 강조**한다(사용자 요청 260908).
"""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt, QSize, pyqtSignal, QTimer
from viewer.i18n import tr                   # 261008: 화면 문구(다국어 SOT §6)
from PyQt6.QtGui import QFont, QTextCharFormat, QColor, QTextCursor
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
                             QToolButton, QCheckBox, QTextEdit, QPushButton,
                             QDoubleSpinBox, QMenu, QPlainTextEdit)

# 기본 스타일(설정에 없으면 이것으로 시작) — SOT §3.4
DEFAULT_STYLES = {
    "title": {"family": "맑은 고딕", "size_pt": 15.0, "bold": True,
              "spacing_pt": 0.0, "line_spacing": 1.3},
    "body": {"family": "맑은 고딕", "size_pt": 11.0, "bold": False,
             "spacing_pt": 0.0, "line_spacing": 1.2},
}
HL_COLOR = "#ffe680"
HL_STROKE = "#ffd400"    # 261205-2(입력 SOT §2.7 '색', 사용자 결정 '항상 노랑'): 본문 글줄 하이라이트 획 — 펜·색상버튼과 상관없이
HL_TEXT = "#1a1a1a"      # 261203-23(SOT §6, 디자인 SOT §2.6): 칠한 글자는 테마와 상관없이 어둡게 — 다크 글자 #e6e6e6 은 노랑 위에서 1.00:1
STYLE_EDIT = "__edit__"  # 261204-31(SOT §3.4): 스타일 칸 끝 '스타일 수정' 항목 — 스타일이 아니다


class _HintWidget(QWidget):
    """261203-22·261204-31: 흐름 배치 묶음 — 한 줄에 함께 놓일 때만 바라는 폭(`hint_w`)을 한 줄 폭으로 알린다.
    FlowLayout 의 sizeHint 는 가장 큰 칸 하나 폭이라 그대로면 가로 줄에서 좁게 눌려 다시 접힌다."""
    hint_w = 0

    def sizeHint(self):
        s = super().sizeHint()
        return QSize(max(s.width(), self.hint_w), s.height()) if self.hint_w else s


class _LockedLinesEdit(QTextEdit):
    """260908-6(SOT §5.1.1): **줄 수가 변하지 않는** 편집기.

    사용자 보고: 잡음 줄을 통째로 지우고 [PDF 에 반영] 했더니 엉뚱한 줄이 지워지고
    아래 글이 밀려 맞춰졌다. 원인은 이 창이 **편집기의 블록 번호**를 줄 번호로 쓰는데
    줄을 지우면 아래 번호가 하나씩 당겨져, 그 뒤의 편집이 전부 한 칸 어긋난 줄에
    기록된 것이었다.

    그래서 줄을 **합치거나 늘리는 입력 자체를 막는다**.
      - Enter/Return — 새 줄을 만들지 않는다
      - 줄 처음에서 Backspace / 줄 끝에서 Delete — 윗줄·아랫줄과 합쳐진다
      - 여러 줄에 걸친 선택을 한 번에 지우기 — 줄이 합쳐진다(줄마다 비운다)
      - 줄바꿈이 든 붙여넣기 — 줄바꿈을 공백으로 바꿔 넣는다

    **지우기는 '내용을 비우는 것'** 이다. 빈 줄 = "이 줄의 글자를 PDF 에서 지운다".
    """

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._merge_cb = None      # 260910-11: 패널이 '줄 합치기' 를 맡는다
        # 261014-1(입력 SOT §3.1): Tab 은 **다음 칸으로**. 종전에는 탭 문자가 줄에 들어가([PDF 에 반영] 하면
        #   PDF 글자에도 들어갔다) Tab 으로 이 창을 빠져나갈 수 없었다.
        self.setTabChangesFocus(True)
        self._step_cb = None       # 261129-10(SOT §4.1): 패널이 '쪽 넘김 요청' 을 맡는다(키)
        self._wheel_cb = None      # 〃 (휠 — 스크롤한 뒤 흐름 판정)

    def _at_end_for_key(self, k, d: int) -> bool:
        """키가 더 갈 곳이 없나 — ↓/↑ 는 커서가 마지막(첫) **화면 줄**, PageDown/PageUp 은 스크롤이 끝(맨 위)."""
        if k in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
            sb = self.verticalScrollBar()
            return sb.value() >= sb.maximum() if d > 0 else sb.value() <= sb.minimum()
        c = QTextCursor(self.textCursor())
        c.clearSelection()
        op = QTextCursor.MoveOperation.Down if d > 0 else QTextCursor.MoveOperation.Up
        return not c.movePosition(op)

    def wheelEvent(self, e):
        """261129-10(SOT §4.1): 스크롤은 편집기 기본 그대로 — 그 뒤 패널이 '끝에서 새 흐름' 인지 본다."""
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier or self._wheel_cb is None:
            super().wheelEvent(e)
            return
        # 261203-3(SOT §4.1, 사용자 지시 '여분의 스크롤 무시'): 쪽을 넘긴 흐름의 남은 휠·관성은 버린다 — 새 쪽의 처음·끝이 그대로 보이게
        gate = getattr(self, "_swallow_cb", None)
        if gate is not None and gate(e):
            e.accept()
            return
        sb = self.verticalScrollBar()
        before = sb.value()
        super().wheelEvent(e)
        self._wheel_cb(e, sb.value() - before)

    def keyPressEvent(self, e):
        k = e.key()
        cur = self.textCursor()
        # 261129-10(텍스트 창 SOT §4.1): 끝(첫) 줄에서 더 가면 앞·뒤 쪽 — 꾹 누름(자동 반복)으로는 넘기지 않는다
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp) \
                and self._step_cb is not None:
            mods = e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
                                    | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier)
            d = 1 if k in (Qt.Key.Key_Down, Qt.Key.Key_PageDown) else -1
            if not mods and self._at_end_for_key(k, d):
                if not e.isAutoRepeat():
                    self._step_cb(d)
                e.accept()
                return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return                                   # 새 줄 없음
        if cur.hasSelection() and k in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            if self._clear_selection_per_line(cur):
                return
        # 260910-11(사용자 요청, SOT §5.1.2): 합치기는 **막지 않고 제대로 한다.**
        #   종전에는 입력 자체를 막았다 — 줄 번호가 당겨져 그 뒤 편집이 어긋나기
        #   때문이었다. 이제 줄과 **자리(사각형)를 함께** 합쳐 번호를 맞춰 둔다.
        if (k == Qt.Key.Key_Backspace and not cur.hasSelection()
                and cur.positionInBlock() == 0):
            i = cur.blockNumber()
            if i > 0 and self._merge_cb is not None:
                self._merge_cb(i - 1)
            return
        if (k == Qt.Key.Key_Delete and not cur.hasSelection()
                and cur.positionInBlock() == len(cur.block().text())):
            i = cur.blockNumber()
            if i < self.document().blockCount() - 1 and self._merge_cb is not None:
                self._merge_cb(i)
            return
        super().keyPressEvent(e)

    def _clear_selection_per_line(self, cur) -> bool:
        """여러 줄 선택을 지울 때 **줄마다 비운다**(줄바꿈은 남긴다). 처리했으면 True."""
        doc = self.document()
        a = doc.findBlock(cur.selectionStart())
        b = doc.findBlock(cur.selectionEnd())
        if a.blockNumber() == b.blockNumber():
            return False
        s0, s1 = cur.selectionStart(), cur.selectionEnd()
        cur.beginEditBlock()
        blk = b
        while blk.isValid() and blk.blockNumber() >= a.blockNumber():
            lo = max(s0, blk.position())
            hi = min(s1, blk.position() + len(blk.text()))
            if hi > lo:
                c = QTextCursor(doc)
                c.setPosition(lo)
                c.setPosition(hi, QTextCursor.MoveMode.KeepAnchor)
                c.removeSelectedText()
            blk = blk.previous()
        cur.endEditBlock()
        end = QTextCursor(doc)                       # 선택을 풀고 시작점에 둔다
        end.setPosition(min(s0, doc.characterCount() - 1))
        self.setTextCursor(end)
        return True

    def insertFromMimeData(self, src):
        """붙여넣기의 줄바꿈을 공백으로 — 줄이 늘지 않게."""
        txt = src.text() if src is not None else ""
        if not txt:
            return
        for ch in (chr(13) + chr(10), chr(13), chr(10)):
            txt = txt.replace(ch, ' ')
        flat = txt
        self.textCursor().insertText(flat)


class _Gutter(QWidget):
    """261211-132(SOT §2.4): 글 칸 왼쪽 여백 — 줄(블록)마다 보기만 하는 글(동영상 자막의 시작–끝). 글 칸 밖이라 고칠 수 없다."""

    def __init__(self, view, on_click):
        super().__init__(view)
        self.view = view
        self.labels = None
        self._on_click = on_click
        self.setObjectName("textGutter")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        view.verticalScrollBar().valueChanged.connect(lambda _v: self.update())
        view.document().documentLayout().documentSizeChanged.connect(lambda _s: self.update())
        view.installEventFilter(self)
        self.hide()

    def set_labels(self, labels, tip="") -> None:
        self.labels = list(labels) if labels is not None else None
        self.setToolTip(tip or "")
        on = self.labels is not None
        w = 0
        if on:
            f = self.font()
            f.setPointSizeF(max(7.0, f.pointSizeF() * 0.85))
            self.setFont(f)
            sample = max(self.labels, key=len) if self.labels else "0:00.0–0:00.0"
            w = self.fontMetrics().horizontalAdvance(sample) + 12
        self.view.setViewportMargins(w, 0, 0, 0)
        self.setVisible(on)
        self._place()
        self.update()

    def _place(self) -> None:
        vr = self.view.viewport().geometry()
        m = self.view.viewportMargins().left()
        self.setGeometry(vr.left() - m, vr.top(), m, vr.height())

    def eventFilter(self, obj, ev):
        from PyQt6.QtCore import QEvent
        if obj is self.view and ev.type() == QEvent.Type.Resize:
            self._place()
        return False

    def block_at(self, y: int) -> int:
        doc = self.view.document()
        lay = doc.documentLayout()
        off = self.view.verticalScrollBar().value()
        blk = doc.begin()
        while blk.isValid():
            r = lay.blockBoundingRect(blk)
            if r.top() - off <= y < r.bottom() - off:
                return blk.blockNumber()
            blk = blk.next()
        return -1

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.labels is not None:
            i = self.block_at(int(e.position().y()))
            if i >= 0:
                self._on_click(i)
                e.accept()
                return
        super().mousePressEvent(e)

    def paintEvent(self, e):
        if not self.labels:
            return
        from PyQt6.QtGui import QPainter
        p = QPainter(self)
        p.setPen(QColor("#888"))
        doc = self.view.document()
        lay = doc.documentLayout()
        off = self.view.verticalScrollBar().value()
        h = self.height()
        blk = doc.begin()
        fm = self.fontMetrics()
        while blk.isValid():
            r = lay.blockBoundingRect(blk)
            top = r.top() - off
            if top > h:
                break
            n = blk.blockNumber()
            if r.bottom() - off >= 0 and n < len(self.labels):
                p.drawText(6, int(top + fm.ascent() + 2), self.labels[n])
            blk = blk.next()
        p.end()


class TextPanel(QWidget):
    """페이지 본문 표시·편집 창."""

    TOOL_BTN_H = 26     # 261204-8(SOT §2 '그림 단추'): 셋째 줄 그림 단추 높이 — 디자인 SOT §2.10·§4.6(아이콘 BTN_ICON_PX + 위아래 여백)

    # 줄을 고르거나 고쳤다 — (쪽, [사각형…]) 을 본문 뷰어가 받아 강조한다
    lineFocused = pyqtSignal(int, object)
    # 고친 줄 (쪽, 줄, 글) — 앱이 저장소에 남긴다
    lineEdited = pyqtSignal(int, int, str, str)   # 쪽, 줄, 고친 글, 원래 글
    applyToPdfRequested = pyqtSignal()          # [PDF 에 반영]
    bookmarkFromHighlight = pyqtSignal(object)  # [{page,title,level}, …]
    exportWordRequested = pyqtSignal(str)       # "page" | "range" | "all"
    ocrRequested = pyqtSignal()                 # 스캔본인데 OCR 결과가 없을 때
    # 260912-7(입력 SOT §2.7) → 261204-6(SOT §6.1, 항상) → 261204-9(토글·고른 글만): 고른 글의 본문 자리 — (쪽, [사각형…]).
    #   앱 `_hl_toggle` 이 전부 칠해져 있으면 잘라 지우고, 아니면 본문에 획 하나를 얹는다. 원문 칸·번역창은 그 획에서 다시
    #   칠해진다(`set_hl_marks`) — 이 창은 하이라이트를 따로 저장하지 않는다
    highlightToggled = pyqtSignal(int, object)
    highlightCut = pyqtSignal(int, object)        # 261204-9: 우클릭 '하이라이트 지우기' — 이 자리의 칠을 잘라 지워라 (쪽, [사각형…])
    highlightClearPage = pyqtSignal(int)          # 261205-2: 우클릭 '이 쪽 하이라이트 모두 지우기' (쪽)
    # 261118(SOT §2.2): 명함 메모를 고쳤다 — (명함 DB id, 메모). 앱이 명함 DB 에 남긴다
    cardMemoEdited = pyqtSignal(int, str)
    # 261129-10(SOT §4.1): 첫·끝 줄에서 더 갔다 — 앱이 본문의 한 쪽 넘김(±1)을 부른다
    pageStepRequested = pyqtSignal(int)
    # 261203-3(SOT §11.6): 쪽이 바뀌어 첫(끝) 줄이 현재 위치가 됐다 — (쪽, [사각형…]). 앱은 본문이 그 쪽일 때만 칠하고 쪽을 옮기지 않는다
    currentLineShown = pyqtSignal(int, object)
    # 261203-5(SOT §11.5 폭): 보이게 됐거나 보기가 바뀌었다 — 앱이 본문 : 오른쪽 창 폭을 `width_ratio()` 로 맞춘다
    widthWanted = pyqtSignal()
    stylesEdited = pyqtSignal()                   # 261204-31(SOT §3.4): '스타일 수정' 창 [확인] — 앱이 설정에 저장
    gutterClicked = pyqtSignal(int)               # 261211-132(SOT §2.4): 왼쪽 여백(보기만 하는 시각)을 눌렀다 — 줄
    applySubsRequested = pyqtSignal()             # 261211-132(SOT §2.4): '자막으로 적용'
    trViewChanged = pyqtSignal(str)               # 261211-132(SOT §2.4): 보기 — orig(원문만)·side(나란히)·only(번역만)
    # 261203-12: 쪽 넘김 상수(FLIP_WAIT_MS·SWALLOW_MAX_MS·LAND_MS)는 공용 도우미 `wheel_pager.EdgeWheelPager` 가 갖는다

    def __init__(self, parent=None):
        super().__init__(parent)
        self._styles = {k: dict(v) for k, v in DEFAULT_STYLES.items()}
        self._view_scale = 1.0          # 261021-5(입력 SOT §3.2): Ctrl++/−/0 — 보이는 글자만, 스타일 크기는 그대로
        self._rows = []                 # text_extract2.page_lines 결과
        self._page = 0
        self._path = ""
        self._loading = False
        self._hl_rows: set = set()      # 261204-6(SOT §6.1): 칠한 글자가 있는 줄 — 번역창·[책갈피로]
        self._hl_spans: dict = {}       # 261204-9: 줄 → 칠할 글자 범위 [(시작, 끝)] — 앱이 준 본문 칠(`set_hl_marks`)에서 센다
        self._hl_own: dict = {}         # 261204-24(SOT §6.1 '눌림'): 그 가운데 PolyPDF 획 칠만 — 눌림·커서가 든 칠·지우기 켜짐
        self._hl_marks: list = []       # 앱이 준 본문 칠 자리(pt) — 눌림 표시를 셀 때
        self._hl_words: list = []       # 그 쪽 낱말 상자 — 글자 ↔ 자리(`text_hl_map`)
        self._build_ui()

    # ---------------- UI ----------------
    def _build_ui(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(4)

        # 261204-31(SOT §2·§3.4, 사용자 결정): 줄에는 스타일 묶음(스타일 칸·표·그림 생략·문장 잇기)과 그림 단추 묶음만.
        #   스타일 값(글꼴·크기·굵게·자간·줄간격) 칸은 없앴다 — 스타일 칸 끝 '스타일 수정' 창(`text_style_dialog`)에서 고친다.
        #   넓으면 두 묶음 한 줄, 좁으면 그림 단추 묶음을 통째로 아래 줄(`_fit_toolbar`). 묶음 안은 좁으면 흐른다(디자인 SOT §2.8.4).
        from viewer.widgets.flow_layout import FlowLayout
        bar = QHBoxLayout()
        bar.setSpacing(3)
        bar.setContentsMargins(0, 0, 0, 0)
        self.bar1_widget = _HintWidget(self)
        bar1 = FlowLayout(self.bar1_widget, spacing=3, center=False)
        self.cmb_style = QComboBox()
        self.cmb_style.addItem(tr("제목"), "title")
        self.cmb_style.addItem(tr("내용"), "body")
        self.cmb_style.insertSeparator(self.cmb_style.count())
        self.cmb_style.addItem(tr("스타일 수정"), STYLE_EDIT)
        self.cmb_style.setToolTip(tr("고른 줄의 스타일 — 고르면 그 줄에 적용, 끝의 '스타일 수정' 은 글꼴·크기 등을 고칩니다"))
        self._style_idx = self.cmb_style.findData("body")
        self.cmb_style.setCurrentIndex(self._style_idx)
        self.cmb_style.currentIndexChanged.connect(self._on_style_pick)
        # 261204-8(SOT §3.4, 사용자 지시 '[스타일 적용] 삭제'): 사용자가 칸에서 고르면 바로 적용 — 커서를 따라 바뀔 때(신호 막음)는 아니다
        self.cmb_style.activated.connect(self._on_style_activated)
        box = QWidget(self)                              # '스타일 [칸]' 은 한 덩어리 — 줄이 바뀌어도 떨어지지 않게
        h = QHBoxLayout(box); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(3)
        h.addWidget(QLabel(tr("스타일"))); h.addWidget(self.cmb_style)
        bar1.addWidget(box)
        self.cb_omit = QCheckBox(tr("표·그림 생략"))     # 261204-17(SOT §3.3.2): 그림도 뺀다
        self.cb_omit.setToolTip(tr("표 안 내용을 '[표 n열 × m행]' 한 줄로, 그림 안 글을 '[그림]' 한 줄로 줄입니다. "
                                   "그림 제목 줄은 남깁니다."))
        self.cb_omit.setChecked(True)   # 261204-10(SOT §3.3): 처음부터 켬 — 연결 전에 켜 reload 를 부르지 않는다
        self.cb_omit.toggled.connect(lambda _: self.reload())
        bar1.addWidget(self.cb_omit)
        # 260910(SOT §3.7, 사용자 요청): 끊긴 문장을 이어서 보여 준다.
        self.cb_join = QCheckBox(tr("문장 잇기"))
        self.cb_join.setChecked(True)
        self.cb_join.setToolTip(tr("종이 때문에 아랫줄로 끊긴 문장을 이어서 보여 줍니다. "
                                "제목·표 제목·표 칸은 잇지 않습니다."))
        self.cb_join.toggled.connect(lambda _: self.reload())
        bar1.addWidget(self.cb_join)
        bar.addWidget(self.bar1_widget)
        v.addLayout(bar)
        self._bar1, self._vbox, self._one_line = bar, v, False

        self.bar3_widget = _HintWidget(self)
        bar3 = FlowLayout(self.bar3_widget, spacing=3, center=False)
        # 261204-6(SOT §6.1, 사용자 결정): 본문·원문 칸·번역창 하이라이트는 하나 — 칠하면 **항상** 본문 획으로 얹고(종전
        #   '본문에도 표시' 체크상자를 없앴다), 원문 칸·번역창은 그 획에서 다시 칠해진다. 단추는 초점을 가져가지 않는다 —
        #   글을 고른 칸(원문 칸/번역창)의 초점이 남아 있어야 어느 칸에서 골랐는지 안다.
        # 261204-8(SOT §2 '그림 단추', 사용자 지시·결정): 셋째 줄은 **그림만** — 이름은 풍선 도움말·접근성 이름.
        #   차례 재OCR·하이라이트·책갈피로·PDF 내부 저장·번역 ▾·Word 저장(번역 오른쪽). [스타일 적용] 은 없앴다(칸 activated, §3.4).
        from viewer.widgets.icons import color_icon, bind_theme_refresh, BTN_ICON_PX
        self._icon_btns = []

        def _icon_btn(name: str, tip: str, *, checkable: bool = False) -> QToolButton:
            b = QToolButton(self)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            b.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
            b.setFixedHeight(self.TOOL_BTN_H)
            b.setMinimumWidth(self.TOOL_BTN_H)
            b.setCheckable(checkable)
            b.setToolTip(tip)
            b.setText(tip.split(" — ")[0])          # 그림만이라 보이지 않는다 — 접근성 이름·검사가 쓴다
            b.setAccessibleName(b.text())
            b.setProperty("iconName", name)
            self._icon_btns.append(b)
            return b
        # 260908-8(사용자 지시): **늘 보인다.** 종전에는 글자가 아예 없을 때만 나와서, OCR 이 잘못 읽은 쪽을 다시 읽힐 방법이 없었다.
        self.btn_ocr = _icon_btn("ocr_redo", tr("재OCR — 이 쪽을 OCR 로 다시 읽습니다. 빈 공간의 잡음 글자는 같은 규칙으로 걸러집니다."))
        self.btn_ocr.clicked.connect(self.ocrRequested.emit)
        # 261205-2(SOT §2 표, 디자인 SOT §4.5 '차례'): 재OCR 은 Word 저장 바로 왼쪽 — 드물게 쓰는데 맨 앞이라 잘못 눌렸다(사용자 지시)
        # 261204-6·-9(SOT §6.1): 하이라이트는 하나·토글 — 고른 글이 전부 칠해져 있으면 지우고, 아니면 칠한다.
        #   단추는 초점을 가져가지 않는다(글을 고른 칸의 초점이 남아야 어느 칸에서 골랐는지 안다). 눌림 = 커서·선택이 전부 칠해짐
        self.btn_hl = _icon_btn("highlighter", tr("하이라이트 — 고른 글을 칠합니다(이미 전부 칠했으면 지웁니다). "
                                                  "본문·텍스트 창·번역창에 함께 노랑으로."),
                                checkable=True)
        self.btn_hl.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_hl.clicked.connect(lambda _=False: self.toggle_highlight())
        bar3.addWidget(self.btn_hl)
        self.btn_bm = _icon_btn("bm_add", tr("책갈피로 — 칠한 곳으로 책갈피를 만듭니다(저장은 책갈피창 [저장])"))
        self.btn_bm.clicked.connect(self._on_make_bookmarks)
        bar3.addWidget(self.btn_bm)
        self.btn_apply = _icon_btn("pdf_in", tr("PDF 내부 저장 — 고친 글을 OCR 텍스트층에 다시 적습니다(원본 백업)"))
        self.btn_apply.clicked.connect(self.applyToPdfRequested.emit)
        bar3.addWidget(self.btn_apply)
        self.btn_word = _icon_btn("docx_add", tr("Word 로 저장합니다 — 현재 쪽·쪽 범위·문서 전체"))
        self.btn_word.setText(tr("Word 저장"))
        self.btn_word.setAccessibleName(self.btn_word.text())
        # 261204-30(SOT §2, 디자인 SOT §4.5, 사용자 지시): 번역 ▾ 와 같은 분할 단추 — ▾ 가 그림 오른쪽 따로 칸.
        #   종전 InstantPopup 은 Qt 의 작은 ▾ 가 그림 오른쪽 아래(✚ 배지 자리)에 겹쳤다. 본체 = 현재 쪽, ▾ = 메뉴
        # 261205-3(디자인 SOT §2.25 C1, 사용자 결정 '▾ 마지막 고른 것 기억'): 본체 = ▾ 에서 마지막에 고른 범위(처음엔 현재 쪽)
        from viewer.widgets.icons import split_remember as _split_mem
        _split_mem(self.btn_word, "text_word",
                   (("page", tr("현재 쪽")), ("range", tr("쪽 범위")), ("all", tr("문서 전체"))),
                   self.exportWordRequested.emit, tip=self.btn_word.toolTip())
        self.btn_word.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)   # split_button 은 글자 옆 그림 — 그림만으로 되돌림
        # 261202-1(SOT §11, 사용자 지시): 오른쪽 번역창 — 내부 번역(API 없음). 켜면 원문·번역을 좌우로 나눈다.
        # 261203-3(SOT §11.5, 사용자 결정): 분할 단추 — 본체는 기억한 보기로 켜기·끄기, ▾ 는 나란히·번역만
        from PyQt6.QtGui import QActionGroup
        from viewer.widgets.icons import split_button
        self._tr_mode = "side"
        self.btn_tr = _icon_btn("translate", tr("번역 — 이 쪽의 번역을 보입니다(내부 번역, 인터넷·비용 없음) — ▾ 에서 나란히·번역만"),
                                checkable=True)
        split_button(self.btn_tr)
        self.btn_tr.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)   # split_button 은 글자 옆 그림 — 그림만으로 되돌림
        self.btn_tr.setFixedHeight(self.TOOL_BTN_H)
        mt = QMenu(self.btn_tr)
        grp = QActionGroup(mt)
        grp.setExclusive(True)
        self._tr_actions = {}
        for key, label in (("side", tr("나란히 (원문 + 번역)")), ("only", tr("번역만"))):
            a = mt.addAction(label)
            a.setCheckable(True)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, k=key: self._pick_translate_mode(k))
            self._tr_actions[key] = a
        self._tr_actions["side"].setChecked(True)
        # 261203-5(SOT §11.1 방향): 둘째 묶음 — 번역 방향(종전 번역창 위 고르개)
        mt.addSeparator()
        gdir = QActionGroup(mt)
        gdir.setExclusive(True)
        self._dir_actions = {}
        from viewer.widgets.translate_pane import TranslatePane as _TP
        for key, label in _TP.DIRS:
            a = mt.addAction(tr(label))
            a.setCheckable(True)
            gdir.addAction(a)
            a.triggered.connect(lambda _=False, k=key: self._pick_translate_dir(k))
            self._dir_actions[key] = a
        self._dir_actions["auto"].setChecked(True)
        self.btn_tr.setMenu(mt)
        self.btn_tr.toggled.connect(self._on_translate_toggled)
        bar3.addWidget(self.btn_tr)
        # 261211-132(SOT §2.4, 동영상 보기 SOT §4.19 의 2): 자막 목록일 때만 — 번역을 같은 시각의 자막 파일로
        self.btn_sub_apply = QPushButton(tr("자막으로 적용"))
        self.btn_sub_apply.setObjectName("textSubsApply")
        self.btn_sub_apply.setToolTip(tr("번역창의 번역을 같은 시각의 자막 파일(<이름>.<언어>.srt)로 저장하고 동영상에 씁니다"))
        self.btn_sub_apply.clicked.connect(self.applySubsRequested.emit)
        self.btn_sub_apply.hide()
        bar3.addWidget(self.btn_sub_apply)
        self._sub_mode = False
        bar3.addWidget(self.btn_ocr)                    # 261205-2: 재OCR 은 Word 저장 바로 왼쪽
        bar3.addWidget(self.btn_word)                   # 261204-8: Word 저장은 번역 ▾ 오른쪽
        bind_theme_refresh(self.bar3_widget, self._paint_icon_btns)
        v.addWidget(self.bar3_widget)

        # 261118(SOT §2.2, 명함 SOT §5.7): 명함 메모 칸 — 사진 모드에서 명함 정리본을 볼 때만 보인다
        self.card_box = QWidget(self)
        cb = QVBoxLayout(self.card_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(2)
        self.card_title = QLabel("")
        self.card_title.setStyleSheet("font-weight:bold;")
        cb.addWidget(self.card_title)
        self.card_memo = QPlainTextEdit()
        self.card_memo.setPlaceholderText(tr("이 명함의 메모 — 명함찾기 창과 같은 칸입니다"))
        self.card_memo.setMaximumHeight(90)
        self.card_memo.textChanged.connect(self._on_card_memo_changed)
        cb.addWidget(self.card_memo)
        self.card_box.setVisible(False)
        v.addWidget(self.card_box)
        self._card_id = None
        self._card_memo_loading = False
        self._card_timer = QTimer(self)
        self._card_timer.setSingleShot(True)
        self._card_timer.setInterval(600)
        self._card_timer.timeout.connect(self.flush_card_memo)

        self.info = QLabel("")
        self.info.setStyleSheet("color:#666;")
        self.info.setWordWrap(True)
        # 261204-32(SOT §2, 사용자 지시 '창 하단으로 옮겨'): 정보 줄(p.n · 줄 수 · 알림)은 원문·번역 칸 **아래** — 아래 split 뒤에 넣는다

        self.edit = _LockedLinesEdit()
        self.edit._merge_cb = self._merge_line_with_next
        self.edit._step_cb = self._request_page_step          # 261129-10(SOT §4.1)
        self.edit._wheel_cb = self._wheel_flow
        self.edit._swallow_cb = self._wheel_swallow                # 261203-3(SOT §4.1)
        # 261203-12(SOT §4.1, 단어장 SOT §11.7): 휠 쪽 넘김 상태는 공용 도우미 하나(단어장 창과 같은 규칙)
        from viewer.widgets.wheel_pager import EdgeWheelPager, ScrollLander
        self._pager = EdgeWheelPager(self.pageStepRequested.emit)
        self._lander = ScrollLander(self.edit.verticalScrollBar())   # 261205-42(SOT §4.1): 새 쪽 자리 잡기 — 공용 도우미
        self.edit.setAcceptRichText(False)
        self.edit.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.edit.cursorPositionChanged.connect(self._on_cursor)
        self.edit.cursorPositionChanged.connect(self._paint_current)   # 261203-3(SOT §11.6): 현재 줄 바탕
        self.edit.cursorPositionChanged.connect(self._follow_style)    # 261203-13(SOT §3.4): 스타일 칸이 커서 줄을 따른다
        self.edit.selectionChanged.connect(self._follow_style)
        # 261204-9(SOT §6.1): 하이라이트 눌림 표시는 커서·선택을 따르고, 우클릭에 '하이라이트'·'하이라이트 지우기'
        self.edit.cursorPositionChanged.connect(self._sync_hl_button)
        self.edit.selectionChanged.connect(self._sync_hl_button)
        self.edit.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.edit.customContextMenuRequested.connect(lambda pos: self._hl_menu(self.edit, pos))
        self.edit.textChanged.connect(self._on_text_changed)
        # 261202-1(SOT §11): 원문 | 번역 — 번역창은 [번역] 을 켰을 때만 보이고, 그때만 번역한다
        from PyQt6.QtWidgets import QSplitter
        from viewer.widgets.translate_pane import TranslatePane
        self.split = QSplitter(Qt.Orientation.Horizontal, self)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.edit)
        self.tr_pane = TranslatePane(self)
        self.tr_pane.lineClicked.connect(self.select_line)        # 261203-3(SOT §11.6): 번역 줄을 누르면 그 줄이 현재 위치
        self.tr_pane.view.viewport().installEventFilter(self)     # 261203-4(SOT §11.5): 번역만 보기 — 번역창 휠도 쪽 넘김
        self.tr_pane.view.selectionChanged.connect(self._sync_hl_button)                     # 261204-9(SOT §6.1)
        self.tr_pane.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tr_pane.view.customContextMenuRequested.connect(lambda pos: self._hl_menu(self.tr_pane.view, pos))
        # 261203-5(SOT §11.7): 나란히 보기 — 서로 따라 스크롤, 알림은 정보 줄에
        self.edit.verticalScrollBar().valueChanged.connect(self._sync_from_edit)
        self.tr_pane.view.verticalScrollBar().valueChanged.connect(self._sync_from_pane)
        self.tr_pane.contentChanged.connect(self._sync_from_edit)
        # 화면 줄 수는 배치(폭·글꼴·배율)에 따라 바뀐다 — 다시 배치되면 현재 줄 바탕을 다시(블록의 모든 화면 줄, §11.6)
        self.edit.document().documentLayout().documentSizeChanged.connect(lambda _s: self._repaint_current_soon())
        self.tr_pane.statusChanged.connect(self._on_tr_status)
        self.split.addWidget(self.tr_pane)
        self._gutter = _Gutter(self.edit, self.gutterClicked.emit)              # 261211-132(SOT §2.4)
        self._gutter_tr = _Gutter(self.tr_pane.view, self.gutterClicked.emit)   # 번역만 보기에서도 시각이 보이게
        self.tr_pane.setVisible(False)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 1)
        v.addWidget(self.split, 1)
        v.addWidget(self.info)                    # 261204-32: 맨 아래

        self._sync_style_widgets()

    def _paint_icon_btns(self) -> None:
        """261204-8(SOT §2 '그림 단추'): 셋째 줄 그림 — 지금 테마 색으로(`bind_theme_refresh` 가 테마 바뀔 때도 부른다)."""
        from viewer.widgets.icons import color_icon, BTN_ICON_PX
        for b in getattr(self, "_icon_btns", ()):
            b.setIcon(color_icon(str(b.property("iconName") or ""), size=BTN_ICON_PX))

    # ---------------- 명함 메모 칸 (SOT §2.2) ----------------
    def set_card(self, card):
        """명함 정리본이면 그 행(dict — id·name·company·memo), 아니면 None(칸 숨김). 남은 고침은 먼저 쓴다."""
        self.flush_card_memo()
        self._card_id = int(card["id"]) if card else None
        self._card_memo_loading = True
        try:
            if card:
                who = " · ".join(x for x in ((card.get("name") or ""), (card.get("company") or "")) if x)
                self.card_title.setText(tr("명함 메모") + (" — " + who if who else ""))
                self.card_memo.setPlainText(card.get("memo") or "")
            else:
                self.card_title.setText("")
                self.card_memo.setPlainText("")
        finally:
            self._card_memo_loading = False
        self.card_box.setVisible(card is not None)

    def _on_card_memo_changed(self):
        if not self._card_memo_loading and self._card_id is not None:
            self._card_dirty = True
            self._card_timer.start()

    def flush_card_memo(self):
        """기다리던 메모 고침을 지금 알린다(사진을 바꾸기 전·타이머)."""
        self._card_timer.stop()
        if getattr(self, "_card_dirty", False) and self._card_id is not None:
            self._card_dirty = False
            self.cardMemoEdited.emit(self._card_id, self.card_memo.toPlainText())
        self._card_dirty = False

    # ---------------- 스타일 ----------------
    def styles(self) -> dict:
        return {k: dict(v) for k, v in self._styles.items()}

    def set_styles(self, styles: dict):
        """설정에서 불러온 값 주입(SOT §3.4 — settings.json `text_panel_styles`)."""
        for k in ("title", "body"):
            if isinstance((styles or {}).get(k), dict):
                self._styles[k].update(styles[k])
        self._sync_style_widgets()
        self._apply_styles()

    def _cur_style_key(self) -> str:
        d = self.cmb_style.currentData()
        return d if d in ("title", "body") else "body"

    def _style_blank(self) -> bool:
        """261203-13(SOT §3.4): 선택이 여러 스타일에 걸쳐 칸이 빈칸 — 어느 스타일도 고치거나 적용하지 않는다."""
        return self.cmb_style.currentIndex() < 0

    def _follow_style(self):
        """261203-13(SOT §3.4): 커서·선택이 놓인 줄(들)의 스타일을 칸에 보인다 — 하나면 그 스타일, 섞이면 빈칸.
        칸만 바꾼다(신호를 막아 줄의 스타일·스타일 값은 그대로)."""
        if not self._rows:
            return
        cur = self.edit.textCursor()
        a, b = sorted((cur.selectionStart(), cur.selectionEnd()))
        doc = self.edit.document()
        i0 = doc.findBlock(a).blockNumber()
        i1 = doc.findBlock(b).blockNumber()
        keys = {self._rows[i].get("style") or "body" for i in range(max(0, i0), min(i1, len(self._rows) - 1) + 1)}
        if not keys:
            return
        idx = self.cmb_style.findData(keys.pop()) if len(keys) == 1 else -1
        if idx == self.cmb_style.currentIndex():
            return
        self.cmb_style.blockSignals(True)
        self.cmb_style.setCurrentIndex(idx)
        self.cmb_style.blockSignals(False)
        if idx >= 0:
            self._sync_style_widgets()

    def _sync_style_widgets(self):
        """261204-31: 스타일 값 칸은 '스타일 수정' 창으로 옮겼다 — 줄에는 보일 칸이 없다(부르는 곳을 위해 남김)."""
        return

    def _on_style_pick(self, idx=None):
        if self.cmb_style.currentData() != STYLE_EDIT:
            self._style_idx = self.cmb_style.currentIndex()

    def _on_style_activated(self, idx: int) -> None:
        """사용자가 칸에서 고름. '스타일 수정' 은 스타일이 아니다 — 칸을 고르기 전 값으로 되돌리고 창만 띄운다(SOT §3.4)."""
        if self.cmb_style.itemData(idx) == STYLE_EDIT:
            self.cmb_style.blockSignals(True)
            self.cmb_style.setCurrentIndex(self._style_idx)
            self.cmb_style.blockSignals(False)
            self.open_style_dialog()
            return
        self.apply_style_to_selection()

    def open_style_dialog(self) -> bool:
        """'스타일 수정' 창 — [확인] 때만 두 스타일 값을 바꾸고 줄에 다시 입힌다. 돌려줌: 확인했나."""
        from PyQt6.QtWidgets import QDialog
        from viewer.widgets.text_style_dialog import TextStyleDialog
        key = self.cmb_style.currentData() if not self._style_blank() else "body"
        dlg = TextStyleDialog(self._styles, key if key in ("title", "body") else "body", DEFAULT_STYLES, self)
        self._style_dlg = dlg                         # 검사가 창을 찾는 길
        try:
            ok = dlg.exec() == QDialog.DialogCode.Accepted
            if ok:
                vals = dlg.values()
                for k in ("title", "body"):
                    self._styles[k] = dict(vals[k])
                self._apply_styles()
                self.stylesEdited.emit()
            return ok
        finally:
            self._style_dlg = None
            dlg.deleteLater()

    def apply_style_to_selection(self):
        """260908-3(감사, SOT §4): 고른 줄(들)의 **스타일을 바꾼다**.

        SOT 표에는 있었는데 코드에 없었다 — 콤보가 '어느 스타일을 편집할지' 만 골랐다.
        OCR 폴백에는 글자 크기가 없어 전부 '내용' 으로 잡히므로, 손으로 제목을 지정하는
        길이 반드시 필요하다(SOT §3.4)."""
        if self._style_blank():                     # 261203-13: 섞인 선택(빈칸)에는 적용하지 않는다
            self.info.setText(tr("스타일 칸에서 제목·내용 중 하나를 고른 뒤 적용하세요."))
            return
        key = self._cur_style_key()
        cur = self.edit.textCursor()
        a, b = sorted((cur.selectionStart(), cur.selectionEnd()))
        doc = self.edit.document()
        i0 = doc.findBlock(a).blockNumber()
        i1 = doc.findBlock(b).blockNumber()
        n = 0
        for i in range(i0, i1 + 1):
            if 0 <= i < len(self._rows):
                self._rows[i]["style"] = key
                n += 1
        self._apply_styles()
        self.info.setText(tr("{n}줄을 '{v}' 으로 바꿨습니다.").format(n=n, v=tr('제목') if key == 'title' else tr('내용')))

    def set_view_scale(self, s) -> None:
        """261021-5(입력 SOT §3.2): 보이는 글자 배율 — `size_pt`(Word 저장 크기)는 바꾸지 않는다."""
        from viewer import view_scale
        self._view_scale = view_scale.clamp(s)
        self._apply_styles()

    def _qfont(self, key: str) -> QFont:
        st = self._styles[key]
        f = QFont(st.get("family", "맑은 고딕"))
        f.setPointSizeF(float(st.get("size_pt", 11)) * self._view_scale)
        f.setBold(bool(st.get("bold", False)))
        sp = float(st.get("spacing_pt", 0.0) or 0.0)
        if sp:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, sp)
        return f

    def _apply_styles(self):
        """줄마다 그 스타일의 글꼴·자간·줄간격을 입힌다."""
        if not self._rows:
            return
        self._loading = True
        try:
            doc = self.edit.document()
            cur = QTextCursor(doc)
            for i, row in enumerate(self._rows):
                blk = doc.findBlockByNumber(i)
                if not blk.isValid():
                    break
                cur.setPosition(blk.position())
                cur.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                 QTextCursor.MoveMode.KeepAnchor)
                fmt = QTextCharFormat()
                fmt.setFont(self._qfont(row.get("style", "body")))
                cur.setCharFormat(fmt)
                bf = cur.blockFormat()
                ls = float(self._styles[row.get("style", "body")].get("line_spacing", 1.2))
                bf.setLineHeight(ls * 100.0, 1)      # 1 = ProportionalHeight
                cur.setBlockFormat(bf)
        finally:
            self._loading = False
        self.tr_pane.view.setFont(self._qfont("body"))     # 261202-1(SOT §11): 번역창 기본 글꼴
        self.tr_pane.set_row_formats(self._row_formats())   # 261203-5(SOT §11.1 글꼴): 줄마다 원문 칸과 같은 스타일

    # ---------------- 261202-1(SOT §11): 번역창 ----------------
    def _on_translate_toggled(self, on: bool):
        self._apply_tr_view()
        if on:
            self.tr_pane.view.setFont(self._qfont("body"))
            self.tr_pane.set_row_formats(self._row_formats())
            self._tr_sync()
            self.tr_pane.set_current(self.current_line(), reveal=self._translation_only())
            self._sync_from_edit()

    def _translation_only(self) -> bool:
        return self.btn_tr.isChecked() and self._tr_mode == "only"

    def eventFilter(self, obj, ev):
        """261203-4(SOT §11.5, 사용자 지시 '번역만 보기에서도 휠로 쪽 넘김 되게 해'): 번역창의 휠 — 원문 칸과 같은 판정(§4.1)을
        번역창 스크롤 막대로. 261203-11(사용자 보고 '스크롤이 될 때도 있는데 안될 때도'): 나란히 보기에서도 — 두 칸이 서로 따라
        스크롤하니 번역 칸에서 굴리는 일이 잦은데 종전에는 그 칸 휠이 스크롤만 해 쪽이 넘어가지 않았다."""
        from PyQt6.QtCore import QEvent
        try:
            vp = self.tr_pane.view.viewport()
        except RuntimeError:
            return False
        if obj is vp and ev.type() == QEvent.Type.Wheel and self.btn_tr.isChecked() \
                and not (ev.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.tr_pane.release_land()                       # 사용자가 굴렸다 — 끝에 붙어 있기를 그만
            if self._side_by_side():
                # 261203-11: 나란히 — 번역창 휠은 **원문 칸 휠**로 옮긴다. 원문 칸이 스크롤하고(번역창은 §11.7 로 따라옴)
                #   끝 판정·쪽 넘김도 원문 칸 하나가 한다. 번역창 막대로 판정하면 번역이 덜 채워져 짧은 번역창이
                #   원문 끝보다 먼저 '끝' 이 되어 쪽이 일찍(두 번) 넘어갔다(실측).
                #   휠 이벤트를 원문 칸에 다시 보내면 Qt 가 휠 처리 안에서 다른 창으로 보낸 휠을 버려 스크롤되지 않았다(실측) —
                #   원문 칸 막대를 Qt 와 같은 양(줄 수 × 한 칸, 한 화면 상한)만큼 직접 옮기고 같은 판정을 부른다.
                ev.accept()
                if self._wheel_swallow(ev):
                    return True
                from PyQt6.QtWidgets import QApplication
                sb = self.edit.verticalScrollBar()
                dy = ev.angleDelta().y()
                step = min(QApplication.wheelScrollLines() * sb.singleStep(), sb.pageStep())
                before = sb.value()
                sb.setValue(int(round(before - dy / 120.0 * step)))
                self._wheel_flow(ev, sb.value() - before, sb)
                return True
            if self._wheel_swallow(ev):
                ev.accept()
                return True
            view = self.tr_pane.view
            sb = view.verticalScrollBar()
            before = sb.value()
            view.wheelEvent(ev)                               # 편집기 기본 스크롤 그대로
            self._wheel_flow(ev, sb.value() - before, sb)
            return True
        return super().eventFilter(obj, ev)

    def _apply_tr_view(self):
        """261203-3(SOT §11.5): 꺼짐 = 원문만 · 켜짐 + side = 나란히 · 켜짐 + only = 번역만(원문 칸 숨김)."""
        on = self.btn_tr.isChecked()
        self.tr_pane.setVisible(on)
        self.edit.setVisible(not (on and self._tr_mode == "only"))
        if self.isVisible():
            self.widthWanted.emit()               # 261203-5(SOT §11.5 폭): 보기가 바뀌면 그 비로 다시
        self._sub_buttons()
        self.trViewChanged.emit(self.view_key())          # 261211-132(SOT §2.4)

    def view_key(self) -> str:
        """261211-132(SOT §2.4): orig(원문만)·side(나란히)·only(번역만)."""
        if not self.btn_tr.isChecked():
            return "orig"
        return "only" if self._tr_mode == "only" else "side"

    def set_gutter(self, labels, tip: str = "") -> None:
        """261211-132(SOT §2.4): 줄마다 보기만 하는 왼쪽 글(None = 여백 없음). 번역만 보기면 번역창에도."""
        self._gutter.set_labels(labels, tip)
        self._gutter_tr.set_labels(labels if labels is not None else None, tip)

    def gutter_labels(self):
        return self._gutter.labels

    def set_sub_mode(self, on: bool) -> None:
        """261211-132(SOT §2.4): 동영상 자막 목록 — PDF·사진 전용 단추를 숨기고 '자막으로 적용'."""
        on = bool(on)
        if on == self._sub_mode:
            self._sub_buttons()
            return
        self._sub_mode = on
        for b in (self.btn_ocr, self.btn_hl, self.btn_bm, self.btn_word):
            b.setVisible(not on)
        if on:
            self.btn_apply.setVisible(False)
        else:
            self.set_gutter(None)
        self._sub_buttons()

    def sub_mode(self) -> bool:
        return self._sub_mode

    def _sub_buttons(self) -> None:
        b = getattr(self, "btn_sub_apply", None)
        if b is not None:
            b.setVisible(bool(getattr(self, "_sub_mode", False) and self.btn_tr.isChecked()))

    def width_ratio(self) -> float:
        """261203-5(SOT §11.5 폭): 본문 몫 — 나란히 0.5, 그 밖(번역만·원문만) 0.6(261203-9 — 처음 0.7)."""
        return 0.5 if self._side_by_side() else 0.6

    def showEvent(self, e):
        super().showEvent(e)
        if not e.spontaneous():
            self.widthWanted.emit()               # 보이게 됐다(오른쪽 창을 열거나 텍스트 탭으로) — 앱이 폭을 맞춘다
        self._fit_toolbar()

    # ── 261203-22·261204-31(SOT §2, 디자인 SOT §2.8.4): 넓으면 스타일 묶음·그림 단추 묶음 한 줄, 좁으면 그림 단추 묶음을 아래 줄로 ──
    def one_line_width(self) -> int:
        """두 묶음을 한 줄에 놓는 데 드는 폭 — 실제 칸의 sizeHint 합. 가볍다(칸 열 몇 개)."""
        def flow_w(wd):
            fl = wd.layout()
            w, n = 0, 0
            for i in range(fl.count()):
                it = fl.itemAt(i)
                c = it.widget() if it is not None else None
                if c is None or c.isHidden():
                    continue
                w += c.sizeHint().expandedTo(c.minimumSize()).width(); n += 1   # 그림 단추는 최소 폭(TOOL_BTN_H)이 sizeHint 보다 넓다
            fm = fl.contentsMargins()
            # FlowLayout 이 쓰는 폭은 rect.right()−rect.x()(= 너비−1) − 안 여백 — 그만큼 더해야 한 줄에 다 든다
            return w + max(0, n - 1) * max(0, fl.spacing()) + fm.left() + fm.right() + 1
        self._bar1_w = flow_w(self.bar1_widget)
        self._bar3_w = flow_w(self.bar3_widget)
        m = self._vbox.contentsMargins()
        return self._bar1_w + self._bar1.spacing() + self._bar3_w + m.left() + m.right()

    def _fit_toolbar(self) -> None:
        """폭이 문턱을 넘나들 때만 그림 단추 묶음을 옮긴다(크기 바꿈마다 배치를 다시 짓지 않는다)."""
        want = self.width() >= self.one_line_width()
        if want == self._one_line:
            return
        self._one_line = want
        if want:
            self._vbox.removeWidget(self.bar3_widget)
            self._bar1.addWidget(self.bar3_widget)
            self._bar1.addStretch(1)
            # FlowLayout 의 sizeHint 는 가장 큰 칸 하나 폭이라, 한 줄에 놓이도록 묶음 폭을 한 줄 폭으로 잡는다.
            #   최소 폭은 1 — 그래야 창(나눔대)을 다시 좁힐 수 있고, 좁아지면 위 문턱에서 두 줄로 돌아간다(261203-22 실측)
            for wd, hw in ((self.bar1_widget, self._bar1_w), (self.bar3_widget, self._bar3_w)):
                wd.hint_w = hw
                wd.setMinimumWidth(1)
        else:
            st = self._bar1.takeAt(self._bar1.count() - 1)     # 넣어 둔 늘임
            if st is not None and st.widget() is None:
                del st
            self._bar1.removeWidget(self.bar3_widget)
            for wd in (self.bar1_widget, self.bar3_widget):
                wd.hint_w = 0
                wd.setMinimumWidth(0)            # 0 = 다시 흐름 배치의 최소 폭을 따른다
            self._vbox.insertWidget(1, self.bar3_widget)
        for wd in (self.bar1_widget, self.bar3_widget):
            wd.updateGeometry()
        self.bar3_widget.show()

    def is_one_line(self) -> bool:
        return self._one_line

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_toolbar()

    def _pick_translate_mode(self, key: str):
        """▾ 에서 고름 — 그 보기로 켜고 기억한다."""
        self.set_translate_mode(key)
        if not self.btn_tr.isChecked():
            self.btn_tr.setChecked(True)          # → _on_translate_toggled

    def translate_mode(self) -> str:
        return self._tr_mode

    def set_translate_mode(self, key: str) -> None:
        self._tr_mode = "only" if key == "only" else "side"
        a = self._tr_actions.get(self._tr_mode)
        if a is not None:
            a.setChecked(True)
        self._apply_tr_view()

    def _tr_sync(self):
        """줄 목록이 바뀌었다 — 번역창이 켜져 있으면 넘긴다(꺼져 있으면 번역하지 않는다)."""
        if self.btn_tr.isChecked():
            self.tr_pane.set_rows([r.get("text", "") for r in self._rows])

    def translate_enabled(self) -> bool:
        return self.btn_tr.isChecked()

    def set_translate_enabled(self, on: bool) -> None:
        self.btn_tr.setChecked(bool(on))

    def translate_direction(self) -> str:
        return self.tr_pane.direction()

    def set_translate_direction(self, key: str) -> None:
        self.tr_pane.set_direction(key)
        a = self._dir_actions.get(self.tr_pane.direction())
        if a is not None:
            a.setChecked(True)

    def _pick_translate_dir(self, key: str):
        """261203-5: ▾ 의 방향 묶음에서 고름 — 그 방향으로 켜고 기억한다."""
        self.set_translate_direction(key)
        if not self.btn_tr.isChecked():
            self.btn_tr.setChecked(True)

    # ---------------- 261203-5(SOT §11.7): 나란히 보기 — 서로 따라 스크롤 ----------------
    def _side_by_side(self) -> bool:
        return self.btn_tr.isChecked() and self._tr_mode == "side"

    @staticmethod
    def _top_anchor(view):
        """화면 맨 위에 걸친 블록 번호와 그 블록 안 비율(0~1)."""
        doc = view.document()
        sb = view.verticalScrollBar()
        y = sb.value()
        lay = doc.documentLayout()
        blk = view.cursorForPosition(view.viewport().rect().topLeft()).block()
        if not blk.isValid():
            return 0, 0.0
        r = lay.blockBoundingRect(blk)
        frac = (y - r.top()) / r.height() if r.height() > 0 else 0.0
        return blk.blockNumber(), max(0.0, min(1.0, frac))

    def _sync_scroll(self, src, dst) -> None:
        if getattr(self, "_sync_busy", False) or not self._side_by_side():
            return
        ssb, dsb = src.verticalScrollBar(), dst.verticalScrollBar()
        self._sync_busy = True
        try:
            if ssb.value() >= ssb.maximum() and ssb.maximum() > ssb.minimum():
                dsb.setValue(dsb.maximum())
            elif ssb.value() <= ssb.minimum():
                dsb.setValue(dsb.minimum())
            else:
                i, frac = self._top_anchor(src)
                blk = dst.document().findBlockByNumber(i)
                if blk.isValid():
                    r = dst.document().documentLayout().blockBoundingRect(blk)
                    dsb.setValue(int(round(r.top() + frac * r.height())))
        finally:
            self._sync_busy = False

    def _sync_from_edit(self, *_a):
        self._sync_scroll(self.edit, self.tr_pane.view)

    def _sync_from_pane(self, *_a):
        self._sync_scroll(self.tr_pane.view, self.edit)

    def detach_info(self) -> QLabel:
        """261211-88(텍스트 창 SOT §2, 사용자 지시): 본 창은 정보 줄(p.n · 줄 수 · 알림)을 아래 상태 줄로 옮긴다 —
        이 창 레이아웃에서 빼서 돌려준다(원문·번역 칸이 창 아래 끝까지). 따로 띄운 창(검사)은 종전처럼 칸 아래."""
        self.layout().removeWidget(self.info)
        self.info.setWordWrap(False)
        return self.info

    def _on_tr_status(self, text: str):
        """261203-5: 번역창 알림(모델 싣는 중·없음·실패) — 정보 줄 뒤에 붙인다(번역창 위 설명 줄은 없앴다)."""
        base = getattr(self, "_info_base", "") or ""
        self.info.setText(base + ((" · " + text) if text and base else (text or "")))

    def _row_formats(self) -> list:
        """줄마다 (QFont, 줄간격 배수) — 원문 칸과 같은 스타일(§11.1 글꼴, 261203-5)."""
        out = []
        for r in self._rows:
            key = r.get("style", "body")
            if key not in self._styles:
                key = "body"
            out.append((self._qfont(key), float(self._styles[key].get("line_spacing", 1.2))))
        return out

    # ---------------- 내용 ----------------
    # ---------------- 261129-10(SOT §4.1): 첫·끝 줄에서 앞·뒤 쪽 ----------------
    @staticmethod
    def _now_ms() -> float:
        return time.perf_counter() * 1000.0      # 처리 시각끼리만 잰다(입력 SOT §2.12 W2)

    # 261203-12: 판정은 공용 도우미 `EdgeWheelPager`(텍스트 창 SOT §4.1 표 — 값·규칙은 그 모듈 한 곳)
    @property
    def _tw_spent(self) -> bool:
        return self._pager.spent

    def _wheel_swallow(self, e) -> bool:
        """쪽을 넘긴 흐름의 남은 휠인가(넘긴 뒤 0.8초까지) — 그러면 스크롤하지 않고 버린다. 휠이 오면 끝에 붙어 있기는 놓는다."""
        self._lander.release()
        return self._pager.swallow(e)

    def _wheel_flow(self, e, moved_px: int, sb=None) -> None:
        """편집기가 휠로 스크롤한 **뒤** 부른다 — 끝(첫) 줄에서 멈췄다 한 번 더면 넘긴다(한 흐름 한 쪽)."""
        self._pager.flow(e, moved_px, sb if sb is not None else self.edit.verticalScrollBar())
        self._pager.done()                         # 쉼은 휠 처리가 끝난 때부터(배치가 느릴 때 한 흐름이 갈리지 않게)

    def _request_page_step(self, d: int) -> bool:
        """쪽 넘김을 낸다(키 ↓↑·PageDown/PageUp) — 앞서 낸 넘김의 새 쪽 줄이 아직 안 왔으면 내지 않는다."""
        return self._pager.request(d)

    def cancel_page_step(self) -> None:
        """앱: 본문이 넘어가지 않았다(문서 끝·파일 물음 '아니오') — 기다림·자리 잡기 표식을 지운다."""
        self._pager.cancel()

    def _apply_land(self, kind: str) -> None:
        """새 쪽에서 자리 잡기 — 다음 쪽은 맨 위·첫 줄, 앞 쪽은 끝 줄이 보이게. 강조 신호는 내지 않는다."""
        doc = self.edit.document()
        c = QTextCursor(doc)
        if kind == "end":
            c.movePosition(QTextCursor.MoveOperation.End)
            c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        self._loading = True
        try:
            self.edit.setTextCursor(c)
        finally:
            self._loading = False
        # 261205-42(SOT §4.1): 맨 위·끝은 공용 도우미 — 끝은 글 배치가 늦게 끝나 범위가 늘어도 붙어 있는다(휠·상한까지)
        self._lander.land("end" if kind == "end" else "top")

    def set_page(self, path: str, page: int, rows: list, note: str = ""):
        """앱이 뽑아 준 줄 목록을 표시(SOT §3)."""
        moved_page = (str(path or ""), int(page)) != (self._path, self._page)
        keep_line = -1 if moved_page else self.current_line()     # 261203-3(SOT §11.6): 같은 쪽을 다시 그리면 현재 줄을 지킨다
        self._path, self._page, self._rows = str(path or ""), int(page), list(rows or [])
        self._hl_rows, self._hl_spans, self._hl_marks = set(), {}, []   # 261204-6(SOT §6.1): 줄이 바뀌었다 — 앱이 곧 다시 센다
        self._hl_own = {}
        self.tr_pane.set_hl_rows(())
        # 260908-6(SOT §5.1.1): **줄 하나에 블록 하나**. 글 안의 줄바꿈은 공백으로 —
        #   블록 수와 `_rows` 길이가 어긋나면 그 뒤의 편집이 엉뚱한 줄에 기록된다.
        for r in self._rows:
            t = str(r.get("text", ""))
            for ch in (chr(13) + chr(10), chr(13), chr(10)):
                t = t.replace(ch, " ")
            r["text"] = t
        self._loading = True
        try:
            self.edit.setPlainText(chr(10).join(r["text"] for r in self._rows))
        finally:
            self._loading = False
        self._apply_styles()
        self._tr_sync()                                   # 261202-1(SOT §11)
        n_t = sum(1 for r in self._rows if r.get("style") == "title")
        n_tb = sum(1 for r in self._rows if r.get("kind") == "table")
        msg = tr('p.{page} · {n}줄 (제목 {n_t}').format(page=self._page + 1, n=len(self._rows), n_t=n_t)
        if n_tb:
            msg += tr(' · 표 {n_tb}').format(n_tb=n_tb)
        msg += ")"
        self._info_base = note or msg                     # 261203-5: 번역창 알림은 이 뒤에 붙인다
        self._on_tr_status(self.tr_pane.status_text() if self.btn_tr.isChecked() else "")
        # 260908-8: 단추는 늘 보인다(위 참조). 글자가 아예 없을 때만 문구를 바꿔 안내한다.
        #   261204-8(SOT §2 '그림 단추'): 글자 대신 그림·풍선 — 처음 읽기는 OCR 그림, 다시 읽기는 OCR + 돌아가는 화살표
        first = not self._rows
        self.btn_ocr.setText(tr("OCR 로 읽기") if first else tr("재OCR"))    # 그림만이라 보이지 않는다 — 접근성·검사용 이름
        self.btn_ocr.setAccessibleName(self.btn_ocr.text())
        self.btn_ocr.setToolTip(tr("OCR 로 읽기 — 이 쪽을 OCR 로 읽습니다.") if first else
                                tr("재OCR — 이 쪽을 OCR 로 다시 읽습니다. 빈 공간의 잡음 글자는 같은 규칙으로 걸러집니다."))
        if self.btn_ocr.property("iconName") != ("ocr" if first else "ocr_redo"):
            self.btn_ocr.setProperty("iconName", "ocr" if first else "ocr_redo")
            self._paint_icon_btns()
        # 261129-10(SOT §4.1): 넘긴 뒤 새 쪽이 왔다 — 자리 잡기(같은 쪽을 다시 그린 것이면 표식을 남겨 둔다)
        if moved_page:
            kind = self._pager.arrived() or "top"     # 261203-12: 이 창이 넘겼으면 그 자리, 아니면 첫 줄
            self._apply_land(kind)
            # 261203-3(SOT §11.6): 새 쪽의 첫(앞 쪽으로 왔으면 끝) 줄이 현재 위치 — 본문은 그 쪽일 때만 칠한다(앱)
            self._announce_current()
        elif 0 <= keep_line < len(self._rows):
            self._loading = True
            try:
                c = QTextCursor(self.edit.document().findBlockByNumber(keep_line))
                self.edit.setTextCursor(c)
            finally:
                self._loading = False
        self._paint_current()
        if moved_page and self._translation_only():   # 나란히면 원문 칸을 따라간다(§11.7)
            self.tr_pane.land(kind)                       # 261203-4(SOT §11.5): 번역창도 새 쪽 맨 위·끝에서

    # ---------------- 261203-3(SOT §11.6): 현재 위치 ----------------
    def _row_rects(self, i: int) -> list:
        if not (0 <= i < len(self._rows)):
            return []
        r = self._rows[i]
        return list(r.get("rects") or ([r["rect"]] if r.get("rect") else []))

    def _announce_current(self) -> None:
        i = self.current_line()
        rcs = self._row_rects(i)
        if rcs:
            self.currentLineShown.emit(self._page, rcs)

    def _paint_current(self, reveal: bool = True) -> None:
        """원문 칸·번역창의 현재 줄 바탕 — 같은 색(translate_pane.cur_line_color).
        `reveal` 은 **현재 줄이 바뀔 때만** 참이다 — 다시 배치(번역이 채워짐·배율)로 다시 칠할 때 번역창을 현재 줄로 끌어가면,
        번역만 보기에서 끝까지 굴리는 도중 고른 줄로 되돌아가 쪽이 넘어가지 않았다(261203-11, 사용자 보고 '아래 내용을 선택한 상태에서 …')."""
        from viewer.widgets.translate_pane import cur_line_color, block_selections, hl_selections
        i = self.current_line() if self._rows else -1
        blk = self.edit.document().findBlockByNumber(i) if i >= 0 else None
        # 261203-5(SOT §11.6): 블록의 모든 화면 줄 — 본문이 칠하는 범위와 같게
        # 261204-35(SOT §6.1, 사용자 결정 '노랑을 현재 줄 위에'): 현재 줄을 먼저, 하이라이트를 그 위에 —
        #   종전(261204-6)에는 현재 줄이 위라 지금 보는 줄에서는 칠했는지·지웠는지가 보이지 않았다
        # 261211-90(영상·음성 SOT §1.12 '원문+번역문'): 읽기가 번역 문장을 읽는 동안은 원문 칸 현재 줄 바탕을 빼고 번역창에만
        side = getattr(self, "_read_side", "")
        cur = [] if side == "tr" else block_selections(self.edit, blk, cur_line_color(self))
        self.edit.setExtraSelections(cur + hl_selections(self.edit, self._hl_spans))      # 261204-9: 칠한 글자만
        if self.btn_tr.isChecked():
            self.tr_pane.set_current(i, reveal=bool(reveal) and self._translation_only())   # 나란히면 서로 따라 스크롤이 맞춘다(§11.7)

    def set_read_side(self, side: str) -> None:
        """261211-90(영상·음성 SOT §1.12): 지금 읽는 줄 표시 칸 — 'orig' 원문 칸만 · 'tr' 번역창만 · '' 둘 다(보통). 읽기(`ReadAloud`)만 부른다."""
        side = side if side in ("orig", "tr") else ""
        if side == getattr(self, "_read_side", ""):
            return
        self._read_side = side
        self.tr_pane.set_cur_hidden(side == "orig")
        self._paint_current(reveal=False)

    def _repaint_current_soon(self) -> None:
        """배치가 바뀌었다 — 이벤트 한 바퀴 뒤 한 번(잇단 배치 변경을 모은다)."""
        if getattr(self, "_repaint_pending", False):
            return
        self._repaint_pending = True

        def _go():
            self._repaint_pending = False
            self._paint_current(reveal=False)     # 261203-11: 다시 칠하기만 — 굴리던 자리를 끌어가지 않는다
        QTimer.singleShot(0, _go)

    def select_line(self, i: int) -> bool:
        """줄 i 를 현재 위치로(번역창·본문 누름) — 원문 칸 커서를 옮겨 종전 길(`lineFocused`)로 본문까지 칠한다."""
        if not (0 <= i < len(self._rows)):
            return False
        blk = self.edit.document().findBlockByNumber(int(i))
        if not blk.isValid():
            return False
        self.edit.setTextCursor(QTextCursor(blk))
        if self.current_line() == i:
            self._on_cursor()                    # 이미 그 줄이었으면 커서 신호가 없다 — 칠하기를 다시
        return True

    def line_at_point(self, x: float, y: float, slack: float = 6.0) -> int:
        """본문 PDF 좌표 (x, y) 가 든 줄 — 사각형 안이 먼저, 없으면 사각형까지 `slack` pt 안의 가장 가까운 줄, 없으면 -1."""
        best, bestd = -1, slack * slack
        for i in range(len(self._rows)):
            for rc in self._row_rects(i):
                try:
                    x0, y0, x1, y1 = (float(v) for v in rc[:4])
                except (TypeError, ValueError):
                    continue
                dx = max(x0 - x, 0.0, x - x1)
                dy = max(y0 - y, 0.0, y - y1)
                d = dx * dx + dy * dy
                if d == 0.0:
                    return i
                if d <= bestd:
                    best, bestd = i, d
        return best

    def page(self) -> int:
        return self._page

    def set_busy(self, msg: str) -> None:
        """260908-3: 워커가 뽑는 동안 무엇을 하는지 알린다(응답성 SOT §4 ④)."""
        self.info.setText(msg or "")

    def set_hl_marks(self, marks, words=(), own=None) -> None:
        """261204-9(SOT §6.1): 본문 칠 자리(pt 사각형들 — 글줄 하이라이트 획 띠 + PDF 에 있던 하이라이트)와 그 쪽 낱말 상자 →
        원문 칸은 띠 안에 드는 **글자만**, 번역창은 그런 글자가 있는 **줄 전체**를 칠한다(`text_hl_map` 한 곳).
        문서 글자 서식은 건드리지 않는다(ExtraSelection).
        `own`(261204-24) = 그 가운데 PolyPDF 획 자리 — 눌림·지우기는 이것만 센다(남의 하이라이트는 지우지 않으니까).
        None 이면 칠 전부가 PolyPDF 것."""
        self._hl_marks = [tuple(float(v) for v in m[:4]) for m in (marks or ())]
        self._hl_words = list(words or ())
        spans = self._spans_of(self._hl_marks)
        own_marks = None if own is None else [tuple(float(v) for v in m[:4]) for m in own]
        self._apply_hl_spans(spans, spans if own_marks is None else self._spans_of(own_marks))

    def _spans_of(self, marks) -> dict:
        from viewer import text_hl_map as _hm
        spans = {}
        if marks:
            for i, r in enumerate(self._rows):
                got = _hm.spans_for_marks(r, marks, self._hl_words)
                if got:
                    spans[i] = got
        return spans

    def set_hl_rows(self, rows) -> None:
        """줄 전체를 칠하는 짧은 길(261204-6 — 검사·자리를 모르는 줄). 앱은 `set_hl_marks` 를 쓴다."""
        spans = {}
        for i in (rows or ()):
            i = int(i)
            if 0 <= i < len(self._rows):
                spans[i] = [(0, len(self._rows[i].get("text") or ""))]
        self._apply_hl_spans(spans)

    def _apply_hl_spans(self, spans: dict, own=None) -> None:
        rows = {i for i, sp in spans.items() if sp}
        changed = spans != self._hl_spans
        self._hl_spans = spans
        self._hl_own = spans if own is None else own
        if rows != self._hl_rows:
            self._hl_rows = rows
            self.tr_pane.set_hl_rows(rows)
        if changed:
            self._paint_current(reveal=False)
        self._sync_hl_button()

    def hl_rows(self) -> set:
        return set(self._hl_rows)

    def hl_spans(self) -> dict:
        return {i: list(v) for i, v in self._hl_spans.items()}

    def row_rects(self, i: int) -> list:
        """줄 i 의 PDF 자리(이은 줄이면 원래 줄들) — 앱이 획과 겹치는지 셀 때."""
        return [tuple(x) for x in self._row_rects(i) if x]

    def row_count(self) -> int:
        return len(self._rows)

    def omit_tables(self) -> bool:
        return self.cb_omit.isChecked()

    def tables_mode(self) -> str:
        """`page_lines` 의 `tables` — '표·그림 생략' 이면 "omit_all"(제목 붙은 표·그림까지, SOT §3.3.1·§3.3.2), 아니면 "lines"."""
        return "omit_all" if self.cb_omit.isChecked() else "lines"

    def join_lines(self) -> bool:
        """260910(SOT §3.7): 종이 때문에 끊긴 문장을 이어서 보여 줄지."""
        return self.cb_join.isChecked()

    def reload(self):
        """표 옵션이 바뀌면 앱에 다시 뽑아 달라고 한다."""
        self.lineFocused.emit(-1, None)          # 앱이 이 신호로 재적재를 알아챈다

    def rows(self) -> list:
        return list(self._rows)

    def current_line(self) -> int:
        return self.edit.textCursor().blockNumber()

    # ---------------- 상호작용 ----------------
    def _on_cursor(self):
        """줄을 고르면 **본문 뷰어의 그 자리를 강조**한다(사용자 요청 260908)."""
        if self._loading:
            return
        i = self.current_line()
        if self.btn_tr.isChecked():
            self.tr_pane.set_current(i, reveal=self._translation_only())   # 261202-1(SOT §11): 번역 쪽 같은 줄
        if 0 <= i < len(self._rows):
            # 260910(SOT §3.7): 이은 줄은 **원래 줄들을 모두** 칠한다
            rcs = self._rows[i].get("rects") or (
                [self._rows[i]["rect"]] if self._rows[i].get("rect") else [])
            self.lineFocused.emit(self._page, list(rcs))

    def _on_text_changed(self):
        if self._loading:
            return
        # 260908-6(SOT §5.1.1) 안전망: 줄 수가 달라졌다면 **어느 줄을 고쳤는지 알 수 없다**.
        #   그대로 두면 그 뒤의 편집이 전부 한 칸씩 어긋난 줄에 기록된다(사용자 보고).
        #   위 편집기가 막아 두었으므로 여기 오면 안 되지만, 오면 되돌리고 알린다.
        if self.edit.document().blockCount() != len(self._rows):
            self._resync_blocks()
            return
        i = self.current_line()
        if not (0 <= i < len(self._rows)):
            return
        blk = self.edit.document().findBlockByNumber(i)
        if not blk.isValid():
            return
        txt = blk.text()
        if txt != self._rows[i].get("text"):
            orig = self._rows[i].get("orig") or self._rows[i].get("text") or ""
            self._rows[i].setdefault("orig", orig)
            self._rows[i]["text"] = txt
            self.lineEdited.emit(self._page, i, txt, orig)
            if self.btn_tr.isChecked():
                self.tr_pane.set_row(i, txt)              # 261202-1(SOT §11): 고친 줄만 잠시 뒤 다시
            rcs = self._rows[i].get("rects") or (
                [self._rows[i]["rect"]] if self._rows[i].get("rect") else [])
            self.lineFocused.emit(self._page, list(rcs))

    def _merge_line_with_next(self, i: int) -> bool:
        """`i` 번 줄과 그 다음 줄을 **한 줄로** 합친다 (SOT §5.1.2, 260910-11 사용자 요청).

        사용자 요청: *"2개 이상의 문단을 합칠 때, 1번째 문단의 좌상 점과 (좌·우 폭),
        2번째 문단의 우하점과 (좌·우 폭)을 확인하여 두 문단의 PDF 블록을 합치도록"*.

        **자리를 어떻게 합치나.** 두 줄의 사각형을 모두 감싸는 하나로 만든다 —
        왼쪽은 둘 중 더 왼쪽, 위는 첫 줄의 위, 오른쪽은 둘 중 더 오른쪽, 아래는 둘째
        줄의 아래. 즉 **첫 줄의 좌상 · 둘째 줄의 우하**가 그대로 모서리가 된다.

        **칠하기는 원래 줄들을 따로 기억한다**(`rects`). 합친 하나로만 칠하면 두 문단
        사이의 빈 곳까지 덮어 버린다. 반영(§5.1)은 `rects` 를 지우고 합친 자리에 쓴다.

        세 줄 이상은 이 동작을 **거듭하면** 된다 — 합친 줄에서 다시 Backspace 를 누른다.
        """
        rows = self._rows
        if not (0 <= i < len(rows) - 1):
            return False
        a, b = rows[i], rows[i + 1]
        ta, tb = a.get("text", ""), b.get("text", "")
        sep = "" if (not ta or ta.endswith(" ") or not tb) else " "
        merged = ta + sep + tb

        ra = a.get("rects") or ([a["rect"]] if a.get("rect") else [])
        rb = b.get("rects") or ([b["rect"]] if b.get("rect") else [])
        rects = list(ra) + list(rb)
        rect = None
        if rects:
            rect = (min(r[0] for r in rects), min(r[1] for r in rects),
                    max(r[2] for r in rects), max(r[3] for r in rects))

        a.setdefault("orig", a.get("text") or "")
        a["orig"] = (a.get("orig") or "") + sep + (b.get("orig") or tb)
        a["text"] = merged
        a["rects"] = rects
        if rect:
            a["rect"] = rect
        del rows[i + 1]

        self._loading = True
        try:
            from PyQt6.QtGui import QTextCursor
            self.edit.setPlainText(chr(10).join(r.get("text", "") for r in rows))
            self._apply_styles()
            blk = self.edit.document().findBlockByNumber(i)
            if blk.isValid():
                c = QTextCursor(blk)
                c.setPosition(blk.position() + min(len(ta) + len(sep), len(merged)))
                self.edit.setTextCursor(c)
        finally:
            self._loading = False
        self.lineEdited.emit(self._page, i, merged, a.get("orig") or "")
        self.lineFocused.emit(self._page, list(rects))
        self._tr_sync()                                   # 261202-1(SOT §11): 줄 수가 바뀌었다(번역은 문장 기억으로 빠르다)
        self.info.setText(tr("두 줄을 합쳤습니다 — 반영하면 두 자리가 하나로 들어갑니다."))
        return True

    def find_rect(self, rect):
        """본문 줄 상자(PDF pt) → (줄 번호, 그 줄 안의 상자 번호) 또는 None (SOT §5.1.5)."""
        if not rect:
            return None
        cur = self.current_line()
        order = ([cur] if 0 <= cur < len(self._rows) else []) + [i for i in range(len(self._rows)) if i != cur]
        for i in order:
            r = self._rows[i]
            for k, q in enumerate(r.get("rects") or ([r["rect"]] if r.get("rect") else [])):
                if q and all(abs(float(a) - float(b)) <= 0.5 for a, b in zip(q, rect)):
                    return i, k
        return None

    def stretch_line(self, old_rect, new_rect, text: str) -> bool:
        """본문에서 줄 상자를 끌어 늘린 자리의 글(`text`)을 그 줄의 **그 상자 자리**에 넣는다 (SOT §5.1.5, 261103-15 사용자 지시).

        이은 줄(§3.7)은 원래 줄마다의 글(`line_texts`, 261104-11 — `parts` 는 고침 저장소의 (자리, 글) 짝)로 상자 `k` 의 글이 어디서 시작하는지 찾는다 — 왼쪽으로 늘렸으면 그 앞,
        오른쪽이면 다음 상자의 글 앞(마지막이면 줄 끝). 찾지 못하면(사용자가 그 사이를 고쳤다) 첫 상자는 줄 앞, 그 밖은 줄 끝.
        고침으로 남는다(`lineEdited`) — [저장] 때 반영되고, 상자 자리도 늘린 대로 바뀐다."""
        hit = self.find_rect(old_rect)
        text = (text or "").strip()
        if hit is None or not text:
            return False
        i, k = hit
        r = self._rows[i]
        rects = list(r.get("rects") or ([r["rect"]] if r.get("rect") else []))
        cur_t = r.get("text") or ""
        left = float(new_rect[0]) < float(old_rect[0]) - 0.5
        parts = list(r.get("line_texts") or [cur_t])
        starts = None
        if len(parts) == len(rects):
            starts, pos = [], 0
            for p in parts:
                key = p.strip()[:6]
                j = cur_t.find(key, pos) if key else -1
                if j < 0:
                    starts = None
                    break
                starts.append(j)
                pos = j + len(key)
        if left:
            at = starts[k] if starts else (0 if k == 0 else len(cur_t))
        else:
            at = starts[k + 1] if starts and k + 1 < len(starts) else len(cur_t)
        head, tail = cur_t[:at].rstrip(), cur_t[at:].lstrip()
        glue_l = "" if (not head or head[-1] in "([{") else " "
        glue_r = "" if (not tail or tail[0] in ",.;:)]}") else " "
        new_t = head + glue_l + text + glue_r + tail
        r.setdefault("orig", cur_t)
        r["text"] = new_t
        if len(parts) == len(rects) and 0 <= k < len(parts):
            parts[k] = (text + " " + parts[k]) if left else (parts[k] + " " + text)
            r["line_texts"] = parts
        if 0 <= k < len(rects):
            rects[k] = tuple(new_rect)
            r["rects"] = rects
            r["rect"] = (min(q[0] for q in rects), min(q[1] for q in rects),
                         max(q[2] for q in rects), max(q[3] for q in rects))
        blk = self.edit.document().findBlockByNumber(i)
        if blk.isValid():
            self._loading = True
            try:
                c = QTextCursor(blk)
                c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                c.insertText(new_t)
                c = QTextCursor(blk)
                c.setPosition(blk.position() + min(len(head) + len(glue_l) + len(text), len(new_t)))
                self.edit.setTextCursor(c)
            finally:
                self._loading = False
        self.lineEdited.emit(self._page, i, new_t, r.get("orig") or "")
        self.lineFocused.emit(self._page, list(rects))
        self.info.setText(tr("늘린 자리의 글을 넣었습니다: {t}").format(t=text))
        return True

    def _resync_blocks(self) -> None:
        """줄 수가 어긋났을 때 지금의 `_rows` 로 되돌린다(260908-6 안전망)."""
        self._loading = True
        try:
            cur_line = min(self.current_line(), max(0, len(self._rows) - 1))
            self.edit.setPlainText(chr(10).join(r.get("text", "") for r in self._rows))
            self._apply_styles()
            blk = self.edit.document().findBlockByNumber(cur_line)
            if blk.isValid():
                self.edit.setTextCursor(QTextCursor(blk))
        finally:
            self._loading = False
        self.info.setText(tr("줄은 지우거나 새로 만들 수 없습니다 — 내용을 비우면 그 줄이 지워집니다."))

    # ---------------- 하이라이트 (SOT §6.1 — 261204-6 하나, 261204-9 고른 글만·토글) ----------------
    def _hl_view(self):
        """글을 고른 칸 — 초점이 있는 칸(원문 칸 또는 보이는 번역창) 하나. 다른 칸에 남은 옛 선택을 쓰면 엉뚱한 곳을 칠한다."""
        tr_on = self.btn_tr.isChecked() and self.tr_pane.isVisible()
        if tr_on and self.tr_pane.view.hasFocus():
            return self.tr_pane.view
        if self.edit.hasFocus() or not tr_on:
            return self.edit
        return self.tr_pane.view if self.tr_pane.view.textCursor().hasSelection() and \
            not self.edit.textCursor().hasSelection() else self.edit

    def _pick(self):
        """고른 것 — ("chars", [(줄, 시작, 끝)…])(원문 칸) · ("rows", 처음, 끝)(번역창 — 번역 줄 i = 원문 줄 i) · None(고른 것 없음)."""
        v = self._hl_view()
        cur = v.textCursor()
        if not cur.hasSelection():
            return None
        doc = v.document()
        s, e = sorted((cur.selectionStart(), cur.selectionEnd()))
        b0, b1 = doc.findBlock(s), doc.findBlock(max(s, e - 1))
        if v is not self.edit:
            lo, hi = sorted((b0.blockNumber(), b1.blockNumber()))
            return ("rows", max(0, lo), min(len(self._rows) - 1, hi))
        out = []
        blk = b0
        while blk.isValid() and blk.blockNumber() <= b1.blockNumber():
            i = blk.blockNumber()
            if 0 <= i < len(self._rows):
                a = max(0, s - blk.position())
                b = min(blk.length() - 1, e - blk.position())
                if b > a:
                    out.append((i, a, b))
            blk = blk.next()
        return ("chars", out) if out else None

    def _cursor_span(self):
        """선택이 없을 때 원문 칸 커서가 든 칠(이어진 칠한 글자 덩이) — (줄, 시작, 끝) 또는 None."""
        cur = self.edit.textCursor()
        blk = cur.block()
        i, k = blk.blockNumber(), cur.position() - blk.position()
        for a, b in self._hl_own.get(i, ()):                 # 261204-24: PolyPDF 칠만(남의 하이라이트는 지우지 않는다)
            if a <= k <= b and (a < k or k < b):
                return (i, a, b)
        return None

    def _rects_for(self, pick) -> list:
        """고른 것 → 칠할 본문 자리(pt). 원문 칸은 고른 글자가 든 낱말 자리, 번역창은 줄 전체(이은 줄이면 원래 줄 모두)."""
        from viewer import text_hl_map as _hm
        if pick is None:
            return []
        if pick[0] == "rows":
            out = []
            for i in range(pick[1], pick[2] + 1):
                out.extend(self.row_rects(i))
            return out
        out = []
        for i, a, b in pick[1]:
            out.extend(_hm.rects_for_span(self._rows[i], a, b, self._hl_words))
        return out

    def _current_row_pick(self):
        """261204-35(SOT §6.1): 고른 것이 없을 때의 대상 — 현재 줄(문장) 전체. 원문 칸이면 글자 전부, 번역창이 초점이면 그 줄."""
        i = self.current_line() if self._rows else -1
        if not (0 <= i < len(self._rows)):
            return None
        if self._hl_view() is not self.edit:
            return ("rows", i, i)
        n = len(self._rows[i].get("text") or "")
        return ("chars", [(i, 0, n)]) if n > 0 else None

    def toggle_highlight(self) -> bool:
        """하이라이트 단추·Ctrl+Alt+H·우클릭 '하이라이트' — 토글(SOT §6.1).
        261204-35: 고른 것이 없으면 현재 줄(문장) 전체를 토글한다(종전 261204-9: 커서가 든 칠 덩이를 지움)."""
        pick = self._pick() or self._current_row_pick()
        if pick is None:
            self.info.setText(tr("칠할 글을 먼저 고르세요."))
            self._sync_hl_button()
            return False
        rects = self._rects_for(pick)
        if not rects:
            self.info.setText(tr("이 줄은 본문 자리를 몰라 칠할 수 없습니다."))
            self._sync_hl_button()
            return False
        # 본문에 획으로(또는 잘라 지움) — 원문 칸·번역창은 그 획에서 다시 칠해진다(앱 `_sync_text_hl`)
        self.highlightToggled.emit(self._page, rects)
        self._drop_selection()
        return True

    def _drop_selection(self) -> None:
        """261205-2(SOT §6.1 '칠한 뒤 고름'): 칠하거나 지운 뒤 원문 칸·번역창의 고름을 푼다(커서는 고른 끝에) —
        고름이 남으면 Qt 고름 색(파랑)이 칠을 덮어, 낱말 상자로 넓어진 칠의 앞뒤 끝만 노랑으로 보였다(사용자 보고)."""
        for v in (self.edit, self.tr_pane.view):
            c = v.textCursor()
            if c.hasSelection():
                c.clearSelection()
                v.setTextCursor(c)
        self._sync_hl_button()

    def _hl_run_at(self, view, pos):
        """261205-8(SOT §6.1 '마우스 아래 칠'): 우클릭한 자리의 PolyPDF 칠 덩이 — [(줄, 시작, 끝)…] 또는 None.
        자리가 고른 글 위(양 끝 포함)면 None(고른 글이 대상). 줄 끝까지 칠했고 다음 줄이 첫 글자부터 칠해져 있으면 이어 본다."""
        if not self._hl_own or not self._rows:
            return None
        cur = view.textCursor()
        k_abs = view.cursorForPosition(pos).position()
        if cur.hasSelection() and min(cur.selectionStart(), cur.selectionEnd()) <= k_abs <= max(cur.selectionStart(), cur.selectionEnd()):
            return None
        blk = view.document().findBlock(k_abs)
        i = blk.blockNumber()
        if not (0 <= i < len(self._rows)):
            return None
        spans = sorted(self._hl_own.get(i, ()))
        if view is self.edit:
            k = k_abs - blk.position()
            spans = [(a, b) for a, b in spans if a <= k <= b and (a < k or k < b)][:1]
        if not spans:
            return None

        def text(j):
            return self._rows[j].get("text") or ""

        def head(j):                                        # 줄 첫 글자(앞 빈칸 건너)
            t = text(j)
            return len(t) - len(t.lstrip())

        def tail(j):                                        # 줄 끝(뒤 빈칸 건너)
            return len(text(j).rstrip())

        run = [(i, a, b) for a, b in spans]
        j = i
        while run[-1][2] >= tail(j) and j + 1 < len(self._rows):
            nxt = sorted(self._hl_own.get(j + 1, ()))
            if not nxt or nxt[0][0] > head(j + 1):
                break
            j += 1
            run.append((j, nxt[0][0], nxt[0][1]))
        j = i
        while run[0][1] <= head(j) and j - 1 >= 0:
            prv = sorted(self._hl_own.get(j - 1, ()))
            if not prv or prv[-1][1] < tail(j - 1):
                break
            j -= 1
            run.insert(0, (j, prv[-1][0], prv[-1][1]))
        return run

    def cut_highlight(self, run=None) -> bool:
        """우클릭 '하이라이트 지우기' — 우클릭한 자리의 칠 덩이(`run`, 261205-8), 없으면 고른 글(없으면 커서가 든 칠)의 칠을
        세 곳에서 잘라 지운다(SOT §6.1)."""
        pick = ("chars", list(run)) if run else self._pick()
        if pick is None:
            sp = self._cursor_span()
            pick = ("chars", [sp]) if sp is not None else None
        rects = self._rects_for(pick)
        if not rects:
            self.info.setText(tr("지울 하이라이트를 먼저 고르세요."))
            return False
        self.highlightCut.emit(self._page, rects)
        self._drop_selection()
        return True

    def hl_pressed(self) -> bool:
        """눌림 표시 — 고른 범위(261204-35: 고른 것이 없으면 현재 줄 전체 — 토글의 대상과 같게)가 **전부** 칠해져 있나(SOT §6.1 '눌림')."""
        pick = self._pick() or self._current_row_pick()
        if pick is None:
            return False
        # 261204-24(SOT §6.1 '눌림'): PolyPDF 칠만 센다 — 토글 판정(앱 `_hl_own_marks`)과 같은 기준
        if pick[0] == "rows":
            return all(self._hl_own.get(i) for i in range(pick[1], pick[2] + 1))
        for i, a, b in pick[1]:
            t = self._rows[i].get("text") or ""
            spans = self._hl_own.get(i, ())
            for k in range(a, min(b, len(t))):
                if not t[k].isspace() and not any(s0 <= k < s1 for s0, s1 in spans):
                    return False
        return True

    def _sync_hl_button(self) -> None:
        on = bool(self._rows) and self.hl_pressed()
        if self.btn_hl.isChecked() != on:
            self.btn_hl.blockSignals(True)
            self.btn_hl.setChecked(on)
            self.btn_hl.blockSignals(False)

    def _hl_menu(self, view, pos) -> None:
        """원문 칸·번역창 우클릭 — Qt 기본 메뉴 끝에 '하이라이트'(토글, Ctrl+Alt+H)·'하이라이트 지우기'(SOT §6.1)."""
        menu = view.createStandardContextMenu(pos)
        menu.addSeparator()
        # 261204-33(SOT §11.5 '우클릭으로 바꾸기'): 보기 항목 하나 — 나란히면 이 칸만, 하나만 보면 나란히로
        got = self._view_menu_item(view)
        if got is not None:
            label, key = got
            va = menu.addAction(label)
            va.setObjectName("textViewMode")
            va.triggered.connect(lambda _=False, k=key: self._set_view_from_menu(k))
            menu.addSeparator()
        a = menu.addAction(tr("하이라이트") + "\t" + self._hl_key_text())
        a.triggered.connect(lambda _=False: self.toggle_highlight())
        b = menu.addAction(tr("하이라이트 지우기"))
        run = self._hl_run_at(view, pos)                     # 261205-8: 우클릭한 자리의 칠 — 고르지 않아도 그것을 지운다
        b.triggered.connect(lambda _=False, r=run: self.cut_highlight(r))
        b.setEnabled(bool(self._hl_own))
        if self._hl_own:
            # 261205-2(SOT §6.1): 이 쪽에 PolyPDF 칠이 있을 때만 — 앱 `_hl_clear_page` 한 함수(본문 우클릭과 같은 동작)
            c = menu.addAction(tr("이 쪽 하이라이트 모두 지우기"))
            c.setObjectName("hlClearPage")
            c.triggered.connect(lambda _=False: self.highlightClearPage.emit(self._page))
        # Qt 표준 글 칸 메뉴와 같이 막지 않고 띄운다(popup) — exec 로 막으면 메뉴가 떠 있는 동안 이벤트 루프가 이 함수에 묶인다
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        menu.popup(view.viewport().mapToGlobal(pos))

    def _view_menu_item(self, view):
        """우클릭 보기 항목 — (글, 할 일) 또는 None([번역 ▾] 이 숨겨져 있을 때). 할 일: "off"(원문만)·"only"·"side"."""
        if self.btn_tr.isHidden():
            return None
        if self._side_by_side():
            if view is self.tr_pane.view:
                return tr("번역문만 보기"), "only"
            return tr("원문만 보기"), "off"
        return tr("병렬 보기"), "side"

    def _set_view_from_menu(self, key: str) -> None:
        """본체·▾ 와 같은 길 — 원문만 = 끔(기억한 보기는 그대로), 번역만·나란히 = ▾ 에서 고른 것과 같다."""
        if key == "off":
            self.set_translate_enabled(False)
        else:
            self._pick_translate_mode(key)

    def _hl_key_text(self) -> str:
        """메뉴 오른쪽에 보일 하이라이트 키 — 앱이 단축키 창 값으로 준다(`set_hl_key`, 기본 Ctrl+Alt+H)."""
        return getattr(self, "_hl_key", "Ctrl+Alt+H")

    def set_hl_key(self, text: str) -> None:
        """단추 풍선의 키캡은 앱의 `key_hints.bind(btn_hl, "text_highlight")` 가 붙인다 — 여기는 메뉴 글만."""
        self._hl_key = str(text or "")

    def highlighted_lines(self) -> list:
        """칠해진 줄 → [{"line": i, "text": 그 줄 글, "style": …}] (SOT §6 — 261204-6 부터 줄 단위)."""
        out = []
        doc = self.edit.document()
        for i in sorted(self._hl_rows):
            blk = doc.findBlockByNumber(i)
            if not blk.isValid():
                continue
            style = (self._rows[i].get("style") if i < len(self._rows) else "body")
            out.append({"line": i, "text": blk.text().strip(), "style": style})
        return out

    def _on_make_bookmarks(self):
        picks = self.highlighted_lines()
        if not picks:
            self.info.setText(tr("먼저 [하이라이트] 로 글을 칠하세요."))
            return
        items = []
        for p in picks:
            title = (p["text"] or "").strip()[:40]
            if not title:
                continue
            items.append({"page": self._page + 1, "title": title,
                          "level": 1 if p["style"] == "title" else 2})
        if items:
            self.bookmarkFromHighlight.emit(items)
            self.info.setText(tr('책갈피 {n}개를 만들었습니다 — 책갈피창에서 [저장] 하세요.').format(n=len(items)))
