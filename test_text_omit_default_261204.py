"""261204-10 — 텍스트 창 '표 생략' 이 처음부터 켜져 있다(텍스트 창 SOT §3.3).

A 새 텍스트 창: '표 생략' 체크가 켜져 있고 omit_tables() 가 True
B 끄면 False, 다시 켜면 True(사용자가 바꿀 수 있다)
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QApplication

QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

from viewer.widgets.text_panel import TextPanel  # noqa: E402

fails = []


def check(name, ok):
    print(("통과 " if ok else "실패 ") + name)
    if not ok:
        fails.append(name)


tp = TextPanel()
check("A 새 창 — '표 생략' 켜짐", tp.cb_omit.isChecked())
check("A omit_tables() 가 True", tp.omit_tables() is True)
tp.cb_omit.setChecked(False)
check("B 끄면 omit_tables() 가 False", tp.omit_tables() is False)
tp.cb_omit.setChecked(True)
check("B 다시 켜면 True", tp.omit_tables() is True)

print("실패 %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
