# -*- coding: utf-8 -*-
"""수식 — PDF 글자층의 수식을 찾아 구조(분수·첨자·근호·큰 연산자·경우)로 다시 세우고 형식마다 낸다 (형식 변환 SOT §1.4, 261202-2).

한글(HWP)이 만든 PDF 는 수식을 **한글 수식 글꼴(`HyhwpEQ`)의 사용자 영역 글자**(U+E000~E111)와 글자 자리로 담는다 —
분수 막대·근호 윗줄도 글자(`E06D` 를 늘린 것)다. 그래서 수식 OCR 없이 글자 표 + 자리로 구조를 되살릴 수 있다.

- `page_equations(page)` — 쪽의 수식 목록(`Eq`: 자리·글자·구조).
- `Eq.linear()` — 한 줄 유니코드(`a_(n+1)`, `(2√10)/5`) · `Eq.omml()` — Word 수식 · `Eq.hwp()` — 한글 수식 스크립트.
- `math_copy(...)` — 수식 글자를 지우고 그 자리에 표지(`@@M<번호>@@`)를 넣은 임시 사본. 쓰기마다 표지를 제 형식의 수식으로 바꾼다
  (`replace_tokens` — 줄·표·pdf2docx 등 모든 길이 같은 사본을 읽으니 수식 찾기는 이 한 곳).
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape as _xesc

# ---- 글꼴과 글자 표 --------------------------------------------------------------------
# 수식 글꼴 — 이 글꼴의 글자는 모두 수식. HancomEQN(새 한글 판)도 같은 사용자 영역 표다(한글 2022 로 찍은 PDF 실측, 261202-2)
EQ_FONTS = ("HyhwpEQ", "HancomEQN")
EQ_TEXT_FONTS = ("HaansoftBatang",)         # 한글 수식 안의 로마자(sin·lim·P·AB) — 수식 글자와 붙어 있을 때만 수식

TOKEN_FMT = "@@M{}@@"
TOKEN_RE = re.compile(r"@\s*@\s*M\s*(\d+)\s*@\s*@")


def _build_map() -> dict:
    """HyhwpEQ 사용자 영역 → (유니코드, 갈래). 갈래: 'up'(바로 선 글자) 'it'(기운 글자) 'op'(연산·기호) 'big'(큰 연산자)
    'bar'(분수 막대·윗줄 조각) 'rad'(근호) 'acc'(위 꾸밈) 'brace'·'paren'·'brack'(늘린 괄호 조각) — 글꼴로 그려 본 표(261202-2)."""
    m = {}
    up = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    for i, ch in enumerate(up):
        m[0xE000 + i] = (ch, "up")
    for i, ch in enumerate("1234567890"):
        m[0xE034 + i] = (ch, "num")
    ops = {0xE03E: "!", 0xE03F: "@", 0xE040: "#", 0xE041: "$", 0xE042: "%", 0xE043: "*", 0xE044: "(", 0xE045: ")",
           0xE046: "−", 0xE047: "=", 0xE048: "+", 0xE049: "[", 0xE04A: "]", 0xE04B: "{", 0xE04C: "}", 0xE04D: "|",
           0xE04E: ";", 0xE04F: ":", 0xE050: "′", 0xE051: "″", 0xE052: ",", 0xE053: ".", 0xE054: "/", 0xE055: "<",
           0xE056: ">", 0xE057: "?", 0xE058: "←", 0xE059: "−", 0xE05A: "→", 0xE061: "→", 0xE062: "↔", 0xE06A: "∩",
           0xE06B: "∪", 0xE0C3: "′", 0xE0C4: "∂", 0xE0C5: "¬", 0xE0C6: "↔", 0xE0C7: "⇔", 0xE0C8: "°", 0xE0C9: "†",
           0xE0CA: "‡"}
    for k, v in ops.items():
        m[k] = (v, "op")
    for k, v in {0xE067: "∑", 0xE068: "∏", 0xE069: "∐", 0xE05B: "∫", 0xE072: "∫", 0xE073: "∬", 0xE074: "∭",
                 0xE075: "∮", 0xE076: "∯", 0xE077: "∰"}.items():
        m[k] = (v, "big")
    for k in (0xE06D, 0xE070, 0xE108, 0xE10C, 0xE110, 0xE059):
        m[k] = ("‾", "bar")
    m[0xE059] = ("−", "op")
    for k in (0xE06C, 0xE06E, 0xE06F, 0xE071):
        m[k] = ("→", "arrowpiece")
    m[0xE05C] = ("√", "rad")
    for k, v in {0xE05D: "´", 0xE05E: "`", 0xE05F: "˙", 0xE060: "¨", 0xE063: "^", 0xE064: "ˇ", 0xE065: "⌢",
                 0xE066: "~"}.items():
        m[k] = (v, "acc")
    for k, v in {0xE078: "{", 0xE079: "{", 0xE07A: "{", 0xE07B: "{", 0xE082: "}", 0xE083: "}", 0xE084: "}"}.items():
        m[k] = (v, "brace")
    for k, v in {0xE07C: "(", 0xE07D: "(", 0xE07E: "(", 0xE07F: ")", 0xE080: ")", 0xE081: ")", 0xE10F: ")"}.items():
        m[k] = (v, "paren")
    for k, v in {0xE100: "[", 0xE101: "|", 0xE103: "[", 0xE102: "]", 0xE104: "]", 0xE105: "|"}.items():
        m[k] = (v, "brack")
    for k in (0xE106, 0xE107, 0xE109, 0xE10A, 0xE10B, 0xE10D):
        m[k] = ("", "bracepiece")              # 위·아래 묶음 괄호 조각 — 모양만
    gk_up = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
    for i, ch in enumerate(gk_up):
        m[0xE085 + i] = (ch, "it")
    gk = "αβγδϵζηθικλμνξοπρστυϕχψω"
    for i, ch in enumerate(gk):
        m[0xE09D + i] = (ch, "it")
    for k, v in {0xE0B5: "ℵ", 0xE0B6: "ℏ", 0xE0B7: "ı", 0xE0B8: "ȷ", 0xE0B9: "℧", 0xE0BA: "ℓ", 0xE0BB: "ℓ",
                 0xE0BC: "℘", 0xE0BD: "ℑ", 0xE0BE: "ϑ", 0xE0BF: "ϖ", 0xE0C0: "ς", 0xE0C1: "ϒ", 0xE0C2: "φ",
                 0xE10E: "ε"}.items():
        m[k] = (v, "it")
    ds = "𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ"
    for i, ch in enumerate(ds):
        m[0xE0CB + i] = (ch, "up")
    for i, ch in enumerate("abcdefghijklmnopqrstuvwxyz"):
        m[0xE0E5 + i] = (ch, "it")
    m[0xE111] = (" ", "space")
    return m


PUA = _build_map()
# 글자 잉크의 세로 자리(글자 크기 배, 바탕선 위가 +) — 늘린 막대·근호의 실제 선 자리(글꼴 표에서 잼, 261202-2)
BAR_INK = {0xE06D: 0.604, 0xE070: 0.604, 0xE110: 0.760, 0xE108: 0.292, 0xE10C: 0.292,
           0xE06C: 0.605, 0xE06E: 0.605, 0xE06F: 0.605, 0xE071: 0.605}
RAD_TOP = 0.80                               # 근호 잉크 위 끝(× 크기)
AXIS = 0.28                                  # 수학 축(빼기 막대) 높이(× 크기)
SPACE_K = 0.22                               # 글자 사이가 크기의 이만큼 넘게 벌면 한 줄 글에 빈칸

_REL = set("=<>≤≥≠≈≡∼→←↔⇒⇔∈∉⊂⊃⊆⊇")
_BIN = set("+−-±×÷⋅∘∩∪")
_ASC_TEXT = set("abcdefghijklmnopqrstuvwxyz")


class G:
    """수식 글자 하나 — 자리(x0,y0,x1,y1), 바탕선 y, 크기, 글, 갈래, 사용자 영역 코드."""
    __slots__ = ("c", "k", "code", "x0", "y0", "x1", "y1", "base", "size", "font", "ink", "soft")

    def __init__(self, c, k, code, bbox, base, size, font):
        self.c, self.k, self.code = c, k, code
        self.x0, self.y0, self.x1, self.y1 = (float(v) for v in bbox)
        self.base, self.size, self.font = float(base), float(size), font
        self.ink = None
        self.soft = False            # 수식 글꼴이 아닌 로마자(HaansoftBatang) — 수식 글자와 이어질 때만 수식

    @property
    def xc(self):
        return (self.x0 + self.x1) / 2

    @property
    def yc(self):
        return (self.y0 + self.y1) / 2

    def ink_y(self) -> float:
        """막대·화살표 조각의 실제 선 자리 — 쪽을 그려 잰 값(`_measure_ink`), 못 재면 글꼴 표 값."""
        if self.ink is not None:
            return self.ink
        return self.base - BAR_INK.get(self.code, 0.3) * self.size

    def __repr__(self):
        return f"G({self.c!r},{self.k},{self.x0:.0f},{self.base:.0f},{self.size:.1f})"


def is_eq_font(name: str) -> bool:
    n = str(name or "").split("+")[-1]
    return any(f.lower() in n.lower() for f in EQ_FONTS)


def is_eq_text_font(name: str) -> bool:
    n = str(name or "").split("+")[-1]
    return any(f.lower() in n.lower() for f in EQ_TEXT_FONTS)


def char_of(c: str, font: str = "") -> tuple:
    """(유니코드, 갈래) — 사용자 영역이면 표로, 아니면 그대로(로마자 소문자 줄은 함수 이름처럼 바로 선 글자)."""
    o = ord(c) if c else 0
    if 0xE000 <= o <= 0xF8FF:
        return PUA.get(o, ("�", "op"))
    if c.isspace():
        return " ", "space"
    if c.isdigit():
        return c, "num"
    if c.isalpha() and c.isascii():
        return c, ("txt" if c in _ASC_TEXT else "it")
    return c, "op"


def map_text(text: str) -> str:
    """글자 단위 바꾸기 — 구조 없이 사용자 영역 글자만 유니코드로(표 칸처럼 구조를 못 세우는 곳)."""
    if not text or not any(0xE000 <= ord(ch) <= 0xF8FF for ch in text):
        return text
    out = []
    for ch in text:
        o = ord(ch)
        if 0xE000 <= o <= 0xF8FF and o in PUA:
            u, k = PUA[o]
            out.append("" if k in ("bar", "bracepiece", "arrowpiece") else u)
        else:
            out.append(ch)
    return "".join(out)


# ---- 쪽에서 수식 모으기 ----------------------------------------------------------------
def _glyphs(page):
    """(수식 글자, 수식 후보 로마자, 막는 글자 상자) — 막는 글자 = 수식이 아닌 보통 글(한글 등)."""
    from viewer.text_extract2 import text_dict
    eq, cand, block = [], [], []
    d = text_dict(page)
    for b in d.get("blocks", []):
        for ln in b.get("lines", []) or []:
            if tuple(ln.get("dir") or (1, 0)) != (1, 0) and abs(float((ln.get("dir") or (1, 0))[1])) > 1e-3:
                continue
            for sp in ln.get("spans", []) or []:
                font = str(sp.get("font", ""))
                size = float(sp.get("size") or 0)
                eqf, txf = is_eq_font(font), is_eq_text_font(font)
                for ch in sp.get("chars", []) or []:
                    c = ch.get("c", "")
                    if not c:
                        continue
                    bb = ch.get("bbox") or (0, 0, 0, 0)
                    org = ch.get("origin") or (bb[0], bb[3])
                    if eqf:
                        u, k = char_of(c, font)
                        if k == "space":
                            continue
                        eq.append(G(u, k, ord(c), bb, org[1], size, font))
                    elif txf and not c.isspace() and not ("가" <= c <= "힣" or "㄰" <= c <= "㆏"):
                        u, k = char_of(c, font)
                        g = G(u, k, ord(c), bb, org[1], size, font)
                        g.soft = True
                        cand.append(g)
                    elif not c.isspace():
                        block.append(tuple(bb))
    return eq, cand, block


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def f(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def u(self, a, b):
        a, b = self.f(a), self.f(b)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def _blocked(a, b, blocks) -> bool:
    """a 와 b 사이(가로)에 보통 글자가 있는가."""
    lo, hi = (a.x1, b.x0) if a.x1 <= b.x0 else (b.x1, a.x0)
    if hi <= lo:
        return False
    y0, y1 = max(a.y0, b.y0) - 1, min(a.y1, b.y1) + 1
    for r in blocks:
        xc = (r[0] + r[2]) / 2
        if lo - 0.5 < xc < hi + 0.5 and r[1] < y1 and r[3] > y0:
            return True
    return False


def _rad_bar(r, b, s0) -> bool:
    """근호 `r` 와 그 윗줄 막대 `b` — 근호 오른쪽 끝에서 시작하고 높이가 근호 위 끝."""
    return (r.k == "rad" and b.k == "bar" and abs(b.x0 - r.x1) < 0.4 * s0 + 1.5
            and abs(b.ink_y() - (r.base - RAD_TOP * r.size)) < 0.5 * s0)


def _clusters(gs, blocks) -> list:
    """글자 → 수식 묶음(자리로 잇는다)."""
    n = len(gs)
    if not n:
        return []
    uf = _UF(n)
    sizes = sorted(g.size for g in gs if g.k not in ("bar", "big", "brace", "paren", "brack"))
    s0 = sizes[len(sizes) // 2] if sizes else 11.0
    order = sorted(range(n), key=lambda i: gs[i].x0)
    # ① 옆 글자 — 세로가 겹치고 사이가 좁고 보통 글자로 막히지 않음
    barish = ("bar", "arrowpiece")
    for ii, i in enumerate(order):
        a = gs[i]
        for j in order[ii + 1:]:
            b = gs[j]
            if b.x0 - a.x1 > 0.9 * s0:
                break
            if a.k in barish or b.k in barish:          # 막대는 글자 상자가 커서(늘린 글자) 선 자리로만 — ②
                continue
            ov = min(a.y1, b.y1) - max(a.y0, b.y0)
            if ov > 0.25 * min(a.y1 - a.y0, b.y1 - b.y0) and not _blocked(a, b, blocks):
                uf.u(i, j)
    # ①' lim·max 아래 작은 글자(x→0)
    for i, a in enumerate(gs):
        if a.k != "txt":
            continue
        for j, b in enumerate(gs):
            if j != i and a.x0 - 2 <= b.xc <= a.x1 + 2 and b.size < 0.9 * a.size \
                    and -0.1 * a.size <= (b.base - 0.72 * b.size) - a.base <= 0.6 * a.size:
                uf.u(i, j)
    # ② 구조 글자가 품는 것
    for i, a in enumerate(gs):
        if a.k in barish:
            y = a.ink_y()
            # 근호 윗줄은 아래(근호 안)만 품는다 — 위는 다른 줄(보기 줄이 촘촘하면 윗 보기의 분모를 끌어왔다)
            radbar = any(_rad_bar(r, a, s0) for r in gs)
            for j, b in enumerate(gs):
                if j == i:
                    continue
                if a.x0 - 1.5 <= b.xc <= a.x1 + 1.5:
                    if b.k in barish:
                        near = abs(b.ink_y() - y) < 1.0 * s0
                    else:
                        up = (not radbar) and -0.2 * s0 <= y - b.base <= 0.45 * s0
                        near = up or (-0.5 * s0 <= (b.base - 0.72 * b.size) - y <= 0.45 * s0)
                    if near:
                        uf.u(i, j)
                elif b.k not in barish and abs((b.base - AXIS * b.size) - y) < 0.4 * s0 \
                        and min(abs(b.x0 - a.x1), abs(a.x0 - b.x1)) < 0.9 * s0 and not _blocked(a, b, blocks):
                    uf.u(i, j)                          # 막대 옆 글자(−·=) — 수학 축이 같은 높이
        elif a.k == "big":
            for j, b in enumerate(gs):
                if j != i and a.x0 - 0.6 * s0 <= b.xc <= a.x1 + 0.6 * s0 and (a.y0 - 1.2 * s0 < b.yc < a.y1 + 1.2 * s0):
                    uf.u(i, j)
        elif a.k in ("brace", "paren", "brack"):
            for j, b in enumerate(gs):        # 같은 세로 줄의 조각끼리
                if j != i and b.k == a.k and abs(b.x0 - a.x0) < 1.5 and b.y0 < a.y1 + 2 and b.y1 > a.y0 - 2:
                    uf.u(i, j)
        elif a.k == "rad":
            for j, b in enumerate(gs):
                if j != i and _rad_bar(a, b, s0):
                    uf.u(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(uf.f(i), []).append(gs[i])
    out = [sorted(v, key=lambda g: (g.x0, g.base)) for v in groups.values()]
    # ③ 왼쪽 큰 중괄호 — 오른쪽의 이어지는 줄들(경우 나누기)
    changed = True
    while changed:
        changed = False
        for a in out:
            br = [g for g in a if g.k == "brace" and g.c == "{"]
            if not br:
                continue
            bx1 = max(g.x1 for g in br)
            by0, by1 = min(g.y0 for g in br), max(g.y1 for g in br)
            if by1 - by0 < 1.6 * s0:
                continue
            right = max(g.x1 for g in a)
            for b in out:
                if b is a:
                    continue
                bx0 = min(g.x0 for g in b)
                byc = sum(g.yc for g in b) / len(b)
                if bx0 >= bx1 - 1 and by0 <= byc <= by1 and bx0 - right < 4.5 * s0:
                    a.extend(b)
                    out.remove(b)
                    changed = True
                    break
            if changed:
                break
    return [sorted(v, key=lambda g: (g.x0, g.base)) for v in out]


INK_DPI = 288


def _measure_ink(page, bars) -> None:
    """막대 글자의 실제 선 높이 — 그 글자 상자만 그려 가로로 가장 검게 찬 줄. 한글은 막대를 글자 크기·가로 늘이기로 그려
    글꼴 표의 비율만으로는 1~2 pt 어긋났다(분자·분모를 가르는 데 모자람, 261202-2 실측)."""
    if not bars:
        return
    import fitz
    z = INK_DPI / 72.0
    for g in bars:
        try:
            x0, x1 = g.x0 + 0.25 * (g.x1 - g.x0), g.x1 - 0.25 * (g.x1 - g.x0)
            clip = fitz.Rect(x0, g.y0, max(x0 + 0.5, x1), g.y1)
            pix = page.get_pixmap(clip=clip, matrix=fitz.Matrix(z, z), colorspace=fitz.csGRAY, alpha=False)
            w, h, s = pix.width, pix.height, pix.samples
            if not w or not h:
                continue
            best, row = -1, None
            for y in range(h):
                line = s[y * pix.stride: y * pix.stride + w]
                dark = sum(1 for v in line if v < 128)
                if dark > best:
                    best, row = dark, y
            if row is not None and best >= 0.8 * w:
                # 같은 검은 줄이 몇 줄 이어지면 그 가운데
                r0 = r1 = row
                while r0 > 0 and sum(1 for v in s[(r0 - 1) * pix.stride:(r0 - 1) * pix.stride + w] if v < 128) >= 0.8 * w:
                    r0 -= 1
                while r1 + 1 < h and sum(1 for v in s[(r1 + 1) * pix.stride:(r1 + 1) * pix.stride + w] if v < 128) >= 0.8 * w:
                    r1 += 1
                g.ink = clip.y0 + ((r0 + r1) / 2 + 0.5) / z
        except Exception:
            continue


def page_equations(page) -> list:
    """쪽의 수식 목록(읽는 차례 아님 — 자리만). 수식 글꼴이 없으면 빈 목록."""
    try:
        fonts = page.get_fonts()
    except Exception:
        return []
    if not any(is_eq_font(f[3]) for f in fonts):
        return []
    eq, cand, block = _glyphs(page)
    if not eq:
        return []
    _measure_ink(page, [g for g in eq if g.k in ("bar", "arrowpiece")])
    # 로마자 글꼴 글자도 같이 묶고, 수식 글꼴 글자가 하나도 없는 묶음(본문의 `점 P`)은 버린다
    groups = [grp for grp in _clusters(eq + cand, block) if any(not g.soft for g in grp)]
    out = []
    for grp in groups:
        try:
            out.append(Eq(grp))
        except Exception:
            continue
    return out


# ---- 표지 사본(형식 변환 SOT §1.4 '길') ----------------------------------------------------
REDACT_PT = 0.6           # 글자 가운데 가림의 반 변(pt) — 그 글자만 지우고 옆 글자는 남긴다


def _figure_rects(ps, pg, page) -> list:
    """선 그림 영역(§1 조건 — `layout._figures` 그대로). 그 안의 수식(그래프 이름표 y=f(x))은 그림에 남겨 둔다 —
    사본에서 지우면 그림을 그릴 때 이름표가 빠진다."""
    try:
        from viewer.convert import layout
        lines = [r for r in ps.lines(pg, tables="omit", join=False) if r.get("rect")]
        return layout._figures(page, ps.tables(pg), lines, layout._chart_boxes(ps, pg))
    except Exception:
        return []


def _other_boxes(page, mine) -> list:
    """수식 글자가 아닌 글자 상자 — 가림이 닿으면 그 글자도 지워진다(PyMuPDF 는 가림과 겹치는 글자를 지운다)."""
    from viewer.text_extract2 import text_dict
    out = []
    for b in text_dict(page).get("blocks", []):
        for ln in b.get("lines", []) or []:
            for sp in ln.get("spans", []) or []:
                for ch in sp.get("chars", []) or []:
                    if not str(ch.get("c", "")).strip():
                        continue                          # 빈칸은 지워져도 글이 같다(빈칸은 자리로 되살린다)
                    bb = tuple(ch.get("bbox") or (0, 0, 0, 0))
                    if (round(bb[0], 2), round(bb[1], 2), round(bb[2], 2), round(bb[3], 2)) not in mine:
                        out.append(bb)
    return out


def _redact_rect(g, others):
    """수식 글자 `g` 를 지울 작은 가림 — 다른 글자 상자와 겹치지 않는 자리(가운데부터). 없으면 None(그 글자는 남긴다 — 옆 글이 먼저)."""
    import fitz
    w = g.x1 - g.x0
    for fx in (0.5, 0.7, 0.3, 0.85, 0.15):
        for fy in (0.5, 0.35, 0.65):
            x, y = g.x0 + fx * w, g.y0 + fy * (g.y1 - g.y0)
            r = (x - REDACT_PT, y - REDACT_PT, x + REDACT_PT, y + REDACT_PT)
            if not any(o[0] < r[2] and o[2] > r[0] and o[1] < r[3] and o[3] > r[1] for o in others):
                return fitz.Rect(r)
    return None


def math_copy(ps, pages, tick=None):
    """범위 쪽의 수식을 표지로 바꾼 임시 사본 → `(사본 경로, {번호: Eq})`. 수식이 없거나 못 만들면 None(원본 그대로 변환).
    사본은 `polypdf_conv_` 전용 임시 폴더 — 지우는 것은 부르는 쪽(`PageSource.__exit__`)."""
    import tempfile
    from pathlib import Path
    import fitz
    from viewer.convert.proc import TEMP_PREFIX
    if ps.doc is None or getattr(ps, "_photo", None) is not None or ps.doc.needs_pass:
        return None                                    # 암호 문서는 풀린 사본을 디스크에 남기지 않는다(한계, §7)
    from viewer.convert import step_text
    per_page = {}
    for k, pg in enumerate(pages):
        if tick is not None:
            tick(0, 1, step_text("math", k + 1, len(pages), int(pg) + 1, ps.page_count))
        page = ps.doc.load_page(int(pg))
        eqs = page_equations(page)
        if not eqs:
            continue
        figs = _figure_rects(ps, pg, page)
        if figs:
            from viewer.convert.layout import _inside
            eqs = [e for e in eqs if not any(_inside(e.rect, f) for f in figs)]
        if eqs:
            per_page[int(pg)] = eqs
    if not per_page:
        return None
    out = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX)) / "math.pdf"
    found = {}
    doc = fitz.open(ps.path)
    try:
        n = 0
        for pg, eqs in per_page.items():
            page = doc.load_page(pg)
            mine = {(round(g.x0, 2), round(g.y0, 2), round(g.x1, 2), round(g.y1, 2)) for e in eqs for g in e.glyphs}
            others = _other_boxes(page, mine)
            for e in eqs:
                for g in e.glyphs:
                    r = _redact_rect(g, others)
                    if r is not None:
                        page.add_redact_annot(r)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                                  text=fitz.PDF_REDACT_TEXT_REMOVE)
            for e in eqs:
                n += 1
                tok = TOKEN_FMT.format(n)
                size = max(4.0, float(e.size))
                w = fitz.get_text_length(tok, fontname="helv", fontsize=size) or 1.0
                sx = max(0.05, min(20.0, (e.rect[2] - e.rect[0]) / w))
                at = fitz.Point(e.rect[0], e.base)
                # 투명(불투명도 0) — 글로는 읽히고 그림(선 그림·pdf2docx 의 벡터 그림 자르기)에는 안 보인다
                page.insert_text(at, tok, fontname="helv", fontsize=size, morph=(at, fitz.Matrix(sx, 1)), fill_opacity=0)
                found[n] = e
        doc.save(str(out))
    except Exception:
        doc.close()
        from viewer.temp_sweep import remove_own_temp_dir
        remove_own_temp_dir(out.parent, TEMP_PREFIX, who="convert")
        return None
    doc.close()
    return str(out), found


TOKEN_FONT = "Helvetica"


def _span_text(sp) -> str:
    t = sp.get("text")
    if t is None:
        t = "".join(str(c.get("c", "")) for c in (sp.get("chars") or []))
    return t or ""


def _is_token_span(sp) -> bool:
    return TOKEN_FONT.lower() in str(sp.get("font", "")).lower() and bool(TOKEN_RE.fullmatch(_span_text(sp).strip()))


def merge_token_lines(d: dict) -> dict:
    """글자층 사전(`get_text("dict"|"rawdict")`)에서 표지 조각을 **제 줄**에 넣는다(§1.4).

    표지는 사본의 내용 흐름 끝에 따로 들어가 PyMuPDF 가 다른 블록·줄로 준다 — 그대로면 텍스트 창 규칙은 같은 높이 조각을 엉뚱한
    차례로 잇고(`인 수열1{a_n}이`), pdf2docx 는 표지마다 문단을 끊었다(261202-2 실측). 표지만 든 줄을 세로로 겹치고 가로로 가장 가까운
    줄의 조각 사이(가로 차례)에 끼운다. 붙일 줄이 없으면(수식만 있는 줄) 같은 높이 표지끼리 한 줄로."""
    blocks = d.get("blocks") or []
    toks, others = [], []
    for b in blocks:
        if b.get("type", 0) != 0:
            continue
        for ln in b.get("lines") or []:
            sps = [s for s in (ln.get("spans") or []) if _span_text(s).strip()]
            if sps and all(_is_token_span(s) for s in sps):
                toks.append((b, ln))
            elif sps:
                others.append((b, ln))
    if not toks:
        return d

    def horiz(ln):
        dr = ln.get("dir") or (1, 0)
        return abs(float(dr[0]) - 1.0) < 1e-3 and abs(float(dr[1])) < 1e-3

    def split_at(spans, x):
        """`x` 를 가운데 품은 조각(글자 자리가 있는 것)을 그 자리에서 둘로 — 표지가 한 조각 한가운데 들어간다(`첫째항이 [1]인`)."""
        out = []
        for s in spans:
            bb = s.get("bbox") or (0, 0, 0, 0)
            chars = s.get("chars")
            if chars and bb[0] < x < bb[2]:
                a = [c for c in chars if (c["bbox"][0] + c["bbox"][2]) / 2 < x]
                b = [c for c in chars if (c["bbox"][0] + c["bbox"][2]) / 2 >= x]
                if a and b:
                    for part in (a, b):
                        ns = dict(s)
                        ns["chars"] = part
                        ns["bbox"] = (part[0]["bbox"][0], bb[1], part[-1]["bbox"][2], bb[3])
                        ns["origin"] = part[0].get("origin", s.get("origin"))
                        if "text" in s:
                            ns["text"] = "".join(c.get("c", "") for c in part)
                        out.append(ns)
                    continue
            out.append(s)
        return out

    def put(dst_b, dst, src_b, src):
        spans = list(dst.get("spans") or [])
        for t in src.get("spans") or []:
            tb_ = t.get("bbox") or (0, 0, 0, 0)
            spans = split_at(spans, (tb_[0] + tb_[2]) / 2)
        dst["spans"] = sorted(spans + list(src.get("spans") or []),
                              key=lambda s: float((s.get("bbox") or (0, 0, 0, 0))[0]))
        a, c = dst.get("bbox") or src["bbox"], src["bbox"]
        dst["bbox"] = (min(a[0], c[0]), min(a[1], c[1]), max(a[2], c[2]), max(a[3], c[3]))
        bb = dst_b.get("bbox") or dst["bbox"]
        dst_b["bbox"] = (min(bb[0], c[0]), min(bb[1], c[1]), max(bb[2], c[2]), max(bb[3], c[3]))
        src_b["lines"] = [x for x in src_b.get("lines") or [] if x is not src]

    left = []
    for tb, tl in sorted(toks, key=lambda t: t[1]["bbox"][0]):
        r = tl["bbox"]
        h = max(0.5, r[3] - r[1])
        best, bd = None, None
        for ob, ol in others:
            if not horiz(ol):
                continue
            o = ol["bbox"]
            ov = min(r[3], o[3]) - max(r[1], o[1])
            if ov < 0.5 * min(h, max(0.5, o[3] - o[1])):
                continue
            gap = max(0.0, o[0] - r[2], r[0] - o[2])
            if gap > 3.0 * h:
                continue
            if bd is None or gap < bd:
                best, bd = (ob, ol), gap
        if best is None:
            left.append((tb, tl))
            continue
        put(best[0], best[1], tb, tl)
    # 붙일 줄이 없는 표지끼리 — 같은 높이면 한 줄
    left.sort(key=lambda t: (round(t[1]["bbox"][3]), t[1]["bbox"][0]))
    for i, (tb, tl) in enumerate(left):
        for jb, jl in left[:i]:
            if jl not in (jb.get("lines") or []):
                continue
            r, o = tl["bbox"], jl["bbox"]
            h = max(0.5, r[3] - r[1])
            if min(r[3], o[3]) - max(r[1], o[1]) >= 0.5 * h and r[0] - o[2] < 6.0 * h:
                put(jb, jl, tb, tl)
                break
    # 수식을 지운 자리에서 한 줄이 여러 줄로 갈렸다 — 표지를 품은 줄과 같은 높이의 바로 옆 줄을 하나로(pdf2docx 가 문단을 끊었다)
    def has_tok(ln):
        return any(_is_token_span(s) for s in ln.get("spans") or [])
    changed = True
    while changed:
        changed = False
        rows = [(b, ln) for b in blocks if b.get("type", 0) == 0 for ln in (b.get("lines") or []) if horiz(ln)]
        rows.sort(key=lambda t: t[1]["bbox"][0])
        for i, (ab, al) in enumerate(rows):
            for bb_, bl in rows[i + 1:]:
                if bl is al:
                    continue
                a, c = al["bbox"], bl["bbox"]
                h = max(0.5, min(a[3] - a[1], c[3] - c[1]))
                if min(a[3], c[3]) - max(a[1], c[1]) < 0.5 * h:
                    continue
                gap = c[0] - a[2]
                if -0.5 * h <= gap <= 1.5 * h and (has_tok(al) or has_tok(bl)):
                    put(ab, al, bb_, bl)
                    changed = True
                    break
            if changed:
                break
    d["blocks"] = [b for b in blocks if b.get("type", 0) != 0 or (b.get("lines") or [])]
    return d


def replace_tokens(text: str, eqs: dict, how=None) -> str:
    """표지 → `how(Eq)` 의 글(기본 `Eq.linear()`). 모르는 번호는 지운다."""
    if not text or "@" not in text or not eqs:
        return text
    fn = how or (lambda e: e.linear())

    def sub(m):
        e = eqs.get(int(m.group(1)))
        return fn(e) if e is not None else ""
    return TOKEN_RE.sub(sub, text)


def split_tokens(text: str):
    """`[(글, 번호|None)]` — 표지 자리로 가른다(쓰기마다 수식 개체를 끼우는 데)."""
    out, last = [], 0
    for m in TOKEN_RE.finditer(text or ""):
        if m.start() > last:
            out.append((text[last:m.start()], None))
        out.append(("", int(m.group(1))))
        last = m.end()
    if last < len(text or ""):
        out.append((text[last:], None))
    return out


# ---- 구조 세우기 -----------------------------------------------------------------------
# 마디: ("t", 글, 갈래) · ("frac", 분자, 분모) · ("sqrt", 몸, 지수|None) · ("scr", 밑, 아래|None, 위|None)
#       ("big", 기호, 아래|None, 위|None) · ("under", 밑, 아래) · ("over", 몸, 꾸밈글) · ("cases", [[칸 …] …])
#       ("delim", 글) — 마디 목록 = 가로로 이은 것

def _bbox(gs):
    return (min(g.x0 for g in gs), min(g.y0 for g in gs), max(g.x1 for g in gs), max(g.y1 for g in gs))


class _Box:
    """이 단계의 한 칸 — 글자 하나 또는 만든 구조. 첨자 판정에 바탕선·크기를 쓴다."""
    __slots__ = ("node", "x0", "x1", "y0", "y1", "base", "size", "main")

    def __init__(self, node, x0, x1, y0, y1, base, size, main=None):
        self.node, self.x0, self.x1, self.y0, self.y1 = node, x0, x1, y0, y1
        self.base, self.size, self.main = base, size, main


def _parse(gs, info=None) -> list:
    gs = [g for g in gs if g.k != "space"]
    if not gs:
        return []
    sizes = sorted(g.size for g in gs if g.k not in ("bar", "big", "brace", "paren", "brack", "rad", "arrowpiece"))
    s0 = sizes[len(sizes) // 2] if sizes else 11.0
    left = list(gs)
    boxes = []

    def take(pred):
        got = [g for g in left if pred(g)]
        for g in got:
            left.remove(g)
        return got

    # ① 막대(분수·윗줄·근호) — 넓은 것부터(바깥 분수가 안쪽을 품는다)
    for bar in sorted([g for g in gs if g.k in ("bar", "arrowpiece")], key=lambda g: -(g.x1 - g.x0)):
        if bar not in left:
            continue
        # 같은 높이로 이어진 막대·화살표 조각을 하나로
        pieces = [bar] + [g for g in left if g is not bar and g.k in ("bar", "arrowpiece")
                          and abs(g.ink_y() - bar.ink_y()) < 1.0 and (g.x0 <= bar.x1 + 1.5 and g.x1 >= bar.x0 - 1.5)]
        changed = True
        while changed:
            changed = False
            x0, x1 = min(p.x0 for p in pieces), max(p.x1 for p in pieces)
            for g in left:
                if g not in pieces and g.k in ("bar", "arrowpiece") and abs(g.ink_y() - bar.ink_y()) < 1.0 \
                        and g.x0 <= x1 + 1.5 and g.x1 >= x0 - 1.5:
                    pieces.append(g)
                    changed = True
        for p in pieces:
            left.remove(p)
        x0, x1 = min(p.x0 for p in pieces), max(p.x1 for p in pieces)
        y = bar.ink_y()
        arrow = any(p.k == "arrowpiece" for p in pieces)
        rad = next((g for g in left if g.k == "rad" and abs(g.x1 - x0) < 0.4 * s0 + 1.5
                    and abs((g.base - RAD_TOP * g.size) - y) < 0.5 * s0), None)
        inx = lambda g: x0 - 1.0 <= g.xc <= x1 + 1.0      # noqa: E731
        if rad is not None:
            left.remove(rad)
            body = take(lambda g: inx(g) and y < g.yc < rad.y1 + 1)
            idx = take(lambda g: g.x1 <= rad.x0 + 0.55 * (rad.x1 - rad.x0) and g.x0 >= rad.x0 - 0.8 * s0
                       and g.yc < rad.yc and g.size < 0.85 * rad.size)
            node = ("sqrt", _parse(body), _parse(idx) if idx else None)
            allg = [rad] + pieces + body + idx
            bx = _bbox(allg)
            base = max((g.base for g in body if g.k not in ("bar",)), default=rad.base)
            boxes.append(_Box(node, bx[0], bx[2], bx[1], bx[3], base, max((g.size for g in body), default=s0)))
            continue
        above = [g for g in left if inx(g) and g.yc < y and y - g.y1 < 1.6 * s0]
        below = [g for g in left if inx(g) and g.yc > y and g.y0 - y < 1.6 * s0]
        # 바로 위·아래 줄만(멀리 떨어진 다른 줄 글자를 끌어오지 않게): 막대에 가장 가까운 덩이부터 이어진 것
        above = _near_stack(above, y, up=True, s0=s0)
        below = _near_stack(below, y, up=False, s0=s0)
        if above and below and not arrow:
            for g in above + below:
                left.remove(g)
            node = ("frac", _parse(above), _parse(below))
            allg = pieces + above + below
            bx = _bbox(allg)
            boxes.append(_Box(node, bx[0], bx[2], bx[1], bx[3], y + AXIS * s0, s0, True))
        elif below:
            for g in below:
                left.remove(g)
            node = ("over", _parse(below), "→" if arrow else "‾")
            bx = _bbox(pieces + below)
            base = max(g.base for g in below)
            boxes.append(_Box(node, bx[0], bx[2], bx[1], bx[3], base, max(g.size for g in below)))
        elif above:
            for g in above:
                left.remove(g)
            node = ("under", _parse(above), [("t", "‾", "op")])
            bx = _bbox(pieces + above)
            boxes.append(_Box(node, bx[0], bx[2], bx[1], bx[3], max(g.base for g in above), max(g.size for g in above)))
        else:
            boxes.append(_Box(("t", "−", "op"), x0, x1, y - 1, y + 1, y + AXIS * s0, s0))
    # ② 근호만(윗줄 없이)
    for rad in [g for g in left if g.k == "rad"]:
        left.remove(rad)
        boxes.append(_Box(("t", "√", "op"), rad.x0, rad.x1, rad.y0, rad.y1, rad.base, rad.size))
    # ③ 큰 연산자 — 위·아래 작은 글자가 범위
    for op in sorted([g for g in left if g.k == "big"], key=lambda g: g.x0):
        if op not in left:
            continue
        left.remove(op)
        integ = op.c in "∫∬∭∮∯∰"
        # 범위 자리 — ∑·∏ 는 위·아래, ∫ 는 오른쪽 위·아래(한글 수식 그대로)
        xr = (op.x0 - 0.6 * s0, op.x1 + (1.2 if integ else 0.6) * s0)
        inx = lambda x: xr[0] <= x <= xr[1]                             # noqa: E731
        oh = op.y1 - op.y0
        oc = (op.y0 + op.y1) / 2
        lo = take(lambda g: inx(g.xc) and g.yc > oc + 0.15 * oh and g.size < 0.85 * op.size)
        hi = take(lambda g: inx(g.xc) and g.yc < oc - 0.15 * oh and g.size < 0.85 * op.size)
        # 이미 만든 구조(위끝 π/2 같은 분수)도 범위가 된다
        lo_b = [b for b in boxes if inx((b.x0 + b.x1) / 2) and (b.y0 + b.y1) / 2 > oc + 0.15 * oh and (b.y1 - b.y0) < 0.8 * oh]
        hi_b = [b for b in boxes if inx((b.x0 + b.x1) / 2) and (b.y0 + b.y1) / 2 < oc - 0.15 * oh and (b.y1 - b.y0) < 0.8 * oh]
        for b in lo_b + hi_b:
            boxes.remove(b)
        mk = lambda gl, bl: _linearize([_Box(("t", g.c, g.k), g.x0, g.x1, g.y0, g.y1, g.base, g.size) for g in gl]  # noqa: E731
                                       + [_Box(b.node, b.x0, b.x1, b.y0, b.y1, b.base, b.size, True) for b in bl]) \
            if (gl or bl) else None
        node = ("big", op.c, mk(lo, lo_b), mk(hi, hi_b))
        ext = [(b.x0, b.y0, b.x1, b.y1) for b in lo_b + hi_b]
        bx = _bbox([op] + lo + hi)
        bx = (min([bx[0]] + [e[0] for e in ext]), min([bx[1]] + [e[1] for e in ext]),
              max([bx[2]] + [e[2] for e in ext]), max([bx[3]] + [e[3] for e in ext]))
        boxes.append(_Box(node, bx[0], bx[2], bx[1], bx[3], op.base, s0, True))
    # ④ lim — 아래 줄(x→∞)
    txt = sorted([g for g in left if g.k == "txt"], key=lambda g: g.x0)
    k = 0
    while k + 2 < len(txt):
        a, b, c = txt[k:k + 3]
        if a.c + b.c + c.c == "lim" and abs(a.base - c.base) < 1 and c.x0 - a.x1 < 0.8 * a.size and all(g in left for g in (a, b, c)):
            for g in (a, b, c):
                left.remove(g)
            lo = take(lambda g: a.x0 - 0.5 * s0 <= g.xc <= c.x1 + 0.5 * s0 and g.y0 >= a.y1 - 0.35 * a.size and g.base > a.base + 0.2 * a.size)
            node = ("under", [("t", "lim", "txt")], _parse(lo)) if lo else ("t", "lim", "txt")
            bx = _bbox([a, b, c] + lo)
            boxes.append(_Box(node, bx[0], bx[2], bx[1], bx[3], a.base, a.size, True))
            k += 3
            continue
        k += 1
    # ⑤ 왼쪽 큰 중괄호 → 경우 나누기
    braces = [g for g in left if g.k == "brace" and g.c == "{"]
    if braces:
        bx0, bx1 = min(g.x0 for g in braces), max(g.x1 for g in braces)
        by0, by1 = min(g.y0 for g in braces), max(g.y1 for g in braces)
        if by1 - by0 >= 1.6 * s0:
            for g in braces:
                left.remove(g)
            inside_g = [g for g in left if g.x0 >= bx1 - 1 and by0 - 1 <= g.yc <= by1 + 1]
            inside_b = [b for b in boxes if b.x0 >= bx1 - 1 and by0 - 1 <= (b.y0 + b.y1) / 2 <= by1 + 1]
            for g in inside_g:
                left.remove(g)
            for b in inside_b:
                boxes.remove(b)
            rows = _cases_rows(inside_g, inside_b, s0)
            boxes.append(_Box(("cases", rows), bx0, max([bx1] + [g.x1 for g in inside_g] + [b.x1 for b in inside_b]),
                              by0, by1, (by0 + by1) / 2 + AXIS * s0, s0, True))
    # ⑥ 남은 늘린 괄호 조각 → 괄호 한 글자(세로 줄마다)
    for kind in ("brace", "paren", "brack"):
        ps = sorted([g for g in left if g.k == kind], key=lambda g: g.x0)
        while ps:
            p = ps[0]
            col = [g for g in ps if abs(g.x0 - p.x0) < 1.5]
            for g in col:
                ps.remove(g)
                left.remove(g)
            bx = _bbox(col)
            ch = col[0].c
            if kind == "brace":
                ch = "{" if col[0].code in (0xE078, 0xE079, 0xE07A, 0xE07B) and not any(
                    g.code in (0xE082, 0xE083, 0xE084) for g in col) else "}"
            boxes.append(_Box(("delim", ch), bx[0], bx[2], bx[1], bx[3], (bx[1] + bx[3]) / 2 + AXIS * s0, s0, True))
    for g in [g for g in left if g.k == "bracepiece"]:
        left.remove(g)
    # ⑦ 나머지 글자
    for g in left:
        boxes.append(_Box(("t", g.c, g.k), g.x0, g.x1, g.y0, g.y1, g.base, g.size))
    return _linearize(boxes, info)


def _near_stack(gs, y, up, s0):
    """막대 위(아래)의 글자 중 막대에서 이어진 덩이 — 줄 사이가 `0.9 × 크기` 넘게 벌면 끊는다."""
    if not gs:
        return []
    srt = sorted(gs, key=lambda g: (y - g.y1) if up else (g.y0 - y))
    out = []
    edge = y
    for g in srt:
        d = (edge - g.y1) if up else (g.y0 - edge)
        if d > 0.9 * s0 and out:
            break
        out.append(g)
        edge = min(edge, g.y0) if up else max(edge, g.y1)
    return out


def _cases_rows(gs, boxes, s0):
    items = [("g", g, g.yc) for g in gs] + [("b", b, (b.y0 + b.y1) / 2) for b in boxes]
    items.sort(key=lambda t: t[2])
    rows = []
    for it in items:
        if rows and abs(it[2] - rows[-1][-1][2]) < 0.7 * s0:
            rows[-1].append(it)
        else:
            rows.append([it])
    # 칸 경계 — 어느 줄에서든 크게 벌어진 틈 뒤의 시작 자리. 모든 줄을 같은 경계로 가른다(둘째 줄 틈이 좁아도 같은 칸으로)
    starts = []
    for r in rows:
        r.sort(key=lambda t: (t[1].x0))
        last = None
        for _kind, o, _y in r:
            if last is not None and o.x0 - last > 1.6 * s0:
                starts.append(o.x0)
            last = max(last or o.x1, o.x1)
    bounds = []
    for x in sorted(starts):
        if not bounds or x - bounds[-1] > 1.0 * s0:
            bounds.append(x)
    out = []
    for r in rows:
        cols = [[] for _ in range(len(bounds) + 1)]
        for kind, o, _y in r:
            k = sum(1 for b in bounds if o.x0 >= b - 0.5 * s0)
            cols[k].append((kind, o))
        cols = [c for c in cols if c] if not bounds else cols
        row = []
        for col in cols:
            gg = [o for kd, o in col if kd == "g"]
            bb = [o for kd, o in col if kd == "b"]
            sub = [_Box(("t", g.c, g.k), g.x0, g.x1, g.y0, g.y1, g.base, g.size) for g in gg] + bb
            row.append(_linearize(sub))
        out.append(row)
    return out


def _linearize(boxes, info=None) -> list:
    """가로로 놓인 칸 → 마디 목록. 본줄보다 작고 높거나 낮은 칸은 앞 칸의 첨자."""
    if not boxes:
        return []
    boxes.sort(key=lambda b: (b.x0, b.base))
    cands = [b for b in boxes if b.main is None and b.node[0] == "t" and b.node[2] not in ("op",)] or \
            [b for b in boxes if b.main is None] or boxes
    ms = max(b.size for b in cands)
    mains = [b for b in cands if b.size >= 0.85 * ms]
    # 본줄 바탕선 — 큰 글자들의 가장 흔한 바탕선
    bases = sorted(b.base for b in mains)
    mb = bases[len(bases) // 2]
    if info is not None:
        info["ms"] = ms                          # 본줄 글자 크기 — 수식 글자 크기(∑ 범위 같은 작은 글자 말고)
        info["mb"] = mb                          # 본줄 바탕선 — 표지를 둘레 글 줄에 앉힌다(분수만 있는 수식은 수학 축 + 0.28 크기)
    main = {}
    for b in boxes:
        if b.main is None:
            main[id(b)] = b.size >= 0.82 * ms and abs(b.base - mb) < 0.3 * ms
        else:
            main[id(b)] = bool(b.main)
    is_main = lambda b: main[id(b)]          # noqa: E731
    if not any(is_main(b) for b in boxes):    # 모두 작은 글자 — 한 줄로 본다(첨자 안의 첨자에서 끝없이 돌지 않게)
        for b in boxes:
            main[id(b)] = True
    out = []
    i = 0
    last_x1 = None
    while i < len(boxes):
        b = boxes[i]
        if last_x1 is not None and b.x0 - last_x1 > SPACE_K * ms:
            out.append(("sp",))                  # 벌어진 자리 — 한 줄 글에서만 빈칸(sin x dx)
        if is_main(b):
            # 이어지는 작은 칸 = 첨자
            j = i + 1
            sub, sup = [], []
            while j < len(boxes) and not is_main(boxes[j]):
                s = boxes[j]
                (sup if s.base < b.base - 0.12 * max(b.size, s.size) or (s.y1 < b.base - 0.2 * b.size) else sub).append(s)
                j += 1
            last_x1 = max([b.x1] + [s.x1 for s in sub + sup])
            if sub or sup:
                out.append(("scr", [b.node], _linearize(sub) if sub else None, _linearize(sup) if sup else None))
            else:
                out.append(b.node)
            i = j
        else:
            # 밑 없이 첨자 — 앞에 아무것도 없는 작은 글자
            j = i
            grp = []
            while j < len(boxes) and not is_main(boxes[j]):
                grp.append(boxes[j])
                j += 1
            hi = [s for s in grp if s.base < mb - 0.12 * ms]
            lo = [s for s in grp if s not in hi]
            out.append(("scr", [], _linearize(lo) if lo else None, _linearize(hi) if hi else None))
            last_x1 = max(s.x1 for s in grp)
            i = j
    return _merge_text(out)


def _merge_text(nodes):
    """이웃한 글자 마디를 같은 갈래끼리 한 덩이로(소문자 로마자 줄 = 함수 이름 sin·log)."""
    out = []
    for n in nodes:
        if n[0] == "t" and out and out[-1][0] == "t":
            a = out[-1]
            same = (a[2] == n[2]) or (a[2] in ("num",) and n[2] == "num")
            if same and n[2] in ("txt", "num", "up"):
                out[-1] = ("t", a[1] + n[1], a[2])
                continue
        out.append(n)
    return out


class Eq:
    """수식 하나 — 글자(`glyphs`)·자리(`rect`)·구조(`nodes`)."""

    def __init__(self, glyphs):
        self.glyphs = list(glyphs)
        self.rect = _bbox(self.glyphs)
        info = {}
        self.nodes = _parse(self.glyphs, info)
        sizes = sorted(g.size for g in self.glyphs if g.k not in ("bar", "big", "brace", "paren", "brack", "rad", "arrowpiece"))
        self.size = sizes[len(sizes) // 2] if sizes else 11.0
        if info.get("ms"):                       # 본줄 글자 크기가 더 크면 그것(∑ 범위·첨자가 많은 수식이 작게 나왔다)
            self.size = max(self.size, float(info["ms"]))
        self.base = float(info["mb"]) if info.get("mb") is not None else self._baseline()

    def _baseline(self) -> float:
        """수식이 앉는 본줄 바탕선 — 둘레 글의 줄과 같은 자리."""
        main = [g for g in self.glyphs if g.k not in ("bar", "big", "brace", "paren", "brack", "rad", "arrowpiece")
                and g.size >= 0.85 * self.size]
        if not main:
            return self.rect[3] - 0.2 * self.size
        from collections import Counter
        cnt = Counter(round(g.base) for g in main)
        top = max(cnt.values())
        cands = [b for b, n in cnt.items() if n == top]
        return float(max(cands))

    def linear(self) -> str:
        return _lin(self.nodes).strip()

    def omml(self, size_pt: float | None = None) -> str:
        return _OM_OPEN + _om(self.nodes, size_pt or self.size) + "</m:oMath>"

    def hwp(self) -> str:
        return re.sub(r"\s+", " ", _hw(self.nodes)).strip()


class NodeEq(Eq):
    """구조(마디)를 바로 받은 수식 — 그림 속 수식(수식 OCR 의 LaTeX, 단어학습 SOT §14.26). 자리·크기는 OCR 낱말 상자에서."""

    def __init__(self, nodes, rect, size: float, base: float | None = None):
        self.glyphs = []
        self.nodes = list(nodes or [])
        self.rect = tuple(float(v) for v in rect)
        self.size = max(4.0, float(size))
        self.base = float(base) if base is not None else self.rect[3] - 0.25 * (self.rect[3] - self.rect[1])


# ---- LaTeX → 구조 (수식 OCR, 단어학습 SOT §14.26) ----------------------------------------
_LX_SYM = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ϵ", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
    "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π",
    "varpi": "ϖ", "rho": "ρ", "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "ϕ", "varphi": "φ",
    "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "le": "≤", "leq": "≤", "leqslant": "≤", "ge": "≥", "geq": "≥", "geqslant": "≥", "ne": "≠", "neq": "≠",
    "times": "×", "div": "÷", "cdot": "⋅", "pm": "±", "mp": "∓", "infty": "∞", "to": "→", "rightarrow": "→",
    "leftarrow": "←", "Rightarrow": "⇒", "Leftrightarrow": "⇔", "leftrightarrow": "↔", "angle": "∠", "circ": "∘",
    "cap": "∩", "cup": "∪", "subset": "⊂", "supset": "⊃", "subseteq": "⊆", "supseteq": "⊇", "in": "∈", "notin": "∉",
    "perp": "⊥", "parallel": "∥", "sim": "∼", "approx": "≈", "equiv": "≡", "cdots": "⋯", "ldots": "…", "dots": "…",
    "therefore": "∴", "because": "∵", "partial": "∂", "nabla": "∇", "prime": "′", "emptyset": "∅", "varnothing": "∅",
    "forall": "∀", "exists": "∃", "neg": "¬", "mid": "|", "vert": "|", "lvert": "|", "rvert": "|", "Vert": "‖",
    "triangle": "△", "square": "□", "degree": "°", "ell": "ℓ", "hbar": "ℏ", "{": "{", "}": "}", "|": "‖",
    "%": "%", "#": "#", "&": "&", "_": "_", "$": "$", "langle": "⟨", "rangle": "⟩", "lbrace": "{", "rbrace": "}",
    "lbrack": "[", "rbrack": "]", "backslash": "\\", "setminus": "∖", "colon": ":",
}
_LX_FUN = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "lg", "exp", "max", "min", "sinh", "cosh", "tanh",
           "arcsin", "arccos", "arctan", "det", "gcd", "deg", "dim", "ker", "arg", "Pr", "lim", "sup", "inf", "mod"}
_LX_BIG = {"sum": "∑", "prod": "∏", "coprod": "∐", "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮", "bigcup": "∪",
           "bigcap": "∩"}
_LX_SPACE = {",", ";", ":", "!", " ", "quad", "qquad", "enspace", "thinspace", "medspace", "thickspace", "~"}
_LX_STYLE = {"mathrm": "up", "textrm": "up", "text": "txt", "mathit": "it", "mathbf": None, "boldsymbol": None,
             "mathbb": None, "mathcal": None, "mathsf": "up", "textbf": "txt", "operatorname": "txt", "textsc": "up",
             "displaystyle": None, "scriptstyle": None, "textstyle": None, "rm": "up", "bf": None, "it": None}
_LX_DROP = {"left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "middle",
            "limits", "nolimits", "mathstrut", "strut", "hfill", "phantom", "hphantom", "vphantom"}


def _lx_tokens(s: str) -> list:
    out, i, n = [], 0, len(s or "")
    while i < n:
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)\*?", s[i:])
            if m:
                out.append(("cmd", m.group(1)))
                i += m.end()
                continue
            if i + 1 < n:
                out.append(("cmd", s[i + 1]))
                i += 2
                continue
            i += 1
            continue
        if c.isspace():
            i += 1
            continue
        out.append(("ch", c))
        i += 1
    return out


class _LxParser:
    def __init__(self, s: str):
        self.t = _lx_tokens(s)
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        tk = self.peek()
        self.i += 1
        return tk

    def group(self) -> list:
        """`{…}` 하나 또는 낱개 하나."""
        tk = self.peek()
        if tk is None:
            return []
        if tk == ("ch", "{"):
            self.take()
            body = self.seq(stop={("ch", "}")})
            if self.peek() == ("ch", "}"):
                self.take()
            return body
        return self.one() or []

    def text_arg(self) -> str:
        """`{글}` 의 날 글(\\text·\\operatorname)."""
        tk = self.peek()
        if tk != ("ch", "{"):
            one = self.take()
            return one[1] if one else ""
        self.take()
        depth, out = 1, []
        while self.peek() is not None:
            k, v = self.take()
            if (k, v) == ("ch", "{"):
                depth += 1
            elif (k, v) == ("ch", "}"):
                depth -= 1
                if depth == 0:
                    break
            out.append(v if k == "ch" else _LX_SYM.get(v, v))
        return "".join(out)

    def seq(self, stop=frozenset()) -> list:
        out = []
        while True:
            tk = self.peek()
            if tk is None or tk in stop:
                break
            if tk == ("cmd", "end") or tk == ("cmd", "right") and ("cmd", "right") in stop:
                break
            if tk in (("ch", "^"), ("ch", "_")):
                self.take()
                arg = self.group()
                base = out.pop() if out else None
                out.append(_lx_attach(base, tk[1], arg))
                continue
            got = self.one()
            if got:
                out.extend(got)
        return _merge_text(out)

    def one(self) -> list:
        tk = self.take()
        if tk is None:
            return []
        k, v = tk
        if k == "ch":
            if v == "{":
                body = self.seq(stop={("ch", "}")})
                if self.peek() == ("ch", "}"):
                    self.take()
                return body
            if v == "}":
                return []
            if v == "'":
                return [("t", "′", "op")]
            if v == "-":
                return [("t", "−", "op")]
            if v.isdigit() or v == ".":
                return [("t", v, "num")]
            if v.isalpha():
                return [("t", v, "it")]
            if v == "&":
                return [("amp",)]
            return [("t", v, "op")]
        # 명령
        if v in ("frac", "dfrac", "tfrac", "cfrac"):
            a = self.group()
            b = self.group()
            return [("frac", a, b)]
        if v == "sqrt":
            idx = None
            if self.peek() == ("ch", "["):
                self.take()
                idx = self.seq(stop={("ch", "]")})
                if self.peek() == ("ch", "]"):
                    self.take()
            return [("sqrt", self.group(), idx)]
        if v in _LX_BIG:
            return [("big", _LX_BIG[v], None, None)]
        if v in _LX_FUN:
            return [("t", v, "txt")]
        if v in ("overline", "bar", "widebar"):
            return [("over", self.group(), "‾")]
        if v in ("vec", "overrightarrow", "overleftrightarrow"):
            return [("over", self.group(), "→")]
        if v in ("hat", "widehat", "tilde", "widetilde", "dot", "ddot", "underline"):
            return self.group()
        if v in _LX_STYLE:
            if v in ("text", "operatorname", "textrm", "textbf", "mathrm", "textsc", "mathsf", "rm"):
                if v == "rm":
                    return []
                s = self.text_arg()
                kind = "txt" if (v in ("text", "textbf") or s in _LX_FUN or s.islower()) else "up"
                return [("t", s, kind)] if s else []
            return self.group() if self.peek() == ("ch", "{") else []
        if v == "left":
            d = self.take()
            left = "" if d is None else (d[1] if d[0] == "ch" else _LX_SYM.get(d[1], d[1]))
            body = self.seq(stop={("cmd", "right")})
            right = ""
            if self.peek() == ("cmd", "right"):
                self.take()
                d = self.take()
                right = "" if d is None else (d[1] if d[0] == "ch" else _LX_SYM.get(d[1], d[1]))
            if left == "." :
                left = ""
            if right == ".":
                right = ""
            if left == "{" and not right and len(body) == 1 and body[0][0] == "cases":
                return body
            out = ([("t", left, "op")] if left else []) + body + ([("t", right, "op")] if right else [])
            return out
        if v == "begin":
            env = self.text_arg()
            if env in ("array", "aligned", "matrix", "pmatrix", "bmatrix", "cases", "gathered", "split", "align"):
                if env == "array" and self.peek() == ("ch", "{"):
                    self.text_arg()                         # 열 꼴 {ll}
                rows = self._env_rows()
                return [("cases", rows)]
            return self.seq(stop={("cmd", "end")}) + self._end()
        if v in _LX_DROP:
            return []
        if v in _LX_SPACE:
            return [("sp",)]
        if v == "\\":
            return [("row",)]
        if v in _LX_SYM:
            s = _LX_SYM[v]
            kind = "it" if s.isalpha() and len(s) == 1 else "op"
            return [("t", s, kind)]
        return [("t", v, "txt")]                           # 모르는 명령은 이름 그대로

    def _end(self) -> list:
        if self.peek() == ("cmd", "end"):
            self.take()
            self.text_arg()
        return []

    def _env_rows(self) -> list:
        body = self.seq(stop={("cmd", "end")})
        self._end()
        rows, row, cell = [], [], []
        for n in body + [("row",)]:
            if n[0] == "row":
                row.append(cell)
                if any(c for c in row):
                    rows.append([_merge_text(c) for c in row])
                row, cell = [], []
            elif n[0] == "amp":
                row.append(cell)
                cell = []
            else:
                cell.append(n)
        return rows


def _lx_attach(base, which: str, arg: list):
    """`^`·`_` 를 앞 마디에 — 큰 연산자·lim 이면 범위로."""
    if base is None:
        base = ("t", "", "op")
    if base[0] == "big":
        lo, hi = base[2], base[3]
        return ("big", base[1], arg if which == "_" else lo, arg if which == "^" else hi)
    if base[0] == "t" and base[1] in ("lim", "max", "min", "sup", "inf") and which == "_":
        return ("under", [base], arg)
    if base[0] == "scr":
        lo, hi = base[2], base[3]
        if which == "_" and lo is None:
            return ("scr", base[1], arg, hi)
        if which == "^" and hi is None:
            return ("scr", base[1], lo, arg)
    return ("scr", [base], arg if which == "_" else None, arg if which == "^" else None)


def _lx_clean(nodes) -> list:
    """남은 `amp`·`row` 표시를 지운다(cases 밖) — 깨진 OCR 꼬리 대비."""
    out = []
    for n in nodes or []:
        if n[0] in ("amp", "row"):
            continue
        if n[0] == "frac":
            n = ("frac", _lx_clean(n[1]), _lx_clean(n[2]))
        elif n[0] == "sqrt":
            n = ("sqrt", _lx_clean(n[1]), _lx_clean(n[2]) if n[2] else None)
        elif n[0] == "scr":
            n = ("scr", _lx_clean(n[1]), _lx_clean(n[2]) if n[2] else None, _lx_clean(n[3]) if n[3] else None)
        elif n[0] == "big":
            n = ("big", n[1], _lx_clean(n[2]) if n[2] else None, _lx_clean(n[3]) if n[3] else None)
        elif n[0] in ("under", "over"):
            n = (n[0], _lx_clean(n[1]), _lx_clean(n[2]) if n[0] == "under" else n[2])
        elif n[0] == "cases":
            n = ("cases", [[_lx_clean(c) for c in r] for r in n[1]])
        out.append(n)
    return out


def from_latex(latex: str) -> list:
    """LaTeX(수식 OCR 결과) → 1단계와 같은 마디 목록. 깨진 꼬리(짝 없는 `]`·`\\circ` 같은 끝 잡글)는 버리지 않고 글자로 남긴다."""
    s = latex or ""
    # 인식기가 상자 끝 티를 읽은 꼬리(`… = 0 \circ ]`·`\2 ]`·`\mathbf{.}`) — 짝 없는 `]` 로 끝나거나 끝의 점·`\circ`
    for _ in range(3):
        t = re.sub(r"(\\circ|\\[0-9]|\\mathbf\s*\{\s*\.\s*\}|\\,|\s)+\]?\s*$", "", s) if (
            s.rstrip().endswith("]") and s.count("[") < s.count("]")) or re.search(r"\\circ\s*\]?\s*$", s) else s
        t = re.sub(r"\s*\]\s*$", "", t) if t.count("[") < t.count("]") else t
        if t == s:
            break
        s = t
    try:
        return _lx_clean(_LxParser(s).seq())
    except Exception:
        return [("t", latex or "", "txt")]


# ---- 한 줄 유니코드 --------------------------------------------------------------------
def _is_simple(s: str) -> bool:
    s = s.strip()
    if len(s) <= 1:
        return True
    if re.fullmatch(r"[0-9.]+", s) or re.fullmatch(r"[A-Za-zα-ωΑ-Ω]+[0-9]*", s) and len(s) <= 2:
        return True
    if re.fullmatch(r"√[0-9A-Za-z]+", s):
        return True
    return False


def _wrap(s: str) -> str:
    s = s.strip()
    return s if _is_simple(s) else f"({s})"


def _lin(nodes) -> str:
    out = []
    for n in nodes or []:
        t = n[0]
        if t == "t":
            out.append(n[1])
        elif t == "sp":
            out.append(" ")
        elif t == "delim":
            out.append(n[1])
        elif t == "frac":
            out.append(f"{_wrap(_lin(n[1]))}/{_wrap(_lin(n[2]))}")
        elif t == "sqrt":
            body = _lin(n[1]).strip()
            b = body if re.fullmatch(r"[0-9A-Za-zα-ω]+", body) else f"({body})"
            out.append((f"{_lin(n[2]).strip()}" if n[2] else "") + "√" + b)
        elif t == "scr":
            s = _lin(n[1])
            if n[2]:
                s += "_" + _wrap(_lin(n[2]))
            if n[3]:
                sup = _lin(n[3]).strip()
                s += sup if sup in ("′", "″") else "^" + _wrap(sup)
            out.append(s)
        elif t == "big":
            s = n[1]
            if n[2]:
                s += "_" + _wrap(_lin(n[2]))
            if n[3]:
                s += "^" + _wrap(_lin(n[3]))
            out.append(s + " ")
        elif t == "under":
            out.append(_lin(n[1]) + "_" + _wrap(_lin(n[2])) + " ")
        elif t == "over":
            body = _lin(n[1]).strip()
            mark = "⃗" if n[2] == "→" else "̅"
            out.append("".join(ch + mark if ch.isalnum() else ch for ch in body))
        elif t == "cases":
            rows = ["  ".join(_lin(c).strip() for c in r) for r in n[1]]
            out.append("{ " + " ; ".join(rows) + " }")
    return re.sub(r" {2,}", " ", "".join(out))


# ---- Word 수식(OMML) -------------------------------------------------------------------
_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_OM_OPEN = f'<m:oMath xmlns:m="{_M}" xmlns:w="{_W}">'


def _om_run(text: str, kind: str, size_pt: float) -> str:
    if not text:
        return ""
    sty = '<m:rPr><m:sty m:val="p"/></m:rPr>' if kind in ("txt", "up", "num", "op") else ""
    hs = int(round(size_pt * 2))
    return (f'<m:r>{sty}<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/>'
            f'<w:sz w:val="{hs}"/><w:szCs w:val="{hs}"/></w:rPr><m:t xml:space="preserve">{_xesc(text)}</m:t></m:r>')


def _om(nodes, sz) -> str:
    out = []
    nodes = list(nodes or [])
    i = 0
    while i < len(nodes):
        n = nodes[i]
        t = n[0]
        if t == "t":
            out.append(_om_run(n[1], n[2], sz))
        elif t == "sp":
            pass                                     # Word 가 수식 간격을 스스로 둔다
        elif t == "delim":
            out.append(_om_run(n[1], "op", sz))
        elif t == "frac":
            out.append(f"<m:f><m:num>{_om(n[1], sz)}</m:num><m:den>{_om(n[2], sz)}</m:den></m:f>")
        elif t == "sqrt":
            if n[2]:
                out.append(f"<m:rad><m:deg>{_om(n[2], sz)}</m:deg><m:e>{_om(n[1], sz)}</m:e></m:rad>")
            else:
                out.append(f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>{_om(n[1], sz)}</m:e></m:rad>')
        elif t == "scr":
            b, lo, hi = _om(n[1], sz), n[2], n[3]
            if lo and hi:
                out.append(f"<m:sSubSup><m:e>{b}</m:e><m:sub>{_om(lo, sz)}</m:sub><m:sup>{_om(hi, sz)}</m:sup></m:sSubSup>")
            elif lo:
                out.append(f"<m:sSub><m:e>{b}</m:e><m:sub>{_om(lo, sz)}</m:sub></m:sSub>")
            else:
                out.append(f"<m:sSup><m:e>{b}</m:e><m:sup>{_om(hi, sz)}</m:sup></m:sSup>")
        elif t == "big":
            # 피연산자 = 뒤따르는 것 중 관계·더하기 기호 앞까지
            j = i + 1
            while j < len(nodes) and not (nodes[j][0] == "t" and nodes[j][1].strip() and nodes[j][1].strip()[0] in (_REL | _BIN)):
                j += 1
            body = _om(nodes[i + 1:j], sz)
            integ = n[1] in "∫∬∭∮∯∰"
            pr = f'<m:naryPr><m:chr m:val="{_xesc(n[1])}"/>' + ('' if integ else '<m:limLoc m:val="undOvr"/>')
            pr += ('' if n[2] else '<m:subHide m:val="1"/>') + ('' if n[3] else '<m:supHide m:val="1"/>') + "</m:naryPr>"
            out.append(f"<m:nary>{pr}<m:sub>{_om(n[2], sz)}</m:sub><m:sup>{_om(n[3], sz)}</m:sup><m:e>{body}</m:e></m:nary>")
            i = j
            continue
        elif t == "under":
            out.append(f"<m:limLow><m:e>{_om(n[1], sz)}</m:e><m:lim>{_om(n[2], sz)}</m:lim></m:limLow>")
        elif t == "over":
            if n[2] == "→":
                out.append(f'<m:acc><m:accPr><m:chr m:val="⃗"/></m:accPr><m:e>{_om(n[1], sz)}</m:e></m:acc>')
            else:
                out.append(f'<m:bar><m:barPr><m:pos m:val="top"/></m:barPr><m:e>{_om(n[1], sz)}</m:e></m:bar>')
        elif t == "cases":
            rows = []
            for r in n[1]:
                cells = []
                for k, c in enumerate(r):
                    if k:
                        cells.append(_om_run("&", "op", sz) if False else '<m:r><m:t>&amp;</m:t></m:r>')
                        cells.append(_om_run("  ", "op", sz))
                    cells.append(_om(c, sz))
                rows.append("<m:e>" + "".join(cells) + "</m:e>")
            out.append('<m:d><m:dPr><m:begChr m:val="{"/><m:endChr m:val=""/></m:dPr><m:e><m:eqArr>'
                       + "".join(rows) + "</m:eqArr></m:e></m:d>")
        i += 1
    return "".join(out)


# ---- 한글 수식 스크립트 ----------------------------------------------------------------
_HW_SYM = {"−": "-", "×": "times", "÷": "div", "±": "+-", "∓": "-+", "≤": "<=", "≥": ">=", "≠": "!=", "→": "->",
           "←": "<-", "↔": "<->", "⇒": "=>", "⇔": "<=>", "∞": "inf", "⋅": "cdot", "⋯": "cdots", "…": "cdots",
           "∠": "angle", "°": "DEG", "∩": "smallinter", "∪": "smallunion", "⊂": "subset", "⊃": "supset",
           "⊆": "subseteq", "⊇": "supseteq", "∈": "in", "∉": "notin", "∼": "sim", "⊥": "bot", "∴": "therefore",
           "∵": "because", "∂": "partial", "∇": "nabla", "′": "'", "″": "''", "∘": "circ", "≈": "approx",
           "≡": "equiv", "{": "lbrace", "}": "rbrace", "|": "|", "#": "\\#", "&": "\\&", "~": "sim", "∅": "emptyset",
           "ℓ": "ell", "ℏ": "hbar", "ℵ": "aleph", "¬": "neg", "∃": "exist", "∀": "forall", "△": "TRIANGLE",
           "□": "SQUARE", "°C": "CENTIGRADE"}
_HW_GREEK = dict(zip("αβγδϵεζηθικλμνξοπρστυϕφχψωϑϖς",
                     ["alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta", "theta", "iota",
                      "kappa", "lambda", "mu", "nu", "xi", "omicron", "pi", "rho", "sigma", "tau", "upsilon", "phi",
                      "varphi", "chi", "psi", "omega", "vartheta", "varpi", "varsigma"]))
_HW_GREEK.update(dict(zip("ΓΔΘΛΞΠΣΥΦΨΩ", ["GAMMA", "DELTA", "THETA", "LAMBDA", "XI", "PI", "SIGMA", "UPSILON",
                                          "PHI", "PSI", "OMEGA"])))
_HW_BIG = {"∑": "sum", "∏": "prod", "∐": "coprod", "∫": "int", "∬": "dint", "∭": "tint", "∮": "oint",
           "∯": "odint", "∰": "otint"}
_HW_FUN = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "lg", "exp", "lim", "max", "min", "sinh",
           "cosh", "tanh", "arcsin", "arccos", "arctan", "det", "mod", "gcd", "lcm"}


def _hw_text(s: str, kind: str) -> str:
    out = []
    for ch in s:
        if ch in _HW_GREEK:
            out.append(" " + _HW_GREEK[ch] + " ")
        elif ch in _HW_SYM:
            out.append(" " + _HW_SYM[ch] + " ")
        elif ch in "^_`~{}\"":
            out.append(" \\" + ch + " ")
        else:
            out.append(ch)
    t = "".join(out)
    if kind == "txt" and s not in _HW_FUN and s.strip():
        return f" rm {t} it "
    if kind == "up" and s.strip() and not s.isdigit():
        return f" rm {t} it "
    return t


def _hw_g(nodes) -> str:
    return "{" + _hw(nodes).strip() + "}"


def _hw(nodes) -> str:
    out = []
    for n in nodes or []:
        t = n[0]
        if t == "t":
            out.append(_hw_text(n[1], n[2]))
        elif t == "sp":
            out.append(" ")
        elif t == "delim":
            out.append(" " + _HW_SYM.get(n[1], n[1]) + " ")
        elif t == "frac":
            out.append(f" {_hw_g(n[1])} over {_hw_g(n[2])} ")
        elif t == "sqrt":
            out.append(f" root {_hw_g(n[2])} of {_hw_g(n[1])} " if n[2] else f" sqrt {_hw_g(n[1])} ")
        elif t == "scr":
            s = "{" + _hw(n[1]).strip() + "}" if n[1] else "{}"
            if n[2]:
                s += f" _{_hw_g(n[2])}"
            if n[3]:
                s += f" ^{_hw_g(n[3])}"
            out.append(" " + s + " ")
        elif t == "big":
            s = " " + _HW_BIG.get(n[1], n[1])
            if n[2]:
                s += f" _{_hw_g(n[2])}"
            if n[3]:
                s += f" ^{_hw_g(n[3])}"
            out.append(s + " ")
        elif t == "under":
            out.append(f" {_hw(n[1]).strip()} _{_hw_g(n[2])} ")
        elif t == "over":
            out.append(f" {'vec' if n[2] == '→' else 'bar'} {_hw_g(n[1])} ")
        elif t == "cases":
            rows = [" & ".join(_hw(c).strip() for c in r) for r in n[1]]
            out.append(" {cases{" + " # ".join(rows) + "}} ")
    return "".join(out)
