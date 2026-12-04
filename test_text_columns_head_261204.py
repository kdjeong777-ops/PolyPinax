# -*- coding: utf-8 -*-
"""261204-20: 2단 쪽은 처음부터 끝까지 2단 — 맨 위 머리 상자(테두리 숨긴 전폭 1칸 표) (텍스트 창 SOT §3.6.4 '2단 쪽은 처음부터 끝까지 2단').

  A  글자층 — 학술지 이름(왼쪽만)·doi(오른쪽만)·가운데 정렬 제목·저자·소속·초록·핵심어가 위에 있고 그 아래 2단 본문인 쪽.
     (맨 위 학술지 이름 줄은 머리말로 빠질 수 있어 차례에서 보지 않는다) 가운데 정렬 줄이 쪽 줄의 15% 를 넘게 가로질러 쪽 전체 판정이 1단으로 떨어지던 쪽 — 본문은 왼쪽 단 끝까지 → 오른쪽 단,
     좌·우 단 글이 한 줄에 섞이지 않는다, 머리 줄은 위 → 아래 차례로 본문 앞에
  B  `layout_out` — 맨 위 구역이 머리 상자(`"head": True`, 한 단) 하나, 그 아래 두 단 구역 · `layout_out["head"]`
  C  OCR 낱말(스캔 쪽) — 같은 배치를 낱말 상자로 주어도 A·B 와 같다(사용자 결정 'OCR·글자층 모두')
  D  머리 블록이 없는 보통 2단 쪽·1단 쪽은 종전과 같다(머리 상자 없음)
**수정 전 코드로 A·B·C 실패.**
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
LX, RX0, CW = 50.0, 316.0, 246.0        # 왼쪽 단·오른쪽 단 시작, 단 폭(단 사이 20pt)
FS = 9.0
WORDS = "pavement binder aging test result shows the sample layer stiffness value under load".split()


def fill(tag, width):
    """`tag` 로 시작해 폭 `width` 를 거의 채우는 본문 줄."""
    s, i = tag, 0
    while True:
        nxt = s + " " + WORDS[i % len(WORDS)]
        if fitz.get_text_length(nxt, fontsize=FS) > width:
            return s
        s, i = nxt, i + 1


def layout(head=True):
    """[(x, y, 글, 글자 크기)] — 머리 블록 + 2단 본문(16줄씩)."""
    items = []
    if head:
        items.append((LX, 50, "Journal of Testing Things, Vol. 1", 8))
        items.append((470, 62, "doi:10.0000/TEST", 8))
        centered = [("Effects of Head Blocks on Two Column Reading", 12, 100),
                    ("Alpha Kim, Beta Lee and Gamma Park", 9, 120),
                    ("Dept. of Civil Engineering, First University, Korea", 8, 134),
                    ("Dept. of Road Engineering, Second College, Korea", 8, 146),
                    ("Dept. of Materials, Third Institute, Korea", 8, 158),
                    ("Corresponding author: test@example.org", 8, 170)]
        for t, fs, y in centered:
            items.append(((W - fitz.get_text_length(t, fontsize=fs)) / 2.0, y, t, fs))
        for i in range(5):                                  # 초록 — 전폭 줄
            items.append((LX, 192 + 11 * i, fill("ABS%d" % i if i else "ABSTRACT", W - 2 * LX), FS))
        kw = "Keywords: head block, two columns, reading order"
        items.append(((W - fitz.get_text_length(kw, fontsize=FS)) / 2.0, 260, kw, FS))
    y0 = 300 if head else 80
    for i in range(16):
        y = y0 + 12 * i
        items.append((LX, y, fill("L%02d" % i, CW), FS))
        items.append((RX0, y, fill("R%02d" % i, CW), FS))
    return items


HEAD_TAGS = ["doi:", "Effects", "Alpha", "Dept. of Civil", "Dept. of Road", "Dept. of Materials",
             "Corresponding", "ABSTRACT", "ABS1", "ABS2", "ABS3", "ABS4", "Keywords"]


def check_rows(tag, texts):
    mixed = [t for t in texts if " L" in " " + t and " R" in " " + t and any(
        w.startswith("L") and w[1:3].isdigit() for w in t.split()) and any(w.startswith("R") and w[1:3].isdigit() for w in t.split())]
    chk(not mixed, tag + " 좌·우 단 글이 한 줄에 섞이지 않는다", str(mixed[:2]))
    li = [i for i, t in enumerate(texts) if t[:1] == "L" and t[1:3].isdigit()]
    ri = [i for i, t in enumerate(texts) if t[:1] == "R" and t[1:3].isdigit()]
    chk(li and ri and max(li) < min(ri), tag + " 왼쪽 단 끝까지 → 오른쪽 단", str(texts[:6]))
    hi = []
    for h in HEAD_TAGS:
        hi.append(next((i for i, t in enumerate(texts) if t.startswith(h)), None))
    ok = None not in hi and hi == sorted(hi) and li and max(hi) < min(li)
    chk(ok, tag + " 머리 줄은 위 → 아래 차례로 본문 앞에", str(hi) + " " + str([t[:30] for t in texts[:8]]))


def check_layout(tag, lay):
    regs = lay.get("regions") or []
    chk(lay.get("cols") == 2, tag + " 쪽은 두 단", str(lay.get("cols")))
    chk(bool(regs) and regs[0].get("head") is True and regs[0]["cols"] == 1, tag + " 맨 위 구역은 머리 상자(한 단)",
        str([(round(g["y0"]), round(g["y1"]), g["cols"], g.get("head")) for g in regs]))
    chk(len(regs) >= 2 and regs[1]["cols"] == 2 and sum(1 for g in regs if g.get("head")) == 1,
        tag + " 머리 상자 다음은 두 단 구역(머리 상자는 하나)", str([(g["cols"], g.get("head")) for g in regs]))
    rc = regs[0].get("rect") if regs else None
    chk(bool(rc) and abs(rc[0] - LX) < 3 and rc[2] > RX0 + CW - 25, tag + " 머리 상자 칸(rect)은 왼쪽 단 시작 ~ 오른쪽 단 끝(전폭)", str(rc))
    hd = lay.get("head")
    chk(bool(hd) and hd[0] < 60 and 255 < hd[1] < 290, tag + " layout_out['head'] 는 머리 블록의 세로 범위", str(hd))


tmp = tempfile.mkdtemp(prefix="pp_head_")

# ── A·B 글자층 ────────────────────────────────────────────────
doc = fitz.open()
pg = doc.new_page(width=W, height=H)
for x, y, t, fs in layout():
    pg.insert_text((x, y), t, fontsize=fs)
pa = os.path.join(tmp, "head.pdf")
doc.save(pa)
doc.close()
doc = fitz.open(pa)
lay = {}
rows = tx.page_lines(doc, pa, 0, layout_out=lay, join_lines=False)
check_rows("A", [r["text"] for r in rows])
check_layout("B", lay)
doc.close()

# ── C OCR 낱말(스캔 쪽) ───────────────────────────────────────
DPI = 150
k = DPI / 72.0
words = []
for x, y, t, fs in layout():
    cx = x
    for w in t.split():
        wl = fitz.get_text_length(w, fontsize=fs)
        words.append({"x0": cx * k, "y0": (y - fs * 0.8) * k, "x1": (cx + wl) * k, "y1": (y + fs * 0.2) * k,
                      "surface": w, "conf": 0.9})
        cx += wl + fitz.get_text_length(" ", fontsize=fs)
img = Image.new("L", (int(W * k), int(H * k)), 255)
bio = io.BytesIO()
img.save(bio, "PNG")
sd = fitz.open()
sp = sd.new_page(width=W, height=H)
sp.insert_image(sp.rect, stream=bio.getvalue())
pc = os.path.join(tmp, "head_scan.pdf")
sd.save(pc)
sd.close()
sd = fitz.open(pc)
lay_c = {}
rows_c = tx.page_lines(sd, pc, 0, ocr_words=words, ocr_dpi=DPI, layout_out=lay_c, join_lines=False)
check_rows("C", [r["text"] for r in rows_c])
check_layout("C", lay_c)
sd.close()

# ── D 머리 없는 2단 · 1단 ─────────────────────────────────────
doc = fitz.open()
pg = doc.new_page(width=W, height=H)
for x, y, t, fs in layout(head=False):
    pg.insert_text((x, y), t, fontsize=fs)
pg1 = doc.new_page(width=W, height=H)
for i in range(30):
    pg1.insert_text((LX, 80 + 12 * i), fill("S%02d" % i, W - 2 * LX), fontsize=FS)
pd_ = os.path.join(tmp, "plain.pdf")
doc.save(pd_)
doc.close()
doc = fitz.open(pd_)
lay_d = {}
rows_d = tx.page_lines(doc, pd_, 0, layout_out=lay_d)
td = [r["text"] for r in rows_d]
li = [i for i, t in enumerate(td) if t.startswith("L")]
ri = [i for i, t in enumerate(td) if t.startswith("R")]
chk(lay_d.get("cols") == 2 and li and ri and max(li) < min(ri), "D 보통 2단 쪽은 종전대로 두 단", str(td[:3]))
chk(not lay_d.get("head") and not any(g.get("head") for g in lay_d.get("regions") or []), "D 보통 2단 쪽엔 머리 상자가 없다",
    str(lay_d.get("head")))
lay_1 = {}
tx.page_lines(doc, pd_, 1, layout_out=lay_1)
chk(lay_1.get("cols") == 1 and not lay_1.get("head"), "D 1단 쪽은 한 단·머리 상자 없음", str((lay_1.get("cols"), lay_1.get("head"))))
doc.close()

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
