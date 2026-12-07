"""새 명함 추가·주소록에 사진 추가 (명함 SOT §5.33, D33·D37·D40, 261205-12·261207-32·261207-37) — 본 화면에서 넘어온 파일·폴더를 펼친다.
갈래 판정(명함·사진·문서 — `classify`)은 새 명함 추가 단계 창 2단계가 쓴다(명함 SOT §5.36).

Qt 없음 · 배경 스레드에서 부른다(`widgets/bizcard_add_dialog.ExpandWorker`·`bizcard_add_wizard.AnalyzeWorker`). 판정은 모두 이 PC 안(명함 SOT §2.1 의 1) —
그림은 사진 모드 종류 자동 태그와 같은 판정(`photo_tags.text_stats_ok`·`classify_text`, 태그 SOT §5.7), 읽은 글은 버린다.
★ 경로·글은 로그·예외 메시지에 싣지 않는다(§2.1 의 3).
"""
from __future__ import annotations

import os

from viewer.bizcard import importer as IM
from viewer.bizcard import multisplit as MS

CARD, PHOTO, DOC = "card", "photo", "doc"
EXTS = tuple(IM.IMG_IN) + (".pdf",)          # 명함 OCR 관리가 읽는 것(= bizcard_new_dialog.READ_EXTS) — 새 명함 추가
PHOTO_EXTS = tuple(IM.IMG_IN)                # 주소록에 사진 추가 — 그림 파일만(PDF·문서는 받지 않음, D40)
SKIP_DIRS = (IM.OUT_DIR, MS.MULTI_DIR, IM.PDF_DIR)   # 명함 폴더 안 하위(정리본·나눈 원본·원본 PDF) — 펼치기에서 뺀다
CARD_PT_MAX = 300.0      # PDF 첫 쪽 긴 변(pt)이 이 이하면 명함 크기(90 mm ≈ 255 pt — 스캐너 명함 PDF)
CARD_PAGES_MAX = 2       # 명함은 앞·뒷면까지 — 넘으면 문서
CLASSIFY_DPI = 110       # 글자층 없는 PDF 첫 쪽을 그림으로 그려 판정할 때
TEXT_WORDS_MIN = 4       # 글자층 글이 이만큼은 있어야 글로 판정(적으면 그림으로 그려 판정)


def expand(paths, stop=lambda: False, exts=EXTS) -> tuple:
    """파일·폴더 → (받는 파일들(차례 그대로·겹침 없음), 받지 않는 파일 수). 폴더는 하위까지, `SKIP_DIRS` 이름의 하위는 뺀다.
    exts = 받는 확장자(새 명함 추가 `EXTS`, 주소록에 사진 추가 `PHOTO_EXTS` — D40). 숨은 파일(`.` 머리)은 늘 뺀다."""
    out, seen, skipped = [], set(), 0
    exts = tuple(e.lower() for e in exts)

    def add(f):
        nonlocal skipped
        if os.path.basename(f).startswith("."):
            return
        if os.path.splitext(f)[1].lower() not in exts:
            skipped += 1
            return
        k = os.path.normcase(os.path.abspath(f))
        if k not in seen:
            seen.add(k)
            out.append(os.path.abspath(f))
    for p in paths or []:
        if stop():
            break
        p = str(p)
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                if stop():
                    break
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for n in sorted(names):
                    add(os.path.join(root, n))
        elif os.path.isfile(p):
            add(p)
    return out, skipped


def _ocr_im(im) -> str:
    """종류 판정 OCR — 사진 모드 `photo_tags.ocr_text` 와 같은 크기·언어(그림을 받는 판)."""
    from viewer import photo_tags as PT
    from viewer.study import ocr
    im = im.copy()
    im.thumbnail((PT.OCR_SIDE, PT.OCR_SIDE))
    res = ocr.ocr_image(im.convert("RGB"), lang=ocr.resolve_lang(ocr.default_lang()), dpi=150.0)
    return res.get("text") or ""


ROT_TRY = (0, 180, 90, 270)   # 돌아간 명함(명함 SOT §5.33 ③, 261207-19) — 0도가 명함·문서가 아니면 차례로 돌려 다시 읽는다


def _rot_kind(im, ocr):
    """그림 하나를 0도 → 180·90·270도로 읽어 갈래 — 한 각도라도 명함이면 명함, 0도가 문서면 문서(돌리지 않음),
    끝까지 아니면 None. OCR 이 없거나 실패하면 예외를 그대로(부른 쪽이 사진으로)."""
    from viewer import photo_tags as PT
    for ang in ROT_TRY:
        k = PT.classify_text((ocr or _ocr_im)(im.rotate(ang, expand=True) if ang else im))
        if k == PT.CARD:
            return CARD
        if ang == 0 and k in (PT.DOCUMENT, PT.RECEIPT):
            return DOC
    return None


def _img_kind(im, ocr) -> str:
    """PIL 그림 → 갈래. 글이 없어 보이면 사진, 있으면 OCR 글로 명함·문서(영수증·서류)·사진.
    (261207-19) 명함 꼴을 찾으면 첫 조각을 펴서 먼저 읽고, 어느 쪽이든 돌려 읽는다(`ROT_TRY`) — 누운 명함·여러 장 사진."""
    from viewer import photo_tags as PT
    try:
        quads = MS.find_cards(im)
    except Exception:
        quads = []
    sm = im.copy()
    sm.thumbnail((256, 256))
    if not quads and not PT.text_stats_ok(*PT.text_stats(sm.convert("RGB"))):
        return PHOTO                                    # 명함 꼴도 없고 글도 없어 보임(어두운 바닥의 명함 사진은 밝기 문턱을 못 넘는다)
    try:
        if quads and _rot_kind(MS.crop(im, quads[0]), ocr) == CARD:
            return CARD
        return _rot_kind(im, ocr) or PHOTO
    except Exception:                                   # OCR 이 없거나 실패 — 사진(사람이 표에서 고친다)
        return PHOTO


def _pdf_kind(path, ocr) -> tuple:
    from viewer import photo_tags as PT
    import fitz
    with fitz.open(path) as d:
        if d.needs_pass:
            return DOC, max(1, d.page_count)
        n = d.page_count
        if n <= 0:
            return PHOTO, 0
        pg = d[0]
        if max(pg.rect.width, pg.rect.height) <= CARD_PT_MAX and n <= CARD_PAGES_MAX:
            return CARD, n
        text = pg.get_text() or ""
        if len(PT._WORD.findall(text)) >= TEXT_WORDS_MIN:
            k = PT.classify_text(text)
            if k == PT.CARD:
                return (CARD if n <= CARD_PAGES_MAX else DOC), n
            if k in (PT.DOCUMENT, PT.RECEIPT):
                return DOC, n
        from PIL import Image
        pix = pg.get_pixmap(dpi=CLASSIFY_DPI)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples) if pix.n < 4 else \
            Image.frombytes("RGBA", (pix.width, pix.height), pix.samples).convert("RGB")
    k = _img_kind(im, ocr)
    if k == CARD and n > CARD_PAGES_MAX:
        k = DOC
    return k, n


def classify(path, ocr=None) -> tuple:
    """파일 → (갈래, 쪽 수). 그림은 1쪽. `ocr` = 그림 → 글(검사가 바꿔 끼운다, 없으면 이 PC 의 OCR)."""
    path = str(path)
    if path.lower().endswith(".pdf"):
        try:
            return _pdf_kind(path, ocr)
        except Exception:
            return DOC, 1
    try:
        im = MS.open_image(path)                        # 보이는 방향·HEIC 도
    except Exception:
        return PHOTO, 1
    return _img_kind(im, ocr), 1

