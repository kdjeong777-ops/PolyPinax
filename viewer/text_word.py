# -*- coding: utf-8 -*-
"""260908-2: 텍스트 창 내용을 **Word 로 저장** (텍스트 창 SOT §7).

- 범위는 부르는 쪽이 정한다 — 현재 쪽 / 쪽 범위 / 문서 전체(사용자 결정 260908).
- 문단 스타일은 창에서 정한 값(글꼴·크기·굵기·자간·줄간격)을 그대로 얹는다.
  261102-2(SOT §3.4·§7, 사용자 결정 "Word도 본문 하나로"): 창과 같게 모두 '내용'(`Normal`) — 판정한 제목은 쓰지 않는다.
- 표는 **글줄**로 나간다(SOT §3.3·§7). 표 개체로 만들면 원본 구조를 반쯤 맞게 복원해
  오히려 고치기 번거롭다.
"""
from __future__ import annotations

from viewer.i18n import tr, tr_noop
from viewer.progress_text import step

STAGE_WRITE = tr_noop("쪽 쓰기")         # 진행 창 2줄 단계 이름(디자인 SOT §2.7, 261026-2)


def _apply_run(run, st):
    from docx.shared import Pt
    run.font.name = st.get("family", "맑은 고딕")
    run.font.size = Pt(float(st.get("size_pt", 11)))
    run.bold = bool(st.get("bold", False))
    try:                                    # 자간(pt) — 한글 글꼴 포함 동작
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        sp = float(st.get("spacing_pt", 0.0) or 0.0)
        if sp:
            el = OxmlElement("w:spacing")
            el.set(qn("w:val"), str(int(round(sp * 20))))   # twip(1/20 pt)
            run._element.get_or_add_rPr().append(el)
        # 한글 글꼴이 서양 글꼴로 밀리지 않게 eastAsia 도 지정
        rf = run._element.get_or_add_rPr().get_or_add_rFonts()
        rf.set(qn("w:eastAsia"), st.get("family", "맑은 고딕"))
    except Exception:
        pass


def export_pages_to_docx(pdf_path, doc_fitz, pages, dst, styles, *,
                         omit_tables: bool = False,
                         fix_rows=None, ocr_lookup=None, words_lookup=None,
                         progress=None) -> tuple:
    """쪽 목록을 docx 로. 반환 (성공여부, 메시지).

    `progress(했음, 전체, 글) -> bool` 이 False 를 주면 멈추고 `(False, "")` 를 돌려준다(취소 — 파일을 쓰지 않는다)."""
    try:
        from docx import Document  # noqa: F401
    except Exception as e:                       # noqa: BLE001
        return False, f"python-docx 없음: {e}"
    try:
        per_page = collect_page_rows(pdf_path, doc_fitz, pages, omit_tables=omit_tables, fix_rows=fix_rows,
                                     ocr_lookup=ocr_lookup, words_lookup=words_lookup, progress=progress)
        if per_page is None:
            return False, ""
        write_docx(per_page, pages, dst, styles)
        return True, ""
    except Exception as e:                       # noqa: BLE001
        return False, str(e)


def collect_page_rows(pdf_path, doc_fitz, pages, *, omit_tables: bool = False, fix_rows=None,
                      ocr_lookup=None, words_lookup=None, progress=None, stage=None, total=None, done0: int = 0):
    """261203-6(SOT §7.1): 쪽마다 Word 로 낼 줄 목록 — [(쪽, 줄들)]. 취소면 None. (종전 export_pages_to_docx 안의 차례 그대로)"""
    from viewer import text_extract2 as tx
    stage = stage or tr(STAGE_WRITE)
    total = total or len(pages)
    if words_lookup is not None:
        # 옆 쪽 낱말도 읽으므로(머리말 판정, 텍스트 창 SOT §3.5.2) 한 쪽을 여러 번 묻지 않게 기억한다
        _raw, _memo = words_lookup, {}

        def words_lookup(k, _f=_raw, _m=_memo):
            if k not in _m:
                _m[k] = _f(k) or ([], 0)
            return _m[k]
    per_page = []
    for i, pg in enumerate(pages):
        # 261026-2(디자인 SOT §2.7): 날 글 `p.12` 대신 `쪽 쓰기 3/10 · 원본 12쪽`
        if progress is not None and progress(done0 + i, total, step(stage, i + 1, len(pages), pg + 1,
                                                                    doc_fitz.page_count)) is False:
            return None
        ocr = ""
        if not tx.has_text_layer(doc_fitz, pg):
            ocr = (ocr_lookup(pg) if ocr_lookup else "") or ""
        # 260913-6(텍스트 창 SOT §3.1·§7): 원천은 창과 같다 — 스캔 쪽은 우리 OCR
        ws, wdpi = ((words_lookup(pg) or ([], 0)) if words_lookup else ([], 0))
        # 261101-1(텍스트 창 SOT §3.5.2): 옆 쪽 낱말로 머리말·꼬리말을 거른다 — 창과 같게(종전에는 빠져 있었다)
        peers = tx._peer_words(words_lookup, pg, doc_fitz.page_count) if (ws and words_lookup) else None
        rows = tx.page_lines(doc_fitz, pdf_path, pg,
                             tables=("omit_all" if omit_tables else "lines"),   # 261204-17(텍스트 창 SOT §3.3.2): 창의 '표·그림 생략' 과 같게
                             ocr_text=ocr, ocr_words=ws or None, ocr_dpi=int(wdpi or 0),
                             ocr_peer_words=peers or None)
        # 260913-4(텍스트 창 SOT §5.1.3): 줄 번호가 아니라 **자리로** 얹는다(합친 줄 포함).
        #   `fix_rows(쪽, 줄목록) -> 줄목록` — 창·본문 읽기·단어장과 같은 함수를 쓴다.
        if fix_rows is not None:
            try:
                rows = fix_rows(pg, rows)
            except Exception:
                pass
        rows = tx.as_body([dict(r) for r in rows or []])   # 261102-2(SOT §3.4·§7): 창과 같게 본문 하나
        # 261101-1(텍스트 창 SOT §3.7.12): 쪽 끝에서 끊긴 문장은 다음 쪽 첫 줄과 잇는다 — 이어진 쪽끼리만
        if per_page and per_page[-1][0] + 1 == pg:
            tx.page_carry(per_page[-1][1], rows)
        per_page.append((pg, rows))
    return per_page


def write_docx(per_page, pages, dst, styles) -> None:
    """[(쪽, 줄들)] → docx 하나(쪽 사이 쪽 나눔)."""
    from docx import Document
    out = Document()
    for pg, rows in per_page:
        if not rows:
            continue
        _write_rows(out, rows, styles)
        if pg != pages[-1]:
            out.add_page_break()
    out.save(str(dst))


def _write_rows(out, rows, styles) -> None:
    """한 쪽의 줄을 문단으로 쓴다(제목은 `Heading 1`)."""
    for r in rows:
        key = r.get("style", "body")
        st = (styles or {}).get(key, {})
        p = out.add_paragraph()
        if key == "title":
            try:
                p.style = out.styles["Heading 1"]
            except Exception:
                pass
        run = p.add_run(r.get("text", ""))
        _apply_run(run, st)
        try:
            p.paragraph_format.line_spacing = float(
                st.get("line_spacing", 1.2))
        except Exception:
            pass


def export_docx_job(pdf_path, pages, dst, styles, *, omit_tables: bool = False,
                    fixes=None, forced_pages=(), progress=None) -> tuple:
    """261014-5(텍스트 창 SOT §7, 응답성 SOT §4): Word 저장을 **배경 스레드에서** — 문서·study.db 연결을 이 스레드에서 따로 연다.

    종전에는 메인 스레드가 바쁨 커서만 띄우고 돌아, '문서 전체' 는 쪽마다 표 인식까지 하느라 수 초~수 분 창이 멈췄다.
    261014-11: 문서·연결·고침·OCR 판단은 형식 변환과 같은 `viewer.convert.source.PageSource` 가 맡는다(길 하나).
    `fixes` 는 고침 저장소의 **사본**(메인이 떠서 준다 — 내보내는 동안 사용자가 고쳐도 섞이지 않게).
    `forced_pages` 는 [OCR 다시 읽기] 한 쪽(그 쪽은 글자층이 있어도 우리 OCR 을 쓴다, SOT §3.1)."""
    from viewer.convert.source import PageSource
    with PageSource(pdf_path, fixes=fixes, forced_pages=forced_pages) as ps:
        fix = (lambda pg, rows: ps.fix_rows(pg, rows)) if fixes is not None else None
        return export_pages_to_docx(str(pdf_path), ps.doc, list(pages), dst, styles, omit_tables=omit_tables,
                                    fix_rows=fix, ocr_lookup=ps.ocr_text, words_lookup=ps.ocr_words,
                                    progress=progress)


STAGE_TRANSLATE = tr_noop("번역")        # 261203-6(SOT §7.1): 진행 창 단계 이름


def suffix_for(lang: str) -> str:
    """파일 이름 끝 — 한국어 `_한글`, 영어 `_eng`(사용자 지시 261203-6)."""
    return "_한글" if lang == "ko" else "_eng"


def view_paths(base: str, orig_lang: str, want_orig: bool, want_tr: bool) -> dict:
    """261203-6(SOT §7.1): 고른 이름(확장자·꼬리 뺀 것) → {"orig": 경로, "tr": 경로}. 꼬리가 이미 있으면 떼고 붙인다."""
    import re
    b = re.sub(r"(_한글|_eng)$", "", str(base), flags=re.I)
    tr_lang = "en" if orig_lang == "ko" else "ko"
    out = {}
    if want_orig:
        out["orig"] = b + suffix_for(orig_lang) + ".docx"
    if want_tr:
        out["tr"] = b + suffix_for(tr_lang) + ".docx"
    return out


def dict_terms() -> list:
    """단어장 용어 [(영, 한)] — 이 스레드 전용 `DictStore()` 로(배경 스레드에서). 못 읽으면 빈 목록."""
    from viewer.study import offline_mt as mt
    try:
        from viewer.study.dict_store import DictStore
        ds = DictStore()
        try:
            return mt.glossary_terms(ds)
        finally:
            try:
                ds.close()
            except Exception:
                pass
    except Exception:
        return []


def translate_page_rows(per_page, direction: str, *, progress=None, total=None, done0: int = 0, doc_pages=None,
                        remember: bool = True, skip_kinds=()):
    """261203-6(SOT §7.1): [(쪽, 줄들)] 의 줄 글을 내부 번역(텍스트 창 SOT §11)으로 — **배경 스레드에서만**(Engine 이 메인을 막는다).
    방향이 'auto' 면 쪽마다 그 쪽 글로 고른다. 단어장 용어는 이 스레드 전용 `DictStore()`. 취소면 None.
    `skip_kinds` — 번역하지 않을 줄 `kind`(261205-10, 형식 변환 SOT §2.6 '문서 번역' 은 표·그림 줄을 그림으로 넣는다)."""
    from viewer.study import offline_mt as mt
    terms = dict_terms()
    eng = mt.Engine()
    eng.remember = bool(remember)        # 261203-15(SOT §11.8): 같은 번역 기억 — 열기 암호 PDF 면 남기지 않는다
    try:
        return _translate_pages(eng, mt, per_page, direction, terms, progress, total, done0, doc_pages, skip_kinds)
    finally:
        eng.unload()
        if eng.memory is not None:
            eng.memory.close()           # 이 배경 스레드의 연결


def _translate_pages(eng, mt, per_page, direction, terms, progress, total, done0, doc_pages, skip_kinds=()):
    out = []
    n = total or len(per_page)
    # 261211-93(PDF 번역·요약 SOT §7.1): 말투 — 소설 판정·따옴표 열림은 문서 전체 원문 줄로 한 번
    from viewer.study.ko_style import row_styles
    flat = [str(r.get("text", "")) for _pg, rows in per_page for r in rows]
    styles = iter(row_styles(flat))
    for i, (pg, rows) in enumerate(per_page):
        if progress is not None and progress(done0 + i, n, step(tr(STAGE_TRANSLATE), i + 1, len(per_page), pg + 1,
                                                                doc_pages)) is False:
            return None
        texts = [str(r.get("text", "")) for r in rows]
        pair = direction if direction in ("en-ko", "ko-en") else (mt.detect_pair(texts) or "en-ko")
        new_rows = []
        for r, t in zip(rows, texts):
            r2 = dict(r)
            skip = r.get("kind") in skip_kinds
            st = next(styles, None)
            r2["text"] = mt.translate_styled(eng, t, pair, terms, st) if (not skip and mt.needs_translation(t, pair)) else t
            new_rows.append(r2)
        out.append((pg, new_rows))
    return out


def export_docx_views_job(pdf_path, pages, styles, *, paths: dict, direction: str = "auto", omit_tables: bool = False,
                          fixes=None, forced_pages=(), progress=None, remember: bool = True) -> tuple:
    """261203-6(SOT §7.1): 지금 보기대로 원문·번역 docx — `paths` = {"orig": 경로?, "tr": 경로?}. 배경 스레드에서.
    반환 (성공, 글, [쓴 경로]). 취소면 (False, "", []) — **아무 파일도 쓰지 않는다**(둘 다 만든 뒤 쓴다)."""
    from viewer.convert.source import PageSource
    import os
    import tempfile
    want_tr = "tr" in paths
    with PageSource(pdf_path, fixes=fixes, forced_pages=forced_pages) as ps:
        fix = (lambda pg, rows: ps.fix_rows(pg, rows)) if fixes is not None else None
        n_all = len(pages) * (2 if want_tr else 1)
        try:
            per_page = collect_page_rows(str(pdf_path), ps.doc, list(pages), omit_tables=omit_tables, fix_rows=fix,
                                         ocr_lookup=ps.ocr_text, words_lookup=ps.ocr_words, progress=progress,
                                         total=n_all)
        except Exception as e:                   # noqa: BLE001
            return False, str(e), []
        doc_pages = ps.doc.page_count
    if per_page is None:
        return False, "", []
    tr_pages = None
    if want_tr:
        try:
            tr_pages = translate_page_rows(per_page, direction, progress=progress, total=n_all, done0=len(pages),
                                           doc_pages=doc_pages, remember=remember)
        except FileNotFoundError:
            return False, tr("번역 모델이 없습니다 — 도구 › 구성요소 설치에서 번역 모델을 받을 수 있습니다"), []
        except Exception as e:                   # noqa: BLE001
            return False, str(e), []
        if tr_pages is None:
            return False, "", []
    # 둘 다 임시 파일로 만든 뒤 제자리로 — 하나만 남지 않게
    made, tmps = [], []
    try:
        for key, data in (("orig", per_page), ("tr", tr_pages)):
            if key not in paths or data is None:
                continue
            dst = paths[key]
            fd, tmp = tempfile.mkstemp(suffix=".docx", dir=os.path.dirname(dst) or None)
            os.close(fd)
            tmps.append((tmp, dst))
            write_docx(data, list(pages), tmp, styles)
        for tmp, dst in tmps:
            os.replace(tmp, dst)
            made.append(dst)
        if tr_pages is not None and "tr" in paths:         # 형식 변환 SOT §2.6.1(261205-50): 미번역 단어 엑셀
            from viewer.convert import untranslated
            from viewer.study import offline_mt as _mt
            pair = direction if direction in ("en-ko", "ko-en") else (
                _mt.detect_pair([str(r.get("text", "")) for _pg, rows in per_page for r in rows]) or "en-ko")
            untranslated.after_translate(per_page, tr_pages, pair, paths["tr"])
        return True, "", made
    except Exception as e:                       # noqa: BLE001
        for tmp, _d in tmps:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False, str(e), made


def snapshot_fixes():
    """고침 저장소의 사본(배경 내보내기용) — 메인 스레드에서 부른다."""
    import copy
    from viewer.text_fix_store import TextFixStore, store
    src = store()
    snap = TextFixStore.__new__(TextFixStore)
    snap.path = src.path
    snap._data = copy.deepcopy(src._data)
    return snap
