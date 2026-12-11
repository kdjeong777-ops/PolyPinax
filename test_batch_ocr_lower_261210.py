# -*- coding: utf-8 -*-
"""261210-3(사용자 지시 "여러 파일을 일괄 OCR시 아래로 숨겨지지 않음(숨겨지게 수정)") — 폴더 일괄 OCR 진행 창 [아래로].

응답성 SOT §4.3 '원본을 고치지만 내리는 일', 책갈피창·저장 SOT §4.4.2 B3. 검사가 만든 폴더: a.pdf(스캔 4쪽)·b.pdf(스캔 3쪽)·c.pdf(스캔 3쪽), 책갈피 없음.
실제 MainWindow 로 `_action_batch_ocr` → [폴더] → '예':
  A  '일괄 OCR' 진행 창에 [아래로] 가 있고, 누르면 진행 창이 숨고 주 창이 막히지 않으며(모달 없음) 작업 창에 오른다
  B  내려 둔 동안 아직 끝나지 않은 파일은 '읽는 파일'(그 파일 저장 거절), 남은 파일이 있다
  C  내려 둔 동안 일괄 OCR 을 다시 부르면 대상 창 없이 "도는 중" 으로 거절(ⓑ — 같은 파일의 보류 OCR 을 두 일꾼이 함께 쓰지 않게)
  D  일괄이 제 차례에 하는 저장은 막히지 않는다 — 세 파일 모두 책갈피를 써서 저장·OCR 확정, 끝나면 작업 창·읽는 파일이 빈다
  E  (261211-9, SOT 점검 261211-7 K3) 내려 둔 동안 텍스트 창 OCR(`_start_text_ocr`)은 일괄이 아직 읽는 파일이면 거절, 폴더 밖 파일은 그대로
  F  (261211-36, SOT 점검 261211-33 K4) 책갈피 자동 생성(`_start_bookmarker`)도 같은 규칙
**수정 전 코드로 실패**([아래로] 가 없다·다시 부르면 대상 창이 뜬다 · E 는 261211-9 전 코드로 거절 없이 OCR 로 들어간다).
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261210")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox, QPushButton
from PyQt6.QtTest import QTest

QStandardPaths.setTestModeEnabled(True)
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


app = QApplication.instance() or QApplication(sys.argv)
import modal_guard
guard = modal_guard.install(label=lambda: "일괄 OCR 아래로", echo=False)
infos = []
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else ""))
QMessageBox.warning = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)

root = Path(tempfile.mkdtemp(prefix="polypdf_batch261210_"))
from viewer.study import study_store as ss
ss.enable_pending(True, root / "pend" / "study_pending_test.db")
import test_fixtures as _fx
folder = root / "docs"
folder.mkdir(parents=True)


def _scan(dst, n):
    s = fitz.open(_fx.scanned_pdf())
    d = fitz.open()
    d.insert_pdf(s, from_page=0, to_page=min(n, s.page_count) - 1)
    d.save(str(dst))
    d.close()
    s.close()


A, B, C = folder / "a.pdf", folder / "b.pdf", folder / "c.pdf"
_scan(A, 4)
_scan(B, 3)
_scan(C, 3)
OTHER = root / "other.pdf"                   # 일괄 폴더 밖 — 텍스트 창 OCR 이 막히지 않아야 한다(E)
_scan(OTHER, 1)


def toc_of(p):
    d = fitz.open(str(p))
    try:
        return d.get_toc()
    finally:
        d.close()


from viewer.widgets import batch_ocr_target as _bot
from viewer.app import MainWindow
from viewer.history import HistoryItem
mw = MainWindow(); mw.show(); app.processEvents()
from viewer import folder_batch as _fb0
_fb0.clear(mw, "batch_ocr")
mw._load_main(HistoryItem(str(A), 0, "", "bookmark")); app.processEvents(); QTest.qWait(300)
_fx.wait_main_open()

opened = []
plan = {"steps": []}


def _exec(self):
    self.show(); app.processEvents()
    opened.append(True)
    for step in plan["steps"]:
        step(self); app.processEvents()
    return self.result()
_bot.BatchOcrTargetDialog.exec = _exec


def click(w):
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=w.rect().center())


def lower_dlg():
    from viewer.widgets.progress_dialog import ProgressDialog
    for w in app.topLevelWidgets():
        if isinstance(w, ProgressDialog) and w.isVisible() and w.windowTitle() == "일괄 OCR":
            return w
    return None


seen = {}


def _drive():
    """진행 창이 뜨면 [아래로] 를 마우스로 누르고, 내려 둔 동안 B·C 를 본다(한 번만)."""
    if seen.get("done"):
        return
    p = lower_dlg()
    if p is None:
        return
    b = p.findChild(QPushButton, "progress_lower")
    seen["has_lower"] = b is not None and b.isVisible()
    if not seen["has_lower"]:
        seen["done"] = True
        return
    click(b)
    app.processEvents()
    seen["dlg_hidden"] = not p.isVisible()
    seen["no_modal"] = QApplication.activeModalWidget() is None
    seen["in_jobs"] = bool(mw._jobs_list())
    rd = [x for x in (A, B, C) if mw._lowered_reader(str(x))]
    seen["reading"] = [x.name for x in rd]
    # C — 내려 둔 동안 다시 부르기
    n0 = len(opened)
    infos_n = len(infos)
    plan["steps"] = []
    mw._action_batch_ocr()
    app.processEvents()
    seen["reopened"] = len(opened) > n0
    seen["refused"] = any("도는 중" in s for s in infos[infos_n:])
    # E — 261211-9(K3): 텍스트 창 OCR(`_start_text_ocr`) — 일괄이 아직 읽는 파일은 거절, 무관한 파일은 통과(언어 확인까지 가면 통과)
    passed = []
    orig_langs = mw._ensure_ocr_langs
    mw._ensure_ocr_langs = lambda *a, **k: (passed.append(True), False)[1]
    try:
        busy = [x for x in (A, B, C) if mw._lowered_reader(str(x))]
        infos_n = len(infos)
        if busy:
            mw._start_text_ocr(str(busy[-1]), [0], "eng", False)
        seen["ocr_refused"] = bool(busy) and not passed and any("아직 읽는 중" in s for s in infos[infos_n:])
        passed.clear()
        mw._start_text_ocr(str(OTHER), [0], "eng", False)
        seen["ocr_other_ok"] = bool(passed)
    finally:
        mw._ensure_ocr_langs = orig_langs
    # F — 261211-36(K4): 책갈피 자동 생성(`_start_bookmarker`)도 같은 규칙 — 일꾼을 만들기 전에 거절, 무관한 파일은 일꾼까지 간다
    import viewer.app as _va
    made = []
    orig_bw = _va.BookmarkerWorker

    class _Stop(Exception):
        pass

    def _fake_bw(pdf, opts):
        made.append(str(pdf))
        raise _Stop()
    _va.BookmarkerWorker = _fake_bw
    try:
        busy = [x for x in (A, B, C) if mw._lowered_reader(str(x))]
        infos_n = len(infos)
        if busy:
            try:
                mw._start_bookmarker(Path(busy[-1]), {})
            except _Stop:                         # 수정 전 코드: 거절 없이 일꾼까지 간다
                pass
        seen["bm_refused"] = bool(busy) and not made and any("아직 읽는 중" in s for s in infos[infos_n:])
        try:
            mw._start_bookmarker(Path(OTHER), {})
        except _Stop:
            pass
        seen["bm_other_ok"] = made == [str(OTHER)]
    finally:
        _va.BookmarkerWorker = orig_bw
        mw._bookmarker_worker = None
    seen["done"] = True


drv = QTimer()
drv.setInterval(100)
drv.timeout.connect(_drive)


def click_folder(d):
    click(d.rb_folder)


def click_ok(d):
    click(d.buttons.button(QDialogButtonBox.StandardButton.Ok))


plan["steps"] = [click_folder, click_ok]
drv.start()
t0 = time.time()
mw._action_batch_ocr()                    # 폴더 일괄이 끝날 때까지 돌아오지 않는다(진행 창 길)
drv.stop()
print("   실행 %.1fs · %s" % (time.time() - t0, seen))

chk(seen.get("has_lower"), "A '일괄 OCR' 진행 창에 [아래로] 가 있다", str(seen))
chk(seen.get("dlg_hidden") and seen.get("no_modal") and seen.get("in_jobs"),
    "A [아래로] 를 누르면 진행 창이 숨고 주 창이 막히지 않으며 작업 창에 오른다", str(seen))
chk(bool(seen.get("reading")), "B 내려 둔 동안 아직 끝나지 않은 파일은 '읽는 파일'(그 저장 거절)", str(seen.get("reading")))
chk(seen.get("refused") and not seen.get("reopened"), "C 내려 둔 동안 일괄 OCR 을 다시 부르면 대상 창 없이 '도는 중' 으로 거절", str(seen))
chk(seen.get("ocr_refused"), "E 내려 둔 동안 일괄이 아직 읽는 파일의 텍스트 창 OCR 은 '아직 읽는 중' 으로 거절(261211-9)", str(seen))
chk(seen.get("ocr_other_ok"), "E 일괄과 무관한 파일의 텍스트 창 OCR 은 막지 않는다", str(seen))
chk(seen.get("bm_refused"), "F 내려 둔 동안 일괄이 아직 읽는 파일의 책갈피 자동 생성은 '아직 읽는 중' 으로 거절(261211-36)", str(seen))
chk(seen.get("bm_other_ok"), "F 일괄과 무관한 파일의 책갈피 자동 생성은 막지 않는다", str(seen))
ta, tb, tc = toc_of(A), toc_of(B), toc_of(C)
chk(all((ta, tb, tc)), "D 일괄의 제 저장은 막히지 않는다 — 세 파일 모두 책갈피를 써서 저장", f"a={ta} b={tb} c={tc}")
st = ss.StudyStore()
pend = set(st.pending_keys())
ok = all(len(st.done_pages(ss.file_key_for(str(p)))) >= 3 and ss.file_key_for(str(p)) not in pend for p in (A, B, C))
st.close()
chk(ok, "D 세 파일 모두 OCR 확정(보류 아님)")
QTest.qWait(300); app.processEvents()
chk(not mw._jobs_list() and mw._lowered_reader(str(A)) is None and not getattr(mw, "_batch_ocr_running", False),
    "D 끝나면 작업 창·읽는 파일·도는 중 표시가 빈다")

mw.close()
app.processEvents()
shutil.rmtree(root, ignore_errors=True)
print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
