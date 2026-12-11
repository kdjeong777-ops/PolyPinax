# -*- coding: utf-8 -*-
"""261211-15(텍스트 창 SOT §11.1 '글머리표·번호 머리'): 줄 첫머리 글머리표·번호는 번역하지 않고 그대로 둔다.

사용자 지시(2026-12-11): "문장 앞에 있는 글머리표를 글머리표로 인식하고, 해당하는 글머리표의 번역을 하지 않도록 수정해".
캡처: '❑ 아스팔트 플랜트의 구조' → 'Structure of █ 아스팔트 plant'(기호가 문장 가운데로 옮겨 깨지고 곁 낱말이 번역되지 않음).

A 머리 판정 — `text_regions.list_head` 한 곳: 기호(❑·•·■·사용자 영역 글자, 곁 글에 붙어도)·`-`(뒤 빈칸)·(1)·1)·1.·가.·①,
  `1.5 m`·`3.2 Methods`·`*note`·보통 문장은 머리가 아니다. 읽기·줄 잇기 기호를 모두 담는다
B 가짜 엔진(기호를 받으면 깨진 꼴을 흉내) — 머리는 모델에 보내지 않고 번역 앞에 그대로, 각주 머리는 [Note n]
C 실제 모델(있을 때만, 배경 스레드) — '❑ …' 한→영·'• …' 영→한
"""
import os, sys, threading
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from viewer import text_regions as tr
from viewer.study import offline_mt as mt

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


lh = getattr(tr, "list_head", None)
chk(lh is not None, "A text_regions.list_head 가 있다")
lh = lh or (lambda t: None)
PUA = ""                                     # Wingdings 글머리표가 글자층에 오는 꼴
CASES = {
    "❑ 아스팔트 플랜트의 구조": ("❑", "아스팔트 플랜트의 구조"),
    PUA + "아스팔트 플랜트": (PUA, "아스팔트 플랜트"),
    "• 생산설비는 다음과 같다": ("•", "생산설비는 다음과 같다"),
    "■ 개요": ("■", "개요"),
    "- The plant is heated": ("-", "The plant is heated"),
    "(1) 개요": ("(1)", "개요"),
    "1) 개요": ("1)", "개요"),
    "1. Introduction": ("1.", "Introduction"),
    "가. 시공 순서": ("가.", "시공 순서"),
    "①변형강도 기준": ("①", "변형강도 기준"),
}
for t, want in CASES.items():
    chk(lh(t) == want, "A 머리 %r" % t, repr(lh(t)))
for t in ("1.5 m 이상 다진다", "3.2 Methods", "*note this", "아스팔트 플랜트의 구조", "Table 3 shows"):
    chk(lh(t) is None, "A 머리 아님 %r" % t, repr(lh(t)))
marks = getattr(tr, "LIST_MARKS", "")
from viewer.study.tts_text import HEAD_MARKS
chk(all(c in marks for c in HEAD_MARKS), "A 읽기 머리 기호(HEAD_MARKS)를 모두 담는다", repr([c for c in HEAD_MARKS if c not in marks]))
chk(all(c in marks for c in "•·▶◊▊☞■□"), "A 줄 잇기 목록 첫머리 기호를 모두 담는다")


class FakeEngine(mt.Engine):
    def __init__(self):
        super().__init__(memory=None)
        self.sent = []

    def _guard(self):
        pass

    def _pieces(self, pair, sent):
        return [sent]

    def _unknown_fn(self, pair):
        return lambda c: False

    def _cached(self, pair, texts, nbest=1):
        self.sent.extend(texts)
        out = []
        for t in texts:
            if t.startswith("❑"):
                out.append("Structure of █ 아스팔트 plant")     # 캡처 꼴
            elif t == "아스팔트 플랜트의 구조":
                out.append("Structure of asphalt plant")
            else:
                out.append("EN:" + t)
        return out if nbest == 1 else [(o,) for o in out]


fe = FakeEngine()
r = fe.translate_text("❑ 아스팔트 플랜트의 구조", "ko-en", ())
chk(r == "❑ Structure of asphalt plant", "B '❑ …' — 머리는 그대로 앞에, 나머지만 번역", repr(r))
chk(not any("❑" in s for s in fe.sent), "B 글머리표는 모델에 보내지 않는다", repr(fe.sent))
r2 = fe.translate_text("(2) 생산설비", "ko-en", ())
chk(r2 == "(2) EN:생산설비", "B '(2) …' 번호 머리 그대로", repr(r2))
r3 = fe.translate_text("【주2】 기준", "ko-en", ())
chk(r3 == "[Note 2] EN:기준", "B 각주 머리는 [Note n](261211-14 와 같은 길)", repr(r3))
r4 = fe.translate_text("1.5 m 이상", "ko-en", ())
chk(r4 == "EN:1.5 m 이상", "B 머리가 아닌 줄은 통째로 번역", repr(r4))

# ── C 실제 모델 ──
have = mt.engine_importable() and mt.model_ready("ko-en") and mt.model_ready("en-ko")
if not have:
    print("SKIP - C — 번역 모델(public\\mt)·엔진이 없다")
else:
    out = {}

    def _bg():
        en = mt.Engine(memory=None)
        try:
            out["r"] = [en.translate_text("❑ 아스팔트 플랜트의 구조", "ko-en"),
                        en.translate_text(PUA + "아스팔트 플랜트의 구조", "ko-en"),
                        en.translate_text("• The asphalt plant heats the aggregate.", "en-ko")]
        finally:
            en.unload()
    th = threading.Thread(target=_bg); th.start(); th.join(600)
    got = out.get("r") or []
    for x in got:
        print("  ", repr(x))
    hangul = lambda s: any("가" <= c <= "힣" for c in s)
    chk(len(got) == 3 and got[0].startswith("❑ ") and not hangul(got[0]) and "█" not in got[0],
        "C 실제 — '❑ …' 는 ❑ 로 시작하고 한글이 남지 않는다", repr(got[:1]))
    chk(len(got) == 3 and got[1].startswith(PUA + " ") and not hangul(got[1]), "C 실제 — 붙은 사용자 영역 글머리표도", repr(got[1:2]))
    chk(len(got) == 3 and got[2].startswith("• ") and hangul(got[2]), "C 실제 — 영→한 '• …'", repr(got[2:3]))

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
