# -*- coding: utf-8 -*-
"""PDF 에 남이 단 메모 읽기 — 스티커 메모·표시에 붙은 글·답글 (텍스트 창 SOT §12, 261211-210).

- **읽기만 한다.** PDF 에 아무것도 쓰지 않는다. Qt 를 쓰지 않는다(배경 스레드가 부른다).
- 글은 서식 없는 글로만 다룬다 — `/Contents` 를 쓰고, 그것이 없을 때만 `/RC`(서식 글)에서 태그를 걷어 낸다. HTML 로 해석하지 않는다.
- 우리 앱이 저장하며 넣은 하이라이트·링크 사본(`/NM` 이 'PolyPDF' 로 시작 — `pdf_mirror`)은 남의 메모가 아니다.
"""
from __future__ import annotations

import html
import re

from viewer.form_text import _key, _ref

KINDS = {"Text": "note", "FreeText": "box", "Highlight": "highlight", "Underline": "underline", "Squiggly": "underline",
         "StrikeOut": "strike", "Caret": "insert"}            # 그 밖의 표시(도형·펜·도장·첨부)는 "mark"
SKIP = {"Link", "Popup", "Widget", "Screen", "Movie", "Sound", "RichMedia", "3D", "PrinterMark", "TrapNet", "Watermark", "Redact"}
OURS = "PolyPDF"
TEXT_MAX = 20_000                    # 메모 하나의 글자 상한
TOTAL_MAX = 5_000                    # 목록에 담는 메모 수 상한 — 넘으면 패널이 알린다
PAGE_MAX = 2_000                     # 한 쪽에서 들여다보는 주석 수 상한


def _str(doc, x: int, k: str) -> str:
    v = _key(doc, x, k)
    if v[0] == "xref":                                       # 긴 글은 따로 든 글이거나 스트림이다
        try:
            s = doc.xref_stream(_ref(v))
        except Exception:
            s = None
        if s is None:
            return ""
        if s[:2] == b"\xfe\xff":
            return s[2:].decode("utf-16-be", "replace")
        return s.decode("utf-8", "replace")
    return v[1] if v[0] in ("string", "name") else ""


def plain(s: str) -> str:
    """줄바꿈을 고르고 보이지 않는 제어 글자를 뺀다(글 방향을 뒤집는 글자 포함 — 화면 글을 속이지 못하게)."""
    s = (s or "").replace("\r\n", "\n").replace("\r", "\n")
    s = "".join(c for c in s if c in "\n\t" or (c >= " " and c not in "\x7f\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"))
    return s.strip()[:TEXT_MAX]


def _rich_to_plain(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</p\s*>", "\n", s or "")
    return html.unescape(re.sub(r"<[^>]*>", "", s))


def read_page(doc, pno: int, page=None) -> list:
    """그 쪽의 메모 — 위에서 아래로, 답글은 제 메모 바로 뒤. 각 값:
    {page, kind, author, date, text, rect(보이는 쪽 좌표 pt), level(0 = 메모, 1↑ = 답글)}."""
    if page is None:
        if _key(doc, doc.page_xref(pno), "Annots")[0] == "null":     # 주석 없는 쪽은 열지 않는다
            return []
        page = doc.load_page(pno)
    rows, a, left = {}, page.first_annot, PAGE_MAX              # 이어진 목록을 한 번만 훑는다(`load_annot` 은 부를 때마다 처음부터 찾는다)
    rot = page.rotation_matrix
    while a is not None and left > 0:
        x, box, left = int(a.xref), a.rect, left - 1
        a = a.next
        try:
            sub = _key(doc, x, "Subtype")[1].lstrip("/")
            if sub in SKIP or _str(doc, x, "NM").startswith(OURS):
                continue
            flags = _key(doc, x, "F")
            if flags[0] == "int" and int(flags[1]) & 2:              # 숨긴 주석
                continue
            if _key(doc, x, "StateModel")[0] != "null":              # 검토 상태('수락함' 등) — 글이 아니다
                continue
            r = box * rot
            r.normalize()
            text = plain(_str(doc, x, "Contents")) or plain(_rich_to_plain(_str(doc, x, "RC")))
            group = _key(doc, x, "RT")[1].lstrip("/") == "Group"
            rows[x] = {"page": pno, "kind": KINDS.get(sub, "mark"), "author": plain(_str(doc, x, "T")).replace("\n", " ")[:200],
                       "date": _str(doc, x, "M") or _str(doc, x, "CreationDate"), "text": text, "rect": tuple(r), "level": 0,
                       "_to": _ref(_key(doc, x, "IRT")) if not group else 0}
        except Exception:
            continue
    kids: dict = {}
    for x, r in rows.items():
        up = r["_to"] if r["_to"] in rows and r["_to"] != x else 0
        kids.setdefault(up, []).append(x)
    out: list = []
    seen: set = set()

    def walk(x, lv):
        if x in seen:
            return
        seen.add(x)
        r = rows[x]
        subs = sorted(kids.get(x, ()), key=lambda k: rows[k]["date"])
        if r["text"] or any(rows[k]["text"] for k in subs):         # 글도 답글도 없는 표시는 목록에 넣지 않는다
            out.append({k: v for k, v in r.items() if k != "_to"} | {"level": lv})
        for k in subs:
            walk(k, min(lv + 1, 8))
    top = sorted(kids.get(0, ()), key=lambda k: (round(rows[k]["rect"][1], 1), rows[k]["rect"][0]))
    for x in top:
        walk(x, 0)
    for x in rows:                                                   # 답글끼리 고리로 묶인 이상한 파일
        walk(x, 0)
    return out


def read_all(path: str, password: str | None = None, cancelled=lambda: False, pace=lambda: None) -> dict:
    """파일을 따로 열어 모든 쪽의 메모를 모은다(배경) — {rows, more(상한에 걸림), locked}."""
    import fitz
    with open(path, "rb") as f:                                      # 여는 동안 GIL 을 쥐지 않게 먼저 데운다(응답성 SOT §4.9)
        f.read(8 << 20)
    doc = fitz.open(path)
    try:
        if not doc.is_pdf:
            return {"rows": [], "more": False, "locked": False}
        if doc.needs_pass and not doc.authenticate(password or ""):
            return {"rows": [], "more": False, "locked": True}
        rows: list = []
        for p in range(doc.page_count):
            if cancelled():
                break
            got = read_page(doc, p)
            if got:
                rows += got
                pace()
            elif p % 50 == 49:
                pace()
            if len(rows) >= TOTAL_MAX:
                return {"rows": rows[:TOTAL_MAX], "more": True, "locked": False}
        return {"rows": rows, "more": False, "locked": False}
    finally:
        doc.close()


def at(rows: list, x: float, y: float):
    """보이는 쪽 좌표의 점을 덮는 메모 묶음(메모 + 답글) — 겹치면 가장 작은 것. 없으면 []."""
    best, area = -1, 0.0
    for i, r in enumerate(rows):
        x0, y0, x1, y1 = r["rect"]
        a = (x1 - x0) * (y1 - y0)
        if r["level"] == 0 and x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1 and (best < 0 or a < area):
            best, area = i, a
    if best < 0:
        return []
    end = best + 1
    while end < len(rows) and rows[end]["level"] > 0:
        end += 1
    return rows[best:end]
