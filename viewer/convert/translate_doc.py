# -*- coding: utf-8 -*-
"""변환 창 '문서 번역' (형식 변환 SOT §2.6, 261205-10 사용자 지시·결정).

텍스트 창이 보이는 글(`text_word.collect_page_rows`, '표·그림 생략' 모드 — 이은 문장·고침·우리 OCR)을 문서 전체 한 방향으로 번역해
Word(줄잇기)·한글 HWPX(줄잇기)로 쓴다 — 원문 모양(쪽·여백·단·글자·번역한 머리말)으로 흐르게, 장에서만 새 쪽(§2.6.2,
`translate_layout`). 표·그림 자리(§1.8, 261205-49): 그림은 원문 그림(사진 원본 바이트·도표 한 장, 텍스트 창이 그림으로
인식하지 않은 그림도), 표는 진짜 표(칸 글은 '표 안 글도 번역' 이면 번역) 또는 표 = 그림이면 잘라 그린 그림.
엔진 — 내부 번역(`offline_mt`, 처음 값) · 외부 AI(Claude, `translate_api.translate_segments`). 이름 끝은 `_한글`·`_eng`.
배경 스레드에서 `convert.run` 이 부른다(문서·연결은 그 스레드의 `PageSource`).
"""
from __future__ import annotations

import io
import os
from pathlib import Path

from viewer.i18n import tr, tr_noop
from viewer.progress_text import step

TR_FIG_DPI = 200                       # 표·그림 조각 그림의 해상도
FIG_KINDS = ("table", "figure")        # 그림으로 넣는 줄(텍스트 창 '표·그림 생략' 의 표·그림 자리 줄)
CELL_KIND = "tr_cell"                  # 번역에 함께 보내는 표 칸 글 줄(§1.8) — 쓰기 전에 다시 표로 모은다
ORIG_COVER = 0.85                      # 그림 자리와 사진 한 장이 서로 이만큼 겹치면 그 사진의 원본 바이트(§1.8)
PIC_OVERLAP = 0.3                      # 사진·도표가 표·그림 자리와 이만큼(그 그림 면적의 비율) 겹치면 그 자리의 것 — 따로 넣지 않는다
EXT = {"tr_docx": ".docx", "tr_hwpx": ".hwpx"}
ENGINES = ("internal", "external")     # 내부 번역(처음 값) · 외부 AI(Claude)
DIRECTION_NOTE = tr_noop("영문 자료는 한글로, 한글 자료는 영문으로 번역합니다.")
EXT_NEEDS = tr_noop("설정 › 고급 › 외부 연결 › 번역 (Claude) 에서 API 키를 넣거나 Claude 로그인을 하면 쓸 수 있습니다.")
NO_MODEL = tr_noop("번역 모델이 없습니다 — 도구 › 구성요소 설치에서 번역 모델을 받을 수 있습니다")
NOTHING = tr_noop("번역할 글이 없습니다.")


def target_lang(pair: str) -> str:
    return "ko" if pair == "en-ko" else "en"


def out_path(src, key: str, lang: str, out_dir=None) -> Path:
    """`<이름>_한글.<확장자>`·`<이름>_eng.<확장자>`(텍스트 창 Word 저장과 같은 꼬리), 겹치면 ` (2)`(§2.3)."""
    from viewer.pathutil import unique_path
    from viewer.text_word import suffix_for
    s = Path(out_dir) / Path(src).name if out_dir else Path(src)
    return unique_path(s.with_name(s.stem + suffix_for(lang) + EXT[key]), first=2)


def fresh_result(src, key: str, out_dir=None) -> Path | None:
    """폴더 변환 '건너뛰기'(§2.5) — 두 꼬리 가운데 원본보다 새로(같거나 늦게) 있는 결과."""
    from viewer.text_word import suffix_for
    s = Path(out_dir) / Path(src).name if out_dir else Path(src)
    try:
        t0 = os.path.getmtime(str(src))
    except OSError:
        return None
    for lang in ("ko", "en"):
        p = s.with_name(s.stem + suffix_for(lang) + EXT[key])
        try:
            if p.exists() and os.path.getmtime(str(p)) >= t0:
                return p
        except OSError:
            pass
    return None


def detect(per_page) -> str:
    """문서 전체로 한 번(사용자 결정) — 글 줄 전부로 `offline_mt.detect_pair`. 글이 없으면 ''."""
    from viewer.study import offline_mt as mt
    texts = [str(r.get("text", "")) for _pg, rows in per_page for r in rows if r.get("kind") not in FIG_KINDS]
    return mt.detect_pair(texts)


def translate_external(per_page, pair: str, api: dict, tick, done0: int, total: int, doc_pages: int, skip=FIG_KINDS):
    """외부 AI — 번역할 줄만 모아 `translate_segments` 로 보내고 같은 자리에 되돌린다. 취소는 `tick` 이 Cancelled 를 던진다."""
    from viewer.study import offline_mt as mt
    from viewer.study import translate_api as ta
    from viewer.text_word import STAGE_TRANSLATE, dict_terms
    flat, where = [], []
    for pi, (_pg, rows) in enumerate(per_page):
        for ri, r in enumerate(rows):
            t = str(r.get("text", ""))
            if r.get("kind") not in skip and mt.needs_translation(t, pair):
                flat.append(t)
                where.append((pi, ri))
    n_pages = len(per_page)

    def prog(d, t):
        k = min(n_pages, int(n_pages * d / max(1, t)))
        tick(done0 + k, total, step(tr(STAGE_TRANSLATE), min(d + 1, t), t))     # `번역 k/n`(n = 보내는 묶음 수)
    got = ta.translate_segments(api.get("key", ""), flat, pair, model=api.get("model") or ta.DEFAULT_MODEL,
                                terms=dict_terms(), auth=api.get("auth") or "api", progress=prog) if flat else []
    out = [(pg, [dict(r) for r in rows]) for pg, rows in per_page]
    for (pi, ri), v in zip(where, got or []):
        if v:
            out[pi][1][ri]["text"] = v
    return out


def _fig_png(doc, pg: int, rect):
    """그 쪽의 표·그림 자리 → (PNG 바이트, 너비 pt, 높이 pt) 또는 None."""
    import fitz
    try:
        page = doc.load_page(int(pg))
        clip = fitz.Rect(rect) & page.rect
        if clip.is_empty or clip.width < 2 or clip.height < 2:
            return None
        pix = page.get_pixmap(clip=clip, dpi=TR_FIG_DPI, alpha=False)
        return pix.tobytes("png"), clip.width, clip.height
    except Exception:
        return None


def _area(r) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _inter(a, b) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def match_table(rect, tables):
    """표 자리 줄(텍스트 창) → 그 쪽 `ps.tables` 가운데 가장 많이 겹치는 표의 칸(행 목록). 반쯤도 안 겹치면 None."""
    best, got = 0.0, None
    for bbox, rows in tables or ():
        b = tuple(bbox)
        k = _inter(tuple(rect), b) / max(1.0, min(_area(tuple(rect)), _area(b)))
        if k > best and any(rows):
            best, got = k, [list(x) for x in rows if x]
    return got if best >= 0.5 else None


def add_cells(ps, per_page):
    """§1.8 표 = 표 — 표 자리 줄마다 그 표의 칸 글을 `CELL_KIND` 줄로 그 쪽 끝에 덧붙인다(번역을 한 번에).
    반환 (줄 목록, {(쪽 차례, 줄 차례): 칸 행 목록})."""
    out, grids = [], {}
    for pi, (pg, rows) in enumerate(per_page):
        tabs, extra = None, []
        for ri, r in enumerate(rows):
            if r.get("kind") != "table" or not r.get("rect"):
                continue
            if tabs is None:
                try:
                    tabs = ps.tables(pg)
                except Exception:
                    tabs = []
            g = match_table(r["rect"], tabs)
            if not g:
                continue
            grids[(pi, ri)] = g
            for a, row in enumerate(g):
                for b, c in enumerate(row):
                    if c is not None and str(c).strip():
                        extra.append({"kind": CELL_KIND, "text": str(c), "_at": (ri, a, b)})
        out.append((pg, list(rows) + extra))
    return out, grids


def take_cells(per_page, grids):
    """`add_cells` 의 칸 줄을 떼어 표로 다시 모은다 — (줄 목록, {(쪽 차례, 줄 차례): 칸 행 목록})."""
    out, got = [], {}
    for pi, (pg, rows) in enumerate(per_page):
        keep = []
        for r in rows:
            if r.get("kind") != CELL_KIND:
                keep.append(r)
                continue
            ri, a, b = r["_at"]
            g = got.get((pi, ri))
            if g is None:
                g = got[(pi, ri)] = [list(x) for x in grids[(pi, ri)]]
            g[a][b] = str(r.get("text", ""))
        out.append((pg, keep))
    for k, g in grids.items():
        got.setdefault(k, [list(x) for x in g])
    return out, got


def _pic_for(pics, rect):
    """그림 자리를 거의 다 덮는 사진·도표 한 장(§1.8 원본 그대로) — (바이트, 형식) 또는 None."""
    rect = tuple(rect)
    for b in pics:
        r = tuple(b["rect"])
        i = _inter(rect, r)
        if i >= ORIG_COVER * _area(rect) and i >= ORIG_COVER * _area(r):
            return b["data"], b.get("fmt") or "png"
    return None


def _chart_over(pics, rect) -> bool:
    """텍스트 창의 표·그림 자리를 변환이 찾은 도표(선 그림 — `layout.page_pictures` 의 `drawn`)가 거의 다 덮고 더 크다(§1.8 261205-51).
    텍스트 창은 격자선 칸에 글이 든 그래프를 표로, 축 글 없이 선 묶음만 그림으로 본다 — 그 자리만 잘라 넣으면 곁의 눈금·축 제목·
    항목 이름이 글 줄로 나왔다. 이때는 도표 한 장(글자까지)을 쓴다."""
    rect = tuple(rect)
    a = _area(rect)
    return any(b.get("drawn") and _inter(rect, tuple(b["rect"])) >= ORIG_COVER * a and _area(tuple(b["rect"])) > a
               for b in pics)


def _within(r, outer, pad: float = 1.0) -> bool:
    return bool(r) and r[0] >= outer[0] - pad and r[1] >= outer[1] - pad and r[2] <= outer[2] + pad and r[3] <= outer[3] + pad


def _place(items, rect) -> int:
    """따로 넣는 그림의 자리 — 가로로 겹치는 아래 첫 글 줄 앞(원본 모양의 표·그림 넣는 자리와 같은 규칙)."""
    x0, y0, x1, _y1 = rect
    for k, it in enumerate(items):
        br = it[3].get("rect")
        if it[0] == "text" and br and br[1] >= y0 - 1 and br[0] < x1 and br[2] > x0:
            return k
    return len(items)


def _items(ps, per_page, src_pages=None, heads=None, grids=None):
    """쓰기 차례 — 쪽마다 [("text", 줄) | ("fig", (바이트, w, h, 형식), 캡션, 원문 자리) | ("table", 칸 행 목록, 캡션, 원문 자리)].
    그림을 못 그린 표·그림 줄은 글(표지 글)로 둔다.

    형식 변환 SOT §1.7 — `src_pages`(원문 줄, 같은 차례)가 있으면 원문 줄로 판정해 글 줄에 `_level`(책갈피 제목 단계)을,
    곁의 표·그림에 붙는 제목 줄은 빼서 그 그림 항목의 세 번째 값 `{"row", "cap", "side", "value", "note"}` 로 옮긴다.
    §1.8 — 표 = 표이면 `grids`({(쪽 차례, 줄 차례): 칸})의 진짜 표, 그림은 원문 그림(사진 원본 바이트), 텍스트 창이 인식하지 않은 그림도 넣는다."""
    from viewer.convert import structure as S
    from viewer.convert import layout
    doc = ps.doc
    grids = grids or {}
    num = S.Numberer()
    out = []
    for k, (pg, rows) in enumerate(per_page):
        src = src_pages[k][1] if src_pages and k < len(src_pages) and len(src_pages[k][1]) == len(rows) else rows
        try:
            pics = layout.page_pictures(ps, pg)
        except Exception:
            pics = []
        items = []
        spots = []
        for ri, (r, o) in enumerate(zip(rows, src)):
            if r.get("kind") in FIG_KINDS and r.get("rect"):
                if (k, ri) not in grids and _chart_over(pics, r["rect"]):
                    continue                          # 261205-51: 도표가 덮는 자리 — 아래 그림 넣기가 도표 한 장(글자까지)으로
                spots.append(tuple(r["rect"]))
                if (k, ri) in grids:
                    items.append(["table", grids[(k, ri)], None, o])
                    continue
                pic = _pic_for(pics, r["rect"]) if r.get("kind") == "figure" else None
                got = _fig_png(doc, pg, r["rect"])
                if got is not None:
                    if pic is not None:
                        got = (pic[0], got[1], got[2], pic[1])
                    else:
                        got = (got[0], got[1], got[2], "png")
                    items.append(["fig", got, None, o])
                    continue
            if str(r.get("text", "")).strip():
                if heads and r.get("kind") not in FIG_KINDS:
                    r = dict(r, _level=heads.level(pg, o.get("text", "")) or 0)
                items.append(["text", r, None, o])
        for b in pics:                                # 텍스트 창이 그림으로 인식하지 않은 그림(§1.8) — 자리 줄과 겹치지 않는 것
            br = tuple(b["rect"])
            if any(_inter(br, s) >= PIC_OVERLAP * max(1.0, _area(br)) for s in spots):
                continue
            w, h = br[2] - br[0], br[3] - br[1]
            items = [it for it in items if not (it[0] == "text" and _within(it[3].get("rect"), br))]   # 그 그림 안의 글(눈금·축 글)
            items.insert(_place(items, br), ["fig", (b["data"], w, h, b.get("fmt") or "png"), None,
                                              {"rect": br, "kind": "figure"}])
        figs = [(it[3].get("rect"), "table" if it[3].get("kind") == "table" else "image") if it[0] in ("fig", "table")
                else (None, "") for it in items]
        for ii, it in enumerate(list(items)):        # 캡션 — 원문 줄이 제목이고 곁에 표·그림이 있으면 그 그림에 붙인다
            if it is None or it[0] != "text" or it[1].get("_level"):
                continue
            cap = S.parse_caption(it[3].get("text", ""))
            got = S.attach(it[3].get("rect"), cap["kind"], figs) if cap else None
            if got is None or items[got[0]] is None or items[got[0]][2] is not None:
                continue
            fig = items[got[0]]
            fig[2] = {"row": it[1], "src": cap, "side": got[1]}
            items[ii] = None
        items = [it for it in items if it is not None]
        for it in items:                              # 번호 — 쓰는 차례(그림 차례)로
            if it[0] in ("fig", "table") and it[2]:
                it[2]["value"], it[2]["note"] = num.take(it[2]["src"])
                tcap = S.parse_caption(it[2]["row"].get("text", ""))
                it[2]["cap"] = tcap if (tcap and tcap.get("n") == it[2]["src"].get("n")) else None
        # 그림·표는 넷째 값에 원문 자리(§2.6.2 — 단 하나에 드는지 재는 데)
        out.append((pg, [tuple(it[:3]) + (it[3].get("rect"),) if it[0] in ("fig", "table") else (it[0], it[1])
                         for it in items]))
    return out


def _faces(lang: str):
    """(바탕 갈래, 돋움 갈래) 글꼴 — 한국어 결과는 바탕/맑은 고딕, 영어 결과는 Times New Roman/Arial(§2.6.2)."""
    from viewer.convert.layout import SANS_FACE, SERIF_FACE
    return (SERIF_FACE, SANS_FACE) if lang == "ko" else ("Times New Roman", "Arial")


def _run_font(run, size: float, bold: bool, serif: bool, lang: str) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    face = _faces(lang)[0 if serif else 1]
    run.font.size = Pt(size)
    run.font.bold = bool(bold)
    run.font.name = face
    run.font.color.rgb = RGBColor(0, 0, 0)              # 제목·캡션 스타일 색을 쓰지 않는다(원문은 검정)
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), face)


def _word_text(out, row, fmt, width: float, lang: str, style=None):
    """글 문단 하나 — 원문 글자 크기·굵기·바탕/돋움, 들여쓰기·줄 간격·양쪽 맞춤(§2.6.2)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    from viewer.convert import translate_layout as TL
    from viewer.convert.docx_writer import set_pstyle
    f = TL.para_fmt(row, fmt, width, lang)
    p = out.add_paragraph()
    if style:
        set_pstyle(p._p, style)
    _run_font(p.add_run(str(row.get("text", ""))), f["size"], f["bold"], f["serif"], lang)
    pf = p.paragraph_format
    pf.space_before = Pt(f["size"] * 0.8 if style and style.startswith("Heading") else 0)
    pf.space_after = Pt(f["after"])
    pf.line_spacing = f["line"]
    if f["indent"]:
        pf.first_line_indent = Pt(f["indent"])
    if style and style.startswith("Heading"):
        pf.keep_with_next = True
    elif f["justify"]:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return p


def _word_caption(out, info, cnt, put) -> None:
    """번역문 제목 문단 — Word 캡션 스타일 + SEQ(번역문에서 원문 번호를 찾았을 때), 위 캡션은 다음 문단과 함께."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from viewer.convert.docx_writer import _keep_next, set_pstyle, word_caption
    para = put(info["row"])
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = para._p
    cap, value = info.get("cap"), info.get("value")
    if cap is None:
        set_pstyle(p, "Caption")
    else:
        word_caption(p, cap, value, info.get("note", ""), value is not None and cnt.restart(cap["label"], value))
    if info["side"] == "TOP":
        _keep_next(p)


def _word_table(out, rows, width: float, size: float, serif: bool, lang: str) -> None:
    """§1.8 표 = 표 — 칸 글 그대로의 Word 표('표 눈금'), 가로로 합친 칸(`layout.h_spans`)은 합친다. 들어갈 폭·글꼴(§2.6.2)."""
    from docx.shared import Pt
    from viewer.convert.layout import h_spans
    nc = max(len(r) for r in rows)
    t = out.add_table(rows=len(rows), cols=nc)
    try:
        t.style = "Table Grid"
    except Exception:
        pass
    t.autofit = False
    for a, r in enumerate(rows):
        for b, c in enumerate(r):
            if c:
                t.cell(a, b).text = str(c)
    for col in t.columns:
        for c in col.cells:
            c.width = Pt(width / nc)
    for row in t.rows:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(0)
                for run in p.runs:
                    _run_font(run, size, False, serif, lang)
    for a, b0, b1 in h_spans(rows):
        try:
            t.cell(a, b0).merge(t.cell(a, b1))
        except Exception:
            pass


_JFIF = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"


def _docx_picture(run, data: bytes, width_pt: float) -> None:
    """그림 넣기 — python-docx 는 JFIF·EXIF 머리 없는 JPEG(DQT 로 바로 시작 — PDF 에 흔하다)를 모른다(표본 지침 실측:
    `UnrecognizedImageError` 로 문서 번역 전체가 실패). 원본 바이트 앞에 JFIF 머리만 붙이고(다시 압축 없음), 그래도 안 되면 PNG 로."""
    from docx.image.exceptions import UnrecognizedImageError
    from docx.shared import Pt
    if data[:3] == b"\xff\xd8\xff" and data[3:4] not in (b"\xe0", b"\xe1"):
        data = data[:2] + _JFIF + data[2:]
    try:
        run.add_picture(io.BytesIO(data), width=Pt(width_pt))
    except UnrecognizedImageError:
        import fitz
        pix = fitz.Pixmap(data)
        if pix.n - pix.alpha >= 4:
            pix = fitz.Pixmap(fitz.csRGB, pix)
        run.add_picture(io.BytesIO(pix.tobytes("png")), width=Pt(width_pt))


def _set_cols(sec, n: int, gap_pt: float) -> None:
    """Word 구역의 단(`w:cols`) — 단 수·단 사이."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    sp = sec._sectPr
    cols = sp.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        grid = sp.find(qn("w:docGrid"))
        if grid is not None:
            grid.addprevious(cols)
        else:
            sp.append(cols)
    cols.set(qn("w:num"), str(int(n)))
    cols.set(qn("w:space"), str(int(round(max(0.0, gap_pt) * 20))))


def _word_section(out, new_page: bool):
    """구역 나누기 — 단이 바뀌면 '이어서', 장이면 '다음 쪽'(§2.6.2). 나누기를 든 빈 문단은 앞 문단에 합쳐 빈 줄을 남기지 않는다."""
    from docx.enum.section import WD_SECTION
    from docx.oxml.ns import qn
    sec = out.add_section(WD_SECTION.NEW_PAGE if new_page else WD_SECTION.CONTINUOUS)
    body = out.element.body
    holder = body[-1].getprevious() if len(body) else None          # 앞 구역 설정을 든 새 빈 문단
    if holder is not None and holder.tag == qn("w:p"):
        prev = holder.getprevious()
        sp = holder.find(qn("w:pPr") + "/" + qn("w:sectPr"))
        if (prev is not None and prev.tag == qn("w:p") and sp is not None
                and prev.find(qn("w:pPr") + "/" + qn("w:sectPr")) is None):
            prev.set_sectPr(sp)
            body.remove(holder)
    return sec


def write_docx(pages_items, dst, fmt=None, lang: str = "ko") -> None:
    """Word(줄잇기) — 원문 모양으로 흐르게(§2.6.2): 원문 쪽 크기·여백·단·글자, 번역한 머리말·꼬리말, 장에서만 새 쪽."""
    from docx import Document
    from docx.shared import Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from viewer.convert import translate_layout as TL
    from viewer.convert.docx_writer import _header_footer, set_hf_distance
    from viewer.convert.structure import WORD_HEADING_MAX, Counter
    fmt = fmt or {"w": 595.0, "h": 842.0, "left": 72.0, "right": 72.0, "top": 72.0, "bottom": 72.0, "gap": 18.0,
                  "cols": {}, "size": 10.0, "edges": {}}
    out = Document()
    normal = out.styles["Normal"]
    normal.paragraph_format.widow_control = True                    # 외톨이 줄 방지(편집 관례)
    _run_font_style(normal, fmt["size"], lang)
    sec = out.sections[0]
    sec.page_width, sec.page_height = Pt(fmt["w"]), Pt(fmt["h"])
    sec.left_margin, sec.right_margin = Pt(fmt["left"]), Pt(fmt["right"])
    sec.top_margin, sec.bottom_margin = Pt(fmt["top"]), Pt(fmt["bottom"])
    edges = {pg: es for pg, es in (fmt.get("edges") or {}).items() if es}
    if edges:
        set_hf_distance(sec, edges)
    cnt = Counter()
    shown = [(pg, it) for pg, it in pages_items if it]
    for bi, blk in enumerate(TL.blocks(shown, fmt)):
        sec = out.sections[0] if bi == 0 else _word_section(out, blk["new_page"])
        _set_cols(sec, blk["cols"], fmt["gap"])
        width = TL.col_w(fmt, blk["cols"])

        def put(row, style=None, _w=width):
            return _word_text(out, row, fmt, _w, lang, style)
        for it in blk["items"]:
            kind, v = it[0], it[1]
            if kind in ("fig", "table"):
                cap = it[2] if len(it) > 2 else None
                if cap and cap["side"] == "TOP":
                    _word_caption(out, cap, cnt, put)
                if kind == "table":
                    _word_table(out, v, width, max(7.0, fmt["size"] - 1), True, lang)
                else:
                    data, w = v[0], v[1]
                    p = out.add_paragraph()
                    _docx_picture(p.add_run(), data, min(float(w), width))
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p.paragraph_format.line_spacing = 1.0               # 정확 간격이 그림을 자르지 않게
                    p.paragraph_format.space_after = Pt(fmt["size"] * TL.TR_AFTER)
                if cap and cap["side"] != "TOP":
                    _word_caption(out, cap, cnt, put)
            else:
                lv = v.get("_level")
                # 책갈피 제목 단계(§1.7) — 책갈피가 있으면 '제목' 줄 판정을 대신한다
                put(v, ("Heading%d" % min(int(lv), WORD_HEADING_MAX)) if lv else None)
    plan = fmt.get("plan")
    if plan:
        _header_footer(out, out.sections[0], plan)                  # 뒤 구역은 첫 구역 머리글을 물려받는다
    out.save(str(dst))


def _run_font_style(style, size: float, lang: str) -> None:
    """기본(Normal) 스타일 글꼴·크기 = 원문 본문(§2.6.2)."""
    from docx.oxml.ns import qn
    from docx.shared import Pt
    face = _faces(lang)[0]
    style.font.size = Pt(size)
    style.font.name = face
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), face)


def _inline(el) -> None:
    """표를 글자처럼 취급(흐르는 문서 안 — 번역 길은 원본 자리가 없다)."""
    for e in el:
        if str(e.tag).endswith("}pos"):
            e.set("treatAsChar", "1")
            e.set("flowWithText", "1")


def _block(el) -> None:
    """표를 문단 안 덩어리로(글 위아래, 문단 따라 흐름) — 글자처럼 취급하면 쪽을 넘어 나뉘지 못해 큰 표 앞에 빈 쪽이 생겼다(한글 대조, §2.6.2)."""
    for e in el:
        if str(e.tag).endswith("}pos"):
            e.set("treatAsChar", "0")
            e.set("flowWithText", "1")
            e.set("vertRelTo", "PARA")
            e.set("horzRelTo", "COLUMN")
            e.set("vertOffset", "0")
            e.set("horzOffset", "0")


def _hwpx_cols(doc, p, n: int, gap: int) -> None:
    """단 정의(§2.6.2) — 문단 **맨 앞**에(python-hwpx 는 끝에 붙인다 — 글 뒤의 단 정의는 한글이 쓰지 않았다, 한글 대조)."""
    doc.page.set_columns(n, paragraph=p, same_size=True, same_gap=gap)
    el = p.element if hasattr(p, "element") else p
    for r in list(el):
        if str(r.tag).endswith("}run") and any(str(c.tag).endswith("}colPr") for c in r.iter()):
            el.remove(r)
            el.insert(0, r)
            break


def _hwpx_edges(doc, sec, plan, fmt) -> None:
    """번역한 머리말·꼬리말(§2.6.2) — 첫 구역의 머리말·꼬리말, 쪽 번호뿐인 줄은 한글 '쪽 번호 매기기'.
    글 섞인 줄의 쪽 번호 자리는 HWPX 에서 뺀다(머리말 글 안에 쪽 번호 필드를 넣을 길이 없다)."""
    from viewer.convert import layout
    from viewer.convert.hwpx_writer import _hf_content_at, _page_num_ctrl
    left, right = fmt["left"], fmt["w"] - fmt["right"]
    head_p = sec.paragraphs[0]
    done_num = False
    for where in ("head", "foot"):
        for kind, lines in plan[where].items():
            nums = [ln for ln in lines if len(ln["pieces"]) == 1 and layout.number_only(ln["pieces"][0][2], layout.NUM_TOKEN) is not None]
            if nums and not done_num:
                ln = nums[0]
                _t, align, _i = layout.compose(dict(ln, pw=fmt["w"]), fmt["w"], left, right)
                _page_num_ctrl(head_p, ("TOP_" if where == "head" else "BOTTOM_") + align,
                               layout.number_only(ln["pieces"][0][2], layout.NUM_TOKEN))
                done_num = True
            rest = [dict(ln, pw=fmt["w"], pieces=[(a, b, t.replace(layout.NUM_TOKEN, "")) for a, b, t in ln["pieces"]])
                    for ln in lines if ln not in nums]
            content = _hf_content_at(rest, left, right)
            if content:
                (doc.page.set_header if where == "head" else doc.page.set_footer)(
                    content=content, page_type=kind, section=sec)
    start = plan.get("start")
    if start and int(start) > 1:
        try:
            doc.page.restart_page_number(head_p, number=int(start))
        except Exception:
            pass


def write_hwpx(pages_items, dst, fmt=None, lang: str = "ko") -> None:
    """한글 HWPX(줄잇기) — 원문 모양으로 흐르게(§2.6.2): 원문 쪽 크기·여백·단(단이 바뀌는 문단에 단 정의)·글자, 번역한 머리말·꼬리말,
    장에서만 쪽 나눔. 그림은 글자처럼 취급, 그림 바이트는 `_Spill`(형식 변환 SOT §4.2)."""
    from hwpx import HwpxDocument
    from viewer.convert import translate_layout as TL
    from viewer.convert.hwpx_writer import _Spill, _Styles, _fill_table, _shape_cells, _sync_manifest, _u, _u0
    fmt = fmt or {"w": 595.0, "h": 842.0, "left": 85.0, "right": 85.0, "top": 56.0, "bottom": 56.0, "gap": 18.0,
                  "cols": {}, "size": 10.0, "edges": {}}
    spill = _Spill()
    part = str(dst) + ".part.hwpx"
    try:
        from viewer.convert.hwpx_writer import cap_num_type, caption_el, heading_style
        from viewer.convert.structure import Counter
        doc = HwpxDocument.new()
        st = _Styles(doc)
        sec = doc.sections[0]
        doc.page.set_size(width=_u(fmt["w"]), height=_u(fmt["h"]), section=sec)
        es = [e for v in (fmt.get("edges") or {}).values() for e in v]
        heads = [e["rect"] for e in es if e["where"] == "head"]
        foots = [e["rect"] for e in es if e["where"] == "foot"]
        top = max(10.0, min(r[1] for r in heads) - 1) if heads else fmt["top"]
        bottom = max(10.0, fmt["h"] - max(r[3] for r in foots) - 1) if foots else fmt["bottom"]
        doc.page.set_margins(left=_u0(fmt["left"]), right=_u0(fmt["right"]), top=_u0(top), bottom=_u0(bottom),
                             header=_u0(max(0.0, fmt["top"] - top)), footer=_u0(max(0.0, fmt["bottom"] - bottom)),
                             gutter=0, section=sec)
        plan = fmt.get("plan")
        if plan:
            _hwpx_edges(doc, sec, plan, fmt)
        cnt = Counter()
        cap_para = None
        for h in doc.parts.headers:                    # 캡션 스타일의 문단 모양(§1.7)
            for e in h.element.iter():
                if e.tag.endswith("}style") and e.get("engName") == "Caption":
                    cap_para = e.get("paraPrIDRef")
        shown = [(pg, it) for pg, it in pages_items if it]
        for bi, blk in enumerate(TL.blocks(shown, fmt)):
            width = TL.col_w(fmt, blk["cols"])
            for j, it in enumerate(blk["items"]):
                kind, v = it[0], it[1]
                extra = {"pageBreak": "1"} if (blk["new_page"] and j == 0) else {}     # 장(§2.6.2)
                obj = kind in ("fig", "table")
                if obj:
                    p = doc.add_paragraph("", para_pr_id_ref=st.para(0, 0, wrap=True, align="CENTER"), **extra)
                else:
                    f = TL.para_fmt(v, fmt, width, lang)
                    lv = v.get("_level")
                    pid = st.para(0, f["size"] * 0.8 if lv else (0 if j == 0 else f["after"]), wrap=True,
                                  intent_pt=f["indent"], line_pct=int(round(f["line"] * 120)),
                                  align="JUSTIFY" if (f["justify"] and not lv) else "LEFT")
                    p = doc.add_paragraph(str(v.get("text", "")), para_pr_id_ref=pid,
                                          char_pr_id_ref=st.run(f["size"], 0, f["bold"], f["serif"]), **extra)
                if j == 0 and (bi > 0 or blk["cols"] > 1):              # 단이 바뀌는 문단에 단 정의
                    _hwpx_cols(doc, p, blk["cols"], _u0(fmt["gap"]))
                lv = v.get("_level") if not obj else None
                sid = heading_style(doc, lv) if lv else None
                p.element.set("styleIDRef", str(sid) if sid is not None else "0")   # add_paragraph 는 앞 문단 스타일을 물려받는다
                if obj:
                    if kind == "table":                  # §1.8 표 = 표 — 들어갈 폭 표, 칸 글 그대로
                        w = width
                        s = 1.0
                        tb = p.add_table(len(v), max(len(r) for r in v), width=_u(width))
                        _fill_table(tb, v)
                        try:
                            _shape_cells(tb, st.run(max(7.0, fmt["size"] - 1), 0, False, True), st.cell_para())
                        except Exception:
                            pass
                        _block(tb.element)
                        pic = tb
                    else:
                        data, w, h, fmt_ = v[0], v[1], v[2], v[3]
                        s = min(1.0, width / max(1.0, float(w)))
                        pic = p.add_picture(spill.add(doc, data, fmt_), width=_u(w * s), height=_u(h * s), treat_as_char=True)
                    cap = it[2] if len(it) > 2 else None
                    if cap:                              # 번역문 제목 → 그 그림의 한글 캡션(§1.7)
                        c = cap.get("cap") or {"kind": cap["src"]["kind"], "before": str(cap["row"].get("text", "")),
                                               "after": "", "label": cap["src"]["label"]}
                        value = cap.get("value") if cap.get("cap") else None
                        nt = cap_num_type(pic.element, c)          # 개체 종류와 다르면 번호를 글로(§1.8)
                        caption_el(doc, pic.element, cap["side"], w * s, 3.0, c, value, cap.get("note", ""),
                                   value is not None and nt is not None and cnt.restart(nt, value), cap_para or "0", "0")
        st.finish()
        _sync_manifest(doc)
        doc.save_to_path(part)
        spill.fill(part, str(dst))
    finally:
        spill.close()
        try:
            os.remove(part)
        except OSError:
            pass


def _locked(doc) -> bool:
    """열기 암호 PDF 면 번역 기억을 남기지 않는다(텍스트 창 SOT §11.8 — 번역창·Word 저장과 같다)."""
    try:
        return bool(doc.needs_pass)
    except Exception:
        return True


def run(ps, pages, src, key: str, opts: dict | None, tick, out_dir=None) -> Path:
    """한 파일 번역 → 결과 경로. `opts` = {"engine": "internal"|"external", "api": {"key","auth","model"}, "remember": bool}."""
    from viewer.text_word import collect_page_rows, translate_page_rows
    from viewer.convert import Cancelled, step_text
    opts = dict(opts or {})
    pages = list(pages)
    n = len(pages)
    total = 2 * n + 1
    doc_pages = ps.doc.page_count
    fix = (lambda pg, rows: ps.fix_rows(pg, rows)) if getattr(ps, "fixes", None) is not None else None

    def prog(d, t, label=""):
        tick(d, total, label)
        return True
    per_page = collect_page_rows(str(src), ps.doc, pages, omit_tables=True, fix_rows=fix,
                                 ocr_lookup=ps.ocr_text, words_lookup=ps.ocr_words, progress=prog, total=total)
    if per_page is None:
        raise Cancelled()
    pair = detect(per_page)
    if not pair:
        raise RuntimeError(tr(NOTHING))
    from viewer.convert import translate_layout as TL
    TL.annotate(ps, per_page)                              # §2.6.2 원문 모양 — 줄마다 굵기·바탕/돋움
    fmt = TL.measure(ps, per_page)                         # 쪽 크기·여백·단·글자 크기·머리말
    plan = TL.edge_plan(fmt)
    grids = {}
    if getattr(ps, "table_mode", "table") == "table":      # §1.8 표 = 표 — 칸 글을 같은 번역에 함께 보낸다
        per_page, grids = add_cells(ps, per_page)
    erows = TL.edge_rows(plan)                             # 머리말·꼬리말 글도 같은 번역에(§2.6.2)
    if erows and per_page:
        per_page[0] = (per_page[0][0], list(per_page[0][1]) + erows)
    skip = FIG_KINDS if opts.get("table_text", True) else FIG_KINDS + (CELL_KIND,)
    if opts.get("engine") == "external":
        tr_pages = translate_external(per_page, pair, opts.get("api") or {}, tick, n, total, doc_pages, skip=skip)
    else:
        try:
            tr_pages = translate_page_rows(per_page, pair, progress=prog, total=total, done0=n, doc_pages=doc_pages,
                                           remember=bool(opts.get("remember", not _locked(ps.doc))), skip_kinds=skip)
        except FileNotFoundError:
            raise RuntimeError(tr(NO_MODEL))
    if tr_pages is None:
        raise Cancelled()
    tick(2 * n, total, step_text("save"))
    from viewer.convert.structure import Headings
    per_page, _e = TL.split_edges(per_page)
    tr_pages, tr_edges = TL.split_edges(tr_pages)
    fmt["plan"] = TL.put_edges(plan, tr_edges)
    per_page, _orig = take_cells(per_page, grids)
    tr_pages, tr_grids = take_cells(tr_pages, grids)
    items = _items(ps, tr_pages, per_page, Headings(ps.doc, pages), tr_grids)   # 캡션·책갈피 제목(§1.7)은 원문 줄로 판정
    dst = out_path(src, key, target_lang(pair), out_dir)
    try:
        (write_docx if key == "tr_docx" else write_hwpx)(items, dst, fmt, target_lang(pair))
    except BaseException:
        try:
            if dst.exists():
                os.remove(dst)
        except OSError:
            pass
        raise
    from viewer.convert import untranslated               # §2.6.1(261205-50): 남은 원문 낱말 → 옆에 엑셀
    untranslated.after_translate(per_page, tr_pages, pair, dst)
    return dst
