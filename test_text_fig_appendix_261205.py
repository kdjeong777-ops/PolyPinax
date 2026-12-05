"""261205-35 — 부록 번호 그림 제목(`Figure A-1`)·두 단 사이 OCR 줄 자리(텍스트 창 SOT §3.3.2·§3.1.3).

표본 PDF 는 검사가 만든다(업무 PDF 를 쓰지 않는다 — CLAUDE.md §3).
 1쪽  2단 본문 + 아래 가운데 이미지 그림(글자층 글 없음 — 치수가 그림 안에 그려진 꼴) + 'Figure A-1. …' 제목(사용자 보고 꼴)
 2쪽  같은 꼴, 제목 'Table B.2 …' 위 + 가로줄 셋(booktabs) — 부록 번호 표 제목
 3쪽  'TABLE A-5 …' 제목 + 바깥 테두리 + 머리 아래 가로줄 하나, 안쪽 선 없음, 3열 6행 + 표 아래 각주 두 줄(261205-36 사용자 보고 꼴)

A 1쪽 omit_all: `[그림]` 한 줄이 있고 그 자리는 왼쪽 단 본문 뒤, 'Figure A-1.' 제목·본문 줄은 남음
B 제목 줄 판정: 'Figure A-1.'·'Fig. B.3'·'그림 A-2'·'Table B.2' 는 제목, 'Figure A shows'·'그림 A-1에서' 는 아님
C 2쪽 omit_all: 'Table B.2' 아래 가로줄 표가 `[표 …]` 한 줄(표 안 줄 빠짐)
E 3쪽 omit_all: 표 안 줄이 빠지고 `[표 3열 × …]` 한 줄, 제목·각주 두 줄은 표 밖 본문으로 남음 · lines: 칸 줄이 kind=table
D 글자층 + OCR 합치기: 두 단 사이 틈에 놓인 OCR 줄(그림 속 치수 글)이 쪽 맨 앞이 아니라 바로 위 줄 뒤에,
  그 뒤 '표·그림 생략' 의 `[그림]` 도 쪽 첫 줄 앞이 아니다
"""
import os
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz  # noqa: E402

fails = []


def check(name, ok, extra=""):
    print(("통과 " if ok else "실패 ") + name + (("  — " + str(extra)) if (extra and not ok) else ""))
    if not ok:
        fails.append(name)


BODY = ("The specimens were compacted to the target air voids and tested in the wheel tracking device under water "
        "at the selected temperature until the rut depth reached the limit value.")


def make_pdf(path):
    d = fitz.open()
    font = "helv"
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 30), False)
    pix.clear_with(230)
    img = pix.tobytes("png")

    def two_cols(p):
        for i in range(10):
            p.insert_text((54, 80 + i * 14), BODY[:52], fontsize=9, fontname=font)
            p.insert_text((312, 80 + i * 14), BODY[52:104], fontsize=9, fontname=font)

    # 1쪽 — 2단 본문 + 이미지 그림 + 부록 번호 제목
    p = d.new_page(width=612, height=792)
    two_cols(p)
    p.insert_image(fitz.Rect(146, 300, 460, 520), stream=img)
    p.insert_text((146, 538), "Figure A-1. Top view of the specimen configuration for the test device.",
                  fontsize=9, fontname=font)

    # 2쪽 — 2단 본문 + 'Table B.2' 제목 + 가로줄 셋
    p = d.new_page(width=612, height=792)
    two_cols(p)
    p.insert_text((140, 300), "Table B.2  Mixture properties of the field cores", fontsize=10, fontname=font)
    for y in (310, 328, 410):
        p.draw_line((120, y), (490, y), color=(0, 0, 0), width=0.8)
    for x, h in zip((128, 300, 420), ("Parameter", "Core A", "Core B")):
        p.insert_text((x, 322), h, fontsize=9, fontname=font)
    for i, (a, b, c) in enumerate((("Air voids", "6.1", "6.8"), ("Rut depth", "4.2", "5.0"), ("Density", "2.31", "2.28"))):
        for x, s in zip((128, 300, 420), (a, b, c)):
            p.insert_text((x, 346 + i * 18), s, fontsize=9, fontname=font)

    # 3쪽 — TABLE A-5: 바깥 테두리 + 머리 아래 가로줄 하나, 안쪽 선 없음 + 각주(261205-36)
    p = d.new_page(width=612, height=792)
    p.insert_text((121, 78), "TABLE A-5  Factors and levels used in ruggedness study (24)", fontsize=9, fontname=font)
    p.draw_rect(fitz.Rect(121, 84, 496, 181), color=(0, 0, 0), width=0.8)
    p.draw_line((121, 100), (496, 100), color=(0, 0, 0), width=0.6)
    xs = (128, 300, 410)
    for x, h in zip(xs, ("Factors", "Low Level Target", "High-Level Target")):
        p.insert_text((x, 95), h, fontsize=9, fontname=font)
    data = (("Air Void Content", "6 +/- 0.5 %", "8 +/- 0.5 %"), ("Hose Pressure", "690 kPa", "720 kPa"),
            ("Wheel Load", "433 N", "467 N"), ("Test Temperature", "62 C", "66 C"),
            ("Specimen Preheat Time", "6 h", "24 h"), ("Specimen Type", "AVC beams", "SGC cylinders"))
    for i, row in enumerate(data):
        for x, c in zip(xs, row):
            p.insert_text((x, 114 + i * 13), c, fontsize=9, fontname=font)
    p.insert_text((122, 192), "1 AVC beams: beams compacted in the vibratory compactor.", fontsize=8, fontname=font)
    p.insert_text((122, 202), "2 SGC cylinders: cylinders compacted in the gyratory compactor.", fontsize=8, fontname=font)
    for i in range(6):
        p.insert_text((60, 240 + i * 14), BODY[:60], fontsize=9, fontname=font)
    d.save(path)
    d.close()


def texts(rows):
    return [str(r.get("text", "")) for r in rows]


def main():
    from viewer import text_extract2 as tx
    from viewer import text_regions as tr
    tmp = tempfile.mkdtemp(prefix="tf261205_")
    path = os.path.join(tmp, "fa.pdf")
    make_pdf(path)
    doc = fitz.open(path)

    # A — 글자층만(OCR 없음)
    om = tx.page_lines(doc, path, 0, tables="omit_all", join_lines=False)
    t = texts(om)
    check("A 1쪽 omit_all — [그림] 한 줄", t.count("[그림]") == 1, t)
    check("A 'Figure A-1.' 제목 줄 남음", any(s.startswith("Figure A-1.") for s in t), t)
    check("A 본문 줄 남음(양쪽 단)", sum(1 for s in t if s.startswith(BODY[:20])) >= 1 and any(BODY[52:70] in s for s in t), t)
    if "[그림]" in t:
        k = t.index("[그림]")
        left = [i for i, r in enumerate(om) if r.get("rect") and r["rect"][0] < 100 and r["rect"][1] < 250]
        check("A [그림] 은 왼쪽 단 본문 뒤", bool(left) and k > max(left), (k, left))

    # B — 제목 줄 판정
    for s, want in (("Figure A-1. Top view", True), ("Fig. B.3 Gradation", True), ("그림 A-2 시편 배치", True),
                    ("Figure 6. Flow chart", True), ("Figure A shows the layout", False), ("그림 A-1에서 보듯이", False)):
        check("B 그림 제목 '%s' → %s" % (s, want), tr.has_caption([{"text": s}], "figure") is want)
    check("B 표 제목 'Table B.2 …' → True", tr.has_caption([{"text": "Table B.2  Mixture properties"}], "table") is True)

    # C — 부록 번호 표 제목 + 가로줄만
    om2 = tx.page_lines(doc, path, 1, tables="omit_all", join_lines=False)
    t2 = texts(om2)
    check("C 2쪽 — 표 안 줄이 빠짐", not any("Rut depth" in s or "2.31" in s for s in t2), t2)
    check("C 2쪽 — [표 …] 한 줄", sum(1 for s in t2 if s.startswith("[표")) == 1, t2)
    check("C 2쪽 — 'Table B.2' 제목 남음", any(s.startswith("Table B.2") for s in t2), t2)

    # E — TABLE A-5(바깥 테두리 + 머리 아래 선 하나)
    om4 = tx.page_lines(doc, path, 2, tables="omit_all", join_lines=False)
    t4 = texts(om4)
    check("E 3쪽 — 표 안 줄이 빠짐", not any("Hose Pressure" in s or "Preheat" in s for s in t4), t4)
    check("E 3쪽 — [표 3열 × …] 한 줄", sum(1 for s in t4 if s.startswith("[표 3열")) == 1, t4)
    check("E 3쪽 — 제목·각주 두 줄 남음", any(s.startswith("TABLE A-5") for s in t4)
          and any(s.startswith("1 AVC beams:") for s in t4) and any(s.startswith("2 SGC cylinders:") for s in t4), t4)
    ln4 = tx.page_lines(doc, path, 2, tables="lines", join_lines=False)
    check("E 3쪽 lines — 칸 줄이 kind=table, 각주는 아님",
          any(r.get("kind") == "table" and "Preheat" in str(r.get("text")) for r in ln4)
          and not any(r.get("kind") == "table" and "AVC beams:" in str(r.get("text")) for r in ln4),
          [(r.get("kind"), r.get("text")) for r in ln4][:12])

    # D — 글자층 + OCR 합치기: 두 단 사이 틈(294~312)에 놓인 그림 속 치수 글
    base = tx.page_lines(doc, path, 0, tables="lines", join_lines=False)
    ocr = [{"text": "363", "rect": (297.0, 480.0, 309.0, 487.0), "style": "body"},
           {"text": "287.5 150", "rect": (160.0, 400.0, 250.0, 408.0), "style": "body"}]
    merged = tx.merge_layer_and_ocr(base, ocr)
    mt = texts(merged)
    check("D 틈의 OCR 줄이 쪽 맨 앞이 아님", mt and mt[0] != "363", mt[:3])
    if "363" in mt:
        k = mt.index("363")
        above = [i for i, r in enumerate(merged) if r.get("kind") != "ocr" and r.get("rect") and r["rect"][1] <= 480]
        check("D 틈의 OCR 줄은 바로 위 줄들 뒤", bool(above) and k > max(above), (k, above))
    om3 = tx._omit_regions(doc.load_page(0), path, 0, merged)
    t3 = texts(om3)
    check("D 합친 뒤 생략 — [그림] 이 쪽 첫 줄이 아님", t3.count("[그림]") == 1 and t3[0] != "[그림]", t3[:3])
    check("D 합친 뒤 생략 — 그림 속 치수 글이 빠짐", "363" not in t3 and "287.5 150" not in t3, t3)

    doc.close()
    print("실패 %d" % len(fails) if fails else "ALL PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
