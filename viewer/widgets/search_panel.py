"""우측 상단 - 검색바 + 결과 리스트.

v1.4.0:
 - P3: 책갈피 순 정렬을 bookmarks.json 트리 출현 순서로 (set_bookmark_order)
 - F8: 엑셀 내보내기 버튼 + exportRequested 시그널
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import re

from PyQt6.QtCore import Qt, QSize, QTimer, QEvent, QRect, pyqtSignal
from PyQt6.QtGui import QIcon, QFont, QFontMetrics, QPalette
from viewer.resources_path import resource_path
from viewer.modal_util import run_menu
from viewer.i18n import tr, tr_noop          # 261008: 화면 문구(다국어 SOT §6)
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QComboBox,
    QApplication,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)


class SearchBar(QWidget):
    searchRequested = pyqtSignal(str)
    prevMatch = pyqtSignal()
    nextMatch = pyqtSignal()
    screenshotRequested = pyqtSignal()
    screenshotPdfSaveRequested = pyqtSignal()
    queryCleared = pyqtSignal()
    favoriteRequested = pyqtSignal()      # v1.6.1 F4
    modeChanged = pyqtSignal()            # 261014-18(검색창 SOT §4.1): Aa·.* 토글
    scopeChanged = pyqtSignal()           # 261128-8(검색창 SOT §5.2): 검색 범위 지금 파일 ↔ 폴더

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)

        self.edit = QLineEdit()
        from viewer.widgets.search_ghost import SearchGhost   # 261117-42(검색창 SOT §6.1): 찾은 글은 떠나면 흐리게
        self.ghost = SearchGhost(self.edit)
        self.edit.setPlaceholderText(tr("검색...  (Enter: 검색, Ctrl+F: 포커스)"))
        self.edit.returnPressed.connect(self._emit_search)
        layout.addWidget(self.edit, 1)

        # 261014-18(검색창 SOT §4.1, 사용자 결정): 대소문자 구분·정규식 토글 — 일치 규칙은 search_match 한 곳
        from PyQt6.QtWidgets import QToolButton
        self.btn_case = QToolButton()
        self.btn_case.setText("Aa")
        self.btn_case.setCheckable(True)
        self.btn_case.setToolTip(tr("대소문자 구분"))
        self.btn_regex = QToolButton()
        self.btn_regex.setText(".*")
        self.btn_regex.setCheckable(True)
        self.btn_regex.setToolTip(tr("정규식 — 예: \\d{4}-\\d{2} (날짜), 표\\s*\\d+ (표 번호)"))
        for b in (self.btn_case, self.btn_regex):
            b.setFixedWidth(28)
            b.toggled.connect(lambda _=False: self.modeChanged.emit())
            layout.addWidget(b)
        # 261128-9(검색창 SOT §4.1): 한국어 화면엔 Aa 가 없다(대소문자 구분 늘 끔)
        from viewer.i18n import language, KO
        self._case_hidden = language() == KO
        if self._case_hidden:
            self.btn_case.setChecked(False)
            self.btn_case.hide()
        # 261128-34(검색창 SOT §4.3, 사용자 지시): [?] 단추 없앰 — .* Shift+클릭(켬/끔은 그대로)·검색칸 F1 → 도움말 창, 풍선 끝에 안내
        from viewer.widgets import search_help
        _more = "\n" + search_help.hint()
        for b in (self.btn_case, self.btn_regex):
            b.setToolTip(b.toolTip() + _more)
        self.btn_regex.installEventFilter(self)
        search_help.bind_f1(self.edit)

        # 261128-8(검색창 SOT §5.2, 사용자 결정 '아이콘 하나·누르면 바뀜'): 검색 범위 — 그림이 지금 범위(file/folder).
        #   켤 때마다 '파일'(기억하지 않는다)
        self._scope = "file"
        self.btn_scope = QToolButton()
        self.btn_scope.setFixedWidth(28)
        self.btn_scope.clicked.connect(self._toggle_scope)
        # 사용자 지시(같은 번호 덧붙임) '폴더/파일 버튼을 검색 바로 오른쪽에' — 검색칸 다음, Aa·.* 앞
        layout.insertWidget(layout.indexOf(self.edit) + 1, self.btn_scope)
        from viewer.widgets.icons import bind_theme_refresh
        bind_theme_refresh(self.btn_scope, self._paint_scope)

        # 261204-34(검색창 SOT §9.3, 사용자 결정 '검색창 결과 내 체크'): 켠 채 찾으면 지금 결과 안에서 — 범위 단추 바로 오른쪽, 켤 때마다 꺼짐
        from PyQt6.QtWidgets import QCheckBox
        self.chk_within = QCheckBox(tr("결과 내"))
        self.chk_within.setToolTip(tr("켜고 검색하면 지금 검색결과에 있는 쪽 안에서만 다시 찾습니다(두 말이 모두 있는 쪽) — 끄고 검색하면 전체에서"))
        layout.insertWidget(layout.indexOf(self.btn_scope) + 1, self.chk_within)

        # 261128-10(디자인 SOT §4.8 ②, 사용자 결정 '안 1 파란 가는 꺾쇠'): 파란 꺾쇠 — 종전 글리프 ◀▶
        # 261205-3(디자인 SOT §2.25 R2): 찾기 이전·다음 일치는 어디서나 위아래 ∧ ∨(chevron_up/down) — 법령 창 찾기 바와 같게(종전 ‹ ›)
        self.btn_prev = QPushButton()
        self.btn_prev.setFixedWidth(28)
        # 261201-1(디자인 SOT §2.9.2 '단추 툴팁의 키'): 키는 글이 아니라 툴팁 끝 키캡 — 설정에서 바꾸면 따라간다
        from viewer.widgets import key_hints as _kh
        self.btn_prev.setToolTip(tr("이전 일치"))      # 261205-3(디자인 SOT §2.25 R2): 다른 찾기 바와 같은 이름
        _kh.bind(self.btn_prev, "prev_match")
        self.btn_prev.clicked.connect(self.prevMatch.emit)
        layout.addWidget(self.btn_prev)

        self.btn_next = QPushButton()
        self.btn_next.setFixedWidth(28)
        self.btn_next.setToolTip(tr("다음 일치"))      # 261205-3(디자인 SOT §2.25 R2): 다른 찾기 바와 같은 이름
        _kh.bind(self.btn_next, "next_match")
        self.btn_next.clicked.connect(self.nextMatch.emit)
        layout.addWidget(self.btn_next)

        self.match_label = QLabel("0 / 0")
        self.match_label.setStyleSheet("color: #666; min-width: 50px;")
        layout.addWidget(self.match_label)

        # v1.6.1 F4: 즐겨찾기 추가 (검색바 오른쪽 끝)
        self.btn_fav = QPushButton()                 # 261128-10(디자인 SOT §4.8 ①): 그린 별 — 종전 이모지 ⭐
        self.btn_fav.setFixedWidth(28)
        self.btn_fav.setToolTip(tr("현재 검색어를 즐겨찾기에 추가"))
        self.btn_fav.clicked.connect(self.favoriteRequested.emit)
        layout.addWidget(self.btn_fav)
        bind_theme_refresh(self.btn_prev, self._paint_nav)

    def _paint_nav(self) -> None:
        """261128-10(디자인 SOT §4.8): 이전·다음 파란 꺾쇠·즐겨찾기 별 — 테마가 바뀌면 다시."""
        from viewer.widgets.icons import themed_icon
        self.btn_prev.setIcon(themed_icon("chevron_up", accent=True))     # 261205-3(디자인 SOT §2.25 R2): 찾기 이전·다음 = ∧ ∨
        self.btn_next.setIcon(themed_icon("chevron_down", accent=True))
        self.btn_fav.setIcon(themed_icon("star"))

        # v1.5.0 M7: 검색바의 📷/💾 버튼은 스크린샷 패널로 이동.
        # 시그널 (screenshotRequested, screenshotPdfSaveRequested) 은 호환 보존.

    def _emit_search(self):
        text = self.edit.text().strip()
        if not text:
            self.queryCleared.emit()
        else:
            self.searchRequested.emit(text)

    def _open_help(self) -> None:
        from viewer.widgets.search_help import open_help
        open_help(self.window())

    _SHIFT_EVENTS = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick)

    def eventFilter(self, obj, event):
        """261128-34(검색창 SOT §4.3): `.*` 를 Shift+클릭하면 도움말 창만 — 켬/끔은 바꾸지 않는다(누름·뗌·두 번 누름 모두 먹음)."""
        if (obj is self.btn_regex and event.type() in self._SHIFT_EVENTS
                and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            if (event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
                    and self.btn_regex.rect().contains(event.position().toPoint())):
                self._open_help()
            return True
        return super().eventFilter(obj, event)

    def scope(self) -> str:
        """261128-8(검색창 SOT §5.2): 검색 범위 — "file"(지금 보는 파일) 또는 "folder"(책갈피창 목록 전체)."""
        return self._scope

    def set_scope(self, scope: str) -> None:
        scope = "folder" if scope == "folder" else "file"
        if scope != self._scope:
            self._scope = scope
            self._paint_scope()
            self.scopeChanged.emit()

    def within(self) -> bool:
        """261204-34(검색창 SOT §9.3): '결과 내' 체크 — 켜져 있으면 다음 검색은 지금 결과 안에서."""
        return self.chk_within.isChecked()

    def _toggle_scope(self) -> None:
        self.set_scope("folder" if self._scope == "file" else "file")

    def _paint_scope(self) -> None:
        from viewer.widgets.icons import themed_icon
        b = self.btn_scope
        if self._scope == "file":
            b.setIcon(themed_icon("file"))
            b.setToolTip(tr("검색 범위: 지금 보는 파일 — 누르면 폴더 전체"))
        else:
            b.setIcon(themed_icon("folder"))
            b.setToolTip(tr("검색 범위: 폴더(책갈피창의 파일 전체) — 누르면 지금 보는 파일"))

    def mode(self):
        """`(대소문자, 정규식)` 또는 None(둘 다 꺼짐 — 종전 검색)."""
        from viewer.search_match import mode_of
        case = self.btn_case.isChecked() and not self._case_hidden    # 261128-9: 한국어 화면은 늘 끔(기억된 값 무시)
        return mode_of(case, self.btn_regex.isChecked())

    def set_mode(self, case: bool, regex: bool) -> None:
        if self._case_hidden:
            case = False                              # 261128-9(검색창 SOT §4.1): 한국어 화면 — 기억된 search_case·즐겨찾기 case 무시
        for b, v in ((self.btn_case, case), (self.btn_regex, regex)):
            b.blockSignals(True)
            b.setChecked(bool(v))
            b.blockSignals(False)

    def set_invalid(self, why: str = "") -> None:
        """틀린 정규식 — 검색칸을 붉게(빈 글이면 되돌린다)."""
        self.edit.setStyleSheet("QLineEdit { border: 1px solid #d33; }" if why else "")
        self.edit.setToolTip(why)

    def set_match_position(self, current: int, total: int):
        self.match_label.setText(f"{current} / {total}")

    def focus_search(self):
        self.edit.setFocus()
        self.edit.selectAll()

    def set_context_label(self, label: str = ""):
        """검색 대상 표시 — 우측창(건설기준/법령/특허) 활성 시 '○○ 내용 검색', 없으면 PDF 기본."""
        if label:
            self.edit.setPlaceholderText(tr('{label} 내용 검색...  (Ctrl+F)').format(label=label))
        else:
            self.edit.setPlaceholderText(tr("검색...  (Enter: 검색, Ctrl+F: 포커스)"))

    def current_query(self) -> str:
        return self.edit.text().strip()


_SNIP_MARK = re.compile(r"<([^<>]*)>")


def snippet_hits(snippet: str, query: str, mode=None):
    """261204-34(검색창 SOT §9.2): 색인 조각 글(첫 일치를 `<…>` 로 표시) → (화면 글, 굵게 할 자리 `[(시작, 끝)]`).

    굵게 할 자리 = 색인이 표시한 첫 일치 + 같은 조각 안에서 질의의 긍정 낱말 모두(`Query.pattern()`, §4.2) —
    대소문자·정규식을 켰으면(`mode`) `Matcher.spans`(§4.1). 겹치거나 붙은 자리는 하나로."""
    raw = str(snippet or "")
    plain, spans = raw, []
    m = _SNIP_MARK.search(raw)
    if m:
        plain = raw[:m.start()] + m.group(1) + raw[m.end():]
        if m.group(1):
            spans.append((m.start(), m.start() + len(m.group(1))))
    try:
        if mode and (mode[0] or mode[1]):
            from viewer.search_match import Matcher
            spans += list(Matcher(query, bool(mode[0]), bool(mode[1])).spans(plain))
        elif query:
            from viewer.query import parse
            pat = parse(query).pattern()
            if pat is not None:
                spans += [(x.start(), x.end()) for x in pat.finditer(plain) if x.end() > x.start()]
    except Exception:
        pass                                          # 틀린 정규식 등 — 색인 표시만
    out: list = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return plain, out


class _SnippetDelegate(QStyledItemDelegate):
    """261204-34(검색창 SOT §9.2, 사용자 결정 '굵게만'): 쪽 줄 `내용` 칸 — 찾은 말만 굵게. 바탕·색은 칠하지 않는다(디자인 SOT §2.6)."""

    def paint(self, painter, option, index):
        hits = index.data(SearchResults.DATA_HITS)
        if not hits:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, opt.widget).adjusted(2, 0, -2, 0)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        group = (QPalette.ColorGroup.Normal if opt.state & QStyle.StateFlag.State_Enabled
                 else QPalette.ColorGroup.Disabled)
        color = opt.palette.color(group, role)
        normal = QFont(opt.font)
        bold = QFont(opt.font)
        bold.setBold(True)
        segs, pos = [], 0
        for a, b in hits:
            a, b = max(a, pos), min(b, len(text))
            if a > pos:
                segs.append((text[pos:a], False))
            if b > a:
                segs.append((text[a:b], True))
            pos = max(pos, b)
        if pos < len(text):
            segs.append((text[pos:], False))
        painter.save()
        painter.setPen(color)
        x, right = rect.left(), rect.right()
        ell = "…"
        for i, (s, is_bold) in enumerate(segs):
            f = bold if is_bold else normal
            fm = QFontMetrics(f)
            w = fm.horizontalAdvance(s)
            painter.setFont(f)
            if x + w > right:                         # 칸을 넘는다 — 들어가는 만큼 + '…'
                s = fm.elidedText(s, Qt.TextElideMode.ElideRight, max(0, right - x))
                painter.drawText(QRect(x, rect.top(), max(0, right - x), rect.height()),
                                 int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), s or ell)
                break
            painter.drawText(QRect(x, rect.top(), w, rect.height()),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), s)
            x += w
        painter.restore()


class SearchResults(QWidget):
    """검색 결과 리스트."""
    resultActivated = pyqtSignal(str, int, str)
    exportRequested = pyqtSignal()         # v1.4.0 F8
    screenshotForResultRequested = pyqtSignal()   # v1.5.0 M6

    DATA_FILE = Qt.ItemDataRole.UserRole + 0
    DATA_PAGE = Qt.ItemDataRole.UserRole + 1
    DATA_QUERY = Qt.ItemDataRole.UserRole + 2
    DATA_EMPTY = Qt.ItemDataRole.UserRole + 3     # 261128-8(검색창 SOT §5.2): '검색결과 없음' 을 단 지금 파일 줄(경로)
    DATA_HITS = Qt.ItemDataRole.UserRole + 4      # 261204-34(검색창 SOT §9.2): 조각 글에서 굵게 할 자리 [(시작, 끝)]
    # 261128-7(검색창 SOT §7): 키보드로 줄을 옮기면 키가 이만큼 멈춘 뒤 마지막 줄 하나만 본문이 따라간다
    KEY_FOLLOW_MS = 120
    _NAV_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
                 Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_Left, Qt.Key.Key_Right)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._results: list = []
        self._query = ""
        self._empty_file = None                # 261128-8: 결과가 없는 지금 파일 — 그 줄 아래 '검색결과 없음'
        self.match_mode = None                 # 261204-34(§9.2): 결과를 만든 (대소문자, 정규식) — 굵게 할 자리를 같은 규칙으로. app 이 검색마다 넣는다
        self._order_map: dict = {}             # v1.4.0 P3
        self._order_map_norm: dict = {}        # 260827: 경로 정규화 키(대소문자/구분자 무시)
        self._build_ui()

    @staticmethod
    def _norm_key(p) -> str:
        """260827: 경로 정규화 키. 260628: 표준 `pathutil.norm_key` 위임(SOT §7.0)."""
        from viewer.pathutil import norm_key
        return norm_key(p)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        head = QHBoxLayout()
        head.setContentsMargins(4, 0, 4, 0)
        head.addWidget(QLabel(tr("검색 결과")))
        head.addStretch(1)
        head.addWidget(QLabel(tr("정렬")))
        self.sort_combo = QComboBox()
        # 260827: '책갈피 순'(책갈피창 파일 정렬 + 페이지 순)을 기본으로.
        # 261008(다국어 SOT §5): 보이는 글자 + 내부 키 — 정렬은 키로 고른다
        for _t, _k in ((tr_noop("책갈피 순"), "book"), (tr_noop("이름 순"), "name"),
                       (tr_noop("횟수 순"), "count")):
            self.sort_combo.addItem(tr(_t), _k)
        self.sort_combo.setCurrentIndex(0)
        self.sort_combo.currentIndexChanged.connect(lambda _: self._render_results())
        head.addWidget(self.sort_combo)

        # v1.6.1 S3: 엑셀 그림 + "저장". 261128-10(디자인 SOT §4.8 ④, 사용자 결정 '안 A 형식 색 배지'): 엑셀 형식 배지 — 종전 MS 로고 excel.png
        from viewer.widgets.icons import file_kind_icon, bind_theme_refresh, BTN_ICON_PX
        self.btn_excel = QPushButton(tr(" 저장"))
        self.btn_excel.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
        bind_theme_refresh(self.btn_excel, lambda: self.btn_excel.setIcon(file_kind_icon("XLSX", size=BTN_ICON_PX)))
        self.btn_excel.setToolTip(tr("현재 결과를 엑셀(.xlsx)로 저장"))
        self.btn_excel.clicked.connect(self.exportRequested.emit)
        head.addWidget(self.btn_excel)

        # v1.6.1 S4: 카메라 + "캡쳐". 디자인 SOT §4.6: 본문 도구 줄 캡쳐 단추와 같은 그린 카메라(종전 screenshot.png) —
        #   테마가 바뀌면 메인 창 _set_fav_icons 가 colorIcon 표시를 보고 다시 그린다
        from viewer.widgets.icons import color_icon
        self.btn_shot_result = QPushButton(tr(" 전체 캡처"))     # 261205-3(디자인 SOT §2.25 R4): 표기는 '캡처' 하나
        self.btn_shot_result.setIcon(color_icon("camera"))
        self.btn_shot_result.setIconSize(QSize(16, 16))
        self.btn_shot_result.setProperty("colorIcon", "camera")
        self.btn_shot_result.setToolTip(tr("검색결과의 모든 매치 페이지를 일괄 캡처"))
        self.btn_shot_result.clicked.connect(self.screenshotForResultRequested.emit)
        head.addWidget(self.btn_shot_result)

        layout.addLayout(head)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("내용"), tr("페이지"), tr("횟수")])
        self.tree.setColumnWidth(0, 240)
        self.tree.setColumnWidth(1, 50)
        self.tree.setColumnWidth(2, 40)
        self.tree.itemActivated.connect(self._on_activated)
        self.tree.itemClicked.connect(self._on_activated)
        # 261128-7(검색창 SOT §7): 키보드로 현재 줄이 바뀌면 누른 것과 같은 길 — 키가 멈춘 뒤 마지막 줄만
        self._kbd = False
        self._follow_t = QTimer(self)
        self._follow_t.setSingleShot(True)
        self._follow_t.setInterval(self.KEY_FOLLOW_MS)
        self._follow_t.timeout.connect(self._follow_current)
        self.tree.installEventFilter(self)
        self.tree.currentItemChanged.connect(self._on_current_changed)
        # 261204-34(검색창 SOT §9.1·§9.2): 찾은 말 굵게 · 오른쪽 누름 메뉴 모두 펼치기·접기
        self.tree.setItemDelegateForColumn(0, _SnippetDelegate(self.tree))
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.tree, 1)

    def _on_context_menu(self, pos) -> None:
        """261204-34(검색창 SOT §9.1, 사용자 지시): 모두 펼치기 · 모두 접기(보기 묶음). 결과가 없으면 끈 채·툴팁에 까닭."""
        from viewer.widgets.ctx_menu import CtxMenu
        m = CtxMenu(self.tree)
        m.group("view")
        has = any(self.tree.topLevelItem(i).childCount() for i in range(self.tree.topLevelItemCount()))
        a_exp = m.addAction(tr("모두 펼치기"))
        a_exp.triggered.connect(self.tree.expandAll)
        a_col = m.addAction(tr("모두 접기"))
        a_col.triggered.connect(self.tree.collapseAll)
        for a in (a_exp, a_col):
            a.setEnabled(has)
            if not has:
                a.setToolTip(tr("검색 결과가 없습니다."))
        run_menu(m, self.tree.viewport().mapToGlobal(pos))

    def set_bookmark_order(self, order_map: dict):
        """v1.4.0 P3: 파일 절대경로 -> 출현 순번(책갈피창 시각 순서)."""
        self._order_map = dict(order_map or {})
        self._order_map_norm = {self._norm_key(k): v for k, v in self._order_map.items()}
        self._render_results()

    def set_results(self, query: str, results: list, empty_file=None):
        """empty_file — 261128-8(검색창 SOT §5.2): 결과가 없는 지금 파일. 그 파일 줄과 아래 '검색결과 없음' 줄을 넣는다."""
        self._query = query
        self._results = results
        self._empty_file = str(empty_file) if empty_file else None
        self._render_results()

    def current_query(self) -> str:
        """v1.6.6: 현재 결과를 생성한 검색어 (일괄 캡쳐 시 형광펜 대상)."""
        return self._query or ""

    def get_displayed_results(self) -> list:
        """엑셀 저장 등 외부에서 사용할 현재 표시 순서의 결과."""
        if not self._results:
            return []
        from collections import defaultdict
        groups: dict = defaultdict(list)
        for r in self._results:
            groups[r.file_path].append(r)
        ordered = self._sorted_groups(groups)
        flat: list = []
        for _, page_results in ordered:
            for r in sorted(page_results, key=lambda x: x.page_index):
                flat.append(r)
        return flat

    def _sorted_groups(self, groups: dict):
        import os
        sort_key = self.sort_combo.currentData()
        if sort_key == "count":
            return sorted(groups.items(),
                          key=lambda kv: -sum(r.match_count for r in kv[1]))
        if sort_key == "name":
            return sorted(groups.items(),
                          key=lambda kv: os.path.basename(kv[0]).lower())
        # 책갈피 순(기본): 책갈피창 파일 순서(order_map). 없으면 이름순 폴백.
        if self._order_map_norm:
            return sorted(
                groups.items(),
                key=lambda kv: (self._order_map_norm.get(self._norm_key(kv[0]), 10**9),
                                os.path.basename(kv[0]).lower()),
            )
        return sorted(groups.items(), key=lambda kv: os.path.basename(kv[0]).lower())

    def _render_results(self):
        self.tree.clear()
        if not self._results and not self._empty_file:
            return
        from collections import defaultdict
        groups = defaultdict(list)
        for r in self._results:
            groups[r.file_path].append(r)
        if self._empty_file and not any(self._norm_key(f) == self._norm_key(self._empty_file) for f in groups):
            groups[self._empty_file] = []          # 261128-8: 결과 없는 지금 파일 — 다른 파일 줄과 같은 차례 규칙

        ordered = self._sorted_groups(groups)
        for file_path, page_results in ordered:
            self._add_group(file_path, page_results)

    def _add_group(self, file_path, page_results) -> None:
        """파일 줄 하나와 그 쪽 줄들(§9). 결과가 없으면 '검색결과 없음' 줄(261128-8)."""
        if not page_results:                   # 261128-8(검색창 SOT §5.2): 지금 파일 줄 + '검색결과 없음' — 누르거나 키로 가도 가지 않는다
            top = QTreeWidgetItem([Path(file_path).stem, "", "0"])
            top.setData(0, self.DATA_EMPTY, file_path)
            top.setToolTip(0, file_path)
            self.tree.addTopLevelItem(top)
            none = QTreeWidgetItem([tr("검색결과 없음"), "", ""])
            none.setForeground(0, self.palette().placeholderText())
            top.addChild(none)
            top.setExpanded(True)
            return
        total = sum(r.match_count for r in page_results)
        top = QTreeWidgetItem([Path(file_path).stem, "", f"{total}"])  # v1.6.0 S7: .pdf 제거
        top.setData(0, self.DATA_FILE, file_path)
        top.setData(0, self.DATA_PAGE, page_results[0].page_index)
        top.setData(0, self.DATA_QUERY, self._query)
        top.setToolTip(0, file_path)
        self.tree.addTopLevelItem(top)

        for r in sorted(page_results, key=lambda x: x.page_index):
            # 261204-34(§9.2): 종전 '<찾은말>' → '[찾은말]' 대신 표시를 떼고 찾은 말을 굵게(_SnippetDelegate)
            snip, hits = snippet_hits(r.snippet, self._query, self.match_mode)
            child = QTreeWidgetItem([snip, str(r.page_index + 1), str(r.match_count)])
            if hits:
                child.setData(0, self.DATA_HITS, hits)
            child.setData(0, self.DATA_FILE, file_path)
            child.setData(0, self.DATA_PAGE, r.page_index)
            child.setData(0, self.DATA_QUERY, self._query)
            top.addChild(child)
        top.setExpanded(True)

    # --- 261129-1(검색창 SOT §4.5): 찾은 것부터 묶음으로 ---------------------------------
    def begin_results(self, query: str) -> None:
        """새 검색 시작 — 목록을 비우고 묶음을 받을 준비."""
        self._query = query
        self._results = []
        self._empty_file = None
        self.tree.clear()

    def append_results(self, results: list) -> None:
        """묶음을 목록 끝에 붙인다 — 지우지 않고 파일 줄을 덧붙인다(펼친 줄·고른 줄·스크롤 그대로).
        묶음은 찾는 차례(= 목록 차례, 개수순이면 책갈피 순)로 온다. 같은 파일이 두 묶음에 걸치면 그 파일 줄에 잇는다."""
        if not results:
            return
        from collections import OrderedDict
        groups: "OrderedDict[str, list]" = OrderedDict()
        for r in results:
            groups.setdefault(r.file_path, []).append(r)
        self._results.extend(results)
        for file_path, rs in groups.items():
            n = self.tree.topLevelItemCount()
            last = self.tree.topLevelItem(n - 1) if n else None
            if last is not None and last.data(0, self.DATA_FILE) == file_path:
                idx = self.tree.indexOfTopLevelItem(last)
                self.tree.takeTopLevelItem(idx)               # 그 파일 것을 모두 모아 다시 넣는다(드묾)
                rs = [r for r in self._results if r.file_path == file_path]
            self._add_group(file_path, rs)

    def finish_results(self, query: str, results: list, empty_file=None) -> None:
        """찾기가 끝남 — 붙여 온 목록이 최종과 같으면 그대로 둔다. 개수순·빈 지금 파일 줄·거름으로 달라졌으면 한 번 다시 그린다(결정)."""
        same = (self.sort_combo.currentData() != "count" and not empty_file
                and [(r.file_path, r.page_index) for r in results] == [(r.file_path, r.page_index) for r in self._results])
        if same:
            self._query = query
            return
        cur = self.tree.currentItem()
        keep = (cur.data(0, self.DATA_FILE), cur.data(0, self.DATA_PAGE)) if cur is not None else None
        self.set_results(query, results, empty_file=empty_file)
        if keep and keep[0]:
            it = self._find_item(keep[0], keep[1])
            if it is not None:
                self.tree.blockSignals(True)
                self.tree.setCurrentItem(it)
                self.tree.blockSignals(False)
                self.tree.scrollToItem(it)

    def _find_item(self, file_path, page):
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if top.data(0, self.DATA_FILE) != file_path:
                continue
            for j in range(top.childCount()):
                ch = top.child(j)
                if ch.data(0, self.DATA_PAGE) == page:
                    return ch
            return top
        return None

    def eventFilter(self, obj, ev):
        if obj is self.tree and ev.type() == QEvent.Type.KeyPress and ev.key() in self._NAV_KEYS:
            self._kbd = True                     # 이 키가 바꾸는 현재 줄만 따라간다(누르기·새로 그리기·select_and_activate 는 아님)
            QTimer.singleShot(0, self._kbd_off)
        return super().eventFilter(obj, ev)

    def _kbd_off(self):
        self._kbd = False

    def _on_current_changed(self, cur, _prev):
        if self._kbd and cur is not None:
            self._follow_t.start()               # 꾹 누르면 계속 미뤄진다 — 멈춘 뒤 마지막 줄 하나

    def _follow_current(self):
        item = self.tree.currentItem()
        if item is not None:
            self._on_activated(item)

    def _on_activated(self, item: QTreeWidgetItem, _column: int = 0):
        self._follow_t.stop()                    # 261128-7: 눌러서 간 줄을 키 따라가기가 한 번 더 가지 않게
        file_path = item.data(0, self.DATA_FILE)
        if not file_path:
            return
        page = item.data(0, self.DATA_PAGE) or 0
        query = item.data(0, self.DATA_QUERY) or ""
        self.resultActivated.emit(file_path, int(page), query)

    def select_and_activate(self, file_path, page_index) -> bool:
        """260827: 지정 (파일, 페이지) 결과 항목을 선택·스크롤하고 이동(activate).
        해당 페이지 자식이 없으면 파일 노드만 선택. 반환: 활성화 성공 여부."""
        if not file_path:
            return False
        nf = self._norm_key(file_path)
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            top = root.child(i)
            if self._norm_key(top.data(0, self.DATA_FILE) or "") != nf:
                continue
            for j in range(top.childCount()):
                ch = top.child(j)
                if int(ch.data(0, self.DATA_PAGE) or 0) == int(page_index):
                    self.tree.setCurrentItem(ch)
                    self.tree.scrollToItem(ch)
                    self._on_activated(ch, 0)
                    return True
            self.tree.setCurrentItem(top)
            self.tree.scrollToItem(top)
            return False
        return False
