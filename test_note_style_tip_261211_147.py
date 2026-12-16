# -*- coding: utf-8 -*-
"""261211-147(노트 SOT §6.1.1, 디자인 SOT §2.7 '단추 오른쪽 클릭 = 옵션 메뉴'): 노트 제목1·제목2·본문 단추 툴팁 끝에
'오른쪽 클릭: 스타일 수정' 안내 — 한국어·영어 화면 모두. 수정 전 코드로 실패한다."""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_note_style_tip_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


from viewer.notes.pane import NotePane
pane = NotePane()
for key in ("h1", "h2", "body"):
    tip = pane.buttons[key].toolTip()
    chk(tip.endswith("오른쪽 클릭: 스타일 수정"), "%s 단추 툴팁 끝에 오른쪽 클릭 안내" % key, tip)
for key in ("todo", "date"):
    chk("오른쪽 클릭" not in pane.buttons[key].toolTip(), "%s 단추(옵션 메뉴 없음)에는 안내가 없다" % key)

import gettext
here = os.path.dirname(os.path.abspath(__file__))
mo = os.path.join(here, "resources/locale/en/LC_MESSAGES/polypdf.mo")   # .mo 는 추적 안 함 — 없으면(새 체크아웃) 영어 확인만 건너뜀
if not os.path.exists(mo):
    print("SKIP - 영어 번역(.mo 없음 — scripts/i18n.py compile 뒤)")
else:
    en = gettext.GNUTranslations(open(mo, "rb"))
    for k in ("제목 1 (Ctrl+1)", "제목 2 (Ctrl+2)", "본문 (Ctrl+0)"):
        s = en.gettext(k + " — 오른쪽 클릭: 스타일 수정")
        chk("Right-click" in s, "영어 번역 — %s" % k, repr(s))

print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
