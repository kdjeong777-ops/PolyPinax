# -*- coding: utf-8 -*-
"""쪽의 표·그림 자리 판정 — 텍스트 창·형식 변환·문서 번역이 함께 쓰는 한 길(문서 인식 SOT §4·§5, 261205-52).

- `drawn_figures` — 선으로 그린 그림(도표·도식·선 그림) 영역. 축 눈금이면 도표, 글 든 상자 여럿이면 도식, 표로 잡힌 도표 자리(`charts`)도
  그림. 글이 든 선 묶음은 그림 제목(안·곁)·축 눈금·틀 밖 그림 획 가운데 하나가 있어야 그림이다(해설 상자·장 표지 틀은 글).
- `chart_table` — 표로 잡힌 영역이 도표인가(`text_extract2._tables` 가 표에서 뺀다).
- `axis_ticks` — 축 눈금 판정.
- 세 길이 함께 쓰는 낮은 판정도 여기 한 곳(261205-62, 문서 인식 SOT §1 '사본 모으기'): `page_drawings`(쪽 그려진 개체 캐시)·
  `prose_line`(본문 줄)·`crossing`(경계를 가로지르는 본문 줄 — 글 뒤 바탕·워터마크)·`BG_MIN_AREA`(쪽 바탕 그림).
이 모듈은 PyMuPDF `Page` 와 줄(`{"rect", "text"}`)만 받는다 — pdfplumber·Qt 를 열지 않는다. 규칙 번호(§)는 문서 인식 SOT.
"""
from __future__ import annotations

FIG_MIN_PT = 36         # 선 그림으로 보는 가장 작은 가로·세로
FIG_MIN_PATHS = 4       # 선 조각이 이만큼은 있어야 그림(글 상자 테두리·밑줄은 그림이 아니다)
FIG_MAX_TEXT = 0.5      # 영역 안 글 면적이 이 비율 이상이면 글 상자다
FIG_TEXT_LINES = 2      # 영역 너비의 FIG_LINE_FRAC 넘는 긴 글 줄이 이만큼 있으면 글 상자다(테두리 친 문단 — 261014-30 표본 시험)
FIG_LINE_FRAC = 0.5
FIG_MAX_CHARS = 150     # 영역 안 글 줄의 글자(빈칸 뺌)가 이만큼이면 글 영역(261202-2 — 단을 둘러싼 선 묶음)
FIG_LABEL_CHARS = 12    # 선 그림 곁의 이름표(눈금·축 글)로 보는 줄의 글자 수 상한(빈칸 뺌) — 261205-49 §1.8 '도표는 한 장'
FIG_LABEL_GAP = 12.0    # 선 그림 영역에서 이만큼(pt) 안의 이름표는 그림에 넣는다
# 261205-51(§1.8 '표와 그림의 구분'): 축 눈금이 있는 선 묶음은 도표 — 글 상자 걸러내기(FIG_TEXT_LINES·FIG_MAX_CHARS)를 건너뛰고,
#   표로 잡혔어도(격자선 칸) 그림이다. 실제 막대 그래프의 눈금 줄·범례 줄이 '긴 글 줄' 로, 이름표가 150자를 넘어 글 상자로 빠졌다
CHART_TICKS = 4         # 숫자만인 낱말이 이만큼 같은 간격·같은 값 차이로 한 줄(가로축) 또는 한 열(세로축)에 서면 축 눈금
CHART_TICK_TOL = 0.15   # 눈금 간격 허용 오차(간격 대비)
CHART_ALIGN = 2.5       # 세로축 눈금의 오른쪽 끝·가로축 눈금의 가운데 높이 맞춤 허용(pt)
CHART_TICK_GAP = 8.0    # 세로축 눈금 바로 오른쪽(이 pt 안)에 글이 있으면 번호 붙은 줄이다(눈금이 아니다)
CHART_NEAR = 30.0       # 선 묶음 밖 이만큼(pt) 안의 눈금도 본다(축 숫자는 축선 밖에 놓인다)
CHART_MARK_GAP = 15.0   # 눈금 숫자와 그 눈금 표시·격자선 끝 사이 허용(pt)
PROSE_WORDS = 8         # 본문 줄 — 글자 든 낱말이 이만큼 이상(`prose_line`, 그림 이름표는 몇 낱말뿐이다)
PROSE_HANGUL = 20       #   또는 한글이 든 줄이 이 글자 수 이상(한글 문장은 낱말이 적다 — 텍스트 창 이미지 규칙의 값)
CHART_PROSE_WORDS = PROSE_WORDS   # 옛 이름 — 이어진 낱말 덩어리(`_runs`) 하나가 본문 줄인지도 `prose_line` 으로 본다
CHART_PROSE_LINES = 2   # 본문 줄이 이만큼 든 영역은 도표가 아니다(테두리 친 문단에 숫자 열이 있어도)
CHART_RUN_GAP = 0.6     # 같은 줄 낱말 사이가 글자 높이의 이 배를 넘으면 다른 덩어리(도표 항목 이름은 틈이 벌어져 놓인다)
CHART_LABEL_CHARS = 40  # 도표 곁 이름표(축 제목·범례·항목 이름) 덩어리 하나의 글자 수 상한(빈칸 뺌)
DIAG_BOXES = 3         # 글 든 상자가 서로 떨어져 이만큼 있으면 도식(흐름도) — 도표와 같이 한 장
DIAG_BOX_MIN = 10.0     # 도식 상자로 보는 가장 작은 가로·세로(pt)
DIAG_BOX_GAP = 2.0      # 이만큼(pt) 안에 다른 상자가 닿으면 표 칸(변을 맞댐) — 도식 상자가 아니다
CHART_FILLS = 3        # 표로 잡힌 영역이 도표가 되려면 칠한 도형(막대·범례 칸)이 이만큼
CHART_EMPTY = 0.6       # 표로 잡힌 영역이 도표가 되려면 빈 칸이 이 몫 이상
GROUP_MAX_PATHS = 1500  # `_beside_tables` 가 이어진 선 무리를 고를 때 쌍 비교하는 선 수 상한(넘으면 남은 선 전체)
FIG_GAP = 14.0          # 그려진 개체가 이만큼(pt) 안이면 한 무리(텍스트 창 261204-17 값 — 그림 조각·이름표 선을 한 그림으로)
FIG_BG_SHARE = 0.6      # 쪽 넓이의 이만큼 이상인 **개체 하나·무리**는 쪽 틀 — 무리 짓기에서 빼고 안을 다시 묶는다(그림이 바탕인지는 `BG_MIN_AREA`)
FIG_MIN_SHAPES_CAP = 3  # 그림 제목이 곁에 있으면 선 조각 이만큼부터 그림(텍스트 창 261204-17 값)
FIG_MERGE_RATIO = 2.0   # 반 넘게 겹치는 두 그림의 넓이가 이 배 안이면 합친다(`drawn_figures` 끝)
FIG_CROSS_LINES = 2     # 경계를 가로지르는 본문 줄이 이만큼이면 글 뒤 바탕·워터마크 도형(`crossing`)
FIG_CROSS_WORDS = 5     # 가로지르는 '본문 줄' 로 세는 줄의 글자 든 낱말 수 하한
FIG_CROSS_SHARE = 0.25  # 줄 너비의 이만큼 넘게 안에도 밖에도 있으면 가로지르는 줄
FRAME_LONG = 0.7        # 영역 가로·세로의 이만큼 넘게 뻗은 가는 선(또는 두 방향 다 뻗은 사각형)은 틀 — `_frame_like`
FRAME_THIN = 3.0        # 틀 선으로 보는 굵기 상한(pt, 영역 크기의 5% 와 큰 쪽)
FIG_MAX_SHAPES = 6000   # 그려진 개체가 이보다 많은 쪽은 선 묶음 그림을 찾지 않는다(응답성 — 그래프 점 수천 개, 텍스트 창 261204-17 상한을 공용으로)
BG_MIN_AREA = 0.8      # 쪽의 이만큼을 덮는 그림(박힌 이미지·선 무리)은 바탕 — 세 길 모두 그림으로 보지 않는다(261205-62 텍스트 창 이미지 0.6 도 이 값)


def _area(r) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _inter(a, b) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def _inside(inner, outer, pad=2.0) -> bool:
    return (inner[0] >= outer[0] - pad and inner[1] >= outer[1] - pad
            and inner[2] <= outer[2] + pad and inner[3] <= outer[3] + pad)


def page_drawings(page) -> list:
    """쪽의 그려진 개체(`get_drawings`) — 쪽 객체에 붙여(`_pp_drawings`) 한 번만 읽는다. 텍스트 창(표 줄·괘선·구역 상자·그림)·
    형식 변환(표 칸 크기·단 나눔 선)·이 모듈이 함께 쓰는 하나(261205-62 — 종전 `text_regions`·`text_extract2` 에 같은 함수가 둘)."""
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


def prose_line(t, words: int = PROSE_WORDS, hangul: bool = True) -> bool:
    """본문 줄 — 글자 든 낱말이 `words` 개 이상이거나, (`hangul`) 한글이 든 줄이 `PROSE_HANGUL` 자 이상(261205-62, 문서 인식 SOT §5 —
    텍스트 창 이미지 규칙·선 그림 ③-3·⑥ 본문 덩어리·⓪ 가로지름이 따로 두던 판정 넷을 하나로). 숫자·기호만인 낱말은 세지 않는다(눈금 줄).
    선 그림 **안** 글(③-3·⑥)은 `hangul=False` — 흐름도 상자 글('2 단계 : 교통량을 첨두시간 승용차 교통량으로 환산')이 한글 20자를 넘어
    본문 줄로 세어져 표본 편람 흐름도 셋이 그림에서 빠졌다(261205-62 실측). 이미지 위 글·경계를 가로지르는 줄은 한글 규칙을 쓴다."""
    t = str(t or "").strip()
    if sum(1 for w in t.split() if any(c.isalpha() for c in w)) >= words:
        return True
    return hangul and len(t) >= PROSE_HANGUL and any("가" <= c <= "힣" for c in t)


def crossing(lines, r) -> int:
    """영역 `r` 경계를 가로지르는 본문 줄 수 — `prose_line(…, FIG_CROSS_WORDS)` 인 줄(떨어진 조각을 ` | ` 로 이은 이름표 줄은 뺌)이
    너비의 `FIG_CROSS_SHARE` 넘게 안에도, 밖에도 있다(이름표·눈금은 짧고, 본문 줄은 길다). 선 그림 ⓪ 과 텍스트 창 이미지(§5.3)가 함께 쓴다."""
    n = 0
    for ln in lines:
        q = ln.get("rect")
        t = str(ln.get("text", ""))
        if not q or " | " in t or not prose_line(t, FIG_CROSS_WORDS):
            continue
        w = q[2] - q[0]
        if w <= 0 or not (q[1] < r[3] and q[3] > r[1]):
            continue
        inside = max(0.0, min(q[2], r[2]) - max(q[0], r[0]))
        if inside >= FIG_CROSS_SHARE * w and (w - inside) >= FIG_CROSS_SHARE * w:
            n += 1
    return n


_crossing = crossing     # 옛 이름


def drawn_figures(page, tables, lines, charts=()) -> list:
    """선으로 그린 그림 영역(§1 조건). `charts` — 표로 잡혔다가 도표로 판정되어 빠진 영역(`PageSource.chart_boxes`, 261205-51):
    선 묶음이 쪽 틀과 이어져 묶음으로는 못 잡아도 그 자리를 도표 한 장으로 둔다."""
    from viewer.text_regions import caption_at
    try:
        drawings = page_drawings(page)
        paths = [p.get("rect") for p in drawings]
        prect = page.rect
    except Exception:
        return []
    parea = _area(tuple(prect))
    words = _words(page)
    segs = _segments(page)
    tboxes = [tuple(t) for t, _rows in tables]
    # 무리 짓기에서 빼는 표는 그림 한 장 크기 이상만 — 그래프 안 이름표 칸 하나가 '표' 로 잡혀 축 틀을 빼고 그래프를 쪼갰다(261205-52 실측)
    big = [t for t in tboxes if (t[2] - t[0]) >= FIG_MIN_PT and (t[3] - t[1]) >= FIG_MIN_PT]
    clusters = _clusters(paths, parea, big) if len(drawings) <= FIG_MAX_SHAPES else []
    out = []
    split = set()
    while clusters:
        r = clusters.pop(0)
        if (r[2] - r[0]) < FIG_MIN_PT or (r[3] - r[1]) < FIG_MIN_PT:
            continue
        a = _area(r)
        if a >= BG_MIN_AREA * parea:                     # 쪽 테두리
            continue
        n = sum(1 for pr in paths if pr is not None and _inside((pr.x0, pr.y0, pr.x1, pr.y1), r))
        if n < FIG_MIN_SHAPES_CAP:
            continue
        inside = [ln for ln in lines if ln.get("rect") and _inside(ln["rect"], r)]
        if crossing(lines, r) >= FIG_CROSS_LINES:
            continue          # 261205-52: 본문 줄이 경계를 가로지른다 — 글 뒤의 바탕·워터마크 도형(텍스트 창 이미지 규칙과 같게)
        caps = [tuple(ln["rect"]) for ln in inside if caption_at(str(ln.get("text", "")))]
        if len(caps) >= 2 or a >= FIG_BG_SHARE * parea:
            # 261205-52: 제목 둘 이상을 두른 틀·쪽 틀만 한 무리 — 그림 여럿·쪽 틀이다. 틀(묶음 변을 따라 길게 그은 선)을 빼고 안을 다시 묶는다
            if r not in split:
                split.add(r)
                inner = [p for p in paths if p is not None and _inside((p.x0, p.y0, p.x1, p.y1), r) and not _frame_like(p, r)]
                sub = [c for c in _clusters(inner, parea, big) if c != r]
                split.update(sub)
                clusters[:0] = sub
            continue
        if caps:
            # 261205-51: 그림 틀이 제목 줄까지 두른 묶음 — 제목 줄에 닿지 않는 선들만의 영역으로 다시 잡는다(제목은 글로 남는다).
            #   여러 그림·제목을 두른 쪽 틀은 다시 잡아도 제목이 안에 남아 아래에서 빠진다
            #   다시 잡은 영역이 도표(축 눈금)·도식(글 든 상자 여럿)일 때만 — 제목 뺀 표 틀이 글 상자 걸러내기를 지나 그림이 되었다(표본 편람)
            rr = _beside_tables(paths, r, caps)
            if (rr is not None and not any(_inside(cp, rr) for cp in caps)
                    and (axis_ticks(words, rr, segs) or len(_text_boxes(drawings, words, rr)) >= DIAG_BOXES)):
                r = rr
                a = _area(r)
                inside = [ln for ln in lines if ln.get("rect") and _inside(ln["rect"], r)]
        # 261205-51: 축 눈금이 있으면 도표, 글 든 상자가 떨어져 여럿이면 도식(흐름도) — 아래 글 상자 걸러내기(글 면적·긴 줄·글자 수)를
        #   건너뛴다(눈금 줄·범례 줄이 '긴 줄', 이름표·상자 글 합이 150자를 넘었다). 본문 줄이 둘 이상이거나 그림·표 제목(`caption_at`)이
        #   든 묶음(제목 상자까지 두른 틀 — 여러 그림·쪽 옆 탭)은 아니다
        boxes = _text_boxes(drawings, words, r)
        ticks = axis_ticks(words, r, segs)
        # 261205-52(문서 인식 SOT §5.2 ③ '두 판정의 장점'): 글이 든 선 묶음은 축 눈금·그림 제목(안·곁 `FIG_CAP_GAP`, 텍스트 창 규칙)·
        #   틀 밖 그림 획(`_has_drawing`) 가운데 하나가 있어야 그림. 셋 다 없는 글 든 묶음은 해설 상자·공식 풀이 상자·장 표지 틀·머리 띠였다
        #   (표본 9권 실측, 변환이 그림으로 넣던 것). 그림 획을 안 보면 '< … >' 제목의 선 그림·이름표 붙은 곡선 그림이 빠졌다
        # 그림 제목이 곁에 있으면(텍스트 창 261204-17 규칙 — 제목이 가장 확실한 표지) 선 조각 `FIG_MIN_SHAPES_CAP` 개부터 그림이고,
        #   아래 글 상자 걸러내기(긴 줄·글자 수) 대신 '안 줄의 절반 넘게가 본문 줄이면 아니다' 만 본다(층 단면 그림·명명 도식이 긴 이름표 줄로 빠졌다)
        #   그림 틀 안에 그림 제목 하나만 든 꼴(다시 잡기가 안 된 틀 — 판 (a)(b)(c) 를 두른 그림 틀)도 그 그림의 제목이다
        capped = (_fig_caption(lines, r) if not caps
                  else len(caps) == 1 and _has_drawing(paths, r, inside, tboxes)
                  and any(_tr_caption(str(ln.get("text", ""))) for ln in inside))
        if n < FIG_MIN_PATHS and not capped:
            continue
        if inside and not ticks and not capped and not _has_drawing(paths, r, inside, tboxes):
            continue
        if not ticks and any(_inside(t, r) for t in big):
            continue          # 261205-52: 표를 통째로 두른 틀(쪽 틀·옆 탭과 이어진 무리) — 표는 표로, 그림이 아니다(표본 편람 30여 쪽)
        shape = ((ticks or len(boxes) >= DIAG_BOXES)
                 and not _prose([run for run in _runs(words, r)
                                 if not any(_inside(w[:4], b, 1.0) for w in run for b in boxes)])
                 and not any(caption_at(str(ln.get("text", ""))) for ln in inside))
        chart = shape
        txt = sum(_area(ln["rect"]) for ln in inside)
        if capped and not chart:
            if 2 * sum(1 for ln in inside if _prose_line(str(ln.get("text", "")))) > len(inside):
                continue
        elif not shape and txt >= FIG_MAX_TEXT * a:
            continue
        elif not chart:
            # 테두리·바탕을 친 문단 — 글 줄은 가늘어 면적 비율로는 못 가린다(실제 지침 PDF 에서 본문이 그림으로 들어갔다)
            long_lines = sum(1 for ln in inside if (ln["rect"][2] - ln["rect"][0]) >= FIG_LINE_FRAC * (r[2] - r[0]))
            if long_lines >= FIG_TEXT_LINES:
                continue
            # 261202-2: 글자가 많으면 글 영역 — 2단 시험지는 머리 줄·가운데 세로줄이 본문 전체를 한 선 묶음으로 둘러, 단마다 짧은 줄뿐이면
            #   본문이 그림 한 장이 되었다(그래프 이름표는 몇 글자뿐이다)
            if sum(len(str(ln.get("text", "")).replace(" ", "")) for ln in inside) >= FIG_MAX_CHARS:
                continue
        out.append(_with_labels(r, lines, words if chart else None, tboxes))
    for cb in charts or ():
        out.append(_with_labels(tuple(cb), lines, words, tboxes))
    # 겹치는 영역 — 크기가 비슷하면(`FIG_MERGE_RATIO` 배 안) 합친다(이름표로 넓힌 두 그림 조각이 한 그림), 크게 다르면 작은 쪽을 남긴다
    #   (틀을 두른 큰 묶음이 안의 그림을 덮지 않게, 261205-51·-52)
    keep = []
    for f in sorted(out, key=_area):
        for i, g in enumerate(keep):
            if _inter(f, g) > 0.5 * min(_area(f), _area(g)):
                if _area(f) <= FIG_MERGE_RATIO * _area(g):
                    keep[i] = (min(f[0], g[0]), min(f[1], g[1]), max(f[2], g[2]), max(f[3], g[3]))
                break
        else:
            keep.append(f)
    return sorted(keep, key=lambda f: (f[1], f[0]))


def _prose_line(t) -> bool:
    """그림 안 본문 줄(③-3) — `prose_line` 이되 판 이름 줄('(a) …')·그림 제목 줄은 아니다."""
    from viewer.text_regions import caption_at
    t = t.strip()
    if _SUB_LABEL.match(t) or caption_at(t):
        return False
    return prose_line(t, hangul=False)


def _tr_caption(t) -> bool:
    """그림 제목 줄(텍스트 창 규칙의 그림 라벨)."""
    from viewer import text_regions as _tr
    return _tr.caption_line(t, _tr.CAP_FIG_RE)


import re as _re  # noqa: E402
_SUB_LABEL = _re.compile(r"^[(（]\s*[a-zA-Z0-9가-힣]\s*[)）]")


def _clusters(paths, parea, tboxes) -> list:
    """그려진 개체를 `FIG_GAP` pt 안으로 이은 무리의 사각형(텍스트 창 261204-17 무리 짓기를 공용으로, 문서 인식 SOT §5).
    쪽 넓이의 `FIG_BG_SHARE` 넘는 개체(쪽 틀·바탕), 표를 감싼 개체, 표에 닿은 개체(표의 선)는 빼고 묶는다 — 쪽 틀이 여러 그림을
    한 묶음으로 잇거나 표 틀에 붙은 그래프가 표와 한 묶음이 되지 않게."""
    shapes = []
    for p in paths:
        if p is None:
            continue
        bb = (float(p.x0), float(p.y0), float(p.x1), float(p.y1))
        if bb[2] - bb[0] < 0.5 and bb[3] - bb[1] < 0.5:
            continue
        if _area(bb) >= FIG_BG_SHARE * parea:
            continue
        if any(bb[0] <= t[0] + 2 and bb[1] <= t[1] + 2 and bb[2] >= t[2] - 2 and bb[3] >= t[3] - 2 for t in tboxes):
            continue                    # 표를 감싼 바탕
        if any(min(bb[2], t[2]) - max(bb[0], t[0]) > -2 and min(bb[3], t[3]) - max(bb[1], t[1]) > -2 for t in tboxes):
            continue                    # 표의 선
        shapes.append(bb)
    groups = []          # [사각형]
    for b in sorted(shapes, key=lambda b: (b[1], b[0])):
        for g in groups:
            if min(b[2], g[2]) - max(b[0], g[0]) > -FIG_GAP and min(b[3], g[3]) - max(b[1], g[1]) > -FIG_GAP:
                g[0], g[1], g[2], g[3] = min(g[0], b[0]), min(g[1], b[1]), max(g[2], b[2]), max(g[3], b[3])
                break
        else:
            groups.append(list(b))
    merged = True
    while merged:
        merged = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, c = groups[i], groups[j]
                if min(a[2], c[2]) - max(a[0], c[0]) > -FIG_GAP and min(a[3], c[3]) - max(a[1], c[1]) > -FIG_GAP:
                    a[0], a[1], a[2], a[3] = min(a[0], c[0]), min(a[1], c[1]), max(a[2], c[2]), max(a[3], c[3])
                    del groups[j]
                    merged = True
                    break
            if merged:
                break
    return [tuple(g) for g in groups]


def _frame_like(p, r) -> bool:
    """선 `p` 가 영역 `r` 의 틀(바깥 사각형·변을 따라 길게 그은 가로·세로 선·띠)이다."""
    w, h = float(p.x1 - p.x0), float(p.y1 - p.y0)
    rw, rh = r[2] - r[0], r[3] - r[1]
    if w >= FRAME_LONG * rw and h >= FRAME_LONG * rh:
        return True
    return ((w <= max(FRAME_THIN, 0.05 * rw) and h >= FRAME_LONG * rh)
            or (h <= max(FRAME_THIN, 0.05 * rh) and w >= FRAME_LONG * rw))


def _has_drawing(paths, r, inside, tboxes=()) -> bool:
    """영역 `r` 에 글을 담는 틀·상자 말고 그림 획이 있다(261205-52, 문서 인식 SOT §5) — 틀(`_frame_like`), 영역 변에 닿은 선(모서리·
    제목 탭), 글 줄을 감싼 상자, 표 영역의 선(틀 친 문단 안의 표)을 빼고도 선이 `FIG_MIN_PATHS` 넘게 남고 남은 선이 그림 한 장 크기(`FIG_MIN_PT` 가로·세로)로 퍼져 있으면
    그림(제목이 '< … >' 꼴이거나 없는 선 그림·이름표 붙은 도식). 해설 상자·공식 상자·장 표지 틀·머리 띠는 틀·탭·상자·점선 밑줄뿐이다."""
    boxes = [tuple(ln["rect"]) for ln in inside]
    rest = []
    for p in paths:
        if p is None:
            continue
        q = (float(p.x0), float(p.y0), float(p.x1), float(p.y1))
        if not _inside(q, r) or _frame_like(p, r):
            continue
        if q[0] <= r[0] + 2 or q[1] <= r[1] + 2 or q[2] >= r[2] - 2 or q[3] >= r[3] - 2:
            continue                     # 영역 변에 닿은 선 — 틀 모서리·제목 탭
        if any(_inter(q, b) >= 0.5 * _area(b) for b in boxes if _area(b) > 0):
            continue                     # 글 줄을 감싼 상자·바탕
        if any(_inside(q, t) for t in tboxes):
            continue                     # 표의 선 — 문단과 표를 함께 두른 틀이 그림이 되었다(표본 지침)
        rest.append(q)
    if len(rest) <= FIG_MIN_PATHS:
        return False
    return (max(q[2] for q in rest) - min(q[0] for q in rest) >= FIG_MIN_PT
            and max(q[3] for q in rest) - min(q[1] for q in rest) >= FIG_MIN_PT)


_drawings = page_drawings      # 옛 이름


def _fig_caption(lines, r) -> bool:
    """영역 `r` 안이나 곁(`text_regions.FIG_CAP_GAP`, 좌우 `CAP_SIDE`)에 그림 제목 줄이 있다 — 텍스트 창 그림 판정과 같은 제목 규칙."""
    from viewer import text_regions as _tr
    rows = [ln for ln in lines if ln.get("rect")]
    if any(_inside(tuple(ln["rect"]), r) and _tr.caption_line(str(ln.get("text", "")), _tr.CAP_FIG_RE) for ln in rows):
        return True
    return _tr.caption_near(rows, r, _tr.CAP_FIG_RE, _tr.FIG_CAP_GAP)


def _beside_tables(paths, r, tboxes):
    """선 묶음 `r` 안에서 `tboxes`(제목 줄 사각형 — ② 제목 하나) 에 닿지 않는 선들만의 영역(§5.2 ②, 261205-51 에 표 곁 다시 잡기로
    생겨 261205-52 에 제목 줄 빼기로 쓰임이 바뀜). 없거나 작으면 None."""
    keep = [p for p in paths if p is not None and _inside((p.x0, p.y0, p.x1, p.y1), r)
            and not any(_inter((p.x0 - 1, p.y0 - 1, p.x1 + 1, p.y1 + 1), t) > 0 for t in tboxes)]
    if not keep:
        return None
    # 남은 선들 가운데 서로 닿아 이어진 가장 큰 무리만(쪽 옆 탭·머리 줄 조각이 떨어져 남아 영역을 넓히지 않게)
    boxes = [(p.x0 - 2, p.y0 - 2, p.x1 + 2, p.y1 + 2) for p in keep]
    group = list(range(len(keep)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    n = len(keep) if len(keep) <= GROUP_MAX_PATHS else 0      # 선이 아주 많은 쪽(지도 등)은 묶지 않는다 — 쌍 비교라 느리다
    for i in range(n):
        for j in range(i + 1, n):
            if _inter(boxes[i], boxes[j]) > 0 or (boxes[i][0] <= boxes[j][2] and boxes[j][0] <= boxes[i][2]
                                                  and boxes[i][1] <= boxes[j][3] and boxes[j][1] <= boxes[i][3]):
                group[root(i)] = root(j)
    if n:
        sizes = {}
        for i in range(n):
            sizes[root(i)] = sizes.get(root(i), 0) + 1
        best = max(sizes, key=sizes.get)
        keep = [p for i, p in enumerate(keep) if root(i) == best]
    rr = (min(p.x0 for p in keep), min(p.y0 for p in keep), max(p.x1 for p in keep), max(p.y1 for p in keep))
    return rr if (rr[2] - rr[0]) >= FIG_MIN_PT and (rr[3] - rr[1]) >= FIG_MIN_PT else None


def _text_boxes(drawings, words, r) -> list:
    """선 묶음 `r` 안의 글 든 상자(사각형·닫힌 곡선 — 흐름도 칸) 가운데 다른 상자와 `DIAG_BOX_GAP` pt 넘게 떨어진 것(§1.8 261205-51).
    표 칸은 변을 맞대어 빠지고, 상자 하나(테두리 친 문단)는 셋에 못 미친다."""
    cand = []
    a = _area(r)
    for d in drawings:
        items = d.get("items") or ()
        rects = [tuple(it[1]) for it in items if it[0] == "re"]
        if any(it[0] == "c" for it in items) and d.get("closePath"):
            rects.append(tuple(d["rect"]))
        for q in rects:
            if (q[2] - q[0]) < DIAG_BOX_MIN or (q[3] - q[1]) < DIAG_BOX_MIN or not _inside(q, r) or _area(q) >= 0.5 * a:
                continue
            if any(_inside(w[:4], q, 1.0) for w in words):
                cand.append(q)
    out = []
    for q in cand:
        grown = (q[0] - DIAG_BOX_GAP, q[1] - DIAG_BOX_GAP, q[2] + DIAG_BOX_GAP, q[3] + DIAG_BOX_GAP)
        if not any(o is not q and o != q and _inter(grown, o) > 0 for o in cand):
            out.append(q)
    return out


def _words(page) -> list:
    """쪽 낱말 `(x0, y0, x1, y1, 글)` — 축 눈금 판정(`axis_ticks`)이 쓴다. 못 읽으면 빈 목록."""
    try:
        return [(w[0], w[1], w[2], w[3], str(w[4])) for w in page.get_text("words")]
    except Exception:
        return []


def _num(t: str):
    """숫자만인 낱말의 값(천 단위 쉼표·끝 % 허용) — 아니면 None."""
    import re
    s = str(t).strip()
    if not re.fullmatch(r"[-+−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|[-+−]?\d+(?:\.\d+)?%?", s):
        return None
    try:
        return float(s.rstrip("%").replace(",", "").replace("−", "-"))
    except ValueError:
        return None


def _even_run(seq, split=None) -> bool:
    """`[(자리, 값, 낱말)]`(자리 차례) 에 `CHART_TICKS` 개 이상이 같은 간격·같은 값 차이로 이어지는 토막이 있다.
    `split(앞 낱말, 뒤 낱말)` 이 참이면(사이에 칸 선) 토막을 끊는다."""
    run = 1
    for i in range(1, len(seq)):
        if split is not None and split(seq[i - 1][2], seq[i][2]):
            run = 1
            continue
        if run >= 2:
            dp0, dp1 = seq[i - 1][0] - seq[i - 2][0], seq[i][0] - seq[i - 1][0]
            dv0, dv1 = seq[i - 1][1] - seq[i - 2][1], seq[i][1] - seq[i - 1][1]
            same = (dp0 > 0.5 and abs(dp1 - dp0) <= CHART_TICK_TOL * dp0
                    and dv0 != 0 and abs(dv1 - dv0) <= 1e-6 * max(1.0, abs(dv0)))
            run = run + 1 if same else 2
        else:
            run = 2
        if run >= CHART_TICKS:
            return True
    return False


def _segments(page):
    """쪽의 곧은 선 조각 — (세로 [(x, y0, y1)], 가로 [(y, x0, x1)]). 사각형은 네 변으로. 못 읽으면 빈 목록."""
    vs, hs = [], []
    try:
        drawings = _drawings(page)
    except Exception:
        return vs, hs

    def add(x0, y0, x1, y1):
        if abs(x1 - x0) <= 1.0:
            vs.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
        elif abs(y1 - y0) <= 1.0:
            hs.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
    for d in drawings:
        for it in d.get("items") or ():
            if it[0] == "l":
                add(it[1].x, it[1].y, it[2].x, it[2].y)
            elif it[0] == "re":
                q = it[1]
                if q.width <= 2.0:                     # 가는 사각형 = 선
                    add((q.x0 + q.x1) / 2, q.y0, (q.x0 + q.x1) / 2, q.y1)
                elif q.height <= 2.0:
                    add(q.x0, (q.y0 + q.y1) / 2, q.x1, (q.y0 + q.y1) / 2)
                else:
                    add(q.x0, q.y0, q.x0, q.y1); add(q.x1, q.y0, q.x1, q.y1)
                    add(q.x0, q.y0, q.x1, q.y0); add(q.x0, q.y1, q.x1, q.y1)
    return vs, hs


def axis_ticks(words, r, segs=None) -> bool:
    """영역 `r`(곁 `CHART_NEAR` pt 포함)에 축 눈금이 있다(§1.8 261205-51) — 숫자만인 낱말 `CHART_TICKS` 개 이상이
    세로축(오른쪽 끝 맞춤, 바로 오른쪽에 글 없음 — 번호 붙은 줄과 가른다) 또는 가로축(가운데 높이 맞춤)으로 같은 간격·같은 값 차이.
    `segs`(`_segments`)를 주면 ① 숫자마다 눈금 표시·격자선이 닿아야 한다(세로축은 그 높이에서 숫자 오른쪽 `CHART_MARK_GAP` pt 안에서
    시작하는 가로선, 가로축은 그 가운데에서 숫자 위 `CHART_MARK_GAP` pt 안에서 끝나는 세로선 — 행 선 없는 수치 표의 0.10 0.20 … 열은 없다)
    ② 이웃 숫자 사이를 가로지르는 칸 선(가로 숫자 사이의 세로선·세로 숫자 사이의 가로선)이 토막을 끊는다 — 수치 표의 같은 간격 숫자 행
    (등급 표 -10 -16 -22 …)은 칸마다 선이 있고, 도표 눈금 사이에는 없다(격자선은 눈금 높이에 놓인다)."""
    box = (r[0] - CHART_NEAR, r[1] - CHART_NEAR, r[2] + CHART_NEAR, r[3] + CHART_NEAR)
    near = [w for w in words if _inside(w[:4], box, 0.0)]
    nums = [(w, _num(w[4])) for w in near]
    nums = [(w, v) for w, v in nums if v is not None]
    if len(nums) < CHART_TICKS:
        return False
    vs, hs = segs if segs is not None else ([], [])

    def v_cut(a, b):                             # 가로로 이웃한 두 숫자 사이를 세로선이 지난다
        yc = (a[1] + a[3] + b[1] + b[3]) / 4
        return any(a[2] - 0.5 <= x <= b[0] + 0.5 and y0 <= yc <= y1 for x, y0, y1 in vs)

    def h_cut(a, b):                             # 세로로 이웃한 두 숫자 사이를 가로선이 지난다
        xc = (a[0] + a[2] + b[0] + b[2]) / 4
        return any(a[3] - 0.5 <= y <= b[1] + 0.5 and x0 <= xc <= x1 for y, x0, x1 in hs)

    def lone(w):                                 # 세로축 눈금 — 같은 줄 바로 오른쪽에 낱말이 없다
        yc = (w[1] + w[3]) / 2
        return not any(o is not w and o[1] <= yc <= o[3] and 0 <= o[0] - w[2] <= CHART_TICK_GAP for o in near)

    def h_mark(w):                               # 세로축 눈금 — 그 높이에서 숫자 바로 오른쪽부터 가로 눈금 표시·격자선이 나간다
        if segs is None:
            return True
        yc = (w[1] + w[3]) / 2
        return any(abs(y - yc) <= CHART_ALIGN and w[2] - 1.0 <= x0 <= w[2] + CHART_MARK_GAP for y, x0, _x1 in hs)

    def v_mark(w):                               # 가로축 눈금 — 그 가운데에서 숫자 바로 위까지 세로 눈금 표시·격자선이 내려온다
        if segs is None:
            return True
        xc = (w[0] + w[2]) / 2
        return any(abs(x - xc) <= CHART_ALIGN and w[1] - CHART_MARK_GAP <= y1 <= w[1] + 1.0 for x, _y0, y1 in vs)
    for w, _v in nums:
        col = sorted((((o[1] + o[3]) / 2, v, o) for o, v in nums if abs(o[2] - w[2]) <= CHART_ALIGN and lone(o) and h_mark(o)),
                     key=lambda t: t[0])
        if len(col) >= CHART_TICKS and _even_run(col, h_cut):
            return True
        yc = (w[1] + w[3]) / 2
        row = sorted((((o[0] + o[2]) / 2, v, o) for o, v in nums if abs((o[1] + o[3]) / 2 - yc) <= CHART_ALIGN and v_mark(o)),
                     key=lambda t: t[0])
        if len(row) >= CHART_TICKS and _even_run(row, v_cut):
            return True
    return False


def _runs(words, r) -> list:
    """영역 `r` 안 낱말을 이어진 덩어리로 — 같은 줄(가운데 높이 `CHART_ALIGN` 안)에서 낱말 사이가 `CHART_RUN_GAP` × 글자 높이를
    넘으면 끊는다. 도표 이름표(항목 이름·범례)는 한 줄에 놓여도 틈이 벌어져 따로, 본문 문장은 한 덩어리다(텍스트 창 줄은 이름표를 한 줄로 잇기도 한다)."""
    ws = sorted((w for w in words if _inside(w[:4], r, 1.0)), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines = []
    for w in ws:
        yc = (w[1] + w[3]) / 2
        if lines and abs(lines[-1][0] - yc) <= CHART_ALIGN:
            lines[-1][1].append(w)
        else:
            lines.append([yc, [w]])
    out = []
    for _yc, ln in lines:
        ln.sort(key=lambda w: w[0])
        run = [ln[0]]
        for a, b in zip(ln, ln[1:]):
            if b[0] - a[2] > CHART_RUN_GAP * max(1.0, a[3] - a[1]):
                out.append(run)
                run = []
            run.append(b)
        out.append(run)
    return out


def _prose(runs) -> bool:
    """본문이 들었다 — 본문 줄(`prose_line`)인 덩어리가 `CHART_PROSE_LINES` 줄 이상(긴 축 제목 한 줄은 본문이 아니다)."""
    return sum(1 for run in runs if prose_line(" ".join(w[4] for w in run), hangul=False)) >= CHART_PROSE_LINES


def chart_table(page, bbox, rows) -> bool:
    """표로 잡힌 영역이 실은 도표다(§1.8 261205-51) — 축 눈금이 있고, 칠한 도형(막대·범례 칸)이 `CHART_FILLS` 개 이상이며,
    칸의 `CHART_EMPTY` 이상이 비었다(격자선·막대 테두리가 칸을 만든다). 진짜 표는 칸 대부분에 글이 있다."""
    cells = [c for row in (rows or []) for c in (row or [])]
    if not cells:
        return False
    empty = sum(1 for c in cells if c is None or not str(c).strip())
    if empty < CHART_EMPTY * len(cells):
        return False
    b = tuple(bbox)
    try:
        fills = sum(1 for p in _drawings(page)
                    if p.get("fill") is not None and p.get("rect") is not None
                    and _inside(tuple(p["rect"]), b) and p["rect"].width > 1 and p["rect"].height > 1
                    and p["rect"].width * p["rect"].height < 0.25 * _area(b))
    except Exception:
        return False
    return fills >= CHART_FILLS and axis_ticks(_words(page), b, _segments(page))


def _with_labels(r, lines, words=None, tables=()):
    """선 그림 곁의 짧은 이름표(눈금·축 글 — 선 묶음 밖에 놓인다)까지 그림 영역을 넓힌다(§1.8 '도표는 한 장', 261205-49).
    그림·표 제목 꼴(`caption_at`)은 글로 둔다(§1.7 캡션). 도표(축 눈금 — `words` 를 준다, 261205-51)는 축 제목·범례·항목 이름까지 —
    줄의 낱말 덩어리(`_runs`)마다 `CHART_LABEL_CHARS` 자 이하이면. 표(`tables`) 영역에 걸친 줄은 이름표가 아니다(칸 글)."""
    from viewer.text_regions import caption_at
    r = tuple(r)
    for _round in range(4):
        grown = r
        for ln in lines:
            lr = ln.get("rect")
            text = str(ln.get("text", ""))
            if not lr or _inside(lr, grown) or caption_at(text) or any(_inter(tuple(lr), t) > 0 for t in tables):
                continue
            if words is None:
                if len(text.replace(" ", "")) > FIG_LABEL_CHARS:
                    continue
            else:
                runs = _runs(words, lr)
                if not runs or max(len("".join(w[4] for w in run)) for run in runs) > CHART_LABEL_CHARS:
                    continue
            dx = max(grown[0] - lr[2], lr[0] - grown[2], 0.0)
            dy = max(grown[1] - lr[3], lr[1] - grown[3], 0.0)
            if dx <= FIG_LABEL_GAP and dy <= FIG_LABEL_GAP:
                grown = (min(grown[0], lr[0]), min(grown[1], lr[1]), max(grown[2], lr[2]), max(grown[3], lr[3]))
        if grown == r:
            break
        r = grown
    return r


