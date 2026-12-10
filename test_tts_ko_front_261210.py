# -*- coding: utf-8 -*-
"""261210-8(영상·음성 SOT §1.10 '★ 한국어 목소리 앞단'): 자연 음성 한국어 조각의 약어·기호를 소리 낼 말로 바꾼다.

사용자 원문: "읽기시 쇠소리는 없어졌어. 그런데, 현재는 읽다가 중간에 일부 단어나 글자 일부를 건너띄어서 읽어"
재현(사용자 화면 — 아스팔트 지침 77쪽 글): 한국어 목소리가 SMA·± 같은 것을 삼킨다(한글로 적은 것보다 짧다).
결정(2026-12-10) '읽기 전 글 다듬기 (Recommended)'.
  A 실제 `pieces_for`(자연 음성 길) — 약어 → 한글 글자 이름, ± → 플러스마이너스, ①② → 한글 수사(261211-4 — 종전 숫자), Ⅵ → 육, 한글 사이 마침표 → 띄어쓰기, 머리 기호 지움
  B SAPI 길(`reading_pieces`)·영어 조각은 그대로
  C (모델이 있으면) 실제 합성 — 'SMA와 배수성' 이 '에스엠에이와 배수성' 만큼 길다(삼키지 않는다)
수정 전 코드로 A·C 실패."""
import os, sys, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from viewer.study import neural_tts as N, tts_text

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def neural(t):
    return " ".join(x for x, lg in N.pieces_for(t, True, True))


s1 = neural("다만, 질량 범위는 목표질량의 ± 10 kg (SMA와 배수성.저소음 아스팔트 혼합물 ±5 kg) 이상이어야 한다.")
chk("에스엠에이와" in s1 and "SMA" not in s1, "A 대문자 약어 → 한글 글자 이름", s1)
chk(s1.count("플러스마이너스") == 2 and "±" not in s1, "A ± → 플러스마이너스", s1)
chk("배수성 저소음" in s1 and "배수성.저소음" not in s1, "A 한글 사이 마침표 → 띄어쓰기", s1)
s2 = neural("• 오차는 ①배치당 기준과 ②배치당 기준을 모두 만족한다.")
chk("•" not in s2 and "①" not in s2 and "일 배치당" in s2 and "이 배치당" in s2, "A 머리 기호 지움·①② → 한글 수사", s2)
s3 = neural("■부속서 Ⅵ 를 따른다.")
chk("■" not in s3 and "부속서 육" in s3, "A ■ 지움·Ⅵ → 육", s3)

sp = " ".join(x.text for x, lg in tts_text.reading_pieces("SMA와 ±5 kg 이다."))
chk("SMA" in sp and "±" in sp, "B SAPI 길은 그대로(약어를 잘 읽는다)", sp)
en = neural("The SMA mixture is tested.")
chk("SMA" in en, "B 영어 조각은 그대로", en)

if N.engine_importable() and N.model_ready():
    out = {}

    def run():
        s = N.Synth()
        (t, lg), = N.pieces_for("SMA와 배수성", True, True)
        out["a"] = len(s.generate(t, lg, 0, 6, 1.0))
        out["b"] = len(s.generate("에스엠에이와 배수성", "ko", 0, 6, 1.0))
    th = threading.Thread(target=run); th.start(); th.join()
    da, db = out["a"] / 2 / N.SAMPLE_RATE, out["b"] / 2 / N.SAMPLE_RATE
    chk(da >= db - 0.1, "C 실제 합성 — 'SMA와 배수성' 이 한글로 적은 것만큼 길다(삼키지 않는다)", "%.2f초 대 %.2f초" % (da, db))
else:
    print("SKIP - C 자연 음성 모델·엔진 없음")

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
