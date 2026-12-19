# -*- coding: utf-8 -*-
"""소리 장치 깨워 두기 — 동영상을 시작·자리 옮길 때 소리가 늘어져 쇳소리가 나고 느려지던 것 (동영상 보기 SOT §6.1, 261211-182).

Qt FFmpeg 재생기는 재생 시작·자리 옮김마다 소리 장치를 새로 연다. 여는 데 오래 걸리는 PC(음향 효과가 붙은 장치 — 실측 1.3초)에서는
그만큼 늦은 것을 따라잡느라 4초 남짓 재생을 0.7배로 늦추며 소리를 늘인다. 같은 장치에 소리 없는 재생기 하나를 돌려 두면
다시 여는 시간이 0.02~0.45초로 줄어 늘어짐이 0.5~1.0초가 된다. 여는 일은 Qt 스레드가 한다(메인 1ms).

소리 줄기가 열려 있으면 윈도우가 절전에 들지 않으므로, 재생이 멎은 지 `IDLE_S` 뒤에는 놓는다."""
from __future__ import annotations

import struct
import time

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer, QUrl

IDLE_S = 60.0
CHECK_MS = 10_000
READY_WAIT_S = 3.0      # `play` 가 장치를 기다리는 한도 — 장치가 없거나 안 열려도 재생은 한다
SILENCE_S = 60          # 되풀이할 때 장치를 놓지 않지만, 이음매를 드물게

_warm = None


def silence() -> bytes:
    """소리 없는 WAV — 8 kHz·한 채널·16비트(1분 = 0.96 MB, 메모리에만)."""
    n = 8000 * 2 * SILENCE_S
    return (b"RIFF" + struct.pack("<I", 36 + n) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16)
            + b"data" + struct.pack("<I", n) + bytes(n))


class _Warm(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.last = time.monotonic()
        self.player = self.audio = self.buf = None
        self._t = QTimer(self)
        self._t.setInterval(CHECK_MS)
        self._t.timeout.connect(self.check)

    def start(self) -> None:
        if self.player is not None:
            return
        from PyQt6.QtMultimedia import QMediaPlayer
        from viewer.video_player import audio_output
        self.buf = QBuffer(self)
        self.buf.setData(QByteArray(silence()))
        self.buf.open(QIODevice.OpenModeFlag.ReadOnly)
        self.player, self.audio = QMediaPlayer(self), audio_output(self)
        self.player.setObjectName("polyvidAudioWarm")
        self.player.setAudioOutput(self.audio)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.setSourceDevice(self.buf, QUrl("silence.wav"))
        self.player.play()
        self._t.start()

    def check(self) -> None:
        if time.monotonic() - self.last >= IDLE_S:
            self.drop()

    def drop(self) -> None:
        from viewer.video_player import drop_player
        self._t.stop()
        p, a, b = self.player, self.audio, self.buf
        self.player = self.audio = self.buf = None
        if p is not None:
            p.destroyed.connect(b.deleteLater)          # 재생기가 먼저 — 읽는 중인 자료를 지우지 않는다
            drop_player(p, a)


def touch() -> None:
    """동영상을 열었다·재생 중이다 — 소리 장치를 깨워 둔다(이미 깨어 있으면 시각만)."""
    global _warm
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return
    if _warm is None:
        _warm = _Warm(app)
    _warm.last = time.monotonic()
    _warm.start()


def ready() -> bool:
    """소리 장치가 열려 무음이 흐르고 있나."""
    return _warm is not None and _warm.player is not None and _warm.player.position() > 0


def play(player) -> None:
    """여는 것과 재생이 한 동작인 곳(타이틀·링크 겹, 261211-188) — 첫 화면으로 세워 두고 장치가 열리면 재생한다.
    함께 시작하면 깨우는 보람이 없다(둘 다 1.4초 걸려 연다 — 실측 늘어짐 4.5초 그대로). 기다리는 동안 다른 곳이 재생하면 그만둔다."""
    player.positionChanged.connect(lambda _ms: touch())
    touch()
    if ready():
        player.play()
        return
    player.pause()
    until, t = time.monotonic() + READY_WAIT_S, QTimer(player)
    t.setObjectName("polyvidAwaitAudio")

    def tick():
        if player.playbackState() == player.PlaybackState.PlayingState:
            t.stop()
        elif ready() or time.monotonic() >= until:
            t.stop()
            player.play()
    t.timeout.connect(tick)
    t.start(20)


def hold(player) -> bool:
    """재생 중이거나 장치를 기다리던 중이면 멈추고 True, 이미 멈춰 있으면 False."""
    t = player.findChild(QTimer, "polyvidAwaitAudio")
    waiting = t is not None and t.isActive()
    if not waiting and player.playbackState() != player.PlaybackState.PlayingState:
        return False
    if waiting:
        t.stop()
    player.pause()
    return True
