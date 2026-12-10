# -*- coding: utf-8 -*-
"""261210-2: 본문 툴바 '회전' 단추 — 누르기 직전 포커스의 대상, 여러 파일은 확인 뒤 바로 저장 (책갈피창·저장 SOT §4.7.31).

사용자 지시 "'쪽 크롭' 버튼 왼쪽에 '회전' 버튼 추가 … 선택하면 해당 선택 내용이 버튼의 아이콘으로 표시, 선택 이후 기억",
결정 Q1 '누르기 직전 포커스' · Q2 '회전 후 바로 저장된다고 주의를 하고, 확인하면 진행' · Q3 '나눈 단추 + ▾'.

A. 단추 — 편집 모드에서만 보임 · 크롭 바로 왼쪽 · 포커스를 가져가지 않음 · 처음 오른쪽 90°(그림 rotate_right)
B. ▾ 에서 '왼쪽 90° 회전' → 기억(split_last 'rotate_dir')·그림 rotate_left · 본문 포커스면 지금 쪽 -90
C. 그림 누름(기억한 왼쪽) — 썸네일 포커스면 고른 쪽만
D. 책갈피창 포커스 + 파일 하나 → 그 파일을 열고 모든 쪽 저장 전 회전(파일은 그대로)
E. 책갈피창 포커스 + 파일 둘 → 확인 창(기본 [취소], '바로 파일에 저장' 주의) — [취소] 면 그대로 · [회전 후 저장] 이면 파일마다 모든 쪽 /Rotate
F. 키 Ctrl+] 도 책갈피창 포커스면 같은 길(오른쪽 90°)
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_rotatebtn261210_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "회전 단추", echo=False)               # 검사 작성 SOT §14.7.2 의 6
import test_fixtures as _fx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def file_rot(p):
    d = fitz.open(str(p))
    try:
        return [pg.rotation for pg in d]
    finally:
        d.close()


def img(ic):
    return ic.pixmap(16, 16).toImage()


root = Path(tempfile.mkdtemp(prefix="rotatebtn261210_"))
try:
    folder = root / "f"; folder.mkdir()
    names = ["a", "b", "c", "d", "e", "g"]
    for n in names:
        d = fitz.open()
        for i in range(2):
            d.new_page(width=595, height=842).insert_text((72, 300), "%s P%d" % (n, i + 1))
        d.save(str(folder / (n + ".pdf"))); d.close()
    P = {n: folder / (n + ".pdf") for n in names}
    from viewer.app import MainWindow
    from viewer.widgets import icons as _ic
    from viewer import modal_util
    _ic.SPLIT_LAST.pop("rotate_dir", None)
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1300, 900); mw.show(); mw.activateWindow(); spin(0.3)
    mw.open_folder(str(folder)); spin(0.8)
    mw._on_bookmark_activated(str(P["a"]), 0)
    _fx.wait_main_open(mw); spin(0.3)                                       # §14.7.2 의 28
    QMessageBox.information = staticmethod(lambda *a_, **k: None)
    mw._confirm_edit_save = lambda *a_, **k: "discard"
    bt, mv, pt = mw.bookmark_tree, mw.main_view, mw.page_thumbs

    # A — 단추
    btn = mv.btn_rotate
    if bt.is_edit_mode():
        bt.btn_edit.setChecked(False); spin(0.3)
    chk(not btn.isVisible(), "A1 보기 모드에서는 보이지 않는다")
    bt.btn_edit.setChecked(True); spin(0.4)
    chk(btn.isVisible() and mv.btn_crop.isVisible(), "A2 편집 모드에서 보인다(크롭과 함께)")
    bar = mv._toolbar
    ir, ic_ = bar.indexOf(btn), bar.indexOf(mv.btn_crop)
    chk(ir >= 0 and ir + 1 == ic_, "A3 크롭 바로 왼쪽", "(%d, %d)" % (ir, ic_))
    chk(btn.focusPolicy() == Qt.FocusPolicy.NoFocus, "A4 포커스를 가져가지 않는다")
    chk(mv.rotate_dir() == "right" and img(btn.icon()) == img(_ic.themed_icon("rotate_right", size=16, dpr=2.0)),
        "A5 처음은 오른쪽 90° — 그림 rotate_right")
    acts = [a.text() for a in btn.menu().actions()]
    chk(acts == ["오른쪽 90° 회전", "왼쪽 90° 회전", "180° 회전"], "A6 ▾ 세 방향", str(acts))

    # B — ▾ 에서 왼쪽, 본문 포커스 → 지금 쪽
    mv.view.setFocus(); spin(0.2)
    mv.go_to_page(1); spin(0.4)
    btn.menu().actions()[1].trigger(); spin(0.8)
    chk(_ic.SPLIT_LAST.get("rotate_dir") == "left" and mv.rotate_dir() == "left", "B1 고른 방향을 기억한다(split_last)")
    chk(img(btn.icon()) == img(_ic.themed_icon("rotate_left", size=16, dpr=2.0)), "B2 그림이 rotate_left 로 바뀐다")
    r = mw._rotations_for(str(P["a"]))
    chk(r == {1: 270}, "B3 본문 포커스 — 지금 쪽(2쪽)만 왼쪽 90°", str(r))

    # C — 그림 누름, 썸네일 포커스 → 고른 쪽
    pt.list.setFocus(); spin(0.2)
    pt.list.clearSelection(); pt.list.item(0).setSelected(True); spin(0.1)
    from PyQt6.QtCore import QPoint
    QTest.mouseClick(btn, Qt.MouseButton.LeftButton, pos=QPoint(10, btn.height() // 2))   # 그림 쪽(▾ 아님)
    spin(0.8)
    r = mw._rotations_for(str(P["a"]))
    chk(r == {0: 270, 1: 270}, "C1 썸네일 포커스 — 고른 1쪽만 기억한 왼쪽 90°", str(r))
    chk(QApplication.focusWidget() is pt.list or pt.list.isAncestorOf(QApplication.focusWidget()),
        "C2 누른 뒤에도 포커스는 썸네일에")

    def tree_select(paths):
        tw = bt.tree
        tw.clearSelection()
        items = [it for it in bt._iter_file_nodes() if str(it.data(0, bt.DATA_FILE)) in [str(p) for p in paths]]
        for it in items:
            it.setSelected(True)
        if items:
            tw.setCurrentItem(items[-1], 0, tw.selectionModel().SelectionFlag.NoUpdate)
        tw.setFocus(); spin(0.2)
        return len(items)

    # D — 책갈피창 포커스 + 파일 하나
    mw._confirm_edit_save = lambda *a_, **k: "discard"
    n = tree_select([P["b"]])
    btn.click(); spin(0.5)
    _fx.wait_main_open(mw); spin(0.8)
    cur = mw.main_view.current_file()
    chk(n == 1 and cur and os.path.normcase(str(cur)) == os.path.normcase(str(P["b"])), "D1 그 파일을 본문에 연다", str(cur))
    r = mw._rotations_for(str(P["b"]))
    chk(r == {0: 270, 1: 270}, "D2 모든 쪽 저장 전 회전(왼쪽)", str(r))
    chk(file_rot(P["b"]) == [0, 0], "D3 파일은 그대로([저장] 대기)")

    # E — 파일 둘: 확인 창
    seen = []
    answer = {"t": "취소"}
    _orig_rm = modal_util.run_modal

    def fake_run_modal(dlg):
        if isinstance(dlg, QMessageBox):
            seen.append((dlg.text(), dlg.informativeText(), dlg.defaultButton().text() if dlg.defaultButton() else ""))
            for b in dlg.buttons():
                if answer["t"] in b.text().replace("&", ""):
                    b.click()
                    break
            return 0
        return _orig_rm(dlg)
    modal_util.run_modal = fake_run_modal
    try:
        tree_select([P["c"], P["d"]])
        btn.click(); spin(1.0)
        chk(seen and "2개" in seen[-1][0] and "바로 파일에 저장" in seen[-1][0], "E1 확인 창 — 개수와 '바로 파일에 저장' 주의",
            str(seen[-1] if seen else None))
        chk(seen and "취소" in seen[-1][2].replace("&", "") or (seen and seen[-1][2] in ("Cancel",)),
            "E2 기본 단추는 [취소]", str(seen[-1] if seen else None))
        chk(file_rot(P["c"]) == [0, 0] and file_rot(P["d"]) == [0, 0], "E3 [취소] 면 파일은 그대로")
        answer["t"] = "회전 후 저장"
        tree_select([P["c"], P["d"]])
        btn.click(); spin(3.0)
        chk(file_rot(P["c"]) == [270, 270] and file_rot(P["d"]) == [270, 270],
            "E4 [회전 후 저장] — 파일마다 모든 쪽 /Rotate 에 왼쪽 90°", str((file_rot(P["c"]), file_rot(P["d"]))))
        chk(not mw._rotations_for(str(P["c"])) and not mw._rotations_for(str(P["d"])), "E5 저장 전 회전으로 남기지 않는다")

        # F — 키 Ctrl+] 도 같은 길(오른쪽)
        tree_select([P["e"], P["g"]])
        QTest.keyClick(bt.tree, Qt.Key.Key_BracketRight, Qt.KeyboardModifier.ControlModifier); spin(3.0)
        chk(file_rot(P["e"]) == [90, 90] and file_rot(P["g"]) == [90, 90],
            "F1 책갈피창 포커스 Ctrl+] — 고른 파일들 오른쪽 90° 저장", str((file_rot(P["e"]), file_rot(P["g"]))))
    finally:
        modal_util.run_modal = _orig_rm
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(str(root), ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
