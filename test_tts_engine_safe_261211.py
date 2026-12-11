# -*- coding: utf-8 -*-
"""영상·음성 SOT §1.14 '1·2단계 규칙' — 엔진 앞 거르기(engine_safe), 긴 조각은 나누지 않음(2단계 뺌).
실제 길 `neural_tts.pieces_for`(화면·발표·mp3 한 곳). 글은 이 검사가 만든다.
  A 바꿈표 — '≥ 25' → '이상', '≒' → '약', '‰' → '퍼밀', 홀로 온 '℃' → '도', '…'·'—' → 쉼표
  B 엔진이 모르는 글자는 넘기지 않는다 — 모델 글자표가 있으면 그것으로, 없으면 이 검사의 작은 글자표로 engine_safe 를 직접
  C 긴 나열(130자)도 한 조각(2단계는 뺐다 — 사용자 보고), 한글 글자가 빠지지 않는다
  D 짧은 문장은 나누지 않는다 · 영어 조각에는 한국어 바꿈을 넣지 않는다
수정 전 코드로 A·B 실패."""
import os, sys, re, unicodedata
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from viewer.study import neural_tts as N
from viewer.study import tts_text as T

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


def ko(text):
    return " ".join(t for t, lg in N.pieces_for(text) if lg == "ko")


# A
chk("이상" in ko("기준 밀도 ≥ 기준값 으로 한다.") and "≥" not in ko("기준 밀도 ≥ 기준값 으로 한다."), "A ≥ → 이상", ko("기준 밀도 ≥ 기준값 으로 한다."))
chk("약" in ko("함량은 ≒ 기준의 반이다.") and "≒" not in ko("함량은 ≒ 기준의 반이다."), "A ≒ → 약", ko("함량은 ≒ 기준의 반이다."))
chk("퍼밀" in ko("오차는 ‰ 단위로 적는다."), "A ‰ → 퍼밀", ko("오차는 ‰ 단위로 적는다."))
chk("도" in ko("온도 단위는 ℃ 로 적는다.") and "℃" not in ko("온도 단위는 ℃ 로 적는다."), "A 홀로 온 ℃ → 도", ko("온도 단위는 ℃ 로 적는다."))
t = ko("다음과 같다… 그리고 — 끝이다.")
chk("…" not in t and "—" not in t and "," in t, "A …·— → 쉼표", t)

# B
known = None
try:
    known = N.engine_known()
except Exception as e:
    print("모델 글자표 없음:", e)
src = "가 ≥ ≤ ≒ ≠ ′ ″ ‰ → # | [ ] _ \\ @ — – … ℃ ㎜ ㈜ ⑴ ㄱ ★ ◆ 나 다."
if known:
    out = ko(src)
    bad = sorted({c for c in out if not all(known(x) for x in unicodedata.normalize("NFKD", c))})
    chk(not bad, "B 모델 글자표 — 엔진에 모르는 글자를 넘기지 않음", (bad, out))
else:
    print("SKIP - B 모델(voices) 없음 — 작은 글자표로만")
small = set("가나다라마바사이상약퍼밀도분초 ,.") | {chr(c) for c in range(0x1100, 0x11FF)}
out = T.engine_safe(src, lambda c: c in small, "ko")
bad = sorted({c for c in out if not all(x in small for x in unicodedata.normalize("NFKD", c))})
chk(not bad and not re.search(r"\s[,.]|,,", out), "B 작은 글자표 — 모르는 글자는 빈칸, 쉼표 정리", (bad, out))

# C — 261211-18 사용자 보고로 2단계(나누기)를 뺐다: 긴 나열도 한 조각(조각마다 끝 억양이 붙어 이상하게 읽었다)
ITEMS = ["사각형 체가름기", "원형 체가름기", "골재 편장석 측정기", "이론최대밀도 시험기", "마샬다짐기", "몰드 탈형기",
         "열풍건조기", "전자식 저울", "마샬안정도 시험기", "항온수조", "공시체 밀도 시험기 세트", "아스팔트 함량 시험기"]
long_s = "품질시험 장비는 " + ", ".join(ITEMS) + " 등이다."
ps = [t for t, lg in N.pieces_for(long_s) if lg == "ko"]
chk(len(ps) == 1, "C 긴 나열을 쉼표에서 쪼개지 않는다(한 문장 = 한 조각)", [len(p) for p in ps])
H = lambda s: re.sub(r"[^가-힣]", "", s)
chk(H("".join(ps)) == H(long_s), "C 이어 붙이면 한글이 빠지지 않음")

# D
short = "공시체 밀도 시험기 세트를 쓴다."
chk(len(N.pieces_for(short)) == 1, "D 짧은 문장은 한 조각", N.pieces_for(short))
en = T.engine_safe("value ≥ 3 @ home", lambda c: True, "en")
chk("이상" not in en and "골뱅이" not in en, "D 영어 조각에 한국어 바꿈 없음", en)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
