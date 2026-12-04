# -*- coding: utf-8 -*-
"""261204-47(텍스트 창 SOT §11.1 '캡션 머리'·'그림·표 번호', PDF 번역·요약 SOT §5.4): 그림·표 캡션 번역.

사용자 지시(2026-12-04): "#번역 표제목, 그림제목에서는 Figure 6, table 9 등의 표번호, 그림번호는 해당 번호를 의미하므로,
그림 6. ㅇㅇㅇ, 표9. ㅇㅇㅇ 이런식으로 번역하도록 수정". 캡처: 'Figure 6. Materials characterization testing.' → '그림 6입니다. 재료 특성
테스트.', 'TABLE 9 Coarse aggregate properties for WesTrack materials' → 'WesTrack 재료에 대한 표 9 굵은골재 속성'.
사용자 결정: 본문 참조는 번호 꼴만 넓힘(3-2·A.1) · Claude 캡션도 같은 꼴 · Photo→사진·Chart→도표.

A 가짜 엔진(모델이 실제로 낸 꼴을 흉내) — 캡처 두 줄이 '그림 6. …'·'표 9. …' 로 시작하고, 라벨·번호는 모델에 보내지 않는다
B 캡션이 아닌 것 — 'Figure 6 shows …' 문장, 본문 참조 'see Table 3-2'·'Figure A.1' 은 번호 전체를 지킨다
C 한→영 — '그림 6. 재료' → 'Figure 6. …', '표 3에서' 는 문장
D Claude 캡션 지시문 — 라벨을 한국어 '그림 N.'·'표 N.' 로(종전: 영어 그대로 두라)
E 실제 모델(있을 때만, 배경 스레드) — 캡처 두 줄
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


CAP1 = "Figure 6. Materials characterization testing."
CAP2 = "TABLE 9 Coarse aggregate properties for WesTrack materials"

# 모델이 실제로 낸 꼴(캡처) — 자리표시만 든 문장은 '…입니다', 자리표시는 문장 가운데로 옮긴다
FAKE = {
    "ZQXA.": "ZQXA입니다.",
    "Materials characterization testing.": "재료 특성 테스트.",
    "ZQXA Coarse aggregate properties for WesTrack materials": "WesTrack 재료에 대한 ZQXA 굵은골재 속성",
    "Coarse aggregate properties for WesTrack materials": "WesTrack 재료의 굵은골재 속성",
    "Field photos of the test section": "시험 구간 현장 사진",
    "Gradation curves": "입도 곡선",
}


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
        if nbest > 1:
            return [[FAKE.get(t, t)] for t in texts]
        return [FAKE.get(t, t) for t in texts]


# ── A ──
e = FakeEngine()
o1 = e.translate_text(CAP1, "en-ko")
chk(o1 == "그림 6. 재료 특성 테스트", "A Figure 6. … → '그림 6. 제목'(끝 마침표 하나 뺌)", repr(o1))
o2 = e.translate_text(CAP2, "en-ko")
chk(o2 == "표 9. WesTrack 재료의 굵은골재 속성", "A TABLE 9 … → '표 9. 제목'", repr(o2))
chk(not any("ZQX" in s or "Figure" in s or "TABLE" in s for s in e.sent),
    "A 캡션 라벨·번호는 모델에 보내지 않는다", repr(e.sent))
e.sent.clear()
o3 = e.translate_text("Photo 3: Field photos of the test section", "en-ko")
o4 = e.translate_text("Chart 2 - Gradation curves", "en-ko")
chk(o3 == "사진 3. 시험 구간 현장 사진" and o4 == "도표 2. 입도 곡선", "A Photo → 사진 N. · Chart → 도표 N.", repr((o3, o4)))
o5 = e.translate_text("Fig. 3-2. Gradation curves", "en-ko")
o6 = e.translate_text("Table A.1 Gradation curves", "en-ko")
chk(o5 == "그림 3-2. 입도 곡선" and o6 == "표 A.1. 입도 곡선", "A 번호 꼴 3-2·A.1", repr((o5, o6)))
o7 = e.translate_text("Figure 6.", "en-ko")
chk(o7 == "그림 6.", "A 제목 없는 캡션은 '그림 6.' 만", repr(o7))
o8 = e.translate_text("Table IV Gradation curves", "en-ko")
chk(o8 == "표 IV. 입도 곡선", "A 로마 숫자 번호", repr(o8))

# ── B 캡션이 아닌 것·본문 참조 ──
hc = mt.caption_head("Figure 6 shows the gradation.", "en-ko") if hasattr(mt, "caption_head") else "없음"
chk(hc is None, "B 'Figure 6 shows …' 문장은 캡션 아님", repr(hc))
s, b = mt.protect_builtin("See Table 3-2 and Figure A.1, Fig. 6a and Eq. (3).", "en-ko", 0)
chk(sorted(b.values()) == ["그림 6a", "그림 A.1", "식 3", "표 3-2"] and "-2" not in s and ".1" not in s,
    "B 본문 참조 번호 전체(3-2·A.1)", str((s, b)))
s, b = mt.protect_builtin("Figure 5 in Table 2.", "en-ko", 0)
chk(sorted(b.values()) == ["그림 5", "표 2"] and s.endswith("."), "B 문장 끝 마침표는 번호에 붙지 않는다", str((s, b)))

# ── C 한→영 ──
e.sent.clear()
FAKE.update({"재료 특성 시험": "Materials characterization test"})
c1 = e.translate_text("그림 6. 재료 특성 시험", "ko-en")
chk(c1 == "Figure 6. Materials characterization test", "C 한→영 '그림 6.' → 'Figure 6.'", repr(c1))
hk = mt.caption_head("표 3에서 보듯이 값이 크다.", "ko-en") if hasattr(mt, "caption_head") else "없음"
chk(hk is None, "C '표 3에서 …' 는 문장", repr(hk))

# ── D Claude 캡션 지시문 ──
from viewer.study import summarize as sm
from viewer.study import translate_api as tapi
box = {}


class _Msg:
    def create(self, **kw):
        box.update(kw)

        class _B:
            type = "text"
            text = '{"items": ["그림 6. 재료 특성 시험"]}'

        class _R:
            content = [_B()]
        return _R()


class _Cl:
    messages = _Msg()


_sv = (tapi.available, tapi._need_key_missing, tapi._client)
tapi.available = lambda: True
tapi._need_key_missing = lambda k, a: False
tapi._client = lambda k, a: _Cl()
try:
    got = sm.translate_captions("k", [CAP1], "m", "api")
finally:
    tapi.available, tapi._need_key_missing, tapi._client = _sv
sysmsg = box.get("system", "")
chk("그림 N." in sysmsg and "표 N." in sysmsg and "그대로 유지" not in sysmsg,
    "D Claude 캡션 지시문이 '그림 N.'·'표 N.' 꼴(라벨을 영어로 두라는 말 없음)", repr(sysmsg))
chk(got == ["그림 6. 재료 특성 시험"], "D 돌려줌", repr(got))

# ── E 실제 모델 ──
have = mt.engine_importable() and mt.model_ready("en-ko")
if not have:
    print("SKIP - E — 번역 모델(public\\mt)·엔진이 없다")
else:
    out = {}

    def _bg():
        en = mt.Engine(memory=None)
        out["r"] = [en.translate_text(x, "en-ko") for x in (CAP1, CAP2)]
    th = threading.Thread(target=_bg); th.start(); th.join(300)
    r = out.get("r") or []
    print(r)
    chk(len(r) == 2 and r[0].startswith("그림 6. ") and "입니다" not in r[0], "E 실제 — '그림 6. …'", repr(r))
    chk(len(r) == 2 and r[1].startswith("표 9. ") and r[1].count("9") == 1, "E 실제 — '표 9. …'", repr(r))

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
