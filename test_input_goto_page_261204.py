# -*- coding: utf-8 -*-
"""261204-18: 쪽 번호로 가기 Ctrl+G — 아래쪽 쪽 번호 칸에 커서·글 전체 선택 (입력 SOT §3.2.5 · 디자인 SOT §2.20).

사용자 지시: "페이지번호 찾아가기 단축키를 Ctrl+g (워드 단축키와 동일)로 설정해. 이 경우 하단의 페이지번호 박스로 커서가
이동해서 수정할 수 있도록해"

A. 빈 본문에서 실제 Ctrl+G → 아무 일 없음(칸에 커서가 가지 않는다)
B. 문서를 연 뒤 본문에서 실제 Ctrl+G → 칸에 커서·글 전체 선택 · 숫자 쓰고 Enter → 그 쪽 · 커서는 본문으로 돌아온다
C. Ctrl+G → 숫자 → Esc → 쪽 그대로·칸 글 그대로·커서 본문으로
D. 2단 — 활성 창(오른쪽)의 칸으로 간다, 빈 오른쪽 창이면 아무 일 없음
E. 단축키 표·단축키 창(`ShortcutsPanel`)에 goto_page = Ctrl+G, 다른 기본 키와 겹치지 않음
F. 칸 툴팁 끝에 지금 키(key_hints — 단추가 아닌 칸에도)
G. 설정 판 17 — 사용자가 다른 id 에 Ctrl+G 를 줬으면 goto_page 를 비운다, 아니면 손대지 않는다
수정 전 코드: Ctrl+G 가 어디에도 없어 칸에 커서가 가지 않는다(B·D·E·F·G 실패).
"""
import os, sys, time, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import Qt, QStandardPaths, QCoreApplication, QEvent, QPoint
from PyQt6.QtGui import QHelpEvent, QKeySequence
from PyQt6.QtWidgets import QApplication, QToolTip
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_goto_page_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "쪽 번호로 가기 Ctrl+G", echo=False)   # §14.7.2 의 6
fails = []
CTRL = Qt.KeyboardModifier.ControlModifier


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(ms=300):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(10)


def wait(cond, ms=8000):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        if cond():
            return True
        app.processEvents(); QTest.qWait(20)
    return cond()


def key(k, mod=Qt.KeyboardModifier.NoModifier):
    """실제 키 — 지금 커서가 있는 위젯에(창 단축키는 Qt 가 ShortcutOverride·단축키 지도로 고른다)."""
    w = QApplication.focusWidget() or mw
    QTest.keyClick(w, k, mod)
    spin(120)


def focus_in(w) -> bool:
    f = QApplication.focusWidget()
    return f is not None and (f is w or w.isAncestorOf(f))


errs = []
sys.excepthook = lambda t, v, tb: errs.append(f"{t.__name__}: {v}")
root = Path(tempfile.mkdtemp(prefix="polypdf_goto_page_"))
mw = None
try:
    import test_fixtures as _TFX; _TFX.autotag_off()
    pdf = root / "ten.pdf"
    d = fitz.open()
    for k in range(10):
        d.new_page().insert_text((50, 80), f"page {k + 1}")
    d.save(str(pdf)); d.close()

    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1200, 800); mw.show(); mw.activateWindow(); app.processEvents()
    spin(400)
    mv0 = mw._mv[0]
    sp0 = mv0.page_nav.spin

    # ── A 빈 본문 ──
    mv0.view.setFocus(); spin(50)
    key(Qt.Key.Key_G, CTRL)
    chk(not focus_in(sp0), "A 빈 본문 Ctrl+G — 칸에 커서가 가지 않는다", repr(QApplication.focusWidget()))

    # ── B 문서 열고 Ctrl+G → 숫자·Enter ──
    mw.open_pdf(pdf)
    _TFX.wait_main_open(mw)                           # §14.7.2 의 28
    chk(wait(lambda: mv0._doc is not None and mv0._doc.page_count == 10), "B0 PDF 열림")
    spin(400)
    mv0.view.setFocus(); spin(50)
    chk(focus_in(mv0.view), "B0 본문에 커서")
    key(Qt.Key.Key_G, CTRL)
    chk(focus_in(sp0), "B1 Ctrl+G → 쪽 번호 칸에 커서", repr(QApplication.focusWidget()))
    chk(sp0.lineEdit().selectedText() == sp0.lineEdit().text() == "1",
        "B2 칸 글 전체 선택", repr((sp0.lineEdit().selectedText(), sp0.lineEdit().text())))
    QTest.keyClicks(QApplication.focusWidget(), "7"); spin(50)
    chk(sp0.lineEdit().text() == "7", "B3 숫자가 고른 글을 바꾼다", sp0.lineEdit().text())
    key(Qt.Key.Key_Return)
    chk(wait(lambda: mv0.current_page() == 6, 3000), "B4 Enter → 7쪽(0부터 6)", str(mv0.current_page()))
    spin(100)
    chk(focus_in(mv0.view), "B5 Enter 뒤 커서는 본문으로", repr(QApplication.focusWidget()))

    # ── C Esc ──
    key(Qt.Key.Key_G, CTRL)
    chk(focus_in(sp0), "C1 다시 Ctrl+G → 칸")
    QTest.keyClicks(QApplication.focusWidget(), "3"); spin(50)
    key(Qt.Key.Key_Escape)
    spin(200)
    chk(mv0.current_page() == 6, "C2 Esc → 쪽 그대로", str(mv0.current_page()))
    chk(sp0.lineEdit().text() == "7", "C3 Esc → 칸 글 되돌림", sp0.lineEdit().text())
    chk(focus_in(mv0.view), "C4 Esc 뒤 커서는 본문으로", repr(QApplication.focusWidget()))

    # ── D 2단 활성 창 ──
    mw._toggle_split(True); spin(400)
    mv1 = mw._mv[1]
    sp1 = mv1.page_nav.spin
    mw._set_active_pane(1); spin(100)
    if mv1._doc is not None:
        mv1.close_document() if hasattr(mv1, "close_document") else None
    if mv1._doc is None and not mv1._is_image:
        mv1.view.setFocus(); spin(50)
        key(Qt.Key.Key_G, CTRL)
        chk(not focus_in(sp1) and not focus_in(sp0), "D1 빈 오른쪽 창이 활성이면 아무 일 없음", repr(QApplication.focusWidget()))
    mv1.load_document(pdf, 2); _TFX.wait_main_open(mw); spin(300)
    mw._set_active_pane(1); mv1.view.setFocus(); spin(80)
    key(Qt.Key.Key_G, CTRL)
    chk(focus_in(sp1) and not focus_in(sp0), "D2 2단 — 활성(오른쪽) 창의 칸으로", repr(QApplication.focusWidget()))
    key(Qt.Key.Key_Escape)
    mw._toggle_split(False); spin(300)

    # ── E 단축키 표 ──
    sd = getattr(mw, "_sc_defs", {})
    chk(sd.get("goto_page", (None, None))[1] == "Ctrl+G", "E1 _sc_defs goto_page 기본 Ctrl+G", repr(sd.get("goto_page")))
    others = [s for s, m in sd.items() if s != "goto_page" and QKeySequence(m[1]) == QKeySequence("Ctrl+G")]
    chk(not others, "E2 다른 기본 키와 겹치지 않음", repr(others))
    from viewer.widgets.shortcuts_dialog import ShortcutsPanel
    pan = ShortcutsPanel(sd, {})
    ed = pan._edits.get("goto_page")
    chk(ed is not None and ed.keySequence() == QKeySequence("Ctrl+G"), "E3 단축키 창에 쪽 번호로 가기 = Ctrl+G")
    pan.deleteLater()

    # ── F 툴팁 키 ──
    from viewer.widgets import key_hints as _kh
    native = QKeySequence("Ctrl+G").toString(QKeySequence.SequenceFormat.NativeText)
    chk(_kh.key_for(sp0) == native, "F1 칸의 키 = Ctrl+G", repr(_kh.key_for(sp0)))
    _kh.install(app)
    QToolTip.hideText(); spin(30)
    c = sp0.rect().center()
    app.sendEvent(sp0, QHelpEvent(QEvent.Type.ToolTip, c, sp0.mapToGlobal(c)))
    spin(80)
    tt = QToolTip.text()
    chk(QToolTip.isVisible() and ("쪽 번호" in tt or "page" in tt.lower()) and ("<img" in tt or native in tt),
        "F2 칸 툴팁에 키캡", repr(tt[:120]))

    # ── G 설정 판 17 ──
    from viewer import settings_store as ss
    g1 = ss._migrate({"schema_version": 16, "preferences": {"shortcuts": {"search_focus": "Ctrl+G"}}})
    chk(g1["schema_version"] >= 17 and g1["preferences"]["shortcuts"].get("goto_page") == "",
        "G1 다른 id 가 Ctrl+G 면 goto_page 비움", repr(g1))
    g2 = ss._migrate({"schema_version": 16, "preferences": {"shortcuts": {"search_focus": "Ctrl+F"}}})
    chk("goto_page" not in g2["preferences"]["shortcuts"], "G2 겹치지 않으면 손대지 않는다(기본 Ctrl+G)", repr(g2))
    g3 = ss._migrate(dict(g1))
    chk(g3 == g1, "G3 다시 돌려도 같다")

    chk(not errs, "처리되지 않은 예외 없음", repr(errs[:3]))
except Exception as e:
    import traceback; traceback.print_exc()
    chk(False, "검사 중 예외", repr(e))
finally:
    try:
        mw.close()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print("FAILS:", len(fails))
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
