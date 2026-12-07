# -*- coding: utf-8 -*-
"""260628-10: 테스트용 샘플 PDF를 **직접 생성**한다.

종전에는 오프스크린 테스트 13개가 `C:/Claude/MPDF/_samples/…` 의 실제 업무 PDF를
**절대경로로 하드코딩**해 참조했다. 문제가 셋이었다.

  1. 그 파일이 없는 기계에서는 검사가 조용히 건너뛰어진다(가짜 통과).
  2. 샘플을 옮기면 13개 파일이 한꺼번에 깨진다.
  3. 업무 문서의 파일명이 **공개 저장소**에 그대로 들어간다.

여기서 만드는 PDF는 각 테스트가 실제로 의존하는 성질만 재현한다.

  text_pdf()     디지털 문서 — 텍스트 레이어 있음, **TOC 12개**, 30쪽
                 (`_pdf_is_scanned` → False, `_read_orig_toc`/`load_single_pdf` 용)
  scanned_pdf()  스캔 모사 — 페이지가 **이미지 뿐**이라 텍스트 레이어가 없음, 14쪽
                 (`_pdf_is_scanned` → True. 앞 12쪽 표본의 60% 이상이 'ocr' 로 판정되면 참)
  image_strips_pdf() 그림 전용 — 가상 프린터·사진→PDF 꼴, 쪽마다 2048px Flate 그림 띠(261107-19, 응답성 SOT §7.5)
  tiled_bg_pdf()   발표 슬라이드 꼴 — 첫 쪽 질감 배경을 4×4pt 내장 그림(BI) 6만 9천 번으로 깔아 쪽 훑기가 비싸다(261114-11, 응답성 SOT §6)
  paragraph_pdf()  양쪽 맞춤 한글 문단으로 꽉 찬 3쪽 + 제목·목록 줄, 설치 안 된 CJK 글꼴(261113-3, 형식 변환 쪽 맞춤·줄 잇기)
  tight_pdf()      촘촘한 문단·꼭 맞는 상자·꼭 맞는 표·눌러 그린 칸 글·문단 1쪽(261116-30, 변환 결과에서 글이 숨지 않는지)
  math_pdf()       한글 수식 글꼴 꼴(사용자 영역 글자·늘린 막대 글자)의 수식 2쪽(261202-2, 형식 변환 SOT §1.4 — 업무 글꼴 없이 작은 글꼴을 만든다)
  math_image_pdf() 그 1쪽을 그림으로만 다시 만든 스캔 꼴(조각 나눈 판 포함, 261202-3 — 그림 속 수식, 단어학습 SOT §14.26)
  columns_pdf()    전폭 제목 → 2단 본문(가운데 세로선) → 전폭 꼬리 글, 머리말·쪽 번호, 쪽마다 같은 로고 그림 3쪽(261203-2, 변환 단 기능·배경)
  ruled_table_pdf()  괘선이 **선으로 그려진** 3열 표 — pdfplumber 가 표로 인식한다
                 (텍스트 창 SOT §3.3 — 칸을 놓쳐도 글을 잃지 않는지)
  scanned_form_pdf() 스캔 서식 모사 — 그림 위에 **보이지 않는 글자**(render mode 3)로
                 4칸짜리 행을 얹고 잡음(작은 글자·기호·홀쭉한 한 글자)을 섞었다
                 (SOT §3.5·§3.6 — 잡음 거르기·한 행 한 줄·2단 오해 방지)

생성 비용을 매번 치르지 않도록 `%TEMP%` 아래 **버전 붙은 폴더에 캐시**한다.
픽스처 내용을 바꾸면 `_VER` 을 올려 캐시를 무효화할 것.

※ `test_ocr_bookmarks.py` 는 **일부러 이 픽스처를 쓰지 않는다** — 실제 스캔본의
  장식체를 OCR 이 읽어내는지를 보는 검사라, 깨끗한 합성 이미지로 바꾸면 더 약한
  검사가 된다(그 파일 주석 참조).
"""
import os
from pathlib import Path

_VER = "v5"
_DIR = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".") / f"polypdf_fixtures_{_VER}"

# TOC — 계층(레벨 1/2)을 섞어 트리 구성까지 검사되게 한다.
_TOC = [
    (1, "표지", 1),
    (1, "목차", 2),
    (1, "제1장 총칙", 3),
    (2, "1.1 적용 범위", 4),
    (2, "1.2 용어 정의", 6),
    (1, "제2장 재료", 9),
    (2, "2.1 골재", 10),
    (2, "2.2 아스팔트", 13),
    (1, "제3장 시공", 17),
    (2, "3.1 준비", 18),
    (2, "3.2 포설", 22),
    (1, "부칙", 27),
]
_TEXT_PAGES = 30
_SCAN_PAGES = 14
# 한글이 든 픽스처용 글꼴 — 없으면 기본 글꼴(라틴만)로 만든다.
_KRFONT = next((f for f in (r'C:\Windows\Fonts\malgun.ttf',
                            r'C:\Windows\Fonts\gulim.ttc')
                if Path(f).exists()), '')


KRFONT = _KRFONT      # 검사에서도 같은 글꼴을 쓴다(한글 픽스처)


def _ensure_dir() -> Path:
    _DIR.mkdir(parents=True, exist_ok=True)
    return _DIR


def _build_text_pdf(dst: Path) -> None:
    import fitz
    doc = fitz.open()
    for i in range(_TEXT_PAGES):
        pg = doc.new_page(width=420, height=595)          # A5 정도
        pg.insert_text((50, 70), f"Sample Document  page {i + 1}", fontsize=14)
        for ln in range(10):
            pg.insert_text((50, 110 + ln * 22),
                           f"line {ln} of page {i + 1} - sample body text", fontsize=10)
    doc.set_toc([[lvl, title, pno] for lvl, title, pno in _TOC])
    doc.save(str(dst))
    doc.close()


def _build_scanned_pdf(dst: Path) -> None:
    """텍스트를 **이미지로 굽고** 그 이미지만 담은 PDF — 텍스트 레이어가 없다."""
    import fitz
    src = fitz.open()
    for i in range(_SCAN_PAGES):
        pg = src.new_page(width=420, height=595)
        pg.insert_text((50, 80), f"SCANNED PAGE {i + 1}", fontsize=20)
        for ln in range(6):
            pg.insert_text((50, 130 + ln * 26), f"scanned body line {ln}", fontsize=12)
    out = fitz.open()
    for i in range(src.page_count):
        pix = src.load_page(i).get_pixmap(dpi=110)
        p = out.new_page(width=pix.width, height=pix.height)
        p.insert_image(p.rect, pixmap=pix)                 # 이미지만 → 텍스트 레이어 없음
    src.close()
    out.save(str(dst))
    out.close()


_STRIP_PAGES = 3


def _build_image_strips_pdf(dst: Path) -> None:
    """261107-19(응답성 SOT §7.5): **그림 전용 PDF** — 가상 프린터(Ghostscript)·사진→PDF 가 만드는 꼴.
    A4 3쪽, 쪽마다 폭 2048px 그림 띠 4개(FlateDecode, 글자층 없음). 그림에 무늬를 그려 넣어 실제 사진처럼 압축이 덜 되게 한다."""
    import fitz
    out = fitz.open()
    W, H = 595.0, 842.0
    band = H / 4
    for i in range(_STRIP_PAGES):
        src = fitz.open()
        sp = src.new_page(width=W, height=H)
        for k in range(60):                              # 색 무늬(띠마다 다르게)
            x = (k * 37 + i * 11) % int(W); y = (k * 53 + i * 7) % int(H)
            sp.draw_circle((x, y), 20 + (k * 13) % 70, color=None,
                           fill=(((k * 7) % 10) / 10.0, ((k * 3 + i) % 10) / 10.0, ((k * 5) % 10) / 10.0))
            sp.insert_text((20 + (k * 29) % 500, 20 + (k * 41) % 800), "photo %d-%d" % (i, k), fontsize=9 + k % 12)
        p = out.new_page(width=W, height=H)
        for s in range(4):
            r = fitz.Rect(0, s * band, W, (s + 1) * band)
            z = 2048.0 / W
            pix = sp.get_pixmap(matrix=fitz.Matrix(z, z), clip=r)
            # 사진 같은 잡음(아래 1비트, 띠 둘에 하나) — 큰 정수 XOR 로 한 번에. 압축이 덜 돼 실제 산출물(쪽당 ~2MB)과 비슷한 무게가 된다
            if s % 2:
                p.insert_image(r, pixmap=pix)
                continue
            raw = pix.samples
            noise = int.from_bytes(os.urandom(len(raw)), "little") & int.from_bytes(b"\x01" * len(raw), "little")
            mixed = (int.from_bytes(raw, "little") ^ noise).to_bytes(len(raw), "little")
            pix = fitz.Pixmap(fitz.csRGB, pix.width, pix.height, mixed, False)
            p.insert_image(r, pixmap=pix)
        src.close()
    out.save(str(dst), deflate=True)
    out.close()


def image_strips_pdf() -> str:
    """그림 전용 PDF(가상 프린터·사진→PDF 꼴, 3쪽 · 쪽마다 2048px Flate 띠 4개) 경로 — 측정 묶음 T7 도 이것을 쓴다."""
    d = _ensure_dir()
    p = d / "sample_image_strips.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_image_strips_pdf(p)
    return str(p)


_TILE_N = 69000


def _build_tiled_bg_pdf(dst: Path) -> None:
    """261114-11(응답성 SOT §6 표·단어학습 SOT §14.18): 발표 슬라이드 꼴 — 첫 쪽 질감 배경을 **4×4pt 내장 그림(BI, 16×16 1비트)** 6만 9천 번 깔고
    그 위에 보이는 영문 글(가로 쪽). 실제 TRB9.pdf 는 CCITT 내장 그림 23,296개 — 쪽 내용을 한 번 훑는 데 0.2~0.67초라 메인·배경에서 여러 번 훑으면 선다.
    이 픽스처 한 번 훑기는 약 0.3초(무압축이라 개수를 늘렸다). 2~5쪽은 보통 글."""
    import fitz
    doc = fitz.open()
    W, H = 842.0, 595.0
    p = doc.new_page(width=W, height=H)
    p.insert_text((1, 1), " ", fontsize=1)                  # 내용 흐름 하나를 만든다(아래에서 갈아 끼운다)
    cols = int(W // 4)
    mask = bytes((k * 37) & 0xFF for k in range(32))        # 16×16 1비트 무늬
    # TRB9.pdf 와 같은 꼴 — 내장 그림(BI … ID … EI, 16×16 1비트 마스크)을 칸마다. 그림 객체를 부르는 Do 와 달리 쪽을 훑을 때마다 그림을 다시 읽는다
    ops = [b"q 4 0 0 4 %d %d cm BI /IM true /W 16 /H 16 /BPC 1 /D [1 0] ID " % ((k % cols) * 4, int(H) - 4 - (k // cols) * 4)
           + mask + b" EI Q" for k in range(_TILE_N)]
    cx = p.get_contents()[0]
    doc.update_stream(cx, b"0.35 0.35 0.35 rg\n" + b"\n".join(ops) + b"\n")
    p.insert_text((60, 300), "Accelerated Pavement Testing and Modelling in South Africa", fontsize=22)
    p.insert_text((60, 340), "Materials and pavement specialist workshop presentation", fontsize=16)
    for i in range(4):
        q = doc.new_page(width=W, height=H)
        q.insert_text((60, 120), f"Slide {i + 2} pavement testing results and analysis", fontsize=18)
    doc.save(str(dst), deflate=True)
    doc.close()


def tiled_bg_pdf() -> str:
    """첫 쪽 배경을 작은 내장 그림 6만 9천 개로 깐 발표 PDF(5쪽, 가로) 경로 — 쪽 훑기가 비싼 쪽(261114-11)."""
    d = _ensure_dir()
    p = d / "sample_tiled_bg.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_tiled_bg_pdf(p)
    return str(p)


_PARA_PAGES = 3
_PARA_BODY = ("중대재해를 줄이기 위한 위험성평가는 노사가 함께 사업장의 유해 위험요인을 스스로 찾아 개선 대책을 세우고 이행하는 "
              "제도이며 현장에 맞게 자리 잡도록 기준과 지원을 함께 마련한다. ")


def _build_paragraph_pdf(dst: Path) -> None:
    """261113-3(형식 변환 SOT §1.2): 쪽을 채운 **한글 문단**(여러 줄, 오른쪽 끝 가까이까지) + 제목 + 목록 줄 + 꼬리말 — 3쪽.
    글꼴은 PDF 기본 CJK(`korea` — Windows 에 설치되지 않은 이름)라 Word 가 다른 글꼴로 바꿔 그리는 길을 탄다."""
    import fitz
    doc = fitz.open()
    for i in range(_PARA_PAGES):
        pg = doc.new_page(width=595, height=842)
        y = 70.0
        pg.insert_text((72, y + 16), f"제{i + 1}장 추진 배경", fontsize=18, fontname="korea")
        y += 40
        for k in range(3):                                   # 문단 셋 — 줄마다 오른쪽 끝까지(양쪽 맞춤), 문단 사이 빈 자리
            r = fitz.Rect(72, y, 523, y + 200)
            left = pg.insert_textbox(r, _PARA_BODY * 3, fontsize=12, fontname="korea", align=fitz.TEXT_ALIGN_JUSTIFY,
                                     lineheight=1.4)
            y += (200 - left) + 14
            if k == 1:
                for j, t in enumerate(("○ 첫째 목록 줄", "○ 둘째 목록 줄", "○ 셋째 목록 줄")):
                    pg.insert_text((90, y + 12), t, fontsize=12, fontname="korea")
                    y += 18
                y += 8
        pg.insert_text((290, 815), f"- {i + 1} -", fontsize=9, fontname="korea")
    doc.save(str(dst))
    doc.close()


def paragraph_pdf() -> str:
    """양쪽 맞춤 한글 문단으로 쪽을 채운 PDF(3쪽, 설치 안 된 글꼴) 경로 — 형식 변환 쪽 맞춤·줄 잇기 검사(261113-3)."""
    d = _ensure_dir()
    p = d / "sample_paragraphs.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_paragraph_pdf(p)
    return str(p)


def _build_tight_pdf(dst: Path) -> None:
    """261116-30(형식 변환 SOT §1.3): 변환 결과에서 글이 숨기 쉬운 꼴 — ① 줄 간격이 글자 크기에 가까운 문단(12 pt 글, 줄 간격 12.6 pt)
    ② 글에 꼭 맞게 그린 상자 안의 두 줄 ③ 행 높이가 꼭 맞는 괘선 표(칸 글이 길어 바꾼 글꼴로는 두 줄이 된다)."""
    import fitz
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((72, 80), "촘촘한 줄 간격 문단", fontsize=16, fontname="korea")
    y = 110.0
    for k in range(6):                                              # 줄 간격 = 글자 크기 × 1.05
        pg.insert_text((72, y), f"{k + 1}번째 줄 촘촘한 문단의 글 숨으면 안 됨", fontsize=12, fontname="korea")
        y += 12.6
    bx = fitz.Rect(72, 200, 330, 200 + 3 * 11.5 + 3)               # 글에 꼭 맞는 상자 — 세 줄
    pg.draw_rect(bx, color=(0, 0, 0), width=0.8)
    for k, t in enumerate(("상자 안 첫째 줄 글", "상자 안 둘째 줄 글", "상자 안 셋째 줄 가려지면 안 됨")):
        pg.insert_text((76, 211 + k * 11.5), t, fontsize=10, fontname="korea")
    x0, y0, cw, rh = 72, 280, 150, 15                               # 행 높이 15 pt 표(칸 글 10 pt 한 줄)
    for r in range(4):
        pg.draw_line((x0, y0 + r * rh), (x0 + 3 * cw, y0 + r * rh))
    for c in range(4):
        pg.draw_line((x0 + c * cw, y0), (x0 + c * cw, y0 + 3 * rh))
    for r in range(3):
        for c in range(3):
            pg.insert_text((x0 + c * cw + 3, y0 + r * rh + 11), f"칸{r}{c} 표 글", fontsize=10, fontname="korea")
    # ④ 가로로 눌러 그린 칸 글(원본은 칸에 들지만 보통 너비로 쓰면 두 줄) — 행 높이가 '정확히' 면 둘째 줄이 숨는다
    x0, y0 = 72, 360
    for r in range(3):
        pg.draw_line((x0, y0 + r * rh), (x0 + 2 * cw, y0 + r * rh))
    for c in range(3):
        pg.draw_line((x0 + c * cw, y0), (x0 + c * cw, y0 + 2 * rh))
    for r in range(2):
        for c in range(2):
            pt = fitz.Point(x0 + c * cw + 3, y0 + r * rh + 11)
            pg.insert_text(pt, f"눌린칸{r}{c} 원본에서는 한 줄에 드는 긴 칸 글", fontsize=10, fontname="korea",
                           morph=(pt, fitz.Matrix(0.62, 1)))
    # ⑤ 세로로 눌러 그린 문단(글자 12 pt, 줄 간격 10 pt) — 줄 간격이 '정확히' 10 pt 면 글자 위가 잘린다
    y = 430.0
    for k in range(4):
        pt = fitz.Point(72, y)
        pg.insert_text(pt, f"눌린줄{k + 1} 줄 간격이 글자보다 좁은 문단", fontsize=12, fontname="korea", morph=(pt, fitz.Matrix(1, 0.8)))
        y += 10.0
    doc.save(str(dst))
    doc.close()


MATH_LINEAR = ["1", "a_n", "x^2", "3/2", "√10", "∑_(k=1)^8 a_k"]   # math_pdf() 1쪽 수식 — 왼쪽부터(형식 변환 SOT §1.4)
MATH_LINE1 = "첫째항이 1인 수열 a_n에서 x^2과 3/2의 합"            # 빈칸은 견주지 않는다
MATH_LINE2 = "또 √10과 ∑_(k=1)^8 a_k의 값은?"


def _math_font(dst: Path) -> None:
    """한글 수식 글꼴(`HyhwpEQ`)의 사용자 영역 자리만 흉내 낸 작은 TrueType — 글자 모양은 네모, **분수 막대는 얇은 가로 띠**
    (수식 구조는 글자 자리·크기로 읽고, 막대 높이만 그려 잰다 — 형식 변환 SOT §1.4). 업무 글꼴을 싣지 않는다."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    upm = 1000
    # 코드: (이름, 너비, 잉크 x0, y0, x1, y1) — 단위 1/1000 em
    spec = {0xE034 + i: (f"d{i}", 500, 80, 0, 420, 670) for i in range(10)}             # 1–9·0
    for ch, code in (("a", 0xE0E5), ("k", 0xE0EF), ("n", 0xE0F2), ("x", 0xE0FC)):
        spec[code] = (f"i_{ch}", 520, 40, 0, 480, 450)
    spec.update({0xE047: ("eq", 780, 60, 160, 720, 390), 0xE048: ("plus", 780, 60, 0, 720, 600),
                 0xE046: ("minus", 760, 60, 260, 700, 300), 0xE06D: ("bar", 500, 0, 280, 500, 320),
                 0xE05C: ("rad", 1000, 220, -200, 1000, 800), 0xE067: ("sum", 720, 50, 0, 660, 690)})
    order = [".notdef"] + [v[0] for v in spec.values()]
    fb = FontBuilder(upm, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({code: v[0] for code, v in spec.items()})
    glyphs, metrics = {}, {".notdef": (500, 0)}
    pen = TTGlyphPen(None)
    glyphs[".notdef"] = pen.glyph()
    for _code, (name, adv, x0, y0, x1, y1) in spec.items():
        pen = TTGlyphPen(None)
        pen.moveTo((x0, y0)); pen.lineTo((x0, y1)); pen.lineTo((x1, y1)); pen.lineTo((x1, y0)); pen.closePath()
        glyphs[name] = pen.glyph()
        metrics[name] = (adv, x0)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "HyhwpEQ", "styleName": "Regular", "psName": "HyhwpEQ"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.save(str(dst))


def _build_math_pdf(dst: Path) -> None:
    """한글이 만든 수학 문제지 꼴 2쪽(261202-2, 형식 변환 SOT §1.4).
    1쪽: 한글 글줄 둘 사이에 수식 — 글자(1)·아래 첨자(a_n)·위 첨자(x^2)·분수(3/2, 막대는 늘린 글자)·근호(√10)·∑ 범위.
    2쪽: 머리 줄 + 가운데 세로줄이 두 단을 둘러싼 선 묶음 + 단마다 짧은 줄의 글 — 선 그림으로 보지 않아야 한다(§1)."""
    import fitz
    fpath = dst.with_name("math_eq_font.ttf")
    _math_font(fpath)
    kr = fitz.Font("korea")
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_font(fontname="EQ", fontfile=str(fpath))
    S, s = 11.0, 7.5
    adv = {0xE06D: 0.5, 0xE05C: 1.0, 0xE067: 0.72, 0xE047: 0.78, 0xE048: 0.78, 0xE046: 0.76}

    def eq(code, x, y, size=S, sx=1.0):
        pt = fitz.Point(x, y)
        pg.insert_text(pt, chr(code), fontname="EQ", fontsize=size, morph=(pt, fitz.Matrix(sx, 1)) if sx != 1.0 else None)
        a = adv.get(code, 0.52 if code >= 0xE0E5 else 0.5)
        return x + a * size * sx

    def ko(text, x, y):
        pg.insert_text((x, y), text, fontname="korea", fontsize=S)
        # 실제 놓인 글자 상자 끝 — 글꼴 너비로 어림하면 다음 수식 글자가 앞 글자에 겹쳤다
        words = [w for w in pg.get_text("words") if abs(w[3] - y) < S and w[0] >= x - 0.5]
        end = max((w[2] for w in words if w[0] < x + kr.text_length(text, fontsize=S) + 1), default=None)
        return (end + (0.3 * S if text.endswith(" ") else 0.5)) if end is not None else x + kr.text_length(text, fontsize=S)

    D = lambda n: 0xE034 + (n - 1) % 10        # noqa: E731 — 숫자 1–9, 0
    y = 140.0
    x = ko("첫째항이 ", 72, y)
    x = eq(D(1), x, y)
    x = ko("인 수열 ", x, y)
    x = eq(0xE0E5, x, y)                                   # a_n
    x = eq(0xE0F2, x, y + 2.5, s)
    x = ko("에서 ", x + 1, y)
    x = eq(0xE0FC, x, y)                                   # x^2
    x = eq(D(2), x, y - 4.5, s)
    x = ko("과 ", x + 1, y)
    bar = y - 0.30 * S                                     # 수학 축
    eq(D(3), x + 1.0, bar - 1.5)                           # 3/2 — 막대는 늘린 글자(잉크 0.28~0.32 em)
    eq(D(2), x + 1.0, bar + 1.5 + 7.4)
    x = eq(0xE06D, x, y, S, sx=7.5 / (0.5 * S))
    x = ko("의 합", x + 1, y)
    y = 190.0
    x = ko("또 ", 72, y)
    rx = eq(0xE05C, x, y)                                  # √10 — 윗줄 막대는 근호 위 끝(0.8 em)
    eq(D(1), rx, y)
    eq(D(10), rx + 5.5, y)
    eq(0xE06D, rx, y - 0.8 * S + 0.30 * S, S, sx=11.0 / (0.5 * S))
    x = ko("과 ", rx + 12, y)
    sx0 = x
    x = eq(0xE067, x, y + 3, 16.0)                         # ∑ — 아래 k=1, 위 8
    lx = sx0 + 0.36 * 16 - 0.5 * (0.52 + 0.78 + 0.5) * s
    lx = eq(0xE0EF, lx, y + 3 + 7.5, s)
    lx = eq(0xE047, lx, y + 3 + 7.5, s)
    eq(D(1), lx, y + 3 + 7.5, s)
    eq(D(8), sx0 + 0.36 * 16 - 0.25 * s, y + 3 - 11.0 - 2.0, s)
    x = eq(0xE0E5, x + 1, y)                               # a_k
    x = eq(0xE0EF, x, y + 2.5, s)
    ko("의 값은?", x + 1, y)
    # 2쪽 — 두 단을 둘러싼 선 묶음(머리 줄·가운데 세로줄·단 머리 밑줄 둘) + 단마다 짧은 글 줄
    p2 = doc.new_page(width=595, height=842)
    for a, b in (((60, 80), (535, 80)), ((297, 80), (297, 760)), ((70, 110), (120, 110)), ((310, 110), (360, 110))):
        sh = p2.new_shape()                                # 선마다 따로(선 조각 넷 — §1 `FIG_MIN_PATHS`)
        sh.draw_line(a, b)
        sh.finish(color=(0, 0, 0), width=0.8)
        sh.commit()
    for k in range(14):
        p2.insert_text((70, 140 + k * 30), f"왼쪽 단 {k + 1}번째 글 줄입니다", fontname="korea", fontsize=S)
        p2.insert_text((310, 140 + k * 30), f"오른쪽 단 {k + 1}번째 글 줄", fontname="korea", fontsize=S)
    doc.save(str(dst))
    doc.close()


def math_pdf() -> str:
    """한글 수식 글꼴 꼴의 수식이 든 2쪽 PDF 경로(261202-2, 형식 변환 SOT §1.4) — 1쪽 수식은 `MATH_LINEAR`, 글 줄은 `MATH_LINE1·2`."""
    d = _ensure_dir()
    p = d / "sample_math.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_math_pdf(p)
    return str(p)


MATH_LATEX = ["1", "a_{n}", "x^{2}", "\\frac{3}{2}", "\\sqrt{10}", "\\sum_{k=1}^{8} a_{k}"]   # MATH_LINEAR 와 같은 차례


def _build_math_image_pdf(dst: Path, tiles: int) -> None:
    """`math_pdf()` 1쪽을 그림으로만 다시 만든 스캔 꼴(글자층 없음, 261202-3). `tiles` 가 2 이상이면 쪽 그림을 조각 tiles×tiles 로 나눠 놓는다
    (조각 하나는 작아 '바탕 그림' 규칙에 안 걸리던 꼴 — 형식 변환 SOT §1)."""
    import fitz
    src = fitz.open(math_pdf())
    pg = src[0]
    w, h = pg.rect.width, pg.rect.height
    dpi = 200
    doc = fitz.open()
    out = doc.new_page(width=w, height=h)
    for iy in range(tiles):
        for ix in range(tiles):
            clip = fitz.Rect(w * ix / tiles, h * iy / tiles, w * (ix + 1) / tiles, h * (iy + 1) / tiles)
            pix = pg.get_pixmap(dpi=dpi, clip=clip, alpha=False)
            out.insert_image(clip, stream=pix.tobytes("png"))
    doc.save(str(dst))
    doc.close()
    src.close()


def math_image_pdf(tiles: int = 1) -> str:
    """`math_pdf()` 1쪽의 그림 판(스캔 꼴, 1쪽) 경로 — 수식 자리는 `math_pdf()` 의 수식 자리와 같다(pt)."""
    d = _ensure_dir()
    p = d / f"sample_math_image_{int(tiles)}.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_math_image_pdf(p, int(tiles))
    return str(p)


def tight_pdf() -> str:
    """줄 간격이 좁은 문단·꼭 맞는 상자·행 높이가 꼭 맞는 표가 든 1쪽 PDF 경로 — 변환 결과에서 글이 숨지 않는지(261116-30)."""
    d = _ensure_dir()
    p = d / "sample_tight.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_tight_pdf(p)
    return str(p)


def text_pdf() -> str:
    """디지털 PDF(텍스트 레이어 + TOC 12개, 30쪽) 경로."""
    d = _ensure_dir()
    p = d / "sample_text.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_text_pdf(p)
    return str(p)


COLS_PAGES = 3
COLS_REGIONS = [{"y0": 100.0, "y1": 712.0, "cols": [[60.0, 285.0], [310.0, 540.0]]}]   # columns_pdf 의 다단 구역(쪽마다 같다)
COLS_LOGO = (480.0, 14.0, 540.0, 40.0)                                                 # columns_pdf 의 되풀이 그림 자리


def _build_columns_pdf(dst: Path) -> None:
    """261203-2(형식 변환 SOT §1.5·§1.6): 다단 쪽 — 전폭 제목 → **2단 본문**(두 단 줄이 같은 높이, 가운데 세로선) → 전폭 꼬리 글,
    쪽마다 같은 머리말·쪽 번호, 쪽마다 **같은 자리 같은 그림**(로고 — 배경). 낱말 `L<쪽><줄>`·`R<쪽><줄>` 로 단을 가린다."""
    import fitz
    doc = fitz.open()
    logo = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 26), False)
    logo.set_rect(logo.irect, (40, 90, 200))
    logo_png = logo.tobytes("png")
    for i in range(COLS_PAGES):
        pg = doc.new_page(width=595, height=842)
        pg.insert_image(fitz.Rect(*COLS_LOGO), stream=logo_png)
        pg.insert_text((72, 30), "COLS HEADER TEXT", fontsize=9)
        pg.insert_text((72, 80), ("Alpha chapter opening", "Beta section begins", "Gamma part starts")[i % 3], fontsize=16)
        pg.draw_line((297.5, 105), (297.5, 705), width=0.6)
        for k in range(12):
            y = 130 + k * 46
            pg.insert_text((62, y), f"L{i + 1}{k:02d} left column words go here", fontsize=10)
            pg.insert_text((312, y), f"R{i + 1}{k:02d} right column words go here", fontsize=10)
        pg.insert_text((72, 740), f"WIDE{i + 1} full width closing line under both columns", fontsize=10)
        pg.insert_text((290, 815), f"- {i + 1} -", fontsize=9)
    doc.save(str(dst))
    doc.close()


def columns_pdf() -> str:
    """다단(2단) 쪽 3장 + 머리말·쪽 번호 + 되풀이 로고 그림 PDF 경로 — 변환의 단 기능·배경(261203-2)."""
    d = _ensure_dir()
    p = d / "sample_columns.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_columns_pdf(p)
    return str(p)


def small_pdf(dst, tag: str = "doc", pages: int = 2) -> str:
    """작은 디지털 PDF(쪽마다 제목·본문 두 줄) — 폴더 일괄 검사가 여러 개 만든다(261202-6)."""
    import fitz
    doc = fitz.open()
    for i in range(pages):
        pg = doc.new_page(width=420, height=595)
        pg.insert_text((50, 70), f"{tag} heading {i + 1}", fontsize=14)
        pg.insert_text((50, 110), f"{tag} body line of page {i + 1}", fontsize=10)
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dst))
    doc.close()
    return str(dst)


def pdf_tree(root) -> dict:
    """폴더 일괄 검사용 나무(261202-6, 응답성 SOT §4.10·형식 변환 SOT §2.5) — 만든 경로를 이름별로 돌려준다.

    root/a.pdf · root/B.PDF(대문자 확장자) · root/sub/c.pdf · root/sub/deep/d.pdf (모두 PDF)
    root/~$tmp.pdf(Office 임시 — 빠져야 함) · root/note.txt(PDF 아님) · root/_원본/e.pdf(원본 백업 폴더 — 내려가지 않음)"""
    r = Path(root)
    out = {"a": small_pdf(r / "a.pdf", "AAA"), "B": small_pdf(r / "B.PDF", "BBB"),
           "c": small_pdf(r / "sub" / "c.pdf", "CCC"), "d": small_pdf(r / "sub" / "deep" / "d.pdf", "DDD"),
           "tmp": small_pdf(r / "~$tmp.pdf", "TMP"), "e": small_pdf(r / "_원본" / "e.pdf", "EEE")}
    (r / "note.txt").write_text("not a pdf", encoding="utf-8")
    out["txt"] = str(r / "note.txt")
    return out


def scanned_pdf() -> str:
    """스캔 모사 PDF(이미지 전용, 14쪽) 경로 — `_pdf_is_scanned` 가 True 로 본다."""
    d = _ensure_dir()
    p = d / "sample_scanned.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_scanned_pdf(p)
    return str(p)


def _build_ruled_table_pdf(dst) -> None:
    """괘선을 **선으로** 그린 3열 표 — pdfplumber 가 표로 잡는다."""
    import fitz
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    x = [70.0, 240.0, 400.0, 520.0]
    y = [160.0, 185.0, 210.0, 235.0]
    for yy in y:
        pg.draw_line(fitz.Point(x[0], yy), fitz.Point(x[-1], yy))
    for xx in x:
        pg.draw_line(fitz.Point(xx, y[0]), fitz.Point(xx, y[-1]))
    rows = [('항 목', '시 험 방 법', '기 준'),
            ('모래당량(%)', 'KS F 2340', '50 이상'),
            ('잔골재 입형(%)', 'KS F 2384', '45 이상')]
    kw = dict(fontsize=10, fontfile=_KRFONT, fontname='kr') if _KRFONT else dict(fontsize=10)
    for r, cells in enumerate(rows):
        for c, t in enumerate(cells):
            pg.insert_text((x[c] + 6, y[r] + 17), t, **kw)
    pg.insert_text((70, 120), '<표 1> 잔골재의 품질', **kw)
    doc.save(str(dst))
    doc.close()


def _build_scanned_form_pdf(dst) -> None:
    """그림 위에 **보이지 않는 글자**로 얹은 서식 + 잡음(§3.5)."""
    import fitz
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 595, 842))
    pix.clear_with(255)
    pg.insert_image(pg.rect, pixmap=pix)
    base = dict(render_mode=3)
    if _KRFONT:
        base.update(fontfile=_KRFONT, fontname='kr')
    # 한 행에 네 칸 — 가운데가 비어 보이지만 2단이 아니다(왼쪽 끝이 제각각)
    cells = [(52, 100, '제품종류'), (155, 100, '일반아스팔트혼합물'),
             (330, 100, '구 분'), (440, 100, '요약표'),
             (52, 130, '제품규격'), (200, 130, 'WC-3'),
             (330, 130, '작성자'), (470, 130, '홍길동'),
             (52, 160, '작성일자'), (185, 160, '2026년 2월'),
             (330, 160, '확인자'), (469, 160, '김철수')]
    for cx, cy, t in cells:
        pg.insert_text((cx, cy), t, fontsize=10, **base)
    pg.insert_text((60, 220), '[ Hot Asphalt Paving Mixture', fontsize=10, **base)
    pg.insert_text((215, 220), ']', fontsize=10, **base)   # 같은 줄의 닫는 괄호
    pg.insert_text((60, 260), '아주 큰 제목', fontsize=30, **base)
    # 잡음 셋 — 너무 작다 / 기호만 / 한 글자인데 홀쭉하다
    pg.insert_text((400, 60), '픔', fontsize=2.0, **base)
    pg.insert_text((430, 300), '■', fontsize=16, **base)
    pg.insert_text((470, 300), '☜', fontsize=14, **base)
    doc.save(str(dst))
    doc.close()


def ruled_table_pdf() -> str:
    """괘선이 그려진 3열 표가 든 PDF 경로(텍스트 창 SOT §3.3)."""
    d = _ensure_dir()
    p = d / 'sample_table.pdf'
    if not p.exists() or p.stat().st_size == 0:
        _build_ruled_table_pdf(p)
    return str(p)


def scanned_form_pdf() -> str:
    """보이지 않는 글자층 + 잡음이 든 서식 PDF 경로(텍스트 창 SOT §3.5·§3.6)."""
    d = _ensure_dir()
    p = d / 'sample_scanform.pdf'
    if not p.exists() or p.stat().st_size == 0:
        _build_scanned_form_pdf(p)
    return str(p)

CAPS_TOC = [[1, "1 Introduction", 1], [2, "1.1 Scope of the work", 1], [1, "2 Materials", 2], [1, "3 Results", 3]]


def _build_captions_pdf(dst) -> None:
    """형식 변환 SOT §1.7: 책갈피(깊이 1·2) + 표 위 제목·그림 아래 제목 + 장 번호(`Table 2.1`) + 겹친 번호(`Figure 3` 두 번) +
    개체 곁이 아닌 제목 꼴 본문 줄(`Figure 1 shows …`). 영문만(글꼴 없는 기계에서도 같다)."""
    import fitz
    doc = fitz.open()
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 110), False)
    pix.set_rect(pix.irect, (60, 140, 90))
    png = pix.tobytes("png")

    def table(pg, y0, label):
        x = [80.0, 230.0, 380.0, 515.0]
        y = [y0, y0 + 22, y0 + 44, y0 + 66]
        for yy in y:
            pg.draw_line(fitz.Point(x[0], yy), fitz.Point(x[-1], yy))
        for xx in x:
            pg.draw_line(fitz.Point(xx, y[0]), fitz.Point(xx, y[-1]))
        for r in range(3):
            for c in range(3):
                pg.insert_text((x[c] + 6, y[r] + 15), "%s r%dc%d" % (label, r, c), fontsize=9)

    def figure(pg, y0, cap):
        pg.insert_image(fitz.Rect(197, y0, 397, y0 + 110), stream=png)
        pg.insert_text((210, y0 + 128), cap, fontsize=9)

    def body(pg, y, text):
        pg.insert_text((72, y), text, fontsize=10)
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((72, 80), "1 Introduction", fontsize=16)
    body(p1, 110, "This report describes the plant and the trial sections in short sentences.")
    p1.insert_text((80, 150), "Table 1. Test results", fontsize=9)
    table(p1, 160, "T1")
    body(p1, 270, "The values in the table are averages of three specimens each.")
    figure(p1, 300, "Figure 1. Overall structure")
    p1.insert_text((72, 500), "1.1 Scope of the work", fontsize=13)
    body(p1, 530, "Body text after the scope heading keeps going for a while here.")
    body(p1, 640, "Figure 1 shows the layout of the plant from the north side.")
    # 장 제목은 쪽마다 다른 높이에 — 같은 자리에 '숫자 = 쪽' 이면 텍스트 창이 머리말(쪽 번호)로 본다
    p2 = doc.new_page(width=595, height=842)
    body(p2, 80, "The first chapter ends with this closing remark on the second page.")
    p2.insert_text((72, 130), "2 Materials", fontsize=16)
    p2.insert_text((80, 170), "Table 2.1 Mix design", fontsize=9)
    table(p2, 180, "T21")
    body(p2, 290, "Second paragraph between the two tables of this chapter.")
    p2.insert_text((80, 330), "Table 2.2 Gradation", fontsize=9)
    table(p2, 340, "T22")
    figure(p2, 460, "Figure 2.1 Sample photo")
    p3 = doc.new_page(width=595, height=842)
    body(p3, 80, "Some words about the materials before the results chapter starts.")
    p3.insert_text((72, 200), "3 Results", fontsize=16)
    figure(p3, 230, "Figure 3. Trend of strength")
    body(p3, 410, "The trend repeats in the next figure with another sample set.")
    figure(p3, 440, "Figure 3. Trend of stiffness")
    doc.set_toc(CAPS_TOC)
    doc.save(str(dst))
    doc.close()


def captions_pdf() -> str:
    """책갈피·표/그림 제목(캡션)·장 번호가 든 3쪽 PDF 경로 — 변환의 캡션·제목 스타일(형식 변환 SOT §1.7)."""
    d = _ensure_dir()
    p = d / "sample_captions.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_captions_pdf(p)
    return str(p)


PIC_JPEG_SIZE = (240, 160)      # pictures_pdf 사진의 픽셀 크기


def picture_jpeg() -> bytes:
    """`pictures_pdf()` 에 넣은 사진의 원본 JPEG 바이트(같은 값을 다시 만든다 — 결과와 바이트를 견준다)."""
    import io
    from PIL import Image
    im = Image.new("RGB", PIC_JPEG_SIZE)
    px = im.load()
    for x in range(PIC_JPEG_SIZE[0]):
        for y in range(PIC_JPEG_SIZE[1]):
            px[x, y] = ((x * 3) % 256, (y * 5) % 256, ((x + y) * 2) % 256)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _build_pictures_pdf(dst) -> None:
    import fitz
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((70, 70), "Pictures and tables report", fontsize=14)
    pg.insert_text((70, 95), "This page has a photo, a drawn chart and a ruled table for conversion tests.", fontsize=10)
    pg.insert_image(fitz.Rect(70, 110, 310, 270), stream=picture_jpeg())          # 제목 없는 사진(원본 JPEG)
    pg.insert_text((70, 290), "The chart below is drawn with lines and has short labels.", fontsize=10)
    # 선으로 그린 막대 그래프 — 축 둘·막대 다섯·눈금 글 몇 자(그림 한 장이어야 한다)
    x0, y0, x1, y1 = 100.0, 310.0, 400.0, 470.0
    pg.draw_line(fitz.Point(x0, y1), fitz.Point(x1, y1))
    pg.draw_line(fitz.Point(x0, y0), fitz.Point(x0, y1))
    for k, h in enumerate((60, 120, 90, 140, 40)):
        bx = x0 + 20 + k * 55
        pg.draw_rect(fitz.Rect(bx, y1 - h, bx + 30, y1), color=(0, 0, 0), fill=(0.3, 0.5, 0.8))
        pg.insert_text((bx + 6, y1 + 12), "Q%d" % (k + 1), fontsize=8)
    pg.insert_text((x0 - 16, y0 + 10), "Zk", fontsize=8)
    pg.insert_text((70, 500), "Table 1. Measured values", fontsize=10)
    xs = [70.0, 230.0, 380.0, 520.0]
    ys = [510.0, 535.0, 560.0, 585.0]
    for yy in ys:
        pg.draw_line(fitz.Point(xs[0], yy), fitz.Point(xs[-1], yy))
    for xx in xs:
        pg.draw_line(fitz.Point(xx, ys[0]), fitz.Point(xx, ys[-1]))
    for r, cells in enumerate([("Item", "Method", "Value"), ("Density", "KS F 2353", "2.35"), ("Voids", "KS F 2364", "4.1")]):
        for c, tx in enumerate(cells):
            pg.insert_text((xs[c] + 6, ys[r] + 17), tx, fontsize=10)
    pg.insert_text((70, 620), "The values in the table were measured twice and averaged for the report.", fontsize=10)
    doc.save(str(dst))
    doc.close()


def pictures_pdf() -> str:
    """제목 없는 사진(원본 JPEG `picture_jpeg()`)·선 그림 막대 그래프·제목 붙은 줄 친 표가 든 1쪽 PDF — 변환의 그림·표 넣기(형식 변환 SOT §1.8)."""
    d = _ensure_dir()
    p = d / "sample_pictures.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_pictures_pdf(p)
    return str(p)


CHART_LABELS = ("Lane 5 (AC-10)", "Lane 7 (Polymer-Modified)", "Lane 10 (AC-20)", "Lane 12 (AC-20)")


def _bar_chart(pg, x0, y0, x1, y1, *, values_inside: bool) -> None:
    """격자선·틀·세로축 눈금(0~12)·묶음 막대·범례·축 제목이 있는 막대 그래프(형식 변환 SOT §1.8 261205-51).
    `values_inside` — 막대 위 값 글을 틀 안에 둔다(격자선 칸에 글이 들어가 pdfplumber 가 표로 잡는 꼴)."""
    import fitz
    pg.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0, 0, 0), width=0.8)
    for k in range(1, 6):
        yy = y1 - k * (y1 - y0) / 6
        pg.draw_line(fitz.Point(x0, yy), fitz.Point(x1, yy), color=(0.6, 0.6, 0.6), width=0.5)
    for k in range(7):
        yy = y1 - k * (y1 - y0) / 6
        pg.insert_text((x0 - 22, yy + 3), "%.1f" % (k * 2), fontsize=8)
    cols = [(0.15, 0.15, 0.15), (0.55, 0.55, 0.55), (0.85, 0.85, 0.85)]
    hs = [(0.35, 0.55, 0.25), (0.65, 0.45, 0.4), (0.3, 0.75, 0.6), (0.5, 0.3, 0.7)]
    gw = (x1 - x0) / 4
    for g, trio in enumerate(hs):
        gx = x0 + 14 + g * gw
        for b, h in enumerate(trio):
            bx = gx + b * 17
            top = y1 - h * (y1 - y0)
            pg.draw_rect(fitz.Rect(bx, top, bx + 15, y1), color=(0, 0, 0), fill=cols[b], width=0.5)
            if values_inside:
                pg.insert_text((bx, top - 3), "%.1f" % (h * 12), fontsize=6)
        pg.insert_text((gx - 6, y1 + 12), CHART_LABELS[g], fontsize=7)
    # 범례 — 틀 안 위쪽 두 줄, 줄마다 셋이 가로로(틀 너비 절반을 넘는 '긴 줄' 둘 — 글 상자 판정 FIG_TEXT_LINES 에 걸리던 꼴)
    names = ("7%, PG, Large, Cyl", "5%, PG, Large, Beam", "4%, PG, Large, Cyl",
             "7%, PG+6, Std, Beam", "5%, PG+6, Large, Cyl", "4%, PG+6, Std, Cyl")
    for b, name in enumerate(names):
        lx = x0 + 10 + (b % 3) * (x1 - x0 - 20) / 3
        ly = y0 + 12 + (b // 3) * 11
        pg.draw_rect(fitz.Rect(lx, ly - 7, lx + 8, ly + 1), color=(0, 0, 0), fill=cols[b % 3], width=0.5)
        pg.insert_text((lx + 12, ly), name, fontsize=7)
    pg.insert_text((x0 - 30, (y0 + y1) / 2 + 45), "Laboratory Rut Depth, mm", fontsize=8, rotate=90)


def _build_charts_pdf(dst) -> None:
    import fitz
    doc = fitz.open()
    pg = doc.new_page(width=612, height=792)
    pg.insert_text((60, 60), "Comparison of laboratory and field rutting", fontsize=13)
    pg.insert_text((60, 84), "The chart below compares rut depth of neat and modified binders for each lane.", fontsize=10)
    _bar_chart(pg, 130, 110, 540, 330, values_inside=False)
    pg.insert_text((60, 372), "Figure 15. Comparison of neat and polymer-modified binders.", fontsize=10)
    # 테두리 친 문단(번호 붙은 짧은 줄 넷) — 그림이 아니라 글로 남아야 한다(§1 글 상자, 261014-30)
    pg.draw_rect(fitz.Rect(60, 400, 552, 488), color=(0, 0, 0), width=0.8)
    for k, t in enumerate(("1 Prepare the specimens at the design air void content.",
                           "2 Condition the specimens at the test temperature.",
                           "3 Apply the wheel load for the required number of cycles.",
                           "4 Record the rut depth at the end of the test.")):
        pg.insert_text((72, 420 + k * 18), t, fontsize=10)
    pg.insert_text((60, 520), "The modified binder showed lower rut depth in most lanes of the test.", fontsize=10)
    # 등급 표 — 칸마다 같은 간격 숫자(-10 -16 …). 축 눈금처럼 보여도 칸 선이 숫자 사이를 지나 표다(§1.8 261205-51)
    pg.insert_text((60, 556), "Table 4. Low temperature grades", fontsize=10)
    gx = [60.0 + k * 80 for k in range(7)]
    gy = [566.0, 590.0, 614.0]
    for yy in gy:
        pg.draw_line(fitz.Point(gx[0], yy), fitz.Point(gx[-1], yy))
    for xx in gx:
        pg.draw_line(fitz.Point(xx, gy[0]), fitz.Point(xx, gy[-1]))
    for r, cells in enumerate([("Grade", "-10", "-16", "-22", "-28", "-34"), ("Stiffness", "300", "300", "300", "300", "300")]):
        for c, tx in enumerate(cells):
            pg.insert_text((gx[c] + 8, gy[r] + 16), tx, fontsize=10)
    pg = doc.new_page(width=612, height=792)
    pg.insert_text((60, 60), "Rut depth after loading", fontsize=13)
    _bar_chart(pg, 130, 90, 540, 310, values_inside=True)
    pg.insert_text((60, 352), "Figure 16. Rut depth with values on bars.", fontsize=10)
    pg.insert_text((60, 390), "Table 5. Rut depth summary", fontsize=10)
    xs = [60.0, 220.0, 380.0, 540.0]
    ys = [400.0, 424.0, 448.0, 472.0]
    for yy in ys:
        pg.draw_line(fitz.Point(xs[0], yy), fitz.Point(xs[-1], yy))
    for xx in xs:
        pg.draw_line(fitz.Point(xx, ys[0]), fitz.Point(xx, ys[-1]))
    for r, cells in enumerate([("Mix", "Rut Depth, mm", "Passes"), ("AC-10", "27.4", "4,000"), ("AC-20", "36.3", "10,000")]):
        for c, tx in enumerate(cells):
            pg.insert_text((xs[c] + 6, ys[r] + 16), tx, fontsize=10)
    pg.insert_text((60, 510), "The table lists the field rut depth and the number of passes for two mixes.", fontsize=10)
    # 3쪽: 흐름도 — 글 든 상자 다섯이 떨어져 화살표로 이어진다(상자 글 합이 150자를 넘어 글 상자로 빠지던 꼴, 261205-51)
    pg = doc.new_page(width=612, height=792)
    pg.insert_text((60, 60), "Testing plan overview", fontsize=13)
    boxes = [((230, 90, 390, 120), "Begin Phase Two Testing"),
             ((60, 160, 220, 210), "Sample type, hose diameter and test temperature"),
             ((230, 160, 390, 210), "Conduct factorial experiment with field mixes"),
             ((400, 160, 560, 210), "Ten mixes of known field performance in service"),
             ((230, 250, 390, 300), "Analyze results, compare lanes and draw conclusions")]
    for (x0, y0, x1, y1), t in boxes:
        pg.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0, 0, 0), width=0.8)
        pg.insert_textbox(fitz.Rect(x0 + 4, y0 + 4, x1 - 4, y1 - 2), t, fontsize=9, align=1)
    for a, b in (((310, 120), (310, 160)), ((220, 185), (230, 185)), ((400, 185), (390, 185)), ((310, 210), (310, 250))):
        pg.draw_line(fitz.Point(*a), fitz.Point(*b), color=(0, 0, 0), width=0.8)
    pg.insert_text((60, 330), "Figure 2. Phase Two testing plan.", fontsize=10)
    pg.insert_text((60, 360), "The plan was followed for all mixes in the second phase of the study.", fontsize=10)
    # 4쪽: 그림 틀이 그래프와 그림 제목 줄까지 두른 꼴 — 제목이 묶음 안이라 '제목 든 묶음' 으로 빠지던 꼴(261205-51)
    pg = doc.new_page(width=612, height=792)
    pg.insert_text((60, 60), "Rut depth by lane", fontsize=13)
    pg.draw_rect(fitz.Rect(70, 80, 560, 390), color=(0, 0, 0), width=0.8)
    _bar_chart(pg, 130, 100, 540, 330, values_inside=False)
    pg.insert_text((90, 378), "Figure 17. Rut depth by lane inside a figure frame.", fontsize=10)
    pg.insert_text((60, 420), "The framed figure above keeps its caption inside the frame line.", fontsize=10)
    # 5쪽: 쪽 틀(머리 줄·옆 탭까지 한 선 묶음) 안에 격자 칸 값 글 그래프(표로 잡히던 꼴)·본문·그림 제목 — 묶음으로는 못 잡는 꼴
    pg = doc.new_page(width=612, height=792)
    pg.draw_rect(fitz.Rect(30, 40, 575, 700), color=(0, 0, 0), width=0.8)
    pg.draw_rect(fitz.Rect(575, 120, 600, 220), color=(0, 0, 0), fill=(0.7, 0.7, 0.7), width=0.8)
    pg.insert_text((60, 70), "Rut depth with values in the grid", fontsize=13)
    pg.insert_text((60, 94), "The values are printed above each bar in the grid cells of the chart below.", fontsize=10)
    pg.insert_text((60, 110), "Each lane was tested with three binders at the same temperature and load.", fontsize=10)
    _bar_chart(pg, 130, 140, 540, 360, values_inside=True)
    pg.insert_text((60, 402), "Figure 18. Rut depth in a page frame.", fontsize=10)
    pg.insert_text((60, 430), "The chart is part of the page frame drawing and must still be one picture.", fontsize=10)
    doc.save(str(dst))
    doc.close()


REGIONS_HEADER = "Regions sample technical report"     # 쪽마다 되풀이되는 머리말(문서 인식 SOT §2)
REGIONS_BOX_WORDS = ("Viscosity", "Coefficients")      # 해설 상자 글 — 어느 길에서도 그림이 아니다(글로 남는다)


def _build_regions_pdf(dst) -> None:
    """문서 인식 SOT §7(261205-52) — 세 길이 같은 판정을 내는지 보는 세 쪽."""
    import fitz
    doc = fitz.open()
    for n in range(4):
        pg = doc.new_page(width=612, height=792)
        pg.insert_text((60, 40), REGIONS_HEADER, fontsize=9)
        pg.insert_text((290, 770), "- %d -" % (n + 1), fontsize=9)
        pg.insert_text((60, 80), "Section %d of the regions sample" % (n + 1), fontsize=13)
        pg.insert_text((60, 104), "This paragraph is ordinary body text that runs across the column of the page.", fontsize=10)
        if n == 0:
            # 제목 없는 그래프(축 눈금) — 텍스트 창이 놓치던 것
            _bar_chart(pg, 130, 130, 540, 330, values_inside=False)
            pg.insert_text((60, 380), "The chart above has no caption but its axis ticks show it is a chart.", fontsize=10)
            # 해설 상자 — 바탕을 칠하고 네 변을 그은 상자에 공식 풀이 짧은 줄 셋, 제목 없음(변환이 그림으로 넣던 것)
            pg.draw_rect(fitz.Rect(60, 410, 552, 500), color=None, fill=(0.92, 0.92, 0.92))
            for a, b in (((60, 410), (552, 410)), ((60, 500), (552, 500)), ((60, 410), (60, 500)), ((552, 410), (552, 500))):
                pg.draw_line(fitz.Point(*a), fitz.Point(*b), color=(0.5, 0.5, 0.5), width=0.6)
            for k, t in enumerate(("where,", "Z = Viscosity (cSt) + 0.7", "A, B = Coefficients from two temperatures")):
                pg.insert_text((80, 432 + k * 22), t, fontsize=10)
        elif n == 1:
            _bar_chart(pg, 130, 130, 540, 350, values_inside=True)
            pg.insert_text((60, 392), "Figure 5. Rut depth with values on bars.", fontsize=10)
            pg.insert_text((60, 430), "Table 1. Mix summary", fontsize=10)
            xs = [60.0, 220.0, 380.0, 540.0]
            ys = [440.0, 464.0, 488.0, 512.0]
            for yy in ys:
                pg.draw_line(fitz.Point(xs[0], yy), fitz.Point(xs[-1], yy))
            for xx in xs:
                pg.draw_line(fitz.Point(xx, ys[0]), fitz.Point(xx, ys[-1]))
            for r, cells in enumerate([("Mix", "Binder", "Passes"), ("AC-10", "PG 64-22", "4,000"), ("AC-20", "PG 70-22", "10,000")]):
                for c, tx in enumerate(cells):
                    pg.insert_text((xs[c] + 6, ys[r] + 16), tx, fontsize=10)
        elif n == 3:
            # 이름표 붙은 선 그림 — 제목이 '< … >' 꼴(그림 제목으로 못 읽음)·축 눈금 없음. 틀 밖 그림 획으로 그림(문서 인식 SOT §5.2 ③)
            pg.draw_line(fitz.Point(150, 340), fitz.Point(150, 140), color=(0, 0, 0), width=0.8)
            pg.draw_line(fitz.Point(150, 340), fitz.Point(470, 340), color=(0, 0, 0), width=0.8)
            pg.draw_bezier(fitz.Point(150, 340), fitz.Point(200, 220), fitz.Point(300, 170), fitz.Point(450, 150), color=(0, 0, 0), width=0.8)
            pg.draw_bezier(fitz.Point(380, 160), fitz.Point(390, 230), fitz.Point(360, 280), fitz.Point(320, 300), color=(0, 0, 0), width=1.4)
            pg.draw_bezier(fitz.Point(320, 300), fitz.Point(330, 240), fitz.Point(350, 200), fitz.Point(380, 160), color=(0, 0, 0), width=1.4)
            for a, b in (((300, 300), (420, 140)), ((210, 200), (235, 225)), ((375, 175), (380, 160)), ((325, 285), (320, 300))):
                pg.draw_line(fitz.Point(*a), fitz.Point(*b), color=(0, 0, 0), width=0.6)
            for (x, y), t in (((160, 195), "initial loading"), ((395, 240), "unloading"), ((262, 262), "reloading"), ((420, 365), "Axial Strain")):
                pg.insert_text((x, y), t, fontsize=9)
            pg.insert_text((210, 400), "< Loading and unloading cycle >", fontsize=10)
        else:
            boxes = [((230, 130, 390, 160), "Collect field cores"),
                     ((60, 200, 220, 250), "Measure air voids and thickness of each core"),
                     ((230, 200, 390, 250), "Run wheel tracking on the laboratory specimens"),
                     ((400, 200, 560, 250), "Compare with the rut depth measured in the field"),
                     ((230, 290, 390, 340), "Report the correlation for every lane")]
            for (x0, y0, x1, y1), t in boxes:
                pg.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0, 0, 0), width=0.8)
                pg.insert_textbox(fitz.Rect(x0 + 4, y0 + 4, x1 - 4, y1 - 2), t, fontsize=9, align=1)
            for a, b in (((310, 160), (310, 200)), ((220, 225), (230, 225)), ((400, 225), (390, 225)), ((310, 250), (310, 290))):
                pg.draw_line(fitz.Point(*a), fitz.Point(*b), color=(0, 0, 0), width=0.8)
            pg.insert_text((60, 370), "Figure 6. Field validation plan.", fontsize=10)
        pg.insert_text((60, 600), "Closing body text for the page keeps the reading order simple and short.", fontsize=10)
    doc.save(str(dst))
    doc.close()


def regions_pdf() -> str:
    """네 쪽 — 되풀이 머리말·꼬리말, 1쪽 제목 없는 그래프·해설 상자, 2쪽 표로 잡히는 그래프·진짜 표, 3쪽 제목 붙은 흐름도,
    4쪽 '< … >' 제목의 이름표 붙은 선 그림(문서 인식 SOT §7)."""
    d = _ensure_dir()
    p = d / "sample_regions4.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_regions_pdf(p)
    return str(p)


def charts_pdf() -> str:
    """막대 그래프 두 쪽 — 1쪽: 눈금·범례·축 제목·긴 이름표(글 상자 걸러내기에 걸리던 꼴)·테두리 친 문단,
    2쪽: 막대 위 값 글이 격자 칸에 든 그래프(pdfplumber 가 표로 잡는 꼴)·진짜 표, 3쪽: 흐름도, 4쪽: 제목 줄까지 두른 그림 틀,
    5쪽: 쪽 틀 안의 격자 칸 값 글 그래프(형식 변환 SOT §1.8 261205-51)."""
    d = _ensure_dir()
    p = d / "sample_charts.pdf"
    if not p.exists() or p.stat().st_size == 0:
        _build_charts_pdf(p)
    return str(p)


def toc_entries():
    """`text_pdf()` 에 심은 TOC(레벨, 제목, 1-based 페이지) 사본."""
    return list(_TOC)


def wait_main_open(mw=None, timeout: float = 10.0) -> bool:
    """261108-22(응답성 SOT §4.9): 처음 보는 PDF 의 본문 열기는 배경에서 데운 뒤 일어난다 — 끝날 때까지 이벤트를 돌린다.
    `open_pdf`·`_load_main` 바로 뒤에 본문을 보는 검사가 부른다(실제 길 그대로, 기다리기만). 다 열렸으면 True.
    261201-27: `mw` 를 주지 않으면 떠 있는 메인 창 모두를 기다린다(검사 작성 SOT §14.7.2 의 28)."""
    import time
    from PyQt6.QtWidgets import QApplication

    def _wins():
        if mw is not None:
            return [mw]
        return [w for w in QApplication.topLevelWidgets() if callable(getattr(w, "_main_opening", None))]

    def _busy():
        for w in _wins():
            try:
                if w._main_opening():
                    return True
            except RuntimeError:                      # 지워진 창
                pass
        return False
    t0 = time.perf_counter()
    while _busy() and time.perf_counter() - t0 < timeout:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    return not _busy()


def wait_thumbs(pt, timeout: float = 10.0) -> bool:
    """261115-16(응답성 SOT §4.4): 쪽 썸네일 그림은 배경(`ThumbRenderer`)이 그린다 — `_render_visible()` 뒤 아이콘을 볼 검사는 이것으로 기다린다."""
    import time
    from PyQt6.QtWidgets import QApplication
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        QApplication.processEvents()
        if not getattr(pt, "thumbs_busy", lambda: False)():
            QApplication.processEvents()
            return True
        time.sleep(0.01)
    return False

def autotag_off(mw=None) -> None:
    """261114-19(검사 작성 SOT §14.7.2): 자동 태그와 상관없는 검사에서 PDF 자동 태그를 끈다 — 기본 켬(261113-10)이라
    폴더를 열면 배경 계산이 목록 글(`·#태그` 꼬리)·첫 실행 요약 창을 바꿔 검사가 흔들린다.
    `mw` 를 주면 그 창의 설정을, 없으면 시험 모드 설정 폴더의 settings.json 을(MainWindow 를 만들기 **전에**) 고친다.
    `auto_tag_on_migrated` 도 True — 꺼 둔 설정을 한 번 켜는 옮기기(태그 SOT §3.5)가 다시 켜지 않게."""
    vals = {"auto_tag_enabled": False, "auto_tag_on_migrated": True, "autotag_summary_shown": True}
    if mw is not None:
        mw._prefs.update(vals)
        return
    import json
    from viewer.settings_store import settings_path
    p = Path(settings_path("settings.json"))
    assert "qttest" in str(p).lower(), "시험 모드(QStandardPaths.setTestModeEnabled)에서만 — 실제 설정 폴더를 쓰지 않는다: %s" % p
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:
        d = {}
    prefs = dict(d.get("preferences") or {})              # 앱은 settings.json 의 "preferences" 를 읽는다
    prefs.update(vals)
    d["preferences"] = prefs
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


CHK_PREFIX = "polypdf_chk_"          # scripts/check_boot.py 와 같은 값 — 전체 검사 실행기가 이 이름의 폴더를 지운다


def app_name(tag: str) -> str:
    """261201-8(검사 작성 SOT §14.7.2 의 3): 이 검사만 쓰는 Qt 시험 모드 설정 폴더 — `MainWindow`·`settings_store` **전에** 부른다.
    이름을 정하지 않으면 직접 돌린 검사들이 모두 `qttest/python` 하나를 나눠 써, 앞 검사가 남긴 즐겨찾기·설정이 다음 검사를
    멈추게 했다(낡은 즐겨찾기로 모달 멈춤, 1226354). 전체 검사(`check_boot.py`)가 이미 `polypdf_chk_…` 이름을 정했으면 그대로 둔다 —
    실행기가 끝나고 그 폴더를 지우게."""
    from PyQt6.QtCore import QCoreApplication, QStandardPaths
    QStandardPaths.setTestModeEnabled(True)
    cur = QCoreApplication.applicationName()
    if cur.startswith(CHK_PREFIX):
        return cur
    name = "polypdf_%s_%d" % (tag, os.getpid())
    QCoreApplication.setApplicationName(name)
    # pid 를 다시 받으면 죽은 실행이 남긴 같은 이름 폴더를 읽는다(옛 서명 ID·설정 — test_security_sign_drafts X1·U4) — 비우고 시작
    import shutil
    d = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    if d and "qttest" in d.lower() and os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    return name


def merge_job_args(job, title, *args, **kw) -> dict:
    """261207-41(검사 작성 SOT §14.7.2): 가짜 `_run_merge_job` 은 받은 인자를 이것으로 **실제** `MainWindow._run_merge_job` 서명에 묶는다.
    실제에 없는 인자면 여기서 TypeError, 실제에 인자가 늘면 가짜는 손대지 않아도 받는다 — 종전 가짜는 서명을 손으로 베껴
    `lower=`·`reads=`(261207-22·-25)가 늘자 전체 검사에서야 깨졌다. 돌려주는 값은 실제 기본값까지 채운 인자 dict."""
    import inspect
    from viewer.app import MainWindow
    b = inspect.signature(MainWindow._run_merge_job).bind(None, job, title, *args, **kw)
    b.apply_defaults()
    return dict(b.arguments)


def tts_sapi_only() -> None:
    """261201-8(검사 작성 SOT §14.7.2 의 27): 읽기 엔진을 SAPI 로 고정 — 개발 폴더에 자연 음성 모델(`voices\\`)이 있으면
    엔진 'auto' 가 자연 음성을 골라 가짜 SAPI 를 쓰는 검사가 흔들린다. 종전 `tts_engine._ready = False` 는 `invalidate()` 한 번에
    풀렸다 — 함수를 바꿔 끼워 이 프로세스 끝까지 SAPI. 엔진 고르기 자체를 보는 검사(`test_tts_neural`·`test_tts_voice_menu`)는 쓰지 않는다."""
    from viewer.study import tts_engine
    tts_engine.neural_ready = lambda: False


def drop_profile(prof: str, procs=(), timeout: float = 15.0) -> bool:
    """261201-8(검사 작성 SOT §14.7.2 의 3): 자식 앱을 시험 프로필(`POLYPDF_PROFILE=<prof>`)로 띄운 검사가 끝에 그 설정 폴더
    `%APPDATA%\\LocalTools\\<APP_ID>-<prof>` 를 지운다 — 띄운 프로세스(자손까지)를 먼저 끝낸다. 앱이 `crash.log` 를 끝까지 쥐므로
    지워질 때까지 되풀이한다(검사 작성 SOT §14.7.3). `prof` 는 비지 않은 영숫자·`-`·`_` 만 — 사용자 실제 폴더(`<APP_ID>`)는 닿지 않는다."""
    import re
    import shutil
    import subprocess
    import time
    if not prof or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", prof):
        raise ValueError("시험 프로필 이름이 아니다: %r" % prof)
    for p in procs:
        try:
            if p.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=15)
                p.wait(5)
        except Exception:
            pass
    from viewer.branding import APP_ID
    d = Path(os.environ["APPDATA"]) / "LocalTools" / (APP_ID + "-" + prof)
    end = time.monotonic() + timeout
    while d.exists() and time.monotonic() < end:
        shutil.rmtree(d, ignore_errors=True)
        if d.exists():
            time.sleep(0.25)
    return not d.exists()


if __name__ == "__main__":                                 # 수동 점검용
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    import fitz
    from viewer.workers import _pdf_is_scanned
    for fn in (text_pdf, scanned_pdf):
        path = fn()
        doc = fitz.open(path)
        print(f"{fn.__name__:14} {doc.page_count:3}쪽  TOC {len(doc.get_toc()):2}개  "
              f"1쪽텍스트 {len((doc[0].get_text() or '').strip()):4}자  "
              f"is_scanned={_pdf_is_scanned(path)}")
        doc.close()
    print("경로:", _DIR)
