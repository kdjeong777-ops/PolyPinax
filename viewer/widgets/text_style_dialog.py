# -*- coding: utf-8 -*-
"""261204-31(텍스트 창 SOT §3.4, 사용자 지시·결정): 텍스트 창 '스타일 수정' 창.

스타일 칸 맨 끝 '스타일 수정' 을 고르면 뜬다. 제목·내용 두 스타일의 글꼴·크기·굵게·자간·줄간격을
한 창에서 오가며 고치고, **[확인] 때만** 텍스트 창에 반영한다([취소]·Esc 는 아무것도 바꾸지 않는다).
[기본값으로] 는 지금 고른 스타일만 `DEFAULT_STYLES` 값으로 되돌린다(창 안에서 — 확인해야 반영).
261211-77(노트 SOT §6.1.1): 노트 제목1·제목2·본문 단추 오른쪽 누르기도 이 창 — `keys`(스타일 목록)·`color`(글자색 칸)·
`spacing=False`(자간·줄간격 칸 숨김)로 부른다. 텍스트 창은 종전 그대로(기본 인자).
"""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QColor, QPixmap, QIcon
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox, QDoubleSpinBox,
                             QCheckBox, QLabel, QPushButton, QDialogButtonBox, QFrame)

from viewer.i18n import tr

FONTS = ["맑은 고딕", "굴림", "바탕", "돋움", "Segoe UI"]


class TextStyleDialog(QDialog):
    KEYS = ("title", "body")

    def __init__(self, styles: dict, start_key: str, defaults: dict, parent=None, keys=None, color: bool = False,
                 spacing: bool = True):
        super().__init__(parent)
        self.setWindowTitle(tr("스타일 수정"))
        if keys:
            self.KEYS = tuple(k for k, _ in keys)
        labels = list(keys) if keys else [("title", tr("제목")), ("body", tr("내용"))]
        self._vals = {k: dict((styles or {}).get(k) or defaults.get(k) or {}) for k in self.KEYS}
        self._defaults = {k: dict(defaults.get(k) or {}) for k in self.KEYS}
        self._key = start_key if start_key in self.KEYS else self.KEYS[-1]

        v = QVBoxLayout(self)
        form = QFormLayout()
        self.cmb_key = QComboBox()
        for k, lab in labels:
            self.cmb_key.addItem(lab, k)
        form.addRow(tr("스타일"), self.cmb_key)
        self.cmb_font = QComboBox()
        self.cmb_font.addItems(FONTS)
        form.addRow(tr("글꼴"), self.cmb_font)
        self.sp_size = QDoubleSpinBox()
        self.sp_size.setRange(6.0, 72.0); self.sp_size.setSingleStep(1.0)
        self.sp_size.setDecimals(0); self.sp_size.setSuffix(" pt")
        form.addRow(tr("글자 크기"), self.sp_size)
        self.cb_bold = QCheckBox(tr("굵게"))
        form.addRow("", self.cb_bold)
        self.btn_color = self.btn_color_off = None
        if color:
            crow = QHBoxLayout()
            self.btn_color = QPushButton(tr("색 고르기"))
            self.btn_color.clicked.connect(self._pick_color)
            self.btn_color_off = QPushButton(tr("기본(테마)"))
            self.btn_color_off.setToolTip(tr("색을 쓰지 않습니다 — 라이트·다크 테마의 글자색을 따릅니다"))
            self.btn_color_off.clicked.connect(lambda: self._put("color", ""))
            crow.addWidget(self.btn_color)
            crow.addWidget(self.btn_color_off)
            crow.addStretch(1)
            form.addRow(tr("글자색"), crow)
        self.sp_sp = QDoubleSpinBox()
        self.sp_sp.setRange(-2.0, 20.0); self.sp_sp.setSingleStep(0.5)
        self.sp_sp.setDecimals(1); self.sp_sp.setSuffix(" pt")
        form.addRow(tr("자간"), self.sp_sp)
        self.sp_ls = QDoubleSpinBox()
        self.sp_ls.setRange(0.8, 3.0); self.sp_ls.setSingleStep(0.1)
        self.sp_ls.setDecimals(1); self.sp_ls.setSuffix(tr(" 배"))
        form.addRow(tr("줄간격"), self.sp_ls)
        if not spacing:
            for w in (self.sp_sp, self.sp_ls):
                form.setRowVisible(w, False)
        v.addLayout(form)

        self.lbl_preview = QLabel(tr("가나다라 ABC abc 123 — 미리보기"))
        self.lbl_preview.setFrameShape(QFrame.Shape.StyledPanel)
        self.lbl_preview.setMinimumHeight(48)
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.lbl_preview)

        row = QHBoxLayout()
        self.btn_reset = QPushButton(tr("기본값으로"))
        self.btn_reset.setToolTip(tr("고른 스타일을 처음 값으로 되돌립니다([확인] 해야 반영)"))
        self.btn_reset.clicked.connect(self._reset)
        row.addWidget(self.btn_reset)
        row.addStretch(1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        row.addWidget(self.buttons)
        v.addLayout(row)

        self.cmb_key.setCurrentIndex(self.cmb_key.findData(self._key))
        self._load()
        self.cmb_key.currentIndexChanged.connect(self._on_key)
        self.cmb_font.currentTextChanged.connect(lambda t: self._put("family", t))
        self.sp_size.valueChanged.connect(lambda x: self._put("size_pt", float(x)))
        self.cb_bold.toggled.connect(lambda b: self._put("bold", bool(b)))
        self.sp_sp.valueChanged.connect(lambda x: self._put("spacing_pt", float(x)))
        self.sp_ls.valueChanged.connect(lambda x: self._put("line_spacing", float(x)))

    def _load(self) -> None:
        st = self._vals[self._key]
        ws = (self.cmb_font, self.sp_size, self.cb_bold, self.sp_sp, self.sp_ls)
        for w in ws:
            w.blockSignals(True)
        fam = st.get("family", "맑은 고딕")
        if self.cmb_font.findText(fam) < 0:
            self.cmb_font.addItem(fam)
        self.cmb_font.setCurrentIndex(self.cmb_font.findText(fam))
        self.sp_size.setValue(float(st.get("size_pt", 11)))
        self.cb_bold.setChecked(bool(st.get("bold", False)))
        self.sp_sp.setValue(float(st.get("spacing_pt", 0.0) or 0.0))
        self.sp_ls.setValue(float(st.get("line_spacing", 1.2)))
        for w in ws:
            w.blockSignals(False)
        self._preview()

    def _on_key(self, _i) -> None:
        self._key = self.cmb_key.currentData() or "body"
        self._load()

    def _put(self, name, value) -> None:
        self._vals[self._key][name] = value
        self._preview()

    def _pick_color(self) -> None:
        from PyQt6.QtWidgets import QColorDialog
        from viewer.modal_util import run_modal
        cur = self._vals[self._key].get("color") or ""
        dlg = QColorDialog(QColor(cur) if cur else QColor("#000000"), self)
        dlg.setWindowTitle(tr("글자색"))
        if run_modal(dlg) and dlg.selectedColor().isValid():
            self._put("color", dlg.selectedColor().name().lower())

    def _reset(self) -> None:
        self._vals[self._key] = dict(self._defaults[self._key])
        self._load()

    def _preview(self) -> None:
        st = self._vals[self._key]
        f = QFont(st.get("family", "맑은 고딕"))
        f.setPointSizeF(float(st.get("size_pt", 11)))
        f.setBold(bool(st.get("bold", False)))
        sp = float(st.get("spacing_pt", 0.0) or 0.0)
        if sp:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, sp)
        self.lbl_preview.setFont(f)
        if self.btn_color is not None:
            c = st.get("color") or ""
            self.lbl_preview.setStyleSheet("color: %s;" % c if c else "")
            pm = QPixmap(14, 14)
            pm.fill(QColor(c) if c else QColor(0, 0, 0, 0))
            self.btn_color.setIcon(QIcon(pm))
            self.btn_color_off.setEnabled(bool(c))

    def current_key(self) -> str:
        return self._key

    def values(self) -> dict:
        return {k: dict(v) for k, v in self._vals.items()}
