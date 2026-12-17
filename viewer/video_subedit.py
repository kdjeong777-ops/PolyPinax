"""자막 글 고치기 (동영상 보기 SOT §4.17, 261211-124).

- 순수 함수(Qt 없음): 나누기·합치기·넣기·지우기·전체 시간 밀기·찾아 바꾸기·저장 자리 — 편집 창과 본문 바로 고침이 같은 것을 쓴다.
- `SubEditDialog`: 영상 + 목록 표(유튜브 스튜디오·Vrew 방식 — 초보자 기준, 사용자 결정). 왼쪽 영상, 오른쪽 표(체크·시작·끝·내용 —
  261211-131: 표에서 바로 고침, 줄을 고르면 그 줄 재생, 추가하기 → 끝 설정, 체크로 합치기·지우기), 위 줄 되돌리기·다시하기(아이콘)·찾아 바꾸기·전체 시간 밀기, 아래 저장·닫기.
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


PAIR_MS = 300           # 261211-139: 두 자막의 줄을 짝짓는 시작 시각 차이(사용자 결정 '같은 시각끼리')


def norm(cues) -> list:
    """[(시작 ms, 끝 ms, 글[, 짝 글])] — 시작 순, 끝 ≥ 시작. 함께 보기(261211-139)면 글이 둘(한 줄 = 두 자막)."""
    out = [(max(0, int(c[0])), max(int(c[0]), int(c[1]))) + tuple(str(x) for x in c[2:]) for c in cues]
    out.sort(key=lambda c: (c[0], c[1]))
    return out


def cut_ratio(text: str, r: float) -> tuple:
    """짝 글을 비율 `r`(앞 글자 수 / 전체)에 가장 가까운 띄어쓰기에서 둘로(261211-139 — 사용자 결정 '글 비율로 자름').
    띄어쓰기가 없으면 그 비율의 글자 자리, 빈 글이면 둘 다 빈 글."""
    text = str(text or "")
    if not text.strip():
        return "", ""
    want = int(round(len(text) * max(0.0, min(1.0, r))))
    sp = [k for k, ch in enumerate(text) if ch.isspace()]
    k = min(sp, key=lambda s: abs(s - want)) if sp else want
    return text[:k].strip(), text[k:].strip()


def split_cue(cues, i: int, pos: int, at_ms=None, col: int = 2) -> list:
    """i 번째 줄을 글(`col` 번째 칸) `pos` 자리에서 둘로. 시각은 `at_ms`(그 줄 안이면) 아니면 글자 수 비례.
    함께 보기면 다른 칸의 글은 같은 비율로(`cut_ratio`, 261211-139)."""
    cues = list(cues)
    c = cues[i]
    a, b, t = c[0], c[1], c[col]
    left, right = t[:pos].strip(), t[pos:].strip()
    if not left or not right or b - a < 2 * MIN_MS:
        return cues
    if at_ms is not None and a + MIN_MS <= at_ms <= b - MIN_MS:
        m = int(at_ms)
    else:
        m = a + int((b - a) * len(left) / max(1, len(left) + len(right)))
        m = max(a + MIN_MS, min(b - MIN_MS, m))
    r = len(left) / max(1, len(left) + len(right))
    one, two = [a, m], [m, b]
    for k in range(2, len(c)):
        x, y = (left, right) if k == col else cut_ratio(c[k], r)
        one.append(x)
        two.append(y)
    cues[i:i + 1] = [tuple(one), tuple(two)]
    return cues


def merge_next(cues, i: int) -> list:
    """i 번째 줄과 다음 줄을 하나로(글은 칸마다 띄어 잇는다)."""
    cues = list(cues)
    if not 0 <= i < len(cues) - 1:
        return cues
    c1, c2 = cues[i], cues[i + 1]
    texts = tuple((str(x).strip() + " " + str(y).strip()).strip() for x, y in zip(c1[2:], c2[2:]))
    cues[i:i + 2] = [(c1[0], max(c2[1], c1[1])) + texts]
    return cues


def pair_cues(one, two, tol: int = PAIR_MS) -> list:
    """두 자막을 한 표로(261211-139) — 시작 시각이 `tol` 안인 줄끼리 차례대로 하나에 하나 [(시작, 끝, 글, 짝 글)].
    시각은 첫 자막 것, 짝 없는 줄은 따로 한 줄(다른 칸 '', 시각은 그 줄 것)."""
    one, two = norm([c[:3] for c in one]), norm([c[:3] for c in two])
    used = [False] * len(two)
    out, j = [], 0
    for a, b, t in one:
        while j < len(two) and two[j][0] < a - tol:
            j += 1
        hit = None
        for k in range(j, len(two)):
            if two[k][0] > a + tol:
                break
            if not used[k]:
                hit = k
                break
        if hit is None:
            out.append((a, b, t, ""))
        else:
            used[hit] = True
            out.append((a, b, t, two[hit][2]))
    out += [(a, b, "", t) for k, (a, b, t) in enumerate(two) if not used[k]]
    return norm(out)


def unpair(rows) -> tuple:
    """함께 보기 표 → (첫 자막, 짝 자막) — 그 칸이 빈 줄은 그 파일에 쓰지 않는다."""
    return ([(c[0], c[1], c[2]) for c in rows if c[2].strip()],
            [(c[0], c[1], c[3]) for c in rows if len(c) > 3 and c[3].strip()])


def insert_at(cues, ms: int, text: str = "") -> tuple:
    """`ms` 에 새 줄 — 끝은 `NEW_MS` 뒤(다음 줄이 그 안이면 그 앞까지, 너무 붙으면 그냥 `NEW_MS`). (새 목록, 새 줄 차례)."""
    cues = norm(cues)
    ms = max(0, int(ms))
    nxt = [c[0] for c in cues if c[0] > ms]
    end = ms + NEW_MS
    if nxt and nxt[0] - ms >= MIN_MS:
        end = min(end, nxt[0])
    cues.append((ms, end, text) + ("",) * ((len(cues[0]) - 3) if cues else 0))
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
    for c in cues:
        a2, b2 = c[0] + int(ms), c[1] + int(ms)
        if b2 <= 0:
            continue
        out.append((max(0, a2), b2) + tuple(c[2:]))
    return out


def replace_all(cues, find: str, repl: str, case: bool = False) -> tuple:
    """(새 목록, 바꾼 수) — 대소문자 무시가 기본."""
    if not find:
        return list(cues), 0
    import re
    rx = re.compile(re.escape(find), 0 if case else re.IGNORECASE)
    out, n = [], 0
    for c in cues:                       # 함께 보기면 두 칸 모두(261211-139)
        texts = []
        for x in c[2:]:
            x2, k = rx.subn(lambda _m: repl, x)
            texts.append(x2)
            n += k
        out.append((c[0], c[1]) + tuple(texts))
    return out, n


def find_next(cues, find: str, start: int, case: bool = False):
    """`start` 다음 줄부터 찾아 그 차례(돌아서 처음부터), 없으면 None."""
    if not find or not cues:
        return None
    f = find if case else find.lower()
    n = len(cues)
    for k in range(1, n + 1):
        i = (start + k) % n
        if any(f in (x if case else x.lower()) for x in cues[i][2:]):
            return i
    return None


def cue_at(cues, ms: int):
    """그 시각의 줄 차례(없으면 None) — 겹치면 뒤에 시작한 것."""
    hit = None
    for i, c in enumerate(cues):
        if c[0] <= ms < c[1]:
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


def partner_target(sub_file) -> Path:
    """함께 보기의 짝 자막을 쓸 곳(261211-139) — `.srt` 면 그 파일, 아니면 그 파일 이름의 `.srt`(있으면 `(1)`)."""
    sf = Path(str(sub_file))
    if sf.suffix.lower() == ".srt":
        return sf
    d = sf.with_suffix(".srt")
    k = 1
    while d.exists():
        d = sf.with_name("%s (%d).srt" % (sf.stem, k))
        k += 1
    return d


def save(mw, cues, dst, title=None) -> tuple:
    """배경에서 `.srt` 로 쓴다. ('ok', 경로) · ('err', 예외) …"""
    from viewer import video_asr, video_edit
    cues = [(c[0], c[1], c[2]) for c in norm(cues) if c[2].strip()]
    return video_edit._job(mw, lambda progress: video_asr.write_srt(cues, dst), title or tr("자막 저장"), cancellable=False)


def fmt_ms(ms: int) -> str:
    from viewer.video_edit import fmt_time
    return fmt_time(ms / 1000.0)


# ── 편집 창 ────────────────────────────────────────────────────────────────
_CLS = None


def _dialog_class():
    from PyQt6.QtCore import QEvent, QRect, QRectF, QSize, QSizeF, Qt, QTimer, QUrl
    from PyQt6.QtGui import QColor, QKeySequence, QPalette, QShortcut
    from PyQt6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QCheckBox, QComboBox, QDialog, QFrame, QGraphicsScene,
                                 QGraphicsView, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox,
                                 QPlainTextEdit, QPushButton, QSlider, QSplitter, QStyledItemDelegate, QTableWidget,
                                 QTableWidgetItem, QVBoxLayout, QWidget)
    from viewer import video_edit
    _MarkSlider, _TimeSpin = video_edit.range_parts()
    C_A, C_B, C_T = 0, 1, 2                      # 체크 열은 없앴다 — 줄을 Ctrl·Shift 로 여럿 고른다(261211-133)
    C_T2 = 3                                     # 함께 보기의 짝 자막 칸(261211-139) — 열 차례 = 줄 튜플 차례
    FIT_SYNC_MAX = 300                           # 이보다 많은 줄은 줄 높이를 나눠 잰다(261211-148)
    FIT_TICK_S = 0.04                            # 한 번에 재는 시간 — 사이사이 이벤트(응답성 SOT 최장 정지 < 1초)
    CELL_PAD_W, CELL_PAD_H = 20, 10              # 내용 칸 글 둘레(목록 표 꾸밈 여백 2·4px + 스타일 글 여백 + 넉넉히, 261211-141)

    class _TextDelegate(QStyledItemDelegate):
        """내용 칸 — 칸 안 여러 줄 글. Enter 확정 · Shift+Enter 줄바꿈 · Esc 취소(§4.17, 261211-131)."""

        def __init__(self, dlg):
            super().__init__(dlg.table)
            self.dlg = dlg

        def createEditor(self, parent, option, index):
            ed = QPlainTextEdit(parent)
            ed.setObjectName("subEditCellText")
            ed.setTabChangesFocus(True)          # 뷰가 이 대리자를 편집 칸의 이벤트 거르개로 단다(아래 eventFilter)
            ed.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)   # 우클릭 — 글 고치기 + 나누기·합치기·지우기·추가하기(261211-133)
            ed.customContextMenuRequested.connect(lambda p, e=ed: self.dlg._editor_menu(e, p))
            self.dlg._editing(ed, index.row(), index.column())
            return ed

        def sizeHint(self, option, index):
            """줄 높이 = 칸에 실제로 그려지는 폭(목록 표 꾸밈의 좌우 여백을 뺀 폭)에서 줄을 바꾼 글 높이(261211-141, 사용자 지시
            '자막내용 뒷부분을 ...로 숨기지 마. 다 보여줘') — 기본 값은 여백을 빼지 않은 폭으로 줄을 바꿔 재어 글꼴에 따라 한 줄 모자라고 끝이 '…' 였다."""
            s = super().sizeHint(option, index)
            text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            if not text:
                return s
            w = max(20, self.dlg.table.columnWidth(index.column()) - CELL_PAD_W)
            h = option.fontMetrics.boundingRect(QRect(0, 0, w, 1 << 20), int(Qt.TextFlag.TextWordWrap.value), text).height()
            return QSize(s.width(), max(s.height(), h + CELL_PAD_H))

        def setEditorData(self, ed, index):
            ed.setPlainText(index.data(Qt.ItemDataRole.EditRole) or "")
            ed.moveCursor(ed.textCursor().MoveOperation.End)

        def setModelData(self, ed, model, index):
            self.dlg._commit_text(index.row(), ed.toPlainText(), index.column())

        def updateEditorGeometry(self, ed, option, index):
            r = option.rect
            r.setHeight(max(r.height(), 64))
            ed.setGeometry(r)

        def destroyEditor(self, ed, index):
            self.dlg._editor_gone(ed)
            super().destroyEditor(ed, index)

        def eventFilter(self, ed, e):
            if e.type() == QEvent.Type.KeyPress:
                if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                    self.commitData.emit(ed)
                    self.closeEditor.emit(ed, QStyledItemDelegate.EndEditHint.NoHint)
                    return True
                if e.key() == Qt.Key.Key_Escape:
                    self.closeEditor.emit(ed, QStyledItemDelegate.EndEditHint.RevertModelCache)
                    return True
            return super().eventFilter(ed, e)

    class SubEditDialog(QDialog):
        """자막 편집 창 — 영상 + 목록 표(체크·시작·끝·내용, §4.17 — 261211-131)."""
        PREVIEW_H = 280

        def __init__(self, mw, video, sub_file, cues, dur_s=0.0, sides=None):
            super().__init__(mw)
            self.mw, self.video, self.sub_file = mw, str(video), (str(sub_file) if sub_file else None)
            self.dur = float(dur_s or 0.0)
            self.cues = norm(cues)
            # 자막 고르기·두 자막 함께(261211-139) — 그 동영상의 옆 자막 파일들 [(경로, 줄)]
            from viewer.pathutil import norm_key
            self._key = norm_key
            self._sides = [(str(f), list(c)) for f, c in (sides or [])]
            if self.sub_file and not any(norm_key(f) == norm_key(self.sub_file) for f, _c in self._sides):
                self._sides.insert(0, (self.sub_file, list(self.cues)))
            self.partner = None                  # 함께 보기의 짝 자막 파일(None = 하나만)
            self.saved_also = None
            self._picking = False
            self._base = list(self.cues)     # 고친 말 기억(§4.18) — 열 때·저장할 때의 글과 견준다
            self.saved_to = None
            self._undo, self._redo = [], []
            self._time_row = None            # 시간 칸 고침을 한 줄에 한 되돌리기로 묶는다
            self._loading = False
            self._dirty = False
            self._follow = False
            self._range_end = None           # 줄을 고르면 그 줄 범위만 재생 — 끝에서 멈춤
            self._adding = None              # '추가하기' 중인 줄의 시작 ms
            self._ed, self._ed_row = None, -1
            self._spin_row = -1
            self.setObjectName("videoSubEditDialog")
            self.setWindowTitle(tr("자막 편집 — {name}").format(name=Path(self.video).name))
            self.resize(1180, 660)
            # 크게 보기(261211-133) — 최대화 단추 + F11 전체 화면(Esc 로 돌아옴), 명함 OCR 관리·중복 검토 창과 같은 꼴
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
            QShortcut(QKeySequence("F11"), self, activated=self.toggle_full)
            self._range_start = None         # 고른 줄 범위의 시작 — '반복' 이면 끝에서 여기로 되돌아간다
            self._resume_row = -1            # '연속' 에서 고치려고 멈춘 줄 — 고침이 끝나면 그 줄 처음부터 다시 재생
            root = QVBoxLayout(self)
            from viewer.widgets.icons import themed_icon
            self._ico = lambda n, s=18: themed_icon(n, None, s)
            # 위 줄 — 되돌리기·다시 하기(앱 공용 라인 아이콘) | 찾아 바꾸기 · 전체 시간 밀기 · 용어로 고치기 … 줄 수
            top = QHBoxLayout()
            top.setSpacing(6)

            def ibtn(icon, tip, fn, name):
                b = QPushButton(self._ico(icon, 16), "", self)
                b.setFixedSize(28, 28)
                b.setToolTip(tip)
                b.setObjectName(name)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.clicked.connect(fn)
                top.addWidget(b)
                return b

            def tbtn(text, tip, fn, name):
                b = QPushButton(text, self)
                b.setToolTip(tip)
                b.setObjectName(name)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.clicked.connect(fn)
                top.addWidget(b)
                return b
            self.btn_undo = ibtn("undo", tr("되돌리기 (Ctrl+Z)"), self.undo, "subEditUndo")
            self.btn_redo = ibtn("redo", tr("다시 하기 (Ctrl+Y)"), self.redo, "subEditRedo")
            sep = QFrame(self)
            sep.setFrameShape(QFrame.Shape.VLine)
            sep.setFrameShadow(QFrame.Shadow.Sunken)
            top.addWidget(sep)
            tbtn(tr("찾아 바꾸기"), tr("찾아 바꾸기 (Ctrl+H)"), self.toggle_find, "subEditFind")
            tbtn(tr("전체 시간 밀기"), tr("자막이 소리보다 빠르거나 느리면 모든 줄을 한꺼번에 옮깁니다"), self.ask_shift, "subEditShift")
            tbtn(tr("용어로 고치기"), tr("비슷하게 잘못 들은 말을 내 단어장·전문 용어집의 말로 고칩니다"), lambda _c=False: self.fix_terms(), "subEditTerms")   # 261211-163: clicked(checked=False) 가 ask 로 들어가 묻지 않던 것
            self.cmb_pick = self.btn_together = self.cmb_partner = None
            if len(self._sides) >= 2:                 # 자막이 둘 이상 — 고칠 자막 고르기 · 두 자막 함께(261211-139)
                sep2 = QFrame(self)
                sep2.setFrameShape(QFrame.Shape.VLine)
                sep2.setFrameShadow(QFrame.Shadow.Sunken)
                top.addWidget(sep2)
                top.addWidget(QLabel(tr("자막"), self))
                self.cmb_pick = QComboBox(self)
                self.cmb_pick.setObjectName("subEditPick")
                self.cmb_pick.setToolTip(tr("고칠 자막 파일"))
                top.addWidget(self.cmb_pick)
                self.btn_together = QPushButton(tr("함께"), self)
                self.btn_together.setObjectName("subEditTogether")
                self.btn_together.setCheckable(True)
                self.btn_together.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self.btn_together.setToolTip(tr("두 자막을 나란히 보며 고칩니다 — 지우기·합치기·나누기·추가하기·시간은 두 자막에 함께, 저장도 둘 다"))
                top.addWidget(self.btn_together)
                self.cmb_partner = QComboBox(self)
                self.cmb_partner.setObjectName("subEditPartner")
                self.cmb_partner.setToolTip(tr("함께 볼 자막 파일"))
                self.cmb_partner.hide()
                top.addWidget(self.cmb_partner)
                self._fill_pickers()
                self.cmb_pick.currentIndexChanged.connect(self._pick_changed)
                self.btn_together.toggled.connect(self._together_toggled)
                self.cmb_partner.currentIndexChanged.connect(self._partner_changed)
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
            # 가운데: 왼쪽 영상, 오른쪽 목록 표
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
            self.btn_play = QPushButton(left)
            self.btn_play.setIcon(self._ico("play_line"))
            self.btn_play.setIconSize(QSize(18, 18))
            self.btn_play.setObjectName("subEditPlay")
            self.btn_play.setToolTip(tr("재생·멈춤 (Space)"))
            self.btn_play.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_play.clicked.connect(self.toggle)
            self.slider = QSlider(Qt.Orientation.Horizontal, left)
            self.slider.setObjectName("subEditSeek")
            self.slider.setRange(0, int(self.dur * 1000))
            self.slider.sliderMoved.connect(self._seek_user)
            self.lbl_time = QLabel("0:00.0", left)
            # '연속'(261211-133) — 켜져 있으면 고른·고치는 줄을 끝에서 시작으로 되풀이(기본 켬, 기억)
            # '연속'·'반복'(261211-133 — 사용자 결정 '하나만 켜짐'·'연속 기본') — 둘 다 끄면 고른 줄만 한 번 재생하고 멈춤
            self.btn_cont = QPushButton(tr("연속"), left)
            self.btn_cont.setObjectName("subEditCont")
            self.btn_cont.setToolTip(tr("켜면 고른 줄과 상관없이 목록을 이어서 재생합니다 — 고치는 동안 멈췄다가, 다 고치면 그 줄 처음부터 다시"))
            self.btn_loop = QPushButton(tr("반복"), left)
            self.btn_loop.setObjectName("subEditRepeat")
            self.btn_loop.setToolTip(tr("이 줄 반복 — 켜면 고른 줄(고치는 줄)만 끝에서 처음으로 되풀이해 재생합니다, 고치는 동안에도(조작 줄 '반복' 은 영상 전체)"))
            try:
                mode = mw._photo_prefs().get("video_subedit_play", "cont")
            except Exception:
                mode = "cont"
            for b_, m_ in ((self.btn_cont, "cont"), (self.btn_loop, "loop")):
                b_.setCheckable(True)
                b_.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b_.setChecked(mode == m_)
                b_.toggled.connect(lambda on, m=m_: self._mode_toggled(m, on))
            row.addWidget(self.btn_play)
            row.addWidget(self.slider, 1)
            row.addWidget(self.lbl_time)
            row.addWidget(self.btn_cont)
            row.addWidget(self.btn_loop)
            ll.addLayout(row)
            # 오른쪽 — 목록 표 + 단추 줄
            right = QWidget(sp)
            rl = QVBoxLayout(right)
            rl.setContentsMargins(0, 0, 0, 0)
            self.table = QTableWidget(0, 3, right)
            self.table.setObjectName("subEditTable")
            self.table.setHorizontalHeaderLabels([tr("시작"), tr("끝"), tr("내용")])
            self.table.verticalHeader().hide()
            self.table.setWordWrap(True)
            self.table.setTextElideMode(Qt.TextElideMode.ElideNone)   # 내용 끝을 '…' 로 숨기지 않는다(261211-141)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)   # Ctrl·Shift 로 여럿 — 합치기·지우기
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
                                       | QAbstractItemView.EditTrigger.SelectedClicked)   # 아무 글쇠로 열면 Space 재생과 겹친다
            self.table.installEventFilter(self)
            self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            from viewer.widgets.list_table import style_list_table
            style_list_table(self.table)                # 명함찾기 목록 표와 같은 꾸밈 — 격자선 없음·옅게 번갈아·고른 줄 회색(디자인 SOT §2.8, 261211-135)
            hh = self.table.horizontalHeader()
            hh.setSectionResizeMode(C_A, QHeaderView.ResizeMode.Fixed)
            hh.setSectionResizeMode(C_B, QHeaderView.ResizeMode.Fixed)
            hh.setSectionResizeMode(C_T, QHeaderView.ResizeMode.Stretch)
            self._time_cols()
            # 줄 높이는 내용 열 폭이 정해진 뒤 다시 잰다(디자인 SOT §2.8, 261211-133) — 자리 잡기 전 좁은 폭으로 재면 한 줄 글이 몇 줄 높이
            self._rows_timer = QTimer(self)
            self._rows_timer.setSingleShot(True)
            self._rows_timer.setInterval(30)            # 열 폭이 여러 번 바뀌어도 한 번만
            self._rows_timer.timeout.connect(self._rows_fit)
            self._fit_timer = QTimer(self)                   # 줄 높이 나눠 재기(261211-148) — 한 번에 FIT_TICK_S 만큼, 사이에 이벤트
            self._fit_timer.setSingleShot(True)
            self._fit_timer.setInterval(10)                 # 0 이 아닌 틈 — 사이에 입력·그리기(SOT 준수 ⑥)
            self._fit_timer.timeout.connect(self._fit_step)
            self._fit_next = 0
            self.table.verticalScrollBar().valueChanged.connect(lambda _v: self._fit_visible() if self._fit_timer.isActive() else None)
            self._time_resume = QTimer(self)                 # 연속 — 시각을 고치다 손을 떼면(700ms) 그 줄 처음부터 다시
            self._time_resume.setSingleShot(True)
            self._time_resume.setInterval(700)
            self._time_resume.timeout.connect(lambda: self.play_range(self.row()) if self.cont_on() and self.player is not None else None)
            hh.sectionResized.connect(lambda c, _o, _n: self._rows_timer.start() if c >= C_T else None)
            self._delegate = _TextDelegate(self)
            self.table.setItemDelegateForColumn(C_T, self._delegate)
            self.table.currentCellChanged.connect(lambda r, _c, pr, _pc: self._on_row(r) if r != pr else None)
            self.table.itemChanged.connect(self._on_item)
            self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)   # 줄 우클릭 — 나누기·합치기·지우기·추가하기(261211-133)
            self.table.customContextMenuRequested.connect(self._table_menu)
            rl.addWidget(self.table, 1)
            ops = QHBoxLayout()

            def obtn(text, tip, fn, name):
                b = QPushButton(text, right)
                b.setToolTip(tip)
                b.setObjectName(name)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)          # 내용 칸을 고치는 중에 눌러도 글자 커서가 남는다
                b.clicked.connect(fn)
                ops.addWidget(b)
                return b
            self.btn_add = obtn(tr("추가하기"), tr("지금 재생 자리를 시작으로 새 줄 — 끝 자리에서 '끝 설정'"), self.add_click, "subEditAdd")
            obtn(tr("나누기"), tr("내용 칸의 글자 커서 자리에서 이 줄을 둘로 나눕니다"), self.split, "subEditSplit")
            obtn(tr("합치기"), tr("고른 줄들을 하나로(Ctrl·Shift 로 여럿 고르기) — 하나만 골랐으면 다음 줄과"), self.merge, "subEditMerge")
            obtn(tr("지우기"), tr("고른 줄 모두 (Delete)"), self.delete, "subEditDelete")
            ops.addStretch(1)
            rl.addLayout(ops)
            sp.addWidget(left)
            sp.addWidget(right)
            sp.setStretchFactor(0, 5)
            sp.setStretchFactor(1, 6)
            root.addWidget(sp, 1)
            self.note = note = QLabel(tr("줄을 고르면 그 줄부터 재생합니다('연속' 은 목록을 이어서, '반복' 은 그 줄을 되풀이). 여러 줄은 Ctrl·Shift 로 골라 합치기·지우기, 우클릭으로 나누기·합치기·지우기·추가하기. 내용은 두 번 눌러 고치고 Enter 로 확정(Shift+Enter 줄바꿈). F11 전체 화면. 저장하면 같은 이름의 .srt 파일에 씁니다."), self)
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
            b_close.clicked.connect(self.reject)          # 닫기 한 길(261211-138)
            bot.addWidget(self.btn_save)
            bot.addWidget(b_close)
            root.addLayout(bot)
            for seq, fn in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+Shift+Z", self.redo),
                            ("Ctrl+H", self.toggle_find), ("Ctrl+F", self.toggle_find), ("Ctrl+S", self.save),
                            ("Delete", self._del_key)):
                sc = QShortcut(QKeySequence(seq), self)
                sc.activated.connect(fn)
            # 재생기 — 창마다 만들고 지우지 않고 하나를 다시 쓴다(§6.1, 261211-134 — 재생하던 재생기를 지우면 메인이 0.3~2.5초 섰다)
            self.player, self.audio, reused = _take_player(self.video)
            self._conns = []
            try:
                pic = mw._photo_prefs()
            except Exception:
                pic = {}
            self.audio.setVolume(max(0.0, min(1.0, float(pic.get("video_volume", 0.8)))))
            self.audio.setMuted(bool(pic.get("video_muted", False)))
            self.player.setVideoOutput(self.item)
            self._conns = [self.player.positionChanged.connect(self._on_pos),
                           self.player.durationChanged.connect(self._on_dur),
                           self.player.playbackStateChanged.connect(
                               lambda _s: self.btn_play.setIcon(self._ico("pause" if self.playing() else "play_line")))]
            from viewer import video_subs
            self._subs = video_subs.SubLayer(self._scene)    # 고치는 글이 곧바로 영상 위에
            self._layer()
            if not reused:                          # 다시 쓰는 재생기는 같은 동영상이 이미 들어 있다 — setSource 는 먼저 stop() 을 부른다(§6.1)
                self.player.setSource(QUrl.fromLocalFile(self.video))
            else:
                self._on_dur(self.player.duration())
            self.player.pause()
            self._fit()
            self._quiet = True                       # 처음 고름은 재생하지 않는다
            self._fill(keep=0 if self.cues else None)
            self._quiet = False
            self._buttons()

        # ── 목록 표 ──
        def _set_row(self, r, cue, ncol):
            for c, ms in ((C_A, cue[0]), (C_B, cue[1])):
                it = QTableWidgetItem(fmt_ms(ms))
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(r, c, it)
            for c in range(C_T, ncol):                  # 내용 칸(함께 보기면 둘 — 열 차례 = 줄 튜플 차례)
                it = QTableWidgetItem(cue[c] if c < len(cue) else "")
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(r, c, it)

        def _fill(self, keep=None):
            """표 = `self.cues`. 261211-145 C8: 표가 이미 같은 열로 그 앞 줄들을 보이고 있으면 **바뀐 가운데 줄만** 고친다
            (앞뒤 같은 줄은 그대로 — 한 줄 고침·나누기·합치기·지우기가 줄 수와 상관없이 빠르다. 실측 5000줄 1.76초 → `_review` 측정 기록)."""
            self._loading = True
            spin, self._spin_row = self._spin_row, -1
            ncol = self.table.columnCount()
            new = [tuple(c) for c in self.cues]
            old = self.__dict__.get("_shown")
            if old is not None and self.__dict__.get("_shown_ncol") == ncol and self.table.rowCount() == len(old):
                if 0 <= spin < self.table.rowCount():            # 시작·끝 단추 칸 — 종전 clearContents 가 지우던 것
                    for c in (C_A, C_B):
                        self.table.removeCellWidget(spin, c)
                n0, n1 = len(old), len(new)
                pre = 0
                while pre < min(n0, n1) and old[pre] == new[pre]:
                    pre += 1
                suf = 0
                while suf < min(n0, n1) - pre and old[n0 - 1 - suf] == new[n1 - 1 - suf]:
                    suf += 1
                for _k in range(n0 - pre - suf - (n1 - pre - suf)):     # 줄어든 만큼 가운데에서 지운다
                    self.table.removeRow(pre)
                for _k in range(n1 - pre - suf - (n0 - pre - suf)):     # 늘어난 만큼 가운데에 넣는다
                    self.table.insertRow(pre)
                for r in range(pre, n1 - suf):
                    self._set_row(r, new[r], ncol)
                    self.table.resizeRowToContents(r)
                if self._fit_timer.isActive():              # 나눠 재는 중 줄이 밀렸으면 바뀐 자리부터 다시(건너뛰는 줄 없게)
                    self._fit_next = min(self._fit_next, pre)
                else:
                    self._fit_next = n1
            else:
                self.table.clearContents()
                self.table.setRowCount(len(new))
                for r, cue in enumerate(new):
                    self._set_row(r, cue, ncol)
                self._rows_fit()                            # 많으면 보이는 줄만 곧바로, 나머지는 나눠서(261211-148)
            self._shown, self._shown_ncol = new, ncol
            self._loading = False
            self._layer()
            self.lbl_count.setText(tr("{n}줄").format(n=len(self.cues)))
            if keep is not None and self.cues:
                k = max(0, min(keep, len(self.cues) - 1))
                q, self._quiet = self._quiet, True
                try:
                    self.table.setCurrentCell(k, C_T)
                finally:
                    self._quiet = q
                self._place_spins(k)
            self._subs_now()

        def _layer(self, rows=None):
            """영상 위 자막 = 표의 글 — 함께 보기면 위 줄(고른 자막)·아래 줄(짝, §4.19 의 4) 함께(261211-139)."""
            rows = self.cues if rows is None else rows
            if self.partner is None:
                self._subs.files = [(self.sub_file or self.video, [(c[0], c[1], c[2]) for c in rows])]
                self._subs.index, self._subs.index2 = 0, None
            else:
                one, two = [(c[0], c[1], c[2]) for c in rows], [(c[0], c[1], c[3]) for c in rows]
                self._subs.files = [(self.sub_file, one), (self.partner, two)]
                self._subs.index, self._subs.index2 = 0, 1

        def _blank(self) -> tuple:
            return ("", "") if self.partner is not None else ("",)

        # ── 자막 고르기·두 자막 함께(261211-139) ──
        def _side_index(self, path) -> int:
            k = self._key(str(path)) if path else None
            for i, (f, _c) in enumerate(self._sides):
                if self._key(f) == k:
                    return i
            return -1

        def _default_partner(self):
            """처음 짝 — 번역 짝(§4.19 의 3), 고른 것이 번역이면 그 원본, 없으면 다음 파일."""
            from viewer import video_subs
            i = self._side_index(self.sub_file)
            if i < 0 or len(self._sides) < 2:
                return None
            j = video_subs.tr_index(self._sides, self.video, i)
            if j is None:
                o = video_subs.orig_index(self._sides, self.video, i)
                j = o if o != i else None
            if j is None:
                j = (i + 1) % len(self._sides)
            return self._sides[j][0]

        def _fill_pickers(self):
            if self.cmb_pick is None:
                return
            self._picking = True
            try:
                self.cmb_pick.clear()
                for f, _c in self._sides:
                    self.cmb_pick.addItem(Path(f).name, f)
                self.cmb_pick.setCurrentIndex(max(0, self._side_index(self.sub_file)))
                self.cmb_partner.clear()
                me = self._side_index(self.sub_file)
                for k, (f, _c) in enumerate(self._sides):
                    if k != me:
                        self.cmb_partner.addItem(Path(f).name, f)
                if self.partner is not None:
                    k = self.cmb_partner.findData(self._sides[self._side_index(self.partner)][0]) if self._side_index(self.partner) >= 0 else -1
                    self.cmb_partner.setCurrentIndex(max(0, k))
                self.btn_together.setChecked(self.partner is not None)
                self.cmb_partner.setVisible(self.partner is not None)
            finally:
                self._picking = False

        def _cues_of(self, path):
            i = self._side_index(path)
            return list(self._sides[i][1]) if i >= 0 else []

        def _set_cols(self):
            """표 열 — 하나면 시작·끝·내용, 함께면 시작·끝·<고른 자막>·<짝 자막>(머리글은 파일 이름)."""
            self.table.setColumnCount(4 if self.partner is not None else 3)
            labels = [tr("시작"), tr("끝")]
            if self.partner is None:
                labels.append(tr("내용"))
            else:
                labels += [Path(self.sub_file).name, Path(self.partner).name]
                self.table.setItemDelegateForColumn(C_T2, self._delegate)
                self.table.horizontalHeader().setSectionResizeMode(C_T2, QHeaderView.ResizeMode.Stretch)
            self.table.setHorizontalHeaderLabels(labels)
            self.table.horizontalHeader().setSectionResizeMode(C_T, QHeaderView.ResizeMode.Stretch)

        def _reload(self):
            """고른 자막(함께면 짝과 같은 시각끼리 짝지어)으로 표를 새로 — 되돌리기는 비운다."""
            self._end_add()
            self._close_editor()
            one = self._cues_of(self.sub_file)
            self.cues = pair_cues(one, self._cues_of(self.partner)) if self.partner is not None else norm(one)
            self._base = list(self.cues)
            self._undo.clear()
            self._redo.clear()
            self._dirty = False
            self._time_row = None
            self._set_cols()
            self._fill_pickers()
            self._refill(0 if self.cues else None)
            self._buttons()

        def _pick_changed(self, i):
            if self._picking or not 0 <= i < len(self._sides):
                return
            if not self._can_close():                    # 고친 것이 있으면 물음 — 취소면 그대로
                self._fill_pickers()
                return
            self.sub_file = self._sides[i][0]
            if self.partner is not None and self._side_index(self.partner) == i:
                self.partner = self._default_partner()
            self._reload()

        def _together_toggled(self, on):
            if self._picking:
                return
            if not self._can_close():
                self._fill_pickers()
                return
            self.partner = self._default_partner() if on else None
            self._reload()

        def _partner_changed(self, i):
            if self._picking or i < 0:
                return
            f = self.cmb_partner.itemData(i)
            if not f or (self.partner is not None and self._key(f) == self._key(self.partner)):
                return
            if not self._can_close():
                self._fill_pickers()
                return
            self.partner = f
            self._reload()

        def _subs_now(self):
            if self.player is not None:
                self._subs.set_text("")
                self._subs.update(self.player.position())

        def row(self) -> int:
            return self.table.currentRow()

        def checked(self) -> list:
            """고른 줄들(Ctrl·Shift 로 여럿 — 261211-133, 종전 체크 칸)."""
            return sorted({ix.row() for ix in self.table.selectionModel().selectedRows()})

        def set_checked(self, rows) -> None:
            from PyQt6.QtCore import QItemSelection, QItemSelectionModel
            sel = QItemSelection()
            m = self.table.model()
            for r in rows:
                if 0 <= r < self.table.rowCount():
                    sel.select(m.index(r, C_A), m.index(r, self.table.columnCount() - 1))
            self.table.selectionModel().select(sel, QItemSelectionModel.SelectionFlag.ClearAndSelect)

        def _time_cols(self):
            """시작·끝 열 = 가장 긴 시각 글 + 위·아래 단추 폭(261211-133 — 종전 고정 112px 는 너무 넓었다)."""
            top = self.dur if self.dur > 0 else 0.0
            sp = _TimeSpin(None, top, max(0.1, top))
            w = sp.sizeHint().width() + 2
            sp.deleteLater()
            hw = self.table.horizontalHeader().fontMetrics().horizontalAdvance(tr("시작")) + 16
            for c in (C_A, C_B):
                self.table.setColumnWidth(c, max(w, hw))

        def _rows_fit(self):
            """줄 높이를 다시 잰다 — 보이는 줄은 곧바로, 나머지는 나눠서(`_fit_step`, 261211-148: 5000줄 창 첫 열기 1.7초 정지 →
            한 번에 `FIT_TICK_S` 남짓). 줄 높이 재기는 줄마다 줄 바꿈 글 높이를 재는 일이라 표 전체를 한 번에 하면 줄 수에 비례해 메인이 선다."""
            tb = self.__dict__.get("table")
            if tb is None:
                return
            n = tb.rowCount()
            if n <= FIT_SYNC_MAX:
                tb.resizeRowsToContents()
                self._fit_next = n
                return
            self._fit_visible()
            self._fit_next = 0
            self._fit_timer.start()

        def _fit_visible(self):
            """보이는 줄(과 앞뒤 조금)만 곧바로 잰다 — 처음 열 때·나눠 재는 도중 끌어 내렸을 때."""
            tb = self.__dict__.get("table")
            if tb is None or tb.rowCount() == 0:
                return
            top = max(0, tb.rowAt(0))
            r, end = top, min(tb.rowCount(), top + 200)
            vh = tb.viewport().height()
            while r < end:
                tb.resizeRowToContents(r)
                if tb.rowViewportPosition(r) > vh:
                    break
                r += 1

        def _fit_step(self):
            tb = self.__dict__.get("table")
            if tb is None:
                return
            import time as _t
            n = tb.rowCount()
            r = self.__dict__.get("_fit_next", n)
            stop = _t.perf_counter() + FIT_TICK_S
            while r < n:
                tb.resizeRowToContents(r)
                r += 1
                if (r & 15) == 0 and _t.perf_counter() > stop:
                    break
            self._fit_next = r
            if r < n:
                self._fit_timer.start()

        def fit_pending(self) -> bool:
            """줄 높이를 아직 나눠 재는 중인가(검사용)."""
            return self._fit_timer.isActive()

        def changeEvent(self, e):
            from PyQt6.QtCore import QEvent
            if e.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange, QEvent.Type.StyleChange) \
                    and getattr(self, "table", None) is not None and not getattr(self, "_restyling", False):
                self._restyling = True                   # 테마를 바꾸면 표 꾸밈·시간 칸 색도(261211-135)
                try:
                    from viewer.widgets.list_table import style_list_table
                    style_list_table(self.table)
                    QTimer.singleShot(0, lambda: [self._tint_spin(s) for s in self.spins() if s is not None])   # 팔레트 바뀜이 다 지나간 뒤
                finally:
                    self._restyling = False
            super().changeEvent(e)

        def showEvent(self, e):
            super().showEvent(e)
            self._rows_timer.start()

        def _on_item(self, it):
            pass                                     # 체크는 그때그때 읽는다(합치기·지우기)

        def _on_row(self, i):
            if self._loading:
                return
            self._time_row = None
            # 시간 단추 칸은 누름이 끝난 뒤에 얹는다(261211-133) — 누르는 중에 그 칸에 얹으면 Ctrl+누르기 고르기가 곧바로 풀린다
            QTimer.singleShot(0, lambda: self._place_spins(self.row()))
            if 0 <= i < len(self.cues) and not self._follow and not self.__dict__.get("_quiet"):
                self.play_range(i)

        def _tint_spin(self, sp):
            """시간 칸 바탕·글 = 지금 테마의 고른 줄 색(공용 목록 표, 261211-135)."""
            from viewer.widgets.list_table import theme_colors
            c = theme_colors()
            pal = sp.palette()
            pal.setColor(QPalette.ColorRole.Base, QColor(c["sel"]))
            pal.setColor(QPalette.ColorRole.Text, QColor(c["sel_fg"]))
            sp.setPalette(pal)
            le = sp.lineEdit()
            if le is not None:                        # 안쪽 글 칸 — 앱 테마 QSS 가 팔레트를 덮으므로 칸 자체 QSS 로(단추는 앱 모양 그대로)
                le.setPalette(pal)
                css = "QLineEdit{background:%(sel)s;color:%(sel_fg)s;border:none;}" % c
                if le.styleSheet() != css:
                    le.setStyleSheet(css)

        def _place_spins(self, i):
            """고른 줄에만 시작·끝 위·아래 단추 칸(줄마다 늘 두면 긴 영상에서 무겁다)."""
            old = self._spin_row
            if old == i and old >= 0 and self.table.cellWidget(old, C_A) is not None:
                return
            if 0 <= old < self.table.rowCount():
                for c in (C_A, C_B):
                    self.table.removeCellWidget(old, c)
            self._spin_row = -1
            if not 0 <= i < len(self.cues):
                return
            top = self.dur if self.dur > 0 else 24 * 3600.0
            a, b = self.cues[i][0], self.cues[i][1]
            for c, ms, name in ((C_A, a, "subEditStart"), (C_B, b, "subEditEnd")):
                sp = _TimeSpin(None, ms / 1000.0, max(top, ms / 1000.0))
                sp.setObjectName(name)
                sp.setAutoFillBackground(True)        # 투명하면 고른 줄의 파란 강조가 단추 뒤로 비친다(261211-133, 디자인 SOT §2.8)
                sp.setBackgroundRole(QPalette.ColorRole.Base)
                sp.setFrame(False)                    # 고른 줄(회색)에 녹게 — 테두리 없이 바탕·글은 고른 줄 색(261211-135)
                self._tint_spin(sp)
                sp.valueChanged.connect(self._on_time)
                self.table.setCellWidget(i, c, sp)
            self._spin_row = i

        def spins(self):
            i = self._spin_row
            if i < 0:
                return None, None
            return self.table.cellWidget(i, C_A), self.table.cellWidget(i, C_B)

        # ── 되돌리기 ──
        def _push(self):
            self._undo.append((list(self.cues), self.row()))      # 함께 보기면 두 자막이 한 단계(261211-139)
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
            self._end_add()
            self._close_editor()
            self._redo.append((list(self.cues), self.row()))
            self.cues, r = self._undo.pop()
            self._time_row = None
            self._dirty = True
            self._refill(r)
            self._buttons()

        def redo(self):
            if not self._redo:
                return
            self._end_add()
            self._close_editor()
            self._undo.append((list(self.cues), self.row()))
            self.cues, r = self._redo.pop()
            self._time_row = None
            self._dirty = True
            self._refill(r)
            self._buttons()

        def _refill(self, keep):
            q, self._quiet = self._quiet, True
            try:
                self._fill(keep=keep)
            finally:
                self._quiet = q

        def _apply(self, cues, keep, adding=False):
            if not adding:
                self._end_add()
            self._close_editor()
            self._push()
            self.cues = cues
            self._time_row = None
            self._refill(keep)

        # ── 내용 칸 ──
        def _editing(self, ed, row, col=C_T):
            self._ed, self._ed_row, self._ed_col = ed, row, col
            if self.loop_on() and 0 <= row < len(self.cues):   # 반복 — 고치는 줄을 되풀이해 들으며 쓴다(261211-133)
                a, b = self.cues[row][0], self.cues[row][1]
                if not (self.playing() and (self._range_start, self._range_end) == (a, b)):
                    self.play_range(row)
            else:
                if self.playing():
                    self.player.pause()              # 쓰는 동안 영상은 멈춘다(연속도 — 다 고치면 그 줄 처음부터)
                self._range_end = self._range_start = None
                self._resume_row = row if self.cont_on() else -1
            ed.textChanged.connect(lambda e=ed, r=row, c=col: self._preview(r, e.toPlainText(), c))

        def _editor_gone(self, ed):
            if self._ed is ed:
                self._ed, self._ed_row = None, -1
                self._layer()
                self._subs_now()
                r, self._resume_row = self._resume_row, -1
                if self.cont_on() and 0 <= r < len(self.cues):   # 연속 — 고침이 끝났다: 그 줄 처음부터 다시(이어서 목록)
                    QTimer.singleShot(0, lambda rr=r: self.play_range(rr) if self.player is not None else None)

        def _preview(self, r, text, col=C_T):
            if 0 <= r < len(self.cues) and col < len(self.cues[r]):
                tmp = list(self.cues)
                c = tmp[r]
                tmp[r] = c[:col] + (text,) + c[col + 1:]
                self._layer(tmp)
                self._subs_now()

        def _close_editor(self, keep_text=False):
            """열린 내용 칸을 닫는다(표를 다시 채우기 전에) — `keep_text` 면 글을 그 줄에 먼저 넣는다(되돌리기 단계 없이)."""
            ed, r, col = self._ed, self._ed_row, getattr(self, "_ed_col", C_T)
            if ed is None:
                return
            if keep_text and 0 <= r < len(self.cues) and col < len(self.cues[r]) and ed.toPlainText() != self.cues[r][col]:
                c = self.cues[r]
                self.cues[r] = c[:col] + (ed.toPlainText(),) + c[col + 1:]
                self._dirty = True
                self._loading = True
                try:
                    it = self.table.item(r, col)
                    if it is not None:
                        it.setText(self.cues[r][col])
                finally:
                    self._loading = False
            self._ed, self._ed_row = None, -1
            try:
                self._delegate.closeEditor.emit(ed, QStyledItemDelegate.EndEditHint.NoHint)
            except RuntimeError:
                pass

        def _commit_text(self, r, text, col=C_T):
            if not 0 <= r < len(self.cues) or col >= len(self.cues[r]):
                return
            c = self.cues[r]
            if text == c[col]:
                return
            self._push()
            self.cues[r] = c[:col] + (text,) + c[col + 1:]
            self._loading = True
            try:
                it = self.table.item(r, col)
                if it is not None:
                    it.setText(text)
            finally:
                self._loading = False
            self.table.resizeRowToContents(r)
            self._layer()
            self._subs_now()

        def edit_text(self, r=None):
            r = self.row() if r is None else r
            it = self.table.item(r, C_T) if 0 <= r < self.table.rowCount() else None
            if it is not None:
                if self.row() != r:
                    q, self._quiet = self._quiet, True       # 쓰려고 고른 것 — 재생하지 않는다
                    try:
                        self.table.setCurrentCell(r, C_T)
                    finally:
                        self._quiet = q
                self.table.editItem(it)

        # ── 시간 칸 ──
        def _on_time(self, _v=None):
            if self._loading:
                return
            i = self._spin_row
            sa, sb = self.spins()
            if not 0 <= i < len(self.cues) or sa is None:
                return
            a, b = int(round(sa.value() * 1000)), int(round(sb.value() * 1000))
            if b <= a:
                b = a + MIN_MS
            _a, _b, rest = self.cues[i][0], self.cues[i][1], self.cues[i][2:]
            if (a, b) == (_a, _b):
                return
            if self._time_row != i:
                self._push()
                self._time_row = i
            new = list(self.cues)
            new[i] = (a, b) + rest                   # 함께 보기면 두 자막의 시각이 함께(261211-139)
            new = norm(new)
            k = new.index((a, b) + rest)
            self.cues = new
            self._dirty = True
            if k == i:                               # 차례 그대로 — 칸을 다시 만들지 않는다(누르고 있는 단추가 살아 있게)
                self._loading = True
                try:
                    self.table.item(i, C_A).setText(fmt_ms(a))
                    self.table.item(i, C_B).setText(fmt_ms(b))
                    if b != int(round(sb.value() * 1000)):
                        sb.setValue(b / 1000.0)
                finally:
                    self._loading = False
                self._layer()
            else:                                    # 차례가 바뀜 — 신호를 보낸 칸을 지우게 되므로 다음 차례에 다시 채운다
                QTimer.singleShot(0, lambda kk=k: (self._refill(kk), setattr(self, "_time_row", kk)))
            if self.loop_on() and self._range_end is not None and self.playing():   # 반복 — 바뀐 범위로(261211-133)
                self._range_start, self._range_end = a, b
                if not a <= self.player.position() < b:
                    self.player.setPosition(a)
            elif self.cont_on():                     # 연속 — 시각을 고치는 동안 멈춤, 손을 떼면(잠시 뒤) 그 줄 처음부터
                if self.playing():
                    self.player.pause()
                self.seek(a)
                self._time_resume.start()
            elif not self.playing():
                self.seek(a)

        # ── 줄 일 ──
        def add_click(self):
            """'추가하기' → 지금 자리를 시작으로 새 줄·단추는 '끝 설정' → 누르면 그때를 끝으로, 내용 칸을 연다."""
            if self.player is None:
                return
            ms = int(self.player.position())
            if self._adding is None:
                row = (ms, ms + MIN_MS) + self._blank()       # 함께 보기면 두 칸 빈 줄(261211-139)
                new = norm(list(self.cues) + [row])
                k = max(i for i, c in enumerate(new) if c == row)
                self._apply(new, k, adding=True)
                self._adding = ms
                self.btn_add.setText(tr("끝 설정"))
                self.btn_add.setToolTip(tr("지금 재생 자리를 이 줄의 끝으로 — 그 뒤 내용을 씁니다"))
                self._range_end = self._range_start = None
                if not self.playing():
                    self.player.play()
                return
            start = self._adding
            hit = [i for i, c in enumerate(self.cues) if c[0] == start and not any(c[2:])]
            self._end_add()
            if not hit:
                return
            i = hit[0]
            end = max(ms, start + MIN_MS)
            if self.playing():
                self.player.pause()
            new = list(self.cues)
            new[i] = (start, end) + self._blank()
            new = norm(new)
            self.cues = new                           # 추가와 한 되돌리기 단계
            self._dirty = True
            k = new.index((start, end) + self._blank())
            self._refill(k)
            QTimer.singleShot(0, lambda kk=k: self.edit_text(kk))

        def _end_add(self):
            if self._adding is not None:
                self._adding = None
                self.btn_add.setText(tr("추가하기"))
                self.btn_add.setToolTip(tr("지금 재생 자리를 시작으로 새 줄 — 끝 자리에서 '끝 설정'"))

        def split(self):
            i = self.row()
            if not 0 <= i < len(self.cues):
                return
            ed = self._ed if self._ed_row == i else None
            if ed is not None:
                col = getattr(self, "_ed_col", C_T)
                text = ed.toPlainText()
                cur = ed.textCursor()
                pos = cur.selectionStart() if cur.hasSelection() else cur.position()   # 글을 골랐으면 고른 글 앞에서(261211-133)
            else:
                col = C_T2 if (self.partner is not None and not self.cues[i][2].strip()) else C_T
                text = self.cues[i][col]
                pos = _mid(text)
            at = self.player.position() if self.player is not None else None
            base = list(self.cues)
            c = base[i]
            base[i] = c[:col] + (text,) + c[col + 1:]
            new = split_cue(base, i, pos, at, col)            # 함께 보기면 짝 칸 글은 같은 비율로(261211-139)
            if new != base:
                self._apply(new, i + 1)
            elif ed is not None:
                self.mw.status.showMessage(tr("나눌 수 없습니다 — 글자 커서를 글 가운데에 두세요(한 줄은 0.3초 이상)."), 5000)

        # ── 우클릭 메뉴(261211-133, 사용자 지시 '텍스트에서 마우스 옵션으로 나누기 등 … 합치기, 지우기, 추가하기도') ──
        def _ops_menu(self, m):
            from PyQt6.QtGui import QAction
            n = len(self.checked())
            for name, text, fn, on in (
                    ("subEditMenuSplit", tr("여기서 나누기"), self.split, 0 <= self.row() < len(self.cues)),
                    ("subEditMenuMerge", tr("고른 줄 합치기") if n >= 2 else tr("다음 줄과 합치기"), self.merge,
                     n >= 2 or 0 <= self.row() < len(self.cues) - 1),
                    ("subEditMenuDelete", tr("고른 줄 지우기"), self.delete, n >= 1),
                    ("subEditMenuAdd", self.btn_add.text(), self.add_click, self.player is not None)):
                a = QAction(text, m)
                a.setObjectName(name)
                a.setEnabled(bool(on))
                a.triggered.connect(lambda _c=False, f=fn: QTimer.singleShot(0, f))   # 칸을 닫는 일은 메뉴가 끝난 뒤(§4.17 ★)
                m.addAction(a)
            return m

        def _table_menu(self, p):
            from PyQt6.QtWidgets import QMenu
            if self.table.indexAt(p).row() < 0:
                return
            m = QMenu(self)
            m.setObjectName("subEditRowMenu")
            self._ops_menu(m)
            from viewer.modal_util import run_menu
            run_menu(m, self.table.viewport().mapToGlobal(p))   # 우클릭마다 새 메뉴 — 닫으면 지운다(-150 C1·-160 한 길)

        def _editor_menu(self, ed, p):
            """내용 칸 우클릭 — 글을 고르지 않았으면 누른 자리로 글자 커서를 옮긴다(그 자리에서 나누기)."""
            cur = ed.textCursor()
            if not cur.hasSelection():
                ed.setTextCursor(ed.cursorForPosition(p))
            m = ed.createStandardContextMenu()
            m.setObjectName("subEditTextMenu")
            m.addSeparator()
            self._ops_menu(m)
            from viewer.modal_util import run_menu
            run_menu(m, ed.viewport().mapToGlobal(p))

        def merge(self):
            rows = self.checked()
            if len(rows) >= 2:
                take = [self.cues[r] for r in rows]
                a = min(c[0] for c in take)
                b = max(c[1] for c in take)
                texts = tuple(" ".join(c[k].strip() for c in take if c[k].strip()) for k in range(2, len(take[0])))   # 칸마다(261211-139)
                rest = [c for r, c in enumerate(self.cues) if r not in set(rows)]
                new = norm(rest + [(a, b) + texts])
                self._apply(new, new.index((a, b) + texts))
                return
            i = self.row()
            new = merge_next(self.cues, i)
            if new != self.cues:
                self._apply(new, i)

        def delete(self):
            rows = self.checked() or ([self.row()] if 0 <= self.row() < len(self.cues) else [])
            if not rows:
                return
            drop = set(rows)
            new = [c for r, c in enumerate(self.cues) if r not in drop]
            self._apply(new, min(rows))

        def _del_key(self):
            fw = self.focusWidget()
            if isinstance(fw, (QLineEdit, QPlainTextEdit, QAbstractSpinBox)):
                return
            self.delete()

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
                q, self._quiet = self._quiet, True
                try:
                    self.table.setCurrentCell(i, C_T)
                finally:
                    self._quiet = q
                self.seek(self.cues[i][0])

        def fix_terms(self, ask: bool = True) -> int:
            """§4.18 단어장 용어로 고치기 — 배경에서 맞추고, 고칠 곳을 보여 준 뒤 한꺼번에(되돌리기 됨)."""
            from viewer import video_edit, video_terms
            self._close_editor(keep_text=True)
            snap = [(c[0], c[1], c[2]) for c in self.cues]     # 고른 자막 칸만(261211-139)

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
            new = [n + c[3:] for n, c in zip(new, self.cues)]   # 함께 보기면 짝 칸은 그대로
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
            self._close_editor(keep_text=True)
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
                self.player.pause()                  # 범위는 남긴다 — 다시 누르면 이어서(연속이면 그 줄을 되풀이)
                return
            if self._range_end is not None and self.loop_on() and self._range_start is not None:
                if not self._range_start <= self.player.position() < self._range_end:
                    self.player.setPosition(self._range_start)
            else:
                self._range_end = self._range_start = None
            self._time_resume.stop()
            self.player.play()

        def play_range(self, i):
            """줄을 고르면 그 줄 처음부터 재생 — 반복이면 그 줄을 되풀이, 연속이면 목록을 이어서, 둘 다 꺼져 있으면 그 줄 끝에서 멈춤."""
            if self.player is None or not 0 <= i < len(self.cues):
                return
            a, b = self.cues[i][0], self.cues[i][1]
            self._time_resume.stop()
            self.seek(a)
            if self.cont_on():
                self._range_start = self._range_end = None
            else:
                self._range_start, self._range_end = a, b
            self.player.play()

        def loop_on(self) -> bool:
            return self.btn_loop.isChecked()

        def cont_on(self) -> bool:
            return self.btn_cont.isChecked()

        def play_mode(self) -> str:
            return "loop" if self.loop_on() else ("cont" if self.cont_on() else "once")

        def _mode_toggled(self, mode, on):
            """연속·반복은 하나만(둘 다 끌 수는 있다) — 고른 것을 기억(`picture.video_subedit_play`)."""
            if on:
                other = self.btn_loop if mode == "cont" else self.btn_cont
                if other.isChecked():
                    other.blockSignals(True)
                    other.setChecked(False)
                    other.blockSignals(False)
            m = self.play_mode()
            if m == "cont":                           # 이어 재생 — 줄 범위를 거둔다
                self._range_start = self._range_end = None
            try:
                self.mw._photo_prefs()["video_subedit_play"] = m
            except Exception:
                pass

        def _seek_user(self, ms):
            self._range_end = self._range_start = None
            self.seek(ms)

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
                self._time_cols()
                for sp_ in self.spins():
                    if sp_ is not None:
                        sp_.setMaximum(max(self.dur, sp_.value()))

        def _on_pos(self, ms):
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True)
                self.slider.setValue(int(ms))
                self.slider.blockSignals(False)
            self.lbl_time.setText(fmt_time_s(ms))
            self._subs.update(ms)
            if self._range_end is not None and self.playing() and ms >= self._range_end:
                if self.loop_on() and self._range_start is not None:   # 반복 — 처음으로 되돌아가 되풀이(261211-133)
                    self.player.setPosition(self._range_start)
                    return
                self._range_end = self._range_start = None
                self.player.pause()
                return
            if self.playing() and self._range_end is None and self._ed is None:   # 재생을 따라 지금 줄을 고른다(자리는 옮기지 않는다)
                k = cue_at(self.cues, int(ms))
                if k is not None and k != self.row() and len(self.checked()) <= 1:   # 여러 줄을 골라 두었으면 고름을 깨지 않는다
                    self._follow = True
                    try:
                        self.table.setCurrentCell(k, C_T)
                    finally:
                        self._follow = False

        def eventFilter(self, obj, e):
            if e.type() == QEvent.Type.Resize and obj is self.view.viewport():
                self._fit()
            elif obj is self.__dict__.get("table") and e.type() == QEvent.Type.KeyPress and self._ed is None:
                if e.key() == Qt.Key.Key_Space:                  # 표가 Space 를 고르기로 먹지 않게 — 재생·멈춤
                    self.toggle()
                    return True
                if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):   # 고른 줄의 내용을 쓴다
                    self.edit_text()
                    return True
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
            if self.__dict__.get("table") is not None:
                self._rows_timer.start()

        def toggle_full(self):
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()

        def keyPressEvent(self, e):
            if e.key() == Qt.Key.Key_Escape and self.isFullScreen():
                self.toggle_full()                    # 전체 화면에서 Esc 는 창을 닫지 않고 돌아온다
                return
            typing = isinstance(self.focusWidget(), (QLineEdit, QPlainTextEdit, QAbstractSpinBox))
            if not typing and e.key() == Qt.Key.Key_Space:
                self.toggle()
                return
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not typing:
                return                                # 기본 단추로 창이 닫히지 않게
            super().keyPressEvent(e)

        # ── 저장·닫기 ──
        def save(self) -> bool:
            self._close_editor(keep_text=True)
            one, two = unpair(self.cues) if self.partner is not None else ([(c[0], c[1], c[2]) for c in self.cues], None)
            old = self.sub_file
            dst = save_target(self.video, self.sub_file)
            st, val = save(self.mw, one, dst)
            if st != "ok":
                QMessageBox.warning(self, tr("자막 저장"), tr("저장하지 못했습니다: {e}").format(e=val))
                return False
            self.saved_to = Path(str(val))
            self.sub_file = str(self.saved_to)
            self._remember(old, self.sub_file, one)
            if two is not None:                              # 함께 보기 — 짝 자막도(261211-139, 사용자 결정 '두 파일 함께 저장')
                old2 = self.partner
                st, val = save(self.mw, two, partner_target(self.partner))
                if st != "ok":
                    QMessageBox.warning(self, tr("자막 저장"), tr("저장하지 못했습니다: {e}").format(e=val))
                    return False
                self.saved_also = Path(str(val))
                self.partner = str(self.saved_also)
                self._remember(old2, self.partner, two)
                self._fill_pickers()
                self.mw.status.showMessage(tr("자막 두 개를 저장했습니다: {a} · {b}").format(
                    a=self.saved_to.name, b=self.saved_also.name), 6000)
            else:
                self._fill_pickers()
                self.mw.status.showMessage(tr("자막을 저장했습니다: {name}").format(name=self.saved_to.name), 6000)
            self._dirty = False
            from viewer import video_terms
            base, self._base = self._base, list(self.cues)
            video_terms.offer_learn(self.mw, [(c[0], c[1], c[2]) for c in base],
                                    [(c[0], c[1], c[2]) for c in self.cues], self)   # §4.18: 고친 말을 내 단어장에 넣을지(고른 자막만)
            return True

        def _remember(self, old, new, cues):
            """저장한 글을 옆 자막 목록에도(다른 자막으로 바꿨다 돌아와도 고친 글) — `.srt` 가 아니던 것은 새 파일로 바뀐다."""
            i = self._side_index(old)
            if i >= 0:
                self._sides[i] = (str(new), list(cues))
            elif self._side_index(new) < 0:
                self._sides.append((str(new), list(cues)))

        def _can_close(self) -> bool:
            """닫아도 되나 — 고치던 칸은 확정, 저장 안 한 고침이 있으면 묻는다(취소면 False)."""
            if self._ed is not None:
                self._close_editor(keep_text=True)
            if not self._dirty:
                return True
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
                    return False
            elif b is not b_drop:
                return False
            self._dirty = False
            return True

        def reject(self):
            """[닫기]·Esc·제목 줄 X(아래 closeEvent) 가 모두 지나는 한 길(261211-138) — 물어 본 뒤 재생기를 놓고 창을 닫는다.
            종전에는 reject 가 close() 를 불렀는데, 모달 창의 QDialog.closeEvent 가 다시 reject 를 불러(이미 닫는 중이라 close 는 무시)
            창이 그대로 남았다 — 재생기만 놓여 멈춘 창이 됐다."""
            if not self._can_close():
                return
            self.release()
            super().reject()

        def closeEvent(self, e):
            e.ignore()                              # 제목 줄 X — 닫기는 reject 한 길로(모달이면 QDialog 가 reject 를 부르지만, 모달이 아니어도 같게)
            if self.isVisible():
                self.reject()
            else:
                self.release()                      # 띄우지 않은 창 — 재생기만 놓는다

        def release(self):
            p, a = self.player, getattr(self, "audio", None)
            self.player = self.audio = None
            self._range_end = self._range_start = None
            if p is not None:
                for c in self.__dict__.get("_conns") or ():
                    try:
                        p.disconnect(c)
                    except (TypeError, RuntimeError):
                        pass
                self._conns = []
                _give_back(p, a, self.video)

    return SubEditDialog


_POOL = []        # 쉬는 편집 창 재생기 [(재생기, 소리 출력, 동영상 경로)] — 하나만


def _take_player(video: str):
    """편집 창 재생기 — 같은 동영상을 열어 둔 채 쉬는 것이 있으면 그대로 다시 쓰고(정리 없음), 아니면 새로 만든다.
    다른 동영상이 들어 있는 쉬는 재생기는 놓는다(`drop_player` — 멈춘 것이라 파이썬이 FFmpeg 를 기다리지 않는다)."""
    from PyQt6 import sip
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PyQt6.QtWidgets import QApplication
    from viewer.pathutil import norm_key
    from viewer.video_player import _DYING, drop_player
    while _POOL:
        p, a, v = _POOL.pop()
        if sip.isdeleted(p) or sip.isdeleted(a):
            continue
        if p in _DYING:
            _DYING.remove(p)
        if v is not None and norm_key(v) == norm_key(video) and not p.source().isEmpty():
            return p, a, True
        drop_player(p, a)
    app = QApplication.instance()
    p, a = QMediaPlayer(app), QAudioOutput(app)
    p.setAudioOutput(a)
    return p, a, False


def _give_back(p, a, video: str) -> None:
    """닫은 편집 창의 재생기를 쉬게 한다(261211-134, 동영상 보기 SOT §6.1) — 지우지도 소스를 비우지도 않는다.
    재생하던 FFmpeg 재생기를 지우거나 소스를 비우면(정리) 메인이 0.3~2.5초 섰다(실측 — '자막 수정하고 나서 응답 없음').
    멈춤(pause)만 하고 그 동영상을 열어 둔 채 둔다 — 같은 동영상 편집 창을 다시 열면 그대로 쓴다.
    동영상 파일 손잡이는 쥐고 있으므로 `_DYING` 에 올려 파일 작업 앞(`drop_player(free_now=True)`)에 함께 놓게 한다."""
    from PyQt6 import sip
    from viewer.video_player import _DYING
    if sip.isdeleted(p):
        return
    try:
        p.pause()
    except RuntimeError:
        return
    _POOL[:] = [x for x in _POOL if x[0] is not p]
    if _POOL:                                     # 쉬는 것은 하나만 — 먼저 쉬던 것을 놓는다
        from viewer.video_player import drop_player
        op, oa, _v = _POOL.pop()
        drop_player(op, oa)
    _POOL.append((p, a, str(video)))
    if p not in _DYING:
        _DYING.append(p)


def release_pool(keep=None) -> int:
    """쉬는 편집 창 재생기를 놓는다 — `keep`(동영상 경로)을 열어 둔 것만 남긴다(261211-145 C9: 본문이 다른 파일로 가면
    그 동영상 손잡이를 쥘 까닭이 없다 — 종전에는 파일 작업 앞에서만 놓아 탐색기에서 지우기·옮기기가 막혔다). 놓은 수."""
    from PyQt6 import sip
    from viewer.pathutil import norm_key
    from viewer.video_player import drop_player
    n = 0
    for x in list(_POOL):
        p, a, v = x
        if keep is not None and v is not None and norm_key(v) == norm_key(str(keep)) and not sip.isdeleted(p):
            continue
        _POOL.remove(x)
        if not sip.isdeleted(p):
            drop_player(p, a)                     # deleteLater 만 — 이벤트 고리에서 지워지며 손잡이를 놓는다(메인 0.02초, §6.1)
            n += 1
    return n


def _mid(text: str) -> int:
    """글 가운데에 가장 가까운 띄어쓰기 자리(없으면 가운데) — 내용 칸을 열지 않고 나눌 때."""
    n = len(text)
    if n < 2:
        return n
    m = n // 2
    sp = [i for i, ch in enumerate(text) if ch.isspace()]
    return min(sp, key=lambda i: abs(i - m)) if sp else m


def fmt_time_s(ms) -> str:
    from viewer.video_edit import fmt_time
    return fmt_time(int(ms) / 1000.0)


def dialog_base():
    """편집 창 클래스(자막 만들기 창이 물려받는다 — §4.20, 261211-142)."""
    global _CLS
    if _CLS is None:
        _CLS = _dialog_class()
    return _CLS


def SubEditDialog(*a, **k):
    return dialog_base()(*a, **k)


def ui_edit(mw, pb, row=None) -> Path | None:
    """CC 메뉴 '자막 편집' — 본문 재생기 `pb` 가 고른 옆 자막 파일을 창에서 고친다. 저장했으면 그 경로.
    `row` — 처음 고를 줄(261211-132: 텍스트 창 시각 여백에서 열 때 그 줄)."""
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
    dlg = SubEditDialog(mw, pb.path, f, cues, dur, sides=list(pb._side_subs))   # 261211-139: 옆 자막이 둘 이상이면 고르기·함께
    if row is not None and 0 <= int(row) < len(dlg.cues):
        dlg._refill(int(row))
    try:
        modal_util.run_modal(dlg)
        saved = dlg.saved_to
    finally:
        dlg.release()
    if saved is not None:
        video_edit._subs_refresh(mw, pb.path, saved)
    return saved
