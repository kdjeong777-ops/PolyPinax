# -*- coding: utf-8 -*-
"""261202-4: 폴더 일괄 OCR · 쉴 때 처리 (텍스트 창 SOT §5.5.1, 응답성 SOT §4.10 `idle_only`).

사용자 지시: "OCR이나 일괄 OCR 등에서 폴더의 파일을 모두 일괄하여 처리 할 수 있도록 함 (OCR이 오래 걸려도 사용자가 쉴 때 모두 처리할 수 있도록)"
결정: 시작 방식 '지금/자리 비우면 둘 다'.
  A  `folder_batch.run_queue(idle_only=True)` — 입력이 있는 동안은 파일을 시작하지 않고 '자리를 비우면 시작합니다' 를 보이며, 비우면 시작한다. 기다리는 중 [취소] 를 받는다
  B  `OcrBatchMixin._run_ocr_folder` — 파일이 끝나는 **즉시** 원본에 놓는다(다음 파일 읽기 전에 `_finalize_save`), 수식 값이 `run_file` 까지 간다, 끝나면 남은 목록을 지운다
  C  중단하면 남은 목록이 남고, 같은 폴더를 다시 하면 '남은 N개부터' 를 묻고 그 파일만 한다
  D  창 — [폴더 고르기] 모드 값(하위 폴더·자리를 비우면), 책갈피창 폴더 줄 메뉴에 'OCR 로 글자층 생성 (폴더)'
`_run_merge_job` 은 같은 스레드에서 바로 도는 가짜, `ocr_batch.run_file`·저장은 기록만 하는 가짜 — 업무 파일을 쓰지 않는다.
**수정 전 코드로 A~D 실패.**
"""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QApplication, QMessageBox
QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


from viewer import folder_batch, ocr_batch
from viewer.twoup import MergeCancelled
from test_fixtures import merge_job_args

ROOT = Path(tempfile.mkdtemp(prefix="t_ocrf_"))
for n in ("a.pdf", "b.pdf", "sub/c.pdf"):
    (ROOT / n).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / n).write_bytes(b"%PDF-1.4\n%%EOF\n")


class FakeMW:
    def __init__(self, cancel_after=None):
        self._prefs = {}
        self.log = []
        self.labels = []
        self.cancel_after = cancel_after
        self.main_view = None

        class _S:
            def showMessage(self, *a):
                pass
        self.status = _S()

    def _run_merge_job(self, job, title, *a, **kw):
        merge_job_args(job, title, *a, **kw)       # 261207-41: 실제 서명과 어긋나면 여기서 TypeError
        calls = {"n": 0}

        def progress(d, t, lbl=""):
            self.labels.append(lbl)
            calls["n"] += 1
            if self.cancel_after is not None and len([x for x in self.log if x[0] == "save"]) >= self.cancel_after:
                return False
            return True
        try:
            job(progress)
            return {"ok": True, "err": None, "cancelled": False}
        except MergeCancelled:
            return {"ok": False, "err": None, "cancelled": True}

    # 저장 길 가짜
    def _finalize_save(self, src, tmp):
        self.log.append(("save", Path(src).name))
        return src

    def _mark_layer_written(self, src, stats):
        return [0], []

    def _text_store(self):
        class _T:
            def set_layer_sigs(self, *a):
                pass
        return _T()

    def study_commit_for(self, src):
        pass

    def _reload_after_text_apply(self, *a, **k):
        pass

    def _pending_refresh(self):
        pass

    def _save_settings_now(self):
        pass


real_run_file = ocr_batch.run_file
real_idle = folder_batch.idle_seconds
real_poll = folder_batch.IDLE_POLL_S
real_info = QMessageBox.information
real_q = QMessageBox.question
QMessageBox.information = staticmethod(lambda *a, **k: None)
try:
    # A. 쉴 때 실행
    seq = {"n": 0}

    def fake_idle():
        seq["n"] += 1
        return 0.0 if seq["n"] <= 2 else 10_000.0     # 두 번은 사용 중, 그 뒤 자리를 비움
    folder_batch.idle_seconds = fake_idle
    folder_batch.IDLE_POLL_S = 0.01
    mw = FakeMW()
    started = []

    def do_one(path, progress, cancelled):
        started.append((Path(path).name, seq["n"]))
        return folder_batch.OK, None, None
    res = folder_batch.run_queue(mw, do_one, title="t", root=str(ROOT), idle_only=True)
    chk(len(started) == 3 and started[0][1] >= 3, "A 입력이 있는 동안은 시작하지 않고, 비우면 시작한다", str(started))
    chk(any("자리를 비우면" in (l or "") for l in mw.labels), "A 기다리는 동안 '자리를 비우면 시작합니다' 를 보인다")
    folder_batch.idle_seconds = lambda: 0.0
    mw = FakeMW()
    mw._run_merge_job_orig = mw._run_merge_job
    cnt = {"n": 0}

    def cancel_soon(job, title, *a, **kw):
        merge_job_args(job, title, *a, **kw)
        def progress(d, t, lbl=""):
            cnt["n"] += 1
            return cnt["n"] < 5
        try:
            job(progress)
            return {"ok": True}
        except MergeCancelled:
            return {"ok": False, "cancelled": True}
    mw._run_merge_job = cancel_soon
    started.clear()
    res = folder_batch.run_queue(mw, do_one, title="t", root=str(ROOT), idle_only=True)
    chk(res.get("cancelled") and not started, "A 기다리는 중 [취소] 를 받는다", str(res))
    folder_batch.idle_seconds = lambda: 10_000.0

    # B. 폴더 OCR — 파일마다 바로 저장
    from viewer.ocr_batch_controller import OcrBatchMixin, FOLDER_STATE_KEY

    class MW(FakeMW, OcrBatchMixin):
        pass
    mw = MW()
    calls = []

    def fake_run_file(path, *, lang, drop_watermark, tick, cancelled, db_path=None, math=False):
        mw.log.append(("read", Path(path).name))
        calls.append(math)
        tick(1, 1, "x")
        return {"status": "ok", "tmp": str(path), "ocr": 1, "stats": {}, "sigs": {}}
    ocr_batch.run_file = fake_run_file
    ocr_batch.cleanup = lambda tmp: None
    ok_api = hasattr(OcrBatchMixin, "_run_ocr_folder")
    chk(ok_api, "B 폴더 OCR 길이 있다")
    if ok_api:
        r = mw._run_ocr_folder(str(ROOT), {"lang": "kor+eng", "watermark": True, "math": True, "sub": True, "idle": False})
        order = [x for x in mw.log]
        chk(order == [("read", "a.pdf"), ("save", "a.pdf"), ("read", "b.pdf"), ("save", "b.pdf"),
                      ("read", "c.pdf"), ("save", "c.pdf")], "B 파일이 끝나는 즉시 저장(다음 파일 읽기 전에)", str(order))
        chk(calls and all(calls), "B 수식 값이 run_file 까지 간다", str(calls))
        chk(folder_batch.pending(mw, FOLDER_STATE_KEY) is None and r, "B 다 끝나면 남은 목록을 지운다")

        # C. 중단 → 이어 하기
        mw2 = MW(cancel_after=1)
        mw = mw2
        r = mw2._run_ocr_folder(str(ROOT), {"lang": "kor+eng", "watermark": True, "math": False, "sub": True, "idle": False})
        left = (folder_batch.pending(mw2, FOLDER_STATE_KEY) or {}).get("files") or []
        chk([Path(f).name for f in left] == ["b.pdf", "c.pdf"], "C 중단하면 남은 목록(b, c)이 남는다", str(left))
        asked = {"n": 0}

        def yes(*a, **k):
            asked["n"] += 1
            return QMessageBox.StandardButton.Yes
        QMessageBox.question = staticmethod(yes)
        mw2.cancel_after = None
        mw2.log.clear()
        mw2._run_ocr_folder(str(ROOT), {"lang": "kor+eng", "watermark": True, "math": False, "sub": True, "idle": False})
        chk(asked["n"] == 1 and [x[1] for x in mw2.log if x[0] == "read"] == ["b.pdf", "c.pdf"],
            "C 같은 폴더를 다시 하면 묻고 남은 것만 한다", f"asked {asked['n']} {mw2.log}")

    # D. 창·메뉴
    from viewer.widgets.ocr_batch_dialog import OcrBatchDialog
    d = OcrBatchDialog(None, folder=str(ROOT), folder_prefs={"sub": False, "idle": True})
    v = d.values()
    chk(v.get("folder") == str(ROOT) and v.get("sub") is False and v.get("idle") is True, "D 창 — 폴더 모드 값", str(v))
    src = Path(HERE, "viewer", "widgets", "bookmark_tree.py").read_text(encoding="utf-8")
    chk("ocrFolderRequested" in src and 'tr("OCR 로 글자층 생성 (폴더)")' in src, "D 책갈피창 폴더 줄 메뉴")
finally:
    ocr_batch.run_file = real_run_file
    folder_batch.idle_seconds = real_idle
    folder_batch.IDLE_POLL_S = real_poll
    QMessageBox.information = real_info
    QMessageBox.question = real_q

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
