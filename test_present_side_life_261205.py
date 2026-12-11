# -*- coding: utf-8 -*-
"""261205-18: 발표 우측 패널 손보기 — 창 수명·줄 일꾼 하나·[번역] 그림·닫기 정지 (발표 SOT §6.5, 응답성 SOT §4.4·§9.2).

실제 길로 본다(검사 작성 SOT §14.7.2) — 발표 창을 진짜로 띄우고 닫고(closeEvent → closed → PresentMixin._on_presentation_closed),
공급자 `_presentation_side_text` 를 실제로 부르고, 일꾼은 느린 가짜(`TextPageWorker` 자리)로 동시에 도는 개수를 센다.
L1. 패널 세 단추(번역·텍스트·단어장) 그림이 비지 않음 (H5)
L2. F5 열고 닫기 세 번 → MainWindow 아래 발표 창이 남지 않음·_present None·쪽 그림/줄 보관 비움 (H3)
L3. 쪽 다섯을 빨리 요청 → 일꾼은 동시에 하나·띄운 것 둘(처음+마지막)·밀린 것은 done(None)·마지막 쪽 줄은 옴 · 닫은 뒤 결과는 버림 (H4)
L4. 번역 스레드가 도는 중에 닫아도 메인이 기다리지 않음(< 0.5초)·스레드가 끝나면 보관에서 빠짐 (M5)
수정 전 코드: L1 [번역] 그림 빈칸, L2 창 셋 남음, L3 일꾼 다섯 동시, L4 약 1.5초 정지.
"""
import os, sys, tempfile, shutil, time, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QObject, pyqtSignal
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_presidelife261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


root = Path(tempfile.mkdtemp(prefix="presidelife261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow
    from viewer.present_controller import PresentMixin
    import viewer.workers as W

    pa = root / "a.pdf"
    d = fitz.open()
    for p in range(6):
        d.new_page(width=595, height=842).insert_text((60, 90), "page %d text" % p, fontsize=20)
    d.save(str(pa)); d.close()

    def text_resolver(path, page0, done):
        done([{"text": "x", "rect": (60, 70, 200, 95)}], True)

    class _Host(QWidget):
        """MainWindow 대신 — 발표 창의 부모 + PresentMixin 의 닫기·패널 공급 길."""
        _present = None
        main_view = None
        text_panel = None
        _index_workers = None
        _rec = None
        _text_force_ocr = set()

        def __init__(self):
            super().__init__()
            self._thread_keep = []

        def _ocr_page_text(self, path, page):
            return ""

        def _ocr_page_words(self, path, page):
            return []

        def _ocr_page_dpi(self, path, page):
            return 0

        def _text_store(self):
            class _S:
                def apply_to_rows(self, path, page, rows, stats=None):
                    return rows
            return _S()

    for name in ("_on_presentation_closed", "_pres_side_doc", "_pres_side_ocr_words", "_presentation_side_text",
                 "_pres_side_start", "_pres_side_next", "_pres_side_cancel",
                 "_maybe_ask_rec_folder"):          # 261211-25: 닫기가 녹화 폴더 묻기를 부른다
        if hasattr(PresentMixin, name):            # 수정 전 코드에는 뒤 셋이 없다
            setattr(_Host, name, getattr(PresentMixin, name))
    from viewer.app import MainWindow as _MW          # 261205-32: 일꾼 인자 도우미는 앱 한 곳(텍스트 창과 공용)
    for name in ("_text_page_worker_args", "_ocr_words_in"):
        if hasattr(_MW, name):
            setattr(_Host, name, getattr(_MW, name))
    host = _Host()

    def open_pres():
        w = PresentationWindow(str(pa), 0, host, side_text_resolver=text_resolver, side_panel=True)
        host._present = w
        w.closed.connect(lambda _pg: host._on_presentation_closed())
        w.resize(1000, 700); w.show(); spin(0.3)
        w._render(); spin(0.1)
        return w

    # ===== L1. 세 단추 그림 =====
    w = open_pres()
    sp = w._side
    empty = [k for k, b in sp._kind_btns.items() if b.icon().isNull()]
    chk(not empty, "L1 패널 세 단추(번역·텍스트·단어장) 그림이 비지 않음", str(empty))

    # ===== L2. 열고 닫기 반복 =====
    w.close(); spin(0.3)
    for _ in range(2):
        w = open_pres()
        chk(bool(w._pm_cache), "L2 준비 — 쪽 그림 캐시가 찼다")
        w.close(); spin(0.3)
    spin(0.3)
    left = host.findChildren(PresentationWindow)
    chk(len(left) == 0, "L2 F5 열고 닫기 세 번 뒤 MainWindow 아래 발표 창이 남지 않음", "남은 창 %d" % len(left))
    chk(host._present is None, "L2 닫으면 _present = None")

    # 닫을 때 보관 비움 — 지워지기 전(closeEvent 직후) 사본으로 본다
    w = open_pres()
    w._side_rows[("x", 0)] = []
    held = {}
    w.closed.connect(lambda _pg, ww=w: held.update(pm=ww._pm_cache, rows=ww._side_rows))
    w.close()
    chk(held and not held["pm"] and not held["rows"], "L2 닫으면 쪽 그림·패널 줄 보관을 비움",
        "pm %d rows %d" % (len(held.get("pm") or {}), len(held.get("rows") or {})))
    spin(0.3)

    # ===== L3. 줄 일꾼은 하나 =====
    stat = {"run": 0, "max": 0, "started": []}
    lock = threading.Lock()

    class _SlowWorker(QObject):
        done = pyqtSignal(int, object, int)
        error = pyqtSignal(str, int)
        finished = pyqtSignal()

        def __init__(self, path, page, **kw):
            super().__init__()
            self.page = int(page)
            self._cancel = False
            stat["started"].append(self.page)

        def request_cancel(self):
            self._cancel = True

        def run(self):
            with lock:
                stat["run"] += 1
                stat["max"] = max(stat["max"], stat["run"])
            time.sleep(0.4)
            with lock:
                stat["run"] -= 1
            if not self._cancel:
                self.done.emit(self.page, [{"text": "p%d" % self.page, "rect": (1, 2, 3, 4)}], 0)
            self.finished.emit()

    real_worker = W.TextPageWorker
    W.TextPageWorker = _SlowWorker
    try:
        w = open_pres()
        got = {}
        for p in range(5):
            host._presentation_side_text(str(pa), p, lambda rows, remember, pp=p: got.setdefault(pp, rows))
            spin(0.02)
        t0 = time.time()
        while 4 not in got and time.time() - t0 < 10:
            spin(0.05)
        spin(0.6)
        chk(stat["max"] == 1, "L3 쪽을 빨리 넘겨도 줄 일꾼은 동시에 하나", "최대 %d" % stat["max"])
        chk(stat["started"] == [0, 4], "L3 띄운 일꾼은 처음 쪽과 마지막 쪽 둘", str(stat["started"]))
        chk(got.get(4) and got[4][0]["text"] == "p4", "L3 마지막 쪽 줄은 온다", str(got.get(4)))
        chk(all(p in got and got[p] is None for p in (1, 2, 3)), "L3 밀린 쪽은 done(None) — 다시 받게",
            str({p: got.get(p, "없음") for p in (1, 2, 3)}))
        # 닫은 뒤 늦게 오는 결과는 버림
        stat["started"].clear()
        late = []
        host._presentation_side_text(str(pa), 5, lambda rows, remember: late.append(rows))
        spin(0.05)
        w.close(); spin(0.8)
        chk(stat["started"] == [5] and not late, "L3 닫은 뒤 늦게 끝난 일꾼 결과는 버림", "%s %s" % (stat["started"], late))
    finally:
        W.TextPageWorker = real_worker
    spin(0.3)

    # ===== L4. 닫을 때 번역 스레드를 기다리지 않음 =====
    class _Sleeper(QObject):
        finished = pyqtSignal()

        def run(self):
            time.sleep(1.5)
            self.finished.emit()

    w = open_pres()
    tp = w._side.tr_pane
    th = W.run_in_thread(_Sleeper(), tp._keep)
    tp._qthread = th
    spin(0.05)
    t0 = time.perf_counter()
    w.close()
    dt = time.perf_counter() - t0
    chk(dt < 0.5, "L4 번역 스레드가 도는 중에 닫아도 메인 정지 < 0.5초", "%.2f초" % dt)
    from viewer.widgets import translate_pane as TP
    orphan = getattr(TP, "_ORPHAN_KEEP", None)
    chk(orphan is not None and th in orphan, "L4 도는 스레드는 모듈 보관으로 넘김(창이 지워져도 GC 안 됨)")
    t0 = time.time()
    while orphan and time.time() - t0 < 5:
        spin(0.1)
    chk(orphan is not None and not orphan, "L4 스레드가 끝나면 보관에서 빠짐")
    spin(0.3)
    chk(len(host.findChildren(PresentationWindow)) == 0, "L4 닫은 창도 지워짐")
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
