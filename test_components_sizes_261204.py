# -*- coding: utf-8 -*-
"""261204-25(릴리스 SOT §14.5 U16, SOT 점검 J5): 구성요소 크기는 바이트 상수 하나에서.

수식 OCR 묶음이 상수 148,303,958 B(약 141MB)인데 코드 주석 150MB·창 글·SOT 160MB 로 갈렸다.
  A  구성요소 창 안내 글(`update_controller`)의 '약 NMB' 가 상수(`MODEL_BYTES`·`MT_BYTES`·`MATH_BYTES`)를 1024² 로 나눈 값과 2% 안
  B  `update_controller` 의 `_comp_specs` 주석·릴리스 SOT U16 의 크기도 같다
**수정 전 코드로 A·B 실패**(160MB·150MB).
"""
import os, re, sys
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def src(rel):
    return open(os.path.join(HERE, rel), encoding="utf-8").read()


def const(rel, name):
    return int(re.search(r"^%s\s*=\s*(\d+)" % name, src(rel), re.M).group(1))


MIB = {"voice": const("viewer/study/neural_tts.py", "MODEL_BYTES") / 1024 ** 2,
       "mt": const("viewer/study/offline_mt.py", "MT_BYTES") / 1024 ** 2,
       "math": const("viewer/math_ocr.py", "MATH_BYTES") / 1024 ** 2}


def near(shown, key):
    return abs(shown - MIB[key]) / MIB[key] <= 0.02


uc = src("viewer/update_controller.py")
for key, pat in (("voice", r"Supertonic 3 약 (\d+)MB"), ("mt", r"OPUS-MT 약 (\d+)MB"), ("math", r"Pix2Text 약 (\d+)MB")):
    m = re.search(pat, uc)
    chk(m and near(int(m.group(1)), key), "A 구성요소 창 글 %s 크기 = 상수" % key,
        "%s vs %.0f" % (m and m.group(1), MIB[key]))

m = re.search(r"수식 OCR 모델 약 (\d+)MB", uc)
chk(m and near(int(m.group(1)), "math"), "B _comp_specs 주석 수식 크기 = 상수", str(m and m.group(1)))
rel = open(os.path.join(os.path.dirname(HERE), "릴리스 작업 계획서.md"), encoding="utf-8").read() \
    if os.path.exists(os.path.join(os.path.dirname(HERE), "릴리스 작업 계획서.md")) else None
if rel is None:
    print("SKIP - B 릴리스 SOT 가 없다(공개 저장소만 받은 기계)")
else:
    for key, pat in (("voice", r"자연 음성 약 (\d+)MB"), ("mt", r"번역 약 (\d+)MB"), ("math", r"수식 약 (\d+)MB"),
                     ("math", r"pix2text-\d+\.zip`\(약 (\d+)MB")):
        ms = re.findall(pat, rel)
        chk(ms and all(near(int(x), key) for x in ms), "B 릴리스 SOT U16 의 %s 크기 = 상수" % key, str(ms))

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
