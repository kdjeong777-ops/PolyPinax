# -*- coding: utf-8 -*-
"""261207-27: 진행 창은 Enter 로 취소되지 않는다 (디자인 SOT §2.7 '진행 창 [취소] 는 기본 단추가 아니다').

사용자 지시: "엔터로 바로 취소되는 것 수정 보완해" — 261207-25(점검 261207-24 U5)는 공용 진행 창 `_run_merge_job` 만 고쳤고
OCR 언어 자료 받기·OCR 준비·글자층 준비·일괄 캡처·명함에 추가 '파일 살피는 중' 이 Qt 기본 [취소](자동 기본 단추)로 남았다.
모든 진행 창을 `viewer.widgets.progress_dialog.ProgressDialog` 한 곳으로 모았다.
A. `ProgressDialog` — 실제 Return·Enter 키로 취소되지 않고, [취소] 는 기본·자동 기본 단추가 아니다. Esc·[취소] 누르기는 그대로 취소한다.
   단추 없이 만든 뒤 `setCancelButtonText` 로 단추를 붙여도 기본 단추가 아니다
B. 실제 길 — 검색 결과 일괄 캡처(`_on_search_screenshot_requested`) 도중 진행 창에 Enter 를 눌러도 끝까지 찍는다
C. 재발 방지 — 코드 전체(`viewer/`·`main.py`)에 `QProgressDialog(` 를 직접 만드는 곳이 없다(`ProgressDialog` 만)
수정 전 코드로 실패(A 모듈 없음·B 취소됨·C 열 곳).
"""
import os, re, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
import test_fixtures as _fx_app
_fx_app.app_name("progress_enter_261207")
from PyQt6.QtWidgets import QApplication, QMessageBox, QProgressDialog, QPushButton
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
guard = modal_guard.install(label=lambda: "진행 창 Enter", watch_ms=0, echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def cancel_btn(p):
    return next((b for b in p.findChildren(QPushButton) if b.objectName() != "progress_lower"), None)


def press(p, key):
    p.activateWindow(); QTest.qWait(20)
    QTest.keyClick(p, key)
    QTest.qWait(30)


try:
    # ── A ProgressDialog ──
    try:
        from viewer.widgets.progress_dialog import ProgressDialog
    except ImportError as e:
        ProgressDialog = None
        chk(False, "A 공용 진행 창 `ProgressDialog` 가 있다", repr(e))
    if ProgressDialog is not None:
        for tag, key in (("Return", Qt.Key.Key_Return), ("Enter", Qt.Key.Key_Enter)):
            p = ProgressDialog("일하는 중…", "취소", 0, 10, None)
            p.setMinimumDuration(0); p.setValue(1); p.show(); QTest.qWait(30)
            c = cancel_btn(p)
            chk(c is not None and (c.isDefault(), c.autoDefault()) == (False, False), "A [취소] 는 기본·자동 기본 단추가 아니다",
                str(c and (c.isDefault(), c.autoDefault())))
            if c is not None:
                c.setFocus(); QTest.qWait(10)   # 포커스가 [취소] 에 있어도 Enter 는 누르지 않는다(자동 기본 아님)
            press(p, key)
            chk(not p.wasCanceled() and p.isVisible(), "A %s 키로 취소되지 않는다" % tag)
            press(p, Qt.Key.Key_Escape)
            chk(p.wasCanceled(), "A Esc 는 그대로 취소한다")
            p.close(); p.deleteLater()
        p = ProgressDialog("일하는 중…", "취소", 0, 10, None)
        p.setMinimumDuration(0); p.show(); QTest.qWait(20)
        QTest.mouseClick(cancel_btn(p), Qt.MouseButton.LeftButton); QTest.qWait(20)
        chk(p.wasCanceled(), "A [취소] 누르기는 그대로 취소한다")
        p.close(); p.deleteLater()
        p = ProgressDialog("일하는 중…", None, 0, 10, None)
        chk(cancel_btn(p) is None, "A 취소 글이 없으면 단추도 없다(Qt 와 같음)")
        p.setCancelButtonText("멈춤")
        c = cancel_btn(p)
        chk(c is not None and c.text() == "멈춤" and (c.isDefault(), c.autoDefault()) == (False, False),
            "A 나중에 `setCancelButtonText` 로 붙인 단추도 기본 단추가 아니다", str(c and (c.text(), c.autoDefault())))
        p.deleteLater()
        chk(issubclass(ProgressDialog, QProgressDialog), "A `ProgressDialog` 는 QProgressDialog 다(쓰는 쪽은 그대로)")

    # ── B 실제 길 — 일괄 캡처 ──
    from viewer.app import MainWindow
    import viewer.app as A
    mw = MainWindow(); mw.resize(1000, 700); mw.show(); app.processEvents()

    class R:
        def __init__(self, i):
            self.file_path = os.path.join(HERE, "none_%d.pdf" % i)
            self.page_index = 0
    res = [R(i) for i in range(10)]
    seen = {"n": 0, "enter": False}
    mw.search_results.get_displayed_results = lambda: list(res)
    mw.search_results.current_query = lambda: ""
    mw._load_main = lambda *a, **k: None

    def shot():
        seen["n"] += 1
        QTest.qWait(90)
        if seen["n"] >= 6 and not seen["enter"]:
            p = next((w for w in mw.findChildren(QProgressDialog) if w.isVisible()), None)
            if p is not None:
                seen["enter"] = True
                press(p, Qt.Key.Key_Return)
                press(p, Qt.Key.Key_Enter)
    mw.action_screenshot = shot
    _q = A.QMessageBox.question
    A.QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    try:
        mw._on_search_screenshot_requested()
    finally:
        A.QMessageBox.question = _q
    chk(seen["enter"], "B 준비 — 일괄 캡처 진행 창이 떠서 Enter 를 눌렀다", str(seen))
    chk(seen["n"] == len(res), "B 일괄 캡처 진행 창에 Enter 를 눌러도 끝까지 찍는다", "%d / %d" % (seen["n"], len(res)))

    # ── B2 실제 길 — 공용 `_run_merge_job`(보통·[아래로] 창): Enter 로는 끝까지, Esc 는 취소(261207-25 의 손수 끼우기는 Esc 를 잃었다) ──
    from PyQt6.QtCore import QTimer

    def mjob(progress):
        from viewer.twoup import MergeCancelled
        for i in range(30):
            if progress(i, 30, "쪽 %d" % i) is False:
                raise MergeCancelled()
            time.sleep(0.04)

    def drive(key):
        def f():
            t = time.perf_counter()
            while time.perf_counter() - t < 4:
                QTest.qWait(10)
                p = next((w for w in mw.findChildren(QProgressDialog) if w.isVisible() and not getattr(w, "_old", False)), None)
                if p is not None:
                    press(p, key)
                    return
        return f
    for kw in ({}, {"lower": True}):
        for tag, key, want in (("Enter", Qt.Key.Key_Return, False), ("Esc", Qt.Key.Key_Escape, True)):
            QTimer.singleShot(0, drive(key))
            r = mw._run_merge_job(mjob, "변환", counts=False, **kw)
            for w in mw.findChildren(QProgressDialog):
                w._old = True
            chk(bool(r.get("cancelled")) == want, "B2 `_run_merge_job` %s %s 키는 %s" % (kw or "", tag, "취소" if want else "취소하지 않는다"), str(r))

    # ── C 재발 방지 ──
    bad = []
    roots = [os.path.join(HERE, "viewer")]
    files = [os.path.join(HERE, "main.py")]
    for r in roots:
        for dp, dn, fn in os.walk(r):
            dn[:] = [d for d in dn if d not in ("_vendor", "__pycache__")]
            files += [os.path.join(dp, f) for f in fn if f.endswith(".py")]
    for f in files:
        if f.endswith(os.path.join("widgets", "progress_dialog.py")):
            continue
        try:
            src = open(f, encoding="utf-8").read()
        except OSError:
            continue
        for m in re.finditer(r"(?<![\w.])QProgressDialog\(", src):
            bad.append("%s:%d" % (os.path.relpath(f, HERE), src.count("\n", 0, m.start()) + 1))
    chk(not bad, "C 진행 창은 모두 `ProgressDialog` 로 만든다(`QProgressDialog(` 직접 만들기 없음)", str(bad))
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
