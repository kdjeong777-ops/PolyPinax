# -*- coding: utf-8 -*-
"""261211-88(노트 SOT §10·텍스트 창 SOT §2·디자인 SOT §2.9.2, 사용자 지시 'note와 텍스트창의 하단 위치를 왼쪽 본화면 위치와
동일하게 아래로 … 이력 등은 메시지창 위치인 하단에').

A 텍스트 탭 — 원문 칸 아래 끝 = 본화면 아래 끝, 정보 줄(p.n · 줄 수)은 상태 줄 정보 칸에
B 노트 탭 — 편집기 아래 끝 = 본화면 아래 끝, [이력 (n)] 은 상태 줄 정보 칸에(텍스트 정보 줄은 숨음), 누르면 노트창 아래 목록
C 검색 탭이면 둘 다 숨음 · D 알림이 잠깐 덮고 지워지면 돌아옴 · E 노트를 끄면 이력 단추도 사라짐
실제 `MainWindow` 오프스크린, 시험 설정 폴더. 수정 전 코드: 실패.
"""
import os, sys, time, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_main_bottom_88")
from PyQt6.QtCore import QStandardPaths, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "본 창 아래 88", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=8.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


def bot(w, top):
    return w.mapTo(top, QPoint(0, w.height())).y()


rc = 1
try:
    from viewer.app import MainWindow
    tmp = Path(tempfile.mkdtemp(prefix="nm88_"))
    pdf = tmp / "bottom88.pdf"
    shutil.copy(fx.text_pdf(), pdf)
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1500, 900); mw.show(); pump()
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
    mw.open_pdf(pdf)
    fx.wait_main_open(mw)                                  # 검사 작성 SOT §14.7.2 의 28
    mw.act_toggle_search.setChecked(True); pump()
    tp, ctl = mw.text_panel, mw._notes_ctl
    pi = getattr(mw, "_panel_info", None)
    mvb = bot(mw.main_view, mw)

    # ── A ──
    mw.search_tabs.setCurrentWidget(tp); pump(timeout=1.0)
    pump(lambda: "줄" in tp.info.text(), 8)
    mw.status.clearMessage(); pump(timeout=0.2)
    chk(abs(bot(tp.edit, mw) - mvb) <= 6, "A1 원문 칸 아래 끝 = 본화면 아래 끝", str((bot(tp.edit, mw), mvb)))
    chk(pi is not None and pi.isAncestorOf(tp.info) and not tp.isAncestorOf(tp.info), "A2 정보 줄은 상태 줄 정보 칸에")
    pump(timeout=1.0); mw.status.clearMessage(); app.processEvents()      # 늦게 오는 알림(태그 자동 부여)은 D 가 따로 본다
    chk(tp.info.isVisible() and tp.info.text().startswith("p."), "A3 텍스트 탭이면 정보 줄 보임", repr(tp.info.text()))

    # ── B ──
    mw.search_tabs.setCurrentWidget(ctl.pane); ctl.doc_changed()
    pump(lambda: ctl._loaded_for == str(pdf), 8); pump(timeout=0.3)
    mw.status.clearMessage(); pump(timeout=0.2)
    pn = ctl.pane
    hb = pn.history.btn_toggle
    chk(abs(bot(pn.editor, mw) - mvb) <= 10, "B1 노트 편집기 아래 끝 = 본화면 아래 끝", str((bot(pn.editor, mw), mvb)))
    chk(pi is not None and pi.isAncestorOf(hb) and hb.isVisible() and hb.text().startswith("이력"), "B2 [이력 (n)] 은 상태 줄 정보 칸에", repr(hb.text()))
    chk(not tp.info.isVisible(), "B3 노트 탭이면 텍스트 정보 줄은 숨음")
    QTest.mouseClick(hb, Qt.MouseButton.LeftButton)
    pump(lambda: pn.history.list.isVisible(), 3)
    chk(pn.history.list.isVisible() and pn.isAncestorOf(pn.history.list), "B4 누르면 노트창 아래에 이력 목록")
    QTest.mouseClick(hb, Qt.MouseButton.LeftButton); pump(timeout=0.2)

    # ── C ──
    mw.search_tabs.setCurrentWidget(mw.search_area); pump(timeout=0.3)
    chk(not hb.isVisible() and not tp.info.isVisible(), "C1 검색 탭이면 둘 다 숨음")
    mw.search_tabs.setCurrentWidget(tp); pump(timeout=0.3)

    # ── D ──
    mw.status.showMessage("알림 88", 5000); pump(timeout=0.2)
    chk(not tp.info.isVisible(), "D1 알림이 뜨면 잠깐 덮음")
    mw.status.clearMessage(); pump(timeout=0.2)
    chk(tp.info.isVisible(), "D2 알림이 지워지면 돌아옴")

    # ── E ──
    mw._apply_prefs({**mw._prefs, "notes": {"on": False}}); pump(timeout=0.5)
    items = [pi.layout().itemAt(i).widget() for i in range(pi.layout().count())] if pi is not None else []
    chk(pi is not None and all(not (w is not None and w.objectName() == "note_history_toggle" and w.isVisible()) for w in items),
        "E1 노트를 끄면 이력 단추도 사라짐", str([w.objectName() for w in items if w is not None]))
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
