# -*- coding: utf-8 -*-
"""변환 창 — 분류·형식·범위를 고른다 (형식 변환 SOT §2·§5, 261014-11 · 261117-5).

왼쪽 분류 목록 '문서'·'문서 번역'·'이미지'(`convert.GROUPS`, 보이는 분류가 하나면 숨김), 오른쪽 세부:
문서 = 다 만든 문서 형식(`convert.ready_formats`), 이미지 = 형식(JPG·PNG·WebP)·화질·크기(§2.3.1, 고른 값은 `prefs` 에 기억),
문서 번역 = 줄잇기 형식 둘 + 엔진(내부 번역 처음 값 · 외부 AI — `ext_ai` 가 준비 안 됨이면 흐림, §2.6 261205-10).
'문서'·'문서 번역' 공통 `표 넣기 ○실제 표 ○캡처` 한 줄(261205-51 문구) + 번역의 [표 안 글도 번역](§1.8 261205-49, 고른 값은 `table_prefs` 에 기억).
범위는 세 분류 공통 — 문서 전체 / 쪽 범위(`3-12`·`1,4,7-9`) / 고른 쪽(썸네일에서 왔을 때). 여러 파일(책갈피창 일괄)이면 문서 전체만.
폴더 모드(261202-6, §2.5) — 대상 줄 [폴더 고르기] 또는 `folder=` 로 열면 '폴더' 묶음(하위 폴더·건너뛰기·저장 위치)이 보이고 범위는 문서 전체만.
모양은 디자인 SOT §2.24.
"""
from __future__ import annotations

from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGroupBox, QRadioButton, QLineEdit,
                             QLabel, QDialogButtonBox, QButtonGroup, QListWidget, QStackedWidget,
                             QFormLayout, QWidget, QAbstractItemView, QCheckBox, QPushButton, QFileDialog)

from viewer.i18n import tr
from viewer import convert


class ConvertDialog(QDialog):
    def __init__(self, parent=None, *, files=(), page_count: int = 0, preset: str | None = None,
                 picked_pages=None, keys=None, prefs: dict | None = None, folder=None,
                 folder_prefs: dict | None = None, math: bool | None = None, ext_ai: tuple | None = None,
                 table_prefs: dict | None = None, fmt_prefs: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("변환"))
        self.setMinimumWidth(420)
        self._n = int(page_count or 0)
        self._picked = list(picked_pages or [])
        self._prefs = prefs
        self._fprefs = folder_prefs
        self._tprefs = table_prefs
        self._fmtprefs = fmt_prefs        # 261211-42(§5): '문서' 에서 체크한 형식들 기억 — settings.json `convert_formats` {"keys": […]}
        self._folder = None
        files = list(files)
        self._files = files
        lay = QVBoxLayout(self)
        from pathlib import Path
        who = (tr('대상: {name}').format(name=Path(files[0]).name) if len(files) == 1
               else tr('대상: {n}개 파일').format(n=len(files)))
        self.lbl_target = QLabel(who)
        self.lbl_target.setWordWrap(True)
        row_t = QHBoxLayout()
        row_t.addWidget(self.lbl_target, 1)
        self.btn_folder = QPushButton(tr("폴더 고르기"))
        self.btn_folder.setObjectName("convert_folder")
        self.btn_folder.setToolTip(tr("폴더 안 PDF 를 한 번에 변환합니다 — 하위 폴더까지."))
        self.btn_folder.clicked.connect(self._pick_folder)
        # 사진 변환 창·썸네일 고른 쪽에서는 폴더 모드가 뜻이 없다(§2.5 자리)
        self.btn_folder.setVisible(keys is None and not self._picked)
        row_t.addWidget(self.btn_folder)
        lay.addLayout(row_t)

        shown = [f for f in convert.ready_formats(with_translate=True)
                 if keys is None or f.key in keys]   # 사진은 뜻 있는 형식만(사진 보기 SOT §4.35)
        self._groups = [g for g, _n in convert.GROUPS if any(f.group == g for f in shown)]
        self._image_key = next((f.key for f in shown if f.group == "image"), None)

        body = QHBoxLayout()
        self.lst_groups = QListWidget()
        self.lst_groups.setObjectName("convert_groups")
        self.lst_groups.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        names = dict(convert.GROUPS)
        for g in self._groups:
            self.lst_groups.addItem(tr(names[g]))
        fm = self.lst_groups.fontMetrics()
        w = max([fm.horizontalAdvance(self.lst_groups.item(i).text()) for i in range(self.lst_groups.count())] or [40])
        self.lst_groups.setFixedWidth(w + 48)
        self.lst_groups.setVisible(len(self._groups) > 1)
        body.addWidget(self.lst_groups)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        lay.addLayout(body)

        # ── 문서 쪽 — 261211-42(§5, 사용자 지시): 형식은 체크박스, 여러 형식을 한 번에 ──
        from viewer.widgets.icons import file_kind_icon   # 대화상자는 모달이라 열린 동안 테마가 바뀌지 않는다 — 만들 때 한 번
        self._fmt_btn = {}
        g_fmt = QGroupBox(tr("형식"))
        fl = QVBoxLayout(g_fmt)
        for f in shown:
            if f.group != "doc":
                continue
            b = QCheckBox(tr(f.label))
            b.setObjectName("fmt_" + f.key)
            b.setIcon(file_kind_icon(f.ext))          # 261128-10(디자인 SOT §4.8 ④): 형식 배지 — 단어장·텍스트 창 [Word] 와 같은 꼴
            help_html = convert.help_text(f.key)
            if help_html:                         # 261113-3(형식 변환 SOT §5): '?' 설명 — 지금은 'MS Word 모듈 적용' 만
                from viewer.widgets.help_button import HelpButton
                row_f = QHBoxLayout()
                row_f.addWidget(b)
                hb = HelpButton(help_html, tr(f.label), self)
                hb.setObjectName("help_" + f.key)
                row_f.addWidget(hb)
                row_f.addStretch(1)
                fl.addLayout(row_f)
            else:
                fl.addWidget(b)
            if not convert.available(f.key):      # Word 가 없는 PC — 흐리게, 까닭은 풍선 도움말·'?' 로
                b.setEnabled(False)
                b.setToolTip(tr(convert.WORD_REQUIRED))
            self._fmt_btn[f.key] = b
        fl.addStretch(1)
        self._page = {}
        if "doc" in self._groups:
            self._page["doc"] = self.stack.addWidget(g_fmt)

        # ── 이미지 쪽(§2.3.1) ──
        opts = convert.image_opts(prefs)
        self.img_fmt, self.img_q, self.img_dpi = {}, {}, {}
        g_img = QGroupBox(tr("이미지"))
        form = QFormLayout(g_img)

        def radio_row(items, store, prefix, current):
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            grp = QButtonGroup(box)
            for key, text in items:
                rb = QRadioButton(text)
                rb.setObjectName(prefix + str(key))
                if prefix == "img_fmt_":                # 261128-10(§4.8 ④): 이미지 형식도 배지(JPG·PNG·WebP)
                    rb.setIcon(file_kind_icon("." + str(key)))
                grp.addButton(rb)
                hl.addWidget(rb)
                store[key] = rb
                rb.setChecked(key == current)
            hl.addStretch(1)
            return box
        form.addRow(tr("형식"), radio_row([(k, n) for k, n, _e in convert.IMAGE_FORMATS], self.img_fmt, "img_fmt_", opts["fmt"]))
        form.addRow(tr("화질"), radio_row([(k, tr(n)) for k, n, _q in convert.IMAGE_QUALITY], self.img_q, "img_q_", opts["quality"]))
        form.addRow(tr("크기"), radio_row([(d, tr("{name} ({dpi} dpi)").format(name=tr(n), dpi=d)) for d, n in convert.IMAGE_SIZES],
                                          self.img_dpi, "img_dpi_", opts["dpi"]))
        self.lbl_q = form.labelForField(self.img_q[convert.IMAGE_QUALITY[0][0]].parentWidget())
        for rb in self.img_fmt.values():
            rb.toggled.connect(self._sync_quality)
        if "image" in self._groups:
            self._page["image"] = self.stack.addWidget(g_img)
        self._sync_quality()

        # ── 문서 번역 쪽(형식 변환 SOT §2.6, 261205-10) — 줄잇기 형식 둘 + 번역 엔진(내부 처음 값, 외부 AI 는 연결됐을 때만) ──
        from viewer.convert import translate_doc as _td
        g_tr = QWidget()
        tl = QVBoxLayout(g_tr)
        tl.setContentsMargins(0, 0, 0, 0)
        g_trf = QGroupBox(tr("형식"))
        tfl = QVBoxLayout(g_trf)
        self.tr_fmt_group = QButtonGroup(self)
        self._tr_btn = {}
        for f in shown:
            if f.group != "translate":
                continue
            b = QRadioButton(tr(f.label))
            b.setObjectName("fmt_" + f.key)
            b.setIcon(file_kind_icon(f.ext))
            self.tr_fmt_group.addButton(b)
            tfl.addWidget(b)
            self._tr_btn[f.key] = b
        tl.addWidget(g_trf)
        g_eng = QGroupBox(tr("번역"))
        el = QVBoxLayout(g_eng)
        self.rb_tr_internal = QRadioButton(tr("내부 번역"))
        self.rb_tr_internal.setObjectName("tr_engine_internal")
        self.rb_tr_external = QRadioButton(tr("외부 AI (Claude)"))
        self.rb_tr_external.setObjectName("tr_engine_external")
        self._eng_grp = QButtonGroup(g_eng)
        self._eng_grp.addButton(self.rb_tr_internal); self._eng_grp.addButton(self.rb_tr_external)
        self.rb_tr_internal.setChecked(True)               # 처음 값은 늘 내부 번역(사용자 지시 — 기억하지 않는다)
        ok, why = ext_ai if ext_ai is not None else (False, tr(_td.EXT_NEEDS))
        if not ok:                                         # 외부 API 가 연결돼 있지 않으면 내부 번역만(사용자 지시)
            self.rb_tr_external.setEnabled(False)
            self.rb_tr_external.setToolTip(why)
        from viewer.i18n import korea_only_visible
        if not korea_only_visible():                       # Claude 번역은 한국 전용(다국어 SOT §7) — 다른 언어 화면에는 없다
            self.rb_tr_external.setEnabled(False)
            self.rb_tr_external.setVisible(False)
        el.addWidget(self.rb_tr_internal); el.addWidget(self.rb_tr_external)
        self.lbl_tr_dir = QLabel(tr(_td.DIRECTION_NOTE))
        self.lbl_tr_dir.setObjectName("tr_direction_note")
        self.lbl_tr_dir.setWordWrap(True)
        el.addWidget(self.lbl_tr_dir)
        topts = convert.table_opts(table_prefs)
        self.chk_tr_table = QCheckBox(tr("표 안 글도 번역"))            # 261205-49(§1.8) — 처음 값 켬, 표 = 그림이면 흐리게
        self.chk_tr_table.setObjectName("tr_table_text")
        self.chk_tr_table.setChecked(topts["translate"])
        el.addWidget(self.chk_tr_table)
        tl.addWidget(g_eng)
        tl.addStretch(1)
        if "translate" in self._groups:
            self._page["translate"] = self.stack.addWidget(g_tr)
            first_tr = preset if preset in self._tr_btn else next(iter(self._tr_btn), None)
            if first_tr:
                self._tr_btn[first_tr].setChecked(True)

        usable = [k for k, b in self._fmt_btn.items() if b.isEnabled()]
        if preset in usable:                              # 메뉴에서 형식을 정해 왔으면 그 형식 하나
            picked = [preset]
        else:                                             # 261211-42: 지난번에 체크한 형식들(쓸 수 있는 것만), 없으면 맨 위
            keep = (fmt_prefs or {}).get("keys") if isinstance(fmt_prefs, dict) else None
            picked = [k for k in (keep if isinstance(keep, list) else []) if k in usable] or usable[:1]
        for k in picked:
            self._fmt_btn[k].setChecked(True)
        start = "image" if (preset is not None and preset == self._image_key) else (self._groups[0] if self._groups else None)
        if preset in convert.TRANSLATE_KEYS and "translate" in self._groups:
            start = "translate"
        # ── 표 넣기: ○실제 표 ○캡처(§1.8 — 261205-51 문구, 261205-49 사용자 결정 '공통 하나·마지막 값 기억') — 문서·문서 번역 공통, 뜻 없는 형식이면 숨김 ──
        self.row_table = QWidget()
        self.row_table.setObjectName("convert_table_row")
        hl_t = QHBoxLayout(self.row_table)
        hl_t.setContentsMargins(0, 0, 0, 0)
        self.lbl_table = QLabel(tr("표 넣기"))           # 261205-51(§1.8, 사용자 지시): '표 넣기 (실제 표 / 캡처)'
        hl_t.addWidget(self.lbl_table)
        self._tbl_grp = QButtonGroup(self.row_table)
        self.rb_table = {}
        for k, n in convert.TABLE_MODES:
            rb = QRadioButton(tr(n))
            rb.setObjectName("table_mode_" + k)
            self._tbl_grp.addButton(rb)
            hl_t.addWidget(rb)
            self.rb_table[k] = rb
            rb.setChecked(k == topts["mode"])
            rb.toggled.connect(self._sync_table)
        hl_t.addStretch(1)
        lay.addWidget(self.row_table)
        for b in list(self._fmt_btn.values()) + list(self._tr_btn.values()):
            b.toggled.connect(self._sync_table)
        self.lst_groups.currentRowChanged.connect(self._on_group)
        if start in self._groups:
            self.lst_groups.setCurrentRow(self._groups.index(start))
            self._on_group(self._groups.index(start))

        # 261202-4(단어학습 SOT §14.26·형식 변환 SOT §1.4 2단계): 그림 쪽 수식도 찾기 — OCR 창과 한 값, 기본 끔. 사진 변환(None)엔 없다
        self.cb_math = None
        if math is not None:
            from viewer.widgets.ocr_math_check import make_check
            self.cb_math = make_check(bool(math))
            self.cb_math.setObjectName("convert_math")
            lay.addWidget(self.cb_math)

        g_rng = QGroupBox(tr("범위"))
        rl = QVBoxLayout(g_rng)
        self.rb_all = QRadioButton(tr("문서 전체"))
        row = QHBoxLayout()
        self.rb_range = QRadioButton(tr("쪽 범위"))
        self.ed_range = QLineEdit()
        self.ed_range.setPlaceholderText(tr("예: 3-12 또는 1,4,7-9"))
        self.ed_range.textEdited.connect(lambda _t: self.rb_range.setChecked(True))
        row.addWidget(self.rb_range); row.addWidget(self.ed_range, 1)
        self.rb_picked = QRadioButton(tr('고른 쪽 ({n}쪽)').format(n=len(self._picked)))
        rl.addWidget(self.rb_all); rl.addLayout(row); rl.addWidget(self.rb_picked)
        self.rb_picked.setVisible(bool(self._picked))
        (self.rb_picked if self._picked else self.rb_all).setChecked(True)
        if len(files) != 1:                       # 일괄은 문서 전체만(SOT §2.2)
            self.rb_range.setEnabled(False); self.ed_range.setEnabled(False)
        lay.addWidget(g_rng)

        # ── 폴더 모드(§2.5) ──
        fp = folder_prefs if isinstance(folder_prefs, dict) else {}
        self.g_folder = QGroupBox(tr("폴더"))
        fl2 = QVBoxLayout(self.g_folder)
        self.chk_sub = QCheckBox(tr("하위 폴더 포함"))
        self.chk_sub.setChecked(bool(fp.get("sub", True)))
        self.chk_skip = QCheckBox(tr("결과가 원본보다 새로 있으면 건너뛰기"))
        self.chk_skip.setChecked(bool(fp.get("skip", True)))
        fl2.addWidget(self.chk_sub); fl2.addWidget(self.chk_skip)
        self.rb_dest_src = QRadioButton(tr("원본 옆에 저장"))
        self.rb_dest_dir = QRadioButton(tr("다른 폴더에 저장 (하위 구조 그대로)"))
        self._dest_grp = QButtonGroup(self.g_folder)
        self._dest_grp.addButton(self.rb_dest_src); self._dest_grp.addButton(self.rb_dest_dir)
        fl2.addWidget(self.rb_dest_src)
        row_d = QHBoxLayout()
        row_d.addWidget(self.rb_dest_dir)
        self.ed_dest = QLineEdit(str(fp.get("dest_dir") or ""))
        self.ed_dest.setReadOnly(True)
        self.btn_dest = QPushButton(tr("고르기"))
        self.btn_dest.clicked.connect(self._pick_dest)
        row_d.addWidget(self.ed_dest, 1); row_d.addWidget(self.btn_dest)
        fl2.addLayout(row_d)
        (self.rb_dest_dir if fp.get("dest") == "dir" and self.ed_dest.text() else self.rb_dest_src).setChecked(True)
        self.g_folder.setVisible(False)
        lay.addWidget(self.g_folder)
        self._g_rng = g_rng

        self.lbl_err = QLabel("")
        self.lbl_err.setStyleSheet("color:#b3261e;")
        lay.addWidget(self.lbl_err)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(tr("변환"))
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        if folder:
            self.set_folder(folder)
        # 정한 최소 폭이 레이아웃 최소를 덮으면 이미지 쪽 라디오 줄 글이 잘린다 — 둘 중 큰 쪽(디자인 SOT §2.24)
        self.setMinimumWidth(max(420, lay.minimumSize().width()))

    # ── 폴더 모드 ──
    def set_folder(self, path) -> None:
        """폴더 모드로 — 대상 줄·'폴더' 묶음, 범위는 문서 전체만."""
        from pathlib import Path
        self._folder = str(path)
        self.lbl_target.setText(tr('대상: 폴더 {name}').format(name=Path(self._folder).name or self._folder))
        self.lbl_target.setToolTip(self._folder)
        self.g_folder.setVisible(True)
        self.rb_all.setChecked(True)
        self._g_rng.setEnabled(False)

    def _pick_folder(self):
        from pathlib import Path
        start = self._folder or (str(Path(self._files[0]).parent) if self._files else "")
        d = QFileDialog.getExistingDirectory(self, tr("변환할 폴더"), start)
        if d:
            self.set_folder(d)

    def _pick_dest(self):
        d = QFileDialog.getExistingDirectory(self, tr("저장할 폴더"), self.ed_dest.text() or (self._folder or ""))
        if d:
            self.ed_dest.setText(d)
            self.rb_dest_dir.setChecked(True)

    def folder(self) -> str | None:
        """폴더 모드면 그 폴더, 아니면 None."""
        return self._folder

    def math_ocr(self) -> bool:
        """[수식도 찾기 (느림)] — 없거나 흐리면 False."""
        return bool(self.cb_math is not None and self.cb_math.isEnabled() and self.cb_math.isChecked())

    def folder_options(self) -> dict:
        """{"sub", "skip", "dest_dir"} — dest_dir 이 None 이면 원본 옆(§2.5)."""
        dest = self.ed_dest.text().strip() if self.rb_dest_dir.isChecked() else ""
        return {"sub": self.chk_sub.isChecked(), "skip": self.chk_skip.isChecked(), "dest_dir": dest or None}

    def _on_group(self, row: int):
        if 0 <= row < len(self._groups):
            self.stack.setCurrentIndex(self._page[self._groups[row]])
        self._sync_table()

    def _sync_table(self, *_a):
        """표 줄(§1.8) — 고른 형식이 표를 고를 수 있으면 보이고, MS Word 모듈 적용이면 흐리게, 그 밖(Excel·텍스트·이미지)은 숨김.
        번역의 '표 안 글도 번역' 은 표 = 그림이면 흐리게."""
        if not hasattr(self, "row_table"):
            return
        keys = self.format_keys()                       # 261211-42: 여러 형식이면 하나라도 표를 고를 수 있으면 보인다
        self.row_table.setVisible(any(k in convert.TABLE_KEYS or k in convert.TABLE_FIXED_KEYS for k in keys))
        self.row_table.setEnabled(any(k in convert.TABLE_KEYS for k in keys))
        self.chk_tr_table.setEnabled(self.table_options()["mode"] == "table")

    def table_options(self) -> dict:
        """표 선택(§1.8) — {"mode": "table"|"image", "translate": bool}."""
        mode = next((k for k, rb in self.rb_table.items() if rb.isChecked()), None)
        return convert.table_opts({"mode": mode, "translate": self.chk_tr_table.isChecked()})

    def _sync_quality(self, *_a):
        """PNG 는 손실이 없어 화질 줄을 흐리게(§2.3.1)."""
        on = self.image_options()["fmt"] != "png"
        for rb in self.img_q.values():
            rb.setEnabled(on)
        if self.lbl_q is not None:
            self.lbl_q.setEnabled(on)

    def group(self) -> str | None:
        """지금 고른 분류 — "doc" · "image" · "translate"."""
        r = self.lst_groups.currentRow()
        return self._groups[r] if 0 <= r < len(self._groups) else (self._groups[0] if self._groups else None)

    def translate_options(self) -> dict:
        """'문서 번역'(§2.6) 엔진 — {"engine": "internal"|"external"}. 외부가 흐리면 늘 내부."""
        ext = self.rb_tr_external.isEnabled() and self.rb_tr_external.isChecked()
        return {"engine": "external" if ext else "internal"}

    def format_keys(self) -> list:
        """고른 형식들 — '문서' 는 체크한 것 모두(`convert.FORMATS` 차례, 261211-42), '이미지'·'문서 번역' 은 하나."""
        if self.group() == "image":
            return [self._image_key] if self._image_key else []
        if self.group() == "translate":
            k = next((k for k, b in self._tr_btn.items() if b.isChecked()), None)
            return [k] if k else []
        return [k for k, b in self._fmt_btn.items() if b.isChecked() and b.isEnabled()]

    def format_key(self) -> str | None:
        """고른 형식 하나(첫째) — 하나만 받는 길(사진 변환)과 옛 호출용."""
        keys = self.format_keys()
        return keys[0] if keys else None

    def image_options(self) -> dict:
        """이미지 형식·화질·크기 — {"fmt", "quality", "dpi"}(§2.3.1)."""
        pick = lambda d: next((k for k, rb in d.items() if rb.isChecked()), None)   # noqa: E731
        return convert.image_opts({"fmt": pick(self.img_fmt), "quality": pick(self.img_q), "dpi": pick(self.img_dpi)})

    def pages(self):
        """None = 문서 전체, 그 밖에는 0부터 쪽 목록."""
        if self.rb_picked.isChecked() and self._picked:
            return list(self._picked)
        if self.rb_range.isChecked():
            return convert.parse_range(self.ed_range.text(), self._n)
        return None

    def _accept(self):
        if not self.format_key():
            self.lbl_err.setText(tr("형식을 고르세요."))
            return
        try:
            self.pages()
        except ValueError:
            self.lbl_err.setText(tr('쪽 범위는 1~{n} 안에서 3-12 처럼 적어 주세요.').format(n=self._n))
            return
        if self._folder and self.rb_dest_dir.isChecked() and not self.ed_dest.text().strip():
            self.lbl_err.setText(tr("저장할 폴더를 고르세요."))
            return
        if self._folder and isinstance(self._fprefs, dict):       # 다음 폴더 변환의 처음 값(settings.json `convert_folder`)
            self._fprefs.update({"sub": self.chk_sub.isChecked(), "skip": self.chk_skip.isChecked(),
                                 "dest": "dir" if self.rb_dest_dir.isChecked() else "src",
                                 "dest_dir": self.ed_dest.text().strip()})
        if isinstance(self._fmtprefs, dict) and self.group() == "doc":    # 261211-42: 다음 창의 처음 체크
            self._fmtprefs.clear()
            self._fmtprefs["keys"] = self.format_keys()
        if isinstance(self._tprefs, dict) and any(k in convert.TABLE_KEYS for k in self.format_keys()):   # settings.json `convert_table`(§1.8)
            self._tprefs.clear()
            self._tprefs.update(self.table_options())
        if self.group() == "image" and self._prefs is not None:
            self._prefs.clear()
            self._prefs.update(self.image_options())       # 다음 창의 처음 값(settings.json `convert_image`)
        self.accept()
