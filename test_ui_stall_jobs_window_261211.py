# -*- coding: utf-8 -*-
"""261211-44: 아래로 내린 변환의 작업 창 — 진행이 와도 줄·단추를 다시 만들지 않는다 (응답성 SOT §4.6, 형식 변환 SOT §1.10).

사용자 보고(2026-12-11): 변환 중 [아래로] 내린 뒤 작업 창으로 확인하려 하니 '응답 없음' 이 났다 풀리기를 되풀이(변환은 끝남).
실제 MainWindow 의 `_run_merge_job(lower=True)` 로:
  A  내린 뒤 작업 창을 열고 진행이 여러 번 와도 그 줄의 [펼치기]·[취소] 단추는 같은 개체 그대로(지워지고 새로 만들어지지 않는다) —
     종전엔 진행마다 줄을 통째로 지우고 새로 만들어 누르려던 단추가 손 밑에서 사라지고 메인이 일을 쌓았다
  B  줄의 글은 진행을 따라간다(마지막 진행 글)
  C  [펼치기] 를 실제로 누르면 진행 창이 다시 뜬다(진행 중에도 누를 수 있다)
**수정 전 코드로 A 실패.** (변환을 보조 프로세스에서 쓰는 것은 `test_convert_shared_261211.py` G)
"""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QTimer, Qt
QStandardPaths.setTestModeEnabled(True)
import test_fixtures as _fx_app
_fx_app.app_name("ui_stall_jobs_window_261211")
from PyQt6.QtWidgets import QApplication, QProgressDialog, QPushButton, QLabel
from PyQt6.QtTest import QTest
app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
guard = modal_guard.install(label=lambda: "작업 창 진행", watch_ms=0, echo=False)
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
        if isinstance(w, QProgressDialog) and w.isVisible():
            return w
    return None


def job(progress):
    from viewer.twoup import MergeCancelled
    n = 80
    for i in range(n):
        if progress(i, n, "쪽 변환 %d/%d" % (i + 1, n)) is False:
            raise MergeCancelled()
        time.sleep(0.05)
    progress(n, n, "끝")


from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1100, 760); mw.show(); app.processEvents()
wait_for(lambda: False, 500)
seen = {}


def drive():
    ok = wait_for(lambda: prog_dlg() is not None)
    p = prog_dlg()
    b = p.findChild(QPushButton, "progress_lower") if p else None
    chk(ok and b is not None, "준비 — 진행 창과 [아래로]")
    if b is None:
        return
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    wait_for(lambda: not p.isVisible(), 1000)
    mw.open_jobs_window()
    app.processEvents()
    jid = next(iter(mw._jobs), None)
    dlg = mw._jobs_dlg
    br0 = dlg.findChild(QPushButton, "job_restore_%s" % jid)
    bs0 = dlg.findChild(QPushButton, "job_stop_%s" % jid)
    ids0 = (id(br0), id(bs0))
    lab = dlg.findChild(QLabel, "job_msg_%s" % jid)
    t0 = lab.text() if lab is not None else ""
    wait_for(lambda: False, 1200)                 # 진행이 스무 번 넘게 온다
    br1 = dlg.findChild(QPushButton, "job_restore_%s" % jid)
    bs1 = dlg.findChild(QPushButton, "job_stop_%s" % jid)
    buttons = [w for w in dlg.findChildren(QPushButton) if w.objectName().startswith("job_restore_")]
    chk(br0 is not None and br1 is br0 and bs1 is bs0 and len(buttons) == 1,
        "A 진행이 와도 [펼치기]·[취소] 단추는 같은 개체(줄을 다시 만들지 않는다)",
        "%s → %s, 단추 %d개" % (ids0, (id(br1), id(bs1)), len(buttons)))
    lab1 = dlg.findChild(QLabel, "job_msg_%s" % jid)
    chk(lab1 is not None and lab1.text() != t0 and "쪽 변환" in lab1.text(), "B 줄의 글은 진행을 따라간다",
        repr((t0, lab1.text() if lab1 else None)))
    if br1 is not None:
        QTest.mouseClick(br1, Qt.MouseButton.LeftButton)
        chk(wait_for(lambda: p.isVisible(), 1500), "C 진행 중에 [펼치기] 를 누르면 진행 창이 다시 뜬다")
    seen["done"] = True


QTimer.singleShot(0, drive)
res = mw._run_merge_job(job, "변환", lower=True)
chk(seen.get("done") and res.get("ok"), "끝 — 결과 ok", repr(res))
print("RESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
