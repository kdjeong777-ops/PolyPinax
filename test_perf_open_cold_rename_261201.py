# -*- coding: utf-8 -*-
"""261201-26: 데우는 중(처음 보는 PDF 열기, 응답성 SOT §4.9)에 그 파일 이름을 바꾸거나 옮기거나 지우면 — 데우는 중인 열기도
파일 작업의 한 길(`fileOpCompleted`·`filesRelocated`, 책갈피창·저장 SOT §4.7.14)을 따라간다.

종전: `_cold_pending` 이 옛 경로를 들고 있어 데우기가 끝날 때 옛(없는) 경로로 열려 본문이 비고 책갈피창 줄이 옛 이름으로 돌아갔다
(검사 격리 세션 261201-24 가 찾음 — 백신으로 데우기가 느린 기계에서 열자마자 F2).

데우기는 `warm_read` 를 늦춰(`WARM_DELAY`) 흉내 내고, '처음 보는' 판정은 `is_warm` 을 늘 False 로.
P. 빈 창에서 `open_pdfs` 로 p1 을 데우는 중 이름 변경 — 끝나면 본문이 새 이름(종전 None), 줄도 새 이름
R. b 줄을 실제 마우스로 눌러 데우는 중 → 이름 변경(`_edit_file_node`, 대화상자만 자동 OK) — 끝나면 본문이 새 이름, 줄도 새 이름(옛 이름 줄 없음)
M. c 데우는 중 → 옮김(디스크 이름 바꾸기 + `filesRelocated` 만 — 사진·폴더 옮기기 길) — 끝나면 본문이 새 경로
D. d 데우는 중 → 휴지통(`_trash_files`) — 지운 d 를 열지 않고, '열 수 없음' 알림 없음·데우는 중 표시가 남지 않음(지킴 — 종전에도 통과)
(검사 작성 SOT §14.7.2 — 실제 이벤트·실제 신호, 수정 전 코드로 P·R·M 실패 확인)
"""
import os, sys, time, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"          # 검사 작성 SOT §14.7
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import Qt, QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication, QDialog, QLineEdit
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "데우는 중 이름 변경", echo=False)      # 검사 작성 SOT §14.7.2 의 6
QStandardPaths.setTestModeEnabled(True)                                # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_cold_rename_%d" % os.getpid())
fails = []
slot_errors = []
sys.excepthook = lambda t, v, tb: slot_errors.append(f"{t.__name__}: {v}")


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(ms, until=None):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(5)
        if until is not None and until():
            break


import viewer.workers as W
WARM_DELAY = [0.0]
_owarm = W.warm_read


def _slow_warm(path, *a, **k):
    if WARM_DELAY[0]:
        time.sleep(WARM_DELAY[0])                   # 백신 검사가 늦는 파일(배경)
    return _owarm(path, *a, **k)


W.warm_read = _slow_warm
_ois_warm = W.is_warm
COLD = [False]
W.is_warm = lambda p: (not COLD[0]) and _ois_warm(p)

import test_fixtures as fx
fx.autotag_off()

# 이름 변경 대화상자만 자동으로 '_새' 를 붙여 OK(나머지 길은 실제 코드)
_oexec = QDialog.exec


def _auto_exec(dlg):
    ed = dlg.findChild(QLineEdit)
    if dlg.windowTitle() and ed is not None:
        ed.setText(ed.text() + "_새")
        return QDialog.DialogCode.Accepted
    return _oexec(dlg)


root = Path(tempfile.mkdtemp(prefix="polypdf_cold_rename_"))
try:
    for n in ("a", "b", "c", "d"):
        doc = fitz.open()
        for k in range(3):
            doc.new_page().insert_text((50, 80), f"{n} p{k}")
        doc.save(str(root / f"{n}.pdf")); doc.close()
    other = root / "옮긴곳"; other.mkdir()

    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1200, 800); mw.show(); app.processEvents()
    mv = mw.main_view
    bt = mw.bookmark_tree

    def cur():
        f = mv.current_file()
        return Path(f) if f else None

    def rows():
        return {Path(n.data(0, bt.DATA_FILE)).stem: n for n in bt._iter_file_nodes()}

    def click(stem):
        it = rows()[stem]
        bt.tree.scrollToItem(it)
        QTest.mouseClick(bt.tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         bt.tree.visualItemRect(it).center())

    # ── P 빈 창에서 open_pdfs 로 데우는 중 이름 변경(검사 격리 세션이 찾은 그대로) ──
    pdir = root / "p"; pdir.mkdir()
    pf = []
    for n in ("p1", "p2"):
        doc = fitz.open(); doc.new_page().insert_text((50, 80), n); doc.save(str(pdir / f"{n}.pdf")); doc.close()
        pf.append(pdir / f"{n}.pdf")
    COLD[0] = True
    WARM_DELAY[0] = 1.2
    mw.open_pdfs(pf); spin(100)
    chk(mw._main_opening(), "P 준비 — 빈 창에서 p1 을 데우는 중")
    first = rows().get("p1")
    if first is not None:
        QDialog.exec = _auto_exec
        try:
            bt._edit_file_node(first)
        finally:
            QDialog.exec = _oexec
    p1_new = pdir / "p1_새.pdf"
    fx.wait_main_open(mw, 6); spin(4000, until=lambda: cur() == p1_new); spin(800)
    names = set(rows())
    chk(cur() == p1_new, "P 데우기 끝 — 본문이 새 이름(p1_새)", str(cur()))
    chk("p1_새" in names and "p1" not in names, "P 책갈피창 줄이 새 이름(옛 이름으로 돌아가지 않음)", str(sorted(names)))
    chk(not slot_errors, "P 예외 없음", str(slot_errors))
    COLD[0] = False
    WARM_DELAY[0] = 0.0

    bt.load_folder(root); spin(1200)
    try:
        bt.set_tree_view(False)
    except Exception:
        pass
    bt.btn_edit.setChecked(False); spin(200)
    click("a"); fx.wait_main_open(mw, 6); spin(4000, until=lambda: cur() and cur().stem == "a"); spin(300)
    chk(cur() is not None and cur().stem == "a" and not slot_errors, "준비 — a 를 열었다", f"{cur()} {slot_errors}")

    COLD[0] = True
    WARM_DELAY[0] = 1.2

    # ── R 데우는 중 이름 변경 ──
    click("b"); spin(100)
    chk(mw._main_opening(), "R 준비 — b 를 데우는 중")
    QDialog.exec = _auto_exec
    try:
        bt._edit_file_node(rows()["b"])
    finally:
        QDialog.exec = _oexec
    spin(200)
    b_new = root / "b_새.pdf"
    chk(b_new.exists() and not (root / "b.pdf").exists(), "R 디스크 이름이 바뀌었다")
    fx.wait_main_open(mw, 6); spin(4000, until=lambda: cur() == b_new); spin(500)
    chk(cur() == b_new, "R 데우기 끝 — 본문이 새 이름(b_새)", str(cur()))
    names = set(rows())
    chk("b_새" in names and "b" not in names, "R 책갈피창 줄이 새 이름(옛 이름 줄이 돌아오지 않음)", str(sorted(names)))
    chk(not slot_errors, "R 예외 없음", str(slot_errors))

    # ── M 데우는 중 옮김(filesRelocated 만) ──
    click("c"); spin(100)
    chk(mw._main_opening(), "M 준비 — c 를 데우는 중")
    c_old, c_new = root / "c.pdf", other / "c.pdf"
    os.replace(str(c_old), str(c_new))
    bt.filesRelocated.emit([[str(c_old), str(c_new)]])
    fx.wait_main_open(mw, 6); spin(4000, until=lambda: cur() == c_new); spin(500)
    chk(cur() == c_new, "M 데우기 끝 — 본문이 옮긴 경로", str(cur()))
    chk(not slot_errors, "M 예외 없음", str(slot_errors))

    # ── D 데우는 중 휴지통 ──
    before = cur()
    click("d"); spin(100)
    chk(mw._main_opening(), "D 준비 — d 를 데우는 중")
    d_path = str(root / "d.pdf")
    gone = root.parent / ("polypdf_cold_rename_gone_%d.pdf" % os.getpid())

    def _fake_trash(paths, photo=False):
        out = {}
        for p in paths:
            os.replace(p, str(gone))
            out[p] = None
        return out
    bt.trash_runner = _fake_trash
    msgs = []
    mw.status.messageChanged.connect(msgs.append)
    bt._trash_files([rows()["d"]])
    fx.wait_main_open(mw, 6); spin(2000)
    msg = " | ".join(m for m in msgs if m)
    # 지운 줄 다음 줄로 선택이 옮겨 가 그 파일이 열리는 것은 책갈피창의 종전 동작 — 여기서는 지운 d 를 열지 않는 것만 본다
    chk(cur() is not None and cur().stem != "d", "D 데우기 끝 — 지운 d 를 열지 않음", f"{cur()} / 앞 {before}")
    chk("d.pdf" not in msg, "D '열 수 없음' 알림 없음", repr(msg))
    chk(not mw._main_opening(), "D 데우는 중 표시가 남지 않음")
    chk(not slot_errors, "D 예외 없음", str(slot_errors))
    try:
        gone.unlink()
    except OSError:
        pass
    WARM_DELAY[0] = 0.0
    COLD[0] = False
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n%s — 실패 %d" % ("ALL PASS" if not fails else "FAIL", len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
