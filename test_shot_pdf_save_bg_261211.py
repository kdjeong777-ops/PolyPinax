# -*- coding: utf-8 -*-
"""261211-74(스크린샷 SOT §7, 점검 261211-72 K18): 캡처 PDF 저장 — 배경·`.part` 뒤 바꿔 넣기·열린 파일은 대상으로 받지 않음.

실제 처리기 `MainWindow.action_save_screenshot_pdf` 로(시험 설정 폴더):
P1. 만들기가 메인 스레드가 아닌 곳에서 돈다(종전: 메인에서 바로 — 쪽이 많으면 창이 섰다)
P2. 정상 저장 — 고른 이름에 PDF, `.part` 는 남지 않는다
P3. 쓰다 실패하면 그 자리의 옛 파일이 그대로(종전: 반쯤 쓴 파일로 바뀜), `.part` 도 남지 않는다
P4. 지금 본문에 연 원본을 대상으로 고르면 쓰지 않고 알린다 — 원본 바이트 그대로
P5. 취소하면 `.part` 를 지우고 옛 파일 그대로
"""
import os, sys, time, tempfile, shutil, threading, hashlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)                                  # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog, QDialog
from PyQt6.QtGui import QImage, QColor

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_shot_pdf_bg_%d" % os.getpid())
import modal_guard                                                       # §14.7.2-6
modal_guard.install(echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


root = Path(tempfile.mkdtemp(prefix="polypdf_shot_pdf_bg_"))
mw = None
try:
    folder = root / "f"; folder.mkdir()
    a = folder / "a.pdf"
    d = fitz.open()
    for k in range(3):
        d.new_page().insert_text((40, 80), f"page {k}")
    d.save(str(a)); d.close()
    png = root / "cut.png"
    im = QImage(120, 80, QImage.Format.Format_RGB32); im.fill(QColor(30, 120, 30)); im.save(str(png))

    infos, warns = [], []
    QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.No)
    QMessageBox.information = staticmethod(lambda *a_, **k: infos.append(str(a_[2] if len(a_) > 2 else "")))
    QMessageBox.warning = staticmethod(lambda *a_, **k: warns.append(str(a_[2] if len(a_) > 2 else "")))
    from viewer.widgets import screenshot_pdf_dialog as spd
    spd.ScreenshotPdfDialog.exec = lambda self_: QDialog.DialogCode.Accepted
    from viewer.app import MainWindow
    from viewer import screenshot as ss
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1300, 900); mw.show(); spin(0.3)
    mw.open_folder(str(folder)); spin(0.8)
    mw.add_pdfs([str(a)]); spin(0.5)
    S = mw.shot_strip
    S.add_item(str(png), kind="image", label="a", src_pdf=str(a), src_page=1, prepend=False)
    png2 = root / "cut2.png"
    im.save(str(png2))
    S.add_item(str(png2), kind="image", label="cut", prepend=False)
    target = {"p": None}
    QFileDialog.getSaveFileName = staticmethod(lambda *a_, **k_: (str(target["p"]), "PDF (*.pdf)"))

    # ── P1·P2 정상 저장, 만드는 스레드 ──
    seen = []
    real = ss.export_pdf_from_meta

    def spy(*a_, **k_):
        seen.append(threading.current_thread() is threading.main_thread())
        return real(*a_, **k_)
    ss.export_pdf_from_meta = spy
    out = root / "모음.pdf"
    target["p"] = out
    ok = mw.action_save_screenshot_pdf(); spin(0.5)
    chk(seen and not any(seen), "P1 만들기는 메인 스레드가 아닌 곳에서", str(seen))
    n_pages = fitz.open(str(out)).page_count if out.exists() else -1
    chk(ok and n_pages == 2, "P2 고른 이름에 PDF(카드 2장 = 2쪽)", f"ok={ok} pages={n_pages}")
    chk(not list(root.glob("*.part")), "P2 .part 가 남지 않는다", str(list(root.glob("*.part"))))

    # ── P3 쓰다 실패 → 옛 파일 그대로 ──
    old = root / "옛것.pdf"
    d = fitz.open(); d.new_page().insert_text((40, 80), "old"); d.save(str(old)); d.close()
    h_old = sha(old)

    def broken(meta, out_pdf, **k_):
        Path(out_pdf).write_bytes(b"%PDF-1.7 half written")      # 반쯤 쓰다
        raise RuntimeError("검사 — 쓰다 실패")
    ss.export_pdf_from_meta = broken
    target["p"] = old
    warns.clear()
    ok = mw.action_save_screenshot_pdf(); spin(0.5)
    chk(not ok and old.exists() and sha(old) == h_old, "P3 쓰다 실패하면 그 자리의 옛 파일 그대로",
        f"ok={ok} same={old.exists() and sha(old) == h_old}")
    chk(not list(root.glob("*.part")), "P3 실패해도 .part 가 남지 않는다", str(list(root.glob("*.part"))))
    chk(warns, "P3 실패를 알린다")

    # ── P4 지금 연 원본을 대상으로 ──
    ss.export_pdf_from_meta = real
    open_now = mw.main_view.current_file()
    chk(open_now and Path(open_now) == a, "P4-0 본문에 a.pdf 가 열려 있다", str(open_now))
    h_a = sha(a)
    target["p"] = a
    infos.clear()
    ok = mw.action_save_screenshot_pdf(); spin(0.5)
    chk(not ok and sha(a) == h_a, "P4 연 원본에는 쓰지 않는다(원본 바이트 그대로)", f"ok={ok}")
    chk(any("열려" in m for m in infos), "P4 한 줄 알림", str(infos))

    # ── P5 취소 ──
    def slow(meta, out_pdf, progress=None, **k_):
        Path(out_pdf).write_bytes(b"%PDF partial")
        for i in range(200):
            if progress is not None and progress(i, 200, "") is False:
                raise InterruptedError()
            time.sleep(0.02)
        raise RuntimeError("취소되지 않았다")
    ss.export_pdf_from_meta = slow
    target["p"] = old
    from PyQt6.QtCore import QTimer

    def _cancel():
        th = None
        for w in app.topLevelWidgets():
            if w.isVisible() and hasattr(w, "canceled"):
                try:
                    w.canceled.emit()
                except Exception:
                    pass
    QTimer.singleShot(600, _cancel)
    t0 = time.time()
    ok = mw.action_save_screenshot_pdf(); spin(0.3)
    chk(not ok and sha(old) == h_old and not list(root.glob("*.part")) and time.time() - t0 < 4,
        "P5 취소하면 .part 를 지우고 옛 파일 그대로", f"ok={ok} t={time.time() - t0:.1f}s parts={list(root.glob('*.part'))}")
    ss.export_pdf_from_meta = real
finally:
    try:
        if mw is not None:
            mw.close()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print()
print("ALL PASS" if not fails else f"FAIL {len(fails)}: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)
