"""새 명함 중복 창 — 명함 OCR 관리에서 아직 [적용] 하지 않은 줄끼리(명함 SOT §5.10 '새 명함끼리 중복', 261129-23).

묶기·차례·합친 값은 `people.new_dupe_groups`·`people.merge_plan`(Qt 없음, 중복 검토와 같은 규칙), 이 창은 묶음마다 할 일·대표·그림 쓰임을
고르게만 하고, [확인 표에 반영] 이면 부른 명함 OCR 관리 창이 표에 반영한다(`dupe_merge`·`dupe_delete`). 명함 DB 는 건드리지 않는다.
★ 명함 글·경로는 로그·예외 메시지에 싣지 않는다(명함 SOT §2.1).
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem,
                             QComboBox, QMenu, QMessageBox, QSizePolicy)

from viewer.i18n import tr, tr_noop
from viewer.bizcard import people as P
from viewer.widgets.bizcard_dupe_dialog import WHY_LABEL, SHOW, _val, _phone

ROLE = Qt.ItemDataRole.UserRole
ACTIONS = (("merge", tr_noop("합치기")), ("delete", tr_noop("한 장만 남기고 지우기")), ("keep", tr_noop("따로 둠")))
USES = (("back", tr_noop("뒷면으로")), ("photo", tr_noop("인물 사진으로")), ("drop", tr_noop("버림(휴지통)")))


def default_uses(rep: dict, others: list) -> dict:
    """대표가 아닌 명함의 그림 쓰임 처음 값(사용자 결정 '기본 자동, 바꿀 수 있게') — 대표가 PDF 아닌 그림 명함이고 뒷면이 없으며
    같은 면을 두 번 찍은 것(이름이 같고 휴대폰이나 메일이 같음)이 아니면 첫 하나만 뒷면, 그 밖은 버림."""
    out, free = {}, bool(rep.get("img")) and not rep.get("has_back")
    for c in others:
        same_face = (P._nname(c.get("name")) and P._nname(c.get("name")) == P._nname(rep.get("name"))
                     and (set(P._mobile_keys(c)) & set(P._mobile_keys(rep))
                          or {str(e).lower() for e in c.get("emails") or []} & {str(e).lower() for e in rep.get("emails") or []}))
        if free and c.get("img") and not same_face:
            out[c["id"]] = "back"
            free = False
        else:
            out[c["id"]] = "drop"
    return out


def allowed_uses(rep: dict, c: dict) -> list:
    """고를 수 있는 쓰임 — PDF 명함은 버림만, 뒷면은 대표가 PDF 아닌 그림이고 뒷면이 없을 때만."""
    if not c.get("img"):
        return ["drop"]
    return (["back"] if rep.get("img") and not rep.get("has_back") else []) + ["photo", "drop"]


class NewDupeDialog(QDialog):
    """groups = `people.new_dupe_groups` 결과(명함 dict 에 id·img·has_back). 창을 닫으면 부른 쪽이 `choices()` 를 본다."""

    def __init__(self, groups, parent=None, preview=None):
        super().__init__(parent)
        self.setWindowTitle(tr("새 명함 중복"))
        self.resize(1000, 600)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)
        self.groups = groups
        self._preview = preview                       # 명함 id → QPixmap(부른 창의 미리보기와 같은 길) — 없으면 그림 칸 숨김
        self.rep = {gi: g["cards"][0]["id"] for gi, g in enumerate(groups)}
        self.act = {gi: ("merge" if g.get("sure") else "keep") for gi, g in enumerate(groups)}
        self.uses = {}
        for gi in range(len(groups)):
            self._reset_uses(gi)
        self.done_choices = None
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("새로 읽은 명함 가운데 같은 사람으로 보이는 묶음입니다 — 묶음마다 할 일을 고르고 [확인 표에 반영] 한 뒤, "
                              "확인 표에서 고쳐 [적용] 하세요.")))
        split = QSplitter(Qt.Orientation.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("이름"), tr("회사"), tr("전화"), tr("메일"), tr("이유"), tr("할 일·그림")])
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.currentItemChanged.connect(lambda cur, _p: self._show(cur))
        split.addWidget(self.tree)
        right = QSplitter(Qt.Orientation.Vertical)
        self.after = QTreeWidget()
        self.after.setHeaderLabels([tr("칸"), tr("합친 값")])
        right.addWidget(self.after)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.pic.setMinimumHeight(120)
        self.pic.setVisible(preview is not None)
        right.addWidget(self.pic)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        v.addWidget(split, 1)
        bot = QHBoxLayout()
        self.lbl = QLabel()
        bot.addWidget(self.lbl, 1)
        self.btn_ok = QPushButton(tr("확인 표에 반영"))
        self.btn_ok.setToolTip(tr("합치기는 대표 줄에 칸을 합치고 나머지 줄을 표에서 뺍니다(원본은 [적용] 뒤 휴지통) — 지우기는 나머지 줄의 원본을 휴지통으로"))
        self.btn_ok.clicked.connect(lambda _c=False: self.confirm())
        b_close = QPushButton(tr("닫기"))
        b_close.setToolTip(tr("아무것도 바꾸지 않고 닫습니다 — 위 줄 [중복 검사] 로 다시 볼 수 있습니다"))
        b_close.clicked.connect(lambda _c=False: self.reject())
        bot.addWidget(self.btn_ok)
        bot.addWidget(b_close)
        v.addLayout(bot)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
            b.setDefault(False)
        self.fill()

    # ── 상태 ──
    def _card(self, gi, cid) -> dict:
        return next(c for c in self.groups[gi]["cards"] if c["id"] == cid)

    def others(self, gi) -> list:
        return [c for c in self.groups[gi]["cards"] if c["id"] != self.rep[gi]]

    def _reset_uses(self, gi):
        rep = self._card(gi, self.rep[gi])
        self.uses[gi] = default_uses(rep, self.others(gi))

    def plan(self, gi):
        cards = [self._card(gi, self.rep[gi])] + self.others(gi)
        return P.merge_plan([dict(c, front="", tags=[], memo=c.get("memo") or "") for c in cards])

    def set_rep(self, gi, cid):
        self.rep[gi] = cid
        self._reset_uses(gi)
        self.fill()

    def set_action(self, gi, key):
        self.act[gi] = key
        self.fill_after()

    def set_use(self, gi, cid, key):
        rep = self._card(gi, self.rep[gi])
        if key not in allowed_uses(rep, self._card(gi, cid)):
            return
        if key == "back":                                  # 뒷면은 한 장만 — 앞서 뒷면이던 것은 버림으로
            for k, u in self.uses[gi].items():
                if u == "back" and k != cid:
                    self.uses[gi][k] = "drop"
        self.uses[gi][cid] = key
        self.fill()

    def choices(self) -> list:
        """[{action, rep, others: [id], uses: {id: 쓰임}, plan}] — 따로 둠도 넣는다(부른 쪽이 다시 띄우지 않게 기억)."""
        out = []
        for gi in range(len(self.groups)):
            out.append({"action": self.act[gi], "rep": self.rep[gi], "others": [c["id"] for c in self.others(gi)],
                        "uses": dict(self.uses[gi]), "plan": self.plan(gi) if self.act[gi] == "merge" else None})
        return out

    # ── 화면 ──
    def fill(self):
        cur = self.tree.currentItem()
        keep = cur.data(0, ROLE) if cur is not None else None
        self.tree.clear()
        for gi, g in enumerate(self.groups):
            rep = self._card(gi, self.rep[gi])
            top = QTreeWidgetItem([rep.get("name") or tr("(이름 없음)"), rep.get("company") or "", _phone(rep),
                                   ", ".join(rep.get("emails") or []), tr("대표"), ""])
            top.setData(0, ROLE, (gi, rep["id"]))
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            cb = QComboBox()
            for k, lab in ACTIONS:
                cb.addItem(tr(lab), k)
            cb.setCurrentIndex([k for k, _l in ACTIONS].index(self.act[gi]))
            cb.currentIndexChanged.connect(lambda _i, gi=gi, cb=cb: self.set_action(gi, cb.currentData()))
            self.tree.setItemWidget(top, 5, cb)
            for c in self.others(gi):
                it = QTreeWidgetItem([c.get("name") or tr("(이름 없음)"), c.get("company") or "", _phone(c),
                                      ", ".join(c.get("emails") or []), tr(WHY_LABEL[g["why"][c["id"]]]), ""])
                it.setData(0, ROLE, (gi, c["id"]))
                top.addChild(it)
                cu = QComboBox()
                ok = allowed_uses(rep, c)
                for k, lab in USES:
                    if k in ok:
                        cu.addItem(tr(lab), k)
                u = self.uses[gi].get(c["id"], "drop")
                cu.setCurrentIndex(ok.index(u) if u in ok else len(ok) - 1)
                cu.setToolTip(tr("합칠 때 이 명함 그림을 어디에 쓸지 — 대표 명함의 뒷면·인물 사진, 아니면 휴지통"))
                cu.currentIndexChanged.connect(lambda _i, gi=gi, cid=c["id"], cu=cu: self.set_use(gi, cid, cu.currentData()))
                self.tree.setItemWidget(it, 5, cu)
            top.setExpanded(True)
        for i in range(self.tree.columnCount() - 1):
            self.tree.resizeColumnToContents(i)
        if keep is not None:
            for it in self.items():
                if it.data(0, ROLE) == keep:
                    self.tree.setCurrentItem(it)
                    break
        self.fill_after()

    def items(self) -> list:
        out = []
        for i in range(self.tree.topLevelItemCount()):
            t = self.tree.topLevelItem(i)
            out.append(t)
            out += [t.child(j) for j in range(t.childCount())]
        return out

    def fill_after(self):
        self.after.clear()
        n = {"merge": 0, "delete": 0, "keep": 0}
        for gi, g in enumerate(self.groups):
            n[self.act[gi]] += 1
            rep = self._card(gi, self.rep[gi])
            top = QTreeWidgetItem([rep.get("name") or tr("(이름 없음)"), dict((k, tr(l)) for k, l in ACTIONS)[self.act[gi]]])
            self.after.addTopLevelItem(top)
            if self.act[gi] != "merge":
                continue
            p = self.plan(gi)
            n10 = len(P.plan_010(p))
            if n10 >= 2:                                   # 010 경고(명함찾기 SOT §5.24.8) — 다른 사람이 섞였을 수 있음
                top.setText(0, tr("{name} — 010 {n}개").format(name=p["fields"]["name"], n=n10))
                top.setToolTip(0, tr("합치면 010 번호가 {n}개 — 다른 사람이 섞이지 않았는지 확인하세요").format(n=n10))
                f0 = top.font(0)
                f0.setBold(True)
                top.setFont(0, f0)
            for k, label in SHOW:
                if k == "memo":
                    continue
                val = _val(p["fields"], k)
                it = QTreeWidgetItem([tr(label), val])
                if val != _val(rep, k):
                    f = it.font(1)
                    f.setBold(True)
                    it.setFont(1, f)
                top.addChild(it)
            top.setExpanded(True)
        self.after.resizeColumnToContents(0)
        self.lbl.setText(tr("묶음 {g}개 · 합치기 {m} · 지우기 {d} · 따로 둠 {k}").format(g=len(self.groups), m=n["merge"], d=n["delete"], k=n["keep"]))

    def _show(self, cur):
        if cur is None or self._preview is None:
            return
        gi, cid = cur.data(0, ROLE)
        pm = self._preview(cid)
        if pm is None or pm.isNull():
            self.pic.clear()
            return
        sz = self.pic.contentsRect().size()
        self.pic.setPixmap(pm.scaled(max(80, sz.width() - 4), max(60, sz.height() - 4), Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None or it.parent() is None:
            return
        gi, cid = it.data(0, ROLE)
        m = QMenu(self)
        m.addAction(tr("대표로"), lambda: self.set_rep(gi, cid))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ── 반영 ──
    def confirm(self, ask: bool = True) -> bool:
        d = sum(len(self.others(gi)) for gi in range(len(self.groups)) if self.act[gi] == "delete")
        if d and ask and QMessageBox.question(
                self, tr("새 명함 중복"),
                tr("명함 {n}장의 원본 그림·PDF 를 휴지통으로 보냅니다(대표만 남김). 변경 기록에 남아 칸 값은 되살릴 수 있습니다.").format(n=d)) \
                != QMessageBox.StandardButton.Yes:
            return False
        self.done_choices = self.choices()
        self.accept()
        return True
