# -*- coding: utf-8 -*-
"""사진 모드 슬라이드쇼(발표 창)의 동영상 아래 조절 바 — 261211-108 (발표 SOT §6.4, 동영상 보기 SOT §4.13 '슬라이드쇼 조절 바').

마우스를 창 아래 `VBAR_ZONE_*` 안으로 가져가면 나타나고, 나가면 `VBAR_HIDE_MS` 뒤 숨는다. 차례가 동영상일 때만.
재생기·재생 면은 `video_player.PresentPlayback` 의 것(하나) — 이 바는 그 재생기의 신호를 듣고 공개 동작(`play`·`toggle`)을 부른다.
구간(A·B)이 있으면 그 구간만 재생한다(반복이면 되풀이, 아니면 B 에서 멈추고 자동 넘김이면 한 걸음).
261211-120 `처음부터`(Home) · 261211-121 `구간 설정` — 구간 창(동영상 보기 SOT §4.11)의 `[`·`]` 표식·시작·끝 칸을 보기 전용으로(발표 SOT §6.4)."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QEvent, QSize, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from viewer.i18n import tr

VBAR_ZONE_FRAC = 0.12      # 창 높이의 이만큼 아래 띠에 마우스가 오면 나타난다
VBAR_ZONE_MIN = 80         # 그 띠의 최소 높이(px)
VBAR_HIDE_MS = 800         # 띠 밖으로 나간 뒤 숨기까지(바 위에 있으면 숨지 않는다)
VBAR_H = 44
VBAR_RANGE_H = 36          # 261211-121: '구간 설정' 을 펼치면 바 위에 더하는 구간 줄 높이
RANGE_MIN_MS = 100         # 시작은 끝 − 0.1초를 넘지 못한다(구간 창과 같은 값)
VBAR_MARGIN = 16
AB_BACK_MS = 250           # 시작보다 이만큼 앞이면 시작으로(파일 끝에서 처음으로 돈 것 포함 — 본문 §4.13 과 같은 값)
AB_STEP_MS = 1000          # 앞 위치에서 이만큼 안으로 늘어난 것만 '이어 재생' — 되감은 뒤 재생기가 옛 위치를 한 번 늦게 알리는 것(실측)으로 끝 판정하지 않게

# 본문 조작 줄(`video_player.VideoPlayback._build_bar`, objectName polyvidBar)과 같은 띠·단추·탐색바 꼴 — 디자인 SOT §4.8 '어두운 바탕 위'
# 261211-145 C12: 스타일 글은 `theme.media_bar_css`·`media_seek_css` 한 곳(본문 조작 줄과 같은 것)
from viewer.theme import media_bar_css, media_seek_css

BAR_CSS = media_bar_css("presVideoBar")
SEEK_CSS = media_seek_css()


class PresVideoBar(QWidget):
    def __init__(self, pres):
        super().__init__(pres)
        self.pres = pres
        self.setObjectName("presVideoBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation, True)   # 바 위 누름이 '다음' 으로 가지 않게
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setStyleSheet(BAR_CSS)
        self._player = None
        self._last_ms = None
        self.mark_a = self.mark_b = None
        self._loop = False                 # 이 슬라이드쇼 동안 이어진다(기억하지 않음)
        from viewer.widgets.icons import themed_icon
        self._ico = lambda n: themed_icon(n, True, 18, dpr=2.0)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(4)
        self.range_row = QWidget(self)                 # 261211-121: '구간 설정' 을 누르면 펼치는 구간 줄
        self.range_row.setObjectName("presVideoRangeRow")
        self.range_row.hide()
        outer.addWidget(self.range_row)
        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        outer.addLayout(lay)

        def btn(name, icon, tip, cb, text="", checkable=False):
            b = QPushButton(self._ico(icon) if icon else QIcon(), text, self)
            b.setObjectName(name)
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setCheckable(checkable)
            b.clicked.connect(cb)
            lay.addWidget(b)
            return b

        self.btn_play = btn("presVideoPlay", "play_line", tr("재생·멈춤 (Space·K)"), self._toggle)
        # 261211-120(발표 SOT §6.4): 그 동영상 처음(구간이 있으면 구간 시작)으로 — 본문 조작 줄과 같은 아이콘·글
        self.btn_restart = btn("presVideoRestart", "restart", tr("처음부터 (Home)"), self.restart)
        # 261211-121: 탐색바 = 구간 창의 표식 탐색바(아무 곳이나 눌러 그 자리 + `[`·`]` 끌기) — 새로 만들지 않고 함께 쓴다
        from viewer import video_edit
        MarkSlider, self._TimeSpin = video_edit.range_parts()
        self.slider = MarkSlider(self)
        self.slider.setObjectName("presVideoSeek")
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider.setStyleSheet(SEEK_CSS)
        from PyQt6.QtGui import QColor, QPalette
        pal = self.slider.palette()
        pal.setColor(QPalette.ColorRole.Highlight, QColor("#ffffff"))   # 표식은 손잡이와 같은 흰색(지난 쪽 강조색 위에서도 보이게)
        self.slider.setPalette(pal)
        self.slider.sliderMoved.connect(self._seek_to)
        self.slider.sliderReleased.connect(self._seek_release)
        self.slider.jumped.connect(self._seek_to)
        self.slider.markMoved.connect(self._move_mark)
        lay.addWidget(self.slider, 1)
        self.lbl_time = QLabel("0:00 / 0:00", self)
        self.lbl_time.setObjectName("presVideoTime")
        lay.addWidget(self.lbl_time)
        self.btn_mute = btn("presVideoMute", "volume", tr("소리 켬·끔 (M)"), self._toggle_mute)
        self.vol = QSlider(Qt.Orientation.Horizontal, self)
        self.vol.setObjectName("presVideoVolume")
        self.vol.setRange(0, 100)
        self.vol.setFixedWidth(80)
        self.vol.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.vol.setToolTip(tr("소리 크기"))
        self.vol.valueChanged.connect(self._vol_changed)
        lay.addWidget(self.vol)
        # 261211-168(동영상 보기 SOT §4.13): 재생 속도 — 본문 조작 줄과 같은 값(`SPEEDS`)·같은 글
        self.btn_speed = btn("presVideoSpeed", None, tr("재생 속도"), self._speed_menu, "1×")
        self.btn_loop = btn("presVideoLoop", None, tr("끝나면 처음부터 다시 — 구간이 있으면 그 구간만(자동 넘김을 하지 않음)"),
                            self._loop_toggled, tr("반복"), checkable=True)
        # 261211-121(발표 SOT §6.4): 종전 A·B·구간 지움 단추 셋 대신 — 누르면 구간 줄을 펼친다(보기 전용, 저장 없음)
        self.btn_range = btn("presVideoRange", None, tr("구간 설정 — 탐색바의 [ ] 를 끌거나 시작·끝 칸으로 정한 구간만 재생합니다(저장하지 않음)"),
                             self._range_toggled, tr("구간 설정"), checkable=True)
        # 261211-110 연결: 자막 — 본문 조작 줄 CC 와 같은 꼴·같은 기억(picture.video_subs), 자막이 있을 때만 보인다
        # 261211-130(동영상 보기 SOT §4.14): 본문 CC 와 같은 누름 — 왼쪽 클릭 켬·끔, 오른쪽 클릭 고르기 메뉴
        from viewer.video_player import cc_tip
        self.btn_subs = btn("presVideoSubs", None, cc_tip(False), self._subs_toggle, "CC", checkable=True)   # 261211-145 C11: 본문과 같은 꼴
        self.btn_subs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_subs.customContextMenuRequested.connect(lambda _p: self._subs_menu())
        self.btn_subs.hide()
        self._build_range_row()
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._maybe_hide)
        pres.fileChanged.connect(lambda _p: QTimer.singleShot(0, self._on_file))
        pres.installEventFilter(self)
        self.hide()

    # ── 붙이기 ──
    def _pb(self):
        return self.pres.__dict__.get("_polyvid_present")

    def video_now(self) -> bool:
        pb = self._pb()
        return pb is not None and bool(pb.path)

    def _bind(self) -> None:
        """`PresentPlayback` 의 지금 재생기에 신호를 잇는다(바뀌었을 때만)."""
        pb = self._pb()
        p = getattr(pb, "player", None) if pb is not None else None
        if p is self._player:
            return
        old, self._player = self._player, p
        if old is not None:
            for sig, fn in (("positionChanged", self._on_pos), ("durationChanged", self._on_dur),
                            ("playbackStateChanged", self._on_state), ("tracksChanged", self._subs_button)):
                try:
                    getattr(old, sig).disconnect(fn)
                except (TypeError, RuntimeError):
                    pass
        if p is None:
            return
        p.positionChanged.connect(self._on_pos)
        p.durationChanged.connect(self._on_dur)
        p.playbackStateChanged.connect(self._on_state)
        p.tracksChanged.connect(self._subs_button)     # 들어 있는 자막 트랙은 재생기가 연 뒤에 안다
        self._apply_loop()

    def _build_range_row(self) -> None:
        """261211-121: 구간 줄 — `[ 시작으로` · 시작 칸 · `구간 지움` · 끝 칸 · `끝으로 ]` (구간 창 §4.11 과 같은 글·칸)."""
        row = QHBoxLayout(self.range_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        def b(name, text, tip, cb):
            w = QPushButton(text, self.range_row)
            w.setObjectName(name)
            w.setToolTip(tip)
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            w.clicked.connect(cb)
            return w
        self.ed_a = self._TimeSpin(self.range_row, 0.0, 24 * 3600.0)
        self.ed_b = self._TimeSpin(self.range_row, 0.0, 24 * 3600.0)
        for ed, nm, st in ((self.ed_a, "presVideoRangeStart", True), (self.ed_b, "presVideoRangeEnd", False)):
            ed.setObjectName(nm)
            ed.setMinimumWidth(96)
            ed.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            ed.valueChanged.connect(lambda _v, st=st: self._on_spin(st))
            ed.editingFinished.connect(self.pres.setFocus)     # 칸을 다 고치면 키(Space·I·O…)는 다시 발표 창으로
        row.addWidget(b("presVideoSetStart", tr("[ 시작으로"), tr("지금 재생 자리를 시작으로 (I)"), lambda: self.set_mark(True)))
        row.addWidget(QLabel(tr("시작"), self.range_row))
        row.addWidget(self.ed_a)
        row.addStretch(1)
        row.addWidget(b("presVideoClear", tr("구간 지움"), tr("구간을 지우고 처음부터 끝까지"), self.clear_marks))
        row.addStretch(1)
        row.addWidget(QLabel(tr("끝"), self.range_row))
        row.addWidget(self.ed_b)
        row.addWidget(b("presVideoSetEnd", tr("끝으로 ]"), tr("지금 재생 자리를 끝으로 (O)"), lambda: self.set_mark(False)))

    def _dur_ms(self) -> int:
        return int(self.slider.maximum())

    def _marks_changed(self) -> None:
        """구간이 바뀌었다 — 탐색바 표식·시작·끝 칸·시각 글을 맞춘다."""
        self.slider.set_marks(self.mark_a, self.mark_b)
        dur = self._dur_ms()
        for ed, v in ((self.ed_a, self.mark_a if self.mark_a is not None else 0),
                      (self.ed_b, self.mark_b if self.mark_b is not None else dur)):
            ed.blockSignals(True)
            if dur > 0:
                ed.setMaximum(dur / 1000.0)
            ed.setValue(v / 1000.0)
            ed.blockSignals(False)
        self._set_time(self.slider.value(), dur)

    def _range_toggled(self) -> None:
        on = self.btn_range.isChecked()
        if on and self.mark_a is None and self.mark_b is None and self._dur_ms() > 0:
            self.mark_a, self.mark_b = 0, self._dur_ms()       # 처음 펼치면 처음~끝 표식부터 — 끌어서 좁힌다
        self.range_row.setVisible(on)
        self._marks_changed()
        if self.isVisible():
            self.place()

    def _show_frame(self, ms: int) -> None:
        """표식·칸을 바꾸는 동안 — 멈추고 그 자리 화면(구간 창 §4.11 의 4 와 같이)."""
        p = self._ensure()
        if p is None:
            return
        if self._playing():
            p.pause()
        self._last_ms = None
        p.setPosition(int(ms))

    def _clamp(self, start: bool, ms: int) -> int:
        dur = self._dur_ms()
        if start:
            top = (self.mark_b if self.mark_b is not None else dur) - RANGE_MIN_MS
            return max(0, min(int(ms), top))
        low = (self.mark_a or 0) + RANGE_MIN_MS
        return max(low, min(int(ms), dur)) if dur > 0 else max(low, int(ms))

    def _move_mark(self, start: bool, ms: int) -> None:
        """탐색바 `[`·`]` 끌기."""
        v = self._clamp(start, ms)
        if start:
            self.mark_a = v
        else:
            self.mark_b = v
        self._marks_changed()
        self._show_frame(v)

    def _on_spin(self, start: bool) -> None:
        ms = int(round((self.ed_a if start else self.ed_b).value() * 1000))
        self._move_mark(start, ms)

    def restart(self) -> None:
        """261211-120: 그 동영상 처음(구간이 있으면 구간 시작)으로 가서 재생."""
        pb = self._pb()
        if pb is None or not pb.path:
            return
        p = self._ensure()
        if p is None:
            return
        rng = self.range()
        self._last_ms = None
        if not rng:
            pb.resume.restarted()                      # 261211-179(동영상 보기 SOT §4.25): '처음부터' — 이어 보기 기억도 지운다
        p.setPosition(rng[0] if rng else 0)
        if not self._playing():
            pb.play()
        self._bind()
        self._update_play_icon()

    def _on_file(self) -> None:
        """발표 창이 다른 파일로 — 구간을 지우고 새 재생기에 잇는다. 동영상이 아니면 숨는다."""
        self.mark_a = self.mark_b = None
        self.btn_range.setChecked(False)               # 261211-121: 구간 줄도 접는다
        self.range_row.hide()
        self.slider.set_marks(None, None)
        if not self.video_now():
            self._bind()
            self._hide_timer.stop()
            self.hide()
            return
        self._bind()
        self._sync_ui()
        self._speed_text()

    # ── 나타남·숨음 ──
    def on_mouse(self, pos) -> None:
        """발표 창 `mouseMoveEvent` 가 부른다 — 아래 띠면 나타나고, 밖이면 잠시 뒤 숨는다."""
        if not self.video_now():
            if self.isVisible():
                self.hide()
            return
        h = self.pres.height()
        zone = max(VBAR_ZONE_MIN, int(h * VBAR_ZONE_FRAC))
        if pos.y() >= h - zone:
            self.show_bar()
        elif self.isVisible() and not self._hide_timer.isActive():
            self._hide_timer.start(VBAR_HIDE_MS)

    def show_bar(self) -> None:
        self._hide_timer.stop()
        self._bind()
        self._sync_ui()
        self.place()
        self.show()
        self.raise_()

    def _maybe_hide(self) -> None:
        fw = QApplication.focusWidget()
        if not self.underMouse() and not (fw is not None and self.range_row.isAncestorOf(fw)):   # 칸을 고치는 동안은 그대로
            self.hide()

    def place(self) -> None:
        w, h = self.pres.width(), self.pres.height()
        bh = VBAR_H + (VBAR_RANGE_H if self.range_row.isVisibleTo(self) else 0)
        self.setGeometry(VBAR_MARGIN, max(0, h - bh - VBAR_MARGIN), max(200, w - 2 * VBAR_MARGIN), bh)

    # ── 화면 글·아이콘 ──
    def _pic(self) -> dict:
        try:
            return self._pb().mw._photo_prefs()
        except Exception:
            return {}

    def _sync_ui(self) -> None:
        p = self._player
        self._speed_text()
        pic = self._pic()
        self.vol.blockSignals(True)
        self.vol.setValue(int(round(float(pic.get("video_volume", 0.8)) * 100)))
        self.vol.blockSignals(False)
        self.btn_loop.setChecked(self._loop)
        dur = 0
        pos = 0
        try:
            if p is not None:
                dur, pos = int(p.duration()), int(p.position())
        except RuntimeError:
            self._player = None
        if not dur:
            pb = self._pb()
            dur = int((getattr(getattr(getattr(pb, "doc", None), "info", None), "duration_s", 0) or 0) * 1000)
        self.slider.setRange(0, max(0, dur))
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)
            self.slider.setValue(pos)
            self.slider.blockSignals(False)
        self._set_time(pos, dur)
        self._update_play_icon()
        self._update_mute_icon()
        self._subs_button()

    def _set_time(self, pos, dur) -> None:
        from viewer.video_player import fmt_ms
        txt = "%s / %s" % (fmt_ms(pos), fmt_ms(dur))
        if self.mark_a is not None or self.mark_b is not None:
            txt += "  %s[%s–%s]" % ("↻" if self._loop else "", fmt_ms(self.mark_a or 0),
                                    fmt_ms(self.mark_b) if self.mark_b is not None else "…")
        self.lbl_time.setText(txt)

    def _playing(self) -> bool:
        pb = self._pb()
        try:
            return bool(pb is not None and pb.playing())
        except RuntimeError:
            return False

    def _update_play_icon(self) -> None:
        self.btn_play.setIcon(self._ico("pause" if self._playing() else "play_line"))

    def _muted(self) -> bool:
        pb = self._pb()
        a = getattr(pb, "audio", None) if pb is not None else None
        try:
            if a is not None:
                return bool(a.isMuted()) or a.volume() <= 0.0
        except RuntimeError:
            pass
        pic = self._pic()
        return bool(pic.get("video_muted", False)) or self.vol.value() == 0

    def _update_mute_icon(self) -> None:
        self.btn_mute.setIcon(self._ico("mute" if self._muted() else "volume"))

    # ── 재생기 신호 ──
    def range(self):
        """구간 (a, b|None) ms — A·B 중 하나라도 있으면, 아니면 None."""
        if self.mark_a is None and self.mark_b is None:
            return None
        a = int(self.mark_a or 0)
        b = int(self.mark_b) if self.mark_b is not None else None
        if b is not None and b <= a:
            return None
        return a, b

    def _on_pos(self, ms) -> None:
        p = self._player
        rng = self.range()
        seeking = self.slider.isSliderDown()          # 손잡이를 끄는 중(누름·놓음 신호 짝에 기대지 않는다)
        last, self._last_ms = self._last_ms, int(ms)
        flowing = last is not None and 0 <= ms - last <= AB_STEP_MS
        if rng is not None and not seeking and p is not None and self._playing():   # 261211-121: 멈춘 채 표식·칸을 옮기는 동안은 구간 규칙 없음
            a, b = rng
            if b is not None and ms >= b and flowing:
                if self._loop:
                    p.setPosition(a)
                    return
                if self._playing():
                    p.pause()
                    QTimer.singleShot(0, self._range_ended)
            elif ms < a - AB_BACK_MS or (b is not None and ms > b + AB_BACK_MS and self._playing()):
                # 구간 밖으로 건너뛴 자리(재생 중) — A 로. 재생기가 되감기를 놓치고 B 너머 옛 자리에서 이어 재생하는 경우도(부하 아래 실측)
                self._last_ms = None
                p.setPosition(a)
                return
        if not seeking:
            self.slider.blockSignals(True)
            self.slider.setValue(int(ms))
            self.slider.blockSignals(False)
        self._set_time(int(ms), self.slider.maximum())

    def _range_ended(self) -> None:
        """반복 없이 구간 끝에 닿았다 — 자동 넘김이 켜져 있으면 동영상이 끝난 것과 같이 한 걸음(발표 SOT §6.9)."""
        pres = self.pres
        try:
            if getattr(pres, "_video_next", False):       # 261211-116(§6.4): '동영상 끝나면 다음 파일' — 구간 끝도 끝
                from viewer.widgets import pres_video_next
                pres_video_next.step(pres)
            elif int(getattr(pres, "_auto_s", 0) or 0) > 0:
                pres._auto_restart()
                pres._auto_tick()
        except RuntimeError:
            pass

    def _on_dur(self, ms) -> None:
        self.slider.setRange(0, max(0, int(ms)))
        self._set_time(self.slider.value(), int(ms))
        if self.btn_range.isChecked():
            if self.mark_a is None and self.mark_b is None and int(ms) > 0:
                self.mark_a, self.mark_b = 0, int(ms)
            self._marks_changed()

    def _on_state(self, st) -> None:
        """재생이 시작되면 — 어느 길이든(바 단추·키 Space·K·다른 곳) — 구간 밖이거나 끝에 멈춰 있던 자리면 A 부터(261211-113 V2)."""
        from PyQt6.QtMultimedia import QMediaPlayer
        p = self._player
        rng = self.range()
        if st == QMediaPlayer.PlaybackState.PlayingState and p is not None and rng is not None:
            a, b = rng
            pos = int(p.position())
            if pos < a - AB_BACK_MS or (b is not None and pos >= b - 50):
                self._last_ms = None               # 되감기 — 늦게 오는 옛 위치로 끝 판정하지 않게
                p.setPosition(a)
        self._update_play_icon()

    # ── 동작 ──
    def _ensure(self):
        """재생기 — 없으면 `PresentPlayback.play` 로 만든다(클라우드 전용은 안내만, 받지 않음 — 동영상 보기 SOT §4.7)."""
        self._bind()
        if self._player is None:
            pb = self._pb()
            if pb is None or not pb.path:
                return None
            pb.play()
            self._bind()
        return self._player

    def _toggle(self) -> None:
        pb = self._pb()
        if pb is None or not pb.path:
            return
        pb.toggle()                                 # 구간 끝에서 멈춘 뒤면 A 부터 — 재생 시작 때 _on_state 가(키 길과 한 규칙)
        self._bind()
        self._update_play_icon()

    def _seek_to(self, v) -> None:
        p = self._ensure()
        if p is not None:
            p.setPosition(int(v))

    def _seek_release(self) -> None:
        self._seek_to(self.slider.value())

    def _toggle_mute(self) -> None:
        pic = self._pic()
        pic["video_muted"] = not self._muted()
        pb = self._pb()
        a = getattr(pb, "audio", None) if pb is not None else None
        if a is not None:
            a.setMuted(pic["video_muted"])
        self._update_mute_icon()

    def _vol_changed(self, v) -> None:
        pic = self._pic()
        pic["video_volume"] = round(v / 100.0, 2)
        if v > 0 and pic.get("video_muted"):
            pic["video_muted"] = False
        pb = self._pb()
        a = getattr(pb, "audio", None) if pb is not None else None
        if a is not None:
            a.setVolume(v / 100.0)
            a.setMuted(bool(pic.get("video_muted", False)))
        self._update_mute_icon()

    # ── 자막(동영상 보기 SOT §4.14 — PresentPlayback 의 has_subs·subs_options·subs_choice·subs_choose) ──
    def _subs_button(self, *_a) -> None:
        pb = self._pb()
        try:
            has = bool(pb is not None and pb.path and hasattr(pb, "has_subs") and pb.has_subs())
            self.btn_subs.setVisible(has)
            self.btn_subs.setChecked(bool(has and pb.subs_choice() is not None))
        except RuntimeError:
            self.btn_subs.hide()

    def _subs_toggle(self) -> None:
        pb = self._pb()
        if pb is not None and hasattr(pb, "subs_toggle"):
            pb.subs_toggle()
        self._subs_button()

    def _subs_menu(self) -> None:
        pb = self._pb()
        if pb is None or not hasattr(pb, "subs_options"):
            return
        from viewer.video_player import keep_open_menu, subs_pick_actions, subs_view_menu
        m = keep_open_menu(self)                     # 261211-144(동영상 보기 SOT §4.19 의 3): 본문 CC 메뉴와 같은 여럿 체크 · 자막 크기
        subs_pick_actions(m, pb, self._subs_button)
        subs_view_menu(m, pb)
        self._subs_button()
        self._hide_timer.stop()
        from viewer.modal_util import run_menu
        run_menu(m, self.btn_subs.mapToGlobal(self.btn_subs.rect().topLeft()))   # 누를 때마다 새로 짓는 메뉴 — 닫으면 지운다(응답성 SOT §9.2, -150 C1·-160 한 길)

    def _speed_menu(self) -> None:
        pb = self._pb()
        if pb is None or not hasattr(pb, "set_rate"):
            return
        from PyQt6.QtWidgets import QMenu
        from viewer.video_player import SPEEDS
        m = QMenu(self)
        m.setObjectName("presVideoSpeedMenu")
        for r in SPEEDS:
            a = m.addAction("%g×" % r)
            a.setCheckable(True)
            a.setChecked(abs(r - pb._rate) < 1e-6)
            a.triggered.connect(lambda _=False, v=r: self.set_rate(v))
        self._hide_timer.stop()
        from viewer.modal_util import run_menu
        run_menu(m, self.btn_speed.mapToGlobal(self.btn_speed.rect().topLeft()))   # 닫으면 지움 한 길(-160)

    def set_rate(self, r: float) -> None:
        pb = self._pb()
        if pb is not None and hasattr(pb, "set_rate"):
            pb.set_rate(r)
        self._speed_text()

    def _speed_text(self) -> None:
        pb = self._pb()
        self.btn_speed.setText("%g×" % float(getattr(pb, "_rate", 1.0) if pb is not None else 1.0))

    def _apply_loop(self) -> None:
        p = self._player
        if p is None:
            return
        from PyQt6.QtMultimedia import QMediaPlayer
        try:
            p.setLoops(QMediaPlayer.Loops.Infinite if self._loop else 1)
        except RuntimeError:
            pass

    def _loop_toggled(self) -> None:
        self._loop = self.btn_loop.isChecked()
        self._apply_loop()
        self._set_time(self.slider.value(), self.slider.maximum())

    def set_mark(self, start: bool) -> None:
        p = self._player
        try:
            pos = int(p.position()) if p is not None else int(self.slider.value())
        except RuntimeError:
            pos = int(self.slider.value())
        if start:
            self.mark_a = pos
            if self.mark_b is not None and self.mark_b <= pos:
                self.mark_b = None
        else:
            self.mark_b = pos
            if self.mark_a is not None and self.mark_a >= pos:
                self.mark_a = None
        self._marks_changed()

    def clear_marks(self) -> None:
        self.mark_a = self.mark_b = None
        self._marks_changed()

    # ── 키 I·O(본문 §4.11 과 같은 키) ──
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and self.video_now() \
                and ev.key() in (Qt.Key.Key_I, Qt.Key.Key_O, Qt.Key.Key_Home) \
                and not (ev.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)):
            if t == QEvent.Type.ShortcutOverride:
                ev.accept()
                return True
            self._bind()
            if ev.key() == Qt.Key.Key_Home:            # 261211-120: 동영상 차례의 Home = 처음부터(첫 쪽 대신)
                self.restart()
            else:
                self.set_mark(ev.key() == Qt.Key.Key_I)
            return True
        if t == QEvent.Type.Resize and obj is self.pres and self.isVisible():
            self.place()
        return False

    def wheelEvent(self, ev):
        ev.accept()                        # 바 위 휠은 넘김으로 가지 않는다


def bar_for(pres, create: bool = True):
    """발표 창의 조절 바 — 사진 모드에서 처음 쓸 때 만든다."""
    b = pres.__dict__.get("_video_bar")
    if b is None and create and getattr(pres, "_photo", False):
        b = pres.__dict__["_video_bar"] = PresVideoBar(pres)
    return b
