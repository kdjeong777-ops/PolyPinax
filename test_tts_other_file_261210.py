# -*- coding: utf-8 -*-
"""261210-7(영상·음성 SOT §1.3 '다른 파일을 열면'): 읽다가 다른 파일을 열면 읽기를 멈춘다.

사용자 원문: "읽다가 다른 파일을 열면 읽기를 중단하도록 수정해"
실제 창·실제 열기 길(`_load_main` — 책갈피·최근·끌어 놓기·다른 창 넘김이 지나는 한 곳, 데운 뒤 열기 포함)로 본다.
  A 읽는 중 처음 보는 PDF 를 연다(데우기 길) → 여는 그 순간 읽기가 멈춘다(데우는 동안 읽던 소리가 이어지지 않는다), 열린 뒤에도 멈춘 채
  B 같은 파일을 다시 연다(저장 뒤 다시 열기와 같은 길) → 멈추지 않는다
  C 다시 읽다가 다른 PDF 를 곧바로 연다(sync) → 멈춘다
수정 전 코드로 A 실패(데우는 동안 계속 읽었다 — 종전 멈춤은 데운 뒤 `_load_main_now` 에서 단어장 파일과만 견줬다).
261211-64: 읽기 시작은 첫 소리까지 조건으로 기다린다(300ms 고정 대기는 배경 줄 뽑기가 늦으면 '준비' 가 흔들렸다 —
줄 뽑기 일꾼에 1초 지연을 넣으면 종전 검사는 실패, 이 검사는 통과)."""
import os, sys, tempfile, shutil, time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_tts_other_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


class TimedTts:
    def __init__(self):
        self.said = []
        self._until = 0.0

    def available(self):
        return True

    def speak_reading(self, text):
        self.said.append(text)
        self._until = time.time() + 5.0
        return True

    def speak(self, text, lang="eng", queue=False):
        return self.speak_reading(text)

    def is_speaking(self):
        return time.time() < self._until

    def saw_speaking(self):
        return True

    def stop(self):
        self._until = 0.0

    def __getattr__(self, name):
        return lambda *a, **k: None


root = tempfile.mkdtemp(prefix="polypdf_ttsother_")
try:
    paths = []
    for nm in ("A", "B"):
        p = os.path.join(root, nm + ".pdf")
        d = fitz.open()
        pg = d.new_page(width=595, height=842)
        for j in range(4):
            pg.insert_text((72, 110 + 40 * j), "File %s sentence %d is here." % (nm, j + 1), fontsize=12)
        d.save(p); d.close()
        paths.append(p)
    A, B = paths

    import test_fixtures as _fx
    _fx.tts_sapi_only()
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    sapi = TimedTts()
    mw._study_get_tts = lambda: sapi
    mw._maybe_offer_ocr = lambda *a, **k: False
    ra = mw.read_aloud

    def open_(p, sync=False):
        mw._load_main(HistoryItem(p, 0, "", "bookmark"), sync=sync)
        t0 = time.time()
        while time.time() - t0 < 8 and os.path.normcase(str(mw.main_view.current_file() or "")) != os.path.normcase(p):
            QTest.qWait(30)
        QTest.qWait(200)

    def start():
        # 261211-64: 첫 소리까지 조건으로 기다린다 — 줄 뽑기가 배경 일꾼이라(261211-35) 병렬 부하에서 300ms 고정 대기를 넘겼다
        #   (검사 작성 SOT '고정 대기' — 조건을 기다린다, 상한은 넉넉히)
        n0 = len(sapi.said)
        mw.btn_read.click(); app.processEvents()
        t0 = time.time()
        while time.time() - t0 < 10 and len(sapi.said) <= n0:
            QTest.qWait(30)

    open_(A, sync=True)
    start()
    chk(ra.is_active() and sapi.said and "File A" in sapi.said[-1], "준비 — A 를 읽는 중", str(sapi.said[-1:]))

    from viewer.workers import is_warm
    chk(not is_warm(B), "준비 — B 는 처음 보는 PDF(데우기 길)")
    mw._load_main(HistoryItem(B, 0, "", "bookmark"))
    chk(not ra.is_active(), "A 처음 보는 PDF(B)를 여는 그 순간 읽기가 멈춘다(데우는 동안 읽지 않는다)", "active=%s" % ra.is_active())
    t0 = time.time()
    while time.time() - t0 < 8 and os.path.normcase(str(mw.main_view.current_file() or "")) != os.path.normcase(B):
        QTest.qWait(30)
    QTest.qWait(200)
    chk(not ra.is_active() and os.path.normcase(str(mw.main_view.current_file())) == os.path.normcase(B),
        "A B 가 열린 뒤에도 멈춘 채", "active=%s" % ra.is_active())

    open_(A)
    start()
    n = len(sapi.said)
    open_(A)                                   # 같은 파일 다시 열기(저장 뒤 다시 열기와 같은 길)
    chk(ra.is_active(), "B 같은 파일을 다시 열면 멈추지 않는다", "active=%s" % ra.is_active())

    open_(B, sync=True)
    chk(not ra.is_active(), "C 다른 PDF 를 곧바로(sync) 열어도 멈춘다", "active=%s" % ra.is_active())
finally:
    try:
        mw.read_aloud.stop()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
