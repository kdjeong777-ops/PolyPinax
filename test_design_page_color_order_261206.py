# -*- coding: utf-8 -*-
"""261205-58(점검 261205-47 L6, 디자인 SOT §2.26): 바탕색 메뉴 차례의 원본은 `page_color.CHOICES` 하나.
`page_color_ui.labels()` 는 차례를 따로 적지 않고 CHOICES 에서 만든다 — CHOICES 를 바꾸면 메뉴가 따라온다.
수정 전 코드는 차례를 고정해 두 번째 검사가 실패한다."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QApplication

QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

from viewer import page_color as PC
from viewer import page_color_ui as UI

fails = []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + (" — " + str(info) if info and not ok else ""))
    if not ok:
        fails.append(name)


# 1. 지금 차례 = CHOICES, 모든 값에 이름
check("labels 차례 = CHOICES", tuple(UI.labels()) == PC.CHOICES, tuple(UI.labels()))
check("모든 값에 이름", all(UI.labels().get(c) for c in PC.CHOICES))

# 2. CHOICES 를 바꾸면 labels·실제 메뉴가 따라온다(차례 원본이 한 곳)
orig = PC.CHOICES
try:
    PC.CHOICES = ("dark", "sepia", "default")
    got = tuple(UI.labels())
    check("CHOICES 바꾸면 labels 따라옴", got == PC.CHOICES, got)
    m = UI.build_menu(None, lambda: "default", lambda md: None, "t_pc")
    names = tuple(a.objectName()[len("t_pc_"):] for a in m.actions())
    check("CHOICES 바꾸면 메뉴 차례 따라옴", names == PC.CHOICES, names)
finally:
    PC.CHOICES = orig

print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
