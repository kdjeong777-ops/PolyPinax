# -*- coding: utf-8 -*-
"""261204-49: 막대그래프는 표가 아니다 (텍스트 창 SOT §3.0 규칙 11 — 글이 든 칸이 `TABLE_MIN_TEXT_CELLS` 보다 적은 '표').

사용자 보고 '그림의 경우 표 2*2 가 3개 있는 것으로 판단했어 — 일반적인 그래프인데'. 검사가 만든 PDF:
위에 칸마다 글이 든 진짜 표(TABLE 1), 아래에 축 틀 안 막대 세 쌍 + 축 숫자 + 'Figure 2.' 제목.
  준비  pdfplumber(`_tables_raw`)가 막대 쌍을 빈 칸 표로 잡는다(아니면 이 검사는 아무것도 보지 않는다)
  A  `_tables` 는 막대 쌍을 빼고 진짜 표는 남긴다
  B  텍스트 창 '표·그림 생략'(`omit_all`) — 막대 자리에 `[표 …]` 가 없고 그래프는 `[그림]` 한 줄, 진짜 표는 `[표 …]` 한 줄
**수정 전 코드로 A·B 실패**.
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
BLACK, GREY, GREEN = (0, 0, 0), (0.6, 0.6, 0.6), (0.2, 0.6, 0.3)


def make(path):
    d = fitz.open()
    p = d.new_page(width=612, height=792)
    # 진짜 표 — 3열 × 3행, 칸마다 글
    p.insert_text((120, 74), "TABLE 1 Values for test sections", fontsize=FS)
    xs, ys = (120, 250, 370, 490), (82, 104, 126, 148)
    for y in ys:
        p.draw_line((xs[0], y), (xs[-1], y), color=BLACK, width=0.7)
    for x in xs:
        p.draw_line((x, ys[0]), (x, ys[-1]), color=BLACK, width=0.7)
    for r in range(3):
        for c in range(3):
            p.insert_text((xs[c] + 6, ys[r] + 15), "v%d%d %d.%d" % (r, c, r + 1, c), fontsize=FS)
    # 막대그래프 — 축 틀, 축 숫자, 막대 세 쌍(테두리 친 채운 사각형, 높이가 다르다), 범례, 제목
    ax = fitz.Rect(150, 300, 500, 560)
    p.draw_rect(ax, color=BLACK, width=0.8)
    for k, v in enumerate(range(0, 18, 2)):
        y = ax.y1 - k * (ax.height / 8)
        p.insert_text((132, y + 3), str(v), fontsize=FS)
    for i, x0 in enumerate((190, 300, 410)):
        h1, h2 = 120 + 30 * i, 80 + 20 * i
        p.draw_rect(fitz.Rect(x0, ax.y1 - h1, x0 + 30, ax.y1), color=BLACK, fill=GREY if i != 1 else GREEN, width=0.6)
        p.draw_rect(fitz.Rect(x0 + 30, ax.y1 - h2, x0 + 60, ax.y1), color=BLACK, fill=BLACK, width=0.6)
        p.insert_text((x0, ax.y1 + 14), "Section %d" % (15 + 4 * i), fontsize=FS)
    p.insert_text((330, 320), "Lab result", fontsize=FS)
    p.insert_text((330, 334), "Field result", fontsize=FS)
    p.insert_text((200, 600), "Figure 2. Comparison of sections.", fontsize=FS)
    d.save(path)
    d.close()


tmp = tempfile.mkdtemp(prefix="pp_bars_")
pdf = os.path.join(tmp, "bars.pdf")
make(pdf)

raw = tx._tables_raw(pdf, 0)
empty = [bb for bb, rows in raw if not any(c and str(c).strip() for r in rows for c in (r or []))]
chk(len(empty) >= 1, "준비 — pdfplumber 가 막대 쌍을 빈 칸 표로 잡는다", str([[round(v) for v in bb] for bb, _r in raw]))

got = tx._tables(pdf, 0)
bars = [bb for bb, _r in got if bb[1] > 250]
real = [bb for bb, _r in got if bb[1] < 200]
chk(not bars, "A 막대 쌍은 표가 아니다", str([[round(v) for v in bb] for bb in bars]))
chk(len(real) == 1, "A 칸에 글이 든 진짜 표는 남는다", str(len(real)))

doc = fitz.open(pdf)
rows = tx.page_lines(doc, pdf, 0, tables="omit_all", join_lines=True)
texts = [r.get("text") or "" for r in rows]
low = [t for r, t in zip(rows, texts) if (r.get("rect") or (0, 0, 0, 0))[1] > 250]
chk(not any(t.startswith("[표") for t in low), "B 그래프 자리에 [표 …] 가 없다", str(low))
chk(sum(1 for t in low if t == "[그림]") == 1, "B 그래프는 [그림] 한 줄", str(low))
chk(sum(1 for t in texts if t.startswith("[표")) == 1, "B 진짜 표는 [표 …] 한 줄", str(texts[:4]))
doc.close()

print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.exit(1 if fails else 0)
