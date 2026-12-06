"""261205-6 그룹 표시 `보기`·`최근`·`등록`·`추가` (offscreen). 디자인 SOT §2.9.4·§2.9.5.

사용자 지시 '환경설정의 그룹표시에 [표시] 보기 추가', 결정 '탭 위에도'·'즐겨찾기 셋도 넣기'.
A 모음 관리 `그룹 표시` 목록 = 탭 차례 여덟, 이름 〔표시〕 …
B 보기 탭 첫 무리(1단·2단) 바깥 왼쪽에 글자 `보기` — 1단 단추보다 왼쪽
C 즐겨찾기 탭의 글자 표시 셋이 목록의 그 액션과 같은 객체
D 모음에 mark.view·mark.recent 를 넣으면 모음 줄에 그 글자 표시가 그 자리에 보인다
수정 전 코드로 실패(목록 넷·보기 탭 표시 없음).
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(__file__))

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)
from PyQt6.QtCore import QCoreApplication as _QCA
_QCA.setApplicationName("polypdf_group_marks_%d" % os.getpid())

import modal_guard
modal_guard.install(label=lambda: "그룹 표시", echo=False)
from viewer.app import MainWindow
from viewer.widgets.ribbon import COLLECTION, SEP, cmd_id

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


mw = MainWindow()
mw.resize(1920, 900)
mw.show()
QTest.qWait(80)
rb = mw._ribbon

# A
cat, labels = mw.ribbon_catalog()
want = ["mark.open", "mark.save", "mark.recent", "mark.reg", "mark.add", "mark.view", "mark.create", "mark.pdf"]
chk(cat[-1][0] == "그룹 표시" and cat[-1][1] == want, "A 그룹 표시 목록 = 탭 차례 여덟", str(cat[-1]))
chk([labels.get(k) for k in want[2:6]] == ["〔표시〕 최근", "〔표시〕 등록", "〔표시〕 추가", "〔표시〕 보기"],
    "A 이름 〔표시〕 최근·등록·추가·보기", str([labels.get(k) for k in want]))

# B
rb.select("view"); QTest.qWait(50)
row = rb.row("view")
g = row.groups()
first = g[0] if g else []
chk(len(first) == 3 and first[0].property("ribbonMark") and first[0].text() == "보기"
    and first[1].text() == "1단" and first[0].x() + first[0].width() <= first[1].x(),
    "B 보기 탭 첫 무리 바깥 왼쪽 글자 '보기'", str([w.text() for w in first]))
chk(mw._marks["mark.view"].property("mark_id") == "mark.view", "B 표시에 mark_id")

# C
rb.select("favorites") if "favorites" in rb.keys() else None
QTest.qWait(50)
fav_menu_marks = [a for a in mw.menu_favorites.actions() if a.property("ribbonMark")]
chk([id(a) for a in fav_menu_marks[:3]] == [id(mw._marks[k]) for k in ("mark.recent", "mark.reg", "mark.add")],
    "C 즐겨찾기 탭 글자 표시 셋 = 목록의 같은 액션", str(len(fav_menu_marks)))

# D
mw._prefs["ribbon_collection"] = ["mark.view", "view.single", "view.split", SEP, "mark.recent", "file.recent"]
mw._apply_collection()
rb.select(COLLECTION); QTest.qWait(50)
crow = rb.row(COLLECTION)
ids = [cmd_id(a) or a.property("mark_id") or ("|" if a.isSeparator() else None) for a in crow.actions()]
ids = [i for i in ids if i]
chk(ids == ["mark.view", "view.single", "view.split", "|", "mark.recent", "file.recent"], "D 모음 차례 그대로", str(ids))
texts = [w.text() for w in sum(crow.groups(), []) if w.property("ribbonMark")]
chk(texts == ["보기", "최근"], "D 모음 줄에 글자 표시 '보기'·'최근'", str(texts))

mw.close()
print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
