# -*- coding: utf-8 -*-
"""부하·오래 켜 두기 시험의 `spin` 은 실제 앱처럼 늦춘 지우기를 처리한다 (261201-22, 릴리스 SOT §4.5).

원인(261130-8 에서 찾음): 두 도구는 `app.exec()` 없이 조작을 곧바로 부르고 `processEvents` 반복으로 기다렸다 — Qt 는 이때 최상위 코드에서
건 `deleteLater` 를 끝내 지우지 않는다. 실제 앱(이벤트 루프 안)에서는 지워지는 인덱싱 창·다시 지은 메뉴 항목이 도구에서만 쌓여
부하 시험의 '테마 왕복 누수'·오래 켜 두기의 메모리 상한이 부풀었다. 억지 `sendPostedEvents(DeferredDelete)` 는 접근 위반으로 죽었다.

도구 자체라 실제 앱 경로 대신 **두 도구가 실제로 쓰는 함수**를 부른다(검사 작성 SOT §14.7.2 — 수정 전 코드로 A·D 실패 확인):
A. `load_test.spin` 을 부르면 최상위에서 deleteLater 한 객체가 지워진다(종전 processEvents 반복은 남겼다 — 대조로 같이 본다)
B. 도는 동안 타이머가 울린다(박동 — 정지 측정이 그대로 된다)
C. 약속한 시간만큼 돌고 돌아온다(0.2초 → 0.15~1초)
D. 두 도구에 `spin` 정의는 load_test 모듈 하나뿐 — soak_test 는 그것을 가져다 쓰고, main 안에 따로 두지 않는다
"""
import ast, os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scripts"))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QObject, QTimer
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from PyQt6 import sip

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_tool_spin_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


import load_test

# 대조: 종전 방식(processEvents 반복)은 최상위 deleteLater 를 지우지 않는다 — 이 대조가 깨지면 Qt 동작이 바뀐 것(검사 전제 확인)
ctl = QObject()
ctl.deleteLater()
t0 = time.perf_counter()
while time.perf_counter() - t0 < 0.1:
    app.processEvents()
chk(not sip.isdeleted(ctl), "(전제) processEvents 반복만으로는 최상위 deleteLater 가 남는다")

spin = getattr(load_test, "spin", None)
chk(callable(spin), "A load_test 에 모듈 수준 spin 이 있다")
if callable(spin):
    obj = QObject()
    obj.deleteLater()
    beats = {"n": 0}
    tm = QTimer()
    tm.setInterval(10)
    tm.timeout.connect(lambda: beats.__setitem__("n", beats["n"] + 1))
    tm.start()
    t0 = time.perf_counter()
    spin(0.2)
    dt = time.perf_counter() - t0
    tm.stop()
    chk(sip.isdeleted(obj), "A spin 이 최상위 deleteLater 를 지운다")
    chk(beats["n"] >= 5, "B spin 동안 타이머가 울린다", "박동 %d" % beats["n"])
    chk(0.15 <= dt <= 1.0, "C spin(0.2) 은 0.15~1초 안에 돌아온다", "%.3fs" % dt)


def spin_defs(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    top = [n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "spin"]
    nested = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "spin"]
    imports = [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "load_test" for a in n.names]
    return len(top), len(nested), imports


lt = spin_defs(os.path.join(HERE, "scripts", "load_test.py"))
st = spin_defs(os.path.join(HERE, "scripts", "soak_test.py"))
chk(lt[0] == 1 and lt[1] == 1, "D load_test 의 spin 은 모듈 수준 하나", repr(lt))
chk(st[1] == 0 and "spin" in st[2], "D soak_test 는 spin 을 따로 두지 않고 load_test 에서 가져온다", repr(st))

print("ALL PASS" if not fails else "FAILS: %s" % fails, flush=True)
sys.stdout.flush()
os._exit(1 if fails else 0)
