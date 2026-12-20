# -*- coding: utf-8 -*-
"""261211-207: 보던 자리로 — 뒤로 Alt+←·앞으로 Alt+→ (입력 장치 SOT §3.2.8).

A. 실제 PDF 링크 누름 → Alt+← 로 그 쪽·쪽 안 자리, Alt+→ 로 다시
B. 쪽 번호 칸·썸네일 누르기·F3·책갈피(여는 길)도 · 휠·화살표·썸네일 ↑↓ 한 장은 안 적음 · 처음에는 단추가 꺼짐
C. 다른 문서로 갔다 돌아오기 · 이름 변경 · 지운 파일은 건너뜀 · 저장 물음에서 취소하면 목록 그대로
D. 2단 — 창마다 따로, 단추는 활성 창 · 마우스 옆 단추 · 리본 단추
E. 열람 이력 — 돌아가기만으로는 새 세션 없음, 스스로 넘기면 시작
F. 목록 규칙(합치기·상한·앞으로 비움) · 설정 판 21 · 사진 모드에서는 숨음
수정 전 코드: 키·단추가 없다.
"""
import os, sys, time, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(300, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QEvent, QPoint, QPointF, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_navtrail_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "보던 자리", echo=False)
import test_fixtures as fx
fx.autotag_off()
fails, errs = [], []


def hook(t, v, tb):
    import traceback
    errs.append("".join(traceback.format_exception(t, v, tb))[-600:])


sys.excepthook = hook
ALT, NM = Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.NoModifier
L, NO = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=8, ms=15):
    for _ in range(n):
        app.processEvents(); QTest.qWait(ms)


def mk(path, tag, pages=12):
    d = fitz.open()
    for i in range(pages):
        pg = d.new_page(width=595, height=842)
        pg.insert_text((72, 100), "%s page %d" % (tag, i + 1))
        if i in (3, 7):
            pg.insert_text((72, 300), "needle")
    d[0].insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(72, 400, 300, 440), "page": 8, "to": fitz.Point(0, 0)})
    d.set_toc([[1, "one", 1], [1, "six", 6]])
    d.save(str(path)); d.close()


def mouse(mv, kind, pt, button, buttons):
    vp = mv.view.viewport()
    QApplication.sendEvent(vp, QMouseEvent(kind, QPointF(pt), QPointF(vp.mapToGlobal(pt.toPoint())), button, buttons, NM))
    app.processEvents()


def click_link(mv):
    z = mv._zoom or 1.0
    p = QPointF(mv.view.mapFromScene(QPointF(150 * z, 420 * z)))
    mouse(mv, QEvent.Type.MouseButtonPress, p, L, L)
    mouse(mv, QEvent.Type.MouseButtonRelease, p, L, NO)
    spin()


root = Path(tempfile.mkdtemp(prefix="polypdf_trail_"))
try:
    a, b, c = root / "a.pdf", root / "b.pdf", root / "c.pdf"
    for p, t in ((a, "A"), (b, "B"), (c, "C")):
        mk(p, t)
    from viewer.app import MainWindow
    mw = MainWindow()
    mw.resize(1300, 800); mw.show(); mw.activateWindow(); spin()
    mw.open_pdf(str(a)); fx.wait_main_open(mw); spin(20)
    mv = mw.main_view
    cmds = getattr(mw, "_cmds", {})
    back, fwd = cmds.get("view.back"), cmds.get("view.forward")
    chk(back is not None and fwd is not None, "보기 탭 명령 view.back·view.forward 가 있다")
    if back is None:
        raise SystemExit

    def key(k, mod=ALT):
        mw.main_view.view.setFocus(); spin(2)
        QTest.keyClick(mw.main_view.view, k, mod); fx.wait_main_open(mw); spin(12)

    def where():
        f = mw.main_view.current_file()
        return (Path(str(f)).name if f else None, mw.main_view.current_page())

    # A
    chk(not back.isEnabled() and not fwd.isEnabled(), "A 처음에는 둘 다 꺼짐")
    mv._set_fit_mode(mv.FIT_WIDTH) if hasattr(mv, "_set_fit_mode") else None
    mv._fit_mode = mv.FIT_WIDTH; mv._render_current(); spin(10)
    sb = mv.view.verticalScrollBar()
    sb.setValue(int(150 * mv._zoom)); spin(6)
    y0 = sb.value() / mv._zoom
    click_link(mv)
    chk(where() == ("a.pdf", 8), "A 링크로 9쪽", str(where()))
    chk(back.isEnabled() and not fwd.isEnabled(), "A 건너뛰면 뒤로만 켜짐")
    key(Qt.Key.Key_Left)
    chk(where() == ("a.pdf", 0), "A Alt+← → 1쪽", str(where()))
    chk(y0 > 50 and abs(sb.value() / mv._zoom - y0) < 3, "A 쪽 안 자리까지", "%s %s" % (sb.value() / mv._zoom, y0))
    chk(fwd.isEnabled() and not back.isEnabled(), "A 이제 앞으로만")
    key(Qt.Key.Key_Right)
    chk(where() == ("a.pdf", 8), "A Alt+→ → 9쪽", str(where()))
    key(Qt.Key.Key_Left)
    key(Qt.Key.Key_Left)
    chk(where() == ("a.pdf", 0), "A 갈 곳이 없으면 그대로")

    # B
    T = mw._trails[0]
    T.back.clear(); T.fwd.clear()
    mv._fit_mode = mv.FIT_PAGE; mv._render_current(); spin(6)
    for _ in range(3):
        key(Qt.Key.Key_PageDown, NM)
    vp = mv.view.viewport()
    for _ in range(3):
        QApplication.sendEvent(vp, QWheelEvent(QPointF(50, 50), QPointF(vp.mapToGlobal(QPoint(50, 50))), QPoint(), QPoint(0, -120),
                                               NO, NM, Qt.ScrollPhase.NoScrollPhase, False)); spin(14, 15)
    chk(mv.current_page() > 3 and not T.back, "B PageDown·휠 넘김은 적지 않는다", "%s %s" % (mv.current_page(), T.back))
    pl = mw.page_thumbs.list
    pl.setFocus(); spin(2)
    QTest.keyClick(pl, Qt.Key.Key_Down); spin(6)
    chk(not T.back, "B 썸네일 ↓ 한 장도", str(T.back))
    at0 = mv.current_page()
    r = pl.visualItemRect(pl.item(1))
    pl.scrollToItem(pl.item(1)); spin(6)
    QTest.mouseClick(pl.viewport(), L, NM, pl.visualItemRect(pl.item(1)).center()); spin(8)
    chk(mv.current_page() == 1 and [p.page for p in T.back] == [at0], "B 썸네일 누르기는 적는다", str(T.back))
    sp = mv.spin_page
    sp.setFocus(); sp.selectAll(); QTest.keyClicks(sp, "11"); QTest.keyClick(sp, Qt.Key.Key_Return); spin(8)
    chk(mv.current_page() == 10 and [p.page for p in T.back] == [at0, 1], "B 쪽 번호 칸도", str(T.back))
    key(Qt.Key.Key_Left); key(Qt.Key.Key_Left)
    chk(mv.current_page() == at0, "B 두 번 뒤로", str(mv.current_page()))
    T.back.clear(); T.fwd.clear(); T._last = None
    mv.go_to_page(0); spin(4)
    mw._on_search_result_activated(str(a), 3, "needle"); spin(20)
    mw._on_search_result_activated(str(a), 7, "needle"); spin(10)
    mv.go_next_match(); spin(6)
    chk([p.page for p in T.back] == [0], "B 검색 결과를 잇달아 → 시작한 자리 하나", str([p.page for p in T.back]))
    key(Qt.Key.Key_Left)
    chk(mv.current_page() == 0, "B 검색 앞 자리로")
    T.back.clear(); T.fwd.clear()
    mw._on_bookmark_activated(str(a), 5); spin(12)
    chk(mv.current_page() == 5 and [p.page for p in T.back] == [0], "B 책갈피로 옮김", str(T.back))

    # C
    T.back.clear(); T.fwd.clear()
    mw._on_bookmark_activated(str(b), 2); fx.wait_main_open(mw); spin(12)
    chk(where() == ("b.pdf", 2), "C 다른 문서", str(where()))
    key(Qt.Key.Key_Left)
    chk(where() == ("a.pdf", 5), "C 뒤로 → 앞 문서 그 쪽", str(where()))
    key(Qt.Key.Key_Right)
    chk(where() == ("b.pdf", 2), "C 앞으로 → 다시", str(where()))
    a2 = root / "a2.pdf"
    mv2 = [p.path for p in T.back]
    os.rename(a, a2) if not any(str(getattr(x._doc, "path", "")) == str(a) for x in mw._mv if x._doc) else None
    mw._on_files_relocated([[str(a), str(a2)]]); spin(10)
    key(Qt.Key.Key_Left)
    chk(where() == ("a2.pdf", 5), "C 이름을 바꾼 파일로", "%s %s" % (where(), mv2))
    mw._on_bookmark_activated(str(c), 1); fx.wait_main_open(mw); spin(10)
    mw._on_bookmark_activated(str(b), 4); fx.wait_main_open(mw); spin(10)
    mw._release_file_for_test = None
    ok_del = True
    try:
        os.remove(c)
    except OSError:
        ok_del = False
    if ok_del:
        key(Qt.Key.Key_Left)
        chk(where() == ("a2.pdf", 5), "C 지운 파일은 건너뛴다", str(where()))
    else:
        print("참고 - c.pdf 를 지우지 못함(핸들)")
    # 저장 물음 취소
    mw._on_bookmark_activated(str(b), 4); fx.wait_main_open(mw); spin(8)
    keep = list(T.back)
    mw._in_edit, mw._edit_snap, mw._edit_dirty = (lambda: True), object(), True
    mw._confirm_edit_save = lambda **k: "cancel"
    key(Qt.Key.Key_Left)
    chk(where() == ("b.pdf", 4) and T.back == keep and not T.fwd, "C 저장 물음에서 취소 → 자리·목록 그대로", "%s" % (where(),))
    del mw.__dict__["_in_edit"]; mw._edit_snap = None; mw._edit_dirty = False
    del mw.__dict__["_confirm_edit_save"]

    # D
    mw._set_active_pane(0)
    mw.act_split.setChecked(True); spin(10)
    mw._on_bookmark_activated_right(str(b), 0); fx.wait_main_open(mw); spin(10)
    T1 = mw._trails[1]
    T1.back.clear(); T1.fwd.clear(); mw._trail_refresh()
    chk(mw._active_pane == 1 and not back.isEnabled(), "D 활성 창이 바뀌면 그 창의 목록")
    mw._mv[1]._fit_mode = mw._mv[1].FIT_PAGE; mw._mv[1]._render_current(); spin(4)
    click_link(mw._mv[1])
    n0 = len(T.back)
    chk(mw._mv[1].current_page() == 8 and len(T1.back) == 1 and len(T.back) == n0, "D 창마다 따로", str((len(T1.back), len(T.back))))
    mw._set_active_pane(0); spin(3)
    ctr = QPointF(mw._mv[1].view.viewport().rect().center())
    mouse(mw._mv[1], QEvent.Type.MouseButtonPress, ctr, Qt.MouseButton.BackButton, Qt.MouseButton.BackButton); spin(6)
    chk(mw._active_pane == 1 and mw._mv[1].current_page() == 0, "D 옆 단추 뒤로 — 누른 창", str(mw._mv[1].current_page()))
    mouse(mw._mv[1], QEvent.Type.MouseButtonPress, ctr, Qt.MouseButton.ForwardButton, Qt.MouseButton.ForwardButton); spin(6)
    chk(mw._mv[1].current_page() == 8, "D 옆 단추 앞으로")
    from ui_layout import where as uwhere
    mw._ribbon.select("view"); spin(3)
    row = mw._ribbon.row("view")
    btn = row.widgetForAction(back)
    chk(btn is not None and btn.isEnabled(), "D 보기 탭에 단추")
    back.trigger(); spin(6)
    chk(mw._mv[1].current_page() == 0, "D 단추로 뒤로")
    mw.act_split.setChecked(False); spin(8)
    mw._set_active_pane(0)

    # E 열람 이력
    import viewer.read_history as rh
    began = []
    mw._rh_on = lambda: True
    mw._rh_lookup = lambda *x: None
    mw._rh_save = lambda *x, **k: None
    orig = mw._rh_begin
    mw._rh_begin = lambda pane, path, page: began.append((Path(path).name, page)) or orig(pane, path, page)
    T.back.clear(); T.fwd.clear()
    mw._on_bookmark_activated(str(a2), 2); fx.wait_main_open(mw); spin(8)
    mw._on_bookmark_activated(str(b), 3); fx.wait_main_open(mw); spin(8)
    began.clear()
    key(Qt.Key.Key_Left)
    chk(where() == ("a2.pdf", 2) and not began, "E 돌아가기만으로는 새 세션 없음", str(began))
    key(Qt.Key.Key_PageDown, NM)
    chk(began == [("a2.pdf", 3)], "E 스스로 넘기면 그때부터", str(began))
    for nm in ("_rh_on", "_rh_lookup", "_rh_save", "_rh_begin"):
        del mw.__dict__[nm]

    # F
    from viewer.nav_trail import NavTrail, Place
    t = NavTrail()
    for i in range(130):
        t.jumped("link", Place("x.pdf", i), Place("x.pdf", i + 1))
    chk(len(t.back) == t.MAX and t.back[-1].page == 129, "F 상한 — 오래된 것부터", str(len(t.back)))
    t.commit(-1, Place("x.pdf", 130), t.peek(-1, Place("x.pdf", 130)))
    chk(len(t.fwd) == 1, "F 뒤로 가면 앞으로 하나")
    t.jumped("link", Place("x.pdf", 1), Place("x.pdf", 1, 0, 50))
    chk(len(t.fwd) == 1, "F 같은 쪽 안 이동은 적지 않는다")
    t.jumped("link", Place("x.pdf", 1), Place("x.pdf", 9))
    chk(not t.fwd, "F 새로 건너뛰면 앞으로는 빈다")
    from viewer import settings_store as ss
    d = ss._migrate({"schema_version": 20, "preferences": {"shortcuts": {"merge": "Alt+Left", "quit": "Ctrl+Q"}}})
    s = d["preferences"]["shortcuts"]
    chk(d["schema_version"] >= 21 and s.get("nav_back") == "" and "nav_forward" not in s, "F 설정 판 21 — 겹치면 비움", str(s))
    if hasattr(mw, "_set_photo_mode"):
        mw._set_photo_mode(True); spin(10)
        chk(not back.isVisible() and not back.isEnabled(), "F 사진 모드에서는 숨는다")
        mw._set_photo_mode(False); fx.wait_main_open(mw); spin(10)
        chk(back.isVisible() and back.isEnabled() == mw._trail().can(-1), "F PDF 모드로 오면 목록대로",
            str((back.isVisible(), back.isEnabled(), mw._trail().can(-1))))
    chk(not errs, "처리 안 된 예외 없음", "\n".join(errs[:3]))
except SystemExit:
    pass
except Exception as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % e)
shutil.rmtree(root, ignore_errors=True)
print("\n" + ("ALL PASS" if not fails else "FAILED: %d" % len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
