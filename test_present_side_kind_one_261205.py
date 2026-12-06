# -*- coding: utf-8 -*-
"""261205-42(점검 261205-39 L5): 발표 우측 패널 기본 내용은 `pres_side_panel.SIDE_KINDS[0]` 한 곳 — 발표 SOT §6.5.

  K1 앱·발표 제어(app.py·present_controller.py)의 `presentation_side_kind` 줄에 "translate" 글자 사본이 없다
  K2 기본값 = SIDE_KINDS[0](설정 기본 표)
**수정 전 코드로 실패**(글자 다섯 곳).
"""
import os, re, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


for rel in ("viewer/app.py", "viewer/present_controller.py"):
    src = open(os.path.join(HERE, rel), encoding="utf-8").read().splitlines()
    hits = []
    for i, ln in enumerate(src):
        near = " ".join(src[max(0, i - 1):i + 1])
        if '"translate"' in ln.split("#")[0] and ("side_kind" in near or '"kind"' in ln):
            hits.append("%d: %s" % (i + 1, ln.strip()))
    chk(not hits, "K1 %s 에 패널 기본 내용 글자 사본 없음" % rel, str(hits))

from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer.widgets.pres_side_panel import SIDE_KINDS
src = open(os.path.join(HERE, "viewer/app.py"), encoding="utf-8").read()
chk(re.search(r'"presentation_side_kind":\s*_SIDE_KINDS\[0\]', src) is not None and SIDE_KINDS[0] == "translate",
    "K2 설정 기본표의 기본 내용 = SIDE_KINDS[0](번역)")

print()
print("실패 %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
