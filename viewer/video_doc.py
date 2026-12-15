"""동영상 문서 — 사진 문서와 같은 겉면의 포스터 한 장 (동영상 보기 SOT §4.2·§4.3, 261211-103 P1).

- 본문·썸네일 줄·책갈피창은 동영상을 **사진처럼 한 장**으로 다룬다 — 넘김·확대·즐겨찾기·최근·고름 맞추기를 그대로 얻는다.
  쪽의 그림은 포스터(`video_io.poster`), 재생은 P2 에서 그 위에 겹을 올린다.
- 그림을 풀어 주는 길은 사진과 하나(`photo_doc.decoded` → `_decode` 가 동영상이면 `poster_pil`) — 메인에서는 풀지 않고
  배경 해독(`set_decode_requester`)에 맡긴다(응답성 SOT §6). 크기만 재는 `info` 는 결과를 들고 있다(`INFO_KEEP`).
- **사진의 그림 작업(방향 저장·크롭·OCR·꾸밈·변환…)은 동영상에 닿지 않는다**(§4.9) — `is_video` 문서는 `_photo_is_video` 로
  가려 꾸밈 막대·그림 작업을 끄고, 경로 판정 `_is_photo_path`(그림) 는 동영상을 고르지 않는다.
- 클라우드 전용 동영상은 열지 않는다(§4.7) — 크기를 모르면 `DEFAULT_SIZE` 자리에 '클라우드에만 있음' 안내 쪽.
"""
from __future__ import annotations

import os
import threading
from collections import OrderedDict
from pathlib import Path

import fitz

from viewer import video_io
from viewer.i18n import tr
from viewer.pdf_doc import GLOBAL_PAGE_CACHE, PageCache, RenderedPage
from viewer.photo_doc import BrokenPhotoDocument, PhotoDocument, _tag, _view_rotation

INFO_KEEP = 256                 # 들고 있는 정보 수(경로·크기·수정 시각 열쇠) — 폴더 하나 넉넉히
DEFAULT_SIZE = (1920, 1080)     # 크기를 모를 때(클라우드 전용·ffmpeg 없음)의 쪽 크기
BAD_REASON = "video_bad"        # 열 수 없는 동영상의 알림 쪽 까닭(photo_doc.broken_reason_text)

_INFO: "OrderedDict[tuple, object]" = OrderedDict()
_LOCK = threading.Lock()


def _key(path):
    st = os.stat(str(path))
    return (os.path.normcase(os.path.abspath(str(path))), st.st_size, st.st_mtime_ns)


def info(path, allow_download: bool = False):
    """동영상 정보(`video_io.VideoInfo`) — 한 번 읽은 것은 들고 있다. 클라우드 전용이면 VideoCloudOnly, ffmpeg 없으면 VideoToolMissing.
    261211-112(§6.1): 읽기(ffmpeg, 느린 드라이브면 길다)는 **배경**에서 먼저 한다 — 본문 열기는 `VideoWarmWorker`, 슬라이드쇼는 `prefetch`.
    못 읽은 것(OSError)도 들고 있다 — 메인이 같은 파일을 다시 읽으며 기다리지 않게."""
    k = _key(path)
    with _LOCK:
        got = _INFO.get(k)
        if got is not None:
            _INFO.move_to_end(k)
            if isinstance(got, BaseException):
                raise got
            return got
    try:
        got = video_io.probe(path, allow_download=allow_download)
    except video_io.VideoCloudOnly:
        raise
    except OSError as e:
        got = e
    with _LOCK:
        _INFO[k] = got
        while len(_INFO) > INFO_KEEP:
            _INFO.popitem(last=False)
    if isinstance(got, BaseException):
        raise got
    return got


def info_cached(path):
    """들고 있는 정보만(읽지 않는다 — 메인에서 부른다). 없거나 못 읽은 것이면 None."""
    try:
        k = _key(path)
    except OSError:
        return None
    with _LOCK:
        got = _INFO.get(k)
    return None if isinstance(got, BaseException) else got


def info_ready(path) -> bool:
    """메인이 `VideoDocument` 를 곧바로 만들어도 ffmpeg 를 기다리지 않나 — 들고 있거나·클라우드 전용(읽지 않음)·없는 파일."""
    try:
        k = _key(path)
    except OSError:
        return True
    with _LOCK:
        if k in _INFO:
            return True
    return video_io._cloud_only(path)


def _warm(path) -> None:
    try:
        info(path)
    except Exception:
        pass


def prefetch(paths) -> None:
    """261211-112: 곧 열 동영상들의 정보를 배경 데몬 스레드에서 미리(슬라이드쇼 앞뒤 — 넘길 때 메인이 ffmpeg 를 기다리지 않게)."""
    todo = [str(p) for p in paths if p and video_io.is_video(str(p)) and not info_ready(p)]
    if todo:
        threading.Thread(target=lambda: [_warm(p) for p in todo], name="polyvid-prefetch", daemon=True).start()


def _warm_worker_class():
    from PyQt6.QtCore import QObject, pyqtSignal

    class VideoWarmWorker(QObject):
        """261211-112(응답성 SOT §4.9 와 같은 꼴): 본문에 열 처음 보는 동영상의 정보를 배경에서 — `workers.WarmReadWorker` 와 같은 신호."""
        done = pyqtSignal(int)
        finished = pyqtSignal()

        def __init__(self, path: str, token: int):
            super().__init__()
            self.path, self.token = str(path), int(token)

        def run(self):
            try:
                _warm(self.path)
            finally:
                try:
                    self.done.emit(self.token)
                finally:
                    self.finished.emit()
    return VideoWarmWorker


_VWW = None


def VideoWarmWorker(path, token):
    global _VWW
    if _VWW is None:
        _VWW = _warm_worker_class()
    return _VWW(path, token)


def fmt_duration(s: float) -> str:
    """62.5 → '1:02' · 3725 → '1:02:05' · 0.9 → '0:00'."""
    s = int(max(0.0, float(s or 0)))                  # 내림 — 0.9초 동영상이 '0:01' 로 늘어 보이지 않게
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return "%d:%02d:%02d" % (h, m, sec) if h else "%d:%02d" % (m, sec)


def poster_pil(path, box: int):
    """본문 그림(배경에서 부른다 — photo_doc._decode) — 긴 변 ≤ box 의 RGB 포스터. 못 만들면 OSError."""
    from io import BytesIO
    from PIL import Image
    data = video_io.poster(path, box=max(16, int(box)))
    with Image.open(BytesIO(data)) as im:
        return im.convert("RGB")


def _placeholder(box: int, w: int = 16, h: int = 9):
    from PyQt6.QtGui import QColor, QImage
    k = box / float(max(w, h))
    img = QImage(max(1, int(w * k)), max(1, int(h * k)), QImage.Format.Format_RGB32)
    img.fill(QColor(70, 70, 70))
    return img


def badge(img, duration_s: float, cc: bool = False):
    """§4.3 썸네일 오른쪽 아래 '▶ 0:12' — 사진과 구별. 그림에 직접 그린다(캐시 JPEG 에 함께 남는다).
    `cc` — 같은 이름 자막이 있으면 뒤에 ' CC'(261211-110, §4.14 — 캐시 키에 자막 있음이 들어간다)."""
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath
    if img is None or img.isNull():
        return img
    img = img.convertToFormat(img.Format.Format_RGB32)
    text = "▶ " + fmt_duration(duration_s) if duration_s else "▶"
    if cc:
        text += " CC"
    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        f = QFont()
        f.setPixelSize(max(9, int(min(img.width(), img.height()) * 0.14)))
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        pad = max(2, f.pixelSize() // 4)
        tw, th = fm.horizontalAdvance(text) + pad * 2, fm.height() + pad
        r = QRectF(img.width() - tw - pad, img.height() - th - pad, tw, th)
        path = QPainterPath()
        path.addRoundedRect(r, th / 3.0, th / 3.0)
        p.fillPath(path, QColor(0, 0, 0, 160))
        p.setPen(QColor(255, 255, 255))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), text)
    finally:
        p.end()
    return img


def thumb_qimage(path, box: int):
    """§4.3 썸네일(배경에서 부른다 — photo_strip.load_thumb) — 포스터 + 길이 표. ffmpeg 가 없거나 못 읽으면 회색 자리 + ▶."""
    from PyQt6.QtGui import QImage
    dur = 0.0
    try:
        img = QImage.fromData(video_io.poster(path, box=box))
        try:
            dur = info(path).duration_s
        except Exception:
            dur = 0.0
    except Exception:
        img = QImage()
    ph = img.isNull()
    if ph:
        img = _placeholder(box)
    img = badge(img, dur, video_io.has_subs(path))
    if ph:
        img.setText("polyvid_placeholder", "1")     # photo_strip.load_thumb 가 캐시에 남기지 않는다(ffmpeg 가 생기면 다시)
    return img


class VideoDocument(PhotoDocument):
    """동영상 한 개 — 쪽 하나(포스터). `is_video` 로 사진의 그림 작업을 끈다(§4.9)."""

    is_video = True

    def __init__(self, file_path, cache: PageCache | None = None):
        self.path = Path(file_path)
        self.cloud = False
        self.info = None
        w, h = DEFAULT_SIZE
        try:
            self.info = info(self.path)
            if self.info.width > 0 and self.info.height > 0:
                w, h = self.info.width, self.info.height
        except video_io.VideoCloudOnly:
            self.cloud = True
        except video_io.VideoToolMissing:
            pass
        except OSError as e:
            raise ValueError(str(e)) from e
        self.rotation = _view_rotation(self.path)          # 보기 회전(사진과 같은 사이드카) — 파일은 바꾸지 않는다
        if self.rotation in (90, 270):
            w, h = h, w
        self.crop = None                                   # 보기 크롭은 사진 전용(§4.9)
        self.full_size = (int(w), int(h))
        self.size = (max(1, int(w)), max(1, int(h)))
        self.doc = fitz.open()
        self.doc.new_page(width=float(w), height=float(h))
        self.cache = cache or GLOBAL_PAGE_CACHE
        self._cache_tag = "video|%s|r%d" % (_tag(self.path), self.rotation)

    def _render(self, factor: float, cache: bool) -> RenderedPage:
        if not self.cloud:
            return super()._render(factor, cache)
        from PyQt6.QtCore import QRectF, Qt
        from PyQt6.QtGui import QColor, QFont, QImage, QPainter
        w, h = self.size
        tw, th = max(1, round(w * factor)), max(1, round(h * factor))
        tw += (-tw) % 4
        img = QImage(tw, th, QImage.Format.Format_RGB888)
        img.fill(QColor(60, 60, 60))
        p = QPainter(img)
        try:
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            s = th / float(h)
            f = QFont(); f.setPixelSize(max(8, int(64 * s))); f.setBold(True)
            p.setFont(f); p.setPen(QColor(230, 230, 230))
            p.drawText(QRectF(0, th * 0.30, tw, th * 0.14), int(Qt.AlignmentFlag.AlignCenter), tr("클라우드에만 있는 동영상"))
            f.setBold(False); f.setPixelSize(max(7, int(40 * s))); p.setFont(f)
            p.drawText(QRectF(0, th * 0.46, tw, th * 0.1), int(Qt.AlignmentFlag.AlignCenter), self.path.name)
            p.setPen(QColor(190, 190, 190))
            p.drawText(QRectF(tw * 0.08, th * 0.58, tw * 0.84, th * 0.16),
                       int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                       tr("목록·썸네일에서는 내려받지 않습니다. ▶ 를 누르면 내려받을지 묻습니다."))   # 261211-112: -105 뒤 동작
        finally:
            p.end()
        return RenderedPage(width=tw, height=th, samples=bytes(img.constBits().asarray(img.sizeInBytes())),
                            page_rect=(0.0, 0.0, float(w), float(h)))


def info_line(doc) -> str:
    """§4.6 본문 왼쪽 끝 정보 한 줄 — '이름 · 1:23 · 1920×1080 · HEVC HDR · 60fps · 2026-12-01 10:20 · iPhone 15'.
    열 때 읽은 정보(`VideoDocument.info`)만 쓴다 — 메인에서 파일을 다시 읽지 않는다."""
    parts = [Path(str(doc.path)).name]
    if getattr(doc, "cloud", False):
        return parts[0] + " · " + tr("클라우드에만 있음")
    i = getattr(doc, "info", None)
    if i is None:
        return parts[0]
    if i.duration_s:
        parts.append(fmt_duration(i.duration_s))
    if i.width and i.height:
        parts.append("%d×%d" % (i.width, i.height))
    codec = {"hevc": "HEVC", "h264": "H.264", "prores": "ProRes", "av1": "AV1", "vp9": "VP9"}.get(i.vcodec, i.vcodec.upper())
    if codec:
        parts.append(codec + (" HDR" if i.hdr else ""))
    if i.fps:
        parts.append("%gfps" % round(i.fps, 2))
    if i.created:
        parts.append(i.created[:16])
    if i.model or i.make:
        parts.append(i.model or i.make)               # 아이폰은 model 만으로 충분('iPhone 15')
    return " · ".join(parts)


def open_video(file_path, cache: PageCache | None = None):
    """photo_doc.open_document 의 동영상 갈래 — 열 수 없으면 알림 쪽(`BAD_REASON`)."""
    try:
        return VideoDocument(file_path, cache)
    except (ValueError, OSError):
        return BrokenPhotoDocument(file_path, BAD_REASON, cache)
