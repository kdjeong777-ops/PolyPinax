# -*- coding: utf-8 -*-
"""일괄 OCR 의 폴더 — 파일마다 OCR·단어장·책갈피를 만들어 저장 (책갈피창·저장 SOT §4.4.2 B3, 261205-1).

- 세기(배경, `_run_merge_job` — 취소 가능): PDF 수·총 쪽 수·글자층 없는 쪽(파일마다 `EST_SAMPLE` 쪽 표본) → 대략 시간 → '정말 진행할까요?'.
- 실행: 공용 틀 `folder_batch.run_queue`(응답성 SOT §4.10 — 남은 목록 `batch_ocr`·이어 하기·절전 막기).
  파일마다 배경에서 `StudyBuildWorker`(OCR·단어장, 보류 저장소) → 책갈피가 없거나 '모두 새로' 면 `BookmarkerWorker`
  → 책갈피를 넣은 임시 PDF. **메인에서** `_finalize_save`(저장의 한 길) 뒤 `study_commit_for`(보류 OCR·단어장 확정).
방식은 §11.11 표준: 믹스인(`class MainWindow(…, StudyFolderMixin, …)`).
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

from viewer.i18n import tr

STATE_KEY = "batch_ocr"      # `folder_batch.json` 의 남은 목록 키(응답성 SOT §4.10)
EST_SAMPLE = 6               # 파일마다 글자층 여부를 보는 표본 쪽 수(고르게)
RATE_OCR_S = 2.5             # 글자층 없는 쪽 하나(OCR·단어장) — 처음 값(실측 영문 스캔 1.8~2.1초/쪽, 한글은 더 걸린다)
RATE_TEXT_S = 0.4            # 글자층 있는 쪽 하나(단어장 포함 실측 0.37초/쪽)
EST_FILE_S = 5.0             # 파일마다 책갈피 만들기·저장


def count_folder(files, progress=None, cancelled=None) -> dict:
    """PDF 목록 → {"files": [...], "pages", "scan"(글자층 없는 쪽 짐작)}. 배경 스레드에서 부른다."""
    import fitz
    try:
        from viewer.study.ocr import decide_source
    except Exception:                                   # noqa: BLE001
        decide_source = None
    out = {"files": [], "pages": 0, "scan": 0.0}
    n = len(files)
    for i, f in enumerate(files):
        if cancelled is not None and cancelled():
            break
        if progress is not None and progress(i, n, Path(f).name) is False:
            break
        try:
            doc = fitz.open(f)
        except Exception:                               # noqa: BLE001
            continue
        try:
            if doc.needs_pass:
                continue
            pc = doc.page_count
            out["files"].append(str(f))
            out["pages"] += pc
            if pc and decide_source is not None:
                k = min(EST_SAMPLE, pc)
                idx = sorted({int(j * pc / k) for j in range(k)})
                scan = 0
                for j in idx:
                    try:
                        if decide_source(doc[j])[0] != "layer":
                            scan += 1
                    except Exception:                   # noqa: BLE001
                        scan += 1
                out["scan"] += pc * scan / len(idx)
        finally:
            doc.close()
    return out


def estimate_s(stats: dict, rates: dict) -> float:
    scan = float(stats.get("scan") or 0)
    text = max(0.0, float(stats.get("pages") or 0) - scan)
    return (scan * float(rates.get("rate_ocr") or RATE_OCR_S) + text * float(rates.get("rate_text") or RATE_TEXT_S)
            + len(stats.get("files") or []) * EST_FILE_S)


def fmt_duration(s: float) -> str:
    m = max(1, int(round(s / 60.0)))
    if m < 60:
        return tr("약 {m}분").format(m=m)
    return tr("약 {h}시간 {m}분").format(h=m // 60, m=m % 60)


class StudyFolderMixin:
    def _batch_ocr_busy(self, what: str, path=None) -> bool:
        """261210-3(응답성 SOT §4.3 ⓑ): 폴더 일괄 OCR 이 (내려 둔 채) 도는 동안 OCR·단어장 만들기를 새로 시작하지 않는다.
        거절했으면 True — 같은 파일의 보류 OCR 을 두 일꾼이 함께 쓰지 않게.
        261211-9(K3): `path` 를 주면(텍스트 창 OCR) 그 파일을 일괄이 **아직 읽을 때만** 거절 — 무관한 파일·끝난 파일은 그대로.
        일괄이 도는 동안 다른 취소 가능한 일은 겹쳐 돌지 못하므로(§4.3 ②) 내린 일의 읽는 파일은 곧 일괄의 것이다."""
        if not getattr(self, "_batch_ocr_running", False):
            return False
        if path is not None:
            if not self._lowered_reader(str(path)):
                return False
            QMessageBox.information(self, what, tr("일괄 OCR 이 이 파일을 아직 읽는 중입니다 — 끝난 뒤에 다시 하세요."))
            return True
        QMessageBox.information(self, what, tr("일괄 OCR 이 도는 중입니다 — 끝난 뒤에 다시 하세요."))
        return True

    def _batch_ocr_folder(self, root, *, sub: bool = True, renew: bool = False) -> bool:
        """폴더 일괄 OCR(§4.4.2 B3). 시작했으면 True."""
        from viewer import folder_batch
        from viewer.twoup import MergeCancelled
        root = str(root or "")
        if self._batch_ocr_busy(tr("일괄 OCR")):
            return False
        # 앞 일괄 작업이 도는 중이면 세기 전에 거절(`_run_merge_job` 도 막지만 이어 하기 질문이 먼저 뜨지 않게)
        if getattr(self, "_merge_busy", 0):
            self.status.showMessage(tr("앞 작업이 끝난 뒤에 다시 하세요."), 6000)
            return False
        if not root or not os.path.isdir(root):
            return False
        fprefs = self._prefs.setdefault("ocr_folder", {})
        files = None
        old = folder_batch.pending(self, STATE_KEY)
        if old and os.path.normcase(str(old.get("root") or "")) == os.path.normcase(root):
            left = list(old.get("files") or [])
            if left and QMessageBox.question(
                    self, tr("일괄 OCR"),
                    tr("지난번에 멈춘 이 폴더 작업이 남아 있습니다 — 남은 {n}개부터 이어서 할까요?\n"
                       "'아니요' 면 폴더를 처음부터 다시 찾습니다(이미 읽은 쪽은 다시 읽지 않습니다).").format(n=len(left))
            ) == QMessageBox.StandardButton.Yes:
                files = left

        # ① 세기 — 배경(찾기도 배경, 응답성 SOT §4.10)
        got = {}

        def _count(progress):
            fl = files
            if fl is None:
                fl = folder_batch.find_files(root, subfolders=sub,
                                             cancelled=lambda: progress(0, 1, tr("PDF 찾는 중")) is False)
            st = count_folder(fl, progress=lambda i, n, name: progress(i, max(1, n), tr("세는 중 — {name}").format(name=name)))
            if progress(1, 1, tr("세는 중")) is False:  # [취소] — 덜 센 값으로 묻지 않는다
                raise MergeCancelled()
            got.update(st)
        res = self._run_merge_job(_count, tr("일괄 OCR — 파일 세기"))
        if res.get("busy") or res.get("cancelled") or not got:
            return False
        if res.get("err"):
            QMessageBox.warning(self, tr("일괄 OCR"), str(res["err"]))
            return False
        flist = got.get("files") or []
        if not flist:
            QMessageBox.information(self, tr("일괄 OCR"), tr("이 폴더에 OCR 할 PDF 가 없습니다."))
            return False
        est = estimate_s(got, fprefs)
        # ② 확인 — 정말 진행할지(기본 아니요)
        msg = tr("폴더 '{folder}' 의 PDF {n}개(모두 {p}쪽, 그중 OCR 할 쪽 약 {k}쪽)를 일괄 OCR 합니다.\n"
                 "대략 걸릴 시간: {t}\n\n"
                 "파일마다 OCR·단어장을 저장하고, 책갈피는 {bm} 원본 PDF 에 써서 저장합니다.\n"
                 "정말 진행할까요?").format(
            folder=Path(root).name or root, n=len(flist), p=got.get("pages", 0), k=int(round(got.get("scan", 0))),
            t=fmt_duration(est),
            bm=tr("모든 PDF 에 새로 만들어") if renew else tr("책갈피가 없는 PDF 에만 만들어"))
        if QMessageBox.question(self, tr("일괄 OCR — 폴더"), msg,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        fprefs["sub"] = bool(sub)

        # ③ 실행 — 공용 틀
        from viewer.i18n import korea_only_visible
        with_vocab = korea_only_visible()
        online_prefs = {k: self._prefs.get(k) for k in ("online_dict_enabled", "stdict_key", "onterm_key")}
        mv = self.main_view
        cur = mv.current_file() if mv is not None else None
        try:
            cur_page = int(mv.current_page()) if cur else 0
        except Exception:                               # noqa: BLE001
            cur_page = 0
        tally = {"bm": [], "kept": [], "none": [], "skipped": [], "failed": [], "out": {}}
        t0 = time.monotonic()

        def _do_one(src, progress, cancelled):
            return _one_file(src, progress, cancelled, with_vocab=with_vocab, online_prefs=online_prefs, renew=renew)

        def _on_file_done(src, status, why, r):          # 메인 — 끝난 파일을 곧바로 저장(§4.4.2 B3)
            if status == folder_batch.SKIP:
                tally["skipped"].append((src, why))
            elif status == folder_batch.FAIL:
                tally["failed"].append((src, why))
            elif r is not None:
                self._batch_ocr_place(src, r, tally)

        # 261210-3(응답성 SOT §4.3 '원본을 고치지만 내리는 일', 사용자 지시 '아래로 숨겨지게'): [아래로] — 내려 둔 동안
        #   아직 끝나지 않은 파일의 저장은 '읽는 파일' 길이, 새 OCR·단어장 만들기는 `_batch_ocr_running` 이 거절한다
        self._batch_ocr_running = True
        try:
            run = folder_batch.run_queue(self, _do_one, title=tr("일괄 OCR"), files=flist, root=root,
                                         subfolders=sub, on_file_done=_on_file_done, state_key=STATE_KEY, lower=True)
        finally:
            self._batch_ocr_running = False
        if run.get("busy"):
            return False
        done_n = len(tally["bm"]) + len(tally["kept"]) + len(tally["none"])
        if done_n and not run.get("cancelled") and len(flist) == done_n + len(tally["skipped"]) + len(tally["failed"]):
            # 잰 시간으로 쪽당 값을 고친다(지난 값과 반씩) — 다음 짐작이 이 PC·이 문서들에 맞게
            k = max(0.25, min(4.0, (time.monotonic() - t0) / max(1.0, est)))
            for key, base in (("rate_ocr", RATE_OCR_S), ("rate_text", RATE_TEXT_S)):
                old_v = float(fprefs.get(key) or base)
                fprefs[key] = round(old_v * (0.5 + 0.5 * k), 3)
        self._batch_ocr_folder_report(tally, run, cur, cur_page)
        return True

    def _batch_ocr_place(self, src, r, tally) -> None:
        """끝난 파일 하나 — 책갈피 임시 PDF 가 있으면 표준 저장(`_finalize_save`) 뒤 보류 OCR·단어장 확정."""
        tmp = r.get("tmp")
        try:
            if tmp:
                try:
                    out = str(self._finalize_save(src, tmp))
                except Exception:
                    self.study_commit_for(src)           # PDF 쓰기가 실패해도 OCR·단어장은 확정(단어학습 SOT §14.21)
                    raise
                tally["out"][src] = out
                tally["bm"].append((src, int(r.get("bm") or 0)))
            elif r.get("kept"):
                tally["kept"].append(src)
            else:
                tally["none"].append(src)
            self.study_commit_for(src)
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def _batch_ocr_folder_report(self, tally, run, cur, cur_page) -> None:
        if tally["out"] and cur:
            back = tally["out"].get(cur)
            if back:
                try:
                    self._reload_after_text_apply(back, cur_page, src=cur)
                except Exception:                       # noqa: BLE001
                    pass
            else:
                self._reopen_closed_panes()             # 261211-246: 본문 파일은 저장 대상이 아니었다 — 저장이 닫은 본문을 다시
        lines = [tr("책갈피를 넣어 저장한 파일: {n}개").format(n=len(tally["bm"])),
                 tr("책갈피가 있어 그대로 둔 파일: {n}개").format(n=len(tally["kept"])),
                 tr("책갈피를 찾지 못한 파일: {n}개").format(n=len(tally["none"])),
                 tr("모든 파일의 OCR·단어장은 저장했습니다.")]
        if run.get("cancelled"):
            lines.append(tr("중단했습니다 — 남은 {k}개는 다음에 같은 폴더를 고르면 이어서 합니다.").format(
                k=len(run.get("remaining") or [])))
        if tally["skipped"]:
            lines.append(tr("건너뛴 파일:") + "".join("\n· %s — %s" % (Path(s).name, w) for s, w in tally["skipped"][:10]))
        if tally["failed"]:
            lines.append(tr("실패:") + "".join("\n· %s — %s" % (Path(s).name, w) for s, w in tally["failed"][:10]))
        QMessageBox.information(self, tr("일괄 OCR — 폴더"), "\n\n".join(lines))
        try:
            self._pending_refresh()
        except Exception:                               # noqa: BLE001
            pass


def _one_file(src, progress, cancelled, *, with_vocab: bool, online_prefs: dict, renew: bool):
    """배경 스레드 — 파일 하나의 OCR·단어장(보류 저장소)과 책갈피 임시 PDF. (상태, 까닭, 결과) 를 돌려준다."""
    import fitz
    from PyQt6.QtCore import Qt
    from viewer import folder_batch
    from viewer.twoup import MergeCancelled
    from viewer.workers import BookmarkerWorker, StudyBuildWorker
    direct = Qt.ConnectionType.DirectConnection
    p = Path(src)
    w = StudyBuildWorker(p, lang=None, with_vocab=with_vocab, online_prefs=online_prefs)
    out = {}

    def _prog(d, t, m):
        if progress(int(d), max(1, int(t)) * 2, m) is False or cancelled():
            w.request_cancel()
    w.progress.connect(_prog, direct)
    w.finished.connect(lambda s: out.update(s), direct)
    w.run()
    if out.get("error"):
        raise RuntimeError(str(out["error"]))
    if out.get("cancelled") or cancelled():
        raise MergeCancelled()
    doc = fitz.open(str(p))
    try:
        has_toc, n_pages = bool(doc.get_toc()), doc.page_count
    finally:
        doc.close()
    if has_toc and not renew:
        return folder_batch.OK, None, {"kept": True}
    bw = BookmarkerWorker(p, {"mode": "auto", "review": False})
    bres = {}

    def _bprog(m):
        if progress(1, 2, str(m)) is False or cancelled():
            bw.request_cancel()
    bw.progress.connect(_bprog, direct)
    bw.finished.connect(lambda r: bres.update(r), direct)
    bw.error.connect(lambda e: bres.update(err=str(e)), direct)
    bw.run()
    if cancelled() or bres.get("phase") == "cancelled":
        raise MergeCancelled()
    bms = [(str(t), int(pg), int(lv)) for t, pg, lv in (bres.get("bookmarks") or []) if 1 <= int(pg) <= n_pages] \
        if bres.get("phase") == "done" else []
    if not bms:
        return folder_batch.OK, None, {}
    from types import SimpleNamespace
    from viewer import bookmarker_bridge as bridge
    tmp = p.with_name("~" + p.stem + "_batchocr.pdf")
    bridge.apply_to_pdf(p, tmp, [SimpleNamespace(title=t, page=pg, level=lv) for t, pg, lv in bms])
    return folder_batch.OK, None, {"tmp": str(tmp), "bm": len(bms)}
