"""목록·글 칸 끝에서 휠로 앞·뒤 쪽 넘기기 — 공용 도우미 (텍스트 창 SOT §4.1, 단어장 SOT §11.7, 입력 장치 SOT §2.2).

텍스트 창(원문 칸·번역창)·단어장 창·발표 우측 패널의 세 칸(261205-34)이 **같은 규칙을 한 곳에서** 쓴다(261203-12 — 창마다 베끼면
261203-11 같은 결함이 한쪽에만 고쳐진다). 어느 자리가 이 갈래(B — 스크롤되는 글·목록 칸)인지는 입력 장치 SOT §2.13. 창은 휠을 받으면:

    if pager.swallow(e):         # 쪽을 넘긴 흐름의 남은 휠 — 스크롤하지 않고 버린다
        return
    before = sb.value(); <기본 스크롤>; pager.flow(e, sb.value() - before, sb)

를 부르고, 새 쪽 내용이 오면 `kind = pager.arrived()` 로 자리 잡기('top'·'end'·None)를 받는다. 쪽 넘김 자체는 `step_cb(±1)`
(앱의 본문 한 쪽 넘김 — 텍스트 창 SOT §4.1 '한 길')이 한다.

규칙(텍스트 창 SOT §4.1 표):
- **멈췄다 한 번 더** — 끝(맨 위)에 닿게 한 흐름은 넘기지 않고, `EDGE_IDLE_MS` 쉰 뒤 새 흐름이 끝 쪽으로 `EDGE_PUSH` 쌓이면 넘긴다. 한 흐름 한 쪽.
- 관성(`ScrollMomentum`)으로는 넘기지 않고, `ScrollBegin` 은 새 흐름.
- 넘긴 흐름의 남은 휠·관성은 버린다 — `SWALLOW_MAX_MS` 까지(쉬지 않고 계속 굴려도 그 뒤로는 스크롤, 261203-11).
- 넘김을 낸 뒤 `FLIP_WAIT_MS` 또는 새 쪽이 올 때까지 다음 넘김을 내지 않는다. 자리 잡기 표식은 `LAND_MS` 까지.
"""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt


class EdgeWheelPager:
    FLIP_WAIT_MS = 1500     # 넘김을 낸 뒤 새 쪽이 올 때까지 다음 넘김을 내지 않는 상한
    LAND_MS = 5000          # 새 쪽 자리 잡기(맨 위/끝) 표식이 사는 상한 — 뽑기가 늦은 쪽도 넉넉히
    SWALLOW_MAX_MS = 800    # 261203-11: 넘긴 흐름의 남은 휠을 버리는 상한

    def __init__(self, step_cb):
        self._step_cb = step_cb
        self.last = -1e18       # 마지막 휠 처리 시각(ms) — 흐름 끊김 판정
        self.spent = False      # 이 흐름에서 이미 넘겼다
        self.spent_at = 0.0     # 넘긴 시각 — 남은 휠 버리기의 시작
        self.moved: set = set() # 이 흐름이 스크롤을 옮긴 방향(+1 아래, -1 위) — 그쪽 끝으로는 이 흐름이 넘기지 않는다
        self.armed = 0          # 끝에서 쌓는 방향
        self.sum = 0            # 끝에서 쌓인 휠 양
        self.flip_wait = 0.0    # 이 시각(ms)까지 다음 넘김을 내지 않는다
        self.land = None        # ("top"|"end", 상한 ms)
        self.clock = None       # 검사용: OS 시각이 없는(만든) 휠의 시계 — 손의 간격을 흉내 낸다. 없으면 처리 시각

    @staticmethod
    def now_ms() -> float:
        return time.perf_counter() * 1000.0      # 처리 시각끼리만 잰다(입력 SOT §2.12 W2)

    @staticmethod
    def _consts():
        from viewer.widgets.main_view import _PdfGraphicsView as _V   # 본문과 같은 상수(입력 SOT §2.2)
        return _V.EDGE_IDLE_MS, _V.EDGE_PUSH

    def _t(self, e) -> float:
        """흐름을 재는 시각 — 휠 이벤트의 **OS 시각**(`timestamp`, 손이 굴린 때). 없으면(0) 처리 시각.
        메인이 잠깐 서면(261203-12 때 단어장 목록 휠 하나 0.6~1초 — 원인은 같은 때 배경의 NLTK 첫 열기, 261203-14 에 고침)
        처리 시각으로 재면 이벤트가 밀려 쌓인 틈이 '쉼' 으로 보여 한 흐름이 갈리고 끝에 닿기도 전에 넘어갔다.
        OS 시각은 손이 굴린 간격 그대로다."""
        try:
            ts = int(e.timestamp())
        except Exception:
            ts = 0
        self._ev_clock = ts > 0
        return float(ts) if ts > 0 else self._fallback()

    def _fallback(self) -> float:
        return float(self.clock()) if self.clock is not None else self.now_ms()

    @staticmethod
    def _phase(e):
        try:
            return e.phase()
        except Exception:
            return Qt.ScrollPhase.NoScrollPhase

    def swallow(self, e) -> bool:
        """이 휠이 **쪽을 넘긴 흐름의 나머지**인가 — 그러면 스크롤하지 않고 버린다(넘긴 뒤 `SWALLOW_MAX_MS` 까지)."""
        if not self.spent:
            return False
        idle, _push = self._consts()
        now = self._t(e)
        if self._phase(e) == Qt.ScrollPhase.ScrollBegin or now - self.last > idle:
            return False                          # 새 흐름 — flow 가 상태를 푼다
        if now - self.spent_at > self.SWALLOW_MAX_MS:
            return False
        self.last = now
        return True

    def flow(self, e, moved_px: int, sb) -> None:
        """기본 스크롤을 **한 뒤** 부른다 — `moved_px` 는 막대가 움직인 양, `sb` 는 끝 판정에 쓸 스크롤 막대."""
        from viewer.wheel_latch import wheel_dy
        idle, push = self._consts()
        now = self._t(e)
        ph = self._phase(e)
        if ph == Qt.ScrollPhase.ScrollBegin or now - self.last > idle:
            self.spent = False                    # 새 흐름
            self.moved = set()
            self.armed = 0
            self.sum = 0
        self.last = now
        if ph == Qt.ScrollPhase.ScrollMomentum:   # 손을 뗀 뒤의 관성은 넘기지 않는다(입력 SOT §2.3 규칙 3)
            return
        dy = wheel_dy(e)
        if not dy:
            return
        d = 1 if dy < 0 else -1                   # 아래로 굴림(음수) = 다음 쪽
        if moved_px:
            self.moved.add(1 if moved_px > 0 else -1)
            self.armed = 0
            self.sum = 0
            return
        if self.spent or d in self.moved:
            return
        if not (sb.value() >= sb.maximum() if d > 0 else sb.value() <= sb.minimum()):
            return
        if self.armed != d:
            self.armed, self.sum = d, 0
        self.sum += abs(dy)
        if self.sum >= push:
            self.spent = True
            self.spent_at = now
            self.sum = 0
            self.request(d)
            if not getattr(self, "_ev_clock", False):
                self.spent_at = self._fallback()   # 처리 시각으로 잴 때는 넘김(새 쪽 그리기)이 끝난 때부터 버린다
    def done(self) -> None:
        """휠 하나를 다 처리한 **뒤** 부른다 — 쉼(`EDGE_IDLE_MS`)은 앞 휠 처리가 **끝난** 때부터 잰다.
        휠 하나에 0.6~1초 걸리면(261203-12 단어장 목록 실측 — 배경 NLTK 첫 열기 탓, 261203-14) 처리 시작부터 잰 틈이
        쉼으로 보여, 한 흐름이 여러 흐름으로 갈려 끝에 닿기도 전에 넘어갔다."""
        if not getattr(self, "_ev_clock", False):
            self.last = self._fallback()       # OS 시각으로 잴 때는 마지막 휠의 시각 그대로(flow 가 적음)

    def request(self, d: int) -> bool:
        """쪽 넘김을 낸다(키 ↓↑·PageDown/PageUp 도 이 길) — 앞서 낸 넘김의 새 쪽이 아직 안 왔으면 내지 않는다."""
        now = self.now_ms()
        if now < self.flip_wait:
            return False
        self.flip_wait = now + self.FLIP_WAIT_MS
        self.land = ("top" if d > 0 else "end", now + self.LAND_MS)
        self._step_cb(1 if d > 0 else -1)
        return True

    def cancel(self) -> None:
        """본문이 넘어가지 않았다(문서 끝·파일 물음 '아니오') — 기다림·자리 잡기 표식을 지운다."""
        self.flip_wait = 0.0
        self.land = None

    def arrived(self):
        """새 쪽이 왔다 — 기다림을 풀고, 이 창이 넘겼으면 자리 잡기('top'·'end'), 아니면 None."""
        self.flip_wait = 0.0
        land, self.land = self.land, None
        if land and self.now_ms() <= land[1]:
            return land[0]
        return None


class ScrollLander:
    """261205-42(텍스트 창 SOT §4.1 '자리 잡기', 점검 261205-39 M7): 새 쪽 자리 잡기 — 한 곳.

    텍스트 창 원문 칸·번역창·발표 우측 패널(텍스트·단어장 칸 — 번역 칸은 번역창 것)이 스크롤 막대 하나에 하나씩 붙인다.
    `land('top')` 은 맨 위 한 번. `land('end')` 는 맨 끝에 두고, 글 배치·늦게 채우는 글(번역)로 막대 범위가 뒤에 늘어도
    끝에 붙어 있는다 — `release()`(사람이 굴리거나 누름·다른 쪽) 또는 `stick_ms` 상한(None 이면 없음)까지.
    막대 손잡이를 누르면 저절로 놓는다. 창은 내용을 바꾼 뒤 `hold()` 로 한 번 더 붙일 수 있다(범위가 그대로여도 현재 줄 보이기가 옮긴 때)."""
    STICK_MS = 1500          # 원문 칸·발표 패널의 끝 붙어 있기 상한 — 글 배치가 늦게 끝나는 몫(번역창은 상한 없음 — 번역이 몇 초 걸려 채워진다)

    def __init__(self, sb, stick_ms=STICK_MS):
        self._sb = sb
        self._stick_ms = stick_ms
        self._until = None       # 끝에 붙어 있는 상한(ms, 없으면 inf) — None 이면 붙어 있지 않다
        sb.rangeChanged.connect(self._on_range)
        sb.sliderPressed.connect(self.release)

    def land(self, kind) -> None:
        self._until = None
        if kind not in ("top", "end"):
            return
        sb = self._sb
        if kind == "top":
            sb.setValue(sb.minimum())
            return
        sb.setValue(sb.maximum())
        self._until = float("inf") if self._stick_ms is None else EdgeWheelPager.now_ms() + float(self._stick_ms)

    def release(self) -> None:
        self._until = None

    def active(self) -> bool:
        if self._until is None:
            return False
        if EdgeWheelPager.now_ms() > self._until:
            self._until = None
            return False
        return True

    def hold(self) -> None:
        if self.active():
            self._sb.setValue(self._sb.maximum())

    def _on_range(self, _lo, hi) -> None:
        if self.active():
            self._sb.setValue(hi)
