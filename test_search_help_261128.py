# -*- coding: utf-8 -*-
"""261128-9·261128-34(검색창 SOT §4.1·§4.3): 한국어 화면엔 Aa 가 없고(대소문자 구분 늘 끔), `.*` Shift+클릭·검색칸 F1 이 검색 도움말 창을 연다.

사용자 지시 '대소문자 구분 버튼은 한글모드에서 안보이게 해(기본 대소문자 구분 안함)', '정규식에서 해당 설명 내용이 호버될 때 ? 등을 눌러 …
별도의 창으로 볼 수 있도록 해. 사용 방법 설명시 가장 많이 사용하는 내용을 앞에 설명해'. 결정 '한글모드 = 화면 언어 한국어'·'[?] 단추 + 풍선 안내'·'& 는 AND 가 아니라고 안내'.
  A  ko: Aa 단추가 숨고, 기억된 search_case·즐겨찾기 case 가 켜져 와도 mode() 는 대소문자 구분 끔
  B  ko: [?] 단추는 없다(261128-34), .* 풍선 끝에 'Shift+클릭·F1' 안내, 실제 마우스로 .* 를 Shift+클릭하면 비모달 도움말 창 —
     정규식 켬/끔은 그대로(두 번 Shift+클릭해도 창은 하나), 보통 클릭은 종전대로 켬/끔, 검색칸에서 F1 도 같은 창
  C  도움말 차례 = 많이 쓰는 것 먼저(보통 검색 → 연산자 → 정규식), 띄어쓰기 AND·& 안내·.* 가 정규식 절 첫 줄, ko 엔 Aa 절 없음
  D  en: Aa 가 보이고 켜면 대소문자 구분, Aa 풍선에도 안내, 도움말은 영어·Aa 절 있음
  E  탭 줄 검색창(MainWindow.toolbar_search)에서 F1 → 같은 도움말 창
261128-34 앞 코드는 [?] 단추가 있고 .* Shift+클릭이 정규식을 켜며 창을 열지 않아 실패한다.
"""
import os, sys, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("POLYPDF_LANG", None)
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(120, exit=True)

from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QToolButton
from PyQt6.QtTest import QTest
app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(echo=False)
from viewer import i18n
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, ("" if c else extra))
    if not c:
        fails.append(m)


def bar():
    from viewer.widgets.search_panel import SearchBar
    host = QWidget(); lay = QVBoxLayout(host)
    sb = SearchBar(); lay.addWidget(sb)
    host.resize(700, 60); host.show(); QTest.qWait(50)
    return host, sb


try:
    # ── ko ──
    i18n.install(app, "ko")
    host, sb = bar()
    chk(not sb.btn_case.isVisible() and sb.btn_regex.isVisible(), "A ko: Aa 는 숨고 .* 는 보인다")
    sb.set_mode(True, False)                         # 기억된 search_case·즐겨찾기 case 가 켜져 왔다
    chk(sb.mode() is None, "A ko: 켜진 case 가 와도 대소문자 구분은 끔", str(sb.mode()))
    sb.set_mode(True, True)
    chk(sb.mode() == (False, True), "A ko: 정규식은 그대로", str(sb.mode()))
    tip = sb.btn_regex.toolTip()
    chk("Shift+클릭" in tip and "F1" in tip and "[?]" not in tip, "B ko: .* 풍선 끝에 Shift+클릭·F1 안내", tip)
    chk(getattr(sb, "btn_help", None) is None and not any(b.text() == "?" for b in sb.findChildren(QToolButton)),
        "B ko: [?] 단추는 없다")
    from viewer.widgets import search_help
    search_help._dlg = None
    sb.set_mode(False, False)
    QTest.mouseClick(sb.btn_regex, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier); QTest.qWait(100)
    d1 = search_help._dlg
    chk(d1 is not None and d1.isVisible() and not d1.isModal(), "B .* Shift+클릭 → 비모달 도움말 창")
    chk(not sb.btn_regex.isChecked(), "B Shift+클릭은 정규식 켬/끔을 바꾸지 않는다")
    QTest.mouseDClick(sb.btn_regex, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier); QTest.qWait(100)
    chk(search_help._dlg is d1 and not sb.btn_regex.isChecked(), "B 다시 Shift+클릭해도 창은 하나·켬/끔 그대로")
    QTest.mouseClick(sb.btn_regex, Qt.MouseButton.LeftButton); QTest.qWait(50)
    chk(sb.btn_regex.isChecked(), "B 보통 클릭은 종전대로 정규식을 켠다")
    sb.btn_regex.setChecked(False)
    d1.close(); QTest.qWait(50)
    host.activateWindow(); QTest.qWaitForWindowActive(host)   # 칸에 커서가 있는 실제 상황 = 그 창이 활성(단축키는 활성 창에서만)
    sb.edit.setFocus(); QTest.qWait(50)
    QTest.keyClick(sb.edit, Qt.Key.Key_F1); QTest.qWait(100)
    chk(search_help._dlg is d1 and d1.isVisible(), "B 검색칸에서 F1 → 같은 도움말 창")
    txt = d1.browser.toPlainText()
    i_basic, i_ops, i_rx = txt.find("보통 검색"), txt.find("연산자"), txt.find("정규식")
    chk(0 <= i_basic < i_ops < i_rx, "C 차례 = 보통 검색 → 연산자 → 정규식", "%d %d %d" % (i_basic, i_ops, i_rx))
    chk("띄어쓰기" in txt and "& 는 AND 가 아니라" in txt, "C 띄어쓰기 AND 와 & 안내")
    rx_part = txt[i_rx:]
    chk(rx_part.find(".*") >= 0 and rx_part.find(".*") < rx_part.find("\\d"), "C 정규식 절은 .* 가 먼저")
    chk("[Aa]" not in txt, "C ko: Aa 절은 없다")
    chk("(?-i:ASTM)" in rx_part, "C 정규식 절에 (?-i:…) 대소문자 가리기 줄(261128-38 — 한국어 화면엔 Aa 가 없다)")
    d1.close(); host.close()

    # ── en ──
    i18n.install(app, "en")
    search_help._dlg = None
    host, sb = bar()
    chk(sb.btn_case.isVisible(), "D en: Aa 가 보인다")
    sb.set_mode(True, False)
    chk(sb.mode() == (True, False), "D en: 켜면 대소문자 구분", str(sb.mode()))
    chk("F1" in sb.btn_case.toolTip() and "Shift" in sb.btn_case.toolTip(), "D en: Aa 풍선에도 안내", sb.btn_case.toolTip())
    QTest.mouseClick(sb.btn_regex, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier); QTest.qWait(100)
    txt = search_help._dlg.browser.toPlainText() if search_help._dlg else ""
    chk("[Aa]" in txt and "Ordinary search" in txt, "D en: 영어 도움말·Aa 절", txt[:80])
    if search_help._dlg:
        search_help._dlg.close()
    host.close()

    # ── E: 탭 줄 검색창 F1 ──
    i18n.install(app, "ko")
    search_help._dlg = None
    from PyQt6.QtCore import QCoreApplication
    QCoreApplication.setApplicationName("polypdf_srch_help_%d" % os.getpid())
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1200, 800); mw.show(); QTest.qWait(200)
    mw.toolbar_search.setFocus(); QTest.qWait(50)
    QTest.keyClick(mw.toolbar_search, Qt.Key.Key_F1); QTest.qWait(150)
    chk(search_help._dlg is not None and search_help._dlg.isVisible(), "E 탭 줄 검색창에서 F1 → 도움말 창")
    # 261128-38(결정 '검색칸에서는 도움말이 이김'): 단축키 창에서 F1 을 다른 명령에 준 것과 같은 창 단축키가 있어도
    #   검색칸 F1 은 도움말(종전 칸 QShortcut 은 겹쳐 둘 다 듣지 않았다), 다른 곳의 F1 은 그 명령
    from PyQt6.QtGui import QAction, QKeySequence
    hits = []
    # 261204-26: 기본 F1 = 도움말(help) — 단축키 창에서 F1 을 다른 명령에 주면 help 의 키는 비워진다(겹침 금지), 그대로 흉내
    mw._apply_shortcuts({"help": ""})
    ua = QAction("user F1", mw); ua.setShortcut(QKeySequence("F1")); ua.triggered.connect(lambda: hits.append(1)); mw.addAction(ua)
    search_help._dlg.close(); search_help._dlg = None
    mw.activateWindow(); QTest.qWaitForWindowActive(mw)
    mw.toolbar_search.setFocus(); QTest.qWait(50)
    QTest.keyClick(mw.toolbar_search, Qt.Key.Key_F1); QTest.qWait(150)
    chk(search_help._dlg is not None and search_help._dlg.isVisible() and not hits,
        "E 사용자가 F1 을 다른 명령에 줘도 검색칸 F1 은 도움말", str(hits))
    if search_help._dlg:
        search_help._dlg.close()
    mw.activateWindow(); QTest.qWaitForWindowActive(mw)
    mw.main_view.setFocus(); QTest.qWait(50)
    QTest.keyClick(mw.main_view, Qt.Key.Key_F1); QTest.qWait(150)
    chk(hits == [1], "E 검색칸 밖의 F1 은 사용자 명령", str(hits))
except SystemExit as e:
    print("멈춤 -", e)
except Exception:
    import traceback; traceback.print_exc()
    fails.append("예외")

print()
print("FAILED:", len(fails)) if fails else print("ALL PASS")
sys.stdout.flush()
os._exit(1 if fails else 0)
