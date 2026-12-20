# -*- coding: utf-8 -*-
"""261211-229: 갈 곳이 없을 때 Alt+←/→ 가 초점 있는 칸으로 새지 않는다 · 섞은 사진 칸 위 마우스 옆 단추 (입력 장치 SOT §3.2.8).

A. 갈 곳 없음 — 책갈피창 펼친 줄이 접히지 않고, 편집 모드에서 고른 선이 움직이지 않는다(키는 실제 이벤트)
B. 갈 곳이 있으면 어느 칸에 초점이 있어도 듣는다 · 바꾼 키도 같다 · 단추 툴팁·명령 찾기에 키가 그대로
C. 사진 모드 — 썸네일 줄에 초점이 있어도(바꾼 키로도) 다른 사진으로 가지 않는다
D. 글 칸(QLineEdit·QPlainTextEdit)에는 Alt+←/→ 의 원래 뜻이 없다 — 커서가 그대로
E. 2단에서 섞은 사진 칸이 활성 — 단추가 흐리면 마우스 옆 단추도 아무 일 없다
F. Ctrl+Shift+P — 창이 떠 있을 때 또 눌러도 글자가 들어가지 않는다
수정 전 코드: A·C·E 가 실패한다.
"""
import os, sys, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(300, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QEvent, QPointF, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_trailleak_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "뒤로 키 새기", echo=False)
import test_fixtures as fx
fx.autotag_off()
fails, errs = [], []
sys.excepthook = lambda t, v, tb: errs.append("%s: %s" % (t.__name__, v))
K, ALT, NM = Qt.Key, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.NoModifier


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=8, ms=15):
    for _ in range(n):
        app.processEvents(); QTest.qWait(ms)


def until(cond, n=200):
    for _ in range(n):
        if cond():
            return True
        spin(1, 25)
    return False


def same(a, b):
    return bool(a) and os.path.normcase(str(a)) == os.path.normcase(str(b))


root = Path(tempfile.mkdtemp(prefix="polypdf_leak_"))
try:
    from PIL import Image
    pdfs, pics = root / "pdfs", root / "pics"
    pdfs.mkdir(); pics.mkdir()
    a = pdfs / "a.pdf"
    d = fitz.open()
    for i in range(8):
        d.new_page(width=595, height=842).insert_text((72, 100), "page %d" % (i + 1))
    d.set_toc([[1, "one", 1], [2, "sub", 2], [1, "six", 6]])
    d.save(str(a)); d.close()
    ph = []
    for i in range(4):
        p = pics / ("p%d.jpg" % i)
        Image.new("RGB", (640, 480), (60 * i, 90, 60)).save(p)
        ph.append(p)

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1400, 900); mw.show(); mw.activateWindow(); spin()
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind()
    mw._confirm_edit_save = lambda switching=False: "discard"
    back, fwd = mw._cmds["view.back"], mw._cmds["view.forward"]

    # 사진 모드의 기억을 먼저(E 의 섞은 사진 칸이 쓴다), 그 자리에서 C
    mw._set_photo_mode(True); spin()
    mw.open_folder(pics); until(lambda: len(mw._photo_tree_list()) == 4)
    mw._on_bookmark_activated(str(ph[1]), 0); until(lambda: same(mw.main_view.current_file(), ph[1])); spin(10)
    strip = mw._photo_strip_widget(create=True)
    lst = getattr(strip, "list", strip)

    def press(w, k, mod=ALT):
        w.setFocus(); spin(2)
        QTest.keyClick(w, k, mod); spin(10)

    # 세로 한 줄이라 ←/→ 에는 원래 안 움직인다 — 키를 Alt+↓ 로 바꿔 쓴 사람에게 사진이 바뀌던 것으로 본다
    press(lst, K.Key_Down, NM)
    chk(not same(mw.main_view.current_file(), ph[1]), "C 준비 — 썸네일 줄은 그냥 ↓ 에 움직인다", str(mw.main_view.current_file()))
    cur, row = mw.main_view.current_file(), lst.currentRow()
    mw._apply_shortcuts(dict(mw._prefs.get("shortcuts") or {}, nav_back="Alt+Up"))
    press(lst, K.Key_Up); press(lst, K.Key_Right)
    mw._apply_shortcuts(mw._prefs.get("shortcuts") or {})
    chk(same(mw.main_view.current_file(), cur) and lst.currentRow() == row, "C 사진 모드 썸네일 줄 — 뒤로(Alt+↑ 로 바꿈)·Alt+→ 는 아무 일 없음",
        "%s → %s, %s → %s" % (cur, mw.main_view.current_file(), row, lst.currentRow()))

    # A
    mw._set_photo_mode(False); spin()
    mw.open_folder(pdfs)
    mw._on_bookmark_activated(str(a), 0); fx.wait_main_open(mw); until(lambda: same(mw.main_view.current_file(), a)); spin(10)
    T, mv = mw._trails[0], mw.main_view
    T.back.clear(); T.fwd.clear(); mw._trail_refresh()
    chk(not back.isEnabled() and not fwd.isEnabled(), "A 준비 — 갈 곳 없음")
    tw = mw.bookmark_tree.tree
    top = next((tw.topLevelItem(i) for i in range(tw.topLevelItemCount()) if tw.topLevelItem(i).childCount()), None)
    if top is None:
        top = tw.topLevelItem(0)
    tw.setCurrentItem(top); top.setExpanded(True); spin(4)
    chk(top.childCount() > 0 and top.isExpanded(), "A 준비 — 펼친 줄")
    press(tw, K.Key_Left)
    chk(top.isExpanded(), "A 책갈피창 — Alt+← 에 펼친 줄이 접히지 않는다")
    press(tw, K.Key_Left, NM)
    chk(not top.isExpanded(), "A 그냥 ← 는 종전대로 접는다")
    top.setExpanded(True); spin(3)

    if not mw.bookmark_tree.is_edit_mode():
        mw.bookmark_tree.btn_edit.setChecked(True); spin(10)
    # 고른 선 하나 — 실제 키가 도는 길(main_view.keyPressEvent)만 본다
    mv._page_strokes.append({"type": "line", "pts": [[0.2, 0.2], [0.5, 0.5]], "color": "#ff0000", "width": 2})
    mv._stroke_selected = len(mv._page_strokes) - 1
    moves, orig = [], mv._stroke_translate
    mv._stroke_translate = lambda i, dx, dy: moves.append((dx, dy))
    mw._trail_refresh()
    press(mv.view, K.Key_Left, NM)
    chk(mv._img_edit and len(moves) == 1, "A 준비 — 고른 선은 그냥 ← 에 움직인다", "%s %s" % (mv._img_edit, moves))
    moves.clear()
    press(mv.view, K.Key_Left); press(mv.view, K.Key_Right)
    chk(not moves, "A 편집 모드 — 고른 선이 Alt+←/→ 에 움직이지 않는다", str(moves))
    mv._stroke_translate = orig
    mv._page_strokes.pop(); mv._stroke_selected = -1
    mw.bookmark_tree.btn_edit.setChecked(False); spin(10)

    # D — 원래 뜻이 없는 키(본 창 밖 글 칸에서 Qt 그대로)
    for cls in (QLineEdit, QPlainTextEdit):
        e = cls(); (e.setText if cls is QLineEdit else e.setPlainText)("one two three")
        e.show(); e.activateWindow(); e.setFocus(); spin(3)
        QTest.keyClick(e, K.Key_End); QTest.keyClick(e, K.Key_Left, ALT)
        pos = e.cursorPosition() if cls is QLineEdit else e.textCursor().position()
        chk(pos == 13, "D %s — Alt+← 는 Qt 에서도 커서를 옮기지 않는다" % cls.__name__, str(pos))
        e.close(); e.deleteLater()
    mw.activateWindow(); spin(4)

    # B
    mv = mw.main_view
    mv._jump("spin", lambda: mv.go_to_page(5)) if hasattr(mv, "_jump") else None
    if not T.back:
        mw._on_bookmark_activated(str(a), 5); spin(12)
    chk(mv.current_page() == 5 and back.isEnabled(), "B 준비 — 건너뜀", "%s %s" % (mv.current_page(), T.back))
    press(tw, K.Key_Left)
    chk(mv.current_page() == 0 and top.isExpanded(), "B 책갈피창에 초점이 있어도 뒤로(줄은 그대로)", str(mv.current_page()))
    mw._apply_shortcuts(dict(mw._prefs.get("shortcuts") or {}, nav_forward="Alt+Up"))
    press(mv.view, K.Key_Right)
    chk(mv.current_page() == 0, "B 키를 바꾸면 옛 키는 듣지 않는다", str(mv.current_page()))
    press(mv.view, K.Key_Up)
    chk(mv.current_page() == 5, "B 바꾼 키로 앞으로", str(mv.current_page()))
    mw._apply_shortcuts(mw._prefs.get("shortcuts") or {})
    from viewer.widgets import command_finder as cf, key_hints as kh
    row_ = [c for c in cf.collect(mw) if "뒤로" in c.name or c.name.lower().startswith("back")]
    chk(len(row_) == 1 and row_[0].key == "Alt+Left", "B 명령 찾기에 뒤로 한 줄·키", str([(c.name, c.key) for c in row_]))
    btn = mw._ribbon.row("view").widgetForAction(back)
    chk(btn is not None and kh.key_for(btn) == "Alt+Left", "B 단추 툴팁의 키")

    # F
    QTest.keyClick(mw, K.Key_P, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier); spin(8)
    dlg = mw.__dict__.get("_command_finder")
    chk(dlg is not None and dlg.isVisible(), "F Ctrl+Shift+P 로 열림")
    if dlg is not None:
        ed = dlg.findChild(QLineEdit)
        QTest.keyClick(ed, K.Key_P, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier); spin(4)
        chk(ed.text() == "", "F 떠 있을 때 또 눌러도 글자가 들어가지 않는다", repr(ed.text()))
        dlg.close(); spin(4)

    # E
    mw.activateWindow()
    kinds = {x.objectName(): x for x in mw._view_acts["split"].menu().actions()}
    mw.act_split.setChecked(True); spin(10)
    mw._on_bookmark_activated_right(str(a), 0); fx.wait_main_open(mw); spin(10)
    mw._on_bookmark_activated_right(str(a), 6); spin(10)
    T1, mv1 = mw._trails[1], mw._mv[1]
    chk(len(T1.back) >= 1, "E 준비 — 오른쪽 창에 보던 자리", str(T1.back))
    kinds["split_kind_pix"].trigger(); until(lambda: mw._is_photo_path(str(mv1.current_file() or ""))); spin(15)
    chk(mw._mix_on_now() and mw._active_pane == 1 and T1.can(-1), "E 준비 — 섞은 사진 칸 활성·목록은 남아 있다",
        "%s %s %s" % (mw._mix_on_now(), mw._active_pane, T1.back))
    chk(not back.isEnabled(), "E 단추는 흐리다")
    f0 = mv1.current_file()
    vp = mv1.view.viewport()
    c = QPointF(vp.rect().center())
    QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseButtonPress, c, QPointF(vp.mapToGlobal(c.toPoint())),
                                           Qt.MouseButton.BackButton, Qt.MouseButton.BackButton, NM))
    spin(25)
    chk(same(mv1.current_file(), f0) and mw._mix_on_now(), "E 옆 단추도 아무 일 없음", "%s → %s" % (f0, mv1.current_file()))
    chk(not errs, "처리 안 된 예외 없음", "\n".join(errs[:3]))
except Exception as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % e)
shutil.rmtree(root, ignore_errors=True)
print("\n" + ("ALL PASS" if not fails else "FAILED: %d" % len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
