"""본문 읽어주기(Read Aloud) — 메인 뷰어 페이지 내용을 음성으로, 자동 페이지 진행.
머리말/꼬리말·표·수식·그림(텍스트 적은 줄) 생략. 범위·성우·빠르기·반복 옵션.
260603 사용자 요청.
"""
from __future__ import annotations

import re
from viewer.i18n import tr, tr_noop          # 261008: 화면 문구(다국어 SOT §6)
from typing import Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal, Qt
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QToolButton, QMenu

_HANGUL = re.compile(r"[가-힣]")
_LETTER = re.compile(r"[가-힣A-Za-z]")
_SENT = re.compile(r"(?<=[.!?。])\s+|\n+|(?<=다\.)\s*|(?<=요\.)\s*")
RATES = [(tr_noop("느림"), -4), (tr_noop("보통"), 0), (tr_noop("빠름"), 4), (tr_noop("매우 빠름"), 8)]


def clean_lines_for_reading(text: str) -> list[str]:
    """읽을 수 있는 줄만 추출 — 표/수식/페이지번호/머리말 류(글자 비율 낮은 줄) 제외."""
    out = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if len(s) < 3:
            continue
        if s.isdigit():                       # 페이지 번호
            continue
        non_space = re.sub(r"\s", "", s)
        if not non_space:
            continue
        letters = len(_LETTER.findall(non_space))
        if letters / len(non_space) < 0.55:   # 표·수식·기호 위주 줄
            continue
        out.append(s)
    return out


def sentences_of(text: str) -> list[str]:
    lines = clean_lines_for_reading(text)
    joined = " ".join(lines)
    sents = [s.strip() for s in _SENT.split(joined) if s and s.strip()]
    # 너무 짧은 조각 병합
    merged: list[str] = []
    for s in sents:
        if merged and len(s) < 6:
            merged[-1] += " " + s
        else:
            merged.append(s)
    return merged



LINK_RETRY_S = 3.0      # 261210-9: 텍스트 창이 그 쪽 줄을 뽑는 동안 읽는 자리 연계를 다시 해 보는 시간(초)
_SENT_END_RE = re.compile(r'[.?!。？！]"?\s*$')
# 261211-13(SOT §1.7 '★ 머리 기호로 시작하는 줄은 새 단위'): 이 꼴로 시작하는 줄 앞에서는 이어 오던 줄을 끊는다 —
#   마침표 없는 제목·머리 줄이 다음 문장과 한 단위(약 300자)가 되어 자연 음성이 낱말을 삼켰다('공시체 밀도' 20회 중 18 → 떼면 20)

def _both_units(orig: str, trans: str, rects) -> list:
    """261211-90(영상·음성 SOT §1.12 '원문+번역문'): 한 줄의 읽을 단위 — 원문 문장들 → 그 번역 문장들(읽기 저장 창 §1.17 과 같은 규칙:
    번역이 없거나 원문과 같으면 원문만). 단위 = (글, 자리, 문단 끝, 'orig'·'tr'), 문단 끝은 그 줄의 마지막 문장."""
    t = (orig or "").strip()
    o = (trans or "").strip()
    out = [(x, rects, False, "orig") for x in (sentences_of(t) or ([t] if t else []))]
    if o and o != t:
        out += [(x, rects, False, "tr") for x in (sentences_of(o) or [o])]
    if out:
        out[-1] = out[-1][:2] + (True,) + out[-1][3:]
    return out

def _row_head_re():
    from viewer.study.tts_text import HEAD_MARKS
    marks = re.escape(HEAD_MARKS.replace("·", ""))
    return re.compile(r"^\s*(?:[" + marks + r"\u2580-\u259F<〈《【\u2460-\u2473]|\(?\d{1,2}\)\s|\d{1,2}\.\s|[가-하]\.\s|[-–—]\s"
                      r"|제\s?\d+\s?[장절편조](?![가-힣]))")


_ROW_HEAD_RE = _row_head_re()
_OMIT_ROW_RE = re.compile(r"^\[표 \d+열 × \d+행\]$")   # 261211-3: text_extract2.TABLE_OMIT_FMT 꼴 — 읽지 않는 표시 줄
# 261211-35(SOT §1.7, 응답성 SOT §4.4): 텍스트 창이 보이지 않는 쪽의 줄 뽑기(`panel_rows`)는 배경 일꾼 — 무거운 쪽 실측 최대 15.3초
ROWS_CACHE_MAX = 4          # 뽑아 둔 쪽 줄 보관 — 지금 쪽 + 미리 받은 다음 쪽 + 되돌아갈 앞 쪽 몇
ROWS_WAIT = object()        # `_page_units(sync=False)` — 줄을 일꾼이 뽑는 중
_ROWS_KEEP: list = []       # 일꾼 참조(끝나면 run_in_thread 가 뺀다)
# 261211-90(SOT §1.12 '원문+번역문'): 읽을 글 — 값은 한글 키(설정 read_aloud.source), 표시만 tr(). 이름은 읽기 저장 창(§1.17)과 같다
READ_SOURCES = (tr_noop("원문"), tr_noop("번역문"), tr_noop("원문+번역문"))
SRC_BOTH = READ_SOURCES[2]


class ReadAloud(QObject):
    """본문 읽기 상태 머신. mw 에서 main_view·study store·tts 접근."""
    stateChanged = pyqtSignal(bool)
    # 261108-26(SOT §1.5): 재생 구간이 바뀌면(메뉴·설정 복원·다른 창 단추) 모든 읽기 단추 글자·체크가 따라온다
    modeChanged = pyqtSignal(str)
    # 261205-45(SOT §1.12): 읽을 글(원문·번역문)이 바뀌면 모든 읽기 단추 메뉴 체크가 따라온다
    sourceChanged = pyqtSignal(str)
    TR_WAIT_STALL_S = 30.0       # 번역문 기다림 — 이만큼 줄도 번역도 오지 않으면 원문으로(§1.12)

    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self._view = None           # 260606-11: 읽기 대상 메인뷰(2분할 창별). 없으면 활성창
        self._pane = 0
        self._mode = "전체"         # 1회/연속(현재페이지) · 전체/전체연속(현재→끝) — `mode` 속성으로만 바꾼다
        self.repeat = False
        self.rate = 0
        self.voice_name = None      # 성우(빈값=언어 자동). 본화면·단어장 공유
        self._active = False
        self._pages: list[int] = []
        self._pi = 0
        # 261109-6(SOT §1.11 '아직 OCR 이 안 된 쪽'): [OCR 하고 읽기] 뒤 결과가 아직 없는 쪽 · 지금 기다리는 쪽
        self._ocr_wait: set = set()
        self._ocr_waiting = None
        self._sents: list[str] = []
        self._si = 0
        # 261205-76(발표 SOT §6.8 '시작 자리'): 누른 뒤·넘긴 뒤 첫 쪽은 읽기 대상이 고른 문장부터(`read_start_ok`)
        self._start_pick = False
        self._owords: list = []      # 현재 페이지 ocr_word (읽기순서, bbox)
        self._owptr = 0              # 카라오케 매칭 포인터
        self._oscale = 1.0
        self._last_span = None
        self._spk_started = 0.0       # 260618-26: 현재 문장 발화 시작 시각
        self._cur_min_dur = 0.0       # 260618-26: 현재 문장 최소 보장 발화시간
        # 260618-29: 읽는 중 사용자가 페이지를 바꾸면 그 페이지부터 다시 읽기.
        #   _reading_page=리더가 현재 읽는 페이지(리더 자신의 페이지 넘김과 사용자 이동 구분).
        self._reading_page = -1
        self._srects: list = []      # 260911: 문장마다의 자리(텍스트 창과 같은 범위)
        self._para_end: list = []    # 261108-25(SOT §1.8 의 1): 문장마다 '그 줄 묶음(문단)의 끝인가'
        self._pause_until = 0.0      # 261108-25: 문장이 끝난 뒤 다음 문장까지 쉬는 끝 시각
        self._home_page = None       # 260911: 읽기를 시작한 쪽(끝나면 여기로)
        self._pending_restart_page = None
        # 261210-9(SOT §1.3 '고른 곳부터'·'읽는 자리 연계'): ▶ 를 누를 때 고른 낱말·문장 — (쪽, 가운데 점, 뒤따르는 낱말들)
        self._sel_start = None
        self._start_off = None       # (문장 번호, 글자 자리) — 첫 문장을 그 자리부터
        self._link_want = None       # 텍스트 창 줄을 아직 못 맞춘 문장(쪽을 뽑는 중) — `_tick` 이 다시
        # 261205-45(SOT §1.12): 읽을 글 — '원문'·'번역문'(`source` 속성으로만 바꾼다, 설정 read_aloud.source)
        self._source = "원문"
        self._page_src = "원문"      # 지금 쪽을 실제로 무엇으로 읽나(번역문을 못 쓰면 원문)
        self._tr_wait = None         # 번역문 기다림 {page, key, t} — 번역창이 앞에서부터 채우는 만큼 읽는다
        self._tr_starved = False     # 읽을 다음 문장이 아직 번역되지 않아 기다리는 중
        self._sside: list = []       # 261211-90: 문장마다 'orig'·'tr'('원문+번역문' 일 때만, 아니면 비움 — 지금 읽는 줄 표시 칸)
        self._restart_timer = QTimer(self)
        self._restart_timer.setSingleShot(True)
        self._restart_timer.setInterval(250)      # 빠른 연속 이동은 멈춘 뒤 1회만 재시작
        self._restart_timer.timeout.connect(self._do_restart)
        self._timer = QTimer(self)
        self._timer.setInterval(120)     # 카라오케 추종 위해 빠르게 폴링
        self._timer.timeout.connect(self._tick)

    @property
    def _v(self):
        """현재 읽기 대상 뷰(설정됐으면 그 창, 아니면 활성 창).
        260618-7: 과거 else 분기가 self._v 자기참조로 무한재귀였음 → 활성 메인뷰 반환으로 수정."""
        if self._view is not None:
            return self._view
        return self.mw.main_view

    def set_target(self, view, pane: int = 0):
        self._view = view
        self._pane = int(pane)

    # --- 엔진 (261108-28, 영상·음성 SOT §1.10) ---
    def _tts(self):
        """지금 읽기 엔진 — 읽는 중에는 시작할 때 고른 것(자연 음성 / SAPI), 아니면 설정대로 고른다."""
        eng = getattr(self, "_eng", None)
        if self._active and eng is not None:
            return eng
        from viewer.study import tts_engine
        return tts_engine.reader_for(self.mw)

    def check_rec_engine(self) -> None:
        """261210-10(영상·음성 SOT §2.1 ⑧): 녹화는 앱이 만든 자연 음성 소리만 직접 섞는다 — Windows 기본 음성(SAPI)으로
        읽는 중이면 그 소리는 녹화에 들어가지 않는다고 한 녹화에 한 번 알린다(상태 줄, 발표 중이면 발표 창 위 풍선)."""
        from viewer import voice_tap
        eng = getattr(self, "_eng", None)
        if not self._active and eng is None:
            return
        if eng is None or callable(getattr(eng, "warm_up", None)):
            return                          # 자연 음성 — 녹화에 섞인다
        if not voice_tap.note_sapi_once():
            return
        msg = tr("Windows 기본 음성으로 읽는 소리는 녹화에 들어가지 않습니다 — 읽기 소리를 녹화하려면 자연 음성을 고르세요.")
        try:
            self.mw.status.showMessage(msg, 8000)
            pr = getattr(self.mw, "_present", None)
            if pr is not None and pr.isVisible():
                from PyQt6.QtWidgets import QToolTip
                from PyQt6.QtCore import QPoint
                QToolTip.showText(pr.mapToGlobal(QPoint(pr.width() // 3, pr.height() // 2)), msg, pr, pr.rect(), 6000)
        except Exception:
            pass

    def _engines(self):
        """빠르기·멈춤은 SAPI 와 (만들어 둔) 자연 음성 둘 다에."""
        out = [self.mw._study_get_tts()]
        nr = getattr(self.mw, "_neural_reader", None)
        if nr is not None:
            out.append(nr)
        return out

    # --- 옵션 ---
    def set_rate(self, r: int):
        self.rate = r
        for e in self._engines():
            e.set_rate(r)

    def set_voice(self, name: Optional[str]):
        self.voice_name = name or None
        self.mw._study_get_tts().set_voice_name(name)

    @property
    def mode(self) -> str:
        return self._mode

    @mode.setter
    def mode(self, v: str) -> None:
        """261108-26(사용자 보고 "'전체' 는 전체 페이지를 읽는 건데, 현재 페이지만 읽고 마쳐"):
        설정 복원(`_restore_settings`)은 단추를 만든 **뒤에** 저장된 구간을 넣는다. 종전에는 값만 바뀌고
        단추 글자·메뉴 체크는 만들 때의 기본값('전체')에 남아, 단추엔 '전체' 가 보이는데 '1회' 로 읽었다.
        이제 값이 바뀌면 `modeChanged` 로 모든 단추가 따라온다."""
        v = str(v or "전체")
        changed = (v != getattr(self, "_mode", None))
        self._mode = v
        if changed:
            self.modeChanged.emit(v)

    @property
    def source(self) -> str:
        return self._source

    @source.setter
    def source(self, v: str) -> None:
        """261205-45(SOT §1.12): 읽을 글 '원문'·'번역문'·'원문+번역문'(261211-90). 모르는 값은 원문. 읽는 중에 바뀌면 읽던 쪽 처음부터 새 글로."""
        v = str(v or "")
        v = v if v in READ_SOURCES else "원문"
        changed = (v != self._source)
        self._source = v
        if changed:
            self.sourceChanged.emit(v)
            if self._active and self._reading_page >= 0:
                self._restart_at_page(self._reading_page)

    def is_active(self) -> bool:
        return self._active

    def _pick_start(self, page: int, final: bool) -> None:
        """261205-76(발표 SOT §6.8 '시작 자리'): 누른 뒤·넘긴 뒤 첫 쪽 — 읽기 대상이 `read_start_ok(쪽, 자리들)` 을
        내주면 그것이 참인 첫 문장부터(발표 상하 2분할 아래 반쪽). 본화면처럼 없으면 쪽 처음 그대로.
        번역문은 줄이 차례로 오므로 찾을 때까지 기다린다 — 다 모았는데(`final`) 없으면 쪽 처음부터."""
        if not self._start_pick:
            return
        # 261211-1(SOT §1.3 '고른 곳부터'): 번역문은 원문 낱말로 맞출 수 없다 — 고른 줄의 자리(가운데 점)가 든 첫 문장부터.
        #   그 줄이 아직 번역되지 않았으면 기다리고, 다 모았는데 없으면 고른 것을 버리고 종전 규칙대로.
        hint = self._sel_start
        if not (self._page_src == "번역문" and hint and hint[0] == page):
            hint = None
        if hint is not None:
            cx, cy = hint[1]
            ok = None
        else:
            ok = getattr(self._v, "read_start_ok", None)
            if not callable(ok):
                self._start_pick = False
                return
        i = self._si
        while i < len(self._sents):
            rcs = self._srects[i] if i < len(self._srects) else None
            if hint is not None:
                hit = self._rects_hold(rcs, cx, cy)
            else:
                try:
                    hit = (not rcs) or bool(ok(page, rcs))
                except Exception:
                    hit = True
            if hit:
                self._si = i
                self._start_pick = False
                if hint is not None:
                    self._sel_start = None
                return
            i += 1
        self._si = i
        if final:
            self._si = 0
            if hint is not None:
                self._sel_start = None
                self._pick_start(page, final)    # 고른 줄이 없다 — 종전 규칙(발표 아래 반쪽 등)으로 다시
                return
            self._start_pick = False

    def _jump_by_rects(self, px: float, py: float) -> bool:
        """261205-45(SOT §1.12 '찍은 곳부터'): 번역문은 낱말 글자로 맞출 수 없다 — 찍은 점이 든(없으면 가장 가까운) 줄 자리의 첫 문장."""
        best, bestd = None, 1e18
        for si, rcs in enumerate(self._srects):
            for r in rcs or ():
                x0, y0, x1, y1 = r
                dx = max(x0 - px, 0.0, px - x1)
                dy = max(y0 - py, 0.0, py - y1)
                d = dx * dx + dy * dy
                if d < bestd:
                    best, bestd = si, d
        if best is None:
            return False
        try:
            self._tts().stop()
        except Exception:
            pass
        self._tr_starved = False
        self._si = best
        self._speak_cur()
        return True

    def jump_to_point(self, px: float, py: float) -> bool:
        """현재 페이지에서 (px,py) PDF point 가 속한 문장부터 다시 읽기. 읽는 중에만."""
        if self._active and self._page_src == "번역문":
            return self._jump_by_rects(px, py)
        if not self._active or not self._owords:
            return False
        s = self._oscale
        # 261108-29(SOT §1.9): 찍은 점이 **상자 안**인 낱말이 먼저, 없으면 상자까지 가장 가까운 낱말.
        #   종전에는 상자 **가운데**까지의 거리라, 한글 OCR 처럼 글자 하나짜리 작은 상자가 촘촘하면
        #   옆 줄의 긴 낱말보다 멀게 재어지기도 했다. 읽는 문장에 맞춘 낱말(`_wsent`)만 고른다.
        wsent = getattr(self, "_wsent", None) or [None] * len(self._owords)
        target, bestd = None, 1e18
        for j, w in enumerate(self._owords):
            if j >= len(wsent) or wsent[j] is None:
                continue
            x0, y0, x1, y1 = w["x0"] * s, w["y0"] * s, w["x1"] * s, w["y1"] * s
            dx = max(x0 - px, 0.0, px - x1)
            dy = max(y0 - py, 0.0, py - y1)
            d = dx * dx + dy * dy
            if d < bestd:
                bestd, target = d, wsent[j]
        if target is None:                # 어느 낱말도 읽는 글에 맞지 않았다
            return False
        self.mw._study_get_tts().stop()
        self._si = target
        self._speak_cur()
        return True

    # --- 제어 ---
    def toggle(self):
        self.stop() if self._active else self.start()

    # --- 261109-6(SOT §1.11): OCR 이 아직 안 된 쪽은 건너뛰지 않고 기다린다 ---
    def wait_for_ocr(self, pages) -> None:
        """[OCR 하고 읽기] 로 시작한 읽기 — `pages` 는 OCR 결과가 아직 오지 않은 쪽들."""
        self._ocr_wait = {int(p) for p in (pages or ())}

    def ocr_page_ready(self, page: int) -> None:
        """그 쪽 OCR 결과가 왔다 — 그 쪽에서 기다리던 중이면 이제 읽는다."""
        self._ocr_wait.discard(int(page))
        self._resume_ocr_wait()

    def ocr_wait_end(self) -> None:
        """OCR 이 끝났다(또는 중단·실패) — 기다림을 모두 풀고 남은 쪽은 있는 글로 읽는다."""
        self._ocr_wait = set()
        self._resume_ocr_wait()

    def _resume_ocr_wait(self) -> None:
        w = self._ocr_waiting
        if w is None or w in self._ocr_wait:
            return
        self._ocr_waiting = None
        if self._active and self._pages and self._pages[self._pi] == w:
            self._load_page()

    def start(self):
        self._eng = None
        self._ocr_wait = set()
        self._ocr_waiting = None
        self._rows_waiting = None
        self._rcache().clear()             # 261211-35: 지난 읽기에 뽑아 둔 줄은 버린다(그새 파일을 고쳐 저장했을 수 있다)
        tts = self._tts()
        if not tts.available():
            self.mw.status.showMessage(tr("음성(SAPI)을 사용할 수 없습니다."), 3000)
            return
        mv = self._v
        if mv.current_file() is None:
            self.mw.status.showMessage(tr("먼저 PDF 를 여세요."), 3000)
            return
        start_page = mv.current_page()
        total = self._page_count()
        self.repeat = self.mode in ("연속", "전체연속")
        # 260911(사용자 지시): 다 읽고 나면 **누른 자리로 돌려놓는다**(SOT §1.5).
        self._home_page = start_page
        self._pages, self._pi = self._page_plan(start_page)
        tts.set_rate(self.rate)
        self._eng = tts                    # 261108-28: 읽는 동안 이 엔진으로(설정을 바꿔도 다음 읽기부터)
        self.check_rec_engine()            # 261210-10: 녹화 중 SAPI 면 '녹화에 안 들어감' 알림(한 녹화에 한 번)
        warm = getattr(tts, "warm_up", None)
        if callable(warm):
            warm()                         # 자연 음성 — 모델을 배경에서 미리 싣는다(첫 소리 줄이기)
        self._active = True
        self.stateChanged.emit(True)
        # 읽기 중에는 '본문강조'(단어장 밑줄, 261103-4)를 끄고 카라오케(읽는 단어)만 표시
        try:
            self._v.clear_word_highlights()
            self.mw._clear_vocab_marks()
        except Exception:
            pass
        self._start_pick = True
        self._sel_start = self._selection_hint(start_page)
        self._load_page()
        self._timer.start()

    def stop(self):
        self._active = False
        self._timer.stop()
        self._restart_timer.stop()        # 260618-29
        self._pending_restart_page = None
        self._reading_page = -1
        self._start_pick = False
        self._sel_start = None               # 261210-9
        self._start_off = None
        self._link_want = None
        self._ocr_wait = set()               # 261109-6: ■ 면 OCR 기다림도 버린다
        self._ocr_waiting = None
        self._rows_waiting = None            # 261211-35: 줄 기다림도(도는 일꾼의 결과는 보관만 — 다음 읽기가 쓴다)
        self._rows_pending = None
        self._tr_wait = None                 # 261205-45: 번역 기다림도
        self._tr_starved = False
        self._sside = []
        self._set_read_side("")              # 261211-90: 현재 줄 표시를 둘 다 칠하는 보통 꼴로
        for e in self._engines():          # 261108-28: SAPI·자연 음성 둘 다 멈춘다(대기열 버리기)
            try:
                e.stop()
            except Exception:
                pass
        self.stateChanged.emit(False)
        # 카라오케 강조 제거 + (옵션이면) 본문강조 복원
        try:
            self._v.clear_word_highlights()
            if self.mw._vocab_marks_on():        # 261103-4: 단어장 창이 보일 때만 밑줄 복원
                # 261205-79(점검 261205-75 L27): 단어장 창·밑줄은 본화면 것 — 읽기 대상(발표 창)의 쪽이 아니라 본화면 쪽으로
                self.mw._refresh_study_panel(self.mw.main_view.current_page())
        except Exception:
            pass

    # --- 내부 ---
    def _page_count(self) -> int:
        try:
            return self._v._doc.page_count
        except Exception:
            return 1

    def _page_plan(self, start: int):
        """모드에 맞는 (읽을 쪽 목록, 시작 자리) (영상·음성 SOT §1.5).

        | 모드 | 첫 바퀴 | 끝나면 |
        | --- | --- | --- |
        | 1회 | 지금 쪽 | 멈춘다 |
        | 연속 | 지금 쪽 | 그 쪽을 다시 |
        | 전체 | 지금 쪽 ~ 마지막 쪽 | 멈추고 시작한 쪽으로 |
        | 전체연속 | 지금 쪽 ~ 마지막 쪽 | 1쪽 ~ 끝을 되풀이(`_wrap_pages`) |

        260911(사용자 지시로 확정): 전체·전체연속의 **첫 바퀴는 지금 쪽부터 끝까지**다.
        누르자마자 1쪽으로 뛰지 않게 — 보던 자리에서 이어 읽는 것이 자연스럽다.
        **전체연속은 한 바퀴를 돈 뒤부터 1쪽~끝을 되풀이**한다(`_wrap_pages`).
        """
        total = max(1, self._page_count())
        start = max(0, min(int(start), total - 1))
        if self.mode in ("전체", "전체연속"):
            return list(range(start, total)), 0
        return [start], 0

    def _wrap_pages(self) -> list:
        """되풀이 두 바퀴째부터의 쪽 목록 (영상·음성 SOT §1.5).

        전체연속은 '지금 쪽~끝' 을 한 번 읽은 뒤에는 **1쪽부터** 되풀이한다 —
        그러지 않으면 시작 쪽 앞은 영영 안 읽힌다. 연속(한 쪽 반복)은 목록이
        한 쪽뿐이라 그대로다.
        """
        if self.mode == "전체연속":
            return list(range(max(1, self._page_count())))
        return list(self._pages)

    def _load_page(self):
        if not self._pages:
            self.stop(); return
        page = self._pages[self._pi]
        self._reading_page = page       # 260618-29: 리더가 읽는 페이지(사용자 이동 구분용)
        self._tr_wait = None
        self._tr_starved = False
        self._page_src = "원문"
        self._sside = []
        self._v.go_to_page(page)        # 읽는 페이지로 화면 자동 이동
        if page in self._ocr_wait:
            # 261109-6(SOT §1.11): 아직 OCR 결과가 없다 — 빈 쪽으로 보고 넘기지 않고 기다린다(`_tick` 은 시각만 본다)
            self._ocr_waiting = page
            self._sents, self._srects, self._para_end = [], [], []
            self._si = 0
            try:
                self.mw.status.showMessage(tr("OCR 이 끝나기를 기다리는 중: {page}쪽").format(page=page + 1), 5000)
            except Exception:
                pass
            return
        self._ocr_waiting = None
        if self._source in ("번역문", SRC_BOTH) and self._tr_begin(page):
            return                      # 261205-45(SOT §1.12): 번역창이 채우는 만큼 `_tr_poll` 이 읽는다(원문+번역문도 — 261211-90)
        # 260911(SOT §1.3): 글과 **자리**를 함께 얻는다 — 강조 범위를 텍스트 창과 맞추려면
        #   낱말이 아니라 줄의 자리가 필요하다. 자리를 못 얻으면 종전 길로 물러선다.
        units = self._page_units(page, sync=False)
        if units is ROWS_WAIT:
            # 261211-35(SOT §1.7): 창이 보이지 않는 쪽 — 일꾼이 줄을 뽑는 동안 그 쪽에서 기다린다(`_rows_arrived` 가 다시 연다)
            self._rows_waiting = page
            self._sents, self._srects, self._para_end = [], [], []
            self._si = 0
            return
        self._rows_waiting = None
        if units is not None:
            # 261211-35(점검 K2): 창 길이 빈 쪽(표만 있어 생략·머리말뿐)은 빈 채로 — 날 글자층으로 물러서지 않는다
            self._sents = [u[0] for u in units]
            self._srects = [u[1] for u in units]
            self._para_end = [bool(u[2]) if len(u) > 2 else False for u in units]
        else:
            self._sents = sentences_of(self._page_text(page))
            self._srects = []
            self._para_end = []
        self._rows_prefetch()
        self._pause_until = 0.0
        self._si = 0
        self._load_owords(page)
        self._build_spans()
        self._pick_start(page, final=True)
        self._apply_sel_start(page)
        self._speak_cur()

    def on_page_changed(self, page: int):
        """260618-29: 읽는 중 '읽기 대상 창'의 페이지가 바뀌면 호출. 리더 자신이 넘긴
        페이지면 무시, 사용자가 다른 페이지로 이동했으면 그 페이지부터 다시 읽는다.
        빠른 연속 이동은 디바운스(250ms) 후 1회만 재시작."""
        if not self._active:
            return
        if page == self._reading_page:
            return                              # 리더가 넘긴 페이지 — 무시
        self._pending_restart_page = page
        self._restart_timer.start()

    def _do_restart(self):
        if not self._active:
            return
        page = self._pending_restart_page
        self._pending_restart_page = None
        if page is None or page == self._reading_page:
            return
        self._restart_at_page(page)

    def _restart_at_page(self, page: int):
        """현재 읽기 모드·범위를 유지한 채 page 부터 다시 읽기(기존 발화 중단)."""
        try:
            self._tts().stop()
        except Exception:
            pass
        self._pages, self._pi = self._page_plan(page)
        self._start_pick = True
        self._load_page()

    def _load_owords(self, page: int):
        """현재 페이지 단어 좌표(읽기순서) 로드 — 카라오케 하이라이트용."""
        self._owords, self._owptr, self._oscale = [], 0, 1.0
        try:
            from viewer.study.study_store import file_key_for
            cur = self._v.current_file()
            if not cur:
                return
            store = self.mw._study_get_store()
            fk = file_key_for(cur)
            self._owords = store.get_page_words(fk, page)
            dpi = store.get_page_dpi(fk, page)
            self._oscale = (72.0 / dpi) if dpi > 0 else 1.0
            if not self._owords:
                # 260911(사용자 보고 "첫 쪽만 강조되고 둘째 쪽부터는 안 된다",
                #   영상·음성 SOT §1.6): `study.db` 에는 **OCR 한 쪽만** 낱말이 있다.
                #   [OCR 다시 읽기] 는 글자층이 멀쩡한 쪽을 건너뛰므로(텍스트 창
                #   §3.1.2), 디지털 PDF 는 그림이 섞인 쪽만 낱말이 남는다. 그 쪽만
                #   강조되고 나머지는 조용히 안 됐다.
                #   글자층이 있으면 **그 낱말 상자**를 쓰면 된다 — 좌표가 이미 pt 다.
                self._owords = self._layer_words(page)
                self._oscale = 1.0
            # 260911(SOT §3.6.9): 글을 단 차례로 읽으니 **낱말도 같은 차례**여야 한다.
            #   글은 단 차례인데 낱말이 OCR 차례면 강조가 엉뚱한 자리로 튄다.
            try:
                from viewer import text_extract2 as tx
                pg = self._v._doc.doc.load_page(int(page))
                self._owords = tx.words_in_reading_order(
                    self._owords, dpi=int(dpi or 0), page=pg)
            except Exception:
                pass
        except Exception:
            self._owords = []

    def _layer_words(self, page: int) -> list:
        """PDF 글자층의 낱말 상자 (영상·음성 SOT §1.6). 없으면 빈 목록.

        좌표는 이미 pt 라 `_oscale = 1.0` 이다. `study.db` 에 OCR 낱말이 없는 쪽
        (=글자층이 멀쩡해 OCR 을 건너뛴 쪽)의 강조는 이것으로 한다.
        """
        try:
            pg = self._v._doc.doc.load_page(int(page))
        except Exception:
            return []
        out = []
        try:
            for w in pg.get_text("words"):
                t = str(w[4] or "").strip()
                if t:
                    out.append({"surface": t, "x0": float(w[0]), "y0": float(w[1]),
                                "x1": float(w[2]), "y1": float(w[3])})
        except Exception:
            return []
        try:
            from viewer import text_extract2 as tx
            out = tx.words_in_reading_order(out, dpi=0, page=pg)
        except Exception:
            pass
        return out

    _ALIGN_MIN = 2         # 261108-29: 글자 맞춤에서 이보다 짧게 겹친 조각은 우연으로 본다

    @staticmethod
    def _norm(t: str) -> str:
        return re.sub(r"[^0-9A-Za-z가-힣]", "", (t or "").lower())

    def _build_spans(self):
        """문장(읽는 단위)마다 그 문장에 든 낱말 구간 [start, end] 와, 낱말마다 그 문장(`_wsent`).

        261108-29(사용자 보고 "성격심리책은 한글인데, 내가 찍은 곳을 제대로 찾지 못하고, 엉뚱한 곳부터
        읽어", SOT §1.9): 종전에는 **낱말이 글자까지 똑같아야** 맞췄고, 앞으로 10 낱말 안에서만 찾았다.
        한글 OCR 낱말은 글자 조각('성'·'격'·'론')이 많고, 읽는 글은 텍스트 창 글이라 띄어쓰기를
        고쳐 놓았다('성격이론의') — 첫 문장 뒤로 하나도 맞지 않아, 찍은 곳 대부분이 마지막 문장으로 갔다.
        영어는 낱말이 OCR 그대로라 맞았다. 이제 띄어쓰기·문장부호를 뺀 **글자 줄**끼리 맞춘다 —
        조각으로 갈리든 띄어쓰기가 고쳐지든 글자 차례는 같다. 낱말은 그 글자들이 가장 많이 든 문장으로."""
        from difflib import SequenceMatcher
        ow = [self._norm(x.get("surface")) for x in self._owords]
        a_chars, a_word = [], []
        for j, c in enumerate(ow):
            a_chars.append(c)
            a_word.extend([j] * len(c))
        b_chars, b_sent = [], []
        for si, sent in enumerate(self._sents):
            c = self._norm(sent)
            b_chars.append(c)
            b_sent.extend([si] * len(c))
        votes = [dict() for _ in ow]
        sm = SequenceMatcher(None, "".join(a_chars), "".join(b_chars), autojunk=False)
        for ai, bi, n in sm.get_matching_blocks():
            if n < self._ALIGN_MIN:
                continue
            for k in range(n):
                v = votes[a_word[ai + k]]
                si = b_sent[bi + k]
                v[si] = v.get(si, 0) + 1
        self._wsent = [max(v, key=v.get) if v else None for v in votes]
        first, last = {}, {}
        for j, si in enumerate(self._wsent):
            if si is None:
                continue
            first.setdefault(si, j)
            last[si] = j
        self._spans = [(first[si], last[si]) if si in first else (None, None)
                       for si in range(len(self._sents))]

    def _highlight_sentence(self, si: int):
        """현재 문장 구간 전체를 강조(읽는 위치=문장). 단어장 단어는 주황으로 구분,
        그 중 첫 단어를 단어장 상단으로."""
        # 260911(사용자 지시, SOT §1.3): 칠하는 **범위는 줄의 자리** — 텍스트 창에서
        #   그 줄에 커서를 두었을 때와 같다. 낱말 상자는 단어장 낱말을 가려내는 데만 쓴다.
        self._link_text_panel(si)                     # 261210-9: 텍스트 창·번역창 현재 줄(그 길이 본문을 칠하므로 먼저)
        self._set_read_side(self._sside[si] if 0 <= si < len(self._sside) else "")   # 261211-90: 원문 칸 ↔ 번역창
        plain, vocab = [], []
        first_vocab_lemma = None
        if 0 <= si < len(self._srects) and self._srects[si]:
            plain = [tuple(r) for r in self._srects[si] if r]
            for w, rect in self._words_in(plain):
                clean = re.sub(r"[^0-9A-Za-z가-힣]", "", (w.get("surface") or "").lower())
                lem = self._vocab_lemma(clean) if clean else None
                if lem:
                    vocab.append(rect)
                    if first_vocab_lemma is None:
                        first_vocab_lemma = lem
            if not plain:
                self._v.clear_word_highlights(); return
        else:
            if not (0 <= si < len(self._spans)) or not self._owords:
                self._v.clear_word_highlights(); return
            start, last = self._spans[si]
            if start is None or last is None or last < start:
                self._v.clear_word_highlights(); return
            s = self._oscale
            for j in range(start, min(last + 1, len(self._owords))):
                w = self._owords[j]
                rect = (w["x0"] * s, w["y0"] * s, w["x1"] * s, w["y1"] * s)
                clean = re.sub(r"[^0-9A-Za-z가-힣]", "", (w.get("surface") or "").lower())
                lem = self._vocab_lemma(clean) if clean else None
                if lem:
                    vocab.append(rect)
                    if first_vocab_lemma is None:
                        first_vocab_lemma = lem
                else:
                    plain.append(rect)
        self._v.highlight_word_groups(
            [(plain, "read"), (vocab, "read_vocab")], scroll=True)
        if first_vocab_lemma:
            try:
                self.mw.study_panel.select_lemma(first_vocab_lemma, to_top=True)
            except Exception:
                pass

    def _words_in(self, rects) -> list:
        """그 자리들 안에 든 낱말 [(낱말, 사각형)] (SOT §1.3).

        단어장 낱말만 주황으로 구분하려면 어느 낱말이 그 줄에 있는지 알아야 한다.
        """
        out = []
        sc = self._oscale
        for w in (self._owords or []):
            try:
                r = (w["x0"] * sc, w["y0"] * sc, w["x1"] * sc, w["y1"] * sc)
            except Exception:
                continue
            cx, cy = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
            for q in rects:
                if q[0] <= cx <= q[2] and q[1] <= cy <= q[3]:
                    out.append((w, r))
                    break
        return out

    def _vocab_lemma(self, clean: str):
        """현재 표시(난이도 필터 반영) 단어장에 있으면 그 표제어, 없으면 None."""
        try:
            lemset = self.mw.study_panel.shown_lemma_set()
            if not lemset:
                return None
            if clean in lemset:
                return clean
            from viewer.study.vocab import lemma_en
            le = lemma_en(clean)
            return le if le in lemset else None
        except Exception:
            return None

    def _estimate_dur(self, s: str) -> float:
        """260618-26: 문장 발화 추정 시간(초). 엔진이 발화상태를 보고하지 않는 환경에서
        문장이 다 읽히기 전에 다음 문장으로 넘어가(PURGE) '무음'이 되는 것을 막는 하한."""
        n = max(1, len(s.strip()))
        cps = 7.0 if _HANGUL.search(s) else 12.0       # 초당 글자수(대략)
        cps *= max(0.4, 1.0 + (self.rate * 0.06))      # 빠르기 반영
        return max(0.5, n / cps)

    def _speak_cur(self):
        self._pause_until = 0.0                         # 261108-25: 자리를 옮겨 읽을 때 남은 쉼은 버린다
        if 0 <= self._si < len(self._sents):
            import time
            s = self._sents[self._si]
            so = self._start_off
            self._start_off = None
            if so is not None and so[0] == self._si and 0 < so[1] < len(s):
                s = s[so[1]:]                           # 261210-9: 고른 낱말의 처음부터(SOT §1.3 '고른 곳부터')
            self._highlight_sentence(self._si)         # 읽는 '문장' 전체 강조
            lang = "kor" if _HANGUL.search(s) else "eng"
            self._spk_started = time.time()            # 260618-26: 발화 시작 시각
            self._cur_min_dur = self._estimate_dur(s)  # 260618-26: 최소 보장 시간
            # 260618-25: speak() 실패(False)는 종전엔 무시되어 '무음'으로만 보였음 →
            #   사용자에게 원인을 알려 진단 가능하게 함(엔진은 재초기화 후 재시도까지 수행).
            # 261108-25(SOT §1.8): 표시 글은 그대로, 읽는 글(숫자·단위 풀기·한영 조각)은 엔진 쪽 한 길
            tts = self._tts()
            sr = getattr(tts, "speak_reading", None)
            ok = sr(s) if callable(sr) else tts.speak(s, lang)
            if not ok and tts is not self.mw._study_get_tts():
                # 261108-28(SOT §1.10): 자연 음성이 안 되면 SAPI 로 — 읽기는 멈추지 않는다
                tts = self._fallback_to_sapi()
                sr = getattr(tts, "speak_reading", None)
                ok = sr(s) if callable(sr) else tts.speak(s, lang)
            pf = getattr(tts, "prefetch", None)
            if ok and callable(pf):
                from viewer.study.neural_tts import PREFETCH
                pf(self._sents[self._si + 1:self._si + 1 + PREFETCH])   # 다음 문장 미리 합성
            if not ok:
                try:
                    self.mw.status.showMessage(
                        tr("음성 출력에 실패했습니다(SAPI 음성 확인). 다시 시도해 주세요."), 4000)
                except Exception:
                    pass

    def _fallback_to_sapi(self):
        """261108-28(SOT §1.10): 자연 음성 → SAPI. 이번 읽기의 남은 문장은 SAPI 가 읽는다."""
        self._eng = self.mw._study_get_tts()
        try:
            self._eng.set_rate(self.rate)
            self.mw.status.showMessage(tr("자연 음성을 쓸 수 없어 Windows 기본 음성으로 읽습니다."), 5000)
        except Exception:
            pass
        self.check_rec_engine()            # 261211-8(SOT §2.1 ⑨): 녹화 중이면 SAPI 소리는 녹화에 안 들어간다고 알림
        return self._eng

    def _tick(self):
        if not self._active:
            self._timer.stop(); return
        if self._ocr_waiting is not None:
            return                                      # 261109-6: 그 쪽 OCR 결과를 기다리는 중
        if self._rows_waiting is not None:
            return                                      # 261211-35: 그 쪽 줄을 일꾼이 뽑는 중
        if self._tr_wait is not None:
            self._tr_poll()                             # 261205-45(SOT §1.12): 번역창이 더 채웠나(시각·글 비교뿐)
        if self._tr_starved:
            return                                      # 다음 문장의 번역을 기다리는 중
        if self._link_want is not None and self._link_want == self._si:
            import time as _lt
            if _lt.time() - getattr(self, "_link_t0", 0.0) < LINK_RETRY_S:
                self._highlight_sentence(self._si)          # 261210-9: 텍스트 창이 이제 그 쪽 줄을 갖췄나(맞추면 본문도 다시 칠한다)
        tts = self._tts()
        if getattr(tts, "_failed", False) and tts is not self.mw._study_get_tts():
            # 261108-28: 합성이 배경에서 실패했다 — 그 문장부터 SAPI 로 다시(건너뛰지 않는다)
            self._fallback_to_sapi()
            self._speak_cur()
            return
        if tts.is_speaking():
            return                                      # 문장 단위 강조라 폴링 중 갱신 불필요
        # 260618-26: 엔진이 'speaking' 을 한 번도 보고하지 않은 경우(상태 보고 불가 환경)
        #   추정 발화시간이 지나기 전에는 넘어가지 않음 → 문장이 끊겨 무음되는 것 방지.
        #   (정상 환경은 saw_speaking()=True 라 즉시 다음 문장으로 진행 — 지연 없음.)
        try:
            if not tts.saw_speaking():
                import time
                if (time.time() - getattr(self, "_spk_started", 0.0)
                        ) < getattr(self, "_cur_min_dur", 0.0):
                    return
        except Exception:
            pass
        # 261108-25(SOT §1.8 의 1): 문장 사이 쉼 — 문단(줄 묶음) 끝이면 더 길게. 타이머가 120ms 마다 오므로
        #   기다림은 시각 비교뿐(메인 스레드를 막지 않는다, 응답성 SOT §4.8).
        import time as _t
        if self._pause_until <= 0.0:
            from viewer.study.tts_text import SENT_PAUSE_MS, PARA_PAUSE_MS
            pe = 0 <= self._si < len(self._para_end) and self._para_end[self._si]
            self._pause_until = _t.time() + (PARA_PAUSE_MS if pe else SENT_PAUSE_MS) / 1000.0
            return
        if _t.time() < self._pause_until:
            return
        self._pause_until = 0.0
        # 현재 문장 끝 → 다음
        self._si += 1
        if self._si < len(self._sents):
            self._speak_cur()
            return
        if self._tr_wait is not None:
            self._tr_starved = True                     # 261205-45: 이 쪽 번역이 더 올 때까지(쪽 끝이 아니다)
            return
        # 페이지 끝 → 다음 페이지
        self._pi += 1
        if self._pi < len(self._pages):
            self.mw.status.showMessage(
                tr('읽는 중: {pages} 페이지').format(pages=self._pages[self._pi] + 1), 2000)
            self._load_page()
        elif self.repeat:
            # 260911(SOT §1.5): 전체연속은 한 바퀴 뒤부터 **1쪽~끝**을 되풀이한다.
            #   연속은 목록이 한 쪽뿐이라 그대로 그 쪽을 되풀이한다.
            self._pages = self._wrap_pages()
            self._pi = 0
            self._load_page()
        else:
            # 260911(사용자 지시, SOT §1.5): 다 읽었으면 멈추고 **시작한 쪽으로**
            #   돌아간다. '전체' 는 1쪽부터 읽으므로, 끝내고 그대로 두면 사용자가
            #   보던 자리를 잃는다.
            self.mw.status.showMessage(tr("읽기 완료"), 3000)
            home = getattr(self, "_home_page", None)
            self.stop()
            if home is not None:
                try:
                    if self._v.current_page() != int(home):
                        self._v.go_to_page(int(home))
                except Exception:
                    pass

    # --- 261205-45(SOT §1.12): 번역문으로 읽기 — 번역창(텍스트 창 SOT §11)이 채우는 글을 그대로 ---
    def _same_file(self, path) -> bool:
        import os
        cur = self._v.current_file()
        if not cur or not path:
            return False
        return os.path.normcase(os.path.abspath(str(cur))) == os.path.normcase(os.path.abspath(str(path)))

    def _tr_src(self):
        """번역문 출처 — 읽기 대상이 내주면 그것(발표 우측 패널, 발표 SOT §6.8 · 261205-73), 본화면 왼쪽 창이면 텍스트 창.
        출처는 `page()`·`_path`·`_rows`·`tr_pane` 를 가진다. 없으면 None(원문으로 읽는다)."""
        f = getattr(self._v, "read_tr_source", None)
        if callable(f):
            return f()
        if self._v is getattr(self.mw, "main_view", None):
            return getattr(self.mw, "text_panel", None)
        return None

    def _tr_show(self, tp, page: int = 0) -> None:
        """오른쪽 창을 텍스트 탭으로 켜고 번역을 켠다 — 번역창은 보일 때만 번역한다(텍스트 창 SOT §11.2).
        `_vm_text` 는 2단 보기를 끄므로 쓰지 않는다(읽기가 보기 배치를 바꾸지 않게) — 서랍이면 연다.
        261205-73: 출처가 스스로 준비하면(`prepare_reading` — 발표 우측 패널) 그것만 — 본화면은 건드리지 않는다."""
        prep = getattr(tp, "prepare_reading", None)
        if callable(prep):
            prep(int(page))
            return
        mw = self.mw
        try:
            if not mw.act_toggle_search.isChecked():
                mw.act_toggle_search.setChecked(True)
            if mw.search_tabs.currentWidget() is not tp:
                mw.search_tabs.setCurrentWidget(tp)     # → _reload_text_panel
            mw._sync_right_layout()
            if getattr(mw, "_panel_in_drawer", False) and not getattr(mw, "_drawer_open", False):
                mw._toggle_drawer()
        except Exception:
            pass
        try:
            if not tp.translate_enabled():
                tp.set_translate_enabled(True)          # → 번역창 보임·줄 넘김(_tr_sync)
        except Exception:
            pass

    def _tr_begin(self, page: int) -> bool:
        """그 쪽을 번역문으로 읽기 시작 — 못 하면 False(부르는 쪽이 원문으로 읽는다)."""
        tp = self._tr_src()                    # 261205-73: 읽기 대상이 내주는 출처(발표 우측 패널) 또는 텍스트 창
        if tp is None:
            try:
                if callable(getattr(self._v, "read_tr_source", None)):
                    self.mw.status.showMessage(tr("이 창에서는 번역문을 쓸 수 없어 원문으로 읽습니다."), 5000)
                else:
                    self.mw.status.showMessage(tr("오른쪽 창 읽기는 번역문이 없어 원문으로 읽습니다."), 5000)
            except Exception:
                pass
            return False
        import time
        self._page_src = "번역문"
        self._sents, self._srects, self._para_end = [], [], []
        self._si = 0
        self._pause_until = 0.0
        self._load_owords(page)
        self._spans, self._wsent = [], []
        self._tr_wait = {"page": int(page), "key": None, "t": time.time()}
        self._tr_starved = True
        self._tr_show(tp, page)
        try:
            self.mw.status.showMessage(tr("번역을 기다리는 중: {page}쪽").format(page=page + 1), 5000)
        except Exception:
            pass
        self._tr_poll()
        return True

    def _tr_poll(self) -> None:
        """번역창이 앞에서부터 채운 줄만큼 읽을 문장을 늘린다. 번역할 수 없으면 남은 줄은 원문으로."""
        import time
        w = self._tr_wait
        if w is None:
            return
        page = w["page"]
        tp = self._tr_src()
        rows, texts, pane = None, None, None
        # 261205-79(발표 SOT §6.8 '번역문', 점검 261205-75 J1 사용자 결정 '바로 원문으로'): 출처(발표 우측 패널)가
        #   다른 쪽을 보는 동안은 번역을 기다리지 않고 읽는 쪽의 다음 줄을 원문으로 — 돌아오면 그다음 줄부터 다시 번역문
        away = getattr(tp, "away", None) if tp is not None else None
        if callable(away) and away(page):
            self._tr_poll_away(page, tp)
            return
        if tp is not None and tp.page() == page and self._same_file(getattr(tp, "_path", "")):
            rows = list(getattr(tp, "_rows", []) or [])
            texts = [str(r.get("text", "")) for r in rows]
            pane = tp.tr_pane
            if list(getattr(pane, "_rows", [])) != texts:
                texts = None                            # 번역창이 아직 이 줄들을 받지 않았다
        from viewer.widgets.translate_pane import PENDING
        ready = 0
        if texts is not None:
            for i, t in enumerate(texts):
                if t.strip() and pane.text_of(i) in ("", PENDING):
                    break
                ready = i + 1
        now = time.time()
        key = (texts is not None, ready)
        if key != w["key"]:
            w["key"], w["t"] = key, now
        why = ""
        if texts is not None and ready < len(texts):
            kind = pane.status_kind() if hasattr(pane, "status_kind") else ""
            if kind and kind != "loading":               # 261205-57: 글이 아니라 상태 값으로(다국어 SOT §5)
                why = pane.status_text()                 # 모델·엔진 없음·번역 실패 — 번역창 알림 그대로
        if not why and now - w["t"] > self.TR_WAIT_STALL_S:
            why = tr("번역이 오지 않습니다")
        if why:
            try:
                self.mw.status.showMessage(tr("번역하지 못해 원문으로 읽습니다 — {why}").format(why=why), 8000)
            except Exception:
                pass
        if texts is None:
            if not why:
                return
            units = []                                  # 줄조차 오지 않았다 — 원문(아래 `_tr_orig_rest`, 261205-82)
            self._page_src = "원문"
        else:
            n = len(texts) if why else ready
            units = []
            for i in range(w.get("done", 0), n):            # 261205-79: 이미 읽을 문장으로 만든 줄은 건너뛴다
                t = texts[i].strip()
                if not t:
                    continue
                o = pane.text_of(i) if i < ready else ""
                o = o.strip() if (o and o != PENDING and o.strip()) else ""
                r = rows[i]
                rcs = [tuple(x) for x in (r.get("rects") or ([r["rect"]] if r.get("rect") else [])) if x]
                if self._source == SRC_BOTH:
                    units += _both_units(t, o, rcs)       # 261211-90: 그 줄 원문 → 그 번역(같거나 없으면 원문만)
                    continue
                use = o or t
                ss = sentences_of(use) or [use]
                for k, s in enumerate(ss):
                    units.append((s, rcs, k == len(ss) - 1))
        if why or (texts is not None and ready >= len(texts)):
            self._tr_wait = None                         # 이 쪽은 다 모았다
        if texts is None:
            units = self._tr_orig_rest(page, tp, w)      # 261205-82: 앞에서 읽을 것으로 만든 줄 다음부터 원문
        else:
            w["done"] = max(w.get("done", 0), n)
        if units:
            new = units
            self._sents += [u[0] for u in new]
            self._srects += [u[1] for u in new]
            self._para_end += [bool(u[2]) for u in new]
            self._sside_add(new)
            if self._page_src == "번역문":               # 261205-57(SOT §1.12): 번역 글은 원문 낱말과 맞추지 않는다
                self._wsent = [None] * len(self._owords)
                self._spans = [(None, None)] * len(self._sents)
            else:
                self._build_spans()
        if self._tr_starved:
            self._pick_start(page, final=self._tr_wait is None)
            if self._start_pick:
                return                                   # 보이는 자리 줄이 아직 번역되지 않았다
            if self._si < len(self._sents):
                self._tr_starved = False
                self._speak_cur()
            elif self._tr_wait is None:
                self._tr_starved = False                 # 더 올 것이 없다 — `_tick` 이 다음 쪽으로

    def _sside_add(self, units) -> None:
        """261211-90: 늘린 문장들의 표시 칸 — '원문+번역문' 이면 단위의 넷째 값('orig'·'tr', 없으면 원문 줄 'orig')."""
        if self._source != SRC_BOTH:
            return
        self._sside += [""] * max(0, len(self._sents) - len(units) - len(self._sside))   # 앞 문장(맞춤)
        self._sside += [(u[3] if len(u) > 3 else "orig") for u in units]

    def _set_read_side(self, side: str) -> None:
        """261211-90(SOT §1.12 '지금 읽는 줄 표시'): 본화면 텍스트 창의 현재 줄 바탕을 원문 칸('orig')·번역창('tr')
        한쪽에만 — '' 는 둘 다(보통). 텍스트 창이 없거나 읽는 창이 본화면이 아니면 할 일 없음(발표 창은 패널 그대로)."""
        try:
            tp = getattr(self.mw, "text_panel", None)
            f = getattr(tp, "set_read_side", None)
            if not callable(f):
                return
            if side and self._v is not getattr(self.mw, "main_view", None):
                side = ""
            f(side)
        except Exception:
            pass

    def _tr_orig_rest(self, page: int, tp, w) -> list:
        """261205-82(점검 261205-81 L1): 번역문 쪽을 원문으로 물러설 때 남은 단위 — **읽을 것으로 만든 줄(`w['done']`) 다음부터**.
        종전에는 쪽 원문 문장 목록을 지금 문장 수(번역 문장 수)로 잘라, 번역·원문 문장 수가 다르면 빠지거나 되풀이됐다.
        줄을 모르면 — 아직 아무 줄도 읽지 않았으면 쪽 원문 전부, 읽었으면 종전처럼 문장 수로 자른다(드묾)."""
        done = int(w.get("done", 0)) if w else 0
        rows_of = getattr(tp, "rows_of", None) if tp is not None else None
        rows = rows_of(page) if (done > 0 and callable(rows_of)) else None
        if rows:
            units = []
            for r in rows[done:]:
                t = str(r.get("text", "")).strip()
                if not t:
                    continue
                rcs = r.get("rects") or ([r["rect"]] if r.get("rect") else [])
                ss = sentences_of(t) or [t]
                units += [(x, [tuple(c) for c in rcs if c], k == len(ss) - 1) for k, x in enumerate(ss)]
            if w is not None:
                w["done"] = len(rows)
            return units
        units = self._page_units(page)
        if units is None:                       # 261211-35(K2): 못 얻었을 때만 글만으로(빈 쪽은 빈 채로)
            units = [(x, [], False) for x in sentences_of(self._page_text(page))]
        return units if done == 0 else units[len(self._sents):]

    def _tr_poll_away(self, page: int, tp) -> None:
        """261205-79(발표 SOT §6.8 '번역문' J1): 출처가 다른 쪽을 보는 중 — 읽을 문장이 떨어졌을 때만 다음 한 줄을 원문으로."""
        import time
        w = self._tr_wait
        w["t"], w["key"] = time.time(), None             # 돌아온 뒤 기다림 시간을 새로 잰다
        if not w.get("away_said"):
            w["away_said"] = True
            try:
                self.mw.status.showMessage(tr("우측 패널이 다른 쪽을 보는 동안은 원문으로 읽습니다."), 5000)
            except Exception:
                pass
        if self._si < len(self._sents):
            return                                       # 아직 읽을 문장이 있다 — 줄을 미리 원문으로 바꾸지 않는다
        rows_of = getattr(tp, "rows_of", None)
        rows = rows_of(page) if callable(rows_of) else None
        if not rows:                                     # 그 쪽 줄을 모른다 — 남은 글 전부 원문(종전 물러서기와 같다)
            units = self._tr_orig_rest(page, tp, w)
            self._tr_wait = None
        else:
            units = []
            i = w.get("done", 0)
            while i < len(rows) and not units:
                t = str(rows[i].get("text", "")).strip()
                r = rows[i]
                rcs = r.get("rects") or ([r["rect"]] if r.get("rect") else [])
                ss = sentences_of(t) or ([t] if t else [])
                units = [(x, [tuple(c) for c in rcs if c], k == len(ss) - 1) for k, x in enumerate(ss)]
                i += 1
            w["done"] = i
            if i >= len(rows):
                self._tr_wait = None
        if units:
            self._sents += [u[0] for u in units]
            self._srects += [u[1] for u in units]
            self._para_end += [bool(u[2]) for u in units]
            self._sside_add(units)
            self._wsent = [None] * len(self._owords)
            self._spans = [(None, None)] * len(self._sents)
        if self._tr_starved:
            self._pick_start(page, final=self._tr_wait is None)
            if self._start_pick:
                return
            if self._si < len(self._sents):
                self._tr_starved = False
                self._speak_cur()
            elif self._tr_wait is None:
                self._tr_starved = False

    # --- 261210-9(SOT §1.3 '고른 곳부터'·'읽는 자리 연계') ---
    def _selection_hint(self, page: int):
        """▶ 를 누를 때 고른 낱말·문장·줄 (쪽, (x, y) 가운데 점, 뒤따르는 낱말들 — 없으면 []). 없으면 None — 종전대로 쪽 처음.

        261211-1(사용자 재요청 "지금도 쪽 처음부터 읽는다", SOT §1.3 '고른 곳부터'): -9 는 **끌어 고른 글자**만 봤다.
        텍스트 창이 열려 있으면 본문·텍스트 창·번역창에서 줄을 **누르기만** 해도 세 창에 같은 줄이 칠해지는데(텍스트 창 SOT §11.6),
        그것은 보지 않아 쪽 처음부터 읽었다. 차례 — 보이는 고른 글자가 먼저, 없으면 누른 줄:
          1 텍스트 창 글자 선택 → 2 번역창 글자 선택(그 줄) → 3 본문 끌어 고르기 → 4 텍스트 창 현재 줄(읽기가 남겨 둔 줄은 빼고).
        발표 창은 우측 패널에서 누른 줄(발표 SOT §6.8), 없으면 본화면에서 고른 글자(같은 파일·쪽일 때만, 누른 줄은 쓰지 않는다)."""
        import os
        mv = self._v
        try:
            cur = os.path.normcase(str(mv.current_file() or ""))
        except Exception:
            return None
        f = getattr(mv, "read_sel_hint", None)
        if callable(f):
            try:
                got = f(page)
            except Exception:
                got = None
            if got:
                return self._hint_of(page, got[0], got[1])
            main = getattr(self.mw, "main_view", None)
            try:
                if main is None or os.path.normcase(str(main.current_file() or "")) != cur or main.current_page() != page:
                    return None
            except Exception:
                return None
            return self._main_hint(main, page, cur, line_ok=False)
        return self._main_hint(mv, page, cur, line_ok=True)

    def _main_hint(self, mv, page: int, cur: str, line_ok: bool):
        """본화면 쪽 고른 것(`_selection_hint` 의 1~4). 텍스트 창은 `mv` 가 본화면 왼쪽 창일 때만."""
        import os
        tp = None
        try:
            if mv is self.mw.main_view:
                tp = self.mw._text_panel_shown()
                if tp is not None and (os.path.normcase(str(getattr(tp, "_path", "") or "")) != cur
                                       or tp.page() != page or not tp.row_count()):
                    tp = None
        except Exception:
            tp = None
        if tp is not None:
            try:
                c = tp.edit.textCursor()
                if c.hasSelection():
                    doc = tp.edit.document()
                    a = min(c.selectionStart(), c.selectionEnd())
                    blk = doc.findBlock(a)
                    i = blk.blockNumber()
                    rest = blk.text()[a - blk.position():]
                    rcs = tp.row_rects(i)
                    words = rest.split()
                    if words and rcs:
                        r = rcs[0]
                        return (page, ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0), words[:6])
            except Exception:
                pass
            try:
                pane = tp.tr_pane
                c = pane.view.textCursor()
                if tp.translate_enabled() and c.hasSelection() \
                        and pane.view.document().blockCount() == tp.row_count():
                    i = pane.view.document().findBlock(min(c.selectionStart(), c.selectionEnd())).blockNumber()
                    h = self._row_hint(tp, page, i)
                    if h:
                        return h
            except Exception:
                pass
        try:
            sel = list(getattr(mv, "_sel_words", None) or [])
            pw = list(getattr(mv, "_page_words", None) or [])
            if sel and getattr(mv, "_sel_text", "") and mv.current_page() == page:
                w0 = sel[0]
                j = pw.index(w0) if w0 in pw else -1
                words = [str(w[4]) for w in (pw[j:j + 6] if j >= 0 else sel[:6])]
                return (page, ((w0[0] + w0[2]) / 2.0, (w0[1] + w0[3]) / 2.0), words)
        except Exception:
            pass
        if tp is not None and line_ok:
            try:
                i = tp.current_line()
                if (cur, page, i) != getattr(self, "_link_left", None):
                    return self._row_hint(tp, page, i)
            except Exception:
                pass
        return None

    def _row_hint(self, tp, page: int, i: int):
        """텍스트 창 줄 i — 그 줄의 처음부터."""
        if not (0 <= i < tp.row_count()):
            return None
        return self._hint_of(page, tp.row_rects(i), str((tp.rows()[i] or {}).get("text") or ""))

    @staticmethod
    def _hint_of(page: int, rects, text: str):
        rcs = [tuple(r) for r in (rects or ()) if r]
        if not rcs:
            return None
        r = rcs[0]
        return (page, ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0), str(text or "").split()[:6])

    @staticmethod
    def _rects_hold(rcs, cx: float, cy: float) -> bool:
        for r in rcs or ():
            if r and r[0] - 2 <= cx <= r[2] + 2 and r[1] - 2 <= cy <= r[3] + 2:
                return True
        return False

    def _apply_sel_start(self, page: int) -> None:
        """고른 낱말이 든 문장과 그 안의 글자 자리 — 띄어쓰기·문장부호를 뺀 글자로 맞춘다(§1.9 와 같은 까닭).
        같은 글이 여럿이면 고른 자리(가운데 점)가 그 문장의 줄 자리에 드는 것을 고른다."""
        hint, self._sel_start = self._sel_start, None
        if not hint or hint[0] != page or not self._sents:
            return
        _p, (cx, cy), words = hint
        big, back = [], []                      # 맞춤용 글자 줄과 (문장, 원래 글자 자리)
        for si, sent in enumerate(self._sents):
            for k, ch in enumerate(sent):
                n = self._norm(ch)
                if n:
                    big.append(n)
                    back.append((si, k))
        B = "".join(big)

        def inside(si):
            return self._rects_hold(self._srects[si] if si < len(self._srects) else None, cx, cy)
        for n in range(min(len(words), 6), 0, -1):
            key = self._norm(" ".join(words[:n]))
            if len(key) < 2 and n > 1:
                continue
            if not key:
                continue
            hits, pos = [], B.find(key)
            while pos >= 0:
                hits.append(back[pos])
                pos = B.find(key, pos + 1)
            if not hits:
                continue
            good = [h for h in hits if inside(h[0])] or (hits if len(hits) == 1 or not self._srects else [])
            if good:
                si, k = good[0]
                self._si = si
                self._start_off = (si, k) if k > 0 else None
                return
        # 261211-1: 글자로 못 맞췄다(낱말 없이 자리만 — 발표 패널 번역 줄 등, OCR 글이 달라짐) — 그 자리가 든 첫 문장의 처음부터
        for si in range(len(self._sents)):
            if inside(si):
                self._si = si
                self._start_off = None
                return

    def _link_text_panel(self, si: int) -> None:
        """읽는 문장 → 텍스트 창 현재 줄(번역창은 텍스트 창 길이 따라온다 — 텍스트 창 SOT §11.6·§11.7).
        새 길을 만들지 않고 `TextPanel.select_line` 을 부른다 — 그 길이 본문을 칠하므로 부르는 쪽이 뒤에 읽기 강조를 다시 건다.
        읽는 창이 본화면일 때만, 텍스트 창이 보이고 같은 파일·같은 쪽일 때만. 그 쪽 줄을 아직 뽑는 중이면 `_tick` 이 다시."""
        import os
        self._link_want = None
        try:
            if self._v is not self.mw.main_view or not (0 <= si < len(self._srects)) or not self._srects[si]:
                return
            tp = self.mw._text_panel_shown()
            if tp is None:
                return
            if os.path.normcase(str(getattr(tp, "_path", "") or "")) != os.path.normcase(str(self._v.current_file() or "")) \
                    or tp.page() != self._reading_page or not tp.row_count():
                if getattr(self, "_link_si", None) != si:
                    import time as _lt
                    self._link_si, self._link_t0 = si, _lt.time()     # 이 문장을 처음 못 맞춘 때 — LINK_RETRY_S 동안만 다시
                self._link_want = si
                return
            r = self._srects[si][0]
            i = tp.line_at_point((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)
            if i >= 0 and i != tp.current_line():
                tp.select_line(i)
            if i >= 0:
                # 261211-1: 읽기가 옮긴 줄 — 다음 ▶ 때 '사용자가 누른 줄'로 보지 않는다(`_main_hint` 4)
                self._link_left = (os.path.normcase(str(self._v.current_file() or "")), self._reading_page, i)
        except Exception:
            pass

    def _page_units(self, page: int, sync: bool = True):
        """읽을 단위 [(글, 자리들)] — 자리는 **텍스트 창이 칠하는 그 범위** (SOT §1.7).

        260911(사용자 지시 "읽기시에도 텍스트 창과 연관된 본문 하이라이트 범위와
        일치시켜"): 종전 읽기 강조는 **낱말 상자**로 그 문장만 칠했고, 텍스트 창은
        **줄(이은 줄이면 원래 줄들 전부)** 를 칠했다. 같은 곳을 봐도 범위가 달랐다.

        이제 읽기도 **줄의 자리**를 쓴다. 한 줄에 문장이 여럿이면 그 문장들은 모두 그
        줄의 자리를 갖는다 — 텍스트 창에서 그 줄에 커서를 두었을 때와 같은 범위다.
        줄이 문장부호로 끝나지 않으면 다음 줄과 이어 한 문장으로 보고, 자리도 합친다.

        261211-35(SOT §1.7, 점검 261211-33 K2·K3): 줄을 **못 얻었을 때만** `None`(부르는 쪽이 글만으로 물러선다) — 창 길이 빈 줄을
        준 쪽(표만 있어 생략·머리말뿐)은 빈 목록이다(종전에는 둘을 가리지 않아 날 글자층으로 물러서 창이 빼는 글을 읽었다).
        `sync=False` 면 창이 그 쪽을 보이지 않을 때 줄 뽑기를 배경 일꾼에 맡기고 `ROWS_WAIT` 를 돌려준다(메인에서 `panel_rows` 0번).
        """
        try:
            cur = self._v.current_file()
            if not cur:
                return []
            rows = self._panel_rows(cur, int(page), sync=sync)
        except Exception:
            rows = None
        if rows is ROWS_WAIT:
            return ROWS_WAIT
        if rows is None:
            rows = self._display_rows_old(page)
            if rows is None:
                return None
        return self._units_of_rows(rows)

    def _panel_rows(self, cur, page: int, sync: bool = True):
        """261211-3(SOT §1.7, 사용자 지시 "읽기시 텍스트창의 내용을 기준으로 읽게 해"): 읽을 줄 = **텍스트 창이 보여 주는 줄**.
        텍스트 창이 같은 파일·같은 쪽을 보이고 있으면 그 줄 그대로(`tp.rows()`), 아니면(창을 닫았거나 다른 쪽·전체화면)
        창과 **같은 길**(`_text_page_worker_args` → `tx.panel_rows` → 고침 `apply_to_rows`)로 뽑는다 — 머리말·꼬리말·
        '표·그림 생략'·우리 OCR 고르기가 창과 같다. 줄마다 `{'text','rects'}`. 못 하면 None(종전 `display_rows` 로)."""
        import os
        from viewer import text_extract2 as tx
        mw = self.mw
        nc = lambda p: os.path.normcase(os.path.abspath(str(p or "")))
        try:
            tp = mw._text_panel_shown()
        except Exception:
            tp = None
        rows = None
        if tp is not None and tp.row_count() and nc(getattr(tp, "_path", "")) == nc(cur) and tp.page() == int(page):
            rows = tp.rows()
        else:
            doc = getattr(getattr(self._v, "_doc", None), "doc", None)
            if doc is None or not hasattr(mw, "_text_page_worker_args"):
                return None
            kw, _layer = mw._text_page_worker_args(doc, cur, int(page))
            key = (nc(cur), int(page))
            hit = self._rcache().get(key)
            if hit is not None and hit[0] == kw:
                rows = hit[1]
                if rows is None:
                    return None                     # 일꾼이 실패한 쪽 — 종전 길로
            elif not sync:
                # 261211-35(SOT §1.7, 응답성 SOT §4.4): 창이 그 쪽이 아니면 줄 뽑기는 배경(무거운 쪽 실측 15초) — 메인은 기다리지 않는다
                self._rows_request(cur, int(page), kw)
                return ROWS_WAIT
            else:
                rows, _noise = tx.panel_rows(cur, int(page), **kw)
                self._rows_put(key, kw, rows)
            try:
                rows = mw._text_store().apply_to_rows(cur, int(page), list(rows or []))
            except Exception:
                pass
        out = []
        for r in rows or []:
            t = r.get("text") or ""
            if not t.strip():
                continue
            rcs = r.get("rects") or ([r["rect"]] if r.get("rect") else [])
            out.append({"text": t, "rect": r.get("rect"), "rects": [tuple(x) for x in rcs if x], "kind": r.get("kind") or "text"})
        return out

    # --- 261211-35(SOT §1.7, 응답성 SOT §4.4 TextPageWorker 행): 창이 보이지 않는 쪽의 줄 뽑기는 배경 ---
    _rows_running = None        # (경로, 쪽, 일꾼) — 도는 것 하나
    _rows_pending = None        # (경로, 쪽, 인자) — 기다리는 마지막 쪽 하나
    _rows_waiting = None        # 읽기가 줄을 기다리는 쪽(`_tick` 은 시각만 본다)

    def _rcache(self) -> dict:
        """{(경로, 쪽): (인자, 줄 또는 None)} — 넣은 차례(검사가 `__new__` 로 만든 개체도 쓰게 처음 부를 때 만든다)."""
        return self.__dict__.setdefault("_rows_cache_d", {})

    def _rows_put(self, key, kw, rows) -> None:
        """뽑은 줄(고침 얹기 전) 보관 — 인자가 같을 때만 다시 쓴다, `ROWS_CACHE_MAX` 쪽까지(오래된 것부터 버림)."""
        c = self._rcache()
        c.pop(key, None)
        c[key] = (kw, None if rows is None else list(rows))
        while len(c) > ROWS_CACHE_MAX:
            c.pop(next(iter(c)))

    def _rows_request(self, cur, page: int, kw) -> None:
        """일꾼(`TextPageWorker`, 문서를 따로 연다)에 그 쪽 줄을 맡긴다 — 도는 것 하나 + 기다리는 마지막 쪽 하나(발표 우측 패널과 같은 규칙)."""
        req = (str(cur), int(page), kw)
        run = self._rows_running
        if run is not None:
            if run[:2] == req[:2] and (len(run) < 4 or run[3] == kw):
                return                              # 그 쪽을 같은 인자로 이미 뽑는 중
            # 261211-59: 같은 쪽이라도 인자가 바뀌었으면(그새 OCR 결과가 와 `ocr_text` 가 달라짐) 끝난 뒤 다시 뽑는다 —
            #   종전에는 버려, 낡은 결과가 캐시에 맞지 않아 그 쪽에서 기다림이 풀리지 않았다(전체 읽기가 거기서 멈춤)
            self._rows_pending = req
            return
        self._rows_start(req)

    def _rows_start(self, req) -> None:
        import os
        from viewer import workers as _wk
        cur, page, kw = req
        key = (os.path.normcase(os.path.abspath(cur)), page)
        w = _wk.TextPageWorker(cur, page, token=0, **kw)

        def _ok(_pg, rows, _t, key=key, kw=kw, page=page):
            self._rows_put(key, kw, rows)
            self._rows_arrived(page)

        def _bad(_msg, _t, key=key, kw=kw, page=page):
            self._rows_put(key, kw, None)           # 못 얻음 — 그 쪽은 종전 길(글만)로
            self._rows_arrived(page)

        w.done.connect(_ok)
        w.error.connect(_bad)
        w.finished.connect(self._rows_next)
        self._rows_running = (cur, page, w, kw)
        _wk.run_in_thread(w, _ROWS_KEEP)

    def _rows_next(self) -> None:
        self._rows_running = None
        req, self._rows_pending = self._rows_pending, None
        if req is not None:
            self._rows_start(req)

    def _rows_arrived(self, page: int) -> None:
        """줄이 왔다 — 그 쪽에서 기다리던 중이면 이제 읽는다(OCR 기다림 `_resume_ocr_wait` 와 같은 꼴)."""
        if self._rows_waiting != int(page):
            return
        self._rows_waiting = None
        if self._active and self._pages and self._pages[self._pi] == int(page):
            self._load_page()

    def _rows_prefetch(self) -> None:
        """한 쪽을 읽기 시작했다 — 다음 쪽 줄을 미리 뽑아 둔다(창이 그 쪽을 보이고 있으면 할 일 없음)."""
        if self._pi + 1 >= len(self._pages) or int(self._pages[self._pi + 1]) in self._ocr_wait:
            return                                  # 261211-59: OCR 을 기다리는 쪽은 결과가 온 뒤에 뽑는다(인자가 바뀐다)
        try:
            cur = self._v.current_file()
            if cur:
                self._panel_rows(cur, int(self._pages[self._pi + 1]), sync=False)
        except Exception:
            pass

    def _display_rows_old(self, page: int) -> list:
        """종전 길(창과 인자가 다를 수 있다) — `_panel_rows` 를 못 쓸 때만(앱 없이 부르는 검사 등)."""
        try:
            from viewer import text_extract2 as tx
            cur = self._v.current_file()
            if not cur:
                return []
            look = None
            try:
                from viewer.study.study_store import file_key_for
                store = self.mw._study_get_store()
                fk = file_key_for(cur)

                def _look(pno, _s=store, _k=fk):
                    try:
                        return (_s.get_page_words(_k, pno),
                                _s.get_page_dpi(_k, pno))
                    except Exception:
                        return (None, 0)
                look = _look
            except Exception:
                look = None
            return tx.display_rows(cur, int(page), words_lookup=look)
        except Exception:
            return None                     # 261211-35: 못 얻음 — 빈 쪽(빈 목록)과 가른다

    def _units_of_rows(self, rows) -> list:
        from viewer import text_extract2 as tx
        # 261108-25(SOT §1.8 의 1): 셋째 값 = 그 줄(텍스트 창의 이은 줄 = 문단 꼴)의 마지막 문장인가 — 쉼을 길게
        units, pend_t, pend_r = [], "", []
        for r in rows:
            t = (r.get("text") or "").strip()
            if not t:
                continue
            rcs = list(r.get("rects") or [])
            kind = r.get("kind") or "text"
            # 261211-3(SOT §1.7): 창의 '생략' 표시 줄(`[표 n열 × m행]`·`[그림]`)은 내용이 아니라 표시 — 읽지 않는다
            if kind == "figure" or (kind == "table" and _OMIT_ROW_RE.match(t)):
                continue
            if kind == "table" or tx._is_caption(t):
                # 표 칸 줄·표/그림 제목은 **그 줄 하나**로 읽는다 — 앞뒤 본문과 잇지 않고, 'Table 1.' 의 마침표에서 가르지 않는다
                if pend_t:
                    units.append((pend_t, list(pend_r), True))
                    pend_t, pend_r = "", []
                units.append((t, rcs, True))
                continue
            if pend_t and _ROW_HEAD_RE.match(t):
                units.append((pend_t, list(pend_r), True))   # 261211-13: 머리 기호 줄 앞 — 앞 줄(제목)은 따로
                pend_t, pend_r = "", []
            ss = sentences_of(t) or [t]
            if pend_t:
                # 261108-31(SOT §1.8 의 1): 창이 잇지 않은 줄을 이을 때도 창의 잇는 규칙 그대로(텍스트 창 SOT §3.7.3) —
                #   종전에는 늘 빈칸이라 한글 낱말이 줄 끝에서 갈린 곳(`취사` + `선택`)을 '취사 선택' 으로 읽었다
                ss[0] = tx.join_text(pend_t, ss[0]).strip()
                rcs = pend_r + rcs
                pend_t, pend_r = "", []
            cont = False
            if ss and not _SENT_END_RE.search(ss[-1]):
                pend_t, pend_r = ss[-1], list(rcs)   # 다음 줄로 이어진다
                ss = ss[:-1]
                cont = True
            for k, one in enumerate(ss):
                units.append((one, list(rcs), (k == len(ss) - 1) and not cont))
        if pend_t:
            units.append((pend_t, list(pend_r), True))
        return units

    def _page_text(self, page: int) -> str:
        """읽을 글 — **텍스트 창이 보여 주는 것과 같은 글** (SOT §3.6.9).

        260911(사용자 보고 "OCR 다시 읽기로 텍스트 창은 잘 구성되는데 본문 읽기는
        2단을 그냥 1단처럼 읽는다"): 종전에는 `study.db` 의 **날것 OCR 글**이나 PDF
        글자층을 그대로 읽었다. 둘 다 줄 단위로 쪽을 가로지르므로 2단 쪽에서는 왼쪽
        단 한 줄, 오른쪽 단 한 줄을 번갈아 읽는다.

        이제 `clean_page_texts`(§3.1.5)를 먼저 쓴다 — 단 가르기·표 칸·문장 잇기·
        잡음 거르기를 다 거친 글이다. 실패하면 종전 두 길로 물러선다.
        """
        try:
            from viewer import text_extract2 as tx
            from viewer.study.study_store import file_key_for
            cur = self._v.current_file()
            if cur:
                look = None
                try:
                    store = self.mw._study_get_store()
                    fk = file_key_for(cur)

                    def _look(pno, _s=store, _k=fk):
                        try:
                            return (_s.get_page_words(_k, pno),
                                    _s.get_page_dpi(_k, pno))
                        except Exception:
                            return (None, 0)
                    look = _look
                except Exception:
                    look = None
                got = tx.clean_page_texts(cur, [int(page)], words_lookup=look)
                if got:
                    t = (got[0][1] or "").strip()
                    if len(t) > 20:
                        return t
        except Exception:
            pass
        # 1) 단어장(study.db) OCR 텍스트 우선(스캔본 정확) — 대상 창의 파일 기준
        try:
            from viewer.study.study_store import file_key_for
            cur = self._v.current_file()
            if cur:
                store = self.mw._study_get_store()
                t = store.get_page_text(file_key_for(cur), page)
                if t and len(t.strip()) > 20:
                    return t
        except Exception:
            pass
        # 2) 텍스트 레이어
        try:
            return self._v._doc.extract_text(page)
        except Exception:
            return ""


PAGE_TEXT_CHUNK = 32   # 261109-5: 배경 쪽 글 모으기 — 이만큼씩 한 번에(문서를 한 번 연다)·사이마다 중단 확인


def page_texts_bg(path, pages, *, db_path=None, cancelled=None, progress=None,
                  tables: str = "lines", join_lines: bool = False, forced_pages=()) -> dict:
    """261109-5 → 261211-12(영상·음성 SOT §1.1 '읽을 글 모으기', 사용자 결정 'mp3 도 창 줄로'): 여러 쪽의 읽을 문장
    {쪽: [문장]} — **배경 스레드**에서 부른다(본문 mp3).

    화면 읽기(§1.7)와 같은 길: `tx.panel_kwargs` → `tx.panel_rows` → 고침 `apply_to_rows` → `ReadAloud._units_of_rows` —
    머리말·꼬리말·'표·그림 생략'(`tables`)·줄 잇기(`join_lines`)·우리 OCR 고르기(`forced_pages`)가 텍스트 창과 같다.
    종전 mp3 는 `clean_page_texts`(창 설정을 보지 않고 표 칸을 늘 읽음)였다. 이 길이 예외로 실패한 쪽만 보류 포함 OCR 글 →
    글자층으로 물러선다(창 길이 빈 쪽은 빈 채로 — 표만 있어 생략된 쪽을 글자층으로 읽지 않게). study.db·문서는 자기 것을 연다."""
    import fitz
    from viewer import text_extract2 as tx
    from viewer.study.study_store import StudyStore, file_key_for
    pages = [int(p) for p in pages]
    forced = {int(p) for p in (forced_pages or ())}
    out = {}
    try:
        store = StudyStore(db_path)
    except Exception:
        store = None
    fk = file_key_for(str(path))
    try:
        from viewer.text_fix_store import store as _fix_store
        fix = _fix_store()
    except Exception:
        fix = None
    doc = None

    def _look(pno):
        try:
            return (store.get_page_words(fk, pno), store.get_page_dpi(fk, pno))
        except Exception:
            return ([], 0)

    def _text(pno):
        try:
            return store.get_page_text(fk, pno) if store is not None else ""
        except Exception:
            return ""
    try:
        doc = fitz.open(str(path))
        for i, p in enumerate(pages):
            if cancelled is not None and cancelled():
                break
            if progress is not None and i % PAGE_TEXT_CHUNK == 0:
                progress(i, len(pages))
            try:
                kw, _layer = tx.panel_kwargs(doc, p, _look, _text, tables=tables, join_lines=join_lines,
                                             forced=lambda k: int(k) in forced)
                rows, _noise = tx.panel_rows(str(path), p, **kw)
                if fix is not None:
                    try:
                        rows = fix.apply_to_rows(str(path), p, rows)
                    except Exception:
                        pass
                out[p] = [u[0] for u in ReadAloud._units_of_rows(None, rows or [])]
                continue
            except Exception:
                pass
            t = _text(p)
            if not (t and len(t.strip()) > 20):
                try:
                    t = doc.load_page(p).get_text("text")
                except Exception:
                    t = ""
            out[p] = sentences_of(t or "")
    finally:
        for o in (doc, store):
            try:
                if o is not None:
                    o.close()
            except Exception:
                pass
    return out


PLAY_ICON_PX = 14      # 261025-10(디자인 SOT §2.10): 읽기 ▶/■ 그림 크기


def set_play_state(btn, active: bool, dark=None) -> None:
    """읽기 단추 ▶/■ — 글자는 상태 표시(보이지 않는다), 보이는 것은 색 아이콘(디자인 SOT §4.5).
    종전 글리프 ▶ 는 글꼴 기준선 탓에 아래로 처졌다(261025-10). 테마를 바꾸면 다시 부른다.
    261108-24: 본문 도구 줄의 분할 단추(`splitPlay` 표시)는 글자가 재생 구간 이름이라 아이콘만 바꾼다."""
    from PyQt6.QtCore import QSize
    from viewer.widgets.icons import color_icon
    split = bool(btn.property("splitPlay"))
    btn.setProperty("playing", bool(active))   # 상태(분할 단추는 글자로 알 수 없다 — 검사·접근성)
    if not split:
        btn.setText("■" if active else "▶")
    btn.setIcon(color_icon("stop" if active else "play", dark))
    btn.setIconSize(QSize(PLAY_ICON_PX, PLAY_ICON_PX))
    if not split:
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)


def make_read_button(controller: ReadAloud, parent=None):
    """본문 읽기 — 분할 단추 하나(261108-24, 디자인 SOT §2.10, 사용자 결정 '분할 단추'): [▶ 전체 | ▾].
    아이콘·글자를 누르면 읽기/정지(▶/■ 는 아이콘으로), ▾ 칸은 메뉴 — (1회, 연속, 전체, 전체연속) | 빠르기 | 성우.
    글자는 지금 재생 구간. 빠르기·성우는 단어장과 공유. 종전에는 ▶ 단추와 '전체 ▾' 메뉴 단추가 따로였다."""
    btn = QToolButton(parent)
    btn.setProperty("splitPlay", True)
    from viewer.widgets.icons import split_button
    split_button(btn)                           # ▾ 칸 메뉴 · Alt+↓/F4
    set_play_state(btn, False)
    btn.setToolTip(tr("본문 읽기/정지 (머리말·표·수식·그림 제외)") + "\n▾ " + tr("재생 구간 / 빠르기 / 성우"))
    btn.clicked.connect(controller.toggle)
    menu_btn = btn
    menu = QMenu(menu_btn)
    # 재생 구간
    g_mode = QActionGroup(menu); g_mode.setExclusive(True)
    # 재생 구간 이름은 controller.mode 의 **값**(설정 read_aloud.mode 에 저장) — 값은 그대로, 표시만 tr()
    for label in (tr_noop("1회"), tr_noop("연속"), tr_noop("전체"), tr_noop("전체연속")):
        a = QAction(tr(label), menu, checkable=True)
        a.setChecked(controller.mode == label)
        a.triggered.connect(lambda _c, v=label: setattr(controller, "mode", v))
        g_mode.addAction(a); menu.addAction(a)
    menu.addSeparator()
    # 261205-45(SOT §1.12): 읽을 글 — 값은 controller.source 의 한글 키(설정 read_aloud.source), 표시만 tr()
    g_src = QActionGroup(menu); g_src.setExclusive(True)
    for label in READ_SOURCES:                       # 261211-90: 원문+번역문(교차)도
        a = QAction(tr(label), menu, checkable=True)
        a.setChecked(controller.source == label)
        a.triggered.connect(lambda _c, v=label: setattr(controller, "source", v))
        g_src.addAction(a); menu.addAction(a)
    menu.addSeparator()
    # 빠르기
    rm = menu.addMenu(tr("빠르기"))
    g_r = QActionGroup(rm); g_r.setExclusive(True)
    for label, rate in RATES:
        a = QAction(tr(label), rm, checkable=True)
        a.setChecked(rate == 0)
        a.triggered.connect(lambda _c, r=rate: controller.set_rate(r))
        g_r.addAction(a); rm.addAction(a)
    # 성우 — 메뉴를 처음 열 때 채운다(261014-26, 마스터 §5 시작 import): 성우 목록은 SAPI(COM)를 띄워야 해서
    #   창을 만들 때 부르면 win32com 싣기·COM 생성이 시작 시간에 들어간다(두 창 단추라 두 번).
    # 261108-33(영상·음성 SOT §1.10 '성우', 사용자 보고 "본문 읽은데서는 성우설정의 변경이 없었고, 환경설정에는 자연어엔진
    #   선택시 성우1 등으로 되어 있었어"): 종전에는 처음 열 때 SAPI 목록을 한 번 채우고 끝이라, 자연 음성을 쓰는 동안에도
    #   Windows 성우만 보였다. 이제 **열 때마다 엔진에 맞게** 다시 채운다 — 자연 음성이면 목소리 1~10(사용자 이름),
    #   고르면 설정 `tts_voice.sid`(환경설정 '목소리' 와 같은 값 하나). SAPI 면 숨기지 않은 Windows 성우.
    holder = {"m": None}

    def build_voices():
        from viewer.study import tts_engine
        mw = controller.mw
        cfg = tts_engine.cfg_of(mw)
        neural = tts_engine.wants_neural(cfg)
        voices = []
        if not neural:
            try:
                voices = mw._study_get_tts().voice_names()
            except Exception:
                voices = []
        vm = holder["m"]
        if not neural and not voices:
            if vm is not None:
                vm.menuAction().setVisible(False)
            return
        if vm is None:
            vm = menu.addMenu(tr("성우"))
            vm.setObjectName("menuReadVoices")
            holder["m"] = vm
        vm.menuAction().setVisible(True)
        vm.clear()
        # 점검 261205-86 C6: clear() 는 묶음을 지우지 않는다 — 옛 묶음을 지우고 하나만
        old = holder.get("g")
        if old is not None:
            try:
                old.setParent(None)
                old.deleteLater()
            except RuntimeError:
                pass
        g_v = holder["g"] = QActionGroup(vm); g_v.setExclusive(True)
        if neural:
            for sid in range(tts_engine.SPEAKERS):
                a = QAction(tts_engine.voice_label(cfg, sid), vm, checkable=True)
                a.setData(("neural", sid))
                a.setChecked(sid == cfg["sid"])
                a.triggered.connect(lambda _c, s=sid: tts_engine.set_sid(mw, s))
                g_v.addAction(a); vm.addAction(a)
            return
        a0 = QAction(tr("자동(언어별)"), vm, checkable=True)
        a0.setData(("sapi", None))
        a0.setChecked(not controller.voice_name)
        a0.triggered.connect(lambda: controller.set_voice(None))
        g_v.addAction(a0); vm.addAction(a0)
        for name in voices:
            a = QAction(name, vm, checkable=True)
            a.setData(("sapi", name))
            a.setChecked(controller.voice_name == name)
            a.triggered.connect(lambda _c, n=name: controller.set_voice(n))
            g_v.addAction(a); vm.addAction(a)
    menu.aboutToShow.connect(build_voices)
    menu_btn.setMenu(menu)

    def sync_checks():
        """261108-26: 메뉴 체크를 지금 값으로 — 설정 복원·다른 창 단추가 바꾼 값도 보이게(구간·빠르기·성우)."""
        for a, label in zip(g_mode.actions(), (tr_noop("1회"), tr_noop("연속"), tr_noop("전체"), tr_noop("전체연속"))):
            a.setChecked(controller.mode == label)
        for a, label in zip(g_src.actions(), READ_SOURCES):
            a.setChecked(controller.source == label)
        for a, (_l, rate) in zip(g_r.actions(), RATES):
            a.setChecked(controller.rate == rate)
        # 성우 체크는 build_voices 가 열 때마다 엔진에 맞게 다시 채우며 맞춘다(261108-33)
    menu.aboutToShow.connect(sync_checks)

    def on_mode_text(*_):
        try:
            menu_btn.setText(tr(controller.mode))     # 값(한글 키)은 그대로, 표시만 번역
            sync_checks()
        except RuntimeError:                          # 단추가 이미 지워졌다(창 닫힘) — 신호만 남은 것
            pass
    on_mode_text()
    # 261108-26(SOT §1.5): 메뉴에서 고를 때만이 아니라 값이 바뀌면 늘(설정 복원·다른 창 단추)
    controller.modeChanged.connect(on_mode_text)
    controller.sourceChanged.connect(on_mode_text)   # 261205-45: 읽을 글 체크도(설정 복원·다른 창 단추)

    def on_state(active):
        set_play_state(btn, active)
    controller.stateChanged.connect(on_state)
    # 261205-73(발표 SOT §6.8): 창과 함께 지워지는 단추(발표 띠)는 닫을 때 `detach_read_button` 으로 끊는다
    btn._ra_links = [(controller.modeChanged, on_mode_text), (controller.sourceChanged, on_mode_text),
                     (controller.stateChanged, on_state)]
    return btn


def detach_read_button(btn) -> None:
    """261205-73: `make_read_button` 이 컨트롤러 신호에 건 것을 끊는다 — 지운 단추에 신호가 남지 않게."""
    for sig, fn in getattr(btn, "_ra_links", None) or []:
        try:
            sig.disconnect(fn)
        except (TypeError, RuntimeError):
            pass
    btn._ra_links = []
