# -*- coding: utf-8 -*-
"""261211-93 번역 말투 (PDF 번역·요약 SOT §7.1 · 텍스트 창 SOT §11.1 '말투').

① 따옴표 밖은 늘 평서문 ② 소설 대사는 한 덩이 안에서 한 말투 ③ 소설이 아니면 따옴표 안도 평서문 —
가짜 보고서·소설 줄로 판정·고침, Claude 지시문·받은 번역, 실제 번역창 `_MtWorker`·`TranslatePane._kick`·Word 저장 길·mp3 길
(엔진은 가짜 — 모델이 낳는 `-습니다` 체를 그대로 돌려준다). 수정 전 코드로 실패(`ko_style` 없음·말투 고침 없음).
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

FAILS = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(info)) if (info and not cond) else ""))
    if not cond:
        FAILS.append(name)


NOVEL = ['"Where are you going?" she asked.', "He looked at the road for a long time.",
         '"I am going home," he said. "It is late."', "The rain kept falling on the old house.",
         '"Wait for me!" she cried.', "They walked together in silence."]
REPORT = ['The term "binder" refers to asphalt cement.', "Rutting is measured in millimetres.",
          'The so-called "Superpave" method was used.', "Table 3 shows the results.",
          "The samples were compacted at 150 degrees."]

# ── 순수 함수 ──
from viewer.study import ko_style as K  # noqa: E402

check("소설 판정 — 대사 줄이 많은 서사", K.is_novel(NOVEL))
check("소설 판정 — 용어를 따옴표로 묶은 보고서는 아님", not K.is_novel(REPORT))
check("보고서 — 그림 6입니다 → 이다", K.fix("그림 6입니다.") == "그림 6이다.", K.fix("그림 6입니다."))
s = K.fix("결과를 측정합니다. 값이 정확합니다! 시료가 필요합니다.")
check("보고서 — 동사 -한다·형용사 -하다", s == "결과를 측정한다. 값이 정확하다! 시료가 필요하다.", s)
s = K.fix("이 방법은 적합하지 않습니다. 균열이 생기지 않습니다.")
check("보고서 — 앞이 형용사면 않다, 동사면 않는다", s == "이 방법은 적합하지 않다. 균열이 생기지 않는다.", s)
s = K.fix('그는 "작업을 마쳤습니다."라고 썼습니다.', novel=False)
check("규칙 ③ — 소설이 아니면 따옴표 안도 평서", s == '그는 "작업을 마쳤다."라고 썼다.', s)
s = K.fix("값을 확인하십시오. 다음 장을 보세요.")
check("보고서 — 십시오·세요 → 라", s == "값을 확인하라. 다음 장을 보라.", s)
s = K.fix('"어디 가요?" 그녀가 물었습니다.', novel=True)
check("규칙 ①② — 소설: 밖은 평서, 대사는 그대로", s == '"어디 가요?" 그녀가 물었다.', s)
s = K.fix('"집에 갑니다," 그가 말했습니다. "늦었어요. 빨리 가요."', novel=True)
check("규칙 ② — 한 대사 덩이는 가장 많은 말투(해요)로", s == '"집에 가요," 그가 말했다. "늦었어요. 빨리 가요."', s)
s = K.fix('“작업을 끝냈습니다. 이제 돌아가요. 내일 다시 옵니다.”', novel=True)
check("규칙 ② — 둥근 따옴표 안 합쇼체가 많으면 합쇼체로", s == "“작업을 끝냈습니다. 이제 돌아갑니다. 내일 다시 옵니다.”", s)
st = K.row_styles(['He said, "I will', "go home now.", 'It is late," and left.', "Next line."])
check("줄을 넘는 따옴표 — 둘째·셋째 줄은 따옴표 안에서 시작", [x[1] for x in st] == [False, True, True, False], st)
s = K.fix("집에 갑니다,” 그가 말했습니다.", novel=True, in_quote=True)
check("따옴표 안에서 시작한 줄 — 닫힌 뒤만 평서", s == "집에 갑니다,” 그가 말했다.", s)
once = K.fix('"집에 갑니다," 그가 말했습니다. "늦었어요."', novel=True)
check("두 번 고쳐도 같다", K.fix(once, novel=True) == once, once)
check("한글 없는 글은 그대로", K.fix("Hello world.") == "Hello world.")

# ── Claude ──
from viewer.study import translate_api as ta  # noqa: E402

t0 = ta._system(None)[0]["text"]
t1 = ta._system(None, True)[0]["text"]
check("Claude 지시문 — 보고서는 따옴표 안도 높임말 금지", "평서문" in t0 and "따옴표 안의 문장도" in t0, t0[-120:])
check("Claude 지시문 — 소설은 대사만 높임 허용·한 대사 안 통일", "대사" in t1 and "통일" in t1, t1[-160:])


class _Stream:
    def __init__(self, text, sink, system):
        self._t, sink["system"] = text, system

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    @property
    def text_stream(self):
        return iter([self._t])

    def get_final_message(self):
        class M:
            stop_reason = "end_turn"
            content = []
        return M()


class _Client:
    def __init__(self, reply):
        self.sink = {}
        cl = self

        class Msgs:
            def stream(self, **kw):
                sysv = kw.get("system")
                sys_txt = sysv if isinstance(sysv, str) else "\n".join(b["text"] for b in sysv)
                return _Stream(reply(kw), cl.sink, sys_txt)
        self.messages = Msgs()


_orig = (ta.available, ta._need_key_missing, ta._client)
try:
    ta.available = lambda: True
    ta._need_key_missing = lambda k, a: False
    c1 = _Client(lambda kw: "⟦0⟧ 결과를 측정합니다.\n⟦1⟧ \"작업을 마쳤습니다.\"라고 썼습니다.")
    ta._client = lambda key="", auth="api": c1
    got = ta.translate_segments("k", ["We measure the result.", 'He wrote "I finished."'], "en-ko")
    check("문서 번역(Claude) — 지시문에 말투 규칙", "평서문" in c1.sink.get("system", ""), c1.sink.get("system", "")[-100:])
    check("문서 번역(Claude) — 받은 번역도 평서로", got == ["결과를 측정한다.", '"작업을 마쳤다."라고 썼다.'], got)
    c2 = _Client(lambda kw: '"어디 가요?" 그녀가 물었습니다.\n그는 길을 오래 바라보았습니다.')
    ta._client = lambda key="", auth="api": c2
    out, dbg = ta.translate_text_debug("k", "\n".join(NOVEL))
    check("[번역](Claude) — 소설 판정이 지시문에", "대사" in c2.sink.get("system", ""), c2.sink.get("system", "")[-100:])
    check("[번역](Claude) — 밖은 평서·대사는 그대로", out == '"어디 가요?" 그녀가 물었다.\n그는 길을 오래 바라보았다.', out)
finally:
    ta.available, ta._need_key_missing, ta._client = _orig

# ── 오프라인 번역 길(엔진 가짜) ──
RAW = {NOVEL[0]: '"어디 가요?" 그녀가 물었습니다.', NOVEL[1]: "그는 길을 오래 바라보았습니다.",
       REPORT[1]: "소성변형은 밀리미터로 측정합니다.", REPORT[0]: '"binder" 라는 용어는 아스팔트 시멘트를 뜻합니다.'}


class FakeEngine:
    memory = None
    remember = True

    def __init__(self, *a, **k):
        pass

    def loaded(self):
        return ["en-ko"]

    def unload(self):
        pass

    def translate_text(self, text, pair, terms=()):
        return RAW.get(text, "번역입니다.")


from viewer.study import offline_mt as mt  # noqa: E402

check("translate_styled — 보고서 줄은 평서", mt.translate_styled(FakeEngine(), REPORT[1], "en-ko") == "소성변형은 밀리미터로 측정한다.")
check("translate_styled — 한→영은 건드리지 않음", mt.translate_styled(FakeEngine(), REPORT[1], "ko-en") == RAW[REPORT[1]])

from PyQt6.QtCore import QStandardPaths  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)
from viewer.widgets import translate_pane as TP  # noqa: E402

_orig_engine = mt.Engine
mt.Engine = FakeEngine
try:
    # 실제 일꾼 — 줄마다 셋째 칸(말투)을 엔진 결과에 쓴다
    w = TP._MtWorker()
    w._glossary = lambda: []
    rows = {}
    w.rowDone.connect(lambda g, i, t: rows.__setitem__(i, t))
    w.jobDone.connect(lambda g, e: rows.__setitem__("err", e) if e else None)
    sts = K.row_styles(NOVEL)
    w.set_gen(1)
    import threading
    import time
    th = threading.Thread(target=w.run)          # 실제처럼 배경 스레드에서 일 줄을 돈다
    th.start()
    w.submit(1, "en-ko", [(0, NOVEL[0], sts[0]), (1, NOVEL[1], sts[1])])
    t_end = time.monotonic() + 10
    while len([k for k in rows if k != "err"]) < 2 and "err" not in rows and time.monotonic() < t_end:
        app.processEvents()                      # 일꾼 신호는 메인으로 줄 세워 온다
        time.sleep(0.02)
    w.stop()
    th.join(5)
    app.processEvents()
    check("번역창 일꾼 — 소설 쪽: 대사 그대로·서술 평서",
          rows == {0: '"어디 가요?" 그녀가 물었다.', 1: "그는 길을 오래 바라보았다."}, rows)

    # 실제 TranslatePane._kick — 그 쪽 원문으로 셈한 말투를 일 줄에 싣는다
    pane = TP.TranslatePane()
    sent = {}

    class FakeThread:
        def set_gen(self, g):
            pass

        def submit(self, gen, pair, items, remember=True):
            sent["items"] = items
    pane._rows = list(NOVEL)
    pane._out = [TP.PENDING] * len(NOVEL)
    pane._live = lambda: True
    pane._check_ready = lambda p: True
    pane._ensure_thread = lambda: FakeThread()
    pane.direction = lambda: "en-ko"
    pane._kick()
    items = sent.get("items") or []
    check("번역창 — 일 줄마다 (소설, 따옴표 안 시작)", items and all(len(it) == 3 and it[2][0] is True for it in items),
          items[:2])
    # 줄을 고친 뒤 그 줄만 다시(_kick_edits) — 같은 셋 칸 일 줄, 그 줄은 `…`
    sent.clear()
    pane._out = ["x"] * len(NOVEL)
    pane._dirty_rows = {2}
    pane._kick_edits()
    items = sent.get("items") or []
    check("번역창 — 고친 줄도 말투를 싣고 그 줄만 …", len(items) == 1 and items[0][0] == 2 and len(items[0]) == 3
          and pane._out[2] == TP.PENDING and pane._out[1] == "x", (items, pane._out))

    # Word 저장·변환(내부 번역) 길
    from viewer import text_word as TW
    per_page = [(0, [{"text": REPORT[1]}, {"text": REPORT[0]}])]
    out = TW._translate_pages(FakeEngine(), mt, per_page, "en-ko", [], None, None, 0, None)
    check("Word 저장 길 — 보고서 줄은 따옴표 안팎 평서",
          [r["text"] for r in out[0][1]] == ["소성변형은 밀리미터로 측정한다.", '"binder" 라는 용어는 아스팔트 시멘트를 뜻한다.'],
          out)

    # mp3 번역 읽기 길
    from viewer.workers import StudyMp3Worker

    class Sig:
        def emit(self, *a):
            pass

    class Self:
        _cancel = False
        progress = Sig()
    import viewer.text_word as _tw
    _dt = _tw.dict_terms
    _tw.dict_terms = lambda: []
    try:
        got = StudyMp3Worker._translate_texts(Self(), {0: list(NOVEL)}, [0], "en-ko", False)
    finally:
        _tw.dict_terms = _dt
    check("mp3 번역 읽기 길 — 같은 말투 고침(읽을 글 전체로 소설 판정)",
          (got.get(0) or [])[:2] == ['"어디 가요?" 그녀가 물었다.', "그는 길을 오래 바라보았다."], got)
finally:
    mt.Engine = _orig_engine

print("ALL PASS" if not FAILS else f"FAIL {len(FAILS)}: {FAILS}")
sys.stdout.flush()
os._exit(1 if FAILS else 0)
