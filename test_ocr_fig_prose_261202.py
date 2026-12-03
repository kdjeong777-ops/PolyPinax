# -*- coding: utf-8 -*-
"""261202-4: 그림 자리 안의 **문장 줄**은 본문에 남긴다 (텍스트 창 SOT §3.6.4, 단어학습 SOT §14.27).

정답 쌍 실측(D07): 그림 찾기가 표와 그 아래 설명 문단을 한 덩어리 '그림' 으로 묶어 설명 문장이 통째로 빠졌다(CER 19 → 26%).
  A  그래프 눈금·범례(`0 5 10 15 20`·`Time(days)`)는 뺀다 — 짧거나 숫자뿐
  B  그림 자리 안이라도 낱말 넷 이상·글자 16 이상(절반은 문자)으로 이어진 줄은 남긴다
  C  그림 자리 낱말의 절반 넘게가 글 줄이면 그 쪽의 그림 자리는 글 덩어리로 보고 모두 남긴다
**수정 전 코드로 B·C 실패.**
"""
import os, sys
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from viewer import text_extract2 as tx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def row(y, texts, x=100.0, lemma="fig:", h=30.0, gap=15.0, cw=22.0):
    out = []
    for t in texts:
        w = cw * len(t)
        out.append({"surface": t, "x0": x, "y0": y, "x1": x + w, "y1": y + h, "conf": 0.9, "lemma": lemma})
        x += w + gap
    return out


def body(words):
    rows = tx.lines_from_words(words, dpi=300, drop_figs=True)
    return " ".join(r.get("text", "") for r in rows)


# 본문 몇 줄(표지 없음) + 그래프
plain = []
for i in range(6):
    plain += row(300 + i * 60, ["본문", "글이", "여기에", "이어집니다"], lemma="")
graph = row(1000, ["0", "5", "10", "15", "20"], gap=120.0) + row(1060, ["Time(days)"])
t = body(plain + graph)
chk("Time" not in t and " 15 " not in (" " + t + " "), "A 그래프 눈금·범례는 본문에서 뺀다", t)
chk("이어집니다" in t, "A 본문은 그대로", t)

# 그림 자리 안 문장 줄 하나 + 눈금 여럿
mixed = graph + row(1150, ["여기에서", "체는", "규정하는", "금속망", "체를", "말한다"]) \
    + row(1250, ["0", "10"], gap=200.0) + row(1300, ["20", "30"], gap=200.0) + row(1350, ["40", "50"], gap=200.0) \
    + row(1400, ["A"]) + row(1450, ["B"]) + row(1500, ["C"]) + row(1550, ["D"])
t = body(plain + mixed)
chk("규정하는" in t and "금속망" in t, "B 그림 자리 안의 문장 줄은 남긴다", t)
chk("Time" not in t, "B 눈금·범례는 여전히 뺀다", t)

# 그림 자리가 사실은 설명 문단(문장 줄이 대부분)
para = []
for i in range(5):
    para += row(1000 + i * 50, ["중간층용", "혼합물을", "의미하며", "하중을", "전달한다"])
para += row(1300, ["표"])
t = body(plain + para)
chk(t.count("혼합물을") == 5 and " 표" in t, "C 문장 줄이 대부분인 그림 자리는 모두 남긴다", t)

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.exit(1 if fails else 0)
