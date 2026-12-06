# -*- coding: utf-8 -*-
"""261205-53(형식 변환 SOT §2.6.2): 문서 번역은 원문 모양으로 흐르게 — 쪽 크기·여백·단·글자·번역한 머리말, 장에서만 새 쪽.

사용자 지시(2026-12-05): "'원본 모양 위에 번역 덧입히기'를 해. 2단이면 2단을 적용해. 본문에 머리말과 꼬리말을 별도로 적용해.
문서는 그림과 표 사이로 원문을 흘러가듯이 배치하여, 원문과 차이가 있을 수 있되, 원문과 최대한 비슷하게 보이게 해. 사이의 빈칸은
별로 없게 하되, 장이 바뀌는 등에는 새로운 페이지로 시작하는 등으로 이를 모아서 처리할 수 있음. 문서 편집에 대해 조사하여 이를 감안하여 적용"

표본 PDF(검사가 만든다): 560×760 pt 6쪽, 쪽마다 머리말 'Journal of Layout Tests'·꼬리말 쪽 번호, 2단 본문(9 pt),
1쪽 전폭 제목, 책갈피 1단계 'Introduction'(1쪽)·'Methods'(4쪽 — 그 쪽 첫 줄), 2쪽에 JFIF 머리 없는 JPEG 사진.
실제 `convert.run`(배경 스레드, 내부 엔진은 대역)으로:

A Word — 쪽 크기 = 원문(560×760), 여백 = 원문 본문 자리
B Word — 2단 구역이 있다(단 사이 = 원문 단 사이), 전폭 제목은 1단
C Word — 머리글 = 번역한 머리말, 바닥글 = 쪽 번호 필드(PAGE)
D Word — 원문 쪽마다 쪽 나눔 없음, 장('Methods') 앞에만 '다음 쪽' 구역 하나
E Word — 본문 글자 크기 = 원문(9 pt, 종전 11 pt), 'Methods' 는 제목 1
F Word — JFIF 머리 없는 JPEG 사진도 들어간다(종전 python-docx 가 몰라 번역 전체가 실패)
G HWPX — 쪽 크기 = 원문, 2단 단 정의가 문단 맨 앞, 쪽 나눔은 장 앞 하나, 머리말에 번역한 글, 쪽 번호 매기기
수정 전 코드로 실패.
"""
import os, sys, tempfile, shutil, threading, zipfile, re
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_trlayout_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "번역 모양", echo=False)

fails = []
W_PT, H_PT = 560, 760


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def in_thread(fn):
    box = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as e:          # noqa: BLE001
            box["e"] = e
    th = threading.Thread(target=run)
    th.start()
    while th.is_alive():
        app.processEvents()
        th.join(0.02)
    if "e" in box:
        raise box["e"]
    return box.get("v")


def bare_jpeg() -> bytes:
    """JFIF(APP0) 머리를 뺀 JPEG — SOI 바로 뒤가 DQT(PDF 안 사진에 흔한 꼴)."""
    import fitz
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 160, 100), False)
    pix.clear_with(150)
    data = pix.tobytes("jpeg")
    assert data[:2] == b"\xff\xd8"
    k = 2
    while data[k] == 0xFF and data[k + 1] in (0xE0, 0xE1):
        k += 2 + int.from_bytes(data[k + 2:k + 4], "big")
    out = data[:2] + data[k:]
    assert out[2:4] == b"\xff\xdb", out[:6]
    return out


WORDS = ("asphalt binder mixture rutting test sample wheel load pressure temperature specimen field laboratory "
         "performance analysis result value depth cycle air void content gradation aggregate").split()


def sentence(seed: int, n: int = 7) -> str:
    return " ".join(WORDS[(seed * 7 + k * 3) % len(WORDS)] for k in range(n)).capitalize()


def make_pdf(dst):
    import fitz
    doc = fitz.open()
    jpg = bare_jpeg()
    for k in range(6):
        pg = doc.new_page(width=W_PT, height=H_PT)
        pg.insert_text((60, 40), "Journal of Layout Tests", fontsize=8, fontname="tiro")
        pg.insert_text((W_PT / 2 - 3, 735), str(k + 1), fontsize=8, fontname="tiro")
        y0 = 80
        if k == 0:
            pg.insert_text((60, 80), "Introduction to the accelerated rutting evaluation of asphalt mixtures",
                           fontsize=14, fontname="hebo")
            y0 = 120
        if k == 3:
            pg.insert_text((60, 80), "Methods", fontsize=14, fontname="hebo")
            y0 = 110
        bottom = 700
        if k == 1:
            pg.insert_image(fitz.Rect(60, 80, 260, 205), stream=jpg)
        for col, x in enumerate((60.0, 300.0)):
            y = 220.0 if (k == 1 and col == 0) else y0
            n = 0
            while y < bottom:
                pg.insert_text((x, y), sentence(k * 100 + col * 50 + n) + ".", fontsize=9, fontname="tiro")
                y += 11.5
                n += 1
                if n % 6 == 0:
                    y += 6
    doc.set_toc([[1, "Introduction", 1], [1, "Methods", 4]])
    doc.save(str(dst))
    doc.close()


class FakeEngine:
    def __init__(self, *a, **k):
        self.remember = False
        self.memory = None

    def translate_text(self, text, pair, terms=()):
        return "[KO] " + text

    def unload(self):
        pass


root = Path(tempfile.mkdtemp(prefix="polypdf_trlayout_"))
try:
    from viewer import convert
    from viewer.study import offline_mt as mt
    src = root / "Layout.pdf"
    make_pdf(src)
    real = mt.Engine
    mt.Engine = FakeEngine
    try:
        out_d = in_thread(lambda: convert.run(str(src), "tr_docx", None, translate={"engine": "internal", "remember": False}))
        out_h = in_thread(lambda: convert.run(str(src), "tr_hwpx", None, translate={"engine": "internal", "remember": False}))
    finally:
        mt.Engine = real

    # ── Word ──
    from docx import Document
    from docx.oxml.ns import qn
    D = Document(str(out_d))
    s0 = D.sections[0]
    chk(abs(s0.page_width.pt - W_PT) < 1 and abs(s0.page_height.pt - H_PT) < 1, "A 쪽 크기 = 원문 560×760",
        str((s0.page_width.pt, s0.page_height.pt)))
    chk(50 <= s0.left_margin.pt <= 70, "A 왼쪽 여백 = 원문 본문 왼쪽 끝(60)", str(s0.left_margin.pt))
    cols = [(s._sectPr.find(qn("w:cols")).get(qn("w:num")) if s._sectPr.find(qn("w:cols")) is not None else "1")
            for s in D.sections]
    chk("2" in cols, "B 2단 구역이 있다", str(cols))
    gaps = [int(s._sectPr.find(qn("w:cols")).get(qn("w:space")) or 0) / 20 for s in D.sections
            if s._sectPr.find(qn("w:cols")) is not None and s._sectPr.find(qn("w:cols")).get(qn("w:num")) == "2"]
    chk(gaps and all(5 <= g <= 60 for g in gaps), "B 단 사이 = 원문 단 사이", str(gaps))
    first_title = next((p for p in D.paragraphs if "Introduction to the accelerated" in p.text), None)
    chk(first_title is not None and cols[0] == "1", "B 1쪽 전폭 제목은 1단 구역", str(cols[:2]))
    head = " ".join(p.text for p in s0.header.paragraphs)
    foot_xml = "".join(p._p.xml for p in s0.footer.paragraphs)
    chk("[KO] Journal of Layout Tests" in head, "C 머리글 = 번역한 머리말", head)
    chk("PAGE" in foot_xml, "C 바닥글 = 쪽 번호 필드", foot_xml[:200])
    body_xml = D.element.body.xml
    chk('w:type="page"' not in body_xml, "D 원문 쪽마다 쪽 나눔 없음", str(body_xml.count('w:type="page"')))
    starts = [str(s.start_type) for s in D.sections[1:]]
    chk(sum("NEW_PAGE" in t for t in starts) == 1, "D 장('Methods') 앞에만 '다음 쪽' 구역 하나", str(starts))
    sizes = [r.font.size.pt for p in D.paragraphs if p.text.startswith("[KO] ") and p.style.name == "Normal"
             for r in p.runs[:1] if r.font.size]
    chk(sizes and max(set(sizes), key=sizes.count) == 9.0, "E 본문 글자 크기 = 원문 9 pt", str(sorted(set(sizes))))
    meth = [p for p in D.paragraphs if p.text == "[KO] Methods"]
    chk(meth and meth[0].style.name == "Heading 1", "E 'Methods' 는 제목 1(책갈피 1단계)",
        str([p.style.name for p in meth]))
    chk(len(D.inline_shapes) >= 1, "F JFIF 머리 없는 JPEG 사진도 들어간다", str(len(D.inline_shapes)))

    # ── HWPX ──
    with zipfile.ZipFile(str(out_h)) as z:
        sec = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("Contents/section"))
    m = re.search(r'<hp:pagePr [^>]*width="(\d+)" height="(\d+)"', sec)
    chk(m and abs(int(m.group(1)) - W_PT * 100) < 100 and abs(int(m.group(2)) - H_PT * 100) < 100,
        "G HWPX 쪽 크기 = 원문", str(m.groups() if m else None))
    two = [mm.start() for mm in re.finditer(r'colCount="2"', sec)]
    first_ok = True
    for at in two:
        p0 = sec.rfind("<hp:p ", 0, at)
        if sec.find("<hp:t>", p0, at) != -1:
            first_ok = False
    chk(two and first_ok, "G HWPX 2단 단 정의가 문단 맨 앞(글 앞)", str(len(two)))
    chk(sec.count('pageBreak="1"') == 1, "G HWPX 쪽 나눔은 장 앞 하나", str(sec.count('pageBreak="1"')))
    chk("[KO] Journal of Layout Tests" in sec, "G HWPX 머리말에 번역한 글")
    chk("pageNum" in sec, "G HWPX 쪽 번호 매기기")
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
if fails:
    print("=== FAILURE (%d) ===" % len(fails))
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("=== ALL PASS ===")
sys.stdout.flush(); os._exit(0)
