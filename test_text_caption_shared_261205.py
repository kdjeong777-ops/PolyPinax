"""261205-41 — SOT 점검 261205-39 의 M5·M6·L7·L8 (텍스트 창 SOT §3.1.3·§3.3.2, PDF 번역·요약 SOT §5, 책갈피창·저장 SOT 쪽 순서).

표본 PDF 는 검사가 만든다(업무 PDF 를 쓰지 않는다 — CLAUDE.md §3).

M5 글자층 + OCR 합치기(실제 merge_layer_and_ocr): 왼쪽 단 맨 위 그림 속 OCR 줄(같은 단 줄은 모두 아래)은 바로 아래 줄 앞(여기선 쪽 맨 앞) —
   오른쪽 단 줄 뒤(왼쪽 단 본문 다음)로 가지 않음. 두 단 사이 틈의 줄은 종전대로 바로 위 줄 뒤(261205-35)
   (틈 아래 그림 제목이 있는 -35 표본은 test_text_fig_appendix_261205 D 가 본다)
M6 라벨·조사 한 곳: caption_at·_is_caption 이 사진·도표·Photo·부표 를 제목으로, '표 1 보다' 는 본문 문장,
   Word 캡션 머리가 '그림 3. 사진 3. …' 으로 겹치지 않고 '사진 3.', '도표 3' 언급이 표 3 자리로 잡히지 않음
L7 번역 길 한글 꺾쇠 캡션(실제 pdf_assets._caption_blocks): '<표 1> 시험 결과'·'표 2 재료 특성' 이 표 캡션, 'Table 3 shows' 는 아님
L8 번호 꼴 하나: ocr._caption_open 이 '그림A-1>' 에 '<' 를 되살림, toc_parse._LIST_START 가 '표 IV …'·'Figure A-1 …' 을 목록 줄로
-56 (SOT 점검 261205-47 M1·M2, 텍스트 창 SOT §3.3.2 '번호에 붙은 조사도 문장'·'라벨 목록은 낱말 목록 하나에서'):
   M1 '그림 2에서와 같이 …'·'표 1에서는 …'·'<표4-73>과같다' 는 본문 문장(caption_at·_is_caption·번역 자산 _cap_head 모두 아님),
      '그림 1과정 개요' 는 제목 그대로
   M2 내장 번역 캡션 머리가 '부표 3.' 도 캡션으로(Table), 'Tables 3.' 도, OCR '<' 되살리기가 '사진2-1>' 에도,
      Word 머리 라벨이 CAP_LABEL_KIND 로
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


def run(name, fn):
    try:
        fn()
    except Exception as e:                      # 수정 전 코드: 없는 상수·함수 — 그 묶음은 실패로 센다
        check(name + " 묶음이 예외 없이 끝남", False, repr(e))


def m5():
    from viewer import text_extract2 as te
    L = lambda t, y: {"text": t, "rect": (54, y, 290, y + 10)}          # noqa: E731  왼쪽 단
    R = lambda t, y: {"text": t, "rect": (320, y, 560, y + 10)}         # noqa: E731  오른쪽 단
    layer = [L("left one", 200), L("left two", 214), R("right one", 60), R("right two", 74)]
    top = {"text": "OCR TOP", "rect": (70, 120, 200, 130)}              # 왼쪽 단 맨 위 그림 속 글
    gap = {"text": "OCR GAP", "rect": (293, 210, 316, 220)}             # 두 단 사이 틈(어느 단과도 안 겹침)
    out = [r["text"] for r in te.merge_layer_and_ocr(layer, [top, gap])]
    check("M5 왼쪽 단 맨 위 OCR 줄은 쪽 맨 앞", out[:1] == ["OCR TOP"], out)
    check("M5 그 줄이 오른쪽 단 줄 뒤로 가지 않음", out.index("OCR TOP") < out.index("left one"), out)
    check("M5 틈의 OCR 줄은 바로 위 줄('left one') 뒤(261205-35 그대로)",
          out.index("OCR GAP") == out.index("left one") + 1, out)


def m6():
    from viewer import text_regions as tr
    from viewer import text_extract2 as te
    from viewer.study import export_translation as ex
    for t, kind in (("사진 3. 현장 모습", "figure"), ("도표 2 월별 강수량", "figure"), ("Photo 1. Site view", "figure"),
                    ("CHART 4 Monthly rain", "figure"), ("부표 A-1 시험 목록", "table"), ("<표> 1 제목", "table")):
        check(f"M6 caption_at('{t}') = {kind}", (tr.caption_at(t) or (None,))[0] == kind, tr.caption_at(t))
        check(f"M6 _is_caption('{t}') 제목", te._is_caption(t))
    check("M6 '표 1 보다 크다' 는 본문 문장(_is_caption 아님)", not te._is_caption("표 1 보다 크다"))
    check("M6 '그림 2부터 보면' 은 본문 문장(caption_at 아님)", tr.caption_at("그림 2부터 보면") is None)
    check("M6 '표시된 값'·'그림자가 진다' 는 제목 아님", not te._is_caption("표시된 값") and not te._is_caption("그림자가 진다"))
    cap = ex._compose_caption("3", "fig", "사진 3. 현장 모습", "Photo 3. Site view")
    check("M6 Word 캡션 머리 '사진 3. 현장 모습'(겹침 없음)", cap == "사진 3. 현장 모습", cap)
    cap2 = ex._compose_caption("2", "fig", "", "CHART 2 Monthly rain")
    check("M6 영문만 있는 'CHART 2' → '도표 2. Monthly rain'", cap2 == "도표 2. Monthly rain", cap2)
    cap3 = ex._compose_caption("A-1", "fig", "그림 A-1. 배치", "Figure A-1. Layout")
    check("M6 그림은 종전대로 '그림 A-1. 배치'", cap3 == "그림 A-1. 배치", cap3)
    paras = ["도표 3 은 월별 강수량이다.", "표 3 은 시험 결과를 보인다."]
    check("M6 '도표 3' 언급은 표 3 자리가 아님", ex._anchor_index(paras, "3", "tab") == 1, ex._anchor_index(paras, "3", "tab"))


def l7(td):
    from test_fixtures import _KRFONT
    from viewer.study import pdf_assets as pa
    p = os.path.join(td, "ko_cap.pdf")
    d = fitz.open()
    pg = d.new_page(width=612, height=792)
    kw = dict(fontsize=10, fontfile=_KRFONT, fontname="kr") if _KRFONT else dict(fontsize=10)
    if not _KRFONT:
        check("L7 한글 글꼴(malgun·gulim) 있음", False, "글꼴 없음")
        return
    pg.insert_text((72, 80), "<표 1> 시험 결과", **kw)
    pg.insert_text((72, 200), "표 2 재료 특성", **kw)
    pg.insert_text((72, 320), "Table 3 shows the results of the tests.", fontsize=10, fontname="helv")
    d.save(p)
    d.close()
    doc = fitz.open(p)
    caps = [(c["kind"], c["num"]) for c in pa._caption_blocks(doc[0])]
    doc.close()
    check("L7 '<표 1> 시험 결과' 가 표 캡션", ("tab", "1") in caps, caps)
    check("L7 '표 2 재료 특성' 이 표 캡션", ("tab", "2") in caps, caps)
    check("L7 'Table 3 shows …' 는 캡션 아님", ("tab", "3") not in caps, caps)


def l8():
    from viewer.study import ocr
    from viewer import toc_parse as tp
    texts = ["그림A-1>", "시험", "장면"]
    ocr._caption_open(texts, [0, 1, 2], lambda i: 0, {})
    check("L8 OCR '그림A-1>' 에 여는 '<' 를 되살림", texts[0] == "<그림A-1>", texts)
    texts2 = ["표2-1>", "결과"]
    ocr._caption_open(texts2, [0, 1], lambda i: 0, {})
    check("L8 OCR '표2-1>' 는 종전대로 '<표2-1>'", texts2[0] == "<표2-1>", texts2)
    check("L8 목차 '표 IV 시험 결과' 가 표 목록 줄", bool(tp._LIST_START.match("표 IV 시험 결과 12")))
    check("L8 목차 'Figure A-1 Layout' 이 그림 목록 줄", bool(tp._LIST_START.match("Figure A-1 Layout 33")))
    check("L8 목차 '표시 방법' 은 목록 줄 아님", not tp._LIST_START.match("표시 방법 5"))


def m56():
    from viewer import text_regions as tr
    from viewer import text_extract2 as te
    from viewer.study import pdf_assets as pa, offline_mt as mt, ocr, export_translation as ex
    for t in ("그림 2에서와 같이 균열이 생겼다", "표 1에서는 값이 크다", "<표4-73>과같다"):
        check(f"-56 M1 '{t}' 는 본문 문장(caption_at)", tr.caption_at(t) is None, tr.caption_at(t))
        check(f"-56 M1 '{t}' 는 본문 문장(_is_caption)", not te._is_caption(t))
        check(f"-56 M1 '{t}' 는 번역 자산 캡션 아님(_cap_head)", pa._cap_head(t) is None, pa._cap_head(t))
    check("-56 M1 '그림 1과정 개요' 는 제목 그대로", (tr.caption_at("그림 1과정 개요") or (None,))[0] == "figure",
          tr.caption_at("그림 1과정 개요"))
    check("-56 M2 내장 번역 캡션 머리 '부표 3. 기준' → Table", mt.caption_head("부표 3. 기준", "ko-en") == ("Table", "3", "기준"),
          mt.caption_head("부표 3. 기준", "ko-en"))
    check("-56 M2 'Tables 3. Results' → 표", mt.caption_head("Tables 3. Results", "en-ko") == ("표", "3", "Results"),
          mt.caption_head("Tables 3. Results", "en-ko"))
    check("-56 M2 '사진 2. 현장' → Photo", mt.caption_head("사진 2. 현장", "ko-en") == ("Photo", "2", "현장"))
    texts = ["사진2-1>", "현장"]
    ocr._caption_open(texts, [0, 1], lambda i: 0, {})
    check("-56 M2 OCR '사진2-1>' 에도 '<' 를 되살림", texts[0] == "<사진2-1>", texts)
    check("-56 M2 한글 라벨·이름 지키는 라벨은 텍스트 창 상수에서",
          set(tr.CAP_LABELS_KO) == {"표", "부표", "그림", "사진", "도표"} and ex._head_label("fig", "Chart 1") == "도표",
          (getattr(tr, "CAP_LABELS_KO", None), ex._head_label("fig", "Chart 1")))


def main():
    run("M5", m5)
    run("M6", m6)
    with tempfile.TemporaryDirectory() as td:
        run("L7", lambda: l7(td))
    run("L8", l8)
    run("-56", m56)
    print("실패 %d" % len(fails) if fails else "모두 통과")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
