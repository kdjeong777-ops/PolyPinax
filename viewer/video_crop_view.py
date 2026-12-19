# -*- coding: utf-8 -*-
"""동영상 크롭 창 — 전체 구간을 옮기거나 재생하며 틀 밖에 잘리면 안 될 것이 없는지 본다 (동영상 보기 SOT §4.21, 261211-190).

장면은 창 안 재생기(`QMediaPlayer` + `QVideoSink`)의 것을 `CropCanvas` 에 그린다 — 틀(여백 %)은 장면과 따로라 옮겨도 그대로다.
- 자리 옮김은 **한 번에 하나**: 앞 장면이 그려진 뒤(늦으면 `SEEK_WAIT_S`) 마지막에 가리킨 자리로만 보낸다. 끄는 대로 다 보내면
  재생기가 앞 일을 버리고 다시 시작하느라 한 장도 그리지 못했다(실측 1440p·키프레임 8초 간격 — 그대로 0장, 하나씩 2초에 7장).
- 그림으로 바꾸기(1440p 18ms)는 메인에서 하므로 걸린 시간의 `DRAW_REST` 배마다 한 장만 — 큰 동영상은 장면을 건너뛴다(응답성 SOT §4).
- 처음은 소리 끔이고 소리 출력도 붙이지 않는다(§6.1 의 장치 여는 늘어짐이 없다). [소리] 를 누를 때 만든다.
- 이 재생기는 이어 보기 기억(§4.25)에 닿지 않는다. 닫을 때 `release` — [크롭] 이면 파일까지 바로 놓는다.
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from viewer.i18n import tr
from viewer.widgets.crop_dialog import CropCanvas

STEP_MS = 10_000
SEEK_WAIT_S = 1.2
DRAW_REST = 2.5
END_GAP_MS = 100        # 맨 끝으로 보내면 장면이 오지 않는다 — 조금 앞까지만


class FrameCanvas(CropCanvas):
    """틀을 놓는 장면. `result` 면 잘린 결과만 크게(틀은 고칠 수 없다)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = False

    def set_result(self, on: bool) -> None:
        self.result = bool(on)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def _hit(self, pos):
        return None if self.result else super()._hit(pos)

    def _inside_box(self, pos) -> bool:
        return False if self.result else super()._inside_box(pos)

    def paintEvent(self, ev):
        if not self.result or self._img is None or self._img.isNull():
            return super().paintEvent(ev)
        src = self._crop_rect(QRectF(0, 0, self._img.width(), self._img.height()))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        if src.width() > 0 and src.height() > 0:
            s = min(self.width() / src.width(), self.height() / src.height())
            w, h = src.width() * s, src.height() * s
            p.drawImage(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), self._img, src)
        p.end()


class VideoCropDialog(QDialog):
    """장면 위에 자를 틀(네 변·안쪽 끌기, 사진·쪽 크롭과 같은 `CropCanvas`) · 탐색 막대·재생 · 결과 크기 · 다시 압축 안내.
    `w`·`h` 는 자를 때 쓰는 크기(ffmpeg 이 세운 화면), `at` 은 처음 자리(초)."""

    def __init__(self, parent, img, w: int, h: int, name: str, src=None, at: float = 0.0, dur: float = 0.0):
        super().__init__(parent)
        from viewer.video_edit import range_parts
        from viewer.widgets.icons import themed_icon
        self.setObjectName("videoCrop")
        self.setWindowTitle(tr("동영상 크롭: {name}").format(name=name))
        self.w, self.h = int(w), int(h)
        self.player = self.audio = self._sink = self._frame = None
        self.shown = 0                     # 받은 장면 수
        self._want = None                  # 아직 보내지 못한 자리(ms)
        self._busy = 0.0                   # 보낸 때(0 = 기다리는 장면 없음)
        self._drawn, self._cost = 0.0, 0.0
        self._mw = parent
        lay = QVBoxLayout(self)
        self.canvas = FrameCanvas(self)
        self.canvas.setObjectName("videoCropCanvas")
        self.canvas.setMinimumSize(560, 360)
        self.canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.canvas.set_image(img)
        self.canvas.set_margins([0.0, 0.0, 0.0, 0.0])
        self.canvas.marginsDragged.connect(self._dragged)
        lay.addWidget(self.canvas, 1)

        self._ico = lambda n: themed_icon(n, None, 18)

        def button(icon, name_, tip, cb):
            b = QPushButton(self)
            b.setIcon(self._ico(icon))
            b.setIconSize(QSize(18, 18))
            b.setObjectName(name_)
            b.setToolTip(tip)
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # Space 가 늘 재생·멈춤이게
            b.clicked.connect(cb)
            return b
        row = QHBoxLayout()
        self.btn_back = button("seek_back10", "videoCropBack", tr("10초 뒤로 (←)"), lambda: self.step(-STEP_MS))
        self.btn_play = button("play_line", "videoCropPlay", tr("재생·멈춤 (Space)"), self.toggle)
        self.btn_fwd = button("seek_fwd10", "videoCropForward", tr("10초 앞으로 (→)"), lambda: self.step(STEP_MS))
        self.slider = range_parts()[0](self)
        self.slider.setObjectName("videoCropSeek")
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider.setRange(0, int(max(0.0, dur) * 1000))
        self.slider.sliderMoved.connect(self.seek)
        self.slider.jumped.connect(self.seek)
        self.lbl_time = QLabel(self)
        self.lbl_time.setObjectName("videoCropTime")
        self.btn_mute = button("mute", "videoCropMute", tr("소리 켜기·끄기"), self.toggle_sound)
        for x in (self.btn_back, self.btn_play, self.btn_fwd):
            row.addWidget(x)
        row.addWidget(self.slider, 1)
        row.addWidget(self.lbl_time)
        row.addWidget(self.btn_mute)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        self.lbl_size = QLabel(self)
        self.lbl_size.setObjectName("videoCropSize")
        self.chk_result = QCheckBox(tr("잘린 결과만 보기"), self)
        self.chk_result.setObjectName("videoCropResult")
        self.chk_result.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chk_result.toggled.connect(self.canvas.set_result)
        row2.addWidget(self.lbl_size, 1)
        row2.addWidget(self.chk_result)
        lay.addLayout(row2)
        note = QLabel(tr("영상 전체(모든 장면)를 이 틀로 자릅니다. 다시 압축하므로 길이에 따라 시간이 걸립니다.\n"
                         "자른 파일이 원본 자리에 들어가고, 원본은 같은 폴더의 '_원본' 폴더로 옮깁니다."), self)
        note.setWordWrap(True)
        note.setObjectName("videoCropNote")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        self.btn_ok = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.btn_ok.setText(tr("크롭"))
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("취소"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(820, 680)
        self._dragged(self.canvas._m)
        self._draw_t = QTimer(self)
        self._draw_t.setSingleShot(True)
        self._draw_t.timeout.connect(self._draw)
        self._late_t = QTimer(self)                        # 장면이 오지 않은 자리(맨 끝·깨진 곳)에서 막히지 않게
        self._late_t.setSingleShot(True)
        self._late_t.timeout.connect(self._late)
        self._show_time(int(at * 1000))
        self.canvas.setFocus()
        if src is not None:
            self._open(str(src), int(max(0.0, at) * 1000))

    # ── 재생기 ──────────────────────────────────────────────
    def _open(self, src: str, at_ms: int) -> None:
        from PyQt6.QtMultimedia import QMediaPlayer, QVideoSink
        self.player = p = QMediaPlayer(self)
        self._sink = QVideoSink(p)
        self._sink.videoFrameChanged.connect(self._on_frame)
        p.setVideoSink(self._sink)
        p.positionChanged.connect(self._on_pos)
        p.durationChanged.connect(self._on_dur)
        p.hasAudioChanged.connect(lambda on: self.btn_mute.setEnabled(bool(on)))
        p.playbackStateChanged.connect(lambda _s: self.btn_play.setIcon(self._ico("pause" if self.playing() else "play_line")))
        self.btn_mute.setEnabled(False)                    # 소리가 있다고 알려 오면 켠다

        def loaded(st):
            """파일을 읽은 뒤에 자리를 준다 — 그 전에 준 자리는 버려져 처음으로 열렸다."""
            if st in (p.MediaStatus.LoadedMedia, p.MediaStatus.BufferedMedia) and self.player is p:
                p.mediaStatusChanged.disconnect(loaded)
                self._busy = 0.0
                self.seek(self._want if self._want is not None else at_ms)
        p.mediaStatusChanged.connect(loaded)
        self._busy = time.monotonic()                      # 읽는 동안 누른 자리는 기다렸다가(`_want`)
        p.setSource(QUrl.fromLocalFile(src))

    def release(self, free_now: bool = False) -> None:
        """재생기를 놓는다 — `free_now` 는 [크롭] 바로 앞(원본을 옮길 수 있게 파일 손잡이까지, §6.1)."""
        p, a = self.player, self.audio
        self.player = self.audio = None
        self._draw_t.stop()
        self._late_t.stop()
        self._frame = None
        if p is not None:
            from viewer.video_player import drop_player
            self._sink.blockSignals(True)
            self._sink = None
            drop_player(p, a, free_now=free_now)

    def playing(self) -> bool:
        return self.player is not None and self.player.playbackState() == self.player.PlaybackState.PlayingState

    def toggle(self) -> None:
        if self.player is None:
            return
        if self.playing():
            self.player.pause()
        else:
            self._want = None
            self.player.play()

    def toggle_sound(self) -> None:
        if self.player is None:
            return
        if self.audio is None:
            from viewer.video_player import audio_output
            try:
                vol = float(self._mw._photo_prefs().get("video_volume", 0.8))
            except Exception:
                vol = 0.8
            self.audio = audio_output(self)
            self.audio.setVolume(max(0.0, min(1.0, vol)))
            self.player.setAudioOutput(self.audio)
        else:
            self.audio.setMuted(not self.audio.isMuted())
        self.btn_mute.setIcon(self._ico("mute" if self.audio.isMuted() else "volume"))

    # ── 자리 ──────────────────────────────────────────────
    def position_ms(self) -> int:
        """지금 자리 — 옮기는 중이면 가리킨 자리."""
        if self._want is not None:
            return int(self._want)
        return int(self.player.position()) if self.player is not None else int(self.slider.value())

    def step(self, d: int) -> None:
        self.seek(self.position_ms() + int(d))

    def seek(self, ms) -> None:
        if self.player is None:
            return
        top = self.slider.maximum()
        self._want = max(0, min(int(ms), max(0, top - END_GAP_MS) if top > 0 else int(ms)))
        self._show_time(self._want)
        self._pump()

    def _pump(self) -> None:
        if self._want is None or self.player is None or self.player.mediaStatus() in (
                self.player.MediaStatus.NoMedia, self.player.MediaStatus.LoadingMedia) or (self._busy and time.monotonic() - self._busy < SEEK_WAIT_S):
            return
        ms, self._want = self._want, None
        self._busy = time.monotonic()
        self.player.setPosition(ms)
        if self.player.playbackState() == self.player.PlaybackState.StoppedState:
            self.player.pause()                            # 끝까지 재생한 뒤 — 멈춤이어야 장면이 온다
        self._late_t.start(int(SEEK_WAIT_S * 1000) + 20)

    def _late(self) -> None:
        self._busy = 0.0
        self._pump()

    def _on_dur(self, d) -> None:
        if d > 0:
            self.slider.setRange(0, int(d))
            self._show_time(self.position_ms())

    def _on_pos(self, ms) -> None:
        if self._want is None and not self._busy:
            self._show_time(int(ms))
        if self.audio is not None and not self.audio.isMuted():
            from viewer import video_warm
            video_warm.touch()                             # §6.1(261211-182)

    def _show_time(self, ms: int) -> None:
        from viewer.video_edit import fmt_time
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)
            self.slider.setValue(int(ms))
            self.slider.blockSignals(False)
        self.lbl_time.setText("%s / %s" % (fmt_time(ms / 1000.0), fmt_time(self.slider.maximum() / 1000.0)))

    # ── 장면 ──────────────────────────────────────────────
    def _on_frame(self, f) -> None:
        if self.player is None or not f.isValid():
            return
        from PyQt6.QtMultimedia import QVideoFrame
        self._frame = QVideoFrame(f)                       # 신호의 것은 부르는 동안만 산다 — 사본(자료는 함께 쓴다)
        self.shown += 1
        self._busy = 0.0
        if not self._draw_t.isActive():
            rest = self._drawn + self._cost * DRAW_REST - time.monotonic()
            self._draw_t.start(max(0, int(rest * 1000)))
        self._pump()

    def _draw(self) -> None:
        f, self._frame = self._frame, None
        if f is None:
            return
        t = time.monotonic()
        img = f.toImage()                                  # 회전 메타·화소 비율까지 세운 그림
        if not img.isNull():
            self.canvas.set_image(img)
        self._drawn = time.monotonic()
        self._cost = self._drawn - t

    # ── 틀 ──────────────────────────────────────────────
    def margins(self) -> list:
        return list(self.canvas._m)

    def set_margins(self, m) -> None:
        self.canvas.set_margins(list(m))
        self._dragged(m)

    def _dragged(self, m) -> None:
        from viewer.video_edit import crop_box
        self.canvas._m = list(m)
        cw, ch, _x, _y = crop_box(self.w, self.h, m)
        self.lbl_size.setText(tr("{w}×{h} → {cw}×{ch}").format(w=self.w, h=self.h, cw=cw, ch=ch))
        self.btn_ok.setEnabled(any(float(v) > 0 for v in m))
        self.canvas.update()

    def keyPressEvent(self, e) -> None:
        k = e.key()
        if k == Qt.Key.Key_Space:
            self.toggle()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.step(STEP_MS if k == Qt.Key.Key_Right else -STEP_MS)
        else:
            super().keyPressEvent(e)
