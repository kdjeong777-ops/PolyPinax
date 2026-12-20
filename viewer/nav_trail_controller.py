# -*- coding: utf-8 -*-
"""뒤로·앞으로(보던 자리)와 본문 PDF 웹 주소 — 메인 창 쪽 (261211-206·-207, 입력 SOT §3.2.8·§4.2)."""
from __future__ import annotations

from PyQt6.QtCore import QTimer

from viewer.i18n import tr
from viewer.nav_trail import NavTrail
from viewer.pathutil import norm_key


class NavTrailMixin:
    def _trail_setup(self) -> None:
        """본문 창 둘에 목록 하나씩."""
        self._trails = [NavTrail() for _ in self._mv]
        self._trail_mute = False
        for i, mv in enumerate(self._mv):
            mv.placeJumped.connect(lambda kind, a, b, k=i: self._trail_jumped(k, kind, a, b))
            mv.backForwardRequested.connect(lambda step, k=i: (self._set_active_pane(k), self._trail_go(step)))
            mv.webLinkRequested.connect(self._on_web_link)

    def _trail(self):
        ts = getattr(self, "_trails", None)
        return ts[self._active_pane if self._active_pane in (0, 1) else 0] if ts else None

    def _trail_jumped(self, pane: int, kind: str, before, after) -> None:
        if self._trail_mute or not getattr(self, "_trails", None):
            return
        self._trails[pane].jumped(kind, before, after)
        self._trail_refresh()

    def _trail_relocated(self, pairs) -> None:
        for t in getattr(self, "_trails", None) or []:
            t.relocate(pairs)

    def _trail_refresh(self) -> None:
        """단추·키 — 갈 곳이 있을 때만. 사진 모드·섞은 사진 칸에서는 끈다(숨김은 `PHOTO_OFF_CMDS`)."""
        t = self._trail()
        off = t is None or bool(getattr(self, "_photo_mode", False)) or (
            hasattr(self, "_mix_grey_now") and self._mix_grey_now())
        for cid, step in (("view.back", -1), ("view.forward", 1)):
            a = (getattr(self, "_cmds", None) or {}).get(cid)
            if a is not None:
                a.setEnabled(not off and t.can(step))

    def _trail_go(self, step: int) -> bool:
        """뒤로(-1)·앞으로(+1). 다른 문서는 종전 여는 길(`_load_main`) — 저장 물음에서 취소하면 목록도 그대로."""
        from viewer.history import HistoryItem
        t = self._trail()
        pane = self._active_pane if self._active_pane in (0, 1) else 0
        if t is None or getattr(self, "_photo_mode", False) or pane in (self.__dict__.get("_cold_pending") or {}):
            return False                               # 여는 중에 또 누른 것은 흘린다
        mv = self._mv[pane]
        here = mv.place()
        had = t.can(step)
        target = t.peek(step, here)
        if target is None:
            if had:
                self.status.showMessage(tr("돌아갈 자리가 없습니다 — 파일이 지워졌거나 옮겨졌습니다."), 4000)
            self._trail_refresh()
            return False

        def arrived():
            now = mv.place()
            if now is not None and norm_key(now.path) == norm_key(target.path):
                mv.restore_place(target)
                t.commit(step, here, target)
                self._rh_after_trail(pane)
            self._trail_refresh()
        if here is not None and norm_key(here.path) == norm_key(target.path):
            arrived()
        else:
            self._load_main(HistoryItem(target.path, target.page, "", "bookmark", trail=True), then=arrived)
        return True

    def _on_web_link(self, url: str) -> None:
        """본문 PDF 링크의 웹·메일 주소 — 마우스 처리기가 끝난 뒤 확인 창(§4.2)."""
        from viewer import pdf_links
        QTimer.singleShot(0, lambda: pdf_links.ask_and_open(self, url))
