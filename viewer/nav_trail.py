# -*- coding: utf-8 -*-
"""보던 자리 목록 — 뒤로·앞으로 (261211-207, 입력 SOT §3.2.8). 본문 창마다 하나, 메모리에만(디스크·로그에 적지 않는다)."""
from __future__ import annotations

import os
from typing import Callable, NamedTuple, Optional

from viewer.pathutil import norm_key


class Place(NamedTuple):
    path: str
    page: int                     # 0-based(원본 쪽 번호)
    x: float = 0.0                # 쪽 안 왼쪽 위(PDF pt) — 배율이 달라져도 같은 글
    y: float = 0.0

    def same_page(self, o: Optional["Place"]) -> bool:
        return o is not None and self.page == o.page and norm_key(self.path) == norm_key(o.path)


MERGE_KINDS = ("search", "browse")    # 잇단 이동이면 시작한 자리 하나만(F3·검색 결과 · 책갈피창 ↑↓)


class NavTrail:
    MAX = 100

    def __init__(self):
        self.back: list = []
        self.fwd: list = []
        self._last = None             # (종류, 닿은 자리) — 잇단 이동 합치기
        self._moved: dict = {}        # 옛 경로 → 새 경로(이름 변경 바로 뒤 '떠난 자리' 가 옛 이름으로 온다)

    def jumped(self, kind: str, before: Optional[Place], after: Optional[Place]) -> None:
        """건너뛴 이동 하나 — `before` 에서 `after` 로. 같은 쪽이면 적지 않는다."""
        if before is not None:
            new = self._moved.get(norm_key(before.path))
            if new:
                before = before._replace(path=new)
        if before is None or before.same_page(after):
            return
        last, self._last = self._last, (kind, after)
        if not (kind in MERGE_KINDS and last and last[0] == kind and before.same_page(last[1])):
            if self.back and before.same_page(self.back[-1]):
                self.back.pop()       # 같은 쪽의 더 새 자리로
            self.back.append(before)
            del self.back[:-self.MAX]
        self.fwd.clear()

    def can(self, step: int) -> bool:
        return bool(self.back if step < 0 else self.fwd)

    def peek(self, step: int, here: Optional[Place], exists: Callable = os.path.exists) -> Optional[Place]:
        """갈 자리 — 지금 쪽과 같은 자리·없어진 파일은 목록에서 빼며 찾는다. 없으면 None. 아직 옮기지는 않는다(`commit`)."""
        src = self.back if step < 0 else self.fwd
        while src:
            p = src[-1]
            if not p.same_page(here) and (
                    (here is not None and norm_key(here.path) == norm_key(p.path)) or exists(p.path)):
                return p
            src.pop()
        return None

    def commit(self, step: int, here: Optional[Place], target: Place) -> None:
        """`peek` 한 자리로 정말 갔다 — 그 자리를 빼고 떠난 자리를 반대쪽에."""
        src, dst = (self.back, self.fwd) if step < 0 else (self.fwd, self.back)
        if src and src[-1] == target:
            src.pop()
        if here is not None:
            dst.append(here)
            del dst[:-self.MAX]
        self._last = None

    def relocate(self, pairs) -> None:
        """이름 변경·이동 — [[옛, 새], …](옛 "" = 복사, 새 "" = 지움은 그대로 두고 갈 때 건너뛴다)."""
        m = {norm_key(str(o)): str(n) for o, n in pairs or [] if o and n}
        if not m:
            return
        self._moved = m
        for lst in (self.back, self.fwd):
            lst[:] = [p._replace(path=m[norm_key(p.path)]) if norm_key(p.path) in m else p for p in lst]
        if self._last and self._last[1] is not None and norm_key(self._last[1].path) in m:
            a = self._last[1]
            self._last = (self._last[0], a._replace(path=m[norm_key(a.path)]))
