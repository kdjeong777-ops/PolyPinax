# -*- coding: utf-8 -*-
"""261211-35(영상·음성 SOT §1.7·§1.10 표, 응답성 SOT §4.4, 전체 SOT 점검 261211-33 K2·K3·K6·K9): 본문 읽기 줄 뽑기.

실제 창·실제 ▶ 단추로, 머리말·꼬리말이 든 3쪽 PDF(이 검사가 만든다 — 0쪽은 표뿐, 1·2쪽은 본문).
  A 창 길이 빈 쪽(표만 있어 '표·그림 생략' 으로 빠짐) — 날 글자층으로 물러서 표 칸·머리말을 읽지 않는다
  B 텍스트 창을 닫은 채 읽기 — 메인 스레드에서 `panel_rows` 0번(일꾼이 뽑는다), 그래도 본문을 읽는다
  C '전체' 로 읽으면 다음 쪽 줄을 미리 뽑는다(1쪽을 다 읽기 전에 2쪽 `panel_rows` 가 시작)
  D 자연 음성 캐시 — 넘칠 때 대기열의 조각도 차례(`_order`)에 남아, 캐시와 차례가 같은 키·상한 안
  E 주석의 옛 절 번호(응답성 SOT §4.8)·'Supertonic speed' 없음
수정 전 코드: A·B·C·D·E 실패."""
import os, sys, tempfile, shutil, time, threading, inspect

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_read_rows_bg_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []
HERE = os.path.dirname(os.path.abspath(__file__))


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SAY_S = 0.25


class TimedTts:
    def __init__(self):
        self.said = []
        self._until = 0.0

    def available(self):
        return True

    def speak_reading(self, text):
        self.said.append((time.time(), text))
        self._until = time.time() + SAY_S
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


def wait_until(cond, budget=6.0):
    t0 = time.time()
    while time.time() - t0 < budget:
        QTest.qWait(30)
        if cond():
            return True
    return False


HEAD = "Road Manual Running Header"
BODY = {1: ["Kilo lima mike november oscar.", "Papa quebec romeo sierra tango."],
        2: ["Uniform victor whiskey xray yankee.", "Zulu alpha bravo charlie delta."]}


def build(dst):
    d = fitz.open()
    for k in range(3):
        pg = d.new_page(width=595, height=842)
        pg.insert_text((72, 40), HEAD, fontsize=9)
        pg.insert_text((290, 815), "- %d -" % (k + 1), fontsize=9)
        if k == 0:                                  # 표뿐인 쪽
            x = [80.0, 230.0, 380.0, 515.0]
            y = [160.0, 182.0, 204.0, 226.0]
            for yy in y:
                pg.draw_line(fitz.Point(x[0], yy), fitz.Point(x[-1], yy))
            for xx in x:
                pg.draw_line(fitz.Point(xx, y[0]), fitz.Point(xx, y[-1]))
            for r in range(3):
                for c in range(3):
                    pg.insert_text((x[c] + 6, y[r] + 15), "Cell r%dc%d" % (r, c), fontsize=9)
        else:
            pg.insert_text((72, 110), BODY[k][0], fontsize=12)
            pg.insert_text((72, 300), BODY[k][1], fontsize=12)
    d.save(dst); d.close()


def bad(texts):
    return [s for s in texts if "Cell" in s or "Header" in s or "- 1 -" in s or "[표" in s]


# panel_rows 를 부른 스레드·쪽·시각
from viewer import text_extract2 as tx
_orig_pr = tx.panel_rows
calls = []


def _spy(doc_path, page, **kw):
    calls.append((threading.current_thread() is threading.main_thread(), int(page), time.time()))
    return _orig_pr(doc_path, page, **kw)


tx.panel_rows = _spy

root = tempfile.mkdtemp(prefix="polypdf_readrows_")
mw = None
try:
    src = os.path.join(root, "doc.pdf")
    build(src)
    import test_fixtures as _fx
    _fx.tts_sapi_only()
    _fx.autotag_off()
    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    _fx.autotag_off(mw)
    sapi = TimedTts()
    mw._study_get_tts = lambda: sapi
    mw._maybe_offer_ocr = lambda *a, **k: False
    mw._load_main(HistoryItem(src, 0, "", "bookmark"), sync=True); QTest.qWait(400)
    _fx.wait_main_open()
    ra = mw.read_aloud
    tp = mw.text_panel

    def set_mode(name):
        for a in mw.btn_read.menu().actions():
            if a.isCheckable() and a.text() == name:
                a.trigger()

    def read_from(page, mode, budget=10.0):
        set_mode(mode)
        mw.main_view.go_to_page(page); QTest.qWait(300)
        n, c0 = len(sapi.said), len(calls)
        QTest.mouseClick(mw.btn_read, Qt.MouseButton.LeftButton); app.processEvents()
        wait_until(lambda: not ra.is_active(), budget)
        ra.stop(); QTest.qWait(150)
        return sapi.said[n:], calls[c0:]

    chk(tp.cb_omit.isChecked(), "준비 — 텍스트 창 '표·그림 생략' 기본 켬")
    chk(mw._text_panel_shown() is None, "준비 — 텍스트 창은 열지 않았다")

    # ---- A 창 길이 빈 쪽 ----
    said, _c = read_from(0, "1회")
    texts = [t for _t, t in said]
    chk(not bad(texts), "A 표뿐인 쪽 — 표 칸·머리말을 읽지 않는다(날 글자층으로 물러서지 않음)", str(texts[:4]))

    # ---- B 창을 닫은 채 — 메인에서 panel_rows 0번 ----
    said, cs = read_from(1, "1회")
    texts = [t for _t, t in said]
    chk(any(t.startswith("Kilo") for t in texts) and any(t.startswith("Papa") for t in texts),
        "B 본문을 읽는다", str(texts))
    chk(cs and not any(m for m, _p, _t in cs), "B 메인 스레드에서 panel_rows 0번(일꾼이 뽑는다)",
        str([(m, p) for m, p, _t in cs]))

    # ---- C '전체' — 다음 쪽 미리 받기 ----
    said, cs = read_from(1, "전체", budget=15.0)
    texts = [t for _t, t in said]
    t_papa = [ts for ts, t in said if t.startswith("Papa")]
    t_p2 = [ts for m, p, ts in cs if p == 2]
    chk(any(t.startswith("Uniform") for t in texts), "C 2쪽까지 읽는다", str(texts))
    chk(t_papa and t_p2 and min(t_p2) < t_papa[0] + SAY_S, "C 1쪽을 다 읽기 전에 2쪽 줄을 미리 뽑기 시작",
        (t_papa[:1], t_p2[:1]))
    chk(not any(m for m, _p, _t in cs), "C 메인 스레드에서 panel_rows 0번", str([(m, p) for m, p, _t in cs]))
finally:
    tx.panel_rows = _orig_pr
    try:
        mw.read_aloud.stop()
    except Exception:
        pass

# ---- D 자연 음성 캐시 고아 키 ----
from viewer.study import neural_tts as nt
r = nt.NeuralReader.__new__(nt.NeuralReader)
r._cache, r._order, r._pending, r._queue = {}, [], {}, []
r._feed = lambda: None
keys = [("t%d" % i,) for i in range(nt.CACHE_MAX + 3)]
r._queue = [keys[0]]                 # 지금 문장의 첫 조각 — 아직 재생 전
for k in keys:
    r._on_ready(k, b"\0\0")
r._queue = []                        # 그 문장이 끝났다
for i in range(3):
    r._on_ready(("u%d" % i,), b"\0\0")
chk(set(r._cache) == set(r._order), "D 캐시와 차례가 같은 키(고아 키 없음)",
    (len(r._cache), len(r._order), [k for k in r._cache if k not in r._order]))
chk(len(r._cache) <= nt.CACHE_MAX, "D 대기열이 빈 뒤 캐시는 상한 안", len(r._cache))

# ---- E 주석 ----
s = inspect.getsource(nt)
chk("§4.8" not in s, "E neural_tts 에 옛 절 번호 '응답성 SOT §4.8' 없음")
chk("Supertonic speed(0.6~1.6)" not in s, "E rate_to_speed 설명이 엔진 속도가 아니라 배율")

try:
    guard.uninstall()
except Exception:
    pass
shutil.rmtree(root, ignore_errors=True)
print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
