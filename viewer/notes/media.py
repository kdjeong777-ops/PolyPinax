# -*- coding: utf-8 -*-
"""노트 넣기 도우미 — 그림 줄이기·저장 꼴·쪽 그림·AI 요약 파일 읽기 (노트 SOT §9, 261211-57 P3).

여기 함수는 모두 **배경 줄**(NotesQueue)에서 부른다 — 큰 그림 줄이기·PNG 굽기·PDF 쪽 그리기·docx 읽기가
메인을 세우지 않게(응답성 SOT §4). QImage 는 GUI 가 아닌 일이라 배경에서 써도 된다.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PyQt6.QtGui import QImage

from viewer.notes.const import NOTE_IMG_MAX_PX, NOTE_PAGE_DPI, NOTE_IMG_CACHE_MAX_BYTES

MEDIA_SCHEME = "note-media"
SRC_MIME = "application/x-polypdf-text-src"      # 앱 안 복사가 함께 싣는 출처 {"file","page"}(§9.1, 0부터 쪽)
IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff", ".heic", ".heif")
SUMMARY_EXT = (".txt", ".md", ".markdown", ".html", ".htm", ".docx")
MEDIA_RE = re.compile(r'note-media:([0-9a-f]{40})')


def media_url(sha: str) -> str:
    return "%s:%s" % (MEDIA_SCHEME, sha)


def shas_in(html: str) -> list:
    return list(dict.fromkeys(MEDIA_RE.findall(html or "")))


def is_image(path: str) -> bool:
    return str(path).lower().endswith(IMG_EXT)


def load_image_file(path: str) -> QImage:
    """사진 파일 → QImage. HEIC 처럼 Qt 가 못 읽는 꼴은 사진 모드의 읽기 길(Pillow)을 빌린다."""
    img = QImage(str(path))
    if not img.isNull():
        return img
    try:
        from PIL import Image
        from viewer import photo_io                     # 261211-73 K17: 사진 모드와 같은 HEIC 해독(pi_heif) — 종전 pillow_heif 는 깔리지 않아 늘 실패
        if photo_io.is_heif(path):
            photo_io.heif_ready()
        with Image.open(str(path)) as im:
            im = im.convert("RGBA")
            data = im.tobytes("raw", "RGBA")
            q = QImage(data, im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888)
            return q.copy()
    except Exception:
        return QImage()


def encode(img: QImage) -> tuple:
    """긴 변 `NOTE_IMG_MAX_PX` 로 줄이고(원본이 클 때만) 굽는다 — 투명이 있으면 PNG, 아니면 PNG/JPEG 중 작은 것.
    반환 (bytes, ext, w, h, sha)."""
    if img.isNull():
        raise ValueError("empty image")
    if max(img.width(), img.height()) > NOTE_IMG_MAX_PX:
        img = img.scaled(NOTE_IMG_MAX_PX, NOTE_IMG_MAX_PX, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)

    def bake(fmt, q=-1):
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, fmt, q)
        buf.close()
        return bytes(ba)

    data, ext = bake("PNG"), "png"
    if not img.hasAlphaChannel():
        j = bake("JPG", 88)
        if j and len(j) < len(data) * 0.7:
            data, ext = j, "jpg"
    return data, ext, img.width(), img.height(), hashlib.sha1(data).hexdigest()


def write_media(folder: Path, data: bytes, ext: str, sha: str) -> Path:
    """내용 해시 이름 — 같은 그림은 한 번만(§3.1). 임시 파일 + os.replace(중간에 끊겨도 반쪽 파일이 남지 않게)."""
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / ("%s.%s" % (sha, ext))
    if p.exists() and p.stat().st_size == len(data):
        return p
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, p)
    return p


def find_media(folder: Path, sha: str):
    for ext in ("png", "jpg"):
        p = folder / ("%s.%s" % (sha, ext))
        if p.exists():
            return p
    return None


def fit_img(img: QImage, max_w: int) -> QImage:
    """화면 폭에 맞춘 줄인 그림(§13.1 — 원본 바이트를 들고 있지 않음). `max_w` 0 이면 그대로."""
    if max_w and img.width() > max_w:
        return img.scaledToWidth(int(max_w), Qt.TransformationMode.SmoothTransformation)
    return img


def load_media(folder: Path, shas, cap: int = NOTE_IMG_CACHE_MAX_BYTES, max_w: int = 0) -> dict:
    """노트를 열 때 그 노트의 그림을 미리 읽는다 — 화면 폭(`max_w`)에 맞춰 줄이고, 합이 `cap` 을 넘는 그림은 건너뛴다
    (나머지는 자리표시, §13.1 — 261211-67 K9: 종전엔 상한에서 읽기를 멈췄다). 반환 {sha: QImage}."""
    out, used = {}, 0
    for sha in dict.fromkeys(shas):
        p = find_media(folder, sha)
        if p is None:
            continue
        img = QImage(str(p))
        if img.isNull():
            continue
        img = fit_img(img, max_w)
        b = img.sizeInBytes()
        if used + b > cap:
            continue
        out[sha] = img
        used += b
    return out


def render_page(path: str, page: int, dpi: int = NOTE_PAGE_DPI) -> QImage:
    """PDF 한 쪽 → QImage(§9.3). 배경에서만."""
    import fitz
    doc = fitz.open(str(path))
    try:
        pix = doc[int(page)].get_pixmap(dpi=dpi, alpha=False)
        fmt = QImage.Format.Format_RGB888
        return QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()
    finally:
        doc.close()


def _decode_text(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp949", "replace")                # 한국어 메모장 옛 꼴(§9.6)


def read_summary(path: str) -> tuple:
    """AI 요약 파일 → (꼴, 내용). 꼴: 'text'·'markdown'·'html'. docx 는 문단·제목·목록만 HTML 로(§9.6)."""
    ext = Path(path).suffix.lower()
    if ext == ".docx":
        import docx
        from html import escape
        d = docx.Document(str(path))
        parts, in_list = [], False
        for para in d.paragraphs:
            t = para.text.strip()
            if not t:
                continue
            st = (para.style.name or "").lower() if para.style is not None else ""
            if "list" in st:
                if not in_list:
                    parts.append("<ul>"); in_list = True
                parts.append("<li>%s</li>" % escape(t))
                continue
            if in_list:
                parts.append("</ul>"); in_list = False
            if st.startswith("heading 1") or st == "title":
                parts.append("<h3>%s</h3>" % escape(t))
            elif st.startswith("heading"):
                parts.append("<h4>%s</h4>" % escape(t))
            else:
                parts.append("<p>%s</p>" % escape(t))
        if in_list:
            parts.append("</ul>")
        return "html", "".join(parts)
    raw = Path(path).read_bytes()
    txt = _decode_text(raw)
    if ext in (".md", ".markdown"):
        return "markdown", txt
    if ext in (".html", ".htm"):
        return "html", txt
    return "text", txt
