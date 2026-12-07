# -*- coding: utf-8 -*-
"""테마 '자동' 은 Windows 앱 모드를 따르고 곧바로 바뀐다 (261207-21, 화면 디자인 SOT §2.1).

사용자 보고: '테마를 자동으로 바꿨는데 낮인데 흰색으로 바로 안 바뀐다'.
원인: '밝게'·'다크' 가 `styleHints().setColorScheme()` 으로 Qt 색 모드를 고정 → '자동' 이 `colorScheme()` 을 읽으면
Windows 가 아니라 그 고정값(Dark)이 나와 다크로 남았다. 또 앱이 떠 있는 동안 Windows 모드가 바뀌어도 듣는 곳이 없었다.

실제 `MainWindow._settings_apply`(환경설정 [적용]·[확인] 길) — 검사 작성 SOT §14.7.2(수정 전 코드로 A·B 실패 확인).
A. '다크' → '자동'(Windows 밝게 — 오프스크린은 시스템 모드 Unknown = 밝게): 곧바로 밝은 팔레트, Qt 색 모드 고정이 풀림
B. '자동' 인 채 Windows 가 다크로(가짜 시스템 모드 + 실제 colorSchemeChanged 신호): 다크로, 다시 밝게로 바뀌면 밝게
C. '밝게' 로 고정하면 Windows 모드가 바뀌어도 그대로
D. '자동' 을 고르는 동안 생긴 신호로 되부르기(재귀)가 없다 — apply_theme 은 한 번
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_theme_auto_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(n=5):
    for _ in range(n):
        app.processEvents()
        QTest.qWait(10)


def dark_pal():
    return app.palette().window().color().lightness() < 80


import modal_guard
modal_guard.install(label=lambda: "테마 자동", echo=False)   # §14.7.2 의 6
from viewer import theme
from viewer.app import MainWindow

mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1000, 650)
mw.show()
pump(10)
hints = app.styleHints()


def set_theme(v):
    mw._settings_apply(dict(mw._prefs, theme=v))      # 환경설정 [적용]·[확인] 과 같은 길
    pump()


# ── A. 다크 → 자동: Windows(오프스크린 = 밝게)대로 곧바로 ──
set_theme("dark")
chk(theme.is_dark() and dark_pal(), "(전제) 다크")
set_theme("auto")
chk(not theme.is_dark(), "A1. '자동' 으로 바꾸면 곧바로 밝게(Windows 밝게) — is_dark False")
chk(not dark_pal(), "A2. 밝은 팔레트", app.palette().window().color().name())
chk(hints.colorScheme() != Qt.ColorScheme.Dark, "A3. Qt 색 모드 고정(Dark)이 풀림", str(hints.colorScheme()))

# ── B. 자동인 채 Windows 모드 바뀜(가짜 시스템 + 실제 신호) ──
calls = {"n": 0}
_orig_apply = mw.apply_theme


def _count(m):
    calls["n"] += 1
    return _orig_apply(m)


mw.apply_theme = _count
_orig_sys = getattr(theme, "_system_dark", None)
theme._system_dark = lambda: True                    # Windows 가 다크로
hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
pump(10)
chk(theme.is_dark() and dark_pal(), "B1. '자동' — Windows 가 다크로 바뀌면 곧바로 다크", str(calls))
theme._system_dark = lambda: False                   # 다시 밝게
hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
pump(10)
chk(not theme.is_dark() and not dark_pal(), "B2. Windows 가 밝게로 돌아오면 밝게")

# ── C. 밝게 고정이면 따르지 않음 ──
set_theme("light")
theme._system_dark = lambda: True
hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
pump(10)
chk(not theme.is_dark() and not dark_pal(), "C1. '밝게' 고정 — Windows 가 다크여도 그대로")

# ── D. 자동을 고를 때 되부르기 없음 ──
theme._system_dark = lambda: False
calls["n"] = 0
set_theme("auto")
pump(10)
chk(calls["n"] == 1, "D1. '자동' 을 고를 때 apply_theme 은 한 번(고정 풀기 신호로 되부르지 않음)", str(calls))
if _orig_sys is not None:
    theme._system_dark = _orig_sys

# ── E. 실제 Windows 플랫폼(자식 프로세스) — 오프스크린은 setColorScheme 고정이 일어나지 않아 A 만으로는 원인을 못 잡는다 ──
#   다크 → 자동 뒤 is_dark 가 이 PC 의 Windows 앱 모드(레지스트리 AppsUseLightTheme)와 같아야 한다(창은 띄우지 않는다).
if sys.platform == "win32" and os.environ.get("POLYPDF_THEME_AUTO_CHILD") != "1":
    import subprocess, winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            sys_dark = winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        sys_dark = False
    code = ("import os,sys;sys.path.insert(0,%r);from PyQt6.QtCore import QStandardPaths;"
            "QStandardPaths.setTestModeEnabled(True);from PyQt6.QtWidgets import QApplication;"
            "a=QApplication(sys.argv[:1]);from viewer import theme;"
            "theme.apply_app('dark');theme.apply_app('light');theme.apply_app('dark');"
            "print('DARK=%%d' %% theme.apply_app('auto'), flush=True);os._exit(0)") % HERE
    env = dict(os.environ, QT_QPA_PLATFORM="windows", POLYPDF_THEME_AUTO_CHILD="1")
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    got = "DARK=1" in r.stdout
    chk(("DARK=" in r.stdout) and got == sys_dark,
        "E1. 실제 Windows 플랫폼 — 다크 → 자동이면 Windows 앱 모드대로(%s)" % ("다크" if sys_dark else "밝게"),
        r.stdout[-200:] + r.stderr[-300:])

print()
print("ALL PASS" if not fails else "%d FAIL: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(0 if not fails else 1)
