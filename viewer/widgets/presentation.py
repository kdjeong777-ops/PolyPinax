"""260609-4 (D, Phase 1): 발표용 전체화면 보기 창 — 핵심.

- 쪽맞춤 전체화면, 검은 배경.
- 다음/이전: 마우스 좌클릭·→/Space/PageDown / ←/PageUp.
- 숫자패드(또는 숫자키)로 페이지 입력 후 Enter → 현재 파일의 해당 페이지로.
- ESC 또는 우클릭 '전체화면 보기 취소' → 닫기.

향후 단계(설계 여지): 사용자 포인터(2초 숨김), 상하 2분할(겹침), 파일경계
오버레이, 상단 호버 띠 + 하이퍼링크 버튼.
"""
from __future__ import annotations

from pathlib import Path
from viewer.modal_util import run_modal

from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QEvent, QSize, QRectF, QPointF, QPoint
from PyQt6.QtGui import (QImage, QPixmap, QPainter, QColor, QCursor, QPen,
                         QPalette, QTransform, QIcon, QKeySequence)
from PyQt6.QtWidgets import QWidget, QLabel, QVBoxLayout, QMenu, QLineEdit, QToolButton

from viewer.pdf_doc import PdfDocument
from viewer.resources_path import resource_path
from viewer.widgets.main_view import smooth_polyline_path   # 260611-83: 자유곡선 부드럽게
from viewer.i18n import tr, tr_noop
from viewer.widgets.pres_side_panel import SIDE_FONT_DEFAULT   # 261205-32(점검 L4): 패널 글 크기 값은 한 곳

# 260609-5: 발표 포인터 기본 프리셋(설정에서 이름/색/테두리 수정 가능)
DEFAULT_POINTERS = [
    {"name": tr_noop("사용자 포인터 1"), "fill": "#ff3030", "border": "#ffffff"},
    {"name": tr_noop("사용자 포인터 2"), "fill": "#3060ff", "border": "#ffffff"},
    {"name": tr_noop("사용자 포인터 3"), "fill": "#ffffff", "border": "#202020"},
]
POINTER_HIDE_MS = 2000          # 2초 무동작 시 포인터 숨김
# 261025-3(발표 SOT §3.1): 왼쪽 '뒤로 가기 영역' 폭(창 폭 %)과 '❮ 뒤로' 표시 시간
BACK_ZONE_DEFAULT = 20
PRES_VIEW_MEM_MAX = 50     # 261205-31(§6.6): 파일별 보기 기억(메모리만) — 최근 이만큼 파일
AVG_LH_KEEP = 64           # 줄 높이 캐시(_avg_lh_cache) 상한 — 키 (쪽, 배율)가 넘김·배율마다 늘어난다(점검 261205-99 F6 → 261207-7)
OVERLAP_MAX = 0.4          # 상하 2분할 중앙 겹침 상한(40%) — 생성·set_overlap_pct 가 같이 쓴다(점검 261205-86 C8)
READ_ROW_OVERLAP = 0.4     # 261205-76·-82(§6.8): 읽는 문장이 패널 줄에 '걸쳤다' = 겹친 높이 ≥ 낮은 쪽 높이 × 이 값(가장자리만 닿는 이웃 줄 빼기)
BACK_ZONE_MIN = 5
BACK_ZONE_MAX = 50
AUTO_MAX_S = 600                       # 261211-94(§6.9): 자동 넘김 간격 위 끝(초) — 종전 환경설정 사진 칸과 같음
BACK_HINT_MS = 800
# 261211-27·-28(발표 SOT §3.1): 메뉴에서 '뒤로 가기 영역 설정'·'중앙겹침' 숫자를 바꾸는 동안 그 영역을 칠하는 시간(마지막 조절 뒤)
ZONE_PREVIEW_MS = 1500
# 261211-40(발표 SOT §6.1, 사용자 지시 '버튼의 글자 크기를 동일하게'): 띠의 글 있는 단추(링크실행·단어장·우측 패널·읽기) 한 크기
TB_TEXT_CSS = "font-size:15px;font-weight:bold;"
TB_SPLIT_CSS = ("QToolButton{background:rgba(255,255,255,0.12);color:#fff;border:none;border-radius:6px;"   # 띠 분할 단추(본문 읽기·타이틀)
                "padding:4px 10px;" + TB_TEXT_CSS + "}"
                "QToolButton:hover{background:rgba(255,255,255,0.25);}")
# 261211-27: 메뉴 위젯 줄(숫자칸 줄)의 글 시작 — 보통 항목('보기 크롭 설정')의 글 시작과 맞춘다(검사가 화면에서 잰다)
MENU_TEXT_INDENT = 20
# 261107-37(발표 SOT §6.2): 단어 위에 이만큼 머물면 뜻 풍선(사용자 결정)
VOCAB_TIP_DELAY_MS = 400

# 260609-16(F3): 발표 펜(드래그 그리기) 기본 프리셋·단축키
DEFAULT_PENS = [
    {"name": tr_noop("사용자선 1"), "color": "#ff3030", "width": 3, "alpha": 100},
    {"name": tr_noop("사용자선 2"), "color": "#30a0ff", "width": 4, "alpha": 100},
    {"name": tr_noop("사용자선 3"), "color": "#ffd400", "width": 14, "alpha": 40},
]
DEFAULT_PEN_KEYS = ["Ctrl+Shift+1", "Ctrl+Shift+2", "Ctrl+Shift+3"]   # 261128-14(입력 SOT §3.2.1): 본문 선 1~5 와 같은 키(종전 Ctrl+1~3)
DEFAULT_REC_KEYS = ["Ctrl+R", "Ctrl+Shift+R"]   # [녹화/정지 토글, 중단] — 260628(§9.0)
# 260905(§6): 상단 호버 띠의 최소 높이. 내용이 크면 그만큼 늘어난다.
#   종전 설정 presentation_topbar_h 는 실질 기능이 없어 삭제했다 — 되살리지 말 것.
TOPBAR_MIN_H = 56


class _PresThumbPanel(QWidget):
    """260609-24(I5): 발표 좌측 슬라이드 썸네일 패널(호버 표시, 폭 조절, 문고리 없음)."""

    FILES_SIDE = 500     # 261211-109(§10 '사진 모드'): 지금 파일 앞뒤 이만큼만 칸으로 — 2만 장 폴더도 열 때 1초 안(실측 응답성 SOT §5)

    pageSelected = pyqtSignal(int)

    def __init__(self, owner):
        super().__init__(owner)
        from PyQt6.QtWidgets import QHBoxLayout, QListWidget
        self._owner = owner
        self._width = 180
        self._aspect = 1.3          # 260611-97: 썸네일 세로/가로 비(페이지에서 계산)
        # 260611-98: 패널 배경 짙은 회색(스타일 배경이 실제로 칠해지도록 WA_StyledBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        from viewer.theme import PRES_PANEL_BG as _BG, LINK_BLUE as _LINK, rgba as _rgba
        self.setStyleSheet("background:%s;" % _BG)          # 261205-42(디자인 SOT §2.5): theme 토큰
        # 260611-6: 슬라이드 패널 안에서는 일반(화살표) 포인터로 — 발표 커스텀/숨김 포인터가
        #   패널 위에서 안 보이던 문제 해소(자식 위젯 커서가 창 커서를 덮어씀)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 4, 0, 4); h.setSpacing(0)
        self.list = QListWidget()
        self.list.setCursor(Qt.CursorShape.ArrowCursor)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        # 260611-98: 아이콘 모드 = 썸네일 위 + 페이지번호 아래(한 줄). 단일 세로열.
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setFlow(QListWidget.Flow.TopToBottom)
        self.list.setWrapping(False)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setWordWrap(False)
        self.list.setSpacing(3)
        self.list.setUniformItemSizes(True)
        # 260611-98: 리스트 배경도 짙은 회색(투명이면 발표 화면이 비쳐 보임)
        self.list.setStyleSheet(
            "QListWidget{background:%s;border:none;color:#ddd;}" % _BG +
            "QListWidget::item{color:#ddd;}"
            "QListWidget::item:selected{background:%s;}" % _rgba(_LINK, 0.6))
        self.list.itemClicked.connect(self._on_click)
        self.list.verticalScrollBar().valueChanged.connect(
            lambda _=0: self._render_visible())
        h.addWidget(self.list, 1)
        # 우측 폭 조절 그립(문고리 아님)
        self._grip = QWidget(); self._grip.setFixedWidth(6)
        self._grip.setCursor(Qt.CursorShape.SizeHorCursor)
        self._grip.setStyleSheet("background:rgba(255,255,255,0.18);")
        self._grip.installEventFilter(self)
        h.addWidget(self._grip)
        self._drag = None
        # 261211-109(§10 '사진 모드'): 칸 = 파일 하나 — 썸네일은 사진 목록 줄과 같은 배경 일꾼(PhotoThumbWorker)
        self._tgen = 0
        self._tworker = None
        self._tkeep = []
        self._tpending = set()
        self.hide()

    def _files_mode(self) -> bool:
        """261211-109: 사진 모드 발표 — 쪽 대신 넘김 원천의 파일들."""
        return bool(getattr(self._owner, "_photo", False)) and callable(getattr(self._owner, "_sibling_list", None))

    def eventFilter(self, obj, ev):
        if obj is self._grip:
            if ev.type() == QEvent.Type.MouseButtonPress:
                self._drag = ev.globalPosition().toPoint().x()
                self._drag_w0 = self._width
                return True
            if ev.type() == QEvent.Type.MouseMove and self._drag is not None:
                dx = ev.globalPosition().toPoint().x() - self._drag
                self._set_width(self._drag_w0 + dx)
                return True
            if ev.type() == QEvent.Type.MouseButtonRelease:
                self._drag = None
                self._render_visible()
                return True
        return super().eventFilter(obj, ev)

    def _set_width(self, w):
        self._width = max(110, min(420, int(w)))
        self.setFixedWidth(self._width)
        self.setGeometry(0, 0, self._width, self._owner.height())
        iw = self._width - 18
        # 260611-97/98: 항목 높이를 실제 페이지 비율에 맞춰 — 가로(landscape) 슬라이드일 때
        #   고정 세로비(1.3)로 인한 위/아래 빈 공간(과도한 간격) 제거. +18 = 페이지번호 줄.
        ih = max(1, int(iw * self._aspect))
        cell = QSize(iw + 10, ih + 18)            # 아이콘모드 셀(썸네일 위 + 번호 아래)
        self.list.setIconSize(QSize(iw, ih))
        self.list.setGridSize(cell)
        for i in range(self.list.count()):
            self.list.item(i).setSizeHint(cell)

    def populate(self):
        self.list.clear()
        if self._files_mode():
            self._populate_files()
            return
        doc = self._owner._doc
        if doc is None:
            return
        hidden = set()
        try:
            if self._owner._hidden_resolver:
                hidden = self._owner._hidden_resolver(str(self._owner._path)) or set()
        except Exception:
            hidden = set()
        from PyQt6.QtWidgets import QListWidgetItem
        first = None
        for p in range(doc.page_count):
            if p in hidden:
                continue
            if first is None:
                first = p
            it = QListWidgetItem(f"{p + 1}")
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            self.list.addItem(it)
        # 260611-97: 첫 페이지 비율로 항목 높이 결정(가로/세로 슬라이드 모두 알맞게)
        if first is not None:
            try:
                rp = doc.render_thumbnail(int(first), dpi=24)
                if rp.width > 0:
                    self._aspect = max(0.2, min(3.0, rp.height / rp.width))
            except Exception:
                pass
        self._set_width(self._width)
        self._render_visible()

    def _populate_files(self) -> None:
        """261211-109(발표 SOT §10 '사진 모드'): 넘김 원천 차례의 사진·동영상 — 칸 글은 이름(확장자 없이), 그림 자리 가로 4:3."""
        try:
            paths = [str(Path(p)) for p in (self._owner._sibling_list() or [])]
        except Exception:
            paths = []
        cur = str(Path(str(self._owner._path)))
        if cur not in paths:
            paths = [cur] + paths
        i = paths.index(cur)
        paths = paths[max(0, i - self.FILES_SIDE): i + self.FILES_SIDE + 1]
        self._files_in = set(paths)
        from PyQt6.QtWidgets import QListWidgetItem
        self._tstop()
        for p in paths:
            it = QListWidgetItem(Path(p).stem)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setToolTip(Path(p).name)
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            self.list.addItem(it)
        self._aspect = 0.75
        self._set_width(self._width)
        self._render_visible()

    def follow_current(self) -> None:
        """발표 창이 다른 파일로 — 펼친 범위 안이면 고른 칸만, 밖이면 지금 파일 앞뒤로 다시 채운다."""
        if str(Path(str(self._owner._path))) in getattr(self, "_files_in", ()):
            self._select_current_page()
            self._render_visible()
        else:
            self.populate()
            self._select_current_page()

    def _tstop(self) -> None:
        self._tgen += 1
        self._tpending.clear()
        w, self._tworker = self._tworker, None
        if w is not None:
            w.request_cancel()

    def _render_files(self, vp) -> None:
        """보이는 칸 중 그림이 없는 것만 배경에서 — 클라우드 전용은 일꾼이 열지 않는다(캐시·Windows 썸네일만, 동영상 보기 SOT §4.7)."""
        todo = []
        n = self.list.count()
        r0 = self.list.indexAt(vp.topLeft() + QPoint(4, 4)).row()
        r1 = self.list.indexAt(vp.bottomLeft() + QPoint(4, -4)).row()
        r0 = 0 if r0 < 0 else r0
        r1 = n - 1 if r1 < 0 else r1                       # 보이는 줄 범위만(칸 전체를 훑지 않는다)
        for i in range(r0, min(n, r1 + 2)):
            it = self.list.item(i)
            if not it.icon().isNull():
                continue
            p = it.data(Qt.ItemDataRole.UserRole)
            if p not in self._tpending:
                todo.append(p)
        self._drop_far_icons(vp)
        if not todo:
            return
        from viewer.widgets.photo_strip import PhotoThumbWorker
        from viewer.workers import run_in_thread
        self._tpending.update(todo)
        w = PhotoThumbWorker(self._tgen, todo)
        w.done.connect(self._on_thumb)
        self._tworker = w
        run_in_thread(w, self._tkeep)

    def _on_thumb(self, gen, path, img, *_rest) -> None:
        if gen != self._tgen:
            return
        self._tpending.discard(path)
        if img is None or img.isNull():
            return
        from viewer.widgets.photo_strip import boxed
        box = self.list.iconSize()
        pm = QPixmap.fromImage(img).scaled(box, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        ic = QIcon(boxed(pm, box))
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == path:
                it.setIcon(ic)
                break

    def recolor(self) -> None:
        """261205-33(§6.7): 바탕색이 바뀌었다 — 그린 썸네일을 비우고 보이는 것만 다시."""
        from PyQt6.QtGui import QIcon as _QIcon
        for i in range(self.list.count()):
            it = self.list.item(i)
            if not it.icon().isNull():
                it.setIcon(_QIcon())
        self._render_visible()

    def _render_visible(self):
        if self._files_mode():
            self._render_files(self.list.viewport().rect())
            return
        doc = self._owner._doc
        if doc is None:
            return
        vp = self.list.viewport().rect()
        iw = self.list.iconSize().width()
        for i in range(self.list.count()):
            it = self.list.item(i)
            if not self.list.visualItemRect(it).intersects(vp):
                continue
            if not it.icon().isNull():
                continue
            p = it.data(Qt.ItemDataRole.UserRole)
            try:
                rp = doc.render_thumbnail(int(p), dpi=46)
                img = QImage(rp.samples, rp.width, rp.height, rp.width * 3,
                             QImage.Format.Format_RGB888)
                pm = QPixmap.fromImage(img).scaledToWidth(
                    iw, Qt.TransformationMode.SmoothTransformation)
                it.setIcon(QIcon(pm))
            except Exception:
                pass
        self._drop_far_icons(vp)

    def _drop_far_icons(self, vp) -> None:
        """점검 261205-86 C2(발표 SOT §10 '메모리'): 그린 아이콘이 본문 썸네일과 같은 상한(`PageThumbs.ICON_KEEP_MAX`)을
        넘으면 보이는 곳 ± `ICON_KEEP_SCREENS` 화면 밖을 비운다(돌아오면 `_render_visible` 이 다시 그린다)."""
        from viewer.widgets.thumbs_list import PageThumbs
        drawn = [self.list.item(i) for i in range(self.list.count())
                 if not self.list.item(i).icon().isNull()]
        if len(drawn) <= PageThumbs.ICON_KEEP_MAX:
            return
        h = vp.height() * PageThumbs.ICON_KEEP_SCREENS
        keep = vp.adjusted(0, -h, 0, h)
        for it in drawn:
            if not self.list.visualItemRect(it).intersects(keep):
                it.setIcon(QIcon())

    def _on_click(self, it):
        p = it.data(Qt.ItemDataRole.UserRole)
        if p is None:
            return
        if self._files_mode():
            self._owner._on_thumb_panel_file(str(p))      # 261211-109: 그 파일로
            return
        self.pageSelected.emit(int(p))

    def slide_in(self):
        self.setGeometry(0, 0, self._width, self._owner.height())
        if self.list.count() == 0:
            self.populate()
        self.show(); self.raise_()
        self._select_current_page()        # 260618-2: 현재 페이지 썸네일이 보이도록
        self._render_visible()

    def _select_current_page(self):
        """260618-2: 현재 페이지 항목을 선택·중앙으로 스크롤(전체화면 썸네일 열 때)."""
        from PyQt6.QtWidgets import QAbstractItemView
        cur = getattr(self._owner, "_page", 0)
        if self._files_mode():
            cur = str(Path(str(self._owner._path)))      # 261211-109: 칸 값은 파일 경로
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == cur:
                self.list.setCurrentItem(it)
                self.list.scrollToItem(it, QAbstractItemView.ScrollHint.PositionAtCenter)
                break

    def slide_out(self):
        if self.isVisible():
            self.hide()
        self._tstop()


class _PageLineEdit(QLineEdit):
    """260609-19(H1·H2): 페이지 콤보 입력창 — 중앙 클릭도 풀다운, 좌/우 키 페이지 이동."""

    def __init__(self, owner):
        super().__init__()
        self._owner = owner

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() == Qt.MouseButton.LeftButton:
            # 릴리스 시 표시 → 같은 클릭의 릴리스로 즉시 닫히는 문제 회피
            self._owner._tb_page.showPopup()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Left:
            self._owner._prev(); return
        if k == Qt.Key.Key_Right:
            self._owner._next(); return
        super().keyPressEvent(e)


class _RecDot(QWidget):
    """260628(발표 SOT §9.0.1): 녹화 표시등 — **화면에는 보이고 녹화물에는 안 잡히는** 붉은 점.

    상단 띠는 자동으로 숨으므로 발표자가 녹화 여부를 상시 확인할 수 있는 유일한 표시다.
    녹화는 화면 캡처(gdigrab)이므로 일반 오버레이는 반드시 녹화물에 찍힌다 →
    **별도 최상위 창**으로 만들고 `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` 를 건다
    (표시 affinity 는 HWND 단위라 자식 위젯으로는 불가).
    적용에 실패하면(구 Windows 등) **표시등을 띄우지 않는다** — 녹화물에 찍히느니 안 보이는 편이 낫다.
    """
    WDA_EXCLUDEFROMCAPTURE = 0x11
    D = 18                       # 점 지름(px)
    PAD = 8                      # 260628: 우상단 **모서리**에 붙임(사용자 지정 위치)

    def __init__(self, parent=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resize(self.D + 8, self.D + 8)
        self._state = "rec"      # rec | paused | dead
        self._on = True          # 깜박임 위상

    def _apply_exclusion(self) -> bool:
        """캡처 제외 적용. 성공 시 True(=표시해도 안전)."""
        try:
            import ctypes
            return bool(ctypes.windll.user32.SetWindowDisplayAffinity(
                int(self.winId()), self.WDA_EXCLUDEFROMCAPTURE))
        except Exception:
            return False

    def show_for(self, owner, state: str):
        """owner(발표 창) 우측 상단에 배치해 표시. 캡처 제외 실패 시 표시하지 않는다."""
        self._state = state
        try:
            g = owner.frameGeometry()
            self.move(g.right() - self.width() - self.PAD, g.top() + self.PAD)
        except Exception:
            pass
        if not self.isVisible():
            self.show()
        if not self._apply_exclusion():      # 핸들 재생성 대비 — 표시할 때마다 재적용
            self.hide()
            return False
        self.raise_()
        self.update()
        return True

    def blink(self):
        self._on = not self._on
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(4, 4, -4, -4)
        if self._state == "rec":
            col = QColor(255, 60, 60) if self._on else QColor(170, 20, 20)
        elif self._state == "paused":
            col = QColor(150, 60, 60)                 # 일시정지 = 어둡게 고정
        else:                                          # dead = 녹화 끊김 경고
            col = QColor(255, 190, 0) if self._on else QColor(120, 90, 0)
        p.setBrush(col)
        p.setPen(QPen(QColor(0, 0, 0, 140), 2))
        p.drawEllipse(r)
        p.end()


class _DrawOverlay(QWidget):
    """발표 펜 그리기를 표시하는 투명 오버레이(마우스 이벤트는 통과)."""

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._owner._paint_vocab_marks(p)    # 261107-37(§6.2): 단어장 밑줄 — 그린 선보다 먼저(아래)
        self._owner._paint_side_mark(p)      # 261205-24(§6.5): 우측 패널 현재 줄 링크 밑줄
        # 260905(§4.1.2): 좌우 2쪽이면 보이는 두 쪽의 선을 모두 그린다(한 쪽만 보면
        #   오른쪽 칸에 그린 선이 사라진다).
        strokes = []
        for _pg in self._owner._shown_pages():
            strokes += list(self._owner._strokes.get(_pg, []))
        if self._owner._cur_stroke is not None:
            strokes = strokes + [self._owner._cur_stroke]
        hl_op = int(getattr(self._owner, "_highlight_alpha", 35))
        # 260611-7: 상하2분할이면 '현재 보는 반쪽'에 그린 선만 표시(다른 반쪽엔 숨김)
        split = self._owner._page_is_split()
        cur_half = self._owner._split_half
        from PyQt6.QtCore import QRect as _QRect
        from PyQt6.QtCore import QPoint as _QPoint
        zoom = self._owner._zoom              # 261211-209(§4.3): 선은 맞춤 좌표로 들고 있다 — 확대 중이면 그 변환을 얹어 그린다
        v = zoom.view() if zoom.active else None
        vis = [st for st in strokes
               if not (split and st.get("half", 0) != cur_half)
               and len(st.get("points", [])) >= 2]

        def _band(painter, st, color):
            hh = float(st.get("h", 0.0)); pts = st["points"]
            p0, p1 = pts[0], pts[-1]; yc = p0.y()
            if v is not None:                 # 확대 중에는 소수 자리까지 — 정수면 배율만큼 튄다
                painter.fillRect(QRectF(min(p0.x(), p1.x()), yc - hh / 2.0, abs(p1.x() - p0.x()), hh), color)
                return
            top = _QPoint(min(p0.x(), p1.x()), int(yc - hh / 2.0))
            bot = _QPoint(max(p0.x(), p1.x()), int(yc + hh / 2.0))
            painter.fillRect(_QRect(top, bot).normalized(), color)

        def _line(painter, st, color):
            pen = QPen(color); pen.setWidthF(float(st.get("width", 3)))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen); painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(smooth_polyline_path(st["points"]))   # 260611-83: 부드러운 곡선

        # 260611-83: 투명 펜·하이라이트는 (색,투명도)별 레이어에 불투명으로 모아 1회 합성
        #   → 겹쳐도 누적(진해짐)되지 않아 밑 내용이 끝까지 보임(편집모드와 동일).
        flat = {}
        for st in vis:
            if st.get("hl"):
                flat.setdefault((st.get("color", "#ffd400"), max(1, min(99, hl_op))), []).append(("band", st))
            elif int(st.get("alpha", 100)) < 100:
                flat.setdefault((st.get("color", "#ff3030"), max(1, min(99, int(st.get("alpha", 100))))), []).append(("line", st))
        if flat:
            dpr = self.devicePixelRatioF() or 1.0
            for (chex, a), items in flat.items():
                layer = QImage(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)),
                               QImage.Format.Format_ARGB32_Premultiplied)
                layer.setDevicePixelRatio(dpr); layer.fill(0)
                lp = QPainter(layer); lp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                oc = QColor(chex); oc.setAlpha(255)
                if v is not None:
                    lp.setTransform(v, True)
                for kind, st in items:
                    (_band if kind == "band" else _line)(lp, st, oc)
                lp.end()
                p.setOpacity(max(0.05, min(1.0, a / 100.0)))
                p.drawImage(0, 0, layer); p.setOpacity(1.0)
        # 불투명 선은 그 위에 부드럽게
        p.save()
        if v is not None:
            p.setTransform(v, True)
        for st in vis:
            if st.get("hl") or int(st.get("alpha", 100)) < 100:
                continue
            col = QColor(st.get("color", "#ff3030")); col.setAlpha(255)
            _line(p, st, col)
        p.restore()
        # 260611-19: 발표시간(준비내용 박스 / 시각 HUD) — 선 위에 표시
        try:
            self._owner._paint_timer(p)
        except Exception:
            pass
        self._owner._paint_zone_preview(p)   # 261211-27·-28(§3.1): 숫자 조절 중 영역 — 맨 위
        p.end()

# 260609-10: 발표 우클릭 메뉴 가독성(전체화면 검은 배경에서도 보이게)
#   (아래 _MENU_CSS 다음에 _align_menu_rows — 숫자칸 줄 글 시작 맞춤)
_MENU_CSS = (
    "QMenu{background:#2b2b2e;color:#f0f0f0;border:1px solid #555;}"
    "QMenu::item{padding:6px 26px 6px 20px;}"
    "QMenu::item:selected{background:#1565c0;color:#ffffff;}"
    "QMenu::separator{height:1px;background:#555;margin:4px 8px;}"
)

_MENU_INDENT_CACHE: dict = {}


def _align_menu_rows(menu, ref_action, rows) -> None:
    """261211-27(발표 SOT §3.1): 숫자칸 위젯 줄의 글 시작을 보통 항목('보기 크롭 설정') 글 시작에 맞춘다.
    글 자리는 OS 스타일·체크 칸마다 달라 상수로 못 박지 않는다 — **실제로 뜬 메뉴**를 그려 재고 기억한다
    (처음 한 번만 잰다, 다음 메뉴는 기억한 값으로 처음부터 맞게 만든다)."""
    try:
        if not menu.isVisible():
            return
        img = menu.grab().toImage()
        # 화면 배율(125·150 %)이면 그림은 물리 px, 여백·자리는 논리 px — 배율로 바꿔 잰다(배율을 빠뜨리면 그만큼 더 들어간다)
        dpr = max(1.0, float(img.devicePixelRatio()))
        r = menu.actionGeometry(ref_action)
        x_hit = None
        for x in range(int(r.left() * dpr), min(img.width(), int((r.left() + 260) * dpr))):
            for y in range(int((r.top() + 2) * dpr), min(img.height(), int((r.bottom() - 1) * dpr))):
                c = img.pixelColor(x, y)
                if (c.red() + c.green() + c.blue()) / 3 > 150:
                    x_hit = x
                    break
            if x_hit is not None:
                break
        if x_hit is None:
            return
        v = max(0, int(round(x_hit / dpr)) - r.left() - 1)    # 글자 앞 여백(약 1px)
        _MENU_INDENT_CACHE["x"] = v
        for hb in rows:
            m = hb.contentsMargins()
            if m.left() != v:
                hb.setContentsMargins(v, m.top(), m.right(), m.bottom())
    except Exception:
        pass


def _pressed_names(e) -> list:
    """261128-14(입력 SOT §3.2.1): 누른 키의 이름들(소문자, 첫째가 Qt 이름) — Windows 는 Shift+숫자를 `!`·`@` 로 보내
    `Ctrl+Shift+1` 과 맞지 않는다. 가상 키가 숫자(0x30~0x39)면 그 숫자 이름도 더한다."""
    from PyQt6.QtGui import QKeySequence
    from PyQt6.QtCore import QKeyCombination
    out = []
    try:
        out.append(QKeySequence(e.keyCombination()).toString().lower())
    except Exception:
        pass
    try:
        vk = int(e.nativeVirtualKey())
        if 0x30 <= vk <= 0x39:
            mods = e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            out.append(QKeySequence(QKeyCombination(mods, Qt.Key(vk))).toString().lower())
    except Exception:
        pass
    return [n for n in dict.fromkeys(out) if n]


def pointer_cursor(preset) -> QCursor:
    """채움색+테두리색 원형 포인터 커서(중앙 핫스팟)."""
    d = 26
    pm = QPixmap(d, d)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        fill = QColor(preset.get("fill", "#ff3030"))
        border = QColor(preset.get("border", "#ffffff"))
    except Exception:
        fill, border = QColor("#ff3030"), QColor("#ffffff")
    p.setPen(QPen(border, 2))
    p.setBrush(fill)
    p.drawEllipse(4, 4, d - 8, d - 8)
    p.end()
    return QCursor(pm, d // 2, d // 2)


class PresentationWindow(QWidget):
    """현재 PDF를 전체화면으로 발표. Phase 1 = 핵심 탐색."""

    closed = pyqtSignal(int)        # 닫힐 때 현재 페이지(0-based) 전달 → 메인 동기화
    pointerChanged = pyqtSignal(int)            # 260609-5: 활성 포인터 인덱스 변경
    pointerSettingsRequested = pyqtSignal()     # 260609-5: '포인터 설정…'
    splitModeChanged = pyqtSignal(bool)         # 260609-6: 상하 2분할 토글
    dualModeChanged = pyqtSignal(bool)          # 260905: 좌우 2쪽 보기 토글(영속)
    facingChanged = pyqtSignal(bool)            # 260905: 맞쪽(앞 빈 페이지) 토글(영속)
    hyperlinkActivated = pyqtSignal(object)     # 260609-8: 상단 띠 하이퍼링크 클릭(link dict)
    linkPlayRequested = pyqtSignal()            # 260611-85: '링크실행'(페이지 미디어 순차 재생)
    penChanged = pyqtSignal(int)                # 260609-16(F3): 활성 펜 변경
    penSettingsRequested = pyqtSignal()         # 260609-16(F3): '선 설정…'
    recordToggleRequested = pyqtSignal()        # 260609-17(F4): ● 녹화/재개
    recordPauseRequested = pyqtSignal()         # 260609-17(F4): ‖ 일시정지
    recordStopRequested = pyqtSignal()          # 260609-17(F4): ■ 중지
    penStraightChanged = pyqtSignal(bool)       # 260609-18(G3): 옆으로 직선만 토글(호환)
    lineModeChanged = pyqtSignal(int)           # 260611-4: 선 종류 0=직선/1=하이라이트/2=자유
    applyDrawingsRequested = pyqtSignal(object, str)  # 260609-25(I4): (정규화 strokes{page:[..]}, file)
    timerConfigChanged = pyqtSignal(object)     # 260611-19: 발표시간 설정 변경(cfg dict)
    fileChanged = pyqtSignal(str)               # 260611-23: 발표 중 파일 전환(새 파일 경로)
    viewStateLeft = pyqtSignal(str, object)     # 261205-31(§6.6): 이 파일을 떠난다 — (경로, view_state())
    viewSettingsRequested = pyqtSignal()        # 260611-25 '보기 설정…' → 261211-40: '보기 크롭 설정'(§4.2)
    overlapChanged = pyqtSignal(int)            # 260611-26: 중앙겹침(%) 변경(메뉴 입력박스)
    otherScreenChanged = pyqtSignal(bool)       # 261021-3(발표 SOT §6.1): 본화면(거짓)/다른 화면(참) — 영속
    backZoneChanged = pyqtSignal(int)           # 261025-3(발표 SOT §3.1): 뒤로 가기 영역 폭(%) — 영속
    vocabChanged = pyqtSignal(bool)             # 261107-37(발표 SOT §6.2): 띠 '단어장' — 영속
    sidePanelChanged = pyqtSignal(bool)         # 261205-9(발표 SOT §6.5): 띠 '우측 패널' — 영속
    sideOptionsChanged = pyqtSignal(object)     # 261205-9(§6.5): {"kind", "font", "pin"} — 영속
    pageColorChanged = pyqtSignal(str)          # 261205-33(발표 SOT §6.7): 띠 '바탕색' — 영속(본화면과 따로)
    videoFitChanged = pyqtSignal()              # 261211-116(§6.4): 화면 채움·보기 크롭이 바뀜 — 동영상 재생 면이 다시 놓는다
    videoNextChanged = pyqtSignal(bool)         # 261211-116(§6.4): '동영상 끝나면 다음 파일' — 영속(picture.slide_video_next)
    autoIntervalChanged = pyqtSignal(int)       # 261211-94(발표 SOT §6.9 '자동 넘김'): 초, 0 = 끔 — 영속(picture.slide_interval_s, PDF·사진 한 값)

    def __init__(self, file_path, page0: int = 0, parent=None,
                 pointers=None, pointer_active: int = 0,
                 overlap_pct: int = 10,
                 sibling_resolver=None, hyperlink_resolver=None,
                 bookmark_resolver=None,
                 dual_mode: bool = False, facing: bool = False,
                 crop_resolver=None, hidden_resolver=None, rotation_resolver=None,
                 pens=None, pen_active: int = 0, pen_keys=None, rec_keys=None,
                 pen_straight: bool = True, eraser_widths=None,
                 line_mode: int = 0, highlight_alpha: int = 35, timer_cfg=None,
                 render_source=None, other_screen: bool = False,
                 back_zone_pct: int = BACK_ZONE_DEFAULT, photo: bool = False,
                 vocab: bool = False, vocab_resolver=None,
                 side_panel: bool = False, side_kind: str = "translate", side_font: int = SIDE_FONT_DEFAULT,
                 side_pin: bool = False, side_text_resolver=None, side_vocab_resolver=None,
                 side_tr_dir: str = "auto", split_mode=None, page_color=None, auto_s: int = 0,
                 sibling_list=None, video_next: bool = False):
        super().__init__(parent)
        from viewer import awake
        awake.follow(self)                    # 261211-186(발표 SOT §3.2): 보이는 동안 모니터 꺼짐·절전을 막는다
        from viewer import video_cover
        video_cover.follow(self)              # 261211-197(발표 SOT §6.13): 다른 프로그램의 전체 화면이 덮으면 영상·음악을 멈춘다
        # 261205-33·-44·-68(발표 SOT §6.7·디자인 SOT §2.26): 바탕색 — 본화면과 따로 고른 값(_pchoice, 맨 위 자동),
        #   없으면(설정 null) 흰색 — 본화면 값을 이어받지 않는다(점검 261205-66 J3). `_pcolor` 는 그리는 값(자동을 앱 테마로 푼 것)
        from viewer import page_color as _pcm
        self._pchoice = _pcm.norm_choice(page_color)
        self._pcolor = _pcm.resolve(self._pchoice, self._app_dark())
        # 261104-7(사진 보기 SOT 4.12 슬라이드쇼, 발표 SOT §6.4): 사진이면 사진 문서로 열고(Pillow 줄여 읽기 — 화면 크기만큼),
        #   세로 사진에서 상하 2분할을 저절로 켜지 않고, 파일 경계는 무장 없이 바로 넘기고, DPI 하한(72)을 걸지 않는다
        self._photo = bool(photo)
        self._dpi_min = 1 if self._photo else 72
        # 261009-14(발표 SOT §2, 사용자 지시): 본문에 그린 선·도형·글·사진이 발표에도 보이게 — 그릴 원천은 꾸밈을
        #   구운 사본(`render_source`, 인쇄와 같은 굽기 마스터 §4.7.13), 크롭·숨김·회전·하이퍼링크의 열쇠는 원본 경로.
        self._render_source = render_source
        self._doc = self._open_doc(file_path)
        self._path = Path(str(file_path))
        self._page = max(0, min(self._doc.page_count - 1, int(page0)))
        self._numbuf = ""
        # 260609-5: 포인터
        self._pointers = list(pointers) if pointers else list(DEFAULT_POINTERS)
        self._ptr_active = max(0, min(len(self._pointers) - 1, int(pointer_active)))
        self._ptr_hidden = False
        self._ptr_timer = QTimer(self)
        self._ptr_timer.setSingleShot(True)
        self._ptr_timer.setInterval(POINTER_HIDE_MS)
        self._ptr_timer.timeout.connect(self._hide_pointer)
        # 260609-6: 상하 2분할(세로 긴 페이지 가독성) — 상/하 + 중앙 겹침
        # 260628(발표 SOT B5): 분할 기본은 **페이지 방향으로 자동 판정**한다(아래 _orient_split_default — 종전 설정은 반영되지 않아 없앰).
        #   261205-31(§6.6): 생성 인자 `split_mode` 는 '이 파일 기억'(앱이 켜져 있는 동안) 값 — 있으면 자동 판정 위에 덮는다(아래 `_orient_split_default` 바로 뒤).
        self._split_mode = False
        self._split_half = 0                  # 0=상부, 1=하부
        self._overlap_frac = max(0.0, min(OVERLAP_MAX, float(overlap_pct) / 100.0))
        # 261025-3(발표 SOT §3.1): 왼쪽 뒤로 가기 영역(창 폭 비율)
        self._back_zone_frac = self._clamp_back_zone(back_zone_pct) / 100.0
        # 261107-37(발표 SOT §6.2): 단어장 밑줄·뜻 풍선 — 쪽 pt → 화면 px 변환 하나로 그리고 맞힌다
        self._vocab_on = bool(vocab)
        self._vocab_resolver = vocab_resolver
        self._vocab_data = {}                 # {(path, page0): {"marks": […], "tips": {…}} | None}
        self._crop_meta = {}                  # {page0: QTransform 쪽 pt → 크롭된 렌더 픽스맵 px}
        self._page_xf = {}                    # {page0: (QTransform 쪽 pt → 창 px, 보이는 QRectF)}
        self._vocab_tip_word = None           # 풍선을 띄운(띄울) (page0, lemma, 화면 QRectF)
        # 261205-9(발표 SOT §6.5): 띠 '우측 패널' — 번역·텍스트·단어장. 받은 것은 (path, page0) 마다 보관
        self._side_on = bool(side_panel)
        self._side_text_resolver = side_text_resolver
        self._side_vocab_resolver = side_vocab_resolver
        self._side_opts = (side_kind, side_font, bool(side_pin), side_tr_dir)
        self._side_rows = {}                  # {(path, page0): [(글, 표시 쪽 pt QRectF|None)] | None(받는 중)}
        self._side_vrows = {}                 # {(path, page0): [(단어장 줄 글, QRectF|None)] | None(단어장 없음)}
        self._side_lines = {}                 # 261205-24: {(path, page0): [줄마다 글줄 사각형 QRectF 목록]} — 링크 밑줄
        self._side_browse = None              # 패널만 ‹ › 로 넘긴 쪽(발표 화면은 그대로) — 발표 쪽이 바뀌면 None
        self._side_seen_page = None
        self._side_mouse = None               # 패널이 따라가는 마우스 자리(발표 창 px)
        self._side_raw = {}                   # 261205-73(§6.8): {(path, page0): 받은 줄 그대로(빈 글 뺌)} — 읽기 번역 출처
        # 261205-73(§6.8): 띠 '본문 읽기' — 읽는 쪽·읽는 자리(표시 쪽 pt)·읽는 패널 줄. 읽기 대상 pres_read.PresReadTarget 이 넣는다
        self._read_page = None
        self._read_side = False               # 번역문으로 읽는 중 — 패널이 접혀 있어도 읽는 쪽 줄을 받아 패널 번역에 넣는다
        self._read_mark = None                # (page0, [QRectF 표시 쪽 pt])
        self._read_row = None                 # ((path, page0), 패널 줄 i)
        self._side_pick = None                # 261211-1(§6.8 '고른 줄부터'): ((path, page0), 패널 줄 i) — 누르거나 ↑↓ 로 고른 줄
        self._read_shown_cb = None           # 렌더 뒤 — 보이는 쪽이 바뀌었는지 읽기에 알린다
        self._tb_read = None
        # 261205-9(발표 SOT §3 휠): 보통 화면 쪽 맞춤과 같은 판정 — 한 칸 한 걸음·한 손짓 한 걸음
        from viewer.wheel_step import FitPageWheel
        self._wheel = FitPageWheel(lambda d: self._next() if d > 0 else self._prev())
        # 260905(발표 SOT §4.1): 좌우 2쪽 보기 · 맞쪽 — 상하 2분할과 **상호배타**.
        #   상하분할과 달리 사용자가 명시적으로 켜는 모드라 **설정에 저장**하고,
        #   켜져 있는 동안에는 상하분할 자동판정(_orient_split_default)을 건너뛴다.
        self._dual_mode = bool(dual_mode)
        self._facing = bool(facing)
        self._dual_rects = {}                 # {page0: (x, y, w, h)} — 매 렌더 갱신
        self._vis_cache = None                # (path, [보이는 page0…])
        # 260609-7: 파일 경계 50% 오버레이(다음/이전 파일 미리보기 → 재선택 시 전환)
        self._sibling_resolver = sibling_resolver
        # 261211-109(§10 '사진 모드'): 넘김 원천의 차례 전체(사진 모드만) — 왼쪽 패널이 앞뒤 사진·동영상을 보인다
        self._sibling_list = sibling_list
        # 261211-94(발표 SOT §6.9 '자동 넘김'): 간격마다 '다음' — PDF·사진 한 타이머(종전 사진만 앱 쪽 타이머)
        self._auto_s = self._clamp_auto(auto_s)
        self._video_next = bool(video_next)   # 261211-116(§6.4): 동영상 끝나면 차례대로 다음 파일(자동 넘김 간격과 따로)
        self._auto_timer = QTimer(self)
        self._auto_timer.timeout.connect(self._auto_tick)
        self._armed = 0                       # 0=없음, +1=다음 파일, -1=이전 파일
        self._armed_path = None
        # 260609-8/12: 상단 호버 띠(이동 버튼 + 페이지 편집 + 하이퍼링크)
        self._hyperlink_resolver = hyperlink_resolver
        self._bookmark_resolver = bookmark_resolver
        self._hl_buttons = []
        # 260905(발표 SOT §6): 상단 띠 높이 설정 삭제 — 띠는 내용에 맞춰 자동.
        #   종전 presentation_topbar_h 는 adjustSize() 뒤 최소 높이만 강제하는 값이었고
        #   호버 감지 영역(max(48, 창높이 10%))과도 무관해 실질 기능이 없었다.
        self._suppress_combo = False              # 페이지 콤보 시그널 가드
        self._autoshown_page = -1                 # D3: 자동표시한 페이지(중복 방지)
        self._autohide_timer = QTimer(self)       # D3: 링크 페이지 2초 후 자동 숨김
        self._autohide_timer.setSingleShot(True)
        self._autohide_timer.setInterval(2000)
        self._autohide_timer.timeout.connect(self._hide_topbar)
        # 260609-14: 크롭(D4)·숨김(D5)
        self._crop_resolver = crop_resolver
        self._hidden_resolver = hidden_resolver
        self._rotation_resolver = rotation_resolver
        # 260609-16(F3): 펜(드래그 그리기) — 사용자선 1~3
        self._pens = list(pens) if pens else list(DEFAULT_PENS)
        self._pen_active = max(0, min(len(self._pens) - 1, int(pen_active)))
        self._pen_keys = list(pen_keys) if pen_keys else list(DEFAULT_PEN_KEYS)
        self._rec_keys = list(rec_keys) if rec_keys else list(DEFAULT_REC_KEYS)
        self._strokes = {}            # {page0: [stroke]}, stroke={color,width,alpha,points}
        self._cur_stroke = None
        self._press_pos = None
        self._drag_moved = False
        # 260611-4: 본문과 동일한 3단계 선 종류(0=직선 1=하이라이트 2=자유곡선)
        #   line_mode 미지정 시 기존 pen_straight 로 폴백(True→직선, False→자유).
        self._line_mode = int(line_mode) % 3 if line_mode else (0 if pen_straight else 2)
        self._pen_straight = (self._line_mode == 0)   # 호환 유지(직선 여부)
        # 260609-20(I3): 도구 — 'pen'(그리기) / 'erase'(일부분 지우기)
        self._tool = "pen"
        ew = list(eraser_widths) if eraser_widths else [12, 30]
        self._eraser_widths = [int(x) for x in ew][:2] or [12, 30]
        self._erase_active = 0
        self._erase_width = self._eraser_widths[0]
        self._erasing = False
        self._highlight_alpha = int(highlight_alpha or 35)   # 260611-2: 공유 하이라이트 불투명도(%)
        self._apply_on_exit = False       # 260609-25(I4): 종료 시 본화면/PDF 적용 확인
        # 260611-19: 발표시간(프레젠테이션 타이머)
        from viewer.widgets.pres_timer import (PresTimerController, ToneEngine,
                                               merge_timer_cfg)
        self._timer_cfg = merge_timer_cfg(timer_cfg)
        self._timer_ctl = PresTimerController(self._timer_cfg)
        self._tone = ToneEngine()
        self._timer_qtimer = QTimer(self)
        self._timer_qtimer.setInterval(200)
        self._timer_qtimer.timeout.connect(self._timer_tick)
        self._timer_hidden = False        # 시계 숨기기(작동은 유지, 표시만 숨김)
        self._alarm_muted = False         # 전체 알람 끄기(설정 유지, 소리만 차단)
        # 시작 페이지가 숨김이면 보이는 페이지로 이동
        if self._is_hidden(self._page):
            vp = self._visible_step(self._page, +1)
            if vp is None:
                vp = self._visible_step(self._page, -1)
            if vp is not None:
                self._page = vp
        # 260611-26: 상하 2분할 기본값 = 페이지 방향(세로>가로)일 때만 ON.
        # 260905: 좌우 2쪽이 켜져 있으면 자동판정을 건너뛴다(§4.1 — 안 그러면 좌우 2쪽이 저 혼자 꺼진다).
        self._split_mode = False if self._dual_mode else self._orient_split_default()
        if split_mode is not None and not self._dual_mode:
            self._split_mode = bool(split_mode)      # 261205-31(§6.6): 이 파일 기억(앱이 켜져 있는 동안)
        # 260615-2: ⑦ 화면 채움(비율 변경) / ⑧ 표시 모니터 선택
        self._fill_screen = False           # True=비율 무시하고 화면 꽉 채움(늘림)
        self._target_screen = None          # 표시할 QScreen(None=기본/현재)
        # 261021-3(발표 SOT §6.1): 띠 맨 오른쪽 '본화면/다른 화면' — 기억한 값이면 다른 화면에서 연다
        self._other_screen = bool(other_screen)
        if self._other_screen and self._other_target() is not None:
            self._target_screen = self._other_target()

        # 260609-9: 부모가 있어도 독립 최상위 창이어야 showFullScreen 이 동작.
        #           (부모 위젯의 자식이면 전체화면이 뜨지 않음)
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setWindowTitle(tr('발표 — {name}').format(name=self._path.name))
        # 260609-10: 배경을 stylesheet 대신 팔레트로 — stylesheet 가 QMenu 까지
        #            전파되어 우클릭 메뉴가 검은 배경·검은 글씨로 안 보이던 문제 방지.
        self.setAutoFillBackground(True)
        _pal = self.palette()
        _pal.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self.setPalette(_pal)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._label = QLabel()
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setStyleSheet("background:#000;")
        # 260609-10: 라벨이 마우스 이벤트를 가로채면 창의 mouseMoveEvent 가 안 와
        #            포인터 자동숨김 복귀·상단 띠 표시가 동작하지 않음 → 클릭 통과.
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._label.setMouseTracking(True)
        lay.addWidget(self._label, 1)

        # 페이지 입력 안내(숫자 입력 중 표시)
        self._hint = QLabel(self)
        self._hint.setStyleSheet(
            "background:rgba(0,0,0,0.6);color:#fff;font-size:28px;"
            "padding:8px 16px;border-radius:8px;")
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._hint.hide()
        # 261025-3(발표 SOT §3.1): 마우스로 뒤로 갔을 때 왼쪽 가운데에 잠깐 '❮ 뒤로'
        self._back_hint = QLabel(tr("❮ 뒤로"), self)
        self._back_hint.setStyleSheet(self._hint.styleSheet())
        self._back_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._back_hint.hide()
        self._back_hint_timer = QTimer(self)
        self._back_hint_timer.setSingleShot(True)
        self._back_hint_timer.setInterval(BACK_HINT_MS)
        self._back_hint_timer.timeout.connect(self._back_hint.hide)
        # 261211-27·-28(§3.1): 숫자 조절 중 영역 보기 — None | 'back' | 'overlap'
        self._zone_preview = None
        self._ov_band_rect = None             # 렌더가 기록한 '지금 반쪽의 겹친 띠'(창 px)
        self._zone_prev_timer = QTimer(self)
        self._zone_prev_timer.setSingleShot(True)
        self._zone_prev_timer.setInterval(ZONE_PREVIEW_MS)
        self._zone_prev_timer.timeout.connect(self._clear_zone_preview)
        # 261107-37(§6.2): 단어장 뜻 풍선 — 창 안 위젯(녹화에 잡힌다, 사용자 결정), 마우스는 통과
        self._vocab_tip = QLabel(self)
        self._vocab_tip.setTextFormat(Qt.TextFormat.RichText)
        self._vocab_tip.setWordWrap(True)
        self._vocab_tip.setStyleSheet(
            "background:rgba(20,20,24,0.92);color:#fff;font-size:18px;"
            "padding:6px 10px;border:1px solid #888;border-radius:6px;")
        self._vocab_tip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._vocab_tip.hide()
        self._vocab_tip_timer = QTimer(self)
        self._vocab_tip_timer.setSingleShot(True)
        self._vocab_tip_timer.setInterval(VOCAB_TIP_DELAY_MS)
        self._vocab_tip_timer.timeout.connect(self._show_vocab_tip)

        from viewer.widgets.pres_cover import CoverControl
        self._covers = CoverControl(self)     # 261211-174(§6.11): 화면 숨기기·타이틀
        self._build_topbar()
        # 260609-16(F3): 그리기 오버레이(투명, 마우스 통과 → 창이 드래그 수신)
        #   z-순서: 라벨 < 그리기 오버레이 < 상단 띠 < 힌트
        self._draw_overlay = _DrawOverlay(self)
        self._draw_overlay.setGeometry(0, 0, max(1, self.width()), max(1, self.height()))
        self._draw_overlay.show()
        from viewer.widgets.pres_zoom import PresZoom
        self._zoom = PresZoom(self)           # 261211-209(§4.3): 일부분 확대 — 라벨 < 확대 겹 < 그리기 오버레이
        # 260609-24(I5): 좌측 슬라이드 썸네일 패널
        self._thumb_panel = _PresThumbPanel(self)
        self._thumb_panel.pageSelected.connect(self._on_thumb_panel_select)
        self._build_side_panel()              # 261205-9(§6.5): 우측 패널
        self._topbar.raise_()
        self._hint.raise_()
        self._back_hint.raise_()
        self._vocab_tip.raise_()
        self._watch_screens(True)             # 261025-3(§6.1): 모니터 꽂기·빼기
        # 260611-7: 툴바 버튼·썸네일 리스트가 키보드 포커스를 가져가면 방향키가
        #   페이지 이동 대신 위젯 탐색에 쓰여 '방향키 이동'이 안 먹힌다.
        #   → 버튼/리스트를 NoFocus 로 두어 창이 항상 방향키를 받게 함.
        self._apply_nav_focus()

    def _apply_nav_focus(self):
        from PyQt6.QtWidgets import QPushButton, QListWidget
        try:
            for w in self.findChildren(QPushButton):
                w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            for w in self.findChildren(QListWidget):
                w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        except Exception:
            pass

    def _on_thumb_panel_select(self, page0):
        self._go(int(page0))
        self.setFocus()                # 260611-7: 썸네일 클릭 후에도 방향키가 창으로

    def _on_thumb_panel_file(self, path: str) -> None:
        """261211-109(§10 '사진 모드'): 패널 칸을 눌렀다 — 그 파일로(손 넘김과 같이 자동 넘김 간격을 처음부터)."""
        if str(Path(path)) != str(Path(str(self._path))) and Path(path).exists():
            self._switch_file(path, to_end=False)        # 사진·동영상은 한 장 — 처음 쪽
            self._auto_restart()
        self.setFocus()

    # --- 260609-8/12/15: 상단 띠 ---
    def _build_topbar(self):
        from PyQt6.QtWidgets import (QPushButton, QHBoxLayout, QVBoxLayout,
                                     QComboBox)
        self._topbar = QWidget(self)
        self._topbar.setStyleSheet("QWidget#tb{background:rgba(20,20,24,0.88);}")
        self._topbar.setObjectName("tb")
        self._topbar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._topbar.setCursor(Qt.CursorShape.ArrowCursor)   # D1: 일반 포인터
        outer = QVBoxLayout(self._topbar)
        outer.setContentsMargins(12, 6, 12, 6)
        outer.setSpacing(4)

        nav_css = ("QPushButton{background:rgba(255,255,255,0.12);color:#fff;"
                   "border:none;border-radius:6px;padding:4px 14px;font-size:16px;"
                   "font-weight:bold;}QPushButton:hover{background:rgba(255,255,255,0.25);}")
        # 1행: [좌측 약간 띄움][❮ 콤보 ❯ (좌측정렬, 최대 1/3폭)]  …  [✕ 닫기(전체모드 종료)]
        row1 = QHBoxLayout(); row1.setSpacing(8)
        self._tb_row1 = row1                  # 261205-73(§6.8): 읽기 단추를 나중에 끼운다(set_read_button)
        self._tb_navwrap = QWidget()
        nh = QHBoxLayout(self._tb_navwrap)
        nh.setContentsMargins(0, 0, 0, 0); nh.setSpacing(6)
        # 261128-10(디자인 SOT §4.8): 띠 단추 글리프·이모지·PNG → 그린 아이콘. 띠는 늘 어두운 바탕이라 다크 꼴(dark=True)
        from viewer.widgets.icons import themed_icon as _ti, color_icon as _ci
        _NAV_PX = QSize(20, 20)
        self._tb_prev = QPushButton(_ti("chevron_left", True, 20, accent=True, dpr=2.0), ""); self._tb_prev.setStyleSheet(nav_css)
        self._tb_prev.setIconSize(_NAV_PX)
        self._tb_prev.clicked.connect(self._prev)
        self._tb_page = QComboBox()
        self._tb_page.setEditable(True)
        self._tb_page.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._tb_page.setMinimumWidth(160)
        _bf = self.font(); _bf.setPointSizeF(self.font().pointSizeF() * 1.5); _bf.setBold(True)
        self._tb_page.setFont(_bf)               # D3: 현재 페이지 1.5배
        self._tb_page.setStyleSheet(
            "QComboBox{background:rgba(255,255,255,0.14);color:#fff;border:none;"
            "border-radius:6px;padding:2px 8px;}"
            "QComboBox QAbstractItemView{background:#2b2b2e;color:#fff;"
            "selection-background-color:#1565c0;}")
        # H1·H2: 커스텀 입력창(중앙 클릭→풀다운, 좌/우 키→페이지 이동)
        self._tb_page.setLineEdit(_PageLineEdit(self))
        self._tb_page.activated.connect(self._on_page_combo_activated)
        self._tb_page.lineEdit().returnPressed.connect(self._on_page_combo_enter)
        # G5: 메뉴 2초 이탈 시 숨김
        self._combo_leave_timer = QTimer(self)
        self._combo_leave_timer.setSingleShot(True)
        self._combo_leave_timer.setInterval(2000)
        self._combo_leave_timer.timeout.connect(self._tb_page.hidePopup)
        self._tb_page.view().installEventFilter(self)
        self._tb_page.view().viewport().installEventFilter(self)
        self._tb_next = QPushButton(_ti("chevron_right", True, 20, accent=True, dpr=2.0), ""); self._tb_next.setStyleSheet(nav_css)
        self._tb_next.setIconSize(_NAV_PX)
        self._tb_next.clicked.connect(self._next)
        nh.addWidget(self._tb_prev); nh.addWidget(self._tb_page, 1); nh.addWidget(self._tb_next)
        row1.addSpacing(8)                       # 좌측에서 약간 띄움
        row1.addWidget(self._tb_navwrap)
        row1.addStretch(1)
        # 261211-174(§6.11): '화면 숨기기'(검은 화면) — 오른쪽에 '타이틀 ▾'(pres_title.attach 가 끼운다), 조금 띄우고 펜 색
        self._tb_hide = QPushButton(_ti("screen_off", True, 20, dpr=2.0), "")
        self._tb_hide.setObjectName("pres_hide_screen")
        self._tb_hide.setIconSize(_NAV_PX)
        self._tb_hide.setToolTip(tr("화면 숨기기 — 검은 화면. 아무 키나 누르거나 마우스를 누르면 원래 화면"))
        from viewer.widgets import key_hints
        key_hints.bind(self._tb_hide, fixed="Ctrl+0")
        self._tb_hide.setStyleSheet(nav_css)
        self._tb_hide.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_hide.clicked.connect(lambda: self._covers.show_black())
        row1.addWidget(self._tb_hide)
        _gap_h = QWidget(); _gap_h.setFixedWidth(16); row1.addWidget(_gap_h)
        # 260609-16(F3): 펜(선) 선택 버튼 3종
        self._tb_pen_btns = []
        for i in range(len(self._pens)):
            pb = QPushButton(str(i + 1))
            pb.setFixedWidth(34)
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.clicked.connect(lambda _=False, k=i: self._set_pen(k))
            row1.addWidget(pb)
            self._tb_pen_btns.append(pb)
        # 260611-4: 선 종류 3단계 순환 버튼(직선 ─ / 하이라이트 ▬ / 자유 〜) — 본문과 동일
        self._tb_mode = QPushButton(self._MODE_GLYPH[self._line_mode])
        self._tb_mode.setFixedWidth(40)
        self._tb_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_mode.clicked.connect(self._cycle_line_mode)
        row1.addWidget(self._tb_mode)
        self._update_mode_button()
        # 260609-20(I3): 일부분 지우기(얇게/두껍게) — 전체 청소 버튼 왼쪽
        self._tb_erasers = []
        for ei, ew in enumerate(self._eraser_widths):
            eb = QPushButton()
            # 260611-2: 본문과 동일 디자인 아이콘(얇게/두껍게)
            # 261116-10(디자인 SOT §4.5): PNG(테 어두운 회색 고정 — 어두운 띠에서 테가 사라짐) → 그림, 띠는 늘 어두워 다크 꼴
            from viewer.widgets.icons import color_icon as _cix
            eb.setIcon(_cix("eraser_thick" if ei else "eraser_thin", dark=True))
            eb.setCheckable(True); eb.setFixedWidth(38)
            eb.setToolTip(tr('일부분 지우기 ({v}, 굵기 {ew})').format(v=tr('얇게') if ei == 0 else tr('두껍게'), ew=ew))
            eb.setCursor(Qt.CursorShape.PointingHandCursor)
            eb.clicked.connect(lambda _=False, k=ei: self._set_eraser(k))
            row1.addWidget(eb)
            self._tb_erasers.append(eb)
        # 260609-18(G4): 전체 청소 버튼 — 지우개 아이콘
        self._tb_erase = QPushButton()
        from viewer.widgets.icons import color_icon as _cix   # 260908-4: 본문 지우개와 한 벌 — 261116-10 그림 `eraser_page`(§4.5)
        self._tb_erase.setIcon(_cix("eraser_page", dark=True))
        self._tb_erase.setFixedWidth(38)
        self._tb_erase.setToolTip(tr("청소 — 현재 페이지의 선 모두 지우기"))
        self._tb_erase.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.12);border:none;border-radius:6px;"
            "padding:4px;}QPushButton:hover{background:rgba(255,255,255,0.25);}")
        self._tb_erase.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_erase.clicked.connect(self._clear_drawings)
        row1.addWidget(self._tb_erase)
        self._update_tool_buttons()
        # 260609-25(I4)·261205-3: '선 남김'(종전 '본화면 적용') — 261211-30(§6.9) 부터 띠 단추가 아니라 톱니 메뉴의 체크
        # 260611-85/86: '링크실행' — 페이지의 사진·동영상 링크를 전체화면으로 순서대로
        #   (미디어 링크 없는 페이지에선 비활성). 261211-40(§6.1, 사용자 지시): '단어장' 왼쪽으로, 글자는 띠 글 단추 한 크기
        self._tb_linkplay = QPushButton(tr("링크실행"))
        self._tb_linkplay.setObjectName("pres_linkplay")
        # 261205-3(디자인 SOT §2.25 R2): 그림 + 글 — 링크 그림 `link`(다크 꼴, 띠는 늘 어두운 바탕)
        self._tb_linkplay.setIcon(_ti("link", True, 18, dpr=2.0)); self._tb_linkplay.setIconSize(QSize(18, 18))
        self._tb_linkplay.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.12);color:#fff;border:none;"
            "border-radius:6px;padding:4px 10px;" + TB_TEXT_CSS + "}"
            "QPushButton:hover{background:rgba(255,255,255,0.25);}"
            "QPushButton:disabled{color:#777;background:rgba(255,255,255,0.05);}")
        self._tb_linkplay.setToolTip(tr("이 페이지의 사진·동영상 링크를 전체화면으로 보기 "
                                     "(클릭마다 다음 링크)"))
        self._tb_linkplay.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_linkplay.setEnabled(False)
        self._tb_linkplay.clicked.connect(lambda: self.linkPlayRequested.emit())
        row1.addWidget(self._tb_linkplay)
        # 261107-37(§6.2, 사용자 결정): '단어장' — 켜면 단어장 단어 밑줄·뜻 풍선(기본 꺼짐, 기억)
        self._tb_vocab = QPushButton(tr("단어장"))
        self._tb_vocab.setObjectName("pres_vocab")
        # 261205-3(디자인 SOT §2.25 R2): 그림 + 짧은 글 — 리본 단어장과 같은 `vocab`, 띠는 늘 어두운 바탕이라 다크 꼴(옆 시계·모니터와 같이)
        self._tb_vocab.setIcon(_ti("vocab", True, 18, dpr=2.0)); self._tb_vocab.setIconSize(QSize(18, 18))
        self._tb_vocab.setCheckable(True); self._tb_vocab.setChecked(self._vocab_on)
        self._paint_toggle(self._tb_vocab, self._vocab_on)
        self._tb_vocab.setToolTip(tr("켜면 이 쪽의 단어장 단어에 밑줄을 긋고, 단어 위에 마우스를 올리면 뜻을 풍선으로 보입니다."))
        self._tb_vocab.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_vocab.toggled.connect(self.set_vocab)
        row1.addWidget(self._tb_vocab)
        # 261205-9(§6.5, 사용자 지시): '우측 패널' — 켜면 오른쪽 끝에서 번역·텍스트·단어장 패널(기본 꺼짐, 기억)
        self._tb_side = QPushButton(tr("우측 패널"))
        self._tb_side.setObjectName("pres_side_toggle")
        self._tb_side.setIcon(_ti("file", True, 18, dpr=2.0)); self._tb_side.setIconSize(QSize(18, 18))
        self._tb_side.setCheckable(True); self._tb_side.setChecked(self._side_on)
        self._paint_toggle(self._tb_side, self._side_on)
        self._tb_side.setToolTip(tr("켜면 마우스를 화면 오른쪽 끝으로 가져갈 때 번역·텍스트·단어장 패널이 펼쳐집니다. "
                                    "패널 글을 누르면 발표 화면이 그 자리로 갑니다."))
        self._tb_side.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_side.toggled.connect(self.set_side_panel)
        self._tb_side.setVisible(self._side_available())
        row1.addWidget(self._tb_side)
        # 261205-33(§6.7)·261211-29: 띠 '바탕색' 단추 → 261211-40(§6.9, 사용자 지시 '바탕색 버튼 삭제'): 톱니 메뉴 맨 위 '바탕색 설정'
        #   (`_build_settings_menu`). 값·기억·다시 그리기는 그대로 `set_page_color`.
        self._tb_pcolor = None
        # 260611-22: 좌측 버튼과 구분되게 약간 띄움
        _gap_t = QWidget(); _gap_t.setFixedWidth(16); row1.addWidget(_gap_t)
        # 260611-19/20: 발표시간 표시 토글(시계 아이콘).
        #   눌림(체크) 시 배경을 붉은색으로 명확히 표시.
        self._tb_timer = QPushButton()
        self._tb_timer.setCheckable(True)
        self._tb_timer.setToolTip(tr("발표시간 표시 (켜면 준비내용 → 다음 페이지에서 시간 시작)"))
        self._tb_timer.setIcon(_ti("timer", True, 20, dpr=2.0)); self._tb_timer.setIconSize(_NAV_PX)   # 종전 icon_pres_timer.png
        timer_css = (nav_css
                     + "QPushButton:checked{background:rgba(220,40,40,0.95);}"
                       "QPushButton:checked:hover{background:rgba(235,60,60,1.0);}")
        self._tb_timer.setStyleSheet(timer_css)
        self._tb_timer.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_timer.toggled.connect(self._on_timer_toggle)
        row1.addWidget(self._tb_timer)
        # 260611-22: 시계 중지 버튼 — 시계 오른쪽. 누르면 멈춤(토글), 중지 중 0.5초 적색 블링크.
        self._tb_timer_stop = QPushButton(_ti("pause", True, 20, dpr=2.0), "")
        self._tb_timer_stop.setIconSize(_NAV_PX)
        self._tb_timer_stop.setCheckable(True)
        self._tb_timer_stop.setToolTip(tr("시계 중지/재개"))
        self._tb_timer_stop_css = nav_css
        self._tb_timer_stop.setStyleSheet(self._tb_timer_stop_css)
        self._tb_timer_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_timer_stop.toggled.connect(self._on_timer_stop_toggle)
        row1.addWidget(self._tb_timer_stop)
        # 중지 블링크 타이머(0.5초)
        self._stop_blink_on = False
        self._stop_blink_timer = QTimer(self)
        self._stop_blink_timer.setInterval(500)
        self._stop_blink_timer.timeout.connect(self._toggle_stop_blink)
        # 260609-18(G6): 선/지우기 ↔ 녹화 버튼 사이 간격
        _gap = QWidget(); _gap.setFixedWidth(18); row1.addWidget(_gap)
        # 260609-17(F4): 녹화/일시정지/중지 (✕ 왼쪽)
        rec_css = ("QPushButton{background:rgba(255,255,255,0.12);color:#fff;border:none;"
                   "border-radius:6px;padding:4px 10px;font-size:15px;font-weight:bold;}"
                   "QPushButton:hover{background:rgba(255,255,255,0.25);}"
                   "QPushButton:disabled{color:#777;}")
        # 260628(발표 SOT §9.0): **2버튼**(녹화/정지 토글 + 중단). 종전 3버튼(●/‖/■)은
        #   '지금 무엇을 누르는지'가 헷갈렸다 → 토글 버튼이 **다음 동작**을 보여준다.
        # 260628: 녹화 경과시간 — 상단 띠의 녹화 버튼 **왼쪽**(사용자 지정 위치).
        #   ※ 상단 띠는 발표 창의 일부라 **띠가 보이는 동안에는 녹화물에도 찍힌다**
        #     (표시등과 달리 캡처 제외 대상이 아님). 띠는 평소 자동으로 숨는다.
        self._tb_rectime = QLabel("")
        self._tb_rectime.setStyleSheet(
            "QLabel{color:#ff8a8a;font-size:14px;font-weight:bold;padding:0 6px;}")
        self._tb_rectime.setVisible(False)
        row1.addWidget(self._tb_rectime)
        self._tb_rec = QPushButton(); self._tb_rec.setStyleSheet(rec_css)     # 그림(●/‖)은 set_recording_state
        self._tb_rec.setIconSize(QSize(18, 18))
        self._tb_rec.setToolTip(tr("녹화 시작"))     # 상태에 따라 set_recording_state 가 갱신
        self._tb_rec.clicked.connect(self._on_rec_toggle_clicked)
        self._tb_recstop = QPushButton(_ci("stop", True, 18), ""); self._tb_recstop.setStyleSheet(rec_css)
        self._tb_recstop.setIconSize(QSize(18, 18))
        self._tb_recstop.setToolTip(tr('녹화 중단 · 저장{rec_key_hint}').format(rec_key_hint=self._rec_key_hint(1)))
        self._tb_recstop.clicked.connect(self.recordStopRequested)
        for b in (self._tb_rec, self._tb_recstop):
            row1.addWidget(b)
        # 녹화 중 테두리 깜박임 + 표시등 깜박임 공용 타이머
        self._rec_blink = QTimer(self)
        self._rec_blink.setInterval(600)
        self._rec_blink.timeout.connect(self._on_rec_blink)
        self._rec_dot = None
        self._rec_on = False          # 녹화 중(일시정지 아님)
        self._rec_paused = False
        # 260628: 경과시간(초). 일시정지 중에는 증가하지 않고, 녹화가 끝나면 0 으로 리셋.
        self._rec_secs = 0
        self._rec_clock = QTimer(self)
        self._rec_clock.setInterval(1000)
        self._rec_clock.timeout.connect(self._on_rec_tick)
        self.set_recording_state(False, False)
        # 260611-86: 가운데 정렬 — 페이지 이동(좌)·닫기(우) 제외하고 중앙 그룹을 중앙에
        row1.addStretch(1)
        # 260609-19(H4): 녹화 버튼 ↔ ✕ 사이 간격
        _gap2 = QWidget(); _gap2.setFixedWidth(18); row1.addWidget(_gap2)
        # 261211-30(§6.9): 닫기 바로 왼쪽 톱니(설정) — 선 남김 체크 + 보기 묶음(우클릭과 한 함수)
        self._tb_gear = QPushButton(_ti("gear", True, 20, dpr=2.0), "")
        self._tb_gear.setObjectName("pres_settings")
        self._tb_gear.setIconSize(_NAV_PX)
        self._tb_gear.setToolTip(tr("설정"))
        self._tb_gear.setStyleSheet(nav_css)
        self._tb_gear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_gear.clicked.connect(self._open_settings_menu)
        row1.addWidget(self._tb_gear)
        self._tb_close = QPushButton(_ti("close", True, 20, dpr=2.0), "")
        self._tb_close.setIconSize(_NAV_PX)
        self._tb_close.setToolTip(tr("전체화면 보기 종료"))
        self._tb_close.setStyleSheet(nav_css)
        self._tb_close.clicked.connect(self.close)   # D2: 전체모드 종료
        row1.addWidget(self._tb_close)
        # 261021-3(발표 SOT §6.1, 사용자 지시): 맨 오른쪽 — 발표 창을 본화면(뷰어가 있는 모니터) ↔ 화면2로(261024-3: 글은 갈 곳)
        self._tb_screen = QPushButton()
        self._tb_screen.setStyleSheet(nav_css + "QPushButton:disabled{color:#777;background:rgba(255,255,255,0.05);}")
        self._tb_screen.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tb_screen.clicked.connect(lambda: self.set_other_screen(not self._other_screen))
        row1.addWidget(self._tb_screen)
        self._update_screen_button()
        outer.addLayout(row1)
        self._update_pen_buttons()

        # 2행+: 하이퍼링크(우측 정렬, 줄바꿈) — D5
        self._tb_hl_box = QVBoxLayout(); self._tb_hl_box.setSpacing(4)
        outer.addLayout(self._tb_hl_box)
        self._tb_page_items = []        # 콤보 인덱스 → page0(숨김 제외)
        self._topbar.hide()

    def _on_rec_toggle_clicked(self):
        """260628(§9.0): 한 버튼이 상태에 따라 시작/재개 ↔ 일시정지를 보낸다."""
        if self._rec_on and not self._rec_paused:
            self.recordPauseRequested.emit()
        else:
            self.recordToggleRequested.emit()

    def _rec_btn_css(self, *, recording: bool, border: str) -> str:
        """녹화 토글 버튼 스타일. recording=True 면 '정지(‖)' 모습(테두리 깜박임 대상)."""
        bg = "rgba(190,30,30,0.95)" if recording else "rgba(110,16,16,0.95)"  # 암적색(대기)
        return ("QPushButton{background:%s;color:#fff;border:2px solid %s;border-radius:6px;"
                "padding:2px 8px;font-size:15px;font-weight:bold;}"
                "QPushButton:disabled{color:#888;background:rgba(255,255,255,0.06);"
                "border:2px solid transparent;}" % (bg, border))

    @staticmethod
    def _key_hint(seq: str) -> str:
        """260628: 단축키 문자열 → 툴팁 접미(' (Ctrl+R)'). 미설정이면 빈 문자열.

        ★ 하드코딩하지 않는다 — 녹화 키는 설정 `recording_keys`, 펜 키는 `pen_keys` 로
        바뀔 수 있으므로 **실제 설정값**을 표시해야 안내가 어긋나지 않는다."""
        if not seq:
            return ""
        try:
            txt = QKeySequence(seq).toString(QKeySequence.SequenceFormat.NativeText)
        except Exception:
            txt = str(seq)
        return f"  ({txt})" if txt else ""

    def _rec_key_hint(self, idx: int) -> str:
        rk = getattr(self, "_rec_keys", None) or []
        return self._key_hint(rk[idx]) if len(rk) > idx else ""

    def _on_rec_tick(self):
        """260628: 녹화 경과시간 1초 증가 + 라벨 갱신(일시정지 중에는 타이머가 멈춘다)."""
        self._rec_secs += 1
        self._update_rec_time_label()

    def _update_rec_time_label(self):
        lab = getattr(self, "_tb_rectime", None)
        if lab is None:
            return
        t = int(getattr(self, "_rec_secs", 0))
        h, rem = divmod(t, 3600)
        m, sec = divmod(rem, 60)
        lab.setText(f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}")

    def _on_rec_blink(self):
        """녹화 중: 버튼 테두리를 밝은 붉은색으로 깜박이고, 표시등도 함께 깜박인다."""
        self._blink_on = not getattr(self, "_blink_on", False)
        b = "#ff5a5a" if self._blink_on else "rgba(255,90,90,0.15)"
        try:
            self._tb_rec.setStyleSheet(self._rec_btn_css(recording=True, border=b))
        except Exception:
            pass
        d = getattr(self, "_rec_dot", None)
        if d is not None and d.isVisible():
            d.blink()

    def set_recording_state(self, recording: bool, paused: bool, dead: bool = False):
        """260609-17(F4) / 260628(§9.0 재작성): **2버튼** 상태 + 캡처 제외 표시등.

        - 녹화 중  : 토글 = `‖`(정지) + 밝은 붉은 테두리 깜박임, 표시등 = 붉은 점 깜박임
        - 일시정지 : 토글 = `●`(암적색 원형, 재개), 표시등 = 어두운 붉은 점(고정)
        - 대기     : 토글 = `●`(암적색 원형, 시작), 표시등 숨김, 중단 버튼 비활성
        - dead     : 녹화가 예기치 않게 끊김(B6) — 표시등을 **경고색**으로(전체화면에서는
          상태바가 안 보이므로 이 표시가 유일한 통지 수단)."""
        rec = getattr(self, "_tb_rec", None)
        if rec is None:
            return
        self._rec_on = bool(recording)
        self._rec_paused = bool(paused)
        active = recording and not paused

        # ----- 경과시간(상단 띠) -----
        if active:
            self._tb_rectime.setVisible(True)
            self._update_rec_time_label()
            if not self._rec_clock.isActive():
                self._rec_clock.start()
        else:
            self._rec_clock.stop()
            if recording:                          # 일시정지: 시간 유지·계속 표시
                self._tb_rectime.setVisible(True)
                self._update_rec_time_label()
            else:                                  # 녹화 종료(또는 대기) → 리셋·숨김
                self._rec_secs = 0
                self._tb_rectime.setVisible(False)

        if active:
            from viewer.widgets.icons import color_icon
            self._tb_rec.setIcon(color_icon("rec_pause", True, 18)); self._tb_rec.setProperty("recState", "pause")
            self._tb_rec.setToolTip(tr('일시정지{rec_key_hint}').format(rec_key_hint=self._rec_key_hint(0)))
            self._tb_rec.setEnabled(True)
            self._tb_recstop.setEnabled(True)
            self._tb_recstop.setToolTip(tr('녹화 중단 · 저장{rec_key_hint}').format(rec_key_hint=self._rec_key_hint(1)))
            self._blink_on = True
            self._tb_rec.setStyleSheet(self._rec_btn_css(recording=True, border="#ff5a5a"))
            if not self._rec_blink.isActive():
                self._rec_blink.start()
        else:
            from viewer.widgets.icons import color_icon
            self._tb_rec.setIcon(color_icon("rec", True, 18)); self._tb_rec.setProperty("recState", "rec")
            self._tb_rec.setToolTip((tr("재개") if recording else tr("녹화 시작"))
                                    + self._rec_key_hint(0))
            self._tb_rec.setEnabled(True)
            self._tb_recstop.setEnabled(bool(recording))
            self._tb_rec.setStyleSheet(
                self._rec_btn_css(recording=False, border="rgba(255,255,255,0.25)"))
            if self._rec_blink.isActive() and not dead:
                self._rec_blink.stop()

        # ----- 표시등(캡처 제외) -----
        want = "rec" if active else ("paused" if recording else ("dead" if dead else None))
        if want is None:
            d = getattr(self, "_rec_dot", None)
            if d is not None:
                d.hide()
            return
        if getattr(self, "_rec_dot", None) is None:
            self._rec_dot = _RecDot(self)
        self._rec_dot.show_for(self, want)      # 실패(구 Windows)하면 스스로 숨는다
        if want == "dead" and not self._rec_blink.isActive():
            self._rec_blink.start()             # 경고는 깜박여서 눈에 띄게

    def eventFilter(self, obj, ev):
        try:
            t = ev.type()
            # G5: 풀다운에서 마우스가 벗어나면 2초 후 숨김(다시 들어오면 취소)
            view = self._tb_page.view()
            if obj in (view, view.viewport()):
                if t == QEvent.Type.Leave:
                    self._combo_leave_timer.start()
                elif t in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                    self._combo_leave_timer.stop()
        except Exception:
            pass
        return super().eventFilter(obj, ev)

    def _populate_page_combo(self):
        cb = self._tb_page
        cb.blockSignals(True)
        cb.clear()
        self._tb_page_items = []
        bm = {}
        if self._bookmark_resolver:
            try:
                for pg, title in (self._bookmark_resolver(str(self._path)) or []):
                    bm.setdefault(int(pg), str(title))
            except Exception:
                bm = {}
        n = self._doc.page_count
        width = len(str(n))
        for p in range(n):
            if self._is_hidden(p):           # D4: 숨김 페이지는 풀다운에서 제외
                continue
            num = str(p + 1).rjust(width)
            label = f"{num}  {bm[p]}" if p in bm else num
            cb.addItem(label)
            self._tb_page_items.append(p)
        cb.blockSignals(False)
        self._combo_page_count = n            # 재생성 판단용

    def _update_topbar(self):
        # 페이지 콤보(파일/숨김 변경 시 재생성) + 현재 선택
        if (self._tb_page.count() == 0
                or getattr(self, "_combo_page_count", -1) != self._doc.page_count):
            self._populate_page_combo()
        self._suppress_combo = True
        try:
            idx = self._tb_page_items.index(self._page)
        except ValueError:
            idx = min(range(len(self._tb_page_items)),
                      key=lambda i: abs(self._tb_page_items[i] - self._page)) \
                if self._tb_page_items else 0
        self._tb_page.setCurrentIndex(idx)
        self._suppress_combo = False

        # 하이퍼링크 버튼 — 우측 정렬·줄바꿈(D5)
        from PyQt6.QtWidgets import QPushButton, QHBoxLayout, QWidget as _QW
        while self._tb_hl_box.count():
            it = self._tb_hl_box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._hl_buttons = []
        links = []
        if self._hyperlink_resolver:
            try:
                links = self._hyperlink_resolver(str(self._path), self._page) or []
            except Exception:
                links = []
        # 260611-86: '링크실행' 버튼은 페이지에 사진·동영상 링크가 있을 때만 활성화
        try:
            from viewer.widgets.media_overlay import IMAGE_EXT, VIDEO_EXT
            media = IMAGE_EXT | VIDEO_EXT
            has_media = any(ln.get("kind") == "file"
                            and Path(str(ln.get("target", ""))).suffix.lower() in media
                            for ln in links)
            if hasattr(self, "_tb_linkplay"):
                self._tb_linkplay.setEnabled(has_media)
        except Exception:
            pass
        if not links:
            return
        avail = max(120, self.width() - 40)
        spacing = 6
        rows = [[]]; cur_w = 0
        for ln in links:
            from viewer.widgets.main_view import _hyperlink_qicon
            # 260611-107: 사진/영상/유튜브/파일/링크 아이콘 — 261205-3(디자인 SOT §2.25 R2): 글 앞 이모지 → 그림(본문 링크 단추와 같은 함수)
            b = QPushButton(str(ln.get('name') or tr("링크")))
            b.setIcon(_hyperlink_qicon(ln))
            b.setStyleSheet(
                "QPushButton{background:rgba(21,101,192,0.95);color:#fff;border:none;"
                "border-radius:6px;padding:4px 12px;font-weight:bold;}"
                "QPushButton:hover{background:rgba(25,118,210,1.0);}")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, l=ln: self.hyperlinkActivated.emit(l))
            b.adjustSize()
            bw = b.sizeHint().width()
            if rows[-1] and cur_w + spacing + bw > avail:
                rows.append([]); cur_w = 0
            rows[-1].append(b); cur_w += (spacing if cur_w else 0) + bw
            self._hl_buttons.append(b)
        for row in rows:
            rw = _QW(); hl = QHBoxLayout(rw)
            hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(spacing)
            hl.addStretch(1)                 # 260611-86: 중앙 정렬(양쪽 stretch)
            for b in row:
                b.setParent(rw); hl.addWidget(b)
            hl.addStretch(1)
            self._tb_hl_box.addWidget(rw)

    def _on_page_combo_activated(self, idx):
        if self._suppress_combo:
            return
        if 0 <= idx < len(self._tb_page_items):
            self._go(self._tb_page_items[idx])

    def _on_page_combo_enter(self):
        cur = self._tb_page.currentText().strip()
        txt = cur.split()[0] if cur else ""
        try:
            self._go(int(txt) - 1)
        except Exception:
            pass

    def _page_has_links(self) -> bool:
        if not self._hyperlink_resolver:
            return False
        try:
            return bool(self._hyperlink_resolver(str(self._path), self._page))
        except Exception:
            return False

    def _maybe_autoshow_topbar(self):
        """260609-15(D3): 하이퍼링크 페이지는 처음 2초간 띠 표시 후 자동 숨김."""
        tb = getattr(self, "_topbar", None)
        if tb is None:
            return
        if self._page != self._autoshown_page and self._page_has_links():
            self._autoshown_page = self._page
            self._show_topbar(auto=True)

    def _position_topbar(self):
        tb = getattr(self, "_topbar", None)
        if tb is None:
            return
        # D4: 페이지 이동 콤보 그룹 최대 폭 = 전체 폭의 1/3
        nw = getattr(self, "_tb_navwrap", None)
        if nw is not None:
            nw.setMaximumWidth(max(160, self.width() // 3))
        self._fit_topbar()
        tb.setFixedWidth(self.width())
        tb.move(0, 0)
        tb.adjustSize()
        # 260905(§6): 높이는 내용이 정한다 — 설정 항목(presentation_topbar_h)은 삭제됐다.
        if tb.height() < TOPBAR_MIN_H:
            tb.setFixedHeight(TOPBAR_MIN_H)
            tb.setFixedWidth(self.width())

    def _fit_topbar(self) -> None:
        """261211-174(§6 '좁은 화면'): 첫 줄이 창 폭에 안 들어가면 글 단추를 그림만으로(이름은 툴팁) — 1080p 125% 배율(1536px)에서
        단추가 서로 겹쳤다. 다시 넓어지면 글로."""
        btns = [b for b in (self._tb_linkplay, self._tb_vocab, self._tb_side, getattr(self, "_tb_title", None), getattr(self, "_tb_read", None))
                if b is not None]

        def put(full):
            for b in btns:
                if isinstance(b, QToolButton):             # 글은 그대로 두고 보이기만 — 본문 읽기는 재생 구간이 바뀌면 글을 고친다
                    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if full else Qt.ToolButtonStyle.ToolButtonIconOnly)
                else:
                    if b.text():
                        b.setProperty("fullText", b.text())
                    b.setText(b.property("fullText") if full else "")
        put(True)
        if self._tb_row1.minimumSize().width() + 24 > self.width():    # 24 = 띠 좌우 여백
            put(False)

    def _show_topbar(self, auto: bool = False):
        tb = getattr(self, "_topbar", None)
        if tb is None:
            return
        self._update_topbar()
        self._position_topbar()
        tb.show()
        tb.raise_()
        # D3: 자동표시는 2초 후 숨김 / 호버 표시는 타이머 정지(머무름)
        if auto:
            self._autohide_timer.start()
        else:
            self._autohide_timer.stop()

    def _hide_topbar(self):
        tb = getattr(self, "_topbar", None)
        if tb is not None and tb.isVisible():
            tb.hide()

    # --- 표시 ---
    def _move_to_target_screen(self):
        """260615-2: ⑧ 선택한 모니터로 창을 옮긴 뒤 전체화면(없으면 현재 화면)."""
        scr = self._target_screen
        if scr is None:
            return
        try:
            self.setScreen(scr)
            self.setGeometry(scr.geometry())   # 전체화면 전 그 모니터로 이동
        except Exception:
            pass

    def set_target_screen(self, scr):
        """260615-2: 표시 모니터 변경 → 즉시 그 모니터로 전체화면 재표시."""
        self._target_screen = scr
        self.showNormal()
        self._move_to_target_screen()
        self.setWindowState(Qt.WindowState.WindowFullScreen)
        self.showFullScreen()
        self.raise_(); self.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._position_topbar(); self._render()

    # --- 261021-3(발표 SOT §6.1): 본화면 / 다른 화면 ---
    def _home_screen(self):
        """본화면 = 뷰어(메인 창)가 있는 모니터. 부모가 없으면 기본 모니터."""
        from PyQt6.QtWidgets import QApplication
        p = self.parent()
        try:
            scr = p.window().screen() if p is not None else None
        except Exception:
            scr = None
        return scr or QApplication.primaryScreen()

    def _other_target(self):
        """다른 화면 = 본화면이 아닌 **첫 모니터**(사용자 결정). 모니터가 하나면 None."""
        from PyQt6.QtWidgets import QApplication
        home = self._home_screen()
        return next((s for s in QApplication.screens() if s is not home), None)

    def set_other_screen(self, on: bool, emit: bool = True) -> None:
        """발표 창을 다른 화면(참)/본화면(거짓)으로 옮기고 기억한다(`otherScreenChanged`). 다른 모니터가 없으면 그대로."""
        other = self._other_target()
        if other is None:
            self._update_screen_button()
            return
        self._other_screen = bool(on)
        self.set_target_screen(other if self._other_screen else self._home_screen())
        self._update_screen_button()
        if emit:
            self.otherScreenChanged.emit(self._other_screen)

    @staticmethod
    def _screen_desc(scr) -> str:
        """풍선 도움말용 모니터 이름·해상도(예: `\\\\.\\DISPLAY2 · 1920×1080`)."""
        try:
            g = scr.geometry()
            return "%s · %d×%d" % (scr.name(), g.width(), g.height())
        except Exception:
            return ""

    def _update_screen_button(self) -> None:
        """261024-3(발표 SOT §6.1, 사용자 결정): 글은 **누르면 갈 곳** — 본화면이면 '화면2로', 화면2면 '본화면으로'."""
        b = getattr(self, "_tb_screen", None)
        if b is None:
            return
        other = self._other_target()
        on_other = self._other_screen and other is not None
        # 261025-3(§6.1, 사용자 결정): 모니터가 2대 이상일 때만 보인다 — 옮길 곳이 없으면 숨긴다
        b.setVisible(other is not None)
        if other is None:
            return
        from viewer.widgets.icons import themed_icon
        b.setText(tr("본화면으로") if on_other else tr("화면2로"))
        b.setIcon(themed_icon("monitor", True, dpr=2.0))          # 261128-10(디자인 SOT §4.8): 종전 글자 앞 🖥
        if on_other:
            b.setToolTip(tr("발표 창을 뷰어가 있는 모니터로 되돌립니다 — {desc}").format(desc=self._screen_desc(self._home_screen())))
        else:
            b.setToolTip(tr("발표 창을 다른 모니터로 옮깁니다 — {desc}").format(desc=self._screen_desc(other)))

    def _watch_screens(self, on: bool) -> None:
        """261025-3(§6.1): 모니터 꽂기·빼기(`screenAdded`·`screenRemoved`)를 받거나 끊는다."""
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None or bool(on) == getattr(self, "_screens_watched", False):
            return
        for sig in (app.screenAdded, app.screenRemoved):
            try:
                (sig.connect if on else sig.disconnect)(self._on_screens_changed)
            except (TypeError, RuntimeError):
                pass
        self._screens_watched = bool(on)

    def _on_screens_changed(self, *_):
        # 빠지는 모니터는 신호 때 아직 목록에 남아 있을 수 있어 한 박자 뒤에 맞춘다
        QTimer.singleShot(0, self._apply_screens_changed)

    def _apply_screens_changed(self) -> None:
        """261025-3(§6.1): 단추를 다시 맞추고, 창이 있던 모니터가 빠졌으면 본화면(또는 화면2)으로 다시 연다.

        기억(`_other_screen`)은 바꾸지 않는다 — 빼는 것은 사용자의 선택이 아니다. 다시 꽂으면 기억대로 화면2로 간다.
        """
        from PyQt6.QtWidgets import QApplication
        if not getattr(self, "_screens_watched", False):
            return
        screens = QApplication.screens()
        tgt = self._target_screen
        other = self._other_target()
        want = None
        if tgt is not None and not any(s is tgt for s in screens):
            want = other if (self._other_screen and other is not None) else self._home_screen()
        elif self._other_screen and other is not None and (tgt is None or tgt is self._home_screen()):
            want = other
        if want is not None and self.isVisible():
            self.set_target_screen(want)
        elif want is not None:
            self._target_screen = want
        self._update_screen_button()

    def show_presentation(self):
        # 260609-9: 최상위 창으로 전체화면 표시 + 포커스(키 입력 수신)
        self._move_to_target_screen()           # 260615-2: ⑧ 지정 모니터로
        self._auto_restart()                    # 261211-94(§6.9): 자동 넘김
        self.setWindowState(Qt.WindowState.WindowFullScreen)
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._position_topbar()
        self._render()
        self._apply_pointer()
        self._ptr_timer.start()
        if getattr(self, "_photo", False):
            # 261211-113(§6.4, V3): 동영상 조절 바를 처음부터 — 마우스를 움직이기 전 누른 I·O 도 구간이 되게(종전 첫 이동 때 만듦)
            from viewer.widgets.pres_video_bar import bar_for
            bar_for(self)

    # --- 260609-5: 포인터 ---
    def _make_pointer_cursor(self, preset) -> QCursor:
        return pointer_cursor(preset)

    def _apply_pointer(self):
        self._ptr_hidden = False
        try:
            preset = self._pointers[self._ptr_active]
        except Exception:
            preset = DEFAULT_POINTERS[0]
        self.setCursor(self._make_pointer_cursor(preset))

    def _hide_pointer(self):
        self._ptr_hidden = True
        self.setCursor(Qt.CursorShape.BlankCursor)

    def set_pointers(self, pointers, active: int = None):
        """앱이 설정 변경 후 호출 — 프리셋/활성 갱신·즉시 반영."""
        if pointers:
            self._pointers = list(pointers)
        if active is not None:
            self._ptr_active = max(0, min(len(self._pointers) - 1, int(active)))
        self._apply_pointer()
        self._ptr_timer.start()

    def _page_points(self, page=None):
        p = self._page if page is None else int(page)
        try:
            pg = self._doc.doc.load_page(p)
            r = pg.rect
            w, h = float(r.width), float(r.height)
            if self._rotation(p) in (90, 270):   # 260609-15(A1): 회전 시 폭/높이 스왑
                w, h = h, w
            return w, h
        except Exception:
            return 595.0, 842.0     # A4 fallback

    def _crop_points(self, page=None):
        """260905(§4.2.2): 크롭으로 **남는** 페이지 크기(pt). DPI 산정의 기준."""
        pw, ph = self._page_points(page)
        t, b, l, r = self._get_crop(page)
        vw = max(1.0, pw * max(0.05, 1.0 - (l + r) / 100.0))
        vh = max(1.0, ph * max(0.05, 1.0 - (t + b) / 100.0))
        return vw, vh

    def _rotation(self, page=None) -> int:
        p = self._page if page is None else int(page)
        if self._rotation_resolver:
            try:
                return int(self._rotation_resolver(str(self._path), p)) % 360
            except Exception:
                return 0
        return 0

    def _open_doc(self, path):
        """그릴 문서 — 사진(구운 사본이 아닌 그림)이면 사진 문서, 아니면 PDF."""
        rp = str(self._render_path(path))
        if getattr(self, "_photo", False) and not rp.lower().endswith(".pdf"):
            from viewer.photo_doc import open_document
            return open_document(rp)
        d = PdfDocument(rp)
        d.page_color = getattr(self, "_pcolor", None)    # 261205-33(§6.7): 발표 바탕색 — 화면·썸네일·넘김 미리보기 같은 색
        return d

    def page_color(self) -> str:
        """고른 값(자동 포함) — 그리는 값은 `_pcolor`."""
        return self._pchoice

    @staticmethod
    def _app_dark() -> bool:
        try:
            from viewer import theme as _t
            return bool(_t.is_dark())
        except Exception:
            return False

    def set_page_color(self, mode) -> None:
        """261205-33·-44(§6.7): 띠 '바탕색' 고름 — 기억(`pageColorChanged`)하고, 그리는 값이 바뀌면 문서·캐시·썸네일을 다시 그린다."""
        from viewer import page_color as _pcm
        c = _pcm.norm_choice(mode)
        if c == self._pchoice:
            return
        self._pchoice = c
        self.pageColorChanged.emit(c)
        m = _pcm.resolve(c, self._app_dark())
        if m == self._pcolor:
            return
        self._pcolor = m
        if isinstance(self._doc, PdfDocument):
            self._doc.page_color = m
        self._pm_cache = {}
        try:
            self._thumb_panel.recolor()
        except Exception:
            pass
        self._render()

    def refresh_photo(self, path) -> None:
        """사진 배경 해독이 끝났다 — 이 사진을 보이는 중이면 임시 그림 대신 다시 그린다(앱이 부른다)."""
        if getattr(self, "_photo", False) and str(self._path) == str(path):
            self._pm_cache = {}
            self._render()

    def _render_path(self, path):
        """그릴 PDF — 꾸밈을 구운 사본이 있으면 그것(없거나 실패하면 원본)."""
        fn = getattr(self, "_render_source", None)
        if fn is not None:
            try:
                return fn(str(path)) or str(path)
            except Exception:
                pass
        return str(path)

    def _render_pixmap(self, dpi, page=None):
        p = self._page if page is None else int(page)
        rp = self._doc.render(p, dpi=dpi)
        img = QImage(rp.samples, rp.width, rp.height,
                     rp.width * 3, QImage.Format.Format_RGB888)
        pm = QPixmap.fromImage(img)
        rot = self._rotation(p)          # 260609-15(A1)
        if rot:
            pm = pm.transformed(QTransform().rotate(rot),
                                Qt.TransformationMode.SmoothTransformation)
        return pm

    def _page_is_split(self):
        """260611-28: 상하 2분할이 켜져 있어도 '가로가 더 긴 페이지(세로<가로)'는 그 페이지만
        분할 해제. 토글 기본값은 진입/파일전환 시 페이지 방향(세로>가로)으로 결정.
        260905: 좌우 2쪽 보기와는 상호배타(§4.1)."""
        if self._dual_mode or not self._split_mode:
            return False
        pw, ph = self._page_points()
        if ph < pw:
            return False
        return not self._pin_fits_whole()

    def _pin_fits_whole(self) -> bool:
        """261205-82(§4, 점검 261205-81 J1 사용자 결정 '나누지 않고 한 번에'): 핀 고정으로 반쪽을 화면 높이까지 늘리면
        쪽 전체가 되는가 — 줄어든 폭에 맞춘 크롭 뒤 쪽 높이 ≤ 화면 높이. 그러면 그 쪽은 나누지 않는다(띠 없음·↓ 는 다음 쪽).
        종전에는 두 반쪽이 같은 쪽 전체가 되어 띠가 쪽 전체를 덮었다. 화면 채움이면 늘리지 않으니 해당 없음(§4)."""
        if self._fill_screen or self._side_reserve() <= 0:
            return False
        sw = self.width() - self._side_reserve()
        sh = self.height()
        if sw <= 0 or sh <= 0:
            return False
        vw, vh = self._crop_points()
        return vh * sw / max(1.0, vw) <= sh

    def _orient_split_default(self):
        """260611-27: 페이지 세로길이>가로길이(세로 페이지)일 때만 분할 기본 ON. 사진은 늘 끔(261104-7)."""
        if getattr(self, "_photo", False):
            return False
        try:
            pw, ph = self._page_points()
            return ph > pw
        except Exception:
            return False

    def _get_crop(self, page=None):
        """(top%, bottom%, left%, right%) — 260905(§4.2.1) 4방향. 페이지별·홀짝 우선순위는 저장소가 판단."""
        p = self._page if page is None else int(page)
        if self._crop_resolver:
            try:
                v = list(self._crop_resolver(str(self._path), p) or [])
                v = (v + [0.0, 0.0, 0.0, 0.0])[:4]
                return tuple(max(0.0, min(45.0, float(x))) for x in v)
            except Exception:
                return (0.0, 0.0, 0.0, 0.0)
        return (0.0, 0.0, 0.0, 0.0)

    def _render_cropped(self, dpi, page=None):
        """260609-14(D4) / 260905: 렌더 후 상·하·좌·우 크롭(%) 적용한 픽스맵.

        260628(발표 SOT B1): **결과를 캐시**한다 — 키 = (파일, 페이지, dpi, 회전, 크롭 상·하·좌·우).
        분할 상↔하 전환은 같은 페이지를 자르기만 하면 되는데 종전에는 PyMuPDF 렌더를 매번
        다시 했다(실측 42.9 ms 전량 낭비; 세로 페이지는 분할이 기본 ON 이라 페이지 넘김의
        절반이 여기에 해당).
        260905: 좌우 2쪽 보기는 한 화면에 2쪽을 쓰므로 보관량을 **최근 4장**으로 늘렸다
        (2장이면 좌·우가 매 렌더마다 서로를 밀어내 캐시가 무의미해진다).
        키에 회전·크롭을 포함하므로 크롭/회전 설정이 바뀌면 자동으로 새로 렌더된다."""
        p = self._page if page is None else int(page)
        ct, cb, cl, cr = self._get_crop(p)
        try:
            rot = int(self._rotation(p) or 0)
        except Exception:
            rot = 0
        key = (str(self._path), int(p), int(dpi), rot,
               round(float(ct), 3), round(float(cb), 3),
               round(float(cl), 3), round(float(cr), 3), getattr(self, "_pcolor", "default"))   # 261205-33 바탕색(§11)
        cache = getattr(self, "_pm_cache", None)
        if cache is None:
            cache = self._pm_cache = {}
        hit = cache.get(key)
        if hit is not None:
            self._crop_meta[p] = hit[1]
            return hit[0]
        pm = self._render_pixmap(dpi, p)
        # 261107-37(§6.2): 표시 쪽 pt → 이 픽스맵 px 변환(렌더 배율·앱 회전·크롭으로 잘린 위·왼쪽)
        W, H = pm.width(), pm.height()
        cx = cy = 0
        if ct > 0 or cb > 0 or cl > 0 or cr > 0:
            t = int(H * ct / 100.0)
            b = int(H * cb / 100.0)
            x = int(W * cl / 100.0)
            rr = int(W * cr / 100.0)
            h2 = max(1, H - t - b)
            w2 = max(1, W - x - rr)
            cx, cy = min(x, W - 1), min(t, H - 1)
            pm = pm.copy(cx, cy, w2, h2)
        xf = self._render_xf(p, W, H, rot) * QTransform.fromTranslate(-cx, -cy)
        if len(cache) >= 4:                 # 오래된 항목부터 제거(삽입 순서)
            cache.pop(next(iter(cache)), None)
        cache[key] = (pm, xf)
        self._crop_meta[p] = xf
        return pm

    def _render_xf(self, page0, W, H, rot) -> QTransform:
        """261107-37(§6.2): 표시 쪽 pt → 회전까지 마친 렌더 픽스맵(W×H) px. 렌더는 쪽 pt × dpi/72 를
        그린 뒤 앱 회전(`_rotation`)으로 돌리므로, 배율은 **실제 픽스맵 크기 ÷ 쪽 pt** 로(반올림까지 맞게)."""
        try:
            r = self._doc.doc.load_page(int(page0)).rect
            pw, ph = float(r.width), float(r.height)
        except Exception:
            pw, ph = self._page_points(page0)
        w0, h0 = (H, W) if rot in (90, 270) else (W, H)     # 돌리기 전 크기
        t = QTransform.fromScale(w0 / max(1e-6, pw), h0 / max(1e-6, ph))
        if rot:
            t = t * QPixmap.trueMatrix(QTransform().rotate(rot), w0, h0)
        return t

    # 260905(§4): 중앙 겹침 띠 — 하부(이미 본 곳)는 진하게, 상부(다음에 다시 볼 곳)는 연하게.
    #   두 값을 같게 만들지 말 것(사용자가 명시적으로 구분을 요구했다).
    OVERLAP_ALPHA_LOWER = 51
    OVERLAP_ALPHA_UPPER = 12          # 261211-16: 앞 화면(위)은 살짝만 — 뒤 화면(아래)이 또렷하면 된다(사용자 지시, 종전 30)
    # 261205-70(§4, 디자인 SOT §2.26 '발표 겹침 띠'): 바탕색이 검은색이면 옅은 회색 띠 — 검은 띠는 보이지 않았다
    OVERLAP_RGB_DARK = (200, 200, 200)
    OVERLAP_ALPHA_LOWER_DARK = 64
    OVERLAP_ALPHA_UPPER_DARK = 16     # 261211-16(종전 40)

    def _overlap_style(self):
        """(rgb, 상부 알파, 하부 알파) — 그리는 바탕색(`_pcolor`)이 검은색이면 옅은 회색, 아니면 검은 띠."""
        if getattr(self, "_pcolor", "default") == "dark":
            return self.OVERLAP_RGB_DARK, self.OVERLAP_ALPHA_UPPER_DARK, self.OVERLAP_ALPHA_LOWER_DARK
        return (0, 0, 0), self.OVERLAP_ALPHA_UPPER, self.OVERLAP_ALPHA_LOWER

    def _current_pixmap_fit(self, sw, sh):
        """현재 페이지(분할 반쪽 / 좌우 펼침)를 화면맞춤 픽스맵으로 반환(크롭 반영).

        260905(§4.2.2): DPI 는 **크롭하고 남는 크기** 기준으로 산정한다. 종전에는 전체
        페이지를 맞춘 뒤 잘라서, 크롭해도 글자가 커지지 않고 검은 여백만 늘었다."""
        self._pair_fit = None                # 261211-209(§4.3): 사진 두 장의 (경로, 쪽 pt → 맞춤 px, 사각형) — 확대가 두 장 다 다시 그린다
        if self._dual_mode and getattr(self, "_photo", False):
            if not self._is_video_now():
                return self._photo_pair_fit(sw, sh)     # 261211-116(§4.1 '사진 두 장'): 차례의 사진 두 장
        elif self._dual_mode:
            return self._dual_pixmap_fit(sw, sh)
        vw, vh = self._crop_points()
        self._page_xf = {}
        if vw <= 0 or vh <= 0:
            return None
        try:
            split_y = 0                      # 261107-37(§6.2): 하부 반쪽이면 잘린 위쪽 px
            self._split_px = None            # 261205-87: (쪽, 위 반쪽 끝 px) — 아래 반쪽 몫 판정(_read_in_bottom)
            self._ov_band_rect = None        # 261211-28(§3.1): 지금 반쪽의 겹친 띠(창 px)
            _band_px = None                  # (위 y, 높이) — 잘린 픽스맵 px
            if self._page_is_split():
                dpi = max(self._dpi_min, min(400, int(sw * 72.0 / vw)))      # 크롭 후 폭맞춤
                pm = self._render_cropped(dpi)
                H = pm.height()
                ov = int(H * self._overlap_frac)
                mid = H // 2
                top_h = min(H, mid + ov // 2)
                y0 = max(0, mid - ov // 2)
                if self._side_reserve() > 0 and not self._fill_screen:
                    # 261205-24(§6.5): 핀 고정 — 줄어든 폭에 폭 맞춤이라 반쪽이 화면보다 낮으면 화면 높이까지
                    #   (위 반쪽은 맨 위부터, 아래 반쪽은 끝에서). 픽스맵이 화면보다 넓으면 줄일 배율만큼 더 높게.
                    #   261205-70(§4): 화면 채움이면 늘리지 않는다 — 설정 겹침 비율 그대로(사용자 결정)
                    want = min(H, int(sh * max(1.0, pm.width() / max(1, sw))))
                    top_h = max(top_h, want)
                    y0 = min(y0, max(0, H - want))
                # 261205-70(§4): 띠 = 실제로 겹친 곳(위 반쪽 끝 − 아래 반쪽 시작) — 핀 고정으로 늘면 띠도 그만큼
                #   261205-79(점검 261205-75 J2, 사용자 결정 '실제로 겹치면 늘 띠'): 겹침 설정 0% 여도 핀 고정으로 겹치면 칠한다
                band = max(0, top_h - y0)
                self._split_px = (int(self._page), top_h)
                rgb, a_up, a_lo = self._overlap_style()
                if self._split_half == 0:
                    pm = pm.copy(0, 0, pm.width(), top_h)
                    # 260905: 상부를 볼 때 '다음에 다시 볼' 아래쪽 겹침부를 연한 띠로
                    if band > 0:
                        _p = QPainter(pm)
                        _p.fillRect(0, max(0, pm.height() - band), pm.width(), band, QColor(*rgb, a_up))
                        _p.end()
                        _band_px = (max(0, pm.height() - band), band)
                else:
                    split_y = y0
                    pm = pm.copy(0, y0, pm.width(), H - y0)
                    # 260609-16(F2): 하단 볼 때, 상단에서 이미 본 겹침부를 반투명 띠로
                    if band > 0:
                        _p = QPainter(pm)
                        _p.fillRect(0, 0, pm.width(), band, QColor(*rgb, a_lo))
                        _p.end()
                        _band_px = (0, band)
            else:
                dpi = min(sw * 72.0 / vw, sh * 72.0 / vh)
                dpi = max(self._dpi_min, min(400, int(dpi)))
                pm = self._render_cropped(dpi)
            pre_w, pre_h = pm.width(), pm.height()
            # 260615-2 / 260905(§4.1.3): 화면 채움 — 비율 무시하고 sw×sh 로 늘려 전체 채움.
            #   종전에는 `not self._page_is_split()` 조건 탓에 상하 2분할(세로 페이지 기본 ON)
            #   에서 통째로 건너뛰어져 사실상 동작하지 않았다 → 분할 반쪽에도 적용한다.
            if self._fill_screen:
                pm = pm.scaled(sw, sh, Qt.AspectRatioMode.IgnoreAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            elif pm.width() > sw or pm.height() > sh:
                pm = pm.scaled(sw, sh, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            # 261107-37(§6.2): 라벨은 픽스맵을 가운데에 놓는다(AlignCenter) — 그 자리까지 한 변환에
            ox, oy = (sw - pm.width()) // 2, (sh - pm.height()) // 2
            self._record_xf(self._page, self._crop_meta.get(self._page),
                            0, -split_y, pm.width() / max(1, pre_w), pm.height() / max(1, pre_h),
                            ox, oy, QRectF(ox, oy, pm.width(), pm.height()))
            if _band_px is not None:
                _fy = pm.height() / max(1, pre_h)
                self._ov_band_rect = QRectF(ox, oy + _band_px[0] * _fy, pm.width(), _band_px[1] * _fy)
            return pm
        except Exception:
            return None

    # ===== 260905(§4.1): 좌우 2쪽 보기 =====
    DUAL_GAP_PX = 10

    def _vis_list(self):
        """숨김을 뺀 '보이는 페이지' 목록(파일 단위 캐시). 펼침 계산의 기준."""
        cache = getattr(self, "_vis_cache", None)
        if cache is not None and cache[0] == str(self._path):
            return cache[1]
        n = self._doc.page_count
        try:
            hidden = set(self._hidden_resolver(str(self._path)) or set()) \
                if self._hidden_resolver else set()
        except Exception:
            hidden = set()
        lst = [p for p in range(n) if p not in hidden] or list(range(n))
        self._vis_cache = (str(self._path), lst)
        return lst

    def _vis_index(self, page0=None):
        """page0 의 '보이는 목록' 안 위치(없으면 가장 가까운 앞쪽)."""
        p = self._page if page0 is None else int(page0)
        vis = self._vis_list()
        try:
            return vis.index(p)
        except ValueError:
            best = 0
            for i, v in enumerate(vis):
                if v <= p:
                    best = i
            return best

    def _dual_slot(self, i):
        """보이는 인덱스 → 펼침 번호(§4.1.1)."""
        return (i + 1) // 2 if self._facing else i // 2

    def _dual_slot_indices(self, k):
        """펼침 번호 → (좌 인덱스|None, 우 인덱스|None). 맞쪽 0번은 좌측이 빈 칸."""
        if self._facing:
            if k <= 0:
                return (None, 0)
            return (2 * k - 1, 2 * k)
        return (2 * k, 2 * k + 1)

    def _dual_pages(self, page0=None):
        """그 페이지가 속한 펼침의 (좌 page0|None, 우 page0|None). 기본은 현재 페이지."""
        vis = self._vis_list()
        if not vis:
            return (None, None)
        li, ri = self._dual_slot_indices(self._dual_slot(self._vis_index(page0)))

        def _at(idx):
            return vis[idx] if (idx is not None and 0 <= idx < len(vis)) else None
        return (_at(li), _at(ri))

    # --- 260905(§4.2.3): 보기 크롭 설정 미리보기가 쓰는 쪽 계산 ---
    #   다이얼로그가 짝 규칙을 따로 구현하면 §4.1.1 과 갈라진다 → 여기 것을 그대로 쓴다.
    def preview_pages_for(self, page0):
        """미리보기에 늘어놓을 쪽 목록. 좌우 2쪽이면 [좌, 우](빈 칸은 None), 아니면 [쪽]."""
        if not self._dual_mode:
            return [int(page0)]
        return list(self._dual_pages(page0))

    def preview_step(self, page0, direction):
        """미리보기 이동 — 좌우 2쪽이면 펼침 단위, 아니면 보이는 쪽 단위. 끝이면 None."""
        vis = self._vis_list()
        if not vis:
            return None
        i = self._vis_index(page0)
        if not self._dual_mode:
            j = i + (1 if direction > 0 else -1)
            return vis[j] if 0 <= j < len(vis) else None
        k = self._dual_slot(i) + (1 if direction > 0 else -1)
        if k < 0:
            return None
        li, ri = self._dual_slot_indices(k)
        cand = [x for x in (li, ri) if x is not None and 0 <= x < len(vis)]
        return vis[cand[0]] if cand else None

    def _shown_pages(self):
        """지금 화면에 보이는 page0 목록 — 그리기·지우개·오버레이가 다루는 범위."""
        if self._dual_mode:
            return [p for p in self._dual_pages() if p is not None]
        return [self._page]

    # ===== 261211-116(발표 SOT §4.1 '사진 두 장', 사용자 결정): 사진 슬라이드쇼 좌우 2쪽 = 차례의 사진 두 장 =====
    def _photo_order(self) -> list:
        fn = getattr(self, "_sibling_list", None)
        try:
            return [str(Path(p)) for p in (fn() or [])] if callable(fn) else []
        except Exception:
            return []

    @staticmethod
    def _is_video_path(p) -> bool:
        try:
            from viewer import video_io
            return bool(video_io.is_video(p))
        except Exception:
            return False

    def _photo_pair(self, path=None):
        """(왼쪽, 오른쪽) 경로 — 동영상 사이 연속 사진 묶음 안에서 짝(맞쪽이면 묶음 첫 사진이 오른쪽에 홀로). 동영상은 (그것, None)."""
        lst = self._photo_order()
        cur = str(Path(str(self._path if path is None else path)))
        if cur not in lst or self._is_video_path(cur):
            return (cur, None)
        i = lst.index(cur)
        s0 = i
        while s0 - 1 >= 0 and not self._is_video_path(lst[s0 - 1]):
            s0 -= 1
        e = i
        while e + 1 < len(lst) and not self._is_video_path(lst[e + 1]):
            e += 1
        r = i - s0
        if self._facing:
            k = (r + 1) // 2
            li, ri = (None, 0) if k == 0 else (2 * k - 1, 2 * k)
        else:
            li, ri = 2 * (r // 2), 2 * (r // 2) + 1

        def _at(x):
            return lst[s0 + x] if (x is not None and s0 + x <= e) else None
        return (_at(li), _at(ri))

    def _photo_pair_step(self, direction: int) -> bool:
        """짝 단위 넘김 — 다음은 짝 뒤 첫 파일, 이전은 앞 파일의 짝 첫 사진. 끝이면 False."""
        lst = self._photo_order()
        pair = [p for p in self._photo_pair() if p is not None]
        idx = [lst.index(p) for p in pair if p in lst]
        if not idx:
            return False
        if direction > 0:
            j = max(idx) + 1
            if j >= len(lst):
                return False
            target = lst[j]
        else:
            j = min(idx) - 1
            if j < 0:
                return False
            target = next(p for p in self._photo_pair(lst[j]) if p is not None)
        self._switch_file(target, to_end=False)
        return True

    def _as_doc(self, path):
        """짝의 다른 사진을 잠깐 이 창의 문서로 — 그리기 길(크롭·회전·캐시 열쇠가 경로)을 그대로 쓴다. 다른 사진은 한 장만 들고 있다."""
        from contextlib import contextmanager

        @contextmanager
        def _cm():
            if str(Path(str(path))) == str(Path(str(self._path))):
                yield
                return
            held = self.__dict__.get("_pair_doc")
            if held is None or held[0] != str(path):
                if held is not None:
                    try:
                        held[1].close()
                    except Exception:
                        pass
                held = self.__dict__["_pair_doc"] = (str(path), self._open_doc(path))
            saved = (self._doc, self._path)
            self._doc, self._path = held[1], Path(str(path))
            try:
                yield
            finally:
                self._doc, self._path = saved
        return _cm()

    def _photo_pair_fit(self, sw, sh):
        """사진 두 장을 각자의 크롭으로 나란히(§4.1.2 와 같은 합성·채움). 그리기 칸(`_dual_rects`)은 지금 파일 칸만."""
        self._dual_rects = {}
        self._page_xf = {}
        left, right = self._photo_pair()
        cur = str(Path(str(self._path)))
        sides = [p for p in (left, right) if p is not None]
        try:
            szs = {}
            for p in sides:
                with self._as_doc(p):
                    szs[p] = self._crop_points(0)
            ref = szs[sides[0]]
            wl, hl = szs.get(left, ref)
            wr, hr = szs.get(right, ref)
            gap = self.DUAL_GAP_PX
            tot_w, tot_h = wl + wr, max(hl, hr)
            scale = min(max(1, sw - gap) / tot_w, sh / tot_h)
            dpi = max(self._dpi_min, min(400, int(scale * 72.0)))
            pms, metas, pair = {}, {}, []
            for p in sorted(sides, key=lambda x: x == cur):      # 지금 파일을 마지막에 — `_crop_meta[0]` 이 지금 파일 것
                with self._as_doc(p):
                    pms[p] = self._render_cropped(dpi, 0)
                    metas[p] = self._crop_meta.get(0)
            pw_l = pms[left].width() if left is not None else int(wl * dpi / 72.0)
            pw_r = pms[right].width() if right is not None else int(wr * dpi / 72.0)
            cw, ch = max(1, pw_l + gap + pw_r), max(1, max(pm.height() for pm in pms.values()))
            if self._fill_screen:
                sx, sy = sw / cw, sh / ch
            else:
                sx = sy = min(1.0, sw / cw, sh / ch)
            canvas = QPixmap(cw, ch)
            canvas.fill(QColor(0, 0, 0, 0))
            painter = QPainter(canvas)
            ox, oy = (sw - int(cw * sx)) // 2, (sh - int(ch * sy)) // 2
            for p, x in ((left, 0), (right, pw_l + gap)):
                if p is None:
                    continue
                pm = pms[p]
                y = (ch - pm.height()) // 2
                painter.drawPixmap(x, y, pm)
                pair.append((p, metas[p] * QTransform.fromTranslate(x, y) * QTransform.fromScale(sx, sy) * QTransform.fromTranslate(ox, oy),
                             QRectF(ox + x * sx, oy + y * sy, pm.width() * sx, pm.height() * sy)))
                if p == cur:
                    self._dual_rects[0] = (ox + x * sx, oy + y * sy, pm.width() * sx, pm.height() * sy)
                    self._record_xf(0, self._crop_meta.get(0), x, y, sx, sy, ox, oy, QRectF(*self._dual_rects[0]))
            painter.end()
            if abs(sx - 1.0) > 1e-6 or abs(sy - 1.0) > 1e-6:
                canvas = canvas.scaled(max(1, int(cw * sx)), max(1, int(ch * sy)),
                                       Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self._pair_fit = pair
            return canvas
        except Exception:
            self._dual_rects = {}
            return None

    def _dual_pixmap_fit(self, sw, sh):
        """두 쪽을 각자의 크롭으로 자른 뒤 나란히 합성(§4.1.2). 쪽별 화면 사각형을 기록."""
        self._dual_rects = {}
        self._page_xf = {}
        left, right = self._dual_pages()
        if left is None and right is None:
            return None
        try:
            gap = self.DUAL_GAP_PX
            # 크롭 후 크기(pt)로 배율 산정 — 빈 칸은 상대 쪽과 같은 크기로 자리만 차지
            szs = {}
            for p in (left, right):
                if p is not None:
                    szs[p] = self._crop_points(p)
            ref = next(iter(szs.values()))
            wl, hl = szs.get(left, ref)
            wr, hr = szs.get(right, ref)
            tot_w, tot_h = wl + wr, max(hl, hr)
            if tot_w <= 0 or tot_h <= 0:
                return None
            scale = min(max(1, sw - gap) / tot_w, sh / tot_h)
            dpi = max(self._dpi_min, min(400, int(scale * 72.0)))
            pms = {p: self._render_cropped(dpi, p) for p in szs}
            pw_l = pms[left].width() if left is not None else int(wl * dpi / 72.0)
            pw_r = pms[right].width() if right is not None else int(wr * dpi / 72.0)
            ph_max = max([pm.height() for pm in pms.values()] or [1])
            cw, ch = max(1, pw_l + gap + pw_r), max(1, ph_max)
            # 스케일은 마지막에 딱 한 번(§4.1.2). DPI 하한(72) 때문에 캔버스가 화면보다
            #   커질 수 있고, 화면 채움이면 비율을 무시하고 축·별로 늘린다(§4.1.3).
            if self._fill_screen:
                sx, sy = sw / cw, sh / ch
            else:
                sx = sy = min(1.0, sw / cw, sh / ch)
            canvas = QPixmap(cw, ch)
            canvas.fill(QColor(0, 0, 0, 0))     # 빈 칸은 배경(검정) 그대로 — §4.1.1
            p = QPainter(canvas)
            ox = (sw - int(cw * sx)) // 2      # QLabel AlignCenter 기준 화면 오프셋
            oy = (sh - int(ch * sy)) // 2
            for pg, x in ((left, 0), (right, pw_l + gap)):
                if pg is None:
                    continue
                pm = pms[pg]
                y = (ch - pm.height()) // 2
                p.drawPixmap(x, y, pm)
                # ★ 쪽별 사각형에도 같은 배율을 곱한다 — 빠뜨리면 그리기 좌표가 어긋난다.
                self._dual_rects[int(pg)] = (ox + x * sx, oy + y * sy,
                                             pm.width() * sx, pm.height() * sy)
                # 261107-37(§6.2): 같은 숫자로 쪽 pt → 화면 px 변환을 기록
                self._record_xf(pg, self._crop_meta.get(pg), x, y, sx, sy, ox, oy,
                                QRectF(*self._dual_rects[int(pg)]))
            p.end()
            if abs(sx - 1.0) > 1e-6 or abs(sy - 1.0) > 1e-6:
                canvas = canvas.scaled(max(1, int(cw * sx)), max(1, int(ch * sy)),
                                       Qt.AspectRatioMode.IgnoreAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
            return canvas
        except Exception:
            self._dual_rects = {}
            return None

    def _render(self):
        self._side_apply_margin()             # 261205-28(§6.5): 여백과 렌더 폭이 늘 같은 자리 값으로
        sw = max(1, self.width() - self._side_reserve())     # 261205-9(§6.5): 핀 고정 패널 자리는 비운다
        sh = max(1, self.height())
        if self._armed:
            self._render_overlay(sw, sh)
        else:
            pm = self._current_pixmap_fit(sw, sh)
            if pm is not None:
                self._label.setPixmap(pm)
            else:
                self._label.setText(tr("페이지를 표시할 수 없습니다."))
                self._label.setStyleSheet("color:#bbb;font-size:20px;background:#000;")
        if getattr(self, "_zoom", None) is not None:
            self._zoom.rebase()               # 261211-209(§4.3): 보이는 것이 바뀌었으면 원래 크기로 — 밑줄·패널이 좌표를 쓰기 전에
        # 새 페이지 도착 시 자동표시 재허용(D3) + 그리기 오버레이 갱신(F3)
        if getattr(self, "_rendered_page", -2) != self._page:
            self._rendered_page = self._page
            self._autoshown_page = -1
        # 261107-37(§6.2): 다시 그렸으면(쪽·반쪽·크기) 풍선은 숨기고, 새로 보이는 쪽의 단어장 자료를 한 번 받는다
        if getattr(self, "_vocab_tip", None) is not None:
            self._vocab_hover(None)
            self._vocab_load()
        if getattr(self, "_draw_overlay", None) is not None:
            self._draw_overlay.update()
        # 260609-8: 상단 띠가 보이면 페이지/링크 갱신
        if getattr(self, "_topbar", None) is not None and self._topbar.isVisible():
            self._update_topbar()
            self._position_topbar()
        # 260609-15(D3): 하이퍼링크 페이지는 2초 자동 표시
        self._maybe_autoshow_topbar()
        self._side_after_render()             # 261205-9(§6.5): 패널이 새 쪽·새 자리를 따라간다
        cb = getattr(self, "_read_shown_cb", None)
        if cb is not None:
            cb()                              # 261205-73(§6.8): 읽는 쪽이 화면에서 사라졌으면 그 화면 첫 쪽부터 다시

    def _render_overlay(self, sw, sh):
        """260609-7: 다음/이전 파일 첫/마지막 페이지를 50%로 중앙 오버레이.
        기존 페이지는 흐리게, 상단에 '다음/이전으로 이동' 표시."""
        canvas = QPixmap(sw, sh)
        canvas.fill(QColor("#000"))
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        base = self._current_pixmap_fit(sw, sh)
        if base is not None:
            p.drawPixmap((sw - base.width()) // 2, (sh - base.height()) // 2, base)
        p.fillRect(0, 0, sw, sh, QColor(0, 0, 0, 150))      # 흐리게(딤)
        # 형제 파일 미리보기(50%)
        try:
            d = self._open_doc(self._armed_path)
            pg = (d.page_count - 1) if self._armed < 0 else 0
            r = d.doc.load_page(pg).rect
            pw, ph = float(r.width), float(r.height)
            tw, th = sw * 0.5, sh * 0.5
            dpi = max(48, min(300, int(min(tw * 72.0 / pw, th * 72.0 / ph))))
            rp = d.render(pg, dpi=dpi)
            img = QImage(rp.samples, rp.width, rp.height,
                         rp.width * 3, QImage.Format.Format_RGB888)
            spm = QPixmap.fromImage(img)
            if spm.width() > tw or spm.height() > th:
                spm = spm.scaled(int(tw), int(th), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            x = (sw - spm.width()) // 2
            y = (sh - spm.height()) // 2
            p.drawPixmap(x, y, spm)
            p.setPen(QPen(QColor("#ffffff"), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(x, y, spm.width(), spm.height())
            d.close()
        except Exception:
            pass
        # 상단 배너
        from pathlib import Path as _P
        nm = _P(str(self._armed_path)).name
        txt = (tr('다음으로 이동  ▶   {nm}').format(nm=nm) if self._armed > 0
               else tr('◀  이전으로 이동   {nm}').format(nm=nm))
        from PyQt6.QtGui import QFont as _QF
        f = _QF(); f.setPointSize(20); f.setBold(True); p.setFont(f)
        fm = p.fontMetrics()
        tw2 = fm.horizontalAdvance(txt) + 40
        bx = (sw - tw2) // 2
        p.fillRect(bx, 24, tw2, fm.height() + 16, QColor(21, 101, 192, 230))
        p.setPen(QColor("#ffffff"))
        p.drawText(bx, 24, tw2, fm.height() + 16,
                   Qt.AlignmentFlag.AlignCenter, txt)
        p.end()
        self._label.setPixmap(canvas)

    def set_split(self, on: bool):
        on = bool(on)
        if on and self._dual_mode:      # 260905(§4.1): 상호배타 — 좌우 2쪽을 먼저 끈다
            self.set_dual(False)
        if on != self._split_mode:
            self._armed = 0          # 분할 토글 시 경계 무장 해제
            self._armed_path = None
            self._split_mode = on
            self._split_half = 0
            self._render()
            self.splitModeChanged.emit(on)

    def set_dual(self, on: bool):
        """260905(§4.1): 좌우 2쪽 보기. 상하 2분할과 상호배타."""
        on = bool(on)
        if on and self._split_mode:
            # splitModeChanged 를 정직하게 발신하되 set_split 재귀는 피한다
            self._split_mode = False
            self._split_half = 0
            self.splitModeChanged.emit(False)
        if on == self._dual_mode:
            return
        self._armed = 0
        self._armed_path = None
        self._dual_mode = on
        self._dual_rects = {}
        self._render()
        self.dualModeChanged.emit(on)

    def set_fill_screen(self, on: bool):
        """260905(§4.1.3): 화면 채움(비율 변경). 세션 한정 — 저장하지 않는다."""
        on = bool(on)
        if on == self._fill_screen:
            return
        self._fill_screen = on
        self._dual_rects = {}
        self._render()
        self.videoFitChanged.emit()           # 261211-116(§6.4): 동영상 재생 면도 채움(비율 무시)

    def set_facing(self, on: bool):
        """260905(§4.1): 맞쪽 — 맨 앞에 빈 칸 한 장을 끼워 실제 책의 펼침과 맞춘다."""
        on = bool(on)
        if on == self._facing:
            return
        self._facing = on
        self._dual_rects = {}
        if self._dual_mode:
            self._render()
        self.facingChanged.emit(on)

    # --- 260609-7: 파일 경계 오버레이 ---
    def _arm_boundary(self, direction: int) -> bool:
        if not self._sibling_resolver:
            return False
        try:
            sib = self._sibling_resolver(str(self._path), direction)
        except Exception:
            sib = None
        if not sib:
            return False
        if getattr(self, "_photo", False):
            self._switch_file(sib, to_end=direction < 0)     # 사진은 무장 없이 바로 다음 사진(261104-7)
            return True
        self._armed = direction
        self._armed_path = sib
        self._render()
        return True

    def _cancel_arm(self):
        if self._armed:
            self._armed = 0
            self._armed_path = None
            self._render()

    def view_state(self) -> dict:
        """261205-31(§6.6): 파일별로 기억할 보기 값 — 화면 채움·쪽·포인터·펜은 넣지 않는다."""
        d = {"split": bool(self._split_mode), "dual": bool(self._dual_mode), "facing": bool(self._facing),
             "overlap": int(round(self._overlap_frac * 100)), "vocab": bool(getattr(self, "_vocab_on", False))}
        sp = getattr(self, "_side", None)
        if sp is not None:
            d.update(side_panel=bool(self._side_on), side_kind=sp.kind(), side_font=int(sp.font_pt()),
                     side_pin=bool(sp.pinned()))
        return d

    def _emit_view_left(self) -> None:
        if getattr(self, "_photo", False) or getattr(self, "_doc", None) is None:
            return
        try:
            self.viewStateLeft.emit(str(self._path), self.view_state())
        except Exception:
            pass

    def _switch_file(self, path, to_end: bool):
        self._emit_view_left()                # 261205-31(§6.6): 넘어가기 전 이 파일 값
        try:
            self._doc.close()
        except Exception:
            pass
        self._doc = self._open_doc(path)
        self._path = Path(str(path))
        self.setWindowTitle(tr('발표 — {name}').format(name=self._path.name))
        self._strokes = {}            # 260609-25(I4): 파일 바뀌면 화면 선 초기화(파일별 적용)
        tp = getattr(self, "_thumb_panel", None)
        if tp is not None and tp._files_mode():
            if tp.isVisible():
                tp.follow_current()         # 261211-109: 파일 목록은 그대로 — 고른 칸만 따라감(범위 밖이면 다시 채움)
            else:
                tp.list.clear()             # 닫혀 있으면 다음에 열 때 지금 파일 앞뒤로
        elif tp is not None:
            tp.list.clear()           # 260609-24(I5): 새 파일 → 썸네일 재생성 예약
        self._armed = 0
        self._armed_path = None
        self._vis_cache = None            # 260905: 파일이 바뀌면 보이는 페이지 목록 재계산
        self._avg_lh_cache = {}           # 점검 261205-86 C7: 키 (쪽, 배율)에 파일이 없다 — 앞 파일 값을 쓰지 않게
        self._dual_rects = {}
        self._page = (self._doc.page_count - 1) if to_end else 0
        # 260609-14(D5): 진입 페이지가 숨김이면 보이는 페이지로
        if self._is_hidden(self._page):
            vp = self._visible_step(self._page, -1 if to_end else +1)
            if vp is None:
                vp = self._visible_step(self._page, +1 if to_end else -1)
            if vp is not None:
                self._page = vp
        # 260611-26: 새 파일의 방향(세로>가로)으로 상하 2분할 기본값 재계산
        # 260905(§4.1): 좌우 2쪽이 켜져 있으면 건너뛴다 — 안 그러면 좌우 2쪽이 저 혼자 꺼진다.
        self._split_mode = False if self._dual_mode else self._orient_split_default()
        # 다음→첫쪽 상부 / 이전→마지막쪽(세로 분할 페이지면 하부)
        self._split_half = 1 if (self._page_is_split() and to_end) else 0
        self._render()
        # 260611-19: 타이머 ON 중 파일 전환 — 앞으로(다음) 가면 준비내용 표시(다음에 리셋),
        #   뒤로 가면 연속 시계 유지(지나간 시간 감안)
        if self._timer_ctl.state != self._timer_ctl.OFF:
            self._set_stop_checked(False)        # 260611-22: 전환 시 중지 해제
            if to_end:
                self._timer_ctl.resume_running()
                self._start_timer_qtimer()
            else:
                self._timer_ctl.arm_standby()
                self._stop_timer_qtimer()
            self.update()
        # 260611-23: 파일 전환 통지(녹화 중이면 앱이 새 파일명으로 녹화 재시작)
        try:
            self.fileChanged.emit(str(self._path))
        except Exception:
            pass

    def refresh(self):
        """260609-14: 외부(크롭·숨김 변경) 후 현재 화면 재렌더."""
        self._vis_cache = None            # 260905: 숨김이 바뀌면 펼침 계산이 달라진다
        self._avg_lh_cache = {}
        if self._is_hidden(self._page):
            self._go(self._page)            # 현재가 숨겨졌으면 보이는 페이지로
        else:
            self._render()
        self.videoFitChanged.emit()           # 261211-116(§6.4): 보기 크롭이 바뀌면 동영상 재생 면도

    # --- 260609-14(D5): 숨김 페이지 ---
    def _is_hidden(self, page0) -> bool:
        if not self._hidden_resolver:
            return False
        try:
            return int(page0) in (self._hidden_resolver(str(self._path)) or set())
        except Exception:
            return False

    def _visible_step(self, start, direction):
        """start 에서 direction(+1/-1) 방향으로 첫 '보이는' 페이지. 없으면 None."""
        p = int(start) + direction
        n = self._doc.page_count
        while 0 <= p < n:
            if not self._is_hidden(p):
                return p
            p += direction
        return None

    # --- 탐색 ---
    def _go(self, page0: int):
        self._cancel_arm()
        page0 = max(0, min(self._doc.page_count - 1, int(page0)))
        if self._is_hidden(page0):           # 숨김이면 가까운 보이는 페이지로
            vp = self._visible_step(page0, +1)
            if vp is None:
                vp = self._visible_step(page0, -1)
            if vp is None:
                return
            page0 = vp
        if page0 != self._page or self._split_mode:
            self._page = page0
            self._split_half = 0           # 페이지 점프 → 상부부터
            self._render()

    def _next(self):
        # 260611-19: 준비(STANDBY)에서 '다음 페이지' → 지정시간으로 리셋·시작(페이지 이동 없음)
        if self._timer_ctl.state == self._timer_ctl.STANDBY:
            self._timer_ctl.start_running()
            self._start_timer_qtimer()
            # 260611-24: '발표시 녹화시작'은 준비내용이 아니라 그 이후(시간 시작)부터
            if self._timer_cfg.get("rec_on_start"):
                self.recordToggleRequested.emit()
            self.update()
            return
        # 무장 상태에서 한 번 더 → 실제 파일 전환
        if self._armed > 0:
            self._switch_file(self._armed_path, to_end=False)
            return
        if self._armed:
            self._cancel_arm()
        # 260609-6/18: 분할(세로 페이지)이면 상부→하부
        if self._page_is_split() and self._split_half == 0:
            self._split_half = 1
            self._render()
            return
        if self._dual_mode and getattr(self, "_photo", False):
            self._photo_pair_step(+1)             # 261211-116(§4.1 '사진 두 장'): 짝 단위
            return
        if self._dual_mode:                       # 260905(§4.1.1): 펼침 단위 이동
            if self._dual_step(+1):
                return
            self._arm_boundary(+1)
            return
        nv = self._visible_step(self._page, +1)   # 숨김 건너뜀
        if nv is not None:
            self._page = nv
            self._split_half = 0
            self._render()
            return
        # 마지막 보이는 뷰 → 다음 파일 경계 무장(있으면)
        self._arm_boundary(+1)

    def _prev(self):
        # 260611-19: 준비 화면에서 뒤로 → 연속 시계 재개(리셋 없이) 후 정상 이전 처리
        if self._timer_ctl.state == self._timer_ctl.STANDBY:
            self._timer_ctl.resume_running()
            self._start_timer_qtimer()
            self.update()
        if self._armed < 0:
            self._switch_file(self._armed_path, to_end=True)
            return
        if self._armed:
            self._cancel_arm()
        if self._page_is_split() and self._split_half == 1:
            self._split_half = 0
            self._render()
            return
        if self._dual_mode and getattr(self, "_photo", False):
            self._photo_pair_step(-1)             # 261211-116(§4.1 '사진 두 장'): 짝 단위
            return
        if self._dual_mode:                       # 260905(§4.1.1): 펼침 단위 이동
            if self._dual_step(-1):
                return
            self._arm_boundary(-1)
            return
        pv = self._visible_step(self._page, -1)   # 숨김 건너뜀
        if pv is not None:
            self._page = pv
            # 이전 페이지가 분할(세로)이면 하부부터
            self._split_half = 1 if self._page_is_split() else 0
            self._render()
            return
        # 첫 보이는 뷰 → 이전 파일 경계 무장(있으면)
        self._arm_boundary(-1)

    def _dual_step(self, direction: int) -> bool:
        """260905(§4.1.1): 펼침 하나 앞/뒤로. 갈 곳이 없으면 False(=파일 경계 무장)."""
        vis = self._vis_list()
        if not vis:
            return False
        k = self._dual_slot(self._vis_index()) + int(direction)
        if k < 0:
            return False
        li, ri = self._dual_slot_indices(k)
        cand = [i for i in (li, ri) if i is not None and 0 <= i < len(vis)]
        if not cand:
            return False
        self._page = vis[cand[0]]
        self._split_half = 0
        self._render()
        return True

    def _commit_numbuf(self):
        if self._numbuf:
            try:
                self._go(int(self._numbuf) - 1)
            except Exception:
                pass
        self._numbuf = ""
        self._hint.hide()

    def _update_hint(self):
        if self._numbuf:
            self._hint.setText(tr('페이지 {numbuf} / {page_count}').format(numbuf=self._numbuf, page_count=self._doc.page_count))
            self._hint.adjustSize()
            self._hint.move((self.width() - self._hint.width()) // 2,
                            (self.height() - self._hint.height()) // 2)
            self._hint.show()
            self._hint.raise_()
        else:
            self._hint.hide()

    # --- 이벤트 ---
    def keyPressEvent(self, e):
        self._auto_restart()                  # 261211-94(§6.9): 손으로 넘기면 간격을 처음부터
        if self._covers.key(e):               # 261211-174·-175(§6.11): Ctrl+0 화면 숨기기 · Ctrl+1 타이틀 — 펜·녹화 단축키보다 먼저
            return
        k = e.key()
        # 260609-16(F3): 펜 단축키(Ctrl+Shift+1/2/3 등, 261128-14) — 숫자 입력보다 우선
        if e.modifiers() != Qt.KeyboardModifier.NoModifier:
            from PyQt6.QtGui import QKeySequence
            names = _pressed_names(e)
            pressed = next(iter(names), "")
            if pressed:
                pl = pressed.lower()
                for i, ks in enumerate(self._pen_keys[:len(self._pens)]):
                    if ks and QKeySequence(ks).toString().lower() in names:
                        self._set_pen(i)
                        return
                # 260609-17(F4) / 260628(§9.0): 녹화 **토글**·중단 단축키.
                #   버튼과 같은 의미여야 한다 — 종전에는 항상 '시작/재개'만 보내
                #   녹화 중 단축키를 눌러도 일시정지가 되지 않았다(2버튼화로 불일치 노출).
                rk = self._rec_keys
                if len(rk) >= 1 and rk[0] and QKeySequence(rk[0]).toString().lower() == pl:
                    self._on_rec_toggle_clicked(); return
                if len(rk) >= 2 and rk[1] and QKeySequence(rk[1]).toString().lower() == pl:
                    self.recordStopRequested.emit(); return
        if k == Qt.Key.Key_Escape:
            if self._zoom.reset():            # 261211-209(§4.3): 확대 중이면 먼저 원래 크기로
                pass
            elif self._armed:
                self._cancel_arm()
            elif self._numbuf:
                self._numbuf = ""
                self._hint.hide()
            else:
                self.close()
            return
        if k in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            self._commit_numbuf()
            return
        # 261116-22(발표 SOT §3): 글자·숫자 키는 수식 없음(Shift·키패드만 허용)일 때만 — Ctrl+S·Ctrl+D·Ctrl+6 은 분할·2쪽·쪽 번호가 아니다
        plain = not (e.modifiers() & ~(Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier))
        if plain and Qt.Key.Key_0 <= k <= Qt.Key.Key_9:
            self._numbuf = (self._numbuf + chr(k))[:6]
            self._update_hint()
            return
        if k in (Qt.Key.Key_Backspace,):
            self._numbuf = self._numbuf[:-1]
            self._update_hint()
            return
        # 261205-25(§6.5 '키 ↑↓'): 우측 패널이 펼쳐져 있으면 ↑↓ 는 패널 현재 줄 — 쪽은 넘기지 않는다
        if plain and k in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self._side_key_step(1 if k == Qt.Key.Key_Down else -1):
            return
        if k in (Qt.Key.Key_Right, Qt.Key.Key_Space, Qt.Key.Key_PageDown,
                 Qt.Key.Key_Down):
            self._next()
            return
        if k in (Qt.Key.Key_Left, Qt.Key.Key_PageUp, Qt.Key.Key_Up):
            self._prev()
            return
        if k == Qt.Key.Key_Home:
            self._go(0)
            return
        if k == Qt.Key.Key_End:
            self._go(self._doc.page_count - 1)
            return
        if plain and k == Qt.Key.Key_S:       # 260609-6: 상하 2분할 토글
            if not self._is_video_now():      # 261211-116(§6.4): 동영상에는 2분할이 없다
                self.set_split(not self._split_mode)
            return
        if plain and k == Qt.Key.Key_D:       # 260905(§4.1): 좌우 2쪽 보기 토글
            self.set_dual(not self._dual_mode)
            return
        super().keyPressEvent(e)

    def _evt_pos(self, e):
        try:
            return e.position().toPoint()
        except Exception:
            return e.pos()

    def mouseMoveEvent(self, e):
        pos = self._evt_pos(e)
        if e.buttons() & Qt.MouseButton.LeftButton:
            sp = self._press_pos
            moved = (sp is not None and (abs(pos.x() - sp.x()) > 4 or abs(pos.y() - sp.y()) > 4))
            if self._zoom.drag(pos, moved or self._drag_moved):       # 261211-209(§4.3): 확대 중 옮기기
                self._drag_moved = self._drag_moved or moved
                super().mouseMoveEvent(e)
                return
            # 260609-20(I3): 일부분 지우기 드래그
            if self._tool == "erase" and self._erasing:
                if moved:
                    self._drag_moved = True
                self._erase_at(self._zoom.to_fit(pos))
                super().mouseMoveEvent(e)
                return
            # 260611-4: 펜 드래그 → 그리기 (3단계: 직선/하이라이트/자유곡선)
            if self._cur_stroke is not None:
                f0, fp = self._cur_stroke["points"][0], self._zoom.to_fit(pos)    # 261211-209: 선의 점은 맞춤 좌표(§4.3)
                P = type(f0)                  # 확대 중이면 QPointF, 아니면 종전 QPoint
                if self._cur_stroke.get("hl") or (self._line_mode == 0 and sp is not None):
                    self._cur_stroke["points"] = [f0, P(fp.x(), f0.y())]
                else:
                    self._cur_stroke["points"].append(fp)
                if moved:
                    self._drag_moved = True
                self._draw_overlay.update()
                super().mouseMoveEvent(e)
                return
        # 261107-37(§6.2): 단어장 뜻 풍선 — 누르지 않은 채 움직일 때만(보관한 상자만 본다)
        self._vocab_hover(pos if e.buttons() == Qt.MouseButton.NoButton else None)
        # 260609-5: 움직이면 포인터 복귀 + 2초 타이머 재시작
        if self._ptr_hidden:
            self._apply_pointer()
        self._ptr_timer.start()
        # 260609-24(I5): 좌측 끝단 호버 → 슬라이드 썸네일 표시 / 벗어나면 숨김
        tp = getattr(self, "_thumb_panel", None)
        if tp is not None:
            if pos.x() <= 6:
                tp.slide_in()
            elif tp.isVisible() and pos.x() > tp.width():
                tp.slide_out()
        # 261211-108(§6.4): 사진 모드 동영상 차례 — 아래 띠면 조절 바
        if getattr(self, "_photo", False):
            from viewer.widgets.pres_video_bar import bar_for
            vb = bar_for(self)
            if vb is not None:
                vb.on_mouse(pos)
        # 261205-9(§6.5): 오른쪽 끝 → 우측 패널(켜져 있을 때만), 밖이면 잠시 뒤 접기·마우스 구역의 줄을 패널에
        self._side_on_mouse(pos if e.buttons() == Qt.MouseButton.NoButton else None)
        # 260609-8: 상단 근처면 호버 띠 표시, 벗어나면 숨김
        y = pos.y()
        if y <= max(48, int(self.height() * 0.10)):
            self._show_topbar()
        elif not self._autohide_timer.isActive():
            # 260609-16(F1): 자동표시(2초) 동안은 마우스가 움직여도 닫지 않음
            self._hide_topbar()
        super().mouseMoveEvent(e)

    def _stroke_page_at(self, pos):
        """260905(§4.1.2): 화면 좌표가 속한 쪽. 좌우 2쪽이 아니면 현재 페이지."""
        if not self._dual_mode:
            return int(self._page)
        x, y = float(pos.x()), float(pos.y())
        best, bestd = None, None
        for pg, (rx, ry, rw, rh) in (self._dual_rects or {}).items():
            if rx <= x <= rx + rw and ry <= y <= ry + rh:
                return int(pg)
            cx, cy = rx + rw / 2.0, ry + rh / 2.0
            d = (x - cx) ** 2 + (y - cy) ** 2
            if bestd is None or d < bestd:
                best, bestd = int(pg), d
        return best if best is not None else int(self._page)

    def mousePressEvent(self, e):
        self._auto_restart()                  # 261211-94(§6.9)
        self._vocab_hover(None)               # 261107-37(§6.2): 누르면 풍선을 숨긴다
        if e.button() == Qt.MouseButton.LeftButton:
            pos = self._evt_pos(e)
            self._press_pos = pos
            self._drag_moved = False
            fpos = self._zoom.to_fit(pos)     # 261211-209(§4.3): 선·지우개는 맞춤 좌표
            if self._zoom.press(pos):
                pass                          # 확대 중 옮기기 — 끌지 않고 놓으면 넘김(mouseReleaseEvent)
            elif self._tool == "erase":
                self._erasing = True          # 드래그면 지우기, 클릭이면 탐색
            else:
                pen = self._pens[self._pen_active] if self._pens else DEFAULT_PENS[0]
                st = {"color": pen.get("color", "#ff3030"),
                      # 확대 중에는 화면에서 펜 굵기 그대로 보이게 배율로 나눠 둔다(§4.3)
                      "width": int(pen.get("width", 3)) / self._zoom.z if self._zoom.active else int(pen.get("width", 3)),
                      "alpha": int(pen.get("alpha", 100)),
                      "points": [fpos],
                      # 260611-7: 상하2분할일 때 그린 반쪽 기록 → 다른 반쪽엔 안 보이게
                      "half": (self._split_half if self._page_is_split() else 0)}
                # 260905(§4.1.2): 좌우 2쪽이면 '누른 지점이 속한 쪽'에 귀속하고,
                #   그릴 당시의 화면 사각형을 함께 저장한다(정규화가 이 값을 쓴다).
                st["pg"] = self._stroke_page_at(fpos)
                # 261211-26(발표 SOT §5): 렌더가 기록한 '쪽 → 화면' 변환의 역(화면 → 쪽 정규화)을 함께 둔다 —
                #   핀 고정 패널(줄어든 폭)·상하 2분할 반쪽·크롭을 모두 반영. 종전엔 창 전체 폭·쪽 전체 맞춤으로 되돌려 어긋났다.
                nxf = self._screen_norm_xf(st["pg"])
                if nxf is not None:
                    st["nxf"] = nxf
                if self._dual_mode:
                    rect = self._dual_rects.get(int(st["pg"]))
                    if rect:
                        st["rect"] = tuple(float(v) for v in rect)
                # 260611-4: 하이라이트 모드 — 누른 위치의 텍스트 줄 높이(화면 px 띠)
                if self._line_mode == 1:
                    band = self._hl_band_screen(fpos)
                    yc = (band[0] + band[1]) / 2.0 if band else fpos.y()
                    P = type(fpos)
                    if not self._zoom.active:
                        yc = int(yc)
                    hh = (band[1] - band[0]) if band else max(8.0, self.height() * 0.02)
                    st["hl"] = True
                    st["h"] = float(hh)
                    st["points"] = [P(fpos.x(), yc), P(fpos.x(), yc)]
                self._cur_stroke = st
        super().mousePressEvent(e)

    def _hl_band_screen(self, pos):
        """260611-5: 발표 하이라이트 띠를 (top_y, bottom_y) 화면 px 로.

        전체화면은 크롭·상하2분할·상단띠 등으로 화면↔PDF 절대 위치 매핑이 어긋나
        '이상한 위치' 하이라이트가 생기던 문제가 있었다(편집모드는 정확). 위치 오류는
        치명적이므로 **항상 '찍은 위치'(pos.y) 에 중심**을 두고, 굵기만 그 페이지의
        **평균 글자 줄 높이**로 적용한다(텍스트 절대 위치에 의존하지 않음 → 빠르고 안전).
        """
        try:
            hh = self._avg_line_height_screen()
            yc = float(pos.y())
            return (yc - hh / 2.0, yc + hh / 2.0)
        except Exception:
            return None

    def _disp_px_per_pt(self):
        """260611-83: 현재 화면에 '실제로 표시된' 페이지의 픽셀/PDF포인트 배율.
        크롭·쪽맞춤·축소를 모두 반영(전체화면은 크롭으로 글자가 확대되므로 전 페이지
        기준 배율을 쓰면 하이라이트 띠가 실제 글자보다 작아진다 → 실측 배율 사용)."""
        pw, ph = self._page_points()
        if ph <= 0:
            return 1.0
        vw, vh = self._crop_points()       # 260905: 크롭 후 남는 크기가 배율의 기준
        try:
            # 260905: 좌우 2쪽은 렌더가 기록한 쪽별 사각형이 곧 실측 배율
            if self._dual_mode:
                rect = self._dual_rects.get(int(self._page))
                if rect:
                    return max(0.05, rect[3] / vh)
            elif not self._page_is_split():
                pm = self._label.pixmap()
                if pm is not None and not pm.isNull():
                    return pm.height() / vh   # 실제 표시 배율(크롭 반영)
        except Exception:
            pass
        sw, sh = max(1, self.width()), max(1, self.height())
        if self._page_is_split():
            dpi = max(self._dpi_min, min(400, int(sw * 72.0 / vw)))
        else:
            dpi = max(self._dpi_min, min(400, int(min(sw * 72.0 / vw, sh * 72.0 / vh))))
        return dpi / 72.0

    def _avg_line_height_screen(self):
        """260611-5/83: 현재 페이지 텍스트 줄 높이 중앙값(실표시 px). 폴백=화면 2%."""
        try:
            cache = getattr(self, "_avg_lh_cache", {})
            key = (self._page, round(self._disp_px_per_pt(), 3))   # 배율 바뀌면 재계산
            if key in cache:
                return cache[key]
            pg = self._doc.doc.load_page(self._page)
            hs = []
            from viewer.text_extract2 import text_dict              # 261107-19: 그림을 풀지 않는다(응답성 SOT §6)
            for blk in text_dict(pg, raw=False).get("blocks", []):
                for ln in blk.get("lines", []):
                    b = ln.get("bbox", (0, 0, 0, 0))
                    if b[3] > b[1]:
                        hs.append(b[3] - b[1])
            if hs:
                hs.sort()
                med = hs[len(hs) // 2]
                val = max(6.0, med * self._disp_px_per_pt())
            else:
                val = max(8.0, self.height() * 0.02)
            cache[key] = val
            while len(cache) > AVG_LH_KEEP:          # 261207-7: 오래 넣은 것부터(dict 는 넣은 차례)
                cache.pop(next(iter(cache)))
            self._avg_lh_cache = cache
            return val
        except Exception:
            return max(8.0, self.height() * 0.02)

    def _clip_stroke_to_page(self, stroke):
        """260905(§4.1.2): 좌우 2쪽에서 반대 칸으로 넘어간 부분을 귀속된 쪽 영역으로 자른다."""
        if not self._dual_mode:
            return
        rect = stroke.get("rect")
        if not rect:
            return
        from PyQt6.QtCore import QPoint
        x0, y0, w, h = rect
        x1, y1 = x0 + w, y0 + h
        mk = (lambda x, y: QPoint(int(x), int(y))) if isinstance(stroke["points"][0], QPoint) else QPointF    # 확대 중이면 소수(§4.3)
        stroke["points"] = [mk(max(x0, min(x1, p.x())), max(y0, min(y1, p.y())))
                            for p in stroke.get("points", [])]

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            moved = self._drag_moved
            x = self._evt_pos(e).x()
            if self._zoom.release():          # 261211-209(§4.3)
                if not moved:
                    self._click_nav(x)
            elif self._tool == "erase":
                self._erasing = False
                if not moved:                 # 단순 클릭 → 탐색
                    self._click_nav(x)
            elif self._cur_stroke is not None:
                stroke = self._cur_stroke
                self._cur_stroke = None
                if moved and len(stroke["points"]) >= 2:
                    # 260905(§4.1.2): 좌우 2쪽이면 누른 쪽에 귀속(st["pg"])
                    self._clip_stroke_to_page(stroke)
                    self._strokes.setdefault(int(stroke.get("pg", self._page)),
                                             []).append(stroke)
                    self._draw_overlay.update()
                else:
                    self._click_nav(x)
            self._press_pos = None
            self._drag_moved = False
        super().mouseReleaseEvent(e)

    # --- 261025-3(발표 SOT §3.1): 왼쪽 뒤로 가기 영역 · '❮ 뒤로' 표시 ---
    @staticmethod
    def _clamp_back_zone(pct) -> int:
        try:
            v = int(pct)
        except (TypeError, ValueError):
            v = BACK_ZONE_DEFAULT
        return max(BACK_ZONE_MIN, min(BACK_ZONE_MAX, v))

    def _in_back_zone(self, x) -> bool:
        return x <= int(self.width() * self._back_zone_frac)

    def _click_nav(self, x) -> None:
        """클릭 한 번 = 탐색. 왼쪽 영역이면 이전 + '❮ 뒤로' 표시, 아니면 다음(표시 없음, 사용자 결정)."""
        if self._in_back_zone(x):
            self._prev()
            self._flash_back_hint()
        else:
            self._next()

    def _flash_back_hint(self) -> None:
        h = self._back_hint
        h.adjustSize()
        h.move(16, max(0, (self.height() - h.height()) // 2))
        h.show()
        h.raise_()
        self._back_hint_timer.start()

    def set_back_zone_pct(self, pct, emit: bool = True) -> None:
        """뒤로 가기 영역 폭(창 폭 %)을 바꾸고 기억한다(`backZoneChanged`)."""
        v = self._clamp_back_zone(pct)
        self._back_zone_frac = v / 100.0
        if emit:
            self.backZoneChanged.emit(v)

    # --- 261211-27·-28(발표 SOT §3.1): 메뉴 숫자 조절 중 영역 보기 — 한 곳 ---
    def _show_zone_preview(self, kind) -> None:
        self._zone_preview = kind
        self._zone_prev_timer.start()
        ov = getattr(self, "_draw_overlay", None)
        if ov is not None:
            ov.update()

    def _clear_zone_preview(self) -> None:
        if self._zone_preview is None:
            return
        self._zone_preview = None
        self._zone_prev_timer.stop()
        ov = getattr(self, "_draw_overlay", None)
        if ov is not None:
            ov.update()

    def _zone_preview_rect(self):
        """칠할 영역(창 px) — 뒤로 가기는 `_in_back_zone` 과 같은 식, 겹침은 렌더가 기록한 띠."""
        if self._zone_preview == "back":
            return QRectF(0, 0, int(self.width() * self._back_zone_frac), self.height())
        if self._zone_preview == "overlap" and self._page_is_split():
            r = self._ov_band_rect
            return self._zoom.view().mapRect(r) if r is not None else None
        return None

    def _paint_zone_preview(self, p) -> None:
        r = self._zone_preview_rect()
        if r is None or r.isEmpty():
            return
        p.save()
        p.fillRect(r, QColor(255, 196, 0, 90))
        pen = QPen(QColor(255, 196, 0, 230)); pen.setWidth(2)
        p.setPen(pen)
        p.drawRect(r.adjusted(1, 1, -1, -1))
        p.restore()

    # --- 261107-37(발표 SOT §6.2): 단어장 밑줄·뜻 풍선 — 쪽 pt → 화면 px 변환 하나 ---
    def _record_xf(self, page0, crop_xf, dx, dy, fx, fy, ox, oy, clip) -> None:
        """렌더가 픽스맵을 놓은 숫자 그대로: (크롭된 렌더 px) → +dx,dy(분할로 잘린 위쪽·2쪽 자리) → ×fx,fy(맞춤·채움) → +ox,oy(가운데)."""
        if crop_xf is None:
            return
        t = (crop_xf * QTransform.fromTranslate(dx, dy) * QTransform.fromScale(fx, fy)
             * QTransform.fromTranslate(ox, oy))
        self._page_xf[int(page0)] = (t, QRectF(clip))

    def set_vocab(self, on, emit: bool = True) -> None:
        """띠 '단어장' 켜기/끄기(기억 — `vocabChanged`). 켤 때 보관한 자료를 비워 새로 받는다."""
        self._vocab_on = bool(on)
        self._vocab_data = {}
        b = getattr(self, "_tb_vocab", None)
        if b is not None:
            if b.isChecked() != self._vocab_on:
                b.blockSignals(True); b.setChecked(self._vocab_on); b.blockSignals(False)
            self._paint_toggle(b, self._vocab_on)
        self._vocab_hover(None)
        self._vocab_load()
        if getattr(self, "_draw_overlay", None) is not None:
            self._draw_overlay.update()
        if emit:
            self.vocabChanged.emit(self._vocab_on)

    def _vocab_active(self) -> bool:
        return (self._vocab_on and self._vocab_resolver is not None and not self._armed
                and not getattr(self, "_photo", False))

    def _vocab_load(self) -> None:
        """보이는 쪽의 자료를 **쪽이 바뀔 때 한 번** 받아 둔다 — 마우스 이동 때는 부르지 않는다(응답성 SOT §4)."""
        if not self._vocab_active():
            return
        for pg in self._shown_pages():
            key = (str(self._path), int(pg))
            if key in self._vocab_data:
                continue
            try:
                self._vocab_data[key] = self._vocab_resolver(str(self._path), int(pg))
            except Exception:
                self._vocab_data[key] = None
        # 점검 261205-86 C7(§6.5 '메인 계산·보관'): 최근 SIDE_KEEP_PAGES 쪽만 — 보이는 쪽은 남긴다(넣은 차례 = 오래된 것부터)
        from viewer.widgets.pres_side_panel import SIDE_KEEP_PAGES
        shown = {(str(self._path), int(pg)) for pg in self._shown_pages()}
        for k in list(self._vocab_data):
            if len(self._vocab_data) <= SIDE_KEEP_PAGES:
                break
            if k not in shown:
                self._vocab_data.pop(k, None)

    def _vocab_boxes(self):
        """보이는 쪽의 단어 상자를 화면으로 — [(page0, lemma, level, 화면 QRectF)], 보이는 영역 밖은 뺀다."""
        if not self._vocab_active():
            return []
        out = []
        for pg in self._shown_pages():
            data = self._vocab_data.get((str(self._path), int(pg)))
            xf = self._page_xf.get(int(pg))
            if not data or xf is None:
                continue
            t, clip = xf
            for m in data.get("marks") or ():
                x0, y0, x1, y1, lemma = m[:5]
                r = t.mapRect(QRectF(float(x0), float(y0), float(x1) - float(x0), float(y1) - float(y0)))
                if clip.intersects(r):
                    out.append((int(pg), lemma, (m[5] if len(m) > 5 else None), r))
        return out

    def _paint_vocab_marks(self, p) -> None:
        """그리기 오버레이가 선보다 먼저 부른다. 모양(수준별 색·반투명·상자 바로 아래)은 본문과 **같은 함수**
        `vocab_marks.vocab_mark_line`(단어장 SOT §11.2) — 상자는 이미 화면 px 라 배율 1 로 넘긴다."""
        boxes = self._vocab_boxes()
        if not boxes:
            return
        from viewer.vocab_marks import vocab_mark_line
        p.save()
        for pg, _lemma, level, r in boxes:
            col, (lx0, ly, lx1, _ly), w = vocab_mark_line(r.left(), r.top(), r.right(), r.bottom(), 1.0, level)
            pen = QPen(col, w)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.setClipRect(self._page_xf[pg][1])
            p.drawLine(QPointF(lx0, ly), QPointF(lx1, ly))
        p.restore()

    def _vocab_hit(self, pos):
        """화면 좌표 → (page0, lemma, 화면 QRectF) 또는 None — 밑줄과 **같은 변환**(`_vocab_boxes`)으로 맞힌다."""
        x, y = float(pos.x()), float(pos.y())
        for pg, lemma, _level, r in self._vocab_boxes():
            if r.contains(QPointF(x, y)) and self._page_xf[pg][1].contains(QPointF(x, y)):
                return pg, lemma, r
        return None

    def _vocab_hover(self, pos) -> None:
        """pos=None 이면 숨긴다. 같은 단어 위에서는 타이머를 다시 걸지 않는다(머문 시간으로 띄운다)."""
        hit = self._vocab_hit(pos) if (pos is not None and self._vocab_active()) else None
        cur = self._vocab_tip_word
        if hit is None:
            self._vocab_tip_word = None
            self._vocab_tip_timer.stop()
            self._vocab_tip.hide()
            return
        if cur is not None and cur[0] == hit[0] and cur[1] == hit[1] and cur[2] == hit[2]:
            return
        self._vocab_tip_word = hit
        self._vocab_tip.hide()
        self._vocab_tip_timer.start()

    def _show_vocab_tip(self) -> None:
        w = self._vocab_tip_word
        if w is None or not self._vocab_active():
            return
        pg, lemma, r = w
        data = self._vocab_data.get((str(self._path), int(pg))) or {}
        text = (data.get("tips") or {}).get(lemma) or ""
        if not text:
            return
        tip = self._vocab_tip
        tip.setText(text)
        tip.setMaximumWidth(max(200, self.width() // 3))
        tip.adjustSize()
        gap = 6
        x = int(max(0, min(self.width() - tip.width(), r.left())))
        y = int(r.bottom() + gap)                      # 단어 바로 아래
        if y + tip.height() > self.height():           # 아래가 모자라면 위
            y = int(max(0, r.top() - gap - tip.height()))
        tip.move(x, y)
        tip.show()
        tip.raise_()

    # ===== 261205-9(발표 SOT §3 휠) =====
    def wheelEvent(self, e):
        """휠 아래/위 = `↓`/`↑`(다음/이전). 판정은 보통 화면 쪽 맞춤과 같은 `FitPageWheel`(입력 SOT §2.2).
        Ctrl+휠은 일부분 확대·축소(§4.3, 261211-209) — `FitPageWheel` 에 넣지 않고, Ctrl 을 뗀 뒤 남은 칸도 버린다."""
        self._auto_restart()                  # 261211-94(§6.9)
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._zoom.wheel(e)
            e.accept()
            return
        if self._zoom.eat_tail(e):
            e.accept()
            return
        if self._wheel.feed(e):
            e.accept()
        else:
            e.ignore()

    # ===== 261205-9(발표 SOT §6.5): 우측 패널 =====
    def _side_available(self) -> bool:
        return (self._side_text_resolver is not None and not getattr(self, "_photo", False))

    def _build_side_panel(self) -> None:
        from viewer.widgets.pres_side_panel import PresSidePanel
        kind, font, pin, tr_dir = self._side_opts
        sp = PresSidePanel(self, kind=kind, font=font, pin=pin)
        sp.tr_pane.set_direction(tr_dir)
        sp.lineActivated.connect(self._side_goto)
        sp.pageBrowse.connect(self._side_browse_step)
        sp.optionsChanged.connect(self._side_opts_changed)
        sp.currentChanged.connect(self._side_mark_update)   # 261205-24: 링크 밑줄
        sp.pageEdge.connect(self._side_edge)                 # 261205-28: 글 끝에서 휠 — 앞·뒤 쪽
        self._side = sp
        if self._side_on and sp.pinned() and self._side_available():
            self._side_show()

    def _side_opts_changed(self, d) -> None:
        self._side_sync(force=True)
        self.sideOptionsChanged.emit(dict(d))

    def set_side_panel(self, on, emit: bool = True) -> None:
        """띠 '우측 패널' 켜기/끄기(기억 — `sidePanelChanged`). 끄면 펼친 패널도 닫는다."""
        self._side_on = bool(on) and self._side_available()
        b = getattr(self, "_tb_side", None)
        if b is not None:
            if b.isChecked() != self._side_on:
                b.blockSignals(True); b.setChecked(self._side_on); b.blockSignals(False)
            self._paint_toggle(b, self._side_on)
        sp = getattr(self, "_side", None)
        if sp is not None:
            if not self._side_on:
                sp._hide_timer.stop()
                if sp.isVisible():
                    sp.hide()
                    self._render()
            elif sp.pinned():
                self._side_show()
        if emit:
            self.sidePanelChanged.emit(self._side_on)

    def _side_reserve(self) -> int:
        """핀으로 고정해 펼친 패널의 폭 — 그만큼 발표 화면을 왼쪽에 그린다(패널이 쪽을 가리지 않게)."""
        sp = getattr(self, "_side", None)
        # 261205-28: 펼쳤는지(isHidden)로 센다 — 창이 숨은 채 크기를 받는 동안 isVisible 은 거짓이라 여백이 0 으로 남았다
        if sp is None or not self._side_on or not sp.pinned() or sp.isHidden():
            return 0
        return sp.width()

    def _side_reserve_changed(self) -> None:
        """패널의 핀이 바뀌었다 — 켜졌으면 펼친 채로, 렌더 폭을 다시."""
        sp = getattr(self, "_side", None)
        if sp is not None and self._side_on and sp.pinned() and not sp.isVisible():
            self._side_show()
            return
        self._side_apply_margin()
        self._render()

    def _side_apply_margin(self) -> None:
        lay = self.layout()
        if lay is not None:
            lay.setContentsMargins(0, 0, self._side_reserve(), 0)   # 라벨(AlignCenter)이 남은 자리 가운데에

    def _side_place(self) -> None:
        sp = getattr(self, "_side", None)
        if sp is None:
            return
        from viewer.widgets.pres_side_panel import SIDE_W_FRAC
        w = max(240, int(self.width() * SIDE_W_FRAC))
        sp.setGeometry(max(0, self.width() - w), 0, w, self.height())
        self._side_apply_margin()

    def _side_show(self) -> None:
        sp = getattr(self, "_side", None)
        if sp is None or not self._side_on:
            return
        self._side_place()
        sp.show()
        sp.raise_()
        self._side_apply_margin()
        if sp.pinned():
            self._render()                    # 렌더 끝에 _side_after_render 가 내용을 맞춘다
        else:
            self._side_sync(force=True)

    def _side_on_mouse(self, pos) -> None:
        """발표 창 위 마우스 이동(패널 밖) — 오른쪽 끝이면 펼치고, 펼친 패널은 잠시 뒤 접고(핀 없을 때), 마우스 구역의 줄을 패널에."""
        sp = getattr(self, "_side", None)
        if sp is None or not self._side_on or pos is None:
            return
        from viewer.widgets.pres_side_panel import SIDE_EDGE_PX
        if not sp.isVisible():
            if pos.x() >= self.width() - SIDE_EDGE_PX:
                self._side_mouse = pos
                self._side_show()
            return
        if not sp.pinned() and not sp._hide_timer.isActive():
            sp._hide_timer.start()
        self._side_mouse = pos
        self._side_hold = None                # 발표 화면 위로 돌아왔다 — 다시 마우스 구역을 따른다
        self._side_sync()

    def _side_after_render(self) -> None:
        sp = getattr(self, "_side", None)
        if sp is None:
            return
        if self._side_seen_page != (str(self._path), self._page):
            self._side_seen_page = (str(self._path), self._page)
            self._side_browse = None          # 발표 쪽이 바뀌면 다시 따라간다
        if sp.isVisible():
            self._side_sync()

    def _side_target_page(self) -> int:
        if self._side_browse is not None:
            return int(self._side_browse)
        if getattr(self, "_read_page", None) is not None:
            return int(self._read_page)       # 261205-73(§6.8): 읽는 중 — 패널도 읽는 쪽
        shown = self._shown_pages()
        if self._dual_mode and self._side_mouse is not None:
            pg = self._stroke_page_at(self._zoom.to_fit(self._side_mouse))       # 좌우 2쪽 — 마우스가 있는 쪽
            if pg in shown:
                return int(pg)
        return int(shown[0]) if shown else int(self._page)

    def _side_sync(self, force: bool = False) -> None:
        """패널이 보여야 할 쪽의 내용을 넣고(받아 둔 것이 없으면 받기), 마우스 구역의 줄을 현재 줄로."""
        sp = getattr(self, "_side", None)
        if sp is None or self._armed or not (sp.isVisible() or getattr(self, "_read_side", False)):
            return                            # 261205-73(§6.8): 번역문으로 읽는 중이면 접혀 있어도
        pg = self._side_target_page()
        key = (str(self._path), pg)
        if force or sp.page() != pg or getattr(self, "_side_filled", None) != key:
            self._side_load(pg)
        self._side_follow()

    def _side_load(self, pg: int) -> None:
        sp = self._side
        key = (str(self._path), int(pg))
        # 261205-32(점검 L2·M8): 단어장은 보는 종류가 단어장일 때만 받는다 — 종류를 바꾸면 _side_opts_changed → 다시 여기
        if sp.kind() == "vocab" and key not in self._side_vrows:
            data = None
            if self._side_vocab_resolver is not None:
                try:
                    data = self._side_vocab_resolver(str(self._path), int(pg))     # 쪽이 바뀔 때 한 번(DB 허용)
                except Exception:
                    data = None
            self._side_vrows[key] = (None if data is None else
                                     [(str(d.get("text") or d.get("lemma") or ""), self._side_qrect(d.get("rect")))
                                      for d in data])
            self._side_trim(self._side_vrows)
        if key not in self._side_rows:
            self._side_rows[key] = None       # 받는 중
            self._side_filled = None
            sp.set_busy(int(pg), tr('p.{page} 읽는 중…').format(page=int(pg) + 1))
            try:
                self._side_text_resolver(str(self._path), int(pg),
                                         lambda rows, remember=True, k=key: self._side_got(k, rows, remember))
            except Exception:
                self._side_got(key, [], False)
            return
        if self._side_rows[key] is None:
            return                            # 아직 받는 중
        self._side_fill(key)

    def _side_rot(self, page0):
        """261205-32(점검 L2): 쪽을 한 번 열어 회전 행렬 — 돌지 않은 쪽이면 None(사각형마다 쪽을 열지 않는다)."""
        try:
            pg = self._doc.doc.load_page(int(page0))
            return pg.rotation_matrix if pg.rotation else None
        except Exception:
            return None

    def _side_qrect(self, r, rot=None):
        if not r:
            return None
        try:
            x0, y0, x1, y1 = (float(v) for v in tuple(r)[:4])
        except Exception:
            return None
        if rot is not None:
            # 텍스트 줄 상자는 회전 전 쪽 pt — 표시 쪽 pt 로(§6.2 변환의 입력과 같은 좌표)
            try:
                import fitz
                rr = fitz.Rect(x0, y0, x1, y1) * rot
                rr.normalize()
                x0, y0, x1, y1 = rr.x0, rr.y0, rr.x1, rr.y1
            except Exception:
                pass
        return QRectF(x0, y0, x1 - x0, y1 - y0)

    def _side_trim(self, cache: dict) -> None:
        """261205-32(점검 L2): 쪽 보관은 최근 SIDE_KEEP_PAGES 쪽만 — 지금 패널 쪽·받는 중(None)은 남긴다."""
        from viewer.widgets.pres_side_panel import SIDE_KEEP_PAGES
        keep = {getattr(self, "_side_filled", None)}
        for k in list(cache):
            if len(cache) <= SIDE_KEEP_PAGES:
                break
            if k in keep or (cache is self._side_rows and cache.get(k, 0) is None):
                continue
            cache.pop(k, None)
            if cache is self._side_rows:
                self._side_lines.pop(k, None)
                self._side_raw.pop(k, None)

    def _side_got(self, key, rows, remember) -> None:
        """공급자가 줄을 다 뽑았다(배경 → 메인) — 보관하고, 패널이 그 쪽을 보고 있으면 넣는다."""
        if getattr(self, "_side", None) is None:
            return
        if rows is None:                  # 261205-18: 더 새 쪽에 밀려 뽑지 않았다 — 다음에 다시 받게 '받는 중' 을 푼다
            if self._side_rows.get(key, 0) is None:
                self._side_rows.pop(key, None)
                # 261205-82(점검 261205-81 J4 ①): 접힌 채 읽는 중(_read_side)도 — 읽는 쪽이면 다시 받는다
                if (self._side.isVisible() or self._read_side) and key == (str(self._path), self._side_target_page()):
                    self._side_load(key[1])   # 그 사이 다시 이 쪽으로 왔다
            return
        out, lines = [], []
        rot = self._side_rot(key[1]) if key[0] == str(self._path) else None    # 쪽은 한 번만 연다(L2)
        for r in rows or []:
            t = str((r or {}).get("text") or "")
            if not t.strip():
                continue
            qr = self._side_qrect(r.get("rect"), rot)
            out.append((t, qr))
            # 261205-24: 링크 밑줄은 글줄마다 — 이은 줄은 원래 줄 사각형 모두(텍스트 창 SOT §11.6 `rects`)
            lr = [self._side_qrect(x, rot) for x in (r.get("rects") or ())]
            lines.append([x for x in lr if x is not None] or ([qr] if qr is not None else []))
        self._side_rows.pop(key, None)        # 새로 받은 쪽은 맨 뒤(최근)로
        self._side_rows[key] = out
        self._side_lines[key] = lines
        self._side_raw[key] = [r for r in (rows or []) if str((r or {}).get("text") or "").strip()]   # 261205-73(§6.8)
        self._side_trim(self._side_rows)
        try:
            self._side.tr_pane.set_remember(bool(remember))
        except Exception:
            pass
        if (self._side.isVisible() or self._read_side) \
                and key == (str(self._path), self._side_target_page()):
            self._side_fill(key)
            self._side_follow()

    def side_refetch(self, keys) -> None:
        """261205-32(점검 M7): 색인 중(표 인식 미룸) 받은 쪽들 — 보관을 버리고, 패널이 보는 쪽이면 지금 다시 받는다.
        다시 받는 동안 패널은 앞 글을 그대로 둔다(안내로 지우지 않는다)."""
        sp = getattr(self, "_side", None)
        if sp is None:
            return
        # 261205-82(§6.8, 점검 261205-81 J4 ①): 접힌 채 번역문으로 읽는 중이면 읽는 쪽도 '보는 쪽' — 버리지 않고 다시 받는다
        #   (버리면 번역 출처 page() 가 −1 이 되어 30초 무음 뒤 원문으로 물러섰다)
        cur = (str(self._path), self._side_target_page()) if (sp.isVisible() or self._read_side) else None
        for k in keys or ():
            k = (str(k[0]), int(k[1]))
            if self._side_rows.get(k, 0) is None:
                continue                      # 받는 중 — 그 결과가 곧 온다
            if k == cur and k in self._side_rows:
                try:
                    self._side_text_resolver(k[0], k[1],
                                             lambda rows, remember=True, kk=k: self._side_got(kk, rows, remember))
                except Exception:
                    pass
                continue
            self._side_rows.pop(k, None)
            self._side_lines.pop(k, None)
            self._side_raw.pop(k, None)

    def _side_fill(self, key) -> None:
        rows = self._side_rows.get(key) or []
        vrows = self._side_vrows.get(key)
        self._side.set_content(key[1], [t for t, _r in rows], None if vrows is None else [t for t, _r in vrows])
        self._side_filled = key

    def _side_follow(self) -> None:
        """마우스 구역의 줄 — 화면 px 를 §6.2 의 변환으로 거꾸로 표시 쪽 pt 로 옮겨 가장 가까운 줄. 보이는 영역 밖 줄은 고르지 않는다."""
        sp = self._side
        key = getattr(self, "_side_filled", None)
        if key is None or key[0] != str(self._path):
            return
        pg = key[1]
        land = getattr(self, "_side_land", None)
        if land is not None and land[0] == key:   # 261205-28: 줄 끝을 넘어 온 쪽 — 첫·끝 줄
            self._side_land = None
            its = self._side_vrows.get(key) if sp.kind() == "vocab" else self._side_rows.get(key)
            if its:
                self._side_hold = (key, 0 if land[1] == "first" else len(its) - 1)
        rrow = getattr(self, "_read_row", None)
        rd = getattr(self, "_read_mark", None)
        if rd is not None and int(rd[0]) == pg and (rrow is None or rrow[0] != key):
            # 261205-76: 읽는 문장이 패널이 채워지기 전에 왔다(쪽을 넘긴 직후) — 채워진 지금 걸친 줄을 다시 찾는다
            row, n = self._read_rows_of(key, rd[1])
            rrow = self._read_row = (key, row, n) if row is not None else None
        if rrow is not None and rrow[0] == key:
            sp.set_current(rrow[1], rrow[2])  # 261205-73(§6.8): 읽는 줄 — 마우스 구역보다 먼저(261205-76: 걸친 줄 전부)
            return
        hold = getattr(self, "_side_hold", None)
        if hold is not None and hold[0] == key:
            sp.set_current(hold[1])           # 방금 누른 줄 — 마우스가 발표 화면으로 돌아올 때까지
            return
        items = self._side_vrows.get(key) if sp.kind() == "vocab" else self._side_rows.get(key)
        xf = self._page_xf.get(int(pg))
        if not items or xf is None:
            return
        t, clip = xf
        vis = []
        for i, (_txt, r) in enumerate(items):
            if r is None:
                continue
            sr = t.mapRect(r)
            if clip.intersects(sr):
                vis.append((i, r))
        if not vis:
            return
        pos = self._side_mouse
        best = vis[0][0]
        if pos is not None and clip.contains(QPointF(pos)):
            inv, ok = t.inverted()
            if ok:
                pt = inv.map(QPointF(pos))
                bd = None
                for i, r in vis:
                    dx = max(r.left() - pt.x(), 0.0, pt.x() - r.right())
                    dy = max(r.top() - pt.y(), 0.0, pt.y() - r.bottom())
                    d = dx * dx + dy * dy
                    if bd is None or d < bd:
                        best, bd = i, d
        sp.set_current(best)

    def _side_mark_update(self) -> None:
        """261205-24(§6.5): 패널 현재 줄·보임이 바뀌었다 — 그리기 층을 다시(링크 밑줄).
        261205-32(점검 L2): 층 전체가 아니라 앞 밑줄·새 밑줄 자리만 다시 그린다(단어장 밑줄·획을 줄마다 다시 그리지 않게)."""
        ov = getattr(self, "_draw_overlay", None)
        if ov is None:
            return
        from PyQt6.QtCore import QRect
        from PyQt6.QtGui import QRegion
        from viewer.widgets.pres_side_panel import SIDE_MARK_PX
        pad = SIDE_MARK_PX + 3
        now = [sr.toAlignedRect().adjusted(-pad, -pad, pad, pad) for sr, _clip in self._side_mark_rects()]
        # 261205-71(§6.5): 옛 밑줄 = 실제로 그린 자리(_paint_side_mark 가 적음) — 여기서 계산한 자리를 적으면
        #   반쪽·쪽이 바뀌는 순간 옛 변환으로 계산돼, 다음 이동에서 엉뚱한 자리만 지우고 실제 밑줄이 남았다
        old = list(getattr(self, "_side_mark_last", []))
        reg = QRegion()
        for r in old + now:
            reg = reg.united(QRegion(QRect(r)))
        if not reg.isEmpty():
            ov.update(reg)

    def _side_mark_rects(self) -> list:
        """링크 밑줄을 그을 화면 사각형들 — 패널이 보이고, 패널이 보는 쪽이 지금 화면에 있을 때만.
        261205-73(§6.8): 읽는 중이면 읽는 문장 자리(패널이 접혀 있어도) — 파란 줄이 읽는 자리를 따라간다."""
        rd = getattr(self, "_read_mark", None)
        if rd is not None:
            xf = None if self._armed else self._page_xf.get(int(rd[0]))
            if xf is None:
                return []
            t, clip = xf
            return [(t.mapRect(r), clip) for r in rd[1] if clip.intersects(t.mapRect(r))]
        sp = getattr(self, "_side", None)
        if sp is None or not self._side_on or not sp.isVisible() or self._armed:
            return []
        key = getattr(self, "_side_filled", None)
        i = sp.current()
        if key is None or key[0] != str(self._path) or i < 0 or sp.page() != key[1]:
            return []
        xf = self._page_xf.get(int(key[1]))
        if xf is None:
            return []
        if sp.kind() == "vocab":
            items = self._side_vrows.get(key) or []
            rs = [items[i][1]] if i < len(items) else []
        else:
            lines = self._side_lines.get(key) or []
            rs = lines[i] if i < len(lines) else []
        t, clip = xf
        out = []
        for r in rs:
            if r is None:
                continue
            sr = t.mapRect(r)
            if clip.intersects(sr):
                out.append((sr, clip))
        return out

    def _paint_side_mark(self, p) -> None:
        """261205-24(§6.5, 사용자 지시 '하이퍼링크로 표시'): 패널 현재 줄의 글줄마다 바로 아래 파랑 밑줄 — 칠·상자 없음."""
        boxes = self._side_mark_rects()
        from viewer.widgets.pres_side_panel import SIDE_MARK_COLOR, SIDE_MARK_PX
        pad = SIDE_MARK_PX + 3
        # 261205-71(§6.5): 실제로 그린 자리를 적어 둔다 — 다음 옮김이 이 자리를 지운다(_side_mark_update)
        self._side_mark_last = [sr.toAlignedRect().adjusted(-pad, -pad, pad, pad) for sr, _clip in boxes]
        if not boxes:
            return
        from viewer.theme import LINK_BLUE_ON_DARK
        p.save()
        # 261205-33(§6.7·디자인 SOT §2.5): 어두운 쪽 위에서는 다크 짝 파랑
        pen = QPen(QColor(LINK_BLUE_ON_DARK if getattr(self, "_pcolor", "") == "dark" else SIDE_MARK_COLOR), SIDE_MARK_PX)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        for sr, clip in boxes:
            p.setClipRect(clip)
            y = sr.bottom() + SIDE_MARK_PX
            p.drawLine(QPointF(sr.left(), y), QPointF(sr.right(), y))
        p.restore()

    # ---------- 261205-73(§6.8): 띠 '본문 읽기' — 읽기 대상(pres_read.PresReadTarget)이 부른다 ----------
    def set_read_button(self, btn) -> None:
        """띠 첫 줄 '우측 패널' 다음에 읽기 분할 단추를 끼운다(사진 슬라이드쇼에는 없다)."""
        self._tb_read = btn
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setStyleSheet(TB_SPLIT_CSS)
        row = self._tb_row1
        row.insertWidget(row.indexOf(self._tb_side) + 1, btn)

    def read_set_page(self, page0) -> None:
        """읽는 쪽 — 화면에 없으면 그 쪽으로(좌우 2쪽 펼침에 들면 그대로). 패널도 이 쪽을 본다."""
        self._read_page = None if page0 is None else int(page0)
        if page0 is None:
            return
        if int(page0) not in self._shown_pages():
            self._go(int(page0))
        self._side_browse = None
        self._side_sync(force=False)

    def _read_qrects(self, pg: int, rects) -> list:
        rot = self._side_rot(pg)
        return [q for q in (self._side_qrect(r, rot) for r in rects) if q is not None]

    def read_start_ok(self, page0, rects) -> bool:
        """261205-76(§6.8 '시작 자리', 사용자 결정 '보이는 반쪽 첫 문장부터'): 상하 2분할 **아래 반쪽**이 보이면
        그 반쪽에 든 문장만 참 — 읽기가 그 첫 문장부터 시작해 화면이 위로 돌아가지 않는다. 그 밖은 늘 참(쪽 처음부터)."""
        pg = int(page0)
        if pg != self._page or not self._page_is_split() or self._split_half != 1:
            return True
        xf = self._zoom.fit_xf(pg)            # 261211-209(§4.3): 반쪽 판정은 확대 전 좌표로
        qs = self._read_qrects(pg, rects or ())
        if xf is None or not qs:
            return True
        return self._read_in_bottom(pg, xf, qs[0])   # 261205-85·-87: 반쪽 경계 판정은 한 곳

    @staticmethod
    def _read_line_shown(xf, q) -> bool:
        """261205-85(§6.8 '따라 이동'): 줄(표시 쪽 pt 상자)이 지금 반쪽에 **온전히** 보이나 — 글자가 경계에 걸려 일부만
        보이면 거짓(그 줄은 다른 반쪽 몫). 위·아래만 본다(좌우는 크롭과 무관하게 반쪽이 같다). 1px 여유."""
        t, clip = xf
        sr = t.mapRect(q)
        return sr.top() >= clip.top() - 1.0 and sr.bottom() <= clip.bottom() + 1.0

    def _read_in_bottom(self, pg: int, xf, q) -> bool:
        """261205-87(점검 261205-86 D1 사용자 결정 '판정 고치기', §6.8 '시작 자리'): 아래 반쪽이 보일 때 그 줄이 아래 반쪽 몫인가 —
        아래 반쪽에 온전히 보이거나, **위 반쪽에 온전히 들지 않는** 줄. 겹침이 줄 높이보다 작으면(0% 등) 경계 줄은 두 반쪽
        모두에서 잘리는데, 위 반쪽 몫이 아니므로 아래 반쪽 몫이다(종전에는 두 반쪽 모두 '잘림' 이라 건너뜀)."""
        if self._read_line_shown(xf, q):
            return True
        sp = getattr(self, "_split_px", None)
        cm = self._crop_meta.get(int(pg))
        if sp is None or cm is None or sp[0] != int(pg):
            return False
        return cm.mapRect(q).bottom() > sp[1] + 1.0      # 위 반쪽 끝(크롭 렌더 px) 밑으로 나감 — 위 반쪽 몫 아님

    def _read_rows_of(self, key, qs) -> tuple:
        """261205-76(§6.8, 사용자 결정 '패널도 걸친 줄 전부 칠함'): 읽는 문장이 걸친 패널 줄 (첫 줄, 줄 수) — 없으면 (None, 1).
        종전에는 첫 자리와 겹치는 첫 줄 하나라, 원문 밑줄(문장의 모든 줄)과 패널 범위가 달랐다.
        이웃 줄과 가장자리만 닿는 것은 빼고(겹친 높이가 낮은 쪽 높이의 READ_ROW_OVERLAP 이상일 때만) 센다."""
        hit = []
        for i, ls in enumerate(self._side_lines.get(key) or []):
            for l in ls:
                if l is None:
                    continue
                if any(l.intersected(q).height() >= READ_ROW_OVERLAP * max(1e-6, min(l.height(), q.height())) for q in qs):
                    hit.append(i)
                    break
        return (hit[0], hit[-1] - hit[0] + 1) if hit else (None, 1)

    def read_sel_hint(self, page0):
        """261211-1(§6.8 '고른 줄부터', 사용자 재요청): 우측 패널에서 누른(↑↓ 로 옮긴) 줄이 이 쪽이면 (그 줄의 쪽 pt 상자들, 원문 글).
        패널 현재 줄은 마우스 구역을 따라 늘 바뀌므로 그것이 아니라 **고른 줄**만 — 한 번 쓰면 버린다(다음 ▶ 는 종전 규칙)."""
        pk, self._side_pick = self._side_pick, None
        if pk is None or pk[0] != (str(self._path), int(page0)):
            return None
        raw = self._side_raw.get(pk[0]) or []
        if not (0 <= pk[1] < len(raw)):
            return None
        r = raw[pk[1]] or {}
        rcs = [tuple(x) for x in (r.get("rects") or ([r["rect"]] if r.get("rect") else [])) if x]
        return (rcs, str(r.get("text") or "")) if rcs else None

    def read_mark(self, page0, rects, dur=None) -> None:
        """읽는 문장 자리(회전 전 쪽 pt 상자들) — 파란 줄을 옮기고, 상하 2분할이면 보이는 반쪽으로, 패널 현재 줄도.
        dur — 이 문장의 예상 읽기 시간(초). 위 반쪽에서 뒤 줄이 경계에 잘렸으면 그 줄에 닿을 때쯤 아래 반쪽으로(261205-85)."""
        t_ = getattr(self, "_read_half_timer", None)
        if t_ is not None:
            t_.stop()
        if page0 is None or not rects:
            if self._read_mark is not None or self._read_row is not None:
                self._read_mark = None
                self._read_row = None
                self._side_mark_update()
            return
        pg = int(page0)
        qs = self._read_qrects(pg, rects)
        self._read_mark = (pg, qs) if qs else None
        if qs and pg == self._page and self._page_is_split():
            xf = self._zoom.fit_xf(pg)        # 261211-209(§4.3): 확대로 안 보이는 줄을 '다른 반쪽' 으로 보지 않게
            if xf is not None and self._split_half == 0:
                # 261205-85(§6.8, 사용자 결정 '위에서 시작, 잘린 줄에서 넘김'): 위 반쪽 몫은 **온전히** 보이는 줄만
                shown = [self._read_line_shown(xf, q) for q in qs]
                if not shown[0]:
                    self._split_half = 1                  # 첫 줄이 잘렸거나 경계 밑 — 읽기 전에 아래 반쪽으로
                    self._render()
                elif not all(shown) and dur:
                    k = shown.index(False)
                    tot = sum(q.width() for q in qs)
                    frac = (sum(q.width() for q in qs[:k]) / tot) if tot > 0 else 1.0
                    self._read_half_later(float(dur) * frac)
            elif xf is not None and not self._read_in_bottom(pg, xf, qs[0]):
                self._split_half = 1 - self._split_half   # 아래 반쪽인데 읽는 줄이 위 반쪽 몫이다(-87 같은 판정)
                self._render()
        key = (str(self._path), pg)
        row, n = self._read_rows_of(key, qs)
        self._read_row = (key, row, n) if row is not None else None
        sp = getattr(self, "_side", None)
        if sp is not None and row is not None and getattr(self, "_side_filled", None) == key:
            sp.set_current(row, n)
        self._side_mark_update()

    def _read_half_later(self, sec: float) -> None:
        """261205-85: 읽는 자리가 잘린 줄에 닿을 때쯤(sec 뒤) 아래 반쪽으로 — 그때도 같은 문장·같은 쪽·위 반쪽일 때만."""
        from PyQt6.QtCore import QTimer
        t_ = getattr(self, "_read_half_timer", None)
        if t_ is None:
            t_ = self._read_half_timer = QTimer(self)
            t_.setSingleShot(True)
            t_.timeout.connect(self._read_half_due)
        self._read_half_for = self._read_mark
        t_.start(max(0, int(sec * 1000)))

    def _read_half_due(self) -> None:
        rd = self._read_mark
        if rd is None or rd is not getattr(self, "_read_half_for", None):
            return
        if int(rd[0]) == self._page and self._page_is_split() and self._split_half == 0:
            self._split_half = 1
            self._render()
            self._side_mark_update()

    def read_end(self) -> None:
        """읽기가 멈췄다 — 읽는 쪽·자리·패널 줄을 지운다(패널은 다시 마우스 구역을 따른다)."""
        t_ = getattr(self, "_read_half_timer", None)
        if t_ is not None:
            t_.stop()
        had = self._read_mark is not None
        reading = self._read_page is not None
        self._read_page = None
        self._read_side = False
        self._read_mark = None
        self._read_row = None
        if had:
            self._side_mark_update()
        if reading:
            self._auto_restart()                # 261211-94(§6.9): 읽기가 멈추면 자동 넘김 간격을 처음부터

    def _side_key_step(self, d: int) -> bool:
        """261205-25(§6.5 '키 ↑↓'): 패널이 펼쳐져 있으면 현재 줄을 한 줄 옮기고 True(쪽 넘김 없음).
        끝에서는 머문다. 상하 2분할에서 그 줄이 다른 반쪽이면 반쪽만 바꾼다(같은 쪽 안)."""
        sp = getattr(self, "_side", None)
        if sp is None or not self._side_on or not sp.isVisible() or self._armed:
            return False
        key = getattr(self, "_side_filled", None)
        if key is None or key[0] != str(self._path):
            return True                       # 받는 중 — 그래도 넘기지 않는다
        items = self._side_vrows.get(key) if sp.kind() == "vocab" else self._side_rows.get(key)
        if not items:
            return True
        n, i = len(items), sp.current()
        if 0 <= i < n and not (0 <= i + d < n):
            self._side_cross(key, d)          # 261205-28: 끝·첫 줄을 넘음 — 다음·앞 쪽
            return True
        j = (0 if d > 0 else n - 1) if not (0 <= i < n) else i + d
        self._side_hold = (key, int(j))       # 누른 줄처럼 붙잡아 둔다(마우스가 발표 화면에 오면 풀림)
        self._side_pick = (key, int(j)) if sp.kind() != "vocab" else None    # 261211-1: ▶ 가 이 줄부터
        sp.set_current(j)
        r = items[j][1]
        if r is not None and int(key[1]) == self._page and self._page_is_split():
            xf = self._zoom.fit_xf(key[1])    # 261211-209(§4.3)
            if xf is not None and not xf[1].contains(xf[0].mapRect(r).center()):
                self._split_half = 1 - self._split_half
                self._render()
        return True

    def _side_edge(self, d: int) -> None:
        """261205-28: 패널 글 칸이 끝·처음까지 스크롤된 뒤의 휠 — 키 ↑↓ 가 줄 끝을 넘을 때와 같다."""
        key = getattr(self, "_side_filled", None)
        sp = getattr(self, "_side", None)
        if key is None or sp is None or not sp.isVisible() or key[0] != str(self._path) \
                or not self._side_cross(key, d):
            if sp is not None:
                sp.edge_cancel()              # 261205-34: 넘어가지 않았다 — 패널의 넘김 기다림을 푼다

    def _side_cross(self, key, d: int) -> None:
        """261205-28(§6.5 '키 ↑↓'): 패널 쪽의 다음·앞 쪽으로 — 그 쪽이 발표에 보이던 쪽이면 발표도 간다
        (앞 쪽이면 상하 2분할 아래 반쪽, 좌우 2쪽의 같은 펼침이면 발표는 그대로). 패널 현재 줄은 새 쪽 첫·끝 줄. 파일 끝이면 머문다."""
        nxt = self._visible_step(int(key[1]), 1 if d > 0 else -1)
        if nxt is None:
            return False
        nxt = int(nxt)
        self._side_land = ((str(self._path), nxt), "first" if d > 0 else "last")
        self._side_hold = None
        shown = self._shown_pages()
        if int(key[1]) in shown and nxt not in shown:
            self._go(nxt)
            if d < 0 and self._page_is_split() and self._split_half != 1:
                self._split_half = 1
                self._render()
            if self._dual_mode:
                self._side_browse = nxt
        else:
            self._side_browse = nxt           # 같은 펼침의 다른 쪽·패널만 다른 쪽을 보는 중
        self._side_sync(force=True)
        return True

    def _side_browse_step(self, d: int) -> None:
        """패널 ‹ › — 패널만 앞·뒤 쪽(발표 화면은 그대로, 사용자 결정)."""
        sp = getattr(self, "_side", None)
        if sp is None:
            return
        base = sp.page() if sp.page() >= 0 else self._page
        nxt = self._visible_step(int(base), 1 if d > 0 else -1)
        if nxt is None:
            return
        self._side_browse = int(nxt)
        self._side_sync(force=True)

    def _side_goto(self, page0: int, i: int) -> None:
        """패널 줄을 눌렀다 → 발표 화면이 그 자리로(다른 쪽이면 그 쪽, 상하 2분할이면 그 줄이 보이는 반쪽).
        발표 화면 표시는 링크 밑줄 하나(§6.5 링크 표시, 261205-24) — 칠·상자는 없다."""
        sp = self._side
        key = (str(self._path), int(page0))
        items = self._side_vrows.get(key) if sp.kind() == "vocab" else self._side_rows.get(key)
        r = items[i][1] if (items and 0 <= i < len(items)) else None
        self._side_browse = None
        self._side_hold = (key, int(i))
        self._side_pick = (key, int(i)) if sp.kind() != "vocab" else None    # 261211-1: ▶ 가 이 줄부터
        if int(page0) not in self._shown_pages():
            self._go(int(page0))
        if r is not None and self._page_is_split() and int(page0) == self._page:
            xf = self._zoom.fit_xf(page0)     # 261211-209(§4.3)
            if xf is not None:
                t, clip = xf
                if not clip.contains(t.mapRect(r).center()):
                    self._split_half = 1 - self._split_half
                    self._render()
        self.setFocus()

    # ===== 261211-31(발표 SOT §6.9): 보기 묶음 — 우클릭 메뉴·띠 톱니 메뉴 한 함수 =====
    def _add_view_items(self, menu) -> None:
        """상하 2분할 / 중앙겹침 / 좌우 2쪽 / 맞쪽 / 화면 채움 / 보기 크롭 설정 / 뒤로 가기 영역 설정 / 발표시간 설정 / 타이머 시작시 녹화시작.
        켜고 끄는 항목은 모두 메뉴의 체크 항목(✓ 칸·글 시작이 '선 남김'·'타이머…' 와 한 줄 — 261211-27 보완, 사용자 지시 '체크버튼과 좌측 정렬 통일'),
        숫자칸 줄(중앙겹침·뒤로 가기 영역 설정)만 위젯 줄이며 글 시작을 보통 항목 글에 맞춘다(`_align_menu_rows`).
        동작은 항목 신호에 바로 잇는다(두 메뉴가 따로 놀지 않게). 숫자칸을 바꾸는 동안 그 영역을 칠한다(§3.1, 261211-27·-28)."""
        from PyQt6.QtWidgets import QWidgetAction, QWidget, QHBoxLayout, QLabel
        rows = []

        def _num_row(text, name, spin):
            w = QWidget()
            hb = QHBoxLayout(w); hb.setContentsMargins(_MENU_INDENT_CACHE.get("x", MENU_TEXT_INDENT), 3, 14, 3); hb.setSpacing(8)
            lb = QLabel(text); lb.setObjectName(name)
            hb.addWidget(lb); hb.addWidget(spin); hb.addStretch(1)
            w.setStyleSheet("QWidget{color:#f0f0f0;background:transparent;} QLabel{color:#f0f0f0;}")
            wa = QWidgetAction(menu); wa.setDefaultWidget(w); menu.addAction(wa)
            rows.append(hb)

        def _check(text, on, slot, tip=None):
            a = menu.addAction(text)
            a.setCheckable(True); a.setChecked(bool(on))
            if tip:
                a.setToolTip(tip)
            a.toggled.connect(slot)
            return a
        menu.setToolTipsVisible(True)
        video = self._is_video_now()           # 261211-116(§6.4): 동영상 칸에는 PDF 전용 넷(2분할·중앙겹침·좌우 2쪽·맞쪽)을 넣지 않는다
        if not video:
            self._add_layout_items(menu, _check, _num_row)
        # 260905(§4.1.3): 화면 채움(비율 변경)
        _check(tr("화면 채움 (비율 변경)"), self._fill_screen, self.set_fill_screen,
               tr("페이지 비율을 무시하고 화면을 꽉 채웁니다. 저장하지 않습니다(기본 꺼짐)."))
        self._add_crop_and_more(menu, _check, _num_row, rows)

    def _is_video_now(self) -> bool:
        """261211-116(§6.4): 지금 차례가 동영상인가(사진 모드 슬라이드쇼)."""
        return bool(getattr(self, "_photo", False) and getattr(getattr(self, "_doc", None), "is_video", False))

    def _add_layout_items(self, menu, _check, _num_row) -> None:
        """상하 2분할·중앙겹침·좌우 2쪽·맞쪽 — 쪽(사진 두 장 포함)이 있을 때만(261211-116 나눔)."""
        from PyQt6.QtWidgets import QSpinBox
        # 260611-26: 상하 2분할 보기 + 중앙겹침(숫자칸 줄)
        a_split = _check(tr("상하 2분할 보기"), self._split_mode, self.set_split)
        sp_ov = QSpinBox(); sp_ov.setRange(0, round(OVERLAP_MAX * 100)); sp_ov.setSuffix(" %"); sp_ov.setFixedWidth(72)   # 상한 한 곳(점검 261205-91 N3)
        sp_ov.setObjectName("pres_overlap_spin")
        sp_ov.setValue(int(round(self._overlap_frac * 100)))
        sp_ov.valueChanged.connect(self._on_overlap_spin)
        sp_ov.valueChanged.connect(lambda _v: self._show_zone_preview("overlap"))
        _num_row(tr("중앙겹침"), "pres_overlap_label", sp_ov)
        # 260905(§4.1): 좌우 2쪽 보기 · 맞쪽
        a_dual = _check(tr("좌우 2쪽 보기"), self._dual_mode, self.set_dual)
        a_face = _check(tr("맞쪽"), self._facing, self.set_facing,
                        tr("맨 앞에 빈 페이지 1장을 넣어 실제 책의 펼침과 맞춥니다."))
        a_face.setEnabled(self._dual_mode)
        a_dual.toggled.connect(a_face.setEnabled)
        # 상호배타(§4.1)를 메뉴에서도 즉시 보이게
        a_split.toggled.connect(lambda on: on and a_dual.setChecked(False))
        a_dual.toggled.connect(lambda on: on and a_split.setChecked(False))

    def _add_crop_and_more(self, menu, _check, _num_row, rows) -> None:
        """보기 크롭 설정 · 뒤로 가기 영역 · 자동 넘김 · (사진 모드) 동영상 끝나면 다음 · 발표시간 · 녹화 — 261211-116 나눔."""
        from PyQt6.QtWidgets import QSpinBox
        menu.addSeparator()
        # 260611-26: '보기 설정'(상단 띠 높이 + 크롭) → 261211-40(§6.9, 사용자 지시): '보기 크롭 설정'
        act_view_set = menu.addAction(tr("보기 크롭 설정"))
        act_view_set.setObjectName("pres_view_crop")
        act_view_set.triggered.connect(lambda _=False: self.viewSettingsRequested.emit())
        # 261025-3(§3.1)·261211-27: '뒤로 가기 영역 설정' — '보기 크롭 설정' 아래
        sp_back = QSpinBox(); sp_back.setRange(BACK_ZONE_MIN, BACK_ZONE_MAX); sp_back.setSuffix(" %")
        sp_back.setObjectName("pres_back_zone_spin")
        sp_back.setFixedWidth(72)
        sp_back.setValue(int(round(self._back_zone_frac * 100)))
        sp_back.setToolTip(tr("화면 왼쪽에서 이 폭 안을 누르면 이전 쪽으로 갑니다(창 폭의 %)."))
        sp_back.valueChanged.connect(self.set_back_zone_pct)
        sp_back.valueChanged.connect(lambda _v: self._show_zone_preview("back"))
        _num_row(tr("뒤로 가기 영역 설정"), "pres_back_zone_label", sp_back)
        # 261211-94(§6.9 '자동 넘김', 사용자 지시): 간격마다 다음 쪽·다음 사진 — PDF·사진 한 값(picture.slide_interval_s)
        sp_auto = QSpinBox(); sp_auto.setRange(0, AUTO_MAX_S); sp_auto.setSuffix(tr(" 초"))
        sp_auto.setSpecialValueText(tr("끔"))
        sp_auto.setObjectName("pres_auto_spin")
        sp_auto.setFixedWidth(72)
        sp_auto.setValue(self._auto_s)
        sp_auto.setToolTip(tr("이 간격마다 다음 쪽(사진이면 다음 사진)으로 넘어갑니다. 끝에서 멈춥니다. 0 이면 넘기지 않습니다."))
        sp_auto.valueChanged.connect(self.set_auto_interval)
        _num_row(tr("자동 넘김"), "pres_auto_label", sp_auto)
        if getattr(self, "_photo", False):
            # 261211-116(§6.4, 사용자 지시·결정): 동영상이 끝나면 차례대로 다음 파일 — 자동 넘김 간격과 따로 켠다(기억)
            a_vn = _check(tr("동영상 끝나면 다음 파일"), self._video_next, self.set_video_next,
                          tr("동영상이 끝나면 다음 파일 첫 화면에서 이름을 잠깐 보인 뒤 재생합니다. 받지 않은 동영상은 건너뛰고, 마지막 뒤에는 처음으로."))
            a_vn.setObjectName("pres_video_next")
            from viewer import video_cover                     # 261211-173(동영상 보기 SOT §4.24): 다른 창에 가려지면 멈춤
            video_cover.add_menu(self, _check)
        menu.addSeparator()
        # 260611-26: '발표시간 설정'
        tm = menu.addMenu(tr("발표시간 설정"))
        tm.setStyleSheet(_MENU_CSS)
        act_tm_hide = tm.addAction(tr("시계 숨기기"))
        act_tm_hide.setCheckable(True); act_tm_hide.setChecked(self._timer_hidden)
        act_tm_hide.triggered.connect(lambda on: (setattr(self, "_timer_hidden", bool(on)), self.update()))
        act_tm_mute = tm.addAction(tr("전체 알람 끄기"))
        act_tm_mute.setCheckable(True); act_tm_mute.setChecked(self._alarm_muted)
        act_tm_mute.triggered.connect(lambda on: setattr(self, "_alarm_muted", bool(on)))
        tm.addSeparator()
        act_tm_set = tm.addAction(tr("발표시간 설정"))
        act_tm_set.triggered.connect(lambda _=False: self._open_timer_settings())
        # 260611-28: 타이머 시작시 녹화시작(기본 체크)
        act_rec_on = menu.addAction(tr("타이머 시작시 녹화시작"))
        act_rec_on.setCheckable(True)
        act_rec_on.setChecked(bool(self._timer_cfg.get("rec_on_start", True)))
        act_rec_on.triggered.connect(self._set_rec_on_start)
        menu.aboutToHide.connect(self._clear_zone_preview)
        menu.aboutToShow.connect(lambda: QTimer.singleShot(0, lambda: _align_menu_rows(menu, act_view_set, rows)))

    # ===== 261211-94(발표 SOT §6.9 '자동 넘김', 사용자 지시·결정 'PDF·사진 공용 한 값') =====
    @staticmethod
    def _clamp_auto(sec) -> int:
        try:
            return max(0, min(AUTO_MAX_S, int(sec or 0)))
        except (TypeError, ValueError):
            return 0

    def set_auto_interval(self, sec, emit: bool = True) -> None:
        """자동 넘김 간격(초, 0 = 끔)을 바꾸고 곧바로 다시 잰다 — 기억은 앱(`autoIntervalChanged`)."""
        v = self._clamp_auto(sec)
        changed = v != self._auto_s
        self._auto_s = v
        self._auto_restart()
        if emit and changed:
            self.autoIntervalChanged.emit(v)

    def set_video_next(self, on, emit: bool = True) -> None:
        """261211-116(§6.4): '동영상 끝나면 다음 파일' — 기억은 앱(`videoNextChanged`)."""
        on = bool(on)
        changed = on != self._video_next
        self._video_next = on
        if changed and emit:
            self.videoNextChanged.emit(on)

    def _auto_restart(self) -> None:
        t = self.__dict__.get("_auto_timer")
        if t is None:
            return
        t.stop()
        if self._auto_s > 0:
            t.start(self._auto_s * 1000)

    def _auto_free(self) -> bool:
        """261211-94(§6.9 '자동 넘김' 겹침 규칙): 지금 넘겨도 되나 — 본문 읽기가 쪽을 넘기는 중(읽기가 끝나면 간격을 처음부터)·
        선을 긋는 중(누른 채 끄는 획)·메뉴가 떠 있을 때는 거른다. 우측 패널·그려 둔 선은 막지 않는다(손으로 '다음' 과 같다)."""
        if self._zoom.active:                 # 261211-209(§4.3): 확대해 보는 중 — 원래 크기로 돌아오면 처음부터
            return False
        if self._covers.active() or self._stage_cover.covered:   # 261211-174(§6.11): 검은 화면·타이틀이 덮고 있다 · 261211-197: 다른 프로그램의 전체 화면
            return False
        if getattr(self, "_read_page", None) is not None:
            return False
        busy = getattr(self, "media_busy", None)       # 261211-103 P6(동영상 보기 SOT §4.13): 슬라이드쇼 동영상 재생 중 — 끝나면 재생기가 한 걸음
        if busy is not None and busy():
            return False
        if getattr(self, "_cur_stroke", None) is not None:
            return False
        from PyQt6.QtWidgets import QApplication as _QA
        return _QA.activePopupWidget() is None

    def _auto_tick(self) -> None:
        """'다음' 과 같은 걸음 — 끝(PDF 마지막 보이는 쪽·마지막 사진)에서 멈춘다. 다음 파일 경계는 무장하지 않는다(무장이 생기면 풀고 멈춤).
        준비 화면(발표시간 STANDBY)에서는 넘기지 않는다 — '다음' 이 시계·녹화를 시작하므로."""
        if self._timer_ctl.state == self._timer_ctl.STANDBY:
            return
        if not self._auto_free():
            return                             # 이번 간격은 거른다 — 타이머는 그대로 돈다(다음 간격에 다시 본다)
        before = (str(self._path), self._page, self._split_half)
        self._auto_stepping = True             # 261211-179(동영상 보기 SOT §4.25): 자동 넘김으로 온 동영상은 처음부터
        try:
            self._next()
        finally:
            self._auto_stepping = False
        if self._armed:
            self._cancel_arm()
            self._auto_timer.stop()
            return
        if (str(self._path), self._page, self._split_half) == before:
            self._auto_timer.stop()            # 더 갈 곳이 없다(마지막 사진 등)
            return
        if getattr(self, "_photo", False) and self._sibling_resolver is not None:
            try:
                last = self._sibling_resolver(str(self._path), +1) is None
            except Exception:
                last = False
            if last:
                self._auto_timer.stop()        # 마지막 사진에 닿았다 — 바로 멈춘다(사진 SOT §4.12 '목록 끝', 종전 앱 타이머와 같음)

    def _set_rec_on_start(self, on) -> None:
        self._timer_cfg["rec_on_start"] = bool(on)
        self.timerConfigChanged.emit(self._timer_cfg)

    def _add_page_color_item(self, menu) -> None:
        """261211-40(§6.7·§6.9, 사용자 지시 '설정에 바탕색 항목을 제일 위에 추가(바탕색 설정)·바탕색 버튼 삭제'·결정 '우클릭에도 넣어'):
        톱니 메뉴 맨 위·우클릭 메뉴 보기 묶음 맨 위의 `바탕색 설정 ▸` — 종전 띠 '바탕색 ▾' 단추와 같은 네 값(`page_color_ui`).
        두 메뉴가 이 함수 하나를 쓴다. 사진 슬라이드쇼에는 없다(종전 단추도 숨김)."""
        if getattr(self, "_photo", False):
            return
        from viewer import page_color_ui as _pcui
        sub = menu.addMenu(tr("바탕색 설정"))      # 그림 없음 — 메뉴의 다른 항목처럼 체크 자리·글 자리 한 줄(§6.9)
        sub.menuAction().setObjectName("pres_page_color")
        sub.setStyleSheet(_MENU_CSS)
        _pcui.fill_menu(sub, lambda: self._pchoice, self.set_page_color, "pres_page_color_menu")
        sub.menuAction().setToolTip(tr("발표 화면의 바탕색 — 자동(앱이 다크면 검은색)·흰색·세피아·검은색. 사진·그림은 원래 색, 본화면 바탕색은 그대로"))

    def _build_settings_menu(self):
        """261211-30·-31·-40(§6.9): 띠 톱니 메뉴 — 맨 위 '바탕색 설정 ▸', 그 아래 '선 남김' 체크, 그 아래 보기 묶음(우클릭과 한 함수)."""
        menu = QMenu(self)
        menu.setObjectName("pres_settings_menu")
        menu.setStyleSheet(_MENU_CSS)
        self._add_page_color_item(menu)
        act_apply = menu.addAction(tr("선 남김"))
        act_apply.setObjectName("pres_apply_on_exit")
        act_apply.setCheckable(True); act_apply.setChecked(bool(self._apply_on_exit))
        act_apply.setToolTip(tr("켜면 전체화면 종료 시 그린 선을 본화면/PDF에 적용할지 확인"))   # 261211-34(K9): 옛 이름 '본화면 적용' 뺌
        act_apply.triggered.connect(self._on_apply_toggled)
        menu.setToolTipsVisible(True)
        menu.addSeparator()
        self._add_view_items(menu)
        return menu

    def _open_settings_menu(self) -> None:
        b = self._tb_gear
        menu = self._build_settings_menu()
        menu.exec(b.mapToGlobal(b.rect().bottomLeft()))
        menu.deleteLater()

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        menu.setStyleSheet(_MENU_CSS)        # 260609-10: 가독성(어두운 배경+흰 글씨)
        act_prev = menu.addAction(tr("이전"))
        self._zoom.fill_menu(menu, act_prev)  # 261211-209(§4.3): 확대 중에만 — '원래 크기로'·'끌어서 이동'
        act_next = menu.addAction(tr("다음"))
        menu.addSeparator()
        # 261211-174·-175(§6.11): 화면 숨기기 · 타이틀 ▸ — 메뉴가 닫힌 뒤 띄운다(포커스가 겹에 남게)
        act_hide = menu.addAction(tr("화면 숨기기") + "\tCtrl+0")
        act_hide.setObjectName("pres_hide_screen_act")
        act_hide.triggered.connect(lambda: QTimer.singleShot(0, self._covers.show_black))
        if self._covers.title is not None:
            tm = menu.addMenu(tr("타이틀") + "\tCtrl+1")
            tm.setObjectName("pres_title_menu")
            tm.setStyleSheet(_MENU_CSS)
            self._covers.title.fill_menu(tm)
        menu.addSeparator()
        # 260609-5: 포인터 선택 + 설정
        pm = menu.addMenu(tr("포인터"))
        pm.setStyleSheet(_MENU_CSS)          # 260609-10: 하위메뉴도 가독성
        ptr_acts = []
        for i, pr in enumerate(self._pointers):
            a = pm.addAction(tr(pr.get("name") or "") or tr("포인터 {i}").format(i=i + 1))
            a.setCheckable(True)
            a.setChecked(i == self._ptr_active)
            ptr_acts.append(a)
        pm.addSeparator()
        act_ptr_set = pm.addAction(tr("포인터 설정"))
        # 260609-16(F3): 펜(선) 선택 + 설정
        pn = menu.addMenu(tr("선(펜)"))
        pn.setStyleSheet(_MENU_CSS)
        pen_acts = []
        for i, pr in enumerate(self._pens):
            a = pn.addAction(tr(pr.get("name") or "") or tr("사용자선 {i}").format(i=i + 1))
            a.setCheckable(True); a.setChecked(i == self._pen_active)
            pen_acts.append(a)
        pn.addSeparator()
        # 260611-4: 선 종류 3단계
        mode_acts = []
        for mi, mn in enumerate(self._MODE_NAME):
            a = pn.addAction(tr(mn))
            a.setCheckable(True); a.setChecked(mi == self._line_mode)
            mode_acts.append(a)
        pn.addSeparator()
        act_pen_set = pn.addAction(tr("선 설정"))
        # 260611-26: '청소'→'선 지우기'
        act_clear = menu.addAction(tr("선 지우기"))
        menu.addSeparator()
        # 261211-31(§6.9): 보기 묶음은 띠 톱니 메뉴와 한 함수 — 동작은 항목 신호에 바로 잇는다
        self._add_page_color_item(menu)      # 261211-40: 보기 묶음 맨 위 '바탕색 설정 ▸'(톱니와 한 함수)
        self._add_view_items(menu)
        menu.addSeparator()
        # 260615-2 / 260905(§4.1.3): ⑧ 표시 모니터 선택만 남긴다.
        #   '화면 채움'은 좌우 2쪽 아래 체크박스로 옮겼다. 모니터가 하나면 메뉴를 만들지 않는다.
        scr_acts = []
        try:
            from PyQt6.QtWidgets import QApplication
            screens = QApplication.screens()
            if len(screens) > 1:
                dm = menu.addMenu(tr("화면"))
                dm.setStyleSheet(_MENU_CSS)
                cur = self.screen()
                for i, sc in enumerate(screens):
                    a = dm.addAction(tr('모니터 {i}  ({width}×{height})').format(i=i + 1, width=sc.geometry().width(), height=sc.geometry().height()))
                    a.setCheckable(True); a.setChecked(sc is cur)
                    scr_acts.append((a, sc))
                menu.addSeparator()
        except Exception:
            pass
        act_quit = menu.addAction(tr("전체화면 보기 취소"))
        chosen = menu.exec(e.globalPos())
        menu.deleteLater()                   # 261211-33: 우클릭마다 메뉴·숫자칸·하위 메뉴가 창 자식으로 쌓였다(톱니 메뉴와 같은 꼴, 고른 항목은 지우기 전에 쓴다)
        if chosen is None:
            return
        if chosen == act_quit:
            self.close()
        elif scr_acts and chosen in [a for a, _ in scr_acts]:
            sc = next(s for a, s in scr_acts if a is chosen)
            self.set_target_screen(sc)
            # 261021-3(발표 SOT §6.1): 띠 단추·기억도 같은 상태로 — 본화면이면 거짓, 아니면 참
            self._other_screen = sc is not self._home_screen()
            self._update_screen_button()
            self.otherScreenChanged.emit(self._other_screen)
        elif chosen == act_clear:
            self._clear_drawings()
        elif chosen in mode_acts:
            self.set_line_mode(mode_acts.index(chosen), emit=True)
        elif chosen == act_pen_set:
            self.penSettingsRequested.emit()
        elif chosen in pen_acts:
            self._set_pen(pen_acts.index(chosen))
        elif chosen == act_next:
            self._next()
        elif chosen == act_prev:
            self._prev()
        elif chosen == act_ptr_set:
            self.pointerSettingsRequested.emit()
        elif chosen in ptr_acts:
            self._ptr_active = ptr_acts.index(chosen)
            self._apply_pointer()
            self._ptr_timer.start()
            self.pointerChanged.emit(self._ptr_active)

    # 260611-4: 선 종류 3단계(본문과 동일 글리프/이름)
    _MODE_GLYPH = ("─", "▬", "〜")
    _MODE_NAME = (tr_noop("직선"), tr_noop("하이라이트"), tr_noop("자유곡선"))

    def _cycle_line_mode(self):
        self.set_line_mode((self._line_mode + 1) % 3, emit=True)

    def set_line_mode(self, mode, emit=False):
        self._line_mode = int(mode) % 3
        self._pen_straight = (self._line_mode == 0)   # 호환
        self._update_mode_button()
        if emit:
            self._zoom.hand = False           # 261211-209(§4.3)
            self.lineModeChanged.emit(self._line_mode)
            self.penStraightChanged.emit(self._pen_straight)

    def _update_mode_button(self):
        b = getattr(self, "_tb_mode", None)
        if b is None:
            return
        # 261111-5(디자인 SOT §4.5): 하이라이트는 본문과 같은 형광펜 그림 — 발표 띠는 늘 어두운 바탕이라 다크 꼴
        from viewer.widgets.icons import set_line_mode_face
        set_line_mode_face(b, self._line_mode, self._MODE_GLYPH, dark=True)
        b.setToolTip(tr('선 종류: {MODE_NAME} (클릭해 전환)').format(MODE_NAME=tr(self._MODE_NAME[self._line_mode])))
        b.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.14);color:#fff;border:none;"
            "border-radius:6px;padding:4px;font-weight:bold;}"
            "QPushButton:hover{background:rgba(255,255,255,0.28);}")
        b.style().unpolish(b); b.style().polish(b); b.update()

    # 260611-4: 외부(app)에서 본문과 동기화 — 직선 여부만 받던 옛 API 호환
    def set_pen_straight(self, on):
        self.set_line_mode(0 if on else 2)

    def _update_pen_buttons(self):
        pen_tool = (self._tool == "pen")
        for i, pb in enumerate(getattr(self, "_tb_pen_btns", [])):
            if i >= len(self._pens):
                continue
            pr = self._pens[i]
            col = pr.get("color", "#ff3030")
            sel = pen_tool and (i == self._pen_active)
            pk = getattr(self, "_pen_keys", None) or []
            pb.setToolTip(tr('{get} (굵기 {get2}){v}').format(get=tr(pr.get('name') or '') or tr('선'), get2=pr.get('width', 3), v=self._key_hint(pk[i]) if len(pk) > i else ''))
            border = "4px solid #ff7a00" if sel else "1px solid #888"   # 260611-5: 굵게·주황
            pb.setStyleSheet(
                f"QPushButton{{background:{col};color:#000;font-weight:bold;"
                f"border:{border};border-radius:6px;padding:2px;}}")

    def _update_tool_buttons(self):
        self._update_pen_buttons()
        erase_tool = (self._tool == "erase")
        for k, eb in enumerate(getattr(self, "_tb_erasers", [])):
            sel = erase_tool and (k == self._erase_active)
            bg = "rgba(40,160,80,0.95)" if sel else "rgba(255,255,255,0.12)"
            eb.setStyleSheet(
                f"QPushButton{{background:{bg};border:none;border-radius:6px;padding:4px;}}"
                "QPushButton:hover{background:rgba(255,255,255,0.25);}")
            eb.style().unpolish(eb); eb.style().polish(eb); eb.update()

    def _clear_drawings(self):
        for _pg in self._shown_pages():       # 260905: 좌우 2쪽이면 보이는 두 쪽 모두
            self._strokes.pop(_pg, None)
        self._cur_stroke = None
        if getattr(self, "_draw_overlay", None) is not None:
            self._draw_overlay.update()

    def _on_apply_toggled(self, on):
        self._apply_on_exit = bool(on)

    @staticmethod
    def _paint_toggle(b, on: bool) -> None:
        """띠의 켜고 끄는 단추 색(켜짐=초록) — '단어장'(261107-37)·'바탕색'(261211-29) 한 벌('선 남김' 은 261211-30 부터 톱니 메뉴 체크)."""
        # 260611-84: hover 색도 상태를 반영(켜짐=초록) → 클릭 직후 커서가 위에 있어도 토글이 바로 보임
        base = "rgba(40,165,85,0.97)" if on else "rgba(255,255,255,0.12)"
        hover = "rgba(60,200,110,1.0)" if on else "rgba(255,255,255,0.28)"
        b.setStyleSheet(
            f"QPushButton{{background:{base};color:#fff;border:none;border-radius:6px;"
            "padding:4px 10px;" + TB_TEXT_CSS + "}"      # 261211-40: 띠 글 단추 한 크기
            f"QPushButton:hover{{background:{hover};}}")
        b.style().unpolish(b); b.style().polish(b)
        b.repaint()       # 즉시 갱신(비동기 update 대신)

    def _page_norm_rect(self, page0):
        """페이지를 쪽맞춤으로 표시할 때 화면상 사각형(좌상x, 좌상y, w, h)."""
        sw, sh = max(1, self.width()), max(1, self.height())
        try:
            pg = self._doc.doc.load_page(page0)
            r = pg.rect
            pw, ph = float(r.width), float(r.height)
        except Exception:
            pw, ph = 595.0, 842.0
        if self._rotation_resolver:
            try:
                if int(self._rotation_resolver(str(self._path), page0)) % 360 in (90, 270):
                    pw, ph = ph, pw
            except Exception:
                pass
        scale = min(sw / pw, sh / ph)
        w, h = pw * scale, ph * scale
        return ((sw - w) / 2.0, (sh - h) / 2.0, w, h)

    def _screen_norm_xf(self, page0):
        """261211-26(발표 SOT §5): 창 px → 쪽 정규화(0..1, 앱 회전을 마친 표시 쪽 기준 — `_page_norm_rect` 와 같은 기준) 변환의
        9 값. 렌더가 기록한 `_page_xf`(쪽 pt → 창 px)의 역 — 없으면 None(종전 길로)."""
        rec = self._zoom.fit_xf(page0)        # 261211-209(§4.3): 선의 점이 맞춤 좌표라 변환도 확대 전 것
        if rec is None:
            return None
        inv, ok = rec[0].inverted()
        if not ok:
            return None
        try:
            r = self._doc.doc.load_page(int(page0)).rect
            pw, ph = float(r.width), float(r.height)
            rot = int(self._rotation(page0) or 0)
        except Exception:
            return None
        # 회전을 마친 표시 쪽을 정수 격자(pt × 100)로 — `_render_xf`(trueMatrix)는 정수 크기를 받는다
        wr, hr = (ph, pw) if rot in (90, 270) else (pw, ph)
        W, H = int(round(wr * 100)), int(round(hr * 100))
        if W <= 0 or H <= 0:
            return None
        try:
            t = inv * self._render_xf(page0, W, H, rot) * QTransform.fromScale(1.0 / W, 1.0 / H)
        except Exception:
            return None
        return (t.m11(), t.m12(), t.m13(), t.m21(), t.m22(), t.m23(), t.m31(), t.m32(), t.m33())

    def _normalized_strokes(self):
        """현재 파일의 화면 스트로크를 페이지 비율(0..1)로 변환 → {page0:[stroke]}."""
        out = {}
        for page0, strokes in self._strokes.items():
            base = self._page_norm_rect(page0)
            conv = []
            for st in strokes:
                nxf = st.get("nxf")
                if nxf:                       # 261211-26: 그릴 당시 렌더의 화면 → 쪽 변환(핀·2분할·크롭 반영)
                    t = QTransform(*nxf)
                    pts = []
                    for p in st.get("points", []):
                        q = t.map(QPointF(p))
                        pts.append([max(0.0, min(1.0, q.x())), max(0.0, min(1.0, q.y()))])
                    if len(pts) >= 2:
                        d = {"color": st.get("color", "#ff3030"), "width": max(1, int(round(st.get("width", 3)))),
                             "alpha": int(st.get("alpha", 100)), "points": pts}
                        if st.get("hl"):
                            p0 = QPointF(st["points"][0])
                            a0, a1 = t.map(p0), t.map(p0 + QPointF(0.0, float(st.get("h", 0.0))))
                            d["hl"] = True
                            d["h"] = ((a1.x() - a0.x()) ** 2 + (a1.y() - a0.y()) ** 2) ** 0.5
                        conv.append(d)
                    continue
                # 260905(§4.1.2): 좌우 2쪽에서 그린 선은 '그릴 당시의 사각형'으로 되돌린다.
                #   없으면 종전대로 쪽맞춤 사각형(단일 페이지 표시 기준).
                x0, y0, w, h = st.get("rect") or base
                if w <= 0 or h <= 0:
                    continue
                pts = [[max(0.0, min(1.0, (p.x() - x0) / w)),
                        max(0.0, min(1.0, (p.y() - y0) / h))]
                       for p in st.get("points", [])]
                if len(pts) >= 2:
                    d = {"color": st.get("color", "#ff3030"),
                         "width": max(1, int(round(st.get("width", 3)))),
                         "alpha": int(st.get("alpha", 100)),
                         "points": pts}
                    if st.get("hl"):     # 260611-4: 하이라이트 띠 높이도 정규화
                        d["hl"] = True
                        d["h"] = float(st.get("h", 0.0)) / h
                    conv.append(d)
            if conv:
                out[int(page0)] = conv
        return out

    def _set_pen(self, idx):
        self._tool = "pen"
        self._zoom.hand = False               # 261211-209(§4.3): 확대 중 펜을 고르면 끌기는 그리기
        self._pen_active = max(0, min(len(self._pens) - 1, int(idx)))
        self.penChanged.emit(self._pen_active)
        if getattr(self, "_topbar", None) is not None:
            self._update_tool_buttons()

    def _set_eraser(self, k):
        """260609-20(I3): 일부분 지우기 도구 선택."""
        self._tool = "erase"
        self._zoom.hand = False               # 261211-209(§4.3)
        self._erase_active = max(0, min(len(self._eraser_widths) - 1, int(k)))
        self._erase_width = self._eraser_widths[self._erase_active]
        if getattr(self, "_topbar", None) is not None:
            self._update_tool_buttons()

    def _erase_at(self, pos):
        """260611-6: 선 '중간'도 지워지도록 점이 아닌 선분(세그먼트) 거리로 판정.

        기존엔 스트로크의 꼭짓점만 검사해, 끝점 2개뿐인 직선/하이라이트는 중간을
        문질러도 안 지워졌다. 커서와 각 세그먼트의 최소 거리가 반경 이하면 제거,
        하이라이트 띠는 사각형 안에 들어오면 제거."""
        # 260905(§4.1.2): 좌우 2쪽이면 보이는 두 쪽 모두가 지우기 대상
        target = self._stroke_page_at(pos) if self._dual_mode else self._page
        pg = self._strokes.get(target)
        if not pg:
            return
        r = max(8.0, float(self._erase_width)) / self._zoom.z      # 261211-209(§4.3): 화면에서 같은 크기
        ex, ey = float(pos.x()), float(pos.y())
        split = self._page_is_split(); cur_half = self._split_half   # 260611-7

        def seg_dist(px, py, ax, ay, bx, by):
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            if L2 <= 1e-9:
                return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
            cx, cy = ax + t * dx, ay + t * dy
            return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5

        def hit(st):
            if split and st.get("half", 0) != cur_half:   # 다른 반쪽 선은 보존
                return False
            pts = st.get("points", [])
            if len(pts) < 2:
                return False
            if st.get("hl"):
                hh = float(st.get("h", 0.0))
                p0, p1 = pts[0], pts[-1]; yc = p0.y()
                left, right = min(p0.x(), p1.x()), max(p0.x(), p1.x())
                top, bot = yc - hh / 2.0, yc + hh / 2.0
                return (left - r <= ex <= right + r and top - r <= ey <= bot + r)
            for i in range(1, len(pts)):
                if seg_dist(ex, ey, pts[i - 1].x(), pts[i - 1].y(),
                            pts[i].x(), pts[i].y()) <= r:
                    return True
            return False

        keep = [st for st in pg if not hit(st)]
        if len(keep) != len(pg):
            self._strokes[target] = keep
            if getattr(self, "_draw_overlay", None) is not None:
                self._draw_overlay.update()

    def set_pens(self, pens, active=None):
        if pens:
            self._pens = list(pens)
        if active is not None:
            self._pen_active = max(0, min(len(self._pens) - 1, int(active)))
        if getattr(self, "_topbar", None) is not None:
            self._update_pen_buttons()

    def set_eraser_widths(self, widths):
        """260611-2: 공유 지우개 면적 갱신."""
        if widths:
            self._eraser_widths = list(widths)

    def set_highlight_alpha(self, opacity):
        """260611-2: 공유 하이라이트 불투명도 갱신(발표 하이라이트 렌더용)."""
        self._highlight_alpha = int(opacity)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_draw_overlay", None) is not None:
            self._draw_overlay.setGeometry(0, 0, self.width(), self.height())
        self._side_place()                    # 261205-9(§6.5)
        tp = getattr(self, "_thumb_panel", None)
        if tp is not None and tp.isVisible():
            tp.setGeometry(0, 0, tp.width(), self.height())
        self._position_topbar()
        self._render()
        self._update_hint()
        if getattr(self, "_topbar", None) is not None and self._topbar.isVisible():
            self._update_topbar()

    # ===== 260611-19: 발표시간(프레젠테이션 타이머) =====
    def _on_timer_toggle(self, on):
        if on:
            self._timer_ctl.arm_standby()       # 준비내용 표시(녹화는 준비 이후 시작)
            self._stop_timer_qtimer()
        else:
            # 260611-28: 카운트 중(또는 초과)에 끄려 하면 확인
            if self._timer_ctl.state in (self._timer_ctl.RUNNING, self._timer_ctl.OVERTIME):
                from PyQt6.QtWidgets import QMessageBox
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Question)
                box.setWindowTitle(tr("발표시간 종료"))
                box.setText(tr("발표시간을 끌까요?\n(녹화 중이면 저장됩니다)"))
                box.addButton(tr("끄기"), QMessageBox.ButtonRole.AcceptRole)
                b_no = box.addButton(tr("계속"), QMessageBox.ButtonRole.RejectRole)
                box.setDefaultButton(b_no)
                run_modal(box)
                if box.clickedButton() is b_no:
                    self._tb_timer.blockSignals(True)
                    self._tb_timer.setChecked(True)     # 유지
                    self._tb_timer.blockSignals(False)
                    return
            self._timer_ctl.off()
            self._stop_timer_qtimer()
            self._set_stop_checked(False)       # 중지 상태도 해제
            try:
                self._tone.stop_all()
            except Exception:
                pass
            self.recordStopRequested.emit()     # 260611-28: 시계 종료 시 녹화 저장
        self.update()

    def _set_stop_checked(self, on):
        b = getattr(self, "_tb_timer_stop", None)
        if b is None:
            return
        b.blockSignals(True)
        b.setChecked(bool(on))
        b.blockSignals(False)
        if not on:
            self._stop_blink_timer.stop()
            self._stop_blink_on = False
            b.setStyleSheet(self._tb_timer_stop_css)

    def _on_timer_stop_toggle(self, on):
        """260611-22: 시계 중지(멈춤)/재개. 중지 중 0.5초 적색 블링크."""
        if on:
            self._timer_ctl.pause()
            if self._timer_ctl.is_paused():
                self._stop_blink_on = True
                self._stop_blink_timer.start()
                self._toggle_stop_blink()
            else:
                # 작동 중이 아니면 중지 의미 없음 → 체크 해제
                self._set_stop_checked(False)
        else:
            self._timer_ctl.resume()
            self._stop_blink_timer.stop()
            self._stop_blink_on = False
            self._tb_timer_stop.setStyleSheet(self._tb_timer_stop_css)
        self.update()

    def _toggle_stop_blink(self):
        self._stop_blink_on = not self._stop_blink_on
        if self._stop_blink_on:
            self._tb_timer_stop.setStyleSheet(
                self._tb_timer_stop_css
                + "QPushButton{background:rgba(220,40,40,0.95);}")
        else:
            self._tb_timer_stop.setStyleSheet(self._tb_timer_stop_css)

    def _start_timer_qtimer(self):
        if not self._timer_qtimer.isActive():
            self._timer_qtimer.start()

    def _stop_timer_qtimer(self):
        if self._timer_qtimer.isActive():
            self._timer_qtimer.stop()

    def _timer_tick(self):
        res = self._timer_ctl.tick()
        if not self._alarm_muted:               # 260611-22: 전체 알람 끄기면 소리 차단
            for snd, vol in res.get("fired", []):
                try:
                    self._tone.play(snd, vol)
                except Exception:
                    pass
        self.update()

    def set_timer_config(self, cfg):
        from viewer.widgets.pres_timer import merge_timer_cfg
        self._timer_cfg = merge_timer_cfg(cfg)
        self._timer_ctl.set_config(self._timer_cfg)
        self.update()

    def set_overlap_pct(self, pct):
        """260611-25: 상하 분할 중앙 겹침(%) 즉시 반영."""
        self._overlap_frac = max(0.0, min(OVERLAP_MAX, float(pct) / 100.0))
        self._render()

    def _on_overlap_spin(self, val):
        """260611-26: 메뉴의 '중앙겹침' 입력 → 즉시 반영 + 영속."""
        self.set_overlap_pct(val)
        self.overlapChanged.emit(int(val))

    def _open_timer_settings(self):
        from viewer.widgets.pres_timer import open_settings_dialog
        new_cfg = open_settings_dialog(self, self._timer_cfg)
        if new_cfg is not None:
            self.set_timer_config(new_cfg)
            self.timerConfigChanged.emit(new_cfg)

    def _paint_timer(self, p):
        st = self._timer_ctl.state
        if st == self._timer_ctl.OFF or self._timer_hidden:   # 260611-22: 시계 숨기기
            return
        W, H = self.width(), self.height()
        if st == self._timer_ctl.STANDBY:
            self._paint_standby(p, W, H)
        else:
            txt = self._timer_ctl.display()
            if txt:
                self._paint_time_hud(p, W, H, txt)

    def _paint_standby(self, p, W, H):
        from PyQt6.QtCore import QRectF, QRect
        from PyQt6.QtGui import QFont, QFontMetrics, QPen, QPainterPath
        sb = self._timer_cfg["standby"]
        bw = max(40, int(W * float(sb.get("w_frac", 0.5))))
        bh = max(40, int(H * float(sb.get("h_frac", 0.5))))
        x = (W - bw) // 2
        y = (H - bh) // 2
        alpha_pct = int(sb.get("bg_alpha", 50))
        is_round = sb.get("border") == "round"
        rr = min(bw, bh) * 0.12
        bg = QColor(sb.get("bg_color", "#000000"))
        bg.setAlpha(int(255 * alpha_pct / 100))
        p.save()
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(bg)
        if is_round:
            p.drawRoundedRect(QRectF(x, y, bw, bh), rr, rr)
        else:
            p.drawRect(QRect(x, y, bw, bh))
        # 260611-22: 첨부 배경 그림 — 박스 크기에 cover-crop(상하 또는 좌우 균등 크롭),
        #   박스 투명도를 그림 투명도로 적용.
        img_b64 = sb.get("image", "")
        if img_b64:
            from viewer.widgets.pres_timer import b64_to_pix
            pm = b64_to_pix(img_b64)
            if pm is not None and not pm.isNull():
                scaled = pm.scaled(bw, bh, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                   Qt.TransformationMode.SmoothTransformation)
                sx = max(0, (scaled.width() - bw) // 2)
                sy = max(0, (scaled.height() - bh) // 2)
                p.save()
                path = QPainterPath()
                if is_round:
                    path.addRoundedRect(QRectF(x, y, bw, bh), rr, rr)
                else:
                    path.addRect(QRectF(x, y, bw, bh))
                p.setClipPath(path)
                p.setOpacity(max(0.0, min(1.0, alpha_pct / 100.0)))
                p.drawPixmap(QRect(x, y, bw, bh), scaled, QRect(sx, sy, bw, bh))
                p.restore()
        lines = sb.get("lines") or []
        fonts = []
        total = 0
        for ln in lines:
            f = QFont(ln.get("font", "맑은 고딕"), int(ln.get("size", 40)))
            fm = QFontMetrics(f)
            fonts.append((f, fm.height(), ln.get("text", "")))
            total += fm.height()
        cy = y + (bh - total) // 2
        for f, lh, text in fonts:
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRect(x, cy, bw, lh), Qt.AlignmentFlag.AlignCenter, text)
            cy += lh
        p.restore()

    def _paint_time_hud(self, p, W, H, txt):
        from PyQt6.QtGui import QFont, QFontMetrics, QPen, QPainterPath
        cfg = self._timer_cfg["font"]
        size = int(cfg.get("size", 0)) or max(16, H // 15)
        f = QFont(cfg.get("family", "돋움"), size)
        f.setBold(bool(cfg.get("bold", True)))
        fm = QFontMetrics(f)
        tw = fm.horizontalAdvance(txt)
        th = fm.height()
        pad_pct = int(cfg.get("bg_pad_pct", 10))
        padx = int(tw * pad_pct / 100)
        pady = int(th * pad_pct / 100)
        box_w = tw + 2 * padx
        box_h = th + 2 * pady
        margin = int(self._timer_cfg.get("margin", 24))
        if self._timer_cfg.get("pos", "top-right") == "top-left":
            bx = margin
        else:
            bx = W - margin - box_w
        by = margin
        p.save()
        if cfg.get("bg", "none") == "color":
            bg = QColor(cfg.get("bg_color", "#ffffff"))
            bg.setAlpha(int(255 * int(cfg.get("bg_alpha", 50)) / 100))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(bx, by, box_w, box_h, 8, 8)
        col = QColor("#ffffff") if cfg.get("color", "auto") == "auto" else QColor(cfg.get("color"))
        path = QPainterPath()
        path.addText(bx + padx, by + pady + fm.ascent(), f, txt)
        p.setPen(QPen(QColor(0, 0, 0, 180), max(2, size // 16)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)               # 외곽선(가독성)
        p.fillPath(path, col)
        p.restore()

    def _stop_timers(self) -> None:
        """261211-80 덧(발표 SOT §6.5 '창 수명', 점검 K40): 창의 타이머를 모두 멈춘다 — 자동 넘김·포인터 숨김·읽기 반쪽·띠 자동 숨김.
        닫은 뒤 녹화 폴더 확인 창(모달)이 떠 있는 동안은 `deleteLater` 가 처리되지 않아, 멈추지 않으면 닫힌 문서로 '다음' 을 했다."""
        for n in ("_auto_timer", "_ptr_timer", "_read_half_timer", "_autohide_timer"):
            t = self.__dict__.get(n)
            if t is not None:
                try:
                    t.stop()
                except RuntimeError:
                    pass

    def closeEvent(self, e):
        # 260628(§9.0.1): 표시등은 별도 최상위 창이므로 발표 창과 함께 반드시 정리한다.
        try:
            if getattr(self, "_rec_blink", None) is not None:
                self._rec_blink.stop()
            if getattr(self, "_rec_clock", None) is not None:
                self._rec_clock.stop()
            if getattr(self, "_rec_dot", None) is not None:
                self._rec_dot.hide()
                self._rec_dot.deleteLater()
                self._rec_dot = None
        except Exception:
            pass
        # 260611-22: 시계 작동 중이면 종료 전 확인
        try:
            if self._timer_ctl.state != self._timer_ctl.OFF and not getattr(self, "_timer_force_close", False):
                from PyQt6.QtWidgets import QMessageBox
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Question)
                box.setWindowTitle(tr("전체화면 종료"))
                box.setText(tr("발표시간이 작동 중입니다. 정말 전체화면을 나갈까요?"))
                box.addButton(tr("나가기"), QMessageBox.ButtonRole.AcceptRole)
                b_no = box.addButton(tr("계속"), QMessageBox.ButtonRole.RejectRole)
                box.setDefaultButton(b_no)
                run_modal(box)
                if box.clickedButton() is b_no:
                    e.ignore()
                    return
        except Exception:
            pass
        self._zoom.close()                    # 261211-209(§4.3): 다시 그리던 자식을 끝낸다(파일을 놓게)
        self._covers.close()                  # 261211-174(§6.11): 타이틀 재생기·음악을 놓는다
        self._stop_timers()                   # 261211-80 덧(K40): 닫기가 정해졌다 — '계속' 분기 뒤, 녹화 마감 창 전
        self._emit_view_left()                # 261205-31(§6.6): 닫기 — 이 파일 값을 기억
        # 260611-19: 타이머/소리 정리
        try:
            self._timer_ctl.off()
            self._stop_timer_qtimer()
            self._stop_blink_timer.stop()
            self._tone.stop_all()
        except Exception:
            pass
        # 260611-28: 전체화면 종료 시 녹화 중이면 저장(중지)
        try:
            self.recordStopRequested.emit()
        except Exception:
            pass
        # 260609-25(I4): 종료 시 '선 남김'(옛 '본화면 적용') 켜져 있고 그린 선이 있으면 앱에 전달
        try:
            if self._apply_on_exit:
                norm = self._normalized_strokes()
                if norm:
                    self.applyDrawingsRequested.emit(norm, str(self._path))
        except Exception:
            pass
        try:
            self.closed.emit(self._page)
        except Exception:
            pass
        self._watch_screens(False)            # 261025-3(§6.1): 닫힌 창은 모니터 꽂기·빼기를 받지 않는다
        try:
            sp = getattr(self, "_side", None)
            if sp is not None:
                sp.tr_pane.shutdown(wait=False)   # 261205-9(§6.5): 패널 번역 일꾼 정리 — 261205-18: 메인이 기다리지 않는다
        except Exception:
            pass
        try:
            self._doc.close()
        except Exception:
            pass
        # 261205-18(§6.5·응답성 SOT §9.2): 닫힌 창은 지워진다(present_controller) — 쪽 그림·패널 줄 보관도 놓는다
        for _n in ("_pm_cache", "_side_rows", "_side_vrows", "_side_lines", "_side_raw"):   # _side_raw: 점검 261205-86 C8
            try:
                getattr(self, _n, {}).clear()
            except Exception:
                pass
        super().closeEvent(e)
