# -*- coding: utf-8 -*-
"""261201-23: 목차 쪽(fitz 그리기)은 한글 글자 폭 표를 **쓰는 글자만** 찾는다 (인쇄·다단 SOT §11.10.6 '글꼴', 응답성 SOT §6).

종전: `Page.insert_text` 가 한글(코드 > 255)을 보면 `Document.get_char_widths(xref, 가장 큰 코드+1)` 로 0~5만여 칸의
글리프·폭 표를 파이썬 반복으로 채웠다 — 문서마다 보통·굵게 두 번, 0.1~0.45초씩. 배경 스레드라도 GIL 을 쥐어
1쪽 목차 만들기(test_toc_page_261116 B)의 메인 정지 대부분이 이것이었다(261201-5 실측, 그때는 후보로 남김).
A. 1쪽 목차 — 256칸 넘는 폭 표 채우기(`Document._get_char_widths`, limit > 256)가 0번. 수정 전 코드는 2번(보통·굵게)
B. 쪽 내용(그리기 명령)·뽑은 글이 종전(표를 다 채운 길)과 **바이트까지 같다**
C. 쓸 때 찾는 표의 값 = PyMuPDF 가 채우는 값(한글·영문·글꼴에 없는 글자, 맨 끝 '힣' 포함)
D. 나중 글에 더 큰 코드가 와도 표를 새로 채우지 않고 글이 그대로 뽑힌다
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)                 # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_toc_glyphs_%d" % os.getpid())
import fitz
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


big = []
_orig_cw = fitz.Document._get_char_widths


def _spy(self, xref, bfname, ext, ordering, limit, idx=0):
    if limit > 256:
        big.append(limit)
    return _orig_cw(self, xref, bfname, ext, ordering, limit, idx)


fitz.Document._get_char_widths = _spy
try:
    from viewer import toc_page, twoup, pdf_font
    if not twoup._kr_font(False)[0]:
        print("SKIP — 맑은 고딕 없음")
        os._exit(0)
    rows = [(1 + (i % 2), "제%d장 배경과 목적 시료 채취 %d" % (i // 2 + 1, i), str(i + 3)) for i in range(12)]
    w, h = 595.0, 842.0
    # A
    doc, _r = toc_page.render_fitz(rows, w, h, "목  차")
    chk(doc.page_count == 1, "준비 — 1쪽 목차", str(doc.page_count))
    chk(not big, "A ★ 한글 폭 표를 다 채우지 않는다(수정 전: 보통·굵게 2번, 5만여 칸)", str(big))
    new_c, new_t = doc[0].read_contents(), doc[0].get_text()
    doc.close()
    # B — 종전 길(쓸 때 찾는 표 없이)과 비교
    keep = pdf_font.prime_lazy_glyphs
    pdf_font.prime_lazy_glyphs = lambda *a, **k: None
    try:
        big.clear()
        old, _r = toc_page.render_fitz(rows, w, h, "목  차")
        chk(len(big) >= 1, "B 준비 — 종전 길은 표를 채운다", str(big))
        chk(old[0].read_contents() == new_c, "B 그리기 명령이 종전과 바이트까지 같다")
        chk(old[0].get_text() == new_t and "배경과 목적" in new_t, "B 뽑은 글이 종전과 같다", new_t[:40])
        old.close()
    finally:
        pdf_font.prime_lazy_glyphs = keep
    # C
    d = fitz.open()
    p = d.new_page()
    ff, fo = twoup._kr_font(False)
    xref = p.insert_font(fontname="krf", fontfile=ff)
    fi = next(f for f in d.FontInfos if f[0] == xref)[1]
    codes = [32, 65, 0xB7, 0xAC00, 0xB098, 0xCC28, 0xD7A3, 0x4E00, 0xE000, 0x2026]
    eager = _orig_cw(d, xref, fi["name"], fi["ext"], fi["ordering"], 0xD7A4 + 0x2000)
    lazy = pdf_font.LazyGlyphs(fo)
    bad = [(c, eager[c], lazy[c]) for c in codes if c < len(eager) and (eager[c][0] != lazy[c][0] or abs(eager[c][1] - lazy[c][1]) > 1e-9)]
    chk(not bad, "C 쓸 때 찾는 표 값 = PyMuPDF 가 채우는 값", str(bad))
    d.close()
    # D
    big.clear()
    d = fitz.open()
    p = d.new_page()
    twoup._kr_text(p, (72, 72), "가나다", 12)
    twoup._kr_text(p, (72, 100), "힣 마지막 글자", 12)
    t = p.get_text()
    chk(not big, "D 더 큰 코드가 와도 표를 새로 채우지 않는다", str(big))
    chk("가나다" in t and "힣 마지막 글자" in t, "D 글이 그대로 뽑힌다", t)
    d.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    fitz.Document._get_char_widths = _orig_cw

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
