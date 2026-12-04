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
            run.add_picture(io.BytesIO(img[0]), width=Pt(x1 - x0), height=Pt(y1 - y0))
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
