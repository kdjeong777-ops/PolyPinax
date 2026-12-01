# -*- coding: utf-8 -*-
"""261201-33(책갈피창·저장 SOT §4.7.14 '복사·이동 뒤 새 창에서 열기', 사진 보기 SOT §4.41, 사용자 지시·결정):
폴더로 복사·이동이 끝나면 그 파일을 **새 창**에서 열지 묻는다 — 늘 묻기, PDF 는 옮긴 파일들만의 파일 모드 목록, 사진은 사진 모드 새 창.

A. 책갈피창 PDF 두 개 복사 → 묻는 창(완료 글 + '2개 파일 목록') → [새 창에서 열기] → 새 창 한 길(`new_window.launch`)에 두 사본, 폴더 없음
B. [닫기] → 띄우지 않는다
C. 이동 하나 → 묻고, 새 경로로 띄운다(원본 경로 아님)
D. 같은 폴더로 이동(대상에서 빠짐)·취소 → 묻지 않는다
E. 사진 복사(`_photo_transfer`) → 묻고, `--photo` + 첫 사본
F. 새 창 쪽(`_nw_open`) — 파일 여럿이면 책갈피창이 그 파일들만의 파일 모드 목록, 첫 파일이 본문
수정 전 코드는 A·C·E·F 가 실패(묻지 않음·`build_args(files=)` 없음·여러 파일은 첫 파일만).
"""
import os, sys, time, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_xfer_open_%d" % os.getpid())   # 검사 작성 SOT §14.7.2 의 3
import modal_guard
modal_guard.install(label=lambda: "복사·이동 뒤 열기", echo=False)           # §14.7.2 의 6
import test_fixtures as fx
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


# 묻는 창 — 실제 QMessageBox 의 단추를 눌러 답한다(누른 단추 글자로 고른다)
answer = {"press": None, "asked": []}


def fake_exec(box):
    answer["asked"].append(box.text())
    want = answer["press"]
    for b in box.buttons():
        if want and b.text() == want:
            b.click()
            break
    return 0


QMessageBox.exec = fake_exec
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)   # 이동 확인은 예

from viewer import new_window
from viewer.i18n import tr
launched = []
new_window.launch = lambda args: (launched.append(list(args)), True)[1]   # 실제로 띄우지 않는다

root = Path(tempfile.mkdtemp(prefix="polypdf_xferopen_"))
try:
    folder = root / "f"; folder.mkdir()
    dst = root / "dst"; dst.mkdir()
    a, b, c = folder / "a.pdf", folder / "b.pdf", folder / "c.pdf"
    for p in (a, b, c):
        d = fitz.open(); d.new_page().insert_text((40, 80), p.stem); d.save(str(p)); d.close()

    from viewer import settings_store
    settings_store.save({"preferences": {"startup_mode": "none", "picture": {"view_kind": "mixed"}}})
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); spin(0.3)
    mw.open_folder(str(folder)); spin(0.8)
    bt = mw.bookmark_tree
    OPEN, CLOSE = tr("새 창에서 열기"), tr("닫기")

    # ── A ──
    answer.update(press=OPEN, asked=[]); launched.clear()
    bt._transfer_files([a, b], dst, False); spin(0.5)
    copies = [str(dst / "a.pdf"), str(dst / "b.pdf")]
    chk(len(answer["asked"]) == 1 and "2" in answer["asked"][0], "A 복사 뒤 한 번 묻는다(완료 글 + 2개 목록)", answer["asked"])
    want = new_window.build_args(files=copies)
    chk(launched == [want] and "--folder" not in want and all(x in want for x in copies),
        "A [새 창에서 열기] → 새 창 한 길에 두 사본(폴더 없이)", launched)

    # ── B ──
    answer.update(press=CLOSE, asked=[]); launched.clear()
    bt._transfer_files([c], dst, False); spin(0.5)
    chk(len(answer["asked"]) == 1 and not launched, "B [닫기] → 띄우지 않는다", (answer["asked"], launched))

    # ── C ──
    answer.update(press=OPEN, asked=[]); launched.clear()
    sub = root / "moved"; sub.mkdir()
    bt._transfer_files([folder / "c.pdf"], sub, True); spin(0.5)
    chk(len(answer["asked"]) == 1 and launched and str(sub / "c.pdf") in launched[0]
        and str(folder / "c.pdf") not in launched[0], "C 이동 뒤 새 경로로 띄운다", launched)

    # ── D ──
    answer.update(press=OPEN, asked=[]); launched.clear()
    bt._transfer_files([a], folder, True); spin(0.3)                    # 같은 폴더 — 이동 대상에서 빠짐
    QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.No)
    bt._transfer_files([b], sub, True); spin(0.3)                       # 이동 확인 취소
    QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Yes)
    chk(not answer["asked"] and not launched and b.exists(), "D 같은 폴더·취소면 묻지 않는다", (answer["asked"], launched))

    # ── E ──
    from PIL import Image
    pix = root / "pix"; pix.mkdir()
    pout = root / "pout"; pout.mkdir()
    for nm in ("p1.jpg", "p2.jpg"):
        Image.new("RGB", (64, 48), (200, 0, 0)).save(pix / nm, "JPEG")
    answer.update(press=OPEN, asked=[]); launched.clear()
    done = mw._photo_transfer([str(pix / "p1.jpg"), str(pix / "p2.jpg")], str(pout), False); spin(0.5)
    first = done[0][1] if done else ""
    chk(len(done) == 2 and len(answer["asked"]) == 1 and launched == [new_window.build_args(file=first, photo=True)],
        "E 사진 복사 → 묻고 사진 모드 새 창에 첫 사본", (done, answer["asked"], launched))

    # ── F ──
    opts, rest = new_window.parse(new_window.build_args(files=copies))
    chk(opts is not None and rest == copies, "F parse 왕복 — 파일 여럿", (opts, rest))
    mw2 = MainWindow(); mw2._skip_save_on_close = True
    mw2.resize(1200, 800); mw2.show(); spin(0.3)
    mw2._nw_open(opts, rest, []); spin(0.5)
    fx.wait_main_open(mw2)
    from viewer.pathutil import norm_key
    listed = sorted(norm_key(p) for p in mw2.bookmark_tree.all_file_paths())
    cur = mw2.main_view.current_file() if mw2.main_view else None
    chk(mw2.bookmark_tree._is_file_mode() and listed == sorted(norm_key(p) for p in copies),
        "F 새 창 책갈피창 = 옮긴 파일들만의 파일 모드 목록", listed)
    chk(bool(cur) and norm_key(str(cur)) == norm_key(copies[0]), "F 첫 파일이 본문", cur)
    mw2.close(); mw.close(); spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
