# -*- coding: utf-8 -*-
"""261205-33·-44(디자인 SOT §2.26): 바탕색 — 화면에 보이는 PDF 쪽의 바탕·글 색.

고르는 값 넷(`CHOICES`, 메뉴 차례): `auto`(앱 테마가 다크면 `dark`) · `default`(흰색 — 기본) · `sepia` · `dark`(검은색).
그리는 값 셋(`MODES`): `default`(흰 종이 그대로) · `sepia` · `dark`. 화면 렌더(`PdfDocument.render`·`render_scaled`·`render_thumbnail`,
본문 끼운 쪽)만 바꾼다 — 스크린샷·인쇄·저장·변환·OCR 은 `get_pixmap` 을 따로 불러 흰 종이 그대로.
그림 자리는 바꾸기 전 색으로 되돌린다(스캔 쪽은 함께 바꾼다 — `PAGE_SCAN_FRAC`).
"""
from __future__ import annotations

import fitz

MODES = ("default", "sepia", "dark")              # 그리는 값
CHOICES = ("auto",) + MODES                         # 261205-44: 고르는 값(설정 page_color·presentation_page_color)

PAGE_SEPIA_INK = 0x5B4636
PAGE_SEPIA_PAPER = 0xF4ECD8
PAGE_DARK_INK = 0xDDDDDD
PAGE_DARK_PAPER = 0x1E1E1E
PAGE_SCAN_FRAC = 0.6          # 그림 하나가 쪽 넓이의 이만큼 이상이면 스캔 쪽 — 함께 바꾼다

_TINT = {"sepia": (PAGE_SEPIA_INK, PAGE_SEPIA_PAPER), "dark": (PAGE_DARK_INK, PAGE_DARK_PAPER)}

_screen = "default"           # 본화면 바탕색(앱이 정한다 — 설정 `page_color`·테마)
_version = 0                  # 바뀔 때마다 늘림 — 그림을 들고 있는 쪽이 다시 그릴지 안다


def norm(mode) -> str:
    return mode if mode in MODES else "default"


def screen() -> str:
    return _screen


def version() -> int:
    return _version


def set_screen(mode) -> bool:
    """본화면 바탕색을 정한다. 바뀌었으면 True."""
    global _screen, _version
    m = norm(mode)
    if m == _screen:
        return False
    _screen = m
    _version += 1
    return True


def norm_choice(choice) -> str:
    """261205-44: 고르는 값 — 모르는 값·옛 `None`(-33 의 '고르기 전')은 `default`(흰색, 테마 무관)."""
    return choice if choice in CHOICES else "default"


def resolve(pref, dark_theme: bool) -> str:
    """고른 값과 앱 테마로 그리는 값 — `auto` 만 테마를 따른다(261205-44: 기본은 테마와 상관없이 흰색)."""
    c = norm_choice(pref)
    if c == "auto":
        return "dark" if dark_theme else "default"
    return c


def apply(pix, page, mat, mode) -> None:
    """렌더한 픽스맵(RGB, 알파 없음)의 색을 제자리에서 바꾼다. 그림 자리는 원래 색으로 되돌린다."""
    mode = norm(mode)
    if mode == "default" or pix is None or pix.alpha or pix.n < 3:
        return
    ink, paper = _TINT[mode]
    keep = []
    try:
        area = max(1.0, abs(page.rect))
        to_pix = page.rotation_matrix * mat
        bound = pix.irect
        for info in page.get_image_info():
            r = fitz.Rect(info.get("bbox") or ())
            if r.is_empty or r.is_infinite:
                continue
            if abs(r & page.rect) >= PAGE_SCAN_FRAC * area:
                continue                                   # 스캔 쪽 — 함께 바꾼다
            ir = (r * to_pix).irect & bound
            if ir.is_empty:
                continue
            keep.append(_sub(pix, ir))
    except Exception:
        keep = []
    pix.tint_with(ink, paper)
    for sub in keep:
        try:
            pix.copy(sub, sub.irect)
        except Exception:
            pass


def _sub(pix, ir):
    """pix 의 ir 부분만 복사한 작은 픽스맵(같은 좌표계)."""
    sub = fitz.Pixmap(pix.colorspace, ir, False)
    sub.copy(pix, ir)
    return sub


def tag(mode) -> str:
    """렌더 캐시 꼬리표 — 기본이면 빈 문자열(종전 키 그대로)."""
    m = norm(mode)
    return "" if m == "default" else "|pc" + m
