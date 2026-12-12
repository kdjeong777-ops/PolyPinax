# -*- coding: utf-8 -*-
"""한글 HWPX 쓰기 (형식 변환 SOT §1, 261014-14) — python-hwpx(Apache-2.0, 고정 판 의존성 §4.2).

- 줄잇기(261113-3·261211-45): 원본 모양 배치 쓰기 + 텍스트 창이 이은 문장 줄만 한 문단으로(줄을 꺾는다). 쪽은 이어 흐르고
  새 장에서만 새 구역, 쪽을 넘어간 문장은 앞 문단에, 표·그림은 그 자리 문단에 붙들고, 머리말은 장마다 홀·짝(§1.11).
- 원본 모양(배치 쓰기): 쪽마다 구역 하나(쪽 크기 = PDF 쪽). 원본 줄마다 문단 — 왼쪽 여백·위 간격·글자 크기·굵기·
  자간을 원본에 맞춘다. 그림·표는 쪽 기준 원본 자리에 자리차지·어울림(§1.11).
단위는 HWPUNIT(1 pt = 100).
"""
from __future__ import annotations

import os
from pathlib import Path

from viewer.i18n import tr
from viewer.convert import layout
from viewer.convert import page_step, step_text  # 진행 창 글(형식 변환 SOT §5, 261026-2)

HWPUNIT_PER_PT = 100
LINE_PCT = 100             # 모양 그대로의 줄 간격(%) — 줄 높이 = 글자 크기 × LINE_PCT / 100
SPACING_MIN, SPACING_MAX = -50, 50      # 한글 자간 범위(%)
HWP_WIDTH_K = 1.055        # 한글이 그리는 너비 ÷ 같은 글꼴 파일로 잰 너비(실측 261014-15: 바탕 영문 1.060·한글 1.047, 맑은 고딕 1.057·1.042)
COL_UNIT = 32768           # 단마다 다른 너비의 단 정의(colSz) — 글 영역 너비를 이만큼으로 친 몫(261203-2 한글 대조)
ANCHOR_PT = 1.0           # 띄운 그림·표를 붙든 문단(쪽의 첫 문단)의 글자 크기 — 줄 높이를 거의 차지하지 않게


def _u(pt: float) -> int:
    return max(1, int(round(pt * HWPUNIT_PER_PT)))


def _u0(pt: float) -> int:
    return max(0, int(round(pt * HWPUNIT_PER_PT)))


def _pic(doc, val, sec=None, **kw):
    """그림 블록 → python-hwpx 그림. jpg·png 가 아니면 PNG 로."""
    data, fmt = val["data"], val["fmt"]
    if fmt not in ("png", "jpg"):
        data, fmt = _to_png(data), "png"
        if data is None:
            return None
    x0, y0, x1, y1 = val["rect"]
    return data, fmt, (x1 - x0), (y1 - y0)


class _Spill:
    """HWPX 그림 바이트를 python-hwpx 밖에 둔다(형식 변환 SOT §1.6 '메모리'·§4.2, 261204-5).

    python-hwpx 6.6 은 그림을 패키지에 쥐고 저장 때 전체 zip 을 메모리에서 만들어 검증한다 — 최대 메모리가 그림 총량의 약 4 배였다.
    `add` 는 문서에 같은 형식의 1×1 자리표 그림만 넣고 진짜 바이트는 임시 폴더 파일에 쓴다. 같은 바이트는 BinData 하나를 함께 쓴다.
    `fill` 은 저장한 HWPX 를 다시 쓰며 `BinData/` 항목을 파일에서 흘려 넣는다(항목 차례·압축 방식 그대로)."""

    _TINY = {}

    def __init__(self):
        self.dir = None
        self.files = {}          # BinData 경로 → 임시 파일
        self.by_hash = {}        # (sha1, 형식) → 그림 id

    @classmethod
    def _tiny(cls, fmt: str) -> bytes:
        if fmt not in cls._TINY:
            import fitz
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 1, 1), False)
            pix.clear_with(255)
            cls._TINY[fmt] = pix.tobytes("jpg" if fmt == "jpg" else "png")
        return cls._TINY[fmt]

    def add(self, doc, data: bytes, fmt: str) -> str:
        import hashlib
        import tempfile
        from hwpx._document.media import add_image      # 그림을 문서에 넣는 python-hwpx 6.6 의 기본 함수
        key = (hashlib.sha1(data).hexdigest(), fmt)
        if key in self.by_hash:
            return self.by_hash[key]
        item = add_image(doc, self._tiny(fmt), fmt)
        if self.dir is None:
            self.dir = tempfile.mkdtemp(prefix="polypdf_hwpx_")
        path = os.path.join(self.dir, "%d.%s" % (len(self.files), fmt))
        with open(path, "wb") as f:
            f.write(data)
        self.files[str(item.href)] = path
        self.by_hash[key] = str(item)
        return str(item)

    def fill(self, saved: str, dst: str) -> None:
        """`saved`(자리표 그림이 든 HWPX) → `dst`(진짜 그림) — 한 항목씩 흘려 쓴다."""
        import shutil
        import zipfile
        with zipfile.ZipFile(saved) as zi, zipfile.ZipFile(dst, "w") as zo:
            for info in zi.infolist():
                ni = zipfile.ZipInfo(info.filename, info.date_time)
                ni.compress_type = info.compress_type
                ni.external_attr = info.external_attr
                ni.create_system = info.create_system
                src = self.files.get(info.filename)
                big = (os.path.getsize(src) if src else info.file_size) > 0x7FFF0000
                with (open(src, "rb") if src else zi.open(info)) as r, zo.open(ni, "w", force_zip64=big) as w:
                    shutil.copyfileobj(r, w, 1 << 20)

    def close(self) -> None:
        if self.dir:
            import shutil
            shutil.rmtree(self.dir, ignore_errors=True)
            self.dir = None


def _to_png(data: bytes):
    """jpg·png 가 아닌 그림(jpx·jbig2 …)은 PNG 로 — 한글이 받는 형식으로."""
    try:
        import fitz
        return fitz.Pixmap(data).tobytes("png")
    except Exception:
        return None


def _sync_manifest(doc) -> int:
    """저장 직전 — 패키지 manifest 의 그림 항목(`BinData/`)을 문서 개체의 manifest 에 채운다(형식 변환 SOT §4.2, 261112-17).

    python-hwpx 6.6.0 은 구역을 더한 문서를 저장할 때 문서 개체가 처음 잡은 manifest 로 `content.hpf` 를 덮어쓴다 —
    그 사이 패키지가 새로 읽은 manifest 에만 적힌 그림(첫 그림 뒤 모두)이 빠지고, 한글은 등록 안 된 그림을 빼고 연다.
    더한 항목 수."""
    try:
        root = doc._root
        mine = root._manifest
        ns = "http://www.idpf.org/2007/opf/"
        man_el = mine.find(f"{{{ns}}}manifest")
        if man_el is None:
            return 0
        have = {e.get("id") for e in man_el.findall(f"{{{ns}}}item")}
        added = 0
        for it in doc._package._manifest_items():
            iid, href = str(it.get("id", "")).strip(), str(it.get("href", "")).strip()
            if not iid or iid in have or not href.startswith("BinData/"):
                continue
            man_el.append(man_el.makeelement(f"{{{ns}}}item", {k: str(v) for k, v in it.items()}))
            have.add(iid)
            added += 1
        if added:
            root._manifest_dirty = True
        return added
    except Exception:                                  # 라이브러리 내부가 바뀌면 — 아래 저장은 그대로(검사가 잡는다)
        return 0


def _fill_table(t, rows) -> None:
    for ri, r in enumerate(rows):
        for ci, c in enumerate(r):
            if c:
                t.set_cell_text(ri, ci, str(c))


# ---- 편집 가능 = 모양 그대로 + 이은 문단(형식 변환 SOT §1, 261113-3) --------------------------------
def write_hwpx_edit(ps, pages, dst: Path, tick) -> None:
    """모양 그대로 배치 쓰기에서 텍스트 창이 이은 문장 줄만 한 문단으로(줄을 꺾는다). 쪽·그림·표·머리말은 모양 그대로와 같다."""
    write_hwpx_shape(ps, pages, dst, tick, join=True)


def _hf_content_at(lines, left: float, right: float) -> list:
    """모양 그대로 — 그 쪽의 머리말·꼬리말 글 그대로(쪽 번호도 원본 글), 맞춤은 그 쪽 글 영역 기준."""
    out = []
    for ln in lines:
        text, align, _ind = layout.compose(ln, float(ln.get("pw") or right), left, right, spaces=True)
        face = layout.SERIF_FACE if ln["serif"] else layout.SANS_FACE
        if text.strip():
            out.append({"align": align, "children": [{"type": "run", "text": text, "size": round(ln["size"] * 2) / 2,
                                                       "bold": bool(ln["bold"]), "font": face}]})
    return out


def put_edge_plan(doc, sec, plan, w: float, left: float, right: float) -> None:
    """머리말·꼬리말 틀(`layout.edge_plan` — 홀·짝이 다르면 `ODD`·`EVEN`, 같으면 `BOTH`)을 구역 `sec` 에(§1.1·§1.11).
    쪽 번호뿐인 줄은 한글 '쪽 번호 매기기'(구역의 첫 문단에), 시작 번호 = 그 구역 첫 쪽의 인쇄 번호. 글 섞인 줄의 번호 자리(`p.12`)는
    그 자리에 쪽 번호 필드(`hp:autoNum numType="PAGE"`, 261211-45 — 종전엔 뺐다). `left`·`right` = 글 영역 왼쪽·오른쪽 끝(pt).
    문서 번역(§2.6.2)과 줄잇기가 같이 쓴다."""
    head_p = sec.paragraphs[0]
    done_num = False
    for where in ("head", "foot"):
        for kind, lines in plan[where].items():
            nums = [ln for ln in lines if len(ln["pieces"]) == 1 and layout.number_only(ln["pieces"][0][2], layout.NUM_TOKEN) is not None]
            if nums and not done_num:
                ln = nums[0]
                _t, align, _i = layout.compose(dict(ln, pw=w), w, left, right)
                _page_num_ctrl(head_p, ("TOP_" if where == "head" else "BOTTOM_") + align,
                               layout.number_only(ln["pieces"][0][2], layout.NUM_TOKEN))
                done_num = True
            rest = [dict(ln, pw=w, pieces=[(a, b, t.replace(layout.NUM_TOKEN, _NUM_MARK)) for a, b, t in ln["pieces"]])
                    for ln in lines if ln not in nums]
            content = _hf_content_at(rest, left, right)
            if content:
                hf = (doc.page.set_header if where == "head" else doc.page.set_footer)(content=content, page_type=kind, section=sec)
                _num_fields(getattr(hf, "element", None))
    start = plan.get("start")
    if start and int(start) > 1:
        try:
            doc.page.restart_page_number(head_p, number=int(start))
        except Exception:
            pass


_NUM_MARK = "\ue0ff"           # 머리말 글 안 쪽 번호 자리(쓴 뒤 `_num_fields` 가 필드로 바꾼다)


def _num_fields(root) -> int:
    """머리말·꼬리말 글의 `_NUM_MARK` → 한글 쪽 번호 필드(`hp:ctrl/hp:autoNum numType="PAGE"` — 한글 문서를 옮긴 꼴 그대로). 바꾼 수."""
    if root is None:
        return 0
    n = 0
    for t in list(root.iter(_HP + "t")):
        if _NUM_MARK not in (t.text or ""):
            continue
        bits = t.text.split(_NUM_MARK)
        t.text = bits[0]
        host = t.getparent()
        at = list(host).index(t)
        for bit in bits[1:]:
            ctrl = host.makeelement(_HP + "ctrl", {})
            an = ctrl.makeelement(_HP + "autoNum", {"num": "1", "numType": "PAGE"})
            an.append(an.makeelement(_HP + "autoNumFormat", {"type": "DIGIT", "userChar": "", "prefixChar": "",
                                                             "suffixChar": "", "supscript": "0"}))
            ctrl.append(an)
            nt = host.makeelement(_HP + "t", {})
            nt.text = bit
            host.insert(at + 1, ctrl)
            host.insert(at + 2, nt)
            at += 2
            n += 1
    return n


def _norm(t: str) -> str:
    return "".join(str(t).split())


_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
EQ_MARGIN = 56            # 수식 바깥 여백(HWPUNIT) — 한글 2022 가 넣는 값


def _equation_el(parent, e, n: int):
    """한글 수식 개체 `hp:equation` — 한글 2022 가 만든 꼴 그대로(형식 변환 SOT §1.4, 261202-2). 글자처럼(treatAsChar) 줄 안에 놓인다."""
    x0, y0, x1, y1 = e.rect
    w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
    base_pct = int(max(0, min(100, round((e.base - y0) / h * 100))))
    eq = parent.makeelement(_HP + "equation", {
        "id": str(1700000000 + n), "zOrder": str(n), "numberingType": "EQUATION", "textWrap": "TOP_AND_BOTTOM",
        "textFlow": "BOTH_SIDES", "lock": "0", "dropcapstyle": "None", "version": "Equation Version 60",
        "baseLine": str(base_pct), "textColor": "#000000", "baseUnit": str(_u(e.size)), "lineMode": "CHAR",
        "font": "HancomEQN"})
    eq.append(eq.makeelement(_HP + "sz", {"width": str(_u(w)), "widthRelTo": "ABSOLUTE", "height": str(_u(h)),
                                          "heightRelTo": "ABSOLUTE", "protect": "0"}))
    eq.append(eq.makeelement(_HP + "pos", {
        "treatAsChar": "1", "affectLSpacing": "0", "flowWithText": "1", "allowOverlap": "0", "holdAnchorAndSO": "0",
        "vertRelTo": "PARA", "horzRelTo": "PARA", "vertAlign": "TOP", "horzAlign": "LEFT", "vertOffset": "0",
        "horzOffset": "0"}))
    eq.append(eq.makeelement(_HP + "outMargin", {"left": str(EQ_MARGIN), "right": str(EQ_MARGIN), "top": "0", "bottom": "0"}))
    cm = eq.makeelement(_HP + "shapeComment", {})
    # 개체 설명(한글의 '개체 설명' 칸) — 앱이 만드는 결과물 글이라 만드는 때의 화면 언어(다국어 SOT §8, 261202-2 고침)
    cm.text = tr("수식입니다.")
    eq.append(cm)
    sc = eq.makeelement(_HP + "script", {})
    sc.text = e.hwp()
    eq.append(sc)
    return eq


def _put_math(doc, eqs) -> int:
    """저장 직전 — 모든 구역(본문·표 칸·머리말·꼬리말)의 `hp:t` 에서 수식 표지를 한글 수식 개체로(§1.4). 넣은 수 ."""
    if not eqs:
        return 0
    from viewer.convert import math_eq
    n = 0
    for sec in doc.sections:
        root = sec.element
        hit = False
        for t in list(root.iter(_HP + "t")):
            if len(t) or not math_eq.TOKEN_RE.search(t.text or ""):
                continue
            run = t.getparent()
            at = run.index(t)
            pieces = math_eq.split_tokens(t.text or "")
            new = []
            for text, num in pieces:
                if num is None:
                    te = t.makeelement(_HP + "t", {})
                    te.text = text
                    new.append(te)
                    continue
                e = eqs.get(num)
                if e is None:
                    continue
                n += 1
                new.append(_equation_el(run, e, n))
            run.remove(t)
            for k, el in enumerate(new):
                run.insert(at + k, el)
            hit = True
        if hit:
            try:
                sec.mark_dirty()
            except Exception:
                pass
    return n


def _plain(text: str, width: float, eqs) -> tuple:
    """자간을 잴 글·너비 — 수식 표지는 빼고 그 수식 너비도 뺀다(수식 개체는 제 너비로 놓인다, §1.4)."""
    if not eqs or "@" not in (text or ""):
        return text, width
    from viewer.convert import math_eq
    out, w = [], float(width)
    for t, num in math_eq.split_tokens(text):
        if num is None:
            out.append(t)
        elif num in eqs:
            w -= (eqs[num].rect[2] - eqs[num].rect[0]) + 2 * EQ_MARGIN / HWPUNIT_PER_PT
    return "".join(out), max(1.0, w)


def _page_num_ctrl(paragraph, pos: str, side: str, char_pr="0") -> None:
    """한글 '쪽 번호 매기기'(`hp:pageNum`)를 문단에 넣는다 — 그 쪽부터 뒤 쪽까지 `pos` 자리에 번호를 그린다(§1.1)."""
    p = paragraph.element if hasattr(paragraph, "element") else paragraph
    run = p.makeelement(_HP + "run", {"charPrIDRef": str(char_pr)})   # 번호 글자 모양 = 원본 번호 줄
    ctrl = run.makeelement(_HP + "ctrl", {})
    ctrl.append(ctrl.makeelement(_HP + "pageNum", {"pos": pos, "formatType": "DIGIT", "sideChar": side}))
    run.append(ctrl)
    p.append(run)


# ---- 모양 그대로(배치 쓰기) ---------------------------------------------------
class _Styles:
    """문단·글자 속성 id 를 만들고 되쓴다(같은 값이면 같은 id)."""

    def __init__(self, doc):
        self.doc = doc
        self.hdr = doc.parts.headers[0]
        # 바탕 문단 속성: 왼쪽 맞춤, 줄 간격 LINE_PCT, 격자 맞춤 끔, 줄 나눔 BREAK(261211-42 §1.9 ③ — 종전 SQUEEZE = 한글 '한 줄로 입력'.
        # 줄은 자간으로 원본 너비에 맞추고, 그래도 넘치면 한글이 꺾는다). next=1 은 기본 서식과 똑같아져 그것을 고쳐 버리지 않게 하는 표시(0.01 pt)
        self.base = self.hdr.ensure_paragraph_format(
            alignment="LEFT", line_spacing_percent=LINE_PCT,
            margins={"intent": 0, "left": 0, "right": 0, "prev": 0, "next": 1})
        el = self._para_el(self.base)
        if el is not None:
            el.set("snapToGrid", "0")
            for e in el.iter():
                if e.tag.endswith("}breakSetting"):
                    e.set("lineWrap", "BREAK")
                    e.set("widowOrphan", "0")
        self._base_el = el
        self.sizes = None              # 261211-42 §1.9 ④ 크기 맞춤(`layout.SizeMap`)
        self._bstyles, self._bcount = {}, {}     # ⑤ 본문 스타일 무리 → 스타일 id·글자 수
        self._hcount = {}              # ⑤ 제목 깊이 → {무리: 글자 수}
        self._cstyles = {}             # ⑤ 표 캡션·그림 캡션 스타일 id
        self._tstyle = None            # ⑤ 표 내용 스타일 id
        self._parent = self.hdr._para_properties_element(create=True)
        self._next = 1 + max((int(e.get("id")) for e in self._parent if str(e.get("id", "")).isdigit()), default=0)
        self._seen = len(self._parent)
        self._para = {}
        self._run = {}

    def _para_el(self, pid):
        for e in self.hdr.element.iter():
            if e.tag.endswith("}paraPr") and e.get("id") == str(pid):
                return e
        return None

    def cell_para(self) -> str:
        """표 칸 문단 — 줄 간격은 본문과 같고(`LINE_PCT`), 칸 너비에서 **줄을 꺾는다**(261014-30 — 261211-42 부터 본문도 BREAK 라 SQUEEZE 는 쓰지 않는다)."""
        return self.para(0, 0, wrap=True)

    def para(self, left_pt: float, prev_pt: float, wrap: bool = False, *, right_pt: float = 0.0, intent_pt: float = 0.0,
             line_pct: int = LINE_PCT, align: str = "LEFT") -> str:
        """문단 서식 id. 이은 문단(편집 가능, 261113-3)은 `wrap`·오른쪽 여백·첫 줄 들여쓰기(음수 = 내어쓰기)·줄 간격(%)도."""
        key = (_u0(left_pt) // 50 * 50, _u0(prev_pt) // 10 * 10, bool(wrap),
               _u0(right_pt) // 50 * 50, int(round(intent_pt * HWPUNIT_PER_PT)) // 50 * 50, int(line_pct), str(align))
        if key not in self._para:
            # 바탕을 복제해 직접 붙인다 — python-hwpx 의 `ensure_paragraph_format` 은 만들 때마다 있는 것 전부와
            # 구조를 비교해(같은 것 되쓰기) 줄이 많은 문서에서 O(n²)이다(실측 10쪽 4.3초). 같은 값은 위 사전이 되쓴다.
            from copy import deepcopy
            el = deepcopy(self._base_el)
            self.hdr._apply_paragraph_margins(el, {"left": key[0], "prev": key[1], "right": key[3], "intent": key[4]})
            if key[5] != LINE_PCT:
                for e in el.iter():
                    if e.tag.endswith("}lineSpacing"):
                        e.set("value", str(key[5]))
            if wrap:
                for e in el.iter():
                    if e.tag.endswith("}breakSetting"):
                        e.set("lineWrap", "BREAK")
            if key[6] != "LEFT":                     # 캡션 가운데(§1.7)
                for e in el.iter():
                    if e.tag.endswith("}align"):
                        e.set("horizontal", key[6])
            # 번호는 그때마다 '지금 가장 큰 번호 + 1' — 사이에 python-hwpx 가 머리말·꼬리말 문단 서식을 더하면
            # 미리 잡아 둔 번호와 겹친다(261014-15 한글 대조: 본문 줄이 머리말 서식(오른쪽·160%)을 받았다)
            if len(self._parent) != self._seen:
                self._next = max(self._next, 1 + max((int(e.get("id")) for e in self._parent
                                                      if str(e.get("id", "")).isdigit()), default=0))
            pid = str(self._next)
            self._next += 1
            self._seen = len(self._parent) + 1
            el.set("id", pid)
            self._parent.append(el)
            self._para[key] = pid
        return self._para[key]

    def finish(self) -> None:
        self.hdr._update_item_count(self._parent, self._base_el.tag)
        par = self._styles_parent()
        if par is not None:
            by_id = {e.get("id"): e for e in par}
            order = sorted(self._bstyles, key=lambda k: -self._bcount.get(k, 0))     # ⑤ 글자 수 많은 차례로 `본문`·`본문 2`…
            for n, k in enumerate(order, 1):
                e = by_id.get(self._bstyles[k])
                if e is not None:
                    e.set("name", tr("본문") if n == 1 else tr("본문 {n}").format(n=n))
                    e.set("engName", "Body" if n == 1 else "Body %d" % n)
            for lv, cnt in self._hcount.items():                 # 제목 n 스타일에 그 깊이 제목 줄의 가장 흔한 모양
                k = max(cnt.items(), key=lambda kv: kv[1])[0]
                sid = heading_style(self.doc, lv)
                if sid is not None and by_id.get(sid) is not None:
                    by_id[sid].set("charPrIDRef", str(self.run(k[1], 0, k[2], k[0], k[3])))
        self.hdr.mark_dirty()

    def snap(self, size: float) -> float:
        """§1.9 ④ 크기 맞춤 — 문서에서 흔한 크기와 0.3 pt 안이면 그 크기(반올림 0.5 pt)."""
        return self.sizes(size) if self.sizes is not None and size > ANCHOR_PT else round(float(size) * 2) / 2

    def run(self, size: float, spacing: int, bold: bool, serif: bool, color: int = 0) -> str:
        key = (self.snap(size), int(spacing), bool(bold), bool(serif), int(color or 0))
        if key not in self._run:
            self._run[key] = self.doc.styles.ensure_run(
                size=key[0], letter_spacing=key[1], bold=key[2], color=layout.hex_color(key[4]),   # §1.9 ⑥ 원본 색
                font=layout.SERIF_FACE if key[3] else layout.SANS_FACE)
        return self._run[key]

    # ---- §1.9 ⑤ 스타일 — 실제 모양을 든 문서 스타일, 문단은 styleIDRef 로 ----
    def _styles_parent(self):
        for e in self.hdr.element.iter():
            if e.tag.endswith("}styles"):
                return e
        return None

    def new_style(self, name: str, eng: str, char_pr, para_pr=None, like: str = "0") -> str | None:
        """스타일 하나를 더한다(`like` 스타일을 복제 — 문단 모양은 `para_pr`, 없으면 그 스타일 것). id."""
        from copy import deepcopy
        par = self._styles_parent()
        if par is None:
            return None
        base = next((e for e in par if e.get("id") == str(like)), None)
        if base is None:
            base = next(iter(par), None)
        if base is None:
            return None
        el = deepcopy(base)
        sid = str(1 + max((int(e.get("id")) for e in par if str(e.get("id", "")).isdigit()), default=0))
        el.set("id", sid)
        el.set("name", name)
        el.set("engName", eng)
        el.set("charPrIDRef", str(char_pr))
        if para_pr is not None:
            el.set("paraPrIDRef", str(para_pr))
        el.set("nextStyleIDRef", sid)
        par.append(el)
        par.set("itemCnt", str(len(par)))
        self.hdr.mark_dirty()
        return sid

    def _key(self, size, bold, serif, color):
        return (bool(serif), self.snap(size), bool(bold), int(color or 0))

    def body_style(self, size, bold, serif, color, nchar: int) -> str | None:
        """본문 스타일 — 글꼴 갈래·크기·굵기·색 무리마다 하나(이름은 끝에 글자 수 차례로 `본문`·`본문 2`…)."""
        key = self._key(size, bold, serif, color)
        sid = self._bstyles.get(key)
        if sid is None:
            sid = self.new_style(tr("본문"), "Body %d" % (len(self._bstyles) + 1),
                                 self.run(key[1], 0, key[2], key[0], key[3]), self.base)
            self._bstyles[key] = sid
        self._bcount[key] = self._bcount.get(key, 0) + int(nchar)
        return sid

    def note_heading(self, lv: int, size, bold, serif, color, nchar: int) -> None:
        d = self._hcount.setdefault(int(lv), {})
        k = self._key(size, bold, serif, color)
        d[k] = d.get(k, 0) + int(nchar)

    def caption_style(self, kind: str, char_pr) -> str | None:
        """표 캡션·그림 캡션 스타일(§1.9 ⑤ — §1.7 의 '캡션' 을 둘로). 글자 모양은 처음 쓴 캡션의 것."""
        k = "table" if kind == "table" else "image"
        if k not in self._cstyles:
            cap = style_id(self.doc, "Caption") or "0"
            self._cstyles[k] = self.new_style(tr("표 캡션") if k == "table" else tr("그림 캡션"),
                                              "Table Caption" if k == "table" else "Figure Caption", char_pr, like=cap)
        return self._cstyles[k]

    def table_style(self, char_pr, para_pr) -> str | None:
        if self._tstyle is None:
            self._tstyle = self.new_style(tr("표 내용"), "Table Text", char_pr, para_pr)
        return self._tstyle


def _edge_zone_lines(blocks, heads, foots, pw, ph) -> list:
    """머리말·꼬리말 자리 안에 남은 본문 줄을 그 머리말·꼬리말로 옮긴다(같은 높이면 같은 줄의 조각으로).
    261014-30 표본 시험: 꼬리말의 쪽 번호(`i`)만 꼬리말로 잡히고 같은 줄의 문서 이름은 본문으로 남아, 본문 영역 아래라 한글이
    새 쪽으로 넘겼다(10쪽 → 11쪽). 머리말·꼬리말을 찾는 규칙은 텍스트 창 SOT §3.5.2 그대로 두고, 쪽 배치에서만 받는다."""
    zones = []
    if heads:
        zones.append((heads, "head", -1e9, max(e["rect"][3] for e in heads) + 1))
    if foots:
        zones.append((foots, "foot", min(e["rect"][1] for e in foots) - 1, 1e9))
    if not zones:
        return blocks
    keep = []
    for b in blocks:
        r = b.get("rect")
        moved = False
        if b["kind"] == "line" and r:
            for group, where, lo, hi in zones:
                if (where == "foot" and r[1] >= lo) or (where == "head" and r[3] <= hi):
                    piece = (r[0], r[2], b["text"])
                    mate = next((e for e in group if min(e["rect"][3], r[3]) - max(e["rect"][1], r[1]) > 0), None)
                    if mate is not None:
                        mate["pieces"] = sorted(list(mate["pieces"]) + [piece], key=lambda q: q[0])
                        er = mate["rect"]
                        mate["rect"] = (min(er[0], r[0]), min(er[1], r[1]), max(er[2], r[2]), max(er[3], r[3]))
                    else:
                        group.append({"where": where, "rect": tuple(r), "pieces": [piece], "text": b["text"],
                                      "size": b["size"], "bold": b["bold"], "serif": b["serif"], "pw": pw, "ph": ph})
                    moved = True
                    break
        if not moved:
            keep.append(b)
    return keep


BODY_SAFETY_PT = 2.0       # 본문 영역 아래 끝에서 남기는 여유(pt)
CELL_PAD_PT = 1.0         # 모양 그대로 표 칸 안 여백(좌우) — 기본(1.8 mm)이면 칸이 넓어지고 줄이 더 꺾여 표가 길어졌다


def _shape_cells(t, char_pr, para_pr=None, style=None) -> None:
    """모양 그대로 표 — 칸 글을 원본 크기로, 줄 간격을 본문과 같게(`LINE_PCT`, 기본 문단 서식은 160%), 칸 여백을 작게
    (261014-30 표본 시험: 큰 표가 원본보다 길어져 쪽을 넘었다)."""
    pad = _u0(CELL_PAD_PT)
    seen = set()
    for ri in range(t.row_count):
        for ci in range(t.column_count):
            try:
                cell = t.cell(ri, ci)
            except Exception:
                continue
            if cell.element in seen:                       # 합친 칸은 한 번만(요소 자체로 — lxml 프록시의 id 는 다시 쓰일 수 있다)
                continue
            seen.add(cell.element)
            try:
                cell.set_margins(left=pad, right=pad, top=0, bottom=0)
            except Exception:
                pass
            for p in cell.paragraphs:
                if para_pr is not None:
                    p.element.set("paraPrIDRef", str(para_pr))
                if style is not None:
                    p.element.set("styleIDRef", str(style))
                for r in p.element:
                    if r.tag.endswith("}run"):
                        r.set("charPrIDRef", str(char_pr))


def _master_bg(doc, sec, head, bgs, cache, char_pr, ps, spill) -> None:
    """배경 그림(§1.6) → **바탕쪽**(글 뒤, 종이 기준 원본 자리). 같은 배경 모음을 쓰는 구역은 바탕쪽 하나를 함께 참조한다.
    그림 개체는 본문 문단에서 만들어(그림 번호를 python-hwpx 가 매기게) 바탕쪽 문단으로 옮긴다.
    바이트는 바탕쪽을 새로 만들 때만 꺼내고(`layout.bg_image`, 261204-4) 문서 밖에 둔다(`_Spill`, 261204-5)."""
    key = tuple(b["key"] for b in bgs)
    if key not in cache:
        mid = doc.parts.add_master_page(text="", page_type="BOTH")
        mp = next(m for m in doc.parts.master_pages if m.element.get("id") == mid)
        run = next((e for e in mp.element.iter() if str(e.tag).endswith("}run")), None)
        if run is None:
            return
        for b in bgs:
            img = layout.bg_image(ps, b)
            got = _pic(doc, {"data": img[0], "fmt": img[1], "rect": b["rect"]}) if img else None
            if got is None:
                continue
            data, fmt, bw, bh = got
            obj = head.add_picture(spill.add(doc, data, fmt), width=_u(bw), height=_u(bh), treat_as_char=False,
                                   text_wrap="BEHIND_TEXT", char_pr_id_ref=char_pr)
            el = obj.element
            host = el.getparent()
            host.remove(el)
            if host is not None and len(host) == 0 and host.getparent() is not None:
                host.getparent().remove(host)
            _float(el, b["rect"][0], b["rect"][1], wrap="BEHIND_TEXT")
            run.append(el)
        mp.mark_dirty()
        cache[key] = mid
    sec.properties.add_master_page_reference(cache[key])


def _float(el, x_pt: float, y_pt: float, wrap: str = "IN_FRONT_OF_TEXT", rel: str = "PAPER") -> None:
    """그림·표를 띄운다. `rel="PAPER"` = 쪽(종이) 기준 자리(원본 모양), `"PARA"` = 붙든 문단 기준(줄잇기 — 세로는 문단에서 `y_pt`,
    가로는 단 왼쪽에서 `x_pt`, 글과 함께 흐른다). `wrap` = 글 피하기 — 자리차지 `TOP_AND_BOTTOM`·어울림 `SQUARE`
    (§1.11, 261211-45 — 종전 글 앞으로 `IN_FRONT_OF_TEXT` 라 글을 고치면 겹쳤다), 배경은 `BEHIND_TEXT`."""
    el.set("textWrap", wrap)
    if wrap == "SQUARE":
        el.set("textFlow", "BOTH_SIDES")
    para = rel == "PARA"
    for e in el:
        if e.tag.endswith("}pos"):
            e.set("treatAsChar", "0")
            e.set("affectLSpacing", "0")
            e.set("flowWithText", "1" if para else "0")
            e.set("allowOverlap", "1" if wrap in ("IN_FRONT_OF_TEXT", "BEHIND_TEXT") else "0")
            e.set("vertRelTo", "PARA" if para else "PAPER")
            e.set("horzRelTo", "COLUMN" if para else "PAPER")
            e.set("vertAlign", "TOP")
            e.set("horzAlign", "LEFT")
            e.set("vertOffset", str(_u0(y_pt)))
            e.set("horzOffset", str(_u0(x_pt)))
            break


def _spacing(text: str, width: float, size: float, serif: bool) -> int:
    """원본 줄 너비에 맞춘 자간(%). 한글의 자간은 **그 줄 제 너비의 %** 로 든다(자간 −10 → 너비 0.90배, 영문·한글 같음)
    — (원본 너비 ÷ 한글이 그릴 너비 − 1) × 100. 한글이 그릴 너비 = 그 글꼴로 잰 너비 × `HWP_WIDTH_K`. 못 재면 0."""
    m = layout.measure(text, size, serif)
    if m is None or len(text) < 2 or width <= 0 or m <= 0:
        return 0
    sp = (width / (m * HWP_WIDTH_K) - 1.0) * 100.0
    return int(max(SPACING_MIN, min(SPACING_MAX, round(sp))))


def _joined_para(text, grp, size_pt, serif, eqs=None):
    """이은 문단 하나의 자리·크기 계획(형식 변환 SOT §1 'HWPX 편집 가능'·§1.2 쪽 맞춤, 261113-3).
    반환 (왼쪽 x, 첫 줄 들여쓰기, 오른쪽 끝 x, 첫 줄 가운데 y, 계획)."""
    first, rest = grp[0]["rect"], [b["rect"] for b in grp[1:]]
    rest_x = min(r[0] for r in rest)
    x0 = min(first[0], rest_x)
    intent = first[0] - rest_x                    # 양수 = 들여쓰기, 음수 = 내어쓰기(첫 줄이 왼쪽)
    x1 = max(b["rect"][2] for b in grp)
    cys = [(b["rect"][1] + b["rect"][3]) / 2 for b in grp]
    gaps = sorted(b - a for a, b in zip(cys, cys[1:]) if b > a)
    pitch = gaps[len(gaps) // 2] if gaps else size_pt * 1.2
    plain, _w = _plain(text, 0.0, eqs)
    m = layout.measure_fit(plain, size_pt, serif)
    width = (m * HWP_WIDTH_K) if m else 0.0
    if eqs and plain != text:                    # 수식 개체 너비(§1.4)
        from viewer.convert import math_eq
        width += sum((eqs[k].rect[2] - eqs[k].rect[0]) + 2 * EQ_MARGIN / HWPUNIT_PER_PT
                     for _t, k in math_eq.split_tokens(text) if k in eqs)
    plan = layout.fit_plan(width, len(grp), max(1.0, x1 - x0), size_pt, pitch, indent=intent)
    return x0, intent, x1, cys[0], plan


def _flows(line_blocks, regs) -> list:
    """줄 → 쓰는 차례 `[(구역 번호, 구역, [단마다 줄 목록])]`(§1.5). 구역이 없으면 쪽 하나·단 하나(종전과 같다)."""
    if not regs:
        return [(-1, None, [line_blocks])]
    out = []
    for si, g in enumerate(regs):
        if g.get("head"):                         # 머리 상자 — 흐름이 아니라 테두리 숨긴 1칸 표로(`_head_box`, §1.5)
            continue
        n = max(1, len(g.get("cols") or []))
        cols = [[b for b in line_blocks if b.get("sect") == si and (b.get("col") or 0) == ci] for ci in range(n)]
        if any(cols):
            out.append((si, g, cols))
    rest = [b for b in line_blocks if b.get("sect") is None or b.get("sect") < 0]
    if rest:
        out.append((-1, None, [rest]))
    return out


def _no_border_fill(doc) -> str:
    """선이 모두 `NONE` 인 테두리·채우기 id — 머리 상자(테두리 숨긴 1칸 표, §1.5)."""
    styles = getattr(doc, "styles", None)
    fn = getattr(styles, "ensure_border_fill", None) or doc.parts.ensure_border_fill
    return str(fn(active_borders=[]))


def _head_box(doc, st, anchor, anchor_run, lines, joins, eqs, x0, x1, bf, rel="PAPER", x_base=0.0) -> None:
    """머리 상자(§1.5, 261204-21) — 원본의 테두리 숨긴 전폭 1칸 표: 테두리 없는 1×1 표(칸 여백 0, 너비 = 글 영역 폭)를
    원본 자리에 띄우고(다른 표와 같이 쪽 기준·글 앞) 칸 안에 그 줄들을 본문 흐름과 같은 길로(위 간격·왼쪽 여백은 칸 기준)."""
    y0 = min(b["rect"][1] for b in lines) - 1.0
    y1 = max(b["rect"][3] for b in lines) + 1.0
    t = anchor.add_table(1, 1, width=_u(x1 - x0), height=_u(y1 - y0), border_fill_id_ref=bf, char_pr_id_ref=anchor_run)
    cell = t.cell(0, 0)
    try:
        cell.set_margins(left=0, right=0, top=0, bottom=0)
    except Exception:
        pass
    first = cell.paragraphs[0].element if cell.paragraphs else None
    added = []

    def _add(text, pid, cid):
        p = cell.add_paragraph(text, para_pr_id_ref=pid, char_pr_id_ref=cid)
        added.append(p)
        return p
    _write_flow(doc, None, st, lines, joins, eqs, y0, 1e9, x0, x1, _add)
    if added and first is not None and first.getparent() is not None:      # 칸의 빈 첫 문단
        first.getparent().remove(first)
    if rel == "PARA":                                # 줄잇기 — 붙든 문단 기준·자리차지(§1.11)
        _float(t.element, x0 - x_base, 0.0, wrap="TOP_AND_BOTTOM", rel="PARA")
    else:
        _float(t.element, x0, y0, wrap="TOP_AND_BOTTOM")
    try:
        t.mark_dirty()
    except Exception:
        pass


def _col_def(doc, sec, para, spans, lines) -> None:
    """단 정의(§1.5) — 단마다 너비·간격 = 원본 단 자리(`spans`, pt), 단 사이 원본 세로선이 있으면 단 구분선.
    `para` 가 None 이면 구역(secPr) 자신의 단 정의를 고친다."""
    n = len(spans)
    kw = {"col_type": "NEWSPAPER", "layout": "LEFT"}
    if n > 1:
        # 단마다 다른 너비(sameSz=0)의 colSz 는 HWPUNIT 이 아니라 **글 영역 너비에 대한 몫(합 COL_UNIT)** 이다 —
        #   pt × 100 으로 넣었더니 한글이 오른쪽 단을 쪽 밖(x 809)에 놓았다(261203-2 한글 대조)
        total = max(1.0, spans[-1][1] - spans[0][0])
        widths = []
        for k, (a, b) in enumerate(spans):
            gap = (spans[k + 1][0] - b) if k + 1 < n else 0.0
            widths.append((int(round((b - a) / total * COL_UNIT)), int(round(max(0.0, gap) / total * COL_UNIT))))
        widths[-1] = (COL_UNIT - sum(a + g for a, g in widths[:-1]), 0)       # 반올림 몫을 끝 단에
        kw.update(same_size=False, column_widths=widths)
        if any(lines):
            kw["separator_type"] = "SOLID"
    else:
        kw.update(same_size=True, same_gap=0)
    if para is None:
        doc.page.set_columns(n, section=sec, **kw)
    else:
        doc.page.set_columns(n, paragraph=para, **kw)


# ---- 캡션·제목 스타일 (형식 변환 SOT §1.7) ------------------------------------
def style_id(doc, eng: str):
    """머리 문서의 스타일 id — 영문 이름(`Outline 1`·`Caption`)으로 찾는다(한글 이름은 판마다 같지만 영문이 확실하다)."""
    for h in doc.parts.headers:
        for e in h.element.iter():
            if e.tag.endswith("}style") and e.get("engName") == eng:
                return e.get("id")
    return None


def heading_style(doc, level: int):
    from viewer.convert.structure import HWPX_HEADING_MAX
    return style_id(doc, "Outline %d" % min(int(level), HWPX_HEADING_MAX))


def _mark_heading(st, text, p, lines=None) -> None:
    """문단 스타일 — 제목 줄(책갈피, 없으면 번호 — §1.9)이면 '개요 n', 아니면 그 줄 모양의 본문 스타일(§1.9 ⑤).
    문단·글자 모양은 원본 맞춤 그대로라 개요 번호는 붙지 않는다. `lines` = 그 문단의 줄 블록(모양을 읽는다)."""
    if p is None:
        return
    heads = getattr(st, "heads", None)
    q = (lines or [{}])[0]
    size, bold, serif, color = float(q.get("size") or 10.0), bool(q.get("bold")), bool(q.get("serif", True)), int(q.get("color", 0) or 0)
    lv = heads.level(st.pg, text, size=st.snap(size), bold=bold, title=q.get("style") == "title") if heads is not None else None
    sid = heading_style(st.doc, lv) if lv else None
    if sid is not None:
        st.note_heading(lv, size, bold, serif, color, len(str(text)))
    elif lines:
        sid = st.body_style(size, bold, serif, color, len(str(text)))
    # 제목이 아니면 본문 스타일(없으면 '바탕글' 0) — python-hwpx `add_paragraph` 는 앞 문단의 스타일을 물려받는다(제목 뒤 본문이 '개요'가 되었다)
    (p.element if hasattr(p, "element") else p).set("styleIDRef", str(sid) if sid is not None else "0")


def cap_num_type(owner, cap):
    """한글 자동 번호 종류 — 개체 종류와 같을 때만(`TABLE`·`PICTURE`), 다르면 None(번호를 글로). 한글은 캡션 번호를 **개체 종류**로 센다 —
    그림으로 넣은 표(§1.8)의 캡션에 `TABLE` 자동 번호를 두니 그림 차례(3)가 찍혔다(한글 2022 대조, 261205-49)."""
    want = "TABLE" if cap["kind"] == "table" else "PICTURE"
    own = "TABLE" if str(owner.tag).endswith("}tbl") else "PICTURE"
    return want if want == own else None


def caption_el(doc, owner, side: str, width_pt: float, gap_pt: float, cap: dict, value, note: str, restart: bool,
               para_pr, char_pr, tail: str = "", style=None):
    """그림·표 개체(`owner` 요소)에 한글 캡션(`hp:caption`) — 문단 하나: 앞 글 · 자동 번호 · 덧붙임 + 뒤 글.
    번호가 없으면(`value` None) 글 그대로. `restart` 면 개체를 든 런 바로 앞에 '새 번호로 시작'(`hp:newNum`) — 캡션 안에 두면
    한글이 **다음** 캡션부터 적용했다(한글 2022 대조: `Table 2.1` 이 2.2 로). 개체 종류와 캡션 종류가 다르면(`cap_num_type` None) 번호를 글로.
    넣은 `hp:caption` 요소."""
    num_type = cap_num_type(owner, cap)

    def el(parent, tag, **at):
        e = parent.makeelement(_HP + tag, {k: str(v) for k, v in at.items()})
        parent.append(e)
        return e
    capel = owner.makeelement(_HP + "caption", {"side": side, "fullSz": "0", "width": str(_u(width_pt)),
                                                "gap": str(_u0(gap_pt)), "lastWidth": str(_u(width_pt))})
    sub = el(capel, "subList", id="", textDirection="HORIZONTAL", lineWrap="BREAK", vertAlign="TOP",
             linkListIDRef=0, linkListNextIDRef=0, textWidth=0, textHeight=0, hasTextRef=0, hasNumRef=0)
    p = el(sub, "p", id="0", paraPrIDRef=para_pr, styleIDRef=style or style_id(doc, "Caption") or "0",
           pageBreak=0, columnBreak=0, merged=0)

    def text_run(t):
        if t:
            r = el(p, "run", charPrIDRef=char_pr)
            el(r, "t").text = t
    if value is None:
        text_run(cap["before"] + cap["after"] + tail)
    elif num_type is None:
        text_run(cap["before"] + str(int(value)) + note + cap["after"] + tail)
    else:
        text_run(cap["before"])
        holder = owner.getparent()                     # 개체를 든 런
        if restart and holder is not None:
            nr = holder.makeelement(_HP + "run", {"charPrIDRef": holder.get("charPrIDRef", "0")})
            el(el(nr, "ctrl"), "newNum", num=int(value), numType=num_type)
            holder.addprevious(nr)
        r = el(p, "run", charPrIDRef=char_pr)
        an = el(el(r, "ctrl"), "autoNum", num=int(value), numType=num_type)
        el(an, "autoNumFormat", type="DIGIT", userChar="", prefixChar="", suffixChar="", supscript=0)
        text_run(note + cap["after"] + tail)
    at = None
    for k, c in enumerate(owner):
        if c.tag.endswith("}outMargin"):
            at = k + 1
    if at is None:
        owner.append(capel)
    else:
        owner.insert(at, capel)
    return capel


def _caption_style(st, info, obj_rect):
    """캡션 문단·글자 모양 — 글자 크기·굵기·바탕/돋움 = 원본 제목 줄, 가운데 맞춤이면 가운데(줄 가운데가 개체 가운데와 가까움)."""
    b = info["lines"][0]
    cx = (b["rect"][0] + b["rect"][2]) / 2.0
    ox = (obj_rect[0] + obj_rect[2]) / 2.0
    centered = abs(cx - ox) <= max(6.0, 0.05 * (obj_rect[2] - obj_rect[0])) and b["rect"][0] > obj_rect[0] + 3
    return (st.para(0, 0, wrap=True, align="CENTER" if centered else "LEFT"),
            st.run(float(b.get("size") or 10.0), 0, bool(b.get("bold")), bool(b.get("serif", True)), b.get("color", 0)))


def _recolor(p, grp, char_of) -> None:
    """§1.9 ⑥ — 이은 문단 안에서 색이 다른 줄은 그 글만 그 색 런으로 나눈다(문단 런은 첫 줄 색). 런이 글 하나만 들었을 때만."""
    from copy import deepcopy
    if p is None or len({int(q.get("color", 0) or 0) for q in grp}) < 2:
        return
    el = p.element if hasattr(p, "element") else p
    run = next((r for r in el if r.tag.endswith("}run") and len(r) == 1 and r[0].tag.endswith("}t")), None)
    if run is None:
        return
    full = run[0].text or ""
    pieces, pos = [], 0
    for q in grp:                                   # 줄 글을 차례로 찾아 [시작, 색]
        t = str(q.get("text", "")).strip()
        i = full.find(t, pos) if t else -1
        if i < 0:
            continue
        c = int(q.get("color", 0) or 0)
        if not pieces or pieces[-1][1] != c:
            pieces.append([i if pieces else 0, c])
        pos = i + len(t)
    if len(pieces) < 2:
        return
    at = list(el).index(run)
    el.remove(run)
    for k, (i, c) in enumerate(pieces):
        j = pieces[k + 1][0] if k + 1 < len(pieces) else len(full)
        r = deepcopy(run)
        r.set("charPrIDRef", str(char_of(c)))
        r[0].text = full[i:j]
        el.insert(at + k, r)


def _make_table(st, holder, b, anchor_run):
    """진짜 표(§1 — 열 너비·행 높이·합친 칸·칸 글 크기를 원본에)를 `holder` 문단에 만든다."""
    rows = b["rows"]
    x0, y0, x1, y1 = b["rect"]
    t = holder.add_table(len(rows), max(len(r) for r in rows), width=_u(x1 - x0), height=_u(y1 - y0),
                         char_pr_id_ref=anchor_run)
    _fill_table(t, rows)
    if b.get("cols") and len(b["cols"]) == t.column_count:
        try:
            t.set_column_widths([_u(c) for c in b["cols"]])      # 원본 열 너비(261014-30)
        except Exception:
            pass
    if b.get("heights") and len(b["heights"]) == t.row_count:   # 원본 행 높이(261014-30) — 한글이 내용만큼 늘린다
        for ri, rh in enumerate(b["heights"]):
            for ci in range(t.column_count):
                try:
                    t.cell(ri, ci).set_size(height=_u(rh))
                except Exception:
                    pass
    for ri, c0, c1 in layout.h_spans(rows):             # 합친 칸(261014-30)
        try:
            t.merge_cells(ri, c0, ri, c1)
        except Exception:
            pass
    trun, tpara = st.run(float(b.get("size") or layout.TABLE_PT_DEFAULT), 0, False, True), st.cell_para()
    _shape_cells(t, trun, tpara, st.table_style(trun, tpara))       # §1.9 ⑤ '표 내용' 스타일
    return t


def _obj_span(b, cap_of) -> tuple:
    """개체(+캡션)의 위끝·아래끝."""
    y0, y1 = b["rect"][1], b["rect"][3]
    info = cap_of.get(id(b))
    if info:
        y0 = min(y0, min(q["rect"][1] for q in info["lines"]))
        y1 = max(y1, max(q["rect"][3] for q in info["lines"]))
    return y0, y1


def _flow_obj(doc, st, b, cap_of, cap_num, cap_cnt, spill, anchor_run, body_w):
    """줄잇기의 표·그림(§1.11) → `(위끝, 가운데 x, 쓰기(cur, add, x_base) → cur)` — 그 자리에 작은 문단을 넣어 붙들고, 문단 기준으로 띄운다.
    본문 폭의 `FULL_WIDTH_SHARE` 이상이면 자리차지(아래 줄은 개체 밑에서), 아니면 어울림(옆에 글이 흐른다). 쪽을 덮는 그림은 글 뒤."""
    y0, y1 = _obj_span(b, cap_of)
    x0, x1 = b["rect"][0], b["rect"][2]

    def write(cur, add, x_base):
        prev = max(0.0, y0 - cur)
        p = add("", st.para(0, prev), anchor_run)
        p.element.set("styleIDRef", "0")         # add_paragraph 는 앞 문단 스타일(제목)을 물려받는다 — 붙든 문단은 바탕글
        keep = st.last
        if b["kind"] == "image":
            got = _pic(doc, b)
            if got is None:
                return max(cur, y0)
            data, fmt, bw, bh = got
            wrap = "BEHIND_TEXT" if b.get("behind") else layout.wrap_of(bw, body_w)
            el = p.add_picture(spill.add(doc, data, fmt), width=_u(bw), height=_u(bh), treat_as_char=False,
                               text_wrap=wrap, char_pr_id_ref=anchor_run).element
        else:
            t = _make_table(st, p, b, anchor_run)
            wrap = layout.wrap_of(x1 - x0, body_w)
            el = t.element
        yc = _put_cap(doc, st, el, b, cap_of, cap_num, cap_cnt)
        _float(el, max(0.0, x0 - x_base), max(0.0, b["rect"][1] - yc) if yc < b["rect"][1] else 0.0, wrap=wrap, rel="PARA")
        st.last = keep
        base = max(cur, y0) + ANCHOR_PT * LINE_PCT / 100.0
        return max(base, y1) if wrap == "TOP_AND_BOTTOM" else base
    return y0, (x0 + x1) / 2, write


def _flow_box(doc, st, box, joins, eqs, x0, x1, bf, anchor_run):
    """줄잇기의 머리 상자(§1.5·§1.11) — 그 자리 문단에 붙든 자리차지 1칸 표."""
    y0 = min(b["rect"][1] for b in box) - 1.0
    y1 = max(b["rect"][3] for b in box) + 1.0

    def write(cur, add, x_base):
        p = add("", st.para(0, max(0.0, y0 - cur)), anchor_run)
        p.element.set("styleIDRef", "0")
        keep = st.last
        _head_box(doc, st, p, anchor_run, box, joins, eqs, x0, x1, bf, rel="PARA", x_base=x_base)
        st.last = keep
        return max(max(cur, y0) + ANCHOR_PT * LINE_PCT / 100.0, y1)
    return y0, (x0 + x1) / 2, write


def _objs_for(objs, region, spans, ci, x_base, last) -> list:
    """이 흐름(구역·단)에 끼울 개체 — 구역의 세로 범위 안이고 그 단 가로 범위에 가운데가 든 것. 마지막 흐름은 남은 것 모두.
    고른 것은 `objs` 에서 뺀다."""
    out = []
    for o in list(objs):
        y, cx, _fn = o
        inside = region is None or (region.get("y0", -1e9) - 1 <= y <= region.get("y1", 1e9) + 1)
        sx0, sx1 = spans[min(ci, len(spans) - 1)]
        in_col = len(spans) == 1 or sx0 - 1 <= cx <= sx1 + 1
        if (inside and in_col) or last:
            out.append(o)
            objs.remove(o)
    return out


def _carrier(st, info):
    """쪽을 넘어간 문장(§1.11) — 이 쪽 첫 문단 글이 판정한 다음 쪽 첫 줄이면 앞 쪽 마지막 문단에 이어 붙인다.
    앞 문단이 한 줄(줄 안 꺾음)이었으면 꺾는 문단으로 바꾼다. 붙인 글의 모양 = 그 줄."""
    ta, joined, tb = info

    def carry(text, grp, _top, _bottom):
        last = st.last
        if last is None or _norm(text) != _norm(tb) or not joined.startswith(ta.rstrip()):
            return False
        p, ptext, pargs, wrapped = last
        if _norm(ptext)[-len(_norm(ta)):] != _norm(ta):
            return False
        add_text = joined[len(ta.rstrip()):]
        q = grp[0]
        el = p.element if hasattr(p, "element") else p
        if not wrapped:
            el.set("paraPrIDRef", str(st.para(pargs[0], pargs[1], wrap=True, right_pt=pargs[2], intent_pt=pargs[3],
                                                 line_pct=pargs[4])))
        p.add_run(add_text, char_pr_id_ref=st.run(float(q.get("size") or 10.0), 0, bool(q.get("bold")),
                                                  bool(q.get("serif", True)), int(q.get("color", 0) or 0)))
        st.last = (p, ptext + add_text, pargs, True)
        return True
    return carry


def _write_flow(doc, sec, st, lines, joins, eqs, cur, body_bottom, x_base, x_end, add, objs=None, carry=None) -> float:
    """한 흐름(쪽, 또는 다단 구역의 단 하나)의 줄을 문단으로 — 왼쪽 여백은 `x_base`(그 단 왼쪽 끝) 기준,
    위 간격은 `cur`(그 흐름에서 지금까지 쓴 높이)부터. 이은 문단(줄잇기)은 이 흐름 안의 줄만 잇는다. 쓴 뒤의 `cur` 를 돌려준다.
    줄잇기(§1.11, 261211-45): `objs` = `[(위끝, 쓰기(cur) → cur)]`(위끝 차례) — 그 자리의 줄 앞에 표·그림을 붙든 문단으로 끼운다.
    `carry(글, 줄들, 위끝, 아래끝)` = 앞 쪽에서 넘어온 문장이면 앞 문단에 이어 붙이고 True — 이 흐름의 첫 문단에만 묻는다."""
    objs = list(objs or [])
    asked = [carry is None]

    def _objs_before(y, cur):
        while objs and objs[0][0] <= y:
            cur = objs.pop(0)[1](cur)
            asked[0] = True                     # 개체가 먼저 오면 앞 문장에 잇지 않는다
        return cur

    def _carried(text, grp, top, bottom):
        if asked[0]:
            return False
        asked[0] = True
        return bool(carry(text, grp, top, bottom))
    all_bands = layout.bands(lines)
    first_of, skip = {}, set()
    if joins:                    # 편집 가능 — 텍스트 창이 이은 줄 묶음 중 줄마다 홀로 선 것(옆 줄과 나란하지 않은 것)만
        band_of = {id(q): k for k, bd in enumerate(all_bands) for q in bd}
        for jtext, grp in joins:
            ks = sorted(band_of.get(id(q), -1) for q in grp)
            if ks[0] < 0 or any(len(all_bands[k]) != 1 for k in ks) or ks != list(range(ks[0], ks[0] + len(ks))):
                continue
            first_of[ks[0]] = (jtext, grp)
            skip.update(ks[1:])
    for k_band, band in enumerate(all_bands):
        if k_band in skip:
            continue
        if k_band in first_of:
            jtext, grp = first_of[k_band]
            _t, _x, _w, size, bold, serif = layout.band_text(grp)
            jx0, intent, jx1, cy0, plan = _joined_para(jtext, grp, size, serif, eqs)
            fsize = size * plan["scale"]
            # 줄 간격 하한 = 글자 크기(LINE_PCT) — 그보다 좁으면 줄이 겹친다(§1.3, 261116-30 — 종전 하한 50 %)
            pitch = max(plan["pitch"] * 1.0, fsize * LINE_PCT / 100.0)
            rows = max(1, int(plan["rows"]))
            top = min(cy0 - pitch / 2, body_bottom - pitch * rows)
            cur = _objs_before(top + pitch / 2, cur)
            if _carried(jtext, grp, top, top + pitch * rows):
                cur = max(cur, top) + pitch * rows
                continue
            prev = max(0.0, top - cur)
            cur = max(cur, top) + pitch * rows
            lpct = max(LINE_PCT, int(round(pitch / max(1.0, fsize) * 100)))
            spacing = int(max(SPACING_MIN, min(0, round(plan["shrink"] * 100))))
            # 왼쪽 여백 = 줄들의 가장 왼쪽. 들여쓰기(양수)면 첫 줄이 더 들어가고, 내어쓰기(음수)면 둘째 줄부터 |intent| 들어간다
            pargs = (max(0.0, jx0 - x_base), prev, max(0.0, x_end - jx1 - 0.5), intent, lpct)
            jp = add(jtext, st.para(pargs[0], prev, wrap=True, right_pt=pargs[2], intent_pt=intent, line_pct=lpct),
                     st.run(fsize, spacing, bold, serif, grp[0].get("color", 0)))
            st.last = (jp, jtext, pargs, True)
            _recolor(jp, grp, lambda c: st.run(fsize, spacing, bold, serif, c))
            _mark_heading(st, jtext, jp, grp)
            continue
        text, x0, width, size, bold, serif = layout.band_text(band)
        lh = size * LINE_PCT / 100.0
        cy = sum((q["rect"][1] + q["rect"][3]) / 2 for q in band) / len(band)
        top = cy - lh / 2
        # 본문 영역 아래 끝을 넘지 않게 — 꼬리말 바로 위 줄이 반올림·첫 문단 높이로 1~2 pt 넘쳐 쪽이 늘었다(261014-30 표본 시험)
        top = min(top, body_bottom - lh)
        cur = _objs_before(cy, cur)
        if _carried(text, band, top, top + lh):
            cur = max(cur, top) + lh
            continue
        prev = max(0.0, top - cur)
        cur = max(cur, top) + lh
        ptext, pwidth = _plain(text, width, eqs)          # 수식 표지·너비는 빼고 잰다(§1.4)
        p1 = add(text, st.para(max(0.0, x0 - x_base), prev),
                 st.run(size, _spacing(ptext, pwidth, st.snap(size), serif), bold, serif, band[0].get("color", 0)))
        st.last = (p1, text, (max(0.0, x0 - x_base), prev, max(0.0, x_end - x0 - width - 0.5), 0.0, LINE_PCT), False)
        _mark_heading(st, text, p1, band)
    for _y, fn in objs:                         # 줄보다 아래의 개체
        cur = fn(cur)
    return cur


def write_hwpx_shape(ps, pages, dst: Path, tick, join: bool = False) -> None:
    """그림 바이트는 문서 밖(`_Spill`)에 두고 자리표 그림으로 저장한 뒤, 진짜 그림을 흘려 넣어 `dst` 를 쓴다(§1.6 '메모리', 261204-5)."""
    spill = _Spill()
    part = str(dst) + ".part.hwpx"          # python-hwpx 는 확장자로 형식을 고른다
    try:
        _write_hwpx_shape(ps, pages, part, tick, join, spill)
        spill.fill(part, str(dst))
    finally:
        spill.close()
        try:
            os.remove(part)
        except OSError:
            pass


def _put_cap(doc, st, owner, b, cap_of, cap_num, cap_cnt) -> float:
    """개체 `b` 에 붙일 캡션이 있으면 넣고, 개체를 띄울 세로 자리를 돌려준다 — 위 캡션이면 제목 줄 자리(캡션 + 개체가 원본 제목 ~ 개체 아래끝)."""
    info = cap_of.get(id(b))
    y = b["rect"][1]
    if not info:
        return y
    cap = info["cap"]
    value, note = cap_num.take(cap)
    nt = cap_num_type(owner, cap)
    restart = value is not None and nt is not None and cap_cnt.restart(nt, value)
    tail = "".join(" " + str(q.get("text", "")).strip() for q in info["lines"][1:])
    pid, cid = _caption_style(st, info, b["rect"])
    caption_el(doc, owner, info["side"], b["rect"][2] - b["rect"][0], info["gap"], cap, value, note, restart, pid, cid, tail,
               style=st.caption_style(cap.get("kind"), cid))          # §1.9 ⑤ 표 캡션·그림 캡션
    if info["side"] == "TOP":
        y = min(y, min(q["rect"][1] for q in info["lines"]))
    return y


def _write_hwpx_shape(ps, pages, dst, tick, join, spill) -> None:
    from hwpx import HwpxDocument
    doc = HwpxDocument.new()
    st = _Styles(doc)
    eqs = getattr(ps, "math", None)                  # 수식 표지(§1.4) — 같은 사전(그림 쪽 수식은 줄을 읽을 때 채워진다)
    if eqs is None:
        eqs = {}
    anchor_para = st.para(0, 0)
    anchor_run = st.run(ANCHOR_PT, 0, False, True)
    bg_all, bg_cache = layout.backgrounds(ps, pages), {}      # 배경 그림(§1.6) — 쪽마다, 본문 그림에서는 빠진다
    no_border = None                                  # 머리 상자 표의 테두리 없음 id(§1.5) — 처음 쓸 때 만든다
    from viewer.convert import structure
    st.doc = doc
    st.heads = structure.Headings(ps.doc, pages)      # 책갈피 제목 → '개요 n'(§1.7), 책갈피가 없으면 번호 제목(§1.9)
    st.sizes = layout.size_map(ps, pages)             # §1.9 ④ 크기 맞춤
    st.heads.body_size = st.sizes(max(st.sizes.counts.items(), key=lambda kv: kv[1])[0]) if st.sizes.counts else 0.0
    dm = layout.doc_margins(ps, pages)                # §1.9 ①·② 문서 여백(쪽들의 가운데값)
    cap_num, cap_cnt = structure.Numberer(), structure.Counter()     # 캡션 자동 번호(§1.7) — 문서 전체로 센다
    # 줄잇기(§1.11, 261211-45): 쪽을 이어 흐른다 — 새 구역(새 쪽)은 첫 쪽과 새 장(맨 윗 단계 제목으로 시작하는 쪽)에서만.
    #   구역마다 그 장 쪽들의 머리말·꼬리말 틀(홀·짝), 쪽을 넘어간 문장은 앞 문단에 잇는다, 표·그림은 그 자리 문단에 붙든다
    sec = geo = None
    sec_edges = {}
    multi_on = started = False
    st.last = None
    prev_pg = None

    def _close_sec():
        if join and sec is not None and sec_edges:
            try:
                put_edge_plan(doc, sec, layout.edge_plan(sec_edges), geo["w"], geo["left"], geo["w"] - geo["right"])
            except Exception:
                pass
    for i, pg in enumerate(pages):
        st.pg = int(pg)
        tick(i, len(pages), page_step(ps, pages, i))
        page = ps.doc.load_page(int(pg))
        w, h = page.rect.width, page.rect.height
        edges = []
        regs = []
        blocks = layout.page_blocks(ps, pg, join=False, edges=edges, regions=regs)
        heads = [e for e in edges if e["where"] == "head"]
        foots = [e for e in edges if e["where"] == "foot"]
        blocks = _edge_zone_lines(blocks, heads, foots, w, h)
        # 쪽 여백(§1.9 ①, 261211-42) = min(문서 여백, 이 쪽 본문 글이 닿은 자리) — 종전 '이 쪽 글·머리말이 닿은 자리' 는
        #   넓은 머리말·가장자리 글 하나에 여백이 0 이 되었다. 다단 구역의 단 바깥 끝도 글 영역(§1.5)
        xs = [b["rect"] for b in blocks if b["kind"] == "line" and b.get("rect")]
        xs += [(g["cols"][0][0], g["y0"], min(w, g["cols"][-1][1]), g["y1"]) for g in regs if layout.multi(g)]
        left = layout.page_margin(dm, "left", min((r[0] for r in xs), default=w) - 1)
        right = layout.page_margin(dm, "right", w - max((r[2] for r in xs), default=0.0) - 1)
        body_first = min((r[1] for r in xs), default=h)
        body_last = max((r[3] for r in xs), default=0.0)
        # 캡션(§1.7) — 곁의 표·그림에 붙일 제목 줄은 본문에서 빼고 그 개체의 한글 캡션으로
        objs = [b for b in blocks if b["kind"] in ("image", "table")]
        caps = structure.caption_lines([b for b in blocks if b["kind"] == "line"], objs, kind_of=layout.obj_kind)   # 그림으로 넣은 표는 표(§1.8)
        cap_of = {id(objs[k]): v for k, v in caps.items()}
        gone = {id(q) for v in caps.values() for q in v["lines"]}
        blocks = [b for b in blocks if id(b) not in gone]
        # 위·아래(§1.9 ②): 머리말이 있으면 위 여백 = 머리말 위끝, 머리말 길이 = 본문 첫 줄까지(머리말과 본문 사이 간격 포함).
        #   없으면 위 여백 = 본문 위끝(종전 0 — 본문이 쪽 맨 위부터 위 간격으로 놓였다). 꼬리말도 같게
        body_top = layout.page_margin(dm, "top", body_first) if xs else dm.get("top", 0.0)
        body_end = h - layout.page_margin(dm, "bottom", h - body_last) if xs else h - dm.get("bottom", 0.0)
        if heads:
            hy0 = min(e["rect"][1] for e in heads)
            top = max(0.0, (min(dm["head_top"], hy0) if dm.get("head_top") is not None else hy0) - 1)
            hlen = max(max(e["rect"][3] for e in heads) - top + 1, body_top - top)
        else:
            top, hlen = max(0.0, body_top - 1), 0.0
        if foots:
            fy1 = max(e["rect"][3] for e in foots)
            fb = h - fy1
            bottom = max(0.0, (min(dm["foot_bottom"], fb) if dm.get("foot_bottom") is not None else fb) - 1)
            flen = max(fy1 - min(e["rect"][1] for e in foots) + 2, (h - bottom) - body_end)
        else:
            bottom, flen = max(0.0, h - body_end - 1), 0.0
        new_sec = not join or i == 0 or layout.chapter_start(ps, pg, st.heads)
        if new_sec:
            _close_sec()
            sec_edges = {}
            sec = doc.sections[0] if i == 0 else doc.add_section()
            doc.page.set_size(width=_u(w), height=_u(h), section=sec)
            doc.page.set_margins(left=_u0(left), right=_u0(right), top=_u0(top), bottom=_u0(bottom),
                                 header=_u0(hlen), footer=_u0(flen), gutter=0, section=sec)
            geo = {"w": w, "left": left, "right": right, "top": top, "hlen": hlen, "bottom": bottom, "flen": flen}
            multi_on = started = False
            st.last = None
        else:                                             # 줄잇기의 이어지는 쪽 — 구역(장 첫 쪽)의 여백 기준
            left, right, top, hlen, bottom, flen = (geo[k] for k in ("left", "right", "top", "hlen", "bottom", "flen"))
        body_bottom = h - bottom - flen - BODY_SAFETY_PT      # 본문 영역 아래 끝 — 넘는 줄은 한글이 새 쪽으로 보낸다
        if join:                                          # 머리말·꼬리말은 구역을 닫을 때 그 장의 틀로(§1.11)
            sec_edges[int(pg)] = [dict(e, pw=w) for e in heads + foots]
        for kind, lines in (() if join else (("head", heads), ("foot", foots))):
            # 쪽 번호뿐인 줄 → 한글 '쪽 번호 매기기' + 그 쪽 번호로 새 번호(§1.1). 나머지는 그 쪽 글 그대로
            nums = [ln for ln in lines if len(ln["pieces"]) == 1 and layout.number_only(ln["pieces"][0][2]) is not None]
            if nums:
                ln = nums[0]
                _t, align, _i = layout.compose(ln, w, left, w - right)
                side = layout.number_only(ln["pieces"][0][2])
                import re as _re
                n = int(_re.search(r"\d+", ln["pieces"][0][2]).group(0))
                head_p = sec.paragraphs[0]
                try:
                    doc.page.restart_page_number(head_p, number=n)
                except Exception:
                    pass
                # 런 글자 모양은 아래에서 붙든 문단과 같이 아주 작게 — 번호는 한글이 '쪽 번호 매기기' 모양으로 그린다
                #   (번호 크기로 두면 그 문단 줄 높이가 커져 본문이 10 pt 밀렸다 — 261014-15 한글 대조)
                _page_num_ctrl(head_p, ("TOP_" if kind == "head" else "BOTTOM_") + align, side)
                lines = [x for x in lines if x not in nums]
            content = _hf_content_at(lines, left, w - right)
            if content:
                (doc.page.set_header if kind == "head" else doc.page.set_footer)(content=content, section=sec)
        # 구역의 첫 문단(구역 설정을 든 것)이 그림·표를 붙든다 — 글자를 아주 작게 해 줄 높이를 거의 차지하지 않게
        head = sec.paragraphs[0]
        if new_sec:
            head.element.set("paraPrIDRef", str(anchor_para))
            for r in head.element:
                if r.tag.endswith("}run"):
                    r.set("charPrIDRef", str(anchor_run))
            if bg_all.get(int(pg)):                # 배경(§1.6) — 바탕쪽(줄잇기는 장 첫 쪽의 것이 그 장 전체에)
                try:
                    _master_bg(doc, sec, head, bg_all[int(pg)], bg_cache, anchor_run, ps, spill)
                except Exception:
                    pass
            cur = top + hlen + ANCHOR_PT * LINE_PCT / 100.0   # 본문은 위 여백 + 머리말 아래에서 시작한다
        else:                                      # 이어지는 쪽 — 앞 쪽 끝에 바로 잇는다(첫 줄 위 간격 0)
            tops = [b["rect"][1] for b in blocks if b.get("rect")]
            cur = min(tops) if tops else top + hlen
        body_w = max(1.0, w - left - right)
        flow_objs = []                             # 줄잇기 — (위끝, 가운데 x, 쓰기)
        carry_info = layout.carry_text(ps, prev_pg, pg) if (join and not new_sec and prev_pg is not None and st.last) else None
        prev_pg = int(pg)
        for b in blocks:
            if join and b["kind"] in ("image", "table"):
                flow_objs.append(_flow_obj(doc, st, b, cap_of, cap_num, cap_cnt, spill, anchor_run, body_w))
                continue
            if b["kind"] == "image":
                got = _pic(doc, b)
                if got is None:
                    continue
                data, fmt, bw, bh = got
                bid = spill.add(doc, data, fmt)                  # 바이트는 문서 밖에(§1.6 '메모리', 261204-5)
                # §1.9 ⑦: 쪽을 덮는 큰 그림(책 표지 등)은 글 뒤로 — 위의 글을 고칠 수 있게
                wrap = "BEHIND_TEXT" if b.get("behind") else layout.wrap_of(bw, body_w)     # §1.11 자리차지·어울림
                obj = head.add_picture(bid, width=_u(bw), height=_u(bh), treat_as_char=False,
                                       text_wrap=wrap, char_pr_id_ref=anchor_run)
                _float(obj.element, b["rect"][0], _put_cap(doc, st, obj.element, b, cap_of, cap_num, cap_cnt), wrap=wrap)
            elif b["kind"] == "table":
                x0, y0, x1, y1 = b["rect"]
                t = _make_table(st, head, b, anchor_run)
                _float(t.element, x0, _put_cap(doc, st, t.element, b, cap_of, cap_num, cap_cnt), wrap=layout.wrap_of(x1 - x0, body_w))
        line_blocks = [b for b in blocks if b["kind"] == "line"]
        joins = layout.join_groups(ps, pg, line_blocks) if join else []
        for si, g in enumerate(regs):             # 머리 상자(§1.5) — 테두리 숨긴 1칸 표
            box = [b for b in line_blocks if g.get("head") and b.get("sect") == si and b.get("rect")]
            if box:
                if no_border is None:
                    no_border = _no_border_fill(doc)
                if join:                          # 줄잇기 — 그 자리 문단에 붙든다(§1.11)
                    flow_objs.append(_flow_box(doc, st, box, joins, eqs, left, w - right, no_border, anchor_run))
                else:
                    keep = st.last
                    _head_box(doc, st, head, anchor_run, box, joins, eqs, left, w - right, no_border)
                    st.last = keep
        # 261203-2(§1.5): 다단 구역은 단마다 따로 — 구역 차례, 구역 안은 왼쪽 단 끝까지 → 다음 단. 구역이 없으면 쪽 하나(종전과 같다)
        flows = _flows(line_blocks, regs)
        if not join:
            multi_on = started = False
        elif not flows and flow_objs:            # 줄이 없는 쪽(그림만) — 개체만 흐름에
            flows = [(-1, None, [[]])]
        flow_objs.sort(key=lambda o: o[0])
        carry = _carrier(st, carry_info) if carry_info else None
        for _si, region, cols in flows:
            spans = layout.col_spans(region, left, w - right) if region and layout.multi(region) else [(left, w - right)]
            is_multi = len(spans) > 1
            if is_multi or multi_on:
                # 단 정의 — 쪽 첫 구역이면 구역(secPr) 자신의 것, 아니면 작은 문단 하나에(한글 '다단 설정 나누기')
                at = None
                if started:
                    at = doc.add_paragraph("", section=sec, para_pr_id_ref=st.para(0, 0), char_pr_id_ref=anchor_run)
                    cur += ANCHOR_PT * LINE_PCT / 100.0
                _col_def(doc, sec, at, spans, layout.col_lines(page, region) if is_multi else [])
                multi_on = is_multi
            started = True
            region_top, region_end = cur, cur
            last_flow = (_si, region) == flows[-1][:2]
            for ci, col_lines in enumerate(cols):
                cur = region_top
                x_base, x_end = spans[min(ci, len(spans) - 1)]
                first = [True]
                mine = _objs_for(flow_objs, region, spans, ci, x_base, last_flow and ci == len(cols) - 1)

                def _add(text, pid, cid):
                    p = doc.add_paragraph(text, section=sec, para_pr_id_ref=pid, char_pr_id_ref=cid)
                    if ci > 0 and first[0]:
                        p.column_break = True               # 앞 단 끝 → 이 단으로(§1.5)
                    first[0] = False
                    return p
                cur = _write_flow(doc, sec, st, col_lines, joins, eqs, cur, body_bottom, x_base, x_end, _add,
                                  objs=[(y, (lambda c, _f=fn, _a=_add, _x=x_base: _f(c, _a, _x))) for y, _cx, fn in mine],
                                  carry=carry)
                carry = None                             # 쪽의 첫 흐름에서만
                if ci > 0 and first[0]:                     # 빈 단 — 단 나누기만
                    _add("", st.para(0, 0), anchor_run)
                region_end = max(region_end, cur)
            cur = region_end
        for b in blocks:                           # 자리 없는 줄(좌표 없는 OCR) — 뒤에 이어서
            if b["kind"] == "line" and not b.get("rect"):
                doc.add_paragraph(b["text"], section=sec, para_pr_id_ref=st.para(0, 0),
                                  char_pr_id_ref=st.run(b["size"], 0, b["bold"], b["serif"]))
    _close_sec()
    st.finish()
    tick(len(pages), len(pages), step_text("save"))
    _put_math(doc, eqs)                         # 수식 표지 → 한글 수식 개체(§1.4)
    _sync_manifest(doc)                         # 쪽마다 구역 — 저장이 낡은 manifest 로 덮어써 그림이 빠졌다(§4.2, 261112-17)
    doc.save_to_path(str(dst))
