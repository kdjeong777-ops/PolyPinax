"""명함 그림 구획 나누기(명함 SOT §5.28) — 줄인 그림을 재귀 XY 자르기로 잎(줄·낱말 무리)으로 나누고 잎마다 높이·획 굵기를 잰다.
굵거나 큰 잎을 골라 원래 해상도에서 다시 읽게 한다(`recognize.block_lines`). numpy·PIL 만 쓴다. 배경 일꾼에서 부른다(응답성 SOT §4)."""
from __future__ import annotations

LONG = 1200              # 긴 변을 이만큼으로 줄여(또는 키워) 잰다 — 명함 크기와 무관하게
BLOCK_TOPK = 3           # 다시 읽을 구획 수(정답 대조 학습 묶음 — 4 와 같고 OCR 은 3/4)
BOLD_MIN = 1.1           # 카드 기준 대비 굵기 비 — 이 이상이거나
SIZE_MIN = 1.2           #   높이 비가 이 이상인 잎만 다시 읽는다


def _np():
    import numpy as np
    return np


def gray(im):
    from PIL import Image, ImageOps
    g = ImageOps.autocontrast(im.convert("L"), cutoff=1)
    k = LONG / float(max(g.size) or 1)
    return g.resize((max(1, int(g.width * k)), max(1, int(g.height * k))), Image.LANCZOS)


def _otsu(a) -> int:
    np = _np()
    h = np.bincount(a.ravel(), minlength=256).astype(float)
    p = h / max(1.0, h.sum())
    om = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    sb = (mu[-1] * om - mu) ** 2 / (om * (1 - om) + 1e-12)
    return int(np.argmax(sb))


def binarize(g):
    """회색조 → 글자 칠(True). 어두운 바탕은 뒤집고, 줄 절반 넘게 칠한 괘선·가장자리 띠는 지운다."""
    np = _np()
    a = np.asarray(g, dtype=np.uint8)
    ink = a < _otsu(a)
    if ink.mean() > 0.5:
        ink = ~ink
    H, W = ink.shape
    ink[ink.sum(1) > 0.5 * W, :] = False
    ink[:, ink.sum(0) > 0.5 * H] = False
    b = max(2, int(0.01 * min(H, W)))
    ink[:b, :] = False
    ink[-b:, :] = False
    ink[:, :b] = False
    ink[:, -b:] = False
    return ink


def _runs(prof, min_gap: int, tol: int = 0) -> list:
    """프로필이 tol 넘는 구간들 — 빈 틈이 min_gap 보다 짧으면 잇는다."""
    on = prof > tol
    segs, i, n = [], 0, len(prof)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            segs.append([i, j])
            i = j
        else:
            i += 1
    out = segs[:1]
    for s in segs[1:]:
        if s[0] - out[-1][1] < min_gap:
            out[-1][1] = s[1]
        else:
            out.append(s)
    return out


def xy_cut(ink, box, out: list, depth: int = 0) -> list:
    """재귀 XY 자르기 — 빈 가로줄로 먼저, 다음 빈 세로 띠로. 잎 = (y0, y1, x0, x1) 픽셀."""
    y0, y1, x0, x1 = box
    sub = ink[y0:y1, x0:x1]
    if depth > 40 or sub.sum() < 6:
        return out
    rows = _runs(sub.sum(1), 4, tol=max(1, int(0.004 * (x1 - x0))))      # 잡티 몇 점은 빈 줄로 본다
    if len(rows) > 1:
        for a, b in rows:
            xy_cut(ink, (y0 + a, y0 + b, x0, x1), out, depth + 1)
        return out
    ys, ye = rows[0] if rows else (0, sub.shape[0])
    sub2 = sub[ys:ye]
    h = ye - ys
    gap = max(8, int(min(h, 0.03 * ink.shape[1]) * 1.6))                 # 글자 높이(또는 너비 3%)의 1.6 배 넘는 빈 띠
    cols = _runs(sub2.sum(0), gap)
    if len(cols) <= 1 and h > 0.12 * ink.shape[0]:
        cols = _runs(sub2.sum(0), 10)                                     # 키 큰 덩이(QR·괘선 옆 여러 줄)는 좁은 띠로도
    if len(cols) > 1:
        for a, b in cols:
            xy_cut(ink, (y0 + ys, y0 + ye, x0 + a, x0 + b), out, depth + 1)
        return out
    xs, xe = cols[0] if cols else (0, sub2.shape[1])
    out.append((y0 + ys, y0 + ye, x0 + xs, x0 + xe))
    return out


def _erode(m):
    np = _np()
    p = np.pad(m, 1, constant_values=False)
    r = p[1:-1, 1:-1].copy()
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            r &= p[dy:dy + m.shape[0], dx:dx + m.shape[1]]
    return r


def stroke(m) -> float:
    """획 굵기(픽셀) ≈ 2 × 평균 거리 — 침식을 거듭해 살아남은 점 수의 합 ÷ 처음 점 수."""
    n0 = int(m.sum())
    if not n0:
        return 0.0
    tot, cur = 0, m
    for _ in range(30):
        cur = _erode(cur)
        c = int(cur.sum())
        if not c:
            break
        tot += c
    return 2.0 * tot / n0 + 1.0


SIZE_SPLIT = 0.8         # 한 잎 안 글자 높이가 가장 큰 글자의 이 배 미만이면 '작은 글자'(직위·직책) — 261129-19
GLYPH_GAP = 0.25         # 글자 하나로 잇는 세로 띠 틈(잎 높이 비율) — 한글 자모 사이 틈은 잇는다
BIG_MIN, BIG_MAX = 2, 4  # 큰 글자 무리가 이 수일 때만(성명 2~4자)
SW_SAME = 1.35           # 큰 글자끼리 획 굵기 비 상한(같은 굵기)
MERGED_W = 1.35          # 경계 큰 글자가 가운데 큰 글자 너비의 이 배를 넘으면 직책 끝 글자와 붙은 것(261129-21)


def glyphs(m, fine: bool = False) -> list:
    """잎 칠(True) → 글자 덩이 [(x0, x1, y0, y1)] 왼쪽부터 — 세로 띠를 틈 `GLYPH_GAP` 아래로 잇는다.
    `fine`: 잘게 나눠 큰·작은 글자로 매긴 뒤 같은 쪽끼리만 잇는다(261129-21)."""
    np = _np()
    H = m.shape[0]
    cols = m.any(0)

    def box(a, b):
        rows = np.nonzero(m[:, a:b].any(1))[0]
        return (a, b, int(rows[0]), int(rows[-1]) + 1) if len(rows) else None
    if not fine:
        return [x for x in (box(a, b) for a, b in _runs(cols.astype(int), max(1, int(GLYPH_GAP * H)))) if x]
    # 먼저 잘게(틈 2px 이상이면 가름) 나눠 큰·작은 글자로 매긴 뒤 같은 쪽끼리만 잇는다 — 작은 직책 글자와 큰 첫 이름 글자가
    # 틈 `GLYPH_GAP` 안에 붙어도 한 글자가 되지 않게(261129-21)
    fine = [x for x in (box(a, b) for a, b in _runs(cols.astype(int), 2)) if x]
    if not fine:
        return []
    hmax = max(y1 - y0 for _, _, y0, y1 in fine)
    tall = [(y1 - y0) >= SIZE_SPLIT * hmax for _, _, y0, y1 in fine]
    out, cur, kind = [], None, None
    for f, t in zip(fine, tall):
        if cur is not None and t == kind and f[0] - cur[1] < max(1, int(GLYPH_GAP * H)):
            cur = (cur[0], f[1])
        else:
            if cur is not None:
                out.append(box(*cur))
            cur, kind = (f[0], f[1]), t
    out.append(box(*cur))
    return [x for x in out if x]


def big_span(m):
    """잎 안에 작은 글자(직위·직책)와 큰 글자가 함께 있으면 큰 글자 무리의 가로 자리 (x0, x1) 픽셀, 아니면 None(261129-19,
    사용자 지시 '직책이 붙어서 있을 경우 글자 크기를 비교하여 … 같은 글자 크기와 두께'). 큰 글자는 2~4개·한쪽에 이어져 있고
    (작은 글자가 사이에 끼지 않음) 높이·획 굵기가 서로 비슷해야 한다."""
    for fine in (False, True):                         # 종전 나누기로 못 가르면(직책 끝과 첫 글자가 한 덩이) 잘게(261129-21)
        r = _big_span(m, glyphs(m, fine), trim=fine)
        if r:
            return r
    return None


def _big_span(m, g, trim: bool = False):
    if len(g) < BIG_MIN + 1:
        return None
    hs = [y1 - y0 for _, _, y0, y1 in g]
    hmax = max(hs)
    big = [i for i, h in enumerate(hs) if h >= SIZE_SPLIT * hmax]
    if not (BIG_MIN <= len(big) <= BIG_MAX) or len(big) == len(g):
        return None
    if big != list(range(big[0], big[-1] + 1)):
        return None                                    # 큰 글자 사이에 작은 글자 — 한 무리가 아니다
    x0, x1 = g[big[0]][0], g[big[-1]][1]
    ws = [g[i][1] - g[i][0] for i in big]
    if trim and len(big) >= 3:
        # 261129-21: 작은 글자 쪽 끝 큰 글자가 다른 큰 글자보다 넓으면 직책 끝 글자와 붙은 것 — 다른 큰 글자 너비만 남긴다
        wm = sorted(ws[1:-1] or ws)[len(ws[1:-1] or ws) // 2]
        if big[0] > 0 and ws[0] > MERGED_W * wm:
            x0 = g[big[0]][1] - wm
        if big[-1] < len(g) - 1 and ws[-1] > MERGED_W * wm:
            x1 = g[big[-1]][0] + wm
    sws = [stroke(m[g[i][2]:g[i][3], max(g[i][0], x0):min(g[i][1], x1)]) for i in big]
    if min(sws) <= 0 or max(sws) / min(sws) > SW_SAME:
        return None
    return x0, x1


def leaves(im, chunks: bool = False) -> list:
    """그림(PIL) → 잎 목록 {y0, y1, x0, x1(그림 비율), h(높이 비율), sw(획 굵기 px)}. 바탕·그림 덩이는 뺀다.
    `chunks`: 같은 줄 잎을 이은 덩이 중 작은 글자(직위)와 큰 글자 무리가 함께인 것을 `chunk` 잎으로 덧붙인다
    (큰 글자 무리 자리 `bx0`·`bx1`, 그림 비율 — 261129-19)."""
    ink = binarize(gray(im))
    H, W = ink.shape
    out = []
    for y0, y1, x0, x1 in xy_cut(ink, (0, H, 0, W), []):
        h, w = y1 - y0, x1 - x0
        if h < 6 or w < 4:
            continue
        m = ink[y0:y1, x0:x1]
        if float(m.mean()) > 0.6 or h > 0.35 * H:
            continue
        out.append({"y0": y0 / H, "y1": y1 / H, "x0": x0 / W, "x1": x1 / W, "h": h / H, "sw": stroke(m),
                    "_px": (y0, y1, x0, x1)})
    if chunks:
        out += _row_chunks(ink, out, W, H)
    for lf in out:
        lf.pop("_px", None)
    return out


CHUNK_GAP = 1.0          # 같은 줄 잎을 한 덩이로 잇는 가로 틈(두 잎 중 큰 높이 배) — 넓게 띄운 이름·붙은 직위


def _row_chunks(ink, lv: list, W: int, H: int) -> list:
    """같은 줄에서 가까이 이어진 잎들(넓게 띄운 이름 글자는 xy 자르기가 낱글자 잎으로 쪼갠다)을 한 덩이로 묶어,
    작은 글자와 큰 글자 무리가 함께면 그 덩이를 `chunk` 잎으로(큰 글자 자리 `bx0`·`bx1`) — 261129-19.
    덩이 잎은 구획 고르기(`pick_blocks`)에 쓰지 않는다. 잎 하나 안에서 갈리는 것도 같은 길(덩이 하나)."""
    px = sorted((lf["_px"] for lf in lv), key=lambda p: (p[0], p[2]))
    used = [False] * len(px)
    out = []
    for i, a in enumerate(px):
        if used[i]:
            continue
        grp = [a]
        used[i] = True
        changed = True
        while changed:
            changed = False
            y0 = min(p[0] for p in grp); y1 = max(p[1] for p in grp)
            x1 = max(p[3] for p in grp); x0 = min(p[2] for p in grp)
            for j, b in enumerate(px):
                if used[j]:
                    continue
                ov = min(y1, b[1]) - max(y0, b[0])
                hh = max(y1 - y0, b[1] - b[0])
                if ov < 0.5 * min(y1 - y0, b[1] - b[0]):
                    continue                           # 같은 줄이 아니다
                gap = max(b[2] - x1, x0 - b[3])
                if gap <= CHUNK_GAP * hh:
                    grp.append(b)
                    used[j] = True
                    changed = True
        y0 = min(p[0] for p in grp); y1 = max(p[1] for p in grp)
        x0 = min(p[2] for p in grp); x1 = max(p[3] for p in grp)
        bs = big_span(ink[y0:y1, x0:x1])
        if bs:
            out.append({"y0": y0 / H, "y1": y1 / H, "x0": x0 / W, "x1": x1 / W, "h": (y1 - y0) / H, "sw": 0.0,
                        "chunk": True, "bx0": (x0 + bs[0]) / W, "bx1": (x0 + bs[1]) / W, "_px": (y0, y1, x0, x1)})
    return out


def _wmedian(vals, ws) -> float:
    np = _np()
    if not vals:
        return 1.0
    o = np.argsort(vals)
    v, w = np.asarray(vals)[o], np.asarray(ws)[o]
    c = np.cumsum(w)
    return float(v[min(len(v) - 1, int(np.searchsorted(c, c[-1] / 2)))])


def pick_blocks(lv: list, k: int = 0) -> list:
    """다시 읽을 잎 — 카드 기준(너비로 무게 준 중앙값)보다 굵거나 큰 글 잎을 굵기비×크기비 차례로 k 개(0 = `BLOCK_TOPK`)."""
    k = k or BLOCK_TOPK
    txt = [x for x in lv if 0.012 < x["h"] < 0.25 and (x["x1"] - x["x0"]) > 0.03 and not x.get("chunk")]
    if not txt:
        return []
    ws = [x["x1"] - x["x0"] for x in txt]
    sw_ref = _wmedian([x["sw"] for x in txt], ws)
    h_ref = _wmedian([x["h"] for x in txt], ws)
    sc = []
    for x in txt:
        b, s = x["sw"] / max(0.5, sw_ref), x["h"] / max(1e-3, h_ref)
        if b >= BOLD_MIN or s >= SIZE_MIN:
            sc.append((b * s, x))
    sc.sort(key=lambda t: -t[0])
    return [x for _, x in sc[:k]]
