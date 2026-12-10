"""발표 띠 '본문 읽기' — 발표 창을 본문 읽기(`ReadAloud`)의 읽기 대상으로 (발표 SOT §6.8, 261205-73).

사용자 지시 "전체화면에서 본문 또는 번역문 읽기 추가해. 읽는 위치에 따라 이동하게 해. (숨긴메뉴에 버튼 추가)".
읽기 엔진·구간·원문/번역문·빠르기·성우는 앱의 `ReadAloud` 하나를 그대로 쓴다(영상·음성 SOT §1) — 여기는
본화면 창과 같은 이름의 몇 가지를 발표 창에 잇는 얇은 대상과, 띠에 같은 읽기 단추를 붙이는 일만 한다.

- 읽는 자리 = 발표 우측 패널의 파란 링크 밑줄(§6.5) — 패널이 접혀 있어도 긋는다.
- 읽는 쪽이 화면에 없으면 그 쪽으로, 상하 2분할이면 보이는 반쪽으로(`PresentationWindow.read_mark`).
- 사용자가 넘겨 읽는 쪽이 화면에서 사라지면 그 화면 첫 쪽부터 다시(`ReadAloud.on_page_changed`).
- 번역문은 발표 우측 패널의 번역 부품이 출처(`read_tr_source`) — 본화면 텍스트 창은 건드리지 않는다.
- 발표 창을 닫으면 멈추고 읽기 대상을 본화면으로.
"""
from __future__ import annotations


class _PresTrSource:
    """번역문 출처(영상·음성 SOT §1.12 '발표 창') — 텍스트 창과 같은 이름: `page()`·`_path`·`_rows`·`tr_pane`."""

    def __init__(self, pres):
        self._p = pres

    @property
    def _path(self) -> str:
        return str(self._p._path)

    def page(self) -> int:
        sp = getattr(self._p, "_side", None)
        if sp is None:
            return -1
        pg = sp.page()
        # 받는 중(None)이면 아직 그 쪽이 아니다 — 빈 줄 목록을 '빈 쪽' 으로 읽고 넘기지 않게
        if self._p._side_rows.get((str(self._p._path), pg)) is None:
            return -1
        return pg

    @property
    def _rows(self) -> list:
        # 패널 번역 부품이 받은 글과 같게(줄바꿈 → 빈칸, PresSidePanel.set_content) — 읽기가 같은 글인지 견준다
        key = (str(self._p._path), self.page())
        return [dict(r, text=str(r.get("text") or "").replace("\n", " "))
                for r in (self._p._side_raw.get(key) or [])]

    @property
    def tr_pane(self):
        return self._p._side.tr_pane

    def away(self, page: int) -> bool:
        """261205-79(발표 SOT §6.8 '번역문' J1): 사용자가 패널 ‹ › 로 읽는 쪽이 아닌 쪽을 보는 중인가 — 그동안은 원문으로."""
        b = getattr(self._p, "_side_browse", None)
        return b is not None and int(b) != int(page)

    def rows_of(self, page: int):
        """그 쪽 패널 줄(받아 둔 것, 없으면 None) — 패널이 다른 쪽을 볼 때 읽는 쪽 원문 줄."""
        raw = self._p._side_raw.get((str(self._p._path), int(page)))
        if raw is None:
            return None
        return [dict(r, text=str(r.get("text") or "").replace("\n", " ")) for r in raw]

    def prepare_reading(self, page: int) -> None:
        """그 쪽을 번역문으로 읽기 시작 — 패널이 접혀 있어도 줄을 받아 번역한다(텍스트 창 SOT §11.2 예외)."""
        p = self._p
        p._side.tr_pane.set_keep_working(True)
        p._read_side = True
        p.read_set_page(int(page))


class PresReadTarget:
    """`ReadAloud` 의 읽기 대상 — 본화면 `MainView` 와 같은 이름으로 발표 창을 가리킨다."""

    def __init__(self, pres, ra):
        self.p = pres
        self.ra = ra
        self.btn = None
        self._seen_path = str(pres._path)

    # ---- ReadAloud 가 부르는 것(본화면 창과 같은 이름) ----
    @property
    def _doc(self):
        return self.p._doc

    def current_file(self):
        return str(self.p._path) if self.p._path else None

    def current_page(self) -> int:
        shown = self.p._shown_pages()
        return int(shown[0]) if shown else int(self.p._page)

    def go_to_page(self, page: int) -> None:
        if self._mine():
            self.p.read_set_page(int(page))
        elif int(page) not in self.p._shown_pages():
            self.p._go(int(page))             # 다 읽고 시작한 쪽으로(영상·음성 SOT §1.1)

    def highlight_word_groups(self, groups, scroll: bool = True, src=None) -> None:
        rects = [r for rs, _style in (groups or []) for r in (rs or []) if r]
        # 261205-85(§6.8): 문장 예상 시간 — 위 반쪽에서 뒤 줄이 잘렸으면 그 줄에 닿을 때쯤 아래 반쪽으로 넘기는 데 쓴다
        dur = None
        ra = self.ra
        try:
            si = int(getattr(ra, "_si", -1))
            sents = getattr(ra, "_sents", None) or []
            if 0 <= si < len(sents):
                dur = ra._estimate_dur(sents[si])
        except Exception:
            dur = None
        self.p.read_mark(getattr(ra, "_reading_page", None), rects, dur=dur)

    def clear_word_highlights(self) -> None:
        self.p.read_mark(None, None)

    def read_start_ok(self, page: int, rects) -> bool:
        """261205-76(발표 SOT §6.8 '시작 자리'): 누른 뒤 첫 쪽 — 이 문장부터 읽어도 되나(보이는 반쪽에 드나)."""
        return self.p.read_start_ok(page, rects)

    def read_sel_hint(self, page: int):
        """261211-1(발표 SOT §6.8 '고른 줄부터'): 우측 패널에서 누른 줄 (쪽 pt 상자들, 원문 글) — 없으면 None."""
        return self.p.read_sel_hint(page)

    def read_tr_source(self):
        p = self.p
        if getattr(p, "_side", None) is None or not p._side_available():
            return None
        return _PresTrSource(p)

    # ---- 단추·상태 ----
    def _mine(self) -> bool:
        return self.ra.is_active() and getattr(self.ra, "_view", None) is self

    def toggle(self) -> None:
        """▶ — 본화면이 읽는 중이면 멈추고 발표 창을 읽는다. ■ — 멈춘다(읽는 곳은 늘 하나)."""
        ra = self.ra
        if self._mine():
            ra.stop()
            return
        if ra.is_active():
            ra.stop()
        ra.set_target(self, 0)
        ra.start()

    def _on_state(self, _active=None) -> None:
        mine = self._mine()
        if self.btn is not None:
            from viewer.widgets.read_aloud import set_play_state
            try:
                set_play_state(self.btn, mine, dark=True)   # 띠는 늘 어두운 바탕
            except RuntimeError:
                pass
        if not mine:
            self._release()

    def _release(self) -> None:
        p = self.p
        p.read_end()
        sp = getattr(p, "_side", None)
        if sp is not None:
            sp.tr_pane.set_keep_working(False)

    def _on_shown(self) -> None:
        """발표 창을 다시 그렸다 — 읽는 쪽이 화면에서 사라졌으면(사용자 넘김·파일 넘김) 그 화면 첫 쪽부터 다시."""
        if not self._mine():
            return
        p, ra = self.p, self.ra
        shown = p._shown_pages()
        first = int(shown[0]) if shown else int(p._page)
        path = str(p._path)
        if path != self._seen_path:
            self._seen_path = path
            ra._reading_page = -1             # 다른 파일 — 같은 쪽 번호여도 다시 읽는다
            ra.on_page_changed(first)
            return
        rp = getattr(ra, "_reading_page", -1)
        if rp is None or rp < 0 or rp in shown:
            return                            # 반쪽만 바뀜·같은 펼침 — 그대로 읽는다
        ra.on_page_changed(first)

    def close(self) -> None:
        """발표 창이 닫힌다 — 읽기를 멈추고 대상을 본화면으로, 단추 신호를 끊는다."""
        ra = self.ra
        if getattr(ra, "_view", None) is self:
            if ra.is_active():
                ra.stop()
            ra.set_target(None, 0)
        self._release()
        self.p._read_shown_cb = None
        if self.btn is not None:
            from viewer.widgets.read_aloud import detach_read_button
            detach_read_button(self.btn)


def attach(mw, pres):
    """발표 띠에 읽기 단추를 붙이고 대상을 만든다(사진 슬라이드쇼는 없음). 대상을 돌려준다."""
    ra = getattr(mw, "read_aloud", None)
    if ra is None or getattr(pres, "_photo", False):
        return None
    from viewer.widgets.read_aloud import make_read_button
    t = PresReadTarget(pres, ra)
    btn = make_read_button(ra, pres._topbar)
    btn.setObjectName("pres_read")
    try:
        btn.clicked.disconnect()              # 기본 controller.toggle — 발표 창을 대상으로 바꿔 읽는다
    except TypeError:
        pass
    btn.clicked.connect(lambda _=False: t.toggle())
    t.btn = btn
    pres.set_read_button(btn)
    ra.stateChanged.connect(t._on_state)      # make_read_button 의 on_state 뒤 — 발표 창이 읽을 때만 ■
    btn._ra_links.append((ra.stateChanged, t._on_state))
    t._on_state()
    pres._read_shown_cb = t._on_shown
    pres.closed.connect(lambda _pg: t.close())
    pres._read_target = t
    return t
