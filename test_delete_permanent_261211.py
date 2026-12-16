# -*- coding: utf-8 -*-
"""261211-98: Shift+Del — 파일 완전 삭제(PDF·사진) (책갈피창·저장 SOT §4.7.17.2, 사진 보기 SOT §4.25).

사용자 지시 "PDF나 사진 파일을 삭제시 Shift-Del을 할 경우 휴지통으로 보내지 말고 삭제(완전 삭제할 것인지 묻고 삭제)".
실제 MainWindow·실제 키(QTest — Shift 는 키 이벤트에 실린다). 휴지통 함수는 가짜(검사 폴더로 옮김 — 사용자 휴지통에 보내지 않는다).
  A 책갈피창 PDF Shift+Del — 확인 창은 '완전히 삭제'·기본 [아니요], [아니요] 면 그대로
  B [예] — 휴지통 함수를 부르지 않고 파일이 없어진다(검사 휴지통에도 없음)·목록에서 빠짐·본문이 연 파일이었으면 놓고 지움
  C 보통 Del 은 종전대로 휴지통
  D 사진 썸네일 줄 Shift+Del — 완전 삭제, 보통 Del 은 휴지통
  E 완전 삭제는 메인 스레드에서 하지 않는다(배경 `_file_op_bg`)
  F (261211-114) 완전 삭제가 실패하면 창 제목 '삭제 실패'·까닭 '지우지 못했습니다'(휴지통 말 없음) — PDF·`_trash_bg` 기본 까닭
  G (261211-114) 삭제 단추 툴팁·도움말 한·영에 Shift 완전 삭제(되돌릴 수 없음)
"""
import os, sys, tempfile, shutil, time, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)                     # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_delperm261211_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "완전 삭제", echo=False)    # §14.7.2 의 6
import test_fixtures as _fx
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


Y, N = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
answer = {"v": Y}
warns, questions = [], []


def _warning(parent, title, text, buttons=None, default=None, *a, **k):
    warns.append((str(title), str(text), default))
    return answer["v"]


QMessageBox.warning = staticmethod(_warning)
QMessageBox.question = staticmethod(lambda parent, title, text, *a, **k: (questions.append(str(text)), Y)[1])
QMessageBox.information = staticmethod(lambda *a, **k: None)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_delperm_"))
pdir, jdir = tmp / "pdf", tmp / "jpg"
pdir.mkdir(); jdir.mkdir()
trash = Path(tempfile.mkdtemp(prefix="polypdf_delperm_trash_"))
rm_threads = []


def fake_send2trash(p):
    os.rename(p, str(trash / Path(p).name))


_real_remove = os.remove
fail_on = {"v": None}


def spy_remove(p, *a, **k):
    rm_threads.append(threading.current_thread() is threading.main_thread())
    if fail_on["v"] and Path(p).name == fail_on["v"]:
        raise OSError(22, "검사 — 지울 수 없음")             # 'other' 까닭(기다리지 않고 바로)
    return _real_remove(p, *a, **k)


try:
    import fitz
    for i in range(1, 5):
        d = fitz.open()
        d.new_page().insert_text((72, 72), "PDF %d" % i)
        d.save(str(pdir / ("%d.pdf" % i))); d.close()
    from PIL import Image
    for i in range(1, 4):
        Image.new("RGB", (200 + i, 150), (40 * i, 90, 160)).save(jdir / ("%d.jpg" % i), "JPEG")
    _fx.autotag_off()
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: fake_send2trash
    os.remove = spy_remove

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw.open_folder(pdir)
    chk(pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == 4), "준비 — PDF 4개")
    bt.set_sort_mode(bt.SORT_NAME); pump()
    if not bt.is_edit_mode():
        bt.btn_edit.setChecked(True); pump()
    names = lambda: sorted(Path(str(it.data(0, bt.DATA_FILE))).name for it in bt._iter_file_nodes())
    node = lambda n: next(it for it in bt._iter_file_nodes() if Path(str(it.data(0, bt.DATA_FILE))).name == n)

    def del_rows(n, shift):
        tree = bt.tree
        tree.clearSelection()
        tree.setCurrentItem(node(n)); node(n).setSelected(True)
        tree.setFocus()
        QTest.keyClick(tree, Qt.Key.Key_Delete,
                       Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier)

    mw._on_bookmark_activated(str(pdir / "1.pdf"), 0)
    _fx.wait_main_open(mw); pump()                                        # §14.7.2 의 28

    # A — [아니요]
    answer["v"] = N; warns.clear(); questions.clear()
    del_rows("1.pdf", True); pump()
    w = warns[-1] if warns else ("", "", None)
    chk(warns and "완전히 삭제" in w[1] and "되돌릴 수 없" in w[1], "A 확인 창 — '완전히 삭제'·되돌릴 수 없음", str(warns or questions))
    chk(w[2] == N, "A 기본 단추는 [아니요]", str(w[2]))
    chk((pdir / "1.pdf").exists() and "1.pdf" in names(), "A [아니요] 면 그대로")

    # B — [예]
    answer["v"] = Y; warns.clear(); rm_threads.clear()
    del_rows("1.pdf", True); pump(lambda: "1.pdf" not in names(), 6)
    chk(not (pdir / "1.pdf").exists() and not (trash / "1.pdf").exists(), "B 완전 삭제 — 휴지통에 없다",
        str(sorted(p.name for p in trash.iterdir())))
    chk("1.pdf" not in names(), "B 책갈피창에서 빠진다", str(names()))
    cur = mw.main_view.current_file()
    chk(not cur or Path(str(cur)).name != "1.pdf", "B 본문은 지운 파일을 보이지 않는다", str(cur))
    chk(rm_threads and not any(rm_threads), "E 완전 삭제는 메인 스레드가 아니다", str(rm_threads))

    # C — 보통 Del
    warns.clear(); questions.clear()
    del_rows("2.pdf", False); pump(lambda: "2.pdf" not in names(), 6)
    chk((trash / "2.pdf").exists() and questions and "휴지통" in questions[-1] and not warns,
        "C 보통 Del 은 휴지통", str((questions, warns)))

    # F — 261211-114: 완전 삭제가 실패하면 까닭도 '지우지 못했다'(휴지통 말 없음)
    fail_on["v"] = "3.pdf"; warns.clear()
    del_rows("3.pdf", True); pump(lambda: len(warns) >= 2, 6)
    w = warns[-1] if len(warns) >= 2 else ("", "", None)
    chk(w[0] == "삭제 실패" and "3.pdf" in w[1] and "휴지통" not in w[1] and "지우지 못했습니다" in w[1],
        "F 완전 삭제 실패 창 — 휴지통 말 없이 '지우지 못했습니다'", str(warns))
    chk((pdir / "3.pdf").exists() and "3.pdf" in names(), "F 못 지운 파일은 목록에 그대로")
    fail_on["v"] = None
    _fob = mw._file_op_bg
    mw._file_op_bg = lambda *a, **k: None                      # 배경 작업이 결과 없이 끝난 경우(취소 등)
    try:
        res = mw._trash_bg([str(pdir / "4.pdf")], photo=False, permanent=True)
    finally:
        mw._file_op_bg = _fob
    e = res.get(str(pdir / "4.pdf"))
    chk(e is not None and "휴지통" not in str(e), "F 완전 삭제 길의 기본 까닭에 휴지통 말 없음", str(e))
    res = None
    mw._file_op_bg = lambda *a, **k: None
    try:
        res = mw._trash_bg([str(pdir / "4.pdf")], photo=False)
    finally:
        mw._file_op_bg = _fob
    chk("휴지통" in str(res.get(str(pdir / "4.pdf"))), "F 휴지통 길은 종전 그대로", str(res))

    # G — 261211-114: 삭제 단추 툴팁·도움말(한·영)에 Shift 완전 삭제
    tip = bt.btn_delete.toolTip()
    chk("완전 삭제" in tip and "되돌릴 수 없" in tip, "G 삭제 단추 툴팁에 Shift 완전 삭제", tip)
    hdir = Path(__file__).resolve().parent / "resources" / "help"
    ko = (hdir / "help_ko.html").read_text(encoding="utf-8")
    en = (hdir / "help_en.html").read_text(encoding="utf-8")
    chk("휴지통 없이 완전 삭제" in ko, "G 도움말(한)에 Shift 완전 삭제")
    chk("permanently" in en and "without the Recycle Bin" in en, "G 도움말(영)에 Shift 완전 삭제")

    # D — 사진 썸네일 줄
    mw._set_photo_mode(True)
    mw.open_folder(jdir)
    chk(pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == 3), "D 준비 — 사진 3장")
    bt.set_sort_mode(bt.SORT_NAME); pump()
    if not bt.is_edit_mode():
        bt.btn_edit.setChecked(True); pump()
    strip = mw._photo_strip
    mw._on_bookmark_activated(str(jdir / "1.jpg"), 0); pump(timeout=0.6)
    warns.clear()
    strip.setFocus()
    QTest.keyClick(strip, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
    pump(lambda: not (jdir / "1.jpg").exists(), 6)
    chk(warns and "완전히 삭제" in warns[-1][1] and not (jdir / "1.jpg").exists() and not (trash / "1.jpg").exists(),
        "D 썸네일 줄 Shift+Del — 완전 삭제", str((warns, sorted(p.name for p in trash.iterdir()))))
    mw._on_bookmark_activated(str(jdir / "2.jpg"), 0); pump(timeout=0.6)
    strip.setFocus()
    QTest.keyClick(strip, Qt.Key.Key_Delete)
    pump(lambda: not (jdir / "2.jpg").exists(), 6)
    chk((trash / "2.jpg").exists(), "D 썸네일 줄 보통 Del 은 휴지통")
    mw.close(); pump()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    os.remove = _real_remove
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(trash, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
