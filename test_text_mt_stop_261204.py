# -*- coding: utf-8 -*-
"""261204-1(텍스트 창 SOT §11.2·§11.6·§11.8): 번역창 메모리·CPU 점검에서 나온 다섯 가지.

A 실제 `TextPanel` — 기억에 없는 줄 여럿을 [번역] 으로 채우는 도중 [번역] 을 실제 마우스로 끄면 모델 호출이 줄 경계에서
  그치고 남은 줄은 `…`, 다시 켜면 남은 줄만 이어 채운다(이미 채운 줄은 모델에 다시 넘기지 않는다)
B 같은 패널을 통째로 숨겨도(다른 탭·오른쪽 창 닫음) 멈추고, 다시 보이면 이어 한다
C 두 배경 스레드의 `Engine` 이 같은 방향에서 같은 `Translator` 를 쓰고, 둘 다 놓으면 공용 자리에서 풀린다(②)
D 다시 배치 신호(`documentSizeChanged`) 열 번에 현재 줄 칠하기는 한 번(③)
E 일꾼의 5분 놓기 자리에서 단어장 용어 목록도 비운다(④)
F 환경설정 번역 기억 지우기 일꾼이 크기 재기에 실패해도 연결을 닫는다(⑤)
A·B·C 는 번역 모델이 있을 때만(없으면 SKIP 을 밝힌다). 수정 전 코드로 모두 실패한다.
"""
import os, sys, time, random, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QSizeF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_mt_stop_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "번역 멈춤", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    sys.stdout.flush()
    if not cond:
        fails.append(msg)


def pump(ms=0):
    t0 = time.perf_counter()
    while True:
        app.processEvents()
        if (time.perf_counter() - t0) * 1000 >= ms:
            break
        time.sleep(0.005)


def wait(cond, ms=30000):
    t0 = time.perf_counter()
    while (time.perf_counter() - t0) * 1000 < ms:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


from viewer.study import offline_mt as mt
from viewer.widgets import translate_pane as tpm
from viewer.widgets.text_panel import TextPanel

have_models = mt.engine_importable() and all(mt.model_ready(p) for p in mt.PAIRS)

# 모델 호출 세기 — 실제 `_raw` 를 감싸 넘긴 문장을 남긴다
SENT: list = []
_raw0 = mt.Engine._raw


def _raw_count(self, pair, sents, nbest=1):
    SENT.extend(sents)
    return _raw0(self, pair, sents, nbest)


mt.Engine._raw = _raw_count

WORDS = ["asphalt", "binder", "aggregate", "subgrade", "pavement", "mixture", "bridge", "culvert", "drainage",
         "concrete", "shoulder", "overlay", "sealant", "embankment", "gravel", "membrane"]
rnd = random.Random(os.getpid() ^ int(time.time()))


def fresh_rows(n):
    """번역 기억(메모리·DB)에 없을 줄 — 낱말·숫자를 섞는다."""
    out = []
    for _ in range(n):
        a, b = rnd.sample(WORDS, 2)
        out.append({"text": "The %s layer near station %d showed %s cracking after %d loading cycles."
                    % (a, rnd.randint(100000, 999999), b, rnd.randint(1000, 99999)), "style": "body"})
    return out


def pending(tp):
    return sum(1 for o in tp.tr_pane._out if o == tpm.PENDING)


if not have_models:
    print("SKIP - A·B·C 번역 멈춤·이어 하기·모델 함께 쓰기 — 번역 모델(public\\mt)·엔진이 없다(텍스트 창 SOT §11.4)")
else:
    tp = TextPanel()
    tp.resize(1200, 700)
    tp.show()
    pump(50)
    if tp.translate_enabled():
        QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton)
        pump(20)
    # ── A [번역] 끄기 ──
    rows = fresh_rows(24)
    tp.set_page("a.pdf", 0, [dict(r) for r in rows])
    pump(50)
    QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton)          # 켬
    ok = wait(lambda: pending(tp) <= len(rows) - 2, 60000)           # 두 줄쯤 채워질 때까지
    chk(ok and tp.tr_pane.isVisible(), "A 켜면 배경에서 채우기 시작", str(pending(tp)))
    QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton)          # 끔
    pump(10)
    chk(not tp.tr_pane.isVisible(), "A 끄면 번역창이 숨는다")
    pump(1500)                                                       # 하던 줄 하나는 끝낼 수 있다
    n_off = len(SENT)
    pump(2500)
    left = pending(tp)
    chk(len(SENT) == n_off, "A 끈 뒤 모델 호출이 그친다(하던 쪽을 끝까지 돌지 않는다)",
        "끈 뒤 %d → %d" % (n_off, len(SENT)))
    chk(left >= len(rows) // 2, "A 남은 줄은 … 로 남는다", "남은 %d / %d" % (left, len(rows)))
    # 줄마다 다른 역 번호(6자리)로 알아본다 — 단어장 용어는 자리표시로 바뀌어 모델 입력 글이 원문과 다를 수 있다
    done_nums = {r["text"].split()[5] for r, o in zip(rows, tp.tr_pane._out) if o != tpm.PENDING}
    mark = len(SENT)
    QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton)          # 다시 켬
    ok = wait(lambda: pending(tp) == 0, 90000)
    again = [s for s in SENT[mark:] if any(n in s for n in done_nums)]
    chk(ok, "A 다시 켜면 남은 줄을 이어 채운다", str(pending(tp)))
    chk(not again, "A 이미 채운 줄은 모델에 다시 넘기지 않는다", str(again[:3]))

    # ── B 패널째 숨김(다른 탭) ──
    rows = fresh_rows(24)
    tp.set_page("a.pdf", 1, [dict(r) for r in rows])
    ok = wait(lambda: pending(tp) <= len(rows) - 2, 60000)
    chk(ok, "B 새 쪽을 채우기 시작", str(pending(tp)))
    tp.hide()
    pump(1500)
    n_off = len(SENT)
    pump(2500)
    chk(len(SENT) == n_off, "B 텍스트 창을 숨기면(다른 탭) 모델 호출이 그친다", "숨긴 뒤 %d → %d" % (n_off, len(SENT)))
    chk(pending(tp) > 0, "B 남은 줄은 … 로 남는다")
    tp.show()
    ok = wait(lambda: pending(tp) == 0, 90000)
    chk(ok, "B 다시 보이면 이어 채운다", str(pending(tp)))
    tp.tr_pane.shutdown()
    pump(50)
    tp.close()

    # ── C 모델 하나 ──
    box, barrier = {}, threading.Barrier(2)

    def _bg(k):
        e = mt.Engine(memory=None)
        barrier.wait(30)
        box[k] = e._load("en-ko")[0]
        box["e%d" % k] = e
    ths = [threading.Thread(target=_bg, args=(k,)) for k in (1, 2)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(120)
    chk(box.get(1) is not None and box.get(1) is box.get(2), "C 두 Engine 이 같은 방향에서 같은 Translator 를 쓴다",
        "%r / %r" % (id(box.get(1)), id(box.get(2))))
    try:
        refs = mt.shared_pairs().get("en-ko")
    except AttributeError:
        refs = None
    chk(refs == 2, "C 공용 자리 참조 수 2", str(refs))
    box["e1"].unload()
    box["e2"].unload()
    try:
        left = mt.shared_pairs()
    except AttributeError:
        left = None
    chk(left == {}, "C 둘 다 놓으면 공용 자리에서 풀린다", str(left))

# ── D 다시 칠하기 모음 ──
pane = tpm.TranslatePane()
pane.resize(500, 400)
pane.show()
pump(50)
calls = []
pane._paint_current = lambda reveal=True: calls.append(reveal)
lay = pane.view.document().documentLayout()
for _ in range(10):
    lay.documentSizeChanged.emit(QSizeF(100, 100))
pump(50)
chk(len(calls) == 1, "D 다시 배치 신호 열 번에 현재 줄 칠하기 한 번", str(len(calls)))
pane.close()

# ── E 5분 놓기에서 용어도 ──


class _DummyEngine:
    memory = None
    unloads = 0

    def unload(self):
        _DummyEngine.unloads += 1


w = tpm._MtWorker()
w._engine = _DummyEngine()
w._terms, w._terms_at = [("pavement", "포장")], time.monotonic()
old_idle = mt.IDLE_UNLOAD_S
mt.IDLE_UNLOAD_S = 0.2
th = threading.Thread(target=w.run)
th.start()
time.sleep(0.6)
w.stop()
th.join(10)
mt.IDLE_UNLOAD_S = old_idle
chk(_DummyEngine.unloads >= 1 and w._terms == [] and w._terms_at == 0.0,
    "E 오래 쉬면 모델과 함께 단어장 용어 목록도 놓는다", "%r %r" % (w._terms, w._terms_at))

# ── F 지우기 일꾼이 실패해도 닫기 ──
from viewer.study import mt_memory
from viewer.widgets import settings_dialog as sd


class _FakeMem:
    closed = False

    def clear(self):
        return True

    def size_bytes(self):
        raise OSError("디스크 오류(검사)")

    def close(self):
        _FakeMem.closed = True


old_default = mt_memory.default
mt_memory.default = lambda: _FakeMem()
try:
    got = []
    wk = sd._MtMemoryClearWorker()
    wk.done.connect(lambda size, ok: got.append((size, ok)))
    wk.run()
finally:
    mt_memory.default = old_default
chk(_FakeMem.closed, "F 크기 재기가 실패해도 지우기 일꾼이 연결을 닫는다")
chk(bool(got), "F 그래도 끝 신호는 보낸다", str(got))

mt.Engine._raw = _raw0
print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
