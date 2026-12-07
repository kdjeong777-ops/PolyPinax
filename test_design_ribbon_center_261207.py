# -*- coding: utf-8 -*-
"""261207-29(디자인 SOT §2.9.3 '단추 안 가운데', 사용자 지시 '리본메뉴(전체 통일)'): 리본 단추의 그림 + 글 묶음은 좌우 여백이 같다 —
▾ 가 있으면 ▾ 칸(분할)·▾ 표시 자리(펼침)를 뺀 본체 폭 안에서. 모든 탭 줄·모음이 `RibbonRow.pad_css` 한 곳.

실제 그림(grab)으로 잰다 — 본체 = 테두리 안쪽(분할은 SC_ToolButtonMenu 왼쪽까지, 펼침은 ▾ 잉크와 그 오른쪽 빈 칸만큼 뺀다),
왼쪽 = 그림 상자 왼쪽(그림 안 투명 가장자리는 뺀다), 오른쪽 = 글 잉크 오른쪽. 글꼴은 Windows 글꼴(QT_QPA_FONTDIR).

A. 밝게 — 모든 탭·모음의 보이는 단추 좌우 여백 차 ≤ TOL (수정 전: 그림 + 글 6~8, 분할 `전자서명` 15 로 실패)
B. 다크 — 같은 규칙
C. 배율 125·150%(자식 프로세스, QT_SCALE_FACTOR) — 같은 규칙
D. 단추 폭은 그대로(여백 합 유지) — 도구 탭 `암호화`·`전자서명` 폭이 글만 늘어난 만큼보다 커지지 않는다
"""
import os, subprocess, sys, faulthandler
CHILD = "--child" in sys.argv
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)

from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication, QStyle, QStyleOptionToolButton, QToolButton
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
from PyQt6.QtCore import QCoreApplication as _QCA
_QCA.setApplicationName("polypdf_ribbon_center_%d" % os.getpid())     # 검사 작성 SOT §14.7.2 의 3
import modal_guard
modal_guard.install(label=lambda: "리본 단추 가운데", echo=False)      # §14.7.2 의 6

from ribbon_ink import EDGE, TOL, measure      # 잉크 재기 — 기존 분할 단추 검사와 같은 도우미
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def sweep(mw, tag):
    rb = mw._ribbon
    bad, n = [], 0
    for key in rb.keys():
        rb.select(key); QTest.qWait(60)
        for b in rb.row(key).findChildren(QToolButton):
            if not b.isVisible() or b.width() < 10:
                continue
            m = measure(b)
            if m is None:
                continue
            n += 1
            if abs(m[0] - m[1]) > TOL:
                bad.append("%s/%s(%s) 왼쪽 %.1f·오른쪽 %.1f" % (key, (b.text() or b.toolTip())[:8], m[2], m[0], m[1]))
    chk(n >= 40 and not bad, "%s — 리본 단추 %d개 좌우 여백 차 ≤ %.0fpx" % (tag, n, TOL), str(bad[:8]))


from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1920, 900); mw.show(); QTest.qWait(250)

if CHILD:
    sweep(mw, "배율 %s" % os.environ.get("QT_SCALE_FACTOR"))
else:
    mw.apply_theme("light"); QTest.qWait(80)
    sweep(mw, "A 밝게")
    # D 폭: 여백은 옮기기만 한다 — 같은 글·그림·꼴의 기준 단추(여백 css 없음)와 폭이 같고, 분할 단추만 ▾ 칸(SPLIT_MENU_W)만큼 넓다
    from viewer.widgets.ribbon import SPLIT_MENU_W
    rb = mw._ribbon; rb.select("tools"); QTest.qWait(60)
    row = rb.row("tools")
    for b in row.findChildren(QToolButton):
        if b.isVisible() and b.text() in ("암호화", "전자서명", "변환"):
            ref = QToolButton(row)
            ref.setText(b.text()); ref.setIcon(b.icon()); ref.setIconSize(b.iconSize()); ref.setToolButtonStyle(b.toolButtonStyle())
            ref.setProperty("ribbonDrop", b.property("ribbonDrop")); ref.ensurePolished()
            split = b.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
            want = ref.sizeHint().width() + (SPLIT_MENU_W if split else 0)
            chk(abs(b.width() - want) <= 1, "D %s 폭 = 기준 단추%s" % (b.text(), " + ▾ 칸" if split else ""), "폭 %d · 기대 %d" % (b.width(), want))
            ref.deleteLater()
    mw.apply_theme("dark"); QTest.qWait(80)
    sweep(mw, "B 다크")
    mw.apply_theme("light"); QTest.qWait(30)
    for sc in ("1.25", "1.5"):
        env = dict(os.environ, QT_SCALE_FACTOR=sc)
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--child"], env=env, capture_output=True, timeout=200)
        out = r.stdout.decode("utf-8", "replace")
        print(out.strip())
        chk(r.returncode == 0 and "ALL PASS" in out, "C 배율 %s%% 자식 검사" % int(float(sc) * 100), "rc=%s %s" % (r.returncode, out[-300:]))

mw.close()
print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)          # 오프스크린 정리 중 0xC0000409 로 끝나는 일이 있어(자식 실측) 결과 코드를 곧바로 낸다
