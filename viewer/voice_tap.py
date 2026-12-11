# -*- coding: utf-8 -*-
"""261210-10(영상·음성 SOT §2.1 ⑧): 앱이 만든 읽기 소리(자연 음성 PCM)를 녹화 파일에 직접 섞는다.

사용자 결정(2026-12-10) "앱이 만든 읽기 소리를 녹화에 직접 섞도록 해".
- 녹화기(`ScreenRecorder`)가 시작하면 `begin()`, 멈추면 `end()` → 조각들을 녹화 시간줄에 놓은 WAV 를 쓴다.
- 재생기(`neural_tts._PcmPlayer`)는 장치에 쓴 바이트를 **장치가 실제로 내보낼 시각**(지금 + 장치 안에 이미 쌓인 양)과 함께 `add()`,
  멈추면 `cut(지금)` — 장치 안에 남아 내보내지 않은 소리는 버린다(멈춤·건너뛰기는 실제 재생된 데까지만).
- 녹화 일시정지 동안의 소리는 넣지 않는다(영상은 그 동안 멈춘 화면으로 시간이 흐른다 — 실측 gdigrab).
스레드: 재생기는 메인, 녹화기 시작·멈춤은 배경 — 잠금 하나. 소리를 쓰는 일(`end`)은 배경에서만 부른다."""
import threading
import time
import wave

_lock = threading.Lock()
TAP_SNAP_S = 0.04   # 261211-22(영상·음성 SOT §2.1 ⑧-1): 어림 시각이 앞 덩이 끝에서 이 안이면 앞 덩이 끝에 잇는다(어림은 덩이마다 ±9ms 흔들렸다 —
                    #   더 넓히면 문장 사이 실제 쉼까지 지워 긴 녹화에서 소리가 영상보다 점점 앞선다)
_cur = None         # 지금 녹화 중인 Tap(녹화 전환 때 옛 녹화의 마감과 새 녹화의 시작이 겹쳐도 서로 섞이지 않게 녹화마다 하나)


class Tap:
    def __init__(self, t0):
        self.t0 = float(t0)
        self.segs = []
        self.pauses = []
        self.paused_at = None
        self.rate = 0
        self.sapi_noted = False

    def pause(self, t=None) -> None:
        with _lock:
            if self.paused_at is None:
                self.paused_at = time.monotonic() if t is None else float(t)

    def resume(self, t=None) -> None:
        with _lock:
            if self.paused_at is not None:
                self.pauses.append((self.paused_at, time.monotonic() if t is None else float(t)))
                self.paused_at = None

    def end(self, wav_path=None, start=None, length=None) -> float:
        """녹화를 마치고 소리를 `wav_path` 에 쓴다 — `start`: 영상 0초에 해당하는 monotonic 시각(없으면 시작 시각),
        `length`: 영상 길이(초, 넘는 소리는 자른다). 쓴 소리가 없거나 `wav_path` 가 None 이면 파일 없이 0(아니면 소리 길이 초)."""
        global _cur
        with _lock:
            if _cur is self:
                _cur = None
            segs, rate = list(self.segs), self.rate
            pauses = list(self.pauses)
            if self.paused_at is not None:
                pauses.append((self.paused_at, None))
            self.segs = []
        if wav_path is None or not segs or not rate:
            return 0.0
        t0 = self.t0 if start is None else float(start)
        total = 0
        pieces = []
        for t_play, pcm in segs:
            a = int(round((t_play - t0) * rate)) * 2
            if a < 0:
                pcm = pcm[-a:]
                a = 0
            if not pcm:
                continue
            if pauses:                       # 일시정지 구간에 든 표본은 0(녹음하지 않음)
                buf = bytearray(pcm)
                for p0, p1 in pauses:
                    s0 = max(0, int(round((p0 - t0) * rate)) * 2 - a)
                    s1 = len(buf) if p1 is None else min(len(buf), int(round((p1 - t0) * rate)) * 2 - a)
                    if s1 > s0:
                        buf[s0:s1] = bytes(s1 - s0)
                pcm = bytes(buf)
            pieces.append((a, pcm))
            total = max(total, a + len(pcm))
        if length is not None:
            total = min(total, int(round(float(length) * rate)) * 2)
        if total <= 0:
            return 0.0
        out = bytearray(total)
        for a, pcm in pieces:
            if a < total:
                seg = pcm[:total - a]
                out[a:a + len(seg)] = seg
        with wave.open(str(wav_path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(out))
        return total / float(rate * 2)


def begin(t0=None) -> Tap:
    """녹화 시작 — 이 녹화의 Tap 을 지금 것으로."""
    global _cur
    tap = Tap(time.monotonic() if t0 is None else t0)
    with _lock:
        _cur = tap
    return tap


def active() -> bool:
    return _cur is not None


def add(t_play: float, pcm: bytes, rate: int) -> None:
    """재생기가 장치에 쓴 int16 모노 PCM — `t_play` 는 그 첫 표본이 스피커로 나갈 시각(monotonic)."""
    with _lock:
        tap = _cur
        if tap is None or not pcm:
            return
        if not tap.rate:
            tap.rate = int(rate)
        if int(rate) != tap.rate:
            return              # 다른 표본률은 넣지 않는다 — 한 녹화의 소리는 첫 덩이 표본률 하나(재생기는 장치 표본률로 연다, SOT §1.15)
        t = float(t_play)
        if tap.segs:
            # 261211-22(SOT §2.1 ⑧-1): 재생기는 덩이를 쉬지 않고 이어 쓴다 — 어림 시각을 그대로 쓰면 다음 덩이가 앞 덩이 끝을 덮거나
            #   빈틈을 남겨 소리가 30ms 마다 깨졌다(낱말이 빠져 들림). 앞 덩이 끝 근처면 그 끝에, 더 이르면 겹치지 않게 그 끝에.
            t0, p0 = tap.segs[-1]
            prev_end = t0 + len(p0) / float(tap.rate * 2)
            if t < prev_end + TAP_SNAP_S:
                t = prev_end
        tap.segs.append((t, bytes(pcm)))


def cut(t: float) -> None:
    """재생을 멈춘 시각 — 그 뒤에 나갈 예정이던(장치 안에 남은) 소리는 버린다."""
    with _lock:
        tap = _cur
        if tap is None or not tap.rate:
            return
        bps = tap.rate * 2
        keep = []
        for t_play, pcm in tap.segs:
            if t_play >= t:
                continue
            n = int((t - t_play) * bps)
            n -= n % 2
            keep.append((t_play, pcm[:n] if n < len(pcm) else pcm))
        tap.segs = keep


def note_sapi_once() -> bool:
    """녹화 중 Windows 기본 음성(SAPI)으로 읽기 시작 — 한 녹화에 한 번만 True(알림을 띄울지)."""
    with _lock:
        tap = _cur
        if tap is None or tap.sapi_noted:
            return False
        tap.sapi_noted = True
        return True
