# -*- coding: utf-8 -*-
"""261211-5(영상·음성 SOT §1.10 '★ '및'·'제N 장'·따옴표'): 자연 음성이 삼키는 '및'·띄운 '제N 장'·따옴표를 합성 전에 다듬는다.

사용자 보고: "(6) 아스팔트 혼합물 생산시의 품질관리는 제6 장 ‘품질관리 및 검사’를 따른다. … 제육장 -> 제육,
'품질관리 및 검사'를 따른다. -> 품질관리 검사 ~ 로 읽고 있어"
측정(개발 전용 인식 모델, 20회): '및' 0/20 · '믿' 16~18/20, '제육 장' 18/20 · '제육장' 20/20.
실제 앞단 `neural_tts.pieces_for` 의 합성 전 글로 본다(글은 이 검사가 만든다).
  A '및' → '믿'(낱말일 때만 — '및' 이 든 다른 글자는 그대로 없음)
  B '제육 장'·'제삼 절' → 붙임
  C 따옴표 지움(글은 남음)
  D SAPI 길(reading_pieces)·영어 조각은 그대로
수정 전 코드로 A·B·C 실패."""
import os, sys, re

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from viewer.study import neural_tts as N
from viewer.study import tts_text as T

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


def ko(s):
    return " ".join(t for t, lg in N.pieces_for(s, True, True) if lg == "ko")


S = "(6) 아스팔트 혼합물 생산시의 품질관리는 제6 장 ‘품질관리 및 검사’를 따른다."
k = ko(S)
chk("믿 검사" in k and not re.search(r"(?<![가-힣])및(?![가-힣])", k), "A '및' → '믿'", k)
chk("제육장" in k and "제육 장" not in k, "B '제6 장' → '제육장'", k)
chk(not re.search(r"[‘’“”'\"]", k) and "품질관리 믿 검사를" in k, "C 따옴표 지움·글은 남음", k)

k2 = ko("시험 방법은 제3 절 및 제12 조를 따른다.")
chk("제삼절" in k2 and "제십이조" in k2 and "믿" in k2, "B 절·조도 붙임", k2)
k3 = ko("“시공 계획서”를 낸다.")
chk(k3.startswith("시공 계획서") and "“" not in k3, "C 큰따옴표도", k3)

sapi = " ".join(sp.text for sp, lg in T.reading_pieces(S))
chk("및" in sapi and "‘" in sapi, "D SAPI 길은 그대로", sapi)
en = N.pieces_for("The \"mix design\" follows Chapter 6 and Section 3.", True, True)
chk(en and en[0][1] == "en" and '"mix design"' in en[0][0], "D 영어 조각은 그대로", str(en))

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
