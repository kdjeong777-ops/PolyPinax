# -*- coding: utf-8 -*-
"""261211-2(영상·음성 SOT §1.10 '★ 한국어 목소리 앞단'): 자연 음성에 묶음표·블록 기호를 넘기지 않는다 — 곁 낱말을 삼킨다.

사용자 원문: "아직 문장의 일부를 씹는 현상이 있어(일반, 빠름 모두)"
측정(개발 전용 한국어 음성 인식 모델로 합성 → 인식 → 원문 대조, SOT §1.10): 재생 조각 잇기·문장 끝은 빠지지 않았고, 합성에서
기호(▊ < > [ ] ( ) …)가 남은 문장이 곁 낱말을 더 삼켰다. 숫자를 숫자 그대로 넘기던 것(261211-4 에서 한글 수사로)도 같은 원인.
실제 앞단 `neural_tts.pieces_for` 의 합성 전 글로 본다.
  A 블록·묶음표 기호가 한국어 조각에 남지 않는다(글은 남는다)
  B 숫자가 한국어 조각에 남지 않는다
  C 영어 조각은 그대로
수정 전 코드로 A·B 실패."""
import os, sys, re

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from viewer.study import neural_tts as N

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SRC = ("▊아스팔트 플랜트의 품질시험 장비 < 아스팔트 플랜트(예) > 항온수조(60 도), [부속서 Ⅵ-2 체크 리스트]에 따라 "
       "「시험 방법」 과 【주의】 를 지킨다.")
ko = " ".join(t for t, lg in N.pieces_for(SRC, True, True) if lg == "ko")
chk(not re.search(r"[▀-▟<>\[\]()「」【】]", ko), "A 블록·묶음표 기호가 한국어 조각에 남지 않는다", ko)
for w in ("아스팔트 플랜트의 품질시험 장비", "예", "항온수조", "부속서 육", "체크 리스트", "시험 방법", "주의"):
    chk(w in ko, "A 글은 남는다: " + w, ko)
chk(not re.search(r"\d", ko), "B 숫자가 한국어 조각에 남지 않는다", ko)

en = N.pieces_for("The specimen (Table 2) is tested at 60 degrees [3].", True, True)
chk(en and en[0][1] == "en" and "(Table 2)" in en[0][0], "C 영어 조각은 그대로", str(en))

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
