"""환경설정 창.

v1.6.2: 히스토리 패널 제거 — 관련 옵션(`restore_history`, `history_max`) 삭제.
261107-12(디자인 SOT §2.14, 사용자 결정): 왼쪽 목록(일반/고급) + 쪽 · 설정 찾기 · [확인][적용][취소] —
따로 뜨던 고급(외부 연결)·발표 녹화·단축키·모음 메뉴 관리 창은 이 한 창의 쪽(`AdvancedPanel`·`RecordingPanel`·
`ShortcutsPanel`·`RibbonCustomizePanel`). 설정 키 이름은 그대로.
"""
from __future__ import annotations
import os

from PyQt6.QtCore import Qt, QThread, QObject, pyqtSignal
from viewer.i18n import tr, trp, tr_noop, korea_only_visible


class _AntLoginWorker(QThread):
    """260621-P3: ant 자동 설치 + 브라우저 로그인(백그라운드)."""
    progress = pyqtSignal(str)
    done = pyqtSignal(bool, str)

    def run(self):
        try:
            from ..study import ant_cli
        except Exception as e:
            self.done.emit(False, tr('모듈 오류: {e}').format(e=e))
            return
        try:
            ant_cli.ensure_installed(progress=self.progress.emit)
        except Exception as e:
            self.done.emit(False, tr('Anthropic CLI 설치 실패: {e}').format(e=str(e)[:120]))
            return
        self.progress.emit(tr("브라우저에서 로그인 완료를 기다리는 중…"))
        ok, msg = ant_cli.login()
        self.done.emit(ok, msg)


def _verify_external_key(kind: str, key: str):
    """260621-P3: 외부 API 키 확인 디스패치 → (성공여부, 메시지)."""
    try:
        if kind == "law":
            from ..study import law_api
            return law_api.verify_oc_debug(key)
        if kind == "kcsc":
            from ..study import kcsc_api
            return kcsc_api.verify_key_debug(key)
        if kind == "kipo":
            from ..study import kipo_api
            return kipo_api.verify_key_debug(key)
        if kind in ("stdict", "onterm"):
            from ..study import online_dict
            return online_dict.verify_provider_debug(kind, key)
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:80]}"
    return False, tr("알 수 없는 항목")


class _KeyVerifyWorker(QThread):
    """260621-P3: 외부 API 키 확인(백그라운드)."""
    done = pyqtSignal(bool, str)

    def __init__(self, kind, key):
        super().__init__()
        self._kind, self._key = kind, key

    def run(self):
        ok, msg = _verify_external_key(self._kind, self._key)
        self.done.emit(ok, msg)


class _ConnTestWorker(QThread):
    """260621-P3: 입력된 키/로그인으로 연결·인증 확인(count_tokens — 무료, 크레딧 불요)."""
    done = pyqtSignal(int, list)

    def __init__(self, key, model, auth):
        super().__init__()
        self._key, self._model, self._auth = key, model, auth

    def run(self):
        try:
            from ..study import translate_api as tapi
            n, dbg = tapi.count_tokens_debug(
                self._key, tr("연결 확인 ping"), model=self._model, auth=self._auth)
        except Exception as e:
            n, dbg = -1, [f"ERR {type(e).__name__}: {str(e)[:120]}"]
        self.done.emit(n, dbg)
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QGroupBox,
    QCheckBox,
    QComboBox,
    QSpinBox,
    QPushButton,
    QLabel,
    QDialogButtonBox,
    QScrollArea,
    QWidget,
    QLineEdit,
    QFileDialog,
    QKeySequenceEdit,
    QMessageBox,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QAbstractItemView,
)
from PyQt6.QtGui import QKeySequence

# 260606-13: 화면 스타일(테마) 옵션
THEME_LABELS = [("auto", tr_noop("자동 (시스템 설정 따름)")), ("light", tr_noop("밝게 (화이트)")),
                ("dark", tr_noop("어둡게 (다크)"))]

# 261107-12(디자인 SOT §2.14, 사용자 결정): 왼쪽 목록 — (id, 이름, 묶음). 묶음 머리글 '일반'·'고급' 은 고를 수 없다.
PAGES = (
    ("general", tr_noop("일반"), "general"),
    ("view", tr_noop("보기·넘김"), "general"),
    ("tags", tr_noop("해시태그"), "general"),
    ("voice", tr_noop("읽기 음성"), "general"),     # 261108-28(영상·음성 SOT §1.10): 엔진·목소리·음질
    ("shortcuts", tr_noop("단축키"), "advanced"),
    ("ribbon", tr_noop("리본 메뉴"), "advanced"),
    ("external", tr_noop("외부 연결"), "advanced"),
    ("dict", tr_noop("사전"), "advanced"),          # 261107-17(단어장 SOT §11.1): 한국 전용 — 외부 연결과 같은 숨김
    ("recording", tr_noop("발표 녹화"), "advanced"),
    ("tuning", tr_noop("세부 조정"), "advanced"),
    ("addons", tr_noop("추가 기능"), "advanced"),     # 261211-94: 사진 보기·노트·주소록·열람 이력 — 제목 앞 사용 체크
    ("manage", tr_noop("관리"), "advanced"),
)
# 261211-94: 없앤 쪽을 기억한 창은 옮긴 쪽으로
OLD_PAGES = {"photo": "addons", "shots": "tuning"}
GROUP_NAMES = {"general": tr_noop("일반"), "advanced": tr_noop("고급")}


class _MtMemoryClearWorker(QObject):
    """261203-15(텍스트 창 SOT §11.8): 번역 기억을 배경에서 비운다 — 메인은 DB 를 열지 않는다(응답성 SOT §4 ⑤)."""
    done = pyqtSignal(int, bool)    # 비운 뒤 크기(바이트), 비웠나(261203-18 — 못 비웠으면 '지웠습니다' 를 띄우지 않는다)
    finished = pyqtSignal()

    def run(self):
        size, ok, mem = 0, False, None
        try:
            from viewer.study import mt_memory
            mem = mt_memory.default()
            ok = bool(mem.clear())
            size = mem.size_bytes()
        except Exception:
            pass
        finally:
            if mem is not None:
                try:
                    mem.close()             # 261204-1(SOT §11.8): 실패해도 이 스레드 연결을 닫는다
                except Exception:
                    pass
        self.done.emit(int(size), ok)
        self.finished.emit()


def mt_memory_size_text(nbytes: int) -> str:
    return tr("{mb:.1f}MB").format(mb=max(0, int(nbytes)) / (1024 * 1024))


def page_name(key: str) -> str:
    """목록 이름 — 문맥 'settings'(같은 원문 '일반' 이 파일 탭에서는 '저장 일반' 이라 번역이 다르다)."""
    return {
        "general": trp("settings", "일반"), "view": trp("settings", "보기·넘김"),
        "tags": trp("settings", "해시태그"), "voice": trp("settings", "읽기 음성"), "shortcuts": trp("settings", "단축키"),
        "ribbon": trp("settings", "리본 메뉴"), "external": trp("settings", "외부 연결"), "dict": trp("settings", "사전"), "recording": trp("settings", "발표 녹화"),
        "tuning": trp("settings", "세부 조정"), "addons": trp("settings", "추가 기능"), "manage": trp("settings", "관리"),
        "g:general": trp("settings", "일반"), "g:advanced": trp("settings", "고급"),
    }[key]
MIN_W, MIN_H = 640, 480
PAGE_ROLE = Qt.ItemDataRole.UserRole


def _small(text: str) -> QLabel:
    """묶음 아래 작은 글씨 풀이(디자인 SOT §2.14 — 체크박스 글자에 긴 설명 금지)."""
    lab = QLabel("<small>%s</small>" % text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color:#666;")
    lab.setProperty("settingsInfo", True)
    return lab


class AdvancedPanel(QWidget):
    """261025-2 → 261107-12(디자인 SOT §2.14): '고급 › 외부 연결' 쪽 — 외부 API 설정.
    인터넷 사전(표준국어대사전·온용어·법제처·KCSC·특허 키, 특허 PDF 저장 폴더)·번역(Claude)·API 키 표시.
    값 모양·저장·키 보호는 종전과 같다(마스터 §8.2.0) — 키 이름도 그대로. 둘 다 한국 전용(다국어 SOT §7)."""

    def __init__(self, prefs: dict, parent=None, check_login: bool = True):
        super().__init__(parent)
        self._prefs = dict(prefs)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # ── 인터넷 사전(단어장) ─────────────────────────── 260615-9(P11)
        from PyQt6.QtWidgets import QCheckBox as _QCb, QLineEdit as _QLe
        grp_od = QGroupBox(tr("인터넷 사전 (단어장)"))
        self.grp_online_dict = grp_od
        ol = QFormLayout(grp_od)
        self.chk_online_dict = _QCb(tr("인터넷 사전 포함"))
        self.chk_online_dict.setToolTip(tr("켜면 단어 편집기에서 온라인으로 조회합니다."))
        self.chk_online_dict.setChecked(bool(self._prefs.get("online_dict_enabled", False)))
        ol.addRow(self.chk_online_dict)
        self.ed_stdict_key = _QLe(str(self._prefs.get("stdict_key", "")))
        self.ed_stdict_key.setPlaceholderText(tr("표준국어대사전 오픈API 인증키 (무료 발급)"))
        ol.addRow(tr("표준국어대사전 키:"), self._keyrow(self.ed_stdict_key, "stdict"))
        self.ed_onterm_key = _QLe(str(self._prefs.get("onterm_key", "")))
        self.ed_onterm_key.setPlaceholderText(tr("국립국어원 온용어(전문용어) 오픈API 인증키 (무료 발급)"))
        ol.addRow(tr("온용어 키:"), self._keyrow(self.ed_onterm_key, "onterm"))
        _info_od = QLabel(tr("<small>영어 Free Dictionary·Tatoeba 예문은 키 없이 동작. "
                             "한국어 사전은 위 키 입력 시 사용.</small>"))
        _info_od.setWordWrap(True)           # 261009-10(디자인 SOT §2.14)
        ol.addRow(_info_od)
        layout.addWidget(grp_od)
        grp_od.setVisible(korea_only_visible())      # 한국 사전 키 — 한국 전용(다국어 SOT §7)
        # 261107-17(단어장 SOT §11.1): 위 '인터넷 사전 (단어장)' 은 환경설정 '고급 › 사전' 쪽이 옮겨 단다. 법령·KCSC·특허는 여기에
        grp_lw = QGroupBox(tr("법령·건설기준·특허"))
        self.grp_law = grp_lw
        ol = QFormLayout(grp_lw)
        self.ed_law_oc = _QLe(str(self._prefs.get("law_oc", "")))
        self.ed_law_oc.setPlaceholderText(tr("법제처 국가법령정보 OPEN API OC(이메일 ID, 무료)"))
        ol.addRow(tr("법제처 OC:"), self._keyrow(self.ed_law_oc, "law"))
        self.ed_kcsc_key = _QLe(str(self._prefs.get("kcsc_key", "")))   # 260618-37
        self.ed_kcsc_key.setPlaceholderText(tr("국가건설기준센터(KCSC) OPEN API 키 (무료 발급)"))
        ol.addRow(tr("KCSC 키:"), self._keyrow(self.ed_kcsc_key, "kcsc"))
        self.ed_kipo_key = _QLe(str(self._prefs.get("kipo_signkey", "")))   # 260618-43/44
        self.ed_kipo_key.setPlaceholderText(tr("KIPRIS Plus ServiceKey (특허 명칭·내용 검색)"))
        ol.addRow(tr("특허(KIPRIS) 키:"), self._keyrow(self.ed_kipo_key, "kipo"))
        # 260618-47: 특허(전자명세서) PDF 저장 폴더 + 찾아보기
        self.ed_patent_dir = _QLe(str(self._prefs.get("patent_save_dir", "")))
        self.ed_patent_dir.setPlaceholderText(tr("비우면 문서\\PolyPDF_특허"))
        _pw = QWidget(); _ph = QHBoxLayout(_pw); _ph.setContentsMargins(0, 0, 0, 0)
        _pbtn = QPushButton(tr("찾아보기"))
        _pbtn.clicked.connect(self._pick_patent_dir)
        _ph.addWidget(self.ed_patent_dir, 1); _ph.addWidget(_pbtn)
        ol.addRow(tr("특허 PDF 저장 폴더:"), _pw)
        layout.addWidget(grp_lw)
        grp_lw.setVisible(korea_only_visible())      # 법령·KCSC·KIPO 키 — 한국 전용(다국어 SOT §7)

        # ── 번역 (Claude) ─────────────────────────── 260621-P0 (PDF 번역·요약)
        try:
            from ..study import translate_api as _tapi
            _MODELS = _tapi.MODELS
            _DEFMODEL = _tapi.DEFAULT_MODEL
        except Exception:
            _MODELS = [("claude-opus-4-8", "Claude Opus 4.8", 5.0, 25.0)]
            _DEFMODEL = "claude-opus-4-8"
        grp_tr = QGroupBox(tr("번역 (Claude)"))
        self.grp_translate = grp_tr
        trl = QFormLayout(grp_tr)
        self.cmb_translate_auth = QComboBox()
        self.cmb_translate_auth.addItem(tr("API 키"), "api")
        self.cmb_translate_auth.addItem(tr("Claude 로그인 (구독·OAuth)"), "login")
        _cur_a = str(self._prefs.get("translate_auth", "api"))
        _ai = self.cmb_translate_auth.findData(_cur_a)
        self.cmb_translate_auth.setCurrentIndex(_ai if _ai >= 0 else 0)
        trl.addRow(tr("인증 방식:"), self.cmb_translate_auth)
        self.ed_anthropic_key = _QLe(str(self._prefs.get("anthropic_api_key", "")))
        self.ed_anthropic_key.setPlaceholderText(tr("sk-ant-… (로그인 모드면 비워둠)"))
        trl.addRow(tr("Claude API 키:"), self.ed_anthropic_key)
        self.cmb_translate_model = QComboBox()
        for mid, label, *_ in _MODELS:
            self.cmb_translate_model.addItem(tr(label), mid)
        _cur_m = str(self._prefs.get("translate_model", _DEFMODEL))
        _mi = self.cmb_translate_model.findData(_cur_m)
        self.cmb_translate_model.setCurrentIndex(_mi if _mi >= 0 else 0)
        trl.addRow(tr("번역 모델:"), self.cmb_translate_model)
        # 260621-P3: 구독 로그인 — 앱 내 'Claude 로그인' 버튼(ant 자동설치+브라우저)
        _lw = QWidget(); _lh = QHBoxLayout(_lw); _lh.setContentsMargins(0, 0, 0, 0)
        self.lbl_login_status = QLabel("")
        self.btn_ant_login = QPushButton(tr("Claude 로그인"))
        self.btn_ant_logout = QPushButton(tr("로그아웃"))
        self.btn_ant_login.clicked.connect(self._ant_login)
        self.btn_ant_logout.clicked.connect(self._ant_logout)
        _lh.addWidget(self.lbl_login_status, 1)
        _lh.addWidget(self.btn_ant_login)
        _lh.addWidget(self.btn_ant_logout)
        trl.addRow(tr("구독 로그인:"), _lw)

        # 260621-P3: 연결·인증 확인(무료 count_tokens — 크레딧 없이 토큰/인증 점검)
        _cw = QWidget(); _ch = QHBoxLayout(_cw); _ch.setContentsMargins(0, 0, 0, 0)
        self.lbl_conn_status = QLabel("")
        self.btn_test_conn = QPushButton(tr("연결 확인"))
        self.btn_test_conn.setToolTip(tr("입력한 키/로그인으로 Claude 에 연결·인증되는지 확인(무료)"))
        self.btn_test_conn.clicked.connect(self._test_translate_conn)
        _ch.addWidget(self.lbl_conn_status, 1)
        _ch.addWidget(self.btn_test_conn)
        trl.addRow(tr("연결 확인:"), _cw)

        self.chk_translate_consent = _QCb(tr("번역 시 본문 전송에 동의"))
        self.chk_translate_consent.setToolTip(tr("번역 시 논문 본문이 Anthropic(Claude) 서버로 전송됨에 동의"))
        self.chk_translate_consent.setChecked(bool(self._prefs.get("translate_consent", False)))
        trl.addRow(self.chk_translate_consent)
        _hlp_tr = QLabel(
            tr("<small><b>API 키</b>: 콘솔(console.anthropic.com)에서 발급·과금 설정. 가장 안정적.<br>"
               "<b>Claude 로그인</b>: 콘솔 키 없이 구독 계정 사용 — 위 <b>[Claude 로그인]</b> 버튼을 누르면 "
               "필요 시 Anthropic CLI 를 자동 설치하고 <b>브라우저로 로그인</b>합니다(터미널 불필요).<br>"
               "<b>주의</b>: 번역(Messages API)은 <b>API 크레딧</b>이 필요합니다 — Claude 구독(Pro/Max)은 "
               "API 사용에 적용되지 않으니, console.anthropic.com → Billing 에서 크레딧을 충전하세요. "
               "민감 문서 전송에 주의.</small>"))
        _hlp_tr.setWordWrap(True)
        trl.addRow(_hlp_tr)
        layout.addWidget(grp_tr)
        grp_tr.setVisible(korea_only_visible())      # 영→한 번역 — 한국 전용(사용자 결정 261008-25)
        self.cmb_translate_auth.currentIndexChanged.connect(self._on_translate_auth_changed)
        self._login_checked = False
        self._on_translate_auth_changed()
        if check_login:
            self.check_login_once()

        # 260621-P3: 모든 API 키를 *** 로 가림 + '키 표시' 토글
        self._key_edits = [self.ed_stdict_key, self.ed_onterm_key,
                           self.ed_law_oc, self.ed_kcsc_key, self.ed_kipo_key,
                           self.ed_anthropic_key]
        for _e in self._key_edits:
            _e.setEchoMode(_QLe.EchoMode.Password)
        self.chk_show_keys = _QCb(tr("API 키 표시"))
        self.chk_show_keys.setToolTip(tr("체크를 풀면 키를 *** 로 가립니다."))
        self.chk_show_keys.setChecked(False)
        self.chk_show_keys.toggled.connect(self._toggle_show_keys)
        layout.addWidget(self.chk_show_keys)
        self.chk_show_keys.setVisible(korea_only_visible())
        layout.addStretch(1)

    def has_visible(self) -> bool:
        """한국 전용 묶음이 숨으면 남는 것이 없다 — 환경설정 목록에서 '외부 연결' 을 숨긴다(디자인 SOT §2.14)."""
        return korea_only_visible()

    def _toggle_show_keys(self, on):
        from PyQt6.QtWidgets import QLineEdit as _QLe
        m = _QLe.EchoMode.Normal if on else _QLe.EchoMode.Password
        for _e in self._key_edits:
            _e.setEchoMode(m)

    def _pick_patent_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr("특허 PDF 저장 폴더 선택"), self.ed_patent_dir.text().strip() or "")
        if d:
            self.ed_patent_dir.setText(d)

    def check_login_once(self) -> None:
        """로그인 상태 조회는 쪽을 처음 볼 때 한 번(응답성 SOT §5 — `ant_cli` 조회가 메인을 잡지 않게 미룬다)."""
        if self._login_checked:
            return
        self._login_checked = True
        self._refresh_login_status()

    # ── 번역 구독 로그인(ant) ──────────────────────────── 260621-P3
    def _on_translate_auth_changed(self):
        login = (self.cmb_translate_auth.currentData() == "login")
        for w in (self.lbl_login_status, self.btn_ant_login, self.btn_ant_logout):
            w.setEnabled(login)
        self.ed_anthropic_key.setEnabled(not login)
        if login and self._login_checked:
            self._refresh_login_status()
        elif not login:
            self.lbl_login_status.setText("")

    def _refresh_login_status(self):
        if self.cmb_translate_auth.currentData() != "login":
            self.lbl_login_status.setText("")
            return
        try:
            from ..study import ant_cli
        except Exception:
            self.lbl_login_status.setText(tr("모듈 없음"))
            return
        if not ant_cli.is_installed():
            self.lbl_login_status.setText(tr("<span style='color:#888'>미설치 — [Claude 로그인]을 누르세요</span>"))
        elif ant_cli.is_logged_in():
            self.lbl_login_status.setText(tr("<span style='color:#0a0'>로그인됨 ✓</span>"))
        else:
            self.lbl_login_status.setText(tr("<span style='color:#c60'>로그인 필요</span>"))

    def _ant_login(self):
        self.btn_ant_login.setEnabled(False)
        self.lbl_login_status.setText(tr("준비 중…"))
        self._ant_worker = _AntLoginWorker()
        self._ant_worker.progress.connect(self.lbl_login_status.setText)
        self._ant_worker.done.connect(self._on_ant_login_done)
        self._ant_worker.start()

    def _on_ant_login_done(self, ok: bool, msg: str):
        self.btn_ant_login.setEnabled(True)
        if ok:
            QMessageBox.information(self, tr("Claude 로그인"), tr("로그인되었습니다. 이제 번역을 사용할 수 있습니다."))
        else:
            QMessageBox.warning(self, tr("Claude 로그인"), tr('로그인하지 못했습니다.\n{msg}').format(msg=msg or ''))
        self._login_checked = True
        self._refresh_login_status()

    def _ant_logout(self):
        try:
            from ..study import ant_cli
            ant_cli.logout()
        except Exception:
            pass
        self._refresh_login_status()

    def _keyrow(self, edit, kind):
        """260621-P3: [키 입력칸 | 확인 버튼 | 상태] 한 줄 위젯(외부 API 키 확인용)."""
        w = QWidget(); h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
        btn = QPushButton(tr("확인")); btn.setFixedWidth(46)
        lbl = QLabel(""); lbl.setMinimumWidth(70)
        h.addWidget(edit, 1); h.addWidget(btn); h.addWidget(lbl)
        btn.clicked.connect(lambda: self._do_verify_key(kind, edit, btn, lbl))
        return w

    def _do_verify_key(self, kind, edit, btn, lbl):
        key = edit.text().strip()
        if not key:
            lbl.setText(tr("<span style='color:#c00'>키 없음</span>"))
            return
        btn.setEnabled(False)
        lbl.setText(tr("확인 중…"))
        if not hasattr(self, "_verify_workers"):
            self._verify_workers = []
        w = _KeyVerifyWorker(kind, key)
        self._verify_workers.append(w)

        def _fin(ok, msg, b=btn, l=lbl, ww=w):
            b.setEnabled(True)
            color = "#0a0" if ok else "#c00"
            mark = "✓" if ok else "✗"
            l.setText(f"<span style='color:{color}'>{mark} {msg[:16]}</span>")
            l.setToolTip(msg)
            try:
                self._verify_workers.remove(ww)
            except Exception:
                pass
        w.done.connect(_fin)
        w.start()

    def _test_translate_conn(self):
        """현재 입력값(키·모델·인증)으로 연결·인증 확인(저장 전에도 테스트 가능)."""
        auth = self.cmb_translate_auth.currentData()
        key = self.ed_anthropic_key.text().strip()
        model = self.cmb_translate_model.currentData()
        self.btn_test_conn.setEnabled(False)
        self.lbl_conn_status.setText(tr("확인 중…"))
        self._conn_worker = _ConnTestWorker(key, model, auth)
        self._conn_worker.done.connect(self._on_conn_test_done)
        self._conn_worker.start()

    def _on_conn_test_done(self, n: int, dbg: list):
        self.btn_test_conn.setEnabled(True)
        if n >= 0:
            self.lbl_conn_status.setText(
                tr("<span style='color:#0a0'>정상 ✓ (입력 토큰 {n}) — 번역은 API 크레딧 필요</span>").format(n=n))
        else:
            msg = (dbg[-1] if dbg else tr("실패"))
            self.lbl_conn_status.setText(tr("<span style='color:#c00'>실패: {msg}</span>").format(msg=msg))

    def result_prefs(self) -> dict:
        return {
            # 260615-9(P11): 인터넷 사전
            "online_dict_enabled": self.chk_online_dict.isChecked(),
            "stdict_key": self.ed_stdict_key.text().strip(),
            "onterm_key": self.ed_onterm_key.text().strip(),
            "law_oc": self.ed_law_oc.text().strip(),
            "kcsc_key": self.ed_kcsc_key.text().strip(),   # 260618-37
            "kipo_signkey": self.ed_kipo_key.text().strip(),   # 260618-43
            "patent_save_dir": self.ed_patent_dir.text().strip(),   # 260618-47
            # 260621-P0: 번역(Claude)
            "translate_auth": self.cmb_translate_auth.currentData(),
            "anthropic_api_key": self.ed_anthropic_key.text().strip(),
            "translate_model": self.cmb_translate_model.currentData(),
            "translate_consent": self.chk_translate_consent.isChecked(),
        }


def _list_devices_job(ffmpeg_cfg: str) -> list:
    """261201-16: 배경에서 — ffmpeg 찾기·dshow 장치 목록(영상·음성 SOT §2.1 ⑤)."""
    from viewer import recorder
    return recorder.list_audio_devices(recorder.find_ffmpeg(ffmpeg_cfg))


class RecordingPanel(QWidget):
    """261025-6 → 261107-12(디자인 SOT §2.14): '고급 › 발표 녹화' 쪽 — 종전 '화면+음성 녹화 (발표 전체화면)' 묶음.
    키 이름·값 모양은 그대로(영상·음성 SOT)."""

    def __init__(self, prefs: dict, parent=None, host=None):
        super().__init__(parent)
        self._prefs = dict(prefs)
        self._host = host
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self._build_recording_group(v)
        v.addStretch(1)

    # ── 260609-17(F4): 화면+음성 녹화 설정 ───────────────────
    def _build_recording_group(self, layout):
        grp = QGroupBox(tr("화면+음성 녹화 (발표 전체화면)"))
        self._grp_rec = grp
        f = QFormLayout(grp)

        self.ed_rec_dir = QLineEdit(str(self._prefs.get("recording_dir", "")))
        self.ed_rec_dir.setPlaceholderText(tr("비우면 현재 책갈피 폴더에 저장"))
        b_dir = QPushButton(tr("찾기")); b_dir.clicked.connect(self._pick_rec_dir)
        # 260628(UI): 래퍼 QWidget 의 기본 여백 때문에 입력칸이 안쪽으로 밀렸다 → 여백 0·간격 4
        _w1 = QWidget()
        rd = QHBoxLayout(_w1)
        rd.setContentsMargins(0, 0, 0, 0); rd.setSpacing(4)
        rd.addWidget(self.ed_rec_dir, 1); rd.addWidget(b_dir)
        f.addRow(tr("저장 위치:"), _w1)

        self.cmb_audio = QComboBox()
        for v, t in [("none", tr("영상만(소리 없음)")), ("mic", tr("마이크")),
                     ("system", tr("시스템 소리")), ("both", tr("마이크 + 시스템"))]:
            self.cmb_audio.addItem(t, v)
        am = str(self._prefs.get("recording_audio_mode", "mic"))
        _ai = self.cmb_audio.findData(am)
        self.cmb_audio.setCurrentIndex(_ai if _ai >= 0 else 1)
        f.addRow(tr("오디오:"), self.cmb_audio)

        self.cmb_mic = QComboBox(); self.cmb_mic.setEditable(True)
        self.cmb_mic.setEditText(str(self._prefs.get("recording_mic", "")))
        self.cmb_sys = QComboBox(); self.cmb_sys.setEditable(True)
        self.cmb_sys.setEditText(str(self._prefs.get("recording_system", "")))
        b_dev = QPushButton(tr("오디오 장치 새로고침")); b_dev.clicked.connect(self._refresh_devices)
        self._b_rec_dev = b_dev
        f.addRow(tr("마이크 장치:"), self.cmb_mic)
        f.addRow(tr("시스템 장치:"), self.cmb_sys)
        f.addRow("", b_dev)

        # 260618-18: 'ffmpeg 경로' 입력 제거 — ffmpeg 은 설치 폴더에 동봉/복사되어 자동 탐색됨.
        keys = list(self._prefs.get("recording_keys", []) or [])
        self.ks_rec = QKeySequenceEdit(QKeySequence(keys[0]) if len(keys) > 0 and keys[0]
                                       else QKeySequence("Ctrl+R"))
        self.ks_recstop = QKeySequenceEdit(QKeySequence(keys[1]) if len(keys) > 1 and keys[1]
                                           else QKeySequence("Ctrl+Shift+R"))
        f.addRow(tr("녹화/재개 단축키:"), self.ks_rec)
        f.addRow(tr("중지 단축키:"), self.ks_recstop)

        b_test = QPushButton(tr("녹화 테스트 (3초)")); b_test.clicked.connect(self._on_rec_test)
        self._b_rec_test = b_test
        f.addRow("", b_test)
        info = QLabel(tr("<small>코덱 H.264/AAC·192kbps·30fps·CQ23 고정. 시스템 소리는 "
                         "Stereo Mix 또는 가상 오디오 장치가 있어야 녹음됩니다.</small>"))
        info.setWordWrap(True); info.setStyleSheet("color:#666;")
        f.addRow(info)
        layout.addWidget(grp)

    def _pick_rec_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr("녹화 저장 폴더"), self.ed_rec_dir.text())
        if d:
            self.ed_rec_dir.setText(d)

    def _refresh_devices(self):
        """261201-16(영상·음성 SOT §2.1 ⑤): ffmpeg 장치 목록(이 PC 0.8~3.4초, 상한 15초)은 배경 — 끝나면 `_devices_listed`."""
        from viewer.present_controller import run_rec_call
        b = self._b_rec_dev
        b.setEnabled(False)
        b.setText(tr("오디오 장치 찾는 중…"))
        run_rec_call(_list_devices_job, self._prefs.get("ffmpeg_path", ""), done=self._devices_listed)

    def _devices_listed(self, devs):
        from viewer.recorder import guess_mic_device, guess_system_device
        b = self._b_rec_dev
        b.setEnabled(True)
        b.setText(tr("오디오 장치 새로고침"))
        if isinstance(devs, Exception) or not isinstance(devs, list):
            devs = []
        if not self.window().isVisible():
            return                      # 그새 창이 닫혔다
        if not devs:
            QMessageBox.information(self, tr("오디오 장치"),
                                    tr("오디오 입력 장치를 찾지 못했습니다(ffmpeg 확인)."))
            return
        cur_m, cur_s = self.cmb_mic.currentText(), self.cmb_sys.currentText()
        for cmb in (self.cmb_mic, self.cmb_sys):
            cmb.clear()
            cmb.addItem("")
            for d in devs:
                cmb.addItem(d)
        self.cmb_mic.setEditText(cur_m or guess_mic_device(devs))
        self.cmb_sys.setEditText(cur_s or guess_system_device(devs))

    def _on_rec_test(self):
        if self._host is None or not hasattr(self._host, "_start_rec_test"):
            return
        # 현재 값으로 임시 반영 후 테스트
        self._host._prefs["recording_audio_mode"] = self.cmb_audio.currentData()
        self._host._prefs["recording_mic"] = self.cmb_mic.currentText().strip()
        self._host._prefs["recording_system"] = self.cmb_sys.currentText().strip()
        # 261201-16(영상·음성 SOT §2.1 ⑤): 3초 녹화는 배경 — 도는 동안 단추를 끈다. 합격 결과 기록(260611-25)은 호스트가
        b = self._b_rec_test
        b.setEnabled(False)
        b.setText(tr("녹화 테스트 중…"))
        self._host._start_rec_test(self._rec_test_done)

    def _rec_test_done(self, ok, msg):
        b = self._b_rec_test
        b.setEnabled(True)
        b.setText(tr("녹화 테스트 (3초)"))
        if self.window().isVisible():
            (QMessageBox.information if ok else QMessageBox.warning)(self, tr("녹화 테스트"), msg)

    def result_prefs(self) -> dict:
        return {
            # 260609-17(F4): 녹화
            "recording_dir": self.ed_rec_dir.text().strip(),
            "recording_audio_mode": self.cmb_audio.currentData(),
            "recording_mic": self.cmb_mic.currentText().strip(),
            "recording_system": self.cmb_sys.currentText().strip(),
            "recording_keys": [self.ks_rec.keySequence().toString(),
                               self.ks_recstop.keySequence().toString()],
            "ffmpeg_path": str(self._prefs.get("ffmpeg_path", "")),   # 260618-18: UI 제거, 기존값 보존
        }


class _PanelDialog(QDialog):
    """판 하나를 담은 창(호환 — 앱은 환경설정 한 창을 쓴다, `open_sub_settings`). 속성은 판으로 넘긴다."""

    _title = ""

    def __init__(self, panel: QWidget, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr(self._title))
        self.setMinimumWidth(440)
        self.panel = panel
        v = QVBoxLayout(self)
        area = QScrollArea(); area.setWidgetResizable(True)
        area.setWidget(panel)
        v.addWidget(area, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(520, 600)

    def __getattr__(self, name):
        panel = self.__dict__.get("panel")
        if panel is not None and not name.startswith("__"):
            return getattr(panel, name)
        raise AttributeError(name)

    def result_prefs(self) -> dict:
        return self.panel.result_prefs()


class AdvancedSettingsDialog(_PanelDialog):
    _title = tr_noop("외부 연결")

    def __init__(self, prefs: dict, parent=None):
        super().__init__(AdvancedPanel(prefs), parent)


class RecordingSettingsDialog(_PanelDialog):
    _title = tr_noop("발표 녹화")

    def __init__(self, prefs: dict, parent=None, host=None):
        super().__init__(RecordingPanel(prefs, host=host), parent)


def open_sub_settings(cls, host, parent, saved_msg: str = "", local_prefs=None):
    """261107-12(디자인 SOT §2.14): 따로 뜨던 창은 없다 — 환경설정 한 창의 그 항목으로 연다(`open_settings(page=…)`).
    host 가 없으면(검사) 종전처럼 판 하나를 담은 창. 연 창을 돌려준다."""
    page = "recording" if cls is RecordingSettingsDialog else "external"
    if host is not None and hasattr(host, "open_settings"):
        return host.open_settings(page=page, parent=parent)
    base = dict(local_prefs or {})
    dlg = cls(base, parent, host=host) if cls is RecordingSettingsDialog else cls(base, parent)
    if dlg.exec() == QDialog.DialogCode.Accepted and local_prefs is not None:
        local_prefs.update(dlg.result_prefs())
    return dlg


class SettingsDialog(QDialog):
    """261107-12(디자인 SOT §2.14, 사용자 결정): 환경설정 — 왼쪽 목록(일반/고급) + 쪽, 위에 '설정 찾기', 아래 [확인][적용][취소].
    설정 키는 하나도 바꾸지 않는다(배치만). 저장은 host 의 `_settings_apply` 한 길."""

    def __init__(self, prefs: dict, parent=None, host=None, page: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("환경설정"))
        self._prefs = dict(prefs)
        self._host = host       # 260609-17(F4): 녹화 테스트·장치 조회·저장용
        self._extra_results = []         # 해시태그 내용 등 — add_result_fn
        self._lazy = {}                  # 261201-7: 쪽 id → [(채우기, 감쌀 위젯)] — 그 쪽을 처음 볼 때(add_lazy)
        self._hits = {}                  # 찾기로 강조한 위젯 → 원래 스타일
        self.setMinimumSize(MIN_W, MIN_H)

        outer = QVBoxLayout(self)
        self._outer = outer
        # ── 설정 찾기 ──
        self.ed_search = QLineEdit()
        from viewer.widgets.search_ghost import SearchGhost   # 261117-42(검색창 SOT §6.1): 찾은 글은 떠나면 흐리게
        SearchGhost(self.ed_search, instant=True)
        self.ed_search.setPlaceholderText(tr("설정 찾기"))
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._on_search)
        outer.addWidget(self.ed_search)

        body = QHBoxLayout()
        outer.addLayout(body, 1)
        self.nav = QListWidget()
        self.nav.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        body.addWidget(self.nav)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)

        self._page_index = {}            # id → stack 번호
        self._page_items = {}            # id → 목록 줄
        self._scrolls = {}               # id → QScrollArea
        self._group_items = {}
        last_group = None
        for pid, name, group in PAGES:
            if group != last_group:
                hi = QListWidgetItem(page_name("g:" + group))
                hi.setFlags(Qt.ItemFlag.NoItemFlags)       # 머리글 — 고를 수 없다
                f = hi.font(); f.setBold(True); hi.setFont(f)
                self.nav.addItem(hi)
                self._group_items[group] = hi
                last_group = group
            it = QListWidgetItem("   " + page_name(pid))
            it.setData(PAGE_ROLE, pid)
            self.nav.addItem(it)
            self._page_items[pid] = it
            sc = QScrollArea(); sc.setWidgetResizable(True)
            sc.setFrameShape(QScrollArea.Shape.NoFrame)
            content = QWidget(); lay = QVBoxLayout(content)
            sc.setWidget(content)
            self._scrolls[pid] = sc
            self._page_index[pid] = self.stack.addWidget(sc)
            getattr(self, "_build_" + pid)(lay)
            lay.addStretch(1)
        fm = self.nav.fontMetrics()
        self.nav.setFixedWidth(max(fm.horizontalAdvance(self.nav.item(i).text()) for i in range(self.nav.count())) + 36)
        self.nav.currentItemChanged.connect(self._on_nav)

        # ── 단추 ──
        self.btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Apply
                                     | QDialogButtonBox.StandardButton.Cancel, self)
        self.btn_ok = self.btns.button(QDialogButtonBox.StandardButton.Ok)
        self.btn_apply = self.btns.button(QDialogButtonBox.StandardButton.Apply)
        self.btn_cancel = self.btns.button(QDialogButtonBox.StandardButton.Cancel)
        self.btns.accepted.connect(self.accept)
        self.btns.rejected.connect(self.reject)
        self.btn_apply.clicked.connect(self.apply)
        outer.addWidget(self.btns)

        from PyQt6.QtGui import QShortcut
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self.ed_search.setFocus(), self.ed_search.selectAll()))
        QShortcut(QKeySequence("Ctrl+Tab"), self, activated=lambda: self._step_page(+1))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self, activated=lambda: self._step_page(-1))

        self._on_restore_toggled(self.rb_start_last.isChecked())
        self._page_items["external"].setHidden(not self.adv.has_visible())
        self._page_items["dict"].setHidden(not self.adv.has_visible())     # 261107-17: 한국 전용 — 같은 규칙
        # 261009-14(디자인 SOT §2.14): 콤보는 가장 긴 항목이 아니라 최소 길이만 요구한다
        for _cb in self.findChildren(QComboBox):
            _cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            _cb.setMinimumContentsLength(14)
        self._connect_changes()
        from viewer.widgets.tag_rules_panel import attach as _attach_tag_rules
        _attach_tag_rules(self)              # 261107-10(태그 SOT §5.8): '해시태그 내용 자리' — 형식 낱말·별칭·사진 종류
        self._applied = self.result_prefs()
        self._update_dirty()

        mem = (host._prefs.get("settings_window") if host is not None and isinstance(getattr(host, "_prefs", None), dict)
               else None) or {}
        try:
            self.resize(max(MIN_W, int(mem.get("w", 760))), max(MIN_H, int(mem.get("h", 560))))
        except (TypeError, ValueError):
            self.resize(760, 560)
        self.open_page(page or mem.get("page") or "general")
        self._fit_width_to_content()
        self._fitted_on_show = False

    # ── 쪽 만들기 ──────────────────────────────────────────────
    def _build_general(self, layout):
        # 언어 — 261009-10(다국어 SOT §4): 묶음 이름을 두 언어로(어느 언어 화면에서도 읽힌다)
        grp_lang = QGroupBox(tr("언어 / Language"))
        ll = QFormLayout(grp_lang)
        from viewer import i18n as _i18n
        self.cmb_language = QComboBox()
        for _code, _name, _status in _i18n.available_languages():
            self.cmb_language.addItem(_name if _status == "complete" else _name + " (β)", _code)
        _cur_lang = str(self._prefs.get("language") or _i18n.language())
        _li = self.cmb_language.findData(_cur_lang)
        self.cmb_language.setCurrentIndex(_li if _li >= 0 else 0)
        ll.addRow(tr("화면 언어 (다시 시작 뒤):"), self.cmb_language)
        layout.addWidget(grp_lang)

        grp_theme = QGroupBox(tr("테마"))
        tl = QFormLayout(grp_theme)
        self.cmb_theme = QComboBox()
        for _val, _lbl in THEME_LABELS:
            self.cmb_theme.addItem(tr(_lbl), _val)
        cur = str(self._prefs.get("theme", "auto"))
        vals = [v for v, _ in THEME_LABELS]
        self.cmb_theme.setCurrentIndex(vals.index(cur) if cur in vals else 0)
        tl.addRow(tr("테마:"), self.cmb_theme)
        layout.addWidget(grp_theme)

        # 시작 — 260906-3(사용자 결정): 파일·폴더를 지정하지 않고 실행했을 때 무엇을 열지 — 3택
        grp_start = QGroupBox(tr("시작"))
        gl = QVBoxLayout(grp_start)
        from PyQt6.QtWidgets import QRadioButton, QButtonGroup
        self.rb_start_last = QRadioButton(tr("마지막에 열었던 폴더·파일 열기 (기본)"))
        self.rb_start_path = QRadioButton(tr("지정한 폴더·파일 열기:"))
        self.rb_start_none = QRadioButton(tr("아무것도 열지 않고 빈 화면으로 시작"))
        self._start_group = QButtonGroup(self)
        for _rb in (self.rb_start_last, self.rb_start_path, self.rb_start_none):
            self._start_group.addButton(_rb)
        _sm = str(self._prefs.get("startup_mode", "last"))
        {"path": self.rb_start_path, "none": self.rb_start_none}.get(_sm, self.rb_start_last).setChecked(True)
        gl.addWidget(self.rb_start_last)
        prow = QHBoxLayout()
        prow.addWidget(self.rb_start_path)
        self.ed_startup_path = QLineEdit(str(self._prefs.get("startup_path", "") or ""))
        self.ed_startup_path.setPlaceholderText(tr("폴더 또는 PDF 파일 경로"))
        prow.addWidget(self.ed_startup_path, 1)
        _bf = QPushButton(tr("폴더")); _bf.clicked.connect(self._pick_startup_folder)
        _bf.setToolTip(tr("시작 시 열 폴더 선택"))
        _bp = QPushButton(tr("파일")); _bp.clicked.connect(self._pick_startup_file)
        _bp.setToolTip(tr("시작 시 열 PDF 선택"))
        prow.addWidget(_bf); prow.addWidget(_bp)
        gl.addLayout(prow)
        gl.addWidget(self.rb_start_none)
        # 종전 키(`restore_session`)는 다운그레이드 호환으로만 저장한다 — 화면에는 없다.
        self.rb_start_last.toggled.connect(self._on_restore_toggled)
        self.chk_last_page = QCheckBox(tr("복원 시 마지막으로 본 페이지 열기 (해제 = 첫 페이지)"))
        self.chk_last_page.setChecked(bool(self._prefs.get("restore_last_page", True)))
        gl.addWidget(self.chk_last_page)
        # 260822: PolyPDF 시작 모드 — 편집 / 보기 (기본 = 편집)
        mrow = QHBoxLayout()
        mrow.addWidget(QLabel(tr("PolyPinax 시작 모드:")))
        self.cmb_open_mode = QComboBox()
        self.cmb_open_mode.addItem(tr("편집 모드 (수정·저장 가능)"), "edit")
        self.cmb_open_mode.addItem(tr("보기 모드 (읽기 전용)"), "view")
        self.cmb_open_mode.setCurrentIndex(0 if bool(self._prefs.get("open_edit_mode", True)) else 1)
        mrow.addWidget(self.cmb_open_mode, 1)
        gl.addLayout(mrow)
        layout.addWidget(grp_start)



        # 261204-13(책갈피창·저장 SOT §4.7.16 '하이라이트', 사용자 결정): [저장] 이 넣는 하이라이트 주석의 작성자(/T) — 비면 Windows 사용자 이름
        grp_annot = QGroupBox(tr("PDF 주석"))
        al = QFormLayout(grp_annot)
        self.ed_annot_author = QLineEdit(str(self._prefs.get("annot_author", "") or ""))
        import os as _os
        self.ed_annot_author.setPlaceholderText(_os.environ.get("USERNAME") or "")
        self.ed_annot_author.setToolTip(tr("저장할 때 PDF 에 넣는 하이라이트 주석의 작성자입니다. 다른 프로그램의 주석 목록에 보입니다. 비우면 Windows 사용자 이름."))
        al.addRow(tr("작성자 이름:"), self.ed_annot_author)
        layout.addWidget(grp_annot)


        self._pic = self._prefs.get("picture") if isinstance(self._prefs.get("picture"), dict) else {}

    def _pick_dir_into(self, ed, title):
        d = QFileDialog.getExistingDirectory(self, title, ed.text().strip())
        if d:
            ed.setText(d)

    # ── 노트 동기화 단추 (261211-57 P6, 노트 SOT §14) — 실체는 viewer.notes.sync_sched(누를 때만 들여옴) ──
    def _notes_acct_refresh(self):
        """연결 상태 한 줄 — 토큰 파일만 본다(네트워크 없음, 동기화 모듈을 들여오지 않음)."""
        import json as _json
        from viewer import settings_store as _ss
        try:
            d = _json.loads((_ss.settings_dir() / "notes_google.json").read_text(encoding="utf-8")) or {}
        except Exception:
            d = {}
        on = bool(d.get("refresh"))
        self.lbl_notes_acct.setText(tr("연결됨: {email}").format(email=d.get("email") or "—") if on else tr("구글 계정이 연결되지 않았습니다."))
        self.btn_notes_connect.setText(tr("연결 끊기") if on else tr("구글 계정 연결"))
        self.btn_notes_wipe.setEnabled(on)

    def _notes_connect(self):
        from viewer.notes import sync, sync_sched
        if sync.auth().connected():
            if QMessageBox.question(self, tr("노트 동기화"), tr("구글 계정 연결을 끊을까요? 이 컴퓨터의 노트는 그대로입니다.")) \
                    == QMessageBox.StandardButton.Yes:
                sync_sched.bg_call(self, tr("연결 끊기"), sync.auth().disconnect)
        else:
            sync_sched.connect_account(self)
        self._notes_acct_refresh()

    def _notes_call(self, name, ctl=False):
        from viewer.notes import sync_sched
        fn = getattr(sync_sched, name)
        if ctl:
            fn(self, getattr(self._host, "_notes_ctl", None))
        else:
            fn(self)

    def _build_view(self, layout):
        # 261211-94(디자인 SOT §2.14, 사용자 지시): '리본 메뉴' 를 '페이지 이동' 위로, 이름 '리본' → '리본 메뉴'
        grp_rb = QGroupBox(tr("리본 메뉴"))
        rl = QVBoxLayout(grp_rb)
        self.chk_show_panel_toolbar = QCheckBox(tr("리본 메뉴 보이기"))
        self.chk_show_panel_toolbar.setChecked(bool(self._prefs.get("show_panel_toolbar", True)))
        rl.addWidget(self.chk_show_panel_toolbar)
        rl.addWidget(_small(tr("해제하면 메인 뷰어 세로 공간이 늘어납니다. 메뉴 탭을 누르면 리본이 잠깐 보이고, "
                               "명령을 고르거나 다른 곳을 누르면 다시 숨습니다. 탭 줄을 우클릭해도 바꿀 수 있습니다.")))
        # 261211-95(사진 보기 SOT §4.1·디자인 SOT §4.5, 사용자 지시 '아이콘을 만들어서 선택할 수 있게'): 지금 모드 표시 모양
        from viewer.widgets import mode_mark as _mm
        row_mm = QHBoxLayout()
        row_mm.addWidget(QLabel(tr("지금 모드 표시:")))
        self.cmb_mode_mark = QComboBox()
        self.cmb_mode_mark.setObjectName("cmb_mode_mark")
        for k in _mm.SHAPES:
            self.cmb_mode_mark.addItem(_mm.mark_icon(k), tr(_mm.NAMES[k]), k)
        i = self.cmb_mode_mark.findData(_mm.norm(self._prefs.get("mode_mark")))
        self.cmb_mode_mark.setCurrentIndex(max(0, i))
        row_mm.addWidget(self.cmb_mode_mark)
        row_mm.addStretch(1)
        rl.addLayout(row_mm)
        rl.addWidget(_small(tr("탭 줄 맨 왼쪽 모드 아이콘(PDF·사진) 아래에 지금 모드를 은은하게 표시합니다.")))
        layout.addWidget(grp_rb)

        grp = QGroupBox(tr("페이지 이동"))     # 261211-94: 종전 '넘김'
        pl = QVBoxLayout(grp)
        # 260914-1(입력 SOT §2.9·§2.10): 페이지 이동 방식 · 쪽 넘김 애니메이션
        row_psm = QHBoxLayout()
        row_psm.addWidget(QLabel(tr("페이지 이동 방식:")))
        self.cmb_page_scroll_mode = QComboBox()
        self.cmb_page_scroll_mode.addItem(tr("한 쪽씩"), "page")
        self.cmb_page_scroll_mode.addItem(tr("이어 보기 (앞뒤 쪽을 붙여 조금씩 스크롤)"), "continuous")
        self.cmb_page_scroll_mode.setCurrentIndex(
            1 if self._prefs.get("page_scroll_mode", "page") == "continuous" else 0)
        row_psm.addWidget(self.cmb_page_scroll_mode, 1)
        pl.addLayout(row_psm)
        pl.addWidget(_small(tr("이어 보기는 지금 쪽 위아래에 이전·다음 쪽을 붙여 보여 주고, 화면 가운데에 "
                               "온 쪽을 지금 쪽으로 삼습니다(텍스트 창도 그 쪽을 따라갑니다). "
                               "2쪽 보기와 캡처 보기는 한 쪽씩입니다.")))
        self.chk_page_flip_anim = QCheckBox(tr("쪽 넘김 애니메이션 (한 쪽씩일 때 위아래로 밀기)"))
        self.chk_page_flip_anim.setChecked(self._prefs.get("page_flip_anim", True) is not False)
        pl.addWidget(self.chk_page_flip_anim)
        # 260609-2 · 260912-6(입력 SOT §2.4): 경계 이동 스위치 — 물음은 그 안의 확인
        self.chk_cross_file_nav = QCheckBox(tr("마지막/첫 페이지에서 다음·이전 파일로 이동 (책갈피창 순서)"))
        self.chk_cross_file_nav.setChecked(self._prefs.get("cross_file_nav", True) is not False)   # 미설정=켜짐
        pl.addWidget(self.chk_cross_file_nav)
        pl.addWidget(_small(tr("켜면 마지막 페이지에서 '다음'을 누를 때 다음 파일의 이름과 첫 쪽을 "
                               "보여 주고 물은 뒤에 옮깁니다(첫 페이지에서 '이전' 도 같습니다). "
                               "책갈피창에서 항목을 골라 옮길 때는 물지 않습니다. 끄면 경계에서 아예 옮기지 않습니다.")))
        layout.addWidget(grp)

    def _build_tags(self, layout):
        grp = QGroupBox(tr("자동 해시태그"))
        gl = QVBoxLayout(grp)
        # 태그 SOT §3.5: PDF 자동 부여 — 기본 켬(261113-10 덧붙임, 종전 260830 옵트인). 체크·안내는 해시태그 내용 패널의
        #   '자동 해시태그 (PDF 모드)' 묶음 맨 위로 옮긴다(`tag_rules_panel.attach`) — 패널이 없을 때만 여기 남는다
        self.chk_auto_tag = QCheckBox(tr("파일 해시태그·키워드 자동 부여"))
        self.chk_auto_tag.setChecked(bool(self._prefs.get("auto_tag_enabled", True)))
        gl.addWidget(self.chk_auto_tag)
        self.lbl_auto_tag_note = _small(tr("인덱싱 뒤 백그라운드에서 붙입니다. 자동 태그는 ·# 로 구분되고, "
                                           "도구 탭 '태그 ▾' 에서 되돌릴 수 있습니다."))
        gl.addWidget(self.lbl_auto_tag_note)
        # 261105-6(태그 SOT §5.7, 사용자 결정): 사진 자동 태그 — 기본 켬
        self.chk_photo_tag = QCheckBox(tr("사진 자동 해시태그 (촬영일·지역·장비·스크린샷)"))
        self.chk_photo_tag.setChecked(bool(self._prefs.get("photo_auto_tag", True)))
        gl.addWidget(self.chk_photo_tag)
        self.chk_photo_kind = QCheckBox(tr("사진 종류도 구분 (영수증·명함·서류 — 글자 있는 사진만 OCR)"))
        self.chk_photo_kind.setChecked(bool(self._prefs.get("photo_kind_ocr", True)))
        self.chk_photo_kind.setEnabled(self.chk_photo_tag.isChecked())
        self.chk_photo_tag.toggled.connect(self.chk_photo_kind.setEnabled)
        gl.addWidget(self.chk_photo_kind)
        # 261122-15(태그 SOT §5.7 '인물 판정'): 얼굴 찾기(윈도우 내장, 오프라인)로 #인물·#인물1 — 기본 켬
        self.chk_photo_people = QCheckBox(tr("사람이 있으면 #인물 (얼굴 찾기 — 한 명이면 #인물1 도)"))
        self.chk_photo_people.setChecked(bool(self._prefs.get("photo_people", True)))
        self.chk_photo_people.setEnabled(self.chk_photo_tag.isChecked())
        self.chk_photo_tag.toggled.connect(self.chk_photo_people.setEnabled)
        gl.addWidget(self.chk_photo_people)
        self.lbl_photo_tag_note = _small(tr("사진 모드에서 폴더를 열면 백그라운드에서 붙입니다. 위치는 동봉한 행정동 자료로 "
                                            "찾아 밖으로 보내지 않습니다(국내만). 읽은 글은 종류 판정에만 쓰고 저장하지 않습니다."))
        gl.addWidget(self.lbl_photo_tag_note)
        layout.addWidget(grp)
        self.grp_auto_tags = grp                 # 261113-10 덧붙임: 체크들은 해시태그 내용의 모드별 묶음으로 옮기고 이 묶음은 숨긴다
        # 해시태그 내용(261107-10 태그 세션이 붙인다 — 디자인 SOT §2.14 '해시태그 내용 자리')
        self.tag_content_box = QWidget()
        self.tag_content_layout = QVBoxLayout(self.tag_content_box)
        self.tag_content_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tag_content_box)

    def _build_voice(self, layout):
        """261108-28(영상·음성 SOT §1.10): '일반 › 읽기 음성' — 내용은 voice_settings(결과는 _extra_results)."""
        from viewer.widgets.voice_settings import attach
        attach(self, layout)

    def _build_shortcuts(self, layout):
        defs = getattr(self._host, "_sc_defs", None)
        if not defs:
            self.sc_panel = None
            layout.addWidget(QLabel(tr("단축키 표가 없습니다.")))
            return
        from viewer.widgets.shortcuts_dialog import ShortcutsPanel
        # 261211-70(입력 SOT §3.2.1, 사용자 지시): 노트 끔이면 '노트 Ctrl+3' 줄을 보이지 않는다 — 감춘 줄의 저장 값은 [확인] 때 그대로 둔다
        notes_on = bool(dict(self._prefs.get("notes") or {}).get("on", False))
        self._sc_hidden = () if notes_on else ("view_note",)
        defs = {k: v for k, v in defs.items() if k not in self._sc_hidden}
        self.sc_panel = ShortcutsPanel(defs, dict(self._prefs.get("shortcuts") or {}), self,
                                       capture_global=bool(self._prefs.get("capture_global", False)), scroll=False)
        self.sc_panel.changed.connect(self.mark_changed)
        layout.addWidget(self.sc_panel)

    def _build_ribbon(self, layout):
        if self._host is None or not hasattr(self._host, "ribbon_catalog"):
            self.ribbon_panel = None
            layout.addWidget(QLabel(tr("모음 메뉴 정보가 없습니다.")))
            return
        from viewer.widgets.ribbon import RibbonCustomizePanel
        catalog, labels = self._host.ribbon_catalog()
        current = [str(x) for x in (self._prefs.get("ribbon_collection") or [])] or list(self._host._collection_ids())
        self.ribbon_panel = RibbonCustomizePanel(catalog, current, labels, self)
        self.ribbon_panel.changed.connect(self.mark_changed)
        grp = QGroupBox(tr("모음 메뉴 관리"))
        gl = QVBoxLayout(grp)
        gl.addWidget(self.ribbon_panel)
        # 261204-46(디자인 SOT §2.9.4, 사용자 결정 '기본 켬'): 모음 줄 단추를 모두 그림만 — 그림 없는 명령은 글자, 그룹 표시는 그대로
        self.chk_collection_icon_only = QCheckBox(tr("그림만 보기"))
        self.chk_collection_icon_only.setToolTip(tr("모음 탭 단추를 그림만으로 보입니다. 이름은 단추에 마우스를 올리면 보입니다."))
        self.chk_collection_icon_only.setChecked(bool(self._prefs.get("ribbon_collection_icon_only", True)))
        self.chk_collection_icon_only.toggled.connect(self.mark_changed)
        gl.addWidget(self.chk_collection_icon_only)
        layout.addWidget(grp)

    def _build_external(self, layout):
        self.adv = AdvancedPanel(self._prefs, self, check_login=False)
        layout.addWidget(self.adv)

    def _build_dict(self, layout):
        """261107-17(단어장 SOT §11.1): '고급 › 사전' — 인터넷 사전 키(외부 연결 판에서 옮겨 단다) · 기본 선택 판 · 바로 실행 묶음."""
        layout.addWidget(self.adv.grp_online_dict)
        # 261201-7(응답성 SOT §7.6 ④): 기본 선택 판은 dict.db 를 연다(첫 회 0.6~1.3초) — 이 쪽을 처음 볼 때 채운다
        self.dict_panel = None
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(holder, 1)

        def _fill():
            from viewer.widgets.dict_manager_dialog import attach_settings
            attach_settings(self, hl)
        self.add_lazy("dict", _fill, holder)

    def _build_recording(self, layout):
        self.rec = RecordingPanel(self._prefs, self, host=self._host)
        layout.addWidget(self.rec)

    def _build_tuning(self, layout):
        grp = QGroupBox(tr("넘김"))
        fl = QFormLayout(grp)
        # 261021-1(응답성 SOT §4.7): 가벼운 넘김 — 느린 컴퓨터·절전 모드
        self.cmb_lite_flip = QComboBox()
        self.cmb_lite_flip.addItem(tr("자동 (절전 모드이거나 넘김이 느릴 때)"), "auto")
        self.cmb_lite_flip.addItem(tr("항상"), "on")
        self.cmb_lite_flip.addItem(tr("끄기"), "off")
        _li = self.cmb_lite_flip.findData(str(self._prefs.get("lite_flip", "auto")))
        self.cmb_lite_flip.setCurrentIndex(_li if _li >= 0 else 0)
        self.cmb_lite_flip.setToolTip(tr("켜지면 넘김 애니메이션을 끄고, 잇달아 넘기면 가운데 쪽은 건너뛰며, "
                                         "텍스트 창은 넘김이 멈춘 뒤 따라가고, 다음 쪽을 미리 그려 둡니다. "
                                         "책갈피창에서 파일을 옮길 때도 멈춘 파일만 열어 표지를 먼저 보여 주고, "
                                         "썸네일 등 나머지는 멈춘 뒤 채웁니다."))   # 261114-5(응답성 SOT §4.7 ⑤)
        fl.addRow(tr("가벼운 넘김(느린 컴퓨터):"), self.cmb_lite_flip)
        layout.addWidget(grp)
        # 260609-11(C8): 하이퍼링크 버튼 상단 오프셋
        grp_hl = QGroupBox(tr("하이퍼링크"))
        hlf = QFormLayout(grp_hl)
        self.spin_hl_offset = QSpinBox()
        self.spin_hl_offset.setRange(0, 200)
        self.spin_hl_offset.setSuffix(" px")
        self.spin_hl_offset.setValue(int(self._prefs.get("hyperlink_top_offset_px", 10)))
        hlf.addRow(tr("페이지 내 버튼 상단 오프셋:"), self.spin_hl_offset)
        layout.addWidget(grp_hl)
        # 261211-94(디자인 SOT §2.14, 사용자 지시): '일반 › 캡처창' 쪽 → '세부 조정' 의 묶음
        grp = QGroupBox(tr("캡처창"))
        fl = QFormLayout(grp)
        self.spin_screenshot = QSpinBox()
        from viewer.widgets.strip import SHOT_MAX_LIMIT
        self.spin_screenshot.setRange(5, SHOT_MAX_LIMIT)   # 261211-55: 위 끝은 캡처창 상한 한 곳(스크린샷 SOT §10)
        self.spin_screenshot.setValue(int(self._prefs.get("screenshot_max", 30)))
        self.spin_screenshot.setSuffix(tr(" 개"))
        fl.addRow(tr("캡처 리스트:"), self.spin_screenshot)
        fl.addRow(_small(tr("한도 변경은 즉시 반영됩니다. 줄이면 가장 오래된 항목부터 자동 제거됩니다.<br>"
                            "검색결과 일괄 캡처 시 결과 수가 한도를 넘으면 자동으로 한도가 늘어납니다.")))
        # 260906-3(사용자 결정): 시작은 항상 빈 목록, 종료 때 목록이 있으면 PDF 저장 여부를 묻는다(스크린샷 SOT)
        fl.addRow(_small(tr("캡처 목록은 항상 빈 상태로 시작합니다. 종료할 때 목록이 있으면 PDF 저장 여부를 묻습니다.")))
        layout.addWidget(grp)
        # 원본 백업 — 261106-15(사진 펴기 [저장] 이 원본을 대체할 때)·261107-29(PDF 첫 덮어쓰기 저장 때) 사진·PDF 공용(사진 보기 SOT §4.43,
        #   책갈피창·저장 SOT §4.7.5). 보기 종류가 PDF 전용이어도 보이게 사진 쪽에서 일반 쪽으로 옮겼다(키 `picture.warp_backup_dir` 그대로)
        #   261211-102(디자인 SOT §2.14, 사용자 지시): '일반 › 일반' 맨 아래 → '세부 조정' 의 캡처창 바로 아래(키·동작 그대로)
        grp_bk = QGroupBox(tr("원본 백업"))
        bl = QVBoxLayout(grp_bk)
        bl.addWidget(QLabel(tr("원본 백업 폴더 (사진·PDF):")))
        row_bk = QHBoxLayout()
        self.ed_warp_backup = QLineEdit(str(self._pic.get("warp_backup_dir") or ""))
        self.ed_warp_backup.setReadOnly(True)
        from viewer.photo_backup import BACKUP_DIRNAME
        self.ed_warp_backup.setPlaceholderText(tr("그 파일 폴더 안 '{name}' (기본)").format(name=BACKUP_DIRNAME))
        self.ed_warp_backup.setToolTip(tr("PDF 를 처음 덮어써 저장할 때·펼친 사진으로 원본을 바꿀 때 손대지 않은 원본을 이 폴더에 남깁니다 — "
                                          "우클릭 '원본으로 되돌리기' 로 되돌립니다."))
        row_bk.addWidget(self.ed_warp_backup, 1)
        b_pick = QPushButton(tr("고르기"))
        b_pick.setToolTip(tr("원본 백업 폴더"))
        b_pick.clicked.connect(self._pick_warp_backup)
        b_def = QPushButton(tr("기본으로"))
        b_def.clicked.connect(lambda: self.ed_warp_backup.setText(""))
        row_bk.addWidget(b_pick)
        row_bk.addWidget(b_def)
        bl.addLayout(row_bk)
        layout.addWidget(grp_bk)

    def _build_addons(self, layout):
        """261211-94(디자인 SOT §2.14 '추가 기능', 사용자 지시): 부속 프로그램·기능 넷 — 묶음 제목 앞 사용 체크, 끄면 안의 칸이 꺼진다.
        사용 체크는 기존 켬/끔 키(`picture.view_kind`·`notes.on`·`read_history.on`), 주소록만 새 키 `picture.bizcard_on`."""
        for build in (self._addon_polypix, self._addon_polynote, self._addon_polycardex, self._addon_read_history):
            layout.addWidget(build())

    def _addon_polypix(self):
        # 보기 종류 — 261104-2(사진 보기 SOT 4.10, 사용자 결정 D12): PDF 전용 / 혼용(PDF ↔ 사진 모드 토글)
        #   261211-94(사진 보기 SOT §4.10): 콤보 → '추가 기능' 의 제목 체크 — 켬 = 혼용, 끔 = PDF 전용(키 `picture.view_kind` 그대로)
        grp_vk = QGroupBox("PolyPix :: " + tr("사진 보기"))
        grp_vk.setObjectName("grp_polypix")
        grp_vk.setCheckable(True)
        vl = QVBoxLayout(grp_vk)
        self.chk_photo_on = grp_vk
        self.chk_photo_on.setChecked(self._pic.get("view_kind") != "pdf")   # 값이 없으면 혼용(261114-7)
        vl.addWidget(_small(tr("PDF 모드 ↔ 사진 모드 — 리본 맨 왼쪽 단추로 사진 모드를 켜고 끕니다. 끄면 PDF 전용입니다.")))
        # 261211-103(동영상 보기 SOT §4.1): PolyVid — 사진 모드 목록에 동영상도(키 `picture.video_on`, 없으면 켬)
        self.chk_video_on = QCheckBox("PolyVid :: " + tr("동영상도 보기"))
        self.chk_video_on.setObjectName("chk_video_on")
        self.chk_video_on.setChecked(bool(self._pic.get("video_on", True)))
        self.chk_video_on.setToolTip(tr("사진 모드 목록에 동영상(아이폰 .mov·.mp4 등)도 보입니다. 원본 동영상은 바꾸지 않고, "
                                        "클라우드에만 있는 동영상은 목록·썸네일 때문에 내려받지 않습니다."))
        vl.addWidget(self.chk_video_on)
        # 261211-103(동영상 보기 SOT §4.4) P2: 고르면 바로 재생(키 `picture.video_autoplay`, 기본 끔 — 넘기다 소리가 나지 않게)
        self.chk_video_autoplay = QCheckBox(tr("동영상을 고르면 바로 재생"))
        self.chk_video_autoplay.setObjectName("chk_video_autoplay")
        self.chk_video_autoplay.setChecked(bool(self._pic.get("video_autoplay", False)))
        self.chk_video_autoplay.setToolTip(tr("끄면 포스터만 보이고, ▶ 나 Space 로 재생합니다."))
        self.chk_video_autoplay.setContentsMargins(20, 0, 0, 0)
        self.chk_video_autoplay.setEnabled(self.chk_video_on.isChecked())
        self.chk_video_on.toggled.connect(self.chk_video_autoplay.setEnabled)
        vl.addWidget(self.chk_video_autoplay)
        # 261114-7(사진 보기 SOT §4.10·§4.45) · 261211-94: 묶음 안 [기본 앱 설정] — 도구 탭 `설치·설정 ▾` 의 같은 항목과
        #   같은 함수. 지금 제목 체크대로(켬 = PDF + 사진 — 끄면 묶음과 함께 꺼진다) — [확인] 전이라도
        vk_row = QHBoxLayout()
        self.btn_default_apps = QPushButton(tr("기본 앱 설정"))
        self.btn_default_apps.setToolTip(tr("Windows 기본 앱 화면을 엽니다 — 사진 보기를 켰으면 PDF 다음에 사진 확장자도 PolyPinax 로 고르세요"))
        self.btn_default_apps.setEnabled(hasattr(self._host, "_register_default_apps"))
        self.btn_default_apps.clicked.connect(lambda _=False: self._host._register_default_apps(
            view_kind=self._view_kind(), parent=self))
        vk_row.addWidget(self.btn_default_apps)
        vk_row.addStretch(1)
        vl.addLayout(vk_row)
        return grp_vk

    def _addon_polynote(self):
        # 261211-57(노트 SOT §5.1·§15.1, 결정 N4): 노트 — 기본 끔, 켜면 우측 탭 줄 맨 왼쪽에 '노트' 탭
        grp_note = QGroupBox("PolyNote :: " + tr("노트"))
        grp_note.setObjectName("grp_notes")
        grp_note.setCheckable(True)        # 261211-94: 제목 체크 = 노트 사용(`notes.on`)
        ntl = QVBoxLayout(grp_note)
        self.chk_notes_on = grp_note
        self.chk_notes_on.setChecked(bool(dict(self._prefs.get("notes") or {}).get("on", False)))
        self.chk_notes_on.setToolTip(tr("켜면 PDF 를 열 때 그 파일의 노트를 씁니다. 노트는 이 컴퓨터에만 저장하고, 끄면 노트 탭을 뺍니다(노트는 남습니다)."))
        ntl.addWidget(_small(tr("텍스트 탭 왼쪽에 노트 탭 — PDF 마다 노트 하나.")))
        self.chk_notes_cite = QCheckBox(tr("온라인 서지 조회 (노트 APA — DOI 로 Crossref 에 묻기)"))   # 261211-57 P2(노트 SOT §7.3)
        self.chk_notes_cite.setChecked(bool(dict(self._prefs.get("notes") or {}).get("online_cite", False)))
        self.chk_notes_cite.setToolTip(tr("켜면 PDF 에서 DOI 를 찾았을 때 Crossref 에 그 DOI 하나만 보내 서지를 채웁니다(파일 이름·본문·이메일은 보내지 않음). 끄면 이 컴퓨터에서만 찾습니다."))
        ntl.addWidget(self.chk_notes_cite)
        # 261211-67 K10(노트 SOT §11.3): 노트 내보내기 폴더 — 비우면 원본 PDF 가 있는 폴더(묶음은 묻기)
        erow = QHBoxLayout()
        erow.addWidget(QLabel(tr("노트 내보내기 폴더")))
        self.ed_notes_export = QLineEdit(str(dict(self._prefs.get("notes") or {}).get("export_dir") or ""))
        self.ed_notes_export.setObjectName("ed_notes_export")
        self.ed_notes_export.setPlaceholderText(tr("비우면 원본 PDF 가 있는 폴더"))
        self.ed_notes_export.setClearButtonEnabled(True)
        erow.addWidget(self.ed_notes_export, 1)
        btn_ne = QPushButton(tr("찾아보기"))
        btn_ne.clicked.connect(lambda: self._pick_dir_into(self.ed_notes_export, tr("노트 내보내기 폴더")))
        erow.addWidget(btn_ne)
        ntl.addLayout(erow)
        # 261211-57 P6(노트 SOT §14): 구글 드라이브 동기화(기본 끔) · 계정 연결 · zip 백업
        self.chk_notes_sync = QCheckBox(tr("구글 드라이브로 노트 동기화 (앱 전용 폴더 — 다른 PC 와 같은 노트)"))
        self.chk_notes_sync.setObjectName("chk_notes_sync")
        self.chk_notes_sync.setChecked(bool(dict(self._prefs.get("notes") or {}).get("sync", False)))
        self.chk_notes_sync.setToolTip(tr("켜면 노트를 내 구글 드라이브의 앱 전용 폴더(이 앱만 보는 곳)에 올리고 받습니다. "
                                          "양쪽에서 고친 노트는 늦은 판을 노트로, 다른 판은 이력에 남깁니다. 끄면 이 컴퓨터 노트는 그대로입니다."))
        ntl.addWidget(self.chk_notes_sync)
        nrow = QHBoxLayout()
        self.lbl_notes_acct = QLabel("")
        self.lbl_notes_acct.setObjectName("lbl_notes_acct")
        self.btn_notes_connect = QPushButton(tr("구글 계정 연결"))
        self.btn_notes_connect.setObjectName("btn_notes_connect")
        self.btn_notes_connect.clicked.connect(self._notes_connect)
        self.btn_notes_wipe = QPushButton(tr("드라이브의 노트 지우기"))
        self.btn_notes_wipe.clicked.connect(lambda: self._notes_call("wipe_remote_ui"))
        # 261211-85(노트 SOT §14.2 '연결 안내', 사용자 지시): 콘솔 준비 차례·켤 API(Google Drive API) — 명함 구글 싱크를 몰라도
        self.btn_notes_help = QPushButton(tr("안내 보기"))
        self.btn_notes_help.setObjectName("btn_notes_help")
        self.btn_notes_help.setToolTip(tr("구글 클라우드 콘솔에서 클라이언트 ID 를 만드는 차례"))
        self.btn_notes_help.clicked.connect(lambda _c=False: self._notes_call("show_help"))
        # 261211-91(디자인 SOT 창 폭 규칙): 계정 글은 제 줄, 단추 셋은 아래 줄 — 한 줄이면 영어에서 창이 화면(800)보다 넓어졌다
        self.lbl_notes_acct.setWordWrap(True)
        ntl.addWidget(self.lbl_notes_acct)
        nrow.addWidget(self.btn_notes_help)
        nrow.addWidget(self.btn_notes_connect)
        nrow.addWidget(self.btn_notes_wipe)
        nrow.addStretch(1)
        ntl.addLayout(nrow)
        zrow = QHBoxLayout()
        self.btn_notes_zip_out = QPushButton(tr("이 PC 노트 zip 으로 내보내기"))
        self.btn_notes_zip_out.clicked.connect(lambda: self._notes_call("export_zip_ui"))
        self.btn_notes_zip_in = QPushButton(tr("노트 zip 불러오기"))
        self.btn_notes_zip_in.clicked.connect(lambda: self._notes_call("import_zip_ui", ctl=True))
        zrow.addWidget(self.btn_notes_zip_out)
        zrow.addWidget(self.btn_notes_zip_in)
        zrow.addStretch(1)
        ntl.addLayout(zrow)
        self._notes_acct_refresh()
        return grp_note

    def _addon_polycardex(self):
        # 261211-94(명함 SOT §5.12·§5.27): '사진' 쪽 → '추가 기능' 의 제목 체크 `picture.bizcard_on`(없으면 명함 폴더가 있을 때 켬)
        from viewer.settings_store import bizcard_enabled
        grp_bz = QGroupBox("PolyCardex :: " + tr("주소록"))
        grp_bz.setObjectName("grp_polycardex")
        grp_bz.setCheckable(True)
        bl = QVBoxLayout(grp_bz)
        self.chk_bizcard_on = grp_bz
        self.chk_bizcard_on.setChecked(bizcard_enabled(self._pic))
        bl.addWidget(_small(tr("본 화면 명함 아이콘·우클릭 '새 명함 추가'·'주소록에 사진 추가'·'이메일 보내기'·사진 모드 '명함 OCR 관리'.")))
        # 261117-10(명함 SOT §5.12, 사용자 지시): 명함 폴더 — '명함 OCR 관리' 가 먼저 여는 폴더, 다른 폴더로 이전
        bl.addWidget(QLabel(tr("명함 폴더:")))
        row_bz = QHBoxLayout()
        self.ed_bizcard = QLineEdit(str(self._pic.get("bizcard_folder") or ""))
        self.ed_bizcard.setReadOnly(True)
        self.ed_bizcard.setPlaceholderText(tr("지정하지 않음 — '명함 OCR 관리' 는 열린 폴더"))
        self.ed_bizcard.setToolTip(tr("명함 사진이 있는 폴더 — 명함 OCR 관리가 이 폴더를 엽니다"))
        row_bz.addWidget(self.ed_bizcard, 1)
        b_bz = QPushButton(tr("고르기"))
        b_bz.clicked.connect(lambda _c=False: self._pick_bizcard())
        b_bz_mv = QPushButton(tr("다른 폴더로 이전"))
        b_bz_mv.setToolTip(tr("명함 폴더 안의 모든 것(원본·PDF·정리·인물 사진)을 새 폴더로 옮기고, 명함 기록·해시태그의 경로도 바꿉니다"))
        b_bz_mv.clicked.connect(lambda _c=False: self._move_bizcard())
        self.btn_bizcard_move = b_bz_mv
        b_bz_clr = QPushButton(tr("지정 안 함"))
        b_bz_clr.clicked.connect(lambda _c=False: self.ed_bizcard.setText(""))
        for b in (b_bz, b_bz_mv, b_bz_clr):
            row_bz.addWidget(b)
        bl.addLayout(row_bz)
        # 명함찾기 SOT §5.24.9(261120-28, 사용자 지시): 본 뷰어 환경설정에는 명함 폴더만 — 나머지(전화번호 기본 국가·'최근' 제한)는 명함 환경설정
        bl.addWidget(_small(tr("그 밖의 명함 설정(전화번호 꼴·'최근' 제한)은 명함찾기 창 오른쪽 위 톱니(명함 환경설정)에서 바꿉니다.")))
        return grp_bz

    def _addon_read_history(self):
        # 261205-54(열람 이력 SOT §1·§5·§6, 사용자 결정): 열람 이력 — 기본 끔, 켰을 때만 기록·본 위치에서 열기
        #   261211-94: '일반' 쪽에서 '추가 기능' 으로, 묶음 이름 '열람 이력 관리'
        from viewer import read_history as _rh
        _rhc = dict(self._prefs.get("read_history") or {})
        grp_rh = QGroupBox(tr("열람 이력 관리"))
        grp_rh.setObjectName("grp_read_history")
        grp_rh.setCheckable(True)          # 261211-94(디자인 SOT §2.14 '추가 기능'): 제목 체크 = 사용(`read_history.on`), 끄면 안의 칸이 모두 꺼진다
        rl = QVBoxLayout(grp_rh)
        self.chk_rh_on = grp_rh
        self.chk_rh_on.setChecked(bool(_rhc.get("on", False)))
        self.chk_rh_on.setToolTip(tr("켜면 PDF 를 열 때 지난번 본 쪽에서 열고, 문서 정보 창 '이력' 에 본 기록을 남깁니다. 기록은 이 컴퓨터의 설정 폴더에 두고, 외장 드라이브의 PDF 는 그 드라이브에도 암호화해 남깁니다(아래 칸)."))
        rl.addWidget(_small(tr("본 위치에서 열기·연 일시·본 쪽·본 시간을 기록합니다.")))
        self.chk_rh_drive = QCheckBox(tr("외장 드라이브에도 기록 (이력 암호로 암호화)"))
        self.chk_rh_drive.setChecked(bool(_rhc.get("drive", True)))
        self.chk_rh_drive.setToolTip(tr("외장 하드·USB 의 PDF 는 그 드라이브에도 암호화해 남겨, 다른 컴퓨터에서도 이어서 봅니다. 이력 암호가 필요합니다."))
        rl.addWidget(self.chk_rh_drive)
        nrow = QHBoxLayout()
        nrow.addWidget(QLabel(tr("이력에 쓸 이름:")))
        self.ed_rh_name = QLineEdit(str(_rhc.get("name", "") or ""))
        self.ed_rh_name.setPlaceholderText(_rh.login_id())
        self.ed_rh_name.setToolTip(tr("비우면 Windows 로그인 ID. 컴퓨터마다 로그인 ID 가 달라도 같은 이름을 넣으면 같은 사람으로 봅니다."))
        nrow.addWidget(self.ed_rh_name, 1)
        rl.addLayout(nrow)
        brow = QHBoxLayout()
        self.btn_rh_pw = QPushButton(tr("이력 암호"))
        self.btn_rh_pw.setToolTip(tr("외장 드라이브 이력의 암호를 정하거나 바꿉니다. 잊었으면 복구 키로 다시 정합니다."))
        self.btn_rh_pw.clicked.connect(self._rh_password)
        self.btn_rh_clear = QPushButton(tr("이 컴퓨터의 열람 이력 모두 지우기"))
        self.btn_rh_clear.clicked.connect(self._rh_clear)
        brow.addWidget(self.btn_rh_pw)
        brow.addWidget(self.btn_rh_clear)
        brow.addStretch(1)
        rl.addLayout(brow)
        self.lbl_rh_nopw = QLabel(tr("이력 암호를 정하지 않아 외장 드라이브에는 기록하지 않습니다."))
        self.lbl_rh_nopw.setObjectName("lbl_rh_nopw")
        self.lbl_rh_nopw.setWordWrap(True)
        rl.addWidget(self.lbl_rh_nopw)
        self.chk_rh_on.toggled.connect(self._rh_on_toggled)
        self.chk_rh_drive.toggled.connect(self._rh_drive_toggled)
        self._rh_sync_enabled(self.chk_rh_on.isChecked())
        return grp_rh

    def _view_kind(self) -> str:
        return "mixed" if self.chk_photo_on.isChecked() else "pdf"

    def _build_manage(self, layout):
        grp = QGroupBox(tr("언어팩"))
        gl = QVBoxLayout(grp)
        # 261008-29(다국어 SOT §3.4, 사용자 결정): 외부 언어팩 — 기본 꺼짐, 다시 시작할 때 읽는다
        from viewer import i18n as _i18n
        self.chk_ext_lang = QCheckBox(tr("외부 언어팩 사용 (다시 시작 뒤)"))
        self.chk_ext_lang.setToolTip(tr("설정 폴더의 locale\\<코드>\\ 에 둔 언어팩(.mo·pack.json)을 언어 목록에 더합니다. "
                                        "같은 코드면 내장 팩 대신 씁니다. 번역자가 릴리스 없이 시험할 때 씁니다."))
        self.chk_ext_lang.setChecked(bool(self._prefs.get("external_language_packs", False)))
        self.chk_ext_lang.toggled.connect(self._on_ext_lang_toggled)   # 처음 값을 넣은 뒤 — 켤 때만 확인
        btn_ext = QPushButton(tr("폴더 열기"))
        btn_ext.setToolTip(str(_i18n.external_dir()))
        btn_ext.clicked.connect(self._open_external_lang_dir)
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.chk_ext_lang); row.addWidget(btn_ext); row.addStretch(1)
        gl.addLayout(row)
        layout.addWidget(grp)
        # 261016-3(사용자 지시): 기본값 저장(배포용) 아래 설정 초기화 — 둘 다 지금 **저장된** 설정을 다룬다
        grp_def = QGroupBox(tr("설정 값"))
        dl = QVBoxLayout(grp_def)
        self.btn_save_default = QPushButton(tr("현재 설정을 기본값으로 저장(배포용)"))
        self.btn_reset_default = QPushButton(tr("설정 초기화(기본값으로 되돌리기)"))
        dl.addWidget(self.btn_save_default)
        dl.addWidget(self.btn_reset_default)
        dl.addWidget(_small(tr("둘 다 지금 저장된 설정을 다룹니다 — 이 창에서 바꾼 것은 [적용] 뒤에 들어갑니다. "
                               "초기화하면 PolyPinax 를 다시 시작합니다.")))
        host = self._host
        if host is not None:
            from PyQt6.QtCore import QTimer as _QT
            self.btn_save_default.clicked.connect(lambda: host._save_current_as_default())
            self.btn_reset_default.clicked.connect(lambda: (self.reject(), _QT.singleShot(0, host._reset_to_defaults)))
        else:
            self.btn_save_default.setEnabled(False)
            self.btn_reset_default.setEnabled(False)
        layout.addWidget(grp_def)
        # 261203-15(텍스트 창 SOT §11.8, 사용자 결정 '지우기 단추는 환경설정'): 번역창 내부 번역의 문장 단위 기억
        grp_mt = QGroupBox(tr("번역 기억"))
        ml = QVBoxLayout(grp_mt)
        self.lbl_mt_memory = QLabel("")
        self.btn_mt_memory_clear = QPushButton(tr("번역 기억 지우기"))
        self.btn_mt_memory_clear.clicked.connect(self._clear_mt_memory)
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.lbl_mt_memory, 1); row.addWidget(self.btn_mt_memory_clear)
        ml.addLayout(row)
        ml.addWidget(_small(tr("번역창이 옮긴 문장을 남겨 두어 다시 볼 때 바로 보입니다(최대 200MB, 넘으면 오래 안 쓴 것부터 지움). "
                               "열 때 암호를 묻는 PDF 의 번역은 남기지 않습니다.")))
        layout.addWidget(grp_mt)
        self._mt_keep: list = []
        self._show_mt_memory_size()

    def _show_mt_memory_size(self) -> None:
        """파일 크기만 본다(stat) — DB 는 열지 않는다."""
        try:
            from viewer.study import mt_memory
            p = mt_memory.default_path()
            n = sum(q.stat().st_size for q in (p, p.with_name(p.name + "-wal")) if q.exists())
        except Exception:
            n = 0
        self.lbl_mt_memory.setText(tr("지금 크기: {size}").format(size=mt_memory_size_text(n)))

    def _clear_mt_memory(self) -> None:
        ans = QMessageBox.question(
            self, tr("번역 기억 지우기"),
            tr("남겨 둔 번역을 모두 지웁니다. 되돌릴 수 없습니다 — 다음에 볼 때 다시 번역합니다.") + "\n\n" + tr("지울까요?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes:
            return
        from viewer.workers import run_in_thread
        self.btn_mt_memory_clear.setEnabled(False)
        self.lbl_mt_memory.setText(tr("지우는 중…"))
        w = _MtMemoryClearWorker()
        w.done.connect(self._on_mt_memory_cleared)
        run_in_thread(w, self._mt_keep)

    def _on_mt_memory_cleared(self, size: int, ok: bool = True) -> None:
        self.btn_mt_memory_clear.setEnabled(True)
        if ok:
            self.lbl_mt_memory.setText(tr("지웠습니다 — 지금 크기: {size}").format(size=mt_memory_size_text(size)))
        else:                                    # 261203-18: 다른 창이 쥐고 있는 등 — 그대로임을 알린다
            self.lbl_mt_memory.setText(tr("지우지 못했습니다(다른 창이 쓰는 중일 수 있습니다) — 지금 크기: {size}").format(
                size=mt_memory_size_text(size)))

    # ── 목록·쪽 ──────────────────────────────────────────────
    def page_ids(self) -> list:
        return [p for p, _n, _g in PAGES]

    def current_page(self) -> str:
        it = self.nav.currentItem()
        return it.data(PAGE_ROLE) if it is not None else ""

    def open_page(self, pid: str) -> None:
        it = self._page_items.get(OLD_PAGES.get(pid, pid))
        if it is None or it.isHidden():
            it = next((self._page_items[p] for p in self.page_ids() if not self._page_items[p].isHidden()), None)
        if it is not None:
            self.nav.setCurrentItem(it)

    def _on_nav(self, cur, _prev):
        pid = cur.data(PAGE_ROLE) if cur is not None else None
        if not pid:
            return
        self.stack.setCurrentIndex(self._page_index[pid])
        self._ensure_page(pid)                   # 261201-7: 느린 목록은 처음 볼 때
        if pid == "external":
            self.adv.check_login_once()          # 느린 조회는 이 쪽을 처음 볼 때(응답성 SOT §5)

    def _step_page(self, d: int) -> None:
        ids = [p for p in self.page_ids() if not self._page_items[p].isHidden()]
        cur = self.current_page()
        if cur in ids:
            self.open_page(ids[(ids.index(cur) + d) % len(ids)])

    # ── 찾기 ────────────────────────────────────────────────
    @staticmethod
    def _texts_of(w) -> list:
        import re as _re
        out = []
        for getter in ("text", "title", "toolTip", "placeholderText"):
            fn = getattr(w, getter, None)
            if callable(fn):
                try:
                    t = fn()
                except TypeError:
                    continue
                if isinstance(t, str) and t:
                    out.append(_re.sub(r"<[^>]+>", " ", t))
        if isinstance(w, QComboBox):
            out += [w.itemText(i) for i in range(w.count())]
        return out

    def _search_hits(self, pid: str, needle) -> list:
        """설정 칸(글자를 가진 위젯) 하나가 단위 — 검색 연산자(검색창 SOT §4.2, 261117-30). `needle` 은 질의 글 또는 `Query`."""
        from viewer.query import parse
        pq = parse(needle) if isinstance(needle, str) else needle
        self._ensure_page(pid)                   # 261201-7: 아직 안 채운 쪽도 찾는다
        content = self._scrolls[pid].widget()
        hits = []
        for w in content.findChildren(QWidget):
            if not w.isVisibleTo(content) or isinstance(w, (QScrollArea,)):
                continue
            if pq.matches("".join(self._texts_of(w))):
                hits.append(w)
        return hits

    def _clear_hits(self) -> None:
        for w, ss in list(self._hits.items()):
            try:
                w.setStyleSheet(ss)
            except RuntimeError:
                pass
        self._hits = {}

    def _on_search(self, text: str) -> None:
        self._clear_hits()
        from viewer.query import parse
        needle = parse((text or "").strip())               # 261117-30(검색창 SOT §4.2): 띄어쓰기 AND·| OR·-NOT·괄호·"구절"
        if needle.empty:
            for pid in self.page_ids():
                self._page_items[pid].setHidden(False)
            self._page_items["external"].setHidden(not self.adv.has_visible())
            self._page_items["dict"].setHidden(not self.adv.has_visible())
            return
        hl = self.palette().color(self.palette().ColorRole.Highlight)
        css = "background-color: rgba(%d,%d,%d,70);" % (hl.red(), hl.green(), hl.blue())
        first_page = None
        for pid, name, _g in PAGES:
            visible_ok = not (pid in ("external", "dict") and not self.adv.has_visible())
            hits = self._search_hits(pid, needle) if visible_ok else []
            name_hit = visible_ok and needle.matches(page_name(pid))
            self._page_items[pid].setHidden(not (hits or name_hit))
            for w in hits:
                self._hits[w] = w.styleSheet()
                w.setStyleSheet((w.styleSheet() or "") + css)
            if (hits or name_hit) and first_page is None:
                first_page = (pid, hits)
        if first_page is not None:
            pid, hits = first_page
            if self.current_page() != pid and (self._page_items.get(self.current_page()) is None
                                               or self._page_items[self.current_page()].isHidden()):
                self.open_page(pid)
            cur = self.current_page()
            cur_hits = [w for w in self._hits if self._scrolls[cur].widget().isAncestorOf(w)]
            if cur_hits:
                self._scrolls[cur].ensureWidgetVisible(cur_hits[0])

    # ── 바뀜·저장 ────────────────────────────────────────────
    def _connect_changes(self, root=None) -> None:
        from PyQt6.QtWidgets import QAbstractButton
        root = root if root is not None else self.stack
        for w in root.findChildren(QLineEdit):
            w.textChanged.connect(self.mark_changed)
        for w in root.findChildren(QAbstractButton):
            if w.isCheckable():
                w.toggled.connect(self.mark_changed)
        for w in root.findChildren(QComboBox):
            w.currentIndexChanged.connect(self.mark_changed)
            if w.isEditable():
                w.editTextChanged.connect(self.mark_changed)
        for w in root.findChildren(QSpinBox):
            w.valueChanged.connect(self.mark_changed)
        for w in root.findChildren(QGroupBox):           # 261211-94: '추가 기능' 제목 체크
            if w.isCheckable():
                w.toggled.connect(self.mark_changed)
        for w in root.findChildren(QKeySequenceEdit):
            w.keySequenceChanged.connect(self.mark_changed)

    # ── 처음 볼 때 채우기 (261201-7, 디자인 SOT §2.14 '응답성') ──────────────
    def add_lazy(self, pid: str, fill, root) -> None:
        """쪽 `pid` 를 처음 볼 때(또는 찾을 때) `fill()` 을 부른다 — 채운 위젯은 `root` 아래에 둔다(바뀜 신호를 잇는 범위).
        창을 다 만든 뒤에 거는 것은 그 자리에서 채운다(그 쪽을 이미 보고 있을 수 있다)."""
        self._lazy.setdefault(pid, []).append((fill, root))
        if hasattr(self, "_applied") and self.current_page() == pid:
            self._ensure_page(pid)

    def _ensure_page(self, pid: str) -> None:
        todo = self._lazy.pop(pid, None)
        if not todo:
            return
        base = dict(getattr(self, "_applied", None) or {})
        n0 = len(self._extra_results)
        for fill, root in todo:
            try:
                fill()
            except Exception:
                import traceback
                traceback.print_exc()
            if root is not None:
                self._connect_changes(root)
        if hasattr(self, "_applied"):
            # 기준에는 채운 판의 값만 더한다 — 그 앞에 바꾼 다른 값은 그대로 '바뀜'(add_result_fn 이 기준을 통째로 다시 재므로 되돌린다)
            for fn in self._extra_results[n0:]:
                try:
                    base.update(fn() or {})
                except Exception:
                    pass
            self._applied = base
            self._update_dirty()
            self._fit_width_to_content()

    def dispose(self) -> None:
        """닫은 뒤 창을 지운다(261201-7, 응답성 SOT §7.6 ②) — 남겨 두면 열 때마다 위젯 약 850개가 메인 창 자식으로 쌓여
        테마 적용(모든 위젯 다시 칠하기)·메모리가 늘었다. 아직 도는 배경 확인 일꾼(로그인·키·연결)은 앱에 맡겨 끝나면 스스로 지운다."""
        from PyQt6.QtWidgets import QApplication
        adv = getattr(self, "adv", None)
        ws = [getattr(adv, "_ant_worker", None), getattr(adv, "_conn_worker", None)] + list(getattr(adv, "_verify_workers", None) or [])
        app = QApplication.instance()
        for w in ws:
            try:
                if w is not None and w.isRunning():
                    w.setParent(app)
                    w.finished.connect(w.deleteLater)
            except RuntimeError:
                pass
        self.deleteLater()

    def mark_changed(self, *_a) -> None:
        """값이 바뀌었을 수 있다 — [적용] 을 켜고 끈다(붙인 위젯도 이 함수를 잇는다)."""
        self._update_dirty()

    def add_result_fn(self, fn) -> None:
        """저장할 값을 더 내는 함수(fn() → dict)를 건다 — 해시태그 내용(261107-10) 등."""
        self._extra_results.append(fn)
        self._applied = self.result_prefs()
        self._update_dirty()

    def is_dirty(self) -> bool:
        return getattr(self, "_applied", None) != self.result_prefs()

    def follow_paths(self, at) -> None:
        """261211-231(책갈피창·저장 SOT §4.7.14): 창이 열린 채 폴더 이름이 바뀌었다(명함 폴더 이전·다른 창) — 경로 칸과 들고 있는 설정을
        새 자리로. 안 하면 [확인] 이 옛 경로로 되돌린다. `at(경로)` = 새 경로 또는 None."""
        from viewer import settings_store
        was = self.is_dirty()
        for ed in self.findChildren(QLineEdit):
            t = ed.text().strip()
            n = at(t) if os.path.isabs(t) else None
            if n and n != t:
                ed.setText(n)
        pic = {"picture": self._pic}
        for d in (self._prefs, pic, getattr(self.rec, "_prefs", {})):
            settings_store.follow_paths(d, lambda p: at(p) or p)
        self._pic = pic["picture"]
        if not was:
            self._applied = self.result_prefs()
        self._update_dirty()

    def _update_dirty(self) -> None:
        if hasattr(self, "btn_apply"):
            self.btn_apply.setEnabled(self.is_dirty())

    def apply(self) -> bool:
        """[적용] — 저장하고 창은 그대로. 바뀐 것이 없으면 아무 일도 하지 않는다."""
        if not self.is_dirty():
            return False
        new = self.result_prefs()
        fn = getattr(self._host, "_settings_apply", None)
        if callable(fn):
            fn(new)
        self._applied = new
        self._prefs.update(new)
        self._update_dirty()
        return True

    def _remember(self) -> None:
        host = self._host
        if host is not None and isinstance(getattr(host, "_prefs", None), dict):
            host._prefs["settings_window"] = {"page": self.current_page() or "general",
                                              "w": int(self.width()), "h": int(self.height())}

    def accept(self):
        self.apply()
        self._remember()
        super().accept()

    def reject(self):
        """[취소] — 마지막 [적용] 뒤의 바꿈은 버린다(저장하지 않는다)."""
        self._remember()
        super().reject()

    # ── 그 밖 ───────────────────────────────────────────────
    def showEvent(self, e):
        super().showEvent(e)
        # 처음 보일 때 한 번 더 — 스타일·글꼴이 실제 화면 것으로 입혀진 뒤의 크기로(261009-14)
        if not getattr(self, "_fitted_on_show", True):
            self._fitted_on_show = True
            self._fit_width_to_content()

    def _fit_width_to_content(self):
        """261009-10(디자인 SOT §2.14): 쪽에 **가로 스크롤바가 생기지 않게** 창 폭을 가장 넓은 쪽 내용에 맞춘다(그만큼만)."""
        m = self._outer.contentsMargins()
        widest = 0
        for pid in self.page_ids():
            if pid in ("external", "dict") and not self.adv.has_visible():
                continue                         # 261107-17: 한국 전용 쪽은 이 화면에서 늘 숨는다 — 폭에 넣지 않는다
            sc = self._scrolls[pid]
            widest = max(widest, sc.widget().minimumSizeHint().width() + sc.verticalScrollBar().sizeHint().width()
                         + 2 * sc.frameWidth())
        need = widest + self.nav.width() + self._outer.spacing() + 12 + m.left() + m.right()
        self.setMinimumWidth(max(MIN_W, need))
        if self.width() < need:
            self.resize(need, self.height())

    def _rh_sync_enabled(self, on: bool):
        for w in (self.chk_rh_drive, self.ed_rh_name, self.btn_rh_pw):
            w.setEnabled(bool(on))
        self._rh_sync_note()

    def _rh_sync_note(self):
        """사용·외장이 켜져 있는데 이력 암호가 없으면 안내 한 줄(열람 이력 SOT §5.1 '정하기 창을 취소하면', 261205-63)."""
        from viewer import read_history as _rh
        pw, rk, _at = _rh.keyring_get()
        self.lbl_rh_nopw.setVisible(self.chk_rh_on.isChecked() and self.chk_rh_drive.isChecked() and not pw)   # 복구 키만 기억해도 '암호 없음'(점검 261205-66 H1·J1)

    def _rh_on_toggled(self, on: bool):
        """'열람 이력 사용' 을 켤 때도 외장이 켜져 있고 암호가 없으면 정하기 창(점검 261205-61 H2, 결정 J2 ①)."""
        self._rh_sync_enabled(on)
        if on and self.chk_rh_drive.isChecked():
            self._rh_drive_toggled(True)

    def _rh_drive_toggled(self, on: bool):
        """외장 기록을 켜는데 이 컴퓨터에 이력 암호가 없으면 정하기 창 — 취소하면 이 칸만 끈다(열람 이력 SOT §5.1)."""
        if on and self.chk_rh_on.isChecked():
            from viewer import read_history as _rh
            pw, rk, _at = _rh.keyring_get()
            if not pw and not self._rh_password():       # 복구 키만 기억해도 '암호 없음'(H1·J1)
                self.chk_rh_drive.blockSignals(True)
                self.chk_rh_drive.setChecked(False)
                self.chk_rh_drive.blockSignals(False)
        self._rh_sync_note()

    def _rh_password(self) -> bool:
        from viewer.widgets.history_pw_dialog import PasswordDialog
        dlg = PasswordDialog(self)
        try:
            return bool(dlg.exec())
        finally:
            dlg.deleteLater()                            # 열람 이력 SOT §5.2 '암호 창 메모리'(261205-63)
            self._rh_sync_note()

    def _rh_clear(self):
        fn = getattr(self._host, "_rh_clear_all", None)
        if fn is not None:
            fn(self)

    def _on_restore_toggled(self, on: bool):
        """'마지막에 열었던 …' 일 때만 '마지막 페이지' 항목이 뜻을 가진다."""
        self.chk_last_page.setEnabled(bool(on))

    def _pick_startup_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("시작 시 열 폴더 선택"), self.ed_startup_path.text() or "")
        if d:
            self.ed_startup_path.setText(d)
            self.rb_start_path.setChecked(True)

    def _pick_startup_file(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("시작 시 열 PDF 선택"), self.ed_startup_path.text() or "", "PDF (*.pdf)")
        if f:
            self.ed_startup_path.setText(f)
            self.rb_start_path.setChecked(True)

    def _pick_bizcard(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("명함 폴더"), self.ed_bizcard.text() or "")
        if d:
            self.ed_bizcard.setText(d)

    def _move_bizcard(self) -> None:
        """명함 폴더 이전(§5.12) — 앱이 배경에서 옮기고 경로를 바꾼다. 끝나면 새 자리를 칸에(설정에도 이미 저장됨)."""
        src = self.ed_bizcard.text().strip()
        if not src or not os.path.isdir(src):
            QMessageBox.information(self, tr("명함 폴더"), tr("먼저 지금의 명함 폴더를 고르세요."))
            return
        dst = QFileDialog.getExistingDirectory(self, tr("새 명함 폴더"), os.path.dirname(src))
        if not dst:
            return
        fn = getattr(self._host, "_bizcard_relocate", None)
        if fn is None:
            return
        new = fn(src, dst, parent=self)
        if new:
            self.ed_bizcard.setText(new)

    def _pick_warp_backup(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("원본 백업 폴더"), self.ed_warp_backup.text() or "")
        if d:
            self.ed_warp_backup.setText(d)

    def result_prefs(self) -> dict:
        out = {
            "startup_mode": ("path" if self.rb_start_path.isChecked()
                             else "none" if self.rb_start_none.isChecked() else "last"),
            "startup_path": self.ed_startup_path.text().strip(),
            # 다운그레이드 호환 — 구버전은 이 키만 본다(있으면 '마지막 것 열기'로 동작).
            "restore_session": not self.rb_start_none.isChecked(),
            "restore_last_page": self.chk_last_page.isChecked(),
            "annot_author": self.ed_annot_author.text().strip(),   # 261204-13
            "read_history": dict(on=self.chk_rh_on.isChecked(), drive=self.chk_rh_drive.isChecked(),   # 261205-54
                                 name=self.ed_rh_name.text().strip()),   # dict(키=) — 허용목록 검사가 안쪽 키를 겉 키로 읽지 않게
            "notes": dict(dict(self._prefs.get("notes") or {}), on=self.chk_notes_on.isChecked(), online_cite=self.chk_notes_cite.isChecked(),
                          sync=self.chk_notes_sync.isChecked(),
                          export_dir=self.ed_notes_export.text().strip()),   # 261211-57: 아는 칸만 고침(노트 SOT §15.1), export_dir 261211-67
            "restore_screenshots": False,          # 260906-3: 시작은 항상 빈 목록
            "auto_tag_enabled": self.chk_auto_tag.isChecked(),      # 태그 SOT §3.5 — 기본 켬(261113-10 덧붙임)
            "photo_auto_tag": self.chk_photo_tag.isChecked(),       # 261105-6(태그 SOT §5.7): 기본 켬
            "photo_kind_ocr": self.chk_photo_kind.isChecked(),
            "photo_people": self.chk_photo_people.isChecked(),
            "open_edit_mode": (self.cmb_open_mode.currentData() == "edit"),
            "screenshot_max": int(self.spin_screenshot.value()),
            "show_panel_toolbar": self.chk_show_panel_toolbar.isChecked(),
            "mode_mark": str(self.cmb_mode_mark.currentData() or "dot"),       # 261211-95
            "cross_file_nav": self.chk_cross_file_nav.isChecked(),
            "page_flip_anim": self.chk_page_flip_anim.isChecked(),         # 260914-1
            "lite_flip": str(self.cmb_lite_flip.currentData() or "auto"),  # 261021-1(응답성 SOT §4.7)
            "picture": dict(self._pic, view_kind=self._view_kind(),          # 261104-2 · 261211-94 제목 체크
                            bizcard_on=self.chk_bizcard_on.isChecked(),     # 261211-94(명함 SOT §5.27) — 자동 넘김은 발표 메뉴(발표 SOT §6.9)
                            video_on=self.chk_video_on.isChecked(),         # 261211-103(동영상 보기 SOT §4.1)
                            video_autoplay=self.chk_video_autoplay.isChecked(),   # 261211-103 P2(§4.4)
                            warp_backup_dir=self.ed_warp_backup.text().strip(),    # 261106-15
                            bizcard_folder=self.ed_bizcard.text().strip()),        # 261117-10(명함 SOT §5.12) — 번호 꼴은 명함 환경설정(§5.24.9)
            "page_scroll_mode": self.cmb_page_scroll_mode.currentData() or "page",
            "hyperlink_top_offset_px": int(self.spin_hl_offset.value()),   # 260609-11(C8)
            "theme": self.cmb_theme.currentData(),                          # 260606-13
            "language": self.cmb_language.currentData(),     # 261008(다국어 SOT §4)
            "external_language_packs": self.chk_ext_lang.isChecked(),   # 261008-29(다국어 SOT §3.4)
        }
        if getattr(self, "ribbon_panel", None) is not None:
            from viewer.widgets.ribbon import DEFAULT_COLLECTION
            ids = [str(x) for x in self.ribbon_panel.result_ids()]
            out["ribbon_collection"] = [] if ids == [str(x) for x in DEFAULT_COLLECTION] else ids   # 빈 값 = 기본값
        else:
            out["ribbon_collection"] = [str(x) for x in (self._prefs.get("ribbon_collection") or [])]
        if getattr(self, "chk_collection_icon_only", None) is not None:      # 261204-46: 이 쪽을 안 만들었으면 옛 값 그대로
            out["ribbon_collection_icon_only"] = self.chk_collection_icon_only.isChecked()
        if getattr(self, "sc_panel", None) is not None:
            out["shortcuts"] = self.sc_panel.result_shortcuts()
            old_sc = dict(self._prefs.get("shortcuts") or {})
            for _sid in getattr(self, "_sc_hidden", ()):          # 261211-70: 감춘 줄(노트 끔의 view_note)은 저장 값 그대로
                if _sid in old_sc:
                    out["shortcuts"][_sid] = old_sc[_sid]
            out["capture_global"] = bool(self.sc_panel.result_capture_global())
        out.update(self.adv.result_prefs())
        out.update(self.rec.result_prefs())
        for fn in self._extra_results:
            try:
                out.update(fn() or {})
            except Exception:
                pass
        return out

    def _on_ext_lang_toggled(self, on: bool):
        """외부 언어팩을 켤 때 한 번 확인한다(다국어 SOT §13 '외부 팩의 신뢰'). 끌 때는 묻지 않는다."""
        if not on:
            return
        ans = QMessageBox.question(
            self, tr("외부 언어팩 사용"),
            tr("외부 언어팩은 릴리스와 함께 검사받지 않은 번역입니다.\n"
               "프로그램을 바꾸지는 못하지만 단추·안내 문구를 다르게 보이게 할 수 있습니다.\n"
               "믿을 수 있는 곳에서 받은 언어팩만 쓰세요.\n\n켤까요?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes:
            self.chk_ext_lang.setChecked(False)

    def _open_external_lang_dir(self):
        """외부 언어팩 폴더를 만들고(없으면) 탐색기로 연다(다국어 SOT §3.4)."""
        from viewer import i18n as _i18n
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        d = _i18n.external_dir()
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))
