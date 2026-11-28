"""손잡이 더블클릭으로 인접 패널을 접기/펴기하는 QSplitter (260616-12).

손잡이(handle[i])를 마우스로 더블클릭하면 그 **왼쪽(작은 인덱스) 패널**을
숨김/보이기 토글한다. 접을 때의 폭을 기억해 다시 펼 때 복원한다.
"""
from __future__ import annotations

from PyQt6.QtWidgets import QSplitter, QSplitterHandle
from PyQt6.QtCore import QEvent, Qt


class _ToggleHandle(QSplitterHandle):
    # 261128-5(디자인 SOT §2.4): 손잡이 표식(점 3개)은 앱 스타일 CE_Splitter 한 곳이 그린다 — 종전 가운데 회색 막대는
    #   스크롤 손잡이와 같은 꼴이라 헷갈렸다. 여기서 따로 그리지 않는다(맨 QSplitter 와 같은 그림).

    def mouseDoubleClickEvent(self, ev):
        sp = self.splitter()
        idx = None
        for k in range(sp.count()):
            if sp.handle(k) is self:
                idx = k
                break
        if idx is not None and idx > 0:
            sp.toggle_section(idx - 1)
        super().mouseDoubleClickEvent(ev)


class ToggleSplitter(QSplitter):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setChildrenCollapsible(True)
        self._saved_sizes: dict = {}
        self._fitting = False

    # 261128-35(디자인 SOT §2.4): 고정 폭(최대 폭) 이웃에 그보다 큰 몫이 가면 QSplitter 는 그 차이를 빈칸으로 남긴다
    #   (쪽 썸네일 150px 에 160 → 손잡이 왼쪽 10px 빈칸, 점이 한쪽으로 쏠려 보였다). 남는 만큼을 가장 큰 칸으로 옮긴다.
    def _fit_fixed(self):
        if self._fitting:
            return
        sizes = self.sizes()
        horiz = self.orientation() == Qt.Orientation.Horizontal
        extra = 0
        free = []
        for i, s in enumerate(sizes):
            wdg = self.widget(i)
            if wdg is None or wdg.isHidden() or s <= 0:
                continue
            mx = wdg.maximumWidth() if horiz else wdg.maximumHeight()
            if s > mx:
                extra += s - mx
                sizes[i] = mx
            elif mx >= 16777215:
                free.append(i)
        if extra <= 0 or not free:
            return
        j = max(free, key=lambda k: sizes[k])
        sizes[j] += extra
        self._fitting = True
        try:
            super().setSizes(sizes)
        finally:
            self._fitting = False

    def event(self, e):
        r = super().event(e)
        if e.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Resize, QEvent.Type.Show):
            self._fit_fixed()
        return r

    def setSizes(self, sizes):
        super().setSizes(sizes)
        self._fit_fixed()

    def restoreState(self, state):
        ok = super().restoreState(state)
        self._fit_fixed()
        return ok

    def createHandle(self):
        return _ToggleHandle(self.orientation(), self)

    def toggle_section(self, idx: int):
        sizes = self.sizes()
        n = len(sizes)
        if not (0 <= idx < n):
            return
        if sizes[idx] > 4:                       # 펼쳐져 있음 → 접기
            self._saved_sizes[idx] = sizes[idx]
            freed = sizes[idx]
            sizes[idx] = 0
            others = [k for k in range(n) if k != idx]
            if others:
                j = max(others, key=lambda k: sizes[k])
                sizes[j] += freed
        else:                                    # 접혀 있음 → 펴기
            w = self._saved_sizes.get(idx, 220)
            j = max(range(n), key=lambda k: sizes[k])
            take = min(w, max(0, sizes[j] - 80))
            if take <= 0:
                take = w
            sizes[idx] = take
            sizes[j] = max(0, sizes[j] - take)
        self.setSizes(sizes)
