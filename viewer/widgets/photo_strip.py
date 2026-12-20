# -*- coding: utf-8 -*-
"""사진 썸네일 줄 — 사진 모드에서 쪽 썸네일 자리에 (사진 보기 SOT 4.3·§6.3, D3·D9, 261104-2).

- 원천: 책갈피창에서 사진을 여럿 고르면 그 사진들, 하나면 그 폴더 전체(D3) — 앱이 `set_paths` 로 넣는다.
- 썸네일 그림은 **배경 워커 하나**가 Pillow 로 줄여 읽는다(`photo_io.read_scaled` — 해독 중 GIL 을 놓는다, 응답성 SOT §6).
  보이는 칸부터, 스크롤하면 그 자리부터 다시(앞 일은 세대 토큰으로 버린다 — 응답성 SOT §4 ①·⑦).
- 캐시(D9): 사용자 데이터 폴더 `photo_thumbs\\` 에 작은 JPEG — 키 = 경로·크기·수정시각·썸네일 크기. 사진 폴더에는 아무것도 쓰지 않는다.
  두 번째부터는 디스크 캐시를 읽는다(같은 사진을 두 번 줄여 읽지 않는다 — 응답성 SOT §4.5).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from PyQt6.QtCore import QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QPixmap
from PyQt6.QtWidgets import QAbstractItemView, QListView, QListWidget, QListWidgetItem

from viewer.i18n import tr

THUMB_BOX = 256                 # 줄여 읽는 긴 변(고해상도 화면 2배) — 캐시 키에 들어간다
CACHE_DIRNAME = "photo_thumbs"
CACHE_QUALITY = 82
CACHE_VERSION = 2               # 캐시 그림을 만드는 규칙이 바뀌면 올린다(2 = 색 관리 sRGB, 261104-2)
CACHE_MAX_BYTES = 300 * 1024 * 1024     # D9 용량 상한 — 넘으면 오래 안 쓴 것부터 지운다(썸네일 약 2만 장)
_PRUNED = {"done": False}
RESCAN_MS = 150                 # 스크롤이 멈추면 그 자리부터 다시 고른다
FILL_SLICE_MS = 25              # 칸을 넣는 한 덩이의 시간 상한(응답성 SOT §4 ⑥ — 사진 수만 장을 한 번에 만들면 창이 선다, 261211-215)
FILL_INTERVAL_MS = 10
KEY_ACTIVATE_MS = 120           # 키(↑↓·PageUp/Down·Home/End)로 고른 칸을 본문에 — 꾹 누르면 멈춘 칸만(261104-3 사용자 보고)
_PATH_ROLE = Qt.ItemDataRole.UserRole
_INFO_ROLE = Qt.ItemDataRole.UserRole + 1         # 칸 글에 쓰는 값(날짜·크기·용량) — 보기설정을 바꾸면 다시 잇는다(4.38)


def cache_dir() -> Path:
    from viewer.settings_store import settings_dir
    return settings_dir() / CACHE_DIRNAME


def cache_key(path: str, box: int = THUMB_BOX) -> str | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    raw = "%s|%d|%d|%d|v%d" % (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns, box, CACHE_VERSION)
    from viewer import video_io
    import threading                                           # 261211-112: 메인(본문 임시 그림 `photo_doc._provisional`)에서는 폴더를 훑지 않는다
    scan = threading.current_thread() is not threading.main_thread()
    if video_io.is_video(path) and video_io.has_subs(path, scan=scan):   # 261211-110(동영상 보기 SOT §4.14): 'CC' 표가 든 썸네일은 따로
        raw += "|cc"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def load_thumb(path: str, box: int = THUMB_BOX, cloud: bool = False) -> QImage:
    """캐시에 있으면 읽고, 없으면 줄여 읽어 캐시에 남긴다 — 배경 스레드에서 부른다(QImage 만 쓴다).
    `cloud` — 클라우드에만 있는 사진(사진 보기 SOT §4.37, 261201-10): 원본을 열지 않는다(열면 통째로 내려받는다) —
    우리 캐시 → Windows 썸네일 캐시만(`photo_io.shell_thumb_cached`), 둘 다 없으면 빈 그림. 셸 그림은 우리 캐시에 남기지 않는다."""
    key = cache_key(path, box)
    f = (cache_dir() / (key + ".jpg")) if key else None
    if f is not None and f.is_file():
        img = QImage(str(f))                              # 작은 JPEG — 짧다
        if not img.isNull():
            try:
                os.utime(f)                               # 쓴 때를 새로 — 용량 상한은 오래 안 쓴 것부터 지운다
            except OSError:
                pass
            return img
    if cloud:
        from viewer.photo_io import shell_thumb_cached
        return shell_thumb_cached(path, box)
    from viewer import video_io
    if video_io.is_video(path):                            # 261211-103(동영상 보기 SOT §4.3): 포스터 + '▶ 길이'
        from viewer.video_doc import thumb_qimage
        img = thumb_qimage(path, box)
    else:
        from viewer.photo_io import read_scaled
        img, _w, _h = read_scaled(path, box, auto_transform=True)
    if f is not None and not img.isNull() and not img.text("polyvid_placeholder"):   # 자리표시는 남기지 않는다(다음에 다시)
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            if img.save(str(tmp), "JPG", CACHE_QUALITY):
                os.replace(tmp, f)
        except OSError:
            pass
    return img


def prune_cache(max_bytes: int = CACHE_MAX_BYTES) -> int:
    """캐시 폴더가 상한을 넘으면 오래 안 쓴 것(수정 시각 — 읽을 때 새로 찍는다)부터 지운다. 지운 개수. 배경에서 부른다."""
    d = cache_dir()
    try:
        files = [(e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(d) if e.is_file() and e.name.endswith(".jpg")]
    except OSError:
        return 0
    total = sum(sz for _m, sz, _p in files)
    if total <= max_bytes:
        return 0
    n = 0
    for _m, sz, p in sorted(files):
        if total <= max_bytes * 0.9:                      # 10% 여유를 두고 멈춘다 — 매번 지우지 않게
            break
        try:
            os.remove(p)
            total -= sz
            n += 1
        except OSError:
            pass
    return n


def _modifying() -> bool:
    """Ctrl·Shift 를 누른 채인가 — 여러 장 고르는 중이면 본문을 바꾸지 않는다."""
    from PyQt6.QtWidgets import QApplication
    m = QApplication.keyboardModifiers()
    return bool(m & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))


def label_text(path, date: str = "", unreadable: bool = False, style=None, w: int = 0, h: int = 0, nbytes: int = 0,
               cloud: bool = False) -> str:
    """칸 아래 글 두 줄 — 보기설정 스타일(사진 보기 SOT 4.38, 기본 윗줄 이름·아랫줄 날짜 — 261104-12·-13 사용자 지시).
    줄이 비면 빈칸 하나(칸 높이가 흔들리지 않게). 열 수 없으면 아랫줄 '열 수 없음', 클라우드에만 있어 그림이 없으면 '클라우드'(§4.37)."""
    from viewer import photo_label as PL
    l1, l2 = (style or PL.BUILTIN_STRIP[PL.DEFAULT])[:2]
    vals = PL.values(path, date, w, h, nbytes)
    first = PL.render(l1, vals) or Path(str(path)).stem
    second = tr("열 수 없음") if unreadable else (tr("클라우드") if cloud else (PL.render(l2, vals) or " "))
    return first + "\n" + second


def boxed(pm: QPixmap, box: QSize) -> QPixmap:
    """썸네일을 칸 그림 자리(box) 가운데에 — 투명 여백으로 늘 같은 크기. 목록은 아이콘의 **실제 크기** 바로 밑에 글을 놓아,
    납작한 그림(181×50 등)이면 글이 위로 붙고 칸 아래가 비었다(261104-8 사용자 보고). 그림 자리를 같게 해 글 자리도 같다."""
    if pm.size() == box:
        return pm
    out = QPixmap(box)
    out.fill(Qt.GlobalColor.transparent)
    from PyQt6.QtGui import QPainter
    p = QPainter(out)
    try:
        p.drawPixmap((box.width() - pm.width()) // 2, (box.height() - pm.height()) // 2, pm)
    finally:
        p.end()
    return out


class PhotoThumbWorker(QObject):
    """썸네일 그림을 배경에서 만든다(사진 보기 SOT §6.6 의무 표 한 행). 보이는 칸이라도 사용자가 고른 것이 아니다 —
    클라우드에만 있는 사진은 열지 않는다(`cloud_only`, §4.37 `BULK`, 261201-10)."""
    done = pyqtSignal(int, str, QImage, int, int, str, object, bool)   # 세대, 경로, 썸네일, 보이는 폭·높이(못 읽으면 0), 날짜, 바이트, 클라우드 전용
    finished = pyqtSignal()

    def __init__(self, gen: int, paths, box: int = THUMB_BOX):
        super().__init__()
        self.gen, self.paths, self.box = gen, list(paths), box
        self._cancel = False

    def request_cancel(self):
        self._cancel = True

    def run(self):
        from viewer import pacing
        from viewer.photo_io import cloud_only, size_and_date
        try:
            for p in self.paths:
                if self._cancel:
                    break
                try:
                    st = os.stat(p)                          # stat 은 내려받지 않는다
                except OSError:
                    st = None
                cloud = bool(st is not None and cloud_only(st))
                try:
                    img = load_thumb(p, self.box, cloud=cloud)
                except Exception:
                    img = QImage()
                if cloud:                                    # 머리도 읽지 않는다(읽으면 통째로 받는다) — 날짜는 파일 날짜
                    import time as _t
                    w = h = 0
                    try:
                        d = _t.strftime("%Y-%m-%d", _t.localtime(st.st_mtime))
                    except (OSError, ValueError, OverflowError):
                        d = ""
                else:
                    w, h, d = size_and_date(p)               # 머리만 — 날짜는 칸 글, 크기는 칸 도움말(261104-12 사용자 지시)
                nb = int(st.st_size) if st is not None else 0
                self.done.emit(self.gen, p, img, int(w), int(h), d or "", int(nb), cloud)
                pacing.pace(self)
            if not self._cancel and not _PRUNED["done"]:
                _PRUNED["done"] = True                    # 실행마다 한 번 — 캐시 용량 상한(D9)
                prune_cache()
        finally:
            from viewer.photo_io import shell_com_release
            shell_com_release()                          # 셸 캐시를 물었으면 이 스레드의 COM 을 끈다(§6.3)
            self.finished.emit()


class PhotoStrip(QListWidget):
    """사진 썸네일 줄 — 한 칸 = 사진 하나, 아래 줄에 이름(확장자 없이)."""
    photoActivated = pyqtSignal(str)
    menuRequested = pyqtSignal(str, object)       # 261104-3(사진 보기 SOT 4.20): 우클릭 — (사진 경로, 전역 위치)
    deleteRequested = pyqtSignal(list)            # 261104-4(사진 보기 SOT 4.25): Del — 고른 사진(없으면 지금 칸)
    nearEnd = pyqtSignal()                        # 261104-9(4.33): 끝에 닿았다(스크롤 맨 아래·마지막 칸·끝에서 더 내림) — 휴대 장치는 다음 폴더를 잇는다
    # 261205-89·90(사진 보기 SOT §6.5, 점검 261205-86 D2 사용자 결정): 그린 아이콘이 이만큼을 넘으면 보이는 곳 ± 한 화면 밖
    #   아이콘은 비운다(칸 글·크기 값은 그대로) — 다시 보이면 디스크 캐시에서 다시 만든다. 종전에는 폴더 전체 아이콘을 들고 있었다.
    #   본문 썸네일 `PageThumbs.ICON_KEEP_MAX` 와 같은 꼴.
    ICON_KEEP_MAX = 150
    ICON_KEEP_SCREENS = 1

    def __init__(self, icon_w: int = 130, parent=None):
        super().__init__(parent)
        self.setObjectName("photoStrip")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.TopToBottom)
        self.setWrapping(False)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(4)
        # 줄바꿈 없음 — 이름은 늘 한 줄(길면 가운데 줄임), 크기는 둘째 줄: 칸 글은 두 줄로 같다. 줄바꿈을 켜면 빈칸·'-' 이 든 이름
        #   (스크린샷 2026-11-04 174958)이 두 줄로 접혀 크기 줄이 밀려 나가 칸마다 2~3줄로 달랐다(261104-8 사용자 보고).
        self.setWordWrap(False)
        # 긴 이름은 가운데를 줄인다(앞·뒤가 보이게) — 끝을 줄이면 같은 앞머리(device_001_2026072…)의 사진이 모두 같아 보였다(4.18, 사용자 보고)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # 261104-3(사용자 지시 '썸네일을 보면서 2개 이상 선택'): Ctrl·Shift+클릭으로 여러 장 — 고르기만 하고 본문은 그대로(4.20)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        # 261104-6(사진 보기 SOT 4.11): 끌어내기 — 파일 URL 로(다른 창의 쪽 썸네일·탐색기·다른 프로그램이 받는다). 이 줄 안에서는 옮기지 않는다
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self._icon_w = icon_w
        self.setIconSize(QSize(icon_w, int(icon_w * 0.75)))
        self._paths: list = []
        self._label_style = None                  # 보기설정(4.38) — None 이면 기본
        self._items: dict = {}
        self._fill_pos = 0                         # `_paths` 에서 칸을 만든 데까지 — 다 찼으면 len(_paths)
        self._want_current: str | None = None      # 아직 칸이 없는 '지금 사진' — 칸이 들어올 때 고른다
        self._user_moved = False                   # 채우는 동안 사용자가 줄을 움직였다 — 자리를 빼앗지 않는다
        self._done: set = set()
        self._iconed: dict = {}                    # 경로 → 칸 — 실제 그림 아이콘을 단 칸(ICON_KEEP_MAX 로 묶는다)
        self._dropped: set = set()                 # 칸 글은 다 됐지만 아이콘을 비운 경로 — 다시 보이면 다시 만든다
        self._gen = 0
        self._worker = None
        self._keep: list = []
        self._placeholder = self._make_placeholder()
        self._rescan = QTimer(self)
        self._rescan.setSingleShot(True)
        self._rescan.setInterval(RESCAN_MS)
        self._rescan.timeout.connect(self._restart_from_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._rescan.start())
        self._fill_timer = QTimer(self)            # 칸 나눠 넣기(261211-215, 사진 보기 SOT §4.3)
        self._fill_timer.setInterval(FILL_INTERVAL_MS)
        self._fill_timer.timeout.connect(self._fill_tick)
        self.verticalScrollBar().sliderPressed.connect(self._on_user_move)
        self.itemClicked.connect(self._on_clicked)
        self.rotation_provider = None             # 경로 → 보기 회전(시계 방향 도) — 앱이 넣는다(4.16 의 photo_rot 를 썸네일에도)
        self.crop_provider = None                 # 경로 → 보기 크롭(회전 0 판 쪽 비율 상자 또는 None) — 앱이 넣는다(4.40)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_menu)
        # 261104-3(사용자 보고 '썸네일을 위아래로 이동할 경우 본화면이 안 바뀜'): 클릭만 이었다 — 지금 칸이 바뀌면(키) 본문도.
        #   앱이 고르는 칸(set_current·set_paths)은 신호를 막아 되먹임이 없다.
        self._key_pick = QTimer(self)
        self._key_pick.setSingleShot(True)
        self._key_pick.setInterval(KEY_ACTIVATE_MS)
        self._key_pick.timeout.connect(self._activate_current)
        self.currentItemChanged.connect(lambda cur, _prev: cur is not None and not _modifying() and self._key_pick.start())

    def _make_placeholder(self) -> QIcon:
        pm = QPixmap(self.iconSize())
        pm.fill(QColor(128, 128, 128, 60))
        return QIcon(pm)

    # ── 바깥에서 ──────────────────────────────────────
    def paths(self) -> list:
        return list(self._paths)

    def set_paths(self, paths, current: str | None = None) -> None:
        """목록을 바꾼다 — 같은 목록이면 지금 사진만 고른다(다시 만들지 않는다).
        목록(`paths()`)은 바로 바뀌고, 칸은 `FILL_SLICE_MS` 만큼씩 나눠 넣는다 — 첫 덩이는 즉시(작은 폴더는 여기서 끝)."""
        paths = [str(p) for p in paths]
        if paths == self._paths:
            self.set_current(current)
            if self.filling() and not self._fill_timer.isActive():
                self._fill_timer.start()         # `stop()` 으로 멈춘 채우기를 잇는다
            return
        self._stop()
        self._fill_timer.stop()
        self._fill_pos = 0
        self._want_current = None
        self._user_moved = False
        self._paths = paths
        self._items = {}
        self._done = set()
        self._iconed = {}
        self._dropped = set()
        self.setUpdatesEnabled(False)
        self.blockSignals(True)                  # 다시 채우는 동안 '지금 칸 바뀜' 을 내지 않는다
        try:
            self.clear()
        finally:
            self.blockSignals(False)
            self.setUpdatesEnabled(True)
        self._fill_slice()
        self.set_current(current)
        if self.filling():
            self._fill_timer.start()
        self._restart_from_visible()

    def filling(self) -> bool:
        """칸을 아직 넣는 중인가."""
        return self._fill_pos < len(self._paths)

    def _fill_slice(self) -> None:
        import time
        end = time.monotonic() + FILL_SLICE_MS / 1000.0
        self.setUpdatesEnabled(False)
        self.blockSignals(True)
        try:
            while self._fill_pos < len(self._paths):
                p = self._paths[self._fill_pos]
                self._fill_pos += 1
                if p not in self._items:
                    self._add_item(p)
                if (self._fill_pos & 0x0F) == 0 and time.monotonic() > end:
                    break
        finally:
            self.blockSignals(False)
            self.setUpdatesEnabled(True)

    def _fill_tick(self) -> None:
        self._fill_slice()
        want = self._want_current
        if want is not None and want in self._items:
            self._want_current = None
            if not self.selectedItems():         # 그사이 사용자가 고른 칸이 있으면 그대로 둔다
                self._pick(self._items[want], scroll=not self._user_moved)
        if not self.filling():
            self._fill_timer.stop()
            self._restart_from_visible()

    def _on_user_move(self) -> None:
        if self.filling():
            self._user_moved = True

    def set_label_style(self, style) -> None:
        """보기설정 스타일([윗줄, 아랫줄] 구문)로 — 읽어 둔 값으로 칸 글만 다시 잇는다(다시 읽지 않는다)."""
        self._label_style = list(style) if style else None
        self.setUpdatesEnabled(False)
        try:
            for p, it in self._items.items():
                info = it.data(_INFO_ROLE) or {}
                it.setText(label_text(p, info.get("date", ""), unreadable=info.get("bad", False), style=self._label_style,
                                      w=info.get("w", 0), h=info.get("h", 0), nbytes=info.get("nbytes", 0),
                                      cloud=info.get("cloud_blank", False)))
        finally:
            self.setUpdatesEnabled(True)

    def _add_item(self, p: str) -> None:
        it = QListWidgetItem(self._placeholder, label_text(p, style=self._label_style))
        it.setData(_PATH_ROLE, p)
        it.setToolTip(Path(p).name)
        it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.addItem(it)
        self._items[p] = it

    def append_paths(self, paths) -> None:
        """끝에 더한다 — 다시 만들지 않는다(휴대 장치에서 한 장씩 받아 오는 동안, 사진 보기 SOT 4.33)."""
        have = set(self._paths) if self.filling() else self._items
        new = [str(p) for p in paths if str(p) not in have]
        if not new:
            return
        if self.filling():
            self._paths.extend(new)              # 남은 채우기가 이어서 넣는다
            return
        self.blockSignals(True)
        try:
            for p in new:
                self._paths.append(p)
                self._add_item(p)
            self._fill_pos = len(self._paths)
        finally:
            self.blockSignals(False)
        self._restart_from_visible()

    def set_current(self, path: str | None) -> None:
        it = self._items.get(str(path)) if path else None
        self._want_current = None
        if it is None:
            if path and self.filling():
                self._want_current = str(path)   # 칸이 들어올 때(`_fill_tick`)
                self.blockSignals(True)
                self.setCurrentItem(None)        # 앞 사진 칸이 '지금' 으로 남지 않게
                self.blockSignals(False)
            return
        self._pick(it)

    def _pick(self, it, scroll: bool = True) -> None:
        """그 칸을 '지금 칸' 으로(신호 없이) — `scroll` 이면 가운데로 보이게."""
        auto = self.hasAutoScroll()
        self.setAutoScroll(auto and scroll)      # 끄지 않으면 '지금 칸' 을 옮길 때 Qt 가 저절로 그리로 움직인다
        self.blockSignals(True)
        if it.isSelected() and len(self.selectedItems()) > 1:
            # 여러 장 골라 둔 채 그중 하나를 열었다 — 고른 것을 지우지 않고 '지금 칸' 만 옮긴다
            from PyQt6.QtCore import QItemSelectionModel
            self.selectionModel().setCurrentIndex(self.indexFromItem(it), QItemSelectionModel.SelectionFlag.NoUpdate)
        else:
            self.setCurrentItem(it)
        self.blockSignals(False)
        self.setAutoScroll(auto)
        if scroll:
            self.scrollToItem(it, QAbstractItemView.ScrollHint.PositionAtCenter)

    def selected_paths(self) -> list:
        """고른 칸의 사진 경로 — 줄 차례대로."""
        sel = {id(x) for x in self.selectedItems()}
        return [p for p in self._paths if id(self._items.get(p)) in sel]

    def stop(self) -> None:
        self._fill_timer.stop()                  # 남은 칸은 같은 목록을 다시 넣을 때 잇는다(`set_paths`)
        self._stop()

    def refresh(self, path: str) -> None:
        """한 사진의 썸네일을 다시 만든다(방향 저장 뒤 — 수정 시각이 바뀌어 캐시 키도 새로, 사진 보기 SOT 4.17)."""
        p = str(path)
        it = self._items.get(p)
        if it is None:
            return
        self._done.discard(p)
        self._dropped.discard(p)
        self._iconed.pop(p, None)
        it.setIcon(self._placeholder)
        it.setText(label_text(p, style=self._label_style))
        self._restart_from_visible()

    def recheck_cloud(self, path: str) -> bool:
        """본문에 열어 클라우드에서 받아진 사진(사진 보기 SOT §4.37, 261201-10) — 그 칸이 클라우드 전용으로 그려졌으면
        다시 만든다(이제 원본을 읽는다). 다시 만들면 True."""
        it = self._items.get(str(path))
        if it is None or not (it.data(_INFO_ROLE) or {}).get("cloud"):
            return False
        self.refresh(str(path))
        return True

    # ── 속 ─────────────────────────────────────────────
    def _stop(self):
        self._gen += 1
        w, self._worker = self._worker, None
        if w is not None:
            w.request_cancel()

    def _first_visible_row(self) -> int:
        it = self.itemAt(5, 5)
        return self.row(it) if it is not None else max(0, self.currentRow())

    def _restart_from_visible(self):
        """보이는 칸부터 아직 없는 그림을 만든다 — 앞 일은 버린다."""
        if not self._paths:
            return
        start = self._first_visible_row()
        order = self._paths[start:] + self._paths[:start][::-1]
        self._drop_far_icons()
        near = self._near_paths() if self._dropped else set()
        todo = [p for p in order if p not in self._done or (p in self._dropped and p in near)]
        if self.filling():                        # 칸이 있는 것만 — 다 차면 `_fill_tick` 이 다시 부른다
            todo = [p for p in todo if p in self._items]
        self._stop()
        if not todo:
            return
        from viewer.workers import run_in_thread
        w = PhotoThumbWorker(self._gen, todo)
        w.done.connect(self._on_done)
        self._worker = w
        run_in_thread(w, self._keep)

    def _on_done(self, gen: int, path: str, img: QImage, w: int = 0, h: int = 0, date: str = "", nbytes=0, cloud: bool = False):
        if gen != self._gen:
            return
        self._done.add(path)
        it = self._items.get(path)
        if it is None:
            return
        info = {"date": date, "w": int(w), "h": int(h), "nbytes": int(nbytes or 0), "bad": bool(img.isNull() and not w and not cloud),
                "cloud": bool(cloud), "cloud_blank": bool(cloud and img.isNull())}
        it.setData(_INFO_ROLE, info)
        it.setText(label_text(path, date, unreadable=info["bad"], style=self._label_style, w=w, h=h, nbytes=info["nbytes"],
                              cloud=info["cloud_blank"]))
        it.setToolTip(Path(path).name + ("\n%d × %d" % (w, h) if w and h else "")
                      + ("\n" + tr("클라우드에만 있는 사진 — 열면 내려받습니다") if cloud else ""))
        if img.isNull():
            return
        rot = 0
        if self.rotation_provider is not None:
            try:
                rot = int(self.rotation_provider(path) or 0) % 360
            except Exception:
                rot = 0
        if self.crop_provider is not None:       # 보기 크롭(4.40) — 자른 뒤 돌린다(디스크 캐시는 자르지 않은 그대로)
            try:
                from viewer.photo_crop import crop_qimage, norm
                box = self.crop_provider(path)
                img = crop_qimage(img, norm(box) if box else None)
            except Exception:
                pass
        if rot:
            from PyQt6.QtGui import QTransform
            img = img.transformed(QTransform().rotate(rot))      # 작은 썸네일만 — 가볍다
        pm = QPixmap.fromImage(img).scaled(self.iconSize(), Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        it.setIcon(QIcon(boxed(pm, self.iconSize())))
        self._iconed[path] = it
        self._dropped.discard(path)
        if len(self._iconed) > self.ICON_KEEP_MAX:
            self._drop_far_icons()

    def _keep_rect(self):
        vr = self.viewport().rect()
        h = vr.height() * self.ICON_KEEP_SCREENS
        return vr.adjusted(0, -h, 0, h)

    def _near_paths(self) -> set:
        """보이는 곳 ± `ICON_KEEP_SCREENS` 화면 안의 칸 경로."""
        kr = self._keep_rect()
        return {p for p, it in self._items.items() if self.visualItemRect(it).intersects(kr)}

    def _drop_far_icons(self) -> int:
        """그린 아이콘이 `ICON_KEEP_MAX` 를 넘으면 보이는 곳 ± `ICON_KEEP_SCREENS` 화면 밖 아이콘을 자리표로 바꾼다
        (사진 보기 SOT §6.5 — 칸 글·크기 값은 그대로, 다시 보이면 `_restart_from_visible` 이 디스크 캐시에서 다시)."""
        if len(self._iconed) <= self.ICON_KEEP_MAX:
            return 0
        kr = self._keep_rect()
        n = 0
        for p, it in list(self._iconed.items()):
            try:
                if self.visualItemRect(it).intersects(kr):
                    continue
                it.setIcon(self._placeholder)
            except RuntimeError:                  # 지워진 칸
                pass
            del self._iconed[p]
            self._dropped.add(p)
            n += 1
        return n

    def _on_clicked(self, it):
        self._key_pick.stop()                    # 클릭은 바로(타이머와 겹쳐 두 번 열지 않는다)
        if _modifying():
            return                               # Ctrl·Shift+클릭은 고르기만(본문은 그대로)
        p = it.data(_PATH_ROLE)
        if p:
            self.photoActivated.emit(str(p))

    # 261117-7(사진 보기 SOT §4.3, 책갈피창·저장 SOT §4.7.30): 앱이 넣는다 — 끌 사진들(paths)을 셸 끌기로 넘긴다
    #   (`PhotoMixin._photo_drag_out` → `BookmarkTree.drag_out`). 없으면 종전 Qt 끌기(파일 URL).
    drag_out = None

    def drag_paths(self) -> list:
        """끌 사진 — 누른 칸이 고른 칸에 있으면 고른 칸 모두(줄 차례), 아니면 누른 칸 하나."""
        cur = self.currentItem()
        sel = self.selected_paths()
        p = str(cur.data(_PATH_ROLE)) if cur is not None and cur.data(_PATH_ROLE) else None
        if p and p not in sel:
            return [p]
        return sel or ([p] if p else [])

    def startDrag(self, actions):
        fn = self.drag_out
        if callable(fn):
            ps = self.drag_paths()
            if ps:
                fn(ps)
            return                                # Qt 끌기는 하지 않는다(놓기 대상이 메인을 묶는다)
        super().startDrag(actions)

    def mimeData(self, items):
        """끌어내는 자료 — 고른 사진들의 파일 URL(줄 차례)."""
        from PyQt6.QtCore import QMimeData, QUrl
        sel = {id(x) for x in items}
        paths = [p for p in self._paths if id(self._items.get(p)) in sel]
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(p) for p in paths])
        return md

    def supportedDropActions(self):
        return Qt.DropAction.CopyAction

    def _at_end(self) -> bool:
        sb = self.verticalScrollBar()
        return sb.value() >= sb.maximum()

    def wheelEvent(self, ev):
        self._on_user_move()
        down = ev.angleDelta().y() < 0
        end = self._at_end()
        super().wheelEvent(ev)
        if down and (end or self._at_end()) and self._paths and not self.filling():
            self.nearEnd.emit()

    def keyPressEvent(self, ev):
        self._on_user_move()
        if ev.key() in (Qt.Key.Key_Down, Qt.Key.Key_PageDown, Qt.Key.Key_End) and self.count() \
                and self.currentRow() >= self.count() - 1 and not self.filling():
            self.nearEnd.emit()                   # 마지막 칸에서 더 내림
        if ev.key() == Qt.Key.Key_Delete:
            ps = self.selected_paths()
            if not ps and self.currentItem() is not None:
                ps = [str(self.currentItem().data(_PATH_ROLE))]
            if ps:
                self.del_shift = bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)   # 261211-98: Shift+Del = 완전 삭제
                self.deleteRequested.emit(ps)
            ev.accept()
            return
        super().keyPressEvent(ev)

    def _on_menu(self, pos):
        it = self.itemAt(pos)
        p = it.data(_PATH_ROLE) if it is not None else None
        if p:
            self.menuRequested.emit(str(p), self.viewport().mapToGlobal(pos))

    def _activate_current(self):
        it = self.currentItem()
        p = it.data(_PATH_ROLE) if it is not None else None
        if p:
            self.photoActivated.emit(str(p))
