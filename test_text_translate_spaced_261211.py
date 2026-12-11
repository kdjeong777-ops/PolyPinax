# -*- coding: utf-8 -*-
"""261211-19(텍스트 창 SOT §11.1 '글자 사이를 띄운 머리'): `해    설` 을 `Do it.` 으로 옮기지 않는다

보고: 번역창에서 '…교정을 실시하여야 한다.' 다음에 'Do it.' 이 따로 떨어져 보였다. 원인은 줄 잇기가 아니라 그 아래
글자 사이를 띄운 머리 `해    설`(해설) — 모델이 `해 설` 을 `Do it.` 으로, `목    차` 를 `Thirsty Car` 로 옮겼다.

A 판정 — `offline_mt.unspace_head`: 한 글자 한글 낱말 둘 이상뿐인 줄만 붙인다
B 가짜 엔진 — 한→영은 붙인 글(`해설`)을 모델에 보내고, 영→한·보통 문장은 그대로
C 실제 모델(있을 때만, 배경 스레드) — `해    설` 이 `Do it` 이 아니다
"""
import os, sys, threading
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from viewer.study import offline_mt as mt

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


uh = getattr(mt, "unspace_head", None)
chk(uh is not None, "A offline_mt.unspace_head 가 있다")
uh = uh or (lambda t: t)
for t, want in {"해    설": "해설", "목  차": "목차", "참 고": "참고", " 개   요 ": "개요"}.items():
    chk(uh(t) == want, "A 띄운 머리 %r → %r" % (t, want), repr(uh(t)))
for t in ("해설", "이 장 은 개요", "실시하여야 한다.", "가 나", "A B", "해 설."):
    want = t if t != "가 나" else "가나"
    chk(uh(t) == want, "A 그대로 %r" % t, repr(uh(t)))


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
        out = ["Do it." if t == "해 설" else "EN:" + t for t in texts]
        return out if nbest == 1 else [(o,) for o in out]


fe = FakeEngine()
r = fe.translate_text("해    설", "ko-en", ())
chk(r == "EN:해설", "B '해    설' → 붙여서 옮긴다", repr(r))
chk("해 설" not in fe.sent, "B 띄운 꼴은 모델에 보내지 않는다", repr(fe.sent))
r2 = fe.translate_text("■ 해    설", "ko-en", ())
chk(r2 == "■ EN:해설", "B 글머리표 뒤의 띄운 머리도", repr(r2))
r3 = fe.translate_text("이 장 은 개요", "ko-en", ())
chk(r3 == "EN:이 장 은 개요", "B 두 글자 낱말이 섞이면 그대로", repr(r3))

have = mt.engine_importable() and mt.model_ready("ko-en")
if not have:
    print("SKIP - C — 번역 모델(public\\mt)·엔진이 없다")
else:
    out = {}

    def _bg():
        en = mt.Engine(memory=None)
        try:
            out["r"] = [en.translate_text("해    설", "ko-en"), en.translate_text("목    차", "ko-en")]
        finally:
            en.unload()
    th = threading.Thread(target=_bg); th.start(); th.join(600)
    got = out.get("r") or []
    for x in got:
        print("  ", repr(x))
    chk(len(got) == 2 and "do it" not in got[0].lower() and "thirsty" not in got[1].lower(),
        "C 실제 — '해    설'·'목    차' 가 'Do it.'·'Thirsty Car' 가 아니다", repr(got))

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
