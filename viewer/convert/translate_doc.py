# -*- coding: utf-8 -*-
"""변환 창 '문서 번역' (형식 변환 SOT §2.6, 261205-10 사용자 지시·결정).

텍스트 창이 보이는 글(`text_word.collect_page_rows`, '표·그림 생략' 모드 — 이은 문장·고침·우리 OCR)을 문서 전체 한 방향으로 번역해
Word(줄잇기)·한글 HWPX(줄잇기)로 쓴다. 표·그림 자리(§1.8, 261205-49): 그림은 원문 그림(사진 원본 바이트·도표 한 장, 텍스트 창이 그림으로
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
    """쓰기 차례 — 쪽마다 [("text", 줄) | ("fig", (바이트, w, h, 형식), 캡션) | ("table", 칸 행 목록, 캡션)].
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
        out.append((pg, [tuple(it[:3]) if it[0] in ("fig", "table") else (it[0], it[1]) for it in items]))
    return out


def _word_caption(out, info, cnt) -> None:
    """번역문 제목 문단 — Word 캡션 스타일 + SEQ(번역문에서 원문 번호를 찾았을 때), 위 캡션은 다음 문단과 함께."""
    from viewer.convert.docx_writer import _keep_next, set_pstyle, word_caption
    from viewer.text_word import _write_rows
    _write_rows(out, [dict(info["row"], style="body")], {})
    p = out.paragraphs[-1]._p
    cap, value = info.get("cap"), info.get("value")
    if cap is None:
        set_pstyle(p, "Caption")
    else:
        word_caption(p, cap, value, info.get("note", ""), value is not None and cnt.restart(cap["label"], value))
    if info["side"] == "TOP":
        _keep_next(p)


def _word_table(out, rows) -> None:
    """§1.8 표 = 표 — 칸 글 그대로의 Word 표('표 눈금'), 가로로 합친 칸(`layout.h_spans`)은 합친다."""
    from viewer.convert.layout import h_spans
    nc = max(len(r) for r in rows)
    t = out.add_table(rows=len(rows), cols=nc)
    try:
        t.style = "Table Grid"
    except Exception:
        pass
    for a, r in enumerate(rows):
        for b, c in enumerate(r):
            if c:
                t.cell(a, b).text = str(c)
    for a, b0, b1 in h_spans(rows):
        try:
            t.cell(a, b0).merge(t.cell(a, b1))
        except Exception:
            pass


def write_docx(pages_items, dst) -> None:
    """Word(줄잇기) — 텍스트 창 Word 저장과 같은 문단 모양(`_apply_run`, 처음 값 맑은 고딕 11 pt), 쪽 사이 쪽 나눔, 그림은 본문 폭 안."""
    from docx import Document
    from docx.shared import Pt
    from viewer.text_word import _write_rows
    from viewer.convert.docx_writer import set_pstyle
    from viewer.convert.structure import WORD_HEADING_MAX, Counter
    out = Document()
    sec = out.sections[0]
    max_w = (sec.page_width - sec.left_margin - sec.right_margin) / 12700.0     # EMU → pt
    shown = [(pg, it) for pg, it in pages_items if it]
    cnt = Counter()
    for k, (_pg, items) in enumerate(shown):
        for it in items:
            kind, v = it[0], it[1]
            if kind in ("fig", "table"):
                cap = it[2] if len(it) > 2 else None
                if cap and cap["side"] == "TOP":
                    _word_caption(out, cap, cnt)
                if kind == "table":
                    _word_table(out, v)
                else:
                    data, w = v[0], v[1]
                    out.add_picture(io.BytesIO(data), width=Pt(min(float(w), max_w)))
                if cap and cap["side"] != "TOP":
                    _word_caption(out, cap, cnt)
            else:
                lv = v.get("_level")
                _write_rows(out, [dict(v, style="body") if lv is not None else v], {})
                if lv:                                    # 책갈피 제목 단계(§1.7) — 책갈피가 있으면 '제목' 줄 판정을 대신한다
                    set_pstyle(out.paragraphs[-1]._p, "Heading%d" % min(int(lv), WORD_HEADING_MAX))
        if k < len(shown) - 1:
            out.add_page_break()
    out.save(str(dst))


def _inline(el) -> None:
    """표를 글자처럼 취급(흐르는 문서 안 — 번역 길은 원본 자리가 없다)."""
    for e in el:
        if str(e.tag).endswith("}pos"):
            e.set("treatAsChar", "1")
            e.set("flowWithText", "1")


def write_hwpx(pages_items, dst) -> None:
    """한글 HWPX(줄잇기) — 문단 + 글자처럼 취급한 그림, 쪽 사이 쪽 나눔. 그림 바이트는 `_Spill`(형식 변환 SOT §4.2)."""
    from hwpx import HwpxDocument
    from viewer.convert.hwpx_writer import _Spill, _fill_table, _sync_manifest, _u
    spill = _Spill()
    part = str(dst) + ".part.hwpx"
    try:
        from viewer.convert.hwpx_writer import cap_num_type, caption_el, heading_style
        from viewer.convert.structure import Counter
        doc = HwpxDocument.new()
        max_w = 425.0                                   # 새 문서(A4, 왼·오른 여백 30 mm)의 본문 폭 pt
        shown = [(pg, it) for pg, it in pages_items if it]
        cnt = Counter()
        cap_para = None
        for h in doc.parts.headers:                    # 캡션 스타일의 문단 모양(§1.7)
            for e in h.element.iter():
                if e.tag.endswith("}style") and e.get("engName") == "Caption":
                    cap_para = e.get("paraPrIDRef")
        for k, (_pg, items) in enumerate(shown):
            for j, it in enumerate(items):
                kind, v = it[0], it[1]
                extra = {"pageBreak": "1"} if (k > 0 and j == 0) else {}       # 원본 쪽 사이 쪽 나눔
                obj = kind in ("fig", "table")
                p = doc.add_paragraph("" if obj else str(v.get("text", "")), **extra)
                lv = v.get("_level") if not obj else None
                sid = heading_style(doc, lv) if lv else None
                p.element.set("styleIDRef", str(sid) if sid is not None else "0")   # add_paragraph 는 앞 문단 스타일을 물려받는다
                if obj:
                    if kind == "table":                  # §1.8 표 = 표 — 본문 폭 표, 칸 글 그대로
                        w = max_w
                        s = 1.0
                        tb = p.add_table(len(v), max(len(r) for r in v), width=_u(max_w))
                        _fill_table(tb, v)
                        _inline(tb.element)
                        pic = tb
                    else:
                        data, w, h, fmt = v
                        s = min(1.0, max_w / max(1.0, float(w)))
                        pic = p.add_picture(spill.add(doc, data, fmt), width=_u(w * s), height=_u(h * s), treat_as_char=True)
                    cap = it[2] if len(it) > 2 else None
                    if cap:                              # 번역문 제목 → 그 그림의 한글 캡션(§1.7)
                        c = cap.get("cap") or {"kind": cap["src"]["kind"], "before": str(cap["row"].get("text", "")),
                                               "after": "", "label": cap["src"]["label"]}
                        value = cap.get("value") if cap.get("cap") else None
                        nt = cap_num_type(pic.element, c)          # 개체 종류와 다르면 번호를 글로(§1.8)
                        caption_el(doc, pic.element, cap["side"], w * s, 3.0, c, value, cap.get("note", ""),
                                   value is not None and nt is not None and cnt.restart(nt, value), cap_para or "0", "0")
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
    grids = {}
    if getattr(ps, "table_mode", "table") == "table":      # §1.8 표 = 표 — 칸 글을 같은 번역에 함께 보낸다
        per_page, grids = add_cells(ps, per_page)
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
    per_page, _orig = take_cells(per_page, grids)
    tr_pages, tr_grids = take_cells(tr_pages, grids)
    items = _items(ps, tr_pages, per_page, Headings(ps.doc, pages), tr_grids)   # 캡션·책갈피 제목(§1.7)은 원문 줄로 판정
    dst = out_path(src, key, target_lang(pair), out_dir)
    try:
        (write_docx if key == "tr_docx" else write_hwpx)(items, dst)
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
