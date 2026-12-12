# -*- coding: utf-8 -*-
"""변환 결과의 캡션·제목 스타일 (형식 변환 SOT §1.7, 사용자 지시·결정).

판정·번호 규칙은 이 모듈 한 곳 — Word 후처리(`docx_writer.put_structure`)·HWPX 쓰기(`hwpx_writer`)·문서 번역(`translate_doc`)이 쓴다.

- 캡션: 줄 첫머리 판정은 `text_regions.caption_at` 하나(텍스트 창 SOT §3.3.2). 붙일 표·그림이 곁에 있을 때만 캡션이다(`attach`).
- 번호: 라벨마다 문서 차례로 센다. 원문과 다르면 원인(첫 캡션·장 바뀜·건너뜀)이면 시작 번호를 원문으로, 그래도 다르면 `(원문)`.
- 제목: 책갈피(PDF 목차)가 있을 때만, 깊이 = 제목 단계. 책갈피가 가리키는 쪽에서 글이 같은 줄.
"""
from __future__ import annotations

import re

from viewer import text_regions as _tr

CAP_NEAR = 2               # Word — 제목 문단과 개체 사이에 둘 수 있는 빈 문단 수(같은 부모의 이웃)
CAP_CONT_GAP = 0.8         # HWPX — 꺾인 제목의 다음 줄: 줄 사이 빈 곳 ≤ 글자 크기 × 이 값
CAP_CONT_MAX = 2           #   이어 붙이는 줄 수 상한
WORD_HEADING_MAX = 9       # Word `Heading 1`~`9`
HWPX_HEADING_MAX = 10      # 한글 '개요 1'~'10'

_NORM_RX = re.compile(r"[\s.·・:：]+")
_HEAD_RX = re.compile(r"^(.*?)(" + _tr.CAP_NUM + r")$")


def norm(text) -> str:
    """제목 견주기용 — 빈칸·`.`·`·`·`:` 를 빼고 대소문자 무시."""
    return _NORM_RX.sub("", str(text or "")).casefold()


# ---- 제목(책갈피) -------------------------------------------------------------
class Headings:
    """책갈피 → 쪽마다 (깊이, 견줄 글). 책갈피가 없으면 거짓(제목 스타일을 주지 않는다 — 사용자 결정)."""

    def __init__(self, doc, pages=None):
        self.by_page = {}
        want = None if pages is None else {int(p) for p in pages}
        try:
            toc = doc.get_toc(simple=True) if doc is not None else []
        except Exception:
            toc = []
        for item in toc or ():
            try:
                lv, title, page1 = int(item[0]), str(item[1]), int(item[2])
            except Exception:
                continue
            pg = page1 - 1
            n = norm(title)
            if pg < 0 or not n or (want is not None and pg not in want):
                continue
            self.by_page.setdefault(pg, []).append([lv, n])
        self._used = set()
        self._pending = None          # (쪽, 깊이, 남은 글) — 두 줄로 꺾인 제목의 다음 줄

    body_size = 0.0          # 261211-42(§1.9 '번호 제목'): 본문 크기(쓰는 쪽이 `layout.size_map` 의 가장 흔한 크기로 채운다)

    def __bool__(self) -> bool:
        return True              # 261211-42: 책갈피가 없어도 번호 제목(`number_level`)을 본다 — 종전 결정 ③ 을 바꿈

    def level(self, pg, text, *, size=None, bold=None, title=False):
        """이 줄이 제목이면 그 깊이(1~), 아니면 None. 문서 차례로 부른다(책갈피 하나는 한 번만).
        책갈피가 있으면 책갈피로만, 없으면 번호(`1`·`1.1`·`1.1.1`)로(§1.9 — `size`·`bold`·`title` 은 그 줄 모양)."""
        if not self.by_page:
            return number_level(text, size=size, bold=bold, title=title, body=self.body_size)
        n = norm(text)
        if not n:
            return None
        pg = int(pg)
        if self._pending is not None:
            ppg, lv, rest = self._pending
            self._pending = None
            if ppg == pg and rest.startswith(n):
                if len(rest) > len(n):
                    self._pending = (pg, lv, rest[len(n):])
                return lv
        for k, (lv, tn) in enumerate(self.by_page.get(pg, ())):
            if (pg, k) in self._used:
                continue
            if n == tn:
                self._used.add((pg, k))
                return lv
            if tn.startswith(n) and len(n) * 2 >= len(tn):        # 꺾인 제목의 첫 줄
                self._used.add((pg, k))
                self._pending = (pg, lv, tn[len(n):])
                return lv
        return None


    def chapter(self, pg, text, *, size=None, bold=None, title=False) -> bool:
        """이 줄이 **새 장**(맨 윗 단계 제목)인가 — 줄잇기의 쪽 나눔(형식 변환 SOT §1.11, 261211-45). 문서 차례를 건드리지 않는다
        (`level` 처럼 책갈피를 쓰지 않음). 책갈피가 있으면 그 쪽의 맨 윗 단계 책갈피와, 없으면 번호 제목 1단계."""
        if not self.by_page:
            if CHAPTER_RX.match(str(text)) and len(str(text).strip()) <= HEAD_MAX_CHARS:      # `제3장 …`·`Chapter 3 …`
                return True
            return number_level(text, size=size, bold=bold, title=title, body=self.body_size) == 1
        n = norm(text)
        if not n:
            return False
        top = min(lv for v in self.by_page.values() for lv, _t in v)
        return any(lv == top and (n == tn or (tn.startswith(n) and len(n) * 2 >= len(tn)))
                   for lv, tn in self.by_page.get(int(pg), ()))


CHAPTER_RX = re.compile(r"^\s*(제\s*\d{1,3}\s*장|chapter\s+\d{1,3})(?=\s|[.:]|$)", re.I)   # 책갈피 없는 문서의 장 제목(§1.11)
HEAD_MAX_CHARS = 60      # 번호 제목 줄의 글자 수 상한(§1.9)
_NUM_HEAD_RX = re.compile(r"^\s*(\d{1,2})((?:\.\d{1,2}){0,2})\.?\s+(\S.*)$")


def number_level(text, *, size=None, bold=None, title=False, body=0.0):
    """261211-42(§1.9 '번호 제목'): 책갈피 없는 문서의 제목 — `1 `·`1. `·`1.1 `·`1.1.1 ` 로 시작하는 짧은 줄로, 문장 끝이 아니고
    본문보다 크거나 굵은(또는 텍스트 창 `title`) 줄이면 마디 수(1~3). 모양 정보(`size`·`bold`)를 주지 않으면 글로만 본다.
    목록(`1)`·`①`)·쪽 번호(숫자뿐)·숫자로 시작하는 문장(`3 개월간 …다.`)은 아니다."""
    t = str(text or "").strip()
    m = _NUM_HEAD_RX.match(t)
    if not m or len(t) > HEAD_MAX_CHARS:
        return None
    rest = m.group(3).strip()
    if not re.search(r"[A-Za-z가-힣]", rest) or re.search(r"(?:다|요|음|함)\.?$|[.。:;]$", rest):
        return None
    if size is not None or bold is not None or title:
        big = size is not None and body and float(size) >= float(body) + 0.5
        if not (title or bold or big):
            return None
    return 1 + m.group(2).count(".")


# ---- 캡션 판정 -----------------------------------------------------------------
def parse_caption(text):
    """줄이 표·그림 제목이면 `{"kind","label","n","chapter","orig","num_at","before","after"}`, 아니면 None.

    `num_at` = 자동 번호로 바꿀 마지막 숫자의 글 자리(시작, 끝). `before` = 그 앞 글(라벨 + 장 번호 글), `after` = 뒤 글.
    `n` 이 None 이면 숫자 번호가 아니다(`IV`) — 글 그대로, 캡션 스타일만."""
    t = str(text or "")
    c = _tr.caption_at(t)
    if not c:
        return None
    kind, num, rest = c
    head = t[:len(t) - len(rest)] if rest else t.rstrip()
    m = _HEAD_RX.match(head)
    if not m:
        return None
    label = re.sub(r"[^0-9A-Za-z가-힣]", "", m.group(1)) or ("Table" if kind == "table" else "Figure")
    raw, a = m.group(2), m.start(2)
    d = None
    for d in re.finditer(r"\d+", raw):
        pass
    if d is None or raw[d.end():].strip():
        return {"kind": kind, "label": label, "n": None, "chapter": "", "orig": num, "num_at": None,
                "before": t, "after": ""}
    chapter = re.sub(r"\s+", "", raw[:d.start()])
    s, e = a + d.start(), a + d.end()
    return {"kind": kind, "label": label, "n": int(d.group(0)), "chapter": chapter, "orig": num,
            "num_at": (s, e), "before": t[:s], "after": t[e:]}


class Numberer:
    """라벨마다 자동 번호 — `take(cap)` → (번호 또는 None, 덧붙일 글 또는 '').

    원문 번호와 다르면: 그 라벨의 첫 캡션(쪽 범위)·장 바뀜·원문이 건너뜀 → 원문 번호로 다시 시작.
    원문이 같거나 되돌아감(겹친 번호) → 자동 번호를 두고 오른쪽에 ` (원문)`."""

    def __init__(self):
        self._st = {}

    def take(self, cap):
        if cap is None or cap.get("n") is None:
            return None, ""
        s = self._st.get(cap["label"])
        n = int(cap["n"])
        note = ""
        if s is None or s[0] != cap["chapter"] or n >= s[1] + 1:
            value = n
        else:
            value = s[1] + 1
            note = " (%s)" % cap["orig"]
        self._st[cap["label"]] = (cap["chapter"], value)
        return value, note


class Counter:
    """쓰기 쪽 자동 번호 셈(Word `SEQ` 이름·한글 번호 종류마다) — 자기 다음 번호와 원하는 번호가 다르면 다시 시작해야 한다."""

    def __init__(self):
        self._last = {}

    def restart(self, key, value) -> bool:
        need = self._last.get(key, 0) + 1 != int(value)
        self._last[key] = int(value)
        return need


# ---- 붙일 개체 -----------------------------------------------------------------
def _same_kind(cap_kind, obj_kind) -> bool:
    return (cap_kind == "table") == (obj_kind == "table")


def attach(cap_rect, cap_kind, objs):
    """제목 줄 → (붙일 개체 번호, `"TOP"`|`"BOTTOM"`, 사이 pt) 또는 None. `objs` = [(사각형, 종류 `table`|`image`|`figure`)].

    가로로 겹치고(좌우 `CAP_SIDE` 너그럽게) 세로로 가까운(표 `TABLE_CAP_GAP`·그림 `FIG_CAP_GAP`) 것. 같은 종류·
    표 제목은 위 캡션·그림 제목은 아래 캡션·가까운 차례."""
    if not cap_rect:
        return None
    x0, y0, x1, y1 = cap_rect
    want = "TOP" if cap_kind == "table" else "BOTTOM"
    best = None
    for i, (r, k) in enumerate(objs):
        if not r:
            continue
        if min(x1, r[2] + _tr.CAP_SIDE) - max(x0, r[0] - _tr.CAP_SIDE) <= 0:
            continue
        gap = _tr.TABLE_CAP_GAP if k == "table" else _tr.FIG_CAP_GAP
        for side, d in (("TOP", r[1] - y1), ("BOTTOM", y0 - r[3])):
            if -2.0 <= d <= gap:
                key = (0 if _same_kind(cap_kind, k) else 1, 0 if side == want else 1, max(0.0, d))
                if best is None or key < best[0]:
                    best = (key, i, side, max(0.0, d))
    return None if best is None else (best[1], best[2], best[3])


def caption_lines(lines, objs, *, kind_of=lambda b: b.get("kind")):
    """HWPX 원본 모양 배치 — 줄 블록(`rect`·`text`·`size`) 가운데 캡션을 찾아 개체에 붙인다.

    반환: {개체 번호: {"cap": parse_caption, "side", "gap", "lines": [줄 블록…]}} — 그 줄들은 본문에 쓰지 않는다."""
    rects = [(o.get("rect"), kind_of(o)) for o in objs]
    out, taken = {}, set()
    order = sorted((b for b in lines if b.get("rect")), key=lambda b: (b["rect"][1], b["rect"][0]))
    for b in order:
        if id(b) in taken:
            continue
        cap = parse_caption(b.get("text", ""))
        if cap is None:
            continue
        got = attach(b["rect"], cap["kind"], rects)
        if got is None or got[0] in out:
            continue
        i, side, gap = got
        grp = [b]
        last = b
        size = float(b.get("size") or 10.0)
        orect = rects[i][0]
        for q in order:                                     # 꺾인 제목의 다음 줄
            if len(grp) > CAP_CONT_MAX or id(q) in taken or q is b:
                continue
            qr, lr = q["rect"], last["rect"]
            if qr[1] < lr[3] - 1:
                continue
            if qr[1] - lr[3] > size * CAP_CONT_GAP:
                break
            if abs(float(q.get("size") or size) - size) > 1.0 or parse_caption(q.get("text", "")) is not None:
                break
            if qr[0] < b["rect"][0] - size * 2 or (orect and qr[1] < orect[3] and qr[3] > orect[1]):
                break
            if side == "TOP" and orect and qr[3] > orect[1] + 1:
                break
            grp.append(q)
            last = q
        for q in grp:
            taken.add(id(q))
        out[i] = {"cap": cap, "side": side, "gap": gap, "lines": grp}
    return out
