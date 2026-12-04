# -*- coding: utf-8 -*-
"""261204-21: 변환의 머리 상자 — 2단 쪽 맨 위 제목·초록 등(원본은 테두리 숨긴 전폭 1칸 표)을 테두리 숨긴 1칸 표로
(형식 변환 SOT §1.5 '머리 상자', §4.1 고침 11).

사용자 원문(2026-12-04): "표나 그림이 아닌데 페이지의 앞부분에 제목이나 중요사항일 경우 전체 폭으로 있는 경우가 있는데, 이는 전체 폭으로된
1칸짜리 표로 만들어진 거야. 다만 테두리를 안보이게 한 거야. OCR과 변환시에도 이를 반영해."
판정은 텍스트 창 SOT §3.6.4 소유 — 이 검사는 `PageSource.columns` 를 픽스처 구역(머리 상자 + 2단)으로 바꿔 **쓰는 쪽**만 본다.
픽스처 `test_fixtures.columns_pdf()`(전폭 제목 → 2단 본문 → 전폭 꼬리 글).
  A  `clean_regions` — 텍스트 창 꼴(`layout_out`)의 머리 구역을 `head` 로 남기고 이웃과 합치지 않는다, 다단 구역이 없으면 버린다
  B  Word 원본 모양·줄잇기 — 제목이 1×1 표 칸 안, 표 테두리 모두 nil, 2단 본문은 표 밖·단 2 그대로, 제목이 본문보다 먼저
  C  HWPX 원본 모양·줄잇기 — 제목이 1×1 표 칸 안, 그 표의 borderFill 선이 모두 NONE, 표 밖 문단에 제목 없음, 단 정의 그대로
  D  머리 구역이 없으면 제목 표가 생기지 않는다(종전)
**수정 전 코드로 A~C 실패.**
"""
import os, re, shutil, sys, tempfile, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import test_fixtures
from viewer import convert
from viewer.convert import source, layout

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


TITLE = "Alpha chapter opening"
HEAD = {"y0": 55.0, "y1": 95.0, "cols": [[72.0, 300.0]], "head": True}
_orig_columns = getattr(source.PageSource, "columns", None)


def use_regions(regs) -> None:
    source.PageSource.columns = lambda self, pg: [dict(g) for g in regs]


def check_a():
    got = {"head": [55.0, 95.0], "regions": [
        {"y0": 55.0, "y1": 95.0, "cols": 1, "gutter": None, "cols_x": [[72.0, 300.0]], "head": True},
        {"y0": 96.0, "y1": 712.0, "cols": 2, "gutter": 297.5, "cols_x": [[60.0, 285.0], [310.0, 540.0]]},
        {"y0": 720.0, "y1": 760.0, "cols": 1, "gutter": None, "cols_x": [[72.0, 400.0]]}]}
    regs = source.clean_regions(got)
    heads = [g for g in regs if g.get("head")]
    chk(len(heads) == 1 and heads[0]["cols"] == [[72.0, 300.0]], "A clean_regions 가 머리 구역을 head 로 남긴다", str(regs))
    chk(any(len(g["cols"]) == 2 for g in regs), "A 2단 구역도 그대로", str(regs))
    cov = layout.cover(regs, 595.0, 842.0)
    chk(sum(1 for g in cov if g.get("head")) == 1 and all(not (g.get("head") and g["y1"] > 96.0) for g in cov),
        "A cover 가 머리 구역을 이웃 1단과 합치지 않는다", str(cov))
    only = source.clean_regions({"regions": [got["regions"][0]]})
    chk(only == [], "A 다단 구역이 없으면 머리 구역도 버린다(1단 — 종전)", str(only))


def docx_xml(path):
    return zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")


def tbl_text(tbl):
    return "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", tbl))


def hwpx_parts(path):
    z = zipfile.ZipFile(path)
    secs = [z.read(n).decode("utf-8") for n in sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))]
    header = z.read("Contents/header.xml").decode("utf-8")
    return secs, header


def border_none(header, bid):
    m = re.search(r'<hh:borderFill\b[^>]*\bid="%s"[^>]*>(.*?)</hh:borderFill>' % re.escape(bid), header, re.S)
    if not m:
        return False
    sides = re.findall(r"<hh:(left|right|top|bottom)Border\b[^>]*\btype=\"([A-Z_0-9]+)\"", m.group(1))
    return len(sides) == 4 and all(t == "NONE" for _s, t in sides)


def main():
    check_a()
    pdf = test_fixtures.columns_pdf()
    tmp = tempfile.mkdtemp(prefix="headbox261204_")
    try:
        src = os.path.join(tmp, "cols.pdf")
        shutil.copy(pdf, src)
        use_regions([HEAD] + test_fixtures.COLS_REGIONS)
        # ── B. Word ───────────────────────────────────────────────
        for key in ("docx_shape", "docx_edit"):
            try:
                dst = convert.run(src, key, [0])
            except Exception as e:                 # noqa: BLE001
                chk(False, f"B {key} 변환", repr(e))
                continue
            doc = docx_xml(dst)
            tbls = re.findall(r"<w:tbl>.*?</w:tbl>", doc, re.S)
            box = [t for t in tbls if TITLE in tbl_text(t)]
            chk(len(box) == 1, f"B {key} 제목이 표 칸 안", str(len(tbls)))
            if box:
                t = box[0]
                chk(len(re.findall(r"<w:tc>", t)) == 1, f"B {key} 1×1 표")
                bd = re.search(r"<w:tblBorders>(.*?)</w:tblBorders>", t, re.S)
                vals = re.findall(r'w:val="([a-z]+)"', bd.group(1)) if bd else []
                chk(vals and all(v == "nil" for v in vals), f"B {key} 표 테두리 모두 숨김(nil)", str(vals))
                chk("L100" not in tbl_text(t) and "R100" not in tbl_text(t), f"B {key} 2단 본문은 표 밖")
            chk(any('w:num="2"' in c for c in re.findall(r"<w:cols\b[^>]*>", doc)), f"B {key} 2단 구역 그대로")
            p_title, p_left = doc.find(TITLE), doc.find("L100")
            chk(0 <= p_title < p_left, f"B {key} 제목이 본문보다 먼저", f"{p_title} {p_left}")
            os.remove(dst)
        # ── C. HWPX ───────────────────────────────────────────────
        for key in ("hwpx_shape", "hwpx_edit"):
            try:
                dst = convert.run(src, key, [0])
            except Exception as e:                 # noqa: BLE001
                chk(False, f"C {key} 변환", repr(e))
                continue
            secs, header = hwpx_parts(dst)
            s0 = secs[0] if secs else ""
            tbls = re.findall(r"<hp:tbl\b.*?</hp:tbl>", s0, re.S)
            box = [t for t in tbls if TITLE in "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", t))]
            chk(len(box) == 1, f"C {key} 제목이 표 칸 안", str(len(tbls)))
            if box:
                t = box[0]
                chk('rowCnt="1"' in t and 'colCnt="1"' in t, f"C {key} 1×1 표")
                bids = set(re.findall(r'borderFillIDRef="(\d+)"', t))
                chk(bids and all(border_none(header, b) for b in bids), f"C {key} 표·칸 테두리 선이 모두 NONE", str(bids))
            outside = re.sub(r"<hp:tbl\b.*?</hp:tbl>", "", s0, flags=re.S)
            outside = re.sub(r"<hp:(header|footer)\b.*?</hp:\1>", "", outside, flags=re.S)
            chk(TITLE not in outside, f"C {key} 표 밖 본문 문단에 제목이 따로 없다")
            chk(any('colCount="2"' in d for d in re.findall(r"<hp:colPr\b[^>]*>", s0)), f"C {key} 단 정의 그대로")
            chk("L100" in outside and "R100" in outside, f"C {key} 2단 본문 글은 그대로")
            os.remove(dst)
        # ── D. 머리 구역 없음 — 종전 ─────────────────────────────────
        use_regions(test_fixtures.COLS_REGIONS)
        dst = convert.run(src, "hwpx_shape", [0])
        secs, _h = hwpx_parts(dst)
        tbls = re.findall(r"<hp:tbl\b.*?</hp:tbl>", secs[0] if secs else "", re.S)
        chk(not any(TITLE in t for t in tbls), "D 머리 구역이 없으면 제목 표가 없다(종전)")
        os.remove(dst)
        dst = convert.run(src, "docx_shape", [0])
        chk(not any(TITLE in tbl_text(t) for t in re.findall(r"<w:tbl>.*?</w:tbl>", docx_xml(dst), re.S)),
            "D Word — 머리 구역이 없으면 제목 표가 없다(종전)")
        os.remove(dst)
    finally:
        if _orig_columns is not None:
            source.PageSource.columns = _orig_columns
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("\n" + ("ALL PASS" if not fails else f"FAIL {len(fails)}: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)
