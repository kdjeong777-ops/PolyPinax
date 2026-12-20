# -*- coding: utf-8 -*-
"""본문 위에서 PDF 서식의 글자 칸·고르기 칸을 채우는 입력칸 (편집 꾸밈 SOT §4.6.16, 261211-211).

`MainView` 하나에 하나(`MainView._form_editor()`). 편집 모드에서 칸을 누르면 그 자리에 입력칸을 띄우고, 확정하면
`MainView.formTextRequested(파일, 이름, 새 값, 파일의 값)` 을 낸다 — 보류·덧입히기는 앱(`MainWindow._on_form_text`)이 한다.
"""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PyQt6.QtWidgets import QComboBox, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit

from viewer import form_text
from viewer.i18n import tr

MIN_H = 18                     # 입력칸의 가장 작은 높이(px) — 작은 배율에서도 글이 보이게


class FormEditor(QObject):
    def __init__(self, mv):
        super().__init__(mv)
        self._mv = mv
        self.widget = None             # 떠 있는 입력칸
        self.info = None
        self._at = None                # (연 문서, 쪽) — 바뀌면 확정하고 닫는다
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._follow)

    # ── 누름 ──
    def press(self, pos, pr) -> bool:
        """본문을 눌렀다 — 글자·고르기 칸이면 입력칸을 띄우고 True. 채울 수 없는 칸이면 까닭을 알린다."""
        mv = self._mv
        doc = getattr(mv, "_doc", None)
        if doc is None or mv._is_image or not pr.contains(pos) or not getattr(doc.doc, "is_form_pdf", False):
            return False
        try:
            page, pt = mv._check_pdf_point((pos.x() - pr.left()) / max(1.0, pr.width()), (pos.y() - pr.top()) / max(1.0, pr.height()))
            r = form_text.field_at(page, pt.x, pt.y) if pt is not None else None
        except Exception:
            return False
        if r is None:
            return False
        if not mv._img_edit:
            mv.formNotice.emit(tr("양식 칸은 편집 모드에서 채울 수 있습니다."))
            return False
        why = self.blocked(r)
        if why:
            mv.formNotice.emit(why)
            return True
        self.open(r)
        return True

    def blocked(self, r) -> str:
        doc = self._mv._doc.doc
        from viewer import sign_core
        why = form_text.blocked(doc, r)
        if why == "xfa":
            return tr("XFA 양식이라 여기서 채울 수 없습니다 — Adobe Acrobat 에서 채우세요.")
        if why == "password":
            return tr("비밀번호 칸은 값을 PDF 에 남기지 않는 칸이라 채우지 않습니다.")
        if why == "file":
            return tr("파일을 고르는 칸이라 여기서 채울 수 없습니다 — Adobe Acrobat 에서 고르세요.")
        if why:
            return tr("읽기 전용 칸이라 채울 수 없습니다.")
        if sign_core.doc_is_signed(doc):
            return tr("서명된 PDF 라 양식 칸을 채우지 않습니다 — 서명이 깨집니다.")
        return ""

    # ── 띄우기 ──
    def open(self, r: dict) -> None:
        self.commit()
        mv = self._mv
        vp = mv.view.viewport()
        if r["kind"] == "combo":
            w = QComboBox(vp)
            for ex, show in r["options"]:
                w.addItem(show, ex)
            w.setEditable(r["editable"])
            i = next((k for k, o in enumerate(r["options"]) if o[0] == r["value"]), -1)
            w.setCurrentIndex(i)
            if i < 0 and r["editable"]:
                w.setEditText(r["value"])
            if not r["editable"]:
                w.activated.connect(lambda _i: QTimer.singleShot(0, self.commit))
        elif r["kind"] == "list":
            w = QListWidget(vp)
            w.setSelectionMode(QListWidget.SelectionMode.MultiSelection if r["multi"] else QListWidget.SelectionMode.SingleSelection)
            for ex, show in r["options"]:
                it = QListWidgetItem(show)
                it.setData(Qt.ItemDataRole.UserRole, ex)
                w.addItem(it)
                it.setSelected(ex in r["value"])
        elif r["multiline"]:
            w = QPlainTextEdit(vp)
            w.setPlainText(r["value"])
            w.setTabChangesFocus(False)
        else:
            w = QLineEdit(vp)
            if r["maxlen"]:
                w.setMaxLength(r["maxlen"])
            w.setText(r["value"])
            w.selectAll()
        w.setObjectName("formFieldEditor")
        w.setAccessibleName(r["label"] or r["name"])
        self.widget, self.info, self._at = w, r, (mv._doc, int(mv._current_page))
        for x in self._parts():
            x.installEventFilter(self)
        self._place()
        w.show()
        w.raise_()
        w.setFocus()
        self._timer.start()

    def _parts(self) -> list:
        w = self.widget
        out = [w]
        if isinstance(w, QComboBox) and w.lineEdit() is not None:
            out.append(w.lineEdit())
        return out

    def _rect(self):
        import fitz
        mv, pr = self._mv, self._mv._page_view_rect()
        if pr is None:
            return None
        page = mv._doc.doc[int(mv._current_page)]
        q = fitz.Rect(self.info["rect"]) * page.rotation_matrix
        q.normalize()
        b = page.rect
        kx, ky = pr.width() / max(1.0, b.width), pr.height() / max(1.0, b.height)
        h = max(MIN_H, round(q.height * ky))
        return QRect(round(pr.left() + (q.x0 - b.x0) * kx), round(pr.top() + (q.y0 - b.y0) * ky), max(40, round(q.width * kx)), h), ky

    def _place(self) -> None:
        got = self._rect()
        if got is None:
            return
        g, k = got
        if self.widget.geometry() != g:
            self.widget.setGeometry(g)
            f = self.widget.font()
            size = self.info["size"] or (form_text.AUTO_MULTI if self.info["multiline"] or self.info["kind"] == "list" else 0)
            px = round(size * k) if size else round(g.height() * 0.62)
            f.setPixelSize(max(9, min(px, 96)))
            self.widget.setFont(f)

    def _follow(self) -> None:
        """떠 있는 동안 확대·스크롤을 따라가고, 쪽·문서가 바뀌면 확정하고 닫는다."""
        mv = self._mv
        if self.widget is None:
            self._timer.stop()
        elif self._at != (mv._doc, int(mv._current_page)):
            self.commit()
        else:
            self._place()

    # ── 끝내기 ──
    def value(self):
        w, r = self.widget, self.info
        if isinstance(w, QComboBox):
            i = w.currentIndex()
            if r["editable"]:
                i = w.findText(w.currentText())
                return w.itemData(i) if i >= 0 else w.currentText()
            return w.itemData(i) if i >= 0 else r["value"]
        if isinstance(w, QListWidget):
            return [w.item(i).data(Qt.ItemDataRole.UserRole) for i in range(w.count()) if w.item(i).isSelected()]
        if isinstance(w, QPlainTextEdit):
            t = w.toPlainText()
            return t[:r["maxlen"]] if r["maxlen"] else t
        return w.text()

    def commit(self) -> None:
        self._end(True)

    def _end(self, keep: bool) -> None:
        w, r, at = self.widget, self.info, self._at
        if w is None:
            return
        v = self.value() if keep else None
        for x in self._parts():
            x.removeEventFilter(self)
        self.widget = self.info = self._at = None       # 먼저 비운다 — 아래 다시 그리기가 이 함수를 또 부른다
        self._timer.stop()
        had = w.hasFocus() or any(c.hasFocus() for c in w.findChildren(QLineEdit))
        w.hide()
        w.deleteLater()
        if had:
            self._mv.view.setFocus()
        if keep and v != r["value"]:
            self._mv.formTextRequested.emit(str(at[0].path), r["name"], v, r["value"])

    def step(self, d: int) -> None:
        """Tab·Shift+Tab — 이 칸을 확정하고 같은 쪽의 다음(앞) 채울 수 있는 칸으로. 끝이면 처음으로."""
        name, rect = self.info["name"], self.info["rect"]
        self.commit()
        mv = self._mv
        try:
            rows = form_text.fields_on(mv._doc.doc[int(mv._current_page)])
        except Exception:
            return
        rows = [r for r in rows if (r["name"], r["rect"]) == (name, rect) or not form_text.blocked(mv._doc.doc, r)]
        i = next((k for k, r in enumerate(rows) if (r["name"], r["rect"]) == (name, rect)), -1)
        if rows:
            self.open(rows[(i + d) % len(rows)])

    def eventFilter(self, obj, ev) -> bool:
        if self.widget is None:
            return False
        t = ev.type()
        if t == QEvent.Type.ShortcutOverride and ev.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            ev.accept()                                # 전체 단축키(Esc = 도구 끄기 등)보다 먼저
            return True
        if t == QEvent.Type.KeyPress:
            k = ev.key()
            if k == Qt.Key.Key_Escape:
                self._end(False)
                return True
            if k in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.step(-1 if k == Qt.Key.Key_Backtab or ev.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not isinstance(self.widget, QPlainTextEdit):
                self.commit()
                return True
        elif t == QEvent.Type.FocusOut and ev.reason() not in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
            w = self.widget                            # 콤보 ↔ 그 안의 글 칸으로 옮겨 가는 것은 끝이 아니다
            QTimer.singleShot(0, lambda: self.widget is w and not any(x.hasFocus() for x in self._parts()) and self.commit())
        return False
