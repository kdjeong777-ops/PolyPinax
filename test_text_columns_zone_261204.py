# -*- coding: utf-8 -*-
"""261204-11: 전폭 표·그림 사이의 2단 — 상자 구역마다 단 판정 (텍스트 창 SOT §3.6.4 '전폭 표·그림 띠'·§3.6.5).

  A  위 전폭 표(가로 줄·배경 상자) + 가운데 2단 본문 + 아래 전폭 그래프(틀·눈금 줄·범례). 그래프 x 축 줄이 표 행 구분선으로 잡혀
     표와 그래프 사이가 한 '표 행' 이 되던 쪽 — 왼쪽 단 끝까지 → 오른쪽 단, 좌·우 단 글이 한 줄에 섞이지 않는다,
     표 줄은 위에·그래프 글은 아래에 제 자리
  B  표에 가로 줄이 없어(행 구분선 없음) 쪽 전체 빈 띠 판정이 표·그래프 글의 가로지름으로 떨어지던 쪽 — 같은 결과
  C  `layout_out` — 본문 구역은 두 단, 표·그래프 구역은 한 단(그래프 범례가 단으로 갈리지 않는다)
  D  한 단 쪽(전폭 줄)에 같은 표·그래프가 있어도 두 단으로 갈리지 않는다 · 쪽 전체로 두 단인 쪽은 종전과 같다
**수정 전 코드로 A·B·C 실패.**
"""
import os, sys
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


W, H = 612.0, 792.0
LX, RX0, RX1 = 60.0, 318.0, 558.0
def _fill(head, words, width=236.0):
    """단 폭(240pt)을 거의 채운 줄 — 실제 2단 본문처럼 단 사이 빈 띠가 좁다."""
    t = head
    for w in words * 4:
        if fitz.get_text_length(t + " " + w, fontsize=9) > width:
            break
        t += " " + w
    return t


LW = [_fill("Lalpha%02d" % i, "beta gamma delta epsilon zeta eta theta iota".split()) for i in range(12)]
RW = [_fill("Romega%02d" % i, "sigma tau upsilon phi chi psi omega kappa mu".split()) for i in range(12)]


def page_doc(table_rules=True, two_col=True):
    doc = fitz.open()
    pg = doc.new_page(width=W, height=H)
    # 표 — 전폭 배경 상자, 제목, 칸(가운데를 가로지르는 행), 각주
    pg.draw_rect(fitz.Rect(60, 76, 558, 156), color=None, fill=(1, 1, 1))
    pg.insert_text((120, 72), "TABLE 9  Field data for test cells", fontsize=9)
    if table_rules:
        pg.draw_line((121, 84), (496, 84), width=0.6)
        pg.draw_line((121, 98), (496, 98), width=0.6)
        for x0, x1 in ((121, 265), (266, 342), (343, 419), (420, 496)):   # 아래 줄은 칸마다 끊긴 짧은 줄
            pg.draw_line((x0, 138), (x1, 138), width=0.6)
    pg.insert_text((128, 94), "Depth Data", fontsize=8)
    pg.insert_text((290, 94), "Cell Number", fontsize=8)
    for i, row in enumerate((("", "16", "20", "21"), ("Total Depth, mm", "5.3", "18.8", "12.1"),
                             ("Loads", "3,051,267", "2,423,667", "3,051,267"), ("Air voids, %", "4.10", "4.25", "3.95"),
                             ("Binder", "PG 58-28", "PG 64-22", "PG 82-22"))):
        y = 106 + 8 * i
        for x, t in zip((128, 280, 380, 460), row):        # 가운데 칸 글이 단 사이 빈 띠를 가로지른다
            if t:
                pg.insert_text((x, y), t, fontsize=8)
    pg.insert_text((121, 150), "*Cell 20 was rebuilt in April. Reported depth and loads were taken before that.", fontsize=7)
    # 본문
    for i in range(12):
        y = 180 + 12.3 * i
        if two_col:
            pg.insert_text((LX, y), LW[i], fontsize=9)
            pg.insert_text((RX0, y), RW[i], fontsize=9)
        else:
            pg.insert_text((LX, y), LW[i] + " and the full width line goes on across the page to the right margin", fontsize=9)
    # 그래프 — 전폭 배경 상자, 틀, x 축(긴 가로 줄), 눈금 글, 범례, 점 표시
    pg.draw_rect(fitz.Rect(60, 459, 558, 712), color=None, fill=(1, 1, 1))
    pg.draw_rect(fitz.Rect(158, 462, 475, 683), color=(0, 0, 0), width=0.5)
    pg.draw_line((158, 683), (475, 683), width=0.8)
    for i, v in enumerate(("20.0", "16.0", "12.0", "8.0", "4.0", "0.0")):
        pg.insert_text((140, 470 + 42 * i), v, fontsize=7)
    for i, t in enumerate(("Cell 16", "Cell 20", "Cell 21")):
        pg.insert_text((187, 475 + 11 * i), t, fontsize=7)
    for i, t in enumerate(("Point A 14.2 mm", "Point B 8.02 mm", "Point C 3.9 mm")):
        pg.insert_text((298, 520 + 40 * i), t, fontsize=6)   # 그래프 안 표시 — 쪽 가운데를 가로지른다
    pg.insert_text((156, 694), "0      500,000      1,000,000      1,500,000      2,000,000      2,500,000      3,000,000", fontsize=7)
    pg.insert_text((300, 706), "Loads", fontsize=7)
    pg.insert_text((128, 726), "Figure 9.  Depth versus loads for test cells.", fontsize=9)
    return fitz.open("pdf", doc.tobytes())


def check_order(tag, doc):
    lay = {}
    rows = tx.page_lines(doc, "", 0, tables="off", join_lines=False, layout_out=lay)
    texts = [r["text"] for r in rows]
    mixed = [t for t in texts if "Lalpha" in t and "Romega" in t]
    chk(not mixed, "%s 좌·우 단 글이 한 줄에 섞이지 않는다" % tag, str(mixed[:2]))
    li = [i for i, t in enumerate(texts) if "Lalpha" in t]
    ri = [i for i, t in enumerate(texts) if "Romega" in t]
    chk(len(li) == 12 and len(ri) == 12 and max(li) < min(ri), "%s 왼쪽 단 끝까지 → 오른쪽 단" % tag, str(texts))
    ti = [i for i, t in enumerate(texts) if "3,051,267" in t or "Cell Number" in t]
    gi = [i for i, t in enumerate(texts) if "Cell 16" in t or "Point A" in t or "Figure 9" in t]
    chk(ti and li and max(ti) < min(li), "%s 표 줄은 본문 위 제 자리" % tag, str(texts[:12]))
    chk(gi and ri and min(gi) > max(ri), "%s 그래프 글은 본문 아래 제 자리(단으로 갈리지 않음)" % tag, str(texts[-14:]))
    return rows, lay


# ── A 표 가로 줄 + 그래프 축 줄 ─────────────────────────────────────
doc_a = page_doc(table_rules=True)
chk(len(tx._hrules(doc_a[0])) >= 3, "A (전제) 표 위 줄·그래프 축 줄이 '가로 줄' 로 잡힌다", str(tx._hrules(doc_a[0])))
rows_a, lay_a = check_order("A", doc_a)

# ── B 가로 줄 없는 표 ───────────────────────────────────────────────
doc_b = page_doc(table_rules=False)
rows_b, lay_b = check_order("B", doc_b)

# ── C layout_out ────────────────────────────────────────────────────
for tag, rows, lay in (("A", rows_a, lay_a), ("B", rows_b, lay_b)):
    regs = lay.get("regions") or []
    two = [g for g in regs if g.get("cols") == 2]
    chk(lay.get("cols") == 2 and len(two) == 1 and len(two[0].get("cols_x") or []) == 2,
        "C(%s) 두 단 구역은 본문 하나·단마다 x 범위" % tag, str(regs))
    if two:
        chk(two[0]["y0"] >= 160 and two[0]["y1"] <= 330, "C(%s) 두 단 구역은 표·그래프를 품지 않는다" % tag, str(two[0]))
    gcol = {r["text"][:7]: r.get("col") for r in rows if r["text"].startswith(("Cell 16", "Point A", "Depth D"))}
    chk(gcol and all(v == 0 for v in gcol.values()), "C(%s) 표·그래프 줄은 한 단(col 0)" % tag, str(gcol))

# ── D 한 단 쪽·쪽 전체 두 단 쪽 ─────────────────────────────────────
for rules in (True, False):
    rows_d = tx.page_lines(page_doc(table_rules=rules, two_col=False), "", 0, tables="off", join_lines=False)
    bi = [i for i, r in enumerate(rows_d) if "Lalpha" in r["text"]]
    chk(len(bi) == 12 and bi == list(range(bi[0], bi[0] + 12)) and all(rows_d[i]["text"].endswith("margin") for i in bi),
        "D 한 단 쪽(표 가로 줄 %s)은 표·그래프가 있어도 본문 줄이 갈리지 않고 차례대로" % ("있음" if rules else "없음"),
        str([r["text"][:30] for r in rows_d]))
plain = fitz.open()
pp = plain.new_page(width=W, height=H)
for i in range(30):
    pp.insert_text((LX, 80 + 12.3 * i), LW[i % 12], fontsize=9)
    pp.insert_text((RX0, 80 + 12.3 * i), RW[i % 12], fontsize=9)
plain = fitz.open("pdf", plain.tobytes())
tp = [r["text"] for r in tx.page_lines(plain, "", 0, tables="off", join_lines=False)]
chk(not any("Lalpha" in t and "Romega" in t for t in tp) and tp[0].startswith("Lalpha") and tp[-1].startswith("Romega"),
    "D 쪽 전체로 두 단인 쪽은 종전대로", str(tp[:3]))

# ── E 읽는 방식·차례와 무관 (261204-11 덧붙임) ──────────────────────
import tempfile
tmpd = tempfile.mkdtemp(prefix="zone261204_")
pa = os.path.join(tmpd, "a.pdf")
with open(pa, "wb") as fh:
    fh.write(page_doc(table_rules=True).tobytes())
pt = os.path.join(tmpd, "plain.pdf")
with open(pt, "wb") as fh:
    fh.write(plain.tobytes())


def body_seq(path, **kw):
    d = fitz.open(path)
    lay = {}
    try:
        rows = tx.page_lines(d, path, 0, join_lines=False, layout_out=lay, **kw)
    finally:
        d.close()
    return ([r["text"][:9] for r in rows if r["text"].startswith(("Lalpha", "Romega"))],
            [(g.get("cols"), round(g["y0"]), round(g["y1"])) for g in lay.get("regions") or []])


ref = body_seq(pa, tables="off")
runs = [("첫 화면(표 캐시만)", dict(tables="lines", tables_cached_only=True)),
        ("표 읽기", dict(tables="lines")),
        ("표 읽기 다시", dict(tables="lines")),
        ("캐시만 다시", dict(tables="lines", tables_cached_only=True))]
got = [(lab, body_seq(pa, **kw)) for lab, kw in runs]
body_seq(pt, tables="lines")                                         # 다른 쪽을 끼워 읽은 뒤
got.append(("다른 문서 읽은 뒤", body_seq(pa, tables="lines")))
if hasattr(tx, "close_cache"):
    tx.close_cache()
got.append(("캐시 닫은 뒤", body_seq(pa, tables="lines")))
for lab, g in got:
    chk(g == ref, "E 본문 단 차례·구역이 읽는 방식·차례와 무관 — " + lab, "%s != %s" % (g, ref))

# ── F 선으로 그린 글 상자 — 상자마다 모은다 (261204-16) ────────────────
BOXES = (((100, 200, 205, 262), ("Factors", "- Sample type", "- Hose size", "- Test temp")),
         ((230, 200, 385, 262), ("Conduct full factorial", "experiment to compare", "results with field")),
         ((410, 200, 520, 262), ("Ten mixes of", "known field", "performance")))


def box_doc(grid=True):
    doc = fitz.open()
    pg = doc.new_page(width=W, height=H)
    pg.draw_oval(fitz.Rect(240, 140, 380, 175), color=(0, 0, 0), width=0.6)
    pg.insert_text((270, 161), "Begin Phase II", fontsize=9)
    for (x0, y0, x1, y1), lines in BOXES:
        pg.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0, 0, 0), width=0.6)
        for i, t in enumerate(lines):
            pg.insert_text((x0 + 5, y0 + 13 + 12 * i), t, fontsize=8)  # 세 상자 줄이 같은 높이
    pg.draw_oval(fitz.Rect(230, 285, 390, 315), color=(0, 0, 0), width=0.6)
    pg.insert_text((255, 304), "Analyze results and conclude", fontsize=8)
    pg.insert_text((150, 345), "Figure 7.  Overall research approach of the study.", fontsize=9)
    if grid:                                                           # 칸마다 따로 그린 격자 표 — 상자가 아니다
        for r in range(2):
            for c in range(3):
                x0, y0 = 120 + 110 * c, 400 + 20 * r
                pg.draw_rect(fitz.Rect(x0, y0, x0 + 110, y0 + 20), color=(0, 0, 0), width=0.5)
                pg.insert_text((x0 + 6, y0 + 14), "G%d%d cell" % (r + 1, c + 1), fontsize=8)
    return fitz.open("pdf", doc.tobytes())


for grid in (False, True):
    tag = "F(격자 표 %s)" % ("있음" if grid else "없음")
    tf = [r["text"] for r in tx.page_lines(box_doc(grid), "", 0, tables="off", join_lines=False)]
    pos = []
    for _rect, lines in BOXES:
        idx = [next((i for i, t in enumerate(tf) if ln in t), -1) for ln in lines]
        chk(-1 not in idx and idx == sorted(idx) and idx[-1] - idx[0] == len(lines) - 1,
            "%s 상자 '%s' 의 줄은 한 덩어리로 차례대로" % (tag, lines[0]), str(tf))
        pos.append(idx)
    mixed = [t for t in tf if sum(any(ln in t for ln in lines) for _r, lines in BOXES) > 1]
    chk(not mixed, "%s 같은 높이의 다른 상자 글과 한 줄로 섞이지 않는다" % tag, str(mixed))
    if all(-1 not in p for p in pos):
        chk(pos[0][-1] < pos[1][0] and pos[1][-1] < pos[2][0], "%s 같은 높이 상자는 왼 → 오" % tag, str(tf))
        bi = next((i for i, t in enumerate(tf) if "Begin Phase" in t), -1)
        ai = next((i for i, t in enumerate(tf) if "Analyze results" in t), -1)
        fi = next((i for i, t in enumerate(tf) if "Figure 7." in t), -1)
        chk(-1 < bi < pos[0][0] and pos[2][-1] < ai < fi, "%s 상자 밖 글(타원·캡션)은 위 → 아래 제 자리" % tag, str(tf))
    if grid:
        chk(any("G11" in t and "G12" in t and "G13" in t for t in tf) and any("G21" in t and "G23" in t for t in tf),
            "%s 격자 표 칸은 상자로 모으지 않고 행 그대로" % tag, str(tf))

# ── G 본문 옆 안내 상자 — 곁의 문단을 끊지 않고 그 뒤에, 상자 줄과 본문 줄을 잇지 않는다 (261204-16) ──
def side_doc():
    doc = fitz.open()
    pg = doc.new_page(width=W, height=H)
    para = ["There are three problems that can occur at a plant that can",
            "have a bearing on the aggregate, these are segregation,",
            "degradation, and contamination, which quite often occur",
            "after the material arrives at the plant site, and the",
            "segregation causes variable mix gradation results when",
            "a material is stockpiled by a conveyor stacker that builds",
            "conical stockpiles over a tunnel cold feed belt opening."]
    for i, t in enumerate(para):
        pg.insert_text((43, 80 + 19 * i), t, fontsize=10)
    pg.draw_rect(fitz.Rect(368, 70, 548, 150), color=(0, 0, 0), width=0.6)
    for i, t in enumerate(("Handling Concerns", "- Segregation", "- Degradation", "- Contamination")):
        pg.insert_text((385, 88 + 17 * i), t, fontsize=9)
    pg.insert_text((43, 260), "A new paragraph starts here after a wider gap between the lines of text.", fontsize=10)
    return fitz.open("pdf", doc.tobytes())


tg = [r["text"] for r in tx.page_lines(side_doc(), "", 0, tables="off", join_lines=False)]
pi = [i for i, t in enumerate(tg) if t.startswith(("There are", "have a", "degradation,", "after the", "segregation causes", "a material", "conical"))]
bi = [i for i, t in enumerate(tg) if t.startswith(("Handling", "- Seg", "- Deg", "- Cont"))]
ni = next((i for i, t in enumerate(tg) if t.startswith("A new paragraph")), -1)
chk(len(pi) == 7 and pi == list(range(pi[0], pi[0] + 7)), "G 상자 곁 문단은 끊기지 않고 차례대로", str(tg))
chk(len(bi) == 4 and pi and bi[0] > pi[-1] and bi == list(range(bi[0], bi[0] + 4)) and ni > bi[-1],
    "G 옆 상자는 곁 문단 뒤·다음 문단 앞에 한 덩어리로", str(tg))
tj = [r["text"] for r in tx.page_lines(side_doc(), "", 0, tables="off", join_lines=True)]
chk(not any("Contamination" in t and ("There are" in t or "A new" in t) for t in tj)
    and any(t.startswith("There are") and t.endswith("opening.") for t in tj),
    "G 문장 잇기는 상자 경계를 넘지 않는다(본문 문단은 한 줄로)", str(tj))

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
