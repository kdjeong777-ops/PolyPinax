"""메인 윈도우 - v1.6.2.

레이아웃 (v1.6.2): [Tree | Thumbs | MainView | RightPanel]
RightPanel = QSplitter(Vertical) [SearchArea(상) / ShotStrip(하)]

v1.6.2 변경 (v1.6.1 → v1.6.2):
- 선택 목록 히스토리 / 검색 히스토리 패널 **삭제**.
- 검색결과 오른쪽이 아닌 **아래**에 스크린샷 패널 배치.
- 스크린샷 PDF 저장 시 원본 PDF 페이지 1:1 재렌더 (`export_pdf_from_meta`).
- 검색결과 일괄 캡쳐 시 결과 개수가 한도를 넘으면 자동으로 한도 확장.
- 검색바 < > 버튼이 검색결과 리스트 전체(파일 경계 넘어) 순회.
- 책갈피 트리: PDF 내부 책갈피(TOC)가 있으면 갈매기로 펼쳐 자식 표시.

이전(v1.5.0~v1.6.1) 의 핵심 동작은 유지: 1:1 직접 렌더, 2장 보기, 검색 인덱싱, 즐겨찾기.
"""
from __future__ import annotations

import datetime as _dt
from viewer.modal_util import run_modal, run_menu
import json
import os
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import (Qt, QSettings, QStandardPaths, QThread, pyqtSignal,
                          QEventLoop, QObject, QTimer)
from viewer import updater as _updater_preload   # 260618-11: PyInstaller 번들 포함 보장(지연 import 누락 방지)
from viewer import components as _components_preload  # 260618-12: 구성요소 설치 모듈 번들 포함 보장
from PyQt6.QtGui import QAction, QKeySequence, QShortcut, QCursor, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QSplitter,
    QTabWidget,
    QFileDialog,
    QStatusBar,
    QMessageBox,
    QProgressBar,
    QMenu,
    QToolBar,
    QPushButton,
    QStyle,
    QLabel,
)

from viewer import side_panel_host as _sp
from viewer.i18n import tr, trp, korea_only, korea_only_visible   # 261008: 화면 문구·한국 전용(다국어 SOT §6·§7)
from viewer.branding import APP_NAME                          # 261114-6(마스터 §1.1): 보이는 이름
from viewer.edit_controller import EditMixin
from viewer.present_controller import PresentMixin
from viewer.print_controller import PrintMixin
from viewer.study_controller import StudyMixin
from viewer.update_controller import UpdateMixin
from viewer.sign_controller import SignMixin
from viewer.convert_controller import ConvertMixin   # 261014-11(형식 변환 SOT §2)
from viewer.ocr_batch_controller import OcrBatchMixin   # 261014-16(텍스트 창 SOT §5.5)
from viewer.study_folder import StudyFolderMixin   # 261205-1(책갈피창·저장 SOT §4.4.2 B3 — 일괄 OCR 폴더)
from viewer.compress_controller import CompressMixin    # 261014-21(마스터 §4.7.19)
from viewer.redact_controller import RedactMixin        # 261014-22(보안 SOT §14)
from viewer.compare_controller import CompareMixin      # 261014-23(마스터 §4.11)
from viewer.vprinter_controller import VPrinterMixin    # 261017(가상 프린터 SOT §4.4)
from viewer.jobs_controller import JobsMixin            # 261019-1(응답성 SOT §4.6): 작업 창·저장 안 한 OCR
from viewer.lite_controller import LiteMixin            # 261021-1(응답성 SOT §4.7): 가벼운 넘김(느린 컴퓨터)
from viewer.stamp_controller import StampMixin          # 261101-3(마스터 §4.6.11): 이미지 넣기·등록 이미지
from viewer.photo_controller import PhotoMixin          # 261104-2(사진 보기 SOT): 사진 모드(PolyPix)
from viewer.share_controller import ShareMixin          # 261105-9(마스터 §4.7.23): 전달 묶음
from viewer.doc_info_controller import DocInfoMixin     # 261107-3(마스터 §4.12): 정보 한 줄·문서 정보 창
from viewer.read_history_controller import ReadHistoryMixin   # 261205-54(열람 이력 SOT): 본 위치·열람 이력
from viewer.nav_trail_controller import NavTrailMixin         # 261211-206·-207(입력 SOT §3.2.8·§4.2): 보던 자리·PDF 웹 주소
from viewer.memo_controller import MemoMixin          # 261211-210(텍스트 창 SOT §12): 남이 단 메모 목록
from viewer.recover_controller import RecoverMixin   # 261211-208(책갈피창·저장 SOT §4.7.32): 비정상 종료 뒤 편집 되살리기
from viewer.split_kind_controller import SplitKindMixin  # 261116-13(사진 보기 SOT §4.47): 2단 ▾ PDF·PIX·스크린샷
from viewer import key_actions as _key_actions           # 261107-26: F5 의 대상(입력 SOT §3.2.3)
from viewer import settings_store, __version__
# v1.6.2: 히스토리 패널 제거. HistoryItem 만 last_main 직렬화용으로 남김.
from viewer.history import HistoryItem


from viewer.workers import (
    IndexWorker, SearchWorker, SearchFilesWorker, BookmarkerWorker, StudyBuildWorker, run_in_thread)
from viewer.widgets.bookmark_tree import BookmarkTree
from viewer.widgets.thumbs_list import PageThumbs
from viewer.widgets.main_view import MainView
from viewer.widgets.search_panel import SearchBar, SearchResults
from viewer.widgets.strip import MiniStrip
from viewer.widgets.pres_side_panel import SIDE_FONT_DEFAULT as _SIDE_FONT_DEFAULT   # 261205-32(점검 L4): 값은 한 곳
from viewer import page_color_ui as _pcui_ctx   # 261205-44: 우클릭 '바탕색 ▸'
from viewer.widgets.pres_side_panel import SIDE_KINDS as _SIDE_KINDS   # 261205-42(점검 L5): 패널 기본 내용 = SIDE_KINDS[0]
from viewer.widgets.study_panel import StudyPanel
from viewer import screenshot as ss
from viewer.resources_path import resource_path


def _autotag_text(d: int, t: int) -> str:
    """자동 태그 상태줄 — 워커는 두 바퀴(특징 읽기·태그 고르기)를 `전체 = 파일 수 × 2` 로 알린다.
    합친 수(150/200)는 내부 값이라 바퀴마다 `파일 k/n` 으로 보인다(디자인 SOT §2.7, 261026-2)."""
    from viewer.progress_text import step
    n = max(1, int(t) // 2)
    d = int(d)
    stage, k = (tr("파일 읽기"), d) if d <= n else (tr("태그 고르기"), d - n)
    return tr("태그 계산") + " · " + step(stage, k, n)


def _no_checked(slot):
    """메뉴 항목의 `triggered(bool)` 는 첫 인자로 `checked`(False)를 넘긴다 — 선택 인자가 있는 처리기(`action_sign_pdf(at_scene=None)`)는
    그것을 자기 인자로 받아 오류가 났다(261031-1, error.log `QRectF(False, False)` — 메뉴 '서명...' 이 아예 안 됐다). 인자 없이 부른다."""
    return lambda _checked=False: slot()


def _SHOT_LIMIT() -> int:
    """캡처창 카드 수 위 한계(261211-55, 스크린샷 SOT §10) — `strip.SHOT_MAX_LIMIT` 한 곳."""
    from viewer.widgets.strip import SHOT_MAX_LIMIT
    return SHOT_MAX_LIMIT


def _data_dir() -> Path:
    """index.db 등 데이터 폴더 = 설정 폴더(261009-22: 휴대용 모드·자식 프로세스가 같은 곳을 쓰게 한 길로 — 종전에도 같은 경로)."""
    from viewer.settings_store import settings_dir
    return settings_dir()


def _warm_read(path: str, chunk: int = 4 * 1024 * 1024) -> None:
    """261102-4(응답성 SOT §6): 파일을 파이썬 `read()` 로 한 번 훑는다(내용은 버린다) — **배경 스레드에서** 부른다.
    백신의 첫 열기 검사를 여기서 치르게 해, 뒤에 메인의 `fitz.open` 이 GIL 을 쥔 채 기다리지 않게 한다
    (PyMuPDF 는 디스크·검사를 기다리는 동안에도 GIL 을 놓지 않는다, §4 ③ — 색인의 `_prefetch` 와 같은 생각).
    설치본은 서명 없는 새 exe 가 쓴 파일이라 검사가 더 길다.
    261108-22(§4.9): 몸체는 `workers.warm_read` 하나 — 데운 파일로 적혀 저장 뒤 다시 열기가 곧바로 열린다."""
    from viewer.workers import warm_read
    warm_read(path, chunk)


def shot_save_photo_files(pairs) -> tuple:
    """261201-18(응답성 SOT §4.8): 스크린샷 '사진으로 저장' 의 몸체 — **배경에서**(`_file_op_bg`). `pairs` = [(원본, 대상)].
    확장자가 같거나 모르는 형식이면 복사, 아니면 대상 형식으로 인코딩해 쓴다. `([만든 대상], [(원본, 오류 글)])`."""
    import shutil
    out, bad = [], []
    for s, dst in pairs:
        try:
            ext = Path(dst).suffix.lower()
            if ext == Path(s).suffix.lower() or ext not in (".jpg", ".jpeg", ".webp", ".png"):
                shutil.copyfile(s, dst)
            else:
                from PIL import Image
                from viewer import image_tune
                with Image.open(s) as im:
                    data = image_tune.encode(im.convert("RGBA"), image_tune.fmt_of_path(dst))
                with open(dst, "wb") as fh:
                    fh.write(data)
            out.append(dst)
        except Exception as e:                       # noqa: BLE001
            bad.append((s, str(e)))
    return out, bad


class _MergeThread(QThread):
    """260611-33: PDF 병합/2단 배치를 백그라운드 스레드에서 실행(UI '응답 없음' 방지).
    job(progress)=실제 작업. progress(done,total,label)->bool(계속). 취소는 cancel()."""
    progressed = pyqtSignal(int, int, str)
    failed = pyqtSignal(str)
    cancelledSig = pyqtSignal()
    okSig = pyqtSignal()

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self._job = job
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def _progress(self, done, total, label):
        self.progressed.emit(int(done), int(total), str(label))
        return not self._cancel

    def run(self):
        from viewer.twoup import MergeCancelled
        try:
            self._job(self._progress)
        except MergeCancelled:
            self.cancelledSig.emit()
        except Exception as e:           # noqa: BLE001
            self.failed.emit(str(e))
        else:
            self.okSig.emit()


class _UpdateSignals(QObject):
    """260618-11: 업데이트 확인 스레드 → 메인 스레드 결과 전달."""
    done = pyqtSignal(object, bool)     # (info dict|None, manual)
    dl_done = pyqtSignal(str)           # 260618-24: 백그라운드 다운로드 완료(zip 경로|"")
    dl_progress = pyqtSignal(int, int)  # 261008-17(U13): 받는 중 (받은 바이트, 전체)


class MainWindow(EditMixin, PresentMixin, PrintMixin, StudyMixin, UpdateMixin, SignMixin, ConvertMixin, OcrBatchMixin, StudyFolderMixin, CompressMixin, RedactMixin, CompareMixin, VPrinterMixin, JobsMixin, LiteMixin, StampMixin, PhotoMixin, ShareMixin, DocInfoMixin, ReadHistoryMixin, RecoverMixin, MemoMixin, SplitKindMixin, NavTrailMixin, QMainWindow):
    SETTINGS_FILE = "settings.json"
    bgWriteFailed = pyqtSignal(str, str)     # 261108-15: 배경 쓰기 줄(`bg_write`)의 실패 — 배경 스레드에서 보내 메인에서 알림
    MAX_RECENT_FOLDERS = 10
    MAX_RECENT_FILES = 10
    AUTOTAG_ETA_MIN_S = 30                   # 261114-13: 태그 계산 남은 시간은 이보다 길 때만 적는다
    PROBE_IDX_RETRY_S = 3.0                  # 261201-6: 목록 조사 캐시 연결이 잠겨 실패하면 이만큼 다시 열지 않는다(응답성 SOT §4 ⑤)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  v{__version__}")
        self.resize(1700, 980)
        # 261009-16(응답성 SOT §4 ③·§4.4): 한국어 띄어쓰기(kiwi)는 자식 프로세스에 — 이 스레드는 그 준비를 기다리지 않는다.
        #   261009-17: 자식은 **처음 물을 때** 띄운다(약 300MB — 한글 본문을 안 보는 실행에서 쓰지 않게, CLAUDE.md '자원 최소').
        from viewer import kiwi_space as _kiwi_space
        _kiwi_space.set_ui_thread()
        # 261014-1(입력 SOT §2.11): 휠은 시작한 창에서만 — 텍스트 창에서 굴리던 남은 휠이 본문으로 새지 않게
        from viewer.wheel_latch import WheelLatch
        self._wheel_latch = WheelLatch(self)
        QApplication.instance().installEventFilter(self._wheel_latch)
        # 261201-1·-2(디자인 SOT §2.9.2 '단추 툴팁의 키'): 단추 툴팁 키캡·글 칸 표준 메뉴 키 칸 — 앱 필터 하나(툴팁·메뉴 Polish 만 본다)
        from viewer.widgets import key_hints as _key_hints
        _key_hints.install()

        # v1.6.2: 히스토리 패널/모델 제거
        self._current_main: Optional[HistoryItem] = None
        self._folder: Optional[Path] = None
        self._hyperlinks = None              # 260609-3: 폴더별 HyperlinkStore
        self._page_meta = None               # 260609-14: 폴더별 PageMetaStore(크롭·숨김)
        # 261011-2(§4.7.16): 저장 전 회전(page_meta rotation)을 `PdfDocument` 가 `/Rotate` 에 덧입히게 알려 준다
        from viewer import page_rotate as _pr
        _pr.set_provider(lambda p: self._rotations_for(p))
        self._edit_snap = None               # 260609-23(J2): 편집모드 진입 시 스냅샷
        self._edit_dirty = False             # 260609-23(J2): 미저장 변경 여부
        self._db_path = _data_dir() / "index.db"
        # 단어장 상태
        self._study_pdf: Optional[Path] = None
        self._study_store = None        # StudyStore (lazy)
        self._user_store = None         # UserStore (사용자 편집, lazy)
        self._dict_store = None         # DictStore (계층형 전문 용어사전, lazy) — P1
        self._spot_terms_cache = None   # P4: 다단어 용어 spotting 목록 캐시
        self._page_term_rects = {}      # P4: 현재 페이지 spotted 용어 → rects
        self._tts = None                # TTS (lazy)
        self._study_threads: list = []   # 빌드 워커/스레드 참조 보존
        self._last_read_page = -1        # 자동읽기 중복 방지
        self._ar_items: list = []        # 단어장 자동읽기: 현재 페이지 (lemma,lang)
        self._ar_idx = 0
        self._ar_advancing = False       # 리더가 페이지를 넘기는 중(사용자 이동과 구분)
        from PyQt6.QtCore import QTimer as _QTimer
        self._autoread_timer = _QTimer(self)
        self._autoread_timer.setInterval(180)
        self._autoread_timer.timeout.connect(self._on_autoread_tick)
        self._thread_keep: list = []
        self._index_workers: list = []      # 260611-89: 진행 중 인덱싱(폴더/파일 전환 시 취소)
        self._search_scope = None           # 260616-3: 검색 한정 파일 집합(책갈피 목록). None=전체
        self._last_results: list = []
        self._recent_folders: list = []
        self._recent_files: list = []         # 261008-11: 파일 메뉴 '최근 파일'
        self._recent_searches: list = []      # 261025-5(검색창 SOT §10): 즐겨찾기 탭 '최근 검색어' — {query, case, regex}
        self._current_shot_path = None        # v1.6.7 E1: 표시 중 스크린샷 카드 원본 path
        self._favorites: list = []
        self._law_favorites: list = []        # 260616-6: 법령·고시 즐겨찾기(메인 즐겨찾기 아래 별도)
        self._law_panel = None                # 260616-19: 임베드된 법령·고시 패널
        self._law_window = None               # 260616-19: 전체화면 팝아웃 창(없으면 임베드)
        self._law_saved = None                # 법령 패널 표시 전 메인 레이아웃 백업
        self._kcsc_panel = None               # 260618-37: 건설기준(KCSC) 패널(법령과 동일 슬롯)
        self._kcsc_window = None
        self._kcsc_saved = None
        self._kcsc_favorites: list = []       # 260618-39: 건설기준 즐겨찾기
        self._kipo_panel = None               # 260618-43: 특허(KIPO) 등록정보 패널(동일 슬롯)
        self._kipo_window = None
        self._kipo_saved = None
        self._content_panel = None            # 260623: 메인 검색바가 본문 검색할 우측 패널(없으면 PDF)
        self._content_query = ""              # 260623: 우측 패널 본문 검색어(◀▶ 이동용)
        self._kipo_favorites: list = []       # 260618-43: 특허 즐겨찾기
        self._prefs: dict = {
            "restore_session": True, "restore_last_page": True,
            "restore_screenshots": False, "screenshot_max": 30,   # 폐지 키(읽지 않음) — 남는 값은 False 하나(261205-68)
            "open_edit_mode": True,       # 260822: 시작 시 편집 모드(기본) / 보기 모드
            # v1.6.23: 상단 토글 툴바만 prefs 로 관리 (기본 숨김).
            # 패널(검색결과/스크린샷) 가시성은 panels_visible 로 저장·복원, 기본 True.
            "show_panel_toolbar": True,   # 260606-25: 패널 툴바 기본 보이기
            "ribbon_collection_icon_only": True,   # 261204-46(디자인 SOT §2.9.4): 모음 그림만 보기(기본 켬)
            "cross_file_nav": True,       # 260609-2/28: 페이지 경계에서 다음/이전 파일 이동(기본 켜짐)
            # 260914-1(입력 SOT §2.9·§2.10): 쪽 넘김 애니메이션(기본 켜짐) · 이동 방식(기본 한 쪽씩)
            "page_flip_anim": True,
            "page_scroll_mode": "page",
            "lite_flip": "auto",          # 261021-1(응답성 SOT §4.7): 가벼운 넘김 auto/on/off
            # 261202-1(텍스트 창 SOT §11): 오른쪽 번역창 켬·방향(auto|en-ko|ko-en)
            "text_translate": True,   # 261203-5(텍스트 창 SOT §11.5): 기본 켬(종전 꺼짐 — 저장된 값은 설정 판 16 이 한 번 켬으로)
            "text_translate_dir": "auto",
            "text_translate_mode": "side",   # 261203-3(텍스트 창 SOT §11.5): side(나란히)|only(번역만) — [번역] 본체가 켤 때 쓰는 보기
            # 260609-3: 하이퍼링크 URL 허용 도메인(youtube 등). 빈 값이면 모듈 기본 사용.
            "hyperlink_url_allowlist": [],
            # 260609-11(C8): 페이지 내 하이퍼링크 버튼의 상단 오프셋(px)
            "hyperlink_top_offset_px": 10,
            # 260609-5: 발표 포인터 프리셋(빈 값이면 모듈 기본)·활성 인덱스
            "presentation_pointers": [],
            "presentation_pointer_active": 0,
            # 260609-6: 발표 상하 2분할·중앙 겹침%
            "presentation_overlap_pct": 10,
            # 260905(발표 SOT §4.1): 좌우 2쪽 보기·맞쪽(영속)
            "presentation_dual": False,
            "presentation_facing": False,
            "presentation_other_screen": False,     # 261021-3(발표 SOT §6.1): 띠 '본화면/다른 화면'
            "presentation_back_zone_pct": None,     # 261025-3(발표 SOT §3.1): 왼쪽 뒤로 가기 영역 폭(%). None = 기본값(presentation.BACK_ZONE_DEFAULT — 261025-5 보완, 값은 한 곳)
            "presentation_vocab": False,            # 261107-37(발표 SOT §6.2): 띠 '단어장' — 밑줄·뜻 풍선
            "presentation_side_panel": False,       # 261205-9(발표 SOT §6.5): 띠 '우측 패널'
            "presentation_side_kind": _SIDE_KINDS[0],  # 261205-9(§6.5): 패널 내용 SIDE_KINDS 중 하나(기본 번역 — 261205-42 값은 한 곳)
            "presentation_side_font": _SIDE_FONT_DEFAULT,  # 261205-9(§6.5): 패널 글 크기 pt(261205-32: 값은 pres_side_panel 한 곳)
            "presentation_side_pin": False,         # 261205-9(§6.5): 패널 핀 고정
            "presentation_page_color": None,        # 261205-33·-44·-68(발표 SOT §6.7): 띠 '바탕색' — None = 흰색(본화면과 따로)
            "page_color": "default",                # 261205-44(디자인 SOT §2.26): 보기 탭 '바탕색' — auto·default(흰색, 기본·테마 무관)·sepia·dark
            # 260609-16(F3): 발표 펜(빈 값이면 모듈 기본)·활성·단축키
            "presentation_pens": [],
            "presentation_pen_active": 0,
            "presentation_pen_keys": [],
            "presentation_pen_straight": True,   # 260609-18(G3)
            "presentation_eraser_widths": [12, 30],  # 260609-20(I3)
            # 260611-2: 본문·발표 공유 선긋기 — 펜5(빈 값이면 MV 기본)·선종류·지우개폭·하이라이트투명도
            "draw_pens": [],
            "draw_line_mode": 0,                 # 0=직선 1=하이라이트 2=자유곡선
            "draw_eraser_widths": [12, 30],
            "draw_highlight_alpha": 35,          # 하이라이트 불투명도(%)
            "annot_author": "",                  # 261204-13(책갈피창·저장 SOT §4.7.16): 하이라이트 주석 작성자 — 비면 Windows 사용자 이름
            "read_history": {"on": False, "drive": True, "name": ""},   # 261205-54(열람 이력 SOT §8): 기본 끔
            "notes": {"on": False, "sync": False, "online_cite": False, "export_dir": "", "img_drop": "ask"},   # 261211-57(노트 SOT §15.1): 기본 끔
            "capture_global": False,             # 260611-3(6): 화면 캡처 전역 단축키 사용
            # 260609-17(F4): 녹화
            "recording_dir": "",
            "presentation_title_dir": "",          # 261211-175(발표 SOT §6.11): 타이틀 저장 폴더 — 빈 값 = 문서\\PolyPinax Titles
            "presentation_title_pick": {},         # 261211-175: 고른 타이틀 {"style","item"}
            "recording_audio_mode": "mic",   # none/mic/system/both
            "recording_mic": "",
            "recording_system": "",
            "recording_keys": [],            # [녹화/재개, 중지]
            "ffmpeg_path": "",
            "recording_test_ok": False,      # 260611-25: 녹화 테스트 합격 결과
        }

        self._build_ui()
        self._build_toolbar()
        self._build_menus()
        self._wire_signals()
        self._restore_settings()
        self._photo_init()                   # 261104-2(사진 보기 SOT 4.1·4.10): 보기 종류·모드 토글 — 리본·설정 뒤
        self._bizcard_btn_init()             # 261117-56(명함 SOT §5.27): 모드 토글 오른쪽 명함 아이콘 — 별도 프로그램
        self._note_btn_init()                # 261211-57(노트 SOT §12.1): 명함 왼쪽 PolyNote 아이콘 — 탭 줄이 생긴 뒤
        # 260628(FIX): API 키 미입력 게이팅을 **시작 시에도** 적용. 종전에는
        #   `_apply_prefs`(설정 확인 시)에서만 불려서, 키가 없어도 프로그램을 새로 켜면
        #   법령·건설기준·특허 버튼이 그대로 보이고 메뉴도 활성 상태였다.
        try:
            self._gate_api_dependent_ui(self._prefs)
        except Exception:
            pass
        self._update_right_panel_visibility()   # 260606-10: 패널 비면 메인 전체 폭
        # 260825: 검색 색인이 비어 있으면(트라이그램 마이그레이션 잔재 등) 자동 재인덱싱
        QTimer.singleShot(1200, self._startup_index_check)
        # 261014-3(마스터 §14.8.1): 지난 실행들이 남긴 앱 임시 폴더를 치운다 — `os._exit` 종료라 끝날 때는 못 지운다
        from viewer import temp_sweep as _ts
        QTimer.singleShot(8000, _ts.sweep_in_background)

        # 260618-11: 업데이트 — 스레드 결과를 메인 스레드로 전달하는 시그널 홀더
        self._update_sig = _UpdateSignals()
        self._update_sig.done.connect(self._on_update_result)
        self._update_sig.dl_done.connect(self._on_bg_dl_done)   # 260618-24
        self._pending_update = None    # 260618-24: 새 버전 info(있으면 종료 시 업그레이드 제안)
        self._pending_zip = None       # 260618-24: 미리 받아둔 업데이트 zip 경로
        self._dl_in_progress = False
        self._updating = False         # 260618-24: 업그레이드 진행 중(종료 시 재질문 방지)
        # 시작 시 자동 확인(배포 exe + 설정 켜짐) — 4초 뒤 백그라운드
        try:
            from viewer import updater as _upd
            if _upd.is_frozen() and self._prefs.get("auto_check_update", True):
                QTimer.singleShot(4000, lambda: self._check_for_updates(manual=False))
        except Exception:
            pass

    # ===== UI =========================================================
    def _build_ui(self):
        self.setAcceptDrops(True)             # v1.6.11 I2: PDF/폴더 드래그&드롭
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # v1.6.2: 4단 가로 분할 (이전 5단에서 히스토리 영역 삭제)
        # 260616-12: 손잡이 더블클릭으로 책갈피/썸네일 접기·펴기
        from viewer.widgets.toggle_splitter import ToggleSplitter
        self.splitter = ToggleSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(8)

        # 1단 책갈피 트리 — 260611-75: 기본 폭 좁게. 260618-19: 세로 스플리터로 래핑
        #   (상=현재 폴더 책갈피, 하=우측 2단 창이 '다른 폴더' 파일일 때 그 파일 표시).
        self.bookmark_tree = BookmarkTree()         # 상단 = 좌측 창 폴더 목록
        self.bookmark_tree.suggest_provider = self._autotag_suggest_single  # 260830 P3(§8.1)
        self.bookmark_tree.tag_apply_provider = self.open_tag_apply     # 261111-6(태그 SOT §8.7): '#' 메뉴 '해시태그 수정'(261113-9)
        self.bookmark_tree.tag_export_provider = self.open_tag_export   # 261111-8(태그 SOT §8.8): '해시태그 폴더로 사본 저장'
        self.bookmark_tree.setMinimumWidth(150)
        self.bookmark_tree_right = BookmarkTree()   # 260618-22: 하단 = 우측 창 폴더 목록(2단·다른폴더)
        self.bookmark_tree_right.setMinimumWidth(150)
        # 261024-4(마스터 §15): 책갈피창이 본문에 열린 파일을 다시 열지 않게 — 두 책갈피창 모두에
        self.bookmark_tree.toc_provider = self._open_doc_toc
        self.bookmark_tree_right.toc_provider = self._open_doc_toc
        self._bk_split = QSplitter(Qt.Orientation.Vertical)
        self._bk_split.addWidget(self.bookmark_tree)
        self._bk_split.addWidget(self.bookmark_tree_right)
        self._bk_split.setCollapsible(0, False)
        self._bk_split.setCollapsible(1, True)
        self.bookmark_tree_right.hide()             # 기본 숨김(같은 폴더/1단/우측 비었을 때)
        self._folder_right = None                   # 우측 창 폴더
        self.splitter.addWidget(self._bk_split)

        # 2단 페이지 썸네일
        self.page_thumbs = PageThumbs()
        self.page_thumbs.set_image_resolver(self._thumb_images_for)  # 260611-18(A5)
        self.splitter.addWidget(self.page_thumbs)

        # 3단 메인 뷰어 — 260606-8: 2분할(활성 창 라우팅). 기본 단일(오른쪽 숨김).
        from PyQt6.QtWidgets import QFrame
        self._mv = [MainView(), MainView()]
        self._active_pane = 0
        self._split_on = False               # 2분할 상태(가시성 대신 플래그로 추적)
        self._panel_in_drawer = False        # 260606-19: 우측 패널이 슬라이드 드로어에 있는지
        self._panes: list = []
        self.main_split = QSplitter(Qt.Orientation.Horizontal)
        for _i, _mv in enumerate(self._mv):
            _fr = QFrame()
            _fr.setObjectName(f"pane{_i}")
            _pl = QVBoxLayout(_fr)
            _pl.setContentsMargins(0, 0, 0, 0)
            _pl.setSpacing(0)
            _pl.addWidget(_mv)
            self._panes.append(_fr)
            self.main_split.addWidget(_fr)
        self._panes[1].setVisible(False)         # 기본 단일
        self.main_split.setSizes([1000, 1000])
        self.splitter.addWidget(self.main_split)

        # 4단 우측 패널 = 검색결과(상) + 스크린샷(하) 세로 분할
        self.right_panel = self._build_right_panel()
        self.splitter.addWidget(self.right_panel)

        # 260603/.../260606-11: 본문 읽기 — 단일 컨트롤러(읽기 대상=클릭한 창),
        #   각 창(2분할 포함)에 읽기 ▶/■+풀다운+mp3+캡쳐 버튼을 둠(각 창에서만 동작).
        # 260606-17: 캡쳐 모드 상태(전체화면/지정/사용자크기1~5 + 복사크기)
        self._cap_mode = "full"
        self._cap_copy = "visible"
        from viewer.widgets.capture_settings import normalized as _cap_norm   # 261211-87: 기본 이름은 빈 이름(언어 따라감)
        self._cap_sizes = _cap_norm([])
        self._cap_btns = []       # 261025-10: 두 창의 캡쳐 단추 — 테마를 바꾸면 카메라를 다시 그린다(261108-24: 모드 메뉴도 이 단추)
        from viewer.widgets.read_aloud import ReadAloud
        self.read_aloud = ReadAloud(self)
        self._read_btns = [self._build_pane_controls(0),
                           self._build_pane_controls(1)]
        self.btn_read = self._read_btns[0]          # 261108-24: 읽기 분할 단추 하나(재생 구간 메뉴는 ▾ 칸)
        # 260606-12: ▶/■ 표시는 '그 창이 읽는 중'일 때만 — 두 창 동기화 버그 방지
        try:
            self.read_aloud.stateChanged.disconnect()   # make_read_button 의 기본 on_state 제거
        except Exception:
            pass
        self.read_aloud.stateChanged.connect(lambda _=False: self._update_read_buttons())
        # 단어장 재생구간 메뉴의 성우 목록 공유 — 메뉴를 처음 열 때(261014-26, 마스터 §5 시작 import)
        self.study_panel.set_voices(lambda: self._study_get_tts().voice_names())

        self.splitter.setSizes(self.DEFAULT_SPLITTER_SIZES)
        for i in (0, 1, 3):
            self.splitter.setCollapsible(i, True)
        # M1: 좌1을 좌우로 조절해도 좌2/우4 폭 유지, 메인 뷰어만 신축
        for i in range(self.splitter.count()):
            self.splitter.setStretchFactor(i, 1 if i == 2 else 0)
        # 261107-15(디자인 SOT §2.4.1): 오른쪽 패널이 드로어일 때 본문 오른쪽 끝 바깥에 열고 닫기 띠 자리(`_drawer_gap`)를 둔다 —
        #   본문이 그만큼 좁아지고, 띠(`DrawerBand`)는 그 위에 놓여 스크롤바와 겹치지 않는다.
        from viewer.widgets.drawer_band import BAND_W as _BAND_W
        _row = QHBoxLayout()
        _row.setContentsMargins(0, 0, 0, 0)
        _row.setSpacing(0)
        _row.addWidget(self.splitter, 1)
        self._drawer_gap = QWidget()
        self._drawer_gap.setFixedWidth(_BAND_W)
        self._drawer_gap.hide()
        _row.addWidget(self._drawer_gap)
        layout.addLayout(_row)

        # 상태바
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        # 261108-15(응답성 SOT §6): 설정·사이드카·태그·고친 글은 배경 줄이 쓴다 — 실패하면 메인에서 한 줄 알림(까닭은 error.log)
        from viewer import bg_write as _bgw
        self.bgWriteFailed.connect(lambda p, why: self.status.showMessage(
            tr("저장하지 못했습니다: {e}").format(e="%s — %s" % (os.path.basename(p), why)), 10000))
        _bgw.on_error = self.bgWriteFailed.emit
        # 261008-29(다국어 SOT §3.4): 고른 언어의 팩을 찾지 못해 물러났으면 한 번 알린다(설정 값은 그대로)
        from viewer import i18n as _i18n_fb
        if _i18n_fb.fallback_from():
            QTimer.singleShot(1500, lambda c=_i18n_fb.fallback_from(): self.status.showMessage(
                tr("'{code}' 언어팩을 찾지 못해 다른 언어로 표시합니다 (설정은 그대로입니다).").format(code=c), 10000))
        # 261025-4(디자인 SOT §2.8.6): 책갈피창 개수 글('N개 PDF')은 진행 메시지 자리(왼쪽) 일반 칸 —
        #   임시 메시지(진행·알림)가 떠 있는 동안 QStatusBar 가 스스로 숨기고, 지워지면 다시 보인다.
        self._bk_count = QLabel()
        self._bk_count.setObjectName("bkCount")
        self._bk_count.setContentsMargins(4, 0, 0, 0)   # 임시 메시지 글자와 같은 x 에서 시작
        self.status.addWidget(self._bk_count, 1)
        # 261211-88(디자인 SOT §2.8.6·텍스트 창 SOT §2·노트 SOT §10, 사용자 지시): 오른쪽 탭의 아래 정보 줄(텍스트 창 'p.n · 줄 수',
        #   노트 [이력 (n)])은 상태 줄 메시지 자리의 일반 칸 — 보이는 탭의 것만, 임시 메시지(알림)가 잠깐 덮고 지워지면 돌아온다.
        self._panel_info = QWidget()
        self._panel_info.setObjectName("panelInfo")
        _pil = QHBoxLayout(self._panel_info)
        _pil.setContentsMargins(0, 0, 8, 0)
        _pil.setSpacing(4)
        _pil.addWidget(self.text_panel.detach_info())
        self.status.addWidget(self._panel_info, 0)
        self.search_tabs.currentChanged.connect(lambda _i: self._sync_panel_info())
        self.search_tabs.installEventFilter(self._panel_info_watch())
        QTimer.singleShot(0, self._sync_panel_info)   # 261211-163: 처음 한 번 — 탭 칸이 처음부터 숨어 있으면 보임/숨김 이벤트가 없어 텍스트 창 정보 줄이 남고, 본문 정보 줄이 그 글을 비켜 숨었다
        self._bk_progress = {}               # 책갈피창 → 그 창이 띄운 진행 글(끝나면 그 글일 때만 지운다)
        for _bt in (self.bookmark_tree, self.bookmark_tree_right):
            _bt.countChanged.connect(self._update_bk_count)
            _bt.noticeRequested.connect(lambda text, ms, t=_bt: self._on_bk_notice(t, text, ms))
        self._update_bk_count()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(220)
        self.status.addPermanentWidget(self.progress)       # 보임은 jobs_controller 가 정한다(261106-19, 응답성 SOT §4.6)
        self._lite_init()                    # 261021-1(응답성 SOT §4.7): 가벼운 넘김 표시
        self._jobs_init()                    # 261019-1: 진행 바 누르면 작업 창 + 저장 안 한 OCR 단추
        self._build_zoom_buttons()           # 261021-5(입력 SOT §3.2): 맨 오른쪽 + 0 −
        from viewer.widgets.page_nav_bar import PageNavHost   # 261105-26(디자인 SOT §2.9.2): 쪽 이동 = 본문 창 가운데 아래
        self.page_nav_host = PageNavHost(self.status, self._mv, self._panes)
        self._doc_info_init()                # 261107-3(디자인 SOT §2.8.6.1): 본문 창 왼쪽 끝 정보 한 줄
        self._trail_setup()                  # 261211-207(입력 SOT §3.2.8): 창마다 보던 자리 목록
        self._rh_init()                      # 261205-54(열람 이력 SOT): 켜져 있을 때만 기록·본 위치
        self._notes_init()                   # 261211-57(노트 SOT §5.1): 켜져 있을 때만 노트 탭(끄면 노트 패키지를 들여오지 않음)

        self.setCentralWidget(central)
        self._central = central
        self._build_drawer(central)

    # ===== 260606-9: 2분할 시 검색·스크린샷 슬라이딩 드로어(오버레이) =======
    def _build_drawer(self, central):
        from PyQt6.QtWidgets import QVBoxLayout as _VB
        from PyQt6.QtCore import QPropertyAnimation
        from viewer.widgets.drawer_band import DrawerBand, OutsideClickCloser
        self._drawer = QWidget(central)
        self._drawer.setObjectName("drawer")
        self._drawer.setAutoFillBackground(True)
        self._style_drawer()                 # 261107-15: 바탕·테두리는 디자인 SOT §2.5 토큰(테마를 따른다)
        _dl = _VB(self._drawer)
        _dl.setContentsMargins(0, 0, 0, 0)
        self._drawer_lay = _dl
        self._drawer.hide()
        self._drawer_open = False
        # 261107-15(디자인 SOT §2.4.1, 사용자 결정 '스크롤바 밖 옅은 띠'): 종전 손잡이(스크롤바 위에 겹친 QToolButton)를 띠로
        self._drawer_btn = DrawerBand(central)
        self._drawer_btn.toggled.connect(self._on_drawer_band)
        self._drawer_btn.hide()
        # 261112-21(디자인 SOT §2.4.1, 사용자 지시): 띠로 펼친 드로어는 바깥을 누르면 접는다 — 감시는 펼쳐 둔 동안만
        self._drawer_closer = OutsideClickCloser(self, (self._drawer, self._drawer_btn), self._drawer_close_outside)
        self._drawer_anim = QPropertyAnimation(self._drawer, b"geometry", self)
        self._drawer_anim.setDuration(180)
        self._drawer_anim.finished.connect(self._on_drawer_anim_done)
        # 260606-13: 캡쳐 시 드로어를 잠깐 펼쳤다가 작업 없으면 1.5초 후 접기
        from PyQt6.QtCore import QTimer as _QTimer
        self._drawer_timer = _QTimer(self)
        self._drawer_timer.setSingleShot(True)
        self._drawer_timer.timeout.connect(self._on_drawer_idle_timeout)

        # 260829(§19.11 P-C): 창 비활성 15분 → 렌더 캐시 자발 해제(복귀 프리징 대책).
        #   활성화되면 changeEvent 가 stop — 실사용 중에는 절대 발화하지 않는다.
        self._idle_release_timer = _QTimer(self)
        self._idle_release_timer.setSingleShot(True)
        self._idle_release_timer.setInterval(15 * 60 * 1000)
        self._idle_release_timer.timeout.connect(self._release_render_memory)

    def _style_drawer(self, dark=None) -> None:
        """드로어 바탕·왼쪽 테두리 — 디자인 SOT §2.5 '패널 배경'·'테두리'(261107-15, 종전 테마마다 따로 적은 고정 값)."""
        from viewer.widgets.drawer_band import PANEL_BG, HOVER_BG, _tok
        d = getattr(self, "_drawer", None)
        if d is not None:
            bg, line = ((PANEL_BG[0], HOVER_BG[0]) if dark else (PANEL_BG[1], HOVER_BG[1])) if dark is not None \
                else (_tok(PANEL_BG), _tok(HOVER_BG))
            d.setStyleSheet("QWidget#drawer{background:%s; border-left:1px solid %s;}" % (bg, line))
        b = getattr(self, "_drawer_btn", None)
        if b is not None:
            b.update()

    def _drawer_auto_show(self):
        """캡쳐 시 드로어를 슬라이드로 펼치고 1.5초 자동 접기 타이머 시작."""
        if not getattr(self, "_panel_in_drawer", False):
            return
        if not self._drawer_open:
            self._toggle_drawer()
        self._drawer_timer.start(1500)

    def _on_drawer_idle_timeout(self):
        if not self._panel_in_drawer or not self._drawer_open:
            return
        # 마우스가 드로어 위에 있으면(작업 중) 접지 않고 연장
        try:
            from PyQt6.QtGui import QCursor
            local = self._drawer.mapFromGlobal(QCursor.pos())
            if self._drawer.rect().contains(local):
                self._drawer_timer.start(1500)
                return
        except Exception:
            pass
        self._toggle_drawer()      # 접기

    def _on_drawer_band(self):
        """띠 누름·Enter — 사용자가 펼치면 바깥 누름 감시를 건다(261112-21). 캡처 자동 펼침(`_drawer_auto_show`)은 걸지 않는다."""
        self._toggle_drawer()
        if self._drawer_open:
            self._drawer_closer.arm()

    def _drawer_close_outside(self):
        if getattr(self, "_panel_in_drawer", False) and self._drawer_open:
            self._drawer_timer.stop()
            self._toggle_drawer()

    def _drawer_width(self) -> int:
        return min(360, max(220, self._central.width() // 2))

    def _position_handle(self):
        """261107-15(디자인 SOT §2.4.1): 열고 닫기 띠 — 접힌 때는 본문 바깥 자기 자리(`_drawer_gap`) 위, 펼친 때는 패널 왼쪽 가장자리.
        창 높이 전부라 스크롤 손잡이와 비킬 일이 없다(종전 260606-20 비킴은 없앴다)."""
        W = self._central.width(); H = self._central.height()
        bw = self._drawer_btn.width()
        dw = self._drawer_width()
        hx = (W - dw - bw) if self._drawer_open else (W - bw)
        self._drawer_btn.setGeometry(max(0, hx), 0, bw, H)
        self._drawer_btn.set_open(self._drawer_open)
        self._drawer_btn.raise_()

    def _position_drawer(self):
        W = self._central.width(); H = self._central.height()
        dw = self._drawer_width()
        x = (W - dw) if self._drawer_open else W
        self._drawer.setGeometry(x, 0, dw, H)
        self._position_handle()

    def _toggle_drawer(self):
        if not self._panel_in_drawer:
            return
        from PyQt6.QtCore import QRect
        self._drawer_open = not self._drawer_open
        if not self._drawer_open:
            self._drawer_closer.disarm()       # 261112-21: 접히면 감시를 뗀다(어느 길로 접히든)
        W = self._central.width(); H = self._central.height()
        dw = self._drawer_width()
        self._drawer.show(); self._drawer.raise_()
        self._drawer_anim.stop()
        self._drawer_anim.setStartValue(self._drawer.geometry())
        self._drawer_anim.setEndValue(QRect((W - dw) if self._drawer_open else W, 0, dw, H))
        self._drawer_anim.start()
        self._position_handle()

    def _on_drawer_anim_done(self):
        if not self._drawer_open:
            self._drawer.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        try:
            if getattr(self, "_panel_in_drawer", False):
                self._position_drawer()
        except Exception:
            pass

    # ===== 260606-8: 2분할 메인 뷰어 (활성 창 라우팅) =====================
    @property
    def main_view(self):
        """기존 코드 호환: '활성 창'을 반환(거의 모든 기능이 활성 창에 작동)."""
        return self._mv[self._active_pane]

    def _build_pane_controls(self, idx: int):
        """260606-11: 한 메인 창(idx)의 툴바에 읽기 ▶/■+풀다운, mp3, 캡쳐 버튼을 구성.
        읽기/ mp3 는 '그 창'을 대상으로 동작. (좌→우: [📷 전체|▾][▶ 전체|▾][mp3] — 261108-24 분할 단추, 디자인 SOT §2.10)"""
        from viewer.widgets.read_aloud import make_read_button
        from PyQt6.QtWidgets import QWidget as _QW, QHBoxLayout as _HB, QToolButton as _TB
        from PyQt6.QtGui import QIcon as _QIcon
        from PyQt6.QtCore import QSize as _QSize
        mv = self._mv[idx]
        H = mv.TOOLBAR_H
        btn_read = make_read_button(self.read_aloud, self)
        btn_read.setFixedHeight(H)                # 폭은 아이콘 + 글자 + ▾ 칸에 맞춤(261017-1·261108-24)
        try:
            btn_read.clicked.disconnect()        # 기본 controller.toggle 해제
        except Exception:
            pass
        btn_read.clicked.connect(lambda _=False, i=idx: self._pane_read_toggle(i))
        grp = _QW()
        # 260606-18: 캡쳐 드롭다운과 읽기 ▶ 사이 구분 여백
        gl = _HB(grp); gl.setContentsMargins(10, 0, 0, 0); gl.setSpacing(1)
        gl.addWidget(btn_read)
        # mp3(이 창 대상)
        mp3 = _TB(self)
        mp3.setToolTip(tr("읽기 저장 — 이 창의 PDF를 mp3(+가사)로: 원문·번역문, 범위·책갈피, 나누기, 음성을 고른다"))   # 261211-41(영상·음성 SOT §1.17)
        mp3.clicked.connect(lambda _=False, i=idx: self._on_main_mp3(view=self._mv[i]))
        mp3.setFixedHeight(H)
        try:
            from viewer.widgets.icons import color_icon as _ci, BTN_ICON_PX as _BIP
            mp3.setIcon(_ci("mp3", size=_BIP))      # 261031-18(디자인 SOT §4.5): ▶ 와 같은 색 — 테마가 바뀌면 _set_fav_icons 가 다시
            mp3.setIconSize(_QSize(_BIP, _BIP))     # 디자인 SOT §4.6: 위아래 여백(종전 24 는 단추를 꽉 채웠다)
            mp3.setProperty("colorIcon", "mp3")
        except Exception:
            mp3.setText("mp3")
        cap = self._make_capture_button(idx)             # 261108-24: 카메라 + 모드 글자 + ▾ 한 단추
        cap_grp = _QW()
        # 260606-18: › 와 캡쳐 버튼 사이 구분 여백
        cgl = _HB(cap_grp); cgl.setContentsMargins(10, 0, 0, 0); cgl.setSpacing(1)
        cgl.addWidget(cap)
        if idx == 0:
            self.btn_capture = cap
            self.btn_main_mp3 = mp3
        # add_main_button 은 ‹›바 우측 첫 칸에 끼움 → '오른쪽 먼저' 추가
        mv.add_main_button(mp3)
        mv.add_main_button(grp)
        mv.add_main_button(cap_grp)
        return btn_read

    def _update_read_buttons(self):
        """260606-12: 각 창의 ▶/■ 는 '그 창이 읽는 중'일 때만 ■(빨강). 261025-10: 색 아이콘(디자인 SOT §4.5)."""
        from viewer.widgets.read_aloud import set_play_state
        for i, btn in enumerate(getattr(self, "_read_btns", [])):
            on = (self.read_aloud.is_active()
                  and getattr(self.read_aloud, "_view", None) is self._mv[i])
            set_play_state(btn, on)

    def _pane_read_toggle(self, idx: int):
        """그 창(idx)의 읽기 시작/정지(다른 창이 읽는 중이면 멈추고 이 창으로)."""
        ra = self.read_aloud
        if ra.is_active() and getattr(ra, "_view", None) is self._mv[idx]:
            ra.stop()
            return
        if ra.is_active():
            ra.stop()
        self._set_active_pane(idx)
        ra.set_target(self._mv[idx], idx)
        if self._maybe_offer_ocr(self._mv[idx]):   # 읽을 내용 없으면 OCR 제안(아이템3)
            return
        ra.start()

    from viewer.widgets.icons import BTN_ICON_PX as CAPTURE_ICON_PX     # 261025-10(디자인 SOT §2.10·§4.6): 카메라 — mp3 음표와 같은 크기

    def _set_capture_icon(self, b, dark=None):
        """캡쳐 단추 카메라 — 테마별 색 아이콘(디자인 SOT §4.5). 종전 `screenshot.png` 는 테두리 안의 작은 카메라라 작아 보였다."""
        from PyQt6.QtCore import QSize
        from viewer.widgets.icons import color_icon
        b.setIcon(color_icon("camera", dark, self.CAPTURE_ICON_PX))
        b.setIconSize(QSize(self.CAPTURE_ICON_PX, self.CAPTURE_ICON_PX))

    # ===== 260606-17: 캡쳐 모드(전체화면/지정/사용자크기) + 복사크기 =========
    def _make_capture_button(self, idx: int):
        """261108-24(디자인 SOT §2.10, 사용자 결정 '분할 단추'): [📷 전체 | ▾] 한 단추 — 카메라·글자를 누르면 그 창 캡처,
        ▾ 칸은 모드·화질·사용자 크기 메뉴(모드를 고르면 곧바로 캡처, 261017-1). 글자는 지금 모드.
        종전에는 카메라 단추(34px, 글자 없음)와 '전체 ▾' 드롭다운이 따로였다."""
        from PyQt6.QtWidgets import QToolButton
        b = QToolButton(self)
        b._pane_idx = idx                         # 261017-1: 모드를 고르면 이 창을 캡처한다
        from viewer.widgets.icons import split_button
        split_button(b)                           # ▾ 칸 메뉴 · Alt+↓/F4
        self._set_capture_icon(b)
        self._cap_btns.append(b)
        # 261201-1(디자인 SOT §2.9.2 '단추 툴팁의 키'): 키는 글이 아니라 키캡 — 단추는 이 창, 키(capture)는 활성 창을 찍는다
        b.setToolTip(tr("이 창 캡처 — 단축키는 활성 창") + "\n▾ " + tr("캡처 모드 · 화질 · 사용자 크기"))
        from viewer.widgets import key_hints as _kh
        _kh.bind(b, "capture")
        try:
            b.setFixedHeight(self._mv[idx].TOOLBAR_H)
        except Exception:
            pass
        b.clicked.connect(
            lambda _=False, i=idx: (self._set_active_pane(i),
                                    self._do_capture(self._mv[i])))
        self._rebuild_capture_menu(b)
        return b

    def _capture_mode_label(self) -> str:
        m = self._cap_mode
        if m == "region":
            return tr("영역 캡처")          # 261014-18(스크린샷 SOT §3.1, 사용자 결정) — 옛 '지정'
        if m == "scroll":
            return tr("스크롤 캡처")        # 261115-14(스크린샷 SOT §3.2)
        if m.startswith("user"):
            i = int(m[4:])
            from viewer.widgets.capture_settings import size_name
            return size_name(self._cap_sizes[i], i) if 0 <= i < len(self._cap_sizes) else tr("전체")
        return tr("전체")

    def _rebuild_capture_menu(self, dd):
        from PyQt6.QtWidgets import QMenu
        from PyQt6.QtGui import QActionGroup
        m = QMenu(dd)
        grp = QActionGroup(m); grp.setExclusive(True)

        def addmode(key, label):
            a = m.addAction(label); a.setCheckable(True)
            a.setChecked(self._cap_mode == key)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, k=key, i=getattr(dd, "_pane_idx", None): self._set_cap_mode(k, capture_pane=i))
        addmode("full", tr("전체"))
        addmode("region", tr("영역 캡처"))
        addmode("scroll", tr("스크롤 캡처"))       # 261115-14(스크린샷 SOT §3.2): 영역 캡처 바로 아래
        # 261211-87(스크린샷 SOT §3, 사용자 지시): 1번은 늘, 2~5 는 바꾼 것만·지금 고른 번호는 늘 — 이름은 화면 언어로
        from viewer.widgets.capture_settings import size_name, visible_indices
        for i in visible_indices(self._cap_sizes, self._cap_mode):
            addmode(f"user{i}", size_name(self._cap_sizes[i], i))
        m.addSeparator()
        cm = m.addMenu(tr("캡처 화질 설정"))           # 261205-3(디자인 SOT §2.25 R4): 표기 '캡처' 하나
        cg = QActionGroup(cm); cg.setExclusive(True)
        for key, label in (("visible", tr("보이는 화질")), ("original", tr("원본 화질"))):
            a = cm.addAction(label); a.setCheckable(True)
            a.setChecked(self._cap_copy == key)
            cg.addAction(a)
            a.triggered.connect(lambda _=False, k=key: self._set_cap_copy(k))
        m.addSeparator()
        a = m.addAction(tr("사용자 크기 설정"))
        a.triggered.connect(self._edit_capture_sizes)
        old = dd.menu()
        dd.setMenu(m)
        if old is not None:
            old.deleteLater()      # 261130-8(응답성 SOT §6): setMenu 는 옛 메뉴를 지우지 않는다 — 고를 때마다 단추 밑에 쌓였다(옛 메뉴의 항목에서 불리므로 늦춰 지운다)
        dd.setText(self._capture_mode_label())       # 261025-10(디자인 SOT §2.7): ▾ 는 Qt 메뉴 화살표 하나

    def _refresh_capture_labels(self):
        for dd in getattr(self, "_cap_btns", []):
            self._rebuild_capture_menu(dd)

    def _set_cap_mode(self, k, capture_pane=None):
        self._cap_mode = k
        self._refresh_capture_labels()
        try:
            self._save_settings_now()
        except Exception:
            pass
        # 261017-1(디자인 SOT §2.10, 사용자 지시): 모드를 고르면 곧바로 그 창을 캡처 — 캡쳐 단추를 누른 것과 같다(메뉴가 닫힌 뒤에)
        if capture_pane in (0, 1) and capture_pane < len(self._mv):
            QTimer.singleShot(0, lambda i=capture_pane: (self._set_active_pane(i), self._do_capture(self._mv[i])))

    def _set_cap_copy(self, k):
        self._cap_copy = k
        self._refresh_capture_labels()
        try:
            self._save_settings_now()
        except Exception:
            pass

    def _edit_capture_sizes(self):
        from viewer.widgets.capture_settings import CaptureSizesDialog
        d = CaptureSizesDialog(self._cap_sizes, self)
        if run_modal(d):
            self._cap_sizes = d.result_sizes()
            self._refresh_capture_labels()
            try:
                self._save_settings_now()
            except Exception:
                pass

    def _render_page_pixmap(self, view, page_index):
        """페이지를 픽스맵으로 렌더(원본=base_dpi, 보이는=150)."""
        try:
            import fitz
            from PyQt6.QtGui import QImage, QPixmap
            doc = view._doc.doc
            dpi = view._base_dpi if self._cap_copy == "original" else 150
            page = doc.load_page(int(page_index))
            z = dpi / 72.0
            pix = page.get_pixmap(matrix=fitz.Matrix(z, z))
            fmt = (QImage.Format.Format_RGBA8888 if pix.alpha
                   else QImage.Format.Format_RGB888)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt)
            return QPixmap.fromImage(img.copy())
        except Exception:
            return None

    def _capture_pages(self, view, rows):
        """선택 페이지들(전체화면)을 각각 캡쳐해 스크린샷 패널에 추가."""
        cur = view.current_file()
        if not cur:
            return
        stem = Path(cur).stem
        name = Path(cur).name
        n = 0
        last = None
        for pg in rows:
            pm = self._render_page_pixmap(view, pg)
            if pm is None or pm.isNull():
                continue
            saved = ss.save_screenshot(pm, source_name=name, suffix=f"_p{pg+1}")
            self.shot_strip.add_item(str(saved), kind="image", label=stem,
                                     src_pdf=cur, src_page=int(pg), prepend=False)
            last = pm
            n += 1
        if last is not None:
            # 261024-2(스크린샷 SOT §3): 이 길만 클립보드 복사가 빠져 있었다 — 여러 쪽이면 마지막 쪽
            self._copy_image_to_clipboard(last)
        if n:
            self.status.showMessage(tr('{n}개 페이지 캡처').format(n=n), 4000)
            self._after_capture()

    def _capture_region(self, view, fixed_size):
        """'영역 캡처'/'사용자 크기' 오버레이 실행(스크린샷 SOT §3.1). 영역 캡처는 지난 영역을 기억한다."""
        from viewer.widgets.region_capture import RegionCaptureOverlay
        mode = "fixed" if fixed_size else "region"
        ov = RegionCaptureOverlay(mode=mode, fixed_size=fixed_size,
                                  copy_mode=self._cap_copy, parent=self,
                                  last_region=getattr(self, "_cap_last_region", None))
        pm = ov.grab()
        if ov.region_out:
            self._cap_last_region = ov.region_out
        if pm is None or pm.isNull():
            return
        cur = view.current_file()
        name = Path(cur).name if cur else "region.png"
        saved = ss.save_screenshot(pm, source_name=name, suffix="_R")
        self._copy_image_to_clipboard(pm)
        self.shot_strip.add_item(str(saved), kind="image",
                                 label=Path(name).stem, prepend=False)
        self.status.showMessage(tr("영역 캡처 저장"), 4000)
        self._after_capture()

    # ── 스크롤 캡처 (261115-14, 스크린샷 SOT §3.2) ─────────────────
    SCROLL_START_MS = 150      # 누르기 덮개가 사라진 뒤 시작까지(가렸던 화면이 다시 그려지게)

    def _capture_scroll(self, view=None, grect=None, gpos=None):
        """PolyPDF 화면의 스크롤되는 곳을 누르면(261115-14 덧붙임 — 영역 고르기 없음, 우리 프로그램만) 그곳을
        앱 안 휠로 내리며 찍어 한 장으로 잇는다. 진행 중 한 번 더 누르거나 Esc 면 끝(그때까지 이은 것이 결과).
        gpos: 누른 전역 점(주면 덮개를 건너뛴다), grect: 대상(전역 논리 좌표, 주면 찾기도 건너뛴다 — 검사)."""
        if getattr(self, "_scroll_run", None) is not None or getattr(self, "_scroll_picker", None) is not None:
            return
        from PyQt6.QtGui import QGuiApplication
        from viewer import scroll_capture as sc
        if grect is None and gpos is None:
            picker = sc.ScrollPicker(self)
            self._scroll_picker = picker

            def picked(p):
                self._scroll_picker = None
                picker.deleteLater()
                QTimer.singleShot(self.SCROLL_START_MS, lambda: self._capture_scroll(view, gpos=p))

            def cancelled():
                self._scroll_picker = None
                picker.deleteLater()
            picker.picked.connect(picked)
            picker.cancelled.connect(cancelled)
            picker.start()
            return
        if grect is None:
            grect, why = sc.target_at(gpos)
            if grect is None:
                self.status.showMessage(
                    tr("스크롤 캡처는 PolyPinax 화면에서만 됩니다.") if why == "outside"
                    else tr("누른 곳은 스크롤되는 곳이 아닙니다 — 본문·목록처럼 스크롤되는 곳을 누르세요."), 6000)
                return
        center = grect.center()
        panel = sc.ScrollCapturePanel()
        tgt = sc.own_widget_at(center, exclude=(panel,))
        if tgt is None:                           # 검사·다시 하기로 준 grect 가 PolyPDF 밖
            panel.deleteLater()
            self.status.showMessage(tr("스크롤 캡처는 PolyPinax 화면에서만 됩니다."), 6000)
            return
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        win = tgt.window()
        dpr = float(win.devicePixelRatioF() or 1.0)

        def grab_fn():
            return sc.app_grab(win, grect)

        def wheel_fn(n):
            sc.app_wheel(sc.own_widget_at(center, exclude=(panel,)) or tgt, center, n)
        # 한 번 더 누르기·Esc 면 끝 — 앱 안 이벤트 거르개(누름은 위젯에 보내지 않는다)
        catcher = sc.ClickCatcher(self)
        src = sc.pdf_source_for(tgt, grect)          # 261115-17: PDF 본문이면 쪽을 렌더해 잇는다(보기 방식과 상관없이)
        if src is not None:
            run = sc.PageCaptureRun(src, parent=self)
            dpr = src.dpr
            if view is None:
                view = src.mv
        else:
            run = sc.ScrollCaptureRun(grab_fn, wheel_fn, dpr=dpr, parent=self)
        self._scroll_run, self._scroll_panel, self._scroll_dpr = run, panel, dpr
        self._scroll_catcher, self._scroll_rect = catcher, grect
        cur = view.current_file() if view is not None else None
        self._scroll_name = Path(cur).name if cur else tr("화면캡처.png")
        panel.stopRequested.connect(run.stop)
        catcher.clicked.connect(run.stop)
        run.progress.connect(panel.set_progress)
        run.finished.connect(self._scroll_finished)
        panel.place(grect, screen.geometry())
        panel.show()
        catcher.start()
        QTimer.singleShot(0, run.start)

    def _scroll_finished(self, reason):
        """진행이 끝났다(끝·멈춤·상한…) — 찍은 것을 배경에서 합성·저장한다."""
        from viewer import scroll_capture as sc
        from viewer.workers import run_in_thread
        run = self._scroll_run
        try:
            self._scroll_panel.close()
            self._scroll_panel.deleteLater()
        except Exception:
            pass
        self._scroll_panel = None
        catcher = getattr(self, "_scroll_catcher", None)
        self._scroll_catcher = None
        if catcher is not None:
            catcher.close()                       # 누른 단추를 뗄 때까지는 남는다
        if run is None:
            return
        self._scroll_reason = reason
        self._scroll_frames = run.frames
        segs = run.segments()
        bg = getattr(run, "background", None)     # 쪽 잇기(261115-17)는 본문 배경색으로 간격·둘레
        run.deleteLater()
        if not segs:
            self._scroll_run = None
            self.status.showMessage(tr("스크롤 캡처를 찍지 못했습니다."), 6000)
            return
        dpr = getattr(self, "_scroll_dpr", 1.0)
        scale = dpr if (self._cap_copy == "visible" and abs(dpr - 1.0) > 1e-3) else 1.0
        w = sc.ScrollComposeWorker(segs, scale, self._scroll_name, background=bg)
        w.done.connect(self._scroll_saved)        # 메인 창의 메서드 → 메인 스레드에서 받는다
        run_in_thread(w, self._thread_keep)

    def _scroll_saved(self, path, img):
        self._scroll_run = None
        if not path:
            self.status.showMessage(tr("스크롤 캡처를 저장하지 못했습니다."), 6000)
            return
        self._copy_image_to_clipboard(img)
        self.shot_strip.add_item(str(path), kind="image", label=Path(path).stem, prepend=False)
        n = getattr(self, "_scroll_frames", 1)
        reason = getattr(self, "_scroll_reason", "end")
        if reason == "noscroll":
            msg = tr("이 창은 자동 스크롤이 안 됩니다 — 한 화면만 저장했습니다.")
        elif reason == "stopped":
            msg = tr("스크롤 캡처를 멈췄습니다 — 여기까지 {n}장을 이어 저장했습니다.").format(n=n)
        elif reason == "nomatch":
            msg = tr("겹치는 부분을 찾지 못해 여기까지 {n}장을 이어 저장했습니다.").format(n=n)
        elif reason in ("full", "steps"):
            msg = tr("스크롤 캡처가 최대 길이에 닿아 멈췄습니다 — {n}장을 이어 저장했습니다.").format(n=n)
        else:
            msg = tr("스크롤 캡처 저장 — {n}장을 이었습니다.").format(n=n)
        self.status.showMessage(msg, 8000)
        self._after_capture()

    def _after_capture(self):
        """캡처 직후 결과를 보여 준다.

        260628-14(회귀 수정): 드로어 **자동표시**(1.5초 뒤 접힘)는 원래 **2단 보기** 때문에
        패널을 화면 밖으로 비켜 둔 경우를 위한 것이다(260606-13). 그런데 시작 기본 상태가
        '패널 숨김'(§3.1.1)이 되면서 **평상시에도 드로어 모드**가 되어, 캡처 결과가 잠깐
        나타났다 사라져 **'캡처가 안 된다'로 보였다**(사용자 보고).
        → 2단 때만 자동표시를 쓰고, 그 외에는 스크린샷 패널을 **정식으로 펼친다**
          (`act_toggle_shot` → `_sync_right_layout` 이 컬럼 모드로 되돌린다).
        """
        if getattr(self, "_panel_in_drawer", False) and getattr(self, "_split_on", False):
            self._drawer_auto_show()
        else:
            self._ensure_shots_visible()

    def _copy_image_to_clipboard(self, img, on_done=None, png=None):
        """261024-2(스크린샷 SOT §8.3): 캡처 그림을 클립보드에 — 다른 프로그램이 쥐고 있으면
        다시 시도하고, 끝내 못 넣으면 상태 표시줄에 알린다(종전에는 말없이 빠졌다).
        png: 투명 그림의 PNG 바이트(261112-15·-16 — 'PNG' 형식도 함께, §8.3)."""
        from viewer import clipboard_util

        def done(ok):
            if not ok:
                # 261107-1(§8.3): 쥔 프로그램을 알면 이름을 — 사용자가 그 프로그램을 닫거나 기다릴 수 있게
                who = clipboard_util.holder_name()
                if who:
                    msg = tr("클립보드에 복사하지 못했습니다 — {name} 프로그램이 클립보드를 쓰고 있습니다.").format(name=who)
                else:
                    msg = tr("클립보드에 복사하지 못했습니다 — 다른 프로그램이 클립보드를 쓰고 있습니다.")
                self.status.showMessage(msg, 6000)
            if on_done:
                on_done(ok)
        clipboard_util.set_image(img, done, png=png)

    CLIP_ITEM_GAP_MS = 350   # 컷 사이 간격 — 있어야 Win+V 기록에 따로 쌓인다

    def _on_clipboard_save(self):
        """260606-17: 클립보드 기록을 비우고 스크린샷들을 순서대로 클립보드(기록)에 복사.
        각 항목을 간격을 두고 복사 → Win+V 목록에 차례로 쌓임.

        261024-2(스크린샷 SOT §8.1): 기록 지우기는 배경(`ClipHistoryClearWorker`) — 메인에서
        1.5~2.2초 섰고, 지운 직후 첫 컷이 클립보드를 못 열어 빠졌다. 넣기는 §8.3 한 곳."""
        if getattr(self, "_clip_busy", False):
            return
        paths = []
        try:
            paths = [p for p in self.shot_strip.all_paths()
                     if p and Path(p).exists()
                     and str(p).lower().endswith((".png", ".jpg", ".jpeg"))]
        except Exception:
            paths = []
        if not paths:
            QMessageBox.information(self, tr("클립보드로 복사"), tr("복사할 캡처가 없습니다."))
            return
        from viewer import clipboard_util
        from viewer.workers import run_in_thread
        self._clip_busy = True
        self._clip_queue = list(paths)
        self._clip_total = len(paths)
        self._clip_failed = 0
        self._clip_holder = None
        self.status.showMessage(tr("클립보드로 복사 중..."), 3000)
        w = clipboard_util.ClipHistoryClearWorker()
        w.finished.connect(self._clip_copy_next)     # 메인 창의 메서드 → 메인 스레드에서 받는다
        run_in_thread(w, self._thread_keep)

    def _clip_copy_next(self):
        """'클립보드로 복사' 의 컷 하나 넣기 — 들어간(또는 포기한) 뒤 간격을 두고 다음 컷."""
        from PyQt6.QtGui import QImage
        from PyQt6.QtCore import QTimer
        from viewer import clipboard_util
        if not self._clip_queue:
            self._clip_busy = False
            done = self._clip_total - self._clip_failed
            if self._clip_failed:
                who = getattr(self, "_clip_holder", None)      # 261107-1(§8.3): 쥔 프로그램을 알면 이름을
                if who:
                    msg = tr('클립보드로 복사: {done}개 — {failed}개는 {name} 프로그램이 클립보드를 쓰고 있어 넣지 못했습니다.').format(
                        done=done, failed=self._clip_failed, name=who)
                else:
                    msg = tr('클립보드로 복사: {done}개 — {failed}개는 다른 프로그램이 클립보드를 쓰고 있어 넣지 못했습니다.').format(
                        done=done, failed=self._clip_failed)
                self.status.showMessage(msg, 9000)
            else:
                self.status.showMessage(
                    tr('클립보드로 복사 완료: {clip_total}개 — Win+V 로 붙여넣기').format(clip_total=done), 7000)
            return
        img = QImage(self._clip_queue.pop(0))

        def after(ok):
            if not ok:
                self._clip_failed += 1
                self._clip_holder = clipboard_util.holder_name() or getattr(self, "_clip_holder", None)
            QTimer.singleShot(self.CLIP_ITEM_GAP_MS, self._clip_copy_next)
        clipboard_util.set_image(img, after)

    from viewer.image_page import IMAGE_EXTS_T as CLIP_IMAGE_EXTS   # 261104-2(사진 보기 SOT §3.3): 확장자 표 하나

    def _on_clipboard_import(self):
        """261008-1(스크린샷 SOT §8.2, 사용자 요청): 클립보드의 그림을 스크린샷 목록에 카드로 넣는다.

        받는 것은 둘이다(사용자 결정) — ① 캡처 도구 등으로 복사한 **그림 데이터**,
        ② 탐색기에서 복사한 **그림 파일**(여러 개). 파일을 고르는 쪽이 먼저다: 탐색기 복사는
        그림 데이터로 아이콘을 함께 싣는 경우가 있어, 그림부터 보면 파일 대신 아이콘이 들어간다.
        카드는 캡처와 **같은 길**(`save_screenshot` → 임시 폴더 PNG)로 만든다 — 원본 파일을
        가리키게 두면 그 파일을 옮기거나 지울 때 카드가 깨진다.
        """
        from PyQt6.QtGui import QImage, QPixmap
        from viewer import screenshot as ss
        md = QApplication.clipboard().mimeData()
        items = []                                   # (QImage, 이름)
        try:
            if md is not None and md.hasUrls():
                for u in md.urls():
                    p = u.toLocalFile()
                    if p and p.lower().endswith(self.CLIP_IMAGE_EXTS) and Path(p).is_file():
                        img = QImage(p)
                        if not img.isNull():
                            items.append((img, Path(p).name))
            if not items and md is not None and md.hasImage():
                img = QApplication.clipboard().image()
                if img is not None and not img.isNull():
                    items.append((img, tr("클립보드.png")))
        except Exception:
            items = []
        if not items:
            QMessageBox.information(
                self, tr("클립보드 가져오기"),
                tr("클립보드에 가져올 그림이 없습니다.\n"
                "(캡처 도구로 복사한 그림이나 탐색기에서 복사한 그림 파일을 가져옵니다.)"))
            return
        n = 0
        for img, name in items:
            try:
                saved = ss.save_screenshot(QPixmap.fromImage(img), source_name=name)
                self.shot_strip.add_item(str(saved), kind="image",
                                         label=Path(saved).stem, prepend=False)
                n += 1
            except Exception:
                continue
        if n:
            self._ensure_shots_visible()
            self.status.showMessage(tr('클립보드에서 그림 {n}개를 가져왔습니다.').format(n=n), 4000)

    def _do_capture(self, view):
        """캡쳐 버튼: 썸네일 다중선택→전체화면 multi, 아니면 현재 모드."""
        # 260915-1: 행이 아니라 **쪽 번호** — 쪽을 옮긴 뒤에는 둘이 다르다
        sel_rows = self.page_thumbs.selected_pages()
        is_pdf = bool(view.current_file() and str(view.current_file()).lower().endswith(".pdf"))
        if len(sel_rows) >= 2 and is_pdf:
            self._capture_pages(view, sel_rows)       # 다중선택 = 전체화면(모드 무시)
            return
        m = self._cap_mode
        if m == "full":
            if self._cap_copy == "original" and is_pdf:
                self._capture_pages(view, [view.current_page()])
            else:
                self.action_screenshot(view=view)
        elif m == "region":
            self._capture_region(view, None)
        elif m == "scroll":
            self._capture_scroll(view)
        elif m.startswith("user"):
            i = int(m[4:])
            sz = self._cap_sizes[i] if 0 <= i < len(self._cap_sizes) else None
            self._capture_region(view, (sz["w"], sz["h"]) if sz else None)

    def _set_active_pane(self, idx: int):
        if idx not in (0, 1):
            idx = 0
        if not self._split_on:
            idx = 0
        self._active_pane = idx
        self._trail_refresh()                    # 261211-207: 뒤로·앞으로는 활성 창의 목록
        self._sync_fit_combo()                   # 261031-11: 창 아래 맞춤 콤보는 활성 창의 맞춤을 보인다
        self._notes_doc_changed()                # 261211-57(노트 SOT §5.1 '2단'): 노트창은 활성 창의 문서를 따른다
        dual = self._split_on
        for j, fr in enumerate(self._panes):
            if dual and j == idx:
                fr.setStyleSheet("QFrame#pane%d{border:2px solid #1565c0;}" % j)
            else:
                fr.setStyleSheet("QFrame#pane%d{border:0px;}" % j)
        # 썸네일·단어장 컨텍스트를 활성 창 기준으로 동기화
        try:
            mv = self._mv[idx]
            f = mv.current_file()
            if f and str(f).lower().endswith(".pdf"):
                cur = (str(self.page_thumbs._doc.path)
                       if getattr(self.page_thumbs, "_doc", None) else None)
                if cur != str(f):
                    self._thumbs_show(f)                   # 261211-214(책갈피창·저장 SOT §4.7.33): 앞 창의 저장 전 쪽 편집은 보관했다 되넣는다
                self.page_thumbs.select_page(mv.current_page())
                self._study_pdf = Path(f)
                if self.search_tabs.currentWidget() is self.study_panel:
                    self._refresh_study_panel(mv.current_page())
                self._sync_bookmark_to_active()
                self._refresh_page_hyperlinks(idx)   # 260609-3
                self._push_nav_filter()              # 260609-26
        except Exception:
            pass
        self._mix_sync_thumbs()                  # 261116-13(사진 보기 SOT §4.47): 섞은 2단 — 썸네일 칸은 활성 창 따라

    def _toggle_split(self, on: bool):
        on = bool(on)
        if not on and getattr(self, "_split_on", False):
            self._split_remember()                         # 261116-17(사진 보기 SOT §4.47): 되돌아오면 오른쪽 칸을 되살린다
        self._split_on = on
        self._panes[1].setVisible(on)
        if on:
            w = max(2, self.main_split.width())
            self.main_split.setSizes([w // 2, w // 2])     # 좌/우 동일 폭
            for mv in self._mv:                            # 두 창 '쪽 맞춤' 기본
                try:
                    mv.set_fit_mode(mv.FIT_PAGE)
                except Exception:
                    pass
        else:
            self._active_pane = 0
            try:
                self.bookmark_tree_right.leave_shot_list()   # 261115-27(§4.7.26): 1단 — 아래 목록은 원래 목록으로
            except AttributeError:
                pass
            self._mix_leave()                              # 261116-13(사진 보기 SOT §4.47): 섞은 2단을 놓는다
        self._sync_right_layout()                          # 260606-19: 드로어/컬럼 통합 동기화
        self._set_active_pane(self._active_pane if on else 0)
        self._sync_right_pane_bookmark()                   # 260618-19: 우측 다른폴더 파일 표시 갱신
        self._sync_split_menu_state()                      # 260618-25: 우클릭 1단/2단 라벨

    def _sync_split_menu_state(self):
        """260618-25: 책갈피 트리 우클릭 메뉴의 1단/2단 라벨용 상태 전달."""
        on = bool(getattr(self, "_split_on", False))
        for t in (getattr(self, "bookmark_tree", None),
                  getattr(self, "bookmark_tree_right", None)):
            try:
                if t is not None:
                    t.set_split_state(on)
            except Exception:
                pass

    def _view_as_split(self, restore: bool = True):
        """260618-26(우클릭 '2단창 보기'): 1단 → 2단. **2창(우측)에 기존 내용이 없을 때만**
        1창(좌측)에서 보던 화면(파일·페이지)과 책갈피를 2창에 복사한다. 우측에 이미 내용이
        있으면(이전 2단 작업분) 그대로 두고 2단으로만 전환한다.
        261116-17: 1단으로 가기 전 오른쪽 칸(종류·파일·쪽)을 기억했으면 먼저 그것을 되살린다(사진 보기 SOT §4.47)."""
        if getattr(self, "_split_on", False):
            return
        if restore and self._split_restore():
            self._set_active_pane(1)
            return
        left = self._mv[0]
        lf = left.current_file()
        lpg = left.current_page() if lf else 0
        self._toggle_split(True)
        try:
            self.act_split.setChecked(True)
        except Exception:
            pass
        right_empty = (self._mv[1].current_file() is None)
        if right_empty:
            # 2창 비어 있음 → 1창의 책갈피·화면을 우측에 복사
            if getattr(self, "_folder", None) and not self.bookmark_tree_right._dirty:    # 261211-225: 저장 안 한 고침이 남은 목록은 그대로
                self._set_pane_folder(1, self._folder)
            self._set_active_pane(1)
            if lf:
                self._load_main(HistoryItem(str(lf), lpg, "", "bookmark"))
        else:
            # 2창에 기존 내용 보존 → 우측 책갈피 갱신 후 우측 활성화
            self._set_active_pane(1)
            self._sync_right_pane_bookmark()
        self._sync_split_menu_state()

    def _view_as_single(self, *_a):
        """260618-26: 2단 → 1단(우측 숨김). 우측 내용을 좌측으로 가져온 뒤 단일 창.
        261016-2: 2창에서 본문 우클릭 '1단 보기' 가 이것을 쓴다(`_view_single_keep`)."""
        if not getattr(self, "_split_on", False):
            return
        if self._mix_on_now():               # 261116-13(사진 보기 SOT §4.47): 섞은 칸 — 그 모드로 바꿔 1단에
            self._mix_view_in_mode()
            return
        right = self._mv[1]
        rf = right.current_file()
        rpg = right.current_page() if rf else 0
        folder = getattr(self, "_folder_right", None)
        if rf and folder and not self._leave_edit_guard(folder):     # 261211-214(§4.7.33): 왼쪽 폴더가 바뀐다
            return
        self._toggle_split(False)
        try:
            self.act_split.setChecked(False)
        except Exception:
            pass
        if rf:
            if folder:
                self._set_pane_folder(0, folder)
            self._set_active_pane(0)
            self._load_main(HistoryItem(str(rf), rpg, "", "bookmark"))
        self._sync_split_menu_state()

    def _copy_pane_to(self, src: int, dst: int):
        """260618-27: 2단에서 src 창의 화면(파일·페이지)과 책갈피(폴더)를 dst 창과 그
        책갈피창(상=1창/하=2창)에 복사. **2단 유지**.
        1창→2창='2창으로 복사', 2창→1창='1창으로 복사'(요청)."""
        if not getattr(self, "_split_on", False):
            return
        if src not in (0, 1) or dst not in (0, 1) or src == dst:
            return
        smv = self._mv[src]
        f = smv.current_file()
        pg = smv.current_page() if f else 0
        folder = self._folder if src == 0 else self._folder_right
        if dst == 0 and folder and not self._leave_edit_guard(folder):     # 261211-214(§4.7.33): 왼쪽 폴더가 바뀐다
            return
        if dst == 1 and folder and not self._leave_right_guard():          # 261211-225: 오른쪽(아래) 목록이 바뀐다
            return
        if folder:
            self._set_pane_folder(dst, folder)   # dst 책갈피창(상/하단)=src 폴더
        self._set_active_pane(dst)
        if f:
            self._load_main(HistoryItem(str(f), pg, "", "bookmark"))
        self._sync_split_menu_state()

    def _on_split_view_requested(self, want_dual: bool, from_pane: int = 0):
        """260618-27: 1단 → 2단 진입(책갈피/뷰어 우클릭 '2단 보기')."""
        if want_dual:
            self._view_as_split()

    def _on_copy_pane_requested(self, src: int):
        """260618-27: 책갈피 우클릭 '○창으로 복사' — 상단(src=0)=1창→2창, 하단(src=1)=2창→1창."""
        self._copy_pane_to(src, 1 - src)

    def _open_doc_toc(self, file_path):
        """261024-4(마스터 §15): 본문 창(둘 중 하나)에 열린 파일이면 그 문서의 목차, 아니면 None(책갈피창이 파일을 연다).
        본문 문서는 이미 열려 암호도 풀려 있다 — 같은 파일을 메인에서 또 열면 큰 파일·백신에서 1초 넘게 섰다."""
        from viewer.pathutil import norm_key
        key = norm_key(file_path)
        for mv in getattr(self, "_mv", []) or []:
            cur = mv.current_file() if mv is not None else None
            if cur and mv._doc is not None and not mv._is_image and norm_key(cur) == key:
                return mv._doc.doc.get_toc() or []
        return None

    def _on_pane_page_changed(self, i: int, page: int):
        # 260618-29: 본문 읽는 중 그 창의 페이지가 (사용자에 의해) 바뀌면 그 페이지부터 다시 읽기.
        #   읽기 대상 창(_view) 기준으로 판단하므로 활성창 조기반환보다 먼저 처리.
        try:
            ra = self.read_aloud
            if ra.is_active() and getattr(ra, "_view", None) is self._mv[i]:
                ra.on_page_changed(page)
        except Exception:
            pass
        if i != self._active_pane:
            return
        self.page_thumbs.select_page(page)
        if self._lite_refresh() or self._quick_holds(i):   # 261114-5(응답성 SOT §4.7 ⑤): 표지 먼저 옮김도 멈춘 뒤
            # 261021-1(응답성 SOT §4.7 ③): 가벼운 넘김이면 텍스트 창·단어장은 넘김이 멈춘 뒤 한 번 —
            #   텍스트 창 추출(표 인식)은 배경 스레드여도 GIL 을 쥐어 다음 넘김을 끊는다.
            tp = getattr(self, "text_panel", None)
            if tp is not None and self.search_tabs.currentWidget() is tp:
                tp.set_busy(tr('p.{page} 읽는 중…').format(page=page + 1))
            self._lite_follow.start(self.LITE_FOLLOW_MS)
        else:
            # 261114-11(응답성 SOT §4.7 ③): 한 박자 뒤 — 쪽 그리기와 텍스트 창 글자층 판정이 한 이벤트에 이어 붙지 않게
            self._lite_follow.start(self.TEXT_FOLLOW_MS)
        self._mv[i].clear_word_highlights()
        self._sync_bookmark_to_active()
        self._refresh_page_hyperlinks(i)          # 260609-3: 페이지 링크 버튼 갱신

    # ===== 260618-22: 2단 = 상단(좌측)·하단(우측) 독립 책갈피 트리 =====
    def _set_pane_folder(self, idx: int, folder):
        """창(0=좌/1=우)의 폴더를 설정하고 해당 책갈피 트리를 로드.
        우측은 좌측과 같은 폴더면 하단을 숨겨(중복 제거) 상단을 공유."""
        folder = Path(folder) if folder else None
        if idx == 0:
            self._folder = folder
            if folder:
                self.bookmark_tree.load_folder(folder)
        else:
            self._folder_right = folder
            if folder:
                self.bookmark_tree_right.load_folder(folder)
        self._sync_right_pane_bookmark()
        self._update_title()

    def _sync_right_pane_bookmark(self):
        """하단(우측) 책갈피 표시/숨김.
        260618-25: 2단 보기에서는 좌/우 폴더가 같아도 **항상 하단 책갈피창을 표시**(요청).
        우측 폴더가 비어 있으면 좌측 폴더로 미러링해 하단이 비지 않게 한다.
        (종전 v2.30.0: '좌측과 다를 때만 표시' → 본 요청으로 대체.)"""
        rt = getattr(self, "bookmark_tree_right", None)
        if rt is None:
            return
        if not getattr(self, "_split_on", False):
            rt.hide()
            return
        lf = getattr(self, "_folder", None)
        rf = getattr(self, "_folder_right", None)
        # 우측 폴더가 없으면 좌측과 동일하게(미러) — 2단이면 하단을 반드시 채움
        if rf is None and lf is not None:
            self._folder_right = lf
            try:
                self.bookmark_tree_right.load_folder(lf)
            except Exception:
                pass
            rf = lf
        if rf is None:
            rt.hide()           # 양쪽 모두 폴더 없음(표시할 책갈피 없음)
            return
        rt.show()
        try:
            sizes = self._bk_split.sizes()
            if len(sizes) == 2 and sizes[1] < 60:
                tot = sum(sizes) or 500
                self._bk_split.setSizes([int(tot * 0.55), int(tot * 0.45)])
        except Exception:
            pass

    def _update_bk_count(self):
        """261025-4(디자인 SOT §2.8.6): 상태 표시줄 개수 칸 — 아래 책갈피창이 보이면 '위 … · 아래 …'."""
        lbl = getattr(self, "_bk_count", None)
        if lbl is None:
            return
        top = self.bookmark_tree.count_text()
        rt = self.bookmark_tree_right
        bottom = "" if rt.isHidden() else rt.count_text()
        if top and bottom:
            text = tr('위 {top} · 아래 {bottom}').format(top=top, bottom=bottom)
        else:
            text = top or bottom
        lbl.setText(text)

    def _on_bk_notice(self, tree, text: str, ms: int):
        """261025-4: 책갈피창 알림·진행 → 상태 표시줄 임시 메시지(진행 메시지와 같은 자리).
        ms 0 = 진행(지울 때까지). 빈 글 + 0 = 그 창의 진행 끝 — 상태 표시줄이 **아직 그 글일 때만** 지운다
        (그사이 다른 진행 메시지가 덮었으면 그대로 둔다)."""
        if ms == 0 and not text:
            last = self._bk_progress.pop(tree, None)
            if last and self.status.currentMessage() == last:
                self.status.clearMessage()
            return
        if ms == 0:
            self._bk_progress[tree] = text
            self.status.showMessage(text)
        else:
            self._bk_progress.pop(tree, None)
            self.status.showMessage(text, ms)

    TITLE_PATH_MAX = 80        # 261120-29(책갈피창·저장 SOT §4.9.4): '<기준> ▸ <하위>' 가 이보다 길면 기준 앞쪽을 '…\' 로

    def _view_base_of(self, idx: int):
        """261120-29(§4.9.4): 그 창 책갈피창의 **보기 기준 폴더** — 없으면 `_folder`/`_folder_right`."""
        bt = self.bookmark_tree if idx == 0 else getattr(self, "bookmark_tree_right", None)
        try:
            b = bt.view_base() if bt is not None else None
        except Exception:
            b = None
        return b or getattr(self, "_folder" if idx == 0 else "_folder_right", None)

    @classmethod
    def _title_base_sub(cls, base, rel: str) -> str:
        """`<기준> ▸ <하위>` — 길면 기준의 마지막 두 칸만 남기고 앞을 `…\\`(사용자 결정, §4.9.4)."""
        s = f"{base} ▸ {rel}"
        if len(s) > cls.TITLE_PATH_MAX:
            tail = [x for x in Path(str(base)).parts if x not in ("\\", "/")][-2:]
            s = f"…{os.sep}{os.sep.join(tail)} ▸ {rel}"
        return s

    def _update_title(self):
        """제목 — 2단이면 '좌측폴더 | 우측폴더'(우측 없으면 좌측만) + 현재 본문 파일명.
        261120-29(§4.9.4): 폴더 자리는 책갈피창의 **보기 기준 폴더**, 본문 파일이 그 하위 폴더면 `<기준> ▸ <하위 경로>`."""
        try:
            lf = self._view_base_of(0)
            split = bool(getattr(self, "_split_on", False))
            rf = self._view_base_of(1) if split else None
            left = str(lf) if lf else ""
            if rf and (not lf or str(Path(rf)) != str(Path(lf))):
                base = f"{left}  |  {rf}"
            else:
                base = left
            parts = [p for p in (base,) if p]
            # 260825: 현재 본문 파일명도 표시(다른 파일 선택 시 제목 갱신)
            try:
                cur = self.main_view.current_file() if self.main_view else None
                if cur and (str(cur).lower().endswith(".pdf") or getattr(self, "_photo_mode", False)):
                    # 261117-52(책갈피창·저장 SOT §4.8.3): 그 폴더 밖이면 전체 경로 — 종전에는 이름만이라
                    #   Downloads 에 저장한 병합 파일이 'Documents… — 이름' 으로 보였다
                    # 261120-29(§4.9.4): 하위 폴더면 그 경로도 — 종전에는 '<기준> — 이름' 이라 어느 폴더인지 안 보였다
                    from viewer.pathutil import path_in      # 문자열만 견준다(resolve 는 파일 핸들을 연다 — rel_key)
                    folders = [f for f in (lf, rf) if f]
                    hit = next((f for f in sorted(folders, key=lambda x: -len(str(x))) if path_in(cur, f)), None)
                    if hit is None:
                        parts.append(str(Path(cur)))
                    else:
                        rel = os.path.relpath(os.path.dirname(os.path.abspath(str(cur))), os.path.abspath(str(hit)))
                        if rel not in (".", ""):
                            if len(folders) == 1 or base == left:
                                parts = [self._title_base_sub(hit, rel)]
                            else:
                                parts.append(f"▸ {rel}")
                        parts.append(Path(cur).name)
            except Exception:
                pass
            title = "  —  ".join(parts)
            self.setWindowTitle(f"{APP_NAME}  v{__version__}" + (f"  —  {title}" if title else ""))
        except Exception:
            pass

    def _update_right_panel_visibility(self):
        """호환 별칭 → 통합 레이아웃 동기화."""
        self._sync_right_layout()

    def _sync_right_layout(self):
        """260606-19: 우측 패널 배치 통합.
        - 2분할 ON 또는 (검색·스크린샷 모두 숨김) → 슬라이드 드로어(둘 다 보이게, 핸들로 접근).
        - 그 외 → splitter 4단 컬럼. 스크린샷만 보이면 그리드로 확장."""
        try:
            sv = self.act_toggle_search.isChecked()
            shv = self.act_toggle_shot.isChecked()
            use_drawer = self._split_on or (not sv and not shv)
            if use_drawer:
                self.search_tabs.setVisible(True)
                self.shot_strip.setVisible(True)
                self.shot_strip.set_expand(False)
                if not self._panel_in_drawer:
                    self._drawer_lay.addWidget(self.right_panel)
                    self.right_panel.setVisible(True)
                    self._panel_in_drawer = True
                    self._drawer_open = False
                    self._drawer.hide()
                    self._drawer_gap.show()        # 261107-15: 띠 자리만큼 본문을 좁힌다(§2.4.1)
                    self._drawer_btn.show()
                    self._position_drawer()
            else:
                if self._panel_in_drawer:
                    self._drawer.hide()
                    self._drawer_btn.hide()
                    self._drawer_gap.hide()
                    self._drawer_open = False
                    self._drawer_closer.disarm()       # 261112-21
                    self.splitter.insertWidget(3, self.right_panel)
                    self.right_panel.setVisible(True)
                    self._panel_in_drawer = False
                self.search_tabs.setVisible(sv)
                self.shot_strip.setVisible(shv)
                only_shot = shv and not sv
                self.shot_strip.set_expand(only_shot)
                self.right_splitter.setStretchFactor(1, 1 if only_shot else 0)
        except Exception:
            pass
        self._sync_toolbar_search_visibility()

    def _sync_toolbar_search_visibility(self):
        """260628(UI): **검색창(검색 탭)이 보이면 상단 검색박스를 숨긴다** — 같은 기능이
        두 곳에 노출돼 혼동을 준다. 검색창이 숨겨졌을 때만 상단 입력칸을 제공한다.

        드로어 상태(2분할 등)에서는 검색 탭이 '보이는' 위젯이어도 드로어가 접혀 있어
        실제로는 안 보이므로, **드로어에 들어가 있으면 상단 검색박스를 유지**한다."""
        try:
            in_drawer = bool(getattr(self, "_panel_in_drawer", False))
            panel_shows_search = (not in_drawer) and self.act_toggle_search.isChecked()
            show_tb = not panel_shows_search
            if hasattr(self, "toolbar_search"):           # 261024-1: 탭 줄 오른쪽 칸은 남는다(탭이 흔들리지 않게)
                self.toolbar_search.setVisible(show_tb)
        except Exception:
            pass

    def _sync_bookmark_to_active(self):
        """260606-9/260618-23: 활성 창의 책갈피 트리(좌=상단/우=하단)를 그 창 파일·페이지에 맞춰 선택."""
        try:
            idx = self._active_pane
            if self.__dict__.get("_cold_pending", {}).get(idx) is not None:
                return      # 261115-10(책갈피창·저장 SOT §4.7.3): 이 창에 새 열기를 데우는 중 — 앞 파일 쪽 알림으로 고른 줄을 되돌리지 않는다(열리면 맞춘다)
            mv = self._mv[idx]
            f = mv.current_file()
            if f and str(f).lower().endswith(".pdf"):
                tree = self.bookmark_tree if idx == 0 else self.bookmark_tree_right
                tree.select_for_page(f, mv.current_page())
        except Exception:
            pass

    def _on_pane_path_drop(self, idx: int, path: str):
        """260618-23: 뷰어 창에 PDF/폴더 드롭 → 그 창(idx)에 열기.
        폴더면 정렬순 첫 파일의 첫 페이지, 파일이면 그 파일 첫 페이지."""
        from pathlib import Path as _P
        p = _P(path)
        self._set_active_pane(idx if getattr(self, "_split_on", False) else 0)
        tgt = self._active_pane
        if p.is_dir():
            if self.open_folder(p, pane=tgt) is False:
                return
            tree = self.bookmark_tree if tgt == 0 else self.bookmark_tree_right
            files = []
            try:
                files = tree.ordered_pdf_files() or tree.all_file_paths() or []
            except Exception:
                files = []
            if files:
                if tgt == 0:
                    self._on_bookmark_activated(str(files[0]), 0)
                else:
                    self._on_bookmark_activated_right(str(files[0]), 0)
        elif p.suffix.lower() == ".pdf":
            self.open_pdf(p)

    def _wire_pane_signals(self, mv, idx: int):
        mv.activated.connect(lambda i=idx: self._set_active_pane(i))
        mv.view.pathDropped.connect(lambda pth, i=idx: self._on_pane_path_drop(i, pth))  # 260618-23
        mv.view.pathsDropped.connect(lambda ps, i=idx: self._on_paths_dropped(i, ps))    # 260915-5
        mv.contextMenuRequested.connect(
            lambda pos, i=idx: (self._set_active_pane(i),
                                self._on_viewer_context_menu(pos)))
        mv.pageChanged.connect(lambda pg, i=idx: self._on_pane_page_changed(i, pg))
        mv.textCopied.connect(                                       # 260616-21 / 260618-1
            lambda n: self.status.showMessage(
                tr("이 문서는 복사 권한이 없습니다.") if n < 0
                else (tr('텍스트 복사됨 ({n}자)').format(n=n) if n else tr("복사할 텍스트가 없습니다.")), 3000))
        mv.wordHovered.connect(
            lambda lemma, i=idx: (i == self._active_pane)
            and self._on_main_word_hovered(lemma))
        mv.wordClicked.connect(                                      # 261107-39(단어장 SOT §11.5)
            lambda lemma, i=idx: (i == self._active_pane)
            and self._on_main_word_clicked(lemma))
        mv.documentClosed.connect(                                   # 261203-7(텍스트 창 SOT §2.3): 활성 창이 비면 오른쪽 창도
            lambda i=idx: (i == self._active_pane) and self._clear_doc_panes())
        mv.pageClicked.connect(                                      # 261203-3(텍스트 창 SOT §11.6): 누른 줄 = 현재 위치
            lambda x, y, i=idx: (i == self._active_pane) and self._on_main_click_text_line(x, y))
        mv.pageClicked.connect(
            lambda x, y, i=idx: (self.read_aloud.is_active()
                                 and getattr(self.read_aloud, "_view", None) is self._mv[i]
                                 and self.read_aloud.jump_to_point(x, y)))
        mv.matchPositionChanged.connect(
            lambda c, t, i=idx: (i == self._active_pane)
            and self.search_bar.set_match_position(c, t))
        mv.imageStepRequested.connect(
            lambda step, i=idx: (i == self._active_pane) and self._on_image_step(step))
        mv.imageGotoRequested.connect(
            lambda p, i=idx: (i == self._active_pane) and self._on_image_goto(p))
        mv.photoGotoRequested.connect(                    # 261104-2(사진 보기 SOT 4.12): 쪽 칸에 사진 순번
            lambda p, i=idx: (i == self._active_pane) and self._photo_goto(p))
        mv.fileBoundaryRequested.connect(
            lambda d, i=idx: self._on_file_boundary(d, i))
        mv.cropRequested.connect(lambda i=idx: self._open_crop_dialog(view=self._mv[i]))   # 261010-7(§4.7.15)
        mv.rotateRequested.connect(lambda d, i=idx: self._rotate_button(i, d))       # 261210-2(책갈피창·저장 SOT §4.7.31)
        mv.signRequested.connect(lambda i=idx: (self._set_active_pane(i), self.action_sign_pdf()))      # 보안 SOT §3
        mv.tuneRequested.connect(lambda i=idx: self._photo_tune(self._mv[i]))     # 261207-31(사진 보기 SOT §4.46): 꾸미기 줄 다듬기
        mv.formTextRequested.connect(self._on_form_text)                          # 261211-211(편집 꾸밈 SOT §4.6.16)
        mv.formNotice.connect(lambda s: self.status.showMessage(s, 6000))
        mv.formCheckRequested.connect(lambda key, on, i=idx: self._on_form_check(self._mv[i], key, on))   # 261128-13(편집 꾸밈 SOT §4.6.14)
        mv.pageDeleteRequested.connect(lambda i=idx: (self._set_active_pane(i), self._delete_current_page()))   # 261017-1(입력 SOT §3)
        mv.signRegionSelected.connect(lambda r, i=idx: self._on_sign_region(r, view=self._mv[i]))  # 보안 SOT §3.3
        mv.signPanelRequested.connect(lambda i=idx: self._on_sign_panel(view=self._mv[i]))         # 보안 SOT §5
        mv.signEditRequested.connect(lambda i=idx: (self._set_active_pane(i), self.action_sign_edit()))   # 보안 SOT §3.10
        self._sign_drafts_attach(mv, idx)                                                         # 보안 SOT §3.10 서명 자리
        self._wire_stamp(mv)                                                                      # 261101-3(§4.6.11) 이미지 넣기
        mv.drawSettingsRequested.connect(lambda tab: self._open_line_text_settings(tab=tab))     # 261116-8(§4.6.10) ▾ 끝 '입력 설정'
        mv.hyperlinkActivated.connect(
            lambda link, i=idx: (i == self._active_pane) and self._launch_hyperlink(link))
        mv.drawModeChanged.connect(self._on_main_draw_mode_changed)   # 260611-4: 공유 동기
        # 260913-1(입력 SOT §2.8): 본문이 텍스트 창과 **같은 줄·낱말**을 쓰게 한다.
        #   뷰어는 study.db 를 모르므로 앱이 넣어 준다.
        mv.set_ocr_words_provider(self._view_ocr_words)

    def _build_search_area(self) -> QWidget:
        wrap = QWidget()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(2, 2, 2, 2)
        v.setSpacing(4)
        self.search_bar = SearchBar()
        v.addWidget(self.search_bar)
        self.search_results = SearchResults()
        v.addWidget(self.search_results, 1)
        return wrap

    def _on_form_text(self, path: str, name: str, value, before) -> None:
        """261211-211(편집 꾸밈 SOT §4.6.16): 서식 글자·고르기 칸에 쓴 값 — 체크박스와 같은 보류(`form_fill`)에 넣고 그 파일을 보이는
        창마다 덧입혀 다시 그린다. 막힌 칸·서명된 PDF 는 입력칸이 뜨기 전에 걸렀다(`FormEditor.blocked`)."""
        from viewer import form_fill, form_text
        key = (name, form_text.TEXT)
        form_fill.set_pending(path, key, value, original=before)
        for mv in self._mv:
            doc = getattr(mv, "_doc", None)
            if doc is None or self._norm_path(str(getattr(doc, "path", ""))) != self._norm_path(path):
                continue
            form_fill.apply_fields(doc.doc, {key: value})     # 앞 값으로 돌아가 보류가 없어졌어도 화면에
            doc.apply_form_pending()
            try:
                mv._render_current()
            except Exception:
                pass
        self.status.showMessage(tr("양식 칸을 채웠습니다 — [저장] 때 PDF 에 들어갑니다."), 5000)

    def _flush_inputs(self) -> None:
        """261211-211: 본문 위에서 쓰는 중인 양식 칸·글상자를 확정한다 — [저장]·편집 모드 끄기·종료 앞(단축키는 포커스를 옮기지 않는다)."""
        for mv in self._mv:
            try:
                mv._commit_text_editor()
            except Exception:
                pass

    def _on_form_check(self, mv, key, on: bool) -> None:
        """261128-13(편집 꾸밈 SOT §4.6.14, 사용자 결정 '그 필드를 켜기'): 체크 도구로 누른 서식 체크박스·라디오 단추 —
        보류에 넣고(`form_fill`) 연 문서에 덧입혀 다시 그린다. 파일은 편집 모드 [저장] 때(문서 정보 고침과 같은 길).
        서명된 PDF 는 바꾸지 않는다 — 서식 값을 바꾸면 서명이 깨진다(보안 SOT §4)."""
        from viewer import form_fill
        doc = getattr(mv, "_doc", None)
        path = getattr(doc, "path", None)
        if doc is None or path is None:
            return
        try:
            from viewer import sign_core
            if sign_core.doc_is_signed(doc.doc):
                self.status.showMessage(tr("서명된 PDF 라 서식 체크박스를 바꾸지 않습니다 — 서명이 깨집니다."), 6000)
                return
        except Exception:
            pass
        form_fill.set_pending(str(path), key, bool(on))
        form_fill.apply_fields(doc.doc, {tuple(key): bool(on)})
        doc.apply_form_pending()
        try:
            mv._render_current()
        except Exception:
            pass
        self.status.showMessage((tr("서식 체크박스를 켰습니다 — [저장] 때 PDF 에 들어갑니다.") if on
                                 else tr("서식 체크박스를 껐습니다 — [저장] 때 PDF 에 들어갑니다.")), 5000)

    def _build_right_panel(self) -> QWidget:
        """v1.6.2: 우측 패널 = 검색 영역(상) + 스크린샷 스트립(하) 세로 분할."""
        # M7: 스크린샷 패널 헤더에 저장 버튼 (화면캡쳐 버튼은 260606-8: 각 메인뷰 툴바로)
        # 261128-10(디자인 SOT §4.8, 사용자 결정 '안 A 형식 색 배지'·'1~3단계 모두'): 머리 단추 그림 — PDF 저장 = PDF 형식 배지,
        #   복사·가져오기·다듬기 = 라인 그림(종전 이모지 💾·📥·🖌·제목 🖼, 클립보드 PNG). 칠하기는 _paint_shot_icons(테마가 바뀌면 다시)
        self.btn_save_pdf = QPushButton(tr("PDF 저장"))
        self._refresh_shot_pdf_tip()              # 261115-21: 지금 걸린 키(단축키 설정을 따른다)
        self.btn_save_pdf.clicked.connect(self.action_save_screenshot_pdf)
        # 260606-17: 클립보드로 복사(전체 스크린샷을 순서대로 클립보드 히스토리에)
        #   261008-1(스크린샷 SOT §8, 사용자 요청): '클립보드 저장' → '클립보드로 복사' — 파일로
        #   남는 것이 아니라 복사라서. 반대 방향 '클립보드 가져오기' 를 그 앞에 둔다.
        # 261205-3(디자인 SOT §2.25 R4): 머리 단추 글은 짧게(앞 공백도 뺌) — 긴 이름은 툴팁 첫머리로
        self.btn_clip = QPushButton(tr("복사"))
        self.btn_clip.setToolTip(tr("클립보드로 복사") + " — " + tr("복사한 뒤 'Win+v'로 여러 목록을 붙여넣으세요"))
        self.btn_clip.clicked.connect(self._on_clipboard_save)
        from viewer.widgets import key_hints as _kh
        _kh.bind(self.btn_clip, "clipboard_save")      # 261201-1: 툴팁 끝 키캡(디자인 SOT §2.9.2)
        self.btn_clip_in = QPushButton(tr("가져오기"))      # 261205-3(§2.25 R4): 종전 '클립보드 가져오기'
        self.btn_clip_in.setToolTip(tr("클립보드 가져오기") + " — "
                                    + tr("클립보드의 그림(캡처·탐색기에서 복사한 그림 파일)을 캡처 목록에 넣습니다"))
        self.btn_clip_in.clicked.connect(self._on_clipboard_import)
        # 261112-16(스크린샷 SOT §4.1, 사용자 결정 '컷 우클릭 + 머리 단추 하나'): 고른 컷(없으면 지금 컷)을 다듬기 창으로
        self.btn_shot_tune = QPushButton(tr("다듬기"))
        self.btn_shot_tune.setToolTip(tr("고른 캡처의 바탕 지우기(투명)·흑백·색 바꾸기 등 — 새 사진 파일·클립보드로"))
        self.btn_shot_tune.clicked.connect(lambda: self._shot_tune(self._shot_targets()))

        self.shot_strip = MiniStrip(
            tr("캡처창"), max_items=int(self._prefs.get("screenshot_max", 30)),
            draggable=True,
            extra_widgets=[self.btn_clip_in, self.btn_clip, self.btn_shot_tune, self.btn_save_pdf],
        )
        from viewer.widgets.icons import bind_theme_refresh
        bind_theme_refresh(self.shot_strip, self._paint_shot_icons)
        self.shot_strip.menu_hook = self._shot_menu_extras

        self.search_area = self._build_search_area()

        # 단어장 패널을 검색결과와 '탭'으로 합류 (단어학습 SOT §5: 가로 4단 유지 — splitter 자식 수 불변)
        self.study_panel = StudyPanel()
        self.search_tabs = QTabWidget()
        self.search_tabs.setDocumentMode(True)     # 260606-7: 탭 프레임/여백 축소
        # 260908-2(사용자 지시, 텍스트 창 SOT §2): 순서는 **텍스트 → 단어장 → 검색**
        from viewer.widgets.text_panel import TextPanel
        self.text_panel = TextPanel()
        self.search_tabs.addTab(self.text_panel, tr("텍스트"))
        self.search_tabs.addTab(self.study_panel, tr("단어장"))
        self.search_tabs.addTab(self.search_area, tr("검색"))
        self._memo_init()                          # 261211-210(텍스트 창 SOT §12): 맨 오른쪽 '메모' — 보일 때만 읽는다
        self.search_tabs.addTab(self.memo_panel, trp("pdf_memo", "메모"))
        # 261128-10(디자인 SOT §4.8 ①): 탭 그림은 라인 파일·책·돋보기(종전 이모지 📄·📖·🔎) — 테마가 바뀌면 다시
        from viewer.widgets.icons import bind_theme_refresh, themed_icon
        bind_theme_refresh(self.search_tabs, lambda: [self.search_tabs.setTabIcon(self.search_tabs.indexOf(w), themed_icon(n, dpr=2.0))
                                                      for w, n in ((self.text_panel, "file"), (self.study_panel, "vocab"),
                                                                   (self.search_area, "search"), (self.memo_panel, "memo"))])   # 261204-51: 단어장 = 사전 · 261211-57: 자리 번호 대신 위젯으로(노트 탭이 0번에 들어온다)

        self.right_splitter = QSplitter(Qt.Orientation.Vertical)
        self.right_splitter.setHandleWidth(8)      # 261128-35(디자인 SOT §2.4): 2 → 8 — 점 3개가 스크린샷 단추 줄에 붙지 않게(260606-7 의 2)
        self.right_splitter.addWidget(self.search_tabs)
        self.right_splitter.addWidget(self.shot_strip)
        self.right_splitter.setSizes([700, 200])   # 260606-6: 스크린샷은 콘텐츠 높이에 맞춤
        self.right_splitter.setCollapsible(0, True)
        self.right_splitter.setCollapsible(1, True)
        # 검색 영역이 늘어나도록 (스크린샷은 자체 높이 유지)
        self.right_splitter.setStretchFactor(0, 1)
        self.right_splitter.setStretchFactor(1, 0)
        return self.right_splitter

    def _paint_shot_icons(self) -> None:
        """261128-10(디자인 SOT §4.8): 스크린샷 칸 머리 단추·제목 그림 — 만들 때와 테마가 바뀔 때."""
        from viewer.widgets.icons import themed_icon, file_kind_icon, BTN_ICON_PX
        from PyQt6.QtCore import QSize as _QS
        for b, ico in ((self.btn_save_pdf, file_kind_icon("PDF", size=BTN_ICON_PX)),
                       (self.btn_clip, themed_icon("copy", size=BTN_ICON_PX, dpr=2.0)),
                       (self.btn_clip_in, themed_icon("clip_in", size=BTN_ICON_PX, dpr=2.0)),
                       (self.btn_shot_tune, themed_icon("brush", size=BTN_ICON_PX, dpr=2.0))):
            b.setIconSize(_QS(BTN_ICON_PX, BTN_ICON_PX))
            b.setIcon(ico)
        self.shot_strip.set_title_icon(themed_icon("image", size=BTN_ICON_PX, dpr=2.0))

    def _build_toolbar(self):
        """261024-1(사용자 지시, 디자인 SOT §2.9): 창 맨 위 = 메뉴 **탭**(`Ribbon`) — 탭 줄(오른쪽 끝 검색창) + 한 줄 세부 줄.
        탭과 세부 줄의 항목은 `_build_menus` 가 메뉴를 만든 뒤 붙인다. 종전 패널 툴바(260606-25)는 `모음` 탭이 됐다.
        내부 상태 토글(act_toggle_search/shot)은 유지하되 화면엔 노출하지 않음."""
        from PyQt6.QtWidgets import QLineEdit
        from viewer.widgets.ribbon import Ribbon
        self._ribbon = Ribbon(self)
        self.setMenuWidget(self._ribbon)

        # 내부 가시성 상태(설정 메뉴·_sync_right_layout 가 사용; 툴바엔 미노출)
        self.act_toggle_search = QAction(tr("검색·단어"), self)      # 261128-10: 글자 앞 이모지 뺌(디자인 SOT §4.8)
        self.act_toggle_search.setCheckable(True)
        self.act_toggle_search.setChecked(True)
        self.act_toggle_search.toggled.connect(
            lambda _=False: self._sync_right_layout())
        self.act_toggle_shot = QAction(tr("캡처창"), self)
        self.act_toggle_shot.setCheckable(True)
        self.act_toggle_shot.setChecked(True)
        self.act_toggle_shot.toggled.connect(
            lambda _=False: self._sync_right_layout())

        # 260616-3 → 261024-1(디자인 SOT §2.9): 탭 줄 오른쪽 끝에 검색 입력창(돋보기 + '검색').
        #   Enter 시 검색 실행 + 검색창(검색 탭)이 숨겨져 있으면 보이게 함.
        #   260628(UI): 검색 탭이 보이면 이 검색박스를 숨긴다(같은 기능 중복 노출 방지, `_sync_toolbar_search_visibility`).
        self.toolbar_search = QLineEdit()
        self.toolbar_search.setPlaceholderText(tr("검색"))
        self.toolbar_search.setClearButtonEnabled(True)
        self.toolbar_search.setObjectName("toolbarSearch")
        from viewer.widgets.icons import themed_icon as _themed_icon
        self._search_lead_action = self.toolbar_search.addAction(
            _themed_icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.toolbar_search.returnPressed.connect(self._on_toolbar_search)
        self._ribbon.set_search(self.toolbar_search)
        # 261117-31(검색창 SOT §6·§10): 누르기·↓ 로 최근 검색어를 칸 아래 펼친다 — 목록은 `recent_searches` 하나(메뉴와 같은 것)
        from viewer.widgets.recent_popup import RecentSearchPopup
        self._recent_popup = RecentSearchPopup(self.toolbar_search, self._open_recent_search)
        self._recent_popup.set_items(getattr(self, "_recent_searches", None) or [])
        # 261117-39·-42·-60(검색창 SOT §6.1): 찾은 글은 떠나면 흐리게 — 다시 누르면 커서 맨 앞·첫 입력에 옛 글 지움, → 로 되살리기
        from viewer.widgets.search_ghost import SearchGhost      # 최근 목록 팝업도 키를 받으므로 extra 로
        self._search_ghost = SearchGhost(self.toolbar_search, extra=(self._recent_popup.completer.popup(),))
        from viewer.widgets import search_help                   # 261128-34(검색창 SOT §4.3): 검색칸에서 F1 → 검색 도움말 창
        search_help.bind_f1(self.toolbar_search)

    def _style_panel_toolbar(self, dark: bool):
        """260606-26: 세부 줄(종전 패널) 버튼 테두리/배경을 테마별로. 라이트=짙은 회색,
        다크=배경보다 옅은 회색. 너무 튀지 않게 은은한 대비. 261024-1: 탭 줄·세부 줄 전부(`Ribbon.apply_style`)."""
        # 261025-5(디자인 SOT §2.9.3, 사용자 결정): 색은 `ribbon` 의 표 하나 — 일반 단추 옅게·드롭다운 진하게·리본 줄 회색
        try:                                      # 261021-2(디자인 SOT §2.9.3): 그룹 바탕 색도 함께
            self._ribbon.apply_style(dark)
            self._set_fav_icons()                # 261031-12: 즐겨찾기 탭 색 아이콘도 테마 색으로
        except Exception:
            pass
        # 260616-3: 오른쪽 끝 검색창 테마 스타일(둥근 모서리)
        try:
            ts = getattr(self, "toolbar_search", None)
            if ts is not None:
                if dark:
                    ts.setStyleSheet(
                        "QLineEdit#toolbarSearch{background:#3a3a3d;color:#e8e8e8;"
                        "border:1px solid #5a5a5a;border-radius:13px;padding:3px 10px;"
                        "placeholder-text-color:#8a8a8a;}"          # 261117-39: 흐린 자리표시(디자인 SOT §2.3)
                        "QLineEdit#toolbarSearch:focus{border-color:#7a7a7a;}")
                else:
                    ts.setStyleSheet(
                        "QLineEdit#toolbarSearch{background:#ffffff;color:#222;"
                        "border:1px solid #b8b8b8;border-radius:13px;padding:3px 10px;"
                        "placeholder-text-color:#9a9a9a;}"
                        "QLineEdit#toolbarSearch:focus{border-color:#909090;}")
                from viewer.widgets.icons import themed_icon as _themed_icon
                self._search_lead_action.setIcon(_themed_icon("search", dark=dark))
        except Exception:
            pass

    def _collection_ids(self) -> list:
        """`모음` 탭 내용(디자인 SOT §2.9·§2.9.4) — 설정 `ribbon_collection`, 없거나 비면 기본값."""
        from viewer.widgets.ribbon import DEFAULT_COLLECTION
        ids = (getattr(self, "_prefs", {}) or {}).get("ribbon_collection")
        if not isinstance(ids, list) or not ids:
            ids = list(DEFAULT_COLLECTION)
        return [str(x) for x in ids]

    def _apply_collection(self) -> None:
        from viewer.widgets.ribbon import SEP
        cmds = dict(getattr(self, "_cmds", {}) or {})
        cmds.update(getattr(self, "_marks", {}) or {})   # 261031-17: 그룹 표시(mark.*)도 항목
        items = [None if cid == SEP else cmds[cid] for cid in self._collection_ids()
                 if cid == SEP or cid in cmds]           # 모르는 id(옛 이름)는 건너뛴다
        # 261204-46(디자인 SOT §2.9.4, 사용자 결정 '기본 켬'): 모음 메뉴 관리 '그림만 보기' — 채우기 전에 줄에 단다
        from viewer.widgets.ribbon import COLLECTION
        row = self._ribbon.row(COLLECTION)
        if row is not None:
            row.icon_only_all = bool((getattr(self, "_prefs", {}) or {}).get("ribbon_collection_icon_only", True))
        self._ribbon.set_collection(items)

    def _ribbon_context_menu(self):
        """261025-5(디자인 SOT §2.9.6, 사용자 지시): 탭 줄·리본 바탕 우클릭 — '리본 메뉴 보이기'(체크)·'모음 메뉴 관리...'."""
        m = QMenu(self)
        a_show = m.addAction(tr("리본 메뉴 보이기"))
        a_show.setCheckable(True)
        a_show.setChecked(bool((self._prefs or {}).get("show_panel_toolbar", True)))
        a_show.toggled.connect(self._set_ribbon_visible)
        m.addSeparator()
        a_col = m.addAction(tr("모음 메뉴 관리"))
        a_col.triggered.connect(self._manage_collection)
        return m

    def _set_ribbon_visible(self, on: bool) -> None:
        """리본 보이기 설정을 곧바로 바꾸고 저장한다(환경설정 '리본 메뉴 보이기' 와 같은 키 `show_panel_toolbar`)."""
        self._prefs["show_panel_toolbar"] = bool(on)
        self._ribbon.set_rows_visible(bool(on))
        self._save_settings_now()

    def _manage_collection(self) -> None:
        """'모음 메뉴 관리' — 261107-12(디자인 SOT §2.14): 환경설정 '고급 › 리본 메뉴' 쪽으로 연다."""
        self.open_settings(page="ribbon")

    def ribbon_catalog(self):
        """모음 사용자 지정 창의 왼쪽 목록 — [(탭 이름, [명령 id…])], id → 단추 이름(§2.9.4)."""
        from viewer.widgets.ribbon import cmd_id
        cat = []
        for m in (getattr(self, "_tab_menus", {}) or {}).values():
            ids = []
            for a in m.actions():
                if cmd_id(a):
                    ids.append(cmd_id(a))
                if a.menu() is not None:         # 261025-1: 하위 묶음 안의 명령(도구 `설치·설정` 의 넷)도
                    ids += [cmd_id(b) for b in a.menu().actions() if cmd_id(b)]
            if ids:
                cat.append((m.title(), ids))
        labels = {cid: a.iconText() for cid, a in (getattr(self, "_cmds", {}) or {}).items()}
        # 261031-17(§2.9.4, 사용자 결정): 그룹 표시는 맨 아래 따로 — 넣으면 그 자리 단추 무리의 바깥 왼쪽 표시가 된다
        marks = getattr(self, "_marks", {}) or {}
        if marks:
            cat.append((tr("그룹 표시"), list(marks)))
            labels.update({cid: tr("〔표시〕 {name}").format(name=getattr(mk, "_text", "") or mk.toolTip())
                           for cid, mk in marks.items()})
        return cat, labels

    def _on_toolbar_search(self):
        """260616-3: 툴바 검색창 Enter — 검색 실행.
        260708: 우측창(건설기준/법령/특허) 열려 있으면 왼쪽 검색패널을 띄우지 않고
        그 창의 '본문 검색' 칸으로만 그 본문을 검색(261211-100)."""
        text = self.toolbar_search.text().strip()
        if not text:
            return
        rp = getattr(self, "_recent_popup", None)
        if rp is not None and rp.consume_return():
            return                                   # 261117-31: 펼침 목록에서 고른 Enter — 그쪽이 토글까지 되살려 찾는다
        sg = getattr(self, "_search_ghost", None)
        if sg is not None:
            sg.mark_searched(text)                   # 261117-39: 이 글 그대로 떠나면 흐린 글로
        if self._content_panel is not None:
            self._open_content_find(text)
            return
        self._vm_search()                    # 검색 탭/패널을 보이게 함
        try:
            self.search_bar.edit.setText(text)   # 상단 검색바와 동기화
        except Exception:
            pass
        self.action_search(text)

    # ===== 260606-25: 뷰어 모드 프리셋 =====================================
    def _vm_single(self):
        if self.act_split.isChecked():
            self.act_split.setChecked(False)
        self.act_toggle_search.setChecked(False)
        self.act_toggle_shot.setChecked(False)
        self._sync_right_layout()

    def _vm_split(self):
        self._split_body()                   # 261116-13(사진 보기 SOT §4.47): 종전 2단 — 섞은 2단이면 같은 종류로

    def _vm_search(self):
        if self.act_split.isChecked():
            self.act_split.setChecked(False)
        self.act_toggle_search.setChecked(True)
        self.search_tabs.setCurrentWidget(self.search_area)
        self._sync_right_layout()

    @korea_only                 # 한국 전용(다국어 SOT §7) — 단축키·우클릭·자동 호출도 막는다
    def _vm_study(self):
        if self.act_split.isChecked():
            self.act_split.setChecked(False)
        self.act_toggle_search.setChecked(True)
        self.search_tabs.setCurrentWidget(self.study_panel)
        self._sync_right_layout()

    def _vm_note(self):
        """261211-70(노트 SOT §5.1): 우측 창을 켜고 **노트 탭**으로 — 노트 사용이 꺼져 노트창이 없으면 아무 일도 하지 않는다."""
        c = getattr(self, "_notes_ctl", None)
        pane = getattr(c, "pane", None) if c is not None else None
        if pane is None:
            return
        if self.act_split.isChecked():
            self.act_split.setChecked(False)
        self.act_toggle_search.setChecked(True)
        self.search_tabs.setCurrentWidget(pane)
        self._sync_right_layout()

    def _vm_text(self):
        """260910(사용자 지시): 우측 창을 켜고 **텍스트 탭**으로. `_vm_study` 와 같은 꼴."""
        if self.act_split.isChecked():
            self.act_split.setChecked(False)
        self.act_toggle_search.setChecked(True)
        self.search_tabs.setCurrentWidget(self.text_panel)
        self._sync_right_layout()

    def _action_ocr_read(self, _checked=False, preset=None):
        """260910(사용자 지시): `모음`·도구 탭의 `OCR`(종전 도구 패널의 [OCR]) — 텍스트 창을 켜고 그 대화상자를 연다.

        읽은 결과를 보여 줄 곳이 텍스트 창이므로, 창을 먼저 켜고 부른다.
        범위·언어·워터마크는 그 대화상자가 정한다(텍스트 창 SOT §3.1.2).
        `preset` — 우클릭 'OCR 로 읽기'(261107-2, 디자인 SOT §2.9.8)가 미리 고른 범위: (첫 쪽, 끝 쪽)(0부터) 또는 'all'.
        """
        self._vm_text()
        self._on_text_need_ocr(preset=preset)

    def _vm_shot(self):
        if self.act_split.isChecked():
            self.act_split.setChecked(False)
        self.act_toggle_search.setChecked(False)
        self.act_toggle_shot.setChecked(True)
        self._sync_right_layout()

    def menuBar(self):
        """261024-1(디자인 SOT §2.9): 메뉴는 화면에 붙이지 않은 `QMenuBar` 가 들고 있다 — 창 맨 위는 `Ribbon`(탭)이다.
        `QMainWindow.menuBar()` 를 그대로 부르면 메뉴 자리(`setMenuWidget`)의 탭을 새 메뉴 막대로 바꿔 버린다."""
        mb = getattr(self, "_menu_store", None)
        if mb is None:
            from PyQt6.QtWidgets import QMenuBar
            mb = self._menu_store = QMenuBar(self)
            mb.hide()                            # 명시적으로 숨김 — 창이 떠도 보이지 않는다
        return mb

    # 261201-1(디자인 SOT §2.9.2 '단추 툴팁의 키'): 탭 명령 id → 그 명령과 **같은 일**을 하는 창 단축키 id(키가 액션에 걸린 명령은 저절로 읽힌다)
    _CMD_KEYS = {"fav.add_file": "fav_add_file", "file.save_as": "save_as", "file.print": "print",
                 "tools.ocr": "ocr_read", "tools.settings": "settings",
                 "view.single": "view_single", "view.split": "toggle_split", "view.note": "view_note", "view.text": "view_text",
                 "view.study": "view_study", "view.search": "view_search", "view.shot": "view_shot",
                 "view.law": "view_law", "view.kipo": "view_kipo", "view.kcsc": "view_kcsc", "view.present": "present",
                 "view.back": "nav_back", "view.forward": "nav_forward"}

    def _reg_cmd(self, cid, a, short=None, tip=None):
        """261024-1(디자인 SOT §2.9): 탭 세부 줄·`모음` 에 보일 명령 — id·짧은 단추 이름·툴팁(긴 메뉴 이름)."""
        from viewer.widgets.ribbon import short_text
        a.setProperty("cmd_id", cid)
        a.setIconText(short or short_text(a.text()))
        if cid in self._CMD_KEYS:                # 261201-1(디자인 SOT §2.9.2 '단추 툴팁의 키'): 같은 일을 하는 창 단축키 — 툴팁 키캡
            a.setProperty("keySid", self._CMD_KEYS[cid])
        if tip:
            a.setToolTip(tip)
        elif short_text(a.text()) != a.iconText():
            a.setToolTip(a.text().split("\t")[0])
        self._cmds[cid] = a
        return a

    def _build_menus(self):
        bar = self.menuBar()
        self._cmds = {}                          # 261024-1: 명령 id → QAction(디자인 SOT §2.9)
        m_file = bar.addMenu(tr("파일(&F)"))
        # 261021-5(입력 SOT §3.2, 사용자 지시): 크롬식 — 새 창 Ctrl+N. 키는 항목에 걸어 Qt 가 오른쪽 칸을 채운다(디자인 SOT §2.9.2)
        # 261031-13(디자인 SOT §2.9.7, 사용자 지시): 탭에서는 바깥 왼쪽 '열기' 그림 + 새 창·폴더·파일 그림만 단추
        from viewer.widgets.ribbon import RibbonIconMark
        self._file_marks = {"open": RibbonIconMark(self, None, tr("열기"), tr("열기")),
                            "save": RibbonIconMark(self, None, tr("저장"), tr("저장"))}
        m_file.addAction(self._file_marks["open"])
        a_new_win = self._sc_act_new_window = QAction(tr("새 창"), self)
        a_new_win.triggered.connect(self.action_new_window)
        m_file.addAction(a_new_win)
        a_open = self._sc_act_open = QAction(tr("폴더 열기"), self)
        a_open.triggered.connect(self.action_open_folder)
        m_file.addAction(a_open)

        # v1.6.11 I1: 단일 PDF 열기
        a_open_file = self._sc_act_open_file = QAction(tr("파일 열기"), self)
        a_open_file.triggered.connect(self.action_open_pdf)
        m_file.addAction(a_open_file)
        # 261021-5(입력 SOT §3.2, 사용자 결정): 새로고침 Ctrl+R — 포커스가 있는 책갈피창의 🔄 와 같은 일
        #   261031-13(사용자 지시): 메뉴·탭에서는 뺐다 — 키는 창에 붙여 그대로 산다
        a_refresh = self._sc_act_refresh = QAction(tr("새로고침"), self)
        a_refresh.triggered.connect(self.action_refresh)
        self.addAction(a_refresh)

        # 260930-2(마스터 §4.7.13, 사용자 요청): 저장을 **파일 메뉴에도** 둔다.
        #   종전에는 책갈피창의 💾 단추 하나뿐이라 찾기 어려웠다.
        m_file.addSeparator()
        # 261008-1(§4.7.13, 사용자 결정): 이름·순서를 책갈피창 우클릭 메뉴와 같게 맞춘다.
        #   261031-13(디자인 SOT §2.9.7): 탭에서는 바깥 왼쪽 '저장' 그림 + 저장(일반)·다른 이름·평탄화·변환
        m_file.addAction(self._file_marks["save"])
        a_save_as = QAction(tr("다른 이름으로 저장"), self)
        a_save_as.setToolTip(tr("책갈피·꾸밈·쪽 편집을 새 파일로 — 폴더와 이름을 고릅니다(기본 <원본>_edited.pdf)."))
        a_save_as.triggered.connect(self._action_save_as)
        # 261011-2(§4.7.16): '저장(PolyPDF용)' → '저장' — 다른 뷰어에서도 보이게 PDF 에 사본을 넣는다
        a_save = self._sc_act_save = QAction(tr("저장"), self)      # 261021-5: Ctrl+S(입력 SOT §3.2)
        a_save.setToolTip(tr("책갈피·쪽 편집·회전·크롭은 원본 PDF 에, 꾸밈(선·도형·글·사진)·하이퍼링크·태그는 다른 뷰어에서도 보이게 PDF 에 함께 넣습니다 — PolyPinax 에서 계속 고칠 수 있습니다([저장] 단추와 같은 동작).") + " " + tr("하이라이트는 표준 주석으로, 그 밖의 꾸밈은 'PolyPDF' 레이어로 들어가 다른 프로그램에서도 보이지만 그 프로그램의 주석 도구로는 고치지 못합니다."))
        a_save.triggered.connect(lambda: self.action_save())       # 261024-5: 포커스 책갈피창(Ctrl+R 과 같게)
        m_file.addAction(a_save)
        m_file.addAction(a_save_as)                 # 261031-13: 차례는 책갈피창 우클릭 저장 그룹과 같게(저장 · 다른 이름)
        a_flat = QAction(tr("평탄화 사본"), self)     # 261011-2: 옛 '저장(일반뷰어용)...' — 새 파일로만. 261107-4(기획 §4): 종전 '평탄화해서 내보내기'
        a_flat.setToolTip(tr("꾸밈·사진·하이퍼링크를 쪽 내용으로 굽고 크롭 바깥을 실제로 지운 새 PDF 로 내보냅니다(원본은 그대로). 서명된 문서는 같은 자리에 다시 서명합니다."))
        a_flat.triggered.connect(lambda: self._action_save_decorated_pdf())
        m_file.addAction(a_flat)
        # 261014-28(형식 변환 SOT §2.1, 사용자 지시): 하위 메뉴 없이 누르면 변환 창 — 본문에 열린 파일
        self.act_export = QAction(tr("변환"), self)          # 261025-5(사용자 지시): 종전 '변환해서 내보내기...'. 도구 탭에도(이미지→PDF 오른쪽)
        self.act_export.triggered.connect(lambda: self.action_convert())
        m_file.addAction(self.act_export)
        m_file.addSeparator()

        # 260603-3: 인쇄
        a_print = self._sc_act_print = QAction(tr("인쇄"), self)
        a_print.triggered.connect(_no_checked(self.action_print))     # 261031-3: preset_scope 에 checked(False) 가 들어가지 않게
        m_file.addAction(a_print)

        # 261025-1(디자인 SOT §2.9.5, 사용자 지시): 최근 폴더·최근 파일은 `즐겨찾기` 탭으로 옮겼다(아래)
        self.menu_recent = QMenu(tr("최근 폴더"), self)
        # 261008-11(사용자 요청): 파일 열기·여러 파일 열기로 연 PDF
        self.menu_recent_files = QMenu(tr("최근 파일"), self)

        # 260618-8: (구 '파일' 메뉴의 도구 항목들은 '도구' 메뉴 상부로 이동 — 아래 _build_tools_menu)
        m_file.addSeparator()
        a_quit = self._sc_act_quit = QAction(tr("종료(&X)"), self)   # 261021-5: 파일 탭 단추·Ctrl+Q(입력 SOT §3.2) — 탭 단추 글에서는 니모닉을 뺀다(ribbon.short_text)
        a_quit.triggered.connect(self.close)
        m_file.addAction(a_quit)
        # 261128-16(책갈피창·저장 SOT §4.9.5, 디자인 SOT §2.9.7): 새 창은 지금 파일을 비교용으로, 폴더·파일 열기는 Shift 로 새 창
        self._reg_cmd("file.new_window", a_new_win, tip=tr("지금 보는 파일을 새 창에 열어 두 창으로 비교합니다"))
        self._reg_cmd("file.open_folder", a_open, tip=tr("폴더 열기 — Shift+누름: 새 창에서"))
        self._reg_cmd("file.open_file", a_open_file, tip=tr("파일 열기 — Shift+누름: 새 창에서"))
        for _cid, _a in (("file.save_as", a_save_as), ("file.save", a_save), ("file.flatten", a_flat),
                         ("file.print", a_print), ("file.recent", self.menu_recent.menuAction()),
                         ("file.recent_files", self.menu_recent_files.menuAction()), ("file.quit", a_quit)):
            self._reg_cmd(_cid, _a)
        self._reg_cmd("file.export", self.act_export, short=tr("변환"),
                      tip=tr("PDF 를 Word·한글·PowerPoint·Excel·이미지·텍스트로 변환"))
        # 261031-13(디자인 SOT §2.9.7): 파일 탭에서만 쓰는 짧은 이름 — 메뉴 글자·모음 단추는 그대로
        a_save.setProperty("ribbonShort", tr("일반"))
        a_save_as.setProperty("ribbonShort", tr("다른 이름"))
        a_flat.setProperty("ribbonShort", tr("평탄화"))
        # 261111-13(디자인 SOT §4.5, 사용자 지시): 폴더 열기·파일 열기는 열린 폴더 그림 — 등록 폴더·등록 파일(▾, fav_folder·fav_file)과 다르게
        self._file_icon_acts = ((a_new_win, "new_window"), (a_open, "open_folder"), (a_open_file, "open_file"),
                                (a_print, "print"), (a_quit, "exit"))
        # 261204-43(디자인 SOT §2.9.7, 사용자 지시 '메뉴에 아이콘만 있는 것을 항목명도 간단히 붙임', 결정 '명령 이름 그대로'):
        #   그림만이던 새 창·폴더 열기·파일 열기·인쇄·종료도 그림 + 글자 — 파일 탭만, 모음 줄은 그림만(사용자 결정 '모음은 그림만' —
        #   글자를 붙이면 모음 기본 줄이 1920px 창도 넘친다). 줄을 채우기 전에 단다.
        for _a, _n in self._file_icon_acts:
            _a.setProperty("ribbonIconText", True)
            _a.setProperty("ribbonCollectionIconOnly", True)

        # v1.6.1 F1: 즐겨찾기 메뉴 (파일 ↔ 보기 사이)
        self.menu_favorites = bar.addMenu(tr("즐겨찾기(&V)"))
        self._build_favorites_menu()
        self._refresh_favorites_menu()

        # 260618-8: 보기 메뉴 — 패널 '뷰어' 버튼(1단/2단/검색/단어장/스크린샷/법령·고시/발표보기)과 동일 동작
        m_view = bar.addMenu(tr("보기(&B)"))
        # 261008(다국어 SOT §5): 항목은 **고정 id** 로 찾는다 — 종전에는 화면 이름('법령/고시')이
        #   키라 번역하면 게이팅이 항목을 못 찾았다. 화면 이름은 tr() 로만 쓴다.
        self._view_acts = {}
        # 261205-6(디자인 SOT §2.9.4·§2.9.5, 사용자 지시·결정 '탭 위에도'): 첫 무리(1단·2단) 바깥 왼쪽 글자 `보기` — 그룹 표시 mark.view
        self._view_mark = RibbonIconMark(self, None, tr("보기"), tr("보기"))
        m_view.addAction(self._view_mark)
        # 261024-1(디자인 SOT §2.9): 단추 이름·툴팁은 종전 패널 단추 그대로(모음·보기 탭이 이 액션을 보인다)
        # 261025-1(디자인 SOT §2.9.5, 사용자 지시): 차례 1단…스크린샷 | 법령·고시·특허·건설기준 | 발표보기, 키는 입력 SOT §3.2.1
        for _id, _label, _short, _tip, _slot in (
                ("single", tr("1단"), None, tr("오른쪽 패널 숨김 (단일 보기)"), self._vm_single),
                ("split", tr("2단"), None, tr("2단 보기(쪽 맞춤)"), self._vm_split),
                (None, None, None, None, None),        # 261031-15(디자인 SOT §2.9.5, 사용자 지시): 1단·2단은 따로 그룹
                # 261211-70(입력 SOT §3.2.1·노트 SOT §5.1, 사용자 지시): 텍스트 왼쪽 `노트`(노트 사용 켬일 때만 보임), `캡처창` 은 단추 그대로·단축키만 없음
                ("note", tr("노트"), None, tr("오른쪽 패널 보이기 · 노트 탭"), self._vm_note),
                ("text", tr("텍스트"), None, tr("오른쪽 패널 보이기 · 텍스트 탭"), self._vm_text),
                ("study", tr("단어장"), None, tr("검색·단어장 창 보이기 · 단어장 탭"), self._vm_study),
                ("search", tr("검색"), None, tr("오른쪽 패널 보이기 · 검색 탭"), self._vm_search),
                ("shot", tr("캡처창"), None, tr("오른쪽 위 탭 숨김 · 캡처창 보이기"), self._vm_shot),
                (None, None, None, None, None),
                ("law", tr("법령·고시"), None, tr("법제처 법령·고시 검색·본문 보기"), self._action_law_search),
                ("kipo", tr("특허(등록정보)"), tr("특허"), tr("특허청(KIPO) 특허 등록정보 조회"), self._action_kipo_search),
                ("kcsc", tr("건설기준(KCSC)"), tr("건설기준"), tr("국가건설기준센터(KCSC) KDS·KCS 본문 보기"),
                 self._action_kcsc_search),
                (None, None, None, None, None),
                ("present", tr("발표보기"), None, tr("발표 전체화면 보기"), self._open_presentation),
                # 261211-192(발표 SOT §6.11, 사용자 지시): 발표보기 오른쪽 — 본체는 띄우기/닫기, ▾ 는 발표 띠와 같은 메뉴(아래 install)
                ("title", tr("타이틀 보기"), None, tr("타이틀을 전체 화면으로 보이기 — 보이는 중이면 닫기"), lambda: None)):
            if _id is None:
                m_view.addSeparator()
                continue
            _a = QAction(_label, self)
            _a.setObjectName("view_" + _id)
            _a.triggered.connect(lambda _checked=False, s=_slot: s())
            m_view.addAction(_a)
            self._view_acts[_id] = _a           # 260621-P3: API 키 게이팅용
            self._reg_cmd("view." + _id, _a, short=_short, tip=_tip)
        self._view_acts["note"].setVisible(self._notes_on() if hasattr(self, "_prefs") else False)   # 261211-70: 노트 끔이면 숨김 — Ctrl+3 도 아무 일 없음(_view_key)
        from viewer.widgets import title_view as _title_view
        _title_view.install(self, self._view_acts["title"])    # 261211-192
        self._split_menu_install(self._view_acts["split"])   # 261116-13(사진 보기 SOT §4.47): 2단 ▾ PDF·PIX·스크린샷
        # 261205-33·-44(디자인 SOT §2.26, 사용자 지시·결정): 보기 탭 '바탕색 ▾' — 자동·흰색·세피아·검은색(기본 동작 없는 메뉴 단추 §2.25 R1)
        from viewer import page_color_ui as _pcui
        m_view.addSeparator()
        _pc_act = _pcui.install_view(self, m_view)       # 키 없는 메뉴 단추 — _view_acts(키 있는 보기 항목)에 넣지 않는다
        self._reg_cmd("view.page_color", _pc_act,
                      tip=tr("화면에 보이는 PDF 쪽의 바탕색 — 자동(앱이 다크면 검은색)·흰색·세피아·검은색. 사진·그림은 원래 색, 인쇄·저장·캡처는 그대로"))

        # 261211-207(입력 SOT §3.2.8·디자인 SOT §2.9.5, 사용자 지시): 보던 자리 — 뒤로·앞으로. 키는 창 단축키에(261211-229)
        m_view.addSeparator()
        for _cid, _label, _tip, _step in (
                ("view.back", tr("뒤로"), tr("뒤로 — 링크·책갈피·검색 결과로 건너뛰기 전에 보던 쪽으로"), -1),
                ("view.forward", tr("앞으로"), tr("앞으로 — 돌아오기 전 자리로 다시 가기"), 1)):
            _a = QAction(_label, self)
            _a.triggered.connect(lambda _=False, st=_step: self._trail_go(st))
            _a.setProperty("ribbonIconAlone", True)          # 그림만 — 이름·단축키는 툴팁
            m_view.addAction(_a)
            self._reg_cmd(_cid, _a, tip=_tip)
            _a.setEnabled(False)

        # 260825: 뷰어 옵션(우클릭) 메뉴를 단축키로 — 보기 메뉴에 노출(단축키 표시) + 설정 등록
        m_view.addSeparator()
        self._sc_act_option_menu = QAction(tr("옵션 메뉴 (현재 페이지)"), self)
        self._sc_act_option_menu.triggered.connect(self._show_viewer_option_menu)
        # 261017-1(사용자 지시): 보기 메뉴에서는 뺀다 — 단축키(Shift+F10, 설정 option_menu)는 창에 걸어 그대로 쓴다
        self.addAction(self._sc_act_option_menu)

        # 260606-8: 2분할 보기 상태 act (메뉴엔 표시 안 함 — 보기 메뉴/툴바로 제어, 상태 동기화용)
        self.act_split = QAction(tr("2단 보기"), self)        # 261128-10: 글자 앞 이모지 뺌(디자인 SOT §4.8)
        self.act_split.setCheckable(True)
        self.act_split.setChecked(False)
        self.act_split.toggled.connect(self._toggle_split)
        # 260609-4 (D): 발표 보기 (F5) — 메뉴엔 '보기'로, 단축키 유지 위해 창에 등록
        self.act_present = QAction(tr("발표 보기"), self)
        self.act_present.setShortcut("F5")
        # 261107-26(입력 SOT §3.2.3 '창 키도 포커스 따라'): 책갈피창·사진 썸네일 줄에 포커스면 그 줄 — 우클릭 '발표보기' 와 같은 대상
        self.act_present.triggered.connect(lambda _=False: _key_actions.present(self))
        self.addAction(self.act_present)           # 메뉴에 없어도 F5 동작 유지

        # 260618-16 → 261031-16: '도구' 메뉴 — 묶음 다섯, 하위 메뉴는 ▾ 단추(디자인 SOT §2.9.1)
        m_tools = bar.addMenu(tr("도구(&T)"))

        def _act(text, slot, cid=None, short=None, tip=None):
            a = QAction(text, self)
            a.triggered.connect(_no_checked(slot))
            m_tools.addAction(a)
            if cid:
                self._reg_cmd(cid, a, short=short, tip=tip)
            return a

        # 261031-16(디자인 SOT §2.9.1, 사용자 지시·결정) → 261107-17: 묶음 넷 — 생성 | PDF | 변환·번역 | 설정·설치(환경설정 + 등록·설치 ▾).
        #   앞 둘은 바깥 왼쪽 글자(RibbonIconMark). 탭 단추의 짧은 이름은 `ribbonShort`(도구 탭에서만 — 모음·메뉴 글자는 그대로).
        #   종전 구역 제목(🧰·⚙️·💻)은 없앴다 — 세부 줄에서 구역은 구분선·바깥 글자로 보인다.
        from viewer.widgets.ribbon import RibbonIconMark

        def _short(a, text):
            a.setProperty("ribbonShort", text)
            return a

        def _sub(title, items, cid=None):
            """누르면 옆에 펼쳐지는 하위 메뉴 하나(261016-3, 사용자 지시) — 종전 구역 제목 + 항목들을 한 줄로.
            261024-1: 세부 줄에서는 `▾` 단추 하나(디자인 SOT §2.9)."""
            sm = m_tools.addMenu(title)
            for _t, _s in items:
                _a = QAction(_t, self)
                _a.triggered.connect(_no_checked(_s))
                sm.addAction(_a)
            if cid:
                self._reg_cmd(cid, sm.menuAction())
            return sm

        # 생성
        _mk_create = RibbonIconMark(self, None, tr("OCR·단어장·책갈피·태그·인덱스 만들기"), tr("생성"))
        m_tools.addAction(_mk_create)
        # 261102-6(사용자 지시): 종전 '단어장·책갈피 동시 생성' → 일괄 OCR — 모든 언어(단어장 단계는 한국어 화면만).
        #   명령 id 는 그대로(사용자 단축키·모음 설정이 이 id 로 저장돼 있다)
        # 261204-37(디자인 SOT §2.9.1, 사용자 지시 '일괄OCR을 OCR 좌측으로 이동'): 생성 묶음 맨 앞
        _short(_act(tr("일괄 OCR (OCR·단어장·책갈피)"), self._action_batch_ocr,
                    "tools.study_and_bookmarks", tr("일괄 OCR"),
                    tip=tr("OCR 로 모든 쪽을 읽고 단어장(한국어 화면)과 책갈피를 한 번에 만듭니다")), tr("일괄 OCR"))
        _a_ocr = _act(tr("OCR 로 읽기"), self._action_ocr_read, "tools.ocr", "OCR",          # 261107-4(기획 §5.2 의 4): 괄호 설명은 툴팁으로
                      tr("이 문서를 OCR 로 읽기 (쪽 범위·언어·워터마크 선택)"))
        # 261008(다국어 SOT §7): 한국 전용 메뉴 항목 — `_gate_api_dependent_ui` 가 언어에 따라 숨긴다
        self._ko_only_acts = []
        _a_study = _short(_act(tr("단어장 생성 (OCR·어휘)"), self._action_build_study,
                               "tools.build_study", tr("단어장 생성")), tr("단어장"))
        self._ko_only_acts.append(_a_study)
        # 261107-13(단어장 SOT §7): 사전이 아니라 열린 PDF 의 단어장 작업 — 261204-38(사용자 결정): 따로 단추 대신 '단어장' 분할 단추 ▾ 안
        #   (▾ = 인터넷 사전 포함 체크 · 인터넷 사전 보강). 도구 메뉴에는 넣지 않고 명령 id 는 그대로(단축키·모음에 넣은 것)
        _a_online = QAction(tr("인터넷 사전 보강"), self)
        _a_online.triggered.connect(_no_checked(self._action_online_enrich))
        self._reg_cmd("tools.online_enrich", _a_online,
                      tip=tr("열린 PDF 의 단어장 단어를 인터넷 사전에서 찾아 더합니다 — 끊겨도 다시 하면 이어서"))
        self._ko_only_acts.append(_a_online)
        self._study_menu_install(_a_study, _a_online)
        _a_bm = _short(_act(tr("책갈피 자동 생성"), self.action_open_bookmarker, "tools.bookmarker", tr("책갈피 생성")), tr("책갈피"))
        # 261204-8(디자인 SOT §4.5 '도구 탭 OCR·단어장·책갈피'): 글자만인 도구 탭에서 이 셋만 그림을 글자 왼쪽에 — 그림은 `_set_fav_icons`
        self._tools_icon_acts = ((_a_ocr, "ocr", True), (_a_study, "vocab", False), (_a_bm, "bookmark", False))
        for _a, _n, _c in self._tools_icon_acts:
            _a.setProperty("ribbonIconText", True)
        _sub(tr("태그"), (                               # 태그 SOT §8.2·§8.5(260829 P2) — 261031-16: 종전 '태그 자동 부여'
            # 261205-5(태그 SOT §8.5, 사용자 지시): 옛 '태그 다시 계산'·'새 태그 후보 검토'·'없는 파일 항목 정리' 의 새 이름, '직전 자동 부여 되돌리기' 없앰
            (tr("전체 태그 자동 부여"), self._autotag_all),
            (tr("태그 수정"), self._tag_edit_open),
            (tr("자동 태그 전체 삭제"), self._autotag_clear_all),
            (tr("삭제 파일 태그 정리"), self._autotag_prune_missing)), "tools.autotag")
        _act(tr("인덱스"), self.action_reindex, "tools.reindex", tip=tr("인덱스 재구축 — 열린 폴더의 검색 색인을 처음부터 다시 만듭니다"))   # 261031-16: 종전 '인덱스 재구축'
        # 261117-56(명함 SOT §5.27, D32): 종전 도구 탭 `명함 ▾`(tools.bizcard)는 없앴다 — 본 화면 명함 아이콘(별도 프로그램)으로
        # PDF
        m_tools.addSeparator()
        _mk_pdf = RibbonIconMark(self, None, tr("PDF 만들기·합치기·암호·서명"), tr("PDF"))
        m_tools.addAction(_mk_pdf)
        # 261031-17(디자인 SOT §2.9.4): 그룹 표시 — 모음에도 같은 표시를 넣을 수 있다(id 로)
        #   261205-6: 탭 차례로 여덟 — 즐겨찾기 최근·등록·추가, 보기 탭 `보기` 를 더함(도움말 탭은 표시 없음)
        self._marks = {"mark.open": self._file_marks["open"], "mark.save": self._file_marks["save"],
                       "mark.recent": self._fav_marks["recent"], "mark.reg": self._fav_marks["reg"],
                       "mark.add": self._fav_marks["add"], "mark.view": self._view_mark,
                       "mark.create": _mk_create, "mark.pdf": _mk_pdf}
        for _mid, _mk in self._marks.items():
            _mk.setProperty("mark_id", _mid)          # 자리 표(ui_layout)·검사가 표시를 id 로 읽는다
        _a_img = _short(_act(tr("이미지 → PDF 변환"), lambda: self.action_image_to_pdf(), "tools.img2pdf",  # 260825-13
                             tr("이미지→PDF"), tr("이미지 파일 → PDF 변환")), tr("이미지"))
        a_merge = self._sc_act_merge = _short(_act(tr("PDF 병합"), lambda: self._on_merge_files(None),
                                                   "tools.merge", tr("PDF병합")), tr("병합"))
        _a_nup = _short(_act(tr("다단 생성"), self.action_nup_create, "tools.nup"), tr("다단"))   # 261021-3(마스터 §11.10.2)
        _a_enc = _act(tr("암호화 (암호·권한 설정)"), self.action_encrypt_pdf, "tools.encrypt", tr("암호화"),
                      tr("현재 PDF에 암호·권한 설정(암호화 저장)"))
        _m_sign = _sub(tr("전자서명"), (                # 보안 SOT §3(261010-21) — 261031-16(사용자 결정): PDF 묶음
            (tr("서명"), self.action_sign_pdf),
            (tr("그림만 넣기"), self.action_sign_image_only),       # 보안 SOT §3.11
            (tr("서명 확정"), self.action_sign_confirm),           # 보안 SOT §3.10
            (tr("서명 편집"), self.action_sign_edit),
            (tr("빈 서명 칸 만들기"), self.action_sign_field),
            (tr("디지털 ID 관리"), self.action_digital_ids)), "tools.sign")   # 261031-1: 서명 그림은 디지털 ID 가 갖는다
        # 261205-3(디자인 SOT §2.25 R1): 첫 항목 `서명` 이 기본 동작 — 분할 단추(본체 = 서명, ▾ = 나머지). 갈래가 서로 다른 일이라 기억하지 않음(C1)
        _m_sign.menuAction().triggered.connect(_no_checked(self.action_sign_pdf))
        _m_sign.menuAction().setProperty("ribbonSplit", True)
        # 261204-36(디자인 SOT §4.5 '… PDF 묶음', 사용자 지시·결정): PDF 묶음 다섯도 그림 + 글자 — ① 단색 라인, 그림은 `_set_fav_icons`
        self._tools_pdf_icon_acts = ((_a_img, "img2pdf"), (a_merge, "merge"), (_a_nup, "nup"),
                                     (_a_enc, "lock"), (_m_sign.menuAction(), "sign"))
        for _a, _n in self._tools_pdf_icon_acts:
            _a.setProperty("ribbonIconText", True)
        # 변환 · 번역(사용자 결정 '변환 옆')
        m_tools.addSeparator()
        m_tools.addAction(self.act_export)       # 261025-5(사용자 지시): '변환' 은 파일·도구 탭 모두에 — 같은 액션(id file.export)
        self._act_tr_files = _act(tr("번역"), self._action_translate_files, "tools.translate", tr("번역"),
                                  tr("PDF 번역 (목록 창)"))
        # 261016-3(사용자 지시): 'PDF 꾸밈 저장' 은 파일 탭 '평탄화 사본' 과 같은 함수라 뺐다. '검색 및 데이터 구축' 구역(법령·건설기준·특허)은
        #   보기 메뉴에 같은 항목이 있어 뺐다.
        self._act_law = self._act_kcsc = self._act_kipo = None    # 보기 메뉴(`_view_acts`)에만 — 게이팅은 None 을 건너뛴다

        # 설정·설치 — 환경설정. '기본값으로 저장(배포용)'·'설정 초기화' 는 환경설정 창 맨 아래로(261016-3, 사용자 지시)
        m_tools.addSeparator()
        _a_settings = _act(tr("환경설정"), self.action_open_settings, "tools.settings")        # 260618-18
        # 261025-6 보완 → 261107-12: 단축키 설정은 환경설정 '고급 › 단축키' 쪽(도구 탭에는 없다, 디자인 SOT §2.14)
        # 📖 사전 관리(261031-16: 종전 '사전 및 용어집 관리') — 단어장·영→한 번역이 쓴다, 한국 전용(사용자 결정 261008-25)
        #   261107-17(단어장 SOT §11.1, 사용자 결정): 도구 탭 단추는 없앴다 — 환경설정 '고급 › 사전'(Ctrl+,)으로만

        # 설치·설정(261107-24, 종전 '등록·설치') — 261107-17(디자인 SOT §2.9.1, 사용자 지시 '환경설정과 등록.설치를 같은 그룹으로'): 환경설정과 한 묶음 '설정·설치'(구분선 없음)
        # 261025-1(디자인 SOT §2.9.1, 사용자 지시·결정): 세 항목을 `설치·설정 ▾`(261107-24 이름) 하나로 — 명령 id 는 그대로(모음에 넣은 단추가 남는다)
        _inst = m_tools.addMenu(tr("설치"))   # 261205-11(디자인 SOT §2.9.1, 사용자 지시): 종전 '설치·설정' — 펼친 넷이 모두 설치 쪽
        for _t, _s, _cid, _short, _tip in (
                # 261114-7(사진 보기 SOT §4.45, 사용자 결정 '하나로 합침'): 종전 PDF·사진 두 항목 → '기본 앱 설정' 하나 — 보기 종류에 맞춰
                #   PDF 화면 → [사진 계속] → 사진 화면. 명령 id 는 tools.pdf_handler 그대로(모음 단추가 남는다)
                (tr("기본 앱 설정"), self._register_default_apps, "tools.pdf_handler", tr("기본 앱 설정"),
                 tr("Windows 기본 앱 화면을 엽니다 — 사진 보기를 켰으면 PDF 다음에 사진 확장자도 PolyPinax 로 고르세요")),
                # 261201-9(마스터 §14.10, 사용자 결정): 이 앱이 HKCU 에 쓴 기본 앱 후보를 지운다 — 휴대용 폴더를 지우기 전에
                (tr("기본 앱 해제"), self._unregister_default_apps, "tools.default_apps_off", tr("기본 앱 해제"),
                 tr("이 앱이 이 사용자 계정에 쓴 기본 앱 후보(PDF·사진)를 지웁니다 — 휴대용 폴더를 지우기 전에")),
                # 261204-25(디자인 SOT §2.9.1, 사용자 결정): 받는 것이 다섯이라 이름은 '구성요소 설치' — 다섯은 툴팁·창 안내 글에
                (tr("구성요소 설치"), self._open_components_installer, "tools.components", tr("구성요소 설치"),
                 tr("구성요소 설치(녹화·OCR·자연 음성·번역·수식 OCR)")),
                (tr("가상 프린터 설치·제거"), self._open_vprinter_dialog, "tools.vprinter", tr("가상 프린터"),   # 가상 프린터 SOT §4.6
                 tr("가상 프린터(PolyPinax) 설치·제거"))):
            _a = QAction(_t, self)
            _a.triggered.connect(_no_checked(_s))
            _inst.addAction(_a)
            self._reg_cmd(_cid, _a, short=_short, tip=_tip)
        self._reg_cmd("tools.install", _inst.menuAction())
        # 261204-37(디자인 SOT §4.5, 사용자 지시·결정): 변환·환경설정·설치·설정도 그림 + 글자 — 변환은 파일 탭과 같은 액션이라 그 단추에도
        self._tools_setup_icon_acts = ((self.act_export, "convert"), (_a_settings, "gear"),
                                       (_inst.menuAction(), "install"))
        for _a, _n in self._tools_setup_icon_acts:
            _a.setProperty("ribbonIconText", True)

        m_help = bar.addMenu(tr("도움말(&H)"))
        # v1.6.1 G2: 사용법
        a_usage = QAction(tr("사용법"), self)
        a_usage.triggered.connect(self._show_usage)
        m_help.addAction(a_usage)
        # 260618-11: 업데이트 확인(GitHub Releases)
        a_update = QAction(tr("업데이트 확인"), self)
        a_update.triggered.connect(lambda: self._check_for_updates(manual=True))
        m_help.addAction(a_update)
        # 261026-5(사용자 지시): '업데이트 자동 다운로드'·'베타(테스트) 버전도 받기' 체크 항목은 리본 단추로는 체크를 다룰 수 없어
        #   **업데이트 확인 창 아래**로 옮겼다(`UpdateDialog` options, 릴리스 SOT §14.5 U14). 도움말 탭에서는 뺐다.
        m_help.addSeparator()
        a_about = QAction(tr("정보"), self)
        a_about.triggered.connect(self._show_about)
        m_help.addAction(a_about)
        for _cid, _a in (("help.usage", a_usage), ("help.update", a_update), ("help.about", a_about)):
            self._reg_cmd(_cid, _a)

        # 261024-1(디자인 SOT §2.9): 메뉴는 탭으로 — 세부 줄은 각 메뉴의 액션을 그대로 보인다.
        from viewer.widgets.ribbon import COLLECTION
        # 261204-37(디자인 SOT §4.5 '메뉴 탭 그림 + 글자', 사용자 지시 '아직 아이콘 안 들어 있는 것 모두'·결정): 명령 id → (그림, 색 그림인가).
        #   탭 줄·모음 모두 같은 액션이라 같은 그림. 줄을 채우기 전에 `ribbonIconText` 를 단다 — 그림은 `_set_fav_icons`
        self._tab_icon_cmds = {
            "view.single": ("one_page", False), "view.split": ("two_page", False), "view.note": ("note", False),
            "view.text": ("text", False), "view.study": ("vocab", False), "view.search": ("search", False),
            "view.shot": ("camera_view", True),
            "view.law": ("scale", False), "view.kipo": ("patent", False), "view.kcsc": ("road", False),
            "view.present": ("present", False), "view.title": ("title_card", False), "view.page_color": ("page_color", False),
            "view.back": ("nav_back", False), "view.forward": ("nav_fwd", False),
            "file.save": ("save", True), "file.save_as": ("save_as", True), "file.flatten": ("flatten", False),
            "fav.manage": ("manage", False),
            "tools.online_enrich": ("dict_web", False), "tools.study_and_bookmarks": ("ocr_batch", True),
            "tools.autotag": ("tag", False), "tools.reindex": ("reindex", False), "tools.translate": ("translate", True),
            "help.usage": ("book", False), "help.update": ("update", False), "help.about": ("info", False)}
        for _cid in self._tab_icon_cmds:
            if _cid in self._cmds:
                self._cmds[_cid].setProperty("ribbonIconText", True)
        rb = self._ribbon
        rb.add_tab(COLLECTION, tr("모음(&C)"))          # 261025-5(사용자 지시): Alt+C — Collection·Curate
        for _key, _m in (("file", m_file), ("fav", self.menu_favorites), ("view", m_view),
                         ("tools", m_tools), ("help", m_help)):
            rb.add_tab(_key, _m.title(), _m)
        # 261031-12(디자인 SOT §2.9.5): 즐겨찾기 줄만 아이콘 + 글자, 작은 아이콘(단추 폭이 늘지 않게)
        from viewer.widgets.icons import FAV_ICON_PX as _FIP
        from PyQt6.QtCore import QSize as _QS
        rb.row("fav").setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        rb.row("fav").setIconSize(_QS(_FIP, _FIP))
        # 261031-13(디자인 SOT §2.9.7): 파일 줄도 — 그림만 단추·바깥 그림, 저장 무리는 짧은 이름
        rb.row("file").setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        rb.row("file").setIconSize(_QS(_FIP, _FIP))
        rb.row("file").use_short = True
        rb._fill_from_menu("file")                  # 줄 모양을 바꾼 뒤 다시 채운다 — 그림만 단추는 채울 때 정해진다
        # 261204-37(디자인 SOT §4.5): 보기·도구·도움말 줄 그림도 같은 크기 — 줄 기본(약 24px)이면 파일·즐겨찾기·모음 줄보다 컸다
        for _k in ("view", "tools", "help"):
            rb.row(_k).setIconSize(_QS(_FIP, _FIP))
        rb.row("tools").use_short = True            # 261031-16(§2.9.1): 도구 탭도 짧은 이름
        rb.row("tools")._apply_short()
        # 261031-17(디자인 SOT §2.9, 사용자 결정 '원 탭과 같게'): 모음 줄도 그림만 단추·짧은 이름·그룹 표시
        _crow = rb.row(COLLECTION)
        _crow.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        _crow.setIconSize(_QS(_FIP, _FIP))
        _crow.use_short = True
        _crow.collection = True                     # 261204-43: 파일 탭 그림 단추는 모음에서 그림만
        self._set_fav_icons()
        self._tab_menus = {"file": m_file, "fav": self.menu_favorites, "view": m_view, "tools": m_tools, "help": m_help}
        # 메뉴 막대를 화면에서 뗐으므로 메뉴 항목에 건 단축키(Ctrl+S 등)는 창에 붙여야 산다 — 보이는 위젯의 액션만 키를 받는다
        self.addActions([a for a in self._cmds.values() if a.menu() is None])
        self._apply_collection()
        rb.context_menu_provider = self._ribbon_context_menu     # 261025-5(디자인 SOT §2.9.6)
        from viewer import theme as _theme
        self._style_panel_toolbar(_theme.is_dark())

        self._setup_shortcuts()

    # ===== 260606-19 / 260611-3: 단축키(그룹화) 설정·수정·복원 ============
    def _setup_shortcuts(self):
        from collections import OrderedDict
        # id → (라벨, 기본키, 그룹). 260611-3: 그룹화 + 선긋기/발표 단축키 신설·통일.
        self._sc_defs = OrderedDict([
            # 261021-5(입력 SOT §3.2, 사용자 지시): 크롬식 — 새 창·새로고침·저장·확대/축소/기본 크기
            ("new_window",    (tr("새 창"), "Ctrl+N", tr("파일"))),
            # 261204-26(입력 SOT §3.2.6, 사용자 결정 'Word 처럼 맞바꾼다'): Ctrl+O = 파일 열기, Ctrl+Shift+O = 폴더 열기(종전 반대, 설정 판 18 이 옮김)
            ("open_folder",   (tr("폴더 열기"), "Ctrl+Shift+O", tr("파일"))),
            ("open_file",     (tr("파일 열기"), "Ctrl+O", tr("파일"))),
            ("close_file",    (tr("파일 닫기"), "Ctrl+W", tr("파일"))),          # 261204-26: Word Ctrl+W
            ("refresh",       (tr("새로고침"), "Ctrl+R", tr("파일"))),
            ("save",          (tr("저장"), "Ctrl+S", tr("파일"))),
            # 261107-4(입력 SOT §3.2.3, 사용자 지시·결정): 흔한 프로그램 관례 키 — 대상은 포커스(`viewer/key_actions.py`)
            ("save_as",       (tr("다른 이름으로 저장"), "F12", tr("파일"))),
            ("copy_path",     (tr("경로 복사"), "Ctrl+Shift+C", tr("파일"))),
            ("new_folder",    (tr("새 폴더 만들기"), "Ctrl+Shift+N", tr("파일"))),
            ("reveal",        (tr("파일 탐색기 열기"), "Alt+Shift+R", tr("파일"))),
            ("info",          (tr("문서 정보 · 사진 정보"), "Alt+Enter", tr("파일"))),
            ("fav_add_file",  (tr("즐겨찾기에 추가 (현재 파일)"), "Ctrl+D", tr("파일"))),
            ("print",         (tr("인쇄"), "Ctrl+P", tr("파일"))),
            ("merge",         (tr("PDF 병합"), "Ctrl+M", tr("파일"))),
            ("search_focus",  (tr("검색바 포커스"), "Ctrl+F", tr("탐색"))),
            ("goto_page",     (tr("쪽 번호로 가기"), "Ctrl+G", tr("탐색"))),     # 261204-18(입력 SOT §3.2.5): Word 와 같은 키
            # 261211-207(입력 SOT §3.2.8, 사용자 지시): 보던 자리로 — 브라우저·Acrobat 관례
            ("nav_back",      (tr("뒤로 (보던 자리)"), "Alt+Left", tr("탐색"))),
            ("nav_forward",   (tr("앞으로 (보던 자리)"), "Alt+Right", tr("탐색"))),
            ("next_match",    (tr("다음 매치"), "F3", tr("탐색"))),
            ("prev_match",    (tr("이전 매치"), "Shift+F3", tr("탐색"))),
            ("option_menu",   (tr("옵션 메뉴(우클릭)"), "Shift+F10", tr("탐색"))),
            ("rename_item",   (tr("파일·책갈피 이름 변경"), "F2", tr("책갈피창"))),
            # 261115-8(입력 SOT §3.2.4·책갈피창·저장 SOT §4.7.3, 사용자 지시): 우클릭 항목과 같은 토글 — 다시 누르면 해제
            ("bm_expand_all",   (tr("책갈피 모두 펼치기"), "Ctrl+Shift+]", tr("책갈피창"))),
            ("bm_collapse_all", (tr("책갈피 모두 접기"), "Ctrl+Shift+[", tr("책갈피창"))),
            # 261025-1(입력 SOT §3.2.1, 사용자 지시): 보기 탭 차례대로 숫자 — 261128-14(사용자 지시 '보기를 더 많이 사용하므로') Ctrl+1~9(종전 Ctrl+Shift+1~9),
            #   선 1~5 는 Ctrl+Shift+1~5(종전 Ctrl+1~5). 옛 기본값을 쓰던 사용자 설정은 settings_store v15 가 옮긴다. toggle_split 은 이제 2단으로만(사용자 결정) — id 는 저장된 키 때문에 그대로
            ("view_single",   (tr("1단 보기"), "Ctrl+1", tr("보기"))),
            ("toggle_split",  (tr("2단 보기"), "Ctrl+2", tr("보기"))),
            # 261211-70(입력 SOT §3.2.1, 사용자 지시): 노트 Ctrl+3(노트 사용 켬일 때만 일함·단축키 창에도 그때만)·텍스트·단어장·검색 하나씩 밀고
            #   캡처창은 단추 그대로·기본 키 없음(사용자가 줄 수는 있다) — 옛 기본값은 설정 판 20 이 옮긴다
            ("view_note",     (tr("노트"), "Ctrl+3", tr("보기"))),
            ("view_text",     (tr("텍스트"), "Ctrl+4", tr("보기"))),
            ("view_study",    (tr("단어장"), "Ctrl+5", tr("보기"))),
            ("view_search",   (tr("검색"), "Ctrl+6", tr("보기"))),
            ("view_shot",     (tr("캡처창"), "", tr("보기"))),
            ("view_law",      (tr("법령·고시"), "Ctrl+7", tr("보기"))),
            ("view_kipo",     (tr("특허"), "Ctrl+8", tr("보기"))),
            ("view_kcsc",     (tr("건설기준"), "Ctrl+9", tr("보기"))),
            ("present",       (tr("발표보기"), "F5", tr("보기"))),
            ("zoom_in",       (tr("확대"), "Ctrl++", tr("보기"))),
            ("zoom_out",      (tr("축소"), "Ctrl+-", tr("보기"))),
            ("zoom_reset",    (tr("기본 크기"), "Ctrl+0", tr("보기"))),
            # 261104-3(입력 SOT §3.2.2·사진 보기 SOT 4.16): 본문 돌리기 — 사진은 보기 회전, PDF 는 지금 쪽 회전
            ("rotate_left",   (tr("왼쪽 90° 회전"), "Ctrl+[", tr("보기"))),     # 261107-4: 메뉴와 같은 이름(기획 §4)
            ("rotate_right",  (tr("오른쪽 90° 회전"), "Ctrl+]", tr("보기"))),
            # 261107-18(입력 SOT §3.2.3·사진 보기 SOT 4.1, 사용자 결정): 그 모드로 바로 — 보기 종류 '혼용' 일 때만
            ("mode_pdf",      (tr("PDF 모드로 바꾸기"), "Alt+1", tr("PDF·사진 모드 ('사진 보기' 를 켰을 때만)"))),   # 261211-94: 종전 '보기 종류'
            ("mode_photo",    (tr("사진 모드(PolyPix)로 바꾸기"), "Alt+2", tr("PDF·사진 모드 ('사진 보기' 를 켰을 때만)"))),
            ("crop",          (tr("크롭"), "Ctrl+Shift+X", tr("쪽 편집"))),
            ("new_page",      (tr("새 페이지 넣기"), "Ctrl+Enter", tr("쪽 편집"))),
            ("add_bookmark",  (tr("책갈피 추가"), "Ctrl+B", tr("쪽 편집"))),
            ("hyperlink",     (tr("하이퍼링크 등록"), "Ctrl+K", tr("쪽 편집"))),
            ("ocr_read",      (tr("OCR 로 읽기"), "Ctrl+Alt+O", tr("도구"))),
            ("text_highlight", (tr("하이라이트"), "Ctrl+Alt+H", tr("도구"))),   # 261204-9(입력 SOT §3.2.3): Word·Acrobat — 토글
            ("settings",      (tr("환경설정"), "Ctrl+,", tr("도구"))),       # 261107-12(디자인 SOT §2.14): VS Code·Chrome 관례
            ("capture",       (tr("화면 캡처"), "Ctrl+Shift+S", tr("캡처·저장"))),
            # 261021-5(사용자 결정): Ctrl+S 는 파일 저장 — 옛 설정 값은 settings_store v12 가 옮긴다
            ("save_shots_pdf", (tr("캡처 PDF 저장"), "Ctrl+Alt+S", tr("캡처·저장"))),
            ("clipboard_save", (tr("클립보드로 복사"), "Ctrl+Alt+C", tr("캡처·저장"))),   # 261107-4: Ctrl+Shift+C 는 경로 복사(설정 v13 이 옮긴다)
            ("draw_pen_1",    (tr("선 1 선택"), "Ctrl+Shift+1", tr("선긋기(편집모드)"))),
            ("draw_pen_2",    (tr("선 2 선택"), "Ctrl+Shift+2", tr("선긋기(편집모드)"))),
            ("draw_pen_3",    (tr("선 3 선택"), "Ctrl+Shift+3", tr("선긋기(편집모드)"))),
            ("draw_pen_4",    (tr("선 4 선택"), "Ctrl+Shift+4", tr("선긋기(편집모드)"))),
            ("draw_pen_5",    (tr("선 5 선택"), "Ctrl+Shift+5", tr("선긋기(편집모드)"))),
            ("draw_mode",     (tr("선 종류 전환(직선/하이라이트/자유)"), "Ctrl+`", tr("선긋기(편집모드)"))),
            ("draw_erase_thin",  (tr("지우개(얇게)"), "Ctrl+E", tr("선긋기(편집모드)"))),
            ("draw_erase_thick", (tr("지우개(두껍게)"), "Ctrl+Shift+E", tr("선긋기(편집모드)"))),
            ("draw_clear",    (tr("현재 페이지 선 청소"), "Ctrl+Shift+Backspace", tr("선긋기(편집모드)"))),
            ("draw_pan",      (tr("손바닥(끌어서 화면 이동)"), "Ctrl+H", tr("보기"))),   # 261107-36 · 261112-6(입력 SOT §4.1): 두 모드 모두
            ("edit_undo",     (tr("되돌리기"), "Ctrl+Z", tr("편집모드"))),
            ("edit_redo",     (tr("다시실행"), "Ctrl+Y", tr("편집모드"))),
            ("command_find",  (tr("명령 찾기"), "Ctrl+Shift+P", tr("기타"))),   # 261211-213(입력 SOT §3.2.9): VS Code 관례
            ("help",          (tr("도움말(사용법)"), "F1", tr("기타"))),        # 261204-26: Word F1 — 검색 칸 안 F1 은 칸이 먼저
            ("quit",          (tr("종료"), "Ctrl+Q", tr("기타"))),
        ])
        from viewer import key_actions as _ka                # 261107-4(입력 SOT §3.2.3)
        targets = {
            "new_window": ("action", self._sc_act_new_window),
            "refresh": ("action", self._sc_act_refresh),
            "save": ("action", self._sc_act_save),
            "zoom_in": ("func", lambda: self._zoom_step(+1)),
            "zoom_out": ("func", lambda: self._zoom_step(-1)),
            "zoom_reset": ("func", lambda: self._zoom_step(0)),
            "rotate_left": ("func", lambda: _ka.rotate(self, -90)),     # 261107-26: 썸네일·사진 줄 포커스면 고른 쪽·사진
            "rotate_right": ("func", lambda: _ka.rotate(self, +90)),
            "open_folder": ("action", self._sc_act_open),
            "open_file": ("action", self._sc_act_open_file),
            # 261107-26(입력 SOT §3.2.3): 키는 포커스 따라(책갈피창 줄·사진·고른 쪽) — 탭 단추는 종전 그대로라 액션에서 떼어 창 단축키로
            "print": ("func", lambda: _ka.print_(self)),
            "merge": ("action", self._sc_act_merge),
            "quit": ("action", self._sc_act_quit),
            "present": ("action", self.act_present),
            "search_focus": ("func", self._focus_search),
            "goto_page": ("func", self._goto_page_focus),
            "nav_back": ("func", lambda: self._trail_key("view.back")),   # 261211-229(입력 SOT §3.2.8): 꺼진 액션에 건 키는 초점 칸으로 샌다
            "nav_forward": ("func", lambda: self._trail_key("view.forward")),
            "command_find": ("func", self.action_command_find),
            "close_file": ("func", self._close_active_file),       # 261204-26
            "help": ("func", self._show_usage),
            "next_match": ("func", self._global_next_match),
            "prev_match": ("func", self._global_prev_match),
            "option_menu": ("action", self._sc_act_option_menu),
            "capture": ("func", lambda: self._do_capture(self.main_view)),
            "save_shots_pdf": ("func", self.action_save_screenshot_pdf),
            "clipboard_save": ("func", self._on_clipboard_save),
            "rename_item": ("func", self._sc_rename_item),
            "bm_expand_all": ("func", lambda: self._sc_bm_expand_all(True)),      # 261115-8
            "bm_collapse_all": ("func", lambda: self._sc_bm_expand_all(False)),
            "view_single": ("func", lambda: self._view_key("single")),
            "toggle_split": ("func", lambda: self._view_key("split")),
            "view_note": ("func", lambda: self._view_key("note")),
            "view_text": ("func", lambda: self._view_key("text")),
            "view_study": ("func", lambda: self._view_key("study")),
            "view_search": ("func", lambda: self._view_key("search")),
            "view_shot": ("func", lambda: self._view_key("shot")),
            "view_law": ("func", lambda: self._view_key("law")),
            "view_kipo": ("func", lambda: self._view_key("kipo")),
            "view_kcsc": ("func", lambda: self._view_key("kcsc")),
            "draw_pen_1": ("func", lambda: self._draw_sc_pen(0)),
            "draw_pen_2": ("func", lambda: self._draw_sc_pen(1)),
            "draw_pen_3": ("func", lambda: self._draw_sc_pen(2)),
            "draw_pen_4": ("func", lambda: self._draw_sc_pen(3)),
            "draw_pen_5": ("func", lambda: self._draw_sc_pen(4)),
            "draw_mode": ("func", self._draw_sc_mode),
            "draw_erase_thin": ("func", lambda: self._draw_sc_erase(0)),
            "draw_erase_thick": ("func", lambda: self._draw_sc_erase(1)),
            "draw_clear": ("func", self._draw_sc_clear),
            "draw_pan": ("func", lambda: self.main_view and self.main_view._on_draw_pan()),   # 261112-6: 보기 모드에서도
            "edit_undo": ("func", self.action_edit_undo),          # 261012-7: 창 어디서나(편집 모드)
            "edit_redo": ("func", self.action_edit_redo),
            "settings": ("func", self.action_open_settings),
            "text_highlight": ("func", self._action_text_highlight),       # 261204-9(입력 SOT §3.2.3)
            "mode_pdf": ("func", lambda: self._photo_key_mode(False)),     # 261107-18
            "mode_photo": ("func", lambda: self._photo_key_mode(True)),
        }
        for _sid in ("save_as", "copy_path", "new_folder", "reveal", "info", "fav_add_file",
                     "crop", "new_page", "add_bookmark", "hyperlink", "ocr_read"):
            targets[_sid] = ("func", (lambda f=getattr(_ka, _sid): f(self)))
        self._sc_objs = {}
        overrides = (getattr(self, "_prefs", {}) or {}).get("shortcuts", {})
        for sid, (label, default, group) in self._sc_defs.items():
            seq = QKeySequence(overrides.get(sid, default))
            kind, ref = targets[sid]
            if kind == "action":
                ref.setShortcut(seq)
                self._sc_objs[sid] = ("action", ref)
            else:
                sh = QShortcut(self)
                sh.setKeys(self._sc_with_alt(sid, seq))
                sh.activated.connect(ref)
                self._sc_objs[sid] = ("shortcut", sh)
        self._refresh_menu_key_hints()           # 261017-1(디자인 SOT §2.9.2)
        self._refresh_zoom_tips()
        self._refresh_hl_key_hint()          # 261204-9
        self._note_key_enable()              # 261211-70: 노트 끔이면 Ctrl+3 끔

    # 261021-5(입력 SOT §3.2): 기본 Ctrl++ 는 Shift 없이 누른 Ctrl+= 도 받는다(크롬과 같이) — 사용자가 바꾼 키에는 붙이지 않는다
    # 261204-26(입력 SOT §3.2.6): 책갈피 추가 Ctrl+B 에 Word 의 Ctrl+Shift+F5 도 — 기본 키일 때만, 다른 id 가 그 키를 쓰면 붙이지 않는다
    _SC_ALT_KEYS = {"zoom_in": ("Ctrl++", "Ctrl+="), "add_bookmark": ("Ctrl+B", "Ctrl+Shift+F5")}

    def _sc_with_alt(self, sid, seq) -> list:
        ks = QKeySequence(seq)
        alt = self._SC_ALT_KEYS.get(sid)
        if alt and not ks.isEmpty() and ks == QKeySequence(alt[0]) and not self._sc_key_taken(sid, alt[1]):
            return [ks, QKeySequence(alt[1])]
        # 261107-4(입력 SOT §3.2.3): Qt 의 'Enter' 는 숫자판 키 — 본 키(Return)도 같이 듣는다(표기는 Enter 그대로)
        txt = ks.toString()
        if txt.endswith("+Enter") or txt == "Enter":
            return [ks, QKeySequence(txt[:-len("Enter")] + "Return")]
        return [ks]

    def _sc_key_taken(self, sid, key) -> bool:
        """261204-26: 다른 id 의 지금 키가 `key` 인가 — 두 번째 키를 붙여 같은 누름에 단축키 둘(둘 다 먹통)이 걸리지 않게."""
        ov = ((getattr(self, "_prefs", None) or {}).get("shortcuts", {}) or {})
        want = QKeySequence(key)
        for other, meta in getattr(self, "_sc_defs", {}).items():
            if other != sid and QKeySequence(ov.get(other, meta[1])) == want:
                return True
        return False

    def _close_active_file(self) -> bool:
        """261204-26(입력 SOT §3.2.6, Word Ctrl+W): 활성 본문 창의 파일을 닫는다 — 창·폴더·책갈피창 목록은 남는다.
        편집 모드에 **저장 안 한 변경**이 있으면 닫지 않고 알린다(종료 때 묻는 것과 같은 판정 `_edit_unsaved`). 빈 본문이면 아무 일 없음(False)."""
        mv = self.main_view
        if mv is None or (getattr(mv, "_doc", None) is None and not getattr(mv, "_is_image", False)):
            return False
        parts = self._edit_unsaved_parts()
        here = os.path.normcase(str(mv.current_file() or ""))
        parts["pages"] = [p for p in parts.get("pages") or [] if os.path.normcase(p) == here]   # 261211-214: 옆 창의 쪽 편집은 남는다
        if any(parts.values()):
            self.status.showMessage(tr("저장하지 않은 편집이 있어 파일을 닫지 않습니다 — [저장] 하거나 취소한 뒤 닫으세요."), 6000)
            return False
        f = mv.current_file()
        mv.close_document()
        try:
            th = getattr(self.page_thumbs, "_doc", None)
            if f is not None and th is not None and str(getattr(th, "path", "")) == str(f):
                self.page_thumbs.clear_document()
        except Exception:
            pass
        if self._active_pane == 0:
            self._current_main = None
        self.status.showMessage(tr("파일을 닫았습니다: {name}").format(name=Path(str(f)).name if f else ""), 4000)
        return True

    def _sc_rename_item(self):
        """261019-1(사용자 지시): 이름 변경 단축키(기본 F2) — **포커스가 책갈피창 목록에 있을 때만**,
        우클릭 '파일·책갈피 이름 변경' 과 같은 일(지금 행). 다른 곳에서는 아무 일도 하지 않는다."""
        fw = QApplication.focusWidget()
        for bt in (getattr(self, "bookmark_tree", None), getattr(self, "bookmark_tree_right", None)):
            tw = getattr(bt, "tree", None)
            if tw is not None and fw is not None and (fw is tw or tw.isAncestorOf(fw)):
                bt._edit_item(tw.currentItem())
                return
        from viewer import key_actions as _ka                # 261107-4(입력 SOT §3.2.3): 사진 썸네일 줄·사진 본문에서도
        _ka.rename(self)

    def _sc_bm_expand_all(self, on: bool) -> None:
        """261115-8(입력 SOT §3.2.4): 책갈피 모두 펼치기/접기 키 — 포커스가 있는 책갈피창(없으면 위 창)의
        우클릭 항목과 같은 토글. 사진 모드(책갈피 없음)면 아무 일도 하지 않는다."""
        bt = self._focused_bm_tree()
        if bt is None or bt._photo_on():
            return
        bt.toggle_expand_all(on)

    # 260611-3: 선긋기 단축키 — 편집모드의 활성 메인뷰에 적용
    def _draw_sc_pen(self, idx):
        if self._in_edit() and not self._video_no_edit():
            mv = self.main_view
            if mv:
                mv._on_draw_pen(idx)

    def _draw_sc_mode(self):
        if self._in_edit() and self.main_view and not self._video_no_edit():
            self.main_view._cycle_draw_mode()

    def _draw_sc_erase(self, k):
        if self._in_edit() and self.main_view and not self._video_no_edit():
            self.main_view._on_draw_erase(k)

    def _draw_sc_clear(self):
        if self._in_edit() and self.main_view and not self._video_no_edit():
            self.main_view.clear_page_drawings()

    def _apply_shortcuts(self, overrides: dict):
        for sid, (label, default, group) in self._sc_defs.items():
            ks = QKeySequence(overrides.get(sid, default))
            kind, obj = self._sc_objs.get(sid, (None, None))
            if kind == "action":
                obj.setShortcut(ks)
            elif kind == "shortcut":
                obj.setKeys(self._sc_with_alt(sid, ks))
        self._refresh_menu_key_hints()
        self._refresh_zoom_tips()
        self._refresh_hl_key_hint()

    def _refresh_hl_key_hint(self) -> None:
        """261204-9(텍스트 창 SOT §6.1): 텍스트 창 하이라이트 단추 풍선 끝 키캡·우클릭 메뉴 키 칸 = 단축키 `text_highlight` 의 지금 키."""
        tp = getattr(self, "text_panel", None)
        if tp is None or not hasattr(tp, "btn_hl"):
            return
        from viewer.widgets import key_hints as _kh
        _kh.bind(tp.btn_hl, "text_highlight")
        tp.set_hl_key(self._sc_key("text_highlight"))

    # ===== 261017-1(디자인 SOT §2.9.2, 사용자 지시): 메뉴 오른쪽 칸에 단축키 =====
    def _sc_key(self, sid) -> str:
        """단축키 설정(`_sc_defs` + 사용자 바꿈)의 지금 키 — 화면 표기. 없으면 ''."""
        d = getattr(self, "_sc_defs", {}).get(sid)
        if not d:
            return ""
        seq = ((getattr(self, "_prefs", None) or {}).get("shortcuts", {}) or {}).get(sid, d[1])
        return QKeySequence(seq).toString(QKeySequence.SequenceFormat.NativeText)

    def _kt(self, text: str, key: str) -> str:
        """메뉴 항목 글 + 오른쪽 단축키 칸(`\\t`). `key` 는 단축키 id(설정을 따른다) 또는 고정 키('Del'·'Ctrl+C').
        **그 키가 같은 일을 할 때만** 부른다(디자인 SOT §2.9.2)."""
        k = self._sc_key(key) if key in getattr(self, "_sc_defs", {}) else (key or "")
        return text + "\t" + k if k else text

    def _view_key(self, vid: str) -> None:
        """261025-1(입력 SOT §3.2.1): 보기 탭 키 = 그 단추. 숨겨졌거나 꺼진 단추(한국 전용·키 게이팅)면 아무 일도 하지 않는다."""
        a = (getattr(self, "_view_acts", {}) or {}).get(vid)
        if a is not None and a.isVisible() and a.isEnabled():
            a.trigger()

    _VIEW_KEY_IDS = (("single", "view_single"), ("split", "toggle_split"), ("note", "view_note"), ("text", "view_text"),
                     ("study", "view_study"), ("search", "view_search"), ("shot", "view_shot"),
                     ("law", "view_law"), ("kipo", "view_kipo"), ("kcsc", "view_kcsc"), ("present", "present"))

    def _refresh_menu_key_hints(self) -> None:
        """메뉴 막대에서 단축키가 다른 곳(창·QShortcut)에 걸린 항목 — Qt 가 저절로 보이지 않는 것만.
        261025-1: 보기 탭 키는 항목마다 하는 일이 하나라(입력 SOT §3.2.1) 늘 그 항목에 보인다."""
        va = getattr(self, "_view_acts", {}) or {}
        a = getattr(self, "_sc_act_print", None)          # 261107-26: 인쇄 키는 창 단축키(포커스 따라) — 파일 탭 항목에 키 칸
        if a is not None:
            base = a.property("base_text") or a.text().split("	")[0]
            a.setProperty("base_text", base)
            a.setText(self._kt(base, "print"))
        for vid, sid in self._VIEW_KEY_IDS:
            a = va.get(vid)
            if a is None:
                continue
            base = a.property("base_text") or a.text().split("\t")[0]
            a.setProperty("base_text", base)
            a.setText(self._kt(base, sid) if sid else base)

    def _draw_pen_keys(self):
        """260611-3: 발표창에 넘길 펜1~5 단축키(본문과 동일 키 공유)."""
        ov = (self._prefs or {}).get("shortcuts", {})
        out = []
        for i in range(5):
            sid = f"draw_pen_{i+1}"
            d = self._sc_defs.get(sid)
            out.append(ov.get(sid, d[1] if d else ""))
        return out

    def _edit_shortcuts(self, parent=None):
        """단축키 설정 — 261107-12(디자인 SOT §2.14): 환경설정 '고급 › 단축키' 쪽으로 연다."""
        return self.open_settings(page="shortcuts", parent=parent)

    # ===== 261021-5(입력 SOT §3.2, 사용자 지시·결정): 크롬식 창 단축키 =====================
    def action_new_window(self, _checked=False):
        """Ctrl+N — PolyPDF 를 하나 더 띄운다. 261128-16(책갈피창·저장 SOT §4.9.5, 사용자 지시·결정): 본문에 파일이 있으면
        그 파일(2단이면 활성 창)·쪽·맞춤·폴더 목록을 새 창에, 사진 모드면 사진 모드 새 창. 비었으면 종전대로 인자 없이."""
        from viewer import new_window
        if not new_window.launch(self._nw_args_current()):
            QMessageBox.warning(self, tr("새 창"), tr("새 창을 열지 못했습니다."))
            return
        cur = self.main_view.current_file() if self.main_view else None
        if cur and self._on_instance_request("query", str(cur)).get("dirty"):
            self.status.showMessage(tr("저장하지 않은 편집은 새 창에 없습니다 — 새 창은 저장된 파일을 엽니다."), 6000)

    def _nw_args_current(self) -> list:
        """[새 창] 명령줄 — 지금 활성 창의 파일·쪽·맞춤과 그 창 책갈피창의 보기 기준 폴더(§4.9.4)."""
        from viewer import new_window
        mv = self.main_view
        cur = mv.current_file() if mv else None
        tree = (self.bookmark_tree_right if getattr(self, "_split_on", False) and self._active_pane == 1
                else self.bookmark_tree)
        try:
            folder = tree.view_base()
        except Exception:
            folder = None
        photo = bool(getattr(self, "_photo_mode", False))
        if not cur:
            return new_window.build_args(folder=folder, photo=True) if (photo and folder) else []
        if not str(cur).lower().endswith(".pdf"):            # 사진(사진 모드·섞은 2단의 사진 칸) — 기본 사진 앱으로 연 것과 같은 길
            return new_window.build_args(file=cur, photo=True)
        fit = getattr(mv, "_fit_mode", None)
        scale = getattr(mv, "_zoom", None) if fit == getattr(mv, "FIT_NONE", "none") else None
        if folder and not Path(str(cur)).resolve().is_relative_to(Path(str(folder)).resolve()):
            folder = None                                    # 목록 밖 파일(검색 결과 등) — 그 파일만
        return new_window.build_args(file=cur, folder=folder, page=int(mv.current_page() or 0), fit=fit, scale=scale)

    def _nw_shift(self) -> bool:
        """폴더 열기·파일 열기를 Shift 와 함께 눌렀나 — 새 창으로(§4.9.5)."""
        return bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)

    def _nw_launch_or_here(self, args, here) -> None:
        """Shift+열기 — 새 창으로 띄우고, 못 띄우면 이 창에서 연다(고른 것을 잃지 않게)."""
        from viewer import new_window
        if not new_window.launch(args):
            here()

    def _nw_open(self, opts, pdfs, photos) -> None:
        """`--new-window` 로 뜬 창(main.py) — 폴더·파일·쪽·맞춤을 연다(§4.9.5)."""
        folder = Path(opts["folder"]) if opts.get("folder") else None
        if opts.get("photo"):
            if photos:
                self._photo_open_arg(photos[0])
                return
            if folder is not None:
                if self._photo_enabled() and not self._photo_mode:
                    self._photo_forced_pdf = False
                    self._set_photo_mode(True, load_last=False)
                self.open_folder(folder)
            elif self._photo_enabled() and not self._photo_mode:   # 261211-95(사진 SOT §4.1): 모드만 — 사진 모드의 마지막 폴더
                self._photo_forced_pdf = False
                self._set_photo_mode(True)
            return
        f = Path(pdfs[0]) if pdfs else None
        page = opts.get("page")                      # None = 쪽을 넘기지 않음(Shift+열기) → 지난번 본 쪽(열람 이력 SOT §3, 261205-77)
        page = None if page is None else int(page)
        then = lambda: self._nw_apply_view(opts)
        if f is not None and folder is not None:
            self.open_folder(folder)
            self._load_main(HistoryItem(str(f), int(page or 0), "", "bookmark", resume=page is None), then=then)
        elif f is not None and len(pdfs) > 1:
            self.open_pdfs(pdfs)                     # 261201-33(§4.7.14): 복사·이동한 파일들만의 파일 모드 목록, 첫 파일이 본문
            then()
        elif f is not None:
            self.open_pdf(f, page=page, then=then)
        elif folder is not None:
            self.open_folder(folder)

    def _nw_apply_view(self, opts) -> None:
        """새 창은 1단 + 넘겨받은 맞춤(직접 배율이면 그 배율)."""
        try:
            self._vm_single()
        except Exception:
            pass
        mv = self.main_view
        fit = opts.get("fit")
        if mv is None or not fit:
            return
        if fit == mv.FIT_NONE and opts.get("scale"):
            mv._zoom_by(float(opts["scale"]) / max(0.01, float(mv._zoom or 1.0)))
        elif fit != mv.FIT_NONE:
            mv.set_fit_mode(fit)

    def _focused_bm_tree(self):
        """포커스가 있는 책갈피창(아래 창이 보이고 그 안에 포커스가 있으면 아래, 아니면 위) — 저장·새로고침이 함께 쓴다."""
        fw = QApplication.focusWidget()
        bt, br = self.bookmark_tree, self.bookmark_tree_right
        if fw is not None and br.isVisible() and (fw is br or br.isAncestorOf(fw)):
            return br
        return bt

    def action_refresh(self):
        """Ctrl+R — 포커스가 있는 책갈피창(없으면 위 창)의 🔄 와 같은 일(사용자 결정)."""
        self._focused_bm_tree().refresh()

    def action_save(self):
        """Ctrl+S·파일 탭 '저장' — 포커스가 있는 책갈피창(없으면 위 창)의 💾 와 같은 일.
        261024-5(SOT 점검): 종전에는 늘 위 창을 저장해, 2단에서 아래 창 파일을 고치고 Ctrl+S 를 누르면 위 창 파일이 저장됐다."""
        self._focused_bm_tree()._op_save()

    def _zoom_kind_of(self, w):
        """위젯 → ('main'|'thumb'|'bookmark'|'text'|'note', 그 창) — 확대·축소 대상이 아니면 None."""
        note = getattr(getattr(self, "_notes_ctl", None), "pane", None)     # 261211-77(입력 SOT §3.2): 노트창 = 보기 배율
        while w is not None:
            if note is not None and w is note:
                return ("note", w)
            if any(w is mv for mv in self._mv):
                return ("main", w)
            if w is self.page_thumbs:
                return ("thumb", w)
            if w is self.bookmark_tree or w is self.bookmark_tree_right:
                return ("bookmark", w)
            if w is self.text_panel:
                return ("text", w)
            w = w.parentWidget()
        return None

    def _on_focus_for_zoom(self, _old, new):
        t = self._zoom_kind_of(new)
        if t is not None:
            self._zoom_last = t

    def _zoom_target(self):
        """확대·축소 대상 = 포커스가 있는 창, 아니면 마지막으로 포커스가 있던 대상 창, 그것도 없으면 지금 본문."""
        t = self._zoom_kind_of(QApplication.focusWidget())
        if t is None:
            t = getattr(self, "_zoom_last", None)
        return t or ("main", self.main_view)

    def _zoom_step(self, direction: int) -> None:
        """+1 확대 / -1 축소 / 0 기본 크기 — 대상은 `_zoom_target`. 본문 말고는 설정 `view_scales` 에 기억."""
        from viewer import view_scale
        kind, w = self._zoom_target()
        if kind == "main":
            if direction > 0:
                w._zoom_by(view_scale.VIEW_SCALE_STEP)
            elif direction < 0:
                w._zoom_by(1 / view_scale.VIEW_SCALE_STEP)
            else:
                w.zoom_reset()
            return
        vs = dict(self._prefs.get("view_scales") or {})
        vs[kind] = view_scale.step(vs.get(kind, 1.0), direction)
        self._prefs["view_scales"] = vs
        self._apply_view_scale(kind, vs[kind])

    def _apply_view_scale(self, kind: str, s) -> None:
        if kind == "thumb":
            self.page_thumbs.set_thumb_scale(s)
        elif kind == "bookmark":
            for bt in (self.bookmark_tree, self.bookmark_tree_right):
                bt.set_font_scale(s)
        elif kind == "text":
            self.text_panel.set_view_scale(s)
        elif kind == "note":                         # 261211-77(입력 SOT §3.2·노트 SOT §5.1): 노트 글 보기 배율 — 저장 HTML 그대로
            pane = getattr(getattr(self, "_notes_ctl", None), "pane", None)
            if pane is not None:
                pane.editor.set_view_zoom(s)

    def _note_zoom_wheel(self, dy) -> None:
        """노트 편집기 안 Ctrl+휠 — 휠 한 칸 = 한 걸음(`_zoom_step` 의 노트창 대상과 같은 배율·기억)."""
        pane = getattr(getattr(self, "_notes_ctl", None), "pane", None)
        if pane is not None:
            self._zoom_last = ("note", pane)
            self._zoom_step(1 if dy > 0 else -1)

    def note_status(self, text: str) -> None:
        """261211-78(노트 SOT §5.3, 사용자 지시): 노트창이 한 일 — 창 왼쪽 아래 상태 줄(앱의 다른 알림과 같은 `status.showMessage`)."""
        from viewer.notes.pane import NotePane
        self.status.showMessage(str(text), NotePane.STATUS_MS)

    def open_in_photo_mode(self, path: str) -> bool:
        """261211-79(노트 SOT §9.7, 사용자 결정): 관련자료의 사진 — 사진 모드(PolyPix)로 그 폴더를 열고 그 사진을 고른다.
        기본 사진 앱으로 두 번 누른 사진과 같은 길(`_photo_open_arg`, 사진 보기 SOT §4.45)."""
        return bool(self._photo_open_arg(str(path)))

    def open_in_right_pane(self, path: str) -> None:
        """261211-77(노트 SOT §11.4): 내보낸 PDF 를 2창(오른쪽 창)에 — 2단을 켜고 오른쪽 창에 연다."""
        if not path or not Path(path).exists():
            return
        if not self.act_split.isChecked():
            self.act_split.setChecked(True)          # → _toggle_split(True)
        self._on_bookmark_activated_right(str(path), 0)

    def _apply_view_scales(self) -> None:
        """설정 `view_scales` 를 모두 넣는다(시작 때) — 없는 종류는 기본 크기."""
        from viewer import view_scale
        vs = self._prefs.get("view_scales") or {}
        for kind in view_scale.KINDS:
            self._apply_view_scale(kind, vs.get(kind, 1.0))

    def _build_zoom_buttons(self) -> None:
        """창 아래 오른쪽(상태 막대 끝) + 0 − 단추(사용자 결정, 디자인 SOT §2.9.2) — 포커스를 받지 않아 대상 창의 포커스를 지킨다."""
        from PyQt6.QtWidgets import QToolButton as _TB, QComboBox as _QCB
        from viewer.widgets.icons import CornerArrowComboBox
        from viewer.widgets.main_view import MainView as _MV
        # 261031-11(사용자 지시, 디자인 SOT §2.9.2): 본문 툴바의 맞춤 콤보를 여기(+ 0 − 왼쪽)로 — 본화면(활성 창)에만 작용.
        self.cmb_fit = CornerArrowComboBox(self.status)
        for _k in _MV.FIT_ORDER:                 # 261008: 보이는 글자 + 내부 키(다국어 SOT §5)
            self.cmb_fit.addItem(tr(_MV.FIT_LABELS[_k]), _k)
        self.cmb_fit.setSizeAdjustPolicy(_QCB.SizeAdjustPolicy.AdjustToContents)
        self.cmb_fit.compact = True              # 261105-26(사용자 지시): 폭 = 가장 긴 항목 글에 맞춘 최소
        self.cmb_fit.setMaximumWidth(90)
        self.cmb_fit.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # 포커스 창(+ 0 − 대상)을 빼앗지 않는다
        self.cmb_fit.setToolTip(tr("본화면 맞춤 — 쪽·2장·폭·수동(2단이면 활성 창)"))
        self.cmb_fit.currentIndexChanged.connect(          # 261105-16: 사진 모드 '원래 크기' 는 `_fit_combo_pick` 이 가른다
            lambda _i: self._fit_combo_pick(self.cmb_fit.currentData()))
        self.status.addPermanentWidget(self.cmb_fit)
        for _mv in self._mv:
            _mv.fitShown.connect(lambda _m, v=_mv: v is self.main_view and self._sync_fit_combo())
        self._zoom_last = None
        self._zoom_btns = []
        from viewer.widgets.icons import set_button_icon as _sbi
        # 261205-3(디자인 SOT §2.25 R2): 종전 글자 `+ 0 −` → 그린 그림(테마 다시 칠함, R5), 이름은 툴팁(`_refresh_zoom_tips`)
        for icon, d in (("zoom_in", +1), ("zoom_reset", 0), ("zoom_out", -1)):
            b = _TB(self.status)
            b.setIconSize(__import__("PyQt6.QtCore", fromlist=["QSize"]).QSize(14, 14))   # 단추 높이 22 에서 위아래 여백 ICON_MARGIN(디자인 SOT §4.6)
            b.setMinimumHeight(22)
            _sbi(b, icon)
            b.setObjectName("zoom_btn_" + icon)
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setMinimumWidth(22)
            b.clicked.connect(lambda _=False, dd=d: self._zoom_step(dd))
            self.status.addPermanentWidget(b)
            self._zoom_btns.append(b)
        QApplication.instance().focusChanged.connect(self._on_focus_for_zoom)
        self._photo_fit_combo(getattr(self, "_photo_mode", False))   # 사진 모드로 시작했으면 '원래 크기'(261105-16 — 모드 복원이 콤보보다 먼저)

    def _sync_fit_combo(self) -> None:
        """261031-11: 창 아래 맞춤 콤보 = 활성 창이 보이는 맞춤(신호 없이)."""
        cmb = getattr(self, "cmb_fit", None)
        if cmb is None:
            return
        i = cmb.findData(self.main_view.shown_fit())
        if i >= 0 and i != cmb.currentIndex():
            cmb.blockSignals(True)
            cmb.setCurrentIndex(i)
            cmb.blockSignals(False)

    def _refresh_zoom_tips(self) -> None:
        """단추 툴팁 = 이름 + 지금 키 — 261201-1 부터 키는 툴팁이 뜰 때 키캡으로(`key_hints`, 디자인 SOT §2.9.2)."""
        from viewer.widgets import key_hints as _kh
        names = ((tr("확대"), "zoom_in"), (tr("원래 크기"), "zoom_reset"), (tr("축소"), "zoom_out"))   # 261205-3(§2.25 R2): 그림 단추 이름
        for b, (name, sid) in zip(getattr(self, "_zoom_btns", []), names):
            b.setToolTip(name + "\n" + tr("포커스가 있는 창(본문·썸네일·책갈피창·텍스트 창)에 적용합니다"))
            _kh.bind(b, sid)
        for mv in getattr(self, "_mv", []) or []:            # 261204-18(디자인 SOT §2.20): 쪽 번호 칸 툴팁 끝에 Ctrl+G 키캡
            sp = getattr(getattr(mv, "page_nav", None), "spin", None)
            if sp is not None:
                sp.setToolTip(tr("쪽 번호 — 쓰고 Enter 로 그 쪽"))
                _kh.bind(sp, "goto_page")
        self._refresh_shot_pdf_tip()

    def _refresh_shot_pdf_tip(self) -> None:
        """261115-21(스크린샷 SOT §7): [💾 PDF 저장] 툴팁 = 이름 + 지금 키 — 종전 '(Ctrl+S)' 고정 글자는 옛 키였다."""
        b = getattr(self, "btn_save_pdf", None)
        if b is None:
            return
        from viewer.widgets import key_hints as _kh          # 261201-1: 키는 툴팁 끝 키캡(디자인 SOT §2.9.2)
        b.setToolTip(tr("캡처 전체를 PDF로"))
        _kh.bind(b, "save_shots_pdf")

    # 261107-14(마스터 §14.10) 기본 PDF 앱 — 261114-7 부터 사진과 한 함수 `PhotoMixin._register_default_apps`(사진 보기 SOT §4.45)

    # ===== 260611-3(6): 화면 캡처 전역 단축키 ============================
    def _capture_key(self) -> str:
        ov = (self._prefs or {}).get("shortcuts", {})
        d = self._sc_defs.get("capture")
        return ov.get("capture", d[1] if d else "Ctrl+Shift+S")

    def _setup_global_capture(self):
        if getattr(self, "_global_hotkey", None) is not None:
            return
        try:
            from viewer.global_hotkey import GlobalHotkey
            self._global_hotkey = GlobalHotkey(int(self.winId()), 0xB001,
                                               self._on_global_capture)
            QApplication.instance().installNativeEventFilter(self._global_hotkey)
        except Exception:
            self._global_hotkey = None

    def _refresh_global_capture_hotkey(self, notify: bool = False):
        """capture_global 토글/키 변경 시 전역 핫키 등록·해제 + 인앱 단축키 중복 방지.
        notify=True 면 등록 성공/실패를 상태바·메시지로 알림(설정 변경 직후)."""
        self._setup_global_capture()
        hk = getattr(self, "_global_hotkey", None)
        kind, obj = self._sc_objs.get("capture", (None, None))
        if self._prefs.get("capture_global") and hk is not None:
            ok = hk.register(self._capture_key())
            if ok and kind == "shortcut":
                obj.setKey(QKeySequence())          # 인앱 단축키 비활성(전역 핸들러가 전담)
            if not ok and kind == "shortcut":
                obj.setKey(QKeySequence(self._capture_key()))   # 실패 시 인앱은 유지
            if notify:
                key = self._capture_key()
                if ok:
                    self.status.showMessage(
                        tr('전역 화면캡처 단축키 등록됨: {key} (다른 프로그램 위에서도 작동)').format(key=key), 5000)
                else:
                    QMessageBox.warning(
                        self, tr("전역 단축키 등록 실패"),
                        tr("'{key}' 를 전역 단축키로 등록하지 못했습니다.\n다른 프로그램이 같은 조합을 이미 사용 중일 수 있습니다.\n단축키 설정에서 '화면 캡처' 키를 다른 조합으로 바꿔 다시 시도하세요.").format(key=key))
        else:
            if hk is not None:
                hk.unregister()
            if kind == "shortcut":
                obj.setKey(QKeySequence(self._capture_key()))
            if notify:
                self.status.showMessage(tr("전역 화면캡처 단축키 해제됨(앱 활성 시에만 작동)"), 4000)

    def _foreground_is_self(self) -> bool:
        try:
            import ctypes
            fg = int(ctypes.windll.user32.GetForegroundWindow())
            return fg in (int(self.winId()), int(self.window().winId()))
        except Exception:
            return False

    def _cursor_in_viewer(self) -> bool:
        try:
            from PyQt6.QtGui import QCursor
            p = QCursor.pos()
            for mv in self._mv:
                vp = mv.view.viewport()
                if not vp.isVisible():
                    continue
                tl = vp.mapToGlobal(vp.rect().topLeft())
                br = vp.mapToGlobal(vp.rect().bottomRight())
                if tl.x() <= p.x() <= br.x() and tl.y() <= p.y() <= br.y():
                    return True
            return False
        except Exception:
            return False

    def _on_global_capture(self):
        """전역 핫키 발화 — 본 프로그램이 활성+커서가 뷰어 내부면 기존 방식,
        아니면 보이는 화면을 전역 캡처해 스크린샷 목록에 저장(설정 무시)."""
        # 260611-13: 한 번의 키 입력이 (드물게) 중복 처리돼 2장 저장되던 문제 → 250ms 디바운스
        try:
            from PyQt6.QtCore import QDateTime
            now = QDateTime.currentMSecsSinceEpoch()
            if now - getattr(self, "_last_gcap_ms", 0) < 250:
                return
            self._last_gcap_ms = now
        except Exception:
            pass
        try:
            if self._foreground_is_self() and self._cursor_in_viewer():
                self._do_capture(self.main_view)
                return
            # 260611-14: 전역 캡처도 PolyPDF 의 '캡처 모드'(전체/지정/사용자크기)를 반영.
            #   화면 전체 위에서 동작(RegionCaptureOverlay 는 화면을 잡아 선택/고정 박스 지원).
            #   크기는 항상 보이는 크기로 저장.
            pm = None
            mode = getattr(self, "_cap_mode", "full")
            copy = getattr(self, "_cap_copy", "visible")   # 260611-15: 기존 화질 선택도 반영
            if mode == "scroll":                           # 261115-14(스크린샷 SOT §3.2): 저장·스트립·클립보드는 그 길이
                self._capture_scroll(None)
                return
            if mode == "region":
                from viewer.widgets.region_capture import RegionCaptureOverlay
                _ov = RegionCaptureOverlay(mode="region", copy_mode=copy, parent=self,
                                           last_region=getattr(self, "_cap_last_region", None))
                pm = _ov.grab()
                if _ov.region_out:
                    self._cap_last_region = _ov.region_out
            elif isinstance(mode, str) and mode.startswith("user"):
                from viewer.widgets.region_capture import RegionCaptureOverlay
                try:
                    i = int(mode[4:]); sz = self._cap_sizes[i]
                    fixed = (int(sz["w"]), int(sz["h"]))
                except Exception:
                    fixed = None
                pm = RegionCaptureOverlay(mode="fixed", fixed_size=fixed,
                                          copy_mode=copy, parent=self).grab()
            else:   # full — 보이는 화면 전체
                from PyQt6.QtGui import QCursor, QGuiApplication
                scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
                if scr is not None:
                    pm = scr.grabWindow(0)
            if pm is None or pm.isNull():
                return
            self._copy_image_to_clipboard(pm)
            saved = ss.save_screenshot(pm, source_name=tr("화면캡처.png"))
            self.shot_strip.add_item(str(saved), kind="image",
                                     label=Path(saved).stem, prepend=False)
            try:
                self._ensure_shots_visible()
            except Exception:
                pass
            self.status.showMessage(tr('전역 캡처 저장({mode}): {name}').format(mode=mode, name=Path(saved).name), 3000)
        except Exception:
            pass

    def _wire_signals(self):
        self.bookmark_tree.bookmarkActivated.connect(self._on_bookmark_activated)
        self.bookmark_tree.filterEmptied.connect(self._on_tree_filter_empty)     # 261107-9(검색 SOT §5.1)
        # 260618-22: 하단(우측) 책갈피 → 우측 창에 열기
        self.bookmark_tree_right.bookmarkActivated.connect(self._on_bookmark_activated_right)
        # 260901-2: 하단 트리의 파일 복사/이동도 같은 처리(인덱스·메인뷰 갱신)
        self.bookmark_tree_right.filesRelocated.connect(self._on_files_relocated)
        self.bookmark_tree_right.folderRelocated.connect(self._on_folder_relocated)
        self.bookmark_tree_right.filesCopied.connect(self._on_files_copied)   # 261105-8(§4.7.14)
        # 261008-1(§4.7.14): 아래 책갈피창의 이름 변경·삭제도 본문 핸들을 먼저 놓고 다시 연다
        self.bookmark_tree_right.releaseFileRequested.connect(self._on_release_file)
        self.bookmark_tree_right.fileOpCompleted.connect(self._on_file_op_completed)
        # 261017-15(§4.7.13): 아래 책갈피창의 책갈피 저장도 다시 연다(종전엔 연결이 없어 저장 뒤 본문이 비었다)
        self.bookmark_tree_right.bookmarksEdited.connect(
            lambda s, d: self._on_bookmarks_edited(s, d, bt=self.bookmark_tree_right))
        # 260618-25/27: 책갈피 우클릭 — 1단=‘2단 보기’, 2단=반대 창으로 복사
        self.bookmark_tree.set_pane_role(0)
        self.bookmark_tree_right.set_pane_role(1)
        self.bookmark_tree.splitViewRequested.connect(
            lambda want: self._on_split_view_requested(want, 0))
        self.bookmark_tree_right.splitViewRequested.connect(
            lambda want: self._on_split_view_requested(want, 1))
        self.bookmark_tree.copyPaneRequested.connect(
            lambda: self._on_copy_pane_requested(0))        # 상단(1창)→2창
        self.bookmark_tree_right.copyPaneRequested.connect(
            lambda: self._on_copy_pane_requested(1))        # 하단(2창)→1창
        # 260618-27: 외부 PDF/폴더를 상단(좌=1창)/하단(우=2창) 책갈피창에 드롭 → 해당 창에 등록.
        #   드롭 대상 창이 명확하므로 활성창 선택 없이 그 창으로 바로 연다.
        self.bookmark_tree.pathDropped.connect(lambda p: self._on_pane_path_drop(0, p))
        self.bookmark_tree_right.pathDropped.connect(lambda p: self._on_pane_path_drop(1, p))
        # 260915-5(§4.9.2): 놓은 것 전부 — PDF 는 그 창의 목록에 더하고, 폴더면 종전대로 폴더 열기
        self.bookmark_tree.pathsDropped.connect(lambda ps: self._on_paths_dropped(0, ps))
        self.bookmark_tree_right.pathsDropped.connect(lambda ps: self._on_paths_dropped(1, ps))
        self.page_thumbs.pageActivated.connect(      # 261211-207(입력 SOT §3.2.8): 누른 것만 보던 자리로(↑↓ 한 장은 넘김)
            lambda pg: self.main_view.go_to_page(pg) if getattr(self.page_thumbs, "by_step", False)
            else self.main_view.jump("thumb", lambda: self.main_view.go_to_page(pg)))
        # 260930-2(§4.7.12): 본문이 '아직 저장 전인 쪽' 을 그릴 수 있게 썸네일에게 묻는다.
        self.main_view.set_staged_resolver(self.page_thumbs.staged_source)
        self.page_thumbs.pageFilterChanged.connect(                # 260609-26
            lambda _=None: self._push_nav_filter())
        self.page_thumbs.pageOrderChanged.connect(self._on_thumb_order_changed)   # 260915-1(§4.7.7)
        # 260915-2(§4.7.8): 다른 PolyPDF 창과 '이 PDF 를 놓아 달라' 를 주고받는 통로
        try:
            from viewer.instance_link import InstanceLink
            self._instance_link = InstanceLink(self._on_instance_request, self)
        except Exception:
            self._instance_link = None
        self.page_thumbs.fileBoundaryRequested.connect(            # 260610-1
            lambda d: self._on_file_boundary(d, self._active_pane))
        self.page_thumbs.addBookmarkAtPage.connect(self._on_thumb_add_bookmark)
        self.page_thumbs.registerHyperlinkAtPage.connect(
            lambda pg: self._open_hyperlink_dialog(
                self.main_view.current_file() if self.main_view else None, int(pg)))
        self.page_thumbs.setPagesHidden.connect(self._set_pages_hidden)  # 260609-14(D5)
        self.page_thumbs.rotatePages.connect(self._rotate_pages)         # 260609-15(A1)
        self.page_thumbs.cropPagesRequested.connect(lambda pages: self._open_crop_dialog(pages=pages))  # 261010-7
        self.page_thumbs.uncropPagesRequested.connect(self._uncrop_pages)                               # 261010-7
        self.page_thumbs.printPagesRequested.connect(self._on_thumb_print_pages)        # 260616-21
        self.page_thumbs.screenshotPagesRequested.connect(self._on_thumb_screenshot_pages)
        # 260606-8: 두 메인 창의 시그널을 활성 창 기준으로 라우팅
        for _i, _mv in enumerate(self._mv):
            self._wire_pane_signals(_mv, _i)
            self._init_draw_config(_mv)          # 260609-22(J3): 선긋기 표시(뷰 모드도)
        self.study_panel.buildRequested.connect(self._action_build_study)
        # 260603: 선택(클릭/상하이동)→메인 강조, 읽기/편집/Word/본문강조
        self.study_panel.wordSelected.connect(self._on_study_word_activated)
        self.study_panel.speakRequested.connect(self._on_study_speak)
        self.study_panel.editRequested.connect(self._on_study_edit)
        self.study_panel.addTermRequested.connect(self._on_study_add_term)  # P5 ＋용어추가
        self.study_panel.userTermsRequested.connect(lambda: self._action_user_terms())  # 261107-34(§11.4) [사용자]
        self.study_panel.exportRequested.connect(self._on_study_export)
        self.study_panel.autoHighlightChanged.connect(self._on_study_auto_highlight)
        self.study_panel.playToggled.connect(self._on_study_autoread)
        # 260606: 표시 필터 / 선택단어 저장·삭제 / mp3
        self.study_panel.wordFilterChanged.connect(
            lambda: self._refresh_study_panel(self.main_view.current_page()))
        self.study_panel.markSelectedRequested.connect(self._on_study_mark_selected)
        self.study_panel.deleteWordRequested.connect(self._on_study_delete_word)
        self.study_panel.mp3Requested.connect(self._on_study_mp3)
        self.study_panel.fileDictRequested.connect(self._action_dict_file)     # 261107-17·-34 단어장 창 '사전'
        # 260606-3/5: 스크린샷이 모두 삭제되면 창 숨김
        # rowsRemoved=개별 삭제(takeItem), modelReset/clearedAll='전체 삭제'(list.clear())
        self.shot_strip.list.model().rowsRemoved.connect(
            lambda *_: self._hide_shots_if_empty())
        self.shot_strip.list.model().modelReset.connect(
            lambda *_: self._hide_shots_if_empty())
        self.shot_strip.clearedAll.connect(self._hide_shots_if_empty)
        # 260606-2: ↑/↓ 페이지 넘김, 빠르기·성우(본화면 공유)
        self.study_panel.crossPageRequested.connect(self._on_study_cross_page)
        self.study_panel.speedChanged.connect(self.read_aloud.set_rate)
        self.study_panel.voiceChanged.connect(
            lambda name: self.read_aloud.set_voice(name or None))
        # 260603/260606-8: 호버·클릭·페이지변경·매치위치·이미지스텝은 _wire_pane_signals 에서
        #                   양쪽 창에 대해 활성 창 기준으로 연결됨.
        # 단어장 창이 보이게 되면(탭 전환·오른쪽 창 열기) 현재 페이지 단어 1회 갱신,
        # 안 보이게 되면 본문 밑줄을 지운다(261103-4, 단어장 SOT §11.2)
        self.study_panel.shownChanged.connect(self._on_study_panel_shown)
        self.study_panel.levelsChanged.connect(self._on_study_levels_changed)
        # 260908-2: 텍스트 탭으로 오면 그때 뽑는다(안 볼 때는 뽑지 않는다 — 응답성 §4 ⑥)
        self.search_tabs.currentChanged.connect(lambda _i: self._reload_text_panel())
        self._wire_text_panel()

        self.search_bar.searchRequested.connect(self.action_search)
        self.search_bar.queryCleared.connect(lambda: self.main_view.set_query(""))
        # v1.6.2: 검색바 < > 는 검색결과 리스트 전체(파일 경계 넘어)를 순회
        self.search_bar.prevMatch.connect(self._global_prev_match)
        self.search_bar.nextMatch.connect(self._global_next_match)
        # M7: SearchBar 의 screenshot 시그널은 호환 보존
        self.search_bar.screenshotRequested.connect(self.action_screenshot)
        self.search_bar.screenshotPdfSaveRequested.connect(self.action_save_screenshot_pdf)
        # v1.6.1 F4: 즐겨찾기 추가 시그널
        self.search_bar.favoriteRequested.connect(self._add_current_search_favorite)
        self.search_bar.modeChanged.connect(self._on_search_mode_changed)   # 261014-18(검색창 SOT §4.1)
        self.search_bar.scopeChanged.connect(self._on_search_mode_changed)  # 261128-8(검색창 SOT §5.2): 범위를 바꿔도 다시 찾는다
        try:                                                 # 261128-8(§5.2): 책갈피창 정렬을 바꾸면 결과 파일 차례도 따라간다
            self.bookmark_tree._sort_combo.currentIndexChanged.connect(
                lambda _i: QTimer.singleShot(0, self._search_follow_order))
        except Exception:
            pass
        self.bookmark_tree.favoriteRequested.connect(self._add_current_folder_favorite)
        self.bookmark_tree.addFileFavoriteRequested.connect(self._add_file_favorite)  # ⑫
        # v1.6.18: 책갈피 편집 저장 완료 → 새 _edited.pdf 자동 로드
        self.bookmark_tree.bookmarksEdited.connect(self._on_bookmarks_edited)
        # 260611-18(A4): '저장' 버튼이 page_meta(개체/주석 등)도 디스크에 저장하도록 훅 주입
        # 261017-15(§4.7.13, 점검): 저장·파일 작업 훅은 **두 책갈피창 모두**에 — 종전엔 위 창에만 걸려 아래(2창) 창의 저장이
        #   메인에서 `os.replace` 로 무조건 `_edited` 를 만들고 다른 창 확인·꾸밈 저장·사본을 건너뛰었다(§4.7.5·§4.7.8·§4.7.14 우회)
        from viewer import pdf_mirror as _pm_own
        _pm_own.set_owner_check(self._mirror_owned)   # 261204-12(§4.7.16 '옆 파일 없이 옮긴 PDF'): 옆 파일이 모르는 PDF 는 레이어를 끄지 않는다
        for _bt in (self.bookmark_tree, self.bookmark_tree_right):
            _bt._file_op = lambda fn, label: self._file_op_bg(fn, label, tr("파일 작업"))   # 261014-4(§4.7.14): 이름 바꾸기·옮기기는 배경에서, 잠깐 잡혀 있으면 다시
            _bt.set_meta_hooks(lambda: bool(self._edit_dirty),
                               self._save_meta_from_button)
            _bt.set_study_hooks(self.study_commit_for, self.study_pending_for, self.study_discard_for)   # 261019-1·6
            _bt.set_ocr_layer_hook(self._ocr_layer_for_save)   # 261107-30(텍스트 창 SOT §5.4.1): [저장] 때 OCR 을 글자층에 넣을지
            # 260821/260822: 썸네일 페이지 편집을 💾 저장에 통합 + 저장 목적지(덮어쓰기/Shift=_edited)
            #   쪽 편집은 본문(활성 창) 파일일 때만 — 책갈피창이 `_is_main_file` 로 가른다
            _bt.set_page_edit_hooks(self._page_edits_dirty, self._page_edit_save,
                                    self._finalize_save)
            _bt._edited_toc = self._edited_toc_rows   # 261211-246(§4.7.13): 두 책갈피창 가운데 고친 창의 값
            _bt._after_save = self._mirror_to_pdf     # 261011-2(§4.7.16): 저장 뒤 다른 뷰어용 사본
            _bt._is_save_as = lambda: bool(getattr(self, "_force_save_as", False))
            # 260822: 폴더 모드 → 파일 모드 전환 시 대상 = 현재 본문 파일
            _bt.set_current_file_getter(
                lambda: (self.main_view.current_file() if self.main_view else None))
            _bt._flush_hook = self._flush_inputs           # 261211-216: [저장]·편집 모드 끄기 앞에 쓰던 양식 칸 확정
            _bt._page_edit_here = self._page_edit_here     # 261211-214(§4.7.33): 옆 창 파일의 [저장] — 보관한 쪽 편집까지
            if _bt is self.bookmark_tree:
                _bt._leave_guard = lambda folder: self._leave_edit_guard(folder, keep_doc=True)   # 261211-214(§4.7.33): 파일 ↔ 폴더 모드
            else:
                _bt._leave_guard = lambda folder: self._leave_right_guard()      # 261211-225
            # 261115-4(책갈피창·저장 SOT §4.7.24): 목록을 다시 만들면 **그 창** 본문 파일 줄을 다시 고른다
            _bt.set_shown_file_getter(lambda b=_bt: self._mv[getattr(b, "_pane_idx", 0)].current_file())
        # 260611-9: 편집 취소 → 숨김/회전/선긋기/하이퍼링크도 스냅샷으로 되돌리기
        self.bookmark_tree.editCancelled.connect(self._on_edit_cancelled)
        # 261128-13(편집 꾸밈 SOT §4.6.14): 편집 모드를 끌 때 버린 서식 체크박스 — 그 파일을 연 창은 다시 열어 파일 값으로
        self.bookmark_tree._form_discard_fn = self._reload_if_current
        # v1.6.20 K5: 메인 페이지로 책갈피 추가
        # 261019-3(마스터 §4.7.21, 사용자 지시): 두 책갈피창 모두 — 만든 책갈피는 **그 창**에, 같은 파일이면 다른 창도 따라간다
        for _bt in (self.bookmark_tree, self.bookmark_tree_right):
            _other = self.bookmark_tree_right if _bt is self.bookmark_tree else self.bookmark_tree
            _bt._peer_tree = _other
            _bt._moved_out = self._moved_out_of_list
            _bt.createBookmarksRequested.connect(
                lambda f, b=_bt: self.action_open_bookmarker(default_file=f, bt=b))
            _bt.createStudyBookmarksRequested.connect(
                lambda f, b=_bt: self._action_batch_ocr(file_path=f, bt=b))
            _bt.bookmarksChanged.connect(lambda p, b=_bt, o=_other: o.mirror_file_from(b, p))
            _bt.bookmarksReverted.connect(lambda o=_other: o.reload_mirrored())
        self.bookmark_tree.createStudyRequested.connect(self._on_create_study_requested)
        self.bookmark_tree.mergeFilesRequested.connect(self._on_merge_files)
        self.bookmark_tree.translateFileRequested.connect(self._action_translate_file)  # 260621-P0
        # 260930-2·261008-1(§4.7.13): 책갈피창 우클릭 저장 — 아래(2창) 책갈피창에서도 같게
        for _bt in (self.bookmark_tree, self.bookmark_tree_right):
            _bt.flattenFileRequested.connect(
                lambda f: self._action_save_decorated_pdf(file_path=f))
            _bt.saveAsFileRequested.connect(
                lambda f, b=_bt: self._action_save_as(bt=b, file_path=f))
        self.bookmark_tree.editGlossaryRequested.connect(self._action_edit_glossary)  # 260623
        # 261014-11(형식 변환 SOT §2.1): 책갈피창 우클릭 '변환...'(261016-1 → 261025-5, 여러 파일이면 일괄) · 썸네일 '선택한 쪽 변환 ▸'
        for _bt in (self.bookmark_tree, self.bookmark_tree_right):
            _bt.convertFilesRequested.connect(lambda files, k: self.action_convert(files=files, fmt=k))
            _bt.convertFolderRequested.connect(lambda d: self.action_convert_folder(d))   # 261202-6(형식 변환 SOT §2.5)
            _bt.ocrLayerFilesRequested.connect(self.action_ocr_batch)   # 261014-16(텍스트 창 SOT §5.5)
            _bt.ocrFolderRequested.connect(lambda d: self.action_ocr_folder(d))   # 261202-4(텍스트 창 SOT §5.5.1)
            _bt.compressFilesRequested.connect(self.action_compress)    # 261014-21(마스터 §4.7.19)
            _bt.redactFileRequested.connect(self.action_redact)         # 261014-22(보안 SOT §14)
            _bt.shareFilesRequested.connect(self.action_share_files)    # 261105-9(§4.7.23) 전달 묶음
            _bt.compareFilesRequested.connect(self.action_compare)      # 261014-23(마스터 §4.11)
            _bt.photoActionRequested.connect(self._photo_action)        # 261104-3(사진 보기 SOT 4.20)
            _bt.zipUnpackRequested.connect(self._zip_unpack)            # 261106-5(사진 보기 SOT §4.24.1) zip 풀기
            _bt.zipMemberActivated.connect(self._zip_open_member)       # 261106-5 PDF 모드 zip 안 PDF 보기
            _bt.printFilesRequested.connect(self._on_tree_print)        # 261105-12(§4.7.13) 맨 위 '인쇄…'
            # 261204-29(§4.7.13): 우클릭 '즐겨찾기에 추가' — 파일 줄 = 그 파일, 폴더 줄 = 그 폴더(아래 책갈피창도 — 종전 위 창만 이어 Ctrl+D 가 아래 창에서 무반응)
            if _bt is not self.bookmark_tree:
                _bt.addFileFavoriteRequested.connect(self._add_file_favorite)
            _bt.addFolderFavoriteRequested.connect(self._add_folder_favorite)
            _bt.fileActionRequested.connect(lambda k, ps, x, b=_bt: self._on_tree_file_action(k, ps, x, bt=b))   # 261107-2 OCR 로 읽기·발표·서명
            _bt.photo_menu_fill = self._photo_menu_fill              # 261107-2(사진 보기 SOT §4.20) — 아래 창도 사진 세 메뉴 한 함수
            _bt.free_runner = self._free_bg                          # 261211-222(사진 보기 SOT §4.25.2) — iCloud 사진 'PC 공간만 비우기' 도 배경에서
            _bt.trash_runner = self._trash_bg                        # 261117-4(사진 보기 SOT §4.25.1)·261117-6(PDF 도) — 휴지통은 배경·잠깐 잡히면 다시
            _bt.save_first_check = self._copy_blocked                # 261107-21(§4.7.13): 저장 ▸ 사본 넷은 저장 전 쪽 편집이 있으면 먼저 저장
            _bt.pdf_backup_of = self._pdf_backup_of                  # 261107-29(§4.7.5): '원본으로 되돌리기' 는 처음 원본 백업이 있을 때만
            _bt.bizcard_import = self._action_bizcard_import         # 261117-8(명함 SOT §5.10, D11): 사진 모드 폴더 줄 우클릭 '명함 OCR 관리'
            _bt.bizcard_add = self._bizcard_add_files                # 261205-12·261207-32(명함 SOT §5.33): 우클릭 '새 명함 추가'·'주소록에 사진 추가'(261207-37) — 명함 모드일 때만
            _bt.bizcard_add_on = self._bizcard_mode_on
            _bt.bizcard_on = self._bizcard_on                        # 261211-94(명함 SOT §5.27): '명함 OCR 관리' 줄은 사용 체크만
            _bt.bizcard_mail = self._bizcard_mail_files              # 261205-13(명함 SOT §5.34): 우클릭 '이메일 보내기' — 명함 모드·구글 연결일 때만
            _bt.bizcard_mail_on = self._bizcard_mail_on
            _bt.xfer_quick = self._xfer_fill_quick                   # 261112-18: 폴더로 복사·이동 맨 위 즐겨찾기 폴더 + 최근 폴더(사진과 한 함수)
            _bt.xfer_done = self._xfer_remember
            _bt.xfer_open_offer = self._xfer_open_offer               # 261201-33(§4.7.14): 복사·이동 뒤 새 창에서 열지 묻기(사진과 한 함수)
        self.page_thumbs.convertPagesRequested.connect(
            lambda pages, k: self.action_convert(
                files=[str(self.page_thumbs._doc.path)] if getattr(self.page_thumbs, "_doc", None) else None,
                fmt=k, pages=pages))
        self.bookmark_tree.translateFilesRequested.connect(self._action_translate_files)  # 260621-P0
        # 260606-22: 책갈피 편집모드 ↔ 썸네일 페이지 편집(삭제/이동) 동기화
        self.bookmark_tree.btn_edit.toggled.connect(self.page_thumbs.set_edit_mode)
        self.bookmark_tree.btn_edit.toggled.connect(self._on_edit_mode_toggled)  # 260609-22(J3)
        # 261012-10(§4.6.8): 책갈피 고침도 편집 되돌리기 기록에 — 두 책갈피창 모두
        for _i, _bt in enumerate((self.bookmark_tree, getattr(self, "bookmark_tree_right", None))):
            if _bt is not None:
                _bt.bookmarksUndoable.connect(lambda path, b, a, i=_i: self._hist_note("bookmarks", (i, path), b, a))
        # 261107-2(디자인 SOT §2.9.8): 썸네일 메뉴의 파일 ▸·저장 ▸·보기·도구 줄은 본문 메뉴와 같은 함수 — 옛 '변경 적용' 은 '다른 이름으로 저장' 으로 합쳤다
        self.page_thumbs.menu_hook = self._thumb_menu_hook
        self.page_thumbs.ocrPagesRequested.connect(
            lambda ps: self._action_ocr_read(preset=(min(ps), max(ps)) if ps else None))
        # 260821: 썸네일 복사/붙여넣기(다른 PDF 로도)
        self._thumb_clip = None       # {"items": [(파일, 쪽)…], "pages": [쪽…], "token": str} — 261016-2(§4.7.20)
        self.page_thumbs.copyPagesRequested.connect(self._on_copy_pages)
        self.page_thumbs.pastePagesRequested.connect(self._on_paste_pages)
        self.page_thumbs.addImagePagesRequested.connect(self._on_add_image_pages)   # 260930-1
        self.page_thumbs.addBlankPageRequested.connect(self._on_add_blank_page)     # 261021-3
        # 261012-12(마스터 §4.7.18): 썸네일 끌어 다른 파일로 복사 — 책갈피창에 머물면 그 파일을 열고, 썸네일에 놓으면 끼운다
        self.page_thumbs.pagesDropped.connect(self._on_pages_dropped)
        for _bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
            if _bt is not None:
                _bt.dragHoverOpen.connect(self._on_drag_hover_open)
        self.page_thumbs.imageDropRefused.connect(lambda: self.status.showMessage(
            tr('쪽 추가는 편집모드(✏)에서만 됩니다.'), 4000))
        self.page_thumbs._paste_available = (
            lambda: len(self._thumb_clip["pages"]) if self._thumb_clip else 0)
        self.page_thumbs._shot_paths = self._shot_image_paths   # 261016-1: 썸네일 우클릭 '스크린샷 붙여넣기'
        self.page_thumbs._clip_kind = self._clipboard_kind      # 261016-2(마스터 §4.7.20): 마지막에 복사한 것
        self.page_thumbs._kt = self._kt                         # 261017-1(디자인 SOT §2.9.2): 메뉴 오른쪽 단축키 칸
        for _bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
            if _bt is not None:
                _bt._kt = self._kt
        self.page_thumbs.saveRequested.connect(self._save_current_file)   # 261016-2: 썸네일 '저장'
        # v1.6.21: 파일 작업 핸드셰이크 (메인이 열고 있는 파일도 작업 가능)
        self.bookmark_tree.releaseFileRequested.connect(self._on_release_file)
        self.bookmark_tree.fileOpCompleted.connect(self._on_file_op_completed)
        self.bookmark_tree.filesRelocated.connect(self._on_files_relocated)   # 260901-2
        self.bookmark_tree.folderRelocated.connect(self._on_folder_relocated)   # 261211-204
        self.bookmark_tree.filesCopied.connect(self._on_files_copied)         # 261105-8: 복사본에 작업 결과
        self.bookmark_tree.viewModeChanged.connect(self._on_view_mode_changed)  # 260825
        # 260906-1: 큰 폴더는 목록이 **나중에** 찬다(비동기 스캔) — 다 차면 검색 범위를 다시
        #   계산한다. open_folder 직후의 _refresh_search_scope 는 그때 빈 트리를 보고
        #   범위를 '전체'로 두므로, 이 신호가 없으면 그 폴더로 한정되지 않는다.
        self.bookmark_tree.filesListed.connect(self._refresh_search_scope)
        # 260906-4: 목록 조사(표식) — 인덱스에 적어 둔 값을 먼저 보고, 없을 때만 파일을 연다.
        #   결과는 워커가 인덱스에 적어 다음 실행부터 다시 열지 않는다.
        for _bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
            if _bt is None:
                continue
            _bt.probe_provider = self._probe_info_cached
            _bt.probe_db_path = self._db_path
        self.bookmark_tree.probeProgress.connect(self._on_probe_progress)
        self.bookmark_tree.probeFinished.connect(self._on_probe_finished)
        self.bookmark_tree.filePasswordEntered.connect(self._on_file_password_entered)  # 260618-1
        self._released_state = None    # (path, page_index) — 작업 직전 닫은 파일 기억

        self.search_results.resultActivated.connect(self._on_search_result_activated)
        self.search_results.exportRequested.connect(self.action_export_search_excel)
        # M6/S5: 검색결과 일괄 캡쳐 버튼
        self.search_results.screenshotForResultRequested.connect(
            self._on_search_screenshot_requested)

        # v1.6.2: 스크린샷 미니카드만 남음
        self.shot_strip.itemActivated.connect(
            lambda p, pg: self._on_screenshot_activated(p, pg)
        )
        # 261115-27(책갈피창·저장 SOT §4.7.26): 스트립이 바뀌면(넣기·빼기·옮기기 — 모델 신호 하나) 아래 컷 목록도 따라간다
        _sm = self.shot_strip.list.model()
        for _sig in (_sm.rowsInserted, _sm.rowsRemoved, _sm.rowsMoved, _sm.modelReset):
            _sig.connect(lambda *_a: self._shot_list_follow_strip())
        # (이미지 모드 ◀▶·페이지입력은 _wire_pane_signals 에서 연결)

    # ===== 폴더 / 인덱스 =================================================
    def _dialog_start_dir(self) -> str:
        """열기 대화상자의 처음 자리 — 지금 폴더, 없으면 **문서 폴더**(261010-2, 휴대용 판 시험: 처음 실행에서 빈 값이면
        작업 폴더가 쓰여 Windows 시스템 폴더(System32) 가 열렸다)."""
        if self._folder:
            return str(self._folder)
        from PyQt6.QtCore import QStandardPaths as _QSP
        return _QSP.writableLocation(_QSP.StandardLocation.DocumentsLocation) or str(Path.home())

    def action_open_folder(self):
        last = self._dialog_start_dir()
        shift = self._nw_shift()                     # 261128-16(§4.9.5): 누를 때의 Shift — 대화상자 뒤에는 손을 뗐을 수 있다
        folder = QFileDialog.getExistingDirectory(self, tr("PDF 폴더 선택"), last)
        if folder and shift:
            from viewer import new_window
            self._nw_launch_or_here(new_window.build_args(folder=folder, photo=bool(getattr(self, "_photo_mode", False))),
                                    lambda: self.open_folder(Path(folder)))
        elif folder:
            self.open_folder(Path(folder))

    def action_open_pdf(self):
        """v1.6.11 I1: 단일 PDF 파일 열기."""
        start = self._dialog_start_dir()
        shift = self._nw_shift()                     # 261128-16(§4.9.5): Shift+파일 열기 → 새 창(PDF 모드)
        fn, _ = QFileDialog.getOpenFileName(self, tr("PDF 파일 열기"), start,
                                            "PDF (*.pdf);;" + tr("PolyPinax 전달 묶음") + " (*.polypdf.zip)")
        if fn and fn.lower().endswith(".polypdf.zip"):        # 261105-9(§4.7.23)
            self.open_share_bundle(Path(fn))
        elif fn and shift:
            from viewer import new_window
            self._nw_launch_or_here(new_window.build_args(file=fn), lambda: self.open_pdf(Path(fn)))
        elif fn:
            self.open_pdf(Path(fn))

    def open_pdf(self, pdf_path: Path, page=None, then=None):
        """v1.6.11 I1/I2: 단일 PDF 를 열고 그 파일만 인덱싱.
        261205-54(열람 이력 SOT §3): `page` 를 주지 않으면(파일 열기·최근·끌어 놓기·명령줄) 열람 이력이 켜져 있을 때 지난번 본 쪽에서.
        260618-20: 2단 보기에서는 워크스페이스(다른 창·상단 책갈피·폴더)를 비우지 않고
        **활성 창에만** 로드 → 옆 창 내용 유지, 상단 책갈피 유지, 다른 폴더면 하단에 표시(#7)."""
        pdf_path = Path(pdf_path)
        if not pdf_path.exists() or pdf_path.suffix.lower() != ".pdf":
            self.status.showMessage(tr('PDF 파일이 아닙니다: {name}').format(name=pdf_path.name))
            if then is not None:
                then()                       # 261108-22: 뒤처리(시작 보기 등)는 열지 못해도 한다(종전 차례 그대로)
            return
        if not (getattr(self, "_split_on", False) and self._active_pane == 1) and not self._leave_edit_guard():
            return                           # 261211-214(§4.7.33): 폴더가 그 파일의 폴더로 바뀐다 — 저장 안 한 편집이면 [계속 편집]
        if getattr(self, "_split_on", False) and self._active_pane == 1 and not self._leave_right_guard():
            return                           # 261211-225
        if getattr(self, "_photo_mode", False):
            self._set_photo_mode(False, load_last=False)   # 261104-2(사진 보기 SOT D1): PDF 를 열면 PDF 모드로(끌어 놓기·최근·가상 프린터) — 그 PDF 만 연다(261104-20)
        self._touch_recent_files([pdf_path])
        if getattr(self, "_split_on", False):
            # 2단: 활성 창에만 로드(다른 창·폴더·반대편 책갈피 보존).
            #   260618-23: 단독 파일을 '열기'(드롭/즐겨찾기/파일열기)한 것이므로 그 창의 폴더를
            #   이 파일의 폴더로 설정(상=좌/하=우 트리에 반영). 책갈피 클릭은 _load_main 만 호출해 폴더 불변.
            self._load_main(HistoryItem(str(pdf_path), int(page or 0), "", "bookmark", resume=page is None),
                            then=then)   # 261108-22: page·then
            self._set_pane_folder(self._active_pane, pdf_path.parent)
            try:
                self._cancel_active_indexing()
                worker = IndexWorker(self._db_path, pdf_path.parent, single_file=pdf_path)
                worker.error.connect(lambda e: None)
                self._start_index_worker(worker)
            except Exception:
                pass
            return
        self._cancel_active_indexing()       # 260611-89: 이전 인덱싱 즉시 중단
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
        try:
            self._clear_workspace()
            self._folder = pdf_path.parent     # index.db·즐겨찾기 경로 호환
            self.bookmark_tree.load_single_pdf(pdf_path)
            self.search_results.set_bookmark_order({})
            self._refresh_search_scope()        # 260616-3: 이 파일로만 검색 한정
            self.setWindowTitle(
                f"{APP_NAME}  v{__version__}  —  {pdf_path.name}")
            self.status.showMessage(tr('파일 로드: {pdf_path}').format(pdf_path=pdf_path))
        finally:
            QApplication.restoreOverrideCursor()
        self._load_main(HistoryItem(str(pdf_path), int(page or 0), "", "bookmark", resume=page is None),
                        then=then)   # 261108-22(§4.9): 처음 보는 파일은 데운 뒤
        # 해당 파일만 인덱싱 (폴더 전체 인덱싱 회피) — 짧아 작업 창·진행 막대 없이 글만(261106-19)
        self.status.showMessage(tr("인덱싱 준비..."))
        worker = IndexWorker(self._db_path, self._folder, single_file=pdf_path)
        worker.progress.connect(self._on_index_progress)
        worker.finished.connect(self._on_index_finished)
        worker.error.connect(lambda e: self.status.showMessage(tr('인덱싱 오류: {e}').format(e=e)))
        self._start_index_worker(worker)

    def open_pdfs(self, paths):
        """260915-3(§4.9, 사용자 지시): PDF 여러 개를 **파일 모드** 한 목록으로 연다 — 첫 파일을 본문에.

        하나면 `open_pdf` 와 같다. 2단 보기면 활성 창의 책갈피창에 싣고 그 창에만 연다(옆 창 보존)."""
        files = [Path(p) for p in paths or []
                 if Path(p).exists() and Path(p).suffix.lower() == ".pdf"]
        if len(files) <= 1:
            if files:
                self.open_pdf(files[0])
            return
        if not (getattr(self, "_split_on", False) and self._active_pane == 1) and not self._leave_edit_guard():
            return                           # 261211-214(§4.7.33)
        if getattr(self, "_split_on", False) and self._active_pane == 1 and not self._leave_right_guard():
            return                           # 261211-225
        if getattr(self, "_photo_mode", False):
            self._set_photo_mode(False, load_last=False)   # 261104-2(사진 보기 SOT D1): PDF 를 열면 PDF 모드로 — 고른 것만(261104-20)
        self._touch_recent_files(files)
        split = getattr(self, "_split_on", False)
        bt = (self.bookmark_tree_right if split and self._active_pane == 1 else self.bookmark_tree)
        self._cancel_active_indexing()
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
        try:
            if not split:
                self._clear_workspace()
                self._folder = files[0].parent
            elif self._active_pane == 1:
                self._folder_right = files[0].parent
            else:
                self._folder = files[0].parent
            shown = bt.load_pdf_files(files)
            if not split:
                self.search_results.set_bookmark_order({})
            self._refresh_search_scope()
            if split:
                self._sync_right_pane_bookmark()
            self.status.showMessage(tr('파일 {n}개 로드').format(n=len(shown)), 4000)
        finally:
            QApplication.restoreOverrideCursor()
        self._load_main(HistoryItem(shown[0], 0, "", "bookmark", resume=True))   # 쪽을 정하지 않은 열기 — 지난번 본 쪽(열람 이력 SOT §3, 261205-77)
        try:
            bt.tree.blockSignals(True)
            bt._select_top_file(shown[0])
        finally:
            bt.tree.blockSignals(False)
        self._index_files(shown)

    def add_pdfs(self, paths, pane=None):
        """260915-3/260915-5(§4.9.2): 창의 **지금 목록에 PDF 를 더한다** — 본문은 보던 파일 그대로.

        - 책갈피창이 파일 모드면 목록에 더한다(파일명 순).
        - 폴더 모드면 파일 모드로 바꿔 **보던 파일 + 더한 파일** 한 목록으로(사용자 결정).
        - 아무것도 안 열려 있으면 그 파일들로 파일 모드를 연다.
        - 책갈피창에 저장하지 않은 편집이 있으면 더하지 않는다(다시 싣으면 편집이 사라진다).
        끌어 놓기(책갈피창·본문·창)와 탐색기 다중 열기 모으기가 모두 이것을 쓴다."""
        files = [str(p) for p in paths or [] if Path(p).is_file() and str(p).lower().endswith(".pdf")]
        if not files:
            return
        split = getattr(self, "_split_on", False)
        tgt = (pane if pane in (0, 1) else self._active_pane) if split else 0
        bt = self.bookmark_tree_right if tgt == 1 else self.bookmark_tree
        mv = self._mv[tgt] if tgt < len(getattr(self, "_mv", [])) else self.main_view
        if getattr(bt, "_dirty", False):
            QMessageBox.information(
                self, tr("파일 추가"),
                tr("책갈피창에 저장하지 않은 편집이 있어 파일을 더하지 않았습니다.\n"
                "편집을 저장하거나 취소한 뒤 다시 놓아 주세요."))
            return
        cur = mv.current_file() if mv is not None else None
        cur = str(cur) if cur and str(cur).lower().endswith(".pdf") and Path(str(cur)).exists() else None
        if bt._is_file_mode() and bt.tree.topLevelItemCount():
            added = bt.add_pdf_files(files)
        elif cur:
            from viewer.pathutil import norm_key
            ck = norm_key(cur)
            bt.load_pdf_files([cur] + files)
            added = [f for f in files if norm_key(f) != ck]
            bt.tree.blockSignals(True)
            try:
                bt._select_top_file(cur)
            finally:
                bt.tree.blockSignals(False)
            bt._pending_nav = None
        else:
            if split:
                self._set_active_pane(tgt)
            self.open_pdfs(files)
            return
        n = len(bt.all_file_paths())
        if added:
            self._refresh_search_scope()
            self.status.showMessage(tr('파일 {n}개를 목록에 더했습니다(모두 {n2}개).').format(n=len(added), n2=n), 5000)
            self._index_files(added)
        else:
            self.status.showMessage(tr("이미 목록에 있는 파일입니다."), 4000)

    def _on_paths_dropped(self, idx: int, paths):
        """260915-5(§4.9.2): 책갈피창·본문·창에 놓은 것 — 폴더가 있으면 종전대로 폴더 열기,
        PDF 만이면 그 창의 목록에 더한다."""
        ps = [Path(p) for p in paths or []]
        from viewer.share_bundle import is_bundle            # 261105-9(§4.7.23): 받은 전달 묶음 — 풀고 자료를 넣어 목록에
        for b in [p for p in ps if is_bundle(p)]:
            self.open_share_bundle(b)
        ps = [p for p in ps if not is_bundle(p)]
        if not ps:
            return
        dirs = [p for p in ps if p.is_dir()]
        if dirs:
            self._on_pane_path_drop(idx, str(dirs[0]))
            return
        self.add_pdfs([str(p) for p in ps if p.suffix.lower() == ".pdf"], pane=idx)

    def _index_files(self, files):
        """파일 모드의 파일들만 색인(한 작업으로 차례로)."""
        files = [f for f in (files or []) if str(f).lower().endswith(".pdf")]   # 261103-20(사진 보기 SOT 4.14 G2): PDF 만
        if not files:
            return
        try:
            worker = IndexWorker(self._db_path, Path(files[0]).parent, files=[Path(f) for f in files])
            worker.progress.connect(self._on_index_progress)
            worker.finished.connect(self._on_index_finished)
            worker.error.connect(lambda e: self.status.showMessage(tr('인덱싱 오류: {e}').format(e=e)))
            self._start_index_worker(worker)
        except Exception:
            pass

    # --- v1.6.11 I2: 드래그&드롭 ---------------------------------------
    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md.hasUrls():
            for u in md.urls():
                p = Path(u.toLocalFile())
                if p.is_dir() or p.suffix.lower() == ".pdf" or p.name.lower().endswith(".polypdf.zip"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def _pane_at_global(self, gpos) -> int:
        """260618-22: 전역 좌표가 속한 메인 뷰어 창 인덱스(2단). 못 찾으면 활성 창."""
        if not getattr(self, "_split_on", False):
            return 0
        try:
            for idx, fr in enumerate(self._panes):
                tl = fr.mapToGlobal(fr.rect().topLeft())
                br = fr.mapToGlobal(fr.rect().bottomRight())
                if tl.x() <= gpos.x() <= br.x() and tl.y() <= gpos.y() <= br.y():
                    return idx
        except Exception:
            pass
        return self._active_pane

    def dropEvent(self, event):
        # 260618-22: 드롭한 '창'을 대상으로 — 그 창을 활성화 후 열기
        try:
            gpos = self.mapToGlobal(event.position().toPoint())
            self._set_active_pane(self._pane_at_global(gpos))
        except Exception:
            pass
        # 260915-5(§4.9.2): 책갈피창·본문과 같은 규칙 — 폴더면 폴더 열기, PDF 면 지금 목록에 더한다.
        urls = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        ok = [p for p in urls if p.lower().endswith((".pdf", ".polypdf.zip")) or Path(p).is_dir()]
        if ok:
            self._on_paths_dropped(self._active_pane, ok)
            event.acceptProposedAction()
            return
        event.ignore()

    # --- v1.6.16: 책갈피 자동 생성 (외부 pdf_bookmarker) ----------------
    def action_open_bookmarker(self, checked: bool = False, default_file: str = None, bt=None):
        """파일 → 책갈피 자동 생성... 메뉴 핸들러. default_file=트리 우클릭 등 지정 입력.
        261019-3(마스터 §4.7.21): `bt` = 우클릭한 책갈피창(없으면 활성 창의 것) — 결과는 그 창에 넣는다."""
        from viewer.widgets.bookmarker_dialog import BookmarkerDialog
        if getattr(self, "_bookmarker_worker", None) is not None:      # 도는 중이면 결과 창을 바꾸지 않는다
            QMessageBox.information(self, tr("책갈피 자동 생성"),
                                    tr("책갈피를 만드는 중입니다. 끝나거나 중단한 뒤 다시 시도하세요."))
            return
        # 261116-1(마스터 §4.4.2 ⓪', 사용자 지시): 대상은 고른 파일 하나 — 우클릭한 파일 > 본문에 연 PDF. 창에서 고르지 않으므로
        #   고른 PDF 가 없으면(도구 메뉴를 PDF 없이) 창도 편집 모드 묻기도 없이 안내만.
        if default_file and str(default_file).lower().endswith(".pdf"):
            default_pdf = Path(default_file)
        else:
            cur = self.main_view.current_file() if self.main_view else None
            default_pdf = Path(cur) if cur and cur.lower().endswith(".pdf") else None
        if default_pdf is None:
            QMessageBox.information(self, tr("책갈피 자동 생성"), tr("먼저 PDF를 여세요."))
            return
        bt = bt or self._bm_tree_for_pane()
        # 261019-2(마스터 §4.7.0, 사용자 지시): 책갈피를 만드는 일은 편집 모드에서만 — 아니면 켤지 묻는다
        if not bt.ensure_edit_mode(tr("책갈피 자동 생성")):
            return
        self._bookmarker_bt = bt
        self._lite_heavy_notice(tr("책갈피 자동 생성"))     # 261021-1(응답성 SOT §4.7)
        dlg = BookmarkerDialog(default_pdf=default_pdf, prefs=self._prefs, parent=self)
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return
        opts = dlg.result_options()
        in_pdf = Path(opts["input_pdf"])
        if not in_pdf.exists() or in_pdf.suffix.lower() != ".pdf":
            QMessageBox.warning(self, tr("안내"), tr('PDF 파일이 아닙니다: {name}').format(name=in_pdf.name))
            return
        # prefs 기본값 갱신
        self._prefs["bookmarker_mode"] = opts.get("mode", "auto")
        self._prefs["bookmarker_ocr_font_auto"] = bool(opts.get("ocr_font_auto", True))
        self._prefs["bookmarker_save_txt"] = bool(opts["save_txt"])
        self._prefs["bookmarker_review"] = bool(opts.get("review", True))    # 260904-1
        try:
            self._save_settings_now()
        except Exception:
            pass
        # 261019-1(마스터 §4.4.2, 사용자 지시): **PDF 를 쓰지 않는다** — 결과는 책갈피창에 '저장 안 됨' 으로 넣고
        #   [저장] 이 표준 저장(`_finalize_save`: 서명 가드·다른 창·바꿔치기)으로 쓴다. 그래서 본문 문서를 닫지 않는다
        #   (종전 '현재 PDF에 저장' 은 추출 전에 본문을 닫아, 검토 표를 취소하면 본문·썸네일이 빈 채로 남았다).
        self._start_bookmarker(in_pdf, opts)

    def _start_bookmarker(self, in_pdf: Path, opts: dict):
        if getattr(self, "_bookmarker_worker", None) is not None:
            QMessageBox.information(self, tr("책갈피 자동 생성"),
                                    tr("책갈피를 만드는 중입니다. 끝나거나 중단한 뒤 다시 시도하세요."))
            return
        if self._batch_ocr_busy(tr("책갈피 자동 생성"), in_pdf):   # 261211-36(응답성 SOT §4.3 ⓑ): 내려 둔 폴더 일괄 OCR 이 아직 읽는 파일이면
            return
        self.status.showMessage(tr("책갈피 자동 생성 시작..."))
        self._bookmarker_opts = dict(opts)
        self._bookmarker_pdf = in_pdf
        worker = BookmarkerWorker(in_pdf, opts)
        self._bookmarker_worker = worker
        # 261105-25(응답성 SOT §4.6): [취소] = 새로 OCR 한 쪽(보류)을 버리고 중단 창 없이 끝
        self.job_add("bookmarker", tr("책갈피 생성 — {name}").format(name=in_pdf.name), worker.request_cancel,
                     discard=lambda p=in_pdf: self.study_discard_for(p))

        def _prog(m):
            self.status.showMessage(m)
            self.job_progress("bookmarker", m)
        worker.progress.connect(_prog)
        worker.finished.connect(self._on_bookmarker_done)
        worker.error.connect(self._on_bookmarker_error)
        th = run_in_thread(worker, self._thread_keep)
        if th is not None:
            worker.error.connect(th.quit)             # 오류는 finished 를 내지 않는다 — 스레드가 남지 않게

    def _bookmarker_end(self) -> bool:
        """끝 정리. 작업 창에서 [취소] 했으면 True(결과는 job_done 이 버렸다 — 261105-25)."""
        self._bookmarker_worker = None
        return self.job_done("bookmarker")

    def _on_bookmarker_review(self, result: dict):
        """260904-1(§4.4): 검토 단계 — 표를 띄워 고치게 하고, [확인]이면 책갈피창에 넣는다(261019-1)."""
        from viewer.widgets.toc_review_dialog import TocReviewDialog
        in_pdf = Path(self._bookmarker_pdf)
        dlg = TocReviewDialog(in_pdf, result.get("rows") or [],
                              offset=int(result.get("offset") or 0),
                              candidates=result.get("candidates") or [],
                              method=result.get("method") or "toc",
                              toc_pages=result.get("toc_pages") or [],
                              page_map=result.get("page_map"), parent=self)
        # 행을 고르면 본문 뷰어도 그 쪽으로(같은 파일이 열려 있을 때만) — 큰 화면으로 대조
        def _pv(p0):
            try:
                cur = self.main_view.current_file() if self.main_view else None
                if cur and Path(cur).resolve() == in_pdf.resolve():
                    self.main_view.go_to_page(int(p0))
            except Exception:
                pass
        dlg.previewPageRequested.connect(_pv)
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            self.status.showMessage(tr("책갈피 생성 취소(검토 표에서 취소) — PDF 는 그대로입니다"), 5000)
            return
        self._bookmarks_into_tree(in_pdf, dlg.result_bookmarks(), result)

    def _bookmarks_into_tree(self, in_pdf: Path, bms: list, result: dict):
        """261019-1(마스터 §4.4.2): 만든 책갈피를 책갈피창의 그 파일에 **저장 안 됨** 으로 넣는다.
        편집 모드를 켜서 [저장]·[취소] 가 보이게 하고, [저장] 이 PDF 에 쓴다(되돌리기 기록에도 남는다)."""
        bt = getattr(self, "_bookmarker_bt", None) or self.bookmark_tree     # 261019-3: 시작한 책갈피창
        if not bms:
            QMessageBox.information(self, tr("책갈피 자동 생성"), tr("넣을 책갈피가 없습니다."))
            return
        if not bt.is_edit_mode():
            bt.btn_edit.setChecked(True)             # 편집 모드 — 앱의 편집 시작 처리까지 함께 돈다
        if not bt.replace_file_bookmarks(str(in_pdf), bms):
            QMessageBox.warning(self, tr("책갈피 자동 생성"), tr("책갈피창에서 이 파일을 찾지 못했습니다."))
            return
        opts = dict(getattr(self, "_bookmarker_opts", None) or {})
        if opts.get("save_txt") and not result.get("txt_out"):
            # 검토 표를 거치면 워커는 .txt 에 닿지 않는다 — 고른 내보내기는 확정한 목록으로 여기서(배경, 응답성 SOT §4.4)
            out_dir = Path(opts.get("out_dir") or in_pdf.parent)
            txt = out_dir / f"{in_pdf.stem}_bookmarks.txt"

            def _write_txt():
                from viewer import bookmarker_bridge as _br
                import pdf_bookmarker as _pb
                out_dir.mkdir(parents=True, exist_ok=True)
                _br.write_txt([_pb.Bookmark(title=str(t), page=int(p), level=int(lv)) for t, p, lv in bms], txt)
            if self._file_op_bg(_write_txt, tr("책갈피 텍스트 저장 중...")) is None:
                result = dict(result, txt_out=str(txt))
        parts = [tr('책갈피 {n}개').format(n=len(bms))]
        if result.get("ocr_ran") or result.get("ocr_reused"):
            parts.append(tr("OCR 새로 {ran}쪽 · 저장된 OCR {reused}쪽").format(
                ran=int(result.get("ocr_ran") or 0), reused=int(result.get("ocr_reused") or 0)))
        if result.get("txt_out"):
            parts.append(f"TXT: {Path(result['txt_out']).name}")
        self.status.showMessage(tr("{what} — 책갈피창에서 확인한 뒤 [저장]을 누르면 PDF 에 씁니다").format(
            what=" · ".join(parts)), 10000)
        self._pending_refresh()
        try:                                          # 새로 읽은 OCR 이 텍스트 창에 바로 보이게
            if self.main_view and self.main_view.current_file() and \
                    Path(self.main_view.current_file()).resolve() == in_pdf.resolve():
                self._reload_text_panel()
        except Exception:
            pass

    def _on_bookmarker_done(self, result: dict):
        if self._bookmarker_end():
            return
        phase = result.get("phase")
        if phase == "review":                        # 260904-1
            self._on_bookmarker_review(result)
            return
        if phase == "cancelled":                     # 261019-1: 중단 — 지금까지 찾은 것으로 검토 / 버리기
            self._on_bookmarker_cancelled(result)
            return
        self._bookmarks_into_tree(Path(self._bookmarker_pdf), result.get("bookmarks") or [], result)

    def _on_bookmarker_cancelled(self, result: dict):
        rows = result.get("rows") or []
        in_pdf = Path(self._bookmarker_pdf)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("책갈피 생성 중단"))
        ran = int(result.get("ocr_ran") or 0)
        txt = tr("책갈피 생성을 멈췄습니다. PDF 는 바뀌지 않았습니다.")
        if rows:
            txt += "\n" + tr("지금까지 찾은 항목 {n}개가 있습니다.").format(n=len(rows))
        if ran:
            txt += "\n" + tr("새로 OCR 한 {n}쪽은 저장하지 않은 상태로 남아, 다시 만들면 그 쪽은 건너뜁니다.").format(n=ran)
        box.setText(txt)
        b_review = box.addButton(tr("찾은 것으로 검토 표 열기"), QMessageBox.ButtonRole.AcceptRole) if rows else None
        b_drop_ocr = box.addButton(tr("OCR 결과도 버리기"), QMessageBox.ButtonRole.DestructiveRole) if ran else None
        b_close = box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_review or b_close)
        run_modal(box)
        c = box.clickedButton()
        if b_review is not None and c is b_review:
            r = dict(result)
            r["phase"] = "review"
            r.setdefault("candidates", []); r.setdefault("offset", 0); r.setdefault("toc_pages", [])
            self._on_bookmarker_review(r)
        elif b_drop_ocr is not None and c is b_drop_ocr:
            from viewer.study.study_store import file_key_for
            self._pending_apply([file_key_for(str(in_pdf))], False, quiet=True)   # 배경(응답성 SOT §4 ⑤)
            self.status.showMessage(tr("이번에 OCR 한 결과를 버렸습니다."), 5000)

    def _on_bookmarker_error(self, msg: str):
        self._bookmarker_end()
        self.status.showMessage(tr('책갈피 생성 오류: {msg}').format(msg=msg), 8000)
        QMessageBox.warning(self, tr("책갈피 생성 실패"), msg)

    def _on_bookmarks_edited(self, src: str, dst: str, bt=None):
        """v1.6.18: 책갈피 편집 저장 완료 → 260606-4: 목록 유지하며 새로고침 + 메인 로드.
        261017-15(§4.7.13): 아래(2창) 책갈피창에서 저장했으면 그 창 목록·2창에."""
        bt = bt or self.bookmark_tree
        self.status.showMessage(tr('책갈피 저장: {name}').format(name=Path(dst).name), 6000)
        try:
            bt.add_or_refresh_file(dst, after=src)   # 260915-1(§4.7.5)
        except Exception:
            pass
        # 261019-3(§4.7.21): 같은 파일을 보는 다른 책갈피창도 디스크(저장한 것)로 다시 읽는다
        other = self.bookmark_tree_right if bt is self.bookmark_tree else self.bookmark_tree
        try:
            other.reload_mirrored([src, dst])
        except Exception:
            pass
        if self._body_elsewhere(src):               # 261211-246(§4.7.13): 본문이 보던 것은 다른 파일 — 본문은 그대로 둔다
            for b in self._bm_trees():
                b._pending_nav = None
            self._save_keep_page = None
            self._index_single_file(Path(dst))
            self._reopen_closed_panes()
            return
        if bt is self.bookmark_tree_right and len(self._mv) > 1 and self.act_split.isChecked():
            self._set_active_pane(1)
        self._open_saved_file(dst)                  # 색인(검색 포함) 먼저 걸고 연다 — 260915-10

    def _body_elsewhere(self, src) -> bool:
        """본문(보이는 창)이 `src` 아닌 파일을 보고 있(었)나 — 저장이 잠깐 닫은 창(`_closed_panes`)도 센다. 빈 본문이면 False."""
        from viewer.pathutil import norm_key
        rec = getattr(self, "_closed_panes", None) or {}
        shown = set()
        for i in ((0, 1) if getattr(self, "_split_on", False) else (0,)):
            mv = self._mv[i]
            f = mv.current_file() if getattr(mv, "_doc", None) is not None else (rec.get(i) or (None,))[0]
            if f:
                shown.add(norm_key(str(f)))
        return bool(shown) and norm_key(str(src)) not in shown

    # --- v1.6.21: 파일 작업 핸드셰이크 ----------------------------------
    def _close_main_view_doc(self):
        """메인 뷰어·페이지 썸네일의 PDF 핸들을 즉시 해제 (트리/검색결과는 유지).
        260606-8: 두 창 모두 해제(파일 잠금 방지).
        260913-4: 텍스트 창의 표 찾기(pdfplumber) 핸들도 **여기서** 놓는다 — 저장 경로마다
        따로 부르게 두면 빠뜨린 경로에서 원본이 잠긴다(텍스트 창 SOT §5.2).
        261016-2(마스터 §4.7.20, 사용자 보고 '1창에서 저장하면 2창의 내용이 없어짐'): 비우기 전에 창마다 (파일, 쪽)을
        적어 둔다(`_closed_panes`) — 다시 연 뒤 `_restore_other_panes` 가 다른 창을 되살린다. 한 저장에서 여러 번 불려도
        빈 창으로 덮어쓰지 않는다.
        261211-246(§4.7.13·§4.7.14): 썸네일창의 저장 전 쪽 편집도 여기 한 곳에서 보관한다 — 부르는 길이 제 파일만 챙기면 옆 파일 것을
        잃는다. 저장에 들어간 편집은 저장한 쪽(`_page_edit_save`)이 버린다."""
        rec = dict(getattr(self, "_closed_panes", None) or {})
        for i, mv in enumerate(getattr(self, "_mv", [])):
            try:
                f = mv.current_file()
                if f and getattr(mv, "_doc", None) is not None:
                    rec[i] = (str(f), int(mv.current_page()))
            except Exception:
                pass
        self._closed_panes = rec
        try:
            from viewer import text_extract2 as _tx2
            _tx2.close_cache()
        except Exception:
            pass
        for mv in getattr(self, "_mv", []):
            try:
                if getattr(mv, "_doc", None) is None and getattr(mv, "_is_image", False):
                    continue        # 261115-29(책갈피창·저장 SOT §4.7.20): 그림 칸(스크린샷 컷)은 파일을 잡지 않는다 — 비우면 회색으로 남았다
                if mv.__dict__.get("_polyvid") is not None:
                    mv.__dict__["_polyvid"].release(free_now=True)   # 261211-103(동영상 보기 SOT §4.4·R3): 재생기도 그 동영상 파일을 쥔다 — 261211-117 §6.1
                if getattr(mv, "_doc", None) is not None:
                    try:
                        mv._doc.close()
                    except Exception:
                        pass
                    mv._doc = None
                mv._is_image = False
                mv.scene.clear()
                mv._page_item = None
                mv.spin_page.setMaximum(1)
                mv.lbl_page_total.setText("/ 0")
            except Exception:
                pass
        try:
            self._pages_keep_loaded()               # 261211-246: 저장 전 쪽 편집은 **실린 파일 이름으로** 보관했다 다시 열 때 되넣는다
            # 260901: 붙여넣기 스테이징 캐시(_ext_docs)까지 함께 닫아야 파일 잠금이 완전히 풀린다.
            self.page_thumbs.clear_document()
        except Exception:
            pass
        self._current_main = None

    def _on_release_file(self, path: str):
        """파일 시스템 작업 전 호출 — 같은 파일을 열고 있다면 핸들 해제.
        261201-35: 놓음 기억(`_released_state`)은 열린 파일을 놓을 때만 새로 적는다 — 폴더 이름 변경처럼 잇달아 놓을 때 열린 파일의
        기억을 다음 파일이 지우지 않게. 받는 쪽(`_on_file_op_completed`)은 그 경로의 신호만 받는다."""
        try:
            self._release_unopened(path)             # 261201-30: 데우는 중·책갈피창 이동 대기인 그 파일도
        except Exception:
            pass
        try:
            # 261008-1(§4.7.14): 표준 비교 키 — `resolve()` 는 디스크를 탄다(응답성 SOT §4.4).
            #   어느 창이 열고 있었는지도 적어 둔다 — 2단에서 아래 창 파일을 바꾸면 그 창에 다시 연다.
            from viewer.pathutil import norm_key
            tk = norm_key(str(path))
            for i, mv in enumerate(self._mv):
                f = mv.current_file()
                if f and norm_key(str(f)) == tk:
                    self._released_state = (str(path), int(mv.current_page()), i)
                    self._close_main_view_doc()
                    QApplication.processEvents()
                    break
        except Exception:
            self._released_state = None

    def _on_file_op_completed(self, old: str, new: str):
        """파일 작업 결과에 따라 메인 뷰어를 다시 로드.

        규칙: new == ""    → 삭제(그대로 비움)
               new != old → 이름변경 성공 (새 경로 재로드)
               new == old → 실패 (원본 재로드)
        """
        self._cold_follow([(old, new)])              # 261201-26: 아직 데우는 중인 그 파일의 열기도
        if not new:
            from viewer import video_resume
            video_resume.forget(old)                 # 261211-179(동영상 보기 SOT §4.25): 지운 동영상의 이어 보기 자리
            self._pages_drop_kept(old)
        else:
            self._pages_follow([(old, new)])         # 261211-227: 바로 아래에서 새 이름으로 연다
        rel = self._released_state
        if not rel:
            return
        try:                                         # 261201-35: 놓은 그 경로의 끝 신호만 — 다른 파일의 신호가 엉뚱한 파일·쪽을 열지 않게
            from viewer.pathutil import norm_key
            if norm_key(str(rel[0])) != norm_key(str(old)):
                return
        except Exception:
            pass
        self._released_state = None
        _old, page, pane = (tuple(rel) + (None,))[:3]
        target = new if new else None        # 삭제면 None
        if target is None:
            self._clear_doc_panes()          # 261203-7(텍스트 창 SOT §2.3·책갈피창·저장 SOT §4.7.14): 지웠다 — 오른쪽 창도 비운다
        try:
            if target and Path(target).exists():
                if (pane is not None and getattr(self, "_split_on", False)
                        and pane != self._active_pane):
                    self._set_active_pane(pane)          # 261008-1: 닫았던 그 창에 다시 연다
                if getattr(self.main_view, "_doc", None) is None or norm_key(str(self.main_view.current_file() or "")) != norm_key(str(target)):
                    self._load_main(HistoryItem(target, int(page), "", "bookmark"))      # 261211-246: 이동은 앞 신호가 이미 열었을 수 있다
        except Exception:
            pass
        self._restore_other_panes(old, new)          # 261016-2(§4.7.20): 다른 창도(같은 파일이면 새 이름으로)

    def _on_bookmark_view_mode_changed(self, on: bool):
        """260901-3: 목록 보기(트리/단일) 전환 — 설정에 저장하고 반대편 트리에도 반영."""
        self._prefs["bookmark_tree_view"] = bool(on)
        for bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
            if bt is not None and bt.is_tree_view() != bool(on):
                bt.set_tree_view(bool(on))       # 조용히(신호 없음) — 되먹임 방지
        try:
            self._save_settings_now()
        except Exception:
            pass

    def _save_page_edits_for(self, cur_file: str):
        """260902-6: 다른 파일로 이동하기 직전, **현재 본문 파일** 의 페이지 편집을 저장.

        `bookmark_tree._op_save()` 는 트리의 선택 파일을 대상으로 하는데, 이 시점엔 선택이
        이미 새 파일로 옮겨져 있어 쓰면 **엉뚱한 파일에 저장**된다 → 경로를 명시해 호출."""
        return self._page_edit_save(str(cur_file), self._edited_toc_rows(cur_file))      # 261211-214: 저장하지 못했으면 False

    def _edited_toc_rows(self, path):
        """261211-224·-246(§4.7.13): 저장에 쓸 책갈피 — **고친** 창(위·아래)의 값만. 어느 창도 고치지 않았으면 None: 저장이 원본 책갈피를
        그대로 옮긴다(접힌 줄·낡은 줄이 원본을 덮지 않는다). 책갈피창 [저장]·쪽 편집 저장이 모두 이 한 곳에 묻는다."""
        trees = self._bm_trees()
        bt = next((b for b in trees if b.is_edited(path)), None) or next((b for b in trees if b.toc_changed(path)), None)
        return bt.toc_rows_for_save(path) if bt is not None else None

    def _bm_trees(self) -> list:
        return [b for b in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)) if b is not None]

    def _bm_dirty_trees(self) -> list:
        """261211-225(§4.7.33): 저장 안 한 책갈피 고침이 있는 책갈피창 — 그 창의 편집 모드로 센다(아래 창만 편집 모드여도)."""
        return [b for b in self._bm_trees() if b.is_edit_mode() and b._dirty]

    def _discard_page_edits(self, cur_file: str):
        """260902-6: 페이지 편집을 버린다 — 썸네일을 디스크 상태로 다시 읽는다.
        261010-13: 저장 전 크롭도 버린다(다른 파일로 옮겨 가는 중이라 다시 열지는 않는다)."""
        try:
            from viewer import page_crop as _pc
            _pc.clear_pending(cur_file)
        except Exception:
            pass
        try:
            self.page_thumbs.clear_document()
            self.page_thumbs.load_document(cur_file)
            self._hist_pages_baseline()            # 261012-10(§4.6.8): 쪽 편집 되돌리기 기준
        except Exception:
            pass

    # ── 260902-6: 폴더 인덱싱 진행 창(검색 SOT §4.4) ─────────────────────
    def _probe_info_cached(self, path: str, size: int, mtime: float):
        """260906-4: 인덱스에 적어 둔 목록 조사 값 → (enc, has_toc, auth, signed) 또는 None(서명 261010-27).

        읽기 전용 조회 하나라 비용이 거의 없다(파일을 열지 않는다). 연결은 한 번 만들어
        재사용하고, 실패하면 조용히 None — 캐시가 없을 뿐 동작은 그대로다."""
        idx = getattr(self, "_probe_idx", None)
        if idx is None:
            import time as _t
            if _t.monotonic() < self.__dict__.get("_probe_idx_retry", 0.0):
                return None                    # 261201-6: 방금 잠겨서 못 열었다 — 보이는 줄마다 다시 200ms 를 기다리지 않는다
            try:
                from viewer.indexer import PdfIndex
                # 260906-6(응답성 SOT §4 ⑤): UI 스레드 연결은 **기다리지 않는다** —
                #   못 읽으면 '모름'(None)일 뿐이고, 그 파일은 워커가 한 번 더 본다.
                idx = self._probe_idx = PdfIndex(self._db_path,
                                                 busy_ms=PdfIndex.BUSY_MS_UI)
            except Exception:
                self._probe_idx = None
                # 261201-6(응답성 SOT §4 ⑤): 색인이 있는데 못 열었으면(배경 색인이 쓰기를 쥠 — 연결 때 표 맞추기가 쓰기라
                #   `BUSY_MS_UI` 를 다 기다린다) 잠깐 다시 열지 않는다. 종전에는 보이는 파일마다 200ms 씩 쌓였다(3천 파일 폴더를 열 때).
                #   색인이 아직 없으면(첫 실행) 확인이 싸므로 그대로 — 생기면 다음 조회가 연다
                if Path(self._db_path).exists():
                    self._probe_idx_retry = _t.monotonic() + self.PROBE_IDX_RETRY_S
                return None
        try:
            return idx.probe_get(path, size, mtime)
        except Exception:
            return None

    def _on_probe_progress(self, done: int, total: int, name: str):
        """260906-4: 목록 조사 진행 — 인덱싱 창을 이어 쓰고 상태바에도 남긴다.

        사용자 보고(260906): 인덱싱 창이 닫힌 뒤에도 한동안 휠이 버벅이는데 아무 표시가
        없어 '작업이 없는데 느리다'로 보였다. 조사도 같은 창·상태바에 드러낸다."""
        self._probe_busy = (total > 0 and done < total)
        dlg = getattr(self, "_indexing_dialog", None)
        if dlg is None and self._probe_busy:
            # 260906-5(응답성 SOT §4 ④): 인덱싱이 없어도 조사만으로 **같은 창**을 띄운다.
            #   상태바만 바뀌면 사용자는 멈춘 것으로 본다(260906 보고).
            try:
                from viewer.widgets.indexing_dialog import IndexingDialog
                dlg = IndexingDialog(self, Path(self._folder).name if self._folder else "")
                self._indexing_dialog = dlg
                dlg.start()
            except Exception:
                dlg = None
        if dlg is not None and self._probe_busy:
            try:
                dlg.set_phase(tr("목록을 조사하는 중입니다"),
                              tr("파일 목록에 붙일 표식(암호화·책갈피 유무)을 확인하는 중입니다. "
                              "<b>진행 중에는 목록 스크롤이 잠깐 끊길 수 있습니다.</b> "
                              "한 번 조사한 파일은 다시 조사하지 않습니다."),
                              tr("PolyPinax — 목록 조사"))
                dlg.on_progress(done, total, name)
            except Exception:
                pass
        if total > 0:
            self.status.showMessage(tr('목록 조사 {done} / {total}{v}').format(done=done, total=total, v=f' — {name}' if name else ''),
                                    4000)

    def _on_probe_finished(self):
        self._probe_busy = False
        self.status.clearMessage()
        if not getattr(self, "_index_busy", False):
            self._close_indexing_dialog()

    def _attach_indexing_dialog(self, worker):
        """폴더 단위 인덱싱이면 진행 창을 붙인다(단일 파일 인덱싱은 상태바만)."""
        if getattr(worker, "single_file", None) is not None:
            return
        self._close_indexing_dialog()
        try:
            from viewer.widgets.indexing_dialog import IndexingDialog
            folder = getattr(worker, "folder", None)
            dlg = IndexingDialog(self, Path(folder).name if folder else "")
            self._index_busy = True
            # 260906-5(응답성 SOT §4 ①): 파일을 여는 작업은 한 번에 하나만 — 인덱싱 중에는
            #   목록 조사를 멈춘다. 인덱싱이 probe_cache 를 채우므로 끝난 뒤엔 대개 할 일이 없다.
            self._set_probe_paused(True)
            worker.progress.connect(dlg.on_progress)
            # 260906-4: 인덱싱이 끝나도 **목록 조사가 남아 있으면 창을 닫지 않는다**
            #   (닫혀 있는데 느리면 사용자는 원인을 알 수 없다 — 260906 보고).
            worker.finished.connect(self._on_index_phase_done)
            worker.error.connect(lambda _e: self._on_index_phase_done())
            self._indexing_dialog = dlg
            dlg.start()
        except Exception:
            self._indexing_dialog = None

    def _set_probe_paused(self, on: bool) -> None:
        for _bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
            if _bt is not None:
                try:
                    _bt.set_probe_paused(on)
                except Exception:
                    pass

    def _on_index_phase_done(self):
        """인덱싱 단계 종료 — 멈춰 둔 목록 조사를 풀고, 남아 있으면 같은 창을 넘긴다."""
        self._index_busy = False
        self._set_probe_paused(False)         # 260906-5: 이제 조사 차례
        if getattr(self, "_probe_busy", False):
            dlg = getattr(self, "_indexing_dialog", None)
            if dlg is not None:
                try:
                    dlg.set_phase(tr("목록을 조사하는 중입니다"),
                                  tr("파일 목록에 붙일 표식(암호화·책갈피 유무)을 확인하는 중입니다. "
                                  "<b>진행 중에는 목록 스크롤이 잠깐 끊길 수 있습니다.</b> "
                                  "한 번 조사한 파일은 다시 조사하지 않습니다."),
                                  tr("PolyPinax — 목록 조사"))
                except Exception:
                    pass
            return
        self._close_indexing_dialog()

    def _close_indexing_dialog(self):
        dlg = getattr(self, "_indexing_dialog", None)
        self._indexing_dialog = None
        if dlg is not None:
            try:
                dlg.on_finished()
            except Exception:
                pass

    def _on_folder_relocated(self, old: str, new: str):
        """261211-204(§4.7.14): 앱 안에서 폴더 이름을 바꾸거나 옮겼다 — 폴더 경로를 기억하는 것들. 파일 쪽은 `_on_files_relocated`."""
        from viewer.pathutil import moved_path
        self._saved_paths_follow(lambda p: moved_path(p, old, new), folder=True)
        link = getattr(self, "_instance_link", None)
        if link is not None:                                 # 261211-231: 다른 창도 — 안 알리면 그 창이 저장할 때 옛 경로로 덮는다
            import threading                                 # 배경 — 답하지 않는 창을 메인이 기다리지 않는다(응답성 SOT §4.4)
            threading.Thread(target=link.broadcast, args=({"op": "folder_moved", "path": str(old), "page": str(new)}, self._PEER_UPDATE_REPLY_MS),
                             name="folder-moved", daemon=True).start()
        from viewer.widgets.title_view import folder_moved
        folder_moved(self, old, new)                         # 발표 SOT §6.11: 타이틀의 세미나 폴더(배경) — 저장 폴더 설정을 고친 뒤에(261211-228)

    def _saved_paths_follow(self, at, folder: bool = False, save: bool = True) -> None:
        """261211-205(§4.7.14): 즐겨찾기·최근 폴더·최근 파일이 새 자리를 따라간다 — PDF·사진 두 모드 목록 모두. `at(경로)` = 새 경로(아니면 None).
        설정이 쥔 저장·시작 폴더(`settings_store.follow_paths` — 키 표도 거기, 261211-231)·두 모드의 마지막 자리도, 열린 환경설정 창까지.
        `folder` = 폴더가 바뀜. 바뀐 것이 있을 때만 저장한다 — `save=False` 는 다른 창이 알려 온 것(기억만 고친다)."""
        hit = []

        def to(p):
            n = at(str(p)) if p else None
            if n is None or n == p:
                return p
            hit.append(n)
            return n
        pic = self._photo_prefs()
        other = getattr(self, "_photo_pdf_lists", None) if getattr(self, "_photo_mode", False) else None
        lists = [(getattr(self, "_" + k, None), (other or {}).get("_" + k) if other is not None else pic.get(k))
                 for k in ("favorites", "recent_folders", "recent_files")]
        for fav in [f for two in lists[0] for f in (two or []) if isinstance(f, dict)]:
            n0 = len(hit)
            was = fav.get("file")
            for k in ("file", "folder"):
                if fav.get(k):
                    fav[k] = to(fav[k])
            if fav.get("kind") == "file" and was and fav["file"] != was:
                fav["folder"] = str(Path(fav["file"]).parent)
            if len(hit) > n0 and fav.get("rel"):
                fav["rel"] = self._fav_rel(fav["file"] if fav.get("kind") == "file" else fav["folder"])
        for two in lists[1:]:
            for lst in two:
                if lst:
                    lst[:] = [to(p) for p in lst]
        bak = pic.get("warp_backup_dir")
        settings_store.follow_paths(self._prefs, to)
        if self._photo_prefs().get("warp_backup_dir") != bak:
            self._photo_sync_backup_dir()
        if folder and not str(self._prefs.get("presentation_title_dir") or "").strip():
            from viewer.title_styles import default_root     # 261211-228(발표 SOT §6.11): 타이틀 저장 폴더의 처음 자리를 바꿨다
            if os.path.isdir(at(str(default_root())) or ""):
                self._prefs["presentation_title_dir"] = to(str(default_root()))
        for rec in (self.__dict__.get("_photo_mode_last") or {}).values():      # 두 모드의 마지막 자리(사진 보기 SOT §6.1)
            for d, k in (((rec or {}).get("last_open"), "path"), ((rec or {}).get("last_main"), "file_path"), (rec, "last_folder")):
                if isinstance(d, dict) and d.get(k):
                    d[k] = to(d[k])
        self._tag_export_last = to(self.__dict__.get("_tag_export_last") or "")
        dlg = self.__dict__.get("_settings_dialog")
        if dlg is not None:
            try:
                dlg.follow_paths(at)
            except (RuntimeError, AttributeError):           # 이미 닫아 지운 창
                pass
        if hit:
            self._refresh_favorites_menu()
            self._refresh_recent_menu()
            self._refresh_recent_files_menu()
            if save:
                self._save_settings_now()

    def _on_files_relocated(self, pairs: list):
        """260901-2: 책갈피 트리에서 파일을 복사/이동한 뒤 처리.

        pairs = [[old, new], ...] — old 가 "" 면 복사(원본 유지). 이동이면 옛 경로의
        검색 인덱스를 지우고 새 경로를 인덱싱하며, 메인 뷰어가 옮겨진 파일을 보고
        있었다면 새 경로로 다시 연다(핸들은 트리가 이미 풀어 둔 상태)."""
        self._cold_follow([(o, n) for o, n in pairs if o])   # 261201-26: 데우는 중인 열기도 새 경로로(응답성 SOT §4.9)
        self._pres_view_rehome(pairs)          # 261205-31(발표 SOT §6.6): 파일별 발표 보기 기억도 새 경로로
        self._trail_relocated(pairs)           # 261211-207(입력 SOT §3.2.8): 보던 자리도 새 경로로
        self._rh_relocated(pairs)              # 261205-54(열람 이력 SOT §4.2): 열린 세션·본 위치 캐시도 새 경로로
        self._notes_relocated(pairs)           # 261211-57(노트 SOT §4.3): 열린 노트창도 새 경로로
        self._edits_relocated([(o, n) for o, n in pairs if o])       # 261211-227(§4.7.14): 저장 안 한 편집이 새 경로를 따라가는 한 길
        from viewer import video_resume
        video_resume.relocated(pairs)          # 261211-179(동영상 보기 SOT §4.25): 이어 보기 자리도 새 경로로
        # 261008-1(§4.7.14): 이동·이름 변경은 본문이 그대로다 → 색인은 **경로만** 고친다.
        #   종전에는 옛 행을 지우고 새로 색인했다 — 그 사이 검색에서 빠지고, 새 색인 작업이 진행 중인
        #   다른 색인(방금 더한 파일들)을 취소했다(한 번에 하나). 색인에 없던 파일만 새로 색인한다.
        # 261211-205: PDF 만의 것(본문 색인·기억 암호·저장 전 크롭 등)에는 PDF 짝만 — 사진 폴더는 짝이 수만 개다
        pdf_pairs = [(o, n) for o, n in pairs if str(n).lower().endswith(".pdf")]
        to_index = []
        try:
            # 261008-1: 종전 `Indexer` 는 **없는 이름**이라 ImportError 를 except 가 삼켜, 이동 뒤 옛 행이
            #   한 번도 지워지지 않았다(검색에 옛 경로가 남았다). UI 스레드 연결은 기다리지 않는다(응답성 §4 ⑤) —
            #   잠겨 있으면 아래에서 새로 색인하는 쪽으로 넘어간다.
            from viewer.indexer import PdfIndex
            idx = PdfIndex(self._db_path, busy_ms=PdfIndex.BUSY_MS_UI)
            try:
                for old, new in pdf_pairs:
                    if not old or not idx.rename_file(Path(old), Path(new)):
                        to_index.append(new)
            finally:
                idx.close()
        except Exception:
            to_index = [n for _o, n in pdf_pairs]
        # 261012-13(검색 SOT §3): 색인이 도는 중(방금 연 폴더)이면 **끝난 뒤에** 색인한다 — 새 작업을 바로 걸면
        #   진행 중인 폴더 색인을 취소해(한 번에 하나) 나머지 파일이 검색에서 빠졌다(열자마자 이름 변경, 실측).
        if to_index and getattr(self, "_index_workers", None):
            self._index_after = list(getattr(self, "_index_after", []) or []) + [str(n) for n in to_index]
            to_index = []
        for new in to_index:                    # 새 경로는 검색에 다시 포함
            try:
                self._index_single_file(Path(new))
            except Exception:
                pass
        if len(pairs) > 2000:                    # 261211-205: 짝이 수만 개면 여기서 화면을 한 번 — 사용자 입력은 받지 않는다
            from PyQt6.QtCore import QEventLoop as _EL
            QApplication.processEvents(_EL.ProcessEventsFlag.ExcludeUserInputEvents)
        # 261008-1(§4.7.14): 꾸밈·사진·하이퍼링크 사이드카 키(상대경로)도 새 이름으로
        self._rehome_sidecars([(o, n) for o, n in pairs if o])
        # 261105-8(§4.7.14): 경로 키 기록(OCR·고른 낱말·고친 글·하이라이트)도 새 이름으로 — 배경
        self._carry_records([(o, n) for o, n in pairs if o], copy=False)
        self._bizcard_follow([(o, n) for o, n in pairs if o])   # 명함 SOT §5.7·명함찾기 SOT §5.9(P4): 명함 DB 의 정리본 경로도 — 배경
        try:
            from viewer import sign_drafts             # 보안 SOT §3.10 — 서명 자리 기록도 새 경로로
            sign_drafts.relocate([(o, n) for o, n in pdf_pairs if o])
        except Exception:
            pass
        # 261103-2(단어장 SOT §11.1): 이 PDF 의 사전 선택(`dict_file_off`, norm_key)도 새 이름으로
        try:
            self._relocate_dict_file_sel(pdf_pairs)
        except Exception:
            pass
        # 261211-246: '이 파일은 다시 묻지 않음' 답(텍스트 창 SOT §5.4.1 글자층 넣기 · 영상·음성 SOT §1.11 읽기 전 OCR)도
        from viewer.pathutil import norm_key as _nk
        for memo in filter(None, (self._prefs.get(k) for k in ("ocr_layer_save", "read_ocr_offer"))):
            for old, new in pdf_pairs:
                if old and _nk(old) in memo:
                    memo[_nk(new)] = memo.pop(_nk(old))
        moved = {os.path.normcase(os.path.normpath(str(o))): str(n) for o, n in pairs if o}
        if moved:                                # 261211-205: 즐겨찾기·최근 파일도
            self._saved_paths_follow(lambda p: moved.get(os.path.normcase(os.path.normpath(p))))
        # 261017-15(§4.7.14, 점검): 기억 암호(경로+크기 키)와 저장 전 크롭(경로 키)도 새 이름으로
        for old, new in pdf_pairs:
            if not old:
                continue
            try:
                from viewer import secure_store, page_crop
                secure_store.relocate(old, new)
                page_crop.relocate(old, new)
                from viewer import doc_meta                  # 261107-31(§4.12): 저장 안 한 문서 정보 고침도
                doc_meta.relocate(old, new)
                from viewer import form_fill as _ffr        # 261128-13(편집 꾸밈 SOT §4.6.14): 저장 안 한 서식 체크박스도
                _ffr.relocate(old, new)
            except Exception:
                pass
        # 메인 뷰어가 옮겨진 파일을 보고 있었으면 새 경로로 재로드
        try:
            from viewer.pathutil import norm_key            # SOT §7.0 표준 키
            cur = self.main_view.current_file() if self.main_view else None
            if cur:
                ck = norm_key(cur)
                for old, new in pairs:
                    if old and norm_key(old) == ck and Path(new).exists():
                        page = self.main_view.current_page()
                        self._load_main(HistoryItem(str(new), int(page), "", "bookmark"))
                        break
        except Exception:
            pass
        self._refresh_search_scope()

    def _rehome_sidecars(self, pairs, copy: bool = False):
        """261008-1(마스터 §4.7.14): 옮기거나 이름을 바꾼(261105-8: 복사한) 파일의 꾸밈·사진(`page_meta.json`)과
        하이퍼링크(`hyperlinks.json`)를 새 키로. 키가 폴더 기준 상대경로라 옮기지 않으면 **사라진 것처럼** 보인다.
        연 폴더 밖으로 나간 파일은 그 폴더의 사이드카로 옮긴다(261105-8 — 종전에는 그대로 두어 잃었다, 사진은 261105-5 부터).

        저장하지 않은 꾸밈이 있으면(`_edit_dirty`) 연 폴더 사이드카는 디스크에 쓰지 않는다 — 메모리에서만 옮기고,
        쓰는 것은 그 편집을 저장할 때다(이름 변경이 편집을 대신 저장하면 안 된다)."""
        if not pairs:
            return
        import os
        from viewer import file_carry
        from viewer.pathutil import norm_key
        from viewer.page_meta import PageMetaStore
        from viewer.hyperlinks import HyperlinkStore
        root = str(self._folder) if getattr(self, "_folder", None) else ""

        def inside(p):
            if not root:
                return False
            try:
                return norm_key(os.path.commonpath([root, str(p)])) == norm_key(root)
            except ValueError:
                return False
        for getter, cls in ((self._ensure_page_meta_store, PageMetaStore), (self._ensure_hyperlink_store, HyperlinkStore)):
            try:
                st = getter()
            except Exception:
                st = None
            if st is None or not hasattr(st, "rename_file"):
                continue
            dests = {}

            def dest_for(folder, _cls=cls, _d=dests):
                if folder not in _d:
                    _d[folder] = _cls(Path(folder))
                return _d[folder]
            for ch in file_carry.carry_sidecars(st, pairs, copy, inside, dest_for):
                if ch is st and getattr(self, "_edit_dirty", False):
                    continue
                try:
                    ch.save()
                except Exception:
                    pass

    def _carry_records(self, pairs, copy: bool):
        """261105-8(마스터 §4.7.14): 경로 키 기록(OCR·어휘·고른 낱말·고친 글·하이라이트)을 새 경로로 — 배경(`_file_op_bg`).
        메모리의 'OCR 다시 읽은 쪽'(`_text_force_ocr`)·저장 안 한 OCR 목록도 맞춘다."""
        pairs = [(str(o), str(n)) for o, n in (pairs or []) if o and n]
        if not pairs:
            return
        from viewer import file_carry
        e = None
        problems = []
        try:
            e = self._file_op_bg(lambda: file_carry.carry_records(pairs, copy=copy, problems=problems),
                                 tr("OCR·작업 결과 복사 중…") if copy else tr("OCR·작업 결과 옮기는 중…"),
                                 title=tr("작업 결과 복사") if copy else tr("작업 결과 옮기기"))   # 261211-81 K29: 종전 기본 제목 '원본에 저장'
        except Exception as ex:                        # noqa: BLE001
            e = ex
        if e is not None:
            self.status.showMessage(tr('OCR·작업 결과를 새 파일로 옮기지 못했습니다: {e}').format(e=e), 8000)
        elif problems:                                 # 261211-81 K29(노트 SOT §9.7): 건너뛰거나 못 옮긴 관련자료 폴더
            self.status.showMessage(tr("관련자료 폴더를 옮기지 못했습니다: {names}").format(names=", ".join(problems)), 8000)
        forced = getattr(self, "_text_force_ocr", None)
        if forced:
            for o, n in pairs:
                hit = {(f, p) for (f, p) in forced if str(f) == o}
                if not copy:
                    forced -= hit
                forced |= {(n, p) for (_f, p) in hit}
        try:
            self._pending_refresh()                    # 저장 안 한 OCR 목록 — 새 키로 다시 센다(배경)
        except Exception:
            pass
        try:
            self._refresh_study_panel(self.main_view.current_page())
        except Exception:
            pass

    def _on_files_copied(self, pairs: list):
        """261105-8(마스터 §4.7.14, 사용자 결정 '작업 결과는 복사, 태그는 지금대로'): 책갈피창·사진 복사가 끝난 뒤 —
        pairs = [[원본, 사본], ...]. 사본에도 OCR·고친 글·하이라이트·고른 낱말·꾸밈·하이퍼링크를. 색인·본문은 `filesRelocated` 가 맡는다.
        태그도 따라간다(태그 SOT §6.1-⑥, 261111-7 사용자 지시 — 종전 '물려주지 않음' 을 바꿈)."""
        pairs = [(str(o), str(n)) for o, n in (pairs or []) if o and n]
        if not pairs:
            return
        self._rehome_sidecars(pairs, copy=True)
        self._carry_records(pairs, copy=True)
        self._carry_tags(pairs)
        self._rh_copied(pairs)                 # 261205-54(열람 이력 SOT §4.2): 사본도 본 위치 캐시에

    def _carry_tags(self, pairs, drop_meta: bool = False) -> int:
        """앱 안에서 만든 새 파일에 원본의 해시태그를 따라붙인다(태그 SOT §6.1-⑥) — 복사(`_on_files_copied`)와 새 파일을 만드는
        저장·사본(다른 이름으로 저장·평탄화·용량 줄인·개인정보 지운·공유용 사본, 261111-10) 모두 이 한 길. 바뀐 파일 수.
        `drop_meta` — 정보를 지운 사본(공유용·PDF 가림 — 사진 평탄화는 따라감, 261111-26 덧붙임)은 사진 기본 정보 태그를 넘기지 않는다(261111-26)."""
        store = getattr(getattr(self, "bookmark_tree", None), "_tags", None)
        pairs = [(str(o), str(n)) for o, n in (pairs or []) if o and n and os.path.normcase(str(o)) != os.path.normcase(str(n))]
        if store is None or not pairs:
            return 0
        n_changed = 0
        with store.bulk():
            for o, n in pairs:
                n_changed += 1 if store.copy_tags(o, n, drop_meta=drop_meta) else 0
        if n_changed:
            try:
                self.bookmark_tree.refresh_tag_labels()
            except Exception:
                pass
        return n_changed

    # ===== 260908-2: 텍스트 창 (텍스트 창 SOT) =====================
    def _wire_text_panel(self):
        tp = self.text_panel
        tp.lineFocused.connect(self._on_text_line_focused)
        tp.currentLineShown.connect(self._on_text_current_shown)    # 261203-3(텍스트 창 SOT §11.6)
        tp.widthWanted.connect(self._fit_text_panel_width)          # 261203-5(텍스트 창 SOT §11.5 폭)
        tp.stylesEdited.connect(self._on_text_styles_edited)        # 261204-31(텍스트 창 SOT §3.4): '스타일 수정' [확인]
        # 260912-7(§2.7) → 261204-9(SOT §6.1): 토글 — 전부 칠해져 있으면 잘라 지우고 아니면 칠한다
        tp.highlightToggled.connect(lambda pg, rs: self._hl_toggle(pg, rs))
        tp.lineEdited.connect(self._on_text_line_edited)
        # 261211-132(동영상 보기 SOT §4.19, 텍스트 창 SOT §2.4): 동영상 자막 목록 — 시각 여백·자막으로 적용·보기·줄 옮김
        from viewer import video_text as _vt
        tp.gutterClicked.connect(lambda i: _vt.on_gutter(self, i))
        tp.applySubsRequested.connect(lambda: _vt.apply_translation(self))
        tp.trViewChanged.connect(lambda k: _vt.on_view(self, k))
        tp.edit.cursorPositionChanged.connect(lambda: _vt.on_cursor(self, tp))
        tp.applyToPdfRequested.connect(self._on_text_apply_pdf)
        tp.bookmarkFromHighlight.connect(self._on_text_make_bookmarks)
        tp.exportWordRequested.connect(self._on_text_export_word)
        try:    # 260908-5: 표 인식 결과를 index.db 에 남겨 다음 실행에도 재사용
            from viewer import text_extract2 as _tx0
            _tx0.set_table_cache_db(self._db_path)
        except Exception:
            pass
        # 261204-6(SOT §6.1): 하이라이트는 본문 획 하나 — 지우기도 획으로, 획이 바뀌면 원문 칸·번역창을 다시 칠한다
        tp.highlightCut.connect(lambda pg, rs: self._hl_cut(pg, rs))       # 261204-9: 우클릭 '하이라이트 지우기' — 잘라내기
        tp.highlightClearPage.connect(lambda pg: self._hl_clear_page(pg))   # 261205-2: '이 쪽 하이라이트 모두 지우기'
        for _mv in self._mv:
            _mv.strokesChanged.connect(self._sync_text_hl_soon)
        tp.ocrRequested.connect(self._on_text_need_ocr)
        tp.cardMemoEdited.connect(self._on_card_memo_edited)     # 261118(텍스트 창 SOT §2.2): 명함 메모 칸
        tp.pageStepRequested.connect(self._on_text_page_step)    # 261129-10(텍스트 창 SOT §4.1): 첫·끝 줄에서 앞·뒤 쪽
        try:    # 261103-15(텍스트 창 SOT §5.1.5): 본문의 줄 상자를 끌어 늘리면 늘린 띠를 읽어 그 줄에 넣는다
            self.main_view.panelRectStretched.connect(self._on_text_rect_stretched)
        except Exception:
            pass
        try:
            tp.set_styles(self._prefs.get("text_panel_styles") or {})
            tp.set_translate_direction(str(self._prefs.get("text_translate_dir") or "auto"))   # 261202-1(SOT §11)
            tp.set_translate_mode(str(self._prefs.get("text_translate_mode") or "side"))      # 261203-3(SOT §11.5)
            tp.set_translate_enabled(bool(self._prefs.get("text_translate", True)))
        except Exception:
            pass

    def _text_store(self):
        from viewer.text_fix_store import store
        return store()

    def _text_card_sync(self, photo):
        """텍스트 창 SOT §2.2: 본문 사진이 명함 정리본(앞·뒤)이면 명함 메모 칸, 아니면 숨김. 명함 DB 는 읽기 전용으로 잠깐."""
        tp = getattr(self, "text_panel", None)
        if tp is None or not hasattr(tp, "set_card"):
            return
        card = None
        if photo:
            try:
                from viewer.bizcard import people
                card = people.card_for_path(str(photo))
            except Exception:
                card = None
        tp.set_card(card)

    def _on_card_memo_edited(self, card_id: int, memo: str):
        """텍스트 창 명함 메모 → 명함 DB(명함찾기 창과 같은 칸). 명함 글은 로그에 싣지 않는다(명함 SOT §2.1)."""
        try:
            from viewer.bizcard import people
            people.set_memo(card_id, memo)
        except Exception as e:
            self.status.showMessage(tr("명함 메모를 저장하지 못했습니다 ({kind})").format(kind=type(e).__name__), 6000)

    def _reload_text_panel(self):
        """현재 쪽의 줄 목록을 뽑아 텍스트 창에 넣는다(SOT §3).

        텍스트 창이 보이지 않으면 아무 것도 하지 않는다 — 쪽을 넘길 때마다 쓰지도 않을
        추출을 돌리면 그만큼 느려진다(응답성 SOT §4 ⑥)."""
        tp = getattr(self, "text_panel", None)
        if tp is None or self.search_tabs.currentWidget() is not tp:
            return
        mv = self.main_view
        cur = mv.current_file() if mv else None
        from viewer import video_text
        if cur and mv._doc is not None and video_text.is_video(self):     # 261211-132(동영상 보기 SOT §4.19 의 1): 동영상 — 자막 목록
            self._text_card_sync(None)
            video_text.fill(self, tp)
            return
        tp.set_sub_mode(False)
        is_photo = bool(cur and mv._doc is not None and getattr(self, "_photo_mode", False) and self._is_photo_path(cur))
        self._text_card_sync(cur if is_photo else None)    # 261118(텍스트 창 SOT §2.2): 명함 정리본이면 메모 칸
        if is_photo:
            self._photo_text_reload(cur)                   # 261104-10(사진 보기 SOT §4.34): 사진 — 우리 OCR 낱말만
            return
        self._text_apply_sync()                           # 261116-29: [PDF 에 반영] 켜기·끄기는 한 곳
        if not cur or not str(cur).lower().endswith(".pdf") or mv._doc is None:
            tp.set_page("", 0, [], tr("PDF 를 먼저 여세요."))
            return
        page = mv.current_page()
        note = ""
        # 261205-32(점검 M6): 일꾼 인자는 발표 우측 패널과 같은 도우미 하나(_text_page_worker_args)
        kw, has_layer = self._text_page_worker_args(mv._doc.doc, cur, page)
        if not has_layer and not kw["ocr_text"]:
            note = (tr("이 쪽은 스캔본이라 글자가 없습니다. "
                    "[단어장 생성] 으로 이 문서를 읽으면 여기에 글이 나옵니다."))
        # 260908-3(감사): 추출을 **워커로** 옮긴다. 표 인식이 큰 문서의 첫 쪽에서 7.4초라
        #   메인에서 돌리면 쪽을 넘길 때마다 창이 멈췄다(응답성 SOT §4 ①②·§5 #1).
        from viewer.workers import TextPageWorker, run_in_thread
        prev = getattr(self, "_text_worker", None)
        if prev is not None:
            try:
                prev.request_cancel()
            except Exception:
                pass
        self._text_token = getattr(self, "_text_token", 0) + 1
        tok = self._text_token
        tp.set_busy(tr('p.{page} 읽는 중…').format(page=page + 1) if not note else note)
        # 260908-5(응답성 SOT §4 ①): 인덱싱이 도는 동안에는 표 인식을 미룬다(kw["cached_only"]) —
        #   둘 다 GIL 을 오래 쥔다. 미룬 것은 인덱싱이 끝나면 다시 뽑는다.
        self._text_tables_deferred = kw["cached_only"]
        w = TextPageWorker(cur, page, token=tok, **kw)
        self._text_worker = w
        w.done.connect(lambda pg, rows, t, _w=w:
                       self._on_text_rows(cur, pg, rows, t, note,
                                          getattr(_w, "noise", 0)))
        w.error.connect(lambda msg, t: tp.set_busy(tr('읽지 못했습니다: {msg}').format(msg=msg))
                        if t == self._text_token else None)
        w.finished.connect(lambda: setattr(self, "_text_worker", None))
        run_in_thread(w, self._thread_keep)

    def _on_text_rows(self, path, page, rows, token, note="", noise=0):
        """워커가 뽑아 온 줄을 창에 넣는다 — **마지막 요청만** 쓴다(쪽을 빨리 넘길 때)."""
        if token != getattr(self, "_text_token", 0):
            return
        tp = getattr(self, "text_panel", None)
        if tp is None:
            return
        rows = list(rows or [])
        # 고쳐 둔 줄을 얹는다(SOT §5.1 ①). 260908-6: 줄 번호가 아니라 **자리로 되맞춘다**
        #   — 잡음 거르기·표 옵션으로 목록이 달라져도 고침이 제 줄에 붙는다(SOT §5.1.1).
        #   260913-4(SOT §5.1.3): 합친 줄은 **원래 자리들**로 찾아 다시 합친다 — 종전
        #   `remap` 은 합친 사각형·합친 글을 찾다가 조용히 실패해 합친 줄이 풀렸다.
        st_ = {}
        rows = self._text_store().apply_to_rows(path, page, rows, stats=st_)
        if noise and not note:   # 260908-6(SOT §3.5): 조용히 빼지 않는다
            note = tr('p.{page} · {n}줄 · 잡음 {noise}줄 숨김').format(page=page + 1, n=len(rows), noise=noise)
        # 260913-6(SOT §5.1.4): 원천이 바뀌어 겹침으로도 못 찾은 고침 — 조용히 숨기지 않는다
        if st_.get("unmatched") and not self._text_store().is_applied(path, page):
            note = tr('{v}옛 고침 {unmatched}개가 지금 줄과 맞지 않습니다').format(v=note + ' · ' if note else '', unmatched=st_['unmatched'])
        self._text_mt_remember(tp, path)
        tp.set_page(path, page, rows, note)
        self._migrate_text_hl(path, page)        # 261204-6(SOT §6.1): 옛 텍스트 창 하이라이트 → 본문 획(한 번)
        self._sync_text_hl()

    def _text_mt_remember(self, tp, path) -> None:
        """261203-15(텍스트 창 SOT §11.8): 열기 암호를 물은 PDF 의 번역은 번역 기억에 남기지 않는다.
        본문에 열린 그 문서로 판단 — 같은 파일인지 확인할 수 없으면 남기지 않는다(안전한 쪽)."""
        try:
            doc = getattr(self.main_view, "_doc", None)
            same = doc is not None and os.path.normcase(os.path.abspath(str(doc.path))) == \
                os.path.normcase(os.path.abspath(str(path)))
            tp.tr_pane.set_remember(bool(same and not getattr(doc, "password_protected", False)))
        except Exception:
            try:
                tp.tr_pane.set_remember(False)
            except Exception:
                pass

    def _view_ocr_words(self, path, page: int):
        """이 쪽에 쓸 **우리 OCR** `(낱말목록, dpi)` — 본문·텍스트 창·Word 가 함께 쓴다.

        판단은 `text_extract2.pick_ocr_words` 한 곳이 한다(텍스트 창 SOT §3.1, 260913-6 사용자 결정
        "우리 OCR로 통일"). 쓸 만한 글자층이 있는 쪽은 사용자가 [OCR 다시 읽기] 하지 않았으면 그대로
        둔다 — 디지털 PDF 의 글자층은 어떤 OCR 보다 정확하다(텍스트 창 SOT §3.1)."""
        try:
            mv = self.main_view
            if mv is None or mv._doc is None:
                return ([], 0)
            if getattr(self, "_photo_mode", False) and self._is_photo_path(path):
                return self._photo_view_words(path) if int(page) == 0 else ([], 0)   # 261104-14(사진 보기 SOT 4.39): 사진 위 글자 고르기
            return self._ocr_words_in(mv._doc.doc, path, page)
        except Exception:
            return ([], 0)

    def _ocr_words_in(self, doc, path, page: int):
        """261205-32: 문서 `doc` 의 이 쪽에 쓸 **우리 OCR** `(낱말목록, dpi)` — 판단은 `pick_ocr_words` 한 곳
        (본문 `_view_ocr_words`·발표 우측 패널이 함께 쓴다, 텍스트 창 SOT §3.1)."""
        try:
            from viewer import text_extract2 as _tx
            forced = getattr(self, "_text_force_ocr", None) or set()
            return _tx.pick_ocr_words(
                doc, int(page),
                lambda k: (self._ocr_page_words(path, k), self._ocr_page_dpi(path, k)),
                forced=(str(path), int(page)) in forced)
        except Exception:
            return ([], 0)

    def _text_page_worker_args(self, doc, path, page: int):
        """261205-32(점검 M6, 응답성 SOT §4.4): `TextPageWorker` 인자(token 뺀 것) 하나 — 텍스트 창과 발표 우측 패널이 함께 쓴다.
        `(kwargs, 글자층 있음)` 을 돌려준다. 문서 `doc` 은 부른 쪽이 연 것(메인 스레드)."""
        from viewer import text_extract2 as tx
        # 261211-12: 인자 만들기는 `tx.panel_kwargs` 한 곳 — 본문 mp3(배경)도 같은 함수(영상·음성 SOT §1.1)
        forced = getattr(self, "_text_force_ocr", None) or set()
        tp = getattr(self, "text_panel", None)
        return tx.panel_kwargs(
            doc, page, lambda k: (self._ocr_page_words(path, k), self._ocr_page_dpi(path, k)),
            lambda k: self._ocr_page_text(path, k),
            tables=(tp.tables_mode() if tp is not None else "lines"),   # 261204-17: '표·그림 생략'
            join_lines=(tp.join_lines() if tp is not None else False),
            cached_only=bool(getattr(self, "_index_workers", None)),   # 260908-5: 색인 중엔 표 인식을 미룬다
            forced=lambda k: (str(path), int(k)) in forced)

    def _study_read(self, fn, default):
        """261010-11(응답성 SOT §4 ⑤): 메인 스레드의 study.db 읽기는 **연결 하나를 다시 쓴다**.
        종전에는 쪽을 그릴 때마다 `StudyStore()` 를 2~3번 새로 열었는데, 열 때마다 스키마 스크립트
        (`CREATE … IF NOT EXISTS` — 쓰기 트랜잭션)와 PRAGMA 가 돌아 스캔본에서 OCR 워커가 같은 DB 에
        쓰는 동안 잠금·GIL 을 기다렸다(빌드 시험 T2 HM.pdf 첫 쪽 1.21초, `dbutil.tune`).
        메인 스레드가 아니면 종전처럼 새로 연다(sqlite 연결은 만든 스레드에서만 쓴다). 실패하면 연결을 버린다."""
        import threading as _th
        from viewer.study.study_store import StudyStore
        from viewer import dbutil as _db
        if _th.current_thread() is not _th.main_thread():
            try:
                st = StudyStore(busy_ms=_db.BUSY_MS_UI)
                try:
                    return fn(st)
                finally:
                    st.close()
            except Exception:
                return default
        try:
            st = getattr(self, "_study_ui_store", None)
            if st is None:
                st = StudyStore(busy_ms=_db.BUSY_MS_UI)
                self._study_ui_store = st
            return fn(st)
        except Exception:
            try:
                self._study_ui_store.close()
            except Exception:
                pass
            self._study_ui_store = None
            return default

    def _ocr_page_words(self, path, page: int):
        """study.db 에 저장된 OCR 낱말 상자(단어장 SOT 소유). 없으면 빈 목록."""
        from viewer.study.study_store import file_key_for
        return self._study_read(lambda st: st.get_page_words(file_key_for(str(path)), int(page)), [])

    def _ocr_page_dpi(self, path, page: int) -> int:
        from viewer.study.study_store import file_key_for
        return self._study_read(lambda st: int(st.get_page_dpi(file_key_for(str(path)), int(page)) or 0), 0)

    def _ocr_page_text(self, path, page: int) -> str:
        """study.db 에 저장된 OCR 결과(단어장 SOT 소유). 없으면 빈 문자열."""
        from viewer.study.study_store import file_key_for
        return self._study_read(lambda st: st.get_page_text(file_key_for(path), int(page)) or "", "")

    def _on_text_page_step(self, direction: int):
        """261129-10(텍스트 창 SOT §4.1): 텍스트 창 첫·끝 줄에서 더 갔다 → **본문의 한 쪽 넘김**을 그대로 부른다.

        본문 `↓`/`↑` 와 같은 신호(`pageStep`)라 넘김 목록 필터·2장 보기·사진 모드·파일 경계 물음(`_on_file_boundary`,
        입력 SOT §2.4)·가벼운 넘김 모으기가 모두 본문 그대로다. 새 쪽 줄은 늘 오던 길(`pageChanged` → 워커)로 온다.
        본문 쪽·파일이 그대로면(문서 끝·물음에서 '아니오') 텍스트 창의 자리 잡기 표식을 지운다."""
        tp = getattr(self, "text_panel", None)
        mv = self.main_view
        if tp is None:
            return
        if mv is None or getattr(mv, "_doc", None) is None:
            tp.cancel_page_step()
            return
        def _where(v):
            try:
                return (v.current_file(), v.current_page(), getattr(v, "_flip_pending", None))
            except Exception:
                return None
        before = _where(mv)
        try:
            mv.view.pageStep.emit(1 if direction > 0 else -1)
        except Exception:
            pass
        if _where(self.main_view) == before:
            tp.cancel_page_step()

    def _clear_doc_panes(self):
        """261203-7(텍스트 창 SOT §2.3, 단어장 SOT §11.6, 사용자 지시): 본문에 문서가 없다 — 오른쪽 창(텍스트·번역·명함 메모·단어장)을 비운다.
        늦게 오는 결과는 막는다: 텍스트 줄은 요청 표를 올리고, 번역은 빈 줄로 새 세대, 단어장은 `_study_pdf` 를 비운다."""
        self._text_token = getattr(self, "_text_token", 0) + 1
        tp = getattr(self, "text_panel", None)
        if tp is not None:
            try:
                tp.set_card(None)
                tp.set_sub_mode(False)                    # 261211-132: 동영상 자막 목록이던 것도 거둔다
                tp.set_page("", 0, [], tr("PDF 를 먼저 여세요."))
            except Exception:
                pass
        self._notes_doc_changed()        # 261211-57(노트 SOT §5.1): 문서가 없으면 노트창은 안내만
        self._study_pdf = None
        sp = getattr(self, "study_panel", None)
        if sp is not None:
            try:
                sp.set_page_words(0, [])
                sp.set_status("")
            except Exception:
                pass

    # ── 노트 (노트 SOT §5, 261211-57) — 켰을 때만 viewer.notes 를 들여온다 ──
    def _notes_on(self) -> bool:
        v = (getattr(self, "_prefs", {}) or {}).get("notes")
        return bool(v.get("on")) if isinstance(v, dict) else False

    def _notes_init(self):
        self._notes_ctl = None
        if self._notes_on():
            self._notes_prefs_changed()

    def _note_btn_init(self):
        """261211-57(노트 SOT §12.1): 탭 줄 왼쪽 칸 [모드][노트][명함] — PolyNote 아이콘. '노트 사용' 이 꺼져 있으면 숨김(노트 패키지는 들여오지 않음)."""
        from PyQt6.QtWidgets import QToolButton
        from PyQt6.QtCore import QSize
        from viewer.photo_controller import MODE_ICON_PX
        lay = self._ribbon.left_fill.layout() if getattr(self, "_ribbon", None) is not None else None
        if lay is None:
            self._note_btn = None
            return
        b = QToolButton(self._ribbon.left_fill)
        b.setObjectName("noteApp")
        b.setAutoRaise(True)
        b.setIconSize(QSize(MODE_ICON_PX, MODE_ICON_PX))
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        tip = tr("{name} — 노트를 따로 띄웁니다(날짜·프로젝트·파일별)").format(name="PolyNote")
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.clicked.connect(lambda _c=False: self._note_launch())
        bz, ph = getattr(self, "_bizcard_btn", None), (getattr(self, "_photo_other_btn", None) or getattr(self, "_photo_btn", None))   # 261211-95
        i = lay.indexOf(bz) if bz is not None and lay.indexOf(bz) >= 0 else (lay.indexOf(ph) + 1 if ph is not None and lay.indexOf(ph) >= 0 else 0)
        lay.insertWidget(i, b)
        self._note_btn = b
        from viewer.widgets.icons import bind_theme_refresh, note_app_icon
        bind_theme_refresh(b, lambda: b.setIcon(note_app_icon(size=MODE_ICON_PX)))
        b.setVisible(self._notes_on() if hasattr(self, "_prefs") else False)

    def _note_launch(self):
        """[노트] 아이콘 — PolyNote 를 따로(`main.py --note <지금 PDF>`). 이미 떠 있으면 그 창이 그 파일로."""
        from viewer.notes import standalone
        path = None
        try:
            path = self._rh_pane_pdf(getattr(self, "_active_pane", 0))
        except Exception:
            pass
        if self._notes_ctl is not None:
            self._notes_ctl.save_now()
        self._note_proc = standalone.launch(str(path) if path else "")
        if self._note_proc is None:
            QMessageBox.warning(self, "PolyNote", tr("노트 프로그램을 띄우지 못했습니다."))

    def _notes_prefs_changed(self):
        """켜면 노트 탭(텍스트 왼쪽), 끄면 저장하고 탭을 뺀다(노트는 남음)."""
        on = self._notes_on()
        if getattr(self, "_note_btn", None) is not None:
            self._note_btn.setVisible(on)
        va = (getattr(self, "_view_acts", {}) or {}).get("note")
        if va is not None:
            va.setVisible(on)                # 261211-70: 보기 탭 `노트` — 끄면 숨어 Ctrl+3 도 아무 일 없음
        if on:
            self._note_key_clash()           # 261211-82 K33: 끈 동안 그 키를 다른 일에 줬으면 살리지 않는다
        self._note_key_enable(on)
        c = getattr(self, "_notes_ctl", None)
        # 261211-70(노트 SOT §5.1·§13): 컨트롤러는 한 번 만들어 다시 쓴다 — 끄고 켤 때마다 새로 만들면 배경 줄이 늘었다(K8)
        if on and c is None:
            from viewer.notes.pane import NotesController
            c = self._notes_ctl = NotesController(self)
        if on and c.pane is None:
            c.attach()
            self._apply_view_scale("note", (self._prefs.get("view_scales") or {}).get("note", 1.0))   # 261211-77(입력 SOT §3.2)
        elif not on and c is not None and c.pane is not None:
            c.detach()
        elif on:
            c.sync_prefs()                   # 261211-57 P6(노트 SOT §14.1): 동기화 켜고 끄기

    def _panel_info_watch(self):
        """오른쪽 탭 칸이 보이거나 숨을 때(패널 끔·서랍 열고 닫음) 상태 줄 정보 줄을 다시 맞춘다(261211-88)."""
        from PyQt6.QtCore import QObject, QEvent

        class _W(QObject):
            def eventFilter(s, obj, ev):
                if ev.type() in (QEvent.Type.Show, QEvent.Type.Hide):
                    QTimer.singleShot(0, self._sync_panel_info)
                return False
        self._piw = _W(self)
        return self._piw

    def _panel_cur(self):
        """지금 보이는 오른쪽 탭(칸이 숨어 있으면 None)."""
        tabs = getattr(self, "search_tabs", None)
        return tabs.currentWidget() if tabs is not None and tabs.isVisible() else None

    def _sync_panel_info(self) -> None:
        """261211-88: 상태 줄 정보 줄 = 보이는 탭의 것만 — 텍스트 창 정보 줄·노트 [이력 (n)]."""
        cur = self._panel_cur()
        tp = getattr(self, "text_panel", None)
        if tp is not None:
            tp.info.setVisible(cur is tp)
        pane = getattr(getattr(self, "_notes_ctl", None), "pane", None)
        if pane is not None:
            pane.history.sync_toggle()

    def _attach_note_info(self, pane) -> None:
        """노트창을 붙일 때(NotesController.attach) — [이력 (n)] 을 상태 줄 정보 칸 맨 앞으로(261211-88, 노트 SOT §10)."""
        btn = pane.history.detach_toggle(gate=lambda p=pane: self._panel_cur() is p)
        self._panel_info.layout().insertWidget(0, btn)
        self._sync_panel_info()

    def _note_key_clash(self) -> bool:
        """261211-82 K33(노트 SOT §5.1): 노트를 켤 때 `view_note` 의 키가 다른 단축키에 쓰이면 `view_note` 를 빈 키로 저장하고 알린다.
        끈 동안은 단축키 창에 노트 줄이 없어 겹침이 보이지 않는다 — 한 누름에 둘이 걸려 둘 다 먹통이 되지 않게."""
        defs = getattr(self, "_sc_defs", {}) or {}
        if "view_note" not in defs or not isinstance(getattr(self, "_prefs", None), dict):
            return False
        sc = self._prefs.setdefault("shortcuts", {})
        key = sc.get("view_note", defs["view_note"][1])
        if not key or not self._sc_key_taken("view_note", key):
            return False
        sc["view_note"] = ""
        try:
            self._apply_shortcuts(sc)
            self._save_settings_now()
        except Exception:
            pass
        self.status.showMessage(tr("노트 단축키 {key} 는 다른 일에 쓰이고 있어 비웠습니다 — 환경설정 › 단축키에서 정할 수 있습니다.")
                                .format(key=QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)), 10000)
        return True

    def _note_key_enable(self, on=None):
        """261211-70(입력 SOT §3.2.1): 노트 끔이면 `view_note` 단축키를 끈다 — 꺼진 QShortcut 은 겹침 판정에서 빠져,
        사용자가 Ctrl+3 을 다른 일에 줘도 둘 다 먹통이 되지 않는다."""
        if on is None:
            on = self._notes_on()
        kind, obj = (getattr(self, "_sc_objs", {}) or {}).get("view_note", (None, None))
        if kind == "shortcut" and obj is not None:
            obj.setEnabled(bool(on))

    def _notes_doc_changed(self):
        self._memo_refresh()                     # 261211-210: 같은 때에 메모 탭도(보일 때만)
        c = getattr(self, "_notes_ctl", None)
        if c is not None:
            c.doc_changed()

    def _notes_relocated(self, pairs):
        c = getattr(self, "_notes_ctl", None)
        if c is not None:
            c.relocated(pairs)

    def _notes_shutdown(self):
        c = getattr(self, "_notes_ctl", None)
        if c is not None:
            c.shutdown()

    def _text_panel_shown(self):
        """텍스트 창이 지금 보이는가(오른쪽 창이 열려 있고 텍스트 탭) — 아니면 None."""
        tp = getattr(self, "text_panel", None)
        try:
            if tp is not None and self.search_tabs.currentWidget() is tp and tp.isVisible():
                return tp
        except RuntimeError:
            pass
        return None

    def _fit_text_panel_width(self):
        """261203-5(텍스트 창 SOT §11.5 폭, 사용자 지시·결정): 텍스트 창이 보이게 될 때(또는 보기를 바꿀 때) 본문 : 오른쪽 창 =
        나란히 50:50, 그 밖 6:4(261203-9). 책갈피창·썸네일 칸은 그대로. 오른쪽 창이 서랍이면 맞추지 않는다. 배치가 끝난 뒤(다음 이벤트)에."""
        def _do():
            tp = getattr(self, "text_panel", None)
            if tp is None or self._panel_in_drawer or not tp.isVisible():
                return
            sp = self.splitter
            k_main, k_right = sp.indexOf(self.main_split), sp.indexOf(self.right_panel)
            if k_main < 0 or k_right < 0:
                return
            sizes = sp.sizes()
            total = sizes[k_main] + sizes[k_right]
            if total <= 0:
                return
            main_w = int(round(total * tp.width_ratio()))
            sizes[k_main], sizes[k_right] = main_w, total - main_w
            sp.setSizes(sizes)
        QTimer.singleShot(0, _do)

    def _on_text_current_shown(self, page, rects):
        """261203-3(텍스트 창 SOT §11.6): 새 쪽의 첫(끝) 줄이 현재 위치가 됐다 — 본문이 **그 쪽에 있을 때만** 칠한다.
        쪽을 옮기지 않는다: 줄 뽑기가 늦어 본문이 이미 다른 쪽으로 갔으면 끌고 오지 않는다."""
        mv = self.main_view
        # 261204-35(텍스트 창 SOT §11.6): 텍스트 창이 **보일 때만** — 창이 숨어 있어도 텍스트 탭이면 줄을 뽑아(_reload_text_panel 은 탭만 본다)
        #   쪽을 넘길 때마다 본문 첫 줄에 녹색 현재 줄이 칠해졌다(사용자 보고)
        tp = self._text_panel_shown()
        if mv is None or tp is None or not rects:
            return
        try:
            if mv.current_page() != page or os.path.normcase(str(mv.current_file() or "")) \
                    != os.path.normcase(str(getattr(tp, "_path", "") or "")):
                return
            mv.highlight_word_rects([tuple(r) for r in rects if r], style="select", scroll=False, src="text_panel")
        except Exception:
            pass

    def _on_main_click_text_line(self, x: float, y: float):
        """261203-3(입력 SOT §2.6 덧붙임, 텍스트 창 SOT §11.6): 텍스트 창이 보일 때 본문을 누르면(클릭) 그 점의 줄이 현재 위치."""
        tp = self._text_panel_shown()
        mv = self.main_view
        if tp is None or mv is None or getattr(mv, "_draw_tool", None) is not None:
            return
        try:
            if mv.current_page() != tp.page() or os.path.normcase(str(mv.current_file() or "")) \
                    != os.path.normcase(str(getattr(tp, "_path", "") or "")):
                return
            i = tp.line_at_point(float(x), float(y))
            if i >= 0:
                tp.select_line(i)
        except Exception:
            pass

    def _on_text_line_focused(self, page, rects):
        """텍스트 창에서 줄을 고르거나 고쳤다 → **본문에서 그 자리를 강조**(사용자 요청)."""
        if page < 0:                     # 표 옵션 변경 등 — 다시 뽑아 달라는 신호
            self._reload_text_panel()
            return
        mv = self.main_view
        if mv is None:
            return
        if rects and self._text_panel_shown() is None:
            return                       # 261204-35(SOT §11.6): 텍스트 창이 보이지 않으면 본문을 칠하지 않는다
        try:
            if not rects:
                mv.clear_word_highlights()
                return
            if mv.current_page() != page:
                mv.go_to_page(page)
            mv.highlight_word_rects([tuple(r) for r in rects if r],
                                    style="select", scroll=True,
                                    src="text_panel")   # 260912-7(§2.6)
        except Exception:
            pass

    def _on_text_rect_stretched(self, page, old, new):
        """본문에서 텍스트 창 줄 상자의 끝을 끌어 늘렸다 → **늘어난 띠만** OCR 해 그 줄에 넣는다 (텍스트 창 SOT §5.1.5).

        261103-15 사용자 지시: 줄 앞·뒤 낱말이 빠졌을 때(`(DSM-I:`) 상자를 늘려 채운다. 읽기는 배경(`TextStripOcrWorker`, 응답성 SOT §4 ①)."""
        mv = self.main_view
        cur = mv.current_file() if mv else None
        if not cur or mv._doc is None:
            return
        if getattr(self, "_photo_mode", False) and self._is_photo_path(cur):
            self._photo_text_blocked()                     # 261104-10(§4.34): 늘린 자리 읽기는 PDF 를 여는 길 — 사진은 [OCR 로 읽기] 로
            return
        x0, y0, x1, y1 = (float(v) for v in new)
        ox0, _oy0, ox1, _oy1 = (float(v) for v in old)
        strips = []
        if x0 < ox0:
            strips.append((x0, y0, ox0, y1))
        if x1 > ox1:
            strips.append((ox1, y0, x1, y1))
        if not strips:
            return
        sx0, _a, sx1, _b = strips[0] if len(strips) == 1 else (x0, y0, x1, y1)
        pad = (y1 - y0) * 0.1                      # 글자 위·아래가 잘리지 않게
        clip = (sx0, y0 - pad, sx1, y1 + pad)
        from viewer.workers import TextStripOcrWorker, run_in_thread
        self._text_strip_token = getattr(self, "_text_strip_token", 0) + 1
        tok = (self._text_strip_token, str(cur), int(page), tuple(old), tuple(new))
        w = TextStripOcrWorker(cur, int(page), clip, lang=self._ocr_lang_for(cur), token=tok)
        w.done.connect(self._on_text_strip_done)
        w.error.connect(lambda _t, e: self.status.showMessage(tr("늘린 자리를 읽지 못했습니다: {e}").format(e=e), 6000))
        self.status.showMessage(tr("늘린 자리를 읽는 중…"), 3000)
        if not hasattr(self, "_text_strip_keep"):
            self._text_strip_keep = []
        run_in_thread(w, self._text_strip_keep)

    def _on_text_strip_done(self, tok, text):
        """늘린 띠를 읽었다 — 같은 파일·같은 쪽을 보고 있을 때만 텍스트 창 그 줄에 넣는다(§5.1.5)."""
        n, path, page, old, new = tok
        mv = self.main_view
        if n != getattr(self, "_text_strip_token", 0) or mv is None or str(mv.current_file() or "") != path                 or mv.current_page() != page:
            return
        if not (text or "").strip():
            self.status.showMessage(tr("늘린 자리에서 글을 찾지 못했습니다."), 5000)
            return
        if not self.text_panel.stretch_line(old, new, text):
            self.status.showMessage(tr("늘린 줄을 텍스트 창에서 찾지 못했습니다."), 5000)

    def _text_hl_view(self, page):
        """텍스트 창의 그 쪽을 보이는 본문 뷰와 그 쪽 크기 (mv, pw, ph) — 아니면 None (자리가 어긋나니 얹지 않는다)."""
        mv = self.main_view
        tp = getattr(self, "text_panel", None)
        try:
            if mv is None or tp is None or mv.current_page() != int(page):
                return None
            if os.path.normcase(os.path.abspath(str(mv.current_file() or ""))) != \
                    os.path.normcase(os.path.abspath(str(getattr(tp, "_path", "") or ""))):
                return None
            pg = mv._doc.doc.load_page(int(page))
            pw, ph = float(pg.rect.width), float(pg.rect.height)
            return (mv, pw, ph) if pw > 0 and ph > 0 else None
        except Exception:
            return None

    @staticmethod
    def _text_hl_stroke(rects, pw, ph, color, width=3, alpha=100):
        """줄 사각형들(PDF pt) → 글줄 하이라이트 획 하나(`hl`+`txt`, 줄마다 한 띠 — 입력 SOT §2.5·§2.7)."""
        bands = [[x0 / pw, x1 / pw, ((y0 + y1) / 2.0) / ph, (y1 - y0) / ph]
                 for (x0, y0, x1, y1) in rects if x1 > x0 and y1 > y0]
        if not bands:
            return None
        return {"color": color, "width": int(width), "alpha": int(alpha),
                "hl": True, "txt": True, "bands": bands, "h": bands[0][3],
                "points": [[bands[0][0], bands[0][2]], [bands[-1][1], bands[-1][2]]]}

    def _hl_view_for(self, page, mv=None):
        """(mv, pw, ph) — `mv` 를 주면 그 본문이 그 쪽을 보일 때(본문 블록 선택), 아니면 텍스트 창의 그 쪽을 보이는 본문(`_text_hl_view`)."""
        if mv is None:
            return self._text_hl_view(page)
        try:
            if mv.current_page() != int(page):
                return None
            pg = mv._doc.doc.load_page(int(page))
            pw, ph = float(pg.rect.width), float(pg.rect.height)
            return (mv, pw, ph) if pw > 0 and ph > 0 else None
        except Exception:
            return None

    def _main_sel_highlight(self, cut: bool = False):
        """261204-9(입력 SOT §2.7): 본문 블록 선택(끌어 고른 낱말) → 하이라이트 토글(또는 '하이라이트 지우기'). 칠한 뒤 선택은 지운다."""
        mv = self.main_view
        rects = mv.selection_line_rects() if mv is not None and getattr(mv, "_sel_text", "") else []
        if not rects:
            self.status.showMessage(tr("칠할 글을 먼저 고르세요."), 3000)
            return None
        page = mv.current_page()
        done = (self._hl_cut(page, rects, mv=mv) and "cut") if cut else self._hl_toggle(page, rects, mv=mv)
        mv.clear_text_selection()
        if done == "add":
            self.status.showMessage(tr("칠했습니다 — 본문·텍스트 창·번역창에 함께 보입니다. [저장] 하면 PDF 에 하이라이트 주석으로 들어갑니다."), 4000)
        elif done == "cut":
            self.status.showMessage(tr("하이라이트를 지웠습니다."), 3000)
        return done

    def _action_text_highlight(self):
        """261204-9(입력 SOT §3.2.3): Ctrl+Alt+H — 텍스트 창 원문 칸·번역창에 초점이 있으면 그 칸, 아니면 본문 블록 선택."""
        tp = getattr(self, "text_panel", None)
        if tp is not None and tp.isVisible() and (tp.edit.hasFocus() or tp.tr_pane.view.hasFocus()):
            return tp.toggle_highlight()
        return self._main_sel_highlight()

    def _hl_own_marks(self, mv, pw, ph) -> list:
        """이 쪽의 PolyPDF 글줄 하이라이트 획 띠(pt) — 토글의 '전부 칠해짐'·잘라내기가 보는 것(다른 프로그램 하이라이트는 빼고)."""
        out = []
        for st in mv._page_strokes:
            if st.get("hl") and st.get("txt"):
                out.extend(self._stroke_rects_pt(st, pw, ph))
        return out

    def _hl_toggle(self, page, rects, mv=None):
        """261204-9(텍스트 창 SOT §6.1 '토글', 입력 SOT §2.7): 고른 자리가 **전부** 칠해져 있으면 잘라 지우고, 아니면 한 획으로 칠한다.
        텍스트 창(원문 칸·번역창)·본문 블록 선택·Ctrl+Alt+H 가 모두 이 함수 하나. 돌려줌: "cut" · "add" · None(얹을 수 없음)."""
        from viewer import text_hl_map as _hm
        got = self._hl_view_for(page, mv)
        if got is None or not rects:
            return None
        mv, pw, ph = got
        if _hm.covered(rects, self._hl_own_marks(mv, pw, ph)):
            self._hl_cut(page, rects, mv=mv)
            return "cut"
        self._on_text_highlight_mark(page, rects, mv=mv)
        tp = getattr(self, "text_panel", None)
        if tp is not None:
            tp.info.setText(tr("칠했습니다 — 본문·텍스트 창·번역창에 함께 보입니다. [저장] 하면 PDF 에 하이라이트 주석으로 들어갑니다."))
        return "add"

    def _on_text_highlight_mark(self, page, rects, mv=None):
        """칠할 자리를 **본문 그리기 층**에 글줄 하이라이트 획으로 얹는다 (입력 SOT §2.7).

        261204-6(텍스트 창 SOT §6.1): 항상 — 세 곳 하이라이트의 원본이 이 획 하나다. 원문 칸·번역창은 `strokesChanged`
        → `_sync_text_hl` 로 다시 칠해진다. PDF 에는 [저장] 때 표준 Highlight 주석으로(책갈피창·저장 SOT §4.7.16).
        261204-9: 토글(`_hl_toggle`)이 부른다 — `mv` 를 주면 그 본문(블록 선택), 아니면 텍스트 창의 그 쪽을 보이는 본문.
        """
        got = self._hl_view_for(page, mv)
        if got is None or not rects:
            return
        mv, pw, ph = got
        try:
            # 261205-2(입력 SOT §2.7 '색', 사용자 지시 '본뷰어도 노란색으로'·결정 '항상 노랑'): 펜·색상버튼과 상관없이 노랑 —
            #   종전(260912-7)에는 `_active_pen()` 색(고른 색상버튼, 없으면 선 1 빨강)이라 본문 칠이 분홍·빨강이었다
            from viewer.widgets.text_panel import HL_STROKE
            st = self._text_hl_stroke(rects, pw, ph, HL_STROKE)
            if st is None:
                return
            mv._page_strokes.append(st)
            mv._save_page_strokes()
            mv._draw_overlay.update()
        except Exception:
            pass

    @staticmethod
    def _rects_overlap(a, b) -> bool:
        """261204-6(SOT §6.1): 세로로 두 높이 중 작은 쪽의 절반 이상, 가로로 조금이라도 겹치면 같은 줄."""
        ax0, ay0, ax1, ay1 = a
        bx0, by0, bx1, by1 = b
        if min(ax1, bx1) <= max(ax0, bx0):
            return False
        ov = min(ay1, by1) - max(ay0, by0)
        return ov > 0 and ov >= 0.5 * min(ay1 - ay0, by1 - by0)

    @staticmethod
    def _stroke_rects_pt(st, pw, ph) -> list:
        from viewer.widgets.main_view import hl_bands
        return [(x0 * pw, (yc - h / 2.0) * ph, x1 * pw, (yc + h / 2.0) * ph)
                for (x0, x1, yc, h) in hl_bands(st) if x1 > x0]

    def _hl_cut(self, page, rects, mv=None):
        """261204-9(텍스트 창 SOT §6.1 '지우기 = 잘라내기'): 이 자리와 같은 줄인 글줄 하이라이트 획 띠에서 **그 x 범위만** 잘라낸다
        (띠가 둘로 갈릴 수 있고, 남는 띠가 없으면 획을 없앤다). 본문 지우개와 같은 편집 기록(`_save_page_strokes`). 돌려줌: 바꾼 획 수."""
        from viewer import text_hl_map as _hm
        from viewer.widgets.main_view import hl_bands
        tp = getattr(self, "text_panel", None)
        got = self._hl_view_for(page, mv)
        if got is None or not rects:
            return 0
        mv, pw, ph = got
        keep, touched = [], 0
        for st in mv._page_strokes:
            if not (st.get("hl") and st.get("txt")):
                keep.append(st)
                continue
            bands = [tuple(b) for b in hl_bands(st)]
            left = _hm.cut_bands(bands, rects, pw, ph)
            if left == bands:
                keep.append(st)
                continue
            touched += 1
            if not left:
                continue                                  # 남은 띠가 없다 — 획을 없앤다
            st = dict(st)
            st["bands"] = [list(b) for b in left]
            st["h"] = left[0][3]
            st["points"] = [[left[0][0], left[0][2]], [left[-1][1], left[-1][2]]]
            keep.append(st)
        if not touched:
            if tp is not None:
                tp.info.setText(tr("여기에는 지울 하이라이트가 없습니다(다른 프로그램이 PDF 에 넣은 하이라이트는 지우지 않습니다)."))
            return 0
        mv._page_strokes[:] = keep
        mv._stroke_selected = -1
        mv._save_page_strokes()
        mv._draw_overlay.update()
        if tp is not None:
            tp.info.setText(tr("하이라이트를 지웠습니다."))
        return touched

    def _hl_clear_page(self, page, mv=None) -> int:
        """261205-2(텍스트 창 SOT §6.1 '이 쪽 하이라이트 모두 지우기'): 그 쪽의 PolyPDF 글줄 하이라이트 획(`hl`+`txt`)을 모두 없앤다 —
        원문 칸·번역창·본문 우클릭이 모두 이 함수. 다른 프로그램 Highlight 주석·편집 모드 형광펜(글줄 아님)은 그대로.
        '잘라내기' 와 같은 편집 기록(`_save_page_strokes` — 되돌리기 한 번), PDF 에는 💾 [저장] 때만. 돌려줌: 지운 획 수."""
        got = self._hl_view_for(page, mv)
        if got is None:
            return 0
        mv = got[0]
        keep = [st for st in mv._page_strokes if not (st.get("hl") and st.get("txt"))]
        n = len(mv._page_strokes) - len(keep)
        if not n:
            return 0
        mv._page_strokes[:] = keep
        mv._stroke_selected = -1
        mv._save_page_strokes()
        mv._draw_overlay.update()
        msg = tr("이 쪽 하이라이트를 모두 지웠습니다.")
        tp = getattr(self, "text_panel", None)
        if tp is not None:
            tp.info.setText(msg)
        self.status.showMessage(msg, 3000)
        return n

    def _sync_text_hl_soon(self) -> None:
        """본문 획이 바뀌었다 — 이벤트 한 바퀴 뒤 한 번(잇단 신호를 모은다)."""
        if getattr(self, "_sync_text_hl_pending", False):
            return
        self._sync_text_hl_pending = True

        def _go():
            self._sync_text_hl_pending = False
            self._sync_text_hl()
        QTimer.singleShot(0, _go)

    def _sync_text_hl(self) -> None:
        """261204-6(텍스트 창 SOT §6.1): 본문의 글줄 하이라이트 획 + PDF 에 있던 다른 프로그램 하이라이트 →
        원문 칸·번역창에 칠할 줄. 세 곳 연동의 **한 곳**."""
        tp = getattr(self, "text_panel", None)
        if tp is None:
            return
        marks, words, own = [], [], []
        try:
            page = tp.page()
            got = self._text_hl_view(page)
            if got is not None and tp.row_count():
                mv, pw, ph = got
                marks = self._hl_own_marks(mv, pw, ph)
                own = list(marks)                    # 261204-24: 눌림·지우기는 PolyPDF 획만(토글 판정과 같은 기준)
                pg = mv._doc.doc.load_page(int(page))
                try:
                    from viewer import pdf_mirror as _pm
                    marks.extend(_pm.foreign_highlights(pg))
                except Exception:
                    pass
                words = self._hl_page_words(mv, int(page), pg)
        except Exception:
            marks, words, own = [], [], []
        # 261204-9(SOT §6.1): 칠 자리 + 낱말 상자를 주고 창이 글자 범위를 센다(`text_hl_map` — 칠할 때와 같은 함수)
        tp.set_hl_marks(marks, words, own=own)

    def _hl_page_words(self, mv, page: int, pg=None) -> list:
        """261204-9(텍스트 창 SOT §6.1 '글자 ↔ 본문 자리'): 그 쪽 글자층 낱말 상자 [(x0, y0, x1, y1, 글)] — 쪽마다 한 번(문서 판이 같으면 다시 읽지 않는다)."""
        key = (id(mv._doc.doc), getattr(mv._doc, "_cache_tag", None), int(page))
        hit = getattr(self, "_hl_words_cache", None)
        if hit is not None and hit[0] == key:
            return hit[1]
        try:
            pg = pg if pg is not None else mv._doc.doc.load_page(int(page))
            words = [tuple(w[:5]) for w in pg.get_text("words")]
        except Exception:
            words = []
        self._hl_words_cache = (key, words)
        return words

    def _migrate_text_hl(self, path, page) -> None:
        """261204-6(SOT §6.1 '옛 기록'): 종전 텍스트 창 저장소의 하이라이트(줄·글자 범위)를 그 줄 사각형으로 본문 획을 만들어
        옮기고 지운다 — 한 번. 본문이 그 쪽을 보일 때만(자리가 어긋나지 않게)."""
        try:
            store = self._text_store()
            marks = store.get_highlights(path, page)
            if not marks:
                return
            got = self._text_hl_view(page)
            if got is None:
                return
            mv, pw, ph = got
            tp = self.text_panel
            lines = sorted({int(m[0]) for m in marks if 0 <= int(m[0]) < tp.row_count()})
            for ln in lines:
                st = self._text_hl_stroke(tp.row_rects(ln), pw, ph,
                                          next((m[3] for m in marks if int(m[0]) == ln), "#ffe680") or "#ffe680")
                if st is not None:
                    mv._page_strokes.append(st)
            mv._save_page_strokes()
            store.clear_highlights(path, page)
        except Exception:
            pass

    def _on_text_need_ocr(self, preset=None):
        """260908-8/260909: [OCR 다시 읽기] — 범위·언어·워터마크를 고른 뒤 읽는다.

        텍스트 창 SOT §3.1.1·§3.1.2. 한 쪽이면 조용히, 여러 쪽이면 진행창 + 취소
        (응답성 SOT §4 ④). 결과는 쪽마다 `study.db` 에 남아 단어장·검색이 함께 쓴다.
        """
        mv = self.main_view
        cur = mv.current_file() if mv else None
        if not cur or mv._doc is None:
            return
        if getattr(self, "_photo_mode", False) and self._is_photo_path(cur):
            self._photo_ocr_start()                        # 261104-10(사진 보기 SOT §4.34): 지금 사진 한 장 — 묻는 창 없이
            return
        if self._video_no_edit("ocr"):                     # 261211-189: 동영상은 그림이 아니다 — 창만 뜨고 조용히 실패했다
            return
        page = mv.current_page()
        self._lite_heavy_notice("OCR")                     # 261021-1(응답성 SOT §4.7)
        # 260910-8(사용자 보고 "'문서 전체' 인데 보고 있던 쪽까지만 읽는다", SOT §3.1.2):
        #   `page_count` 는 **속성**이다. `page_count()` 로 부르면 TypeError 가 나고
        #   조용한 except 가 `page + 1` 로 떨어뜨려, '문서 전체' 가 **1쪽~현재 쪽**이 됐다.
        #   대화상자는 받은 쪽수를 그대로 믿었으니 화면에도 그 수가 맞게 보였다.
        n_pages = int(getattr(mv._doc, "page_count", 0) or 0)
        if n_pages <= 0:
            n_pages = page + 1
        from PyQt6.QtWidgets import QDialog
        from viewer.widgets.ocr_options_dialog import OcrOptionsDialog
        from viewer.widgets.ocr_math_check import PREF_KEY as _MK, pref_on as _math_on
        last = dict(getattr(self, '_ocr_opts', None) or {}, math=_math_on(self._prefs))
        dlg = OcrOptionsDialog(self, page=page, page_count=n_pages, last=last, preset=preset)
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return
        opts = dlg.values()
        self._ocr_opts = {'lang': opts['lang'], 'watermark': opts['watermark'],
                          'skip_text': opts.get('skip_text', True)}
        self._prefs[_MK] = bool(opts.get('math'))          # 261202-4(단어학습 SOT §14.26): 세 창 한 값
        if opts.get('revert'):      # 260909-2: 이 문서를 원래 글자층으로 되돌린다
            forced = getattr(self, '_text_force_ocr', None) or set()
            self._text_force_ocr = {k for k in forced if k[0] != str(cur)}
            self._reload_text_panel()
            self.status.showMessage(tr('원래 글자층으로 되돌렸습니다.'), 4000)
            return
        lang = opts['lang'] or self._ocr_lang_for(cur)
        self._start_text_ocr(cur, opts['pages'], lang, opts['watermark'],
                             opts.get('skip_text', True), math=bool(opts.get('math')))

    def _offer_ocr_lang_repair(self, miss, lang) -> bool:
        """모자란 OCR 언어 자료를 지금 받겠냐고 묻고, 받는다 (단어학습 SOT §14.17).

        반환 True = 계속 진행(받았든, 사용자가 '그냥 진행' 을 골랐든).
        반환 False = 사용자가 그만뒀다.

        내려받기는 워커에서 한다 — 네트워크가 죽으면 몇십 초를 잡고 있을 수 있다
        (응답성 SOT §4 ①).
        """
        from viewer.widgets.progress_dialog import ProgressDialog
        names = {'kor': tr('한국어'), 'eng': tr('영어'), 'jpn': tr('일본어')}
        label = ', '.join(names.get(c, c) for c in miss)
        box = QMessageBox(self)
        box.setWindowTitle(tr('OCR 언어 자료'))
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(tr('이 설치본에는 %s OCR 자료가 없습니다.') % label)
        box.setInformativeText(
            tr('지금 내려받으면(약 2MB) 다시 설치하지 않고 바로 쓸 수 있습니다.\n받은 자료는 쓰기 권한이 있는 사용자 폴더에 둡니다.'))
        b_get = box.addButton(tr('지금 내려받기'), QMessageBox.ButtonRole.AcceptRole)
        b_skip = box.addButton(tr('있는 언어로 진행'), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(tr('취소'), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_get)
        run_modal(box)
        clicked = box.clickedButton()
        if clicked is b_skip:
            return True
        if clicked is not b_get:
            return False

        from viewer.workers import OcrLangRepairWorker, run_in_thread
        dlg = ProgressDialog(tr('OCR 언어 자료를 받는 중…'), tr('중단'), 0, 0, self)
        dlg.setWindowTitle(tr('OCR 언어 자료'))
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        w = OcrLangRepairWorker(miss)
        self._lang_repair_worker = w
        out = {}
        w.progress.connect(lambda d, t: (dlg.setMaximum(t), dlg.setValue(d))
                           if t else None)
        w.done.connect(lambda ok, msg: out.update(ok=ok, msg=msg))
        w.finished.connect(dlg.close)
        dlg.canceled.connect(w.request_cancel)
        run_in_thread(w, self._thread_keep)
        run_modal(dlg)      # 261201-18: 뒤의 processEvents 바쁜 루프는 지움 — 창이 닫힌 뒤라 돌지 않던 죽은 코드(응답성 SOT §4.4·§6)
        self._lang_repair_worker = None
        if out.get('ok'):
            QMessageBox.information(self, tr('OCR 언어 자료'), out.get('msg') or tr('준비했습니다.'))
        elif out:
            QMessageBox.warning(self, tr('OCR 언어 자료'), out.get('msg') or tr('받지 못했습니다.'))
        return True

    def _ensure_ocr_langs(self, lang, skip_text=True) -> bool:
        """OCR 언어 자료가 없으면 알리고 고칠 길을 준다 — 계속하면 True([OCR 다시 읽기]·OCR 글자층 일괄 공용)."""
        from viewer.study import ocr as _so
        miss = _so.missing_langs(lang)
        if miss:        # 조용히 다른 언어로 읽지 않는다(단어학습 SOT §14.8)
            # 260910-6(사용자 보고 '설치본에 아직 kor 이 없다', §14.17): 알리는 데서
            #   그치지 않고 **그 자리에서 고칠 길**을 준다. 원인은 앱 업데이트가
            #   `tesseract` 를 통째로 건너뛰어 온 것이라, 새 배포본을 내도 이미
            #   업데이트해 둔 설치본에는 닿지 않는다. 받은 자료는 쓰기 권한이 있는
            #   사용자 폴더에 둔다 — Program Files 는 관리자 권한이 필요하다.
            if not self._offer_ocr_lang_repair(miss, lang):
                return False    # 사용자가 그만뒀다
            miss = _so.missing_langs(lang)
            if miss:
                where = ''
                try:
                    td = (_so.ensure_tesseract() or {}).get('tessdata') or ''
                    if td:
                        where = tr('\n\n찾아본 위치: {td}').format(td=td)
                except Exception:
                    pass
                extra = ''
                if skip_text:
                    extra = (tr('\n\n글자가 이미 있는 쪽은 건너뜁니다. 그런 쪽의 한글은 '
                             'PDF 원본 글자라 그대로 보입니다 — OCR 이 읽은 것이 아닙니다.'))
                QMessageBox.information(
                    self, 'OCR',
                    tr('이 설치본에는 다음 언어 자료가 없습니다: {join}. 있는 언어로만 읽습니다: {resolve_lang}{where}{extra}').format(join=', '.join(miss), resolve_lang=_so.resolve_lang(lang), where=where, extra=extra))

        return True

    def _start_text_ocr(self, path, pages, lang, watermark, skip_text=True, math=False):
        """OCR 워커를 띄운다. 여러 쪽이면 진행창(취소 가능)을 붙인다."""
        from viewer.widgets.progress_dialog import ProgressDialog
        if self._batch_ocr_busy("OCR", path):   # 261211-9(응답성 SOT §4.3 ⓑ): 내려 둔 폴더 일괄 OCR 이 아직 읽는 파일이면
            return
        if not self._ensure_ocr_langs(lang, skip_text):
            return          # 사용자가 그만뒀다

        tp = self.text_panel
        prev = getattr(self, '_text_ocr_worker', None)
        if prev is not None:
            try:
                prev.request_cancel()
            except Exception:
                pass
        # 260909-2(사용자 보고 '전체 읽기가 그 쪽까지만 진행된다'): OCR 은 **자기 표**를
        #   쓴다. 종전에는 화면 갱신용 `_text_token` 을 함께 썼는데, 첫 쪽 결과가 오면
        #   `_reload_text_panel()` 이 그 표를 올려 **그 뒤 쪽의 결과가 전부 버려졌다**.
        #   워커는 계속 읽고 있었지만 화면·표시가 첫 쪽에서 멈춘 것처럼 보였다.
        self._ocr_token = getattr(self, '_ocr_token', 0) + 1
        tok = self._ocr_token
        # 261102-2(사용자 보고 '4쪽만 읽었는데 1쪽 처리 후 4쪽'): 쪽 수 `(1쪽)` 이 '1쪽' 으로 읽혔다 — 한 쪽이면 그 쪽 번호를
        tp.set_busy(tr('OCR 로 {pg}쪽 읽는 중…').format(pg=pages[0] + 1) if len(pages) == 1
                    else tr('OCR 로 읽는 중… ({n}개 쪽)').format(n=len(pages)))
        from viewer.workers import TextOcrPageWorker, run_in_thread
        w = TextOcrPageWorker(path, pages, lang=lang, db_path=None, token=tok,
                              drop_watermark=watermark, skip_text_pages=skip_text, math=bool(math))
        self._text_ocr_worker = w
        w.done.connect(self._on_text_ocr_done)
        w.error.connect(lambda msg, t: tp.set_busy(tr('OCR 실패: %s') % msg)
                        if t == getattr(self, '_ocr_token', 0) else None)
        if len(pages) > 1:
            dlgp = ProgressDialog(tr('OCR 준비 중…'), tr('중단'), 0, len(pages), self)
            dlgp.setWindowTitle(tr('재OCR'))
            dlgp.setWindowModality(Qt.WindowModality.NonModal)
            dlgp.setMinimumDuration(400)
            dlgp.canceled.connect(w.request_cancel)
            w.progress.connect(lambda d, t, m: (dlgp.setMaximum(t),
                                               dlgp.setValue(d),
                                               dlgp.setLabelText(m)))
            w.finished.connect(dlgp.close)
            self._ocr_progress = dlgp
        # 260910(사용자 지시, 텍스트 창 SOT §3.1.4): **다 읽은 뒤** 단어장을 다시 만든다.
        #   낱말은 `ocr_page.text` 에서 뽑은 것이라, 그 글을 갈아 끼우면 곧바로 낡는다.
        #   쪽마다가 아니라 문서 한 번이고, OCR 이 끝난 뒤라야 겹치지 않는다(응답성 §4 ①).
        w.finished.connect(lambda _p=path, _l=lang: self._rebuild_study_vocab(_p, _l))
        w.finished.connect(lambda: setattr(self, '_text_ocr_worker', None))
        w.finished.connect(self._pending_refresh)     # 261019-1: 읽은 글은 [저장] 전까지 보류 — 단추로 알린다
        run_in_thread(w, self._thread_keep)

    def _rebuild_study_vocab(self, path, lang):
        """OCR 을 다시 읽은 뒤 단어장을 그 글로 다시 만든다(단어학습 SOT §14.12).

        단어장이 **이미 있는 문서만** 다시 만든다 — 만든 적 없는 문서에 몰래 만들지 않는다.
        판단은 워커 안에서 한다(DB 를 UI 스레드에서 읽지 않게)."""
        from viewer.workers import StudyVocabWorker, run_in_thread
        prev = getattr(self, '_vocab_worker', None)
        if prev is not None:
            try:
                prev.request_cancel()
            except Exception:
                pass
        w = StudyVocabWorker(path, lang=lang)
        self._vocab_worker = w
        w.done.connect(self._on_study_vocab_rebuilt)
        w.error.connect(lambda msg: self.status.showMessage(
            tr('단어장 갱신 실패: %s') % msg, 6000))
        w.finished.connect(lambda: setattr(self, '_vocab_worker', None))
        run_in_thread(w, self._thread_keep)

    def _on_study_vocab_rebuilt(self, summary):
        """다시 만든 단어장을 창에 반영한다."""
        n = int((summary or {}).get('vocab') or 0)
        if not n:
            return                      # 단어장이 없던 문서 — 아무 것도 하지 않는다
        try:
            self._refresh_study_panel(self.main_view.current_page())
        except Exception:
            pass
        self.status.showMessage(
            tr('OCR 을 다시 읽어 단어장을 새로 만들었습니다 — 낱말 %d개') % n, 6000)

    def _on_text_ocr_done(self, page, words, dpi, token):
        """다시 읽은 쪽을 기억해 두고, 지금 보고 있는 쪽이면 새로 그린다."""
        if token != getattr(self, '_ocr_token', 0):
            return
        cur = self.main_view.current_file() if self.main_view else None
        if not cur:
            return
        forced = getattr(self, '_text_force_ocr', None)
        if forced is None:
            forced = self._text_force_ocr = set()
        forced.add((str(cur), int(page)))
        if int(page) != self.main_view.current_page():
            return                      # 다른 쪽은 저장만 — 화면은 건드리지 않는다
        if not words:
            self.text_panel.set_busy(tr('OCR 이 이 쪽에서 글자를 찾지 못했습니다.'))
            return
        self._reload_text_panel()

    def _ocr_lang_for(self, path) -> str:
        """'자동' 을 골랐을 때의 언어 — 판정은 단어학습 SOT §14.8 이 소유한다."""
        try:
            from viewer.study import ocr as _so
            mv = self.main_view
            if mv is not None and mv._doc is not None:
                return _so.detect_lang(mv._doc.doc)
            return _so.default_lang()
        except Exception:
            return 'kor+eng'

    def _on_text_line_edited(self, page, line, text, orig="", rect=None):
        if self.text_panel.sub_mode():                   # 261211-132(동영상 보기 SOT §4.19 의 1): 동영상 자막 — 자막 파일로(PDF 고침 저장소 아님)
            from viewer import video_text
            video_text.on_edit(self, line, text)
            return
        cur = self.main_view.current_file() if self.main_view else None
        if not cur:
            return
        # 260908-6(SOT §5.1.1): 자리를 같이 남긴다 — 줄 번호는 흔들린다.
        rects = None
        rows = self.text_panel.rows()
        if 0 <= line < len(rows):
            if rect is None:
                rect = rows[line].get("rect")
            # 260910-11(SOT §5.1.2): 합친 줄이면 원래 자리들도 남긴다 —
            #   지울 때 그 자리들만 지워야 두 문단 사이의 딴 글이 안 지워진다.
            rects = rows[line].get("rects") or None
        self._text_store().set_fix(cur, page, line, text, orig, rect, rects)

    def _on_text_apply_pdf(self):
        """[PDF 에 반영] — 스캔 쪽의 **보이지 않는 글자층을 창의 줄로 다시 쓴다**(SOT §5.4).

        260913-4(§5.2): 고친 내용이 있는 **모든 쪽**을 한 번에, 편집모드 안내(§5.2.1).
        260913-6(사용자 결정 "보이지않는 글자층을 다시 디자인해서 넣어"): 고친 줄만 바꿔 끼우던
        것을 **쪽의 층 전체 다시 쓰기**로. 범위(고친 쪽만 / 스캔 쪽 전체)를 고르고, 쓰기는
        `TextLayerWorker` 가 임시 파일까지 — 원본 덮어쓰기는 `_on_text_layer_done` 에서 메인이 한다."""
        if self._mix_pdf_locked():                    # 261116-29(사진 보기 SOT §4.47): 섞은 PDF 칸은 보기만 — 흐리게 막기
            return
        mv = self.main_view
        cur = mv.current_file() if mv else None
        if not cur or mv._doc is None:
            return
        if getattr(self, "_photo_mode", False) and self._is_photo_path(cur):
            self._photo_text_blocked()                     # 261104-10(사진 보기 SOT §4.34·G1): 사진에는 글자층이 없다 — 원본을 덮어쓰지 않는다
            return
        if getattr(self, "_text_layer_worker", None) is not None:
            self.status.showMessage(tr("글자층을 쓰는 중입니다 — 끝난 뒤 다시 눌러 주세요."), 4000)
            return
        page = mv.current_page()
        store = self._text_store()
        from viewer import text_extract2 as tx
        doc = mv._doc.doc
        # 260913-6(§5.1.4): 반영한 뒤에도 고침은 남는다 — **아직 반영하지 않은** 쪽만 센다.
        pending = [p for p in store.pages_to_apply(cur) if p < doc.page_count]
        layer = [p for p in pending if tx.has_text_layer(doc, p)]
        todo = [p for p in pending if p not in layer]
        # 260913-4(SOT §5.2.1): 저장 안 한 **쪽 편집**은 쪽 번호를 바꾸고, 반영 뒤 다시 읽기는
        #   **책갈피 편집**을 덮는다 — 먼저 저장하거나 취소하게 한다.
        in_edit = self._in_edit()
        if (in_edit and self._page_edits_dirty()) or self._bm_dirty_trees():      # 261211-225: 아래 책갈피창도
            QMessageBox.information(
                self, tr("PDF 내부 저장"),
                tr("편집모드에서 저장하지 않은 쪽 편집·책갈피 편집이 있습니다.\n\n"
                "먼저 저장(💾)하거나 취소한 뒤 다시 [PDF 내부 저장] 을 눌러 주세요."))
            return
        msg = ""
        if not in_edit:
            # 260913-4(SOT §5.2.1, 사용자 지시): 편집모드가 아니면 바꾼 뒤 저장한다고 알린다
            msg += tr("PDF 본문을 고치므로 편집모드로 바꾼 뒤 저장합니다.\n\n")
        if todo:
            n_fix = sum(len(store.get_items(cur, p)) for p in todo)
            msg += (tr('반영할 고침: {page_list_text} ({n}쪽, {n_fix}줄)\n').format(page_list_text=self._page_list_text(todo), n=len(todo), n_fix=n_fix))
        else:
            msg += tr("아직 반영하지 않은 고침은 없습니다.\n")
        if layer:
            msg += (tr('건너뛰는 쪽: {page_list_text} — 원래 글자가 있는 쪽이라 PDF 는 건드리지 않습니다.\n').format(page_list_text=self._page_list_text(layer)))
        msg += (tr("\n스캔 쪽의 **보이지 않는 글자층**을 텍스트 창의 글(고침 포함)로 다시 씁니다.\n"
                "화면에 보이는 모양은 그대로이고 복사·검색 결과가 창과 같아집니다.\n"
                "원본은 백업해 둡니다.")).replace("**", "")
        scope = self._ask_layer_scope(msg, has_fixed=bool(todo))
        if scope not in ("fixed", "all"):
            return
        if not in_edit:
            try:
                self.bookmark_tree.btn_edit.setChecked(True)   # toggled → 편집모드 진입 처리
            except Exception:
                pass
        forced = {int(p) for (f, p) in (getattr(self, "_text_force_ocr", None) or set())
                  if str(f) == str(cur)}
        from viewer.widgets.progress_dialog import ProgressDialog
        from viewer.workers import TextLayerWorker, run_in_thread
        self._text_layer_token = getattr(self, "_text_layer_token", 0) + 1
        tok = self._text_layer_token
        w = TextLayerWorker(cur, todo, scope=scope, forced_pages=forced, token=tok)
        self._text_layer_worker = w
        dlgp = ProgressDialog(tr("글자층 준비 중…"), tr("중단"), 0, max(1, len(todo)), self)
        dlgp.setWindowTitle(tr("PDF 내부 저장"))
        dlgp.setWindowModality(Qt.WindowModality.NonModal)
        dlgp.setMinimumDuration(400)
        dlgp.canceled.connect(w.request_cancel)
        w.progress.connect(lambda d, t, m: (dlgp.setMaximum(max(1, t)), dlgp.setValue(d),
                                           dlgp.setLabelText(m)))
        w.finished.connect(dlgp.close)
        self._text_layer_progress = dlgp
        w.done.connect(lambda tmp, st, t, _c=cur, _p=page:
                       self._on_text_layer_done(_c, _p, tmp, st, t))
        w.error.connect(lambda m, t: QMessageBox.warning(self, tr("PDF 내부 저장"), tr('실패: {m}').format(m=m))
                        if t == getattr(self, "_text_layer_token", 0) else None)
        w.finished.connect(lambda: setattr(self, "_text_layer_worker", None))
        run_in_thread(w, self._thread_keep)

    def _ask_layer_scope(self, msg: str, has_fixed: bool) -> str:
        """범위 고르기(SOT §5.4) → "fixed" / "all" / "" (취소). 검사가 바꿔 끼울 수 있게 따로 둔다."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("PDF 내부 저장"))
        box.setText(msg)
        b_fix = box.addButton(tr("고친 쪽만"), QMessageBox.ButtonRole.AcceptRole) if has_fixed else None
        b_all = box.addButton(tr("스캔 쪽 전체"), QMessageBox.ButtonRole.ActionRole)
        b_no = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        box.setEscapeButton(b_no)
        run_modal(box)
        c = box.clickedButton()
        if b_fix is not None and c is b_fix:
            return "fixed"
        if c is b_all:
            return "all"
        return ""

    def _on_text_layer_done(self, cur, page, tmp, stats, token):
        """워커가 임시 파일을 만들었다 — 원본에 넣고 결과를 알린다(메인, SOT §5.4)."""
        if token != getattr(self, "_text_layer_token", 0):
            return
        stats = stats or {}
        if stats.get("cancelled"):
            self.status.showMessage(tr("PDF 내부 저장을 중단했습니다 — 원본은 그대로입니다."), 5000)
            return
        if not tmp:
            why = stats.get("reasons") or {}
            QMessageBox.information(
                self, tr("PDF 내부 저장"),
                tr('다시 쓸 쪽이 없었습니다.\n\n{join}').format(join=''.join((tr('· {p}쪽: {r}\n').format(p=p + 1, r=r) for p, r in sorted(why.items())[:8])) or tr('스캔 쪽에 적을 글(우리 OCR·고침)이 없습니다.')))
            return
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
        try:
            # 260913-4: 원본을 쥘 수 있는 핸들(표 찾기 포함)은 `_close_main_view_doc` 가 모두 놓는다
            self._close_main_view_doc()
            QApplication.processEvents()
            try:
                out = str(self._finalize_save(cur, tmp))
            except Exception as e:               # noqa: BLE001
                QApplication.restoreOverrideCursor()
                from viewer.file_overwrite import SaveCancelled
                if isinstance(e, SaveCancelled):    # 260915-2: 사용자가 취소 — 고침은 남는다
                    self.status.showMessage(str(e), 5000)
                else:
                    QMessageBox.warning(self, tr("PDF 내부 저장"), tr('실패: {e}').format(e=e))
                self._reload_after_text_apply(cur, page)
                return
        finally:
            QApplication.restoreOverrideCursor()
        rewritten, fallback = self._mark_layer_written(cur, stats)
        self.study_commit_for(cur)                   # 261019-1: PDF 에 반영(=저장)했으면 읽은 OCR 도 확정
        self._reload_after_text_apply(out, page, src=cur)
        notes =[tr('글자층을 다시 쓴 쪽: {n}쪽 ({get}줄)').format(n=len(rewritten), get=int(stats.get('lines') or 0))]
        if fallback:
            notes.append(tr('고친 줄만 바꿔 끼운 쪽: {page_list_text}').format(page_list_text=self._page_list_text(fallback)))
        reasons = stats.get("reasons") or {}
        if reasons:
            notes.append(tr('다시 쓰지 않은 쪽: {join}').format(join=', '.join((tr('{p}쪽({r})').format(p=p + 1, r=r) for p, r in sorted(reasons.items())[:6]))))
        if int(stats.get("unwritten") or 0):
            notes.append(tr('{unwritten}줄은 자리가 좁아 다시 적지 못했습니다.').format(unwritten=stats['unwritten']))
        if Path(out).name != Path(cur).name:
            notes.append(tr('저장한 파일: {name}').format(name=Path(out).name))
        QMessageBox.information(self, tr("PDF 내부 저장"), "\n".join(notes))
        self.status.showMessage(
            tr('텍스트층에 반영했습니다 — {name} · {n}쪽').format(name=Path(out).name, n=len(rewritten) + len(fallback)), 6000)

    def _mark_layer_written(self, cur, stats):
        """글자층을 쓴 뒤 고침 표시(텍스트 창 SOT §5.4) — [PDF 에 반영]·OCR 글자층 일괄(§5.5) 공용. (다시 쓴 쪽, 물러선 쪽)."""
        store = self._text_store()
        rewritten = list(stats.get("rewritten") or [])
        fallback = list(stats.get("fallback") or [])
        # 다시 쓴 쪽은 결과가 '원천 + 고침' 이라 고침을 **남기고 표시만** 한다(§5.1.4).
        store.mark_applied(cur, [p for p in rewritten if store.get_items(cur, p)])
        # 물러선 길(줄 바꿔 끼우기)은 되풀이하면 겹쳐 적힌다 — 종전대로 고침을 비운다(§5.2).
        for p in fallback:
            store.clear_page_fixes(cur, p)
        return rewritten, fallback

    @staticmethod
    def _page_list_text(pages) -> str:
        """[0, 1, 4] → '1, 2, 5쪽' (많으면 앞 10개만)."""
        ps = sorted(int(p) + 1 for p in pages)
        head = ", ".join(str(p) for p in ps[:10])
        return tr('{head}{v}쪽').format(head=head, v=tr(' 외 {n}').format(n=len(ps) - 10) if len(ps) > 10 else '')

    def _reload_after_text_apply(self, path, page: int, src=None):
        """반영 뒤 다시 읽기 — **보던 쪽으로**, 작업공간은 그대로(SOT §5.2).

        260913-4: 종전 `open_pdf` 는 작업공간(폴더 트리)을 비우고 첫 쪽으로 갔다. 쪽 편집 저장
        (`_page_edit_save`)과 같은 방식으로 다시 읽는다."""
        bt = self.bookmark_tree
        try:
            # 파일 노드를 다시 고르면 트리가 **그 파일 첫 쪽으로 가기**를 예약한다 — 보던 쪽을
            #   덮으므로 신호를 막고 예약도 지운다(우클릭 선택과 같은 방식, bookmark_tree).
            bt.tree.blockSignals(True)
            try:
                bt.add_or_refresh_file(str(path), after=str(src) if src else None)
            finally:
                bt.tree.blockSignals(False)
            bt._pending_nav = None
        except Exception:
            pass
        self._open_saved_file(path, int(page))      # 색인 먼저 걸고 연다 — 260915-10

    def _on_text_make_bookmarks(self, items):
        """칠한 곳으로 책갈피를 만든다(SOT §6)."""
        cur = self.main_view.current_file() if self.main_view else None
        if not cur or not items:
            return
        bt = self._bm_tree_for_pane()                     # 261019-3: 활성 창의 책갈피창
        if not bt.has_file(cur, warn=True) or not bt.ensure_edit_mode(tr("책갈피 만들기")):     # 261019-2(마스터 §4.7.0)
            return
        for it in items:
            bt.add_bookmark(cur, int(it["page"]), it["title"], int(it.get("level", 1)))
        self.status.showMessage(
            tr('책갈피 {n}개 추가 — 책갈피창 편집(✏)에서 저장(💾)해야 PDF 에 들어갑니다.').format(n=len(items)),
            7000)

    def _on_text_export_word(self, scope: str):
        """Word 저장 — 현재 쪽 / 쪽 범위 / 문서 전체(사용자 결정 260908, SOT §7)."""
        mv = self.main_view
        cur = mv.current_file() if mv else None
        if not cur or mv._doc is None:
            return
        n = mv._doc.page_count
        page = mv.current_page()
        if scope == "page":
            pages = [page]
        elif scope == "all":
            pages = list(range(n))
        else:
            from PyQt6.QtWidgets import QInputDialog
            txt, ok = QInputDialog.getText(
                self, tr("쪽 범위"), tr('내보낼 쪽 범위 (1~{n}), 예: 3-12').format(n=n),
                text=f"{page + 1}-{min(n, page + 10)}")
            if not ok:
                return
            try:
                a, _, b = str(txt).partition("-")
                lo = max(1, int(a.strip() or 1)); hi = min(n, int((b or a).strip() or lo))
                pages = list(range(lo - 1, hi))
            except Exception:
                QMessageBox.warning(self, tr("쪽 범위"), tr("3-12 처럼 적어 주세요."))
                return
        if not pages:
            return
        # 261203-6(텍스트 창 SOT §7.1, 사용자 지시): 지금 보이는 글 — 원문만·번역만·나란히(둘 다), 이름 끝 _한글/_eng
        from viewer.text_word import export_docx_views_job, snapshot_fixes, view_paths, suffix_for
        from viewer.study import offline_mt as _mt
        tp = self.text_panel
        on = tp.translate_enabled()
        want_tr = on
        want_orig = (not on) or tp.translate_mode() == "side"
        direction = tp.translate_direction()
        if want_tr and not (_mt.engine_importable() and all(_mt.model_ready(p) for p in _mt.PAIRS)):
            ans = QMessageBox.question(
                self, tr("Word 로 저장"),
                tr("번역 모델이 없습니다 — 도구 › 구성요소 설치에서 번역 모델을 받을 수 있습니다") + "\n\n" + tr("원문만 저장할까요?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
            if ans != QMessageBox.StandardButton.Yes:
                return
            want_tr, want_orig = False, True
        if direction in ("en-ko", "ko-en"):
            pair = direction
        else:
            pair = _mt.detect_pair([r.get("text", "") for r in tp.rows()]) or "en-ko"
        orig_lang = "ko" if pair == "ko-en" else "en"
        first_lang = orig_lang if want_orig else ("en" if orig_lang == "ko" else "ko")
        from PyQt6.QtWidgets import QFileDialog
        dst, _ = QFileDialog.getSaveFileName(
            self, tr("Word 로 저장"), str(Path(cur).with_suffix("")) + suffix_for(first_lang) + ".docx",
            tr("Word 문서 (*.docx)"))
        if not dst:
            return
        base = str(Path(dst).with_suffix("")) if dst.lower().endswith(".docx") else str(dst)
        paths = view_paths(base, orig_lang, want_orig, want_tr)
        others = [p for p in paths.values() if os.path.normcase(p) != os.path.normcase(dst) and os.path.exists(p)]
        if others:
            ans = QMessageBox.question(
                self, tr("Word 로 저장"),
                tr("이미 있는 파일을 덮어씁니다:\n{names}").format(names="\n".join(Path(p).name for p in others)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                return
        # 261014-5(텍스트 창 SOT §7, 응답성 SOT §4): 배경 스레드 + 진행창(취소) — 종전에는 메인이 바쁨 커서로 멈춰 있었다.
        from viewer.twoup import MergeCancelled
        styles, omit = tp.styles(), tp.omit_tables()
        fixes = snapshot_fixes()
        forced = {int(p) for (f, p) in (getattr(self, "_text_force_ocr", None) or set()) if str(f) == str(cur)}
        remember = not getattr(mv._doc, "password_protected", True)   # 261203-15(텍스트 창 SOT §11.8)
        out = {}

        def _job(progress):
            ok_, msg_, made_ = export_docx_views_job(cur, pages, styles, paths=paths, direction=direction,
                                                     omit_tables=omit, fixes=fixes, forced_pages=forced,
                                                     progress=progress, remember=remember)
            if not ok_ and not msg_:
                raise MergeCancelled()
            out["r"] = (ok_, msg_, made_)
            progress(1, 1, tr("완료"))
        res = self._run_merge_job(_job, tr("Word 로 저장"), counts=False, lower=True, reads=[cur])   # 글이 'k/n' 을 말한다(디자인 SOT §2.7, 261026-2)
        if res.get("cancelled"):
            self.status.showMessage(tr("Word 저장을 취소했습니다."), 4000)
            return
        ok, msg, made = out.get("r") or (False, res.get("err") or tr("알 수 없는 오류"), [])
        if ok:
            from viewer.convert import untranslated          # 형식 변환 SOT §2.6.1(261205-50)
            note = untranslated.note_for([paths.get("tr")])
            self.status.showMessage(tr('Word 저장: {name} ({n}쪽)').format(
                name=" · ".join(Path(p).name for p in made), n=len(pages)) + (" · " + note if note else ""), 8000)
        else:
            QMessageBox.warning(self, tr("Word 저장"), tr('실패: {msg}').format(msg=msg))

    def _bm_tree_for_pane(self, pane=None):
        """261019-3(마스터 §4.7.21): 그 창(없으면 활성 창)의 책갈피창 — 2단에서 아래 책갈피창이 보일 때만 2창 것."""
        split = bool(getattr(self, "_split_on", False))
        p = getattr(self, "_active_pane", 0) if pane is None else pane
        rt = getattr(self, "bookmark_tree_right", None)
        if split and p == 1 and rt is not None and not rt.isHidden():
            return rt
        return self.bookmark_tree

    def _ask_bookmark(self, target_file: str, page: int, bt=None):
        """260908-1(사용자 요청): 책갈피 제목 **+ 레벨**을 함께 묻는다 → (제목, 레벨, 확인).

        레벨 기본값은 **바로 위(고른) 책갈피와 같은 레벨**이다 — 목차를 이어 쓰는 것이
        보통이라 형제로 놓이는 것이 기대에 맞는다. 한 단계 아래(하위)도 고를 수 있다.
        고른 책갈피가 없으면 레벨 선택이 의미 없으므로 제목만 묻는다."""
        from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLineEdit,
                                     QComboBox, QDialogButtonBox, QLabel)
        try:
            base, top = (bt or self.bookmark_tree).suggest_add_level(target_file)
        except Exception:
            base, top = 1, 1
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("책갈피 추가"))
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel(tr('현재 페이지 <b>p.{page}</b> 에 책갈피를 추가합니다.').format(page=page)))
        form = QFormLayout()
        ed = QLineEdit()
        ed.setPlaceholderText(tr("책갈피 제목"))
        form.addRow(tr("제목"), ed)
        cmb = None
        if top > base:
            # 261116-2(책갈피창·저장 SOT §4.7.27 ①②): 값 = 단계(파일 아래 첫 책갈피 = 1), 표기는 이름 앞 '(단계 N)'.
            #   하위 단계에 있으면 위에 상위 단계들도 — 단계 k 조상 바로 뒤 형제로 넣는다.
            cmb = QComboBox()
            for k in range(1, base):
                cmb.addItem(tr('(단계 {n}) 상위 단계').format(n=k), k)
            cmb.addItem(tr('(단계 {n}) 윗 책갈피와 같은 단계').format(n=base), base)
            cmb.addItem(tr('(단계 {n}) 윗 책갈피의 하위').format(n=base + 1), base + 1)
            cmb.setCurrentIndex(base - 1)                # 기본 = 같은 단계
            form.addRow(tr("단계"), cmb)
        v.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        ed.setFocus()
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return "", None, False
        return ed.text(), (cmb.currentData() if cmb is not None else None), True   # 261116-2: 단계(없으면 None — 기본 자리)

    def _prompt_add_bookmark(self, cur: str, page_1based: int):
        """제목 입력 → 트리 대상 파일에 책갈피 추가(저장은 편집모드 💾). 261019-3: 활성 창의 책갈피창에."""
        bt = self._bm_tree_for_pane()
        if not bt.has_file(cur, warn=True) or not bt.ensure_edit_mode(tr("책갈피 추가")):     # 261019-2(마스터 §4.7.0)
            return
        title, depth, ok = self._ask_bookmark(cur, page_1based, bt=bt)   # 260908-1 · 261116-2: 단계(§4.7.27)
        if not ok:
            return
        bt.add_bookmark(cur, page_1based, title, depth=depth)
        self.status.showMessage(
            tr('책갈피 추가됨: {title}  (p.{page_1based}) — 책갈피창 편집(✏)에서 저장(💾)해야 PDF에 반영됩니다.').format(title=title or tr('(제목 없음)'), page_1based=page_1based), 6000)

    @korea_only                 # 한국 전용(다국어 SOT §7) — 단축키·우클릭·자동 호출도 막는다
    def _on_create_study_requested(self, file_path: str):
        """260606-5: 책갈피창 파일 우클릭 '단어장 생성' → 해당 파일을 열고 빌드."""
        p = Path(file_path)
        if not p.exists() or p.suffix.lower() != ".pdf":
            QMessageBox.information(self, tr("단어장"), tr('PDF 파일이 아닙니다: {name}').format(name=p.name))
            return
        cur = self.main_view.current_file() if self.main_view else None
        try:
            same = cur and Path(cur).resolve() == p.resolve()
        except Exception:
            same = False
        if not same:
            # 메인 로드 → _study_pdf 가 이 파일로 설정됨
            self._load_main(HistoryItem(str(p), 0, "", "bookmark"), then=self._action_build_study)   # 261108-22: 연 뒤에
            return
        self._action_build_study()

    def _action_batch_ocr(self, checked: bool = False, file_path: str = None, bt=None):
        """260606-11: OCR 1회로 단어장·책갈피. 도구 메뉴/트리 우클릭/읽기 제안에서.
        261019-3: `bt` = 우클릭한 책갈피창(없으면 활성 창의 책갈피창) — 책갈피는 그 창에.
        261102-6(사용자 지시): 이름 '일괄 OCR', **모든 언어** — 단어장 단계만 한국어 화면에서(다국어 SOT §7)."""
        if self._batch_ocr_busy(tr("일괄 OCR")):          # 261210-3: 폴더 일괄이 내려 둔 채 도는 중
            return
        cur = self.main_view.current_file() if self.main_view else None
        p = Path(file_path) if file_path else (Path(cur) if cur else None)
        if p is not None and (not p.exists() or p.suffix.lower() != ".pdf"):
            p = None
        # 261205-1(책갈피창·저장 SOT §4.4.2 B3, 사용자 지시): 먼저 대상 — 현재 파일(기본) / 폴더
        from viewer.widgets.batch_ocr_target import BatchOcrTargetDialog
        fprefs = self._prefs.setdefault("ocr_folder", {})
        dlg = BatchOcrTargetDialog(self, file=p, folder=str(p.parent) if p is not None else "",
                                   sub=bool(fprefs.get("sub", True)))
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return
        v = dlg.values()
        if v.get("mode") == "folder":
            self._batch_ocr_folder(v["folder"], sub=bool(v.get("sub")), renew=bool(v.get("renew")))
            return
        self._study_bm_tree = bt
        try:
            same = cur and Path(cur).resolve() == p.resolve()
        except Exception:
            same = False
        run = lambda: self._study_build_run(also_bookmarks=True, with_vocab=korea_only_visible())
        if not same:
            self._load_main(HistoryItem(str(p), 0, "", "bookmark"), then=run)   # 261108-22(§4.9): 연 뒤에
            return
        run()

    def _maybe_offer_ocr(self, view) -> bool:
        """읽기 ▶ 를 누를 때 — 시작 쪽이 우리 글자층이 아니면 OCR 을 먼저 권한다(261108-30, 영상·음성 SOT §1.11).
        True = 여기서 맡았다(취소했거나 OCR 뒤에 읽기 시작), False = 곧바로 읽는다.
        종전(260606-11)에는 단어장이 없고 글이 20자 아래일 때만 물었고, 한국 화면은 단어장·책갈피 일괄 OCR 을 권했다 —
        스캐너가 만든 보이지 않는 층이 있으면 묻지 않고 그 층을 읽었다. 판정은 배경(`read_ocr_offer.judge`)."""
        try:
            from viewer import read_ocr_offer
            return read_ocr_offer.offer(self, view)
        except Exception:
            return False

    def _on_thumb_order_changed(self):
        """260915-1(§4.7.7): 썸네일 쪽 순서가 바뀜(미저장) — 본문 넘김 순서를 맞추고 썸네일 강조를 본문 쪽에.
        지운 뒤 어느 쪽으로 갈지는 지우는 쪽(`PageThumbs._delete_selected` — 목록의 바로 위, 261014-1)이 정한다."""
        if not getattr(self, "_hist_applying", False):
            self._hist_pages_changed()             # 261012-10(§4.6.8): 쪽 편집 되돌리기 기록
        self._push_nav_filter()
        try:
            mv = self.main_view
            if mv and mv._doc is not None and self.page_thumbs.row_of_page(mv.current_page()) >= 0:
                if len(self.page_thumbs.list.selectedItems()) <= 1:
                    self.page_thumbs.select_page(mv.current_page())
        except Exception:
            pass

    @staticmethod
    def _pending_sig(path) -> tuple:
        """저장 전 크롭·회전 대기값의 지문 — 261115-3: 파일을 연 순간과 견준다."""
        from viewer import page_crop as _pc, page_rotate as _pr
        return (repr(sorted(_pc.pending(path).items())), repr(sorted(_pr.pending(path).items())))

    def _page_edits_dirty(self, since_open: bool = False) -> bool:
        """260821: 썸네일 페이지 삭제/이동 미저장 여부(💾 저장 통합용).
        261010-13(§4.7.15): 본문 파일의 **저장 전 크롭**도 — 같은 저장 길로 원본에 들어간다.
        261115-3(§4.7.16, 사용자 결정): `since_open` — 다른 파일로 옮길 때는 **이번에 그 파일을 연 뒤 생긴** 저장 전 크롭·회전만 센다."""
        try:
            from viewer import page_crop as _pc
            cur = self.main_view.current_file() if self.main_view else None
            if cur and not str(cur).lower().endswith(".pdf"):
                cur = None          # 261103-19(사진 보기 SOT 4.14 G1): 크롭·회전 대기값을 PDF 저장 길로 넘기는 것은 PDF 만
            base = (self.__dict__.get("_open_pending_base") or {}).get(os.path.normcase(str(cur))) if (cur and since_open) else None
            if base is not None:
                sig = self._pending_sig(cur)
                if sig != base and sig != self._pending_sig(None):    # 비었으면(저장·되돌림) 묻지 않는다
                    return True
            else:
                if cur and _pc.has_pending(cur):
                    return True
                from viewer import page_rotate as _pr       # 261011-2(§4.7.16): 저장 전 회전도 같은 저장 길로
                if cur and _pr.has_pending(cur):
                    return True
        except Exception:
            pass
        try:
            pt = self.page_thumbs
            return bool(getattr(pt, "_doc", None)) and pt.is_page_dirty()
        except Exception:
            return False

    def _edit_save_dst(self, src, shift: bool, ask: bool = True):
        """저장 목적지 결정 — shift 없으면 원본 덮어쓰기, shift 면 새 이름. (dst_path, overwrite) 반환.

        261031-14(마스터 §4.7.13, 사용자 지시·결정): 새 이름은 **저장 창에서 폴더·이름을 고른다**(기본 = `<원본>_edited.pdf`,
        충돌 시 (k)) — 메뉴·책갈피창 '다른 이름으로 저장', Shift+저장, 서명 가드 '새 이름', 다른 창 '새 이름으로 저장' 모두.
        `ask=False` 는 덮어쓰기 실패 뒤 자동으로 비켜 쓰는 오류 복구 길(묻지 않는다 — 거기서 취소하면 편집을 잃는다).
        고르다 취소하면 `SaveCancelled`. 원본 자리를 고르면 덮어쓰기(서명 가드·다른 창 확인을 그대로 탄다)."""
        from pathlib import Path as _P
        src = _P(src)
        if not shift:
            return src, True                         # 원본 덮어쓰기
        base = src.stem + "_edited"
        d = src.with_name(base + ".pdf")
        if d.exists():
            for k in range(1, 1000):
                d = src.with_name(f"{base} ({k}).pdf")
                if not d.exists():
                    break
        if not ask:
            return d, False
        from PyQt6.QtWidgets import QFileDialog
        picked, _f = QFileDialog.getSaveFileName(self, tr("다른 이름으로 저장"), str(d), "PDF (*.pdf)")
        if not picked:
            from viewer.file_overwrite import SaveCancelled
            raise SaveCancelled(tr("저장을 취소했습니다 — 원본은 그대로입니다."))
        p = _P(picked)
        if p.suffix.lower() != ".pdf":
            p = p.with_name(p.name + ".pdf")
        if os.path.normcase(os.path.abspath(str(p))) == os.path.normcase(os.path.abspath(str(src))):
            return src, True                         # 원본 자리를 골랐다 → 덮어쓰기 길
        return p, False

    # ── 260915-2(§4.7.8): 다른 PolyPDF 창과의 핸드셰이크 ─────────────────
    def _on_instance_request(self, op, path, page=None) -> dict:
        """다른 창의 요청 처리 — query(열고 있나·미저장 편집) / release(놓기) / reload(다시 열기) / show(가상 프린터가 넘긴 파일)."""
        from viewer.instance_link import same_file
        panes = [(i, mv) for i, mv in enumerate(getattr(self, "_mv", []))
                 if mv.current_file() and same_file(mv.current_file(), path)]
        if op == "query":
            if not panes:
                return {"open": False}
            dirty = bool(self._in_edit() and (
                getattr(self, "_edit_dirty", False) or self._page_edits_dirty() or self._page_edit_paths())
                or self._bm_dirty_trees())                   # 261211-225: 아래 책갈피창의 고침도
            return {"open": True, "dirty": dirty, "title": self.windowTitle()}
        if op == "release":
            if not panes:
                return {"ok": True, "page": 0}
            if self._on_instance_request("query", path).get("dirty"):
                return {"ok": False, "dirty": True}
            i, mv = next(((i, mv) for i, mv in panes if i == self._active_pane), panes[0])
            pg = int(mv.current_page())
            self._peer_released = {"path": str(path), "pane": i, "page": pg, "active": self._active_pane}
            self._close_main_view_doc()
            QApplication.processEvents()
            self.status.showMessage(
                tr("다른 PolyPinax 창이 '{name}' 을(를) 저장하는 동안 닫았습니다.").format(name=Path(path).name), 8000)
            return {"ok": True, "page": pg}
        if op == "reload":
            st = getattr(self, "_peer_released", None)
            self._peer_released = None
            if st and same_file(st["path"], path) and Path(path).exists():
                from PyQt6.QtCore import QTimer

                def _reopen():
                    try:
                        if getattr(self, "_split_on", False):
                            self._set_active_pane(st["pane"])
                        self._load_main(HistoryItem(str(path), int(page or st["page"]), "", "bookmark"))
                        # 261016-5(마스터 §4.7.8·§4.7.20, SOT 점검): `release` 가 두 창을 다 비웠다 — 다른 창도 되살리고 활성 창을 되돌린다
                        self._restore_other_panes()
                        if getattr(self, "_split_on", False) and st.get("active") in (0, 1):
                            self._set_active_pane(st["active"])
                        self.status.showMessage(tr("'{name}' 을(를) 다시 열었습니다(저장됨).").format(name=Path(path).name), 6000)
                    except Exception:
                        pass
                QTimer.singleShot(0, _reopen)          # 응답을 먼저 보내고 연다
            return {"ok": True}
        if op == "show":                               # 261031-4: 가상 프린터 받는 창이 넘긴 파일(가상 프린터 SOT §4.4)
            return self._vprinter_peer_show(path)
        if op == "photo":                              # 261112-10: 기본 사진 앱으로 두 번 누른 사진 — 사진 모드인 창만 받는다(사진 보기 SOT §4.45)
            return self._photo_peer_open(path)
        if op == "open_photo":                         # 261211-79(노트 SOT §9.7): PolyNote 관련자료의 사진 — 사진 모드로
            from PyQt6.QtCore import QTimer
            if not path or not Path(path).is_file():
                return {"ok": False}

            def _go_photo():
                if self.isMinimized():
                    self.showNormal()
                self.raise_()
                self.activateWindow()
                self.open_in_photo_mode(str(path))
            QTimer.singleShot(0, _go_photo)            # 응답을 먼저 보내고 연다
            return {"ok": True}
        if op == "open_right":                         # 261211-77(노트 SOT §11.4): PolyNote 가 내보낸 PDF — 2창에
            from PyQt6.QtCore import QTimer
            if not path or not Path(path).exists():
                return {"ok": False}

            def _go():
                if self.isMinimized():
                    self.showNormal()
                self.raise_()
                self.activateWindow()
                self.open_in_right_pane(str(path))
            QTimer.singleShot(0, _go)                  # 응답을 먼저 보내고 연다
            return {"ok": True}
        if op == "update_quit":                        # 261113-2: 다른 창이 업데이트하려고 곧 닫는다(릴리스 SOT §14.5 U25)
            return self._on_peer_update_quit()
        if op == "folder_moved":                       # 261211-231(§4.7.14): 다른 창이 폴더 이름을 바꿨다 — 이 창의 기억만 고친다
            from viewer.pathutil import moved_path
            self._saved_paths_follow(lambda p: moved_path(p, path, page), folder=True, save=False)
            return {"ok": True}
        return {"error": tr('알 수 없는 요청: {op}').format(op=op)}

    def _ask_peer_release(self, name: str, holders: list) -> str:
        """다른 창이 열고 있을 때 묻는다 → "release" / "rename" / "cancel". 검사가 바꿔 끼울 수 있게 따로."""
        dirty = any(h.get("dirty") for h in holders)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning if dirty else QMessageBox.Icon.Question)
        box.setWindowTitle(tr("다른 PolyPinax 창에서 열려 있음"))
        n = len(holders)
        head = (tr("'{name}' 을(를) 다른 PolyPinax 창 {n}개에서 보고 있습니다.\n\n그 창이 파일을 읽는 동안 덮어쓰면, 그 창은 바뀐 파일을 옛 상태로 읽어 화면이 깨지거나 오류가 날 수 있습니다.").format(name=name, n=n))
        if dirty:
            box.setText(tr('{head}\n\n그 창에 이 파일의 저장하지 않은 편집이 있어 닫을 수 없습니다.\n그 창에서 편집을 저장하거나 되돌린 뒤 다시 저장하거나, 새 이름으로 저장하세요.').format(head=head))
            b_rel = None
        else:
            box.setText(tr('{head}\n\n그 창에서 파일을 잠시 닫고 저장한 뒤, 그 창은 보던 쪽으로 다시 엽니다.').format(head=head))
            b_rel = box.addButton(tr("닫고 저장"), QMessageBox.ButtonRole.AcceptRole)
        b_new = box.addButton(tr("새 이름으로 저장"), QMessageBox.ButtonRole.ActionRole)
        b_no = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_rel or b_new)
        box.setEscapeButton(b_no)
        run_modal(box)
        c = box.clickedButton()
        if b_rel is not None and c is b_rel:
            return "release"
        if c is b_new:
            return "rename"
        return "cancel"

    SAVE_REPLACE_TRIES = 4                          # 바꿔치기 재시도(0.15초 × 3 = 약 0.45초) — 그 뒤는 제자리 덮어쓰기

    def _action_save_as(self, _checked=False, *, bt=None, file_path=None):
        """260930-2(§4.7.13): '다른 이름으로 저장' — 💾 와 **같은 길**에 Shift 만 세운 것.

        저장 순서·다른 창 확인·배경 파일 작업(마스터 §4.7.5·§4.7.8)을 그대로 타야 하므로
        저장 경로를 새로 만들지 않는다. 깃발은 한 번 쓰고 반드시 내린다.
        261008-1: 책갈피창 우클릭이면 그 책갈피창(`bt`)의 **누른 파일**(`file_path`)에.
        """
        bt = bt or self.bookmark_tree
        self._force_save_as = True
        try:
            bt._op_save(file_path=file_path)
        finally:
            self._force_save_as = False

    def _finalize_save(self, src, produced, shift=None, carry=True) -> str:
        """원본 덮어쓰기 저장의 단일 길(마스터 §4.7.5). 261010-28(보안 SOT §7.2·S11): 암호 PDF 의 기억·세션 암호를
        저장한 파일로 옮긴다 — 키가 SHA-256(경로+크기)라 크기가 바뀌면 다시 열 때 암호를 또 물었다.
        261112-12(책갈피창·저장 SOT §4.7.5 의 3): 새 이름이 되면 꾸밈·링크·OCR 옆 파일도 여기서 새 이름에 복사 —
        `carry=False` 는 쪽 번호를 직접 다시 매기는 쪽 편집 저장뿐."""
        pw, remembered = None, False
        try:
            from viewer import secure_store
            pw = secure_store.recall_any(src)               # 원본 크기 키 — 바꿔치기 **전에** 읽는다
            remembered = bool(pw) and bool(secure_store.recall_password(src))
        except Exception:
            pass
        keep_page = self._page_to_keep(src)                 # 261014-1(§4.7.5): 바꿔치기가 본문을 닫기 **전에**
        try:
            final = self._finalize_save_place(src, produced, shift)
        except Exception:
            self._reopen_closed_panes()                     # 261211-246(§4.7.5): 저장하지 못했다 — 닫은 본문과 보관한 쪽 편집을 되살린다
            raise
        if final and os.path.normcase(str(final)) != os.path.normcase(str(src)):
            self._carry_tags([(src, final)])                # 261111-10(태그 SOT §6.1-⑥): 다른 이름으로·잠겨 새 이름으로 저장 — 태그도
            if carry and str(src).lower().endswith(".pdf"):
                # 261112-12: 꾸밈·숨김·링크·OCR·텍스트 창 고침도 — 길마다 따로 옮기면 빠지는 길이 생긴다(텍스트 창 반영·빈 서명 칸·
                #   OCR 묶음이 빠져 새 파일을 열면 꾸밈이 사라졌다). 사진 → 새 PDF 는 해당 없음
                self._remap_page_keys(str(src), str(final), None)
        self._save_keep_page = (os.path.normcase(str(final)), keep_page) if keep_page is not None else None
        # 261102-4(응답성 SOT §6, 사용자 보고 '저장한 후 빈 화면이 표시되고 응답 없음이었다가 돌아왔다'): 놓은 파일을
        #   메인이 다시 열기 전에(책갈피창 새로 고침·본문) 배경에서 한 번 훑어 백신 검사를 먼저 치른다 — `_warm_read`
        sig = []

        def _warm(p=str(final)):
            from viewer import edit_recover
            sig.append(edit_recover.file_sig(p))        # 261211-227(§4.7.32): 앱이 저장한 것 — '밖에서 바뀐 원본' 과 가른다
            _warm_read(p)
        self._file_op_bg(_warm, tr("저장 중: {name}").format(name=Path(str(final)).name))
        self._recover_saved(final, sig[0] if sig else None)
        if pw:
            try:
                from viewer import secure_store
                secure_store.set_session(final, pw)
                if remembered:
                    secure_store.remember_password(final, pw)
            except Exception:
                pass
        return final

    def _page_to_keep(self, src):
        """261014-1(마스터 §4.7.5, 사용자 요청 '저장 시 현재 페이지에서 이동하지 않게'): 본문이 `src` 를 보고 있으면 그 쪽.
        끼워 둔(스테이징) 쪽은 저장 뒤 번호가 달라 여기서 넘기지 않는다 — 쪽 편집 저장은 새 번호를 직접 준다."""
        try:
            mv = self.main_view
            cur = mv.current_file() if mv is not None else None
            if not cur or os.path.normcase(str(cur)) != os.path.normcase(str(src)):
                return None
            pg = int(mv.current_page())
            return None if self.page_thumbs.is_staged_page(pg) else pg
        except Exception:
            return None

    def _finalize_save_place(self, src, produced, shift=None) -> str:
        """260822: 편집 저장 산출물(produced 임시 PDF)을 목적지에 배치.
        기본=원본 덮어쓰기(열린 핸들 닫고 교체), Shift+저장=`_edited`(충돌 시 (k)).
        최종 경로(str) 반환. 로드·책갈피창 갱신은 호출측이 수행(§4.7.5)."""
        from pathlib import Path as _P
        import os as _os
        if shift is None:
            # 260930-2(§4.7.13): 파일 메뉴의 '다른 이름으로 저장' 은 Shift 를 누를 수 없다 —
            #   한 번만 서는 깃발로 같은 길을 탄다(저장 규칙을 두 벌로 만들지 않는다).
            shift = bool(getattr(self, "_force_save_as", False)) or bool(
                QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        src = _P(src); produced = _P(produced)
        # 261103-19(사진 보기 SOT 4.14 G1): 원본이 PDF 가 아니면(사진 등) **덮어쓰지 않는다** — 바꿔치기하면 JPG 가
        #   PDF 내용이 된다. 새 이름(.pdf)으로만 저장한다. 가드는 이 한 곳(모든 원본 저장이 이 함수를 지난다).
        if src.suffix.lower() != ".pdf":
            shift = True

        def _pick(sh):
            """새 이름 고르기를 취소하면 임시 산출물을 지우고 그대로 알린다(261031-14)."""
            from viewer.file_overwrite import SaveCancelled
            try:
                return self._edit_save_dst(src, sh)
            except SaveCancelled:
                try:
                    produced.unlink(missing_ok=True)
                except Exception:
                    pass
                raise
        dst, overwrite = _pick(shift)
        if overwrite and dst.suffix.lower() != ".pdf":      # 261103-19(G1): 어떤 길로도 PDF 아닌 파일 덮어쓰기는 없다
            try:
                produced.unlink(missing_ok=True)
            except Exception:
                pass
            from viewer.file_overwrite import SaveCancelled
            raise SaveCancelled(tr("PDF 가 아닌 원본은 덮어쓰지 않습니다 — 원본은 그대로입니다."))
        if overwrite:
            # 보안 SOT §4: 서명된 PDF 에 덮어쓰면 서명이 깨진다 — 가드는 이 한 곳(서명 자체의 저장은 건너뛴다)
            g = self._sign_guard(dst)
            if g == "cancel":
                try:
                    produced.unlink(missing_ok=True)
                except Exception:
                    pass
                from viewer.file_overwrite import SaveCancelled
                raise SaveCancelled(tr("저장을 취소했습니다 — 서명한 원본은 그대로입니다."))
            if g == "new":
                dst, overwrite = _pick(True)
        if overwrite:
            # 261207-25(응답성 SOT §4.3 '내린 일이 읽는 파일', 점검 261207-24 U4): 내려 둔 일이 이 파일을 읽는 중이면 덮어쓰지 않는다 —
            #   편집은 그대로 남고, 일이 끝난 뒤 다시 저장한다. 조용히 삼키는 호출부도 있어 여기서 알린다.
            who = self._lowered_reader(dst)
            if who:
                try:
                    produced.unlink(missing_ok=True)
                except Exception:
                    pass
                from viewer.file_overwrite import SaveCancelled
                msg = tr("'{title}' 이 이 파일을 읽는 중입니다 — 끝난 뒤 저장하세요.\n편집은 그대로 남아 있습니다.").format(title=who)
                QMessageBox.information(self, tr("저장"), msg)
                raise SaveCancelled(msg)
        if not overwrite:
            err = self._file_op_bg(lambda: _os.replace(str(produced), str(dst)), tr('새 이름으로 저장 중: {name}').format(name=dst.name))
            if err is not None:
                raise err
            # 260915-2: 새 파일로 저장해도 썸네일의 편집 목록을 비운다 — 안 그러면 호출측이 새 파일을
            #   열 때 '저장하지 않은 쪽 편집이 있다' 고 다시 묻는다(방금 저장했는데).
            self._close_main_view_doc()
            return str(dst)
        # 260915-2(§4.7.8, 사용자 지시): 다른 PolyPDF 창이 같은 PDF 를 보고 있으면 설명하고 묻는다 —
        #   [닫고 저장] 그 창이 놓게 한 뒤 저장하고 보던 쪽으로 다시 열게 / [새 이름으로 저장] / [취소].
        #   그 창에 저장 안 한 편집이 있으면 [닫고 저장] 은 없다(그 창 편집 보호).
        link = getattr(self, "_instance_link", None)
        released = []
        if link is not None:
            holders = self._peer_bg(lambda: link.holders(dst), tr("다른 PolyPinax 창 확인 중…")) or []
            if holders:
                choice = self._ask_peer_release(dst.name, holders)
                if choice == "cancel":
                    try:
                        produced.unlink(missing_ok=True)
                    except Exception:
                        pass
                    from viewer.file_overwrite import SaveCancelled
                    raise SaveCancelled(tr("저장을 취소했습니다 — 원본은 그대로입니다."))
                if choice == "rename":
                    fb, _ov = _pick(True)
                    if _ov:                                  # 저장 창에서 원본 자리를 골랐다 — 다른 창이 쥐고 있어 쓸 수 없다
                        try:
                            produced.unlink(missing_ok=True)
                        except Exception:
                            pass
                        from viewer.file_overwrite import SaveCancelled
                        raise SaveCancelled(tr("다른 PolyPinax 창이 연 원본에는 새 이름으로 저장할 수 없습니다."))
                    err = self._file_op_bg(lambda: _os.replace(str(produced), str(fb)),
                                           tr('새 이름으로 저장 중: {name}').format(name=fb.name))
                    if err is not None:
                        raise err
                    self._close_main_view_doc()      # 위 Shift 저장과 같은 이유
                    return str(fb)
                released = self._peer_bg(lambda: link.release(holders, dst),
                                          tr("다른 PolyPinax 창이 파일을 놓기를 기다리는 중…")) or []
        try:
            return self._place_over_original(src, produced, dst)
        finally:
            if released:
                self._peer_bg(lambda: link.reload(released, dst), tr("다른 PolyPinax 창에 다시 열게 하는 중…"))

    def _peer_bg(self, fn, label: str):
        """261014-17(응답성 SOT §4.4, 마스터 §4.7.8): 다른 PolyPDF 창에 묻고 기다리는 일을 **배경 스레드**에서 — 멈춘 창 하나가
        연결 0.3초·응답 3초를 붙들어 메인이 섰다. 요청마다 소켓은 그 스레드에서 새로 만든다(`InstanceLink._request`).
        결과(실패면 None). 진행창은 0.3초가 넘을 때만 보인다."""
        out = {}

        def _job(progress):
            progress(0, 1, label)
            try:
                out["v"] = fn()
            except Exception:                        # noqa: BLE001 — 확인 실패는 '다른 창 없음' 과 같게
                out["v"] = None
            progress(1, 1, tr("완료"))
        self._run_merge_job(_job, tr("다른 PolyPinax 창"), cancellable=False)
        return out.get("v")

    def _file_op_bg(self, fn, label: str, title: str = None):
        """260915-9(응답성 SOT §4.4): 파일 옮기기·덮어쓰기를 **배경 스레드 + 진행창**에서. 실패면 그 예외, 성공이면 None.

        `os.replace` 도 메인에서 부르지 않는다 — 방금 쓴 큰 파일은 실시간 백신 검사가 끝날 때까지 이름 바꾸기가
        붙들려 실측 **2.6초·21.4초** 메인이 섰다(82MB). 진행창은 0.3초가 넘을 때만 보이고, 도중 취소는 받지 않는다."""
        out = {}
        try:                                         # 261211-103(동영상 보기 SOT §4.4·R3) P3: 파일 작업 앞 — 재생 중인 동영상이 파일을 쥐고 있지 않게
            from viewer import video_player
            video_player.release_all(self)
        except Exception:
            pass

        def _job(progress):
            progress(0, 1, label)
            try:
                fn()
            except Exception as e:                   # noqa: BLE001
                out["e"] = e
            progress(1, 1, tr("완료"))
        self._file_op_depth = getattr(self, "_file_op_depth", 0) + 1   # 261103-11: 미룬 알림이 이 안에서 뜨지 않게
        try:
            res = self._run_merge_job(_job, title or tr("원본에 저장"), cancellable=False)
        finally:
            self._file_op_depth -= 1
        if "e" in out:
            return out["e"]
        return None if res.get("ok") else RuntimeError(res.get("err") or "파일 작업 실패")

    def _place_over_original(self, src, produced, dst) -> str:
        """원본 자리에 놓기 — 바꿔치기 → 제자리 덮어쓰기 → `_edited`(§4.7.5). 파일 작업은 모두 배경(`_file_op_bg`)."""
        from pathlib import Path as _P
        import os as _os
        import time as _t
        made = self._first_backup(dst, produced)    # 261107-29(§4.7.5): 첫 덮어쓰기면 처음 원본을 `_원본` 에 — 못 만들면 저장하지 않는다
        self._close_main_view_doc()                  # 원본 잠금 해제(뷰어·썸네일·표 찾기 핸들) — 메인에서
        QApplication.processEvents()
        last = self._file_op_bg(lambda: _os.replace(str(produced), str(dst)), tr('원본에 놓는 중: {name}').format(name=dst.name))
        if last is None:
            return str(dst)
        # 260913-4: 참조 순환에 갇혀 아직 안 닫힌 핸들이 있으면 풀린다 — 실패 때만, Qt 객체가 섞일 수 있어 **메인에서**.
        import gc as _gc
        _gc.collect()
        QApplication.processEvents()
        # 260908-1: 핸들이 늦게 풀리면(백신 검사·썸네일 정리) 짧게 다시 시도한다.
        # 260915-1(사용자 보고 "지금도 마찬가지로 발생"): 배경 스레드(색인·목록 조사·텍스트 창 작업)가 원본을 읽고
        #   있으면 UI 가 그 핸들을 닫을 수 없어 바꿔치기가 끝내 거부된다. 그런 핸들은 쓰기 공유를 허용하므로
        #   **같은 파일에 제자리로** 덮어쓴다(백업·되돌리기 포함). 실측 232MB 3~7초 — 역시 배경에서(260915-8).
        from viewer.file_overwrite import overwrite_in_place

        def _retry_then_in_place(_p=produced, _d=dst):
            for _i in range(self.SAVE_REPLACE_TRIES - 1):
                _t.sleep(0.15)
                try:
                    _os.replace(str(_p), str(_d))
                    return
                except OSError:
                    pass
            overwrite_in_place(_p, _d)
        last = self._file_op_bg(_retry_then_in_place, tr('원본에 쓰는 중: {name}').format(name=dst.name)) or None
        if last is None:
            return str(dst)
        # 그래도 안 되면(다른 프로그램이 쓰기를 막고 열었거나 읽기 전용) `_edited` 로 저장하고
        #   **알린다**. 알림은 호출측이 책갈피창을 갱신하고 새 파일로 옮긴 **뒤에** 뜨게 미룬다.
        fb, _ = self._edit_save_dst(src, True, ask=False)     # 261031-14: 오류 복구 길은 묻지 않는다
        err = self._file_op_bg(lambda: _os.replace(str(produced), str(fb)), tr('새 이름으로 저장 중: {name}').format(name=fb.name))
        if made:                                     # 261107-29: 원본이 그대로다 — 이 저장에서 만든 백업은 거둔다
            from viewer import photo_backup as _pb
            self._file_op_bg(lambda b=made: _pb.drop_backup(b), tr('원본에 놓는 중: {name}').format(name=dst.name))
        if err is not None:
            raise err
        msg = (tr('원본을 덮어쓰지 못해 다른 이름으로 저장했습니다.\n\n저장한 파일: {name}\n원본: {name2}\n\n원인: {last}\n\n다른 프로그램이 원본을 열고 있거나 읽기 전용이면, 닫거나 해제한 뒤 다시 저장해 주세요.').format(name=fb.name, name2=src.name, last=last))
        from PyQt6.QtCore import QTimer

        def _warn():
            # 261103-11: 저장 뒤 사본 확인(`_mirror_state`)도 `_file_op_bg` 의 진행 루프를 돌아(261102-4) singleShot(0) 이
            #   그 안에서 터져, 알림이 책갈피창 갱신·새 파일 이동 **전에** 떴다 — 배경 파일 작업이 도는 동안은 다시 미룬다
            if getattr(self, "_file_op_depth", 0) > 0:
                QTimer.singleShot(50, _warn)
                return
            try:
                QMessageBox.warning(self, tr("저장"), msg)
            except Exception:
                pass
        QTimer.singleShot(0, _warn)
        return str(fb)

    # ── 261107-29(마스터 §4.7.5, 사용자 결정 D1·D2): 처음 원본은 `_원본` 에 · PDF 원본으로 되돌리기 ──────────
    def _first_backup(self, dst, produced):
        """원본 자리에 놓기 전 — 그 PDF 의 첫 덮어쓰기면 손대지 않은 원본을 백업 자리에 복사(배경). 만든 백업 경로(이미 있으면 None).
        원본을 바꾸는 다른 작업(되돌리기)이 돌거나 백업을 못 만들면 임시 산출물을 지우고 예외 — 원본은 그대로, 편집은 남는다."""
        from viewer import photo_backup

        def _drop_produced():
            try:
                Path(str(produced)).unlink(missing_ok=True)
            except Exception:
                pass
        if self.__dict__.get("_photo_orig_busy"):
            _drop_produced()
            raise OSError(tr("원본을 바꾸는 다른 작업(원본으로 되돌리기 등)이 아직 끝나지 않아 저장하지 않았습니다 — 원본은 그대로입니다."))
        self._photo_sync_backup_dir()                # 환경설정 '원본 백업 폴더 (사진·PDF)'
        out = {}
        err = self._file_op_bg(lambda: out.update(b=photo_backup.ensure_backup(dst)),
                               tr("원본 백업 중: {name}").format(name=Path(str(dst)).name))
        if err is not None:
            _drop_produced()
            raise OSError(tr("처음 원본을 백업하지 못해 저장하지 않았습니다 — 원본은 그대로입니다.\n\n백업 자리: {where}\n원인: {e}").format(
                where=photo_backup.backup_dir_for(dst), e=err))
        return out.get("b")

    def _pdf_backup_of(self, path):
        """그 PDF 의 처음 원본 백업(없으면 None) — 책갈피창·'파일 ▸' 메뉴가 '원본으로 되돌리기' 를 보일지 묻는다(백업 폴더 한 번 읽기)."""
        if not path or not str(path).lower().endswith(".pdf"):
            return None
        try:
            from viewer import photo_backup
            self._photo_sync_backup_dir()
            return photo_backup.find_backup(str(path), same_ext=True)
        except Exception:
            return None

    def _pdf_restore_ask(self, path) -> None:
        """우클릭 '원본으로 되돌리기'(PDF) — 확인 창 [되돌리기] 뒤 `_pdf_restore_original`."""
        bk = self._pdf_backup_of(path)
        if not bk:
            self.status.showMessage(tr("이 파일의 원본 백업이 없습니다."), 5000)
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("원본으로 되돌리기"))
        box.setText(tr("'{name}' 을(를) 처음 원본으로 되돌릴까요?").format(name=Path(str(path)).name) + "\n\n"
                    + tr("지금 파일은 휴지통으로 보내고, 처음 덮어쓸 때 백업해 둔 원본을 제자리로 옮깁니다. "
                         "이 파일의 꾸밈·하이퍼링크 기록도 지웁니다."))
        b_ok = box.addButton(tr("되돌리기"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(b_ok)
        run_modal(box)
        if box.clickedButton() is b_ok:
            self._pdf_restore_original(str(path), bk)

    def _pdf_restore_original(self, path: str, backup: str) -> bool:
        """처음 원본으로 되돌리기(마스터 §4.7.5) — 저장 안 한 편집 확인 → 다른 창 놓기(§4.7.8) → 핸들 놓기 → 배경에서
        `restore_from_backup`(휴지통은 마지막·실패하면 모두 되돌림) → 쪽 구조 기록 지움·암호 옮김·색인 → `_open_saved_file`. 잠금은 사진과 하나."""
        from viewer import photo_backup
        from viewer.instance_link import same_file
        path = str(path)
        title = tr("원본으로 되돌리기")
        shown = [mv for mv in getattr(self, "_mv", []) if mv.current_file() and same_file(mv.current_file(), path)]
        if shown and self._on_instance_request("query", path).get("dirty"):
            QMessageBox.information(self, title, tr("이 파일에 저장하지 않은 편집이 있습니다 — 먼저 [저장] 하거나 되돌린 뒤 다시 해 주세요."))
            return False
        if not self._photo_orig_lock():
            return False
        link = getattr(self, "_instance_link", None)
        released = []
        try:
            if link is not None:
                holders = self._peer_bg(lambda: link.holders(path), tr("다른 PolyPinax 창 확인 중…")) or []
                if holders:
                    if any(h.get("dirty") for h in holders):
                        QMessageBox.information(self, title, tr("다른 PolyPinax 창에 이 파일의 저장하지 않은 편집이 있습니다 — 그 창에서 저장하거나 되돌린 뒤 다시 해 주세요."))
                        return False
                    if QMessageBox.question(self, title, tr("'{name}' 을(를) 다른 PolyPinax 창 {n}개에서 보고 있습니다.\n그 창에서 잠시 닫고 되돌린 뒤 다시 열까요?").format(
                            name=Path(path).name, n=len(holders))) != QMessageBox.StandardButton.Yes:
                        return False
                    released = self._peer_bg(lambda: link.release(holders, path), tr("다른 PolyPinax 창이 파일을 놓기를 기다리는 중…")) or []
            pw, remembered = None, False
            try:
                from viewer import secure_store
                pw = secure_store.recall_any(path)
                remembered = bool(pw) and bool(secure_store.recall_password(path))
            except Exception:
                pass
            if shown:
                self._close_main_view_doc()          # 원본 잠금 해제 — 메인에서
                QApplication.processEvents()
            out = {}

            def _job():
                from send2trash import send2trash
                from viewer.pathutil import rename_when_free
                out["p"] = photo_backup.restore_from_backup(path, backup, send2trash, rename=rename_when_free)
            err = self._file_op_bg(_job, tr("원본으로 되돌리는 중: {name}").format(name=Path(path).name), title=title)
            if err is not None:
                if shown:
                    self._open_saved_file(path)
                QMessageBox.warning(self, title, tr("원본으로 되돌리지 못했습니다 — 아무것도 바뀌지 않았습니다.\n\n원인: {e}").format(e=err))
                return False
            restored = out["p"]
            self._pdf_drop_page_records(restored)
            if pw:
                try:
                    from viewer import secure_store
                    secure_store.set_session(restored, pw)
                    if remembered:
                        secure_store.remember_password(restored, pw)
                except Exception:
                    pass
            for bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
                try:
                    if bt is not None and getattr(bt, "_root_dir", None):
                        bt.add_or_refresh_file(restored)   # 원본의 책갈피로 다시 읽는다
                except Exception:
                    pass
            if shown:
                self._save_keep_page = None
                self._open_saved_file(restored, 0)  # 색인 먼저(크기가 달라 다시 색인된다)
            else:
                self._index_single_file(Path(restored))
            self.status.showMessage(tr("'{name}' 을(를) 처음 원본으로 되돌렸습니다 — 바꾼 파일은 휴지통에 있습니다.").format(name=Path(restored).name), 8000)
            return True
        finally:
            self._photo_orig_busy = False
            if released:
                self._peer_bg(lambda: link.reload(released, path), tr("다른 PolyPinax 창에 다시 열게 하는 중…"))

    def _pdf_drop_page_records(self, path: str) -> None:
        """되돌린 PDF 의 쪽 구조에 묶인 앱 기록 — 꾸밈·숨김(`page_meta`)·하이퍼링크 사이드카, 저장 전 크롭·회전 — 을 지운다(처음 원본에는 없던 것)."""
        self._pages_drop_kept(path)                   # 261211-246: 보관한 저장 전 쪽 편집도 — 처음 원본에 되넣지 않는다
        for get in (getattr(self, "_ensure_page_meta_store", None), getattr(self, "_ensure_hyperlink_store", None)):
            try:
                st = get() if get is not None else None
                if st is not None and st.drop_entry(path):
                    st.save()
            except Exception:
                pass
        try:
            from viewer import page_crop, page_rotate
            page_crop.clear_pending(path)
            page_rotate.bump(path)
        except Exception:
            pass

    def _page_edit_save(self, src_str: str, bookmarks_raw):
        """260821/260822: 💾 저장 — 썸네일의 페이지 순서/삭제로 PDF 재구성 + 책갈피 remap.
        기본=원본 덮어쓰기, Shift+저장=`{이름}_edited.pdf`(충돌 시 (k)). 저장 후 로드.
        261211-214: 저장했으면 True, 취소·실패면 False(편집은 남아 있다 — 부른 쪽이 '저장됨' 으로 여기지 않게)."""
        from pathlib import Path as _P
        import os as _os
        pt = self.page_thumbs
        plan = pt.current_page_plan()          # ('own',idx) 또는 ('ext',src,page) 목록
        if not plan:
            QMessageBox.warning(self, tr("페이지 편집 저장"), tr("최소 1쪽은 남겨야 합니다."))
            return False
        src = _P(src_str)
        # 261017-15(§4.7.13, 점검): 메뉴 '다른 이름으로 저장' 깃발도 본다 — 종전엔 키보드 Shift 만 봐 원본을 덮어썼다
        shift = bool(getattr(self, "_force_save_as", False)) or bool(
            QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        recon = src.with_name(src.stem + "_recon_tmp.pdf")
        book_tmp = src.with_name(src.stem + "_book_tmp.pdf")
        # 260915-9(§4.7.9, 응답성 SOT §4.4): 쪽 재구성·저장·책갈피 다시 쓰기는 **배경 스레드 + 진행창**에서
        #   임시 파일까지만 만든다(실측 메인에서 최장 정지 1.1~3.0초). 원본에 놓기는 아래 메인에서 —
        #   다른 PolyPDF 창 확인 대화상자가 메인에서 떠야 한다. 진행창에서 취소하면 임시 파일을 지우고 편집은 남는다.
        from viewer import page_edit_build as _peb
        from viewer.twoup import MergeCancelled
        built = {}
        raw_bm = None if bookmarks_raw is None else list(bookmarks_raw)   # None = 고치지 않음·모름 — 원본 책갈피를 옮긴다(261211-224)
        plan = list(plan)
        from viewer import page_crop as _pcr
        crops = _pcr.pending(src)                  # 261010-13: 저장 전 크롭도 같은 파일에
        from viewer import page_rotate as _prt
        rots = _prt.pending(src)                   # 261011-2(§4.7.16): 저장 전 회전도 — 쪽 `/Rotate` 로
        try:
            alias = pt.split_alias()               # 261012-2(§4.7.15): 나눈 쪽의 책갈피는 첫 조각으로
        except Exception:
            alias = {}
        # 261017-1(§4.7.9, 사용자 보고): 새 쪽 i 의 옛 키(자체 쪽 = 쪽 번호, 끼운 쪽 = 합성 번호) — 저장 뒤 꾸밈·숨김·링크를 옮긴다
        meta_keys = []
        for _i in range(pt.list.count()):
            _v = pt.list.item(_i).data(Qt.ItemDataRole.UserRole)
            if isinstance(_v, int):
                meta_keys.append(int(_v))
            elif isinstance(_v, (tuple, list)) and len(_v) >= 3:
                meta_keys.append(pt.STAGED_BASE + int(_v[2]))
            else:
                meta_keys.append(None)

        from viewer import doc_meta as _dm
        meta_fields = _dm.pending(src)             # 261107-31(§4.12): 문서 정보 고침(보류)도 같은 임시 파일에
        from viewer import form_fill as _ff
        form_fields = _ff.pending(src)  # 261128-13(편집 꾸밈 SOT §4.6.14): 서식 체크박스도

        def _job(progress):
            try:
                built.update(_peb.build(src, plan, raw_bm, recon, book_tmp, progress, crops=crops, rotations=rots,
                                        alias=alias, lost_ok=shift))
            except _peb.Cancelled:
                raise MergeCancelled()
            if meta_fields:
                _dm.write_info(built["path"], meta_fields, source=src)
            if form_fields:
                _ff.write_fields(built["path"], form_fields, source=src)
        # 261014-1(§4.7.5): 저장 뒤에도 **보던 쪽**에 남는다 — 새 파일에서 그 쪽은 썸네일 순서의 자리다.
        try:
            _nav = pt.current_nav_ids()
            new_page = _nav.index(int(self.main_view.current_page()))
        except Exception:
            new_page = 0
        res = self._run_merge_job(_job, tr("쪽 편집 저장"))
        if res.get("cancelled"):
            self.status.showMessage(tr("쪽 편집 저장을 취소했습니다 — 원본·편집은 그대로입니다."), 5000)
            return False
        if not res.get("ok"):
            QMessageBox.warning(self, tr("페이지 편집 저장 실패"), res.get("err") or tr("알 수 없는 오류"))
            return False
        produced = _P(built["path"])
        saved_n = int(built.get("pages") or 0)
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
        try:
            final = self._finalize_save(src, produced, shift, carry=False)   # 261112-12: 옆 파일은 아래 새 쪽 번호로 직접
        except Exception as e:
            QApplication.restoreOverrideCursor()
            for t in (recon, book_tmp):
                try:
                    if t.exists():
                        _os.remove(str(t))
                except Exception:
                    pass
            from viewer.file_overwrite import SaveCancelled
            if isinstance(e, SaveCancelled):          # 260915-2: 사용자가 취소 — 편집은 그대로 남는다
                self.status.showMessage(str(e), 5000)
                return False
            QMessageBox.warning(self, tr("페이지 편집 저장 실패"), str(e))
            return False
        QApplication.restoreOverrideCursor()
        self._pages_drop_kept(src)                 # 261211-246: 닫으며 보관한 이 파일의 쪽 편집은 방금 들어갔다 — 다시 열 때 또 적용하지 않게
        _pcr.clear_pending(src)                    # 썼으니 덧입히기 끝(새 이름이면 원본은 그대로 남는다)
        if meta_fields:
            _dm.clear_pending(src)                 # 261107-31: 문서 정보 고침도 들어갔다
        if form_fields:
            _ff.clear_pending(src)                 # 261128-13: 서식 체크박스도 들어갔다
        if rots:                                   # 261011-2: 회전도 PDF 에 들어갔다 — 두 번 돌지 않게 비운다
            try:
                st = self._ensure_page_meta_store()
                if st is not None:
                    st.clear_rotation(str(src)); st.save()
                _prt.bump(src)
            except Exception:
                pass
        self.status.showMessage(tr('페이지 편집 저장: {saved_n}쪽 → {name}').format(saved_n=saved_n, name=_P(final).name), 6000)
        self._remap_page_keys(str(src), str(final), meta_keys)   # 261017-1: 꾸밈·숨김·링크를 새 쪽 번호로
        self._remap_page_text(str(src), str(final), plan)         # 261103-16: OCR·단어장·텍스트 창 고침도
        self._remap_closed_pane_pages(str(src), str(final), meta_keys)
        # 261011-2(§4.7.16): 쪽·회전이 바뀌었으니 사본도 다시 — 261017-1: **다시 열기 전에**(종전엔 두 번 열어 본문이 두 번 깜빡였다)
        self._mirror_to_pdf(final, reopen=False)
        try:
            # 260915-1(§4.7.5): 새 이름으로 저장됐으면 원본 아래에 넣고 그 파일로 옮긴다
            # 261211-224: 그 파일 줄이 있는 책갈피창에(아래 창에만 있으면 아래) — 다른 창도 저장한 것으로 다시 읽는다(쪽 번호가 바뀌었다)
            bt = next((b for b in self._bm_trees() if b.has_file(str(src))), self.bookmark_tree)
            for b in self._bm_trees():
                b.forget_edited(src)
                if b is not bt:
                    b.reload_mirrored([str(src), str(final)])
            bt.add_or_refresh_file(final, after=str(src))
            self._open_saved_file(final, new_page)  # 색인 먼저 걸고 연다 — 260915-10
        except Exception:
            pass
        return True

    def _remap_closed_pane_pages(self, src, final, meta_keys) -> None:
        """261017-15(마스터 §4.7.20, 점검): 2단에서 다른 창이 **같은 파일**을 보고 있었고 제자리에 저장했으면, 그 창이 다시 열 쪽을
        새 쪽 번호로 — 종전엔 저장 전 번호로 열어 쪽을 지우거나 옮긴 뒤 엉뚱한 쪽을 보였다."""
        from viewer.pathutil import norm_key
        rec = getattr(self, "_closed_panes", None) or {}
        if not rec or norm_key(str(src)) != norm_key(str(final)):
            return
        n = len(meta_keys)
        for i, (f, pg) in list(rec.items()):
            if norm_key(str(f)) != norm_key(str(src)):
                continue
            try:
                new = meta_keys.index(int(pg))
            except ValueError:                          # 그 쪽을 지웠다 — 가까운 남은 쪽
                new = min(int(pg), max(0, n - 1))
            rec[i] = (f, new)

    def _remap_page_text(self, src, final, plan) -> None:
        """261103-16(마스터 §4.7.9, 사용자 보고 '새 쪽 넣기 후 저장하면 텍스트 창·단어장에 다음 쪽 내용'): 쪽 편집 저장 뒤
        OCR 쪽·낱말·쪽별 어휘(study.db — 보류 저장소 포함)와 텍스트 창 고침·칠을 **새 쪽 번호로** 옮긴다. 다른 PDF 에서 끼운 쪽은
        그 파일 그 쪽의 것을 가져오고, 지운 쪽의 것은 버린다. `plan=None` 은 쪽이 그대로인 저장 — 새 이름이면 그대로 **복사**한다.
        배경에서(응답성 SOT §4.4 — study.db 를 통째로 다시 쓰고, 쪽 수를 알려고 새 파일을 연다)."""
        from viewer.pathutil import norm_key
        if plan is None and norm_key(str(src)) == norm_key(str(final)):
            return

        def _job():
            if plan is None:
                import fitz
                with fitz.open(str(final)) as d:
                    srcs = [(str(src), i) for i in range(d.page_count)]
            else:
                srcs = [((str(src), int(it[1])) if it[0] == "own" else (str(it[1]), int(it[2]))) if it else None
                        for it in plan]
            self._text_store().remap_pages(final, srcs)
            from viewer.study.study_store import StudyStore, file_key_for
            st = StudyStore()
            try:
                st.remap_pages(file_key_for(final), [(file_key_for(x[0]), x[1]) if x else None for x in srcs])
            finally:
                st.close()
        err = self._file_op_bg(_job, tr("OCR·단어장을 새 쪽 번호로 옮기는 중…"))
        if err is not None:
            self.status.showMessage(tr("OCR·단어장을 새 쪽 번호로 옮기지 못했습니다: {e}").format(e=err), 8000)

    def _remap_page_keys(self, src, final, meta_keys) -> None:
        """261017-1(마스터 §4.7.9, 사용자 보고 '붙여넣은 쪽 꾸밈이 저장하면 사라짐'): 쪽 편집 저장 뒤 꾸밈·사진·숨김(page_meta)과
        하이퍼링크를 새 쪽 번호로 옮기고 디스크에 쓴다. 끼운 쪽(합성 번호)도 자기 자리의 실제 쪽 번호가 된다.
        261017-15: `meta_keys=None` 은 쪽이 그대로인 저장(책갈피·꾸밈만) — 새 이름이면 새 파일 키에 **복사**만 한다."""
        try:
            st = self._ensure_page_meta_store()
            if st is not None and (st.copy_file(src, final) if meta_keys is None
                                   else st.remap_pages(src, final, meta_keys, staged_min=self.page_thumbs.STAGED_BASE)):
                st.save()
        except Exception:
            pass
        if meta_keys is None:                       # 261103-16: 새 이름이면 OCR·단어장·텍스트 창 고침도 복사
            self._remap_page_text(src, final, None)
        try:
            hl = self._ensure_hyperlink_store()
            if hl is not None and (hl.copy_file(src, final) if meta_keys is None
                                   else hl.remap_pages(src, final, meta_keys)):
                hl.save()
        except Exception:
            pass

    # ===== 261010-7(마스터 §4.7.15): 쪽 크롭 — PDF 의 CropBox =====================
    def _crop_target(self, view=None):
        """크롭할 문서(경로·지금 쪽). 썸네일 쪽 편집이 저장 전이면 None(먼저 저장하라고 알린다)."""
        mv = view or self.main_view
        path = mv.current_file() if mv is not None else None
        if not path:
            self.status.showMessage(tr("크롭할 PDF 가 열려 있지 않습니다."), 4000)
            return None
        pt = self.page_thumbs
        doc = getattr(pt, "_doc", None)
        if doc is not None and str(doc.path) == str(path) and pt.is_page_dirty():
            QMessageBox.information(self, tr("쪽 크롭"),
                                    tr("썸네일에서 바꾼 쪽 순서·삭제·끼워 둔 쪽을 먼저 저장하거나 되돌린 뒤 크롭하세요."))
            return None
        return str(path), int(mv.current_page() or 0)

    def _open_crop_dialog(self, pages=None, view=None):
        if self._mix_pdf_locked():                    # 261116-29(사진 보기 SOT §4.47): 섞은 PDF 칸은 보기만 — 흐리게 막기
            return
        mv0 = view or self.main_view
        cur0 = mv0.current_file() if mv0 is not None else None
        if cur0 and getattr(self, "_photo_mode", False) and self._is_photo_path(cur0):
            self._photo_crop_dialog(cur0)       # 사진은 보기 크롭 창(사진 보기 SOT §4.40, 261105-4) — CropBox 는 PDF 전용
            return
        from viewer import video_io
        if cur0 and video_io.is_video(cur0):     # 261211-189(동영상 보기 SOT §4.21): 동영상은 우클릭 '크롭' 과 같은 길 — PDF 로 열다 죽었다
            from viewer import video_edit
            if mv0 is not self.main_view and mv0 in self._mv:
                self._set_active_pane(self._mv.index(mv0))       # 2단이면 단추를 누른 창의 동영상(장면 자리·다시 열기)
            video_edit.ui_crop(self, str(cur0))
            return
        tgt = self._crop_target(view)
        if tgt is None:
            return
        path, cur = tgt
        from PyQt6.QtWidgets import QDialog
        from viewer.widgets.crop_dialog import CropDialog
        dlg = CropDialog(path, current_page=(pages[0] if pages else cur), selected_pages=pages,
                         styles=self._prefs.get("crop_styles"), auto=self._prefs.get("crop_auto"),
                         chosen_id=self._prefs.get("crop_style_last") or "portrait", parent=self)
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return
        plan = dlg.result_plan()
        shift = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._prefs["crop_styles"] = plan["styles"]
        self._prefs["crop_auto"] = plan["auto"]
        self._prefs["crop_style_last"] = plan["chosen_id"]
        try:
            self._save_settings_now()
        except Exception:
            pass
        self._apply_crop(path, plan, cur, shift)

    def _uncrop_pages(self, pages):
        tgt = self._crop_target()
        if tgt is None or not pages:
            return
        path, cur = tgt
        if QMessageBox.question(self, tr("크롭 해제"),
                                tr("고른 {n}쪽의 크롭을 해제해 원래 쪽 크기로 되돌릴까요?").format(n=len(pages)))                 != QMessageBox.StandardButton.Yes:
            return
        shift = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._apply_crop(path, {"reset": True, "pages": list(pages)}, cur, shift)

    def _apply_crop(self, path, plan, cur_page=0, shift=False):
        """261010-13(마스터 §4.7.15, 사용자 결정): '적용' 은 **저장 전 크롭**이다 — 파일은 그대로, 본문·썸네일만 잘린 모양.
        편집 모드 '저장' 이 쪽 편집 저장 길로 원본에 쓴다(`_page_edit_save` → `page_edit_build.build(crops=)`).
        쪽마다 여백 계산(흰 여백 감지는 쪽을 그린다)은 배경(응답성 SOT §4.4), 끝나면 편집 모드로 들어가 다시 연다."""
        from pathlib import Path as _P
        from viewer import page_crop as _pc
        from viewer.twoup import MergeCancelled
        src = _P(path)
        got = {}

        def _job(progress):
            import fitz
            if plan.get("reset"):
                got.update({int(pg): None for pg in plan["pages"]})
                return
            doc = fitz.open(str(src))
            try:
                # 261011-5(§4.7.15·§4.7.16): 저장 전 회전을 먼저 — 여백·가로/세로 판정은 회전 뒤 보이는 방향 기준
                from viewer import page_rotate as _prc
                _prc.apply_pending(doc, src)
                by = _pc.assign_styles(doc, plan["pages"], _pc.load_styles(plan["styles"]),
                                       plan["auto"], plan["chosen_id"])
                total = max(1, len(plan["pages"]))
                for k, pg in enumerate(plan["pages"]):
                    if progress(k, total, tr("크롭")) is False:
                        raise MergeCancelled()
                    got.update(_pc.compute_margins(doc, [pg], by))
            finally:
                doc.close()
        # 261012-2(§4.7.15 '쪽 나누기'): 나누기면 크롭 여백을 구한 뒤 조각 PDF 를 같은 배경 작업에서 만든다
        from viewer import page_split as _ps
        spec = _ps.norm_spec(plan.get("split"))
        split_on = (not plan.get("reset")) and spec["mode"] != _ps.NONE
        split_tmp, split_got = "", {}
        if split_on:
            pt = self.page_thumbs
            if getattr(pt, "_doc", None) is None or str(pt._doc.path) != str(src):
                self.status.showMessage(tr("쪽 나누기는 본문에 연 PDF 에서만 됩니다."), 5000)
                return
            split_tmp = pt.staged_temp_path(".pdf")
            _job0 = _job

            def _job(progress):
                _job0(progress)
                split_got.update(_ps.build_parts(src, list(plan["pages"]), dict(got), spec, split_tmp, progress=progress))
        title = tr("크롭 해제") if plan.get("reset") else (tr("쪽 나누기") if split_on else tr("쪽 크롭"))
        res = self._run_merge_job(_job, title)
        if res.get("cancelled"):
            self.status.showMessage(tr("크롭을 취소했습니다."), 4000)
            return
        if not res.get("ok"):
            QMessageBox.warning(self, title, res.get("err") or tr("알 수 없는 오류"))
            return
        if split_on:
            self._apply_split(src, split_tmp, split_got)
            return
        _crop_before = {int(k): v for k, v in _pc.pending(src).items()}
        _pc.set_pending(src, got)
        try:
            if not self.bookmark_tree.is_edit_mode():
                self.bookmark_tree.btn_edit.setChecked(True)      # 저장·취소 단추가 보이게
        except Exception:
            pass
        self._hist_note("crop", str(src), _crop_before, {int(k): v for k, v in _pc.pending(src).items()})   # 261012-10
        self._crop_reload(src, cur_page)
        self.status.showMessage((tr("크롭 해제 {n}쪽 — [저장] 을 누르면 PDF 에 들어갑니다(취소하면 되돌립니다).")
                                 if plan.get("reset") else
                                 tr("크롭 {n}쪽 — [저장] 을 누르면 PDF 에 들어갑니다(취소하면 되돌립니다)."))
                                .format(n=len(got)), 8000)

    def _apply_split(self, src, tmp_pdf: str, parts_by_page: dict):
        """261012-2(§4.7.15 '쪽 나누기'): 조각을 썸네일 스테이징 쪽으로 — 저장 전 편집(사용자 결정).
        크롭 여백은 조각에 이미 들어 있어 저장 전 크롭에는 적지 않는다. [저장] = 쪽 편집 저장, [취소] = 쪽 편집 되돌리기."""
        pt = self.page_thumbs
        try:
            if not self.bookmark_tree.is_edit_mode():
                self.bookmark_tree.btn_edit.setChecked(True)      # 저장·취소 단추가 보이게(썸네일도 편집 모드)
        except Exception:
            pass
        first = pt.stage_split(tmp_pdf, parts_by_page)
        n_parts = sum(len(v) for v in parts_by_page.values())
        try:
            self._push_nav_filter()
            if first >= 0:
                pt.select_page(first)
                self.main_view.go_to_page(first)
        except Exception:
            pass
        self.status.showMessage(tr("쪽 나누기 {n}쪽 → {m}쪽(미저장) — [저장] 을 누르면 PDF 에 들어갑니다(취소하면 되돌립니다).")
                                .format(n=len(parts_by_page), m=n_parts), 8000)

    def _reload_if_current(self, paths) -> None:
        """261128-13(편집 꾸밈 SOT §4.6.14): 본문에 연 파일이 `paths` 가운데 있으면 다시 연다(버린 서식 체크박스 — 파일 값으로)."""
        from viewer.pathutil import norm_key
        cur = self.main_view.current_file() if self.main_view else None
        if cur and norm_key(str(cur)) in {norm_key(str(p)) for p in paths}:
            self._crop_reload(cur)

    def _crop_reload(self, path, page=None):
        """저장 전 크롭이 바뀐 뒤 본문·썸네일을 다시 연다 — `PdfDocument` 가 열 때 덧입힌다."""
        try:
            mv = self.main_view
            pg = mv.current_page() if (page is None and mv is not None) else int(page or 0)
            self._load_main(HistoryItem(str(path), int(pg or 0), "", "bookmark"))
        except Exception:
            pass

    def _discard_crop(self, path) -> bool:
        """저장 전 크롭을 버리고 다시 연다. 버린 것이 있으면 True."""
        from viewer import page_crop as _pc
        if not _pc.has_pending(path):
            return False
        _pc.clear_pending(path)
        from viewer import page_rotate as _pr       # 261011-2: 되돌린 회전도 함께 맞춘다(캐시 판)
        _pr.bump(path)
        self._crop_reload(path)
        return True

    def _on_copy_pages(self, pages):
        """260821: 썸네일에서 고른 쪽을 복사(다른 PDF 로 붙여넣기용).
        261016-2(마스터 §4.7.20): `[(파일, 쪽)…]`(끼운 쪽은 그 원본) 또는 지금 문서의 쪽 번호 목록.
        시스템 클립보드에 쪽 표식(`PAGES_CLIP_MIME`)을 남긴다 — '마지막에 복사한 것' 을 클립보드 하나로 가린다."""
        import uuid
        from PyQt6.QtCore import QByteArray, QMimeData
        from viewer.widgets.thumbs_list import PAGES_CLIP_MIME
        pt = self.page_thumbs
        doc = getattr(pt, "_doc", None)
        if not doc or not pages:
            return
        src = str(doc.path)
        items = [(str(x[0]), int(x[1])) if isinstance(x, (tuple, list)) else (src, int(x)) for x in pages]
        token = uuid.uuid4().hex
        self._thumb_clip = {"items": items, "pages": [pg for _f, pg in items], "token": token}
        # 261112-19(스크린샷 SOT §8.4, 사용자 결정): 표식과 함께 첫 쪽 그림도 — 다른 프로그램에서는 그림으로 붙는다
        img = self._clip_page_image(*items[0])
        if img is not None:
            from viewer import clipboard_util
            clipboard_util.set_image(img, None, extra={PAGES_CLIP_MIME: token.encode("ascii")})
        else:
            from viewer import clipboard_util    # 261113-6(스크린샷 SOT §8.4): 표식만 — 즉시 데이터
            clipboard_util.set_data({PAGES_CLIP_MIME: token.encode("ascii")})
        self.status.showMessage(
            tr('썸네일 {n}쪽 복사됨 — 다른 PDF 썸네일에서 붙여넣기(Ctrl+V)').format(n=len(items)), 5000)

    CLIP_PAGE_DPI = 150          # 쪽 복사 때 다른 프로그램용 첫 쪽 그림(스크린샷 SOT §8.4)
    CLIP_PAGE_MAX_PX = 3000      # 긴 변 상한 — 큰 쪽(도면)이 수백 MB 가 되지 않게

    def _clip_page_image(self, path, page):
        """쪽 하나를 그림(QImage)으로 — 열린 문서면 그것을, 아니면 잠깐 연다. 못 그리면 None(표식만 올린다)."""
        try:
            import fitz
            from PyQt6.QtGui import QImage
            from viewer.pathutil import norm_key
            doc, own = None, False
            for holder in (getattr(self.page_thumbs, "_doc", None), getattr(self.main_view, "_doc", None)):
                d = getattr(holder, "doc", None)
                if d is not None and norm_key(str(getattr(holder, "path", ""))) == norm_key(str(path)):
                    doc = d
                    break
            if doc is None:
                doc, own = fitz.open(str(path)), True
            try:
                pg = doc.load_page(int(page))
                r = pg.rect
                z = min(self.CLIP_PAGE_DPI / 72.0, self.CLIP_PAGE_MAX_PX / max(1.0, r.width, r.height))
                pix = pg.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
                return QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            finally:
                if own:
                    doc.close()
        except Exception:
            return None

    def _clipboard_kind(self):
        """261016-2(마스터 §4.7.20): 마지막에 복사한 것 — 'pages'(우리 쪽 복사)·'deco'(꾸밈 개체)·'image'·'text'·None."""
        from viewer.widgets.thumbs_list import PAGES_CLIP_MIME
        try:
            md = QApplication.clipboard().mimeData()
        except Exception:
            return None
        if md is None:
            return None
        clip = self._thumb_clip
        try:
            if clip and md.hasFormat(PAGES_CLIP_MIME) and \
                    bytes(md.data(PAGES_CLIP_MIME)).decode("ascii", "ignore") == clip.get("token"):
                return "pages"
            if md.hasFormat(self.main_view.DECO_MIME):
                return "deco"
        except Exception:
            pass
        if md.hasImage():
            return "image"
        if md.hasText() and md.text().strip():
            return "text"
        return None

    def _stage_page_items(self, after_row: int, items) -> int:
        """`[(파일, 쪽)…]` 을 기준 행 뒤에 끼운 쪽으로(미저장) — 같은 원본이 이어지면 한 번에. 원래 썸네일(기준 행)을 고른다(261017-1). 붙인 쪽 수."""
        pt = self.page_thumbs
        row, n = int(after_row), 0
        groups = []
        for src, pg in items:
            if groups and groups[-1][0] == src:
                groups[-1][1].append(int(pg))
            else:
                groups.append([src, [int(pg)]])
        for src, pages in groups:
            k = pt.insert_external_pages(row, src, pages)
            row += k
            n += k
        self._push_nav_filter()
        if n:
            self._select_pasted(int(after_row))     # 261017-1(사용자 지시): **원래 썸네일**만 고르고 본문도 그 쪽
        return n

    def _select_pasted(self, row: int) -> None:
        """261016-3 → 261017-1(마스터 §4.7.7, 사용자 지시): 붙여넣은 뒤 썸네일은 **원래 썸네일(붙인 자리의 기준 행) 하나만** 고르고
        본문도 그 쪽을 보인다(1단·2단 같음). 종전 `select_page` 는 고른 것이 여럿이면 선택을 지우지 않아(260618-9) 원래·붙인 썸네일이 함께 골라졌다."""
        pt = self.page_thumbs
        if not (0 <= row < pt.list.count()):
            return
        v = pt.list.item(row).data(Qt.ItemDataRole.UserRole)
        pt.select_only_row(row)
        if isinstance(v, (tuple, list)) and len(v) >= 3:
            self.main_view.go_to_page(pt.STAGED_BASE + int(v[2]))
        elif isinstance(v, int):
            self.main_view.go_to_page(int(v))

    def _on_paste_pages(self, after_row: int):
        """260822: 복사한 페이지를 현재 PDF 썸네일의 기준 행 '뒤'에 **스테이징 삽입**(미저장).
        자동 저장하지 않고 상태만 기억 → 💾 '저장'을 눌러야 실제 파일로 반영(편집모드만).
        261016-2: 끌어 놓기와 같은 `_stage_page_items` — 261017-1 부터 원래 썸네일을 고르고 본문도 그 쪽."""
        clip = self._thumb_clip
        pt = self.page_thumbs
        doc = getattr(pt, "_doc", None)
        if not clip or not doc:
            return
        if not getattr(pt, "_edit_mode", False):      # 편집모드에서만 붙여넣기 허용
            self.status.showMessage(tr("붙여넣기는 편집모드(✏)에서만 됩니다."), 4000)
            return
        items = list(clip.get("items") or [(clip.get("src"), pg) for pg in clip.get("pages") or []])
        if not items:
            return
        n = self._stage_page_items(after_row, items)
        self.status.showMessage(
            tr('붙여넣기 {n}쪽 삽입(미저장) — 💾 ‘저장’을 눌러 반영하세요.').format(n=n), 6000)

    def _save_current_file(self):
        """261016-2(마스터 §4.7.7·§4.7.20): 썸네일·본문 우클릭 '저장' — 💾 와 같은 함수를 본문 파일에."""
        cur = self.main_view.current_file() if self.main_view else None
        if cur:
            self.bookmark_tree._op_save(str(cur))

    def _shot_image_paths(self) -> list:
        """261016-1(마스터 §4.7.11): 스크린샷 스트립의 컷 중 **그림 파일**만, 스트립 차례대로 — '스크린샷 붙여넣기'.
        261016-2(사용자 결정): **고른 컷, 고른 것이 없으면 전부**."""
        try:
            from viewer.image_page import is_image_path
            L = self.shot_strip.list
            rows = sorted(L.row(it) for it in L.selectedItems())
            paths = ([L.item(r).data(self.shot_strip.DATA_PATH) for r in rows] if rows
                     else self.shot_strip.all_paths())
            return [str(p) for p in paths
                    if p and is_image_path(str(p)) and Path(str(p)).exists()]
        except Exception:
            return []

    # ── 261112-16(스크린샷 SOT §4.1): 컷 사진으로 저장·한 컷 클립보드·다듬기 ──────────────
    def _shot_targets(self) -> list:
        """고른 컷(그림 파일) → 없으면 본문에 띄운 컷 → 없으면 맨 앞 컷."""
        from viewer.image_page import is_image_path
        L = self.shot_strip.list
        if L.selectedItems():
            return self._shot_image_paths()
        allp = [str(p) for p in self.shot_strip.all_paths() if p and is_image_path(str(p)) and Path(str(p)).exists()]
        cur = self.main_view.current_file() if self.main_view else None
        if cur and any(os.path.normcase(str(cur)) == os.path.normcase(p) for p in allp):
            return [str(cur)]
        return allp[:1]

    def _shot_menu_extras(self, menu, paths) -> None:
        from viewer.image_page import is_image_path
        imgs = [str(p) for p in paths if p and is_image_path(str(p)) and Path(str(p)).exists()]
        n = len(imgs)
        a = menu.addAction(tr("사진으로 저장") + (" " + tr("({n}장)").format(n=n) if n > 1 else ""))
        a.setEnabled(bool(imgs))
        a.triggered.connect(lambda _=False, ps=imgs: QTimer.singleShot(0, lambda: self._shot_save_photo(ps)))
        a = menu.addAction(tr("클립보드로 복사"))
        a.setEnabled(n == 1)
        a.triggered.connect(lambda _=False, ps=imgs: self._shot_copy_one(ps[0]) if ps else None)
        a = menu.addAction(tr("다듬기"))
        a.setEnabled(bool(imgs))
        a.triggered.connect(lambda _=False, ps=imgs: QTimer.singleShot(0, lambda: self._shot_tune(ps)))

    def _shot_start_dir(self) -> str:
        d = str(self._prefs.get("shot_save_dir") or "")
        if d and os.path.isdir(d):
            return d
        from PyQt6.QtCore import QStandardPaths
        return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation) or self._dialog_start_dir()

    def _shot_save_photo(self, paths) -> list:
        """다듬지 않은 그대로 — 한 장이면 다른 이름으로 저장 창(PNG 기본), 여럿이면 폴더.
        261201-18(응답성 SOT §4.8): 복사·형식 바꿔 인코딩·쓰기는 배경(`_file_op_bg` → `shot_save_photo_files`) — 종전 메인에서
        한 장 PNG 0.7~1.1초·WebP 1.8~2.8초 섰다."""
        from viewer.pathutil import unique_path
        if not paths:
            return []
        if len(paths) == 1:
            p = Path(paths[0])
            dst, _ = QFileDialog.getSaveFileName(self, tr("사진으로 저장"), os.path.join(self._shot_start_dir(), p.stem + ".png"),
                                                 "PNG (*.png);;JPEG (*.jpg);;WebP (*.webp)")
            if not dst:
                return []
            pairs = [(str(p), dst)]
        else:
            d = QFileDialog.getExistingDirectory(self, tr("사진으로 저장"), self._shot_start_dir())
            if not d:
                return []
            pairs = [(s, str(unique_path(Path(d) / (Path(s).stem + ".png")))) for s in paths]
        res = {}
        msg = tr("사진으로 저장")
        self._file_op_bg(lambda: res.update(r=shot_save_photo_files(pairs)), msg, msg)
        out, bad = res.get("r") or ([], [(s, "?") for s, _d in pairs])
        if bad:
            self.status.showMessage(tr("저장하지 못했습니다: {err}").format(err=bad[-1][1]), 6000)
        if out:
            self._prefs["shot_save_dir"] = str(Path(out[-1]).parent)
            self.status.showMessage(tr("사진 {n}장을 저장했습니다: {path}").format(n=len(out), path=Path(out[-1]).parent), 6000)
        return out

    def _shot_copy_one(self, path) -> None:
        from PyQt6.QtGui import QImage
        img = QImage(str(path))
        if img.isNull():
            self.status.showMessage(tr("그림을 열 수 없습니다."), 4000)
            return
        png = None
        if img.hasAlphaChannel() and str(path).lower().endswith(".png"):
            try:
                png = Path(path).read_bytes()
            except Exception:
                png = None

        def done(ok):
            if ok:
                self.status.showMessage(tr("클립보드에 복사했습니다."), 3000)
        self._copy_image_to_clipboard(img, done, png=png)

    def _shot_tune(self, paths) -> None:
        from viewer.widgets.image_tune_dialog import ImageTuneDialog
        if not paths:
            self.status.showMessage(tr("다듬을 캡처가 없습니다."), 4000)
            return
        dlg = ImageTuneDialog(self, paths, kind="shot", start_dir=self._shot_start_dir(),
                              copy_fn=lambda img, png, done: self._copy_image_to_clipboard(img, done, png=png),
                              prefs=self._prefs.setdefault("image_tune", {}),
                              apply_fn=self._shot_tune_apply, added_fn=self._shot_tune_added)
        self._image_tune_dlg = dlg
        try:
            run_modal(dlg)
        finally:
            self._image_tune_dlg = None
        if dlg.saved:
            self._prefs["shot_save_dir"] = str(Path(dlg.saved[-1][1]).parent)

    def _shot_tune_apply(self, pairs):
        """261207-23(스크린샷 SOT §4.1): 다듬기 [적용] — 캡처창 컷을 새 PNG 로 갈아 끼우고(원본 PDF 메타는 뗌) 되돌리는 함수를 돌려준다.
        본문에 띄운 컷이면 본문도 새 그림으로."""
        strip = self.shot_strip
        done = []
        for old, new in pairs:
            prev = strip.swap_path(old, new)
            if prev is not None:
                done.append((old, new, prev))
        self._shot_tune_follow([(o, n) for o, n, _p in done])

        def undo():
            for old, new, prev in reversed(done):
                strip.swap_path(new, old, meta=prev)
            self._shot_tune_follow([(n, o) for o, n, _p in done])
        return undo if done else None

    def _shot_tune_follow(self, moves):
        """컷 그림이 바뀐 뒤 — 띄운 컷이면 본문을 새로, 아래 컷 목록도(스트립 모델 신호가 없는 바꿈)."""
        cur = getattr(self, "_current_shot_path", None)
        for old, new in moves:
            if cur and os.path.normcase(str(cur)) == os.path.normcase(str(old)):
                self._on_screenshot_activated(new, 0)
                break
        try:
            self._shot_list_follow_strip()
        except Exception:
            pass

    def _shot_tune_added(self, src, new):
        """261207-23: 다듬기 [클립보드로 복사] — 원래 컷 바로 오른쪽에 다듬은 그림을 새 컷으로(원래 컷 그대로)."""
        strip = self.shot_strip
        i = strip.index_of_path(src)
        base = strip.list.item(i).data(strip.DATA_LABEL) if i >= 0 else Path(src).stem
        strip.insert_after(src, new, label=(base or Path(src).stem) + " " + tr("다듬기"))

    def _on_drag_hover_open(self, path: str, page: int) -> None:
        """261012-12(§4.7.18): 끌고 있는 채 책갈피창의 파일·책갈피에 머묾 — 그 파일의 그 쪽을 본문·썸네일에.
        끌기 중에는 확인 창을 띄울 수 없다 — 저장 안 한 편집이 있으면 다른 파일을 열지 않고 알린다."""
        try:
            if not path or not str(path).lower().endswith(".pdf") or not Path(path).exists():
                return
            mv = self.main_view
            cur = mv.current_file() if mv else None

            def _thumbs(pg=int(page)):
                pt = self.page_thumbs
                pt.select_page(pg)
                row = pt.row_of_page(pg)
                if row >= 0:
                    pt.list.scrollToItem(pt.list.item(row))
            if not (cur and os.path.normcase(str(cur)) == os.path.normcase(str(path))):
                dirty = bool(getattr(self, "_edit_dirty", False) or self._page_edits_dirty())
                if self._in_edit() and dirty:
                    self.status.showMessage(tr("저장하지 않은 편집이 있어 다른 파일을 열지 않았습니다 — 먼저 저장하세요."), 5000)
                    return
                self._load_main(HistoryItem(str(path), int(page), "", "bookmark"), then=_thumbs)   # 261108-22: 연 뒤에
                return
            mv.go_to_page(int(page))
            _thumbs()
        except Exception:                                     # 슬롯 — 끌기 중 예외로 앱이 끝나지 않게
            import traceback
            traceback.print_exc()

    def _on_pages_dropped(self, after_row: int, items) -> None:
        """261012-12(§4.7.18): 다른 파일의 썸네일(여럿)을 끌어 놓음 — 그 썸네일 아래에 끼운 쪽으로 복사(Ctrl+V 와 같다, 미저장)."""
        try:
            pt = self.page_thumbs
            if getattr(pt, "_doc", None) is None or not items:
                return
            if not getattr(pt, "_edit_mode", False):
                self.status.showMessage(tr("붙여넣기는 편집모드(✏)에서만 됩니다."), 4000)
                return
            n = self._stage_page_items(after_row, items)
            self.status.showMessage(tr("끌어 놓기 {n}쪽 복사(미저장) — 💾 ‘저장’을 눌러 반영하세요.").format(n=n), 6000)
        except Exception:
            import traceback
            traceback.print_exc()

    def _on_add_image_pages(self, after_row: int, paths):
        """260930-1(마스터 §4.7.11): 사진을 **새 쪽**으로 기준 행 뒤에 스테이징 삽입(미저장).

        클립보드·스크린샷 스트립·바깥 파일 셋이 모두 여기로 온다 — 들어올 때 이미
        '그림 파일 목록' 하나로 맞춰져 있다. 사진을 **1쪽짜리 PDF** 로 바꿔 넣으므로
        그 뒤(썸네일 렌더·미저장 표시·저장 재구성·취소)는 §4.7.7 이 그대로 처리한다.
        """
        # ★ 260930-4(사용자 보고 '실행 후 프로그램 종료됨'): 이 함수는 **슬롯**이다.
        #   PyQt6 은 슬롯에서 빠져나온 예외를 만나면 프로세스를 끝낸다 — 무엇이 터지든
        #   사용자는 '프로그램이 꺼졌다' 만 본다. 그래서 여기서 모두 받아 알린다.
        try:
            self._add_image_pages_impl(int(after_row), paths)
        except Exception as e:                                # noqa: BLE001
            import traceback
            traceback.print_exc()
            self.status.showMessage(tr("사진을 쪽으로 넣지 못했습니다: %s") % e, 8000)

    def _add_image_pages_impl(self, after_row: int, paths):
        pt = self.page_thumbs
        doc = getattr(pt, "_doc", None)
        paths = [str(x) for x in (paths or [])]
        if not doc or not paths:
            return
        if not getattr(pt, "_edit_mode", False):
            self.status.showMessage(tr("쪽 추가는 편집모드(✏)에서만 됩니다."), 4000)
            return
        from viewer.image_page import images_to_pdf, page_size_of
        size = page_size_of(str(doc.path))        # 문서 첫 쪽 크기(§4.7.11, 사용자 결정)
        tmp_pdf = pt.staged_temp_path(".pdf")
        # 260930-1(응답성 SOT §4): 변환은 **배경**에서. 실측 스크린샷 5장 0.10초 /
        #   3000x2000 사진 20장 0.92초 — 흔한 경우는 눈에 띄지 않지만 많이 끌어다 놓으면
        #   1초에 닿는다. `_run_merge_job` 은 300ms 를 넘을 때만 진행창을 띄우므로
        #   짧은 경우에는 창이 뜨지 않는다. 새 워커를 만들지 않고 이미 있는 것을 쓴다
        #   (이미지→PDF 변환도 같은 러너를 쓴다).
        out = {}

        def _job(prog):
            out["n"] = images_to_pdf(paths, tmp_pdf, page_size=size, progress=prog)

        res = self._run_merge_job(_job, tr("사진을 쪽으로"))
        if res.get("cancelled"):
            self.status.showMessage(tr("취소했습니다."), 4000)
            return
        if res.get("err"):
            self.status.showMessage(tr('사진을 쪽으로 만들지 못했습니다: {err}').format(err=res['err']), 6000)
            return
        n = int(out.get("n") or 0)
        if not n:
            self.status.showMessage(tr("읽을 수 있는 사진이 없습니다."), 4000)
            return
        pt.insert_external_pages(after_row, tmp_pdf, range(n))
        # 260930-2(사용자 보고 '삽입한 뒤 본화면이 안 보임', §4.7.12): 넣자마자 **첫 쪽을
        #   본문에 보여 준다** — 넣은 것이 맞는지 바로 확인할 수 있어야 한다.
        try:
            self._push_nav_filter()               # 넘김 목록에 새 쪽을 먼저 넣고
            # 261017-1(사용자 지시): **원래 썸네일**만 고르고 본문도 그 쪽
            self._select_pasted(int(after_row))
        except Exception:
            pass
        self.status.showMessage(
            tr('사진 {n}쪽 추가(미저장) — 💾 ‘저장’을 눌러 반영하세요.').format(n=n), 6000)

    def _on_add_blank_page(self, after_row: int):
        """261021-3(마스터 §4.7.11 '새 페이지 넣기', 사용자 지시): 기준 썸네일 쪽 크기의 **흰 쪽**을 그 아래에 끼운다(미저장).
        사진 새 쪽과 같은 길(1쪽 임시 PDF → `insert_external_pages`)이라 꾸밈·저장(`_finalize_save`)이 그대로 돈다.
        넣은 뒤에는 **새 흰 쪽**을 고르고 본문에 보인다(§4.7.7 예외, 사용자 결정) — 바로 사진·꾸밈을 넣으려고 만드는 쪽이다."""
        try:                                                  # 슬롯 — 예외로 앱이 끝나지 않게(260930-4)
            pt = self.page_thumbs
            doc = getattr(pt, "_doc", None)
            if not doc:
                return
            if not getattr(pt, "_edit_mode", False):
                self.status.showMessage(tr("쪽 추가는 편집모드(✏)에서만 됩니다."), 4000)
                return
            from viewer.image_page import blank_page_pdf, page_size_of
            size = pt.page_size_at_row(int(after_row)) or page_size_of(str(doc.path))
            tmp_pdf = pt.staged_temp_path(".pdf")
            if not size or not blank_page_pdf(tmp_pdf, size[0], size[1]):
                self.status.showMessage(tr("새 페이지를 만들지 못했습니다."), 5000)
                return
            pt.insert_external_pages(int(after_row), tmp_pdf, [0])
            self._push_nav_filter()
            self._select_pasted(max(0, int(after_row) + 1))   # 새 흰 쪽(기준 행 바로 아래)
            self.status.showMessage(tr("새 페이지 1쪽 추가(미저장) — 💾 ‘저장’을 눌러 반영하세요."), 6000)
        except Exception as e:                                # noqa: BLE001
            import traceback
            traceback.print_exc()
            self.status.showMessage(tr("새 페이지를 만들지 못했습니다: %s") % e, 8000)

    def _on_merge_files(self, preselected: list = None):
        """260606-15: PDF 병합 — 좌(전체)/우(대상) 다이얼로그. 스크린샷·드롭·정렬·자동생성."""
        all_files = []
        try:
            all_files = self.bookmark_tree.all_file_paths()
        except Exception:
            pass
        shots = []
        try:
            shots = [p for p in self.shot_strip.all_paths()
                     if p and str(p).lower().endswith((".png", ".jpg", ".jpeg"))]
        except Exception:
            pass
        if not preselected:
            # 260915-2(§4.8.1, 사용자 지시): 도구 모음·메뉴의 'PDF병합' 도 책갈피창에서 **여러 파일을
            #   골라 둔 상태**면 그 파일들을 오른쪽(병합 대상)에 넣는다. 종전에는 우클릭 메뉴만 넣었다.
            try:
                sel = self.bookmark_tree.selected_file_paths()
                preselected = sel if len(sel) >= 2 else None
            except Exception:
                preselected = None
        pre = [p for p in (preselected or []) if p and str(p).lower().endswith(".pdf")]
        from viewer.widgets.merge_dialog import MergeFilesDialog
        dlg = MergeFilesDialog(all_files, pre, shots, self,
                               preset_api=self._merge_preset_api())
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return
        items = dlg.result_items()
        if not items:
            return
        auto = dlg.auto_build()
        from PyQt6.QtWidgets import QFileDialog
        base = next((Path(it["path"]) for it in items if it.get("type") == "pdf"), None)
        default = str((base.with_name(base.stem + "_merged.pdf")) if base
                      else (Path(self._folder) / "merged.pdf" if self._folder else "merged.pdf"))
        # 260611-35: 덮어쓰기 확인은 직접 처리(기존 파일은 (1),(2)로 보존 / 원본과 같으면 재확인)
        out, _ = QFileDialog.getSaveFileName(
            self, tr("병합 PDF 저장"), default, "PDF (*.pdf)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        # 저장 이름이 '병합 대상 원본'과 같으면 덮어쓸지 한 번 더 확인, 그 외 기존 파일은 보존((1),(2))
        try:
            src_paths = {str(Path(it["path"]).resolve()) for it in items
                         if it.get("type") == "pdf" and it.get("path")}
        except Exception:
            src_paths = set()
        out_res = str(Path(out).resolve())
        if out_res in src_paths:
            if QMessageBox.question(
                self, tr("원본 덮어쓰기 확인"),
                tr("저장하려는 이름이 병합 대상 원본 파일과 같습니다:\n\n{name}\n\n이 원본 파일을 덮어쓸까요?\n('아니오'를 누르면 (1)을 붙여 새 파일로 저장합니다.)").format(name=Path(out).name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                out = self._unique_save_path(out)
        elif Path(out).exists():
            out = self._unique_save_path(out)          # 기존 파일 보존
        # 260611-33: 병합을 백그라운드 스레드로 실행 → 큰 작업도 '응답 없음' 없이 진행·취소
        if dlg.twoup_enabled():
            from viewer.twoup import build_twoup
            settings = dlg.twoup_settings()
            job = (lambda progress, _s=settings:
                   build_twoup(items, _s, out,
                               gen_bookmarks_fn=self._gen_source_bookmarks,
                               progress=progress))
            title = tr("PDF 병합(2단 배치)")
        else:
            compact = bool(getattr(dlg, "compact", lambda: False)())
            job = lambda progress: self._do_normal_merge(items, out, auto, progress, compact=compact)
            title = tr("PDF 병합")
        res = self._run_merge_job(job, title, lower=True,
                                  reads=[it["path"] for it in items if it.get("type") == "pdf" and it.get("path")])
        if res.get("cancelled"):
            try:
                if Path(out).exists():
                    Path(out).unlink()
            except Exception:
                pass
            self.status.showMessage(tr("병합을 취소했습니다."), 4000)
            return
        if res.get("err"):
            QMessageBox.warning(self, tr("병합 실패"), res["err"])
            return
        self.status.showMessage(tr('병합 완료 → {name}').format(name=Path(out).name), 6000)
        # 260611-34: 진행창이 사라진 다음 틱에 후처리(렌더·인덱싱·단어장) 실행 → 잔상/멈춤 방지
        from PyQt6.QtCore import QTimer

        def _post_merge():
            # 260915-2(§4.8.3, 사용자 지시): 책갈피창 폴더(하위 폴더 포함)에 저장됐으면 폴더를 다시
            #   읽고 새 파일을 골라 본문에 연다 — 완료창은 띄우지 않는다. 그 밖의 폴더면 종전대로.
            def _after_shown():
                # 261117-52: 색인은 `_reveal_created_file` → `_open_saved_file` 이 열기 **전에** 건다
                # 260606-24: 책갈피는 병합 시 원본별로 이미 임베드 → auto면 '단어장'만 생성
                if auto:
                    self._action_build_study()      # 백그라운드(확인창) — 새 파일이 열린 뒤
            if self._reveal_created_file(out, then=_after_shown):
                self.status.showMessage(tr('병합 완료 → {name} (책갈피창에서 선택)').format(name=Path(out).name), 6000)
                return
            try:
                self.bookmark_tree.add_or_refresh_file(out)
            except Exception:
                pass
            self._index_single_file(out)        # 백그라운드
            if auto:
                self._action_build_study()      # 백그라운드(확인창)
            # 260825-5: 생성 종료 후 '파일 열기(별도 새 창·기본)/폴더 열기' 선택
            self._after_pdf_created(out)
        QTimer.singleShot(0, _post_merge)

    def action_nup_create(self):
        """261021-3(마스터 §11.10.2, 사용자 지시): 도구 '다단 생성' — 본문에 열린 PDF **하나**를 다단(1-up 포함)으로 새 파일에.
        설정 창은 병합과 같은 `TwoUpSettingsDialog`(`single=True` — 여러 파일 항목 숨김), 엔진도 같은 `build_twoup`."""
        cur = self.main_view.current_file() if self.main_view else None
        if not cur or not str(cur).lower().endswith(".pdf") or not Path(str(cur)).exists():
            QMessageBox.information(self, tr("다단 생성"), tr("먼저 PDF를 표시하세요."))
            return
        src = Path(str(cur))
        if self._page_edits_dirty() or bool(getattr(self, "_edit_dirty", False)):
            QMessageBox.information(self, tr("다단 생성"),
                                    tr("저장하지 않은 편집이 있습니다.\n💾 '저장' 한 뒤에 다시 해 주세요."))
            return
        from PyQt6.QtWidgets import QDialog, QFileDialog
        from viewer.widgets.twoup_dialog import TwoUpSettingsDialog
        from viewer.twoup import build_twoup, single_file_settings
        dlg = TwoUpSettingsDialog({"make_cover": False, "make_toc": False}, self,
                                  preset_api=self._merge_preset_api(), sample=str(src), single=True)
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return
        settings = single_file_settings(dlg.get_settings())
        out, _ = QFileDialog.getSaveFileName(
            self, tr("다단 PDF 저장"), str(src.with_name(src.stem + "_nup.pdf")), "PDF (*.pdf)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        if Path(out).exists():                     # 원본 이름 포함 — 덮어쓰지 않고 (1),(2)로 보존
            out = self._unique_save_path(out)
        items = [{"type": "pdf", "path": str(src), "name": src.stem}]
        res = self._run_merge_job(lambda progress: build_twoup(items, settings, out,
                                                               gen_bookmarks_fn=self._gen_source_bookmarks,
                                                               progress=progress), tr("다단 생성"), lower=True, reads=[str(src)])
        if res.get("cancelled"):
            try:
                if Path(out).exists():
                    Path(out).unlink()
            except Exception:
                pass
            self.status.showMessage(tr("다단 생성을 취소했습니다."), 4000)
            return
        if res.get("err"):
            QMessageBox.warning(self, tr("다단 생성 실패"), res["err"])
            return
        self.status.showMessage(tr('다단 생성 완료 → {name}').format(name=Path(out).name), 6000)

        def _post():
            # 병합과 같은 길(§4.8.3) — 책갈피창 폴더 안이면 다시 읽고 골라 연다, 아니면 원본 아래에 넣고 연다
            if self._reveal_created_file(out):          # 색인은 그 안의 `_open_saved_file` 이 먼저(261117-52)
                return
            try:
                self.bookmark_tree.add_or_refresh_file(out, after=str(src))
            except Exception:
                pass
            self._open_saved_file(out, 0)          # 색인 먼저 걸고 연다 — 260915-10
        QTimer.singleShot(0, _post)

    def _reveal_created_file(self, path, then=None) -> bool:
        """260915-2(§4.8.3): 새로 만든 PDF 가 **책갈피창 폴더 안**(하위 폴더 포함)이면 폴더를 다시 읽고
        그 파일을 골라 본문에 연다. 해당하면 True(끝나면 `then()`), 아니면 False(아무것도 안 함).

        책갈피창에 저장하지 않은 편집이 있으면 다시 읽지 않고(편집이 사라진다) 노드만 넣는다.
        폴더 목록은 비동기로 채워질 수 있어(`filesListed`) 채워진 뒤에 고른다.
        261117-52: 여는 것은 `_open_saved_file` 하나(색인을 먼저 건다) — 부르는 쪽은 `then` 에서 색인하지 않는다.

        260915-6(§4.8.3, 사용자 지시): 책갈피창이 **파일 모드**면 저장 위치와 상관없이 **파일 모드 그대로**
        목록에 더하고(파일명 순) 그 파일을 골라 연다 — 종전에는 폴더 안이면 폴더를 다시 읽어 폴더 모드로 바뀌었고,
        밖이면 완료창이 떴다."""
        bt = self.bookmark_tree
        if bt._is_file_mode() and bt.tree.topLevelItemCount() and Path(path).exists():
            try:
                if getattr(bt, "_dirty", False):
                    bt.add_or_refresh_file(str(path))       # 미저장 편집 보존 — 다시 싣지 않고 노드만
                else:
                    bt.add_pdf_files([str(path)])
                bt.tree.blockSignals(True)
                try:
                    bt._select_top_file(str(path))
                finally:
                    bt.tree.blockSignals(False)
                bt._pending_nav = None
                self._refresh_search_scope()
                self._open_saved_file(str(path), 0)     # 261117-52: 저장 뒤 여는 길 하나(색인 먼저)
            except Exception:
                pass
            if then is not None:
                then()
            return True
        root = getattr(bt, "_root_dir", None)
        try:
            p = Path(path).resolve()
            if not root or not p.exists():
                return False
            p.relative_to(Path(root).resolve())
        except Exception:
            return False

        def _find():
            from viewer.pathutil import norm_key
            k = norm_key(str(p))
            for n in bt._iter_file_nodes():
                d = n.data(0, bt.DATA_FILE)
                if d and norm_key(str(d)) == k:
                    return n
            return None

        done = {"v": False}

        def _select():
            if done["v"]:
                return
            done["v"] = True
            try:
                bt.filesListed.disconnect(_select)
            except Exception:
                pass
            node = _find()
            try:
                if node is None:
                    bt.add_or_refresh_file(str(path))
                else:
                    bt.tree.setCurrentItem(node)
                    bt.tree.scrollToItem(node)          # 접힌 폴더는 펼쳐서 보인다
                bt._pending_nav = None
                self._open_saved_file(str(path), 0)     # 261117-52: 저장 뒤 여는 길 하나(색인 먼저)
            except Exception:
                pass
            if then is not None:
                then()

        if getattr(bt, "_dirty", False):
            _select()
            return True
        bt.filesListed.connect(_select)
        bt.load_folder(Path(root))
        if bt._mode == "json" or _find() is not None:
            _select()                                   # 목록이 이미 다 찼다(동기 경로)
        return True

    def _lowered_reader(self, path):
        """261207-25(응답성 SOT §4.3 '내린 일이 읽는 파일', 점검 261207-24 U4): 내려 둔 일 가운데 `path` 를 읽는 일의 제목(없으면 None).
        제자리 덮어쓰기는 읽는 중인 파일을 반쯤 옛것·반쯤 새것으로 읽혀 결과가 조용히 깨진다(실측) — 저장 한 길이 이것으로 거절한다."""
        rd = getattr(self, "_merge_reading", None)
        if not rd or not path:
            return None
        def _k(p):
            return os.path.normcase(os.path.abspath(str(p)))
        key = _k(path)
        for title, reads in list(rd.values()):
            try:
                got = reads() if callable(reads) else reads
                if any(_k(p) == key for p in (got or []) if p):
                    return title
            except Exception:
                continue
        return None

    def _run_merge_job(self, job, title, cancellable=True, counts=True, lower=False, reads=None):
        """260611-33: job(progress)을 _MergeThread 로 실행. 모달 진행창으로 응답성 유지.
        반환: {ok, err, cancelled}. `cancellable=False` 면 취소 버튼을 두지 않는다(도중에 멈추면
        안 되는 일 — 원본 제자리 쓰기, 260915-8). `counts=False` 면 글에 `(했음/전체)` 를 붙이지 않는다 —
        전체가 내부 척도(파일마다 1000칸)라 글이 스스로 쪽 수를 말하는 일(변환, 형식 변환 SOT §5, 261026-2).
        261026-2(응답성 SOT §4.3 '겹치지 않는다'): 앞 작업이 도는 동안 취소할 수 있는 새 작업은 거절(`busy`), [취소] 뒤에도
        진행창은 '취소하는 중…' 으로 작업이 끝날 때까지 남는다 — Qt 진행창은 [취소] 에 곧바로 숨어 그 틈에 변환이 네 겹 쌓였다.
        261207-22(응답성 SOT §4.3 '새 파일을 만드는 일은 진행 창을 아래로'): `lower=True`(새 파일을 만드는 일)면 [아래로] —
        진행창을 숨기고 작업 창·상태 표시줄 진행 막대로 내린다. 원본을 고치는 일은 주지 않는다 — 예외는 폴더 일괄 OCR 하나
        (261210-3, §4.3 '원본을 고치지만 내리는 일': 읽는 파일은 끝나지 않은 파일만, 도는 동안 새 OCR·단어장 만들기 거절 — `_batch_ocr_busy`).
        261207-25(응답성 SOT §4.3 '내린 일이 읽는 파일', 점검 261207-24 U4): `reads` = 이 일이 읽는 파일 경로들(또는 그것을 돌려주는
        함수) — 내려 둔 동안 원본 저장 한 길(`_finalize_save_place`)이 그 파일 덮어쓰기를 거절한다(`_lowered_reader`)."""
        from PyQt6.QtCore import QElapsedTimer, QTimer
        from PyQt6.QtWidgets import QPushButton
        from viewer.widgets.progress_dialog import ProgressDialog
        if cancellable and getattr(self, "_merge_busy", 0):
            QTimer.singleShot(0, lambda: self.status.showMessage(tr("앞 작업이 끝난 뒤에 다시 하세요."), 6000))
            return {"ok": False, "err": None, "cancelled": True, "busy": True}
        lower = bool(lower and cancellable)
        if lower:
            from viewer.widgets.lower_progress import LowerProgressDialog
            prog = LowerProgressDialog(tr("준비 중…"), tr("취소"), 0, 100, self)
        else:
            prog = ProgressDialog(tr("준비 중…"), tr("취소"), 0, 100, self)
        if not cancellable:
            prog.setCancelButton(None)
        # [취소] 는 기본 단추가 아니다 — Enter 로 긴 일이 취소되지 않는다(디자인 SOT §2.7, 261207-25 U5 → 261207-27 ProgressDialog 한 곳)
        prog.setWindowTitle(title)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(300)
        prog.setAutoClose(False); prog.setAutoReset(False)
        prog.setValue(0)
        res = {"ok": False, "err": None, "cancelled": False}
        th = _MergeThread(job, self)

        # 260825-16/17: 하트비트 — tick 이 없는 긴 구간(예: 최종 PDF 저장)에도
        #   막대 애니메이션(|→||→|||→||)으로 '진행 중'을 계속 표시.
        #   (\ 는 한글 폰트에서 ₩ 로 보여 사용 안 함. 경과시간 표시 없음.)
        #   261026-2(디자인 SOT §2.7): 가운데 정렬 글이 출렁거리지 않게 폭이 같은 프레임·자릿수 맞춘 숫자
        from viewer.progress_text import HEARTBEAT, pad_count
        st = {"lbl": tr("준비 중…"), "d": 0, "t": 1, "k": 0, "stopping": False, "lowered": None}
        clock = QElapsedTimer()
        clock.start()

        def _render():
            sp = HEARTBEAT[st["k"] % len(HEARTBEAT)]
            if st["stopping"]:
                prog.setLabelText(f"{tr('취소하는 중…')}   {sp}")
                return
            cnt = f"  ({pad_count(st['d'], st['t'])})" if counts else ""
            prog.setLabelText(f"{st['lbl']}{cnt}   {sp}")

        def _lowered_show():
            """261207-22: 내린 일의 진행 — 상태 표시줄 진행 막대(값)·왼쪽 진행 메시지·작업 창 줄 글."""
            jid = st["lowered"]
            if jid is None:
                return
            pct = int(100 * min(st["d"], st["t"]) / max(1, st["t"]))
            msg = f"{st['lbl']} · {pct}%"
            try:
                self.progress.setRange(0, 100)
                self.progress.setValue(pct)
                self.status.showMessage(f"{title}: {msg}")
            except Exception:
                pass
            self.job_progress(jid, msg)

        def _on_prog(d, t, lbl):
            if st["stopping"]:
                return
            prog.setMaximum(max(1, t))
            prog.setValue(min(d, t))
            st.update(d=d, t=t, lbl=lbl)
            _render()
            _lowered_show()

        def _unlower():
            """내린 것을 거둔다 — 작업 창에서 빼고 상태 표시줄 글을 지운다(진행 창은 부른 쪽이 띄우거나 닫는다)."""
            jid = st["lowered"]
            if jid is None:
                return
            st["lowered"] = None
            low = getattr(self, "_merge_lowered", None)
            if low is not None:
                low.pop(jid, None)
            rd = getattr(self, "_merge_reading", None)
            if rd is not None:
                rd.pop(jid, None)
            self.job_done(jid)
            try:
                self.status.clearMessage()
            except Exception:
                pass

        def _restore():
            """[펼치기]·주 창 닫기 — 진행 창을 다시 띄운다."""
            _unlower()
            if th.isRunning():
                prog.show(); prog.raise_(); prog.activateWindow()
                _render()

        def _on_cancel():
            # Qt 는 [취소]·닫기에 진행창을 숨긴다 — 작업은 아직 돈다. 끝날 때까지 다시 띄워 창을 막는다(_beat 도 지킨다)
            if not th.isRunning():               # 다 끝나 닫을 때도 Qt 가 canceled 를 보낸다 — 그때는 다시 띄우지 않는다
                return
            _unlower()                           # 261207-22: 작업 창 [중단] 도 이 길 — 진행 창을 '취소하는 중…' 으로 다시 띄운다
            th.cancel()
            st["stopping"] = True
            for b in prog.findChildren(QPushButton):
                b.setEnabled(False)
            prog.show()
            _render()

        def _on_lower():
            """261207-22: [아래로] — 진행 창을 숨기고 작업 창·상태 표시줄로 내린다. 주 창은 막히지 않는다."""
            if not th.isRunning() or st["stopping"] or st["lowered"] is not None:
                return
            self._jobs_seq = getattr(self, "_jobs_seq", 0) + 1
            jid = f"merge_{self._jobs_seq}"
            st["lowered"] = jid
            if getattr(self, "_merge_lowered", None) is None:
                self._merge_lowered = {}
            self._merge_lowered[jid] = _restore
            if reads is not None:                # 261207-25(U4): 내려 둔 동안 이 파일들의 원본 저장을 막는다
                if getattr(self, "_merge_reading", None) is None:
                    self._merge_reading = {}
                self._merge_reading[jid] = (title, reads)
            self.job_add(jid, title, cancel=_on_cancel, restore=_restore)
            prog.hide()
            _lowered_show()

        def _beat():
            st["k"] += 1
            if (th.isRunning() and not prog.isVisible() and st["lowered"] is None
                    and (st["stopping"] or clock.elapsed() >= 300)):
                prog.show()                      # 숨은 채 작업이 돌면 그 틈에 또 시작할 수 있다(응답성 SOT §4.3) — 내린 창은 빼고
            _render()
        hb = QTimer(self)
        hb.setInterval(250)
        hb.timeout.connect(_beat)
        hb.start()

        th.progressed.connect(_on_prog)
        th.failed.connect(lambda e: res.__setitem__("err", e))
        th.cancelledSig.connect(lambda: res.__setitem__("cancelled", True))
        th.okSig.connect(lambda: res.__setitem__("ok", True))
        prog.canceled.connect(_on_cancel)
        if lower:
            prog.lowered.connect(_on_lower)
        loop = QEventLoop()
        th.finished.connect(_unlower)            # 261207-22: 내린 일은 끝나면 곧바로 작업 창에서 뺀다(중첩된 일이 있어도)
        th.finished.connect(loop.quit)
        self._merge_busy = getattr(self, "_merge_busy", 0) + 1
        try:
            th.start()
            loop.exec()                # 작업이 끝날 때까지 UI 이벤트 처리(응답성 유지)
            th.wait()
        finally:
            self._merge_busy -= 1
            _unlower()
        hb.stop()
        # 진행창을 확실히 닫고 화면에서 즉시 제거(후처리로 인한 100% 잔상 방지)
        prog.reset()
        prog.hide()
        prog.close()
        prog.deleteLater()
        # 261204-2(응답성 SOT §4.3): 주 창이 부모라 그대로 두면 부를 때마다 스레드·타이머가 쌓이고, 스레드는 일감 클로저
        #   (폴더 일괄의 목록·결과까지)를 창이 닫힐 때까지 쥔다 — 일감을 놓고 둘 다 지운다(닫기가 보내는 canceled 뒤에)
        th._job = None
        th.deleteLater()
        hb.deleteLater()
        QApplication.processEvents()
        return res

    def _do_normal_merge(self, items, out, auto, progress, compact=False):
        """260611-33: 일반 PDF 병합(스레드 실행). progress(done,total,label)->bool(계속).

        260915-4(§4.8.4): 기본은 **빠른 저장**(`garbage=1` — 안 쓰는 객체만 뺀다). `compact` 면 종전
        정리 저장(`garbage=4, deflate`). 저장 뒤 다시 열어 **쪽수**가 합과 같은지 확인한다."""
        import fitz
        from viewer.twoup import MergeCancelled
        out_doc = fitz.open()
        merged_toc = []        # [level(1based), title, page(1based)]
        offset = 0
        total = max(1, len(items) + 1)
        try:
            for i, it in enumerate(items):
                if progress(i, total, tr('병합 중: {get}').format(get=it.get('name', ''))) is False:
                    raise MergeCancelled()
                if it.get("type") == "shots":
                    start = offset
                    for img in (it.get("paths") or []):
                        try:
                            pix = fitz.Pixmap(img)
                            page = out_doc.new_page(width=pix.width, height=pix.height)
                            page.insert_image(
                                fitz.Rect(0, 0, pix.width, pix.height), filename=img)
                            offset += 1
                        except Exception:
                            continue
                    merged_toc.append([1, it.get("name") or tr("사용자 캡처"), start + 1])
                else:
                    path = str(it["path"])
                    src = fitz.open(path)
                    try:
                        n = src.page_count
                        emb = src.get_toc(simple=True) or []
                        if emb:                                   # 기존 책갈피 재사용
                            for lvl, title, pg in emb:
                                pp = offset + max(1, min(n, int(pg)))
                                merged_toc.append([max(1, int(lvl)), title, pp])
                        elif auto:                                # 없으면 생성
                            for title, pg, level in self._gen_source_bookmarks(path, src):
                                pp = offset + max(1, min(n, int(pg)))
                                merged_toc.append([int(level) + 1, title, pp])
                        out_doc.insert_pdf(src)
                        offset += n
                    finally:
                        src.close()
            progress(total, total, tr("용량 줄여 저장 중…(오래 걸릴 수 있음)") if compact else tr("저장 중…"))
            if merged_toc:
                try:
                    out_doc.set_toc(self._normalize_toc(merged_toc))
                except Exception:
                    pass
            if compact:
                out_doc.save(out, garbage=4, deflate=True)
            else:
                out_doc.save(out, garbage=1)
        finally:
            out_doc.close()
        # 검사 — 저장한 파일을 다시 열어 쪽수 확인(열리지 않거나 다르면 오류로 알린다. 파일은 남긴다)
        try:
            chk = fitz.open(out)
            try:
                got = chk.page_count
            finally:
                chk.close()
        except Exception as e:                   # noqa: BLE001
            raise RuntimeError(f"병합한 파일을 다시 열지 못했습니다: {e}\n저장한 파일: {out}")
        if got != offset:
            raise RuntimeError(f"병합 결과의 쪽수가 맞지 않습니다 — 원본 합 {offset}쪽, 결과 {got}쪽.\n"
                               f"저장한 파일: {out}")

    # ===== 260611-36: 병합 배치 사용자 스타일(프리셋) =====
    def _merge_preset_api(self) -> dict:
        return {"get_presets": self._merge_get_presets,
                "save_preset": self._merge_save_preset,
                "delete_preset": self._merge_delete_preset,
                "move_preset": self._merge_move_preset,       # 261008-4: 순서 바꾸기
                # 261115-5(마스터 §11.10.4): 여백 스타일·크롭 스타일 — kind = margin | crop
                "get_parts": self._nup_get_parts, "save_part": self._nup_save_part,
                "move_part": self._nup_move_part, "delete_part": self._nup_delete_part}

    _NUP_PART_KEY = {"margin": "nup_margin_presets", "crop": "nup_crop_presets"}

    def _nup_get_parts(self, kind) -> list:
        """261115-5: 목록이 설정에 **없을 때만** 기본 항목을 심는다 — 지운 기본 항목·빈 목록은 그대로(사용자 결정 ①)."""
        self._nup_seed_defaults()
        key = self._NUP_PART_KEY[kind]
        if not isinstance(self._prefs.get(key), list):
            from viewer.twoup import default_part_styles
            self._prefs[key] = default_part_styles(kind)
            self._save_settings_now()
        return [dict(p) for p in self._prefs[key]]

    def _nup_save_part(self, kind, name, vals):
        name = str(name).strip()
        if not name:
            return
        lst = self._nup_get_parts(kind)
        cfg = dict(vals); cfg["name"] = name
        idx = next((i for i, p in enumerate(lst) if p.get("name") == name), None)
        if idx is None:
            lst.append(cfg)                    # 새 이름만 끝에(전체 스타일과 같다)
        else:
            lst[idx] = cfg                     # 같은 이름은 그 자리에서
        self._prefs[self._NUP_PART_KEY[kind]] = lst
        self._save_settings_now()

    def _nup_move_part(self, kind, name, delta) -> int:
        lst = self._nup_get_parts(kind)
        i = next((k for k, p in enumerate(lst) if p.get("name") == str(name)), None)
        if i is None:
            return -1
        j = max(0, min(len(lst) - 1, i + int(delta)))
        if j != i:
            lst.insert(j, lst.pop(i))
            self._prefs[self._NUP_PART_KEY[kind]] = lst
            self._save_settings_now()
        return j

    def _nup_delete_part(self, kind, name):
        lst = [p for p in self._nup_get_parts(kind) if p.get("name") != str(name)]
        self._prefs[self._NUP_PART_KEY[kind]] = lst
        self._save_settings_now()

    def _nup_seed_defaults(self):
        """261115-6(마스터 §11.10.5 '한 번만 넣기'): 설정 `nup_seed_ver` 가 낮으면 그 뒤 판에 새로 생긴 기본 항목 중
        **같은 이름이 없는 것**만 목록 끝에 넣고 판 번호를 올린다 — 지운 항목은 다시 생기지 않는다.
        여백·크롭 목록은 이미 있을 때만(없으면 `_nup_get_parts` 가 기본 항목 전체를 심는다)."""
        from viewer import twoup as _tw
        try:
            ver = int(self._prefs.get("nup_seed_ver") or 0)
        except (TypeError, ValueError):
            ver = 0
        if ver >= _tw.NUP_SEED_VER:
            return
        pools = {"style": ("merge_presets", _tw.default_nup_styles())}
        for kind, key in self._NUP_PART_KEY.items():
            pools[kind] = (key, _tw.default_part_styles(kind))
        for v in range(ver + 1, _tw.NUP_SEED_VER + 1):
            for kind, names in _tw.NUP_SEED_ADDED.get(v, {}).items():
                key, defaults = pools[kind]
                lst = self._prefs.get(key)
                if kind == "style" and not isinstance(lst, list):
                    lst = []
                if not isinstance(lst, list):
                    continue
                lst = list(lst)
                have = {p.get("name") for p in lst if isinstance(p, dict)}
                want = {tr(n) for n in names}
                for p in defaults:
                    if p["name"] in want and p["name"] not in have:
                        lst.append(dict(p))
                self._prefs[key] = lst
        self._prefs["nup_seed_ver"] = _tw.NUP_SEED_VER
        self._save_settings_now()

    def _merge_get_presets(self) -> list:
        self._nup_seed_defaults()
        return list(self._prefs.get("merge_presets") or [])

    def _merge_save_preset(self, name, cfg):
        name = str(name).strip()
        if not name:
            return
        cfg = dict(cfg); cfg["name"] = name
        lst = list(self._prefs.get("merge_presets") or [])
        # 261008-4(마스터 §11.10, 사용자 보고 '수정하면 밑으로 바뀌어 쓰기 어렵다'): 같은 이름은
        #   **그 자리에서** 덮어쓴다. 종전에는 지우고 끝에 붙여, 고칠 때마다 목록 맨 아래로 내려갔다.
        idx = next((i for i, p in enumerate(lst) if p.get("name") == name), None)
        if idx is None:
            lst.append(cfg)                    # 새 스타일만 끝에
        else:
            lst[idx] = cfg
        self._prefs["merge_presets"] = lst
        self._save_settings_now()

    def _merge_move_preset(self, name, delta) -> int:
        """261008-4: 스타일을 목록에서 delta 칸(-1 위 / +1 아래) 옮긴다. 옮긴 뒤 자리(없으면 -1)."""
        lst = list(self._prefs.get("merge_presets") or [])
        i = next((k for k, p in enumerate(lst) if p.get("name") == str(name)), None)
        if i is None:
            return -1
        j = max(0, min(len(lst) - 1, i + int(delta)))
        if j != i:
            lst.insert(j, lst.pop(i))
            self._prefs["merge_presets"] = lst
            self._save_settings_now()
        return j

    def _merge_delete_preset(self, name):
        lst = [p for p in (self._prefs.get("merge_presets") or [])
               if p.get("name") != str(name)]
        self._prefs["merge_presets"] = lst
        self._save_settings_now()

    @staticmethod
    def _unique_save_path(path) -> str:
        """260611-35: 같은 이름이 있으면 'name (1).ext' … 로 보존.
        260628: 표준 `pathutil.unique_path` 위임(SOT §7.0)."""
        from viewer.pathutil import unique_path
        return str(unique_path(path))

    @staticmethod
    def _normalize_toc(toc: list) -> list:
        """fitz set_toc 유효 계층 보장: 첫 항목 level=1, 이후 level≤직전+1."""
        out = []
        prev = 0
        for entry in toc:
            lvl = max(1, int(entry[0]))
            title = str(entry[1]) or tr("(제목 없음)")
            pg = max(1, int(entry[2]))
            lvl = 1 if not out else min(lvl, prev + 1)
            out.append([lvl, title, pg])
            prev = lvl
        return out

    def _gen_source_bookmarks(self, path, doc=None) -> list:
        """260606-24: 책갈피 없는 원본의 책갈피를 생성 → [(title, page_1based, level0based)].
        261102-3(마스터 §4.4.2 ②'', 사용자 지시): 책갈피 자동 생성과 같은 길(`bookmark_gen.generate`) —
        목차가 있으면 목차 항목만 + 목차 첫 쪽 '목차', 없으면 장 찾기·헤딩(스캔)·글꼴(디지털)."""
        try:
            from viewer import bookmark_gen
            return bookmark_gen.generate(path)
        except Exception:
            return []

    def _on_thumb_add_bookmark(self, page_index: int):
        """260606-4: 썸네일 우클릭 → 현재 PDF의 해당 페이지로 책갈피 추가."""
        cur = self.main_view.current_file() if self.main_view else None
        if not cur or not str(cur).lower().endswith(".pdf"):
            QMessageBox.information(self, tr("안내"), tr("먼저 PDF를 표시하세요."))
            return
        self._prompt_add_bookmark(cur, int(page_index) + 1)

    def _show_viewer_option_menu(self):
        """260825: 뷰어 옵션(우클릭) 메뉴를 단축키/메뉴로 표시 — 현재 뷰 중앙 위치."""
        mv = self.main_view
        if mv is None:
            return
        try:
            gp = mv.mapToGlobal(mv.rect().center())
        except Exception:
            from PyQt6.QtGui import QCursor as _QC
            gp = _QC.pos()
        self._on_viewer_context_menu(gp)

    def _on_viewer_context_menu(self, global_pos):
        """본문 우클릭 — 여섯 메뉴 한 틀(디자인 SOT §2.9.8, 마스터 §4.7.20, 261107-2).
        인쇄 → 복사 → 모양 → 파일 ▸ → 저장 ▸ → 보기 → 도구 → 끝. 개체를 골랐거나 개체 위면 개체 메뉴(§4.6.9) — 사진 본문도."""
        cur = self.main_view.current_file() if self.main_view else None
        if not cur:
            return
        if self._mix_pane(self._active_pane):
            self._mix_menu(global_pos)                    # 261116-13(사진 보기 SOT §4.47): 섞은 칸 — '그 모드로 보기'
            return
        edit = self.bookmark_tree.is_edit_mode()
        # 261012-11(마스터 §4.6.9, 사용자 지시): 꾸밈이 골라져 있거나 개체 위를 우클릭하면 **그 개체의 옵션만**.
        #   261107-2: 사진 본문도 먼저 본다 — 종전에는 사진 메뉴가 먼저 떠 개체 메뉴가 나오지 않았다.
        if edit:
            kind = self.main_view.deco_menu_target(global_pos)
            if kind:
                self._deco_context_menu(global_pos, kind)
                return
        if getattr(self, "_photo_mode", False) and self._is_pix_path(cur):   # 261211-103: 동영상은 동영상 메뉴(동영상 보기 SOT §4.9)
            self._photo_context_menu(global_pos)          # 사진 보기 SOT §4.20 — 사진 세 메뉴 한 함수
            return
        if not str(cur).lower().endswith(".pdf"):
            return
        page = self.main_view.current_page() + 1
        from viewer.widgets.ctx_menu import CtxMenu
        menu = CtxMenu(self)
        pt = self.page_thumbs
        pidx = page - 1
        staged = bool(pt.is_staged_page(pidx))
        _ns = tr('  (저장 후)') if staged else ''
        # 261016-3(사용자 보고 'p.10000008 같은 이상한 숫자'): 붙여넣은 쪽(저장 전)은 합성 번호를 보이지 않고 '붙여넣은 쪽' 으로.
        #   파일의 쪽 번호로 일하는 항목은 켜 두고, 누르면 '저장한 뒤에 하라' 고 알린다(아무 일도 안 일어나면 고장으로 보인다).

        def _pl(label, staged_text):
            return label.format(page=page) if not staged else staged_text + _ns
        need_save = {"print", "shot", "rot_l", "rot_r", "rot_180", "crop", "uncrop", "hide", "unhide",
                     "bm", "hl", "ocr"} if staged else set()
        can_copy = getattr(self, "_perm_can_copy", True)
        can_print = getattr(self, "_perm_can_print", True)
        A = {}                                              # 이름 → 항목(고른 뒤 가르기)

        def add(key, text, enabled=True, tip=None):
            A[key] = menu.addAction(text)
            A[key].setEnabled(bool(enabled))
            if tip:
                A[key].setToolTip(tip)
            return A[key]
        # 261204-29(디자인 SOT §2.9.8 의 1): 맨 위 저장 묶음 — 저장 ▸ · 파일 ▸(폴더로 복사·이동이 그 안에)
        self._ctx_pdf_save(menu, cur, pages=[pidx], staged=staged)
        self._ctx_file_sub(menu, cur)
        menu.group("print")
        add("print", self._kt(tr("인쇄") + _ns, "print"), can_print)   # 261017-1: 단축키 칸(디자인 SOT §2.9.2)
        menu.group("copy")
        add("copy_page", tr("복사"))                       # 개체를 고르지 않았을 때 = 지금 쪽(사용자 결정)
        add("shot", _pl(tr('캡처로 복사 (p.{page})'), tr("캡처로 복사 (붙여넣은 쪽)")), can_copy)
        # 261201-2(디자인 SOT §2.9.2): 본문 Ctrl+C 와 같은 `copy_selection`(고른 꾸밈이 있으면 이 메뉴가 아니라 꾸밈 메뉴가 뜬다)
        add("copy_text", self._kt(tr("텍스트 복사"), "Ctrl+C"), can_copy)          # 선택 블럭(없으면 페이지)
        add("sel_text", tr("블럭설정 후 텍스트 복사"), can_copy)
        # 261204-9(입력 SOT §2.7 '본문 블록 선택도 같은 규칙'): 끌어 고른 글이 있으면 하이라이트 토글·지우기(텍스트 창과 같은 함수)
        if not staged and getattr(self.main_view, "_sel_text", "") and self.main_view.selection_line_rects():
            add("hl_toggle", self._kt(tr("하이라이트"), "text_highlight"))
            add("hl_cut", tr("하이라이트 지우기"))
        # 261205-2(텍스트 창 SOT §6.1): 이 쪽에 PolyPDF 하이라이트가 있으면 블록 선택과 상관없이 — 텍스트 창 우클릭과 같은 함수
        if (not staged and self.main_view is not None and self.main_view.current_page() == pidx
                and any(st.get("hl") and st.get("txt") for st in self.main_view._page_strokes)):
            add("hl_page_clear", tr("이 쪽 하이라이트 모두 지우기"))
        deco_at = None
        if edit:
            # 붙여넣기 — 마지막에 복사한 것(시스템 클립보드 기준): 개체면 누른 자리에 개체, 아니면 복사한 쪽을 지금 쪽 아래에
            kind = self._clipboard_kind()
            deco_at = self.main_view.deco_point_at(global_pos)
            can_deco = kind == "deco" and self.main_view.can_paste_decorations() and deco_at is not None
            n_pages = len(self._thumb_clip["pages"]) if self._thumb_clip else 0
            # 261201-2: 본문 Ctrl+V 는 꾸밈(또는 그림)만 붙인다 — 쪽을 붙일 때는 키를 보이지 않는다(디자인 SOT §2.9.2)
            add("paste", self._kt(tr("붙여넣기"), "Ctrl+V") if can_deco else tr("붙여넣기"), can_deco or n_pages > 0)
            A["paste"].setData("deco" if can_deco else "pages")
            self._ctx_paste_items(menu, A)
            # 261210-1(사용자 지시 '본화면 옵션에서는 사진 붙여넣기 아래로', 디자인 SOT §2.9.8 표 3 복사): 종전 모양 묶음 맨 앞
            # 261107-20(디자인 SOT §2.9.2): 키(`key_actions`)가 본문 포커스에서 같은 쪽에 같은 일 — 붙여넣은 쪽은 '저장 후' 라 키를 보이지 않는다
            add("blank", self._kt(tr("새 페이지 넣기"), "new_page") if not staged else tr("새 페이지 넣기"),
                tip=tr("지금 쪽 크기의 흰 쪽을 그 아래에 넣습니다."))
        menu.group("view")
        _pcui_ctx.add_ctx_menu(menu, self)                  # 261205-44(디자인 SOT §2.9.8): 보기 묶음 맨 위 '바탕색 ▸'
        if getattr(self, "_split_on", False):
            add("single", tr("1단 보기"))      # 261025-1: Ctrl+1(261128-14 종전 Ctrl+Shift+1) 은 보기 탭 `1단`(오른쪽 창도 숨김) — 하는 일이 달라 키를 보이지 않는다
            add("other", tr("옆 창에 열기"))               # 옛 '1창으로 복사'·'2창으로 복사'
        else:
            add("dual", self._kt(tr("2단 보기"), "toggle_split"))
        add("present", self._kt(tr("발표보기"), "present"))   # 260905: F5 와 같은 경로
        if edit:                                            # 261204-29: 쪽 삭제는 편집 묶음(종전 모양 끝)
            menu.group("edit")
            add("delete", self._kt(tr('삭제 (p.{page})').format(page=page) if not staged else tr("삭제"), "Del"))   # 261017-1: 본문 Del 과 같다
        menu.group("shape")
        add("rot_l", self._kt(_pl(tr('왼쪽 90° 회전 (p.{page})'), tr("왼쪽 90° 회전 (붙여넣은 쪽)")), "rotate_left"))
        add("rot_r", self._kt(_pl(tr('오른쪽 90° 회전 (p.{page})'), tr("오른쪽 90° 회전 (붙여넣은 쪽)")), "rotate_right"))
        add("rot_180", _pl(tr('180° 회전 (p.{page})'), tr("180° 회전 (붙여넣은 쪽)")))
        add("crop", _pl(tr('크롭 (p.{page})'), tr("크롭 (붙여넣은 쪽)")) if staged else self._kt(_pl(tr('크롭 (p.{page})'), ""), "crop"))
        add("uncrop", _pl(tr('크롭 해제 (p.{page})'), tr("크롭 해제 (붙여넣은 쪽)")))
        if edit:
            # 숨김(260609-14 D5) — 둘 다 보이고 지금 상태에 맞는 쪽만 켠다
            st = self._ensure_page_meta_store()
            is_hidden = bool(st and not staged and st.is_hidden(cur, pidx))
            add("hide", _pl(tr('숨김 (p.{page})'), tr("숨김 (붙여넣은 쪽)")), staged or not is_hidden)
            add("unhide", _pl(tr('숨김 해제 (p.{page})'), tr("숨김 해제 (붙여넣은 쪽)")), staged or is_hidden)
            if getattr(pt, "_hidden_pages", None):
                add("hreset", tr("숨김 전체 해제"))
        menu.group("tool")
        add("ocr", tr("OCR 로 읽기"), tip=tr("파일은 바꾸지 않고, 읽은 글을 텍스트 창에 보입니다."))
        add("sign", tr("여기에 서명"))
        from viewer.i18n import korea_only_visible
        word_ctx = None
        if korea_only_visible():          # 261107-34(단어장 SOT §11.4): 누른 낱말(끌어 고른 글)·그 문장 → 사용자 단어장
            word_ctx = self.main_view.word_context_at(global_pos)
            add("vocab_add", tr("사용자 단어장에 넣기"), word_ctx is not None,
                tip=tr("누른 낱말을 사용자 단어장 편집 창에 채워 엽니다 — 그 문장은 예시로."))
        if edit:
            _k = (lambda t, sid: t) if staged else self._kt          # 261107-20: 붙여넣은 쪽은 '저장 후' — 키 칸 없음
            add("bm", _k(_pl(tr('책갈피 추가 (p.{page})'), tr("책갈피 추가 (붙여넣은 쪽)")), "add_bookmark"))
            add("hl", _k(_pl(tr('하이퍼링크 등록 (p.{page})'), tr("하이퍼링크 등록 (붙여넣은 쪽)")), "hyperlink"))
        # 261130-9: 끝 묶음 '도형·글쓰기 입력 설정' 은 뺐다 — 도형·글쓰기 ▾ 끝과 꾸밈 개체 메뉴에서 연다(편집 꾸밈 SOT §4.6.10)
        chosen = run_menu(menu, global_pos)
        if chosen is None:
            return
        key = next((k for k, v in A.items() if v is chosen), None)
        if key is None:
            return
        if key in need_save:
            self._need_save_first()
            return
        mv = self.main_view
        later = lambda f: QTimer.singleShot(0, f)          # noqa: E731 — 창은 메뉴가 닫힌 뒤(마스터 §4.7.11)
        if key == "print":
            self.action_print(preset_scope="current")
        elif key == "copy_page":
            src = pt.staged_source(pidx) if staged else (str(cur), pidx)
            if src:
                self._on_copy_pages([src])
        elif key == "shot":
            later(lambda: self._on_thumb_screenshot_pages([pidx]))
        elif key == "copy_text":
            self._cancel_draw_tools()          # 260907-3: 그리기 중이면 끄고 복사
            mv.copy_selection()
        elif key in ("hl_toggle", "hl_cut"):
            self._main_sel_highlight(cut=(key == "hl_cut"))
        elif key == "hl_page_clear":
            self._hl_clear_page(pidx, mv=mv)                # 261205-2
        elif key == "sel_text":
            self._cancel_draw_tools()          # 260907-3: 끄지 않으면 드래그가 선이 된다
            mv.arm_text_selection()
            self.status.showMessage(
                tr("블럭 좌상점을 누르고 우하점까지 드래그하면 그 영역 텍스트가 복사됩니다."), 5000)
        elif key == "paste":
            if chosen.data() == "deco":
                mv.paste_decorations(at_norm=deco_at)
            else:
                QTimer.singleShot(0, lambda r=pt.row_of_page(pidx): self._on_paste_pages(r))
        elif key == "shot_paste":
            for f in self._shot_image_paths():
                mv.add_image_from_file(f)
        elif key == "blank":
            later(lambda r=pt.row_of_page(pidx): self._on_add_blank_page(r))
        elif key == "delete":
            self._delete_current_page()
        elif key == "dual":
            self._view_as_split()
        elif key == "single":
            self._view_single_keep(self._active_pane)
        elif key == "other":
            self._copy_pane_to(self._active_pane, 1 - self._active_pane)
        elif key == "present":
            self._open_presentation()
        elif key in ("rot_l", "rot_r", "rot_180"):
            self._rotate_pages([pidx], {"rot_l": -90, "rot_r": +90, "rot_180": 180}[key])
        elif key == "crop":
            later(lambda: self._open_crop_dialog(pages=[pidx]))
        elif key == "uncrop":
            self._uncrop_pages([pidx])
        elif key == "sign":
            try:
                vp = mv.view.viewport().mapFromGlobal(global_pos)
                self.action_sign_pdf(at_scene=mv.view.mapToScene(vp))
            except Exception:
                pass
        elif key == "hide":
            self._set_pages_hidden([pidx], True)
        elif key == "unhide":
            self._set_pages_hidden([pidx], False)
        elif key == "hreset":
            self._set_pages_hidden(sorted(getattr(pt, "_hidden_pages", None) or []), False)
        elif key == "bm":
            self._prompt_add_bookmark(cur, page)
        elif key == "hl":
            self._open_hyperlink_dialog(cur, pidx)
        elif key == "ocr":
            later(lambda: self._action_ocr_read(preset=(pidx, pidx)))
        elif key == "vocab_add" and word_ctx:
            later(lambda c=word_ctx: self._action_add_user_word(c["word"], c["sentence"], pidx))

    # ── 우클릭 메뉴 공통 줄 — PDF 썸네일창·본문이 같이 쓴다(디자인 SOT §2.9.8, 261107-2) ────────
    def _ctx_paste_items(self, menu, A=None) -> None:
        """'스크린샷 붙여넣기 (N장)' · '클립보드 붙여넣기 ▸' · '사진 붙여넣기 ▸' — 본문(PDF·사진, 편집 모드)이 꾸밈으로 붙인다."""
        mv = self.main_view
        shots = self._shot_image_paths()
        a = menu.addAction(tr('캡처 붙여넣기 ({n}장)').format(n=len(shots)) if shots else tr("캡처 붙여넣기"))
        a.setEnabled(bool(shots))
        if A is not None:
            A["shot_paste"] = a
        else:
            a.triggered.connect(lambda _=False: [mv.add_image_from_file(f) for f in self._shot_image_paths()])
        # 260611-73 → 261107-2(디자인 SOT §2.9.8 의 3): 나눈 항목 — 글자 = 지금 모양으로 즉시, ▸ = 모양 골라 바로
        # 261201-2(디자인 SOT §2.9.2): 마지막에 복사한 것이 그림이면 본문 Ctrl+V 와 같은 `paste_image_from_clipboard`
        self._add_insert_split(
            menu, tr("클립보드 붙여넣기"),
            lambda: getattr(self, "_ins_paste_shape", None) or getattr(mv, "_img_shape", "rect") or "rect",
            lambda k: setattr(self, "_ins_paste_shape", k),
            lambda: (setattr(self.main_view, "_img_shape",
                             getattr(self, "_ins_paste_shape", None) or getattr(self.main_view, "_img_shape", "rect") or "rect"),
                     self._paste_clipboard_on_page()),
            shortcut="Ctrl+V" if self._clipboard_kind() == "image" else "")
        self._add_insert_split(
            menu, tr("사진 붙여넣기"),
            lambda: getattr(self, "_ins_file_shape", None) or getattr(mv, "_img_shape", "rect") or "rect",
            lambda k: setattr(self, "_ins_file_shape", k),
            lambda: (setattr(self.main_view, "_img_shape",
                             getattr(self, "_ins_file_shape", None) or getattr(self.main_view, "_img_shape", "rect") or "rect"),
                     # 260907-3: 도구 끄기·개체선택 전환은 공통 삽입 지점(`main_view.add_image_from_pixmap`)
                     self._insert_image_from_file()))

    def _ctx_file_sub(self, menu, path) -> None:
        """'파일 ▸' — 책갈피창 파일 줄의 파일 단위 항목(같은 함수 `BookmarkTree.add_file_items`).
        261204-29(디자인 SOT §2.9.8 의 1): 맨 위 저장 묶음에 `저장 ▸` 다음 — 폴더로 복사·이동이 이 안에 있다."""
        menu.group("save")
        sub = menu.sub(tr("파일"))
        bt = self._bm_tree_for_pane(self._active_pane) if hasattr(self, "_bm_tree_for_pane") else self.bookmark_tree
        try:
            (bt or self.bookmark_tree).add_file_items(sub, str(path))
        except Exception:
            import traceback
            traceback.print_exc()

    def _copy_blocked(self, paths) -> bool:
        """우클릭 저장 ▸ 사본 넷(평탄화·용량·개인정보·전달 묶음)의 앞 — 그 파일에 **저장 전 쪽 편집**이 있으면 알리고 True(만들지 않음).
        사본은 디스크 파일로 만들어 그 편집이 빠진다(261107-21, 마스터 §4.7.13, 사용자 결정 '먼저 저장하라고 알림').
        본문 파일이면 `_page_edits_dirty`(썸네일 쪽 편집·저장 전 크롭·회전), 다른 파일이면 그 파일의 저장 전 크롭·회전."""
        cur = self.main_view.current_file() if self.main_view else None
        ck = os.path.normcase(os.path.abspath(str(cur))) if cur else ""
        dirty = False
        for p in paths or []:
            if not p:
                continue
            if ck and os.path.normcase(os.path.abspath(str(p))) == ck:
                dirty = self._page_edits_dirty()
            else:
                try:
                    from viewer import page_crop as _pc, page_rotate as _pr
                    dirty = _pc.has_pending(str(p)) or _pr.has_pending(str(p))
                except Exception:
                    dirty = False
            if dirty:
                break
        if dirty:
            QMessageBox.information(self, APP_NAME, tr("저장하지 않은 쪽 편집(회전·크롭·삭제·이동·붙여넣은 쪽)이 있어 사본에 들어가지 않습니다.\n💾 '저장' 한 뒤에 다시 해 주세요."))
        return dirty

    def _ctx_pdf_save(self, menu, path, *, pages=None, staged=False, thumbs=False) -> None:
        """PDF 썸네일창·본문의 '저장 ▸'(디자인 SOT §2.9.8 의 3) — 책갈피창 줄과 같은 이름·차례, 본문 파일에."""
        from viewer.widgets.ctx_menu import add_save_menu
        f = str(path)
        pages = [int(p) for p in (pages or [])]
        mk_ok = callable(getattr(self, "action_pages_to_pdf", None)) and bool(pages) and not staged
        conv = {"text": tr("변환"), "cb": lambda: self.action_convert(files=[f]),
                "tip": tr("Word·한글·Excel·PowerPoint·이미지·텍스트로 바꾼 새 파일을 만듭니다 — 형식은 변환 창에서 고릅니다.")}
        if thumbs:
            try:
                conv = {"text": tr('변환 ({n}쪽)').format(n=len(pages)), "menu": self.page_thumbs.convert_menu(pages, staged),
                        "enabled": bool(pages) or staged}
            except Exception:
                pass
        add_save_menu(
            menu, key=self._sc_key("save"),
            save={"cb": self._save_current_file, "tip": tr("쪽 편집·꾸밈·책갈피를 이 파일에 저장합니다(💾 와 같음).")},
            save_as={"text": self._kt(tr("다른 이름으로 저장"), "save_as"),     # 261107-20: F12 도 본문 파일에(key_actions.save_as)
                     "cb": lambda: self._action_save_as(bt=self.bookmark_tree, file_path=f),
                     "tip": tr("쪽 편집·꾸밈·책갈피를 새 파일로 — 폴더와 이름을 고릅니다(기본 <원본>_edited.pdf).")},
            # 261107-21(마스터 §4.7.13): 사본 넷은 저장 전 쪽 편집이 있으면 만들지 않고 '먼저 저장' — 디스크 파일로 만들어 그 편집이 빠진다
            copies=[{"text": tr("평탄화 사본"), "cb": lambda: self._copy_blocked([f]) or self._action_save_decorated_pdf(file_path=f),
                     "tip": tr("꾸밈·삽입 사진을 쪽 내용으로 구워 다른 프로그램에서도 보이게 합니다.")},
                    {"text": tr("용량 줄인 사본"), "cb": lambda: self._copy_blocked([f]) or self.action_compress([f]),
                     "tip": tr("그림 해상도·품질을 낮춰 용량을 줄인 새 파일을 만듭니다 — 글자는 그대로, 원본은 그대로.")},
                    {"text": tr("개인정보 지운 사본"), "cb": lambda: self._copy_blocked([f]) or self.action_redact(f),
                     "tip": tr("고른 영역·주민번호·전화번호 같은 개인정보를 실제로 지운 새 파일을 만듭니다(원본은 그대로).")},
                    {"text": tr("전달 묶음"), "cb": lambda: self._copy_blocked([f]) or self.action_share_files([f]),
                     "tip": tr("PDF 와 OCR 결과·고친 글·꾸밈·하이퍼링크를 묶음 파일(.polypdf.zip) 하나로 — 받는 사람이 PolyPinax 로 열면 그대로 봅니다.")}],
            make=[{"text": tr("PDF 저장") + (" " + tr("({n}쪽)").format(n=len(pages)) if len(pages) > 1 else ""),
                   "cb": (lambda ps=list(pages): self.action_pages_to_pdf(f, ps)) if mk_ok else None,
                   "enabled": mk_ok,
                   "tip": tr("고른 쪽으로 새 PDF 를 만듭니다 — 원본은 그대로.") if not staged
                   else tr("붙여넣은 쪽은 저장한 뒤에 할 수 있습니다.")},
                  conv])

    def _ctx_pdf_view(self, menu) -> None:
        menu.group("view")
        _pcui_ctx.add_ctx_menu(menu, self)                  # 261205-44(디자인 SOT §2.9.8): 보기 묶음 맨 위 '바탕색 ▸'
        if getattr(self, "_split_on", False):
            a = menu.addAction(tr("1단 보기"))
            a.triggered.connect(lambda _=False: self._view_single_keep(self._active_pane))
            a = menu.addAction(tr("옆 창에 열기"))
            a.triggered.connect(lambda _=False: self._copy_pane_to(self._active_pane, 1 - self._active_pane))
        else:
            a = menu.addAction(self._kt(tr("2단 보기"), "toggle_split"))
            a.triggered.connect(lambda _=False: self._view_as_split())
        a = menu.addAction(self._kt(tr("발표보기"), "present"))
        a.triggered.connect(lambda _=False: QTimer.singleShot(0, self._open_presentation))

    def _thumb_menu_hook(self, menu, group, ctx) -> None:
        """썸네일창 메뉴의 파일 ▸·저장 ▸·보기·도구 줄(디자인 SOT §2.9.8) — 본문 메뉴와 같은 함수."""
        doc = getattr(self.page_thumbs, "_doc", None)
        if doc is None:
            return
        path = str(doc.path)
        if group == "file":
            self._ctx_file_sub(menu, path)
        elif group == "save":
            self._ctx_pdf_save(menu, path, pages=ctx.get("pages"), staged=ctx.get("staged"), thumbs=True)
        elif group == "view":
            self._ctx_pdf_view(menu)
        elif group == "tool":
            a = menu.addAction(tr("서명"))
            a.triggered.connect(lambda _=False: QTimer.singleShot(0, self.action_sign_pdf))
            # 261107-26(사용자 지시 '옵션 메뉴의 문서정보 항목 삭제(하단의 메시지창으로 확인 가능)'): 문서 정보는 정보 한 줄·Alt+Enter

    def _on_tree_file_action(self, kind: str, paths: list, extra=None, bt=None) -> None:
        """책갈피창 PDF 줄의 'OCR 로 읽기'·'발표보기'·'서명'(261107-2)·'파일 회전'(261107-8) — 그 파일을 본문에 연 뒤 같은 길로.
        키 F5·Ctrl+Alt+O 도 책갈피창 포커스면 이 신호(261107-26, `key_actions`)."""
        if not paths:
            return
        path = str(paths[0])
        if kind == "restore":                            # 261107-29(§4.7.5): 처음 원본으로 — 열지 않고 그 파일에
            self._pdf_restore_ask(path)
            return
        cur = self.main_view.current_file() if self.main_view else None
        first = int(extra[0]) if (kind == "ocr_read" and extra) else 0
        if not cur or os.path.normcase(str(cur)) != os.path.normcase(path):
            self._on_bookmark_activated(path, first)

        def go():
            now = self.main_view.current_file() if self.main_view else None
            if not now or os.path.normcase(str(now)) != os.path.normcase(path):
                return                                   # 열지 못했다(암호 취소 등)
            if kind == "ocr_read":
                rng = None
                if extra:
                    a = int(extra[0])
                    b = extra[1] if extra[1] is not None else (int(getattr(self.main_view._doc, "page_count", a + 1) or a + 1) - 1)
                    rng = (a, int(b))
                self._action_ocr_read(preset=rng or "all")
            elif kind == "present":
                self._open_presentation()
            elif kind == "sign":
                self.action_sign_pdf()
            elif kind == "rotate":                       # 261107-8(마스터 §4.7.13): 모든 쪽 — 쪽 회전과 같은 길, 💾 저장이 PDF 에
                n = int(getattr(self.main_view._doc, "page_count", 0) or 0)
                if n > 0:
                    self._rotate_pages(list(range(n)), int(extra or 90))
            elif kind == "toc_page":                     # 261116-5(책갈피창·저장 SOT §4.7.29): 목차 쪽을 1쪽 뒤(옛 목차가 있으면 그 자리)에 끼워 저장
                from viewer.toc_page_flow import run as _toc_run
                _toc_run(self, path)
        QTimer.singleShot(0, go)

    def _rotate_button(self, idx: int, delta: int) -> None:
        """261210-2(책갈피창·저장 SOT §4.7.31): 본문 툴바 회전 단추 — 키 `Ctrl+[`·`Ctrl+]` 와 같은 길(누르기 직전 포커스의 대상).
        포커스가 본문 쪽이면 단추를 누른 창의 지금 쪽 — 2단 오른쪽 창 단추면 그 창을 먼저 활성으로."""
        from viewer import key_actions as _ka
        if _ka.focus_kind(self)[0] == "main" and idx != getattr(self, "_active_pane", 0):
            self._set_active_pane(idx)
        _ka.rotate(self, int(delta))

    def _delete_current_page(self, mv=None) -> None:
        """본문 우클릭 '삭제'·본문 Del(261017-1, 입력 SOT §3) — 지금 쪽을 썸네일 쪽 편집으로 지운다(미저장). 편집모드에서만."""
        if not self.bookmark_tree.is_edit_mode():
            return
        if self._mix_pdf_locked():                    # 261116-29(사진 보기 SOT §4.47): 섞은 PDF 칸은 보기만 — 흐리게 막기
            return
        _cur = self.main_view.current_file() if self.main_view else None
        if _cur and getattr(self, "_photo_mode", False) and self._is_pix_path(_cur):   # 261211-103: 동영상도(동영상 보기 SOT §4.2)
            mv0 = self.main_view
            sh = getattr(mv0, "del_shift", None) if mv0 is not None else None
            if mv0 is not None:
                mv0.del_shift = None                    # 한 번 쓰고 비운다(메뉴 '삭제' 는 그때 수식키로)
            self._photo_delete([_cur], permanent=sh)   # 261104-4(사진 보기 SOT 4.25): 사진은 쪽이 하나 — 파일을 휴지통으로(261211-98 Shift = 완전 삭제)
            return
        if mv is not None and mv is not self.main_view:
            return                                      # 활성 창의 썸네일만 그 창 문서다
        pt = self.page_thumbs
        r = pt.row_of_page(int(self.main_view.current_page()))
        if r >= 0:
            pt.list.clearSelection()
            pt.list.item(r).setSelected(True)
            pt._delete_selected()

    def _need_save_first(self) -> None:
        """261016-3(마스터 §4.7.7·§4.7.20, 사용자 지시): 붙여넣은 쪽(저장 전)에는 파일의 쪽 번호로 하는 일을 할 수 없다 — 까닭을 알린다."""
        QMessageBox.information(self, APP_NAME, tr("붙여넣은 쪽은 아직 파일에 없습니다.\n💾 '저장' 한 뒤에 다시 해 주세요."))

    def _paste_clipboard_on_page(self) -> bool:
        """261016-2(마스터 §4.7.20): 본문 '클립보드 붙여넣기' — 마지막에 복사한 것이 쪽이면 그 첫 쪽을 **그림**으로,
        그림이면 그림으로, 글이면 **글쓰기 박스**로 지금 쪽에."""
        mv = self.main_view
        kind = self._clipboard_kind()
        if kind == "pages" and self._thumb_clip:
            try:
                import fitz
                from PyQt6.QtGui import QImage, QPixmap
                src, pg = self._thumb_clip["items"][0]
                with fitz.open(src) as d:
                    pix = d.load_page(int(pg)).get_pixmap(dpi=110, alpha=False)
                    img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                                 QImage.Format.Format_RGB888).copy()
                mv.add_image_from_pixmap(QPixmap.fromImage(img))
                return True
            except Exception:
                return False
        if kind == "image":
            return bool(mv.paste_image_from_clipboard())
        if kind == "text":
            return mv.add_text_box_from_text(QApplication.clipboard().text())
        self.status.showMessage(tr("클립보드에 붙일 그림·글·쪽이 없습니다."), 4000)
        return False

    def _view_single_keep(self, pane: int) -> None:
        """261016-2(마스터 §4.7.20, 사용자 결정): 2단 → 1단 — **누른 창의 파일·쪽**을 1단에서 계속 보인다."""
        if not getattr(self, "_split_on", False):
            return
        if pane == 1:
            self._view_as_single()            # 2창 내용을 1창으로 가져와 1단
            return
        self._toggle_split(False)
        try:
            self.act_split.setChecked(False)
        except Exception:
            pass
        self._set_active_pane(0)
        self._sync_split_menu_state()

    def _deco_context_menu(self, global_pos, kind: str) -> None:
        """고른 꾸밈의 메뉴(마스터 §4.6.9) — 묶음 차례는 디자인 SOT §2.9.8(261107-2): 복사 → 모양(종류별·삭제) → 도구 → 끝(입력 설정).
        설정 창은 글상자·지시선이면 '글쓰기 입력 설정', 선·도형이면 '도형 입력 설정' — 글쓰기·도형 ▾ 끝과 같은 이름(본문 메뉴에는 없다, 261130-9). PDF·사진 본문 공통."""
        from viewer.widgets.ctx_menu import CtxMenu
        mv = self.main_view
        at = mv.deco_point_at(global_pos)
        menu = CtxMenu(self)
        menu.group("copy")
        a_cut = menu.addAction(self._kt(tr("잘라내기"), "Ctrl+X"))       # 261130-3(편집 꾸밈 SOT §4.6.7): 한글·PPT 처럼 복사 앞
        a_copy = menu.addAction(self._kt(tr("복사"), "Ctrl+C"))          # 261017-1(디자인 SOT §2.9.2): 키는 오른쪽 칸
        a_paste = menu.addAction(self._kt(tr("붙여넣기"), "Ctrl+V"))
        a_paste.setEnabled(mv.can_paste_decorations() and at is not None)
        menu.group("shape")
        tip_acts, shape_acts = {}, {}
        a_more = a_reg = None
        if kind == "leader":
            sel = mv.selected_text_stroke() or {}
            m_tip = menu.sub(tr("선택 지시선 끝 모양"))
            for key, label in (("arrow", tr("뾰족한 화살표")), ("circle", tr("끝 원형")), ("plain", tr("일반 선"))):
                ta = m_tip.addAction(label); ta.setCheckable(True)
                ta.setChecked(sel.get("tip", "arrow") == key)
                tip_acts[ta] = key
        if kind == "image":
            m_chg = menu.sub(tr("선택 사진 모양 변경"))
            for key, label in (("rect", tr("사각형")), ("round", tr("둥근 사각형")), ("circle", tr("원형"))):
                ca = m_chg.addAction(self._shape_icon(key), label)
                ca.setCheckable(True)
                shape_acts[ca] = key
        a_crop = a_uncrop = None
        if kind == "image":
            # 261116-24(§4.6.11 '크롭'): Word 처럼 보이는 범위만 자르기(돌린 사진도)
            a_crop = menu.addAction(tr("크롭"))
            a_crop.setEnabled(mv.can_crop_image())
            a_uncrop = menu.addAction(tr("크롭 해제")) if mv.image_cropped() else None
        a_del = menu.addAction(self._kt({"text": tr("선택 글상자 삭제"), "leader": tr("선택 글상자 삭제"),
                                         "image": tr("선택 이미지 삭제"), "line": tr("선택 개체 삭제"),
                                         "multi": tr("고른 개체 삭제")}[kind], "Del"))
        if kind == "image":
            menu.group("tool")
            a_more = menu.addAction(tr("다른 쪽에도 넣기"))          # 261101-3(§4.6.11)
            a_reg = menu.addAction(tr("등록 이미지로 등록"))
        a_cfg = None
        if kind in ("text", "leader", "line"):
            menu.group("end")
            a_cfg = menu.addAction(tr("글쓰기 입력 설정") if kind in ("text", "leader") else tr("도형 입력 설정"))
        chosen = run_menu(menu, global_pos)
        if chosen is None:
            return
        if chosen is a_cut:
            mv.cut_decorations()
        elif chosen is a_copy:
            mv.copy_decorations()
        elif chosen is a_paste:
            mv.paste_decorations(at_norm=at)
        elif chosen in tip_acts:
            mv.set_leader_tip(tip_acts[chosen])
        elif chosen in shape_acts:
            mv.set_image_shape(shape_acts[chosen])
        elif a_crop is not None and chosen is a_crop:
            mv.start_image_crop()
        elif a_uncrop is not None and chosen is a_uncrop:
            mv.reset_image_crop()
        elif a_more is not None and chosen is a_more:
            self._stamp_to_pages(mv)
        elif a_reg is not None and chosen is a_reg:
            self._stamp_register_selected(mv)
        elif chosen is a_del:
            mv.delete_deco_selection()
        elif a_cfg is not None and chosen is a_cfg:
            self._open_line_text_settings(tab="text" if kind in ("text", "leader") else "line")

    def _add_insert_split(self, menu, text, get_shape, set_shape, do_insert, shortcut: str = ""):
        """붙여넣기 나눈 항목(260611-73 → 261107-2, 디자인 SOT §2.9.8 의 3) — 글자(클릭·Enter) = 지금 모양으로 즉시 붙이기,
        ▸(→·마우스 올림) = 모양(사각형·둥근 사각형·원형)을 골라 **그 모양으로 바로** 붙이기. 줄 아이콘은 지금 모양.
        get_shape()->key, set_shape(key), do_insert() 를 콜백으로 받는다. 붙이기는 메뉴가 닫힌 뒤(파일 대화상자 등)."""
        from viewer.widgets.ctx_menu import CtxMenu
        from PyQt6.QtGui import QActionGroup
        cur = get_shape()
        sub = CtxMenu(menu)
        grp = QActionGroup(sub)
        grp.setExclusive(True)
        a_now = QAction(text, sub)                     # 글자가 하는 일(하위에는 보이지 않는다)
        a_now.triggered.connect(lambda _=False: QTimer.singleShot(0, do_insert))
        for key, label in (("rect", tr("사각형")), ("round", tr("둥근 사각형")), ("circle", tr("원형"))):
            a = sub.addAction(self._shape_icon(key), label)
            a.setCheckable(True)
            a.setChecked(key == cur)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, k=key: (set_shape(k), QTimer.singleShot(0, do_insert)))
        wa = menu.add_split(text, sub, a_now, key=shortcut, icon=self._shape_icon(cur))
        wa.setToolTip(tr('{text} — 누르면 지금 모양으로 붙입니다(모양은 ▸ 에서 골라 바로 붙임)').format(text=text))
        wa.setProperty("ctx_paste_split", True)
        return wa

    def _shape_icon(self, kind):
        """260611-15: 붙이는 모양 아이콘(사각형/둥근사각형/원형) 그려서 생성."""
        from PyQt6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor
        from PyQt6.QtCore import QRect, Qt as _Qt
        pm = QPixmap(20, 20); pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        from viewer import theme as _theme
        # 261205-3(디자인 SOT §2.25 R5): 테두리 고정 #333333 은 다크 메뉴에 묻혔다 — 테마 따라. 메뉴를 열 때마다 만들므로 다시 칠하기는 필요 없다
        edge = "#e8e8e8" if _theme.is_dark() else "#333333"
        p.setPen(QPen(QColor(edge), 2)); p.setBrush(QColor(120, 170, 235))
        r = QRect(3, 3, 14, 14)
        if kind == "circle":
            p.drawEllipse(r)
        elif kind == "round":
            p.drawRoundedRect(r, 5, 5)
        else:
            p.drawRect(r)
        p.end()
        return QIcon(pm)

    def _cancel_draw_tools(self, then_select: bool = False) -> None:
        """260907-3(사용자 요청): 선긋기·하이라이트·글쓰기 등 **그리기 도구를 끈다**.

        도구가 켜져 있으면 본문 드래그가 그리기로 가로채여, 텍스트 복사·블럭 설정이
        되지 않고 삽입한 사진도 잡히지 않았다. 사용자가 그 기능을 고른 순간이 곧
        '그리기를 그만두겠다'는 뜻이므로 여기서 정리한다.

        `then_select=True` 면 **개체선택**으로 넘긴다 — 방금 넣은 사진을 바로 옮길 수 있게.
        """
        mv = self.main_view
        try:
            mv._commit_text_editor()      # 쓰던 글이 있으면 먼저 확정
        except Exception:
            pass
        try:
            mv.set_draw_tool(("select", None) if then_select else None)
        except Exception:
            pass
        if not then_select:
            # 260907-4: 골라 둔 사진·선까지 풀어 둔다. 남아 있으면 **다음 첫 클릭이
            #   '선택 해제' 에 쓰이고 사라져** 드래그가 시작되지 않는다.
            try:
                mv._img_selected = -1
                mv._stroke_selected = -1
                if mv._draw_overlay is not None:
                    mv._draw_overlay.update()
            except Exception:
                pass

    def _insert_image_from_file(self):
        from PyQt6.QtWidgets import QFileDialog
        start = str(self._folder) if self._folder else ""
        fn, _ = QFileDialog.getOpenFileName(
            self, tr("삽입할 이미지 선택"), start,
            tr("이미지 (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff)"))
        if fn:
            self.main_view.add_image_from_file(fn)

    def _clear_workspace(self, keep_panes: bool = False):
        """v1.6.0 G3: 새 폴더 로드 전 메인/검색결과 비우기.
        260618-21: keep_panes=True 면 두 뷰어 창과 썸네일을 **보존**(2단에서 다른 폴더를 열어도
        기존 창이 닫히지 않게) — 검색 결과만 비운다.
        """
        try:
            if not keep_panes:
                # 메인 뷰어 — 260606-8: 두 창 모두 비움
                # 261203-7(텍스트 창 SOT §2.3): 손으로 닫지 않고 `close_document` 한 길로 — 빈 화면 안내·`documentClosed`
                #   (→ 오른쪽 창 비우기)가 함께 온다. 종전에는 문서만 닫아 텍스트 창·단어장에 앞 폴더 글이 남았다.
                for mv in self._mv:
                    mv.close_document()
                # 페이지 썸네일 — 260616-21: 리스트만 비우면 '동일 파일' 가드로 재채움이 안 됨 → 상태도 초기화.
                self.page_thumbs.clear_document()      # 260901: 초기화 로직 일원화
                self._current_main = None
            # 검색 결과(폴더 바뀌면 항상 초기화)
            self.search_results.set_results("", [])
            self._last_results = []
            self._within_base = None                 # 261204-34(검색창 SOT §9.3): 결과 내 검색의 바탕도
        except Exception:
            pass

    def open_folder(self, folder: Path, pane: int = None):
        """260618-22: 폴더를 활성 창(2단)에 연다. 우측(pane 1)이면 하단 책갈피에 로드(좌측·패널 보존),
        좌측(pane 0)이면 기존처럼 상단 책갈피·워크스페이스 갱신."""
        folder = Path(folder)
        if pane is None:
            pane = self._active_pane if getattr(self, "_split_on", False) else 0
        if not (pane == 1 and getattr(self, "_split_on", False)) and not self._leave_edit_guard():
            return False                              # 261211-214(§4.7.33): 저장 안 한 편집 — [계속 편집]
        if pane == 1 and getattr(self, "_split_on", False) and not self._leave_right_guard():
            return False                              # 261211-225: 아래 책갈피창의 저장 안 한 고침
        self._cancel_active_indexing()
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
        try:
            if pane == 1 and getattr(self, "_split_on", False):
                # 우측 창에 폴더 열기 — 좌측 창·상단 책갈피 보존, 하단에 로드
                self._set_active_pane(1)
                self._set_pane_folder(1, folder)      # 하단 트리 로드 + 표시 + 제목
                self.status.showMessage(tr('우측 폴더 로드: {folder}').format(folder=folder), 2500)
                self._touch_recent_folder(str(folder))
                rfolder = folder
            else:
                self._clear_workspace(keep_panes=getattr(self, "_split_on", False))
                self._hyperlinks = None
                self._page_meta = None
                self._set_pane_folder(0, folder)      # 좌측/상단 트리 + 제목
                self.status.showMessage(tr('폴더 로드: {folder}').format(folder=folder))
                order_map = self._build_bookmark_order(folder / "bookmarks.json")
                self.search_results.set_bookmark_order(order_map)
                self._refresh_search_scope()
                self._touch_recent_folder(str(folder))
                rfolder = folder
        finally:
            QApplication.restoreOverrideCursor()
        try:
            self._cancel_active_indexing()
            worker = IndexWorker(self._db_path, rfolder)
            worker.progress.connect(self._on_index_progress)
            worker.finished.connect(self._on_index_finished)
            worker.error.connect(lambda e: self.status.showMessage(tr('인덱싱 오류: {e}').format(e=e)))
            self._start_index_worker(worker)
        except Exception:
            pass

    @staticmethod
    def _norm_path(p) -> str:
        """260616-3: 경로 비교용 정규화. 260628: 표준 `pathutil.norm_key` 위임(SOT §7.0)."""
        from viewer.pathutil import norm_key
        return norm_key(p)

    def _on_view_mode_changed(self, is_folder: bool, path: str) -> None:
        """260825: 책갈피창 파일↔폴더 모드 전환 시 검색 범위·인덱싱·제목 갱신.

        - 폴더 모드: 그 폴더 전체를 검색 범위로 확장하고 폴더를 인덱싱(폴더 전체 검색).
        - 파일 모드: 그 파일만 검색 범위·인덱싱.
        """
        try:
            p = Path(path)
            if is_folder:
                self._folder = p
                try:
                    order_map = self._build_bookmark_order(p / "bookmarks.json")
                    self.search_results.set_bookmark_order(order_map)
                except Exception:
                    pass
                self._refresh_search_scope()          # 트리=폴더 → 범위 확장
                try:
                    self._cancel_active_indexing()
                    worker = IndexWorker(self._db_path, p)
                    worker.progress.connect(self._on_index_progress)
                    worker.finished.connect(self._on_index_finished)
                    worker.error.connect(
                        lambda e: self.status.showMessage(tr('인덱싱 오류: {e}').format(e=e)))
                    self._start_index_worker(worker)
                except Exception:
                    pass
            else:
                self._folder = p.parent
                self._refresh_search_scope()          # 트리=단일 → 그 파일만
                try:
                    self._cancel_active_indexing()
                    worker = IndexWorker(self._db_path, p.parent, single_file=p)
                    worker.error.connect(lambda e: None)
                    self._start_index_worker(worker)
                except Exception:
                    pass
            self._update_title()
        except Exception:
            pass

    def _startup_index_check(self) -> None:
        """260825: 시작 시 검색 색인이 비어 있으면(구 파괴적 마이그레이션 잔재) 재인덱싱.
        색인이 이미 채워져 있으면(정상) 아무 것도 하지 않음 — 불필요한 재인덱싱 회피."""
        # 260906-6(응답성 SOT §4 ⑤): 이 점검은 시작 1.2초 뒤 = **폴더 인덱싱이 한창일 때**
        #   메인 스레드에서 돌던 조회다. 인덱싱이 도는 동안에는 뒤로 미룬다 — 급한 일이
        #   아니고(색인이 비었을 때만 쓸모 있다), 잠금을 두고 UI 가 기다릴 이유가 없다.
        if getattr(self, "_index_workers", None):
            QTimer.singleShot(5000, self._startup_index_check)
            return
        try:
            from viewer.indexer import PdfIndex
            ix = PdfIndex(self._db_path, busy_ms=PdfIndex.BUSY_MS_UI)
            try:
                empty = ix.is_empty()      # 261016-8: count(*) 는 색인 전체를 읽어 설치 직후 6.9초 섰다(응답성 SOT §4)
            finally:
                ix.close()
            if not empty or not self._folder:
                return
            # 파일 모드면 그 파일만, 폴더 모드면 폴더 전체 재인덱싱
            file_mode = bool(getattr(self.bookmark_tree, "_is_file_mode", lambda: False)())
            if file_mode:
                cur = self.main_view.current_file() if self.main_view else None
                if cur and str(cur).lower().endswith(".pdf"):
                    w = IndexWorker(self._db_path, Path(cur).parent, single_file=Path(cur))
                    w.error.connect(lambda e: None)
                    self._start_index_worker(w)
            else:
                w = IndexWorker(self._db_path, self._folder)
                w.progress.connect(self._on_index_progress)
                w.finished.connect(self._on_index_finished)
                w.error.connect(lambda e: self.status.showMessage(tr('인덱싱 오류: {e}').format(e=e)))
                self._start_index_worker(w)
        except Exception:
            pass

    def _refresh_search_scope(self) -> None:
        """260616-3: 검색 범위를 현재 책갈피 트리에 표시된 파일들로 한정.
        파일이 없으면 None(전체 인덱스 검색)."""
        try:
            paths = self.bookmark_tree.all_file_paths()
        except Exception:
            paths = []
        self._search_scope = {self._norm_path(p) for p in paths} if paths else None

    def _build_bookmark_order(self, json_path: Path) -> dict:
        if not json_path.exists():
            return {}
        try:     # 261115-20(책갈피창·저장 SOT §4.7.25): 새 분할기 형식(큰 version)은 쓰지 않는다 — 읽기 한 곳
            from viewer.widgets.bookmark_tree import read_bookmarks_json
            data = read_bookmarks_json(json_path)
        except Exception:
            return {}
        order: dict = {}
        idx = [0]

        def walk(nodes, base: Path):
            for n in nodes:
                f = n.get("file")
                if f:
                    full = str((base / f).resolve())
                    if full not in order:
                        order[full] = idx[0]
                        idx[0] += 1
                walk(n.get("children", []), base)

        walk(data.get("bookmarks", []), json_path.parent)
        return order

    def _touch_recent_folder(self, path_str: str):
        if path_str in self._recent_folders:
            self._recent_folders.remove(path_str)
        self._recent_folders.insert(0, path_str)
        self._recent_folders = self._recent_folders[: self.MAX_RECENT_FOLDERS]
        self._refresh_recent_menu()

    @staticmethod
    def _clear_menu_later(m) -> None:
        """261130-8(응답성 SOT §6·§9.2): 다시 짓는 메뉴의 옛 항목을 떼고 **늦춰** 지운다.
        `QMenu.clear()` 는 메뉴가 가진 항목만, 그것도 바로 지운다 — 창을 부모로 둔 항목은 남아 파일을 열 때마다 쌓였고(오래 켜 두면
        메모리 상한이 오름), 바로 지우면 누른 항목의 triggered 안에서 다시 지을 때 보내는 쪽이 사라진다. 그래서 떼고 deleteLater."""
        for a in m.actions():
            m.removeAction(a)
            if a.parent() is m:
                a.deleteLater()

    def _refresh_recent_menu(self):
        self._clear_menu_later(self.menu_recent)          # 261130-8: 항목의 부모는 메뉴
        if not self._recent_folders:
            a = QAction(tr("(최근 폴더 없음)"), self.menu_recent)
            a.setEnabled(False)
            self.menu_recent.addAction(a)
            return
        for p in self._recent_folders:
            act = QAction(p, self.menu_recent)
            act.triggered.connect(lambda _checked=False, pp=p: self.open_folder(Path(pp)))
            self.menu_recent.addAction(act)

    def _touch_recent_files(self, paths):
        """261008-11: 연 PDF 를 최근 파일 맨 위로(여러 개면 첫 파일이 맨 위). 같은 파일은 한 번만."""
        from viewer.pathutil import norm_key
        new = [str(p) for p in paths]
        keys = {norm_key(p) for p in new}
        rest = [p for p in self._recent_files if norm_key(p) not in keys]
        self._recent_files = (new + rest)[: self.MAX_RECENT_FILES]
        self._refresh_recent_files_menu()

    def _refresh_recent_files_menu(self):
        m = getattr(self, "menu_recent_files", None)
        if m is None:
            return
        self._clear_menu_later(m)          # 261130-8: 항목의 부모는 메뉴(창이면 열 때마다 남았다)
        if not self._recent_files:
            a = QAction(tr("(최근 파일 없음)"), m)
            a.setEnabled(False)
            m.addAction(a)
            return
        for p in self._recent_files:
            act = QAction(p, m)
            act.triggered.connect(lambda _checked=False, pp=p: self._open_recent_file(pp))
            m.addAction(act)

    def _open_recent_file(self, path_str: str):
        """없어진 파일이면 목록에서 빼고 알린다(남겨 두면 누를 때마다 실패한다)."""
        if not Path(path_str).is_file():
            self._recent_files = [p for p in self._recent_files if p != path_str]
            self._refresh_recent_files_menu()
            self.status.showMessage(tr('파일이 없어 최근 파일에서 뺐습니다: {path_str}').format(path_str=path_str), 5000)
            return
        if getattr(self, "_photo_mode", False) and self._is_pix_path(path_str):   # 261211-103: 동영상도
            self._photo_open_file(path_str)        # 261104-2(사진 보기 SOT 4.7): 사진 모드의 최근 파일
            return
        self.open_pdf(Path(path_str))

    def _close_probe_idx(self):
        """목록 조사용으로 열어 둔 색인 연결을 닫는다(손상 복구·재구축 전에)."""
        idx = getattr(self, "_probe_idx", None)
        self._probe_idx = None
        if idx is not None:
            try:
                idx.close()
            except Exception:
                pass

    def _on_index_db_error(self, e) -> None:
        """261009-14: 색인 작업·검색 오류 중 **손상**이면 스스로 복구한다 — 종전에는 상태줄에 영어 오류만
        잠깐 남고 검색이 계속 비었다. 표식을 남기고(다음 연결이 새로 만든다) 재구축을 건다. 한 번만."""
        from viewer import dbutil
        from viewer.indexer import PdfIndex
        if not dbutil.is_corrupt_error(Exception(str(e))) or getattr(self, "_index_recovering", False):
            return
        # 파일을 못 지우는 상황에서 '오류 → 복구 → 오류' 가 되풀이되지 않게 실행당 두 번까지
        self._index_recover_count = getattr(self, "_index_recover_count", 0) + 1
        if self._index_recover_count > 2:
            self.status.showMessage(tr("검색 색인을 고치지 못했습니다. PolyPinax 를 다시 시작한 뒤 '도구 → 인덱스' 로 다시 만들어 주세요."), 15000)
            return
        self._index_recovering = True
        self.status.showMessage(tr("검색 색인이 손상되어 새로 만듭니다. 끝나면 다시 검색해 주세요."), 10000)
        self._close_probe_idx()
        self._cancel_active_indexing()
        PdfIndex.mark_corrupt(self._db_path, str(e)[:200])     # 261025-7: 까닭을 error.log 에
        QTimer.singleShot(300, lambda: self.action_reindex(verify=False))

    def _cancel_active_indexing(self):
        """260611-89: 진행 중인 모든 인덱싱 작업에 중단 요청(폴더/파일 전환 시)."""
        for w in list(self._index_workers):
            try:
                w.request_cancel()
            except Exception:
                pass
        self._index_workers = []
        self._close_indexing_dialog()                 # 260902-6
        if "index" in (getattr(self, "_jobs", None) or {}):
            self.job_done("index")                    # 261105-25: 작업 창에서도 내린다

    def _start_index_worker(self, worker):
        """260611-89: 이전 인덱싱을 취소하고 새 인덱싱 시작(겹치지 않게)."""
        if getattr(self, "_photo_mode", False):
            # 261104-3(사진 보기 SOT 4.23, 사용자 지시 '사진 모드에서 PDF 를 인덱싱하고 있어'): 사진 모드에서는 PDF 색인을 걸지 않는다 —
            #   PDF 모드로 돌아오면 그 폴더를 다시 건다(`_photo_resume_index`). 모든 색인 시작이 여기를 지난다
            self._photo_index_skipped = True
            self._photo_index_start()                 # 261104-4(사진 보기 SOT 4.24, D19): 대신 사진 정보 색인
            return
        self._cancel_active_indexing()
        self._index_workers.append(worker)
        lw = (self.__dict__.get("_light") or {}).get("worker")
        if lw is not None:
            lw.request_cancel()
        self._light = {"t": 0.0, "n": 0, "done": set(), "backup": False, "worker": lw, "pending": False}   # 261114-4: 색인 회차마다
        # 261105-25(응답성 SOT §4.6, 사용자 결정): 폴더·여러 파일 색인은 작업 창에 — [중단] 하면 다음에 폴더를 열 때
        #   남은 파일부터(`needs_reindex`). 파일 하나 색인은 짧아 올리지 않는다(진행 창도 없다)
        if getattr(worker, "single_file", None) is None:
            what = Path(worker.folder).name if getattr(worker, "folder", None) else tr("파일 {n}개").format(
                n=len(getattr(worker, "files", None) or []))
            self.job_add("index", tr("인덱싱 — {what}").format(what=what),
                         lambda w=worker: self._index_stop_user(w))

        def _done(w=worker):
            if getattr(w, "single_file", None) is None and w in self._index_workers:
                self._index_user_stopped = False      # 종료 처리기(`_on_index_finished`)가 이미 읽었다 — 다음 색인에 남지 않게
                if "index" in self._jobs:
                    self.job_done("index")
            if w in self._index_workers:
                self._index_workers.remove(w)
                # 261012-13: 색인 중에 미뤄 둔 파일(이름 변경·이동)을 이제 한 작업으로
                pend = [p for p in dict.fromkeys(getattr(self, "_index_after", []) or []) if Path(p).exists()]
                self._index_after = []
                if len(pend) == 1 and not self._index_workers:
                    self._index_single_file(Path(pend[0]))        # 하나면 창 없이(검색 SOT §4.4)
                elif pend and not self._index_workers:
                    self._index_files(pend)
        worker.finished.connect(_done)
        worker.error.connect(self._on_index_db_error)  # 261009-14: 색인 손상이면 스스로 복구
        self._attach_indexing_dialog(worker)          # 260902-6: 폴더 인덱싱 진행 창
        run_in_thread(worker, self._thread_keep)

    def _bizcard_follow(self, pairs):
        """명함 SOT §5.7·명함찾기 SOT §5.9(P4): 이름 바꾸기·옮기기 뒤 명함 DB 의 앞면·뒷면·원천 경로를 새 경로로 — 배경 스레드.
        명함 DB 가 없으면(명함 기능을 안 쓰는 PC) 아무것도 안 한다. 끝나면 `_bizcard_follow_done` 을 센다(검사)."""
        if not pairs or getattr(self, "_bizcard_no_follow", False):      # 명함 창이 명함 DB 를 스스로 고치는 옮김(261211-235)
            return
        try:
            from viewer.bizcard.store import db_path
            if not db_path().exists():
                return
        except Exception:
            return
        import threading
        # 261211-234: 옮긴 차례대로 한 일꾼이 — 파일마다 스레드를 띄우면 옮기자마자 되돌린 파일의 경로가 거꾸로 남을 수 있었다
        lock = self.__dict__.setdefault("_bizcard_follow_lock", threading.Lock())
        with lock:
            q = self.__dict__.setdefault("_bizcard_follow_q", [])
            q.append({"pairs": pairs})
            if getattr(self, "_bizcard_follow_on", False):
                return
            self._bizcard_follow_on = True

        def _job():
            while True:
                with lock:
                    if not q:
                        self._bizcard_follow_on = False
                        return
                    cur = self._bizcard_follow_cur = q.pop(0)
                try:
                    from viewer.bizcard.store import BizcardStore
                    from viewer.bizcard import people
                    from viewer.dbutil import write_tx
                    st = BizcardStore()
                    try:
                        with write_tx(st.con):           # 잠금을 잡은 뒤에 본다 — 그 사이 그만두라고 했으면(`_bizcard_unfollow`) 쓰지 않는다
                            people.relocate_cards(st, cur["pairs"])
                    finally:
                        st.close()
                except Exception as e:                       # 명함 경로는 싣지 않는다(§2.1)
                    from viewer import settings_store   # 261201-31(마스터 §13): print 대신 error.log 한 줄 — 경로는 싣지 않는다
                    settings_store._log_error("[bizcard] follow failed: %s" % type(e).__name__)
                self._bizcard_follow_done = getattr(self, "_bizcard_follow_done", 0) + 1
        threading.Thread(target=_job, daemon=True, name="bizcard-follow").start()

    def _bizcard_unfollow(self, moves):
        """줄 선(또는 막 시작한) 따라가기에서 이 옮김들을 뺀다 — 명함 창이 옮긴 것을 되돌리고 명단을 통째로 되쓸 때(명함찾기 SOT §5.32, 261211-247).
        이미 쓰는 중이면 그 쓰기가 먼저 끝나고 되쓰기가 뒤에 온다(같은 DB 의 쓰기 잠금)."""
        lock = self.__dict__.get("_bizcard_follow_lock")
        if lock is None:
            return
        gone = {(os.path.normcase(str(a)), os.path.normcase(str(b))) for a, b in moves}
        with lock:
            for it in list(self.__dict__.get("_bizcard_follow_q", ())) + [self.__dict__.get("_bizcard_follow_cur") or {"pairs": []}]:
                it["pairs"] = [p for p in it["pairs"] if (os.path.normcase(str(p[0])), os.path.normcase(str(p[1]))) not in gone]

    # ── 명함 프로그램 (명함 SOT §5.27, D32) ──
    def _bizcard_btn_init(self):
        """탭 줄 왼쪽 칸 [지금 모드][다른 모드][노트] 다음에 명함 아이콘(261211-95). 명함 모드(사용 체크 + 명함 폴더, 261211-94)가 아니면 숨김(_gate_api_dependent_ui)."""
        from PyQt6.QtWidgets import QToolButton
        from PyQt6.QtCore import QSize
        from viewer.photo_controller import MODE_ICON_PX
        lay = self._ribbon.left_fill.layout() if getattr(self, "_ribbon", None) is not None else None
        if lay is None:
            return
        b = QToolButton(self._ribbon.left_fill)
        b.setObjectName("bizcardApp")
        b.setAutoRaise(True)
        b.setIconSize(QSize(MODE_ICON_PX, MODE_ICON_PX))
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        from viewer.bizcard.standalone import APP_TITLE
        tip = tr("{name} — 명함찾기를 따로 띄웁니다").format(name=APP_TITLE)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.clicked.connect(lambda _c=False: self._bizcard_launch())
        anchor = getattr(self, "_photo_other_btn", None) or getattr(self, "_photo_btn", None)   # 261211-95: 다른 모드 아이콘 뒤
        i = lay.indexOf(anchor) if anchor is not None else -1
        lay.insertWidget(i + 1 if i >= 0 else 0, b)
        self._bizcard_btn = b
        self._bizcard_refresh_icon()

    def _bizcard_refresh_icon(self, dark=None):
        b = getattr(self, "_bizcard_btn", None)
        if b is not None:
            from viewer.widgets.icons import bizcard_icon
            from viewer.photo_controller import MODE_ICON_PX
            b.setIcon(bizcard_icon(dark, MODE_ICON_PX))

    def _bizcard_launch(self):
        """명함 아이콘 — 명함 프로그램을 별도 프로세스로(`main.py --bizcard`). 이미 떠 있으면 그 창이 앞으로."""
        from viewer.bizcard import standalone
        self._bizcard_proc = standalone.launch()
        if self._bizcard_proc is None:
            from viewer.bizcard.standalone import APP_TITLE
            QMessageBox.warning(self, APP_TITLE, tr("명함 프로그램을 띄우지 못했습니다."))

    def _bizcard_on(self) -> bool:
        """261211-94(명함 SOT §5.27 '사용 체크'): 환경설정 `PolyCardex :: 주소록` 사용 체크(`picture.bizcard_on`, 없으면 명함 폴더가 있을 때 켬)."""
        from viewer.settings_store import bizcard_enabled
        return bizcard_enabled(self._prefs.get("picture"))

    def _bizcard_mode_on(self) -> bool:
        """명함 모드 — 사용 체크가 켜지고(261211-94) 환경설정 명함 폴더가 정해짐(본 화면 명함 아이콘이 보이는 조건과 같음, 명함 SOT §5.33·§5.27)."""
        pic = self._prefs.get("picture") if isinstance(self._prefs.get("picture"), dict) else {}
        return self._bizcard_on() and bool(str(pic.get("bizcard_folder") or "").strip())

    def _bizcard_add_files(self, paths, card: bool = False):
        """우클릭 '주소록에 사진 추가'·card=True '새 명함 추가'(명함 SOT §5.33, 261205-12·261207-32·261207-37) — 고른 파일·폴더 경로를
        PolyCardex 로 넘긴다(펼치기·복사는 그쪽 배경)."""
        from viewer.bizcard import standalone
        paths = [str(p) for p in paths or [] if p]
        if not paths:
            return None
        proc = (standalone.send_card if card else standalone.send_add)(paths)
        if proc is None:
            QMessageBox.warning(self, standalone.APP_TITLE, tr("명함 프로그램을 띄우지 못했습니다."))
        return proc

    def _bizcard_mail_on(self) -> bool:
        """'이메일 보내기' 줄을 보일 때(명함 SOT §5.34) — 명함 모드이고 구글 계정이 연결됨(토큰 파일이 있는지만, 네트워크 없음)."""
        if not self._bizcard_mode_on():
            return False
        try:
            from viewer.bizcard import gsync_auth
            return gsync_auth.connected()
        except Exception:
            return False

    def _bizcard_mail_files(self, paths):
        """우클릭 '이메일 보내기'(명함 SOT §5.34, 261205-13) — 고른 파일 경로를 PolyCardex 로 넘긴다(받는 사람 고르기·보내기는 그쪽)."""
        from viewer.bizcard import standalone
        paths = [str(p) for p in paths or [] if p]
        if not paths:
            return None
        proc = standalone.send_mail(paths)
        if proc is None:
            QMessageBox.warning(self, standalone.APP_TITLE, tr("명함 프로그램을 띄우지 못했습니다."))
        return proc

    def _action_bizcard_find(self):
        """명함찾기 SOT §5.9(P4): 명함찾기 창 — 하나만(다시 누르면 앞으로)."""
        old = getattr(self, "_bizcard_find_dlg", None)
        try:
            from PyQt6 import sip
            if old is not None and not sip.isdeleted(old) and old.isVisible():
                if old.isMinimized():
                    old.showNormal()
                old.raise_()
                old.activateWindow()
                return
        except Exception:
            pass
        from viewer.widgets.bizcard_find_dialog import BizcardFindDialog
        dlg = BizcardFindDialog(self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._bizcard_find_dlg = dlg
        dlg.show()

    def _action_bizcard_import(self, folder=None, only=None):
        """261117-8(명함 SOT §5.10): 명함 OCR 관리(261117-9 — 종전 '명함 들이기') — 확인 표 창. 대상은 준 폴더, 없으면 열린 폴더(D11)."""
        if not folder:                                # 261117-10(§5.12, 사용자 결정 '지정 폴더 우선')
            pic = self._prefs.get("picture") if isinstance(self._prefs.get("picture"), dict) else {}
            bz = str(pic.get("bizcard_folder") or "")
            folder = bz if bz and os.path.isdir(bz) else self._folder
        if not folder or not os.path.isdir(str(folder)):
            QMessageBox.information(self, tr("명함 OCR 관리"), tr("먼저 명함 그림이 있는 폴더를 여세요."))
            return
        from viewer.widgets.bizcard_import_dialog import BizcardImportDialog
        old = getattr(self, "_bizcard_dlg", None)          # 261117-13(사용자 보고 '명함 읽기가 2개'): 창은 하나
        try:
            from PyQt6 import sip
            alive = old is not None and not sip.isdeleted(old) and old.isVisible()
        except Exception:
            alive = False
        if alive:
            if os.path.normcase(os.path.abspath(str(old._folder))) == os.path.normcase(os.path.abspath(str(folder))):
                if old.isMinimized():
                    old.showNormal()
                old.raise_()
                old.activateWindow()
                return
            old.close()                                   # 다른 폴더면 앞 창을 닫고(읽기는 멈춤 — 읽은 것은 캐시에) 새로
        dlg = BizcardImportDialog(folder, self, only=only)   # only = [명함 사진으로 입력] 으로 들인 사진만(261129-7)
        self._bizcard_dlg = dlg                      # 검사가 찾는다
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.show()

    def _bizcard_relocate(self, src, dst, parent=None):
        """261117-10(명함 SOT §5.12, 사용자 결정 '폴더 통째'): 명함 폴더를 새 자리로 — 파일 옮김·명함 DB 경로는 배경,
        해시태그·색인·보던 파일은 메인에서 한 길(`TagStore.rehome`·`filesRelocated`). 반환 = 새 폴더 또는 None."""
        from pathlib import Path as _P
        from viewer.bizcard import relocate as RL
        par = parent or self
        dst = str(_P(dst) / _P(src).name) if os.path.isdir(dst) and os.listdir(dst) else str(dst)
        try:
            rels = RL.check(src, dst)
            n = len(rels)
        except RL.RelocateError as e:
            msg = {"same": tr("같은 폴더입니다."), "inside": tr("새 폴더가 지금 명함 폴더 안에 있습니다."),
                   "missing": tr("지금의 명함 폴더가 없습니다."),
                   "exists": tr("새 자리에 같은 이름의 파일이 있어 옮기지 않았습니다 — 아무것도 바꾸지 않았습니다.")}.get(str(e), str(e))
            QMessageBox.warning(par, tr("명함 폴더 이전"), msg)
            return None
        from viewer import icloud_photos                      # 261211-230(명함 SOT §5.12): iCloud 사진 폴더 밖으로 나가면 경고(기본 취소)
        ask = tr("명함 폴더의 파일 {n}개를 옮깁니다.\n{src}\n→ {dst}").format(n=n, src=src, dst=dst)
        cloud = icloud_photos.leaving([os.path.join(str(src), str(r)) for r in rels], dst)
        if cloud:
            qb = QMessageBox(QMessageBox.Icon.Warning, tr("명함 폴더 이전"), ask + "\n\n" + icloud_photos.move_text(len(cloud), n, copy=False), parent=par)
            qb.setObjectName("icloudMoveAsk")
            qb.setTextFormat(Qt.TextFormat.PlainText)
            b_go = qb.addButton(tr("옮기기"), QMessageBox.ButtonRole.DestructiveRole)
            b_no = qb.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
            qb.setDefaultButton(b_no)
            qb.setEscapeButton(b_no)
            from viewer.modal_util import run_modal
            run_modal(qb)
            if qb.clickedButton() is not b_go:
                return None
        elif QMessageBox.question(par, tr("명함 폴더 이전"), ask) != QMessageBox.StandardButton.Yes:
            return None
        box = {"pairs": []}

        def job(progress):
            from viewer.bizcard.store import BizcardStore
            box["pairs"] = RL.move_folder(src, dst, lambda d, t: progress(d, t, tr("명함 옮기는 중")),
                                          mover=icloud_photos.move_out if cloud else None)
            st = BizcardStore()
            try:
                RL.relocate_db(st, src, dst)
            finally:
                st.close()
            from viewer.bizcard import movelog
            from viewer.bizcard.store import db_path
            try:                                                 # 병합 되돌리기 기록·백업도 새 폴더로(261211-247)
                movelog.relocate(db_path(), src, dst)
            except Exception:                                    # noqa: BLE001 — 옛 경로로 되돌리느니 되돌리기를 없앤다
                movelog.forget(db_path())
        res = self._run_merge_job(job, tr("명함 폴더 이전"))
        pairs = box["pairs"]
        if pairs:
            # 앱 상태는 책갈피창의 파일 옮기기와 같은 길(§4.7.14) — 태그 승계 `_after_move` → `filesRelocated` → 목록 다시 읽기
            bt = self.bookmark_tree
            store = getattr(bt, "_tags", None)
            ctx = store.bulk() if store is not None else None
            if ctx is not None:
                ctx.__enter__()
            try:
                for o, nw in pairs:
                    bt._after_move(_P(o), _P(nw))
            finally:
                if ctx is not None:
                    ctx.__exit__(None, None, None)
            pic = self._prefs.get("picture") if isinstance(self._prefs.get("picture"), dict) else {}
            pic["bizcard_folder"] = dst
            self._prefs["picture"] = pic
            self._save_settings_now()
            try:
                bt.folderRelocated.emit(str(src), str(dst))            # 261211-204: 폴더 자리를 기억하는 것(타이틀 세미나 폴더)
                bt.filesRelocated.emit([[o, nw] for o, nw in pairs])   # 색인·보던 파일(§4.7.14 한 길)
                bt._sync_after_transfer(_P(dst))
            except Exception:
                pass
            QMessageBox.information(par, tr("명함 폴더 이전"), tr("파일 {n}개를 옮겼습니다.\n{dst}").format(n=len(pairs), dst=dst))
            return dst
        if not res.get("ok"):
            QMessageBox.warning(par, tr("명함 폴더 이전"), tr("옮기지 못했습니다."))
        return None

    def action_reindex(self, verify: bool = True):
        """'도구 → 인덱스 재구축'. 261009-14(응답성 SOT §4 ⑤): 같은 DB 에 다시 넣기만 하면 **손상된 색인은
        고쳐지지 않았다**(설치본 실측) — 워커가 무결성을 보고 깨졌으면 새로 만든다. UI 가 쥔 연결을 먼저 놓는다
        (Windows 는 열린 파일을 지우지 못한다)."""
        if not self._folder:
            return
        self._close_probe_idx()
        self.status.showMessage(tr("인덱싱 준비..."))
        worker = IndexWorker(self._db_path, self._folder, verify=verify)
        worker.progress.connect(self._on_index_progress)
        worker.finished.connect(self._on_index_finished)
        worker.error.connect(lambda e: self.status.showMessage(tr('인덱싱 오류: {e}').format(e=e)))
        self._start_index_worker(worker)

    def _on_index_progress(self, done, total, name):
        if total > 0:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
        try:
            self._light_tag_tick(int(done))           # 261114-4(태그 SOT §8.2): 50개(또는 10초)마다 종류·속성
        except Exception:
            pass
        self.status.showMessage(tr('인덱싱 {done}/{total} - {name}').format(done=done, total=total, name=name))

    def _index_stop_user(self, worker):
        """261105-25: 작업 창 [중단] — 다음 파일 경계에서 멈춘다. 끝낸 파일은 색인에 남는다."""
        self._index_user_stopped = True
        worker.request_cancel()

    def _on_index_finished(self):
        self._index_recovering = False
        # 260908-5: 인덱싱 때문에 미뤄 둔 표 인식을 이제 마저 한다(응답성 SOT §4 ①). 261201-36: 중단이어도 —
        #   종전에는 아래 중단 분기가 먼저 돌아가 지금 쪽이 쪽을 넘길 때까지 표 없이 남았다(텍스트 창 SOT §3.0 규칙 5).
        if getattr(self, "_text_tables_deferred", False):
            self._text_tables_deferred = False
            try:
                QTimer.singleShot(600, self._reload_text_panel)
            except Exception:
                pass
        self._pres_side_after_index()        # 261205-32(점검 M7): 발표 우측 패널도 색인 중 받은 쪽을 다시
        if getattr(self, "_index_user_stopped", False):
            # 261105-25(응답성 SOT §4.6): 사용자가 중단 — '완료' 라 하지 않고, 이어지는 태그 계산도 걸지 않는다
            self._index_user_stopped = False
            self.status.showMessage(tr("인덱싱 중단 — 다음에 폴더를 열면 남은 파일부터 이어서 색인합니다."), 8000)
            return
        self.status.showMessage(tr("인덱싱 완료"), 3000)
        # 260829 P2(태그 SOT §8.2): 인덱싱 직후 자동 부여 — 본문이 index.db 에 막
        # 들어간 시점이라 추가 I/O 가 없다. 실패해도 인덱싱 결과에는 영향 없음.
        try:
            QTimer.singleShot(400, self._start_autotag_scan)
        except Exception:
            pass

    # ── 태그 자동 부여 파이프라인 (260829 P2 — 태그 SOT §8.2·§8.5) ─────────
    def _start_autotag_scan(self, force: bool = False, only=None, on_done=None):
        """전 파일 태그·연도 계산 워커 시작. force=메뉴 '전체 태그 자동 부여'(§3.5-C).
        261205-5(태그 SOT §8.7): `only` = 결과를 쓸 파일('해시태그 수정' [태그 자동 부여] — 계산 통계는 목록 전체),
        `on_done(ok, msg)` = 끝나면(적용 뒤) 부른다. 이미 계산이 돌면 시작하지 않고 on_done(False, 까닭)."""
        if only is not None and getattr(self, "_autotag_worker", None) is not None:
            if on_done is not None:
                on_done(False, tr("태그 계산 중 — 끝난 뒤 다시 누르세요"))
            return False
        if not self.__dict__.get("_pdf_auto_migrated"):
            self._pdf_auto_migrated = True              # 261113-10(태그 SOT §5.8 의 6): 첫 태그 계산 전에 한 번 정리
            try:
                from viewer import tag_rules as _trm
                _trm.migrate_if_needed(self)
            except Exception:
                pass
        if not self._prefs.get("auto_tag_enabled", True) and not force:
            return                                    # §3.5 각주 — 끄면 제안만(다이얼로그)
        # 260906-8(응답성 SOT §4 ① '한 번에 하나만'): 태그 계산도 색인에 없는 파일에서는
        #   fitz 로 폴백해 파일을 연다. 인덱싱·목록 조사가 도는 동안에는 뒤로 미룬다 —
        #   둘이 겹치면 메인이 받는 GIL 조각이 반으로 줄어 창이 '응답 없음' 이 된다.
        if getattr(self, "_index_workers", None) or getattr(self, "_probe_busy", False):
            QTimer.singleShot(3000, lambda: self._start_autotag_scan(force, only, on_done))
            return True
        if getattr(self, "_autotag_worker", None) is not None:
            # 260830 최종검토: 실행 중 새 요청(폴더 전환 등)은 버리지 않고 재큐잉 —
            # 끝나면 한 번 다시 돈다(새 폴더가 스캔에서 빠지는 틈 방지).
            self._autotag_rescan = True
            return
        store = getattr(self.bookmark_tree, "_tags", None)
        try:
            paths = [p for p in self.bookmark_tree.all_file_paths()
                     if str(p).lower().endswith(".pdf")]
        except Exception:
            paths = []
        only_keys = None
        if only is not None:                          # 261205-5: 대상 파일도 계산에 든다(목록 밖이어도)
            only = [str(p) for p in only if str(p).lower().endswith(".pdf")]
            only_keys = {os.path.normcase(p) for p in only}
            have = {os.path.normcase(str(p)) for p in paths}
            paths = list(paths) + [p for p in only if os.path.normcase(p) not in have]
        if store is None or not paths or (only is not None and not only):
            if on_done is not None:
                on_done(False, tr("자동 부여할 PDF 가 없습니다"))
            return False
        # 스냅샷(워커는 store 를 만지지 않는다 — 스레드 경합 회피)
        tagged = {}
        fp_missing = set()
        for p in paths:
            k = store._key(p)
            v = store._data.get(k)
            if v is None:
                continue
            for t in store.get_manual(p):             # 프로파일 학습은 수동 태그만(§3.1 시범 표본 과적합 방지 완화)
                tagged.setdefault(t, []).append(str(p))
            if isinstance(v, dict) and not v.get("fp"):
                fp_missing.add(k)
        from datetime import date
        from viewer.auto_tag import load_rules
        from viewer.workers import AutoTagWorker, run_in_thread
        kw_skip = {store._key(p) for p in paths if store.kw_edited(p)}  # §9.1
        w = AutoTagWorker(self._db_path, paths, tagged,
                          known_tags=store.all_tags("pdf", self._tag_card_dir()),          # 261205-5: PDF 기록의 태그만(§8.7 출처)
                          rules=load_rules(),
                          today_year=date.today().year,
                          store_keys=set(store._data.keys()),
                          fp_missing_keys=fp_missing, kw_skip_keys=kw_skip,
                          force=force, store_hash=self._autotag_store_hash(store, paths),   # 261114-4(태그 SOT §8.2)
                          priority=list(only) if only is not None else self._autotag_priority())   # 261114-13
        w.only_keys = only_keys                       # 261205-5: 결과는 이 파일들에만(None = 모두)
        w.on_done = on_done
        self._autotag_worker = w
        self._autotag_live = {"t0": __import__("time").monotonic(), "backup": False, "d": 0, "t": 0}
        self._set_probe_paused(True)              # 260906-8(응답성 SOT §4 ①)
        w.progress.connect(self._on_autotag_progress)
        w.found.connect(self._on_autotag_found)
        w.finished.connect(self._on_autotag_finished)
        w.error.connect(self._on_autotag_error)
        run_in_thread(w, self._thread_keep)
        return True

    def _tag_card_dir(self) -> str:
        """명함 폴더(정규화) — 태그 출처 나누기(태그 SOT §8.7, 261205-5). 앱 설정 값을 먼저, 없으면 설정 파일."""
        pic = (self._prefs or {}).get("picture") if isinstance(self.__dict__.get("_prefs"), dict) else None
        d = str((pic or {}).get("bizcard_folder") or "").strip() if isinstance(pic, dict) else ""
        if d:
            return os.path.normcase(os.path.abspath(d))
        from viewer.tag_store import card_folder
        return card_folder()

    def tag_autorun(self, paths, on_done) -> bool:
        """'해시태그 수정' 창 [태그 자동 부여](태그 SOT §8.7, 261205-5) — 대상 파일에만, 배경에서. 끝나면 on_done(ok, msg).
        PDF 는 목록 전체로 계산해 대상에만 쓰고, 사진은 대상 사진마다 머리·종류·인물 부분을 새로 만든다."""
        paths = [str(p) for p in paths or ()]
        pdfs = [p for p in paths if p.lower().endswith(".pdf")]
        if pdfs:
            return bool(self._start_autotag_scan(force=True, only=pdfs, on_done=on_done))
        from viewer.image_page import PHOTO_EXTS
        photos = [p for p in paths if os.path.splitext(p)[1].lower() in PHOTO_EXTS]
        if photos and hasattr(self, "photo_autotag_paths"):
            return bool(self.photo_autotag_paths(photos, on_done))
        on_done(False, tr("자동 부여할 파일이 없습니다"))
        return False

    def _autotag_all(self):
        """도구 `태그 ▸` '전체 태그 자동 부여'(261205-5 — 옛 '태그 다시 계산') — PDF 모드는 목록 전체 계산, 사진 모드는 목록의 사진."""
        if getattr(self, "_photo_mode", False) and hasattr(self, "photo_autotag_paths"):
            from viewer.image_page import PHOTO_EXTS
            try:
                photos = [str(p) for p in self.bookmark_tree.all_file_paths()
                          if os.path.splitext(str(p))[1].lower() in PHOTO_EXTS]
            except Exception:
                photos = []
            if photos:
                self.photo_autotag_paths(photos, None, backup=True)
            return
        self._start_autotag_scan(force=True)

    def _tag_edit_open(self):
        """도구 `태그 ▸` '태그 수정'(261205-5 — 옛 '새 태그 후보 검토') — '#' 메뉴 '해시태그 수정' 과 같게 연다(태그 SOT §8.7)."""
        return self.open_tag_apply()

    def _on_tree_filter_empty(self, empty: bool):
        """책갈피창 거르기 결과가 비면 본문·썸네일도 비우고 '맞는 파일 없음'(사용자 결정 '비우기', 검색 SOT §5.1, 261107-9).
        결과가 다시 생기면 앞서 보던 파일이 결과에 있을 때만 그 파일·쪽으로 되돌린다 — 없으면 빈 채로(줄을 눌러 연다)."""
        bt = self.bookmark_tree
        if empty:
            cur = self.main_view.current_file()            # 지금 보이는 파일·쪽(_current_main 은 쪽 넘김을 따라가지 않는다)
            if self.__dict__.get("_filter_hidden") is None and cur:
                self._filter_hidden = (str(cur), int(self.main_view.current_page() or 0))
            self._photo_clear_document()
            self.main_view.set_empty_hint(tr("맞는 파일 없음"))
            return
        self.main_view.set_empty_hint(None)
        prev = self.__dict__.pop("_filter_hidden", None)
        if not prev or self.main_view.current_file():
            return
        key = os.path.normcase(prev[0])
        for it in bt._iter_file_nodes():
            if not it.isHidden() and os.path.normcase(str(it.data(0, bt.DATA_FILE) or "")) == key:
                bt._emit_nav(prev[0], prev[1])
                return

    # ── 261114-13(태그 SOT §8.2, 응답성 SOT §4.6): 태그 계산 중임을 보인다 · 종류·속성은 하는 대로 ──────────
    def _autotag_priority(self) -> list:
        """먼저 계산할 파일 — 지금 연 파일·책갈피창에서 고른 파일·책갈피창에 보이는 파일(메인 일은 줄 몇십 개)."""
        out = []
        try:
            cur = self.main_view.current_file()
            if cur:
                out.append(str(cur))
        except Exception:
            pass
        bt = self.bookmark_tree
        try:
            for it in bt.tree.selectedItems()[:200]:
                node = bt._file_node_of(it)
                fp = node.data(0, bt.DATA_FILE) if node is not None else None
                if fp:
                    out.append(str(fp))
        except Exception:
            pass
        try:
            vp = bt.tree.viewport()
            step = max(6, bt.tree.fontMetrics().height() // 2)
            for y in range(0, vp.height(), step):
                it = bt.tree.itemAt(4, y)
                node = bt._file_node_of(it) if it is not None else None
                fp = node.data(0, bt.DATA_FILE) if node is not None else None
                if fp:
                    out.append(str(fp))
        except Exception:
            pass
        return list(dict.fromkeys(p for p in out if p.lower().endswith(".pdf")))

    def _on_autotag_progress(self, d: int, t: int, _p: str = ""):
        """상태 표시줄 글 + 작업 창 '태그 계산'(첫 진행 때 오른다 — 건너뛴 계산은 오르지 않는다)·진행 막대·남은 시간."""
        live = self.__dict__.get("_autotag_live")
        w = self.__dict__.get("_autotag_worker")
        if live is None or w is None:
            return
        live["d"], live["t"] = int(d), int(t)
        msg = _autotag_text(d, t)
        n = max(1, int(t) // 2)
        if 0 < d < n:                                  # 오래 걸리는 것은 1패스(재료 읽기) — 2패스는 짧다
            left = (__import__("time").monotonic() - live["t0"]) / d * (n - d)
            if left >= self.AUTOTAG_ETA_MIN_S:
                msg += " · " + tr("남은 시간 약 {m}분").format(m=max(1, int(left / 60 + 0.5)))
        self.status.showMessage(msg, 1500)
        jobs = self.__dict__.get("_jobs")
        if jobs is None:
            return
        if "autotag" not in jobs:
            self.job_add("autotag", tr("태그 계산"), cancel=w.request_cancel)
        try:
            self.progress.setRange(0, max(1, int(t)))
            self.progress.setValue(int(d))
        except Exception:
            pass
        self.job_progress("autotag", msg)

    def _on_autotag_found(self, found: dict):
        live = self.__dict__.get("_autotag_live")
        if live is not None:
            keys = getattr(self.__dict__.get("_autotag_worker"), "only_keys", None)
            if keys is not None:                            # 261205-5: 대상 파일만(태그 SOT §8.7)
                found = {p: t for p, t in found.items() if os.path.normcase(str(p)) in keys}
            self._apply_fast_tags(found, live)

    def _autotag_job_end(self):
        self.__dict__["_autotag_live"] = None
        if "autotag" in (self.__dict__.get("_jobs") or {}):
            self.job_done("autotag")

    def autotag_busy_text(self) -> str:
        """'해시태그 수정' 창·'#' 메뉴 한 줄 — 전체 태그 계산이 도는 동안만."""
        live = self.__dict__.get("_autotag_live")
        if live is None or self.__dict__.get("_autotag_worker") is None:
            return ""
        n = max(1, int(live.get("t") or 0) // 2)
        k = min(n, int(live.get("d") or 0))
        return tr("태그 계산 중 {k}/{n} — 자동 태그가 바뀔 수 있습니다").format(k=k, n=n)

    def _on_autotag_error(self, msg):
        self._autotag_job_end()
        cb = getattr(self.__dict__.get("_autotag_worker"), "on_done", None)
        self._autotag_worker = None
        if cb is not None:                                  # 261205-5: '해시태그 수정' [태그 자동 부여]
            cb(False, tr('태그 계산 오류: {msg}').format(msg=msg))
        self._set_probe_paused(False)             # 260906-8(응답성 SOT §4 ①)
        self.status.showMessage(tr('태그 계산 오류: {msg}').format(msg=msg), 4000)
        self._autotag_maybe_rescan()

    def _autotag_maybe_rescan(self):
        """실행 중 들어온 재요청 처리(폴더 전환 등 — 260830 최종검토)."""
        if getattr(self, "_autotag_rescan", False):
            self._autotag_rescan = False
            QTimer.singleShot(200, self._start_autotag_scan)

    @staticmethod
    def _autotag_store_hash(store, paths) -> str:
        """261114-4(태그 SOT §8.2): 그 파일들의 태그 기록(직접·자동·거절 — 시각은 빼고) 해시 — 태그 계산 입력 서명에 든다."""
        import hashlib as _h
        import json as _json
        h = _h.sha1()
        for p in sorted(map(str, paths), key=str.lower):
            v = store._data.get(store._key(p))
            if isinstance(v, dict):
                rec = [v.get("manual") or [], v.get("auto") or [], v.get("rejected") or []]
            else:
                rec = [list(v or []), [], []]
            h.update((p.lower() + _json.dumps(rec, ensure_ascii=False) + "|").encode("utf-8"))
        return h.hexdigest()

    def _autotag_save_sig(self, stats, paths):
        """적용한 뒤의 저장소 상태로 최종 서명을 배경에서 적는다 — 다음에 같은 폴더를 열면 건너뛴다."""
        base, key = stats.get("base_sig"), stats.get("sig_key")
        store = getattr(self.bookmark_tree, "_tags", None)
        if not base or not key or store is None:
            return
        from viewer.workers import AutoTagWorker
        sig = AutoTagWorker.final_sig(base, self._autotag_store_hash(store, paths), store.all_tags("pdf", self._tag_card_dir()))
        db = self._db_path

        def _write():
            try:
                from viewer.indexer import PdfIndex
                ix = PdfIndex(db)
                try:
                    ix.set_tagscan_sig(key, sig)
                finally:
                    ix.close()
            except Exception:
                pass
        import threading as _th
        t = _th.Thread(target=_write, name="tagscan-sig", daemon=True)
        self._tagscan_thread = t                      # 검사용
        t.start()

    # ── 261114-4(태그 SOT §8.2): 색인하는 동안 50개마다 문서 종류·속성 ─────────
    LIGHT_EVERY, LIGHT_SECS = 50, 10.0

    def _light_tag_tick(self, done: int, force: bool = False):
        import time as _t
        if not self._prefs.get("auto_tag_enabled", True) or getattr(self, "_photo_mode", False):
            return
        st = self.__dict__.setdefault("_light", {"t": 0.0, "n": 0, "done": set(), "backup": False, "worker": None, "pending": False})
        if not force and done - st["n"] < self.LIGHT_EVERY and _t.monotonic() - st["t"] < self.LIGHT_SECS:
            return
        if st["worker"] is not None:
            st["pending"] = True
            return
        store = getattr(self.bookmark_tree, "_tags", None)
        if store is None:
            return
        try:
            paths = [p for p in self.bookmark_tree.all_file_paths()
                     if str(p).lower().endswith(".pdf") and os.path.normcase(str(p)) not in st["done"]]
        except Exception:
            paths = []
        st["t"], st["n"] = _t.monotonic(), done
        if not paths:
            return
        tagged = {}
        for p in paths:
            for t in store.get_manual(p):
                tagged.setdefault(t, []).append(str(p))
        from viewer.auto_tag import load_rules
        from viewer.workers import TagLightWorker, run_in_thread
        w = TagLightWorker(self._db_path, paths, load_rules(), tagged)
        st["worker"] = w
        w.found.connect(self._on_light_found)
        w.finished.connect(self._on_light_finished)
        run_in_thread(w, self._thread_keep)

    def _on_light_found(self, found: dict):
        self._apply_fast_tags(found, self.__dict__.get("_light") or {})

    def _apply_fast_tags(self, found: dict, st: dict):
        """종류·속성만 곧바로(색인 중 50개마다 `TagLightWorker`·전체 계산 1패스 `AutoTagWorker.found` — 261114-13).
        주제 태그는 그대로, 저장 한 번, 백업은 그 회차(`st`)에 처음 한 번."""
        store = getattr(self.bookmark_tree, "_tags", None)
        if store is None or not found:
            return
        if not st.get("backup"):
            if not store.backup():
                return
            st["backup"] = True
        from viewer.auto_tag import axis_of
        n = 0
        changed = []
        with store.bulk():
            for p, tags in found.items():
                st.setdefault("done", set()).add(os.path.normcase(str(p)))
                cur = store.get_auto(p)
                keep = [t for t in cur if axis_of(t) == "주제"]        # 주제 태그는 전체 계산 몫 — 그대로 둔다
                low = {k.lower() for k in keep}
                new = keep + [t for t in tags if t.lower() not in low]
                if new != cur:
                    conf = {}
                    v = store._data.get(store._key(p))
                    if isinstance(v, dict):
                        conf = {t: c for t, c in (v.get("auto_conf") or {}).items() if t in keep}
                    conf.update({t: 1.0 for t in tags})
                    store.set_auto(p, new, conf=conf)
                    n += 1
                    changed.append(p)
        if n:
            try:
                self.bookmark_tree.refresh_tag_labels(changed)   # 261201-6: 바뀐 줄만 — 색인 중 50개마다 모든 줄을 다시 칠했다(응답성 SOT §4 ⑥)
            except Exception:
                pass

    def _on_light_finished(self):
        st = self.__dict__.get("_light") or {}
        st["worker"] = None
        if st.get("pending"):
            st["pending"] = False
            QTimer.singleShot(0, lambda: self._light_tag_tick(st.get("n", 0), force=True))

    def _on_autotag_finished(self, results, stats):
        """워커 결과를 UI 스레드에서 적용 — 재연결(§6.1)·자동 부여(§5.6)·연도(§9.4).
        ★ 일괄 적용 전 백업 필수(§6) — 실패하면 아무것도 쓰지 않는다."""
        self._autotag_job_end()                    # 261114-13: 작업 창에서 내린다(중단·건너뜀 포함)
        w = self._autotag_worker
        self._autotag_worker = None
        self._set_probe_paused(False)             # 260906-8(응답성 SOT §4 ①)
        only_keys = getattr(w, "only_keys", None)      # 261205-5(태그 SOT §8.7): '해시태그 수정' [태그 자동 부여] — 대상 파일만
        cb = getattr(w, "on_done", None)
        # 260830 P3: 세션 제안 캐시(§8.1) — 편집 다이얼로그의 즉석 제안이 이걸 쓴다
        if w is not None and getattr(w, "profiles", None) is not None:
            self._autotag_ctx = (w.profiles, w.df, w.n_docs)
        store = getattr(self.bookmark_tree, "_tags", None)
        if stats.get("skipped"):                     # 261114-4(태그 SOT §8.2): 입력이 지난번과 같다 — 그대로
            if cb is not None:
                cb(True, "")
            self._autotag_maybe_rescan()
            return
        if stats.get("cancelled"):                   # 261114-13: [중단] — 만든 재료·바꾼 종류·속성은 남는다
            self.status.showMessage(tr("태그 계산을 멈췄습니다 — 다음 계산은 만든 재료로 이어서 빠릅니다."), 6000)
            if cb is not None:
                cb(True, "")                         # 바꾼 종류·속성까지는 되돌리기 한 걸음으로
            return
        if only_keys is not None:
            results = [r for r in (results or []) if os.path.normcase(str(r.get("path"))) in only_keys]
        if store is None or not results:
            if cb is not None:
                cb(True, "")
            return
        if not store.backup():
            self.status.showMessage(tr("태그 백업 실패 — 자동 부여를 건너뜀"), 5000)
            if cb is not None:
                cb(False, tr("태그 백업 실패 — 자동 부여를 건너뜀"))
            return
        n_auto = n_moved = 0
        with store.bulk():
            for r in results:
                p = r["path"]
                if r.get("fp"):
                    st = store.rehome_missing(p, fp=r["fp"], size=r.get("size"))
                    if st == "moved":
                        n_moved += 1
                    elif st == "exists":
                        store.set_fp(p, r["fp"], r.get("size") or 0)
                if r["auto"]:
                    tags = [t for t, _ in r["auto"]]
                    store.set_auto(p, tags,
                                   conf={t: s for t, s in r["auto"]})
                    if store.get_auto(p):
                        n_auto += 1
                if r.get("year"):
                    store.set_year(p, r["year"], r.get("year_src", ""),
                                   r.get("year_conf", 0.0))
                if r.get("keywords") is not None:      # §9.1 — kw_edited 는 워커가 생략
                    store.set_keywords(p, r["keywords"])
        # §5.4-5: 신규 태그 후보 적립(붙이지 않는다 — 검토 화면에서 채택)
        try:
            from viewer.tag_store import merge_candidates
            if stats.get("candidates"):
                merge_candidates(stats["candidates"])
        except Exception:
            pass
        try:
            self.bookmark_tree.refresh_tag_labels()
        except Exception:
            pass
        msg = (tr('태그 자동 부여: {get}개 검토, {n_auto}개 파일에 부여').format(get=stats.get('total', 0), n_auto=n_auto))
        if n_moved:
            msg += tr(', 이동 재연결 {n_moved}건').format(n_moved=n_moved)
        self.status.showMessage(msg, 5000)
        if only_keys is not None:                    # 261205-5: 대상 파일만 바꿨다 — 서명을 적지 않고(다음 전체 계산이 건너뛰지 않게) 요약도 없다
            if cb is not None:
                cb(True, "")
            self._autotag_maybe_rescan()
            return
        if w is not None:
            self._autotag_save_sig(stats, w.paths)   # 261114-4: 다음에 같은 입력이면 건너뛴다
        self._autotag_first_summary(stats, n_auto)
        self._autotag_maybe_rescan()

    def _autotag_first_summary(self, stats, n_auto):
        """§8.2 첫 실행 요약 — 1회, **비모달 알림 창**(261114-15: 모달 exec 는 폴더를 열면 도는 계산 끝에 떠
        사용자 작업·검사를 막았다). 무엇을 '안 했는지'도 말한다(조용한 누락 금지)."""
        if self._prefs.get("autotag_summary_shown", False):
            return
        self._prefs["autotag_summary_shown"] = True
        try:
            self._save_settings_now()
        except Exception:
            pass
        try:
            box = QMessageBox(self)
            box.setWindowTitle(tr("태그 자동 부여"))
            box.setText(
                tr('{get}개 파일을 살펴봤습니다.\n\n· {n_auto}개 파일에 태그를 붙였습니다 (기존 태그 {get2}종 사용)\n· 새 태그 후보 {get3}건은 붙이지 않았습니다\n\n자동 태그는 목록에 ·# 로 표시되며, 도구 메뉴에서 언제든 되돌리거나 전체 삭제할 수 있습니다.').format(get=stats.get('total', 0), n_auto=n_auto, get2=stats.get('known_tags', 0), get3=stats.get('new_candidates', 0)))
            undo = box.addButton(tr("되돌리기"), QMessageBox.ButtonRole.DestructiveRole)
            review = None
            if stats.get("new_candidates"):
                review = box.addButton(tr("새 태그 후보 검토"),
                                       QMessageBox.ButtonRole.ActionRole)
            box.addButton(tr("확인"), QMessageBox.ButtonRole.AcceptRole)

            def clicked(btn):
                if btn is undo:
                    self._autotag_undo()
                elif review is not None and btn is review:
                    self._autotag_review_candidates()
            box.buttonClicked.connect(clicked)
            box.setWindowModality(Qt.WindowModality.NonModal)
            box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            # 261114-19: 배경 계산 끝에 뜨는 창 — 활성 창·포커스를 빼앗지 않는다(사용자가 치던 글자가 이 창으로 가지 않게)
            box.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self._autotag_summary_box = box
            prev, fw = QApplication.activeWindow(), QApplication.focusWidget()
            # 속성을 무시하는 플랫폼(오프스크린 등)은 뒤따라 이 창을 활성화한다 — 띄운 직후(1초 안) 첫 활성화만 되돌린다
            app = QApplication.instance()
            t_show = __import__("time").monotonic()

            def give_back(win):
                try:
                    if __import__("time").monotonic() - t_show > 1.0:
                        app.focusWindowChanged.disconnect(give_back)
                        return
                    if win is None or win is not box.windowHandle():
                        return
                    app.focusWindowChanged.disconnect(give_back)
                    if prev is not None:
                        prev.activateWindow()
                        if fw is not None:
                            fw.setFocus(Qt.FocusReason.OtherFocusReason)
                except (RuntimeError, TypeError):     # 그사이 지워진 창·이미 끊김
                    pass
            if prev is not None:
                app.focusWindowChanged.connect(give_back)
            box.show()
        except Exception:
            pass

    def _autotag_review_candidates(self):
        """§8.5 새 태그 후보 — 도구 메뉴 '태그 ▸'·첫 실행 요약 단추. 261111-6(태그 SOT §8.7): '해시태그 수정' 창을 후보를 펼친 채로."""
        self.open_tag_apply(candidates=True)

    def _tag_list_paths(self) -> tuple:
        """'해시태그 수정'·'사본 저장' 의 대상 — 지금 책갈피창 목록에서 보이는 파일 줄(zip 줄 빼고)과 고른 파일(태그 SOT §8.7)."""
        bt = self.bookmark_tree
        paths, seen = [], set()
        for it in bt._iter_file_nodes():
            p = it.data(0, bt.DATA_FILE)
            if not p or it.isHidden() or str(p).lower().endswith(".zip") or it.data(0, bt.DATA_ZIP_MEMBER):
                continue
            k = os.path.normcase(str(p))
            if k not in seen:
                seen.add(k)
                paths.append(str(p))
        sel = []
        for it in bt.tree.selectedItems():
            fn = bt._file_node_of(it)
            if fn is not None and fn.data(0, bt.DATA_FILE):
                sel.append(str(fn.data(0, bt.DATA_FILE)))
        return paths, sel

    def open_tag_apply(self, candidates: bool = False, files=None):
        """261111-6·261113-9(태그 SOT §8.7): 해시태그 수정 — 넓은 창, 왼쪽 태그·추가·후보, 오른쪽 썸네일 여러 장.
        `files` = 이 파일들로 연다(261211-242, §8.1.1 — 썸네일 줄에서 고른 사진은 책갈피창에서 골라져 있지 않다)."""
        store = getattr(self.bookmark_tree, "_tags", None)
        if store is None:
            return None
        from viewer.widgets.tag_apply_dialog import TagApplyDialog
        paths, sel = self._tag_list_paths() if not files else ([str(p) for p in files], [str(p) for p in files])
        inlist = {os.path.normcase(p) for p in paths}
        pick = list(dict.fromkeys(p for p in sel if os.path.normcase(p) in inlist))
        if pick and not candidates:
            paths = pick                               # 261113-9(태그 SOT §8.7): 책갈피창에서 고른 파일이 있으면 그 파일만(후보 검토는 목록 전체)
        dlg = TagApplyDialog(store, paths, sel, self, show_candidates=candidates,
                             keep=self.__dict__.setdefault("_thread_keep", []),
                             state=(self._prefs or {}).get("tag_apply_window"),
                             source="photo" if getattr(self, "_photo_mode", False) else "pdf")   # 261205-5: 같은 출처의 '기존 태그'(§8.7)
        self._tag_apply_dialog = dlg                # 검사용(마지막에 연 창)
        run_modal(dlg)
        if isinstance(self._prefs, dict) and dlg.state_out != (self._prefs.get("tag_apply_window") or {}):
            self._prefs["tag_apply_window"] = dict(dlg.state_out)   # 261111-17: 크기·최대화·정렬 기억(태그 SOT §8.7)
            try:
                self._save_settings_now()
            except Exception:
                pass
        try:
            self.bookmark_tree.refresh_tag_labels()
        except Exception:
            pass
        return dlg

    def open_tag_export(self):
        """261111-8(태그 SOT §8.8): 해시태그 폴더로 사본 저장 — 고르면 배경에서 사본, 끝나면 앱 안 복사와 같은 한 길."""
        store = getattr(self.bookmark_tree, "_tags", None)
        if store is None:
            return None
        from PyQt6.QtWidgets import QDialog
        from viewer.widgets.tag_export_dialog import TagExportDialog
        paths, _sel = self._tag_list_paths()
        dlg = TagExportDialog(store, paths, self, start_dir=str(self.__dict__.get("_tag_export_last") or ""))
        self._tag_export_dialog = dlg
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return dlg
        self._tag_export_last = dlg.dest()           # 이 실행 동안 다음에 열 때 그 폴더로
        self._tag_export_run(store, paths, dlg.tags(), dlg.dest())
        return dlg

    def _tag_export_run(self, store, paths, tags, dest) -> list:
        from viewer.widgets import tag_export_dialog as TE
        items = TE.plan(store, paths, tags)
        if not items:
            self.status.showMessage(tr("고른 해시태그를 가진 파일이 없습니다."), 5000)
            return []
        done = []
        res = self._run_merge_job(lambda progress: TE.copy_job(items, dest, progress, done), tr("해시태그 폴더로 사본 저장"), lower=True,
                                  reads=[a for a, _b in items])
        if res.get("err"):
            self.status.showMessage(tr("사본을 저장하지 못했습니다: {e}").format(e=res["err"]), 8000)
        if done:
            bt = self.bookmark_tree
            pairs = [[o, n] for o, n in done]
            bt.filesRelocated.emit([["", n] for _o, n in done])     # 색인(책갈피창·저장 SOT §4.7.14 한 길)
            bt.filesCopied.emit(pairs)                               # 태그·OCR 기록·사이드카(태그 SOT §6.1-⑥)
            self.status.showMessage(tr("해시태그 폴더로 사본 {n}개를 저장했습니다: {dst}").format(n=len(done), dst=dest), 8000)
        return done

    def _autotag_suggest_single(self, path):
        """260830 P3(§8.1): 편집 다이얼로그의 즉석 제안 — 세션 캐시(프로파일·DF)로
        해당 파일 1개만 동기 계산(§7 1초 예산 내). 캐시 없으면 None(구획 숨김)."""
        ctx = getattr(self, "_autotag_ctx", None)
        if ctx is None:
            return None
        try:
            from viewer.auto_tag import extract_features, load_rules, suggest_tags
            from viewer.indexer import PdfIndex
            profiles, df, n_docs = ctx
            texts = None
            try:
                ix = PdfIndex(self._db_path, busy_ms=PdfIndex.BUSY_MS_UI)
                try:
                    texts = ix.page_texts(str(path)) or None
                finally:
                    ix.close()
            except Exception:
                pass
            f = extract_features(path, page_texts=texts)
            store = getattr(self.bookmark_tree, "_tags", None)
            known = store.all_tags("pdf", self._tag_card_dir()) if store else []    # 261205-5: PDF 기록의 태그만(태그 SOT §8.7)
            return suggest_tags(f, profiles, df, n_docs,
                                known_tags=known, rules=load_rules())
        except Exception:
            return None

    def _autotag_undo(self):
        """§8.5 직전 일괄 부여 되돌리기 — file_tags.bak.json 복원."""
        store = getattr(self.bookmark_tree, "_tags", None)
        if store is None:
            return
        ok = store.restore_backup()
        try:
            self.bookmark_tree.refresh_tag_labels()
        except Exception:
            pass
        self.status.showMessage(tr("직전 자동 부여를 되돌렸습니다") if ok
                                else tr("되돌릴 백업이 없습니다"), 4000)

    def _autotag_clear_all(self):
        """§8.5 자동 태그 전체 삭제 — manual 무손실."""
        store = getattr(self.bookmark_tree, "_tags", None)
        if store is None:
            return
        store.clear_auto()
        try:
            self.bookmark_tree.refresh_tag_labels()
        except Exception:
            pass
        self.status.showMessage(tr("자동 태그를 전부 지웠습니다(수동 태그는 유지)"), 4000)

    def _autotag_prune_missing(self):
        """§8.5·§6.1 삭제 파일 태그 정리(261205-5 — 옛 '없는 파일 항목 정리') — ★ 개수 확인 후에만(앱이 임의로 지우지 않는다)."""
        store = getattr(self.bookmark_tree, "_tags", None)
        if store is None:
            return
        n = store.count_missing()
        if n == 0:
            QMessageBox.information(self, tr("삭제 파일 태그 정리"), tr("없는 파일 항목이 없습니다."))
            return
        r = QMessageBox.question(
            self, tr("삭제 파일 태그 정리"),
            tr('디스크에 없는 파일의 태그 항목 {n}건을 지울까요?\n(휴지통 복원 예정인 파일이 있다면 지우지 마세요 — 복원 시 태그가 살아납니다.)').format(n=n))
        if r == QMessageBox.StandardButton.Yes:
            removed = store.prune_missing()
            self.status.showMessage(tr('{removed}건 정리').format(removed=removed), 4000)

    def _open_saved_file(self, path, page=None) -> None:
        """260915-10(응답성 SOT §4.4): 저장·생성한 PDF 를 **색인부터 걸고** 본문에 연다.

        순서가 요점이다. 파일을 열면 텍스트 창이 곧바로 그 쪽을 뽑는데, 이때 색인이 돌고 있어야
        표 인식(pdfplumber — 쪽 하나를 봐도 문서 전체 쪽 목록을 순수 파이썬으로 읽는다, 1000쪽 ≈1초)을
        색인이 끝날 때까지 미룬다(§4 ①, `_reload_text_panel`). 종전에는 열고 나서 색인을 걸어 둘이 겹쳐
        GIL 을 다퉜다 — 다시 열기 0.1→0.4초, 그 뒤 0.25~0.33초씩 끊겼다(실측).

        또 `add_or_refresh_file` 이 새 노드를 고르면 트리가 **그 파일 열기를 예약**한다(`_emit_nav`) —
        여기서 직접 여니 예약은 지운다. 종전에는 책갈피 편집 저장 뒤 같은 파일을 **두 번** 열었다.

        261014-1(§4.7.5): `page` 를 주지 않으면 `_finalize_save` 가 기억한 **저장 전 쪽**으로 연다 —
        종전에는 늘 1쪽으로 돌아갔다(사용자 보고 '저장 시 현재 페이지에서 이동하지 않도록')."""
        for b in self._bm_trees():                   # 261211-224: 아래 책갈피창이 그 줄을 골랐으면 그 창의 예약도
            b._pending_nav = None
        kept, self._save_keep_page = getattr(self, "_save_keep_page", None), None
        if page is None:
            page = kept[1] if (kept and kept[0] == os.path.normcase(str(path))) else 0
        self._index_single_file(Path(path))
        try:
            self._load_main(HistoryItem(str(path), int(page or 0), "", "bookmark"))
        except Exception:
            pass
        self._restore_other_panes()                  # 261016-2(§4.7.20): 2단이면 다른 창도 그 파일·쪽으로

    def _restore_other_panes(self, old=None, new=None) -> None:
        """261016-2(마스터 §4.7.20): 저장·이름 바꾸기로 `_close_main_view_doc` 가 비운 **활성 창 밖의 창**을 적어 둔 파일·쪽으로
        다시 연다. 그 창이 `old` 를 보고 있었으면 `new` 로(`new` 가 '' 이면 — 지운 파일 — 비운 채로)."""
        rec, self._closed_panes = dict(getattr(self, "_closed_panes", None) or {}), {}
        if not getattr(self, "_split_on", False) or not rec:
            return
        from viewer.pathutil import norm_key
        act = self._active_pane
        moved = False
        for i, (f, pg) in sorted(rec.items()):
            if i not in (0, 1):                       # 261116-25(§4.7.20): 비어 있으면 활성 창도 — 다시 연 창은 아래에서 건너뛴다
                continue
            mv = self._mv[i]
            if mv.current_file() and getattr(mv, "_doc", None) is not None:
                continue                              # 이미 다시 열려 있다
            path = f
            if old is not None and norm_key(str(f)) == norm_key(str(old)):
                if not new:
                    continue
                path = new
            if not Path(path).exists():
                continue
            try:
                self._set_active_pane(i)
                moved = True
                self._load_main(HistoryItem(str(path), int(pg), "", "bookmark"))
            except Exception:
                pass
        if moved:
            self._set_active_pane(act)

    def _moved_out_of_list(self, old) -> bool:
        """261211-246(§4.7.24): 활성 창이 보던 파일을 **목록 밖으로** 옮겼다 — 본문은 목록이 고른 다음 파일을 연다(따라가지 않는다).
        함께 닫힌 옆 창만 다시 연다. 그 밖(옆 창 파일 등)이면 False — 부른 쪽이 종전 끝 신호로 새 자리에서 연다."""
        from viewer.pathutil import norm_key
        rel = getattr(self, "_released_state", None)
        act = self._active_pane if getattr(self, "_split_on", False) else 0
        if not rel or norm_key(str(rel[0])) != norm_key(str(old)) or rel[2] != act:
            return False
        self._released_state = None
        self._closed_panes = {i: v for i, v in (getattr(self, "_closed_panes", None) or {}).items() if i != act}
        self._reopen_closed_panes()
        return True

    def _reopen_closed_panes(self) -> None:
        """261211-246(책갈피창·저장 SOT §4.7.13): `_close_main_view_doc` 가 비운 보이는 창을 **활성 창까지** 적어 둔 파일·쪽으로 다시 연다 —
        본문 파일이 아닌 것을 저장했거나 저장하지 못했을 때. 보관한 쪽 편집은 여는 길(`_pages_put_back`)이 되넣는다."""
        rec, self._closed_panes = dict(getattr(self, "_closed_panes", None) or {}), {}
        act = self._active_pane if getattr(self, "_split_on", False) else 0
        for i in ((1 - act, act) if getattr(self, "_split_on", False) else (0,)):
            f, pg = rec.get(i) or (None, 0)
            if not f or getattr(self._mv[i], "_doc", None) is not None or not os.path.exists(f):
                continue
            try:
                if self._active_pane != i:
                    self._set_active_pane(i)
                self._load_main(HistoryItem(str(f), int(pg), "", "bookmark"))
            except Exception:
                pass
        if getattr(self, "_split_on", False) and self._active_pane != act:
            self._set_active_pane(act)

    def _index_single_file(self, path) -> None:
        """260606-4: 새로 만든/편집한 PDF 1개를 백그라운드 인덱싱 → 검색에 포함."""
        try:
            p = Path(path)
            if not p.exists() or p.suffix.lower() != ".pdf":
                return
            self.status.showMessage(tr('인덱싱: {name} ...').format(name=p.name))
            worker = IndexWorker(self._db_path, p.parent, single_file=p)
            worker.progress.connect(self._on_index_progress)
            worker.finished.connect(self._on_index_finished)
            worker.error.connect(lambda e: self.status.showMessage(tr('인덱싱 오류: {e}').format(e=e)))
            self._start_index_worker(worker)
        except Exception:
            pass

    # ===== 검색 ========================================================
    def _set_content_search(self, panel):
        """260623: 메인 검색바의 검색 대상을 우측 패널(건설기준/법령/특허) 본문으로 전환/복귀.
        panel=None 이면 PDF 내용 검색으로 복귀(플레이스홀더 원복)."""
        self._content_panel = panel
        self._content_query = ""
        try:
            label = getattr(panel, "CONTENT_LABEL", "") if panel is not None else ""
            self.search_bar.set_context_label(label)
        except Exception:
            pass

    def _goto_page_focus(self) -> bool:
        """261204-18(입력 SOT §3.2.5, 사용자 지시): Ctrl+G — 활성 본문 창 아래 쪽 번호 칸에 커서·글 전체 선택.
        문서가 없거나 칸이 숨었거나 꺼져 있으면 아무 일도 하지 않는다(False)."""
        mv = self.main_view
        if mv is None or (getattr(mv, "_doc", None) is None and not getattr(mv, "_is_image", False)):
            return False
        nav = getattr(mv, "page_nav", None)
        return bool(nav is not None and nav.begin_edit())

    def _focus_search(self):
        """260708: Ctrl+F — 우측 패널(건설기준/법령/특허) 열려 있으면 그 창의 '본문 검색' 칸(261211-100),
        아니면 PDF 검색바 포커스. 260825: 검색 영역이 숨겨져 있으면 먼저 표시."""
        if self._content_panel is not None:
            self._open_content_find()
            return
        try:
            if not self.search_bar.isVisible():
                self._vm_search()           # 검색 영역이 안 보이면 표시
        except Exception:
            pass
        self.search_bar.focus_search()

    def _open_content_find(self, seed=None):
        """261211-100(법령 SOT §4.1): 우측 패널(건설기준/법령/특허) 검색줄의 '본문 검색' 칸으로 — 초점·글 전체 선택,
        `seed`(메인 검색바 Enter 의 글)가 오면 그 글로 찾는다. 우측창이 열려 있을 때의 유일한 검색 UI
        (왼쪽 검색패널은 띄우지 않음). 종전 떠 있는 슬라이드 상자(content_find_overlay)는 없앴다."""
        bf = getattr(self._content_panel, "body_find", None) if self._content_panel is not None else None
        if bf is None:
            return
        win = bf.window()
        if win is not self:                      # 전체화면 창 — 그 창을 앞으로
            win.raise_()
            win.activateWindow()
        bf.activate(seed)

    def _search_current_pdf(self):
        """261128-8(검색창 SOT §5.2): 지금 본문(활성 창)에 연 PDF — 없으면(빈 창·그림·사진) None."""
        mv = self.main_view
        try:
            f = mv.current_file() if mv is not None else None
        except Exception:
            f = None
        if not f or getattr(mv, "_is_image", False) or not str(f).lower().endswith(".pdf"):
            return None
        return str(f)

    def _search_follow_file(self, item) -> None:
        """261128-8(§5.2, 사용자 결정): '파일' 범위에서 다른 PDF 를 열었다 — 검색어가 있으면 그 파일에서 다시 찾는다(본문은 옮기지 않는다)."""
        try:
            if self.search_bar.scope() != "file" or getattr(item, "origin", "") == "search":
                return
            if self.search_bar.within():
                return                               # 261204-34(§9.3): 결과 내 검색은 범위 단추를 보지 않는다

            if self._content_panel is not None or getattr(self, "_photo_mode", False):
                return
            q = self.search_results.current_query()
            cur = self._search_current_pdf()
            if not q or not cur:
                return
            last = getattr(self, "_search_scope_file", None)
            if last and self._norm_path(last) == self._norm_path(cur):
                return
            self.action_search(q, follow=True)
        except Exception:
            pass

    def _search_follow_order(self) -> None:
        """261128-8(§5.2): 책갈피창 정렬이 바뀌었다 — 결과의 '책갈피 순' 파일 차례를 다시 맞춘다(다시 찾지 않는다)."""
        try:
            files = (self.bookmark_tree.ordered_pdf_files() or self.bookmark_tree.all_file_paths() or [])
            self.search_results.set_bookmark_order({p: i for i, p in enumerate(files)})
        except Exception:
            pass

    def action_search(self, query: str, follow: bool = False):
        """follow — 261128-8(§5.2): '파일' 범위에서 다른 파일을 열어 다시 찾는 것 — 최근 검색어에 넣지 않고 본문을 옮기지 않는다."""
        _g = getattr(getattr(self, "search_bar", None), "ghost", None)
        if _g is not None:
            _g.mark_searched(query)                   # 261117-42(검색창 SOT §6.1): 검색 패널 칸 — 어느 길로 찾았든 이 글이 '찾은 글'
        # 260708: 우측 패널(건설기준/법령/특허) 열려 있으면 그 창의 '본문 검색' 칸으로만 그 본문 검색(261211-100)
        if self._content_panel is not None:
            try:
                from viewer.widgets import content_find as _cf
                _cf.set_mode(self.search_bar.mode())          # 261014-18(검색창 SOT §4.1·§12)
            except Exception:
                pass
            self._content_query = query
            self._open_content_find(query)
            return
        if getattr(self, "_photo_mode", False):
            self._photo_search(query)                 # 261104-4(사진 보기 SOT 4.24, R13): 사진 모드는 사진 정보 색인만
            return
        if not self._folder:
            self.status.showMessage(tr("폴더를 먼저 여세요."))
            return
        self._search_stop_prev()                      # 261129-13(검색창 SOT §4.5): 일찍 돌아가는 길(틀린 정규식·'-' 낱말뿐)도 앞 검색을 멈춘다
        self._search_within_keys = None               # 261204-34(§9.3): 결과 내 검색일 때만 아래에서 채운다
        # 261014-18(검색창 SOT §4.1): 대소문자·정규식 — 틀린 정규식이면 검색하지 않고 알린다
        mode = self.search_bar.mode()
        if mode and mode[1]:
            import re as _re
            try:
                _re.compile(query)
            except _re.error as e:
                self._on_search_finished(query, [])      # 261129-16(검색창 SOT §4.1): 앞 검색 결과를 남기지 않고 비운다('-' 낱말뿐과 같이)
                self.main_view.set_query("")
                self.search_bar.set_invalid(str(e))
                self.status.showMessage(tr('정규식이 틀렸습니다: {e}').format(e=e), 8000)
                return
        self.search_bar.set_invalid("")
        # 261204-34(검색창 SOT §9.3, 사용자 결정 '검색창 결과 내 체크'): 지금 결과 안에서 — 찾을 질의·바탕 쪽·파일
        within = self._search_within(query, mode)
        run_q = within["run"] if within else query
        if not (mode and mode[1]):
            from viewer.query import parse as _parse_q, NEG_ONLY_TEXT
            if _parse_q(run_q).neg_only:                 # 261117-30(검색창 SOT §4.2): '-' 낱말뿐 — 빈 결과와 까닭
                self._on_search_finished(query, [])
                self.main_view.set_query("")
                self.status.showMessage(tr(NEG_ONLY_TEXT), 8000)
                return
        if not follow:
            self._touch_recent_search(query, bool(mode and mode[0]), bool(mode and mode[1]))   # 261025-5 최근 검색어
        for _mv in self._mv:
            _mv.set_search_mode(mode)
        self.search_results.match_mode = mode          # 261204-34(§9.2): 조각 글 굵게도 같은 일치 규칙
        self._search_results_mode = mode               # 261204-34(§9.3): 다음 결과 내 검색이 바탕 질의를 이을지 본다
        if within:
            self._search_within_keys = within["keys"]
            self.status.showMessage(tr('결과 내 검색: {query!r}').format(query=run_q))
        else:
            self.status.showMessage(tr('검색 중: {query!r}').format(query=query))
        # 260828: 검색 범위(책갈피창 파일 목록)를 SQL 로 전달 — 영구(다중 폴더) 캐시에서
        #   LIMIT 이 다른 폴더 결과로 채워지지 않게. 없으면 전체.
        try:
            scope_paths = self.bookmark_tree.all_file_paths() or None
        except Exception:
            scope_paths = None
        # 261128-8(검색창 SOT §5.2): 범위 '파일'(기본) — 지금 본문의 PDF 하나. 연 PDF 가 없으면 폴더로
        self._search_scope_file = None
        self._search_no_move = bool(follow)
        if within:                                    # 261204-34(§9.3): 범위 단추 대신 바탕 결과의 파일
            scope_paths = list(within["files"])
        elif self.search_bar.scope() == "file":
            cur = self._search_current_pdf()
            if cur:
                scope_paths = [cur]
                self._search_scope_file = cur
            else:
                self.status.showMessage(tr('연 파일이 없어 폴더 전체에서 찾습니다: {query!r}').format(query=query))
        # 261129-1(검색창 SOT §4.5, 사용자 결정): 파일 차례로 찾아 찾은 것부터 묶음으로 — 앞 검색은 위 _search_stop_prev 가 멈췄다
        self._search_picked = False
        order = self._search_walk_order(scope_paths)
        if order is None:                                   # 범위를 모름(책갈피창이 비었다) — 종전처럼 색인 전체를 한 번에
            worker = SearchWorker(self._db_path, run_q, paths=scope_paths, mode=mode, token=self._search_token)
            worker.finished.connect(self._on_search_plain_done)
        else:
            worker = SearchFilesWorker(self._db_path, run_q, order, mode=mode, token=self._search_token)
            worker.batch.connect(self._on_search_batch)
            worker.finished.connect(self._on_search_stream_done)
            self._search_stream = worker
            self.search_results.begin_results(run_q)
            self._search_progress(0, len(order))
        worker.failed.connect(self._on_search_error)        # 261129-13: 토큰 — 앞 검색의 늦은 오류는 버린다
        worker.error.connect(self._on_index_db_error)       # 261009-14: 손상이면 복구(위 메시지를 덮는다)
        run_in_thread(worker, self._thread_keep)
        self.main_view.set_query(run_q)

    def _search_within(self, query: str, mode):
        """261204-34(검색창 SOT §9.3): '결과 내' 체크가 켜져 있으면 {"run": 찾을 질의, "keys": 바탕 (경로 키, 쪽), "files": 바탕 파일}.
        바탕 = 지금 결과 목록. 같은 글로 다시 찾으면(토글·범위) 처음 좁힐 때의 바탕을 다시 쓴다. 끄거나 결과가 없으면 None."""
        self._within_none = False
        if not self.search_bar.within():
            self._within_base = None
            return None
        w = getattr(self, "_within_base", None)
        if w is None or w["typed"] != query:
            base = list(getattr(self, "_last_results", None) or [])
            if not base:
                self._within_base = None
                self._within_none = True
                return None
            files, seen = [], set()
            for r in base:
                k = self._norm_path(r.file_path)
                if k not in seen:
                    seen.add(k); files.append(r.file_path)
            bm = getattr(self, "_search_results_mode", None)
            w = {"typed": query, "query": self.search_results.current_query(), "regex": bool(bm and bm[1]),
                 "keys": {(self._norm_path(r.file_path), int(r.page_index)) for r in base}, "files": files}
            self._within_base = w
        # 보통 검색이면 앞 질의와 AND(같은 쪽) — 정규식 글은 연산자로 잇지 않고 쪽만 겹친다.
        #   새 질의는 괄호로 싸지 않는다: 띄어쓰기 AND 가 가장 느슨해 그대로 이어도 같은 뜻이고, '(-낱말)' 처럼 NOT 뿐인 괄호는 해석기가 버린다(§4.2)
        plain = not (mode and mode[1]) and not w["regex"] and w["query"]
        run = "(%s) %s" % (w["query"], query) if plain else query
        return {"run": run, "keys": w["keys"], "files": w["files"]}

    def _search_stop_prev(self) -> None:
        """261129-13(검색창 SOT §4.5): 새 검색은 앞 검색을 멈춘다 — 세대를 올리고(늦은 묶음·끝은 버림) 묶음 검색은 cancel.
        범위를 모르는 SearchWorker 는 멈출 수 없어 토큰으로 그 늦은 '끝'·오류를 버린다."""
        self._search_token = getattr(self, "_search_token", 0) + 1
        old = getattr(self, "_search_stream", None)
        if old is not None:
            try:
                old.cancel()
            except RuntimeError:
                pass
        self._search_stream = None

    def _on_search_plain_done(self, token: int, query: str, results: list) -> None:
        """범위를 모르는 검색(SearchWorker)의 끝 — 지금 검색 것만(261129-13)."""
        if token != getattr(self, "_search_token", 0):
            return
        self._on_search_finished(query, results)

    def _search_walk_order(self, scope_paths):
        """261129-1(검색창 SOT §4.5): 찾는 차례 = 결과 목록 차례 — 이름순이면 파일 이름, 그 밖(책갈피 순·개수순)은 책갈피창 차례.
        범위를 모르면 None(종전 한 번에 찾기)."""
        if not scope_paths:
            return None
        import os as _os
        if self.search_results.sort_combo.currentData() == "name":
            return sorted(scope_paths, key=lambda p: _os.path.basename(str(p)).lower())
        try:
            files = self.bookmark_tree.ordered_pdf_files() or []
        except Exception:
            files = []
        want = {self._norm_path(p): p for p in scope_paths}
        out, seen = [], set()
        for p in files:
            k = self._norm_path(p)
            if k in want and k not in seen:
                out.append(want[k]); seen.add(k)
        out += [p for k, p in want.items() if k not in seen]
        return out

    def _search_keep(self, results: list) -> list:
        """범위로 거른다 — `_on_search_finished` 와 같은 규칙(261128-8 '파일' 범위 · 260616-3 책갈피 목록)."""
        keys = getattr(self, "_search_within_keys", None)
        if keys is not None:                         # 261204-34(§9.3): 결과 내 검색 — 바탕 결과에 있던 쪽만
            return [r for r in results if (self._norm_path(r.file_path), int(r.page_index)) in keys]
        sf = getattr(self, "_search_scope_file", None)
        if sf:
            nsf = self._norm_path(sf)
            return [r for r in results if self._norm_path(r.file_path) == nsf]
        if self._search_scope is not None:
            scope = self._search_scope
            return [r for r in results if self._norm_path(r.file_path) in scope]
        return list(results)

    def _on_search_batch(self, token: int, query: str, results: list, done: int, total: int) -> None:
        """261129-1(검색창 SOT §4.5): 묶음 — 목록 끝에 붙이고 상태줄에 진행. 옛 검색의 늦은 묶음은 버린다."""
        if token != getattr(self, "_search_token", 0):
            return
        self.search_results.append_results(self._search_keep(results))
        self._search_progress(done, total)

    def _search_progress(self, done: int, total: int) -> None:
        """상태줄 진행(§4.5) — 결과 내 검색이면 앞에 그렇다고 붙인다(261204-34, §9.3)."""
        if getattr(self, "_search_within_keys", None) is not None:
            self.status.showMessage(tr('결과 내 검색 — 찾는 중 {n}/{total} 파일').format(n=done, total=total))
        else:
            self.status.showMessage(tr('찾는 중 {n}/{total} 파일').format(n=done, total=total))

    def _on_search_stream_done(self, token: int, query: str, results: list) -> None:
        if token != getattr(self, "_search_token", 0):
            return
        self._search_stream = None
        self._on_search_finished(query, results, streamed=True)

    def _on_search_error(self, token: int, e: str) -> None:
        if token != getattr(self, "_search_token", 0):
            return                                   # 261129-13: 앞 검색의 늦은 오류 — 지금 검색을 건드리지 않는다
        self._search_stop_prev()                     # 뒤따르는 빈 '끝' 을 버린다
        self.status.showMessage(tr('검색 오류: {e}').format(e=e))

    def _on_search_mode_changed(self) -> None:
        """Aa·.* 를 바꾸면 검색어가 있을 때 다시 검색한다(검색창 SOT §9)."""
        q = self.search_bar.current_query()
        if q:
            self.action_search(q)
        else:
            self.search_bar.set_invalid("")

    def _on_search_finished(self, query: str, results: list, streamed: bool = False):
        # 260616-3: 검색 결과를 현재 책갈피 목록(파일)으로 한정. 261128-8(§5.2): '파일' 범위 — 그 파일 것만(책갈피창 목록 밖 파일이어도)
        results = self._search_keep(results)
        self._last_results = list(results)
        # 260827: 책갈피창 파일 시각 순서를 검색 결과 '책갈피 순' 정렬에 반영(폴더모드 포함)
        try:
            files = (self.bookmark_tree.ordered_pdf_files()
                     or self.bookmark_tree.all_file_paths() or [])
            self.search_results.set_bookmark_order({p: i for i, p in enumerate(files)})
        except Exception:
            pass
        # 261128-8(검색창 SOT §5.2): 지금 파일에 결과가 없으면 그 파일 줄 아래 '검색결과 없음' — 다른 파일로 옮기지 않는다
        cur = self._search_current_pdf()
        ncur = self._norm_path(cur) if cur else None
        empty = cur if (cur and not any(self._norm_path(r.file_path) == ncur for r in results)) else None
        if streamed:                             # 261129-1(§4.5): 묶음으로 붙여 왔다 — 같으면 그대로, 다르면 한 번 다시 그림
            self.search_results.finish_results(query, results, empty_file=empty)
        else:
            self.search_results.set_results(query, results, empty_file=empty)
        if getattr(self, "_search_within_keys", None) is not None:          # 261204-34(§9.3)
            self.status.showMessage(tr('결과 내 검색 완료: {n}개 페이지').format(n=len(results)), 5000)
        elif getattr(self, "_within_none", False):
            self._within_none = False
            self.status.showMessage(tr('결과 내 검색: 지금 결과가 없어 전체에서 찾았습니다 — {n}개 페이지').format(n=len(results)), 8000)
        else:
            self.status.showMessage(tr('검색 완료: {n}개 페이지').format(n=len(results)), 3000)
        no_move = getattr(self, "_search_no_move", False)
        self._search_no_move = False
        if no_move or empty:
            return                               # 파일을 열어 다시 찾음·지금 파일에 결과 없음 — 본문은 그대로
        if streamed and getattr(self, "_search_picked", False):
            return                               # 261129-1: 찾는 동안 사용자가 결과를 이미 눌렀다 — 자동 이동하지 않는다
        # 260827: 현재 파일의 현재 페이지 기준 '앞(이전 페이지)에서 가장 가까운' 결과를 선택·이동
        self._auto_select_search_result(results)

    def _auto_select_search_result(self, results: list) -> None:
        """검색 직후, 현재 본문 파일의 현재 페이지 기준으로 앞쪽(이전 페이지)에서 가장 가까운
        결과를 자동 선택하고 그 페이지로 이동. 현재 파일 결과가 없으면 표시 순서상 첫 결과."""
        if not results:
            return
        try:
            cur = self.main_view.current_file() if self.main_view else None
            cur_page = self.main_view.current_page() if self.main_view else 0
        except Exception:
            cur, cur_page = None, 0
        target = None
        if cur:
            ncur = self._norm_path(cur)
            same = [r for r in results if self._norm_path(r.file_path) == ncur]
            if same:
                before = [r for r in same if r.page_index <= cur_page]
                target = (max(before, key=lambda r: r.page_index) if before
                          else min(same, key=lambda r: r.page_index))
        if target is None:
            disp = self.search_results.get_displayed_results()
            target = disp[0] if disp else results[0]
        try:
            self.search_results.select_and_activate(target.file_path, target.page_index)
        except Exception:
            pass

    def action_export_search_excel(self):
        results = self.search_results.get_displayed_results()
        if not results:
            QMessageBox.information(self, tr("안내"), tr("검색 결과가 없습니다."))
            return
        try:
            from openpyxl import Workbook
        except ImportError:
            QMessageBox.warning(self, tr("openpyxl 필요"),
                tr("엑셀 내보내기에 openpyxl 패키지가 필요합니다.\npip install openpyxl"))
            return
        # M5: 파일명에 datetime 접두
        prefix = _dt.datetime.now().strftime("%y%m%d_%H%M_")
        default = f"{prefix}search_results.xlsx"
        out, _ = QFileDialog.getSaveFileName(self, tr("엑셀로 저장"), default, "Excel (*.xlsx)")
        if not out:
            return
        try:
            wb = Workbook()
            ws = wb.active
            ws.title = tr("검색결과")
            ws.append([tr("파일"), tr("페이지"), tr("매치수"), tr("스니펫")])
            for r in results:
                ws.append([r.file_name, r.page_index + 1, r.match_count, r.snippet])
            for col, w in zip("ABCD", [40, 10, 10, 80]):
                ws.column_dimensions[col].width = w
            wb.save(out)
            self.status.showMessage(tr('엑셀 저장: {out}').format(out=out), 4000)
        except Exception as e:
            QMessageBox.warning(self, tr("엑셀 저장 실패"), str(e))

    def _on_search_screenshot_requested(self):
        """v1.6.1 S5 / v1.6.2: 검색결과 리스트의 모든 매치 페이지를 일괄 스크린샷.

        v1.6.2 변경:
         - 결과 개수가 `screenshot_max` 한도를 초과하면 한도를 자동으로 확장
           (현재 보유 카드 + 결과 개수 ≥ 한도가 되도록) — 261211-55: `SHOT_MAX_LIMIT` 까지, 결과도 앞에서 그만큼만.
         - 직전 메인 push (히스토리) 로직 제거.
        """
        results = self.search_results.get_displayed_results()
        if not results:
            QMessageBox.information(self, tr("안내"), tr("검색 결과가 없습니다."))
            return

        # 261211-55(스크린샷 SOT §6, 사용자 결정 '1000장'·'앞에서 상한까지만'): 위 한계 SHOT_MAX_LIMIT —
        #   카드마다 약 80KB 라 종전처럼 결과 수만큼 한도를 올리면 상한 없는 캐시가 된다(응답성 SOT §9.2).
        from viewer.widgets.strip import SHOT_MAX_LIMIT
        total = len(results)
        if total > SHOT_MAX_LIMIT:
            results = results[:SHOT_MAX_LIMIT]
            text = tr('검색 결과 {n} 페이지 중 앞 {m} 페이지를 캡처합니까?\n(캡처창은 {limit}장까지입니다. 시간이 걸릴 수 있습니다.)').format(
                n=total, m=len(results), limit=SHOT_MAX_LIMIT)
        else:
            text = tr('검색 결과 {n} 페이지를 모두 캡처합니까?\n(시간이 걸릴 수 있습니다.)').format(n=total)
        ret = QMessageBox.question(
            self, tr("일괄 캡처"),             # 261205-3(디자인 SOT §2.25 R4): 표기 '캡처' 하나 — 이 함수의 '캡쳐' 글 모두
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ret != QMessageBox.StandardButton.Yes:
            return                            # 261211-55: [아니요] 면 한도를 올리지 않는다(종전에는 묻기 전에 올렸다)

        needed = self.shot_strip.list.count() + len(results)
        current_max = self.shot_strip.max_items()
        if needed > current_max:
            new_max = min(SHOT_MAX_LIMIT, max(needed, current_max + len(results)))
            if new_max > current_max:
                self._prefs["screenshot_max"] = int(new_max)
                self.shot_strip.set_max_items(new_max)
                self.status.showMessage(
                    tr('캡처 한도를 {current_max} → {new_max} 로 자동 확장').format(current_max=current_max, new_max=new_max), 4000
                )

        # 260906-9(응답성 SOT §6): 종전에는 `BusyCursor` + `processEvents()` 루프였다 —
        #   페이지마다 PDF 를 열고 렌더하므로 수백 장이면 몇 분이고, 그동안 창은
        #   **멈춘 것으로 보이며 멈출 방법도 없었다**. 이 반복은 `_load_main`·
        #   `action_screenshot` 이 둘 다 UI 를 만지므로 워커로 옮길 수 없다 →
        #   §6 이 허용하는 형태(진행 표시 + **취소**)로 바꾼다.
        from viewer.widgets.progress_dialog import ProgressDialog
        # v1.6.6: 결과를 만든 실제 검색어를 전달해야 형광펜(D2/C1)이 적용됨.
        q = self.search_results.current_query()
        dlg = ProgressDialog(tr("일괄 캡처 중…"), tr("취소"), 0, len(results), self)
        dlg.setWindowTitle(tr("일괄 캡처"))
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(400)       # 금방 끝나면 깜빡이지 않는다
        dlg.setAutoClose(True)
        done = 0
        try:
            for i, r in enumerate(results, 1):
                if dlg.wasCanceled():
                    break
                item = HistoryItem(r.file_path, r.page_index, q, "search")
                self._load_main(item, sync=True)       # 261108-22(§4.9): 열고 곧바로 찍는다 — 데우지 않는다
                self.action_screenshot()
                done = i
                dlg.setLabelText(tr('일괄 캡처 {i} / {n}\n{name}').format(i=i, n=len(results), name=Path(r.file_path).name))
                dlg.setValue(i)           # setValue 가 이벤트를 처리한다(취소 반응)
            if done < len(results):
                self.status.showMessage(tr('일괄 캡처 취소됨: {done} 장').format(done=done), 5000)
            else:
                self.status.showMessage(tr('일괄 캡처 완료: {done} 장').format(done=done), 5000)
        finally:
            dlg.close()

    # ===== 메인 전환 (v1.6.2 — 히스토리 push 로직 제거) ================
    def _capture_main_state(self) -> Optional[HistoryItem]:
        """현재 메인 뷰어 상태를 HistoryItem 으로 스냅샷 (last_main 저장용)."""
        if self._current_main is None:
            return None
        cur_page = self.main_view.current_page() if self.main_view.current_file() else (
            self._current_main.page_index or 0)
        return HistoryItem(
            file_path=self._current_main.file_path,
            page_index=cur_page,
            query=self._current_main.query,
            origin=self._current_main.origin,
            label=self._current_main.label,
        )

    def _load_main(self, item: HistoryItem, then=None, sync: bool = False):
        """메인 뷰어(활성 창)에 항목 로드 — 열기 길 하나(파일 열기·최근·끌어 놓기·명령줄·책갈피·저장 뒤 다시 열기).

        261108-22(응답성 SOT §4.9): **처음 보는 PDF** 는 메인에서 바로 열지 않는다 — 261130-6: '처음 보는' = 방금(`WARM_FRESH_S`)
        데우거나 연 것이 아닌 것(한 번 연 파일도 30초 뒤 메인 `fitz.open` 1.08초 — soak4). 백신이 막 보게 된 파일을 검사하는
        동안 `fitz.open` 이 GIL 을 쥔 채 1초 넘게 선다(beta.8 설치본 T1 1.72초). 배경에서 파이썬 `read` 로 한 번 훑어(데우기)
        검사를 먼저 치르고, 끝나면 **그 창에** 종전대로 연다(`_load_main_now`). 그동안 창·책갈피창은 그대로 움직이고
        본문은 '여는 중'(빈 창이면 안내 글, 앞 문서가 있으면 그대로 둔다). 그 사이 같은 창에 다른 것을 열면 앞 것은 버린다.
        `then` 은 열기를 마친 뒤(바로 열었으면 곧바로) 부른다 — 연 문서에 기대는 뒤처리는 여기에.
        `sync=True` 는 데우지 않고 바로 연다(차례대로 열고 곧바로 찍는 일괄 캡쳐 — §4.9 '고치지 않은 곳')."""
        self._stop_read_for_open(item.file_path)          # 261210-7(영상·음성 SOT §1.3 '다른 파일을 열면')
        pane = self._active_pane if self._active_pane in (0, 1) else 0
        toks = self.__dict__.setdefault("_cold_tok", [0, 0])
        toks[pane] += 1                                   # 이 창의 앞 '여는 중' 은 낡았다
        held = self.__dict__.get("_release_cold")
        if held:                                          # 261201-30: 놓아 주기가 거둔 이 창의 열기도 낡았다
            for _k in [k for k, v in held.items() if v[0] == pane]:
                held.pop(_k, None)
        pend = self.__dict__.setdefault("_cold_pending", {})
        if pend.pop(pane, None) is not None:
            try:
                self._mv[pane].set_empty_hint(None)
            except Exception:
                pass
        path = Path(item.file_path)
        from viewer import video_io
        if not sync and video_io.is_video(str(path)):
            # 261211-112(동영상 보기 SOT §6.1): 처음 보는 동영상은 정보 읽기(ffmpeg — 느린 드라이브면 길다)를 배경에서 먼저, 끝나면 연다
            from viewer import video_doc
            if not video_doc.info_ready(path):
                self._open_cold(pane, toks[pane], item, then)
                return
        if not sync and path.suffix.lower() == ".pdf":
            from viewer.workers import is_warm
            if not is_warm(path):
                self._open_cold(pane, toks[pane], item, then)
                return
        self._trail_mute = bool(sync)                     # 261211-207: 차례로 열고 찍는 일괄 캡처는 보던 자리가 아니다
        try:
            self._load_main_now(item)
        finally:
            self._trail_mute = False
        if then is not None:
            then()

    def _stop_read_for_open(self, path) -> None:
        """261210-7(영상·음성 SOT §1.3 '다른 파일을 열면', 사용자 지시 "읽다가 다른 파일을 열면 읽기를 중단하도록"): 본문 읽기 중에
        **읽는 파일과 다른 파일**을 열면 곧바로 멈춘다 — 열기 길은 모두 `_load_main` 을 지난다(책갈피·최근·끌어 놓기·명령줄·다른 창 넘김).
        처음 보는 PDF 는 데우는 동안(§4.9)에도 읽던 소리가 이어졌다 — 데우기 전에 멈춘다. 종전(260606)에는 `_load_main_now` 에서 단어장 파일
        (`_study_pdf`)과만 견줘, 단어장 자리가 읽는 파일과 다르면(2분할의 다른 창을 누른 뒤 등) 멈추지 않았다.
        같은 파일을 다시 여는 것(저장 뒤 다시 열기 `_open_saved_file`·같은 항목 다시 누름)은 멈추지 않는다 — 읽던 자리를 잃지 않게."""
        ra = getattr(self, "read_aloud", None)
        try:
            if ra is None or not ra.is_active():
                return
            cur_read = ra._v.current_file()
            if cur_read and os.path.normcase(os.path.abspath(str(cur_read))) != os.path.normcase(os.path.abspath(str(path))):
                ra.stop()
        except Exception:
            pass

    def _main_opening(self) -> bool:
        """261108-22: 어느 창이든 처음 보는 PDF 를 데우는 중(아직 본문에 열지 않음)이면 True."""
        return bool(getattr(self, "_cold_pending", None))

    def _open_cold(self, pane: int, tok: int, item: HistoryItem, then) -> None:
        """261108-22(§4.9): 배경 데우기를 걸고 돌아온다 — 끝나면 `_on_cold_warmed`."""
        from viewer.workers import WarmReadWorker, run_in_thread
        name = Path(item.file_path).name
        self._cold_pending[pane] = (item, then, bool(getattr(self, "_photo_mode", False)))
        mv = self._mv[pane]
        try:
            if not mv.current_file():
                mv.set_empty_hint(tr("여는 중…\n{name}").format(name=name))
        except Exception:
            pass
        self.status.showMessage(tr('여는 중: {name}').format(name=name))
        from viewer import video_io
        if video_io.is_video(str(item.file_path)):        # 261211-112: 동영상은 정보 읽기로 데운다(video_doc)
            from viewer.video_doc import VideoWarmWorker
            w = VideoWarmWorker(str(item.file_path), tok)
        else:
            w = WarmReadWorker(str(item.file_path), tok)
        w.done.connect(lambda t, p=pane: self._on_cold_warmed(p, t))
        run_in_thread(w, self.__dict__.setdefault("_cold_keep", []))

    def _on_cold_warmed(self, pane: int, tok: int) -> None:
        """261108-22(§4.9): 데우기가 끝났다 — 낡았으면(그 창에 다른 것을 열었다·창이 사라졌다·모드가 바뀌었다) 버리고,
        아니면 **그 창에** 종전대로 연다(활성 창이 바뀌었으면 잠깐 그 창으로 갔다가 되돌린다)."""
        if self._cold_tok[pane] != tok:
            return
        rec = self._cold_pending.pop(pane, None)
        if rec is None:
            return
        item, then, photo = rec
        try:
            self._mv[pane].set_empty_hint(None)
        except Exception:
            pass
        if (pane == 1 and not getattr(self, "_split_on", False)) or photo != bool(getattr(self, "_photo_mode", False)):
            return
        act = self._active_pane
        if act != pane:
            self._set_active_pane(pane)
        try:
            self._load_main_now(item)
            if then is not None:
                then()
        finally:
            if act != pane and self._active_pane == pane:
                self._set_active_pane(act)

    def _cold_follow(self, pairs) -> None:
        """261201-26(응답성 SOT §4.9, 책갈피창·저장 SOT §4.7.14): 데우는 중인 열기가 파일 작업을 따라간다 — 경로를 들고 있어서
        종전에는 데우기가 끝날 때 옛(없는) 경로로 열렸다. pairs = [(old, new), ...] — new 가 있으면 그 창에 새 경로로 **다시 데워**
        열고(옛 데우기는 낡은 것), new 가 "" 면(지움) 그 열기를 버린다. 같은 경로(실패 — 원본 그대로)는 그대로 둔다.
        261201-30: 놓아 주기가 거둔 열기(`_release_cold`)는 여기서 새 경로로(실패면 원래 경로로) 다시 데워 연다 — 지웠으면 버린다."""
        from dataclasses import replace
        from viewer.pathutil import norm_key
        held = self.__dict__.get("_release_cold")
        if held:
            photo_now = bool(getattr(self, "_photo_mode", False))
            for o, n in pairs:
                rec = held.pop(norm_key(str(o)), None) if o else None
                if rec is None or not n:
                    continue
                hp, hitem, hthen, hphoto = rec
                if hphoto != photo_now or (hp == 1 and not getattr(self, "_split_on", False)):
                    continue
                htoks = self.__dict__.setdefault("_cold_tok", [0, 0])
                htoks[hp] += 1
                self._open_cold(hp, htoks[hp], replace(hitem, file_path=str(n)), hthen)
                self._cold_pending[hp] = (self._cold_pending[hp][0], hthen, hphoto)
        pend = self.__dict__.get("_cold_pending")
        if not pend:
            return
        moves = {norm_key(str(o)): (str(n) if n else "") for o, n in pairs if o}
        for pane, (item, then, photo) in list(pend.items()):
            new = moves.get(norm_key(str(item.file_path)))
            if new is None or (new and norm_key(new) == norm_key(str(item.file_path))):
                continue
            toks = self.__dict__.setdefault("_cold_tok", [0, 0])
            toks[pane] += 1                               # 옛 경로 데우기는 낡았다
            pend.pop(pane, None)
            if new:
                self._open_cold(pane, toks[pane], replace(item, file_path=new), then)
                self._cold_pending[pane] = (self._cold_pending[pane][0], then, photo)
            else:
                try:
                    self._mv[pane].set_empty_hint(None)
                except Exception:
                    pass
                self.status.clearMessage()

    def _release_unopened(self, path: str) -> None:
        """261201-30(응답성 SOT §4.9, 책갈피창·저장 SOT §4.7.14): 놓아 주기 — 아직 본문에 열지 않은 그 파일도 놓는다. 데우는 중인 열기와
        책갈피창이 아직 내보내지 않은 이동(`_pending_nav`·표지 먼저 `_quick_pend`)을 거두어 `_release_cold` 에 둔다 — 그대로 두면
        데우기가 끝날 때 그 파일을 열어 다시 쥐어 옮기기·이름 바꾸기가 `WinError 32` 로 실패했다. 작업이 끝나면 `_cold_follow` 가 연다."""
        from viewer.pathutil import norm_key
        k = norm_key(str(path))
        held = self.__dict__.setdefault("_release_cold", {})
        photo = bool(getattr(self, "_photo_mode", False))
        pend = self.__dict__.get("_cold_pending") or {}
        for pane, rec in list(pend.items()):
            if norm_key(str(rec[0].file_path)) != k:
                continue
            self.__dict__.setdefault("_cold_tok", [0, 0])[pane] += 1     # 데우기가 끝나도 열지 않는다
            pend.pop(pane, None)
            try:
                self._mv[pane].set_empty_hint(None)
            except Exception:
                pass
            held[k] = (pane, rec[0], rec[1], rec[2])
        act = self._active_pane if self._active_pane in (0, 1) else 0
        # 261201-35: 그 이동을 내보낸 책갈피창의 창 — 위 = 활성 창, 아래 = 창 1(`_on_bookmark_activated_right` 와 같게)
        for bt, pane in ((getattr(self, "bookmark_tree", None), act), (getattr(self, "bookmark_tree_right", None), 1)):
            if bt is None:
                continue
            for got in (bt.__dict__.get("_pending_nav_v"), bt.__dict__.get("_quick_pend")):
                if not got or norm_key(str(got[0])) != k:
                    continue
                if got is bt.__dict__.get("_pending_nav_v"):
                    bt.__dict__["_pending_nav_v"] = None
                else:
                    bt._quick_cancel()
                held.setdefault(k, (pane, HistoryItem(str(got[0]), int(got[1] or 0), "", "bookmark"), None, photo))

    def _load_main_now(self, item: HistoryItem):
        """메인 뷰어에 항목 로드 (BusyCursor). 261108-22: 직접 부르지 않는다 — `_load_main` 이 데운 PDF·그림·`sync=True` 만 보낸다."""
        _from = self.main_view.place() if self.main_view else None     # 261211-207(입력 SOT §3.2.8): 떠나는 자리
        # 260609-23(J2): 편집모드 미저장 변경 + 다른 파일 이동 → 저장 확인
        try:
            # 260902-6(사용자 보고): 썸네일 페이지 삭제/이동(page edits)도 미저장 변경이다 —
            #   종전엔 page_meta(_edit_dirty)만 봐서 페이지를 지운 뒤 다른 파일로 가면 그냥
            #   지나가 편집이 버려졌다.
            meta_dirty = self._in_edit() and self._edit_snap is not None and self._edit_dirty
            page_dirty = self._in_edit() and self._page_edits_dirty(since_open=True)   # 261115-3: 연 뒤 생긴 것만
            if meta_dirty or page_dirty:
                cur = self.main_view.current_file() if self.main_view else None
                tgt = str(Path(item.file_path))
                if cur and str(Path(cur)) != tgt:
                    choice = self._confirm_edit_save(switching=True)
                    if choice == "cancel":
                        return                      # 이동 취소(현재 파일 유지)
                    if choice == "save":
                        if page_dirty and self._save_page_edits_for(cur) is False:   # 현재 파일 기준(트리 선택은 이미 새 파일)
                            return                  # 261211-214(§4.7.33): 저장하지 못했다 — 옮기면 편집을 잃는다
                        if meta_dirty:
                            self._commit_edit()
                    else:
                        if meta_dirty:
                            self._restore_edit()
                        if page_dirty:
                            self._discard_page_edits(cur)
                    self._edit_snap = None
                    self._snapshot_edit()           # 새 파일 편집 기준 재설정
        except Exception:
            pass
        # 260606: 다른 파일을 열면 기존 읽기(본문/단어장 자동읽기) 중지
        self._stop_read_for_open(item.file_path)          # 261210-7: 데우지 않고 곧바로 여는 길도(같은 판정 — 이미 멈췄으면 그대로)
        try:
            new_path = str(Path(item.file_path))
            if self._study_pdf and str(self._study_pdf) != new_path:
                if self.study_panel.is_playing():
                    self.study_panel.set_playing(False)
                    self._stop_autoread()
        except Exception:
            pass
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
        self.status.showMessage(tr('로딩 중: {name}').format(name=Path(item.file_path).name))
        try:
            path = Path(item.file_path)
            # 261114-5(응답성 SOT §4.7 ⑤): 책갈피창 파일 옮김 '표지 먼저' — 본문 첫 쪽만, 썸네일·텍스트 창·정보 줄·서명 확인은 멈춘 뒤
            quick = bool(getattr(item, "quick", False)) and path.suffix.lower() == ".pdf"
            if quick:
                self._quick_begin(self._active_pane, path)
            else:
                self._quick_end()
            if path.suffix.lower() == ".pdf":
                _rp = self._rh_resume_page(item)         # 261205-54(열람 이력 SOT §3): 쪽을 정하지 않은 열기 — 지난번 본 쪽
                try:
                    ok = self.main_view.load_document(
                        path, page_index=(_rp if _rp is not None else (item.page_index or 0)), query=item.query
                    )
                except Exception:                # 261130-6(응답성 SOT §4.9): 손상·PDF 아닌 파일 — 데운 뒤 슬롯에서 열므로 예외를 내보내지 않고 앞 문서 유지
                    self.status.showMessage(tr("PDF 를 열 수 없습니다: {name}").format(name=path.name), 6000)
                    return
                if ok is False:                  # 260611-64: 암호 입력 취소 → 기존 화면 유지
                    self.status.showMessage(tr("암호 입력이 취소되었습니다."), 2500)
                    return
                try:
                    from viewer.workers import note_warm
                    note_warm(path)              # 261108-22(§4.9): 연 파일 — 다시 열 때는 데우지 않는다
                except Exception:
                    pass
                self._mirror_tags_readback(path)   # 261204-14(태그 SOT §6.1 ⑦): 옆 파일 없이 옮긴 PDF 의 태그 되읽기
                try:                             # 261115-3(§4.7.16): 연 순간의 저장 전 크롭·회전 — 옮길 때 이것과 견준다
                    self.__dict__.setdefault("_open_pending_base", {})[os.path.normcase(str(path))] = self._pending_sig(path)
                except Exception:
                    pass
                if quick:
                    self.page_thumbs.hold_render()             # 261114-5: 썸네일은 옮김이 멈춘 뒤(`_quick_thumbs_fire`)
                elif self.page_thumbs.is_render_held():
                    self.page_thumbs.release_render(False)
                self._pages_keep_loaded(but=path)      # 261211-246: 다른 파일이 실려 있으면(2단에서 늦게 연 옆 창) 그 쪽 편집을 보관하고
                self.page_thumbs.load_document(path)
                # 261114-5·-11: 본문이 막 그린 쪽은 썸네일이 다시 그리지 않는다(작은 그림 수만 개로 깐 쪽은 한 번 그리기 0.9초 — TRB9.pdf)
                self.page_thumbs.seed_page(self.main_view.current_page(), self.main_view.current_page_pixmap())
                self._hist_pages_baseline()            # 261012-10(§4.6.8): 쪽 편집 되돌리기 기준
                self._pages_put_back(path)             # 261211-214: 보관한 저장 전 쪽 편집
                # 260902-6(사용자 보고): 이전 파일로 넘어가면 본문은 마지막 쪽인데 썸네일은
                #   맨 위(row -1)에 머물렀다 — load_document 의 pageChanged 가 썸네일 재로드
                #   **전에** 나가 select_page 가 옛 문서에 떨어져 무시된 것. 재로드 뒤 다시 맞춘다.
                try:
                    self.page_thumbs.select_page(self.main_view.current_page())
                except Exception:
                    pass
                self._study_pdf = path           # 단어장 컨텍스트
                self._rh_opened(self._active_pane, path, item)   # 261205-54(열람 이력 SOT §2): 세션 시작·이어 가기
                self._notes_doc_changed()        # 261211-57(노트 SOT §5.1): 노트창은 연 문서의 노트로
                # 261103-12(응답성 SOT §4.4): 단어장 창이 보일 때만 — 숨은 창 때문에 메인이 사전·NLTK 를
                #   읽지 않는다(빌드 측정 9.35초 정지). 보이게 되면 shownChanged 가 그 쪽으로 다시 그린다.
                if self.study_panel.isVisible() and not quick:   # 261114-5: 표지 먼저면 멈춘 뒤(`_lite_follow` → 단어장)
                    self._refresh_study_panel(item.page_index or 0)
                else:
                    self.main_view.set_hover_words([])
                    self._apply_vocab_marks(item.page_index or 0, [])
            elif self._pane_photo_kind() and path.suffix.lower() == ".zip":
                if self._mix_pane(self._active_pane):   # 261116-13(사진 보기 SOT §4.47): 섞은 칸은 보기 중심
                    self.status.showMessage(tr("zip 은 사진 모드에서 볼 수 있습니다."), 4000)
                    return
                self._photo_open_zip(path)            # 261104-4(사진 보기 SOT 4.24): 사진이 든 zip — 꺼내 썸네일 줄에
                return
            elif self._pane_photo_kind() and self._is_pix_path(path):   # 261116-13: 섞은 사진 칸도(사진 보기 SOT §4.47) · 261211-103: 동영상도
                # 261104-2(사진 보기 SOT 4.4 (다)): 사진 모드 — 사진 문서로(경로는 원본, 그림은 Pillow 로 필요한 크기만)
                from viewer.photo_doc import PhotoFormatMissing
                try:
                    self.main_view.load_document(path, page_index=0)
                except PhotoFormatMissing:
                    self.status.showMessage(tr("이 형식을 읽는 구성 요소가 없습니다: {name}").format(name=path.name), 6000)
                    return
                except (ValueError, OSError):
                    # 확장자만 그림이고 내용이 아닌 파일(아이폰 라이브 포토의 영상이 .JPG 이름으로 — 사용자 표본) 등
                    self.status.showMessage(tr("그림을 읽을 수 없습니다: {name}").format(name=path.name), 6000)
                    return
                self._photo_after_open(path)
            else:
                self.main_view.load_image(path)
                # 260901: 리스트만 비우면 '같은 파일' 가드에 걸려, 원본 PDF 로 돌아왔을 때
                #   썸네일이 영영 비어 있었다 → 상태까지 초기화(핸들도 해제).
                self._pages_keep_loaded()              # 261211-246: 2단 옆 창의 저장 전 쪽 편집
                self.page_thumbs.clear_document()
            self._current_main = item
            self._doc_info_refresh(self._active_pane)          # 261107-3: 그림 보기(load_image)는 쪽 신호가 없다
            self.status.showMessage(tr('로드 완료: {name}').format(name=path.name), 2500)
            self._update_title()                               # 260825: 현재 파일명 제목 반영
            self._refresh_page_hyperlinks(self._active_pane)   # 260609-3
            if path.suffix.lower() == ".pdf":
                self._refresh_hidden_ui(str(path))             # 260609-14(D5)
                self._push_nav_filter()                        # 260609-26: 필터 페이지 제한
                # 260609-27: 책갈피가 필터 밖 페이지면 아래쪽 첫 보이는 페이지로 스냅(+책갈피 동기화)
                mv = self.main_view
                if (mv and mv._nav_pages
                        and mv._current_page not in set(mv._nav_pages)):
                    mv.go_to_page(mv._current_page)
            self._apply_doc_permissions()              # 260618-1: 권한 기반 UI 활성/비활성
            if path.suffix.lower() == ".pdf":
                self._search_follow_file(item)         # 261128-8(검색창 SOT §5.2): '파일' 범위 — 새 파일에서 다시 찾기
            if quick:                                  # 261114-5: 서명 확인은 옮김이 멈춘 뒤(`_quick_rest_fire`) — 앞 파일 띠는 지운다
                try:
                    _band = getattr(self.main_view, "sign_band", None)
                    if _band is not None:
                        _band.clear()
                except Exception:
                    pass
            else:
                self._sign_on_doc_loaded()             # 보안 SOT §5: 서명된 문서면 배경 검증 → 띠
            # 260618-23: 책갈피 트리(상=좌/하=우) 표시/숨김만 갱신. **폴더는 바꾸지 않음** —
            #   상단 트리에서 하위폴더 파일을 클릭해도 그 창의 폴더(=열었던 폴더)는 유지.
            #   폴더 변경은 '폴더/파일 열기'(open_folder/open_pdf)에서만 일어남.
            if self._active_pane == 1 and getattr(item, "origin", "") != "screenshot":
                self.bookmark_tree_right.leave_shot_list()   # 261115-27(§4.7.26): 오른쪽 창에 컷이 아닌 것 — 원래 목록으로
            self._sync_right_pane_bookmark()
            if not item.trail:                         # 261211-207: 다른 문서·책갈피로 건너뜀 — 떠난 자리를 남긴다
                _bt = self.bookmark_tree_right if self._active_pane == 1 else self.bookmark_tree
                _kind = ("search" if item.origin == "search" else
                         "browse" if item.origin == "bookmark" and getattr(_bt, "nav_by_key", False) else "open")
                self._trail_jumped(self._active_pane, _kind, _from, self.main_view.place())
        finally:
            QApplication.restoreOverrideCursor()

    def _on_bookmark_activated(self, file_path: str, page_index: int):
        # 260618-22: 상단 책갈피 → 좌측 창(2단이면 좌측 활성화 후 로드)
        if getattr(self, "_split_on", False):
            self._set_active_pane(0)
        self._load_main(HistoryItem(file_path, page_index, "", "bookmark",
                                    quick=self._quick_wanted(self.bookmark_tree, file_path),
                                    resume=self.bookmark_tree.last_nav_resume()))   # 261205-54: 파일 줄 누름

    def _on_bookmark_activated_right(self, file_path: str, page_index: int):
        """260618-22: 하단 책갈피 → 우측 창에 열기."""
        if self.bookmark_tree_right.in_shot_list():      # 261115-27(§4.7.26): 컷 목록 줄 = 스트립에서 누른 것과 같은 길
            i = self.shot_strip.index_of_path(file_path)
            if i >= 0:
                self.shot_strip.activate_index(i)
                return
        self._set_active_pane(1)
        self._load_main(HistoryItem(file_path, page_index, "", "bookmark",
                                    quick=self._quick_wanted(self.bookmark_tree_right, file_path),
                                    resume=self.bookmark_tree_right.last_nav_resume()))   # 261205-54

    # ===== 261114-5(응답성 SOT §4.7 ⑤, 사용자 지시·결정): 책갈피창 파일 옮김 — 표지 먼저, 나머지는 멈춘 뒤 =====
    QUICK_THUMBS_MS = 150     # 옮김이 이만큼 멈추면 보이는 썸네일
    QUICK_REST_MS = 450       # 이만큼 멈추면 나머지(한 화면 아래 썸네일·문서 정보 줄·서명 확인)

    def _quick_wanted(self, tree, file_path) -> bool:
        """책갈피창이 '표지 먼저' 로 내보낸 옮김인가 — 이미 그 창에 열린 파일이면 종전대로(다시 여는 일은 같다)."""
        try:
            if not tree.last_nav_quick():
                return False
            from viewer.pathutil import norm_key
            cur = self.main_view.current_file() if self.main_view else None
            return not (cur and norm_key(str(cur)) == norm_key(str(file_path)))
        except Exception:
            return False

    def _quick_holds(self, pane: int) -> bool:
        """그 창이 '표지 먼저' 로 연 뒤 뒤처리를 미루고 있나 — 텍스트 창·문서 정보 줄이 묻는다."""
        q = self.__dict__.get("_quick_cur")
        return bool(q) and q[0] == pane

    def _quick_begin(self, pane: int, path) -> None:
        self._quick_cur = (pane, str(path))
        for name, ms, fn in (("_quick_thumbs_t", self.QUICK_THUMBS_MS, self._quick_thumbs_fire),
                             ("_quick_rest_t", self.QUICK_REST_MS, self._quick_rest_fire)):
            t = self.__dict__.get(name)
            if t is None:
                t = QTimer(self)
                t.setSingleShot(True)
                t.timeout.connect(fn)
                setattr(self, name, t)
            t.start(ms)                                   # 옮길 때마다 다시 — 멈춘 뒤에만 돈다

    def _quick_end(self) -> None:
        """보통 열기·뒤처리 끝 — 미룬 것이 없다."""
        self._quick_cur = None
        for name in ("_quick_thumbs_t", "_quick_rest_t"):
            t = self.__dict__.get(name)
            if t is not None:
                t.stop()

    def _quick_thumbs_fire(self) -> None:
        if self.__dict__.get("_quick_cur") and self.page_thumbs.is_render_held():
            self.page_thumbs.release_render(True)         # 보이는 칸만 먼저(사용자 지시 '화면에 1차로 보이는 썸네일')

    def _quick_rest_fire(self) -> None:
        q = self.__dict__.get("_quick_cur")
        self._quick_cur = None
        try:
            self.page_thumbs.release_render(False)        # 한 화면 아래까지 — 종전 미리 그리기
        except Exception:
            pass
        if not q:
            return
        pane, path = q
        mv = self._mv[pane] if pane < len(self._mv) else None
        try:
            from viewer.pathutil import norm_key
            if mv is None or not mv.current_file() or norm_key(str(mv.current_file())) != norm_key(path):
                return                                    # 그 사이 다른 것을 열었다 — 그 열기가 제 일을 했다
        except Exception:
            return
        self._doc_info_refresh(pane)                      # 쪽 낱말은 쓸 때 읽는다(261114-11, MainView._render_current)
        if pane == self._active_pane:
            try:
                self._sign_on_doc_loaded()
            except Exception:
                pass

    def _on_file_password_entered(self, file_path: str):
        """260618-1: 책갈피창 우클릭 '암호 입력' 성공 — 그 파일이 현재 열려 있으면
        새 암호(권한)로 다시 로드해 권한 기반 UI 활성/비활성을 갱신."""
        try:
            cur = self.main_view.current_file() if self.main_view else None
            if cur and str(Path(cur)) == str(Path(file_path)):
                page = self.main_view._current_page if self.main_view else 0
                self._load_main(HistoryItem(file_path, page, "", "bookmark"))
            else:
                self._apply_doc_permissions()
        except Exception:
            pass

    def _apply_doc_permissions(self):
        """260618-1: 현재 문서의 권한(permissions)에 따라 인쇄·편집·복사·스크린샷·병합 UI
        활성/비활성. 비암호화·전체권한 문서는 모두 허용. 권한 정보가 없으면 허용."""
        can_print = can_copy = can_modify = True
        try:
            mv = self.main_view
            cur = mv.current_file() if mv else None
            if cur and str(cur).lower().endswith(".pdf") and getattr(mv, "_doc", None) is not None:
                import fitz
                live = mv._doc.doc
                perm = int(getattr(live, "permissions", -1))
                if perm != -1:
                    can_print = bool(perm & fitz.PDF_PERM_PRINT)
                    can_copy = bool(perm & fitz.PDF_PERM_COPY)
                    can_modify = bool(perm & fitz.PDF_PERM_MODIFY)
        except Exception:
            can_print = can_copy = can_modify = True
        self._perm_can_print = can_print
        self._perm_can_copy = can_copy
        self._perm_can_modify = can_modify
        # 인쇄
        try:
            self._sc_act_print.setEnabled(can_print)
        except Exception:
            pass
        # 편집(책갈피 편집)
        try:
            self.bookmark_tree.btn_edit.setEnabled(can_modify)
            # 260822: 시작 시 1회 — 설정의 '시작 모드'가 편집이면 편집모드로 진입
            if (can_modify and not getattr(self, "_open_mode_applied", False)
                    and self._prefs.get("open_edit_mode", True)
                    and not self.bookmark_tree.is_edit_mode()):
                self._open_mode_applied = True
                self.bookmark_tree.btn_edit.setChecked(True)
            elif can_modify:
                self._open_mode_applied = True
        except Exception:
            pass
        # 스크린샷 — 내용 복사(추출) 권한 기준
        #   261024-1(디자인 SOT §2.9): 종전 패널 단추만 껐다 — 이제 단추가 메뉴 액션 자체라 메뉴·모음·세부 줄이 함께 꺼진다
        for b in ((getattr(self, "_view_acts", {}) or {}).get("shot"),):
            if b is not None:
                try:
                    b.setEnabled(can_copy)
                except Exception:
                    pass
        # PDF 병합 — 변경(조립) 권한 기준 (메뉴·단추·Ctrl+M + 책갈피창 우클릭 병합)
        b = getattr(self, "_sc_act_merge", None)
        if b is not None:
            try:
                b.setEnabled(can_modify)
            except Exception:
                pass
        try:
            self.bookmark_tree.set_merge_allowed(can_modify)
        except Exception:
            pass
        # 텍스트 복사(Ctrl+C·우클릭) — 메인 뷰에 복사 허용 여부 전달
        try:
            if hasattr(self.main_view, "set_copy_allowed"):
                self.main_view.set_copy_allowed(can_copy)
        except Exception:
            pass
        # 261104-2(사진 보기 SOT 4.13): 위에서 다시 켠 명령(병합 등)을 사진 모드면 다시 끈다 — 끄는 길은 하나
        if getattr(self, "_photo_mode", False):
            self._photo_gate_actions()

    def _on_file_boundary(self, direction: int, idx: int):
        """260609-2: 마지막/첫 페이지 경계에서 책갈피창의 다음/이전 파일로 이동.

        설정 `cross_file_nav` 가 켜졌을 때만 동작. 다음→새 파일 첫 페이지,
        이전→새 파일 마지막 페이지(과대 인덱스를 go_to_page 가 클램프).
        260609-28: 중첩 책갈피(챕터 그룹 밑 파일 리프)도 포함하도록
        ordered_pdf_files() 사용 — 최상위만 보던 all_file_paths() 는 중첩 분할본에서
        현재 파일을 못 찾아 경계 이동이 동작하지 않았다. 새 파일은 현재 필터 상태로
        열리고(_load_main→_push_nav_filter), 필터 밖 끝페이지는 보이는 페이지로 스냅된다.
        """
        if idx != self._active_pane:
            return
        if self._mix_pane(idx):
            self._mix_step(direction)              # 261116-13(사진 보기 SOT §4.47): 섞은 칸 — 아래 책갈피창 차례
            return
        if getattr(self, "_photo_mode", False):
            self._photo_step(direction)            # 261104-2(사진 보기 SOT 4.12): 사진은 파일이 넘김 단위 — 묻지 않는다
            return
        if not self._prefs.get("cross_file_nav", False):
            return
        try:
            mv = self._mv[idx]
            cur = mv.current_file()
            if not cur:
                return
            files = self.bookmark_tree.ordered_pdf_files() or []
            if not files:
                return
            norm = [str(Path(f)) for f in files]
            cur_s = str(Path(cur))
            if cur_s not in norm:
                return
            j = norm.index(cur_s) + (1 if direction > 0 else -1)
            if j < 0 or j >= len(files):
                return
            target = files[j]
            # 260912-5(입력 SOT §2.4, 사용자 지시): 파일이 바뀌는 것은 쪽이 넘어가는
            #   것과 무게가 다르다 — 보던 자리·확대율·선택이 모두 새 문서의 것으로
            #   갈린다. **넘어가기 전에 한 번 묻는다.** 책갈피창에서 고를 때는 묻지
            #   않는다: 그쪽은 `_on_bookmark_activated()` 로 바로 가므로, 물음을 여기
            #   한 곳에만 두면 저절로 제외된다.
            if not self._ask_cross_file(target, direction > 0):
                return
            page = 0 if direction > 0 else 10 ** 9   # 다음=첫장 / 이전=끝장(클램프)
            self._on_bookmark_activated(target, page)
            self.status.showMessage(
                tr('{v} 파일: {name}').format(v=tr('다음') if direction > 0 else tr('이전'), name=Path(target).name), 2000)
        except Exception:
            pass

    def _ask_cross_file(self, target, forward: bool) -> bool:
        """파일 경계를 넘을지 묻는다 (입력 SOT §2.4). 참이면 넘어간다.

        창을 띄우지 못하면 **넘어간다** — 물음을 못 띄웠다고 이동까지 막으면
        사용자는 아무 일도 일어나지 않는 이유를 알 수 없다.
        """
        try:
            from viewer.widgets.file_cross_dialog import FileCrossDialog
            dlg = FileCrossDialog(self, path=target, forward=bool(forward))
            return bool(run_modal(dlg))
        except Exception:
            return True

    # ===== 260609-4 (D): 발표 전체화면 보기 ==============================
    def _present_source(self):
        """발표로 띄울 수 있는 지금 문서 → (경로, 사진 모드인가), 없으면 None."""
        cur = self.main_view.current_file() if self.main_view else None
        # 261104-7(사진 보기 SOT 4.12): 사진 모드면 사진 슬라이드쇼 — 같은 발표 창(사진 문서·사진 목록·자동 넘김)
        # 261211-103 P6(동영상 보기 SOT §4.13): 동영상에서 F5 도 슬라이드쇼 — 그림·동영상(`_is_pix_path`)
        photo = bool(cur) and getattr(self, "_photo_mode", False) and self._is_pix_path(cur) \
            and not getattr(getattr(self.main_view, "_doc", None), "is_broken", False)
        return (cur, photo) if cur and (str(cur).lower().endswith(".pdf") or photo) else None

    def _open_presentation(self):
        """현재 활성 창의 PDF·페이지를 전체화면 발표 창으로 연다(F5)."""
        src = self._present_source()
        if src is None:
            QMessageBox.information(self, tr("안내"), tr("먼저 PDF를 표시하세요."))
            return
        cur, photo = src
        # 260611-2: 편집모드면 '저장 여부 처리(저장/되돌리기/계속편집)' 후 곧바로 전체화면 실행.
        #   (기존: 처리만 하고 종료) — '계속 편집' 으로 취소되면 발표는 띄우지 않음.
        if self.bookmark_tree.is_edit_mode():
            try:
                self.bookmark_tree.btn_edit.setChecked(False)   # _on_edit_mode_toggled 가 저장 확인
            except Exception:
                pass
            if self.bookmark_tree.is_edit_mode():
                return                       # 사용자가 '계속 편집' 선택 → 발표 취소
        from viewer.widgets.presentation import PresentationWindow, DEFAULT_POINTERS, BACK_ZONE_DEFAULT
        scr = None
        old = self.__dict__.get("_present")
        if old is not None:                  # 261211-196(발표 SOT §6.12): 이미 떠 있다 — 위에 하나 더 올리지 않고 그 창을 대신한다
            if self._present_again(old, cur, photo):
                return
            scr = old.screen()
            if not self._present_replace(old, cur):
                return                       # 발표 시간이 도는 중 [계속] 을 골랐다
        if photo:
            from viewer import video_player
            video_player.release_all(self)   # 261211-103 P6: 본문 재생기를 놓는다 — 소리 둘이 겹치지 않게
        if old is None:                      # 대신하는 중이면 앞 창의 녹화도 이 발표 것으로 센다
            self._pres_rec_reset()           # 261211-34(영상·음성 SOT §2.1 ⑨-1): 지난 발표의 녹화 저장 목록·폴더 묻기 표시를 비운다
        page = self.main_view.current_page()
        pointers = self._prefs.get("presentation_pointers") or DEFAULT_POINTERS
        active = int(self._prefs.get("presentation_pointer_active", 0))
        view = self._pres_view_args(cur)     # 261205-31(발표 SOT §6.6): 전역 기본 + 이 파일 기억(앱이 켜져 있는 동안)
        self._present = PresentationWindow(cur, page, self,
                                           pointers=pointers, pointer_active=active,
                                           overlap_pct=view["overlap_pct"],
                                           sibling_resolver=(self._photo_sibling if photo else self._presentation_sibling),
                                           hyperlink_resolver=self._presentation_hyperlinks,
                                           bookmark_resolver=self._presentation_bookmarks,
                                           # 260905(발표 SOT §4.1): 좌우 2쪽·맞쪽은 영속 설정
                                           dual_mode=view["dual_mode"], facing=view["facing"],
                                           split_mode=view["split_mode"],
                                           crop_resolver=self._crop_for,
                                           hidden_resolver=self._hidden_for,
                                           rotation_resolver=self._rotation_for,
                                           pens=self._draw_pens(),   # 260611-2: 본문과 공유 5펜
                                           pen_active=int(self._prefs.get("presentation_pen_active", 0)),
                                           pen_keys=self._draw_pen_keys(),   # 260611-3: 본문과 공유 펜 단축키

                                           rec_keys=(self._prefs.get("recording_keys") or None),
                                           pen_straight=bool(self._prefs.get("presentation_pen_straight", True)),
                                           eraser_widths=self._draw_eraser_widths(),   # 260611-2: 공유
                                           line_mode=int(self._prefs.get("draw_line_mode", 0)),   # 260611-4
                                           highlight_alpha=self._draw_highlight_alpha(),
                                           timer_cfg=self._prefs.get("presentation_timer"),  # 260611-19
                                           # 261009-14(사용자 지시): 본문 꾸밈(선·도형·글·사진)을 구운 사본으로 그린다 — 하이퍼링크는 발표 단추로
                                           render_source=(self._photo_slide_src if photo
                                                          else (lambda p: self._baked_src(p, include_links=False))),
                                           photo=photo,
                                           # 261021-3(발표 SOT §6.1): 띠 '본화면/다른 화면' 기억
                                           other_screen=bool(self._prefs.get("presentation_other_screen", False)),
                                           # 261025-3(발표 SOT §3.1): 왼쪽 뒤로 가기 영역 폭(%)
                                           back_zone_pct=self._back_zone_pct(BACK_ZONE_DEFAULT),
                                           # 261107-37(발표 SOT §6.2): 띠 '단어장' — 쪽마다 단어장 상자·뜻 풍선 글
                                           vocab=view["vocab"],
                                           vocab_resolver=(None if photo else self._presentation_vocab),
                                           # 261205-9(발표 SOT §6.5): 띠 '우측 패널' — 번역·텍스트·단어장(사진은 없음)
                                           side_panel=view["side_panel"], side_kind=view["side_kind"],
                                           side_font=view["side_font"], side_pin=view["side_pin"],
                                           side_text_resolver=(None if photo else self._presentation_side_text),
                                           side_vocab_resolver=(None if photo else self._presentation_side_vocab),
                                           side_tr_dir=(self.text_panel.translate_direction()
                                                        if getattr(self, "text_panel", None) is not None else "auto"),
                                           # 261205-33(발표 SOT §6.7): 띠 '바탕색' — 본화면과 따로 고른 값, 없으면 흰색(261205-68)
                                           page_color=self._prefs.get("presentation_page_color"),
                                           # 261211-94(발표 SOT §6.9 '자동 넘김'): PDF·사진 한 값 — 종전 사진 키 그대로
                                           auto_s=self._auto_interval_s(),
                                           # 261211-109(발표 SOT §10 '사진 모드'): 왼쪽 패널에 앞뒤 사진·동영상 — 넘김 원천 차례
                                           sibling_list=(self._photo_list if photo else None),
                                           # 261211-116(발표 SOT §6.4): 동영상 끝나면 다음 파일 — picture.slide_video_next
                                           video_next=bool(photo and (self._prefs.get("picture") or {}).get("slide_video_next")))
        self._present.otherScreenChanged.connect(self._on_present_other_screen)
        self._present.backZoneChanged.connect(self._on_present_back_zone)
        self._present.vocabChanged.connect(self._on_present_vocab)
        self._present.pageColorChanged.connect(self._on_present_page_color)    # 261205-33(발표 SOT §6.7)
        self._present.autoIntervalChanged.connect(self._on_present_auto)       # 261211-94(발표 SOT §6.9)
        self._present.videoNextChanged.connect(self._on_present_video_next)  # 261211-116(발표 SOT §6.4)
        self._present.sidePanelChanged.connect(self._on_present_side)          # 261205-9(발표 SOT §6.5)
        self._present.sideOptionsChanged.connect(self._on_present_side_opts)   # 261205-9
        self._present.viewStateLeft.connect(self._pres_view_put)              # 261205-31(§6.6): 파일별 보기 기억
        self._present.splitModeChanged.connect(self._on_present_split_changed)
        self._present.dualModeChanged.connect(self._on_present_dual_changed)    # 260905
        self._present.facingChanged.connect(self._on_present_facing_changed)    # 260905
        self._present.penChanged.connect(self._on_pen_changed)
        self._present.penSettingsRequested.connect(self._on_pen_settings)
        self._present.penStraightChanged.connect(self._on_pen_straight_changed)
        self._present.lineModeChanged.connect(self._on_line_mode_changed)   # 260611-4: 공유
        self._present.applyDrawingsRequested.connect(self._on_apply_presentation_drawings)  # I4
        self._present.timerConfigChanged.connect(self._on_pres_timer_cfg)  # 260611-19
        self._present.fileChanged.connect(self._on_present_file_changed)   # 260611-23
        self._present.viewSettingsRequested.connect(self._on_present_view_settings)  # 260611-25
        self._present.overlapChanged.connect(self._on_present_overlap_changed)        # 260611-26
        # 260609-17(F4): 녹화
        self._present.recordToggleRequested.connect(self._on_record_toggle)
        self._present.recordPauseRequested.connect(self._on_record_pause)
        self._present.recordStopRequested.connect(self._on_record_stop)
        self._present.hyperlinkActivated.connect(self._launch_hyperlink)  # 260609-8
        self._present.linkPlayRequested.connect(self._on_present_link_play)  # 260611-85
        # 261205-73(발표 SOT §6.8): 띠 '본문 읽기' — 본화면과 같은 읽기(ReadAloud 하나)를 발표 창에(닫으면 멈춤)
        from viewer.widgets import pres_read, pres_title
        pres_read.attach(self, self._present)
        pres_title.attach(self, self._present)   # 261211-175(발표 SOT §6.11): 띠 '타이틀 ▾'·Ctrl+1·우클릭
        from viewer.widgets import title_view
        title_view.attach(self, self._present)   # 261211-192: 본 창 하단 안내·단추 깜박임
        # 닫힐 때: 발표 중 이동한 파일·페이지를 메인 뷰에 반영
        self._present.closed.connect(lambda _pg, w=self._present: self._on_presentation_closed(w))
        # 260609-5: 포인터 선택/설정 영속
        self._present.pointerChanged.connect(self._on_pointer_changed)
        self._present.pointerSettingsRequested.connect(self._on_pointer_settings)
        if scr is not None:
            self._present._target_screen = scr   # 앞 창이 있던 모니터에
        self._present.show_presentation()
        if photo:
            self._photo_slideshow_started()          # 261104-7: 자동 넘김·다음 사진 미리 풀기
            from viewer import video_player
            video_player.attach_present(self, self._present)   # 261211-103 P6(동영상 보기 SOT §4.13): 차례가 동영상이면 재생

    def _on_pointer_changed(self, idx: int):
        self._prefs["presentation_pointer_active"] = int(idx)
        self._save_settings_now()

    def _on_present_split_changed(self, on: bool):
        # 260628(발표 SOT B5): 분할은 진입·파일전환 시 페이지 방향으로 자동 판정하는 것이 사양이라
        #   발표 중 토글은 **그 세션에만** 적용한다(저장하지 않음 — 저장해도 반영되지 않아 오해만 낳았다).
        pass

    def _on_present_dual_changed(self, on: bool):
        """260905(발표 SOT §4.1): 좌우 2쪽 보기는 **영속**(상하 2분할과 다름)."""
        self._prefs["presentation_dual"] = bool(on)
        self._save_settings_now()

    def _on_present_facing_changed(self, on: bool):
        self._prefs["presentation_facing"] = bool(on)
        self._save_settings_now()

    def _on_present_other_screen(self, on: bool):
        """261021-3(발표 SOT §6.1): 띠 '본화면/다른 화면' — 다음 발표도 그 화면에서."""
        self._prefs["presentation_other_screen"] = bool(on)
        self._save_settings_now()

    def _auto_interval_s(self) -> int:
        """261211-94(발표 SOT §6.9): 자동 넘김 간격(초) — `picture.slide_interval_s`(PDF·사진 한 값), 읽을 수 없으면 0."""
        pic = self._prefs.get("picture") if isinstance(self._prefs.get("picture"), dict) else {}
        try:
            return max(0, int(pic.get("slide_interval_s", 0) or 0))
        except (TypeError, ValueError):
            return 0

    def _on_present_auto(self, sec: int):
        pic = self._prefs.get("picture") if isinstance(self._prefs.get("picture"), dict) else None
        if pic is None:
            pic = self._prefs["picture"] = {}
        pic["slide_interval_s"] = int(sec)
        self._save_settings_now()

    def _on_present_video_next(self, on: bool):
        """261211-116(발표 SOT §6.4): '동영상 끝나면 다음 파일' 켬·끔 기억."""
        pic = self._prefs.get("picture") if isinstance(self._prefs.get("picture"), dict) else None
        if pic is None:
            pic = self._prefs["picture"] = {}
        pic["slide_video_next"] = bool(on)
        self._save_settings_now()

    def _back_zone_pct(self, default: int) -> int:
        """261025-5 보완: 저장된 뒤로 가기 폭 — 없거나 읽을 수 없으면 `presentation.BACK_ZONE_DEFAULT`(값은 한 곳)."""
        try:
            return int(self._prefs.get("presentation_back_zone_pct") or 0) or default
        except (TypeError, ValueError):
            return default

    def _on_present_back_zone(self, pct: int):
        """261025-3(발표 SOT §3.1): 우클릭 '뒤로 가기 영역' 폭(%) — 다음 발표에도."""
        self._prefs["presentation_back_zone_pct"] = int(pct)
        self._save_settings_now()

    def _on_pres_timer_cfg(self, cfg):
        """260611-19: 발표시간 설정 영속."""
        self._prefs["presentation_timer"] = cfg
        self._save_settings_now()

    def _on_present_overlap_changed(self, pct):
        """260611-26: 메뉴 '중앙겹침' 입력값 영속."""
        self._prefs["presentation_overlap_pct"] = int(pct)
        self._save_settings_now()

    def _on_present_view_settings(self):
        """260905(발표 SOT §4.2): '보기 크롭 설정' — 크롭 4방향·홀짝 좌우 + 미리보기.

        260611-26 의 '상단 띠 높이' 항목은 삭제했다(§6 — 최소 높이만 강제하는 값이라
        실질 기능이 없었다)."""
        from PyQt6.QtWidgets import QDialog
        from viewer.widgets.view_settings_dialog import ViewSettingsDialog
        w = getattr(self, "_present", None)
        if w is None:
            return
        path = str(w._path)
        # 261211-116(발표 SOT §6.4): 그 파일의 사이드카 — 사진 모드(사진·동영상)에는 창 PDF 폴더가 없어 종전 창이 열리지 않았다
        st = self._meta_store_for(path)
        if st is None:
            return
        page0 = int(w._page)
        # 미리보기 구성 — 좌우 2쪽이면 펼침 그대로, 상하 2분할은 반영하지 않는다(§4.2.3).
        #   쪽 이동 규칙(펼침 단위·숨김 건너뜀)은 발표창 것을 그대로 쓴다.
        try:
            pv = w.preview_pages_for(page0)
        except Exception:
            pv = [page0]
        dlg = ViewSettingsDialog(
            page_no=page0 + 1,
            global_crop=st.get_global_crop(path),
            page_crop=st.get_crop(path, page0),
            has_page_crop=st.has_page_crop(path, page0),
            oddeven=st.get_oddeven_crop(path),
            preview_pages=pv,
            renderer=(lambda p, dpi: w._render_pixmap(dpi, p)),
            pages_for=w.preview_pages_for,
            step=w.preview_step,
            # 쪽을 옮겼을 때 그 쪽에 저장된 개별 크롭을 보여 주기 위한 조회(§4.2.3.1)
            page_crop_of=(lambda p: st.get_crop(path, p)
                          if st.has_page_crop(path, p) else None),
            parent=w,
            # 261205-72(발표 SOT §4.2.3.3): 여백 분석 — 쪽 수·발표 화면(핀 패널 자리 뺌, 좌우 2쪽이면 반 폭)·2분할·겹침
            page_count=getattr(getattr(w, "_doc", None), "page_count", None),
            fit={"w": max(1, (w.width() - w._side_reserve()) // (2 if w._dual_mode else 1)), "h": max(1, w.height()),
                 "split": bool(w._split_mode and not w._dual_mode), "overlap": float(w._overlap_frac)},
        )
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return
        r = dlg.result_values()
        if r["reset"]:
            st.reset_crop(path)
        else:
            st.set_global_crop(path, *r["global"])
            st.set_oddeven_crop(path, r["oddeven_enabled"], r["odd"], r["even"])
            # 260905(§4.2.3.1): '적용'으로 고정한 쪽 + 편집 중이던 쪽을 한꺼번에 저장
            for pg, v in (r.get("page_crops") or {}).items():
                st.set_page_crop(path, int(pg), *v)
            for pg in (r.get("page_clears") or []):
                st.clear_page_crop(path, int(pg))
        st.save()
        # 크롭이 바뀌면 렌더 캐시 키도 바뀌지만, 숨김·목록 캐시는 refresh 가 비운다.
        w.refresh()

    def _on_pen_changed(self, idx: int):
        self._prefs["presentation_pen_active"] = int(idx)
        self._save_settings_now()

    def _on_pen_straight_changed(self, on: bool):
        self._prefs["presentation_pen_straight"] = bool(on)
        self._save_settings_now()

    def _on_line_mode_changed(self, mode: int):
        """260611-4: 발표에서 바꾼 선 종류를 공유 설정·본문 두 메인뷰에 반영."""
        self._prefs["draw_line_mode"] = int(mode)
        for mv in self._mv:
            try:
                mv.set_draw_line_mode(int(mode))
            except Exception:
                pass
        self._save_settings_now()

    def _on_main_draw_mode_changed(self, mode: int):
        """260611-4: 본문에서 바꾼 선 종류를 공유 설정·다른 메인뷰·발표창에 반영."""
        self._prefs["draw_line_mode"] = int(mode)
        for mv in self._mv:
            try:
                if mv._draw_line_mode != int(mode):
                    mv.set_draw_line_mode(int(mode))
            except Exception:
                pass
        if getattr(self, "_present", None) is not None:
            try:
                self._present.set_line_mode(int(mode))
            except Exception:
                pass
        self._save_settings_now()

    # ===== 260609-17 (F4): 화면+음성 녹화 =================================
    def _ensure_hyperlink_store(self):
        """현재 폴더에 맞는 HyperlinkStore 보장(폴더 바뀌면 재생성)."""
        from viewer.hyperlinks import HyperlinkStore
        if not self._folder:
            self._hyperlinks = None
            return None
        allow = self._prefs.get("hyperlink_url_allowlist") or None
        st = self._hyperlinks
        if st is None or str(getattr(st, "base", "")) != str(self._folder):
            self._hyperlinks = HyperlinkStore(self._folder, url_allowlist=allow)
            self._edit_snap_rebase("hl", self._hyperlinks)
        else:
            st.url_allowlist = allow or st.url_allowlist
        return self._hyperlinks

    def _refresh_page_hyperlinks(self, idx: int):
        """활성 창의 현재 파일·페이지 링크를 우상단 버튼으로 갱신."""
        try:
            if idx != self._active_pane:
                return
            mv = self._mv[idx]
            cur = mv.current_file()
            st = self._ensure_hyperlink_store()
            if not st or not cur or not str(cur).lower().endswith(".pdf"):
                mv.set_hyperlinks([])
                return
            mv.set_hyperlinks(st.links_for(cur, mv.current_page()))
        except Exception:
            try:
                self._mv[idx].set_hyperlinks([])
            except Exception:
                pass

    def _open_hyperlink_dialog(self, file_path, page0: int):
        """우클릭 '하이퍼링크 등록' → 다이얼로그. 닫은 뒤 저장·갱신."""
        st = self._ensure_hyperlink_store()
        if not st:
            QMessageBox.information(self, tr("안내"), tr("먼저 폴더(책갈피 목록)를 여세요."))
            return
        if not file_path or not str(file_path).lower().endswith(".pdf"):
            QMessageBox.information(self, tr("안내"), tr("먼저 PDF를 표시하세요."))
            return
        from viewer.widgets.hyperlink_dialog import HyperlinkDialog
        _before = self._hist_links_get(file_path)
        dlg = HyperlinkDialog(st, file_path, page0, self._folder, self)
        run_modal(dlg)
        self._persist_meta(st)           # 260609-23(J2): 편집모드면 보류
        self._hist_note("links", str(file_path), _before, self._hist_links_get(file_path))   # 261012-10(§4.6.8)
        self._refresh_page_hyperlinks(self._active_pane)
        self._refresh_hidden_ui(str(file_path))      # 260609-21(J4): 꾸밈 갱신

    def _media_item(self, link):
        """260611-85: 링크가 사진/동영상 파일이면 {type,path,name} 반환, 아니면 None.

        (유튜브 URL 은 앱 내 오버레이가 아니라 _launch_hyperlink 에서 외부 브라우저
        전체화면으로 연다 — 260611-95.)
        """
        from viewer.hyperlinks import is_safe_to_open_file
        from viewer.widgets.media_overlay import media_kind
        if link.get("kind") != "file":
            return None
        abs_path = is_safe_to_open_file(self._folder, link.get("target", ""))
        if not abs_path:
            return None
        k = media_kind(abs_path)
        if k is None:
            return None
        return {"type": k, "path": str(abs_path),
                "name": link.get("name") or Path(str(abs_path)).name}

    def _media_items_for_page(self, path, page0):
        """260611-85: 해당 페이지 링크 중 사진·동영상만 링크 순서대로."""
        out = []
        try:
            for ln in (self._presentation_hyperlinks(path, page0) or []):
                it = self._media_item(ln)
                if it:
                    out.append(it)
        except Exception:
            pass
        return out

    def _show_media_overlay(self, items, idx=0):
        """260611-85: 전체화면 미디어 오버레이 표시(발표창 위, 없으면 메인 위)."""
        if not items:
            QMessageBox.information(self, tr("링크 실행"),
                                    tr("이 페이지에 표시할 사진·동영상 링크가 없습니다."))
            return
        from viewer.widgets.media_overlay import MediaOverlay
        parent = self._present if getattr(self, "_present", None) is not None else self
        if parent is self:
            # 261211-106(발표 SOT §6.10): 본문에서 열면 클라우드 전용 항목을 먼저 받는다(동영상 보기 SOT §4.7 한 길) —
            #   발표 중에는 받지 않고 겹이 그 칸을 안내 글로 보인다(확인·진행 창이 발표 창 뒤에 숨는다)
            from viewer import video_fetch
            if not video_fetch.ensure_local(self, [it.get("path") for it in items], tr("링크 열기")):
                return
        ov = MediaOverlay(parent)
        self._media_overlay = ov          # 참조 유지(GC 방지)
        ov.show_items(items, idx)

    def _on_present_link_play(self):
        """260611-85: 발표 상단띠 '링크실행' — 현재 페이지의 사진·동영상을 순서대로."""
        w = getattr(self, "_present", None)
        if w is None:
            return
        items = self._media_items_for_page(str(w._path), int(w._page))
        self._show_media_overlay(items, 0)

    def _launch_hyperlink(self, link):
        """링크 실행: 사진/동영상=전체화면 오버레이, 유튜브=외부 브라우저 전체화면,
        파일=OS 기본앱, 그 외 URL=브라우저."""
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        from viewer.hyperlinks import is_safe_to_open_file, validate_url
        from viewer.widgets.media_overlay import is_youtube_url, open_youtube_external
        try:
            # 260611-85: 사진·동영상 링크는 앱 내 전체화면으로
            mi = self._media_item(link)
            if mi is not None:
                self._show_media_overlay([mi], 0)
                return
            kind = link.get("kind"); target = link.get("target", "")
            if kind == "file":
                abs_path = is_safe_to_open_file(self._folder, target)
                if not abs_path:
                    QMessageBox.warning(self, tr("열 수 없음"),
                                        tr("파일이 없거나 보안 정책상 열 수 없습니다."))
                    return
                QDesktopServices.openUrl(QUrl.fromLocalFile(abs_path))
            elif kind == "url":
                # 260611-96: 유튜브는 기본 웹브라우저 watch 페이지로(임베드는 환경상 불가)
                if is_youtube_url(target):
                    open_youtube_external(target)
                    return
                allow = self._prefs.get("hyperlink_url_allowlist") or None
                ok, u = validate_url(target, allow)
                if not ok:
                    QMessageBox.warning(self, tr("열 수 없음"), u)
                    return
                QDesktopServices.openUrl(QUrl(u))
        except Exception:
            QMessageBox.warning(self, tr("오류"), tr("링크를 여는 중 문제가 발생했습니다."))

    def _on_search_result_activated(self, file_path: str, page_index: int, query: str):
        if getattr(self, "_search_stream", None) is not None:
            self._search_picked = True               # 261129-1(검색창 SOT §4.5): 찾는 동안 고름 — 끝난 뒤 자동 이동하지 않는다
        # 260616-4: 이미 같은 파일이 열려 있으면 재오픈(문서 open + 전체검색 +
        #   썸네일/단어장 재적재) 없이 페이지·매치로만 이동 → 결과 클릭이 즉시 반응.
        mv = self.main_view
        try:
            cur = mv.current_file()
            same = bool(cur) and self._norm_path(cur) == self._norm_path(file_path) \
                and mv._doc is not None and not getattr(mv, "_is_image", False)
        except Exception:
            same = False
        if same:
            mv.jump_to_search_result(page_index, query)
            self._current_main = HistoryItem(file_path, page_index, query, "search")
            return
        self._load_main(HistoryItem(file_path, page_index, query, "search"))

    def _on_screenshot_activated(self, path: str, page: int):
        """v1.6.2: 스크린샷 미니카드 클릭 — 메인 뷰어에 이미지 로드.

        v1.6.5 D2: 카드에 src_pdf/src_page/src_query 가 있으면 원본 페이지를
        형광펜 포함 재렌더한 PNG 를 표시(검색어 가시) — 이미지 모드 유지.
        D1: 표시 후 페이지 바를 스크린샷 리스트 순번 i/N 으로.
        """
        disp = path
        meta = next((m for m in self.shot_strip.all_meta()
                     if m.get("path") == path), None)
        if (meta and meta.get("src_pdf") and meta.get("src_page") is not None
                and meta.get("src_query")):
            try:
                disp = str(ss.render_page_png(
                    meta["src_pdf"], int(meta["src_page"]), meta["src_query"], mode=meta.get("src_mode")))
            except Exception:
                disp = path
        # v1.6.7 E1: 표시는 임시 PNG 일 수 있으므로, ◀▶/순번 조회용으로
        #            카드 원본 path 를 별도 보관 (_current_main 은 disp 가 됨).
        self._current_shot_path = path
        self._mix_leave()                                # 261116-13(사진 보기 SOT §4.47): 컷을 띄우면 섞은 2단을 놓는다
        # 261112-20(스크린샷 SOT §5, 사용자 결정): 늘 2단 오른쪽 창에 — 1단이면 2단을 켜고(왼쪽을 복사하지 않는다),
        #   활성 창은 오른쪽(◀▶ 컷 넘김이 활성 창에서만 받는다). 1단 복귀는 기존 단추.
        if not getattr(self, "_split_on", False):
            act = getattr(self, "act_split", None)
            if act is not None:
                act.setChecked(True)                     # toggled → _toggle_split(True)
            if not getattr(self, "_split_on", False):
                self._toggle_split(True)
        self._set_active_pane(1)
        self._load_main(HistoryItem(file_path=disp, page_index=0, origin="screenshot"))
        # D1: 리스트 순번/총수 (조회는 항상 카드 원본 path 기준)
        i = self.shot_strip.index_of_path(path)
        n = self.shot_strip.list.count()
        if i >= 0:
            self._mv[1].set_image_position(i + 1, n)
        self._shot_list_sync(path)                       # 261115-27(책갈피창·저장 SOT §4.7.26): 아래 책갈피창 = 컷 목록

    # ===== 261115-27(책갈피창·저장 SOT §4.7.26, 사용자 결정 '컷 목록으로 바꿈'): 2단 아래 책갈피창의 컷 목록 =====
    def _shot_list_sync(self, current=None) -> None:
        """아래 책갈피창을 스트립 순서의 컷 목록으로 — current(띄운 컷) 줄은 고르기만."""
        try:
            if not getattr(self, "_split_on", False):
                return
            paths = [p for p in self.shot_strip.all_paths() if p]
            self.bookmark_tree_right.show_shot_list(paths, current)
        except Exception:
            pass

    def _shot_list_follow_strip(self) -> None:
        """스트립 목록이 바뀌었다(새 컷·지우기·옮기기·한도·전체 삭제 — 모델 신호 하나, 한 박자 모아) — 컷 목록이면 다시 맞춘다."""
        t = self.__dict__.get("_shot_follow_t")
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(30)                            # 한 박자 — 넣기 안의 빼기(같은 컷 다시)·여러 줄 지우기를 한 번에
            t.timeout.connect(self._shot_list_refollow)
            self._shot_follow_t = t
        t.start()

    def _shot_list_refollow(self) -> None:
        rt = getattr(self, "bookmark_tree_right", None)
        if rt is None or not rt.in_shot_list():
            return
        self._shot_list_sync(getattr(self, "_current_shot_path", None))

    def _on_image_step(self, direction: int):
        """v1.6.4 C2: 스크린샷 표시 중 ◀▶ → 리스트 인접 카드 (끝에서 멈춤).

        v1.6.7 E1: _current_main.file_path 는 표시용 임시 PNG 일 수 있어
        카드와 불일치 → 별도 보관한 _current_shot_path(카드 원본)로 조회.
        """
        cur = getattr(self, "_current_shot_path", None)
        if not cur:
            return
        i = self.shot_strip.index_of_path(cur)
        if i < 0:
            return
        j = max(0, min(self.shot_strip.list.count() - 1, i + direction))
        if j != i:
            self.shot_strip.activate_index(j)

    def _on_image_goto(self, idx: int):
        """v1.6.8 F2: 이미지 모드 페이지번호 입력 → idx 스크린샷으로."""
        n = self.shot_strip.list.count()
        if n == 0:
            return
        self.shot_strip.activate_index(max(0, min(n - 1, int(idx))))

    def _on_main_page_changed(self, page: int):
        """페이지가 바뀐 직후 — 텍스트 창이 지금 쪽을 따라간다.
        261024-5(SOT 점검): 종전 '보류 중인 자동 스크린샷' 갈래는 켜는 곳이 없어 지웠다(스크린샷 SOT §6)."""
        try:
            self._reload_text_panel()        # 260908-2: 텍스트 창은 현재 쪽을 따라간다
        except Exception:
            pass

    # ===== 단어장 ====================================================
    def _law_oc_or_warn(self) -> str:
        oc = (self._prefs.get("law_oc") or "").strip()
        if not oc:
            QMessageBox.information(
                self, tr("법령·고시 검색"),
                tr("설정 → '인터넷 사전'의 '법제처 OC'(국가법령정보 OPEN API 인증값, "
                "open.law.go.kr 에서 무료 신청)를 먼저 입력하세요."))
        return oc

    @korea_only                 # 한국 전용(다국어 SOT §7) — 단축키·우클릭·자동 호출도 막는다
    def _action_law_search(self, checked: bool = False):
        """260616-1/19: 법제처 법령·고시 검색·본문 패널. 기본은 메인창 오른쪽 2단(임베드),
        패널의 '전체화면' 토글로 별도 전체화면 창으로 팝아웃/복귀."""
        self._open_law()

    def _open_law(self, fav: dict | None = None):
        oc = self._law_oc_or_warn()
        if not oc:
            return
        if self._kcsc_panel is not None:       # 260618-37: 사이드 슬롯 공유 — 건설기준 먼저 닫기
            self._close_kcsc()
        if self._kipo_panel is not None:       # 260618-43
            self._close_kipo()
        if self._law_panel is not None:        # 이미 열려 있음
            if self._law_window is not None:
                self._law_window.raise_()
                self._law_window.activateWindow()
            if fav:
                self._law_panel.show_saved(fav)
            return
        from viewer.widgets.law_search_dialog import LawSearchPanel
        self._law_panel = LawSearchPanel(oc, self)
        self._law_panel.closeRequested.connect(self._close_law)
        self._law_panel.fullscreenToggled.connect(self._toggle_law_fullscreen)
        self._enter_law_layout()               # 메인 패널 슬라이드 + 오른쪽 2단 임베드
        self._set_content_search(self._law_panel)    # 검색바 → 법령/고시 본문 검색
        if fav:
            self._law_panel.show_saved(fav)

    # 260628(감사 D): 사이드 패널 호스팅 로직은 `viewer/side_panel_host.py` 공통
    #   구현으로 일반화(법령·건설기준·특허 3벌 → 1벌). 상태(_X_panel 등)는 종전과
    #   같은 MainWindow 속성에 그대로 두고 아래는 **얇은 위임** — 메뉴·시그널 연결
    #   등 호출부는 변경 없음. 새 API 패널은 SPECS 에 1항목만 추가하면 된다.
    def _enter_law_layout(self):
        _sp.enter_layout(self, _sp.SPECS['law'])

    def _apply_law_embed_sizes(self):
        _sp.apply_embed_sizes(self, _sp.SPECS['law'])

    def _toggle_law_fullscreen(self):
        _sp.toggle_fullscreen(self, _sp.SPECS['law'])

    def _embed_law_from_window(self):
        _sp.embed_from_window(self, _sp.SPECS['law'])

    def _close_law(self):
        _sp.close_panel(self, _sp.SPECS['law'])
    def _kcsc_key_or_warn(self) -> str:
        key = (self._prefs.get("kcsc_key") or "").strip()
        if not key:
            QMessageBox.information(
                self, tr("건설기준(KCSC)"),
                tr("설정 → '인터넷 사전'의 'KCSC 키'(국가건설기준센터 OPEN API 인증키, "
                "www.kcsc.re.kr/support/api 에서 무료 발급)를 먼저 입력하세요."))
        return key

    @korea_only                 # 한국 전용(다국어 SOT §7) — 단축키·우클릭·자동 호출도 막는다
    def _action_kcsc_search(self, checked: bool = False):
        """260618-37: 국가건설기준센터(KDS/KCS) 본문 패널(메인 오른쪽 2단 임베드/전체화면)."""
        self._open_kcsc()

    def _open_kcsc(self, fav: dict | None = None):
        key = self._kcsc_key_or_warn()
        if not key:
            return
        if self._law_panel is not None:        # 사이드 슬롯 공유 — 법령 먼저 닫기
            self._close_law()
        if self._kipo_panel is not None:       # 260618-43
            self._close_kipo()
        if self._kcsc_panel is not None:
            if self._kcsc_window is not None:
                self._kcsc_window.raise_(); self._kcsc_window.activateWindow()
            if fav:
                self._kcsc_panel.show_saved(fav)
            return
        from viewer.widgets.kcsc_search_dialog import KcscSearchPanel
        self._kcsc_panel = KcscSearchPanel(key, self)
        self._kcsc_panel.closeRequested.connect(self._close_kcsc)
        self._kcsc_panel.fullscreenToggled.connect(self._toggle_kcsc_fullscreen)
        self._enter_kcsc_layout()
        self._set_content_search(self._kcsc_panel)   # 검색바 → 건설기준 본문 검색
        if fav:
            self._kcsc_panel.show_saved(fav)

    def _add_kcsc_favorite_entry(self, row: dict):
        """260618-39: 건설기준 항목을 KCSC 즐겨찾기에 추가(중복 방지)."""
        name = (row.get("name") or "").strip()
        code = str(row.get("code") or "").strip()
        if not (name or code):
            return
        for f in self._kcsc_favorites:
            if str(f.get("code")) == code and (f.get("ctype") or "") == (row.get("ctype") or ""):
                self.status.showMessage(tr('이미 건설기준 즐겨찾기에 있음: {name}').format(name=name), 3000)
                return
        self._kcsc_favorites.append({
            "kind": "kcsc", "name": name, "code": code,
            "ctype": row.get("ctype", ""), "category": row.get("category", ""),
        })
        try:
            self._refresh_favorites_menu()
            self._save_settings_now()
        except Exception:
            pass
        self.status.showMessage(tr('건설기준 즐겨찾기 추가: {name}').format(name=name), 3000)

    def _open_kcsc_favorite(self, fav: dict):
        self._open_kcsc(fav)

    def _manage_kcsc_favorites(self):
        """261025-1(디자인 SOT §2.9.5): 건설기준 창의 즐겨찾기 관리 → `항목 관리` 창의 그 탭."""
        self._open_favorites_manager("kcsc")

    def _enter_kcsc_layout(self):
        _sp.enter_layout(self, _sp.SPECS['kcsc'])

    def _apply_kcsc_embed_sizes(self):
        _sp.apply_embed_sizes(self, _sp.SPECS['kcsc'])

    def _toggle_kcsc_fullscreen(self):
        _sp.toggle_fullscreen(self, _sp.SPECS['kcsc'])

    def _embed_kcsc_from_window(self):
        _sp.embed_from_window(self, _sp.SPECS['kcsc'])

    def _close_kcsc(self):
        _sp.close_panel(self, _sp.SPECS['kcsc'])
    def _kipo_signkey_or_warn(self) -> str:
        key = (self._prefs.get("kipo_signkey") or "").strip()
        if not key:
            QMessageBox.information(
                self, tr("특허 검색(KIPRIS)"),
                tr("설정 → '인터넷 사전'의 '특허(KIPRIS) 키'(KIPRIS Plus accessKey)를 "
                "먼저 입력하세요."))
        return key

    def _patent_save_dir(self) -> str:
        """260618-47: 특허(전자명세서) PDF 저장 폴더. 설정값 없으면 기본(문서\\PolyPDF_특허)."""
        d = (self._prefs.get("patent_save_dir") or "").strip()
        if not d:
            d = str(Path.home() / "Documents" / "PolyPDF_특허")   # 폴더 이름 — 번역하지 않는다(언어마다 위치가 갈림)
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
        return d

    @korea_only                 # 한국 전용(다국어 SOT §7) — 단축키·우클릭·자동 호출도 막는다
    def _action_kipo_search(self, checked: bool = False):
        self._open_kipo()

    def _open_kipo(self, fav: dict | None = None):
        key = self._kipo_signkey_or_warn()
        if not key:
            return
        if self._law_panel is not None:
            self._close_law()
        if self._kcsc_panel is not None:
            self._close_kcsc()
        if self._kipo_panel is not None:
            if self._kipo_window is not None:
                self._kipo_window.raise_(); self._kipo_window.activateWindow()
            if fav:
                self._kipo_panel.show_saved(fav)
            return
        from viewer.widgets.kipo_search_dialog import KipoSearchPanel
        self._kipo_panel = KipoSearchPanel(key, self)
        self._kipo_panel.closeRequested.connect(self._close_kipo)
        self._kipo_panel.fullscreenToggled.connect(self._toggle_kipo_fullscreen)
        self._enter_kipo_layout()
        self._set_content_search(self._kipo_panel)   # 검색바 → 특허 본문 검색
        if fav:
            self._kipo_panel.show_saved(fav)

    def _enter_kipo_layout(self):
        _sp.enter_layout(self, _sp.SPECS['kipo'])

    def _apply_kipo_embed_sizes(self):
        _sp.apply_embed_sizes(self, _sp.SPECS['kipo'])

    def _toggle_kipo_fullscreen(self):
        _sp.toggle_fullscreen(self, _sp.SPECS['kipo'])

    def _embed_kipo_from_window(self):
        _sp.embed_from_window(self, _sp.SPECS['kipo'])

    def _close_kipo(self):
        _sp.close_panel(self, _sp.SPECS['kipo'])

    def _add_kipo_favorite_entry(self, item: dict):
        """260618-44: 특허 검색 결과(항목)를 즐겨찾기에 추가(출원/등록번호 기준 중복 방지)."""
        appno = str(item.get("applicationNumber") or "").strip()
        regno = str(item.get("registerNumber") or "").strip()
        name = (item.get("inventionTitle") or "").strip()
        key = appno or regno or name
        if not key:
            return
        for f in self._kipo_favorites:
            if (f.get("appNo") or f.get("regNo") or f.get("name")) == key:
                self.status.showMessage(tr('이미 특허 즐겨찾기에 있음: {name}').format(name=name or key), 3000)
                return
        self._kipo_favorites.append({"kind": "kipo", "name": name, "appNo": appno,
                                     "regNo": regno, "item": dict(item)})
        try:
            self._refresh_favorites_menu()
            self._save_settings_now()
        except Exception:
            pass
        self.status.showMessage(tr('특허 즐겨찾기 추가: {name}').format(name=name or key), 3000)

    def _open_kipo_favorite(self, fav: dict):
        self._open_kipo(fav)

    def _manage_kipo_favorites(self):
        """261025-1(디자인 SOT §2.9.5): 특허 창의 즐겨찾기 관리 → `항목 관리` 창의 그 탭."""
        self._open_favorites_manager("kipo")

    def _add_law_favorite_entry(self, row: dict):
        """260616-6: 법령·고시 항목을 (메인 즐겨찾기와 분리된) 법령 즐겨찾기에 추가."""
        name = (row.get("name") or "").strip()
        if not name:
            return
        # 동일 항목(이름+target) 중복 방지
        key = (name, row.get("target"))
        for f in self._law_favorites:
            if (f.get("name"), f.get("target")) == key:
                self.status.showMessage(tr('이미 법령 즐겨찾기에 있음: {name}').format(name=name), 3000)
                return
        self._law_favorites.append({
            "kind": "law",
            "name": name,
            "target": row.get("target", "law"),
            "category": row.get("category", ""),
            "kind_label": row.get("kind", ""),
            "agency": row.get("agency", ""),
            "date": row.get("date", ""),
            "link": row.get("link", ""),
            "ids": dict(row.get("ids") or {}),
        })
        self._refresh_favorites_menu()
        self._save_settings_now()
        self.status.showMessage(tr('법령 즐겨찾기 추가: {name}').format(name=name), 3000)

    def _open_law_favorite(self, fav: dict):
        """260616-6/19: 법령 즐겨찾기 클릭 — 법령 패널을 열고 해당 본문 바로 표시."""
        self._open_law(fav)

    def _manage_law_favorites(self):
        """261025-1(디자인 SOT §2.9.5): 법령·고시 창의 즐겨찾기 관리 → `항목 관리` 창의 그 탭."""
        self._open_favorites_manager("law")

    def _content_match(self, backward: bool) -> bool:
        """우측 패널 본문 검색 이동(◀▶) — 그 창 '본문 검색' 칸에 글이 있으면 다음/이전 일치, 없으면 검색바 글로 찾기(261211-100)."""
        if self._content_panel is None:
            return False
        bf = getattr(self._content_panel, "body_find", None)
        if bf is not None and bf.has_query():
            bf.nav(backward)
        elif (self._content_query or self.search_bar.current_query()):
            self._open_content_find(self._content_query or self.search_bar.current_query())
        return True

    def _global_next_match(self):
        """검색바 ▶: 우측 패널 활성 시 그 본문의 다음 매치, 아니면 PDF 매치 이동."""
        if self._content_match(False):
            return
        mv = self.main_view
        if mv._matches:
            total = sum(len(h.rects) for h in mv._matches)
            # 261025-11(검색창 SOT §8): 매치를 아직 다 모으지 않았으면 '마지막' 이 아니다 — 다음 파일로 넘기지 않는다
            if total > 0 and (mv._current_match < total - 1 or not mv.match_search_done()):
                mv.go_next_match()
                return
        self._jump_search_file(+1)

    def _global_prev_match(self):
        if self._content_match(True):
            return
        mv = self.main_view
        if mv._matches:
            if mv._current_match > 0:
                mv.go_prev_match()
                return
        self._jump_search_file(-1)

    def _jump_search_file(self, direction: int):
        """검색결과 표시 순서에 따라 다른 파일의 첫(또는 마지막) 매치로 이동."""
        results = self.search_results.get_displayed_results()
        if not results:
            return
        # 파일 등장 순서 (중복 제거, 표시 순서 보존)
        files_in_order: list = []
        seen = set()
        for r in results:
            if r.file_path not in seen:
                seen.add(r.file_path)
                files_in_order.append(r.file_path)
        if not files_in_order:
            return

        current_file = self.main_view.current_file()
        try:
            idx = files_in_order.index(current_file) if current_file else -1
        except ValueError:
            idx = -1

        if idx < 0:
            nxt = 0 if direction > 0 else len(files_in_order) - 1
        else:
            nxt = (idx + direction) % len(files_in_order)
        target_file = files_in_order[nxt]

        target_results = [r for r in results if r.file_path == target_file]
        if not target_results:
            return
        target = target_results[0] if direction > 0 else target_results[-1]
        query = self.main_view.current_query()
        item = HistoryItem(target.file_path, target.page_index, query, "search")
        # 다음 파일로 갔을 때 첫/마지막 매치로 위치 보정 — 261108-22(§4.9): 연 뒤에(처음 보는 파일은 배경에서 데운 뒤 열린다)
        def _fix():
            QApplication.processEvents()
            if direction < 0 and self.main_view._matches:
                # 261025-11(검색창 SOT §8): 연 쪽(그 파일의 마지막 결과 쪽)의 마지막 매치 — 문서 전체를 다 모으기를 기다리지 않는다
                self.main_view.select_last_match_on_page()
            # direction > 0 이면 main_view 가 결과 쪽의 첫 매치로 시작
        self._load_main(item, then=_fix)

    # ===== 스크린샷 ====================================================
    # ===== 인쇄 (260603-3) =============================================
    def action_encrypt_pdf(self):
        """260611-57: 현재 PDF에 암호·권한을 설정해 암호화 사본으로 저장."""
        cur = self.main_view.current_file()
        if not (cur and str(cur).lower().endswith(".pdf") and self.main_view._doc is not None):
            QMessageBox.information(self, tr("암호화"), tr("암호화할 PDF를 먼저 여세요."))
            return
        import fitz
        live = self.main_view._doc.doc
        # 261010-27(보안 SOT §4·S9): 암호화는 새 파일로 다시 쓰므로 그 파일의 서명은 무효가 된다(원본 서명은 그대로)
        try:
            from viewer.sign_core import doc_is_signed
            if doc_is_signed(live) and QMessageBox.question(
                    self, tr("암호화"),
                    tr("이 문서에는 전자서명이 있습니다. 암호화한 새 파일에서는 서명이 무효가 됩니다(원본 파일의 서명은 그대로 유효합니다).\n"
                       "서명을 지키려면 암호화를 먼저 하고 서명은 나중에 하세요. 그래도 암호화할까요?")
            ) != QMessageBox.StandardButton.Yes:
                return
        except Exception:
            pass
        from viewer.widgets.encrypt_dialog import EncryptDialog
        dlg = EncryptDialog(self, file_name=Path(cur).name)
        # 이미 암호화된 문서면 기존 암호·수준·권한 프리필 + 제한 상태면 잠금
        try:
            from viewer import secure_store
            meth = str((live.metadata or {}).get("encryption", "") or "")
            saved_pw = secure_store.recall_any(cur) or ""
            # 인증 후 is_encrypted/needs_pass 값이 달라지는 PyMuPDF 차이를 고려해
            # 메타데이터 암호화 문자열·저장암호 존재로도 암호화 여부를 판단
            is_enc = (bool(meth) or bool(getattr(live, "is_encrypted", False))
                      or bool(saved_pw))
            if is_enc:
                perm = int(getattr(live, "permissions", -1))
                is_128 = "128" in meth
                locked = (perm != -1) and not bool(perm & fitz.PDF_PERM_MODIFY)
                dlg.prefill(open_pw=saved_pw, is_128=is_128, perm=perm, locked=locked)
        except Exception:
            pass
        try:
            if run_modal(dlg) != dlg.DialogCode.Accepted:
                return
            args = dlg.result_args()
        finally:
            for _ed in (getattr(dlg, "ed_open", None), getattr(dlg, "ed_owner", None)):
                if _ed is not None:
                    _ed.clear()         # 261205-89·261207-11(문서 보안 SOT §6.4, 점검 261207-9 F8): 취소 길도(미리 채운 기억 암호까지) 칸을 비운다
        from PyQt6.QtWidgets import QFileDialog
        default = str(Path(cur).with_name(tr('{stem}_암호화.pdf').format(stem=Path(cur).stem)))
        out, _ = QFileDialog.getSaveFileName(self, tr("암호화 PDF 저장"), default, tr("PDF 파일 (*.pdf)"))
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        if Path(out).resolve() == Path(cur).resolve():
            QMessageBox.warning(self, tr("암호화"), tr("원본과 다른 경로로 저장하세요."))
            return
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
        try:
            # 열려있는(인증된) 문서를 변형하지 않도록 새 문서로 복사 후 암호화 저장
            # (live.save(encryption=...) 는 메모리 문서를 바꿔 메인 썸네일이 하얗게 되는 문제)
            out_doc = fitz.open()
            try:                        # 261205-89(C10): 실패해도 새 문서를 닫는다
                out_doc.insert_pdf(live)
                try:
                    out_doc.set_toc(live.get_toc() or [])
                except Exception:
                    pass
                try:
                    if live.metadata:
                        out_doc.set_metadata(live.metadata)
                except Exception:
                    pass
                out_doc.save(
                    out, encryption=args["encryption"], owner_pw=args["owner_pw"],
                    user_pw=args["user_pw"], permissions=args["permissions"],
                    garbage=4, deflate=True)
            finally:
                out_doc.close()
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, tr("암호화"), tr('저장 실패: {e}').format(e=e))
            return
        QApplication.restoreOverrideCursor()
        # 방금 설정한 열기 암호를 새 파일에 대해 기억(선택)
        if args.get("open_pw"):
            try:
                from viewer import secure_store
                if secure_store.available() and QMessageBox.question(
                    self, tr("암호 기억"),
                    tr("방금 설정한 열기 암호를 이 PC·계정에 안전하게 기억할까요?")
                ) == QMessageBox.StandardButton.Yes:
                    secure_store.remember_password(out, args["open_pw"])
            except Exception:
                pass
        # 260611-61: 같은 폴더에 새 파일이 생겼으면 책갈피창 새로고침
        try:
            root = getattr(self.bookmark_tree, "_root_dir", None)
            if root and Path(out).resolve().parent == Path(root).resolve():
                self.bookmark_tree.refresh()
        except Exception:
            pass
        QMessageBox.information(self, tr("암호화"), tr('암호화 저장 완료:\n{out}').format(out=out))

    def _on_thumb_screenshot_pages(self, pages):
        """260616-21: 썸네일 다중선택 → 선택 페이지를 스크린샷 스트립에 복사."""
        # 260618-1: 내용 복사(추출) 권한 없으면 차단
        if not getattr(self, "_perm_can_copy", True):
            self.status.showMessage(tr("이 문서는 복사(캡처) 권한이 없습니다."), 3000)
            return
        cur = self._thumb_doc_path()
        pages = sorted({int(p) for p in (pages or []) if p is not None})
        if not cur or not pages:
            return
        from viewer import screenshot as ss
        added = 0
        for p in pages:
            try:
                png = ss.render_page_png(cur, p, "")
                self.shot_strip.add_item(
                    str(png), kind="image",
                    label=f"{Path(cur).stem} p.{p + 1}",
                    src_pdf=str(cur), src_page=p, prepend=False)
                added += 1
            except Exception:
                continue
        if added:
            try:
                self.act_toggle_shot.setChecked(True)
                self._sync_right_layout()
            except Exception:
                pass
            self.status.showMessage(tr('캡처 {added}장 추가됨').format(added=added), 3000)

    def _ensure_shots_visible(self):
        """260603-3: 스크린샷 항목이 있으면 패널 자동 표시(기본은 숨김)."""
        if self.shot_strip.list.count() > 0 and not self.act_toggle_shot.isChecked():
            self.act_toggle_shot.setChecked(True)   # toggled→shot_strip.setVisible(True)

    def _hide_shots_if_empty(self):
        """260606-3: 스크린샷이 모두 삭제되면 창을 숨김."""
        if self.shot_strip.list.count() == 0 and self.act_toggle_shot.isChecked():
            self.act_toggle_shot.setChecked(False)

    def action_screenshot(self, checked: bool = False, view=None):
        """v1.5.0 M3 + M8 + v1.6.2: 캡처 시 원본 PDF + 페이지 메타 동봉.
        260606-8: view 인자로 특정 메인 창을 캡처(없으면 활성 창).

        PDF 저장 시 PNG 가 아닌 원본 PDF 페이지를 1:1 로 복사해
        품질 손실·좌우 배경 확장 없이 내보내기 위함.
        """
        view = view or self.main_view
        # v1.6.3 B2: view 전체(스크롤바·레터박스 포함) → 렌더된 페이지 영역만 캡처
        pix = view.grab_page()
        # 260606-5: 캡처 이미지를 클립보드에도 복사(다른 프로그램에 붙여넣기 용도)
        if pix is not None and not pix.isNull():
            self._copy_image_to_clipboard(pix)
        cur = view.current_file()
        src_name = Path(cur).name if cur else "screenshot.pdf"
        is_pdf = bool(cur and cur.lower().endswith(".pdf"))
        cur_page = view.current_page() if is_pdf else None
        cur_query = view.current_query() if is_pdf else None   # v1.6.4 C3
        cur_mode = getattr(view, "_search_mode", None) if cur_query else None   # 261014-18(검색창 SOT §4.1)

        try:
            if view.is_two_page_mode():
                left, right = ss.split_pixmap_horizontally(pix)
                saved_l = ss.save_screenshot(left, source_name=src_name, suffix="_L")
                saved_r = ss.save_screenshot(right, source_name=src_name, suffix="_R")
                disp = Path(src_name).stem        # 260606-13: 라벨=파일명(확장자 제외)
                # 2장 보기: 좌 = N, 우 = N+1 (우측이 페이지 범위 밖이면 None)
                left_page = cur_page if is_pdf else None
                right_page = (cur_page + 1) if is_pdf and cur_page is not None else None
                if right_page is not None and view._doc is not None:
                    if right_page >= view._doc.page_count:
                        right_page = None   # 원본에 우측 페이지 없음 → PNG 폴백
                self.shot_strip.add_item(
                    str(saved_l), kind="image", label=disp,
                    thumb_pdf_path=cur if is_pdf else None,
                    src_pdf=cur if is_pdf else None,
                    src_page=left_page,
                    src_query=cur_query, src_mode=cur_mode,
                    prepend=False,
                )
                # 우측 페이지가 존재할 때만 (홀수 페이지 끝일 수도 있음)
                if is_pdf and right_page is not None:
                    self.shot_strip.add_item(
                        str(saved_r), kind="image", label=disp,
                        thumb_pdf_path=cur,
                        src_pdf=cur, src_page=right_page,
                        src_query=cur_query, src_mode=cur_mode,
                        prepend=False,
                    )
                else:
                    self.shot_strip.add_item(
                        str(saved_r), kind="image", label=disp,
                        prepend=False,
                    )
                self.status.showMessage(tr('캡처 (좌/우): {name}, {name1}').format(name=saved_l.name, name1=saved_r.name), 4000)
            else:
                saved = ss.save_screenshot(pix, source_name=src_name)
                # 261104-3(사진 보기 SOT 4.5): 사진 위에서 잡았으면 원본 사진 경로를 카드에 — PDF 저장은 잡은 그림 그대로(확대 중이면 일부라서)
                src_photo = cur if (cur and getattr(getattr(view, "_doc", None), "is_photo", False)
                                    and not getattr(view._doc, "is_broken", False)) else None
                self.shot_strip.add_item(
                    str(saved), kind="image", label=Path(src_name).stem,
                    thumb_pdf_path=cur if is_pdf else None,
                    src_pdf=cur if is_pdf else None,
                    src_page=cur_page,
                    src_query=cur_query, src_mode=cur_mode,
                    prepend=False, src_photo=src_photo,
                )
                self.status.showMessage(tr('캡처 저장: {name}').format(name=saved.name), 4000)
            # 260606-19: 드로어에 있으면 슬라이드 표시(1.5초 자동 접기), 아니면 패널 표시
            if getattr(self, "_panel_in_drawer", False):
                self._drawer_auto_show()
            else:
                self._ensure_shots_visible()        # 캡처했으니 패널 표시
        except Exception as e:
            QMessageBox.warning(self, tr("캡처 실패"), str(e))

    def action_save_screenshot_pdf(self, _checked=False, *, ask_open: bool = True):
        """v1.6.2: 카드 메타 기반으로 원본 PDF 페이지를 통째로 복사 (export_pdf_from_meta).

        원본 PDF 정보가 있는 카드는 fitz `insert_pdf` 로 페이지를 그대로 복사 →
        페이지 크기·텍스트·벡터 100% 보존, 좌우 배경 확장 없음.
        원본 정보 없는 카드(외부 이미지 등)는 PNG 폴백.

        261008-1(스크린샷 SOT §7, 사용자 요청): 저장한 뒤 **이 창에 불러올지** 묻는다.
        `ask_open=False` 는 종료할 때의 저장(§9) — 곧 닫힐 창에 불러올 까닭이 없다.
        `_checked` 는 단추 `clicked(bool)` 이 넣는 값을 받아 버리는 자리다.
        """
        meta = self.shot_strip.all_meta()
        if not meta:
            QMessageBox.information(self, tr("안내"), tr("저장할 캡처가 없습니다."))
            return False
        # v1.6.4 C1: 저장 옵션 대화상자 (검색어 형광펜 / 상단 파일명 / 하단 페이지번호)
        from viewer.widgets.screenshot_pdf_dialog import ScreenshotPdfDialog  # 260825: 지연 임포트
        dlg = ScreenshotPdfDialog(self._prefs, self)
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return False
        opts = dlg.result_options()
        # 선택값을 prefs 에 기억 → 다음 저장의 기본값
        self._prefs["pdf_save_show_query"] = bool(opts["show_query"])
        self._prefs["pdf_save_show_filename"] = bool(opts["show_filename"])
        self._prefs["pdf_save_show_pageno"] = bool(opts["show_pageno"])
        self._save_settings_now()

        prefix = _dt.datetime.now().strftime("%y%m%d_%H%M_")
        default = f"{prefix}screenshots.pdf"
        out, _ = QFileDialog.getSaveFileName(self, tr("캡처 PDF 저장"), default, "PDF (*.pdf)")
        if not out:
            return False
        # 261014-7(스크린샷 SOT §7): 원본 쪽은 **인쇄와 같은 굽기**를 거친 원천에서 — 저장 전 꾸밈·사진·하이퍼링크도 나온다.
        #   종전에는 원본을 그대로 복사해 저장 전 꾸밈이 빠졌다. 구울 것이 없으면 원본 그대로(비용 0).
        baked = {}
        meta = [dict(m) for m in meta]
        for m in meta:
            sp = m.get("src_pdf")
            if sp:
                if sp not in baked:
                    try:
                        baked[sp] = self._baked_src(sp, True)
                    except Exception:
                        baked[sp] = sp
                m["src_name"] = sp                     # 머리말 파일 이름은 원래 이름으로
                m["src_pdf"] = baked[sp]
        # 261211-74(스크린샷 SOT §7, 점검 261211-72 K18): 열린 파일은 대상으로 받지 않고, 배경에서 `.part` 에 쓴 뒤 바꿔 넣는다 —
        #   종전에는 메인 스레드가 고른 자리에 바로 써(취소 없음) 실패하면 옛 파일이 반쯤 쓴 파일이 됐고, 지금 연 원본을 고르면
        #   (덮어쓰지는 못하고 — 열린 파일이라) 알림 없이 저장 오류 창으로 끝났다(실측). 원본 덮어쓰기는 `_finalize_save` 한 길만.
        out = Path(out)
        srcs = [str(m[k]) for m in meta for k in ("src_name", "src_pdf") if m.get(k)]
        if self._shot_pdf_target_busy(out, srcs):
            QMessageBox.information(self, tr("캡처 PDF 저장"),
                                    tr("지금 열려 있는 PDF 에는 캡처 PDF 를 저장할 수 없습니다 — 다른 이름을 고르세요."))
            return False
        part = out.with_name(out.name + ".part")
        label = tr("캡처 PDF 저장")

        def _job(progress):
            ss.export_pdf_from_meta(
                meta, part,
                show_query=opts["show_query"],
                show_filename=opts["show_filename"],
                show_pageno=opts["show_pageno"],
                progress=lambda d, t, _l: progress(d, t, label),
            )
        res = self._run_merge_job(_job, label, lower=bool(ask_open), reads=sorted(set(srcs)))
        err = None
        if res.get("ok"):
            err = self._file_op_bg(lambda: os.replace(str(part), str(out)), tr('새 이름으로 저장 중: {name}').format(name=out.name))
        if not res.get("ok") or err is not None:
            try:
                part.unlink(missing_ok=True)                 # 실패·취소 — 쓰다 만 것만 지우고 그 자리의 옛 파일은 그대로
            except OSError:
                pass
            if err is not None or res.get("err"):
                QMessageBox.warning(self, tr("PDF 저장 실패"), str(err or res.get("err")))
            return False
        saved = out
        self.status.showMessage(tr('PDF 저장: {saved}').format(saved=saved), 4000)
        if ask_open:
            self._offer_open_saved_shot_pdf(str(saved))
        return True                          # 260906-3: 종료 시 확인이 결과를 본다

    def _shot_pdf_target_busy(self, out, srcs) -> bool:
        """261211-74(스크린샷 SOT §7, K18): 캡처 PDF 를 쓸 수 없는 자리인가 — 이 창이 연 PDF(본문·2분할)·카드의 원본·
        내린 일이 읽는 파일·다른 PolyPinax 창이 연 파일. 원본 덮어쓰기는 `_finalize_save` 한 길만 한다."""
        from viewer.instance_link import same_file
        here = [mv.current_file() for mv in getattr(self, "_mv", []) if mv.current_file()]
        if any(same_file(p, out) for p in here + list(srcs or [])):
            return True
        if self._lowered_reader(out):
            return True
        link = getattr(self, "_instance_link", None)
        if link is not None and Path(out).exists():
            if self._peer_bg(lambda: link.holders(out), tr("다른 PolyPinax 창 확인 중…")):
                return True
        return False

    def _offer_open_saved_shot_pdf(self, path: str):
        """261008-1(스크린샷 SOT §7): 저장한 스크린샷 PDF 를 이 창에 불러올지 묻고, 그러면 연다.

        여는 길은 병합 뒤와 **같다**(사용자 결정) — `_reveal_created_file`: 책갈피창 폴더 안이면
        그 목록에서, 파일 모드면 그 목록에 더해 골라 연다. 그 밖이면 `add_pdfs`(끌어 놓기와 같은
        규칙 — 보던 파일 + 저장한 파일 한 목록)로 더하고 본문에 연다.
        """
        if not path or not Path(path).exists():
            return
        if QMessageBox.question(
                self, tr("캡처 PDF 저장"),
                tr('저장했습니다:\n{name}\n\n이 창에 불러올까요?').format(name=Path(path).name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes) != QMessageBox.StandardButton.Yes:
            return
        try:
            if self._reveal_created_file(path):
                return
            self.add_pdfs([path])
            bt = self.bookmark_tree
            if any(str(Path(f)) == str(Path(path)) for f in bt.all_file_paths()):
                bt.tree.blockSignals(True)
                try:
                    bt._select_top_file(path)
                finally:
                    bt.tree.blockSignals(False)
                bt._pending_nav = None
            self._load_main(HistoryItem(str(path), 0, "", "bookmark"))
        except Exception as e:
            QMessageBox.warning(self, tr("불러오기 실패"), str(e))

    # ===== 설정 ========================================================
    # v1.6.2: 4단 기본값. 우측 패널 안쪽 세로 splitter 는 self.right_splitter.
    # 260611-75: 책갈피창(1단) 기본 폭 축소(240→185), 줄인 만큼 메인 뷰어(3단)로.
    DEFAULT_SPLITTER_SIZES = [185, 160, 815, 540]
    DEFAULT_RIGHT_SPLITTER_SIZES = [520, 380]

    def _restore_settings(self):
        qs = QSettings()
        geom = qs.value("geometry")
        if geom:
            self.restoreGeometry(geom)

        # v1.6.2: splitter 자식 4개. 이전 v1.6.x 의 5단 저장값은 길이가 안 맞아 폴백됨.
        ss_state = qs.value("splitter")
        restored = False
        # 260611-75: 책갈피창 기본 폭 축소를 1회 강제 적용(옛 240px 저장 폭 무시 → 새 기본).
        if not qs.value("layout_narrow_v1780"):
            qs.setValue("layout_narrow_v1780", "1")
            ss_state = None
        if ss_state:
            try:
                if self.splitter.restoreState(ss_state):
                    sizes = self.splitter.sizes()
                    if (len(sizes) == self.splitter.count()
                            and all(s >= 0 for s in sizes)
                            and sum(sizes) >= 200
                            and sizes[-1] >= 50):
                        restored = True
            except Exception:
                restored = False
        if not restored:
            self.splitter.setSizes(self.DEFAULT_SPLITTER_SIZES)

        # v1.6.2: 우측 세로 splitter 도 복원
        right_state = qs.value("right_splitter")
        right_restored = False
        if right_state:
            try:
                if self.right_splitter.restoreState(right_state):
                    rsz = self.right_splitter.sizes()
                    if (len(rsz) == 2 and all(s >= 0 for s in rsz)
                            and sum(rsz) >= 100):
                        right_restored = True
            except Exception:
                right_restored = False
        if not right_restored:
            self.right_splitter.setSizes(self.DEFAULT_RIGHT_SPLITTER_SIZES)

        # 261008(다국어 SOT §4 ①): 읽기 **전에** 설정 파일이 있었는지 — 없으면 첫 실행(설치 언어·OS 언어로)
        try:
            self._settings_existed = settings_store.settings_path(self.SETTINGS_FILE).exists()
        except Exception:
            self._settings_existed = True
        data = settings_store.load(self.SETTINGS_FILE)

        # 환경설정 적용 (v1.6.2: history 관련 키 제거)
        self._prefs = dict(data.get("preferences", {}))
        self._shared_pic_base = settings_store.shared_picture(self._prefs)   # 명함 창과 함께 바꾸는 값의 기준(명함찾기 SOT §5.24.9)
        # 261008(다국어 SOT §4): 언어가 없으면 한 번 정해 설정에 넣는다(이후엔 설정이 기준).
        #   설정 파일이 이미 있으면 ko — 이 기능 전 설치본은 모두 한국어였다.
        if not self._prefs.get("language"):
            from viewer import i18n as _i18n
            self._prefs["language"] = _i18n.initial_language(
                getattr(self, "_settings_existed", True))
        self._prefs.setdefault("restore_session", True)
        self._prefs.setdefault("start_view_single", True)   # 260628-13: 시작 시 1단+쪽맞춤
        # 태그 SOT §3.5: 260830 옵트인(기본 꺼짐) → 261113-10 덧붙임(사용자 결정) **기본 켬** — 사진(§5.7)처럼
        #   자동 태그가 목록에 나오게. 형식을 정해진 7개로 줄이고 확실한 속성(§5.3.1)을 더해 옵트인 이유가 약해졌다.
        self._prefs.setdefault("auto_tag_enabled", True)
        # ★ 1회 마이그레이션: beta.104 는 옵트인 UI 없이 기본 켜짐으로 나가
        #   settings.json 에 true 가 저장돼 있다 — 그것은 사용자의 명시적 선택이
        #   아니므로 한 번 강제로 끈다(이후에는 환경설정 체크가 유일한 켜는 길).
        if not self._prefs.get("auto_tag_optin_migrated", False):
            self._prefs["auto_tag_enabled"] = False
            self._prefs["auto_tag_optin_migrated"] = True
        if not self._prefs.get("auto_tag_on_migrated", False):     # 261113-10 덧붙임: 꺼 둔 설정을 한 번 켠다
            self._prefs["auto_tag_enabled"] = True
            self._prefs["auto_tag_on_migrated"] = True
        self._prefs.setdefault("autotag_summary_shown", False)  # §8.2 첫 실행 요약 1회
        # 261105-6(태그 SOT §5.7, 사용자 결정): 사진 자동 태그(날짜·지역·장비·스크린샷)·종류(영수증·명함·서류)·인물(261122-15)은 기본 켬
        self._prefs.setdefault("photo_auto_tag", True)
        self._prefs.setdefault("photo_kind_ocr", True)
        self._prefs.setdefault("photo_people", True)          # 261122-15: 인물(얼굴) 자동 태그 — 기본 켬(태그 SOT §5.7)
        # 260901-3: 책갈피 목록 보기 — 기본 트리(사용자 지정). 두 트리(상·하단)에 함께 적용.
        self._prefs.setdefault("bookmark_tree_view", True)
        try:
            _tv = bool(self._prefs.get("bookmark_tree_view", True))
            for _bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
                if _bt is not None:
                    _bt.set_tree_view(_tv)
                    _bt.viewListModeChanged.connect(self._on_bookmark_view_mode_changed)
        except Exception:
            pass
        self._prefs.setdefault("restore_last_page", True)
        # 260906-3(사용자 결정): 시작 동작 3택 — 아무것도 지정하지 않고 실행했을 때 무엇을 열까.
        #   last(기본) = 1번째 뷰어가 마지막에 보던 **그 형태 그대로**(폴더면 폴더, 파일이면 그 파일만)
        #   path       = 지정한 폴더/파일
        #   none       = 아무것도 열지 않음(빈 화면 — 억지로 만들지 않는다)
        _had_startup = "startup_mode" in self._prefs
        self._prefs.setdefault("startup_mode", "last")
        self._prefs.setdefault("startup_path", "")
        if not _had_startup and not self._prefs.get("restore_session", True):
            self._prefs["startup_mode"] = "none"      # 구 `restore_session=False` 1회 승계
        self._prefs.setdefault("restore_screenshots", False)   # 260906-3: 시작은 항상 빈 목록
        self._prefs.setdefault("screenshot_max", 30)
        self._prefs.setdefault("pdf_save_show_query", False)      # v1.6.4
        self._prefs.setdefault("pdf_save_show_filename", False)   # v1.6.4
        self._prefs.setdefault("pdf_save_show_pageno", False)     # v1.6.4
        self._prefs.setdefault("bookmarker_mode", "auto")         # v1.6.16
        self._prefs.setdefault("bookmarker_save_pdf", True)       # v1.6.16
        self._prefs.setdefault("bookmarker_overwrite", False)     # 260606-4
        self._prefs.setdefault("bookmarker_ocr_font_auto", True)  # v1.15.0/260606-4
        self._prefs.setdefault("bookmarker_save_txt", False)      # v1.6.16
        self._prefs.setdefault("bookmarker_open_after", True)     # v1.6.16
        self._prefs.setdefault("bookmarker_review", True)         # 260904-1: 저장 전 검토 표
        self._prefs.setdefault("show_panel_toolbar", True)        # 260606-25: 기본 보이기
        # 260609-2/28: 페이지 경계에서 다음/이전 파일 이동 — 기본 켜짐.
        #   미설정(None 포함)이면 True 로(예전 null 저장본도 켜지도록).
        if self._prefs.get("cross_file_nav") is None:
            self._prefs["cross_file_nav"] = True
        self._prefs.setdefault("page_flip_anim", True)            # 260914-1(입력 SOT §2.9)
        self._prefs.setdefault("page_scroll_mode", "page")        # 260914-1(입력 SOT §2.10)
        self._prefs.setdefault("lite_flip", "auto")               # 261021-1(응답성 SOT §4.7)
        self._apply_page_flow_prefs()
        self._prefs.setdefault("hyperlink_url_allowlist", [])     # 260609-3
        self._prefs.setdefault("presentation_pointers", [])       # 260609-5
        self._prefs.setdefault("presentation_pointer_active", 0)  # 260609-5
        self._prefs.setdefault("presentation_overlap_pct", 10)    # 260609-6
        self._prefs.setdefault("presentation_dual", False)        # 260905(§4.1)
        self._prefs.setdefault("presentation_facing", False)      # 260905(§4.1)
        self._prefs.setdefault("presentation_other_screen", False)  # 261021-3(발표 SOT §6.1)
        self._prefs.setdefault("presentation_back_zone_pct", None)  # 261025-3(발표 SOT §3.1) — None = presentation.BACK_ZONE_DEFAULT
        self._prefs.setdefault("presentation_vocab", False)  # 261107-37(발표 SOT §6.2)
        self._prefs.setdefault("presentation_side_panel", False)       # 261205-9(발표 SOT §6.5)
        self._prefs.setdefault("presentation_side_kind", _SIDE_KINDS[0])  # 261205-9(§6.5)
        self._prefs.setdefault("presentation_side_font", _SIDE_FONT_DEFAULT)   # 261205-9(§6.5)
        self._prefs.setdefault("presentation_side_pin", False)         # 261205-9(§6.5)
        self._prefs.setdefault("presentation_page_color", None)        # 261205-33(발표 SOT §6.7)
        self._prefs.setdefault("page_color", "default")                # 261205-33·-44(디자인 SOT §2.26) — 옛 None 은 흰색으로 읽는다(norm_choice)
        self._prefs.setdefault("presentation_pens", [])           # 260609-16(F3)
        self._prefs.setdefault("presentation_pen_active", 0)      # 260609-16(F3)
        self._prefs.setdefault("presentation_pen_keys", [])       # 260609-16(F3)
        self._prefs.setdefault("presentation_pen_straight", True) # 260609-18(G3)
        self._prefs.setdefault("presentation_eraser_widths", [12, 30])  # 260609-20(I3)
        # 260611-2: 본문·발표 공유 선긋기 — 옛 main_pens/presentation_pens 에서 1회 승계
        if not self._prefs.get("draw_pens"):
            self._prefs["draw_pens"] = (self._prefs.get("main_pens")
                                        or self._prefs.get("presentation_pens") or [])
        self._prefs.setdefault("draw_line_mode", 0)
        if not self._prefs.get("draw_eraser_widths"):
            self._prefs["draw_eraser_widths"] = (
                self._prefs.get("presentation_eraser_widths") or [12, 30])
        self._prefs.setdefault("draw_highlight_alpha", 35)
        self._prefs.setdefault("capture_global", False)           # 260611-3(6)
        self._prefs.setdefault("recording_dir", "")               # 260609-17(F4)
        self._prefs.setdefault("presentation_title_dir", "")      # 261211-175(발표 SOT §6.11)
        self._prefs.setdefault("presentation_title_pick", {})     # 261211-175
        self._prefs.setdefault("recording_audio_mode", "mic")     # 260609-17(F4)
        self._prefs.setdefault("recording_mic", "")               # 260609-17(F4)
        self._prefs.setdefault("recording_system", "")            # 260609-17(F4)
        self._prefs.setdefault("recording_keys", [])              # 260609-17(F4)
        self._prefs.setdefault("ffmpeg_path", "")                 # 260609-17(F4)
        self._prefs.setdefault("recording_test_ok", False)        # 260611-25
        self._prefs.setdefault("merge_presets", [])               # 260611-36
        self._prefs.setdefault("hyperlink_top_offset_px", 10)     # 260609-11(C8)
        self._prefs.setdefault("online_dict_enabled", True)       # 260615-9(P11)/260618-10: 기본 켜기
        self._prefs.setdefault("update_repo", "")                 # 260618-11: GitHub OWNER/REPO
        self._prefs.setdefault("auto_check_update", True)         # 260618-11: 시작 시 업데이트 확인
        self._prefs.setdefault("auto_download_update", True)      # 260618-24: 백그라운드 미리 다운로드
        # 260628-6(④): 기본값은 **stable**. 1.0 이전에는 어차피 update_controller 가
        #   채널을 beta 로 강제하므로 오늘 동작은 그대로이고, **1.0 이후** 설정을 만진 적 없는
        #   사용자가 계속 베타를 받는 고착만 막는다. 사용자가 메뉴로 고른 경우엔
        #   `update_channel_explicit=True` 가 찍히므로 그 선택을 존중한다.
        self._prefs.setdefault("update_channel", "stable")        # 260618-33/36, 260628-6
        self._prefs.setdefault("update_channel_explicit", False)  # 260628-6
        try:    # 1.0 전환 1회: 명시 선택이 아니면 stable 로 되돌린다.
            _major = int((__version__.lstrip("vV").split(".")[0]) or "0")
            if (_major >= 1 and not self._prefs.get("update_channel_explicit")
                    and str(self._prefs.get("update_channel", "")).lower() == "beta"):
                self._prefs["update_channel"] = "stable"
        except Exception:
            pass
        self._prefs.setdefault("stdict_key", "")
        self._prefs.setdefault("onterm_key", "")
        self._prefs.setdefault("law_oc", "")
        self._prefs.setdefault("kcsc_key", "")        # 260618-37: 국가건설기준센터 OPEN API 키
        self._prefs.setdefault("kipo_signkey", "")    # 260618-43: 특허(KIPRIS) ServiceKey
        self._prefs.setdefault("patent_save_dir", "")  # 260618-47: 특허 PDF 저장 폴더
        self._prefs.setdefault("translate_auth", "api")   # 260621-P0/P3: api|login(구독 OAuth)
        self._prefs.setdefault("anthropic_api_key", "")   # 260621-P0: 번역(Claude) API 키
        self._prefs.setdefault("translate_model", "claude-opus-4-8")  # 260621-P0
        self._prefs.setdefault("translate_consent", False)  # 260621-P0: 외부 전송 동의
        self._prefs.setdefault("view_scales", {})                # 261021-5(입력 SOT §3.2)
        self._apply_prefs(self._prefs)
        try:
            self._apply_view_scales()
        except Exception:
            pass
        # 260606-19: 단축키 오버라이드 적용
        try:
            self._apply_shortcuts((self._prefs or {}).get("shortcuts", {}))
        except Exception:
            pass
        # 260611-3(6): 화면 캡처 전역 단축키 등록(설정 켜진 경우)
        try:
            self._refresh_global_capture_hotkey()
        except Exception:
            pass

        self._recent_folders = list(data.get("recent_folders", []))
        self._refresh_recent_menu()
        self._recent_files = [str(p) for p in data.get("recent_files", []) if p]
        self._refresh_recent_files_menu()
        self._recent_searches = [dict(r) for r in (data.get("recent_searches") or [])
                                 if isinstance(r, dict) and str(r.get("query", "")).strip()][: self.MAX_RECENT_SEARCHES]
        self._refresh_recent_searches_menu()

        dpi = int(data.get("render_dpi", 192))
        fit_mode = data.get("fit_mode", "page")     # 261008: 내부 키(옛 '쪽 맞춤' 은 set_fit_mode 가 바꾼다)
        for mv in self._mv:                       # 260606-8: 두 창 모두 적용
            mv.set_base_dpi(dpi)
            if hasattr(mv, "set_fit_mode"):
                mv.set_fit_mode(fit_mode)

        # v1.6.23: 패널 가시성 — panels_visible 로 저장·복원, 기본 True.
        # panel_show_* prefs 키(v1.6.22 잔재)는 무시.
        legacy = data.get("panels_visible") or {}
        sv = bool(legacy.get("search_results", True))
        self.act_toggle_search.setChecked(sv)
        self.search_tabs.setVisible(sv)          # 260603: 명시 적용(기본 보이기)
        # 260603-3: 스크린샷 패널은 기본 숨김 — 캡처/복원으로 항목이 있으면 자동 표시
        self.act_toggle_shot.setChecked(False)
        self.shot_strip.setVisible(False)
        # 메뉴 탭 아래 세부 줄 가시성 · 모음 내용(261024-1, 디자인 SOT §2.9)
        self._ribbon.set_rows_visible(bool(self._prefs.get("show_panel_toolbar", True)))
        self._apply_collection()

        # 즐겨찾기 로드 (세션 복원 여부와 무관)
        self._favorites = list(data.get("favorites", []))
        self._law_favorites = list(data.get("law_favorites", []))   # 260616-6
        self._kcsc_favorites = list(data.get("kcsc_favorites", []))  # 260618-39
        self._kipo_favorites = list(data.get("kipo_favorites", []))  # 260618-43
        self._refresh_favorites_menu()

        # 260603-4: 단어장·읽기 설정 복원(모든 선택 유지)
        try:
            self.study_panel.apply_settings(data.get("study_settings") or {})
            ra = data.get("read_aloud") or {}
            if ra.get("mode"):
                self.read_aloud.mode = ra["mode"]
            if ra.get("rate"):
                self.read_aloud.set_rate(int(ra["rate"]))
            if ra.get("voice"):
                self.read_aloud.set_voice(ra["voice"])
            if ra.get("source"):
                self.read_aloud.source = ra["source"]      # 261205-45(영상·음성 SOT §1.12): 읽을 글 원문·번역문
        except Exception:
            pass

        # 260906-1(응답성 SOT §4.2 '시작 복원은 창을 띄운 뒤'): 여기까지는 위젯 상태만 —
        #   비용이 파일 수에 비례하는 일(폴더 열기·마지막 문서·스크린샷)은 창이 뜬 뒤로 미룬다.
        #   `__init__` 안에서 폴더를 열면 그 폴더가 큰 만큼 **창이 뜨기도 전에** 멈추고
        #   스플래시만 남는다(260905 사용자 보고: 외장 드라이브 루트가 마지막 폴더였던 경우).
        self._apply_start_view()          # 첫 화면 상태(1단+쪽맞춤)는 시작 동작과 무관하게 적용
        # 260906-3: 캡쳐 모드·크기는 파일을 여는 일이 아니므로 여기서(동기) 복원한다.
        self._restore_capture_prefs(data)
        if str(self._prefs.get("startup_mode", "last")) == "none":
            return                        # 아무것도 열지 않는다
        self._session_data = data
        QTimer.singleShot(0, self._restore_session_deferred)
        QTimer.singleShot(2500, self._warm_up_wordfreq)   # 261009-14: 첫 문서 열기의 wordfreq 불러오기를 미리

    def _restore_capture_prefs(self, data: dict) -> None:
        """260606-17: 캡쳐 모드/복사크기/사용자 크기 복원 — 파일을 열지 않으므로 시작 동작과 무관."""
        try:
            self._cap_mode = str(data.get("capture_mode", "full"))
            from viewer.widgets.icons import split_restore      # 261205-3(디자인 SOT §2.25 C1): 분할 단추 마지막 고른 갈래
            split_restore(data.get("split_last") or {})
            self.search_bar.set_mode(bool(data.get("search_case")), bool(data.get("search_regex")))
            _lr = data.get("capture_last_region")
            self._cap_last_region = list(_lr) if isinstance(_lr, (list, tuple)) and len(_lr) == 5 else None
            self._cap_copy = str(data.get("capture_copy", "visible"))
            cs = data.get("capture_sizes")
            if isinstance(cs, list) and cs:
                from viewer.widgets.capture_settings import normalized   # 261211-87: 옛 판의 언어 글자 기본 이름 → 빈 이름
                self._cap_sizes = normalized(cs)
            self._refresh_capture_labels()
        except Exception:
            pass

    def _startup_target(self, data: dict):
        """260906-3: 시작할 때 열 대상 → (Path, "file"|"folder") 또는 (None, None).

        `startup_mode` 는 세 가지다(§4.x·환경설정 '시작 동작').
          last — 1번째 뷰어가 마지막에 보던 것을 **그 형태 그대로**. 폴더로 보고 있었으면 폴더,
                 파일 하나만 보고 있었으면 **그 파일만**(상위 폴더를 훑지 않는다).
          path — 사용자가 지정해 둔 폴더/파일.
          none — 없음.
        기억해 둔 대상이 사라졌으면 아무것도 열지 않는다 — 대신 다른 것을 열어 주지 않는다.
        """
        mode = str(self._prefs.get("startup_mode", "last"))
        if mode == "none":
            return (None, None)
        kind = None
        if mode == "path":
            target = str(self._prefs.get("startup_path", "") or "")
        else:
            last_open = data.get("last_open") or {}
            target = str(last_open.get("path", "") or "")
            kind = last_open.get("kind")
            if not target:                      # 구 설정 승계(last_open 이 없던 버전)
                target = str(data.get("last_folder", "") or "")
                kind = "folder"
        if not target:
            return (None, None)
        p = Path(target)
        if not p.exists():
            return (None, None)
        if kind not in ("file", "folder"):
            kind = "file" if p.is_file() else "folder"
        return (p, kind)

    def _warm_up_wordfreq(self):
        """261009-14(응답성 SOT §4.4 감사표): wordfreq(OCR 판정의 영어 사전)를 **배경 스레드**에서 한 번 불러 둔다.
        문서를 처음 열 때 메인 스레드가 import·첫 사전 읽기를 치르던 것(설치본 1.9초)을 없앤다 — 한 번, 짧다(≈0.2초)."""
        try:
            import threading
            from viewer.study.wordfreq_fast import warm_up
            threading.Thread(target=warm_up, name="wordfreq-warmup", daemon=True).start()
        except Exception:
            pass

    def _restore_session_deferred(self):
        """260906-1: 이벤트 루프 진입 후(=창이 보인 뒤) 실행되는 시작 대상 열기.

        ※ 오프스크린 테스트처럼 이벤트 루프를 돌리지 않는 곳에서는 **실행되지 않는다** —
          `MainWindow()` 생성만으로 사용자의 마지막 폴더를 열던 부작용도 함께 사라진다.
          테스트가 이 동작을 봐야 하면 이 메서드를 직접 부른다.
        """
        data = getattr(self, "_session_data", None) or {}
        self._session_data = None
        # 261009-14: 명령줄로 PDF 를 받았으면 그것만 연다 — 지난 폴더를 훑지 않는다(main.py 가 표시)
        if getattr(self, "_startup_has_args", False):
            return
        # 미뤄 둔 사이에 이미 무언가를 열었으면(명령줄 인자 PDF·드롭·사용자 조작) 덮지 않는다.
        #   동기 복원 때는 있을 수 없던 경합이라 명시적으로 막는다. 창에 문서가 떠 있는지도
        #   함께 본다 — `_load_main` 을 거치지 않고 뷰에 직접 띄운 경우까지 덮으면 안 된다.
        try:
            opened = any(mv.current_file() for mv in getattr(self, "_mv", []))
        except Exception:
            opened = False
        if self._folder is not None or self._current_main is not None or opened or self._main_opening():
            return                              # 261108-22: 배경에서 데우는 중(아직 본문에 안 열림)도 '이미 열었다'
        if self._photo_restore_start():         # 사진 모드로 켰으면 사진 모드의 마지막 폴더·사진(사진 보기 SOT §6.1, 261105-1)
            self._apply_start_view()
            return

        target, kind = self._startup_target(data)
        if target is None:
            return                              # 빈 화면 그대로 (260906-3)

        # 마지막 메인 문서·페이지 복원 — **지금 연 대상 안의 문서일 때만**.
        #   261108-22(응답성 SOT §4.9): 처음 보는 PDF 는 배경에서 데운 뒤 열린다 — 쪽은 여는 항목에 실어 보내고,
        #   시작 보기(`_apply_start_view`)는 **연 뒤에**(먼저 부르면 문서를 열면서 맞춤이 다시 잡혀 덮어써진다).
        restore = None
        last_main = data.get("last_main")
        if isinstance(last_main, dict) and last_main.get("file_path"):
            try:
                fp = Path(str(last_main.get("file_path")))
                keep_page = bool(self._prefs.get("restore_last_page", True))
                inside = (fp == target) if kind == "file" else (target in fp.parents)
                if fp.exists() and inside:
                    restore = HistoryItem(
                        file_path=str(fp),
                        page_index=(int(last_main.get("page_index") or 0) if keep_page else 0),
                        query=last_main.get("query", ""),
                        origin=last_main.get("origin", "bookmark"),
                        label=last_main.get("label", ""),
                    )
            except Exception:
                restore = None

        if kind == "file":
            # 그 파일만 — 상위 폴더를 훑지 않는다. 쪽은 지난 쪽(맞출 때만)
            self.open_pdf(target, page=(restore.page_index if restore is not None else 0),
                          then=self._apply_start_view)
            return
        self.open_folder(target)
        if restore is not None:
            self._load_main(restore, then=self._apply_start_view)
            return
        self._apply_start_view()      # 260628-13: 시작 보기 상태(1단 + 쪽 맞춤)

    def _apply_start_view(self):
        """260628-13(사용자 요청): 프로그램을 켜면 **'1단' + 쪽 맞춤**으로 시작한다.

        마지막 세션의 레이아웃을 그대로 복원하면 2단이거나 검색·스크린샷 패널이 열린 채
        떠서 첫 화면이 어수선했다. `_vm_single()` 은 보기 탭 '1단'(`_view_acts['single']`)과 **같은 동작**
        (2단 해제 + 검색·스크린샷 패널 숨김 + 우측 레이아웃 동기화)이라 별도 로직을 두지 않는다.

        ※ 세션 복원(`_load_main`)이 **끝난 뒤** 불러야 한다 — 문서를 열면서 맞춤 모드가
          다시 잡히므로, 먼저 부르면 덮어써진다.
        ※ 끄고 싶으면 `start_view_single=False` — 그러면 종전처럼 저장된 레이아웃을 따른다.
        """
        if not self._prefs.get("start_view_single", True):
            return
        try:
            self._vm_single()
        except Exception:
            pass
        for mv in getattr(self, "_mv", []):
            try:
                mv.set_fit_mode(mv.FIT_PAGE)      # 콤보 표시까지 함께 갱신된다
            except Exception:
                pass

    # ===== 설정 (v1.5.1) ===============================================
    def action_open_settings(self):
        """도구 탭 '환경설정'·Ctrl+, — 마지막에 본 항목으로(261107-12, 디자인 SOT §2.14)."""
        return self.open_settings()

    def open_settings(self, page=None, parent=None):
        """261107-12(디자인 SOT §2.14, 사용자 결정): 환경설정을 여는 **한 길** — `page` 는 목록 id
        (`settings_dialog.PAGES` — general·view·photo·tags·shots·shortcuts·ribbon·external·dict·recording·tuning·manage), 없으면 마지막 항목.
        저장은 창의 [적용]·[확인] 이 `_settings_apply` 로. 화면 언어를 바꿨으면 닫을 때 다시 시작할지 묻는다."""
        # 260628(FIX): `SettingsDialog` 는 지역 import — 이름이 모듈에 없어 앱이 끝난 적이 있다
        from viewer.widgets.settings_dialog import SettingsDialog
        _lang_before = (str(self._prefs.get("language", "ko")),
                        bool(self._prefs.get("external_language_packs", False)))
        dlg = SettingsDialog(self._prefs, parent or self, host=self, page=page)
        self._settings_dialog = dlg                 # 검사용(마지막에 연 창)
        run_modal(dlg)
        try:
            self._save_settings_now()               # 창 크기·마지막 항목(settings_window)
        except Exception:
            pass
        if (str(self._prefs.get("language", "ko")),
                bool(self._prefs.get("external_language_packs", False))) != _lang_before:
            self._offer_language_restart()
        try:
            dlg.dispose()                           # 261201-7(응답성 SOT §7.6 ②): 닫은 창을 지운다 — 쌓이면 테마 적용·메모리가 는다
        except Exception:
            pass
        return dlg

    def _settings_apply(self, new_prefs: dict) -> None:
        """환경설정 [적용]·[확인] — 저장 길은 종전 그대로(허용목록 `_apply_prefs` → `_save_settings_now`, 키 보호 마스터 §8.2.0).
        단축키·리본 모음·보기 종류는 곧바로 따라간다(디자인 SOT §2.14)."""
        sc_before = dict((self._prefs or {}).get("shortcuts") or {})
        cap_before = bool((self._prefs or {}).get("capture_global", False))
        col_before = list((self._prefs or {}).get("ribbon_collection") or [])
        io_before = bool((self._prefs or {}).get("ribbon_collection_icon_only", True))   # 261204-46
        at_before = bool((self._prefs or {}).get("auto_tag_enabled", True))
        self._apply_prefs(new_prefs, only_changed=True)   # 261201-7(응답성 SOT §7.6 ③): 바뀐 값만 화면에
        self._photo_apply_view_kind()          # 261104-2(사진 보기 SOT 4.10): 바로 적용 — 재시작 없음
        if dict(self._prefs.get("shortcuts") or {}) != sc_before or bool(self._prefs.get("capture_global")) != cap_before:
            self._apply_shortcuts(self._prefs.get("shortcuts") or {})
            try:
                self._refresh_global_capture_hotkey(notify=True)  # 260611-3(6): 전역 핫키 갱신+알림
            except Exception:
                pass
        if (list(self._prefs.get("ribbon_collection") or []) != col_before
                or bool(self._prefs.get("ribbon_collection_icon_only", True)) != io_before):
            self._apply_collection()
        self._save_settings_now()
        self.status.showMessage(tr("설정 저장됨"), 3000)
        dd = new_prefs.get("dict_default")              # 261107-17(단어장 SOT §11.1): 사전 기본 선택·우선순위 — settings.json 밖, dict.db 에
        if dd is not None:
            self._apply_dict_default(dd.get("use") or [], dd.get("order") or [])
        rules = new_prefs.get("tag_rules")              # 261107-10(태그 SOT §5.8): settings.json 이 아니라 tag_rules.json — 바뀌었으면 곧바로 다시 붙인다
        if rules is not None:
            from viewer import tag_rules as _tr
            from viewer.auto_tag import load_rules
            if _tr.normalize(rules) != _tr.normalize(load_rules()):
                _tr.apply(self, rules)
        if bool(self._prefs.get("auto_tag_enabled", True)) and not at_before:
            # 261113-10 덧붙임(태그 SOT §8.2): PDF 자동 부여를 켜면 곧바로 지금 목록부터 — 종전엔 폴더를 다시 열어야 붙었다(사용자 보고)
            QTimer.singleShot(0, self._start_autotag_scan)

    def _offer_language_restart(self):
        """261008(다국어 SOT §4): 화면 언어는 재시작 뒤 적용 — 지금 언어와 새 언어로 함께 안내."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(APP_NAME)
        box.setText(tr("화면 언어는 PolyPinax 를 다시 시작하면 적용됩니다.\n"
                    "The display language will be applied after PolyPinax restarts."))
        b_now = box.addButton(tr("지금 다시 시작 / Restart now"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("나중에 / Later"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_now)
        run_modal(box)
        if box.clickedButton() is b_now:
            self._restart_app()            # 설정 초기화가 쓰는 재시작 — 닫기는 종료 길(저장 확인)

    def _apply_prefs(self, prefs: dict, only_changed: bool = False):
        # 261201-7(응답성 SOT §7.6 ③): only_changed — 환경설정 [적용]·[확인] 은 바뀐 값만 화면에 적용한다
        #   (테마 다시 칠하기·리본 모음·API 키 게이트가 [확인] 마다 0.35~0.55초). 시작·설정 초기화는 종전대로 모두.
        # v1.6.2: history 관련 키 제거. screenshot_max 만 한도로.
        # v1.6.4: SettingsDialog 가 모르는 pdf_save_* 키는 기존 self._prefs 에서 보존.
        old = dict(getattr(self, "_prefs", {}) or {})
        from viewer.widgets.mode_mark import norm as _mode_mark_norm      # 261211-95 · K45: 지금 모드 표시 모양·기본값은 한 곳
        def _pdf(k):
            return bool(prefs.get(k, old.get(k, False)))
        self._prefs = {
            "restore_session": prefs.get("restore_session", True),
            # 260906-3: 시작 동작 3택(last|path|none)과 지정 경로. ★ 여기 없으면 조용히 유실된다.
            "startup_mode": str(prefs.get("startup_mode",
                                          old.get("startup_mode", "last")) or "last"),
            "startup_path": str(prefs.get("startup_path",
                                          old.get("startup_path", "")) or ""),
            # 260628-13: 허용목록 방식이라 여기 없으면 저장되지 않는다.
            "start_view_single": bool(prefs.get("start_view_single",
                                              old.get("start_view_single", True))),
            # 260906-9(감사, §14.2 함정): 환경설정 '문서 열 때 모드'(편집/보기)가 허용목록에
            #   빠져 있어 **사용자가 고른 값이 조용히 사라졌다**(260822 도입 이후 계속).
            "open_edit_mode": bool(prefs.get("open_edit_mode",
                                             old.get("open_edit_mode", True))),
            # 260908-2(텍스트 창 SOT §3.4): 제목/내용 스타일 값. 허용목록에 없으면
            #   조용히 사라진다(§8.2 함정) — `test_prefs_allowlist.py` 가 지킨다.
            "text_panel_styles": dict(prefs.get("text_panel_styles",
                                                old.get("text_panel_styles", {})) or {}),
            # 261103-2(단어장 SOT §11.1·§13): PDF 마다의 사전 선택 — 허용목록에 없으면 조용히 사라진다
            "dict_file_off": dict(prefs.get("dict_file_off",
                                            old.get("dict_file_off", {})) or {}),
            "dict_styles": list(prefs.get("dict_styles", old.get("dict_styles", [])) or []),   # 사전 스타일
            # 261207-1(단어장 SOT §13, 점검 261205-99 F2): 단어장 폴더 위치(`study/glossary_folder.py`) — 화면 칸 없이
            #   settings.json 에 손으로 넣는 키. 허용목록에 없어 시작할 때 사라졌다. 빈 값 = 기본 폴더
            "glossary_dir": str(prefs.get("glossary_dir", old.get("glossary_dir", "")) or ""),
            # 261107-30(텍스트 창 SOT §5.4.1): [저장] 때 OCR 글자층 — 파일별 '다시 묻지 않음' 답
            "ocr_layer_save": dict(prefs.get("ocr_layer_save", old.get("ocr_layer_save", {})) or {}),
            # 261108-30(영상·음성 SOT §1.11): 읽기 ▶ 의 OCR 권하기 — 파일별 '다시 묻지 않음' 답
            "read_ocr_offer": dict(prefs.get("read_ocr_offer", old.get("read_ocr_offer", {})) or {}),
            # 261111-3(이미지 PDF SOT §2): 이미지 → PDF 창 목록 보기(이름·썸네일)
            "img2pdf": dict(prefs.get("img2pdf", old.get("img2pdf", {})) or {}),
            # 261108-28(영상·음성 SOT §1.10): 읽기 엔진·목소리·음질 — 허용목록에 없으면 조용히 사라진다
            "tts_voice": dict(prefs.get("tts_voice", old.get("tts_voice", {})) or {}),
            # 261111-1(영상·음성 SOT §1.1): mp3 저장 예상 시간에 쓰는 지난 저장 속도(글자/초)
            "mp3_speed": dict(prefs.get("mp3_speed", old.get("mp3_speed", {})) or {}),
            # 261211-41(영상·음성 SOT §1.17): 읽기 저장 창의 지난 값(읽을 글·나누기·엔진·목소리·빠르기 — 범위는 남기지 않는다)
            "mp3_save": dict(prefs.get("mp3_save", old.get("mp3_save", {})) or {}),
            # 261112-22(스크린샷 SOT §4.1): 컷 [💾 새 파일로 저장] 이 마지막에 쓴 폴더 — 허용목록에 없으면 [확인] 뒤 사라졌다
            "shot_save_dir": str(prefs.get("shot_save_dir", old.get("shot_save_dir", "")) or ""),
            "transfer_dirs": list(prefs.get("transfer_dirs", old.get("transfer_dirs")) or []),   # 261211-231: 허용목록에 없어 설정 적용·다시 시작 때마다 사라졌다(책갈피창·저장 SOT '최근 폴더')
            # 261113-4(사진 보기 SOT §4.46 '창 배치·기억'): 변환·다듬기 창 — 바탕 지우기 마지막 값(bg_photo·bg_shot)·가리기 색 막대(mask_bar)
            "image_tune": dict(prefs.get("image_tune", old.get("image_tune", {})) or {}),
            # 261117-5(형식 변환 SOT §2.3.1): 변환 창 이미지 — 마지막 형식·화질·크기(fmt·quality·dpi)
            "convert_image": dict(prefs.get("convert_image", old.get("convert_image", {})) or {}),
            # 261202-6(형식 변환 SOT §2.5): 폴더 변환 — 하위 폴더·건너뛰기·저장 위치(sub·skip·dest·dest_dir)
            "convert_folder": dict(prefs.get("convert_folder", old.get("convert_folder", {})) or {}),
            # 261205-49(형식 변환 SOT §1.8): 변환 창 표 — 표/그림(mode)·번역 '표 안 글도 번역'(translate) 마지막 값
            "convert_table": dict(prefs.get("convert_table", old.get("convert_table", {})) or {}),
            # 261211-54(형식 변환 SOT §5): 변환 창 '문서' 에서 체크한 형식들(keys) — 261211-42 에 빠져 [확인]·다시 시작 뒤 사라졌다
            "convert_formats": dict(prefs.get("convert_formats", old.get("convert_formats", {})) or {}),
            # 261202-6(응답성 SOT §4.10): 폴더 일괄 작업이 중단 때 남긴 목록 — {작업 키: {root, files, at}}
            "folder_batch": dict(prefs.get("folder_batch", old.get("folder_batch", {})) or {}),
            # 261203-16(단어학습 SOT §14.26, 텍스트 창 SOT §5.5.1): 수식도 찾기 한 값·폴더 OCR 창 고른 값 — 빠져 있어 재시작·[확인] 뒤 사라졌다
            "ocr_math": bool(prefs.get("ocr_math", old.get("ocr_math", False))),
            "ocr_folder": dict(prefs.get("ocr_folder", old.get("ocr_folder", {})) or {}),
            # 261017-15(§8.2, 점검): 환경설정 창이 모르는 기능 설정 — 빠져 있어 재시작·[확인] 뒤 사라졌다.
            #   값 모양은 그 기능이 소유(가상 프린터 SOT §4.3·마스터 §4.7.15) — 여기서는 그대로 넘긴다
            "vprinter": prefs.get("vprinter", old.get("vprinter")),
            "view_scales": prefs.get("view_scales", old.get("view_scales")),   # 261021-5(입력 SOT §3.2): Ctrl++/−/0 배율
            "settings_window": prefs.get("settings_window", old.get("settings_window")),   # 261107-12: 환경설정 창 크기·마지막 항목
            "tag_apply_window": prefs.get("tag_apply_window", old.get("tag_apply_window")),   # 261111-17: 해시태그 수정 창 크기·최대화·정렬
            "two_list_windows": prefs.get("two_list_windows") or old.get("two_list_windows") or {},   # 261205-26(디자인 SOT §4.9.1): 두 목록 창 크기·최대화 — 이름별
            "crop_styles": prefs.get("crop_styles", old.get("crop_styles")),
            "crop_auto": prefs.get("crop_auto", old.get("crop_auto")),
            "crop_style_last": prefs.get("crop_style_last", old.get("crop_style_last")),
            "presentation_timer": prefs.get("presentation_timer", old.get("presentation_timer")),   # 발표 시간 설정(발표 SOT)
            "text_styles": prefs.get("text_styles", old.get("text_styles")),                       # 글쓰기 입력 스타일
            # 261202-1(텍스트 창 SOT §11): 번역창 — 허용목록에 빠지면 조용히 사라진다
            "text_translate": bool(prefs.get("text_translate", old.get("text_translate", True))),
            "text_translate_dir": str(prefs.get("text_translate_dir", old.get("text_translate_dir", "auto")) or "auto"),
            "text_translate_mode": str(prefs.get("text_translate_mode", old.get("text_translate_mode", "side")) or "side"),   # 261203-3
            # 260829 P2: 태그 자동 부여 — 허용목록 미등재 시 조용히 유실(§14.2 함정)
            "auto_tag_enabled": bool(prefs.get("auto_tag_enabled",
                                               old.get("auto_tag_enabled", True))),
            "auto_tag_optin_migrated": bool(prefs.get("auto_tag_optin_migrated",
                                            old.get("auto_tag_optin_migrated", False))),
            "auto_tag_on_migrated": bool(prefs.get("auto_tag_on_migrated",
                                         old.get("auto_tag_on_migrated", False))),   # 261113-10 덧붙임(태그 SOT §3.5)
            "autotag_summary_shown": bool(prefs.get("autotag_summary_shown",
                                                    old.get("autotag_summary_shown", False))),
            # 261105-6(태그 SOT §5.7): 사진 자동 태그 — 기본 켬, 허용목록에 빠지면 조용히 사라진다(§14.2)
            "photo_auto_tag": bool(prefs.get("photo_auto_tag", old.get("photo_auto_tag", True))),
            "photo_kind_ocr": bool(prefs.get("photo_kind_ocr", old.get("photo_kind_ocr", True))),
            "photo_people": bool(prefs.get("photo_people", old.get("photo_people", True))),   # 261122-15
            # 260901-3: 책갈피 목록 보기(트리/단일) — 마지막 상태 기억. 기본 True(트리).
            #   ※ 허용목록 미등재 시 조용히 유실(§14.2 함정) — SettingsDialog 미관리 키라
            #     반드시 old 폴백으로 보존한다.
            "bookmark_tree_view": bool(prefs.get("bookmark_tree_view",
                                                 old.get("bookmark_tree_view", True))),
            "restore_last_page": prefs.get("restore_last_page", True),
            # 261205-54(열람 이력 SOT §8): {on(기본 끔), drive, name} — 허용목록에 빠지면 조용히 사라진다
            "read_history": (lambda v: dict(v) if isinstance(v, dict) else {"on": False, "drive": True, "name": ""})(
                prefs.get("read_history", old.get("read_history"))),
            # 261211-57(노트 SOT §15.1): {on(기본 끔), sync, online_cite, export_dir, img_drop} — 모르는 안쪽 칸도 지우지 않는다(릴리스 SOT §2.4 ④)
            "notes": {**(old.get("notes") if isinstance(old.get("notes"), dict) else {}),
                      **(prefs.get("notes") if isinstance(prefs.get("notes"), dict) else {})},
            "restore_screenshots": False,   # 폐지 키(읽지 않음) — 옛 파일의 true 도 False 로(261205-89, 점검 261205-86 U1)
            "screenshot_max": max(1, min(_SHOT_LIMIT(), int(prefs.get("screenshot_max", 30)))),   # 261211-55: 전에 1000 넘게 저장된 값도 상한으로
            "pdf_save_show_query": _pdf("pdf_save_show_query"),
            "pdf_save_show_filename": _pdf("pdf_save_show_filename"),
            "pdf_save_show_pageno": _pdf("pdf_save_show_pageno"),
            # v1.6.16: 책갈피 자동 생성 옵션 (다이얼로그 기본값 — SettingsDialog 미관리)
            "bookmarker_mode": str(prefs.get("bookmarker_mode",
                                             old.get("bookmarker_mode", "auto"))),
            "bookmarker_save_pdf": bool(prefs.get("bookmarker_save_pdf",
                                                  old.get("bookmarker_save_pdf", True))),
            "bookmarker_overwrite": bool(prefs.get("bookmarker_overwrite",
                                                   old.get("bookmarker_overwrite", False))),
            "bookmarker_ocr_font_auto": bool(prefs.get("bookmarker_ocr_font_auto",
                                                       old.get("bookmarker_ocr_font_auto", True))),
            "bookmarker_save_txt": bool(prefs.get("bookmarker_save_txt",
                                                  old.get("bookmarker_save_txt", False))),
            "bookmarker_open_after": bool(prefs.get("bookmarker_open_after",
                                                    old.get("bookmarker_open_after", True))),
            "bookmarker_review": bool(prefs.get("bookmarker_review",          # 260904-1(허용목록)
                                                old.get("bookmarker_review", True))),
            # v1.6.23: 패널 토글 툴바 가시성만 prefs 로 관리
            "show_panel_toolbar": bool(prefs.get(
                "show_panel_toolbar", old.get("show_panel_toolbar", True))),
            # 261211-95(사진 보기 SOT §4.1·디자인 SOT §4.5): 지금 모드 표시 모양 — 허용목록에 빠지면 조용히 사라진다
            "mode_mark": _mode_mark_norm(prefs.get("mode_mark", old.get("mode_mark"))),
            # 261024-1(디자인 SOT §2.9.4): '모음' 탭 내용 — 명령 id·'|'. 설정 창이 모르면 옛 값 보존(마스터 §8.2 허용목록)
            "ribbon_collection": [str(x) for x in (prefs.get("ribbon_collection", old.get("ribbon_collection")) or [])],
            # 261204-46(디자인 SOT §2.9.4): 모음 '그림만 보기' — 없으면 켬(사용자 결정)
            "ribbon_collection_icon_only": bool(prefs.get("ribbon_collection_icon_only",
                                                          old.get("ribbon_collection_icon_only", True))),
            # 260609-2/28: 페이지 경계에서 다음/이전 파일로 이동 — 미설정이면 켜짐
            "cross_file_nav": (lambda v: True if v is None else bool(v))(
                prefs.get("cross_file_nav", old.get("cross_file_nav"))),
            # 260914-1(입력 SOT §2.9·§2.10): 허용목록에 빠지면 조용히 사라진다(§14.2)
            "page_flip_anim": bool(prefs.get("page_flip_anim",
                                             old.get("page_flip_anim", True))),
            #   값은 그대로 둔다 — 'continuous' 가 아니면 한 쪽씩으로 읽는 것은 뷰어가 한다
            "page_scroll_mode": str(prefs.get("page_scroll_mode",
                                              old.get("page_scroll_mode", "page"))),
            "lite_flip": str(prefs.get("lite_flip", old.get("lite_flip", "auto"))),   # 261021-1(응답성 SOT §4.7)
            # 261104-2(사진 보기 SOT 4.7·4.10·4.15): 사진 모드 묶음(보기 종류·마지막 모드·즐겨찾기·최근) — 최상위 새 키를 만들지 않는다
            "picture": (lambda v: dict(v) if isinstance(v, dict) else {})(prefs.get("picture", old.get("picture"))),
            # 260609-3: 하이퍼링크 URL 허용 도메인
            "hyperlink_url_allowlist": list(prefs.get(
                "hyperlink_url_allowlist",
                old.get("hyperlink_url_allowlist", []))),
            # 260609-11(C8): 페이지 내 하이퍼링크 버튼 상단 오프셋
            "hyperlink_top_offset_px": int(prefs.get(
                "hyperlink_top_offset_px",
                old.get("hyperlink_top_offset_px", 10))),
            # 260609-5: 발표 포인터
            "presentation_pointers": list(prefs.get(
                "presentation_pointers",
                old.get("presentation_pointers", []))),
            "presentation_pointer_active": int(prefs.get(
                "presentation_pointer_active",
                old.get("presentation_pointer_active", 0))),
            # 260609-6: 발표 겹침%(분할 여부는 260628 부터 자동 판정 — 설정 제거)
            "presentation_overlap_pct": int(prefs.get(
                "presentation_overlap_pct",
                old.get("presentation_overlap_pct", 10))),
            # 260905(§4.1): 좌우 2쪽·맞쪽 — SettingsDialog 가 모르는 키라 old 로 보존해야
            #   설정창을 한 번 여는 것만으로 조용히 사라지지 않는다(§14.2 함정).
            "presentation_dual": bool(prefs.get(
                "presentation_dual", old.get("presentation_dual", False))),
            "presentation_facing": bool(prefs.get(
                "presentation_facing", old.get("presentation_facing", False))),
            "presentation_other_screen": bool(prefs.get(            # 261021-3(발표 SOT §6.1)
                "presentation_other_screen", old.get("presentation_other_screen", False))),
            "presentation_back_zone_pct": prefs.get(              # 261025-3(발표 SOT §3.1) — None = 기본값, 숫자로 읽는 것은 발표를 열 때
                "presentation_back_zone_pct", old.get("presentation_back_zone_pct")),
            "presentation_vocab": bool(prefs.get(                   # 261107-37(발표 SOT §6.2)
                "presentation_vocab", old.get("presentation_vocab", False))),
            "presentation_side_panel": bool(prefs.get(              # 261205-9(발표 SOT §6.5)
                "presentation_side_panel", old.get("presentation_side_panel", False))),
            "presentation_side_kind": str(prefs.get(
                "presentation_side_kind", old.get("presentation_side_kind", _SIDE_KINDS[0])) or _SIDE_KINDS[0]),
            "presentation_side_font": prefs.get(
                "presentation_side_font", old.get("presentation_side_font", _SIDE_FONT_DEFAULT)),
            "presentation_side_pin": bool(prefs.get(
                "presentation_side_pin", old.get("presentation_side_pin", False))),
            # 261205-33(디자인 SOT §2.26·발표 SOT §6.7): 바탕색 — 설정창이 모르는 키라 old 로 보존
            "page_color": prefs.get("page_color", old.get("page_color")),
            "presentation_page_color": prefs.get("presentation_page_color", old.get("presentation_page_color")),
            # 260609-16(F3): 발표 펜
            "presentation_pens": list(prefs.get(
                "presentation_pens", old.get("presentation_pens", []))),
            "presentation_pen_active": int(prefs.get(
                "presentation_pen_active", old.get("presentation_pen_active", 0))),
            "presentation_pen_keys": list(prefs.get(
                "presentation_pen_keys", old.get("presentation_pen_keys", []))),
            "presentation_pen_straight": bool(prefs.get(
                "presentation_pen_straight", old.get("presentation_pen_straight", True))),
            "presentation_eraser_widths": list(prefs.get(
                "presentation_eraser_widths", old.get("presentation_eraser_widths", [12, 30]))),
            # 260611-2: 본문·발표 공유 선긋기 설정
            "draw_pens": list(prefs.get("draw_pens", old.get("draw_pens", []))),
            "draw_line_mode": int(prefs.get("draw_line_mode", old.get("draw_line_mode", 0))),
            "draw_eraser_widths": list(prefs.get(
                "draw_eraser_widths", old.get("draw_eraser_widths", [12, 30]))),
            "draw_highlight_alpha": int(prefs.get(
                "draw_highlight_alpha", old.get("draw_highlight_alpha", 35))),
            "annot_author": str(prefs.get("annot_author", old.get("annot_author", "")) or ""),   # 261204-13
            "capture_global": bool(prefs.get(
                "capture_global", old.get("capture_global", False))),
            # 260609-17(F4): 녹화
            "recording_dir": str(prefs.get("recording_dir", old.get("recording_dir", ""))),
            # 261211-175(발표 SOT §6.11): 설정창이 모르는 키라 old 로 보존
            "presentation_title_dir": str(prefs.get("presentation_title_dir", old.get("presentation_title_dir", "")) or ""),
            "presentation_title_pick": dict(prefs.get("presentation_title_pick", old.get("presentation_title_pick")) or {}),
            "recording_audio_mode": str(prefs.get(
                "recording_audio_mode", old.get("recording_audio_mode", "mic"))),
            "recording_mic": str(prefs.get("recording_mic", old.get("recording_mic", ""))),
            "recording_system": str(prefs.get("recording_system", old.get("recording_system", ""))),
            "recording_keys": list(prefs.get("recording_keys", old.get("recording_keys", []))),
            "ffmpeg_path": str(prefs.get("ffmpeg_path", old.get("ffmpeg_path", ""))),
            # 260611-25: 녹화 테스트 합격 결과(테스트에서 직접 기록 → 여기선 보존)
            "recording_test_ok": bool(prefs.get("recording_test_ok",
                                                old.get("recording_test_ok", False))),
            # 260611-36: 병합 배치 사용자 스타일(SettingsDialog 미관리 → 보존)
            "merge_presets": list(prefs.get("merge_presets",
                                            old.get("merge_presets", []))),
            # 261115-5(마스터 §11.10.4): 여백·크롭 스타일 — 없으면(None) 다음에 기본 항목을 심는다, 빈 목록은 빈 채로
            "nup_margin_presets": prefs.get("nup_margin_presets", old.get("nup_margin_presets")),
            "nup_crop_presets": prefs.get("nup_crop_presets", old.get("nup_crop_presets")),
            # 261115-6(§11.10.5): 기본 항목을 넣은 판 — 사라지면 지운 기본 스타일이 다시 생긴다
            "nup_seed_ver": prefs.get("nup_seed_ver", old.get("nup_seed_ver", 0)),
            # 260606-13: 화면 스타일(테마)
            "theme": str(prefs.get("theme", old.get("theme", "auto"))),
            # 261008(다국어 SOT §4): 화면 언어 — 허용목록이라 여기 없으면 조용히 사라진다.
            "language": str(prefs.get("language", old.get("language", "ko")) or "ko"),
            # 261008-29(다국어 SOT §3.4): 외부 언어팩(기본 꺼짐, 다시 시작하면 적용)
            "external_language_packs": bool(prefs.get("external_language_packs",
                                                      old.get("external_language_packs", False))),
            # 260615-9(P11): 인터넷 사전(단어장)
            "online_dict_enabled": bool(prefs.get("online_dict_enabled",
                                                  old.get("online_dict_enabled", True))),
            "stdict_key": str(prefs.get("stdict_key", old.get("stdict_key", ""))),
            "onterm_key": str(prefs.get("onterm_key", old.get("onterm_key", ""))),
            "law_oc": str(prefs.get("law_oc", old.get("law_oc", ""))),
            "kcsc_key": str(prefs.get("kcsc_key", old.get("kcsc_key", ""))),  # 260618-37
            "kipo_signkey": str(prefs.get("kipo_signkey", old.get("kipo_signkey", ""))),  # 260618-43
            "patent_save_dir": str(prefs.get("patent_save_dir", old.get("patent_save_dir", ""))),  # 260618-47
            # 260621-P0: 번역(Claude)
            "translate_auth": str(prefs.get("translate_auth", old.get("translate_auth", "api"))),
            "anthropic_api_key": str(prefs.get("anthropic_api_key", old.get("anthropic_api_key", ""))),
            "translate_model": str(prefs.get("translate_model", old.get("translate_model", "claude-opus-4-8"))),
            "translate_consent": bool(prefs.get("translate_consent", old.get("translate_consent", False))),
            # 260618-11: 업데이트(GitHub Releases)
            "update_repo": str(prefs.get("update_repo", old.get("update_repo", ""))),
            "auto_check_update": bool(prefs.get("auto_check_update",
                                                old.get("auto_check_update", True))),
            "auto_download_update": bool(prefs.get("auto_download_update",
                                                  old.get("auto_download_update", True))),
            "update_channel": str(prefs.get("update_channel",
                                            old.get("update_channel", "stable"))),  # 260618-33, 260628-6/36
            # 260628-6(④): 사용자가 메뉴로 직접 고른 값인지 — 1.0 전환 마이그레이션이 이 값을 보고
            #   덮어쓸지 정하므로 **반드시 함께 저장**한다(페이로드는 허용목록 방식이라 누락 시 유실).
            "update_channel_explicit": bool(prefs.get(
                "update_channel_explicit", old.get("update_channel_explicit", False))),
            # 260606-19: 단축키 오버라이드 보존
            "shortcuts": prefs.get("shortcuts", old.get("shortcuts", {})),
        }
        new = self._prefs

        def _chg(*keys):
            return (not only_changed) or any(old.get(k) != new.get(k) for k in keys)
        s = self._prefs["screenshot_max"]
        self.shot_strip.set_max_items(s)
        # 즉시 반영
        try:
            if _chg("show_panel_toolbar"):
                self._ribbon.set_rows_visible(self._prefs["show_panel_toolbar"])
            _mb = getattr(self, "_photo_btn", None)
            if _chg("mode_mark") and hasattr(_mb, "set_mark"):
                _mb.set_mark(self._prefs.get("mode_mark"))                   # 261211-95: 지금 모드 표시
            if not only_changed:                  # 환경설정 길은 `_settings_apply` 가 모음이 바뀌었을 때 한 번
                self._apply_collection()
        except Exception:
            pass
        if _chg("theme"):
            self.apply_theme(self._prefs.get("theme", "auto"))
        # 260609-11(C8): 페이지 내 하이퍼링크 버튼 상단 오프셋 적용
        try:
            if _chg("hyperlink_top_offset_px"):
                off = int(self._prefs.get("hyperlink_top_offset_px", 10))
                for mv in self._mv:
                    mv.set_hyperlink_offset(off)
        except Exception:
            pass
        if _chg("lite_flip", "page_flip_anim", "page_scroll_mode"):
            self._apply_page_flow_prefs()         # 260914-1(입력 SOT §2.9·§2.10)
        try:
            self._photo_autotag_gate()            # 261122-19(태그 SOT §5.7 '끄면'): 끈 사진 자동 태그(종류·인물) 워커는 곧바로 멈춘다
        except Exception:
            pass
        if _chg("read_history"):
            self._rh_prefs_changed()              # 261205-54(열람 이력 SOT §1): 켜면 시작, 끄면 마무리
        if _chg("notes") and hasattr(self, "_notes_prefs_changed"):
            self._notes_prefs_changed()           # 261211-57(노트 SOT §5.1): 켜면 노트 탭, 끄면 숨김
        # 260621-P3: API 키 미입력 기능 게이팅 — 키·번역 인증·명함 폴더가 바뀌었을 때만(즐겨찾기 메뉴를 다시 만든다)
        def _bz(d):
            pic = d.get("picture") if isinstance(d.get("picture"), dict) else {}
            from viewer.settings_store import bizcard_enabled
            return (str(pic.get("bizcard_folder") or "").strip(), bizcard_enabled(pic))   # 261211-94: 사용 체크도
        try:
            if _chg("law_oc", "kcsc_key", "kipo_signkey", "translate_auth", "anthropic_api_key") or _bz(old) != _bz(new):
                self._gate_api_dependent_ui(self._prefs)
        except Exception:
            pass

    def _apply_page_flow_prefs(self):
        """260914-1(입력 SOT §2.9·§2.10): 쪽 넘김 애니메이션·이동 방식을 두 뷰어에 넣는다."""
        from viewer import perf_mode as _pm         # 261021-1(응답성 SOT §4.7): 가벼운 넘김
        _pm.set_pref(self._prefs.get("lite_flip", "auto"))
        try:
            self._lite_refresh()
        except Exception:
            pass
        for mv in getattr(self, "_mv", []) or []:
            try:
                mv.set_page_flip_anim(bool(self._prefs.get("page_flip_anim", True)))
                mv.set_page_scroll_mode(str(self._prefs.get("page_scroll_mode", "page")))
            except Exception:
                pass

    def _gate_api_dependent_ui(self, prefs: dict):
        """260621-P3: 외부 API 키가 없으면 관련 툴바 버튼과 메뉴 항목(보기 메뉴·도구 '번역')을 숨긴다(261014-28).
        키가 입력되면 다시 보이게/활성화. (법령·고시/건설기준/특허/번역)
        261008(다국어 SOT §7): **한국 전용 숨김도 여기서 함께** — 따로 두면 설정 확인 때 서로를 되돌린다.
        보임 = 한국어, 켜짐 = 보임 그리고 키 있음. 한국어가 아니면 메뉴 항목도 숨긴다(비활성으로 두지 않는다)."""
        p = prefs or {}
        vis = korea_only_visible()
        has_law = bool(str(p.get("law_oc", "")).strip())
        has_kcsc = bool(str(p.get("kcsc_key", "")).strip())
        has_kipo = bool(str(p.get("kipo_signkey", "")).strip())
        has_tr = (str(p.get("translate_auth", "api")).strip() == "login"
                  or bool(str(p.get("anthropic_api_key", "")).strip()))
        va = getattr(self, "_view_acts", {}) or {}
        # 261024-1(디자인 SOT §2.9): 세부 줄·모음 단추는 이 메뉴 액션 자체 — 액션만 끄면 함께 숨는다(종전 `_btn_*` 갈래 없음)

        def _act_en(a, on):
            if a is not None:
                a.setVisible(vis)       # 한국어가 아니면 숨김(§7)
                a.setEnabled(vis and on)    # 키와 무관한 항목(단어장) — 언어로만

        def _act_vis(a, on):
            # 261014-28(사용자 지시, 마스터 §11.12): 메뉴 항목(도구·보기)은 키가 없으면 숨긴다(비활성으로 두지 않는다)
            if a is not None:
                a.setVisible(vis and on)
                a.setEnabled(vis and on)

        # 법령·고시
        _act_vis(va.get("law"), has_law)
        _act_vis(getattr(self, "_act_law", None), has_law)
        # 건설기준(KCSC)
        _act_vis(va.get("kcsc"), has_kcsc)
        _act_vis(getattr(self, "_act_kcsc", None), has_kcsc)
        # 특허(KIPO)
        _act_vis(va.get("kipo"), has_kipo)
        _act_vis(getattr(self, "_act_kipo", None), has_kipo)
        # 번역(Claude) — 도구 '번역'(261107-24 — 종전 'PDF번역', 모음 '번역' 단추와 같은 액션, 영→한이라 한국 전용, 사용자 결정 261008-25)
        _act_vis(getattr(self, "_act_tr_files", None), has_tr)
        # 영어단어 학습(단어장) — 보기 '단어장'·도구 '단어장 생성' 등·우측 탭(키와 무관)
        _act_en(va.get("study"), True)
        for a in getattr(self, "_ko_only_acts", []):
            _act_en(a, True)
        # 명함찾기 SOT §5.24.6·명함 SOT §5.27(사용자 지시): 환경설정 명함 폴더가 비어 있으면 본 화면 명함 아이콘 숨김(설정을 바꾸면 곧바로).
        #   폴더가 없을 때 들어가는 길은 환경설정·사진 모드 폴더 줄 우클릭 '명함 OCR 관리'
        _pic = p.get("picture") if isinstance(p.get("picture"), dict) else {}
        _bzb = getattr(self, "_bizcard_btn", None)
        if _bzb is not None:
            from viewer.settings_store import bizcard_enabled   # 261211-94(명함 SOT §5.27): 사용 체크도 켜져야
            _bzb.setVisible(bizcard_enabled(_pic) and bool(str(_pic.get("bizcard_folder") or "").strip()))
        tabs = getattr(self, "search_tabs", None)
        sp = getattr(self, "study_panel", None)
        if tabs is not None and sp is not None:
            i = tabs.indexOf(sp)
            if i >= 0:
                if not vis and tabs.currentIndex() == i:
                    tabs.setCurrentWidget(self.text_panel)
                tabs.setTabVisible(i, vis)
        # 261025-1(디자인 SOT §2.9.5): 즐겨찾기 `기타` 의 구역도 같은 판정 — 키가 바뀌면 다시 넣는다
        self._fav_other_gate = {"law": vis and has_law, "kipo": vis and has_kipo, "kcsc": vis and has_kcsc}
        self._refresh_favorites_menu()
        # 261104-2(사진 보기 SOT 4.13): 사진 모드가 허용하지 않는 명령도 **이 함수에서** — 따로 두면 설정 적용 때 서로 되돌린다
        if hasattr(self, "_photo_gate_actions"):
            self._photo_gate_actions()
        self._trail_refresh()                    # 261211-207: 사진 모드에서 되살린 뒤로·앞으로를 갈 곳 있을 때만으로

    def action_command_find(self):
        """261211-213(입력 SOT §3.2.9): 명령 찾기 — 이름 일부로 탭·메뉴 명령을 찾아 실행."""
        from viewer.widgets.command_finder import CommandFinder
        CommandFinder.open_for(self)

    def apply_theme(self, mode: str):
        """260606-13: 화면 스타일 적용 — light/dark/auto(시스템). 앱 전체(Fusion+팔레트·set_dark)는 `theme.apply_app` 한 곳
        (261128-29 — PolyCardex 도 같은 길, 디자인 SOT §2.1·§4.1), 여기서는 그 뒤 본 창 위젯을 다시 칠한다."""
        from viewer import theme as _theme
        from PyQt6.QtWidgets import QApplication
        if QApplication.instance() is None:
            return
        _theme.follow_system(self, self._theme_follow_system)   # 261207-21(디자인 SOT §2.1): '자동' 이면 Windows 모드 바뀜을 곧바로
        self._apply_theme_widgets(_theme.apply_app(mode))

    def _theme_follow_system(self):
        """261207-21: Windows 앱 모드가 바뀜 — 설정이 '자동' 일 때만 `theme` 이 부른다."""
        self.apply_theme("auto")

    def _apply_theme_widgets(self, dark: bool):
        """260606-14: 팔레트로 안 잡히는 곳(메인뷰 배경·드로어·썸네일 카드)에 테마 반영."""
        try:                                       # 261205-33·-44(디자인 SOT §2.26): 바탕색이 '자동' 이면 테마를 따라간다
            from viewer import page_color_ui as _pcui
            _pcui.apply_screen(self, dark)
        except Exception:
            pass
        # 261011-6(디자인 SOT §2.5): 본문 도구 줄의 테마 단색 아이콘(크롭·전자서명)도 — 창보다 테마가 나중에 적용된다
        for _mv in getattr(self, "_mv", []) or []:
            try:
                _mv.refresh_theme_icons(dark)
            except Exception:
                pass
        try:
            self._photo_refresh_button(dark)       # 261104-2(사진 보기 SOT 4.1): 모드 토글 그림
            self._bizcard_refresh_icon(dark)       # 261117-56(명함 SOT §5.27): 명함 아이콘
        except Exception:
            pass
        # 261025-10(디자인 SOT §4.5): 본문 도구 줄·단어장의 색 아이콘(캡쳐 카메라·읽기 ▶/■)도 테마 색으로
        try:
            for _b in getattr(self, "_cap_btns", []):
                self._set_capture_icon(_b, dark)
            self._update_read_buttons()
            self.study_panel.set_playing(self.study_panel.is_playing())
        except Exception:
            pass
        # 260902-5: 책갈피 트리 파일 아이콘(테마 단색) 재적용
        for _bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
            try:
                if _bt is not None:
                    _bt.refresh_icons()
            except Exception:
                pass
        # 260606-15: 스타일시트가 설정된 위젯은 팔레트 변경만으론 갱신 안 됨 → 재폴리시
        # 260606-27: 팔레트 의존(스타일시트 없는) 버튼/메뉴는 repaint 가 안 와서
        #            전환 직후 옛 색으로 남았다가 클릭해야 갱신되던 문제 → 전 위젯 update()
        try:
            from PyQt6.QtWidgets import QApplication
            app = QApplication.instance()
            # 260611-10: 팔레트만 바꾸면 '뷰어 위 버튼' 등 일부 위젯이 클릭 전까지 옛 배경으로
            #   남던 문제 → 스타일시트 유무와 무관하게 **모든 위젯을 재폴리시**(팔레트 재적용)
            #   후 repaint. 테마 전환은 드물어 비용 허용.
            for w in app.allWidgets():
                try:
                    st = w.style()
                    st.unpolish(w)
                    st.polish(w)
                    w.update()
                except Exception:
                    pass
        except Exception:
            pass
        try:
            for mv in getattr(self, "_mv", []):
                mv.apply_theme(dark)
        except Exception:
            pass
        try:
            self._style_drawer(dark)          # 261107-15(디자인 SOT §2.4.1): 드로어·열고 닫기 띠 — §2.5 토큰
        except Exception:
            pass
        try:
            self.bookmark_tree._style_tag_button()   # 261114-1(디자인 SOT §2.11): '#' 거르기 단추 켜짐 색
        except Exception:
            pass
        try:
            self.shot_strip.refresh_cards()
        except Exception:
            pass
        try:
            self._style_panel_toolbar(dark)   # 260606-26: 패널 버튼 테마색
        except Exception:
            pass
        try:
            self.page_thumbs._rerender_all()  # 260609-21(J4): 번호 띠 테마색 갱신
        except Exception:
            pass

    def _on_text_styles_edited(self) -> None:
        """261204-31(텍스트 창 SOT §3.4): '스타일 수정' 창 [확인] — 바뀐 스타일을 바로 설정에 남긴다."""
        try:
            self._text_prefs_snapshot()
            self._save_settings_now()
        except Exception:
            pass

    def _text_prefs_snapshot(self) -> dict:
        """260908-2: 저장 직전에 텍스트 창의 스타일을 prefs 에 담는다(SOT §3.4)."""
        try:
            tp = getattr(self, "text_panel", None)
            if tp is not None:
                self._prefs["text_panel_styles"] = tp.styles()
                self._prefs["text_translate"] = tp.translate_enabled()          # 261202-1(SOT §11)
                self._prefs["text_translate_dir"] = tp.translate_direction()
                self._prefs["text_translate_mode"] = tp.translate_mode()       # 261203-3(SOT §11.5)
        except Exception:
            pass
        return self._prefs

    def _current_open_target(self) -> dict:
        """260906-3: 1번째 뷰어가 지금 보고 있는 대상 → {"kind": "file"|"folder", "path": ...}.

        책갈피창이 **파일 모드**면 그 파일 하나, 아니면 폴더. 아무것도 없으면 빈 dict."""
        try:
            bt = self.bookmark_tree
            if bool(getattr(bt, "_is_file_mode", lambda: False)()):
                cur = getattr(bt, "_single_file", None)
                if cur and Path(cur).exists():
                    return {"kind": "file", "path": str(cur)}
            if self._folder:
                return {"kind": "folder", "path": str(self._folder)}
        except Exception:
            pass
        return {}

    def _build_settings_payload(self) -> dict:
        """settings.json 저장 페이로드 (closeEvent / _save_settings_now 공용)."""
        try:                                           # 명함 창이 바꾼 명함 폴더·번호 국가를 옛 기억으로 덮지 않게(명함찾기 SOT §5.24.9)
            self._shared_pic_base = settings_store.merge_shared_picture(
                self._prefs, getattr(self, "_shared_pic_base", None), self.SETTINGS_FILE)
        except Exception:
            pass
        from viewer.widgets.icons import SPLIT_LAST as _split_last
        return {
            "schema_version": settings_store.CURRENT_SCHEMA,
            "render_dpi": self.main_view._base_dpi,
            "fit_mode": self.main_view._fit_mode,
            # 261105-1(사진 보기 SOT §6.1): 사진 모드로 닫으면 PDF 모드의 마지막 자리를 쓴다 — 사진 것은 picture 묶음에
            "last_folder": self._photo_saved_last("last_folder", str(self._folder) if self._folder else ""),
            # 260906-3: 1번째 뷰어가 보던 것을 **형태까지** 기억한다 — 파일 모드로 보던 것을
            #   다음 실행에서 상위 폴더로 열어 버리면 열라고 하지 않은 폴더를 훑게 된다.
            "last_open": self._photo_saved_last("last_open", self._current_open_target()),
            # 261104-2(사진 보기 SOT 4.7): 사진 모드면 지금 목록은 사진 것 — PDF 목록은 따로 들고 있다(사진 것은 picture 묶음에)
            "recent_folders": self._photo_saved_list("_recent_folders"),
            "recent_files": self._photo_saved_list("_recent_files"),
            "recent_searches": self._recent_searches,   # 261025-5: 개인 항목(PERSONAL_TOP_KEYS)
            # 260906-3(사용자 결정): 스크린샷 목록은 **저장하지 않는다** — 시작은 항상 빈 목록이고,
            #   남겨 두면 지워진 캡처 경로만 설정 파일에 쌓인다. 종료 시 PDF 저장을 묻는다.
            "screenshots": [],
            "screenshots_meta": [],
            "panels_visible": {
                "search_results": self.act_toggle_search.isChecked(),
                "screenshots": self.act_toggle_shot.isChecked(),
            },
            "last_main": self._photo_saved_last("last_main", self._current_main.to_dict() if self._current_main else None),
            # 260606-17: 캡쳐 모드/복사크기/사용자 크기
            "capture_mode": getattr(self, "_cap_mode", "full"),
            "split_last": dict(_split_last),                     # 261205-3(디자인 SOT §2.25 C1)
            "capture_copy": getattr(self, "_cap_copy", "visible"),
            "capture_sizes": getattr(self, "_cap_sizes", []),
            # 261014-18: 검색 토글(검색창 SOT §4.1)·영역 캡처 지난 영역(스크린샷 SOT §3.1)
            "search_case": self.search_bar.btn_case.isChecked(),
            "search_regex": self.search_bar.btn_regex.isChecked(),
            "capture_last_region": getattr(self, "_cap_last_region", None),
            # 260908-2: 텍스트 창의 최신 스타일 값을 담아 둔다(다음 실행에 그대로)
            "preferences": self._text_prefs_snapshot(),
            "favorites": self._photo_saved_list("_favorites"),
            "law_favorites": self._law_favorites,
            "kcsc_favorites": self._kcsc_favorites,   # 260618-39
            "kipo_favorites": self._kipo_favorites,   # 260618-43
            # 260603-4: 단어장·읽기 모든 선택/설정 저장
            "study_settings": self.study_panel.get_settings(),
            "read_aloud": {
                "mode": self.read_aloud.mode,
                "rate": self.read_aloud.rate,
                "voice": self.read_aloud.voice_name or "",
                "source": self.read_aloud.source,
            },
        }

    def _ocr_layer_for_save(self, path):
        """261107-30(텍스트 창 SOT §5.4.1): 책갈피창 [저장] 이 부른다 — 세기·쓰기는 배경(`_file_op_bg`), 창·기억은 `ocr_layer_save`."""
        from viewer import ocr_layer_save as ols
        return ols.ask_for_save(self, path, prefs=self._prefs, save_prefs=self._save_settings_now,
                                run_bg=lambda fn, label: self._file_op_bg(fn, label, tr("저장")),
                                fix_store=self._text_store(),
                                notify=lambda m: self.status.showMessage(m, 10000))   # 261107-40: 확인 기록 알림

    def _save_settings_now(self):
        settings_store.save(self._build_settings_payload(), self.SETTINGS_FILE)

    # ===== 즐겨찾기 (v1.6.1 F1~F7) =====================================
    def _save_current_as_default(self):
        """260611-91: 현재 설정·스타일을 배포용 기본값(default_settings.json)으로 저장.
        즐겨찾기·최근폴더·세션·머신 경로 등 개인 항목은 제외된다."""
        from PyQt6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, tr("기본값으로 저장(배포용)"),
                                        tr("기본값 이름(배포 식별용):"), text=tr("내 기본값"))
        if not ok:
            return
        data = settings_store.extract_distributable_defaults(
            self._build_settings_payload(), (name or tr("기본값")).strip())
        p = settings_store.default_profile_path()
        try:
            p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            QMessageBox.warning(self, tr("저장 실패"), tr('기본값을 저장하지 못했습니다.\n{e}').format(e=e))
            return
        QMessageBox.information(
            self, tr("기본값 저장 완료"),
            tr("현재 설정·스타일을 기본값으로 저장했습니다.\n\n파일: {p}\n\n• 이 파일을 프로그램 폴더에 함께 배포하면, 새 설치 시 이 설정으로 시작합니다.\n• '설정 초기화'를 누르면 이 기본값으로 되돌아갑니다.\n• 즐겨찾기·최근 폴더·최근 파일·세션·녹화/ffmpeg 경로 등 개인·머신 항목은 제외되었습니다.").format(p=p))

    def _reset_to_defaults(self):
        """260611-91: 설정·스타일을 기본값(동봉 프로파일, 없으면 공장값)으로 초기화.
        개인·머신 항목(즐겨찾기·최근폴더·최근파일·세션·경로)은 유지. 적용 위해 재시작."""
        prof = settings_store.load_default_profile()
        src = (tr("동봉된 기본값('{get}')").format(get=prof.get('profile_name', '기본값'))
               if prof else tr("공장 기본값"))
        ret = QMessageBox.question(
            self, tr("설정 초기화"),
            tr('설정과 스타일을 {src}으로 되돌립니다.\n(즐겨찾기·최근 폴더·최근 파일·세션·녹화/ffmpeg 경로 등 개인 항목은 유지)\n\n적용을 위해 프로그램이 다시 시작됩니다. 계속할까요?').format(src=src),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ret != QMessageBox.StandardButton.Yes:
            return
        try:
            cur = settings_store.load(self.SETTINGS_FILE)
            merged = settings_store.merge_reset(cur, prof)
            settings_store.save(merged, self.SETTINGS_FILE)
        except Exception as e:
            QMessageBox.warning(self, tr("초기화 실패"), tr('설정 초기화에 실패했습니다.\n{e}').format(e=e))
            return
        self._skip_save_on_close = True       # 닫을 때 옛 메모리 상태로 덮어쓰지 않도록
        self._restart_app()

    def _restart_app(self):
        """260611-91: 앱 재시작(설정 초기화 적용)."""
        import sys
        from PyQt6.QtCore import QProcess
        try:                                    # 261108-15: 새 프로세스가 방금 저장한 settings.json 을 읽게 배경 쓰기를 먼저 비운다
            from viewer import bg_write
            bg_write.flush()
        except Exception:
            pass
        try:
            if getattr(sys, "frozen", False):
                QProcess.startDetached(sys.executable)
            else:
                QProcess.startDetached(sys.executable, sys.argv)
        except Exception:
            pass
        self.close()

    def _app_base_dir(self) -> Path:
        """실행 파일(또는 개발 시 패키지) 기준 디렉터리 — 이동식 디스크 상대경로 해석 기준."""
        import sys
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent
        return Path(__file__).resolve().parents[1]

    def _fav_rel(self, target) -> str:
        """target 이 실행 파일과 같은 드라이브면 실행 파일 기준 상대경로 반환(아니면 '')."""
        try:
            import os
            base = self._app_base_dir()
            t = Path(target).resolve()
            if t.drive.lower() == base.drive.lower():
                return os.path.relpath(str(t), str(base))
        except Exception:
            pass
        return ""

    def _fav_resolve(self, fav: dict):
        """즐겨찾기 대상 경로(폴더/파일)를 해석. 절대경로 우선, 없으면 실행파일 기준 상대경로로
        재해석(드라이브 문자 변경 대응). 존재하면 경로 문자열, 없으면 None.

        260618-6: kind 에 따라 대상을 구분 — file 즐겨찾기는 '파일'을, folder/search
        즐겨찾기는 '폴더'를 연다. (folder 즐겨찾기에 편의용 `file` 키가 함께 저장돼 있어도
        그것은 폴더를 연 뒤 이동할 파일일 뿐, 폴더 열기 대상이 아니다. 과거에는 file 을
        우선해 folder 즐겨찾기가 PDF 파일 경로로 open_folder 되어 책갈피창이 비던 버그.)"""
        if fav.get("kind", "folder") == "file":
            abs_p = fav.get("file") or fav.get("folder") or ""
        else:
            abs_p = fav.get("folder") or ""
        if abs_p and Path(abs_p).exists():
            return abs_p
        rel = fav.get("rel") or ""
        if rel:
            try:
                cand = (self._app_base_dir() / rel).resolve()
                if cand.exists():
                    return str(cand)
            except Exception:
                pass
        return None

    def _build_favorites_menu(self):
        """261025-1(디자인 SOT §2.9.5, 사용자 지시): `즐겨찾기` 탭의 뼈대 — 묶음(▾)·추가·관리 액션은 **한 번만** 만든다.
        목록이 바뀌면 `_refresh_favorites_menu` 가 드롭다운 안과 개별 단추만 다시 넣는다(세부 줄·모음의 단추가 같은 객체로 남는다).
        종전에는 메뉴를 통째로 비우고 '눌리지 않는 제목 줄' 로 묶었는데, 탭 세부 줄에서 그 제목이 꺼진 단추가 되어 목록이 펼쳐지지 않았다."""
        m = self.menu_favorites
        self.menu_fav_folders = QMenu(tr("등록 폴더"), self)
        self.menu_fav_files = QMenu(tr("등록 파일"), self)
        self.menu_fav_searches = QMenu(tr("등록 검색어"), self)
        self.menu_recent_searches = QMenu(tr("최근 검색어"), self)    # 261025-5(사용자 지시·결정)
        self.menu_fav_other = QMenu(tr("기타"), self)
        # 261031-12(디자인 SOT §2.9.5, 사용자 지시): (최근 셋) | (등록 셋 + 기타) | (폴더 단추) | (파일 단추) | 추가·관리
        #   보완(사용자 지시): 최근·등록 무리는 바깥 왼쪽에 글자 '최근'·'등록', 단추는 폴더·파일·검색어 그림만
        from viewer.widgets.ribbon import RibbonIconMark
        # 261205-6(디자인 SOT §2.9.4): 세 글자 표시는 모음에도 넣는 그룹 표시(mark.recent·reg·add) — 들고 있다가 `_marks` 에
        self._fav_marks = {"recent": RibbonIconMark(self, None, tr("최근에 연 폴더·파일·검색어"), tr("최근")),
                           "reg": RibbonIconMark(self, None, tr("등록한 폴더·파일·검색어"), tr("등록")),
                           "add": RibbonIconMark(self, None, tr("지금 연 폴더·파일·검색어를 등록"), tr("추가"))}
        m.addAction(self._fav_marks["recent"])
        m.addMenu(self.menu_recent)
        m.addMenu(self.menu_recent_files)
        m.addMenu(self.menu_recent_searches)
        m.addSeparator()
        m.addAction(self._fav_marks["reg"])
        m.addMenu(self.menu_fav_folders)
        m.addMenu(self.menu_fav_files)
        m.addMenu(self.menu_fav_searches)
        m.addMenu(self.menu_fav_other)
        self._fav_sep_folders = m.addSeparator()   # 폴더 단추 무리는 이 뒤 · 다음 구분선 앞
        self._fav_sep_files = m.addSeparator()     # 파일 단추 무리는 이 뒤 · 다음 구분선 앞
        self._fav_sep_adds = m.addSeparator()      # 추가는 이 뒤
        # 261031-12 보완(사용자 지시): 추가 무리도 바깥 왼쪽 글자 '추가' + 그림만 단추, '항목 관리' 는 따로 그룹
        m.addAction(self._fav_marks["add"])
        acts = {}
        for cid, text, slot in (
                ("fav.add_folder", tr("현재 폴더 추가"), self._add_current_folder_favorite),
                ("fav.add_file", tr("현재 파일 추가"), self._add_current_file_favorite),
                ("fav.add_search", tr("현재 검색어 추가"), self._add_current_search_favorite),
                ("fav.manage", tr("항목 관리"), lambda: self._open_favorites_manager())):
            if cid == "fav.manage":
                m.addSeparator()
            a = QAction(text, self)
            a.triggered.connect(lambda _c=False, s=slot: s())
            m.addAction(a)
            acts[cid] = a
        self._fav_add_acts = {k: acts[k] for k in ("fav.add_folder", "fav.add_file", "fav.add_search")}
        self._reg_cmd("fav.add_folder", acts["fav.add_folder"], tip=tr("현재 폴더를 즐겨찾기에 추가"))
        self._reg_cmd("fav.add_file", acts["fav.add_file"], tip=tr("현재 파일을 즐겨찾기에 추가"))
        self._reg_cmd("fav.add_search", acts["fav.add_search"], tip=tr("현재 검색어를 즐겨찾기에 추가"))
        self._reg_cmd("fav.manage", acts["fav.manage"], tip=tr("폴더·파일·검색어·법령·고시·특허·건설기준 즐겨찾기를 고칩니다"))
        for cid, menu in (("file.recent", self.menu_recent), ("fav.folders", self.menu_fav_folders),
                          ("file.recent_files", self.menu_recent_files), ("fav.files", self.menu_fav_files),
                          ("fav.recent_searches", self.menu_recent_searches), ("fav.searches", self.menu_fav_searches),
                          ("fav.other", self.menu_fav_other)):
            self._reg_cmd(cid, menu.menuAction())
        self._fav_btn_acts = []                    # 지금 끼워 둔 개별 단추

    MAX_RECENT_SEARCHES = 10

    def _touch_recent_search(self, query: str, case: bool, regex: bool) -> None:
        """261025-5(검색창 SOT §10, 사용자 지시·결정): 실행한 검색어를 맨 위로 — 같은 검색어(같은 토글)는 한 번만, 최대 10."""
        q = (query or "").strip()
        if not q:
            return
        item = {"query": q, "case": bool(case), "regex": bool(regex)}
        rest = [r for r in (getattr(self, "_recent_searches", None) or []) if r != item]
        self._recent_searches = ([item] + rest)[: self.MAX_RECENT_SEARCHES]
        self._refresh_recent_searches_menu()

    def _refresh_recent_searches_menu(self) -> None:
        from viewer.widgets.icons import themed_icon   # 261128-10(디자인 SOT §4.8)
        rp = getattr(self, "_recent_popup", None)
        if rp is not None:                           # 261117-31: 탭 줄 검색창 펼침 목록도 같은 목록·같은 순서로
            rp.set_items(getattr(self, "_recent_searches", None) or [])
        m = getattr(self, "menu_recent_searches", None)
        if m is None:
            return
        m.clear()
        items = getattr(self, "_recent_searches", None) or []
        if not items:
            a = QAction(tr("(최근 검색어 없음)"), m)
            a.setEnabled(False)
            m.addAction(a)
            return
        for r in items:
            marks = ("  Aa" if r.get("case") else "") + ("  .*" if r.get("regex") else "")
            a = QAction(themed_icon("search", dpr=2.0), r.get("query", "") + marks, m)   # 261128-10: 그린 돋보기(종전 🔍)
            a.triggered.connect(lambda _c=False, rr=r: self._open_recent_search(rr))
            m.addAction(a)

    def _open_recent_search(self, r: dict) -> None:
        """누르면 **지금 연 폴더(폴더 모드)나 파일(파일 모드)** 에서 다시 찾는다(사용자 결정) — 대소문자·정규식도 되살린다."""
        q = r.get("query", "")
        sg = getattr(self, "_search_ghost", None)
        if sg is not None:
            sg.mark_searched(q)                      # 261117-39: 최근 목록에서 골라 찾은 글도 같다
        self._vm_search()
        try:
            self.search_bar.edit.setText(q)
            self.search_bar.set_mode(bool(r.get("case")), bool(r.get("regex")))
        except Exception:
            pass
        self.action_search(q)

    def _fav_other_on(self, kind: str) -> bool:
        """`기타`·항목 관리의 법령·고시/특허/건설기준 — 보기 탭 단추와 같은 판정(한국 전용 + API 키, 마스터 §11.12).
        게이팅(`_gate_api_dependent_ui`)이 정한 값을 쓰고, 그 전이면 지금 설정으로 잰다."""
        gate = getattr(self, "_fav_other_gate", None)
        if gate is not None:
            return bool(gate.get(kind))
        if not korea_only_visible():
            return False
        p = getattr(self, "_prefs", {}) or {}
        key = {"law": "law_oc", "kipo": "kipo_signkey", "kcsc": "kcsc_key"}[kind]
        return bool(str(p.get(key, "")).strip())

    def _fav_other_list(self, kind: str) -> list:
        return {"law": self._law_favorites, "kipo": self._kipo_favorites, "kcsc": self._kcsc_favorites}[kind]

    def _refresh_favorites_menu(self):
        """261025-1(디자인 SOT §2.9.5): 드롭다운 안과 개별 단추(폴더·파일 앞 `BUTTONS_MAX` 개)를 다시 넣는다.
        목록을 만들 때 대상이 있는지 **보지 않는다**(사용자 결정, 응답성 SOT §5) — 누를 때 `_open_favorite` 가 본다."""
        from PyQt6.QtGui import QAction
        from viewer.widgets.favorites_dialog import (BUTTONS_MAX, OTHER_KINDS, fav_kind, fav_icon,
                                                     kind_title, other_label, short_label)
        if getattr(self, "menu_fav_folders", None) is None:
            return
        groups = {k: [f for f in self._favorites if fav_kind(f) == k] for k in ("folder", "file", "search")}

        def _fill(menu, kind, items, label, opener):
            menu.clear()
            for f in items:
                act = QAction(fav_icon(kind), label(f), menu)     # 261128-10(디자인 SOT §4.8): 종류 그림(종전 글자 앞 이모지)
                act.triggered.connect(lambda _c=False, ff=f: opener(ff))
                menu.addAction(act)
            if not items:
                ph = QAction(tr("(등록된 항목 없음)"), menu)
                ph.setEnabled(False)
                menu.addAction(ph)
            menu.addSeparator()
            mg = QAction(tr("항목 관리"), menu)
            mg.triggered.connect(lambda _c=False, k=kind: self._open_favorites_manager(k))
            menu.addAction(mg)

        for menu, kind in ((self.menu_fav_folders, "folder"), (self.menu_fav_files, "file"),
                           (self.menu_fav_searches, "search")):
            _fill(menu, kind, groups[kind], lambda f: f.get("name", "?"), self._open_favorite)

        # 기타 — 법령·고시 / 특허 / 건설기준, 꺼진 구역은 뺀다. 보일 구역이 없으면 단추도 숨긴다.
        mo = self.menu_fav_other
        mo.clear()
        on = [k for k in OTHER_KINDS if self._fav_other_on(k)]
        openers = {"law": self._open_law_favorite, "kipo": self._open_kipo_favorite, "kcsc": self._open_kcsc_favorite}
        any_item = False
        for k in on:
            items = self._fav_other_list(k)
            if not items:
                continue
            mo.addSection(kind_title(k))
            for f in items:
                act = QAction(fav_icon(k), other_label(k, f), mo)
                act.triggered.connect(lambda _c=False, ff=f, o=openers[k]: o(ff))
                mo.addAction(act)
            any_item = True
        if on and not any_item:
            ph = QAction(tr("(등록된 항목 없음)"), mo)
            ph.setEnabled(False)
            mo.addAction(ph)
        if on:
            mo.addSeparator()
            mg = QAction(tr("항목 관리"), mo)
            mg.triggered.connect(lambda _c=False, k=on[0]: self._open_favorites_manager(k))
            mo.addAction(mg)
        mo.menuAction().setVisible(bool(on))

        self._refresh_recent_searches_menu()
        # 개별 단추 — 폴더 무리·파일 무리(261031-12: 각자 그룹, 첫 단추 왼쪽에만 종류 아이콘)
        m = self.menu_favorites
        for a in self._fav_btn_acts:
            m.removeAction(a)
            a.deleteLater()
        self._fav_btn_acts = []
        from viewer.widgets.ribbon import RibbonIconMark
        from viewer.widgets.icons import color_icon, FAV_ICON_PX
        for kind, before in (("folder", self._fav_sep_files), ("file", self._fav_sep_adds)):
            items = groups[kind][:BUTTONS_MAX]
            if items:
                # 261031-12 보완(사용자 지시): 종류 그림은 첫 단추 **안**이 아니라 무리 **바깥 왼쪽**에 — 눌리지 않는 표시
                name = "fav_folder" if kind == "folder" else "fav_file"
                mk = RibbonIconMark(self, lambda nm=name: color_icon(nm, size=FAV_ICON_PX),
                                    tr("등록 폴더") if kind == "folder" else tr("등록 파일"))
                m.insertAction(before, mk)
                self._fav_btn_acts.append(mk)
            for f in items:
                a = QAction(short_label(f), self)
                where = (f.get("file") if kind == "file" else None) or f.get("folder") or ""
                a.setToolTip(f.get("name", "?") + "\n" + str(where))
                a.triggered.connect(lambda _c=False, ff=f: self._open_favorite(ff))
                a.ribbon_context = (lambda ff=f, k=kind: self._fav_button_menu(ff, k))   # 261128-3: 오른쪽 누름
                m.insertAction(before, a)
                self._fav_btn_acts.append(a)
        self._set_fav_icons()

    def _fav_button_menu(self, fav: dict, kind: str):
        """261128-3(디자인 SOT §2.9.5, 사용자 지시·결정): 즐겨찾기 탭 폴더·파일 단추 오른쪽 누름 —
        `단추 이름`·`이름 변경`·`삭제`·`항목 관리`. 묻는 창·글은 `항목 관리` 창과 같다(새 문구 없음).
        누른 단추는 목록을 다시 넣을 때 지워지므로 고친 뒤 다시 넣기·저장은 메뉴가 닫힌 뒤(`_fav_edit_done`)."""
        m = QMenu(self)
        m.addAction(tr("단추 이름")).triggered.connect(lambda: self._fav_edit(fav, "short"))
        m.addAction(tr("이름 변경")).triggered.connect(lambda: self._fav_edit(fav, "name"))
        m.addAction(tr("삭제")).triggered.connect(lambda: self._fav_edit(fav, "delete"))
        m.addSeparator()
        m.addAction(tr("항목 관리")).triggered.connect(lambda: QTimer.singleShot(0, lambda: self._open_favorites_manager(kind)))
        return m

    def _fav_edit(self, fav: dict, what: str) -> None:
        from PyQt6.QtWidgets import QInputDialog
        from viewer.widgets.favorites_dialog import short_label
        if not any(f is fav for f in self._favorites):              # 그 사이 목록이 바뀌었다
            return
        if what == "short":
            new, ok = QInputDialog.getText(self, tr("단추 이름"), tr("즐겨찾기 탭 단추에 보일 이름 (비우면 자동):"),
                                           text=str(fav.get("short") or ""))
            if not ok:
                return
            if new.strip():
                fav["short"] = new.strip()
            else:
                fav.pop("short", None)
        elif what == "name":
            new, ok = QInputDialog.getText(self, tr("이름 변경"), tr("새 이름:"), text=fav.get("name", ""))
            if not (ok and new.strip()):
                return
            fav["name"] = new.strip()
        elif what == "delete":
            ret = QMessageBox.question(self, tr("삭제"), tr("'{text}' 을(를) 삭제할까요?").format(text=short_label(fav)),
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if ret != QMessageBox.StandardButton.Yes:
                return
            self._favorites = [f for f in self._favorites if f is not fav]
        QTimer.singleShot(0, self._fav_edit_done)

    def _fav_edit_done(self) -> None:
        self._refresh_favorites_menu()
        self._save_settings_now()

    def _set_fav_icons(self) -> None:
        """261031-12(디자인 SOT §2.9.5·§4.5, 사용자 결정 '시안 C'): 즐겨찾기 탭 종류 아이콘 — 테마가 바뀌면 다시 그린다.
        261031-13(§2.9.7): 파일 탭 그림(열기·저장 바깥 표시, 새 창·폴더·파일·인쇄·종료 그림만 단추)도 여기서."""
        from viewer.widgets.icons import color_icon, FAV_ICON_PX
        # 261031-18(디자인 SOT §4.5): mp3 음표도 ▶ 색 — 각 창 툴바·단어장 창. 검색결과 '전체 캡쳐' 카메라도(§4.6) — 크기는 그 단추의 아이콘 크기
        for b in [w for w in self.findChildren(QWidget) if w.property("colorIcon")]:
            b.setIcon(color_icon(b.property("colorIcon"), size=b.iconSize().height()))
        for a, name in getattr(self, "_file_icon_acts", ()):
            a.setIcon(color_icon(name, size=FAV_ICON_PX))      # 261204-43: 파일 탭 그림 + 글자·모음 그림만(만들 때 단다)
        from viewer.widgets.icons import themed_icon
        for a, name, colored in getattr(self, "_tools_icon_acts", ()):     # 261204-8(디자인 SOT §4.5): 도구 탭 그림 + 글자
            a.setIcon(color_icon(name, size=FAV_ICON_PX) if colored else themed_icon(name, size=FAV_ICON_PX, dpr=2.0))
        for a, name in (*getattr(self, "_tools_pdf_icon_acts", ()),      # 261204-36(디자인 SOT §4.5): 도구 탭 PDF 묶음
                        *getattr(self, "_tools_setup_icon_acts", ())):   # 261204-37: 변환·환경설정·설치·설정
            a.setIcon(themed_icon(name, size=FAV_ICON_PX, dpr=2.0))
        for cid, (name, colored) in getattr(self, "_tab_icon_cmds", {}).items():   # 261204-37 확대: 메뉴 탭 나머지
            a = self._cmds.get(cid)
            if a is not None:
                a.setIcon(color_icon(name, size=FAV_ICON_PX) if colored else themed_icon(name, size=FAV_ICON_PX, dpr=2.0))
        marks = getattr(self, "_file_marks", None)
        if marks:
            for key, mk in marks.items():
                mk._icon_fn = (lambda nm=key: color_icon(nm, size=FAV_ICON_PX))
                mk.refresh()
        if getattr(self, "menu_fav_folders", None) is None:
            return
        for menu, name in ((self.menu_recent, "fav_folder"), (self.menu_fav_folders, "fav_folder"),
                           (self.menu_recent_files, "fav_file"), (self.menu_fav_files, "fav_file"),
                           (self.menu_recent_searches, "fav_search"), (self.menu_fav_searches, "fav_search")):
            menu.menuAction().setIcon(color_icon(name, size=FAV_ICON_PX))
            menu.menuAction().setProperty("ribbonIconOnly", True)     # 그림만 — 이름은 툴팁(디자인 SOT §2.9.5)
        for cid, name in (("fav.add_folder", "fav_folder"), ("fav.add_file", "fav_file"), ("fav.add_search", "fav_search")):
            a = (getattr(self, "_fav_add_acts", None) or {}).get(cid)
            if a is not None:
                a.setIcon(color_icon(name, size=FAV_ICON_PX))
                a.setProperty("ribbonIconOnly", True)
        for a in getattr(self, "_fav_btn_acts", []):
            if hasattr(a, "refresh"):              # 무리 바깥 왼쪽 그림 표시(RibbonIconMark)
                a.refresh()

    # ── 261112-18(책갈피창·저장 SOT '폴더로 복사·이동 의 맨 위', 사진 보기 SOT §4.41): 즐겨찾기 폴더 + 최근 폴더 — 두 모드 한 함수 ──
    def _xfer_prefs(self) -> dict:
        """최근 복사·이동 폴더를 담는 설정 묶음 — 모드마다 따로(사용자 결정): 사진 모드 `picture`, PDF 모드 맨 위."""
        return self._photo_prefs() if getattr(self, "_photo_mode", False) else self._prefs

    def _xfer_recent_dirs(self) -> list:
        from viewer.photo_controller import PHOTO_XFER_RECENT
        lst = [str(d) for d in (self._xfer_prefs().get("transfer_dirs") or []) if d]
        return [d for d in lst if os.path.isdir(d)][:PHOTO_XFER_RECENT]

    def _xfer_remember(self, d) -> None:
        from viewer.photo_controller import PHOTO_XFER_RECENT
        pr = self._xfer_prefs()
        old = [str(x) for x in (pr.get("transfer_dirs") or []) if os.path.normcase(str(x)) != os.path.normcase(str(d))]
        pr["transfer_dirs"] = ([str(d)] + old)[:PHOTO_XFER_RECENT]

    def _xfer_open_offer(self, title: str, msg: str, paths, photo: bool = False) -> bool:
        """261201-33(책갈피창·저장 SOT §4.7.14 '복사·이동 뒤 새 창에서 열기', 사진 보기 SOT §4.41): 폴더로 복사·이동이 끝난 뒤
        완료 글 + '새 창에서 열까요?' 를 묻는다(사용자 결정 '늘 묻기'). 열면 새 창 한 길(§4.9.5 `new_window.launch`) —
        PDF 는 옮긴 파일 전부를 새 창의 파일 모드 목록으로, 사진은 사진 모드 새 창에 첫 사진. 열 것이 없으면 묻지 않고 False."""
        from viewer import new_window
        if photo:
            files = [str(p) for p in paths or [] if p and os.path.isfile(str(p)) and self._is_pix_path(p)]   # 261211-103: 동영상도(동영상 보기 SOT §4.2)
        else:
            files = [str(p) for p in paths or [] if p and str(p).lower().endswith(".pdf") and os.path.isfile(str(p))]
        if not files:
            return False
        if len(files) == 1:
            ask = tr("새 창에서 열까요?")
        elif photo:
            ask = tr("첫 사진을 새 창에서 열까요?")
        else:
            ask = tr("새 창에 {n}개 파일 목록으로 열까요?").format(n=len(files))
        box = QMessageBox(QMessageBox.Icon.Question, title, (msg + "\n\n" + ask) if msg else ask, parent=self)
        b_open = box.addButton(tr("새 창에서 열기"), QMessageBox.ButtonRole.AcceptRole)
        b_close = box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_open)
        box.setEscapeButton(b_close)
        run_modal(box)
        if box.clickedButton() is not b_open:
            return True
        args = new_window.build_args(file=files[0], photo=True) if photo else new_window.build_args(files=files)
        if not new_window.launch(args):
            QMessageBox.warning(self, tr("새 창"), tr("새 창을 열지 못했습니다."))
        return True

    def _xfer_fill_quick(self, sub, run) -> bool:
        """'폴더로 복사 ▸'·'폴더로 이동 ▸' 맨 위 — ⭐ 지금 모드의 즐겨찾기 폴더(등록 차례) → 최근 폴더. 더한 것이 있으면 True.
        즐겨찾기는 만들 때 있는지 보지 않는다(즐겨찾기 메뉴와 같은 규칙) — 누를 때 `_fav_resolve`. `run(폴더)` 는 메뉴가 닫힌 뒤에 부른다."""
        from viewer.widgets.icons import color_icon    # 261128-10(디자인 SOT §4.8)
        from viewer.widgets.favorites_dialog import fav_kind
        seen, n = set(), 0

        def later(fn):
            return lambda _=False: QTimer.singleShot(0, fn)
        for f in list(self._favorites or []):
            if fav_kind(f) != "folder":
                continue
            folder = str(f.get("folder") or "")
            # 261205-3(디자인 SOT §2.25 R2): 즐겨찾기 폴더 = 리본과 같은 `fav_folder` 색 그림(종전 별). 메뉴는 열 때마다 만들어 테마를 따른다
            a = sub.addAction(color_icon("fav_folder"), str(f.get("name") or Path(folder).name or folder))
            a.setToolTip(folder)
            a.triggered.connect(later(lambda ff=f: self._xfer_fav_run(ff, run)))
            seen.add(os.path.normcase(folder))
            n += 1
        for d in self._xfer_recent_dirs():
            if os.path.normcase(d) in seen:
                continue
            a = sub.addAction(Path(d).name or d)
            a.setToolTip(d)
            a.triggered.connect(later(lambda dd=d: run(dd)))
            n += 1
        return n > 0

    def _xfer_fav_run(self, fav, run) -> None:
        target = self._fav_resolve(fav)
        if target is None or not Path(str(target)).is_dir():
            QMessageBox.warning(self, tr("오류"), tr('대상을 찾을 수 없습니다:\n{get}').format(get=fav.get('folder')))
            return
        run(str(target))

    # 261116-6(사진 보기 SOT §4.7): 등록은 됐는데 개별 단추가 앞 BUTTONS_MAX 개뿐이라 ▾ 목록에만 들어가
    #   '등록이 안 된다'로 보였다(사용자가 같은 폴더를 세 번 더함). 같은 모드 목록에 이미 있으면 알리고 더하지 않으며,
    #   더하면 어디에 보이는지 상태 막대에 알린다. 목록은 모드마다 따로라 다른 모드의 즐겨찾기와는 겹치지 않는다.
    def _fav_existing(self, kind: str, path) -> "dict | None":
        from viewer.widgets.favorites_dialog import fav_kind
        key = os.path.normcase(os.path.normpath(str(path)))
        for f in self._favorites:
            if fav_kind(f) != kind:
                continue
            p = f.get("file") if kind == "file" else f.get("folder")
            if p and os.path.normcase(os.path.normpath(str(p))) == key:
                return f
        return None

    def _fav_where(self, fav: dict) -> str:
        """그 즐겨찾기가 보이는 곳 — 개별 단추(앞 BUTTONS_MAX 개)인지 ▾ 목록 몇 번째인지."""
        from viewer.widgets.favorites_dialog import BUTTONS_MAX, fav_kind
        kind = fav_kind(fav)
        same = [f for f in self._favorites if fav_kind(f) == kind]
        n = next((i for i, f in enumerate(same) if f is fav), len(same) - 1) + 1
        menu = tr("등록 폴더 ▾") if kind == "folder" else tr("등록 파일 ▾")
        if n <= BUTTONS_MAX:
            return tr("즐겨찾기 탭 단추와 {menu} 목록 {n}번째").format(menu=menu, n=n)
        return tr("{menu} 목록 {n}번째 (단추는 앞 {m}개만 — 항목 관리에서 순서를 바꿀 수 있습니다)").format(
            menu=menu, n=n, m=BUTTONS_MAX)

    def _fav_already(self, fav: dict) -> None:
        QMessageBox.information(self, tr("안내"), tr("이미 즐겨찾기에 있습니다: {name}\n{where}").format(
            name=fav.get("name", "?"), where=self._fav_where(fav)))

    def _fav_added(self, fav: dict) -> None:
        self.status.showMessage(tr("즐겨찾기에 추가했습니다: {name} — {where}").format(
            name=fav.get("name", "?"), where=self._fav_where(fav)), 8000)

    def _add_current_folder_favorite(self):
        if not self._folder:
            QMessageBox.information(self, tr("안내"), tr("먼저 폴더를 여세요."))
            return
        self._add_folder_favorite(self._folder)

    def _add_folder_favorite(self, folder):
        """폴더 하나를 즐겨찾기(등록 폴더)에 — 리본 '현재 폴더 추가'(연 폴더)와 책갈피창 폴더 줄 우클릭(그 폴더, 261204-29) 한 길."""
        folder = Path(folder)
        if not folder.is_dir():
            QMessageBox.information(self, tr("안내"), tr("먼저 폴더를 여세요."))
            return
        have = self._fav_existing("folder", folder)
        if have is not None:
            self._fav_already(have)
            return
        from viewer.widgets.favorites_dialog import AddFavoriteDialog, make_unique_name
        suggested = make_unique_name(folder.name, self._favorites)
        dlg = AddFavoriteDialog(suggested, "folder", self)
        if run_modal(dlg) == dlg.DialogCode.Accepted and dlg.name():
            fav = {
                "name": dlg.name(),
                "kind": "folder",
                "folder": str(folder),
                "rel": self._fav_rel(folder),
            }
            # 260615-4: ⑩ 현재 열린 파일도 기록 → 즐겨찾기로 열면 폴더(책갈피)+그 파일 첫 페이지
            #   261204-29: 연 폴더가 아닌 폴더 줄이면 그 폴더 안 파일일 때만(엉뚱한 파일이 붙지 않게)
            cur = self.main_view.current_file() if self.main_view else None
            if cur and str(cur).lower().endswith(".pdf"):
                _k = lambda p: os.path.normcase(os.path.abspath(str(p)))   # noqa: E731
                if (self._folder and _k(folder) == _k(self._folder)) or _k(cur).startswith(_k(folder) + os.sep):
                    fav["file"] = str(cur)
            self._favorites.append(fav)
            self._refresh_favorites_menu()
            self._save_settings_now()
            self._fav_added(fav)

    def _add_current_file_favorite(self):
        """260611-65: 현재 뷰어에 표시 중인 파일을 즐겨찾기에 추가."""
        cur = self.main_view.current_file() if self.main_view else None
        if not cur:
            QMessageBox.information(self, tr("안내"), tr("먼저 파일을 여세요."))
            return
        self._add_file_favorite(str(cur))

    def _add_file_favorite(self, file_path: str):
        """260615-4: ⑪⑫ 개별 파일을 즐겨찾기로 등록(열면 책갈피에 그 파일만 표시)."""
        from viewer.widgets.favorites_dialog import AddFavoriteDialog, make_unique_name
        p = Path(file_path)
        _photo_ok = getattr(self, "_photo_mode", False) and self._is_pix_path(p)   # 261104-2(사진 보기 SOT 4.7) · 261211-103: 동영상도
        if not (p.exists() and (p.suffix.lower() == ".pdf" or _photo_ok)):
            QMessageBox.information(self, tr("안내"), tr("PDF 파일을 선택하세요."))
            return
        have = self._fav_existing("file", p)                 # 261116-6: 같은 모드에 이미 있으면 알림만
        if have is not None:
            self._fav_already(have)
            return
        suggested = make_unique_name(p.stem, self._favorites)
        dlg = AddFavoriteDialog(suggested, "file", self)     # 261008-12: 종류 표시 '📄 파일'(종전 '📁 폴더')
        dlg.setWindowTitle(tr("현재 파일 즐겨찾기 추가"))
        if run_modal(dlg) == dlg.DialogCode.Accepted and dlg.name():
            fav = {
                "name": dlg.name(),
                "kind": "file",
                "file": str(p),
                "folder": str(p.parent),
                "rel": self._fav_rel(p),
            }
            self._favorites.append(fav)
            self._refresh_favorites_menu()
            self._save_settings_now()
            self._fav_added(fav)

    def _add_current_search_favorite(self):
        q = self.search_bar.current_query()
        if not q:
            QMessageBox.information(self, tr("안내"), tr("검색어가 비어있습니다."))
            return
        if not self._folder:
            QMessageBox.information(self, tr("안내"), tr("검색은 폴더 컨텍스트에서만 등록됩니다."))
            return
        from viewer.widgets.favorites_dialog import AddFavoriteDialog, make_unique_name
        suggested = make_unique_name(q, self._favorites)
        dlg = AddFavoriteDialog(suggested, "search", self)
        if run_modal(dlg) == dlg.DialogCode.Accepted and dlg.name():
            self._favorites.append({
                "name": dlg.name(),
                "kind": "search",
                "folder": str(self._folder),
                "rel": self._fav_rel(self._folder),
                "query": q,
                # 261014-18(검색창 SOT §4.1): 토글 값도 함께 — 열 때 되살린다
                "case": self.search_bar.btn_case.isChecked(),
                "regex": self.search_bar.btn_regex.isChecked(),
            })
            self._refresh_favorites_menu()
            self._save_settings_now()

    def _open_favorites_manager(self, kind: str = "folder"):
        """261025-1(디자인 SOT §2.9.5): `항목 관리` — 종류마다 탭, 기능이 꺼진 종류(법령·고시/특허/건설기준)는 탭이 없다.
        숨긴 종류의 자료는 그대로 둔다."""
        from viewer.widgets.favorites_dialog import (FavoritesManagerDialog, KIND_ORDER, OTHER_KINDS,
                                                     fav_kind, group_by_kind)
        lists = {k: [f for f in self._favorites if fav_kind(f) == k] for k in KIND_ORDER}
        for k in OTHER_KINDS:
            if self._fav_other_on(k):
                lists[k] = self._fav_other_list(k)
        dlg = FavoritesManagerDialog(lists, kind, self)
        if run_modal(dlg) == dlg.DialogCode.Accepted:
            self._favorites = group_by_kind([f for k in KIND_ORDER for f in dlg.result(k)])
            for k in OTHER_KINDS:
                if k in dlg.kinds():
                    setattr(self, {"law": "_law_favorites", "kipo": "_kipo_favorites",
                                   "kcsc": "_kcsc_favorites"}[k], dlg.result(k))
            self._refresh_favorites_menu()
            self._save_settings_now()

    def _open_favorite(self, fav: dict):
        """즐겨찾기 항목 클릭 — 폴더/파일 열기 또는 폴더+검색 실행.
        절대경로가 없으면 실행파일 기준 상대경로로 재해석(이동식 디스크 드라이브 변경 대응)."""
        target = self._fav_resolve(fav)
        if target is None:
            QMessageBox.warning(self, tr("오류"),
                                tr('대상을 찾을 수 없습니다:\n{get}').format(get=fav.get('file') or fav.get('folder')))
            self._refresh_favorites_menu()
            return
        kind = fav.get("kind", "folder")
        if kind == "file" and getattr(self, "_photo_mode", False) and self._is_pix_path(target):   # 261211-103: 동영상도(동영상 보기 SOT §4.2)
            self._photo_open_file(str(target))     # 261104-2(사진 보기 SOT 4.7): 사진 즐겨찾기 — 그 폴더를 열고 그 사진
            return
        if kind == "file":
            # 260615-4: ⑪ 개별 파일 즐겨찾기 → 단일 파일로 열어 책갈피에 그 파일만 표시
            self.open_pdf(Path(target))
            return
        if self.open_folder(Path(target)) is False:
            return
        # 260618-28: 폴더를 연 '그 창'(2단이면 활성=드롭/즐겨찾기 대상 창)에 파일을 로드해야 한다.
        #   종전엔 항상 _on_bookmark_activated(=좌측/1창)로 보내서, 2창에서 즐겨찾기로 폴더를
        #   바꾸면 하단 책갈피만 바뀌고 2창 뷰어는 그대로(파일이 1창에 열리는) 버그가 있었음.
        pane = self._active_pane if getattr(self, "_split_on", False) else 0

        def _open_in_pane(path, page=0):
            if pane == 1:
                self._on_bookmark_activated_right(str(path), page)
            else:
                self._on_bookmark_activated(str(path), page)

        # 260615-4: ⑩ 폴더 즐겨찾기에 파일이 기록돼 있으면 그 파일 첫 페이지로
        f = fav.get("file")
        if f and Path(f).exists():
            _open_in_pane(f, 0)
        elif kind == "folder":
            # 파일 미기록 폴더 즐겨찾기 → 그 창에 정렬순 첫 파일 첫 페이지(드롭과 동일 동작)
            tree = self.bookmark_tree_right if pane == 1 else self.bookmark_tree
            try:
                files = tree.ordered_pdf_files() or tree.all_file_paths() or []
            except Exception:
                files = []
            if files:
                _open_in_pane(files[0], 0)
        if kind == "search":
            q = fav.get("query", "")
            if q:
                self.search_bar.edit.setText(q)
                self.search_bar.set_mode(bool(fav.get("case")), bool(fav.get("regex")))
                self.action_search(q)

    def _confirm_close_screenshots(self) -> bool:
        """260906-3: 캡처 목록이 있으면 PDF 저장 여부를 묻는다. 계속 종료해도 되면 True.

        [저장] 은 '스크린샷 PDF 저장'과 **같은 경로**를 쓴다(옵션 대화상자 → 파일 선택).
        그 안에서 취소하면 종료도 취소한다 — 저장하려던 목록이 그대로 사라지면 안 된다."""
        try:
            if self.shot_strip.list.count() <= 0:
                return True
        except Exception:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("캡처창"))
        box.setText(tr("캡처 목록이 있습니다. PDF로 모아 저장할까요?"
                    "\n(저장하지 않으면 목록은 사라집니다. 다음 실행은 빈 목록으로 시작합니다.)"))
        b_save = box.addButton(tr("저장"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("저장 안 함"), QMessageBox.ButtonRole.DestructiveRole)
        b_cancel = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_save)
        run_modal(box)
        clicked = box.clickedButton()
        if clicked is b_cancel:
            return False
        if clicked is b_save:
            return bool(self.action_save_screenshot_pdf(ask_open=False))
        return True                          # 저장 안 함 → 그대로 종료

    def closeEvent(self, event):
        low = getattr(self, "_merge_lowered", None)
        if low:
            # 261207-22(응답성 SOT §4.3): 진행 창을 아래로 내린 일이 도는 중 — 닫지 않고 진행 창을 다시 띄운다(끝나거나 취소한 뒤 닫는다)
            event.ignore()
            next(iter(low.values()))()
            self.status.showMessage(tr("진행 중인 작업이 끝나거나 취소한 뒤에 닫을 수 있습니다."), 6000)
            return
        try:                                           # 261118(텍스트 창 SOT §2.2): 기다리던 명함 메모 고침을 먼저 쓴다
            self.text_panel.flush_card_memo()
        except Exception:
            pass
        # 260611-17: 편집모드에서 X(종료) 시 저장/저장 안 함/취소 선택
        if not self._confirm_close_edit():
            event.ignore()
            return
        # 261019-1(단어학습 SOT §14.21): 저장하지 않은 OCR·단어장 — 저장/버림/취소
        if not self._confirm_close_pending():
            event.ignore()
            return

        # 260906-3(사용자 결정): 캡처 목록은 다음 실행에 복원되지 않는다 → 남아 있으면
        #   지금 PDF로 모아 저장할지 묻는다. 위치는 편집 저장 확인 **뒤**, 되돌릴 수 없는
        #   정리(녹화 종료 등) **앞**(발표 SOT §9.1 위치 규칙과 같은 이유).
        if not self._confirm_close_screenshots():
            event.ignore()
            return

        # 260618-24(C): 새 버전이 준비돼 있으면 종료 시 업그레이드 후 종료 제안
        # 261008-17·-18(릴리스 SOT §14.5 U13·U14): 바뀐 내용을 보이는 업데이트 창에서 고르고,
        #   '업그레이드 후 종료' 면 **닫기 전에 받는다**(실패·취소면 닫지 않는다).
        #   도움말 → 업데이트에서 이미 받고 닫기를 요청했으면(_upgrade_requested) 묻지 않는다.
        #   261113-2(릴리스 SOT §14.5 U25): 다른 창이 업데이트하려고 이 창을 닫는 중이면 묻지 않는다(업데이트는 그 창이 한다).
        if (getattr(self, "_pending_update", None) and not getattr(self, "_updating", False)
                and not self._peer_updating()):
            info = self._pending_update
            if getattr(self, "_upgrade_requested", False):
                choice = "update"
            else:
                from viewer import updater as _u
                from viewer.widgets.update_dialog import UpdateDialog
                dlg = UpdateDialog(info, _u.current_version(), "close", self)
                run_modal(dlg)
                choice = dlg.choice
                if choice == "cancel":
                    event.ignore()
                    return
                if choice == "update" and not self._ensure_update_zip(info):
                    event.ignore()                  # 받지 못했다 → 닫지 않고 앱으로
                    return
            if choice == "update":
                if not self._begin_upgrade():
                    self._upgrade_requested = False
                    if not getattr(self, "_upgrade_declined", False):     # 261108-13: 다른 창 강제 닫기를 거절 — 실패 아님
                        QMessageBox.warning(self, tr("업그레이드"),
                                            tr("업그레이드 시작에 실패했습니다. 그냥 종료합니다."))
            # "quit" → 그냥 종료(업그레이드 안 함)

        # 261130-6(응답성 SOT §4.9): 닫기로 정해졌다 — 데우는 중인 본문 열기는 낡은 것으로(닫히는 창에 문서를 열지 않는다)
        try:
            for _p in (0, 1):
                self.__dict__.setdefault("_cold_tok", [0, 0])[_p] += 1
            self.__dict__.get("_cold_pending", {}).clear()
        except Exception:
            pass

        # 260628(발표 SOT §9): ★ 종료 전 **녹화 안전 종료**. 이 처리가 없으면 발표 녹화 중
        #   앱을 닫았을 때 ffmpeg 가 'q'(정상 종료 신호)를 받지 못해 **MP4 moov 가 기록되지
        #   않아 녹화 파일이 깨지고**, ffmpeg 프로세스가 고아로 남는다(2026-08-28 실측 확인).
        #   발표창을 ESC 로 닫는 경로에는 이미 있었으나 앱 종료 경로에는 없었다.
        #   위치 주의: 위의 event.ignore() 분기(편집 저장 확인·업그레이드 취소)보다 **뒤**여야
        #   사용자가 종료를 취소했을 때 녹화가 끊기지 않는다.
        #   261201-16(발표 SOT §9.1, 응답성 SOT §6): 마감(stdin 'q' → moov, 최대 8+3초)은 배경 — 창은 기다리지 않고 닫히고,
        #   main.py 가 os._exit 전에 `recorder.wait_stops` 로 마감까지 기다린다(프로세스가 먼저 끝나지 않게). 시작하는 중이어도 멈춘다.
        try:
            self._stop_rec_watch()          # 260628(B6): 의도된 종료 → 경고 안 띄움
            _r = getattr(self, "_rec", None)
            if _r is not None:
                self._rec = None
                self._rec_starting = None
                from viewer.present_controller import stop_rec_bg
                stop_rec_bg(_r)
        except Exception:
            pass

        try:
            self._photo_close_workers()          # 261104-13(사진 보기 SOT 4.38): 사진 배경 작업 멈춤 — 짧게만 기다린다
        except Exception:
            pass
        try:
            if getattr(self, "_instance_link", None) is not None:
                self._instance_link.close()      # 260915-2(§4.7.8): 다른 창이 더는 찾지 않게
        except Exception:
            pass

        qs = QSettings()
        qs.setValue("geometry", self.saveGeometry())
        qs.setValue("splitter", self.splitter.saveState())
        qs.setValue("right_splitter", self.right_splitter.saveState())  # v1.6.2

        try:
            self._rh_shutdown()                  # 261205-54(열람 이력 SOT §10): 열린 세션 마무리·배경 줄 비우기(상한)
        except Exception:
            pass
        try:
            self._notes_shutdown()               # 261211-57(노트 SOT §6.3): 쓰던 노트 바로 저장·배경 줄 비우기(NOTE_EXIT_FLUSH_S)
        except Exception:
            pass
        self._memo_close()                       # 261211-210: 읽던 것을 멈춘다
        self._recover_close()                    # 261211-208(책갈피창·저장 SOT §4.7.32): 정상 종료 — 남겨 둔 편집 사본을 지운다
        # 260611-91: 설정 초기화 재시작 중이면 옛 메모리 상태로 settings.json 을 덮어쓰지 않음
        if not getattr(self, "_skip_save_on_close", False):
            self._save_settings_now()
        # 260628-15: 종료를 `os._exit` 로 끝내 atexit 가 돌지 않으므로 여기서 직접 정리한다.
        try:
            self.cleanup_print_tmpdirs()
        except Exception:
            pass
        super().closeEvent(event)

    def _release_render_memory(self):
        """260829(§19.11 P-C): 렌더 캐시·fitz 스토어 자발 해제.

        메모리 압박 시 OS 가 워킹셋을 통째로 트림하면 복귀가 초 단위로 언다 —
        트림당하기 전에 스스로 비워 스왑 오염을 줄인다. 복귀 비용은 현재 페이지
        1회 재렌더(캐시 미스와 같은 경로)뿐이라 회귀가 없다."""
        try:
            from viewer.pdf_doc import GLOBAL_PAGE_CACHE
            GLOBAL_PAGE_CACHE.clear()
        except Exception:
            pass
        try:
            import fitz
            fitz.TOOLS.store_shrink(100)          # MuPDF 내부 스토어 비움
        except Exception:
            pass

    def changeEvent(self, event):
        """260829(§19.11 P-C): 최소화 즉시 + 비활성 15분 후 렌더 캐시 해제."""
        try:
            from PyQt6.QtCore import QEvent as _QEv
            et = event.type()
            if et == _QEv.Type.WindowStateChange and self.isMinimized():
                self._release_render_memory()
            elif et == _QEv.Type.ActivationChange:
                if self.isActiveWindow():
                    self._idle_release_timer.stop()
                else:
                    self._idle_release_timer.start()
        except Exception:
            pass
        super().changeEvent(event)

    def _edit_unsaved_parts(self) -> dict:
        """261211-214(책갈피창·저장 SOT §4.7.33): 편집 모드에 저장 안 한 것 — 갈래마다. 종료 확인·본문 닫기가 **함께** 쓰는 하나뿐인 판정
        (종전에는 종료 확인이 따로 세다가 쪽 편집을 빠뜨려 묻지 않고 닫혔다). 새 편집 종류는 여기에 넣는다.
        `pages` = 저장 전 쪽 편집이 있는 파일들(`_page_edit_paths` — 옆 창·숨은 창 것도)."""
        bm = bool(self._bm_dirty_trees())                # 261211-225: 위·아래 두 책갈피창
        if not self._in_edit():
            return {"bookmarks": True} if bm else {}
        from viewer import doc_meta as _dm               # 261107-31(§4.12): 저장 안 한 문서 정보 고침도 센다
        from viewer import form_fill as _ff              # 261128-13(편집 꾸밈 SOT §4.6.14): 서식 체크박스도
        return {"meta": bool(self._edit_dirty), "bookmarks": bm,
                "info": bool(_dm.has_pending() or _ff.has_pending()), "pages": self._page_edit_paths()}

    def _edit_unsaved(self) -> bool:
        """261204-26: 편집 모드에 저장 안 한 변경(쪽·꾸밈·책갈피·문서 정보·서식)이 있나 — `_confirm_close_edit` 와 같은 판정."""
        return any(self._edit_unsaved_parts().values())

    def _save_edits_for_close(self) -> bool:
        """261211-214(책갈피창·저장 SOT §4.7.33): '저장 후 종료' — 남은 편집을 모두 저장한다. 하나라도 저장하지 못했으면(실패·취소) False."""
        bt = self.bookmark_tree
        try:
            if self._edit_dirty:                         # 쪽 편집 저장이 다른 파일을 여는 사이 또 묻지 않게 먼저
                self._commit_edit()                      # page_meta/하이퍼링크 디스크 저장
                self._edit_dirty = False
            if not self._save_page_paths(self._page_edit_paths() if self._in_edit() else []):
                return False                             # 그 파일의 책갈피 고침도 같은 저장에
            for b in self._bm_dirty_trees():             # 261211-225: 남은 책갈피 — 두 창의 고친 파일 모두
                if b._dirty and not b.save_edited():      # 앞 창의 저장이 이 창도 다시 읽었으면 끝났다
                    return False
            if self._edit_unsaved_parts().get("info") and not bt.save_doc_meta_pending():
                return False                             # 남은 문서 정보·서식 고침 — 파일마다 [저장] 길
        except Exception as e:
            QMessageBox.warning(self, tr("저장 실패"), str(e))
            return False
        return True

    def _confirm_close_edit(self) -> bool:
        """편집모드 + 미저장 변경이 있으면 저장/저장 안 함/취소를 묻는다.
        반환: True=종료 진행, False=종료 취소(창 유지). 261211-214: 저장하지 못했으면 닫지 않는다(편집·되살리기 사본이 남는다)."""
        self._flush_inputs()                             # 261211-211: 쓰던 양식 칸도 센다
        if not self._edit_unsaved():
            return True

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("편집 변경사항"))
        box.setText(tr("편집모드에서 저장하지 않은 변경사항이 있습니다.\n"
                    "종료하기 전에 어떻게 할까요?"))
        b_save = box.addButton(tr("저장 후 종료"), QMessageBox.ButtonRole.AcceptRole)
        b_disc = box.addButton(tr("저장 안 하고 종료"), QMessageBox.ButtonRole.DestructiveRole)
        b_cancel = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_save)
        run_modal(box)
        c = box.clickedButton()
        if c is b_save:
            if not self._save_edits_for_close():
                self.status.showMessage(tr("저장하지 못한 편집이 있어 닫지 않았습니다 — 편집은 그대로 남아 있습니다."), 8000)
                return False
            return True
        if c is not b_disc:
            return False                      # 취소(창의 ✕·Esc 포함) — 편집모드 유지
        # '저장 안 하고 종료' = 보류 중 변경을 커밋하지 않은 채 종료(자동 폐기)
        from viewer import doc_meta as _dm
        from viewer import form_fill as _ff
        self._edit_dirty = False
        _dm.clear_pending()
        _ff.clear_pending()
        return True

    # ===== 260618-11: 업데이트(GitHub Releases) =========================
    def _on_toggle_auto_download(self, checked: bool):
        """260618-24(C): 업데이트 자동 다운로드 설정 토글."""
        self._prefs["auto_download_update"] = bool(checked)
        try:
            self._save_settings_now()
        except Exception:
            pass
        # 방금 켰고 새 버전을 이미 인지했다면 바로 미리 받기 시작
        if checked and getattr(self, "_pending_update", None):
            self._start_bg_update_download(self._pending_update)

    def _update_options(self) -> dict:
        """261026-5: 업데이트 확인 창 아래 두 체크의 지금 값·잠금·바꿀 때 부를 함수(`UpdateDialog` options)."""
        pre10 = False
        try:
            from viewer import updater as _u0
            # 260618-36: 1.0 이전(pre-stable)에는 빌드가 베타로만 나오므로 항상 베타 수신 → 체크·잠금.
            pre10 = int((_u0.current_version().lstrip("vV").split(".")[0]) or "0") == 0
        except Exception:
            pass
        p = getattr(self, "_prefs", {}) or {}
        return {"auto_download": bool(p.get("auto_download_update", True)),
                "beta": pre10 or str(p.get("update_channel", "stable")).lower() == "beta",
                "beta_locked": pre10,
                "on_auto_download": self._on_toggle_auto_download,
                "on_beta": self._on_toggle_update_channel}

    def _on_toggle_update_channel(self, checked: bool):
        """260618-33: 베타(테스트) 채널 토글 — 켜면 -beta/-rc 등 프리릴리즈도 후보."""
        self._prefs["update_channel"] = "beta" if checked else "stable"
        # 260628-6(④): 사용자가 직접 고른 값임을 남겨 1.0 전환 마이그레이션이 덮지 않게 한다.
        self._prefs["update_channel_explicit"] = True
        try:
            self._save_settings_now()
        except Exception:
            pass
        # 채널을 바꾸면 즉시 한 번 재확인(수동 알림 없이)
        self._check_for_updates(manual=False)

    def _show_about(self):
        """261008-17(마스터 SOT §14.3): 저작권·AGPL v3·무보증·오픈소스 고지 — 문구와 창은 viewer.about."""
        from viewer.about import show_about
        show_about(self, __version__)

    def _show_usage(self):
        """v1.6.2: 사용법 다이얼로그 표시 (v1.6.1 G2 에서 누락되었던 메서드 보강)."""
        from viewer.widgets.help_dialog import HelpDialog
        dlg = HelpDialog(self)
        run_modal(dlg)
