# -*- coding: utf-8 -*-
"""261205-32: 발표 우측 패널 — 점검 261205-27 M6·M7·M8·L2 (발표 SOT §6.5 '텍스트'·'단어장'·'메인 계산·보관', 응답성 SOT §4.4).

실제 공급 길(`PresentMixin._presentation_side_text`·텍스트 창 `_reload_text_panel`)과 실제 발표 창으로 본다. 일꾼은 받은 인자를 적는 가짜.
A. (M6) 두 길이 같은 인자 도우미 `_text_page_worker_args` 를 부르고 일꾼 인자가 같다
B. (M7) 색인 중(cached_only) 받은 패널 줄은 색인이 끝나면(`_pres_side_after_index`) 다시 받는다(cached_only 거짓)
C. (M8) 내용이 텍스트인 동안 쪽을 넘겨도 단어장 공급자를 부르지 않고, 단어장으로 바꾸면 부른다
D. (L2) 줄 받기에 쪽 열기 한 번 · 보관 상한 SIDE_KEEP_PAGES · 같은 줄이면 currentChanged 없음
수정 전 코드: 도우미·다시 받기·상한이 없고 단어장을 늘 받으며 사각형마다 쪽을 열어 실패.
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QObject, pyqtSignal
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_presidecost261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


root = Path(tempfile.mkdtemp(prefix="presidecost261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow
    from viewer.widgets import pres_side_panel as SP
    from viewer.present_controller import PresentMixin
    from viewer.app import MainWindow
    import viewer.workers as W

    pa = root / "a.pdf"
    d = fitz.open()
    for p in range(4):
        pg = d.new_page(width=595, height=842)
        for k in range(30):
            pg.insert_text((60, 40 + k * 25), "P%dL%d text" % (p, k), fontsize=11)
    d.save(str(pa)); d.close()

    made = []          # (page, kwargs)

    class _RecWorker(QObject):
        done = pyqtSignal(int, object, int)
        error = pyqtSignal(str, int)
        finished = pyqtSignal()

        def __init__(self, path, page, **kw):
            super().__init__()
            self.page = int(page)
            self.kw = dict(kw)
            self.noise = 0
            made.append((self.page, dict(kw)))

        def request_cancel(self):
            pass

        def run(self):
            rows = []
            for k in range(30):
                y = 30 + k * 25
                rows.append({"text": "P%dL%d" % (self.page, k), "rect": (60, y, 200, y + 12),
                             "rects": [(60, y, 120, y + 12), (120, y, 200, y + 12)]})
            self.done.emit(self.page, rows, int(self.kw.get("token", 0)))
            self.finished.emit()

    class _TP:
        def tables_mode(self):
            return "tables"

        def join_lines(self):
            return True

        def set_page(self, *a, **k):
            pass

        def set_busy(self, *a, **k):
            pass

        def set_sub_mode(self, *a, **k):          # 261211-163: 앱이 동영상 아닐 때 자막 보기를 끈다(261211-132)
            pass

    class _Host(QWidget):
        _present = None
        main_view = None
        _index_workers = None
        _text_force_ocr = set()
        _rec = None

        def __init__(self):
            super().__init__()
            self._thread_keep = []
            self.text_panel = _TP()
            self.helper_calls = 0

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

    for name in ("_pres_side_doc", "_pres_side_ocr_words", "_presentation_side_text", "_pres_side_start",
                 "_pres_side_next", "_pres_side_cancel", "_pres_side_after_index"):
        if hasattr(PresentMixin, name):
            setattr(_Host, name, getattr(PresentMixin, name))
    helper = getattr(MainWindow, "_text_page_worker_args", None)
    chk(helper is not None, "A 준비 — 공용 인자 도우미 _text_page_worker_args")
    for name in ("_text_page_worker_args", "_ocr_words_in"):
        if hasattr(MainWindow, name):
            setattr(_Host, name, getattr(MainWindow, name))
    if helper is not None:
        def _spy(self, *a, **k):
            self.helper_calls += 1
            return helper(self, *a, **k)
        _Host._text_page_worker_args = _spy

    real_worker = W.TextPageWorker
    W.TextPageWorker = _RecWorker
    try:
        host = _Host()
        vcalls = []

        def vocab_resolver(path, page0):
            vcalls.append(int(page0))
            return [{"lemma": "text", "text": "text — 글", "rect": (60, 40, 90, 52)}]

        w = PresentationWindow(str(pa), 0, host, side_text_resolver=host._presentation_side_text,
                               side_vocab_resolver=vocab_resolver, side_panel=True, side_kind="text", side_pin=True)
        host._present = w

        # ----- D(L2) 쪽 열기 횟수: 줄을 받아 보관하는 _side_got 안에서만 문서의 load_page 를 센다 -----
        doc = w._doc.doc
        loads = {"n": 0, "in": False}
        real_load = doc.load_page
        real_got = w._side_got

        def _count_load(*a, **k):
            if loads["in"]:
                loads["n"] += 1
            return real_load(*a, **k)

        def _got(*a, **k):
            loads["in"] = True
            try:
                return real_got(*a, **k)
            finally:
                loads["in"] = False
        doc.load_page = _count_load
        w._side_got = _got

        # ----- B(M7) 색인 중 -----
        host._index_workers = [object()]
        w.resize(1000, 700); w.show(); spin(0.3)
        w._render(); spin(0.5)
        sp = w._side
        key0 = (str(pa), 0)
        chk(len(w._side_rows.get(key0) or []) == 30, "B 준비 — 색인 중에 p.1 줄을 받음")
        chk(made and made[-1][1].get("cached_only") is True, "B 준비 — 색인 중이라 cached_only", str(made[-1:]))
        chk(loads["n"] <= 2, "D 줄 30개(사각형 90) 받기에 쪽 열기 한두 번", str(loads["n"]))
        doc.load_page = real_load
        w._side_got = real_got

        # ----- A(M6) 같은 인자 -----
        pres_kw = dict(made[-1][1])
        n_help = host.helper_calls
        chk(n_help >= 1, "A 발표 패널 길이 공용 도우미를 부름", str(n_help))

        class _MV:
            _doc = w._doc

            def current_file(self):
                return str(pa)

            def current_page(self):
                return 0

        class _Tabs:
            def __init__(self, tp):
                self.tp = tp

            def currentWidget(self):
                return self.tp

        class _Host2(_Host):
            _photo_mode = False

            def __init__(self):
                super().__init__()
                self.main_view = _MV()
                self.search_tabs = _Tabs(self.text_panel)

            def _text_card_sync(self, *a):
                pass

            def _text_apply_sync(self):
                pass

            def _is_photo_path(self, p):
                return False

            def _on_text_rows(self, *a, **k):
                pass

        for name in ("_reload_text_panel", "_view_ocr_words"):
            setattr(_Host2, name, getattr(MainWindow, name))
        h2 = _Host2()
        h2._index_workers = [object()]
        h2._reload_text_panel(); spin(0.3)
        tp_kw = dict(made[-1][1])
        chk(h2.helper_calls >= 1, "A 텍스트 창 길도 같은 도우미를 부름", str(h2.helper_calls))
        strip = lambda kw: {k: v for k, v in kw.items() if k != "token"}
        chk(strip(tp_kw) == strip(pres_kw), "A 두 길의 일꾼 인자가 같음", str((strip(tp_kw), strip(pres_kw))))

        # ----- B(M7) 색인 끝 → 다시 받기 -----
        host._index_workers = None
        n0 = len(made)
        if hasattr(host, "_pres_side_after_index"):
            host._pres_side_after_index()
        spin(0.5)
        again = [m for m in made[n0:] if m[0] == 0]
        chk(again and again[-1][1].get("cached_only") is False, "B 색인이 끝나면 그 쪽 줄을 다시 받음(cached_only 거짓)",
            str(made[n0:]))

        # ----- C(M8) 단어장 공급자 -----
        chk(sp.kind() == "text", "C 준비 — 내용 텍스트")
        vcalls.clear()
        w._go(1); spin(0.4)
        w._go(2); spin(0.4)
        chk(not vcalls, "C 텍스트를 보는 동안 쪽을 넘겨도 단어장 공급자를 부르지 않음", str(vcalls))
        sp.set_kind("vocab"); spin(0.3)
        chk(2 in vcalls, "C 단어장으로 바꾸면 그 쪽 단어장을 받음", str(vcalls))
        sp.set_kind("text"); spin(0.2)

        # ----- D(L2) 보관 상한 -----
        cap = getattr(SP, "SIDE_KEEP_PAGES", 0)
        chk(cap > 0, "D 준비 — 상한 상수", str(cap))
        if cap > 0:
            for i in range(cap + 10):
                k = (str(root / ("x%d.pdf" % i)), 0)
                w._side_rows[k] = None
                w._side_got(k, [{"text": "a", "rect": (1, 2, 3, 4)}], True)
            chk(len(w._side_rows) <= cap and len(w._side_lines) <= cap and (str(root / "x0.pdf"), 0) not in w._side_rows,
                "D 쪽 보관은 최근 SIDE_KEEP_PAGES 쪽만", str((len(w._side_rows), len(w._side_lines))))

        # ----- D(L2) 같은 줄이면 currentChanged 없음 -----
        sig = {"n": 0}
        sp.currentChanged.connect(lambda: sig.__setitem__("n", sig["n"] + 1))
        sp.set_current(3); spin(0.05)
        n1 = sig["n"]
        sp._sync_kind(); spin(0.05)
        sp._paint_current(); spin(0.05)
        chk(n1 == 1 and sig["n"] == 1, "D 줄이 그대로면 currentChanged 를 다시 보내지 않음", str((n1, sig["n"])))
        w.close(); spin(0.3)
    finally:
        W.TextPageWorker = real_worker
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
