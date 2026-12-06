# -*- coding: utf-8 -*-
"""문서 번역의 모양 — 원문 모양으로 흐르게 (형식 변환 SOT §2.6.2, 261205-53 사용자 지시·결정).

번역문은 길이가 원문과 달라 원문 줄 자리를 지키면 쪽마다 빈칸이 생긴다. 그래서 원문의 쪽 크기·여백·단·글자 크기·굵기·
머리말·꼬리말은 따르고, 글은 그림·표 사이로 흐르게 쓴다. 원문 쪽마다 나누지 않고 장(책갈피 1단계)에서만 새 쪽.
이 모듈은 재기·나누기만 한다 — 쓰기는 `translate_doc.write_docx`·`write_hwpx`.
"""
from __future__ import annotations

from collections import Counter

TR_NARROW = 0.6        # 본문 폭의 이 비율 이하인 줄·개체가 '좁다'(단 하나에 든다)
TR_JUSTIFY = 0.9       # 여러 줄 문단이 들어갈 폭의 이만큼 이상을 채우면 양쪽 맞춤
TR_INDENT_MIN = 1.5    # 첫 줄 들여쓰기로 보는 최소 차(pt)
TR_LINE_MIN, TR_LINE_MAX = 1.0, 1.6     # 줄 간격(글자 크기의 배수) 범위
TR_LINE_KO = 1.3       # 한국어 결과의 줄 간격 하한(한글 기본 160 % 쯤)
TR_AFTER = 0.4         # 문단 뒤 간격 = 글자 크기 × 이 값
TR_CHAPTER_SHARE = 1 / 3   # 1단계 제목이 고른 쪽 수의 이 비율을 넘으면 장 새 쪽을 하지 않는다
EDGE_KIND = "tr_edge"  # 번역에 함께 보내는 머리말·꼬리말 조각 줄 — 쓰기 전에 떼어 틀에 되돌린다
FIG_KINDS = ("table", "figure")


def _med(vals, default=0.0) -> float:
    v = sorted(vals)
    return v[len(v) // 2] if v else default


def _body_rows(rows):
    return [r for r in rows if r.get("kind") not in FIG_KINDS and r.get("rect") and str(r.get("text", "")).strip()
            and not str(r.get("kind", "")).startswith("tr_")]


def annotate(ps, per_page) -> None:
    """줄마다 원문 굵기·바탕/돋움(`_bold`·`_serif`) — 번역은 줄 사전을 복사해 글만 바꾸므로 번역문 줄에도 남는다."""
    from viewer.convert import layout
    for pg, rows in per_page:
        try:
            spans = layout._span_styles(ps.doc.load_page(int(pg)))
        except Exception:
            spans = []
        n = sum(k for _b, _bo, _se, k, _t in spans)
        default_serif = (sum(k for _b, _bo, se, k, _t in spans if se) * 2 >= n) if n else True
        for r in rows:
            rects = [tuple(q) for q in (r.get("rects") or ([r["rect"]] if r.get("rect") else []))]
            if rects:
                r["_bold"], r["_serif"] = layout._style_of(rects, spans, default_serif)


def measure(ps, per_page) -> dict:
    """원문 모양 — {"w","h","left","right","top","bottom","gap","cols": {쪽: 다단 구역 [(y0, y1, 단 수)]}, "size"(본문 글자 크기),
    "edges": {쪽: [줄]}}. 여백은 본문 글 줄 자리(쪽마다 끝의 가운데값), 쪽 크기는 가장 많은 원문 쪽 크기.
    단은 다시 판정하지 않는다 — 텍스트 창이 판정한 다단 구역(`PageSource.columns`, 형식 변환 SOT §1.5). 짧은 목록 줄이 많은 1단 쪽을
    줄 너비로 2단이라 읽었다(표본 지침 — 첫 시도)."""
    from viewer.convert import layout
    sizes, xs0, xs1, ys0, ys1, gaps, cols, edges = Counter(), [], [], [], [], [], {}, {}
    fsz = Counter()
    for pg, rows in per_page:
        try:
            page = ps.doc.load_page(int(pg))
            pw, ph = float(page.rect.width), float(page.rect.height)
        except Exception:
            continue
        sizes[(round(pw), round(ph))] += 1
        try:
            edges[int(pg)] = layout.page_edges(ps, pg)
        except Exception:
            edges[int(pg)] = []
        body = _body_rows(rows)
        rects = [tuple(r["rect"]) for r in body] + [tuple(r["rect"]) for r in rows
                                                    if r.get("kind") in FIG_KINDS and r.get("rect")]
        try:
            regs = [g for g in (ps.columns(pg) or []) if len(g.get("cols") or []) >= 2 and not g.get("head")]
        except Exception:
            regs = []
        cols[int(pg)] = [(float(g["y0"]), float(g["y1"]), len(g["cols"])) for g in regs]
        for g in regs:
            gaps += [b[0] - a[1] for a, b in zip(g["cols"], g["cols"][1:]) if b[0] > a[1]]
        if not rects:
            continue
        x0, x1 = min(r[0] for r in rects), max(r[2] for r in rects)
        xs0.append(x0)
        xs1.append(pw - x1)
        ys0.append(min(r[1] for r in rects))
        ys1.append(ph - max(r[3] for r in rects))
        for r in body:
            if r.get("size"):
                fsz[round(float(r["size"]) * 2) / 2] += len(str(r.get("text", "")))
    w, h = (sizes.most_common(1)[0][0] if sizes else (595, 842))
    return {"w": float(w), "h": float(h), "left": max(18.0, _med(xs0, 56.0)), "right": max(18.0, _med(xs1, 56.0)),
            "top": max(18.0, _med(ys0, 56.0)), "bottom": max(18.0, _med(ys1, 56.0)), "gap": _med(gaps, 18.0),
            "cols": cols, "size": (fsz.most_common(1)[0][0] if fsz else 10.0), "edges": edges}


def body_w(fmt) -> float:
    return max(72.0, fmt["w"] - fmt["left"] - fmt["right"])


def col_w(fmt, n: int) -> float:
    return body_w(fmt) if n <= 1 else (body_w(fmt) - fmt["gap"] * (n - 1)) / n


def _item_rect(it):
    if it[0] == "text":
        return it[1].get("rect")
    return it[3] if len(it) > 3 else None


def _item_w(it) -> float:
    r = _item_rect(it)
    if r:
        return float(r[2] - r[0])
    if it[0] == "fig":
        return float(it[1][1])
    return 0.0


def blocks(pages_items, fmt) -> list:
    """쓰기 차례를 구역으로 — [{"cols": 단 수, "new_page": 장 새 쪽, "items": [항목]}].
    항목의 단 = 원문 자리가 든 다단 구역의 단 수(넓은 항목은 1단). 같은 단이 이어지는 동안은 쪽을 넘어 한 구역(빈칸 없이 흐름),
    장(책갈피 1단계 제목)에서만 새 쪽. 오른쪽 단에 닿는 항목이 하나도 없는 짧은 다단 토막(넓은 표 밑 주석 줄 — 표본 실측)은 앞 구역에 붙인다."""
    bw = body_w(fmt)
    mid = fmt["left"] + bw / 2
    n_pages = max(1, len(pages_items))
    lv1 = sum(1 for _pg, items in pages_items for it in items if it[0] == "text" and it[1].get("_level") == 1)
    chapters = 0 < lv1 <= max(1, int(n_pages * TR_CHAPTER_SHARE))
    flat = []                                             # [항목, 단, 새 쪽]
    for pg, items in pages_items:
        regs = fmt["cols"].get(int(pg)) or []
        for it in items:
            r = _item_rect(it)
            if r is None:                                 # 자리 모름 — 앞 항목에 이어 쓴다
                mode = flat[-1][1] if flat else 1
            else:
                cy = (r[1] + r[3]) / 2
                mode = next((n for y0, y1, n in regs if y0 - 2 <= cy <= y1 + 2), 1)
                if mode > 1 and _item_w(it) > TR_NARROW * bw:
                    mode = 1
            flat.append([it, mode, bool(chapters and flat and it[0] == "text" and it[1].get("_level") == 1)])
    k = 0
    while k < len(flat):                                  # 오른쪽 단에 닿지 않는 다단 토막 → 앞 구역의 단
        j = k
        while j + 1 < len(flat) and flat[j + 1][1] == flat[k][1] and not flat[j + 1][2]:
            j += 1
        if flat[k][1] > 1 and not any((_item_rect(f[0]) or (0, 0, 0, 0))[0] >= mid - fmt["gap"] for f in flat[k:j + 1]):
            for f in flat[k:j + 1]:
                f[1] = flat[k - 1][1] if k > 0 and not flat[k][2] else 1
        k = j + 1
    out = []
    for it, mode, new_page in flat:
        if not out or new_page or out[-1]["cols"] != mode:
            out.append({"cols": mode, "new_page": new_page, "items": []})
        out[-1]["items"].append(it)
    return out


def para_fmt(row, fmt, width: float, lang: str) -> dict:
    """문단 모양 — {"size","bold","serif","indent","line"(배수),"after","justify"} (원문 줄 자리에서)."""
    size = float(row.get("size") or fmt["size"] or 10.0)
    size = max(6.0, min(36.0, size))
    rects = [tuple(q) for q in (row.get("rects") or [])]
    indent = 0.0
    line = 1.15
    justify = False
    if len(rects) >= 2:
        rest_x = min(q[0] for q in rects[1:])
        d = rects[0][0] - rest_x
        indent = d if d > TR_INDENT_MIN else 0.0
        cys = [(q[1] + q[3]) / 2 for q in rects]
        steps = [b - a for a, b in zip(cys, cys[1:]) if b > a]
        if steps:
            line = _med(steps) / size
        justify = max(q[2] for q in rects) - min(q[0] for q in rects) >= TR_JUSTIFY * width
    line = max(TR_LINE_MIN, min(TR_LINE_MAX, line))
    if lang == "ko":
        line = max(TR_LINE_KO, line)
    return {"size": size, "bold": bool(row.get("_bold")), "serif": bool(row.get("_serif", True)),
            "indent": min(indent, 4 * size), "line": line, "after": size * TR_AFTER, "justify": justify}


# ---- 머리말·꼬리말 번역 ---------------------------------------------------------
def edge_plan(fmt) -> dict | None:
    """원문 머리말·꼬리말의 틀(`layout.edge_plan`) — 없으면 None."""
    from viewer.convert import layout
    per = {pg: es for pg, es in (fmt.get("edges") or {}).items() if es}
    if not per:
        return None
    plan = layout.edge_plan(per)
    return plan if (plan["head"] or plan["foot"]) else None


def edge_rows(plan) -> list:
    """틀의 글 조각 → 번역에 함께 보낼 줄(`EDGE_KIND`, 쪽 번호 자리 표시는 빼고)."""
    from viewer.convert import layout
    out = []
    if not plan:
        return out
    for where in ("head", "foot"):
        for kind, lines in plan[where].items():
            for li, ln in enumerate(lines):
                for pi, p in enumerate(ln["pieces"]):
                    for bi, bit in enumerate(str(p[2]).split(layout.NUM_TOKEN)):
                        if bit.strip():
                            out.append({"kind": EDGE_KIND, "text": bit, "_at": (where, kind, li, pi, bi)})
    return out


def put_edges(plan, rows) -> dict | None:
    """번역한 `edge_rows` 를 틀에 되돌린 새 틀."""
    from viewer.convert import layout
    if not plan:
        return None
    got = {r["_at"]: str(r.get("text", "")) for r in rows if r.get("kind") == EDGE_KIND}
    new = {"head": {}, "foot": {}, "start": plan.get("start")}
    for where in ("head", "foot"):
        for kind, lines in plan[where].items():
            nl = []
            for li, ln in enumerate(lines):
                pieces = []
                for pi, p in enumerate(ln["pieces"]):
                    bits = str(p[2]).split(layout.NUM_TOKEN)
                    bits = [got.get((where, kind, li, pi, bi), b) for bi, b in enumerate(bits)]
                    pieces.append((p[0], p[1], layout.NUM_TOKEN.join(bits)))
                nl.append(dict(ln, pieces=pieces, text=" ".join(q[2] for q in pieces)))
            new[where][kind] = nl
    return new


def split_edges(per_page):
    """`EDGE_KIND` 줄을 떼어 낸다 — (줄 목록, 뗀 줄)."""
    out, got = [], []
    for pg, rows in per_page:
        keep = []
        for r in rows:
            (got if r.get("kind") == EDGE_KIND else keep).append(r)
        out.append((pg, keep))
    return out, got
