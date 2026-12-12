# -*- coding: utf-8 -*-
"""형식 변환 진입 (형식 변환 SOT §2, 261014-11) — 메뉴 넷이 모두 `action_convert` 하나로 들어온다.

- 파일·도구 탭 '변환...'(261025-5, 종전 '변환해서 내보내기') · 책갈피창 우클릭 '변환...'(하위 메뉴 없음, 여러 파일이면 일괄) · 썸네일 우클릭 '선택한 쪽 변환 ▸'.
- 실행은 `_run_merge_job`(배경 스레드 + 진행창 + 취소, 응답성 SOT §4). 문서·DB 는 그 스레드에서 `PageSource` 가 연다.

방식은 §11.11 표준: **본문 그대로 옮긴 믹스인**(`class MainWindow(ConvertMixin, ...)`).
"""
from __future__ import annotations

import os
from viewer.modal_util import run_modal
from pathlib import Path

from PyQt6.QtWidgets import QMenu, QMessageBox

from viewer.i18n import tr


class ConvertMixin:
    def convert_format_menu(self, parent, title: str, on_pick) -> QMenu:
        """형식 하위 메뉴 — 다 만든 형식만(SOT §1). `on_pick(형식 키)`."""
        from viewer import convert
        m = QMenu(title, parent)
        m.setToolTipsVisible(True)
        for f in convert.ready_formats():
            a = m.addAction(tr(f.label))
            if not convert.available(f.key):      # 261113-3(§5): Word 가 없으면 흐리게 + 까닭
                a.setEnabled(False)
                a.setToolTip(tr(convert.WORD_REQUIRED))
            a.triggered.connect(lambda _=False, k=f.key: on_pick(k))
        return m

    def _convert_ext_ai(self) -> tuple:
        """'문서 번역'(형식 변환 SOT §2.6) 외부 AI 를 고를 수 있나 — (된다, 안 되는 까닭). `_translate_auth_ready_or_warn` 과 같은 기준."""
        from viewer.convert import translate_doc
        try:
            from viewer.study import translate_api as _tapi
            mod = _tapi.available()
        except Exception:
            mod = False
        auth = (self._prefs.get("translate_auth") or "api").strip()
        key = (self._prefs.get("anthropic_api_key") or "").strip()
        ok = bool(mod and (auth == "login" or key))
        return ok, ("" if ok else tr(translate_doc.EXT_NEEDS))

    def _convert_translate_opts(self, dlg) -> dict:
        """창에서 고른 엔진 + (외부면) 연결 값 — 메인에서 떠서 배경 일감에 넘긴다(설정을 배경에서 읽지 않는다)."""
        opts = dlg.translate_options()
        if opts.get("engine") == "external":
            opts["api"] = {"key": (self._prefs.get("anthropic_api_key") or "").strip(),
                           "auth": (self._prefs.get("translate_auth") or "api").strip(),
                           "model": self._prefs.get("translate_model") or ""}
        return opts

    def action_convert(self, files=None, fmt: str | None = None, pages=None) -> bool:
        """변환 창을 띄우고 고른 대로 변환한다. 변환했으면 True."""
        from viewer import convert
        from viewer.widgets.convert_dialog import ConvertDialog
        mv = self.main_view
        if not files:
            cur = mv.current_file() if mv else None
            files = [cur] if cur else []
        if getattr(self, "_photo_mode", False):
            return self._photo_convert([str(f) for f in files if f], fmt)    # 사진 보기 SOT §4.35(261104-10 P4-b)
        files = [str(f) for f in files if f and str(f).lower().endswith(".pdf") and Path(f).exists()]
        if not files:
            QMessageBox.information(self, tr("변환"), tr("변환할 PDF 를 먼저 여세요."))
            return False
        self._lite_heavy_notice(tr("변환"))                 # 261021-1(응답성 SOT §4.7)
        if pages is not None:
            # 썸네일에서 — 저장 전 쪽 편집이 있으면 파일의 쪽 번호와 다르다(SOT §2.2)
            pt = self.page_thumbs
            doc = getattr(pt, "_doc", None)
            if doc is not None and str(doc.path) == files[0] and pt.is_page_dirty():
                QMessageBox.information(self, tr("변환"),
                                        tr("썸네일에서 바꾼 쪽 순서·삭제·끼운 쪽을 먼저 저장한 뒤 변환하세요."))
                return False
        n = 0
        try:
            import fitz
            from viewer import secure_store
            d = fitz.open(files[0])
            if d.needs_pass:
                d.authenticate(secure_store.recall_any(files[0]) or "")
            n = d.page_count
            d.close()
        except Exception:
            n = 0
        from viewer.widgets.ocr_math_check import PREF_KEY as _MK, pref_on as _math_on
        dlg = ConvertDialog(self, files=files, page_count=n, preset=fmt, picked_pages=pages,
                            prefs=self._prefs.setdefault("convert_image", {}),      # 261117-5(§2.3.1) 이미지 고른 값 기억
                            folder_prefs=self._prefs.setdefault("convert_folder", {}),
                            table_prefs=self._prefs.setdefault("convert_table", {}),     # 261205-49(§1.8) 표/그림 기억
                            fmt_prefs=self._prefs.setdefault("convert_formats", {}),     # 261211-42(§5) 체크한 형식들 기억
                            math=_math_on(self._prefs), ext_ai=self._convert_ext_ai())
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return False
        keys = dlg.format_keys()                            # 261211-42(§2.1·§5): 여러 형식을 한 번에
        self._prefs[_MK] = dlg.math_ocr()                   # 261202-4(단어학습 SOT §14.26): OCR 창과 한 값
        trans = self._convert_translate_opts(dlg) if any(k in convert.TRANSLATE_KEYS for k in keys) else None
        if dlg.folder():                                    # [폴더 고르기] 로 폴더를 골랐다(§2.5)
            return self._run_convert_folder(dlg.folder(), keys, dlg.image_options(), dlg.folder_options(),
                                            math=dlg.math_ocr(), translate=trans, table=dlg.table_options())
        sel = dlg.pages() if len(files) == 1 else None
        return self._run_convert(files, keys, sel, image=dlg.image_options(), math=dlg.math_ocr(), translate=trans,
                                 table=dlg.table_options())

    def action_convert_folder(self, folder, fmt: str | None = None) -> bool:
        """폴더 변환(형식 변환 SOT §2.5, 261202-6) — 책갈피창 폴더 줄 '변환 (폴더)'. 같은 변환 창을 폴더 모드로 연다."""
        from viewer.widgets.convert_dialog import ConvertDialog
        folder = str(folder or "")
        if getattr(self, "_photo_mode", False) or not folder or not os.path.isdir(folder):
            return False
        self._lite_heavy_notice(tr("변환"))
        from viewer.widgets.ocr_math_check import PREF_KEY as _MK, pref_on as _math_on
        dlg = ConvertDialog(self, files=(), preset=fmt, folder=folder,
                            prefs=self._prefs.setdefault("convert_image", {}),
                            folder_prefs=self._prefs.setdefault("convert_folder", {}),
                            table_prefs=self._prefs.setdefault("convert_table", {}),     # 261205-49(§1.8) 표/그림 기억
                            fmt_prefs=self._prefs.setdefault("convert_formats", {}),     # 261211-42(§5)
                            math=_math_on(self._prefs), ext_ai=self._convert_ext_ai())
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return False
        self._prefs[_MK] = dlg.math_ocr()
        from viewer import convert
        keys = dlg.format_keys()
        trans = self._convert_translate_opts(dlg) if any(k in convert.TRANSLATE_KEYS for k in keys) else None
        return self._run_convert_folder(dlg.folder() or folder, keys, dlg.image_options(), dlg.folder_options(),
                                        math=dlg.math_ocr(), translate=trans, table=dlg.table_options())

    def _run_convert_folder(self, root, keys, image, opts, math: bool = False, translate=None, table=None) -> bool:
        """폴더 안 PDF 를 `folder_batch.run_queue` 로 하나씩(응답성 SOT §4.10) — 저장 위치·건너뛰기는 §2.5.
        `keys` — 형식 하나(글) 또는 여럿(261211-42: 파일마다 고른 형식을 차례로, 형식마다 건너뛰기를 따로 본다)."""
        keys = [keys] if isinstance(keys, str) else list(keys)
        from viewer import convert, folder_batch
        from viewer.text_word import snapshot_fixes
        from viewer.twoup import MergeCancelled
        root = str(root)
        dest = opts.get("dest_dir") or None
        skip = bool(opts.get("skip", True))
        fixes = snapshot_fixes()
        forced_all = getattr(self, "_text_force_ocr", None) or set()
        left = []                                            # 취소 뒤 지우지 못한 결과(261211-68 K5)

        def _do_one(src, progress, _cancelled):
            out_dir = None
            if dest:                                         # 고른 폴더 — 원본 폴더 아래 하위 구조 그대로
                rel = os.path.relpath(os.path.dirname(src), root)
                out_dir = os.path.normpath(os.path.join(dest, rel)) if rel != "." else dest
            todo, old = [], None
            for key in keys:
                o = convert.fresh_result(src, key, image, out_dir) if skip else None
                if o is None:
                    todo.append(key)
                else:
                    old = old or o
            if not todo:
                return folder_batch.SKIP, tr("결과가 이미 있습니다: {name}").format(name=old.name), str(old)
            forced = {int(p) for (f, p) in forced_all if str(f) == str(src)}
            outs, why = [], None

            def prog(j, done, total, label):               # 형식 여럿이면 파일 칸을 형식마다 나눈다(막대만)
                total = max(1, int(total))
                return progress(j * 1000 + int(1000 * done / total), len(todo) * 1000, label)
            try:                                            # 형식 여럿이면 분석을 함께(형식 변환 SOT §1.10)
                got = convert.run_many(src, todo, None, fixes=fixes, forced_pages=forced, progress=prog, image=image,
                                       out_dir=out_dir, math_ocr=bool(math), translate=translate, table=table)
            except convert.Cancelled as e:
                left.extend(e.left)
                raise MergeCancelled()
            for _k, out, err in got:
                if err is None:
                    outs.append(str(out))
                elif isinstance(err, convert.NothingToWrite):
                    why = tr("표가 없습니다")
                else:                                       # 종전처럼 형식 실패는 이 파일 실패로 올린다(folder_batch 가 받는다)
                    raise err
            if not outs:
                return folder_batch.FAIL, why, None
            return folder_batch.OK, None, outs[0]

        res = folder_batch.run_queue(self, _do_one, title=tr("변환"), root=root, subfolders=bool(opts.get("sub", True)), lower=True)
        if res.get("busy"):
            return False
        c = folder_batch.counts(res)
        if res.get("cancelled"):
            self.status.showMessage(self._convert_cancel_text(left) + "  "
                                    + tr('변환 {ok}개 · 건너뜀 {skip}개 · 실패 {bad}개').format(
                                        ok=c["ok"], skip=c["skip"], bad=c["fail"]), 8000)
            return c["ok"] > 0
        if res.get("err") and not res.get("done"):
            QMessageBox.warning(self, tr("변환"), res.get("err"))
            return False
        if not res.get("done"):
            QMessageBox.information(self, tr("변환"), tr("변환할 PDF 가 없습니다."))
            return False
        bad = [(p, w) for p, s, w, _r in res["done"] if s == folder_batch.FAIL]
        msg = (tr('변환 {ok}개 · 건너뜀 {skip}개 · 실패 {bad}개').format(ok=c["ok"], skip=c["skip"], bad=c["fail"])
               + "".join("\n· %s — %s" % (Path(p).name, w) for p, w in bad[:folder_batch.SUMMARY_LIST]))
        from viewer.convert import untranslated          # 형식 변환 SOT §2.6.1(261205-50): 미번역 단어 엑셀 한 줄
        msg = untranslated.with_note(msg, [r for _p, s, _w, r in res["done"] if s == folder_batch.OK])
        if c["ok"]:
            self.status.showMessage(msg.split("\n")[0], 8000)
            if QMessageBox.question(self, tr("변환"), msg + "\n\n" + tr("폴더를 열까요?")) == QMessageBox.StandardButton.Yes:
                self._open_folder_path(dest or root)
        else:
            QMessageBox.information(self, tr("변환"), msg)
        return c["ok"] > 0

    @staticmethod
    def _convert_cancel_text(left) -> str:
        """취소 상태줄 — 보조 프로세스를 강제로 끝내 만들던 파일을 지우지 못했으면 '지웠습니다' 대신 그 파일(형식 변환 SOT §1.10, 261211-68 K5)."""
        if not left:
            return tr("변환을 취소했습니다 — 만들던 파일은 지웠습니다.")
        return tr("변환을 취소했습니다 — 만들던 파일을 지우지 못했습니다: {name}").format(
            name=", ".join(Path(p).name for p in left[:3]) + (" …" if len(left) > 3 else ""))

    def _open_folder_path(self, folder) -> None:
        """폴더 변환의 끝 — 결과 폴더(원본 옆이면 고른 폴더)를 탐색기로 연다."""
        try:
            os.startfile(str(folder))                     # noqa: S606 — 사용자가 고른 폴더
        except Exception:
            pass

    def _photo_convert(self, files, fmt=None) -> bool:
        """사진 모드 '변환'(사진 보기 SOT §4.46, 261112-15 사용자 결정 '창 하나에 두 묶음') — 변환 창: 그림으로 저장(형식·바탕 지우기·
        흑백·색 바꾸기·가리기·보정) + 문서로(아래 `_photo_convert_doc`). 문서 형식이 정해져 오면 곧바로 문서로."""
        from viewer import convert
        from viewer.widgets.image_tune_dialog import ImageTuneDialog
        if fmt in convert.PHOTO_KEYS:
            return self._photo_convert_doc(files, fmt)
        files = [str(f) for f in files if f and self._is_photo_path(f) and Path(f).exists()]
        if not files:
            QMessageBox.information(self, tr("변환"), tr("변환할 사진을 먼저 여세요."))
            return False

        def saved(src, dst):
            for bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None)):
                if bt is not None:
                    try:
                        bt.add_or_refresh_file(dst, after=src)
                    except Exception:
                        pass
        dlg = ImageTuneDialog(self, files, kind="photo",
                              rots={f: self._photo_rot_for(f) for f in files}, crops={f: self._photo_crop_for(f) for f in files},
                              on_saved=saved, doc_fn=lambda fs=list(files): self._photo_convert_doc(fs),
                              copy_fn=lambda img, png, done: self._copy_image_to_clipboard(img, done, png=png),
                              can_save=not self._photo_any_cached(files),
                              prefs=self._prefs.setdefault("image_tune", {}))
        self._image_tune_dlg = dlg
        try:
            run_modal(dlg)
        finally:
            self._image_tune_dlg = None
        if dlg.saved:
            self.status.showMessage(tr("새 파일 {n}장을 만들었습니다.").format(n=len(dlg.saved)), 5000)
        return bool(dlg.saved)

    def _photo_tune(self, view=None) -> bool:
        """꾸미기 줄 [다듬기](사진 보기 SOT §4.46, 261207-31 사용자 지시·결정) — 지금 사진 한 장의 '다듬기' 창(변환 창과 같은 창·같은 기억).
        [적용] = 다듬은 그림을 같은 이름·형식으로 쓰고 원본은 백업 자리(`_원본`) — 원본을 고치는 사진 작업 잠금 하나(§4.17 D17)를 같이 쓴다."""
        from viewer.widgets.image_tune_dialog import ImageTuneDialog
        mv = view or self.main_view
        if view is not None and view in (getattr(self, "_mv", None) or []):
            try:
                self._set_active_pane(self._mv.index(view))
            except Exception:
                pass
        cur = mv.current_file() if mv is not None else None
        cur = str(cur) if cur else ""
        if not cur or not self._is_photo_path(cur) or not Path(cur).exists():
            self.status.showMessage(tr("다듬을 사진을 먼저 여세요."), 4000)
            return False
        snap = {}                                        # 사진 → (처음 [적용] 전 사이드카 기록, 백업) — 되돌리기·다시 [적용]
        holder = {}

        def guard(on: bool) -> bool:
            if not on:
                self._photo_orig_busy = False
                return True
            dlg_ = holder.get("dlg")
            if self._in_edit() and getattr(self, "_edit_dirty", False):
                QMessageBox.information(dlg_, tr("다듬기"), tr("저장하지 않은 편집이 있습니다 — 먼저 [저장] 한 뒤 적용하세요."))
                return False
            if self.__dict__.get("_photo_orig_busy"):
                QMessageBox.information(dlg_, tr("다듬기"), tr("원본 사진을 바꾸는 작업이 아직 끝나지 않았습니다 — 끝난 뒤 다시 하세요."))
                return False
            self._photo_sync_backup_dir()                # 환경설정의 백업 폴더를 photo_backup 에
            self._photo_orig_busy = True
            return True

        def apply(pairs):
            p = holder["dlg"].params() if holder.get("dlg") is not None else {}
            trimmed = bool(p.get("trim")) and p.get("bg", "none") != "none"
            note = ""
            for src, bk in pairs:
                st = self._meta_store_for(src)
                if src not in snap:
                    snap[src] = (st.export_entry(src) if st is not None else None, bk)
                    if st is not None:
                        self._photo_tune_meta(st, src, bk)
                if st is not None and trimmed and (st.pages_with_drawings(src) or st.pages_with_images(src)):
                    st.clear_drawings(src)
                    st.clear_images(src)
                    note = tr("빈 여백을 잘라 크기가 바뀌어 꾸밈을 지웠습니다 — [적용 되돌리기] 로 살아납니다.")
                if st is not None:
                    try:
                        st.save()
                    except Exception:
                        pass
                self._photo_tune_refresh(src)

            def undo():
                for src, (entry, _bk) in list(snap.items()):
                    st = self._meta_store_for(src)
                    if st is not None:
                        st.drop_entry(src)
                        if entry:
                            st.import_entry(src, entry)
                        try:
                            st.save()
                        except Exception:
                            pass
                    self._photo_tune_refresh(src)
                snap.clear()
            return undo, note

        dlg = ImageTuneDialog(self, [cur], kind="photo", title=tr("다듬기"),
                              rots={cur: self._photo_rot_for(cur)}, crops={cur: self._photo_crop_for(cur)},
                              on_saved=lambda src, dst: [bt.add_or_refresh_file(dst, after=src)
                                                         for bt in (self.bookmark_tree, getattr(self, "bookmark_tree_right", None))
                                                         if bt is not None],
                              copy_fn=lambda img, png, done: self._copy_image_to_clipboard(img, done, png=png),
                              can_save=not self._photo_any_cached([cur]),
                              prefs=self._prefs.setdefault("image_tune", {}), apply_fn=apply, guard=guard)
        holder["dlg"] = dlg
        self._image_tune_dlg = dlg
        try:
            run_modal(dlg)
        finally:
            self._image_tune_dlg = None
        return bool(dlg.saved or snap)

    def _photo_tune_meta(self, st, src, bk) -> None:
        """사진 [적용] 뒤 사이드카(§4.46) — 보기 회전·크롭은 화소에 들어갔으니 지우고, 꾸밈은 보이는 자리 그대로 새 판으로
        (`_photo_deco_in` 과 같은 계산 — 다만 돌리기 전 크기는 **백업한 원본**에서: 원래 이름 자리는 이미 새 그림이다)."""
        rot = st.photo_rotation(src)
        box0 = st.photo_crop(src)
        if rot or box0:
            from viewer import photo_crop, photo_deco
            from viewer.photo_io import oriented_size
            w0, h0 = oriented_size(bk) if rot else (0, 0)
            boxv = photo_crop.to_view(box0, rot) if box0 else None
            for p0 in sorted(set(st.pages_with_drawings(src)) | set(st.pages_with_images(src))):
                for images, get, put in ((False, st.get_drawings, st.set_drawings), (True, st.get_images, st.set_images)):
                    items = get(src, p0)
                    if not items:
                        continue
                    if rot and w0 and h0:
                        items = (photo_deco.rotate_images if images else photo_deco.rotate_strokes)(items, rot, float(w0), float(h0))
                    if boxv:
                        items = (photo_crop.map_images if images else photo_crop.map_strokes)(items, boxv)
                    put(src, p0, items)
        st.set_photo_rotation(src, 0)
        st.set_photo_crop(src, None)

    def _photo_tune_refresh(self, path) -> None:
        """사진 파일이 같은 이름으로 바뀐 뒤 — 썸네일·본문을 다시(모양 펴기 대체 뒤와 같은 길, §4.43)."""
        strip = self._photo_strip_widget(create=False)
        if strip is not None:
            try:
                strip.refresh(str(path))
            except Exception:
                pass
        for mv in getattr(self, "_mv", None) or [self.main_view]:
            cur = mv.current_file() if mv is not None else None
            if cur and os.path.normcase(str(cur)) == os.path.normcase(str(path)):
                fit = mv._fit_mode
                if mv.load_document(str(path), 0):
                    mv._fit_mode = fit
                    if mv is self.main_view:
                        self._photo_after_open(Path(str(path)))
                        self._photo_words_changed()
                    mv._render_current()

    def _photo_convert_doc(self, files, fmt=None) -> bool:
        """사진 → Word·HWPX·텍스트(사진 보기 SOT §4.35). 글은 사진 한 장 OCR(§4.34)의 결과 — 읽지 않은 사진은 먼저 읽으라고 알린다.
        zip·휴대 장치 사진(캐시)은 결과가 캐시에 생기므로 PC 로 복사한 뒤에."""
        from viewer import convert
        from viewer.widgets.convert_dialog import ConvertDialog
        files = [f for f in files if self._is_photo_path(f) and Path(f).exists()]
        if not files:
            QMessageBox.information(self, tr("변환"), tr("변환할 사진을 먼저 여세요."))
            return False
        if self._photo_any_cached(files):
            QMessageBox.information(self, tr("변환"), tr("zip·휴대 장치 사진은 'PC 로 복사' 한 뒤 변환하세요."))
            return False
        unread = [f for f in files if not self._photo_ocr_words(f)]
        if unread:
            QMessageBox.information(self, tr("변환"), tr("사진의 글자를 먼저 읽으세요 — 텍스트 창 [OCR 로 읽기]: {name}").format(
                name=", ".join(Path(f).name for f in unread[:3])))
            return False
        dlg = ConvertDialog(self, files=files, page_count=1, preset=fmt if fmt in convert.PHOTO_KEYS else None,
                            keys=convert.PHOTO_KEYS)
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return False
        # 261211-68(K6): '문서' 는 체크박스 — 체크한 형식 모두(종전 format_key 는 첫째 하나만)
        return self._run_convert(files, dlg.format_keys(), None, rots={f: self._photo_rot_for(f) for f in files},
                                 crops={f: self._photo_crop_for(f) for f in files})     # 보기 크롭(사진 보기 SOT §4.40)

    def _run_convert(self, files, keys, pages, rots=None, crops=None, image=None, math: bool = False, translate=None,
                     table=None) -> bool:
        """`keys` — 형식 하나(글) 또는 여럿(261211-42 §2.1: 파일마다 고른 형식을 차례로, 한 진행 창·한 번의 취소)."""
        keys = [keys] if isinstance(keys, str) else [k for k in keys if k]
        from viewer import convert
        from viewer.text_word import snapshot_fixes
        from viewer.twoup import MergeCancelled
        from viewer.progress_text import file_head
        fixes = snapshot_fixes()
        forced_all = getattr(self, "_text_force_ocr", None) or set()
        results = []                                    # (원본, 결과|None, 알림|None)
        left = []                                       # 취소 뒤 지우지 못한 결과(261211-68 K5)

        jobs = [(src, key) for src in files for key in keys]     # 파일마다 고른 형식 차례로

        def _job(progress):
            for fi, src in enumerate(files):
                forced = {int(p) for (f, p) in forced_all if str(f) == str(src)}

                def prog(ki, done, total, label, _fi=fi, _src=src):
                    i = _fi * len(keys) + ki
                    name = Path(_src).name
                    if len(keys) > 1:                  # 형식이 여럿이면 1줄에 어느 형식인지(형식 변환 SOT §5)
                        name = "%s · %s" % (name, tr(convert.fmt(keys[ki]).label))
                    head = file_head(i, len(jobs), name)
                    # 여러 일감이면 일감 단위로 나눈 칸 안에서 나아간다 — 이 척도는 막대에만(형식 변환 SOT §5, 261026-2)
                    total = max(1, int(total))
                    return progress(i * 1000 + int(1000 * done / total), len(jobs) * 1000,
                                    f"{head}\n{label}" if label else head)
                try:                                    # 형식 여럿이면 문서를 한 번 열어 분석을 함께(형식 변환 SOT §1.10, 261211-43)
                    got = convert.run_many(src, keys, pages, fixes=fixes, forced_pages=forced, progress=prog,
                                           photo_rot=int((rots or {}).get(src, 0) or 0), photo_crop=(crops or {}).get(src),
                                           image=image, math_ocr=bool(math), translate=translate, table=table)
                except convert.Cancelled as e:
                    left.extend(e.left)
                    raise MergeCancelled()
                for _k, out, err in got:
                    if err is None:
                        results.append((src, out, None))
                    elif isinstance(err, convert.NothingToWrite):
                        results.append((src, None, tr("표가 없습니다")))
                    else:                              # 한 파일·형식 실패가 일괄을 멈추지 않게
                        results.append((src, None, str(err)))
        res = self._run_merge_job(_job, tr("변환"), counts=False, lower=True, reads=list(files))
        if res.get("cancelled"):
            self.status.showMessage(self._convert_cancel_text(left), 8000 if left else 5000)
            return False
        ok = [r for r in results if r[1] is not None]
        bad = [r for r in results if r[1] is None]
        if not results and res.get("err"):
            QMessageBox.warning(self, tr("변환"), res.get("err"))
            return False
        if ok:
            self.status.showMessage(tr('변환: {path}').format(path=ok[0][1]), 8000)
        if len(jobs) == 1 and bad:
            QMessageBox.information(self, tr("변환"), tr('{name}: {why}').format(name=Path(bad[0][0]).name, why=bad[0][2]))
            return False
        if len(jobs) == 1:
            msg = tr('변환했습니다: {name}').format(name=Path(ok[0][1]).name)
        elif len(files) == 1 and not bad:              # 261211-42: 한 파일을 여러 형식으로 — 만든 파일 이름을 모두
            msg = tr('변환했습니다: {name}').format(name=", ".join(Path(o).name for _s, o, _w in ok))
        else:
            msg = (tr('변환 {ok}개 · 실패 {bad}개').format(ok=len(ok), bad=len(bad))
                   + ("".join("\n· %s — %s" % (Path(s).name, w) for s, _o, w in bad[:10])))
        from viewer.convert import untranslated          # 형식 변환 SOT §2.6.1(261205-50): 미번역 단어 엑셀 한 줄
        msg = untranslated.with_note(msg, [o for _s, o, _w in ok])
        if ok and QMessageBox.question(self, tr("변환"), msg + "\n\n" + tr("폴더를 열까요?")) == QMessageBox.StandardButton.Yes:
            self._reveal_converted(ok[0][1])
        elif not ok:
            QMessageBox.information(self, tr("변환"), msg)
        return bool(ok)

    def action_pages_to_pdf(self, path, pages) -> str | None:
        """고른 쪽(썸네일)·지금 쪽(본문)으로 새 PDF — 보이는 그대로 구워서(형식 변환 SOT §2.4, 261107-7 사용자 결정 A).

        `pages` 는 0부터 원본 쪽 번호, 받은 차례대로. 만든 파일 경로(취소·실패면 None)."""
        import os as _os
        import fitz
        from PyQt6.QtWidgets import QFileDialog
        from viewer import page_crop as _pc, page_rotate as _pr, pdf_mirror as _pm
        title = tr("PDF 저장")                       # 261111-24 — 메뉴 이름과 같게
        path = str(path or "")
        if not path.lower().endswith(".pdf") or not Path(path).exists():
            return None
        if not pages or any(isinstance(p, bool) or not isinstance(p, int) for p in pages):
            self._need_save_first()                    # 붙여넣은 쪽(저장 전)은 파일의 쪽 번호가 없다
            return None
        pages = list(dict.fromkeys(int(p) for p in pages))
        try:
            with fitz.open(path) as d:
                locked = bool(d.needs_pass or d.is_encrypted)
                n = d.page_count
        except Exception as e:                             # noqa: BLE001
            QMessageBox.warning(self, title, str(e))
            return None
        if locked:
            QMessageBox.information(self, title, tr("암호 PDF 입니다 — 새 파일이 암호 없이 저장되므로 만들지 않습니다."))
            return None
        if any(p < 0 or p >= n for p in pages):
            return None
        src = Path(path)
        lo, hi = min(pages) + 1, max(pages) + 1
        name = (tr('{stem}_{n}쪽.pdf').format(stem=src.stem, n=lo) if lo == hi
                else tr('{stem}_{a}-{b}쪽.pdf').format(stem=src.stem, a=lo, b=hi))
        out, _ = QFileDialog.getSaveFileName(self, title, str(src.with_name(name)), "PDF (*.pdf)")
        if not out:
            return None
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        if _os.path.normcase(_os.path.abspath(out)) == _os.path.normcase(_os.path.abspath(path)):
            QMessageBox.information(self, title, tr("원본과 다른 이름으로 저장하세요 — 원본은 그대로 둡니다."))
            return None
        # 굽기(Qt 그림)는 메인 — 평탄화해서 내보내기와 같은 길(마스터 §4.7.16), 고른 쪽의 꾸밈만
        try:
            doc = fitz.open(path)
            _pr.apply_pending(doc, path)
            _pc.apply_pending(doc, path)
            _pm.keep_foreign(doc, path, bake=True)     # 261204-12: 옆 파일이 모르는 사본의 옛 꾸밈은 지우지 않고 굽는다
            _pm.remove_layer(doc)                      # '저장' 사본은 지운다 — 구운 것과 두 번 보이지 않게
            _pm.remove_links(doc)
            _pm.remove_highlights(doc)                 # 261204-6(§4.7.16 '하이라이트')
            keep = set(pages)
            norm = {p: v for p, v in (self._decorations_norm_for(path) or {}).items() if int(p) in keep}
            self._bake_decorations(doc, path, norm=norm, links=True)
        except Exception as e:                             # noqa: BLE001
            QMessageBox.warning(self, title, str(e))
            return None
        tmp = str(Path(out).with_name("~" + Path(out).stem + ".polypdf-tmp"))
        got = {}

        def _job(progress):
            from viewer.pdf_font import subset_fonts_safely
            from viewer.progress_text import step
            from viewer.twoup import MergeCancelled
            total = len(pages) + 1
            for k, p in enumerate(pages):
                if progress(k, total, step(tr("쪽 담기"), k + 1, len(pages), p + 1, n)) is False:
                    raise MergeCancelled()
                try:
                    _pc.cut_outside(doc[p])            # 크롭 바깥을 실제로 지운다(보이는 그대로)
                except Exception:
                    pass
            doc.select(pages)
            dropped = 0
            for page in doc:                           # 서명 값이 든 칸은 뺀다 — 고른 쪽만으로는 맞지 않는다
                for w in list(page.widgets(types=[fitz.PDF_WIDGET_TYPE_SIGNATURE]) or []):
                    if w.is_signed:
                        page.delete_widget(w)
                        dropped += 1
            got["dropped"] = dropped
            if progress(len(pages), total, tr("저장 중")) is False:
                raise MergeCancelled()
            subset_fonts_safely(doc)
            doc.save(tmp, garbage=4, deflate=True)
        res = self._run_merge_job(_job, title, counts=False, lower=True, reads=[path])
        doc.close()
        if not res.get("ok"):
            try:
                _os.remove(tmp)
            except OSError:
                pass
            if res.get("err"):
                QMessageBox.warning(self, title, res.get("err"))
            return None
        err = self._file_op_bg(lambda: _os.replace(tmp, out), tr("저장 중: {name}").format(name=Path(out).name))
        if err is not None:
            try:
                _os.remove(tmp)
            except OSError:
                pass
            QMessageBox.warning(self, title, str(err))
            return None
        try:
            self.bookmark_tree.add_or_refresh_file(str(out), after=path)
        except Exception:
            pass
        self.status.showMessage(tr('PDF 저장: {name} ({n}쪽)').format(name=Path(out).name, n=len(pages)), 6000)
        if got.get("dropped"):
            QMessageBox.information(self, title, tr("원본의 서명 {n}개는 고른 쪽만 담은 새 파일에서 맞지 않아 뺐습니다.").format(
                n=got["dropped"]))
        self._open_saved_file(str(out))                # 색인 먼저 걸고 연다(마스터 §4.7.10)
        return str(out)

    def _reveal_converted(self, path) -> None:
        """탐색기로 결과를 짚어 연다 — 책갈피창 '파일 탐색기 열기' 와 같은 함수."""
        try:
            self.bookmark_tree._reveal_in_explorer(str(path))
        except Exception:
            try:
                os.startfile(str(Path(path).parent))      # noqa: S606 — 사용자가 고른 결과 폴더
            except Exception:
                pass
