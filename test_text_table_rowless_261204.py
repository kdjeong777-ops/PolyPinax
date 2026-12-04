# -*- coding: utf-8 -*-
"""261204-50: 행 선 없는 표는 낱말 자리로 행·열을 다시 세운다 (텍스트 창 SOT §3.0 규칙 12).

사용자 지시 '고쳐' — 6행 표가 `[표 2열 × 2행]`. 검사가 만든 PDF:
  ① 학술지 꼴 표 — 바깥 틀·첫 칸 뒤 세로선·머리줄 아래 선만(행 사이·다른 칸 사이 선 없음), 머리 5칸 + 몸 6행, 끝 칸 값에 위첨자 `a`
  ② 선이 다 있는 3열 × 3행 표(칸 하나는 글이 두 줄로 줄바꿈) — 건드리지 않는다
  ③ 선이 다 있고 행마다 칸이 모두 세 줄로 줄바꿈된 3열 × 3행 표 — 줄 수만 보면 ① 과 같지만 행마다 몫이 비슷해 건드리지 않는다
     (`REGRID_ROW_SHARE`, 표본 훑기에서 6행 표가 48행으로 갈리던 것 — 그 조건 전 코드로 실패)
  준비  pdfplumber(`_tables_raw`)가 ① 을 몸 한 행에 여섯 줄을 몰아 넣는다(아니면 이 검사는 아무것도 보지 않는다)
  A  `_tables` — ① 은 5열 × 7행, 칸 글이 제자리(위첨자는 같은 행 끝 칸), ② 는 pdfplumber 결과 그대로
  B  텍스트 창 '표·그림 생략' — ① 은 `[표 5열 × 7행]`
  C  형식 변환이 받는 표(`convert.source` 와 같은 `_tables`)도 같다 — 몸 행마다 칸 5
**수정 전 코드로 A·B·C 실패**.
"""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fitz
from viewer import text_extract2 as tx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


FS = 9.0
HEAD = ["Air Voids", "Grade", "Size", "Specimen", "R2"]
BODY = [["5%", "PG", "Large", "Beam", "1.000"], ["5%", "PG+6", "Standard", "Beam", "0.982"],
        ["4%", "PG", "Standard", "Cylinder", "0.856"], ["4%", "PG+6", "Standard", "Cylinder", "0.855"],
        ["5%", "PG", "Standard", "Beam", "0.835"], ["4%", "PG", "Large", "Cylinder", "0.386"]]
XS = [120, 190, 250, 330, 420]


def make(path):
    d = fitz.open()
    p = d.new_page(width=612, height=792)
    p.insert_text((120, 74), "TABLE 1 Highest values for test sections", fontsize=FS)
    # 바깥 틀 + 첫 칸 뒤 세로선 하나 + 머리줄 아래 선 — 칸 사이·행 사이 선 없음(표본 표와 같은 꼴)
    p.draw_rect(fitz.Rect(115, 82, 490, 188), color=(0, 0, 0), width=0.7)
    p.draw_line((180, 82), (180, 188), color=(0, 0, 0), width=0.7)
    p.draw_line((115, 98), (490, 98), color=(0, 0, 0), width=0.7)
    for x, t in zip(XS, HEAD):
        p.insert_text((x, 94), t, fontsize=FS)
    for i, row in enumerate(BODY):
        y = 112 + 13 * i
        for x, t in zip(XS, row):
            p.insert_text((x, y), t, fontsize=FS)
        if i < 3:
            p.insert_text((XS[-1] + fitz.get_text_length(row[-1], fontsize=FS) + 2, y - 4), "a", fontsize=5.5)
    # ② 선이 다 있는 표(칸 하나 줄바꿈)
    xs, ys = (120, 250, 370, 490), (300, 330, 352, 374)
    for y in ys:
        p.draw_line((xs[0], y), (xs[-1], y), color=(0, 0, 0), width=0.7)
    for x in xs:
        p.draw_line((x, ys[0]), (x, ys[-1]), color=(0, 0, 0), width=0.7)
    p.insert_text((126, 312), "long name of the", fontsize=FS)
    p.insert_text((126, 324), "first item", fontsize=FS)
    for r, y in enumerate((318, 344, 366)):
        for c, x in enumerate((256, 376)):
            p.insert_text((x, y), "w%d%d" % (r, c), fontsize=FS)
    for r, y in enumerate((344, 366)):
        p.insert_text((126, y), "item %d" % (r + 2), fontsize=FS)
    p.insert_text((120, 290), "TABLE 2 Ruled table", fontsize=FS)
    # ③ 선이 다 있고 행마다 칸이 모두 세 줄로 줄바꿈된 3열 × 3행 표(문제·원인·대책 꼴) — 줄 수가 같아도 행마다 몫이 비슷
    xs, ys = (120, 250, 370, 490), (430, 470, 510, 550)
    for y in ys:
        p.draw_line((xs[0], y), (xs[-1], y), color=(0, 0, 0), width=0.7)
    for x in xs:
        p.draw_line((x, ys[0]), (x, ys[-1]), color=(0, 0, 0), width=0.7)
    for r, y in enumerate(ys[:-1]):
        for c, x in enumerate(xs[:-1]):
            for k in range(3):
                p.insert_text((x + 6, y + 11 + 11 * k), "c%d%d line %d" % (r, c, k), fontsize=FS)
    p.insert_text((120, 420), "TABLE 3 Wrapped cells", fontsize=FS)
    d.save(path)
    d.close()


tmp = tempfile.mkdtemp(prefix="pp_rowless_")
pdf = os.path.join(tmp, "rowless.pdf")
make(pdf)

raw = tx._real_tables(tx._tables_raw(pdf, 0))
one = [rows for bb, rows in raw if bb[1] < 200]
two = [rows for bb, rows in raw if 250 < bb[1] < 400]
three = [rows for bb, rows in raw if bb[1] > 400]
chk(three and len(three[0]) == 3 and all(len(str(c).split("\n")) == 3 for r in three[0] for c in r),
    "준비 — ③ 은 행마다 칸이 모두 세 줄(줄 수만 보면 행 선 없는 표와 같다)", str(three[:1])[:200])
chk(one and any(len(str(c or "").split("\n")) >= 6 for r in one[0] for c in r),
    "준비 — pdfplumber 가 행 선 없는 표의 몸을 한 행에 몰아 넣는다", str(one[:1]))

got = tx._tables(pdf, 0)
g1 = [rows for bb, rows in got if bb[1] < 200]
g2 = [rows for bb, rows in got if 250 < bb[1] < 400]
g3 = [rows for bb, rows in got if bb[1] > 400]
shape = (len(g1[0]), max(len(r) for r in g1[0])) if g1 else None
chk(shape == (7, 5), "A 행 선 없는 표 — 5열 × 7행", str(shape))
if g1 and shape == (7, 5):
    chk(g1[0][0] == HEAD, "A 머리줄 칸", str(g1[0][0]))
    want = [list(r) for r in BODY]
    for i in range(3):
        want[i][-1] += " a"
    chk(g1[0][1:] == want, "A 몸 칸이 제자리(위첨자는 같은 행 끝 칸)", str(g1[0][1:3]))
chk(two and g2 and g2[0] == two[0], "A 선이 다 있는 표는 그대로", str(g2[:1]))
chk(three and g3 and g3[0] == three[0], "A 줄바꿈 칸이 행마다 같은 줄 수인 여러 행 표도 그대로(REGRID_ROW_SHARE)", str(g3[:1])[:200])

doc = fitz.open(pdf)
texts = [r.get("text") or "" for r in tx.page_lines(doc, pdf, 0, tables="omit_all", join_lines=True)]
chk("[표 5열 × 7행]" in texts, "B 텍스트 창 '표·그림 생략' — [표 5열 × 7행]", str([t for t in texts if t.startswith("[표")]))
doc.close()

from viewer.convert import source as _src
cv = _src.PageSource(pdf) if hasattr(_src, "PageSource") else None
if cv is not None:
    try:
        ct = [rows for bb, rows in cv.tables(0) if bb[1] < 200]
    finally:
        try:
            cv.close()
        except Exception:
            pass
    chk(ct and all(len(r) == 5 for r in ct[0][1:]) and len(ct[0]) == 7, "C 형식 변환이 받는 표도 5열 × 7행", str(ct[:1])[:200])
else:
    chk(False, "C 형식 변환 PageSource 를 찾는다")

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
