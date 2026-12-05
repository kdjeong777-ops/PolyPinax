"""텍스트 창 — 제목 붙은 표·그림 자리 (텍스트 창 SOT §3.3.1·§3.3.2, 261204-17).

`text_extract2.page_lines` 가 부른다. 쪽(PyMuPDF `Page`)과 그 쪽의 줄(`{"text", "rect", ...}`)만 받는다 — pdfplumber 를 열지 않는다.

- `caption_tables` — pdfplumber 가 1열로 찾아 `_real_tables` 가 뺀 표(바깥 테두리 + 가로줄)와, 세로줄이 하나도 없는 표(가로줄만)를
  바로 위 **표 제목 줄**(`TABLE n`·`표 n`)로 알아본다(§3.3.1). 제목 없이는 늘지 않는다.
- `figures` — 선 그림(그려진 개체 무리 + 그림 제목 줄)과 이미지(제목이 가깝거나 안에 라벨 글)의 사각형(§3.3.2).
- `omit_figures` — 줄 가운데가 그림 안인 줄을 빼고 `[그림]` 한 줄을 둔다(그림 제목 줄은 남김).
"""
import re

FIG_OMIT_TEXT = "[그림]"         # 화면 문구가 아니라 본문 줄(표의 `[표 n열 × m행]` 과 같은 결) — 번역하지 않는다

# 261205-35(SOT §3.3.2): 부록 번호(`A-1`·`B.2`·`A3`)도 — 대문자 하나(+ `-`·`.`) 뒤에 숫자가 와야 한다(`Figure A shows` 는 아님)
# 261205-38(SOT §3.3.2 '번호 꼴은 한 곳'): 제목 번호 정규식은 이것 하나 — 머리말 캡션·줄잇기 제목(text_extract2)·번역 길(pdf_assets·
#   export_translation)이 끼워 쓴다. `(?-i:…)` 로 대소문자를 가린다(`re.I` 정규식에서도 `Figures 1` 의 `s` 를 부록 글자로 보지 않게).
#   로마 숫자는 뒤에 영문자가 붙지 않아야(`TABLE INPUTS`·`Figure It` 는 제목 아님).
CAP_NUM = r"(?-i:(?:[A-Z]\s*[.\-–]?\s*(?=\d))?(?:\d+|[IVX]+(?![A-Za-z]))(?:[.\-–]\d+)*)"
# 261205-41(SOT §3.3.2 '라벨·조사도 한 곳', 점검 261205-39 M6): 제목 라벨·번호 뒤 조사도 이 상수 하나 — text_extract2·번역 길·offline_mt 가 끼워 쓴다
CAP_LABEL_TABLE = r"(?:TABLE|Table|표|부표)"
CAP_LABEL_FIG = r"(?:FIGURE|Figure|FIG\.?|Fig\.?|그림|사진|도표|PHOTO|Photo|CHART|Chart)"
CAP_PARTICLE = r"(?:에서|에는|으로|처럼|보다|까지|부터|에|은|는|을|를|과|와|의|이|가|로|및)"
# 라벨과 번호 사이 닫는 괄호·`-`·`.` 하나(`<표> 1`·`표-1`)도 — 텍스트 창 줄잇기 제목 판정(종전 `_CAPTION_HEAD`)이 받던 꼴
_NUM = r"\s*[\]>)]?\s*[-.]?\s*(" + CAP_NUM + ")"
_PARTICLE = re.compile(r"^" + CAP_PARTICLE + r"(?:\s|$|[,.)])")
_CAP_TABLE = re.compile(r"^\s*[<\[(]?\s*" + CAP_LABEL_TABLE + _NUM)
_CAP_FIG = re.compile(r"^\s*[<\[(]?\s*" + CAP_LABEL_FIG + _NUM)

TABLE_CAP_GAP = 30.0       # 표 제목 줄 아래끝 ~ 표 위끝(pt)
FIG_CAP_GAP = 40.0         # 그림 제목 줄 ~ 그림 위·아래끝(pt)
CAP_SIDE = 40.0            # 제목 줄이 표·그림 좌우와 이만큼 벗어나도 겹친 것으로 본다(가운데 정렬 제목)
RULE_MIN_W = 80.0          # 가로줄만 있는 표 — 줄 길이 하한(pt)
RULE_EDGE = 3.0            #   같은 표의 줄은 좌우 끝이 이만큼 안에서 같다
RULE_MIN_N = 3             #   위·머리 아래·맨 아래
FIG_GAP = 14.0             # 선 그림 — 개체가 이만큼(pt) 안이면 한 무리
FIG_MIN_SHAPES_CAP = 3
FIG_MIN_W, FIG_MIN_H = 60.0, 40.0
FIG_MAX_SHAPES = 6000      # 이보다 많은 쪽은 선 그림을 찾지 않는다(응답성 — 그래프 점 수천 개)
FIG_BIG_SHARE = 0.6        # 쪽 넓이의 이 비율 이상인 개체는 쪽 바탕
IMG_MIN = 40.0             # 이미지 폭·높이 하한(pt)
PROSE_WORDS = 8            # 문장 줄 — 낱말 이만큼 이상, 또는 한글 20자 이상
PROSE_HANGUL = 20


def _ov(a0, a1, b0, b1) -> float:
    return min(a1, b1) - max(a0, b0)


def _is_prose(t: str) -> bool:
    t = t or ""
    return len(t.split()) >= PROSE_WORDS or (len(t) >= PROSE_HANGUL and any("가" <= c <= "힣" for c in t))


def _caption(t: str, rx) -> bool:
    """제목 줄인가 — 번호 바로 뒤에 조사가 붙으면(`그림 2에서`·`표 1은`) 표·그림을 가리키는 본문 문장이다."""
    m = rx.match(t or "")
    if not m:
        return False
    rest = t[m.end():].lstrip(" .>])")
    return not _PARTICLE.match(rest)


def caption_at(t: str):
    """줄 첫머리 표·그림 제목 → (`"table"`|`"figure"`, 번호(빈칸 없앰), 번호 뒤 나머지) / 아니면 None.

    텍스트 창과 번역 길(PDF 번역·요약 SOT §5 '캡션 번호 판정')이 함께 쓰는 판정 하나 — 조사 붙은 본문 문장은 None."""
    t = str(t or "")
    for kind, rx in (("table", _CAP_TABLE), ("figure", _CAP_FIG)):
        if _caption(t, rx):
            m = rx.match(t)
            return kind, re.sub(r"\s+", "", m.group(1)).replace("–", "-"), t[m.end():]
    return None


def has_caption(rows, kind: str) -> bool:
    """쪽에 표(`"table"`)·그림(`"figure"`) 제목 줄이 있는가 — 없으면 그려진 개체를 읽지 않는다(값싼 거르개)."""
    rx = _CAP_TABLE if kind == "table" else _CAP_FIG
    return any(_caption(str(r.get("text", "")), rx) for r in rows or [])


def regions(page, rows, one_col, known, want_figs: bool):
    """(제목 붙은 표 사각형, 그림 사각형) — `page_lines` 가 부르는 입구. 실패하면 빈 것(기능 저하, 오류 아님)."""
    extra, figs = [], []
    try:
        if has_caption(rows, "table"):
            extra = caption_tables(page, rows, one_col, known)
        if want_figs:
            figs = figures(page, rows, list(known) + extra)
    except Exception:
        return [], []
    return extra, figs


def _rect(r):
    return r.get("rect") if isinstance(r, dict) else None


def _inside(rc, bb, pad=1.0) -> bool:
    return rc[0] >= bb[0] - pad and rc[2] <= bb[2] + pad and rc[1] >= bb[1] - pad and rc[3] <= bb[3] + pad


def _center_in(rc, bb, pad=2.0) -> bool:
    cx, cy = (rc[0] + rc[2]) / 2.0, (rc[1] + rc[3]) / 2.0
    return bb[0] - pad <= cx <= bb[2] + pad and bb[1] - pad <= cy <= bb[3] + pad


def _caption_above(rows, bb, rx, gap) -> bool:
    for r in rows:
        rc = _rect(r)
        if rc and _caption(r.get("text", ""), rx) and -2.0 <= bb[1] - rc[3] <= gap \
                and _ov(rc[0], rc[2], bb[0] - CAP_SIDE, bb[2] + CAP_SIDE) > 0:
            return True
    return False


def _caption_near(rows, bb, rx, gap) -> bool:
    for r in rows:
        rc = _rect(r)
        if not rc or not _caption(r.get("text", ""), rx):
            continue
        if _ov(rc[0], rc[2], bb[0] - CAP_SIDE, bb[2] + CAP_SIDE) <= 0:
            continue
        if -2.0 <= rc[1] - bb[3] <= gap or -2.0 <= bb[1] - rc[3] <= gap:
            return True
    return False


def page_drawings(page) -> list:
    """쪽의 그려진 개체 — 쪽 객체에 붙은 것을 함께 쓴다(`text_extract2._page_drawings` 와 같은 자리 `_pp_drawings`)."""
    hit = getattr(page, "_pp_drawings", None)
    if hit is not None:
        return hit
    try:
        ds = page.get_drawings()
    except Exception:
        ds = []
    try:
        setattr(page, "_pp_drawings", ds)
    except Exception:
        pass
    return ds


def _hrules(page) -> list:
    out = []
    for d in page_drawings(page):
        for it in d.get("items", []) or []:
            try:
                if it[0] == "l":
                    a, b = it[1], it[2]
                    if abs(a.y - b.y) < 1.0 and abs(a.x - b.x) >= RULE_MIN_W:
                        out.append((min(a.x, b.x), float(a.y), max(a.x, b.x)))
                elif it[0] == "re":
                    r = it[1]
                    if r.width >= RULE_MIN_W:
                        if r.height < 3.0:
                            out.append((float(r.x0), float(r.y0), float(r.x1)))
                        elif d.get("type") in ("s", "fs"):        # 테두리 상자의 위·아래 변
                            out.append((float(r.x0), float(r.y0), float(r.x1)))
                            out.append((float(r.x0), float(r.y1), float(r.x1)))
            except Exception:
                continue
    return out


def _overlaps_any(bb, boxes) -> bool:
    return any(_ov(bb[0], bb[2], k[0], k[2]) > 0 and _ov(bb[1], bb[3], k[1], k[3]) > 0 for k in boxes)


def caption_tables(page, rows, one_col, known) -> list:
    """표 제목이 바로 위에 있는 1열 표(`one_col`, pdfplumber 사각형)와 가로줄만 있는 표의 사각형 목록(§3.3.1).
    `known` — 이미 찾은 표(겹치면 세지 않는다)."""
    out = []
    for bb in one_col or []:
        bb = tuple(float(v) for v in bb)
        if not _overlaps_any(bb, known) and _caption_above(rows, bb, _CAP_TABLE, TABLE_CAP_GAP):
            out.append(bb)
    groups = []
    for x0, y, x1 in sorted(_hrules(page), key=lambda r: r[1]):
        for g in groups:
            if abs(g["x0"] - x0) <= RULE_EDGE and abs(g["x1"] - x1) <= RULE_EDGE:
                if y - g["ys"][-1] > 1.5:
                    g["ys"].append(y)
                break
        else:
            groups.append({"x0": x0, "x1": x1, "ys": [y]})
    for g in groups:
        if len(g["ys"]) < RULE_MIN_N:
            continue
        bb = (g["x0"], g["ys"][0], g["x1"], g["ys"][-1])
        if _overlaps_any(bb, list(known) + out):
            continue
        if _caption_above(rows, bb, _CAP_TABLE, TABLE_CAP_GAP):
            out.append(bb)
    return out


def table_shape(rows, bb):
    """(열, 행) — 사각형 안 줄에서 센다(칸 나누기가 없는 표, §3.3.1). 칸마다 줄이 따로 잡힌 표가 있어 **높이가 겹치는 줄을 한 행**으로
    묶는다(가운데 높이가 그 줄 높이의 절반 안). 열 = 한 행의 칸 수(` | ` 로 이은 칸 포함) 최댓값."""
    ins = sorted((r for r in rows if _rect(r) and _center_in(_rect(r), bb)), key=lambda r: (_rect(r)[1] + _rect(r)[3]))
    bands = []                          # [중심 y, 높이, 칸 수]
    for r in ins:
        rc = _rect(r)
        cy, h = (rc[1] + rc[3]) / 2.0, max(1.0, rc[3] - rc[1])
        n = len(str(r.get("text", "")).split(" | "))
        if bands and abs(cy - bands[-1][0]) <= 0.5 * max(h, bands[-1][1]):
            bands[-1][2] += n
        else:
            bands.append([cy, h, n])
    return max((b[2] for b in bands), default=0), len(bands)


def _cluster(boxes, gap):
    """상자를 `gap` 안으로 이은 무리 — 무리 상자에 하나씩 붙이고, 붙은 뒤 겹치게 된 무리끼리 합친다(개체 × 무리 수)."""
    groups = []          # [bbox, n]
    for b in sorted(boxes, key=lambda b: (b[1], b[0])):
        hit = None
        for g in groups:
            gb = g[0]
            if _ov(b[0], b[2], gb[0], gb[2]) > -gap and _ov(b[1], b[3], gb[1], gb[3]) > -gap:
                hit = g
                break
        if hit is None:
            groups.append([list(b), 1])
        else:
            gb = hit[0]
            gb[0], gb[1], gb[2], gb[3] = min(gb[0], b[0]), min(gb[1], b[1]), max(gb[2], b[2]), max(gb[3], b[3])
            hit[1] += 1
    merged = True
    while merged:
        merged = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, c = groups[i][0], groups[j][0]
                if _ov(a[0], a[2], c[0], c[2]) > -gap and _ov(a[1], a[3], c[1], c[3]) > -gap:
                    a[0], a[1], a[2], a[3] = min(a[0], c[0]), min(a[1], c[1]), max(a[2], c[2]), max(a[3], c[3])
                    groups[i][1] += groups[j][1]
                    del groups[j]
                    merged = True
                    break
            if merged:
                break
    return [(tuple(g[0]), g[1]) for g in groups]


def figures(page, rows, tables) -> list:
    """그림 사각형 목록(§3.3.2). `tables` — 표 사각형(표가 먼저: 표를 감싼 바탕·표 안 줄은 그림이 아니다)."""
    try:
        pw, ph = float(page.rect.width), float(page.rect.height)
    except Exception:
        return []
    big = FIG_BIG_SHARE * pw * ph
    tables = [tuple(float(v) for v in t) for t in (tables or [])]
    out = []
    ds = page_drawings(page)
    if len(ds) <= FIG_MAX_SHAPES:
        shapes = []
        for d in ds:
            r = d.get("rect")
            if r is None:
                continue
            bb = (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
            if bb[2] - bb[0] < 0.5 and bb[3] - bb[1] < 0.5:
                continue
            if (bb[2] - bb[0]) * (bb[3] - bb[1]) >= big:
                continue
            if any(bb[0] <= t[0] + 2 and bb[1] <= t[1] + 2 and bb[2] >= t[2] - 2 and bb[3] >= t[3] - 2 for t in tables):
                continue                    # 표를 감싼 바탕
            if any(_ov(bb[0], bb[2], t[0], t[2]) > -2 and _ov(bb[1], bb[3], t[1], t[3]) > -2 for t in tables):
                continue                    # 표의 줄
            shapes.append(bb)
        for bb, n in _cluster(shapes, FIG_GAP):
            if bb[2] - bb[0] < FIG_MIN_W or bb[3] - bb[1] < FIG_MIN_H or n < FIG_MIN_SHAPES_CAP:
                continue
            if not _caption_near(rows, bb, _CAP_FIG, FIG_CAP_GAP):
                continue                    # ★ 선 그림은 제목이 있어야 한다(§3.3.2 — 제목 없는 무리는 표·글 상자와 갈리지 않는다)
            ins = [r for r in rows if _rect(r) and _inside(_rect(r), bb)]
            if ins and sum(1 for r in ins if _is_prose(r.get("text", ""))) * 2 > len(ins):
                continue
            out.append(bb)
    try:
        infos = page.get_image_info()
    except Exception:
        infos = []
    for im in infos:
        try:
            x0, y0, x1, y1 = (float(v) for v in im["bbox"])
        except Exception:
            continue
        bb = (x0, y0, x1, y1)
        if x1 - x0 < IMG_MIN or y1 - y0 < IMG_MIN or (x1 - x0) * (y1 - y0) >= big:
            continue
        if _overlaps_any(bb, tables) or any(_inside(bb, f, 2.0) for f in out):
            continue
        over, cross, inner = 0, 0, 0
        for r in rows:
            rc = _rect(r)
            if not rc or _ov(rc[1], rc[3], y0, y1) <= 0 or _ov(rc[0], rc[2], x0, x1) <= 0:
                continue
            if _inside(rc, bb):
                inner += 1
            else:
                cross += 1
            if _ov(rc[0], rc[2], x0, x1) > 0.5 * (rc[2] - rc[0]) and _is_prose(r.get("text", "")):
                over += 1
        if over >= 2 or cross >= 2:
            continue                        # 본문이 위로 흐르거나 경계를 가로지른다 — 바탕·워터마크
        if not inner and not _caption_near(rows, bb, _CAP_FIG, FIG_CAP_GAP):
            continue                        # 뺄 글도 제목도 없다 — `[그림]` 을 덧붙이지 않는다
        out.append(bb)
    return out


def omit_figures(rows, figs) -> list:
    """그림 안 줄을 빼고 그림마다 `[그림]` 한 줄(§3.3.2). 그림 제목 줄·표 자리 줄은 남긴다.
    `[그림]` 은 그 그림의 **첫 줄이 있던 자리**에 둔다 — 다시 늘어놓지 않는다(2단 쪽의 읽는 차례를 지킨다).
    뺀 줄이 없는 그림(글 없는 이미지)은 그 아래·옆으로 겹치는 첫 줄 앞에, 그런 줄이 없으면 끝에. 이미 `[그림]` 이 있으면 더 넣지 않는다."""
    if not figs:
        return rows
    figs = [tuple(f) for f in figs]
    key = lambda f: tuple(round(v, 1) for v in f)
    done = {key(tuple(r["rect"])) for r in rows if r.get("kind") == "figure" and r.get("rect")}
    out = []
    for r in rows:
        rc = _rect(r)
        if rc and r.get("kind") not in ("table", "figure") and not _caption(r.get("text", ""), _CAP_FIG):
            hit = next((f for f in figs if _center_in(rc, f)), None)
            if hit is not None:
                if key(hit) not in done:
                    done.add(key(hit))
                    out.append({"text": FIG_OMIT_TEXT, "style": "body", "rect": hit, "kind": "figure"})
                continue
        out.append(r)
    for f in figs:
        if key(f) in done:
            continue
        row = {"text": FIG_OMIT_TEXT, "style": "body", "rect": f, "kind": "figure"}
        at = next((i for i, r in enumerate(out)
                   if _rect(r) and _rect(r)[1] >= f[1] - 2 and _ov(_rect(r)[0], _rect(r)[2], f[0], f[2]) > 0), len(out))
        out.insert(at, row)
        done.add(key(f))
    return out
