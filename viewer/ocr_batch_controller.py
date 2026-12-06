# -*- coding: utf-8 -*-
"""OCR 글자층 일괄 진입 (텍스트 창 SOT §5.5, 261014-16) — 책갈피창 우클릭 'OCR 글자층 넣기...' 가 `action_ocr_batch` 로.

- 읽기·쓰기: 배경 일감 하나(`_run_merge_job(counts=False)` — 진행·중지, 막대는 파일마다 1000 칸, 글은 `progress_text.step`). 파일 하나의 일은 `ocr_batch.run_file`.
- 원본 덮어쓰기: 끝난 뒤 **메인에서** 파일마다 `_finalize_save`(마스터 §4.7.5 — 저장의 단일 길). 백업은 `build_layer_pdf` 가 한 번.
- 폴더(§5.5.1, 261202-4): `folder_batch.run_queue` — 파일이 끝나는 **즉시** 메인에서 `_ocr_place_one`, 남은 목록·쉴 때 실행·절전 막기는 그 틀.
방식은 §11.11 표준: 본문 그대로 옮긴 믹스인(`class MainWindow(…, OcrBatchMixin, …)`).
"""
from __future__ import annotations

from pathlib import Path
from viewer.modal_util import run_modal

from PyQt6.QtWidgets import QMessageBox

from viewer.i18n import tr


FOLDER_STATE_KEY = "ocr_layer"          # 폴더 OCR 의 남은 목록(`folder_batch` 상태, 텍스트 창 SOT §5.5.1)


class OcrBatchMixin:
    def _ocr_batch_dialog(self, files=(), folder=None):
        """일괄·폴더 OCR 창 — 고른 값(dict) 또는 None(그만둠). 언어·워터마크·수식·폴더 모드 값을 기억한다."""
        from viewer.widgets.ocr_batch_dialog import OcrBatchDialog
        from viewer.widgets.ocr_math_check import PREF_KEY as _MK, pref_on as _math_on
        fprefs = self._prefs.setdefault("ocr_folder", {})
        dlg = OcrBatchDialog(self, files=files, folder=folder, folder_prefs=fprefs,
                             last=dict(getattr(self, "_ocr_opts", None) or {}, math=_math_on(self._prefs)))
        if run_modal(dlg) != dlg.DialogCode.Accepted:
            return None
        opts = dlg.values()
        self._ocr_opts = dict(getattr(self, "_ocr_opts", None) or {}, lang=opts["lang"], watermark=opts["watermark"])
        self._prefs[_MK] = bool(opts.get("math"))        # 261202-4(단어학습 SOT §14.26): 네 자리 한 값
        if opts.get("folder"):
            fprefs.update(sub=bool(opts.get("sub", True)), idle=bool(opts.get("idle")))
        if not self._ensure_ocr_langs(opts["lang"], True):
            return None
        return opts

    def action_ocr_folder(self, folder) -> bool:
        """폴더 OCR(텍스트 창 SOT §5.5.1, 261202-4) — 책갈피창 폴더 줄 'OCR 로 글자층 생성 (폴더)'."""
        import os
        folder = str(folder or "")
        if not folder or not os.path.isdir(folder):
            return False
        opts = self._ocr_batch_dialog(folder=folder)
        if opts is None:
            return False
        return self._run_ocr_folder(opts.get("folder") or folder, opts)

    def _run_ocr_folder(self, root, opts) -> bool:
        """폴더 안 PDF 를 `folder_batch.run_queue` 로 하나씩 — 파일이 끝나는 **즉시** 원본에 놓는다(§5.5.1)."""
        import os
        from viewer import folder_batch, ocr_batch
        from viewer.twoup import MergeCancelled
        root = str(root)
        files = None
        old = folder_batch.pending(self, FOLDER_STATE_KEY)
        if old and os.path.normcase(str(old.get("root") or "")) == os.path.normcase(root):
            left = list(old["files"])                     # 없어진 파일은 run_queue 가 배경에서 뺀다(응답성 SOT §4.10, 261204-2)
            if left and QMessageBox.question(
                    self, tr("OCR 글자층 넣기"),
                    tr("지난번에 멈춘 이 폴더 작업이 남아 있습니다 — 남은 {n}개부터 이어서 할까요?\n"
                       "'아니요' 면 폴더를 처음부터 다시 찾습니다(이미 읽은 쪽은 다시 읽지 않습니다).").format(n=len(left))
            ) == QMessageBox.StandardButton.Yes:
                files = left
        mv = self.main_view
        cur = mv.current_file() if mv is not None else None
        try:
            cur_page = int(mv.current_page()) if cur else 0
        except Exception:
            cur_page = 0
        tally = {"done": [], "same": [], "skipped": [], "failed": [], "pages": 0, "ocr": 0}

        def _do_one(src, progress, cancelled):
            def tick(done, total, label):
                if progress(done, total, label) is False:
                    raise MergeCancelled()
            try:
                r = ocr_batch.run_file(src, lang=opts["lang"], drop_watermark=opts["watermark"], tick=tick,
                                       cancelled=cancelled, math=bool(opts.get("math")))
            except ocr_batch.Stopped:
                raise MergeCancelled()
            if r.get("status") != "ok":
                tally["ocr"] += int(r.get("ocr") or 0)
                return folder_batch.SKIP, tr(r.get("why") or ""), None
            return folder_batch.OK, None, r

        def _on_file_done(src, status, why, r):          # 메인 — 끝난 파일을 곧바로 원본에(§5.5.1)
            if status == folder_batch.SKIP:
                tally["skipped"].append((src, why))
            elif status == folder_batch.FAIL:
                tally["failed"].append((src, why))
            elif r is not None:
                self._ocr_place_one(src, r, tally)

        res = folder_batch.run_queue(self, _do_one, title=tr("OCR 글자층 넣기"), files=files,
                                     root=root if files is None else root, subfolders=bool(opts.get("sub", True)),
                                     on_file_done=_on_file_done, state_key=FOLDER_STATE_KEY,
                                     idle_only=bool(opts.get("idle")))
        if res.get("busy"):
            return False
        return self._ocr_batch_report(tally, res.get("cancelled"), len(res.get("remaining") or []), cur, cur_page,
                                      err=None if res.get("done") else res.get("err"))

    def action_ocr_batch(self, files) -> bool:
        """창을 띄우고 고른 파일들에 OCR 글자층을 넣는다. 한 파일이라도 넣었으면 True."""
        from viewer import ocr_batch
        from viewer.twoup import MergeCancelled
        files = [str(f) for f in (files or []) if f and str(f).lower().endswith(".pdf") and Path(f).exists()]
        if not files:
            QMessageBox.information(self, tr("OCR 글자층 넣기"), tr("넣을 PDF 가 없습니다."))
            return False
        opts = self._ocr_batch_dialog(files=files)
        if opts is None:
            return False
        if opts.get("folder"):                           # [폴더 고르기] 로 폴더를 골랐다(§5.5.1)
            return self._run_ocr_folder(opts["folder"], opts)
        results = []                                     # (원본, run_file 결과 | 예외 문자열)

        from viewer.progress_text import file_head

        def _job(progress):
            from PyQt6.QtCore import QThread
            stop = {"v": False}
            _me = QThread.currentThread()               # 작업 스레드(_MergeThread) — [중단] 을 신호 없이 묻는다(수식 자식 기다림 중 0.5초마다)

            def _asked_stop():
                return bool(getattr(_me, "_cancel", False))
            for i, src in enumerate(files):
                head = file_head(i, len(files), Path(src).name)   # 261026-2(디자인 SOT §2.7): 1000칸 척도는 막대에만

                def tick(done, total, label, _i=i, _head=head):
                    total = max(1, int(total))
                    # 261204-3(텍스트 창 SOT §5.5 '중단'): [중단] 이면 progress 가 False 를 돌려준다 — 종전에는 버려 끝까지 돌았다
                    if progress(_i * 1000 + int(1000 * done / total), len(files) * 1000,
                                f"{_head}\n{label}" if label else _head) is False:
                        stop["v"] = True
                        raise MergeCancelled()
                try:
                    results.append((src, ocr_batch.run_file(src, lang=opts["lang"], drop_watermark=opts["watermark"],
                                                            tick=tick, cancelled=lambda: stop["v"] or _asked_stop(),
                                                            math=bool(opts.get("math")))))
                except (MergeCancelled, ocr_batch.Stopped):
                    raise MergeCancelled()
                except Exception as e:                   # noqa: BLE001 — 한 파일 실패가 일괄을 멈추지 않게
                    results.append((src, str(e)))
            progress(len(files) * 1000, len(files) * 1000, tr("원본에 넣는 중…"))
        res = self._run_merge_job(_job, tr("OCR 글자층 넣기"), counts=False)
        cancelled = bool(res.get("cancelled"))
        if not results and res.get("err") and not cancelled:
            QMessageBox.warning(self, tr("OCR 글자층 넣기"), res.get("err"))
            return False
        return self._ocr_batch_place(results, cancelled, len(files))

    def _ocr_batch_place(self, results, cancelled: bool, n_files: int) -> bool:
        """끝난 파일들을 원본에 놓고(메인, 파일마다 `_finalize_save`) 결과를 알린다."""
        mv = self.main_view
        cur = mv.current_file() if mv is not None else None
        try:
            cur_page = int(mv.current_page()) if cur else 0
        except Exception:
            cur_page = 0
        tally = {"done": [], "same": [], "skipped": [], "failed": [], "pages": 0, "ocr": 0}
        for src, r in results:
            if isinstance(r, str):
                tally["failed"].append((src, r))
                continue
            if r.get("status") != "ok":
                tally["ocr"] += int(r.get("ocr") or 0)
                tally["skipped"].append((src, tr(r.get("why") or "")))
                continue
            self._ocr_place_one(src, r, tally)
        return self._ocr_batch_report(tally, cancelled, max(0, n_files - len(results)), cur, cur_page)

    def _ocr_place_one(self, src, r, tally) -> None:
        """끝난 파일 하나를 원본에 놓는다(메인, `_finalize_save` — 마스터 §4.7.5). 결과는 `tally` 에."""
        from viewer import ocr_batch
        from viewer.file_overwrite import SaveCancelled
        tally["ocr"] += int(r.get("ocr") or 0)
        try:
            out = str(self._finalize_save(src, r["tmp"]))
            if r.get("kind") == "same":
                tally["same"].append((src, int(r.get("same") or 0), out))
                self.study_commit_for(src)
                return
            rewritten, fallback = self._mark_layer_written(src, r.get("stats") or {})
            try:                                     # §5.4.1 과 같게 — 쓴 쪽의 OCR 서명(다음 [저장] 이 같은 층으로 본다)
                sigs = r.get("sigs") or {}
                self._text_store().set_layer_sigs(out, {p: sigs.get(p, "") for p in rewritten if p in sigs})
            except Exception:
                pass
            tally["pages"] += len(rewritten) + len(fallback)
            tally["done"].append((src, out))
            self.study_commit_for(src)            # 261019-1: 원본에 넣었으면(=저장) 읽은 OCR 도 확정
        except SaveCancelled as e:
            tally["skipped"].append((src, str(e)))
        except Exception as e:                       # noqa: BLE001
            tally["failed"].append((src, str(e)))
        finally:
            ocr_batch.cleanup(r.get("tmp"))

    def _ocr_batch_report(self, tally, cancelled, untouched: int, cur, cur_page, err=None) -> bool:
        """일괄·폴더 OCR 의 끝 — 보던 파일을 다시 열고 결과를 알린다."""
        done, same_files, skipped, failed = tally["done"], tally["same"], tally["skipped"], tally["failed"]
        pages, ocred = tally["pages"], tally["ocr"]
        if err and not (done or same_files or skipped or failed) and not cancelled:
            QMessageBox.warning(self, tr("OCR 글자층 넣기"), err)
            return False
        if (done or same_files) and cur:
            # 덮어쓰기가 본문을 닫는다(§4.7.5) — 보던 파일·쪽으로 다시 연다
            back = next((o for s, o in done + [(s, o) for s, _k, o in same_files] if s == cur), cur)
            try:
                self._reload_after_text_apply(back, cur_page, src=cur)
            except Exception:
                pass
        lines = [tr('글자층을 넣은 파일: {n}개 · {p}쪽 (새로 읽은 쪽 {o}쪽)').format(n=len(done), p=pages, o=ocred)]
        if same_files:
            lines.append(tr("앱 OCR 과 같은 글자층 — 확인 일시를 PDF 정보에 적었습니다:")
                         + "".join("\n· %s — %s" % (Path(s).name, tr("{n}쪽").format(n=k)) for s, k, _o in same_files[:10]))
        if cancelled:
            lines.append(tr('중단했습니다 — {k}개 파일은 손대지 않았습니다(읽은 쪽은 이 실행 동안 남아 다시 읽지 않습니다 — 남기려면 상태 표시줄 \'저장 안 한 OCR\' 에서 저장).').format(
                k=untouched))
        if skipped:
            lines.append(tr("건너뛴 파일:") + "".join("\n· %s — %s" % (Path(s).name, w) for s, w in skipped[:10]))
        if failed:
            lines.append(tr("실패:") + "".join("\n· %s — %s" % (Path(s).name, w) for s, w in failed[:10]))
        renamed = [(s, o) for s, o in done + [(s, o) for s, _k, o in same_files] if Path(o).name != Path(s).name]
        if renamed:
            lines.append(tr("다른 이름으로 저장된 파일:") + "".join("\n· %s" % Path(o).name for _s, o in renamed[:10]))
        QMessageBox.information(self, tr("OCR 글자층 넣기"), "\n\n".join(lines))
        if same_files and not done:
            from viewer.ocr_layer_save import same_notice
            self.status.showMessage(same_notice(sum(k for _s, k, _o in same_files)), 10000)
        else:
            self.status.showMessage(tr('OCR 글자층: {n}개 파일 · {p}쪽').format(n=len(done), p=pages), 8000)
        self._pending_refresh()
        return bool(done or same_files)
