"""명함 중복 검토 창 (명함찾기 SOT §5.24.8, D30).

묶기·출처·차례·합친 값은 `people.dupe_groups`·`people.merge_plan`(Qt 없음), 이 창은 보여 주고 적용·되돌리기만.
파일 이름 바꾸기·옮기기는 명함찾기 창의 한 길(`_rename` → 앱 `_rename_bg`·`_after_rename`)로.
★ 명함 글·경로는 로그·예외 메시지에 싣지 않는다(§2.1). 모두 이 PC 안.
"""
from __future__ import annotations

import logging
from viewer.modal_util import run_modal, run_menu
import os
from viewer import dbutil
from pathlib import Path

from PyQt6.QtCore import Qt, QSize, QObject, pyqtSignal
from PyQt6.QtGui import QFont, QIcon, QPixmap, QImage
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QListView,
    QAbstractItemView, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem, QMessageBox, QMenu, QWidget)

from viewer.i18n import tr, tr_noop
from viewer.bizcard import people as P
from viewer.bizcard import vcard as V

ROLE = Qt.ItemDataRole.UserRole
THUMB = 96                          # 명함 그림 썸네일 줄(고른 묶음의 그림 명함 앞·뒷면, §5.24.8 '명함 그림')
SRC_LABEL = {"card": tr_noop("명함"), "remember": tr_noop("리멤버"), "google": tr_noop("구글"), "contact": tr_noop("주소록")}
WHY_LABEL = {"phone": tr_noop("같은 번호"), "phone_name": tr_noop("같은 번호·이름 다름 — 확인"), "namemail": tr_noop("이름·메일 같음(확정)"),
             "mail": tr_noop("같은 메일"), "typo": tr_noop("번호 오타?"), "namecomp": tr_noop("이름·회사 같음")}
SUS = "sus"                         # '적용 전' 나무의 잘못 합쳐짐 의심 줄 표시(줄 자료 = (SUS, 의심 번호, 명함 id), §5.24.8, 261122-1)
GONE = "gone"                       # '풀림' 줄 — 고쳐서 묶음에서 빠진 명함(줄 자료 = (GONE, 명함 id 또는 None), §5.24.8, 261207-33)
PICK = ROLE + 1                     # 썸네일 줄 — (명함 id, 'front'/'back'/인물 사진 경로)
SHOW = (("name", tr_noop("이름")), ("company", tr_noop("회사")), ("dept", tr_noop("부서")), ("title", tr_noop("직함")),
        ("phones", tr_noop("전화")), ("emails", tr_noop("메일")), ("urls", tr_noop("누리집")), ("address", tr_noop("주소")),
        ("memo", tr_noop("메모")))


def _phone(c) -> str:
    return ", ".join(n for _k, n in c.get("phones") or [])


def _val(fields, k) -> str:
    v = fields.get(k)
    if k == "phones":
        return ", ".join(n for _k, n in v or [])
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    return str(v or "")


_KEEP = []


class CardEditDialog(QDialog):
    """명함 하나 고치기(§5.24.8 '명함 고치기') — 칸은 명함찾기 세부 칸과 같다, 값은 `edited_fields` 로."""

    def __init__(self, card, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QFormLayout, QLineEdit, QPlainTextEdit, QDialogButtonBox, QCheckBox
        from viewer.bizcard import phone as PH
        from viewer.widgets import bizcard_find_dialog as FD
        self.card = card
        self.setWindowTitle(tr("명함 고치기"))
        v = QVBoxLayout(self)
        form = QFormLayout()
        ph = card.get("phones") or []
        first = lambda kind: next((n for k, n in ph if k == kind), "")
        vals = {k: card.get(k) or "" for k in ("name", "company", "dept", "title", "address")}
        vals.update(cell=PH.normalize(first("cell")), work=PH.normalize(first("work")), fax=PH.normalize(first("fax")),
                    email=(card.get("emails") or [""])[0], url=(card.get("urls") or [""])[0])
        self.eds, self.checks = {}, {}                  # checks: 칸 열쇠(또는 추가 칸 위젯) → 앞 체크 칸(이름 칸은 없음)

        def row(key, text, ed):
            if key == "name":
                form.addRow(text, ed)
                return
            cb = QCheckBox(text)                        # 칸 앞 체크 — [체크한 칸 비우기](§5.24.8 '명함 고치기')
            self.checks[key] = cb
            form.addRow(cb, ed)
        for k, label in FD.FIELDS:
            ed = QLineEdit(vals.get(k, ""))
            if k in FD.PHONE_KEYS:
                PH.attach(ed)                          # 치는 대로 하이픈(§5.11 '번호 꼴')
            row(k, tr(label), ed)
            self.eds[k] = ed
        # 둘째 값부터도 칸으로(§5.24.8 '명함 고치기', 사용자 결정 261121 — 숨은 번호를 보고 지울 수 있게, 비우면 지움)
        labels = dict(FD.FIELDS)
        self.extra_eds = []
        for kind in FD.PHONE_KEYS:
            for i, n in enumerate([n for k, n in (tuple(x) for x in ph) if k == kind][1:]):
                ed = QLineEdit(PH.normalize(n))
                PH.attach(ed)
                row(ed, "%s %d" % (tr(labels[kind]), i + 2), ed)
                self.extra_eds.append(("phone", kind, ed))
        for group, key, vals_ in (("email", "email", card.get("emails") or []), ("url", "url", card.get("urls") or [])):
            for i, x in enumerate(list(vals_)[1:]):
                ed = QLineEdit(str(x[-1] if isinstance(x, (list, tuple)) else x))
                row(ed, "%s %d" % (tr(labels[key]), i + 2), ed)
                self.extra_eds.append((group, "", ed))
        self.ed_memo = QPlainTextEdit(card.get("memo") or "")
        self.ed_memo.setMinimumHeight(80)
        row("memo", tr(FD.MEMO_LABEL), self.ed_memo)
        v.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Save).setText(tr("저장"))
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("취소"))
        self.btn_clear_checked = bb.addButton(tr("체크한 칸 비우기"), QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_clear_checked.setToolTip(tr("앞에 체크한 칸을 한꺼번에 비웁니다 — [저장] 해야 명함에 반영됩니다"))
        self.btn_clear_checked.clicked.connect(lambda _c=False: self.clear_checked())
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(420, self.sizeHint().height())

    def clear_checked(self) -> int:
        """체크한 칸을 비우고 체크를 푼다(잘못된 병합으로 겹친 값을 여럿 지우기, 사용자 지시 261121). 반환 = 비운 칸 수."""
        n = 0
        for key, cb in self.checks.items():
            if not cb.isChecked():
                continue
            ed = self.ed_memo if key == "memo" else (self.eds.get(key) if isinstance(key, str) else key)
            if ed is not None:
                ed.clear()
                n += 1
            cb.setChecked(False)
        return n

    def values(self) -> dict:
        from viewer.widgets.bizcard_find_dialog import edited_fields
        from viewer.bizcard import phone as PH
        ex = {"phones": [], "emails": [], "urls": []}
        for group, kind, ed in self.extra_eds:
            t = ed.text().strip()
            if not t:
                continue                                   # 비운 칸 = 그 값을 지움
            if group == "phone":
                ex["phones"].append((kind, PH.normalize(t)))
            else:
                ex["emails" if group == "email" else "urls"].append(t)
        return edited_fields(self.card, {k: ed.text() for k, ed in self.eds.items()}, self.ed_memo.toPlainText(), extras=ex)

    def _ok(self):
        if not self.values()["name"]:
            QMessageBox.information(self, tr("명함 고치기"), tr("이름을 비울 수 없습니다."))
            return
        self.accept()


class PicturePickDialog(QDialog):
    """'명함 사진 삭제'(§5.24.8, 261120-65·-69) — 그 명함의 앞면·뒷면·인물 사진을 썸네일로, 체크한 것만 지운다."""

    def __init__(self, card, photos, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QListWidget, QListWidgetItem, QDialogButtonBox
        from PyQt6.QtCore import QSize
        from PyQt6.QtGui import QIcon
        from viewer.widgets.bizcard_find_dialog import _scaled
        self.setWindowTitle(tr("명함 사진 삭제"))
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("지울 사진을 체크하세요 — 앞면만 지우면 뒷면이 앞면이 되고, 앞·뒷면을 모두 지우면 원본 스캔까지 휴지통으로 보냅니다.")))
        self.lst = QListWidget()
        self.lst.setIconSize(QSize(120, 90))
        items = []
        for key, label in (("front", tr("명함 앞면")), ("back", tr("명함 뒷면"))):
            path = card.get(key) or ""
            if path and not V.is_contact(card) and os.path.exists(path):
                items.append((key, label, path))
        items += [(p, tr("인물 사진 {n}").format(n=i + 1), p) for i, p in enumerate(photos)]
        for key, label, path in items:
            it = QListWidgetItem(QIcon(_scaled(path, 120, 90)), label)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, key)
            self.lst.addItem(it)
        v.addWidget(self.lst, 1)
        bb = QDialogButtonBox()
        self.btn_ok = bb.addButton(tr("지우기"), QDialogButtonBox.ButtonRole.AcceptRole)
        b_c = bb.addButton(tr("취소"), QDialogButtonBox.ButtonRole.RejectRole)
        for b in (self.btn_ok, b_c):
            b.setAutoDefault(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(460, 420)

    def picks(self) -> list:
        return [self.lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lst.count())
                if self.lst.item(i).checkState() == Qt.CheckState.Checked]


class _ImgWorker(QObject):
    """명함 그림 읽기(배경) — (세대, 큰 그림 세대, 줄 번호(-1 = 큰 그림), 경로, 그림). 명함찾기와 같은 축소 읽기 `_read`."""
    one = pyqtSignal(int, object, int, str, QImage)
    finished = pyqtSignal()

    def __init__(self, gen, big, jobs):
        super().__init__()
        self._gen, self._big, self._jobs = gen, big, list(jobs)

    def run(self):
        from viewer.widgets.bizcard_find_dialog import _read
        for i, path, w, h in self._jobs:
            try:
                im = _read(path, w, h)
            except Exception:
                im = QImage()
            self.one.emit(self._gen, self._big, i, path, im)
        self.finished.emit()


class _FnWorker(QObject):
    """함수 하나를 배경에서 — done(결과, 예외). 중복 검토의 DB 백업·쓰기·되돌리기(§5.24.8 '응답성')."""
    done = pyqtSignal(object, object)
    finished = pyqtSignal()

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self):
        try:
            r, err = self._fn(), None
        except Exception as e:                  # noqa: BLE001 — 메인에서 알린다
            r, err = None, e
        self.done.emit(r, err)
        self.finished.emit()


_log = logging.getLogger(__name__)


class _Noted(list):
    """더하면 옮김 기록에도 적는 목록 — 자르기 워커가 옮긴 원본(261211-234)."""

    def __init__(self, jr):
        super().__init__()
        self._jr = jr

    def append(self, x):
        self._jr.note(*x)
        super().append(x)


class MergeCheckDialog(QDialog):
    """합친 뒤 확인(§5.24.8, 261122-1) — 합친 결과 010 번호가 둘 이상이 된 명단, 체크한 묶음만 되돌린다."""

    def __init__(self, rows, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QDialogButtonBox
        from viewer.bizcard import phone as PH
        self.setWindowTitle(tr("합친 뒤 확인"))
        v = QVBoxLayout(self)
        lbl = QLabel(tr("합친 결과 010 번호가 둘 이상이 된 명단입니다 — 다른 사람이 섞였으면 체크하고 [선택한 합치기 되돌리기] 를 누르세요."))
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("합친 명함"), tr("010 번호")])
        self.tree.setRootIsDecorated(False)
        for r in rows:
            it = QTreeWidgetItem([" + ".join(n for n in r["names"] if n), ", ".join(PH.format_kr(k) or k for k in r["nums"])])
            it.setData(0, ROLE, r["keeper"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(it)
        self.tree.resizeColumnToContents(0)
        self.tree.itemChanged.connect(lambda *_a: self.btn_undo.setEnabled(bool(self.picked())))
        v.addWidget(self.tree, 1)
        bb = QDialogButtonBox()
        self.btn_undo = bb.addButton(tr("선택한 합치기 되돌리기"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_undo.setEnabled(False)
        b_c = bb.addButton(tr("닫기"), QDialogButtonBox.ButtonRole.RejectRole)
        for b in (self.btn_undo, b_c):
            b.setAutoDefault(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(560, 320)

    def picked(self) -> list:
        return [self.tree.topLevelItem(i).data(0, ROLE) for i in range(self.tree.topLevelItemCount())
                if self.tree.topLevelItem(i).checkState(0) == Qt.CheckState.Checked]


class HoldBackDialog(QDialog):
    """보관에 남은 명단(§5.24.8, 261211-235) — 전에 병합이 도중에 실패해 사진만 '병합 보관' 에 남은 명단. 고른 것만 제자리로."""

    def __init__(self, rows, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QDialogButtonBox
        self.setWindowTitle(tr("보관에 남은 명단"))
        v = QVBoxLayout(self)
        lbl = QLabel(tr("전에 병합이 끝나지 못해 사진이 '병합 보관' 폴더에 남은 명단입니다. 고른 명단의 사진만 원래 폴더로 돌립니다. "
                        "병합하려던 명단이면 제자리로 돌린 뒤 [중복 명단 병합] 을 다시 하세요."))
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("명단"), tr("사진"), tr("돌아갈 폴더")])
        self.tree.setRootIsDecorated(False)
        for r in rows:
            n = tr("{n}개").format(n=len(r["files"]))
            it = QTreeWidgetItem([" · ".join(x for x in (r["name"], r["company"]) if x), n, r["folder"]])
            it.setData(0, ROLE, r["id"])
            it.setToolTip(1, "\n".join(os.path.basename(to) for _now, to in r["files"]))
            it.setToolTip(2, r["folder"])
            if r["unsure"]:
                it.setText(1, n + " — " + tr("인물 사진은 남김"))
                it.setToolTip(1, tr("이름이 같은 명단이 둘 이상 남아 누구의 인물 사진인지 알 수 없습니다 — 그 사진은 '병합 보관' 에 그대로 둡니다."))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(it)
        for i in (0, 1):
            self.tree.resizeColumnToContents(i)
        self.tree.itemChanged.connect(lambda *_a: self.btn_ok.setEnabled(bool(self.picked())))
        v.addWidget(self.tree, 1)
        bb = QDialogButtonBox()
        self.btn_ok = bb.addButton(tr("고른 명단 제자리로"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_ok.setEnabled(False)
        b_c = bb.addButton(tr("닫기"), QDialogButtonBox.ButtonRole.RejectRole)
        for b in (self.btn_ok, b_c):
            b.setAutoDefault(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(640, 320)

    def picked(self) -> list:
        return [self.tree.topLevelItem(i).data(0, ROLE) for i in range(self.tree.topLevelItemCount())
                if self.tree.topLevelItem(i).checkState(0) == Qt.CheckState.Checked]


def _unique(folder: Path, name: str) -> Path:
    p, k = folder / name, 2
    stem, ext = os.path.splitext(name)
    while p.exists():
        p, k = folder / ("%s (%d)%s" % (stem, k, ext)), k + 1
    return p


class BizcardDupeDialog(QDialog):
    workDone = pyqtSignal()                             # 배경 DB 일(병합·되돌리기)이 끝남 — 실패해도(새 명함 추가 '병합하고 다음', 261207-33)

    def __init__(self, find_dlg, focus=None):
        super().__init__(find_dlg)
        self.fd = find_dlg
        self.focus = {int(x) for x in focus or ()}      # 명함 OCR 관리 [적용] 뒤 — 방금 넣은 명함이 든 묶음만(261129-7)
        self.setWindowTitle(tr("중복 검토"))
        self.resize(1100, 640)
        # 크게 보기(사용자 지시 261119) — 명함 OCR 관리 창과 같이 최대화 단추 + F11 전체 화면(Esc 로 돌아옴)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        from PyQt6.QtGui import QShortcut, QKeySequence
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_full)
        st = self.fd._store()
        self.bak = st.path.with_name(st.path.name + ".dupe_bak")
        self.log_path = st.path.with_suffix(".dupe_undo.json")
        from viewer.bizcard.movelog import MoveLog
        self.jr = MoveLog(self.log_path)                 # 파일 옮김 기록 — 옮기기 전에 적고, 멈춘 일을 알아본다(261211-234)
        self.jr_hold = MoveLog(st.path.with_suffix(".hold_back.json"))     # 보관에 남은 명단을 제자리로 — 병합 되돌리기 기록과 따로(261211-235)
        self._moving = None                              # 옮기는 중이면 {made, fail 글} — 실패하면 `_moves_failed`
        self._asked_stopped = False
        self.groups, self.rep, self.chk, self.gchk = [], {}, {}, {}
        self.edits = {}                                  # {묶음: {칸: 값}} — '적용 후' 에서 고친 값
        self.gone = {}                                   # {명함 id: 명함} — 고쳐서 묶음에서 빠진 명함('풀림', [다시 찾기] 까지)
        self._busy = False
        self.working, self._bg_then = False, None        # 배경 DB 일(`_bg`) 중 — 창은 꺼져 있고 닫히지 않는다
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("병합 우선순위(끌어 순서 바꾸기):")))
        self.order = QListWidget()
        self.order.setFlow(QListView.Flow.LeftToRight)
        self.order.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.order.setMaximumHeight(34)
        self.order.setToolTip(tr("왼쪽이 1순위 — 1순위에 있는 값은 그대로, 없는 칸만 다음 순위 값으로 채웁니다"))
        for s in P.dupe_order(st):
            it = QListWidgetItem(tr(SRC_LABEL[s]))
            it.setData(ROLE, s)
            self.order.addItem(it)
        self.order.model().rowsMoved.connect(lambda *a: self._order_changed())
        top.addWidget(self.order, 1)
        b_find = QPushButton(tr("다시 찾기"))
        b_find.clicked.connect(lambda _c=False: self.reload(keep_gone=False))
        top.addWidget(b_find)
        # 명함 SOT §5.26 '이미 들어간 명함'(사용자 지시 261119): 한 장으로 잘못 들어간 다중 명함 사진 찾기
        self.btn_multi = QPushButton(tr("다중 명함 찾기"))
        self.btn_multi.setToolTip(tr("이미 들어간 명함 중 한 사진에 명함이 여럿인 것(한 장으로 잘못 읽힌 것)을 찾아 명함마다 나눕니다"))
        self.btn_multi.clicked.connect(lambda _c=False: self.find_multi())
        top.addWidget(self.btn_multi)
        v.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        lw, rw = QWidget(), QWidget()
        lv, rv = QVBoxLayout(lw), QVBoxLayout(rw)
        lv.setContentsMargins(0, 0, 0, 0)
        rv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel(tr("적용 전 — 대표와 그 아래 유사한 명함(체크한 것만 합침)")))
        self.before = QTreeWidget()
        self.before.setHeaderLabels([tr("이름"), tr("회사"), tr("전화"), tr("메일"), tr("출처"), tr("이유")])
        self.before.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.before.customContextMenuRequested.connect(self._menu)
        self.before.itemChanged.connect(self._checked)
        lv.addWidget(self.before)
        rv.addWidget(QLabel(tr("적용 후 — 합친 결과(대표에서 바뀐 칸은 굵게)")))
        self.after = QTreeWidget()
        self.after.setHeaderLabels([tr("칸"), tr("값"), tr("출처")])
        self.after.setToolTip(tr("값을 두 번 눌러 고치면 그 값으로 합칩니다 — 전화·메일·누리집은 쉼표로 나눕니다"))
        self.after.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.after.itemDoubleClicked.connect(self._edit_start)
        self.after.itemChanged.connect(self._edited)
        rv.addWidget(self.after)
        split.addWidget(lw)
        split.addWidget(rw)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        # 아래: 고른 묶음의 명함 그림 — 썸네일 줄(여럿이면 골라) + 큰 그림 (사용자 지시 261119)
        #   명함찾기 사진창과 같은 꼴(위 큰 그림 + 아래 썸네일 한 줄, 같은 격자), 읽기는 같은 `_read` 를 배경에서(세대로 앞 읽기 버림)
        pw = QWidget()
        ph = QVBoxLayout(pw)
        ph.setContentsMargins(0, 0, 0, 0)
        self.big = QLabel(tr("(명함 그림 없음)"))
        self.big.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.big.setMinimumHeight(140)
        self.big_path = ""
        self.thumbs = QListWidget()
        self.thumbs.setViewMode(QListView.ViewMode.IconMode)
        self.thumbs.setFlow(QListView.Flow.LeftToRight)
        self.thumbs.setWrapping(False)
        self.thumbs.setMovement(QListView.Movement.Static)
        self.thumbs.setIconSize(QSize(THUMB, THUMB))
        self.thumbs.setGridSize(QSize(THUMB + 12, THUMB + 12))
        self.thumbs.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.thumbs.setFixedHeight(THUMB + 16 + self.thumbs.horizontalScrollBar().sizeHint().height())
        self.thumbs.currentItemChanged.connect(lambda cur, _p: self._show_big(cur.data(ROLE) if cur else ""))
        self._img_gen = 0
        self.imgs_pending = 0
        ph.addWidget(self.big, 1)
        trow = QHBoxLayout()                              # 썸네일 줄 + [그림 삭제](261207-33, D38 — 고른 그림을 바로)
        trow.addWidget(self.thumbs, 1)
        self.btn_del_pic = QPushButton(tr("그림 삭제"))
        self.btn_del_pic.setToolTip(tr("고른 명함 그림·인물 사진을 휴지통으로 — Delete 키·우클릭도"))
        self.btn_del_pic.clicked.connect(lambda _c=False: self.delete_thumb())
        self.btn_del_pic.setEnabled(False)
        trow.addWidget(self.btn_del_pic, 0, Qt.AlignmentFlag.AlignBottom)
        ph.addLayout(trow)
        self.thumbs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.thumbs.customContextMenuRequested.connect(self._thumb_menu)
        from PyQt6.QtGui import QShortcut as _QS, QKeySequence as _QK
        _QS(_QK(_QK.StandardKey.Delete), self.thumbs, activated=lambda: self.delete_thumb(),
            context=Qt.ShortcutContext.WidgetShortcut)
        self.thumbs.currentItemChanged.connect(lambda cur, _p: self.btn_del_pic.setEnabled(cur is not None and not self.working))
        vsplit = QSplitter(Qt.Orientation.Vertical)
        vsplit.addWidget(split)
        vsplit.addWidget(pw)
        vsplit.setStretchFactor(0, 3)
        vsplit.setStretchFactor(1, 2)
        v.addWidget(vsplit, 1)
        self.before.currentItemChanged.connect(lambda cur, _p: (self._sync(cur, self.after), self._preview(cur)))
        self.after.currentItemChanged.connect(lambda cur, _p: (self._sync(cur, self.before), self._preview(cur)))

        bot = QHBoxLayout()
        self.lbl = QLabel()
        bot.addWidget(self.lbl, 1)
        # 미리보기 → [적용] 공통(디자인 SOT §2.7, 261120-69)의 예외 — 무엇을 하는지 단추 글로(261207-20, 사용자 지시)
        self.btn_apply = QPushButton(tr("중복 명단 병합"))
        self.btn_apply.clicked.connect(lambda _c=False: self.apply())
        self.btn_undo = QPushButton(tr("병합 되돌리기"))     # 되돌릴 병합이 없으면 숨김(reload, 261207-20)
        self.btn_undo.clicked.connect(lambda _c=False: self.undo())
        self.btn_hold = QPushButton()                         # 전에 실패한 병합이 남긴 명단이 있을 때만 보임(reload, 261211-235)
        self.btn_hold.setToolTip(tr("전에 병합이 끝나지 못해 사진이 '병합 보관' 폴더에 남은 명단을 보고, 고른 것만 원래 폴더로 돌립니다."))
        self.btn_hold.clicked.connect(lambda _c=False: self.show_held())
        b_close = QPushButton(tr("닫기"))
        b_close.clicked.connect(lambda _c=False: self.accept())
        bot.insertWidget(0, self.btn_hold)
        bot.insertWidget(0, self.btn_undo)                    # 되돌리기는 왼쪽에 떼고 [중복 명단 병합][닫기]는 오른쪽 끝(디자인 SOT §2.7, 261120-78)
        for b in (self.btn_apply, b_close):
            bot.addWidget(b)
        v.addLayout(bot)
        for b in self.findChildren(QPushButton):          # Enter 가 칸 고치기를 마치지 않고 단추를 누르지 않게 — 아래 줄을 붙인
            b.setAutoDefault(False)                       # 뒤에(그 전엔 아래 줄 단추가 창의 자식이 아니라 빠져 [적용] 이 기본 단추였다, 261120-69)
            b.setDefault(False)
        self.reload()

    # ── 묶음 ──
    def order_keys(self) -> list:
        return [self.order.item(i).data(ROLE) for i in range(self.order.count())]

    def _order_changed(self):
        self.fd._store().meta_set(P.DUPE_ORDER_KEY, self.order_keys())
        self.reload()

    def set_order(self, keys):
        """출처 순서를 정함(검사·끌기와 같은 결과)."""
        self.order.clear()
        for s in keys:
            it = QListWidgetItem(tr(SRC_LABEL[s]))
            it.setData(ROLE, s)
            self.order.addItem(it)
        self._order_changed()

    def reload(self, keep_gone: bool = True, skip=()):
        """다시 묶는다. keep_gone = 이번에 묶음에서 빠진 명함을 '풀림' 에 흐리게 남김(고치기·사진 삭제·나누기 뒤, 261207-33) —
        [다시 찾기] 는 False(풀림을 비움)."""
        st = self.fd._store()
        before = {c["id"] for g in getattr(self, "groups", []) or [] for c in g["cards"]}
        self.groups = P.dupe_groups(st, self.order_keys())
        if self.focus:
            self.groups = [g for g in self.groups if any(c["id"] in self.focus for c in g["cards"])]
        now = {c["id"] for g in self.groups for c in g["cards"]}
        if not keep_gone:
            self.gone = {}
        for cid in sorted(before - now - set(skip)) if keep_gone else ():
            self.gone[cid] = None
        for cid in list(self.gone):                       # 다시 묶음에 들었거나 없어진(병합·삭제) 명함은 뺀다, 남은 것은 새 값으로
            c = None if cid in now else P.card_by_id(st, cid)
            if c is None:
                self.gone.pop(cid, None)
            else:
                self.gone[cid] = c
        self.suspects = P.merge_suspects(self.fd._store())     # 잘못 합쳐짐 의심(§5.24.8, 261122-1) — 합치지 않고 고치게
        self.rep, self.chk, self.gchk, self.edits = {}, {}, {}, {}
        for gi, g in enumerate(self.groups):
            rep = g["cards"][0]["id"]
            self.rep[gi] = rep
            for c in g["cards"][1:]:
                self.chk[(gi, c["id"])] = g["sure_root"][c["id"]] == g["sure_root"][rep]
            self.gchk[gi] = any(self.chk[(gi, c["id"])] for c in g["cards"][1:])
        self.fill()
        self.btn_undo.setVisible(self.can_undo())         # 261207-20: 되돌릴 병합이 없으면 숨김(종전엔 꺼짐)
        self._show_hold_button()

    # ── 보관에 남은 명단 (§5.24.8, 261211-235) ──
    def _show_hold_button(self):
        """전에 실패한 병합이 남긴 명단이 있을 때만. 멈춘 병합이 있으면 그것부터(그 파일은 [병합 되돌리기] 몫이다)."""
        from viewer.bizcard import holdback as HB
        n = 0 if self.stopped() or self.focus or self.jr.newer() else HB.count(self.fd._store(), self._merged_away())
        left = not n and not self.focus and (self.jr_hold.newer() or self.jr_hold.stopped(self.fd._store().meta_get(P.HOLD_TOKEN_KEY)))
        self.btn_hold.setText(tr("보관에 남은 명단 {n}개").format(n=n) if n else tr("보관에 남은 명단"))
        self.btn_hold.setVisible(bool(n or left))

    def show_held(self):
        """찾기는 배경에서(폴더를 훑음), 목록은 지역 루프 없이."""
        if self.working:
            return
        if self._newer_log(self.jr_hold) or self._newer_log(self.jr):
            return
        from viewer.bizcard import holdback as HB
        if self.jr_hold.path.exists():                    # 지난번에 제자리로 돌리다 꺼짐 — 명단은 그대로이니 사진부터 처음으로
            if self.jr_hold.stopped(self.fd._store().meta_get(P.HOLD_TOKEN_KEY)):
                left = self._put_back_held()
                if left:
                    from viewer.bizcard import movelog
                    self._warn_held(movelog.left(left))
                    return
            self.jr_hold.clear()
        dbp, bak, skip = self.fd._store().path, self.bak, self._merged_away()

        def look():
            from viewer.bizcard.store import BizcardStore
            s2 = BizcardStore(dbp)
            try:
                return HB.find(s2, bak, skip)
            finally:
                s2.close()

        def show(rows):
            self._bg_end()
            if not rows:
                self._show_hold_button()
                return
            dlg = HoldBackDialog(rows, self)
            self.held_dlg = dlg                           # 검사가 찾는다
            dlg.accepted.connect(lambda: self.put_held([r for r in rows if r["id"] in dlg.picked()]))
            dlg.open()                                    # 지역 루프 없이(응답성 SOT §6)
        self._bg(look, show)

    def _put_back_held(self) -> list:
        return self._put_back(self.jr_hold.read().get("moves") or [], self.jr_hold)

    def _warn_held(self, left):
        QMessageBox.warning(self, tr("보관에 남은 명단"), tr("사진 {n}개를 옮기지 못했습니다 — 다른 프로그램이 열고 있으면 닫고 다시 하세요. 지금 있는 곳:\n{where}").format(
            n=len(left), where=self._where(left)))

    def put_held(self, rows) -> bool:
        """고른 명단의 사진을 제자리로 — 병합과 같은 차례(적기 → 옮기기 → 명함 DB 한 거래). 실패하면 사진을 보관 자리로 되돌린다."""
        if not rows or self.working or self._newer_log(self.jr_hold):
            return False
        from viewer.bizcard import holdback as HB, movelog
        self.working = True
        self.setEnabled(False)
        self.jr_hold.begin()
        moves, bad, done = [], [], []
        self.fd.move_note, self.fd.no_follow = self.jr_hold.note, True
        try:
            for r in rows:
                got = []
                for now, to in r["files"]:
                    try:
                        Path(to).parent.mkdir(parents=True, exist_ok=True)
                    except OSError:
                        pass
                    if not os.path.exists(to) and self.fd._rename(now, to, quiet=True):
                        got.append((now, to))
                    else:
                        bad.append((to, now))
                moves += got
                ok = {os.path.normcase(to) for _n, to in got}
                done.append(dict(r, files=got, cols={c: to for c, to in r["cols"].items() if os.path.normcase(to) in ok}))
        finally:
            self.fd.move_note, self.fd.no_follow = None, False
        self.jr_hold.finish(moves)
        dbp, bak, token = self.fd._store().path, self.bak, self.jr_hold.token

        bak_bad = []                                      # 백업을 못 고쳤다 — 조용히 넘기지 않는다(261211-247)

        def write():
            from viewer.bizcard.store import BizcardStore
            s2 = BizcardStore(dbp)
            try:
                P.move_db(s2, token, lambda s: HB.apply(s, done), key=P.HOLD_TOKEN_KEY)
            except Exception as e:                        # noqa: BLE001 — 메인에서 사진을 되돌린다
                return e
            finally:
                s2.close()
            try:
                HB.apply_backup(bak, done)
            except Exception as e:                        # noqa: BLE001 — 값 없이 예외 이름만
                _log.warning("[bizcard] hold back backup failed: %s", type(e).__name__)
                bak_bad.append(1)
            return None

        def end(err):
            left = self._put_back_held() if err is not None else []
            if not left:
                self.jr_hold.clear()
            self._bg_end()
            if err is not None:
                QMessageBox.warning(self, tr("보관에 남은 명단"), tr("명함 DB 를 쓰지 못해 하지 않았습니다({err}) — 잠시 뒤 다시 하세요.").format(err=type(err).__name__))
            if left or bad:
                self._warn_held(movelog.left(left) or bad)
            if bak_bad:
                QMessageBox.warning(self, tr("보관에 남은 명단"), tr("명단은 제자리로 돌렸지만 병합 전 백업은 고치지 못했습니다 — [병합 되돌리기] 를 하면 이 명단의 사진을 찾지 못할 수 있습니다."))
            self.reload()
        self._bg(write, end)
        return True

    def _newer_log(self, jr) -> bool:
        """더 새 판이 만든 옮김 기록이면 할 일을 알리고 참 — 기록·백업·보관 사진을 건드리지 않는다(릴리스 SOT §2.4, 261211-247)."""
        if not jr.newer():
            return False
        QMessageBox.warning(self, tr("중복 검토"), tr("더 새 판의 프로그램이 남긴 병합 기록이 있어 하지 않았습니다 — 명단과 사진, 그 기록은 그대로입니다. 프로그램을 새 판으로 업데이트한 뒤 다시 하세요."))
        return True

    def can_undo(self) -> bool:
        """되돌릴 병합이 있나 — 되돌리기 기록과 DB 백업이 둘 다 있을 때, 또는 멈춘 일이 옮긴 파일이 남았을 때. 새 판의 기록이면 눌러서 까닭을 보게 켠다."""
        return self.log_path.exists() and (self.bak.exists() or self.stopped() or self.jr.newer())

    def stopped(self) -> bool:
        """앞 일(병합·다중 명함 나누기)이 파일만 옮기고 멈췄나 — 명단은 바뀌지 않았다(261211-234)."""
        return self._moving is None and self.log_path.exists() and self.jr.stopped(self.fd._store().meta_get(P.MOVE_TOKEN_KEY))

    def showEvent(self, e):
        super().showEvent(e)
        if not self._asked_stopped:
            self._asked_stopped = True
            if self.stopped():
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(0, self._ask_stopped)

    def _ask_stopped(self):
        """멈춘 일이 있으면 창을 열 때 한 번 묻는다 — [아니요] 면 [병합 되돌리기] 로 나중에. 남은 것이 없으면 기록만 지운다."""
        from viewer.bizcard import movelog
        if self.working or not self.isVisible() or not self.stopped():
            return
        log_ = self.jr.read()
        if not movelog.left(log_.get("moves") or []) and not [x for x in log_.get("made") or [] if os.path.exists(x)]:
            self._log_clear()
            self.btn_undo.setVisible(self.can_undo())
            return
        self.undo()

    def _log_clear(self):
        if self.jr.newer():                                   # 백업도 그 기록의 짝이다
            return
        self.jr.clear()
        try:
            self.bak.unlink()
        except OSError:
            pass

    def group_cards(self, gi) -> list:
        """대표 먼저, 나머지는 묶음 차례(출처 순서) — 체크 안 한 것은 뺌."""
        g = self.groups[gi]
        rep = next(c for c in g["cards"] if c["id"] == self.rep[gi])
        return [rep] + [c for c in g["cards"] if c["id"] != rep["id"] and self.chk.get((gi, c["id"]))]

    def plan(self, gi):
        cards = self.group_cards(gi)
        if not (self.gchk.get(gi) and len(cards) >= 2):
            return None
        p = P.merge_plan(cards, self.groups[gi].get("manual"))
        for k, v in (self.edits.get(gi) or {}).items():   # '적용 후' 에서 손으로 고친 값이 이긴다(§5.24.8 '고치기')
            p["fields"][k] = v
            p["frm"].pop(k, None)                          # 출처 없음 = 손으로 고친 칸(주소록이 덮지 않음, D24)
        edited = self.edits.get(gi) or {}
        if ("name" in edited or "company" in edited) and "tags" not in edited:   # 고친 이름·회사로 자동 태그도(261120-53)
            p["fields"]["tags"] = P.auto_retag(p["fields"]["tags"], cards, p["fields"].get("name") or "",
                                               p["fields"].get("company") or "")[0]
        return p

    def fill(self):
        self._busy = True
        self.before.clear()
        for gi, g in enumerate(self.groups):
            cards = [next(c for c in g["cards"] if c["id"] == self.rep[gi])] + [c for c in g["cards"] if c["id"] != self.rep[gi]]
            top = None
            for c in cards:
                is_rep = c["id"] == self.rep[gi]
                cols = [c.get("name") or "", c.get("company") or "", _phone(c), ", ".join(c.get("emails") or []),
                        tr(SRC_LABEL[g["src"][c["id"]]]), tr("대표") if is_rep else tr(WHY_LABEL[g["why"][c["id"]]])]
                it = QTreeWidgetItem(cols)
                it.setData(0, ROLE, (gi, c["id"]))
                mk = (g.get("match") or {}).get(c["id"])
                if mk:                                     # 어느 휴대폰으로 묶였는지(§5.24.8 '묶기', 261120-55 — 이 PC 화면에만)
                    from viewer.bizcard import phone as PH
                    it.setToolTip(len(cols) - 1, tr("묶인 휴대폰: {n}").format(n=PH.format_kr(mk) or mk))
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                if is_rep:
                    it.setCheckState(0, Qt.CheckState.Checked if self.gchk[gi] else Qt.CheckState.Unchecked)
                    f = it.font(0)
                    f.setBold(True)
                    it.setFont(0, f)
                    self.before.addTopLevelItem(it)
                    top = it
                else:
                    it.setCheckState(0, Qt.CheckState.Checked if self.chk[(gi, c["id"])] else Qt.CheckState.Unchecked)
                    top.addChild(it)
            top.setExpanded(True)
        self._fill_suspects()
        self._fill_gone()
        for i in range(self.before.columnCount()):
            self.before.resizeColumnToContents(i)
        self._busy = False
        self.fill_after()

    def _fill_suspects(self):
        """'잘못 합쳐짐 의심' 갈래(§5.24.8, 261122-1) — 010 이 적은 사람(기준) 아래 010 둘 이상 명단. 체크 없음, [적용] 은 합치지 않는다."""
        from viewer.bizcard import phone as PH
        st = self.fd._store()
        for si, e in enumerate(getattr(self, "suspects", []) or []):
            b = e["base"]
            top = QTreeWidgetItem([b.get("name") or "", b.get("company") or "", _phone(b), ", ".join(b.get("emails") or []),
                                   tr(SRC_LABEL[P.card_source(st, b)]), tr("잘못 합쳐짐 의심")])
            top.setData(0, ROLE, (SUS, si, b["id"]))
            top.setToolTip(5, tr("이 사람의 휴대폰이 010 번호가 둘 이상인 다른 이름의 명단에도 있습니다 — 합치지 않고 고쳐서 바로잡으세요"))
            self.before.addTopLevelItem(top)
            for s_ in e["subs"]:
                it = QTreeWidgetItem([s_.get("name") or "", s_.get("company") or "", _phone(s_), ", ".join(s_.get("emails") or []),
                                      tr(SRC_LABEL[P.card_source(st, s_)]),
                                      tr("번호 겹침 — 010 {n}개").format(n=len(P.mobiles_010(s_)))])
                it.setData(0, ROLE, (SUS, si, s_["id"]))
                k = e["key"].get(s_["id"]) or ""
                it.setToolTip(5, tr("겹친 휴대폰: {n}").format(n=PH.format_kr(k) or k))
                top.addChild(it)
            top.setExpanded(True)

    def _fill_gone(self):
        """'풀림' 갈래(261207-33, §5.24.8 '풀린 명함') — 고쳐서 묶음에서 빠진 명함을 흐리게, 체크 없음, 병합 대상 아님."""
        if not self.gone:
            return
        st = self.fd._store()
        grey = self.palette().placeholderText()
        top = QTreeWidgetItem([tr("풀림 — 고쳐서 묶음에서 빠진 명함 {n}").format(n=len(self.gone)), "", "", "", "", ""])
        top.setData(0, ROLE, (GONE, None))
        top.setForeground(0, grey)
        self.before.addTopLevelItem(top)
        for cid, c in self.gone.items():
            it = QTreeWidgetItem([c.get("name") or "", c.get("company") or "", _phone(c), ", ".join(c.get("emails") or []),
                                  tr(SRC_LABEL[P.card_source(st, c)]), tr("풀림")])
            it.setData(0, ROLE, (GONE, cid))
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            for col in range(it.columnCount()):
                it.setForeground(col, grey)
            top.addChild(it)
        top.setExpanded(True)

    def gone_items(self) -> list:
        """'풀림' 아래 줄들(검사가 찾는다)."""
        for i in range(self.before.topLevelItemCount()):
            top = self.before.topLevelItem(i)
            if (top.data(0, ROLE) or (None,))[0] == GONE:
                return [top.child(k) for k in range(top.childCount())]
        return []

    def suspect_items(self) -> list:
        """'잘못 합쳐짐 의심' 맨 위 줄들(검사가 찾는다)."""
        return [self.before.topLevelItem(i) for i in range(self.before.topLevelItemCount())
                if (self.before.topLevelItem(i).data(0, ROLE) or (None,))[0] == SUS]

    def fill_after(self):
        self._busy = True
        try:
            self._fill_after()
        finally:
            self._busy = False

    def _fill_after(self):
        self.after.clear()
        n_g = n_d = 0
        for gi, g in enumerate(self.groups):
            p = self.plan(gi)
            rep = next(c for c in g["cards"] if c["id"] == self.rep[gi])
            top = QTreeWidgetItem([rep.get("name") or "", "", ""])
            top.setData(0, ROLE, (gi, None))
            self.after.addTopLevelItem(top)
            if p is None:
                top.setText(1, tr("(합치지 않음)"))
                top.setForeground(1, self.palette().placeholderText())
                continue
            n_g += 1
            n_d += len(p["drop"])
            top.setText(0, p["fields"]["name"])
            n10 = len(P.plan_010(p))
            if n10 >= 2:                                   # 010 경고(§5.24.8, 261122-1) — 다른 사람이 섞였을 수 있음
                top.setText(0, tr("{name} — 010 {n}개").format(name=p["fields"]["name"], n=n10))
                top.setToolTip(0, tr("합치면 010 번호가 {n}개 — 다른 사람이 섞이지 않았는지 확인하세요").format(n=n10))
                f0 = top.font(0)
                f0.setBold(True)
                top.setFont(0, f0)
            top.setText(1, p["fields"]["company"])
            top.setText(2, tr(SRC_LABEL[g["src"][p["keeper"]]]))
            mine = self.edits.get(gi) or {}
            for k, label in SHOW:                          # 빈 칸도 보인다 — 고쳐 채울 수 있게
                val = _val(p["fields"], k)
                frm = p["frm"].get(k)
                src = tr("직접") if k in mine else (tr(SRC_LABEL[g["src"][frm]]) if frm else
                                                   (tr("모두") if val and k in ("phones", "emails", "urls", "memo") else ""))
                it = QTreeWidgetItem([tr(label), val.replace("\n", " ⏎ "), src])
                it.setData(0, ROLE, (gi, k))
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
                if val != _val(rep, k) or k in mine:
                    f = it.font(1)
                    f.setBold(True)
                    it.setFont(1, f)
                top.addChild(it)
            top.setExpanded(True)
        for i in range(self.after.columnCount()):
            self.after.resizeColumnToContents(i)
        self.lbl.setText(tr("묶음 {g}개 · 합칠 묶음 {n}개 · 지울 명함 {d}장").format(g=len(self.groups), n=n_g, d=n_d))
        self.btn_apply.setEnabled(n_g > 0)

    # ── '적용 후' 값 고치기 (§5.24.8 '고치기', 사용자 지시 261119) ──
    def _edit_start(self, it, col):
        d = it.data(0, ROLE)
        if it.parent() is None or not d or not isinstance(d[1], str):
            return
        self._busy = True
        it.setText(1, _val(self.plan(d[0])["fields"], d[1]))       # 고칠 때는 여러 줄 메모도 원래 글로
        self._busy = False
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self.after.editItem(it, 1))   # 누름으로 바뀐 고른 줄·사진 정리가 끝난 뒤에 연다

    def _edited(self, it, col):
        if self._busy or col != 1 or it.parent() is None:
            return
        gi, k = it.data(0, ROLE)
        self.set_edit(gi, k, it.text(1))

    def set_edit(self, gi, k, text):
        """묶음 gi 의 칸 k 를 text 로(전화·메일·누리집은 쉼표로 나눔, 메모의 ' ⏎ ' 는 줄바꿈)."""
        g = self.groups[gi]
        text = (text or "").replace(" ⏎ ", "\n").strip()
        if k == "phones":
            kinds = {}
            for c in g["cards"]:
                for kind, num in c.get("phones") or []:
                    kinds.setdefault(P._phone_key(num) or num, kind)
            val = []
            for num in [x.strip() for x in text.split(",") if x.strip()]:
                key = P._phone_key(num) or num
                val.append((kinds.get(key) or ("cell" if key.startswith(P.MOBILE_PREFIX) else "work"), num))
        elif k in ("emails", "urls"):
            val = [x.strip() for x in text.split(",") if x.strip()]
        else:
            val = text
        self.edits.setdefault(gi, {})[k] = val
        self.fill_after()

    def _checked(self, it, col):
        if self._busy or col != 0:
            return
        d = it.data(0, ROLE)
        if not d or d[0] in (SUS, GONE):
            return
        gi, cid = d
        on = it.checkState(0) == Qt.CheckState.Checked
        if cid == self.rep[gi]:
            self.gchk[gi] = on
        else:
            self.chk[(gi, cid)] = on
        self.fill_after()

    def _sync(self, cur, other):
        if cur is None:
            return
        while cur.parent() is not None:
            cur = cur.parent()
        gi = (cur.data(0, ROLE) or (None,))[0]
        if not isinstance(gi, int):
            return                                       # 잘못 합쳐짐 의심 줄 — '적용 후' 짝 없음
        top = other.topLevelItem(gi)
        if top is not None and other.currentItem() is not top and (other.currentItem() is None
                                                                   or self._top_gi(other.currentItem()) != gi):
            other.setCurrentItem(top)

    # ── 명함 그림 (§5.24.8 '명함 그림') ──
    def _preview(self, cur):
        """고른 줄의 묶음 — 그림 명함의 앞·뒷면을 썸네일 줄에, 고른 명함의 앞면을 크게. 그림이 없으면 글만."""
        self.thumbs.blockSignals(True)
        self.thumbs.clear()
        self.thumbs.blockSignals(False)
        if cur is None:
            self._show_big("")
            return
        d = cur.data(0, ROLE)
        if d and d[0] == SUS:                            # 잘못 합쳐짐 의심 — 기준과 아래 명단의 그림
            e = self.suspects[d[1]]
            cards, cid = [e["base"]] + list(e["subs"]), d[2]
        elif d and d[0] == GONE:                         # 풀림 — 그 명함(머리 줄이면 모두)
            cid = d[1]
            cards = [self.gone[cid]] if cid in self.gone else list(self.gone.values())
        else:
            gi, cid = d
            if not isinstance(cid, int) or cid not in {c["id"] for c in self.groups[gi]["cards"]}:
                p = self.plan(gi)
                cid = p["keeper"] if p else self.rep[gi]
            cards = self.group_cards_all(gi)
        pick, jobs = None, []
        self.thumbs.blockSignals(True)
        for c in cards:
            sides = [] if V.is_contact(c) else [(k, c.get(k)) for k in ("front", "back")]
            pf = self.fd._photo_front(c) if hasattr(self.fd, "_photo_front") else ""
            sides += [(ph, ph) for ph in (P.person_photos(pf) if pf else [])]   # 인물 사진도(261207-33 — 지울 수 있게)
            for key, side in sides:
                if not side or not os.path.exists(side):
                    continue
                it = QListWidgetItem(c.get("name") or "")
                it.setData(ROLE, side)
                it.setData(PICK, (c["id"], key))
                jobs.append((self.thumbs.count(), side, THUMB, THUMB))
                it.setToolTip(os.path.basename(side))
                self.thumbs.addItem(it)
                if pick is None and c["id"] == cid:
                    pick = it
        self.thumbs.blockSignals(False)
        self._img_gen += 1
        self._load_imgs(jobs)
        pick = pick or self.thumbs.item(0)
        if pick is not None:
            self.thumbs.blockSignals(True)
            self.thumbs.setCurrentItem(pick)
            self.thumbs.blockSignals(False)
        self._show_big(pick.data(ROLE) if pick is not None else "")
        self.btn_del_pic.setEnabled(pick is not None and not self.working)

    def _thumb_menu(self, pos):
        it = self.thumbs.itemAt(pos)
        if it is None:                                    # 아이콘 보기는 itemAt 이 칸 가장자리를 놓친다 — 보이는 칸으로 다시 찾기
            it = next((self.thumbs.item(i) for i in range(self.thumbs.count())
                       if self.thumbs.visualItemRect(self.thumbs.item(i)).contains(pos)), None)
        if it is None:
            return
        self.thumbs.setCurrentItem(it)
        m = QMenu(self)
        m.addAction(tr("그림 삭제"), lambda: self.delete_thumb())
        self._last_menu = m
        run_menu(m, self.thumbs.viewport().mapToGlobal(pos))

    def delete_thumb(self, ask: bool = True) -> bool:
        """[그림 삭제](261207-33, D38) — 썸네일 줄에서 고른 앞면·뒷면·인물 사진 하나를 휴지통으로(`delete_card_pictures` 규칙 그대로),
        확인 한 번, 지운 뒤 다시 묶는다(빠진 명함은 '풀림')."""
        it = self.thumbs.currentItem()
        if it is None or self.working or not it.data(PICK):
            return False
        cid, key = it.data(PICK)
        c = P.card_by_id(self.fd._store(), cid)
        if c is None:
            return False
        if key == "front":
            why = tr("명함 앞면입니다 — 뒷면이 있으면 뒷면이 앞면이 되고, 없으면 그림 없는 명함이 됩니다(원본 스캔도 휴지통).")
        elif key == "back":
            why = tr("명함 뒷면입니다.")
        else:
            why = tr("인물 사진입니다.")
        from viewer.widgets.bizcard_import_dialog import ask_trash
        if ask and not ask_trash(self, tr("중복 검토"), tr("고른 그림을 휴지통으로 보냅니다 — {why}").format(why=why), self.fd.picture_files(c, [key])):
            return False
        ok = self.fd.delete_card_pictures(c, [key])
        self.reload()
        return ok

    def group_cards_all(self, gi) -> list:
        g = self.groups[gi]
        return [next(c for c in g["cards"] if c["id"] == self.rep[gi])] + [c for c in g["cards"] if c["id"] != self.rep[gi]]

    def _show_big(self, path):
        self.big_path = path or ""
        self._big_gen = getattr(self, "_big_gen", 0) + 1
        if not path:
            self.big.setPixmap(QPixmap())
            self.big.setText(tr("(명함 그림 없음)"))
            return
        self._load_imgs([(-1, path, max(200, self.big.width()), max(120, self.big.height()))], big=self._big_gen)

    def _load_imgs(self, jobs, big=None):
        """그림 읽기는 배경(응답성 SOT) — 명함찾기와 같은 `_read`(축소 읽기). 세대가 바뀌면 늦게 온 그림은 버린다."""
        if not jobs:
            return
        from viewer.workers import run_in_thread
        w = _ImgWorker(self._img_gen, big, jobs)
        w.one.connect(self._img_ready)
        self.imgs_pending += len(jobs)
        keep = getattr(self.fd._mw, "_thread_keep", None) if self.fd._mw is not None else None
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)

    def _img_ready(self, gen, big, i, path, img):
        self.imgs_pending = max(0, self.imgs_pending - 1)
        if img.isNull():
            return
        if i < 0:
            if big == getattr(self, "_big_gen", 0) and path == self.big_path:
                self.big.setPixmap(QPixmap.fromImage(img).scaled(max(200, self.big.width()), max(120, self.big.height()),
                                   Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            return
        it = self.thumbs.item(i) if gen == self._img_gen else None  # noqa: E501
        if it is not None and it.data(ROLE) == path:
            it.setIcon(QIcon(QPixmap.fromImage(img).scaled(THUMB, THUMB, Qt.AspectRatioMode.KeepAspectRatio,
                                                            Qt.TransformationMode.SmoothTransformation)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.big_path:
            self._show_big(self.big_path)

    @staticmethod
    def _top_gi(it):
        while it.parent() is not None:
            it = it.parent()
        return it.data(0, ROLE)[0]

    def set_rep(self, gi, cid):
        """묶음의 대표를 바꿈(오른쪽 메뉴 '대표로') — 옛 대표는 체크한 유사 명함으로."""
        old = self.rep[gi]
        if old == cid:
            return
        self.chk.pop((gi, cid), None)
        self.chk[(gi, old)] = True
        self.rep[gi] = cid
        self.gchk[gi] = True
        self.fill()

    def _menu(self, pos):
        it = self.before.itemAt(pos)
        if it is None:
            return
        d = it.data(0, ROLE)
        if d and d[0] == GONE and d[1] is None:          # '풀림' 머리 줄
            return
        if d and d[0] in (SUS, GONE):                    # 잘못 합쳐짐 의심·풀림 — 고치기·사진 삭제·나누기(§5.24.8, 261122-1·261207-33)
            cid = d[2] if d[0] == SUS else d[1]
            m = QMenu(self)
            m.addAction(tr("명함 고치기"), lambda: self.edit_card(None, cid))
            c = P.card_by_id(self.fd._store(), cid)
            if c is not None and (not V.is_contact(c) or self.fd._photo_front(c) and P.person_photos(self.fd._photo_front(c))):
                m.addAction(tr("명함 사진 삭제"), lambda: self.delete_pictures(cid))
            m.addAction(tr("나누기"), lambda: self.split(cid))
            self._last_menu = m
            run_menu(m, self.before.viewport().mapToGlobal(pos))
            return
        gi, cid = d
        m = QMenu(self)
        if it.parent() is not None:
            m.addAction(tr("대표로"), lambda: self.set_rep(gi, cid))
        m.addAction(tr("명함 고치기"), lambda: self.edit_card(gi, cid))   # 그 명함 자체(§5.24.8 '명함 고치기')
        c = next((x for x in self.groups[gi]["cards"] if x["id"] == cid), None)
        if c is not None and (not V.is_contact(c) or self.fd._photo_front(c) and P.person_photos(self.fd._photo_front(c))):
            m.addAction(tr("명함 사진 삭제"), lambda: self.delete_pictures(cid))   # 고른 앞면·뒷면·인물 사진만(§5.24.8, 261120-65)
        self._last_menu = m
        run_menu(m, self.before.viewport().mapToGlobal(pos))

    def edit_card(self, gi, cid, dlg=None) -> bool:
        """'적용 전' 명함 하나를 고쳐 명함 DB 에 — 명함찾기 [저장] 과 같은 길(`store_card_edit`). 묶음은 그대로, 그 줄·합친 결과만 새로.
        dlg = 검사용(이미 값을 넣은 CardEditDialog — 실행하지 않고 그 값으로)."""
        if gi is None:                                   # 잘못 합쳐짐 의심 줄(묶음 밖)
            c = P.card_by_id(self.fd._store(), cid)
        else:
            c = next((x for x in self.groups[gi]["cards"] if x["id"] == cid), None)
        if c is None:
            return False
        if dlg is None:
            dlg = CardEditDialog(c, self)
            if run_modal(dlg) != QDialog.DialogCode.Accepted:
                return False
        fields = self.fd.store_card_edit(c, dlg.values())
        if fields is None:
            return False
        self.reload()                                    # 고친 값으로 다시 묶는다 — 지운 번호로 이어졌던 명함은 빠진다(사용자 결정 261121)
        if not getattr(self.fd, "_dirty", False):
            self.fd.refresh()                            # 명함찾기 목록도 고친 값으로(보던 고침이 있으면 건드리지 않음)
        return True

    def split(self, cid, dlg=None) -> int:
        """'나누기'(§5.32, 261122-1) — 전체 명단 관리와 같은 길(`run_split`), 나눈 뒤 다시 묶는다. 반환 = 새 id(안 했으면 0)."""
        from viewer.widgets.bizcard_roster_dialog import run_split
        if self.working:
            return 0
        nid = run_split(self, self.fd, cid, dlg=dlg)
        if nid:
            self.reload()
        return nid

    def detach_image(self, cid, ask: bool = True) -> bool:
        """'명함 그림 떼기'(§5.24.8, 사용자 결정 261121) — 잘못 붙은 다른 사람의 명함 그림만 뗀다: 정리본 앞·뒷면을 휴지통으로,
        이 명함은 그림 없는 명함(연락처·메모·태그 그대로), 인물 사진은 새 자리로 옮김. 원본 스캔은 그대로라 명함 OCR 관리에서 다시 읽을 수 있다."""
        c = P.card_by_id(self.fd._store(), cid)
        if not c or V.is_contact(c) or self.working:
            return False
        if ask and QMessageBox.question(self, tr("중복 검토"), tr(
                "'{n}' 에 붙은 명함 그림(정리본 앞·뒷면)을 휴지통으로 보내고 그림 없는 명함으로 둡니다 — 연락처·메모는 그대로, "
                "원본 스캔은 남아 명함 OCR 관리에서 다시 읽을 수 있습니다.").format(n=c.get("name") or "")) != QMessageBox.StandardButton.Yes:
            return False
        ok = self.fd.detach_card_image(c, originals=True)   # 앞·뒷면 모두 — 원본 스캔도(사용자 결정 261121, 261120-65)
        self.reload()
        return ok

    def delete_pictures(self, cid, ask: bool = True) -> bool:
        """'명함 사진 삭제'(§5.24.8, 261120-65·-69) — 창에서 고른 앞면·뒷면·인물 사진만 휴지통으로, 지운 뒤 다시 묶는다."""
        c = P.card_by_id(self.fd._store(), cid)
        if not c or self.working:
            return False
        pf = self.fd._photo_front(c)
        dlg = PicturePickDialog(c, P.person_photos(pf) if pf else [], self)
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return False
        picks = dlg.picks()
        if not picks:
            return False
        from viewer.widgets.bizcard_import_dialog import ask_trash
        if ask and not ask_trash(self, tr("중복 검토"), tr("고른 사진 {n}개를 휴지통으로 보냅니다.").format(n=len(picks)), self.fd.picture_files(c, picks)):
            return False
        ok = self.fd.delete_card_pictures(c, picks)
        self.reload()
        return ok

    def toggle_full(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.toggle_full()                          # 전체 화면에서 Esc 는 창을 닫지 않고 돌아온다
            return
        super().keyPressEvent(e)

    # ── 이미 들어간 다중 명함 사진 (§5.26 '이미 들어간 명함') ──
    def multi_targets(self) -> dict:
        """{셀 사진: (명함 행, 잘라낸 것을 둘 폴더)} — 원본 그림이 있으면 원본(그 옆), 없으면 정리본(정리 폴더 위 = 원천 폴더)."""
        from viewer.bizcard import multisplit as M
        out = {}
        for r in self.fd._store().con.execute("SELECT * FROM cards").fetchall():
            c = self.fd._store()._row(r)
            if V.is_contact(c):
                continue
            src = P._real(c.get("src_key") or "")
            if src and os.path.isfile(src) and Path(src).suffix.lower() in M.img_exts() \
                    and Path(src).parent.name != M.MULTI_DIR:
                out[src] = (c, None)
                continue
            f = P._real(c.get("front") or "")
            if f and os.path.isfile(f):
                out[f] = (c, str(Path(f).parent.parent))
        return out

    def find_multi(self, ask: bool = True):
        """[다중 명함 찾기] — 이미 들어간 그림 명함의 사진을 배경에서 세어(이미 센 것은 건너뜀) 여럿이면 확인 창.
        세는 동안 단추는 [멈춤](중간 취소), 글로 'n / m' 진행."""
        if getattr(self, "_mw_multi", None) is not None and not self._mw_multi.done_event.is_set():
            self._mw_multi.request_cancel()            # 두 번째 누름 = 멈춤
            return None
        from viewer.bizcard.importer import MultiWorker
        from viewer.workers import run_in_thread
        self._multi_targets = self.multi_targets()
        self.multi_found = []
        self._multi_ask = ask
        w = MultiWorker(list(self._multi_targets), self.fd._db)
        self._mw_multi = w
        self.btn_multi.setText(tr("멈춤"))
        self.lbl.setText(tr("다중 명함 찾는 중 — 사진 {n}장").format(n=len(self._multi_targets)))
        w.found.connect(lambda p, q, pv: self.multi_found.append((p, q, pv)))
        w.progressed.connect(lambda d, t: self.lbl.setText(tr("다중 명함 찾는 중 {d} / {t}").format(d=d, t=t)))
        w.finishedAll.connect(self._multi_counted)
        keep = getattr(self.fd._mw, "_thread_keep", None) if self.fd._mw is not None else None
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)
        return w

    def _multi_counted(self, ok):
        self.btn_multi.setText(tr("다중 명함 찾기"))
        self.fill_after()
        if not ok:
            return
        if not self.multi_found:
            if self._multi_ask:
                QMessageBox.information(self, tr("다중 명함 찾기"), tr("한 사진에 명함이 여럿인 것을 찾지 못했습니다."))
            return
        from viewer.widgets.bizcard_multi_dialog import MultiSplitDialog
        dlg = MultiSplitDialog(self.multi_found, self, old_counts={p: 1 for p, _q, _v in self.multi_found})
        self.multi_dlg = dlg
        dlg.finished.connect(lambda _r: self._multi_chosen(dlg))
        dlg.open()

    def _multi_chosen(self, dlg):
        from viewer.bizcard import multisplit as M
        from viewer.bizcard.store import source_sig
        st = self.fd._store()
        if dlg.skipped:
            seen = dict(st.meta_get(M.SEEN_KEY) or {})
            for p in dlg.skipped:
                seen[os.path.normcase(os.path.abspath(p))] = source_sig([p])
            st.meta_set(M.SEEN_KEY, seen)
        if not dlg.jobs:
            return
        if self.working or self._newer_log(self.jr):
            return
        if self.stopped():                              # 멈춘 일부터 — 그 '병합 보관' 을 비우면 안 된다(261211-234)
            self.undo()
            return
        self._drop_old_hold()                           # 되돌리기는 마지막 하나 — 합치기와 같은 길(§5.24.8 '되돌리기')
        dbp, bak = st.path, self.bak
        jobs = [(p, q, self._multi_targets[p][1]) for p, q in dlg.jobs]
        self._bg(lambda: dbutil.copy_db(dbp, bak), lambda _r: self._multi_split_start(jobs))   # 예전 명함을 지우기 전 DB 백업

    def _multi_split_start(self, jobs):
        from viewer.bizcard.importer import SplitWorker
        from viewer.workers import run_in_thread
        self._begin_moves(tr("나누지 못했습니다({err}) — 옮긴 사진은 제자리로 돌렸고 명단은 그대로입니다."))
        w = SplitWorker(jobs)
        w.moved = _Noted(self.jr)                       # 원본을 '다중 원본' 으로 옮긴 것도 바로 적는다
        self._split_worker = w                          # `working` 은 그대로 — 자르는 동안 다른 병합이 기록을 지우지 않게(261211-234)
        w.done.connect(self._multi_split_done)
        keep = getattr(self.fd._mw, "_thread_keep", None) if self.fd._mw is not None else None
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)

    def _multi_split_done(self, out):
        """나눴으면 예전 한 장짜리 명함은 지우고(정리본·인물 사진 휴지통, D31) 묶음을 다시 — 잘라낸 것은 명함 OCR 관리로 읽는다."""
        self.multi_split = {p: made for p, made in out.items() if made}
        moves = list(getattr(self._split_worker, "moved", []))
        made = [x for v in self.multi_split.values() for x in v]
        self._moving["made"] = made
        self.working = True
        try:
            folders, rows = self._multi_put_away(moves)
            self._finish_moves(moves, made=made)
        except Exception as e:                  # noqa: BLE001 — 옮기다 실패 — 제자리로(261211-234)
            self._moves_failed(e)
            return

        def drop(s2):
            for c in rows:
                if c.get("src_key"):
                    s2.delete_src(c["src_key"], commit=False)
                else:
                    s2.delete_card(c["id"], commit=False)
        self._bg(self._db_job(drop), lambda _r: self._multi_split_written(folders, made))

    def _multi_put_away(self, moves) -> tuple:
        """나눈 사진마다 예전 정리본·인물 사진을 '병합 보관' 으로 — 하나라도 못 옮긴 명함은 건너뜀. 반환 = (읽을 폴더들, 지울 명단들)."""
        folders, rows = [], []
        for p in self.multi_split:
            c, outd = self._multi_targets[p]
            ok = True
            for f in [x for grp in P.card_files(c)[1:] for x in grp if os.path.exists(x)]:   # 정리본·인물 사진 → '병합 보관'(되돌리기)
                hd = P.hold_dir(f)
                try:
                    hd.mkdir(parents=True, exist_ok=True)
                except OSError:
                    ok = False
                    continue
                to = str(_unique(hd, os.path.basename(f)))
                if self.fd._rename(f, to, quiet=True):
                    moves.append((f, to))
                else:
                    ok = False
            if ok:
                rows.append(c)
                folders.append(outd or str(Path(p).parent))
        return folders, rows

    def _multi_split_written(self, folders, made):
        self._moving = None
        self._bg_end()
        self.reload()
        from viewer.widgets.bizcard_import_dialog import warn_split_failed
        warn_split_failed(self, getattr(self, "_split_worker", None))
        if folders and self.fd._mw is not None and hasattr(self.fd._mw, "_action_bizcard_import") and (
                not self._multi_ask or QMessageBox.question(
                    self, tr("다중 명함 찾기"),
                    tr("명함 {n}장으로 나눴습니다 — 명함 OCR 관리를 열어 읽을까요?").format(n=len(made))) == QMessageBox.StandardButton.Yes):
            from PyQt6.QtCore import QTimer
            mw, f = self.fd._mw, folders[0]
            self.accept()                              # 이 창(모달)을 닫아야 명함 OCR 관리 창을 쓸 수 있다
            QTimer.singleShot(0, lambda: mw._action_bizcard_import(f))

    # ── 파일 옮김 + DB 쓰기를 한 일로 (261211-234, 명함찾기 SOT §5.24.8 '되돌리기') ──
    def _begin_moves(self, fail_text: str):
        """옮기기 시작 — 이제부터 `fd._rename` 이 옮기기 전에 적는다. 실패하면 `_moves_failed` 가 모두 되돌리고 fail_text 로 알린다."""
        self.jr.begin()
        self._moving = {"text": fail_text, "made": []}
        self.fd.move_note, self.fd.no_follow = self.jr.note, True       # 명단의 경로는 아래 DB 쓰기가 한 번에(따라가기 없이, 261211-235)

    def _finish_moves(self, moves, **extra):
        self.fd.move_note, self.fd.no_follow = None, False
        self.jr.finish(moves, **extra)

    def _db_job(self, fn):
        """배경에서 — 자기 연결로 fn(store) 과 '끝남' 표식을 한 거래로(`people.move_db`)."""
        dbp, token = self.fd._store().path, self.jr.token

        def write():
            from viewer.bizcard.store import BizcardStore
            s2 = BizcardStore(dbp)
            try:
                P.move_db(s2, token, fn)
            finally:
                s2.close()
        return write

    def _put_back(self, moves, jr=None) -> list:
        """옮긴 파일을 거꾸로 제자리로 — 하나 돌릴 때마다 기록(jr, 기본은 병합 기록)에 적는다. 반환 = 돌리지 못한 옮김들."""
        from viewer.bizcard import movelog
        self.fd.no_follow = True                          # 명단은 이미 제자리 모습(안 바뀌었거나 백업으로 되돌림)
        try:
            return movelog.put_back(moves, lambda a, b: self.fd._rename(a, b, quiet=True), (jr or self.jr).back)
        finally:
            self.fd.no_follow = False

    @staticmethod
    def _where(left) -> str:
        return "\n".join(sorted({os.path.dirname(b) for _a, b in left}))

    def _moves_failed(self, err):
        """옮기기나 DB 쓰기가 실패 — 명단은 그대로이니 파일을 모두 제자리로. 못 돌린 것은 어디 있는지 알리고 [병합 되돌리기] 를 남긴다."""
        from viewer.bizcard import movelog
        job, self.fd.move_note, self.fd.no_follow = self._moving, None, False
        self.jr.close()
        left = self._put_back(self.jr.read().get("moves") or [])
        if job["made"]:                                  # 나눠서 새로 만든 그림 — 원본이 제자리로 왔을 때만 치운다
            made = [x for x in job["made"] if os.path.exists(x)]
            if made and not left:
                from viewer.widgets.bizcard_import_dialog import trash_paths
                trash_paths(self, self.fd._mw, made)
        self._moving = None
        if not left:
            self._log_clear()
        self._bg_end()
        self.last_error = type(err).__name__
        if left:
            QMessageBox.warning(self, tr("중복 검토"), tr("하지 못했습니다({err}). 명단은 그대로인데 사진 {n}개를 제자리로 돌리지 못했습니다 — 다른 프로그램이 열고 있으면 닫고 [병합 되돌리기] 를 누르세요. 지금 있는 곳:\n{where}").format(
                err=self.last_error, n=len(movelog.left(left)), where=self._where(movelog.left(left))))
        else:
            QMessageBox.warning(self, tr("중복 검토"), job["text"].format(err=self.last_error))
        self.reload()

    # ── 적용·되돌리기 ──
    def apply(self, ask: bool = True, confirm=None) -> int:
        """[중복 명단 병합]. confirm = 병합 확인 창(없으면 ask) — 새 명함 추가 '병합하고 다음' 은 이미 물었으므로 False(실패 알림은 그대로)."""
        confirm = ask if confirm is None else confirm
        plans = [(gi, p) for gi, p in ((gi, self.plan(gi)) for gi in range(len(self.groups))) if p]
        if not plans:
            return 0
        if not self.working and self._newer_log(self.jr):
            return 0
        if not self.working and self.stopped():          # 멈춘 일부터 제자리로 — 그 '병합 보관' 을 비우면 안 된다(261211-234)
            self.undo()
            return 0
        n_d = sum(len(p["drop"]) for _gi, p in plans)
        n_w = sum(1 for _gi, p in plans if len(P.plan_010(p)) >= 2)     # 010 경고(§5.24.8, 261122-1)
        msg = tr("묶음 {n}개를 합칩니다 — 대표가 아닌 명함 {d}장은 지웁니다(그림 파일은 '병합 보관' 폴더로). [병합 되돌리기] 로 되돌릴 수 있습니다.").format(
            n=len(plans), d=n_d)
        if n_w:
            msg += "\n\n" + tr("합치면 010 번호가 둘 이상 되는 묶음이 {n}개 있습니다 — 다른 사람이 섞이지 않았는지 확인하세요.").format(n=n_w)
        self.last_confirm = msg
        if confirm and QMessageBox.question(self, tr("중복 검토"), msg) != QMessageBox.StandardButton.Yes:
            return 0
        if self.working:
            return 0
        st = self.fd._store()
        self._drop_old_hold()
        dbp, bak = st.path, self.bak
        self._bg(lambda: dbutil.copy_db(dbp, bak), lambda _r: self._apply(st, plans, ask))   # 적용 전 DB 백업(되돌리기)
        return len(plans)                                     # 끝은 배경 쓰기 뒤 `_applied` — 그동안 `working`

    def _apply(self, st, plans, ask) -> None:
        """파일을 옮기고(적으면서) → 기록을 마치고 → 배경에서 명함 DB 를 한 거래로(261211-234). 어디서 실패하든 `_moves_failed` 가 제자리로."""
        self._begin_moves(tr("병합하지 못했습니다({err}) — 옮긴 사진은 제자리로 돌렸고 명단은 그대로입니다. 잠시 뒤 다시 하세요."))
        moves, failed, jobs, retags, merged = [], 0, [], [], set()
        groups_log, self.merge_check = {}, []
        for gi, p in plans:
            byid = {c["id"]: c for c in self.groups[gi]["cards"]}
            keeper = byid[p["keeper"]]
            start = len(moves)
            ids = [p["keeper"]] + list(p["drop"])
            if max(len(P.mobiles_010(byid[i])) for i in ids) <= 1 and len(P.plan_010(p)) >= 2:   # 합친 뒤 확인(261122-1)
                self.merge_check.append({"keeper": p["keeper"], "ids": ids, "nums": P.plan_010(p),
                                         "names": [byid[i].get("name") or "" for i in ids]})
            if p["photo_from"] is not None:                   # 남길 행에 인물 사진이 없으면 옮긴다
                for ph in P.person_photos(P._real(byid[p["photo_from"]]["front"])):
                    to = str(P.next_photo_path(keeper["front"]))
                    if self.fd._rename(ph, to, quiet=True):
                        moves.append((ph, to))
                    else:
                        failed += 1
            extra = {}
            if not V.is_contact(keeper):
                got = self.fd.rename_card_files(keeper, p["fields"]["name"], p["fields"]["company"], moves)
                if got and got != (keeper["front"], keeper.get("back") or ""):
                    extra = {"front": got[0], "back": got[1]}
            for cid in p["drop"]:
                c = byid[cid]
                if V.is_contact(c):
                    continue
                hd = P.hold_dir(P._real(c["front"]))
                for f in [x for grp in P.card_files(c) for x in grp]:
                    try:
                        hd.mkdir(parents=True, exist_ok=True)
                    except OSError:
                        failed += 1
                        continue
                    to = str(_unique(hd, os.path.basename(f)))
                    if self.fd._rename(f, to, quiet=True):
                        moves.append((f, to))
                    else:
                        failed += 1
            jobs.append((p, extra))
            groups_log[str(p["keeper"])] = {"ids": ids, "moves": moves[start:]}   # 묶음별 옮김 — 고른 묶음만 되돌리기
            merged |= set(ids)
            nf = extra.get("front") or keeper["front"]
            nb = extra.get("back", keeper.get("back") or "")
            paths = [x for x in (nf, nb) if x and os.path.exists(x)]
            if paths:
                old_auto = P.auto_retag(p["fields"]["tags"], list(byid.values()), p["fields"].get("name") or "",
                                        p["fields"].get("company") or "")[1]   # 합친 명함들의 옛 회사 태그를 파일에서도 걷음(261120-53)
                retags.append((paths, old_auto, p["fields"]["tags"]))
        self._finish_moves(moves, groups=groups_log)

        def write(s2):                                        # 명함 DB 쓰기 — 배경, 자기 연결로, 모든 묶음을 한 거래로
            for p, extra in jobs:
                P.merge_db(s2, p, extra)
        self.last_failed = failed
        self._bg(self._db_job(write), lambda _r: self._applied(failed, ask, retags, merged))

    def _applied(self, failed, ask, retags=(), merged=()):
        self._moving = None                                   # 여기부터는 끝난 일 — 되돌리기는 [병합 되돌리기]
        self._merged_ids = set(getattr(self, "_merged_ids", set())) | set(merged)
        for args in retags:
            try:
                self.fd._retag(*args)                         # 파일 태그는 명단이 확정된 뒤에(실패해도 병합은 된 것)
            except Exception as e:                            # noqa: BLE001 — 값 없이 예외 이름만
                _log.warning("[bizcard] retag failed: %s", type(e).__name__)
        self._bg_end()
        if failed and ask:
            QMessageBox.warning(self, tr("중복 검토"), tr("파일 {n}개를 옮기지 못했습니다 — 다른 프로그램이 열고 있는지 확인하세요.").format(n=failed))
        self.reload(skip=getattr(self, "_merged_ids", ()))   # 합친 명함은 '풀림' 에 넣지 않는다
        if self.merge_check:                             # 합친 결과 010 둘 이상이 새로 생김 — 목록·고른 묶음 되돌리기(261122-1)
            dlg = MergeCheckDialog(self.merge_check, self)
            self.check_dlg = dlg                         # 검사가 찾는다
            dlg.accepted.connect(lambda: self.undo_groups(dlg.picked()))
            dlg.open()                                   # 지역 루프 없이(응답성 SOT §6)

    def undo_groups(self, keepers) -> bool:
        """합친 뒤 확인 [선택한 합치기 되돌리기] — 그 묶음만: 파일 옮김을 거꾸로(메인, 앱 이름 바꾸기 한 길), DB 는 백업 행으로(배경)."""
        if self.working or not keepers or not (self.log_path.exists() and self.bak.exists()):
            return False
        try:
            log_ = self.jr.read()
        except (OSError, ValueError):
            return False
        groups = log_.get("groups") or {}
        ids, mine = [], set()
        for k in keepers:
            g = groups.pop(str(k), None)
            if not g:
                continue
            ids += g.get("ids") or []
            mine |= {tuple(x) for x in g.get("moves") or []}
        if not ids:
            return False
        moves = [x for x in log_["moves"] if x in mine]       # 옮긴 차례 그대로 — 묶음을 고른 차례가 아니라
        dbp, bak = self.fd._store().path, self.bak

        def restore():                                        # 백업 행 → 명함 DB — 배경, 자기 연결로
            from viewer.bizcard.store import BizcardStore
            s2 = BizcardStore(dbp)
            try:
                P.restore_merge(s2, bak, ids)
            finally:
                s2.close()

        def files(_r):                                        # 명단이 돌아온 뒤에 파일(261211-234) — 명단을 못 되돌리면 파일도 그대로
            left = self._put_back(moves)
            log2 = self.jr.read()                             # 제자리로 돌린 것이 빠진 기록
            old = [tuple(x) for x in log2.get("stuck") or []]     # 앞서 묶음을 되돌릴 때 못 돌린 것 — 덮어쓰면 다음 병합이 휴지통으로(261211-252)
            log2["groups"] = groups
            log2["stuck"] = list(dict.fromkeys(old + [tuple(x) for x in left]))   # 못 돌린 사진은 살아 있는 명단의 것 — 다음 병합이 휴지통으로 보내지 않게(261211-247)
            self.jr.update(log2)
            self._bg_end()
            self._warn_left(left, part=True)
            self.reload()
        self._bg(restore, files)
        return True

    def _merged_away(self) -> list:
        """끝난 병합이 '병합 보관' 에 둔, **이제 어느 명단의 것도 아닌** 사진들 — 다음 병합이 비울 것이고, 보관에 남은 명단의 것도 아니다.
        명단이 살아 있으면 뺀다: 보관 자리를 가리킴(261211-235) · 제자리를 가리키는데 거기 없음 · 묶음만 되돌렸는데 못 돌린 사진(`stuck`) ·
        뺀 명단이 DB 에 그대로인 묶음(261211-247)."""
        from viewer.bizcard import movelog
        if not self.log_path.exists() or self.stopped():
            return []
        log_, nk = self.jr.read(), lambda p: os.path.normcase(os.path.abspath(p))
        con = self.fd._store().con
        live = {r[0] for r in con.execute("SELECT front FROM cards UNION SELECT back FROM cards UNION SELECT src_key FROM cards")}
        ids = {r[0] for r in con.execute("SELECT id FROM cards")}
        moves = log_.get("moves") or []
        keep = {nk(b) for _a, b in log_.get("stuck") or []}
        keep |= {nk(real) for home, real in movelog.left(moves) if nk(home) in live and not os.path.exists(home)}
        for k, g in (log_.get("groups") or {}).items():
            if any(i in ids for i in g.get("ids") or [] if str(i) != k):
                keep |= {nk(b) for _a, b in g.get("moves") or []}
        return [b for _a, b in moves if Path(b).parent.name == P.HOLD_DIR and os.path.exists(b) and nk(b) not in live and nk(b) not in keep]

    def _drop_old_hold(self):
        """앞 합치기의 '병합 보관' 파일은 휴지통으로, 앞 백업·기록은 지운다(되돌리기는 하나만). 멈춘 일의 것은 건드리지 않는다."""
        if self.stopped():
            return
        if self.jr.newer():
            return
        if self.log_path.exists():
            stuck = [tuple(x) for x in self.jr.read().get("stuck") or []]
            if stuck:                                         # 묶음만 되돌릴 때 못 돌린 사진 — 이제 되면 제자리로
                from viewer.bizcard import movelog
                stuck = movelog.left(self._put_back(stuck))
                if stuck:
                    self._warn_held(stuck)
            held = self._merged_away()
            if held:
                from viewer.widgets.bizcard_import_dialog import ask_trash, trash_paths
                if ask_trash(self, tr("중복 검토"), tr("앞서 합칠 때 '병합 보관' 폴더로 옮긴 사진 {n}개를 휴지통으로 보냅니다.").format(n=len(held)), held, ask=False,
                             keep=tr("그대로 두면 사진이 '병합 보관' 폴더에 남습니다.")):      # 261211-233
                    trash_paths(self, self.fd._mw, held)
        self._log_clear()

    def _warn_left(self, left, part=False):
        """part = 고른 묶음만 되돌림 — 이때 [병합 되돌리기] 는 다른 묶음까지 모두 되돌리므로 권하지 않는다(261211-247)."""
        from viewer.bizcard import movelog
        left = movelog.left(left)
        if left:
            text = (tr("명단은 되돌렸는데 사진 {n}개를 제자리로 돌리지 못했습니다 — 다른 프로그램이 열고 있으면 닫으세요. 다음에 병합할 때 다시 제자리로 돌립니다. 지금 있는 곳:\n{where}") if part else
                    tr("명단은 되돌렸는데 사진 {n}개를 제자리로 돌리지 못했습니다 — 다른 프로그램이 열고 있으면 닫고 [병합 되돌리기] 를 누르세요. 지금 있는 곳:\n{where}"))
            QMessageBox.warning(self, tr("중복 검토"), text.format(n=len(left), where=self._where(left)))

    def undo(self, ask: bool = True) -> bool:
        if self.working or not self.can_undo() or self._newer_log(self.jr):
            return False
        from viewer.bizcard import movelog
        log_ = self.jr.read()
        moves = log_.get("moves") or []
        made = [x for x in (log_.get("made") or []) if os.path.exists(x)]
        stopped = self.stopped()                          # 파일만 옮기고 멈춘 일 — 명단은 그대로라 파일만 돌린다(261211-234)
        from viewer.widgets.bizcard_import_dialog import ask_trash, trash_paths
        if stopped:
            text = tr("앞서 하던 병합(또는 다중 명함 나누기)이 끝나지 않고 멈췄습니다 — 옮긴 사진 {n}개를 제자리로 돌립니다. 명단은 바뀌지 않았습니다.").format(
                n=len(movelog.left(moves)))
        else:
            text = tr("마지막 병합을 되돌립니다 — 옮긴 파일을 제자리로, 명함 DB 를 병합 전으로.")
        if not ask_trash(self, tr("중복 검토"), text, made, ask=ask):      # 나눈 그림이 iCloud 사진이면 경고 — 취소면 되돌리지 않는다(261211-233)
            return False
        dbp, bak = self.fd._store().path, self.bak

        def files(_r):                                        # 명단이 돌아온 뒤에 파일 — 거꾸로면 DB 가 실패했을 때 파일만 돌아갔다
            left = self._put_back(moves)
            if made and not left:                             # 다중 명함 나누기(§5.26)로 만든 그림은 휴지통으로(원본이 돌아온 뒤)
                trash_paths(self, self.fd._mw, made)
            if not left:
                self._log_clear()                             # 남은 것이 있으면 기록을 남겨 다시 누를 수 있게
            self._bg_end()
            self._warn_left(left)
            self.reload()
        self._bg((lambda: None) if stopped else (lambda: dbutil.copy_db(bak, dbp)), files)   # 백업 → 명함 DB — 배경(응답성 SOT)
        return True                                       # 끝은 배경 복사 뒤 — 그동안 `working`

    def _bg(self, fn, then):
        """배경 스레드에서 fn, 끝나면 메인에서 then(결과) — 신호로 잇고 지역 루프로 기다리지 않는다(응답성 SOT §6 금지 목록).
        그동안 `working` 이고 창은 꺼져 있으며 닫히지 않는다. then 이 `_bg_end` 를 부른다. 실패하면 알리고 창을 켠다."""
        from viewer.workers import run_in_thread
        self.working, self._bg_then = True, then
        self.setEnabled(False)
        w = _FnWorker(fn)
        w.done.connect(self._bg_done)
        keep = getattr(self.fd._mw, "_thread_keep", None) if self.fd._mw is not None else None
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)

    def _bg_done(self, r, err):
        then, self._bg_then = self._bg_then, None
        if err is not None:
            if self._moving is not None:                      # 파일을 옮긴 뒤의 DB 쓰기 — 제자리로(261211-234)
                self._moves_failed(err)
                return
            self._bg_end()
            QMessageBox.warning(self, tr("중복 검토"), tr("명함 DB 를 쓰지 못했습니다({err}).").format(err=type(err).__name__))
            self.reload()
            return
        if then is not None:
            try:
                then(r)
            except Exception as e:              # noqa: BLE001 — 뒤이은 일(파일 옮기기 등)이 실패해도 창이 꺼진 채 남지 않게
                if self._moving is not None:
                    self._moves_failed(e)
                    return
                self._bg_end()
                QMessageBox.warning(self, tr("중복 검토"), tr("명함 DB 를 쓰지 못했습니다({err}).").format(err=type(e).__name__))
                self.reload()

    def _bg_end(self):
        self.working = False
        self.setEnabled(True)
        self.workDone.emit()

    def reject(self):
        if self.working:                                  # 배경 DB 일이 끝나기 전엔 닫지 않는다(Esc 포함)
            return
        super().reject()

    def closeEvent(self, e):
        if self.working:
            e.ignore()
            return
        super().closeEvent(e)
