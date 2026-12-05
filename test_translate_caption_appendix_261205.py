"""261205-38 — 번역·요약 길의 그림·표 캡션 번호를 텍스트 창 판정 하나로(부록 번호 `Figure A-1`·`TABLE A-5`).

PDF 번역·요약 SOT §5 '캡션 번호 판정'·§9.0, 텍스트 창 SOT §3.3.2 '번호 꼴은 한 곳'.
표본 PDF 는 검사가 만든다(업무 PDF 를 쓰지 않는다 — CLAUDE.md §3).
 1쪽  본문 + 이미지 그림 + 'Figure 1. …'
 2쪽  본문 + 이미지 그림 + 'Figure A-1. …'(부록 번호) + 참조 문장 'Figure A shows …'
 3쪽  'TABLE A-5  …'(대문자 라벨·부록 번호) + 3열 표 · 'Table B.2: …' + 3열 표 · 참조 문장 'Table 2 shows …'

A pdf_assets.extract_assets_report(실제 추출): 그림 '1'·'A-1', 표 'A-5'·'B.2' 가 자산(글자 번호·숫자 먼저 차례), 누락 없음,
  참조 문장은 자산 아님, regions_by_page 가 부록 캡션 자리를 본문에서 뺌
B export_translation.build_docx(실제 Word 만들기): '그림 A-1.'·'표 A-5.' 캡션이 본문에서 처음 언급한 단락 바로 뒤에 한 번만
  ('기타 그림·표' 아님, 'A-12' 언급에 붙지 않음), 영문 캡션만 있으면 라벨을 떼고 한 번만
C 공용 판정: text_regions.caption_at · text_extract2._is_caption · offline_mt.caption_head 가 부록 번호를 제목으로,
  'Figure A shows'·'그림 A-1에서'·'Table Inputs' 는 아님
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


BODY = "The specimens were compacted to the target air voids and tested in the wheel tracking device."


def make_pdf(path):
    d = fitz.open()
    font = "helv"
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 30), False)
    pix.clear_with(200)
    img = pix.tobytes("png")

    def body(p, y0):
        for i in range(4):
            p.insert_text((72, y0 + i * 14), BODY, fontsize=10, fontname=font)

    p = d.new_page(width=612, height=792)
    body(p, 80)
    p.insert_image(fitz.Rect(150, 200, 460, 400), stream=img)
    p.insert_text((150, 420), "Figure 1. Overall layout of the wheel tracking device.", fontsize=10, fontname=font)
    body(p, 480)

    p = d.new_page(width=612, height=792)
    body(p, 80)
    p.insert_image(fitz.Rect(150, 200, 460, 400), stream=img)
    p.insert_text((150, 420), "Figure A-1. Top view of the specimen configuration.", fontsize=10, fontname=font)
    p.insert_text((72, 480), "Figure A shows the general view of the device used in the study.", fontsize=10, fontname=font)
    body(p, 520)

    p = d.new_page(width=612, height=792)
    xs = (100, 280, 430)

    def table(y0, rows):
        for i, row in enumerate(rows):
            for x, s in zip(xs, row):
                p.insert_text((x, y0 + i * 16), s, fontsize=10, fontname=font)

    p.insert_text((100, 80), "TABLE A-5  Factors and levels used in ruggedness study", fontsize=10, fontname=font)
    table(104, (("Factors", "Low", "High"), ("Air voids", "6.0", "8.0"), ("Hose pressure", "690", "720"),
                ("Wheel load", "433", "467")))
    p.insert_text((100, 260), "Table B.2: Mixture properties of the field cores", fontsize=10, fontname=font)
    table(284, (("Parameter", "Core A", "Core B"), ("Air voids", "6.1", "6.8"), ("Rut depth", "4.2", "5.0"),
                ("Density", "2.31", "2.28")))
    for i in range(3):
        p.insert_text((72, 460 + i * 14), BODY, fontsize=10, fontname=font)
    p.insert_text((72, 520), "Table 2 shows the results of the second series of the tests.", fontsize=10, fontname=font)
    d.save(path)
    d.close()


def part_a(pdf, out_dir):
    from viewer.study import pdf_assets as pa
    try:
        figs, tabs, rep = pa.extract_assets_report(pdf, out_dir)
    except Exception as e:                      # 수정 전 코드: 섞인 번호 차례에서 깨질 수 있다
        check("A 추출이 예외 없이 끝남", False, repr(e))
        return [], []
    fn = [f.get("num") for f in figs]
    tn = [t.get("num") for t in tabs]
    check("A 그림 자산 번호 = ['1', 'A-1'](숫자 먼저)", fn == ["1", "A-1"], fn)
    check("A 표 자산 번호 = ['A-5', 'B.2']", tn == ["A-5", "B.2"], tn)
    check("A 누락 없음", not rep.get("missing"), rep.get("missing"))
    check("A 선언 캡션 넷(참조 문장 'Figure A shows'·'Table 2 shows' 는 캡션 아님)", rep.get("declared") == 4, rep.get("declared"))
    a1 = next((f for f in figs if f.get("num") == "A-1"), None)
    check("A 'Figure A-1' 자산이 그림 이미지를 가짐", bool(a1 and a1.get("image") and os.path.exists(a1["image"])
                                                      and a1.get("has_content")), a1)
    a5 = next((t for t in tabs if t.get("num") == "A-5"), None)
    check("A 'TABLE A-5' 표 영역에 표 글(Air voids)", bool(a5 and "Air voids" in (a5.get("text") or "")), a5 and a5.get("text"))
    reg = pa.regions_by_page(figs, tabs)
    check("A 본문에서 뺄 자리에 2쪽(부록 그림 캡션)이 있음", bool(reg.get(1)), sorted(reg))
    return figs, tabs


def part_b(out_dir, figs):
    from docx import Document
    from viewer.study import export_translation as ex
    img = next((f.get("image") for f in figs if f.get("image")), "")
    if not img:
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 30), False)
        pix.clear_with(200)
        img = os.path.join(out_dir, "fallback.png")
        pix.save(img)
    figures = [{"kind": "fig", "num": "A-1", "image": img, "images": [img],
                "caption": "Figure A-1. Top view of the specimen configuration.", "caption_ko": "그림 A-1. 시편 윗면 배치"},
               {"kind": "fig", "num": "B-3", "image": img, "images": [img],
                "caption": "FIGURE B-3 Wheel path", "caption_ko": ""}]
    tables = [{"kind": "tab", "num": "A-5", "image": img, "images": [img],
               "caption": "TABLE A-5  Factors and levels", "caption_ko": "표 A-5. 요인과 수준",
               "rows_ko": [["요인", "낮음", "높음"], ["공극률", "6.0", "8.0"]]}]
    paras = ["서론 단락이다. 그림 A-12 는 다른 그림이다.",
             "그림 A-1 에서 보듯 시편 윗면은 이렇다.",
             "표 A-5 는 요인과 수준을 보인다.",
             "그림 B-3 은 바퀴 길이다."]
    out = os.path.join(out_dir, "t.docx")
    try:
        ex.build_docx(out, title="t", translation="\n\n".join(paras), figures=figures, tables=tables)
    except Exception as e:                      # 수정 전 코드: 글자 번호를 '%d' 로 끼워 TypeError
        check("B Word 만들기가 예외 없이 끝남", False, repr(e))
        return
    texts = [p.text.strip() for p in Document(out).paragraphs]

    def after(anchor, head):
        if texts.count(head) != 1:
            return False
        i, j = texts.index(anchor) if anchor in texts else -1, texts.index(head)
        return 0 <= i < j and all(not t for t in texts[i + 1:j])

    check("B '그림 A-1.' 캡션이 한 번, 처음 언급한 단락 바로 뒤", after(paras[1], "그림 A-1. 시편 윗면 배치"), texts)
    check("B '표 A-5.' 캡션이 한 번, 처음 언급한 단락 바로 뒤", after(paras[2], "표 A-5. 요인과 수준"), texts)
    check("B 영문 캡션만 있는 'FIGURE B-3' 은 라벨을 떼고 '그림 B-3. Wheel path' 한 번, 언급 단락 뒤",
          after(paras[3], "그림 B-3. Wheel path"), texts)
    check("B '기타 그림·표' 로 밀리지 않음", "기타 그림·표" not in texts, texts)
    check("B 캡션 머리 겹침 없음('그림 A-1. 그림 A-1.')", not any("A-1. 그림 A-1" in t or "A-5. 표 A-5" in t for t in texts), texts)
    check("B 'A-12' 언급에 'A-1' 이 붙지 않음", texts.index(paras[0]) + 1 < len(texts)
          and texts[texts.index(paras[0]) + 1] == paras[1], texts)


def part_c():
    from viewer import text_regions as tr
    from viewer import text_extract2 as te
    from viewer.study import offline_mt as om
    check("C caption_at('Figure A-1. …') = figure·A-1", (tr.caption_at("Figure A-1. Top view") or ())[:2] == ("figure", "A-1"))
    check("C caption_at('TABLE A-5  …') = table·A-5", (tr.caption_at("TABLE A-5  Factors") or ())[:2] == ("table", "A-5"))
    check("C caption_at('Table B. 2 …') = table·B.2(빈칸 없앰)", (tr.caption_at("Table B. 2 Mixture") or ())[:2] == ("table", "B.2"))
    check("C caption_at('Figure A shows …') 아님", tr.caption_at("Figure A shows the view") is None)
    check("C caption_at('그림 A-1에서 …') 아님", tr.caption_at("그림 A-1에서 보듯") is None)
    check("C caption_at('TABLE INPUTS …') 아님(로마 숫자 뒤 영문자)", tr.caption_at("TABLE INPUTS AND OUTPUTS") is None)
    check("C caption_at('TABLE IV …') = table·IV", (tr.caption_at("TABLE IV Summary") or ())[:2] == ("table", "IV"))
    check("C _is_caption('Figure A-1. …') 제목", te._is_caption("Figure A-1. Top view of the specimen"))
    check("C _is_caption('TABLE A-5 …') 제목", te._is_caption("TABLE A-5  Factors and levels"))
    check("C _is_caption('그림 A-1에서 …') 본문 문장", not te._is_caption("그림 A-1에서 보듯 시편은"))
    check("C _is_caption('Figures 1 and 2 …') 제목 아님(부록 글자는 대문자)", not te._is_caption("Figures 1 and 2 show"))
    # 261205-41: 머리말·꼬리말 캡션 판정도 `_is_caption`(caption_at) 하나 — 사본 `_CAPTION_RE` 는 없앴다
    check("C 'TABLE A-5 …' 는 캡션(머리말·꼬리말에서 뺌)", te._is_caption("TABLE A-5  Factors"))
    check("C 'Table Inputs …' 는 캡션 아님", not te._is_caption("Table Inputs and outputs"))
    check("C offline_mt.caption_head('TABLE A-5 …') = 표·A-5",
          (om.caption_head("TABLE A-5 Factors and levels", "en-ko") or ())[:2] == ("표", "A-5"))
    check("C offline_mt.caption_head('Figure A-1. …') = 그림·A-1",
          (om.caption_head("Figure A-1. Top view", "en-ko") or ())[:2] == ("그림", "A-1"))


def main():
    with tempfile.TemporaryDirectory() as td:
        pdf = os.path.join(td, "appendix.pdf")
        make_pdf(pdf)
        figs, _tabs = part_a(pdf, os.path.join(td, "assets"))
        part_b(td, figs)
    part_c()
    print("실패 %d" % len(fails) if fails else "모두 통과")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
