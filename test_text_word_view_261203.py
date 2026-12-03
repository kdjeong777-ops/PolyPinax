# -*- coding: utf-8 -*-
"""261203-6(텍스트 창 SOT §7.1): Word 저장은 텍스트 창에 지금 보이는 글 — 원문만·번역만·나란히(둘 다), 이름 끝 _한글/_eng.

사용자 지시(2026-12-03): "word 저장시 텍스트창에서 현재 보이는 텍스트를 저장해. 만일 병렬로 보일 경우 둘다 저장해.
파일이름은 한글을 끝에 _한글, 영문은 끝에 _eng를 붙여". 결정 — 범위·전체는 끝까지 번역해 담는다(배경·진행·취소).

실제 처리기 `MainWindow._on_text_export_word` 로(저장·범위 대화상자만 값을 돌려주게 바꾼다):
A 이름 — 꼬리 붙이기·이미 있으면 한 번만(순수 함수)
B 원문만 · 현재 쪽 → `_eng` 하나, 영어
C 번역만 · 현재 쪽 → `_한글` 하나, 한국어(모델이 있을 때)
D 나란히 · 범위 1-3 → 둘, 번역 파일은 세 쪽 모두 한국어, 번역은 메인이 아닌 스레드, 메인 정지 < 1초
E 번역 중 취소 → 아무 파일도 없다(둘 중 하나만 남지 않는다)
F 고른 이름에 꼬리가 이미 있으면 두 번 붙지 않는다
"""
import os, sys, json, tempfile, shutil, time, threading, re
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_text_word_view_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "Word 보기 저장", echo=False)   # 검사 작성 SOT §14.7.2 의 6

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


def doc_text(p):
    from docx import Document
    return "\n".join(x.text for x in Document(str(p)).paragraphs)


def hangul(s):
    return len(re.findall(r"[\uac00-\ud7a3]", s))


def latin(s):
    return len(re.findall(r"[A-Za-z]", s))


# ── A 이름 ──
from viewer import text_word as tw
pv = tw.view_paths(r"C:\x\논문", "en", True, True)
chk(pv == {"orig": r"C:\x\논문_eng.docx", "tr": r"C:\x\논문_한글.docx"}, "A 영어 원문 — 원문 _eng · 번역 _한글", str(pv))
pv = tw.view_paths(r"C:\x\논문_eng", "ko", True, False)
chk(pv == {"orig": r"C:\x\논문_한글.docx"}, "A 꼬리가 이미 있으면 떼고 붙인다", str(pv))

from viewer.study import offline_mt as _mt
have_models = _mt.engine_importable() and all(_mt.model_ready(p) for p in _mt.PAIRS)
root = Path(tempfile.mkdtemp(prefix="polypdf_wordview_"))
try:
    shutil.copy(fx.text_pdf(), root / "A.pdf")
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "A", "file": "A.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.warning = staticmethod(lambda *a, **k: None)
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1500, 900); mw.show(); app.processEvents()
    fx.autotag_off(mw)
    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "A.pdf")
    mw._on_bookmark_activated(A, 0); fx.wait_main_open(mw)
    mw.bookmark_tree.btn_edit.setChecked(False); pump(50)
    mw._vm_text(); pump(300)
    tp = mw.text_panel
    tp.set_translate_direction("auto")
    out = root / "out"
    out.mkdir()

    def save(name, scope="page", rng="1-3"):
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(out / name), ""))
        QInputDialog.getText = staticmethod(lambda *a, **k: (rng, True))
        mw._on_text_export_word(scope)
        pump(100)

    # ── B 원문만 ──
    tp.set_translate_enabled(False); pump(50)
    save("b.docx")
    files = sorted(p.name for p in out.glob("b*.docx"))
    chk(files == ["b_eng.docx"], "B 원문만 — 원문 파일 하나, 이름 끝 _eng", str(files))
    if files:
        t = doc_text(out / files[0])
        chk(latin(t) > 50 and hangul(t) == 0, "B 원문 파일은 영어 글", t[:80])

    if not have_models:
        print("SKIP - C·D·E·F — 번역 모델(public\\mt)·엔진이 없다")
    else:
        # ── C 번역만 ──
        tp.set_translate_mode("only"); tp.set_translate_enabled(True); pump(50)
        save("c.docx")
        files = sorted(p.name for p in out.glob("c*.docx"))
        chk(files == ["c_한글.docx"], "C 번역만 — 번역 파일 하나, 이름 끝 _한글", str(files))
        if files:
            t = doc_text(out / files[0])
            chk(hangul(t) > 20, "C 번역 파일은 한국어 글", t[:80])

        # ── D 나란히 · 범위 ──
        tp.set_translate_mode("side"); pump(50)
        threads, beats = [], []
        real_tr = tw.translate_page_rows

        def spy_tr(*a, **k):
            threads.append(threading.current_thread() is threading.main_thread())
            return real_tr(*a, **k)
        tw.translate_page_rows = spy_tr
        hb = QTimer(); hb.timeout.connect(lambda: beats.append(time.monotonic())); hb.start(20)
        pump(100)
        save("d.docx", scope="range", rng="1-3")
        hb.stop()
        tw.translate_page_rows = real_tr
        files = sorted(p.name for p in out.glob("d*.docx"))
        chk(files == ["d_eng.docx", "d_한글.docx"], "D 나란히 — 원문 _eng · 번역 _한글 둘", str(files))
        if len(files) == 2:
            from docx import Document
            paras = [p.text for p in Document(str(out / "d_한글.docx")).paragraphs if p.text.strip()]
            pages_tr = doc_text(out / "d_한글.docx").count("\n")
            chk(paras and sum(1 for x in paras if hangul(x) > 0) >= len(paras) * 0.8,
                "D 번역 파일 — 문단 대부분이 한국어(세 쪽 모두 번역)", str(paras[:3]))
            orig_paras = [p.text for p in Document(str(out / "d_eng.docx")).paragraphs if p.text.strip()]
            chk(len(orig_paras) == len(paras), "D 두 파일의 문단 수가 같다(줄마다 번역)", str((len(orig_paras), len(paras))))
            chk(any("Page 3" in x or "page 3" in x for x in orig_paras) or len(orig_paras) >= 20,
                "D 범위 세 쪽이 들어갔다", str(len(orig_paras)))
        chk(threads and threads[0] is False, "D 번역은 메인이 아닌 스레드에서", str(threads))
        gaps = [b - a for a, b in zip(beats, beats[1:])]
        chk(len(beats) > 5 and max(gaps or [9]) < 1.0, "D 저장하는 동안 메인 정지 < 1초", "maxgap=%.2f" % max(gaps or [0]))

        # ── E 번역 중 취소 ──
        def tr_cancel(per_page, direction, *, progress=None, **k):
            return real_tr(per_page, direction, progress=(lambda i, n, lbl: False), **k)
        tw.translate_page_rows = tr_cancel
        save("e.docx")
        tw.translate_page_rows = real_tr
        files = sorted(p.name for p in out.glob("e*"))
        chk(files == [], "E 번역 중 취소 — 원문 파일도 남지 않는다", str(files))
        chk("취소" in mw.status.currentMessage(), "E 취소를 알린다", mw.status.currentMessage())

        # ── F 꼬리가 이미 있는 이름 ──
        save("f_eng.docx")
        files = sorted(p.name for p in out.glob("f*.docx"))
        chk(files == ["f_eng.docx", "f_한글.docx"], "F 고른 이름의 꼬리는 한 번만", str(files))
    tp.tr_pane.shutdown()
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
