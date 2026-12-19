# -*- coding: utf-8 -*-
"""동영상 이어 보기 — 보던 자리를 기억했다가 다시 재생할 때 그 자리부터 (동영상 보기 SOT §4.25, 261211-179).

- 켬·끔 `picture.video_resume`(기본 켬) — PDF 의 열람 이력(기본 끔)과 **별개**(사용자 결정).
- 기억은 이 PC 의 설정 폴더 `video_pos.json` 하나 — **경로·이름을 적지 않는다**: 열쇠 = 경로(`norm_key`)의 해시, 값 = [자리 ms, 길이 ms, 때].
- 본문·슬라이드쇼가 한 값을 쓴다. 처음 `MIN_POS_MS` 안은 적지 않고(앞 기억도 그대로), 끝 가까이에 닿으면 지운다(끝까지 본 것은 처음부터).
- 쓰기는 배경 줄(`bg_write`) — 메인은 작은 글을 만들기만. 재생 중에는 메모리에, 디스크는 `SAVE_EVERY_S` 마다와 멈춤·놓음 때.
"""
from __future__ import annotations

import hashlib
import json
import time

from viewer.i18n import tr

KEY = "video_resume"
FILE = "video_pos.json"
VERSION = 1
MIN_POS_MS = 5_000          # 앞 이만큼만 봤으면 기억하지 않는다
MIN_DUR_MS = 60_000         # 이보다 짧은 동영상은 늘 처음부터
END_MIN_MS, END_MAX_MS, END_FRAC = 5_000, 60_000, 0.03   # 끝 가까이 = 길이의 3%(5초~1분)
DUR_TOL_MS = 1_500          # 길이가 이보다 달라졌으면 다른 내용 — 처음부터
KEEP = 500                  # 기억하는 동영상 수 — 넘으면 오래된 것부터
SAVE_EVERY_S = 30.0
TOAST_MS = 6_000

_data: dict | None = None
_dirty = False
_readonly = False           # 더 새 판이 쓴 파일 — 덮어쓰지 않는다(릴리스 SOT §2.4 ③)
_saved_at = 0.0


def _path():
    from viewer.settings_store import settings_dir
    return settings_dir() / FILE


def _key(path) -> str:
    from viewer.pathutil import norm_key
    return hashlib.sha256(norm_key(str(path)).encode("utf-8", "surrogatepass")).hexdigest()[:24]


def _load() -> dict:
    """처음 쓸 때 한 번 읽는다(많아야 `KEEP` 줄)."""
    global _data, _readonly
    if _data is None:
        _data, _readonly = {}, False
        try:
            from viewer import bg_write
            d = json.loads(bg_write.read_text(_path()))
            _readonly = int(d.get("version", 1)) > VERSION
            for k, v in ({} if _readonly else d.get("pos") or {}).items():
                if isinstance(v, list) and len(v) == 3:
                    _data[str(k)] = [int(v[0]), int(v[1]), float(v[2])]
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return _data


def save(force: bool = False) -> None:
    global _dirty, _saved_at
    if not _dirty or (not force and time.monotonic() - _saved_at < SAVE_EVERY_S):
        return
    d = _load()
    if _readonly:
        return
    if len(d) > KEEP:
        for k in sorted(d, key=lambda k: d[k][2])[:len(d) - KEEP]:
            d.pop(k, None)
    try:
        from viewer import bg_write
        bg_write.submit(_path(), json.dumps({"version": VERSION, "pos": d}))
        _dirty, _saved_at = False, time.monotonic()
    except Exception:
        pass


def enabled(mw) -> bool:
    try:
        return bool(mw._photo_prefs().get(KEY, True))
    except Exception:
        return False


def end_gap(dur: int) -> int:
    return int(max(END_MIN_MS, min(END_MAX_MS, dur * END_FRAC)))


def get(path, dur_ms=0) -> int:
    """이어 볼 자리(ms) — 없거나 길이가 달라졌거나 끝 가까이면 0."""
    v = _load().get(_key(path))
    if not v:
        return 0
    pos, dur, _t = v
    cur = int(dur_ms or 0)
    if cur and dur and abs(cur - dur) > DUR_TOL_MS:
        return 0
    dur = min(x for x in (cur, dur) if x) if (cur or dur) else 0
    return pos if MIN_POS_MS <= pos and dur >= MIN_DUR_MS and pos < dur - end_gap(dur) else 0


def note(path, pos_ms, dur_ms, force: bool = False) -> None:
    """지금 자리를 적는다 — 짧은 동영상·맨 앞은 적지 않고, 끝 가까이면 지운다."""
    global _dirty
    pos, dur = int(pos_ms or 0), int(dur_ms or 0)
    if not path or dur < MIN_DUR_MS or pos < MIN_POS_MS:
        return
    if pos >= dur - end_gap(dur):
        forget(path)
        return
    d, k = _load(), _key(path)
    old = d.get(k)
    if old is None or old[0] != pos or old[1] != dur:
        d[k] = [pos, dur, round(time.time(), 1)]
        _dirty = True
    save(force)


def forget(path) -> None:
    global _dirty
    if _load().pop(_key(path), None) is not None:
        _dirty = True
        save(True)


def clear() -> None:
    global _dirty
    _load().clear()
    _dirty = True
    save(True)


def relocated(pairs) -> None:
    """이름 변경·이동(`filesRelocated` 한 길) — 새 경로 열쇠로. 복사(old="")는 옮기지 않는다(사본은 처음부터)."""
    global _dirty
    d = _load()
    for o, n in pairs or []:
        if o and n:
            v = d.pop(_key(o), None)
            if v is not None:
                d[_key(n)] = v
                _dirty = True
    save(True)


class Keeper:
    """재생기 하나(본문 `VideoPlayback`·슬라이드쇼 `PresentPlayback`)의 이어 보기 — `skip()` 이면 쉰다(반복·구간·LIVE).
    `host()` = 알림을 띄울 위젯, `restart()` = 처음부터."""

    def __init__(self, mw, host, skip, restart):
        self.mw, self._host, self._skip, self._restart = mw, host, skip, restart
        self.path = None
        self.start_ms = 0           # 불러온 뒤(`loaded`) 갈 자리
        self.pos = self.dur = 0
        self._at = 0.0
        self.toast = None

    def begin(self, path, dur_ms, skip=None) -> int:
        """`path` 의 첫 재생 — 이어 볼 자리를 정한다(불러온 뒤 `loaded` 가 옮긴다). `skip` — 지금 물을 수 없을 때 값으로."""
        self.path, self.pos, self.dur, self._at = str(path), 0, int(dur_ms or 0), 0.0
        self.start_ms = get(path, dur_ms) if enabled(self.mw) and not (self._skip() if skip is None else skip) else 0
        return self.start_ms

    def loaded(self, player) -> None:
        ms, self.start_ms = self.start_ms, 0
        if ms and player is not None:
            player.setPosition(ms)
            self._flash(ms)

    def cancel(self) -> None:
        """사용자가 자리를 직접 골랐다 — 아직 옮기지 않았으면 옮기지 않는다."""
        self.start_ms = 0

    def on_pos(self, ms, dur) -> None:
        if not self.path or self.start_ms:
            return
        if self._skip():                # 반복·구간 — 여기서 들은 자리는 적지 않는다(놓을 때 구간이 먼저 지워져도)
            self.pos = 0
            return
        self.pos, self.dur = int(ms), int(dur or self.dur)
        now = time.monotonic()
        if now - self._at >= 5.0:
            self._at = now
            self.keep(False)

    def keep(self, force: bool = True) -> None:
        if self.path and not self.start_ms and self.pos and enabled(self.mw) and not self._skip():
            note(self.path, self.pos, self.dur, force)

    def finished(self) -> None:
        self.pos = 0
        if self.path and enabled(self.mw) and not self._skip():
            forget(self.path)

    def restarted(self) -> None:
        """'처음부터' — 기억도 지운다."""
        self.cancel()
        self.pos = 0
        if self.path:
            forget(self.path)
        self.hide()

    def end(self) -> None:
        """재생기를 놓는다 — 마지막 자리를 적는다(재생기에 묻지 않고 마지막에 들은 자리로)."""
        self.keep()
        self.path = None
        self.start_ms = self.pos = 0
        self.hide()

    def hide(self) -> None:
        if self.toast is not None:
            try:
                self.toast.hide()
            except RuntimeError:
                self.toast = None

    def _flash(self, ms: int) -> None:
        host = self._host()
        if host is None:
            return
        try:
            if self.toast is None:
                self.toast = _toast(host, self._on_restart)
            self.toast.show_at(ms)
        except RuntimeError:
            self.toast = None

    def _on_restart(self) -> None:
        self.restarted()
        self._restart()


def _toast(host, on_restart):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget
    from viewer.theme import media_bar_css

    class ResumeToast(QWidget):
        """'이어서 12:34 · 처음부터' — 영상 위쪽 가운데, 조작 줄과 같은 어두운 띠(디자인 SOT §2.5). 잠시 뒤 숨는다."""

        def __init__(self):
            super().__init__(host)
            self.setObjectName("polyvidResume")
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.setStyleSheet(media_bar_css("polyvidResume"))
            lay = QHBoxLayout(self)
            lay.setContentsMargins(12, 5, 6, 5)
            lay.setSpacing(10)
            self.lbl = QLabel(self)
            self.lbl.setObjectName("polyvidResumeText")
            self.btn = QPushButton(tr("처음부터"), self)
            self.btn.setObjectName("polyvidResumeStart")
            self.btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn.clicked.connect(lambda _c=False: on_restart())
            lay.addWidget(self.lbl)
            lay.addWidget(self.btn)
            self._t = QTimer(self)
            self._t.setSingleShot(True)
            self._t.timeout.connect(self.hide)
            self.hide()

        def show_at(self, ms: int) -> None:
            from viewer.video_player import fmt_ms
            self.lbl.setText(tr("이어서 {t}").format(t=fmt_ms(ms)))
            self.adjustSize()
            self.move(max(0, (host.width() - self.width()) // 2), 16)
            self.show()
            self.raise_()
            self._t.start(TOAST_MS)

    return ResumeToast()


def add_menu(mw, act) -> None:
    """본문 동영상 메뉴의 두 줄 — `act(글, 할 일, 켬, 풍선)` 은 `video_menu.fill` 의 것."""

    def toggle():
        mw._photo_prefs()[KEY] = not enabled(mw)
    a = act(tr("보던 자리부터 이어 보기"), toggle, True,
            tr("동영상을 다시 재생하면 지난번 멈춘 자리부터 봅니다. 자리는 이 PC 에만, 파일 이름 없이 기억합니다."))
    a.setObjectName("polyvidResumeOn")
    a.setCheckable(True)
    a.setChecked(enabled(mw))
    b = act(tr("이어 보기 기억 지우기"), lambda: (clear(), mw.status.showMessage(tr("동영상 이어 보기 기억을 모두 지웠습니다."), 5000)),
            bool(_load()), tr("기억해 둔 모든 동영상의 자리를 지웁니다."))
    b.setObjectName("polyvidResumeClear")
