# -*- coding: utf-8 -*-
"""쪽 블록 — 글 줄·표·그림을 쓰기 좋은 꼴로 (형식 변환 SOT §1·§3, 261014-14).

`page_blocks(ps, 쪽, join=)` 이 Word·HWPX 쓰기의 공통 입력이다.
- 글 줄은 `ps.lines`(텍스트 창 SOT §3 `page_lines` — 고침·스캔 쪽 OCR 반영) 그대로. `join=True` 면 문단으로 이은 줄(편집 가능),
  False 면 원본 줄(모양 그대로). 표 안 글은 빼고(`tables="omit"`) 표는 따로 블록이 된다.
- 줄의 굵기·세리프는 같은 쪽 글자 조각(`get_text("dict")`)에서 겹치는 것으로 읽는다.
- 그림은 쪽에 박힌 그림과 **선으로 그린 그림**(도표·그래프). 선 그림은 그 영역을 그려 그림 한 장으로 넣고, 영역 안에 든 글 줄은 뺀다.
  그림 제목처럼 영역 밖의 줄은 글이다(사용자 지시 261014-14 — "그림은 수정이 필요하지 않아. 그림제목은 텍스트").

블록은 dict — `kind`("line"/"table"/"image"), `rect`(x0, y0, x1, y1 pt, 위가 0). 차례는 읽는 차례(줄)이고, 표·그림은 그 자리 아래 첫 줄 앞에 끼운다.
"""
from __future__ import annotations

FIGURE_DPI = 200        # 선 그림·그대로 못 쓰는 그림을 그릴 때
IMG_MIN_PT = 4          # 이보다 작은 그림은 장식

SERIF_FILE = "batang.ttc"     # Windows 에 늘 있는 글꼴 — 문서에 쓰는 이름과 짝
SANS_FILE = "malgun.ttf"
SERIF_FACE = "바탕"            # 문서 안 글꼴 이름(화면 문구가 아니다)
SANS_FACE = "맑은 고딕"


from viewer.convert.math_eq import TOKEN_RE as _TOKEN_RE    # noqa: E402 — 수식 표지(§1.4)


# 261205-52(문서 인식 SOT): 표·그림 자리 판정은 viewer/page_regions 한 곳 — 아래 이름은 옛 호출·검사를 위해 다시 내보낸다
from viewer.page_regions import (  # noqa: E402,F401
    FIG_MIN_PT, FIG_MIN_PATHS, FIG_MAX_TEXT, FIG_TEXT_LINES, FIG_LINE_FRAC, FIG_MAX_CHARS, FIG_LABEL_CHARS, FIG_LABEL_GAP, CHART_TICKS, CHART_TICK_TOL, CHART_ALIGN, CHART_TICK_GAP, CHART_NEAR, CHART_MARK_GAP, CHART_PROSE_WORDS, CHART_PROSE_LINES, CHART_RUN_GAP, CHART_LABEL_CHARS, DIAG_BOXES, DIAG_BOX_MIN, DIAG_BOX_GAP, CHART_FILLS, CHART_EMPTY, GROUP_MAX_PATHS, BG_MIN_AREA,
    _area, _inter, _inside, drawn_figures, _beside_tables, _text_boxes, _words, _num, _even_run, _segments,
    axis_ticks, _runs, _prose, chart_table, _with_labels,
    page_drawings,   # 261205-64(점검 261205-61 M6): 표 칸·단 구분선도 쪽 그려진 개체를 한 번만 읽는다(종전 표마다·구역마다 get_drawings)
)
_figures = drawn_figures


def _span_styles(page) -> list:
    """`[(자리, 굵음, 세리프, 글자 수, 글)]` — 줄의 굵기·글꼴 갈래와 나란한 조각의 자리를 읽는 데만 쓴다."""
    out = []
    try:
        from viewer.text_extract2 import text_dict          # 261107-19: 그림을 풀지 않는다(응답성 SOT §6)
        d = text_dict(page, raw=False)
    except Exception:
        return out
    for b in d.get("blocks", []):
        for ln in b.get("lines", []) or []:
            for sp in ln.get("spans", []) or []:
                t = (sp.get("text") or "").strip()
                if not t:
                    continue
                if _TOKEN_RE.fullmatch(t):                 # 수식 표지(§1.4) — 글꼴(Helvetica)로 줄의 바탕/돋움을 정하지 않는다
                    out.append((tuple(sp.get("bbox", (0, 0, 0, 0))), False, True, 0, t))
                    continue
                bold, serif = font_kind(sp.get("font", ""), sp.get("flags", 0))
                out.append((tuple(sp.get("bbox", (0, 0, 0, 0))), bold, serif, len(t), t))
    return out


def _style_of(rects, spans, default_serif: bool):
    nb = ns = n = 0
    for r in rects:
        for bb, bold, serif, k, _t in spans:
            if bb[1] >= r[3] or bb[3] <= r[1] or bb[0] >= r[2] or bb[2] <= r[0]:
                continue
            n += k
            nb += k if bold else 0
            ns += k if serif else 0
    if not n:
        return False, default_serif
    return nb * 2 >= n, ns * 2 >= n


def _no_col_seps(page, regs, figs) -> list:
    """단 구분선으로 쓸 세로선만으로 된 선 그림은 그림이 아니다(§1.5)."""
    if not regs:
        return figs
    seps = [r for g in regs if multi(g) and any(col_lines(page, g)) for r in col_line_rects(page, g)]
    return [f for f in figs if not (seps and all(_inside(s, f) for s in seps) and (f[2] - f[0]) <= 2 * COL_LINE_PAD + 3)]


def _table_picture(page, o):
    """표 블록 → 그 자리를 그린 그림 블록(§1.8 '표 = 그림'). 못 그리면 None."""
    try:
        return {"kind": "image", "was": "table", "rect": o["rect"], "data": _render(page, o["rect"]), "fmt": "png"}
    except Exception:
        return None


def obj_kind(b) -> str:
    """캡션(§1.7)이 보는 개체 종류 — 그림으로 넣은 표는 표."""
    return b.get("was") or b.get("kind")


def _text_lines(ps, pg) -> list:
    """선 그림 판정(`_figures`)에 쓰는 글 줄 — 자리·글만."""
    return [{"rect": tuple(r["rect"]), "text": r.get("text", "")} for r in ps.lines(pg, tables="omit")
            if r.get("rect") and r.get("kind", "text") == "text" and str(r.get("text", "")).strip()]


def _chart_boxes(ps, pg) -> list:
    """표에서 도표로 빠진 자리(`PageSource.chart_boxes`, 261205-51) — 없는 원본(사진 등)은 빈 목록."""
    fn = getattr(ps, "chart_boxes", None)
    try:
        return fn(pg) if fn else []
    except Exception:
        return []


def flat_regions(ps, pg) -> list:
    """Word(pdf2docx) 사본에서 그림 한 장으로 바꿀 자리(§1.8) — 선 그림(도표) + 표 = 그림이면 표. [(사각형, 종류)]."""
    page = ps.doc.load_page(int(pg))
    tables = ps.tables(pg)
    regs = cover(ps.columns(pg) if hasattr(ps, "columns") else [], page.rect.width, page.rect.height)
    out = [(f, "figure") for f in _no_col_seps(page, regs, _figures(page, tables, _text_lines(ps, pg), _chart_boxes(ps, pg)))]
    if getattr(ps, "table_mode", "table") == "image":
        out += [(tuple(b), "table") for b, rows in tables if any(rows)]
    return out


def page_pictures(ps, pg) -> list:
    """쪽의 그림 블록(§1.8) — 선 그림(그린 한 장) + 박힌 사진(원본 바이트가 되면 원본). 문서 번역이 쓴다."""
    page = ps.doc.load_page(int(pg))
    tables = ps.tables(pg)
    regs = cover(ps.columns(pg) if hasattr(ps, "columns") else [], page.rect.width, page.rect.height)
    figs = _no_col_seps(page, regs, _figures(page, tables, _text_lines(ps, pg), _chart_boxes(ps, pg)))
    out = []
    for f in figs:
        try:
            out.append({"kind": "image", "rect": f, "data": _render(page, f), "fmt": "png", "drawn": True})
        except Exception:
            pass
    return out + _images(ps, page, figs)


def render_png(ps, pg, r) -> bytes:
    """그 쪽의 자리를 `FIGURE_DPI` 로 그린 PNG."""
    return _render(ps.doc.load_page(int(pg)), r)


def _render(page, r) -> bytes:
    import fitz
    pix = page.get_pixmap(clip=fitz.Rect(r), dpi=FIGURE_DPI, alpha=False)
    return pix.tobytes("png")


def _images(ps, page, figs) -> list:
    """쪽에 박힌 그림 → 블록. 바탕·장식·선 그림 안의 것은 뺀다(§1)."""
    import fitz
    out = []
    prect = page.rect
    parea = _area(tuple(prect))
    seen = set()
    try:
        # 자리·변환을 한 번에. xrefs=True 는 그림마다 풀어 해시를 내 느리다(실측 30쪽 3.9초) — xref 는 크기·색으로 짝짓는다
        infos = page.get_image_info()
        by_shape = {}
        for it in page.get_images(full=True):
            by_shape.setdefault((it[2], it[3], it[4]), []).append(it[0])     # (가로, 세로, bpc) → xref
    except Exception:
        return out
    # 261202-3: 쪽 그림을 조각(타일) 여럿으로 나눈 스캔 — 조각 하나하나는 작아 아래 바탕 규칙에 안 걸리고 OCR 글·수식을 덮었다.
    #   글자층 없는 쪽에서 그림들이 함께 쪽의 BG_MIN_AREA 이상을 덮으면 모두 바탕(§1 '바탕 그림은 넣지 않는다')
    ocr_page = False                                   # 그 쪽 글을 OCR 로 내는가(글자층 없음 + OCR 글 있음)
    try:
        from viewer.text_extract2 import has_text_layer
        tot = sum(_area(tuple(fitz.Rect(i.get("bbox") or (0, 0, 0, 0)) & prect)) for i in infos)
        ocr_page = (not has_text_layer(getattr(ps, "judge_doc", ps.doc), int(page.number))
                    and bool(ps.ocr_words(int(page.number))[0] or ps.ocr_text(int(page.number)).strip()))
        if tot >= BG_MIN_AREA * parea and ocr_page:
            return out                                 # 그 쪽 글을 OCR 로 낼 때만 — OCR 글 없는 그림 쪽(가상 프린터·사진→PDF)은 그림이 전부다
    except Exception:
        pass
    for info in infos:
        cand = by_shape.get((info.get("width"), info.get("height"), info.get("bpc")), [])
        xref = cand[0] if len(set(cand)) == 1 else 0            # 짝이 하나로 정해질 때만 원본 바이트 — 아니면 그 자리를 그린다
        rect = fitz.Rect(info.get("bbox") or (0, 0, 0, 0))
        m = fitz.Matrix(info.get("transform") or (1, 0, 0, 1, 0, 0))
        rr = rect & prect
        if rr.is_empty:
            continue
        r = (rr.x0, rr.y0, rr.x1, rr.y1)
        key = tuple(round(v, 1) for v in r)
        if key in seen:
            continue
        seen.add(key)
        if (r[2] - r[0]) < IMG_MIN_PT or (r[3] - r[1]) < IMG_MIN_PT:
            continue
        # 261211-42(§1.9 ⑦, 사용자 결정 Ⓓ): 쪽을 덮는 큰 그림(책 표지 등)은 OCR 글을 내는 스캔 쪽이 아니면 본문 그림 — 글 뒤로.
        #   되풀이 그림은 아래 `_is_bg` 가 배경으로 뺀다. 종전에는 늘 뺐다(표지 그림이 사라지거나 머리글 배경이 되었다)
        behind = _area(r) >= BG_MIN_AREA * parea
        if behind and ocr_page:
            continue
        if any(_inside(r, f) for f in figs):
            continue
        if _is_bg(ps, page.number, r):                 # 배경 기능으로 넣는 그림(§1.6) — 본문에 다시 넣지 않는다
            continue
        upright = abs(m.b) < 1e-3 and abs(m.c) < 1e-3 and m.a > 0 and m.d > 0 and rr == rect
        data, fmt = None, "png"
        if upright and xref > 0:
            try:
                img = ps.doc.extract_image(xref)
            except Exception:
                img = None
            ext = str((img or {}).get("ext", "")).lower()
            if img and img.get("image") and ext in ("png", "jpeg", "jpg") \
                    and not img.get("smask") and int(img.get("colorspace", 3) or 3) in (1, 3):
                data, fmt = img["image"], ("jpg" if ext != "png" else "png")
        if data is None:
            try:
                data = _render(page, r)
            except Exception:
                continue
        out.append({"kind": "image", "rect": r, "data": data, "fmt": fmt, "behind": behind})
    return out


def _split_pieces(text, rect, spans) -> list:
    """같은 줄에 벌어져 놓인 조각(텍스트 창 SOT §3.6 의 ` | ` 이음)을 원본 자리대로 다시 가른다 — 모양 그대로만.
    조각마다 그 글로 시작하는 글자 조각을 줄 안에서 찾고, 하나라도 못 찾으면 가르지 않는다."""
    parts = text.split(" | ")
    if len(parts) < 2:
        return [(text, rect)]
    cy = (rect[1] + rect[3]) / 2
    row = sorted((sp for sp in spans if sp[0][1] <= cy <= sp[0][3] and sp[0][0] >= rect[0] - 1 and sp[0][2] <= rect[2] + 1),
                 key=lambda sp: sp[0][0])
    xs, k = [], 0
    for part in parts:
        head = part.strip()
        m = _TOKEN_RE.search(head)                     # 수식 표지(§1.4) 앞까지만 — 표지 조각은 따로 있다
        if m and m.start() > 0:
            head = head[:m.start()].strip()
        head = head[:4]
        while k < len(row) and not row[k][4].startswith(head):
            k += 1
        if k >= len(row) or not head:
            return [(text, rect)]
        xs.append(k)
        k += 1
    out = []
    for n, (part, k) in enumerate(zip(parts, xs)):
        end = xs[n + 1] if n + 1 < len(xs) else len(row)
        x0 = row[k][0][0]
        x1 = max(sp[0][2] for sp in row[k:end])
        out.append((part, (x0, rect[1], x1, rect[3])))
    return out


TABLE_PT_DEFAULT = 9.0     # 표 안 글 크기를 못 잴 때
COL_LINE_TOL = 2.0         # 같은 세로선으로 보는 x 차(pt)


def h_spans(rows) -> list:
    """행마다 가로로 합칠 칸 `[(행, 시작 열, 끝 열)]` — pdfplumber 는 합친 칸의 나머지를 `None` 으로 준다(빈 칸은 `''`).
    내용 칸 바로 뒤에 이어지는 `None` 을 그 칸에 합친다(세로 합침과 갈리지 않을 때는 가로로 본다 — 글이 좁은 한 칸에 몰려
    표가 원본보다 길어졌다, 261014-30 표본 시험)."""
    out = []
    for ri, r in enumerate(rows):
        ci = 0
        while ci < len(r):
            if r[ci] is not None:
                cj = ci
                while cj + 1 < len(r) and r[cj + 1] is None:
                    cj += 1
                if cj > ci:
                    out.append((ri, ci, cj))
                ci = cj + 1
            else:
                ci += 1
    return out


def _row_heights(page, rect, nrows: int) -> list | None:
    """표 행 높이(pt) — 원본 가로선 자리로. 선 수가 행 수와 맞지 않으면 None(종전대로 고르게).
    고르게 나누면 내용이 많은 행(예: 첫 행 54 pt)이 제 몫보다 커져 표 전체가 원본보다 길어졌다(261014-30 표본 시험)."""
    x0, y0, x1, y1 = rect
    if nrows < 1 or y1 <= y0:
        return None
    ys = []
    try:
        for d in page_drawings(page):
            r = d["rect"]
            if r.height < 2 and r.width > 5 and y0 + COL_LINE_TOL < r.y0 < y1 - COL_LINE_TOL \
                    and r.x0 >= x0 - COL_LINE_TOL and r.x1 <= x1 + COL_LINE_TOL:
                ys.append(r.y0)
    except Exception:
        return None
    cuts = []
    for y in sorted(ys):
        if not cuts or y - cuts[-1] > COL_LINE_TOL:
            cuts.append(y)
    if len(cuts) != nrows - 1:
        return None
    edges = [y0] + cuts + [y1]
    return [b - a for a, b in zip(edges, edges[1:])]


def _col_widths(page, rect, rows) -> list | None:
    """표 열 너비(pt) — 원본 세로선 자리로, 없으면 열마다 가장 긴 글 너비의 비율로. 같은 너비로 나누면 긴 글 열이 좁아져
    줄이 더 꺾이고 표가 원본보다 길어져 쪽을 넘었다(261014-30 표본 시험 — 점검표)."""
    nc = max((len(r) for r in rows), default=0)
    x0, y0, x1, y1 = rect
    if nc < 1 or x1 <= x0:
        return None
    xs = []
    try:
        for d in page_drawings(page):
            r = d["rect"]
            if r.width < 2 and r.height > 5 and x0 + COL_LINE_TOL < r.x0 < x1 - COL_LINE_TOL \
                    and r.y0 >= y0 - COL_LINE_TOL and r.y1 <= y1 + COL_LINE_TOL:
                xs.append(r.x0)
    except Exception:
        xs = []
    cuts = []
    for x in sorted(xs):
        if not cuts or x - cuts[-1] > COL_LINE_TOL:
            cuts.append(x)
    if len(cuts) == nc - 1:
        edges = [x0] + cuts + [x1]
        return [b - a for a, b in zip(edges, edges[1:])]
    # 세로선이 맞지 않으면 글 너비 비율(긴 글은 줄을 꺾으니 가장 긴 낱말과 칸 글 너비의 사이)
    need = []
    for ci in range(nc):
        best = 0.0
        for r in rows:
            t = str(r[ci] or "") if ci < len(r) else ""
            for part in t.split("\n"):
                best = max(best, min(measure(part, 9.0, True) or len(part) * 4.5, (x1 - x0) * 0.6))
        need.append(max(best, 12.0))
    tot = sum(need)
    return [(x1 - x0) * v / tot for v in need]


def _size_in(page, rect) -> float:
    """영역 안 글의 가운데 크기(pt) — 표 칸 글을 원본 크기로 써야 표가 원본보다 커져 쪽을 넘지 않는다(261014-30 표본 시험)."""
    import statistics
    sizes = []
    try:
        from viewer.text_extract2 import text_dict
        for b in text_dict(page, raw=False, clip=rect).get("blocks", []):
            for ln in b.get("lines", []) or []:
                for sp in ln.get("spans", []) or []:
                    if str(sp.get("text", "")).strip():
                        sizes.append(float(sp.get("size") or 0))
    except Exception:
        pass
    sizes = [x for x in sizes if x > 0]
    return round(statistics.median(sizes) * 2) / 2 if sizes else TABLE_PT_DEFAULT


def page_blocks(ps, pg, *, join: bool, edges=None, regions=None) -> list:
    """쪽 하나의 블록 목록(읽는 차례). 형식 변환 SOT §1·§3.
    `edges` 에 list 를 주면 머리말·꼬리말 줄(§1.1 — 본문 블록에는 없다)을 굵기·세리프를 붙여 채운다.
    `regions` 에 list 를 주면 쪽 구역(다단 §1.5 — 쪽 전체를 덮게 채운 것, 다단이 없으면 빈 채로)을 채우고, 블록마다 `sect`·`col` 을 단다."""
    page = ps.doc.load_page(int(pg))
    raw_edges = [] if edges is not None else None
    rows = _lines_once(ps, pg, join, raw_edges)
    regs = cover(ps.columns(pg) if hasattr(ps, "columns") else [], page.rect.width, page.rect.height)
    if regions is not None:
        regions.extend(regs)
    tables = ps.tables(pg)
    spans = _span_styles(page)
    serif_n = sum(k for _b, _bo, se, k, _t in spans if se)
    all_n = sum(k for _b, _bo, _se, k, _t in spans)
    default_serif = (serif_n * 2 >= all_n) if all_n else True
    colors = _span_colors(page)                     # 261211-42(§1.9 ⑥): 줄 글자 색
    for e in raw_edges or ():
        e = dict(e)
        e["bold"], e["serif"] = _style_of([tuple(e["rect"])], spans, default_serif)
        e["color"] = color_of([tuple(e["rect"])], colors)
        e["pw"], e["ph"] = float(page.rect.width), float(page.rect.height)
        edges.append(e)
    lines = []
    for r in rows:
        text = r.get("text", "")
        if r.get("kind", "text") != "text" or not str(text).strip():     # 표 자리 표시 줄 — 표는 표 블록으로
            continue
        rect = tuple(r["rect"]) if r.get("rect") else None
        size = float(r.get("size") or 0) or (((rect[3] - rect[1]) / 1.25) if rect else 10.0)
        pieces = _split_pieces(text, rect, spans) if (not join and rect) else [(text, rect)]
        for ptext, prect in pieces:
            rects = [prect] if prect and len(pieces) > 1 else                 [tuple(x) for x in (r.get("rects") or ([rect] if rect else []))]
            bold, serif = _style_of(rects, spans, default_serif)
            lines.append({"kind": "line", "rect": prect, "rects": rects, "text": ptext, "style": r.get("style", "body"),
                          "size": max(4.0, size), "bold": bold, "serif": serif, "color": color_of(rects, colors)})
    figs = _no_col_seps(page, regs, _figures(page, tables, lines, _chart_boxes(ps, pg)))
    if figs:
        lines = [ln for ln in lines if not (ln["rect"] and any(_inside(ln["rect"], f) for f in figs))]
    objs = [{"kind": "table", "rect": tuple(b), "rows": [list(x) for x in rows_ if x], "size": _size_in(page, tuple(b)),
             "cols": _col_widths(page, tuple(b), [list(x) for x in rows_ if x]),
             "heights": _row_heights(page, tuple(b), len([x for x in rows_ if x]))}
            for b, rows_ in tables]
    objs = [o for o in objs if o["rows"]]
    if getattr(ps, "table_mode", "table") == "image":      # 261205-49(§1.8): 표 = 그림 한 장, 캡션 번호 종류는 표(`was`)
        objs = [_table_picture(page, o) for o in objs]
        objs = [o for o in objs if o is not None]
    for f in figs:
        try:
            objs.append({"kind": "image", "rect": f, "data": _render(page, f), "fmt": "png"})
        except Exception:
            pass
    objs += _images(ps, page, figs)
    objs.sort(key=lambda o: (o["rect"][1], o["rect"][0]))
    # 표·그림은 그 자리 아래(가로가 겹치는) 첫 줄 앞에 — 2단 쪽에서도 그 단 안에 들어간다
    out = list(lines)
    for o in objs:
        x0, y0, x1, _y1 = o["rect"]
        at = len(out)
        for k, b in enumerate(out):
            br = b.get("rect")
            if b["kind"] == "line" and br and br[1] >= y0 - 1 and br[0] < x1 and br[2] > x0:
                at = k
                break
        out.insert(at, o)
    if regs:
        for b in out:
            b["sect"], b["col"] = place(b.get("rect"), regs)
    return out


# ---- 글자 너비 재기(모양 그대로의 자간) --------------------------------------
import threading
_TLS = threading.local()        # PyMuPDF 개체는 만든 스레드에서만(응답성 SOT §4 ⑤)


def _font(serif: bool):
    key = SERIF_FILE if serif else SANS_FILE
    _FONTS = _TLS.__dict__.setdefault("fonts", {})
    if key not in _FONTS:
        f = None
        try:
            import os
            import fitz
            p = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", key)
            if os.path.exists(p):
                f = fitz.Font(fontfile=p)
        except Exception:
            f = None
        _FONTS[key] = f
    return _FONTS[key]


def measure(text: str, size: float, serif: bool):
    """그 글꼴로 잰 너비(pt). 글꼴 파일이 없으면 None — 자간을 맞추지 않는다."""
    f = _font(serif)
    if f is None:
        return None
    try:
        return float(f.text_length(text, fontsize=size))
    except Exception:
        return None


def measure_fit(text: str, size: float, serif: bool):
    """쪽 맞춤(§1.2)용 너비 — 결과 글꼴에 없는 글자(`‧`·`➊`·`｢` …)는 다른 글꼴로 그려지므로 **전각(글자 크기)** 으로 친다.
    모자라게 재면 줄이 꺾여 쪽이 넘는다(261113-3 별첨4 실측). 글꼴 파일이 없으면 None."""
    f = _font(serif)
    m = measure(text, size, serif)
    if f is None or m is None:
        return m
    try:
        miss = {c: max(0.0, size - f.text_length(c, fontsize=size)) for c in set(text) if not f.has_glyph(ord(c))}
        return m + sum(miss.get(c, 0.0) for c in text)
    except Exception:
        return m


def font_kind(name: str, flags: int = 0) -> tuple:
    """글꼴 이름·PyMuPDF 플래그 → (굵음, 세리프). 변환이 글꼴 갈래를 정하는 한 곳(HWPX 줄·Word 글꼴 바꾸기 — 형식 변환 SOT §1.2)."""
    fl = int(flags or 0)
    name = str(name or "").lower()
    bold = bool(fl & 16) or "bold" in name or name.endswith(",b") or "-b" in name[-3:]
    serif = bool(fl & 4) or any(k in name for k in ("batang", "myeongjo", "myungjo", "times", "serif", "명조", "바탕"))
    if any(k in name for k in ("gothic", "dotum", "gulim", "arial", "helvetica", "sans", "고딕", "돋움", "굴림")):
        serif = False
    return bold, serif


# ---- 쪽 맞춤(형식 변환 SOT §1.2, 261113-3) --------------------------------------------
FIT_SPACING_MIN = -0.10    # ① 자간으로 줄일 수 있는 너비(원본 너비에 대한 비율)
FIT_LINE_MIN = 1.0         # ② 줄 간격 하한(글자 크기의 배)
FIT_SIZE_MIN_PT = 7.0      # PowerPoint 글이 숨지 않게 줄일 때의 하한(pt, `pptx_writer._no_overlap_size` §1.3) — 쪽 맞춤은 글자 크기를 줄이지 않는다(§1.9 ④)
FIT_FILL = 0.95            # 이은 문단의 줄이 평균으로 차는 비율(줄 끝에서 낱말이 넘어가 남는 자리)


def fit_plan(width: float, n_rows: int, avail: float, size: float, pitch: float | None = None, indent: float = 0.0) -> dict:
    """문단 하나를 원본 줄 수(`n_rows`) 안에 넣는 계획 — 자간 → 줄 간격(사용자 결정, §1.2). 글자 크기는 줄이지 않는다(261211-42 §1.9 ④ —
    `scale` 은 늘 1, 걸이·쓰기가 읽는 자리만 남김). 둘로 모자라면 그대로 넘친다(글을 버리지 않는다).

    `width` = 결과 글꼴로 잰 문단 글 너비(pt, 자간 0 — `measure_fit`), `avail` = 문단 너비, `pitch` = 원본 줄 간격(이은 문단만 —
    끊은 한 줄은 None), `indent` = 첫 줄 들여쓰기(양수) 또는 내어쓰기(음수)의 크기 — 그만큼 어느 한 줄이 짧다.
    반환 `{"shrink": 너비를 줄인 비율(≤0, 자간 몫), "pitch": 줄 간격 또는 None, "scale": 글자 크기 배율, "rows": 어림 줄 수}`."""
    n = max(1, int(n_rows))
    out = {"shrink": 0.0, "pitch": pitch, "scale": 1.0, "rows": n}
    if not width or width <= 0 or not avail or avail <= 0:
        return out
    joined = pitch is not None and n > 1
    ind = float(indent or 0.0)
    first_w = (avail - max(0.0, ind)) * FIT_FILL               # 들여쓰기면 첫 줄이 짧고
    rest_w = max(1.0, (avail - max(0.0, -ind)) * FIT_FILL)     # 내어쓰기면 둘째 줄부터 짧다
    cap = first_w + (n - 1) * rest_w if joined else avail

    def rows(w):
        if joined:
            import math
            return 1 if w <= first_w else 1 + max(1, math.ceil((w - first_w) / rest_w - 1e-9))
        return 1 if w <= avail + 1e-6 else 2
    if width <= cap:
        out["rows"] = rows(width)
        return out
    shrink = max(FIT_SPACING_MIN, cap / width - 1.0)           # ① 자간
    out["shrink"] = shrink
    w1 = width * (1.0 + shrink)
    if w1 <= cap + 1e-6:
        out["rows"] = rows(w1)
        return out
    smin = 1.0      # 261211-42(§1.9 ④, 사용자 결정 Ⓒ): 글자 크기는 줄이지 않는다 — 종전 ③ 글자 크기 하한(원본 85 %·7 pt)을 없앴다
    if not joined:                                             # 끊은 한 줄 — 줄 간격이 없어 그대로
        out["scale"] = max(smin, min(1.0, cap / w1))
        out["rows"] = rows(w1 * out["scale"])
        return out
    floor = size * FIT_LINE_MIN
    total = n * pitch                                          # 원본 문단 높이
    s = 1.0
    while True:                                                # ② 줄 간격(smin = 1 이라 글자 크기는 그대로)
        r = rows(w1 * s)
        p = min(pitch, total / r)
        if p >= floor * s - 1e-6 or s <= smin + 1e-9:
            out.update(pitch=max(p, floor * s), scale=s, rows=r)
            return out
        s = max(smin, round(s - 0.01, 2))


def join_groups(ps, pg, lines) -> list:
    """텍스트 창이 이은 줄 묶음(형식 변환 SOT §1 'HWPX 편집 가능', 261113-3) — `lines` 는 `page_blocks(join=False)` 의 줄 블록.
    반환: `[(이은 글, [줄 블록 …])]`(위에서 아래, 둘 이상만). 원본 줄 상자의 가운데가 이은 줄의 `rects` 안에 드는 것끼리 —
    이은 줄의 상자마다 줄 블록이 하나 이상 있어야 한다(아니면 글이 두 번 나온다)."""
    try:
        rows = ps.lines(pg, tables="omit", join=True)
    except Exception:
        return []
    out, used = [], set()
    for r in rows:
        rects = [tuple(x) for x in (r.get("rects") or [])]
        if len(rects) < 2 or r.get("kind", "text") != "text":
            continue
        grp, every = [], True
        for rc in rects:
            got = [b for b in lines if b.get("rect") and id(b) not in used
                   and rc[0] - 1 <= (b["rect"][0] + b["rect"][2]) / 2 <= rc[2] + 1
                   and rc[1] - 1 <= (b["rect"][1] + b["rect"][3]) / 2 <= rc[3] + 1]
            every = every and bool(got)
            grp += got
        if every and len(grp) >= 2:
            used.update(id(b) for b in grp)
            out.append((str(r.get("text", "")), sorted(grp, key=lambda b: (b["rect"][1], b["rect"][0]))))
    return out


# ---- 머리말·꼬리말(§1.1) -----------------------------------------------------
def page_edges(ps, pg) -> list:
    """쪽 하나의 머리말·꼬리말 줄만(굵기·세리프·쪽 너비 붙임) — 블록이 필요 없는 Word 모양 그대로(§4.1)가 쓴다."""
    page = ps.doc.load_page(int(pg))
    raw = []
    ps.lines(pg, tables="off", join=False, edges=raw)
    if not raw:
        return []
    spans = _span_styles(page)
    all_n = sum(k for _b, _bo, _se, k, _t in spans)
    default_serif = (sum(k for _b, _bo, se, k, _t in spans if se) * 2 >= all_n) if all_n else True
    out = []
    for e in raw:
        e = dict(e)
        e["bold"], e["serif"] = _style_of([tuple(e["rect"])], spans, default_serif)
        e["pw"], e["ph"] = float(page.rect.width), float(page.rect.height)
        out.append(e)
    return out


# ---- 표·그림의 글 피하기(형식 변환 SOT §1.11, 261211-45) -----------------------------------------
FULL_WIDTH_SHARE = 0.6     # 본문 폭의 이 비율 이상인 표·그림은 '자리차지'(위아래로만 글), 그보다 좁으면 '어울림'(옆에도 글) — 사용자 결정


def chapter_start(ps, pg, heads) -> bool:
    """줄잇기의 새 장(§1.11, 사용자 결정 '맨 윗 단계 제목') — 그 쪽 본문의 첫 두 줄 가운데 맨 윗 단계 제목이 있으면.
    HWPX·Word 줄잇기가 같이 쓴다(`structure.Headings.chapter` — 책갈피, 없으면 번호 제목 1단계)."""
    if heads is None:
        return False
    try:
        rows = [r for r in ps.lines(pg, tables="omit") if r.get("rect") and r.get("kind", "text") == "text"]
    except Exception:
        return False
    rows.sort(key=lambda r: (r["rect"][1], r["rect"][0]))
    for r in rows[:2]:
        if heads.chapter(pg, str(r.get("text", "")), size=r.get("size"), bold=r.get("bold"), title=r.get("style") == "title"):
            return True
    return False


def carry_text(ps, prev_pg, pg):
    """앞 쪽 마지막 줄에서 이어지는 다음 쪽 첫 줄이면 `(앞 줄 글, 이은 글, 다음 쪽 첫 줄 글)`, 아니면 None —
    판정은 텍스트 창 SOT §3.7.12 `page_carry` 그대로(Word 저장·단어장 글과 한 규칙, §1.11). HWPX·Word 줄잇기가 같이 쓴다."""
    import copy
    from viewer.text_extract2 import page_carry
    try:
        a = [dict(r) for r in ps.lines(prev_pg, tables="omit", join=True)]
        b = [dict(r) for r in ps.lines(pg, tables="omit", join=True)]
    except Exception:
        return None
    if not a or not b:
        return None
    ta, tb = str(a[-1].get("text") or ""), str(b[0].get("text") or "")
    aa, bb = copy.deepcopy(a), copy.deepcopy(b)
    if not page_carry(aa, bb):
        return None
    return ta, str(aa[-1].get("text") or ""), tb


def wrap_of(obj_w: float, body_w: float) -> str:
    """표·그림의 글 피하기 — `TOP_AND_BOTTOM`(자리차지) 또는 `SQUARE`(어울림). 한글 `textWrap` 이름 그대로, Word 는 `wrapTopAndBottom`·`wrapSquare`."""
    return "TOP_AND_BOTTOM" if body_w <= 0 or obj_w >= FULL_WIDTH_SHARE * body_w else "SQUARE"


NUM_TOKEN = "\x00#\x00"        # 틀 안의 쪽 번호 자리(쓰기에서 쪽 번호 필드로 바꾼다)


EDGE_SNAP = 0.06        # 글 영역 너비의 이 비율 안이면 가운데·오른쪽 끝에 맞춘 것으로 본다


def compose(ln, tpw: float, left: float, right: float, *, spaces: bool = False) -> tuple:
    """머리말·꼬리말 한 줄 → (글, 맞춤, 들여쓰기 pt) — 대상 문서의 쪽 너비 `tpw`, 글 영역 [left, right] 에 맞춘다(§1.1).

    원본 자리를 쪽 너비 비율로 옮겨, 가운데면 CENTER, 오른쪽 끝이면 RIGHT, 그 밖은 LEFT + 들여쓰기.
    조각이 둘 이상이면 LEFT 에 사이를 빈칸으로 벌린다. `spaces=True` 면 들여쓰기도 빈칸으로(문단 들여쓰기를 줄 수 없는 곳)."""
    pieces, size, serif = ln["pieces"], ln["size"], ln["serif"]
    k = tpw / max(1.0, float(ln.get("pw") or tpw))
    w = max(1.0, right - left)
    sp = measure(" ", size, serif) or size * 0.3
    x0, x1 = pieces[0][0] * k, pieces[-1][1] * k
    if len(pieces) == 1:
        text = pieces[0][2]
        if abs((x0 + x1) / 2 - (left + right) / 2) <= w * EDGE_SNAP:
            return text, "CENTER", 0.0
        if abs(x1 - right) <= w * EDGE_SNAP:
            return text, "RIGHT", 0.0
    else:
        text = pieces[0][2]
        for prev, cur in zip(pieces, pieces[1:]):
            gap = (cur[0] - prev[1]) * k
            text += " " * max(1, min(200, int(round(gap / max(0.5, sp))))) + cur[2]
    indent = max(0.0, x0 - left)
    if spaces and indent > 0:
        return " " * min(200, int(round(indent / max(0.5, sp)))) + text, "LEFT", 0.0
    return text, "LEFT", indent


def number_only(text: str, token: str | None = None):
    """줄이 쪽 번호뿐인가(`12`·`- 12 -`·`—12—`) → 양옆 글자(`"-"` 또는 `""`), 아니면 None (§1.1 — 한글 '쪽 번호 매기기' 로).
    `token` 을 주면 숫자 대신 그 자리 표시(`NUM_TOKEN`)를 찾는다."""
    import re
    num = re.escape(token) if token else r"\d{1,5}"
    m = re.match(r"^\s*([-–—]?)\s*" + num + r"\s*([-–—]?)\s*$", str(text or ""))
    if not m:
        return None
    return "-" if (m.group(1) or m.group(2)) else ""


EDGE_PARITY_MIN = 0.8      # 홀·짝 머리말·꼬리말로 나누는 데 필요한, 그 쪽들 가운데 같은 틀의 비율


def edge_plan(per_page: dict) -> dict:
    """쪽별 머리말·꼬리말 줄 `{쪽: [줄]}` → 문서 하나의 틀(편집 가능용, §1.1).

    - 쪽 번호: 줄 안 숫자 중 '쪽 번호 − 쪽 위치' 가 두 쪽 이상에서 같은 것 → `NUM_TOKEN`(쓰기에서 쪽 번호 필드).
    - 틀은 쪽 번호를 바꾼 글로 견주어 가장 흔한 것. 홀·짝 쪽(인쇄 번호 기준)의 틀이 다르면 따로 둔다.
    반환 `{"head"|"foot": {"BOTH"|"ODD"|"EVEN": [줄]}, "start": 첫 쪽의 인쇄 번호 또는 None}`.
    쪽 번호뿐인 줄은 `number_only(…, NUM_TOKEN)` 으로 가린다 — 한글은 그 줄을 '쪽 번호 매기기' 로 넣는다."""
    import re
    from collections import Counter
    votes = Counter()
    for pg, lines in per_page.items():
        for ln in lines:
            for n in set(re.findall(r"(?<!\w)\d+(?!\w)", ln["text"])):      # 낱말에 붙은 수(`제1장`)는 쪽 번호가 아니다(261211-45)
                if len(n) <= 5:
                    votes[int(n) - int(pg)] += 1
    off = None
    if votes:
        o, c = votes.most_common(1)[0]
        if c >= 2:
            off = o
    plan = {"head": {}, "foot": {}, "start": None}
    if off is not None and per_page:
        plan["start"] = min(per_page) + off

    def templ(pg, ln):
        pieces = []
        for x0, x1, t in ln["pieces"]:
            if off is not None:
                t = re.sub(r"(?<!\w)%d(?!\w)" % (int(pg) + off), NUM_TOKEN, t, count=1)
            pieces.append((x0, x1, t))
        return dict(ln, pieces=pieces)

    for where in ("head", "foot"):
        by_parity = {0: Counter(), 1: Counter()}
        sample = {}
        for pg, lines in sorted(per_page.items()):
            mine = [templ(pg, ln) for ln in lines if ln["where"] == where]
            if not mine:
                continue
            key = tuple(" ".join(p[2] for p in ln["pieces"]) for ln in mine)
            num = (int(pg) + (off or 0)) % 2
            by_parity[num][key] += 1
            sample.setdefault(key, mine)
        tops = {k: c.most_common(1)[0][0] for k, c in by_parity.items() if c}
        if not tops:
            continue
        # 홀·짝이 '정말' 다른가 — 쪽마다 틀이 바뀌는 묶은 문서(표본 시험 S4: 문서 셋을 이은 PDF)에서 우연히 갈린 것을
        #   홀·짝으로 읽어 머리말이 쪽마다 엇갈렸다(261014-30). 홀·짝 각각 그 틀이 EDGE_PARITY_MIN 이상·두 쪽 이상일 때만
        steady = all(sum(c.values()) >= 2 and c[tops[k]] >= EDGE_PARITY_MIN * sum(c.values())
                     for k, c in by_parity.items() if c)
        if len(tops) == 2 and tops[0] != tops[1] and steady:
            plan[where]["EVEN"] = sample[tops[0]]
            plan[where]["ODD"] = sample[tops[1]]
        else:
            allc = by_parity[0] + by_parity[1]
            plan[where]["BOTH"] = sample[allc.most_common(1)[0][0]]
    return plan


# ---- 배경(형식 변환 SOT §1.6, 261203-2) -----------------------------------------------------
BG_REPEAT_MIN = 0.5        # 변환하는 쪽의 이만큼 이상(두 쪽 이상)에 같은 자리로 나오는 그림은 배경
BG_POS_TOL = 3.0           # 같은 자리로 보는 네 변 차(pt)
BG_IMG_CACHE = 8           # 배경 그림 바이트를 기억하는 수(최근 것) — 쪽 수만큼 쥐지 않게(261204-4)


def _bg_bytes(doc, xref: int):
    """배경 그림 바이트 — jpg·png 원본(투명 없음)은 그대로, 아니면 PNG 로. 못 꺼내면 None."""
    import fitz
    try:
        img = doc.extract_image(xref)
        ext = str((img or {}).get("ext", "")).lower()
        if img and img.get("image") and ext in ("png", "jpeg", "jpg") and not img.get("smask"):
            return img["image"], ("jpg" if ext != "png" else "png")
        pix = fitz.Pixmap(doc, xref)
        if pix.n - pix.alpha >= 4:
            pix = fitz.Pixmap(fitz.csRGB, pix)
        return pix.tobytes("png"), "png"
    except Exception:
        return None


def bg_image(ps, b):
    """배경 항목 `b`(`backgrounds` 의 것)의 그림 `(바이트, 형식)` — 쓰는 때 꺼낸다(§1.6 메모리, 261204-4). 최근 `BG_IMG_CACHE` 개만
    기억한다(되풀이 로고는 한 번). 못 꺼내면 None."""
    from collections import OrderedDict
    cache = getattr(ps, "_bg_img", None)
    if cache is None:
        cache = OrderedDict()
        try:
            ps._bg_img = cache
        except Exception:
            pass
    xref = int(b["xref"])
    if xref in cache:
        cache.move_to_end(xref)
        return cache[xref]
    got = _bg_bytes(ps.doc, xref)
    cache[xref] = got
    while len(cache) > BG_IMG_CACHE:
        cache.popitem(last=False)
    return got


def backgrounds(ps, pages) -> dict:
    """쪽마다 배경 그림 `{쪽: [{"rect","fmt","xref","key"}]}`(§1.6) — 바이트는 `bg_image` 로 쓰는 때 꺼낸다(261204-4) — 되풀이 그림(같은 xref·같은 자리가 쪽의 `BG_REPEAT_MIN` 이상·두 쪽 이상)과
    글자층 있는 쪽의 바탕 그림(`BG_MIN_AREA` 이상). 글자층 없는 쪽(스캔·이미지)은 넣지 않는다 — 그 쪽 그림은 종전대로(§1·§1.4).
    결과는 `ps` 에 두고(`ps._bg`) 본문 그림(`_images`)이 그 그림을 빼는 데 쓴다."""
    cached = getattr(ps, "_bg", None)
    if cached is not None:
        return cached
    import math
    from viewer.text_extract2 import has_text_layer
    seen = {}            # (xref, 둥근 자리) → 쪽 목록
    per = {}
    for pg in pages:
        try:
            if not has_text_layer(getattr(ps, "judge_doc", ps.doc), int(pg)):
                continue
            page = ps.doc.load_page(int(pg))
            parea = _area(tuple(page.rect))
            mine = set()
            for it in page.get_images(full=True):
                xref = int(it[0])
                for r in page.get_image_rects(xref):
                    r = r & page.rect
                    if r.is_empty or r.width < IMG_MIN_PT or r.height < IMG_MIN_PT:
                        continue
                    key = (xref, tuple(int(round(v / BG_POS_TOL)) for v in (r.x0, r.y0, r.x1, r.y1)))
                    if key in mine:
                        continue
                    mine.add(key)
                    seen.setdefault(key, []).append(int(pg))
                    per.setdefault(int(pg), []).append((key, (r.x0, r.y0, r.x1, r.y1), _area((r.x0, r.y0, r.x1, r.y1)) >= BG_MIN_AREA * parea))
        except Exception:
            continue
    need = max(2, int(math.ceil(BG_REPEAT_MIN * max(1, len(pages)))))
    out, fmt = {}, {}
    for pg, items in per.items():
        for key, rect, big in items:
            if len(seen.get(key, ())) < need:          # 261211-42(§1.9 ⑦): 되풀이 그림만 배경 — 안 되풀이 큰 그림은 본문 그림(`_images`)
                continue
            if key[0] not in fmt:                       # 꺼낼 수 있나 한 번 본다 — 바이트는 쥐지 않는다(261204-4)
                got = bg_image(ps, {"xref": key[0]})
                fmt[key[0]] = got[1] if got else None
            if fmt[key[0]] is None:
                continue
            out.setdefault(pg, []).append({"rect": rect, "fmt": fmt[key[0]], "xref": key[0],
                                           "key": "%d@%s" % (key[0], ",".join(map(str, key[1])))})
    try:
        ps._bg = out
    except Exception:
        pass
    return out


def _is_bg(ps, pg: int, r) -> bool:
    """본문 그림 자리 `r` 가 그 쪽 배경(§1.6)으로 넣은 그림인가."""
    for b in (getattr(ps, "_bg", None) or {}).get(int(pg), ()):
        if all(abs(a - c) <= BG_POS_TOL for a, c in zip(b["rect"], r)):
            return True
    return False


# ---- 다단 구역(형식 변환 SOT §1.5, 261203-2) ------------------------------------------------
COL_LINE_MIN = 0.6         # 단 사이 세로선을 단 구분선으로 보는 길이(구역 높이에 대한 비율)
COL_LINE_PAD = 2.0         # 단 사이 빈 곳의 여유(pt) — 선이 단 끝에 붙어 있어도


def cover(regions, w: float, h: float) -> list:
    """구역 사이·위·아래의 빈 곳을 1단 구역으로 채워 쪽 전체를 덮는다 — 다단 구역 밖 줄(제목·꼬리 글)이 단에 끌려가지 않게."""
    if not regions:
        return []
    out, y = [], 0.0
    for g in regions:
        if g["y0"] > y + 0.5:
            out.append({"y0": y, "y1": g["y0"], "cols": [[0.0, float(w)]]})
        out.append(dict(g, y0=max(y, g["y0"])))
        y = max(y, g["y1"])
    if y < h - 0.5:
        out.append({"y0": y, "y1": float(h), "cols": [[0.0, float(w)]]})
    # 이웃한 1단 구역은 하나로 — 머리 상자(`head`, 테두리 숨긴 1칸 표 — §1.5, 261204-21)는 따로 둔다
    merged = []
    for g in out:
        if merged and not multi(g) and not multi(merged[-1]) and not g.get("head") and not merged[-1].get("head"):
            merged[-1] = dict(merged[-1], y1=g["y1"])
        else:
            merged.append(g)
    return merged


def word_regions(ps, pg) -> list:
    """Word(pdf2docx 고침 10)에 넘길 쪽 구역 — 쪽 전체를 덮게 채우고 다단 구역에 단 구분선(`sep`). 다단이 없으면 `[]`(pdf2docx 판정 그대로)."""
    regs = ps.columns(pg) if hasattr(ps, "columns") else []
    if not regs:
        return []
    page = ps.doc.load_page(int(pg))
    out = []
    for g in cover(regs, page.rect.width, page.rect.height):
        head = bool(g.get("head"))
        g = {"y0": float(g["y0"]), "y1": float(g["y1"]), "cols": [[float(a), float(b)] for a, b in g["cols"]]}
        if head:                                  # 머리 상자 — Word 에 테두리 숨긴 1칸 표(§1.5, 고침 11)
            g["head"] = True
        if multi(g):
            g["sep"] = any(col_lines(page, g))
        out.append(g)
    return out


def place(rect, regions) -> tuple:
    """상자 → (구역 번호, 단 번호). 구역은 가운데 높이로(벗어나면 가까운 구역), 단은 가운데 x 로(단 사이면 가까운 단).
    구역이 없으면 (-1, 0) — 종전대로 쪽 하나."""
    if not regions or not rect:
        return (-1, 0)
    cy = (rect[1] + rect[3]) / 2
    si = next((i for i, g in enumerate(regions) if g["y0"] <= cy < g["y1"]), None)
    if si is None:
        si = min(range(len(regions)), key=lambda i: min(abs(cy - regions[i]["y0"]), abs(cy - regions[i]["y1"])))
    cols = regions[si].get("cols") or []
    if len(cols) < 2:
        return (si, 0)
    cx = (rect[0] + rect[2]) / 2
    ci = next((k for k, c in enumerate(cols) if c[0] <= cx <= c[1]), None)
    if ci is None:
        ci = min(range(len(cols)), key=lambda k: min(abs(cx - cols[k][0]), abs(cx - cols[k][1])))
    return (si, ci)


def multi(region) -> bool:
    return len((region or {}).get("cols") or []) >= 2


def col_lines(page, region) -> list:
    """다단 구역의 단 사이마다 원본 세로선이 있는가 `[bool]`(단 수 − 1개) — 있으면 단 구분선(§1.5)."""
    cols = region.get("cols") or []
    out = []
    try:
        draws = [d["rect"] for d in page_drawings(page)]
    except Exception:
        draws = []
    need = COL_LINE_MIN * max(1.0, region["y1"] - region["y0"])
    for a, b in zip(cols, cols[1:]):
        lo, hi = a[1] - COL_LINE_PAD, b[0] + COL_LINE_PAD
        hit = sum(max(0.0, min(r.y1, region["y1"]) - max(r.y0, region["y0"]))
                  for r in draws if r.width <= 3 and lo <= (r.x0 + r.x1) / 2 <= hi)
        out.append(hit >= need)
    return out


def col_line_rects(page, region) -> list:
    """단 구분선으로 쓴 원본 세로선 상자들 — 선 그림으로 따로 넣지 않게(§1.5)."""
    cols = region.get("cols") or []
    out = []
    try:
        draws = [d["rect"] for d in page_drawings(page)]
    except Exception:
        return out
    for a, b in zip(cols, cols[1:]):
        lo, hi = a[1] - COL_LINE_PAD, b[0] + COL_LINE_PAD
        out += [(r.x0, r.y0, r.x1, r.y1) for r in draws
                if r.width <= 3 and lo <= (r.x0 + r.x1) / 2 <= hi and r.y1 > region["y0"] and r.y0 < region["y1"]]
    return out


def col_spans(region, left: float, right: float) -> list:
    """다단 구역의 단마다 (시작 x, 끝 x) — 첫 단은 글 영역 왼쪽 `left` 부터, 끝 단은 `right` 까지, 사이는 원본 단 끝(§1.5).
    단 사이 간격 = 다음 단 시작 − 앞 단 끝(음수면 0)."""
    cols = [list(c) for c in region.get("cols") or []]
    if not cols:
        return [(left, right)]
    # 첫 단 시작·끝 단 끝 = 글 영역(쪽 여백) 끝 — 한글은 단 너비 몫을 글 영역 너비에 곱한다. 원본 단 끝(540)이 글 영역 끝(469)보다
    #   넓은 채로 몫을 내면 오른쪽 단이 42 pt 왼쪽에 놓였다(261203-2 한글 대조)
    cols[0][0] = left
    cols[-1][1] = right
    out = []
    for k, c in enumerate(cols):
        x0 = max(c[0], out[-1][1]) if out else c[0]
        x0 = min(x0, right - 1.0 * (len(cols) - k))
        out.append((x0, max(x0 + 1.0, min(c[1], right) if k + 1 < len(cols) else right)))
    return out


# ---- 모양 그대로의 줄 묶음(HWPX·PPTX 공용, 형식 변환 SOT §1) ------------------------------
GAP_SPACES_MAX = 60        # 나란한 줄 사이를 벌리는 빈칸 수 상한
BAND_OVERLAP = 0.3         # 나란한 줄로 묶는 세로 겹침(낮은 줄 높이에 대한 비율)


def bands(lines) -> list:
    """같은 높이에 나란히 놓인 줄을 한 묶음으로(2단·칸 맞춤). 위에서 아래 차례."""
    pos = sorted((b for b in lines if b.get("rect")), key=lambda b: ((b["rect"][1] + b["rect"][3]) / 2, b["rect"][0]))
    bands = []
    for b in pos:
        cy = (b["rect"][1] + b["rect"][3]) / 2
        if bands:
            last = bands[-1]
            lcy = (last[0]["rect"][1] + last[0]["rect"][3]) / 2
            tol = 0.4 * min(b["size"], last[0]["size"])
            # 261014-30(표본 시험 — 2단 논문): 단마다 줄 높이가 몇 pt 어긋나면 가운데 차로는 못 묶어 따로 쌓였고, 줄마다 한 줄씩 밀려
            #   쪽이 넘쳤다. 세로 범위가 BAND_OVERLAP 이상 겹치고 가로로 떨어져 있으면 같은 묶음이다(같은 단의 위아래 줄은 겹치지 않는다)
            f = last[0]["rect"]
            ov = min(f[3], b["rect"][3]) - max(f[1], b["rect"][1])
            hmin = max(0.1, min(f[3] - f[1], b["rect"][3] - b["rect"][1]))
            # 261203-2(§1.5): 다단 구역의 다른 단 줄은 묶지 않는다 — 한 줄에 두 단을 섞지 않게
            same_col = (b.get("sect"), b.get("col")) == (last[0].get("sect"), last[0].get("col"))
            if same_col and (abs(cy - lcy) <= tol or ov >= BAND_OVERLAP * hmin) and all(b["rect"][0] >= q["rect"][2] - 1 or b["rect"][2] <= q["rect"][0] + 1 for q in last):
                last.append(b)
                continue
        bands.append([b])
    for band in bands:
        band.sort(key=lambda q: q["rect"][0])
    return bands


def band_text(band):
    """묶음 → (글, 왼쪽 x, 원본 너비, 크기, 굵음, 세리프). 사이 빈 곳은 빈칸으로."""
    size = max(q["size"] for q in band)
    # 글자 크기가 제 줄 상자보다 크면(스캔 표지의 OCR 잡음 — 상자 173 pt 에 크기 221 pt) 상자 높이로 — 줄 높이가 커져 아래 줄을
    #   밀고 한글이 새 쪽으로 넘겼다(261014-30 표본 시험). 보통 줄은 상자가 크기의 1.2~1.4배라 바뀌지 않는다.
    size = min(size, max(q["rect"][3] - q["rect"][1] for q in band))
    serif = band[0]["serif"]
    text = band[0]["text"]
    for prev, q in zip(band, band[1:]):
        gap = q["rect"][0] - prev["rect"][2]
        sp = measure(" ", size, serif) or size * 0.3
        text += " " * max(1, min(GAP_SPACES_MAX, int(round(gap / max(0.5, sp))))) + q["text"]
    bold = sum(len(q["text"]) for q in band if q["bold"]) * 2 >= sum(len(q["text"]) for q in band)
    return text, band[0]["rect"][0], band[-1]["rect"][2] - band[0]["rect"][0], size, bold, serif


# ---- 261211-42(§1.9) 편집 쉽게 — 색·크기 맞춤·문서 여백·본문 스타일 -----------------------
COLOR_BLACK_TOL = 0x30        # ⑥ 각 채널이 이만큼 안이면 검정(인쇄 검정 #231F20 등)
SIZE_SNAP_PT = 0.3            # ④ 가장 흔한 크기와 이만큼 안이면 그 크기로
STYLE_MIN_CHARS = 20          # ⑤ 본문 스타일로 둘 무리의 글자 수 하한(더 적으면 가장 가까운 무리)


def _span_colors(page) -> list:
    """`[(자리, 색 0xRRGGBB, 글자 수)]` — 줄 글자 색(§1.9 ⑥)."""
    out = []
    try:
        from viewer.text_extract2 import text_dict
        d = text_dict(page, raw=False)
    except Exception:
        return out
    for b in d.get("blocks", []):
        for ln in b.get("lines", []) or []:
            for sp in ln.get("spans", []) or []:
                t = (sp.get("text") or "").strip()
                if t and not _TOKEN_RE.fullmatch(t):
                    out.append((tuple(sp.get("bbox", (0, 0, 0, 0))), int(sp.get("color", 0) or 0) & 0xFFFFFF, len(t)))
    return out


def norm_color(c) -> int:
    """검정에 가까운 색은 검정(0) — 아니면 그대로."""
    c = int(c or 0) & 0xFFFFFF
    r, g, b = c >> 16, (c >> 8) & 0xFF, c & 0xFF
    return 0 if max(r, g, b) <= COLOR_BLACK_TOL else c


def color_of(rects, colors) -> int:
    """자리들(줄 상자)에 든 글자 조각 가운데 글자 수가 가장 많은 색(검정에 가까우면 검정)."""
    cnt = {}
    for r in rects or ():
        if not r:
            continue
        for bb, c, k in colors:
            if bb[1] >= r[3] or bb[3] <= r[1] or bb[0] >= r[2] or bb[2] <= r[0]:
                continue
            c = norm_color(c)
            cnt[c] = cnt.get(c, 0) + k
    return max(cnt.items(), key=lambda kv: kv[1])[0] if cnt else 0


def hex_color(c) -> str:
    return "#%06X" % (int(c or 0) & 0xFFFFFF)


class SizeMap:
    """④ 크기 맞춤 — 문서에서 글자 수로 센 크기들. 가장 흔한 크기와 `SIZE_SNAP_PT` 안이면 그 크기로, 반올림 0.5 pt."""

    def __init__(self, counts: dict | None = None):
        self.counts = dict(counts or {})
        self._top = sorted(self.counts.items(), key=lambda kv: -kv[1])

    def add(self, size, n: int = 1) -> None:
        k = round(float(size), 2)
        self.counts[k] = self.counts.get(k, 0) + int(n)
        self._top = sorted(self.counts.items(), key=lambda kv: -kv[1])

    def __call__(self, size) -> float:
        s = float(size or 0)
        for big, _n in self._top:                    # 흔한 크기부터 — 가까운 흔한 크기로 붙인다
            if abs(big - s) <= SIZE_SNAP_PT:
                s = big
                break
        return round(s * 2) / 2


def size_map(ps, pages) -> SizeMap:
    """범위 쪽의 글자 조각 크기를 글자 수로 센 `SizeMap`(결과는 `ps._sizes` 에 — 한 문서 한 번)."""
    got = getattr(ps, "_sizes", None)
    if got is not None:
        return got
    m = SizeMap()
    for pg in pages:
        try:
            from viewer.text_extract2 import text_dict
            d = text_dict(ps.doc.load_page(int(pg)), raw=False)
        except Exception:
            continue
        for b in d.get("blocks", []):
            for ln in b.get("lines", []) or []:
                for sp in ln.get("spans", []) or []:
                    t = (sp.get("text") or "").strip()
                    if t and not _TOKEN_RE.fullmatch(t):
                        m.add(float(sp.get("size", 0) or 0), len(t))
    try:
        ps._sizes = m
    except Exception:
        pass
    return m


def _median(vals, default=0.0) -> float:
    v = sorted(float(x) for x in vals)
    if not v:
        return float(default)
    k = len(v) // 2
    return v[k] if len(v) % 2 else (v[k - 1] + v[k]) / 2


def doc_margins(ps, pages) -> dict:
    """①·② 문서 여백 — 쪽마다 본문 글 줄 영역의 위·아래·좌·우 여백과 머리말·꼬리말 자리의 **가운데값**(결과는 `ps._margins`).
    `{"left","right","top","bottom"}`(본문 글 줄 영역 밖, pt) + `"head_top"`·`"foot_bottom"`(머리말 위끝·꼬리말 아래끝의 쪽 끝까지 거리, 없으면 None)."""
    got = getattr(ps, "_margins", None)
    if got is not None:
        return got
    L, R, T, B, HT, FB = [], [], [], [], [], []
    for pg in pages:
        try:
            page = ps.doc.load_page(int(pg))
            w, h = page.rect.width, page.rect.height
            edges = []
            rows = ps.lines(pg, tables="omit", join=False, edges=edges)
        except Exception:
            continue
        try:                                          # 쪽 블록(`page_blocks`)이 한 번 다시 쓴다 — 줄 읽기를 두 번 하지 않게
            ps.__dict__.setdefault("_lines_pre", {})[int(pg)] = (rows, edges)
        except Exception:
            pass
        rs = [tuple(r["rect"]) for r in rows if r.get("rect") and r.get("kind", "text") == "text" and str(r.get("text", "")).strip()]
        if rs:
            ext = (min(r[0] for r in rs), w - max(r[2] for r in rs), min(r[1] for r in rs), h - max(r[3] for r in rs))
            L.append(ext[0]); R.append(ext[1]); T.append(ext[2]); B.append(ext[3])
            try:                                      # 쪽마다 본문 글이 닿은 자리(좌·우·위·아래 여백) — Word 쪽 여백(고침 14)
                ps.__dict__.setdefault("_page_ext", {})[int(pg)] = ext
            except Exception:
                pass
        hs = [e for e in edges if e.get("where") == "head" and e.get("rect")]
        fs = [e for e in edges if e.get("where") == "foot" and e.get("rect")]
        if hs:
            HT.append(min(e["rect"][1] for e in hs))
        if fs:
            FB.append(h - max(e["rect"][3] for e in fs))
    # 왼쪽·위는 가운데값. 오른쪽·아래는 글이 짧은 쪽(마지막 쪽·장 끝·짧은 줄만 있는 쪽)이 키우므로 가장 많이 찬 쪽들의 값(아래 사분위)과
    # 왼쪽·위의 `SIDE_CAP_K` 배 중 작은 값 — 2쪽 표본에서 오른쪽 424 pt·아래 335 pt 가 나와 Word 글이 좁게 꺾였다(261211-42 실측)
    left, top = max(0.0, _median(L)), max(0.0, _median(T))
    right = min(_quantile(R, 0.25), left * SIDE_CAP_K) if R else 0.0
    bottom = min(_quantile(B, 0.25), top * SIDE_CAP_K) if B else 0.0
    out = {"left": left, "right": max(0.0, right), "top": top, "bottom": max(0.0, bottom),
           "head_top": _median(HT) if HT else None, "foot_bottom": _median(FB) if FB else None}
    try:
        ps._margins = out
    except Exception:
        pass
    return out


SIDE_CAP_K = 1.5      # 오른쪽·아래 문서 여백 상한 = 왼쪽·위 × 이 값(§1.9 ① — 글이 짧은 쪽이 여백을 키우지 않게)


def _quantile(vals, q: float) -> float:
    v = sorted(float(x) for x in vals)
    if not v:
        return 0.0
    return v[min(len(v) - 1, max(0, int(q * (len(v) - 1) + 0.5)))]


def _lines_once(ps, pg, join, raw_edges):
    """`ps.lines(pg, tables="omit", join=…)` — `doc_margins` 가 미리 읽은 원본 줄(join=False)이 있으면 한 번 그것을 쓴다."""
    pre = (getattr(ps, "__dict__", {}).get("_lines_pre") or {}).pop(int(pg), None) if not join else None
    if pre is not None:                               # 꺼내면 지운다(한 번만) — 고쳐 써도 다른 곳이 같은 것을 보지 않는다
        rows, edges = pre
        if raw_edges is not None:
            raw_edges.extend(edges)
        return rows
    return ps.lines(pg, tables="omit", join=join, edges=raw_edges)


def page_margin(doc_m: dict, side: str, here: float) -> float:
    """쪽마다 여백 = min(문서 여백, 그 쪽 글이 닿은 자리) — 글이 여백 밖으로 밀리지 않게(§1.9 ①)."""
    d = doc_m.get(side)
    if d is None:
        return max(0.0, float(here))
    return max(0.0, min(float(d), float(here)))
