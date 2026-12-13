# -*- coding: utf-8 -*-
"""노트 동기화 차례·환경설정 단추 (노트 SOT §14.1·§14.4 의 5·§14.6, 261211-57 P6).

`notes.sync` 를 켰을 때만 컨트롤러가 이 모듈을 들여온다. 차례: 켠 뒤 `NOTE_SYNC_START_S` 초 뒤 한 번, 저장 뒤 `NOTE_SYNC_DEBOUNCE_S`,
그 밖 `NOTE_SYNC_EVERY_S` 마다. 일은 배경 스레드 하나(`sync.run_once` — 자기 연결·`notes_sync.lock`), 메인은 결과만 받는다.
연결이 없으면 조용히 다음 차례(노트창 머리의 작은 상태 글만).
"""
from __future__ import annotations

import threading

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QMessageBox

from viewer.i18n import tr
from viewer.notes import const


def _log(msg: str) -> None:
    try:
        from viewer import settings_store
        settings_store._log_error("[notes-sync] " + msg)
    except Exception:
        pass


class SyncScheduler(QObject):
    done = pyqtSignal(object)

    def __init__(self, ctl, start_s: float = None):
        super().__init__()
        self.ctl = ctl
        self.running = False
        self.last = None                                  # 마지막 결과(검사·상태 글)
        self._again = False
        self._asked_client = False
        self.done.connect(self._done)
        self.t_start = self._timer(const.NOTE_SYNC_START_S if start_s is None else start_s, single=True)
        self.t_save = self._timer(const.NOTE_SYNC_DEBOUNCE_S, single=True)
        self.t_every = self._timer(const.NOTE_SYNC_EVERY_S, single=False)
        self.t_start.start()
        self.t_every.start()

    def _timer(self, sec, single):
        t = QTimer(self)
        t.setSingleShot(single)
        t.setInterval(int(sec * 1000))
        t.timeout.connect(self.run)
        return t

    def saved(self) -> None:
        """노트를 저장했다 — 저장이 멎고 `NOTE_SYNC_DEBOUNCE_S` 뒤에."""
        self.t_save.start()

    def stop(self) -> None:
        for t in (self.t_start, self.t_save, self.t_every):
            t.stop()
        self._again = False                  # 261211-73 K23: 끈 뒤 돌던 차례가 끝나며 다음 차례를 다시 걸지 않게

    def run(self) -> None:
        if self.running:
            self._again = True
            return
        self.running = True
        self._status(tr("동기화 중…"))

        def work():
            from viewer.notes import sync
            try:
                r = sync.run_once()
            except sync.ClientChanged:
                r = {"client_changed": True}
            except Exception as e:                        # noqa: BLE001 — 갈래만 남기고 다음 차례
                _log("run failed: %s" % type(e).__name__)
                r = {"error": type(e).__name__}
            self.done.emit(r)
        threading.Thread(target=work, daemon=True, name="notes-sync").start()

    def _status(self, text: str) -> None:
        p = getattr(self.ctl, "pane", None)
        if p is not None and hasattr(p, "set_sync_status"):
            p.set_sync_status(text)

    def _done(self, r) -> None:
        self.running = False
        self.last = r
        ctl = self.ctl
        if r.get("offline"):
            self._status(tr("동기화: 구글 계정이 연결되지 않음"))
        elif r.get("busy"):
            self._status(tr("동기화: 다른 창이 동기화 중"))
        elif r.get("error"):
            self._status(tr("동기화: 이번 차례 실패(다음 차례에 다시)"))
        elif r.get("client_changed"):
            self._status(tr("동기화: 멈춤 — 다른 구글 클라이언트"))
            if not self._asked_client:
                self._asked_client = True
                QTimer.singleShot(0, self._ask_client)
        else:
            self._status(tr("동기화: 받기 {down} · 올리기 {up}").format(down=r.get("down", 0), up=r.get("up", 0)))
            changed = set(r.get("changed") or [])
            if ctl.pane is not None and getattr(ctl, "_doc_id", None) in changed and not ctl._dirty:
                ctl._loaded_for = None                    # 열린 노트가 다른 PC 판으로 바뀜 — 다시 읽기(쓰던 글이 없을 때만)
                ctl.doc_changed()
                if r.get("conflict"):
                    ctl.pane.notice(tr("다른 PC 에서 고친 판이 이력에 있습니다 — 하단 이력에서 비교하세요."), keep=True)
        if self._again:
            self._again = False
            self.t_save.start()

    def _ask_client(self) -> None:
        """§14.2 ★ 위험 — 묻고 나서만 전부 올린다."""
        parent = getattr(self.ctl, "pane", None)
        b = QMessageBox.question(parent, tr("노트 동기화"), tr(
            "이 컴퓨터는 노트를 동기화한 적이 있는데 드라이브 앱 폴더가 비어 있습니다 — 다른 구글 클라이언트(ID)로 연결된 것 같습니다.\n"
            "예전 앱 폴더의 노트는 이 클라이언트에서 보이지 않습니다. 이 컴퓨터의 노트를 새 앱 폴더에 전부 올릴까요?"))
        if b != QMessageBox.StandardButton.Yes:
            return
        from viewer.notes import sync
        self.ctl.queue.submit(lambda: sync.accept_new_client(self.ctl._store()), lambda _r: self.run())


class _Done(QObject):
    sig = pyqtSignal()


def run_waiting(fn, tick=None, tick_ms: int = 50):
    """fn() 을 데몬 스레드로 돌리고 메인은 지역 이벤트 루프로 기다린다(processEvents 반복 없이 — 응답성 SOT §6).
    tick() 은 기다리는 동안 tick_ms 마다(진행 창 갱신). 반환 (결과, 예외)."""
    from PyQt6.QtCore import QEventLoop
    box = {}
    done = _Done()
    loop = QEventLoop()
    done.sig.connect(loop.quit)

    def work():
        try:
            box["r"] = fn()
        except BaseException as e:                         # noqa: BLE001 — 부르는 쪽에 넘긴다
            box["e"] = e
        box["done"] = True
        done.sig.emit()
    t = None
    if tick is not None:
        t = QTimer()
        t.setInterval(tick_ms)
        t.timeout.connect(tick)
        t.start()
    threading.Thread(target=work, daemon=True, name="notes-wait").start()
    if not box.get("done"):
        loop.exec()
    if t is not None:
        t.stop()
    return box.get("r"), box.get("e")


# ── 환경설정 단추 (§14.1·§14.6) — 대화상자 쪽에서 부른다 ──
def client_notice() -> str:
    """§14.2 ★ 위험 — 연결 창의 한 줄(261211-67 K13): 앱 폴더는 클라이언트마다 따로, 바꾸기 전에 zip 백업."""
    return tr("드라이브의 앱 폴더는 구글 클라이언트 ID 마다 따로입니다 — ID 를 바꾸면 전에 올린 노트가 보이지 않으니, "
              "바꾸기 전에 [이 PC 노트 zip 으로 내보내기] 로 백업하세요.")


_HELP = []          # 열어 둔 안내 창(하나만)


def show_help(parent) -> None:
    """[안내 보기] — 콘솔 준비 차례(켤 API = Google Drive API, 범위 drive.appdata) 글 창, 명함 [도움말] 과 같은 조각(261211-85)."""
    from viewer.widgets.google_help import NoteGoogleHelpDialog
    from PyQt6 import sip
    d = _HELP[0] if _HELP and not sip.isdeleted(_HELP[0]) else None
    if d is None:
        d = NoteGoogleHelpDialog(parent)
        _HELP[:] = [d]
    d.show()
    d.raise_()
    d.activateWindow()


class ClientDialog:
    """[구글 계정 연결] 의 첫 창 — 클라이언트 ID·보안 비밀(261211-85, 노트 SOT §14.2 '연결 안내').
    **누를 때마다** 지금 값을 채워 띄운다 — 종전엔 ID 가 있으면 묻지 않아, 한 번 잘못 넣으면 같은 값으로만 다시 시도했다(사용자 보고).
    ID 는 '….apps.googleusercontent.com' 으로 끝나야 [연결] 이 켜진다. 비밀 칸이 비면 같은 ID 일 때만 저장된 비밀을 그대로 쓴다."""

    def __init__(self, parent):
        from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLabel, QLineEdit, QDialogButtonBox, QPushButton)
        from viewer import gauth
        from viewer.widgets.google_help import CLIENT_SUFFIX
        self._suffix = CLIENT_SUFFIX
        self.old_id, self.old_sec = gauth.shared_client()
        d = self.dlg = QDialog(parent)
        d.setObjectName("note_client_dialog")
        d.setWindowTitle(tr("구글 계정 연결"))
        d.setMinimumWidth(560)
        v = QVBoxLayout(d)
        intro = QLabel(tr("구글 클라우드 콘솔에서 만든 'OAuth 데스크톱 앱' 클라이언트 ID·보안 비밀을 넣습니다. "
                          "켤 API 는 Google Drive API 하나입니다(권한 범위 drive.appdata — 앱 전용 폴더만). "
                          "처음이면 [안내 보기] 의 차례대로 만드세요. 명함 구글 싱크와 같은 값을 함께 씁니다."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        form = QFormLayout()
        self.ed_id = QLineEdit(self.old_id)
        self.ed_id.setObjectName("note_client_id")
        self.ed_id.setPlaceholderText("…" + CLIENT_SUFFIX)
        self.ed_id.setClearButtonEnabled(True)
        self.ed_sec = QLineEdit()
        self.ed_sec.setObjectName("note_client_secret")
        self.ed_sec.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(tr("클라이언트 ID:"), self.ed_id)
        form.addRow(tr("클라이언트 보안 비밀:"), self.ed_sec)
        v.addLayout(form)
        self.warn = QLabel(tr("클라이언트 ID 는 '{suffix}' 로 끝납니다 — 콘솔 '클라이언트' 에서 복사한 값을 그대로 붙여 넣으세요.").format(suffix=CLIENT_SUFFIX))
        self.warn.setObjectName("note_client_warn")
        self.warn.setWordWrap(True)
        from viewer import theme                         # 261211-80 덧(K44): 경고 글 = 디자인 SOT §2.5 '오류 글자' 토큰
        self.warn.setStyleSheet(theme.error_label_style())
        v.addWidget(self.warn)
        risk = QLabel(client_notice())
        risk.setWordWrap(True)
        from viewer.notes.head import muted_style
        risk.setStyleSheet(muted_style())                  # K44: 흐린 보조 글 토큰(입력란 안내 글자)
        v.addWidget(risk)
        bb = QDialogButtonBox(d)
        self.btn_help = QPushButton(tr("안내 보기"))
        self.btn_help.setObjectName("note_client_help")
        self.btn_help.setToolTip(tr("구글 클라우드 콘솔에서 클라이언트 ID 를 만드는 차례"))
        self.btn_ok = QPushButton(tr("연결"))
        self.btn_ok.setObjectName("note_client_ok")
        self.btn_ok.setDefault(True)
        bb.addButton(self.btn_help, QDialogButtonBox.ButtonRole.HelpRole)
        bb.addButton(self.btn_ok, QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(QDialogButtonBox.StandardButton.Cancel)
        self.btn_help.clicked.connect(lambda _c=False: show_help(d))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        v.addWidget(bb)
        self.ed_id.textChanged.connect(self._sync)
        self._sync()

    def _sync(self, *_a) -> None:
        cid = self.ed_id.text().strip()
        ok = cid.endswith(self._suffix) and len(cid) > len(self._suffix)
        self.btn_ok.setEnabled(ok)
        self.warn.setVisible(bool(cid) and not ok)
        same = bool(self.old_sec) and cid == self.old_id
        self.ed_sec.setPlaceholderText(tr("저장됨 — 비우면 그대로") if same else tr("있으면 — 이 컴퓨터에 잠가 저장"))

    def values(self) -> tuple:
        """(id, secret) — 비밀 칸이 비고 ID 가 그대로면 저장된 비밀."""
        cid = self.ed_id.text().strip()
        sec = self.ed_sec.text().strip()
        if not sec and cid == self.old_id:
            sec = self.old_sec
        return cid, sec


def ask_client(parent) -> bool:
    """클라이언트 ID·비밀을 묻는다 — 늘 지금 값을 채워(261211-85). 명함과 함께 보는 자리(`gauth.set_shared_client`)에 저장.
    반환 = 연결을 이어 갈지([연결]). 바뀐 값만 저장한다."""
    from PyQt6.QtWidgets import QDialog
    from viewer import gauth
    c = ClientDialog(parent)
    try:
        if c.dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        cid, sec = c.values()
        if (cid, sec) != (c.old_id, c.old_sec):
            gauth.set_shared_client(cid, sec)
        return bool(cid)
    finally:
        c.dlg.deleteLater()


def connect_account(parent) -> str:
    """[구글 계정 연결] — 루프백 로그인(배경)과 진행 창. 반환 = 연결한 계정 메일('' = 못 함·취소)."""
    from viewer.widgets.progress_dialog import ProgressDialog
    from viewer import gauth
    from viewer.notes import sync
    if not ask_client(parent):
        return ""
    cid, sec = gauth.shared_client()
    dlg = ProgressDialog(tr("브라우저에서 구글 로그인을 마치세요…") + "\n\n" + client_notice(), tr("취소"), 0, 0, parent)
    dlg.setWindowTitle(tr("구글 계정 연결"))
    dlg.setMinimumDuration(0)
    canceled = {"v": False}
    dlg.canceled.connect(lambda: canceled.__setitem__("v", True))
    dlg.show()
    email, err = run_waiting(lambda: sync.auth().login(cid, sec, sync.scopes(), cancel=lambda: canceled["v"]))
    dlg.close()
    dlg.deleteLater()
    if err is not None and str(err) != "cancelled":
        QMessageBox.warning(parent, tr("구글 계정 연결"), tr("연결하지 못했습니다: {why}").format(why=str(err)) + "\n\n"
                            + tr("클라이언트 ID·보안 비밀이 맞는지 확인하세요 — [구글 계정 연결] 을 다시 누르면 지금 값이 채워진 창에서 고칠 수 있습니다."))
    return email or ""


def bg_call(parent, title: str, fn):
    """배경 스레드로 fn() — 진행 창(취소 없음)만 메인에. 반환 (결과, 예외)."""
    from viewer.widgets.progress_dialog import ProgressDialog
    dlg = ProgressDialog(tr("잠시만 기다리세요…"), None, 0, 0, parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumDuration(400)
    r, e = run_waiting(fn)
    dlg.close()
    dlg.deleteLater()
    return r, e


def export_zip_ui(parent) -> None:
    """[이 PC 노트 zip 으로 내보내기] (§14.6)."""
    import time
    from PyQt6.QtWidgets import QFileDialog
    dst, _f = QFileDialog.getSaveFileName(parent, tr("노트 zip 으로 내보내기"),
                                          "notes_%s.zip" % time.strftime("%Y%m%d"), "Zip (*.zip)")
    if not dst:
        return
    from viewer.notes import sync
    from viewer.notes.store import NotesStore

    def job():
        st = NotesStore()
        try:
            return sync.export_zip(st, dst)
        finally:
            st.close()
    r, e = bg_call(parent, tr("노트 zip 으로 내보내기"), job)
    if e is not None:
        _log("zip export: %s" % type(e).__name__)
        QMessageBox.warning(parent, tr("노트 zip"), tr("내보내지 못했습니다(까닭은 error.log)."))
    else:
        QMessageBox.information(parent, tr("노트 zip"), tr("노트를 zip 으로 저장했습니다 — 그림 {n}장.").format(n=r["media"]))


def import_zip_ui(parent, ctl=None) -> None:
    """[노트 zip 불러오기] — 지금 노트를 백업해 두고 zip 의 노트로 바꾼다. 열린 노트 배경 줄은 DB 를 닫은 뒤에(§14.6)."""
    from PyQt6.QtWidgets import QFileDialog
    src, _f = QFileDialog.getOpenFileName(parent, tr("노트 zip 불러오기"), "", "Zip (*.zip)")
    if not src:
        return
    from viewer.notes import sync
    from viewer.notes.store import db_path
    try:
        sync.check_zip(src)
    except sync.ZipRefused as e:
        QMessageBox.warning(parent, tr("노트 zip"), tr("새 판에서 만든 zip 이라 불러오지 않습니다 — 앱을 업데이트하세요.")
                            if str(e) == "newer" else tr("노트 zip 이 아닙니다(꼴이 다름)."))
        return
    if QMessageBox.question(parent, tr("노트 zip 불러오기"), tr(
            "이 컴퓨터의 노트를 zip 의 노트로 바꿉니다. 지금 노트는 노트 폴더의 backup 에 남깁니다.\n"
            "PolyNote 가 떠 있으면 먼저 닫으세요. 계속할까요?")) != QMessageBox.StandardButton.Yes:
        return
    if ctl is not None:
        ctl.save_now()
        if ctl.queue is not None:
            ctl._close_store()
            ctl.queue.flush(const.NOTE_EXIT_FLUSH_S)
    r, e = bg_call(parent, tr("노트 zip 불러오기"), lambda: sync.import_zip(src, db_path()))
    if e is not None:
        _log("zip import: %s" % type(e).__name__)
        QMessageBox.warning(parent, tr("노트 zip"), tr("불러오지 못했습니다(까닭은 error.log)."))
        return
    if ctl is not None and ctl.pane is not None:
        ctl._loaded_for = None
        ctl.doc_changed()
    QMessageBox.information(parent, tr("노트 zip"), tr("노트를 불러왔습니다."))


def wipe_remote_ui(parent) -> None:
    """[드라이브의 노트 지우기] — 따로 확인(§14.1). 이 컴퓨터 노트는 그대로."""
    from viewer.notes import sync
    tr_ = sync.transport()
    if tr_ is None:
        QMessageBox.information(parent, tr("노트 동기화"), tr("구글 계정이 연결되지 않았습니다."))
        return
    if QMessageBox.warning(parent, tr("드라이브의 노트 지우기"), tr(
            "구글 드라이브 앱 폴더의 노트를 모두 지웁니다(다른 PC 에서도 받을 수 없게 됩니다). 이 컴퓨터의 노트는 그대로 남습니다.\n계속할까요?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
        return
    from viewer.notes.store import NotesStore

    def job():
        st = NotesStore()
        try:
            return sync.Syncer(st, tr_).wipe_remote()
        finally:
            st.close()
    r, e = bg_call(parent, tr("드라이브의 노트 지우기"), job)
    if e is not None:
        _log("wipe: %s" % type(e).__name__)
        QMessageBox.warning(parent, tr("노트 동기화"), tr("지우지 못했습니다(까닭은 error.log)."))
    else:
        QMessageBox.information(parent, tr("노트 동기화"), tr("드라이브의 노트 파일 {n}개를 지웠습니다.").format(n=r))
