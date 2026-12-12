# -*- coding: utf-8 -*-
"""Word(모양 그대로) — pdf2docx 를 보조 프로세스에서 (형식 변환 SOT §4.1, 261014-13; 방식 이름은 261014-14).

pdf2docx 는 순수 파이썬이라 느리고(GIL 을 오래 쥔다) 메모리가 크다. 그래서 색인과 **같은 자식 프로세스 틀**
(`index_proc.run_job` — 파이프·진행·취소·작업 개체·낮은 우선순위)로 `PolyPDF.exe --convert-server` 를 띄운다.
자식은 일감 하나를 하고 끝난다 — 끝나면 메모리를 모두 돌려준다(응답성 SOT §9.2).

스캔 쪽(글자층 없음)이 범위에 있으면 우리 OCR 결과를 보이지 않는 글자층으로 넣은 **임시 사본**(임시 폴더)을 넘긴다
(`text_apply.build_layer_pdf(out=)` — 텍스트 창 [PDF 에 반영] 과 같은 길).
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from viewer.i18n import tr

SERVER_ARG = "--convert-server"
KEY_ENV = "POLYPDF_CONVERT_KEY"
TEMP_PREFIX = "polypdf_conv_"      # 스캔 쪽·머리말 가린 사본의 전용 임시 폴더(temp_sweep.APP_TEMP_PREFIXES 에도 있다)


def _is_original(src, orig) -> bool:
    """변환할 것이 원본 그 자체인가 — 실제 경로로(형식 변환 SOT §4.1 '임시 폴더 지우기', 261112-14)."""
    from viewer.temp_sweep import same_path
    return same_path(src, orig)


def remove_copy(src, orig) -> None:
    """사본이면 그 전용 임시 폴더를 지운다 — 전용 폴더일 때만(마스터 §14.8.1). 원본이면 아무것도 하지 않는다."""
    if not src or _is_original(src, orig):
        return
    from viewer.temp_sweep import remove_own_temp_dir
    remove_own_temp_dir(Path(src).parent, TEMP_PREFIX, who="convert")


def _src(ps) -> str:
    """엔진이 받을 파일 — 수식 표지 사본(§1.4)이 있으면 그것(`PageSource.src_pdf`), 없으면 원본."""
    return getattr(ps, "src_pdf", None) or ps.path


def _layered_copy(ps, pages, tick) -> str | None:
    """범위 안의 스캔 쪽에 우리 OCR 글자층을 넣은 임시 사본. 넣을 쪽이 없으면 None(원본을 그대로 변환)."""
    from viewer import text_extract2 as tx
    scan = [p for p in pages if not tx.has_text_layer(getattr(ps, "judge_doc", ps.doc), int(p)) and ps.ocr_text(p)]
    if not scan:
        return None
    from viewer import text_apply
    from viewer.convert import step_text
    out = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX)) / "layered.pdf"
    tmp, _stats = text_apply.build_layer_pdf(
        _src(ps), scan,                       # 수식 표지 사본이 있으면 그 위에(§1.4)
        rows_for=lambda _doc, pg: ps.lines(pg), fixes_for=lambda _pg, rows: rows,   # ps.lines 가 이미 고침을 얹었다
        out=str(out), progress=lambda k, n, pg: tick(0, 1, step_text(
            "ocr", min(int(k) + 1, int(n)), n, int(pg) + 1 if int(pg) >= 0 else None, ps.page_count)))
    return tmp or None


def convert_docx(ps, pages, dst: Path, tick, mode: str = "shape") -> None:
    """부모 쪽 — 배경 스레드에서 부른다. `tick` 이 `Cancelled` 를 던지면 자식을 멈추고 결과를 지운다(부르는 쪽이).
    `mode` — "shape"(모양 그대로: 원본 줄마다 끊음) / "edit"(편집 가능: 텍스트 창이 이은 줄만 잇는다) — §1·§4.1 고침 8(261113-3).
    세 몫(`prepare_docx` → `run_child` → `finish_docx`)을 잇달아 — 여러 형식 한 번에는 자식을 다른 형식 쓰기와 동시에(§1.10, 261211-43)."""
    from viewer.convert import Cancelled
    job = prepare_docx(ps, pages, dst, tick, mode)
    state = {"cancel": False}

    def on_progress(done, total, label):
        try:
            tick(int(done), max(1, int(total)), _child_step(done, total, label, ps.page_count))
        except Cancelled:
            state["cancel"] = True
    run_child(job, on_progress, lambda: state["cancel"])
    if state["cancel"]:
        raise Cancelled()
    finish_docx(ps, job)


def prepare_docx(ps, pages, dst: Path, tick, mode: str = "shape") -> dict:
    """부모 몫 앞 — 쪽 분석·계획·사본(`ps` 를 쓴다, 이 스레드). 자식에 넘길 일감 + 마무리에 쓸 것."""
    from viewer.convert import step_text
    from viewer.convert import word_fit
    src = _layered_copy(ps, pages, tick) or _src(ps)      # 수식 표지 사본(§1.4)은 PageSource 가 지운다
    # 머리말·꼬리말(§1.1): 사본에서 그 글을 지우고 변환한 뒤 Word 머리글·바닥글 기능으로 다시 넣는다
    from viewer.convert import layout
    per_page = {}
    flat = {}                                     # 261205-49(§1.8): 도표·(표 = 그림이면) 표 → 사본에서 그린 그림 한 장
    plan = {"mode": mode, "pages": {}}
    for k, pg in enumerate(pages):
        tick(0, 1, step_text("edges", k + 1, len(pages), int(pg) + 1, ps.page_count))
        per_page[int(pg)] = layout.page_edges(ps, pg)
        got = []
        try:
            regions = layout.flat_regions(ps, pg)
        except Exception:                          # 판정을 못 하면 종전대로(엔진 판정)
            regions = []
        for r, _kind in regions:
            try:
                got.append((r, layout.render_png(ps, pg, r)))
            except Exception:
                pass
        if got:
            flat[int(pg)] = got
        regs = layout.word_regions(ps, pg)          # 다단 구역(§1.5) — pdf2docx 가 제 판정 대신 쓴다(고침 10)
        if regs:
            plan.setdefault("regions", {})[int(pg)] = regs
        if mode == "edit":
            plan["pages"][int(pg)] = word_fit.page_plan(ps, pg)
    try:                                            # §1.9 ①·④(261211-42) — 문서 여백·흔한 크기를 pdf2docx 걸이로(고침 14)
        dm = layout.doc_margins(ps, pages)
        ext = getattr(ps, "_page_ext", {}) or {}
        plan["margins"] = {int(pg): [layout.page_margin(dm, side, ext[int(pg)][k]) for k, side in
                                     enumerate(("left", "right", "top", "bottom"))]
                           for pg in pages if int(pg) in ext}
        for pg, regs in (plan.get("regions") or {}).items():     # 다단 구역(§1.5)의 단·위아래 끝도 글 영역 — 여백이 구역을 자르지 않게
            m = plan["margins"].get(int(pg))
            regs = [g for g in regs or () if len(g["cols"]) > 1 or g.get("head")]   # 채움 구역(쪽 전폭 1단)은 빼고
            if not m or not regs:
                continue
            pw, ph = tuple(ps.doc.load_page(int(pg)).rect)[2:]
            m[0] = min(m[0], min(g["cols"][0][0] for g in regs))
            m[1] = min(m[1], max(0.0, pw - max(g["cols"][-1][1] for g in regs)))
            m[2] = min(m[2], min(g["y0"] for g in regs))
            m[3] = min(m[3], max(0.0, ph - max(g["y1"] for g in regs)))
        plan["sizes"] = {str(k): int(v) for k, v in layout.size_map(ps, pages).counts.items()}
    except Exception:                               # 판정을 못 하면 종전대로(pdf2docx 판정)
        pass
    ps.__dict__.pop("_lines_pre", None)             # 미리 읽은 줄(HWPX 쪽 블록용)은 Word 에선 쓰지 않는다 — 메모리를 놓는다
    bgs = layout.backgrounds(ps, pages)            # 배경 그림(§1.6) — 사본에서 빼고 머리글에 '글 뒤로'
    if any(per_page.values()) or bgs or flat:
        src = _without_edges(src, ps.path, per_page, base=_src(ps), bgs=bgs, flat=flat)
    job = {"src": str(src), "dst": str(dst), "pages": [int(p) for p in pages],
           "plan": plan, "settings": dict(word_fit.MARGIN_SETTINGS)}
    return {"job": job, "base": _src(ps), "pages": list(pages), "per_page": per_page, "bgs": bgs}


def run_child(prep: dict, on_progress, should_cancel) -> None:
    """pdf2docx 자식(§4.1) — `ps`·문서를 만지지 않는다(다른 스레드에서 불러도 된다, §1.10). 끝나면 사본을 지운다.
    취소면 조용히 돌아온다(부르는 쪽이 `should_cancel` 로 안다). 자식을 못 띄우거나 결과가 없으면 RuntimeError."""
    from viewer import index_proc
    job = prep["job"]
    try:
        ok = index_proc.run_job(job, on_progress, should_cancel,
                                server_arg=SERVER_ARG, key_env=KEY_ENV, what="Word")
    finally:
        remove_copy(job["src"], prep["base"])
    if should_cancel():
        return
    if ok is None:
        raise RuntimeError(tr("변환 프로세스를 띄우지 못했습니다"))
    if not Path(job["dst"]).exists():
        raise RuntimeError(tr("Word 파일을 만들지 못했습니다"))


def drop_copy(prep: dict) -> None:
    """자식을 돌리지 않고 끝낼 때(앞 형식에서 취소) — 만든 사본을 지운다."""
    remove_copy(prep["job"]["src"], prep["base"])


def finish_docx(ps, prep: dict) -> None:
    """부모 몫 뒤 — 머리글·바닥글·수식·스타일(`ps` 를 쓴다, 이 스레드)."""
    dst, pages, per_page, bgs = Path(prep["job"]["dst"]), prep["pages"], prep["per_page"], prep["bgs"]
    from viewer.convert import layout
    flow = prep["job"]["plan"].get("mode") == "edit"
    plan_for = starts = None
    if flow:                                   # 줄잇기(§1.11, 261211-45) — 장마다 머리글 틀(홀·짝), 장이 아닌 쪽은 이어 흐른다
        from viewer.convert.structure import Headings
        heads = Headings(ps.doc, pages)
        starts = {int(pg) for k, pg in enumerate(pages) if k == 0 or layout.chapter_start(ps, pg, heads)}
        plans, group = {}, []
        for pg in list(pages) + [None]:
            if pg is None or (int(pg) in starts and group):
                pl = layout.edge_plan({g: per_page.get(g) or [] for g in group})
                plans.update({g: pl for g in group})
                group = []
            if pg is not None:
                group.append(int(pg))
        plan_for = plans.get
    if any(per_page.values()) or bgs:
        _put_header_footer(dst, layout.edge_plan(per_page), per_page, bgs, image=lambda b: layout.bg_image(ps, b),
                           plan_for=plan_for)
    if flow:
        from viewer.convert.docx_writer import flow_sections
        carries = [c for a, b in zip(pages, pages[1:]) if int(b) not in starts
                   for c in [layout.carry_text(ps, a, b)] if c]
        flow_sections(dst, [int(p) for p in pages], starts, carries)
    from viewer.convert.docx_writer import no_hidden, put_math
    no_hidden(dst)                             # 글이 숨지 않게 — 줄 간격·표 행 '최소'(§1.3, 261116-30)
    put_math(dst, getattr(ps, "math", None))                     # 수식 표지 → Word 수식(§1.4)
    from viewer.convert.docx_writer import put_structure
    from viewer.convert.structure import Headings
    put_structure(dst, pages, Headings(ps.doc, pages))          # 캡션·책갈피 제목 스타일(§1.7)


def _child_step(done, total, label, doc_pages) -> str:
    """자식(pdf2docx 고침 3)이 보낸 `parse 33`·`make 12`(전체 = 쪽 수 × 2) → `쪽 분석 k/n · 원본 p쪽`(형식 변환 SOT §5, 261026-2).
    엔진의 날 글은 화면에 내지 않는다 — 모르는 글이면 단계만 없이 쪽 수만."""
    from viewer.convert import step_text
    n = max(1, int(total) // 2)
    word, _sp, num = str(label).partition(" ")
    page = int(num) if num.strip().isdigit() else None
    if word == "parse":
        return step_text("parse", int(done) + 1, n, page, doc_pages)
    if word == "make":
        return step_text("make", int(done) - n + 1, n, page, doc_pages)
    return step_text("pages", None, None, page, doc_pages)


def _without_edges(src: str, orig: str, per_page: dict, base: str | None = None, bgs=None, flat=None) -> str:
    """머리말·꼬리말 글을 지운 임시 사본(그림·선은 그대로). `src` 가 이미 임시 사본이면 그것을 고친다.
    `bgs`(배경 그림 §1.6 `{쪽: [..]}`)의 그림도 그 쪽에서 지운다 — 머리글 배경과 본문에 두 번 들어가지 않게.
    `base`(수식 표지 사본, §1.4)는 PageSource 가 쥐고 지우는 것 — 그 폴더에 쓰지 않고 새 폴더에.
    `flat`(§1.8 `{쪽: [(사각형, PNG)]}`) — 그 자리의 글·선·그림을 가리고 그린 그림 한 장을 놓는다(pdf2docx 가 도표를 조각내지 않게,
    표 = 그림이면 표로 읽지 않게)."""
    import fitz
    if _is_original(src, orig) or (base and _is_original(src, base)):
        out = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX)) / "noedge.pdf"
    else:
        out = Path(src).with_name("noedge.pdf")
    doc = fitz.open(src)
    try:
        if doc.needs_pass:
            from viewer import secure_store
            doc.authenticate(secure_store.recall_any(orig) or "")
        for pg, edges in per_page.items():
            if not edges:
                continue
            page = doc.load_page(int(pg))
            for e in edges:
                page.add_redact_annot(fitz.Rect(e["rect"]) + (-0.5, -0.5, 0.5, 0.5))
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
        for pg, items in (bgs or {}).items():
            _drop_images(doc, int(pg), {int(b["xref"]) for b in items if b.get("xref")})
        for pg, items in (flat or {}).items():
            _flatten(doc.load_page(int(pg)), items)
        doc.save(str(out))
    finally:
        doc.close()
    return str(out)


FLAT_PAD = 1.0       # 그림으로 바꾸는 자리의 여유(pt) — 자리 끝에 걸친 표 테두리·선까지 가린다


def _flatten(page, items) -> None:
    """§1.8 — 자리마다 가림(글·덮인 선 지움, 그림은 겹친 픽셀만 지움) 뒤 그 자리에 그린 그림 한 장."""
    import fitz
    try:
        for r, _png in items:
            page.add_redact_annot(fitz.Rect(r) + (-FLAT_PAD, -FLAT_PAD, FLAT_PAD, FLAT_PAD))
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        for r, png in items:
            page.insert_image(fitz.Rect(r), stream=png, keep_proportion=False, overlay=True)
    except Exception:
        pass


def _drop_images(doc, pg: int, xrefs: set) -> None:
    """그 쪽 내용에서 그림 `xrefs` 를 그리는 명령(`/이름 Do`)만 지운다(§1.6 배경). 가림(redact)은 겹친 글·다른 그림까지 지우고,
    `delete_image` 는 빈 그림 자리를 남겨 pdf2docx 가 본문에 넣어 쪽이 늘었다(261203-2 실측 3 → 6쪽). 쪽에 바로 놓인 그림만(양식 안 것은 그대로)."""
    import re
    if not xrefs:
        return
    try:
        page = doc.load_page(pg)
        names = {str(it[7]) for it in page.get_images(full=True) if int(it[0]) in xrefs and int(it[9] or 0) == 0}
        if not names:
            return
        page.clean_contents()
        for cx in page.get_contents():
            data = doc.xref_stream(cx)
            new = data
            for nm in names:
                new = re.sub(rb"/" + re.escape(nm.encode("latin-1")) + rb"\s+Do\b", b"", new)
            if new != data:
                doc.update_stream(cx, new)
    except Exception:
        pass


def _blank_part(part) -> None:
    """빈 머리글·바닥글 — 빈 문단도 기본 글꼴 높이를 차지해 Word 가 본문을 민다. 1 pt 로."""
    from docx.enum.text import WD_LINE_SPACING
    from docx.shared import Pt
    part.is_linked_to_previous = False
    for p in part.paragraphs:
        pf = p.paragraph_format
        pf.space_before = pf.space_after = Pt(0)
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.line_spacing = Pt(1)
        for r in p.runs:
            r.font.size = Pt(1)


def _put_header_footer(dst, plan, per_page, bgs=None, image=None, plan_for=None) -> None:
    """pdf2docx 가 만든 docx 에 머리글·바닥글 — **원본에 머리말·꼬리말이 있던 쪽의 구역에만**, 자리는 그 쪽의 자리로(§1.1·§1.2).
    pdf2docx 는 쪽마다 새 쪽 구역 하나 + 단 나눔용 이어지는 구역을 만든다 — 새 쪽 구역의 차례 = 변환한 쪽의 차례.
    261113-3: 종전에는 첫 구역 틀을 모든 구역이 따라, 머리말 없던 표지·목차 쪽(위 여백 22 pt)에도 머리글(거리 63 pt)이 들어가
    Word 가 본문을 밀었고 쪽마다 한 쪽씩 넘쳤다(별첨4 37 → 71쪽).
    `plan_for(쪽)` = 그 쪽의 틀(줄잇기 — 장마다, §1.11). 한 장이라도 홀·짝이 다르면 Word 는 문서 전체가 홀·짝이라 홀·짝이 같은 장도 둘 다 쓴다."""
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.shared import Pt
    from viewer.convert.docx_writer import _header_footer, put_background, set_hf_distance
    out = Document(str(dst))
    secs = list(out.sections)
    if not secs:
        return
    pages = sorted(int(p) for p in per_page)
    if plan_for is not None:
        mine = [plan_for(pg) or plan for pg in pages]
        parity = any(k in pl[w] for pl in mine for w in ("head", "foot") for k in ("ODD", "EVEN"))

        def _both(pl):
            if not parity:
                return pl
            return dict(pl, **{w: ({"ODD": pl[w]["BOTH"], "EVEN": pl[w]["BOTH"]} if "BOTH" in pl[w] else pl[w])
                               for w in ("head", "foot")})
    k = -1
    for i, s in enumerate(secs):
        new_page = i == 0 or s.start_type not in (WD_SECTION.CONTINUOUS, WD_SECTION.NEW_COLUMN)   # 단 나눔 구역은 같은 쪽(§1.5)
        if new_page:
            k += 1
        pg = pages[min(k, len(pages) - 1)] if pages else None
        edges = per_page.get(pg) or []
        has = {w: any(e["where"] == w for e in edges) for w in ("head", "foot")}
        pl = _both(plan_for(pg) or plan) if plan_for is not None and pg is not None else plan
        sub = {"head": pl["head"] if has["head"] else {}, "foot": pl["foot"] if has["foot"] else {},
               "start": plan.get("start") if i == 0 else None}
        _header_footer(out, s, sub)
        for where, parts in (("head", (s.header, s.even_page_header)), ("foot", (s.footer, s.even_page_footer))):
            if not has[where]:
                for part in parts:
                    _blank_part(part)
                if where == "head":
                    s.header_distance = Pt(0)
                else:
                    s.footer_distance = Pt(0)
        set_hf_distance(s, {pg: edges} if pg is not None else per_page)
        _bottom_slack(s, edges, has["foot"])
        if new_page and image and (bgs or {}).get(pg):   # 배경(§1.6) — 그 쪽을 여는 구역의 머리글에 '글 뒤로'
            put_background(s.header, bgs[pg], image)
            if out.settings.odd_and_even_pages_header_footer:
                put_background(s.even_page_header, bgs[pg], image)
    for p in out.paragraphs:                    # 구역 끝 빈 문단(pdf2docx 가 쪽 끝에 둔다) — 넘치면 빈 쪽이 생긴다(§1.2)
        ppr = p._p.pPr
        if ppr is not None and ppr.sectPr is not None and not p.text.strip():
            _blank_para(p)
    if out.paragraphs and not out.paragraphs[-1].text.strip():
        _blank_para(out.paragraphs[-1])
    out.save(str(dst))


def _blank_para(p) -> None:
    from docx.enum.text import WD_LINE_SPACING
    from docx.shared import Pt
    pf = p.paragraph_format
    pf.space_before = pf.space_after = Pt(0)
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(1)


def _bottom_slack(sec, edges, has_foot) -> None:
    """아래 여백을 꼬리말 위까지 낮춘다(꼬리말이 없으면 그대로 — §1.9 ①) — 본문 자리는 위에서부터 정해져 아무것도 움직이지 않고,
    마지막 줄이 몇 pt 넘쳐 한 쪽이 더 생기던 것만 막는다(§1.2, 261113-3)."""
    from docx.shared import Pt
    try:
        ph = sec.page_height.pt
        cur = sec.bottom_margin.pt
        if has_foot:
            top = min(e["rect"][1] for e in edges if e["where"] == "foot")
            want = ph * (1.0 - top / float(edges[0].get("ph") or ph)) + 2.0
        else:
            # 261211-42(§1.9 ①): 꼬리말이 없으면 아래 여백은 문서 여백 그대로(고침 14) — 종전 20 pt 로 내려 여백이 거의 없었다
            return
        if want < cur:
            sec.bottom_margin = Pt(max(0.0, want))
    except Exception:
        pass


def serve(address: str) -> None:
    """자식 쪽 — `main.py` 가 PyQt 를 싣기 전에 부른다. 일감 하나를 하고 끝난다."""
    from multiprocessing.connection import Client
    key = bytes.fromhex(os.environ.get(KEY_ENV, ""))
    conn = Client(address, family="AF_PIPE", authkey=key)
    try:
        job = conn.recv()
    except (EOFError, OSError):
        return
    try:
        if job.get("kind") == "compress":            # 261014-21(마스터 §4.7.19): PDF 압축 — 같은 자식 틀
            from viewer.pdf_compress import compress_file
            conn.send(("progress", 0, 1, os.path.basename(job["src"])))
            try:
                compress_file(job["src"], job["dst"], job.get("level", "mid"))
            except Exception:
                try:
                    os.remove(job["dst"])
                except Exception:
                    pass
                raise
            conn.send(("done",))
            return
        if job.get("kind") == "note_export":            # 261211-57(노트 SOT §11.2): 노트 Word·HWPX — 같은 자식 틀
            from viewer.notes.export import serve_job
            serve_job(conn, job)
            return
        if job.get("kind") == "run_many":              # 261211-44(형식 변환 SOT §1.10): 형식 변환 전체를 이 자식에서
            from viewer.convert import serve_run_many
            serve_run_many(conn, job)
            return
        import logging
        logging.disable(logging.CRITICAL)             # pdf2docx 의 쪽마다 로그 — 자식은 창도 콘솔도 없다
        from viewer._vendor.pdf2docx import Converter
        from viewer._vendor.pdf2docx.converter import ConversionCancelled

        def progress(done, total, label):
            if conn.poll(0):                           # 부모가 보낸 아무 말 = 취소
                return False
            conn.send(("progress", done, total, label))
            return True
        # 고침 8(261113-3): 줄 잇기·쪽 맞춤·글꼴 걸이 — 계획이 없는 옛 일감도 모양 그대로(줄마다 끊음)로
        from viewer._vendor.pdf2docx import polypdf_fit
        from viewer.convert.word_fit import Hook
        polypdf_fit.HOOK = Hook(job.get("plan"))
        cv = Converter(job["src"])
        try:
            cv.convert(job["dst"], pages=job.get("pages") or None, progress=progress, **(job.get("settings") or {}))
        except ConversionCancelled:
            try:
                os.remove(job["dst"])
            except Exception:
                pass
            return
        finally:
            cv.close()
        conn.send(("done",))
    except (EOFError, OSError):
        return
    except Exception as e:                             # noqa: BLE001
        try:
            conn.send(("error", str(e)))
        except Exception:
            pass
