# -*- coding: utf-8 -*-
"""변환 창 '문서 번역' (형식 변환 SOT §2.6, 261205-10 사용자 지시·결정).

텍스트 창이 보이는 글(`text_word.collect_page_rows`, '표·그림 생략' 모드 — 이은 문장·고침·우리 OCR)을 문서 전체 한 방향으로 번역해
Word(줄잇기)·한글 HWPX(줄잇기)로 쓴다. 표·그림으로 인식한 자리는 번역하지 않고 그 쪽에서 잘라 그린 그림으로 넣는다.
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


def translate_external(per_page, pair: str, api: dict, tick, done0: int, total: int, doc_pages: int):
    """외부 AI — 번역할 줄만 모아 `translate_segments` 로 보내고 같은 자리에 되돌린다. 취소는 `tick` 이 Cancelled 를 던진다."""
    from viewer.study import offline_mt as mt
    from viewer.study import translate_api as ta
    from viewer.text_word import STAGE_TRANSLATE, dict_terms
    flat, where = [], []
    for pi, (_pg, rows) in enumerate(per_page):
        for ri, r in enumerate(rows):
            t = str(r.get("text", ""))
            if r.get("kind") not in FIG_KINDS and mt.needs_translation(t, pair):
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


def _items(doc, per_page):
    """쓰기 차례 — 쪽마다 [("text", 줄) | ("fig", (png, w, h))]. 그림을 못 그린 표·그림 줄은 글(표지 글)로 둔다."""
    out = []
    for pg, rows in per_page:
        items = []
        for r in rows:
            if r.get("kind") in FIG_KINDS and r.get("rect"):
                got = _fig_png(doc, pg, r["rect"])
                if got is not None:
                    items.append(("fig", got))
                    continue
            if str(r.get("text", "")).strip():
                items.append(("text", r))
        out.append((pg, items))
    return out


def write_docx(pages_items, dst) -> None:
    """Word(줄잇기) — 텍스트 창 Word 저장과 같은 문단 모양(`_apply_run`, 처음 값 맑은 고딕 11 pt), 쪽 사이 쪽 나눔, 그림은 본문 폭 안."""
    from docx import Document
    from docx.shared import Pt
    from viewer.text_word import _write_rows
    out = Document()
    sec = out.sections[0]
    max_w = (sec.page_width - sec.left_margin - sec.right_margin) / 12700.0     # EMU → pt
    shown = [(pg, it) for pg, it in pages_items if it]
    for k, (_pg, items) in enumerate(shown):
        for kind, v in items:
            if kind == "fig":
                data, w, _h = v
                out.add_picture(io.BytesIO(data), width=Pt(min(float(w), max_w)))
            else:
                _write_rows(out, [v], {})
        if k < len(shown) - 1:
            out.add_page_break()
    out.save(str(dst))


def write_hwpx(pages_items, dst) -> None:
    """한글 HWPX(줄잇기) — 문단 + 글자처럼 취급한 그림, 쪽 사이 쪽 나눔. 그림 바이트는 `_Spill`(형식 변환 SOT §4.2)."""
    from hwpx import HwpxDocument
    from viewer.convert.hwpx_writer import _Spill, _sync_manifest, _u
    spill = _Spill()
    part = str(dst) + ".part.hwpx"
    try:
        doc = HwpxDocument.new()
        max_w = 425.0                                   # 새 문서(A4, 왼·오른 여백 30 mm)의 본문 폭 pt
        shown = [(pg, it) for pg, it in pages_items if it]
        for k, (_pg, items) in enumerate(shown):
            for j, (kind, v) in enumerate(items):
                extra = {"pageBreak": "1"} if (k > 0 and j == 0) else {}       # 원본 쪽 사이 쪽 나눔
                p = doc.add_paragraph("" if kind == "fig" else str(v.get("text", "")), **extra)
                if kind == "fig":
                    data, w, h = v
                    s = min(1.0, max_w / max(1.0, float(w)))
                    p.add_picture(spill.add(doc, data, "png"), width=_u(w * s), height=_u(h * s), treat_as_char=True)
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
    if opts.get("engine") == "external":
        tr_pages = translate_external(per_page, pair, opts.get("api") or {}, tick, n, total, doc_pages)
    else:
        try:
            tr_pages = translate_page_rows(per_page, pair, progress=prog, total=total, done0=n, doc_pages=doc_pages,
                                           remember=bool(opts.get("remember", not _locked(ps.doc))), skip_kinds=FIG_KINDS)
        except FileNotFoundError:
            raise RuntimeError(tr(NO_MODEL))
    if tr_pages is None:
        raise Cancelled()
    tick(2 * n, total, step_text("save"))
    items = _items(ps.doc, tr_pages)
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
