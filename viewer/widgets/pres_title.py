# -*- coding: utf-8 -*-
"""발표 '타이틀'(발표 SOT §6.11, 261211-175) — 세미나 시작·휴식 화면으로 띄울 사진·PDF·동영상과 되풀이 음악.

`TitleCover` 겹(화살표로 넘김) · `TitleControl` 단추·메뉴·고른 것 · `TitleManageDialog` 스타일 관리. 저장은 `viewer/title_styles.py`."""
from __future__ import annotations

import os
import threading
from functools import partial
from pathlib import Path

from PyQt6.QtCore import QEventLoop, QObject, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout, QInputDialog, QLabel,
                             QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QToolButton, QVBoxLayout)

from viewer import title_styles as TS, video_warm
from viewer.i18n import tr
from viewer.modal_util import run_modal
from viewer.widgets.pres_cover import PresCover
from viewer.widgets.pres_title_sound import ItemList, SoundRow, fill_item_music, fill_sound_menu
from viewer.widgets.pres_title_time import TimeRow, TitleRuns, TitleTime, fill_time_menu


class TitleCover(PresCover):
    """타이틀 겹 — `start` 항목부터. 화살표는 쪽·항목을 넘기고 끝 뒤는 처음."""
    _img_ready = pyqtSignal(int, object)
    _pdf_ready = pyqtSignal(int, object)

    def __init__(self, host, on_closed, style: TS.Style, start: str, volume: float = 0.8, left=None, family: str = "", on_end=None):
        self._style, self._items = style, style.present()
        self._pages, self.time = [], None                      # 보여줄 쪽(0부터) · 남은 시간 글
        self._i = self._items.index(start) if start in self._items else 0
        self._page, self._token, self._volume = 0, 0, volume
        self._img = self._view = self._vitem = None
        self._pdf, self._wait, self._painter = None, None, None  # 보이는 PDF 이름 · 그 첫 그림을 기다리는 동안 쌓인 넘김(아니면 None) · 그리는 자식
        self._player = self._audio = self._music = self._mout = self._music_at = None
        self._note = ""
        super().__init__(host, on_closed)
        self._img_ready.connect(self._got_image)
        self._pdf_ready.connect(self._got_pdf)
        self._show(0)
        if left is not None:                                   # 261211-181: 남은 시간 — 그림·동영상 위
            t = style.timer()
            self.time = TitleTime(self, left, t["pos"], t["size"], family, on_end or (lambda: None))
            self.time.show()
            self.time.raise_()

    # ── 무엇을 보이나 ──
    def current(self) -> str:
        return self._items[self._i]

    def page(self) -> int:
        """지금 쪽(0부터, PDF 의 쪽 번호)."""
        return self._pages[self._page] if self._pages else 0

    def nav(self, step: int) -> bool:
        if self._wait is not None:                             # 쪽 수를 아직 모른다 — 첫 그림이 오면 그만큼 넘긴다
            self._wait += step
            return True
        if self._pdf and 0 <= self._page + step < len(self._pages):
            self._page += step
            self._render_pdf()
            return True
        if len(self._items) > 1:
            self._i = (self._i + step) % len(self._items)
            self._show(0 if step > 0 else -1)
        elif self._pdf and len(self._pages) > 1:               # 항목이 PDF 하나 — 끝 뒤는 처음 쪽
            self._page = 0 if step > 0 else len(self._pages) - 1
            self._render_pdf()
        return True

    def _show(self, page: int) -> None:
        self._token += 1
        self._sync_music()
        p = self._style.path(self.current())
        kind = TS.kind_of(p)
        from viewer import video_io
        cloud = video_io.is_cloud(p)
        if kind == "pdf" and not cloud:                        # 앞 화면을 둔 채 다른 프로세스에서 열고 그린다(261211-185)
            if self._player is not None:
                video_warm.hold(self._player); self._player.pause()   # 파일을 읽는 중(아직 재생 상태가 아님)이어도
            self._pdf, self._pages, self._page, self._wait = self.current(), [], page, 0
            self._render_pdf()
            return
        self._drop_item()
        if cloud:                                              # 받기를 기다리며 멈추지 않게 — §6.10 과 같이 안내만
            self._note = tr("클라우드에만 있는 파일 — {name}").format(name=p.name)
        elif kind == "video":
            self._start_video(p)
        else:
            tok, box = self._token, max(self._px().width(), self._px().height(), 640)
            threading.Thread(target=self._read, args=(tok, str(p), box), daemon=True).start()
        self.update()

    def _fail(self) -> None:
        self._note = tr("열 수 없는 파일 — {name}").format(name=self.current())
        self.update()

    def _px(self) -> QSize:
        return self.size() * self.devicePixelRatioF()

    def _read(self, tok: int, path: str, box: int) -> None:    # 배경
        try:
            from viewer.photo_io import read_scaled
            img = read_scaled(path, box, True)[0]
        except Exception:
            img = None
        try:
            self._img_ready.emit(tok, img)
        except RuntimeError:                                   # 겹이 이미 닫혔다
            pass

    def _got_image(self, tok: int, img) -> None:
        if tok != self._token:
            return
        if img is None or img.isNull():
            self._fail()
        else:
            self._img = img
            self.update()

    def _render_pdf(self) -> None:
        if self._painter is None:
            from viewer.title_pdf import PagePainter
            self._painter = PagePainter(self._deliver_pdf)
        s = self._px()
        self._painter.ask(self._token, self._style.path(self._pdf), self._style.pages(self._pdf), self._page, s.width(), s.height())

    def _deliver_pdf(self, tok: int, out) -> None:             # 배경
        if out is not None:
            pages, at, w, h, stride, px = out
            out = pages, at, QImage(px, w, h, stride, QImage.Format.Format_RGB888).copy() if w else None
        try:
            self._pdf_ready.emit(tok, out)
        except RuntimeError:                                   # 겹이 이미 닫혔다
            pass

    def _got_pdf(self, tok: int, out) -> None:
        if tok != self._token or not self._open:
            return
        steps, self._wait = self._wait or 0, None
        if self._view is not None or out is None:              # 첫 그림 — 앞 동영상을 이제 놓는다
            pdf = self._pdf if out is not None else None
            self._drop_item()
            self._pdf = pdf
        if out is not None:
            self._pages, at, self._img = out
            self._note = ""
            if not 0 <= self._page < len(self._pages):
                self._page = at
        if self._img is None:
            self._fail()
        self.update()
        for _ in range(min(abs(steps), 50)):
            self.nav(1 if steps > 0 else -1)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000000"))
        if self._note:
            p.setPen(QColor("#dddddd"))
            f = self.font(); f.setPixelSize(22); p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._note)
        elif self._img is not None:
            w, h = self._img.width(), self._img.height()
            k = min(self.width() / w, self.height() / h)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(QRectF((self.width() - w * k) / 2, (self.height() - h * k) / 2, w * k, h * k), self._img)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_video()
        if self._pdf:
            self._render_pdf()
        if self.time is not None:
            self.time.place()

    # ── 동영상·음악 ──
    def _make_player(self, path, sound: bool = True):
        from PyQt6.QtMultimedia import QMediaPlayer
        from viewer.video_player import audio_output
        p, a = QMediaPlayer(self), None
        if sound:
            a = audio_output(self)                             # 261211-185: 한 길(동영상 보기 SOT §6.1 — GIL 교착)
            a.setVolume(self._volume)
            p.setAudioOutput(a)
        p.setLoops(QMediaPlayer.Loops.Infinite)
        p.setSource(QUrl.fromLocalFile(str(path)))
        return p, a

    def set_volume(self, v: float) -> None:
        """소리 크기 — 나고 있는 소리에 바로(261211-199)."""
        self._volume = v
        for a in (self._audio, self._mout):
            if a is not None:
                a.setVolume(v)

    def _sync_music(self) -> None:
        """지금 항목의 음악으로 — 같은 파일이면 끊지 않고, 다르면 앞 것을 놓고 처음부터(261211-201)."""
        from viewer import video_io
        m = self._style.music_path(self.current())
        if m is not None and video_io.is_cloud(m):
            m = None
        if m == self._music_at:
            return
        self._drop_music()
        self._music_at = m
        if m is not None:
            self._music, self._mout = self._make_player(m)
            self._music.play()

    def _drop_music(self) -> None:
        if self._music is not None:
            from viewer.video_player import drop_player
            drop_player(self._music, self._mout)
        self._music = self._mout = self._music_at = None

    def _start_video(self, path) -> None:
        from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
        v = self._view = QGraphicsView(self)
        v.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        v.setStyleSheet("background:#000;border:none;")
        v.setFrameShape(QFrame.Shape.NoFrame)
        v.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for w in (v, v.viewport()):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        v.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc = QGraphicsScene(v)
        self._vitem = QGraphicsVideoItem()
        sc.addItem(self._vitem)
        v.setScene(sc)
        self._place_video()
        v.show()
        if self.time is not None:
            self.time.raise_()
        self._player, self._audio = self._make_player(path, self._music is None)   # 이 항목에 음악이 있으면 동영상 소리는 없다
        self._player.setVideoOutput(self._vitem)
        self._player.errorOccurred.connect(lambda *_a: self._video_failed())
        if self._audio is None:
            self._player.play()
        else:
            video_warm.play(self._player)                      # 261211-188(동영상 보기 SOT §6.1): 소리 장치가 열린 뒤에

    def _video_failed(self) -> None:
        if self._view is not None:
            self._view.hide()
        self._fail()

    def _place_video(self) -> None:
        if self._view is None:
            return
        self._view.setGeometry(self.rect())
        r = QRectF(0, 0, self.width(), self.height())
        self._view.setSceneRect(r)
        self._vitem.setSize(r.size())                          # 비율 유지(기본) — 칸에 맞춤

    def _drop_item(self) -> None:
        from viewer.video_player import drop_player
        self._img, self._note, self._pages = None, "", []
        self._pdf = self._wait = None
        if self._player is not None:
            drop_player(self._player, self._audio)             # stop() 을 부르지 않는다(동영상 보기 SOT §6.1)
            self._player = self._audio = None
        if self._view is not None:
            self._view.hide()
            self._view.deleteLater()
            self._view = self._vitem = None

    def release(self) -> None:
        self._token += 1
        if self._painter is not None:
            self._painter.close()
            self._painter = None
        if self.time is not None:
            self.time.stop()
        self._drop_item()
        self._drop_music()


class TitleControl(QObject):
    """띠 `타이틀 ▾`·우클릭 `타이틀 ▸`·Ctrl+1 이 쓰는 한 곳. 고른 스타일·항목은 설정 `presentation_title_pick`."""

    def __init__(self, mw, pres):
        super().__init__(pres)
        self.mw, self.pres = mw, pres
        self.runs = mw.__dict__.setdefault("_title_runs", TitleRuns())   # 발표를 나갔다 와도 이어지게 본 창에

    # ── 값 ──
    def root(self) -> Path:
        d = str(self.mw._prefs.get("presentation_title_dir") or "").strip()
        return Path(d) if d else TS.default_root()

    def set_root(self, d) -> None:
        self.mw._prefs["presentation_title_dir"] = "" if Path(d) == TS.default_root() else str(d)
        self.mw._save_settings_now()

    def _pick(self) -> dict:
        v = self.mw._prefs.get("presentation_title_pick")
        return v if isinstance(v, dict) else {}

    def pick(self, style: str, item: str = "") -> None:
        v = {"style": str(style), "item": str(item)}
        if v != self._pick():
            self.mw._prefs["presentation_title_pick"] = v
            self.mw._save_settings_now()

    def style(self) -> TS.Style | None:
        """지금 스타일 — 기억한 것, 없으면 첫 스타일."""
        n = str(self._pick().get("style") or "")
        st = TS.load(self.root() / n) if n and TS.clean_name(n) == n else None
        if st is None:
            for n in TS.names(self.root()):
                st = TS.load(self.root() / n)
                if st is not None:
                    break
        return st

    def item(self, st: TS.Style) -> str:
        """고른 항목 — 없으면 첫 항목, 하나도 없으면 빈 글."""
        have = st.present()
        n = str(self._pick().get("item") or "") if self._pick().get("style") == st.name else ""
        return n if n in have else (have[0] if have else "")

    # ── 하는 일 ──
    def show_title(self, item: str | None = None, host=None) -> None:
        st = self.style()
        if st is not None and item:
            self.pick(st.name, item)
        n = self.item(st) if st is not None else ""
        if not n:
            self.manage(host)
            return
        fam = str((self.pres._timer_cfg.get("font") or {}).get("family") or "")
        self.pres._covers.put(lambda h, done: TitleCover(h, done, st, n, self.volume(st), self.runs.start(st), fam, self._time_up), host)
        from viewer.widgets.title_view import open_seminar
        open_seminar(self.mw, st)                              # 261211-193: 세미나 폴더를 책갈피창에

    def set_timer(self, st: TS.Style, **kv) -> None:
        """남은 시간 값 — 바로 스타일에 저장. 방식·값을 다시 고르면 '분' 은 처음부터."""
        st.set_timer(**kv)
        if "mode" in kv or "minutes" in kv:
            self.runs.reset(st)
        self._save(st)

    # ── 소리 크기(261211-199) ──
    def level(self, st: TS.Style) -> int:
        """0~100 — 정한 적 없는 스타일은 동영상 소리 크기."""
        v = st.level()
        if v is None:
            try:
                v = int(round(max(0.0, min(1.0, float(self.mw._photo_prefs().get("video_volume", 0.8)))) * 100))
            except (AttributeError, TypeError, ValueError):
                v = 80
        return v

    def volume(self, st: TS.Style) -> float:
        return 0.0 if st.muted() else self.level(st) / 100.0

    def set_volume(self, st: TS.Style, level: int | None = None, mute: bool | None = None, save: bool = True) -> None:
        """떠 있는 타이틀에 바로. 막대를 끄는 동안은 `save=False`. 크기를 바꾸면 음소거가 풀린다."""
        st.set_volume(self.level(st) if level is None else level, False if level is not None else mute)
        for w in (self.mw.__dict__.get("_present"), self.mw.__dict__.get("_title_stage"), self.pres):
            c = getattr(getattr(w, "_covers", None), "cover", None)
            if isinstance(c, TitleCover) and c._style.folder == st.folder:
                c.set_volume(self.volume(st))
        if save:
            self._save(st)

    def _save(self, st: TS.Style) -> None:
        try:
            st.save()
        except OSError as e:
            QTimer.singleShot(0, partial(self._warn, tr("저장하지 못했습니다: {error}").format(error=e)))

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self.pres, tr("타이틀"), text)

    def _time_up(self) -> None:
        """0:00 — 발표 시간의 종료 알림 소리를 한 번 내고 타이틀을 닫는다(사용자 결정)."""
        if self.pres._stage_cover.defer(self._close_title):    # 261211-197: PPT 등이 덮고 있다 — 소리 없이, 다시 보일 때 닫는다
            return
        a = (self.pres._timer_cfg.get("alarm") or {}).get("end") or {}
        if not self.pres._alarm_muted and a.get("sound", "none") != "none":
            self.pres._tone.play(a.get("sound"), a.get("vol", 80))
        self._close_title()

    def _close_title(self) -> None:
        c = self.pres._covers.cover
        if isinstance(c, TitleCover):
            c.close_cover()

    def manage(self, host=None) -> None:
        run_modal(TitleManageDialog(self, host or self.pres))

    def fill_menu(self, menu) -> None:
        menu.clear()
        for m in menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly):   # clear() 는 하위 메뉴를 지우지 않는다
            m.setParent(None)
            m.deleteLater()
        st = self.style()
        if st is not None:
            cur = self.item(st)
            for n in st.present():
                a = menu.addAction(st.label(n).replace("&", "&&"))
                a.setData(n)
                a.setCheckable(True)
                a.setChecked(n == cur)
                # 메뉴가 다 닫힌 뒤 — 포커스가 겹에 남게
                a.triggered.connect(lambda _=False, n=n: QTimer.singleShot(0, partial(self.show_title, n)))
            if menu.actions():
                menu.addSeparator()
            sub = menu.addMenu(tr("남은 시간"))
            sub.setStyleSheet(menu.styleSheet())
            sub.setObjectName("pres_title_time")
            fill_time_menu(sub, self, st)
            sub.setEnabled(not st.read_only)
            sub = menu.addMenu(tr("소리"))                      # 261211-199
            sub.setStyleSheet(menu.styleSheet())
            sub.setObjectName("pres_title_sound")
            fill_sound_menu(sub, self, st)
            sub.setEnabled(not st.read_only)
            sub = menu.addMenu(tr("스타일"))
            sub.setStyleSheet(menu.styleSheet())
            sub.setObjectName("pres_title_styles")
            for n in TS.names(self.root()):
                a = sub.addAction(n.replace("&", "&&"))
                a.setCheckable(True)
                a.setChecked(n == st.name)
                a.triggered.connect(lambda _=False, n=n: self.pick(n))
        from viewer.widgets import pres_title_zip
        sub = menu.addMenu(tr("다른 컴퓨터로"))                  # 261211-194
        sub.setStyleSheet(menu.styleSheet())
        sub.setObjectName("pres_title_zip")
        pres_title_zip.fill(sub, self, st)
        a = menu.addAction(tr("타이틀 관리"))
        a.setObjectName("pres_title_manage")
        a.triggered.connect(lambda _=False: QTimer.singleShot(0, self.manage))


def attach(mw, pres) -> TitleControl:
    """발표 띠 '화면 숨기기' 오른쪽에 `타이틀 ▾` 를 놓고 Ctrl+1·우클릭 메뉴를 잇는다."""
    from viewer.widgets.icons import split_button, themed_icon
    from viewer.widgets.presentation import TB_SPLIT_CSS, _MENU_CSS
    t = TitleControl(mw, pres)
    b = QToolButton(pres._topbar)
    b.setObjectName("pres_title")
    split_button(b)
    b.setText(tr("타이틀"))
    b.setIcon(themed_icon("title_card", True, 18, dpr=2.0))
    b.setIconSize(QSize(18, 18))
    b.setToolTip(tr("타이틀 — 등록한 사진·PDF·동영상을 띄웁니다. 화살표로 넘기고, 아무 키나 누르거나 마우스를 누르면 원래 화면"))
    from viewer.widgets import key_hints
    key_hints.bind(b, fixed="Ctrl+1")
    b.setStyleSheet(TB_SPLIT_CSS)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda _=False: t.show_title())
    m = QMenu(b)
    m.setStyleSheet(_MENU_CSS)
    m.aboutToShow.connect(lambda: t.fill_menu(m))
    b.setMenu(m)
    row = pres._tb_row1
    row.insertWidget(row.indexOf(pres._tb_hide) + 1, b)
    pres._tb_title = b
    pres._covers.title = t
    return t


_THREADS: list = []                                            # 도는 일의 참조 — 창이 먼저 지워져도 스레드가 끝까지(끝나면 스스로 빠진다)


class _Job(QObject):
    """배경 일 하나(`workers.run_in_thread`) — 끝나면 `result`·`error`."""
    moved = pyqtSignal(int)
    finished = pyqtSignal()

    def __init__(self, fn):
        super().__init__()
        self._fn, self._stop = fn, threading.Event()
        self.result = self.error = None

    def cancel(self):
        self._stop.set()

    def run(self):
        last = [-1]

        def prog(done, total):
            v = int(done * 1000 / max(1, total))
            if v != last[0]:
                last[0] = v
                self.moved.emit(v)
        try:
            self.result = self._fn(prog, self._stop.is_set)
        except Exception as e:                                 # noqa: BLE001 — 부른 쪽이 알린다
            self.error = e
        self.finished.emit()


def run_job(parent, text: str, fn, title: str, wait_ms: int = 300):
    """배경에서 `fn(progress, cancelled)` — (결과, 오류). 취소면 오류가 `Cancelled`. 그동안 진행 창이 뜬다."""
    from viewer.widgets.progress_dialog import ProgressDialog
    from viewer.workers import run_in_thread
    pd = ProgressDialog(text, tr("취소"), 0, 1000, parent)
    pd.setWindowTitle(title)
    pd.setWindowModality(Qt.WindowModality.WindowModal)
    pd.setAutoClose(False); pd.setAutoReset(False)
    pd.setMinimumDuration(wait_ms)
    job, loop = _Job(fn), QEventLoop(parent)
    job.moved.connect(pd.setValue)
    pd.canceled.connect(job.cancel, Qt.ConnectionType.DirectConnection)   # 일 스레드는 바빠 줄 선 호출을 못 받는다
    job.finished.connect(loop.quit)
    try:
        run_in_thread(job, _THREADS)
        loop.exec()
    finally:
        pd.close()
        pd.deleteLater()
    return job.result, job.error


class TitleManageDialog(QDialog):
    """타이틀 관리 — 바꾼 것은 바로 스타일에 저장된다. 복사·휴지통은 배경(`_Job`)."""

    def __init__(self, ctl: TitleControl, parent=None):
        super().__init__(parent)
        self.ctl, self._busy, self.st = ctl, False, None
        self.setObjectName("presTitleManage")
        self.setWindowTitle(tr("타이틀 관리"))
        v = QVBoxLayout(self)

        def btn(text, slot, name):
            b = QPushButton(text)
            b.setObjectName(name)
            b.setAutoDefault(False); b.setDefault(False)
            b.clicked.connect(lambda _=False: slot())
            return b
        h = QHBoxLayout()
        h.addWidget(QLabel(tr("스타일")))
        self.cb = QComboBox(); self.cb.setMinimumWidth(220); self.cb.setObjectName("title_style")
        self.cb.activated.connect(lambda _i: self._load(self.cb.currentText()))
        h.addWidget(self.cb, 1)
        self.b_new = btn(tr("새 스타일"), self.new_style, "title_new")
        self.b_as = btn(tr("다른 이름으로 저장"), self.save_as, "title_save_as")
        self.b_ren = btn(tr("이름 변경"), self.rename, "title_rename")
        self.b_del = btn(tr("삭제"), self.delete_style, "title_delete")
        for b in (self.b_new, self.b_as, self.b_ren, self.b_del):
            h.addWidget(b)
        v.addLayout(h)
        self.lb_ro = QLabel(tr("더 새 버전에서 만든 스타일이라 고칠 수 없습니다. 띄우는 것은 됩니다."))
        self.lb_ro.setWordWrap(True)
        v.addWidget(self.lb_ro)

        v.addWidget(QLabel(tr("사진·PDF·동영상 — 위에서부터 차례대로 넘어갑니다.")))
        h = QHBoxLayout()
        self.ls = ItemList(self); self.ls.setObjectName("title_items"); self.ls.setMinimumSize(520, 220)
        self.ls.setEditTriggers(QListWidget.EditTrigger.DoubleClicked | QListWidget.EditTrigger.EditKeyPressed)   # 261211-180: 이름 고치기
        self.ls.itemChanged.connect(self._renamed)
        self.ls.currentRowChanged.connect(lambda _r: self._sync())
        self.ls.itemSelectionChanged.connect(self._sync)
        h.addWidget(self.ls, 1)
        c = QVBoxLayout()
        self.b_add = btn(tr("추가"), self.add_items, "title_add")
        self.b_rm = btn(tr("빼기"), self.remove_item, "title_remove")
        self.b_up = btn(tr("위로"), lambda: self.move_item(-1), "title_up")
        self.b_dn = btn(tr("아래로"), lambda: self.move_item(1), "title_down")
        self.b_pages = btn(tr("쪽 고르기"), self.pick_pages, "title_pages_pick")
        self.b_imus = btn(tr("음악"), lambda: None, "title_item_music_btn")   # 261211-201: 고른 항목들의 음악
        m = QMenu(self.b_imus)
        m.aboutToShow.connect(lambda: fill_item_music(m, self, self.ls.rows()))
        self.b_imus.setMenu(m)
        for b in (self.b_add, self.b_rm, self.b_up, self.b_dn, self.b_pages, self.b_imus):
            c.addWidget(b)
        c.addStretch(1)
        h.addLayout(c)
        v.addLayout(h, 1)
        self.lb_item = QLabel(); self.lb_item.setObjectName("title_item_info"); self.lb_item.setWordWrap(True)
        self.lb_item.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lb_item)

        h = QHBoxLayout()
        h.addWidget(QLabel(tr("스타일 음악")))
        self.lb_music = QLabel(); self.lb_music.setObjectName("title_music")
        h.addWidget(self.lb_music, 1)
        self.b_mus = btn(tr("고르기"), self.add_music, "title_music_pick")
        self.b_mus_rm = btn(tr("빼기"), self.remove_music, "title_music_remove")
        h.addWidget(self.b_mus); h.addWidget(self.b_mus_rm)
        v.addLayout(h)
        self.sound_row = SoundRow(self.ctl)                    # 261211-199
        v.addWidget(self.sound_row)
        self.time_row = TimeRow(self._put_time)                # 261211-181
        v.addWidget(self.time_row)
        h = QHBoxLayout()                                      # 261211-193
        h.addWidget(QLabel(tr("세미나 폴더")))
        self.lb_sem = QLabel(); self.lb_sem.setObjectName("title_seminar"); self.lb_sem.setWordWrap(True)
        self.lb_sem.setTextFormat(Qt.TextFormat.PlainText)
        self.lb_sem.setToolTip(tr("타이틀을 띄우면 책갈피창에 이 폴더의 파일을 이름 순으로 보입니다. 파일은 복사하지 않습니다."))
        h.addWidget(self.lb_sem, 1)
        self.b_sem = btn(tr("고르기"), self.pick_seminar, "title_seminar_pick")
        self.b_sem_rm = btn(tr("빼기"), lambda: self.put_seminar(None), "title_seminar_remove")
        h.addWidget(self.b_sem); h.addWidget(self.b_sem_rm)
        v.addLayout(h)
        h = QHBoxLayout()
        h.addWidget(QLabel(tr("저장 폴더")))
        self.lb_dir = QLabel(); self.lb_dir.setWordWrap(True); self.lb_dir.setObjectName("title_dir")
        self.lb_dir.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        h.addWidget(self.lb_dir, 1)
        h.addWidget(btn(tr("폴더 바꾸기"), self.change_dir, "title_dir_change"))
        h.addWidget(btn(tr("폴더 열기"), self.open_dir, "title_dir_open"))
        v.addLayout(h)
        lb = QLabel(tr("바꾼 것은 바로 저장됩니다. 자료는 저장 폴더로 복사되므로, 이 폴더를 다른 컴퓨터로 복사해 그대로 쓸 수 있습니다."))
        lb.setWordWrap(True)
        v.addWidget(lb)
        h = QHBoxLayout(); h.addStretch(1)
        h.addWidget(btn(tr("닫기"), self.accept, "title_close"))
        v.addLayout(h)
        st = ctl.style()
        self._load(st.name if st is not None else "")

    # ── 보이기 ──
    def _load(self, name: str) -> None:
        ns = TS.names(self.ctl.root())
        self.cb.clear()
        self.cb.addItems(ns)
        self.st = TS.load(self.ctl.root() / name) if name in ns else None
        if self.st is not None:
            self.cb.setCurrentText(self.st.name)
            if self.ctl._pick().get("style") != self.st.name:
                self.ctl.pick(self.st.name)
        else:
            self.cb.setCurrentIndex(-1)
        self.lb_dir.setText(str(self.ctl.root()))
        self.time_row.load(self.st, self.st is not None and not self.st.read_only)
        self.sound_row.load(self.st, self.st is not None and not self.st.read_only)
        self._fill()

    def _fill(self, row: int = 0) -> None:
        self.ls.blockSignals(True)                             # 채우는 동안 '이름 고침' 으로 보지 않게
        self.ls.clear()
        for n in (self.st.items if self.st is not None else []):
            ok, name = self.st.path(n).is_file(), self.st.label(n)
            it = QListWidgetItem(name if ok else tr("{name} (없음)").format(name=name))
            it.setToolTip(str(self.st.path(n)))
            if ok and not self.st.read_only:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
            self.ls.addItem(it)
        self.ls.blockSignals(False)
        if self.ls.count():
            self.ls.setCurrentRow(max(0, min(row, self.ls.count() - 1)))
        self._sync()

    def _sync(self) -> None:
        st, r = self.st, self.ls.currentRow()
        ed = st is None or not st.read_only
        self.lb_ro.setVisible(not ed)
        self.lb_music.setText((st.music if st is not None and st.music else tr("없음")))
        sem = st.seminar() if st is not None else None
        self.lb_sem.setText(str(sem) if sem is not None else tr("없음"))
        n = st.items[r] if st is not None and 0 <= r < len(st.items) else ""
        pdf = bool(n) and TS.kind_of(n) == "pdf"
        self.b_pages.setEnabled(pdf and ed and st.path(n).is_file())
        info = [tr("파일: {name}").format(name=n) if n else ""]
        if pdf:
            info.append(tr("보여줄 쪽: {pages}").format(pages=", ".join(map(str, st.pages(n)))) if st.pages(n) else tr("모든 쪽"))
        if n and TS.kind_of(n) == "video":
            info.append(tr("음악이 나므로 동영상 소리는 나지 않음") if st.music_path(n) else tr("동영상 소리가 남"))
        if n and ed:
            info.append(tr("이름은 두 번 누르거나 F2 로 고칩니다"))
        many = len(self.ls.rows()) > 1
        self.lb_item.setText(tr("{n}개 고름").format(n=len(self.ls.rows())) if many else " · ".join(x for x in info if x))
        self.b_pages.setEnabled(self.b_pages.isEnabled() and not many)
        self.ls.viewport().update()
        for b, on in ((self.b_as, st is not None and ed), (self.b_ren, st is not None and ed), (self.b_del, st is not None),
                      (self.b_add, ed), (self.b_mus, ed), (self.b_rm, ed and r >= 0), (self.b_up, ed and r > 0 and not many), (self.b_imus, ed and r >= 0 and self.ls.rows()),
                      (self.b_dn, ed and 0 <= r < self.ls.count() - 1 and not many), (self.b_mus_rm, ed and st is not None and bool(st.music)),
                      (self.b_sem, ed and st is not None), (self.b_sem_rm, ed and sem is not None)):
            b.setEnabled(bool(on))

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, tr("타이틀 관리"), text)

    def _save(self) -> bool:
        try:
            self.st.save()
            return True
        except OSError as e:
            self._warn(tr("저장하지 못했습니다: {error}").format(error=e))
            self.st = TS.load(self.st.folder) or self.st
            return False

    def _run(self, text: str, fn):
        """배경에서 `fn(progress, cancelled)` — (결과, 오류). 취소면 오류가 `Cancelled`."""
        self._busy = True
        self.setEnabled(False)                                 # 진행 창이 뜨기 전 0.3초에도 다른 단추를 누르지 못하게
        try:
            return run_job(self, text, fn, tr("타이틀 관리"))
        finally:
            self._busy = False
            self.setEnabled(True)

    def reject(self):
        if not self._busy:
            super().reject()

    def closeEvent(self, e):
        if self._busy:
            e.ignore()
        else:
            super().closeEvent(e)

    # ── 스타일 ──
    def _ask_name(self, title: str, text: str = "") -> str:
        """쓸 수 있는 새 이름 — 취소·쓸 수 없는 이름이면 빈 글."""
        s, ok = QInputDialog.getText(self, title, tr("스타일 이름:"), text=text)
        if not ok:
            return ""
        n = TS.clean_name(s)
        if not n:
            self._warn(tr("쓸 수 없는 이름입니다."))
            return ""
        if n.lower() != text.lower() and (self.ctl.root() / n).exists():
            self._warn(tr("같은 이름이 있습니다: {name}").format(name=n))
            return ""
        return n

    def _create(self, name: str) -> bool:
        try:
            self._load(TS.create(self.ctl.root(), name).name)
            return True
        except OSError as e:
            self._warn(tr("저장하지 못했습니다: {error}").format(error=e))
            return False

    def new_style(self) -> None:
        n = self._ask_name(tr("새 스타일"))
        if n:
            self._create(n)

    def save_as(self) -> None:
        n = self._ask_name(tr("다른 이름으로 저장"))
        if not n:
            return
        st = self.st
        new, err = self._run(tr("복사하는 중"), lambda pr, c: TS.copy_style(st, n, pr, c))
        if new is not None:
            self._load(new.name)
        elif not isinstance(err, TS.Cancelled):
            self._warn(tr("저장하지 못했습니다: {error}").format(error=err))

    def rename(self) -> None:
        n = self._ask_name(tr("이름 변경"), self.st.name)
        if not n or n == self.st.name:
            return
        item = self.ctl.item(self.st)
        try:
            new = TS.rename(self.st, n)
        except OSError as e:
            self._warn(tr("이름을 바꾸지 못했습니다: {error}").format(error=e))
            return
        self.ctl.runs.moved(self.st.folder, new.folder)
        self.ctl.pick(new.name, item)
        self._load(new.name)

    def delete_style(self) -> None:
        st = self.st
        box = QMessageBox(QMessageBox.Icon.Question, tr("스타일 삭제"),
                          tr("'{name}' 스타일과 그 안의 사본을 휴지통으로 보낼까요? 원본 파일은 그대로입니다.").format(name=st.name), parent=self)
        yes = box.addButton(tr("삭제"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        run_modal(box)
        if box.clickedButton() is not yes:
            return
        if self._trash([st.folder]):
            self.ctl.pick("")
            nxt = self.ctl.style()
            self._load(nxt.name if nxt is not None else "")

    def _trash(self, paths) -> bool:
        _r, err = self._run(tr("휴지통으로 보내는 중"), lambda _p, _c: TS.trash(paths))
        if err is not None:
            self._warn(tr("휴지통으로 보내지 못했습니다: {error}").format(error=err))
        return err is None

    # ── 항목·음악 ──
    def _import(self, files) -> list:
        """고른 파일을 지금 스타일로 복사 → 넣은 이름들. 스타일이 없으면 하나 만든다."""
        if self.st is None and not self._create(TS.free_name(self.ctl.root(), tr("타이틀 1"))):
            return []
        folder = self.st.folder
        res, err = self._run(tr("복사하는 중"), lambda pr, c: TS.import_files(folder, files, pr, c))
        if err is not None:
            if not isinstance(err, TS.Cancelled):
                self._warn(tr("저장하지 못했습니다: {error}").format(error=err))
            return []
        got, bad = res
        if bad:
            why = {"locked": tr("암호가 걸린 PDF 는 넣을 수 없습니다"), "error": tr("읽을 수 없습니다")}
            self._warn("\n".join("%s — %s" % (os.path.basename(f), why[w]) for f, w in bad))
        return got

    def add_items(self) -> None:
        from viewer.image_page import PHOTO_EXTS
        from viewer.video_io import VIDEO_EXTS
        pat = " ".join("*" + e for e in sorted(PHOTO_EXTS | VIDEO_EXTS | {".pdf"}))
        files, _f = QFileDialog.getOpenFileNames(self, tr("타이틀 자료 추가"), self.ctl.mw._dialog_start_dir(),
                                                 tr("사진·PDF·동영상") + " (%s)" % pat)
        files = [f for f in files if TS.kind_of(f)]
        got = self._import(files) if files else []
        new = [n for n in got if n not in self.st.items]
        if new:
            self.st.items += new
            for n in new:
                self.st.extra.pop(n, None)                     # 전에 같은 이름이던 항목의 이름·쪽을 물려받지 않게
            self._save()
            self._fill(self.st.items.index(new[0]) if new[0] in self.st.items else 0)
            for n in new:
                if TS.kind_of(n) == "pdf" and n in self.st.items:
                    self._ask_pages(n, False)

    # ── 세미나 폴더(261211-193) ──
    def pick_seminar(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("세미나 폴더"), str(self.st.seminar() or self.ctl.mw._dialog_start_dir()))
        if d:
            self.put_seminar(d)

    def put_seminar(self, folder) -> None:
        self.st.set_seminar(folder)
        self._save()
        self._sync()

    # ── 보여줄 쪽·이름·남은 시간(261211-180·-181) ──
    def pick_pages(self) -> None:
        r = self.ls.currentRow()
        if r >= 0:
            self._ask_pages(self.st.items[r], True)

    def _ask_pages(self, name: str, asked: bool) -> None:
        """쪽 고르기 창 — 추가할 때(`asked` 아님) 한 쪽 PDF 는 묻지 않는다."""
        from viewer.widgets.pres_title_pages import TitlePagesDialog
        p = self.st.path(name)
        count, _err = self._run(tr("쪽 수를 읽는 중"), lambda _p, _c: TS.pdf_pages(p))
        if not count:
            if asked:
                self._warn(tr("읽을 수 없습니다"))
            return
        if count < 2:
            if asked:
                QMessageBox.information(self, tr("보여줄 쪽 고르기"), tr("한 쪽뿐인 PDF 입니다."))
            return
        dlg = TitlePagesDialog(p, self.st.label(name), count, self.st.pages(name), self)
        if run_modal(dlg) == QDialog.DialogCode.Accepted:
            got = dlg.pages()
            self.st.set_pages(name, got if len(got) < count else [])
            self._save()
            self._sync()

    def _renamed(self, it) -> None:
        r = self.ls.row(it)
        if self.st is None or not 0 <= r < len(self.st.items):
            return
        n = self.st.items[r]
        self.st.set_label(n, it.text())
        self._save()
        if it.text() != self.st.label(n):                      # 빈 글이면 파일 이름으로
            self.ls.blockSignals(True)
            it.setText(self.st.label(n))
            self.ls.blockSignals(False)

    def _put_time(self, **kv) -> None:
        if self.st is not None:
            self.ctl.set_timer(self.st, **kv)
            self.time_row.sync(self.st)

    def _drop_file(self, name: str) -> None:
        """사본을 휴지통으로 — 항목·음악 어디서도 쓰지 않을 때만."""
        if not self.st.uses(name) and self.st.path(name).is_file():
            self._trash([self.st.path(name)])

    # ── 항목마다 음악(261211-201) ──
    def put_item_music(self, names, music) -> None:
        """None = 스타일 음악, 빈 글 = 음악 없음, 그 밖은 담긴 음악 이름."""
        old = {self.st.music_of(n) for n in names}
        for n in names:
            if n in self.st.items:
                self.st.set_music_of(n, music)
        if self._save():
            for m in sorted(x for x in old if x):
                self._drop_file(m)
        self._sync()

    def pick_item_music(self, names) -> None:
        f = self._ask_music()
        got = self._import([f]) if f else []
        if got:
            self.put_item_music(names, got[0])

    def _ask_music(self) -> str:
        f, _f = QFileDialog.getOpenFileName(self, tr("음악 고르기"), self.ctl.mw._dialog_start_dir(),
                                            tr("음악") + " (%s)" % " ".join("*" + e for e in sorted(TS.MUSIC_EXTS)))
        return f if f and Path(f).suffix.lower() in TS.MUSIC_EXTS else ""

    def remove_item(self) -> None:
        rows = self.ls.rows() or [self.ls.currentRow()]
        if rows[0] < 0:
            return
        gone = [self.st.items[r] for r in rows]
        gone += [m for m in dict.fromkeys(self.st.music_of(n) for n in gone) if m]      # 그 항목만 쓰던 음악도
        for r in reversed(rows):
            self.st.items.pop(r)
        if self._save():
            for n in gone:
                self._drop_file(n)
        self._fill(rows[0])

    def move_item(self, step: int) -> None:
        r = self.ls.currentRow()
        its = self.st.items
        if 0 <= r < len(its) and 0 <= r + step < len(its):
            its[r], its[r + step] = its[r + step], its[r]
            self._save()
            self._fill(r + step)

    def add_music(self) -> None:
        f = self._ask_music()
        got = self._import([f]) if f else []
        if got:
            old, self.st.music = self.st.music, got[0]
            if self._save() and old and old != got[0]:
                self._drop_file(old)
            self._sync()

    def remove_music(self) -> None:
        old, self.st.music = self.st.music, None
        if self._save() and old:
            self._drop_file(old)
        self._sync()

    # ── 폴더 ──
    def change_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("타이틀 저장 폴더"), str(self.ctl.root()))
        if d:
            self.ctl.set_root(d)
            st = self.ctl.style()
            self._load(st.name if st is not None else "")

    def open_dir(self) -> None:
        from PyQt6.QtGui import QDesktopServices
        r = self.ctl.root()
        try:
            r.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self._warn(tr("저장하지 못했습니다: {error}").format(error=e))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(r)))
