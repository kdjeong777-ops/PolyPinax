# -*- coding: utf-8 -*-
"""261024-1(사용자 지시, 디자인 SOT §2.9·§2.9.3·§2.9.4): 메뉴를 **탭**으로 — 알PDF·Word 처럼.

- 탭 줄: `모음 · 파일 · 즐겨찾기 · 보기 · 도구 · 도움말`. 고른 탭 글자 아래에 굵은 바, 오른쪽 끝에 검색창.
- 세부 줄: 고른 탭의 항목을 **한 줄**로. 항목의 원본은 그 탭의 `QMenu` — 세부 줄은 메뉴의 `QAction` 을 **같은 객체로**
  단추로 보인다(숨김·꺼짐·체크가 메뉴와 따로 놀지 않는다). 하위 메뉴는 `▾` 단추.
- `모음` 탭: 사용자가 고른 명령(id) 차례. 기본값 `DEFAULT_COLLECTION` = 종전 패널 툴바.

가운데 정렬은 **레이아웃의 늘림 빈 칸**으로 한다 — 종전(261021-2)에는 창이 뜬 뒤 타이머로 빈 칸 폭을 쟀는데, 시작 직후
메인 스레드가 바쁘면 타이머가 돌지 못해 첫 화면이 왼쪽에 붙은 채 남았다(261024-1 사용자 보고). 레이아웃은 첫 그림 전에 끝난다.
"""
from __future__ import annotations

import re

from PyQt6.QtCore import QEvent, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QStackedWidget,
                             QToolBar, QToolButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from viewer.i18n import tr
from viewer.modal_util import run_menu

TAB_BAR_PX = 3              # 고른 탭 아래 바 두께
TAB_BAR_COLOR = "#1456c4"   # 디자인 SOT §2.5 '강조'
GROUP_PAD_X = 4             # 그룹 바탕이 단추 바깥으로 나오는 폭
GROUP_RADIUS = 6
# 261025-5(디자인 SOT §2.9.3, 사용자 결정): 탭 줄은 밝게·리본(세부 줄)은 한 단계 진한 회색 — 드롭다운(▾)은 진하게, 일반 단추는 옅게.
#   다크는 같은 단계를 반대로(리본 줄이 탭 줄보다 조금 밝다). 값은 이 표 하나 — 원본(§2.1 '리본 색').
TAB_ROW_BG = {False: "#f5f5f5", True: "#2e2e31"}
ROW_BG = {False: "#e4e4e4", True: "#2b2b2e"}   # 261128-4(사용자 결정 '띠를 진하게'): 다크 종전 #38383c — 그룹 바탕과 벌림
ROW_BORDER = {False: "#c8c8c8", True: "#4a4a50"}       # 탭 줄과 리본 줄 사이 1px
GROUP_BG = {False: "#d8d8d8", True: "#424247"}
BTN = {False: ("#fafafa", "#b4b4b4", "#222"), True: ("#3e3e42", "#55555a", "#e8e8e8")}        # 바탕·테두리·글
BTN_DROP = {False: ("#efefef", "#a0a0a0", "#222"), True: ("#5a5a60", "#707078", "#f0f0f0")}
BTN_OFF_FG = {False: "#a8a8a8", True: "#6a6a70"}   # 꺼진 단추 글(261104-2 — 종전엔 글 색이 고정이라 꺼져도 켜진 것과 같아 보였다)
# 261128-1(디자인 SOT §2.9.7 ★, 사용자 결정 '회색조 아이콘'): 분류명(바깥 왼쪽 표시) 그림은 색을 빼고 이 회색 단계로 —
#   (어두운 끝, 밝은 끝). 원래 그림의 밝기를 이 사이에 펴서 모양·안쪽 선은 남기고 색만 없앤다. 누르는 단추가 아니라는 뜻.
MARK_GRAY = {False: ("#5c5c62", "#b4b4b8"), True: ("#8c8c92", "#dcdce0")}
# 261128-4(디자인 SOT §2.9.3 색 표·§2.9.7 ★, 사용자 지시 '분류명을 알 수 있게 약간 흐리게'): 글자 분류명 — 단추 글보다 약간 흐리게
MARK_FG = {False: "#6a6a70", True: "#a4a4aa"}
REBUILD_MS = 10             # 메뉴 항목이 바뀐 뒤 세부 줄을 다시 만들기까지(잇단 바뀜은 한 번으로 모인다)
# 261104-15(디자인 SOT §2.9.3, 사용자 결정 '늘 창 가운데'): 탭 줄 오른쪽 칸 검색창 폭 — 창이 좁으면 SEARCH_W 에서
#   SEARCH_MIN_W 까지 줄어 탭 묶음이 가운데에 남는다. 양쪽 칸의 최소 폭도 SEARCH_MIN_W(그보다 좁은 창은 Qt 가 막는다).
SEARCH_W = 220
SEARCH_MIN_W = 120

ICON_DROP_PAD = 14          # 261031-12 보완: 그림만 있는 ▾ 단추의 오른쪽 여백(▾ 자리)
SPLIT_MENU_W = 14           # 261128-17(디자인 SOT §2.9.5): 분할 단추 ▾ 칸 폭 — 그만큼 오른쪽 여백을 더해 글이 본체 가운데
BTN_PAD_X = 8               # 단추 좌우 안쪽 여백 기본(`button_css` 의 padding 2px 8px 과 같은 값)
DROP_IND_W = 12             # 261207-29(디자인 SOT §2.9.3 '단추 안 가운데'): 펼침 ▾ 단추의 ▾ 표시 자리 — 오른쪽 여백에 더한다
TEXT_BEARING_PX = 1         # 261207-29: 글 끝 글자의 오른쪽 여백(글 폭 > 잉크) — 그림 + 글 묶음을 1px 더 오른쪽으로(그림 상자 ~ 글 잉크 실측 3px → 1)
SPLIT_LINE_PX = 1           # 261207-29: 분할 단추 ▾ 칸 경계선 — 그림 + 글을 그만큼 더 오른쪽으로(전자서명 실측 4px → 2 안)
SEP = "|"                   # 모음의 구분선
COLLECTION = "collection"   # 모음 탭 키
# 261031-17(디자인 SOT §2.9·§2.9.4, 사용자 결정 '표시를 항목으로'): 그룹 표시(바깥 왼쪽 그림·글자)도 모음 항목이다 —
#   `mark.*` id 로 넣고 뺀다. 원 탭(파일 `열기`·`저장`, 도구 `생성`·`PDF`)과 같은 표시(같은 RibbonIconMark 액션).
MARK_PREFIX = "mark."
DEFAULT_COLLECTION = (                     # 261031-18(디자인 SOT §2.9, 사용자 지시): 사용자가 설치본에서 고친 모음 그대로
    "file.open_folder", "file.open_file", "file.print", SEP,
    "view.single", "view.split", SEP,
    "view.text", "view.study", "view.search", "view.shot", SEP,
    "view.law", "view.kipo", "view.kcsc", "view.present", SEP,
    "mark.create", "tools.ocr", "tools.build_study", "tools.bookmarker", SEP,
    "mark.pdf", "tools.img2pdf", "tools.merge", "tools.nup", "tools.encrypt", SEP,
    "file.export",
)

_MNEMONIC = re.compile(r"\(&.\)")


def short_text(text: str) -> str:
    """메뉴 글자 → 단추 글자: 단축키 칸(`\\t…`)·니모닉 `(&X)`·끝의 `...`/`…` 를 뺀다."""
    t = (text or "").split("\t")[0]
    t = _MNEMONIC.sub("", t).replace("&", "")
    t = t.rstrip()
    for tail in ("...", "…"):
        if t.endswith(tail):
            t = t[: -len(tail)].rstrip()
    return t


def cmd_id(action) -> str:
    v = action.property("cmd_id") if action is not None else None
    return str(v) if v else ""


class _SideBox(QWidget):
    """탭 줄 왼쪽·오른쪽 칸 — 두 칸이 **같은** 크기 힌트·최소 폭을 내, 같은 늘림 비율로 늘 같은 폭이 된다(§2.9.3).
    종전에는 오른쪽 칸 힌트가 검색창 폭(220)이라 창이 좁아지면 오른쪽만 그 폭에 걸려 탭이 왼쪽으로 밀렸다(261104-15)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(SEARCH_MIN_W)

    def sizeHint(self):
        sh = super().sizeHint()
        sh.setWidth(SEARCH_MIN_W)
        return sh

    def minimumSizeHint(self):
        sh = super().minimumSizeHint()
        sh.setWidth(SEARCH_MIN_W)
        return sh


# 세부 줄 단추 툴팁의 키(디자인 SOT §2.9.2)는 261201-1 부터 앱 필터 한 곳 `key_hints` — 종전 이 파일의 `_TipFilter` 는 뺐다
#   (액션 `keySid`·`shortcut()`·메뉴 글 `\t` 칸을 읽고, 툴팁에 `\t` 글이 새지 않게 뗀다).


def gray_pixmap(pm, dark: bool):
    """색 그림 → 무채색(디자인 SOT §2.9.7 ★ 261128-1): 밝기만 남겨 `MARK_GRAY[dark]` 의 두 끝 사이로 편다. 투명도는 그대로."""
    from PyQt6.QtGui import QImage, QPixmap
    img = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    lo, hi = (QColor(c).red() for c in MARK_GRAY[bool(dark)])
    for y in range(img.height()):
        for x in range(img.width()):
            c = QColor.fromRgba(img.pixel(x, y))
            a = c.alpha()
            if a == 0:
                continue
            lum = (299 * c.red() + 587 * c.green() + 114 * c.blue()) / 255000.0
            g = int(round(lo + (hi - lo) * lum))
            img.setPixel(x, y, QColor(g, g, g, a).rgba())
    out = QPixmap.fromImage(img)
    out.setDevicePixelRatio(pm.devicePixelRatio())
    return out


def _make_icon_mark():
    from PyQt6.QtWidgets import QWidgetAction

    class RibbonIconMark(QWidgetAction):
        """261031-12 보완(디자인 SOT §2.9.5, 사용자 지시): 단추 무리 **바깥 왼쪽**의 눌리지 않는 그림 표시 —
        세부 줄에 놓이면 작은 그림 하나(`QLabel`), 메뉴로 펼칠 때는 보이지 않는다. 테마가 바뀌면 `refresh()`."""

        def __init__(self, parent, icon_fn=None, tip: str = "", text: str = ""):
            super().__init__(parent)
            self._icon_fn = icon_fn          # () -> QIcon — 없으면 글자 표시(`text`, 예: '최근'·'등록')
            self._text = text
            self.setToolTip(tip)
            self.setProperty("ribbonMark", True)

        def createWidget(self, parent):
            lab = QLabel(parent)
            lab.setProperty("ribbonMark", True)
            lab.setToolTip(self.toolTip())
            lab.setContentsMargins(2, 0, 0, 0)
            self._paint(lab)
            return lab

        def _paint(self, lab) -> None:
            par = lab.parentWidget()
            dark = getattr(par, "dark", None)
            if dark is None:
                from viewer import theme as _theme
                dark = _theme.is_dark()
            if self._icon_fn is None:
                lab.setText(self._text)
                lab.setContentsMargins(4, 0, 2, 0)
                lab.setStyleSheet("QLabel{color:%s;}" % MARK_FG[bool(dark)])     # 261128-4: 약간 흐리게
                return
            ic = self._icon_fn()
            px = par.iconSize() if hasattr(par, "iconSize") else None
            n = px.width() if px is not None and px.width() > 0 else 13
            lab.setPixmap(gray_pixmap(ic.pixmap(n, n), bool(dark)))

        def refresh(self) -> None:
            for w in self.createdWidgets():
                self._paint(w)

    return RibbonIconMark


RibbonIconMark = _make_icon_mark()


class RibbonRow(QToolBar):
    """세부 줄 하나 — 앞·뒤 늘림 빈 칸으로 가운데, 구분선 사이 단추마다 둥근 그룹 바탕."""

    def __init__(self, title: str, parent=None):
        super().__init__(title, parent)
        self.setMovable(False)
        self.setFloatable(False)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.dark = False
        self.use_short = False           # 261031-13(§2.9.7): 이 줄에서는 액션의 `ribbonShort` 를 단추 글로(파일·도구 탭)
        self.collection = False          # 261204-43(§2.9.7): 모음 줄 — 액션의 `ribbonCollectionIconOnly` 면 그림만
        self.icon_only_all = False       # 261204-46(§2.9.4): 모음 '그림만 보기' — 그림 있는 단추는 모두 그림만
        # 261201-5(디자인 SOT §2.9.3 '다시 재기', 응답성 SOT §6): 액션이 몰려 바뀔 때(모드 전환·키 게이팅이 수십 개를 켜고 끔)
        #   폭 재기(`_fit_spacers` — 모든 단추 sizeHint + 레이아웃 activate)를 바뀔 때마다 하지 않고 이벤트 한 번에 모은다
        self._fit_pending = False
        # 261207-29(§2.9.3 '단추 안 가운데'): 줄의 단추 꼴이 나중에 바뀌면(즐겨찾기·파일 탭은 줄을 채운 뒤 그림 + 글로) 여백을 다시
        self.toolButtonStyleChanged.connect(lambda _st: QTimer.singleShot(0, self._repad))   # 단추가 꼴을 받은 뒤

    @staticmethod
    def pad_css(w, a) -> str:
        """261207-29(디자인 SOT §2.9.3 '단추 안 가운데', 사용자 지시 '리본메뉴 전체 통일'): 그림·글 묶음의 좌우 여백을 같게 —
        ▾ 가 있으면 ▾ 칸(분할 `SPLIT_MENU_W`)·▾ 표시 자리(펼침 `DROP_IND_W`)를 뺀 본체 폭 안에서. 모든 탭 줄·모음이 이 한 곳.

        - 그림 + 글(`TextBesideIcon`): Qt 는 단추 폭을 '그림 + 4 + 글 + **공백 두 칸**' 으로 재고 그림 + 글을 **왼쪽부터** 그린다 —
          남는 공백 두 칸이 오른쪽에만 생겨 왼쪽으로 쏠렸다(실측 6~8px, 분할 단추는 종전 왼쪽 14·오른쪽 0 이라 반대로 ▾ 에 붙음).
          왼쪽 여백 = 기본 + 공백 한 칸, 오른쪽 = 기본 − 공백 한 칸(+ ▾ 자리) — 합은 그대로라 단추 폭은 바뀌지 않는다.
        - 글만: Qt 가 글을 안쪽 칸 가운데에 그린다 — ▾ 칸·자리만큼 오른쪽 여백을 더해 본체 가운데(종전 261128-17 분할 단추와 같은 셈).
        - 그림만: Qt 가 가운데에 그린다 — 펼침 ▾ 만 오른쪽 여백 `ICON_DROP_PAD`(▾ 가 그림에 겹치지 않게, 261031-12)."""
        st = w.toolButtonStyle()
        has_menu = a.menu() is not None
        split = has_menu and bool(a.property("ribbonSplit"))
        zone = SPLIT_MENU_W if split else (DROP_IND_W if has_menu else 0)
        menu_css = "QToolButton::menu-button{width:%dpx;}" % SPLIT_MENU_W if split else ""
        if st == Qt.ToolButtonStyle.ToolButtonIconOnly:
            if has_menu and not split:
                return "QToolButton{padding-right:%dpx;}" % ICON_DROP_PAD
            return ("QToolButton{padding-right:%dpx;}" % (BTN_PAD_X + zone) + menu_css) if split else ""
        if st == Qt.ToolButtonStyle.ToolButtonTextBesideIcon:
            sp = w.fontMetrics().horizontalAdvance(" ")
            nudge = TEXT_BEARING_PX + (SPLIT_LINE_PX if split else 0)   # 글 끝 여백 + 분할 ▾ 칸 경계선(실측)
            left, right = BTN_PAD_X + sp + nudge, max(0, BTN_PAD_X - sp - nudge) + zone
            return "QToolButton{padding-left:%dpx;padding-right:%dpx;}" % (left, right) + menu_css
        if zone:
            return "QToolButton{padding-right:%dpx;}" % (BTN_PAD_X + zone) + menu_css
        return ""

    def _spacer(self) -> QWidget:
        w = QWidget(self)
        w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        w.setProperty("ribbonSpacer", True)
        return w

    def set_items(self, items) -> None:
        """items: QAction 또는 None(구분선). 앞·뒤·겹친 구분선은 하나로 줄인다."""
        for a in getattr(self, "_watched", ()):
            try:
                a.changed.disconnect(self._on_action_changed)
            except (TypeError, RuntimeError):
                pass
        self._watched = []
        # 261130-8(응답성 SOT §6·§9.2): `QToolBar.clear()` 는 떼기만 한다 — 줄이 만든 빈 칸(`addWidget`)·구분선(`addSeparator`)은
        #   줄이 부모라 지우지 않으면 다시 짤 때마다(최근 파일 메뉴가 바뀌어 파일 탭이 다시 짜이는 등) 쌓였다. 메뉴의 액션은 부모가 달라 그대로.
        old = [a for a in self.actions() if a.parent() is self]
        self.clear()
        for a in old:
            a.deleteLater()
        self.lead = self.addWidget(self._spacer())
        pending_sep = False
        added = False
        for a in items:
            if a is None or a.isSeparator():
                pending_sep = added
                continue
            if pending_sep:
                self.addSeparator()
                pending_sep = False
            self.addAction(a)
            w = self.widgetForAction(a)
            if isinstance(w, QToolButton):
                if a.menu() is not None:
                    # 261116-13(디자인 SOT §2.9.5): `ribbonSplit` 이면 분할 단추 — 본체는 실행, ▾ 칸만 메뉴(지금은 보기 `2단`)
                    w.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup if a.property("ribbonSplit")
                                   else QToolButton.ToolButtonPopupMode.InstantPopup)
                # 261204-43(디자인 SOT §2.9.7, 사용자 결정 '모음은 그림만'): 파일 탭 새 창·폴더·파일·인쇄·종료는
                #   파일 탭에서 그림 + 글자, 모음 줄에서는 그림만 — 글자를 붙이면 모음 기본 줄이 1920px 창도 넘친다
                # 261204-46(§2.9.4): '그림만 보기' 면 그림 있는 단추 모두 — 그림 없는 명령은 글자로 남는다
                coll_icon = self.collection and bool(a.property("ribbonCollectionIconOnly")
                                                     or (self.icon_only_all and not a.icon().isNull()))
                if a.property("ribbonIconAlone"):           # 그림은 뒤에 `_set_fav_icons` 가 넣는다
                    # 261211-207(§2.9.5): 뒤로·앞으로 — 글자 줄에서도 그림만(1600px 창에서 » 로 밀리지 않게, 이름은 툴팁)
                    w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
                elif a.property("ribbonIconText") and not coll_icon:
                    # 261204-8(디자인 SOT §4.5): 글자만인 줄(도구 탭)에서도 그림을 글자 왼쪽에 — OCR·단어장·책갈피
                    w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                elif ((a.property("ribbonIconOnly") or coll_icon)
                      and self.toolButtonStyle() != Qt.ToolButtonStyle.ToolButtonTextOnly):
                    # 261031-12 보완: 그림만(글자는 무리 바깥 표시·툴팁) — 글자만 줄(보기·도구 탭)에서는 글자 단추
                    w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
                w.setStyleSheet(self.pad_css(w, a))      # 261207-29: 단추 안 가운데 — 꼴마다 여백 한 곳에서
                w.setProperty("ribbonDrop", a.menu() is not None)
                w.style().unpolish(w)
                w.style().polish(w)
            a.changed.connect(self._on_action_changed)
            self._watched.append(a)
            added = True
        self.trail = self.addWidget(self._spacer())
        self._sync_seps()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit_spacers()

    def _fit_spacers(self) -> None:
        """261025-5(§2.9.3): 단추가 줄 폭에 다 들어가지 않으면(넘침 ») 앞·뒤 빈 칸을 0 으로 — 넘칠 때 Qt 는 뒤 빈 칸을
        넘침 안으로 보내 **앞 빈 칸만** 남은 폭을 가져가 단추를 오른쪽으로 민다(모음이 길어진 뒤 드러남). 레이아웃 안에서만 바꾼다."""
        lead, trail = getattr(self, "lead", None), getattr(self, "trail", None)
        if lead is None or trail is None:
            return
        lay = self.layout()
        sp = lay.spacing() if lay is not None else 0
        need = 0
        for a in self.actions():
            if a in (lead, trail) or not a.isVisible():
                continue
            w = self.widgetForAction(a)
            need += (w.sizeHint().width() if w is not None else 12) + sp
        m = self.contentsMargins()
        fits = need + m.left() + m.right() + 24 <= self.width()
        pol = QSizePolicy.Policy.Expanding if fits else QSizePolicy.Policy.Ignored
        changed = False
        for a in (lead, trail):
            w = self.widgetForAction(a)
            if w is not None and w.sizePolicy().horizontalPolicy() != pol:
                w.setSizePolicy(pol, QSizePolicy.Policy.Preferred)
                changed = True
        if changed and lay is not None:
            lay.activate()                  # 이벤트 루프를 기다리지 않고 그 자리에서 다시 놓는다(첫 그림부터 맞게, §2.9.3)

    def _repad(self) -> None:
        """261207-29: 단추마다 `pad_css` 를 다시 — 줄의 단추 꼴이 바뀐 뒤(단추는 줄 꼴을 따른다)."""
        for a in self.actions():
            w = self.widgetForAction(a)
            if isinstance(w, QToolButton):
                css = self.pad_css(w, a)
                if w.styleSheet() != css:
                    w.setStyleSheet(css)

    def _on_action_changed(self) -> None:
        """261201-5: 액션 하나가 바뀔 때 — 구분선·짧은 이름은 곧바로(싸다), 폭 재기는 모아서 이벤트 한 번에(사진 모드 전환 한 번에
        줄마다 80번 sizeHint·activate 하던 것, 사진 보기 SOT §4.2 전환 정지)."""
        self._sync_seps(fit=False)
        if not self._fit_pending:                # 단발 하나만 건다(반복 타이머 아님 — 응답성 SOT §6 '간격 0 반복 QTimer')
            self._fit_pending = True
            QTimer.singleShot(0, self._fit_later)

    def _fit_later(self) -> None:
        try:
            self._fit_pending = False
            self._fit_spacers()
        except RuntimeError:                     # 그 사이 줄이 지워졌다
            pass

    def _sync_seps(self, fit: bool = True) -> None:
        """261025-1: 구분선은 **양쪽에 보이는 단추가 있을 때만** — 묶음 전체가 숨으면(한국 전용·키 게이팅) 구분선이 겹쳐 보이지 않게."""
        show = {}
        seen = False            # 앞에 보이는 단추가 있었나
        pend = None             # 아직 뒤쪽 단추를 기다리는 구분선
        for a in self.actions():
            if a.isSeparator():
                if pend is None and seen:
                    pend = a
                else:
                    show[a] = False          # 앞에 단추가 없거나, 이미 기다리는 구분선이 있다
                continue
            w = self.widgetForAction(a)
            if w is None or w.property("ribbonSpacer") or not a.isVisible():
                continue
            if pend is not None:
                show[pend] = True
                pend = None
            seen = True
        if pend is not None:
            show[pend] = False
        for s, on in show.items():
            if s.isVisible() != on:
                s.setVisible(on)
        self._apply_short()
        if fit:
            self._fit_spacers()             # 단추가 숨거나 보이면 폭도 다시 잰다(액션 바뀜은 `_on_action_changed` 가 모아서)

    def _apply_short(self) -> None:
        """261031-13(디자인 SOT §2.9.7): 탭에서만 쓰는 짧은 이름 — 액션이 바뀌면 단추가 글을 되돌리므로 그때마다 다시 넣는다."""
        if not self.use_short:
            return
        for a in self.actions():
            short = a.property("ribbonShort")
            if short:
                w = self.widgetForAction(a)
                if isinstance(w, QToolButton) and w.text() != short:
                    w.setText(short)

    def buttons(self) -> list:
        """보이는 단추(빈 칸 제외) — 차례대로."""
        out = []
        for a in self.actions():
            if a.isSeparator():
                continue
            w = self.widgetForAction(a)
            if w is not None and not w.property("ribbonSpacer") and w.isVisible():
                out.append(w)
        return out

    def groups(self) -> list:
        """구분선으로 나뉜 보이는 단추 묶음."""
        gs, cur = [], []
        for a in self.actions():
            if a.isSeparator():
                if not a.isVisible():            # 숨긴 구분선(빈 묶음 사이)은 경계가 아니다
                    continue
                if cur:
                    gs.append(cur)
                cur = []
                continue
            w = self.widgetForAction(a)
            if w is not None and not w.property("ribbonSpacer") and w.isVisible():
                cur.append(w)
        if cur:
            gs.append(cur)
        return gs

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(GROUP_BG[bool(self.dark)]))
        for g in self.groups():
            x0 = min(w.geometry().left() for w in g) - GROUP_PAD_X
            x1 = max(w.geometry().right() for w in g) + GROUP_PAD_X
            y0 = min(w.geometry().top() for w in g) - 1
            y1 = max(w.geometry().bottom() for w in g) + 1
            p.drawRoundedRect(QRectF(x0, y0, x1 - x0 + 1, y1 - y0 + 1), GROUP_RADIUS, GROUP_RADIUS)
        p.end()


class Ribbon(QWidget):
    """탭 줄 + 세부 줄. `QMainWindow.setMenuWidget` 자리에 놓는다."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ribbon")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # 탭 줄: [왼쪽 빈 칸][탭 묶음][오른쪽 칸(검색창)] — 양쪽 같은 늘림·같은 힌트 → 탭 묶음이 늘 창 가운데(§2.9.3)
        self.tab_row = QWidget(self)
        self.tab_row.setObjectName("ribbonTabRow")
        self.tab_row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        h = QHBoxLayout(self.tab_row)
        h.setContentsMargins(6, 2, 6, 0)
        h.setSpacing(0)
        self.left_fill = _SideBox(self.tab_row)
        self.tabs_box = QWidget(self.tab_row)
        self._tabs_lay = QHBoxLayout(self.tabs_box)
        self._tabs_lay.setContentsMargins(0, 0, 0, 0)
        self._tabs_lay.setSpacing(2)
        self.right_box = _SideBox(self.tab_row)
        self._right_lay = QHBoxLayout(self.right_box)
        self._right_lay.setContentsMargins(0, 0, 0, 0)
        self._right_lay.addStretch(1)
        h.addWidget(self.left_fill, 1)
        h.addWidget(self.tabs_box, 0)
        h.addWidget(self.right_box, 1)
        v.addWidget(self.tab_row)

        self.stack = QStackedWidget(self)
        v.addWidget(self.stack)

        self._tabs = {}          # key → 탭 단추
        self._rows = {}          # key → RibbonRow
        self._menus = {}         # key → QMenu(메뉴에서 오는 줄)
        self._order = []
        self._dirty = set()
        self._rows_visible = True
        self._peek = False               # 리본을 숨겨 둔 채 탭을 눌러 잠깐 보이는 중(§2.9.6)
        self.context_menu_provider = None   # 우클릭 메뉴를 만드는 함수(MainWindow 가 넣는다)
        self.dark = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(REBUILD_MS)
        self._timer.timeout.connect(self._rebuild_dirty)

    # ── 탭 ─────────────────────────────────────────────
    def add_tab(self, key: str, title: str, menu=None) -> RibbonRow:
        b = QToolButton(self.tabs_box)
        b.setObjectName("ribbonTab")
        b.setText(title)                 # '파일(&F)' — Alt+F 가 이 탭을 고른다
        b.setCheckable(True)
        b.setAutoExclusive(True)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.clicked.connect(lambda _=False, k=key: self.select(k))
        self._tabs_lay.addWidget(b)
        row = RibbonRow(short_text(title), self.stack)
        row.actionTriggered.connect(lambda _a: self.end_peek())
        self.stack.addWidget(row)
        self._tabs[key] = b
        self._rows[key] = row
        self._order.append(key)
        if menu is not None:
            self._menus[key] = menu
            menu.installEventFilter(self)
            menu.triggered.connect(lambda _a: self.end_peek())     # ▾ 펼침 안의 명령도(하위 메뉴는 위로 전해진다)
            self._fill_from_menu(key)
        if len(self._order) == 1:
            self.select(key)
        return row

    def select(self, key: str) -> None:
        if key not in self._tabs:
            return
        self._tabs[key].setChecked(True)
        if key in self._dirty:
            self._fill_from_menu(key)
        self.stack.setCurrentWidget(self._rows[key])
        if not self._rows_visible:          # 261025-5(§2.9.6): 리본을 숨겨 두었으면 탭을 누를 때 **잠깐** 보인다
            self._start_peek()

    # ── 잠깐 보이기(§2.9.6, 사용자 지시) — 명령을 고르거나 리본 밖을 누르면 다시 숨는다 ──
    def _start_peek(self) -> None:
        if not self._peek:
            self._peek = True
            QApplication.instance().installEventFilter(self)
        self.stack.setVisible(True)

    def end_peek(self) -> None:
        if not self._peek:
            return
        self._peek = False
        QApplication.instance().removeEventFilter(self)
        if not self._rows_visible:
            self.stack.setVisible(False)

    def peeking(self) -> bool:
        return self._peek

    def contextMenuEvent(self, ev):
        """261025-5(§2.9.6): 탭 줄·리본 바탕 우클릭 — '리본 메뉴 보이기'·'모음 메뉴 관리...'.
        261128-3(§2.9.5): 단추의 액션에 `ribbon_context`(메뉴를 만드는 함수)가 있으면 그 단추 위에서는 그 메뉴."""
        w = self.childAt(ev.pos())
        while w is not None and w is not self and not isinstance(w, QToolButton):
            w = w.parentWidget()
        a = w.defaultAction() if isinstance(w, QToolButton) else None
        own = getattr(a, "ribbon_context", None) if a is not None else None
        if callable(own):
            m = own()
            if m is not None:
                run_menu(m, ev.globalPos())          # 261211-154: 메뉴를 만드는 함수는 늘 새 메뉴 — 닫히면 지운다(응답성 SOT §9.2)
            ev.accept()
            return
        fn = self.context_menu_provider
        if fn is None:
            return super().contextMenuEvent(ev)
        m = fn()
        if m is not None:
            run_menu(m, ev.globalPos())
        ev.accept()

    def current_key(self) -> str:
        for k, b in self._tabs.items():
            if b.isChecked():
                return k
        return ""

    def tab_button(self, key: str):
        return self._tabs.get(key)

    def row(self, key: str):
        return self._rows.get(key)

    def keys(self) -> list:
        return list(self._order)

    # ── 메뉴에서 오는 줄 ─────────────────────────────────
    def _fill_from_menu(self, key: str) -> None:
        self._dirty.discard(key)
        menu = self._menus.get(key)
        if menu is None:
            return
        items = []
        for a in menu.actions():
            items.append(None if a.isSeparator() else a)    # 빈 묶음 사이 구분선은 RibbonRow 가 숨긴다
        self._rows[key].set_items(items)

    def eventFilter(self, obj, ev):
        if self._peek and ev.type() == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget) and obj.isWindow() is False:
            # 잠깐 보이는 중 리본 밖을 누르면 숨긴다 — 펼친 ▾ 메뉴(팝업) 안은 리본의 일로 본다
            if not (obj is self or self.isAncestorOf(obj) or QApplication.activePopupWidget() is not None):
                self.end_peek()
        if ev.type() in (QEvent.Type.ActionAdded, QEvent.Type.ActionRemoved):
            for k, m in self._menus.items():
                if m is obj:
                    self._dirty.add(k)
                    self._timer.start()
        return False

    def _rebuild_dirty(self) -> None:
        for k in list(self._dirty):
            self._fill_from_menu(k)

    # ── 모음 ────────────────────────────────────────────
    def set_collection(self, actions) -> None:
        """actions: QAction 또는 None(구분선) — 사용자가 고른 차례(디자인 SOT §2.9·§2.9.4)."""
        row = self._rows.get(COLLECTION)
        if row is not None:
            row.set_items(actions)

    # ── 검색창·보이기·테마 ───────────────────────────────
    def set_search(self, w: QWidget) -> None:
        # 창이 좁으면 SEARCH_W → SEARCH_MIN_W 로 줄어든다(탭 묶음은 가운데 그대로, §2.9.3 261104-15)
        w.setMinimumWidth(SEARCH_MIN_W)
        w.setMaximumWidth(SEARCH_W)
        w.setSizePolicy(QSizePolicy.Policy.Expanding, w.sizePolicy().verticalPolicy())
        self._right_lay.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_rows_visible(self, on: bool) -> None:
        self._rows_visible = bool(on)
        if self._rows_visible:
            self.end_peek()
        self.stack.setVisible(self._rows_visible or self._peek)

    def rows_visible(self) -> bool:
        return self._rows_visible

    @staticmethod
    def button_css(dark: bool) -> str:
        """리본 단추 — 일반은 옅게, 드롭다운(▾)은 진하게(§2.9.3 표, 원본 `BTN`·`BTN_DROP`)."""
        d = bool(dark)
        css = ""
        for sel, (bg, bd, fg) in (("QToolButton", BTN[d]), ('QToolButton[ribbonDrop="true"]', BTN_DROP[d])):
            css += (f"{sel}{{background:{bg};border:1px solid {bd};border-radius:3px;padding:2px 8px;margin:1px;color:{fg};}}"
                    f"{sel}:hover{{border-color:{'#909090' if not d else '#8a8a92'};}}")
        css += ("QToolButton:pressed{background:%s;}" % ("#bdbdbd" if not d else "#2f2f33"))
        css += "QToolButton:disabled{color:%s;}" % BTN_OFF_FG[d]
        return css

    def apply_style(self, dark: bool, button_css: str = "") -> None:
        self.dark = bool(dark)
        d = self.dark
        fg = "#e8e8e8" if dark else "#222"
        hover = "rgba(255,255,255,0.08)" if dark else "rgba(0,0,0,0.06)"
        self.tab_row.setStyleSheet(
            f"QWidget#ribbonTabRow{{background:{TAB_ROW_BG[d]};}}"
            "QToolButton#ribbonTab{background:transparent;border:none;"
            f"border-bottom:{TAB_BAR_PX}px solid transparent;padding:3px 12px 2px 12px;color:{fg};}}"
            f"QToolButton#ribbonTab:hover{{background:{hover};}}"
            f"QToolButton#ribbonTab:checked{{border-bottom-color:{TAB_BAR_COLOR};}}")
        css = button_css or self.button_css(d)
        for r in self._rows.values():
            r.dark = d
            r.setStyleSheet(f"QToolBar{{background:{ROW_BG[d]};border:none;border-top:1px solid {ROW_BORDER[d]};}}"
                            + css + "QToolBar::separator{width:12px;background:transparent;}")
            for a in r.actions():               # 261128-4: 분류명(글 MARK_FG·그림 MARK_GRAY)도 이 테마로 다시
                if a.property("ribbonMark") and hasattr(a, "refresh"):
                    a.refresh()
            r.update()


class RibbonCustomizePanel(QWidget):
    """`모음` 사용자 지정(디자인 SOT §2.9.4) — 왼쪽 탭별 명령, 오른쪽 모음 차례.
    261107-12(디자인 SOT §2.14): 환경설정 '고급 › 리본 메뉴' 쪽의 판. 차례가 바뀌면 `changed`."""

    SEP_LABEL = "──── " + "{sep}" + " ────"
    changed = pyqtSignal()

    def __init__(self, catalog, current, labels, parent=None):
        """catalog: [(탭 이름, [명령 id, ...]), ...] · current: 지금 모음(id·SEP) · labels: id → 단추 이름."""
        super().__init__(parent)
        self._labels = dict(labels)
        self._sep_text = self.SEP_LABEL.format(sep=tr("구분선"))

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        info = QLabel(tr("왼쪽에서 명령을 골라 '모음' 탭에 넣습니다. 차례는 오른쪽 목록 차례입니다."))
        info.setWordWrap(True)
        v.addWidget(info)
        h = QHBoxLayout()
        v.addLayout(h, 1)

        lv = QVBoxLayout()
        lv.addWidget(QLabel(tr("명령 고르기")))
        self.ed_find = QLineEdit()                         # 찾기 칸은 목록 위(디자인 SOT §4.9.1, 261205-26)
        self.ed_find.setPlaceholderText(tr("명령 찾기"))
        self.ed_find.setClearButtonEnabled(True)
        self.ed_find.textChanged.connect(lambda _t: self._sync_tree())
        lv.addWidget(self.ed_find)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)   # 여러 개 넣기(§4.9.1)
        self.tree.setMinimumHeight(260)
        for title, ids in catalog:
            top = QTreeWidgetItem([short_text(title)])
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            for cid in ids:
                it = QTreeWidgetItem([self._labels.get(cid, cid)])
                it.setData(0, Qt.ItemDataRole.UserRole, cid)
                top.addChild(it)
            self.tree.addTopLevelItem(top)
        self.tree.expandAll()
        lv.addWidget(self.tree, 1)
        h.addLayout(lv, 1)

        from viewer.widgets.icons import themed_icon as _ti   # 261128-10(디자인 SOT §4.8 ②): ▲▼ → 파란 꺾쇠 ∧ ∨
        from viewer.widgets.transfer_buttons import TransferButtons   # 가운데 단추 줄은 공용(디자인 SOT §4.9, 261205-21)
        self.transfer = TransferButtons(self)
        self.btn_add, self.btn_remove = self.transfer.btn_add, self.transfer.btn_remove
        self.btn_sep = self.transfer.extra_in(tr("구분선"), arrow=False)
        self.btn_up = self.transfer.tail(QPushButton(_ti("chevron_up", accent=True, dpr=2.0), ""))
        self.btn_down = self.transfer.tail(QPushButton(_ti("chevron_down", accent=True, dpr=2.0), ""))
        self.btn_up.setToolTip(tr("위로"))
        self.btn_down.setToolTip(tr("아래로"))
        for b, fn in ((self.btn_add, self._add), (self.btn_remove, self._remove), (self.btn_sep, self._add_sep),
                      (self.btn_up, lambda: self._move(-1)), (self.btn_down, lambda: self._move(1))):
            b.clicked.connect(fn)
        h.addWidget(self.transfer)

        rv = QVBoxLayout()
        self.lbl_list = QLabel(tr("모음"))
        rv.addWidget(self.lbl_list)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setMinimumHeight(260)
        rv.addWidget(self.list, 1)
        h.addLayout(rv, 1)
        self._load(current)
        m = self.list.model()
        for sig in (m.rowsInserted, m.rowsRemoved, m.rowsMoved):
            sig.connect(lambda *_: self.changed.emit())
        # 창 틀 §4.9.1(261205-26): 두 번 누르기(왼쪽 넣기·오른쪽 빼기)·Enter/Delete·빈 안내·개수·넣은 명령은 왼쪽에서 숨김.
        #   오른쪽은 한 줄씩(넣은 줄이 지금 줄 아래에 들어가고 ∧ ∨ 가 한 줄을 옮긴다 — §4.9.2)
        from viewer.widgets.transfer_buttons import count_title
        self.transfer.bind(self.tree, self.list, self._add, self._remove,
                           tr("모음이 비었습니다 — 왼쪽에서 골라 [추가 ›]"), count=(self.lbl_list, count_title(tr("모음"))))
        for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset):
            sig.connect(self._sync_tree_safe)
        self._sync_tree()

        row = QHBoxLayout()
        self.btn_default = QPushButton(tr("기본값으로"))
        self.btn_default.clicked.connect(lambda: self._load(DEFAULT_COLLECTION))
        row.addWidget(self.btn_default)
        row.addStretch(1)
        v.addLayout(row)

    def _item(self, cid: str) -> QListWidgetItem:
        it = QListWidgetItem(self._sep_text if cid == SEP else self._labels.get(cid, cid))
        it.setData(Qt.ItemDataRole.UserRole, cid)
        return it

    def _load(self, ids) -> None:
        self.list.clear()
        for cid in ids:
            if cid == SEP or cid in self._labels:
                self.list.addItem(self._item(cid))

    def _ids_in_list(self) -> list:
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]

    def _insert(self, cid: str) -> None:
        row = self.list.currentRow()
        row = self.list.count() if row < 0 else row + 1
        self.list.insertItem(row, self._item(cid))
        self.list.setCurrentRow(row)

    def _sync_tree_safe(self, *_a) -> None:
        try:
            self._sync_tree()
        except RuntimeError:                              # 창을 지우는 중 — 슬롯 예외는 PyQt 에서 치명이다
            pass

    def _sync_tree(self) -> None:
        """넣은 명령은 왼쪽에서 숨기고, 찾기 칸 글이 든 명령만(묶음 머리는 보일 줄이 있을 때만) — §4.9.1(261205-26)."""
        have = set(self._ids_in_list())
        q = self.ed_find.text().strip().lower() if hasattr(self, "ed_find") else ""
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            shown = 0
            for j in range(top.childCount()):
                ch = top.child(j)
                hid = ch.data(0, Qt.ItemDataRole.UserRole) in have or (bool(q) and q not in ch.text(0).lower())
                ch.setHidden(hid)
                if hid:
                    ch.setSelected(False)
                shown += not hid
            top.setHidden(shown == 0)

    def _add(self) -> None:
        sel = [it for it in self.tree.selectedItems() if it.data(0, Qt.ItemDataRole.UserRole)]
        if not sel and self.tree.currentItem() is not None:
            sel = [self.tree.currentItem()]
        have = set(self._ids_in_list())
        for it in sel:                                   # 고른 차례대로 지금 줄 아래에
            cid = it.data(0, Qt.ItemDataRole.UserRole)
            if not cid or cid in have:                   # 같은 명령은 한 번만
                continue
            have.add(cid)
            self._insert(cid)

    def _add_sep(self) -> None:
        self._insert(SEP)

    def _remove(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)

    def _move(self, d: int) -> None:
        row = self.list.currentRow()
        new = row + d
        if row < 0 or not (0 <= new < self.list.count()):
            return
        it = self.list.takeItem(row)
        self.list.insertItem(new, it)
        self.list.setCurrentRow(new)

    def result_ids(self) -> list:
        return self._ids_in_list()


class RibbonCustomizeDialog(QDialog):
    """`RibbonCustomizePanel` 을 담은 창 — 앱은 환경설정 '리본 메뉴' 쪽을 쓴다(`open_settings(page="ribbon")`)."""

    def __init__(self, catalog, current, labels, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("모음 메뉴 관리"))
        self.resize(640, 480)
        v = QVBoxLayout(self)
        self.panel = RibbonCustomizePanel(catalog, current, labels, self)
        v.addWidget(self.panel, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        for name in ("tree", "list", "btn_add", "btn_remove", "btn_sep", "btn_up", "btn_down", "btn_default"):
            setattr(self, name, getattr(self.panel, name))     # 종전 이름 그대로(검사)

    def _load(self, ids) -> None:
        self.panel._load(ids)

    def _add(self) -> None:
        self.panel._add()

    def _add_sep(self) -> None:
        self.panel._add_sep()

    def _remove(self) -> None:
        self.panel._remove()

    def _move(self, d: int) -> None:
        self.panel._move(d)

    def result_ids(self) -> list:
        return self.panel.result_ids()
