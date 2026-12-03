"""텍스트 창 오른쪽 번역창 — 오프라인 번역(텍스트 창 SOT §11, 261202-1).

텍스트 창의 줄 목록(`TextPanel._rows`)을 **줄마다 한 블록**으로 옮겨 보인다 — 줄 i 의 번역은 번역창의 블록 i.
번역은 배경 일꾼 `_MtWorker` 하나가 `run_in_thread` 스레드에서 한다(응답성 SOT §4.3·§4.8 — 모델 싣기·번역은 메인에서 하지 않는다).
쪽을 바꾸면 새 '세대' 로 다시 채우고, 앞 세대의 남은 일은 버린다.
"""
from __future__ import annotations

import queue
import time

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QTextCursor, QTextCharFormat, QTextFormat
from PyQt6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QTextEdit, QVBoxLayout, QWidget)

from viewer.i18n import tr, tr_noop

PENDING = "…"


def cur_line_color(w) -> QColor:
    """261203-3(텍스트 창 SOT §11.6): 현재 줄 바탕 — 원문 칸·번역창이 같은 색. 밝은 테마는 강조색 옅게, 어두운 테마는 짙게."""
    pal = w.palette()
    hi = pal.highlight().color()
    return hi.lighter(170) if pal.window().color().lightness() > 128 else hi.darker(160)
GLOSSARY_TTL_S = 60.0          # 단어장 용어를 다시 읽는 간격(사용자가 단어장을 고친 뒤 늦어도 이만큼 뒤 반영)


class _MtWorker(QObject):
    """번역 일꾼 — 일 줄(queue)에서 가장 새 일만 한다. `run_in_thread` 로 띄운다(응답성 SOT §4.3 — QThread 직접 상속 금지)."""
    rowDone = pyqtSignal(int, int, str)        # 세대, 줄, 번역
    jobDone = pyqtSignal(int, str)             # 세대, 오류('' = 정상)
    loading = pyqtSignal(int)                  # 세대 — 모델을 싣는 중
    finished = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._q: queue.Queue = queue.Queue()
        self._gen = 0                          # 메인이 바꾸는 '지금 세대' — 낡은 일은 건너뛴다
        self._engine = None
        self._terms: list = []
        self._terms_at = 0.0

    def set_gen(self, g: int):
        self._gen = int(g)

    def submit(self, gen: int, pair: str, items: list):
        self._q.put((int(gen), str(pair), list(items)))

    def stop(self):
        self._q.put(None)

    def _glossary(self):
        now = time.monotonic()
        if now - self._terms_at < GLOSSARY_TTL_S:
            return self._terms
        self._terms_at = now
        try:
            from viewer.study.dict_store import DictStore
            from viewer.study.offline_mt import glossary_terms
            ds = DictStore()                    # 이 스레드 전용 연결
            try:
                self._terms = glossary_terms(ds)
            finally:
                try:
                    ds.close()
                except Exception:
                    pass
        except Exception:
            self._terms = []
        return self._terms

    def run(self):
        try:
            self._loop()
        finally:
            self._engine = None
            self.finished.emit()

    def _loop(self):
        from viewer.study import offline_mt as mt
        while True:
            try:
                job = self._q.get(timeout=mt.IDLE_UNLOAD_S)
            except queue.Empty:
                if self._engine is not None:
                    self._engine.unload()       # 오래 안 쓰면 모델을 놓는다
                continue
            if job is None:
                return
            # 쌓인 일 중 마지막 것만(쪽을 빨리 넘길 때)
            try:
                while True:
                    nxt = self._q.get_nowait()
                    if nxt is None:
                        return
                    if nxt[0] >= job[0]:
                        job = nxt if nxt[0] > job[0] else (job[0], job[1], job[2] + nxt[2])
            except queue.Empty:
                pass
            gen, pair, items = job
            if gen != self._gen:
                continue
            err = ""
            try:
                if self._engine is None:
                    self._engine = mt.Engine()
                if pair not in self._engine.loaded():
                    self.loading.emit(gen)
                terms = self._glossary()
                for i, text in items:
                    if gen != self._gen:
                        break
                    self.rowDone.emit(gen, int(i), self._engine.translate_text(text, pair, terms))
            except FileNotFoundError:
                err = "model"
            except ImportError:
                err = "engine"
            except Exception as e:                # 번역 실패는 창에 알리고 앱은 계속
                err = type(e).__name__
            self.jobDone.emit(gen, err)


class TranslatePane(QWidget):
    """원문 줄과 같은 차례로 번역을 보인다."""

    lineClicked = pyqtSignal(int)       # 261203-3(텍스트 창 SOT §11.6): 번역 줄을 눌렀다(끌지 않은 클릭) — 줄 번호
    DIRS =(("auto", tr_noop("자동")), ("en-ko", tr_noop("영어 → 한국어")), ("ko-en", tr_noop("한국어 → 영어")))
    START_MS = 150          # 쪽을 바꾼 뒤 이만큼 기다렸다 시작(빨리 넘길 때 앞 쪽은 하지 않는다)
    EDIT_MS = 800           # 줄을 고친 뒤 이만큼 멈추면 그 줄만 다시

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[str] = []
        self._out: list[str] = []
        self._gen = 0
        self._pair = ""
        self._cur = -1
        self._dirty_rows: set = set()
        self._thread: _MtWorker | None = None     # 일꾼(QObject) — 스레드는 `_qthread`
        self._qthread: QThread | None = None
        self._keep: list = []                     # run_in_thread 참조 보존

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(3)
        self.cmb_dir = QComboBox()
        for key, label in self.DIRS:
            self.cmb_dir.addItem(tr(label), key)
        self.cmb_dir.setToolTip(tr("번역 방향 — 자동은 이 쪽의 글자로 고릅니다"))
        self.cmb_dir.currentIndexChanged.connect(lambda _i: self.retranslate())
        top.addWidget(self.cmb_dir)
        self.status = QLabel("")
        self.status.setStyleSheet("color:#666;")
        top.addWidget(self.status, 1)
        v.addLayout(top)
        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setAcceptRichText(False)
        self.view.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.view.setToolTip(tr("내부 번역(오프라인) — 기계 번역이라 틀릴 수 있습니다"))
        self.view.viewport().installEventFilter(self)       # 261203-3: 줄 누름 → 현재 위치
        self._press = None
        self._land = None                                     # 261203-4: 'end' 이면 채워지는 동안 끝에 붙어 있다
        v.addWidget(self.view, 1)

        self._start = QTimer(self)
        self._start.setSingleShot(True)
        self._start.setInterval(self.START_MS)
        self._start.timeout.connect(self._kick)
        self._edit = QTimer(self)
        self._edit.setSingleShot(True)
        self._edit.setInterval(self.EDIT_MS)
        self._edit.timeout.connect(self._kick_edits)
        try:
            from PyQt6.QtCore import QCoreApplication
            app = QCoreApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(self.shutdown)
        except Exception:
            pass

    # ---------- 바깥에서 ----------
    def direction(self) -> str:
        return str(self.cmb_dir.currentData() or "auto")

    def set_direction(self, key: str) -> None:
        i = self.cmb_dir.findData(str(key or "auto"))
        self.cmb_dir.blockSignals(True)
        self.cmb_dir.setCurrentIndex(max(0, i))
        self.cmb_dir.blockSignals(False)

    def set_rows(self, texts) -> None:
        """새 쪽(또는 다시 뽑은 줄)의 원문 — 같은 글이면 그대로 둔다."""
        texts = [str(t or "") for t in (texts or [])]
        if texts == self._rows and self._out and len(self._out) == len(texts):
            return
        self._rows = texts
        self.retranslate()

    def set_row(self, i: int, text: str) -> None:
        """줄 하나를 고쳤다 — 잠시 뒤 그 줄만 다시."""
        if not (0 <= i < len(self._rows)):
            return
        self._rows[i] = str(text or "")
        self._dirty_rows.add(int(i))
        self._edit.start()

    def set_current(self, i: int) -> None:
        """원문에서 고른 줄 — 번역 쪽 같은 블록을 칠하고 보이게."""
        self._cur = int(i)
        self._paint_current()

    def text_of(self, i: int) -> str:
        return self._out[i] if 0 <= i < len(self._out) else ""

    def retranslate(self) -> None:
        self._gen += 1
        if self._thread is not None:
            self._thread.set_gen(self._gen)
        self._dirty_rows.clear()
        self._out = [PENDING if t.strip() else "" for t in self._rows]
        self._render()
        if not self.isVisible():
            return                     # 보일 때 시작한다(showEvent)
        self._start.start()

    def shutdown(self) -> None:
        w, self._thread = self._thread, None
        th, self._qthread = self._qthread, None
        if w is not None:
            w.set_gen(-1)
            w.stop()
        if th is not None:
            try:
                th.wait(3000)
            except RuntimeError:          # 이미 지워진 스레드
                pass

    def thread_running(self) -> bool:
        try:
            return self._qthread is not None and self._qthread.isRunning()
        except RuntimeError:
            return False

    # ---------- 안 ----------
    def eventFilter(self, obj, ev):
        """번역 줄을 누르고 뗀 클릭(끌어 고르기가 아닌 것)이면 그 줄 번호를 알린다 — 고르기·복사는 그대로 된다."""
        from PyQt6.QtCore import QEvent, Qt as _Qt
        if obj is self.view.viewport():
            t = ev.type()
            if t == QEvent.Type.MouseButtonPress and ev.button() == _Qt.MouseButton.LeftButton:
                self._press = ev.position().toPoint()
                self.release_land()
            elif t == QEvent.Type.MouseButtonRelease and ev.button() == _Qt.MouseButton.LeftButton \
                    and self._press is not None:
                p0, self._press = self._press, None
                p = ev.position().toPoint()
                if (p - p0).manhattanLength() <= 4 and self.view.document().blockCount() == len(self._out):
                    i = self.view.cursorForPosition(p).blockNumber()
                    if 0 <= i < len(self._out):
                        self.lineClicked.emit(i)
        return super().eventFilter(obj, ev)

    def showEvent(self, e):
        super().showEvent(e)
        if any(o == PENDING for o in self._out):
            self._start.start()

    def _ensure_thread(self) -> _MtWorker:
        if self._thread is None:
            from viewer.workers import run_in_thread
            w = _MtWorker()
            w.rowDone.connect(self._on_row)
            w.jobDone.connect(self._on_done)
            w.loading.connect(self._on_loading)
            w.set_gen(self._gen)
            self._thread = w
            self._qthread = run_in_thread(w, self._keep)
            self._qthread.setPriority(QThread.Priority.LowPriority)
        return self._thread

    def _on_loading(self, gen: int):
        if gen == self._gen:
            self.status.setText(tr("번역 모델을 싣는 중…"))

    def _pick_pair(self) -> str:
        d = self.direction()
        if d in ("en-ko", "ko-en"):
            return d
        from viewer.study.offline_mt import detect_pair
        return detect_pair(self._rows) or "en-ko"

    def _check_ready(self, pair: str) -> bool:
        from viewer.study import offline_mt as mt
        if not mt.engine_importable():
            self.status.setText(tr("번역 엔진이 없습니다 — 다시 설치해 주세요"))
            return False
        if not mt.model_ready(pair):
            self.status.setText(tr("번역 모델이 없습니다 — 설치 폴더의 mt 폴더를 확인해 주세요"))
            return False
        return True

    def _kick(self):
        if not self.isVisible() or not self._rows:
            if not self._rows:
                self.status.setText("")
            return
        self._pair = self._pick_pair()
        from viewer.study.offline_mt import needs_translation
        items = []
        for i, t in enumerate(self._rows):
            if needs_translation(t, self._pair):
                items.append((i, t))
            elif self._out[i] == PENDING:
                self._out[i] = t           # 숫자·기호뿐이거나 이미 목표 언어 — 그대로
        self._render()
        if not items:
            self.status.setText("")
            return
        if not self._check_ready(self._pair):
            return
        self.status.setText(tr("번역 중… ({n}줄)").format(n=len(items)))
        th = self._ensure_thread()
        th.set_gen(self._gen)
        th.submit(self._gen, self._pair, items)

    def _kick_edits(self):
        rows, self._dirty_rows = sorted(self._dirty_rows), set()
        if not rows or not self.isVisible() or not self._pair:
            return
        from viewer.study.offline_mt import needs_translation
        items = [(i, self._rows[i]) for i in rows if 0 <= i < len(self._rows)
                 and needs_translation(self._rows[i], self._pair)]
        for i in rows:
            if 0 <= i < len(self._out):
                self._out[i] = PENDING if any(j == i for j, _ in items) else self._rows[i]
        self._render()
        if items and self._check_ready(self._pair):
            self._ensure_thread().submit(self._gen, self._pair, items)

    def _on_row(self, gen: int, i: int, text: str):
        if gen != self._gen or not (0 <= i < len(self._out)):
            return
        self._out[i] = text
        self._set_block(i, text)

    def _on_done(self, gen: int, err: str):
        if gen != self._gen:
            return
        if err == "model":
            self.status.setText(tr("번역 모델이 없습니다 — 설치 폴더의 mt 폴더를 확인해 주세요"))
        elif err == "engine":
            self.status.setText(tr("번역 엔진이 없습니다 — 다시 설치해 주세요"))
        elif err:
            self.status.setText(tr("번역하지 못했습니다 ({kind})").format(kind=err))
        else:
            label = dict(self.DIRS).get(self._pair, "")
            self.status.setText(tr("내부 번역 · {dir}").format(dir=tr(label)) if label else "")

    def _render(self):
        sb = self.view.verticalScrollBar()
        keep = sb.value()
        self.view.setPlainText(chr(10).join(self._out))
        doc = self.view.document()
        gray = QTextCharFormat()
        gray.setForeground(QColor("#999"))
        for i, o in enumerate(self._out):
            if o == PENDING:
                blk = doc.findBlockByNumber(i)
                if blk.isValid():
                    c = QTextCursor(blk)
                    c.select(QTextCursor.SelectionType.BlockUnderCursor)
                    c.mergeCharFormat(gray)
        sb.setValue(keep)
        self._paint_current(reveal=False)
        self._hold_land()

    def _set_block(self, i: int, text: str):
        doc = self.view.document()
        blk = doc.findBlockByNumber(i)
        if not blk.isValid():
            return
        c = QTextCursor(blk)
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        c.insertText(text.replace(chr(10), " "), QTextCharFormat())
        self._paint_current(reveal=False)      # 번역이 채워질 때마다 현재 줄로 끌어가지 않는다(사용자가 굴린 자리를 지킨다)
        self._hold_land()

    # ---------- 261203-4(텍스트 창 SOT §11.5): 번역만 보기의 쪽 넘김 뒤 자리 ----------
    def land(self, kind: str) -> None:
        """새 쪽 — 'top' 은 맨 위, 'end' 는 끝. 끝은 번역이 채워져 길어지는 동안 끝에 붙어 있는다(`release_land` 까지)."""
        self._land = kind if kind in ("top", "end") else None
        self._hold_land()
        if self._land == "top":
            self._land = None                  # 위는 아래가 길어져도 그대로 — 한 번이면 된다

    def release_land(self) -> None:
        """사용자가 굴리거나 눌렀다 — 끝에 붙어 있기를 그만둔다."""
        self._land = None

    def _hold_land(self) -> None:
        kind = getattr(self, "_land", None)
        if not kind:
            return
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.minimum() if kind == "top" else sb.maximum())

    def _paint_current(self, reveal: bool = True):
        sels = []
        blk = self.view.document().findBlockByNumber(self._cur) if self._cur >= 0 else None
        if blk is not None and blk.isValid():
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(cur_line_color(self))
            s.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            s.cursor = QTextCursor(blk)
            sels.append(s)
            # 보이게 — 커서를 옮기지 않고 그 블록 자리로 스크롤(현재 줄이 바뀔 때만 — 261203-4)
            r = self.view.document().documentLayout().blockBoundingRect(blk)
            sb = self.view.verticalScrollBar()
            top, h = sb.value(), self.view.viewport().height()
            if reveal and (r.top() < top or r.bottom() > top + h):
                sb.setValue(int(max(0, r.top() - h / 3)))
        self.view.setExtraSelections(sels)
