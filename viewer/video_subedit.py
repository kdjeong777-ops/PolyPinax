"""자막 글 고치기 (동영상 보기 SOT §4.17, 261211-124).

- 순수 함수(Qt 없음): 나누기·합치기·넣기·지우기·전체 시간 밀기·찾아 바꾸기·저장 자리 — 편집 창과 본문 바로 고침이 같은 것을 쓴다.
- `SubEditDialog`: 영상 + 문장 목록(유튜브 스튜디오·Vrew 방식 — 초보자 기준, 사용자 결정). 왼쪽 영상·고르는 줄의 시간·글 칸,
  오른쪽 줄 목록(재생을 따라 지금 줄 강조), 위 줄 되돌리기·다시하기·찾아 바꾸기·전체 시간 밀기, 아래 저장·닫기.
- 저장은 늘 `.srt`: 고친 것이 `.srt` 면 그 파일, `.smi`·`.vtt`·`.ass` 면 동영상과 같은 이름 `.srt`(있으면 `(1)`).
  동영상 안에 들어 있는 자막 트랙은 고치지 않는다(사용자 결정 — 재생기가 그려 글을 짚을 수 없다).
- 쓰기는 배경(`video_edit._job`) — `~` 임시 → `os.replace`(`video_asr.write_srt`).
"""
from __future__ import annotations

from pathlib import Path

from viewer.i18n import tr

MIN_MS = 300            # 나누기·넣기로 생기는 한 줄의 가장 짧은 길이
NEW_MS = 2000           # 새 줄 길이(다음 줄이 가까우면 그 앞까지)
UNDO_MAX = 200


def norm(cues) -> list:
    """[(시작 ms, 끝 ms, 글)] — 시작 순, 끝 ≥ 시작."""
    out = [(max(0, int(a)), max(int(a), int(b)), str(t)) for a, b, t in cues]
    out.sort(key=lambda c: (c[0], c[1]))
    return out


def split_cue(cues, i: int, pos: int, at_ms=None) -> list:
    """i 번째 줄을 글 `pos` 자리에서 둘로. 시각은 `at_ms`(그 줄 안이면) 아니면 글자 수 비례."""
    cues = list(cues)
    a, b, t = cues[i]
    left, right = t[:pos].strip(), t[pos:].strip()
    if not left or not right or b - a < 2 * MIN_MS:
        return cues
    if at_ms is not None and a + MIN_MS <= at_ms <= b - MIN_MS:
        m = int(at_ms)
    else:
        m = a + int((b - a) * len(left) / max(1, len(left) + len(right)))
        m = max(a + MIN_MS, min(b - MIN_MS, m))
    cues[i:i + 1] = [(a, m, left), (m, b, right)]
    return cues


def merge_next(cues, i: int) -> list:
    """i 번째 줄과 다음 줄을 하나로(글은 띄어 잇는다)."""
    cues = list(cues)
    if not 0 <= i < len(cues) - 1:
        return cues
    a, _b, t1 = cues[i]
    _a, b, t2 = cues[i + 1]
    cues[i:i + 2] = [(a, max(b, _b), (t1.strip() + " " + t2.strip()).strip())]
    return cues


def insert_at(cues, ms: int, text: str = "") -> tuple:
    """`ms` 에 새 줄 — 끝은 `NEW_MS` 뒤(다음 줄이 그 안이면 그 앞까지, 너무 붙으면 그냥 `NEW_MS`). (새 목록, 새 줄 차례)."""
    cues = norm(cues)
    ms = max(0, int(ms))
    nxt = [c[0] for c in cues if c[0] > ms]
    end = ms + NEW_MS
    if nxt and nxt[0] - ms >= MIN_MS:
        end = min(end, nxt[0])
    cues.append((ms, end, text))
    cues = norm(cues)
    k = max(i for i, c in enumerate(cues) if c[0] == ms and c[2] == text)
    return cues, k


def delete_cue(cues, i: int) -> list:
    cues = list(cues)
    if 0 <= i < len(cues):
        del cues[i]
    return cues


def shift_all(cues, ms: int) -> list:
    """모든 줄을 `ms` 만큼(음수 = 앞으로). 0 앞으로 밀린 줄은 0 에서 자르고, 끝까지 0 앞이면 뺀다."""
    out = []
    for a, b, t in cues:
        a2, b2 = a + int(ms), b + int(ms)
        if b2 <= 0:
            continue
        out.append((max(0, a2), b2, t))
    return out


def replace_all(cues, find: str, repl: str, case: bool = False) -> tuple:
    """(새 목록, 바꾼 수) — 대소문자 무시가 기본."""
    if not find:
        return list(cues), 0
    import re
    rx = re.compile(re.escape(find), 0 if case else re.IGNORECASE)
    out, n = [], 0
    for a, b, t in cues:
        t2, k = rx.subn(lambda _m: repl, t)
        out.append((a, b, t2))
        n += k
    return out, n


def find_next(cues, find: str, start: int, case: bool = False):
    """`start` 다음 줄부터 찾아 그 차례(돌아서 처음부터), 없으면 None."""
    if not find or not cues:
        return None
    f = find if case else find.lower()
    n = len(cues)
    for k in range(1, n + 1):
        i = (start + k) % n
        t = cues[i][2] if case else cues[i][2].lower()
        if f in t:
            return i
    return None


def cue_at(cues, ms: int):
    """그 시각의 줄 차례(없으면 None) — 겹치면 뒤에 시작한 것."""
    hit = None
    for i, (a, b, _t) in enumerate(cues):
        if a <= ms < b:
            hit = i
    return hit


def save_target(video, sub_file) -> Path:
    """고친 자막을 쓸 곳 — `.srt` 면 그 파일, 아니면 동영상과 같은 이름 `.srt`(그것이 이미 있으면 `(1)`·`(2)`)."""
    sf = Path(str(sub_file)) if sub_file else None
    if sf is not None and sf.suffix.lower() == ".srt":
        return sf
    v = Path(str(video))
    d = v.with_suffix(".srt")
    k = 1
    while d.exists():
        d = v.with_name("%s (%d).srt" % (v.stem, k))
        k += 1
    return d


def save(mw, cues, dst, title=None) -> tuple:
    """배경에서 `.srt` 로 쓴다. ('ok', 경로) · ('err', 예외) …"""
    from viewer import video_asr, video_edit
    cues = [(a, b, t) for a, b, t in norm(cues) if t.strip()]
    return video_edit._job(mw, lambda progress: video_asr.write_srt(cues, dst), title or tr("자막 저장"), cancellable=False)


def fmt_ms(ms: int) -> str:
    from viewer.video_edit import fmt_time
    return fmt_time(ms / 1000.0)


# ── 편집 창 ────────────────────────────────────────────────────────────────
_CLS = None


def _dialog_class():
    from PyQt6.QtCore import QEvent, QRectF, QSize, QSizeF, Qt, QUrl
    from PyQt6.QtGui import QKeySequence, QShortcut
    from PyQt6.QtWidgets import (QDialog, QGraphicsScene, QGraphicsView, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                                 QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSlider,
                                 QSplitter, QVBoxLayout, QWidget, QCheckBox)
    from viewer import video_edit
    _MarkSlider, _TimeSpin = video_edit.range_parts()

    class SubEditDialog(QDialog):
        """자막 편집 창 — 영상 + 문장 목록(§4.17)."""
        PREVIEW_H = 280

        def __init__(self, mw, video, sub_file, cues, dur_s=0.0):
            super().__init__(mw)
            self.mw, self.video, self.sub_file = mw, str(video), (str(sub_file) if sub_file else None)
            self.dur = float(dur_s or 0.0)
            self.cues = norm(cues)
            self._base = list(self.cues)     # 고친 말 기억(§4.18) — 열 때·저장할 때의 글과 견준다
            self.saved_to = None
            self._undo, self._redo = [], []
            self._typing_row = None          # 글 칸 입력을 한 되돌리기로 묶는다
            self._loading = False
            self._dirty = False
            self.setObjectName("videoSubEditDialog")
            self.setWindowTitle(tr("자막 편집 — {name}").format(name=Path(self.video).name))
            self.resize(1100, 640)
            root = QVBoxLayout(self)
            # 위 줄
            top = QHBoxLayout()

            def tbtn(text, tip, fn, name):
                b = QPushButton(text, self)
                b.setToolTip(tip)
                b.setObjectName(name)
                b.clicked.connect(fn)
                top.addWidget(b)
                return b
            self.btn_undo = tbtn(tr("되돌리기"), tr("되돌리기 (Ctrl+Z)"), self.undo, "subEditUndo")
            self.btn_redo = tbtn(tr("다시 하기"), tr("다시 하기 (Ctrl+Y)"), self.redo, "subEditRedo")
            tbtn(tr("찾아 바꾸기"), tr("찾아 바꾸기 (Ctrl+H)"), self.toggle_find, "subEditFind")
            tbtn(tr("전체 시간 밀기…"), tr("자막이 소리보다 빠르거나 느리면 모든 줄을 한꺼번에 옮깁니다"), self.ask_shift, "subEditShift")
            tbtn(tr("용어로 고치기"), tr("비슷하게 잘못 들은 말을 내 단어장·전문 용어집의 말로 고칩니다"), self.fix_terms, "subEditTerms")
            top.addStretch(1)
            self.lbl_count = QLabel(self)
            top.addWidget(self.lbl_count)
            root.addLayout(top)
            # 찾아 바꾸기 줄(처음엔 숨김)
            self.find_row = QWidget(self)
            fr = QHBoxLayout(self.find_row)
            fr.setContentsMargins(0, 0, 0, 0)
            self.ed_find = QLineEdit(self.find_row)
            self.ed_find.setPlaceholderText(tr("찾을 글"))
            self.ed_find.setObjectName("subEditFindText")
            self.ed_find.returnPressed.connect(self.find_next)
            self.ed_repl = QLineEdit(self.find_row)
            self.ed_repl.setPlaceholderText(tr("바꿀 글"))
            self.ed_repl.setObjectName("subEditReplText")
            self.chk_case = QCheckBox(tr("대소문자 구분"), self.find_row)
            b_next = QPushButton(tr("다음 찾기"), self.find_row)
            b_next.clicked.connect(self.find_next)
            b_all = QPushButton(tr("모두 바꾸기"), self.find_row)
            b_all.setObjectName("subEditReplAll")
            b_all.clicked.connect(self.replace_all)
            for w in (self.ed_find, self.ed_repl, self.chk_case, b_next, b_all):
                fr.addWidget(w)
            self.find_row.hide()
            root.addWidget(self.find_row)
            # 가운데: 왼쪽 영상·편집 칸, 오른쪽 목록
            sp = QSplitter(Qt.Orientation.Horizontal, self)
            left = QWidget(sp)
            ll = QVBoxLayout(left)
            ll.setContentsMargins(0, 0, 0, 0)
            self.view = QGraphicsView(left)
            self.view.setObjectName("subEditPreview")
            self.view.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
            self.view.setStyleSheet("background:#000;border:none;")
            self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.view.setMinimumSize(int(self.PREVIEW_H * 16 / 9), self.PREVIEW_H)
            self._scene = QGraphicsScene(self.view)
            from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
            self.item = QGraphicsVideoItem()
            self._scene.addItem(self.item)
            self.view.setScene(self._scene)
            self.view.viewport().installEventFilter(self)
            ll.addWidget(self.view, 1)
            row = QHBoxLayout()
            from viewer.widgets.icons import themed_icon
            self._ico = lambda n: themed_icon(n, None, 18)
            self.btn_play = QPushButton(left)
            self.btn_play.setIcon(self._ico("play_line"))
            self.btn_play.setIconSize(QSize(18, 18))
            self.btn_play.setObjectName("subEditPlay")
            self.btn_play.setToolTip(tr("재생·멈춤 (Space)"))
            self.btn_play.clicked.connect(self.toggle)
            self.slider = QSlider(Qt.Orientation.Horizontal, left)
            self.slider.setObjectName("subEditSeek")
            self.slider.setRange(0, int(self.dur * 1000))
            self.slider.sliderMoved.connect(self.seek)
            self.lbl_time = QLabel("0:00.0", left)
            row.addWidget(self.btn_play)
            row.addWidget(self.slider, 1)
            row.addWidget(self.lbl_time)
            ll.addLayout(row)
            # 고르는 줄
            tr_row = QHBoxLayout()
            topv = self.dur if self.dur > 0 else 24 * 3600.0
            self.ed_a, self.ed_b = _TimeSpin(left, 0.0, topv), _TimeSpin(left, 0.0, topv)
            self.ed_a.setObjectName("subEditStart")
            self.ed_b.setObjectName("subEditEnd")
            b_a = QPushButton(tr("[ 시작으로"), left)
            b_a.setObjectName("subEditSetStart")
            b_a.setToolTip(tr("지금 재생 자리를 시작으로 (I)"))
            b_a.clicked.connect(lambda: self.set_time_now(True))
            b_b = QPushButton(tr("끝으로 ]"), left)
            b_b.setObjectName("subEditSetEnd")
            b_b.setToolTip(tr("지금 재생 자리를 끝으로 (O)"))
            b_b.clicked.connect(lambda: self.set_time_now(False))
            tr_row.addWidget(b_a)
            tr_row.addWidget(QLabel(tr("시작"), left))
            tr_row.addWidget(self.ed_a)
            tr_row.addStretch(1)
            tr_row.addWidget(QLabel(tr("끝"), left))
            tr_row.addWidget(self.ed_b)
            tr_row.addWidget(b_b)
            ll.addLayout(tr_row)
            for ed in (self.ed_a, self.ed_b):
                ed.setMinimumWidth(96)
                ed.valueChanged.connect(self._on_time)
            self.ed_text = QPlainTextEdit(left)
            self.ed_text.setObjectName("subEditText")
            self.ed_text.setPlaceholderText(tr("자막 글 — 쓰는 동안 영상은 멈춥니다"))
            self.ed_text.setMaximumHeight(90)
            self.ed_text.textChanged.connect(self._on_text)
            ll.addWidget(self.ed_text)
            ops = QHBoxLayout()

            def obtn(text, tip, fn, name):
                b = QPushButton(text, left)
                b.setToolTip(tip)
                b.setObjectName(name)
                b.clicked.connect(fn)
                ops.addWidget(b)
                return b
            obtn(tr("나누기"), tr("글 칸의 글자 커서 자리에서 이 줄을 둘로 나눕니다(시각은 지금 재생 자리 또는 글자 수 비례)"),
                 self.split, "subEditSplit")
            obtn(tr("다음 줄과 합치기"), tr("이 줄과 다음 줄을 하나로"), self.merge, "subEditMerge")
            obtn(tr("지금 자리에 넣기"), tr("지금 재생 자리에 새 줄을 넣습니다"), self.insert, "subEditInsert")
            obtn(tr("이 줄 지우기"), tr("고른 줄을 지웁니다"), self.delete, "subEditDelete")
            ops.addStretch(1)
            ll.addLayout(ops)
            self.list = QListWidget(sp)
            self.list.setObjectName("subEditList")
            self.list.setWordWrap(True)
            self.list.setAlternatingRowColors(True)
            self.list.currentRowChanged.connect(self._on_row)
            sp.addWidget(left)
            sp.addWidget(self.list)
            sp.setStretchFactor(0, 3)
            sp.setStretchFactor(1, 2)
            root.addWidget(sp, 1)
            note = QLabel(tr("줄을 누르면 그 자리로 갑니다. 저장하면 같은 이름의 .srt 파일에 씁니다."), self)
            note.setWordWrap(True)
            root.addWidget(note)
            bot = QHBoxLayout()
            bot.addStretch(1)
            self.btn_save = QPushButton(tr("저장"), self)
            self.btn_save.setObjectName("subEditSave")
            self.btn_save.setDefault(False)
            self.btn_save.setAutoDefault(False)
            self.btn_save.clicked.connect(self.save)
            b_close = QPushButton(tr("닫기"), self)
            b_close.setAutoDefault(False)
            b_close.clicked.connect(self.close)
            bot.addWidget(self.btn_save)
            bot.addWidget(b_close)
            root.addLayout(bot)
            for seq, fn in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+Shift+Z", self.redo),
                            ("Ctrl+H", self.toggle_find), ("Ctrl+F", self.toggle_find), ("Ctrl+S", self.save)):
                sc = QShortcut(QKeySequence(seq), self)
                sc.activated.connect(fn)
            # 재생기 — 구간 창과 같은 꼴, 닫으면 놓는다(§6.1)
            from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            try:
                pic = mw._photo_prefs()
            except Exception:
                pic = {}
            self.audio.setVolume(max(0.0, min(1.0, float(pic.get("video_volume", 0.8)))))
            self.audio.setMuted(bool(pic.get("video_muted", False)))
            self.player.setAudioOutput(self.audio)
            self.player.setVideoOutput(self.item)
            self.player.positionChanged.connect(self._on_pos)
            self.player.durationChanged.connect(self._on_dur)
            self.player.playbackStateChanged.connect(
                lambda _s: self.btn_play.setIcon(self._ico("pause" if self.playing() else "play_line")))
            from viewer import video_subs
            self._subs = video_subs.SubLayer(self._scene)    # 고치는 글이 곧바로 영상 위에
            self._subs.files, self._subs.index = [(self.sub_file or self.video, self.cues)], 0
            self.player.setSource(QUrl.fromLocalFile(self.video))
            self.player.pause()
            self._fit()
            self._fill()
            if self.cues:
                self.list.setCurrentRow(0)
            self._buttons()

        # ── 목록 ──
        def _row_text(self, c) -> str:
            a, b, t = c
            return "%s → %s\n%s" % (fmt_ms(a), fmt_ms(b), t)

        def _fill(self, keep=None):
            self._loading = True
            self.list.clear()
            for c in self.cues:
                QListWidgetItem(self._row_text(c), self.list)
            self._loading = False
            self._subs.files = [(self.sub_file or self.video, self.cues)]
            self.lbl_count.setText(tr("{n}줄").format(n=len(self.cues)))
            if keep is not None and self.cues:
                self.list.setCurrentRow(max(0, min(keep, len(self.cues) - 1)))
            elif not self.cues:
                self._load_row(-1)
            self._subs_now()

        def _subs_now(self):
            if self.player is not None:
                self._subs.set_text("")
                self._subs.update(self.player.position())

        def row(self) -> int:
            return self.list.currentRow()

        def _on_row(self, i):
            if self._loading:
                return
            self._typing_row = None
            self._load_row(i)
            if 0 <= i < len(self.cues) and not self.__dict__.get("_follow"):
                self.seek(self.cues[i][0])

        def _load_row(self, i):
            self._loading = True
            ok = 0 <= i < len(self.cues)
            for w in (self.ed_a, self.ed_b, self.ed_text):
                w.setEnabled(ok)
            if ok:
                a, b, t = self.cues[i]
                self.ed_a.setValue(a / 1000.0)
                self.ed_b.setValue(b / 1000.0)
                self.ed_text.setPlainText(t)
            else:
                self.ed_text.setPlainText("")
            self._loading = False

        # ── 되돌리기 ──
        def _push(self):
            self._undo.append((list(self.cues), self.row()))
            if len(self._undo) > UNDO_MAX:
                del self._undo[0]
            self._redo.clear()
            self._dirty = True
            self._buttons()

        def _buttons(self):
            self.btn_undo.setEnabled(bool(self._undo))
            self.btn_redo.setEnabled(bool(self._redo))

        def undo(self):
            if not self._undo:
                return
            self._redo.append((list(self.cues), self.row()))
            self.cues, r = self._undo.pop()
            self._typing_row = None
            self._dirty = True
            self._fill(keep=r)
            self._buttons()

        def redo(self):
            if not self._redo:
                return
            self._undo.append((list(self.cues), self.row()))
            self.cues, r = self._redo.pop()
            self._typing_row = None
            self._dirty = True
            self._fill(keep=r)
            self._buttons()

        def _apply(self, cues, keep):
            self._push()
            self.cues = cues
            self._typing_row = None
            self._fill(keep=keep)

        # ── 고치기 ──
        def _on_text(self):
            if self._loading:
                return
            i = self.row()
            if not 0 <= i < len(self.cues):
                return
            if self.playing():
                self.player.pause()                  # 쓰는 동안 영상은 멈춘다
            if self._typing_row != i:
                self._push()
                self._typing_row = i
            a, b, _t = self.cues[i]
            self.cues[i] = (a, b, self.ed_text.toPlainText())
            self.list.item(i).setText(self._row_text(self.cues[i]))
            self._dirty = True
            self._subs_now()

        def _on_time(self, _v=None):
            if self._loading:
                return
            i = self.row()
            if not 0 <= i < len(self.cues):
                return
            a, b = int(round(self.ed_a.value() * 1000)), int(round(self.ed_b.value() * 1000))
            if b <= a:
                b = a + MIN_MS
            _a, _b, t = self.cues[i]
            if (a, b) == (_a, _b):
                return
            new = list(self.cues)
            new[i] = (a, b, t)
            new = norm(new)
            k = new.index((a, b, t))
            self._apply(new, k)
            if not self.playing():
                self.seek(a)

        def set_time_now(self, start: bool):
            if self.player is None:
                return
            (self.ed_a if start else self.ed_b).setValue(self.player.position() / 1000.0)

        def split(self):
            i = self.row()
            if not 0 <= i < len(self.cues):
                return
            pos = self.ed_text.textCursor().position()
            at = self.player.position() if self.player is not None else None
            new = split_cue(self.cues, i, pos, at)
            if new != self.cues:
                self._apply(new, i + 1)

        def merge(self):
            i = self.row()
            new = merge_next(self.cues, i)
            if new != self.cues:
                self._apply(new, i)

        def insert(self):
            ms = self.player.position() if self.player is not None else 0
            new, k = insert_at(self.cues, ms)
            self._apply(new, k)
            self.ed_text.setFocus()

        def delete(self):
            i = self.row()
            if 0 <= i < len(self.cues):
                self._apply(delete_cue(self.cues, i), i)

        def ask_shift(self):
            v, ok = QInputDialog.getDouble(self, tr("전체 시간 밀기"),
                                           tr("모든 줄을 몇 초 옮길까요? (뒤로 +, 앞으로 −)"), 0.0, -600.0, 600.0, 1)
            if ok and v:
                self.shift(int(round(v * 1000)))

        def shift(self, ms: int):
            self._apply(shift_all(self.cues, ms), self.row())

        def toggle_find(self):
            on = not self.find_row.isVisible()
            self.find_row.setVisible(on)
            if on:
                self.ed_find.setFocus()
                self.ed_find.selectAll()

        def find_next(self):
            i = find_next(self.cues, self.ed_find.text(), self.row(), self.chk_case.isChecked())
            if i is not None:
                self.list.setCurrentRow(i)

        def fix_terms(self, ask: bool = True) -> int:
            """§4.18 단어장 용어로 고치기 — 배경에서 맞추고, 고칠 곳을 보여 준 뒤 한꺼번에(되돌리기 됨)."""
            from viewer import video_edit, video_terms
            snap = list(self.cues)

            def work(progress):
                progress(0, 1, tr("단어장 용어로 고치는 중…"))
                tm = video_terms.load_terms()
                try:
                    return video_terms.fix_cues(snap, tm)
                finally:
                    tm.close()
            st, val = video_edit._job(self.mw, work, tr("용어로 고치기"), cancellable=False)
            if st != "ok" or not val:
                return 0
            new, changes = val
            if not changes:
                QMessageBox.information(self, tr("용어로 고치기"), tr("단어장 용어로 고칠 곳이 없습니다."))
                return 0
            body = "\n".join("· %s → %s" % c for c in changes[:15]) + ("\n…" if len(changes) > 15 else "")
            if ask and QMessageBox.question(self, tr("용어로 고치기"),
                                            tr("{n}곳을 고칠까요?").format(n=len(changes)) + "\n\n" + body) != QMessageBox.StandardButton.Yes:
                return 0
            self._apply(new, self.row())
            return len(changes)

        def replace_all(self):
            new, n = replace_all(self.cues, self.ed_find.text(), self.ed_repl.text(), self.chk_case.isChecked())
            if n:
                self._apply(new, self.row())
            self.mw.status.showMessage(tr("{n}곳을 바꿨습니다.").format(n=n), 5000)
            return n

        # ── 재생 ──
        def playing(self) -> bool:
            from PyQt6.QtMultimedia import QMediaPlayer
            return self.player is not None and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

        def toggle(self):
            if self.player is None:
                return
            if self.playing():
                self.player.pause()
            else:
                self.player.play()

        def seek(self, ms):
            if self.player is None:
                return
            self.player.setPosition(int(ms))
            if not self.playing():
                from PyQt6.QtMultimedia import QMediaPlayer
                if self.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
                    self.player.pause()
            self._subs_now()

        def _on_dur(self, d):
            if d > 0:
                self.dur = d / 1000.0
                self.slider.setRange(0, int(d))
                for ed in (self.ed_a, self.ed_b):
                    ed.setMaximum(self.dur)

        def _on_pos(self, ms):
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True)
                self.slider.setValue(int(ms))
                self.slider.blockSignals(False)
            self.lbl_time.setText(fmt_time_s(ms))
            self._subs.update(ms)
            if self.playing():                       # 재생을 따라 지금 줄을 고른다(자리는 옮기지 않는다)
                k = cue_at(self.cues, int(ms))
                if k is not None and k != self.row():
                    self._follow = True
                    try:
                        self.list.setCurrentRow(k)
                    finally:
                        self._follow = False

        def eventFilter(self, obj, e):
            if e.type() == QEvent.Type.Resize and obj is self.view.viewport():
                self._fit()
            return super().eventFilter(obj, e)

        def _fit(self):
            r = self.view.viewport().rect()
            w, h = float(max(1, r.width())), float(max(1, r.height()))
            self.item.setSize(QSizeF(w, h))
            self.item.setPos(0, 0)
            self._scene.setSceneRect(QRectF(0, 0, w, h))
            if self.__dict__.get("_subs") is not None:
                self._subs.layout()

        def resizeEvent(self, e):
            super().resizeEvent(e)
            self._fit()

        def keyPressEvent(self, e):
            from PyQt6.QtWidgets import QAbstractSpinBox
            typing = isinstance(self.focusWidget(), (QLineEdit, QPlainTextEdit, QAbstractSpinBox))
            if not typing and e.key() == Qt.Key.Key_Space:
                self.toggle()
                return
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not typing:
                return                                # 기본 단추로 창이 닫히지 않게
            super().keyPressEvent(e)

        # ── 저장·닫기 ──
        def save(self) -> bool:
            dst = save_target(self.video, self.sub_file)
            st, val = save(self.mw, self.cues, dst)
            if st != "ok":
                QMessageBox.warning(self, tr("자막 저장"), tr("저장하지 못했습니다: {e}").format(e=val))
                return False
            self.saved_to = Path(str(val))
            self.sub_file = str(self.saved_to)
            self._dirty = False
            self.mw.status.showMessage(tr("자막을 저장했습니다: {name}").format(name=self.saved_to.name), 6000)
            from viewer import video_terms
            base, self._base = self._base, list(self.cues)
            video_terms.offer_learn(self.mw, base, self.cues, self)   # §4.18: 고친 말을 내 단어장에 넣을지
            return True

        def closeEvent(self, e):
            if self._dirty:
                box = QMessageBox(QMessageBox.Icon.Question, tr("자막 편집"), tr("고친 자막을 저장할까요?"), parent=self)
                box.setObjectName("subEditAskSave")
                b_save = box.addButton(tr("저장"), QMessageBox.ButtonRole.AcceptRole)
                b_drop = box.addButton(tr("저장 안 함"), QMessageBox.ButtonRole.DestructiveRole)
                box.addButton(QMessageBox.StandardButton.Cancel)
                box.setDefaultButton(b_save)
                from viewer import modal_util
                modal_util.run_modal(box)
                b = box.clickedButton()
                if b is b_save:
                    if not self.save():
                        e.ignore()
                        return
                elif b is not b_drop:
                    e.ignore()
                    return
                self._dirty = False
            self.release()
            super().closeEvent(e)

        def reject(self):
            self.close()

        def release(self):
            p, a = self.player, getattr(self, "audio", None)
            self.player = self.audio = None
            if p is not None:
                from viewer.video_player import drop_player   # §6.1(261211-117): stop() 을 부르지 않는다
                drop_player(p, a)

    return SubEditDialog


def fmt_time_s(ms) -> str:
    from viewer.video_edit import fmt_time
    return fmt_time(int(ms) / 1000.0)


def SubEditDialog(*a, **k):
    global _CLS
    if _CLS is None:
        _CLS = _dialog_class()
    return _CLS(*a, **k)


def ui_edit(mw, pb) -> Path | None:
    """CC 메뉴 '자막 편집…' — 본문 재생기 `pb` 가 고른 옆 자막 파일을 창에서 고친다. 저장했으면 그 경로."""
    from viewer import modal_util, video_edit
    c = pb._sub_choice
    if not (c and c[0] == "file" and 0 <= c[1] < len(pb._side_subs)):
        return None
    f, cues = pb._side_subs[c[1]]
    if pb.playing():
        pb.pause()
    dur = 0.0
    if pb.player is not None and pb.player.duration() > 0:
        dur = pb.player.duration() / 1000.0
    dlg = SubEditDialog(mw, pb.path, f, cues, dur)
    try:
        modal_util.run_modal(dlg)
        saved = dlg.saved_to
    finally:
        dlg.release()
    if saved is not None:
        video_edit._subs_refresh(mw, pb.path, saved)
    return saved
