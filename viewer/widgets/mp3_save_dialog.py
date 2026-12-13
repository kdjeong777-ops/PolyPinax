# -*- coding: utf-8 -*-
"""261211-41(영상·음성 SOT §1.17, 사용자 지시·결정): 읽기 저장 창 — 읽을 글·범위·나누기·음성을 한 창에서.

사용자 지시: "읽기 저장 아이콘을 클릭시 창을 띄워 원문/번역문의 읽기 저장, 전체, 일부 페이지 범위 선택, 책갈피 중 일부 선택,
저장 음성 모드 등의 선택이 가능하도록 수정". 결정: 범위 셋 + 나누기 따로 · 원문·번역문·원문+번역문 · 엔진·목소리·빠르기 ·
고른 값 기억(쪽 범위·책갈피는 빼고).

창은 목차·성우 이름만 받는다(메인, 가볍다). 구간 계산은 Qt 없는 함수(`toc_ranges`·`build_sections`)라 검사가 바로 부른다.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGroupBox, QRadioButton, QLineEdit, QLabel,
                             QComboBox, QTreeWidget, QTreeWidgetItem, QDialogButtonBox, QButtonGroup)

from viewer.i18n import tr, tr_noop

SOURCES = (tr_noop("원문"), tr_noop("번역문"), tr_noop("원문+번역문"))
SRC_ORIG, SRC_TR, SRC_BOTH = SOURCES   # 값 = 한글 키(설정 mp3_save.source), 표시만 tr()
MAX_SPLIT = 3                                                            # 나누기 단계 상한(종전 1~3단계와 같다)


# ── 구간 계산(Qt 없음) ───────────────────────────────────────────────
def toc_ranges(toc, page_count: int) -> list:
    """get_toc(simple=True) [(단계, 제목, 쪽1)] → [(단계, 제목, 시작0, 끝0 exclusive)] — 책갈피 하나의 쪽 =
    시작 쪽부터 같거나 높은(숫자가 작거나 같은) 단계의 다음 책갈피 앞까지(없으면 끝까지). 최소 한 쪽."""
    n = max(1, int(page_count))
    items = [(int(lv), str(t), max(0, min(n - 1, int(pg) - 1))) for lv, t, pg, *_ in (toc or [])]
    out = []
    for i, (lv, t, p0) in enumerate(items):
        end = n
        for lv2, _t2, p2 in items[i + 1:]:
            if lv2 <= lv:
                end = p2
                break
        out.append((lv, t, p0, max(end, p0 + 1)))
    return out


def level_sections(toc, page_count: int, level: int):
    """그 단계 이하 책갈피로 나눈 구간 [(제목, 시작0, 끝0)] — 첫 책갈피 앞 쪽은 첫 구간에 넣지 않는다(`StudyMixin._doc_sections` 도 이 함수).
    그 단계 이하 책갈피가 없으면 None."""
    n = max(1, int(page_count))
    pts = []
    for lv, t, pg, *_ in (toc or []):
        if int(lv) <= int(level):
            pts.append((max(0, min(n - 1, int(pg) - 1)), str(t)))
    if not pts:
        return None
    pts.sort(key=lambda x: x[0])
    secs = []
    for i, (p0, t) in enumerate(pts):
        end = pts[i + 1][0] if i + 1 < len(pts) else n
        secs.append((t, p0, max(end, p0 + 1)))
    return secs


def build_sections(toc, page_count: int, pages, split: int, stem: str) -> list:
    """[(이름 줄기, 제목, [쪽0…])] — `pages` 는 범위 쪽(None = 전체), `split` 0 = 한 파일, 1~3 = 그 단계 책갈피마다.
    빈 구간은 뺀다. 이름 줄기는 종전처럼 `01_제목`(번호 폭은 구간 수에 맞춤), 한 파일이면 `stem`."""
    n = max(1, int(page_count))
    want = list(range(n)) if pages is None else sorted({int(p) for p in pages if 0 <= int(p) < n})
    if not want:
        return []
    secs = level_sections(toc, n, split) if int(split or 0) > 0 else None
    if not secs:
        return [(stem, stem, want)]
    keep = set(want)
    parts = []
    for t, p0, p1 in secs:
        pp = [p for p in range(p0, p1) if p in keep]
        if pp:
            parts.append((t, pp))
    width = max(2, len(str(len(parts))))
    return [("%0*d_%s" % (width, i + 1, t), t, pp) for i, (t, pp) in enumerate(parts)]


def marks_pages(ranges, checked_idx) -> list:
    """체크한 책갈피(toc_ranges 의 번호)들의 쪽을 합친 목록."""
    out = set()
    for i in checked_idx:
        _lv, _t, p0, p1 = ranges[i]
        out.update(range(p0, p1))
    return sorted(out)


# ── 창 ──────────────────────────────────────────────────────────────
class Mp3SaveDialog(QDialog):
    """읽기 저장 창. `options()` = {source, pages(None=전체), split, engine, sid, voice, rate}."""

    def __init__(self, parent=None, *, toc=(), page_count: int = 1, sapi_voices=(), neural_ok: bool = False,
                 neural_labels=(), init: dict = None):
        super().__init__(parent)
        self.setObjectName("mp3_save_dialog")
        self.setWindowTitle(tr("읽기 저장"))
        self._n = max(1, int(page_count))
        self._toc = list(toc or [])
        self._ranges = toc_ranges(self._toc, self._n)
        init = dict(init or {})
        lay = QVBoxLayout(self)

        # 읽을 글
        g_src = QGroupBox(tr("읽을 글"))
        sl = QHBoxLayout(g_src)
        self._src_btns = {}
        self._src_grp = QButtonGroup(self)
        for key in SOURCES:
            rb = QRadioButton(tr(key))
            rb.setObjectName("mp3_src_" + str(SOURCES.index(key)))
            self._src_grp.addButton(rb)
            self._src_btns[key] = rb
            sl.addWidget(rb)
        sl.addStretch(1)
        self._src_btns.get(init.get("source"), self._src_btns[SRC_ORIG]).setChecked(True)
        lay.addWidget(g_src)

        # 범위 — 형식 변환 창과 같은 꼴(같은 글)
        g_rng = QGroupBox(tr("범위"))
        rl = QVBoxLayout(g_rng)
        self.rb_all = QRadioButton(tr("문서 전체"))
        row = QHBoxLayout()
        self.rb_range = QRadioButton(tr("쪽 범위"))
        self.ed_range = QLineEdit()
        self.ed_range.setObjectName("mp3_range")
        self.ed_range.setPlaceholderText(tr("예: 3-12 또는 1,4,7-9"))
        self.ed_range.textEdited.connect(lambda _t: self.rb_range.setChecked(True))
        row.addWidget(self.rb_range); row.addWidget(self.ed_range, 1)
        self.rb_marks = QRadioButton(tr("책갈피 고르기"))
        self.tree = QTreeWidget()
        self.tree.setObjectName("mp3_marks")
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(160)
        self._items = []
        parents = []                                   # 단계별 마지막 항목
        for i, (lv, t, p0, p1) in enumerate(self._ranges):
            while parents and parents[-1][0] >= lv:
                parents.pop()
            it = QTreeWidgetItem([t])
            it.setData(0, Qt.ItemDataRole.UserRole, i)
            it.setToolTip(0, tr("{a}~{b}쪽").format(a=p0 + 1, b=p1))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            (parents[-1][1].addChild(it) if parents else self.tree.addTopLevelItem(it))
            parents.append((lv, it))
            self._items.append(it)
        self.tree.expandToDepth(0)
        self.tree.itemChanged.connect(lambda *_a: self.rb_marks.setChecked(True))
        rl.addWidget(self.rb_all); rl.addLayout(row); rl.addWidget(self.rb_marks); rl.addWidget(self.tree)
        has_toc = bool(self._ranges)
        self.rb_marks.setEnabled(has_toc); self.tree.setEnabled(has_toc); self.tree.setVisible(has_toc)
        self.rb_all.setChecked(True)                  # 범위는 기억하지 않는다(사용자 결정) — 늘 문서 전체에서
        lay.addWidget(g_rng)

        # 나누기
        g_split = QGroupBox(tr("나누기"))
        pl = QHBoxLayout(g_split)
        self.rb_split = QRadioButton(tr("책갈피 단계마다 한 파일"))
        self.cb_level = QComboBox()
        self.cb_level.setObjectName("mp3_split_level")
        maxlv = min(MAX_SPLIT, max((int(r[0]) for r in self._ranges), default=0))
        for lv in range(1, maxlv + 1):
            self.cb_level.addItem(tr("{i}단계").format(i=lv), lv)
        self.cb_level.currentIndexChanged.connect(lambda _i: self.rb_split.setChecked(True))
        self.rb_one = QRadioButton(tr("한 파일로"))
        pl.addWidget(self.rb_split); pl.addWidget(self.cb_level); pl.addSpacing(12); pl.addWidget(self.rb_one); pl.addStretch(1)
        sp = int(init.get("split", 1) if init.get("split") is not None else 1)
        if maxlv < 1:
            self.rb_split.setEnabled(False); self.cb_level.setEnabled(False)
            self.rb_one.setChecked(True)
        elif sp <= 0:
            self.rb_one.setChecked(True)
        else:
            self.cb_level.setCurrentIndex(min(sp, maxlv) - 1)
            self.rb_split.setChecked(True)
        lay.addWidget(g_split)

        # 음성 — 이 저장에만(읽기 설정은 그대로)
        g_v = QGroupBox(tr("음성"))
        vl = QHBoxLayout(g_v)
        self.cb_engine = QComboBox(); self.cb_engine.setObjectName("mp3_engine")
        if neural_ok:
            self.cb_engine.addItem(tr("자연 음성"), "neural")
        self.cb_engine.addItem(tr("Windows 음성"), "sapi")
        self.cb_voice = QComboBox(); self.cb_voice.setObjectName("mp3_voice")
        self.cb_rate = QComboBox(); self.cb_rate.setObjectName("mp3_rate")
        from viewer.widgets.read_aloud import RATES
        for label, rate in RATES:
            self.cb_rate.addItem(tr(label), rate)
        self._sapi = list(sapi_voices or [])
        self._neural_labels = list(neural_labels or [])
        vl.addWidget(QLabel(tr("엔진"))); vl.addWidget(self.cb_engine)
        vl.addWidget(QLabel(tr("목소리"))); vl.addWidget(self.cb_voice, 1)
        vl.addWidget(QLabel(tr("빠르기"))); vl.addWidget(self.cb_rate)
        i_e = self.cb_engine.findData(init.get("engine"))
        self.cb_engine.setCurrentIndex(i_e if i_e >= 0 else 0)
        self._fill_voices(init)
        self.cb_engine.currentIndexChanged.connect(lambda _i: self._fill_voices({}))
        i_r = self.cb_rate.findData(int(init.get("rate", 0) or 0))
        self.cb_rate.setCurrentIndex(i_r if i_r >= 0 else self.cb_rate.findData(0))
        lay.addWidget(g_v)

        self.lbl_err = QLabel("")
        self.lbl_err.setObjectName("mp3_err")
        from viewer.theme import error_label_style
        self.lbl_err.setStyleSheet(error_label_style())   # 261211-80 덧(디자인 SOT §2.5 '오류 글자', K44) — 종전 하드코딩 빨강
        lay.addWidget(self.lbl_err)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.btn_save = bb.addButton(tr("저장"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_save.setObjectName("mp3_save_ok")
        self.btn_save.setDefault(True)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _fill_voices(self, init: dict) -> None:
        self.cb_voice.clear()
        if self.cb_engine.currentData() == "neural":
            for sid, label in enumerate(self._neural_labels):
                self.cb_voice.addItem(label, sid)
            i = self.cb_voice.findData(int(init.get("sid", 0) or 0))
        else:
            self.cb_voice.addItem(tr("자동(언어별)"), None)
            for name in self._sapi:
                self.cb_voice.addItem(name, name)
            i = self.cb_voice.findData(init.get("voice")) if init.get("voice") else 0
        self.cb_voice.setCurrentIndex(i if i >= 0 else 0)

    def checked_marks(self) -> list:
        """완전히 체크한 책갈피 번호(부모가 체크면 그 쪽이 자식을 덮는다)."""
        return [int(it.data(0, Qt.ItemDataRole.UserRole)) for it in self._items
                if it.checkState(0) == Qt.CheckState.Checked]

    def pages(self):
        """None = 문서 전체, 그 밖에는 0부터 쪽 목록. 틀리면 ValueError."""
        if self.rb_range.isChecked():
            from viewer.convert import parse_range
            return parse_range(self.ed_range.text(), self._n)
        if self.rb_marks.isChecked():
            pp = marks_pages(self._ranges, self.checked_marks())
            if not pp:
                raise LookupError("marks")
            return pp
        return None

    def options(self) -> dict:
        eng = self.cb_engine.currentData()
        src = next((k for k, rb in self._src_btns.items() if rb.isChecked()), SRC_ORIG)
        return {"source": src, "pages": self.pages(),
                "split": int(self.cb_level.currentData() or 0) if self.rb_split.isChecked() else 0,
                "engine": eng, "sid": int(self.cb_voice.currentData() or 0) if eng == "neural" else 0,
                "voice": self.cb_voice.currentData() if eng != "neural" else None,
                "rate": int(self.cb_rate.currentData() or 0)}

    def memo(self) -> dict:
        """설정 `mp3_save` 에 남길 값 — 범위는 빼고(사용자 결정)."""
        o = self.options()
        return {k: o[k] for k in ("source", "split", "engine", "sid", "voice", "rate")}

    def _accept(self) -> None:
        try:
            self.pages()
        except LookupError:
            self.lbl_err.setText(tr("책갈피를 하나 이상 고르세요."))
            return
        except ValueError:
            self.lbl_err.setText(tr('쪽 범위는 1~{n} 안에서 3-12 처럼 적어 주세요.').format(n=self._n))
            return
        self.accept()
