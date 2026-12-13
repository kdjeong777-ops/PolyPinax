# -*- coding: utf-8 -*-
"""PolyNote — 부속 노트 프로그램 (노트 SOT §12, 261211-57 P5).

`main.py --note` 가 부른다. 본 창·스플래시·색인 없이 노트 창 하나. 왼쪽 [날짜|프로젝트|파일명] 탭과 찾기 칸, 가운데 그 묶음의 파일,
오른쪽은 본 뷰어 노트창과 **같은 위젯·같은 컨트롤러**(`NotePane`·`NotesController`)를 `NoteHost` 하나에 붙여 쓴다.
★ 경계: `viewer.app` 을 import 하지 않는다 — 원본 열기는 본 뷰어 실행 파일에 경로를 넘겨서만(§12.4).
★ 노트 글·경로는 로그에 싣지 않는다.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from PyQt6.QtCore import Qt, QEvent, QObject, QTimer
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QSplitter, QTabWidget, QListWidget, QListWidgetItem,
                             QLineEdit, QPushButton, QToolButton, QComboBox, QLabel, QMenu, QMessageBox, QInputDialog,
                             QFileDialog)

from viewer.i18n import tr

APP_TITLE = "PolyNote"                 # 프로그램 이름 — 제품 이름이라 번역하지 않는다(PolyCardex 와 같은 규칙)
ARG = "--note"
SERVER_SUFFIX = "-note"                # 단일 실행 통로 이름 = <앱 이름> + 이것 + -<사용자>
MSG_VERSION = 1                        # 단일 실행 말의 판(릴리스 SOT §2.4 ⑥) — 말 꼴을 바꾸면 올린다
CRASH_LOG_NAME = "crash_note.log"
SEEN_ROLE = Qt.ItemDataRole.UserRole + 1     # 가운데 줄: 열람 이력에서 '본 기록만'
MISSING_ROLE = Qt.ItemDataRole.UserRole + 3  # 원본 없음(docs.missing, §3.4 — 261211-67 K10)
MORE_ROLE = Qt.ItemDataRole.UserRole + 4     # 찾기 '더 보기' 줄(§13.1)
DOC_ROLE = Qt.ItemDataRole.UserRole + 5      # doc_id
NOTE_ROLE = Qt.ItemDataRole.UserRole + 6     # 지운 노트 줄의 note_id


def main_cmd(extra=()) -> list:
    """같은 실행 파일 — 설치본은 exe, 개발판은 python main.py."""
    if getattr(sys, "frozen", False):
        return [sys.executable] + list(extra)
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "main.py")
    return [sys.executable, main] + list(extra)


def _detached(cmd, popen=subprocess.Popen):
    try:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return popen(cmd, close_fds=True, creationflags=flags if sys.platform == "win32" else 0)
    except Exception:
        return None


def launch(path: str = "", popen=subprocess.Popen):
    """본 뷰어 [노트] 아이콘 — PolyNote 를 따로 띄운다(떠 있으면 그 창이 앞으로, 경로를 주면 그 파일 노트). 반환 = Popen 또는 None."""
    return _detached(main_cmd([ARG] + ([str(path)] if path else [])), popen)


def open_in_viewer(path: str, popen=subprocess.Popen):
    """[원본 보기]·노트 속 링크 — 본 뷰어 실행 파일에 경로를 넘긴다(떠 있으면 그 창이 받는 '파일 열기' 길, §12.4)."""
    return _detached(main_cmd([str(path)]), popen)


# ── 단일 실행 말 (릴리스 SOT §2.4 ⑥) ──
def show_msg() -> bytes:
    return b"v%d show" % MSG_VERSION


def open_msg(path: str) -> bytes:
    return b"v%d open " % MSG_VERSION + str(path).encode("utf-8")


def parse_msg(data) -> tuple:
    """('show','') · ('open', 경로) · 무시할 말이면 ('',''). 더 큰 판·모르는 말은 무시하고 error.log 에만."""
    b = bytes(data or b"")
    m = re.match(rb"v(\d+) ", b)
    if not m or int(m.group(1)) > MSG_VERSION:
        _log("single-instance message ignored: %s" % ("newer" if m else "unknown"))
        return "", ""
    b = b[m.end():]
    if b.strip() == b"show":
        return "show", ""
    if b.startswith(b"open "):
        return "open", b[5:].decode("utf-8", "replace").strip()
    _log("single-instance message ignored: unknown")
    return "", ""


def _log(msg: str) -> None:
    try:
        from viewer import settings_store
        settings_store._log_error("[polynote] " + msg)
    except Exception:
        pass


def path_of_argv(argv) -> str:
    """`--note [경로]` 의 경로(PDF 만)."""
    a = list(argv or [])
    if ARG in a:
        rest = a[a.index(ARG) + 1:]
        for x in rest:
            if x.lower().endswith(".pdf"):
                return x
    return ""


# ── 열람 이력 읽기 (§12.3, N5 — 읽기만, 연결을 들고 있지 않음) ──
def _history_db():
    try:
        from viewer import read_history
        p = read_history.central_path()
        return p if p.exists() else None
    except Exception:
        return None


def seen_days(limit: int) -> list:
    """열람 이력에 본 기록이 있는 날(내림차순). 새 판·없음·못 읽음이면 []."""
    p = _history_db()
    if p is None:
        return []
    from viewer import dbutil, read_history
    con = None
    try:
        con = dbutil.connect(p, readonly=True)
        if int(con.execute("PRAGMA user_version").fetchone()[0] or 0) > read_history.DB_VERSION:
            return []
        return [r[0] for r in con.execute(
            "SELECT DISTINCT date(opened, 'unixepoch', 'localtime') AS d FROM sessions WHERE opened>0 ORDER BY d DESC LIMIT ?",
            (limit,))]
    except Exception:
        return []
    finally:
        if con is not None:
            con.close()


def seen_files(day: str) -> list:
    """그날 본 파일 경로(처음 본 차례)."""
    p = _history_db()
    if p is None:
        return []
    from viewer import dbutil, read_history
    con = None
    try:
        con = dbutil.connect(p, readonly=True)
        if int(con.execute("PRAGMA user_version").fetchone()[0] or 0) > read_history.DB_VERSION:
            return []
        return [r[0] for r in con.execute(
            "SELECT f.path, MIN(s.opened) AS o FROM sessions s JOIN files f ON f.key=s.key "
            "WHERE date(s.opened, 'unixepoch', 'localtime')=? AND f.path<>'' GROUP BY f.path ORDER BY o", (day,))]
    except Exception:
        return []
    finally:
        if con is not None:
            con.close()


# ── 본 뷰어 대신 컨트롤러가 부르는 것 (NotesController 의 win) ──
ZOOM_STEP = 1.15                       # Ctrl+휠 한 칸·Ctrl++ 한 번(입력 장치 SOT §2.3 규칙 7 과 같은 값)
ZOOM_FILE = "polynote.json"            # 보통 창·전체 화면 배율 기억(§12.4) — settings.json 은 쓰지 않는다(§12.1)
ZOOM_FILE_V = 1


def _trash_days() -> int:
    from viewer.notes import const
    return int(const.NOTE_TRASH_DAYS)


def _load_zoom(key: str) -> float:
    try:
        import json
        from viewer import settings_store
        d = json.loads(settings_store.settings_path(ZOOM_FILE).read_text(encoding="utf-8"))
        if int(d.get("v", 0)) > ZOOM_FILE_V:
            return 1.0
        return max(0.5, min(4.0, float(d.get(key, 1.0))))
    except Exception:
        return 1.0


def load_full_zoom() -> float:
    return _load_zoom("full_zoom")


def load_zoom() -> float:
    """보통 창 배율(261211-84, §12.4)."""
    return _load_zoom("zoom")


def save_zooms(**vals) -> None:
    """`zoom`·`full_zoom` 중 준 칸만 고쳐 쓴다 — 다른 칸·모르는 칸은 남긴다(261211-84). 쓰기는 배경 스레드."""
    try:
        import json
        from viewer import settings_store
        p = settings_store.settings_path(ZOOM_FILE)
        p.parent.mkdir(parents=True, exist_ok=True)

        def write():
            from viewer.notes.styles import _newer_file
            if _newer_file(p, ZOOM_FILE_V):              # 261211-82 K34(릴리스 SOT §2.4 ④): 더 새 판의 파일은 덮지 않는다
                return
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                d = d if isinstance(d, dict) else {}
            except Exception:
                d = {}
            d["v"] = ZOOM_FILE_V
            for k, z in vals.items():
                d[k] = round(float(z), 4)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            os.replace(tmp, p)
        from viewer.gauth import off_main
        off_main(write)                                  # 261211-73 K21(응답성 SOT §4.8): 쓰기는 배경 스레드
    except Exception:
        _log("zoom save failed")


def save_full_zoom(z: float) -> None:
    save_zooms(full_zoom=z)


class NoteHost(QObject):
    """`NotesController` 가 쓰는 본 창 속성만 — 오른쪽 노트창은 숨긴 탭 하나에 붙는다."""

    def __init__(self, parent_widget):
        super().__init__()
        from viewer import settings_store
        self.search_tabs = QTabWidget(parent_widget)
        self.search_tabs.tabBar().hide()
        self.search_tabs.setDocumentMode(True)
        self.text_panel = None
        self.cur_path = None
        self._active_pane = 0
        self._mv = []
        self.main_view = None
        notes = settings_store.peek_pref("notes")
        self._prefs = {"notes": dict(notes) if isinstance(notes, dict) else {},
                       "cross_file_nav": bool(settings_store.peek_pref("cross_file_nav") if
                                              settings_store.peek_pref("cross_file_nav") is not None else True),
                       "read_history": settings_store.peek_pref("read_history") or {}}
        from viewer.tag_store import TagStore
        self.bookmark_tree = SimpleNamespace(_tags=TagStore(), refresh_tag_labels=lambda paths: None)
        self._busy = False

    def _rh_pane_pdf(self, _i=0):
        return self.cur_path

    def _save_settings_now(self):
        """PolyNote 는 설정 파일을 쓰지 않는다 — 본 뷰어가 쓰는 settings.json 을 덮지 않게(그림 넣기 '다음부터 묻지 않음' 은 이 창이 떠 있는 동안만)."""

    def open_pdf(self, path, page=None):
        open_in_viewer(str(path))

    def note_status(self, text):
        """261211-78(노트 SOT §5.3): 노트창이 한 일 — PolyNote 창의 상태 줄(창이 붙인 `status_cb`)."""
        cb = getattr(self, "status_cb", None)
        if cb is not None:
            cb(text)

    def open_in_right_pane(self, path):
        """261211-77(노트 SOT §11.4, 사용자 결정 'PolyPDF 2창으로 넘김'): 떠 있는 PolyPinax 창의 2창에 넘긴다 — 없으면 본 뷰어를 띄워 연다.
        창 찾기·통로 응답 기다림은 배경 스레드(메인은 지역 루프 — `sync_sched.run_waiting`)."""
        from viewer.instance_link import send_open_right
        from viewer.notes.sync_sched import run_waiting
        r, err = run_waiting(lambda: send_open_right(str(path)))
        ok = bool(r) and err is None
        if not ok:
            open_in_viewer(str(path))
        return ok

    def open_in_photo_mode(self, path):
        """261211-79(노트 SOT §9.7, 사용자 결정): 관련자료의 사진 — 떠 있는 PolyPinax 창의 사진 모드로 넘긴다, 없으면 본 뷰어를 띄워 연다
        (사진 인자는 본 뷰어가 사진 모드로 연다). 기다림은 `open_in_right_pane` 과 같다."""
        from viewer.instance_link import send_open_photo
        from viewer.notes.sync_sched import run_waiting
        r, err = run_waiting(lambda: send_open_photo(str(path)))
        ok = bool(r) and err is None
        if not ok:
            open_in_viewer(str(path))
        return ok

    def _run_merge_job(self, job, title, cancellable=True, counts=True, lower=False, reads=None):
        """내보내기(Word·HWPX) 진행 창 — 일은 배경 스레드, 메인은 진행 창만. 반환 {ok, err, cancelled}."""
        if self._busy:
            return {"ok": False, "err": None, "cancelled": True, "busy": True}
        self._busy = True
        from viewer.widgets.progress_dialog import ProgressDialog
        dlg = ProgressDialog(tr("준비 중…"), tr("취소"), 0, 100, None)
        dlg.setWindowTitle(title)
        dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
        dlg.setMinimumDuration(300)
        box = {"p": (0, 1, "")}

        def progress(done, total, label):
            box["p"] = (done, total, label)
            return not dlg.wasCanceled()

        def tick():
            d, t, lab = box["p"]
            dlg.setMaximum(max(1, int(t)))
            dlg.setValue(min(int(d), max(1, int(t))))
            dlg.setLabelText(str(lab) or tr("준비 중…"))
        from viewer.notes.sync_sched import run_waiting      # 지역 이벤트 루프로 기다림(processEvents 반복 없이)
        _r, err = run_waiting(lambda: job(progress), tick=tick)
        dlg.close()
        dlg.deleteLater()
        self._busy = False
        from viewer.convert import Cancelled
        cancelled = isinstance(err, Cancelled)
        if cancelled:
            err = None
        box.update(err=err, cancelled=cancelled)
        return {"ok": not box["err"] and not box["cancelled"], "err": box["err"], "cancelled": box["cancelled"]}


class _EdgeNav(QObject):
    """오른쪽 노트의 끝에서 한 번 더 아래로·처음에서 위로 → 다음·앞 파일(§12.4)."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, obj, ev):
        ed = self.win.ctl.pane.editor if self.win.ctl.pane is not None else None
        if ed is None:
            return False
        sb = ed.verticalScrollBar()
        step = 0
        if ev.type() == QEvent.Type.Wheel and obj is ed.viewport() \
                and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:     # 261211-84: 보통 창에서도
            dy = ev.angleDelta().y()
            if dy:
                self.win.zoom_by(1.15 ** (dy / 120.0))          # 입력 장치 SOT §2.3 규칙 7 — 값에 비례
            return True
        if ev.type() == QEvent.Type.Wheel and obj is ed.viewport():
            dy = ev.angleDelta().y()
            if dy < 0 and sb.value() >= sb.maximum():
                step = 1
            elif dy > 0 and sb.value() <= sb.minimum():
                step = -1
        elif ev.type() == QEvent.Type.KeyPress and obj is ed and not ev.modifiers():
            c = ed.textCursor()
            if ev.key() in (Qt.Key.Key_PageDown, Qt.Key.Key_Down) and c.atEnd() and sb.value() >= sb.maximum():
                step = 1
            elif ev.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_Up) and c.atStart() and sb.value() <= sb.minimum():
                step = -1
        if step:
            return self.win.step_file(step)
        return False


class NoteAppWindow(QWidget):
    """PolyNote 창 — 왼쪽 탭·찾기, 가운데 파일, 오른쪽 노트(본 뷰어와 같은 노트창)."""

    def __init__(self):
        super().__init__(None)
        self.setObjectName("polynote")
        self.setWindowTitle(APP_TITLE)
        self.resize(1280, 820)
        self._gen = 0
        self._day_off = 0                                # 날짜 탭 — DB 쪽 날만 센다(오늘·열람 이력 날은 세지 않음, K11)
        self._day_end = False
        self._file_off = 0                               # 파일명 탭 쪽 단위(K11)
        self._file_end = False
        self._find_lim = 0                               # 찾기 결과 상한(넘으면 '더 보기', §13.1)
        lay = QVBoxLayout(self)                          # 261211-78: 아래에 상태 줄(노트창이 한 일 — 노트 SOT §5.3)
        lay.setContentsMargins(6, 6, 6, 0)
        lay.setSpacing(0)
        self.split = QSplitter(Qt.Orientation.Horizontal, self)
        lay.addWidget(self.split, 1)
        from PyQt6.QtWidgets import QStatusBar
        self.status = QStatusBar(self)
        self.status.setObjectName("polynote_status")
        self.status.setSizeGripEnabled(False)
        self.bottom = QWidget(self)                      # 261211-84: 맨 아래 줄 = [이력 (n)] · 상태 줄 · 확대·원래 크기·축소
        self.bottom.setObjectName("polynote_bottom")
        bl = QHBoxLayout(self.bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        bl.addWidget(self.status, 1)
        lay.addWidget(self.bottom)
        # 왼쪽
        left = QWidget(self.split)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.ed_find = QLineEdit(left)
        self.ed_find.setObjectName("polynote_find")
        self.ed_find.setPlaceholderText(tr("노트 찾기 — 본문·APA·파일 이름"))
        self.ed_find.setClearButtonEnabled(True)
        lv.addWidget(self.ed_find)
        self.tabs = QTabWidget(left)
        self.tabs.setObjectName("polynote_tabs")
        self.lst_days = QListWidget()
        self.lst_days.setObjectName("polynote_days")
        self.lst_projects = QListWidget()
        self.lst_projects.setObjectName("polynote_projects")
        pw = QWidget()
        pv = QVBoxLayout(pw)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.addWidget(self.lst_projects, 1)
        pb = QHBoxLayout()
        self.btn_proj_new = QPushButton(tr("새로"))
        self.btn_proj_edit = QPushButton(tr("고치기"))
        self.btn_proj_del = QPushButton(tr("지우기"))
        for b in (self.btn_proj_new, self.btn_proj_edit, self.btn_proj_del):
            b.setAutoDefault(False)
            pb.addWidget(b)
        pv.addLayout(pb)
        fw = QWidget()
        fv = QVBoxLayout(fw)
        fv.setContentsMargins(0, 0, 0, 0)
        self.cmb_order = QComboBox()
        self.cmb_order.addItem(tr("가나다 차례"), "name")
        self.cmb_order.addItem(tr("최근 수정 차례"), "recent")
        fv.addWidget(self.cmb_order)
        self.lst_files = QListWidget()
        self.lst_files.setObjectName("polynote_files")
        fv.addWidget(self.lst_files, 1)
        tw = QWidget()                                   # 지운 노트(§3.4, 261211-67 K10)
        tv = QVBoxLayout(tw)
        tv.setContentsMargins(0, 0, 0, 0)
        self.lst_trash = QListWidget()
        self.lst_trash.setObjectName("polynote_trash")
        tv.addWidget(self.lst_trash, 1)
        self.lbl_trash = QLabel(tr("지운 노트는 {n}일 동안 여기서 되살릴 수 있습니다.").format(n=_trash_days()))
        self.lbl_trash.setWordWrap(True)
        tv.addWidget(self.lbl_trash)
        self.btn_restore = QPushButton(tr("되살리기"))
        self.btn_restore.setObjectName("polynote_restore")
        self.btn_restore.setAutoDefault(False)
        tv.addWidget(self.btn_restore)
        self.tabs.addTab(self.lst_days, tr("날짜"))
        self.tabs.addTab(pw, tr("프로젝트"))
        self.tabs.addTab(fw, tr("파일명"))
        self.tabs.addTab(tw, tr("지운 노트"))
        lv.addWidget(self.tabs, 1)
        # 가운데
        mid = QWidget(self.split)
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(0, 0, 0, 0)
        mh = QHBoxLayout()
        self.lbl_mid = QLabel(mid)
        self.lbl_mid.setObjectName("polynote_mid_title")
        mh.addWidget(self.lbl_mid, 1)
        self.btn_batch = QToolButton(mid)
        self.btn_batch.setObjectName("polynote_batch")
        self.btn_batch.setText(tr("묶음 내보내기"))
        self.btn_batch.setToolTip(tr("고른 날·프로젝트(또는 고른 파일들)의 노트를 한 파일로"))
        self.btn_batch.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        bm = QMenu(self.btn_batch)
        bm.addAction(tr("Word (.docx) 로 저장"), lambda: self.batch_export("docx"))
        bm.addAction(tr("한글 (.hwpx) 로 저장"), lambda: self.batch_export("hwpx"))
        bm.addAction(tr("PDF 로 저장"), lambda: self.batch_export("pdf"))
        self.btn_batch.setMenu(bm)
        mh.addWidget(self.btn_batch)
        mv.addLayout(mh)
        self.lst_mid = QListWidget(mid)
        self.lst_mid.setObjectName("polynote_mid")
        self.lst_mid.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        mv.addWidget(self.lst_mid, 1)
        self.mid = mid
        # 오른쪽
        right = QWidget(self.split)
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rh = QHBoxLayout()
        self.btn_open = QPushButton(tr("원본 보기"), right)
        self.btn_open.setObjectName("polynote_open")
        self.btn_open.setToolTip(tr("본 뷰어에서 이 PDF 를 엽니다"))
        self.btn_open.setAutoDefault(False)
        self.btn_relink = QPushButton(tr("원본 다시 잇기"), right)     # §4.4 — 원본 없음 노트에서만 보임(K10)
        self.btn_relink.setObjectName("polynote_relink")
        self.btn_relink.setToolTip(tr("옮기거나 이름을 바꾼 원본 PDF 를 골라 이 노트에 다시 잇습니다"))
        self.btn_relink.setAutoDefault(False)
        self.btn_relink.hide()
        self.btn_delete = QPushButton(tr("노트 삭제"), right)        # §3.4 — 지운 노트에서 되살림(K10)
        self.btn_delete.setObjectName("polynote_delete")
        self.btn_delete.setAutoDefault(False)
        self.btn_delete.setEnabled(False)
        rh.addStretch(1)
        rh.addWidget(self.btn_relink)
        rh.addWidget(self.btn_delete)
        rh.addWidget(self.btn_open)
        self.head = QWidget(right)                       # 머리 줄 — 전체 화면에서 숨김(§12.4)
        self.head.setLayout(rh)
        rh.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(self.head)
        self.host = NoteHost(right)
        from viewer.notes.pane import NotePane
        self.host.status_cb = lambda text: self.status.showMessage(str(text), NotePane.STATUS_MS)
        rv.addWidget(self.host.search_tabs, 1)
        self.split.setSizes([260, 260, 760])
        from viewer.notes.pane import NotesController
        self.ctl = NotesController(self.host)
        self.ctl.attach()
        self.host.search_tabs.setCurrentWidget(self.ctl.pane)
        self.ctl.pane.set_doc(None)
        self._nav = _EdgeNav(self)
        self.ctl.pane.editor.installEventFilter(self._nav)
        self.ctl.pane.editor.viewport().installEventFilter(self._nav)
        # 신호
        self.tabs.currentChanged.connect(lambda _i: self.refresh_left())
        self.lst_days.currentItemChanged.connect(lambda it, _p: self._left_picked(it))
        self.lst_projects.currentItemChanged.connect(lambda it, _p: self._left_picked(it))
        self.lst_files.currentItemChanged.connect(lambda it, _p: self._pick_path(it.data(Qt.ItemDataRole.UserRole) if it else None))
        self.lst_mid.currentItemChanged.connect(lambda it, _p: self._mid_picked(it))
        self.lst_days.verticalScrollBar().valueChanged.connect(self._days_more)
        self.lst_files.verticalScrollBar().valueChanged.connect(self._files_more)
        self.lst_trash.currentItemChanged.connect(lambda it, _p: self._pick_path(None))
        self.btn_restore.clicked.connect(self.restore_note)
        self.btn_delete.clicked.connect(self.delete_note)
        self.btn_relink.clicked.connect(self.relink)
        self.cmb_order.currentIndexChanged.connect(lambda _i: self.refresh_left())
        self.btn_open.clicked.connect(self.open_original)
        self.btn_proj_new.clicked.connect(self.project_new)
        self.btn_proj_edit.clicked.connect(self.project_edit)
        self.btn_proj_del.clicked.connect(self.project_delete)
        self._find_timer = QTimer(self)
        self._find_timer.setSingleShot(True)
        self._find_timer.setInterval(250)
        self._find_timer.timeout.connect(self.run_find)
        self.ed_find.textChanged.connect(lambda _t: self._find_timer.start())
        # 전체 화면(§12.4) — F5 켜고 끔, Esc 는 켜져 있을 때만
        from PyQt6.QtGui import QShortcut, QKeySequence
        self._full = None
        self.sc_full = QShortcut(QKeySequence(Qt.Key.Key_F5), self)
        self.sc_full.setContext(Qt.ShortcutContext.WindowShortcut)
        self.sc_full.activated.connect(self.toggle_full)
        self.sc_full_esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self.sc_full_esc.setContext(Qt.ShortcutContext.WindowShortcut)
        self.sc_full_esc.setEnabled(False)
        self.sc_full_esc.activated.connect(lambda: self.set_full(False))
        # 전체 화면 확대·축소(§12.4) — 보기 배율만, 전체 화면 배율은 polynote.json 에 기억
        self._full_zoom = load_full_zoom()
        self._zoom = load_zoom()                         # 261211-84: 보통 창 배율도 기억
        self.sc_zoom = []
        for key, f in ((QKeySequence.StandardKey.ZoomIn, ZOOM_STEP), ("Ctrl+=", ZOOM_STEP),
                       (QKeySequence.StandardKey.ZoomOut, 1 / ZOOM_STEP)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(lambda f=f: self.zoom_by(f))
            self.sc_zoom.append(sc)
        # 261211-84(§12.4·디자인 SOT §2.25, 사용자 지시): 창 아래 오른쪽 — 본 뷰어와 같은 [확대]·[원래 크기]·[축소]
        from PyQt6.QtCore import QSize
        from viewer.widgets.icons import set_button_icon
        self.zoom_btns = []
        for icon, name, f in (("zoom_in", tr("확대"), ZOOM_STEP), ("zoom_reset", tr("원래 크기"), 0), ("zoom_out", tr("축소"), 1 / ZOOM_STEP)):
            b = QToolButton(self.status)
            b.setIconSize(QSize(14, 14))
            b.setMinimumSize(22, 22)
            set_button_icon(b, icon)
            b.setObjectName("polynote_zoom_" + icon)
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)    # 편집기 포커스를 빼앗지 않는다
            b.setToolTip(name + "\n" + tr("노트 글 보기 배율 — 저장되는 글은 그대로"))
            b.clicked.connect(lambda _=False, f=f: self.set_zoom(1.0) if not f else self.zoom_by(f))
            self.status.addPermanentWidget(b)
            self.zoom_btns.append(b)
        self.btn_hist = self.ctl.pane.history.detach_toggle()      # 261211-84(§10·§12): 이력 단추는 맨 아래 줄 왼쪽
        self.bottom.layout().insertWidget(0, self.btn_hist)
        self.ctl.pane.editor.set_view_zoom(self._zoom)
        self.btn_open.setToolTip(tr("본 뷰어에서 이 PDF 를 엽니다") + " · " + tr("F5 전체 화면"))
        self.lbl_mid.setText(tr("읽는 중…"))
        self.refresh_left()

    # ── 배경 줄 ──
    def _bg(self, job, done):
        gen = self._gen

        def cb(r, g=gen):
            if g != self._gen or isinstance(r, Exception):
                if isinstance(r, Exception):
                    _log("list failed: %s" % type(r).__name__)
                return
            done(r)
        self.ctl.queue.submit(lambda: job(self.ctl._store()), cb)

    def _rh_on(self) -> bool:
        v = self.host._prefs.get("read_history")
        return bool(v.get("on")) if isinstance(v, dict) else False

    # ── 왼쪽 ──
    def refresh_left(self) -> None:
        self._gen += 1
        i = self.tabs.currentIndex()
        self.mid.setVisible(i not in (2, 3))
        if i == 0:
            self._day_off, self._day_end = 0, False
            self.lst_days.clear()
            self._load_days()
        elif i == 1:
            self._bg(lambda st: [(p, len(st.docs_in_project(p["project_id"]))) for p in st.list_projects()], self._got_projects)
        elif i == 2:
            self._file_off, self._file_end = 0, False
            self.lst_files.clear()
            self._load_files()
        else:
            self._bg(lambda st: st.mark_missing(st.trash()), self._got_trash)

    def _load_days(self) -> None:
        from viewer.notes import const
        if self._day_end:
            return
        off, rh = self._day_off, self._rh_on()

        def job(st):
            got = st.list_days(const.NOTE_LIST_PAGE, off)
            days = dict(got)
            if rh and off == 0:
                for d in seen_days(const.NOTE_LIST_PAGE):
                    days.setdefault(d, 0)
            return sorted(days.items(), reverse=True), len(got)
        self._bg(job, lambda r: self._got_days(r[0], r[1]))

    def _got_days(self, rows, n_db=None) -> None:
        """`n_db` = 이번 쪽에서 DB 가 준 날 수 — 다음 쪽 OFFSET 은 이것만 더한다(K11: 오늘·열람 이력 날을 섞어 세어 날을 건너뛰었다)."""
        from viewer.notes import const
        from viewer.notes.store import day_of
        if n_db is None:
            n_db = len(rows)
        today = day_of(time.time())
        have = {self.lst_days.item(k).data(Qt.ItemDataRole.UserRole) for k in range(self.lst_days.count())}
        if self._day_off == 0 and today not in have and not any(d == today for d, _n in rows):
            rows = [(today, 0)] + list(rows)                # 오늘을 맨 위로(§12.3)
        for d, n in rows:
            if d in have:
                continue
            it = QListWidgetItem("%s  (%d)" % (d, n) if n else d)
            it.setData(Qt.ItemDataRole.UserRole, d)
            self.lst_days.addItem(it)
        self._day_off += n_db
        self._day_end = n_db < const.NOTE_LIST_PAGE
        if self.lbl_mid.text() == tr("읽는 중…"):
            self.lbl_mid.setText("")
        if self.lst_days.currentRow() < 0 and self.lst_days.count():
            self.lst_days.setCurrentRow(0)

    def _days_more(self, v) -> None:
        sb = self.lst_days.verticalScrollBar()
        if v >= sb.maximum() > 0:
            self._load_days()

    def _got_projects(self, rows) -> None:
        self.lst_projects.clear()
        for p, n in rows:
            first = re.sub(r"<[^>]+>", " ", p.get("desc_html") or "").split()
            it = QListWidgetItem("%s  (%d)" % (p["name"], n) + ("\n" + " ".join(first)[:60] if first else ""))
            it.setData(Qt.ItemDataRole.UserRole, p["project_id"])
            it.setData(Qt.ItemDataRole.UserRole + 2, p)
            self.lst_projects.addItem(it)
        if self.lst_projects.count():
            self.lst_projects.setCurrentRow(0)
        else:
            self._fill_mid([], tr("프로젝트가 없습니다 — [새로] 로 만듭니다."))

    def _load_files(self) -> None:
        from viewer.notes import const
        if self._file_end:
            return
        order, off = self.cmb_order.currentData(), self._file_off
        self._bg(lambda st: st.mark_missing(st.noted_docs(order, const.NOTE_LIST_PAGE, off)), self._got_files)

    def _files_more(self, v) -> None:
        sb = self.lst_files.verticalScrollBar()
        if v >= sb.maximum() > 0:
            self._load_files()

    def _got_files(self, rows) -> None:
        """파일명 탭 — 쪽마다 덧붙인다(K11: 종전엔 첫 쪽 NOTE_LIST_PAGE 개만 읽었다)."""
        from viewer.notes import const
        first = self._file_off == 0
        if first:
            self.lst_files.clear()
        for r in rows:
            self.lst_files.addItem(self._doc_item(r))
        self._file_off += len(rows)
        self._file_end = len(rows) < const.NOTE_LIST_PAGE
        if first and self.lst_files.count():
            self.lst_files.setCurrentRow(0)

    def _doc_item(self, r) -> QListWidgetItem:
        """목록 한 줄 — 원본이 없으면 '원본 없음' 을 붙이고 흐리게(§3.4)."""
        miss = bool(r.get("missing"))
        it = QListWidgetItem("%s — %s" % (r["name"], tr("원본 없음")) if miss else r["name"])
        it.setData(Qt.ItemDataRole.UserRole, r["path"])
        it.setData(MISSING_ROLE, miss)
        it.setData(DOC_ROLE, r.get("doc_id"))
        it.setToolTip(r["path"])
        if miss:
            it.setForeground(self.palette().placeholderText())
        return it

    def _got_trash(self, rows) -> None:
        self.lst_trash.clear()
        for r in rows:
            day = time.strftime("%Y-%m-%d", time.localtime(float(r.get("at") or 0)))
            it = QListWidgetItem("%s  (%s)" % (r["name"], day))
            it.setData(Qt.ItemDataRole.UserRole, r["path"])
            it.setData(NOTE_ROLE, r["note_id"])
            it.setToolTip(r["path"])
            self.lst_trash.addItem(it)
        self.btn_restore.setEnabled(self.lst_trash.count() > 0)
        if self.lst_trash.count():
            self.lst_trash.setCurrentRow(0)

    def _left_picked(self, it) -> None:
        if it is None:
            return
        key = it.data(Qt.ItemDataRole.UserRole)
        if self.tabs.currentIndex() == 0:
            rh = self._rh_on()

            def job(st, d=key):
                rows = st.mark_missing(st.docs_on_day(d))
                seen = []
                if rh:
                    have = {os.path.normcase(r["path"]) for r in rows}
                    seen = [p for p in seen_files(d) if os.path.normcase(p) not in have]
                return rows, seen
            self._bg(job, lambda r, d=key: self._fill_mid(r[0], d, r[1]))
        else:
            self._bg(lambda st, p=key: st.mark_missing(st.docs_in_project(p)), lambda r, t=it.text().split("\n")[0]: self._fill_mid(r, t))

    def _fill_mid(self, rows, title, seen=(), more=False) -> None:
        self.lbl_mid.setText(str(title or ""))
        self.lst_mid.clear()
        for r in rows:
            self.lst_mid.addItem(self._doc_item(r))
        for p in seen:
            it = QListWidgetItem("%s — %s" % (Path(p).name, tr("본 기록만")))
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setData(SEEN_ROLE, True)
            it.setToolTip(p)
            f = it.font(); f.setItalic(True); it.setFont(f)
            it.setForeground(self.palette().placeholderText())
            self.lst_mid.addItem(it)
        if more:                                          # §13.1 — 결과가 NOTE_SEARCH_MAX 를 넘음
            it = QListWidgetItem(tr("더 보기"))
            it.setData(MORE_ROLE, True)
            f = it.font(); f.setBold(True); it.setFont(f)
            self.lst_mid.addItem(it)
        if self.lst_mid.count() and not self.lst_mid.item(0).data(MORE_ROLE):
            self.lst_mid.setCurrentRow(0)
        else:
            self._pick_path(None)

    def _mid_picked(self, it) -> None:
        if it is not None and it.data(MORE_ROLE):
            self.find_more()
            return
        self._pick_path(it.data(Qt.ItemDataRole.UserRole) if it else None)

    # ── 찾기 ──
    def run_find(self) -> None:
        q = self.ed_find.text().strip()
        if not q:
            self.refresh_left()
            return
        from viewer.notes import const
        self._gen += 1
        self.mid.setVisible(True)
        if not getattr(self, "_find_keep", False):
            self._find_lim = const.NOTE_SEARCH_MAX
        self._find_keep = False
        lim = self._find_lim

        def done(r, q=q, lim=lim):
            more = len(r) > lim
            r = r[:lim]
            title = (tr("찾기: {q} — {n}개 넘음").format(q=q, n=len(r)) if more
                     else tr("찾기: {q} — {n}개").format(q=q, n=len(r)))
            self._fill_mid(r, title, more=more)
        self._bg(lambda st: st.mark_missing(st.search(q, lim + 1)), done)

    def find_more(self) -> None:
        """찾기 '더 보기' — 상한을 NOTE_SEARCH_MAX 만큼 늘려 다시 찾는다(§13.1, 261211-67 K10)."""
        from viewer.notes import const
        self._find_lim += const.NOTE_SEARCH_MAX
        self._find_keep = True
        QTimer.singleShot(0, self.run_find)               # 목록을 지우는 일은 지금 신호 밖에서

    # ── 오른쪽 ──
    def _pick_path(self, path) -> None:
        self.host.cur_path = str(path) if path else None
        self.btn_open.setEnabled(bool(path))
        it = self.current_list().currentItem() if path else None
        miss = bool(it is not None and it.data(MISSING_ROLE) and
                    os.path.normcase(str(it.data(Qt.ItemDataRole.UserRole) or "")) == os.path.normcase(str(path)))
        self._cur_doc = it.data(DOC_ROLE) if (it is not None and miss) else None
        self.btn_relink.setVisible(miss)
        self.btn_delete.setEnabled(bool(path))
        self.ctl.doc_changed()

    def current_list(self):
        if self.ed_find.text().strip():
            return self.lst_mid
        return {2: self.lst_files, 3: self.lst_trash}.get(self.tabs.currentIndex(), self.lst_mid)

    def step_file(self, step: int) -> bool:
        """끝·처음에서 한 번 더 → 묻고 다음·앞 파일(§12.4, 입력 장치 SOT §2.4 의 묻는 창 — '다시 묻지 않기' 없음)."""
        if not self.host._prefs.get("cross_file_nav", True):
            return False
        lst = self.current_list()
        row = lst.currentRow() + step
        if row < 0 or row >= lst.count():
            return False
        q = tr("다음 파일로 넘어갈까요?") if step > 0 else tr("앞 파일로 넘어갈까요?")
        if QMessageBox.question(self, APP_TITLE, q + "\n" + lst.item(row).text()) != QMessageBox.StandardButton.Yes:
            return True
        lst.setCurrentRow(row)
        return True

    def open_original(self) -> None:
        p = self.host.cur_path
        if not p:
            return
        if not Path(p).exists():
            self.ctl.pane.notice(tr("원본 파일을 찾지 못했습니다: {path}").format(path=p), keep=True)
            return
        self.host.open_pdf(p)

    def open_path(self, path: str) -> None:
        """단일 실행 말 `open <경로>`·`--note <경로>` — 파일명 탭에서 그 파일(없으면 그 파일 노트를 바로)."""
        if not path:
            return
        self.ed_find.blockSignals(True); self.ed_find.clear(); self.ed_find.blockSignals(False)
        self.tabs.setCurrentIndex(2)
        for k in range(self.lst_files.count()):
            if os.path.normcase(self.lst_files.item(k).data(Qt.ItemDataRole.UserRole) or "") == os.path.normcase(path):
                self.lst_files.setCurrentRow(k)
                return
        self._pick_path(path)

    # ── 노트 지우기·되살리기 (§3.4, 261211-67 K10) ──
    def delete_note(self) -> None:
        path = self.host.cur_path
        if not path:
            return
        if QMessageBox.question(self, tr("노트 삭제"),
                                tr("이 노트를 지울까요? {n}일 동안 '지운 노트' 에서 되살릴 수 있습니다.").format(n=_trash_days())
                                + "\n" + Path(path).name) != QMessageBox.StandardButton.Yes:
            return
        self.ctl.save_now()                              # 같은 배경 줄 — 저장 다음에 지운다

        def job(st, p=path):
            d = st.find_doc(p)
            n = st.note_for_doc(d["doc_id"]) if d else None
            if n is None:
                return False
            st.delete_note(n["note_id"])
            return True
        self._bg(job, self._after_trash)

    def restore_note(self) -> None:
        it = self.lst_trash.currentItem()
        if it is None:
            return
        nid = it.data(NOTE_ROLE)

        def done(ok):
            if not ok:
                QMessageBox.information(self, tr("되살리기"), tr("이 파일에 다른 노트가 있어 되살리지 못했습니다."))
            self.refresh_left()
        self._bg(lambda st: st.restore_note(nid), done)

    def _after_trash(self, ok) -> None:
        self.ctl._dirty = False
        self.ctl._loaded_for = None
        self.ctl.pane.editor.load_html("")
        self.refresh_left()

    # ── 원본 다시 잇기 (§4.4, 261211-67 K10) ──
    def relink(self) -> None:
        old, did = self.host.cur_path, getattr(self, "_cur_doc", None)
        if not old or not did:
            return
        f, _ = QFileDialog.getOpenFileName(self, tr("원본 다시 잇기"), str(Path(old).parent) if Path(old).parent.exists() else "",
                                           "PDF (*.pdf)")
        if not f:
            return

        def check(st):
            from viewer.file_fp import fingerprint
            fp = fingerprint(f)
            return {"fp": fp, "same": bool(fp) and fp == st.doc_fp(did)}

        def got(r):
            if not r["same"] and QMessageBox.question(
                    self, tr("원본 다시 잇기"), tr("내용이 다른 파일입니다. 그래도 이을까요?") + "\n" + Path(f).name) \
                    != QMessageBox.StandardButton.Yes:
                return
            self.ctl.save_now()
            self._bg(lambda st: st.relink_doc(did, f, r["fp"]), lambda ok: self._relinked(ok, f))
        self._bg(check, got)

    def _relinked(self, ok, path) -> None:
        if not ok:
            QMessageBox.information(self, tr("원본 다시 잇기"), tr("고른 파일에 이미 다른 노트가 있어 잇지 못했습니다."))
            return
        self.refresh_left()
        self.btn_relink.hide()
        self._pick_path(path)

    # ── 프로젝트 [새로]·[고치기]·[지우기] ──
    def _cur_project(self):
        it = self.lst_projects.currentItem()
        return it.data(Qt.ItemDataRole.UserRole + 2) if it else None

    def project_new(self) -> None:
        name, ok = QInputDialog.getText(self, tr("새 프로젝트"), tr("프로젝트 이름"))
        if ok and name.strip():
            self._bg(lambda st: st.add_project(name), lambda _r: self.refresh_left())

    def project_edit(self) -> None:
        p = self._cur_project()
        if not p:
            return
        name, ok = QInputDialog.getText(self, tr("프로젝트 고치기"), tr("프로젝트 이름"), text=p["name"])
        if not ok:
            return
        desc, ok = QInputDialog.getMultiLineText(self, tr("프로젝트 고치기"), tr("주요 내용"),
                                                 re.sub(r"<[^>]+>", "", p.get("desc_html") or ""))
        if not ok:
            return
        from html import escape

        def job(st):
            st.update_project(p["project_id"], name=name, desc_html="<p>%s</p>" % escape(desc).replace("\n", "<br>"))
        self._bg(job, lambda _r: self.refresh_left())

    def project_delete(self) -> None:
        p = self._cur_project()
        if not p:
            return
        from viewer.notes.head import confirm_delete_project

        def got(n):
            if confirm_delete_project(self, p["name"], n):
                self._bg(lambda st: st.delete_project(p["project_id"]), lambda _r: self.refresh_left())
        self._bg(lambda st: st.project_note_count(p["project_id"]), got)

    # ── 묶음 내보내기 (§12.5) ──
    def _batch_paths(self) -> list:
        lst = self.current_list()
        sel = [it for it in lst.selectedItems() if not it.data(SEEN_ROLE)]
        if len(sel) < 2:
            sel = [lst.item(k) for k in range(lst.count()) if not lst.item(k).data(SEEN_ROLE)]
        return [it.data(Qt.ItemDataRole.UserRole) for it in sel
                if it is not None and not it.data(MORE_ROLE) and it.data(Qt.ItemDataRole.UserRole)]

    def _batch_name(self) -> str:
        i = self.tabs.currentIndex()
        if self.ed_find.text().strip():
            return tr("찾기")
        if i == 0 and self.lst_days.currentItem():
            return self.lst_days.currentItem().data(Qt.ItemDataRole.UserRole)
        if i == 1 and self._cur_project():
            return self._cur_project()["name"]
        return tr("노트")

    def batch_export(self, fmt: str, folder: str = None) -> None:
        paths = self._batch_paths()
        if not paths:
            return
        from viewer.notes import export
        edir = str((self.host._prefs.get("notes") or {}).get("export_dir") or "")
        if folder is None:
            if edir and Path(edir).is_dir():
                folder = edir
            else:
                folder = QFileDialog.getExistingDirectory(self, tr("묶음 내보내기 폴더"))
                if not folder:
                    return
        self.ctl.save_now()
        name = re.sub(r'[\\/:*?"<>|]+', "_", self._batch_name())
        tags = {p: list(self.host.bookmark_tree._tags.get(p) or []) for p in paths}
        sty = self.ctl.styles()                           # §6.1.1(261211-77)

        def job(st):
            bs = [export.bundle(st, p, tags.get(p), sty) for p in paths]
            dst = export.out_path(str(Path(folder) / (name + ".pdf")), fmt, folder)
            if fmt == "pdf":
                html, imgs = export.compose_many(bs)
                export.write_pdf(html, imgs, dst, name)
                return {"dst": str(dst), "done": True}
            return {"dst": str(dst), "items": export.items_many(bs)}

        def done(r):
            if r.get("done"):
                self.ctl.exp._finished(r["dst"])
            else:
                self.ctl.exp._run_child(fmt, r["dst"], r["items"])
        self.ctl.queue.submit(lambda: job(self.ctl._store()),
                              lambda r: done(r) if not isinstance(r, Exception) else self.ctl.pane.notice(
                                  tr("내보내지 못했습니다(까닭은 error.log)."), keep=True))

    # ── 전체 화면(§12.4) ──
    def is_full(self) -> bool:
        return self._full is not None

    def toggle_full(self) -> None:
        self.set_full(not self.is_full())

    def set_full(self, on: bool) -> None:
        """노트 본문만 전체 화면으로(F5) — 왼쪽·가운데·머리 줄·노트 머리를 숨김, 끄면 전 창 모양·칸 너비로."""
        if bool(on) == self.is_full():
            return
        left, mid = self.split.widget(0), self.split.widget(1)
        if on:
            self._full = {"max": self.isMaximized(), "sizes": self.split.sizes(), "margins": self.layout().contentsMargins(),
                          "geom": self.geometry()}
            for w in (left, mid, self.head):
                w.hide()
            self.layout().setContentsMargins(0, 0, 0, 0)
            self.ctl.pane.set_focus_mode(True)
            self.showFullScreen()
            self.set_zoom(self._full_zoom)
            self.ctl.pane.editor.setFocus()
        else:
            st, self._full = self._full, None
            for w in (left, mid, self.head):
                w.show()
            self.layout().setContentsMargins(st["margins"])
            self.ctl.pane.set_focus_mode(False)
            self.ctl.pane.editor.set_view_zoom(self._zoom)   # 261211-84: 보통 창은 그 창의 배율(종전 늘 100%)
            save_full_zoom(self._full_zoom)
            if st["max"]:
                self.showMaximized()
            else:
                self.showNormal()
                self.setGeometry(st["geom"])                 # 전 크기·자리(플랫폼이 되살리지 않을 때도)
            self.split.setSizes(st["sizes"])
            QTimer.singleShot(0, lambda s=st["sizes"]: self.split.setSizes(s))
        self.sc_full_esc.setEnabled(self.is_full())

    def zoom_by(self, f: float) -> None:
        self.set_zoom(self.ctl.pane.editor.view_zoom() * f)

    def set_zoom(self, f: float) -> None:
        """보기 배율(§12.4) — 보통 창·전체 화면이 따로 기억(`polynote.json` 의 `zoom`·`full_zoom`)."""
        z = self.ctl.pane.editor.set_view_zoom(f)
        if self.is_full():
            self._full_zoom = z
        else:
            self._zoom = z

    def closeEvent(self, ev) -> None:
        """업데이트·닫기 — 쓰던 노트를 배경 줄로 저장하고 NOTE_EXIT_FLUSH_S 안에 비운 뒤 끝난다(§12.1)."""
        save_zooms(zoom=self._zoom, full_zoom=self._full_zoom)      # 261211-84: 두 배율 함께
        try:
            self.ctl.shutdown()
        except Exception:
            _log("shutdown failed")
        super().closeEvent(ev)


def run(app, server_name: str, path: str = "") -> int:
    """`main.py --note [경로]` — PolyNote 창 하나. 이미 떠 있으면 그 창에 말을 보내고 끝난다."""
    from viewer.bizcard.standalone import _single_instance      # 같은 틀(QLocalServer) — 말 꼴만 이 모듈 것
    box = {}

    def show_front():
        w = box.get("win")
        if w is not None:
            if w.isMinimized():
                w.showNormal()
            w.show(); w.raise_(); w.activateWindow()

    def on_msg(data):
        k, p = parse_msg(data)
        if not k:
            return
        show_front()
        if k == "open" and box.get("win") is not None:
            box["win"].open_path(p)

    srv = _single_instance(server_name, show_front, msg=open_msg(path) if path else show_msg(), on_msg=on_msg)
    if srv is None:
        return 0
    win = NoteAppWindow()
    box["win"] = win
    box["srv"] = srv
    app.setQuitOnLastWindowClosed(True)
    win.show()
    if path:
        QTimer.singleShot(0, lambda: win.open_path(path))
    return app.exec()
