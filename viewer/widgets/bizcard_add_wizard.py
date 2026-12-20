# -*- coding: utf-8 -*-
"""새 명함 추가 — 단계 창 (명함 SOT §5.36, D36, 261207-30 · 모양은 디자인 SOT §2.28).

왼쪽 단계 목록(지금 단계 = 둥근 모서리 강조), 오른쪽 그 단계 화면. 화면은 지금 쓰는 창을 오른쪽 칸 안에 넣어 그대로 쓴다 —
2 이미지 분석 = `MultiSplitDialog(embedded)`, 3-2 내용 확인 = `BizcardImportDialog(embedded)`, 4 중복 검사 = `BizcardDupeDialog(focus)`.
주인은 명함찾기 창(`find_dlg.open_add_wizard`). 파일·분석·자르기·적용·중복 계산은 배경(응답성 SOT).
★ 명함 글·경로는 로그·예외 메시지에 싣지 않는다(명함 SOT §2.1).
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

from PyQt6.QtCore import Qt, QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QImage, QPixmap
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                             QStackedWidget, QWidget, QMessageBox, QFileDialog, QProgressBar, QTableWidget,
                             QTableWidgetItem, QAbstractItemView, QHeaderView, QMenu, QListView, QSizePolicy)
from PyQt6.QtCore import QSize

from viewer.i18n import tr
from viewer.modal_util import run_menu

ROLE = Qt.ItemDataRole.UserRole
_KEEP = []

# 단계 화면(쪽 번호) — 왼쪽 목록 줄과 다르다(‘새 명함 만들기’ 는 머리 줄)
P_INPUT, P_ANALYZE, P_TRIM, P_OCR, P_DUPE, P_LIST = range(6)
ROW_OF = {P_INPUT: 0, P_ANALYZE: 1, P_TRIM: 3, P_OCR: 4, P_DUPE: 5, P_LIST: 6}
THUMB = 150                  # 3-1 썸네일 긴 변
PREVIEW = 1100               # 2단계 미리 보기 긴 변(`MultiWorker.PREVIEW` 와 같게)


def _steps():
    """(왼쪽 글, 쪽 번호 또는 None(머리 줄), 들여 쓰기)."""
    return [(tr("입력"), P_INPUT, False), (tr("이미지 분석"), P_ANALYZE, False), (tr("새 명함 만들기"), None, False),
            (tr("명함 다듬기"), P_TRIM, True), (tr("내용 확인"), P_OCR, True), (tr("중복 검사"), P_DUPE, False),
            (tr("새 명함 목록"), P_LIST, False)]


def _help(page) -> str:
    return {P_INPUT: tr("명함을 직접 입력하거나, 명함 사진·PDF 파일이나 폴더를 고릅니다 — 원본은 그대로 두고 명함 폴더에 복사합니다."),
            P_ANALYZE: tr("사진마다 명함을 찾았습니다 — 테두리를 고치고(모서리 끌기·Delete 로 빼기·빈 곳 끌어 새로), 명함이 아닌 사진은 체크를 끕니다."),
            P_TRIM: tr("자른 명함을 한 장씩 봅니다 — 돌리기·모서리 고치기·뒷면 짝짓기·삭제."),
            P_OCR: tr("읽은 내용을 표에서 고칩니다 — 오른쪽에 그 명함이 보입니다. [다음] 이면 명함으로 넣습니다."),
            P_DUPE: tr("이번 명함과 같은 사람으로 보이는 명함(기존 명단·이번 명함끼리)을 합칩니다."),
            P_LIST: tr("이번에 넣은 명함입니다 — [메모 추가] 로 만난 일시·내용을 넣습니다(고른 것이 없으면 전체).")}[page]


class FnWorker(QObject):
    """함수 하나를 배경에서 — done(결과 또는 예외 종류 글). 파일 돌리기·자르기·되돌리기·썸네일."""
    done = pyqtSignal(object)
    finished = pyqtSignal()

    def __init__(self, fn):
        super().__init__()
        self._fn = fn
        self.done_event = threading.Event()

    def run(self):
        try:
            try:
                out = self._fn()
            except Exception as e:             # 경로·명함 값은 싣지 않는다
                out = type(e).__name__
            self.done.emit(out)
        finally:
            self.done_event.set()
            self.finished.emit()


class AnalyzeWorker(QObject):
    """2단계 — 사진마다 명함 꼴(`multisplit.detect_file`)·갈래(`addfiles.classify`, 돌려 읽기 포함). found(경로, 모서리들, 미리 보기, 갈래)."""
    found = pyqtSignal(str, list, object, str)
    progressed = pyqtSignal(int, int)
    finishedAll = pyqtSignal(bool)
    finished = pyqtSignal()

    def __init__(self, paths, ocr=None):
        super().__init__()
        self._paths, self._ocr = list(paths), ocr
        self._stop = False
        self.done_event = threading.Event()

    def request_cancel(self):
        self._stop = True

    def run(self):
        import time as _t
        from viewer.bizcard import multisplit as M
        from viewer.bizcard import addfiles as AF
        try:
            n = len(self._paths)
            for i, p in enumerate(self._paths):
                if self._stop:
                    self.finishedAll.emit(False)
                    return
                try:
                    quads, full, pv = M.detect_file(p, PREVIEW)
                except Exception:
                    quads, full, pv = [], None, None
                try:
                    kind = AF.classify(p, self._ocr)[0]
                except Exception:
                    kind = AF.PHOTO
                if pv is not None:
                    self.found.emit(p, [[list(map(float, c)) for c in q] for q in quads],
                                    {"size": full, "rgb": pv.tobytes(), "pv": pv.size}, kind)
                self.progressed.emit(i + 1, n)
                _t.sleep(0.001)                       # 응답성 SOT §4 ④
            self.finishedAll.emit(True)
        finally:
            self.done_event.set()
            self.finished.emit()


def _qimage(path, side) -> QImage:
    """그림 → 긴 변 side 의 QImage(배경에서 — QImage 는 스레드에 안전). 보이는 방향대로."""
    from viewer.bizcard import multisplit as M
    im = M.open_image(path).convert("RGB")
    im.thumbnail((side, side))
    return QImage(im.tobytes(), im.size[0], im.size[1], 3 * im.size[0], QImage.Format.Format_RGB888).copy()


def _retry(fn, *a):
    """파일 쓰기·이름 바꾸기 — 썸네일·미리 보기가 잠깐 잡고 있으면(Windows 공유 위반) 다시(최대 3초)."""
    import time as _t
    for k in range(30):
        try:
            return fn(*a)
        except PermissionError:
            if k == 29:
                raise
            _t.sleep(0.1)


def _rotate_file(path, ang):
    from viewer.bizcard import multisplit as M
    from viewer.bizcard.apply import _save_jpeg
    im = M.open_image(path)
    _retry(_save_jpeg, im.rotate(ang, expand=True), Path(path))


def _recrop(orig, quad, dst):
    from viewer.bizcard import multisplit as M
    from viewer.bizcard.apply import _save_jpeg
    _retry(_save_jpeg, M.crop(M.open_image(orig), quad), Path(dst))


class CornerDialog(QDialog):
    """3-1 [모서리 고치기] — 원본 사진 위 테두리 하나의 네 모서리를 끈다(`BoxView` 그대로)."""

    def __init__(self, pv, quad, parent=None):
        super().__init__(parent)
        from viewer.widgets.bizcard_multi_dialog import BoxView
        self.setWindowTitle(tr("모서리 고치기"))
        self.resize(900, 680)
        v = QVBoxLayout(self)
        self.view = BoxView()
        img = QImage(pv["rgb"], pv["pv"][0], pv["pv"][1], 3 * pv["pv"][0], QImage.Format.Format_RGB888).copy()
        self.view.set_photo(img, pv["size"], [quad])
        self.view.sel = 0
        v.addWidget(self.view, 1)
        hint = QLabel(tr("네 모서리나 변 가운데를 끌어 명함 테두리에 맞춥니다."))
        hint.setWordWrap(True)
        v.addWidget(hint)
        row = QHBoxLayout()
        row.addStretch(1)
        b_ok, b_no = QPushButton(tr("다시 자르기")), QPushButton(tr("취소"))
        b_ok.clicked.connect(lambda _c=False: self.accept())
        b_no.clicked.connect(lambda _c=False: self.reject())
        for b in (b_ok, b_no):
            b.setAutoDefault(False)
            row.addWidget(b)
        v.addLayout(row)

    def quad(self):
        q = self.view.quads
        return [list(map(float, c)) for c in q[0]] if q else None


class CardAddWizard(QDialog):
    """새 명함 추가(명함 SOT §5.36). fd = 명함찾기 창(명함 DB·명함 폴더·이름 바꾸기·태그·중복 검토)."""
    ANALYZE_OCR = None          # 2단계 갈래 판정 OCR — 검사가 바꿔 끼운다(없으면 이 PC 의 OCR)

    def __init__(self, fd):
        super().__init__(fd)
        self.fd = fd
        self._mw = getattr(fd, "_mw", None)
        self._db = fd._db or str(fd._store().path)
        self._folder = fd._bizcard_folder() or ""
        self.setWindowTitle(tr("새 명함 추가"))
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.resize(1280, 800)
        # 상태
        self.files = []              # 1단계 — 명함 폴더에 복사한 것(차례)
        self.sig_of = {}             # 복사본 경로 → 들인 지문 — [적용] 때 등록된 원천의 것만 적는다(261207-39, D39)
        self.manual_ids = []         # [직접 입력] 으로 저장한 명함 id
        self.analysis = {}           # 경로 → {"quads", "pv", "kind"}
        self.checks = {}             # 경로 → 넣을지(2단계 체크)
        self.cut = {}                # 복사본 경로 → {"orig": 옮긴 원본, "quads": [...], "pieces": [...]}
        self.cards = []              # 3-1 — [{"front", "back", "src", "qi"}]
        self.applied_ids, self.final_ids = [], []
        self.applied = self.merged = False
        self.busy = False
        self.imp = self.dupe = self.multi = None
        self._workers = []
        self.page = P_INPUT

        v = QVBoxLayout(self)
        body = QHBoxLayout()
        self.steps = QListWidget()
        self.steps.setObjectName("wizard_steps")
        self.steps.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.steps.setStyleSheet("QListWidget#wizard_steps::item { padding: 6px 10px; margin: 2px 4px; border-radius: 8px; }"
                                 "QListWidget#wizard_steps::item:selected { background: palette(highlight); color: palette(highlighted-text); }")
        for text, pg, indent in _steps():
            it = QListWidgetItem(("    " if indent else "") + text)
            it.setData(ROLE, pg)
            if pg is None:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.steps.addItem(it)
        self.steps.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        wide = self.steps.fontMetrics().horizontalAdvance("    " + tr("내용 확인") + " (999/999)")   # 읽는 중 '(d/n)' 이 붙어도
        self.steps.setFixedWidth(max(self.steps.sizeHintForColumn(0), wide) + 40)
        self.steps.itemClicked.connect(self._step_clicked)
        body.addWidget(self.steps)
        right = QVBoxLayout()
        self.lbl_help = QLabel()
        self.lbl_help.setWordWrap(True)
        right.addWidget(self.lbl_help)
        self.stack = QStackedWidget()
        for build in (self._build_input, self._build_analyze, self._build_trim, self._build_ocr, self._build_dupe, self._build_list):
            self.stack.addWidget(build())
        right.addWidget(self.stack, 1)
        body.addLayout(right, 1)
        v.addLayout(body, 1)
        bot = QHBoxLayout()
        self.btn_prev = QPushButton(tr("이전"))
        self.btn_prev.clicked.connect(lambda _c=False: self.back())
        self.btn_next = QPushButton(tr("다음"))
        self.btn_next.clicked.connect(lambda _c=False: self.next())
        self.btn_close = QPushButton(tr("닫기"))
        self.btn_close.clicked.connect(lambda _c=False: self.close())
        bot.addWidget(self.btn_prev)
        bot.addStretch(1)
        bot.addWidget(self.btn_next)
        bot.addWidget(self.btn_close)
        v.addLayout(bot)
        for b in self.findChildren(QPushButton):   # 칸의 Enter 가 단계를 넘기지 않게 — 기본 단추 없음(디자인 SOT §2.28)
            b.setAutoDefault(False)
            b.setDefault(False)
        self._show(P_INPUT)

    # ── 배경 일 ──
    def _bg(self, fn, then):
        from viewer.workers import run_in_thread
        w = FnWorker(fn)
        w.done.connect(then)
        self._workers.append(w)
        keep = getattr(self._mw, "_thread_keep", None)
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)
        return w

    def _run(self, w):
        from viewer.workers import run_in_thread
        self._workers.append(w)
        keep = getattr(self._mw, "_thread_keep", None)
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)

    def _set_busy(self, on: bool):
        self.busy = bool(on)
        self._refresh_buttons()
        if not self.busy and getattr(self, "close_pending", False):   # 일 중에 닫기를 눌렀다 — 끝나면 저절로(261207-35)
            self.close_pending = False
            QTimer.singleShot(0, self.close)

    # ── 단계 목록·이동 ──
    def locked(self, page) -> str:
        """못 가는 까닭(풍선) — 없으면 ''."""
        if self.merged and page <= P_OCR:
            return tr("중복 명단을 병합한 뒤라 앞 단계로 갈 수 없습니다 — 고치기는 명함찾기에서 합니다.")
        if self.applied and page <= P_TRIM:
            return tr("이미 명함으로 넣었습니다 — 내용은 '내용 확인' 에서 고쳐 다시 넣거나 명함찾기에서 고칩니다.")
        return ""

    def _show(self, page):
        self.page = page
        self.stack.setCurrentIndex(page)
        self.lbl_help.setText("<b>%s</b> — %s" % (next(t for t, pg, _i in _steps() if pg == page), _help(page)))
        self.steps.blockSignals(True)
        for r in range(self.steps.count()):
            it = self.steps.item(r)
            pg = it.data(ROLE)
            if pg is None:                                # 머리 줄 — 지금 단계가 그 앞이면 흐림(261207-33, 디자인 SOT §2.28)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled if page >= P_TRIM else Qt.ItemFlag.NoItemFlags)
                continue
            why = self.locked(pg) if pg < page else ""
            ok = pg == page or (pg < page and not why)
            it.setFlags((Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable) if ok else Qt.ItemFlag.NoItemFlags)
            it.setToolTip(why)
        self.steps.setCurrentRow(ROW_OF[page])
        self.steps.blockSignals(False)
        self._refresh_buttons()

    def _refresh_buttons(self):
        p = self.page
        self.btn_prev.setEnabled(not self.busy and p > P_INPUT and self._prev_of(p) is not None)
        self.btn_next.setText(tr("마침") if p == P_LIST else tr("다음"))
        ok = not self.busy
        if p == P_INPUT:
            ok = ok and bool(self.files or self.manual_ids)
        reading = p == P_OCR and getattr(self, "ocr_reading", False)
        self.btn_next.setEnabled(ok and not reading)
        self.btn_next.setToolTip(tr("글자를 다 읽은 뒤에 넘어갑니다") if reading else "")
        if hasattr(self, "btn_in_files"):
            for b in (self.btn_in_files, self.btn_in_folder, self.btn_in_manual):
                b.setEnabled(not self.busy and (b is self.btn_in_manual or bool(self._folder)))

    def _prev_of(self, p):
        """[이전] 이 갈 단계 — 건너뛴 단계는 넘고, 잠긴 단계면 None."""
        order = [P_INPUT, P_ANALYZE, P_TRIM, P_OCR, P_DUPE, P_LIST]
        i = order.index(p) - 1
        while i >= 0:
            q = order[i]
            if self.locked(q):
                return None
            if q == P_ANALYZE and not self._images():
                i -= 1
                continue
            if q in (P_TRIM, P_OCR) and not (self._images() or self._pdfs()) and not self.cards:
                i -= 1
                continue
            return q
        return None

    def _step_clicked(self, it):
        pg = it.data(ROLE)
        if pg is None or pg >= self.page or self.busy or self.locked(pg):
            self.steps.setCurrentRow(ROW_OF[self.page])
            return
        self.back(pg)

    def back(self, target=None):
        """[이전]·지난 단계 누르기 — 지금 단계부터 target 까지 하나씩 되감는다(뒤 단계는 고친 것으로 다시 밟는다, §5.36)."""
        if self.busy:
            return False
        target = self._prev_of(self.page) if target is None else target
        if target is None or self.locked(target):
            return False
        if self.page >= P_TRIM > target and self.cut:      # 자른 조각을 지우는 되감기 — iCloud 사진이면 먼저 묻고, 취소면 그 자리(261211-233)
            from viewer.widgets.bizcard_import_dialog import ask_trash
            pieces = [p for p in self._piece_files() if os.path.exists(p)]
            if not ask_trash(self, tr("새 명함 추가"), tr("앞 단계로 돌아가면 자른 명함 사진 {n}개를 지우고 원본을 제자리로 돌립니다.").format(n=len(pieces)),
                             pieces, ask=False):
                self.steps.setCurrentRow(ROW_OF[self.page])
                return False
        self._unwind(target)
        return True

    def _unwind(self, target):
        if self.page >= P_DUPE > target:              # 중복 화면은 들어갈 때마다 새로
            self._drop_dupe()
        if self.page >= P_OCR > target:               # 표를 닫는다(읽은 것은 캐시)
            self._drop_ocr()
        if self.page >= P_TRIM > target and self.cut:  # 자른 조각을 지우고 원본을 제자리로(테두리·체크는 기억)
            self._set_busy(True)
            pieces = self._piece_files()               # 메인에서 모은다(배경은 목록만 받음)
            back = [(p, c["orig"]) for p, c in self.cut.items() if c.get("orig")]

            def undo():                                # 원본을 먼저 제자리로, 조각은 썸네일이 잠깐 잡고 있으면 다시(Windows 공유 위반)
                import time as _t
                bad = 0
                for p, orig in back:
                    if os.path.exists(orig) and not os.path.exists(p):
                        os.replace(orig, p)
                for x in pieces:
                    for _k in range(30):
                        try:
                            if os.path.exists(x):
                                os.remove(x)
                            break
                        except PermissionError:
                            _t.sleep(0.1)
                    else:
                        bad += 1
                return bad
            self._bg(undo, lambda r: (setattr(self, "last_undo", r), self._unwound(target)))
            return
        self._unwound(target)

    def _piece_files(self) -> list:
        """자른 조각 — 자를 때 나온 것 + 다듬기에서 이름이 바뀐 앞·뒷면(짝·짝 풀기)."""
        out = [f for c in self.cut.values() for f in c["pieces"]]
        out += [x for c in self.cards for x in (c.get("front"), c.get("back")) if x]
        return list(dict.fromkeys(out))

    def _unwound(self, target):
        if self.page >= P_TRIM > target:
            self.cut, self.cards = {}, []
            self.lst_cards.clear()
        self._set_busy(False)
        if target == P_ANALYZE:
            self._fill_analyze()
        self._show(target)

    def next(self):
        if self.busy:
            return False
        p = self.page
        if p == P_INPUT:
            return self._enter_after_input()
        if p == P_ANALYZE:
            return self._cut()
        if p == P_TRIM:
            return self._enter_ocr()
        if p == P_OCR:
            return self._apply()
        if p == P_DUPE:
            return self._leave_dupe()
        if p == P_LIST:
            self.accept()
            return True
        return False

    # ── 1 입력 ──
    def _build_input(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        self.btn_in_manual = QPushButton(tr("직접 입력"))
        self.btn_in_manual.setToolTip(tr("명함 칸을 손으로 넣습니다 — 명함 그림·인물 사진도 함께"))
        self.btn_in_manual.clicked.connect(lambda _c=False: self.manual())
        self.btn_in_files = QPushButton(tr("사진·PDF 파일 고르기"))
        self.btn_in_files.clicked.connect(lambda _c=False: self.pick_read())
        self.btn_in_folder = QPushButton(tr("폴더째 입력"))
        self.btn_in_folder.clicked.connect(lambda _c=False: self.pick_read_folder())
        for b in (self.btn_in_manual, self.btn_in_files, self.btn_in_folder):
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.lst_in = QListWidget()
        self.lst_in.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lst_in.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.lst_in.customContextMenuRequested.connect(self._in_menu)
        from PyQt6.QtGui import QShortcut, QKeySequence
        sc = QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self.lst_in, activated=self.remove_selected)
        sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        v.addWidget(self.lst_in, 1)
        self.lbl_in = QLabel()
        v.addWidget(self.lbl_in)
        return w

    def _fill_input(self):
        self.lst_in.clear()
        for cid in self.manual_ids:
            c = self._card(cid)
            it = QListWidgetItem(tr("직접 입력: {name}").format(name=(c or {}).get("name") or ""))
            it.setData(ROLE, ("manual", cid))
            self.lst_in.addItem(it)
        for p in self.files:
            it = QListWidgetItem(os.path.basename(p))
            it.setData(ROLE, ("file", p))
            it.setToolTip(p)
            self.lst_in.addItem(it)
        self.lbl_in.setText(tr("사진·PDF {n}개 · 직접 입력 {m}명").format(n=len(self.files), m=len(self.manual_ids)))
        self._refresh_buttons()

    def _card(self, cid):
        from viewer.bizcard import people as P
        try:
            return P.card_by_id(self.fd._store(), cid)
        except Exception:
            return None

    def _in_menu(self, pos):
        m = QMenu(self)
        files = [d[1] for d in (it.data(ROLE) for it in self.lst_in.selectedItems()) if d and d[0] == "file"]
        a = m.addAction(tr("빼기"), self.remove_selected)
        a.setEnabled(bool(files) and self.page == P_INPUT)
        self._in_menu_obj = m                              # 검사용
        run_menu(m, self.lst_in.viewport().mapToGlobal(pos))

    def remove_selected(self) -> int:
        """1단계 목록에서 빼기 — 그 복사본은 휴지통(원본은 그대로). 직접 입력은 빼지 않는다(이미 저장됨 — 명함찾기에서 지움)."""
        if self.busy or self.page != P_INPUT:
            return 0
        files = [d[1] for d in (it.data(ROLE) for it in self.lst_in.selectedItems()) if d and d[0] == "file"]
        if not files:
            return 0
        from viewer.widgets.bizcard_import_dialog import ask_trash, trash_paths
        if not ask_trash(self, tr("새 명함 추가"), tr("고른 사진 {n}개를 휴지통으로 보냅니다.").format(n=len(files)), files, ask=False):
            return 0
        failed = trash_paths(self, self._mw, files)
        gone = [p for p in files if p not in failed]
        self.files = [p for p in self.files if p not in gone]
        for p in gone:
            self.analysis.pop(p, None)
            self.checks.pop(p, None)
        self._fill_input()
        return len(gone)

    def manual(self):
        if self.busy:
            return None
        return self.fd.new_card(wizard=self)

    def manual_saved(self, dlg):
        """[직접 입력] 저장 뒤(새 명단 입력 창이 닫힘) — 이번 명함에 넣고 정리본 파일 태그(명함찾기 `after_new_card` 와 같게)."""
        nid = int(getattr(dlg, "new_id", 0) or 0)
        if not nid:
            return
        from viewer.bizcard import vcard as V
        c = self._card(nid)
        if c and not V.is_contact(c):
            self.fd._retag([x for x in (c["front"], c.get("back") or "") if x and os.path.exists(x)], set(), c.get("tags") or [])
        if nid not in self.manual_ids:
            self.manual_ids.append(nid)
        self._fill_input()

    def pick_read(self, files=None):
        from viewer.widgets import bizcard_new_dialog as ND
        if files is None:
            flt = tr("명함 사진·PDF") + " (%s)" % " ".join("*" + e for e in ND.READ_EXTS)
            files, _ = QFileDialog.getOpenFileNames(self, tr("사진·PDF 파일 고르기"), ND.read_start_dir(self._db), flt)
        if files:
            ND.remember_dir(self._db, os.path.dirname(files[0]))
        return self.copy_in(files)

    def pick_read_folder(self, folder: str = "", sub=None):
        """폴더째 — 훑기는 배경에서 한 번(`FolderFilesWorker`), 하위 폴더에도 있으면 그때마다 묻는다(sub 를 주면 묻지 않음 — 검사)."""
        from viewer.widgets import bizcard_new_dialog as ND
        if self.busy:
            return False
        folder = folder or QFileDialog.getExistingDirectory(self, tr("폴더째 입력"), ND.read_start_dir(self._db))
        if not folder:
            return False
        ND.remember_dir(self._db, folder)
        self._set_busy(True)
        w = ND.FolderFilesWorker(folder)
        w.done.connect(lambda top, allf: self._folder_listed(top, allf, sub))
        self._run(w)
        return True

    def _folder_listed(self, top, allf, sub):
        self._set_busy(False)
        if sub is None:
            deeper = len(allf) - len(top)
            sub = deeper > 0 and QMessageBox.question(
                self, tr("폴더째 입력"), tr("하위 폴더에도 명함 사진·PDF {n}개가 있습니다 — 함께 넣을까요?").format(n=deeper)) \
                == QMessageBox.StandardButton.Yes
        files = list(allf) if sub else list(top)
        if not files:
            QMessageBox.information(self, tr("폴더째 입력"), tr("그 폴더에 명함 사진·PDF 가 없습니다."))
            return False
        return self.copy_in(files, listed=True)

    def copy_in(self, files, listed=False) -> bool:
        """명함 폴더 맨 위에 복사(배경 `CopyWorker` — 이미 읽은 것은 내용 지문으로 뺌, HEIC→JPG). 지문은 [적용] 때 적는다.
        '이미 읽은 것' = 등록까지 마친 명함(D39, 261207-36) — 등록 전에 그만두어 남은 복사본은 다시 쓴다."""
        from viewer.widgets import bizcard_new_dialog as ND
        files = [f for f in files or [] if f and (listed or os.path.isfile(f))]
        if not files or self.busy or not self._folder:
            return False
        self._set_busy(True)
        w = ND.CopyWorker(files, self._folder, ND.read_sigs(self._db), registered=ND.registered_keys(self._db))
        w.done.connect(lambda out, bad, skipped, sigs, heif_bad: self._copied(out, bad, skipped, sigs, heif_bad, pairs=list(w.pairs)))
        self._run(w)
        return True

    def _copied(self, out, bad, skipped=0, sigs=(), heif_bad=0, pairs=()):
        from viewer.widgets import bizcard_new_dialog as ND
        self._set_busy(False)
        self.read_skipped = skipped
        if ND.copied_notes(self, out, bad, skipped, heif_bad):
            self.files += [p for p in out if p not in self.files]
            self.sig_of.update(dict(pairs))               # 경로별 — 뺀·지운·체크 끈 것은 [적용] 때 적지 않는다
        self._fill_input()

    def registered_sigs(self) -> list:
        """[적용] 뒤 적을 지문 — 명함 DB 에 등록된 원천의 것만(D39, 261207-39). 원천 = 1단계 복사본(그림은 3-1 명함들의 `src`,
        PDF 는 그 자체). 1단계 [빼기]·2단계 체크 끔·3-1 [삭제] 로 명함이 하나도 등록되지 않은 원천의 지문은 적지 않는다."""
        from viewer.widgets import bizcard_new_dialog as ND
        from viewer.bizcard.store import _key
        reg = ND.registered_keys(self._db)
        ok = {c["src"] for c in self.cards if any(x and _key(x) in reg for x in (c.get("front"), c.get("back")))}
        ok |= {p for p in self._pdfs() if _key(p) in reg}
        return [s for p, s in self.sig_of.items() if p in ok and p in self.files]

    def add_files(self, files) -> bool:
        """밖(본 화면 '새 명함 추가', 261207-32)에서 온 파일 — 1단계일 때만 목록에 더한다(§5.36 '여는 곳')."""
        if self.page != P_INPUT or self.busy:
            QMessageBox.information(self, tr("새 명함 추가"), tr("지금 단계를 마친 뒤 다시 넣으세요 — 새 파일은 '입력' 단계에서만 더합니다."))
            return False
        return self.copy_in(files)

    def _images(self) -> list:
        return [p for p in self.files if not p.lower().endswith(".pdf")]

    def _pdfs(self) -> list:
        return [p for p in self.files if p.lower().endswith(".pdf")]

    def _enter_after_input(self):
        if self._images():
            return self._enter_analyze()
        if self._pdfs():
            return self._enter_ocr()
        if self.manual_ids:
            return self._enter_dupe()
        return False

    # ── 2 이미지 분석 ──
    def _build_analyze(self):
        w = QWidget()
        self._an_v = QVBoxLayout(w)
        self._an_v.setContentsMargins(0, 0, 0, 0)
        self.an_bar = QProgressBar()
        self.an_bar.setFormat(tr("명함 찾는 중 %v / %m"))
        self._an_v.addWidget(self.an_bar)
        self._an_host = QWidget()
        self._an_host_v = QVBoxLayout(self._an_host)
        self._an_host_v.setContentsMargins(0, 0, 0, 0)
        self._an_v.addWidget(self._an_host, 1)
        return w

    def _enter_analyze(self):
        todo = [p for p in self._images() if p not in self.analysis]
        for p in list(self.analysis):
            if p not in self.files:
                self.analysis.pop(p, None)
        self._show(P_ANALYZE)
        if not todo:
            self._fill_analyze()
            return True
        self._set_busy(True)
        self.an_bar.setVisible(True)
        self.an_bar.setRange(0, len(todo))
        self.an_bar.setValue(0)
        w = AnalyzeWorker(todo, self.ANALYZE_OCR)
        w.found.connect(self._analyzed_one)
        w.progressed.connect(lambda d, _t: self.an_bar.setValue(d))
        w.finishedAll.connect(lambda _ok: (self._set_busy(False), self._fill_analyze()))
        self.an_worker = w
        self._run(w)
        return True

    def _analyzed_one(self, p, quads, pv, kind):
        self.analysis[p] = {"quads": quads, "pv": pv, "kind": kind}
        self.checks.setdefault(p, kind == "card" or bool(quads))

    def _fill_analyze(self):
        from viewer.widgets.bizcard_multi_dialog import MultiSplitDialog
        self.an_bar.setVisible(False)
        if self.multi is not None:
            self.multi.setParent(None)
            self.multi.deleteLater()
        found = [(p, self.analysis[p]["quads"], self.analysis[p]["pv"]) for p in self._images() if p in self.analysis]
        notes = {}
        for p in self._images():
            a = self.analysis.get(p)
            if a is None:
                continue
            notes[p] = {"card": tr("명함 — 사진 전체"), "doc": tr("명함 아님 — 문서")}.get(a["kind"], tr("명함 아님 — 사진"))
        self.multi = MultiSplitDialog(found, self._an_host, min_n=1, embedded=True, notes=notes, checks=dict(self.checks))
        self._an_host_v.addWidget(self.multi)
        self.multi.show()

    def _cut(self):
        """[다음] — 체크한 사진을 테두리대로 펴서 자른다(`SplitWorker`, 원본은 `다중 원본`). 테두리가 없는 명함은 사진 전체를 한 장으로."""
        if self.multi is None:
            return False
        jobs = []
        for p, qs, on in self.multi.state():
            self.checks[p] = on
            if p in self.analysis:
                self.analysis[p]["quads"] = qs
            if not on:
                continue
            if not qs:
                w, h = self.analysis[p]["pv"]["size"]
                qs = [[[0.0, 0.0], [float(w), 0.0], [float(w), float(h)], [0.0, float(h)]]]
            jobs.append((p, qs))
        if not jobs and not self._pdfs():
            QMessageBox.information(self, tr("새 명함 추가"), tr("넣을 명함이 없습니다 — 명함인 사진을 체크하세요."))
            return False
        from viewer.bizcard.importer import SplitWorker
        from viewer.widgets.bizcard_import_dialog import warn_split_failed as _warn_split
        self._set_busy(True)
        w = SplitWorker(jobs)
        quads = {p: qs for p, qs in jobs}
        w.done.connect(lambda out: (self._cut_done(out, w.moved, quads), _warn_split(self, w)))
        self._run(w)
        return True

    def _cut_done(self, out, moved, quads):
        self._set_busy(False)
        mv = dict(moved)
        self.cut, self.cards = {}, []
        for p in self._images():
            pieces = out.get(p) or []
            if not pieces:
                continue
            self.cut[p] = {"orig": mv.get(p, ""), "quads": quads.get(p) or [], "pieces": list(pieces)}
            for i, f in enumerate(pieces):
                self.cards.append({"front": f, "back": "", "src": p, "qi": i})
        if not self.cards:
            return self._enter_ocr() if self._pdfs() else False
        self._fill_trim()
        self._show(P_TRIM)
        return True

    # ── 3-1 명함 다듬기 ──
    def _build_trim(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.lst_cards = QListWidget()
        self.lst_cards.setViewMode(QListView.ViewMode.IconMode)
        self.lst_cards.setIconSize(QSize(THUMB, THUMB))
        self.lst_cards.setGridSize(QSize(THUMB + 24, THUMB + 40))
        self.lst_cards.setMovement(QListView.Movement.Static)
        self.lst_cards.setResizeMode(QListView.ResizeMode.Adjust)
        self.lst_cards.setFixedWidth(2 * (THUMB + 24) + 30)
        self.lst_cards.currentRowChanged.connect(lambda _r: self._show_card())
        h.addWidget(self.lst_cards)
        r = QVBoxLayout()
        self.big = QLabel()
        self.big.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.big.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        r.addWidget(self.big, 1)
        row = QHBoxLayout()
        self.btn_rot_l = QPushButton(tr("왼쪽으로 돌리기"))
        self.btn_rot_l.clicked.connect(lambda _c=False: self.rotate(90))
        self.btn_rot_r = QPushButton(tr("오른쪽으로 돌리기"))
        self.btn_rot_r.clicked.connect(lambda _c=False: self.rotate(-90))
        self.btn_corner = QPushButton(tr("모서리 고치기"))
        self.btn_corner.clicked.connect(lambda _c=False: self.recorner())
        self.btn_pair = QPushButton(tr("뒷면으로"))
        self.btn_pair.setToolTip(tr("이 명함을 바로 위 명함의 뒷면으로 짝짓습니다"))
        self.btn_pair.clicked.connect(lambda _c=False: self.pair())
        self.btn_unpair = QPushButton(tr("짝 풀기"))
        self.btn_unpair.clicked.connect(lambda _c=False: self.unpair())
        self.btn_del_card = QPushButton(tr("삭제"))
        self.btn_del_card.setToolTip(tr("명함이 아니면 뺍니다(휴지통)"))
        self.btn_del_card.clicked.connect(lambda _c=False: self.delete_card())
        for b in (self.btn_rot_l, self.btn_rot_r, self.btn_corner, self.btn_pair, self.btn_unpair, self.btn_del_card):
            row.addWidget(b)
        row.addStretch(1)
        r.addLayout(row)
        h.addLayout(r, 1)
        return w

    def _sel(self):
        """3-1 에서 고른 것 → (명함 번호, 면 'front'/'back') 또는 None."""
        it = self.lst_cards.currentItem()
        return it.data(ROLE) if it is not None else None

    def _fill_trim(self, keep=None):
        self.lst_cards.blockSignals(True)
        self.lst_cards.clear()
        for i, c in enumerate(self.cards):
            for side in ("front", "back"):
                if not c.get(side):
                    continue
                it = QListWidgetItem(tr("명함 {n}").format(n=i + 1) if side == "front" else tr("명함 {n} 뒷면").format(n=i + 1))
                it.setData(ROLE, (i, side))
                self.lst_cards.addItem(it)
        self.lst_cards.blockSignals(False)
        rows = [self.lst_cards.item(r).data(ROLE) for r in range(self.lst_cards.count())]
        self.lst_cards.setCurrentRow(rows.index(keep) if keep in rows else (0 if rows else -1))
        self._thumbs()
        self._show_card()

    def _thumbs(self):
        paths = [(r, self.cards[i][side]) for r, (i, side) in
                 ((r, self.lst_cards.item(r).data(ROLE)) for r in range(self.lst_cards.count()))]
        self._thumb_gen = getattr(self, "_thumb_gen", 0) + 1
        gen = self._thumb_gen

        def make():
            out = []
            for r, p in paths:
                try:
                    out.append((r, p, _qimage(p, THUMB)))
                except Exception:
                    pass
            return out

        def put(res):
            if gen != self._thumb_gen or not isinstance(res, list):
                return
            for r, p, img in res:
                it = self.lst_cards.item(r)
                if it is not None:
                    it.setIcon(QIcon(QPixmap.fromImage(img)))
            self.thumbs_ready = True
        self.thumbs_ready = False
        self._bg(make, put)

    def _show_card(self):
        s = self._sel()
        has = s is not None
        side = s[1] if has else ""
        c = self.cards[s[0]] if has else {}
        for b in (self.btn_rot_l, self.btn_rot_r, self.btn_del_card):
            b.setEnabled(has and not self.busy)
        self.btn_corner.setEnabled(has and not self.busy and side == "front" and c.get("qi", -1) >= 0
                                   and bool(self.cut.get(c.get("src"), {}).get("orig")))
        self.btn_pair.setEnabled(has and not self.busy and side == "front" and not c.get("back") and s[0] > 0
                                 and not self.cards[s[0] - 1].get("back"))
        self.btn_unpair.setEnabled(has and not self.busy and side == "back")
        if not has:
            self.big.clear()
            return
        p = c[side]
        self._big_gen = getattr(self, "_big_gen", 0) + 1
        gen = self._big_gen

        def put(img):
            if gen == self._big_gen and isinstance(img, QImage):
                pm = QPixmap.fromImage(img)
                self.big.setPixmap(pm.scaled(self.big.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
        self._bg(lambda: _qimage(p, 1200), put)

    def _file_job(self, fn, keep=None, after=None):
        """다듬기의 파일 일(배경) — 끝나면 after()(목록 고치기)·썸네일 다시. 실패하면(종류 글) 목록은 그대로 두고 알린다."""
        self._set_busy(True)

        def done(r):
            self._set_busy(False)
            if isinstance(r, str):
                self.last_error = r
                QMessageBox.warning(self, tr("새 명함 추가"), tr("파일을 바꾸지 못했습니다 — 다른 프로그램이 열고 있는지 확인하세요."))
            elif after is not None:
                after()
            self._fill_trim(keep)
        self._bg(fn, done)

    def rotate(self, ang) -> bool:
        """90도 돌리기 — 그 파일을 다시 쓴다(배경). ang = +90 왼쪽, -90 오른쪽."""
        s = self._sel()
        if s is None or self.busy:
            return False
        p = self.cards[s[0]][s[1]]
        self._file_job(lambda: _rotate_file(p, ang), keep=s)
        return True

    def recorner(self, quad=None) -> bool:
        """[모서리 고치기] — 원본 사진 위 네 모서리 끌기 → 다시 자름. quad 를 주면 창 없이(검사)."""
        s = self._sel()
        if s is None or self.busy:
            return False
        c = self.cards[s[0]]
        cut = self.cut.get(c["src"]) or {}
        if s[1] != "front" or not cut.get("orig") or not 0 <= c["qi"] < len(cut.get("quads") or []):
            return False
        if quad is None:
            dlg = CornerDialog(self.analysis[c["src"]]["pv"], cut["quads"][c["qi"]], self)
            self.corner_dlg = dlg                          # 검사용
            from viewer.modal_util import run_modal
            if run_modal(dlg) != QDialog.DialogCode.Accepted:
                return False
            quad = dlg.quad()
        if not quad:
            return False
        cut["quads"][c["qi"]] = quad
        orig, dst = cut["orig"], c["front"]
        self._file_job(lambda: _recrop(orig, quad, dst), keep=(s[0], "front"))
        return True

    def _rename_pair(self, front, back):
        """짝 이름 — `<앞 이름>_1.jpg`·`<앞 이름>_2.jpg`(명함 SOT §5.2 의 6). (새 앞, 새 뒤)."""
        base = Path(front).stem
        if base.endswith("_1"):
            base = base[:-2]
        folder = Path(front).parent
        stem, k = base, 1
        while True:                                       # 같은 이름이 있으면 '<이름> (2)_1'·'_2' 처럼 둘 다 비는 이름
            nf, nb = folder / (stem + "_1.jpg"), folder / (stem + "_2.jpg")
            if (os.path.normcase(str(nf)) == os.path.normcase(front) or not nf.exists()) and not nb.exists():
                return str(nf) if os.path.normcase(str(nf)) != os.path.normcase(front) else front, str(nb)
            k += 1
            stem = "%s (%d)" % (base, k)

    def pair(self) -> bool:
        """[뒷면으로] — 고른 명함을 바로 위 명함의 뒷면으로(이름 `_1`·`_2`)."""
        s = self._sel()
        if s is None or self.busy or s[1] != "front" or s[0] == 0:
            return False
        i = s[0]
        a, b = self.cards[i - 1], self.cards[i]
        if a.get("back") or b.get("back"):
            return False
        nf, nb = self._rename_pair(a["front"], b["front"])
        if os.path.exists(nb):
            return False
        old_f, old_b = a["front"], b["front"]

        def job():
            if nf != old_f:
                _retry(os.replace, old_f, nf)
            _retry(os.replace, old_b, nb)

        def after():
            a["front"], a["back"] = nf, nb
            self.cards.remove(b)
        self._file_job(job, keep=(i - 1, "back"), after=after)
        return True

    def unpair(self) -> bool:
        """[짝 풀기] — 뒷면을 따로 명함으로(`<앞 이름 바탕> 따로.jpg`)."""
        s = self._sel()
        if s is None or self.busy or s[1] != "back":
            return False
        from viewer.bizcard.apply import unique_path
        c = self.cards[s[0]]
        old_b = c["back"]
        nb = str(unique_path(Path(old_b).parent, Path(old_b).stem[:-2] + " " + tr("따로") + ".jpg", set()))
        def after():
            c["back"] = ""
            self.cards.insert(self.cards.index(c) + 1, {"front": nb, "back": "", "src": c["src"], "qi": -1})
        self._file_job(lambda: _retry(os.replace, old_b, nb), keep=(s[0] + 1, "front"), after=after)
        return True

    def delete_card(self) -> bool:
        """[삭제] — 명함이 아니면 뺀다(그 면 파일을 휴지통). 앞면을 지우면 짝 뒷면이 앞면이 된다."""
        s = self._sel()
        if s is None or self.busy:
            return False
        from viewer.widgets.bizcard_import_dialog import ask_trash, trash_paths
        c = self.cards[s[0]]
        p = c[s[1]]
        if not ask_trash(self, tr("새 명함 추가"), tr("고른 사진 {n}개를 휴지통으로 보냅니다.").format(n=1), [p], ask=False):
            return False
        if trash_paths(self, self._mw, [p]):
            return False
        if s[1] == "back":
            c["back"] = ""
        elif c.get("back"):
            c["front"], c["back"] = c["back"], ""
        else:
            self.cards.pop(s[0])
        self._fill_trim()
        return True

    # ── 3-2 내용 확인 ──
    def _build_ocr(self):
        w = QWidget()
        self._ocr_v = QVBoxLayout(w)
        self._ocr_v.setContentsMargins(0, 0, 0, 0)
        # 진행 줄(261207-33, 디자인 SOT §2.28 '오래 걸리는 단계') — 넣은 표의 막대 대신 하나만
        self.ocr_lbl = QLabel()
        f = self.ocr_lbl.font()
        f.setBold(True)
        self.ocr_lbl.setFont(f)
        self._ocr_v.addWidget(self.ocr_lbl)
        self.ocr_bar = QProgressBar()
        self.ocr_bar.setTextVisible(False)
        self._ocr_v.addWidget(self.ocr_bar)
        self.ocr_reading = False
        self._ocr_t0 = 0.0
        self._ocr_timer = QTimer(self)
        self._ocr_timer.setInterval(250)
        self._ocr_timer.timeout.connect(self._ocr_tick)
        return w

    def _enter_ocr(self):
        from viewer.widgets.bizcard_import_dialog import BizcardImportDialog
        if self.imp is None:
            only = [c["front"] for c in self.cards] + self._pdfs()
            self.imp = BizcardImportDialog(self._folder, self.stack.widget(P_OCR), db=self._db, only=only, embedded=True, mw=self._mw)
            self.imp.bar.setVisible(False)                  # 진행은 단계 창의 진행 줄 하나로
            self._ocr_v.addWidget(self.imp, 1)
            self.imp.show()
        self._show(P_OCR)
        self.ocr_reading = False
        self._ocr_tick()
        self._ocr_timer.start()
        return True

    def ocr_progress(self):
        """3-2 읽기 상태 — (읽는 중?, 다 읽은 장 수, 모두). 넣은 표의 일꾼·막대에서 읽는다."""
        imp = self.imp
        if imp is None:
            return False, 0, 0
        w = getattr(imp, "_worker", None)
        n = len(getattr(imp, "_items", []) or [])
        busy = (w is not None and not w.done_event.is_set()) or (w is None and n > 0 and not getattr(imp, "_closing", False))
        return busy, (imp.bar.value() if busy else n), (imp.bar.maximum() if busy else n)

    def _ocr_tick(self):
        """진행 줄·단계 글·[다음] 을 읽기 상태대로(250ms 마다, 3-2 에 있는 동안만)."""
        import time as _t
        if self.page != P_OCR or self.imp is None:
            self._ocr_timer.stop()
            self.ocr_reading = False
            self._step_text(P_OCR, "")
            self._refresh_buttons()
            return
        busy, d, n = self.ocr_progress()
        if busy and not self.ocr_reading:
            self._ocr_t0 = _t.monotonic()
        if busy:
            s = int(_t.monotonic() - self._ocr_t0)
            self.ocr_lbl.setText(tr("글자 읽는 중 — {d} / {n}장 · {t}").format(d=max(0, d), n=n, t="%d:%02d" % (s // 60, s % 60)))
            if d <= 0:
                self.ocr_bar.setRange(0, 0)                # 첫 장이 끝나기 전 — 움직이는 막대
            else:
                self.ocr_bar.setRange(0, max(1, n))
                self.ocr_bar.setValue(d)
            self._step_text(P_OCR, " (%d/%d)" % (max(0, d), n))
        else:
            self.ocr_lbl.setText(tr("다 읽음 {n}장 — 표에서 고친 뒤 [다음]").format(n=n))
            self.ocr_bar.setRange(0, max(1, n))
            self.ocr_bar.setValue(max(1, n))
            self._step_text(P_OCR, "")
        if busy != self.ocr_reading:
            self.ocr_reading = busy
            self._refresh_buttons()

    def _step_text(self, page, extra):
        r = ROW_OF[page]
        it = self.steps.item(r)
        text, _pg, indent = _steps()[r]
        want = ("    " if indent else "") + text + extra
        if it is not None and it.text() != want:
            it.setText(want)

    def _drop_ocr(self):
        self._ocr_timer.stop()
        self.ocr_reading = False
        self._step_text(P_OCR, "")
        if self.imp is not None:
            self.imp.close()                                # 읽는 중이면 멈추고 명함 DB 연결을 닫는다
            self.imp.setParent(None)
            self.imp.deleteLater()
            self.imp = None

    def _apply(self):
        """[다음] = 명함 OCR 관리 [적용] — 정리본·명함 DB·해시태그·배우기. 들인 지문을 적고, 넣지 않은(명함 아님) 복사본은 휴지통."""
        imp = self.imp
        if imp is None:
            return False
        if (imp._worker is not None and not imp._worker.done_event.is_set()) or imp.region_busy or imp._pending:
            QMessageBox.information(self, tr("새 명함 추가"), tr("지금 읽는 중입니다 — 다 읽은 뒤에 다시 하세요."))
            return False
        imp.applied = None
        imp._apply()
        if not imp.applied:
            return False
        from viewer.widgets import bizcard_new_dialog as ND
        ND.remember_read_sigs(self._db, self.registered_sigs())   # 등록된 원천의 지문만(D39, 261207-39)
        ids = imp.batch_ids(getattr(imp, "applied_rows", []) or [])
        self.applied_ids = ids + [i for i in self.manual_ids if i not in ids]
        self.applied = True
        drop = [p for p in self._images() if not self.checks.get(p, True) and os.path.exists(p)]
        if drop:
            from viewer.widgets.bizcard_import_dialog import ask_trash, trash_paths
            go = ask_trash(self, tr("새 명함 추가"), tr("명함이 아니라고 한 사진 {n}개를 휴지통으로 보냅니다.").format(n=len(drop)), drop, ask=False,
                           keep=tr("그대로 두면 사진이 명함 폴더에 남습니다."))          # 261211-233
            failed = trash_paths(self, self._mw, drop) if go else set(drop)
            self.files = [p for p in self.files if p not in drop or p in failed]
        return self._enter_dupe()

    # ── 4 중복 검사 ──
    def _build_dupe(self):
        w = QWidget()
        self._dupe_v = QVBoxLayout(w)
        self._dupe_v.setContentsMargins(0, 0, 0, 0)
        self.lbl_dupe = QLabel()
        self.lbl_dupe.setWordWrap(True)
        self._dupe_v.addWidget(self.lbl_dupe)
        return w

    def _enter_dupe(self):
        from viewer.widgets.bizcard_import_dialog import _DupeCheckWorker
        if not self.applied_ids:
            self.applied_ids = list(self.manual_ids)
        self._drop_dupe()
        self._show(P_DUPE)
        self.lbl_dupe.setText(tr("같은 사람으로 보이는 명함을 찾는 중…"))
        self._set_busy(True)
        self._dupe_t0 = self._log_mtime()
        w = _DupeCheckWorker(self._db, list(self.applied_ids), with_old=False)
        w.done.connect(self._dupes_counted)
        self._run(w)
        return True

    def _dupes_counted(self, n):
        self._set_busy(False)
        self.dupe_groups_n = n
        if not n:
            self.lbl_dupe.setText(tr("중복이 없습니다 — 기존 명단·이번 명함 가운데 같은 사람으로 보이는 명함이 없습니다."))
            return
        from viewer.widgets.bizcard_dupe_dialog import BizcardDupeDialog
        self.lbl_dupe.setText(tr("같은 사람으로 보이는 묶음 {n}개 — 합칠 것을 체크하고 [중복 명단 병합] 을 누릅니다(합치지 않으면 그대로 [다음]).").format(n=n))
        dlg = BizcardDupeDialog(self.fd, focus=set(self.applied_ids))
        dlg.setParent(self.stack.widget(P_DUPE), Qt.WindowType.Widget)
        for b in dlg.findChildren(QPushButton):          # 닫기·다중 명함 찾기는 단계 창 밖의 일
            if b is dlg.btn_multi or b.text() == tr("닫기"):
                b.setVisible(False)
        self._dupe_v.addWidget(dlg, 1)
        dlg.show()
        self.dupe = dlg

    def ask_merge(self, n) -> str:
        """체크한 묶음이 남았는데 [다음] — 'merge'·'skip'·'cancel'(명함 SOT §5.36 4, D38). 검사가 바꿔 끼운다."""
        box = QMessageBox(QMessageBox.Icon.Question, tr("새 명함 추가"),
                          tr("체크한 묶음 {n}개를 아직 병합하지 않았습니다 — 병합할까요?").format(n=n), parent=self)
        b_m = box.addButton(tr("병합하고 다음"), QMessageBox.ButtonRole.AcceptRole)
        b_s = box.addButton(tr("병합 없이 다음"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_m)
        from viewer.modal_util import run_modal
        run_modal(box)
        c = box.clickedButton()
        return "merge" if c is b_m else ("skip" if c is b_s else "cancel")

    def _leave_dupe(self):
        """4 → 5 [다음] — 합칠 묶음이 남았으면 묻는다(261207-33): 병합하고 다음 = 확인 창 없이 병합, 끝나면(배경) 5 로."""
        d = self.dupe
        if d is not None and getattr(d, "working", False):
            QMessageBox.information(self, tr("새 명함 추가"), tr("병합하는 중입니다 — 끝난 뒤에 다시 하세요."))
            return False
        n = sum(1 for gi in range(len(d.groups)) if d.plan(gi)) if d is not None else 0
        if not n:
            return self._enter_list()
        how = self.ask_merge(n)
        if how == "cancel":
            return False
        if how == "skip":
            return self._enter_list()
        self.merge_then_next = True
        if not d.apply(confirm=False):
            self.merge_then_next = False
            return False
        self._set_busy(True)
        d.workDone.connect(self._merged_then_next, Qt.ConnectionType.SingleShotConnection)
        return True

    def _merged_then_next(self):
        self._set_busy(False)
        self.merge_then_next = False
        if self.dupe is not None and getattr(self.dupe, "merge_check", None):
            return                                        # 합친 뒤 확인 창(010 둘 이상)이 떴다 — 이 단계에 머물러 보게
        if not self._merged_map():
            return                                        # 병합이 실패했다(알림은 중복 창이) — 이 단계에 머문다
        self._enter_list()

    def _drop_dupe(self):
        if self.dupe is not None:
            self.dupe.setParent(None)
            self.dupe.deleteLater()
            self.dupe = None

    def _log_mtime(self) -> float:
        try:
            return os.path.getmtime(self.fd._store().path.with_suffix(".dupe_undo.json"))
        except OSError:
            return 0.0

    def _merged_map(self) -> dict:
        """이번 창에서 병합했으면 {지워진 id: 남긴 id} — 중복 검토의 되돌리기 기록(`dupe_undo.json`)에서."""
        if self._log_mtime() <= getattr(self, "_dupe_t0", 0.0):
            return {}
        if self.dupe is not None and self.dupe.stopped():        # 파일만 옮기고 멈췄다 — 명단은 병합되지 않았다(261211-234)
            return {}
        from viewer.bizcard.movelog import MoveLog
        log_ = MoveLog(self.fd._store().path.with_suffix(".dupe_undo.json")).read()    # 없거나 새 판이면 {}
        out = {}
        for k, g in (log_.get("groups") or {}).items():
            for i in g.get("ids") or []:
                if int(i) != int(k):
                    out[int(i)] = int(k)
        return out

    # ── 5 새 명함 목록 ──
    def _build_list(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels([tr("이름"), tr("회사"), tr("직함"), tr("메모")])
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.customContextMenuRequested.connect(self._list_menu)
        row = QHBoxLayout()                                # [메모 추가] 는 표 위(261207-33 — 아래면 끝난 뒤 하는 일 같다)
        self.btn_memo = QPushButton(tr("메모 추가"))
        self.btn_memo.setToolTip(tr("만난 일시·내용을 메모 맨 위에 넣습니다 — 고른 줄이 없으면 전체, 고르면 고른 것만"))
        self.btn_memo.clicked.connect(lambda _c=False: self.memo_add())
        row.addWidget(self.btn_memo)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(self.tbl, 1)
        return w

    def _enter_list(self):
        if self.dupe is not None and getattr(self.dupe, "working", False):
            QMessageBox.information(self, tr("새 명함 추가"), tr("병합하는 중입니다 — 끝난 뒤에 다시 하세요."))
            return False
        mp = self._merged_map()
        if mp:
            self.merged = True
        ids = []
        for i in self.applied_ids:
            j = i
            while j in mp:
                j = mp[j]
            if j not in ids and self._card(j):
                ids.append(j)
        self.final_ids = ids
        put = getattr(self.fd, "_recent_put", None)       # 명함찾기 '최근' 탭에(D27, 261207-33)
        if put is not None:
            for cid in ids:
                put(cid)
        self._fill_list()
        self._show(P_LIST)
        return True

    def _fill_list(self):
        self.tbl.setRowCount(len(self.final_ids))
        for r, cid in enumerate(self.final_ids):
            c = self._card(cid) or {}
            memo = (c.get("memo") or "").strip().split("\n")[0]
            for col, val in enumerate((c.get("name") or "", c.get("company") or "", c.get("title") or "", memo)):
                it = QTableWidgetItem(val)
                it.setData(ROLE, cid)
                self.tbl.setItem(r, col, it)

    def _list_menu(self, pos):
        rows = sorted({i.row() for i in self.tbl.selectedIndexes()})
        m = QMenu(self)
        m.addAction(tr("메모 추가 ({n}명)").format(n=len(rows) or len(self.final_ids)), lambda: self.memo_add())
        self._list_menu_obj = m                         # 검사용
        run_menu(m, self.tbl.viewport().mapToGlobal(pos))

    def memo_add(self, entry=None) -> int:
        """[메모 추가] — 고른 줄이 없으면 이번 명함 전체, 고르면 고른 것만(명함 SOT §5.35·§5.36, D36)."""
        rows = sorted({i.row() for i in self.tbl.selectedIndexes()})
        ids = [self.final_ids[r] for r in rows if 0 <= r < len(self.final_ids)] or list(self.final_ids)
        if not ids:
            return 0
        if entry is None:
            from viewer.widgets import bizcard_memo_dialog as MD
            head = (tr("고른 {n}명의 메모 맨 위에 같은 글을 넣습니다 — 만난 일시와 내용.") if rows
                    else tr("이번에 넣은 명함 {n}장 모두의 메모 맨 위에 같은 글을 넣습니다 — 만난 일시와 내용.")).format(n=len(ids))
            entry = MD.ask_entry(self, head)
        if not entry:
            return 0
        from viewer.bizcard import people as P
        n = P.add_memo(self.fd._store(), ids, entry)
        self._fill_list()
        return n

    # ── 닫기 ──
    def _cleanup_targets(self) -> list:
        """[적용] 전에 닫을 때 걷을 것 — 1단계 복사본·자른 조각(뒷면 포함)·옮긴 원본."""
        out = [p for p in self.files if os.path.exists(p)]
        out += [x for x in self._piece_files() if os.path.exists(x)]
        out += [c["orig"] for c in self.cut.values() if c.get("orig") and os.path.exists(c["orig"])]
        return list(dict.fromkeys(out))

    def closeEvent(self, e):
        if getattr(self, "_closed", False):
            e.accept()
            return
        if self.busy:                                     # 일이 끝나면 `_set_busy(False)` 가 다시 닫는다(명함 SOT §5.36 '닫기', 261207-35)
            if not getattr(self, "close_pending", False):
                self.close_pending = True
                QMessageBox.information(self, tr("새 명함 추가"), tr("지금 하는 일이 끝난 뒤에 닫습니다."))
            e.ignore()
            return
        if not self.applied:
            targets = self._cleanup_targets()
            n = len([p for p in self.files if os.path.exists(p) or p in self.cut])
            from viewer.widgets.bizcard_import_dialog import ask_trash, trash_paths
            if targets and n and ask_trash(
                    self, tr("새 명함 추가"), tr("들인 사진 {n}장을 명함 폴더에서 뺄까요? 원본은 그대로입니다.").format(n=n), targets):
                self._drop_ocr()
                trash_paths(self, self._mw, targets)
        self._drop_ocr()
        self._drop_dupe()
        for w in self._workers:
            try:                                          # 끝난 워커는 deleteLater 로 이미 지워졌을 수 있다
                ev = getattr(w, "done_event", None)
                if ev is not None and not ev.is_set():
                    if hasattr(w, "request_cancel"):
                        w.request_cancel()
                    ev.wait(15)
            except RuntimeError:
                pass
        self._closed = True
        e.accept()                                        # QDialog.closeEvent 는 reject() 를 다시 부르므로 쓰지 않는다
        QDialog.done(self, QDialog.DialogCode.Accepted if self.applied else QDialog.DialogCode.Rejected)

    def accept(self):
        self.close()

    def reject(self):                                     # Esc — 닫기와 같은 길(정리 물음)
        self.close()
