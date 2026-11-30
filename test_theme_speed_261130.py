# -*- coding: utf-8 -*-
"""테마 바꾸기는 앱 스타일을 처음 한 번만 건다 — 왕복이 느려졌던 것 (261130-7, 화면 디자인 SOT §4.1, 응답성 SOT §7.6).

원인: `theme.apply_app` 이 테마를 바꿀 때마다 새 키캡 Fusion 스타일을 만들어 `app.setStyle` 했다 — 그때마다 전체 GC(261115-2)
+ 모든 위젯 polish·StyleChange(+ bind_theme_refresh 가 StyleChange·PaletteChange 두 번 다시 칠함). 색인 중 한 번에 메인 스레드
CPU 0.6~0.9초 중 절반 넘게가 여기였다. 키캡·스크롤 화살표 스타일은 그릴 때 `theme.is_dark()` 를 읽으므로 다시 걸 까닭이 없다.

실제 `MainWindow.apply_theme` 경로(검사 작성 SOT §14.7.2 — 수정 전 코드로 A·B·C 실패 확인).
A. 처음 적용 뒤 다크·밝게·다크로 바꿔도 앱 스타일은 같은 객체, 그 사이 `app.setStyle`·`gc.collect` 를 부르지 않는다
B. 바꿀 때 위젯이 StyleChange 를 받지 않는다(PaletteChange 만)
C. bind_theme_refresh 로 건 함수는 한 번 바꿀 때 **한 번** 불린다 — 보이는 위젯·숨은 위젯 모두(0 이면 다시 칠하기가 끊긴 것)
D. 다시 칠하기는 그대로 — 다크 팔레트·is_dark, 스타일은 여전히 ScrollArrowStyle(키캡·스크롤 화살표), 밝게로 돌아오면 밝은 팔레트
"""
import gc, os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QObject, QEvent
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QWidget, QPushButton
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_theme_speed_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(n=5):
    for _ in range(n):
        app.processEvents()
        QTest.qWait(10)


import modal_guard
modal_guard.install(label=lambda: "테마 속도", echo=False)   # §14.7.2 의 6
from viewer import theme
from viewer.app import MainWindow
from viewer.widgets.icons import bind_theme_refresh

mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1100, 700)
mw.show()
pump(10)
mw.apply_theme("light")                              # 처음 적용(창을 만든 뒤 — 이때는 스타일을 건다)
pump()
first = app.style()


class Probe(QObject):
    def __init__(self):
        super().__init__()
        self.n = {"style": 0, "palette": 0}

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.StyleChange:
            self.n["style"] += 1
        elif ev.type() == QEvent.Type.PaletteChange:
            self.n["palette"] += 1
        return False


probe = Probe()
mw.bookmark_tree.installEventFilter(probe)

seen = QPushButton("보임", mw)
seen.show()
hidden = QWidget(mw)                                  # 숨은 자식(열지 않은 창의 단추와 같은 처지)
hidden.hide()
calls = {"seen": 0, "hidden": 0}
bind_theme_refresh(seen, lambda: calls.__setitem__("seen", calls["seen"] + 1))
bind_theme_refresh(hidden, lambda: calls.__setitem__("hidden", calls["hidden"] + 1))
calls.update(seen=0, hidden=0)                        # bind 의 '지금 한 번' 은 빼고 센다

n_set = {"setStyle": 0, "gc": 0}
_orig_set = QApplication.setStyle
_orig_gc = gc.collect


def _count_set(*a, **k):
    n_set["setStyle"] += 1
    return _orig_set(*a, **k)


def _count_gc(*a, **k):
    n_set["gc"] += 1
    return _orig_gc(*a, **k)


QApplication.setStyle = staticmethod(_count_set)       # setStyle 은 정적 메서드 — 인스턴스로 불려도 인자는 스타일 하나
gc.collect = _count_gc
try:
    for m in ("dark", "light", "dark"):
        mw.apply_theme(m)
        pump()
finally:
    QApplication.setStyle = _orig_set
    gc.collect = _orig_gc

chk(app.style() is first, "A1. 세 번 바꿔도 앱 스타일은 처음 건 것 그대로")
chk(n_set["setStyle"] == 0, "A2. 바꾸는 동안 app.setStyle 을 부르지 않음", str(n_set))
chk(n_set["gc"] == 0, "A3. 바꾸는 동안 gc.collect 를 부르지 않음", str(n_set))
chk(probe.n["style"] == 0, "B1. 책갈피창이 StyleChange 를 받지 않음", str(probe.n))
chk(probe.n["palette"] >= 3, "B2. 책갈피창이 PaletteChange 는 바꿀 때마다 받음", str(probe.n))
chk(calls["seen"] == 3, "C1. bind_theme_refresh — 보이는 단추 3번 바꿔 3번", str(calls))
chk(calls["hidden"] == 3, "C2. bind_theme_refresh — 숨은 위젯도 3번", str(calls))
chk(theme.is_dark(), "D1. 다크 — is_dark")
chk(app.palette().window().color().lightness() < 80, "D2. 다크 팔레트(창 바탕 어두움)", app.palette().window().color().name())
chk(type(app.style()).__name__ == "ScrollArrowStyle", "D3. 스타일은 키캡·스크롤 화살표 스타일", type(app.style()).__name__)
mw.apply_theme("light")
pump()
chk(not theme.is_dark() and app.palette().window().color().lightness() > 200, "D4. 밝게로 돌아오면 밝은 팔레트",
    app.palette().window().color().name())

print()
print("ALL PASS" if not fails else "%d FAIL: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(0 if not fails else 1)
