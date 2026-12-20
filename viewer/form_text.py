# -*- coding: utf-8 -*-
"""PDF 서식의 글자 칸·고르기 칸 — 찾기·값 쓰기·겉모습 만들기 (편집 꾸밈 SOT §4.6.16, 261211-211).

- 값만 바꾸면 많은 뷰어가 옛 겉모습(`/AP`)을 그대로 보이고, MuPDF 가 만드는 겉모습은 한글 글꼴을 넣지 않는다(`/Batang` 이름만).
  그래서 겉모습을 **쓴 글자만 담은 글꼴과 함께** 직접 만든다: 칸 크기의 임시 쪽에 그리고 그 내용·자원을 문서로 옮겨 Form XObject 로 단다.
- 필드는 **전체 이름**(부모 이름을 점으로 이은 것)으로 찾는다 — 저장 길이 PDF 를 다시 써 xref 는 바뀐다(§4.6.14 와 같은 까닭).
- 채우지 않는 칸: 읽기 전용, 비밀번호(규격이 값을 파일에 저장하지 못하게 한다), 파일 고르기, XFA 양식.
- PDF 안의 JavaScript(계산·서식 맞추기)는 실행하지 않는다. Qt 를 쓰지 않는다.
"""
from __future__ import annotations

import re

TEXT = "\x01text"                    # 보류 열쇠의 둘째 칸 — 체크박스의 '켬 상태 이름' 자리(`form_fill`)
F_READONLY, F_NOEXPORT = 1, 4
F_MULTILINE, F_PASSWORD, F_FILE, F_COMB = 1 << 12, 1 << 13, 1 << 20, 1 << 24
F_COMBO, F_EDIT, F_MULTI = 1 << 17, 1 << 18, 1 << 21
PAD = 2.0                            # 칸 테두리와 글 사이(pt)
MIN_SIZE, AUTO_MULTI = 4.0, 12.0     # 글 크기 '자동' 의 가장 작은 값 · 여러 줄 칸의 처음 값


# ── xref 도우미 ─────────────────────────────────────────────────────────
def _key(doc, x: int, k: str):
    try:
        return doc.xref_get_key(x, k)
    except Exception:
        return ("null", "null")


def _ref(v) -> int:
    return int(v[1].split()[0]) if v[0] == "xref" else 0


def _refs(doc, x: int, k: str) -> list:
    v = _key(doc, x, k)
    if v[0] == "xref":                                   # 배열이 따로 든 개체
        try:
            v = ("array", doc.xref_object(_ref(v), compressed=True))
        except Exception:
            return []
    return [int(a) for a in re.findall(r"(\d+)\s+\d+\s+R", v[1])] if v[0] == "array" else []


def _up(doc, x: int, k: str, root: int = 0):
    """필드에서 부모로 올라가며 찾은 값(물려받는 값 — Ff·FT·DA·Q·MaxLen·V·Opt), 끝에 AcroForm(DA·Q)."""
    for _ in range(32):
        v = _key(doc, x, k)
        if v[0] != "null":
            return v
        p = _ref(_key(doc, x, "Parent"))
        if not p:
            break
        x = p
    if k in ("DA", "Q"):
        return _key(doc, doc.pdf_catalog(), "AcroForm/" + k)
    return ("null", "null")


def _num(v, d=0):
    try:
        return int(float(v[1]))
    except (TypeError, ValueError):
        return d


def is_xfa(doc) -> bool:
    return _key(doc, doc.pdf_catalog(), "AcroForm/XFA")[0] != "null"


def field_xref(doc, x: int) -> int:
    """위젯 → 필드(이름 `/T` 를 가진 가장 가까운 것 — 위젯이 필드를 겸하기도 한다)."""
    for _ in range(32):
        if _key(doc, x, "T")[0] != "null":
            return x
        p = _ref(_key(doc, x, "Parent"))
        if not p:
            return x
        x = p
    return x


def full_name(doc, x: int) -> str:
    out = []
    for _ in range(32):
        t = _key(doc, x, "T")
        if t[0] != "null":
            out.append(t[1])
        x = _ref(_key(doc, x, "Parent"))
        if not x:
            break
    return ".".join(reversed(out))


def _tree(doc) -> dict:
    """{전체 이름: [(필드 xref, [위젯 xref …]) …]} — AcroForm 의 필드 나무."""
    cat = doc.pdf_catalog()
    af = _key(doc, cat, "AcroForm")
    if af[0] == "null":
        return {}
    v = _key(doc, cat, "AcroForm/Fields")
    if v[0] == "xref":
        roots = [int(a) for a in re.findall(r"(\d+)\s+\d+\s+R", doc.xref_object(_ref(v), compressed=True))]
    else:
        roots = [int(a) for a in re.findall(r"(\d+)\s+\d+\s+R", v[1])]
    out: dict = {}
    seen = set()
    stack = [(x, "") for x in reversed(roots)]
    while stack:
        x, base = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        t = _key(doc, x, "T")
        name = (base + "." + t[1] if base else t[1]) if t[0] != "null" else base
        kids = _refs(doc, x, "Kids")
        named = [k for k in kids if _key(doc, k, "T")[0] != "null"]
        wid = [k for k in kids if k not in named]
        if not kids:
            wid = [x]
        if wid:
            out.setdefault(name, []).append((x, wid))
        stack.extend((k, name) for k in reversed(named))
    return out


# ── 값 읽기 ─────────────────────────────────────────────────────────────
def _value(doc, fx: int):
    """지금 값 — 글자 칸·콤보는 글, 여러 개 고르는 목록은 글 목록."""
    v = _up(doc, fx, "V")
    if v[0] == "xref":                                   # 긴 글은 스트림이기도 하다
        try:
            s = doc.xref_stream(_ref(v))
            if s:
                return s[2:].decode("utf-16-be", "replace") if s.startswith(b"\xfe\xff") else s.decode("latin-1")
        except Exception:
            pass
        return ""
    if v[0] == "array":
        return _strings(doc, fx)
    return v[1] if v[0] in ("string", "name") else ""


def _strings(doc, x: int, k: str = "V") -> list:
    """글 배열 [글 | [글, 글], …] — `xref_get_key` 는 배열 안을 글로 풀지 못해 MuPDF 로 읽는다. 부모에게서 물려받기도."""
    import fitz
    m = fitz.mupdf
    while x and _key(doc, x, k)[0] == "null":
        x = _ref(_key(doc, x, "Parent"))
    if not x:
        return []
    o = m.pdf_dict_gets(m.pdf_load_object(m.pdf_document_from_fz_document(doc), x), k)

    def read(v):
        if m.pdf_is_array(v):
            return [read(m.pdf_array_get(v, i)) for i in range(m.pdf_array_len(v))]
        return m.pdf_to_text_string(v)
    got = read(o)
    return got if isinstance(got, list) else [got]


def _opts(doc, x: int) -> list:
    """고르기 칸의 [(내보낼 값, 보이는 글)]."""
    return [(o[0], o[-1]) if isinstance(o, list) and o else (o, o) for o in _strings(doc, x, "Opt") if o != []]


def info(doc, w) -> dict | None:
    """위젯(fitz) → 채우기에 필요한 값. 글자·고르기 칸이 아니면 None."""
    import fitz
    kinds = {fitz.PDF_WIDGET_TYPE_TEXT: "text", fitz.PDF_WIDGET_TYPE_COMBOBOX: "combo", fitz.PDF_WIDGET_TYPE_LISTBOX: "list"}
    kind = kinds.get(w.field_type)
    if kind is None:
        return None
    fx = field_xref(doc, w.xref)
    ff = _num(_up(doc, fx, "Ff"))
    val = _value(doc, fx)
    multi = kind == "list" and bool(ff & F_MULTI)
    if kind == "list":
        val = list(val) if isinstance(val, list) else ([val] if val else [])
    elif isinstance(val, list):
        val = val[0] if val else ""
    size, color = _da(doc, w.xref)
    return {"name": full_name(doc, fx), "kind": kind, "value": val, "rect": tuple(w.rect), "xref": int(w.xref),
            "multiline": kind == "text" and bool(ff & F_MULTILINE), "maxlen": _num(_up(doc, fx, "MaxLen")) if kind == "text" else 0,
            "comb": kind == "text" and bool(ff & F_COMB) and not ff & (F_MULTILINE | F_PASSWORD | F_FILE),
            "password": kind == "text" and bool(ff & F_PASSWORD), "file": kind == "text" and bool(ff & F_FILE),
            "readonly": bool(ff & F_READONLY), "editable": kind == "combo" and bool(ff & F_EDIT), "multi": multi,
            "options": _opts(doc, fx) if kind != "text" else [], "size": size, "color": color,
            "align": _num(_up(doc, fx, "Q")), "label": str(w.field_label or "")}


def fields_on(page) -> list:
    """쪽의 글자·고르기 칸(보이는 것만) — 문서에 적힌 차례(Tab 차례)."""
    out = []
    for w in page.widgets() or []:
        try:
            if int(_num(_key(page.parent, w.xref, "F"))) & (2 | 32):      # 숨김·화면에 안 보임
                continue
            r = info(page.parent, w)
        except Exception:
            continue
        if r is not None and r["name"]:
            out.append(r)
    return out


def field_at(page, x: float, y: float):
    """쪽 좌표(회전 전) 점을 덮는 글자·고르기 칸 — 겹치면 나중에 그려진 것."""
    import fitz
    hit = None
    p = fitz.Point(x, y)
    for r in fields_on(page):
        if fitz.Rect(r["rect"]).contains(p):
            hit = r
    return hit


def blocked(doc, r: dict) -> str:
    """채울 수 없는 까닭 — '' 이면 채울 수 있다: 'xfa'·'readonly'·'password'·'file'."""
    if is_xfa(doc):
        return "xfa"
    for k in ("readonly", "password", "file"):
        if r.get(k):
            return k
    return ""


# ── 겉모습 ──────────────────────────────────────────────────────────────
def _da(doc, wx: int):
    """(글 크기 — 0 이면 자동, 색 RGB)."""
    s = _up(doc, wx, "DA")[1] if _up(doc, wx, "DA")[0] == "string" else ""
    m = re.search(r"([\d.]+)\s+Tf", s)
    size = float(m.group(1)) if m else 0.0
    col = (0.0, 0.0, 0.0)
    m = re.search(r"((?:[\d.]+\s+){1,4})(g|rg|k)\b", s)
    if m:
        col = _rgb([float(a) for a in m.group(1).split()]) or col
    return size, col


def _rgb(v):
    v = [max(0.0, min(1.0, float(a))) for a in v]
    if len(v) == 1:
        return (v[0],) * 3
    if len(v) == 3:
        return tuple(v)
    if len(v) == 4:
        return tuple((1 - c) * (1 - v[3]) for c in v[:3])
    return None


def _arr(v) -> list:
    return [float(a) for a in re.findall(r"-?[\d.]+", v[1])] if v[0] == "array" else []


def _font():
    """한글이 든 글꼴 하나 — 설치된 맑은 고딕·굴림, 없으면 PyMuPDF 에 든 것."""
    import fitz
    import os
    from viewer.pdf_font import _TEXT_FONT_FILES
    for p in _TEXT_FONT_FILES:
        if os.path.exists(p):
            try:
                f = fitz.Font(fontfile=p)
                if f.has_glyph(0xAC00):
                    return f
            except Exception:
                continue
    return fitz.Font("korea")


_FONT = None


def font():
    global _FONT
    if _FONT is None:
        _FONT = _font()
    return _FONT


def wrap(text: str, f, size: float, width: float) -> list:
    """폭에 맞춰 줄을 나눈다 — 빈칸에서, 한 낱말이 폭보다 길면 글자에서."""
    out = []
    for para in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = ""
        for tok in re.findall(r"\s+|[^\s]+", para):
            if f.text_length(line + tok, size) <= width:
                line += tok
                continue
            if line.strip():
                out.append(line.rstrip())
                line = ""
                if tok.isspace():
                    continue
            for ch in tok:
                if line and f.text_length(line + ch, size) > width:
                    out.append(line)
                    line = ""
                line += ch
        out.append(line)
    return out


def _draw(d, w: float, h: float, r: dict, value, bg, bc, bw: float) -> None:
    """임시 문서 `d` 에 칸 크기(w×h)의 쪽 하나 — 바탕·테두리·글."""
    import fitz
    pg = d.new_page(width=max(1.0, w), height=max(1.0, h))
    if bg:
        pg.draw_rect(pg.rect, color=None, fill=bg, width=0)
    if bc and bw > 0:
        pg.draw_rect(pg.rect + (bw / 2, bw / 2, -bw / 2, -bw / 2), color=bc, width=bw)
    f, size = font(), float(r["size"])
    pad = PAD + bw
    iw, ih = max(1.0, w - 2 * pad), max(1.0, h - 2 * bw)
    tw = fitz.TextWriter(pg.rect, color=tuple(r["color"]))

    def put(x, y, s, sz):
        s = "".join(c if f.has_glyph(ord(c)) else "?" for c in s if c >= " ")
        if s:
            tw.append((x, y), s, font=f, fontsize=sz)

    def left(s, sz):
        n = f.text_length(s, sz)
        return pad + {1: (iw - n) / 2, 2: iw - n}.get(r["align"], 0.0)

    if r["kind"] == "list":
        size = size or AUTO_MULTI
        step, y = size * 1.2, bw
        chosen = set(value if isinstance(value, (list, tuple)) else [value])
        opts = r["options"]
        first = next((i for i, o in enumerate(opts) if o[0] in chosen), 0)
        rows = max(1, int(ih / step))
        for ex, show in opts[max(0, min(first, len(opts) - rows)):]:
            if y >= h - bw:
                break
            if ex in chosen:
                pg.draw_rect(fitz.Rect(bw, y, w - bw, min(h - bw, y + step)), color=None, fill=(0.6, 0.757, 0.855), width=0)
            put(pad, y + size * 0.95, show, size)
            y += step
    else:
        text = str(value or "")
        if r["kind"] == "combo":
            text = dict(r["options"]).get(text, text)
        if r["multiline"]:
            size = size or AUTO_MULTI
            lines = wrap(text, f, size, iw)
            while not r["size"] and size > MIN_SIZE and len(lines) * size * 1.2 > ih - PAD:
                size -= 0.5
                lines = wrap(text, f, size, iw)
            y = bw + PAD + size * 0.95
            for s in lines:
                if y - size > h:
                    break
                put(left(s, size), y, s, size)
                y += size * 1.2
        else:
            text = re.sub(r"[\r\n]+", " ", text)
            if not size:
                size = max(MIN_SIZE, ih * 0.7)
                n = f.text_length(text, size)
                if not r["comb"] and n > iw:
                    size = max(MIN_SIZE, size * iw / n)
            y = h / 2 + size * 0.35
            if r["comb"] and r["maxlen"]:
                cell = w / r["maxlen"]
                off = {1: (r["maxlen"] - len(text)) // 2, 2: r["maxlen"] - len(text)}.get(r["align"], 0)
                for i, c in enumerate(text[:r["maxlen"]]):
                    put((i + off) * cell + (cell - f.text_length(c, size)) / 2, y, c, size)
            else:
                put(left(text, size), y, text, size)
    if tw.text_rect is not None and not tw.text_rect.is_empty:
        tw.write_text(pg)


_ROT = {90: "[0 1 -1 0 0 0]", 180: "[-1 0 0 -1 0 0]", 270: "[0 -1 1 0 0 0]"}


def _set_aps(doc, items: list) -> None:
    """[(위젯 xref, 칸 값, 새 값), …] 에 새 겉모습(Form XObject)을 단다 — 한 임시 문서에 모아 그려 글꼴 하나를 나눠 쓴다."""
    import fitz
    from viewer.pdf_font import subset_fonts_safely
    if not items:
        return
    m, geo, t = fitz.mupdf, [], fitz.open()
    try:
        for wx, r, value in items:
            q = _arr(_key(doc, wx, "Rect"))
            w, h = abs(q[2] - q[0]), abs(q[3] - q[1])
            rot = _num(_key(doc, wx, "MK/R")) % 360
            if rot in (90, 270):
                w, h = h, w
            bs = _key(doc, wx, "BS/W")
            bc = _rgb(_arr(_key(doc, wx, "MK/BC")))
            bw = (float(bs[1]) if bs[0] in ("int", "float", "real") else 1.0) if bc else 0.0
            _draw(t, w, h, r, value, _rgb(_arr(_key(doc, wx, "MK/BG"))), bc, bw)
            geo.append((w, h, rot))
        subset_fonts_safely(t)
        src, dst = m.pdf_document_from_fz_document(t), m.pdf_document_from_fz_document(doc)
        gm = m.pdf_new_graft_map(dst)
        for i, (wx, _r, _v) in enumerate(items):
            w, h, rot = geo[i]
            body = b"\n".join(t.xref_stream(c) or b"" for c in t[i].get_contents())
            res = m.pdf_dict_gets(m.pdf_load_object(src, t[i].xref), "Resources")
            rx = m.pdf_to_num(m.pdf_add_object(dst, m.pdf_graft_mapped_object(gm, res)))
            ax = doc.get_new_xref()
            doc.update_object(ax, "<</Type/XObject/Subtype/Form/BBox[0 0 %g %g]%s/Resources %d 0 R>>"
                              % (w, h, "/Matrix" + _ROT[rot] if rot in _ROT else "", rx))
            doc.update_stream(ax, b"/Tx BMC\nq\n" + body + b"\nQ\nEMC\n")
            doc.xref_set_key(wx, "AP", "<</N %d 0 R>>" % ax)
            if _key(doc, wx, "AS")[0] != "null":
                doc.xref_set_key(wx, "AS", "null")
    finally:
        t.close()


# ── 값 쓰기 ─────────────────────────────────────────────────────────────
def _widget_info(doc, fx: int, wx: int) -> dict | None:
    """필드·위젯 xref → `info` 와 같은 값(쪽을 열지 않는다)."""
    ft = _up(doc, fx, "FT")[1]
    ff = _num(_up(doc, fx, "Ff"))
    kind = {"/Tx": "text", "Tx": "text"}.get(ft) or ("combo" if ff & F_COMBO else "list" if ft.lstrip("/") == "Ch" else None)
    if kind is None or (kind == "combo" and ft.lstrip("/") != "Ch"):
        return None
    size, color = _da(doc, wx)
    opts = _opts(doc, fx) if kind != "text" else []
    return {"kind": kind, "multiline": kind == "text" and bool(ff & F_MULTILINE),
            "maxlen": _num(_up(doc, fx, "MaxLen")) if kind == "text" else 0,
            "comb": kind == "text" and bool(ff & F_COMB) and not ff & (F_MULTILINE | F_PASSWORD | F_FILE),
            "readonly": bool(ff & F_READONLY), "password": kind == "text" and bool(ff & F_PASSWORD),
            "file": kind == "text" and bool(ff & F_FILE), "options": opts, "size": size, "color": color,
            "align": _num(_up(doc, fx, "Q")), "multi": kind == "list" and bool(ff & F_MULTI)}


def set_values(doc, values: dict) -> int:
    """문서(메모리)에 {전체 이름: 글 또는 글 목록} 을 쓴다 — 값·겉모습 모두. 반환 = 바꾼 필드 수.
    막힌 칸(읽기 전용·비밀번호·파일·XFA)은 여기서도 건너뛴다."""
    import fitz
    if not values or not getattr(doc, "is_pdf", True) or is_xfa(doc):
        return 0
    tree, n, todo = _tree(doc), 0, []
    for name, val in values.items():
        done = False
        for fx, wids in tree.get(name, ()):
            r0 = _widget_info(doc, fx, wids[0])
            if r0 is None or r0["readonly"] or r0["password"] or r0["file"]:
                continue
            if r0["kind"] == "list":
                val = [str(v) for v in (val if isinstance(val, (list, tuple)) else [val]) if str(v) != ""]
                if not r0["multi"]:
                    val = val[:1]
                s = "null" if not val else fitz.get_pdf_str(val[0]) if len(val) == 1 else \
                    "[%s]" % "".join(fitz.get_pdf_str(v) for v in val)
            else:
                val = str(val[0] if isinstance(val, (list, tuple)) and val else val or "")
                if r0["maxlen"]:
                    val = val[:r0["maxlen"]]
                s = fitz.get_pdf_str(val)
            doc.xref_set_key(fx, "V", s)
            for k in ("RV", "I"):                        # 서식 있는 글·고른 차례 — 새 값과 어긋나면 그쪽이 이긴다
                if _key(doc, fx, k)[0] != "null":
                    doc.xref_set_key(fx, k, "null")
            if r0["kind"] == "list" and val:
                ix = [i for i, o in enumerate(r0["options"]) if o[0] in val]
                if ix:
                    doc.xref_set_key(fx, "I", "[%s]" % " ".join(map(str, ix)))
            for wx in wids:
                todo.append((wx, dict(r0, **dict(zip(("size", "color"), _da(doc, wx)))), val))
            done = True
        n += done
    _set_aps(doc, todo)
    return n
