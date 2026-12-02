# -*- coding: utf-8 -*-
"""261202-6: 폴더 일괄 작업의 공용 틀 `viewer/folder_batch.py` (응답성 SOT §4.10).

사용자 결정 '공용 틀 하나·분담' — 폴더 변환(형식 변환 SOT §2.5)과 폴더 OCR 이 같은 틀을 쓴다.
`test_fixtures.pdf_tree()` 로 만든 폴더, 실행은 실제 `MainWindow._run_merge_job`(진행 창·배경 스레드)을 가벼운 창에 붙여서:
  A  찾기 — 하위 폴더 포함/뺌, 대문자 확장자, `~` 파일·PDF 아닌 파일·원본 백업 폴더 뺌, 경로 차례, 배경 스레드에서
  B  실행 — 파일마다 do_one, 한 파일 예외는 그 파일만 fail·계속, do_one 은 배경·on_file_done 은 메인에서 파일마다(끝까지 모으지 않음),
     on_file_done 예외는 그 파일만 skip
  C  중단 — [취소] 면 멈추고, '하던 파일' 이 남은 목록 맨 앞, 설정(`folder_batch[key]`)에 남기고 저장, 끝까지 하면 지움
  D  keep_awake — 들어가면 절전 막기·나가면(예외에도) 풀기, run_queue 는 중단에도 풀기
  E  summary 글 — 성공·건너뜀·실패 수·실패 목록
**수정 전 코드로 실패**(모듈이 없다).
"""
import os, shutil, sys, tempfile, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QThread
QStandardPaths.setTestModeEnabled(True)
import test_fixtures
test_fixtures.app_name("folder_batch_261202")
from PyQt6.QtWidgets import QApplication, QMainWindow, QStatusBar

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


ROOT = Path(tempfile.mkdtemp(prefix="folder_batch_test_"))
try:
    try:
        from viewer import folder_batch as fb
    except ImportError as e:
        chk(False, "viewer.folder_batch 가 있다", repr(e))
        raise SystemExit(1)
    from viewer.app import MainWindow

    tree = test_fixtures.pdf_tree(ROOT)
    norm = lambda ps: [os.path.normcase(os.path.normpath(p)) for p in ps]   # noqa: E731

    # ── A. 찾기 ──
    got = fb.find_files(ROOT)
    want = [tree[k] for k in ("a", "B", "c", "d")]
    chk(norm(got) == sorted(norm(want)), "A 하위 폴더 포함 — PDF 넷(대문자 확장자 포함), ~ 파일·txt·_원본 뺌, 경로 차례", str(got))
    got2 = fb.find_files(ROOT, subfolders=False)
    chk(norm(got2) == sorted(norm([tree["a"], tree["B"]])), "A 하위 폴더 뺌 — 맨 위 둘만", str(got2))
    chk(fb.find_files(ROOT, cancelled=lambda: True) == [], "A cancelled() 가 참이면 멈춘다")

    # ── 가벼운 창: 실제 _run_merge_job 을 붙인다 ──
    class FakeWin(QMainWindow):
        _run_merge_job = MainWindow._run_merge_job

        def __init__(self):
            super().__init__()
            self.status = QStatusBar(self)
            self._prefs = {}
            self.saves = 0

        def _save_settings_now(self):
            self.saves += 1

    mw = FakeWin()
    mw.show(); app.processEvents()
    main_th = threading.main_thread()

    # ── B. 실행 ──
    seen = {"do": [], "done": []}
    listing_threads = []
    real_find = fb.find_files

    def spy_find(*a, **k):
        listing_threads.append(threading.current_thread() is main_th)
        return real_find(*a, **k)
    fb.find_files = spy_find

    def do_one(path, progress, cancelled):
        import time as _t
        t_end = _t.monotonic() + 3.0                    # 앞 파일의 on_file_done 이 메인에서 돌 때까지(파일마다 보내면 곧 온다)
        while len(seen["done"]) < len(seen["do"]) and _t.monotonic() < t_end:
            _t.sleep(0.01)
        seen["do"].append((Path(path).name, threading.current_thread() is main_th))
        progress(1, 2, "half")
        if Path(path).name == "c.pdf":
            raise RuntimeError("broken c")
        return fb.OK, None, path + ".out"

    def on_done(path, status, why, result):
        seen["done"].append((Path(path).name, status, threading.current_thread() is main_th, len(seen["do"])))
        if Path(path).name == "d.pdf":
            raise ValueError("save cancelled")

    res = fb.run_queue(mw, do_one, title="T", root=str(ROOT), on_file_done=on_done, state_key="t1")
    fb.find_files = real_find
    names = [n for n, _m in seen["do"]]
    chk(names == ["a.pdf", "B.PDF", "c.pdf", "d.pdf"], "B 파일마다 do_one, 경로 차례", str(names))
    chk(listing_threads == [False], "B 찾기는 배경 스레드에서", str(listing_threads))
    chk(seen["do"] and not any(m for _n, m in seen["do"]), "B do_one 은 배경 스레드에서")
    chk(seen["done"] and all(m for _n, _s, m, _k in seen["done"]), "B on_file_done 은 메인에서", str(seen["done"]))
    chk([k for _n, _s, _m, k in seen["done"]] == [1, 2, 3, 4],   # k = 그때까지 시작한 do_one 수
"B on_file_done 은 파일 하나 끝날 때마다(끝까지 모으지 않음)",
        str(seen["done"]))
    st = {Path(p).name: (s, w) for p, s, w, _r in res["done"]}
    chk(st.get("c.pdf", ("",))[0] == fb.FAIL and "broken c" in (st["c.pdf"][1] or ""), "B do_one 예외는 그 파일만 fail(까닭 = 예외 글)", str(st))
    chk(st.get("d.pdf", ("",))[0] == fb.SKIP and "save cancelled" in (st["d.pdf"][1] or ""),
        "B on_file_done 예외는 그 파일만 skip", str(st))
    chk(st.get("a.pdf", ("",))[0] == fb.OK and st.get("B.PDF", ("",))[0] == fb.OK and len(res["done"]) == 4,
        "B 실패 뒤에도 계속 — 모든 파일", str(st))
    chk(not res["cancelled"] and res["remaining"] == [], "B 끝까지 — 남은 것 없음", str(res["remaining"]))
    chk("t1" not in mw._prefs.get("folder_batch", {}) and mw.saves >= 1, "B 끝까지 하면 남은 목록을 지운다(설정 저장)",
        str(mw._prefs.get("folder_batch")))

    # ── C. 중단 ──
    files = [tree[k] for k in ("a", "B", "c", "d")]
    calls = []

    def do_cancel(path, progress, cancelled):
        calls.append(Path(path).name)
        if Path(path).name == "B.PDF":
            th = QThread.currentThread()
            getattr(th, "cancel", lambda: None)()          # 진행 창 [취소] 와 같은 길(_MergeThread.cancel)
            if progress(1, 2, "x") is False or cancelled():
                from viewer.twoup import MergeCancelled
                raise MergeCancelled()
        return fb.OK, None, None

    saves0 = mw.saves
    res2 = fb.run_queue(mw, do_cancel, title="T", files=files, state_key="t2")
    chk(res2["cancelled"] and calls == ["a.pdf", "B.PDF"], "C [취소] 면 멈춘다(다음 파일을 하지 않음)", str(calls))
    chk(norm(res2["remaining"]) == norm(files[1:]), "C 하던 파일이 남은 목록 맨 앞", str(res2["remaining"]))
    kept = (mw._prefs.get("folder_batch") or {}).get("t2") or {}
    chk(norm(kept.get("files") or []) == norm(files[1:]) and mw.saves > saves0, "C 남은 목록을 설정에 남기고 저장", str(kept))
    chk(fb.pending(mw, "t2") is not None and fb.pending(mw, "없음") is None, "C pending 으로 읽는다")
    fb.clear(mw, "t2")
    chk(fb.pending(mw, "t2") is None, "C clear 로 지운다")

    # ── D. keep_awake ──
    flags = []
    real_set = fb._set_state
    fb._set_state = lambda f: flags.append(f)
    try:
        with fb.keep_awake():
            raise KeyError("x")
    except KeyError:
        pass
    ES_C, ES_S = 0x80000000, 0x00000001
    chk(flags == [ES_C | ES_S, ES_C], "D keep_awake — 예외에도 풀린다", str(flags))
    flags.clear()
    fb.run_queue(mw, do_cancel, title="T", files=files)
    chk(flags == [ES_C | ES_S, ES_C], "D run_queue — 중단에도 풀린다", str(flags))
    fb._set_state = real_set
    chk(sys.platform != "win32" or callable(fb._set_state), "D 실제 SetThreadExecutionState 길이 있다")

    # ── E. summary ──
    txt = fb.summary(res)
    chk("2" in txt.split("\n")[0] and "c.pdf" in txt and "broken c" in txt, "E summary — 수와 실패 목록", txt)
    mw.close()
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
