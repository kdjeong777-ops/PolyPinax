"""260905(발표 SOT §4.2): 발표 '보기 크롭 설정' — 크롭 4방향·홀짝 좌우 + 미리보기.

종전에는 `app.py` 안에서 즉석으로 조립하던 다이얼로그였다. 상·하 크롭 두 개일 때는
그럴 만했지만 4방향·홀짝·미리보기가 붙으면서 위젯이 열 개를 넘어 별도 모듈로 뺐다.

계약(호출부 = `PresentMixin._on_present_view_settings`):
  * 값은 **퍼센트 정수**(0~45)로 주고받는다. 저장은 호출부가 `PageMetaStore` 로 한다.
  * `renderer(page0, dpi) -> QPixmap` 은 **크롭 전** 픽스맵(회전은 반영)을 준다.
  * `preview_pages` 는 미리보기에 늘어놓을 쪽 목록. 좌우 2쪽 보기면 `[좌, 우]`(빈 칸은
    `None`), 아니면 `[현재쪽]`. **상하 2분할은 반영하지 않는다**(사용자 지정 §4.2.3).
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGroupBox,
    QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)
from viewer.i18n import tr

CROP_MAX = 45
PREVIEW_GAP_PX = 8          # 미리보기 펼침 간격
_RAW_TARGET_PX = 700        # 원본 픽스맵 캐시 목표 폭(스핀 조작 때 재렌더하지 않기 위함)
RAW_CACHE_MAX = 8           # 쪽 이동으로 캐시가 무한정 쌓이지 않게(§4.2.3)
AUTOFIT_MIN_GAIN_PX = 20    # 이만큼 못 넓히면 넓히지 않는다(되먹임 방지)
AUTOFIT_MAX_SCREEN = 0.92   # 화면 폭의 이 비율까지만 넓힌다
# 261205-72(발표 SOT §4.2.3.3): 여백 분석 — 최적 크롭
AUTO_SAMPLE_PAGES = 30      # 고루 고르는 쪽 수 상한
AUTO_WHITE = 245            # 이보다 어두우면 본문(page_crop.WHITE 와 같은 값)
AUTO_PAD_PCT = 1            # 본문 상자 바깥 여유 %
AUTO_RENDER_DPI = 30        # 재는 렌더 해상도(낮게 — 한 틱에 한 쪽)
AUTO_ASPECT_PAGES = 5       # 261205-79(§4.2.3.3 J3): 쪽 비율을 재는 쪽 수 — 첫 쪽(표지)을 뺀 잰 쪽 앞에서
_DARK = bytes(1 if v < AUTO_WHITE else 0 for v in range(256))


def content_margins(img):
    """한 쪽 그림(QImage)의 본문 바깥 여백 (위, 아래, 왼, 오른) % — 빈 쪽이면 None."""
    from PyQt6.QtGui import QImage
    if img is None or img.isNull():
        return None
    g = img.convertToFormat(QImage.Format.Format_Grayscale8)
    w, h, bpl = g.width(), g.height(), g.bytesPerLine()
    if w <= 0 or h <= 0:
        return None
    ptr = g.constBits()
    ptr.setsize(g.sizeInBytes())
    raw = bytes(ptr)
    top = bot = None
    left, right = w, -1
    for y in range(h):
        row = raw[y * bpl:y * bpl + w].translate(_DARK)
        x0 = row.find(1)
        if x0 < 0:
            continue
        if top is None:
            top = y
        bot = y
        left = min(left, x0)
        right = max(right, row.rfind(1))
    if top is None:
        return None
    return (100.0 * top / h, 100.0 * (h - 1 - bot) / h, 100.0 * left / w, 100.0 * (w - 1 - right) / w)


def _relax(a, b, give):
    """두 여백 a·b 를 합해 give % 만큼 줄인다(반씩, 한쪽이 0 이면 나머지를 다른 쪽에서)."""
    give = max(0.0, min(give, a + b))
    da = min(a, give / 2.0)
    db = min(b, give - da)
    da = min(a, give - db)
    return a - da, b - db


def page_aspect(aspects):
    """261205-79(§4.2.3.3, 점검 261205-75 J3 사용자 결정 '첫장은 표지 — 다른 페이지 몇 장'): 잰 쪽 [(page0, 폭/높이), …] →
    첫 쪽(page0 == 0)을 뺀 잰 순서 앞 AUTO_ASPECT_PAGES 쪽의 가운데 값. 잰 쪽이 첫 쪽뿐이면 그 쪽, 없으면 None."""
    vals = [float(a) for p, a in aspects if a and int(p) != 0][:AUTO_ASPECT_PAGES]
    if not vals:
        vals = [float(a) for _p, a in aspects if a][:1]
    if not vals:
        return None
    vals.sort()
    n = len(vals)
    return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0


def best_crop(boxes, oddeven=False, fit=None, aspect=None):
    """261205-72(§4.2.3.3): 쪽마다 잰 본문 여백 [(page0, (t,b,l,r)), …] → 최적 크롭.

    본문 상자(변마다 가장 작은 여백) − AUTO_PAD_PCT. 홀짝이면 좌·우는 홀수(1-based)·짝수 따로.
    fit = {"w", "h", "split", "overlap"} 와 쪽 비율 aspect(폭/높이)가 있으면 2분할 맞춤 — 반쪽(겹침 포함)과 화면 비율을
    견주어, 남는 축은 크롭을 되돌려(쪽 끝까지) 같은 배율로 화면을 더 채운다(본문은 자르지 않는다).
    반환 {t, b, l, r, odd:(l,r), even:(l,r), fill(0~1 또는 None), n}"""
    boxes = [(int(p), tuple(v)) for p, v in boxes if v is not None]
    if not boxes:
        return None

    def lo(vals):
        return max(0.0, min(vals) - AUTO_PAD_PCT)

    t = lo([v[0] for _p, v in boxes])
    b = lo([v[1] for _p, v in boxes])
    lr_all = (lo([v[2] for _p, v in boxes]), lo([v[3] for _p, v in boxes]))
    odd = [v for p, v in boxes if (p + 1) % 2]
    even = [v for p, v in boxes if not (p + 1) % 2]
    lr_odd = (lo([v[2] for v in odd]), lo([v[3] for v in odd])) if odd else lr_all
    lr_even = (lo([v[2] for v in even]), lo([v[3] for v in even])) if even else lr_all
    pairs = [lr_odd, lr_even] if oddeven else [lr_all]
    fill = None
    if fit and aspect and fit.get("w") and fit.get("h"):
        a = float(aspect)
        R = float(fit["w"]) / float(fit["h"])
        split = bool(fit.get("split")) and a <= 1.0          # 세로 쪽만 2분할 — 높이 ≥ 폭(§4 _page_is_split 과 같게, 261205-79)
        k = (0.5 + float(fit.get("overlap") or 0.0) / 2.0) if split else 1.0
        cws = [a * (1 - (l + r) / 100.0) for l, r in pairs]
        ch = 1 - (t + b) / 100.0
        # 위·아래 남음 — 가장 좁은 본문 폭에서도 배율이 줄지 않는 높이까지 되돌림
        vh_max = min(cws) / R
        if ch * k < vh_max:
            t, b = _relax(t, b, (vh_max / k - ch) * 100.0)
            ch = 1 - (t + b) / 100.0
        vh = ch * k
        # 좌·우 남음 — 쪽마다(홀짝) 그 높이에서 배율이 줄지 않는 폭까지 되돌림
        out = []
        for (l, r), cw in zip(pairs, cws):
            if cw < vh * R:
                l, r = _relax(l, r, (vh * R - cw) / a * 100.0)
            out.append((l, r))
        pairs = out
        cw = a * (1 - (pairs[0][0] + pairs[0][1]) / 100.0)
        s = min(R / cw, 1.0 / vh) if cw > 0 and vh > 0 else 0
        fill = min(1.0, (cw * s) * (vh * s) / R) if s else None

    def cap(v):
        return int(max(0, min(CROP_MAX, int(round(v)))))
    lr_odd, lr_even = (pairs[0], pairs[1]) if oddeven else (pairs[0], pairs[0])
    return {"t": cap(t), "b": cap(b), "l": cap(pairs[0][0]), "r": cap(pairs[0][1]),
            "odd": (cap(lr_odd[0]), cap(lr_odd[1])), "even": (cap(lr_even[0]), cap(lr_even[1])),
            "fill": fill, "n": len(boxes)}


def _crop4(v):
    seq = (list(v or []) + [0, 0, 0, 0])[:4]
    out = []
    for x in seq:
        try:
            out.append(max(0, min(CROP_MAX, int(round(float(x))))))
        except Exception:
            out.append(0)
    return tuple(out)


def _lr2(v):
    seq = (list(v or []) + [0, 0])[:2]
    out = []
    for x in seq:
        try:
            out.append(max(0, min(CROP_MAX, int(round(float(x))))))
        except Exception:
            out.append(0)
    return tuple(out)


class ViewSettingsDialog(QDialog):
    def __init__(self, *, page_no, global_crop, page_crop, has_page_crop,
                 oddeven, preview_pages, renderer, parent=None,
                 pages_for=None, step=None, page_crop_of=None, page_count=None, fit=None):
        """pages_for(page0)->[쪽…] / step(page0, ±1)->page0|None 은 발표창이 준다.

        둘 다 없으면 쪽 이동 버튼은 비활성이고 `preview_pages` 만 보여 준다.
        page_crop_of(page0)->(t,b,l,r)|None 은 **저장된** 개별 크롭을 알려 준다(§4.2.3.1).
        261205-72(§4.2.3.3): page_count = 파일 쪽 수(여백 분석·홀짝 쌍), fit = {"w","h","split","overlap"} 발표 화면(2분할 맞춤)."""
        super().__init__(parent)
        self.setWindowTitle(tr("보기 크롭 설정"))      # 261211-40(발표 SOT §6.9): 여는 메뉴 항목과 같은 이름
        self._renderer = renderer
        self._preview_pages = list(preview_pages or [])
        self._page0 = int(page_no) - 1
        self._cur = self._page0         # 미리보기가 보고 있는 쪽 = 개별 크롭 편집 대상
        self._pages_for = pages_for
        self._step_fn = step
        self._page_crop_of = page_crop_of
        self._page_overrides = {}       # {page0: (t,b,l,r)} — '적용'으로 고정한 쪽(§4.2.3.1)
        self._page_clears = set()       # 체크를 꺼서 개별 크롭을 지울 쪽
        self._had_page_crop = bool(has_page_crop)
        self._raw = {}                  # {page0: QPixmap} — 원본 1회 렌더 캐시(최근 RAW_CACHE_MAX)
        self._reset = False
        self._autofit_busy = False
        self._autofit_left = 3          # 되먹임 방지 — 다이얼로그당 최대 3회만 넓힌다
        self._page_count = int(page_count) if page_count else None
        self._fit = dict(fit) if fit else None
        self._img = {}                  # {page0: QImage} — 미리보기 캔버스용(원본 캐시와 같이 버림)
        self._canvas_pages = []         # 칸마다 보이는 쪽(없으면 None)
        self._auto = None               # 여백 분석 진행 {"todo": [...], "boxes": [...], "aspect": float}

        root = QHBoxLayout(self)
        left = QVBoxLayout()
        left.setSpacing(8)
        root.addLayout(left, 0)

        g = _crop4(global_crop)
        p = _crop4(page_crop)
        oe_on, oe_odd, oe_even = oddeven if oddeven else (False, (0, 0), (0, 0))

        left.addWidget(QLabel(tr("페이지 가장자리를 잘라 본문을 크게 봅니다(%).\n"
                              "자른 만큼 실제 발표 화면에서 확대됩니다.")))

        grp_g = QGroupBox(tr("크롭 — 전체 페이지(전역)"))
        gf = QFormLayout(grp_g)
        self.sp_gt, self.sp_gb = self._spin(g[0]), self._spin(g[1])
        self.sp_gl, self.sp_gr = self._spin(g[2]), self._spin(g[3])
        gf.addRow(tr("상단:"), self.sp_gt)
        gf.addRow(tr("하단:"), self.sp_gb)
        gf.addRow(tr("좌측:"), self.sp_gl)
        gf.addRow(tr("우측:"), self.sp_gr)
        # 261205-72(§4.2.3.3): 여백 분석 — 값만 채우고 저장은 [확인] 때
        self.btn_auto = QPushButton(tr("여백 분석해 최적 크롭"))
        self.btn_auto.setToolTip(tr("파일의 쪽을 고루 골라 흰 여백을 재고, 모든 쪽 본문이 들어가는 크롭으로 채웁니다.\n"
                                    "상하 2분할이면 중앙 겹침을 넣어 화면을 더 채우도록 맞춥니다. 저장은 [확인] 때."))
        self.btn_auto.clicked.connect(self._auto_start)
        gf.addRow(self.btn_auto)
        self.lbl_auto = QLabel("")
        self.lbl_auto.setWordWrap(True)
        gf.addRow(self.lbl_auto)
        left.addWidget(grp_g)

        grp_oe = QGroupBox(tr("홀수/짝수 페이지 좌·우 크롭 달리하기"))
        of = QFormLayout(grp_oe)
        self.chk_oe = QCheckBox(tr("쪽번호 홀/짝에 따라 좌·우를 따로 적용"))
        self.chk_oe.setToolTip(tr("스캔본의 제본 여백처럼 쪽마다 여백이 좌우로 번갈아 생길 때 씁니다.\n"
                               "판정 기준은 PDF 쪽번호(1부터)이며, 맞쪽 빈 페이지와 무관합니다."))
        self.chk_oe.setChecked(bool(oe_on))
        of.addRow(self.chk_oe)
        self.sp_ol, self.sp_or = self._spin(oe_odd[0]), self._spin(oe_odd[1])
        self.sp_el, self.sp_er = self._spin(oe_even[0]), self._spin(oe_even[1])
        of.addRow(tr("홀수쪽 좌측:"), self.sp_ol)
        of.addRow(tr("홀수쪽 우측:"), self.sp_or)
        of.addRow(tr("짝수쪽 좌측:"), self.sp_el)
        of.addRow(tr("짝수쪽 우측:"), self.sp_er)
        left.addWidget(grp_oe)

        self.grp_page = QGroupBox(tr('크롭 — 개별 쪽 (p.{page_no})').format(page_no=int(page_no)))
        grp_p = self.grp_page
        pf = QFormLayout(grp_p)
        # 261205-3(디자인 SOT §2.25 R3): [적용] 단추 없앰 — 체크하면 지금 쪽에 바로 고정, 체크한 동안 값을 고치면 바로 반영.
        #   체크는 '지금 쪽에 개별 크롭이 있음' 을 보인다 — 개별 크롭 없는 쪽으로 옮기면 꺼지고(값은 그대로), 다시 체크하면 그 쪽에도 적용
        prow = QHBoxLayout()
        self.chk_page = QCheckBox(tr("이 페이지에만 별도 적용"))
        self.chk_page.setChecked(bool(has_page_crop))
        self.chk_page.setToolTip(tr("체크하면 지금 미리보기에 보이는 쪽에 아래 값을 바로 고정합니다.\n"
                                    "쪽을 옮긴 뒤 다시 체크하면 같은 값이 그 쪽에도 적용됩니다."))
        prow.addWidget(self.chk_page)
        prow.addStretch(1)
        pf.addRow(prow)
        self.lbl_pinned = QLabel("")
        self.lbl_pinned.setStyleSheet("color:#666;")
        pf.addRow(self.lbl_pinned)
        self.sp_pt, self.sp_pb = self._spin(p[0]), self._spin(p[1])
        self.sp_pl, self.sp_pr = self._spin(p[2]), self._spin(p[3])
        pf.addRow(tr("상단:"), self.sp_pt)
        pf.addRow(tr("하단:"), self.sp_pb)
        pf.addRow(tr("좌측:"), self.sp_pl)
        pf.addRow(tr("우측:"), self.sp_pr)
        left.addWidget(grp_p)

        btn_reset = QPushButton(tr("크롭 초기화(이 파일 전체)"))
        btn_reset.clicked.connect(self._on_reset)
        left.addWidget(btn_reset)
        left.addStretch(1)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        self._ok_btn = bb.button(QDialogButtonBox.StandardButton.Ok)   # 261205-79: 재는 동안 끔
        bb.rejected.connect(self.reject)
        left.addWidget(bb)

        # --- 미리보기(오른쪽) ---
        right = QVBoxLayout()
        self.lbl_preview_title = QLabel(tr("미리보기"))
        right.addWidget(self.lbl_preview_title)
        # 261205-72(§4.2.3): 미리보기 = 쪽 크롭 창의 CropCanvas(쪽 전체·잘릴 곳 어둡게·네 변 끌기) — 칸 둘(펼침·홀짝 쌍)
        from viewer.widgets.crop_dialog import CropCanvas
        self.preview = QFrame()
        self.preview.setMinimumSize(320, 420)
        self.preview.setFrameShape(QFrame.Shape.StyledPanel)
        # ★ 그림이 레이아웃을 밀지 않게 한다(되먹임 방지 — 칸 크기는 창이 정한다)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored,
                                   QSizePolicy.Policy.Ignored)
        pv_lay = QHBoxLayout(self.preview)
        pv_lay.setContentsMargins(2, 2, 2, 2)
        pv_lay.setSpacing(PREVIEW_GAP_PX)
        self.canvases = []
        for i in range(2):
            cv = CropCanvas(self.preview)
            cv.setMinimumSize(140, 200)
            cv.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            cv.max_pct = CROP_MAX
            cv.marginsDragged.connect(lambda m, i=i: self._on_canvas_drag(i, m))
            pv_lay.addWidget(cv, 1)
            self.canvases.append(cv)
        self.preview.installEventFilter(self)
        right.addWidget(self.preview, 1)
        # 쪽 이동(§4.2.3) — 이동 단위는 발표 화면과 같다(좌우 2쪽이면 펼침 단위, 숨김은 건너뜀)
        # 261105-27(디자인 SOT §2.20): 미리보기 아래 가운데 공통 `PageNav` — 이동 단위가 펼침(2쪽)이고 숨김을 건너뛰어
        #   칸에 쪽 번호를 쓰는 길은 두지 않는다(editable=False, 칸 자리에 '3·4쪽')
        from viewer.widgets.page_nav import PageNav, centered_row
        self.nav = PageNav(editable=False)
        self.btn_prev, self.btn_next = self.nav.btn_prev, self.nav.btn_next
        self.nav.stepRequested.connect(self._step)
        right.addLayout(centered_row(self.nav))
        wrap = QWidget()
        wrap.setLayout(right)
        root.addWidget(wrap, 1)

        for sp in (self.sp_gt, self.sp_gb, self.sp_gl, self.sp_gr,
                   self.sp_ol, self.sp_or, self.sp_el, self.sp_er,
                   self.sp_pt, self.sp_pb, self.sp_pl, self.sp_pr):
            sp.valueChanged.connect(self._update_preview)
        for sp in (self.sp_pt, self.sp_pb, self.sp_pl, self.sp_pr):   # 261205-3(§2.25 R3): 체크한 동안 고친 값은 바로 고정
            sp.valueChanged.connect(lambda _v: self._on_apply_page())
        self.chk_oe.toggled.connect(self._on_oe_toggled)
        self.chk_page.toggled.connect(self._on_page_toggled)
        self._on_oe_toggled(self.chk_oe.isChecked(), seed=False)
        self._sync_page_group()

        self.resize(760, 620)
        self._sync_nav()
        self._update_preview()

    # --- 위젯 ---
    def _spin(self, val):
        s = QSpinBox()
        s.setRange(0, CROP_MAX)
        s.setSuffix(" %")
        s.setValue(int(max(0, min(CROP_MAX, int(round(float(val or 0)))))))
        return s

    def _on_oe_toggled(self, on, seed=True):
        """260905(§4.2.3.2): 사용자가 켜는 순간 네 칸을 **전역 좌·우로 채운다**.

        단 **모두 0 일 때만** 채운다 — 저장해 둔 홀짝 값을 체크를 껐다 켰다는 이유로 잃으면 안 된다."""
        on = bool(on)
        oe = (self.sp_ol, self.sp_or, self.sp_el, self.sp_er)
        if on and seed and not any(sp.value() for sp in oe):
            gl, gr = self.sp_gl.value(), self.sp_gr.value()
            for sp, v in zip(oe, (gl, gr, gl, gr)):
                sp.blockSignals(True)
                sp.setValue(v)
                sp.blockSignals(False)
        for sp in oe:
            sp.setEnabled(on)
        # 홀짝을 켜면 전역 좌·우는 쓰이지 않는다 — 값이 무시되는 것을 눈으로 알린다.
        for sp in (self.sp_gl, self.sp_gr):
            sp.setEnabled(not on)
        self._autofit_left = max(self._autofit_left, 1)   # 261205-72: 칸 수가 바뀌면 폭을 다시 맞춘다
        if hasattr(self, "nav"):
            self._sync_nav()
        self._update_preview()

    # --- 개별 쪽 크롭(§4.2.3.1) ---
    def _live_page_crop(self):
        return (self.sp_pt.value(), self.sp_pb.value(),
                self.sp_pl.value(), self.sp_pr.value())

    def _on_page_toggled(self, on):
        if on:
            self._page_clears.discard(self._cur)
            self._page_overrides[int(self._cur)] = self._live_page_crop()   # 261205-3(§2.25 R3): 체크하면 바로 지금 쪽에 고정
        else:
            # 끄면 그 쪽의 개별 크롭을 지운다(고정분도 함께 취소)
            self._page_overrides.pop(self._cur, None)
            self._page_clears.add(self._cur)
        self._sync_page_group()
        self._update_preview()

    def _on_apply_page(self):
        """지금 보고 있는 쪽에 현재 값을 **고정**한다 — 쪽을 옮겨도 유지된다.
        261205-3(§2.25 R3): 단추 대신 체크한 동안 값이 바뀔 때마다 부른다."""
        if not self.chk_page.isChecked():
            return
        self._page_overrides[int(self._cur)] = self._live_page_crop()
        self._page_clears.discard(int(self._cur))
        self._sync_page_group()
        self._update_preview()

    def _sync_page_group(self):
        self.grp_page.setTitle(tr('크롭 — 개별 쪽 (p.{cur})').format(cur=int(self._cur) + 1))
        pinned = sorted(self._page_overrides)
        self.lbl_pinned.setText(
            (tr('개별 적용된 쪽: {join}').format(join=', '.join((str(p + 1) for p in pinned)))) if pinned else "")

    def _load_page_crop_for(self, page0):
        """쪽을 옮겼을 때 그 쪽의 개별 크롭을 불러온다.

        고정분 ▶ 저장된 값 순으로 찾고, 둘 다 없으면 **값은 그대로 두고 체크만 끈다**
        (261205-3 — 같은 값을 여러 쪽에 연속으로 적용할 때는 쪽마다 체크 한 번)."""
        page0 = int(page0)
        vals = self._page_overrides.get(page0)
        if vals is None and page0 not in self._page_clears and self._page_crop_of:
            try:
                got = self._page_crop_of(page0)
            except Exception:
                got = None
            if got is not None:
                vals = _crop4(got)
        if vals is None:
            # 261205-3(§2.25 R3): 체크 = 지금 쪽에 바로 적용이므로, 개별 크롭 없는 쪽으로 오면 체크만 끈다(값은 그대로 —
            #   다시 체크하면 같은 값이 이 쪽에도 적용되어 '연속 적용' 흐름은 체크 한 번)
            if self.chk_page.isChecked():
                self.chk_page.blockSignals(True)
                self.chk_page.setChecked(False)
                self.chk_page.blockSignals(False)
            return
        for sp, v in zip((self.sp_pt, self.sp_pb, self.sp_pl, self.sp_pr), vals):
            sp.blockSignals(True)
            sp.setValue(int(v))
            sp.blockSignals(False)
        if not self.chk_page.isChecked():
            self.chk_page.blockSignals(True)
            self.chk_page.setChecked(True)
            self.chk_page.blockSignals(False)

    def _on_reset(self):
        self._reset = True
        self.accept()

    # --- 쪽 이동(§4.2.3) ---
    def _step(self, direction):
        if self._step_fn is None:
            return
        try:
            nxt = self._step_fn(self._cur, direction)
        except Exception:
            nxt = None
        if nxt is None:
            return
        self._cur = int(nxt)
        self._preview_pages = self._spread_of(self._cur)
        self._autofit_left = max(self._autofit_left, 1)   # 비율이 바뀌면 폭을 다시 맞춘다
        self._load_page_crop_for(self._cur)               # §4.2.3.1
        self._sync_page_group()
        self._sync_nav()
        self._update_preview()

    def _spread_of(self, page0):
        if self._pages_for is None:
            return [int(page0)]
        try:
            return list(self._pages_for(int(page0)))
        except Exception:
            return [int(page0)]

    def _shown_pages(self):
        """261205-72(§4.2.3): 미리보기 칸에 보일 쪽 — 홀짝이 켜져 있으면 지금 쪽이 든 책 펼침 쌍
        [짝수(왼쪽), 홀수(오른쪽)](1-based 짝 2k · 홀 2k+1, 1쪽은 왼쪽 빔), 아니면 발표창 펼침 그대로."""
        if self.chk_oe.isChecked():
            n = int(self._cur) + 1
            ev = n if n % 2 == 0 else n - 1
            left = ev - 1 if ev >= 1 else None
            right = ev if (self._page_count is None or ev < self._page_count) else None
            return [left, right]
        return list(self._preview_pages or [self._page0])

    def _sync_nav(self):
        has = self._step_fn is not None
        nums = [str(int(p) + 1) for p in self._shown_pages() if p is not None]
        self.nav.set_text(tr('{join}쪽').format(join='·'.join(nums)) if nums else "",
                          has and self._step_fn(self._cur, -1) is not None,
                          has and self._step_fn(self._cur, +1) is not None)
        self.lbl_preview_title.setText(
            tr('미리보기 — {v}').format(v=tr('{join}쪽').format(join='·'.join(nums)) if nums else tr('표시할 쪽 없음')))

    # --- 크롭 계산(저장소 우선순위와 같아야 한다 — 발표 SOT §4.2.1) ---
    def effective_crop(self, page0):
        if page0 is None:
            return (0, 0, 0, 0)
        page0 = int(page0)
        # 편집 중인 쪽은 스핀 값이 실시간, 그 외 고정분은 저장된 값(§4.2.3.1)
        if self.chk_page.isChecked() and page0 == int(self._cur):
            return self._live_page_crop()
        if page0 in self._page_overrides:
            return self._page_overrides[page0]
        t, b = self.sp_gt.value(), self.sp_gb.value()
        if self.chk_oe.isChecked():
            if (int(page0) + 1) % 2:                 # 1-based 홀수쪽
                return (t, b, self.sp_ol.value(), self.sp_or.value())
            return (t, b, self.sp_el.value(), self.sp_er.value())
        return (t, b, self.sp_gl.value(), self.sp_gr.value())

    # --- 미리보기 ---
    def _raw_pixmap(self, page0):
        """원본(크롭 전) 픽스맵 — 쪽당 1회만 렌더해 캐시(§4.2.3)."""
        if page0 is None or self._renderer is None:
            return None
        key = int(page0)
        if key in self._raw:
            return self._raw[key]
        pm = None
        try:
            pm = self._renderer(key, 96)
            if pm is not None and not pm.isNull() and pm.width() > _RAW_TARGET_PX:
                pm = pm.scaledToWidth(_RAW_TARGET_PX,
                                      Qt.TransformationMode.SmoothTransformation)
        except Exception:
            pm = None
        # 쪽 이동으로 무한정 쌓이지 않게 삽입 순서대로 오래된 것부터 버린다.
        while len(self._raw) >= RAW_CACHE_MAX:
            self._raw.pop(next(iter(self._raw)), None)
        self._raw[key] = pm
        return pm

    def _image(self, page0):
        """미리보기 캔버스용 QImage(원본 캐시에서 한 번 바꿔 둔다)."""
        pm = self._raw_pixmap(page0)
        if pm is None or pm.isNull():
            return None
        key = int(page0)
        img = self._img.get(key)
        if img is None or img.cacheKey() == 0:
            img = pm.toImage()
            while len(self._img) >= RAW_CACHE_MAX:
                self._img.pop(next(iter(self._img)), None)
            self._img[key] = img
        return img

    def _update_preview(self, *_):
        """261205-72(§4.2.3): 칸마다 쪽 전체 + 그 쪽 유효 크롭(잘릴 곳 어둡게·끌 수 있는 빨간 틀)."""
        pages = self._shown_pages()
        self._canvas_pages = []
        sizes = []
        for i, cv in enumerate(self.canvases):
            pg = pages[i] if i < len(pages) else None
            img = self._image(pg) if pg is not None else None
            cv.setVisible(i < len(pages))
            if img is None:
                cv.set_image(None)
                cv.set_margins(None, editable=False)
                self._canvas_pages.append(None)
                continue
            cv.set_image(img)
            cv.set_margins(list(self.effective_crop(pg)), editable=True)
            self._canvas_pages.append(int(pg))
            sizes.append((img.width(), img.height()))
        if not sizes:
            return
        area = self.preview.size()
        aw, ah = max(40, area.width() - 8), max(40, area.height() - 8)
        n = max(1, len(pages))
        w0, h0 = sizes[0]
        tot_w = w0 * n + PREVIEW_GAP_PX * (n - 1)
        self._autofit_width(tot_w / max(1, h0), aw, ah)

    def _on_canvas_drag(self, i, m):
        """261205-72(§4.2.3): 미리보기 칸에서 끈 값 → 그 쪽 유효 크롭을 정하는 칸(§4.2.1 우선순위)에 정수 %."""
        pg = self._canvas_pages[i] if i < len(self._canvas_pages) else None
        if pg is None:
            return
        t, b, l, r = (int(max(0, min(CROP_MAX, round(float(v))))) for v in (list(m) + [0, 0, 0, 0])[:4])
        if self.chk_page.isChecked() and pg == int(self._cur):
            targets = ((self.sp_pt, t), (self.sp_pb, b), (self.sp_pl, l), (self.sp_pr, r))
        else:
            if self.chk_oe.isChecked():
                lr = (self.sp_ol, self.sp_or) if (pg + 1) % 2 else (self.sp_el, self.sp_er)
            else:
                lr = (self.sp_gl, self.sp_gr)
            targets = ((self.sp_gt, t), (self.sp_gb, b), (lr[0], l), (lr[1], r))
        changed = False
        for sp, v in targets:
            if sp.value() != v:
                sp.blockSignals(True)
                sp.setValue(v)
                sp.blockSignals(False)
                changed = True
        if changed:
            self._on_apply_page()
            self._update_preview()

    # --- 여백 분석 — 최적 크롭(§4.2.3.3) ---
    def done(self, r):
        """261205-79(§4.2.3.3 '재는 동안', 점검 261205-75 L3): 창을 닫으면(확인·취소·Esc·×) 남은 쪽을 재지 않는다."""
        self._auto = None
        super().done(r)

    def _auto_pages(self):
        n = self._page_count
        if not n:
            return [int(p) for p in (self._preview_pages or [self._page0]) if p is not None]
        k = min(n, AUTO_SAMPLE_PAGES)
        return sorted({int(round(i * (n - 1) / max(1, k - 1))) for i in range(k)}) if k > 1 else [0]

    def _auto_start(self):
        if self._auto is not None or self._renderer is None:
            return
        self._auto = {"todo": self._auto_pages(), "boxes": [], "aspects": []}
        self.btn_auto.setEnabled(False)
        self._ok_btn.setEnabled(False)            # 261205-79(§4.2.3.3 '재는 동안'): 반쯤 잰 값이 저장되지 않게
        self.lbl_auto.setText(tr("여백을 재는 중…"))
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, self._auto_tick)

    def _auto_tick(self):
        """한 틱에 한 쪽씩 잰다(창이 멈추지 않게 — 응답성 SOT §4)."""
        st = self._auto
        if st is None:
            return
        if st["todo"]:
            pg = st["todo"].pop(0)
            try:
                pm = self._renderer(pg, AUTO_RENDER_DPI)
                img = pm.toImage() if pm is not None and not pm.isNull() else None
            except Exception:
                img = None
            if img is not None:
                if img.height() > 0:
                    st["aspects"].append((pg, img.width() / float(img.height())))
                st["boxes"].append((pg, content_margins(img)))
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self._auto_tick)
            return
        self._auto = None
        self.btn_auto.setEnabled(True)
        self._ok_btn.setEnabled(True)
        aspect = page_aspect(st["aspects"])
        res = best_crop(st["boxes"], self.chk_oe.isChecked(), self._fit, aspect)
        if res is None:
            self.lbl_auto.setText(tr("본문을 찾지 못했습니다(빈 쪽)."))
            return
        vals = [(self.sp_gt, res["t"]), (self.sp_gb, res["b"])]
        if self.chk_oe.isChecked():
            vals += [(self.sp_ol, res["odd"][0]), (self.sp_or, res["odd"][1]),
                     (self.sp_el, res["even"][0]), (self.sp_er, res["even"][1])]
        else:
            vals += [(self.sp_gl, res["l"]), (self.sp_gr, res["r"])]
        for sp, v in vals:
            sp.blockSignals(True)
            sp.setValue(int(v))
            sp.blockSignals(False)
        msg = tr("분석 {n}쪽").format(n=res["n"])
        if res.get("fill") is not None:
            msg += " · " + tr("화면 채움 {p}%").format(p=int(round(res["fill"] * 100)))
            if self._fit and self._fit.get("split") and (aspect or 1) <= 1:
                msg += " · " + tr("중앙 겹침 {p}%").format(p=int(round(float(self._fit.get("overlap") or 0) * 100)))
        self.lbl_auto.setText(msg)
        self._update_preview()

    def _autofit_width(self, content_aspect, aw, ah):
        """260905(§4.2.3): 좌우 2쪽처럼 가로로 긴 내용이면 **다이얼로그를 넓혀** 위아래 여백을 줄인다.

        ⚠ 넓히면 라벨 resize → 다시 그리기 → 또 넓히기 로 되먹임하기 쉽다.
        `_autofit_busy` 가드 + 최소 이득 + 횟수 제한 세 겹으로 막는다."""
        if self._autofit_busy or self._autofit_left <= 0 or content_aspect <= 0:
            return
        need = int(content_aspect * ah)          # 높이를 꽉 채우는 데 필요한 폭
        gain = need - aw
        if gain < AUTOFIT_MIN_GAIN_PX:
            return
        try:
            avail = self.screen().availableGeometry().width()
        except Exception:
            avail = 1920
        cap = int(avail * AUTOFIT_MAX_SCREEN)
        new_w = min(cap, self.width() + gain)
        if new_w - self.width() < AUTOFIT_MIN_GAIN_PX:
            self._autofit_left = 0               # 더 넓힐 여지가 없다 — 재시도 중단
            return
        self._autofit_busy = True
        self._autofit_left -= 1
        try:
            self.resize(new_w, self.height())
        finally:
            self._autofit_busy = False

    def eventFilter(self, obj, ev):
        # 다이얼로그가 아니라 **미리보기 라벨**이 실제로 커진 시점에 다시 그린다.
        if obj is self.preview and ev.type() == QEvent.Type.Resize:
            self._update_preview()
        return super().eventFilter(obj, ev)

    # --- 결과 ---
    def result_values(self):
        """dict: reset / global(t,b,l,r) / oddeven_enabled / odd(l,r) / even(l,r) /
        page_crops({page0: (t,b,l,r)}) / page_clears([page0…]).

        `page_enabled`·`page` 는 편집 중인 쪽의 상태(호환용).
        확인 시에는 **고정분 + 편집 중인 쪽**을 함께 저장한다(§4.2.3.1)."""
        crops = dict(self._page_overrides)
        if self.chk_page.isChecked():
            crops[int(self._cur)] = self._live_page_crop()
        clears = set(self._page_clears) - set(crops)
        # 연 시점에 개별 크롭이 있었는데 이번에 저장 대상이 아니면 지운다(종전 동작)
        if self._had_page_crop and self._page0 not in crops:
            clears.add(self._page0)
        return {
            "reset": self._reset,
            "global": (self.sp_gt.value(), self.sp_gb.value(),
                       self.sp_gl.value(), self.sp_gr.value()),
            "page_crops": {int(k): tuple(v) for k, v in crops.items()},
            "page_clears": sorted(int(x) for x in clears),
            "page_enabled": self.chk_page.isChecked(),
            "page": self._live_page_crop(),
            "oddeven_enabled": self.chk_oe.isChecked(),
            "odd": (self.sp_ol.value(), self.sp_or.value()),
            "even": (self.sp_el.value(), self.sp_er.value()),
        }
