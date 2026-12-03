# -*- coding: utf-8 -*-
"""261129-10(텍스트 창 SOT §4.1): 텍스트 창 첫·끝 줄에서 더 가면 앞·뒤 쪽으로.

사용자 지시 — 마지막·첫 줄에서 휠·커서로 더 가면 다음·앞 쪽, 앞 쪽은 끝 줄부터, 본화면도 따라감,
다른 파일로 넘어가면 본화면과 같은 확인 창. 결정 — 휠은 '멈췄다 한 번 더'(한 흐름 한 쪽, 관성 포함),
꾹 누름은 새로 눌러야, 글 고치는 중에도 그대로.

실제 MainWindow · 실제 휠(`QWheelEvent` → 편집기 뷰포트)·키(`QTest.keyClick`) 이벤트로 본다.
"""
import os, sys, json, tempfile, shutil, time, random
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF, QEvent
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QWheelEvent, QKeyEvent, QTextCursor
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_page_flow_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "텍스트 창 쪽 넘김", echo=False)   # §14.7.2 의 6 — 파일 경계 물음은 아래에서 따로 끼운다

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


def norm(p):
    return os.path.normcase(os.path.abspath(str(p or "")))


root = Path(tempfile.mkdtemp(prefix="polypdf_textflow_"))
try:
    src = fx.text_pdf()                              # 30쪽, 쪽마다 글 11줄
    for n in ("A.pdf", "B.pdf"):
        shutil.copy(src, root / n)
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []},
        {"title": "B", "file": "B.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1400, 900); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw._prefs["cross_file_nav"] = True
    asked = []
    answer = {"v": False}

    def fake_ask(target, forward):
        asked.append((Path(target).name, bool(forward)))
        return answer["v"]
    mw._ask_cross_file = fake_ask                    # 물음 창 대신 — 물음이 '불렸는지' 와 답만 본다
    mw.open_folder(root); pump(200)
    files = mw.bookmark_tree.ordered_pdf_files()
    A = next(f for f in files if Path(f).name == "A.pdf")
    B = next(f for f in files if Path(f).name == "B.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    mw._vm_text(); pump(100)
    tp = mw.text_panel
    # 261203-5: 번역이 기본 켬(나란히)이 되어 원문 칸이 좁아진다 — 이 검사는 원문 칸 하나의 쪽 넘김을 본다(번역창 쪽은 test_text_translate_view_261203)
    tp.set_translate_enabled(False); pump(100)
    te = tp.edit
    sb = te.verticalScrollBar()
    mv = mw.main_view

    def wait_text(path, page, timeout=10.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            app.processEvents()
            if norm(tp._path) == norm(path) and tp._page == page and tp._rows:
                pump(30)
                return True
            time.sleep(0.01)
        return False

    def wheel(dy, phase=Qt.ScrollPhase.NoScrollPhase):
        vp = te.viewport()
        c = QPointF(vp.rect().center())
        ev = QWheelEvent(c, QPointF(vp.mapToGlobal(c.toPoint())), QPoint(0, 0), QPoint(0, dy),
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, phase, False)
        QApplication.sendEvent(vp, ev)
        app.processEvents()

    def stream(dy, n, gap_ms=30):
        """한 흐름 — 칸 사이가 EDGE_IDLE_MS 보다 짧다."""
        for _ in range(n):
            wheel(dy)
            pump(gap_ms)

    def rest():
        pump(350)                                    # EDGE_IDLE_MS(200) 넘게 쉰다 — 다음 휠은 새 흐름

    def where():
        return (Path(mv.current_file() or "").name, mv.current_page())

    def at_bottom():
        return sb.value() >= sb.maximum()

    def at_top():
        return sb.value() <= sb.minimum()

    chk(wait_text(A, 0), "준비 — 텍스트 창이 A p.1 줄을 보인다", str((tp._path, tp._page)))
    tp.set_view_scale(3.0); pump(80)                 # 글자를 키워 쪽 안 스크롤 자리를 만든다
    chk(sb.maximum() > sb.minimum() + 50, "준비 — 텍스트 창에 스크롤할 자리가 있다", str((sb.minimum(), sb.maximum())))
    chk(hasattr(tp, "pageStepRequested"), "텍스트 창이 쪽 넘김 요청 신호를 갖는다")

    # ── A 휠: 끝에 닿게 한 흐름은 넘기지 않는다 ─────────────────────────────
    sb.setValue(sb.minimum()); rest()
    # 맨 위에서 끝까지 + 한참 더(남은 휠·관성 꼬리 흉내). 261203-5: 텍스트 창 폭(7:3)이 바뀌어 줄 수가 달라질 수 있다 —
    #   정해진 칸 수가 아니라 끝에 닿을 때까지 한 흐름으로 굴리고, 닿은 뒤 20칸 더
    for _ in range(600):
        if at_bottom():
            break
        wheel(-120); pump(30)
    stream(-120, 20)
    chk(at_bottom(), "A 준비 — 그 흐름으로 끝 줄까지 내려왔다")
    chk(where() == ("A.pdf", 0), "A 끝에 닿게 한 흐름은 계속 굴려도 쪽을 넘기지 않는다", str(where()))

    # ── B 쉰 뒤 한 칸이면 다음 쪽 첫 줄, 본화면도 ─────────────────────────
    rest(); wheel(-120)
    chk(where() == ("A.pdf", 1), "B 쉰 뒤 한 칸 — 본화면이 다음 쪽(p.2)으로", str(where()))
    chk(wait_text(A, 1), "B 텍스트 창이 p.2 줄로", str(tp._page))
    chk(at_top() and te.textCursor().blockNumber() == 0, "B 다음 쪽은 맨 위·첫 줄",
        str((sb.value(), te.textCursor().blockNumber())))

    # ── C 한 흐름에 한 쪽 — 넘긴 뒤 이어지는 같은 흐름은 새 쪽 안만 ─────────
    sb.setValue(sb.maximum()); rest()
    stream(-120, 50)                                 # 첫 칸에 넘기고, 같은 흐름이 새 쪽 끝까지 가고도 계속
    chk(wait_text(A, 2), "C 첫 칸에 p.3 으로", str(where()))
    pump(100)
    chk(where() == ("A.pdf", 2), "C 같은 흐름은 새 쪽 끝에 닿아도 더 넘기지 않는다(한 흐름 한 쪽)", str(where()))

    # ── D 첫 줄에서 위로 — 앞 쪽 끝 줄 ─────────────────────────────────
    sb.setValue(sb.minimum()); rest()
    wheel(+120)
    chk(where() == ("A.pdf", 1), "D 첫 줄에서 위로 쉰 뒤 한 칸 — 본화면이 앞 쪽(p.2)으로", str(where()))
    chk(wait_text(A, 1), "D 텍스트 창이 p.2 줄로", str(tp._page))
    pump(50)
    chk(at_bottom(), "D 앞 쪽은 끝 줄이 보인다(스크롤 끝)", str((sb.value(), sb.maximum())))
    chk(te.textCursor().blockNumber() == len(tp._rows) - 1, "D 커서는 끝 줄",
        str((te.textCursor().blockNumber(), len(tp._rows))))

    # ── E 트랙패드 관성(ScrollMomentum)으로는 넘기지 않는다 ─────────────────
    rest()
    for _ in range(20):
        wheel(-15, Qt.ScrollPhase.ScrollMomentum); pump(10)
    pump(100)
    chk(where() == ("A.pdf", 1), "E 끝에서 관성(ScrollMomentum)만으로는 넘기지 않는다", str(where()))
    rest()
    wheel(0, Qt.ScrollPhase.ScrollBegin)
    for _ in range(12):
        wheel(-15, Qt.ScrollPhase.ScrollUpdate); pump(10)
    chk(wait_text(A, 2), "E 손가락을 새로 얹어(ScrollBegin) 끝 쪽으로 한 칸 쌓으면 넘긴다", str(where()))

    # ── F 키 ↓/↑ ────────────────────────────────────────────────────────
    te.setFocus(); pump(30)
    te.moveCursor(QTextCursor.MoveOperation.Start); pump(10)
    QTest.keyClick(te, Qt.Key.Key_Down); pump(50)
    chk(where() == ("A.pdf", 2) and te.textCursor().blockNumber() >= 0, "F 끝 줄이 아니면 ↓ 는 커서만 옮긴다", str(where()))
    te.moveCursor(QTextCursor.MoveOperation.End); pump(10)
    QApplication.sendEvent(te, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier, "", True))
    pump(100)
    chk(where() == ("A.pdf", 2), "F 끝 줄에서 꾹 누름(자동 반복) ↓ 로는 넘기지 않는다", str(where()))
    QTest.keyClick(te, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier); pump(50)
    chk(where() == ("A.pdf", 2), "F Shift+↓(선택 넓히기)로는 넘기지 않는다", str(where()))
    te.moveCursor(QTextCursor.MoveOperation.End); pump(10)
    QTest.keyClick(te, Qt.Key.Key_Down); pump(30)
    chk(wait_text(A, 3), "F 끝 줄에서 ↓ — 다음 쪽(p.4)", str(where()))
    chk(te.textCursor().blockNumber() == 0, "F 다음 쪽 커서는 첫 줄", str(te.textCursor().blockNumber()))
    QTest.keyClick(te, Qt.Key.Key_Up); pump(30)
    chk(wait_text(A, 2), "F 첫 줄에서 ↑ — 앞 쪽(p.3)", str(where()))
    pump(50)
    chk(at_bottom() and te.textCursor().blockNumber() == len(tp._rows) - 1, "F 앞 쪽은 끝 줄",
        str((sb.value(), sb.maximum(), te.textCursor().blockNumber())))
    chk(te.hasFocus(), "F 넘긴 뒤에도 텍스트 창에 포커스")

    # ── G PageDown / PageUp ─────────────────────────────────────────────
    sb.setValue(sb.minimum()); pump(20)
    QTest.keyClick(te, Qt.Key.Key_PageDown); pump(50)
    chk(where() == ("A.pdf", 2), "G 스크롤 끝이 아니면 PageDown 은 화면만", str(where()))
    sb.setValue(sb.maximum()); pump(20)
    QTest.keyClick(te, Qt.Key.Key_PageDown); pump(30)
    chk(wait_text(A, 3), "G 스크롤 끝에서 PageDown — 다음 쪽", str(where()))
    sb.setValue(sb.minimum()); pump(20)
    QTest.keyClick(te, Qt.Key.Key_PageUp); pump(30)
    chk(wait_text(A, 2), "G 맨 위에서 PageUp — 앞 쪽", str(where()))

    # ── H 파일 경계 — 본화면과 같은 물음 ────────────────────────────────
    mw._on_bookmark_activated(A, 29); fx.wait_main_open(mw)
    chk(wait_text(A, 29), "H 준비 — A 마지막 쪽", str(where()))
    tp.set_view_scale(3.0); pump(50)
    sb.setValue(sb.maximum()); rest()
    asked.clear(); answer["v"] = False
    wheel(-120); pump(100)
    chk(asked == [("B.pdf", True)], "H 끝 쪽 끝 줄에서 더 내리면 본화면과 같은 물음(다음 파일 B)", str(asked))
    # 261203-12: 쪽 넘김 상태는 공용 도우미(`EdgeWheelPager`)가 갖는다
    chk(where() == ("A.pdf", 29) and tp._pager.land is None, "H '아니오' — 그대로, 자리 잡기 표식 지움", str((where(), tp._pager.land)))
    rest(); answer["v"] = True
    wheel(-120)
    chk(wait_text(B, 0), "H '예' — B 첫 쪽으로, 텍스트 창도", str(where()))
    chk(at_top(), "H 다음 파일은 맨 위", str(sb.value()))
    tp.set_view_scale(3.0); pump(50)
    sb.setValue(sb.minimum()); rest()
    asked.clear()
    wheel(+120)
    chk(asked == [("A.pdf", False)], "H 첫 쪽 첫 줄에서 위로 — 이전 파일 물음", str(asked))
    chk(wait_text(A, 29), "H 이전 파일의 마지막 쪽으로", str(where()))
    pump(50)
    chk(at_bottom(), "H 이전 파일 마지막 쪽은 끝 줄이 보인다", str((sb.value(), sb.maximum())))

    # ── I 무작위 휠 뒤에도 — 쉰 뒤 한 칸이면 넘어간다(입력 SOT §2.12 W1) ──────
    rnd = random.Random(261129)
    answer["v"] = False
    mw._on_bookmark_activated(A, 10); fx.wait_main_open(mw)
    wait_text(A, 10)
    tp.set_view_scale(3.0); pump(50)
    phases = [Qt.ScrollPhase.NoScrollPhase] * 6 + [Qt.ScrollPhase.ScrollMomentum, Qt.ScrollPhase.ScrollUpdate,
                                                   Qt.ScrollPhase.ScrollEnd]
    for _ in range(120):
        wheel(rnd.choice([-120, 120, -15, 15, -240, 7, 0]), rnd.choice(phases))
        pump(rnd.choice([0, 5, 20, 60]))
    rest()
    p0 = mv.current_page()
    wait_text(A, p0)
    tp.set_view_scale(3.0); pump(50)
    sb.setValue(sb.maximum()); rest()
    wheel(-120)
    chk(wait_text(A, p0 + 1), "I 무작위 휠 뒤에도 쉰 뒤 한 칸이면 다음 쪽", str((p0, where())))
finally:
    try:
        mw._prefs["cross_file_nav"] = False
        mw.close()
    except Exception:
        pass
    app.processEvents()
    shutil.rmtree(root, ignore_errors=True)

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
# §14.7: sys.exit 는 Qt teardown 에서 0xC0000409 로 죽어 종료코드가 무의미해진다 → os._exit
sys.stdout.flush()
os._exit(1 if fails else 0)
