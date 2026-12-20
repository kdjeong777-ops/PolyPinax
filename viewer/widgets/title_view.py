# -*- coding: utf-8 -*-
"""본 화면 보기 탭 `타이틀 보기 ▾`(발표 SOT §6.11, 261211-192·-193) — 발표 창 없이도 타이틀을 띄우고, 전체 화면에 지금 무엇이 보이는지 알린다.

- `MainTitle` 보기 탭 단추가 쓰는 조종기. 열린 문서가 있으면 그 문서의 발표 위에, 없으면 `TitleStage`(타이틀만의 전체 화면 창) 위에 띄운다.
- `StageLight` 하단 왼쪽 안내(타이틀·본 뷰어·숨김)와 단추 깜박임. 깜박임은 본 창과 전체 화면이 서로 다른 모니터일 때만 돈다.
- `open_seminar` 스타일의 세미나 폴더를 책갈피창에 이름 순으로, 그 내용에 맞는 모드로(261211-202)."""
from __future__ import annotations

import os
import threading
import time

from PyQt6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMenu, QToolButton, QWidget

from viewer.i18n import tr
from viewer.widgets.pres_title import TitleControl, TitleCover

MSG_MS = 4000                                                  # 하단 안내를 가리는 임시 메시지를 두는 시간
KIND_LIMIT_S = 3.0                                             # 세미나 폴더 내용을 살피는 한도
BLINK_MS = 900                                                 # 깜박임 반 박자 — 느리고 은은하게
GLOW = (20, 86, 196)                                           # 디자인 SOT §2.5 '강조'


class TitleStage(QWidget):
    """문서 없이 타이틀만 보이는 전체 화면 창 — 겹이 닫히면 끝난다. `CoverControl`·`TitleControl` 이 발표 창에서 쓰는 것만 갖춘다."""
    closed = pyqtSignal()

    def __init__(self, mw):
        super().__init__(mw, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        from viewer import awake, video_cover
        from viewer.widgets.pres_cover import CoverControl
        from viewer.widgets.pres_timer import ToneEngine, merge_timer_cfg
        self.mw = mw
        self.setWindowTitle(tr("타이틀"))
        self.setStyleSheet("background:#000;")
        self._timer_cfg = merge_timer_cfg(mw._prefs.get("presentation_timer"))
        tone = mw.__dict__.get("_title_tone")                  # 종료 소리가 창보다 오래 나므로 본 창이 쥔다
        if tone is None:
            tone = mw.__dict__["_title_tone"] = ToneEngine()
        self._tone, self._alarm_muted, self._read_target = tone, False, None
        self._ptr_timer = QTimer(self)                         # 겹이 닫힐 때 발표 창의 포인터 타이머를 다시 거는 자리 — 여기서는 할 일 없음
        self._ptr_timer.setSingleShot(True)
        self._covers = CoverControl(self)
        self._covers.title = TitleControl(mw, self)
        self._covers.changed.connect(lambda: QTimer.singleShot(0, self._maybe_end))
        awake.follow(self)
        video_cover.follow(self)                               # 261211-197

    def _hide_topbar(self): pass
    def _auto_restart(self): pass
    def _apply_pointer(self): pass

    def open(self) -> None:
        home = self.mw.screen() or QApplication.primaryScreen()
        scr = home
        if self.mw._prefs.get("presentation_other_screen"):    # 띠 '본화면/다른 화면' 과 같은 기억(§6.1)
            scr = next((s for s in QApplication.screens() if s is not home), home)
        if scr is not None:
            self.setScreen(scr)
            self.setGeometry(scr.geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def _maybe_end(self) -> None:
        if self._covers.cover is None and self.isVisible():    # 항목을 바꿔 띄우는 중이면 새 겹이 있다
            self.close()

    def closeEvent(self, e):
        self._covers.close()
        super().closeEvent(e)
        self.closed.emit()


class MainTitle(TitleControl):
    """본 창의 타이틀 조종기 — 메뉴·관리 창은 발표 띠와 같고, 띄우는 곳만 고른다."""

    def __init__(self, mw):
        super().__init__(mw, mw)
        self.light = StageLight(mw)

    def window(self):
        """지금 떠 있는 전체 화면 창(발표 창 또는 타이틀만의 창)."""
        return self.mw.__dict__.get("_present") or self.mw.__dict__.get("_title_stage")

    def show_title(self, item: str | None = None, host=None) -> None:
        """단추 — 보이는 중이면 닫고, 아니면 띄운다. 메뉴에서 항목을 골랐으면 그것으로 바꿔 띄운다."""
        st = self.style()
        if st is not None and item:
            self.pick(st.name, item)
        w = self.window()
        if w is not None:
            c = w._covers.cover
            if c is not None:
                c.close_cover()
                if isinstance(c, TitleCover) and not item:
                    return
        if st is None or not self.item(st):
            self.manage()
            return
        if w is None and self.mw._present_source() is not None:
            self.mw._open_presentation()                       # 편집 중이면 여기서 묻는다 — '계속 편집' 이면 띄우지 않는다
            w = self.mw.__dict__.get("_present")
            if w is None:
                return
        if w is None:
            w = self.mw.__dict__["_title_stage"] = TitleStage(self.mw)
            w.closed.connect(lambda w=w: self._stage_closed(w))
            self.light.watch(w)
            w.open()
        if w._stage_cover.covered:                             # 다른 프로그램의 전체 화면에 덮여 있다 — 띄우라고 했으니 앞으로
            w.raise_()
            w.activateWindow()
        w._covers.title.show_title()

    def _stage_closed(self, w) -> None:
        if self.mw.__dict__.get("_title_stage") is w:
            self.mw.__dict__["_title_stage"] = None
        w.deleteLater()
        self.light.later()
        if self.mw.isVisible() and self.mw.__dict__.get("_present") is None and self.mw._present_source() is not None:
            QTimer.singleShot(0, self.mw._open_presentation)   # 타이틀이 떠 있는 동안 연 문서 — 그 문서의 발표로 잇는다(사용자 결정)


class _Glow(QWidget):
    """단추 위 옅은 빛 — 단추의 글·그림·여백을 건드리지 않는다."""

    def __init__(self, btn):
        super().__init__(btn)
        self.setObjectName("titleGlow")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(*GLOW, 200), 1.5))
        p.setBrush(QColor(*GLOW, 60))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4, 4)


class StageLight(QObject):
    """전체 화면에 무엇이 보이나 — 하단 왼쪽 안내 + 타이틀이면 단추 깜박임."""
    _EV = (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Move, QEvent.Type.WindowStateChange)

    def __init__(self, mw):
        super().__init__(mw)
        self.mw, self._later = mw, False
        self.box = QWidget()
        self.box.setObjectName("stageLight")
        h = QHBoxLayout(self.box)
        h.setContentsMargins(4, 0, 8, 0)
        h.setSpacing(4)
        self.icon, self.text = QLabel(), QLabel()
        h.addWidget(self.icon)
        h.addWidget(self.text)
        self.box.hide()
        mw.status.insertWidget(0, self.box)
        self.box.hide()
        self.timer = QTimer(self)
        self.timer.setInterval(BLINK_MS)
        self.timer.timeout.connect(self._tick)
        self._on, self._shown = False, ""
        # 임시 메시지는 왼쪽 칸을 가린다 — 시간 제한 없는 것('파일 로드: …')이 안내를 계속 덮지 않게
        self.msg = QTimer(self)
        self.msg.setSingleShot(True)
        self.msg.setInterval(MSG_MS)
        self.msg.timeout.connect(mw.status.clearMessage)
        mw.status.messageChanged.connect(self._message)
        mw.installEventFilter(self)

    def _message(self, text: str) -> None:
        if text and self._shown:
            self.msg.start()
        else:
            self.msg.stop()

    def watch(self, win) -> None:
        """전체 화면 창 하나 — 겹이 바뀌거나 창이 옮겨지거나 닫히면 다시 본다."""
        win.installEventFilter(self)
        win._covers.changed.connect(self.later)
        self.later()

    def eventFilter(self, _o, ev):
        if ev.type() in self._EV and (self._shown or self.window() is not None):
            self.later()
        return False

    def window(self):
        return self.mw.__dict__.get("_present") or self.mw.__dict__.get("_title_stage")

    def later(self) -> None:
        if not self._later:
            self._later = True
            QTimer.singleShot(0, self.sync)

    def state(self) -> str:
        """'title' · 'doc' · 'black' · ''(전체 화면 없음)."""
        w = self.window()
        if w is None or not w.isVisible():
            return ""
        c = w._covers.cover
        return "doc" if c is None else "title" if isinstance(c, TitleCover) else "black"

    def sync(self) -> None:
        self._later = False
        s = self.state()
        if s != self._shown:
            self._shown = s
            if s:
                from viewer.widgets.icons import themed_icon
                name, text = {"title": ("title_card", tr("전체 화면: 타이틀")), "doc": ("present", tr("전체 화면: 본 뷰어")),
                              "black": ("screen_off", tr("전체 화면: 숨김"))}[s]
                self.icon.setPixmap(themed_icon(name, size=16, dpr=2.0).pixmap(QSize(16, 16)))
                self.text.setText(text)
                self.mw.status.clearMessage()                  # 남아 있는 안내 글이 왼쪽 칸을 가리지 않게
            self.box.setVisible(bool(s))
            if not s:
                self.msg.stop()
        w = self.window()
        seen = (s == "title" and self.mw.isVisible() and not self.mw.isMinimized() and w.screen() is not self.mw.screen())
        if seen and not self.timer.isActive():
            self._on = False
            self._tick()
            self.timer.start()
        elif not seen and self.timer.isActive():
            self.timer.stop()
            self._glow(False)

    def _tick(self) -> None:
        self._on = not self._on
        self._glow(self._on)

    def _glow(self, on: bool) -> None:
        a = (self.mw.__dict__.get("_view_acts") or {}).get("title")
        for b in (a.associatedObjects() if a is not None else ()):
            if not isinstance(b, QToolButton):
                continue
            g = b.findChild(_Glow, options=Qt.FindChildOption.FindDirectChildrenOnly)
            if on and b.isVisible():
                g = g or _Glow(b)
                g.setGeometry(b.rect())
                g.show()
                g.raise_()
            elif g is not None:
                g.hide()


def install(mw, act: QAction) -> MainTitle:
    """보기 탭 `타이틀 보기 ▾` — 본체는 띄우기/닫기, ▾ 는 발표 띠와 같은 메뉴."""
    t = mw.__dict__["_title_main"] = MainTitle(mw)
    act.triggered.connect(lambda _=False: t.show_title())
    m = QMenu(mw)
    m.setObjectName("view_title_menu")
    m.aboutToShow.connect(lambda: t.fill_menu(m))
    act.setMenu(m)
    act.setProperty("ribbonSplit", True)
    return t


def attach(mw, pres) -> None:
    """발표 창이 생길 때 — 안내를 잇고, 타이틀이 닫히면 그사이 본 창에서 고른 문서로 넘어간다."""
    t = mw.__dict__.get("_title_main")
    if t is None:
        return
    stage = mw.__dict__.get("_title_stage")
    if stage is not None:                                      # 타이틀만의 창이 떠 있는데 F5 — 전체 화면은 하나만
        stage.close()
    t.light.watch(pres)
    pres.closed.connect(lambda _pg: t.light.later())
    seen = [None, None]                                        # 타이틀을 띄울 때 본 창의 문서 · 그 겹

    def changed():
        c = pres._covers.cover
        if isinstance(c, TitleCover):
            seen[:] = [mw.main_view.current_file() if mw.main_view else None, c]
        elif c is None and seen[1] is not None:
            was, seen[1] = seen[0], None
            QTimer.singleShot(0, lambda: _follow(mw, pres, was))
    pres._covers.changed.connect(changed)


def _follow(mw, pres, was) -> None:
    if mw.__dict__.get("_present") is not pres or not pres.isVisible() or pres._covers.cover is not None:
        return
    src = mw._present_source()
    from viewer.pathutil import norm_key
    if src is None or norm_key(src[0]) in (norm_key(was), norm_key(pres._path)):
        return
    if src[1] != bool(pres._photo):                            # 261211-202: 슬라이드쇼 위 타이틀 → PDF 를 골랐다 — 대신한다(§6.12)
        mw._open_presentation()
        return
    pres._switch_file(src[0], False)
    pg = mw.main_view.current_page()
    if pg:
        pres._go(pg)


# ── 세미나 폴더(261211-193) ─────────────────────────────────────────────
class _Probe(QObject):
    done = pyqtSignal(bool, str)


def open_seminar(mw, st) -> None:
    """스타일의 세미나 폴더를 책갈피창에 이름 순으로. 있는지는 배경에서 본다(끊긴 네트워크·USB 에서 서지 않게)."""
    p = st.seminar()
    if p is None:
        return
    from viewer import video_io
    pr, exts = _Probe(mw), tuple(video_io.pix_exts(video_io.video_on(mw._photo_prefs())))
    seq = mw.__dict__["_seminar_seq"] = mw.__dict__.get("_seminar_seq", 0) + 1

    def here():
        return bool(mw._photo_mode), str(mw.main_view.current_file() or "") if mw.main_view else ""
    was = here()

    def got(ok: bool, kind: str) -> None:
        pr.deleteLater()
        if seq != mw.__dict__["_seminar_seq"]:                 # 더 나중에 띄운 타이틀이 있다
            return
        if ok:
            _show_folder(mw, p, kind, here() != was)
        else:
            mw.status.showMessage(tr("세미나 폴더를 찾을 수 없습니다: {path}").format(path=p), 8000)
    pr.done.connect(got)

    def job():
        ok = os.path.isdir(p)
        kind = folder_kind(p, exts) if ok else ""
        try:
            pr.done.emit(ok, kind)
        except RuntimeError:                                   # 그사이 앱이 닫혔다
            pass
    threading.Thread(target=job, name="polypdf-title-seminar", daemon=True).start()


def folder_moved(mw, old, new) -> None:
    """앱 안에서 폴더 이름을 바꿨다(`folderRelocated`, 책갈피창·저장 SOT §4.7.14) — 세미나 폴더도 새 자리로. 쓰기는 배경(261211-204)."""
    from viewer import title_styles as TS
    t = mw.__dict__.get("_title_main")
    if t is None:
        return
    root = t.root()
    TS._MOVED.append((str(old), str(new)))
    threading.Thread(target=TS.follow_folders, args=(root,), daemon=True, name="title-follow").start()


def folder_kind(folder, photo_exts: tuple, limit_s: float = KIND_LIMIT_S) -> str:
    """폴더 내용 — PDF 가 하나라도 있으면 'pdf', 사진·동영상만이면 'photo', 둘 다 없으면 ''. 책갈피창 목록과 같은 길로 훑는다(배경에서 부른다)."""
    from viewer.pathutil import iter_pdfs
    end, kind = time.monotonic() + limit_s, ""
    for f in iter_pdfs(folder, lambda: time.monotonic() > end, exts=(".pdf",) + tuple(photo_exts)):
        if f.suffix.lower() == ".pdf":
            return "pdf"
        kind = "photo"
        if time.monotonic() > end:
            break
    return kind


def _show_folder(mw, folder, kind: str = "", moved: bool = False) -> None:
    """`moved` — 살피는 동안 사용자가 본 창에서 다른 일을 시작했다(모드를 끌고 가지 않는다)."""
    from viewer.pathutil import norm_key
    bt = mw.bookmark_tree
    photo = kind == "photo" and mw._photo_enabled()
    if kind and photo != bool(mw._photo_mode):
        if moved:
            return
        mw._set_photo_mode(photo, remember=False, load_last=False, other_folder=True)
        if bool(mw._photo_mode) != photo:                      # 저장 안 한 편집 — 사용자가 취소했다
            return
    if bt._root_dir is None or bt._is_file_mode() or bt.in_shot_list() or norm_key(bt._root_dir) != norm_key(folder):
        if not mw._leave_edit_guard(folder, keep_doc=True):    # 저장 안 한 편집 — 계속 편집(책갈피창·저장 SOT §4.7.33, 261211-214)
            return
        bt.load_folder(folder)                                 # 본문에 연 문서는 그대로(책갈피창만) — 폴더 모드로 바꾸는 길과 같다
        mw._on_view_mode_changed(True, str(folder))
        mw._touch_recent_folder(str(folder))
    bt.sort_name_once()
