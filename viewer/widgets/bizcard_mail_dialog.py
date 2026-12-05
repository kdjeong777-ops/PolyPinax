# -*- coding: utf-8 -*-
"""이메일 보내기 창 — 명함 명단에서 받는 사람을 골라 파일을 붙여 Gmail 로 한 통 (명함 SOT §5.34, D34, 261205-13).

왼쪽 = 탭 줄(`전체` + 즐겨찾기 탭)·찾기 칸·명단(메일 있는 명함만, 메일마다 한 줄), 가운데 = 추가·빼기·탭 모두 추가,
오른쪽 = 받는 사람(모두 숨은 참조). [보내기] → 확인 → 배경 `MailSendWorker`(토큰·드라이브 올림·Gmail 보내기 — 응답성 SOT §4).
오류 글에 주소·파일 이름을 싣지 않는다(명함 SOT §2.1 의 3).
"""
from __future__ import annotations

import datetime
import os

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QListWidget,
                             QListWidgetItem, QTabBar, QPlainTextEdit, QProgressBar, QMessageBox, QAbstractItemView,
                             QFormLayout)

from viewer.i18n import tr, tr_noop
from viewer.bizcard import mailsend as MS

ROLE = Qt.ItemDataRole.UserRole + 31          # (명함 id, 메일, 이름)
_KEEP = []

WHY_TEXT = {
    "perm": tr_noop("권한이 없습니다 — 명함 환경설정 '구글 주소록' 에서 'Gmail 로 파일 보내기' 를 켜고 [구글 계정 연결] 을 다시 누르세요."),
    "rate": tr_noop("구글 한도를 넘었습니다 — 잠시 뒤 다시 보내세요."),
    "net": tr_noop("구글에 연결하지 못했습니다 — 인터넷 연결을 확인하세요."),
    "drive": tr_noop("드라이브 권한이 없어 25MB 를 넘는 파일을 보낼 수 없습니다 — 명함 환경설정에서 드라이브를 켜고 다시 연결하세요."),
    "other": tr_noop("구글이 받지 않았습니다({detail})."),
}


def _why_text(why: str, detail: str = "") -> str:
    return tr(WHY_TEXT.get(why, WHY_TEXT["other"])).format(detail=detail or why)


class MailSendWorker(QObject):
    """배경 보내기 — progressed(i, n) · done({'rcpt','attached','links'} 또는 {'error': 갈래, 'detail': HTTP 상태})."""
    progressed = pyqtSignal(int, int)
    done = pyqtSignal(dict)
    finished = pyqtSignal()

    def __init__(self, cid, secret, sender, rcpts, subject, body, files, drive_ok):
        super().__init__()
        self._a = (cid, secret, sender, list(rcpts), subject, body, list(files), bool(drive_ok))

    def run(self):
        from viewer.bizcard import gsync_auth as A
        from viewer.bizcard.gsync_api import Api
        cid, sec, sender, rcpts, subject, body, files, drive_ok = self._a
        try:
            api = Api(lambda: A.access_token(cid, sec))
            res = MS.send(api, sender, rcpts, subject, body, files, drive_ok,
                          progress=lambda i, n: self.progressed.emit(i, n))
        except MS.MailError as e:
            res = {"error": e.why, "detail": e.detail}
        except Exception as e:                        # noqa: BLE001 — 이 PC 에서 난 예외(파일 읽기 등)
            res = {"error": "other", "detail": type(e).__name__}
        self.done.emit(res)
        self.finished.emit()


def _size_text(n: int) -> str:
    return "%.1f MB" % (n / 1_000_000.0) if n >= 100_000 else "%d KB" % max(1, n // 1000)


class MailDialog(QDialog):
    def __init__(self, parent, store, files, sender: str, drive_ok: bool, cid: str = "", secret: str = ""):
        super().__init__(parent)
        self.setWindowTitle(tr("이메일 보내기"))
        self._st = store
        self._files = [str(f) for f in files]
        self._sender = sender or ""
        self._drive_ok = bool(drive_ok)
        self._client = (cid, secret)
        self._worker = None
        self.result_info = None
        self._rows = []                               # 지금 탭의 (명함 id, 메일, 이름, 회사)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        # 왼쪽 — 탭·찾기·명단
        lv = QVBoxLayout()
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.addTab(tr("전체"))
        self.tabs.setTabData(0, None)
        from viewer.bizcard import people as P
        for gid, name in P.fav_groups(store, datetime.date.today().isoformat()):
            i = self.tabs.addTab(name)
            self.tabs.setTabData(i, gid)
        self.tabs.currentChanged.connect(lambda _i: self._fill_left())
        lv.addWidget(self.tabs)
        self.ed_find = QLineEdit()
        self.ed_find.setPlaceholderText(tr("이름·회사·메일로 찾기"))
        self.ed_find.setClearButtonEnabled(True)
        self.ed_find.textChanged.connect(lambda _t: self._show_left())
        lv.addWidget(self.ed_find)
        self.lst_left = QListWidget()
        self.lst_left.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lst_left.itemDoubleClicked.connect(lambda it: self._add([it]))
        lv.addWidget(self.lst_left, 1)
        top.addLayout(lv, 3)
        # 가운데 — 추가·빼기
        mv = QVBoxLayout()
        mv.addStretch(1)
        from viewer.widgets import icons
        self.btn_add = QPushButton(tr("추가"))
        icons.set_button_icon(self.btn_add, "plus")
        self.btn_add.setToolTip(tr("왼쪽에서 고른 사람을 받는 사람에 넣습니다(두 번 눌러도)"))
        self.btn_add.clicked.connect(lambda _c=False: self.add_selected())
        self.btn_del = QPushButton(tr("빼기"))
        icons.set_button_icon(self.btn_del, "close")
        self.btn_del.setToolTip(tr("오른쪽에서 고른 사람을 뺍니다(두 번 눌러도)"))
        self.btn_del.clicked.connect(lambda _c=False: self.remove_selected())
        self.btn_tab_all = QPushButton(tr("탭 모두 추가"))
        self.btn_tab_all.setToolTip(tr("지금 탭(찾기 칸으로 거른 것)의 사람을 모두 넣습니다"))
        self.btn_tab_all.clicked.connect(lambda _c=False: self.add_tab_all())
        for b in (self.btn_add, self.btn_del, self.btn_tab_all):
            mv.addWidget(b)
        mv.addStretch(1)
        top.addLayout(mv)
        # 오른쪽 — 받는 사람
        rv = QVBoxLayout()
        self.lbl_right = QLabel("")
        rv.addWidget(self.lbl_right)
        self.lst_right = QListWidget()
        self.lst_right.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lst_right.itemDoubleClicked.connect(lambda it: self._remove([it]))
        rv.addWidget(self.lst_right, 1)
        top.addLayout(rv, 3)
        v.addLayout(top, 1)
        # 아래 — 계정·제목·본문·첨부
        form = QFormLayout()
        form.addRow(tr("보내는 계정:"), QLabel(self._sender or tr("(알 수 없음)")))
        self.ed_subject = QLineEdit(MS.default_subject(self._files))
        form.addRow(tr("제목:"), self.ed_subject)
        self.ed_body = QPlainTextEdit()
        self.ed_body.setFixedHeight(90)
        form.addRow(tr("본문:"), self.ed_body)
        self.lst_files = QListWidget()
        self.lst_files.setFixedHeight(90)
        form.addRow(tr("첨부:"), self.lst_files)
        v.addLayout(form)
        note = QLabel(tr("받는 사람은 모두 숨은 참조로 한 통 — 서로의 주소가 보이지 않습니다. 보낸 메일은 Gmail 보낸편지함에 남습니다."))
        note.setWordWrap(True)
        v.addWidget(note)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        v.addWidget(self.lbl_status)
        bb = QHBoxLayout()
        bb.addStretch(1)
        self.btn_send = QPushButton(tr("보내기"))
        self.btn_send.setDefault(True)
        self.btn_send.clicked.connect(lambda _c=False: self.send())
        b_close = QPushButton(tr("닫기"))
        b_close.clicked.connect(self.close)
        bb.addWidget(self.btn_send)
        bb.addWidget(b_close)
        v.addLayout(bb)
        self.resize(820, 640)
        self._fill_left()
        self.refresh_files()
        self._update()

    # ── 명단 ──
    def files(self) -> list:
        return list(self._files)

    def _cards(self):
        from viewer.bizcard import people as P
        gid = self.tabs.tabData(self.tabs.currentIndex()) if self.tabs.currentIndex() >= 0 else None
        if gid is None:
            rows = self._st.con.execute("SELECT * FROM cards ORDER BY name, id").fetchall()
            return [self._st._row(r) for r in rows]
        return P.fav_members(self._st, gid)

    def _fill_left(self):
        self._rows = []
        for c in self._cards():
            for em in c.get("emails") or []:
                em = str(em or "").strip()
                if em:
                    self._rows.append((c["id"], em, c.get("name") or "", c.get("company") or ""))
        self._show_left()

    def _show_left(self):
        q = self.ed_find.text().strip().lower()
        self.lst_left.clear()
        for cid, em, name, comp in self._rows:
            if q and q not in ("%s %s %s" % (name, comp, em)).lower():
                continue
            it = QListWidgetItem(("%s · %s  <%s>" % (name, comp, em)) if comp else ("%s  <%s>" % (name, em)))
            it.setData(ROLE, (cid, em, name))
            self.lst_left.addItem(it)

    def recipients(self) -> list:
        return [self.lst_right.item(i).data(ROLE)[1] for i in range(self.lst_right.count())]

    def _add(self, items):
        have = {e.lower() for e in self.recipients()}
        for it in items:
            cid, em, name = it.data(ROLE)
            if em.lower() in have:
                continue
            have.add(em.lower())
            r = QListWidgetItem("%s  <%s>" % (name, em) if name else em)
            r.setData(ROLE, (cid, em, name))
            self.lst_right.addItem(r)
        self._update()

    def _remove(self, items):
        for it in items:
            self.lst_right.takeItem(self.lst_right.row(it))
        self._update()

    def add_selected(self):
        self._add(self.lst_left.selectedItems())

    def remove_selected(self):
        self._remove(self.lst_right.selectedItems())

    def add_tab_all(self):
        self._add([self.lst_left.item(i) for i in range(self.lst_left.count())])

    # ── 첨부 ──
    def refresh_files(self):
        self.lst_files.clear()
        _att, big = MS.split_attach(self._files)
        for f in self._files:
            try:
                n = os.path.getsize(f)
            except OSError:
                n = 0
            t = "%s  (%s)" % (os.path.basename(f), _size_text(n))
            it = QListWidgetItem(t)
            if f in big:
                if self._drive_ok:
                    it.setText(t + "  — " + tr("드라이브 링크"))
                    it.setToolTip(tr("첨부 한도(25MB)를 넘어 구글 드라이브에 올리고 링크를 본문에 넣습니다 — 링크가 있는 누구나 볼 수 있습니다"))
                else:
                    it.setText(t + "  — " + tr("보낼 수 없음(드라이브 권한 없음)"))
            self.lst_files.addItem(it)
        self._big = big

    def _update(self):
        n = self.lst_right.count()
        self.lbl_right.setText(tr("받는 사람(숨은 참조) {n}명").format(n=n))
        self.btn_send.setEnabled(n > 0 and self._worker is None)

    # ── 보내기 ──
    def send(self) -> bool:
        if self._worker is not None:
            return False
        rc = self.recipients()
        if not rc:
            return False
        if len(rc) > MS.MAX_RCPT:
            QMessageBox.information(self, tr("이메일 보내기"),
                                    tr("한 통에 {m}명까지 보낼 수 있습니다(지금 {n}명).").format(m=MS.MAX_RCPT, n=len(rc)))
            return False
        self.refresh_files()
        if self._big and not self._drive_ok:
            QMessageBox.information(self, tr("이메일 보내기"), _why_text("drive"))
            return False
        msg = tr("받는 사람 {n}명(숨은 참조)·첨부 {m}개(드라이브 링크 {k}개)를 보냅니다.").format(
            n=len(rc), m=len(self._files), k=len(self._big))
        if QMessageBox.question(self, tr("이메일 보내기"), msg) != QMessageBox.StandardButton.Yes:
            return False
        from viewer.workers import run_in_thread
        cid, sec = self._client
        w = MailSendWorker(cid, sec, self._sender, rc, self.ed_subject.text().strip(), self.ed_body.toPlainText(),
                           self._files, self._drive_ok)
        self._worker = w
        self.result_info = None
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.lbl_status.setText(tr("보내는 중…"))
        w.progressed.connect(self._progress)
        w.done.connect(self._done)
        self._update()
        run_in_thread(w, _KEEP)
        return True

    def _progress(self, i, n):
        self.bar.setRange(0, max(1, n))
        self.bar.setValue(i)

    def _done(self, res):
        self._worker = None
        self.bar.setVisible(False)
        self.result_info = dict(res)
        if res.get("error"):
            self.lbl_status.setText(_why_text(res["error"], res.get("detail", "")))
        else:
            self.lbl_status.setText(tr("보냈습니다 — {n}명").format(n=res.get("rcpt", 0)))
        self._update()

    def closeEvent(self, ev):
        if self._worker is not None:
            if QMessageBox.question(self, tr("이메일 보내기"),
                                    tr("보내는 중입니다 — 창을 닫아도 보내기는 끝까지 합니다. 닫을까요?")) != QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
        super().closeEvent(ev)
