# -*- coding: utf-8 -*-
"""고른 여러 장에 해시태그 더하기 — 태그 SOT §8.1.1 (261211-242, 사용자 지시).

우클릭 '해시태그 추가 (N장)' → 작은 창(입력칸·붙을 태그 미리보기·이미 쓰는 태그) → 고른 모두에 **더하기만**.
떼기·붙은 태그 보기는 '해시태그 수정' 창(§8.7) 몫 — 이 창에서는 그 창을 여는 단추만 둔다.
친 글이 어떤 태그가 되는지는 `tag_store.normalize_tags` 한 길 — 공백·쉼표 모두 나눈다.
"""
from __future__ import annotations

from PyQt6.QtCore import QEvent, Qt, QTimer
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from viewer.i18n import tr
from viewer.modal_util import run_modal
from viewer.widgets.flow_layout import FlowLayout

KNOWN_SHOWN = 60          # '이미 쓰는 태그' 칩 상한 — 치는 낱말로 좁혀지므로 다 보이지 않아도 된다
UNDO_MS = 20000           # 상태 줄 [태그 추가 되돌리기] 가 보이는 시간


class TagAddDialog(QDialog):
    """순수 화면 — 저장소를 만지지 않는다. 결과는 `tags()`, [해시태그 수정 창 열기] 를 눌렀으면 `want_edit`."""

    def __init__(self, count: int, known, parent=None):
        super().__init__(parent)
        from viewer import theme
        from viewer.widgets.tag_edit_dialog import chip_styles
        self._st = chip_styles(theme.is_dark())
        self._known = sorted(dict.fromkeys(t for t in known or () if t), key=str.lower)
        self._by_low = {t.lower(): t for t in self._known}
        self.want_edit = False
        self.setWindowTitle(tr("해시태그 추가"))
        self.resize(480, 340)
        v = QVBoxLayout(self)
        lb = QLabel(tr("고른 {n}장 모두에 해시태그를 더합니다. 이미 붙은 태그는 그대로 둡니다.").format(n=count))
        lb.setWordWrap(True)
        v.addWidget(lb)
        v.addWidget(QLabel(tr("공백/쉼표로 나눕니다(# 생략 가능):")))
        self.ed = QLineEdit()
        self.ed.setPlaceholderText(tr("예: 도로 포장, 칼라"))
        self.ed.setAccessibleName(tr("해시태그 추가"))
        self.ed.textChanged.connect(self._refresh)
        self.ed.returnPressed.connect(self._on_enter)
        self.ed.installEventFilter(self)
        v.addWidget(self.ed)
        v.addWidget(QLabel(tr("붙을 태그:")))
        self._preview = self._chip_area(v, 58, 0)
        v.addWidget(QLabel(tr("이미 쓰는 태그(누르거나 Tab 으로 완성):")))
        self._sugg = self._chip_area(v, 90, 1)
        bot = QHBoxLayout()
        self.btn_edit = QPushButton(tr("해시태그 수정 창 열기"))
        self.btn_edit.setToolTip(tr("고른 사진에 붙은 태그를 보고 떼거나 고칩니다."))
        self.btn_edit.clicked.connect(self._open_edit)
        self.btn_add = QPushButton(tr("추가"))
        self.btn_add.clicked.connect(self._on_enter)
        self.btn_cancel = QPushButton(tr("취소"))
        self.btn_cancel.clicked.connect(self.reject)
        bot.addWidget(self.btn_edit)
        bot.addStretch(1)
        bot.addWidget(self.btn_add)
        bot.addWidget(self.btn_cancel)
        v.addLayout(bot)
        for b in (self.btn_edit, self.btn_add, self.btn_cancel):     # 디자인 SOT §2.7 — Enter 는 입력칸에서만
            b.setAutoDefault(False)
            b.setDefault(False)
        self._refresh()
        self.ed.setFocus()

    def _chip_area(self, lay, height: int, stretch: int) -> FlowLayout:
        """칩이 늘어도 창이 흔들리지 않게 자리를 정해 둔 흐르는 줄."""
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QScrollArea.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        sa.setMinimumHeight(height)
        if not stretch:
            sa.setMaximumHeight(height)
        w = QWidget()
        flow = FlowLayout(w, margin=0, spacing=4, center=False)
        sa.setWidget(w)
        lay.addWidget(sa, stretch)
        return flow

    # ── 결과 ─────────────────────────────────────────────
    def tags(self) -> list:
        """친 글이 되는 태그 — 이미 쓰는 태그와 대소문자만 다르면 있는 표기로."""
        from viewer.tag_store import normalize_tags
        return [self._by_low.get(t.lower(), t) for t in normalize_tags(self.ed.text())]

    # ── 화면 ─────────────────────────────────────────────
    def _matches(self) -> list:
        from viewer.tag_store import normalize_tags, typed_cut
        head, word = typed_cut(self.ed.text())
        used = {t.lower() for t in normalize_tags(head)}
        q = word.lstrip("#").strip().lower()
        rest = [t for t in self._known if t.lower() not in used]
        if not q:
            return rest
        hit = [t for t in rest if q in t.lower()]
        return sorted(hit, key=lambda t: not t.lower().startswith(q))      # 그 글자로 시작하는 것 먼저(이름순은 그대로)

    @staticmethod
    def _fill(flow: FlowLayout, chips) -> None:
        while flow.count():
            w = flow.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        for b in chips:
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)        # 칩을 눌러도 글자를 이어 칠 수 있게
            b.setAutoDefault(False)
            flow.addWidget(b)
            b.show()
        flow.invalidate()
        par = flow.parentWidget()
        if par is not None:
            par.updateGeometry()

    def _refresh(self, *_a):
        ts = self.tags()
        out = []
        for t in ts:
            new = t.lower() not in self._by_low
            b = QPushButton("#" + t)
            b.setStyleSheet(self._st["new" if new else "blue"])
            b.setToolTip(tr("처음 쓰는 태그") if new else tr("이미 쓰는 태그"))
            out.append(b)
        self._fill(self._preview, out)
        sg = []
        for t in self._matches()[:KNOWN_SHOWN]:
            b = QPushButton("#" + t)
            b.setStyleSheet(self._st["blue"])
            b.clicked.connect(lambda _=False, tag=t: self.complete(tag))
            sg.append(b)
        self._fill(self._sugg, sg)
        self.btn_add.setEnabled(bool(ts))

    def complete(self, tag: str):
        """치고 있던 끝 낱말을 이 태그로 바꾸고 다음 낱말을 칠 수 있게 쉼표를 붙인다."""
        from viewer.tag_store import typed_cut
        self.ed.setText(typed_cut(self.ed.text())[0] + tag + ", ")
        self.ed.setFocus()

    def eventFilter(self, obj, ev):
        if obj is self.ed and ev.type() == QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_Tab and not ev.modifiers():
            from viewer.tag_store import typed_cut
            word = typed_cut(self.ed.text())[1].lstrip("#").strip()
            m = self._matches() if word else []
            if m and m[0].lower() != word.lower():          # 다 쳤으면 Tab 은 보통대로 다음 칸으로
                self.complete(m[0])
                return True
        return super().eventFilter(obj, ev)

    def _on_enter(self):
        if self.tags():
            self.accept()

    def _open_edit(self):
        self.want_edit = True
        self.reject()


# ── 주 창과 잇기 ─────────────────────────────────────────
def menu_line(mw, act, paths, where: str) -> bool:
    """우클릭 메뉴의 '해시태그 추가 ({n}장)' 줄 — 책갈피창·썸네일 줄에서 두 장 이상일 때만 넣고 True."""
    files = [str(p) for p in paths or () if p and mw._is_pix_path(str(p))]
    if where == "body" or len(files) < 2 or getattr(mw.bookmark_tree, "_tags", None) is None:
        return False
    ok = not mw._photo_any_cached(files)
    act(tr("해시태그 추가 ({n}장)").format(n=len(files)), lambda: add_tags_to(mw, files), ok,
        tr("고른 모두에 해시태그를 더합니다 — 이미 붙은 태그는 그대로 둡니다.") if ok
        else tr("zip 안·휴대 장치의 사진에는 붙일 수 없습니다."))
    return True


def add_tags_to(mw, files) -> int:
    """창을 띄우고, [추가] 면 고른 모두에 붙인다. 바뀐 장수."""
    store = getattr(mw.bookmark_tree, "_tags", None)
    if store is None:
        return 0
    if getattr(store, "newer", False):
        return _say_newer(mw)
    known = store.known_tags("photo") + store.known_tags("other")     # 동영상은 'other'(`tag_source`)
    dlg = TagAddDialog(len(files), known, mw)
    ok = run_modal(dlg) == QDialog.DialogCode.Accepted
    if dlg.want_edit:
        QTimer.singleShot(0, lambda: mw.open_tag_apply(files=files))
        return 0
    return apply_add(mw, files, dlg.tags()) if ok else 0


def _say_newer(mw) -> int:
    mw.status.showMessage(tr("새 판에서 만든 태그 자료입니다 — 읽기만 합니다"), 5000)
    return 0


def apply_add(mw, files, tags) -> int:
    store = mw.bookmark_tree._tags
    changes = store.add_manual(files, tags)
    if getattr(store, "newer", False):                       # 창을 띄운 사이 새 판 자료로 바뀌었다 — 아무것도 붙지 않았다
        return _say_newer(mw)
    n, same = len(changes), len(files) - len(changes)
    if not n:
        mw.status.showMessage(tr("고른 {n}장 모두 이미 그 해시태그가 있습니다.").format(n=len(files)), 5000)
        return 0
    _after(mw, store, changes)
    msg = tr("{n}장에 해시태그를 추가했습니다").format(n=n)
    if same:
        msg += " · " + tr("이미 있던 {n}장은 그대로").format(n=same)
    mw.status.showMessage(msg, 8000)
    _offer_undo(mw, store, changes, list(tags))
    return n


def _after(mw, store, paths) -> None:
    """바뀐 줄의 꼬리·`#` 거르기(메인)와 사진 정보 색인의 태그 글(배경) — 고른 것은 그대로."""
    import os
    from viewer.tag_rules import PhotoTextWorker
    from viewer.workers import run_in_thread
    mw.__dict__.setdefault("_photo_autotag_dirty", set()).update(os.path.normcase(str(p)) for p in paths)
    mw._photo_autotag_refresh()
    files, prev = set(paths), mw.__dict__.get("_tag_add_text")
    if prev is not None and not prev.done:                   # 아직 쓰는 중(바쁜 DB 를 기다리는 중) — 옛 태그가 나중에 덮지 않게 이어받는다
        prev.request_cancel()
        files |= set(prev.rows)
    w = mw._tag_add_text = PhotoTextWorker({p: store.get(p) for p in files})
    run_in_thread(w, mw.__dict__.setdefault("_photo_keep", []))


def _moved(changes: dict, pairs) -> None:
    """이름 변경·이동(`filesRelocated`, 폴더째도) 뒤 — 되돌리기 열쇠를 새 경로로. 복사(옛 경로 '')는 그대로."""
    import os
    norm = lambda p: os.path.normcase(os.path.normpath(str(p)))
    mv = [(norm(o), str(n)) for o, n in pairs or () if o and n]
    files = {o: n for o, n in mv}
    for p in list(changes):
        k, tail = norm(p), os.path.normpath(str(p))      # 261211-253: 꼬리는 정규화한 꼴에서 자른다(normcase 는 길이를 안 바꾸지만
        new = files.get(k) or next((n + tail[len(o):] for o, n in mv if k.startswith(o + os.sep)), None)   # normpath 는 바꾼다 — '\\\\'·'.')
        if new:
            changes[new] = changes.pop(p)


def _offer_undo(mw, store, changes: dict, tags: list) -> None:
    """상태 줄 [태그 추가 되돌리기] — 마지막 한 번만, `UNDO_MS` 뒤 사라진다."""
    _drop_undo(mw)
    b = QPushButton(tr("태그 추가 되돌리기"))
    b.setObjectName("tagAddUndo")
    b.setAutoDefault(False)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setToolTip(" ".join("#" + t for t in tags))

    trees = [t for t in (mw.bookmark_tree, getattr(mw, "bookmark_tree_right", None)) if t is not None]
    follow = lambda pairs: _moved(changes, pairs)
    for t in trees:
        t.filesRelocated.connect(follow)
    b._unfollow = lambda: [t.filesRelocated.disconnect(follow) for t in trees]

    def undo():
        _drop_undo(mw)
        n = store.undo_add(changes)
        if getattr(store, "newer", False):
            return _say_newer(mw)
        _after(mw, store, changes)
        mw.status.showMessage(tr("{n}장의 해시태그 추가를 되돌렸습니다").format(n=n), 5000)

    b.clicked.connect(undo)
    mw.status.insertPermanentWidget(0, b)
    b.show()
    t = QTimer(b)                                            # 단추와 함께 지워진다
    t.setSingleShot(True)
    t.timeout.connect(lambda: _drop_undo(mw))
    t.start(UNDO_MS)
    mw._tag_add_undo = b


def _drop_undo(mw) -> None:
    b = mw.__dict__.pop("_tag_add_undo", None)
    if b is not None:
        try:
            b._unfollow()
        except (RuntimeError, TypeError):
            pass
        try:
            mw.status.removeWidget(b)
            b.deleteLater()
        except RuntimeError:
            pass
