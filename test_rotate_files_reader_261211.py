# -*- coding: utf-8 -*-
"""261211-10(점검 261211-7 K5): 여러 파일 회전 — [아래로] 로 내린 일이 읽는 파일은 건너뛰고, 안내는 끝에 한 번만
(책갈피창·저장 SOT §4.7.31 '여러 파일 — 길').

종전에는 내린 일(폴더 일괄 OCR)이 읽는 파일마다 `_finalize_save` 가 안내 창을 띄워 파일이 많으면 여러 번 떴다.
  A 읽는 파일 둘 + 보통 파일 하나를 [회전 후 저장] — 안내 창은 끝에 하나, 두 이름과 까닭이 함께
  B 읽는 파일은 그대로, 보통 파일만 모든 쪽 /Rotate 90
  C 읽는 파일 옆에 임시 PDF(~….rotate-tmp.pdf)가 남지 않는다
  D 돌리는 사이 읽기 시작한 파일도(원본 놓기 직전 다시 봄) 창 하나에 모인다
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_rotreader261211_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "여러 파일 회전", echo=False)          # 검사 작성 SOT §14.7.2 의 6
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


root = Path(tempfile.mkdtemp(prefix="rotreader261211_"))
try:
    folder = root / "f"; folder.mkdir()
    names = ["r1", "r2", "ok", "s1", "s2", "ok2", "late"]
    for n in names:
        d = fitz.open()
        for i in range(2):
            d.new_page(width=595, height=842).insert_text((72, 300), "%s P%d" % (n, i + 1))
        d.save(str(folder / (n + ".pdf"))); d.close()
    P = {n: folder / (n + ".pdf") for n in names}
    from viewer.app import MainWindow
    from viewer import modal_util, rotate_files_flow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); spin(0.3)
    mw.open_folder(str(folder)); spin(0.6)
    mw._on_bookmark_activated(str(P["ok2"]), 0)
    _fx.wait_main_open(mw); spin(0.3)                                     # §14.7.2 의 28

    def _click(box):                                                      # 확인 창은 [회전 후 저장]
        for b in box.buttons():
            if b.text().replace("&", "") == "회전 후 저장":
                b.click(); return
    modal_util.run_modal = _click
    infos = []
    QMessageBox.information = staticmethod(lambda parent, title, text, *a, **k: infos.append(str(text)))

    # 일괄 OCR 이 [아래로] 로 내려 둔 채 r1·r2 를 읽는 중(실제 길 `_run_merge_job(..., reads=…)` 이 쓰는 표)
    reading = {str(P["r1"]), str(P["r2"])}
    mw._merge_reading = {"k": ("일괄 OCR", lambda: list(reading))}
    done = rotate_files_flow.run(mw, [P["r1"], P["r2"], P["ok"]], 90)
    spin(0.3)
    chk(len(infos) == 1 and "r1.pdf" in infos[0] and "r2.pdf" in infos[0] and "일괄 OCR" in infos[0],
        "A 안내 창은 끝에 하나 — 두 이름과 까닭", str(infos))
    chk(file_rot(P["r1"]) == [0, 0] and file_rot(P["r2"]) == [0, 0] and file_rot(P["ok"]) == [90, 90]
        and len(done) == 1, "B 읽는 파일은 그대로, 보통 파일만 돈다",
        str((file_rot(P["r1"]), file_rot(P["r2"]), file_rot(P["ok"]), done)))
    left = sorted(p.name for p in folder.glob("~*.rotate-tmp.pdf"))
    chk(not left, "C 임시 PDF 가 남지 않는다", str(left))

    # D 거르기 뒤(배경 회전 중) s1·s2 를 읽기 시작 — 원본 놓기 직전 다시 보고 모은다
    infos.clear()
    reading.clear()
    real_job = mw._run_merge_job

    def _job_then_read(job, title, *a, **k):
        r = real_job(job, title, *a, **k)
        reading.update({str(P["s1"]), str(P["s2"])})
        return r
    mw._run_merge_job = _job_then_read
    rotate_files_flow.run(mw, [P["s1"], P["s2"], P["late"]], 90)
    spin(0.3)
    mw._run_merge_job = real_job
    chk(len(infos) == 1 and "s1.pdf" in infos[0] and "s2.pdf" in infos[0]
        and file_rot(P["s1"]) == [0, 0] and file_rot(P["late"]) == [90, 90]
        and not list(folder.glob("~*.rotate-tmp.pdf")),
        "D 돌리는 사이 읽기 시작한 파일도 창 하나에 모인다", str((infos, file_rot(P["s1"]), file_rot(P["late"]))))
    mw._merge_reading = {}
    mw.close(); spin(0.2)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
