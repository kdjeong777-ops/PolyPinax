"""텍스트 창 줄 글자 ↔ 본문(PDF pt) 자리 — 하이라이트 한 곳 (텍스트 창 SOT §6.1 '글자 ↔ 본문 자리', 261204-9).

칠할 때(고른 글자 → 본문 띠)와 다시 칠할 때(본문 띠 → 칠할 글자)가 **같은 함수**(`char_spans_x`)를 써서 둘이 어긋나지 않는다.

줄(`row`)은 `text_extract2.page_lines` 의 줄 — `text`, `rects`(이은 줄이면 원래 줄마다), `line_texts`(원래 줄마다의 글).
낱말(`words`)은 그 쪽 글자층 낱말 상자 `page.get_text("words")` 의 앞 다섯 값 (x0, y0, x1, y1, 글) — OCR 쪽·없는 쪽은 빈 목록.
Qt 를 쓰지 않는다(검사·앱 어디서나).
"""
from __future__ import annotations

HL_COVER_TOL = 0.3      # '전부 칠해짐' — 띠 양 끝에서 띠 높이의 이 배 안쪽까지 덮이면 덮였다
SAME_LINE = 0.5         # 같은 줄 — 세로로 두 높이 중 작은 쪽의 이 배 이상 겹침(앱 `_rects_overlap` 과 같은 값)


def same_line(a, b) -> bool:
    """두 사각형이 같은 글줄인가 — 가로로 조금이라도, 세로로 작은 쪽 높이의 절반 이상 겹침."""
    ax0, ay0, ax1, ay1 = a[:4]
    bx0, by0, bx1, by1 = b[:4]
    if min(ax1, bx1) <= max(ax0, bx0):
        return False
    ov = min(ay1, by1) - max(ay0, by0)
    return ov > 0 and ov >= SAME_LINE * min(ay1 - ay0, by1 - by0)


def _rects(row) -> list:
    rs = row.get("rects") or ([row["rect"]] if row.get("rect") else [])
    return [tuple(float(v) for v in r[:4]) for r in rs if r]


def segments(row) -> list:
    """줄 글을 원래 줄 조각으로 — [(글자 시작, 끝, 사각형)]. 조각 글(`line_texts`)이 줄 글에 차례로 있으면 그 자리,
    없으면(고친 줄·하이픈 붙임) 글자 수 비례로 나눈다. 사각형이 없으면 빈 목록."""
    text = row.get("text") or ""
    rects = _rects(row)
    if not rects:
        return []
    if len(rects) == 1:
        return [(0, len(text), rects[0])]
    parts = list(row.get("line_texts") or [])
    out = []
    if len(parts) == len(rects):
        pos, starts = 0, []
        for p in parts:
            key = (p or "").strip()[:8]
            k = text.find(key, pos) if key else -1
            if k < 0:
                starts = None
                break
            starts.append(k)
            pos = k + max(1, len(key))
        if starts is not None:
            starts[0] = 0
            for j, r in enumerate(rects):
                end = starts[j + 1] if j + 1 < len(starts) else len(text)
                out.append((starts[j], end, r))
            return out
    # 비례 — 조각 글 길이(없으면 사각형 폭)로
    weights = [len(p or "") for p in parts] if len(parts) == len(rects) else [max(1.0, r[2] - r[0]) for r in rects]
    tot = float(sum(weights)) or 1.0
    pos = 0
    for j, r in enumerate(rects):
        end = len(text) if j == len(rects) - 1 else min(len(text), pos + int(round(len(text) * weights[j] / tot)))
        out.append((pos, end, r))
        pos = end
    return out


def _line_words(rect, words) -> list:
    """사각형과 같은 줄이고 가운데가 그 안(양옆 2pt)인 낱말, 왼 → 오."""
    x0, y0, x1, y1 = rect
    got = []
    for w in words or ():
        try:
            wx0, wy0, wx1, wy1, wt = float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])
        except (TypeError, ValueError, IndexError):
            continue
        cx = (wx0 + wx1) / 2.0
        if x0 - 2.0 <= cx <= x1 + 2.0 and same_line((wx0, wy0, wx1, wy1), rect) and wt.strip():
            got.append((wx0, wx1, wt))
    got.sort(key=lambda t: t[0])
    return got


def char_spans_x(seg_text: str, rect, words) -> list:
    """조각 글의 글자마다 본문 x 범위 [(x0, x1)]. 낱말 상자 글이 조각 글에 차례로 맞으면 그 폭을 글자 수로 나누고,
    맞지 않는 글자는 양옆 맞은 자리 사이를 고르게 나눈다(하나도 안 맞으면 사각형 폭을 고르게)."""
    n = len(seg_text)
    if n == 0:
        return []
    rx0, rx1 = float(rect[0]), float(rect[2])
    xs = [None] * n
    pos = 0
    for wx0, wx1, wt in _line_words(rect, words):
        k = seg_text.find(wt, pos)
        if k < 0:
            continue
        step = (wx1 - wx0) / max(1, len(wt))
        for j in range(len(wt)):
            xs[k + j] = (wx0 + j * step, wx0 + (j + 1) * step)
        pos = k + len(wt)
    i = 0
    while i < n:
        if xs[i] is not None:
            i += 1
            continue
        j = i
        while j < n and xs[j] is None:
            j += 1
        left = xs[i - 1][1] if i > 0 else rx0
        right = xs[j][0] if j < n else rx1
        if right < left:
            right = left
        step = (right - left) / float(j - i)
        for k in range(i, j):
            xs[k] = (left + (k - i) * step, left + (k - i + 1) * step)
        i = j
    return xs


def _word_bounds(text: str, a: int, b: int):
    """[a, b) 를 낱말 끝까지 넓힌다(빈칸에서 멈춤) — 본문은 그 낱말 자리를 칠한다(사용자 결정)."""
    while a > 0 and not text[a - 1].isspace():
        a -= 1
    while b < len(text) and not text[b].isspace():
        b += 1
    return a, b


def rects_for_span(row, a: int, b: int, words) -> list:
    """줄 글 [a, b) 를 칠할 본문 띠 — 조각마다 하나(낱말 끝까지 넓힘, 앞뒤 빈칸은 뺀다). 사각형 없는 줄은 빈 목록."""
    text = row.get("text") or ""
    a, b = max(0, int(a)), min(len(text), int(b))
    if b <= a:
        return []
    a, b = _word_bounds(text, a, b)
    out = []
    for s0, s1, r in segments(row):
        lo, hi = max(a, s0), min(b, s1)
        if hi <= lo:
            continue
        xs = char_spans_x(text[s0:s1], r, words)
        idx = [k for k in range(lo, hi) if not text[k].isspace()]
        if not idx:
            continue
        x0 = min(xs[k - s0][0] for k in idx)
        x1 = max(xs[k - s0][1] for k in idx)
        if x1 > x0:
            out.append((x0, r[1], x1, r[3]))
    return out


def spans_for_marks(row, marks, words) -> list:
    """본문 칠(사각형들) → 이 줄에서 칠할 글자 범위 [(a, b)] — 띠와 같은 줄이고 글자 가운데가 띠 x 범위 안인 글자.
    빈칸은 양옆이 칠해졌을 때만 넣는다(낱말 사이가 끊기지 않게)."""
    text = row.get("text") or ""
    on = [False] * len(text)
    for s0, s1, r in segments(row):
        ms = [m for m in marks or () if same_line(m, r)]
        if not ms:
            continue
        xs = char_spans_x(text[s0:s1], r, words)
        for k in range(s0, s1):
            cx = (xs[k - s0][0] + xs[k - s0][1]) / 2.0
            if any(m[0] <= cx <= m[2] for m in ms):
                on[k] = True
    raw = list(on)
    for k, ch in enumerate(text):                  # 빈칸은 양옆 글자가 칠해졌을 때만
        if ch.isspace():
            on[k] = bool(raw[k] and 0 < k < len(text) - 1 and raw[k - 1] and raw[k + 1])
    out, k = [], 0
    while k < len(text):
        if on[k]:
            j = k
            while j < len(text) and on[j]:
                j += 1
            out.append((k, j))
            k = j
        else:
            k += 1
    return out


def covered(rects, marks) -> bool:
    """고른 자리(띠들)가 **전부** 칠해져 있나 — 띠마다 같은 줄 칠 띠들의 x 범위를 합쳐 양 끝 `HL_COVER_TOL` 안쪽까지 덮으면."""
    if not rects:
        return False
    for r in rects:
        x0, y0, x1, y1 = (float(v) for v in r[:4])
        tol = HL_COVER_TOL * max(0.0, y1 - y0)
        need0, need1 = x0 + tol, x1 - tol
        if need1 <= need0:
            need0 = need1 = (x0 + x1) / 2.0
        ivs = sorted((float(m[0]), float(m[2])) for m in marks or () if same_line(m, r))
        cur = need0
        for a, b in ivs:
            if a > cur + 0.01:
                break
            cur = max(cur, b)
            if cur >= need1:
                break
        if cur < need1:
            return False
    return True


def cut_bands(bands, rects, pw: float, ph: float) -> list:
    """정규화 띠 [(x0, x1, yc, h)] 에서 `rects`(pt) 와 같은 줄인 곳의 x 범위를 잘라낸다 — 남은 띠 목록(갈리면 둘)."""
    out = []
    for (bx0, bx1, yc, h) in bands:
        segs = [(bx0, bx1)]
        band_pt = (bx0 * pw, (yc - h / 2.0) * ph, bx1 * pw, (yc + h / 2.0) * ph)
        for r in rects or ():
            if not same_line(band_pt, r):
                continue
            c0, c1 = float(r[0]) / pw, float(r[2]) / pw
            nxt = []
            for s0, s1 in segs:
                if c1 <= s0 or c0 >= s1:
                    nxt.append((s0, s1))
                    continue
                if c0 > s0:
                    nxt.append((s0, c0))
                if c1 < s1:
                    nxt.append((c1, s1))
            segs = nxt
        for s0, s1 in segs:
            if (s1 - s0) * pw > 0.5:              # 반 pt 보다 짧은 조각은 버린다
                out.append((s0, s1, yc, h))
    return out
