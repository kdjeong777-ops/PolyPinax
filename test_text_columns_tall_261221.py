# -*- coding: utf-8 -*-
"""261211-257(텍스트 창 SOT §3.6.4·§3.6.6·§3.6.19): 2단 논문 쪽에서 왼쪽 단 줄이 오른쪽 단 줄과 한 줄로 합쳐지던 것.

세 원인을 실제 길(`page_lines` → 텍스트 창 줄)로 본다 — 가짜 PDF(영문 표지 낱말 `Lnn`·`Rnn`, 업무 글 아님):
 1쪽 수식 글꼴처럼 **글꼴 상자가 부푼 조각**(글자 크기 10pt 에 상자 ±2em)이 든 줄 — 상자가 위아래 줄·옆 단 줄과 겹쳐
     '같은 줄끼리 잇기' 가 좌·우 단을 한 줄로 묶었고, 단 안 가르기(`_split_inner`)가 짧은 수식 줄만 떼어 단 맨 앞으로 보냈다.
 2쪽 맨 위 **여러 칸 표**의 가운데 칸이 단 사이를 조금씩 덮는다 — 표 행이 단 사이 빈 띠의 봐주는 몫을 넘어 쪽 전체가 1단이 됐다."""
import os
import re
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
fails = []


def chk(ok, name, info=""):
    print(("PASS" if ok else "FAIL") + " - " + name + ("" if ok else "  " + repr(info)[:600]))
    if not ok:
        fails.append(name)


WORDS = "alpha beta gamma delta epsilon zeta theta kappa lambda sigma omega".split()
L0, L1, R0, R1 = 51.0, 292.0, 306.0, 547.0


def tall_font(dst):
    """글꼴 상자가 부푼 작은 TrueType(오름 2000·내림 −2000 / 1000) — 수식 글꼴(STIX Math)의 부푼 상자 흉내. 글자 `x`·`y`."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "x", "y"])
    fb.setupCharacterMap({ord("x"): "x", ord("y"): "y"})
    glyphs = {}
    for g in (".notdef", "x", "y"):
        pen = TTGlyphPen(None)
        if g != ".notdef":
            pen.moveTo((50, 0)); pen.lineTo((50, 450)); pen.lineTo((450, 450)); pen.lineTo((450, 0)); pen.closePath()
        glyphs[g] = pen.glyph()
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({".notdef": (500, 0), "x": (500, 50), "y": (500, 50)})
    fb.setupHorizontalHeader(ascent=2000, descent=-2000)
    fb.setupNameTable({"familyName": "TallMath", "styleName": "Regular", "psName": "TallMath"})
    fb.setupOS2(sTypoAscender=2000, sTypoDescender=-2000, usWinAscent=2000, usWinDescent=2000)
    fb.setupPost()
    fb.save(str(dst))


def fill(tag, width, size=10.0):
    import fitz
    s, i = tag, 0
    while fitz.get_text_length(s + " " + WORDS[i % len(WORDS)], fontname="helv", fontsize=size) < width - 4:
        s += " " + WORDS[i % len(WORDS)]
        i += 1
    return s + " "


def body(pg, y0, n, tall_at=(), fontfile=None):
    """2단 본문 — 줄마다 표지 `Lnn`/`Rnn`. `tall_at` 줄 차례에는 왼쪽 단에 수식 줄(짧은 낱말 + 부푼 글꼴 `xy` + 식 번호)."""
    y = y0
    for i in range(n):
        if i in tall_at:
            pg.insert_text((L0, y), "L%02d where" % i, fontname="helv", fontsize=10)
            pg.insert_text((L0 + 60, y), "xy", fontname="tallmath", fontfile=str(fontfile), fontsize=10)
            pg.insert_text((L1 - 18, y), "(%d)" % i, fontname="helv", fontsize=10)
        else:
            pg.insert_text((L0, y), fill("L%02d" % i, L1 - L0), fontname="helv", fontsize=10)
        pg.insert_text((R0, y), fill("R%02d" % i, R1 - R0), fontname="helv", fontsize=10)
        y += 12.5


def make(path, fontfile):
    import fitz
    d = fitz.open()
    pg = d.new_page(width=595, height=790)
    body(pg, 70, 40, tall_at=(8, 9, 20, 30), fontfile=fontfile)
    pg = d.new_page(width=595, height=790)
    # 맨 위 여러 칸 표: 표 제목(왼쪽 좁은 칸) + 가운데 칸 179–343(가운데 299 를 조금 덮는다) + 오른쪽 칸
    pg.insert_text((L0, 66), "Table 1 Sample", fontname="helv", fontsize=9)
    pg.insert_text((L0, 77), "models in tests", fontname="helv", fontsize=9)
    for i in range(10):
        y = 66 + i * 11.5
        pg.insert_text((179, y), "Sample constitutive model %d for flow" % i, fontname="helv", fontsize=9)
        pg.insert_text((375, y), "Author et al. [%d]   2020" % i, fontname="helv", fontsize=9)
    body(pg, 210, 40)
    d.save(str(path))
    d.close()


def rows_of(path, k):
    import fitz
    from viewer import text_extract2 as tx
    doc = fitz.open(str(path))
    try:
        lay = {}
        rows = tx.page_lines(doc, str(path), k, tables="lines", join_lines=False, layout_out=lay)
        return rows, lay
    finally:
        doc.close()


try:
    tmp = Path(tempfile.mkdtemp(prefix="coltall_"))
    ff = tmp / "tall.ttf"
    tall_font(ff)
    src = tmp / "cols.pdf"
    make(src, ff)
    import fitz
    with fitz.open(str(src)) as d:
        sp = [s for b in d[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if s["font"].startswith("TallMath")]
    chk(sp and (sp[0]["bbox"][3] - sp[0]["bbox"][1]) > 3 * sp[0]["size"], "0 고정물 — 부푼 글꼴 조각의 상자가 글자 크기의 3배 넘게 높다",
        [(s["bbox"], s["size"]) for s in sp[:1]])
    for k, name in ((0, "1쪽 부푼 수식 글꼴"), (1, "2쪽 맨 위 여러 칸 표")):
        rows, lay = rows_of(src, k)
        texts = [r["text"] for r in rows]
        both = [t for t in texts if re.search(r"\bL\d\d\b", t) and re.search(r"\bR\d\d\b", t)]
        chk(not both, "A %s — 왼쪽 단 줄과 오른쪽 단 줄이 한 줄로 합쳐지지 않는다" % name, both[:3])
        chk(lay.get("cols") == 2, "B %s — 2단으로 본다" % name, lay)
        ls = [int(m.group(1)) for t in texts for m in [re.search(r"\bL(\d\d)\b", t)] if m]
        rs = [int(m.group(1)) for t in texts for m in [re.search(r"\bR(\d\d)\b", t)] if m]
        chk(ls == sorted(ls) and len(ls) == 40, "C %s — 왼쪽 단 줄이 위에서 아래 차례(수식 줄도 제자리)" % name, ls)
        chk(rs == sorted(rs) and len(rs) == 40, "D %s — 오른쪽 단 줄이 위에서 아래 차례" % name, rs)
        if ls and rs:
            li = max(i for i, t in enumerate(texts) if re.search(r"\bL\d\d\b", t))
            ri = min(i for i, t in enumerate(texts) if re.search(r"\bR\d\d\b", t))
            chk(li < ri, "E %s — 왼쪽 단을 다 읽고 오른쪽 단" % name, (li, ri))
except Exception:
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
