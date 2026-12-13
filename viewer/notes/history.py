# -*- coding: utf-8 -*-
"""노트 이력 — 하단 목록·판 보기·되돌리기·그 판 복사 (노트 SOT §10, 261211-57 P4).

목록은 접어 둔 채로 시작하고 펼칠 때·저장 뒤(펼쳐 있을 때만) 배경 줄에서 다시 읽는다. 판을 누르면 편집기에 그 판을
읽기 전용으로 보인다(저장 멈춤) — [이 판으로 되돌리기]·[그 판 복사]·[돌아가기]. 노트 이력은 열람 이력과 섞지 않는다(N5).
"""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QToolButton, QListWidget, QListWidgetItem,
                             QLabel, QPushButton)

from viewer.i18n import tr, trn, tr_noop

KIND_TEXT = {"clear": tr_noop("지우기 전"), "restore": tr_noop("되돌리기 전"), "import": tr_noop("넣기 전"),
             "conflict": tr_noop("충돌 사본")}
LIST_ROWS = 6                         # 펼친 목록 높이(줄) — 그 밖은 목록 안에서 굴림


def row_text(r: dict) -> str:
    """`날짜 · 저장 n번 · 글자 +n/−n · (까닭)`(§10)."""
    s = "%s · %s · %s" % (r["day"], trn("저장 {n}번", int(r.get("saves") or 0)).format(n=int(r.get("saves") or 0)),
                          tr("글자 +{a}/−{b}").format(a=int(r.get("plus") or 0), b=int(r.get("minus") or 0)))
    k = KIND_TEXT.get(r.get("kind") or "")
    return s + (" (%s)" % tr(k) if k else "")


class HistoryBar(QWidget):
    """노트창 맨 아래 — [이력 ▸] 단추, 펼치면 목록. 판을 보는 동안은 위에 판 보기 줄."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("note_history")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.view_bar = QWidget(self)
        vb = QHBoxLayout(self.view_bar)
        vb.setContentsMargins(0, 0, 0, 0)
        self.lbl_view = QLabel(self.view_bar)
        self.lbl_view.setObjectName("note_history_view")
        self.btn_restore = QPushButton(tr("이 판으로 되돌리기"), self.view_bar)
        self.btn_copy = QPushButton(tr("그 판 복사"), self.view_bar)
        self.btn_back = QPushButton(tr("돌아가기"), self.view_bar)
        for b in (self.btn_restore, self.btn_copy, self.btn_back):
            b.setAutoDefault(False)
        vb.addWidget(self.lbl_view, 1)
        vb.addWidget(self.btn_restore)
        vb.addWidget(self.btn_copy)
        vb.addWidget(self.btn_back)
        self.view_bar.hide()
        lay.addWidget(self.view_bar)
        self.btn_toggle = QToolButton(self)
        self.btn_toggle.setObjectName("note_history_toggle")
        self.btn_toggle.setCheckable(True)
        self.btn_toggle.setAutoRaise(True)
        self.btn_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.btn_toggle.setToolTip(tr("날짜별로 남긴 판 — 눌러 보고 되돌리기"))
        self.btn_toggle.toggled.connect(self._toggled)
        lay.addWidget(self.btn_toggle)
        self.list = QListWidget(self)
        self.list.setObjectName("note_history_list")
        self.list.setMaximumHeight(self.list.sizeHintForRow(0) * LIST_ROWS + 8 if self.list.count() else 22 * LIST_ROWS)
        self.list.hide()
        lay.addWidget(self.list)
        self.set_rows(None)

    def detach_toggle(self, gate=None) -> QToolButton:
        """261211-84·-88(노트 SOT §10·§12): [이력 (n)] 단추를 창 맨 아래 줄로 옮긴다(PolyNote·본 창) — 이 칸의 레이아웃에서 빼서 돌려준다.
        보임은 이 칸을 따른다(`setVisible` — 노트 없음·전체 화면이면 함께 숨음). `gate()` 가 False 면 숨김(본 창: 노트 탭이 보일 때만)."""
        self.layout().removeWidget(self.btn_toggle)
        self._detached = True
        self._gate = gate
        self.sync_toggle()
        return self.btn_toggle

    def sync_toggle(self) -> None:
        if getattr(self, "_detached", False):
            g = getattr(self, "_gate", None)
            self.btn_toggle.setVisible(not self.isHidden() and (g is None or bool(g())))

    def setVisible(self, on: bool) -> None:
        super().setVisible(on)
        self.sync_toggle()

    def _toggled(self, on: bool) -> None:
        self.btn_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.list.setVisible(on)

    def expanded(self) -> bool:
        return self.btn_toggle.isChecked()

    def set_rows(self, rows) -> None:
        """rows = None(아직 모름) | [] | [{…}] — 단추 글에 개수."""
        self.list.clear()
        n = len(rows or [])
        self.btn_toggle.setText(tr("이력") + (" (%d)" % n if rows is not None else ""))
        for r in rows or []:
            it = QListWidgetItem(row_text(r))
            it.setData(Qt.ItemDataRole.UserRole, r["rev_id"])
            it.setToolTip(time.strftime("%Y-%m-%d %H:%M", time.localtime(float(r.get("at") or 0))))
            self.list.addItem(it)
        if rows is not None and not rows:
            it = QListWidgetItem(tr("남은 판이 없습니다 — 날마다 첫 저장 때·지우기·넣기 전에 남깁니다."))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)

    def show_view(self, text: str | None, can_restore: bool = True) -> None:
        self.view_bar.setVisible(bool(text))
        self.lbl_view.setText(text or "")
        self.btn_restore.setEnabled(can_restore)


class History:
    """NotesController 에 붙는 이력 일꾼."""

    def __init__(self, ctl):
        self.ctl = ctl
        self.viewing = None                # 보고 있는 판 rev_id (그동안 저장 멈춤)
        self._view_html = ""
        bar = ctl.pane.history
        bar.btn_toggle.toggled.connect(lambda on: on and self.refresh())
        bar.list.itemClicked.connect(self._clicked)
        bar.btn_back.clicked.connect(self.back)
        bar.btn_restore.clicked.connect(self.restore)
        bar.btn_copy.clicked.connect(self.copy)

    @property
    def bar(self):
        return self.ctl.pane.history

    def reset(self) -> None:
        """문서가 바뀌거나 다시 읽을 때 — 판 보기를 끝내고 목록은 펼쳐 있으면 다시."""
        self.viewing = None
        self._view_html = ""
        self.bar.show_view(None)
        self.bar.set_rows(None)
        if self.bar.expanded():
            self.refresh()

    def refresh(self) -> None:
        path, gen = self.ctl._path, self.ctl._gen
        if not path or self.ctl.queue is None:
            return

        def job():
            st = self.ctl._store()
            d = st.find_doc(path)
            n = st.note_for_doc(d["doc_id"]) if d else None
            return st.revision_list(n["note_id"]) if n else []

        def done(rows, p=path, g=gen):
            if self.ctl.pane is None or p != self.ctl._path or g != self.ctl._gen:
                return
            if isinstance(rows, Exception):
                self.ctl._log("history", rows)
                return
            self.bar.set_rows(rows)
        self.ctl.queue.submit(job, done)

    def _clicked(self, it) -> None:
        rid = it.data(Qt.ItemDataRole.UserRole)
        if rid:
            self.view(rid, it.text())

    def view(self, rev_id: str, label: str = "") -> None:
        """그 판을 읽기 전용으로 — 지금 판은 먼저 저장해 둔다(돌아가면 DB 에서 다시 읽는다)."""
        ctl = self.ctl
        if ctl.pane is None or not ctl._path:
            return
        if self.viewing is None:
            ctl.save_now()
        path, gen = ctl._path, ctl._gen
        max_w = ctl.pane.editor.media_max_w()

        def job():
            st = ctl._store()
            from viewer.notes import media
            html = st.revision_body(rev_id)
            return {"html": html, "media": media.load_media(st.media_dir(), media.shas_in(html), max_w=max_w)}

        def done(r, p=path, g=gen):
            if ctl.pane is None or p != ctl._path or g != ctl._gen or isinstance(r, Exception):
                return
            self.viewing = rev_id
            self._view_html = r["html"]
            ed = ctl.pane.editor
            ctl._timer.stop()
            ed.setReadOnly(True)
            ed.set_media(r["media"])
            ed.load_html(r["html"])
            for k, b in ctl.pane.buttons.items():          # 보는 동안 고치는 단추는 잠근다(내보내기는 지금 판)
                b.setEnabled(k == "export")
            for w in (ctl.pane.apa, ctl.pane.tags, ctl.pane.projects):
                w.set_readonly(True)
            self.bar.show_view(tr("판 보기 — {what}").format(what=label), can_restore=not ctl._readonly)
        ctl.queue.submit(job, done)

    def back(self) -> None:
        if self.viewing is None:
            return
        self.viewing = None
        self.bar.show_view(None)
        self.ctl._load(self.ctl._path)

    def restore(self) -> None:
        ctl = self.ctl
        rid = self.viewing
        if rid is None or ctl._readonly or not ctl._path:
            return
        path, base = ctl._path, ctl._rev

        def job():
            st = ctl._store()
            return st.restore_revision(st.ensure_doc(path), rid, base)

        def done(r, p=path):
            if ctl.pane is None or p != ctl._path:
                return
            if isinstance(r, Exception):
                ctl._log("restore", r)
                ctl.pane.notice(tr("되돌리지 못했습니다(까닭은 error.log)."), keep=True)
                return
            self.viewing = None
            self.bar.show_view(None)
            ctl._load(path)
            ctl.pane.notice(tr("그 판으로 되돌렸습니다 — 되돌리기 전 판은 이력에 남겼습니다."))
        ctl.queue.submit(job, done)

    def copy(self) -> None:
        if self.viewing is None:
            return
        from viewer.notes.export import clipboard_put
        from viewer.notes.store import html_text
        clipboard_put(self._view_html, html_text(self._view_html))
