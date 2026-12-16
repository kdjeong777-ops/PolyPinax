"""옆 자막 글자 층 한 길 (동영상 보기 SOT §4.14, 261211-110).

같은 이름 자막 파일(.srt·.vtt·.smi·.ass — `video_io.find_subs`·`read_subs`)을 재생 면 장면 아래쪽에 글자로 그린다.
본문 재생(`VideoPlayback`)·슬라이드쇼(`PresentPlayback`)·전체 화면 겹(`MediaOverlay`)·구간 창(`_RangeDialog`)이 이 층 하나를 쓴다.
동영상 안 자막 트랙은 Qt 재생 면이 스스로 그린다(트랙만 고름) — 이 층은 옆 파일만.
켬·끔은 `picture.video_subs`(기본 켬) 하나 — 어느 보기에서 바꿔도 같은 값.
"""
from __future__ import annotations

from pathlib import Path


def enabled(mw) -> bool:
    """자막 켬(기억, 기본 켬) — 설정을 못 읽으면 켬."""
    try:
        return bool(mw._photo_prefs().get("video_subs", True))
    except Exception:
        return True


def load_files(path, cloud: bool = False) -> list:
    """[(파일, [(시작 ms, 끝 ms, 글)])] — 같은 이름 자막을 읽는다(작은 글자 파일, 메인에서 한 번). 클라우드 전용 동영상은 읽지 않는다."""
    from viewer import video_io
    out = []
    if not path or cloud:
        return out
    for f in video_io.find_subs(path):
        if video_io._cloud_only(f):                    # 261211-112: 클라우드 전용 자막 파일은 읽지 않는다(메인에서 받기를 기다린다)
            continue
        cues = video_io.read_subs(f)
        if cues:
            out.append((f, cues))
    return out


SUB_WIDTH = 0.9          # 261211-123: 자막 글 폭 상한 — 보이는 폭의 90%
SIZE_STEPS = (75, 100, 125, 150)      # 261211-132(§4.19 의 5): 자막 크기 % — 작게·보통·크게·아주 크게
TR_COLOR = "#ffe680"     # 261211-132: 번역 줄 색 — 261211-144 부터 여럿 체크의 두 번째 줄 색(`LINE_COLORS`)
_scale = 1.0
_layers = None           # 열린 층(약한 참조) — 크기를 바꾸면 곧바로 다시 놓는다


def size_pct(mw) -> int:
    try:
        v = int(mw._photo_prefs().get("video_sub_size", 100))
    except Exception:
        v = 100
    return v if v in SIZE_STEPS else 100


def sync_size(mw) -> None:
    """설정의 자막 크기를 모든 층에 — 보기가 열릴 때."""
    global _scale
    s = size_pct(mw) / 100.0
    if s != _scale:
        _scale = s
        _relayout()


def set_size(mw, pct: int) -> None:
    """CC '자막 크기'(§4.19 의 5) — 기억하고 열린 층을 곧바로 다시 놓는다."""
    pct = int(pct) if int(pct) in SIZE_STEPS else 100
    try:
        mw._photo_prefs()["video_sub_size"] = pct
    except Exception:
        pass
    sync_size(mw)


def _relayout() -> None:
    for lay in list(_layers or ()):
        try:
            lay.layout(lay._rect)
        except RuntimeError:
            pass


LINE_COLORS = ("#ffffff", TR_COLOR, "#a8dcff", "#c8f0a0")    # 261211-144: 고른 자막 차례대로 — 흰·연노랑·연파랑·연초록(넷 넘으면 되풀이)


_SWATCH = {}


def line_color(k: int) -> str:
    """고른 자막의 k 번째(0부터) 줄이 화면에 그려지는 색 — `SubLayer.set_texts` 와 같은 차례."""
    return LINE_COLORS[k % len(LINE_COLORS)]


SWATCH_FAINT_ALPHA = 100      # 261211-156: 체크 안 한 줄의 옅은 견본 채움 불투명도(0~255)


def swatch_icon(color: str, faint: bool = False):
    """CC 메뉴 자막 줄 앞 색 견본(261211-152, 사용자 지시 'U2 줄 색 견본도 고쳐') — 채운 네모 + 중간 회색 테두리(`theme.SWATCH_BORDER`,
    흰 견본이 밝은 메뉴에서도 보이게) + 안에 짙은 체크(Fusion 은 아이콘이 있으면 체크 표시 자리를 아이콘이 차지한다 — 체크한 줄은
    진한 견본 = 체크됨, 줄 색은 모두 밝아 짙은 체크가 보인다). `faint` — 체크 안 한 줄(261211-156, 'U2 체크 안 한 줄 옅은 색 견본도 고쳐'):
    체크하면 받을 색을 반투명(`SWATCH_FAINT_ALPHA`)으로 채우고 테두리는 점선·체크 없음 — 빈 체크 칸 구실도 한다. 색·종류마다 한 번 만든다."""
    ic = _SWATCH.get((color, faint))
    if ic is None:
        from PyQt6.QtCore import Qt, QRectF
        from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
        from viewer.theme import SWATCH_BORDER, SWATCH_CHECK
        pm = QPixmap(32, 32)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        border = QPen(QColor(SWATCH_BORDER), 2)
        fill = QColor(color)
        if faint:
            border.setStyle(Qt.PenStyle.CustomDashLine)
            border.setDashPattern([2.0, 1.5])
            fill.setAlpha(SWATCH_FAINT_ALPHA)
        p.setPen(border)
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(5, 5, 22, 22), 4, 4)
        if not faint:
            from PyQt6.QtCore import QPointF
            pen = QPen(QColor(SWATCH_CHECK), 3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPointF(10, 16.5), QPointF(14.5, 21), QPointF(22, 11)])
        p.end()
        ic = _SWATCH[(color, faint)] = QIcon(pm)
    return ic


def tag_of(path, video) -> str:
    """옆 자막의 꼬리 — `<동영상 이름>.srt` 는 '', `<동영상 이름>.ja.srt` 는 'ja', 다른 이름(다른 자막 파일 열기)은 '~파일 이름'.
    고른 자막을 동영상이 바뀌어도 기억하는 열쇠(261211-144)."""
    p = Path(str(path))
    stem = Path(str(video)).stem.lower() if video else ""
    name = p.stem.lower()
    if stem and name == stem:
        return ""
    if stem and name.startswith(stem + "."):
        return name[len(stem) + 1:]
    return "~" + p.name.lower()


def picked_tags(mw) -> list:
    """기억한 고른 자막 꼬리들(`picture.video_sub_pick`, 261211-144 — 여럿 체크).
    옛 값 올림: `video_sub_show`(원본 orig·번역 tr·함께 both, -132) → [''] · ['ko'] · ['', 'ko'] 로 바꾸고 옛 키는 지운다."""
    try:
        pic = mw._photo_prefs()
    except Exception:
        return [""]
    v = pic.get("video_sub_pick")
    if isinstance(v, list):
        return [str(x) for x in v]
    old = pic.pop("video_sub_show", None)
    tags = {"tr": ["ko"], "both": ["", "ko"]}.get(str(old), [""])
    pic["video_sub_pick"] = tags
    return tags


def set_picked(mw, files, video, idx) -> None:
    """고른 옆 자막(차례들)을 꼬리로 기억 — 빈 고름(끔)은 기억하지 않는다(CC 왼쪽 켬이 마지막 고름으로)."""
    tags = [tag_of(files[i][0], video) for i in idx if 0 <= i < len(files)]
    if tags:
        try:
            mw._photo_prefs()["video_sub_pick"] = tags
        except Exception:
            pass


def initial_pick(mw, files, video) -> list:
    """이 동영상에서 처음 보일 옆 자막 차례들 — 기억한 꼬리와 같은 것(파일 차례대로), 하나도 없으면 첫 파일."""
    if not files:
        return []
    tags = set(picked_tags(mw))
    idx = [i for i, (f, _c) in enumerate(files) if tag_of(f, video) in tags]
    return idx or [0]


def lang_tag(path) -> str:
    """`이름.ko.srt` → 'ko' — 언어 꼬리(영문 2~3자, `zh-tw` 꼴 포함, 261211-144 부터 ko·en 만이 아님). 아니면 ''."""
    import re
    p = Path(str(path))
    tag = Path(p.stem).suffix.lower().lstrip(".")
    return tag if re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,4})?", tag) and tag != "srt" else ""


def tr_index(files, video, i):
    """원본(옆 파일 차례 `i`)의 번역 자막 차례 — 이름이 `<동영상 이름>.<언어>.srt` 이고
    원본 언어 꼬리와 다른 첫 다른 파일. 없으면 None(이름만 — 파일을 열지 않는다). 편집 창의 처음 짝(§4.17)이 쓴다."""
    if video is None or i is None or not (0 <= i < len(files)):
        return None
    stem = Path(str(video)).stem.lower()
    own = lang_tag(files[i][0])
    for j, (f, _c) in enumerate(files):
        p = Path(str(f))
        if j == i or p.suffix.lower() != ".srt":
            continue
        tag = lang_tag(p)
        if tag and tag != own and Path(p.stem).stem.lower() == stem:
            return j
    return None


def orig_index(files, video, i):
    """고른 것이 번역 자막(`<이름>.<언어>.srt`)이면 그 원본(`<이름>.srt`) 차례(없거나 아니면 그대로) — 텍스트 창은 원본을 보인다."""
    if i is None or not (0 <= i < len(files)) or not lang_tag(files[i][0]):
        return i
    for k, (f, _c) in enumerate(files):
        if k != i and tag_of(f, video) == "":
            return k
    return i


def index_of_tag(files, video, tag):
    """그 꼬리의 옆 자막 차례(없으면 None)."""
    for k, (f, _c) in enumerate(files):
        if tag_of(f, video) == tag:
            return k
    return None


def clipped_rect(w):
    """창 `w` 에서 조상 창들에 잘리지 않고 실제로 보이는 곳(`w` 좌표) — 조상마다 그 안쪽과 겹친다."""
    from PyQt6.QtCore import QPoint, QRect
    r = QRect(w.rect())
    off = QPoint(0, 0)
    cur = w
    while cur.parentWidget() is not None and not cur.isWindow():
        off += cur.pos()
        par = cur.parentWidget()
        r = r.intersected(QRect(par.rect().topLeft() - off, par.rect().size()))
        cur = par
    return r


class SubLayer:
    """장면 위 글자 층 — 흰 글자 + 반투명 검은 띠, 글자 크기 = 맞출 칸 높이의 1/20, 아래 가운데.
    261211-123(§4.14): 긴 줄은 **보이는 폭**(맞출 칸과 그 장면을 보이는 창에서 실제로 보이는 곳의 겹침)의 `SUB_WIDTH` 안에서 줄을 바꾸고
    줄마다 가운데 — 종전 `QGraphicsSimpleTextItem` 은 줄을 바꾸지 못해 긴 자막이 화면 양옆 밖으로 잘렸다."""

    def __init__(self, scene):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QBrush, QColor, QPen
        from PyQt6.QtWidgets import QGraphicsRectItem, QGraphicsTextItem
        self.scene = scene
        self.files: list = []
        self.index = None             # 보이는 옆 파일 차례(None = 끔)
        self.index2 = None            # 261211-132(§4.19 의 3): 함께 보기의 아래 줄(번역 자막) 차례
        self.picks = None             # 261211-144: 고른 옆 자막 차례들(여럿 — 차례대로 줄). None 이면 index·index2(편집 창)
        self._lines = ()
        self._shown2 = ""
        global _layers
        if _layers is None:
            import weakref
            _layers = weakref.WeakSet()
        _layers.add(self)
        self._shown = ""
        self._rect = None
        self.bg = QGraphicsRectItem()
        self.bg.setBrush(QBrush(QColor(0, 0, 0, 150)))
        self.bg.setPen(QPen(Qt.PenStyle.NoPen))
        self.bg.setZValue(10)
        self.txt = QGraphicsTextItem()
        self.txt.setDefaultTextColor(QColor(255, 255, 255))
        self.txt.document().setDocumentMargin(0)
        opt = self.txt.document().defaultTextOption()
        opt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        opt.setWrapMode(opt.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.txt.document().setDefaultTextOption(opt)
        self.txt.setZValue(11)
        for it in (self.bg, self.txt):
            it.hide()
            scene.addItem(it)

    def load(self, path, on: bool = True, cloud: bool = False) -> None:
        """그 동영상의 옆 자막을 읽고, 켬이면 첫 파일을 고른다."""
        self.files = load_files(path, cloud)
        self.index = 0 if (self.files and on) else None
        self.set_text("")

    def clear(self) -> None:
        self.files, self.index, self.index2, self.picks = [], None, None, None
        self.set_text("")

    def choose(self, index) -> None:
        self.index = index if (index is not None and 0 <= index < len(self.files)) else None
        if self.index is None:
            self.set_text("")

    def update(self, ms) -> None:
        """그 시각 글(재생기 positionChanged 에서)."""
        from viewer import video_io
        if self.picks is not None:                  # 261211-144: 고른 자막 모두 — 차례대로 줄
            self.set_texts([video_io.sub_at(self.files[i][1], int(ms)) for i in self.picks if 0 <= i < len(self.files)])
            return
        if self.index is None or not (0 <= self.index < len(self.files)):
            self.set_text("")
            return
        j = self.index2
        t2 = video_io.sub_at(self.files[j][1], int(ms)) if (j is not None and 0 <= j < len(self.files)) else ""
        self.set_text(video_io.sub_at(self.files[self.index][1], int(ms)), t2)

    def text(self) -> str:
        """보이는 글 — 함께 보기면 위 줄 + 줄바꿈 + 아래 줄."""
        return self._shown + ("\n" + self._shown2 if self._shown2 else "")

    def set_text(self, text: str, text2: str = "") -> None:
        self.set_texts([text, text2])

    def set_texts(self, texts) -> None:
        """고른 자막 줄들(261211-144) — 첫째는 흰 글, 둘째부터 `LINE_COLORS` 차례 색(빈 줄은 건너뜀, 색은 고른 차례 그대로)."""
        texts = tuple(str(x or "") for x in texts) or ("",)
        if texts == self._lines:
            return
        self._lines = texts
        self._shown = texts[0]
        self._shown2 = "\n".join(x for x in texts[1:] if x)
        if self._shown2:                            # 둘째부터 색 — 모든 줄이 같은 폭에서 줄을 바꾼다(§4.19 의 4)
            import html

            def _h(s):
                return html.escape(s).replace("\n", "<br>")
            parts = []
            for k, x in enumerate(texts):
                if not x:
                    continue
                col = line_color(k)
                parts.append("<div align='center'%s>%s</div>" % ("" if k == 0 else " style='color:%s'" % col, _h(x)))
            self.txt.setHtml("".join(parts))
        else:
            self.txt.setPlainText(self._shown)
        self.layout(self._rect)

    def visible_rect(self, rect=None):
        """맞출 칸(`rect`, 없으면 장면 전체)과 그 장면을 보이는 창에서 실제로 보이는 곳의 겹침(장면 좌표).
        본문 재생 면은 확대하면 본문 창보다 커져 창 밖으로 나간다 — 글은 보이는 곳 안에 둔다."""
        from PyQt6.QtCore import QRectF
        r = rect if rect is not None else self.scene.sceneRect()
        sr = self.scene.sceneRect()
        for v in self.scene.views():
            try:
                vis = clipped_rect(v)            # 그 창 자신의 자리(곧바로 맞다 — viewport 크기는 다음 배치까지 옛 값일 수 있다)
                vw, vh = float(v.width()), float(v.height())
            except RuntimeError:
                continue
            if vis.isEmpty() or vw < 1 or vh < 1:
                continue
            # 재생 면 창은 장면 칸 전체를 제 크기로 보인다 — 보이는 몫을 장면 칸에 같은 비율로
            seen = QRectF(sr.x() + sr.width() * vis.left() / vw, sr.y() + sr.height() * vis.top() / vh,
                          sr.width() * vis.width() / vw, sr.height() * vis.height() / vh)
            inter = r.intersected(seen)
            if not inter.isEmpty():
                return inter
        return r

    def layout(self, rect=None) -> None:
        """`rect`(장면 좌표 — 없으면 장면 전체)의 보이는 곳 아래쪽 가운데에, 보이는 폭 안에서 줄을 바꿔 놓는다."""
        from PyQt6.QtGui import QFont
        self._rect = rect
        on = bool(self._shown or self._shown2)
        self.bg.setVisible(on)
        self.txt.setVisible(on)
        if not on:
            return
        full = rect if rect is not None else self.scene.sceneRect()
        r = self.visible_rect(rect)
        x0, y0 = r.x(), r.y()
        w, h = max(1.0, r.width()), max(1.0, r.height())
        f = QFont(self.txt.font())
        f.setPixelSize(max(10, int(max(1.0, full.height()) / 20 * _scale)))     # 글자 크기는 면 높이로(확대해도 같은 비율) × 자막 크기(§4.19 의 5)
        self.txt.setFont(f)
        pad = f.pixelSize() * 0.3
        avail = max(f.pixelSize() * 2.0, w * SUB_WIDTH - 2 * pad)
        self.txt.setTextWidth(-1)
        natural = self.txt.document().idealWidth()
        self.txt.setTextWidth(min(natural + 1, avail))
        br = self.txt.boundingRect()
        x = x0 + (w - br.width()) / 2.0
        y = y0 + h - br.height() - h * 0.05
        self.txt.setPos(x, y)
        self.bg.setRect(x - pad, y - pad * 0.5, br.width() + 2 * pad, br.height() + pad)

    def names(self) -> list:
        return [Path(f).name for f, _c in self.files]
