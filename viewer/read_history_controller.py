# -*- coding: utf-8 -*-
"""열람 이력 — 앱 쪽 (`ReadHistoryMixin`, 열람 이력 SOT, 261205-54).

창마다 세션(§2) · 본 시간 재기(`TICK_MS` 타이머) · 본 위치에서 열기(§3) · 이동 따라가기(§4.2) · 문서 정보 창 '이력' 쪽(§7).
메인은 메모리만 만진다 — DB·파일·지문·암호는 모두 `read_history.HistoryQueue`(§10).
"""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from viewer import read_history as rh
from viewer.i18n import tr, tr_noop


def _idle_seconds() -> float:
    """마지막 키·마우스 입력 뒤 지난 초 — Windows `GetLastInputInfo`, 못 재면 0(입력 있음)."""
    if os.name != "nt":
        return 0.0
    try:
        import ctypes

        class _LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        lii = _LII()
        lii.cbSize = ctypes.sizeof(_LII)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        return max(0.0, (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000.0)
    except Exception:
        return 0.0


def fmt_duration(sec: float) -> str:
    s = int(round(float(sec or 0)))
    h, m = divmod(s // 60, 60)
    if h:
        return tr("{h}시간 {m}분").format(h=h, m=m)
    if m:
        return tr("{m}분").format(m=m)
    return tr("{s}초").format(s=s)


def fmt_rate(seen: int, active_s: float) -> str:
    if float(active_s or 0) < rh.MIN_RATE_S:
        return "—"
    return "%.1f" % (int(seen or 0) / (float(active_s) / 3600.0))


def _is_temp(path: str) -> bool:
    try:
        t = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
        return os.path.normcase(os.path.abspath(path)).startswith(t + os.sep)
    except Exception:
        return False


class _Session:
    __slots__ = ("uid", "path", "key", "opened", "start", "cur", "seen", "active_s", "deco", "last_save", "pages",
                 "want_resume", "base_at")

    def __init__(self, path, page, pages=0):
        self.uid = rh.new_uid()
        self.path = str(path)
        self.key = rh.norm(path)
        self.opened = rh.now()
        self.start = int(page or 0)
        self.cur = int(page or 0)
        self.seen = {int(page or 0)}
        self.active_s = 0.0
        self.deco = set()
        self.last_save = time.monotonic()
        self.pages = int(pages or 0)
        self.want_resume = False
        self.base_at = 0.0

    def restart(self):
        self.uid = rh.new_uid()
        self.opened = rh.now()
        self.start = self.cur
        self.seen = {self.cur}
        self.active_s = 0.0
        self.deco = set()

    def keep(self) -> bool:
        return self.active_s >= rh.MIN_SESSION_S or bool(self.deco)


class ReadHistoryMixin:
    # ---- 켬/끔·준비 ----------------------------------------------------------------------------
    def _rh_init(self):
        from PyQt6.QtCore import QTimer
        self._rh_q = None
        self._rh_cache = {}                   # norm key -> {"page", "at"}
        self._rh_sess = [None for _ in self._mv]
        self._rh_skip_roots = set()           # 이번 실행 동안 풀기를 건너뛴 드라이브
        self._rh_asking = False
        self._rh_gen = 0
        self._rh_last_tick = time.monotonic()
        self._rh_timer = QTimer(self)
        self._rh_timer.setInterval(rh.TICK_MS)
        self._rh_timer.timeout.connect(self._rh_tick)
        for i, mv in enumerate(self._mv):
            mv.pageChanged.connect(lambda pg, k=i: self._rh_page(k, pg))
        if self._rh_on():
            self._rh_enable()

    def _rh_cfg(self) -> dict:
        v = (getattr(self, "_prefs", {}) or {}).get("read_history")
        return dict(v) if isinstance(v, dict) else {}

    def _rh_on(self) -> bool:
        return bool(self._rh_cfg().get("on", False))

    def _rh_user(self) -> str:
        return rh.user_name(self._rh_cfg().get("name", ""))

    def _rh_drive_on(self) -> bool:
        return bool(self._rh_cfg().get("drive", True))

    def _rh_queue(self):
        if self._rh_q is None:
            self._rh_q = rh.HistoryQueue(self)
        return self._rh_q

    def _rh_enable(self):
        self._rh_last_tick = time.monotonic()
        if not self._rh_timer.isActive():
            self._rh_timer.start()

        def job():
            st = rh.CentralStore()
            try:
                return st.positions()
            finally:
                st.close()

        def done(res):
            if isinstance(res, dict):
                for k, v in res.items():
                    cur = self._rh_cache.get(k)
                    if cur is None or float(v.get("at", 0)) >= float(cur.get("at", 0)):
                        self._rh_cache[k] = {"page": v["page"], "at": v["at"]}
        self._rh_queue().submit(job, done)
        for i in range(len(self._mv)):        # 켠 순간 이미 열린 문서도 세션으로
            p = self._rh_pane_pdf(i)
            if p and self._rh_sess[i] is None:
                self._rh_begin(i, p, self._mv[i].current_page())

    def _rh_prefs_changed(self):
        """환경설정 [적용]·[확인] 뒤 — 켜면 시작, 끄면 열린 세션을 마무리하고 멈춘다."""
        if not hasattr(self, "_rh_timer"):
            return
        if self._rh_on():
            self._rh_enable()
        else:
            for i in range(len(self._rh_sess)):
                self._rh_end(i, force_save=True)
            self._rh_timer.stop()

    # ---- 세션 -------------------------------------------------------------------------------
    def _rh_pane_pdf(self, i: int):
        if getattr(self, "_photo_mode", False):
            return None
        if i == 1 and not getattr(self, "_split_on", False):
            return None
        try:
            from viewer.pdf_doc import PdfDocument
            doc = getattr(self._mv[i], "_doc", None)
            return str(doc.path) if isinstance(doc, PdfDocument) else None
        except Exception:
            return None

    def _rh_resume_page(self, item):
        """`_load_main_now` 가 열기 전에 — 쪽을 정하지 않은 열기면 캐시의 본 위치(§3), 없으면 None."""
        if not getattr(item, "resume", False) or not self._rh_on():
            return None
        if Path(item.file_path).suffix.lower() != ".pdf" or _is_temp(item.file_path):
            return None
        c = self._rh_cache.get(rh.norm(item.file_path))
        return int(c["page"]) if c else None

    def _rh_opened(self, pane: int, path, item=None):
        """본문에 PDF 를 연 뒤 — 같은 파일이면 이어 가고, 아니면 앞 세션을 마무리하고 새로(§2)."""
        if not self._rh_on():
            return
        path = str(path)
        s = self._rh_sess[pane] if 0 <= pane < len(self._rh_sess) else None
        if s is not None and s.key == rh.norm(path):
            return
        self._rh_end(pane)
        if _is_temp(path) or getattr(item, "trail", False):   # 261211-207: 돌아가기만으로는 행을 만들지 않는다(`_rh_after_trail`)
            return
        known = self._rh_cache.get(rh.norm(path))
        s = self._rh_begin(pane, path, self._mv[pane].current_page())
        s.want_resume = bool(getattr(item, "resume", False))
        s.base_at = float(known["at"]) if known else 0.0
        if known is None or (self._rh_drive_on() and rh.drive_root(path)):
            self._rh_lookup(pane, s)

    def _rh_after_trail(self, pane: int) -> None:
        """261211-207(§2): 뒤로·앞으로로 다른 문서에 닿았다 — 사용자가 스스로 쪽을 넘길 때부터 새 세션."""
        p = self._rh_pane_pdf(pane) if self._rh_on() else None
        if p and self._rh_sess[pane] is None:
            self.__dict__.setdefault("_rh_wait", {})[pane] = rh.norm(p)

    def _rh_begin(self, pane, path, page):
        pages = 0
        try:
            pages = int(self._mv[pane]._doc.page_count)
        except Exception:
            pass
        s = _Session(path, page, pages)
        self._rh_sess[pane] = s
        self._rh_cache[s.key] = {"page": s.cur, "at": rh.now()}
        return s

    def _rh_lookup(self, pane, s):
        user, drive_on, path = self._rh_user(), self._rh_drive_on(), s.path

        def done(res):
            if not isinstance(res, dict):
                return
            if res.get("page") is not None:
                # 그 사이 사용자가 쪽을 넘기지 않았으면 본 위치로(§3) — 캐시는 이 세션이 이미 지금 쪽으로 적었다
                if (s.want_resume and self._rh_sess[pane] is s and s.cur == s.start and len(s.seen) == 1
                        and float(res.get("at") or 0) > s.base_at + 0.5
                        and int(res["page"]) != s.cur and self._rh_pane_pdf(pane)
                        and rh.norm(self._rh_pane_pdf(pane)) == s.key):
                    try:
                        self._mv[pane].go_to_page(int(res["page"]))
                        s.start = s.cur = self._mv[pane].current_page()
                        s.seen = {s.cur}
                    except Exception:
                        pass
            if res.get("locked"):
                self._rh_ask_unlock(res["locked"], lambda: self._rh_lookup(pane, s))
        self._rh_queue().submit(lambda: rh.lookup_job(path, user, drive_on), done)

    def _rh_page(self, pane: int, pg: int):
        s = self._rh_sess[pane] if 0 <= pane < len(getattr(self, "_rh_sess", [])) else None
        if s is None:
            wait = self.__dict__.setdefault("_rh_wait", {}).pop(pane, None)
            p = self._rh_pane_pdf(pane)
            if wait and p and rh.norm(p) == wait and self._rh_on():
                self._rh_begin(pane, str(p), int(pg))         # 261211-207: 돌아온 뒤 스스로 넘겼다 — 여기서부터 본 것
            return
        p = self._rh_pane_pdf(pane)
        if not p or rh.norm(p) != s.key:
            return
        s.cur = int(pg)
        s.seen.add(int(pg))
        self._rh_cache[s.key] = {"page": s.cur, "at": rh.now()}

    def _rh_deco(self, path, page0):
        """꾸밈을 더하거나 고친 쪽(§2 — `_hist_record` 가 부른다)."""
        k = rh.norm(path)
        for s in getattr(self, "_rh_sess", []):
            if s is not None and s.key == k:
                s.deco.add(int(page0))

    def _rh_tick(self):
        now_m = time.monotonic()
        dt = min(now_m - self._rh_last_tick, 2.0 * rh.TICK_MS / 1000.0)
        self._rh_last_tick = now_m
        act = self._active_pane if getattr(self, "_active_pane", 0) in (0, 1) else 0
        watching = self.isActiveWindow() and not self.isMinimized() and _idle_seconds() < rh.IDLE_S
        for i, s in enumerate(self._rh_sess):
            if s is None:
                continue
            p = self._rh_pane_pdf(i)
            if not p or rh.norm(p) != s.key:
                self._rh_end(i)
                continue
            if i == act and watching:
                s.active_s += max(0.0, dt)
            if now_m - s.last_save >= rh.SAVE_EVERY_S:
                self._rh_save(s, final=False)

    def _rh_save(self, s, final: bool):
        s.last_save = time.monotonic()
        user = self._rh_user()
        pos = {"page": s.cur, "at": rh.now(), "user": user, "pages": s.pages}
        rec = None
        if s.keep():
            rec = {"uid": s.uid, "user": user, "host": rh.host_name(), "opened": s.opened,
                   "closed": rh.now(), "start_page": s.start, "end_page": s.cur, "pages_seen": len(s.seen),
                   "active_s": round(s.active_s, 1), "deco_pages": len(s.deco)}
        path, drive_on = s.path, self._rh_drive_on()

        def done(res):
            if isinstance(res, str) and res:
                self._rh_ask_unlock(res, None)
        self._rh_queue().submit(lambda: rh.save_job(path, rec, pos, drive_on), done)

    def _rh_end(self, pane: int, force_save: bool = False):
        if not (0 <= pane < len(getattr(self, "_rh_sess", []))):
            return
        s = self._rh_sess[pane]
        self._rh_sess[pane] = None
        if s is not None:
            self._rh_save(s, final=True)

    def _rh_relocated(self, pairs):
        """이름 변경·이동(`filesRelocated`) — 열린 세션·캐시 키를 새 경로로(복사 old="" 는 DB 쪽 `file_carry` 가)."""
        for o, n in pairs or []:
            if not o or not n:
                continue
            ko, kn = rh.norm(o), rh.norm(n)
            if ko in self._rh_cache:
                self._rh_cache[kn] = self._rh_cache.pop(ko)
            for s in self._rh_sess:
                if s is not None and s.key == ko:
                    s.path, s.key = str(n), kn

    def _rh_copied(self, pairs):
        for o, n in pairs or []:
            if o and n and rh.norm(o) in self._rh_cache:
                self._rh_cache[rh.norm(n)] = dict(self._rh_cache[rh.norm(o)])

    def _rh_shutdown(self):
        """끝낼 때 — 열린 세션 마무리, 줄 비우기(상한 `EXIT_FLUSH_S`, 창은 닫히는 중)."""
        if not hasattr(self, "_rh_sess"):
            return
        for i in range(len(self._rh_sess)):
            self._rh_end(i)
        if self._rh_q is not None:
            self._rh_q.flush(rh.EXIT_FLUSH_S)

    # ---- 외장 드라이브 풀기 ------------------------------------------------------------------
    def _rh_ask_unlock(self, root, then):
        if root in self._rh_skip_roots or self._rh_asking:
            return
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self._rh_ask_unlock_now(root, then))

    def _rh_ask_unlock_now(self, root, then):
        if root in self._rh_skip_roots or self._rh_asking:
            return
        self._rh_asking = True
        try:
            from viewer.widgets.history_pw_dialog import UnlockDialog
            dlg = UnlockDialog(str(rh.drive_file(root, self._rh_user())), self)
            dlg.exec()
            kind = dlg.result_kind
            dlg.deleteLater()                            # 열람 이력 SOT §5.2 '암호 창 메모리'(261205-63)
            if kind == "skip":
                self._rh_skip_roots.add(root)
            elif then is not None:
                then()
        finally:
            self._rh_asking = False

    # ---- 문서 정보 창 '이력' 쪽 ---------------------------------------------------------------
    HIST_COLS = (tr_noop("연 일시"), tr_noop("사용자"), tr_noop("시작 쪽"), tr_noop("끝 쪽"), tr_noop("본 쪽"),
                 tr_noop("본 시간"), tr_noop("시간당 쪽"), tr_noop("꾸민 쪽"))

    def _rh_build_page(self, dlg):
        from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                                     QTableWidget, QVBoxLayout, QWidget)
        w = QWidget(dlg)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        note = QLabel(w)
        note.setObjectName("docHistoryNote")
        note.setWordWrap(True)
        lay.addWidget(note)
        t = QTableWidget(0, len(self.HIST_COLS), w)
        t.setObjectName("doc_history_table")
        t.setHorizontalHeaderLabels([tr(c) for c in self.HIST_COLS])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(True)
        t.cellClicked.connect(self._rh_cell_clicked)
        lay.addWidget(t, 1)
        row = QHBoxLayout()
        b_sel = QPushButton(tr("선택 삭제"), w)
        b_sel.setObjectName("docHistoryDeleteSel")
        b_sel.setToolTip(tr("고른 이력 행을 지웁니다 (Delete)."))
        b_all = QPushButton(tr("전체 삭제"), w)
        b_all.setObjectName("docHistoryDeleteAll")
        b_all.setToolTip(tr("이 파일의 이력을 모두 지웁니다."))
        b_sel.clicked.connect(lambda: self._rh_delete(selected=True))
        b_all.clicked.connect(lambda: self._rh_delete(selected=False))
        row.addWidget(b_sel)
        row.addWidget(b_all)
        row.addStretch(1)
        lay.addLayout(row)
        t.itemSelectionChanged.connect(self._rh_buttons)
        from PyQt6.QtGui import QKeySequence, QShortcut
        sc = QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), t)
        sc.activated.connect(lambda: self._rh_delete(selected=True))
        dlg._hist_note, dlg._hist_table, dlg._hist_del_sel, dlg._hist_del_all = note, t, b_sel, b_all
        dlg._hist_rows = []
        return w

    def _rh_buttons(self):
        dlg = getattr(self, "_doc_info_dlg", None)
        if dlg is None or not hasattr(dlg, "_hist_table"):
            return
        dlg._hist_del_sel.setEnabled(bool(dlg._hist_table.selectionModel().selectedRows()))
        dlg._hist_del_all.setEnabled(bool(dlg._hist_rows))

    def _rh_live_row(self, pane):
        s = self._rh_sess[pane] if 0 <= pane < len(getattr(self, "_rh_sess", [])) else None
        if s is None:
            return None
        return {"uid": s.uid, "user": self._rh_user(), "host": rh.host_name(), "opened": s.opened,
                "start_page": s.start, "end_page": s.cur, "pages_seen": len(s.seen),
                "active_s": s.active_s, "deco_pages": len(s.deco), "live": True}

    def _rh_page_refresh(self, pane: int):
        """'이력' 쪽을 지금 그 창의 문서로 다시(배경에서 읽기, 세대 번호)."""
        dlg = getattr(self, "_doc_info_dlg", None)
        if dlg is None or not hasattr(dlg, "_hist_table") or getattr(dlg, "_pane", None) != pane:
            return
        path = self._rh_pane_pdf(pane)
        self._rh_gen += 1
        gen = self._rh_gen
        dlg._hist_note.setText(tr("읽는 중…") if self._rh_on()
                               else tr("열람 이력이 꺼져 있습니다 — 환경설정에서 켜면 기록합니다."))
        if not path:
            self._rh_fill(dlg, [])
            return
        user, drive_on = self._rh_user(), (self._rh_on() and self._rh_drive_on())

        def done(res):
            if gen != self._rh_gen or getattr(self, "_doc_info_dlg", None) is not dlg:
                return
            rows = list(res.get("rows", [])) if isinstance(res, dict) else []
            live = self._rh_live_row(pane)
            if live is not None:
                rows = [live] + [r for r in rows if r.get("uid") != live["uid"]]
            self._rh_fill(dlg, rows)
            if self._rh_on():
                dlg._hist_note.setText(tr("행을 누르면 그 행의 끝 쪽으로, 시작 쪽 칸을 누르면 시작 쪽으로 갑니다."))
            if isinstance(res, dict) and res.get("locked"):
                self._rh_ask_unlock(res["locked"], lambda: self._rh_page_refresh(pane))
        self._rh_queue().submit(lambda: rh.sessions_job(path, user, drive_on), done)

    def _rh_fill(self, dlg, rows):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTableWidgetItem
        t = dlg._hist_table
        dlg._hist_rows = rows
        t.setRowCount(len(rows))
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for r, d in enumerate(rows):
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(d.get("opened") or 0)))
            if d.get("live"):
                when += " " + tr("(지금)")
            who = str(d.get("user") or "")
            if d.get("host"):
                who += " @ " + str(d["host"])
            vals = (when, who, str(int(d.get("start_page") or 0) + 1), str(int(d.get("end_page") or 0) + 1),
                    str(int(d.get("pages_seen") or 0)), fmt_duration(d.get("active_s") or 0),
                    fmt_rate(d.get("pages_seen") or 0, d.get("active_s") or 0), str(int(d.get("deco_pages") or 0)))
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c >= 2:
                    it.setTextAlignment(right)
                t.setItem(r, c, it)
        self._rh_buttons()

    def _rh_cell_clicked(self, row: int, col: int):
        """행 → 끝 쪽, 시작 쪽 칸 → 시작 쪽(§7). Ctrl·Shift 는 고르기만."""
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication
        if QApplication.keyboardModifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            return
        dlg = getattr(self, "_doc_info_dlg", None)
        if dlg is None or not (0 <= row < len(getattr(dlg, "_hist_rows", []))):
            return
        d = dlg._hist_rows[row]
        page = int(d.get("start_page") if col == 2 else d.get("end_page") or 0)
        pane = getattr(dlg, "_pane", 0)
        try:
            self._mv[pane].go_to_page(page)
        except Exception:
            pass

    def _rh_delete(self, selected: bool):
        from PyQt6.QtWidgets import QMessageBox
        dlg = getattr(self, "_doc_info_dlg", None)
        if dlg is None or not hasattr(dlg, "_hist_table"):
            return
        rows = dlg._hist_rows
        if selected:
            idx = sorted({i.row() for i in dlg._hist_table.selectionModel().selectedRows()})
            pick = [rows[i] for i in idx if 0 <= i < len(rows)]
            if not pick:
                return
            q = tr("{n}개 이력을 지울까요?").format(n=len(pick))
        else:
            pick = list(rows)
            if not pick:
                return
            q = tr("이 파일의 이력 {n}개를 모두 지울까요? 되돌릴 수 없습니다.").format(n=len(pick))
        if QMessageBox.question(dlg, tr("이력"), q, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        pane = getattr(dlg, "_pane", 0)
        s = self._rh_sess[pane] if 0 <= pane < len(self._rh_sess) else None
        uids = [d["uid"] for d in pick if d.get("uid")]
        if s is not None and s.uid in uids:
            s.restart()                                   # 지운 진행 중 세션은 새로 시작(§7)
        path = self._rh_pane_pdf(pane)
        if not path:
            return
        user, drive_on = self._rh_user(), (self._rh_on() and self._rh_drive_on())
        self._rh_queue().submit(lambda: rh.delete_job(path, uids, user, drive_on),
                                lambda _r: self._rh_page_refresh(pane))

    def _rh_clear_all(self, parent=None) -> bool:
        """환경설정 [이 컴퓨터의 열람 이력 모두 지우기](§6)."""
        from PyQt6.QtWidgets import QMessageBox
        if QMessageBox.question(parent or self, tr("열람 이력"),
                                tr("이 컴퓨터의 열람 이력을 모두 지울까요? 되돌릴 수 없습니다."),
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return False
        for s in self._rh_sess:
            if s is not None:
                s.restart()
        self._rh_cache.clear()

        def job():
            if rh.central_path().exists():
                st = rh.CentralStore()
                try:
                    st.delete_all()
                finally:
                    st.close()
        self._rh_queue().submit(job)
        return True
