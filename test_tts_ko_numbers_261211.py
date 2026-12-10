# -*- coding: utf-8 -*-
"""261211-4(영상·음성 SOT §1.8 의 6): 한국어 문장 속·앞 숫자는 한국어로 읽는다 — 엔진에 숫자를 넘기지 않는다.

사용자 원문: "한국어 문장을 읽을 때 한국어 문장 사이에 포함된 숫자는 반드시 한국어로 읽어. 한국어 문장의 앞에 있는 숫자도 한국어로 읽어"
결정(사용자, 261211): 소수점·절 번호는 '쩜', 영문 기호 뒤 규격 번호는 한 자리씩.
실제 읽기 길의 합성 전 글로 본다 — SAPI 길 `tts_text.reading_pieces`(화면 읽기·mp3 한 길)와 자연 음성 길 `neural_tts.pieces_for`.
  A 한국어 조각에 아라비아 숫자가 남지 않는다(두 길 모두) · 표의 기대 글
  B 영어 문장·영어 조각의 숫자는 그대로
  C 자연 음성 ①·Ⅵ 도 한글 수사
수정 전 코드로 A·C 실패."""
import os, sys, re

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from viewer.study import tts_text as T
from viewer.study import neural_tts as N

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


def ko_text(s):
    return " | ".join(sp.text for sp, lg in T.reading_pieces(s) if lg == "ko")


def neural_ko(s):
    return " | ".join(t for t, lg in N.pieces_for(s, True, True) if lg == "ko")


TABLE = [
    ("3.2 아스팔트 혼합물의 배합 설계", "삼 쩜 이 아스팔트 혼합물의 배합 설계"),          # 문장 앞 절 번호
    ("3.2.1 일반 사항", "삼 쩜 이 쩜 일 일반 사항"),
    ("12.4 시공 관리", "십이 쩜 사 시공 관리"),
    ("0.25 이하로 한다.", "영 쩜 이오 이하로 한다."),                                    # 문장 앞이라도 0.xx 는 소수
    ("공극률 4.5% 이다.", "공극률 사 쩜 오 퍼센트 이다."),
    ("함량은 5.25 이다.", "함량은 오 쩜 이오 이다."),                                    # 문장 속 소수 — 소수부는 한 자리씩
    ("골재 최대 치수는 13 mm 이다.", "골재 최대 치수는 십삼 밀리미터 이다."),
    ("온도는 160℃ 에서 170℃ 사이로 한다.", "온도는 백육십 도 에서 백칠십 도 사이로 한다."),
    ("KS F 2337 에 따라 시험한다.", "KS F 이삼삼칠 에 따라 시험한다."),                  # 규격 번호 한 자리씩
    ("KS F 2302 에 따른다.", "KS F 이삼공이 에 따른다."),                               # 0 은 '공'
    ("SMA 13 혼합물", "SMA 십삼 혼합물"),                                               # 3자리 이하는 수
    ("2026년 6월 10일", "이천이십육년 유월 십일"),
    ("기준일 2026-10-08 이다.", "기준일 이천이십육년 시월 팔일 이다."),
    ("10~20 개소", "십에서 이십 개소"),                                                 # '개소' 는 한자어 — 셈 단위 '개' 아님
    ("5개년 계획", "오개년 계획"),
    ("3개의 시료와 2~3시간", "세 개의 시료와 두 시간에서 세 시간"),                      # 고유어 셈 단위는 그대로
    ("1) 품질시험 장비", "일) 품질시험 장비"),
    ("총 12000톤", "총 만이천톤"),
    ("면적 1,250㎡ 이다.", "면적 천이백오십 제곱미터 이다."),
    ("제3장 시공", "제삼장 시공"),
    ("10000 개 이상", "만 개 이상"),
]
for src, want in TABLE:
    got = ko_text(src)
    chk(got == want, "A " + src, "→ " + got)

SAMPLES = [s for s, _w in TABLE] + ["아스팔트 함량 5.5% 와 Marshall stability test procedure 120 kN 기준",
                                    "항온수조(60 도)와 공시체 1개"]
left = [(s, ko_text(s)) for s in SAMPLES if re.search(r"\d", ko_text(s))]
chk(not left, "A 한국어 조각에 숫자가 남지 않는다(SAPI 길)", str(left[:3]))
left = [(s, neural_ko(s)) for s in SAMPLES if re.search(r"\d", neural_ko(s))]
chk(not left, "A 한국어 조각에 숫자가 남지 않는다(자연 음성 길 pieces_for)", str(left[:3]))

en = T.reading_pieces("The layer is 25 mm thick in 2026.")
chk(len(en) == 1 and en[0][1] == "en" and "25" in en[0][0].text and "2026" in en[0][0].text,
    "B 영어 문장 숫자는 그대로", en[0][0].text if en else "")
mix = T.reading_pieces("아스팔트 함량 5.5% 와 Marshall stability test procedure 120 kN 기준")
en_part = [sp.text for sp, lg in mix if lg == "en"]
chk(en_part and "120" in en_part[0], "B 한국어 문장 속 긴 영어 구절의 숫자는 영어로", str(en_part))

s = neural_ko("① 골재 체가름 ② 부속서 Ⅵ 를 따른다.")
chk("일 골재" in s and "이 부속서" in s and "부속서 육" in s and not re.search(r"\d", s), "C 자연 음성 ①②·Ⅵ → 한글 수사", s)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
