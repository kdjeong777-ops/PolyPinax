# -*- coding: utf-8 -*-
"""261201-5: 목차 쪽(fitz 그리기)은 맑은 고딕을 문서에 **한 번** 넣고 다른 쪽은 잇는다 (인쇄·다단 SOT §11.10.6 '글꼴', 응답성 SOT §6).

종전: `twoup._kr_text` 가 쪽마다 `insert_text(fontfile=…)` — 쪽마다 글꼴 파일 읽기(`fz_new_font_from_file`)·CID 글꼴 만들기
(`pdf_add_cid_font`)를 다시 해, 배경 목차 만들기가 C 호출 동안 GIL 을 쥐어 책갈피창 '목차 페이지 만들기' 의 메인 최장 정지가
1초를 넘었다(test_toc_page_261116 B 1.06~1.70초 — 쪽 하나 0.1~0.6초, 2026-12-01 실측).
A. 여러 쪽 목차 — 글꼴 넣기(`Page._insertFont`)가 이름마다 한 번(보통·굵게 = 2번). 수정 전 코드는 쪽마다 2번
B. 모든 쪽이 같은 글꼴 xref 를 쓰고, 쪽마다 한글 줄이 글로 뽑힌다(잇기가 글자를 잃지 않는다)
C. 부분집합 뒤 저장 — 한글 그대로·파일이 작다(맑은 고딕 전체가 들어가지 않는다)
D. 부분집합을 만들면 잇기 기억을 지운다(부분집합 글꼴을 다음 쪽에 잇지 않는다 — 편집 꾸밈 SOT §4.5.10 ②).
   ※ 같은 문서에서 부분집합 뒤 같은 이름으로 새 글자를 쓰면 PyMuPDF 자체가 그 글꼴을 다시 써 새 글자가 빠진다(수정 전 코드도 같음) —
     그래서 목차·다단은 다 그린 뒤 마지막에 한 번만 줄인다(인쇄·다단 SOT §11.10.6 '글꼴')
"""
import os, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)                 # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_toc_font_once_%d" % os.getpid())
import fitz
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_toc_font_"))
calls = []
_orig_if = fitz.Page._insertFont
fitz.Page._insertFont = lambda self, *a, **k: (calls.append(a[0] if a else k.get("fontname")), _orig_if(self, *a, **k))[1]
try:
    from viewer import toc_page, twoup
    from viewer.pdf_font import subset_fonts_safely
    if not twoup._kr_font(False)[0]:
        print("SKIP — 맑은 고딕 없음")
        os._exit(0)
    rows = [(1 + (i % 2), "제%d장 한글 목차 줄 시험 %d" % (i // 2 + 1, i), str(i + 3)) for i in range(90)]
    w, h = 595.0, 842.0
    doc, _rects = toc_page.render_fitz(rows, w, h, "목  차")
    n = doc.page_count
    chk(n >= 3, "준비 — 여러 쪽 목차", str(n))
    # A
    chk(len(calls) <= 2, "A ★ 글꼴은 이름마다 한 번만 넣는다(수정 전: 쪽마다 2번)", "%d번 / %d쪽 %s" % (len(calls), n, calls[:6]))
    # B
    xr = {}
    for pg in doc:
        for f in pg.get_fonts():
            if f[4] in ("krf", "krfb"):
                xr.setdefault(f[4], set()).add(f[0])
    chk(all(len(v) == 1 for v in xr.values()) and set(xr) == {"krf", "krfb"} or "krfb" not in xr and len(xr.get("krf", ())) == 1,
        "B 모든 쪽이 같은 글꼴 xref", str(xr))
    ok = all(("한글 목차 줄 시험" in doc[i].get_text()) for i in range(n))
    chk(ok, "B 쪽마다 한글 줄이 글로 뽑힌다", str([doc[i].get_text()[:30] for i in range(n)]))
    # C
    subset_fonts_safely(doc)
    out = tmp / "toc.pdf"
    doc.save(str(out), garbage=4, deflate=True)
    doc.close()
    d2 = fitz.open(str(out))
    chk(all("한글 목차 줄 시험" in d2[i].get_text() for i in range(d2.page_count)), "C 부분집합 뒤에도 한글 그대로")
    chk(out.stat().st_size < 400_000, "C 파일이 작다(쓴 글자만)", str(out.stat().st_size))
    d2.close()
    # D
    from viewer.pdf_font import KR_FONT_MEMO
    d3 = fitz.open()
    p1 = d3.new_page(width=w, height=h)
    twoup._kr_text(p1, (72, 72), "가나다 첫 쪽", 12)
    chk(bool(getattr(d3, KR_FONT_MEMO, None)), "D 준비 — 넣은 글꼴을 문서에 기억", str(getattr(d3, KR_FONT_MEMO, None)))
    subset_fonts_safely(d3)
    chk(not getattr(d3, KR_FONT_MEMO, None), "D 부분집합을 만들면 잇기 기억을 지운다", str(getattr(d3, KR_FONT_MEMO, None)))
    d3.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    fitz.Page._insertFont = _orig_if
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
