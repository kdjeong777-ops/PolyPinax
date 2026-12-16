# -*- coding: utf-8 -*-
"""변환·다듬기 창 — 그림으로 저장(바탕 지우기·흑백·색 바꾸기·가리기·밝기 대비·스캔처럼·여백) + (사진이면) 문서로.

사진 보기 SOT §4.46(261112-15) · 스크린샷 SOT §4.1(261112-16). 계산은 `viewer.image_tune` 한 곳, 미리보기·저장·복사는 모두 배경
(`ImageTuneWorker`, 응답성 SOT §4.4) — 설정을 바꾸면 `PREVIEW_DELAY_MS` 뒤 한 번, 늦게 온 옛 결과는 세대 토큰으로 버린다.
"""
from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout,
                             QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QRadioButton, QScrollArea,
                             QSlider, QToolButton, QVBoxLayout, QWidget)

from viewer import image_tune as it
from viewer.modal_util import run_menu
from viewer.i18n import tr
from viewer.widgets.color_bar import ColorBar


PREVIEW_W = 560          # 처음 열 때 미리보기 폭(화면이 좁으면 줄인다)
PREVIEW_MIN = 240        # 미리보기 최소 폭


class ImageTuneWorker(QObject):
    """함수 하나를 배경에서 — done(토큰, 결과, 오류 글)."""
    done = pyqtSignal(int, object, str)
    finished = pyqtSignal()

    def __init__(self, token: int, fn):
        super().__init__()
        self._token, self._fn = token, fn

    def run(self):
        try:
            res, err = self._fn(), ""
        except Exception as e:                       # noqa: BLE001
            res, err = None, str(e) or e.__class__.__name__
        self.done.emit(self._token, res, err)
        self.finished.emit()


def pil_to_qimage(im) -> QImage:
    im = im.convert("RGBA")
    data = im.tobytes("raw", "RGBA")
    return QImage(data, im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).copy()


class _Preview(QWidget):
    """체크무늬 바탕 위에 그림(맞춤). mode: '' · 'pick'(누른 자리) · 'rect'(네모 끌기). 좌표는 그림 비율 0~1."""
    clicked = pyqtSignal(float, float)
    rectDrawn = pyqtSignal(float, float, float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 300)
        self.setMouseTracking(True)
        self._img = QImage()
        self.mode = ""
        self._drag = None
        self._cur = None

    def set_image(self, img: QImage):
        self._img = img
        self.update()

    def _rect(self) -> QRectF:
        if self._img.isNull():
            return QRectF()
        W, H = self.width() - 8, self.height() - 8
        s = min(W / self._img.width(), H / self._img.height())
        w, h = self._img.width() * s, self._img.height() * s
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _norm(self, pos):
        r = self._rect()
        if r.isEmpty():
            return None
        x, y = (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()
        return (min(1.0, max(0.0, x)), min(1.0, max(0.0, y)))

    def paintEvent(self, _e):
        p = QPainter(self)
        r = self._rect()
        if not r.isEmpty():
            c1, c2, n = QColor(255, 255, 255), QColor(214, 214, 214), 10
            p.save()
            p.setClipRect(r)
            y = r.top()
            row = 0
            while y < r.bottom():
                x = r.left() + (n if row % 2 else 0)
                p.fillRect(QRectF(r.left(), y, r.width(), n), c1)
                while x < r.right():
                    p.fillRect(QRectF(x, y, n, n), c2)
                    x += 2 * n
                y += n
                row += 1
            p.restore()
            p.drawImage(r, self._img)
        if self._drag is not None and self._cur is not None:
            p.setPen(QPen(QColor(230, 80, 0), 2, Qt.PenStyle.DashLine))
            p.drawRect(QRectF(QPointF(*self._drag), QPointF(*self._cur)).normalized())
        p.end()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.mode:
            return
        if self.mode == "pick":
            n = self._norm(e.position())
            if n:
                self.clicked.emit(*n)
        elif self.mode == "rect":
            self._drag = (e.position().x(), e.position().y())
            self._cur = self._drag

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.CursorShape.CrossCursor if self.mode else Qt.CursorShape.ArrowCursor)
        if self._drag is not None:
            self._cur = (e.position().x(), e.position().y())
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is None:
            return
        a = self._norm(QPointF(*self._drag))
        b = self._norm(e.position())
        self._drag = self._cur = None
        self.update()
        if a and b and abs(a[0] - b[0]) > 0.005 and abs(a[1] - b[1]) > 0.005:
            self.rectDrawn.emit(a[0], a[1], b[0], b[1])


_THREADS: list = []                      # 변환·다듬기 창의 배경 일 — 창이 닫혀 지워져도 스레드가 끝날 때까지 붙잡는다(run_in_thread 가 끝나면 뺀다)

MASK_FIXED = ("#000000", "#ffffff", "#808080", "mosaic")   # 가리기 색 막대의 주요색(처음 차례) — SOT §4.46
MASK_USER_MAX = 6                                         # 사용자 색 — 오른쪽 칸 폭 안 한 줄(11단추 × 25px)
BAR_GAP = 24                                              # 아래 줄 [새 파일로 저장] 과 [닫기] 사이(디자인 SOT §2.22, 261207-23)
TUNE_SUFFIX = "_tune"                                     # [적용]·[클립보드로 복사] 가 임시 폴더에 쓰는 새 컷 PNG 이름 끝(스크린샷 SOT §4.1)
APPLY_EXTS = (".jpg", ".jpeg", ".png", ".webp")           # 사진 '다듬기' [적용] 이 같은 이름으로 쓰는 형식(사진 보기 SOT §4.46, 261207-31)
from viewer.photo_backup import BACKUP_DIRNAME            # noqa: E402 — 알림 글의 백업 폴더 이름(번역하지 않는다)


def _bold_title(box) -> None:
    """구역 제목만 굵게(디자인 SOT §2.23) — 스타일 글은 자식에게 물려주지 않아(Qt 기본) 안의 이름·단추 글자는 보통 굵기 그대로."""
    box.setObjectName("tune_section")
    box.setStyleSheet("QGroupBox#tune_section { font-weight: bold; }")


def _mosaic_icon():
    from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor
    pm = QPixmap(16, 16)
    pm.fill(QColor("#d0d0d0"))
    qp = QPainter(pm)
    for y in range(0, 16, 4):
        for x in range(0, 16, 4):
            if (x + y) // 4 % 2 == 0:
                qp.fillRect(x, y, 4, 4, QColor("#707070"))
    qp.end()
    return QIcon(pm)


class ImageTuneDialog(QDialog):
    """paths: 그림 파일들. kind 'photo'(사진 모드 '변환' — 문서로 묶음·원본 옆 저장) · 'shot'(스크린샷 '다듬기' — 다른 이름으로 저장).
    rots·crops: 사진의 보기 회전·보기 크롭. on_saved(src, dst): 새 파일 뒤(책갈피창 줄). doc_fn(fmt): '문서로' 단추.
    copy_fn(qimage, png_bytes): 클립보드(없으면 clipboard_util). can_save=False 면 저장 단추는 알림만(zip·휴대 장치).
    prefs: 설정의 `image_tune` 묶음 dict — 바탕 지우기 마지막 값(`bg_photo`·`bg_shot`)·가리기 색 막대 차례(`mask_bar`)를 여기에 쓴다.
    261207-23(스크린샷 SOT §4.1): apply_fn(pairs) — [적용]: [(원래 컷, 새 PNG)] 로 캡처창 컷을 갈아 끼우고 되돌리는 함수를 돌려준다
    (없으면 [적용] 숨김). added_fn(원래 컷, 새 PNG) — [클립보드로 복사] 뒤 원래 컷 오른쪽에 새 컷.
    261207-31(사진 보기 SOT §4.46): kind 'photo' 에 apply_fn 이 있으면 사진 '다듬기'(꾸미기 줄) — [적용] 은 원본 이름 그대로 쓰고
    원본은 백업(`photo_backup.replace_with`), apply_fn([(사진, 백업)]) 은 사이드카·화면을 맞추고 되돌리는 함수(또는 (함수, 알림))를 돌려준다.
    guard(켬) — 원본을 고치는 사진 작업 잠금(켤 때 False 면 하지 않는다, 끝나면 guard(False)). title — 창 제목을 바꿀 때."""

    def __init__(self, parent, paths, *, kind: str = "photo", rots=None, crops=None, on_saved=None, doc_fn=None,
                 copy_fn=None, can_save: bool = True, start_dir: str = "", prefs=None, apply_fn=None, added_fn=None,
                 guard=None, title: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title or (tr("변환") if kind == "photo" else tr("다듬기")))
        self._paths = [str(p) for p in paths]
        self._kind = kind
        self._rots, self._crops = dict(rots or {}), dict(crops or {})
        self._on_saved, self._doc_fn, self._copy_fn = on_saved, doc_fn, copy_fn
        self._apply_fn, self._added_fn = apply_fn, added_fn
        self._guard = guard
        self._orig = {}                          # 사진 [적용]: 사진 → 백업한 원본(다시 [적용] 은 이것을 읽는다, 261207-31)
        self._hold = False                       # 사진 [적용]·되돌리기가 도는 동안은 닫지 않는다(파일만 바뀌고 사이드카가 남지 않게)
        self._card = {p: p for p in self._paths}  # 원래 컷 → 지금 캡처창에 있는 그림([적용] 뒤 바뀜)
        self._undos = []                         # [적용] 이 돌려준 되돌리기 함수들(차례대로)
        self._can_save = can_save
        self._start_dir = start_dir
        self._prefs = prefs if prefs is not None else {}   # 설정 image_tune 묶음(부르는 쪽 dict — 바탕 지우기·가리기 색 막대 기억)
        self._p = it.default_params()
        self._masks = {}                         # 경로 → 가림 네모들(사진마다)
        self._small = {}                         # 경로 → 줄인 원본(PIL)
        self._idx = 0
        self._tok = 0
        self._keep = _THREADS                    # 배경 일은 창보다 오래 산다 — 모듈 목록(아래 _THREADS)
        self._mine = set()                       # 이 창이 띄운 일(busy)
        self._busy = False
        self._closed = False
        self.saved = []                          # [(원본, 새 파일)]
        self._last_preview = None                # 마지막 미리보기 결과(PIL) — 검사
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(it.PREVIEW_DELAY_MS)
        self._timer.timeout.connect(self._run_preview)
        self._build()
        self._changed()                          # 처음 고른 바탕 지우기(기억한 값)를 설정에 — 첫 미리보기부터
        self._built = True
        self._fit_size()
        self._show_path()

    # ── 화면 ────────────────────────────────────────
    def _build(self):
        outer = QVBoxLayout(self)
        root = QHBoxLayout()
        outer.addLayout(root, 1)
        left = QVBoxLayout()
        nav = QHBoxLayout()
        self.btn_prev, self.btn_next = QToolButton(), QToolButton()
        from viewer.widgets.icons import bind_theme_refresh, themed_icon   # 261128-10(디자인 SOT §4.8 ②): 파란 꺾쇠 ‹ ›(종전 ❮❯)
        bind_theme_refresh(self.btn_prev, lambda: (self.btn_prev.setIcon(themed_icon("chevron_left", accent=True, dpr=2.0)),
                                                   self.btn_next.setIcon(themed_icon("chevron_right", accent=True, dpr=2.0))))
        self.btn_prev.clicked.connect(lambda: self._step(-1)); self.btn_next.clicked.connect(lambda: self._step(1))
        self.lb_name = QLabel()
        nav.addWidget(self.btn_prev); nav.addWidget(self.lb_name, 1); nav.addWidget(self.btn_next)
        left.addLayout(nav)
        self.preview = _Preview()
        self.preview.clicked.connect(self._on_pick)
        self.preview.rectDrawn.connect(self._on_rect)
        left.addWidget(self.preview, 1)
        self.lb_hint = QLabel()
        self.lb_hint.setWordWrap(True)
        left.addWidget(self.lb_hint)
        root.addLayout(left, 1)                  # 남는 폭은 미리보기에(오른쪽 칸은 제 폭 — 디자인 SOT §2.22)

        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        # 261207-23(사진 보기 SOT §4.46 '형식'): 종전 맨 위 '그림으로 저장' 형식 칸은 없앰 — 형식은 [새 파일로 저장] 때 고른다
        # 종류별 구역 셋(사진 보기 SOT §4.46 '창 배치·기억', 디자인 SOT §2.23, 261113-4). 적용 차례는 image_tune.apply 그대로.
        # 261207-28(사용자 지시): 큰 제목 '꾸미기' 는 없애고 구역 제목(바탕 정리·색 고치기·밝기 보정)을 굵게 — _bold_title

        # ① 바탕 정리 — 바탕 지우기 · 가리기
        self.box_bg = QGroupBox(tr("바탕 정리"))
        f = QFormLayout(self.box_bg)
        bgw = QWidget(); bv = QVBoxLayout(bgw); bv.setContentsMargins(0, 0, 0, 0)
        self.rb_none, self.rb_thr, self.rb_col = QRadioButton(tr("없음")), QRadioButton(tr("밝은 바탕(문턱)")), QRadioButton(tr("누른 색"))
        self._bg_grp = QButtonGroup(self)
        for i, rb in enumerate((self.rb_none, self.rb_thr, self.rb_col)):
            self._bg_grp.addButton(rb, i)
        # 처음 한 번은 사진 '밝은 바탕'·스크린샷 '없음', 그 뒤로는 마지막 고른 값(따로 기억 — bg_photo·bg_shot)
        bg0 = str(self._prefs.get(self._bg_pref_key()) or ("threshold" if self._kind == "photo" else "none"))
        {"threshold": self.rb_thr, "color": self.rb_col}.get(bg0, self.rb_none).setChecked(True)
        rr = QHBoxLayout(); rr.addWidget(self.rb_none); rr.addWidget(self.rb_thr); rr.addWidget(self.rb_col); rr.addStretch(1)
        bv.addLayout(rr)
        tr_row = QHBoxLayout()
        self.cb_auto = QCheckBox(tr("자동")); self.cb_auto.setChecked(True)
        self.sl_thr = QSlider(Qt.Orientation.Horizontal); self.sl_thr.setRange(0, 255); self.sl_thr.setValue(200); self.sl_thr.setEnabled(False)
        tr_row.addWidget(self.cb_auto); tr_row.addWidget(self.sl_thr, 1)
        bv.addLayout(tr_row)
        cr = QHBoxLayout()
        self.btn_bg_pick = QPushButton(tr("바탕 누르기")); self.btn_bg_pick.setCheckable(True)
        self.btn_bg_pick.setToolTip(tr("누른 뒤 미리보기에서 지울 바탕을 누르세요 — 여러 번 누르면 더해집니다"))
        self.lb_bg = QLabel(); self.btn_bg_clear = QPushButton(tr("지우기"))
        cr.addWidget(self.btn_bg_pick); cr.addWidget(self.lb_bg, 1); cr.addWidget(self.btn_bg_clear)
        bv.addLayout(cr)
        tol = QHBoxLayout(); tol.addWidget(QLabel(tr("허용 범위")))
        self.sl_bg_tol = QSlider(Qt.Orientation.Horizontal); self.sl_bg_tol.setRange(0, 200); self.sl_bg_tol.setValue(it.TOL_DEFAULT)
        tol.addWidget(self.sl_bg_tol, 1)
        bv.addLayout(tol)
        self.cb_trim = QCheckBox(tr("빈 여백 자르기"))
        bv.addWidget(self.cb_trim)
        f.addRow(tr("바탕 지우기"), bgw)

        mw_ = QWidget(); mv = QVBoxLayout(mw_); mv.setContentsMargins(0, 0, 0, 0)
        mh = QHBoxLayout()
        self.btn_mask = QPushButton(tr("가릴 곳 끌기")); self.btn_mask.setCheckable(True)
        self.btn_mask_clear = QPushButton(tr("가림 지우기"))
        mh.addWidget(self.btn_mask); mh.addWidget(self.btn_mask_clear); mh.addStretch(1)
        mv.addLayout(mh)
        # 가리기 색 막대 — 검정·흰색·회색·모자이크 + 사용자가 고른 색, 끌어서 차례 바꿈(기억 mask_bar — 사진·스크린샷 같이)
        self.bar_mask = ColorBar(MASK_FIXED, order=self._prefs.get("mask_bar"), current="mosaic", user_max=MASK_USER_MAX,
                                 names={"#000000": tr("검정"), "#ffffff": tr("흰색"), "#808080": tr("회색"), "mosaic": tr("모자이크")},
                                 patterns={"mosaic": _mosaic_icon}, pick_title=tr("가릴 색"))
        self.bar_mask.picked.connect(self._changed)
        self.bar_mask.orderChanged.connect(lambda order: self._prefs.__setitem__("mask_bar", list(order)))
        mv.addWidget(self.bar_mask)
        f.addRow(tr("가리기"), mw_)
        sv.addWidget(self.box_bg)

        # ② 색 고치기 — 흑백 · 글씨·선 색 · 색 바꾸기
        self.box_color = QGroupBox(tr("색 고치기"))
        f = QFormLayout(self.box_color)
        self.cmb_gray = QComboBox()
        for k, t in (("none", tr("없음")), ("gray", tr("회색조")), ("bw", tr("흑백 (두 색)"))):
            self.cmb_gray.addItem(t, k)
        f.addRow(tr("흑백"), self.cmb_gray)

        self.cmb_ink = QComboBox()
        for k, t in (("", tr("그대로")), ("black", tr("검정")), ("blue", tr("파랑")), ("red", tr("빨강")), ("pick", tr("고른 색"))):   # 261205-43: 콤보 항목 끝 '…' 금지(디자인 SOT §2.7)
            self.cmb_ink.addItem(t, k)
        self._ink_hex = None
        f.addRow(tr("글씨·선 색"), self.cmb_ink)

        sw = QWidget(); sl = QVBoxLayout(sw); sl.setContentsMargins(0, 0, 0, 0)
        s1 = QHBoxLayout()
        self.btn_sw_pick = QPushButton(tr("바꿀 색 누르기")); self.btn_sw_pick.setCheckable(True)
        self.lb_sw_from = QLabel(); self.lb_sw_from.setFixedSize(28, 18)
        self.btn_sw_to = QPushButton(tr("새 색"))
        self.lb_sw_to = QLabel(); self.lb_sw_to.setFixedSize(28, 18)
        self.btn_sw_clear = QPushButton(tr("없애기"))
        for w_ in (self.btn_sw_pick, self.lb_sw_from, QLabel("→"), self.btn_sw_to, self.lb_sw_to):
            s1.addWidget(w_)
        s1.addStretch(1); s1.addWidget(self.btn_sw_clear)
        sl.addLayout(s1)
        s2 = QHBoxLayout(); s2.addWidget(QLabel(tr("허용 범위")))
        self.sl_sw_tol = QSlider(Qt.Orientation.Horizontal); self.sl_sw_tol.setRange(0, 200); self.sl_sw_tol.setValue(it.TOL_DEFAULT)
        s2.addWidget(self.sl_sw_tol, 1)
        sl.addLayout(s2)
        f.addRow(tr("색 바꾸기"), sw)
        sv.addWidget(self.box_color)

        # ③ 밝기 보정 — 문서 스캔처럼 · 밝기·대비
        self.box_tone = QGroupBox(tr("밝기 보정"))
        f = QFormLayout(self.box_tone)
        tw = QWidget(); tv = QVBoxLayout(tw); tv.setContentsMargins(0, 0, 0, 0)
        t1 = QHBoxLayout()
        self.cb_scan = QCheckBox(tr("문서 스캔처럼")); self.cb_level = QCheckBox(tr("밝기·대비 자동"))
        t1.addWidget(self.cb_scan); t1.addWidget(self.cb_level); t1.addStretch(1)
        tv.addLayout(t1)
        self.sl_bri, self.sl_con = QSlider(Qt.Orientation.Horizontal), QSlider(Qt.Orientation.Horizontal)
        for lab, s in ((tr("밝기"), self.sl_bri), (tr("대비"), self.sl_con)):
            s.setRange(-100, 100); s.setValue(0)
            row = QHBoxLayout(); row.addWidget(QLabel(lab)); row.addWidget(s, 1)
            tv.addLayout(row)
        f.addRow(tr("밝기·대비"), tw)
        sv.addWidget(self.box_tone)

        self.btn_save = QPushButton(tr("새 파일로 저장"))
        self.btn_copy = QPushButton(tr("클립보드로 복사"))
        self.btn_save.clicked.connect(self._save)
        self.btn_copy.clicked.connect(self._copy)

        self.doc_buttons = {}
        if self._kind == "photo" and self._doc_fn is not None:
            gd = QGroupBox(tr("문서로 (OCR 글)"))
            dh = QHBoxLayout(gd)
            b = QPushButton(tr("Word·HWPX·텍스트로"))
            b.setToolTip(tr("사진의 OCR 글로 문서를 만듭니다 — 형식은 다음 창에서 고릅니다"))
            b.clicked.connect(lambda _=False: self._doc(None))
            dh.addWidget(b)
            self.doc_buttons["doc"] = b
            dh.addStretch(1)
            sv.addWidget(gd)
        sv.addStretch(1)
        self.lb_status = QLabel()
        self.lb_status.setWordWrap(True)
        sv.addWidget(self.lb_status)
        self.btn_close = QPushButton(tr("닫기"))
        self.btn_close.clicked.connect(self.reject)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setWidget(side); sc.setFrameShape(QScrollArea.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)   # 가로 스크롤 금지 — 칸 폭을 내용에 맞춘다(261112-15 덧붙임)
        root.addWidget(sc, 0)
        self._side, self._sc = side, sc
        # 아래 단추 줄은 스크롤 칸 **밖** — 창이 낮아 오른쪽 칸이 세로로 넘쳐도 늘 보인다(디자인 SOT §2.22).
        # 261207-23(사용자 지시): 오른쪽에 [적용](스크린샷만) [클립보드로 복사] [새 파일로 저장], BAR_GAP 떼어 [닫기].
        #   [적용] = 캡처창 컷 갈아 끼우기, 창은 열어 둠 — 되돌리기는 왼쪽 끝 [적용 되돌리기](있을 때만, 디자인 SOT §2.7 ⑤)
        self.btn_apply = QPushButton(tr("적용"))
        self._apply_tip = (tr("다듬은 그림을 같은 이름으로 저장합니다 — 원본은 백업 폴더({dir})로 옮기고, 창은 열려 있습니다").format(dir=BACKUP_DIRNAME)
                           if self._kind == "photo" else tr("다듬은 그림으로 캡처창의 컷을 바꿉니다 — 창은 열려 있습니다"))
        self.btn_apply.setToolTip(self._apply_tip)
        self.btn_apply.clicked.connect(self._apply)
        self.btn_apply.setVisible(self._apply_fn is not None)
        self.btn_undo = QPushButton(tr("적용 되돌리기"))
        self.btn_undo.clicked.connect(self._undo_apply)
        self.btn_undo.setVisible(False)
        bar = QHBoxLayout()
        bar.addWidget(self.btn_undo); bar.addStretch(1)
        for b in (self.btn_apply, self.btn_copy, self.btn_save):
            bar.addWidget(b)
        bar.addSpacing(BAR_GAP); bar.addWidget(self.btn_close)
        for b in (self.btn_undo, self.btn_apply, self.btn_copy, self.btn_save, self.btn_close):
            b.setAutoDefault(False); b.setDefault(False)          # Enter 로 누르지 않는다(디자인 SOT §2.7 Enter 규칙)
        outer.addLayout(bar)
        self._bar = bar

        for g_ in (self.box_bg, self.box_color, self.box_tone):
            _bold_title(g_)
        for w_ in (self.cb_auto, self.cb_trim, self.cb_scan, self.cb_level):
            w_.toggled.connect(self._changed)
        self._bg_grp.idToggled.connect(lambda *_: self._changed())
        for s in (self.sl_thr, self.sl_bg_tol, self.sl_sw_tol, self.sl_bri, self.sl_con):
            s.valueChanged.connect(self._changed)
        self.cmb_gray.currentIndexChanged.connect(self._changed)
        self.cmb_ink.activated.connect(self._ink_chosen)
        self.btn_bg_clear.clicked.connect(self._bg_clear)
        self.btn_sw_to.clicked.connect(self._swap_to)
        self.btn_sw_clear.clicked.connect(self._swap_clear)
        self.btn_mask_clear.clicked.connect(self._mask_clear)
        for b, m in ((self.btn_bg_pick, "bg"), (self.btn_sw_pick, "swap"), (self.btn_mask, "mask")):
            b.toggled.connect(lambda on, mm=m: self._arm(mm, on))

    def _fit_size(self):
        """오른쪽 칸은 **제 폭(sizeHint) 그대로** — 가로 스크롤 없이 [닫기]까지 보이게. 창은 미리보기 `PREVIEW_W` 를 더한 크기,
        화면(사용 가능 영역)보다 크면 **미리보기부터** 줄인다(최소 `PREVIEW_MIN`). 높이는 오른쪽 칸 높이(넘치면 세로 스크롤만).
        디자인 SOT §2.22(261112-15 덧붙임 — 100% 배율에서 오른쪽 칸이 잘려 가로 막대가 생기고 [닫기]가 반쯤 가려졌다)."""
        from PyQt6.QtWidgets import QApplication
        side, sc = self._side, self._sc
        side.adjustSize()
        hint = side.sizeHint()
        bar = sc.verticalScrollBar().sizeHint().width()
        side_w = hint.width() + bar + 2 * sc.frameWidth() + 2
        sc.setMinimumWidth(side_w)
        lay = self.layout()
        m = lay.contentsMargins()
        extra_w = m.left() + m.right() + self._root_spacing()
        scr = self.screen() or QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr is not None else None
        max_w = int(avail.width() * 0.95) if avail is not None else 10 ** 6
        max_h = int(avail.height() * 0.9) if avail is not None else 10 ** 6
        pw = max(PREVIEW_MIN, min(PREVIEW_W, max_w - side_w - extra_w))
        self.preview.setMinimumSize(min(pw, 360), 240)
        w = min(max_w, side_w + extra_w + pw)
        bar_h = self._bar.sizeHint().height() + lay.spacing()
        h = min(max_h, max(hint.height() + bar_h + m.top() + m.bottom(), 560))
        self.resize(w, h)

    def _bg_pref_key(self) -> str:
        return "bg_photo" if self._kind == "photo" else "bg_shot"

    def _root_spacing(self) -> int:
        lay = self.layout().itemAt(0).layout()
        return max(0, lay.spacing()) if lay is not None else 6

    # ── 설정 ────────────────────────────────────────
    def params(self) -> dict:
        p = dict(self._p)
        p["masks"] = list(self._masks.get(self._cur_path(), []))
        return p

    def _cur_path(self) -> str:
        return self._paths[self._idx] if self._paths else ""

    def _changed(self, *_):
        p = self._p
        p["bg"] = ("none", "threshold", "color")[max(0, self._bg_grp.checkedId())]
        self.sl_thr.setEnabled(p["bg"] == "threshold" and not self.cb_auto.isChecked())
        p["threshold"] = None if self.cb_auto.isChecked() else int(self.sl_thr.value())
        p["bg_tol"] = int(self.sl_bg_tol.value())
        p["trim"] = self.cb_trim.isChecked()
        p["gray"] = self.cmb_gray.currentData()
        p["swap_tol"] = int(self.sl_sw_tol.value())
        p["scan"] = self.cb_scan.isChecked()
        p["auto_level"] = self.cb_level.isChecked()
        p["brightness"], p["contrast"] = int(self.sl_bri.value()), int(self.sl_con.value())
        p["mask_mode"] = self.bar_mask.current() or "mosaic"
        if p["bg"] != self._prefs.get(self._bg_pref_key()) and getattr(self, "_built", False):
            self._prefs[self._bg_pref_key()] = p["bg"]          # 마지막 고른 바탕 지우기(261113-4)
        self.cb_trim.setEnabled(p["bg"] != "none")
        self._sync_apply()
        self.lb_bg.setText(tr("{n}가지 색").format(n=len(p["bg_colors"])) if p["bg_colors"] else "")
        self._swatch(self.lb_sw_from, p["swap_from"]); self._swatch(self.lb_sw_to, p["swap_to"])
        self._timer.start()

    def _has_change(self) -> bool:
        """바꿀 설정이 있나 — 없으면 [적용] 을 끈다(디자인 SOT §2.7 '미리보기 → [적용]' ③)."""
        return not it.is_identity(self._p) or any(self._masks.values())

    def _apply_block(self) -> str:
        """사진 [적용] 을 할 수 없는 까닭(없으면 빈 글) — zip·휴대 장치, 같은 이름으로 쓸 수 없는 형식(사진 보기 SOT §4.46)."""
        if self._kind != "photo":
            return ""
        if not self._can_save:
            return tr("zip·휴대 장치 사진은 'PC 로 복사' 한 뒤 적용하세요.")
        if any(Path(p).suffix.lower() not in APPLY_EXTS for p in self._paths):
            return tr("JPEG·PNG·WebP 사진만 같은 이름으로 적용합니다 — [새 파일로 저장] 을 쓰세요.")
        return ""

    def _sync_apply(self):
        b = getattr(self, "btn_apply", None)
        if b is not None:
            why = self._apply_block()
            b.setEnabled(not self._busy and self._has_change() and not why)
            b.setToolTip(why or self._apply_tip)

    @staticmethod
    def _swatch(lab, hexcol):
        lab.setStyleSheet("background:%s;border:1px solid #888;" % hexcol if hexcol else "border:1px dashed #888;")

    def _ink_chosen(self, _i=0):
        k = self.cmb_ink.currentData()
        if k == "pick":
            c = QColorDialog.getColor(QColor(self._ink_hex or "#1030a0"), self, tr("글씨·선 색"))
            if c.isValid():
                self._ink_hex = c.name()
            if not self._ink_hex:
                self.cmb_ink.setCurrentIndex(0)
                k = ""
            self._p["ink"] = self._ink_hex if k == "pick" else None
        else:
            self._p["ink"] = k or None
        self._changed()

    def _arm(self, mode, on):
        for b, m in ((self.btn_bg_pick, "bg"), (self.btn_sw_pick, "swap"), (self.btn_mask, "mask")):
            if m != mode and on and b.isChecked():
                b.blockSignals(True); b.setChecked(False); b.blockSignals(False)
        self._arm_mode = mode if on else ""
        self.preview.mode = ("rect" if mode == "mask" else "pick") if on else ""
        hints = {"bg": tr("미리보기에서 지울 바탕을 누르세요."), "swap": tr("미리보기에서 바꿀 색을 누르세요."),
                 "mask": tr("미리보기에서 가릴 곳을 끌어 네모로 고르세요.")}
        self.lb_hint.setText(hints.get(mode, "") if on else "")

    def _on_pick(self, x, y):
        small = self._small.get(self._cur_path())
        mode = getattr(self, "_arm_mode", "")
        if small is None or mode not in ("bg", "swap"):
            return
        if mode == "bg":
            col = it.pick(small, self.params(), x, y, it.ST_BG)
            if col not in self._p["bg_colors"]:
                self._p["bg_colors"] = list(self._p["bg_colors"]) + [col]
            self.rb_col.setChecked(True)
        else:
            self._p["swap_from"] = it.pick(small, self.params(), x, y, it.ST_SWAP)
            if not self._p["swap_to"]:
                self._swap_to()
        self._changed()

    def _on_rect(self, x0, y0, x1, y1):
        self._masks.setdefault(self._cur_path(), []).append((x0, y0, x1, y1))
        self._changed()

    def _bg_clear(self):
        self._p["bg_colors"] = []
        self._changed()

    def _swap_to(self):
        c = QColorDialog.getColor(QColor(self._p["swap_to"] or "#ffffff"), self, tr("새 색"))
        if c.isValid():
            self._p["swap_to"] = c.name()
        self._changed()

    def _swap_clear(self):
        self._p["swap_from"] = self._p["swap_to"] = None
        self._changed()

    def _mask_clear(self):
        self._masks.pop(self._cur_path(), None)
        self._changed()

    def set_swap(self, src, dst):
        """검사·다른 길에서 색 바꾸기를 정한다."""
        self._p["swap_from"], self._p["swap_to"] = src, dst
        self._changed()

    # ── 미리보기 ────────────────────────────────────
    def _step(self, d):
        if not self._paths:
            return
        self._idx = (self._idx + d) % len(self._paths)
        self._show_path()

    def _show_path(self):
        n = len(self._paths)
        self.btn_prev.setVisible(n > 1); self.btn_next.setVisible(n > 1)
        path = self._cur_path()
        self.lb_name.setText(("%d/%d  " % (self._idx + 1, n) if n > 1 else "") + Path(path).name)
        if path and path not in self._small:
            rot, crop = self._rots.get(path, 0), self._crops.get(path)
            self._start(lambda p=path: it.preview_of(it.load_visible(p, rot, crop)), self._small_ready)
        else:
            self._run_preview()

    def _small_ready(self, res, err):
        if res is not None:
            self._small[self._cur_path()] = res
            self._run_preview()
        else:
            self.lb_status.setText(tr("그림을 열 수 없습니다.") + (" " + err if err else ""))

    def _run_preview(self):
        small = self._small.get(self._cur_path())
        if small is None:
            return
        p = self.params()
        self._start(lambda: it.apply(small, p), self._preview_ready)

    def _preview_ready(self, res, err):
        if res is None:
            self.lb_status.setText(err)
            return
        self._last_preview = res
        self.preview.set_image(pil_to_qimage(res))

    def _start(self, fn, cb):
        from viewer.workers import run_in_thread
        self._tok += 1
        tok = self._tok
        w = ImageTuneWorker(tok, fn)
        w.done.connect(lambda t, r, e, c=cb: c(r, e) if t == self._tok and self._alive() else None)
        self._track(w)
        run_in_thread(w, self._keep)

    def _start_job(self, fn, cb, always=None):
        """저장·복사 — 미리보기 토큰과 따로(미리보기가 새로 돌아도 버리지 않는다).
        `always` — 창이 지워졌어도 끝나면 부른다(사진 [적용] 의 잠금 풀기, 261207-31)."""
        from viewer.workers import run_in_thread
        w = ImageTuneWorker(-1, fn)
        w.done.connect(lambda _t, r, e: ((always() if always else None), self._job_done(cb, r, e)))
        self._track(w)
        run_in_thread(w, self._keep)

    def _track(self, w):
        k = id(w)
        self._mine.add(k)
        w.done.connect(lambda *_a, kk=k: self._mine.discard(kk))

    def _alive(self) -> bool:
        """창이 아직 살아 있나 — 닫혔거나(done) 위젯이 지워졌으면 늦게 온 결과를 버린다. 지워진 위젯을 만지면 슬롯 예외 →
        PyQt6 는 앱을 끈다(0xC0000409, 261113-4 검사 test_photo_tune_size 가 잡음)."""
        from PyQt6 import sip
        return not self._closed and not sip.isdeleted(self)

    def _job_done(self, cb, r, e):
        from PyQt6 import sip
        if sip.isdeleted(self):
            return                               # 창(위젯)이 이미 지워졌다 — 결과만 버린다(저장은 이미 끝났다)
        try:
            cb(r, e)
        except RuntimeError:
            pass

    def done(self, r):
        """닫힘 — 늦게 오는 미리보기는 버린다. 돌던 스레드는 모듈 목록에 남아 끝까지 돈다(261113-4: 창과 함께 QThread 가
        지워져 앱이 꺼졌다 — 0xC0000409, 응답성 SOT §4.4).
        사진 [적용]·되돌리기가 도는 동안(`_hold`)은 닫지 않는다 — 끝난 뒤 사이드카·화면을 맞추는 일이 이 창의 결과 처리에 있다."""
        if self._hold:
            self.lb_status.setText(tr("적용하는 중입니다 — 끝난 뒤 닫으세요."))
            return
        self._closed = True
        self._tok += 1
        self._timer.stop()
        super().done(r)

    def busy(self) -> bool:
        """배경 일(미리보기·저장·복사)이 남았나 — 검사가 기다릴 때 본다."""
        return bool(self._mine) or self._timer.isActive()

    # ── 저장·복사 ───────────────────────────────────
    def _full(self, path, p, key=None):
        """전체 해상도 결과 — `key` 는 보기 회전·크롭을 찾는 사진(사진 [적용] 을 다시 하면 `path` 는 백업한 원본)."""
        key = key or path
        im = it.apply(it.load_visible(path, self._rots.get(key, 0), self._crops.get(key)), p)
        if it.makes_alpha(p) and not it.has_content(im):
            raise ValueError(tr("남은 그림이 없습니다 — 바탕 지우기 문턱(허용 범위)을 낮추세요."))
        return im

    def _alpha_any(self) -> bool:
        return it.makes_alpha(self._p)

    def _formats(self):
        """[(키, 이름, 켜짐)] — 투명이 남는 설정이면 JPEG 은 꺼짐(사진 보기 SOT §4.46 '형식')."""
        alpha = self._alpha_any()
        return [(k, n, t or not alpha) for k, n, _e, t in it.FORMATS]

    def _ask_format(self):
        """261207-23: [새 파일로 저장] 아래 형식 메뉴(사진 '변환'·스크린샷 여러 장) — 고른 키, 안 고르면 None."""
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        for key, name, on in self._formats():
            a = menu.addAction(name)
            a.setData(key)
            a.setEnabled(on)
            if not on:
                a.setToolTip(tr("투명을 담지 못합니다"))
        menu.setToolTipsVisible(True)
        self._fmt_menu = menu                    # 검사가 실제 키로 고른다
        act = run_menu(menu, self.btn_save.mapToGlobal(self.btn_save.rect().bottomLeft()))
        self._fmt_menu = None
        return act.data() if act is not None else None

    def _targets(self, fmt=None):
        """(형식, [(원본, 새 경로)]) — 사진은 원본 옆 '<이름>_변환', 스크린샷 한 장은 다른 이름으로 저장 창(형식은 그 창의 파일
        형식 칸, 261207-23), 여러 장은 폴더. fmt 가 없으면(사진·여러 장) 형식 메뉴로 묻는다."""
        from viewer.pathutil import unique_path
        if self._kind != "photo" and len(self._paths) == 1:
            p = self._paths[0]
            flts = {"png": "PNG (*.png)", "webp": "WebP (*.webp)", "jpg": "JPEG (*.jpg *.jpeg)"}
            keys = [k for k, _n, on in self._formats() if on]
            dst, flt = QFileDialog.getSaveFileName(self, tr("사진으로 저장"), os.path.join(self._start_dir or "", Path(p).stem + ".png"),
                                                   ";;".join(flts[k] for k in keys), flts["png"])
            if not dst:
                return None, []
            low = dst.lower()
            by_ext = next((k for k in keys if low.endswith(it.ext_of(k)) or (k == "jpg" and low.endswith(".jpeg"))), None)
            fmt = by_ext or next((k for k in keys if flts[k] == flt), "png")
            if by_ext is None:
                dst += it.ext_of(fmt)
            return fmt, [(p, dst)]
        fmt = fmt or self._ask_format()
        if not fmt:
            return None, []
        ext = it.ext_of(fmt)
        if self._kind == "photo":
            return fmt, [(p, str(unique_path(Path(p).with_name(Path(p).stem + "_" + tr("변환") + ext)))) for p in self._paths]
        d = QFileDialog.getExistingDirectory(self, tr("사진으로 저장"), self._start_dir or "")
        if not d:
            return None, []
        return fmt, [(p, str(unique_path(Path(d) / (Path(p).stem + ext)))) for p in self._paths]

    def _save(self):
        if self._busy:
            return
        if not self._can_save:
            QMessageBox.information(self, self.windowTitle(), tr("zip·휴대 장치 사진은 'PC 로 복사' 한 뒤 저장하세요 — 클립보드로 복사는 됩니다."))
            return
        fmt, pairs = self._targets()
        if not pairs:
            return
        masks = dict(self._masks)
        base = dict(self._p)

        def job():
            out, bad = [], []
            for src, dst in pairs:
                p = dict(base, masks=list(masks.get(src, [])))
                try:
                    data = it.encode(self._full(src, p), fmt)
                    tmp = dst + ".polypix-tmp"
                    with open(tmp, "wb") as fh:
                        fh.write(data)
                    os.replace(tmp, dst)
                    out.append((src, dst))
                except Exception as e:               # noqa: BLE001
                    bad.append((src, str(e)))
            return out, bad
        self._set_busy(True, tr("저장하는 중…"))
        self._start_job(job, self._saved)

    def _saved(self, res, err):
        self._set_busy(False)
        out, bad = res if res else ([], [(self._cur_path(), err)])
        self.saved += out
        for s, d in out:
            if self._on_saved:
                try:
                    self._on_saved(s, d)
                except Exception:
                    pass
        msg = tr("새 파일 {n}장을 만들었습니다.").format(n=len(out)) if out else ""
        if bad:
            msg = (msg + " " if msg else "") + bad[0][1]
        self.lb_status.setText(msg)
        if self._start_dir is not None and out and self._kind == "shot":
            self._start_dir = str(Path(out[-1][1]).parent)

    @staticmethod
    def _tune_path(src) -> str:
        """[적용]·[클립보드로 복사] 의 새 컷 PNG — 원래 컷 옆(임시 폴더) `<이름>_tune.png`, 같은 이름이면 번호."""
        from viewer.pathutil import unique_path
        s = Path(src)
        stem = s.stem[:-len(TUNE_SUFFIX)] if s.stem.endswith(TUNE_SUFFIX) else s.stem
        return str(unique_path(s.with_name(stem + TUNE_SUFFIX + ".png")))

    @staticmethod
    def _write(dst, data):
        tmp = dst + ".polypix-tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dst)

    def _copy(self):
        if self._busy or not self._paths:
            return
        path, p = self._cur_path(), self.params()
        add = self._added_fn is not None

        def job():
            png = it.encode(self._full(path, p), "png")
            dst = None
            if add:                              # 261207-23: 원래 컷 오른쪽에 넣을 새 컷 파일(배경에서 씀)
                dst = self._tune_path(path)
                self._write(dst, png)
            return png, dst
        self._set_busy(True, tr("복사하는 중…"))
        self._start_job(job, lambda r, e, src=path: self._copied(r, e, src))

    def _copied(self, res, err, src=None):
        self._set_busy(False)
        png, dst = res if res else (None, None)
        if not png:
            self.lb_status.setText(err)
            return
        img = QImage.fromData(png, "PNG")
        if dst and self._added_fn is not None:
            try:
                self._added_fn(self._card.get(src, src), dst)
            except Exception:
                pass

        def done(ok):
            self.lb_status.setText(tr("클립보드에 복사했습니다(투명 PNG 포함).") if ok else tr("클립보드에 복사하지 못했습니다."))
        if self._copy_fn is not None:
            self._copy_fn(img, png, done)
        else:
            from viewer import clipboard_util
            clipboard_util.set_image(img, done, png=png)

    def _apply(self):
        """261207-23(스크린샷 SOT §4.1): 연 컷 모두(가림은 컷마다)를 다듬은 그림으로 — 새 PNG 를 배경에서 쓰고 캡처창 컷을 갈아
        끼운다. 늘 **원래 그림**에 지금 설정으로 다시 만든다(두 번 [적용] 해도 겹쳐 다듬지 않는다). 창은 열어 둔다."""
        if self._busy or not self._paths or self._apply_fn is None or not self._has_change() or self._apply_block():
            return
        photo = self._kind == "photo"
        if photo and not self._lock(True):
            return
        masks, base, paths, orig = dict(self._masks), dict(self._p), list(self._paths), dict(self._orig)

        def job():
            out, bad = [], []
            for src in paths:
                try:
                    p = dict(base, masks=list(masks.get(src, [])))
                    if photo:                    # 261207-31: 같은 이름·형식으로, 원본은 백업(다시 하면 백업한 원본에서)
                        from viewer import photo_backup
                        read, fmt = orig.get(src) or src, it.fmt_of_path(src)
                        data = it.encode(self._full(read, p, key=src), fmt, exif=self._exif_of(read) if fmt == "jpg" else None)
                        out.append((src, photo_backup.replace_with(src, data, backup=orig.get(src))))
                        continue
                    dst = self._tune_path(src)
                    self._write(dst, it.encode(self._full(src, p), "png"))
                    out.append((src, dst))
                except Exception as e:               # noqa: BLE001
                    bad.append((src, str(e)))
            return out, bad
        self._set_busy(True, tr("적용하는 중…"))
        self._start_job(job, self._applied, always=(lambda: self._lock(False)) if photo else None)

    def _lock(self, on: bool) -> bool:
        """사진 [적용]·되돌리기 — 원본을 고치는 사진 작업 잠금(guard)과 창 닫기 막음(`_hold`)을 함께."""
        if on:
            if self._guard is not None and not self._guard(True):
                return False
            self._hold = True
            return True
        self._hold = False
        if self._guard is not None:
            try:
                self._guard(False)
            except Exception:
                pass
        return True

    @staticmethod
    def _exif_of(path):
        """JPEG 원본의 촬영 정보(방향 1 — 화소는 세운다) — 없거나 못 읽으면 None(배경에서)."""
        try:
            from PIL import Image
            from viewer import photo_io
            with Image.open(str(path)) as im:
                return photo_io.upright_with_exif(im)[1]
        except Exception:
            return None

    def _applied(self, res, err):
        self._set_busy(False)
        out, bad = res if res else ([], [(self._cur_path(), err)])
        photo = self._kind == "photo"
        n, note = 0, ""
        if out:
            try:
                got = self._apply_fn([(self._card.get(s, s), d) for s, d in out])
            except Exception as e:               # noqa: BLE001
                got, bad = None, bad + [(s, str(e)) for s, _d in out]   # 갈아 끼우기 실패 = 그 컷들 모두 못 함
            else:
                undo, note = got if isinstance(got, tuple) else (got, "")
                first = not any(s in self._orig for s, _d in out)
                for s, d in out:
                    if photo:
                        self._orig.setdefault(s, d)      # 백업한 원본 — 사진은 이름이 그대로라 _card 는 두고
                    else:
                        self._card[s] = d
                n = len(out)
                if undo is not None and (first or not photo):   # 사진 되돌리기는 처음 [적용] 의 것 하나(백업도 한 벌)
                    self._undos.append(undo)
        self.btn_undo.setVisible(bool(self._undos))
        if photo:
            msg = (tr("사진 {n}장을 다듬은 그림으로 바꿨습니다 · 못 한 {m}장 — {err}").format(n=n, m=len(bad), err=bad[0][1]) if bad
                   else tr("사진 {n}장을 다듬은 그림으로 바꿨습니다 — 원본은 백업 폴더({dir})에 있습니다.").format(n=n, dir=BACKUP_DIRNAME) if n else "")
        elif bad:                                # 261207-26(디자인 SOT §2.7 ④): 바꾼 수·못 한 수를 한 번에
            msg = tr("캡처창 컷 {n}개를 바꿨습니다 · 못 한 {m}개 — {err}").format(n=n, m=len(bad), err=bad[0][1])
        else:
            msg = tr("캡처창 컷 {n}개를 바꿨습니다.").format(n=n) if n else ""
        self.lb_status.setText(msg + (" " + note if note and msg else ""))

    def _undo_apply(self):
        """[적용 되돌리기] — 이 창에서 한 [적용] 을 모두 거꾸로(원래 PNG·원본 PDF 메타로).
        사진(261207-31)은 배경에서 원본으로 되돌린 뒤(지금 파일은 휴지통) 되돌리는 함수(사이드카·화면)를 부른다."""
        if self._kind == "photo" and self._orig:
            if self._busy or not self._lock(True):
                return
            pairs = list(self._orig.items())

            def job():
                from send2trash import send2trash
                from viewer import photo_backup
                ok, bad = [], []
                for src, bk in pairs:
                    try:
                        photo_backup.restore_from_backup(src, bk, send2trash)
                        ok.append(src)
                    except Exception as e:           # noqa: BLE001
                        bad.append((src, str(e)))
                return ok, bad
            self._set_busy(True, tr("되돌리는 중…"))
            self._start_job(job, self._undone, always=lambda: self._lock(False))
            return
        while self._undos:
            try:
                self._undos.pop()()
            except Exception:
                pass
        self._card = {p: p for p in self._paths}
        self.btn_undo.setVisible(False)
        self.lb_status.setText(tr("캡처창 컷을 다듬기 전으로 되돌렸습니다."))

    def _undone(self, res, err):
        """사진 [적용 되돌리기] 끝(메인) — 되돌린 사진은 사이드카·화면도 [적용] 전으로."""
        self._set_busy(False)
        ok, bad = res if res else ([], [(self._cur_path(), err)])
        if ok:
            while self._undos:
                try:
                    self._undos.pop()()
                except Exception:
                    pass
            for s in ok:
                self._orig.pop(s, None)
        self.btn_undo.setVisible(bool(self._undos))
        if bad:
            self.lb_status.setText(tr("되돌리지 못했습니다 — {err}").format(err=bad[0][1]))
        else:
            self.lb_status.setText(tr("다듬기 전 원본으로 되돌렸습니다 — 바꾼 파일은 휴지통에 있습니다."))

    def _set_busy(self, on, text=""):
        self._busy = on
        self.btn_save.setEnabled(not on)
        self.btn_copy.setEnabled(not on)
        self._sync_apply()
        if text or not on:
            self.lb_status.setText(text)

    def _doc(self, key):
        fn = self._doc_fn
        self.accept()
        if fn is not None:
            QTimer.singleShot(0, fn)
