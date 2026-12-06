# -*- coding: utf-8 -*-
"""이메일 보내기 창 — 명함 명단에서 받는 사람을 골라 파일을 붙여 Gmail 로 한 통 (명함 SOT §5.34, D34, 261205-13).

왼쪽 = 탭 줄(`전체` + 즐겨찾기 탭)·찾기 칸·명단(메일 있는 명함만, 메일마다 한 줄), 가운데 = 추가·빼기·탭 모두 추가,
오른쪽 = 받는 사람(모두 숨은 참조). [보내기] → 확인 → 배경 `MailSendWorker`(토큰·드라이브 올림·Gmail 보내기 — 응답성 SOT §4).
오류 글에 주소·파일 이름을 싣지 않는다(명함 SOT §2.1 의 3).
"""
from __future__ import annotations

import datetime
from viewer.modal_util import run_modal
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
    "perm": tr_noop("권한이 없습니다 — 먼저 구글 클라우드 콘솔(console.cloud.google.com/apis/library/gmail.googleapis.com)에서 'Gmail API' 가 [사용] 인지 확인하고, "
                    "명함 환경설정 '구글 주소록' 에서 'Gmail 로 파일 보내기' 를 켠 뒤 [구글 계정 연결] 을 다시 누르세요([권한 받기] 도 같은 일)."),
    "rate": tr_noop("구글 한도를 넘었습니다 — 잠시 뒤 다시 보내세요."),
    "net": tr_noop("구글에 연결하지 못했습니다 — 인터넷 연결을 확인하세요."),
    "drive": tr_noop("드라이브 권한이 없어 메일 한도({mb}MB, 원본 합 약 {raw}MB)를 넘는 파일을 보낼 수 없습니다 — 명함 환경설정에서 드라이브를 켜고 다시 연결하세요."),
    "drive_off": tr_noop("구글 콘솔에서 Google Drive API 가 켜져 있지 않아 메일 한도({mb}MB, 원본 합 약 {raw}MB)를 넘는 파일을 올리지 못했습니다 — 구글 클라우드 콘솔(console.cloud.google.com/apis/library/drive.googleapis.com)에서 'Google Drive API' 를 [사용] 한 뒤 몇 분 뒤 다시 보내세요."),
    "api_off": tr_noop("구글 콘솔에서 Gmail API 가 켜져 있지 않습니다 — 구글 클라우드 콘솔(console.cloud.google.com/apis/library/gmail.googleapis.com)에서 'Gmail API' 를 [사용] 한 뒤 몇 분 뒤 다시 보내세요."),
    "unknown": tr_noop("보냈는지 확인하지 못했습니다 — Gmail 보낸편지함을 확인한 뒤 필요하면 다시 보내세요."),
    "other": tr_noop("구글이 받지 않았습니다({detail})."),
}


def _why_text(why: str, detail: str = "") -> str:
    """갈래 글 — 끝에 HTTP 상태·구글 reason(값·토큰 없음, 261205-15: '권한 없음' 만으로는 까닭을 알 수 없었다)."""
    if why not in WHY_TEXT or why == "other":
        return tr(WHY_TEXT["other"]).format(detail=detail or why)
    t = tr(WHY_TEXT[why])
    if why in ("drive", "drive_off"):                 # 한도 숫자는 ATTACH_MAX 에서(점검 261205-47 L8, 261205-59)
        mb, raw = MS.limit_mb()                       # 원본 기준도 — 원본 약 18MB 부터 드라이브로 간다(점검 261205-61 M9, 261205-65)
        t = t.format(mb=mb, raw=raw)
    return t + ("  [%s]" % detail if detail and why in ("perm", "api_off", "unknown", "drive", "drive_off") else "")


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


RECENT_TAB = "recent"                         # 탭 자료 — '최근'
MAIL_RECENT_KEY = "mail_recent"               # 명함 DB meta — 최근 보낸 주소(최근 먼저, 주소만)
MAIL_RECENT_MAX = 50


def recent_get(store) -> list:
    try:
        v = store.meta_get(MAIL_RECENT_KEY, []) if store is not None else []
    except Exception:
        return []
    return [str(x) for x in v if x] if isinstance(v, list) else []


def recent_add(store, emails) -> list:
    """보낸 주소를 맨 앞에 — 같은 주소는 한 번(소문자로 견줌), `MAIL_RECENT_MAX` 개까지."""
    out, seen = [], set()
    for e in list(emails or []) + recent_get(store):
        e = str(e or "").strip()
        if e and e.lower() not in seen:
            seen.add(e.lower())
            out.append(e)
    out = out[:MAIL_RECENT_MAX]
    try:
        store.meta_set(MAIL_RECENT_KEY, out)
        store.con.commit()
    except Exception:
        pass
    return out


def ask_drive(parent, head: str, big) -> bool:
    """드라이브 링크로 갈 파일 경고 — 받는 쪽 회사가 구글 드라이브를 막아 두면 링크를 못 연다(261205-22, 사용자 지시).
    [드라이브 링크로 보내기]·[취소](기본 취소 — 모르고 지나치지 않게). 그대로 보내면 True."""
    mb, raw = MS.limit_mb()                         # 문구 숫자는 ATTACH_MAX 에서(점검 261205-47 L8, 261205-59)
    lines = []
    for f in big:
        try:
            n = os.path.getsize(f)
        except OSError:
            n = 0
        lines.append("· %s  (%s)" % (os.path.basename(f), _size_text(n)))
    box = QMessageBox(QMessageBox.Icon.Warning, tr("이메일 보내기"),
                      head + "\n\n" + tr("첨부 한도({mb}MB)를 넘어 아래 파일은 구글 드라이브 링크로 보냅니다:").format(mb=mb)
                      + "\n" + "\n".join(lines),
                      QMessageBox.StandardButton.NoButton, parent)
    box.setInformativeText(tr("받는 쪽 회사가 구글 드라이브를 막아 두었으면 링크를 열 수 없습니다 — "
                              "그럴 땐 [취소] 하고 파일을 나눠(한 통에 원본 합 약 {raw}MB 까지) 여러 번 보내세요.").format(raw=raw)
                           + "\n" + tr("링크가 있는 누구나 이 파일을 볼 수 있습니다."))   # 공개 범위(§5.34 '개인정보', 261205-29)
    go = box.addButton(tr("드라이브 링크로 보내기"), QMessageBox.ButtonRole.AcceptRole)
    no = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no)
    box.setEscapeButton(no)
    run_modal(box)
    return box.clickedButton() is go


def _size_text(n: int) -> str:
    return "%.1f MB" % (n / 1_000_000.0) if n >= 100_000 else "%d KB" % max(1, n // 1000)


class MailDialog(QDialog):
    # 보내기 끝 — 글(보냈음·실패 갈래). 창을 닫은 뒤 끝나도 명함찾기가 받아 아래 줄에 알리고, 미뤄 둔 닫기를 한다(§5.34 '응답성', 261205-29)
    sendEnded = pyqtSignal(str)

    def __init__(self, parent, store, files, sender: str, drive_ok: bool, cid: str = "", secret: str = ""):
        super().__init__(parent)
        self.setWindowTitle(tr("이메일 보내기"))
        self._st = store
        self._files = [str(f) for f in files]
        self._sender = sender or ""
        self._drive_ok = bool(drive_ok)
        self._client = (cid, secret)
        self._worker = None
        self._login = None                            # [권한 받기] 로그인 일꾼(261205-15 덧)
        self._sent = False                           # 보낸 뒤엔 [보내기] 꺼짐 — 같은 창에서 또 보내지 않는다(261205-15)
        self.result_info = None
        self._rows = []                               # 지금 탭의 (명함 id, 메일, 이름, 회사)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        # 왼쪽 — 찾기(맨 위)·탭·명단 (§5.34 '보내기 창', 261205-21)
        lv = QVBoxLayout()
        self.ed_find = QLineEdit()
        self.ed_find.setPlaceholderText(tr("이름·회사·메일로 찾기 — 전체에서"))
        self.ed_find.setClearButtonEnabled(True)
        self.ed_find.textChanged.connect(self._find_changed)
        lv.addWidget(self.ed_find)
        self._tab_before = None                       # 찾기 전에 보던 탭(글을 지우면 돌아감)
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.addTab(tr("전체"))
        self.tabs.setTabData(0, None)
        self.tabs.addTab(tr("최근"))                   # 최근 보낸 주소(명함 DB meta `mail_recent`)
        self.tabs.setTabData(1, RECENT_TAB)
        from viewer.bizcard import people as P
        for gid, name in P.fav_groups(store, datetime.date.today().isoformat()):
            i = self.tabs.addTab(name)
            self.tabs.setTabData(i, gid)
        self.tabs.setCurrentIndex(1 if recent_get(store) else 0)   # 창을 열면 '최근' 먼저(비었으면 '전체')
        self.tabs.currentChanged.connect(lambda _i: self._fill_left())
        lv.addWidget(self.tabs)
        self.lst_left = QListWidget()
        self.lst_left.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        lv.addWidget(self.lst_left, 1)
        top.addLayout(lv, 3)
        # 가운데 — 공용 두 목록 단추(디자인 SOT §4.9)
        from viewer.widgets.transfer_buttons import TransferButtons
        self.transfer = TransferButtons(self, add_tip=tr("왼쪽에서 고른 사람을 받는 사람에 넣습니다(두 번 눌러도)"),
                                        remove_tip=tr("오른쪽에서 고른 사람을 뺍니다(두 번 눌러도)"))
        self.btn_add, self.btn_del = self.transfer.btn_add, self.transfer.btn_remove
        self.btn_tab_all = self.transfer.extra_in(tr("탭 모두 추가"), tr("지금 탭(찾기 칸으로 거른 것)의 사람을 모두 넣습니다"))
        self.btn_add.clicked.connect(lambda _c=False: self.add_selected())
        self.btn_del.clicked.connect(lambda _c=False: self.remove_selected())
        self.btn_tab_all.clicked.connect(lambda _c=False: self.add_tab_all())
        top.addWidget(self.transfer)
        # 오른쪽 — 받는 사람
        rv = QVBoxLayout()
        self.lbl_right = QLabel("")
        rv.addWidget(self.lbl_right)
        self.lst_right = QListWidget()
        self.lst_right.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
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
        self.lbl_status.setTextFormat(Qt.TextFormat.RichText)      # 콘솔 주소는 눌러 브라우저로(§5.34 '권한', 261205-20)
        self.lbl_status.setOpenExternalLinks(True)
        sv = QHBoxLayout()
        sv.addWidget(self.lbl_status, 1)
        self.btn_regrant = QPushButton(tr("권한 받기(다시 연결)"))   # '권한 없음' 일 때만(§5.34 '권한', 261205-15 덧)
        self.btn_regrant.setToolTip(tr("'Gmail 로 파일 보내기' 를 켜고 브라우저에서 구글 로그인을 다시 합니다 — 끝나면 [보내기] 를 다시 누르세요"))
        self.btn_regrant.setVisible(False)
        self.btn_regrant.clicked.connect(lambda _c=False: self.regrant())
        sv.addWidget(self.btn_regrant)
        v.addLayout(sv)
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
        # 창 틀 §4.9.1(261205-26): 두 번 누르기·Enter/Delete·빈 안내·받는 사람은 왼쪽에서 숨김·크기 기억(명함 DB meta `mail_window`)
        _em = lambda it: str((it.data(ROLE) or (None, ""))[1] or "").lower()
        self.transfer.bind(self.lst_left, self.lst_right, self.add_selected, self.remove_selected,
                           tr("받는 사람이 없습니다 — 왼쪽에서 골라 [추가 ›]"), left_key=_em, right_key=_em)
        from viewer.widgets.transfer_buttons import remember_window
        self._win = {"two_list_windows": {"mail": self._st.meta_get("mail_window", {}) or {}}}
        self._win_save = remember_window(self, self._win, "mail")
        self._fill_left()
        self.refresh_files()
        self._update()

    # ── 명단 ──
    def files(self) -> list:
        return list(self._files)

    def _cards(self):
        from viewer.bizcard import people as P
        gid = self.tabs.tabData(self.tabs.currentIndex()) if self.tabs.currentIndex() >= 0 else None
        if gid == RECENT_TAB:
            return []
        if gid is None:
            rows = self._st.con.execute("SELECT * FROM cards ORDER BY name, id").fetchall()
            return [self._st._row(r) for r in rows]
        return P.fav_members(self._st, gid)

    def _fill_left(self):
        self._rows = []
        if self.tabs.tabData(self.tabs.currentIndex()) == RECENT_TAB:   # 최근 보낸 차례 — 그 주소의 명함이 있으면 이름·회사
            who = {}
            for r in self._st.con.execute("SELECT * FROM cards ORDER BY name, id").fetchall():
                c = self._st._row(r)
                for em in (c.get("emails") or []):
                    who.setdefault(str(em or "").strip().lower(), c)
            for em in recent_get(self._st):
                c = who.get(em.lower()) or {}
                self._rows.append((c.get("id"), em, c.get("name") or "", c.get("company") or ""))
            self._show_left()
            return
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
            it = QListWidgetItem(("%s · %s  <%s>" % (name, comp, em)) if comp else (("%s  <%s>" % (name, em)) if name else em))
            it.setData(ROLE, (cid, em, name))
            self.lst_left.addItem(it)

    def _find_changed(self, text):
        """찾기는 '전체' 에서(사용자 지시) — 글을 넣으면 전체 탭으로, 지우면 앞에 보던 탭으로."""
        if text.strip():
            if self.tabs.currentIndex() != 0:
                self._tab_before = self.tabs.currentIndex()
                self.tabs.setCurrentIndex(0)                    # _fill_left → _show_left 가 거른다
                return
        elif self._tab_before is not None:
            i, self._tab_before = self._tab_before, None
            if 0 <= i < self.tabs.count():
                self.tabs.setCurrentIndex(i)
                return
        self._show_left()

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
                    it.setToolTip(tr("첨부 한도({mb}MB)를 넘어 구글 드라이브에 올리고 링크를 본문에 넣습니다 — 링크가 있는 누구나 볼 수 있습니다")
                                  .format(mb=MS.limit_mb()[0]))
                else:
                    it.setText(t + "  — " + tr("보낼 수 없음(드라이브 권한 없음)"))
            self.lst_files.addItem(it)
        self._big = big

    def busy(self) -> bool:
        """보내는 중(배경 일꾼이 돈다) — 명함찾기가 닫기 전에 본다(261205-29)."""
        return self._worker is not None

    def can_take(self) -> bool:
        """파일을 더 받을 수 있나 — 보내는 중·보낸 뒤면 아니다(그때는 새 창, §5.34 '넘기기', 261205-16)."""
        return self._worker is None and not self._sent

    def add_files(self, files) -> int:
        """열린 창에 파일 더하기 — 같은 파일은 한 번, 받는 사람·제목·본문 그대로. 반환 = 더한 개수."""
        have = {os.path.normcase(os.path.abspath(f)) for f in self._files}
        n = 0
        for f in files or []:
            k = os.path.normcase(os.path.abspath(str(f)))
            if k in have:
                continue
            have.add(k)
            self._files.append(str(f))
            n += 1
        self.refresh_files()
        self.lbl_status.setText(tr("파일 {n}개를 더했습니다.").format(n=n) if n else tr("이미 붙인 파일입니다."))
        self._update()
        return n

    def _update(self):
        n = self.lst_right.count()
        self.lbl_right.setText(tr("받는 사람(숨은 참조) {n}명").format(n=n))
        self.btn_send.setEnabled(n > 0 and self._worker is None and self._login is None and not self._sent)

    # ── 보내기 ──
    def send(self) -> bool:
        if self._worker is not None or self._login is not None or self._sent:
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
        msg = tr("받는 사람 {n}명(숨은 참조)·첨부 {m}개를 보냅니다.").format(n=len(rc), m=len(self._files))
        if self._big:                                   # 드라이브로 갈 파일이 있으면 따로 경고(§5.34 '보내기', 261205-22)
            if not ask_drive(self, msg, self._big):
                return False
        elif QMessageBox.question(self, tr("이메일 보내기"), msg) != QMessageBox.StandardButton.Yes:
            return False
        from viewer.workers import run_in_thread
        cid, sec = self._client
        w = MailSendWorker(cid, sec, self._sender, rc, self.ed_subject.text().strip(), self.ed_body.toPlainText(),
                           self._files, self._drive_ok)
        self._worker = w
        self._sending_rcpts = list(rc)
        self.result_info = None
        self.btn_regrant.setVisible(False)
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
            from viewer.widgets.help_dialog import linkify
            note = _why_text(res["error"], res.get("detail", ""))
            self.lbl_status.setText(linkify(note))
            self.btn_regrant.setVisible(res["error"] == "perm")
        else:
            self._sent = True
            try:
                recent_add(self._st, getattr(self, "_sending_rcpts", None) or self.recipients())   # '최근' 탭(§5.34)
            except Exception:                         # noqa: BLE001 — 명함 DB 가 닫혔어도 결과 알림은 한다
                pass
            note = tr("보냈습니다 — {n}명").format(n=res.get("rcpt", 0))
            self.lbl_status.setText(note)
        self._update()
        self.sendEnded.emit(tr("이메일: {note}").format(note=note))
        if not self.isVisible() and self._login is None:     # 보내는 중에 닫은 창 — 끝났으니 지운다(점검 261205-27 M2, 261205-40)
            self.deleteLater()

    # ── 권한 받기(다시 연결) — §5.34 '권한', 261205-15 덧(사용자 결정) ──
    def regrant(self, open_url=None) -> bool:
        """'Gmail 로 파일 보내기'(meta `gsync_gmail`)를 켜고 배경에서 브라우저 로그인을 다시(Gmail 범위, 드라이브는 meta 그대로)."""
        if self._login is not None or self._worker is not None:
            return False
        from viewer.bizcard import gsync as G
        from viewer.widgets.bizcard_gsync_dialog import LoginWorker
        from viewer.workers import run_in_thread
        cid, sec = self._client
        if not cid:
            QMessageBox.information(self, tr("이메일 보내기"), tr(WHY_TEXT["perm"]))
            return False
        self._st.meta_set(G.OPT_GMAIL, True)
        drive = bool(self._st.meta_get(G.OPT_DRIVE, False))
        w = LoginWorker(cid, sec, drive, open_url, True)
        self._login = w
        self.btn_regrant.setEnabled(False)
        self.lbl_status.setText(tr("브라우저에서 구글 로그인을 마치세요…"))
        w.done.connect(self._regranted)
        self._update()
        run_in_thread(w, _KEEP)
        return True

    def _regranted(self, email, err):
        from viewer.bizcard import gsync_auth as A
        self._login = None
        self.btn_regrant.setEnabled(True)
        if err:
            self.lbl_status.setText(tr("구글 계정을 연결하지 못했습니다({err}).").format(err=err))
        elif A.granted_gmail():
            self._drive_ok = A.granted_drive()
            self.refresh_files()
            self.btn_regrant.setVisible(False)
            self.lbl_status.setText(tr("권한을 받았습니다 — [보내기] 를 다시 누르세요."))
        else:
            from viewer.widgets.help_dialog import linkify
            self.lbl_status.setText(linkify(_why_text("perm")))
        self._update()
        if not self.isVisible() and self._worker is None:    # 로그인 중에 닫은 창 — 끝났으니 지운다(261205-40)
            self.deleteLater()

    def done(self, r):
        """닫는 길 하나 — [닫기]·창 닫기(QDialog.closeEvent → reject)·Esc(reject) 모두 여기(점검 261205-27 M3, 261205-40):
        보내는 중이면 묻기, 크기·최대화 기억(§4.9.1, 261205-26), 닫은 창은 지운다(보내는 중·로그인 중이면 끝난 뒤 — M2)."""
        if self._worker is not None:
            if QMessageBox.question(self, tr("이메일 보내기"),
                                    tr("보내는 중입니다 — 창을 닫아도 보내기는 끝까지 합니다. 닫을까요?")) != QMessageBox.StandardButton.Yes:
                return
        if self._login is not None:
            self._login.stop = True                   # 브라우저 로그인 기다림을 멈춤
        super().done(r)                               # 숨김 → finished → remember_window 가 self._win 에 적음
        try:
            self._st.meta_set("mail_window", self._win["two_list_windows"]["mail"])
            self._st.con.commit()
        except Exception:
            pass
        if self._worker is None and self._login is None:
            self.deleteLater()
