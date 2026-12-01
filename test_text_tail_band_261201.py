"""261201-36(텍스트 창 SOT §3.6.6): 꼬리말은 '큰 빈틈(2.0배) 뒤에 남은 띠가 **두 개 이하**' 일 때만.

종전 `text_extract2._tail_band_start` 는 끝에서 **셋째 띠**까지 보아, 큰 빈틈 뒤 세 줄짜리 마지막 문단도
꼬리말로 떼어 단 밖으로 옮길 수 있었다(결정 기록 — 텍스트 창 변경상세 아카이브 §3.6.6 '기준 2.0배 + 남은 띠 2개 이하').
표본 80개 PDF 933쪽에서는 둘·셋이 갈리는 쪽이 없었다 — 결정대로 둘로 맞춘다.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from viewer import text_extract2 as tx   # noqa: E402

FAILS = []


def chk(ok, name, info=""):
    print(("PASS - " if ok else "FAIL - ") + name + ("" if ok else "  " + str(info)))
    if not ok:
        FAILS.append(name)


def bands(n_body, n_tail, gap=60.0, pitch=14.0, h=10.0):
    out, y = [], 100.0
    for _ in range(n_body):
        out.append({"y0": y, "y1": y + h})
        y += pitch
    y += gap
    for _ in range(n_tail):
        out.append({"y0": y, "y1": y + h})
        y += pitch
    return out


b1 = bands(10, 1)
chk(tx._tail_band_start(b1) == 10, "A 큰 빈틈 뒤 한 띠 = 꼬리말", tx._tail_band_start(b1))
b2 = bands(10, 2)
chk(tx._tail_band_start(b2) == 10, "B 큰 빈틈 뒤 두 띠 = 꼬리말", tx._tail_band_start(b2))
b3 = bands(10, 3)
chk(tx._tail_band_start(b3) is None, "C 큰 빈틈 뒤 세 띠는 꼬리말이 아니다(마지막 문단)", tx._tail_band_start(b3))
b0 = bands(10, 0)
chk(tx._tail_band_start(b0) is None, "D 빈틈 없으면 없음", tx._tail_band_start(b0))

print()
if FAILS:
    print("=== FAILURE (%d) ===" % len(FAILS))
    for f in FAILS:
        print(" - " + f)
    sys.exit(1)
print("ALL PASS")
