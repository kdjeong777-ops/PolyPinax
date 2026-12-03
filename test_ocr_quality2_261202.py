# -*- coding: utf-8 -*-
"""261202-4 2차: OCR 품질 — 한글 획 혼동·한글↔라틴 빈칸·캡션 지키기·표 글 몫 문턱
(텍스트 창 SOT §3.6.3 ⑦·§3.6.13·§3.5.2, 단어학습 SOT §14.B·§14.27).

  A  한글 획 하나 혼동(`시혐`→`시험`)을 말뭉치 점수로 고친다 — 문턱 아래는 그대로, `…이나` 는 후보 아님, 쪽의 줄을 **한 번에** 묻는다
  B  OCR 낱말 `타설시`·`Tokyo` 가 붙어 있어도 빈칸 — 화면 줄 목록과 study.db 본문이 같게
  C  쪽 아래 그림 캡션(`Figure 2. …`)은 옆 쪽에 비슷한 캡션이 있어도 꼬리말로 버리지 않는다(진짜 꼬리말은 그대로 버림)
  D  가로줄 둘·글 몫 0.25 인 덩어리는 표(종전 문턱 0.35 에서는 표가 아니었다)
**수정 전 코드로 A(함수 없음)·B·C·D 실패.**
"""
import os, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fitz
from PIL import Image, ImageDraw
from viewer import text_extract2 as tx
from viewer.study import ocr

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


# ── A 한글 획 혼동 ────────────────────────────────────────────────
SC = {"시혐": -30.0, "시험": -12.0, "혼함물": -28.0, "혼합물": -26.0, "있으나": -10.0}
calls = []


def fake_scores(words):
    calls.append(list(words))
    return [SC.get(w, -40.0) for w in words]


orig = getattr(tx, "_kiwi_scores", None)
tx._kiwi_scores = fake_scores
try:
    fix = getattr(tx, "fix_ko_confusion_rows", None)
    chk(fix is not None, "A 함수 fix_ko_confusion_rows 가 있다")
    if fix is not None:
        out = fix(["이 시혐 결과", "혼함물 비율", "그렇게 학생이나"])
        chk(out[0] == "이 시험 결과", "A 점수 차가 문턱(4.0) 넘으면 바꾼다", out[0])
        chk(out[1] == "혼함물 비율", "A 문턱(차 2.0) 아래면 그대로", out[1])
        chk(out[2] == "그렇게 학생이나", "A `…이나` 는 그대로", out[2])
        chk(len(calls) == 1, "A 쪽의 줄을 한 번에 묻는다(자식 프로세스 왕복 한 번)", str(len(calls)))
        chk(all("학생이다" not in c for c in calls), "A `…이나` 의 `나` 는 후보로 삼지 않는다")
    tx._kiwi_scores = lambda words: None
    if fix is not None:
        chk(fix(["이 시혐 결과"]) == ["이 시혐 결과"], "A kiwi 를 못 쓰면 그대로")
finally:
    tx._kiwi_scores = orig


# ── B 한글 ↔ 라틴 빈칸 ────────────────────────────────────────────
def w(s, x0, x1, y0=100.0, y1=130.0):
    return {"surface": s, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "conf": 0.9}


words = [w("콘크리트", 100, 220), w("타설시", 228, 318), w("Tokyo", 320, 420), w("공법을", 428, 518), w("썼다", 526, 586)]
rows = tx.lines_from_words(words, dpi=300)
txt = " ".join(r.get("text", "") for r in rows)
chk("타설시 Tokyo" in txt, "B 화면 줄: 한글↔라틴은 붙어 있어도 빈칸", txt)
chk("Tokyo 공법을" in txt, "B 화면 줄: 라틴↔한글도 빈칸", txt)
body = ocr._join_words_by_gap(words)
chk("타설시 Tokyo" in body, "B study.db 본문도 같게", body)

# ── C 캡션은 꼬리말이 아니다 ──────────────────────────────────────
W, H = 595.0, 842.0
root = tempfile.mkdtemp(prefix="polypdf_cap_")
try:
    dst = os.path.join(root, "cap.pdf")
    doc = fitz.open()
    for pi in range(3):
        pg = doc.new_page(width=W, height=H)
        for i in range(14):
            pg.insert_text((120, 140 + i * 26), "body line %d of page %d here" % (i + 1, pi), fontsize=11)
        pg.insert_text((120, H - 80), "Figure %d. Test results of the sample" % (pi + 1), fontsize=9)
        pg.insert_text((250, H - 40), "Highway Design Manual", fontsize=9)
    doc.save(dst)
    doc.close()
    d = fitz.open(dst)
    frags = []
    for b in d[1].get_text("dict").get("blocks", []):
        for ln in b.get("lines", []):
            t = "".join(sp.get("text", "") for sp in ln.get("spans", []))
            if t.strip():
                frags.append((tuple(ln["bbox"]), t.strip(), 10.0))
    keep, _n = tx.drop_edge_frags(frags, d[1])
    kt = [t for _r, t, _s in keep]
    chk(any(t.startswith("Figure 2.") for t in kt), "C 그림 캡션은 버리지 않는다", str(kt[-3:]))
    chk("Highway Design Manual" not in kt, "C 진짜 꼬리말은 그대로 버린다", str(kt[-3:]))
    chk(sum(1 for t in kt if t.startswith("body line")) == 14, "C 본문은 그대로")
    d.close()
finally:
    shutil.rmtree(root, ignore_errors=True)

# ── D 표 글 몫 문턱 ───────────────────────────────────────────────
img = Image.new("L", (1200, 1200), 255)
dr = ImageDraw.Draw(img)
X0, Y0, X1, Y1 = 198, 198, 1002, 600          # 6px 칸에 맞춤
dr.rectangle((X0, Y0, X1, Y0 + 3), fill=0)     # 위 가로줄
dr.rectangle((X0, Y1 - 3, X1, Y1), fill=0)     # 아래 가로줄
dr.rectangle((X0, Y0, X0 + 3, Y1), fill=0)     # 왼쪽 세로줄
dr.rectangle((X1 - 3, Y0, X1, Y1), fill=0)     # 오른쪽 세로줄
tw = []
for k in range(20):                             # 글자 잉크 + 그 낱말 상자(5×2 칸) — 글 몫 약 0.25
    x = 234 + (k % 5) * 150
    y = 270 + (k // 5) * 96
    dr.rectangle((x, y, x + 29, y + 11), fill=0)
    tw.append({"surface": "abc", "x0": x, "y0": y, "x1": x + 29, "y1": y + 11, "conf": 0.9})
figs, tabs = ocr.find_regions(img, tw)
chk(len(tabs) == 1, "D 가로줄 둘·글 몫 약 0.25 → 표", "tabs=%s figs=%s" % (tabs, figs))
chk(not figs, "D 그림으로 보지 않는다", str(figs))
chk(abs(ocr.REGION_TABLE_TEXT - 0.2) < 1e-9, "D 문턱은 0.2(§14.B)", str(ocr.REGION_TABLE_TEXT))

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
