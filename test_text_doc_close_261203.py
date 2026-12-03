# -*- coding: utf-8 -*-
"""261203-7(텍스트 창 SOT §2.3, 단어장 SOT §11.6, 책갈피창·저장 SOT §4.7.14): 본문에 문서가 없으면 오른쪽 창도 비운다.

사용자 지시(2026-12-03): "다른 폴더를 선택 등에 따라 본뷰어에 보이는 파일이 없을 경우 텍스트창/단어장 등의 내용도 보이지 않게 해".

실제 MainWindow 로:
A 다른 폴더 열기(`open_folder`) — 본문이 비면 텍스트 창 줄·글·번역창·단어장(`_study_pdf`)도 비고 빈 쪽 안내
B 비운 뒤 늦게 온 텍스트 줄 결과(앞 요청 표)는 버린다
C 열린 파일을 지운 뒤(파일 작업 끝 삭제 갈래) — 오른쪽 창도 빈다
D 새 파일을 다시 열면 다시 채워진다
"""
import os, sys, json, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_doc_close_panes_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "문서 닫힘 오른쪽 창", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


root = Path(tempfile.mkdtemp(prefix="polypdf_docclose_"))
try:
    fa, fb = root / "FA", root / "FB"
    fa.mkdir(); fb.mkdir()
    shutil.copy(fx.text_pdf(), fa / "A.pdf")
    (fa / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")
    (fb / "note.txt").write_text("no pdf here", encoding="utf-8")       # PDF 가 없는 폴더
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1500, 900); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    tp = mw.text_panel
    mv = mw.main_view

    def open_a():
        mw.open_folder(fa); pump(200)
        A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
        mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
        mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
        mw._vm_text(); pump(100)
        t0 = time.perf_counter()
        while not (tp._rows and norm(tp._path) == norm(A)) and time.perf_counter() - t0 < 10:
            pump(50)
        return A

    def empty_state():
        return {"rows": len(tp._rows), "edit": tp.edit.toPlainText().strip()[:30], "pane": len(tp.tr_pane._rows),
                "study": mw._study_pdf, "doc": mv._doc is not None}

    A = open_a()
    chk(tp._rows and mw._study_pdf is not None, "준비 — A.pdf 를 열어 텍스트 창·단어장 대상이 있다",
        str((len(tp._rows), mw._study_pdf)))
    old_token = getattr(mw, "_text_token", 0)
    old_rows = [dict(r) for r in tp._rows]

    # ── A 다른 폴더 ──
    mw.open_folder(fb); pump(300)
    st = empty_state()
    chk(not st["doc"], "A 다른 폴더(PDF 없음)를 열면 본문이 빈다", str(st))
    chk(st["rows"] == 0 and st["edit"] == "", "A 텍스트 창 줄·글이 빈다", str(st))
    chk(st["pane"] == 0, "A 번역창도 빈다", str(st))
    chk(st["study"] is None, "A 단어장 대상(_study_pdf)이 빈다", str(st))
    chk(tp.info.text().startswith("PDF"), "A 텍스트 창은 빈 쪽 안내", tp.info.text())

    # ── B 늦게 온 결과 ──
    mw._on_text_rows(str(A), 0, old_rows, old_token)
    pump(50)
    chk(len(tp._rows) == 0, "B 비운 뒤 늦게 온 앞 요청의 줄은 버린다", str(len(tp._rows)))

    # ── D 다시 열면 채워진다 ──
    A = open_a()
    chk(len(tp._rows) > 0 and mw._study_pdf is not None, "D 새로 열면 텍스트 창·단어장 대상이 다시 채워진다",
        str((len(tp._rows), mw._study_pdf)))

    # ── C 열린 파일을 지운 뒤 ──
    mw._on_release_file(str(A)); pump(100)
    os.remove(A)
    mw._on_file_op_completed(str(A), ""); pump(200)
    st = empty_state()
    chk(st["rows"] == 0 and st["pane"] == 0 and st["study"] is None, "C 열린 파일을 지우면 오른쪽 창도 빈다", str(st))
    tp.tr_pane.shutdown()
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
