# -*- coding: utf-8 -*-
"""261211-77(노트 SOT §6.1.1, 사용자 지시·결정): 노트 스타일 — 제목1·제목2·본문의 글꼴·크기·굵게·글자색.

- 설정 `notes.styles` `{"h1"|"h2"|"body": {"family", "size_pt", "bold", "color"}}` — 없는 칸은 `defaults()`(종전 모양).
- 반영은 '옛 스타일 값과 같은 칸만 새 값으로'(`restyle_doc`) — 사용자가 따로 바꾼 글자는 그대로.
  옛 값은 저장 HTML 머리의 `<meta name="note-styles">`(`with_meta`), 없으면 종전 규칙(`legacy`).
"""
from __future__ import annotations

import json
import os
import re
from html import escape, unescape

KEYS = ("h1", "h2", "body")
HEAD_PT = {1: 1.6, 2: 1.3}          # 제목 글자 = 본문 글자 × 배율(종전 editor.HEAD_PT — 값은 여기 한 곳)
META = "note-styles"
_SIZE_EPS = 0.3


def key_of(level: int) -> str:
    return {1: "h1", 2: "h2"}.get(int(level or 0), "body")


def app_font():
    from PyQt6.QtGui import QGuiApplication, QFont
    f = QGuiApplication.font() if QGuiApplication.instance() is not None else QFont()
    pt = f.pointSizeF() if f.pointSizeF() > 0 else 10.0
    return f.family(), float(pt)


def defaults(family: str = None, base_pt: float = None) -> dict:
    if family is None or base_pt is None:
        fam, pt = app_font()
        family = fam if family is None else family
        base_pt = pt if base_pt is None else base_pt
    b = float(base_pt)
    return {"h1": {"family": family, "size_pt": round(b * HEAD_PT[1], 1), "bold": True, "color": ""},
            "h2": {"family": family, "size_pt": round(b * HEAD_PT[2], 1), "bold": True, "color": ""},
            "body": {"family": family, "size_pt": round(b, 1), "bold": False, "color": ""}}


def _clean(st: dict, dflt: dict) -> dict:
    out = dict(dflt)
    if isinstance(st, dict):
        if isinstance(st.get("family"), str) and st["family"].strip():
            out["family"] = st["family"].strip()
        try:
            s = float(st.get("size_pt"))
            if 4.0 <= s <= 96.0:
                out["size_pt"] = round(s, 1)
        except (TypeError, ValueError):
            pass
        if "bold" in st:
            out["bold"] = bool(st.get("bold"))
        c = st.get("color")
        if isinstance(c, str) and (c == "" or re.fullmatch(r"#[0-9a-fA-F]{6}", c)):
            out["color"] = c.lower()
    return out


def effective(stored, family: str = None, base_pt: float = None) -> dict:
    """설정 값 + 처음 값 → 세 스타일 모두 갖춘 dict."""
    d = defaults(family, base_pt)
    stored = stored if isinstance(stored, dict) else {}
    return {k: _clean(stored.get(k), d[k]) for k in KEYS}


def legacy(html: str) -> dict:
    """meta 가 없는 종전 노트 — 본문 = <body> 의 글꼴·크기, 제목 = 그 × HEAD_PT·굵게, 색 없음."""
    fam, pt = app_font()
    m = re.search(r"<body[^>]*style=\"([^\"]*)\"", html or "", re.I)
    if m:
        st = unescape(m.group(1))
        f = re.search(r"font-family:\s*'?([^;']+)'?", st)
        s = re.search(r"font-size:\s*([\d.]+)pt", st)
        if f:
            fam = f.group(1).strip()
        if s:
            pt = float(s.group(1))
    return defaults(fam, pt)


def parse_meta(html: str):
    m = re.search(r'<meta name="%s" content="([^"]*)"' % META, html or "")
    if not m:
        return None
    try:
        v = json.loads(unescape(m.group(1)))
    except Exception:
        return None
    return v if isinstance(v, dict) else None


def old_of(html: str) -> dict:
    """이 HTML 을 저장할 때의 스타일 — meta, 없으면 종전 규칙."""
    leg = legacy(html)
    meta = parse_meta(html)
    if meta is None:
        return leg
    return {k: _clean(meta.get(k), leg[k]) for k in KEYS}


def with_meta(html: str, styles: dict) -> str:
    """저장 HTML 머리에 그때의 스타일을 적는다(있으면 바꿈)."""
    tag = '<meta name="%s" content="%s" />' % (META, escape(json.dumps(styles, ensure_ascii=False, sort_keys=True), quote=True))
    html = re.sub(r'<meta name="%s" content="[^"]*"\s*/?>' % META, "", html or "")
    if "<head>" in html:
        return html.replace("<head>", "<head>" + tag, 1)
    return tag + html


def qfont(st: dict):
    from PyQt6.QtGui import QFont
    f = QFont(st.get("family") or "")
    f.setPointSizeF(float(st.get("size_pt") or 10.0))
    f.setBold(bool(st.get("bold")))
    return f


def char_format(st: dict):
    """문단에 스타일을 통째로 넣을 때의 글자 꼴(제목1·2·본문 단추)."""
    from PyQt6.QtGui import QTextCharFormat, QFont, QColor, QTextFormat
    cf = QTextCharFormat()
    cf.setFontFamilies([st.get("family") or ""])
    cf.setFontPointSize(float(st.get("size_pt") or 10.0))
    cf.setFontWeight(QFont.Weight.Bold if st.get("bold") else QFont.Weight.Normal)
    if st.get("color"):
        cf.setForeground(QColor(st["color"]))
    else:
        cf.clearProperty(QTextFormat.Property.ForegroundBrush)
    return cf


def _family(cf):
    from PyQt6.QtGui import QTextFormat
    if cf.hasProperty(QTextFormat.Property.FontFamilies):
        v = cf.fontFamilies()
        if v:
            return str(v[0])
    return None


def _restyled(cf, o: dict, n: dict):
    """옛 값과 같은 칸만 새 값으로 바꾼 글자 꼴 — 바꿀 것이 없으면 None."""
    from PyQt6.QtGui import QTextCharFormat, QFont, QColor, QTextFormat
    out = QTextCharFormat(cf)
    changed = False
    fam = _family(cf)
    if fam is not None and fam == o["family"] and fam != n["family"]:      # 칸이 없으면 문서 기본 글꼴(= 본문)을 따른다
        out.setFontFamilies([n["family"]])
        changed = True
    if cf.hasProperty(QTextFormat.Property.FontPointSize):
        sz = cf.fontPointSize()
        if abs(sz - o["size_pt"]) < _SIZE_EPS and abs(sz - n["size_pt"]) >= 0.05:
            out.setFontPointSize(n["size_pt"])
            changed = True
    bold = cf.fontWeight() >= 600 if cf.hasProperty(QTextFormat.Property.FontWeight) else False
    if bold == o["bold"] and bold != n["bold"]:
        out.setFontWeight(QFont.Weight.Bold if n["bold"] else QFont.Weight.Normal)
        changed = True
    if cf.hasProperty(QTextFormat.Property.ForegroundBrush):
        col = cf.foreground().color().name().lower()
        same = bool(o["color"]) and col == o["color"].lower()
    else:
        col, same = None, not o["color"]
    if same and (col or "") != (n["color"] or ""):
        if n["color"]:
            out.setForeground(QColor(n["color"]))
        else:
            out.clearProperty(QTextFormat.Property.ForegroundBrush)
        changed = True
    return out if changed else None


def restyle_doc(doc, old: dict, new: dict) -> int:
    """문서의 문단마다(제목1·2·본문) 옛 스타일 값과 같은 칸만 새 값으로. 바꾼 조각 수."""
    from PyQt6.QtGui import QTextCursor
    doc.setDefaultFont(qfont(new["body"]))
    todo = []
    blk = doc.begin()
    while blk.isValid():
        k = key_of(blk.blockFormat().headingLevel())
        it = blk.begin()
        while not it.atEnd():
            fr = it.fragment()
            cf = fr.charFormat()
            if fr.isValid() and not cf.isImageFormat() and not cf.isAnchor():
                nf = _restyled(cf, old[k], new[k])
                if nf is not None:
                    todo.append((fr.position(), fr.length(), nf))
            it += 1
        blk = blk.next()
    if not todo:
        return 0
    c = QTextCursor(doc)
    c.beginEditBlock()
    for pos, ln, nf in todo:
        c.setPosition(pos)
        c.setPosition(pos + ln, QTextCursor.MoveMode.KeepAnchor)
        c.setCharFormat(nf)
    c.endEditBlock()
    return len(todo)


def restyle_html(html: str, new: dict) -> str:
    """내보낼 HTML — 저장할 때의 스타일을 지금 스타일로(배경 줄에서 부른다)."""
    if not html:
        return html
    from PyQt6.QtGui import QTextDocument
    old = old_of(html)
    if old == new:
        return html
    doc = QTextDocument()
    doc.setDefaultFont(qfont(old["body"]))
    doc.setHtml(html)
    restyle_doc(doc, old, new)
    return with_meta(doc.toHtml(), new)


def color_int(c: str) -> int:
    try:
        return int(c.lstrip("#"), 16) if c else 0
    except ValueError:
        return 0


def apply_block(block, st: dict) -> None:
    """한 문단에 스타일을 통째로(제목1·2·본문 단추) — 글 조각마다 글꼴·크기·굵기를 넣고, 색이 없으면 글자색을 지운다.
    그림·링크 조각은 건드리지 않는다. 문단 글자 꼴(빈 문단에 새로 쓰는 글)도 같게."""
    from PyQt6.QtGui import QTextCursor, QTextCharFormat, QTextFormat
    cf = char_format(st)

    def put(f):
        out = QTextCharFormat(f)
        out.merge(cf)
        if not st.get("color"):
            out.clearProperty(QTextFormat.Property.ForegroundBrush)
        return out
    todo = []
    it = block.begin()
    while not it.atEnd():
        fr = it.fragment()
        f = fr.charFormat()
        if fr.isValid() and not f.isImageFormat() and not f.isAnchor():
            todo.append((fr.position(), fr.length(), put(f)))
        it += 1
    c = QTextCursor(block)
    for pos, ln, nf in todo:
        c.setPosition(pos)
        c.setPosition(pos + ln, QTextCursor.MoveMode.KeepAnchor)
        c.setCharFormat(nf)
    c = QTextCursor(block)
    c.setBlockCharFormat(put(block.charFormat()))


# ── 기억 — 본 뷰어 노트창·PolyNote 가 같이 쓰는 파일(PolyNote 는 settings.json 을 쓰지 않는다, §12.1) ──
STYLE_FILE = "note_styles.json"
STYLE_FILE_V = 1


def load_stored() -> dict:
    """저장한 스타일(없거나 읽지 못하면 빈 dict — 처음 값). 더 큰 판이면 처음 값."""
    try:
        from viewer import settings_store
        d = json.loads(settings_store.settings_path(STYLE_FILE).read_text(encoding="utf-8"))
        if int(d.get("v", 0)) > STYLE_FILE_V or not isinstance(d.get("styles"), dict):
            return {}
        return d["styles"]
    except Exception:
        return {}


def _newer_file(p, mine: int) -> bool:
    """그 파일의 판 `v` 가 이 판(`mine`)보다 큰가 — 읽지 못하거나 없으면 False(써도 된다)."""
    try:
        return int(json.loads(p.read_text(encoding="utf-8")).get("v", 0)) > int(mine)
    except Exception:
        return False


def save_stored(styles: dict) -> None:
    """tmp + os.replace, 쓰기는 배경 스레드(응답성 SOT §4.8 — `gauth.off_main`)."""
    from viewer import settings_store
    from viewer.gauth import off_main
    p = settings_store.settings_path(STYLE_FILE)
    text = json.dumps({"v": STYLE_FILE_V, "styles": styles}, ensure_ascii=False, indent=1)

    def write():
        if _newer_file(p, STYLE_FILE_V):            # 261211-82 K34(릴리스 SOT §2.4 ④): 더 새 판의 파일은 덮지 않는다
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)
    off_main(write)
