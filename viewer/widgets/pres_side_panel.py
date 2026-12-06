"""발표(전체화면) 우측 패널 — 번역·텍스트·단어장 (발표 SOT §6.5, 261205-9).

무엇을 보이는지(줄 만들기·고침·OCR·번역 엔진·단어 뜻)는 텍스트 창 SOT §3·§11·단어장 SOT §11 이 소유한다 — 이 패널은
발표 창이 넘겨 준 결과를 보이고, 누른 줄을 `lineActivated(page0, i)` 로 알린다. 패널 안의 현재 줄 칠은 **패널 안에서만**,
발표 화면에는 그 줄의 링크 밑줄 하나뿐(§6.5 링크 표시, 261205-24 — 칠·상자 없음).
"""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QTextDocumentFragment
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QStackedWidget, QTextEdit,
                             QVBoxLayout, QWidget)

from viewer.i18n import tr
from viewer.theme import LINK_BLUE, PRES_PANEL_BG, rgba as _rgba

SIDE_EDGE_PX = 6            # 창 오른쪽 끝 이만큼 안으로 마우스가 가면 펼친다(왼쪽 썸네일 §10 과 짝)
SIDE_W_FRAC = 0.30          # 패널 폭 = 창 폭 × 이 값
SIDE_HIDE_MS = 600          # 핀이 꺼져 있으면 패널 밖으로 나간 뒤 이만큼 지나 접는다
SIDE_FONT_DEFAULT = 16      # 패널 전체 글 크기(pt)
SIDE_FONT_MIN = 10
SIDE_FONT_MAX = 40
SIDE_FONT_STEP = 2
SIDE_MARK_COLOR = LINK_BLUE  # 261205-24: 발표 화면의 현재 줄 링크 밑줄 — 디자인 SOT §2.5 하이퍼링크 파랑(261205-32: 공용 토큰)
SIDE_MARK_PX = 2            # 그 밑줄 굵기(px)
SIDE_KEEP_PAGES = 40         # 261205-32(점검 L2): 발표 창이 쪽 줄·단어장을 보관하는 최근 쪽 수
SIDE_KINDS = ("translate", "text", "vocab")      # 기본은 번역(사용자 결정 261205)

_CSS = ("QWidget#pres_side{background:%s;}" % PRES_PANEL_BG +       # 261205-42(점검 L4): 값은 theme 토큰
        "QTextEdit{background:%s;color:#eee;border:none;}" % PRES_PANEL_BG +
        "QLabel{color:#ccc;}"
        "QPushButton{background:rgba(255,255,255,0.10);color:#fff;border:none;border-radius:6px;padding:4px 8px;}"
        "QPushButton:hover{background:rgba(255,255,255,0.22);}"
        "QPushButton:checked{background:%s;}" % _rgba(LINK_BLUE, 0.85))


def clamp_font(pt) -> int:
    try:
        v = int(pt)
    except (TypeError, ValueError):
        v = SIDE_FONT_DEFAULT
    return max(SIDE_FONT_MIN, min(SIDE_FONT_MAX, v))


class PresSidePanel(QWidget):
    """머리 줄 [번역|텍스트|단어장] · ‹ p.N › · 글 작게·크게 · 핀, 몸통은 고른 내용 하나."""

    lineActivated = pyqtSignal(int, int)     # (page0, 줄 번호 — 단어장이면 단어 번호) 누른 줄로 가기
    pageBrowse = pyqtSignal(int)             # ‹ › — 패널만 앞·뒤 쪽(발표 화면은 그대로)
    optionsChanged = pyqtSignal(object)      # {"kind", "font", "pin"} — 기억
    currentChanged = pyqtSignal()            # 261205-24: 현재 줄·보임이 바뀜 — 발표 화면 링크 밑줄을 다시 긋게
    pageEdge = pyqtSignal(int)               # 261205-28: 글이 끝(+1)·처음(-1)까지 스크롤된 뒤 휠 — 다음·앞 쪽

    def __init__(self, owner, kind: str = "translate", font: int = SIDE_FONT_DEFAULT, pin: bool = False):
        super().__init__(owner)
        self.setObjectName("pres_side")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(_CSS)
        self.setCursor(Qt.CursorShape.ArrowCursor)       # 발표 포인터가 패널 위에서 사라지지 않게(§7)
        self.setMouseTracking(True)                      # 패널 위 이동은 발표 창으로 넘기지 않는다
        self._kind = kind if kind in SIDE_KINDS else SIDE_KINDS[0]
        self._font = clamp_font(font)
        self._pin = bool(pin)
        self._page = -1
        self._texts: list = []       # 줄 글(번역·텍스트)
        self._vwords: list = []      # 단어장 줄 글
        self._cur = -1
        self._cur_n = 1                    # 261205-76: 함께 칠할 줄 수(발표 읽기)
        self._press = None
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(SIDE_HIDE_MS)
        self._hide_timer.timeout.connect(self._auto_hide)

        from viewer.widgets.icons import themed_icon as _ti, color_icon as _ci
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(4)
        self._kind_btns = {}
        for k, label, icon in (("translate", tr("번역"), "translate"), ("text", tr("텍스트"), "text"),
                               ("vocab", tr("단어장"), "vocab")):
            # 261205-18(§6.5): `translate` 는 색 그림(_COLOR_DRAW)에만 있다 — 단색 표에 없으면 색 그림으로(빈 그림 금지)
            ic = _ti(icon, True, 16, dpr=2.0)
            if ic.isNull():
                ic = _ci(icon, True, 16, dpr=2.0)
            b = QPushButton(ic, label)
            b.setIconSize(QSize(16, 16))
            b.setCheckable(True)
            b.setObjectName(f"pres_side_{k}")
            b.clicked.connect(lambda _=False, kk=k: self.set_kind(kk))
            head.addWidget(b)
            self._kind_btns[k] = b
        head.addStretch(1)
        self._b_prev = QPushButton(_ti("chevron_left", True, 16, accent=True, dpr=2.0), "")
        self._b_prev.setToolTip(tr("앞 쪽 글 보기 (발표 화면은 그대로)"))
        self._b_prev.clicked.connect(lambda: self.pageBrowse.emit(-1))
        self._lbl_page = QLabel("")
        self._b_next = QPushButton(_ti("chevron_right", True, 16, accent=True, dpr=2.0), "")
        self._b_next.setToolTip(tr("뒤 쪽 글 보기 (발표 화면은 그대로)"))
        self._b_next.clicked.connect(lambda: self.pageBrowse.emit(+1))
        self._b_small = QPushButton(_ti("zoom_out", True, 16, dpr=2.0), "")
        self._b_small.setToolTip(tr("글자 작게"))
        self._b_small.clicked.connect(lambda: self.set_font_pt(self._font - SIDE_FONT_STEP))
        self._b_big = QPushButton(_ti("zoom_in", True, 16, dpr=2.0), "")
        self._b_big.setToolTip(tr("글자 크게"))
        self._b_big.clicked.connect(lambda: self.set_font_pt(self._font + SIDE_FONT_STEP))
        self._b_pin = QPushButton(_ti("pin", True, 16, dpr=2.0), "")
        self._b_pin.setCheckable(True)
        self._b_pin.setChecked(self._pin)
        self._b_pin.setToolTip(tr("고정 — 켜면 패널을 접지 않고, 발표 화면은 패널 왼쪽에 맞춰 보입니다"))
        self._b_pin.toggled.connect(self.set_pinned)
        for b in (self._b_prev, self._lbl_page, self._b_next, self._b_small, self._b_big, self._b_pin):
            head.addWidget(b)
        v.addLayout(head)
        self._note = QLabel("")
        self._note.setWordWrap(True)
        self._note.hide()
        v.addWidget(self._note)

        from viewer.widgets.translate_pane import TranslatePane
        self.tr_pane = TranslatePane(self)
        self.tr_pane.lineClicked.connect(lambda i: self._activate(i))
        self.text_view = self._make_view()
        self.vocab_view = self._make_view()
        self.tr_pane.view.viewport().installEventFilter(self)   # 261205-28: 번역 글 칸 휠도 끝에서 쪽 넘김
        # 261205-34(입력 SOT §2.13 B): 글 칸 끝의 휠은 텍스트 창과 같은 '멈췄다 한 번 더' — 공용 도우미 하나
        from viewer.widgets.wheel_pager import EdgeWheelPager, ScrollLander
        self._pager = EdgeWheelPager(lambda d: self.pageEdge.emit(1 if d > 0 else -1))
        # 261205-42(텍스트 창 SOT §4.1 '자리 잡기'): 새 쪽 맨 위·끝 — 공용 도우미. 번역 칸은 번역창 것(`tr_pane.land`)
        self._landers = {"text": ScrollLander(self.text_view.verticalScrollBar()),
                         "vocab": ScrollLander(self.vocab_view.verticalScrollBar())}
        self._stack = QStackedWidget()
        for w in (self.tr_pane, self.text_view, self.vocab_view):
            self._stack.addWidget(w)
        v.addWidget(self._stack, 1)
        # 발표 창이 방향키·숫자를 받도록(발표 SOT §3 포커스 규칙)
        for w in self.findChildren(QWidget):
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._apply_font()
        self._sync_kind()
        self.hide()

    # ---------- 바깥에서 ----------
    def kind(self) -> str:
        return self._kind

    def font_pt(self) -> int:
        return self._font

    def pinned(self) -> bool:
        return self._pin

    def page(self) -> int:
        return self._page

    def current(self) -> int:
        return self._cur

    def set_kind(self, kind: str) -> None:
        if kind not in SIDE_KINDS:
            return
        changed = kind != self._kind
        self._kind = kind
        self._sync_kind()
        if changed:
            self._emit_opts()

    def set_font_pt(self, pt) -> None:
        pt = clamp_font(pt)
        if pt == self._font:
            return
        self._font = pt
        self._apply_font()
        self._emit_opts()

    def set_pinned(self, on: bool) -> None:
        on = bool(on)
        if self._b_pin.isChecked() != on:
            self._b_pin.blockSignals(True)
            self._b_pin.setChecked(on)
            self._b_pin.blockSignals(False)
        if on == self._pin:
            return
        self._pin = on
        self._hide_timer.stop()
        self._emit_opts()
        own = self.parentWidget()
        if own is not None and hasattr(own, "_side_reserve_changed"):
            own._side_reserve_changed()

    def set_busy(self, page0: int, msg: str) -> None:
        """그 쪽 글을 받는 중 — 앞 쪽 글은 지우고 안내만."""
        self.set_content(page0, [], [], note=msg)

    def set_content(self, page0: int, texts, vwords, note: str = "") -> None:
        """그 쪽의 줄 글(번역·텍스트가 함께 씀)과 단어장 줄 글 — None 이면 그 내용이 없다(안내만)."""
        if int(page0) != self._page:
            self._release_land()              # 다른 쪽 — 앞 쪽 끝에 붙어 있기 끝(같은 쪽을 다시 채우면 남는다)
        self._page = int(page0)
        self._lbl_page.setText(tr("p.{page}").format(page=self._page + 1))
        self._texts = [str(t or "").replace("\n", " ") for t in (texts or [])]
        self._vwords = None if vwords is None else [str(t or "") for t in vwords]
        self._cur = -1
        self._cur_n = 1
        self.text_view.setPlainText("\n".join(self._texts))
        self.tr_pane.set_rows(self._texts)
        self.vocab_view.setPlainText("\n".join(self._vwords or []))
        self._bold_lemmas()
        self._note_text = note
        self._sync_kind()
        if not note:
            self._land(self._pager.arrived())  # 261205-34: 휠로 넘어온 쪽 — 다음 쪽 맨 위, 앞 쪽 맨 끝

    def edge_cancel(self) -> None:
        """261205-34: 휠로 낸 넘김이 넘어가지 않았다(파일 첫·끝) — 기다림·자리 잡기 표식을 지운다."""
        self._pager.cancel()

    def _land(self, kind) -> None:
        """다음 쪽은 맨 위, 앞 쪽은 맨 끝 — 텍스트 창과 같은 공용 자리 잡기(`wheel_pager.ScrollLander`, 텍스트 창 SOT §4.1).
        끝은 글 배치·번역이 늦게 채워져 막대 범위가 뒤에 늘어도 붙어 있다 — 다음 휠·다른 쪽·상한(번역 칸은 상한 없음)까지."""
        if kind not in ("top", "end"):
            # 261205-74: 같은 쪽을 다시 채울 때(arrived() 가 이미 쓰여 None)는 앞 자리 잡기를 그대로 둔다 — 종전에는 여기서 놓아,
            #   앞 쪽으로 넘긴 뒤 번역이 채워져 길어지면 글 칸이 끝에 붙어 있지 않았다(다른 쪽이면 set_content 가 이미 놓는다)
            return
        self._release_land()
        if self._kind == SIDE_KINDS[0]:
            self.tr_pane.land(kind)
        else:
            self._landers[self._kind].land(kind)

    def _release_land(self) -> None:
        for ld in self._landers.values():
            ld.release()
        self.tr_pane.release_land()

    def set_current(self, i: int, n: int = 1) -> None:
        """마우스 구역의 줄(단어장이면 단어) — 패널 안에서만 칠하고 보이게.
        261205-76(발표 SOT §6.8): n — 읽는 문장이 걸친 줄 수(i ~ i+n-1 을 함께 칠한다, 번역·텍스트만). 첫 줄이 보이게."""
        i, n = int(i), max(1, int(n))
        if i == self._cur and n == getattr(self, "_cur_n", 1):
            return
        self._cur = i
        self._cur_n = n
        self._paint_current()

    # ---------- 안 ----------
    def _make_view(self) -> QTextEdit:
        w = QTextEdit()
        w.setReadOnly(True)
        w.setAcceptRichText(False)
        w.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        w.viewport().installEventFilter(self)
        w.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        return w

    def _emit_opts(self) -> None:
        self.optionsChanged.emit({"kind": self._kind, "font": self._font, "pin": self._pin})

    def _apply_font(self) -> None:
        f = QFont(self.font())
        f.setPointSize(self._font)
        for w in (self.text_view, self.vocab_view, self.tr_pane.view):
            w.setFont(f)
        self._bold_lemmas()
        self._b_small.setEnabled(self._font > SIDE_FONT_MIN)
        self._b_big.setEnabled(self._font < SIDE_FONT_MAX)

    def _bold_lemmas(self) -> None:
        """단어장 줄의 '단어' 부분(첫 ' — ' 앞)을 굵게."""
        from PyQt6.QtGui import QTextCharFormat, QTextCursor
        doc = self.vocab_view.document()
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Bold)
        for n, t in enumerate(self._vwords or []):
            k = t.find(" — ")
            if k <= 0:
                continue
            blk = doc.findBlockByNumber(n)
            if not blk.isValid():
                break
            c = QTextCursor(blk)
            c.setPosition(blk.position() + k, QTextCursor.MoveMode.KeepAnchor)
            c.mergeCharFormat(fmt)

    def _show_note(self, text: str) -> None:
        self._note.setText(text or "")
        self._note.setVisible(bool(text))

    def _sync_kind(self) -> None:
        for k, b in self._kind_btns.items():
            b.setChecked(k == self._kind)
        self._stack.setCurrentIndex(SIDE_KINDS.index(self._kind))
        note = getattr(self, "_note_text", "")
        if self._kind == "vocab" and self._vwords is None:
            note = tr("이 PDF 의 단어장이 없습니다 — 본화면 단어장 창에서 이 PDF 를 연 뒤 [단어장 생성] 을 누르세요.")
        elif self._kind != "vocab" and self._page >= 0 and not self._texts and not note:
            note = tr("이 쪽에는 글이 없습니다.")
        self._show_note(note)
        self._paint_current()

    def _view(self) -> QTextEdit:
        return {"translate": self.tr_pane.view, "text": self.text_view, "vocab": self.vocab_view}[self._kind]

    def _paint_current(self) -> None:
        from viewer.widgets.translate_pane import block_selections, cur_line_color
        n = getattr(self, "_cur_n", 1)
        for w in (self.text_view, self.vocab_view):
            blk = w.document().findBlockByNumber(self._cur) if (w is self._view() and self._cur >= 0) else None
            sels = []
            if blk is not None:
                for k in range(n if w is self.text_view else 1):    # 261205-76: 걸친 줄 전부(단어장은 낱말 하나)
                    sels += block_selections(w, w.document().findBlockByNumber(self._cur + k), cur_line_color(w))
            w.setExtraSelections(sels)
            if blk is not None and blk.isValid():
                self._reveal(w, blk)
        if self._kind == "translate" and self._cur >= 0:
            self.tr_pane.set_current(self._cur, reveal=True, n=n)
        # 261205-34: 앞 쪽 끝으로 넘어온 직후 — 현재 줄 보이기가 끝 자리를 옮기지 않게
        (self.tr_pane._hold_land if self._kind == SIDE_KINDS[0] else self._landers[self._kind].hold)()
        self._emit_current()

    def _emit_current(self) -> None:
        """261205-32(점검 L2): (쪽·줄·종류·보임) 이 실제로 바뀔 때만 currentChanged — 같은 줄을 다시 칠해도 발표 화면은 그대로."""
        st = (self._page, self._cur, self._kind, self.isVisible())
        if st == getattr(self, "_cur_sent", None):
            return
        self._cur_sent = st
        self.currentChanged.emit()

    @staticmethod
    def _reveal(w, blk) -> None:
        r = w.document().documentLayout().blockBoundingRect(blk)
        sb = w.verticalScrollBar()
        top, h = sb.value(), w.viewport().height()
        if r.top() < top or r.bottom() > top + h:
            sb.setValue(int(max(0, r.top() - h / 3)))

    def _activate(self, i: int) -> None:
        if self._page >= 0 and i >= 0:
            self._cur = int(i)
            self._cur_n = 1
            self._paint_current()
            self.lineActivated.emit(self._page, int(i))

    def _auto_hide(self) -> None:
        from PyQt6.QtGui import QCursor
        inside = self.rect().contains(self.mapFromGlobal(QCursor.pos()))   # underMouse 는 떠날 때 Leave 가 안 오면 남는다
        if not self._pin and not inside:
            self.hide()
            own = self.parentWidget()
            if own is not None and hasattr(own, "setFocus"):
                own.setFocus()

    # ---------- 이벤트 ----------
    def showEvent(self, e):
        super().showEvent(e)
        self._emit_current()                  # 261205-24: 펼치면 링크 밑줄을 긋고

    def hideEvent(self, e):
        super().hideEvent(e)
        self._emit_current()                  # 접히면 지운다

    def eventFilter(self, obj, ev):
        """글 칸을 누르고 뗀 클릭(끌어 고르기가 아닌 것)이면 그 줄로 가기 — 고르기·복사는 그대로."""
        tv, vv = getattr(self, "text_view", None), getattr(self, "vocab_view", None)   # 만드는 중에도 이벤트가 온다
        if ev.type() == QEvent.Type.Wheel and tv is not None and vv is not None \
                and getattr(self, "_pager", None) is not None \
                and not (ev.modifiers() & Qt.KeyboardModifier.ControlModifier):
            view = {tv.viewport(): tv, vv.viewport(): vv, self.tr_pane.view.viewport(): self.tr_pane.view}.get(obj)
            if view is not None:
                # 261205-34(입력 SOT §2.13 B, 발표 SOT §6.5 '키 ↑↓'): 넘긴 흐름의 남은 휠은 버리고,
                #   스크롤한 뒤 끝에서 멈췄다 한 번 더면 넘긴다
                ev.accept()
                if self._pager.swallow(ev):
                    return True
                self._release_land()          # 사람이 다시 굴렸다 — 끝에 붙어 있기 끝
                sb = view.verticalScrollBar()
                before = sb.value()
                view.wheelEvent(ev)           # 글 칸 기본 스크롤 그대로
                self._pager.flow(ev, sb.value() - before, sb)
                self._pager.done()
                return True
        if tv is not None and vv is not None and obj in (tv.viewport(), vv.viewport()):
            t = ev.type()
            if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                self._press = ev.position().toPoint()
            elif (t == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton
                    and self._press is not None):
                p0, self._press = self._press, None
                p = ev.position().toPoint()
                view = self.text_view if obj is self.text_view.viewport() else self.vocab_view
                n = len(self._texts) if view is self.text_view else len(self._vwords or [])
                if (p - p0).manhattanLength() <= 4:
                    i = view.cursorForPosition(p).blockNumber()
                    if 0 <= i < n:
                        self._activate(i)
        return super().eventFilter(obj, ev)

    def enterEvent(self, e):
        self._hide_timer.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._pin:
            self._hide_timer.start()
        super().leaveEvent(e)

    # 패널 안의 누름·휠·이동은 발표 창으로 넘기지 않는다(넘김·그리기 없음 — 발표 SOT §6.5 '조작')
    def wheelEvent(self, e):
        e.accept()

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()

    def mouseMoveEvent(self, e):
        self._hide_timer.stop()
        e.accept()

    def contextMenuEvent(self, e):
        e.accept()


def vocab_line(lemma: str, html: str) -> str:
    """단어장 한 줄 — '단어 — 뜻'(뜻 풍선 글을 한 줄 글로)."""
    plain = QTextDocumentFragment.fromHtml(html or "").toPlainText() if html else ""
    plain = " · ".join(s.strip() for s in plain.splitlines() if s.strip())
    lemma = str(lemma or "")
    if plain.startswith(lemma):
        plain = plain[len(lemma):].lstrip(" ·:—-")
    return f"{lemma} — {plain}" if plain else lemma
