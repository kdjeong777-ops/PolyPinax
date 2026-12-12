# -*- coding: utf-8 -*-
"""노트창 — 우측 탭 줄 맨 왼쪽 '노트' 탭(노트 SOT §5, 261211-57 P1).

- 켰을 때만 만든다(`NotesController.attach` — 탭을 0번에 넣음), 끄면 저장하고 탭을 뺀다(노트는 DB 에 남음).
- 활성 창의 PDF 를 따른다(2단·사진 모드는 열람 이력과 같은 판정 `_rh_pane_pdf`). 노트 탭이 보일 때만 읽는다.
- DB 일은 모두 `NotesQueue`(배경 줄) — 메인은 HTML 문자열만 넘긴다(§13). 늦게 온 결과는 세대 번호로 버린다.
- 저장: 고칠 때마다 `NOTE_SAVE_MS` 지연 + 문서를 바꾸거나 탭을 끄거나 앱을 끝낼 때 바로(§6.3). 빈 새 노트는 만들지 않는다.
"""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QDate
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QToolButton, QMenu, QWidgetAction,
                             QCalendarWidget, QMessageBox, QSizePolicy)

from viewer.i18n import tr, trn
from viewer.notes import const
from viewer.notes.editor import NoteEditor, HILITE


def date_line(note) -> str:
    """노트 머리 날짜 한 줄(§3.3) — 노트가 없으면 빈 글자."""
    if not note:
        return ""
    f = lambda t: time.strftime("%Y-%m-%d", time.localtime(float(t or 0)))
    n = int(note.get("edit_days") or 0)
    return trn("처음 작성 {first} · 마지막 수정 {last} · 수정한 날 {n}일", n).format(
        first=f(note.get("created_at")), last=f(note.get("updated_at")), n=n)


class NotePane(QWidget):
    """노트창 위젯 — 머리(파일 이름·날짜)·도구 줄·편집기·알림 한 줄."""

    def __init__(self, parent=None, tag_store_fn=None):
        super().__init__(parent)
        self.setObjectName("note_pane")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        self.lbl_name = QLabel("")
        self.lbl_name.setObjectName("note_name")
        f = self.lbl_name.font(); f.setBold(True); self.lbl_name.setFont(f)
        self.lbl_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_dates = QLabel("")
        self.lbl_dates.setObjectName("note_dates")
        self.lbl_dates.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.lbl_name)
        lay.addWidget(self.lbl_dates)
        self.lbl_sync = QLabel("")                         # 동기화 상태 한 줄 — 켰을 때만 보임(§14.4 의 5, P6)
        self.lbl_sync.setObjectName("note_sync")
        self.lbl_sync.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_sync.setVisible(False)
        lay.addWidget(self.lbl_sync)
        from viewer.notes.head import ApaBox, TagRow, ProjectRow     # 머리 ②③④(§5.2, P2)
        self.apa = ApaBox(self)
        self.tags = TagRow(tag_store_fn or (lambda: None), self)
        self.projects = ProjectRow(self)
        lay.addWidget(self.apa)
        lay.addWidget(self.tags)
        lay.addWidget(self.projects)
        self.lbl_notice = QLabel("")
        self.lbl_notice.setObjectName("note_notice")
        self.lbl_notice.setWordWrap(True)
        self.lbl_notice.hide()
        lay.addWidget(self.lbl_notice)
        bar = QHBoxLayout()
        bar.setSpacing(2)
        self.editor = NoteEditor(self)
        from viewer.widgets.icons import themed_icon
        self.buttons = {}

        def btn(key, text, tip, fn, icon=None):
            b = QToolButton(self)
            b.setObjectName("note_btn_" + key)
            if icon:
                b.setIcon(themed_icon(icon, dpr=2.0))
            else:
                b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            if fn is not None:
                b.clicked.connect(fn)
            bar.addWidget(b)
            self.buttons[key] = b
            return b

        ed = self.editor
        btn("h1", tr("제목1"), tr("제목 1 (Ctrl+1)"), lambda: ed.set_heading(1))
        btn("h2", tr("제목2"), tr("제목 2 (Ctrl+2)"), lambda: ed.set_heading(2))
        btn("body", tr("본문"), tr("본문 (Ctrl+0)"), lambda: ed.set_heading(0))
        btn("todo", "", tr("할 일 — 체크 목록 (Ctrl+Shift+C)"), ed.toggle_todo, "check_box")
        b_date = btn("date", "", tr("날짜 넣기"), None, "calendar")
        b_date.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        m = QMenu(b_date)
        cal = QCalendarWidget(m)
        cal.setObjectName("note_calendar")
        cal.clicked.connect(lambda d: (ed.insert_date(d), m.close()))
        wa = QWidgetAction(m); wa.setDefaultWidget(cal); m.addAction(wa)
        m.aboutToShow.connect(lambda: cal.setSelectedDate(QDate.currentDate()))
        b_date.setMenu(m)
        self.calendar = cal
        b_hl = btn("hilite", "", tr("바탕색"), None, "brush")
        b_hl.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        hm = QMenu(b_hl)
        from PyQt6.QtGui import QPixmap, QColor, QIcon
        for col in HILITE:
            pm = QPixmap(14, 14); pm.fill(QColor(col))
            hm.addAction(QIcon(pm), col, lambda c=col: ed.set_highlight(c))
        hm.addSeparator()
        hm.addAction(tr("바탕색 지우기"), lambda: ed.set_highlight(None))
        b_hl.setMenu(hm)
        btn("capture", "", tr("캡처해 넣기 — 화면 영역을 골라 그림으로"), None, "crop")
        btn("ai", "", tr("AI 요약 넣기 — 요약 파일(txt·md·html·docx·pdf)"), None, "file")
        btn("undo", "", tr("실행 취소 (Ctrl+Z)"), ed.undo, "undo")
        btn("redo", "", tr("다시 실행 (Ctrl+Y)"), ed.redo, "redo")
        bar.addStretch(1)
        b_exp = btn("export", "", tr("내보내기 — 전체 복사·Word·HWPX·PDF"), None, "convert")     # §11(P4)
        b_exp.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.export_menu = QMenu(b_exp)
        b_exp.setMenu(self.export_menu)
        btn("clear", "", tr("노트 내용 모두 지우기"), None, "trash")
        self.bar = bar                                     # PolyNote 가 전체 화면 배율 단추를 붙인다(§12.4)
        lay.addLayout(bar)
        lay.addWidget(self.editor, 1)
        self.lbl_empty = QLabel(tr("PDF 를 열면 그 파일의 노트를 씁니다."))
        self.lbl_empty.setObjectName("note_empty")
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        lay.addWidget(self.lbl_empty, 1)
        from viewer.notes.history import HistoryBar                   # §10(P4) — 맨 아래 이력
        self.history = HistoryBar(self)
        lay.addWidget(self.history)
        self._focus = False                              # 전체 화면 — 본문만(§12.4, PolyNote F5)
        self.set_doc(None)

    def set_doc(self, path) -> None:
        has = bool(path)
        self.lbl_name.setText(Path(str(path)).name if has else "")
        self.lbl_name.setToolTip(str(path) if has else "")
        for w in [self.lbl_name, self.editor] + list(self.buttons.values()):
            w.setVisible(has)
        for w in self._head_parts():
            w.setVisible(has and not self._focus)
        self.lbl_empty.setVisible(not has)
        self.tags.set_path(path)
        if not has:
            self.editor.set_media({})                    # 그림 캐시를 놓는다(§13.1)
            self.editor.load_html("")
            self.lbl_dates.setText("")
            self.apa.set_value("")
            self.projects.set_projects([], [])
            self.notice("")

    def _head_parts(self) -> list:
        return [self.lbl_dates, self.apa, self.tags, self.projects, self.history]

    def set_focus_mode(self, on: bool) -> None:
        """전체 화면(§12.4 — PolyNote F5): 날짜·APA·해시태그·프로젝트·동기화 줄·이력을 숨기고 파일 이름·도구 줄·편집기만."""
        self._focus = bool(on)
        has = bool(self.lbl_name.text())
        for w in self._head_parts():
            w.setVisible(has and not self._focus)
        self.lbl_sync.setVisible(bool(self.lbl_sync.text()) and not self._focus)

    def set_readonly(self, ro: bool, reason: str = "") -> None:
        self.editor.setReadOnly(ro)
        for k, b in self.buttons.items():
            b.setEnabled(not ro or k == "export")         # 내보내기는 notes.db 에 쓰지 않는다
        self.apa.set_readonly(ro)
        self.tags.set_readonly(ro)
        self.projects.set_readonly(ro)
        if ro and reason in ("migrate", "newer"):          # 261211-67 K12: 다른 까닭(읽기 실패)의 알림을 덮지 않는다
            self.notice(tr("노트 DB 를 새 판으로 옮기지 못했습니다 — 이 판에서는 읽기만 합니다(까닭은 error.log).")
                        if reason == "migrate" else tr("새 판에서 만든 노트입니다 — 이 판에서는 읽기만 합니다."))

    def set_sync_status(self, text: str) -> None:
        self.lbl_sync.setText(text)
        self.lbl_sync.setVisible(bool(text) and not self._focus)

    def notice(self, text: str) -> None:
        self.lbl_notice.setText(text)
        self.lbl_notice.setVisible(bool(text))


_HOUSEKEPT = [False]                        # 프로세스마다 한 번(§3.4 '앱 시작 뒤 한 번')


class NotesController:
    """MainWindow 와 노트창 사이 — 앱은 `attach`·`detach`·`doc_changed`·`relocated`·`shutdown` 만 부른다."""

    def __init__(self, win):
        self.win = win
        self.pane = None
        self.queue = None
        self._st = None                    # 배경 줄 안에서만 쓰는 NotesStore
        self._gen = 0
        self._path = None                  # 노트창이 보이는 PDF
        self._loaded_for = None
        self._doc_id = None
        self._rev = 0
        self._dirty = False
        self._readonly = False
        self._csl = None                   # 이 노트의 서지(CSL dict) — 저장 전이면 메모리에만(§7.1)
        self._apa_user = ""                # 사용자가 고친 APA(빈 글 = 고친 것 없음)
        self._force = False
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.setInterval(const.NOTE_SAVE_MS)
        self._timer.timeout.connect(self.save_now)

    # ── 붙이기·떼기 ──
    def attach(self) -> None:
        if self.pane is not None:
            return
        from viewer.notes.store import NotesQueue
        if self.queue is None:                            # 261211-67 K8: 끄고 켤 때마다 새 줄(스레드)이 샜다 — 줄은 하나를 다시 쓴다
            self.queue = NotesQueue()
        if not _HOUSEKEPT[0]:                             # 지운 노트·안 쓰는 그림 정리 — 배경 줄 맨 앞에서 한 번(§3.4, K9·K10)
            _HOUSEKEPT[0] = True
            self.queue.submit(self._housekeep, lambda r: isinstance(r, Exception) and self._log("housekeep", r))
        self.pane = NotePane(tag_store_fn=lambda: getattr(getattr(self.win, "bookmark_tree", None), "_tags", None))
        tabs = self.win.search_tabs
        cur = tabs.currentWidget()
        tabs.insertTab(0, self.pane, tr("노트"))
        from viewer.widgets.icons import themed_icon, bind_theme_refresh
        pane = self.pane
        bind_theme_refresh(pane, lambda: tabs.indexOf(pane) >= 0
                           and tabs.setTabIcon(tabs.indexOf(pane), themed_icon("note", dpr=2.0)))
        if cur is not None:
            tabs.setCurrentWidget(cur)        # 시작 탭은 그대로(§1.3)
        self.pane.editor.changed.connect(self._on_edit)
        self.pane.editor.focused.connect(self.recheck_rev)
        self.pane.buttons["clear"].clicked.connect(self.clear_all)
        from viewer.notes.insert import Inserter                    # 넣기(§9, P3)
        self.ins = Inserter(self)
        self.pane.editor.drop_handler = self.ins.handle
        self.pane.editor.link_clicked.connect(self.ins.follow)
        self.pane.buttons["capture"].clicked.connect(self.ins.capture)
        self.pane.buttons["ai"].clicked.connect(self.ins.pick_summary)
        from viewer.notes.history import History                     # 이력(§10, P4)
        from viewer.notes.export import Exporter, PRIVACY_LINE       # 내보내기(§11, P4)
        self.hist = History(self)
        self.exp = Exporter(self)
        m = self.pane.export_menu
        m.addAction(tr("전체 복사 (APA·본문·원본 링크)"), self.exp.copy_all)
        m.addSeparator()
        m.addAction(tr("Word (.docx) 로 저장"), lambda: self.exp.export("docx"))
        m.addAction(tr("한글 (.hwpx) 로 저장"), lambda: self.exp.export("hwpx"))
        m.addAction(tr("PDF 로 저장"), lambda: self.exp.export("pdf"))
        m.addSeparator()
        m.addAction(tr(PRIVACY_LINE)).setEnabled(False)
        self.pane.apa.edited.connect(self._on_apa_edit)
        self.pane.apa.refill.connect(self.refill_apa)
        self.pane.tags.changed.connect(self._on_tags)
        self.pane.projects.picked.connect(self.pick_projects)
        self.pane.projects.created.connect(self.new_project)
        self.pane.projects.removed.connect(self.delete_project)
        tabs.currentChanged.connect(self._on_tab)
        self.sync = None
        self.sync_prefs()
        self.doc_changed()

    def sync_prefs(self) -> None:
        """`notes.sync`(§14.1, P6) — 켜면 차례 일꾼을 붙이고, 끄면 멈춘다(끄면 동기화 모듈을 들여오지 않는다 — 네트워크 없음)."""
        on = bool(dict((getattr(self.win, "_prefs", {}) or {}).get("notes") or {}).get("sync", False))
        if on and self.sync is None and self.pane is not None:
            from viewer.notes.sync_sched import SyncScheduler
            self.sync = SyncScheduler(self)
        elif not on and self.sync is not None:
            self.sync.stop()
            self.sync = None
            if self.pane is not None:
                self.pane.set_sync_status("")

    def detach(self) -> None:
        if self.pane is None:
            return
        if getattr(self, "sync", None) is not None:
            self.sync.stop()
            self.sync = None
        self.save_now()
        tabs = self.win.search_tabs
        try:
            tabs.currentChanged.disconnect(self._on_tab)
        except Exception:
            pass
        i = tabs.indexOf(self.pane)
        if i >= 0:
            if tabs.currentIndex() == i:
                tabs.setCurrentWidget(self.win.text_panel)
            tabs.removeTab(i)
        self._close_store()
        self.pane.deleteLater()
        self.pane = None
        self._loaded_for = None

    def shutdown(self) -> None:
        if getattr(self, "sync", None) is not None:
            self.sync.stop()
        self.save_now()
        self._close_store()
        if self.queue is not None:
            self.queue.flush(const.NOTE_EXIT_FLUSH_S)

    def _housekeep(self):
        """배경 줄 — notes.db 가 이미 있을 때만(켜기만 해서는 DB 를 만들지 않는다, §5.1)."""
        from viewer.notes.store import db_path
        if self._st is None and not db_path().exists():
            return None
        return self._store().housekeep()

    def _close_store(self) -> None:
        if self.queue is None:
            return

        def job():
            if self._st is not None:
                self._st.close()
                self._st = None
        self.queue.submit(job)

    def _store(self):
        """배경 줄 안에서만 — 프로세스마다 연결 하나(§13.1)."""
        if self._st is None:
            from viewer.notes.store import NotesStore
            self._st = NotesStore()
        return self._st

    # ── 문서 따라가기 ──
    def visible(self) -> bool:
        return self.pane is not None and self.win.search_tabs.currentWidget() is self.pane

    def current_pdf(self):
        try:
            return self.win._rh_pane_pdf(getattr(self.win, "_active_pane", 0))
        except Exception:
            return None

    def _on_tab(self, _i) -> None:
        if self.visible():
            self.doc_changed()
        else:
            self.save_now()

    def doc_changed(self) -> None:
        """활성 창의 문서가 바뀌었을 수 있다 — 쓰던 노트를 먼저 저장하고, 노트창이 보이면 새 문서의 노트를 읽는다."""
        if self.pane is None:
            return
        path = self.current_pdf()
        if path != self._path:
            self.save_now()
            self._path = path
            self._loaded_for = None
            self.pane.set_doc(path)
        if path and self.visible() and self._loaded_for != path:
            self._load(path)

    def relocated(self, pairs) -> None:
        """앱 안 이동 뒤 — 같은 노트를 새 경로로 다시 잇는다(DB 는 carry_records 가 이미 옮김)."""
        if self.pane is None:
            return
        m = {str(a): str(b) for a, b in (pairs or [])}
        if self._path in m:
            self._path = m[self._path]
            self._loaded_for = self._path
            self.pane.set_doc(self._path)
            self._reload_header()

    def _load(self, path) -> None:
        self._gen += 1
        gen = self._gen
        self._loaded_for = path
        self.pane.editor.setReadOnly(True)              # 읽는 동안 쓰지 않게

        online = self._online()
        max_w = self.pane.editor.media_max_w()

        def job():
            st = self._store()
            d = st.find_doc(path)
            n = st.note_for_doc(d["doc_id"]) if d else None
            out = {"doc": d, "note": n, "ro": st.readonly, "why": st.reason,
                   "projects": st.list_projects(), "picked": st.note_projects((n or {}).get("note_id"))}
            from viewer.notes import cite
            csl = cite.loads((n or {}).get("apa_csl") or "")
            if not csl and not ((n or {}).get("apa_text") or "").strip():
                csl = cite.build_csl(path, online)    # §7.1 — 서지가 없을 때만 채운다(배경), 저장은 무엇이든 쓸 때 함께
            out["csl"] = csl
            from viewer.notes import media
            out["media"] = media.load_media(st.media_dir(), media.shas_in((n or {}).get("body_html") or ""),
                                            max_w=max_w)                      # §13.1 화면 폭으로 줄여 상한 안에서 미리
            return out

        self.queue.submit(job, lambda r, g=gen, p=path: self._loaded(r, g, p))

    def _loaded(self, r, gen, path) -> None:
        if gen != self._gen or self.pane is None or path != self._path:
            return
        if isinstance(r, Exception):
            self._readonly = True
            self.pane.set_readonly(True, "error")
            self.pane.notice(tr("노트를 읽지 못했습니다(까닭은 error.log)."))
            self._log("load", r)
            return
        n = r.get("note")
        self._doc_id = (r.get("doc") or {}).get("doc_id")
        self._rev = int((n or {}).get("rev") or 0)
        self._dirty = False
        self.pane.editor.set_media(r.get("media") or {})
        self.pane.editor.load_html((n or {}).get("body_html") or "")
        self.pane.lbl_dates.setText(date_line(n))
        self._csl = r.get("csl") or {}
        self._apa_user = ((n or {}).get("apa_text") or "").strip()
        self._show_apa()
        self.pane.projects.set_projects(r.get("projects"), r.get("picked"))
        self.pane.tags.refresh()
        self._readonly = bool(r.get("ro"))
        self.pane.notice("")
        self.pane.set_readonly(self._readonly, r.get("why") or "")
        self.hist.reset()

    def recheck_rev(self) -> None:
        """편집기가 포커스를 받을 때 — 다른 편집기(노트창·PolyNote)가 그사이 저장해 `rev` 가 바뀌었고 이쪽에 고친 것이 없으면
        새로 읽는다(§6.3, 261211-67 K10). 고친 것이 있으면 읽지 않는다(저장 때 rev 확인이 충돌 판을 이력에 남긴다)."""
        if self.pane is None or self.queue is None or not self._path or self._loaded_for != self._path:
            return
        if self._dirty or (getattr(self, "hist", None) is not None and self.hist.viewing is not None):
            return
        path, gen = self._path, self._gen

        def job():
            from viewer.notes.store import norm
            st = self._store()
            d = st.doc_by_key(norm(path))
            n = st.note_for_doc(d["doc_id"]) if d else None
            return int((n or {}).get("rev") or 0)

        def done(rev, p=path, g=gen):
            if isinstance(rev, Exception) or self.pane is None or p != self._path or g != self._gen or self._dirty:
                return
            if rev != self._rev and not self._timer.isActive():
                self._load(p)
        self.queue.submit(job, done)

    def _reload_header(self) -> None:
        path = self._path
        if not path or self.queue is None:
            return

        def job():
            st = self._store()
            d = st.find_doc(path)
            return st.note_for_doc(d["doc_id"]) if d else None
        self.queue.submit(job, lambda n, p=path: (self.pane is not None and p == self._path
                                                   and not isinstance(n, Exception)
                                                   and self.pane.lbl_dates.setText(date_line(n))))

    # ── 저장 ──
    def _on_edit(self) -> None:
        if self._readonly or not self._path:
            return
        self._dirty = True
        self._timer.start()

    def save_now(self, force: bool = False) -> None:
        """`force` — 본문이 비어도 노트를 만든다(APA 를 고치거나 프로젝트를 고를 때 — 그것도 '쓴 것')."""
        self._timer.stop()
        force = force or self._force
        self._force = False
        if not (self._dirty or force) or self.pane is None or not self._path or self._readonly:
            return
        if getattr(self, "hist", None) is not None and self.hist.viewing is not None:   # 옛 판을 보는 동안은 저장하지 않는다(§10)
            return
        ed = self.pane.editor
        if self._rev == 0 and ed.is_blank() and not force:   # 빈 새 노트는 만들지 않는다(§3.3)
            self._dirty = False
            return
        from viewer.notes import cite
        html, text = ed.toHtml(), ed.toPlainText()
        path, base = self._path, self._rev
        apa_text, apa_csl = self._apa_user, (cite.dumps({k: v for k, v in self._csl.items() if not k.startswith("_")})
                                             if self._csl else None)
        self._dirty = False
        self._rev = base + 1                              # 다음 저장의 기준(결과로 다시 맞춘다)

        def job():
            from viewer.notes.store import NotesNewer, save_unsaved
            st = self._store()
            try:
                did = st.ensure_doc(path)
                r = st.save_note(did, html, text, base, apa_text=apa_text, apa_csl=apa_csl)
            except NotesNewer as e:                       # §3.5 — 그 쓰기를 버리지 않고 파일로 남긴다(K12)
                try:
                    e.saved_to = str(save_unsaved(path, html))
                except Exception:
                    e.saved_to = ""
                raise
            r["note"] = st.note_for_doc(did)
            r["doc_id"] = did
            return r

        self.queue.submit(job, lambda r, p=path: self._saved(r, p))

    def _saved(self, r, path) -> None:
        if self.pane is None:
            return
        if isinstance(r, Exception):
            from viewer.notes.store import NotesNewer
            if isinstance(r, NotesNewer):
                if path == self._path:
                    self._readonly = True
                    self.pane.set_readonly(True, str(r))
                saved = getattr(r, "saved_to", "")
                if saved:
                    self.pane.notice(tr("새 판에서 만든 노트입니다 — 이 판에서는 읽기만 합니다. 쓰던 글은 {path} 에 남겼습니다.")
                                     .format(path=saved))
                return
            self._log("save", r)
            if path == self._path:
                self.pane.notice(tr("노트를 저장하지 못했습니다(까닭은 error.log)."))
            return
        if path != self._path:
            return
        self._rev = int(r.get("rev") or self._rev)
        self._doc_id = r.get("doc_id")
        self.pane.lbl_dates.setText(date_line(r.get("note")))
        if getattr(self, "sync", None) is not None:
            self.sync.saved()
        if self.pane.history.expanded():                   # 이력 목록은 펼쳐 있을 때만 다시(§10)
            self.hist.refresh()
        if r.get("conflict"):
            self.pane.notice(tr("다른 곳에서 먼저 저장한 판이 있어 그 판을 이력에 남기고 지금 글로 저장했습니다."))

    # ── 머리 ②③④ (P2) ──
    def _online(self) -> bool:
        v = (getattr(self.win, "_prefs", {}) or {}).get("notes")
        return bool(v.get("online_cite")) if isinstance(v, dict) else False

    def _show_apa(self) -> None:
        from viewer.notes import cite
        csl = self._csl or {}
        self.pane.apa.set_value(cite.format_apa(csl) if csl else "", self._apa_user, csl.get("_online") or "")

    def _on_apa_edit(self, text: str) -> None:
        if self._readonly or not self._path:
            return
        self._apa_user = text
        self._dirty = True
        self._force = True                               # APA 를 고친 것도 '쓴 것' — 본문이 비어도 노트를 만든다
        self._timer.start()

    def refill_apa(self) -> None:
        """[다시 채우기] — 고친 APA 를 버리고 PDF(켰으면 Crossref)에서 다시 찾는다. 노트가 있으면 저장."""
        if self._readonly or not self._path:
            return
        path, online, gen = self._path, self._online(), self._gen

        def job():
            from viewer.notes import cite
            return cite.build_csl(path, online)

        def done(csl, p=path, g=gen):
            if isinstance(csl, Exception) or self.pane is None or p != self._path or g != self._gen:
                return
            self._csl, self._apa_user = csl, ""
            self._show_apa()
            if self._rev > 0:
                self._dirty = True
                self.save_now()
        self.queue.submit(job, done)

    def _on_tags(self, path) -> None:
        """태그는 TagStore 가 이미 저장 — 책갈피창의 그 파일 줄 태그 글만 다시(태그 SOT §8.5 같은 길)."""
        try:
            self.win.bookmark_tree.refresh_tag_labels([path])
        except Exception:
            pass

    def pick_projects(self, ids) -> None:
        if self._readonly or not self._path:
            return
        self.save_now(force=True)                        # 노트가 없으면 만든다 — 같은 배경 줄이라 차례대로
        path = self._path
        ids = list(ids)

        def job():
            st = self._store()
            n = st.note_for_doc(st.ensure_doc(path))
            if n is None:
                return None
            st.set_note_projects(n["note_id"], ids)
            return {"projects": st.list_projects(), "picked": st.note_projects(n["note_id"])}
        self.queue.submit(job, lambda r, p=path: self._projects_done(r, p))

    def new_project(self, name: str) -> None:
        if self._readonly or not self._path:
            return
        cur = self.pane.projects.selected()
        path = self._path
        self.save_now(force=True)

        def job():
            st = self._store()
            pid = st.add_project(name)
            n = st.note_for_doc(st.ensure_doc(path))
            if n is not None:
                st.set_note_projects(n["note_id"], cur + [pid])
            return {"projects": st.list_projects(), "picked": st.note_projects((n or {}).get("note_id"))}
        self.queue.submit(job, lambda r, p=path: self._projects_done(r, p))

    def delete_project(self, pid: str) -> None:
        if self._readonly:
            return
        name = next((p["name"] for p in self.pane.projects._all if p["project_id"] == pid), "")
        # 연결된 노트 수는 배경에서 세고, 확인 창은 결과가 온 뒤 메인에서(메인은 DB 를 기다리지 않는다)
        self.queue.submit(lambda: self._store().project_note_count(pid),
                          lambda cnt, n=name: (not isinstance(cnt, Exception)) and self._confirm_delete(pid, n, int(cnt or 0)))

    def _confirm_delete(self, pid: str, name: str, cnt: int) -> None:
        from viewer.notes.head import confirm_delete_project
        if self.pane is None or not confirm_delete_project(self.win, name, cnt):
            return
        path = self._path

        def job():
            st = self._store()
            st.delete_project(pid)
            n = st.note_for_doc(st.ensure_doc(path)) if path else None
            return {"projects": st.list_projects(), "picked": st.note_projects((n or {}).get("note_id"))}
        self.queue.submit(job, lambda res, p=path: self._projects_done(res, p))

    def _projects_done(self, r, path) -> None:
        if self.pane is None or path != self._path or not r or isinstance(r, Exception):
            if isinstance(r, Exception):
                self._log("projects", r)
            return
        self.pane.projects.set_projects(r.get("projects"), r.get("picked"))

    def clear_all(self) -> None:
        """전체 삭제 — 비우기 전 판을 이력('clear')에 남기고 비운다(§3.4)."""
        if self.pane is None or self._readonly or not self._path or self.pane.editor.is_blank():
            return
        if QMessageBox.question(self.win, tr("노트 지우기"),
                                tr("노트 내용을 모두 지울까요? 아래 이력에서 되살릴 수 있습니다.")) != QMessageBox.StandardButton.Yes:
            return
        self.save_now()
        path = self._path

        def job():
            st = self._store()
            did = st.ensure_doc(path)
            n = st.note_for_doc(did)
            if n is not None:
                st.add_revision(n["note_id"], "clear", n["body_html"], n["apa_text"])
                st.conn.commit()
                r = st.save_note(did, "", "", int(n["rev"] or 0))
                r["note"] = st.note_for_doc(did)
                r["doc_id"] = did
                return r
            return None

        self._timer.stop()
        self._dirty = False
        self.pane.editor.load_html("")
        self.queue.submit(job, lambda r, p=path: r is not None and self._saved(r, p))

    @staticmethod
    def _log(what, e) -> None:
        try:
            from viewer import settings_store
            settings_store._log_error("[notes] %s failed: %s" % (what, type(e).__name__))
        except Exception:
            pass
