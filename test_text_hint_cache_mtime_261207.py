# -*- coding: utf-8 -*-
"""261207-43: 이웃 쪽 단 경계 힌트의 캐시(`_judge_alone`)는 파일 수정 시각을 키에 넣는다 (텍스트 창 SOT §3.6.4).

`text_extract2` 가 `os` 를 들이지 않아 `os.path.getmtime` 이 NameError → `except` 가 삼켜 수정 시각이 늘 None 이었다.
같은 경로의 파일을 고쳐도 옛 판정(단 경계)을 그대로 썼다.

A. 2단 쪽을 판정하면 경계 x 가 나온다(같은 파일·같은 수정 시각이면 캐시)
B. 같은 경로를 1단 쪽으로 바꿔 쓰면(수정 시각 바뀜) 다시 판정해 None — 수정 전 코드는 옛 경계를 그대로 돌려줬다
C. 다시 2단으로 바꾸면 다시 경계
"""
import os, sys, tempfile, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fitz
from viewer import text_extract2 as tx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


WORDS = ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon").split()


def write(path, two_col, stamp):
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    y = 70
    for i in range(40):
        if two_col:
            pg.insert_text((50, y), " ".join(WORDS[(i + j) % len(WORDS)] for j in range(5)), fontsize=9)
            pg.insert_text((320, y), " ".join(WORDS[(i + j + 3) % len(WORDS)] for j in range(5)), fontsize=9)
        else:
            pg.insert_text((50, y), " ".join(WORDS[(i + j) % len(WORDS)] for j in range(13)), fontsize=9)
        y += 17
    d.save(path)
    d.close()
    os.utime(path, (stamp, stamp))           # 수정 시각을 확실히 다르게


def judge(path):
    d = fitz.open(path)
    try:
        return tx._judge_alone(d, path, 0)
    finally:
        d.close()


tmp = tempfile.mkdtemp(prefix="polypdf_t43_")
pdf = os.path.join(tmp, "doc.pdf")
tx._HINT_CACHE.clear()
t0 = time.time() - 1000
write(pdf, True, t0)
g1 = judge(pdf)
chk(g1 is not None, "A 2단 쪽은 경계 x", repr(g1))
chk(judge(pdf) == g1, "A 같은 파일·같은 수정 시각이면 같은 값(캐시)")

write(pdf, False, t0 + 100)
g2 = judge(pdf)
chk(g2 is None, "B 같은 경로를 1단으로 고치면 다시 판정해 None(옛 경계를 쓰지 않음)", repr(g2))

write(pdf, True, t0 + 200)
g3 = judge(pdf)
chk(g3 is not None, "C 다시 2단으로 고치면 다시 경계", repr(g3))

print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.exit(1 if fails else 0)
