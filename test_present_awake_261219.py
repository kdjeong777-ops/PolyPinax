# -*- coding: utf-8 -*-
"""261211-186: 전체 화면 동안 모니터 꺼짐·절전 막기 (발표 SOT §3.2, 응답성 SOT §4.10).

실제 발표 창으로(오프스크린, 실제 설정 폴더를 쓰지 않는다).
  A 열면 화면·시스템을 깨워 두고 닫으면 푼다 · 최소화하면 풀고 되살리면 다시 · 숨김·닫지 않고 지움 · 닫는 길에서 예외가 나도
  B 일괄 작업과 겹쳐도(같은 스레드·다른 스레드) 한쪽이 끝날 때 다른 쪽 것이 풀리지 않는다
  C Windows 가 실제로 받아 둔 값(CallNtPowerInformation) — 건 동안 화면 비트가 서고, 풀면 건 전과 같다
수정 전 코드로 실패한다(`viewer.awake` 없음)."""
import os, sys, tempfile, shutil, threading, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_awake_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "화면 깨워 두기 261219", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(s=0.1):
    t = time.monotonic()
    while time.monotonic() - t < s:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, 52)      # DeferredDelete
        time.sleep(0.005)


C, S, D = 0x80000000, 1, 2
tmp = tempfile.mkdtemp(prefix="polypdf_awake_")
try:
    import test_fixtures as TF
    from viewer.widgets.presentation import PresentationWindow
    from viewer import folder_batch as fb
    pdf = os.path.join(tmp, "a.pdf")
    shutil.copy(str(TF.text_pdf()), pdf)
    try:
        from viewer import awake
    except ImportError:
        awake = None
    chk(awake is not None, "깨워 두기 부품이 있다")
    if awake is not None:
        real, calls = awake._set_state, []
        me = threading.get_ident()
        awake._set_state = lambda f: calls.append((threading.get_ident() == me, f))
        last = lambda main=True: next((f for m, f in reversed(calls) if m is main), None)

        w = PresentationWindow(pdf, 0)
        chk(last() is None, "A 열기 전에는 걸지 않는다")
        w.showFullScreen(); pump()
        chk(last() == C | S | D, "A 열면 화면·시스템을 깨워 둔다", str(calls))
        w.showMinimized(); pump()
        chk(last() == C, "A 최소화하면 푼다", str(calls))
        w.showFullScreen(); pump()
        chk(last() == C | S | D, "A 되살리면 다시 건다", str(calls))

        with fb.keep_awake():
            chk(last() == C | S | D, "B 일괄 작업이 겹쳐도 화면을 켜 둔다")
        chk(last() == C | S | D, "B 일괄 작업이 먼저 끝나도 풀리지 않는다", str(calls))
        other = []

        def job():
            with fb.keep_awake():
                other.append(last(False))
            other.append(last(False))
        t = threading.Thread(target=job); t.start(); t.join(10)
        chk(other == [C | S, C] and last() == C | S | D, "B 다른 스레드의 일은 그 스레드에서 걸고 푼다", str(other))
        with fb.keep_awake():
            w.close(); pump()
            chk(last() == C | S, "B 전체 화면이 먼저 닫히면 일괄 작업 것만 남는다", str(calls))
        chk(last() == C, "A 닫으면 푼다", str(calls))

        w = PresentationWindow(pdf, 0); w.showFullScreen(); pump()
        n = last(); w.hide(); pump()
        chk(n == C | S | D and last() == C, "A 숨기면 푼다")
        w.showFullScreen(); pump()
        n = last(); w.deleteLater(); del w; pump(0.3)
        chk(n == C | S | D and last() == C, "A 닫지 않고 지워도 푼다", str(calls))

        w = PresentationWindow(pdf, 0); w.showFullScreen(); pump()
        n = last(); hook, sys.excepthook = sys.excepthook, lambda *a: None
        w._stop_timers = lambda: (_ for _ in ()).throw(RuntimeError("시험"))
        w.close(); pump()
        sys.excepthook = hook
        chk(n == C | S | D and last() == C, "A 닫는 길에서 예외가 나도 푼다", str(calls))
        awake._set_state = real

        if sys.platform == "win32":
            import ctypes
            pp = ctypes.WinDLL("powrprof")

            def state():
                v = ctypes.c_uint32()
                pp.CallNtPowerInformation(16, None, 0, ctypes.byref(v), 4)      # SystemExecutionState
                return v.value
            before = state()
            w = PresentationWindow(pdf, 0); w.showFullScreen(); pump()
            on = state(); w.close(); pump()
            chk(on & (S | D) == S | D, "C Windows 가 받아 둔 값에 화면·시스템이 선다", hex(on))
            chk(before & D or not state() & D, "C 닫으면 화면 비트가 없어진다", "%x -> %x" % (before, state()))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
