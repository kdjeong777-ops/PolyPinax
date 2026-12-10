# -*- coding: utf-8 -*-
"""261211-6: 회전 단추 아이콘 — 좌·우 90° 는 화살표 아래에 작은 '90' (디자인 SOT §4.2 `rotate_*`).

사용자 지시 "회전 아이콘에서 좌/우 90도 회전 관련하여 화살표 아래에 90 을 작게 넣어서 아이콘을 수정해".
  A 좌·우 90° 그림은 아래 띠(16 칸의 10~16)에 '90' 획이 있고, 호는 그 위(위 띠)에 있다 — 16·20px 실제 크기
  B '90' 은 두 덩이(9 와 0)로 가운데에 — 왼쪽 덩이와 오른쪽 덩이 사이가 빈다
  C 180° 그림은 그대로(아래 띠 가운데에 숫자 없음 — 호와 화살촉만)
  D 단추의 ▾ 세 항목에도 같은 그림(오른쪽·왼쪽·180)
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_roticon261211_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


from viewer.widgets.icons import themed_icon


def ink(img, x0, y0, x1, y1, th=60):
    """[x0,x1)×[y0,y1) 안에서 알파가 th 넘는 픽셀 수."""
    n = 0
    for y in range(max(0, y0), min(img.height(), y1)):
        for x in range(max(0, x0), min(img.width(), x1)):
            if img.pixelColor(x, y).alpha() > th:
                n += 1
    return n


def cols_with_ink(img, y0, y1):
    """진한 획(알파 > 150)이 있는 열 — 안티에일리어싱 가장자리는 빼야 9 와 0 사이 틈이 보인다."""
    return [x for x in range(img.width()) if ink(img, x, y0, x + 1, y1, 150) > 0]


try:
    for sz in (16, 20):
        k = sz / 16.0
        for name in ("rotate_left", "rotate_right"):
            img = themed_icon(name, dark=False, size=sz).pixmap(sz, sz).toImage()
            top = ink(img, 0, 0, sz, int(9 * k))
            low = ink(img, int(3 * k), int(10.4 * k), int(13 * k), sz)
            chk(top > 0 and low >= int(10 * k), "A %s %dpx — 위에 호, 아래 띠에 '90' 획" % (name, sz), "(위 %d, 아래 %d)" % (top, low))
            cs = cols_with_ink(img, int(10.4 * k), sz)
            mid = (min(cs) + max(cs)) / 2.0 if cs else -1
            # 9 와 0 사이 골 — 가운데 열의 진하기가 양쪽 숫자 열보다 뚜렷이 옅다(16px 안티에일리어싱이라 0 까지는 아님)
            dens = [sum(img.pixelColor(x, y).alpha() for y in range(int(10.4 * k), sz)) for x in range(sz)]
            c0 = int(round(mid))
            valley = min(dens[c0 - 1:c0 + 2]) if cs else 0
            peak = min(max(dens[:c0 - 1]), max(dens[c0 + 2:])) if cs else 1
            chk(cs and abs(mid - sz / 2.0) <= 1.5 * k and valley < 0.6 * peak,
                "B %s %dpx — '90' 은 가운데, 9 와 0 사이에 골" % (name, sz), "(열 %s 골 %d 봉우리 %d)" % (cs, valley, peak))
        img = themed_icon("rotate_180", dark=False, size=sz).pixmap(sz, sz).toImage()
        low = ink(img, int(4 * k), int(13.5 * k), int(10 * k), sz)
        chk(low == 0, "C rotate_180 %dpx — 아래 가운데에 숫자 없음(그대로)" % sz, "(%d)" % low)

    # D — 단추 ▾ 항목 그림
    from viewer.widgets.main_view import MainView
    mv = MainView()
    acts = mv.btn_rotate.menu().actions()
    want = ["rotate_right", "rotate_left", "rotate_180"]
    same = [a.icon().pixmap(16, 16).toImage() == themed_icon(n, size=16, dpr=2.0).pixmap(16, 16).toImage()
            for a, n in zip(acts, want)]
    chk(len(acts) == 3 and all(same) and not acts[0].icon().isNull(), "D ▾ 세 항목에 같은 그림", str(same))
    mv.deleteLater()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
