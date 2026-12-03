# -*- coding: utf-8 -*-
"""261203-10(텍스트 창 SOT §11.1 '모르는 글자·수식'·'그림·표 번호'): 번역에서 그리스 문자·수학 기호가 ⁇ 가 되던 것.

사용자 보고(2026-12-03): "텍스트창은 쎄타, 델타 등이 그대로 보여지는데, 번역창에서는 ?? 으로 보여" — 원인: 모델 어휘에 없는 글자는
sentencepiece 가 <unk> 로 바꾸고 번역에 ⁇ 로 나온다. 같은 문단에서 'Figure 5' 가 '도 5' 로도 나왔다.

A 순수 함수 — 모르는 글자 낱말 자리표시(앞뒤 문장부호는 밖)·되돌리기·⁇ 물러설 길·수식 줄 판정·그림/표/식 번호
B 실제 모델(배경 스레드) — θ·Δ·α·β·σ·ε·− 가 든 문장이 ⁇ 없이 원래 글자로, 수식 줄은 그대로, 'Figure 5' → '그림 5'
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


# ── A ──
unk = lambda c: c in "θΔαβσε−"
p, sl = mt.protect_symbols("the response θx(t) and Δh(t).", unk)
chk(p == "the response ZQYA and ZQYB." and sl == {"ZQYA": "θx(t)", "ZQYB": "Δh(t)"},
    "A 모르는 글자 낱말을 통째로 ZQY…, 끝 마침표는 밖에", str((p, sl)))
chk(mt.restore_symbols("응답 ZQYA와 ZQYB.", sl) == "응답 θx(t)와 Δh(t).", "A 되돌리기")
chk(mt.restore_symbols("응답 ZQYA.", sl) is None, "A 하나라도 사라지면 None")
chk(mt.fix_unknown("응답 ⁇와 ⁇.", ["θx(t)", "Δh(t)"]) == "응답 θx(t)와 Δh(t).", "A ⁇ 수가 같으면 차례대로 되돌림")
chk(mt.fix_unknown("응답 ⁇ 와.", ["θx(t)", "Δh(t)"]) == "응답 와.", "A 수가 다르면 ⁇ 만 지운다")
chk(mt.is_formula("Δh(t) = h1 − h0", "en-ko") and mt.is_formula("θx(t)", "en-ko")
    and not mt.is_formula("Figure 5 shows θx(t).", "en-ko") and not mt.is_formula("Δh(t) = h1", "ko-en"),
    "A 수식 줄 판정 — 3글자 넘는 낱말이 없으면(영→한만)")
s, b = mt.protect_builtin("See Figure 5, Fig. 6a, Table 2 and Eq. (3).", "en-ko", 0)
chk(sorted(b.values()) == ["그림 5", "그림 6a", "식 3", "표 2"] and "Figure" not in s and "Table" not in s,
    "A 내장 용어 — 그림·표·식 번호", str((s, b)))

# ── B 실제 모델 ──
have = mt.engine_importable() and all(mt.model_ready(p_) for p_ in mt.PAIRS)
if not have:
    print("SKIP - B — 번역 모델(public\\mt)·엔진이 없다")
else:
    S = ["Figure 5 shows the response θx(t) and the displacement Δh(t).",
         "h(t) = h1 ± h0 + h2(0) where α ≥ 0.5 and β ≤ 2.",
         "The stress σ is measured in MPa and the strain ε is small.",
         "Δh(t) = h1 − h0"]
    box = {}

    def _bg():
        e = mt.Engine()
        box["out"] = [e.translate_text(x, "en-ko") for x in S]
    th = threading.Thread(target=_bg); th.start(); th.join(300)
    out = box.get("out") or []
    print(out)
    chk(len(out) == 4, "B 번역이 돌아왔다(배경 스레드)")
    if len(out) == 4:
        chk(all(mt.UNK_OUT not in o and "??" not in o for o in out), "B ⁇·?? 가 없다", str(out))
        chk("θx(t)" in out[0] and "Δh(t)" in out[0], "B θx(t)·Δh(t) 가 그대로", out[0])
        chk("α" in out[1] and "β" in out[1], "B α·β 가 그대로", out[1])
        chk("σ" in out[2] and "ε" in out[2], "B σ·ε 가 그대로", out[2])
        chk(out[3] == S[3], "B 수식 줄은 번역하지 않고 그대로", out[3])
        chk("그림 5" in out[0] and "도 5" not in out[0], "B 'Figure 5' → '그림 5'", out[0])

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
