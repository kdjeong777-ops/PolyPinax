# -*- coding: utf-8 -*-
"""쪽 원천 — 배경 스레드에서 한 문서의 쪽 줄·표를 읽는다 (형식 변환 SOT §3, 텍스트 창 SOT §7).

쪽의 줄(글·제목/내용 스타일·자리·스캔 쪽 우리 OCR·사용자 고침)을 만드는 규칙은 **텍스트 창 SOT §3**(`text_extract2.page_lines`)이
소유한다 — 여기는 그것을 **배경 스레드에서** 부르는 자리다. PyMuPDF 문서와 sqlite 연결은 만든 스레드에서만 쓰므로
(응답성 SOT §4 ⑤) 문서·study.db 연결을 이 객체가 따로 연다. 고침은 메인이 뜬 **사본**을 받는다(`snapshot_fixes`).

텍스트 창 Word 저장(`text_word.export_docx_job`)과 형식 변환(Excel·텍스트·HWPX …)이 같은 길을 쓴다.
"""
from __future__ import annotations

import copy
import re


_XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def xml_safe(text: str) -> str:
    """XML(docx·hwpx·pptx·xlsx)에 넣을 수 없는 제어 문자 → `�`(알 수 없는 글자 표시). 글꼴이 대시 등을 제어 문자로
    대응시킨 PDF 에서 Word 쓰기가 실패했다(261014-30 표본 시험 — 2단 논문의 `25\x0130 °C`). 무엇이었는지 알 수 없어 지우지 않고 표시한다."""
    return _XML_BAD.sub("\ufffd", text) if text else text


PHOTO_TMP_PREFIX = "polypdf_photosrc_"
# 261202-3(형식 변환 SOT §1.4 2단계): 변환 중에 읽은 쪽의 OCR 을 쓰는 조건 — 신뢰도 CONV_OCR_MIN_CONF 이상 낱말이 CONV_OCR_MIN_WORDS 개 이상
#   (또는 수식 낱말이 있음). 모자라면 그 쪽은 그림 쪽 그대로(사진만 있는 쪽이 잡글로 사진을 잃지 않게)
CONV_OCR_MIN_WORDS = 8
LINES_MEMO_MAX = 600       # 글 줄 기억 항목 상한(형식 변환 SOT §1.10) — 쪽 × (표 방식·잇기·머리말 받기) 몇 가지
CONV_OCR_MIN_CONF = 0.6     # 낱말 `conf` 는 0~1(ocr.py 가 Tesseract 값을 100 으로 나눔) — 60 으로 두어 일반 스캔 쪽 OCR 이 늘 버려졌다(261203-2)


_TAKES_COLS = []


def _takes_cols() -> bool:
    """텍스트 창 `page_lines` 가 단 판정(`layout_out`)을 내 주는가 — 판정은 텍스트 창 SOT §3.6.4 소유(261203-1), 없는 판에서는 종전대로."""
    if not _TAKES_COLS:
        try:
            import inspect
            from viewer import text_extract2 as tx
            _TAKES_COLS.append("layout_out" in inspect.signature(tx.page_lines).parameters)
        except Exception:
            _TAKES_COLS.append(False)
    return _TAKES_COLS[0]


def _region_cols(g) -> list:
    """텍스트 창 구역 하나 → 단 x 범위 `[[x0,x1],…]`(왼→오). `cols_x` 가 단 수만큼 있으면 그대로, 한 단에만 글이 있으면
    경계(`gutter`)로 나머지 단을 세운다. 1단 구역은 `[]`(빈 자리는 `layout.cover` 가 1단으로 채운다)."""
    n = int(g.get("cols") or 1) if not isinstance(g.get("cols"), (list, tuple)) else len(g["cols"])
    if isinstance(g.get("cols"), (list, tuple)):          # 예전 꼴 `cols:[[x0,x1],…]`(검사가 주입)
        xs = [list(c) for c in g["cols"]]
    else:
        xs = [list(c) for c in (g.get("cols_x") or ())]
    xs = sorted([float(a), float(b)] for a, b in xs if float(b) > float(a))
    if n < 2:
        return []
    if len(xs) >= 2:
        return xs
    gx = g.get("gutter")
    if gx is None or not xs:
        return []
    gx = float(gx)
    a, b = xs[0]
    if (a + b) / 2.0 < gx:                                 # 왼쪽 단만 — 오른쪽 단은 경계에서 왼쪽 단 너비만큼
        return [[a, b], [gx + (gx - b), gx + (gx - a)]]
    return [[gx - (b - gx), gx - (a - gx)], [a, b]]


def clean_regions(got) -> list:
    """받은 판정(`layout_out` dict 또는 구역 목록)을 변환 구역 `[{"y0","y1","cols":[[x0,x1],…]}]` 으로 — 위→아래, 다단 구역만,
    y 가 겹치는 다단 구역(단 가운데 전폭 줄로 쪼개진 것)은 합친다. **다단 구역이 하나도 없으면 `[]`**
    (1단뿐인 쪽은 종전과 똑같이 쓴다 — 형식 변환 SOT §1.5).
    머리 상자(`"head": True` — 2단 쪽 맨 위의 테두리 숨긴 전폭 1칸 표, 261204-21)는 1단이어도 `{"y0","y1","cols":[[x0,x1]],"head":True}`
    로 남기고 다른 구역과 합치지 않는다 — 다단 구역이 없으면 함께 버린다."""
    if isinstance(got, dict):
        got = got.get("regions") or ()
    out = []
    for g in got or ():
        try:
            head = bool(g.get("head"))
            cols = _region_cols(g) if not head else \
                [[float(a), float(b)] for a, b in (g.get("cols_x") or g.get("cols") or ())][:1]
            y0, y1 = float(g["y0"]), float(g["y1"])
        except (TypeError, ValueError, KeyError, IndexError, AttributeError):
            continue
        if y1 > y0 and head and cols:
            out.append({"y0": y0, "y1": y1, "cols": cols, "head": True})
        elif y1 > y0 and len(cols) >= 2:
            out.append({"y0": y0, "y1": y1, "cols": cols})
    if not any(len(g["cols"]) >= 2 for g in out):
        return []
    out.sort(key=lambda g: g["y0"])
    merged = []
    for g in out:
        m = merged[-1] if merged else None
        if m and (g.get("head") or m.get("head")):
            if g["y0"] < m["y1"]:                          # 머리 상자와 겹친 구역 — 겹친 만큼 뒤 구역을 줄인다
                g = dict(g, y0=m["y1"])
                if g["y1"] <= g["y0"]:
                    continue
            merged.append(g)
        elif m and g["y0"] < m["y1"] and len(g["cols"]) == len(m["cols"]):
            m["y1"] = max(m["y1"], g["y1"])
            m["cols"] = [[min(a[0], b[0]), max(a[1], b[1])] for a, b in zip(m["cols"], g["cols"])]
        elif m and g["y0"] < m["y1"]:
            continue                                       # 단 수가 다른 겹침 — 앞 구역을 둔다
        else:
            merged.append(g)
    return merged


def _sweep_photo_tmp() -> None:
    """앞 변환이 남긴 사진 임시 PDF 폴더를 지운다 — 실패한 쓰기 함수의 예외가 문서를 쥔 채로 끝나면 그때는 못 지운다(쓰는 중인 것은 안 지워진다)."""
    import glob, os, shutil, tempfile
    for d in glob.glob(os.path.join(tempfile.gettempdir(), PHOTO_TMP_PREFIX + "*")):
        shutil.rmtree(d, ignore_errors=True)


class PageSource:
    """`with PageSource(경로, fixes=…, forced_pages=…) as src:` — 끝나면 문서·연결을 닫는다."""

    def __init__(self, pdf_path, *, fixes=None, forced_pages=(), tables: str = "lines", photo_rot: int = 0, photo_crop=None):
        self.path = str(pdf_path)
        self.src_path = self.path                # 고침·OCR 의 키가 되는 원본(사진이면 사진 경로 — 사진 보기 SOT §4.35)
        self.photo_rot = int(photo_rot or 0) % 360
        self.photo_crop = photo_crop                 # 사진 보기 크롭 — 회전 0 판 쪽 비율(사진 보기 SOT §4.40)
        self._photo = None                       # 사진이면 (회전 0 판 폭, 높이) — 쓰기 함수는 임시 PDF(`self.path`)를 연다
        self._tmpdir = None
        self.fixes = fixes
        self.forced = {int(p) for p in (forced_pages or ())}
        self.tables_mode = tables
        self.doc = None
        self._st = None
        self._key = None
        self._plumb = None          # 자기 pdfplumber 문서(텍스트 창 SOT §3 규칙 6) — 처음 표를 볼 때 연다
        self._orig_doc = None       # 수식 표지 사본을 쓸 때 원본 문서(형식 변환 SOT §1.4)
        self.conv_path = None       # 수식 표지 사본 파일 — `use_math`
        self.math = {}              # {표지 번호: math_eq.Eq}
        self.math_mode = None
        self.table_mode = "table"   # 표를 "table"(진짜 표) / "image"(그림 한 장) — 형식 변환 SOT §1.8, `convert.run` 이 정한다
        self.eq_font = False       # 범위 쪽에 수식 글꼴이 있는가
        self._conv_ocr = {}         # 변환 중에 읽은 쪽 {쪽: (낱말, dpi, 글)} — 저장하지 않는다(형식 변환 SOT §1.4 2단계)
        self._ocr_tok = {}          # 쪽마다 수식 낱말을 표지로 바꾼 결과(번호가 바뀌지 않게)
        self._cols = {}             # 쪽마다 텍스트 창이 판정한 구역(다단, 형식 변환 SOT §1.5) — `columns`
        self._lines_memo = {}       # 글 줄 기억(형식 변환 SOT §1.10) — `lines`, 상한 `LINES_MEMO_MAX`

    # ---- 열고 닫기 ------------------------------------------------------
    def __enter__(self):
        import fitz
        from viewer.image_page import PHOTO_EXTS
        import os as _os
        if _os.path.splitext(self.path)[1].lower() in PHOTO_EXTS:
            self._open_photo()
            return self
        self.doc = fitz.open(self.path)
        if self.doc.needs_pass:
            from viewer import secure_store
            if not self.doc.authenticate(secure_store.recall_any(self.path) or ""):
                self.doc.close()
                raise PermissionError("암호를 모르는 문서입니다")
        try:
            from viewer.study.study_store import StudyStore, file_key_for
            from viewer import dbutil
            self._st = StudyStore(busy_ms=dbutil.BUSY_MS_UI)
            self._key = file_key_for(self.path)
        except Exception:
            self._st = None
        return self

    def _open_photo(self):
        """사진 한 장 → 보기 회전대로 구운 1쪽 임시 PDF(사진 보기 SOT §4.35). 쪽 크기 = 돈 판 픽셀(= pt, D14).
        OCR 낱말은 원본 사진 키의 보류 ▶ 저장본(단어학습 SOT §14.22 — 사진이 바뀌었으면 없는 것으로)."""
        import io
        import os
        import tempfile
        from pathlib import Path
        import fitz
        from PIL import Image, ImageOps
        from viewer import photo_io
        from viewer.study import ocr as _ocr
        photo_io._prep(self.path)
        with Image.open(self.path) as im:
            im = ImageOps.exif_transpose(im)
            im.load()
        w0, h0 = im.size
        if self.photo_crop:
            from viewer.photo_crop import crop_pil
            im = crop_pil(im, self.photo_crop)
        if self.photo_rot:
            im = im.rotate(-self.photo_rot, expand=True)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=92)
        self._photo = (w0, h0)
        _sweep_photo_tmp()
        self._tmpdir = tempfile.mkdtemp(prefix=PHOTO_TMP_PREFIX)
        pdf = os.path.join(self._tmpdir, Path(self.path).stem + ".pdf")
        d = fitz.open()
        pg = d.new_page(width=float(im.width), height=float(im.height))
        pg.insert_image(pg.rect, stream=buf.getvalue())
        d.save(pdf)
        d.close()
        self.path = pdf
        self.doc = fitz.open(pdf)
        self._photo_words, self._photo_text = [], ""
        try:
            from viewer.study.study_store import StudyStore, file_key_for
            from viewer import dbutil
            self._st = StudyStore(busy_ms=dbutil.BUSY_MS_UI)
            self._key = file_key_for(self.src_path)
            row = self._st.conn.execute("SELECT engine FROM ocr_page WHERE file_key=? AND page=0", (self._key,)).fetchone()
            if row and str(row["engine"] or "").endswith(_ocr.photo_sig(self.src_path)):
                self._photo_words = _ocr.photo_words_view(self._st.get_page_words(self._key, 0), self.photo_rot, w0, h0)
                if self.photo_crop:
                    from viewer import photo_crop as _pc
                    vw, vh = (h0, w0) if self.photo_rot in (90, 270) else (w0, h0)
                    self._photo_words = _pc.words_view(self._photo_words, _pc.to_view(self.photo_crop, self.photo_rot), vw, vh)
                self._photo_text = self._st.get_page_text(self._key, 0) or ""
        except Exception:
            self._st = None

    def __exit__(self, *exc):
        if self._tmpdir:
            try:
                if self.doc is not None:
                    self.doc.close()
                    self.doc = None
            except Exception:
                pass
            import gc, os, shutil, time
            for _ in range(5):                   # 실패한 쓰기 함수가 연 문서가 아직 파일을 쥐고 있을 수 있다 — 거둔 뒤 다시
                shutil.rmtree(self._tmpdir, ignore_errors=True)
                if not os.path.exists(self._tmpdir):
                    break
                gc.collect()
                time.sleep(0.1)
        if self._plumb is not None:
            try:
                self._plumb.close()
            except Exception:
                pass
        if self._st is not None:
            try:
                self._st.close()
            except Exception:
                pass
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        if self._orig_doc is not None:
            try:
                self._orig_doc.close()
            except Exception:
                pass
            self._orig_doc = None
        if self.conv_path:                        # 수식 표지 사본(형식 변환 SOT §1.4) — 전용 임시 폴더째
            from pathlib import Path
            from viewer.convert.proc import TEMP_PREFIX
            from viewer.temp_sweep import remove_own_temp_dir
            remove_own_temp_dir(Path(self.conv_path).parent, TEMP_PREFIX, who="convert")
            self.conv_path = None
        return False

    # ---- 수식 표지 사본(형식 변환 SOT §1.4) -----------------------------------------
    def use_math(self, pages, tick=None, mode: str = "linear") -> bool:
        """범위 쪽의 수식을 표지로 바꾼 사본으로 글·그림을 읽는다. 표 캐시·고침·OCR 열쇠는 원본 경로(`self.path`) 그대로.
        `mode` — "linear"(줄·표 글에서 표지 → 한 줄 글) / "token"(표지를 남겨 쓰기 함수가 수식 개체로). 수식이 없으면 False."""
        from viewer.convert import math_eq
        try:
            self.eq_font = bool(self.doc is not None and any(
                math_eq.is_eq_font(f[3]) for p in pages for f in self.doc.load_page(int(p)).get_fonts()))
        except Exception:
            self.eq_font = False
        if not self.eq_font:
            return False
        try:
            got = math_eq.math_copy(self, list(pages), tick)
        except Exception:
            from viewer.convert import Cancelled
            import sys
            if isinstance(sys.exc_info()[1], Cancelled):
                raise
            got = None
        if not got:
            return False
        import fitz
        path, eqs = got
        try:
            doc = fitz.open(path)
        except Exception:
            from pathlib import Path
            from viewer.convert.proc import TEMP_PREFIX
            from viewer.temp_sweep import remove_own_temp_dir
            remove_own_temp_dir(Path(path).parent, TEMP_PREFIX, who="convert")
            return False
        doc.polypdf_text_fix = math_eq.merge_token_lines     # 표지 조각을 제 줄에(텍스트 창 추출 `text_dict` 이 부른다)
        self._orig_doc, self.doc = self.doc, doc
        self.conv_path, self.math, self.math_mode = path, eqs, mode
        self._lines_memo.clear()                     # §1.10 — 글이 사본에서 나온다
        return True

    @property
    def judge_doc(self):
        """글자층이 있나(스캔 쪽인가)를 가르는 문서 — 언제나 **원본**. 수식 표지 사본은 수식 글자를 지워 글이 적어져, 수식이 많은 쪽이
        스캔 쪽으로 잘못 판정되고 OCR 로 다시 읽혀 수식이 빠졌다(261202-3, 검사 도구 환경에서 드러남)."""
        return self._orig_doc if self._orig_doc is not None else self.doc

    @property
    def src_pdf(self) -> str:
        """엔진(pdf2docx·Word)이 받을 파일 — 수식 표지 사본이 있으면 그것, 없으면 원본."""
        return self.conv_path or self.path

    def _math_text(self, text):
        from viewer.convert import math_eq
        if not isinstance(text, str):
            return text
        if self.math and self.math_mode == "linear":
            text = math_eq.replace_tokens(text, self.math)
        # 표지로 못 바꾼 수식 글자(그림 안 이름표·표 칸)는 글자 표로 — 수식 글꼴이 있는 문서만(다른 글꼴의 사용자 영역 글자는 그대로)
        return math_eq.map_text(text) if self.eq_font else text

    @property
    def page_count(self) -> int:
        return int(self.doc.page_count) if self.doc is not None else 0

    # ---- 텍스트 창과 같은 원천 ------------------------------------------
    def ocr_text(self, pg) -> str:
        if self._photo is not None:
            return self._photo_text if int(pg) == 0 else ""
        if int(pg) in self._conv_ocr:                 # 변환 중에 읽은 쪽(형식 변환 SOT §1.4 2단계)
            return self._conv_ocr[int(pg)][2]
        try:
            return (self._st.get_page_text(self._key, int(pg)) or "") if self._st else ""
        except Exception:
            return ""

    def _stored_words(self, k):
        k = int(k)
        if k in self._conv_ocr:
            w, d, _t = self._conv_ocr[k]
            return list(w), int(d)
        if self._st is None:
            return [], 0
        try:
            return self._st.get_page_words(self._key, k), int(self._st.get_page_dpi(self._key, k) or 0)
        except Exception:
            return [], 0

    def ocr_words(self, pg):
        """`(낱말상자, dpi)` — 판단은 `pick_ocr_words` 한 곳(텍스트 창 SOT §3.1)."""
        if self._photo is not None:                  # 사진 — 우리 OCR 낱말만(돈 판 px = pt)
            return (list(self._photo_words), 72) if int(pg) == 0 and self._photo_words else ([], 0)
        if self._st is None and not self._conv_ocr:
            return ([], 0)
        from viewer import text_extract2 as tx
        got = tx.pick_ocr_words(self.judge_doc, int(pg), self._stored_words, forced=int(pg) in self.forced)
        return self._tok_words(int(pg), got)

    # ---- 그림 쪽 수식(형식 변환 SOT §1.4 2단계, 단어학습 SOT §14.26) ----------------------
    def _tok_words(self, pg: int, got):
        """수식 낱말(`lemma` = `math:`) → 표지 + `self.math` 의 수식 — 쓰기 함수가 수식 개체로 바꾸는 길(token)일 때만.
        한 줄 글 길(linear)은 낱말 글(`surface` = 한 줄 글) 그대로. 쪽마다 한 번 정해 기억한다(번호가 바뀌지 않게)."""
        words, dpi = got
        if self.math_mode != "token" or not words:
            return got
        if pg in self._ocr_tok:
            return self._ocr_tok[pg]
        from viewer import math_ocr
        from viewer.convert import math_eq
        if not any(math_ocr.is_math_word(w) for w in words):
            self._ocr_tok[pg] = got
            return got
        k = 72.0 / float(dpi or 72)
        out = []
        for w in words:
            if not math_ocr.is_math_word(w):
                out.append(w)
                continue
            x0, y0, x1, y1 = (float(w[c]) * k for c in ("x0", "y0", "x1", "y1"))
            n = self._next_tok = getattr(self, "_next_tok", 100000) + 1
            self.math[n] = math_eq.NodeEq(math_eq.from_latex(math_ocr.word_latex(w)), (x0, y0, x1, y1),
                                          size=max(6.0, min(14.0, (y1 - y0) * 0.75)))
            d = dict(w)
            d["surface"] = math_eq.TOKEN_FMT.format(n)
            out.append(d)
        self._ocr_tok[pg] = (out, dpi)
        return self._ocr_tok[pg]

    def prepare_ocr(self, pages, tick=None, *, math: bool = False) -> int:
        """변환 범위의 글자층 없는 쪽 — 저장 OCR 이 없으면 지금 읽고(`math` 면 수식 OCR 포함), 있는데 수식 낱말이 없으면
        `math` 일 때만 수식 자리를 더한다(단어학습 SOT §14.26 켜고 끄기, 261202-4 — 기본 끔).
        결과는 저장하지 않는다(OCR 은 [저장] 때만 남는다, 단어학습 SOT §14.21). 읽은 쪽 수."""
        if self.doc is None or self._photo is not None:
            return 0
        from viewer import text_extract2 as tx
        jd = self.judge_doc

        def _blank(p) -> bool:
            # 글자가 하나도 없는 쪽만 — 글자층이 있는데 판정상 'OCR 쪽'(§14.18)인 쪽을 지금 읽으면 멀쩡한 글을 OCR 글로 덮었다
            try:
                return not jd.load_page(int(p)).get_text("text").strip()
            except Exception:
                return False
        todo = [int(p) for p in pages if not tx.has_text_layer(jd, int(p)) and _blank(p)]
        if not todo:
            return 0
        from viewer.study import ocr
        from viewer import math_ocr
        from viewer.convert import step_text
        picker = None
        n = 0
        for k, pg in enumerate(todo):
            if tick is not None:
                tick(0, 1, step_text("ocr", k + 1, len(todo), pg + 1, self.page_count))
            words, dpi = self._stored_words(pg)
            try:
                if not words:
                    picker = picker or ocr.LangPicker(ocr.default_lang())
                    res = picker.read(self.doc, pg, dpi=300, force_ocr=True, math=bool(math))
                    ws = res.get("words") or []
                    good = sum(1 for w in ws if float(w.get("conf") or 0) >= CONV_OCR_MIN_CONF)
                    # 사진만 있는 쪽은 Tesseract 의 잡글 몇 개로 '글 쪽' 이 되어 사진을 잃지 않게 — 믿을 낱말이 모자라면 그림 쪽 그대로
                    if good >= CONV_OCR_MIN_WORDS or any(math_ocr.is_math_word(w) for w in ws):
                        self._conv_ocr[pg] = (ws, int(res.get("dpi") or 300), res.get("text") or "")
                        n += 1
                elif math and not any(math_ocr.is_math_word(w) for w in words) and math_ocr.available():
                    img, _a, _b = ocr.render_page(self.doc, pg, dpi=int(dpi or 300))
                    forms = [f for f in (math_ocr.read(img) or []) if ocr._math_ok(f, words)]   # §14.26 오탐 거르기
                    if forms:
                        def hit(w):
                            cx, cy = (float(w["x0"]) + float(w["x1"])) / 2, (float(w["y0"]) + float(w["y1"])) / 2
                            return any(f["box"][0] - 2 <= cx <= f["box"][2] + 2 and f["box"][1] - 2 <= cy <= f["box"][3] + 2
                                       for f in forms)
                        keep = [w for w in words if not hit(w)] + math_ocr.words(forms, int(dpi or 300))
                        self._conv_ocr[pg] = (keep, int(dpi or 300), self.ocr_text(pg))
                        n += 1
            except Exception:
                from viewer.convert import Cancelled
                import sys as _sys
                if isinstance(_sys.exc_info()[1], Cancelled):
                    raise
                continue
        if n:
            self._lines_memo.clear()                 # §1.10 — 새로 읽은 OCR 이 글 줄에 든다
        return n

    def fix_rows(self, pg, rows):
        if self.fixes is None:
            return rows
        try:
            return self.fixes.apply_to_rows(self.src_path, int(pg), rows)
        except Exception:
            return rows

    def columns(self, pg) -> list:
        """쪽 구역 `[{"y0","y1","cols":[[x0,x1],…]}]`(위→아래) — 텍스트 창이 판정한 다단(`page_lines(layout_out=)` 의 regions·cols_x, 형식 변환 SOT §1.5).
        변환은 단을 다시 판정하지 않는다. 판정이 없거나 모두 1단이면 `[]`(종전대로 쪽 하나)."""
        k = int(pg)
        if k not in self._cols:
            try:
                self.lines(k, join=False)
            except Exception:
                self._cols[k] = []
        return self._cols.get(k) or []

    def lines(self, pg, *, tables: str | None = None, join: bool = True, edges=None) -> list:
        """쪽 줄 목록(고침 반영) — 텍스트 창이 보이는 것과 같다. `join=False` 는 원본 줄(형식 변환 '모양 그대로').
        `edges` 에 list 를 주면 텍스트 창이 버리는 머리말·꼬리말 줄을 채운다(텍스트 창 SOT §3.5.2, 형식 변환 SOT §1.1).
        텍스트 창이 판정한 쪽 구역(다단)은 함께 받아 두고 `columns` 가 돌려준다.
        결과는 기억한다(형식 변환 SOT §1.10 — 열쇠: 쪽·표 방식·잇기·수식 방식·머리말 받기)."""
        mk = (int(pg), tables or self.tables_mode, bool(join), self.math_mode, edges is not None)
        got_m = self._lines_memo.get(mk)
        if got_m is not None:                        # §1.10 — 같은 쪽을 다시 읽지 않는다. 사본을 준다(부르는 쪽이 고쳐도 기억은 그대로)
            rows_m, edges_m = copy.deepcopy(got_m)
            if edges is not None:
                edges.extend(edges_m)
            return rows_m
        e0 = len(edges) if edges is not None else 0
        rows = self._lines_raw(pg, tables=tables, join=join, edges=edges)
        if len(self._lines_memo) < LINES_MEMO_MAX:   # 가득 차면 더 넣지 않는다 — 앞쪽 기억을 다음 형식이 쓴다(오래된 것 버리기는 쪽 차례 도는 형식에 0)
            self._lines_memo[mk] = copy.deepcopy((rows, list(edges[e0:]) if edges is not None else []))
        return rows

    def _lines_raw(self, pg, *, tables, join, edges) -> list:
        from viewer import text_extract2 as tx
        ocr = "" if tx.has_text_layer(self.judge_doc, int(pg)) else self.ocr_text(pg)
        ws, dpi = self.ocr_words(pg)
        # 옆 쪽 OCR 낱말 — 스캔 쪽의 꼬리말 되풀이 판정(텍스트 창과 같게, 261014-15)
        peers = tx._peer_words(self.ocr_words, int(pg), self.page_count) if ws else None
        got = {}
        kw = {"layout_out": got} if _takes_cols() else {}
        rows = tx.page_lines(self.doc, self.path, int(pg), tables=(tables or self.tables_mode),
                             ocr_text=ocr, ocr_words=ws or None, ocr_dpi=int(dpi or 0),
                             join_lines=join, ocr_peer_words=peers or None, edges_out=edges, **kw)
        if int(pg) not in self._cols:
            self._cols[int(pg)] = clean_regions(got)
        for e in edges or ():
            if "text" in e:
                e["text"] = xml_safe(self._math_text(e["text"]))
            if e.get("pieces"):
                e["pieces"] = [(a, b, xml_safe(self._math_text(t))) for a, b, t in e["pieces"]]
        rows = self.fix_rows(pg, rows)
        for r in rows:
            if isinstance(r.get("text"), str):
                r["text"] = xml_safe(self._math_text(r["text"]))
        return rows

    def tables(self, pg) -> list:
        """`[(영역, 행 목록)]` — index.db `page_tables` 캐시를 먼저 본다(검색 SOT).
        글자층 없는 쪽(스캔·이미지)은 찾지 않는다 — 칸 글이 있을 수 없고, 그림 조각 사이의 보이지 않는 선이 빈 표가 되어
        그 자리 OCR 글·수식을 '표 안 글' 로 빼 버렸다(261202-3, 형식 변환 SOT §3)."""
        from viewer import text_extract2 as tx
        try:
            if self.doc is not None and self._photo is None and not tx.has_text_layer(self.judge_doc, int(pg)):
                return []
        except Exception:
            pass
        if self._plumb is None:
            try:
                import pdfplumber
                pw = None
                if self.doc is not None and self.doc.needs_pass:
                    from viewer import secure_store
                    pw = secure_store.recall_any(self.path) or None
                self._plumb = pdfplumber.open(self.path, password=pw)
            except Exception:
                return []
        try:
            found = tx._tables(self.path, int(pg), plumber=self._plumb)
        finally:
            self._plumb_forget()
        if not hasattr(self, "_charts"):
            self._charts = {}
        self._charts[int(pg)] = tx.chart_boxes(self.path, int(pg))     # 261205-52: 도표 빼기는 `_tables` 한 길(문서 인식 SOT §4)
        return [(bb, [[xml_safe(self._math_text(c)) if isinstance(c, str) else c for c in (row or [])] for row in rows])
                for bb, rows in found]

    def chart_boxes(self, pg) -> list:
        """`tables(pg)` 가 도표로 보고 뺀 영역(`text_extract2.chart_boxes`) — 그림 판정(`page_regions.drawn_figures`)이 그 자리를 도표 한 장으로 둔다(261205-51·-52)."""
        return list(getattr(self, "_charts", {}).get(int(pg), ()))

    def _plumb_forget(self) -> None:
        """pdfminer 문서가 읽은 개체 캐시를 비운다 — 쪽마다 읽은 그림 스트림(바이트째)을 파일 끝까지 쥐어, 그림 많은 문서에서
        그림 총량만큼 늘었다(형식 변환 SOT §1.6 '메모리', 261204-5 실측 60쪽 39.7 MB). 다음 쪽은 필요한 개체만 다시 읽는다."""
        d = getattr(self._plumb, "doc", None)
        for name in ("_cached_objs", "_parsed_objs"):
            try:
                getattr(d, name).clear()
            except Exception:
                pass
