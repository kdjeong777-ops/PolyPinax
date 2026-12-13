# -*- coding: utf-8 -*-
"""노트창 머리 — ② APA · ③④ 프로젝트·해시태그 한 흐름 줄 `MetaRow` (노트 SOT §5.2·§7·§8, 261211-57 P2, 261211-83).

화면만 — DB·네트워크 일은 하지 않는다. 태그는 그 PDF 의 태그(`TagStore`, 태그 SOT §6) 한 길로 바로 고치고,
APA·프로젝트는 신호로 컨트롤러에 알린다(컨트롤러가 배경 줄에서 저장).
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal, QObject, QEvent
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QToolButton, QLineEdit, QPlainTextEdit,
                             QMenu, QInputDialog, QMessageBox, QSizePolicy)

from viewer.i18n import tr, trn
from viewer.widgets.flow_layout import FlowLayout


def auto_chip_style() -> str:
    """자동 태그 칩 — 디자인 SOT §2.5 '태그 칩' 토큰의 자동 칩(태그 편집 창 `chip_styles` 한 곳의 값, 261211-78).
    종전 `color: palette(mid)` 는 테마를 바꿔도 처음 꼴에 머물렀고(다크에서 밝은 칩), 라이트 대비도 2:1 아래였다."""
    from viewer import theme
    from viewer.widgets.tag_edit_dialog import chip_styles
    return chip_styles(theme.is_dark())["auto"].replace("QPushButton", "QToolButton")


def muted_style() -> str:
    """흐린 보조 글(서지 상태 줄) — 디자인 SOT §2.5 '입력란 안내 글자' 토큰 색(261211-78)."""
    from PyQt6.QtGui import QGuiApplication, QPalette
    return "color: %s;" % QGuiApplication.palette().color(QPalette.ColorRole.PlaceholderText).name()   # 값은 theme.apply_app 한 곳


def sub_chip_style() -> str:
    """노트 프로젝트 하위 칩 `› 이름 ×` — 디자인 SOT §2.5 '노트 프로젝트 하위 칩'(태그 칩 파랑 토큰의 글자·hover 색, 261211-83).
    테·바탕 없이 왼쪽 세로 줄 — 둥근 태그 칩과 달라 [프로젝트] 아래 항목으로 읽힌다."""
    from viewer import theme
    fg, hov = ("#9cc3ff", "#27426a") if theme.is_dark() else ("#1456c4", "#e3efff")
    return ("QToolButton{color:%s;border:none;border-left:2px solid %s;border-radius:0;padding:1px 4px;background:transparent;}"
            "QToolButton:hover{background:%s;}") % (fg, fg, hov)


class MetaRow(QWidget):
    """③④ 한 흐름 줄(노트 SOT §5.2, 사용자 결정 '한 줄 흐름' 261211-83) — 프로젝트 부분 → 간격 → 태그 부분.
    넓으면 한 줄, 좁으면 그 차례대로 줄을 바꾼다. 각 부분(`ProjectRow`·`TagRow`)은 `items()` 로 제 위젯을 내준다."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("note_meta")
        self.flow = FlowLayout(self, margin=0, spacing=3, center=False)
        self.gap = QWidget(self)
        self.gap.setObjectName("note_meta_gap")
        self.gap.setFixedSize(10, 1)
        self.parts = []

    def relayout(self) -> None:
        while self.flow.count():
            self.flow.takeAt(0)
        for i, p in enumerate(self.parts):
            if i:
                self.flow.addWidget(self.gap)
            for w in p.items():
                self.flow.addWidget(w)
        self.flow.invalidate()
        self.updateGeometry()


def _chip(parent, text: str, tip: str, grey: bool = False) -> QToolButton:
    b = QToolButton(parent)
    b.setText(text + "  ×")
    b.setToolTip(tip)
    b.setAutoRaise(False)
    b.setObjectName("note_chip_auto" if grey else "note_chip")
    if grey:
        b.setStyleSheet(auto_chip_style())
    return b


class ApaBox(QWidget):
    """② 접을 수 있는 서지 칸 — 고칠 수 있음, [다시 채우기]. 접힌 한 줄을 두 번 누르면 복사(261211-83)."""
    edited = pyqtSignal(str)          # 사용자가 고친 APA(빈 글 = 고친 것 없음)
    refill = pyqtSignal()
    copied = pyqtSignal(str)          # 261211-83: 두 번 눌러 복사한 서지(빈 글 = 복사할 것 없음)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("note_apa")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.btn_fold = QToolButton(self)
        self.btn_fold.setObjectName("note_apa_fold")
        self.btn_fold.setCheckable(True)
        self.btn_fold.setAutoRaise(True)
        self.btn_fold.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_fold.setArrowType(Qt.ArrowType.RightArrow)
        self.btn_fold.setText(tr("APA 서지"))
        self.btn_fold.toggled.connect(self._fold)
        self.lbl_short = QLabel("")
        self.lbl_short.setObjectName("note_apa_short")
        self.lbl_short.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_short.installEventFilter(self)       # 261211-83: 두 번 누르면 복사(노트 SOT §7.1)
        self.btn_refill = QToolButton(self)
        self.btn_refill.setObjectName("note_apa_refill")
        self.btn_refill.setText(tr("다시 채우기"))
        self.btn_refill.setToolTip(tr("고친 서지를 버리고 PDF 에서 다시 찾습니다"))
        self.btn_refill.setAutoRaise(True)
        self.btn_refill.clicked.connect(self.refill.emit)
        top.addWidget(self.btn_fold)
        top.addWidget(self.lbl_short, 1)
        top.addWidget(self.btn_refill)
        lay.addLayout(top)
        self.edit = QPlainTextEdit(self)
        self.edit.setObjectName("note_apa_edit")
        self.edit.setMaximumHeight(self.fontMetrics().lineSpacing() * 4 + 10)
        self.edit.textChanged.connect(self._on_text)
        self.lbl_state = QLabel("")
        self.lbl_state.setObjectName("note_apa_state")
        from viewer.widgets.icons import bind_theme_refresh
        bind_theme_refresh(self, lambda: self.lbl_state.setStyleSheet(muted_style()))   # 테마를 바꾸면 다시(261211-78) — 스타일 글이 걸린 칸 말고 부모가 받는다
        lay.addWidget(self.edit)
        lay.addWidget(self.lbl_state)
        self._auto = ""
        self._quiet = False
        self._fold(False)

    def eventFilter(self, obj, ev):
        if obj is self.lbl_short and ev.type() == QEvent.Type.MouseButtonDblClick:
            self.copy_apa()
            return True
        return super().eventFilter(obj, ev)

    def copy_apa(self) -> str:
        """보이는 서지(고친 글이 있으면 그것)를 클립보드에 — 알림은 `copied` 를 받은 쪽(상태 줄)."""
        t = self.edit.toPlainText().strip()
        if t:
            from viewer import clipboard_util          # 클립보드는 한 길(검사 test_clipboard_formats_261112 H)
            clipboard_util.set_text(t)
        self.copied.emit(t)
        return t

    def _fold(self, on: bool) -> None:
        self.btn_fold.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.edit.setVisible(on)
        self.lbl_state.setVisible(on and bool(self.lbl_state.text()))
        self.lbl_short.setVisible(not on)

    def set_value(self, auto_text: str, user_text: str = "", state: str = "") -> None:
        """auto_text = 서지로 만든 꼴, user_text = 사용자가 고친 글(있으면 그것을 보임)."""
        self._auto = auto_text or ""
        shown = user_text or self._auto
        self._quiet = True
        self.edit.setPlainText(shown)
        self._quiet = False
        self.lbl_short.setText(shown)
        self.lbl_short.setToolTip(shown)
        self.lbl_state.setText(tr("온라인 조회 실패 — 이 컴퓨터에서 찾은 것만") if state == "fail" else "")
        self.lbl_state.setVisible(self.btn_fold.isChecked() and bool(self.lbl_state.text()))

    def _on_text(self) -> None:
        if self._quiet:
            return
        t = self.edit.toPlainText().strip()
        self.lbl_short.setText(t)
        self.edited.emit("" if t == self._auto.strip() else t)

    def set_readonly(self, ro: bool) -> None:
        self.edit.setReadOnly(ro)
        self.btn_refill.setEnabled(not ro)


class TagRow(QObject):
    """③ 이 PDF 의 해시태그 — 칩 [×] 로 빼고, 칸에 '#' 없이 써도 더한다(`normalize_tags`).
    261211-83: 제 위젯은 `MetaRow` 흐름 줄에 — 입력 칸이 태그 칩들의 맨 왼쪽.
    261211-86: 굵은 '해시태그' 라벨 + 안내 글 '+' 칸을 한 묶음(`box` — 흐름 줄에서 갈라지지 않음). 안내 글은 일부만 굵게 할 수 없다."""
    changed = pyqtSignal(str)          # 바뀐 파일 경로

    def __init__(self, store_fn, host: MetaRow):
        super().__init__(host)
        self.setObjectName("note_tags")
        self._host = host
        self._store_fn = store_fn
        self._path = None
        self._ro = False
        self.box = QWidget(host)
        self.box.setObjectName("note_tag_box")
        hb = QHBoxLayout(self.box)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(3)
        self.lbl = QLabel(tr("해시태그"), self.box)
        self.lbl.setObjectName("note_tag_label")
        f = self.lbl.font()
        f.setBold(True)
        self.lbl.setFont(f)
        self.inp = QLineEdit(self.box)
        self.inp.setObjectName("note_tag_input")
        self.inp.setPlaceholderText("+")
        tip = tr("해시태그 더하기 — # 없이 써도 됨, 쉼표로 여럿, Enter")
        self.inp.setToolTip(tip)
        self.lbl.setToolTip(tip)
        self.lbl.setBuddy(self.inp)
        self.inp.setFixedWidth(max(90, self.inp.fontMetrics().horizontalAdvance(tr("해시태그")) * 2 + 16))   # 늘어나 태그 칩을 다음 줄로 밀지 않게
        self.inp.returnPressed.connect(self._add)
        hb.addWidget(self.lbl)
        hb.addWidget(self.inp)
        self._chips = []
        from viewer.widgets.icons import bind_theme_refresh
        bind_theme_refresh(host, self._restyle_chips)          # 261211-78: 테마를 바꾸면 자동 칩 색도 다시

    def items(self) -> list:
        return [self.box] + self._chips

    def _restyle_chips(self) -> None:
        for c in getattr(self, "_chips", []):
            if c.objectName() == "note_chip_auto":
                c.setStyleSheet(auto_chip_style())

    def set_path(self, path) -> None:
        self._path = str(path) if path else None
        self.refresh()

    def refresh(self) -> None:
        for c in self._chips:
            c.hide()
            c.deleteLater()
        self._chips = []
        st = self._store_fn()
        if st is None or not self._path:
            self._host.relayout()
            return
        man = st.get_manual(self._path)
        low = {t.lower() for t in man}
        auto = [t for t in st.get_auto(self._path) if t.lower() not in low]
        for t, grey in [(x, False) for x in man] + [(x, True) for x in auto]:
            c = _chip(self._host, "#" + t, tr("자동 태그 — 빼면 다시 붙지 않습니다") if grey else tr("태그 빼기"), grey)
            c.setEnabled(not self._ro)
            c.clicked.connect(lambda _c=False, tag=t, g=grey: self.remove(tag, g))
            c.show()
            self._chips.append(c)
        self._host.relayout()

    def tags(self) -> list:
        st = self._store_fn()
        return st.get(self._path) if (st is not None and self._path) else []

    def _add(self) -> None:
        txt = self.inp.text()
        self.inp.clear()
        self.add(txt)

    def add(self, text: str) -> None:
        st = self._store_fn()
        if st is None or not self._path or self._ro:
            return
        from viewer.tag_store import normalize_tags
        new = normalize_tags(text)
        if not new:
            return
        man = st.get_manual(self._path)
        st.set(self._path, man + new)            # 태그 SOT §6 한 길 — 정규화·중복 제거는 set 이 한다
        self.refresh()
        self.changed.emit(self._path)

    def remove(self, tag: str, auto: bool = False) -> None:
        st = self._store_fn()
        if st is None or not self._path or self._ro:
            return
        if auto:
            st.reject(self._path, [tag])           # 자동 태그는 '빼기'(영구, 태그 SOT §1-⑤)
        else:
            st.set(self._path, [t for t in st.get_manual(self._path) if t.lower() != tag.lower()])
        self.refresh()
        self.changed.emit(self._path)

    def set_readonly(self, ro: bool) -> None:
        self._ro = ro
        self.inp.setEnabled(not ro)
        self.lbl.setEnabled(not ro)
        for c in self._chips:
            c.setEnabled(not ro)


class ProjectRow(QObject):
    """④ [프로젝트 ▾](굵게, 여러 개 고르기·[새 프로젝트]) + 그 오른쪽에 고른 프로젝트 하위 칩 `› 이름 ×`.
    261211-83: 제 위젯은 `MetaRow` 흐름 줄의 맨 앞(노트 SOT §5.2·§8.2)."""
    picked = pyqtSignal(list)          # 고른 project_id 목록(전체)
    created = pyqtSignal(str)          # 새 프로젝트 이름
    removed = pyqtSignal(str)          # 지울 project_id

    def __init__(self, host: MetaRow):
        super().__init__(host)
        self.setObjectName("note_projects")
        self._host = host
        self.btn = QToolButton(host)
        self.btn.setObjectName("note_project_menu")
        self.btn.setText(tr("프로젝트"))
        f = self.btn.font()
        f.setBold(True)
        self.btn.setFont(f)
        self.btn.setToolTip(tr("이 노트의 프로젝트 고르기(여러 개)"))
        self.btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.btn)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.btn.setMenu(self.menu)
        self._all = []                 # [{"project_id","name"}]
        self._sel = []
        self._chips = []
        self._ro = False
        from viewer.widgets.icons import bind_theme_refresh
        bind_theme_refresh(host, self._restyle_chips)

    def items(self) -> list:
        return [self.btn] + self._chips

    def _restyle_chips(self) -> None:
        for c in getattr(self, "_chips", []):
            c.setStyleSheet(sub_chip_style())

    def set_projects(self, all_projects, selected) -> None:
        self._all = list(all_projects or [])
        ids = {p["project_id"] for p in self._all}
        self._sel = [i for i in (selected or []) if i in ids]
        for c in self._chips:
            c.hide()
            c.deleteLater()
        self._chips = []
        names = {p["project_id"]: p["name"] for p in self._all}
        for pid in self._sel:
            c = _chip(self._host, "› " + names[pid], tr("이 노트에서 프로젝트 빼기"))
            c.setObjectName("note_project_chip")
            c.setStyleSheet(sub_chip_style())
            c.setEnabled(not self._ro)
            c.clicked.connect(lambda _c=False, p=pid: self._toggle(p, False))
            c.show()
            self._chips.append(c)
        self._host.relayout()

    def selected(self) -> list:
        return list(self._sel)

    def _fill_menu(self) -> None:
        # 261211-80 덧(K37, 종합 점검): QMenu.clear() 는 하위 메뉴 객체를 지우지 않는다 — 열 때마다 '프로젝트 지우기' 가 쌓였다
        old = self.__dict__.get("_del_menu")
        if old is not None:
            old.deleteLater()
            self._del_menu = None
        self.menu.clear()
        for p in self._all:
            a = self.menu.addAction(p["name"])
            a.setCheckable(True)
            a.setChecked(p["project_id"] in self._sel)
            a.toggled.connect(lambda on, pid=p["project_id"]: self._toggle(pid, on))
        if self._all:
            self.menu.addSeparator()
        self.menu.addAction(tr("새 프로젝트"), self._new)
        if self._all:
            dm = self.menu.addMenu(tr("프로젝트 지우기"))
            self._del_menu = dm
            for p in self._all:
                dm.addAction(p["name"], lambda pid=p["project_id"], n=p["name"]: self.removed.emit(pid))

    def _toggle(self, pid: str, on: bool) -> None:
        if self._ro:
            return
        sel = [i for i in self._sel if i != pid] + ([pid] if on else [])
        self.picked.emit(sel)

    def _new(self) -> None:
        name, ok = QInputDialog.getText(self._host, tr("새 프로젝트"), tr("프로젝트 이름"))
        name = " ".join((name or "").split())
        if ok and name:
            self.created.emit(name)

    def set_readonly(self, ro: bool) -> None:
        self._ro = ro
        self.btn.setEnabled(not ro)
        for c in self._chips:
            c.setEnabled(not ro)


def confirm_delete_project(parent, name: str, n_notes: int) -> bool:
    msg = trn("프로젝트 '{name}' 을 지울까요? 연결된 노트 {n}개는 남고 연결만 끊깁니다.", n_notes).format(name=name, n=n_notes)
    return QMessageBox.question(parent, tr("프로젝트 지우기"), msg) == QMessageBox.StandardButton.Yes
