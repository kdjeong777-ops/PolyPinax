# -*- coding: utf-8 -*-
"""발표 SOT §6.9·§3.1·§6.7 — 띠 톱니(설정) 메뉴와 메뉴 숫자 조절 중 영역 보기 (261211-27~-31).

사용자 지시(요약): '뒤로가기 영역' → '뒤로 가기 영역 설정', 보기 설정 아래·왼쪽 맞춤, 숫자 조절 시 그 영역 표시(-27) ·
중앙겹침도 같이(-28) · 바탕색 단추가 다크에서 흰 바탕(-29) · 닫기 왼쪽 톱니에 '선 남김' 체크, 띠 '선 남김' 단추 삭제(-30) ·
톱니 메뉴에 보기 관련 설정(-31, 사용자 결정 '우클릭에도 둘 다 둠'·'숫자칸은 메뉴 줄 안에').

실제 발표 창·실제 우클릭 이벤트(QContextMenuEvent)·실제 단추 누르기·실제 메뉴 클릭으로 본다.
  G1 톱니가 ✕ 바로 왼쪽, 띠에 '선 남김' 단추 없음
  G2 톱니 단추를 누르면 톱니 메뉴가 뜬다, 맨 위 '선 남김' 체크를 누르면 _apply_on_exit 가 켜진다
  G3 두 메뉴(우클릭·톱니)의 보기 묶음 글 목록이 같다, '뒤로 가기 영역 설정' 이 '보기 크롭 설정' 바로 다음
  G4 톱니 메뉴에서 바꾼 값(좌우 2쪽)이 우클릭 메뉴를 열 때 그대로
  G5 '뒤로 가기 영역 설정' 글 시작이 '보기 크롭 설정' 글 시작과 ±3px
  G6 뒤로 가기 숫자를 바꾸는 동안 창 왼쪽 그 폭이 칠해지고, 메뉴를 닫으면 지워진다
  G7 중앙겹침 숫자를 바꾸면 겹친 띠가 칠해지고, 마지막 조절 뒤 시간이 지나면 지워진다
  G8 (261211-29 '바탕색' 단추가 어둡다 → 261211-40 단추를 없애 톱니 메뉴로 — test_present_bar_order_261211 이 본다)
수정 전 코드로 G1·G2·G3·G5·G6·G7 실패. 261211-40: 톱니 메뉴 맨 위는 '바탕색 설정 ▸', 그 다음이 '선 남김'.
화면 배율 125·150 % 에서도 맞는지는 QT_SCALE_FACTOR 로 이 검사를 다시 돌린다(아래 끝 — 실제 PC 가 150 % 라 숫자칸 줄이 들어갔다)."""
import os, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu, QWidgetAction, QCheckBox, QLabel, QPushButton, QSpinBox
from PyQt6.QtCore import Qt, QPoint, QTimer
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QTest
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer.widgets import presentation as P
from viewer.widgets.presentation import PresentationWindow

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def spin(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_gear_"))
d = fitz.open()
for i in range(3):
    d.new_page(width=595, height=842).insert_text((60, 100), "page %d" % (i + 1), fontsize=30)
pdf = tmp / "세로.pdf"
d.save(str(pdf)); d.close()

pw = PresentationWindow(str(pdf), 0, None)
pw.resize(1280, 720); pw.show()
spin(0.3)


def items(menu):
    """메뉴의 글 목록 — 보통 항목 글, 위젯 줄은 그 안 체크·글."""
    out = []
    for a in menu.actions():
        if a.isSeparator():
            continue
        if isinstance(a, QWidgetAction) and a.defaultWidget() is not None:
            w = a.defaultWidget()
            for c in w.findChildren((QCheckBox, QLabel)):
                out.append(c.text())
        else:
            out.append(a.text())
    return out


def view_part(lst):
    i = lst.index("상하 2분할 보기"); j = lst.index("타이머 시작시 녹화시작")
    return lst[i:j + 1]


def ctx_menu(inspect):
    """실제 우클릭 이벤트로 메뉴를 띄우고, 뜬 메뉴를 inspect(menu) 로 본 뒤 닫는다."""
    got = {}

    def _look():
        m = QApplication.activePopupWidget()
        if isinstance(m, QMenu):
            try:
                got["r"] = inspect(m)
            finally:
                m.close()
        else:
            got["r"] = None
    QTimer.singleShot(150, _look)
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(640, 360), pw.mapToGlobal(QPoint(640, 360)))
    QApplication.sendEvent(pw, ev)
    spin(0.1)
    return got.get("r")


def text_left(img, x0, x1, y0, y1, lim=150):
    """논리 px 범위에서 첫 밝은 열(논리 px) — 화면 배율이면 grab 그림은 물리 px 라 배율로 바꾼다."""
    k = max(1.0, float(img.devicePixelRatio()))
    for x in range(max(0, int(x0 * k)), min(img.width(), int(x1 * k))):
        for y in range(max(0, int(y0 * k)), min(img.height(), int(y1 * k))):
            c = img.pixelColor(x, y)
            if (c.red() + c.green() + c.blue()) / 3 > lim:
                return int(round(x / k))
    return None


# ---- G1 ----
gear = getattr(pw, "_tb_gear", None)
close = pw._tb_close
chk(gear is not None, "G1 띠에 톱니(설정) 단추가 있다")
if gear is not None:
    row = [b for b in pw._topbar.findChildren(QPushButton) if not b.isHidden()]
    between = [b for b in row if b is not gear and b is not close
               and gear.geometry().right() <= b.geometry().left() < close.geometry().left()
               and abs(b.geometry().center().y() - close.geometry().center().y()) < 10]
    chk(gear.geometry().right() < close.geometry().left() and not between, "G1 톱니가 ✕ 바로 왼쪽",
        (gear.geometry(), close.geometry(), [b.toolTip() for b in between]))
chk(not [b for b in pw._topbar.findChildren(QPushButton) if b.text() == "선 남김"], "G1 띠에 '선 남김' 단추가 없다")

# ---- G2 ----
got = {}
if gear is not None:
    def _look_gear():
        m = QApplication.activePopupWidget()
        got["name"] = m.objectName() if m is not None else None
        if isinstance(m, QMenu):
            acts = [a for a in m.actions() if a.text() == "선 남김"]
            got["first"] = [a.text() for a in m.actions() if not a.isSeparator()][:2]
            if acts:
                got["checkable"] = acts[0].isCheckable()
                QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.actionGeometry(acts[0]).center())
            if m.isVisible():
                m.close()
    QTimer.singleShot(150, _look_gear)
    pw._apply_on_exit = False
    QTest.mouseClick(gear, Qt.MouseButton.LeftButton)
    spin(0.2)
chk(got.get("name") == "pres_settings_menu", "G2 톱니를 누르면 톱니 메뉴가 뜬다", got)
chk(got.get("first") == ["바탕색 설정", "선 남김"] and got.get("checkable"),
    "G2 톱니 메뉴 맨 위 '바탕색 설정'(261211-40), 그 다음 '선 남김' 체크", got)
chk(pw._apply_on_exit is True, "G2 '선 남김' 을 누르면 그린 선 남기기가 켜진다", pw._apply_on_exit)

# ---- G3 ----
ctx = ctx_menu(items) or []
gm = pw._build_settings_menu() if hasattr(pw, "_build_settings_menu") else None
gitems = items(gm) if gm is not None else []
try:
    cv, gv = view_part(ctx), view_part(gitems)
except ValueError:
    cv, gv = ctx, gitems
chk(bool(gv) and cv == gv, "G3 우클릭·톱니 메뉴의 보기 묶음 글 목록이 같다", (cv, gv))
chk("뒤로 가기 영역 설정" in cv and cv.index("뒤로 가기 영역 설정") == cv.index("보기 크롭 설정") + 1,
    "G3 '뒤로 가기 영역 설정' 이 '보기 크롭 설정' 바로 다음", cv)

# ---- G4 ----
if gm is not None:
    cbs = [a for a in gm.actions() if a.text() == "좌우 2쪽 보기"] or \
          [c for c in gm.findChildren(QCheckBox) if c.text() == "좌우 2쪽 보기"]
    if cbs:
        cbs[0].setChecked(True)
    spin(0.2)
dual_in_ctx = ctx_menu(lambda m: [a.isChecked() for a in m.actions() if a.text() == "좌우 2쪽 보기"]
                      or [c.isChecked() for c in m.findChildren(QCheckBox) if c.text() == "좌우 2쪽 보기"])
chk(pw._dual_mode and dual_in_ctx == [True], "G4 톱니 메뉴에서 켠 좌우 2쪽이 우클릭 메뉴에 그대로", (pw._dual_mode, dual_in_ctx))
pw.set_dual(False); pw.set_split(True); spin(0.3)


# ---- G5 ----
def _align(m):
    m.adjustSize()
    img = m.grab().toImage()
    a = [x for x in m.actions() if x.text() == "보기 크롭 설정"][0]
    r = m.actionGeometry(a)
    x_view = text_left(img, r.left(), r.left() + 200, r.top(), r.bottom())
    lb = [c for c in m.findChildren(QLabel) if c.text().startswith("뒤로 가기 영역")][0]
    tl = lb.mapTo(m, QPoint(0, 0))
    x_back = text_left(img, 0, tl.x() + lb.width(), tl.y(), tl.y() + lb.height())
    return x_view, x_back
al = ctx_menu(_align) or (None, None)
chk(None not in al and abs(al[0] - al[1]) <= 3, "G5 '뒤로 가기 영역 설정' 글 시작이 '보기 크롭 설정' 과 맞다(±3px)", al)


def _align_all(m):
    """켜고 끄는 항목이 모두 메뉴 체크 항목(✓ 칸 하나) — 위젯 체크박스가 없고, 숫자칸 줄 글도 보통 글과 같은 자리."""
    img = m.grab().toImage()
    ref = [x for x in m.actions() if x.text() == "보기 크롭 설정"][0]
    r = m.actionGeometry(ref)
    x_ref = text_left(img, r.left(), r.left() + 260, r.top() + 2, r.bottom() - 1)
    xs = {}
    for name in ("상하 2분할 보기", "좌우 2쪽 보기", "화면 채움 (비율 변경)", "타이머 시작시 녹화시작", "선 남김"):
        aa = [x for x in m.actions() if x.text() == name]
        if aa:
            g = m.actionGeometry(aa[0])
            # 체크 칸(✓)을 건너뛰고 글만: 보기 설정 글 자리 -8px 부터 찾는다
            xs[name] = text_left(img, x_ref - 8, g.left() + 260, g.top() + 2, g.bottom() - 1)
    for lb in m.findChildren(QLabel):
        if lb.text() in ("중앙겹침", "뒤로 가기 영역 설정") and lb.isVisible():
            tl = lb.mapTo(m, QPoint(0, 0))
            xs[lb.text()] = text_left(img, 0, tl.x() + lb.width(), tl.y(), tl.y() + lb.height())
    return x_ref, xs, [c.text() for c in m.findChildren(QCheckBox)]


for label, opener in (("우클릭", None), ("톱니", "gear")):
    if opener is None:
        res = ctx_menu(_align_all)
    else:
        mm = pw._build_settings_menu() if hasattr(pw, "_build_settings_menu") else QMenu(pw)
        mm.popup(pw.mapToGlobal(QPoint(900, 100))); spin(0.3)
        res = _align_all(mm) if mm.actions() else None
        mm.close(); spin(0.1)
    if not res:
        chk(False, "G5b %s 메뉴를 열지 못함" % label); continue
    x_ref, xs, cbs = res
    chk(not cbs, "G5b %s 메뉴에 위젯 체크박스가 없다(✓ 는 메뉴 체크 칸 하나로)" % label, cbs)
    off = {k: v for k, v in xs.items() if v is None or abs(v - x_ref) > 3}
    chk(len(xs) >= 6 and not off, "G5b %s 메뉴 항목 글 시작이 모두 '보기 크롭 설정' 과 같다(±3px)" % label, (x_ref, xs))


# ---- G6 ----
def rb(img, x, y):
    k = max(1.0, float(img.devicePixelRatio()))
    c = img.pixelColor(int(x * k), int(y * k))
    return c.red() - c.blue()


H = pw.height()
if not hasattr(pw, "_build_settings_menu"):      # 수정 전: 톱니 메뉴가 없다 — 우클릭 메뉴와 같은 숫자칸으로 본다
    pw._build_settings_menu = lambda: P.QMenu(pw)
gm = pw._build_settings_menu()
gm.popup(pw.mapToGlobal(QPoint(900, 100))); spin(0.2)
before = pw.grab().toImage()
sp_b = [s for s in gm.findChildren(QSpinBox) if s.objectName() == "pres_back_zone_spin"]
if not sp_b:      # 수정 전: 이름 없는 숫자칸 — 뒤로 가기 범위로 찾는다
    sp_b = [s for s in gm.findChildren(QSpinBox) if s.maximum() == P.BACK_ZONE_MAX]
if sp_b:
    sp_b[0].setValue(30)
spin(0.2)
after = pw.grab().toImage()
xin, xout = int(pw.width() * 0.15), int(pw.width() * 0.45)
chk(rb(after, xin, H // 2) - rb(before, xin, H // 2) > 30, "G6 뒤로 가기 숫자를 바꾸면 그 폭(창 왼쪽)이 칠해진다",
    (rb(before, xin, H // 2), rb(after, xin, H // 2)))
chk(abs(rb(after, xout, H // 2) - rb(before, xout, H // 2)) < 10, "G6 그 폭 밖은 칠하지 않는다")
gm.close(); spin(0.2)
chk(getattr(pw, "_zone_preview", None) is None, "G6 메뉴를 닫으면 지운다")

# ---- G7 ----
chk(pw._page_is_split(), "G7 준비 — 상하 2분할")
gm = pw._build_settings_menu()
gm.popup(pw.mapToGlobal(QPoint(900, 100))); spin(0.2)
sp_o = [s for s in gm.findChildren(QSpinBox) if s.objectName() == "pres_overlap_spin"]
if not sp_o:
    sp_o = [s for s in gm.findChildren(QSpinBox) if s.maximum() == round(P.OVERLAP_MAX * 100)]
before = pw.grab().toImage()
if sp_o:
    sp_o[0].setValue(min(sp_o[0].maximum(), 20))
spin(0.3)
r = getattr(pw, "_ov_band_rect", None)
after = pw.grab().toImage()
if r is not None and not r.isEmpty():
    cx, cy = int(r.center().x()), int(r.center().y())
    chk(rb(after, cx, cy) - rb(before, cx, cy) > 20, "G7 중앙겹침 숫자를 바꾸면 겹친 띠가 칠해진다",
        (rb(before, cx, cy), rb(after, cx, cy)))
else:
    chk(False, "G7 겹친 띠 자리를 렌더가 기록", r)
spin(P.__dict__.get("ZONE_PREVIEW_MS", 1500) / 1000.0 + 0.4)
chk(getattr(pw, "_zone_preview", None) is None, "G7 마지막 조절 뒤 시간이 지나면 지운다")
gm.close(); spin(0.1)

# ---- G8 ---- 261211-40: 띠 '바탕색' 단추를 없앴다(톱니 메뉴 '바탕색 설정') — test_present_bar_order_261211 이 본다

# ---- G9 화면 배율 — 같은 검사를 배율 1.5·1.25 로 다시(자식 프로세스, 이 PC 의 실제 배율에서 숫자칸 줄이 들어갔다) ----
if not os.environ.get("QT_SCALE_FACTOR"):
    import subprocess, json
    # 261211-174: 오프스크린 기본 화면은 800px 라 1.5배면 높이 533px — 메뉴가 두 줄로 접혀 글 자리를 잴 수 없다. 실제 화면 크기(1080p)로
    _cfg = os.path.join(tempfile.mkdtemp(prefix="polypdf_gear_scr_"), "screen.json")
    with open(_cfg, "w", encoding="ascii") as _f:
        json.dump({"screens": [{"name": "s", "x": 0, "y": 0, "width": 1920, "height": 1080, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}, _f)
    for sf in ("1.5", "1.25"):
        env = dict(os.environ, QT_SCALE_FACTOR=sf, QT_QPA_PLATFORM="offscreen:configfile=" + os.path.relpath(_cfg).replace("\\", "/"))
        r9 = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=300)
        bad = [ln for ln in r9.stdout.splitlines() if ln.startswith("FAIL")]
        chk(r9.returncode == 0 and not bad, "G9 화면 배율 %s 에서도 모두 통과" % sf, (r9.returncode, bad[:4], r9.stderr[-300:]))

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
