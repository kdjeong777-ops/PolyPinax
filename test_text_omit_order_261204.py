# -*- coding: utf-8 -*-
"""261204-28: '표·그림 생략' 이 2단 쪽의 단 차례를 흩지 않는다 (텍스트 창 SOT §3.3 '표 안 내용 생략', §3.6.7).

사용자 보고 '중간에 2단인 쪽을 2단으로 인식하다 말다' — 위 전폭 표 + 가운데 2단 + 아래 그림 쪽.
  A  글자층 — `tables` = omit·omit_all, 문장 잇기 켬·끔 모두: 왼쪽 단 줄이 모두 나온 뒤 오른쪽 단, `[표 …]` 는 표 자리(단 앞),
     `layout_out`(잇기 끔)의 2단 구역은 하나(종전: 표를 뺀 뒤 쪽 전체를 위→아래로 다시 정렬해 좌우 줄이 섞이고 구역이 1·2단으로 잘게 갈림)
  B  글자층 쪽 + OCR 낱말 합치기 — 단을 넘어 이은 문장(왼쪽 단 끝 → 오른쪽 단 첫 줄)의 오른쪽 첫 줄이 맨 앞에 한 번 더 나오지 않는다
**수정 전 코드로 A·B 실패**.
"""
import os, re, sys, tempfile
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
LX, RX, CW, FS = 60.0, 318.0, 234.0, 9.0
WORDS = "pavement binder aging test result shows the sample layer stiffness value under load".split()
N = 14


def fill(tag, width):
    s, i = tag, 0
    while True:
        nxt = s + " " + WORDS[i % len(WORDS)]
        if fitz.get_text_length(nxt, fontsize=FS) > width:
            return s
        s, i = nxt, i + 1


def make(path):
    d = fitz.open()
    p = d.new_page(width=W, height=H)
    # 위 전폭 표(선 있는 3열 × 3행)와 제목
    p.insert_text((120, 74), "TABLE 4 Field data for test cells", fontsize=FS)
    p.draw_rect(fitz.Rect(120, 82, 490, 148), color=(0, 0, 0), width=0.7)
    for y in (104, 126):
        p.draw_line((120, y), (490, y), color=(0, 0, 0), width=0.7)
    for x in (250, 370):
        p.draw_line((x, 82), (x, 148), color=(0, 0, 0), width=0.7)
    for r, y in enumerate((98, 120, 142)):
        for c, x in enumerate((126, 256, 376)):
            p.insert_text((x, y), "cell%d%d %d.%d" % (r, c, r + 3, c), fontsize=FS)
    # 가운데 2단 — 줄마다 꼬리표(lNN·rNN), 왼쪽 단 끝은 문장이 끝나지 않고 오른쪽 단 첫 줄은 소문자(단 넘김 잇기)
    for i in range(N):
        y = 190 + 13 * i
        p.insert_text((LX, y), fill("l%02d" % i, CW), fontsize=FS)
        p.insert_text((RX, y), fill("r%02d" % i, CW), fontsize=FS)
    # 아래 전폭 그림 + 제목
    p.draw_rect(fitz.Rect(90, 400, 520, 640), color=(0, 0, 0), width=0.7)
    for k in range(5):
        p.draw_line((100, 620 - 40 * k), (500, 600 - 35 * k), color=(0, 0, 0), width=0.6)
    p.insert_text((200, 660), "Figure 4. Rut depth versus loads for test cells.", fontsize=FS)
    d.save(path)
    d.close()


def tags(rows):
    seq = []
    for r in rows:
        seq += re.findall(r"\b([lr]\d\d)\b", r.get("text") or "")
    return seq


WANT = ["l%02d" % i for i in range(N)] + ["r%02d" % i for i in range(N)]
tmp = tempfile.mkdtemp(prefix="pp_omitord_")
pdf = os.path.join(tmp, "two.pdf")
make(pdf)
doc = fitz.open(pdf)

# 표가 실제로 잡히는지(아니면 이 검사는 아무것도 보지 않는다)
rows_l = tx.page_lines(doc, pdf, 0, tables="omit", join_lines=False)
chk(any(r.get("kind") == "table" for r in rows_l), "준비 — 위 전폭 표를 표로 찾는다", str([r["text"][:30] for r in rows_l[:4]]))

# ── A 글자층 ──────────────────────────────────────────────
for mode in ("omit", "omit_all"):
    for jl in (False, True):
        getattr(tx, "_HINT_CACHE", {}).clear()
        lay = {}
        rows = tx.page_lines(doc, pdf, 0, tables=mode, join_lines=jl, layout_out=lay)
        seq = tags(rows)
        chk(seq == WANT, "A %s 잇기=%s — 왼쪽 단 전부 → 오른쪽 단" % (mode, jl), str(seq[:8]))
        ti = next((k for k, r in enumerate(rows) if r.get("kind") == "table"), None)
        fi = next((k for k, r in enumerate(rows) if re.search(r"\b[lr]\d\d\b", r.get("text") or "")), None)
        chk(ti is not None and fi is not None and ti < fi, "A %s 잇기=%s — [표] 한 줄은 표 자리(단 앞)" % (mode, jl), str((ti, fi)))
        two = [g for g in lay.get("regions") or [] if g.get("cols") == 2 and not g.get("head")]
        if not jl:      # 이으면 이 검사 쪽은 문장이 끊기지 않아 한 줄로 모인다 — 구역은 줄 자리에서 세므로 잇지 않은 쪽만 본다
          chk(len(two) == 1, "A %s 잇기=%s — 2단 구역 하나" % (mode, jl),
              str([(int(g["y0"]), int(g["y1"]), g["cols"]) for g in lay.get("regions") or []]))

# ── B 글자층 + OCR 낱말 합치기 ────────────────────────────
DPI = 144
k = DPI / 72.0
ws = [{"x0": x0 * k, "y0": y0 * k, "x1": x1 * k, "y1": y1 * k, "surface": t, "conf": 0.95}
      for x0, y0, x1, y1, t, *_ in doc[0].get_text("words")]
for mode in ("lines", "omit_all"):
    getattr(tx, "_HINT_CACHE", {}).clear()
    rows = tx.page_lines(doc, pdf, 0, tables=mode, join_lines=True, ocr_words=ws, ocr_dpi=DPI)
    seq = tags(rows)
    chk(seq.count("r00") == 1, "B %s — 오른쪽 단 첫 줄이 한 번만" % mode, str(seq.count("r00")))
    chk(seq == WANT, "B %s — 합친 뒤에도 왼쪽 단 전부 → 오른쪽 단" % mode, str(seq[:8]))
doc.close()

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
