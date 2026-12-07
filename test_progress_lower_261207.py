# -*- coding: utf-8 -*-
"""261207-22: 오래 걸리는 일의 진행 창을 [아래로] 내리고 진행한다 (응답성 SOT §4.3·§4.6, 디자인 SOT §2.18, 형식 변환 SOT §5).

사용자 지시: "변환 등 오래 걸리는 작업시 창을 아래로 내려서 진행하도록 수정해" — 결정 '[아래로] 단추 → 상태 표시줄'·'새 파일 만드는 작업만'.
실제 MainWindow 의 `_run_merge_job` 으로:
A. `lower=True` 진행 창에 [아래로] 가 [취소] 왼쪽에 있다 — 누르면 창이 숨고 주 창이 막히지 않으며(모달 없음), 작업 창·상태 표시줄 진행 막대에 오르고,
   하트비트가 다시 띄우지 않는다. 진행 막대·왼쪽 메시지가 진행을 따라간다
B. 내린 동안 주 창을 닫으면 닫지 않고 진행 창을 다시 띄운다
C. 작업 창 [펼치기] 는 진행 창을 다시 띄운다(작업 창 줄은 빠진다) · 작업 창 [중단] 은 진행 창 [취소] 와 같다('취소하는 중…' 으로 다시 띄움, 결과 cancelled)
D. 내린 채 끝나면 작업 창에서 빠지고 진행 막대가 숨으며 결과는 ok
E. `lower` 없는 일·`cancellable=False` 일에는 [아래로] 가 없다(원본을 고치는 일은 종전처럼 창을 막는다)
F. 새 파일을 만드는 일(변환·폴더 변환·Word 로 저장·압축·PDF 로 저장·병합)은 `lower=True`, 원본 저장(`원본에 저장`)은 아니다
수정 전 코드로 실패.
"""
import os, sys, time, inspect
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QTimer, Qt
QStandardPaths.setTestModeEnabled(True)
import test_fixtures as _fx_app
_fx_app.app_name("progress_lower_261207")
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication, QProgressDialog, QPushButton
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
guard = modal_guard.install(label=lambda: "진행 창 아래로", watch_ms=0, echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def wait_for(fn, ms=4000):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(10)
        if fn():
            return True
    return bool(fn())


def prog_dlg():
    for w in app.topLevelWidgets():
        if isinstance(w, QProgressDialog) and not getattr(w, "_old", False):
            return w
    for w in mw.findChildren(QProgressDialog):
        if not getattr(w, "_old", False):
            return w
    return None


def lower_btn(p):
    return p.findChild(QPushButton, "progress_lower") if p is not None else None


def cancel_btn(p):
    return next((b for b in p.findChildren(QPushButton) if b.objectName() != "progress_lower"), None)


def make_job(n=60, dt=0.05):
    def job(progress):
        from viewer.twoup import MergeCancelled
        for i in range(n):
            if progress(i, n, "쪽 쓰기 %d" % (i + 1)) is False:
                raise MergeCancelled()
            time.sleep(dt)
        progress(n, n, "완료")
    return job


def run(job, drive, **kw):
    """`_run_merge_job` 을 부르고 그 안(중첩 루프)에서 `drive()` 를 돌린다."""
    out = {}
    QTimer.singleShot(0, lambda: out.__setitem__("drive", drive()))
    out["res"] = mw._run_merge_job(job, "변환", **kw)
    for p in list(mw.findChildren(QProgressDialog)):
        p._old = True
    return out


from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1100, 760); mw.show(); app.processEvents()
wait_for(lambda: False, 600)

# ── A·B·C(펼치기)·D ──
seen = {}


def drive_a():
    ok = wait_for(lambda: prog_dlg() is not None and prog_dlg().isVisible())
    p = prog_dlg()
    chk(ok, "준비 — 진행 창이 뜬다")
    b, c = lower_btn(p), (cancel_btn(p) if p is not None else None)
    chk(b is not None and b.isVisible(), "A 진행 창에 [아래로] 단추")
    if b is None:
        return
    chk(c is not None and b.geometry().right() < c.geometry().left() and abs(b.geometry().top() - c.geometry().top()) <= 1,
        "A [아래로] 는 [취소] 왼쪽 같은 높이", str((b.geometry(), c.geometry() if c else None)))
    chk(not b.isDefault() and not b.autoDefault(), "A [아래로] 는 기본 단추가 아니다")
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    wait_for(lambda: not p.isVisible(), 1000)
    chk(not p.isVisible(), "A 누르면 진행 창이 숨는다")
    chk(QApplication.activeModalWidget() is None, "A 주 창이 막히지 않는다(모달 없음)", str(QApplication.activeModalWidget()))
    chk(len(mw._jobs) == 1 and next(iter(mw._jobs.values())).get("restore"), "A 작업 창에 오른다([펼치기] 있음)", str(mw._jobs))
    chk(mw.progress.isVisible(), "A 상태 표시줄 진행 막대가 보인다")
    v0 = mw.progress.value()
    wait_for(lambda: False, 900)
    chk(not p.isVisible(), "A 하트비트가 내린 창을 다시 띄우지 않는다(0.9초)")
    chk(mw.progress.value() > v0 and mw.progress.maximum() == 100, "A 진행 막대가 진행을 따라간다",
        "%d -> %d / %d" % (v0, mw.progress.value(), mw.progress.maximum()))
    chk(mw.status.currentMessage().startswith("변환: "), "A 왼쪽 진행 메시지 '이름: 진행 글'", repr(mw.status.currentMessage()))
    # B 닫기
    ev = QCloseEvent()
    mw.closeEvent(ev)
    chk(not ev.isAccepted(), "B 내린 동안 주 창을 닫으면 닫지 않는다")
    chk(p.isVisible() and not mw._jobs, "B 대신 진행 창을 다시 띄운다(작업 창 줄은 빠짐)", str((p.isVisible(), mw._jobs)))
    # C 펼치기
    QTest.mouseClick(lower_btn(p), Qt.MouseButton.LeftButton)
    wait_for(lambda: not p.isVisible(), 1000)
    mw.open_jobs_window()
    app.processEvents()
    jid = next(iter(mw._jobs), None)
    br = mw._jobs_dlg.findChild(QPushButton, "job_restore_%s" % jid) if jid else None
    chk(br is not None, "C 작업 창 줄에 [펼치기]")
    if br is not None:
        QTest.mouseClick(br, Qt.MouseButton.LeftButton)
        wait_for(lambda: p.isVisible(), 1000)
        chk(p.isVisible() and not mw._jobs, "C [펼치기] 는 진행 창을 다시 띄운다", str((p.isVisible(), mw._jobs)))
    # D 내린 채 끝
    QTest.mouseClick(lower_btn(p), Qt.MouseButton.LeftButton)
    wait_for(lambda: not p.isVisible(), 1000)
    seen["lowered_at_end"] = bool(mw._jobs)


try:
    if not hasattr(mw, "_run_merge_job") or "lower" not in inspect.signature(mw._run_merge_job).parameters:
        chk(False, "준비 — `_run_merge_job(lower=)` 가 있다")
    else:
        out = run(make_job(80, 0.05), drive_a, counts=False, lower=True)
        chk(seen.get("lowered_at_end"), "D 준비 — 끝나기 전에 내렸다")
        chk(out["res"].get("ok") and not out["res"].get("cancelled"), "D 내린 채 끝나면 결과는 ok", str(out["res"]))
        chk(not mw._jobs and not mw.progress.isVisible(), "D 끝나면 작업 창에서 빠지고 진행 막대가 숨는다",
            str((mw._jobs, mw.progress.isVisible())))
        chk(not getattr(mw, "_merge_lowered", None), "D 내린 일 목록이 빈다(닫기를 막지 않는다)")

        # ── C 작업 창 [중단] = 진행 창 [취소] ──
        def drive_c():
            wait_for(lambda: prog_dlg() is not None and prog_dlg().isVisible())
            p = prog_dlg()
            QTest.mouseClick(lower_btn(p), Qt.MouseButton.LeftButton)
            wait_for(lambda: not p.isVisible(), 1000)
            mw.open_jobs_window(); app.processEvents()
            jid = next(iter(mw._jobs), None)
            bs = mw._jobs_dlg.findChild(QPushButton, "job_stop_%s" % jid) if jid else None
            chk(bs is not None and bs.isEnabled(), "C 작업 창 줄에 [중단]")
            if bs is not None:
                QTest.mouseClick(bs, Qt.MouseButton.LeftButton)
                app.processEvents()
                chk(p.isVisible() and "취소하는 중" in p.labelText(), "C [중단] 은 진행 창을 '취소하는 중…' 으로 다시 띄운다",
                    repr((p.isVisible(), p.labelText())))
        out = run(make_job(200, 0.05), drive_c, counts=False, lower=True)
        chk(out["res"].get("cancelled"), "C [중단] 하면 결과는 cancelled", str(out["res"]))
        chk(not mw._jobs and not mw.progress.isVisible(), "C 멈춘 뒤 작업 창·진행 막대 비움")

    # ── E [아래로] 없는 일 ──
    def drive_e(tag):
        def f():
            wait_for(lambda: prog_dlg() is not None and prog_dlg().isVisible())
            seen[tag] = lower_btn(prog_dlg()) is not None
        return f
    run(make_job(20, 0.03), drive_e("plain"))
    chk(seen.get("plain") is False, "E `lower` 없는 일에는 [아래로] 가 없다")
    if "lower" in inspect.signature(mw._run_merge_job).parameters:
        run(make_job(20, 0.03), drive_e("nocancel"), cancellable=False, lower=True)
        chk(seen.get("nocancel") is False, "E `cancellable=False` 일에는 [아래로] 가 없다")

    # ── F 호출부 ──
    from viewer import convert_controller, compress_controller, print_controller, folder_batch
    import viewer.app as A
    csrc = inspect.getsource(convert_controller)
    chk('tr("변환"), counts=False, lower=True)' in csrc and "subfolders=bool(opts.get(\"sub\", True)), lower=True)" in csrc,
        "F 변환(파일·폴더 일괄)은 lower=True")
    chk('tr("PDF 압축"), counts=False, lower=True)' in inspect.getsource(compress_controller), "F 압축은 lower=True")
    chk('title or tr("PDF로 저장"), lower=True)' in inspect.getsource(print_controller), "F PDF 로 저장은 lower=True")
    chk("lower=lower" in inspect.getsource(folder_batch.run_queue), "F 폴더 일괄 틀이 lower 를 넘긴다")
    asrc = inspect.getsource(A)
    chk('tr("Word 로 저장"), counts=False, lower=True)' in asrc and "res = self._run_merge_job(job, title, lower=True)" in asrc,
        "F Word 로 저장·PDF 병합은 lower=True")
    chk('title or tr("원본에 저장"), cancellable=False)' in asrc, "F 원본에 저장은 종전대로(내리지 않는다)")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print()
if fails:
    print("=== FAILURE (%d) ===" % len(fails))
    for f in fails:
        print(" -", f)
    sys.stdout.flush(); os._exit(1)
print("=== ALL PASS ===")
sys.stdout.flush(); os._exit(0)
