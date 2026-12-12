# -*- coding: utf-8 -*-
"""Word 머리글·바닥글 (형식 변환 SOT §1.1) — pdf2docx 가 만든 docx 에 넣는다(`proc._put_header_footer`).

종전의 python-docx 흐르는 '편집 가능' 쓰기는 261113-3 에 pdf2docx 길(§4.1 고침 8)로 바뀌어 지웠다.
"""
from __future__ import annotations

from viewer.convert import layout

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
_V = "urn:schemas-microsoft-com:vml"


def flow_sections(path, pages, starts, carries) -> dict:
    """Word 줄잇기(형식 변환 SOT §1.11, 261211-45) — pdf2docx 의 쪽마다 새 쪽 구역을 **새 장의 쪽만** 남기고 나머지는 이어지는 구역으로
    (구역은 그대로라 다단·머리글·여백은 남는다), 쪽을 넘어간 문장(`carries` = `[(앞 줄 글, 이은 글, 다음 쪽 첫 줄 글)]`)은 앞 문단에 잇는다.
    `starts` = 새 장으로 시작하는 쪽(첫 쪽 포함). 반환 `{"continuous": n, "carried": n}`."""
    from docx import Document
    from docx.enum.section import WD_SECTION
    out = Document(str(path))
    got = {"continuous": 0, "carried": 0}
    k = -1
    for i, s in enumerate(out.sections):
        new_page = i == 0 or s.start_type not in (WD_SECTION.CONTINUOUS, WD_SECTION.NEW_COLUMN)
        if not new_page:
            continue
        k += 1
        pg = pages[min(k, len(pages) - 1)] if pages else None
        if i > 0 and pg is not None and pg not in starts:
            s.start_type = WD_SECTION.CONTINUOUS
            got["continuous"] += 1
    if carries:
        paras = [p for p in out.paragraphs]
        norm = lambda t: "".join(str(t).split())
        for ta, joined, tb in carries:
            na, nb = norm(ta), norm(tb)
            if not na or not nb or not joined.startswith(ta.rstrip()):
                continue
            for j, p in enumerate(paras):
                if not norm(p.text).endswith(na):
                    continue
                nxt = next((q for q in paras[j + 1:] if norm(q.text)), None)
                if nxt is None or not norm(nxt.text).startswith(nb):
                    break
                # 사이에 표·그림 문단이 없어야 — 빈 문단(구역 끝)만
                between = paras[j + 1:paras.index(nxt)]
                if any(norm(q.text) for q in between):
                    break
                sep = joined[len(ta.rstrip()):len(joined) - len(tb.lstrip())] if joined.endswith(tb.lstrip()) else ""
                if sep:
                    p.add_run(sep)
                for r in list(nxt._p):
                    if r.tag.endswith("}r") or r.tag.endswith("}hyperlink"):
                        p._p.append(r)
                nxt._p.getparent().remove(nxt._p)
                paras.remove(nxt)
                got["carried"] += 1
                break
    out.save(str(path))
    return got


def no_hidden(path) -> dict:
    """글이 숨지 않게(형식 변환 SOT §1.3, 261116-30) — 만든 docx 를 마지막에 한 번 훑는다. Word 변환 길(pdf2docx·MS Word 모듈)이 모두 부른다.

    - 글이 든 문단의 줄 간격 `exact` → `atLeast`(Word '최소', 같은 값 — 글꼴 고유 줄 높이가 더 크면 Word 가 늘린다).
      261116-31 사용자 결정 '최소'로 바꾸기 — 쪽이 느는 것은 감수(261116-30 의 '정확히 + 하한 1.2배' 를 바꿈). 빈 문단은 그대로(1 pt 구역 끝·빈 머리글).
    - 표 행 높이 `exact` → `atLeast`(칸 글이 꺾이면 행이 자란다).
    - 글상자는 '도형을 글에 맞춤'(DrawingML `spAutoFit`, VML `mso-fit-shape-to-text`).
    반환: 바꾼 개수 `{"line": n, "row": n, "box": n}`."""
    import os
    import tempfile
    import zipfile
    from lxml import etree
    q = lambda ns, t: "{%s}%s" % (ns, t)
    n = {"line": 0, "row": 0, "box": 0}
    path = str(path)
    zin = zipfile.ZipFile(path)
    parts = {}
    for name in zin.namelist():
        if not (name == "word/document.xml" or (name.startswith("word/header") or name.startswith("word/footer"))
                and name.endswith(".xml")):
            continue
        root = etree.fromstring(zin.read(name))
        for p in root.iter(q(_W, "p")):
            if not "".join(t.text or "" for t in p.iter(q(_W, "t"))).strip():
                continue
            ppr = p.find(q(_W, "pPr"))
            sp = ppr.find(q(_W, "spacing")) if ppr is not None else None
            if sp is not None and sp.get(q(_W, "lineRule")) == "exact":
                sp.set(q(_W, "lineRule"), "atLeast")          # Word '최소' — 같은 값, 글꼴이 더 크면 Word 가 늘린다
                n["line"] += 1
        for h in root.iter(q(_W, "trHeight")):
            if h.get(q(_W, "hRule")) == "exact":
                h.set(q(_W, "hRule"), "atLeast")
                n["row"] += 1
        for bp in root.iter(q(_WPS, "bodyPr")):
            for old in list(bp):
                if old.tag in (q(_A, "noAutofit"), q(_A, "normAutofit"), q(_A, "spAutoFit")):
                    bp.remove(old)
            bp.insert(0, etree.Element(q(_A, "spAutoFit")))
            n["box"] += 1
        for tb in root.iter(q(_V, "textbox")):
            st = tb.get("style") or ""
            if "mso-fit-shape-to-text" not in st:
                tb.set("style", (st + ";" if st else "") + "mso-fit-shape-to-text:t")
                n["box"] += 1
        parts[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    if not any(n.values()):
        zin.close()
        return n
    fd, tmp = tempfile.mkstemp(suffix=".docx", dir=os.path.dirname(path) or ".")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for it in zin.infolist():
                zout.writestr(it, parts.get(it.filename) or zin.read(it.filename))
        zin.close()
        os.replace(tmp, path)
    except Exception:
        zin.close()
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return n


def put_math(path, eqs) -> int:
    """수식 표지(`@@M<번호>@@`) → Word 수식 `m:oMath`(형식 변환 SOT §1.4, 261202-2). 본문·머리글·바닥글(표 칸 포함)을 훑어
    표지가 든 글 조각을 나누고 그 자리에 수식을 끼운다. 표지가 두 조각에 걸치면 앞 조각으로 모은다. 넣은 수식 수."""
    if not eqs:
        return 0
    import copy
    import os
    import tempfile
    import zipfile
    from lxml import etree
    from viewer.convert import math_eq
    q = lambda ns, t: "{%s}%s" % (ns, t)       # noqa: E731
    wr, wt = q(_W, "r"), q(_W, "t")
    done = 0
    path = str(path)
    zin = zipfile.ZipFile(path)
    parts = {}

    def gather(p):
        """표지가 여러 조각(w:r)에 걸치면 첫 조각의 글로 모은다."""
        runs = [r for r in p.iter(wr) if r.find(wt) is not None]
        texts = ["".join(t.text or "" for t in r.iter(wt)) for r in runs]
        full = "".join(texts)
        starts, pos = [], 0
        for s in texts:
            starts.append(pos)
            pos += len(s)
        for m in math_eq.TOKEN_RE.finditer(full):
            a = max(i for i, s0 in enumerate(starts) if s0 <= m.start())
            b = max(i for i, s0 in enumerate(starts) if s0 < m.end())
            if a == b:
                continue
            ts = [list(r.iter(wt)) for r in runs[a:b + 1]]
            first = ts[0][0]
            first.text = "".join(texts[a:b + 1])
            first.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            for t in ts[0][1:]:
                t.text = ""
            for tl in ts[1:]:
                for t in tl:
                    t.text = ""
            return True
        return False

    for name in zin.namelist():
        if not (name == "word/document.xml" or (name.startswith("word/header") or name.startswith("word/footer"))
                and name.endswith(".xml")):
            continue
        root = etree.fromstring(zin.read(name))
        hit = False
        for p in list(root.iter(q(_W, "p"))):
            if not math_eq.TOKEN_RE.search("".join(t.text or "" for t in p.iter(wt))):
                continue
            for _ in range(50):
                if not gather(p):
                    break
            for r in list(p.iter(wr)):
                ts = list(r.iter(wt))
                if len(ts) != 1 or not math_eq.TOKEN_RE.search(ts[0].text or ""):
                    continue
                parent = r.getparent()
                at = parent.index(r)
                new = []
                for text, num in math_eq.split_tokens(ts[0].text or ""):
                    if num is None:
                        if text:
                            c = copy.deepcopy(r)
                            t = c.find(wt) if c.find(wt) is not None else next(c.iter(wt))
                            t.text = text
                            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                            new.append(c)
                        continue
                    e = eqs.get(num)
                    if e is None:
                        continue
                    try:
                        new.append(etree.fromstring(e.omml()))
                        done += 1
                    except Exception:
                        c = copy.deepcopy(r)
                        next(c.iter(wt)).text = e.linear()
                        new.append(c)
                parent.remove(r)
                for k, el in enumerate(new):
                    parent.insert(at + k, el)
                hit = True
        if hit:
            parts[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    if not parts:
        zin.close()
        return 0
    fd, tmp = tempfile.mkstemp(suffix=".docx", dir=os.path.dirname(path) or ".")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for it in zin.infolist():
                zout.writestr(it, parts.get(it.filename) or zin.read(it.filename))
        zin.close()
        os.replace(tmp, path)
    except Exception:
        zin.close()
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return done


def set_hf_distance(sec, per_page) -> None:
    """머리글·바닥글 자리 = 원본 머리말 위쪽·꼬리말 아래쪽(쪽 높이 비율로 옮긴다)."""
    from docx.shared import Pt
    ph = sec.page_height.pt
    edges = [e for es in per_page.values() for e in es]
    heads = [e["rect"][1] / float(e.get("ph") or ph) for e in edges if e["where"] == "head"]
    foots = [e["rect"][3] / float(e.get("ph") or ph) for e in edges if e["where"] == "foot"]
    if heads:
        sec.header_distance = Pt(max(0.0, min(heads) * ph))
    if foots:
        sec.footer_distance = Pt(max(0.0, (1.0 - max(foots)) * ph))


def _page_field(run) -> None:
    """런 안에 Word 쪽 번호 필드(PAGE)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    for kind, text in (("begin", None), (None, " PAGE "), ("separate", None), (None, "1"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        elif text == " PAGE ":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        else:
            el = OxmlElement("w:t")
            el.text = text
        run._r.append(el)


def _header_footer(out, sec, plan) -> None:
    """머리말·꼬리말(형식 변환 SOT §1.1) — Word 머리글·바닥글 기능으로, 쪽 번호는 PAGE 필드, 홀·짝이 다르면 따로."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt
    al = {"LEFT": WD_ALIGN_PARAGRAPH.LEFT, "CENTER": WD_ALIGN_PARAGRAPH.CENTER, "RIGHT": WD_ALIGN_PARAGRAPH.RIGHT}
    if any(k in plan[w] for w in ("head", "foot") for k in ("ODD", "EVEN")):
        out.settings.odd_and_even_pages_header_footer = True
    for where in ("head", "foot"):
        for kind, lines in plan[where].items():
            if kind == "EVEN":
                part = sec.even_page_header if where == "head" else sec.even_page_footer
            else:
                part = sec.header if where == "head" else sec.footer
            part.is_linked_to_previous = False
            first = True
            for ln in lines:
                pw = sec.page_width.pt
                text, align, indent = layout.compose(ln, pw, sec.left_margin.pt, pw - sec.right_margin.pt)
                para = part.paragraphs[0] if first and part.paragraphs else part.add_paragraph()
                first = False
                para.alignment = al.get(align)
                pf = para.paragraph_format
                pf.left_indent = Pt(indent) if indent else None
                pf.space_before = pf.space_after = Pt(0)       # 기본 서식의 문단 뒤 간격이 바닥글을 위로 민다
                pf.line_spacing = 1.0
                bits = text.split(layout.NUM_TOKEN)
                for k, bit in enumerate(bits):
                    run = para.add_run(bit)
                    run.font.size = Pt(ln["size"])
                    run.font.bold = bool(ln["bold"])
                    run.font.name = layout.SERIF_FACE if ln["serif"] else layout.SANS_FACE
                    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), run.font.name)
                    if k < len(bits) - 1:
                        _page_field(para.add_run())
    start = plan.get("start")
    if start and int(start) > 1:
        pg = OxmlElement("w:pgNumType")
        pg.set(qn("w:start"), str(int(start)))
        sec._sectPr.append(pg)


# ---- 그림 바이트(형식 변환 SOT §1.8 덧붙임) ---------------------------------------------
JFIF_APP0 = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"


def word_image(data: bytes) -> bytes:
    """python-docx 가 읽을 수 있는 그림 바이트 — python-docx 는 JFIF·EXIF 머리 없는 JPEG(SOI 바로 뒤가 DQT — PDF 안 사진에 흔하다)를
    모른다(`UnrecognizedImageError` — Word 변환은 그 사진을 조용히 빼고, 문서 번역은 전체가 실패했다). 원본 바이트 앞에 JFIF 머리만
    붙이고(다시 압축 없음), 그래도 못 읽으면 PNG 로. 문서 번역·배경 그림이 쓴다(pdf2docx 는 같은 규칙을 고침 13 에 따로 — 가져온 모듈은 viewer 를 부르지 않는다)."""
    data = bytes(data or b"")
    if data[:3] == b"\xff\xd8\xff" and data[3:4] not in (b"\xe0", b"\xe1"):
        data = data[:2] + JFIF_APP0 + data[2:]
    try:
        from docx.image.image import Image
        Image.from_blob(data)
        return data
    except Exception:
        import fitz
        pix = fitz.Pixmap(data)
        if pix.n - pix.alpha >= 4:
            pix = fitz.Pixmap(fitz.csRGB, pix)
        return pix.tobytes("png")


# ---- 배경(형식 변환 SOT §1.6, 261203-2) ---------------------------------------------------
_EMU_PER_PT = 12700


def put_background(part, bgs, image) -> int:
    """머리글(`part` — 머리글 개체)에 배경 그림을 **글 뒤로·쪽 기준 원본 자리**로 띄운다 — Word 의 워터마크와 같은 방식(§1.6).
    python-docx 로 줄 안 그림을 넣은 뒤 `wp:inline` 을 `wp:anchor behindDoc="1"` 로 바꾼다. 넣은 수.
    `image(b)` → `(바이트, 형식)` 또는 None — 바이트는 넣을 때 꺼낸다(`layout.bg_image`, 261204-4)."""
    import io
    from copy import deepcopy
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.shared import Pt
    part.is_linked_to_previous = False
    p = part.paragraphs[0] if part.paragraphs else part.add_paragraph()
    n = 0
    for b in bgs or ():
        x0, y0, x1, y1 = b["rect"]
        img = image(b)
        if not img:
            continue
        try:
            run = p.add_run()
            run.add_picture(io.BytesIO(word_image(img[0])), width=Pt(x1 - x0), height=Pt(y1 - y0))   # JFIF 없는 JPEG(§1.8 덧붙임)
        except Exception:
            continue
        inline = run._r.find(".//" + qn("wp:inline"))
        if inline is None:
            continue
        anchor = parse_xml(
            '<wp:anchor %s distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="0" behindDoc="1" '
            'locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
            '<wp:positionH relativeFrom="page"><wp:posOffset>%d</wp:posOffset></wp:positionH>'
            '<wp:positionV relativeFrom="page"><wp:posOffset>%d</wp:posOffset></wp:positionV></wp:anchor>'
            % (nsdecls("wp"), int(round(x0 * _EMU_PER_PT)), int(round(y0 * _EMU_PER_PT))))
        for tag in ("wp:extent", "wp:effectExtent"):
            e = inline.find(qn(tag))
            if e is not None:
                anchor.append(deepcopy(e))
        anchor.append(parse_xml('<wp:wrapNone %s/>' % nsdecls("wp")))
        for tag in ("wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"):
            e = inline.find(qn(tag))
            if e is not None:
                anchor.append(deepcopy(e))
        inline.getparent().replace(inline, anchor)
        n += 1
    return n


# ---- 캡션·제목 스타일 (형식 변환 SOT §1.7) ------------------------------------
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _q(tag: str) -> str:
    return "{%s}%s" % (_W, tag)


def para_text(p) -> str:
    return "".join(t.text or "" for t in p.iter(_q("t")))


def _is_obj(el) -> bool:
    """Word 문서의 표·그림 개체 — 표, 또는 그림(`w:drawing`·`w:pict`)이 든 문단."""
    if el.tag == _q("tbl"):
        return True
    return el.tag == _q("p") and (next(el.iter(_q("drawing")), None) is not None or next(el.iter(_q("pict")), None) is not None)


def _is_empty(el) -> bool:
    return el.tag == _q("p") and not para_text(el).strip() and not _is_obj(el)


def _has_sect(el) -> bool:
    return el.tag == _q("p") and next(el.iter(_q("sectPr")), None) is not None


def _neighbor(p, step: int):
    """같은 부모에서 `step`(±1) 쪽으로 빈 문단을 `CAP_NEAR` 개까지 건너 처음 만나는 것이 개체면 그것."""
    from viewer.convert.structure import CAP_NEAR
    parent = p.getparent()
    kids = list(parent)
    i = kids.index(p) + step
    skipped = 0
    while 0 <= i < len(kids):
        el = kids[i]
        if _is_obj(el):
            return el
        if not _is_empty(el) or skipped >= CAP_NEAR or _has_sect(el):
            return None
        skipped += 1
        i += step
    return None


def set_pstyle(p, style_id: str) -> None:
    from lxml import etree
    ppr = p.find(_q("pPr"))
    if ppr is None:
        ppr = etree.SubElement(p, _q("pPr"))
        p.remove(ppr)
        p.insert(0, ppr)
    ps = ppr.find(_q("pStyle"))
    if ps is None:
        ps = etree.Element(_q("pStyle"))
        ppr.insert(0, ps)
    ps.set(_q("val"), style_id)


def _keep_next(p) -> None:
    from lxml import etree
    ppr = p.find(_q("pPr"))
    if ppr is None or ppr.find(_q("keepNext")) is not None:
        return
    st = ppr.find(_q("pStyle"))
    el = etree.Element(_q("keepNext"))
    if st is not None:
        st.addnext(el)
    else:
        ppr.insert(0, el)


def _split_runs(p, a: int, b: int):
    """문단의 [a, b) 글 자리를 런 경계로 떼어 그 런들(차례)을 돌려준다. 런이 글 하나(`w:t`)가 아니면 None(필드 없이 스타일만)."""
    import copy
    runs = [r for r in p if r.tag == _q("r") and r.find(_q("t")) is not None]
    pos = 0
    mid = []
    for r in runs:
        ts = [c for c in r if c.tag not in (_q("rPr"),)]
        txt = "".join(t.text or "" for t in r.iter(_q("t")))
        s, e = pos, pos + len(txt)
        pos = e
        if e <= a or s >= b:
            continue
        if len(ts) != 1 or ts[0].tag != _q("t"):
            return None
        cut = [(s, max(a, s)), (max(a, s), min(b, e)), (min(b, e), e)]
        pieces = []
        for k, (x, y) in enumerate(cut):
            if y <= x:
                continue
            c = copy.deepcopy(r)
            t = c.find(_q("t"))
            t.text = txt[x - s:y - s]
            t.set(_XML_SPACE, "preserve")
            pieces.append((k, c))
        for _k, c in pieces:
            r.addprevious(c)
        p.remove(r)
        mid += [c for k, c in pieces if k == 1]
    return mid or None


def _field_runs(proto, instr: str, result: str) -> list:
    """`proto` 런 모양으로 필드 런 다섯(시작·명령·나눔·결과·끝)."""
    import copy
    from lxml import etree
    out = []
    for kind in ("begin", "instr", "separate", "result", "end"):
        r = copy.deepcopy(proto)
        for c in list(r):
            if c.tag != _q("rPr"):
                r.remove(c)
        if kind == "instr":
            t = etree.SubElement(r, _q("instrText"))
            t.text = instr
            t.set(_XML_SPACE, "preserve")
        elif kind == "result":
            t = etree.SubElement(r, _q("t"))
            t.text = result
        else:
            etree.SubElement(r, _q("fldChar")).set(_q("fldCharType"), kind)
        out.append(r)
    return out


def word_caption(p, cap, value, note: str, restart: bool) -> bool:
    """문단 `p` 를 캡션으로 — 스타일 `Caption`, 마지막 번호 숫자 자리에 `SEQ <라벨>` 필드(`restart` 면 `\\r 번호`), 뒤에 `note`.
    번호가 없거나 런을 뗄 수 없으면 스타일만. 필드를 넣었으면 True."""
    import copy
    set_pstyle(p, "Caption")
    if value is None or not cap.get("num_at"):
        return False
    a, b = cap["num_at"]
    mid = _split_runs(p, a, b)
    if not mid:
        return False
    instr = " SEQ %s \\* ARABIC%s " % (cap["label"], (" \\r %d" % int(value)) if restart else "")
    new = _field_runs(mid[0], instr, str(int(value)))
    if note:
        r = copy.deepcopy(mid[0])
        r.find(_q("t")).text = note
        r.find(_q("t")).set(_XML_SPACE, "preserve")
        new.append(r)
    for r in new:
        mid[0].addprevious(r)
    for r in mid:
        p.remove(r)
    return True


def plain_structure_styles(doc, used) -> None:
    """원본 모양·줄잇기(§1.7 '모양') — 쓴 `Heading n`·`Caption` 스타일 정의에서 글자·문단 서식을 비우고 개요 수준만 남긴다
    (글꼴·크기·간격은 원본 맞춤 그대로 — 쪽 맞춤 §1.2)."""
    from lxml import etree
    root = doc.styles.element
    for st in root.iter(_q("style")):
        sid = st.get(_q("styleId"))
        if sid not in used:
            continue
        for tag in ("rPr", "pPr"):
            el = st.find(_q(tag))
            if el is None:
                continue
            keep = [c for c in el if c.tag == _q("outlineLvl")] if tag == "pPr" else []
            for c in list(el):
                if c not in keep:
                    el.remove(c)
        if sid.startswith("Heading"):
            ppr = st.find(_q("pPr"))
            if ppr is None:
                ppr = etree.SubElement(st, _q("pPr"))
            if ppr.find(_q("outlineLvl")) is None:
                etree.SubElement(ppr, _q("outlineLvl")).set(_q("val"), str(int(sid[7:]) - 1))


def page_of_paragraphs(doc, pages):
    """본문 위 단계 요소 → 쪽(원본 쪽 번호). pdf2docx 는 쪽마다 새 쪽 구역 + 단 나눔용 이어지는 구역(§1.5) — 새 쪽 구역의 차례 = 쪽 차례."""
    from docx.enum.section import WD_SECTION
    secs = list(doc.sections)
    starts = [i == 0 or s.start_type not in (WD_SECTION.CONTINUOUS, WD_SECTION.NEW_COLUMN) for i, s in enumerate(secs)]
    pages = [int(p) for p in pages]
    out = []
    si, k = 0, 0
    for el in doc.element.body:
        if el.tag == _q("sectPr"):
            continue
        out.append((el, pages[min(k, len(pages) - 1)] if pages else 0))
        if _has_sect(el):
            si += 1
            if si < len(starts) and starts[si]:
                k += 1
    return out


def _br_lines(p) -> list:
    """문단의 줄(줄 바꿈 `w:br` 로 나뉜 글) — pdf2docx 는 가까운 줄들을 한 문단에 줄 바꿈으로 묶는다(제목 + 본문 첫 줄)."""
    out = [""]
    for r in p:
        if r.tag != _q("r"):
            continue
        for c in r:
            if c.tag == _q("br"):
                out.append("")
            elif c.tag == _q("t"):
                out[-1] += c.text or ""
    return out


def _br_shapes(p) -> list:
    """줄(`_br_lines` 와 같은 차례)마다 `{"size","bold"}` — 그 줄 런들의 가장 흔한 모양(번호 제목 판정 §1.9)."""
    cnts = [{}]
    for r in p:
        if r.tag != _q("r"):
            continue
        k = _run_key(r)
        for c in r:
            if c.tag == _q("br"):
                cnts.append({})
            elif c.tag == _q("t") and k is not None and (c.text or "").strip():
                cnts[-1][k] = cnts[-1].get(k, 0) + len(c.text)
    out = []
    for cnt in cnts:
        k = max(cnt.items(), key=lambda kv: kv[1])[0] if cnt else None
        out.append({"size": int(k[1]) / 2.0 if k and k[1] else None, "bold": bool(k and k[2])})
    return out


def _split_at_br(p) -> list:
    """줄 바꿈마다 문단을 나눈다(문단 서식 복사, 뒤 문단 위 간격 0) — 책갈피 제목 줄만 제목 스타일을 받게(§1.7).
    런 안에 줄 바꿈과 글이 섞였으면 나누지 않는다(문단 하나 그대로)."""
    import copy
    runs = [r for r in p if r.tag == _q("r")]
    if any(r.find(_q("br")) is not None and len([c for c in r if c.tag != _q("rPr")]) > 1 for r in runs):
        return [p]
    ppr = p.find(_q("pPr"))
    parts, cur = [p], p
    for r in runs:
        if r.find(_q("br")) is not None:
            new = p.makeelement(_q("p"), {})
            if ppr is not None:
                np = copy.deepcopy(ppr)
                for e in np.iter(_q("sectPr")):
                    e.getparent().remove(e)
                sp = np.find(_q("spacing"))
                if sp is not None:
                    sp.set(_q("before"), "0")
                new.append(np)
            cur.addnext(new)
            p.remove(r)
            cur = new
            parts.append(new)
            continue
        if cur is not p:
            p.remove(r)
            cur.append(r)
    sect = ppr.find(_q("sectPr")) if ppr is not None else None
    if sect is not None and len(parts) > 1 and parts[-1].find(_q("pPr")) is not None:
        ppr.remove(sect)                                  # 구역 끝은 마지막 조각에(쪽 구역이 어긋나지 않게)
        parts[-1].find(_q("pPr")).append(sect)
    return parts


def put_structure(path, pages, headings, *, plain_styles: bool = True) -> dict:
    """pdf2docx 가 만든 docx 에 캡션·제목 스타일(형식 변환 SOT §1.7). 반환 `{"heading": n, "caption": n, "field": n}`."""
    from docx import Document
    from viewer.convert import structure as S
    doc = Document(str(path))
    n = {"heading": 0, "caption": 0, "field": 0}
    used = set()
    placed = page_of_paragraphs(doc, pages)
    paras = []                               # (문단, 쪽) — 표 칸 안 문단도 그 표의 쪽
    for el, pg in placed:
        if el.tag == _q("p"):
            paras.append((el, pg))
        else:
            paras += [(p, pg) for p in el.iter(_q("p"))]
    if headings:
        if not getattr(headings, "body_size", 0):          # 번호 제목(§1.9)의 '본문보다 큼' 기준 = 가장 흔한 글자 크기
            cnt = {}
            for p, _pg in paras:
                k = _para_key(p)
                if k and k[1]:
                    cnt[k[1]] = cnt.get(k[1], 0) + len(para_text(p))
            if cnt:
                headings.body_size = int(max(cnt.items(), key=lambda kv: kv[1])[0]) / 2.0
        for p, pg in paras:
            segs = _br_lines(p)
            if not headings.by_page and any(a.tag == _q("tc") for a in p.iterancestors()):
                continue                                   # 번호 제목(§1.9)은 표 칸 안 글에서 찾지 않는다
            shapes = _br_shapes(p)
            lvs = [headings.level(pg, t, **sh) for t, sh in zip(segs, shapes)]
            if not any(lvs):
                continue
            parts = _split_at_br(p) if len(segs) > 1 else [p]
            for q, lv in zip(parts, lvs):
                if lv:
                    sid = "Heading%d" % min(int(lv), S.WORD_HEADING_MAX)
                    set_pstyle(q, sid)
                    used.add(sid)
                    n["heading"] += 1
        paras = [(p, pg) for el, pg in page_of_paragraphs(doc, pages)
                 for p in ([el] if el.tag == _q("p") else el.iter(_q("p")))]
    caps = []
    for p, _pg in paras:
        if p.find(_q("pPr")) is not None and p.find(_q("pPr")).find(_q("pStyle")) is not None \
                and str(p.find(_q("pPr")).find(_q("pStyle")).get(_q("val"))).startswith("Heading"):
            continue
        cap = S.parse_caption(para_text(p))
        if cap is None:
            continue
        cands = [(side, el) for side, el in (("TOP", _neighbor(p, 1)), ("BOTTOM", _neighbor(p, -1))) if el is not None]
        if not cands:
            continue                                  # 붙일 표·그림이 없으면 본문 글(§1.7)
        want = "TOP" if cap["kind"] == "table" else "BOTTOM"
        cands.sort(key=lambda c: (0 if S._same_kind(cap["kind"], "table" if c[1].tag == _q("tbl") else "image") else 1,
                                  0 if c[0] == want else 1))
        side, obj = cands[0]
        if not _has_sect(p) and not _has_sect(obj):
            p.getparent().remove(p)
            (obj.addprevious if side == "TOP" else obj.addnext)(p)
        if side == "TOP":
            _keep_next(p)
        caps.append((p, cap))
    order = {id(p): k for k, p in enumerate(doc.element.body.iter(_q("p")))}
    caps.sort(key=lambda c: order.get(id(c[0]), 0))
    num, cnt = S.Numberer(), S.Counter()
    for p, cap in caps:
        value, note = num.take(cap)
        restart = value is not None and cnt.restart(cap["label"], value)
        if word_caption(p, cap, value, note, restart):
            n["field"] += 1
        n["caption"] += 1
    if caps:
        used.add("Caption")
    if plain_styles:
        if n["heading"] or n["caption"]:
            plain_structure_styles(doc, used)
        n["styles"] = put_text_styles(doc, {id(p): cap["kind"] for p, cap in caps})     # §1.9 ⑤(261211-42)
    elif not (n["heading"] or n["caption"]):
        return n
    doc.save(str(path))
    return n


# ---- §1.9 ⑤ 스타일 — 실제 모양을 든 문서 스타일, 같은 직접 서식은 걷는다(261211-42) -----------------------
_RPR_KEYS = ("rFonts", "b", "bCs", "color", "sz", "szCs")


def _run_key(r):
    """런의 (글꼴, 크기 반 pt, 굵음, 색) — 직접 서식에서."""
    rpr = r.find(_q("rPr"))
    if rpr is None:
        return None
    f = rpr.find(_q("rFonts"))
    font = (f.get(_q("eastAsia")) or f.get(_q("ascii")) or "") if f is not None else ""
    sz = rpr.find(_q("sz"))
    b = rpr.find(_q("b"))
    c = rpr.find(_q("color"))
    return (font, sz.get(_q("val")) if sz is not None else "",
            b is not None and b.get(_q("val"), "1") not in ("0", "false"),
            (c.get(_q("val")) or "").upper() if c is not None else "")


def _runs_text(p):
    for r in p.iter(_q("r")):
        t = "".join(x.text or "" for x in r.iter(_q("t")))
        if t.strip():
            yield r, len(t)


def _para_key(p):
    cnt = {}
    for r, n in _runs_text(p):
        k = _run_key(r)
        if k is not None:
            cnt[k] = cnt.get(k, 0) + n
    return max(cnt.items(), key=lambda kv: kv[1])[0] if cnt else None


def _rpr_el(key):
    from lxml import etree
    rpr = etree.Element(_q("rPr"))
    font, sz, bold, color = key
    if font:
        f = etree.SubElement(rpr, _q("rFonts"))
        for a in ("ascii", "hAnsi", "eastAsia", "cs"):
            f.set(_q(a), font)
    if bold:
        etree.SubElement(rpr, _q("b"))
        etree.SubElement(rpr, _q("bCs"))
    if color:
        etree.SubElement(rpr, _q("color")).set(_q("val"), color)
    if sz:
        etree.SubElement(rpr, _q("sz")).set(_q("val"), sz)
        etree.SubElement(rpr, _q("szCs")).set(_q("val"), sz)
    return rpr


def _set_style(doc, sid: str, name: str, key, based: str | None = None):
    """문단 스타일 `sid` 를 만들거나(있으면 글자 서식만 바꿔) 글자 서식 = `key`."""
    from lxml import etree
    root = doc.styles.element
    st = next((e for e in root.iter(_q("style")) if e.get(_q("styleId")) == sid), None)
    if st is None:
        st = etree.SubElement(root, _q("style"))
        st.set(_q("type"), "paragraph")
        st.set(_q("customStyle"), "1")
        st.set(_q("styleId"), sid)
        etree.SubElement(st, _q("name")).set(_q("val"), name)
        etree.SubElement(st, _q("basedOn")).set(_q("val"), based or "Normal")
        etree.SubElement(st, _q("qFormat"))
    old = st.find(_q("rPr"))
    if old is not None:
        st.remove(old)
    st.append(_rpr_el(key))


def _strip_same(p, key) -> int:
    """문단 런의 직접 서식 중 스타일(`key`)과 같은 것만 걷는다 — 다른 것(굵은 낱말·다른 색)은 그대로."""
    n = 0
    for r in p.iter(_q("r")):
        k = _run_key(r)
        rpr = r.find(_q("rPr"))
        if k is None or rpr is None:
            continue
        same = {"rFonts": k[0] == key[0], "b": k[2] == key[2], "bCs": k[2] == key[2], "color": k[3] == key[3],
                "sz": k[1] == key[1], "szCs": k[1] == key[1]}
        for tag in _RPR_KEYS:
            el = rpr.find(_q(tag))
            if el is not None and same[tag]:
                rpr.remove(el)
                n += 1
    return n


def put_text_styles(doc, cap_kind: dict) -> dict:
    """§1.9 ⑤ — 문서 전체에 스타일: 본문(글꼴·크기·굵기·색 무리마다 `본문`·`본문 2`…, 글자 수 많은 차례), 제목 n(그 깊이 제목 줄의
    가장 흔한 모양), 표 캡션·그림 캡션, 표 내용. 문단은 그 스타일을 쓰고, 런의 직접 서식 중 스타일과 같은 것은 걷는다 —
    사용자가 스타일을 고치면 문서 전체가 따라 바뀐다. 반환 `{스타일 id: 문단 수}`."""
    from viewer.convert.layout import STYLE_MIN_CHARS
    groups = {}                              # 역할 → [(문단, 키, 글자 수)]
    for p in doc.element.body.iter(_q("p")):
        key = _para_key(p)
        if key is None:
            continue
        ppr = p.find(_q("pPr"))
        ps = ppr.find(_q("pStyle")) if ppr is not None else None
        sid = ps.get(_q("val")) if ps is not None else ""
        if sid.startswith("Heading"):
            role = sid
        elif id(p) in cap_kind or sid == "Caption":
            role = "TableCaption" if cap_kind.get(id(p)) == "table" else "FigureCaption"
        elif any(a.tag == _q("tc") for a in p.iterancestors()):
            role = "TableText"
        else:
            role = "body"
        n = sum(k for _r, k in _runs_text(p))
        groups.setdefault(role, []).append((p, key, n))
    from viewer.i18n import tr
    out = {}
    names = {"TableCaption": (tr("표 캡션"), "Caption"), "FigureCaption": (tr("그림 캡션"), "Caption"),
             "TableText": (tr("표 내용"), "Normal")}
    for role, items in groups.items():
        cnt = {}
        for _p, k, n in items:
            cnt[k] = cnt.get(k, 0) + n
        order = sorted(cnt.items(), key=lambda kv: -kv[1])
        if role != "body":
            order = order[:1]
        else:
            order = [kv for kv in order if kv[1] >= STYLE_MIN_CHARS] or order[:1]
        sids = []
        for i, (k, _n) in enumerate(order):
            if role == "body":
                sid = "PolyBody" if i == 0 else "PolyBody%d" % (i + 1)
                _set_style(doc, sid, tr("본문") if i == 0 else tr("본문 {n}").format(n=i + 1), k)
            elif role.startswith("Heading"):
                sid = role
                _set_style(doc, sid, role, k)
            else:
                sid = role
                _set_style(doc, sid, names[role][0], k, names[role][1])
            sids.append((sid, k))
        for p, k, _n in items:
            sid, sk = next(((s, kk) for s, kk in sids if kk == k), _nearest(k, sids))
            if role != sid or role == "body" or role.startswith("Table") or role.startswith("Figure"):
                set_pstyle(p, sid)
            _strip_same(p, sk)
            out[sid] = out.get(sid, 0) + 1
    return out


def _nearest(key, sids):
    """같은 무리가 없으면 글꼴·굵기 같은 것 가운데 크기 차가 가장 작은 스타일(직접 서식은 남는다)."""
    def d(kv):
        k = kv[1]
        try:
            ds = abs(int(k[1] or 0) - int(key[1] or 0))
        except ValueError:
            ds = 99
        return (k[0] != key[0]) * 1000 + (k[2] != key[2]) * 500 + ds
    return min(sids, key=d)
