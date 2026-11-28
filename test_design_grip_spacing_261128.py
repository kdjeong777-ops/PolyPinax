# -*- coding: utf-8 -*-
"""창 나눔 손잡이 점 3개 — 보이는 틈 가운데·장치 픽셀 고른 간격·단추 줄과 띄움 (261128-35, 사용자 지시 — 화면 디자인 SOT §2.4).

사용자: "스크린샷 창의 버튼과 창폭을 움직이는 ... 이 붙어있어", "... 의 왼쪽 간격이 넓어 — 왼쪽/오른쪽, 위/아래 간격을 통일성 있게",
"확장모니터에서는 점3개 간격이 동일한데, 노트북 화면에서는 일정하지 않아".
실제 MainWindow(오프스크린, 시험 모드 설정 — 검사 작성 SOT §14.7.2 의 3)·앱 스타일로 그린다.
E. 분수 배율(1·1.25·1.5·1.75, 가로·세로 막대) — 앱 스타일이 그린 점 3개가 장치 픽셀에서 같은 크기·같은 간격, 짧은 변 양쪽 여백 차 ≤ 1
F. 실제 주 창 손잡이(책갈피창|쪽 썸네일, 쪽 썸네일|본문) — 점 왼쪽·오른쪽 빈 틈(이웃 내용까지) 차 ≤ 1
G. 오른쪽 패널 위아래(검색결과/스크린샷) 손잡이 높이 ≥ 8, 점 위아래가 손잡이 끝에 닿지 않음
H. 고정 폭 쪽 썸네일과 손잡이 사이 빈칸 없음
I. (자식 실행, QT_SCALE_FACTOR=1.25) 실제 주 창 손잡이 그림 — 점 3개 같은 크기·같은 간격·틈 가운데
"""
import os, sys, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CHILD = os.environ.get("GRIP_SPACING_CHILD") == "1"
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QRect, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3 — 실제 설정 폴더를 쓰지 않는다
from PyQt6.QtWidgets import QApplication, QStyle, QStyleOption
from PyQt6.QtGui import QPixmap, QPainter, QColor
from PyQt6.QtTest import QTest
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_grip_spacing_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "손잡이 점 간격", echo=False)   # 검사 작성 SOT §14.7.2 의 6

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(n=10):
    for _ in range(n):
        app.processEvents(); QTest.qWait(15)


def close(a, b, tol=8):
    return abs(a.red() - b.red()) <= tol and abs(a.green() - b.green()) <= tol and abs(a.blue() - b.blue()) <= tol


def blobs(img, is_on, rect=None):
    """is_on 픽셀의 4-연결 덩어리 → [(x0, y0, x1, y1)] (긴 변 차례로)."""
    r = rect or QRect(0, 0, img.width(), img.height())
    on = {(x, y) for y in range(r.top(), r.bottom() + 1) for x in range(r.left(), r.right() + 1) if is_on(img.pixelColor(x, y))}
    out = []
    while on:
        st = [on.pop()]; pts = []
        while st:
            x, y = st.pop(); pts.append((x, y))
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q in on:
                    on.remove(q); st.append(q)
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        out.append((min(xs), min(ys), max(xs), max(ys)))
    return out


def even(bl, bar_vertical):
    """세 덩어리가 같은 크기·같은 간격인가 → (ok, 설명)."""
    if len(bl) != 3:
        return False, "덩어리 %d개" % len(bl)
    key = (lambda b: b[1]) if bar_vertical else (lambda b: b[0])
    bl = sorted(bl, key=key)
    sizes = {(b[2] - b[0], b[3] - b[1]) for b in bl}
    if bar_vertical:
        gaps = [bl[1][1] - bl[0][3], bl[2][1] - bl[1][3]]
    else:
        gaps = [bl[1][0] - bl[0][2], bl[2][0] - bl[1][2]]
    return len(sizes) == 1 and gaps[0] == gaps[1], "크기 %s 간격 %s" % (sorted(sizes), gaps)


from viewer.app import MainWindow

if not CHILD:
    # E — 분수 배율, 앱 스타일 직접
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1400, 900); mw.show(); pump(20)
    mw.apply_theme("dark"); pump()
    st = app.style()
    for dpr in (1.0, 1.25, 1.5, 1.75):
        for bar_vertical in (True, False):
            lw, lh = (8, 200) if bar_vertical else (200, 8)
            pm = QPixmap(round(lw * dpr), round(lh * dpr)); pm.setDevicePixelRatio(dpr); pm.fill(QColor("#000000"))
            opt = QStyleOption(); opt.rect = QRect(0, 0, lw, lh)
            opt.state = QStyle.StateFlag.State_Enabled | (QStyle.StateFlag.State_Horizontal if bar_vertical else QStyle.StateFlag(0))
            p = QPainter(pm); st.drawControl(QStyle.ControlElement.CE_Splitter, opt, p, None); p.end()
            img = pm.toImage()
            bl = blobs(img, lambda c: c.red() > 30)
            ok, why = even(bl, bar_vertical)
            if ok:
                if bar_vertical:
                    m1, m2 = bl[0][0], img.width() - 1 - bl[0][2]
                else:
                    m1, m2 = bl[0][1], img.height() - 1 - bl[0][3]
                ok = abs(m1 - m2) <= 1
                why += " 짧은 변 여백 %d/%d" % (m1, m2)
            chk(ok, "E 배율 %.2f %s 막대 — 점 3개 같은 크기·간격·가운데" % (dpr, "세로" if bar_vertical else "가로"), why)

    # F — 실제 주 창 손잡이의 보이는 틈
    def side_gaps(win_img, h, scale=1.0):
        g = QRect(h.mapTo(mw, QPoint(0, 0)), h.size())
        x0, x1 = round(g.left() * scale), round((g.right() + 1) * scale) - 1
        y = round((g.top() + g.height() / 2.0) * scale)
        bg = win_img.pixelColor(x0, round((g.top() + 20) * scale))
        dots = [x for x in range(x0, x1 + 1) if not close(win_img.pixelColor(x, y), bg)]
        if not dots:
            return None
        a, b = min(dots), max(dots)
        l = a - 1
        while l > 0 and close(win_img.pixelColor(l, y), bg):
            l -= 1
        r = b + 1
        while r < win_img.width() - 1 and close(win_img.pixelColor(r, y), bg):
            r += 1
        return a - l - 1, r - b - 1

    img = mw.grab().toImage()
    for name, k in (("책갈피창|쪽 썸네일", 1), ("쪽 썸네일|본문", 2)):
        h = mw.splitter.handle(k)
        sg = side_gaps(img, h) if h.isVisible() else None
        chk(sg is not None and abs(sg[0] - sg[1]) <= 1, "F 주 창 손잡이(%s) 점 왼쪽·오른쪽 빈 틈이 같다(차 ≤ 1)" % name, "%s" % (sg,))

    # G — 오른쪽 패널 위아래 손잡이
    rs = mw.right_splitter
    rh = rs.handle(1)
    himg = rh.grab().toImage()
    bgc = himg.pixelColor(5, himg.height() // 2)
    rows = [y for y in range(himg.height()) if any(not close(himg.pixelColor(x, y), bgc) for x in range(himg.width()))]
    chk(rh.height() >= 8 and rows and min(rows) >= 1 and max(rows) <= himg.height() - 2,
        "G 검색결과/스크린샷 손잡이 높이 ≥ 8, 점이 위아래 끝에 닿지 않음", "높이 %d 점 줄 %s" % (rh.height(), rows[:1] + rows[-1:]))

    # H — 고정 폭 쪽 썸네일 옆 빈칸
    th = mw.splitter.widget(1)
    gap = mw.splitter.handle(2).geometry().left() - th.geometry().right() - 1
    chk(gap == 0, "H 쪽 썸네일(고정 폭)과 손잡이 사이 빈칸 0", "%d px" % gap)
    mw.close()

    # I — 자식 실행(실제 배율 1.25)
    env = dict(os.environ, GRIP_SPACING_CHILD="1", QT_SCALE_FACTOR="1.25", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True, timeout=240)
    out = r.stdout.decode("utf-8", "replace")
    for line in out.splitlines():
        if line.startswith(("PASS", "FAIL")):
            print("  [1.25]", line)
    chk(r.returncode == 0, "I 실제 배율 1.25 자식 실행 통과", "rc=%s" % r.returncode)
else:
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 760); mw.show(); pump(20)
    mw.apply_theme("dark"); pump()
    for name, k in (("책갈피창|쪽 썸네일", 1), ("쪽 썸네일|본문", 2)):
        h = mw.splitter.handle(k)
        if not h.isVisible():
            chk(False, "I %s 손잡이가 보인다" % name); continue
        pm = h.grab()
        img = pm.toImage()
        bg = img.pixelColor(0, round(20 * pm.devicePixelRatio()))
        bl = blobs(img, lambda c: not close(c, bg))
        ok, why = even(bl, True)
        chk(ok, "I 배율 %.2f 실제 손잡이(%s) 점 3개 같은 크기·같은 간격" % (pm.devicePixelRatio(), name), why)
    mw.close()

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
