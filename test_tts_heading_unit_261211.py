# -*- coding: utf-8 -*-
"""261211-13(영상·음성 SOT §1.7 '★ 머리 기호로 시작하는 줄은 새 단위'·§1.13 '읽기 회귀 표').

사용자 보고: "'공시체 밀도 시험기 세트'를 '공시체 시험기 세트'로 읽어". 합성 전 글에는 '밀도' 가 있었다 — 텍스트 창의 제목·머리 줄
(`제3장 …`·`< … >`·`▊…`, 마침표 없음)이 다음 문장과 한 단위(약 300자)로 이어져 긴 조각에서 자연 음성이 삼켰다(20회 중 18 → 떼면 20/20).
글은 이 검사가 만든다(업무 PDF 를 쓰지 않는다). 실제 함수 `ReadAloud._units_of_rows`(화면·발표·mp3 한 길)·`neural_tts.pieces_for`.
  A 머리 기호로 시작하는 줄 앞에서 끊는다 — 제목 줄들은 따로, 본문 문장 단위에 제목이 섞이지 않는다
  B 보통 줄바꿈으로 이어진 문장은 그대로 한 단위(잘못 끊지 않음)
  C 묶음표를 지운 뒤 쉼표 앞 빈칸이 남지 않는다(`항온수조(60℃),` → `… 도,`)
  D 읽기 회귀 표(SOT §1.13)의 검사 파일 = `release_test.CHECK_SETS["read"]`, 파일이 모두 있다
수정 전 코드로 A·C·D 실패."""
import os, sys, re
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from viewer.widgets.read_aloud import ReadAloud
from viewer.study import neural_tts as N

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SENT = ("• 아스팔트 플랜트의 품질시험 장비는 사각형 체가름기, 원형 체가름기, 골재 편장석 측정기, 이론최대밀도 시험기, 마샬다짐기, "
        "몰드 탈형기, 열풍건조기, 전자식 저울, 마샬안정도 시험기, 항온수조(60℃), 공시체 밀도 시험기 세트, 아스팔트 함량 시험기 등이다.")
rows = [{"text": t, "rects": [(0, i * 20, 100, i * 20 + 10)]} for i, t in enumerate([
    "제3장 아스팔트 혼합물 생산", "< 아스팔트 플랜트(예) >", "▊아스팔트 플랜트의 품질시험 장비", SENT,
    "▊아스팔트 플랜트의 점검 방법", "1) 체크 리스트에 따라", "생산시설을 점검한다."])]
units = [u[0] for u in ReadAloud._units_of_rows(None, rows)]
body = [u for u in units if "공시체 밀도" in u]
chk(len(body) == 1 and "▊" not in body[0] and "제3장" not in body[0] and "<" not in body[0]
    and body[0].lstrip("• ").startswith("아스팔트 플랜트의 품질시험 장비는"), "A 본문 문장 단위에 제목 줄이 섞이지 않는다", body)
chk(any(u.strip() == "▊아스팔트 플랜트의 품질시험 장비" for u in units), "A 제목 줄은 따로 한 단위", units)
chk(any(u.startswith("▊아스팔트 플랜트의 점검 방법") and "체크" not in u for u in units), "A 다음 제목도 따로", units)
chk(any(u.startswith("1) 체크 리스트에 따라") and u.endswith("생산시설을 점검한다.") for u in units),
    "B 번호 줄 다음의 보통 줄바꿈은 한 문장으로 잇는다", units)

ko = " ".join(t for t, lg in N.pieces_for(SENT) if lg == "ko")
chk("밀도" in ko and not re.search(r"\s[,.]", ko), "C 쉼표·마침표 앞 빈칸 없음", ko)

sys.path.insert(0, os.path.join(HERE, "scripts"))
import release_test
rs = list(getattr(release_test, "CHECK_SETS", {}).get("read", ()))
sot = os.path.join(os.path.dirname(HERE), "영상 및 음성 작업 계획서.md")
tab = []
if os.path.isfile(sot):
    txt = open(sot, encoding="utf-8").read()
    m = re.search(r"### 1\.13 .*?\n(.*?)\n### |### 1\.13 .*?\n(.*?)\n## ", txt, re.S)
    sec = (m.group(1) or m.group(2)) if m else ""
    tab = sorted({x for x in re.findall(r"`(test_[\w]+\.py)`", sec) if x != "test_tts_heading_unit_261211.py" or "| 261211-13 |" in sec})
    chk(rs and sorted(x if x.endswith(".py") else x + ".py" for x in rs) == tab, "D 읽기 회귀 표 = CHECK_SETS['read']", (rs, tab))
else:
    print("SKIP - D SOT 없음(공개 저장소만 받은 기계)")
chk(all(os.path.isfile(os.path.join(HERE, x if x.endswith(".py") else x + ".py")) for x in rs) and rs, "D 묶음의 검사 파일이 모두 있다", rs)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
