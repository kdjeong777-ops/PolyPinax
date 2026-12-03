# -*- coding: utf-8 -*-
"""261202-1(텍스트 창 SOT §11): 텍스트 창 오른쪽 번역창 — 내부 번역(오프라인, API 없음).

A 순수 함수 — 문장 나누기·방향·옮길 글 판정·용어 찾기(덮인 짧은 용어 빼기)·자리표시·조사·후보로 바꾸기
B `Engine` 을 메인 스레드에서 부르면 예외(응답성 SOT §4.8)
C 실제 `TextPanel` — [번역] 을 마우스로 눌러 켜면 배경에서 줄 차례로 채워진다(모델이 없으면 SKIP 을 밝힌다),
  숫자 줄은 그대로, 줄 수 같음, ↓ 키로 고른 줄이 번역 쪽에 칠해짐, 줄을 키보드로 고치면 그 줄만 다시,
  쪽을 잇달아 바꾸면 앞 쪽 번역이 남지 않음, 번역하는 동안 메인 이벤트 루프 정지 < 1초, 끄면 번역하지 않음
D 실제 MainWindow — 설정 두 키가 저장 묶음에 남고 설정 적용(허용 목록)을 지나도 남는다
"""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_translate_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "번역창", echo=False)   # 검사 작성 SOT §14.7.2 의 6 — 뜻밖의 모달은 닫고 알린다

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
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

# ── A 순수 함수 ──
s = mt.split_sentences("See Fig. 3 for details. The value e.g. 3 mm is used. Next one! 다음 문장입니다. 끝.")
chk(s == ["See Fig. 3 for details.", "The value e.g. 3 mm is used.", "Next one!", "다음 문장입니다.", "끝."],
    "A 문장 나누기 — 약어(Fig.·e.g.) 뒤에서는 자르지 않는다", str(s))
chk(mt.detect_pair(["Hello world", "안녕"]) == "en-ko" and mt.detect_pair(["안녕하세요 반갑", "ok"]) == "ko-en"
    and mt.detect_pair(["123"]) == "", "A 방향 — 많은 글자 쪽 / 글자 없으면 ''")
chk(not mt.needs_translation("123 | 45", "en-ko") and mt.needs_translation("Table 1", "en-ko")
    and not mt.needs_translation("표 1", "en-ko") and mt.needs_translation("표 1", "ko-en"),
    "A 옮길 글 판정 — 숫자뿐·이미 목표 언어뿐인 줄은 그대로")
TERMS = [("reclaimed asphalt pavement", "재생 아스팔트 포장"), ("asphalt pavement", "아스팔트 포장"),
         ("tack coat", "택코트"), ("rutting", "소성변형"), ("compaction", "다짐")]
f = mt.terms_in("Tack coats and rutting of reclaimed asphalt pavement.", TERMS, "en-ko")
chk([d for _s, d in f] == ["재생 아스팔트 포장", "택코트", "소성변형"],
    "A 용어 찾기 — 긴 것부터, 덮인 짧은 용어(asphalt pavement)는 뺀다, 복수형도", str(f))
p, slots = mt.protect("Tack coats and rutting of reclaimed asphalt pavement.", f, "en-ko")
chk(p == "ZQXB and ZQXC of ZQXA." and slots == {"ZQXA": "재생 아스팔트 포장", "ZQXB": "택코트", "ZQXC": "소성변형"},
    "A 자리표시 — 약어 꼴", p)
r = mt.restore("ZQXB는 ZQXC을 ZQXA가 막는다", slots, "en-ko")
chk(r == "택코트는 소성변형을 재생 아스팔트 포장이 막는다", "A 되돌리기 + 조사 받침 맞추기(는·을·이)", str(r))
chk(mt.restore("ZQXB는 ZQXA가", slots, "en-ko") is None, "A 자리표시가 하나라도 사라지면 None")
chk(mt._fix_josa("다짐", "로 한다") == "으로 한다" and mt._fix_josa("공극률", "으로") == "로"
    and mt._fix_josa("포장", "이다") == "이다" and mt._fix_josa("택코트", "이 있다") == "가 있다",
    "A 조사 — 으로/로(ㄹ 받침은 로), '이다' 는 건드리지 않음")
o = mt.apply_terms("압정 외투는 바른다", [("tack coat", "택코트")], {"tack coat": ("택 코트", "압정 외투")}, "en-ko")
chk(o == "택코트는 바른다", "A 후보 중 문장에 나온 꼴을 사전 말로", o)
o = mt.apply_terms("다른 말은 바른다", [("tack coat", "택코트")], {"tack coat": ("압정 외투",)}, "en-ko")
chk(o == "다른 말은 바른다", "A 못 찾으면 문장을 그대로 둔다", o)

# ── B 메인 스레드에서 Engine 금지 ──
try:
    mt.Engine().translate_text("Hello world.", "en-ko")
    chk(False, "B 메인 스레드에서 Engine 을 부르면 예외")
except RuntimeError:
    chk(True, "B 메인 스레드에서 Engine 을 부르면 예외")
except Exception as e:
    chk(False, "B 메인 스레드에서 Engine 을 부르면 예외", type(e).__name__)

# ── C 실제 TextPanel ──
from viewer.widgets.text_panel import TextPanel
from viewer.widgets import translate_pane as tpm
have_models = mt.engine_importable() and all(mt.model_ready(p) for p in mt.PAIRS)
tp = TextPanel()
tp.resize(1200, 700)
tp.show()
pump(50)
ROWS_A = [
    {"text": "Rutting resistance was evaluated using the Hamburg wheel tracking test.", "style": "body"},
    {"text": "12.5 | 4.0 | 3.2", "style": "body", "kind": "table"},
    {"text": "Mixtures containing reclaimed asphalt pavement exhibited lower rut depths.", "style": "body"},
    {"text": "The dynamic modulus decreases as the temperature increases.", "style": "body"},
]
ROWS_B = [{"text": "Before compaction, the surface shall be cleaned.", "style": "body"},
          {"text": "Cores shall be taken at locations designated by the engineer.", "style": "body"}]
chk(not tp.tr_pane.isVisible(), "C 처음에는 번역창이 숨어 있다(기본 꺼짐)")
tp.set_page("a.pdf", 0, [dict(r) for r in ROWS_A])
pump(400)
chk(tp.tr_pane._rows == [], "C 꺼져 있으면 쪽을 받아도 번역하지 않는다", str(tp.tr_pane._rows))

QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton)
pump(20)
chk(tp.translate_enabled() and tp.tr_pane.isVisible(), "C [번역] 을 누르면 오른쪽 번역창이 보인다")
doc = tp.tr_pane.view.document()
chk(doc.blockCount() == len(ROWS_A), "C 번역창 블록 수 = 원문 줄 수", str(doc.blockCount()))
if not have_models:
    print("SKIP - C 번역 채우기·줄 맞춤·고침·쪽 바꾸기 — 번역 모델(public\\mt)·엔진이 없다(텍스트 창 SOT §11.4)")
else:
    # 메인 정지 재기 — 번역하는 동안 20ms 타이머 틈
    gaps, last = [], [time.perf_counter()]

    def _tick():
        now = time.perf_counter()
        gaps.append(now - last[0])
        last[0] = now
    tick = QTimer(); tick.setInterval(20); tick.timeout.connect(_tick); tick.start()
    ok = wait(lambda: all(o != tpm.PENDING for o in tp.tr_pane._out), 60000)
    tick.stop()
    out = list(tp.tr_pane._out)
    chk(ok, "C 배경에서 모든 줄이 채워진다", str(out))
    chk(sum(1 for o in out if any("가" <= c <= "힣" for c in o)) == 3, "C 영어 줄 셋이 한국어로", str(out))
    chk(out[1] == "12.5 | 4.0 | 3.2", "C 숫자뿐인 표 줄은 그대로", out[1])
    chk(max(gaps or [0]) < 1.0, "C 번역하는 동안 메인 정지 < 1초", "%.3f" % max(gaps or [0]))
    chk(tp.tr_pane.thread_running(), "C 번역은 배경 스레드(run_in_thread)")
    from PyQt6.QtGui import QTextCursor

    def click_row(i):
        """원문 칸에서 줄 i 의 첫 글자 자리를 실제 마우스로 누른다(긴 줄은 접혀 ↓ 가 화면 줄 단위라 쓰지 않는다)."""
        blk = tp.edit.document().findBlockByNumber(i)
        r = tp.edit.cursorRect(QTextCursor(blk))
        QTest.mouseClick(tp.edit.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         r.center())
        pump(20)
    tp.edit.setFocus()
    click_row(2)
    sels = tp.tr_pane.view.extraSelections()
    chk(tp.current_line() == 2 and sels and {s_.cursor.blockNumber() for s_ in sels} == {2},   # 261203-5: 화면 줄마다 하나
        "C 원문 셋째 줄을 누르면 번역 쪽 셋째 블록이 칠해진다", str([s_.cursor.blockNumber() for s_ in sels]))
    # 넷째 줄 끝에서 글을 쳐서 고치면 그 줄만 다시
    click_row(3)
    QTest.keyClick(tp.edit, Qt.Key.Key_End)
    before = list(tp.tr_pane._out)
    QTest.keyClicks(tp.edit, " It is important.")
    pump(50)
    chk(tp.tr_pane._out[3] == before[3], "C 치는 동안에는 기다린다(0.8초 뒤)")
    ok = wait(lambda: tp.tr_pane._out[3] not in (before[3], tpm.PENDING), 20000)
    chk(ok and tp.tr_pane._out[:3] == before[:3], "C 고친 줄만 다시 번역", str(tp.tr_pane._out))
    # 쪽을 잇달아 바꾸면 마지막 쪽만
    tp.set_page("a.pdf", 1, [dict(r) for r in ROWS_A])
    tp.set_page("a.pdf", 2, [dict(r) for r in ROWS_B])
    ok = wait(lambda: len(tp.tr_pane._out) == 2 and all(o != tpm.PENDING for o in tp.tr_pane._out), 30000)
    pump(300)
    chk(ok and tp.tr_pane.view.document().blockCount() == 2, "C 쪽을 잇달아 바꾸면 마지막 쪽 번역만 남는다",
        str(tp.tr_pane._out))
    # 끄면 번역하지 않는다
    QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton)
    pump(20)
    rows_before = list(tp.tr_pane._rows)
    tp.set_page("a.pdf", 3, [dict(r) for r in ROWS_A])
    pump(300)
    chk(not tp.tr_pane.isVisible() and tp.tr_pane._rows == rows_before, "C 끄면 숨고 새 쪽을 번역하지 않는다")
    # 모델이 스스로 </s> 를 붙이면(config add_source_eos) 또 붙이지 않는다 — 두 번 붙이면 번역이 무너졌다(261202-1 실측)
    import json, threading
    box = {}

    def _bg():
        e = mt.Engine()
        box["eos"] = e._load("en-ko")[3]
    th = threading.Thread(target=_bg); th.start(); th.join(60)
    cfg = json.loads((mt.model_dir("en-ko") / "config.json").read_text(encoding="utf-8"))
    chk(box.get("eos") == ([] if cfg.get("add_source_eos") else ["</s>"]),
        "C 원문 끝 </s> 는 모델 설정대로 한 번만", "%r / add_source_eos=%r" % (box.get("eos"), cfg.get("add_source_eos")))
qth = tp.tr_pane._qthread
tp.tr_pane.shutdown()
pump(50)
try:
    stopped = qth is None or not qth.isRunning()
except RuntimeError:
    stopped = True                                  # 끝나 지워졌다(run_in_thread 의 deleteLater)
chk(tp.tr_pane._thread is None and stopped, "C 끝낼 때 일꾼을 멈추고 스레드가 끝난다")
tp.close()

# ── D 설정 ──
import test_fixtures as fx
fx.autotag_off()
from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1200, 800); mw.show(); pump(100)
mw.text_panel.set_translate_direction("ko-en")
mw.text_panel.set_translate_enabled(True)
snap = mw._text_prefs_snapshot()
chk(snap.get("text_translate") is True and snap.get("text_translate_dir") == "ko-en", "D 저장 묶음에 두 키",
    str({k: snap.get(k) for k in ("text_translate", "text_translate_dir")}))
mw._apply_prefs(dict(mw._prefs))
chk(mw._prefs.get("text_translate") is True and mw._prefs.get("text_translate_dir") == "ko-en",
    "D 설정 적용(허용 목록)을 지나도 남는다")
mw.text_panel.set_translate_enabled(False)
mw.text_panel.tr_pane.shutdown()

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for x in fails:
    print(" -", x)
sys.stdout.flush()
os._exit(1 if fails else 0)
