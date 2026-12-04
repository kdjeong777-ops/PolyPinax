# -*- coding: utf-8 -*-
"""261204-2: `_run_merge_job` 이 부를 때마다 작업 스레드·하트비트 타이머를 주 창 자식으로 남기지 않는다 (응답성 SOT §4.3).

모든 저장이 이 길을 지나고 폴더 OCR 은 파일 하나에 세 번 넘게 부른다 — 종전에는 `_MergeThread`·`QTimer` 가 주 창이 닫힐 때까지
쌓였고, 스레드는 일감 클로저(폴더 일괄의 목록·결과)를 쥐었다.
  A  다섯 번 부른 뒤 주 창의 `_MergeThread` 자식이 0 · 이 함수가 만든 `QTimer` 자식이 늘지 않는다
  B  일감 클로저가 쥔 큰 값이 풀린다(weakref)
  C  결과(ok·err·cancelled)는 그대로
실제 `MainWindow._run_merge_job` 을 가벼운 창에 붙여서. **수정 전 코드로 A·B 실패**.
"""
import gc, os, sys, weakref
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QCoreApplication, QEvent, QStandardPaths, QTimer
QStandardPaths.setTestModeEnabled(True)
import test_fixtures
test_fixtures.app_name("merge_job_cleanup_261204")
from PyQt6.QtWidgets import QApplication, QMainWindow, QStatusBar

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


from viewer.app import MainWindow, _MergeThread


class FakeWin(QMainWindow):
    _run_merge_job = MainWindow._run_merge_job

    def __init__(self):
        super().__init__()
        self.status = QStatusBar(self)


class Big:
    pass


def pump():
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


mw = FakeWin()
mw.show()
app.processEvents()
timers0 = len(mw.findChildren(QTimer))
refs = []
results = []
for k in range(5):
    big = Big()
    refs.append(weakref.ref(big))

    def job(progress, _b=big, _k=k):
        progress(1, 2, "x")
        if _k == 3:
            raise RuntimeError("boom")
    results.append(mw._run_merge_job(job, "T"))
    del big, job
pump()
gc.collect()
n_th = len(mw.findChildren(_MergeThread))
n_tm = len(mw.findChildren(QTimer)) - timers0
chk(n_th == 0, "A 주 창에 작업 스레드가 남지 않는다", "남은 %d개" % n_th)
chk(n_tm <= 0, "A 하트비트 타이머가 남지 않는다", "늘어난 %d개" % n_tm)
alive = sum(1 for r in refs if r() is not None)
chk(alive == 0, "B 일감 클로저가 쥔 값이 풀린다", "남은 %d개" % alive)
chk([bool(r["ok"]) for r in results] == [True, True, True, False, True] and "boom" in (results[3]["err"] or ""),
    "C 결과는 그대로", str(results))
mw.close()

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
