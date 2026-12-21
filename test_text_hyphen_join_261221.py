# -*- coding: utf-8 -*-
"""261211-256(텍스트 창 SOT §3.7.3·§3.7.4): 줄 끝 하이픈이 `-` 가 아닌 글자(소프트 하이픈 U+00AD·‐ U+2010·‑ U+2011)여도
낱말을 빈칸 없이 잇는다. 다른 프로그램이 OCR 해 넣은 글자층은 줄 끝을 소프트 하이픈으로 적곤 하는데, 화면에 보이지 않아
'하이픈은 지우고 낱말은 띄운'(`pave ment`) 것처럼 보였고 번역이 낱말을 못 알아봤다.

실제 길: 가짜 글자층 PDF(영문 문장, 업무 글 아님) → `panel_kwargs` → `panel_rows`(텍스트 창 일꾼·본문 읽기 공용),
문장 잇기 켬·끔 둘 다. 잇는 규칙 하나(`join_text` — 본문 읽기·`page_carry` — Word 저장)도 같은지."""
import os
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
    print(("PASS" if ok else "FAIL") + " - " + name + ("" if ok else "  " + repr(info)[:400]))
    if not ok:
        fails.append(name)


LINES = ["The asphalt surface of the road was laid on a well pre{h}",
         "pared base so that the long pave{h}",
         "ment would last for many years without any well{h}",
         "known cracking in the cold winter months of the north.",
         "Short line ends with Pre{h}",
         "Mixed asphalt layers in the sample."]


def make(path, h):
    import fitz
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    font = fitz.Font("helv")
    y = 100
    for s in LINES:
        tw = fitz.TextWriter(pg.rect)
        tw.append((72, y), s.format(h=h), font=font, fontsize=12)
        tw.write_text(pg)
        y += 16
    d.save(str(path))
    d.close()


try:
    import fitz
    from viewer import text_extract2 as tx
    tmp = Path(tempfile.mkdtemp(prefix="hyjoin_"))
    for n, (h, name) in enumerate((("-", "ASCII"), ("\u00ad", "소프트 하이픈"), ("\u2010", "U+2010"), ("\u2011", "U+2011"))):
        p = tmp / ("h%d.pdf" % n)
        make(p, h)
        doc = fitz.open(str(p))
        try:
            for jl in (False, True):
                kw, _ = tx.panel_kwargs(doc, 0, lambda k: ([], 0), lambda k: "", join_lines=jl)
                rows, _n = tx.panel_rows(str(p), 0, **kw)
                t = "\n".join(r["text"] for r in rows)
                tag = "%s 문장 잇기 %s" % (name, "켬" if jl else "끔")
                chk("prepared" in t and "pavement" in t and "pave ment" not in t and "\u00ad" not in t,
                    "A %s — 분철은 빈칸 없이 잇는다" % tag, t)
                if h == "\u00ad":
                    # 소프트 하이픈은 늘 분철 — 합성어로 남기지 않고, 대문자로 이어져도 뗀다
                    chk("wellknown" in t and "PreMixed" in t, "B %s — 소프트 하이픈은 늘 뗀다" % tag, t)
                else:
                    # 합성어(사전에 없는 붙인 말)는 붙임표를 남기고 붙인다 — 그 글자 그대로
                    chk(("well" + h + "known") in t and ("Pre" + h + "Mixed") in t, "B %s — 합성어는 붙임표를 남긴다" % tag, t)
        finally:
            doc.close()
    # 잇는 규칙 하나 — 본문 읽기(`join_text`)·Word 저장(`page_carry` 도 `_join_sep`)
    chk(tx.join_text("the pave\u00ad", "ment is") == "the pavement is", "C join_text 소프트 하이픈", tx.join_text("the pave\u00ad", "ment is"))
    chk(tx.join_text("the pave\u2010", "ment is") == "the pavement is", "C join_text U+2010", tx.join_text("the pave\u2010", "ment is"))
    chk(tx.join_text("숫자 범위 10-", "20 까지") == "숫자 범위 10- 20 까지", "D 숫자 뒤 '-' 는 종전대로(낱말 분철 아님)")
    chk(tx.join_text("한글 줄 끝-", "다음 줄") == "한글 줄 끝- 다음 줄", "D 한글 뒤 '-' 는 종전대로")
except Exception:
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
