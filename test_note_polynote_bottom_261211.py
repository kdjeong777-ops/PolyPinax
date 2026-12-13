# -*- coding: utf-8 -*-
"""261211-84(노트 SOT §10·§12·§12.4, 디자인 SOT §2.9.2, 사용자 지시): PolyNote 창 아래.

A 맨 아래 줄 = 왼쪽 [이력 (n)] · 상태 줄 · 오른쪽 [확대]·[원래 크기]·[축소] — 이력 단추는 노트창 안에 없고, 알림이 떠도 보임
B 오른쪽 노트(본문 탭)의 아래 끝이 왼쪽 칸 아래 끝과 맞음 · [이력] 누르면 목록이 노트창 아래에 펼쳐짐
C 노트가 없으면·전체 화면이면 이력 단추 숨김 · 전체 화면에도 오른쪽 아래 확대 단추(편집기 아래 줄 — 본문을 가리지 않음), 전체 화면 배율에 작용
D 보통 창 배율은 `polynote.json` 의 `zoom` 에(전체 화면 `full_zoom` 칸은 남김), 다시 띄우면 그 배율
실제 `NoteAppWindow` 오프스크린, 시험 설정 폴더. 수정 전 코드: 실패.
"""
import os, sys, time, shutil, tempfile, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("polynote_bottom_84")
from PyQt6.QtCore import QStandardPaths, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "PolyNote 아래 84", echo=False)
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


def bottom_of(w, top):
    return w.mapTo(top, QPoint(0, w.height())).y()


rc = 1
try:
    from viewer import settings_store
    from viewer.notes import standalone
    zf = settings_store.settings_path(standalone.ZOOM_FILE)
    zf.parent.mkdir(parents=True, exist_ok=True)
    zf.write_text(json.dumps({"v": 1, "full_zoom": 1.5}), encoding="utf-8")
    tmp = Path(tempfile.mkdtemp(prefix="pn84_"))
    pdf = tmp / "bottom84.pdf"
    shutil.copy(fx.text_pdf(), pdf)
    win = standalone.NoteAppWindow()
    win.resize(1280, 820)
    win.show(); pump()
    pn = win.ctl.pane
    hist = pn.history
    btn = hist.btn_toggle

    # ── C(노트 없음) ──
    chk(not btn.isVisible(), "C1 노트가 없으면 이력 단추 숨김")
    win.open_path(str(pdf))
    pump(lambda: pn.lbl_name.text() == "bottom84.pdf" and not pn.editor.isReadOnly(), 8)
    pump(timeout=0.3)

    # ── A ──
    bottom = getattr(win, "bottom", None)
    chk(bottom is not None and btn.parentWidget() is bottom and not pn.isAncestorOf(btn), "A1 이력 단추는 노트창 밖, 맨 아래 줄에")
    chk(btn.isVisible() and btn.text().startswith("이력"), "A2 노트를 열면 이력 단추 보임", repr(btn.text()))
    if bottom is not None:
        top = win
        chk(btn.mapTo(top, QPoint(0, 0)).x() < win.status.mapTo(top, QPoint(0, 0)).x(), "A3 이력 단추는 상태 줄 왼쪽")
    zb = getattr(win, "zoom_btns", [])
    chk([b.objectName() for b in zb] == ["polynote_zoom_zoom_in", "polynote_zoom_zoom_reset", "polynote_zoom_zoom_out"]
        and all(b.isVisible() and b.mapTo(win, QPoint(0, 0)).x() > win.width() * 0.7 for b in zb),
        "A4 오른쪽 아래 [확대]·[원래 크기]·[축소]", str([b.objectName() for b in zb]))
    win.status.showMessage("알림 84", 5000); pump(timeout=0.2)
    chk(btn.isVisible(), "A5 상태 줄에 알림이 떠도 이력 단추 보임")

    # ── B ──
    left = win.split.widget(0)
    lb, rb = bottom_of(left, win), bottom_of(win.host.search_tabs, win)
    chk(abs(lb - rb) <= 2, "B1 오른쪽 노트 아래 끝 = 왼쪽 칸 아래 끝", str((lb, rb)))
    eb = bottom_of(pn.editor, win)
    chk(rb - eb <= 12, "B2 편집기 밑에 이력 줄이 따로 없음(아래 끝까지 편집기)", str((eb, rb)))
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
    pump(lambda: hist.list.isVisible(), 3)
    chk(hist.list.isVisible() and pn.isAncestorOf(hist.list), "B3 [이력] 누르면 노트창 아래에 목록")
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton); pump(timeout=0.2)

    # ── C(전체 화면) ──
    win.set_full(True); pump(lambda: win.isFullScreen(), 3)
    chk(not btn.isVisible(), "C2 전체 화면이면 이력 단추 숨김")
    scr = win.geometry()
    chk(all(b.isVisible() and b.mapTo(win, QPoint(0, 0)).x() > win.width() * 0.7
            and b.mapTo(win, QPoint(0, b.height())).y() >= win.height() - 30 for b in zb)
        and bottom_of(pn.editor, win) <= min(b.mapTo(win, QPoint(0, 0)).y() for b in zb),
        "C4 전체 화면에도 오른쪽 아래 [확대]·[원래 크기]·[축소] — 본문을 가리지 않음(편집기 아래 줄)", str([b.geometry() for b in zb]))
    QTest.mouseClick(zb[0], Qt.MouseButton.LeftButton); pump(timeout=0.1)
    chk(abs(pn.editor.view_zoom() - 1.5 * 1.15) < 0.01 and abs(win._full_zoom - 1.5 * 1.15) < 0.01,
        "C5 전체 화면 [확대]는 전체 화면 배율(기억한 1.5 에서)", str((pn.editor.view_zoom(), win._full_zoom)))
    QTest.mouseClick(zb[2], Qt.MouseButton.LeftButton); pump(timeout=0.1)
    win.set_full(False); pump(lambda: not win.isFullScreen(), 3)
    chk(btn.isVisible(), "C3 돌아오면 다시 보임")

    # ── D ──
    QTest.mouseClick(zb[0], Qt.MouseButton.LeftButton)
    QTest.mouseClick(zb[0], Qt.MouseButton.LeftButton)
    pump(timeout=0.1)
    z = pn.editor.view_zoom()
    chk(abs(z - 1.15 ** 2) < 0.01, "D1 보통 창 [확대] 두 번", str(z))
    win.close(); pump(timeout=1.0)
    t0 = time.monotonic()
    d = {}
    while time.monotonic() - t0 < 3:
        try:
            d = json.loads(zf.read_text(encoding="utf-8"))
            if "zoom" in d:
                break
        except Exception:
            pass
        time.sleep(0.05)
    chk(abs(d.get("zoom", 0) - 1.15 ** 2) < 0.01 and abs(d.get("full_zoom", 0) - 1.5) < 0.01,
        "D2 polynote.json 에 보통 창 zoom, 전체 화면 full_zoom 은 남김", str(d))
    win2 = standalone.NoteAppWindow()
    win2.show(); pump(timeout=0.3)
    chk(abs(win2.ctl.pane.editor.view_zoom() - 1.15 ** 2) < 0.01, "D3 다시 띄우면 그 배율", str(win2.ctl.pane.editor.view_zoom()))
    win2.close(); pump(timeout=0.5)
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
