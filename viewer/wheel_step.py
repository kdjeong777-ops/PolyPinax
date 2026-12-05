"""쪽 맞춤 휠 판정 — 한 칸 한 걸음, 터치패드는 한 손짓 한 걸음 (입력 장치 SOT §2.2·§2.3, 발표 SOT §3 휠).

발표(전체화면) 보기는 늘 쪽 맞춤이라 스크롤 자리가 없다 — 휠 한 칸 한 칸이 모두 '경계' 다. 본문
`_PdfGraphicsView.wheelEvent` 의 쪽 맞춤 가지와 **같은 규칙·같은 상수**(값은 그 클래스가 원본)를 여기 한 곳에 둔다:

- 규칙 2: 휠 `EDGE_PUSH` 만큼 굴리면 한 걸음.
- 규칙 4: `EDGE_IDLE_MS` 멈추면 쌓인 양은 0.
- 규칙 5·6: 걸음 직후 `FLIP_LOCK_MS` 는 버리고, `FLIP_BOUNCE_MS` 동안 반대 방향도 버린다(걸음을 **다 그린 뒤**부터 잰다).
- 규칙 7: 만들어진 뒤 `STALE_MS` 넘게 늦게 처리된 칸으로는 걷지 않는다(두 시계가 통째로 벌어졌으면 기준을 다시 잡는다).
- 규칙 8·10: 위상이 있거나 작은 값 흐름(120 배수 아님)이면 한 손짓 한 걸음 — 흐름 끊김·`ScrollBegin`·뒤집기·잦아들었다 다시 솟음에서 다음.
- §2.3: 관성(`ScrollMomentum`)으로는 걷지 않고, 뒤집은 뒤의 관성은 버린다.

본문은 아직 제 판정을 따로 가진다 — 규칙을 고치면 둘 다(향후 추진 §12 B8).
"""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt


def _perf_ms() -> float:
    return time.perf_counter() * 1000.0


class FitPageWheel:
    """`feed(event)` 가 걸음을 낼 때 `step_cb(+1 다음 | -1 이전)` 을 부른다. 반환값은 이벤트를 썼는지(늘 참 — 쪽 맞춤엔 스크롤이 없다)."""

    def __init__(self, step_cb):
        self._step_cb = step_cb
        self.fling = False
        self.user_dir = 0
        self.ts_off = None
        self.ts_prev = None
        self.stream_ts = -1e18
        self.stream_smooth = False
        self.need_new = False
        self.run_n = 0
        self.run_dir = 0
        self.flip_ms = -1e18
        self.flip_dir = 0
        self.swipe_recent: list = []
        self.swipe_peak = 0
        self.edge_dir = 0
        self.edge_sum = 0
        self.last_ms = -1e18

    @staticmethod
    def _c():
        from viewer.widgets.main_view import _PdfGraphicsView as _V    # 값의 원본(입력 SOT §2.2 끝)
        return _V

    def _lag_ms(self, event, now: float) -> float:
        """본문 `_wheel_lag_ms` 와 같은 계산(입력 SOT §2.2 규칙 7·§2.12 W2)."""
        V = self._c()
        try:
            ts = int(event.timestamp())
        except Exception:
            return 0.0
        if ts <= 0:
            return 0.0
        off = now - ts
        base = self.ts_off
        prev = self.ts_prev
        self.ts_prev = (off, now)
        if base is None or off < base or off - base > 60000.0:
            self.ts_off = off
            return 0.0
        lag = off - base
        if (lag > V.STALE_MS and prev is not None and abs(off - prev[0]) < V.REBASE_TOL_MS
                and now - prev[1] > V.REBASE_GAP_MS):
            self.ts_off = off
            return 0.0
        return lag

    def feed(self, event) -> bool:
        from viewer.wheel_latch import wheel_dy
        V = self._c()
        phase = event.phase()
        if phase == Qt.ScrollPhase.ScrollBegin:
            self.fling = False
            self.edge_dir = 0
            self.edge_sum = 0
            self.need_new = False
        elif phase == Qt.ScrollPhase.ScrollMomentum:
            self.fling = True
        else:
            self.fling = False          # ScrollUpdate·ScrollEnd·위상 없는 보통 휠(§2.3 규칙 5)
        delta = wheel_dy(event)
        if not self.fling and delta:
            self.user_dir = +1 if delta < 0 else -1
        if self.fling:
            return True                 # 관성은 의도가 아니다 — 걷지도, 경계 상태를 건드리지도 않는다
        if not delta:
            return False                # 가로 휠 등
        now = _perf_ms()
        lag = self._lag_ms(event, now)
        sd = +1 if delta < 0 else -1    # +1 다음 / -1 이전
        try:
            ts = float(event.timestamp())
        except Exception:
            ts = 0.0
        ts = ts if ts > 0 else now
        if ts - self.stream_ts > V.EDGE_IDLE_MS or ts < self.stream_ts:
            self.stream_smooth = False   # 새 흐름
            self.need_new = False
        self.stream_ts = ts
        if phase == Qt.ScrollPhase.NoScrollPhase and delta % 120:
            self.stream_smooth = True
        self.run_n = self.run_n + 1 if sd == self.run_dir else 1
        self.run_dir = sd
        since = now - self.flip_ms
        ad = abs(delta)
        if self.need_new and sd == self.flip_dir and since >= V.FLIP_LOCK_MS:      # 규칙 10 ① 다시 솟음
            bw = V.SWIPE_BIN_MS
            bins: dict = {}
            for t, a in self.swipe_recent:
                bins[int(t // bw)] = bins.get(int(t // bw), 0) + a
            k = int(ts // bw)
            cur = bins.get(k, 0) + ad
            prev = max(bins.get(k - j, 0) for j in range(1, 6))
            if (cur >= V.SWIPE_RISE * max(prev, 1) and cur >= V.SWIPE_JUMP
                    and prev <= V.SWIPE_CALM * self.swipe_peak):
                self.need_new = False
            self.swipe_peak = max(self.swipe_peak, cur)
        self.swipe_recent = [r for r in self.swipe_recent if ts - r[0] < 100] + [(ts, ad)]
        if since < V.FLIP_LOCK_MS or (sd != self.flip_dir and since < V.FLIP_BOUNCE_MS):
            return True                 # 규칙 5·6
        if (self.need_new and sd != self.flip_dir
                and (not self.stream_smooth or self.run_n >= V.SWIPE_RUN)):
            self.need_new = False       # 뒤집기 — 새 손짓(규칙 10 ②)
        if now - self.last_ms > V.EDGE_IDLE_MS:
            self.edge_sum = 0           # 규칙 4
        self.last_ms = now
        if lag > V.STALE_MS:            # 규칙 7
            self.edge_sum = 0
            return True
        if self.edge_dir != sd:
            self.edge_dir = sd
            self.edge_sum = 0
        self.edge_sum += ad
        if (self.edge_sum < V.EDGE_PUSH or self.need_new
                or (self.stream_smooth and self.run_n < V.SWIPE_RUN)):
            return True
        self.edge_dir = 0
        self.edge_sum = 0
        self.flip_dir = sd
        self.need_new = (phase != Qt.ScrollPhase.NoScrollPhase or self.stream_smooth)   # 규칙 8
        self.swipe_peak = 0
        self._step_cb(sd)
        self.flip_ms = _perf_ms()       # 규칙 5: 다 그린 뒤부터
        return True
