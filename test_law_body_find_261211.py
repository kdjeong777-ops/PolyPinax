# -*- coding: utf-8 -*-
"""261211-100(법령 SOT §4.1, 사용자 지시): 법령·건설기준·특허 창 '본문 검색' — 이름 검색 칸 오른쪽 같은 줄.

세 창마다(메인 창에 연 채, 실제 키 이벤트):
A. '본문 검색' 칸이 검색줄에서 이름 검색 칸 오른쪽·같은 줄에 있다
B. 결과가 없으면 결과 목록이 숨는다(종전 떠 있는 상자의 흰 빈 칸이 본문을 가림) · 메인 창에 떠 있는 상자가 없다
C. 친 글로 찾으면 결과 목록이 검색줄 아래 레이아웃 안(본문 위를 덮지 않음)·높이는 줄 수만큼
D. 칸에서 ↓ 를 누르면 다음 항목 → 본문 커서가 그 일치로(본문이 그 자리로 스크롤), ↑ 는 되돌아옴
E. 메인 검색바 Enter(action_search)·Ctrl+F 가 이 칸으로
F. 칸에서 Esc = 칸 비우기(창은 그대로)
수정 전 코드는 A~F 가 실패한다(칸이 없고 떠 있는 상자 `content_find_overlay` 를 씀).
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
from PyQt6.QtWidgets import QApplication, QWidget
app = QApplication.instance() or QApplication(sys.argv[:1])
QStandardPaths.setTestModeEnabled(True)                     # 검사 작성 SOT §14.7.2 — 실제 설정 폴더를 쓰지 않는다
QCoreApplication.setApplicationName("polypdf_body_find_%d" % os.getpid())
import modal_guard                                          # §14.7.2-6: 메인 창을 띄우는 검사는 모달을 닫는다
modal_guard.install(label=lambda: "본문 검색", echo=False)
from PyQt6.QtTest import QTest

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, ("" if cond else str(extra)), flush=True)
    if not cond:
        fails.append(msg)


def spin(n=5):
    for _ in range(n):
        app.processEvents()


from viewer.app import MainWindow
mw = MainWindow()
mw.resize(1500, 950)
mw.show()
for _k in ("law_oc", "kcsc_key", "kipo_signkey"):
    mw._prefs[_k] = "TESTKEY"                               # 패널이 만들어지게(네트워크 호출 없음)

# 일치 셋 — 셋째는 멀리 아래(스크롤해야 보임)
FILLER = "".join("<p>채움 문단 %d 입니다.</p>" % i for i in range(120))
#   QTest.keyClicks 는 한글 글자를 치면 이 판 Qt 에서 프로세스가 죽는다(실측 종료 127) — 칠 검색어는 영문 낱말
HTML = "<p>제1조(목적) 이 법은 alpha 본문이다.</p>%s<p>둘째 alpha 자리</p>%s<p>셋째 alpha 자리</p>" % (FILLER, FILLER)


def rect_in(w, panel):
    tl = w.mapTo(panel, QPoint(0, 0))
    return tl.x(), tl.y(), w.width(), w.height()


PANELS = [("법령", "_open_law", "_close_law", "_law_panel"),
          ("건설기준", "_open_kcsc", "_close_kcsc", "_kcsc_panel"),
          ("특허", "_open_kipo", "_close_kipo", "_kipo_panel")]

for label, f_open, f_close, attr in PANELS:
    print("\n[%s]" % label, flush=True)
    getattr(mw, f_open)()
    spin()
    p = getattr(mw, attr)
    bf = getattr(p, "body_find", None)
    chk(bf is not None, "%s A '본문 검색' 칸이 있다" % label)
    if bf is None:
        getattr(mw, f_close)()
        continue
    p.viewer.setHtml(HTML)
    spin()

    # A — 같은 줄·이름 칸 오른쪽
    ex, ey, ew, eh = rect_in(p.ed, p)
    bx, by, bw, bh = rect_in(bf.edit, p)
    chk(abs((ey + eh / 2) - (by + bh / 2)) < max(eh, bh) / 2 and bx >= ex + ew,
        "%s A 이름 검색 칸 오른쪽·같은 줄" % label, (ex, ey, ew, eh, bx, by, bw, bh))
    chk(bf.edit.placeholderText() == "본문 검색", "%s A 자리표시 '본문 검색'" % label, bf.edit.placeholderText())

    # B — 결과 없음: 목록 숨김·떠 있는 상자 없음
    bf.edit.setFocus(); spin()
    QTest.keyClicks(bf.edit, "nomatchq")
    spin()
    chk(not bf.results.isVisible() and bf.count.text() == "0/0", "%s B 결과가 없으면 목록이 숨는다(흰 빈 칸 없음)" % label,
        (bf.results.isVisible(), bf.count.text()))
    floating = [w for w in mw.findChildren(QWidget) if w.objectName() == "cfoverlay" and w.isVisible()]
    chk(not floating, "%s B 메인 창에 떠 있는 내용 검색 상자가 없다" % label, floating)

    # C — 결과 목록은 검색줄 아래 레이아웃 안
    bf.edit.selectAll()
    QTest.keyClicks(bf.edit, "alpha")
    spin()
    lw = bf.results
    chk(lw.isVisible() and lw.count() == 3 and bf.count.text() == "1/3", "%s C 일치 셋 — 목록 3줄·1/3" % label,
        (lw.isVisible(), lw.count(), bf.count.text()))
    _lx, ly, _lw, lh = rect_in(lw, p)
    _vx, vy, _vw, _vh = rect_in(p.viewer, p)
    chk(ly >= by + bh and ly + lh <= vy, "%s C 목록이 검색줄과 본문 사이(본문을 덮지 않음)" % label, (by + bh, ly, ly + lh, vy))
    chk(lh <= 6 * lw.sizeHintForRow(0) + 12, "%s C 목록 높이는 줄 수만큼" % label, (lh, lw.sizeHintForRow(0)))

    # D — ↓ 로 다음 항목 → 본문 커서가 그 일치로·스크롤
    pos = bf._state.get("positions") or []
    v0 = p.viewer.verticalScrollBar().value()
    QTest.keyClick(bf.edit, Qt.Key.Key_Down)
    spin()
    c = p.viewer.textCursor()
    chk(len(pos) == 3 and lw.currentRow() == 1 and c.selectionStart() == pos[1][0] and bf.count.text() == "2/3",
        "%s D ↓ → 둘째 항목·본문 커서가 둘째 일치" % label, (lw.currentRow(), c.selectionStart(), pos[1:2], bf.count.text()))
    QTest.keyClick(bf.edit, Qt.Key.Key_Down)
    spin()
    v2 = p.viewer.verticalScrollBar().value()
    chk(p.viewer.textCursor().selectionStart() == pos[2][0] and v2 > v0, "%s D ↓ 한 번 더 → 셋째 일치로 본문 스크롤" % label, (v0, v2))
    QTest.keyClick(bf.edit, Qt.Key.Key_Up)
    spin()
    chk(lw.currentRow() == 1 and p.viewer.textCursor().selectionStart() == pos[1][0], "%s D ↑ → 둘째로 돌아옴" % label)
    chk(QApplication.focusWidget() is bf.edit, "%s D 초점은 칸에 남는다" % label, QApplication.focusWidget())

    # E — 메인 검색바 Enter·Ctrl+F 가 이 칸으로
    mw.action_search("자리")
    spin()
    chk(bf.edit.text() == "자리" and bf.count.text() == "1/2", "%s E 메인 검색바 Enter → 이 칸으로 찾기" % label, (bf.edit.text(), bf.count.text()))
    p.viewer.setFocus(); spin()
    mw._focus_search()
    spin()
    chk(QApplication.focusWidget() is bf.edit and bf.edit.text() == "자리", "%s E Ctrl+F → 이 칸에 초점(글 그대로)" % label)

    # F — Esc 는 칸 비우기, 창은 그대로
    QTest.keyClick(bf.edit, Qt.Key.Key_Escape)
    spin()
    chk(bf.edit.text() == "" and getattr(mw, attr) is p and not lw.isVisible(), "%s F Esc → 칸 비움·창 그대로" % label,
        (bf.edit.text(), getattr(mw, attr) is p, lw.isVisible()))
    getattr(mw, f_close)()
    spin()

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
