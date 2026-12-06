# -*- coding: utf-8 -*-
"""261130-11(사용자 지시 '해시태그 편집에서 해시태그가 옆으로 길게 나와 창의 폭이 화면을 벗어남. 폭을 적절하게 수정'):
해시태그 편집 창(TagEditDialog)의 칩 줄은 흐르는 줄 — 태그가 많아도 창 폭이 늘지 않고 줄을 바꾼다 (태그 SOT §8.1, 디자인 SOT §2.15).

A. 기존 태그 40개·자동 태그 12개·제안 칩이 있어도 창의 최소 폭이 600 을 넘지 않는다(종전: 칩 폭의 합 — 수천 px)
B. 띄운 창의 폭은 화면 안쪽, 모든 칩이 그 줄 위젯 안에(오른쪽 끝이 넘지 않는다) — 여러 줄로 나뉜다
C. 높이는 지금 폭에서 필요한 높이(흐르는 줄이 겹치지 않는다 — 버튼 줄이 마지막 칩 아래)
D. 자동 태그 칩과 그 압정은 같은 줄(한 덩이)
수정 전 코드로 실패한다(A·B).
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QApplication, QPushButton, QDialogButtonBox

QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

FAIL = []


def chk(ok, name, detail=""):
    print(("PASS - " if ok else "FAIL - ") + name + (("  " + str(detail)) if (detail and not ok) else ""))
    if not ok:
        FAIL.append(name)


def pump(n=20):
    for _ in range(n):
        app.processEvents()


from viewer.widgets.tag_edit_dialog import TagEditDialog

existing = ["긴태그이름보기%02d" % i for i in range(40)]
auto = ["자동태그길게%02d" % i for i in range(12)]
sugg = [{"tag": "제안기존%02d" % i, "score": 0.5, "kind": "existing"} for i in range(6)] + \
       [{"tag": "새후보%02d" % i, "score": 0.4, "kind": "new"} for i in range(4)]
dlg = TagEditDialog("시험 파일", ["수동"], existing, None, auto_tags=auto,
                    auto_conf={t: 0.6 for t in auto}, suggestions=sugg)

# A
mw = dlg.minimumSizeHint().width()
chk(mw <= 600, "A 최소 폭이 칩 수로 늘지 않는다(<= 600)", mw)

# B
dlg.show(); pump(40)
av = dlg.screen().availableGeometry() if dlg.screen() else None
chk(av is None or dlg.width() <= av.width(), "B 창 폭이 화면 안쪽", (dlg.width(), av.width() if av else None))
chips = [b for b in dlg.findChildren(QPushButton) if b.text().startswith("#") or b.text().startswith("·#")]
chk(len(chips) >= 40 + 12, "B 칩을 모두 만들었다", len(chips))
over = []
for b in chips:
    right = b.mapTo(dlg, b.rect().topRight()).x()
    if right > dlg.width():
        over.append((b.text(), right))
chk(not over, "B 칩의 오른쪽 끝이 창 안", over[:5])
ys = {b.mapTo(dlg, b.rect().topLeft()).y() for b in chips if b.text().startswith("#긴태그")}
chk(len(ys) >= 2, "B 기존 태그 칩이 여러 줄로 나뉜다", sorted(ys))

# C
bb = dlg.findChild(QDialogButtonBox)
last = max(b.mapTo(dlg, b.rect().bottomLeft()).y() for b in chips)
chk(bb is not None and bb.mapTo(dlg, bb.rect().topLeft()).y() > last, "C 버튼 줄이 마지막 칩 아래(겹치지 않는다)",
    (bb.mapTo(dlg, bb.rect().topLeft()).y() if bb else None, last))

# D
for t, chip in dlg._rej_btns.items():
    pin = dlg._pin_btns[t]
    cy = chip.mapTo(dlg, chip.rect().center()).y()          # 높이가 달라 가운데로 센다
    py = pin.mapTo(dlg, pin.rect().center()).y()
    if abs(cy - py) > 3 or pin.mapTo(dlg, pin.rect().topLeft()).x() < chip.mapTo(dlg, chip.rect().topRight()).x():
        chk(False, "D 칩과 압정이 같은 줄", t)
        break
else:
    chk(True, "D 칩과 압정이 같은 줄")
dlg.close()

print("ALL PASS" if not FAIL else "FAILED %d" % len(FAIL))
sys.stdout.flush(); os._exit(1 if FAIL else 0)
