# -*- coding: utf-8 -*-
"""명함 환경설정 창 (명함찾기 SOT §5.24.9, 261120-17·-18).

명함찾기 찾기 줄 오른쪽 끝 톱니 단추가 연다. 테마·명함 폴더·전화번호 기본 국가(본 뷰어 환경설정과 같은 값 — 설정 파일, 테마 261128-28)와
'최근' 항목 제한·메일 보내기·메모·구글 주소록(§5.29)(명함 DB meta)을 고친다.
"""
from __future__ import annotations

import os

from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QComboBox, QSpinBox,
                             QGroupBox, QFileDialog, QDialogButtonBox, QRadioButton, QMessageBox)

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from viewer.i18n import tr, tr_noop
from viewer.bizcard import people as P

# '최근' 제한 고르기 — (모드, n) · n=0 이면 직접(옆 칸)
LIMIT_CHOICES = (("count", 20), ("count", 0), ("days", 7), ("days", 14), ("days", 0))


_KEEP = []


class _TagsWorker(QObject):
    """명함 해시태그 모으기(`people.all_tags`) — 배경, 자기 연결(응답성 SOT §4.4, 261120-68). done(태그 목록)."""
    done = pyqtSignal(list)
    finished = pyqtSignal()

    def __init__(self, db):
        super().__init__()
        self._db = db

    def run(self):
        tags, st = [], None
        try:
            from viewer.bizcard.store import BizcardStore
            st = BizcardStore(self._db)
            tags = P.all_tags(st)
        except Exception:
            tags = []
        finally:
            if st is not None:
                st.close()
            self.done.emit(tags)
            self.finished.emit()


class BizcardSettingsDialog(QDialog):
    """host = 명함 창의 호스트(본 뷰어 MainWindow 또는 명함 프로그램 Host). store = 명함 DB(BizcardStore)."""

    def __init__(self, parent=None, host=None, store=None):
        super().__init__(parent)
        from viewer import settings_store
        self._host, self._st = host, store
        prefs = getattr(host, "_prefs", None)
        pic = (prefs or {}).get("picture") if isinstance(prefs, dict) else None
        if not isinstance(pic, dict):
            pic = settings_store.peek_pref("picture") or {}
        self.setWindowTitle(tr("명함 환경설정"))
        self.resize(520, 490)
        v = QVBoxLayout(self)

        # 테마 — 본 뷰어 환경설정 '테마' 와 같은 칸·같은 키(preferences.theme), PolyCardex 로 처음 쓰는 사람도 고르게(§5.24.9, 261128-28)
        from viewer.widgets.settings_dialog import THEME_LABELS
        rt = QHBoxLayout()
        rt.addWidget(QLabel(tr("테마:")))
        self.cmb_theme = QComboBox()
        for _val, _lbl in THEME_LABELS:
            self.cmb_theme.addItem(tr(_lbl), _val)
        cur_t = (prefs or {}).get("theme") if isinstance(prefs, dict) else None
        if cur_t is None:
            cur_t = settings_store.peek_pref("theme")
        self._theme0 = str(cur_t or "auto")
        self.cmb_theme.setCurrentIndex(max(0, self.cmb_theme.findData(self._theme0)))
        rt.addWidget(self.cmb_theme)
        rt.addStretch(1)
        v.addLayout(rt)

        g1 = QGroupBox(tr("명함 폴더"))
        r1 = QHBoxLayout(g1)
        self.ed_folder = QLineEdit(str(pic.get("bizcard_folder") or ""))
        self.ed_folder.setReadOnly(True)
        self.ed_folder.setPlaceholderText(tr("지정하지 않음 — '명함 OCR 관리' 는 열린 폴더"))
        r1.addWidget(self.ed_folder, 1)
        b_pick = QPushButton(tr("생성·변경"))            # 폴더 고르기 창 — 거기서 새 폴더도 만든다(261128-28, 종전 '바꾸기')
        b_pick.setToolTip(tr("명함 폴더를 고르거나, 고르는 창에서 새 폴더를 만듭니다"))
        self.btn_pick = b_pick
        b_pick.clicked.connect(lambda _c=False: self._pick())
        r1.addWidget(b_pick)
        self.btn_move = QPushButton(tr("다른 폴더로 이전"))
        self.btn_move.setToolTip(tr("명함 폴더 안의 모든 것(원본·PDF·정리·인물 사진)을 새 폴더로 옮기고, 명함 기록·해시태그의 경로도 바꿉니다"))
        self.btn_move.clicked.connect(lambda _c=False: self._move())
        self.btn_move.setVisible(callable(getattr(host, "_bizcard_relocate", None)))   # 본 뷰어 안에서 연 창만(§5.12)
        r1.addWidget(self.btn_move)
        b_clr = QPushButton(tr("지우기"))
        b_clr.clicked.connect(lambda _c=False: self.ed_folder.setText(""))
        r1.addWidget(b_clr)
        v.addWidget(g1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel(tr("전화번호 기본 국가:")))
        self.cmb_country = QComboBox()
        self.cmb_country.addItem(tr("한국 — +82 번호를 010-… 국내 꼴로"), "KR")
        self.cmb_country.addItem(tr("지정 안 함 — +82 번호도 국제 꼴 그대로"), "")
        pc = pic.get("phone_country", "KR")
        self.cmb_country.setCurrentIndex(max(0, self.cmb_country.findData(pc if pc in ("KR", "") else "KR")))
        r2.addWidget(self.cmb_country)
        r2.addStretch(1)
        v.addLayout(r2)

        gm = QGroupBox(tr("메일 보내기"))                 # 받는 칸·Gmail 보낼 계정(§5.24.1 'Gmail 보내기', 261120-33)
        fm = QVBoxLayout(gm)
        rm = QHBoxLayout()
        rm.addWidget(QLabel(tr("받는 칸:")))
        self.rb_to, self.rb_bcc = QRadioButton(tr("받는 사람")), QRadioButton(tr("숨은 참조"))
        cur_f = store.meta_get(P.MAIL_FIELD_KEY, None) if store is not None else None
        (self.rb_bcc if cur_f == "bcc" else self.rb_to).setChecked(True)
        rm.addWidget(self.rb_to)
        rm.addWidget(self.rb_bcc)
        rm.addStretch(1)
        fm.addLayout(rm)
        ra = QHBoxLayout()
        ra.addWidget(QLabel(tr("Gmail 보낼 계정:")))
        self.ed_gmail = QLineEdit(str((store.meta_get("gmail_account", None) if store is not None else "") or ""))
        self.ed_gmail.setPlaceholderText(tr("비우면 브라우저의 기본 구글 계정"))
        ra.addWidget(self.ed_gmail, 1)
        fm.addLayout(ra)
        v.addWidget(gm)

        g3 = QGroupBox(tr("'최근' 항목 제한"))
        r3 = QHBoxLayout(g3)
        self.cmb_limit = QComboBox()
        labels = {("count", 20): tr("20개"), ("count", 0): tr("개수 직접"), ("days", 7): tr("1주"),
                  ("days", 14): tr("2주"), ("days", 0): tr("기간 직접")}
        for key in LIMIT_CHOICES:
            self.cmb_limit.addItem(labels[key], key)
        self.spin_limit = QSpinBox()
        self.spin_limit.setRange(1, 9999)
        self.lbl_unit = QLabel("")
        r3.addWidget(self.cmb_limit)
        r3.addWidget(self.spin_limit)
        r3.addWidget(self.lbl_unit)
        r3.addStretch(1)
        note = QLabel(tr("넘는 기록은 지웁니다(명함은 그대로)."))
        v.addWidget(g3)
        v.addWidget(note)
        lim = P.recent_limit(store) if store is not None else dict(P.RECENT_LIMIT_DEFAULT)
        i = self.cmb_limit.findData((lim["mode"], lim["n"]))
        if i < 0:
            i = self.cmb_limit.findData((lim["mode"], 0))
        self.cmb_limit.setCurrentIndex(max(0, i))
        self.spin_limit.setValue(lim["n"])
        self.cmb_limit.currentIndexChanged.connect(lambda _i: self._limit_ui())
        self._limit_ui()

        # 메모(§5.9 '메모 기록'·'메모 날짜', 261120-26·-27) — 명함 DB meta(이 PC), 처음은 둘 다 켬
        from PyQt6.QtWidgets import QCheckBox
        g4 = QGroupBox(tr("메모"))
        r4 = QVBoxLayout(g4)
        self.chk_memo_log = QCheckBox(tr("칸을 고치면 메모 맨 위에 날짜와 고친 칸 이름을 적기"))
        self.chk_memo_log.setToolTip(tr("예: [2026-11-21 수정] 휴대폰·메일 — 옛 값은 적지 않습니다"))
        self.chk_memo_date = QCheckBox(tr("메모를 쓰기 시작하면 맨 앞에 오늘 날짜"))
        self.chk_memo_date.setToolTip(tr("메모가 비었거나 맨 앞에서 쓸 때 — 넣은 날짜는 지워도 됩니다"))
        self.chk_memo_log.setChecked(P.memo_opt(store, P.MEMO_LOG_KEY))
        self.chk_memo_date.setChecked(P.memo_opt(store, P.MEMO_DATE_KEY))
        r4.addWidget(self.chk_memo_log)
        r4.addWidget(self.chk_memo_date)
        v.addWidget(g4)

        self._gsync_ui(v, store)                         # 구글 주소록(§5.29, 261120-36)

        v.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(tr("확인"))
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("취소"))
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    # ── 폴더 ──
    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, tr("명함 폴더"), self.ed_folder.text() or "")
        if d:
            self.ed_folder.setText(d)

    def _move(self):
        src = self.ed_folder.text().strip()
        if not src or not os.path.isdir(src):
            return
        dst = QFileDialog.getExistingDirectory(self, tr("새 명함 폴더"), os.path.dirname(src))
        if dst:
            new = self._host._bizcard_relocate(src, dst, parent=self)
            if new:
                self.ed_folder.setText(new)

    # ── 최근 제한 ──
    def _limit_ui(self):
        mode, n = self.cmb_limit.currentData()
        self.spin_limit.setVisible(n == 0)
        self.lbl_unit.setText(tr("개") if mode == "count" else tr("일"))
        self.lbl_unit.setVisible(n == 0)

    def limit(self) -> tuple:
        mode, n = self.cmb_limit.currentData()
        return mode, (n or int(self.spin_limit.value()))

    # ── 적용 ──
    def apply(self):
        """두 값은 설정 파일(본 뷰어 안이면 본 뷰어 기억도 함께), '최근' 제한은 명함 DB."""
        from viewer import settings_store
        vals = {"bizcard_folder": self.ed_folder.text().strip(), "phone_country": self.cmb_country.currentData() or ""}
        theme_v = self.cmb_theme.currentData() or "auto"            # 261128-28 — 본 뷰어와 같은 키
        prefs = getattr(self._host, "_prefs", None)
        if isinstance(prefs, dict) and callable(getattr(self._host, "_save_settings_now", None)):
            pic = prefs.get("picture")
            if not isinstance(pic, dict):
                pic = prefs["picture"] = {}
            pic.update(vals)
            prefs["theme"] = theme_v
            self._host._save_settings_now()
            gate = getattr(self._host, "_gate_api_dependent_ui", None)
            if callable(gate):
                gate(prefs)                            # 명함 아이콘 숨김 판정(§5.24.6)
            if theme_v != self._theme0 and callable(getattr(self._host, "apply_theme", None)):
                self._host.apply_theme(theme_v)        # 본 뷰어 안 — 본 창 위젯까지 다시 칠함
        else:
            settings_store.set_picture_prefs(dict(vals, theme=theme_v))
            if theme_v != self._theme0:
                from viewer import theme as _theme
                _theme.apply_app(theme_v, repolish=True)   # PolyCardex — 곧바로(§5.24.9 '저장')
        from viewer.bizcard import phone as PH
        PH.reload()
        if self._st is not None:
            P.set_memo_opt(self._st, P.MEMO_LOG_KEY, self.chk_memo_log.isChecked())     # 261120-26
            P.set_memo_opt(self._st, P.MEMO_DATE_KEY, self.chk_memo_date.isChecked())   # 261120-27
            self._st.meta_set(P.MAIL_FIELD_KEY, "bcc" if self.rb_bcc.isChecked() else "to")   # 261120-33
            self._st.meta_set("gmail_account", self.ed_gmail.text().strip())
            mode, n = self.limit()
            P.set_recent_limit(self._st, mode, n)
            self._gsync_save()                           # 261120-36
        self.accept()

    # ── 구글 주소록(§5.29, 261120-36) — 기본 꺼짐, 클라이언트 ID 는 쓰는 사람이 자기 '개인 모드' 프로젝트에서 ──
    def _gsync_ui(self, v, store):
        from PyQt6.QtWidgets import QCheckBox, QFormLayout
        from viewer.bizcard import gsync as G
        from viewer.bizcard import gsync_auth as A
        g = QGroupBox(tr("구글 주소록"))
        f = QVBoxLayout(g)
        self.lbl_gsync = QLabel("")
        f.addWidget(self.lbl_gsync)
        form = QFormLayout()
        cid, sec = A.client(store) if store is not None else ("", "")
        self.ed_gcid = QLineEdit(cid if cid != A.BUILT_CLIENT_ID else "")
        self.ed_gcid.setPlaceholderText(tr("구글 클라우드 '개인 모드' 프로젝트의 데스크톱 앱 클라이언트 ID"))
        self.ed_gsec = QLineEdit(sec if cid != A.BUILT_CLIENT_ID else "")
        self.ed_gsec.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(tr("클라이언트 ID:"), self.ed_gcid)
        form.addRow(tr("클라이언트 보안 비밀:"), self.ed_gsec)
        f.addLayout(form)
        row = QHBoxLayout()
        self.btn_gconnect = QPushButton(tr("구글 계정 연결"))
        self.btn_gconnect.clicked.connect(lambda _c=False: self.gsync_connect())
        self.btn_gdisconnect = QPushButton(tr("연결 끊기"))
        self.btn_gdisconnect.setToolTip(tr("구글에 연결 권한 철회를 요청하고, 이 PC 에 보관한 토큰과 짝 기록을 지웁니다"))
        self.btn_gdisconnect.clicked.connect(lambda _c=False: self.gsync_disconnect())
        b_help = QPushButton(tr("도움말"))
        b_help.clicked.connect(lambda _c=False: self.gsync_help())     # 글 창·링크·PDF(구글 싱크 SOT §5.29, 261205-20)
        for b in (self.btn_gconnect, self.btn_gdisconnect, b_help):
            row.addWidget(b)
        row.addStretch(1)
        f.addLayout(row)
        meta = (lambda k, d: store.meta_get(k, d)) if store is not None else (lambda k, d: d)
        self.chk_gphotos = QCheckBox(tr("인물 사진도 연락처 사진으로 주고받기"))
        self.chk_gphotos.setChecked(bool(meta(G.OPT_PHOTOS, False)))
        self.chk_gdrive = QCheckBox(tr("명함 그림·인물 사진을 구글 드라이브에 올리고 연락처 웹사이트 칸에 링크"))   # 면마다 이름표(261128-33·-37)   # 줄여서 올림(§5.29 '드라이브', 261120-70)
        self.chk_gdrive.setChecked(G.drive_on(self._st))    # 기본 켬(§5.29 '드라이브(선택)', 261122-25)
        self.ed_gfolder = QLineEdit(str(meta(G.OPT_FOLDER, "") or G.DRIVE_FOLDER_DEFAULT))
        rd = QHBoxLayout()
        rd.setContentsMargins(SUB_INDENT, 0, 0, 0)          # 드라이브 체크에 딸린 칸 — 한 단계 들여(§5.29 '드라이브', 261205-20)
        self.lbl_gfolder = QLabel(tr("드라이브 폴더:"))
        rd.addWidget(self.lbl_gfolder)
        rd.addWidget(self.ed_gfolder, 1)
        self.chk_gkakao = QCheckBox(tr("구글에 새로 보낼 때 카톡 친구추가 방지(이름 앞 #)"))
        self.chk_gkakao.setToolTip(tr("휴대폰이 구글 주소록을 받아도 카카오톡이 자동 친구로 넣지 않게 — 이미 구글에 있는 연락처는 그대로"))
        self.chk_gkakao.setChecked(G.kakao_new_default(store) if store is not None else True)
        self.chk_gauto = QCheckBox(tr("PolyCardex 를 켤 때 자동 싱크(구글로 올리는 것은 확인 뒤)"))   # §5.29 '시작 때 자동 싱크'(261128-36)
        self.chk_gauto.setToolTip(tr("구글에서 받는 것은 바로 적용하고, 구글로 올리거나 지우는 것은 명함찾기 아래 줄 [보기] 에서 확인한 뒤 적용합니다. "
                                     "첫 싱크는 자동으로 적용하지 않습니다"))
        self.chk_gauto.setChecked(G.auto_on(store) if store is not None else True)
        f.addWidget(self.chk_gauto)
        f.addWidget(self.chk_gkakao)
        f.addWidget(self.chk_gphotos)
        f.addWidget(self.chk_gdrive)
        f.addLayout(rd)

        def _drive_sub(on):
            self.lbl_gfolder.setEnabled(bool(on))
            self.ed_gfolder.setEnabled(bool(on))
        self.chk_gdrive.toggled.connect(_drive_sub)
        _drive_sub(self.chk_gdrive.isChecked())
        self.chk_ggmail = QCheckBox(tr("Gmail 로 파일 보내기(본 화면 '이메일 보내기')"))   # 명함 SOT §5.34(261205-13)
        self.chk_ggmail.setToolTip(tr("켠 뒤 [구글 계정 연결] 을 다시 누르면 Gmail 보내기 권한을 받습니다 — 메일함은 읽지 않습니다. "
                                      "구글 콘솔에서 'Gmail API' 도 [사용] 해야 합니다"))
        self.chk_ggmail.setChecked(bool(meta(G.OPT_GMAIL, False)))
        f.addWidget(self.chk_ggmail)
        # 구글 라벨로 올릴 해시태그(§5.29 '라벨', 261120-61) — 체크한 해시태그만 구글 연락처 라벨과 양방향
        from PyQt6.QtWidgets import QListWidget, QListWidgetItem
        f.addWidget(QLabel(tr("구글 라벨로 올릴 해시태그:")))
        self.lst_glabels = QListWidget()
        self.lst_glabels.setToolTip(tr("체크한 해시태그만 구글 연락처 라벨과 맞춥니다 — 명함에 붙이면 라벨에 넣고, 구글에서 라벨을 떼면 해시태그도 뗍니다"))
        self.lst_glabels.setMaximumHeight(120)
        chosen = {P._tagkey(t) for t in (meta(G.OPT_LABELS, []) or [])}   # 비교는 어디서나 _tagkey(공백·대소문자 무시, 261120-68)
        self._glabels_on0 = set(chosen)
        self._glabels_off0 = [str(t) for t in (meta(G.OPT_LABELS_OFF, []) or [])]
        self._add_label_items([str(t) for t in (meta(G.OPT_LABELS, []) or []) if str(t).strip()])   # 고른 것부터 곧바로
        f.addWidget(self.lst_glabels)
        if store is not None:                            # 명함 해시태그 전체는 배경에서 모아 더한다(261120-68)
            from viewer.workers import run_in_thread
            w = _TagsWorker(store.path)
            w.done.connect(self._add_label_items)
            keep = getattr(self._host, "_thread_keep", None)
            run_in_thread(w, keep if isinstance(keep, list) else _KEEP)
            self._tags_worker = w
        note = QLabel(tr("켜면 명함의 글 칸(과 고른 사진)을 구글 People·Drive API 로만 주고받습니다. 적용 전에는 늘 미리보기를 거칩니다."))
        note.setWordWrap(True)
        f.addWidget(note)
        v.addWidget(g)
        self._gworker = None
        self._gsync_status()

    def _add_label_items(self, tags):
        """'구글 라벨로 올릴 해시태그' 목록에 없는 태그만 더한다(같은 태그 = _tagkey) — 이름 차례로 다시 놓는다."""
        from PyQt6.QtWidgets import QListWidgetItem
        lw = self.lst_glabels
        have = {P._tagkey(lw.item(i).text()): lw.item(i) for i in range(lw.count())}
        for t in tags or []:
            k = P._tagkey(t)
            if not k or k == P._tagkey("명함"):
                continue
            if k in have:                                 # 같은 태그 — 명함에 붙은 꼴로 보인다(고른 목록엔 옛 꼴이 남아 있을 수 있다)
                have[k].setText(str(t))
                continue
            it = QListWidgetItem(str(t))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if k in self._glabels_on0 else Qt.CheckState.Unchecked)
            lw.addItem(it)
            have[k] = it
        lw.sortItems()

    def label_tags_checked(self) -> list:
        lw = self.lst_glabels
        return [lw.item(i).text() for i in range(lw.count()) if lw.item(i).checkState() == Qt.CheckState.Checked]

    def _gsync_status(self):
        from viewer.bizcard import gsync_auth as A
        on = A.connected()
        em = A.account_email()
        self.lbl_gsync.setText(tr("연결됨 — {email}").format(email=em) if on and em else
                               (tr("연결됨") if on else tr("연결 안 됨")))
        self.btn_gdisconnect.setEnabled(on)

    def gsync_help(self):
        """[도움말] — 글 창(콘솔 주소 링크·[PDF 로 저장]·[PDF 리더로 열기]), 창은 하나."""
        d = getattr(self, "_help_dlg", None)
        if d is None:
            d = GsyncHelpDialog(self)
            self._help_dlg = d
        d.show()
        d.raise_()
        d.activateWindow()
        return d

    def gsync_connect(self, open_url=None) -> bool:
        """[구글 계정 연결] — 칸 값을 저장하고 배경에서 브라우저 로그인을 기다린다."""
        from viewer.bizcard import gsync_auth as A
        from viewer.workers import run_in_thread
        if self._gworker is not None or self._st is None:
            return False
        cid, sec = self.ed_gcid.text().strip(), self.ed_gsec.text().strip()
        if not cid:
            QMessageBox.information(self, tr("구글 주소록"), tr("클라이언트 ID 를 넣으세요 — [도움말] 에 만드는 차례가 있습니다."))
            return False
        if not A.set_client(self._st, cid, sec):
            QMessageBox.information(self, tr("구글 주소록"), tr("이 PC 에서 비밀값을 잠글 수 없어 보안 비밀은 저장하지 않습니다(이번 연결에만 씁니다)."))
        w = LoginWorkerRef(cid, sec, self.chk_gdrive.isChecked(), open_url, self.chk_ggmail.isChecked())
        self._gworker = w
        self.btn_gconnect.setEnabled(False)
        self.lbl_gsync.setText(tr("브라우저에서 구글 로그인을 마치세요…"))
        w.done.connect(self._gsync_logged)
        run_in_thread(w, _GKEEP)
        return True

    def _gsync_logged(self, email, err):
        self._gworker = None
        self.btn_gconnect.setEnabled(True)
        self._gsync_status()
        if err:
            QMessageBox.warning(self, tr("구글 주소록"), tr("구글 계정을 연결하지 못했습니다({err}).").format(err=err))

    def gsync_disconnect(self) -> bool:
        from viewer.bizcard import gsync_auth as A
        from viewer.bizcard import gsync as G
        from viewer.notes import sync_sched
        # 261211-73 K21(구글 주소록 싱크 SOT 토큰 행, 응답성 SOT §4.8): 철회 HTTP(최대 30초)는 배경 — 메인은 진행 창만(노트 [연결 끊기] 와 같은 길)
        sync_sched.bg_call(self, tr("연결 끊기"), A.disconnect)
        if self._st is not None:
            G.unlink(self._st)
        self._gsync_status()
        return True

    def _gsync_save(self):
        from viewer.bizcard import gsync as G
        from viewer.bizcard import gsync_auth as A
        A.set_client(self._st, self.ed_gcid.text().strip(), self.ed_gsec.text().strip())
        self._st.meta_set(G.OPT_PHOTOS, bool(self.chk_gphotos.isChecked()))
        self._st.meta_set(G.OPT_AUTO, bool(self.chk_gauto.isChecked()))                   # 261128-36
        self._st.meta_set(G.OPT_KAKAO_NEW, bool(self.chk_gkakao.isChecked()))
        self._st.meta_set(G.OPT_DRIVE, bool(self.chk_gdrive.isChecked()))
        self._st.meta_set(G.OPT_GMAIL, bool(self.chk_ggmail.isChecked()))     # 261205-13
        self._st.meta_set(G.OPT_FOLDER, self.ed_gfolder.text().strip() or G.DRIVE_FOLDER_DEFAULT)
        on = self.label_tags_checked()
        self._st.meta_set(G.OPT_LABELS, on)                # 구글 라벨로 올릴 해시태그(261120-61)
        lw = self.lst_glabels                               # 끈 것 — 처음 켜져 있던 것을 끈 것과 예전에 끈 것(구글 라벨이어도 다시 넣지 않음)
        key_on = {P._tagkey(t) for t in on}
        off = [t for t in self._glabels_off0 if P._tagkey(t) not in key_on]
        off += [lw.item(i).text() for i in range(lw.count())
                if P._tagkey(lw.item(i).text()) in self._glabels_on0 and P._tagkey(lw.item(i).text()) not in key_on]
        self._st.meta_set(G.OPT_LABELS_OFF, list(dict.fromkeys(off)))

    def closeEvent(self, ev):
        if self._gworker is not None:
            self._gworker.stop = True                    # 로그인 기다리기를 그만둔다(창을 닫으면)
        super().closeEvent(ev)

    def reject(self):
        if getattr(self, "_gworker", None) is not None:
            self._gworker.stop = True
        super().reject()


_GKEEP = []
SUB_INDENT = 24      # 위 체크에 딸린 칸의 들여쓰기(구글 싱크 SOT §5.29 '드라이브', 261205-20 — 일괄 OCR 대상 창의 딸린 칸과 같은 폭)
GSYNC_HELP = tr_noop("구글 주소록 연결 — 처음 한 번, 구글 클라우드 콘솔(console.cloud.google.com)에서 준비합니다. 주소를 누르면 브라우저에서 열립니다.\n"
                     "\n"
                     "★ 쓰려는 기능의 API 는 콘솔에서 [사용] 으로 켜야 합니다 — 이 창의 체크와 [구글 계정 연결] 만으로는 권한이 생기지 않습니다.\n"
                     "   · 주소록 싱크: People API — console.cloud.google.com/apis/library/people.googleapis.com\n"
                     "   · 명함 그림 드라이브 올리기: Google Drive API — console.cloud.google.com/apis/library/drive.googleapis.com\n"
                     "   · 본 화면 '이메일 보내기': Gmail API — console.cloud.google.com/apis/library/gmail.googleapis.com\n"
                     "\n"
                     "1. 프로젝트 만들기: 위쪽 프로젝트 고르기 → [새 프로젝트] → 이름(예: PolyCardex) → [만들기]. 만든 뒤 위쪽에서 그 프로젝트가 골라져 있는지 확인합니다.\n"
                     "2. API 켜기: 왼쪽 'API 및 서비스 → 라이브러리' 에서 'People API' 를 검색해 [사용](처음 보이는 '사용 설정된 API' 목록에는 켜기 전이라 없습니다). 명함 그림을 드라이브에 올리려면 'Google Drive API' 도, 본 화면 '이메일 보내기' 를 쓰려면 'Gmail API' 도 같은 방법으로 [사용]. 위 바로가기 주소로 가도 됩니다. 켜졌으면 그 API 쪽에 [사용] 대신 [관리] 가 보이고 'API 및 서비스 → 사용 설정된 API 및 서비스' 목록에 나옵니다.\n"
                     "3. 'Google 인증 플랫폼' 시작하기: 앱 이름(예: PolyCardex)·사용자 지원 이메일·연락처 이메일에 본인 Gmail. 대상은 '외부'(개인 Gmail 은 '내부' 를 고를 수 없습니다). 로고·홈페이지·개인정보처리방침·도메인은 비워 둡니다(로고를 올리면 구글 검증 제출이 필요해집니다).\n"
                     "4. 테스트 사용자: 'Google 인증 플랫폼 → 대상 → 테스트 사용자 → [+ Add users]' 에 로그인할 본인 Gmail 을 넣습니다(빠뜨리면 로그인 때 '403 오류: access_denied — 앱은 현재 테스트 중' 이 뜹니다). 테스트 상태에서는 7일마다 다시 연결해야 합니다.\n"
                     "5. 클라이언트 만들기: 'Google 인증 플랫폼 → 클라이언트 → [클라이언트 만들기]' → 애플리케이션 유형 '데스크톱 앱', 이름(예: PolyCardex), 'AI 기반 에이전트에 이 클라이언트 사용' 은 체크하지 않음 → [만들기] → 나온 클라이언트 ID·보안 비밀을 복사합니다.\n"
                     "\n"
                     "그다음 이 창에서:\n"
                     "6. 클라이언트 ID·보안 비밀을 붙여 넣고, 쓸 기능을 체크합니다(드라이브 올리기·'Gmail 로 파일 보내기'). [구글 계정 연결] → 브라우저에서 4번에 넣은 계정을 고르고, 'Google 에서 확인하지 않은 앱' 이 뜨면 [계속] → 권한 목록(주소록·드라이브·Gmail 보내기)에 모두 체크 → [계속]. 위쪽에 '연결됨 — (메일)' 이 보이면 [확인] 으로 닫습니다.\n"
                     "7. 싱크: 명함찾기 ≡ 메뉴 → 동기화 관리 → 구글 주소록과 싱크 → 미리보기에서 바꿀 줄을 고르고 [적용]. 처음에는 몇 줄만 골라 시험해 보세요. "
                     "첫 싱크 뒤에는 PolyCardex 를 켤 때 구글에서 받는 것을 저절로 적용합니다(구글로 올리는 것은 늘 미리보기 뒤 — 끄려면 위 체크).\n"
                     "8. 이메일 보내기(본 화면 책갈피창·사진 목록 우클릭 '이메일 보내기'): 콘솔에서 Gmail API [사용] → 이 창에서 'Gmail 로 파일 보내기' 체크 → [구글 계정 연결] 다시 → 브라우저 권한 목록에서 'Gmail 보내기' 체크. 셋 가운데 하나라도 빠지면 보내지 않습니다.\n"
                     "\n"
                     "안 될 때:\n"
                     "· '권한이 없습니다'·'Gmail API 가 켜져 있지 않습니다'(구글 reason accessNotConfigured·SERVICE_DISABLED) — 먼저 콘솔에서 그 API 가 [사용] 인지 확인합니다(위 바로가기). 켠 뒤 몇 분 기다렸다가 [구글 계정 연결] 을 다시 누르고 다시 해 보세요.\n"
                     "· 범위 모자람(insufficientPermissions) — 연결할 때 브라우저 권한 목록의 체크를 뺀 것입니다. 체크를 켜고 [구글 계정 연결] 을 다시 누르세요(보내기 창의 [권한 받기] 도 같은 일).\n"
                     "· '403 오류: access_denied' — 4번 테스트 사용자에 그 Gmail 이 없습니다.\n"
                     "· 드라이브 올리기 실패(권한 없음) — Google Drive API [사용]·드라이브 체크·다시 연결을 확인합니다.\n"
                     "· 7일이 지나 '연결 안 됨' — [구글 계정 연결] 만 다시 누르면 됩니다.\n"
                     "\n"
                     "콘솔에서 바꾼 설정은 반영되는 데 몇 분 걸릴 수 있습니다. 로그인은 구글 화면에서 하고, 이 앱은 구글 비밀번호를 보지 않습니다.")


class GsyncHelpDialog(QDialog):
    """구글 주소록 [도움말] 글 창 — 콘솔 주소는 눌러 기본 브라우저로, 아래 [PDF 로 저장]·[PDF 리더로 열기]·[닫기]
    (구글 싱크 SOT §5.29 '클라이언트 ID', 261205-20). PDF 는 누를 때 지금 언어의 글로 만든다(사용법 창과 같은 `help_pdf.HtmlPdfWorker` — 배경, 261205-98)."""

    PDF_NAME = "PolyCardex_google_help.pdf"

    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QTextBrowser, QDialogButtonBox
        self.setWindowTitle(tr("구글 주소록 — 도움말"))
        self.resize(720, 640)
        v = QVBoxLayout(self)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setHtml(self.html())
        v.addWidget(self.browser, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.btn_pdf_save = QPushButton(tr("PDF 로 저장"))
        self.btn_pdf_save.setToolTip(tr("이 도움말을 PDF 파일로 저장합니다"))
        self.btn_pdf_open = QPushButton(tr("PDF 리더로 열기"))
        self.btn_pdf_open.setToolTip(tr("이 도움말을 PDF 로 만들어 이 PC 의 기본 PDF 프로그램으로 엽니다"))
        bb.addButton(self.btn_pdf_save, QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton(self.btn_pdf_open, QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_pdf_save.clicked.connect(lambda _c=False: self.save_pdf())
        self.btn_pdf_open.clicked.connect(lambda _c=False: self.open_pdf())
        bb.rejected.connect(self.close)
        v.addWidget(bb)

    @staticmethod
    def html() -> str:
        from viewer.widgets.help_dialog import linkify
        return "<h3>%s</h3><p>%s</p>" % (tr("구글 주소록 — 도움말"), linkify(tr(GSYNC_HELP)))

    def busy(self) -> bool:
        return bool(getattr(self, "_then", None))

    def _make(self, path: str, then) -> bool:
        """PDF 를 배경 스레드에서 만들고, 다 되면 메인에서 `then(path)` — 사용법 창과 같은 일꾼(`help_pdf.HtmlPdfWorker`,
        응답성 SOT §4 표, 261205-98: 종전엔 메인에서 만들어 처음 한 번 글꼴 읽기로 2~3.8초 섰다). 만드는 동안 두 단추를 끈다.
        끝은 창의 메서드(`_pdf_done`)로 받는다 — 그 사이 창이 지워지면 Qt 가 연결을 끊어 늦은 결과가 지운 창을 건드리지 않는다.
        스레드 참조는 `help_pdf.start`(모듈 목록) — 창의 목록에 두면 창이 거둬질 때 도는 QThread 가 지워져 프로그램이 죽는다.
        이미 만드는 중이면 False."""
        if self.busy():
            return False
        from viewer.help_pdf import HtmlPdfWorker, start
        self._then = then
        for b in (self.btn_pdf_save, self.btn_pdf_open):
            b.setEnabled(False)
        self.setCursor(Qt.CursorShape.BusyCursor)
        w = HtmlPdfWorker(self.html(), path, tr("구글 주소록 — 도움말"))     # 글·tr 은 메인에서
        w.done.connect(self._pdf_done)
        start(w)                    # 스레드 참조는 창이 아니라 help_pdf 모듈 — 창이 먼저 지워져도 도는 스레드가 함께 지워지지 않게(261207-5)
        return True

    def _pdf_done(self, path: str, err: str):
        then, self._then = self._then, None
        for b in (self.btn_pdf_save, self.btn_pdf_open):
            b.setEnabled(True)
        self.unsetCursor()
        if err:
            QMessageBox.warning(self, tr("구글 주소록"), tr("PDF 를 만들지 못했습니다.\n{e}").format(e=err))
            return
        if then:
            then(path)

    def save_pdf(self) -> str:
        from PyQt6.QtWidgets import QFileDialog
        if self.busy():
            return ""
        start = os.path.join(os.path.expanduser("~"), "Documents", self.PDF_NAME)
        path, _ = QFileDialog.getSaveFileName(self, tr("PDF 로 저장"), start, "PDF (*.pdf)")
        if not path:
            return ""
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if not self._make(path, lambda p: QMessageBox.information(
                self, tr("구글 주소록"), tr("저장했습니다.\n{path}").format(path=p))):
            return ""
        return path                                     # 만들기 시작한 경로 — 다 되면 알림(배경, 261205-98)

    def open_pdf(self) -> str:
        """임시 폴더에 만들어 이 PC 의 기본 PDF 프로그램으로 연다(만들기는 배경, 다 되면 연다)."""
        from viewer.widgets.help_dialog import temp_pdf_path
        if self.busy():
            return ""
        path = temp_pdf_path(self.PDF_NAME)                 # 261205-43: 리더가 잡은 임시 파일에 다시 쓰지 않게(사용법과 한 길)

        def _launch(p):
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(p)):
                QMessageBox.warning(self, tr("구글 주소록"), tr("PDF 를 열 프로그램을 찾지 못했습니다.\n{path}").format(path=p))
        return path if self._make(path, _launch) else ""


def LoginWorkerRef(*a):
    from viewer.widgets.bizcard_gsync_dialog import LoginWorker
    return LoginWorker(*a)

