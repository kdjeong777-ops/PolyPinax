"""자막 만들기 창 (동영상 보기 SOT §4.20, 261211-142, 사용자 지시) — 자막 편집 창(§4.17)을 물려받는다.

두 단계: **1차 문장**(음성 인식한 전체 문장 · 번역 열) → **최종으로 나누기**(장면 바뀜·말 쉼·두 줄, 번역은 원문과 같은 시간)
→ **최종 자막**(편집 창 그대로 고침). 번역 추가(내장 영어↔한국어) · 엑셀로 저장 · 엑셀 불러오기(밖에서 번역한 열).
저장 = 숨은 `<이름>.subwork.json` + (나눈 뒤면) `<이름>.srt`·`<이름>.<언어>.srt`. 데이터 일은 `video_submake`(Qt 없음).
"""
from __future__ import annotations

import copy
from pathlib import Path

from viewer.i18n import tr
from viewer import video_submake as M

_CLS = None


def _make_class():
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QMessageBox, QPushButton
    from viewer import video_subedit
    Base = video_subedit.dialog_base()
    C_T = 2

    class SubMakeDialog(Base):
        """자막 만들기 창 — 표 열은 시작·끝·원문·번역 언어들(1차·최종 같은 열)."""

        def __init__(self, mw, video, work, dur_s=0.0, orig_dst=None):
            super().__init__(mw, video, None, M.sent_rows(work), dur_s)
            self.work = work
            self.stage = "sent"
            self.orig_dst = str(orig_dst) if orig_dst else None
            self.saved_files = []
            self._ok_over = set()                    # 이 창이 쓴 파일 — 다시 저장할 때는 묻지 않는다
            self.setObjectName("videoSubMakeDialog")
            self.setWindowTitle(tr("자막 만들기 — {name}").format(name=Path(self.video).name))
            row = QHBoxLayout()
            row.setSpacing(6)

            def btn(text, tip, fn, name, check=False):
                b = QPushButton(text, self)
                b.setToolTip(tip)
                b.setObjectName(name)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.setCheckable(check)
                b.clicked.connect(fn)
                row.addWidget(b)
                return b
            self.btn_sent = btn(tr("1차 문장"), tr("음성 인식한 전체 문장 — 번역은 이 문장을 통째로 옮깁니다"),
                                lambda: self.go("sent"), "subMakeStageSent", True)
            self.btn_final = btn(tr("최종 자막"), tr("읽기 쉽게 나눈 자막 — 저장하면 .srt 파일이 됩니다"),
                                 lambda: self.go("final"), "subMakeStageFinal", True)
            grp = QButtonGroup(self)
            grp.setExclusive(True)
            grp.addButton(self.btn_sent)
            grp.addButton(self.btn_final)
            self.btn_split_all = btn(tr("최종 자막으로 나누기"),
                                     tr("1차 문장을 장면 바뀜·말 쉼·두 줄 길이로 나눠 최종 자막을 만듭니다 — 번역 열도 원문과 같은 시간으로"),
                                     self.make_final, "subMakeSplit")
            sep = QFrame(self)
            sep.setFrameShape(QFrame.Shape.VLine)
            sep.setFrameShadow(QFrame.Shadow.Sunken)
            row.addWidget(sep)
            btn(tr("번역 추가"), tr("1차 문장을 내장 번역으로 옮겨 언어 열을 더합니다(영어↔한국어, 인터넷 없음)"),
                self.add_translation, "subMakeAddLang")
            btn(tr("엑셀로 저장"), tr("1차 문장을 엑셀로 — 오른쪽 열에 다른 언어 번역을 더해 다시 불러올 수 있습니다"),
                self.excel_out, "subMakeExcelOut")
            btn(tr("엑셀 불러오기"), tr("밖에서 번역한 엑셀의 언어 열(다섯째 열부터, 머리글 = 언어)을 1차 번역으로 넣습니다"),
                self.excel_in, "subMakeExcelIn")
            row.addStretch(1)
            self.layout().insertLayout(1, row)
            self.note.setText(tr("먼저 1차 문장(전체 문장)을 확인·고치고, 필요하면 번역을 더한 뒤 '최종 자막으로 나누기' 를 누르세요. "
                                 "최종 자막에서 나누기·합치기·지우기·시간을 고치면 모든 언어 열이 함께 바뀝니다. "
                                 "저장하면 최종 자막을 같은 이름의 .srt(번역은 .<언어>.srt)로 씁니다 — 1차는 동영상 옆 숨은 파일에 남아 다시 열 수 있습니다."))
            ro = M.readonly(self.work)
            if ro:                                   # 261211-145 C2: 더 새 판·클라우드 전용·너무 큰 1차 — 읽기만, 저장 막음(릴리스 SOT §2.4 ③)
                self.note.setText({"newer": tr("이 1차 파일은 더 새 판 PolyPinax 가 만들었습니다 — 이 판에서는 읽기만 하고 저장하지 않습니다(새 판에서 고치세요)."),
                                   "cloud": tr("이 1차 파일은 클라우드에만 있습니다 — 먼저 받은 뒤 다시 여세요. 지금은 읽기만 합니다."),
                                   "big": tr("이 1차 파일이 너무 커서 읽지 않았습니다 — 저장하지 않습니다.")}.get(ro, ""))
                self.btn_save.setEnabled(False)
                self.btn_save.setToolTip(self.note.text())
            self._show("sent")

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
            self.btn_sent.setChecked(stage == "sent")
            self.btn_final.setChecked(stage == "final")
            self.btn_final.setEnabled(self.work.get("final") is not None)

        def go(self, stage):
            if stage == self.stage:
                self.btn_sent.setChecked(stage == "sent")
                self.btn_final.setChecked(stage == "final")
                return
            if stage == "final" and self.work.get("final") is None:
                self._show(self.stage)
                return
            self._sync()
            self._show(stage)

        # ── 나누기 ──
        def make_final(self) -> bool:
            self._sync()
            if not self.work["sentences"]:
                QMessageBox.information(self, tr("자막 만들기"), tr("1차 문장이 없습니다."))
                return False
            if self.work.get("final") is not None and QMessageBox.question(
                    self, tr("자막 만들기"), tr("최종 자막을 다시 나눌까요? 최종 자막에서 고친 것은 사라집니다.")) != QMessageBox.StandardButton.Yes:
                return False
            self.work["final"] = M.split_all(self.work)
            self._dirty = True
            self._show("final")
            return True

        # ── 번역 ──
        def add_translation(self) -> str | None:
            from viewer import video_edit
            from viewer.study import offline_mt as mt
            self._sync()
            title = tr("번역 추가")
            texts = [s["text"] for s in self.work["sentences"]]
            if not texts:
                QMessageBox.information(self, title, tr("1차 문장이 없습니다."))
                return None
            pair = M.pair_of(self.work)
            hint = tr("'엑셀로 저장' 으로 1차 문장을 내보내 밖에서 번역한 뒤 '엑셀 불러오기' 로 넣으세요.")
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
            self._add_lang(code, val)
            self.mw.status.showMessage(tr("'{code}' 번역 자막을 더했습니다 ({n}문장).").format(code=code, n=len(val)), 6000)
            return code

        def _add_lang(self, code, texts):
            M.set_lang(self.work, code, texts)
            self._dirty = True
            self._show(self.stage)

        # ── 엑셀 ──
        def _ask_save_path(self, default) -> str:
            fn, _f = QFileDialog.getSaveFileName(self, tr("엑셀로 저장"), default, tr("엑셀 파일 (*.xlsx)"))
            return fn

        def _ask_open_path(self) -> str:
            fn, _f = QFileDialog.getOpenFileName(self, tr("엑셀 불러오기"), str(Path(self.video).parent), tr("엑셀 파일 (*.xlsx)"))
            return fn

        def excel_out(self):
            from viewer import video_edit
            self._sync()
            title = tr("엑셀로 저장")
            if not self.work["sentences"]:
                QMessageBox.information(self, title, tr("1차 문장이 없습니다."))
                return None
            p = Path(self.video)
            fn = self._ask_save_path(str(p.with_name(p.stem + "_subtitles.xlsx")))
            if not fn:
                return None
            snap = copy.deepcopy(self.work)
            heads = [tr("자막"), tr("번호"), tr("시작"), tr("끝")]
            st, val = video_edit._job(self.mw, lambda _p: M.excel_out(snap, fn, heads), title, cancellable=False)
            if st != "ok":
                if st == "err":
                    QMessageBox.warning(self, title, tr("저장하지 못했습니다: {e}").format(e=val))
                return None
            self.mw.status.showMessage(tr("1차 문장을 엑셀로 저장했습니다: {name}").format(name=Path(str(val)).name), 6000)
            return Path(str(val))

        def excel_in(self):
            from viewer import video_edit
            title = tr("엑셀 불러오기")
            fn = self._ask_open_path()
            if not fn:
                return None
            self._sync()
            st, got = video_edit._job(self.mw, lambda _p: M.excel_in(fn), title, cancellable=False)
            if st != "ok":
                if st == "err":
                    QMessageBox.warning(self, title, tr("읽지 못했습니다: {e}").format(e=got))
                return None
            if not self.work["sentences"]:                 # 1차가 없다 — 엑셀의 시작·끝·원문으로
                w = M.work_from_excel(got, self.work.get("lang") or "")
                if not w["sentences"]:
                    QMessageBox.information(self, title, tr("엑셀에 시작·끝·원문이 있는 줄이 없습니다."))
                    return None
                w["scenes"] = self.work.get("scenes") or []
                self.work.clear()
                self.work.update(w)
            own = self.work.get("lang") or ""
            langs = {c: v for c, v in M.excel_langs_for(self.work, got).items() if c != own and any(v)}
            if not langs:
                QMessageBox.information(self, title, tr("엑셀에 번역 열이 없습니다 — 원문 오른쪽(다섯째 열부터)에 머리글을 언어(ko·en·ja …)로 넣으세요."))
                self._show(self.stage)
                return None
            over = [c for c in langs if c in M.codes(self.work)]
            if over and QMessageBox.question(self, title, tr("이미 있는 번역 열을 엑셀 것으로 바꿀까요? {codes}").format(
                    codes=", ".join(over))) != QMessageBox.StandardButton.Yes:
                return None
            for c, v in langs.items():
                M.set_lang(self.work, c, v)
            self._dirty = True
            self._show(self.stage)
            self.mw.status.showMessage(tr("엑셀에서 번역 열을 불러왔습니다: {codes}").format(codes=", ".join(langs)), 6000)
            return list(langs)

        # ── 저장 ──
        def save(self) -> bool:
            from viewer import video_asr, video_edit
            title = tr("자막 저장")
            if M.readonly(self.work):                # 261211-145 C2 — 단추가 꺼져 있어도 단축키·닫기 '저장' 길까지 막는다
                QMessageBox.information(self, title, self.note.text())
                return False
            self._sync()
            files = M.final_files(self.video, self.work, self.orig_dst) if self.work.get("final") is not None else []
            exist = [p for p, _c in files if p.exists() and str(p) not in self._ok_over]
            if exist and QMessageBox.question(self, title, tr("다음 자막 파일을 덮어씁니다: {names}\n저장할까요?").format(
                    names=", ".join(p.name for p in exist))) != QMessageBox.StandardButton.Yes:
                return False
            snap = copy.deepcopy(self.work)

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
                self.mw.status.showMessage(tr("자막을 저장했습니다: {names}").format(
                    names=" · ".join(p.name for p in self.saved_files)), 6000)
            else:
                self.mw.status.showMessage(tr("1차 문장을 저장했습니다 — 자막 파일(.srt)은 '최종 자막으로 나누기' 뒤에 만듭니다."), 6000)
            self._dirty = False
            return True

    return SubMakeDialog


def SubMakeDialog(*a, **k):
    global _CLS
    if _CLS is None:
        _CLS = _make_class()
    return _CLS(*a, **k)


def open_window(mw, src, work, orig_dst=None, dur_s=0.0):
    """창을 띄운다(모달) — 저장한 원문 자막 경로 또는 None. 닫은 뒤 보고 있는 동영상 자막을 다시 읽는다."""
    from viewer import modal_util, video_edit
    if not dur_s:
        try:
            from viewer import video_doc
            dur_s = float(getattr(video_doc.info_cached(src), "duration_s", 0) or 0.0)
        except Exception:
            dur_s = 0.0
    dlg = SubMakeDialog(mw, str(src), work, dur_s, orig_dst)
    try:
        modal_util.run_modal(dlg)
        saved = dlg.saved_to
    finally:
        dlg.release()
    if saved is not None:
        video_edit._subs_refresh(mw, src, saved)
    return saved


def work_for(path, side_subs=(), choice=None) -> dict:
    """CC '자막 만들기 창' — 숨은 1차 파일이 있으면 그것, 없으면 고른(없으면 첫) 옆 자막을 문장으로 이어(§4.20 의 7), 둘 다 없으면 빈 1차."""
    w = M.load_work(path)
    if w is not None:
        return w
    subs = list(side_subs or ())
    k = choice[1] if (choice and choice[0] == "file" and 0 <= choice[1] < len(subs)) else (0 if subs else None)
    if k is None:
        return M.new_work("")
    from viewer import video_subs
    f, cues = subs[k]
    lang = video_subs.lang_tag(f) or ""
    w = M.new_work(lang if lang in ("ko", "en", "ja", "zh") else "", M.sentences_from_cues(cues))
    return w


def ui_open(mw, pb):
    """CC 메뉴 '자막 만들기 창'(`polyvidSubsWork`) — 지금 동영상."""
    if not pb.path:
        return None
    if pb.playing():
        pb.pause()
    dur = pb.player.duration() / 1000.0 if (pb.player is not None and pb.player.duration() > 0) else 0.0
    from viewer import video_edit
    path, subs, sel = pb.path, list(pb._side_subs), pb.subs_files()
    # 261211-145 C6: 숨은 1차 파일 읽기는 배경에서(클라우드 전용·큰 파일이 메인을 세우지 않게)
    st, w = video_edit._job(mw, lambda _progress: work_for(path, subs, ("file", sel[0]) if sel else None),
                            tr("자막 만들기 창"), cancellable=False, reads=[str(path)])
    if st != "ok":
        if st == "err":
            mw.status.showMessage(tr("1차 파일을 읽지 못했습니다: {e}").format(e=w), 6000)
        return None
    return open_window(mw, path, w, dur_s=dur)
