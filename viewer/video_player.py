"""동영상 재생 — 사진 모드 본문 위 재생 면·조작 줄·키 (동영상 보기 SOT §4.4·§4.5·§4.7, 261211-103 P2).

본문(`MainView`)은 동영상도 포스터 한 장짜리 쪽으로 그린다(§4.2). 재생은 그 **쪽 자리에 겹친 면**이 한다 —
본문 장면(`scene`)은 그릴 때마다 비워지므로(`scene.clear()`) 재생 그림을 그 안에 두지 않고, 본문 뷰포트의 자식
`QGraphicsView`(자기 장면 + `QGraphicsVideoItem`, 하이퍼링크 겹과 같은 까닭 — 네이티브 면이 아니라 위 위젯이 가려지지 않는다)를
쪽 자리에 맞춰 옮긴다(`MainView.pageRendered`·스크롤·크기 바뀜). 면은 마우스를 통과시킨다 — 휠·클릭·우클릭은 본문 그대로(넘김·메뉴).

- 재생기(`QMediaPlayer`, Qt 기본 FFmpeg 백엔드)는 **▶ 를 누를 때** 만든다 — 고르기만 해서는 파일을 열지 않는다(넘기다 디코더를 쥐지 않게).
  다른 파일로 넘기거나 문서를 닫으면 멈추고 놓는다(파일 손잡이를 쥐지 않는다 — 이름 바꾸기·지우기가 막히지 않게).
- 회전 메타는 Qt 가 그릴 때 맞춘다(§3.1 실측 261215 — `nativeSize` 는 저장된 크기 그대로지만 그림은 세로로) — 여기서는 사용자 '보기 회전'만 더한다.
- 클라우드 전용 동영상(§4.7, 261211-105)은 재생기에 주지 않는다 — ▶ 를 누르면 '내려받을까요?' 뒤 `video_fetch` 로 받고 다시 열어 재생(목록·썸네일은 내려받지 않음).
"""
from __future__ import annotations

from pathlib import Path

import threading

from PyQt6.QtCore import QEvent, QObject, QRectF, QSize, QSizeF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QSlider, QVBoxLayout, QWidget)

from viewer import video_warm
from viewer.i18n import tr


_DYING: list = []       # §6.1(261211-117): 놓았지만 아직 지워지지 않은 재생기 — 파일 작업 앞(`free_now`)에 함께 손잡이를 놓게


def drop_player(*objs, free_now: bool = False) -> None:
    """재생기(와 소리 출력)를 놓는 한 길 — 동영상 보기 SOT §6.1(261211-117, 사용자 보고 '영상 뷰어 작업 중 응답 없음').
    파이썬에서 `stop()`·`setSource(QUrl())`·`setVideoOutput(None)` 을 부르지 않는다: PyQt 는 그 호출 동안 GIL 을 쥐고 있는데,
    FFmpeg 백엔드 스레드가 파이썬 감싸개가 있는 개체를 지우며 Qt 잠금을 쥔 채 GIL 을 기다리면 서로 기다려 끝내 멈췄다(실측 스택).
    교착이 아니어도 `stop()` 은 매번 메인을 1초 넘게 세웠다. 보통은 `deleteLater` 만 — 이벤트 고리에서 C++ 소멸자가 정리한다(메인 0.02초).
    `free_now`(파일 작업 바로 앞 — `release_all`·핸들 놓기): 멈춤·소스 비우기를 **줄 세운 호출**로 더한다(이벤트 고리가 C++ 에서 부른다 —
    GIL 을 놓은 채 기다린다, 교착 없음). 그래야 파일 작업이 기다리는 중첩 이벤트 고리(`_run_merge_job`) 안에서 파일 손잡이를 놓는다 —
    `deleteLater` 는 그 고리가 끝날 때까지 지우지 않아 이름 바꾸기가 4초 기다리다 실패했다(실측). 이때 메인은 1초 남짓 선다."""
    from PyQt6 import sip
    from PyQt6.QtCore import QMetaObject, Q_ARG
    from PyQt6.QtMultimedia import QMediaPlayer
    _DYING[:] = [p for p in _DYING if not sip.isdeleted(p)]
    for o in objs:
        if o is None:
            continue
        try:
            if isinstance(o, QMediaPlayer):
                _DYING.append(o)
                o.blockSignals(True)                       # 261211-179: 지워지기 전의 늦은 자리·끝 신호가 다음 파일 것으로 적히지 않게
            o.deleteLater()
        except RuntimeError:                               # 이미 지워진 C++ 개체
            pass
    if free_now:
        q = Qt.ConnectionType.QueuedConnection
        for p in _DYING:                                   # 방금 놓은 것 + 앞서 놓았는데 아직 안 지워진 것
            try:
                QMetaObject.invokeMethod(p, "stop", q)
                QMetaObject.invokeMethod(p, "setSource", q, Q_ARG(QUrl, QUrl()))
            except RuntimeError:
                pass


def audio_output(parent):
    """재생기의 소리 출력을 만드는 한 길 — 동영상 보기 SOT §6.1(261211-183). FFmpeg 스레드는 제 개체를 지우며 이 개체의
    `disconnectNotify` 를 부르는데, sip 은 개체마다 **처음 한 번** '파이썬에서 다시 정의했나' 를 GIL 을 잡고 찾는다 — Qt 잠금을 쥔 채라,
    그때 메인이 GIL 을 쥐고 그 잠금을 기다리면 서로 기다려 멈췄다(py-spy 실측 스택). 만들자마자 메인에서 한 번 찾게 해 두면 그 뒤는 GIL 없이 지나간다."""
    from PyQt6.QtMultimedia import QAudioOutput
    a = QAudioOutput(parent)
    a.volumeChanged.connect(a.setVolume)
    a.volumeChanged.disconnect(a.setVolume)
    return a


SPEEDS = (0.25, 0.5, 1.0, 1.5, 2.0)
SEEK_S = 5            # J·L
SEEK_BIG_S = 60       # Shift+J·L
BAR_H = 40
BAR_HIDE_MS = 2500    # 재생 중 마우스가 멈추면 조작 줄을 숨긴다
KEYS = {Qt.Key.Key_Space, Qt.Key.Key_K, Qt.Key.Key_J, Qt.Key.Key_L, Qt.Key.Key_M,
        Qt.Key.Key_Comma, Qt.Key.Key_Period, Qt.Key.Key_BracketLeft, Qt.Key.Key_BracketRight,
        Qt.Key.Key_I, Qt.Key.Key_O}           # P5(§4.11): I·O 잘라낼 구간 시작·끝 표시


def fmt_ms(ms) -> str:
    s = int((ms or 0) // 1000)
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


def for_view(mv, mw):
    """그 본문 창의 재생기(없으면 만든다) — 본문 창 하나에 하나."""
    pb = mv.__dict__.get("_polyvid")
    if pb is None:
        pb = VideoPlayback(mv, mw)
        mv.__dict__["_polyvid"] = pb
    return pb


def sync(mw) -> None:
    """사진 모드 본문이 바뀐 뒤(`_photo_after_open`) — 동영상이면 조작 줄, 라이브 포토면 LIVE 단추, 아니면 놓는다."""
    mv = getattr(mw, "main_view", None)
    if mv is None:
        return
    doc = getattr(mv, "_doc", None)
    if getattr(doc, "is_video", False) or mv.__dict__.get("_polyvid") is not None or _live_partner(mw, doc):
        for_view(mv, mw).refresh()


def release_all(mw) -> None:
    """파일 작업 입구(`MainWindow._file_op_bg` — 지우기·옮기기·복사·이름 바꾸기·저장이 모두 지나는 배경 길) 앞에서 모든 본문 창의
    재생기를 놓는다(§4.4·R3) — 사진 모드 지우기는 '사진은 파일을 잡지 않는다' 로 핸들 놓기를 건너뛰므로 여기서 한 번 더."""
    drop_player(free_now=True)                       # 261211-134: 본문이 동영상이 아니어도 — 쉬는 자막 편집 창 재생기가 파일을 쥐고 있을 수 있다
    for mv in getattr(mw, "_mv", None) or [getattr(mw, "main_view", None)]:
        pb = mv.__dict__.get("_polyvid") if mv is not None else None
        if pb is not None and pb.player is None:
            drop_player(free_now=True)               # 앞서 놓은 것이 아직 지워지지 않았으면 그 손잡이도(§6.1)
        if pb is not None and pb.player is not None:
            keep = (pb.doc, pb.path) if not pb.live_for else (None, None)
            pb.release(free_now=True)                # §6.1(261211-117): 파일 작업 바로 앞 — 중첩 고리 안에서 손잡이를 놓는다
            if keep[1]:                              # 동영상 문서는 그대로 — 조작 줄만 다시(재생은 다시 누르면)
                pb._no_autoplay = True               # 261211-117: 자동 재생이 켜져 있어도 파일 작업 바로 앞에 다시 열지 않는다(손잡이)
                try:
                    pb.refresh()
                finally:
                    pb._no_autoplay = False


def _live_partner(mw, doc) -> str:
    """본문 사진이 라이브 포토면 묶인 짝 동영상(§4.8) — 책갈피창 목록이 묶은 것만."""
    if doc is None or not getattr(doc, "is_photo", False) or getattr(doc, "is_video", False) or getattr(doc, "is_broken", False):
        return ""
    try:
        return mw.bookmark_tree.live_partner_of(str(doc.path))
    except Exception:
        return ""


class _Seek(QSlider):
    """트랙 아무 곳이나 눌러 그 자리로(하이퍼링크 겹 `_SeekSlider` 와 같은 손맛)."""

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            from PyQt6.QtWidgets import QStyle
            self.setValue(QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), int(e.position().x()), self.width()))
            self.sliderMoved.emit(self.value())
        super().mousePressEvent(e)


class VideoPlayback(QObject):
    scrubReady = pyqtSignal(int, float, list)   # §4.13(P6): (세대, 간격 초, [JPEG…]) — 배경 스레드 → 메인(큐)

    def __init__(self, mv, mw):
        super().__init__(mv)
        self.mv, self.mw = mv, mw
        self.doc = None
        self.path = None
        self.player = None
        self.audio = None
        self._seeking = False
        self._shown_frame = False
        self._loop = False
        self._rate = 1.0
        self.live_for = None          # §4.8: 라이브 포토 움직임을 재생 중이면 그 사진 경로(이때 path = 짝 동영상)
        self.mark_in = self.mark_out = None   # §4.11(P5): I·O 로 표시한 구간(ms) — 다른 동영상으로 넘기면 지운다
        self._scrub = None            # §4.13(P6): 탐색바 미리보기 띠 (간격 초, [JPEG…]) — 열린 동영상 하나만
        self._scrub_for = None
        self._scrub_gen = 0
        self._scrub_proc = None
        self._scrub_pm = (-1, None)
        self.scrubReady.connect(self._on_scrub)
        self._side_subs = []          # §4.14(P7): 옆 자막 [(경로, [(시작 ms, 끝 ms, 글)])] — 동영상을 열 때 한 번 읽음
        self._sub_choice = None       # ('track', i) · ('file', i — 고른 것 가운데 첫째) · None(끔)
        self._sub_files = []          # 261211-144: 고른 옆 자막 차례들(여럿 체크 — 모두 보임)
        self._sub_shown = ""
        self._play_after = None       # §4.7(261211-105): 받은 뒤 다시 연 이 동영상을 곧바로 재생
        from viewer.video_resume import Keeper        # 261211-179(§4.25): 이어 보기 — 반복·LIVE 는 쉰다
        self.resume = Keeper(mw, lambda: mv.view.viewport(), lambda: bool(self._loop or self.live_for), self.restart)
        self._fetching = False
        view = mv.view
        # 재생 면 — 본문 뷰포트의 자식, 마우스 통과
        self.surface = QGraphicsView(view.viewport())
        self.surface.setObjectName("polyvidSurface")
        # 261211-104(동영상 보기 SOT §4.4): 회전 메타 동영상은 Qt 가 그릴 범위(boundingRect)를 회전 전 가로 띠로 잡아 그 띠만 다시 그린다 — 면 전체를 늘 다시
        self.surface.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.surface.setStyleSheet("background:#000;border:none;")
        self.surface.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.surface.setInteractive(False)
        self.surface.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.surface.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.surface.viewport().setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.surface.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.surface.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scene = QGraphicsScene(self.surface)
        from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
        self.item = QGraphicsVideoItem()
        self._scene.addItem(self.item)
        self.surface.setScene(self._scene)
        self.item.videoSink().videoFrameChanged.connect(self._on_frame)
        # §4.14(P7): 옆 자막 글자 — 같은 장면 위(반투명 띠 + 흰 글자). 들어 있는 트랙은 재생 면이 스스로 그린다
        #   261211-110: 그리는 층은 `video_subs.SubLayer` 한 길(슬라이드쇼·전체 화면·구간 창과 같다)
        from viewer.video_subs import SubLayer
        self._subs_layer = SubLayer(self._scene)
        self._sub_bg, self._sub_txt = self._subs_layer.bg, self._subs_layer.txt
        self.surface.hide()
        self._build_bar(view)
        # §4.8 LIVE 단추 — 본문 왼쪽 아래(움직이는 GIF ▶ 와 같은 자리 — 한 파일에 둘이 함께 뜨지 않는다)
        self.btn_live = QPushButton("LIVE", view)
        self.btn_live.setObjectName("polyvidLive")
        self.btn_live.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_live.setToolTip(tr("라이브 포토 — 누르면(또는 Shift 를 누르는 동안) 움직임을 봅니다"))
        from viewer.widgets.icons import LIVE_YELLOW       # 색 토큰(디자인 SOT §4.8) — 본문 위 겹침이라 늘 다크 꼴
        _ly = LIVE_YELLOW[True]
        self.btn_live.setStyleSheet("QPushButton{background:rgba(18,18,22,0.75);color:%s;border:1px solid %s;"
                                    "border-radius:4px;padding:2px 8px;font-weight:bold;}" % (_ly, _ly) +
                                    "QPushButton:hover{background:rgba(60,60,66,0.9);}")
        self.btn_live.clicked.connect(lambda: self.stop_live() if self.live_for else self.play_live())
        self.btn_live.hide()
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._maybe_hide_bar)
        # 자리 따라가기 — 그린 뒤·스크롤·크기
        if hasattr(mv, "pageRendered"):
            mv.pageRendered.connect(self.refresh)
        mv.documentClosed.connect(self.release)
        for sb in (view.horizontalScrollBar(), view.verticalScrollBar()):
            sb.valueChanged.connect(lambda _v: self._place())
            sb.rangeChanged.connect(lambda _a, _b: self._place())
        try:
            view.viewResized.connect(self._place)
        except Exception:
            pass
        view.installEventFilter(self)
        view.viewport().installEventFilter(self)
        self._vp = view.viewport()                   # §4.17: 자막 글 누름을 받는 곳

    # ── 조작 줄 ──
    def _build_bar(self, view):
        from viewer.widgets.icons import themed_icon
        self._ico = lambda n: themed_icon(n, True, 18, dpr=2.0)     # 줄이 늘 어두워 다크 꼴(하이퍼링크 겹과 같다)
        bar = self.bar = QWidget(view)
        bar.setObjectName("polyvidBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        from viewer.theme import MEDIA_LABEL, MEDIA_TRACK, media_bar_css, media_seek_css   # 261211-145 C12(디자인 SOT §2.5 '동영상 조작 줄' — 슬라이드쇼 바와 한 곳)
        bar.setStyleSheet(media_bar_css("polyvidBar"))
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(6)

        def btn(icon, tip, cb, text=""):
            b = QPushButton(self._ico(icon) if icon else QIcon(), text, bar)
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(cb)
            lay.addWidget(b)
            return b

        self.btn_play = btn("play_line", tr("재생·멈춤 (Space·K)"), self.toggle)
        self.btn_play.setObjectName("polyvidPlay")
        self.btn_restart = btn("restart", tr("처음부터"), self.restart)
        self.slider = _Seek(Qt.Orientation.Horizontal, bar)
        self.slider.setObjectName("polyvidSeek")
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider.setStyleSheet(media_seek_css())
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._seek_release)
        self.slider.sliderMoved.connect(self._seek_to)
        self.slider.setMouseTracking(True)          # §4.13(P6): 탐색바 미리보기 — 누르지 않아도 움직임이 온다
        self.slider.installEventFilter(self)
        lay.addWidget(self.slider, 1)
        self.lbl_time = QLabel("0:00 / 0:00", bar)
        self.lbl_time.setObjectName("polyvidTime")
        lay.addWidget(self.lbl_time)
        self.btn_mute = btn("volume", tr("소리 켬·끔 (M)"), self.toggle_mute)
        self.vol = QSlider(Qt.Orientation.Horizontal, bar)
        self.vol.setObjectName("polyvidVolume")
        self.vol.setRange(0, 100)
        self.vol.setFixedWidth(70)
        self.vol.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.vol.setToolTip(tr("소리 크기"))
        self.vol.valueChanged.connect(self._vol_changed)
        lay.addWidget(self.vol)
        self.btn_speed = btn(None, tr("재생 속도 ([ · ])"), self._speed_menu, "1×")
        self.btn_speed.setObjectName("polyvidSpeed")
        self.btn_loop = btn(None, tr("끝나면 처음부터 다시 — I·O 로 구간을 표시했으면 그 구간만"), self._loop_toggled, tr("반복"))
        self.btn_loop.setObjectName("polyvidLoop")
        self.btn_loop.setCheckable(True)
        # §4.14(P7) · §4.16: 동영상을 열면 늘 보인다 — 261211-123: 자막 만들기·고르기·지우기는 모두 이 단추의 메뉴(따로 단추 없음)
        # 261211-130: 왼쪽 클릭 = 켬·끔(자막이 없으면 '만들까요?'), 오른쪽 클릭 = 옵션 메뉴
        self.btn_subs = btn(None, cc_tip(True), self._subs_click, "CC")      # 261211-145 C11: 슬라이드쇼 바와 같은 꼴
        self.btn_subs.setObjectName("polyvidSubs")
        self.btn_subs.setCheckable(True)
        self.btn_subs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_subs.customContextMenuRequested.connect(lambda _p: self._subs_menu())
        self.btn_subs.hide()
        # P5(§4.10): 지금 프레임을 사진으로 — 색 그림 카메라(스크린샷과 같은 그림, 디자인 SOT §4.8 ③)
        from viewer.widgets.icons import color_icon
        self.btn_frame = btn(None, tr("지금 프레임을 사진으로 저장"), self._save_frame)
        self.btn_frame.setIcon(color_icon("camera", True, 18))
        self.btn_frame.setObjectName("polyvidFrame")
        # §4.4(261211-126): 전체 화면 = F5 와 같은 슬라이드쇼(발표 창) — 그 동영상·그 재생 자리부터, 맨 오른쪽
        self.btn_full = btn("fullscreen", tr("전체 화면 — 슬라이드쇼로 이어서 재생 (F5 · Esc 로 돌아옴)"), self.fullscreen)
        self.btn_full.setObjectName("polyvidFull")
        # §4.13(P6): 탐색바 미리보기 상자 — 줄과 같은 어두운 띠, 마우스 통과
        tip = self._tip = QFrame(view)
        tip.setObjectName("polyvidScrubTip")
        tip.setStyleSheet("#polyvidScrubTip{background:rgba(18,18,22,0.92);border:1px solid %s;border-radius:4px;}"
                          "QLabel{color:%s;background:transparent;}" % (MEDIA_TRACK, MEDIA_LABEL))
        tip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        tl = QVBoxLayout(tip)
        tl.setContentsMargins(3, 3, 3, 2)
        tl.setSpacing(1)
        self._tip_img = QLabel(tip)
        self._tip_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tip_time = QLabel(tip)
        self._tip_time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tl.addWidget(self._tip_img)
        tl.addWidget(self._tip_time)
        tip.hide()
        pic = self._pic()
        self.vol.blockSignals(True)
        self.vol.setValue(int(round(float(pic.get("video_volume", 0.8)) * 100)))
        self.vol.blockSignals(False)
        bar.hide()

    def _pic(self) -> dict:
        try:
            return self.mw._photo_prefs()
        except Exception:
            return {}

    # ── 붙이기·놓기 ──
    def refresh(self):
        """본문 문서가 동영상이면 그 동영상에 붙고(다른 파일이면 앞 것을 놓고), 라이브 포토면 LIVE 단추, 아니면 놓는다. 자리를 맞춘다."""
        doc = getattr(self.mv, "_doc", None)
        partner = _live_partner(self.mw, doc) if getattr(self.mw, "_photo_mode", False) else ""
        if partner:
            here = str(doc.path)
            if self.live_for != here and self.path is not None:
                self.release()                       # 앞 동영상·앞 라이브 재생
            self.btn_live.adjustSize()
            self._place_live_button()
            self.btn_live.show()
            self.btn_live.raise_()
            if self.live_for == here:
                self._place()
            return
        self.btn_live.hide()
        if not getattr(doc, "is_video", False) or not getattr(self.mw, "_photo_mode", False):
            self.release()
            _pool_release(None)                              # 261211-145 C9: 쉬는 편집 창 재생기의 동영상 손잡이도
            return
        path = str(doc.path)
        if path == self.path and doc is not self.doc and getattr(self.doc, "cloud", False) and not getattr(doc, "cloud", False):
            self.path = None                                 # 261211-112: 받은 뒤 배경 열기로 다시 연 같은 파일 — 새 문서로 본다(▶ 뒤 재생)
        if path != self.path:
            self.release()
            _pool_release(path)                              # 261211-145 C9: 다른 동영상을 쥔 쉬는 편집 창 재생기는 놓는다
            self.mark_in = self.mark_out = None
            self.doc, self.path = doc, path
            self._subs_load()
            self._set_time(0, int((getattr(getattr(doc, "info", None), "duration_s", 0) or 0) * 1000))
            self.btn_play.setIcon(self._ico("play_line"))
            self._update_mute_icon()
            cloud = getattr(doc, "cloud", False)
            if self._play_after == path and not cloud:       # §4.7(261211-105): ▶ 로 받은 뒤 다시 연 것
                self._play_after = None
                QTimer.singleShot(0, self.play)
            elif self._pic().get("video_autoplay", False) and not self.elsewhere() and not cloud and not getattr(self, "_no_autoplay", False):
                QTimer.singleShot(0, self.play)              # 자동 재생은 클라우드 전용을 받지 않는다(§4.7)
        self.doc = doc
        if not getattr(doc, "cloud", False):
            video_warm.touch()                   # 261211-182(§6.1): 첫 재생 앞에 소리 장치를 미리 깨운다
        self._place()
        self._show_bar(True)

    def release(self, free_now: bool = False):
        """재생기를 놓는다 — 파일 손잡이·디코더를 쥐지 않는다(§4.4). `free_now` — 파일 작업 바로 앞(§6.1 `drop_player`)."""
        self._hide_timer.stop()
        self.resume.end()                            # 261211-179(§4.25): 마지막 자리를 적는다
        self.sub_edit_end(False)                     # §4.17: 고치던 글 칸은 버린다
        p, a = self.player, self.audio
        self.player = self.audio = None
        if p is not None or free_now:
            drop_player(p, a, free_now=free_now)            # §6.1(261211-117): 파이썬에서 stop() 을 부르지 않는다 — 교착
        self._shown_frame = False
        self.surface.hide()
        self.bar.hide()
        if self.__dict__.get("_cz") is not None:
            self._cz.cancel()
            self._cz.hide()
        self._scrub_drop()
        self._side_subs, self._sub_choice, self._sub_files = [], None, []
        self._sub_set("")
        self.btn_subs.hide()
        self.doc = self.path = None
        self.live_for = None

    # ── §4.10·§4.11(P5) 프레임 저장·구간 표시 ──
    def position_ms(self) -> int:
        return int(self.player.position()) if self.player is not None else int(self.slider.value())

    def set_mark(self, start: bool) -> None:
        pos = self.position_ms()
        if start:
            self.mark_in = pos
            if self.mark_out is not None and self.mark_out <= pos:
                self.mark_out = None
        else:
            self.mark_out = pos
            if self.mark_in is not None and self.mark_in >= pos:
                self.mark_in = None
        self._set_time(pos, self.slider.maximum())
        try:
            self.mw.status.showMessage(tr("구간 {a}–{b} — 동영상 메뉴 '구간 잘라 새 파일로' 로 저장합니다.").format(
                a=fmt_ms(self.mark_in or 0), b=fmt_ms(self.mark_out) if self.mark_out is not None else "…"), 6000)
        except Exception:
            pass

    def _save_frame(self):
        if not self.path:
            return
        if self.playing():
            self.pause()
        from viewer import video_edit
        QTimer.singleShot(0, lambda p=self.path, t=self.position_ms() / 1000.0: video_edit.ui_save_frame(self.mw, p, t))

    # ── §4.8 라이브 포토 움직임 ──
    def play_live(self):
        """본문 사진의 짝 동영상을 그 자리에서 한 번 — 끝나면 사진으로(조작 줄 없음). 소리는 동영상 설정을 따른다."""
        doc = getattr(self.mv, "_doc", None)
        partner = _live_partner(self.mw, doc)
        if not partner:
            return
        from viewer import video_io
        if video_io.is_cloud(partner):                       # §4.7(261211-105): 짝이 클라우드 전용 — 먼저 받기
            QTimer.singleShot(0, lambda p=partner: self._fetch_then(p, lambda _p: self.play_live()))
            return
        self.release()
        self.doc, self.path, self.live_for = doc, partner, str(doc.path)
        self._place()
        p = self._ensure_player()
        p.setLoops(1)
        p.mediaStatusChanged.connect(self._on_live_status)
        p.play()

    def stop_live(self):
        if self.live_for:
            self.release()
            self.refresh()                           # LIVE 단추는 그대로

    def _on_live_status(self, st):
        from PyQt6.QtMultimedia import QMediaPlayer
        if st == QMediaPlayer.MediaStatus.EndOfMedia and self.live_for:
            QTimer.singleShot(0, self.stop_live)

    def _place_live_button(self):
        view = self.mv.view
        b = self.btn_live
        b.move(12, max(0, view.viewport().height() - b.height() - 12))

    def is_attached(self) -> bool:
        return self.path is not None

    # ── 재생 ──
    def _cloud(self) -> bool:
        """§4.7(261211-105): 지금 파일이 클라우드 전용(받은 것은 빼고) — 재생기에 주지 않는다."""
        from viewer import video_io
        return bool(self.path) and video_io.is_cloud(self.path)

    def _fetch_then(self, path, after) -> None:
        """§4.7 내려받기 한 길(`video_fetch.ensure_local`) — 받았으면 `after(path)`. 받는 동안 다시 부르면 무시."""
        if self._fetching or not path:
            return
        self._fetching = True
        try:
            from viewer import video_fetch
            ok = video_fetch.ensure_local(self.mw, [path], tr("재생"))
        finally:
            self._fetching = False
        if ok:
            after(path)

    def _reopen(self, path) -> None:
        """받은 뒤 그 동영상을 다시 연다 — 포스터·정보를 읽는다(안내 쪽을 바꾼다)."""
        from viewer.pathutil import norm_key
        cur = self.mv.current_file() if hasattr(self.mv, "current_file") else None
        if not cur or norm_key(str(cur)) != norm_key(str(path)):
            return
        try:
            if self.mv is getattr(self.mw, "main_view", None) and hasattr(self.mw, "_crop_reload"):
                self.mw._crop_reload(path, 0)
            else:
                self.mv.load_document(str(path), 0)
        except Exception:
            pass

    def _ensure_player(self):
        if self.player is not None:
            return self.player
        if self._cloud():
            return None                                    # §4.7(261211-105) — 부르는 쪽이 받기를 묻는다
        from PyQt6.QtMultimedia import QMediaPlayer
        p = self.player = QMediaPlayer(self)
        a = self.audio = audio_output(self)
        pic = self._pic()
        a.setVolume(max(0.0, min(1.0, float(pic.get("video_volume", 0.8)))))
        a.setMuted(bool(pic.get("video_muted", False)))
        p.setAudioOutput(a)
        p.setVideoOutput(self.item)
        p.positionChanged.connect(self._on_pos)
        p.durationChanged.connect(self._on_dur)
        p.playbackStateChanged.connect(self._on_state)
        p.errorOccurred.connect(self._on_err)
        p.mediaStatusChanged.connect(self._on_media)        # 261211-179(§4.25)
        p.tracksChanged.connect(self._subs_tracks)          # §4.14(P7)
        p.setLoops(QMediaPlayer.Loops.Infinite if self._loop else 1)
        p.setPlaybackRate(self._rate)
        p.setSource(QUrl.fromLocalFile(self.path))
        return p

    def elsewhere(self) -> bool:
        """§4.15(P8): 슬라이드쇼(발표 창 — 261211-126 부터 전체 화면 단추도 이 길)가 보이는 중 — 본문은 재생하지 않는다(소리 둘이 겹치지 않게)."""
        for k in ("_present",):
            w = self.mw.__dict__.get(k)
            try:
                if w is not None and w.isVisible():
                    return True
            except RuntimeError:
                pass
        return False

    def play(self):
        if not self.path or self.elsewhere():
            return
        if self._cloud():                     # §4.7(261211-105): 사용자가 고른 재생 — 먼저 받기를 묻고, 받으면 다시 열어 재생
            QTimer.singleShot(0, lambda p=self.path: self._fetch_then(p, self._play_fetched))
            return
        if self.player is None and not self.live_for:
            self.resume.begin(self.path, self.slider.maximum())   # 261211-179(§4.25): 첫 재생 — 보던 자리부터
        self._ensure_player().play()
        self._scrub_start()                 # §4.13(P6): 미리보기 띠는 처음 쓸 때

    def _on_media(self, st):
        """261211-179(§4.25): 불러오기 전의 자리 옮기기는 버려진다 — 불러온 뒤 한 번. 끝까지 봤으면 기억을 지운다."""
        from PyQt6.QtMultimedia import QMediaPlayer
        if st == QMediaPlayer.MediaStatus.LoadedMedia:
            self.resume.loaded(self.player)
        elif st == QMediaPlayer.MediaStatus.EndOfMedia:
            self.resume.finished()

    def pause(self):
        if self.player is not None:
            self.player.pause()

    def playing(self) -> bool:
        from PyQt6.QtMultimedia import QMediaPlayer
        return self.player is not None and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def toggle(self):
        self.pause() if self.playing() else self.play()

    def _play_fetched(self, path) -> None:
        self._play_after = path
        self._reopen(path)
        if self.path == path and not getattr(self.doc, "cloud", False) and self._play_after == path:
            self._play_after = None                  # 다시 열지 않았다(본문이 다른 파일) — 여기서 바로
            self.play()

    def restart(self):
        if self.path and self._ensure_player() is not None:
            if self.resume.path is None:
                self.resume.begin(self.path, self.slider.maximum())
            self.resume.restarted()                  # 261211-179(§4.25): '처음부터' — 기억도 지운다
            self.player.setPosition(0)
            self.player.play()

    def seek_by(self, ms: int):
        if not self.path:
            return
        p = self._ensure_player()
        if p is None:
            return
        self._resume_manual()
        dur = p.duration() or self.slider.maximum()
        p.setPosition(max(0, min(int(dur) if dur else 1 << 30, p.position() + int(ms))))

    def _resume_manual(self):
        """261211-179(§4.25): 재생 앞에 자리를 직접 골랐다(탐색바·10초·프레임) — 이어 보기 자리로 덮지 않고, 여기부터 적는다."""
        if self.resume.path is None and not self.live_for:
            self.resume.begin(self.path, self.slider.maximum())
        self.resume.cancel()

    def step_frame(self, n: int):
        """멈춘 채 한 프레임 앞·뒤(§4.4 `,`·`.`) — 재생 중이면 먼저 멈춘다."""
        if not self.path:
            return
        self.pause()
        fps = float(getattr(getattr(self.doc, "info", None), "fps", 0) or 30.0)
        self.seek_by(int(round(n * 1000.0 / fps)))

    def set_rate(self, r: float):
        self._rate = float(r)
        if self.player is not None:
            self.player.setPlaybackRate(self._rate)
        self.btn_speed.setText(("%g×" % self._rate))

    def rate_step(self, d: int):
        i = min(range(len(SPEEDS)), key=lambda k: abs(SPEEDS[k] - self._rate))
        self.set_rate(SPEEDS[max(0, min(len(SPEEDS) - 1, i + d))])

    def _speed_menu(self):
        m = QMenu(self.bar)
        for r in SPEEDS:
            a = m.addAction("%g×" % r)
            a.setCheckable(True)
            a.setChecked(abs(r - self._rate) < 1e-6)
            a.triggered.connect(lambda _=False, v=r: self.set_rate(v))
        from viewer.modal_util import run_menu
        run_menu(m, self.btn_speed.mapToGlobal(self.btn_speed.rect().topLeft()))   # 261211-160: 닫으면 지움 한 길(-150 C1)

    def _loop_toggled(self):
        self._loop = self.btn_loop.isChecked()
        if self.player is not None:
            from PyQt6.QtMultimedia import QMediaPlayer
            self.player.setLoops(QMediaPlayer.Loops.Infinite if self._loop else 1)
        self._set_time(self.position_ms(), self.slider.maximum())

    def ab_range(self):
        """§4.13(P6) A-B 반복 구간 (a, b|None) ms — '반복' 이 켜져 있고 I·O 중 하나라도 있을 때만, 아니면 None."""
        if not self._loop or (self.mark_in is None and self.mark_out is None):
            return None
        a = int(self.mark_in or 0)
        b = int(self.mark_out) if self.mark_out is not None else None
        if b is not None and b <= a:
            return None
        return a, b

    def toggle_mute(self):
        pic = self._pic()
        pic["video_muted"] = not bool(pic.get("video_muted", False))
        if self.audio is not None:
            self.audio.setMuted(pic["video_muted"])
        self._update_mute_icon()

    def _vol_changed(self, v):
        pic = self._pic()
        pic["video_volume"] = round(v / 100.0, 2)
        if v > 0 and pic.get("video_muted"):
            pic["video_muted"] = False
        if self.audio is not None:
            self.audio.setVolume(v / 100.0)
            self.audio.setMuted(bool(pic.get("video_muted", False)))
        self._update_mute_icon()

    def _update_mute_icon(self):
        pic = self._pic()
        muted = bool(pic.get("video_muted", False)) or self.vol.value() == 0
        self.btn_mute.setIcon(self._ico("mute" if muted else "volume"))

    def fullscreen(self):
        """전체 화면 — F5 와 같은 슬라이드쇼(발표 창, 발표 SOT §6.4 조절 바)를 이 동영상·지금 재생 자리부터(261211-126).
        종전은 하이퍼링크 겹(`MediaOverlay`)에 넘겼다 — 조절 바·넘김·자막 메뉴가 슬라이드쇼와 달랐다. 본문 재생기는 발표 창이 놓는다."""
        if not self.path:
            return
        if self._cloud():                     # §4.7(261211-105): 발표 창 재생기에도 클라우드 전용을 주지 않는다 — 받은 뒤 처음부터
            QTimer.singleShot(0, lambda p=self.path: self._fetch_then(p, self._full_fetched))
            return
        pos = self.player.position() if self.player is not None else 0
        self.pause()
        self.resume.keep()                   # 261211-179(§4.25)
        self._open_full(self.path, pos)

    def _full_fetched(self, path) -> None:
        self._reopen(path)
        self._open_full(path, 0)

    def _open_full(self, path, pos) -> None:
        self.mw.__dict__["_polyvid_start"] = (str(path), int(pos or 0), float(self._rate))   # PresentPlayback.sync 가 한 번 쓰고 지운다
        try:
            self.mw._open_presentation()
        finally:
            if self.mw.__dict__.get("_present") is None:
                self.mw.__dict__.pop("_polyvid_start", None)

    # ── 재생기 신호 ──
    def _on_frame(self, f):
        if not self._shown_frame and f.isValid() and self.player is not None:
            self._shown_frame = True
            self._place()
            self.surface.show()
            self.surface.raise_()
            self.bar.raise_()

    def _on_pos(self, ms):
        video_warm.touch()                       # 261211-182(§6.1): 재생하는 동안 소리 장치를 깨워 둔다
        ab = self.ab_range()
        if ab is not None and not self._seeking and self.player is not None:
            a, b = ab
            if (b is not None and ms >= b) or ms < a - 250:     # §4.13: 끝에 닿거나 시작보다 앞(파일 끝에서 처음으로 돈 것 포함)
                self.player.setPosition(a)
                return
        self.resume.on_pos(ms, self.slider.maximum())               # 261211-179(§4.25)
        if self._sub_files:                                        # §4.14(P7) 옆 자막 — 그 시각 글, 고른 것 모두(261211-144)
            from viewer import video_io
            self._subs_layer.set_texts([video_io.sub_at(self._side_subs[i][1], ms)
                                        for i in self._sub_files if 0 <= i < len(self._side_subs)])
        if not self._seeking:
            self.slider.blockSignals(True)
            self.slider.setValue(int(ms))
            self.slider.blockSignals(False)
        self._set_time(ms, self.slider.maximum())

    def _on_dur(self, ms):
        self.slider.setRange(0, max(0, int(ms)))
        self._set_time(self.slider.value(), ms)

    def _set_time(self, pos, dur):
        if dur and self.slider.maximum() != int(dur):
            self.slider.setRange(0, int(dur))
        txt = "%s / %s" % (fmt_ms(pos), fmt_ms(dur))
        if self.mark_in is not None or self.mark_out is not None:      # P5(§4.11): 표시한 구간
            txt += "  %s[%s–%s]" % ("↻" if self.ab_range() is not None else "",
                                   fmt_ms(self.mark_in or 0), fmt_ms(self.mark_out) if self.mark_out is not None else "…")
        self.lbl_time.setText(txt)

    def _on_state(self, _st):
        on = self.playing()
        self.btn_play.setIcon(self._ico("pause" if on else "play_line"))
        if self.live_for:
            return
        self.click_zones().sync()
        if on:
            self._hide_timer.start(BAR_HIDE_MS)
        else:
            self.resume.keep()                       # 261211-179(§4.25): 멈춤 — 디스크에도
            self._show_bar(True)

    def _on_err(self, *_a):
        msg = self.player.errorString() if self.player is not None else ""
        try:
            self.mw.status.showMessage(tr("이 동영상을 재생할 수 없습니다 — {e}").format(e=msg or "?"), 6000)
        except Exception:
            pass
        path, doc = self.path, self.doc
        self.release()                        # 포스터는 그대로 남는다
        self.doc, self.path = doc, path
        self._show_bar(True)

    def _seek_to(self, v):
        if self.path and self._ensure_player() is not None:
            self._resume_manual()
            self.player.setPosition(int(v))

    def _seek_release(self):
        self._seeking = False
        self._seek_to(self.slider.value())

    # ── 자리 ──
    def _place(self):
        if not self.path:
            if self.btn_live.isVisible():
                self._place_live_button()
            return
        view = self.mv.view
        vh = view.viewport().height()
        if self.btn_live.isVisible():
            self._place_live_button()
        self.bar.setGeometry(8, max(0, view.height() - BAR_H - 8 - (view.height() - vh)), max(120, view.width() - 16), BAR_H)
        item = getattr(self.mv, "_page_item", None)
        if item is None:
            return
        try:
            r = view.mapFromScene(item.sceneBoundingRect()).boundingRect()
        except RuntimeError:                  # 그 사이 장면을 비웠다
            return
        self.surface.setGeometry(r)
        w, h = float(r.width()), float(r.height())
        rot = int(getattr(self.doc, "rotation", 0) or 0) % 360
        iw, ih = (h, w) if rot in (90, 270) else (w, h)
        self.item.setSize(QSizeF(iw, ih))
        self.item.setTransformOriginPoint(iw / 2.0, ih / 2.0)
        self.item.setRotation(rot)
        self.item.setPos((w - iw) / 2.0, (h - ih) / 2.0)
        self._scene.setSceneRect(QRectF(0, 0, w, h))
        self.surface.resetTransform()
        self._sub_layout()
        if self.surface.isVisible():
            self.bar.raise_()
        self.click_zones().sync()                    # 261211-172(§4.23): 둥근 단추도 영상 자리를 따라

    def _show_bar(self, on: bool):
        if not self.path or self.live_for:
            self.bar.hide()
            return
        self.bar.setVisible(on)
        if on:
            self._place()
            self.bar.raise_()
            if self.playing():
                self._hide_timer.start(BAR_HIDE_MS)

    def _maybe_hide_bar(self):
        if self.playing() and not self.bar.underMouse():
            self.bar.hide()
            self._tip.hide()

    # ── §4.14(P7) 자막 ──
    def _subs_load(self) -> None:
        """옆 자막 파일을 읽고(작은 글자 파일), 기억한 켬·끔대로 고른다 — 들어 있는 트랙은 재생기가 열린 뒤(`_subs_tracks`)."""
        from viewer import video_subs
        self.sub_edit_end(False)
        video_subs.sync_size(self.mw)                       # 261211-132(§4.19 의 5): 자막 크기
        self._side_subs = video_subs.load_files(self.path, getattr(self.doc, "cloud", False))
        self._subs_layer.files = self._side_subs
        on = bool(self._side_subs and self._pic().get("video_subs", True))
        self._sub_files = video_subs.initial_pick(self.mw, self._side_subs, self.path) if on else []   # 261211-144: 기억한 꼬리들
        self._sub_choice = ("file", self._sub_files[0]) if self._sub_files else None
        self._subs_button()
        _text_follow(self)                                   # 261211-132(§4.19 의 1)

    def _tracks(self) -> list:
        return list(self.player.subtitleTracks()) if self.player is not None else []

    def _subs_tracks(self) -> None:
        """재생기가 트랙을 알았다 — 켬이면 들어 있는 첫 트랙을 옆 파일보다 먼저."""
        if self._tracks() and self._pic().get("video_subs", True) and (self._sub_choice is None or self._sub_choice[0] == "file"):
            self._sub_choice = ("track", 0)
            self._sub_files = []
        self._subs_apply()

    def _subs_apply(self) -> None:
        if self.player is not None:
            c = self._sub_choice
            self.player.setActiveSubtitleTrack(c[1] if c and c[0] == "track" else -1)
        if not self._sub_files:
            self._sub_set("")
        elif self.player is not None:
            self._on_pos(self.player.position())
        self._subs_button()
        _text_follow(self)                                   # 261211-132(§4.19 의 1): 텍스트 창 자막 목록도 고른 자막으로

    def subs_refresh_view(self) -> None:
        """보이는 자막 값·크기가 바뀌었다 — 지금 시각 글을 다시."""
        self._sub_shown = None
        if self.player is not None and self._sub_files:
            self._on_pos(self.player.position())

    def _subs_button(self) -> None:
        has = bool(self._side_subs or self._tracks())
        self.btn_subs.setVisible(bool(self.path))           # §4.16(261211-119): 늘 — 자막이 없으면 누를 때 '만들까요?'(261211-123)
        self.btn_subs.setChecked(bool(has and self._sub_choice))

    def has_subs(self) -> bool:
        return bool(self._side_subs or self._tracks())

    def subs_work(self) -> None:
        """§4.22(261211-171) — 자막 만들기·관리 창(메뉴가 닫힌 뒤). 자막이 없으면 첫 단계 '영상 음성 인식' 으로 열린다."""
        if not self.path or self.live_for:
            return
        from viewer import video_submake_ui
        QTimer.singleShot(0, lambda: video_submake_ui.ui_open(self.mw, self))

    def make_subs(self) -> None:
        """§4.16 — 지금 동영상의 자막 만들기 = 자막 만들기·관리 창(261211-171 — 인식은 창 안 첫 단계에서)."""
        self.subs_work()

    def subs_choose(self, choice) -> None:
        """자막 하나 고름(None = 끔) — `subs_set` 의 짧은 길(옆 파일 하나만 또는 트랙)."""
        _subs_choose(self, choice)

    def subs_files(self) -> list:
        return list(self._sub_files)

    def subs_set(self, files=(), track=None) -> None:
        """보이는 자막(261211-144) — 옆 파일 차례들(여럿, 모두 보임) 또는 들어 있는 트랙 하나, 둘 다 없으면 끔.
        켬·끔(`picture.video_subs`)과 고른 꼬리(`video_sub_pick`)를 기억한다."""
        from viewer import video_subs
        files = sorted({int(i) for i in files if 0 <= int(i) < len(self._side_subs)})
        self._sub_files = [] if track is not None else files
        self._sub_choice = ("track", track) if track is not None else (("file", files[0]) if files else None)
        self._pic()["video_subs"] = self._sub_choice is not None
        video_subs.set_picked(self.mw, self._side_subs, self.path, files)
        self._subs_apply()

    def subs_toggle(self) -> None:
        """CC 왼쪽 클릭(261211-130) — 켜져 있으면 끄고(고른 것을 기억), 꺼져 있으면 마지막에 고른 것으로 켠다(없거나 사라졌으면 첫 자막)."""
        _subs_toggle(self)

    def subs_options(self) -> list:
        """(글, 고름) — 끔 · 들어 있는 트랙마다 · 옆 파일마다."""
        from PyQt6.QtMultimedia import QMediaMetaData
        out = [(tr("끔"), None)]
        for i, md in enumerate(self._tracks()):
            lang = md.stringValue(QMediaMetaData.Key.Language) or md.stringValue(QMediaMetaData.Key.Title)
            out.append((tr("자막 {n}").format(n=i + 1) + (" — " + lang if lang else ""), ("track", i)))
        for i, (f, _c) in enumerate(self._side_subs):
            out.append((Path(f).name, ("file", i)))
        return out

    def _subs_click(self) -> None:
        """CC 왼쪽 클릭 — 자막이 하나도 없으면 '자막이 없습니다. 만들까요?'(261211-123), 있으면 켬·끔(261211-130 — 종전은 메뉴, 메뉴는 오른쪽 클릭)."""
        self._subs_button()
        if not self.has_subs() and not self.live_for:
            from PyQt6.QtWidgets import QMessageBox
            box = QMessageBox(QMessageBox.Icon.Question, tr("자막"),
                              tr("이 동영상에는 자막이 없습니다. 말소리를 인식해 자막을 만들까요?"), parent=self.mw)
            box.setObjectName("polyvidSubsAsk")
            yes = box.addButton(tr("자막 만들기"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr("다른 자막 파일 열기"), QMessageBox.ButtonRole.ActionRole).setObjectName("polyvidSubsAskOpen")
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(yes)
            from viewer import modal_util
            modal_util.run_modal(box)                    # 닫힌 창은 지운다(지우기는 다음 차례 — 아래 clickedButton 은 그대로)
            b = box.clickedButton()
            if b is yes:
                self.make_subs()
            elif b is not None and b.objectName() == "polyvidSubsAskOpen":
                self.subs_open_file()
            return
        self.subs_toggle()
        self._subs_button()

    def subs_menu(self, parent) -> QMenu:
        """CC 메뉴(261211-123) — 끔·트랙(하나)·옆 파일(여럿 체크, 261211-144) · 자막 만들기·관리 · 다른 자막 파일 열기 · 자막 삭제 · 자막 크기.
        261211-170(사용자 지시 '자막 만들기 창 -> 자막 만들기.관리 (기존 자막 편집 항목, 자막 다시만들기 등의 항목 삭제)', '이 자막 파일지우기 -> 자막 삭제'):
        종전 '자막 만들기'·'자막 다시 만들기'·'자막 만들기 창'·'자막 편집'·'이 자막 파일 지우기'(하위 메뉴) 다섯을 둘로.
        부르는 쪽이 `run_menu`(닫으면 지움 — 261211-150 C1·-160)."""
        m = keep_open_menu(parent)
        m.setObjectName("polyvidSubsMenu")
        subs_pick_actions(m, self)                           # 261211-144: 끔 · 트랙(하나) · 옆 파일(여럿 체크 — 메뉴가 닫히지 않음)
        m.addSeparator()
        if not self.live_for:
            wk = m.addAction(tr("자막 만들기·관리"))            # §4.22(261211-171) — 음성 인식·원문 전체 자막·추가 언어·나누기·적용
            wk.setObjectName("polyvidSubsWork")
            wk.setToolTip(tr("음성 인식으로 자막을 만들고, 원문 전체 자막·추가 언어·나누기 단계로 고쳐 자막 파일을 저장합니다"))
            wk.triggered.connect(lambda _=False: self.subs_work())
        op = m.addAction(tr("다른 자막 파일 열기"))
        op.setObjectName("polyvidSubsOpen")
        op.triggered.connect(lambda _=False: self.subs_open_file())
        dl = m.addAction(tr("자막 삭제"))                    # 261211-170: 지울 파일을 창에서 고르고 다시 묻는다
        dl.setObjectName("polyvidSubsDelete")
        dl.setEnabled(bool(self._side_subs))
        if not dl.isEnabled():
            dl.setToolTip(tr("옆 자막 파일이 없습니다 — 동영상 안에 들어 있는 자막은 지우지 않습니다"))
        dl.triggered.connect(lambda _=False: QTimer.singleShot(0, self.subs_delete_ui))
        subs_view_menu(m, self)                              # 261211-132(§4.19 의 5): 자막 크기 — 원본·번역·함께는 261211-144 에 없앰(여럿 체크로)
        return m

    def subs_edit(self):
        """§4.17 의 줄 고치기 — 261211-171 부터 자막 만들기·관리 창(나누기·적용 단계)."""
        self.sub_edit_end(False)
        from viewer import video_subedit
        return video_subedit.ui_edit(self.mw, self)

    def subs_delete_ui(self) -> list:
        """CC '자막 삭제'(261211-170) — 창 `polyvidSubsDeleteDialog` 에서 지울 옆 자막 파일을 체크(보이는 것은 줄 색 견본)하고 [삭제] →
        '정말 지울까요?'(`polyvidSubsDeleteConfirm`) → 휴지통. 지운 경로들(취소면 빈 목록)."""
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout
        from viewer import modal_util, video_subs
        if not self._side_subs:
            return []
        dlg = QDialog(self.mw)
        dlg.setObjectName("polyvidSubsDeleteDialog")
        dlg.setWindowTitle(tr("자막 삭제"))
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(tr("지울 자막 파일을 체크하세요 — 휴지통으로 보냅니다(동영상 안에 들어 있는 자막은 지우지 않음)."), dlg))
        lst = QListWidget(dlg)
        lst.setObjectName("polyvidSubsDeleteList")
        shown = self.subs_files() if self._sub_choice and self._sub_choice[0] == "file" else []
        for i, (f, _c) in enumerate(self._side_subs):
            it = QListWidgetItem(Path(str(f)).name)
            if i in shown:
                it.setIcon(video_subs.swatch_icon(video_subs.line_color(shown.index(i))))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, i)
            lst.addItem(it)
        lay.addWidget(lst)
        bb = QDialogButtonBox(dlg)
        b_del = bb.addButton(tr("삭제"), QDialogButtonBox.ButtonRole.AcceptRole)
        b_del.setObjectName("polyvidSubsDeleteOk")
        bb.addButton(tr("취소"), QDialogButtonBox.ButtonRole.RejectRole)
        b_del.setEnabled(False)
        lst.itemChanged.connect(lambda _it: b_del.setEnabled(any(lst.item(r).checkState() == Qt.CheckState.Checked for r in range(lst.count()))))
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg.resize(460, 320)
        if modal_util.run_modal(dlg) != QDialog.DialogCode.Accepted.value:     # exec 은 int
            return []
        idx = [int(lst.item(r).data(Qt.ItemDataRole.UserRole)) for r in range(lst.count()) if lst.item(r).checkState() == Qt.CheckState.Checked]
        if not idx:
            return []
        from PyQt6.QtWidgets import QMessageBox
        names = [Path(str(self._side_subs[i][0])).name for i in idx]
        box = QMessageBox(QMessageBox.Icon.Warning, tr("자막 삭제"),
                          tr("자막 파일 {n}개를 정말 지울까요? 휴지통으로 보냅니다.").format(n=len(idx)) + "\n\n" + "\n".join(names), parent=self.mw)
        box.setObjectName("polyvidSubsDeleteConfirm")
        yes = box.addButton(tr("삭제"), QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        modal_util.run_modal(box)
        if box.clickedButton() is not yes:
            return []
        return self.subs_delete_many(idx)

    # ── §4.17(261211-124) 본문에서 자막을 눌러 바로 고침 ──
    def _sub_hit(self, pos) -> bool:
        """본문 창 viewport 좌표 `pos` 가 보이는 옆 자막 글 위인가."""
        c = self._sub_choice
        if not (c and c[0] == "file") or not self._sub_bg.isVisible() or not self.surface.isVisible():
            return False
        p = pos.toPoint() - self.surface.pos()
        try:
            sp = self.surface.mapToScene(p)
        except RuntimeError:
            return False
        return self._sub_bg.sceneBoundingRect().contains(sp)

    def sub_edit_start(self) -> bool:
        """영상을 멈추고 그 자리 자막 글 칸을 띄운다 — Enter 저장(곧바로 파일에)·Shift+Enter 줄바꿈·Esc 취소·바깥 누르면 저장."""
        from PyQt6.QtWidgets import QPlainTextEdit
        from viewer import video_subedit
        c = self._sub_choice
        if self.__dict__.get("_inline") or not (c and c[0] == "file" and 0 <= c[1] < len(self._side_subs)):
            return False
        if self.playing():
            self.pause()
        ms = self.player.position() if self.player is not None else 0
        f, cues = self._side_subs[c[1]]
        k = video_subedit.cue_at(cues, int(ms))
        if k is None:
            return False
        vp = self.mv.view.viewport()
        ed = QPlainTextEdit(vp)
        ed.setObjectName("polyvidSubInline")
        ed.setToolTip(tr("Enter 저장 · Shift+Enter 줄바꿈 · Esc 취소"))
        fnt = self._sub_txt.font()
        ed.setFont(fnt)
        from viewer.theme import MEDIA_ACCENT
        ed.setStyleSheet("QPlainTextEdit{background:rgba(0,0,0,215);color:#fff;border:2px solid %s;}" % MEDIA_ACCENT)
        ed.setPlainText(cues[k][2])
        r = self.surface.mapFromScene(self._sub_bg.sceneBoundingRect()).boundingRect().translated(self.surface.pos())
        lines = max(2, cues[k][2].count("\n") + 2)
        h = int(fnt.pixelSize() * 1.45 * lines) + 12
        w = max(r.width() + 40, 360)
        w = min(w, vp.width() - 16)
        x = max(8, min(r.center().x() - w // 2, vp.width() - w - 8))
        y = max(8, min(r.bottom() - h, vp.height() - h - 8))
        ed.setGeometry(int(x), int(y), int(w), int(h))
        ed.selectAll()
        ed.installEventFilter(self)
        self._inline = (ed, c[1], k, cues[k])
        self.click_zones().sync()                    # 261211-172(§4.23 의 5): 고치는 동안 둥근 단추를 감춘다
        self._sub_bg.hide()
        self._sub_txt.hide()
        ed.show()
        ed.raise_()
        ed.setFocus()
        return True

    def sub_edit_end(self, save: bool = True) -> bool:
        """바로 고침 끝 — `save` 면 바뀐 글을 그 자막 파일에 곧바로(배경, `.srt` 가 아니면 같은 이름 `.srt`). 글을 비우면 그 줄을 뺀다."""
        st = self.__dict__.get("_inline")
        if not st:
            return False
        self._inline = None
        ed, fi, k, old = st
        text = ed.toPlainText().strip()
        ed.removeEventFilter(self)
        ed.hide()
        ed.deleteLater()
        done = False
        if save and text != old[2].strip() and fi < len(self._side_subs):
            from PyQt6.QtWidgets import QMessageBox
            from viewer import video_subedit, video_edit, video_terms
            f, cues = self._side_subs[fi]
            new = list(cues)
            if k < len(new) and new[k] == old:
                if text:
                    new[k] = (old[0], old[1], text)
                else:
                    del new[k]
            dst = video_subedit.save_target(self.path, f)
            r, val = video_subedit.save(self.mw, new, dst)
            if r == "ok":
                from viewer.pathutil import norm_key
                if norm_key(str(dst)) == norm_key(str(f)):
                    self._side_subs[fi] = (f, new)
                    self._subs_layer.files = self._side_subs
                elif self.path:
                    video_edit._subs_refresh(self.mw, self.path, dst)
                self.mw.status.showMessage(tr("자막을 고쳤습니다: {name}").format(name=Path(str(dst)).name), 6000)
                done = True
                video_terms.offer_learn(self.mw, cues, new)       # §4.18: 고친 말을 내 단어장에 넣을지
            else:
                QMessageBox.warning(self.mw, tr("자막 저장"), tr("저장하지 못했습니다: {e}").format(e=val))
        self._sub_set("")
        if self.player is not None:
            self._on_pos(self.player.position())
        try:
            self.mv.view.setFocus()
        except RuntimeError:
            pass
        return done

    def _subs_menu(self) -> None:
        m = self.subs_menu(self.bar)
        from viewer.modal_util import run_menu
        run_menu(m, self.btn_subs.mapToGlobal(self.btn_subs.rect().topLeft()))     # 누를 때마다 새로 짓는 메뉴 — 닫으면 지운다(응답성 SOT §9.2, -150 C1·-160 한 길)

    def subs_open_file(self, path=None) -> bool:
        """다른 곳의 자막 파일을 이 동영상에 — 이번 보기에만 목록에 넣고 고른다(파일은 옮기지 않는다)."""
        from viewer import video_io
        if path is None:
            from PyQt6.QtWidgets import QFileDialog
            start = str(Path(self.path).parent) if self.path else ""
            path, _f = QFileDialog.getOpenFileName(self.mw, tr("자막 파일 열기"), start,
                                                   tr("자막 파일") + " (*.srt *.vtt *.smi *.sami *.ass *.ssa)")
            if not path:
                return False
        cues = video_io.read_subs(Path(path))
        if not cues:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.information(self.mw, tr("자막 파일 열기"), tr("자막을 읽지 못했습니다: {name}").format(name=Path(path).name))
            return False
        from viewer.pathutil import norm_key
        for i, (f, _c) in enumerate(self._side_subs):
            if norm_key(str(f)) == norm_key(str(path)):
                self._side_subs[i] = (f, cues)
                self.subs_choose(("file", i))
                return True
        self._side_subs.append((Path(path), cues))
        self._subs_layer.files = self._side_subs
        self.subs_choose(("file", len(self._side_subs) - 1))
        return True

    def subs_delete_many(self, idxs) -> list:
        """옆 자막 파일들(차례 `idxs`)을 휴지통으로(배경, 묻기는 부르는 쪽 — `subs_delete_ui`) — 동영상 안 트랙은 지우지 않는다.
        지운 파일만 체크에서 빠지고 나머지 체크·기억은 그대로(261211-151), 남은 체크가 없을 때만 남은 처음 파일(없으면 트랙). 지운 경로들."""
        ks = sorted({int(i) for i in idxs if 0 <= int(i) < len(self._side_subs)})
        if not ks:
            return []
        fs = [Path(str(self._side_subs[k][0])) for k in ks]
        from PyQt6.QtWidgets import QMessageBox
        from viewer import video_edit
        gone = []

        def work(progress):
            from send2trash import send2trash
            for f in fs:
                send2trash(str(f))
                gone.append(f)
            return True
        st, val = video_edit._job(self.mw, work, tr("자막 삭제"), cancellable=False)
        done = {str(f) for f in gone}
        if done:
            drop = [k for k, f in zip(ks, fs) if str(f) in done]
            left = [i - sum(1 for k in drop if k < i) for i in self._sub_files if i not in drop]   # 지운 것만 체크에서 빼고 차례는 당긴다
            for k in reversed(drop):
                del self._side_subs[k]
            self._subs_layer.files = self._side_subs
            if left:
                self.subs_set(files=left)                             # 기억(video_sub_pick)도 남은 것으로
            else:
                self.subs_choose(("file", 0) if self._side_subs else (("track", 0) if self._tracks() else None))
            self.mw.status.showMessage(tr("자막 파일을 휴지통으로 보냈습니다: {names}").format(names=", ".join(f.name for f in gone)), 6000)
        if st != "ok":
            QMessageBox.warning(self.mw, tr("자막 삭제"), tr("지우지 못했습니다: {e}").format(e=val))
        return [str(f) for f in gone]

    def subs_delete(self, ask: bool = True, idx=None) -> bool:
        """옆 자막 파일 하나(`idx`, 없으면 고른 첫째) — 묻고(ask) `subs_delete_many`."""
        c = self._sub_choice
        k = (c[1] if (c and c[0] == "file") else None) if idx is None else idx
        if k is None or not 0 <= k < len(self._side_subs):
            return False
        if ask:
            from PyQt6.QtWidgets import QMessageBox
            if QMessageBox.question(self.mw, tr("자막 삭제"), tr("자막 파일을 휴지통으로 보낼까요?\n{name}").format(
                    name=Path(str(self._side_subs[k][0])).name)) != QMessageBox.StandardButton.Yes:
                return False
        return bool(self.subs_delete_many([k]))

    def _sub_set(self, text: str, text2: str = "") -> None:
        self._sub_shown = text
        self._subs_layer.set_text(text, text2)

    def _sub_layout(self) -> None:
        """장면 아래쪽 가운데 — 글자 크기 = 면 높이의 1/20(`video_subs.SubLayer`)."""
        self._subs_layer.layout()

    def sub_text(self) -> str:
        return self._subs_layer.text()

    # ── §4.13(P6) 탐색바 미리보기 ──
    def _scrub_start(self):
        """이 동영상의 띠를 배경에서 한 번 만든다(이미 만들었거나 만드는 중이면 그대로). 클라우드 전용은 만들지 않는다."""
        path = self.path
        if not path or self._scrub_for == path or getattr(self.doc, "cloud", False):
            return
        self._scrub_drop()
        self._scrub_for = path
        self._scrub_gen += 1
        gen = self._scrub_gen
        dur = (self.slider.maximum() or 0) / 1000.0 or float(getattr(getattr(self.doc, "info", None), "duration_s", 0) or 0)

        def keep(p, g=gen):
            if g == self._scrub_gen:
                self._scrub_proc = p

        def work(path=path, dur=dur, gen=gen):
            from viewer import video_io
            try:
                if dur <= 0:
                    dur = video_io.probe(path).duration_s or 0.0
                step, frames = video_io.scrub_frames(path, dur, on_proc=keep)
            except Exception:
                step, frames = 0.0, []
            try:
                self.scrubReady.emit(gen, float(step), frames)
            except RuntimeError:                 # 그 사이 재생기가 지워졌다
                pass

        threading.Thread(target=work, daemon=True, name="polyvid-scrub").start()

    def _on_scrub(self, gen, step, frames):
        if gen != self._scrub_gen or self._scrub_for is None:
            return                               # 늦게 온 앞 동영상의 띠 — 버린다
        self._scrub_proc = None
        self._scrub = (float(step), list(frames)) if frames and step > 0 else None

    def _scrub_drop(self):
        """띠를 버리고 만드는 중인 ffmpeg 를 죽인다(다른 동영상·놓기)."""
        self._scrub_gen += 1
        p, self._scrub_proc = self._scrub_proc, None
        if p is not None and p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass
        self._scrub = self._scrub_for = None
        self._scrub_pm = (-1, None)
        tip = self.__dict__.get("_tip")
        if tip is not None:
            tip.hide()

    def scrub_hover(self, x: int) -> None:
        """탐색바 위 x(탐색바 좌표)의 시각·장면을 상자에 — 띠가 아직이면 시각만."""
        from PyQt6.QtGui import QPixmap
        from PyQt6.QtWidgets import QStyle
        sl = self.slider
        if not self.path or sl.maximum() <= 0:
            return
        self._scrub_start()
        ms = QStyle.sliderValueFromPosition(sl.minimum(), sl.maximum(), max(0, min(int(x), sl.width())), sl.width())
        pm = None
        if self._scrub:
            step, frames = self._scrub
            i = max(0, min(len(frames) - 1, int(round(ms / 1000.0 / step))))
            if self._scrub_pm[0] == i:
                pm = self._scrub_pm[1]
            else:
                pm = QPixmap()
                if not pm.loadFromData(frames[i], "JPG"):
                    pm = None
                self._scrub_pm = (i, pm)
        if pm is not None:
            self._tip_img.setPixmap(pm)
            self._tip_img.show()
        else:
            self._tip_img.clear()
            self._tip_img.hide()
        self._tip_time.setText(fmt_ms(ms))
        tip = self._tip
        tip.adjustSize()
        view = self.mv.view
        gx = sl.mapTo(view, sl.rect().topLeft()).x() + int(x)
        tx = max(4, min(gx - tip.width() // 2, view.width() - tip.width() - 4))
        tip.move(tx, max(0, self.bar.y() - tip.height() - 4))
        tip.show()
        tip.raise_()

    # ── 키·마우스 ──
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.Hide and self.path:
            self.resume.keep()                     # 261211-179(§4.25): 창을 닫는다 — 앱이 끝나기 전 배경 쓰기 줄에
        il = self.__dict__.get("_inline")
        if il and obj is il[0]:                    # §4.17 바로 고침 글 칸
            if t == QEvent.Type.KeyPress:
                # 글 칸 자신의 키 처리 안에서 지우거나 배경 일(안쪽 이벤트 루프)을 돌리면 지운 칸에 이벤트가 닿아 꺼진다 — 다음 차례로
                if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (ev.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                    QTimer.singleShot(0, lambda e=il[0]: self._inline and self._inline[0] is e and self.sub_edit_end(True))
                    return True
                if ev.key() == Qt.Key.Key_Escape:
                    QTimer.singleShot(0, lambda e=il[0]: self._inline and self._inline[0] is e and self.sub_edit_end(False))
                    return True
            elif t == QEvent.Type.FocusOut:
                QTimer.singleShot(0, lambda e=il[0]: self._inline and self._inline[0] is e and self.sub_edit_end(True))
            return False
        if obj is self.__dict__.get("_vp") and t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick,
                                                    QEvent.Type.MouseButtonRelease) \
                and ev.button() == Qt.MouseButton.LeftButton and self.path and not self.live_for:
            if t == QEvent.Type.MouseButtonRelease:
                if self.__dict__.get("_sub_pressed"):
                    self._sub_pressed = False
                    return True
            elif self._sub_hit(ev.position()):        # §4.17: 자막 글을 누르면 멈추고 바로 고침(두 번 누름 = 쪽 맞춤도 막음)
                self._sub_pressed = True
                if t == QEvent.Type.MouseButtonPress:
                    self.sub_edit_start()
                return True
        if obj is self.__dict__.get("_vp") and self.path and not self.live_for:
            if t == QEvent.Type.MouseMove:
                self.click_zones().wake(ev.position())        # 261211-172(§4.23): 영상 위 둥근 단추
            r = self._click_event(ev, t, pass_mid_dbl=True)   # 261211-169(§4.4): 누름 세 칸 — 누름은 보기에도 넘겨 끌기 이동은 그대로
            if r is not None:
                return r
        if obj is self.__dict__.get("slider"):     # §4.13(P6) 탐색바 미리보기
            if t == QEvent.Type.MouseMove:
                self.scrub_hover(int(ev.position().x()))
            elif t in (QEvent.Type.Leave, QEvent.Type.Hide):
                self._tip.hide()
            return False
        if t in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and ev.key() == Qt.Key.Key_Shift \
                and not ev.isAutoRepeat() and self.btn_live.isVisible():
            if t == QEvent.Type.KeyPress and not self.live_for:
                self.play_live()                     # §4.8: Shift 를 누르는 동안 움직임
            elif t == QEvent.Type.KeyRelease and self.live_for:
                self.stop_live()
            return False
        if self.path and not self.live_for:
            t = ev.type()
            if t == QEvent.Type.MouseMove:
                if not self.bar.isVisible():
                    self._show_bar(True)
                elif self.playing():
                    self._hide_timer.start(BAR_HIDE_MS)
            elif t in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and ev.key() in KEYS \
                    and not (ev.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)):
                if t == QEvent.Type.ShortcutOverride:
                    ev.accept()                # 창 단축키보다 먼저 — 동영상을 볼 때만(§4.4 키 표)
                    return True
                self.key(ev.key(), bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                return True
        return super().eventFilter(obj, ev)

    def _click_rect(self):
        """261211-169: 누름 세 칸의 영상 자리(뷰포트 좌표) — 재생 면 자리와 뷰포트가 겹친 곳."""
        vp = self.__dict__.get("_vp")
        if vp is None or not self.path:
            return None
        r = self.surface.geometry().intersected(vp.rect())
        return r if r.width() > 0 and r.height() > 0 else None

    def click_zones(self):
        cz = self.__dict__.get("_cz")
        if cz is None:
            from viewer.video_click import ClickZones
            cz = self._cz = ClickZones(self, self._vp, self._click_rect, self.toggle, self.seek_by, self.playing,
                                       idle=lambda: self.player is None,
                                       blocked=lambda: bool(self.live_for or self.__dict__.get("_inline") or getattr(self.doc, "cloud", False)))
        return cz

    def _click_event(self, ev, t, pass_mid_dbl: bool):
        return click_event(self.click_zones(), ev, t, pass_mid_dbl)

    def key(self, k, shift=False) -> None:
        K = Qt.Key
        if k in (K.Key_Space, K.Key_K):
            self.toggle()
        elif k == K.Key_J:
            self.seek_by(-1000 * (SEEK_BIG_S if shift else SEEK_S))
        elif k == K.Key_L:
            self.seek_by(1000 * (SEEK_BIG_S if shift else SEEK_S))
        elif k == K.Key_Comma:
            self.step_frame(-1)
        elif k == K.Key_Period:
            self.step_frame(+1)
        elif k == K.Key_M:
            self.toggle_mute()
        elif k == K.Key_BracketLeft:
            self.rate_step(-1)
        elif k == K.Key_BracketRight:
            self.rate_step(+1)
        elif k in (K.Key_I, K.Key_O):                 # P5(§4.11): 잘라낼 구간 — 지금 자리
            self.set_mark(k == K.Key_I)
        self._show_bar(True)


# ── §4.13(P6) 사진 슬라이드쇼(발표 창)의 동영상 재생 ─────────────────────────────────────
PRESENT_KEYS = {Qt.Key.Key_Space, Qt.Key.Key_K, Qt.Key.Key_J, Qt.Key.Key_L, Qt.Key.Key_M}


class PresentPlayback(QObject):
    """발표 창 그림 칸(`_label`) 자식 재생 면 — 차례가 동영상이면 처음부터 소리와 함께 재생, 넘기면 놓는다(하나만).
    `Space`·`K` 멈춤·재생(동영상일 때만), `J`·`L` 5초, `M` 소리. 자동 넘김이 켜져 있으면 끝난 뒤 간격을 처음부터 재고 한 걸음
    (재생 중에는 발표 창 `_auto_free` 가 `media_busy` 를 보고 거른다 — 발표 SOT §6.4)."""

    def __init__(self, mw, pres):
        super().__init__(pres)
        self.mw, self.pres = mw, pres
        self.path = self.doc = None
        self.player = self.audio = None
        lab = pres._label
        self.surface = QGraphicsView(lab)
        self.surface.setObjectName("polyvidPresentSurface")
        self.surface.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)   # 261211-104 — 위 면과 같은 까닭
        self.surface.setStyleSheet("background:#000;border:none;")
        self.surface.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.surface.setInteractive(False)
        self.surface.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.surface.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.surface.viewport().setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.surface.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.surface.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scene = QGraphicsScene(self.surface)
        from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
        self.item = QGraphicsVideoItem()
        self._scene.addItem(self.item)
        self.surface.setScene(self._scene)
        self.item.videoSink().videoFrameChanged.connect(self._on_frame)
        from viewer.video_subs import SubLayer
        self._subs = SubLayer(self._scene)          # 261211-110(§4.14): 옆 자막도 슬라이드쇼에서 — 본문과 같은 층
        self._sub_choice = None                     # ('track', i) · ('file', i) · None(끔) — 본문 VideoPlayback 과 같은 꼴
        self._sub_files = []                        # 261211-144: 고른 옆 자막 차례들
        self._rate = 1.0                            # 261211-168: 슬라이드쇼 조절 바 속도 — 이 슬라이드쇼 동안 다음 동영상에도(기억하지 않음)
        self.surface.hide()
        self._holds = set()                         # 261211-173(§4.24): 잠시 멈춘 까닭들 — 모두 풀리면 재생 중이던 것만 이어서
        self._held_play = False
        pres.media_busy = lambda: self.playing() or self._held_play
        from viewer.video_resume import Keeper      # 261211-179(§4.25): 본문과 같은 기억 — 조절 바의 반복·구간이면 쉰다
        self.resume = Keeper(mw, lambda: pres, self._resume_skip, self._restart)
        # 261211-116(발표 SOT §6.4): 화면 채움·보기 크롭이 바뀌면, 영상 크기를 알게 되면 다시 놓는다
        if hasattr(pres, "videoFitChanged"):
            pres.videoFitChanged.connect(lambda: self.path and self._place())
        self.item.nativeSizeChanged.connect(lambda _s: self.path and self._place())
        pres.fileChanged.connect(lambda _p: self.sync())
        pres.closed.connect(lambda _pg: self.release())
        pres.installEventFilter(self)
        lab.installEventFilter(self)
        from viewer.video_cover import CoverWatch
        self.cover = CoverWatch(self)

    def playing(self) -> bool:
        from PyQt6.QtMultimedia import QMediaPlayer
        return self.player is not None and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def _resume_skip(self) -> bool:
        b = self.pres.__dict__.get("_video_bar")
        try:
            return b is not None and bool(b._loop or b.range())
        except (RuntimeError, AttributeError):
            return False

    def _restart(self) -> None:
        if self.path and self.player is not None:
            self.player.setPosition(0)
            self.play()

    def hold(self, why: str) -> None:
        """261211-173(§4.24): `why` 때문에 잠시 멈춘다 — 여러 번 불러도 같다."""
        self._holds.add(str(why))
        if self.playing():
            self._held_play = True
            self.player.pause()

    def unhold(self, why: str) -> None:
        """`why` 가 풀렸다 — 남은 까닭이 없으면 붙잡을 때 재생 중이던 것만 이어서."""
        if str(why) not in self._holds:
            return
        self._holds.discard(str(why))
        if not self._holds and self._held_play:
            self._held_play = False
            self.play()

    def sync(self) -> None:
        """발표 창의 지금 파일에 맞춘다 — 동영상이면 재생(클라우드 전용은 저절로 재생하지 않음), 아니면 놓는다."""
        from viewer import video_io
        path = str(getattr(self.pres, "_path", "") or "")
        if path == self.path:
            return
        self.release()
        self._prefetch(path)
        if not path or not video_io.is_video(path):
            return
        self.path, self.doc = path, getattr(self.pres, "_doc", None)
        from viewer import video_subs
        on = video_subs.enabled(self.mw)
        video_subs.sync_size(self.mw)                       # 261211-132(§4.19 의 5)
        self._subs.load(path, on, getattr(self.doc, "cloud", False))
        self._sub_files = video_subs.initial_pick(self.mw, self._subs.files, path) if on else []   # 261211-144
        self._sub_choice = ("file", self._sub_files[0]) if self._sub_files else None
        self._place()
        if getattr(self.doc, "cloud", False):
            return
        st = self.mw.__dict__.pop("_polyvid_start", None)  # 261211-126(동영상 보기 SOT §4.4): 본문 전체 화면 단추 — 그 재생 자리부터
        self._start_ms = int(st[1]) if st and st[0] == path and st[1] > 0 else 0   # 불러오기 전 setPosition 은 버려져 _on_status 에서
        if st and st[0] == path and len(st) > 2:
            self._rate = float(st[2])                       # 261211-168: 본문에서 고른 속도 그대로 이어서
        bar = self.pres.__dict__.get("_video_bar")         # 구간은 앞 파일 것(바가 곧 지운다) — 반복만 본다
        self.resume.begin(path, int((getattr(getattr(self.doc, "info", None), "duration_s", 0) or 0) * 1000), bool(bar is not None and bar._loop))
        if self._start_ms or self.pres.__dict__.get("_video_hold") or self.pres.__dict__.get("_auto_stepping"):
            self.resume.cancel()                            # 261211-179(§4.25): 본문에서 이어 온 자리가 먼저 · 자동 넘김은 처음부터(사용자 결정)
        self.cover.sync()
        if self._holds:
            self._ensure_player().pause()          # 261211-173(§4.24): 가려진 동안 넘어왔다 — 첫 화면에서 멈춘 채, 풀리면 재생
            self._held_play = True
        elif self.pres.__dict__.get("_video_hold"):
            self._ensure_player().pause()          # 261211-116(발표 SOT §6.4 '끝나면 다음'): 첫 화면에서 멈춘 채 — 이름 상자 뒤 재생
        else:
            self.play()

    def _prefetch(self, path) -> None:
        """261211-112(§6.1): 앞뒤 둘씩의 동영상 정보를 배경에서 미리 — 넘길 때 발표 창이 동영상 문서를 만들며 ffmpeg 를 기다리지 않게."""
        fn = getattr(self.pres, "_sibling_list", None)
        if not path or not callable(fn):
            return
        try:
            lst = [str(Path(p)) for p in (fn() or [])]
            i = lst.index(str(Path(path)))
        except (ValueError, TypeError, OSError):
            return
        from viewer import video_doc
        video_doc.prefetch(lst[max(0, i - 2):i + 3])

    def _ensure_player(self):
        if self.player is not None:
            return self.player
        from PyQt6.QtMultimedia import QMediaPlayer
        p = self.player = QMediaPlayer(self)
        a = self.audio = audio_output(self)
        try:
            pic = self.mw._photo_prefs()
        except Exception:
            pic = {}
        a.setVolume(max(0.0, min(1.0, float(pic.get("video_volume", 0.8)))))
        a.setMuted(bool(pic.get("video_muted", False)))
        p.setAudioOutput(a)
        p.setVideoOutput(self.item)
        p.mediaStatusChanged.connect(self._on_status)
        p.tracksChanged.connect(self._subs_tracks)   # §4.14: 켜져 있으면 들어 있는 첫 트랙, 없으면 옆 파일(261211-110 — 종전 옆 파일은 본문에서만)
        p.positionChanged.connect(self._subs.update)
        video_warm.touch()                       # 261211-182(§6.1)
        p.positionChanged.connect(lambda ms, pl=p: (video_warm.touch(), self.resume.on_pos(ms, pl.duration())))   # 261211-179(§4.25)
        p.playbackStateChanged.connect(lambda _s: self.click_zones().sync())   # 261211-172(§4.23)
        p.playbackStateChanged.connect(lambda _s: None if self.playing() else self.resume.keep())
        p.setPlaybackRate(self._rate)
        p.setSource(QUrl.fromLocalFile(self.path))
        return p

    def set_rate(self, r: float) -> None:
        """261211-168(§4.13): 조절 바의 재생 속도(`SPEEDS`) — 본문 조작 줄과 같은 값들."""
        self._rate = float(r)
        if self.player is not None:
            self.player.setPlaybackRate(self._rate)

    # ── §4.14 자막(261211-110) — 본문과 같은 고름·켬 기억(`picture.video_subs`). 발표 조절 바(발표 SOT, 261211-108)의 CC 가 부른다 ──
    def _tracks(self) -> list:
        return list(self.player.subtitleTracks()) if self.player is not None else []

    def _subs_tracks(self) -> None:
        from viewer import video_subs
        if self._tracks() and video_subs.enabled(self.mw) and (self._sub_choice is None or self._sub_choice[0] == "file"):
            self._sub_choice = ("track", 0)
            self._sub_files = []
        self._subs_apply()

    def _subs_apply(self) -> None:
        c = self._sub_choice
        if self.player is not None:
            self.player.setActiveSubtitleTrack(c[1] if c and c[0] == "track" else -1)
        if self._sub_files:                            # 261211-144: 고른 옆 자막 모두 — 본문과 같은 값
            self._subs.index = self._sub_files[0]
            self._subs.picks = list(self._sub_files)
        else:
            self._subs.picks = None
            self._subs.choose(None)
            self._subs.index2 = None
        if self._sub_files and self.player is not None:
            self._subs.update(self.player.position())

    def subs_refresh_view(self) -> None:
        self._subs_apply()

    def has_subs(self) -> bool:
        return bool(self._subs.files or self._tracks())

    def subs_choice(self):
        return self._sub_choice

    def subs_options(self) -> list:
        """(글, 고름) — 끔 · 들어 있는 트랙마다 · 옆 파일마다."""
        from PyQt6.QtMultimedia import QMediaMetaData
        out = [(tr("끔"), None)]
        for i, md in enumerate(self._tracks()):
            lang = md.stringValue(QMediaMetaData.Key.Language) or md.stringValue(QMediaMetaData.Key.Title)
            out.append((tr("자막 {n}").format(n=i + 1) + (" — " + lang if lang else ""), ("track", i)))
        for i, name in enumerate(self._subs.names()):
            out.append((name, ("file", i)))
        return out

    def subs_choose(self, choice) -> None:
        """자막 하나 고름(None = 끔) — `subs_set` 의 짧은 길."""
        _subs_choose(self, choice)

    def subs_files(self) -> list:
        return list(self._sub_files)

    def subs_set(self, files=(), track=None) -> None:
        """보이는 자막(261211-144) — 본문 `VideoPlayback.subs_set` 과 같은 값·기억."""
        from viewer import video_subs
        files = sorted({int(i) for i in files if 0 <= int(i) < len(self._subs.files)})
        self._sub_files = [] if track is not None else files
        self._sub_choice = ("track", track) if track is not None else (("file", files[0]) if files else None)
        try:
            self.mw._photo_prefs()["video_subs"] = self._sub_choice is not None
        except Exception:
            pass
        video_subs.set_picked(self.mw, self._subs.files, self.path, files)
        self._subs_apply()

    def subs_toggle(self) -> None:
        """CC 왼쪽 클릭(261211-130) — 켜져 있으면 끄고(고른 것을 기억), 꺼져 있으면 마지막에 고른 것으로 켠다(없거나 사라졌으면 첫 자막)."""
        _subs_toggle(self)

    def sub_text(self) -> str:
        return self._subs.text()

    def play(self) -> None:
        if not self.path:
            return
        from viewer import video_io
        if video_io.is_cloud(self.path):              # §4.7(261211-105): 발표 창에서는 받지 않는다 — 안내만
            self._cloud_hint()
            return
        if self._holds:                               # 261211-173(§4.24): 붙잡힌 동안의 재생은 풀릴 때
            self._ensure_player().pause()
            self._held_play = True
            return
        self._ensure_player().play()

    def toggle(self) -> None:
        if self.playing():
            self.player.pause()
        elif self._held_play:
            self._held_play = False                   # 붙잡힌 동안 사용자가 멈춤을 고름 — 풀려도 잇지 않는다
        else:
            self.play()

    def seek_by(self, ms: int) -> None:
        """261211-169: 누름 세 칸의 앞·뒤 — J·L 과 같은 길(클라우드 전용은 안내만)."""
        from viewer import video_io
        if not self.path:
            return
        if video_io.is_cloud(self.path):
            self._cloud_hint()
            return
        p = self._ensure_player()
        self.resume.cancel()
        dur = int(p.duration() or 0)
        p.setPosition(max(0, min(dur if dur > 0 else 1 << 30, int(p.position()) + int(ms))))

    def click_zones(self):
        cz = self.__dict__.get("_cz")
        if cz is None:
            from viewer.video_click import ClickZones
            lab = self.pres._label
            cz = self._cz = ClickZones(self, lab, lambda: lab.rect() if self.path else None,
                                       self.toggle, self.seek_by, self.playing,
                                       blocked=lambda: bool(getattr(self.doc, "cloud", False)))
        return cz

    def _click_event(self, ev, t):
        lab = self.pres._label
        return click_event(self.click_zones(), ev, t, False,
                           lambda p: lab.mapFrom(self.pres, p.toPoint()).toPointF())

    def _cloud_hint(self) -> None:
        from PyQt6.QtWidgets import QLabel
        lab = self.pres._label
        h = self.__dict__.get("_hint")
        if h is None:
            h = self._hint = QLabel(lab)
            h.setObjectName("polyvidPresentCloud")
            h.setWordWrap(True)
            h.setAlignment(Qt.AlignmentFlag.AlignCenter)
            h.setStyleSheet("background:rgba(0,0,0,170);color:#fff;border-radius:8px;padding:12px 18px;font-size:16px;")
            h.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self._hint_timer = QTimer(self)
            self._hint_timer.setSingleShot(True)
            self._hint_timer.setInterval(3500)
            self._hint_timer.timeout.connect(h.hide)
        h.setText(tr("클라우드에만 있는 동영상입니다 — 본문에서 재생 단추로 내려받은 뒤 보세요."))   # 261211-163: 금지 글리프 ▶ 대신 말로(디자인 SOT §4.8)
        h.setFixedWidth(max(240, min(560, lab.width() - 40)))
        h.adjustSize()
        h.move((lab.width() - h.width()) // 2, (lab.height() - h.height()) // 2)
        h.show()
        h.raise_()
        self._hint_timer.start()

    def release(self) -> None:
        self.resume.end()                                    # 261211-179(§4.25): 마지막 자리를 적는다
        if self.player is not None:
            p, a = self.player, self.audio
            self.player = self.audio = None
            drop_player(p, a)                                # §6.1(261211-117): stop() 을 부르지 않는다 — 교착
        try:
            self.surface.hide()
            self._subs.clear()
        except RuntimeError:
            pass
        self._sub_choice = None
        self._sub_files = []
        self.path = self.doc = None
        self._held_play = False
        if self.__dict__.get("_cz") is not None:
            self._cz.cancel()
            self._cz.hide()
        self.cover.sync()

    def _on_frame(self, f):
        if f.isValid() and self.player is not None and not self.surface.isVisible():
            self._place()
            self.surface.show()

    def _on_status(self, st) -> None:
        from PyQt6.QtMultimedia import QMediaPlayer
        if st == QMediaPlayer.MediaStatus.LoadedMedia and getattr(self, "_start_ms", 0) and self.player is not None:
            self.player.setPosition(self._start_ms)           # 261211-126: 본문 전체 화면 단추의 재생 자리 — 한 번만
            self._start_ms = 0
        if st == QMediaPlayer.MediaStatus.LoadedMedia:
            self.resume.loaded(self.player)                   # 261211-179(§4.25)
        if st != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        self.resume.finished()
        if getattr(self.pres, "_video_next", False):     # 261211-116(발표 SOT §6.4): 끝나면 차례대로 다음 파일(자동 넘김 간격과 따로)
            from viewer.widgets import pres_video_next
            QTimer.singleShot(0, lambda: pres_video_next.step(self.pres))
        elif int(getattr(self.pres, "_auto_s", 0) or 0) > 0:
            QTimer.singleShot(0, self._advance)

    def _advance(self) -> None:
        """끝났다 — 자동 넘김이면 간격을 처음부터 재고 곧바로 한 걸음(발표 창의 자동 넘김 걸음 그대로: 끝이면 멈춤)."""
        pres = self.pres
        try:
            pres._auto_restart()
            pres.__dict__["_auto_stepping"] = True            # 261211-179(§4.25): 자동 넘김으로 온 동영상은 처음부터
            try:
                pres._auto_tick()
            finally:
                pres.__dict__["_auto_stepping"] = False
        except RuntimeError:
            pass

    def _place(self) -> None:
        """재생 면을 칸에 놓는다 — 261211-116(발표 SOT §6.4): 발표 창의 화면 채움(비율 무시)·보기 크롭(그 파일 상·하·좌·우 %)을 건다.
        크롭으로 남는 부분을 칸에 맞추고(채움이면 늘려) 나머지는 장면 밖으로 잘린다. 자막 층은 보이는 영상 자리 아래에."""
        lab = self.pres._label
        r = lab.rect()
        self.surface.setGeometry(r)
        w, h = float(r.width()), float(r.height())
        rot = int(getattr(self.doc, "rotation", 0) or 0) % 360
        ns = self.item.nativeSize()
        if ns.width() > 0 and ns.height() > 0:
            dw, dh = (ns.height(), ns.width()) if rot in (90, 270) else (ns.width(), ns.height())
        else:
            dw, dh = (getattr(self.doc, "size", None) or (w, h))
        dw, dh = max(1.0, float(dw)), max(1.0, float(dh))
        try:
            ct, cb, cl, cr = (float(x) for x in self.pres._get_crop(0))
        except Exception:
            ct = cb = cl = cr = 0.0
        cw = dw * max(0.05, 1.0 - (cl + cr) / 100.0)
        ch = dh * max(0.05, 1.0 - (ct + cb) / 100.0)
        if getattr(self.pres, "_fill_screen", False):
            sx, sy = w / cw, h / ch
        else:
            sx = sy = min(w / cw, h / ch)
        vx, vy = (w - cw * sx) / 2.0, (h - ch * sy) / 2.0           # 보이는 영상 자리
        fw, fh = dw * sx, dh * sy                                    # 자르기 전 영상 전체
        cx, cy = vx - dw * cl / 100.0 * sx + fw / 2.0, vy - dh * ct / 100.0 * sy + fh / 2.0
        iw, ih = (fh, fw) if rot in (90, 270) else (fw, fh)
        self.item.setAspectRatioMode(Qt.AspectRatioMode.IgnoreAspectRatio)
        self.item.setSize(QSizeF(iw, ih))
        self.item.setTransformOriginPoint(iw / 2.0, ih / 2.0)
        self.item.setRotation(rot)
        self.item.setPos(cx - iw / 2.0, cy - ih / 2.0)
        self._scene.setSceneRect(QRectF(0, 0, w, h))
        self._subs.layout(QRectF(vx, vy, cw * sx, ch * sy))
        self.click_zones().sync()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if obj is self.pres._label:
            if t == QEvent.Type.Resize and self.path:
                self._place()
            return False
        if obj is self.pres and self.path:
            # 261211-169(§4.4): 누름 세 칸 — 그림 칸은 마우스를 통과시켜(260609-10) 누름이 발표 창에 온다. 발표 창의 누름 넘김·그리기로
            # 보내지 않는다(파일이 넘어가지 않게). 자리는 그림 칸 좌표로 바꿔 센다.
            if t == QEvent.Type.MouseMove:
                self.click_zones().wake(self.pres._label.mapFrom(self.pres, ev.position().toPoint()))   # 261211-172(§4.23)
            r = self._click_event(ev, t)
            if r is not None:
                return r
        if self.path and t in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and ev.key() in PRESENT_KEYS \
                and not (ev.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)):
            if t == QEvent.Type.ShortcutOverride:
                ev.accept()
                return True
            k = ev.key()
            if k in (Qt.Key.Key_Space, Qt.Key.Key_K):
                self.toggle()
            elif k in (Qt.Key.Key_J, Qt.Key.Key_L):
                from viewer import video_io
                if video_io.is_cloud(self.path):         # §4.7(261211-105)
                    self._cloud_hint()
                    return True
                p = self._ensure_player()
                p.setPosition(max(0, int(p.position()) + (SEEK_S * 1000 if k == Qt.Key.Key_L else -SEEK_S * 1000)))
            elif k == Qt.Key.Key_M and self.audio is not None:
                self.audio.setMuted(not self.audio.isMuted())
            return True
        return False


def click_event(cz, ev, t, pass_mid_dbl: bool, to_host=None):
    """261211-169: 마우스 이벤트 → 누름 세 칸(`video_click.ClickZones`). 받았으면 True/False(먹음 여부), 상관없으면 None.
    본문(`pass_mid_dbl`)은 누름을 보기에도 넘기고(끌기 이동) 가운데 두 번 누름은 쪽 맞춤으로 넘긴다. 슬라이드쇼는 모두 먹는다."""
    E = QEvent.Type
    if t not in (E.MouseMove, E.MouseButtonPress, E.MouseButtonDblClick, E.MouseButtonRelease):
        return None
    pos = to_host(ev.position()) if to_host is not None else ev.position()
    if t == E.MouseMove:
        cz.move(pos)
        return None
    if t not in (E.MouseButtonPress, E.MouseButtonDblClick, E.MouseButtonRelease) \
            or ev.button() != Qt.MouseButton.LeftButton:
        return None
    if t == E.MouseButtonRelease:
        return (cz.release(pos) and not pass_mid_dbl) or None
    if ev.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.AltModifier):
        return None
    if not cz.press(pos):
        return None
    if not pass_mid_dbl:
        return True
    if t == E.MouseButtonDblClick:
        return cz._press[1] != 0           # 좌우 두 번 누름은 쪽 맞춤으로 가지 않게
    return None


def cc_tip(full: bool) -> str:
    """CC 단추 툴팁 한 곳(261211-145 C11 — 본문·슬라이드쇼가 따로 적어 어긋났다). 본문은 만들기·편집·지우기까지(`full`)."""
    if full:
        return tr("자막 켬·끔 — 오른쪽 클릭: 옵션(자막 여럿 체크·크기·만들기·관리·삭제)")
    return tr("자막 켬·끔 — 오른쪽 클릭: 옵션(자막 여럿 체크·크기)")


def subs_view_menu(m, pb) -> None:
    """CC 오른쪽 클릭 메뉴 끝(§4.19 의 5, 261211-132) — '자막 크기'. 종전 원본·번역·함께(하나 고름)는 261211-144 에 없앴다
    (사용자 지시 '원본자막~함께보기 항목을 삭제해. 체크박스를 다중선택' — 옆 자막 줄을 여럿 체크, `subs_pick_actions`).
    본문(`VideoPlayback.subs_menu`)·슬라이드쇼 조절 바가 같은 것을 붙인다 — 값은 `picture.video_sub_size` 하나."""
    from PyQt6.QtGui import QActionGroup
    from viewer import video_subs
    mw = pb.mw
    m.addSeparator()
    sm = m.addMenu(tr("자막 크기"))
    sm.setObjectName("polyvidSubsSize")
    g2 = QActionGroup(sm)
    now = video_subs.size_pct(mw)
    for pct, text in zip(video_subs.SIZE_STEPS, (tr("작게"), tr("보통"), tr("크게"), tr("아주 크게"))):
        a = sm.addAction("%s (%d%%)" % (text, pct))
        a.setObjectName("polyvidSubsSize%d" % pct)
        a.setCheckable(True)
        a.setChecked(pct == now)
        g2.addAction(a)
        a.triggered.connect(lambda _=False, p=pct: video_subs.set_size(mw, p))


def _subs_view_all(mw) -> None:
    """보이는 자막 값이 바뀌었다 — 열린 본문·슬라이드쇼 재생기 모두 다시."""
    for mv in getattr(mw, "_mv", None) or [getattr(mw, "main_view", None)]:
        pb = mv.__dict__.get("_polyvid") if mv is not None else None
        if pb is not None and hasattr(pb, "subs_refresh_view"):
            pb.subs_refresh_view()
    pres = mw.__dict__.get("_present")
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    if pp is not None and hasattr(pp, "subs_refresh_view"):
        pp.subs_refresh_view()


def _pool_release(keep) -> None:
    """편집 창의 쉬는 재생기(`video_subedit._POOL`)를 — 편집 창을 한 번도 열지 않았으면 불러오지 않는다."""
    import sys
    m = sys.modules.get("viewer.video_subedit")
    if m is not None and m._POOL:
        m.release_pool(keep)


def _text_follow(pb) -> None:
    """본문 재생기의 자막이 바뀌었다 — 텍스트 창이 이 동영상 자막을 보이고 있으면 다시 채운다(§4.19 의 1)."""
    try:
        from viewer import video_text
        video_text.follow(pb)
    except Exception:
        pass


def _subs_toggle(pb) -> None:
    """§4.14(261211-130) 두 재생(본문 `VideoPlayback`·슬라이드쇼 `PresentPlayback`)의 CC 왼쪽 클릭 한 길 —
    끌 때 고른 묶음(옆 파일 여럿·트랙)을 기억하고, 켤 때 그 묶음으로(261211-144). 없거나 사라졌으면 기억한 꼬리들, 그도 없으면 첫 자막."""
    from viewer import video_subs
    cur = pb._sub_choice
    if cur is not None:
        pb.__dict__["_sub_last"] = (cur, pb.subs_files())
        pb.subs_set()
        return
    opts = [ch for _t, ch in pb.subs_options() if ch is not None]
    if not opts:
        return
    last = pb.__dict__.get("_sub_last")
    nfiles = len(_files_of(pb))
    if last is not None:
        ch, files = last
        files = [i for i in files if 0 <= i < nfiles]
        if files:
            pb.subs_set(files=files)
            return
        if ch in opts and ch[0] == "track":
            pb.subs_set(track=ch[1])
            return
    if nfiles:
        pb.subs_set(files=video_subs.initial_pick(pb.mw, _files_of(pb), pb.path))
    else:
        _subs_choose(pb, opts[0])


def _files_of(pb) -> list:
    return pb._side_subs if hasattr(pb, "_side_subs") else pb._subs.files


def _subs_choose(pb, choice) -> None:
    """옛 한 고름 길 — None(끔) · ('track', i) · ('file', i)(그것 하나만)."""
    if choice is None:
        pb.subs_set()
    elif choice[0] == "track":
        pb.subs_set(track=choice[1])
    else:
        pb.subs_set(files=[choice[1]])


def keep_open_menu(parent):
    """옆 자막 줄을 눌러도 닫히지 않는 메뉴(261211-144 — 여럿 체크). 그 밖의 항목은 보통 메뉴처럼 닫힌다."""
    from PyQt6.QtWidgets import QMenu

    class _KeepOpenMenu(QMenu):
        def mouseReleaseEvent(self, e):
            a = self.actionAt(e.position().toPoint())
            if a is not None and a.isEnabled() and a.property("polyvidKeepOpen"):
                a.trigger()
                return
            super().mouseReleaseEvent(e)
    return _KeepOpenMenu(parent)


def subs_pick_actions(m, pb, after=None) -> list:
    """CC 오른쪽 클릭 메뉴의 고름 줄(261211-144, 사용자 지시 '체크박스를 다중선택가능하도록하여 선택된 자막이 보이도록해.
    2개를 선택하면 2개 자막이 나오도록해') — 끔(모두 해제) · 들어 있는 트랙(하나만, 옆 파일과 함께 보이지 않음) · 옆 파일(여럿 체크 —
    고른 것 모두 차례대로 줄, 누를 때 메뉴가 닫히지 않음). 본문·슬라이드쇼 조절 바가 같은 것을 쓴다. `after()` — 바뀐 뒤(단추 상태 등)."""
    acts = []

    from viewer import video_subs

    def refresh():
        cur, order = pb._sub_choice, list(pb.subs_files())
        files = set(order)
        for a in acts:
            ch = a.data()
            a.setChecked(cur is None if ch is None else (ch[1] in files if ch[0] == "file" else ch == cur))
            if ch is not None and ch[0] == "file":           # 261211-152: 체크한 줄에 화면 줄 색 견본(파일 차례 = 색 차례)
                if ch[1] in files:
                    a.setIcon(video_subs.swatch_icon(video_subs.line_color(order.index(ch[1]))))
                else:                                        # 261211-156: 안 한 줄은 체크하면 받을 색(그 파일이 들어갈 자리)을 옅게
                    a.setIcon(video_subs.swatch_icon(video_subs.line_color(sorted(files | {ch[1]}).index(ch[1])), faint=True))

    def pick(ch):
        if ch is None:
            pb.subs_set()
        elif ch[0] == "track":
            pb.subs_set(track=ch[1])
        else:
            files = set(pb.subs_files())
            files ^= {ch[1]}
            pb.subs_set(files=sorted(files))
        refresh()
        if after is not None:
            after()
    for text, ch in pb.subs_options():
        a = m.addAction(text)
        a.setCheckable(True)
        a.setData(ch)
        if ch is None:
            a.setObjectName("polyvidSubsOff")
        elif ch[0] == "file":
            a.setObjectName("polyvidSubsFile%d" % ch[1])
            a.setProperty("polyvidKeepOpen", True)
        a.triggered.connect(lambda _=False, c=ch: pick(c))
        acts.append(a)
    refresh()
    return acts


def attach_present(mw, pres) -> "PresentPlayback":
    """사진 모드 발표 창에 동영상 재생을 붙이고 지금 차례에 맞춘다(앱 `_open_presentation`)."""
    pb = PresentPlayback(mw, pres)
    pres.__dict__["_polyvid_present"] = pb
    pb.sync()
    return pb
