# -*- coding: utf-8 -*-
"""261205-7(입력 SOT §4.1 '스페이스바'): 스페이스바 손바닥 — 단추 모양·끌기는 누른 동안만·마우스가 본문 위면.

사용자 지시(2026-12-05): "스페이스바로 조절시 스페이스바를 누르면 손바닥이 누른상태고, 스페이스바를 떼면 손바닥이
해제되도록 해. 스페이스바를 이용시 창을 끄는 것은 스페이스바를 누른 상태에만 가능해야 해"
결정: '떼는 즉시 끌기 멈춤' · '마우스가 본문 위면'(초점이 책갈피창이어도, 글 쓰는 칸은 빼고).

실제 MainWindow · 실제 키(QTest, 자동 반복은 QKeyEvent autorepeat=True)·뷰포트 마우스 이벤트(sendEvent — 이벤트 필터를 지난다).
A 본문 초점에서 누르면 손바닥 단추가 켜진 모양, 떼면 꺼진 모양 · 자동 반복 누름·뗌에도 그대로 켜짐
B 손바닥 단추를 켜 둔 채 누르고 떼면 켜진 채 그대로
C 끄는 도중 떼면 끌기가 멈춘다 — 그 뒤 이동은 스크롤도 글 고르기도 하지 않는다 · 마우스를 떼면 보통으로
D 초점이 책갈피창이고 마우스가 본문 위 → 손바닥(단추 켜짐·끌면 스크롤) · 끌지 않고 떼면 한 화면 내려간다 · 책갈피창은 그대로
E 한 줄 입력칸에 초점 → 마우스가 본문 위여도 빈칸 글자가 들어간다(손바닥 아님)
F 누른 채 앱이 활성을 잃으면 손바닥이 끝난다
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QEvent, QPointF, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QMouseEvent, QKeyEvent, QCursor
from PyQt6.QtWidgets import QApplication, QLineEdit
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_space_pan_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "스페이스바 손바닥", echo=False)   # 검사 작성 SOT §14.7.2 의 6

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(ms=0):
    t0 = time.perf_counter()
    while True:
        app.processEvents()
        if (time.perf_counter() - t0) * 1000 >= ms:
            break
        time.sleep(0.005)


def autorep(w, kind):
    QApplication.sendEvent(w, QKeyEvent(kind, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ", True))


root = Path(tempfile.mkdtemp(prefix="polypdf_spacepan_"))
try:
    import fitz
    src = root / "A.pdf"
    d = fitz.open()
    for _ in range(3):
        pg = d.new_page(width=595, height=842)
        for i in range(12):
            pg.insert_text((72, 100 + i * 56), "Line %d about asphalt binder grades and tests." % (i + 1), fontsize=14)
    d.save(str(src)); d.close()
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")

    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    mw.activateWindow(); QApplication.setActiveWindow(mw) if hasattr(QApplication, "setActiveWindow") else None
    pump(50)
    m = mw.main_view
    v = m.view
    vp = v.viewport()
    pb = m._draw_pan_btn
    vsb = v.verticalScrollBar()
    v.setFocus()
    for _ in range(5):
        mw._zoom_step(+1); pump(80)
    chk(vsb.maximum() > vsb.minimum() + 600, "준비 — 확대해 세로 스크롤 자리가 있다", str((vsb.minimum(), vsb.maximum())))
    chk(m._draw_kind != "pan" and not pb.isChecked(), "준비 — 손바닥 단추는 꺼져 있다", str((m._draw_kind, pb.isChecked())))

    def mouse(kind, p, buttons=Qt.MouseButton.LeftButton, button=Qt.MouseButton.LeftButton):
        QApplication.sendEvent(vp, QMouseEvent(kind, QPointF(p), QPointF(vp.mapToGlobal(p)), button, buttons,
                                               Qt.KeyboardModifier.NoModifier))

    def move(p):
        mouse(QEvent.Type.MouseMove, p, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)

    c0 = QPoint(vp.width() // 2, vp.height() // 2)

    # ── A 본문 초점: 단추 모양 ──
    vsb.setValue(vsb.minimum() + 200); pump(30)
    v.setFocus(); pump(10)
    QTest.keyPress(v, Qt.Key.Key_Space); pump(20)
    chk(pb.isChecked(), "A 누르는 동안 손바닥 단추가 켜진 모양", str(pb.isChecked()))
    for _ in range(3):
        autorep(v, QEvent.Type.KeyRelease); autorep(v, QEvent.Type.KeyPress)
    pump(20)
    chk(pb.isChecked() and getattr(v, "_space_held", False), "A 자동 반복 누름·뗌에도 켜진 채", str(pb.isChecked()))
    QTest.keyRelease(v, Qt.Key.Key_Space); pump(30)
    chk(not pb.isChecked(), "A 떼면 단추가 꺼진 모양으로", str(pb.isChecked()))
    chk(m._draw_kind != "pan", "A 손바닥 도구(_draw_kind)는 바뀌지 않는다", str(m._draw_kind))

    # ── B 단추를 켜 둔 채 ──
    pb.click(); pump(30)
    chk(m._draw_kind == "pan" and pb.isChecked(), "B 준비 — 손바닥 단추를 켰다", str(m._draw_kind))
    v.setFocus(); pump(10)
    QTest.keyPress(v, Qt.Key.Key_Space); pump(10)
    QTest.keyRelease(v, Qt.Key.Key_Space); pump(30)
    chk(pb.isChecked() and m._draw_kind == "pan", "B 켜 둔 단추는 떼도 켜진 채", str((pb.isChecked(), m._draw_kind)))
    pb.click(); pump(30)
    chk(m._draw_kind != "pan" and not pb.isChecked(), "B 정리 — 단추를 껐다")

    # ── C 끄는 도중 떼면 끌기 멈춤 ──
    vsb.setValue(vsb.minimum() + 300); pump(30)
    v.setFocus(); pump(10)
    QTest.keyPress(v, Qt.Key.Key_Space); pump(10)
    mouse(QEvent.Type.MouseButtonPress, c0)
    p1 = QPoint(c0.x(), c0.y() - 80)
    s0 = vsb.value()
    move(p1); pump(10)
    chk(70 <= vsb.value() - s0 <= 90, "C 누른 채 끌면 스크롤", str(vsb.value() - s0))
    QTest.keyRelease(v, Qt.Key.Key_Space); pump(20)
    s1 = vsb.value()
    for dy in (120, 160, 200):
        move(QPoint(c0.x() - 150, c0.y() - dy)); pump(5)
    pump(20)
    chk(vsb.value() == s1, "C 뗀 뒤 이동은 스크롤하지 않는다(끌기 멈춤)", str((s1, vsb.value())))
    chk(not getattr(m, "_sel_text", ""), "C 뗀 뒤 이동은 글 고르기도 하지 않는다", repr(getattr(m, "_sel_text", "")))
    mouse(QEvent.Type.MouseButtonRelease, QPoint(c0.x() - 150, c0.y() - 200), Qt.MouseButton.NoButton)
    pump(20)
    chk(not getattr(m, "_space_swallow", False), "C 마우스를 떼면 보통으로", str(getattr(m, "_space_swallow", None)))
    chk(not pb.isChecked(), "C 단추는 꺼진 모양")

    # ── D 초점은 책갈피창, 마우스는 본문 위 ──
    tree = mw.bookmark_tree.tree if hasattr(mw.bookmark_tree, "tree") else mw.bookmark_tree
    tree.setFocus(); pump(20)
    fw = QApplication.focusWidget()
    chk(fw is not None and fw is not v and not isinstance(fw, QLineEdit), "D 준비 — 초점이 본문 밖(책갈피창)", repr(fw))
    QCursor.setPos(vp.mapToGlobal(c0)); pump(20)
    vsb.setValue(vsb.minimum() + 300); pump(30)
    QTest.keyPress(fw, Qt.Key.Key_Space); pump(20)
    chk(getattr(v, "_space_held", False) and pb.isChecked(), "D 마우스가 본문 위면 초점이 밖이어도 손바닥(단추 켜짐)",
        str((getattr(v, "_space_held", None), pb.isChecked(), QApplication.widgetAt(QCursor.pos()))))
    chk(vp.cursor().shape() == Qt.CursorShape.OpenHandCursor, "D 펼친 손 포인터", str(vp.cursor().shape()))
    autorep(QApplication.focusWidget(), QEvent.Type.KeyPress); pump(10)
    s0 = vsb.value()
    mouse(QEvent.Type.MouseButtonPress, c0)
    move(QPoint(c0.x(), c0.y() - 100)); pump(10)
    mouse(QEvent.Type.MouseButtonRelease, QPoint(c0.x(), c0.y() - 100), Qt.MouseButton.NoButton)
    chk(90 <= vsb.value() - s0 <= 110, "D 누른 채 끌면 본문이 스크롤", str(vsb.value() - s0))
    QTest.keyRelease(QApplication.focusWidget(), Qt.Key.Key_Space); pump(30)
    chk(not getattr(v, "_space_held", False) and not pb.isChecked(), "D 떼면 끝(단추 꺼짐)", str(pb.isChecked()))
    tree.setFocus(); pump(20)
    s2 = vsb.value()
    QTest.keyPress(tree, Qt.Key.Key_Space); pump(10)
    QTest.keyRelease(tree, Qt.Key.Key_Space); pump(30)
    chk(vsb.value() > s2 + 100, "D 끌지 않고 떼면 마우스 아래 본문이 한 화면 내려간다", str((s2, vsb.value())))
    chk(not getattr(v, "_space_held", False), "D 탭 뒤 손바닥은 끝")

    # ── E 글 쓰는 칸 ──
    le = QLineEdit(mw); le.setGeometry(10, 10, 200, 24); le.show(); le.setFocus(); pump(20)
    QCursor.setPos(vp.mapToGlobal(c0)); pump(10)
    QTest.keyPress(le, Qt.Key.Key_Space); QTest.keyRelease(le, Qt.Key.Key_Space); pump(20)
    chk(le.text() == " " and not getattr(v, "_space_held", False) and not pb.isChecked(),
        "E 한 줄 입력칸이면 빈칸 글자 그대로(손바닥 아님)", repr((le.text(), getattr(v, "_space_held", None))))
    le.hide(); le.deleteLater()

    # ── F 활성을 잃으면 끝 ──
    tree.setFocus(); pump(20)
    QCursor.setPos(vp.mapToGlobal(c0)); pump(10)
    QTest.keyPress(QApplication.focusWidget(), Qt.Key.Key_Space); pump(20)
    chk(getattr(v, "_space_held", False), "F 준비 — 손바닥이 켜졌다")
    QApplication.sendEvent(app, QEvent(QEvent.Type.ApplicationDeactivate)); pump(20)
    chk(not getattr(v, "_space_held", False) and not pb.isChecked()
        and vp.cursor().shape() != Qt.CursorShape.OpenHandCursor, "F 앱이 활성을 잃으면 손바닥이 끝난다",
        str((getattr(v, "_space_held", None), pb.isChecked())))
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
