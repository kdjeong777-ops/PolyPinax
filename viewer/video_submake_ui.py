"""자막 만들기·관리 창 (동영상 보기 SOT §4.22, 261211-171 — §4.20 261211-142 를 단계 창으로) — 자막 편집 창(§4.17)을 물려받는다.

사용자 지시: *"자막 작업을 새명함 추가와 유사한 UI(좌측 진행 항목, 우측 내용)으로 수정하여 적용."* — 사용자 결정 '두 창을 하나로'(자막 편집 창의
줄 고치기는 이 창 오른쪽 내용으로, CC 의 '자막 편집' 은 없앰).

왼쪽 단계(누르면 언제든 그 단계로 — 일부를 다시 한다):
  ① 영상 음성 인식 — 말하는 언어·용어로 고치기·[음성 인식 시작](자막이 없으면 이 단계로 열린다)
  ② 원문 전체 자막 — 1차 문장 표 · 엑셀·CSV 보내기·받기(원문·시각까지 갱신) · [전체 문장으로 적용](나누기 전 그대로 자막 파일)
  ③ 추가 언어 — 번역 열 · 추가 언어 파일 올리기 · 내장 번역(원문에 따라 한국어↔영어, 묻고)
  ④ 나누기·적용 — 최종 자막으로 나누기 · 편집 창 그대로 고침 · [저장](.srt 들)
저장 = 숨은 `<이름>.subwork.json` + (나눈 뒤면) `<이름>.srt`·`<이름>.<언어>.srt`. 데이터 일은 `video_submake`(Qt 없음).
"""
from __future__ import annotations

import copy
from pathlib import Path

from viewer.i18n import tr
from viewer import video_submake as M

_CLS = None
S_ASR, S_SENT, S_LANG, S_FINAL = range(4)


def step_names() -> list:
    return [tr("영상 음성 인식"), tr("원문 전체 자막"), tr("추가 언어"), tr("나누기·적용")]


def step_help(k: int) -> str:
    return [tr("동영상의 말소리를 이 PC 안에서 인식해 원문 전체 자막(문장 단위)을 만듭니다 — 인터넷 없음."),
            tr("문장 단위 원문 자막을 확인·고칩니다. 엑셀·CSV 로 보내 밖에서 고친 뒤 받으면 원문·시각·번역 열이 모두 갱신됩니다. "
               "나누기 전 전체 문장 그대로 자막으로 쓸 수도 있습니다."),
            tr("원문 문장마다의 다른 언어 자막입니다. 번역한 엑셀·CSV 를 올리거나 내장 번역(한국어↔영어)으로 더합니다."),
            tr("전체 문장을 장면 바뀜·말 쉼·두 줄 길이로 나눠 읽기 쉬운 자막으로 만들고, 고친 뒤 저장하면 자막 파일(.srt)이 됩니다.")][k]


def _make_class():
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                                 QListWidgetItem, QMessageBox, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
                                 QAbstractItemView)
    from viewer import video_subedit
    Base = video_subedit.dialog_base()
    C_T = 2

    class SubMakeDialog(Base):
        """자막 만들기·관리 창 — 왼쪽 단계 · 오른쪽 그 단계의 내용(표 열은 시작·끝·원문·번역 언어들 — 1차·최종 같은 열)."""

        def __init__(self, mw, video, work, dur_s=0.0, orig_dst=None, step=None):
            super().__init__(mw, video, None, M.sent_rows(work), dur_s)
            self.work = work
            self.stage = "sent"
            self.step = None
            self.orig_dst = str(orig_dst) if orig_dst else None
            self.saved_files = []
            self._ok_over = set()                    # 이 창이 쓴 파일 — 다시 저장할 때는 묻지 않는다
            self._asked_tr = False                   # ③ 처음 들어올 때 번역할지 한 번만 묻는다
            self.setObjectName("videoSubMakeDialog")
            self.setWindowTitle(tr("자막 만들기·관리 — {name}").format(name=Path(self.video).name))
            self.resize(1320, 760)
            # 편집 창의 몸(위 줄·찾기·영상|표·안내·아래 단추)을 오른쪽 내용 칸으로 옮긴다 — 새 명함 추가 창과 같은 틀(왼쪽 단계 · 오른쪽 내용)
            for b in self.findChildren(QPushButton):
                if b.parent() is self and b.text() == tr("닫기"):
                    b.hide()                         # 닫기는 아래 단계 줄로
            self.editor = QWidget(self)
            self.editor.setObjectName("subWorkEditor")
            self.editor.setLayout(self.layout())
            root = QHBoxLayout(self)
            self.steps = QListWidget(self)
            self.steps.setObjectName("subWorkSteps")
            self.steps.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            self.steps.setStyleSheet("QListWidget#subWorkSteps::item { padding: 6px 10px; margin: 2px 4px; border-radius: 8px; }"
                                     "QListWidget#subWorkSteps::item:selected { background: palette(highlight); color: palette(highlighted-text); }")
            for k, text in enumerate(step_names()):
                self.steps.addItem(QListWidgetItem("%d  %s" % (k + 1, text)))
            self.steps.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            self.steps.setFixedWidth(max(self.steps.sizeHintForColumn(0), 150) + 40)
            self.steps.currentRowChanged.connect(lambda r: r >= 0 and r != self.step and QTimer.singleShot(0, lambda r=r: self.go_step(r)))
            root.addWidget(self.steps)
            right = QVBoxLayout()
            self.lbl_help = QLabel(self)
            self.lbl_help.setObjectName("subWorkHelp")
            self.lbl_help.setWordWrap(True)
            right.addWidget(self.lbl_help)
            self.panels = QStackedWidget(self)
            self.panels.setObjectName("subWorkPanel")
            self.panels.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            for build in (self._build_asr, self._build_sent, self._build_lang, self._build_final):
                self.panels.addWidget(build())
            right.addWidget(self.panels)
            right.addWidget(self.editor, 1)
            self.asr_fill = QWidget(self)                # ① 에서는 표 대신 빈 칸(창 크기 유지)
            right.addWidget(self.asr_fill, 1)
            bot = QHBoxLayout()
            self.btn_prev = QPushButton(tr("이전"), self)
            self.btn_prev.setObjectName("subWorkPrev")
            self.btn_prev.clicked.connect(lambda _c=False: self.go_step(max(0, (self.step or 0) - 1)))
            self.btn_next = QPushButton(tr("다음"), self)
            self.btn_next.setObjectName("subWorkNext")
            self.btn_next.clicked.connect(lambda _c=False: self.go_step(min(S_FINAL, (self.step or 0) + 1)))
            b_close = QPushButton(tr("닫기"), self)
            b_close.setObjectName("subWorkClose")
            b_close.clicked.connect(self.reject)           # 닫기 한 길(261211-138)
            bot.addWidget(self.btn_prev)                   # 디자인 SOT §2.28: 왼쪽 끝 [이전], 오른쪽 [다음]·[닫기](새 명함 추가 창과 같게, 261211-177)
            bot.addStretch(1)
            bot.addWidget(self.btn_save)                   # 편집 창의 [저장](subEditSave)을 이 줄로
            bot.addWidget(self.btn_next)
            bot.addWidget(b_close)
            right.addLayout(bot)
            root.addLayout(right, 1)
            for b in self.findChildren(QPushButton):       # 칸의 Enter 가 단계를 넘기지 않게 — 기본 단추 없음(디자인 SOT §2.28)
                b.setAutoDefault(False)
                b.setDefault(False)
            self.note.setText(tr("줄을 고르면 그 줄부터 재생합니다. 내용은 두 번 눌러 고치고 Enter 로 확정(Shift+Enter 줄바꿈). "
                                 "여러 줄은 Ctrl·Shift 로 골라 합치기·지우기, 우클릭으로 나누기·합치기·지우기·추가하기. F11 전체 화면."))
            ro = M.readonly(self.work)
            if ro:                                   # 261211-145 C2: 더 새 판·클라우드 전용·너무 큰 1차 — 읽기만, 저장 막음(릴리스 SOT §2.4 ③)
                self.note.setText({"newer": tr("이 1차 파일은 더 새 판 PolyPinax 가 만들었습니다 — 이 판에서는 읽기만 하고 저장하지 않습니다(새 판에서 고치세요)."),
                                   "cloud": tr("이 1차 파일은 클라우드에만 있습니다 — 먼저 받은 뒤 다시 여세요. 지금은 읽기만 합니다."),
                                   "big": tr("이 1차 파일이 너무 커서 읽지 않았습니다 — 저장하지 않습니다.")}.get(ro, ""))
                self.btn_save.setEnabled(False)
                self.btn_save.setToolTip(self.note.text())
                self.btn_asr.setEnabled(False)
                self.btn_apply_sent.setEnabled(False)
            if step is None:
                step = S_ASR if not self.work["sentences"] else (S_FINAL if self.work.get("final") is not None else S_SENT)
            self.go_step(step)

        # ── 단계 칸 ──
        def _btn(self, lay, text, tip, fn, name):
            b = QPushButton(text, self)
            b.setToolTip(tip)
            b.setObjectName(name)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c=False: fn())
            lay.addWidget(b)
            return b

        def _build_asr(self):
            from viewer import video_asr
            from viewer.i18n import language
            w = QWidget(self)
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            self.lbl_asr_state = QLabel(w)
            self.lbl_asr_state.setObjectName("subWorkAsrState")
            self.lbl_asr_state.setWordWrap(True)
            v.addWidget(self.lbl_asr_state)
            row = QHBoxLayout()
            row.addWidget(QLabel(tr("말하는 언어"), w))
            names = {"": tr("자동 판별"), "ko": tr("한국어"), "en": tr("영어"), "ja": tr("일본어"), "zh": tr("중국어")}
            pic = self.mw._photo_prefs() if hasattr(self.mw, "_photo_prefs") else {}
            cur = pic.get("video_asr_lang")
            if cur not in video_asr.LANGS:
                cur = language() if language() in video_asr.LANGS else ""
            self.cmb_lang = QComboBox(w)
            self.cmb_lang.setObjectName("videoSubsLang")
            for code in video_asr.LANGS:
                self.cmb_lang.addItem(names[code], code)
            self.cmb_lang.setCurrentIndex(video_asr.LANGS.index(cur))
            row.addWidget(self.cmb_lang)
            self.chk_terms = QCheckBox(tr("단어장 용어로 고치기 — 비슷하게 잘못 들은 말을 내 단어장·전문 용어집의 말로"), w)   # §4.18
            self.chk_terms.setObjectName("videoSubsTerms")
            self.chk_terms.setChecked(bool(pic.get("video_asr_terms", True)))
            row.addWidget(self.chk_terms)
            row.addStretch(1)
            v.addLayout(row)
            brow = QHBoxLayout()
            self.btn_asr = self._btn(brow, tr("음성 인식 시작"), tr("동영상의 말소리를 인식해 원문 전체 자막을 만듭니다 — 이 PC 안에서만(인터넷 없음)"),
                                     self.run_asr, "subWorkAsrRun")
            brow.addStretch(1)
            v.addLayout(brow)
            self.lbl_asr_result = QLabel(w)
            self.lbl_asr_result.setObjectName("subWorkAsrResult")
            self.lbl_asr_result.setWordWrap(True)
            v.addWidget(self.lbl_asr_result)
            return w

        def _build_sent(self):
            w = QWidget(self)
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            self._btn(h, tr("엑셀·CSV 보내기"), tr("원문 전체 자막을 엑셀(.xlsx)이나 CSV 로 — 오른쪽 열에 다른 언어 번역을 더하거나 원문·시각을 고쳐 다시 받을 수 있습니다"),
                      self.excel_out, "subMakeExcelOut")
            self._btn(h, tr("엑셀·CSV 받기"), tr("밖에서 고친 엑셀·CSV 로 원문 전체 자막을 갱신합니다 — 원문·시각·번역 열(다섯째 열부터, 머리글 = 언어) 모두"),
                      self.excel_in, "subMakeExcelIn")
            self.btn_apply_sent = self._btn(h, tr("전체 문장으로 적용"),
                                            tr("나누지 않고 지금의 전체 문장 그대로 자막 파일(.srt, 번역은 .<언어>.srt)을 씁니다"),
                                            self.apply_sent, "subWorkApplySent")
            h.addStretch(1)
            return w

        def _build_lang(self):
            w = QWidget(self)
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            self.lbl_lang_state = QLabel(w)
            self.lbl_lang_state.setObjectName("subWorkLangState")
            self.lbl_lang_state.setWordWrap(True)
            v.addWidget(self.lbl_lang_state)
            h = QHBoxLayout()
            self._btn(h, tr("추가 언어 파일 올리기"), tr("번역한 엑셀·CSV — 번호·시작·끝·원문 다음 열부터 머리글을 언어(ko·en·ja …)로"),
                      self.excel_in, "subMakeLangIn")
            self.btn_tr = self._btn(h, tr("번역 추가"), "", self.add_translation, "subMakeAddLang")
            h.addStretch(1)
            v.addLayout(h)
            return w

        def _build_final(self):
            w = QWidget(self)
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            self.btn_split_all = self._btn(h, tr("최종 자막으로 나누기"),
                                           tr("원문 전체 자막을 장면 바뀜·말 쉼·두 줄 길이로 나눠 최종 자막을 만듭니다 — 번역 열도 원문과 같은 시간으로"),
                                           self.make_final, "subMakeSplit")
            self.lbl_final_state = QLabel(w)
            self.lbl_final_state.setObjectName("subWorkFinalState")
            self.lbl_final_state.setWordWrap(True)
            h.addWidget(self.lbl_final_state, 1)
            return w

        def go_step(self, k: int) -> None:
            """단계로 — 표의 고침은 work 에 넣고(`_sync`), 그 단계의 표(1차·최종)와 칸을 보인다. 앞 단계로 가 일부를 다시 할 수 있다."""
            k = max(S_ASR, min(S_FINAL, int(k)))
            if self.step is not None and k != self.step:
                self._sync()
            first = self.step is None
            self.step = k
            stage = "final" if k == S_FINAL else "sent"
            if first or stage != self.stage or k in (S_SENT, S_LANG, S_FINAL):
                self._show(stage)
            self.panels.setCurrentIndex(k)
            self.editor.setVisible(k != S_ASR)
            self.asr_fill.setVisible(k == S_ASR)
            self.lbl_help.setText("<b>%s</b> — %s" % (step_names()[k], step_help(k)))
            self.steps.blockSignals(True)
            self.steps.setCurrentRow(k)
            self.steps.blockSignals(False)
            self.btn_prev.setEnabled(k > S_ASR)
            self.btn_next.setEnabled(k < S_FINAL)
            self._states()
            if k == S_LANG and not M.codes(self.work) and not self._asked_tr and self.work["sentences"]:
                self._asked_tr = True
                QTimer.singleShot(0, self._ask_translate)

        def _states(self) -> None:
            n = len(self.work["sentences"])
            self.lbl_asr_state.setText(tr("원문 전체 자막 {n}문장이 있습니다 — 다시 인식하면 원문·번역·최종 자막이 새로 바뀝니다.").format(n=n) if n
                                       else tr("이 동영상에는 아직 자막이 없습니다 — 말하는 언어를 고르고 [음성 인식 시작]을 누르세요."))
            self.btn_asr.setText(tr("다시 인식") if n else tr("음성 인식 시작"))
            from viewer import video_asr, video_edit
            model, engine = video_asr.model_ready(), video_asr.engine_importable()
            self.btn_asr.setEnabled(bool(model and engine and not M.readonly(self.work)))
            if not (model and engine):               # 없으면 무엇이 없는지와 판에 맞는 할 일(261211-146 U1, `_asr_ready` 와 같은 글)을 이 단계 글에
                why = tr("음성 인식 모델이 없습니다.") if not model else tr("음성 인식 엔진(sherpa-onnx)이 없습니다.")
                self.lbl_asr_state.setText(self.lbl_asr_state.text() + "\n" + why + " " + video_edit.asr_fix_hint())
            cs = M.codes(self.work)
            if cs:
                self.lbl_lang_state.setText(tr("추가 언어: {codes} — 표의 오른쪽 열에서 고칩니다. 더 올리거나 번역할 수 있습니다.").format(codes=", ".join(cs)))
            else:
                self.lbl_lang_state.setText(tr("추가 언어가 없습니다. 다른 언어 자막을 엑셀·CSV 로 올릴 수 있습니다"
                                               "(번호·시작·끝·원문 다음 열부터, 머리글 = 언어 코드 ko·en·ja …)."))
            pair = M.pair_of(self.work)
            self.btn_tr.setText({"en-ko": tr("한국어로 번역"), "ko-en": tr("영어로 번역")}.get(pair, tr("번역 추가")))
            self.btn_tr.setToolTip(tr("원문 전체 자막을 내장 번역으로 옮겨 언어 열을 더합니다(인터넷 없음)") if pair
                                   else tr("내장 번역은 영어↔한국어만 됩니다 — 번역한 엑셀·CSV 를 올리세요."))
            fin = self.work.get("final")
            self.btn_split_all.setText(tr("다시 나누기") if fin is not None else tr("최종 자막으로 나누기"))
            self.lbl_final_state.setText(
                tr("원문 전체 자막을 받은 뒤라 최종 자막에 아직 반영되지 않았습니다 — 다시 나누면 반영됩니다.") if (fin is not None and self.work.get("final_stale"))
                else tr("최종 자막 {n}줄 — 고친 뒤 [저장]하면 자막 파일이 됩니다.").format(n=len(fin)) if fin is not None
                else tr("아직 나누지 않았습니다 — [최종 자막으로 나누기]를 누르세요."))

        def go(self, stage):
            """옛 이름(1차 '·최종 오가기) — 단계로."""
            self.go_step(S_FINAL if stage == "final" else S_SENT)

        # ── 열·단계 ──
        def ncols(self) -> int:
            return 3 + len(M.codes(self.work))

        def _blank(self) -> tuple:
            return ("",) * max(1, self.table.columnCount() - 2)

        def _layer(self, rows=None):
            """영상 위 — 원문(위 줄)과 첫 번역(아래 줄)."""
            rows = self.cues if rows is None else rows
            one = [(c[0], c[1], c[2]) for c in rows]
            two = [(c[0], c[1], c[3]) for c in rows if len(c) > 3]
            if two and any(t for _a, _b, t in two):
                self._subs.files = [(self.video, one), (self.video + "#2", two)]
                self._subs.index, self._subs.index2 = 0, 1
            else:
                self._subs.files = [(self.video, one)]
                self._subs.index, self._subs.index2 = 0, None

        def _set_cols(self):
            cs = M.codes(self.work)
            n = 3 + len(cs)
            self.table.setColumnCount(n)
            lang = self.work.get("lang") or ""
            self.table.setHorizontalHeaderLabels([tr("시작"), tr("끝"), tr("원문") + (" (%s)" % lang if lang else "")] + cs)
            hh = self.table.horizontalHeader()
            for c in range(C_T, n):
                self.table.setItemDelegateForColumn(c, self._delegate)
                hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)

        def _sync(self):
            """표 → work(지금 단계)."""
            self._close_editor(keep_text=True)
            if self.stage == "sent":
                M.apply_sent_rows(self.work, self.cues)
            else:
                self.work["final"] = [list(r) for r in self.cues]

        def _show(self, stage):
            self.stage = stage
            n = self.ncols()
            rows = M.sent_rows(self.work) if stage == "sent" else [tuple(r) for r in (self.work.get("final") or [])]
            rows = [tuple(r)[:n] + ("",) * max(0, n - len(r)) for r in rows]
            self._end_add()
            self._close_editor()
            self.cues = video_subedit.norm(rows)
            self._undo.clear()
            self._redo.clear()
            self._time_row = None
            self._set_cols()
            self._refill(0 if self.cues else None)
            self._buttons()

        # ── ① 음성 인식 ──
        def run_asr(self) -> bool:
            from viewer import video_edit, video_fetch
            title = tr("영상 음성 인식")
            self._sync()
            if self.work["sentences"] and QMessageBox.question(
                    self, title, tr("다시 인식하면 지금의 원문 전체 자막·번역·최종 자막이 새로 바뀝니다(고친 것은 사라짐). 할까요?")) != QMessageBox.StandardButton.Yes:
                return False
            if not video_edit._asr_ready(self, title):
                return False
            if not video_fetch.ensure_local(self.mw, [self.video], title, parent=self):   # §4.7
                return False
            lang = self.cmb_lang.currentData() or ""
            use_terms = self.chk_terms.isChecked()
            pic = self.mw._photo_prefs() if hasattr(self.mw, "_photo_prefs") else {}
            pic["video_asr_lang"] = lang
            pic["video_asr_terms"] = use_terms
            if self.player is not None and self.playing():
                self.player.pause()
            src, dur = self.video, self.dur
            st, val = video_edit._job(self.mw, lambda progress: video_edit.asr_work(src, lang, dur, use_terms, progress),
                                      title, reads=[str(src)])
            if st == "ok" and val and val[0] == "empty":
                self.lbl_asr_result.setText(tr("말소리를 찾지 못했습니다 — 자막을 만들지 않았습니다."))
                return False
            if (st == "ok" and val and val[0] == "newer") or (st == "err" and str(val) == "newer"):
                QMessageBox.information(self, title, tr("이 동영상의 1차 자막 파일은 더 새 판 PolyPinax 가 만들었습니다 — 덮어쓰지 않았습니다. 새 판에서 만드세요."))
                return False
            if st != "ok" or not val:
                if st == "err":
                    QMessageBox.warning(self, title, tr("만들지 못했습니다: {e}").format(e=val))
                return False
            _kind, w, k = val
            self.work.clear()
            self.work.update(w)
            self._asked_tr = False
            msg = tr("원문 전체 자막 {n}문장 · 장면 바뀜 {s}곳").format(n=len(w["sentences"]), s=len(w.get("scenes") or []))
            if k:
                msg += " · " + tr("단어장 용어로 {k}곳 고침").format(k=k)
            self.lbl_asr_result.setText(msg)
            self.mw.status.showMessage(msg, 8000)
            self.step = None                         # 새 1차 — 표를 처음부터
            self.go_step(S_SENT)
            return True

        # ── 나누기 ──
        def make_final(self) -> bool:
            self._sync()
            if not self.work["sentences"]:
                QMessageBox.information(self, tr("자막 만들기·관리"), tr("원문 전체 자막이 없습니다."))
                return False
            if self.work.get("final") is not None and QMessageBox.question(
                    self, tr("자막 만들기·관리"), tr("최종 자막을 다시 나눌까요? 최종 자막에서 고친 것은 사라집니다.")) != QMessageBox.StandardButton.Yes:
                return False
            self.work["final"] = M.split_all(self.work)
            self.work.pop("final_stale", None)
            self._dirty = True
            self.step = None
            self.go_step(S_FINAL)
            return True

        # ── ③ 번역 ──
        def _ask_translate(self) -> None:
            """③ 에 처음 들어왔는데 추가 언어가 없다 — 원문에 따라 한국어·영어로 번역할지 묻는다(내장 번역이 되는 원문일 때만)."""
            from viewer.study import offline_mt as mt
            pair = M.pair_of(self.work)
            if self.step != S_LANG or M.codes(self.work) or not pair:
                return
            if not (mt.engine_importable() and mt.model_ready(pair)):
                return
            dst = {"en-ko": tr("한국어"), "ko-en": tr("영어")}[pair]
            box = QMessageBox(QMessageBox.Icon.Question, tr("추가 언어"),
                              tr("추가 언어가 없습니다. 원문 전체 자막을 {lang}로 번역할까요? (내장 번역, 인터넷 없음)").format(lang=dst), parent=self)
            box.setObjectName("subWorkAskTranslate")
            yes = box.addButton(tr("번역"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr("나중에"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(yes)
            from viewer import modal_util
            modal_util.run_modal(box)
            if box.clickedButton() is yes:
                self.add_translation()

        def add_translation(self) -> str | None:
            from viewer import video_edit
            from viewer.study import offline_mt as mt
            self._sync()
            title = tr("번역 추가")
            texts = [s["text"] for s in self.work["sentences"]]
            if not texts:
                QMessageBox.information(self, title, tr("원문 전체 자막이 없습니다."))
                return None
            pair = M.pair_of(self.work)
            hint = tr("'엑셀·CSV 보내기' 로 원문 전체 자막을 내보내 밖에서 번역한 뒤 '추가 언어 파일 올리기' 로 넣으세요.")
            if not pair:
                QMessageBox.information(self, title, tr("내장 번역은 영어↔한국어만 됩니다.") + " " + hint)
                return None
            if not (mt.engine_importable() and mt.model_ready(pair)):
                QMessageBox.information(self, title, tr("내장 번역 모델이 없습니다.") + " " + hint)
                return None
            if not self.work.get("lang"):
                self.work["lang"] = pair.split("-")[0]
            code = pair.split("-")[1]
            if code in M.codes(self.work) and QMessageBox.question(
                    self, title, tr("'{code}' 번역 열이 이미 있습니다. 새로 번역해 바꿀까요?").format(code=code)) != QMessageBox.StandardButton.Yes:
                return None
            label = tr("번역하는 중…")

            def work(progress):
                progress(0, 1, tr("번역 모델을 싣는 중…"))
                return M.translate(texts, pair, lambda d, t: progress(int(d), int(max(1, t)), label))
            st, val = video_edit._job(self.mw, work, title)
            if st == "err":
                QMessageBox.warning(self, title, tr("번역하지 못했습니다: {e}").format(e=val))
            if st != "ok":
                return None
            M.set_lang(self.work, code, val)
            self._dirty = True
            self.step = None
            self.go_step(S_LANG)
            self.mw.status.showMessage(tr("'{code}' 번역 자막을 더했습니다 ({n}문장).").format(code=code, n=len(val)), 6000)
            return code

        # ── ② 엑셀·CSV ──
        def _ask_save_path(self, default) -> str:
            fn, _f = QFileDialog.getSaveFileName(self, tr("엑셀·CSV 보내기"), default, tr("엑셀 파일 (*.xlsx)") + ";;" + tr("CSV 파일 (*.csv)"))
            return fn

        def _ask_open_path(self) -> str:
            fn, _f = QFileDialog.getOpenFileName(self, tr("엑셀·CSV 받기"), str(Path(self.video).parent), tr("엑셀·CSV 파일 (*.xlsx *.csv)"))
            return fn

        def excel_out(self):
            from viewer import video_edit
            self._sync()
            title = tr("엑셀·CSV 보내기")
            if not self.work["sentences"]:
                QMessageBox.information(self, title, tr("원문 전체 자막이 없습니다."))
                return None
            p = Path(self.video)
            fn = self._ask_save_path(str(p.with_name(p.stem + "_subtitles.xlsx")))
            if not fn:
                return None
            snap = copy.deepcopy(self.work)
            heads = [tr("자막"), tr("번호"), tr("시작"), tr("끝")]
            st, val = video_edit._job(self.mw, lambda _p: M.table_out(snap, fn, heads), title, cancellable=False)
            if st != "ok":
                if st == "err":
                    QMessageBox.warning(self, title, tr("저장하지 못했습니다: {e}").format(e=val))
                return None
            self.mw.status.showMessage(tr("원문 전체 자막을 보냈습니다: {name}").format(name=Path(str(val)).name), 6000)
            return Path(str(val))

        def excel_in(self):
            """엑셀·CSV 받기(②·③ 같은 길) — 원문·시각까지 1차를 갱신(`update_from_table`), 번역 열이 있으면 곧바로 ③ 추가 언어로."""
            from viewer import video_edit
            title = tr("엑셀·CSV 받기")
            fn = self._ask_open_path()
            if not fn:
                return None
            self._sync()
            st, got = video_edit._job(self.mw, lambda _p: M.table_in(fn), title, cancellable=False)
            if st != "ok":
                if st == "err":
                    QMessageBox.warning(self, title, tr("읽지 못했습니다: {e}").format(e=got))
                return None
            own = self.work.get("lang") or ""
            over = [c for c in got["order"] if c != own and c in M.codes(self.work) and any(got["langs"][c])]
            if over and QMessageBox.question(self, title, tr("이미 있는 번역 열을 받은 파일 것으로 바꿀까요? {codes}").format(
                    codes=", ".join(over))) != QMessageBox.StandardButton.Yes:
                got = dict(got, order=[c for c in got["order"] if c not in over])
            res = M.update_from_table(self.work, got)
            if not res["rows"]:
                QMessageBox.information(self, title, tr("받은 파일에 시작·끝·원문이 있는 줄이 없습니다."))
                self.step = None
                self.go_step(S_SENT)
                return None
            self._dirty = True
            msg = tr("원문 전체 자막을 갱신했습니다 — {n}문장, 바뀐 줄 {c}").format(n=res["rows"], c=res["changed"])
            if res["langs"]:
                msg += " · " + tr("추가 언어: {codes}").format(codes=", ".join(res["langs"]))
            self.mw.status.showMessage(msg, 8000)
            self.step = None
            self.go_step(S_LANG if res["langs"] else S_SENT)   # 사용자 지시 '받은 자료에 추가 언어가 있으면 바로 추가 언어 작업으로'
            return res

        # ── 저장 ──
        def _write(self, files, title, sent=False) -> bool:
            from viewer import video_asr, video_edit
            if M.readonly(self.work):                # 261211-145 C2 — 단추가 꺼져 있어도 단축키·닫기 '저장' 길까지 막는다
                QMessageBox.information(self, title, self.note.text())
                return False
            exist = [p for p, _c in files if p.exists() and str(p) not in self._ok_over]
            if exist and QMessageBox.question(self, title, tr("다음 자막 파일을 덮어씁니다: {names}\n저장할까요?").format(
                    names=", ".join(p.name for p in exist))) != QMessageBox.StandardButton.Yes:
                return False
            snap = copy.deepcopy(self.work)
            snap.pop("final_stale", None)

            def work(_progress):
                M.save_work(self.video, snap)
                out = []
                for p, cues in files:
                    video_asr.write_srt(cues, p)
                    out.append(str(p))
                return out
            st, val = video_edit._job(self.mw, work, title, cancellable=False)
            if st != "ok":
                if str(val) in ("newer", "cloud", "big"):   # M.WorkReadOnly — 그 사이 더 새 판이 같은 자리에, 덮어쓰지 않았다
                    val = tr("더 새 판이 만든 1차 파일이 있어 덮어쓰지 않았습니다")
                QMessageBox.warning(self, title, tr("저장하지 못했습니다: {e}").format(e=val))
                return False
            self._ok_over.update(val)
            self.saved_files = [Path(v) for v in val]
            if self.saved_files:
                self.saved_to = self.saved_files[0]
                self.mw.status.showMessage((tr("전체 문장 그대로 자막 파일을 썼습니다: {names}") if sent else tr("자막을 저장했습니다: {names}")).format(
                    names=" · ".join(p.name for p in self.saved_files)), 6000)
            else:
                self.mw.status.showMessage(tr("원문 전체 자막을 저장했습니다 — 자막 파일(.srt)은 나누기 뒤나 '전체 문장으로 적용' 으로 만듭니다."), 6000)
            self._dirty = False
            return True

        def save(self) -> bool:
            self._sync()
            files = M.final_files(self.video, self.work, self.orig_dst) if self.work.get("final") is not None else []
            return self._write(files, tr("자막 저장"))

        def apply_sent(self) -> bool:
            """② '전체 문장으로 적용'(사용자 지시 '전체문장 상태에서도 자막으로 적용할 수 있도록') — 나누지 않은 1차 문장 그대로 .srt 들."""
            self._sync()
            if not self.work["sentences"]:
                QMessageBox.information(self, tr("전체 문장으로 적용"), tr("원문 전체 자막이 없습니다."))
                return False
            files = M.final_files(self.video, self.work, self.orig_dst, rows=M.sent_rows(self.work))
            return self._write(files, tr("전체 문장으로 적용"), sent=True)

    return SubMakeDialog


def SubMakeDialog(*a, **k):
    global _CLS
    if _CLS is None:
        _CLS = _make_class()
    return _CLS(*a, **k)


def open_window(mw, src, work, orig_dst=None, dur_s=0.0, step=None, at_ms=None):
    """창을 띄운다(모달) — 저장한 원문 자막 경로 또는 None. 닫은 뒤 보고 있는 동영상 자막을 다시 읽는다.
    `at_ms` — 그 시각이 든 줄을 처음 고른다(텍스트 창 시각 여백에서 열 때, §4.19)."""
    from viewer import modal_util, video_edit
    if not dur_s:
        try:
            from viewer import video_doc
            dur_s = float(getattr(video_doc.info_cached(src), "duration_s", 0) or 0.0)
        except Exception:
            dur_s = 0.0
    dlg = SubMakeDialog(mw, str(src), work, dur_s, orig_dst, step)
    if at_ms is not None and dlg.cues:
        k = next((i for i, c in enumerate(dlg.cues) if c[0] <= at_ms < c[1]), None)
        if k is None:
            k = min(range(len(dlg.cues)), key=lambda i: abs(dlg.cues[i][0] - at_ms))
        dlg._refill(k)
    try:
        modal_util.run_modal(dlg)
        saved = dlg.saved_to
    finally:
        dlg.release()
    if saved is not None:
        video_edit._subs_refresh(mw, src, saved)
    return saved


def work_for(path, side_subs=(), choice=None) -> dict:
    """숨은 1차 파일이 있으면 그것, 없으면 옆 자막 파일들로(§4.22 — 고른(없으면 첫) 파일 = 원문, 최종 = 그 줄 그대로, 언어 꼬리 파일 = 번역 열),
    둘 다 없으면 빈 1차(① 음성 인식부터)."""
    w = M.load_work(path)
    if w is not None:
        return w
    subs = list(side_subs or ())
    if not subs:
        return M.new_work("")
    k = choice[1] if (choice and choice[0] == "file" and 0 <= choice[1] < len(subs)) else 0
    return M.work_from_files(path, subs, k)


def _open(mw, path, subs, sel, dur=0.0, at_ms=None, step=None):
    from viewer import video_edit
    # 261211-145 C6: 숨은 1차 파일 읽기는 배경에서(클라우드 전용·큰 파일이 메인을 세우지 않게)
    st, w = video_edit._job(mw, lambda _progress: work_for(path, subs, ("file", sel[0]) if sel else None),
                            tr("자막 만들기·관리"), cancellable=False, reads=[str(path)])
    if st != "ok":
        if st == "err":
            mw.status.showMessage(tr("1차 파일을 읽지 못했습니다: {e}").format(e=w), 6000)
        return None
    return open_window(mw, path, w, dur_s=dur, step=step, at_ms=at_ms)


def ui_open(mw, pb, at_ms=None, step=None):
    """CC 메뉴 '자막 만들기·관리'(`polyvidSubsWork`)·자막 없음 물음 [자막 만들기] — 지금 동영상."""
    if not pb.path:
        return None
    if pb.playing():
        pb.pause()
    pb.sub_edit_end(False)
    dur = pb.player.duration() / 1000.0 if (pb.player is not None and pb.player.duration() > 0) else 0.0
    return _open(mw, pb.path, list(pb._side_subs), pb.subs_files(), dur, at_ms, step)


def ui_open_path(mw, src):
    """동영상 메뉴 '자막 만들기'(하나) — 본문에 열려 있으면 그 재생기 길, 아니면 그 파일의 옆 자막을 읽어."""
    from viewer.pathutil import norm_key
    for mv in getattr(mw, "_mv", None) or [getattr(mw, "main_view", None)]:
        pb = mv.__dict__.get("_polyvid") if mv is not None else None
        if pb is not None and pb.path and norm_key(str(pb.path)) == norm_key(str(src)) and not pb.live_for:
            return ui_open(mw, pb)
    from viewer import video_fetch, video_subs
    if not video_fetch.ensure_local(mw, [src], tr("자막 만들기·관리")):
        return None
    return _open(mw, str(src), video_subs.load_files(src), [])
