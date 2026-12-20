"""260915-9(마스터 §4.7.9): 썸네일 쪽 편집(순서·삭제·붙여넣기)으로 새 PDF 를 만든다 — **배경 스레드용**.

Qt 를 쓰지 않는다(위젯·대화상자 금지). 원본에는 손대지 않고 **임시 파일까지만** 만든다.
원본 자리에 놓기(다른 PolyPDF 창 확인·바꿔치기·제자리 쓰기)는 메인의 `_finalize_save` 가 한다 —
텍스트 창 반영(`TextLayerWorker`)과 같은 나눔이다.

실측(260915-9, 메인에서 돌던 종전 코드): 최장 정지 1.1~3.0초 — 책갈피 다시 쓰기 0.7~3.0초,
쪽마다 `insert_pdf` 최대 3.8초. 그래서
- 배경 스레드에서 돌리고(진행·취소),
- **이어진 쪽은 한 번에** 복사한다(`insert_pdf(from_page, to_page)`) — 쪽마다 부르면 호출이 쪽수만큼이고,
  같은 글꼴·그림을 부를 때마다 다시 복사해 저장 정리(`garbage=4`)도 무거워진다.
  덤으로 한 번에 복사한 구간 안의 쪽 사이 링크가 살아남는다(쪽마다 복사하면 끊겼다).
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from viewer.i18n import tr


class Cancelled(Exception):
    """진행 콜백이 False 를 돌려줬다(사용자가 진행창에서 취소)."""


def runs(plan, src: str):
    """plan([('own', i) | ('ext', 경로, 쪽)]) → 이어진 구간 목록 [(경로|None, 처음, 끝, [own 쪽들])].

    같은 파일의 쪽이 1씩 늘면 한 구간이다. 'own' 은 경로 None 으로 둔다.
    붙여넣기 쪽이 원본 파일 자신이면(같은 문서 안 복사) 'own' 과 섞지 않고 따로 둔다 — 책갈피는 'own' 만 따라간다."""
    out = []
    for e in plan:
        if e[0] == "own":
            key, pg = None, int(e[1])
        else:
            key, pg = str(e[1]), int(e[2])
        if out and out[-1][0] == key and out[-1][2] == pg - 1:
            k, a, _b, owns = out[-1]
            out[-1] = (k, a, pg, owns + ([pg] if key is None else []))
        else:
            out.append((key, pg, pg, [pg] if key is None else []))
    return out


def apply_toc(doc, bms) -> int:
    """책갈피 [(제목, 쪽 1-based, 레벨 0-based)] 를 **열린 문서에 바로** 넣는다(저장 전). 넣은 개수.

    종전에는 저장한 파일을 `pdf_bookmarker.apply_bookmarks_to_pdf`(pypdf)로 **통째로 다시 읽고 다시 썼다** —
    순수 파이썬이라 GIL 을 쥐어 배경 스레드여도 창이 섰고(실측 0.7~6초), 파일을 두 번 썼다. 모양은 그대로 맞춘다:
    제목의 '／' → '/', 굵게, **펼친 상태**(PyMuPDF 는 늘 접힌 `/Count -1` 로 쓰므로 양수로 고친다), 레벨은 윗 항목 +1 까지."""
    import fitz
    toc, prev = [], 0
    for title, page, level in bms:
        lvl = int(level) + 1
        lvl = 1 if not toc else max(1, min(lvl, prev + 1))
        t = str(title).replace("／", "/") or tr("(제목 없음)")
        toc.append([lvl, t, int(page), {"kind": fitz.LINK_GOTO, "page": int(page) - 1,
                                        "to": fitz.Point(0, 0), "bold": True}])
        prev = lvl
    doc.set_toc(toc)
    for e in doc.get_toc(simple=False):
        xr = (e[3] or {}).get("xref")
        if not xr:
            continue
        typ, val = doc.xref_get_key(xr, "Count")
        if typ == "int" and val.startswith("-"):
            doc.xref_set_key(xr, "Count", val[1:])
    return len(toc)


class TocUnreadable(RuntimeError):
    """원본에 책갈피가 있는데 읽지 못했다 — '없음' 으로 저장하면 모두 사라진다(261211-224)."""


def toc_rows(toc) -> list:
    """`get_toc` 값 → 책갈피창 저장 값과 같은 꼴 [(제목, 쪽 1-based, 레벨 0-based)] — 둘을 견줄 때."""
    return [((e[1] or "").strip() or tr("(제목 없음)"), max(1, int(e[2])), int(e[0]) - 1) for e in toc]


def read_toc(doc, simple: bool = False) -> list:
    """문서의 책갈피 전부(`get_toc`, `simple` = 견주기만 할 때 — 빠르다). 책갈피 뿌리가 있는데 하나도 읽지 못했으면 `TocUnreadable`."""
    try:
        def real(e):
            if (e[1] or "").strip() or int(e[2]) >= 1:
                return True
            try:
                return doc.xref_get_key(int(e[3]["xref"]), "Title")[0] != "null"
            except Exception:
                return False

        got = doc.get_toc(simple=simple) or []
        if simple and any(not (e[1] or "").strip() and int(e[2]) < 1 for e in got):
            got = doc.get_toc(simple=False) or []
        # 깨진 항목은 빈 제목·쪽 없음으로 나온다(제목 키가 없다) — 책갈피가 아니다. 그것뿐이면 읽지 못한 것이다
        toc = [e for e in got if real(e)]
        if not toc:
            t, v = doc.xref_get_key(doc.pdf_catalog(), "Outlines")
            if t == "xref" and doc.xref_get_key(int(v.split()[0]), "First")[0] == "xref":
                raise ValueError("outline")
        return toc
    except Exception:
        raise TocUnreadable(tr("원본의 책갈피를 읽지 못했습니다 — 그대로 덮어쓰면 책갈피가 모두 사라지므로 저장하지 않았습니다.\n"
                               "편집은 그대로 남아 있습니다. 책갈피 없이라도 남기려면 '다른 이름으로 저장' 을 하세요."))


_TAIL = re.compile(r"^\[\s*(?:\d+\s+\d+\s+R|\d+)\s*(/(?:XYZ|Fit[A-Z]*)[\s\d.+\-nul]*)\]$")


def _dest_tail(sdoc, xref, names) -> str:
    """책갈피 목적지의 쪽 뒤 부분(`/XYZ 30 700 0`)을 글자 그대로 — 회전·크롭과 상관없는 PDF 좌표다. 모르면 ''."""
    for key in ("Dest", "A/D"):
        t, v = sdoc.xref_get_key(xref, key)
        if t == "null":
            continue
        if t == "xref":
            v = sdoc.xref_object(int(v.split()[0]), compressed=True)
            t = "array" if v.startswith("[") else t
        if t == "array":
            m = _TAIL.match(v.strip())
            return m.group(1).strip() if m else ""
        if t in ("string", "name"):                      # 이름 목적지 — 새 문서에는 이름표가 없으니 풀어서 쓴다
            if not names:
                names.update(sdoc.resolve_names() or {"": {}})
            d = names.get(v.lstrip("/")) or {}
            if d.get("to"):
                return "/XYZ %g %g %g" % (d["to"][0], d["to"][1], d.get("zoom") or 0)
            return str(d.get("dest") or "").strip()
    return ""


def carry_toc(sdoc, odoc, toc, posmap) -> int:
    """261211-224(§4.7.9): **고치지 않은** 책갈피를 새 쪽 번호로 그대로 옮긴다 — 쪽 안 위치·확대·색·굵게·기울임·펼침·웹 주소 동작까지.
    지운 쪽의 책갈피는 버리고(하위는 윗 항목 +1 단계로), 쪽이 없는 것(웹 주소·끊긴 것)은 남긴다. 옮긴 개수."""
    import fitz
    rows, srcs, prev = [], [], 0
    for lv, title, page, d in toc:
        d = dict(d or {})
        sx = d.pop("xref", None)
        goto = d.get("kind") in (fitz.LINK_GOTO, fitz.LINK_NAMED) and int(page) >= 1
        if goto:
            if int(page) - 1 not in posmap:
                continue
            page = posmap[int(page) - 1] + 1
            d.update(kind=fitz.LINK_GOTO, page=page - 1)
        else:
            page = -1
            if d.get("kind") in (fitz.LINK_GOTO, fitz.LINK_NAMED):
                d = {k: v for k, v in d.items() if k in ("color", "bold", "italic")} | {"kind": fitz.LINK_NONE}
        lv = 1 if not rows else max(1, min(int(lv), prev + 1))
        rows.append([lv, title, page, d])
        srcs.append((sx, goto))
        prev = lv
    if not rows:
        return 0
    odoc.set_toc(rows)
    names: dict = {}
    for ox, row, (sx, goto) in zip(odoc.get_outline_xrefs(), rows, srcs):
        if not sx:
            continue
        if goto:
            tail = _dest_tail(sdoc, sx, names)
            if tail:
                odoc.xref_set_key(ox, "A", "<</S/GoTo/D[%d 0 R%s]>>" % (odoc.page_xref(row[2] - 1), tail))
        t, v = odoc.xref_get_key(ox, "Count")             # 펼침 = 양수, 접힘 = 음수
        if t == "int":
            st, sv = sdoc.xref_get_key(sx, "Count")
            n = v.lstrip("-")
            odoc.xref_set_key(ox, "Count", "-" + n if st == "int" and sv.startswith("-") else n)
    return len(rows)


def copy_info(sdoc, odoc) -> int:
    """원본 PDF 정보(Info)·XMP 를 새 문서로 그대로 옮긴다 (마스터 §4.7.9, 261107-35). 옮긴 Info 키 수.

    새 문서(`fitz.open()` + `insert_pdf`)는 정보 사전이 비어 제목·작성자·Producer 와 PolyPDF 키(`PolyPDFTextLayer`·`PolyPDFHash`)가
    사라졌다. **키마다** 옮긴다 — `set_metadata` 는 사전을 통째로 바꾼다. 날짜(ModDate)도 원본 그대로 — 다른 저장 길(책갈피 [저장]·
    `_finalize_save`)도 바꾸지 않는다. 끼운 다른 PDF 의 정보는 가져오지 않는다(이 파일의 정보만).
    261108-5(텍스트 창 SOT §5.4.2 '쪽 편집 저장 뒤'): 글자층 **확인 기록**은 지금 쪽들의 상태라 옮기지 않는다 — 쓴 기록은 옮긴다."""
    import fitz
    from viewer.text_apply import TEXT_LAYER_CHECK_KEY
    n = 0
    try:
        si = sdoc.xref_get_key(-1, "Info")
        if si[0] == "xref":
            sx = int(si[1].split()[0])
            oi = odoc.xref_get_key(-1, "Info")
            if oi[0] != "xref":                           # 빈 정보 사전을 만든다(`set_metadata({})` 는 만들지 않는다)
                nx = odoc.get_new_xref()
                odoc.update_object(nx, "<<>>")
                odoc.xref_set_key(-1, "Info", "%d 0 R" % nx)
                oi = odoc.xref_get_key(-1, "Info")
            if oi[0] == "xref":
                ox = int(oi[1].split()[0])
                for k in sdoc.xref_get_keys(sx):
                    if k == TEXT_LAYER_CHECK_KEY:
                        continue
                    t, v = sdoc.xref_get_key(sx, k)
                    if t == "xref":                       # 간접 객체 — 값(문자열 등)을 그대로
                        v = sdoc.xref_object(int(v.split()[0]), compressed=True)
                    if t in ("null",) or not v:
                        continue
                    if t == "string":                     # 읽으면 풀린 글이 온다 — PDF 문자열로 다시 싸서
                        v = fitz.get_pdf_str(v)
                    odoc.xref_set_key(ox, k, v)
                    n += 1
    except Exception:
        pass
    try:
        xml = sdoc.get_xml_metadata()
        if xml:
            odoc.set_xml_metadata(xml)
    except Exception:
        pass
    return n


def carry_links(sdoc, odoc, ownpos) -> int:
    """261116-16(§4.7.9, 사용자 보고 '목차를 다른 페이지로 옮기면, 하이퍼링크가 사라져'): 남은 원본 쪽의 **문서 안 링크**를
    새 쪽 번호로 다시 넣는다. 넣은 수.

    `insert_pdf` 는 같은 호출로 복사한 구간 안을 가리키는 링크만 남긴다 — 쪽을 옮겨 구간이 갈리면 구간을 넘는 링크(목차 줄 전부 등)가
    사라졌다. 원본 쪽마다 `LINK_GOTO`·쪽이 풀린 `LINK_NAMED` 를 지우고(살아남은 것도 — 겹치지 않게) 원본에서 다시 읽어 넣는다:
    대상은 `ownpos`(지운 쪽을 가리키면 버린다), 자리는 원본 화면 좌표 × `derotation_matrix`(`insert_link` 는 회전 전 좌표).
    회전·크롭을 넣기 전에 부른다(새 쪽은 아직 원본과 같은 `/Rotate`). 웹·다른 파일 링크는 건드리지 않는다."""
    import fitz
    kinds = (fitz.LINK_GOTO, fitz.LINK_NAMED)
    n = 0
    for sp, op in (ownpos or {}).items():
        try:
            spg = sdoc[int(sp)]
            src = [l for l in (spg.get_links() or []) if l.get("kind") in kinds
                   and isinstance(l.get("page"), int) and l["page"] >= 0 and l.get("from") is not None]
            opg = odoc[int(op)]
            old = [l for l in (opg.get_links() or []) if l.get("kind") in kinds]
        except Exception:
            continue
        if not src and not old:
            continue
        for l in old:
            try:
                opg.delete_link(l)
            except Exception:
                pass
        mat = spg.derotation_matrix
        for l in src:
            t = ownpos.get(int(l["page"]))
            if t is None:
                continue                                   # 지운 쪽을 가리키던 링크
            d = {"kind": fitz.LINK_GOTO, "from": fitz.Rect(l["from"]) * mat, "page": int(t)}
            if l.get("to") is not None:
                d["to"] = l["to"]
            try:
                opg.insert_link(d)
                n += 1
            except Exception:
                pass
    return n


def build(src, plan, bookmarks_raw, recon, book_tmp, progress=None, crops=None, rotations=None, alias=None,
          lost_ok: bool = False) -> dict:
    """새 PDF 를 만들고 {"path": 만든 임시 파일, "pages": 쪽수, "calls": insert_pdf 호출 수} 를 돌려준다.

    `progress(done, total, label) -> bool` 이 False 면 `Cancelled` (임시 파일은 지운다).
    책갈피는 남은 원본 쪽만 새 번호로 옮기고 지운 쪽 책갈피는 버린다(종전과 같다).
    `bookmarks_raw` = 책갈피창에서 **고친** 값(`[]` = 모두 지움). **None = 고치지 않았거나 모름** — 원본에서 읽어 그대로 옮긴다(261211-224).
    읽지 못하면 `TocUnreadable`(`lost_ok` — 새 이름으로 저장이라 원본이 남을 때만 책갈피 없이 간다).
    `crops` = 저장 전 크롭 {원본 쪽: 보이는 방향 여백 % 또는 None(해제)} — 새 순서의 그 쪽에 CropBox 로(261010-13, §4.7.15).
    `alias` = {(붙여넣기 경로, 쪽): 원본 쪽} — 쪽 나누기 조각(§4.7.15)처럼 원본 쪽을 **대신하는** 붙인 쪽. 그 원본 쪽의
    책갈피만 그 자리로 옮긴다(크롭·회전은 조각에 이미 들어 있어 건드리지 않는다, 261012-2)."""
    import fitz
    src, recon, book_tmp = Path(src), Path(recon), Path(book_tmp)

    def tick(d, t, label):
        if progress is not None and progress(d, t, label) is False:
            raise Cancelled()

    total = max(1, len(plan))
    try:
        sdoc = fitz.open(str(src))
        orig_toc = None
        try:
            orig_toc = read_toc(sdoc)
        except TocUnreadable:
            if bookmarks_raw is None and not lost_ok:
                sdoc.close()
                raise
        ext = {}
        odoc = fitz.open()
        ownpos, outc, calls = {}, 0, 0
        bmpos = {}                                  # alias — 책갈피만 따라가는 자리
        alias = {(str(k[0]), int(k[1])): int(v) for k, v in (alias or {}).items()}
        try:
            for key, a, b, owns in runs(plan, str(src)):
                tick(outc, total, tr("쪽 복사 중"))
                if key is None:
                    doc = sdoc
                else:
                    doc = ext.get(key)
                    if doc is None:
                        doc = sdoc if key == str(src) else fitz.open(key)
                        ext[key] = doc
                a2, b2 = max(0, a), min(doc.page_count - 1, b)
                if a2 > b2:
                    continue
                odoc.insert_pdf(doc, from_page=a2, to_page=b2)
                calls += 1
                for pg in range(a2, b2 + 1):
                    if key is None:
                        ownpos[pg] = outc
                    elif (key, pg) in alias and alias[(key, pg)] not in bmpos:
                        bmpos[alias[(key, pg)]] = outc
                    outc += 1
            if outc == 0:
                raise RuntimeError("저장할 페이지가 없습니다.")
            carry_links(sdoc, odoc, ownpos)               # 261116-16(§4.7.9): 문서 안 링크를 새 쪽 번호로 — 회전·크롭 전에
            if rotations:
                # 261011-2(§4.7.16): 저장 전 회전 → 새 순서의 그 쪽 `/Rotate` — 크롭보다 먼저(크롭 여백은 보이는 방향 기준)
                from viewer import page_rotate as _pr
                for sp, dg in rotations.items():
                    if int(sp) in ownpos:
                        _pr.rotate_page(odoc[ownpos[int(sp)]], dg)
            if crops:
                from viewer import page_crop as _pc
                for sp, m in crops.items():
                    if int(sp) in ownpos:
                        _pc.apply_margins(odoc[ownpos[int(sp)]], m)
            # 책갈피: 지운 쪽 것은 버리고 남은 원본 쪽은 새 번호로 — 저장 **전에** 같은 문서에(한 번에 쓴다)
            posmap = dict(bmpos)                          # 나눈 쪽 → 첫 조각, 남은 원본 쪽이 있으면 그쪽이 먼저
            posmap.update(ownpos)
            if bookmarks_raw and [tuple(x) for x in bookmarks_raw] == toc_rows(orig_toc or []):
                bookmarks_raw = None                      # 고친 것이 없다 — 원본 모양 그대로
            if bookmarks_raw is None:
                n_bm = carry_toc(sdoc, odoc, orig_toc or [], posmap)
            else:
                bms = [(t, posmap[p1 - 1] + 1, lv) for (t, p1, lv) in bookmarks_raw if (p1 - 1) in posmap]
                n_bm = len(bms)
                if bms:
                    apply_toc(odoc, bms)
            copy_info(sdoc, odoc)                         # 261107-35(§4.7.9): 원본 정보·XMP 를 그대로
            from viewer.toc_page import carry_marks       # 261116-15(§4.7.29): 목차 쪽 표식도 새 자리로(insert_pdf 는 옮기지 않는다)
            carry_marks(sdoc, odoc, ownpos)
            tick(outc, total, tr("저장 중"))
            odoc.save(str(recon), garbage=4, deflate=True)
        finally:
            odoc.close()
            for d in ext.values():
                if d is not sdoc:
                    try:
                        d.close()
                    except Exception:
                        pass
            sdoc.close()
        tick(total, total, tr("원본에 놓을 준비"))
        return {"path": str(recon), "pages": outc, "calls": calls, "bookmarks": n_bm}
    except BaseException:
        for t in (recon, book_tmp):
            try:
                if t.exists():
                    os.remove(str(t))
            except Exception:
                pass
        raise
