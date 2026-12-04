# -*- coding: utf-8 -*-
"""261204-22: 이웃 쪽의 단 경계를 힌트로 (텍스트 창 SOT §3.6.4 '이웃 쪽의 단 경계를 힌트로').

  A  글자층 2단 문서(5쪽) — 가운데 쪽은 위에 그림이 있어 단마다 다섯 줄뿐이라 쪽 하나로는 1단으로 떨어지던 쪽.
     앞뒤 쪽이 2단이므로 그 경계로 왼쪽 단 끝까지 → 오른쪽 단, `layout_out` 은 두 단
  B  보는 차례와 무관 — 가운데 쪽을 먼저 읽든 이웃을 먼저 읽든 같은 결과
  C  OCR 낱말(스캔 문서) — 이웃 쪽 OCR 낱말(`_peer_words`)로 같은 결과
  D  2단 문서 안의 전면 표 쪽(줄마다 칸 여럿)·짧은 1단 쪽(줄이 넓음)은 1단 그대로 · 1단 문서는 힌트가 생기지 않는다
**수정 전 코드로 A·C 실패**(B 는 수정 전에도 같은 1단이라 통과).
"""
import io, os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fitz
from PIL import Image
from viewer import text_extract2 as tx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


W, H = 612.0, 792.0
LX, RX0, CW = 50.0, 316.0, 246.0
FS = 9.0
WORDS = "pavement binder aging test result shows the sample layer stiffness value under load".split()


def fill(tag, width):
    s, i = tag, 0
    while True:
        nxt = s + " " + WORDS[i % len(WORDS)]
        if fitz.get_text_length(nxt, fontsize=FS) > width:
            return s
        s, i = nxt, i + 1


def two_col(p, n=16, y0=80):
    return [(LX, y0 + 12 * i, fill("P%dL%02d" % (p, i), CW)) for i in range(n)] + \
           [(RX0, y0 + 12 * i, fill("P%dR%02d" % (p, i), CW)) for i in range(n)]


def short_two(p):
    """위는 그림(글 없음), 아래에 단마다 다섯 줄."""
    return two_col(p, n=5, y0=600)


def table_page(p):
    """전면 숫자 표 — 줄마다 좌·우에 칸 셋씩."""
    out = []
    for i in range(16):
        y = 80 + 12 * i
        for j, x in enumerate((LX, LX + 90, LX + 180, RX0, RX0 + 90, RX0 + 180)):
            out.append((x, y, "T%d.%d%d" % (p, i, j)))
    return out


def wide_short(p):
    """짧은 1단 쪽 — 넓은 줄 여덟."""
    return [(LX, 80 + 12 * i, fill("S%d.%02d" % (p, i), W - 2 * LX)) for i in range(8)]


def make(pages, path, figure_on=None):
    d = fitz.open()
    for k, items in enumerate(pages):
        pg = d.new_page(width=W, height=H)
        if k == figure_on:
            pg.draw_rect(fitz.Rect(LX, 80, W - LX, 560), color=(0.5, 0.5, 0.5), fill=(0.9, 0.9, 0.9))
        for x, y, t in items:
            pg.insert_text((x, y), t, fontsize=FS)
    d.save(path)
    d.close()


def order_ok(texts, p):
    li = [i for i, t in enumerate(texts) if t.startswith("P%dL" % p)]
    ri = [i for i, t in enumerate(texts) if t.startswith("P%dR" % p)]
    mixed = [t for t in texts if "P%dL" % p in t and "P%dR" % p in t]
    return bool(li and ri and max(li) < min(ri) and not mixed), texts[:4]


tmp = tempfile.mkdtemp(prefix="pp_hint_")

# ── A·B 글자층 ────────────────────────────────────────────────
pa = os.path.join(tmp, "two.pdf")
make([two_col(0), two_col(1), short_two(2), two_col(3), two_col(4)], pa, figure_on=2)
getattr(tx, "_HINT_CACHE", {}).clear()
doc = fitz.open(pa)
lay = {}
rows = tx.page_lines(doc, pa, 2, layout_out=lay, join_lines=False)
ok, head = order_ok([r["text"] for r in rows], 2)
chk(ok, "A 짧은 2단 쪽 — 왼쪽 단 끝까지 → 오른쪽 단(이웃 쪽 경계)", str(head))
chk(lay.get("cols") == 2, "A layout_out 은 두 단", str(lay.get("cols")))
first = [r["text"] for r in rows]
doc.close()
# B — 이웃을 먼저 읽고(캐시가 찬 뒤) 다시
getattr(tx, "_HINT_CACHE", {}).clear()
doc = fitz.open(pa)
for k in (0, 1, 3, 4):
    tx.page_lines(doc, pa, k)
again = [r["text"] for r in tx.page_lines(doc, pa, 2, join_lines=False)]
chk(again == first, "B 보는 차례와 무관(이웃 먼저 읽어도 같다)")
lay0 = {}
tx.page_lines(doc, pa, 0, layout_out=lay0)
chk(lay0.get("cols") == 2, "B 보통 2단 쪽은 종전대로 두 단", str(lay0.get("cols")))
doc.close()

# ── C OCR 낱말(스캔) ─────────────────────────────────────────
DPI = 150
k = DPI / 72.0


def words_of(items):
    ws = []
    for x, y, t in items:
        cx = x
        for w in t.split():
            wl = fitz.get_text_length(w, fontsize=FS)
            ws.append({"x0": cx * k, "y0": (y - FS * 0.8) * k, "x1": (cx + wl) * k, "y1": (y + FS * 0.2) * k,
                       "surface": w, "conf": 0.9})
            cx += wl + fitz.get_text_length(" ", fontsize=FS)
    return ws


pages_c = [two_col(0), two_col(1), short_two(2), two_col(3), two_col(4)]
img = Image.new("L", (int(W * k), int(H * k)), 255)
bio = io.BytesIO()
img.save(bio, "PNG")
sd = fitz.open()
for _ in pages_c:
    sp = sd.new_page(width=W, height=H)
    sp.insert_image(sp.rect, stream=bio.getvalue())
pc = os.path.join(tmp, "scan.pdf")
sd.save(pc)
sd.close()
WS = [words_of(p) for p in pages_c]
getattr(tx, "_HINT_CACHE", {}).clear()
sd = fitz.open(pc)
peers = tx._peer_words(lambda q: (WS[q], DPI), 2, sd.page_count)
lay_c = {}
rows_c = tx.page_lines(sd, pc, 2, ocr_words=WS[2], ocr_dpi=DPI, ocr_peer_words=peers, layout_out=lay_c, join_lines=False)
ok, head = order_ok([r["text"] for r in rows_c], 2)
chk(ok and lay_c.get("cols") == 2, "C 스캔 쪽 — 이웃 OCR 낱말 경계로 두 단", str((lay_c.get("cols"), head)))
rows_n = tx.page_lines(sd, pc, 2, ocr_words=WS[2], ocr_dpi=DPI, layout_out={}, join_lines=False)
sd.close()

# ── D 그대로인 쪽 ─────────────────────────────────────────────
pd_ = os.path.join(tmp, "mixed.pdf")
make([two_col(0), two_col(1), table_page(2), two_col(3), wide_short(4), two_col(5), two_col(6)], pd_)
getattr(tx, "_HINT_CACHE", {}).clear()
doc = fitz.open(pd_)
lt = {}
tx.page_lines(doc, pd_, 2, layout_out=lt)
chk(lt.get("cols") == 1, "D 2단 문서 안의 전면 표 쪽은 1단 그대로", str(lt.get("cols")))
lw = {}
tx.page_lines(doc, pd_, 4, layout_out=lw)
chk(lw.get("cols") == 1, "D 2단 문서 안의 넓은 줄 1단 쪽은 1단 그대로", str(lw.get("cols")))
doc.close()
p1 = os.path.join(tmp, "one.pdf")
make([wide_short(i) + [(LX, 300 + 12 * j, "note %d.%d" % (i, j)) for j in range(6)] for i in range(5)], p1)
doc = fitz.open(p1)
chk(getattr(tx, "_neighbor_hint", lambda *a: None)(doc, p1, 2) is None, "D 1단 문서는 힌트가 생기지 않는다")
doc.close()

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
