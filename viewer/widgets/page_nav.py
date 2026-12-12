# -*- coding: utf-8 -*-
"""쪽 이동 묶음 하나 — `‹ [칸] / 전체 ›` (261105-27, 사용자 지시 '모두 화면 아래 중앙에 페이지 이동이 있도록 … 전체 통일').

규칙 원본은 화면 디자인 SOT §2.20 '쪽 이동은 화면 아래 가운데'. 본문(창 아래 상태 막대, `page_nav_bar.PageNavHost`)과
모든 미리보기 창(인쇄·병합·다단·크롭·가림·발표 보기 크롭 설정·목차 검토)이 이 위젯 하나를 쓴다 — 모양·치수·동작이 같다.

- `‹` `›`(파란 꺾쇠 그림, 261128-10) 는 폭 `BTN_W`, 칸은 폭 `SPIN_W`(올림·내림 단추 없음, 가운데 글), 모두 높이 `NAV_H`.
- 칸에 쓰고 Enter(또는 칸을 떠나면) → `pageRequested(1부터)`. 단추 → `stepRequested(±1)`. 위젯은 쪽을 스스로 바꾸지 않는다 — 쓰는 쪽이 `set_state` 로 알려 준다.
- `prefix`(예: 인쇄 다단 '시트 ')는 칸 앞에 작은 글로. `editable=False` 면 칸 대신 글(`set_text`) — 이동 단위가 쪽 하나가 아닌 곳(발표 보기 크롭 설정의 펼침).
- `centered_row(nav, right=…)` 는 양쪽에 **같은 폭 칸**을 두어 옆에 다른 단추가 있어도 묶음이 정확히 가운데에 서게 한다.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSpinBox, QWidget

NAV_H = 26          # = MainView.TOOLBAR_H (디자인 SOT §2.10)
BTN_W = 24
SPIN_W = 46
TOTAL_W = "/ 8888"   # '/ 전체' 칸 최소 폭을 재는 글 — 9,999쪽까지 묶음 폭이 같다(261105-29)


class PageNav(QWidget):
    stepRequested = pyqtSignal(int)      # -1 / +1
    pageRequested = pyqtSignal(int)      # 1부터

    def __init__(self, parent=None, *, editable: bool = True, prefix: str = ""):
        super().__init__(parent)
        self.setObjectName("pageNav")
        self._editable = editable
        self._prefix = prefix
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        # 261128-10(디자인 SOT §4.8 ②, 사용자 결정 '안 1 파란 가는 꺾쇠'): 글리프 ❮❯ → 법령 창 ∧∨ 와 같은 파란 꺾쇠 ‹ ›
        self.btn_prev = QPushButton()
        self.btn_next = QPushButton()
        for b in (self.btn_prev, self.btn_next):
            b.setFixedSize(BTN_W, NAV_H)
            b.setAutoDefault(False)                 # 디자인 SOT §2.7 — 대화상자 Enter 로 눌리지 않게
            b.setDefault(False)
            b.setStyleSheet("QPushButton{padding:0;}")
        from viewer.widgets.icons import bind_theme_refresh, themed_icon
        bind_theme_refresh(self.btn_prev, lambda: (self.btn_prev.setIcon(themed_icon("chevron_left", accent=True, dpr=2.0)),
                                                   self.btn_next.setIcon(themed_icon("chevron_right", accent=True, dpr=2.0))))
        self.lbl_prefix = QLabel(prefix)
        self.lbl_prefix.setFixedHeight(NAV_H)
        self.lbl_prefix.setVisible(bool(prefix))
        self.spin = QSpinBox()
        self.spin.setMinimum(1)
        self.spin.setFixedSize(SPIN_W, NAV_H)
        self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin.setKeyboardTracking(False)
        self.spin.setVisible(editable)
        self.lbl_total = QLabel("/ 0")
        self.lbl_total.setFixedHeight(NAV_H)
        # 261105-29: '/ 전체' 칸 폭은 자릿수와 무관(`TOTAL_W` 글 폭 이상) — 파일마다 '/ 6' ↔ '/ 487' 로 묶음 폭이 바뀌어
        #   가운데에 둔 묶음이 흔들렸다. 글은 칸 왼쪽에 붙인다(칸 숫자 바로 뒤에 읽히게).
        self.lbl_total.setMinimumWidth(self.lbl_total.fontMetrics().horizontalAdvance(TOTAL_W) + 2)
        self.lbl_total.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for w in (self.btn_prev, self.lbl_prefix, self.spin, self.lbl_total, self.btn_next):
            lay.addWidget(w)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_prev.clicked.connect(lambda: self.stepRequested.emit(-1))
        self.btn_next.clicked.connect(lambda: self.stepRequested.emit(+1))
        self.spin.editingFinished.connect(self._on_edited)
        self._cur, self._total = 0, 0
        self._start_val = 1
        self._return_to = None                   # 261204-18: begin_edit 로 들어왔으면 Enter·Esc 뒤 커서를 돌려줄 위젯
        self.spin.installEventFilter(self)

    # ── 261204-18(입력 SOT §3.2.5, 사용자 지시): Ctrl+G — 칸에 커서·글 전체 선택, Enter·Esc 뒤 앞 자리로 ──
    def begin_edit(self) -> bool:
        """칸에 커서를 옮기고 글 전체를 고른다. 칸이 없거나 숨었거나 꺼져 있으면 False(아무 일 없음)."""
        sp = self.spin
        if not (self._editable and sp.isVisible() and sp.isEnabled()):
            return False
        from PyQt6.QtWidgets import QApplication
        prev = QApplication.focusWidget()
        self._return_to = prev if (prev is not None and prev is not sp and not sp.isAncestorOf(prev)) else None
        self._start_val = sp.value()             # Esc 면 이 수로(본문은 set_state 없이 칸 값을 바로 놓는다 — _cur 를 믿지 않는다)
        sp.setFocus(Qt.FocusReason.ShortcutFocusReason)
        sp.selectAll()
        return True

    def _give_back(self) -> None:
        """begin_edit 앞 자리로 커서를 돌려준다 — 칸을 떠나며 다시 나는 editingFinished 는 막는다(이미 처리)."""
        w, self._return_to = self._return_to, None
        if w is None:
            return
        try:
            from PyQt6 import sip
            if sip.isdeleted(w) or not w.isVisible():
                return
        except Exception:
            return
        self.spin.blockSignals(True)
        try:
            w.setFocus(Qt.FocusReason.OtherFocusReason)
        finally:
            self.spin.blockSignals(False)

    def eventFilter(self, obj, ev):
        if obj is self.spin and self._return_to is not None:
            from PyQt6.QtCore import QEvent, QTimer
            t = ev.type()
            if t == QEvent.Type.ShortcutOverride and ev.key() == Qt.Key.Key_Escape:
                ev.accept()                      # 창의 Esc 단축키보다 칸이 먼저
                return True
            if t == QEvent.Type.KeyPress:
                if ev.key() == Qt.Key.Key_Escape:
                    self.spin.blockSignals(True)
                    self.spin.setValue(self._start_val)         # 고친 수 버림 — 지금 쪽 그대로
                    self.spin.blockSignals(False)
                    self._give_back()
                    return True
                if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    QTimer.singleShot(0, self._give_back)     # 칸이 Enter 를 먼저(editingFinished → 그 쪽)
                    return False
            elif t == QEvent.Type.FocusOut and not self.spin.hasFocus():
                self._return_to = None           # 마우스로 다른 곳을 눌러 떠남 — 돌려주지 않는다
        return super().eventFilter(obj, ev)

    def _on_edited(self):
        v = int(self.spin.value())
        if self._total and v != self._cur:
            self.pageRequested.emit(v)

    def set_prefix(self, prefix: str) -> None:
        self._prefix = prefix
        self.lbl_prefix.setText(prefix)
        self.lbl_prefix.setVisible(bool(prefix))

    def set_state(self, cur: int, total: int, can_prev=None, can_next=None) -> None:
        """지금 쪽(1부터)·전체 — 단추는 끝에서 꺼진다(넘어가는 길이 따로 있으면 can_prev/can_next 로)."""
        total = max(0, int(total))
        cur = max(1, min(max(1, total), int(cur))) if total else 0
        self._cur, self._total = cur, total
        self.spin.blockSignals(True)
        self.spin.setMaximum(max(1, total))
        self.spin.setValue(max(1, cur))
        self.spin.blockSignals(False)
        self.spin.setEnabled(total > 0)
        self.lbl_total.setText(f"/ {total}")
        self.btn_prev.setEnabled(bool(total) and (cur > 1 if can_prev is None else bool(can_prev)))
        self.btn_next.setEnabled(bool(total) and (cur < total if can_next is None else bool(can_next)))

    def set_text(self, text: str, can_prev: bool, can_next: bool) -> None:
        """editable=False — 칸 대신 글(예: '3·4쪽')."""
        self.lbl_total.setText(text)
        self.btn_prev.setEnabled(bool(can_prev))
        self.btn_next.setEnabled(bool(can_next))

    def text(self) -> str:
        """보이는 글 한 줄(검사·접근성용) — '시트 2 / 8', '3 / 6', '' (빈 대상)."""
        if not self._editable:
            return self.lbl_total.text()
        if not self._total:
            return ""
        return f"{self._prefix}{self._cur} / {self._total}"


def centered_row(nav: QWidget, left: QWidget | None = None, right: QWidget | None = None) -> QHBoxLayout:
    """[왼쪽 칸][nav][오른쪽 칸] — 두 칸은 늘림 비율·최소 폭이 같아 nav 가 줄 가운데에 선다(옆 단추가 있어도)."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    boxes = []
    for w, align in ((left, Qt.AlignmentFlag.AlignLeft), (right, Qt.AlignmentFlag.AlignRight)):
        box = QWidget()
        bl = QHBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        if w is not None:
            bl.addWidget(w, 0, align | Qt.AlignmentFlag.AlignVCenter)
        box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        boxes.append((box, w))
    side = max([w.sizeHint().width() for _b, w in boxes if w is not None] or [0])
    for box, _w in boxes:
        box.setMinimumWidth(side)
    row.addWidget(boxes[0][0], 1)
    row.addWidget(nav, 0, Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(boxes[1][0], 1)
    return row


def arrow_keys(window: QWidget, step) -> list:
    """창에서 ← = 이전, → = 다음(`step(-1)`·`step(+1)`) — 261106-13 사용자 지시 '크롭에서 좌우 키보드 키로 이전/이후로 이동'.
    창 단축키라 단추·체크 상자·그림 칸에 포커스가 있어도 넘긴다. 다만 **글자 칸(숫자 칸·쪽 번호 칸)을 고치는 중**이면 그 칸이
    ←/→ 를 먼저 가져가(칸 안 커서 이동) 넘기지 않는다 — Qt 의 ShortcutOverride 순서 그대로. 만든 단축키 목록을 돌려준다."""
    from PyQt6.QtGui import QKeySequence, QShortcut
    out = []
    for key, d in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, +1)):
        sc = QShortcut(QKeySequence(key), window)
        sc.setContext(Qt.ShortcutContext.WindowShortcut)
        sc.activated.connect(lambda d=d: step(d))
        out.append(sc)
    return out
