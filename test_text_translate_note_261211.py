# -*- coding: utf-8 -*-
"""261211-14(텍스트 창 SOT §11.1 '각주 머리'·'단어장 용어'·'모르는 글자', 단어장 SOT §5 '다중 뜻 처리'): 각주·용어 경계·첨자.

사용자 보고(2026-12-11): "[주1]과 관련 내용을 이상하게 번역했고, 그 이후에는 [Note 4]로 제대로 번역한 것도 있는데, 2, 3으로만 쓴
경우도 있어. 번역시 통일되도록 해." 사용자 결정: 각주 머리 `[Note 1]` · 한국어 용어는 낱말 첫머리만.
원인(단계별): ① 대표 뜻 고르기가 `1/10 최대파` 를 `1` 로 잘라 한→영 용어 `1` → 숫자 1 마다 'highest one-tenth wave(H1/10)'
② 한국어 용어에 낱말 경계가 없어 `우선적` 속 `선적` → "ship's nationality" ③ 동봉 사전 영문이 `Co MPaction` 으로 깨짐
④ 엔진이 각주 머리를 줄마다 달리 옮김 ⑤ 첨자 `⁷`·원 숫자 `①` 을 어휘가 숫자로 바꿈(`>10⁷` → `>107`).

A 대표 뜻 — 숫자 사이 `/` 는 자르지 않는다, 쉼표·낱말 사이 `/` 는 그대로
B 용어 고르기·경계 — 한글 없는 말은 한→영 용어가 아니고, 한국어 용어는 낱말 첫머리에서만(뒤 조사는 허용)
C 각주 머리 — 줄 첫머리 `【주n】`·`[주n]`·`〔주n〕` → `[Note n]`, 영→한 `[Note n]` → `【주n】`, 줄 가운데도 같은 말
D 첨자·원 숫자 — 모르는 글자로 지키고, 끝에 붙은 한글은 자리표시 밖
E 동봉 사전 — `Co MP…` 없음, version 3 이상
F 실제 모델(있을 때만, 배경 스레드) — 각주 네 줄이 모두 `[Note n]` 으로 시작하고 용어·첨자가 깨지지 않는다
"""
import json, os, sys, threading
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from viewer.study import offline_mt as mt
from viewer.study.glossary_build import _primary_ko

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


class FakeStore:
    def all_terms(self):
        return [
            {"term_en": "highest one-tenth wave(H1/10)", "term_ko": "1/10 최대파", "src_kind": "base"},
            {"term_en": "ship’s nationality", "term_ko": "선적", "src_kind": "base"},
            {"term_en": "plastic deformation", "term_ko": "소성변형", "src_kind": "base"},
        ]


# 검사가 만든 문장(각주 꼴만 갖춘 것)
SENTS = [
    "【주1】 혼합물 이름은 <표 3.1>에 적은 약칭이다.",
    "【주2】 소성변형 기준은 ① 변형강도와 ② 마샬안정도 가운데 하나를 고르며, 변형강도를 우선적으로 쓴다.",
    "[주3] 공시체 지름 100 mm (또는 101.6 mm)로 시험한다.",
    "〔주 4〕 교통량이 1일 1,000대 이상이거나 설계 ESAL >10⁷인 도로에서는 100 회를 다진다.",
]

# ── A 대표 뜻 ──
chk(_primary_ko("1/10 최대파") == "1/10 최대파", "A 숫자 사이 '/' 는 자르지 않는다(1/10 최대파)", repr(_primary_ko("1/10 최대파")))
chk(_primary_ko("조닝, 지구분할") == "조닝", "A 쉼표는 첫 뜻만", repr(_primary_ko("조닝, 지구분할")))
chk(_primary_ko("포장/도로") == "포장", "A 낱말 사이 '/' 는 첫 뜻만", repr(_primary_ko("포장/도로")))

# ── B 용어 고르기·경계 ──
terms = mt.glossary_terms(FakeStore())
kos = [ko for _en, ko in terms]
chk("1" not in kos, "B 한글 없는 말은 한→영 용어가 아니다", repr(terms))
f2 = mt.terms_in("변형강도를 우선적으로 쓴다.", terms, "ko-en")
chk(not any(src == "선적" for src, _d in f2), "B '우선적' 속 '선적' 에 걸지 않는다", repr(f2))
f3 = mt.terms_in("선적이 늦었다.", terms, "ko-en")
chk(any(src == "선적" for src, _d in f3), "B 낱말 첫머리의 '선적'(뒤 조사) 은 건다", repr(f3))
f4 = mt.terms_in("아스팔트의 소성변형 저항", terms, "ko-en")
chk(any(src == "소성변형" for src, _d in f4), "B 빈칸 뒤 '소성변형' 은 건다", repr(f4))
p, sl = mt.protect("지름 100 mm, 101.6 mm, 21 mm", [("1", "X")], "ko-en")
chk(not sl and p == "지름 100 mm, 101.6 mm, 21 mm", "B 숫자 속 '1' 은 자리표시가 되지 않는다(앞·뒤 숫자)", repr((p, sl)))

# ── C 각주 머리 ──
chk(mt.note_head("【주1】 혼합물", "ko-en") == ("[Note 1]", "혼합물"), "C 【주1】 → [Note 1]", repr(mt.note_head("【주1】 혼합물", "ko-en")))
chk(mt.note_head("[주3] 공시체", "ko-en") == ("[Note 3]", "공시체"), "C [주3] → [Note 3]", repr(mt.note_head("[주3] 공시체", "ko-en")))
chk(mt.note_head("〔주 4〕 교통량", "ko-en") == ("[Note 4]", "교통량"), "C 〔주 4〕 → [Note 4]", repr(mt.note_head("〔주 4〕 교통량", "ko-en")))
chk(mt.note_head("[Note 2] The criteria", "en-ko") == ("【주2】", "The criteria"), "C [Note 2] → 【주2】",
    repr(mt.note_head("[Note 2] The criteria", "en-ko")))
chk(mt.note_head("주요 기준은 다음과 같다", "ko-en") is None, "C 각주 머리가 아닌 줄은 그대로", repr(mt.note_head("주요 기준은 다음과 같다", "ko-en")))
pb, slb = mt.protect_builtin("자세한 것은 【주3】 을 본다.", "ko-en", 0)
chk(list(slb.values()) == ["[Note 3]"], "C 줄 가운데 【주3】 도 [Note 3]", repr((pb, slb)))


class FakeEngine(mt.Engine):
    """모델이 실제로 낸 꼴을 흉내 — 각주 머리를 문장 안에서 받으면 줄마다 다르게 옮긴다."""

    def __init__(self):
        super().__init__(memory=None)
        self.sent = []

    def _guard(self):
        pass

    def _pieces(self, pair, sent):
        return [sent]

    def _unknown_fn(self, pair):
        return lambda c: c in mt.SUPSUB if hasattr(mt, "SUPSUB") else False

    def _cached(self, pair, texts, nbest=1):
        self.sent.extend(texts)
        out = []
        for t in texts:
            if t.startswith("【주1】"):
                out.append("The name is the abbreviation.")       # 머리를 버림(사용자 캡처 꼴)
            elif t.startswith("【주2】"):
                out.append("2 The criterion is chosen.")           # 숫자만
            else:
                out.append("EN:" + t)
        return out if nbest == 1 else [(o,) for o in out]


fe = FakeEngine()
r1 = fe.translate_text(SENTS[0], "ko-en", ())
r2 = fe.translate_text(SENTS[1], "ko-en", ())
chk(r1.startswith("[Note 1] "), "C 가짜 엔진 — 【주1】 줄이 [Note 1] 로 시작", repr(r1))
chk(r2.startswith("[Note 2] ") and not r2.startswith("[Note 2] 2 "), "C 가짜 엔진 — 【주2】 줄이 [Note 2] 로(머리 숫자 겹침 없음)", repr(r2))
chk(not any("주1" in s or "주2" in s for s in fe.sent), "C 각주 머리는 모델에 보내지 않는다", repr(fe.sent))

# ── D 첨자·원 숫자 ──
sup = getattr(mt, "SUPSUB", frozenset())
chk("⁷" in sup and "①" in sup and "₂" in sup, "D 첨자·원 숫자는 모르는 글자", repr(sorted(sup)[:8]))
ps, sls = mt.protect_symbols("설계 ESAL >10⁷인 도로", lambda c: c in sup)
chk(list(sls.values()) == [">10⁷"] and "인 도로" in ps, "D '>10⁷인' — '>10⁷' 만 지키고 '인' 은 밖에", repr((ps, sls)))

# ── E 동봉 사전 ──
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "dict", "asphalt_guide_2024.json"),
          encoding="utf-8") as fh:
    raw = fh.read()
data = json.loads(raw)
chk("Co MP" not in raw, "E 동봉 사전에 깨진 'Co MP…' 표제어가 없다", str(raw.count("Co MP")))
chk(int(data.get("version", 0)) >= 3, "E 동봉 사전 version 을 올려 다시 싣는다", str(data.get("version")))
chk(any(e.get("term_en") == "Compaction" and e.get("term_ko") == "다짐" for e in data["entries"]), "E 다짐 = Compaction")

# ── F 실제 모델 ──
have = mt.engine_importable() and mt.model_ready("ko-en")
if not have:
    print("SKIP - F — 번역 모델(public\\mt)·엔진이 없다")
else:
    out = {}

    def _bg():
        en = mt.Engine(memory=None)
        try:
            out["r"] = [en.translate_text(x, "ko-en", terms) for x in SENTS]
        finally:
            en.unload()
    th = threading.Thread(target=_bg); th.start(); th.join(600)
    r = out.get("r") or []
    for x in r:
        print("  ", x)
    chk(len(r) == 4 and all(x.startswith("[Note %d] " % (i + 1)) for i, x in enumerate(r)), "F 실제 — 네 줄 모두 [Note n] 로 시작", repr(r))
    joined = " ".join(r)
    chk("one-tenth" not in joined and "nationality" not in joined, "F 실제 — 숫자·'우선적' 에 용어가 끼지 않는다", repr(r))
    chk(len(r) == 4 and "100 mm" in r[2] and "101.6" in r[2], "F 실제 — 100 mm·101.6 그대로", repr(r[2:3]))
    chk(len(r) == 4 and "10⁷" in r[3] and "107" not in r[3] and not any("가" <= ch <= "힣" for ch in r[3]),
        "F 실제 — '>10⁷' 그대로, 영어 번역에 한글 없음", repr(r[3:4]))

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
