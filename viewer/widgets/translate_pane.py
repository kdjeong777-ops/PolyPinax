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
from PyQt6.QtWidgets import QTextEdit, QVBoxLayout, QWidget

from viewer.i18n import tr, tr_noop

PENDING = "…"


def block_selections(edit, blk, color) -> list:
    """261203-5(텍스트 창 SOT §11.6): 블록 하나의 **모든 화면 줄**을 전체 폭으로 칠하는 ExtraSelection 목록.
    커서가 선택 없이 FullWidthSelection 이면 그 커서가 있는 화면 줄 하나만 칠한다 — 화면 줄마다 하나씩 만든다
    (종전에는 블록 첫 화면 줄만 칠해, 본문이 세 줄을 칠할 때 텍스트 창은 한 줄뿐이었다)."""
    out = []
    if blk is None or not blk.isValid():
        return out
    lay = blk.layout()
    starts = [lay.lineAt(k).textStart() for k in range(lay.lineCount())] if lay is not None else []
    for st in (starts or [0]):
        s = QTextEdit.ExtraSelection()
        s.format.setBackground(color)
        # 261203-23(텍스트 창 SOT §6): 칠한 글자(어두운 글자)에 겹쳐도 현재 줄 바탕 위에서 읽히게 창 글자색으로
        s.format.setForeground(edit.palette().text().color())
        s.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        c = QTextCursor(blk)
        c.setPosition(blk.position() + st)
        s.cursor = c
        out.append(s)
    return out


def hl_selections(edit, rows) -> list:
    """261204-6(텍스트 창 SOT §6.1): 하이라이트 줄(블록)들의 글을 노랑 바탕 + 어두운 글자로 칠하는 ExtraSelection 목록.
    원문 칸·번역창이 같이 쓴다. 색은 §6 '색'(테마 공통 `HL_COLOR`·`HL_TEXT`) — 261204-35: 현재 줄 목록 **뒤에** 붙여 칠이 위에 오게 한다.
    261204-9: `rows` 가 {줄: [(시작, 끝), …]} 이면 그 글자 범위만(원문 칸 — 고른 글만 칠함), 줄 모음이면 줄 전체(번역창)."""
    from viewer.widgets.text_panel import HL_COLOR, HL_TEXT
    out = []
    doc = edit.document()
    bg, fg = QColor(HL_COLOR), QColor(HL_TEXT)
    spans = rows if isinstance(rows, dict) else {int(i): None for i in (rows or ())}
    for i in sorted(spans):
        blk = doc.findBlockByNumber(int(i))
        if not blk.isValid() or blk.length() <= 1:
            continue
        n = blk.length() - 1
        for (a, b) in (spans[i] or [(0, n)]):
            a, b = max(0, min(int(a), n)), max(0, min(int(b), n))
            if b <= a:
                continue
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(bg)
            s.format.setForeground(fg)
            c = QTextCursor(blk)
            c.setPosition(blk.position() + a)
            c.setPosition(blk.position() + b, QTextCursor.MoveMode.KeepAnchor)
            s.cursor = c
            out.append(s)
    return out


def cur_line_color(w) -> QColor:
    """261203-3(텍스트 창 SOT §11.6): 현재 줄 바탕 — 원문 칸·번역창이 같은 색.
    261204-48(디자인 SOT §2.8.8): 본문 현재 줄과 같은 파랑 한 곳(`theme.CUR_LINE`) — 창 바탕이 밝으면 옅은 파랑, 어두우면 짙은 파랑."""
    from viewer.theme import cur_line_qcolor
    return cur_line_qcolor(w.palette().window().color().lightness() <= 128)
GLOSSARY_TTL_S = 60.0          # 단어장 용어를 다시 읽는 간격(사용자가 단어장을 고친 뒤 늦어도 이만큼 뒤 반영)


# 261205-18: 기다리지 않고 멈춘(shutdown(wait=False)) 번역 스레드·일꾼 참조 — 끝나면 스스로 빠진다
_ORPHAN_KEEP: list = []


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

    def submit(self, gen: int, pair: str, items: list, remember: bool = True):
        # 261203-15(SOT §11.8): remember=False(열기 암호 PDF)면 새 번역을 번역 기억 DB 에 남기지 않는다
        self._q.put((int(gen), str(pair), list(items), bool(remember)))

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
            try:
                if self._engine is not None:
                    self._engine.unload()                # 261204-1: 공용 모델 참조를 놓는다(SOT §11.2 '모델 하나')
                    if self._engine.memory is not None:
                        self._engine.memory.close()      # 이 스레드의 번역 기억 연결(SOT §11.8)
            except Exception:
                pass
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
                self._terms, self._terms_at = [], 0.0   # 261204-1(SOT §11.2): 단어장 용어도 — 다음 일에서 다시 읽는다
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
                        job = nxt if nxt[0] > job[0] else (job[0], job[1], job[2] + nxt[2], job[3] and nxt[3])
            except queue.Empty:
                pass
            gen, pair, items, remember = job
            if gen != self._gen:
                continue
            err = ""
            try:
                if self._engine is None:
                    self._engine = mt.Engine()
                self._engine.remember = remember
                if pair not in self._engine.loaded():
                    self.loading.emit(gen)
                terms = self._glossary()
                for it in items:
                    if gen != self._gen:
                        break
                    # 261211-93(PDF 번역·요약 SOT §7.1): 셋째 = 말투 (소설, 따옴표 안 시작) — 메인이 그 쪽 원문 줄로 셈한 것
                    st = it[2] if len(it) > 2 else None
                    self.rowDone.emit(gen, int(it[0]), mt.translate_styled(self._engine, it[1], pair, terms, st))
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
    statusChanged = pyqtSignal(str)     # 261203-5: 알림 글(모델 싣는 중·없음·실패, 없으면 '') — 텍스트 창 정보 줄에
    contentChanged = pyqtSignal()       # 261203-5(§11.7): 번역이 채워져 줄 높이가 바뀌었다 — 나란히면 원문 칸에 다시 맞춘다
    DIRS =(("auto", tr_noop("자동")), ("en-ko", tr_noop("영어 → 한국어")), ("ko-en", tr_noop("한국어 → 영어")))
    START_MS = 150          # 쪽을 바꾼 뒤 이만큼 기다렸다 시작(빨리 넘길 때 앞 쪽은 하지 않는다)
    EDIT_MS = 800           # 줄을 고친 뒤 이만큼 멈추면 그 줄만 다시

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[str] = []
        self._out: list[str] = []
        self._gen = 0
        self._remember = True     # 261203-15(SOT §11.8): 지금 문서의 번역을 번역 기억 DB 에 남기나(열기 암호 PDF 면 False)
        self._pair = ""
        self._cur = -1
        self._cur_n = 1                           # 261205-76(발표 SOT §6.8): 함께 칠할 줄 수
        self._dirty_rows: set = set()
        self._hl_rows: set = set()                # 261204-6(텍스트 창 SOT §6.1): 하이라이트 줄
        self._thread: _MtWorker | None = None     # 일꾼(QObject) — 스레드는 `_qthread`
        self._qthread: QThread | None = None
        self._keep: list = []                     # run_in_thread 참조 보존
        self._keep_working = False                # 261205-73(SOT §11.2 예외): 읽기가 쓰는 동안은 숨어도 번역

        # 261203-5(텍스트 창 SOT §11.1 방향·§11.5): 번역창 위 고르개·설명 줄을 없앴다 — 방향은 [번역 ▾] 메뉴가 고르고,
        #   알림(모델 싣는 중·없음·실패)은 `statusChanged` 로 텍스트 창 정보 줄에. 그래서 원문 칸과 같은 높이에서 시작한다.
        self._dir = "auto"
        self._row_fmt: list = []                  # 줄마다 (QFont, 줄간격 배수) — 원문 칸과 같은 스타일(§11.1 글꼴)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setAcceptRichText(False)
        self.view.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        # 261203-8(텍스트 창 SOT §11.1 품질, 사용자 지시 '내부번역~는 안보이게'): 본문 위 풍선 도움말은 글을 가려 두지 않는다
        self.view.viewport().installEventFilter(self)       # 261203-3: 줄 누름 → 현재 위치
        # 261203-5(§11.6): 다시 배치되면(폭·글꼴) 화면 줄 수가 바뀐다 — 현재 줄 바탕을 다시(끌어가지 않고)
        #   261204-1: 잇단 신호는 이벤트 한 바퀴 뒤 한 번으로 모은다(원문 칸 `_repaint_current_soon` 과 같은 길)
        self._repaint_pending = False
        self.view.document().documentLayout().documentSizeChanged.connect(lambda _s: self._repaint_soon())
        self._press = None
        from viewer.widgets.wheel_pager import ScrollLander
        self._lander = ScrollLander(self.view.verticalScrollBar(), stick_ms=None)   # 261203-4·261205-42(텍스트 창 SOT §4.1): 'end' 이면 채워지는 동안 끝에 붙어 있다(상한 없음)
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
        return self._dir

    def set_direction(self, key: str) -> None:
        """방향을 바꾼다 — 바뀌었으면 다시 번역(보일 때)."""
        key = key if key in dict(self.DIRS) else "auto"
        if key != self._dir:
            self._dir = key
            if self._rows:
                self.retranslate()

    def _set_status(self, text: str, kind: str = "") -> None:
        """알림 글과 그 종류(261205-57): '' 없음 · loading 모델 싣는 중 · engine·model 없음 · error 번역 실패.
        읽기(영상·음성 SOT §1.12)는 글이 아니라 종류로 가른다(다국어 SOT §5 글자로 분기 금지)."""
        self._status = str(text or "")
        self._status_kind = kind if self._status else ""
        self.statusChanged.emit(self._status)

    def status_text(self) -> str:
        return getattr(self, "_status", "")

    def status_kind(self) -> str:
        return getattr(self, "_status_kind", "")

    def set_row_formats(self, fmts) -> None:
        """261203-5(§11.1 글꼴): 줄마다 (QFont, 줄간격 배수) — 원문 칸과 같은 스타일을 번역창 블록에도."""
        self._row_fmt = list(fmts or [])
        self._apply_formats()

    def _apply_formats(self) -> None:
        doc = self.view.document()
        for i, fm in enumerate(self._row_fmt):
            blk = doc.findBlockByNumber(i)
            if not blk.isValid():
                break
            self._format_block(blk, fm, gray=(i < len(self._out) and self._out[i] == PENDING))

    def _format_block(self, blk, fm, gray: bool = False) -> None:
        font, ls = fm
        c = QTextCursor(blk)
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        f = QTextCharFormat()
        f.setFont(font)
        if gray:
            f.setForeground(QColor("#999"))
        c.setCharFormat(f)
        bf = c.blockFormat()
        bf.setLineHeight(float(ls) * 100.0, 1)        # 1 = ProportionalHeight(원문 칸과 같은 길)
        c.setBlockFormat(bf)

    def set_remember(self, on: bool) -> None:
        """261203-15(SOT §11.8): 지금 문서의 새 번역을 번역 기억에 남길지 — 열기 암호를 물은 PDF 면 False."""
        self._remember = bool(on)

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

    def set_current(self, i: int, reveal: bool = True, n: int = 1) -> None:
        """원문에서 고른 줄 — 번역 쪽 같은 블록을 칠하고(reveal 이면) 보이게. 나란히 보기는 서로 따라 스크롤(§11.7)이 맞추므로 reveal=False.
        261205-76(발표 SOT §6.8): n — 함께 칠할 줄 수(발표 읽기가 걸친 줄 전부). 텍스트 창은 늘 1."""
        self._cur = int(i)
        self._cur_n = max(1, int(n))
        self._paint_current(reveal=reveal)

    def set_keep_working(self, on: bool) -> None:
        """261205-73(SOT §11.2 예외, 발표 SOT §6.8): 읽기가 이 번역을 쓰는 동안은 숨어 있어도 번역을 시작·이어 한다.
        끄면 종전 규칙 — 숨어 있으면 하던 쪽 번역을 멈춘다."""
        on = bool(on)
        if on == self._keep_working:
            return
        self._keep_working = on
        if on:
            if any(o == PENDING for o in self._out):
                self._start.start()
        elif not self.isVisible():
            self._start.stop()
            if any(o == PENDING for o in self._out):
                self._gen += 1
                if self._thread is not None:
                    self._thread.set_gen(self._gen)

    def _live(self) -> bool:
        """번역을 돌려도 되나 — 보이거나, 읽기가 쓰는 중(261205-73)."""
        return self.isVisible() or self._keep_working

    def text_of(self, i: int) -> str:
        return self._out[i] if 0 <= i < len(self._out) else ""

    def retranslate(self) -> None:
        self._gen += 1
        if self._thread is not None:
            self._thread.set_gen(self._gen)
        self._dirty_rows.clear()
        self._out = [PENDING if t.strip() else "" for t in self._rows]
        self._render()
        if not self._live():
            return                     # 보일 때 시작한다(showEvent)
        self._start.start()

    def shutdown(self, wait: bool = True) -> None:
        """일꾼을 멈춘다. `wait=False`(261205-18, 발표 SOT §6.5 — 창을 닫을 때)면 메인이 기다리지 않고
        스레드·일꾼 참조를 모듈 보관 `_ORPHAN_KEEP` 으로 넘긴다 — 이 창이 지워져도 도는 QThread 가 GC 되지 않게,
        끝나면 스스로 빠진다. 앱 종료 때는 종전처럼 기다린다(응답성 SOT §4.4)."""
        w, self._thread = self._thread, None
        th, self._qthread = self._qthread, None
        if w is not None:
            w.set_gen(-1)
            w.stop()
        if th is None:
            return
        if not wait:
            try:
                running = th.isRunning()
            except RuntimeError:          # 이미 지워진 스레드
                return
            if running:
                held = list(self._keep)
                _ORPHAN_KEEP.extend(held)

                def _drop(_held=held):
                    for o in _held:
                        try:
                            _ORPHAN_KEEP.remove(o)
                        except ValueError:
                            pass
                th.finished.connect(_drop)
            return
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

    def _repaint_soon(self) -> None:
        if self._repaint_pending:
            return
        self._repaint_pending = True

        def _go():
            self._repaint_pending = False
            self._paint_current(reveal=False)
        QTimer.singleShot(0, _go)

    def showEvent(self, e):
        super().showEvent(e)
        if any(o == PENDING for o in self._out):
            self._start.start()                 # 남은 줄만 이어 한다(`_kick` 이 `…` 인 줄만 넘긴다)

    def hideEvent(self, e):
        """261204-1(텍스트 창 SOT §11.2): 숨으면([번역] 끔·다른 탭·오른쪽 창 닫음) 하던 쪽 번역도 멈춘다 — 세대를 올려
        일꾼이 다음 줄 경계에서 그만둔다. 끝난 줄은 그대로, 남은 줄은 `…` 로 두었다가 다시 보이면 이어 한다.
        창 최소화(저절로 오는 hide)는 멈추지 않는다."""
        super().hideEvent(e)
        if e.spontaneous() or self._keep_working:
            return                              # 261205-73: 읽기가 쓰는 동안은 숨어도 이어 한다
        self._start.stop()
        if not any(o == PENDING for o in self._out):
            return
        self._gen += 1
        if self._thread is not None:
            self._thread.set_gen(self._gen)
        self._set_status("")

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
            self._set_status(tr("번역 모델을 싣는 중…"), "loading")

    def _pick_pair(self) -> str:
        d = self.direction()
        if d in ("en-ko", "ko-en"):
            return d
        from viewer.study.offline_mt import detect_pair
        return detect_pair(self._rows) or "en-ko"

    def _check_ready(self, pair: str) -> bool:
        from viewer.study import offline_mt as mt
        if not mt.engine_importable():
            self._set_status(tr("번역 엔진이 없습니다 — 다시 설치해 주세요"), "engine")
            return False
        if not mt.model_ready(pair):
            self._set_status(tr("번역 모델이 없습니다 — 도구 › 구성요소 설치에서 번역 모델을 받을 수 있습니다"), "model")
            return False
        return True

    def _styles(self) -> list:
        """261211-93(PDF 번역·요약 SOT §7.1): 줄마다 말투 (소설, 따옴표 안 시작) — 이 쪽 원문 줄 전부로(정규식, 수 ms)."""
        from viewer.study.ko_style import row_styles
        return row_styles(self._rows)

    def _kick(self):
        if not self._live() or not self._rows:
            if not self._rows:
                self._set_status("")
            return
        self._pair = self._pick_pair()
        from viewer.study.offline_mt import needs_translation
        styles = self._styles()
        items = []
        for i, t in enumerate(self._rows):
            if self._out[i] != PENDING:
                continue                   # 261204-1: 이미 채운 줄은 다시 넘기지 않는다(숨었다 다시 보일 때 남은 줄만)
            if needs_translation(t, self._pair):
                items.append((i, t, styles[i]))
            else:
                self._out[i] = t           # 숫자·기호뿐이거나 이미 목표 언어 — 그대로
        self._render()
        if not items:
            self._set_status("")
            return
        if not self._check_ready(self._pair):
            return
        self._set_status("")                  # 261203-5: 진행은 회색 … 로 보인다 — 설명 줄 없음
        th = self._ensure_thread()
        th.set_gen(self._gen)
        th.submit(self._gen, self._pair, items, self._remember)

    def _kick_edits(self):
        rows, self._dirty_rows = sorted(self._dirty_rows), set()
        if not rows:
            return
        if not self._live() or not self._pair:
            # 261204-1: 숨은 동안 고친 줄은 `…` 로 두었다가 보일 때 이어 한다(종전에는 고친 것이 버려졌다)
            for i in rows:
                if 0 <= i < len(self._out) and self._rows[i].strip():
                    self._out[i] = PENDING
            self._render()
            if self._live():
                self._start.start()
            return
        from viewer.study.offline_mt import needs_translation
        styles = self._styles()
        items = [(i, self._rows[i], styles[i]) for i in rows if 0 <= i < len(self._rows)
                 and needs_translation(self._rows[i], self._pair)]
        for i in rows:
            if 0 <= i < len(self._out):
                self._out[i] = PENDING if any(it[0] == i for it in items) else self._rows[i]
        self._render()
        if items and self._check_ready(self._pair):
            self._ensure_thread().submit(self._gen, self._pair, items, self._remember)

    def _on_row(self, gen: int, i: int, text: str):
        if gen != self._gen or not (0 <= i < len(self._out)):
            return
        self._out[i] = text
        self._set_block(i, text)

    def _on_done(self, gen: int, err: str):
        if gen != self._gen:
            return
        if err == "model":
            self._set_status(tr("번역 모델이 없습니다 — 도구 › 구성요소 설치에서 번역 모델을 받을 수 있습니다"), "model")
        elif err == "engine":
            self._set_status(tr("번역 엔진이 없습니다 — 다시 설치해 주세요"), "engine")
        elif err:
            self._set_status(tr("번역하지 못했습니다 ({kind})").format(kind=err), "error")
        else:
            self._set_status("")              # 261203-5(사용자 지시): '내부 번역 · 방향' 설명 줄은 없앤다

    def _render(self):
        sb = self.view.verticalScrollBar()
        keep = sb.value()
        self.view.setPlainText(chr(10).join(self._out))
        doc = self.view.document()
        gray = QTextCharFormat()
        gray.setForeground(QColor("#999"))
        for i, o in enumerate(self._out):
            if o == PENDING and i >= len(self._row_fmt):
                blk = doc.findBlockByNumber(i)
                if blk.isValid():
                    c = QTextCursor(blk)
                    c.select(QTextCursor.SelectionType.BlockUnderCursor)
                    c.mergeCharFormat(gray)
        self._apply_formats()                 # 261203-5: 줄마다 원문 칸 스타일(대기 줄은 회색)
        sb.setValue(keep)
        self._paint_current(reveal=False)
        self._hold_land()
        self.contentChanged.emit()

    def _set_block(self, i: int, text: str):
        doc = self.view.document()
        blk = doc.findBlockByNumber(i)
        if not blk.isValid():
            return
        c = QTextCursor(blk)
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        c.insertText(text.replace(chr(10), " "), QTextCharFormat())
        if i < len(self._row_fmt):
            self._format_block(doc.findBlockByNumber(i), self._row_fmt[i])   # 261203-5: 그 줄 스타일
        self._paint_current(reveal=False)      # 번역이 채워질 때마다 현재 줄로 끌어가지 않는다(사용자가 굴린 자리를 지킨다)
        self._hold_land()
        self.contentChanged.emit()

    # ---------- 261203-4(텍스트 창 SOT §11.5): 번역만 보기의 쪽 넘김 뒤 자리 ----------
    def land(self, kind: str) -> None:
        """새 쪽 — 'top' 은 맨 위, 'end' 는 끝. 끝은 번역이 채워져 길어지는 동안 끝에 붙어 있는다(`release_land` 까지)."""
        self._lander.land(kind)

    def release_land(self) -> None:
        """사용자가 굴리거나 눌렀다 — 끝에 붙어 있기를 그만둔다."""
        self._lander.release()

    def _hold_land(self) -> None:
        self._lander.hold()                    # 내용을 바꾼 뒤(현재 줄 보이기가 옮겼어도) 끝에 다시 붙인다

    def set_cur_hidden(self, on: bool) -> None:
        """261211-90(영상·음성 SOT §1.12 '원문+번역문'): 읽기가 원문 문장을 읽는 동안은 현재 줄 바탕을 빼고 원문 칸에만 — 텍스트 창이 준다."""
        on = bool(on)
        if on == getattr(self, "_cur_hidden", False):
            return
        self._cur_hidden = on
        self._paint_current(reveal=False)

    def set_hl_rows(self, rows) -> None:
        """261204-6(텍스트 창 SOT §6.1): 칠할 줄(원문 줄 번호와 같다) — 텍스트 창이 준다."""
        rows = {int(i) for i in (rows or ())}
        if rows == getattr(self, "_hl_rows", set()):
            return
        self._hl_rows = rows
        self._paint_current(reveal=False)

    def _paint_current(self, reveal: bool = True):
        blk = self.view.document().findBlockByNumber(self._cur) if self._cur >= 0 else None
        # 261204-35(SOT §6.1, 사용자 결정 '노랑을 현재 줄 위에'): 현재 줄을 먼저, 하이라이트를 그 위에 — 지금 보는 줄에서도 칠이 보인다
        sels = []
        if blk is not None and not getattr(self, "_cur_hidden", False):   # 261211-90: 원문을 읽는 동안은 원문 칸에만
            for k in range(getattr(self, "_cur_n", 1)):              # 261205-76: 걸친 줄 전부(보통 1)
                sels += block_selections(self.view, self.view.document().findBlockByNumber(self._cur + k), cur_line_color(self))
        sels += hl_selections(self.view, getattr(self, "_hl_rows", ()))   # 261203-5: 블록의 모든 화면 줄
        if blk is not None and blk.isValid():
            # 보이게 — 커서를 옮기지 않고 그 블록 자리로 스크롤(현재 줄이 바뀔 때만 — 261203-4)
            r = self.view.document().documentLayout().blockBoundingRect(blk)
            sb = self.view.verticalScrollBar()
            top, h = sb.value(), self.view.viewport().height()
            if reveal and (r.top() < top or r.bottom() > top + h):
                sb.setValue(int(max(0, r.top() - h / 3)))
        self.view.setExtraSelections(sels)
