# -*- coding: utf-8 -*-
"""261201-30: 놓아 주기(`releaseFileRequested` → `_on_release_file`)가 아직 본문에 열지 않은 그 파일도 놓는다 (응답성 SOT §4.9,
책갈피창·저장 SOT §4.7.14).

종전: 본문에 **이미 열린** 파일만 닫았다. 그 파일을 데우는 중(`_cold_pending`)이거나 책갈피창이 이동을 아직 내보내지 않았으면
(`_pending_nav`·표지 먼저 `_quick_pend`) 아무것도 안 해, 데우기가 끝나면 그 파일을 열어 다시 쥐고 옮기기는 `WinError 32`
(기다려도 실패)였다(검사 격리 세션 261201-27 — test_bm_keep_selection_261115 C 의 E 를 늦춘 데우기로 5번 중 3번).

데우기는 `warm_read` 가 파일을 연 채로 늦추고(`WARM_DELAY` — 백신이 읽기를 붙드는 동안 옮기기는 32 로 다시 시도하고, 그 사이
데우기가 끝나 본문이 파일을 쥐면 끝내 실패), '처음 보는' 판정은 `is_warm` 을 늘 False 로. 옮기기는 실제 `_transfer_files`(확인 창만 자동 예).
W. x 줄을 실제 마우스로 눌러 데우는 중 → x 를 다른 폴더로 옮김 — 옮기기 성공, 끝나면 본문이 옮긴 경로, 옛 경로를 열지 않음
Q. 표지 먼저 대기(`_quick_nav` 잇단 두 번 — 두 번째가 대기) 중 그 파일을 옮김 — 옮기기 성공, 본문이 옮긴 경로
N. 데우는 중 이름 바꾸기가 실패하면(쓸 수 없음 흉내) 원래 경로로 연다
V. 데우는 중 '폴더로 이동'(`_transfer_files`)이 실패하면 원래 경로로 연다 — 거둔 열기가 남지 않는다(261201-35)
B. 2단·활성 창 0 에서 아래 책갈피창의 표지 먼저 대기 중 옮기면 아래 창(창 1)에 연다 — 위 창은 그대로(261201-35)
(검사 작성 SOT §14.7.2 — 실제 이벤트·실제 길, 수정 전 코드로 W·Q(261201-30)·V·B(261201-35) 실패 확인)
"""
import os, sys, time, tempfile, shutil, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"          # 검사 작성 SOT §14.7
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import Qt, QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "놓아 주기 데우는 중", echo=False)      # 검사 작성 SOT §14.7.2 의 6
QStandardPaths.setTestModeEnabled(True)                                # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_release_cold_%d" % os.getpid())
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
        try:
            with open(path, "rb") as f:             # 백신 검사가 늦는 읽기 — 그동안 파일을 쥐고 있다(옮기기는 32 로 다시 시도)
                f.read(1)
                time.sleep(WARM_DELAY[0])
        except OSError:
            pass                                    # 없어진 파일 — 원래 warm_read 가 알아서
    return _owarm(path, *a, **k)


W.warm_read = _slow_warm
_ois_warm = W.is_warm
COLD = [False]
W.is_warm = lambda p: (not COLD[0]) and _ois_warm(p)

import viewer.pathutil as PU
FAIL_MOVE = [None]
_orename = PU.rename_when_free


def _rename(src, dst, *a, **k):
    if FAIL_MOVE[0] and str(src) == FAIL_MOVE[0]:
        raise PermissionError(13, "대상 폴더에 쓸 수 없음(흉내)")
    return _orename(src, dst, *a, **k)


PU.rename_when_free = _rename

import test_fixtures as fx
fx.autotag_off()
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: None)
warns = []
QMessageBox.warning = staticmethod(lambda *a, **k: warns.append(str(a[2] if len(a) > 2 else a)))

root = Path(tempfile.mkdtemp(prefix="polypdf_release_cold_"))
try:
    src = root / "src"; dst = root / "dst"; src.mkdir(); dst.mkdir()
    for n in ("a", "x", "y", "z", "q", "v", "w"):
        doc = fitz.open()
        for k in range(3):
            doc.new_page().insert_text((50, 80), f"{n} p{k}")
        doc.save(str(src / f"{n}.pdf")); doc.close()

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

    bt.load_folder(src); spin(1200)
    try:
        bt.set_tree_view(False)
    except Exception:
        pass
    bt.btn_edit.setChecked(False); spin(200)
    click("a"); fx.wait_main_open(mw, 6); spin(4000, until=lambda: cur() and cur().stem == "a"); spin(300)
    chk(cur() is not None and cur().stem == "a" and not slot_errors, "준비 — a 를 열었다", f"{cur()} {slot_errors}")

    COLD[0] = True
    WARM_DELAY[0] = 1.5

    # ── W 데우는 중 옮김 ──
    del warns[:]
    click("x"); spin(100)
    chk(mw._main_opening(), "W 준비 — x 를 데우는 중")
    bt._transfer_files([str(src / "x.pdf")], dst, move=True)
    fx.wait_main_open(mw, 8); spin(6000, until=lambda: cur() == dst / "x.pdf"); spin(500)
    chk((dst / "x.pdf").exists() and not (src / "x.pdf").exists(), "W 옮기기 성공(WinError 32 없음)", str(warns))
    chk(cur() == dst / "x.pdf", "W 본문이 옮긴 경로", str(cur()))
    chk(not slot_errors, "W 예외 없음", str(slot_errors))

    # ── Q 표지 먼저 대기 중 옮김 ──
    del warns[:]
    bt.QUICK_SETTLE_MS = 400                          # 옮기기 시작 전에 대기가 풀리지 않게
    bt._quick_last_t = time.monotonic()               # 방금 옮겼다 — 다음 것은 대기(실제 잇단 ↓ 와 같은 상태)
    bt._quick_nav(str(src / "y.pdf"), 0)
    chk(bt.__dict__.get("_quick_pend") is not None, "Q 준비 — y 가 표지 먼저 대기")
    bt._transfer_files([str(src / "y.pdf")], dst, move=True)
    fx.wait_main_open(mw, 8); spin(6000, until=lambda: cur() == dst / "y.pdf"); spin(500)
    chk((dst / "y.pdf").exists() and not (src / "y.pdf").exists(), "Q 옮기기 성공", str(warns))
    chk(cur() == dst / "y.pdf", "Q 본문이 옮긴 경로(대기하던 열기가 따라감)", str(cur()))
    chk(not slot_errors, "Q 예외 없음", str(slot_errors))
    bt.QUICK_SETTLE_MS = type(bt).QUICK_SETTLE_MS

    # ── N 데우는 중 이름 바꾸기 실패 → 원래 경로로 ──
    del warns[:]
    click("z"); spin(100)
    chk(mw._main_opening(), "N 준비 — z 를 데우는 중")
    FAIL_MOVE[0] = str(src / "z.pdf")
    from PyQt6.QtWidgets import QDialog, QLineEdit
    _oexec = QDialog.exec

    def _auto_exec(dlg):
        ed = dlg.findChild(QLineEdit)
        if ed is not None:
            ed.setText(ed.text() + "_새")
            return QDialog.DialogCode.Accepted
        return _oexec(dlg)
    QDialog.exec = _auto_exec
    try:
        bt._edit_file_node(rows()["z"])
    finally:
        QDialog.exec = _oexec
    FAIL_MOVE[0] = None
    fx.wait_main_open(mw, 8); spin(6000, until=lambda: cur() == src / "z.pdf"); spin(500)
    chk(warns and (src / "z.pdf").exists(), "N 이름 바꾸기 실패 알림·원본 그대로", str(warns))
    chk(cur() == src / "z.pdf", "N 본문이 원래 경로(z)", str(cur()))
    chk(not slot_errors, "N 예외 없음", str(slot_errors))

    # ── V 데우는 중 '폴더로 이동' 실패 → 원래 경로로(261201-35) ──
    del warns[:]
    click("v"); spin(100)
    chk(mw._main_opening(), "V 준비 — v 를 데우는 중")
    FAIL_MOVE[0] = str(src / "v.pdf")
    bt._transfer_files([str(src / "v.pdf")], dst, move=True)
    FAIL_MOVE[0] = None
    fx.wait_main_open(mw, 8); spin(6000, until=lambda: cur() == src / "v.pdf"); spin(500)
    chk((src / "v.pdf").exists() and not (dst / "v.pdf").exists(), "V 옮기기 실패·원본 그대로")
    chk(cur() == src / "v.pdf", "V 본문이 원래 경로(v) — 거둔 열기가 풀린다(수정 전: 끝내 안 열림)", str(cur()))
    chk(not mw._main_opening() and not mw.__dict__.get("_release_cold"), "V 거둔 열기가 남지 않음",
        str(mw.__dict__.get("_release_cold")))
    chk(not slot_errors, "V 예외 없음", str(slot_errors))

    # ── B 2단·활성 창 0 에서 아래 책갈피창의 표지 먼저 대기 중 옮김 → 창 1 에(261201-35) ──
    rt = getattr(mw, "bookmark_tree_right", None)
    if rt is not None:
        mw._toggle_split(True); spin(300)
        rt.load_folder(src); spin(1200)
        mw._set_active_pane(0); spin(100)
        left_before = mw._mv[0].current_file()
        rt.QUICK_SETTLE_MS = 400
        rt._quick_last_t = time.monotonic()
        rt._quick_nav(str(src / "w.pdf"), 0)
        chk(mw._split_on and rt.__dict__.get("_quick_pend") is not None and mw._active_pane == 0,
            "B 준비 — 2단·활성 창 0·아래 책갈피창에 w 대기")
        rt._transfer_files([str(src / "w.pdf")], dst, move=True)
        right = lambda: Path(mw._mv[1].current_file()) if mw._mv[1].current_file() else None
        fx.wait_main_open(mw, 8); spin(6000, until=lambda: right() == dst / "w.pdf"); spin(500)
        chk(right() == dst / "w.pdf", "B 옮긴 w 는 아래 창(창 1)에", f"창1={right()} 창0={mw._mv[0].current_file()}")
        chk(mw._mv[0].current_file() == left_before, "B 위 창(창 0)은 그대로", f"{mw._mv[0].current_file()} / 앞 {left_before}")
        chk(not slot_errors, "B 예외 없음", str(slot_errors))
        rt.QUICK_SETTLE_MS = type(rt).QUICK_SETTLE_MS
    WARM_DELAY[0] = 0.0
    COLD[0] = False
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n%s — 실패 %d" % ("ALL PASS" if not fails else "FAIL", len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
