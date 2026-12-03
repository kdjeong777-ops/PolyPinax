# -*- coding: utf-8 -*-
"""261203-1: 단 사이 세로 괘선으로 두 단 가르기·괘선 위 머리말·단 판정 API (텍스트 창 SOT §3.6.4·§3.5.2).

  A  글자층 문제지 꼴 — 가운데 괘선, 단마다 줄 셋(풀이 여백), 좌·우 단 글이 한 줄(span)로 묶인 줄이 있어도 왼쪽 단 끝까지 → 오른쪽 단,
     괘선을 가로지르는 줄이 없다. `layout_out` 은 두 단·경계 x·괘선, 줄마다 `col`
  B  괘선 위 머리말(`Even form 2`)은 옆 쪽에 되풀이되면 텍스트 창에서 빠지고 `edges_out` 으로 돌려받는다
  C  표(같은 높이로 뻗은 세로 줄 셋)·가운데에서 비낀 줄은 괘선이 아니다 · 한쪽 단 안 상자 테두리가 있어도 괘선은 찾는다
  D  스캔 쪽(OCR 낱말) — 그림의 가운데 세로 줄로 가르고, 괘선 양쪽에 붙은 낱말을 한 줄 조각으로 묶지 않는다
**수정 전 코드로 A·B·C(함수 없음)·D 실패.**
"""
import os, sys, io
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fitz
from PIL import Image, ImageDraw
from viewer import text_extract2 as tx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


W, H = 595.0, 842.0
RX = W / 2.0
LEFT = ["1. Alpha beta gamma delta epsilon", "zeta eta theta iota kappa lambda", "mu nu xi omicron pi rho? [3 pts]"]
RIGHT = ["2. Sigma tau upsilon phi chi psi", "omega one two three four five six", "seven eight nine ten? [4 pts]"]


def exam_doc(n_pages=3, merged=True):
    doc = fitz.open()
    for k in range(n_pages):
        pg = doc.new_page(width=W, height=H)
        pg.draw_line((RX, 120), (RX, 800), width=0.6)
        pg.insert_text((60, 95), "Even form", fontsize=10)
        pg.insert_text((480, 95), str(k + 2), fontsize=10)
        for i in range(3):
            y = 160 + 16 * i
            if merged and i == 0:
                # 좌·우 단 글이 span 하나 — 글자층이 같은 높이의 두 단 글을 한 줄로 준 꼴
                pad = " " * 9
                pg.insert_text((50, y), LEFT[i] + pad + RIGHT[i], fontsize=9)
            else:
                pg.insert_text((50, y), LEFT[i], fontsize=9)
                pg.insert_text((310, y), RIGHT[i], fontsize=9)
        for i in range(3):              # 아래 문항(풀이 여백 뒤)
            y = 520 + 16 * i
            pg.insert_text((50, y), "%s %d" % (LEFT[i], i), fontsize=9)
            pg.insert_text((310, y), "%s %d" % (RIGHT[i], i), fontsize=9)
    buf = doc.tobytes()
    return fitz.open("pdf", buf)


# ── A 글자층 문제지 ────────────────────────────────────────────────
doc = exam_doc()
span_ok = any(ln["bbox"][0] < RX < ln["bbox"][2]
              for b in doc[0].get_text("dict")["blocks"] for ln in b.get("lines", []))
chk(span_ok, "A (전제) 시험 쪽에 괘선을 가로지르는 글자층 줄이 있다")
lay = {}
try:
    rows = tx.page_lines(doc, "", 0, tables="off", join_lines=False, layout_out=lay)
except TypeError:
    rows = tx.page_lines(doc, "", 0, tables="off", join_lines=False)
cross = [r["text"] for r in rows if r.get("rect") and r["rect"][0] < RX - 5 and r["rect"][2] > RX + 5]
chk(not cross, "A 괘선을 가로지르는 줄이 없다", str(cross[:2]))
texts = [r["text"] for r in rows]
li = [i for i, t in enumerate(texts) if any(t.startswith(x[:8]) for x in LEFT)]
ri = [i for i, t in enumerate(texts) if any(t.startswith(x[:8]) for x in RIGHT)]
chk(li and ri and max(li) < min(ri), "A 왼쪽 단(위·아래 문항 모두) 끝까지 읽은 뒤 오른쪽 단", str(texts))
chk(lay.get("cols") == 2 and lay.get("gutter") and abs(lay["gutter"] - RX) < 2, "A layout_out: 두 단·경계 x", str(lay))
chk(bool(lay.get("rule")) and abs(lay["rule"][0] - RX) < 2, "A layout_out: 괘선", str(lay.get("rule")))
cols = {r["text"][:8]: r.get("col") for r in rows}
chk(cols.get(LEFT[0][:8]) == 1 and cols.get(RIGHT[0][:8]) == 2, "A 줄마다 col(1 왼쪽·2 오른쪽)", str(cols))
regs = lay.get("regions") or []
chk(any(g.get("cols") == 2 for g in regs) and all("region" in r for r in rows), "A regions·줄의 region", str(regs))
two = [g for g in regs if g.get("cols") == 2]
chk(len(two) == 1 and len(two[0].get("cols_x") or []) == 2 and two[0]["cols_x"][0][1] <= two[0]["cols_x"][1][0] + 1,
    "A 괘선 쪽은 두 단 구역 하나·단마다 x 범위(cols_x)", str(regs))

# ── B 괘선 위 머리말 ──────────────────────────────────────────────
edges = []
rows_b = tx.page_lines(doc, "", 1, tables="off", join_lines=False, edges_out=edges)
chk(not any("Even form" in r["text"] for r in rows_b), "B 괘선 위 머리말(옆 쪽 되풀이)은 텍스트 창에서 뺀다",
    str([r["text"] for r in rows_b][:3]))
chk(any("Even form" in e["text"] and e["where"] == "head" for e in edges), "B 뺀 머리말은 edges_out 으로", str(edges))
chk(any(LEFT[0][:8] in r["text"] for r in rows_b), "B 본문 첫 줄은 남는다")

# ── C 괘선 아닌 것 ────────────────────────────────────────────────
cr = getattr(tx, "col_rule", None)
chk(cr is not None, "C 함수 col_rule 이 있다")
if cr is not None:
    t = fitz.open()
    p = t.new_page(width=W, height=H)
    for x in (150, RX, 445):                    # 표 — 같은 높이로 뻗은 세로 줄 셋
        p.draw_line((x, 120), (x, 700))
    chk(cr(p) is None, "C 표의 칸 줄은 괘선이 아니다")
    p2 = t.new_page(width=W, height=H)
    p2.draw_line((W * 0.36, 120), (W * 0.36, 700))   # 가운데에서 비낀 줄(대비표)
    chk(cr(p2) is None, "C 가운데에서 비낀 세로 줄은 괘선이 아니다")
    p3 = t.new_page(width=W, height=H)
    p3.draw_line((RX, 120), (RX, 800))
    p3.draw_rect(fitz.Rect(60, 300, RX - 20, 600))  # 한쪽 단 안 상자(〈보기〉) — 테두리 세로 줄이 가운데 가까이
    r3 = cr(p3)
    chk(r3 is not None and abs(r3[0] - RX) < 2, "C 한쪽 단 안 상자 테두리가 있어도 괘선을 찾는다", str(r3))

# ── D 스캔 쪽 OCR 낱말 ────────────────────────────────────────────
DPI = 150
k = DPI / 72.0
img = Image.new("L", (int(W * k), int(H * k)), 255)
dr = ImageDraw.Draw(img)
dr.line([(RX * k, 120 * k), (RX * k, 800 * k)], fill=0, width=2)
bio = io.BytesIO()
img.save(bio, "PNG")
sd = fitz.open()
sp = sd.new_page(width=W, height=H)
sp.insert_image(sp.rect, stream=bio.getvalue())
sd = fitz.open("pdf", sd.tobytes())
words = []


def put(x, y, t, w):
    words.append({"x0": x * k, "y0": y * k, "x1": (x + w) * k, "y1": (y + 9) * k, "surface": t, "conf": 0.9})


for i in range(3):
    y = 160 + 16 * i
    put(50, y, "left%d" % i, 40)
    put(95, y, "words", 40)
    put(140, y, "here%d" % i, 40)
    put(185, y, "more", 30)
    put(220, y, "text", 30)
    put(255, y, "endL%d" % i, 38)                # 괘선 바로 왼쪽(괘선까지 4pt)
    put(RX + 4, y, "startR%d" % i, 40)           # 괘선 바로 오른쪽 — 낱말 사이처럼 가깝다
    put(RX + 50, y, "right", 40)
    put(RX + 95, y, "side%d" % i, 40)
rows_d = tx.lines_from_words(words, dpi=DPI, page=sd[0])
cross_d = [r["text"] for r in rows_d if r["rect"][0] < RX - 5 and r["rect"][2] > RX + 5]
chk(not cross_d, "D 괘선 양쪽 낱말이 한 줄로 묶이지 않는다", str(cross_d[:2]))
td = [r["text"] for r in rows_d]
li = [i for i, t in enumerate(td) if t.startswith("left")]
ri = [i for i, t in enumerate(td) if t.startswith("startR")]
chk(li and ri and max(li) < min(ri), "D 왼쪽 단 끝까지 → 오른쪽 단", str(td))

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
