# -*- coding: utf-8 -*-
"""261204-3: OCR 엔진·수식 자식 점검 (단어학습 SOT §14.26·§14.B, 텍스트 창 SOT §5.5, 릴리스 SOT U2).

  A  수식 자식을 기다리는 동안(`math_ocr.read`) [중단] 을 0.5초마다 묻고, 취소면 자식을 끝내고 None — 종전 180초 통째 기다림
  B  수식 자식 스레드 `math_threads()` = `MATH_THREADS`(4) — 코어 수와 상관없이(사용자 결정 '스레드 4로 되돌려', 4분의 1 규칙은 약 23% 느렸다)
  C  여러 파일 OCR 일괄의 [중단] — 진행 알림이 '그만' 을 돌려주면 멈춘다(종전에는 버려 끝까지 돌았다)
  D  업데이트 도우미가 창 없는 자식(`--index-server`·`--convert-server`·`--math-server`)을 '다른 창' 으로 세지 않는다
  E  수식 모델을 다시 설치할 때 살아 있는 자식을 먼저 끝낸다(폴더 바꿔 끼우기 전에)
**수정 전 코드로 A·C·D·E 실패**(B 는 되돌린 값을 지킨다). 모델·Tesseract 없이 — 자식 연결·파일 하나의 일은 가짜.
"""
import os, re, shutil, sys, tempfile, time, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QThread
QStandardPaths.setTestModeEnabled(True)
import test_fixtures
test_fixtures.app_name("ocr_cancel_261204")
from PyQt6.QtWidgets import QApplication, QMainWindow, QStatusBar

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


from PIL import Image
from viewer import math_ocr

TMP = Path(tempfile.mkdtemp(prefix="t_ocrcancel_"))
try:
    # ── A. 수식 자식 기다림 중 취소 ──
    class FakeConn:
        def send(self, x):
            pass

        def poll(self, t):
            time.sleep(min(float(t), 3.0))           # 수식 많은 쪽 — 답이 늦다
            return False

        def recv(self):
            return ("ok", [])

    retired = []
    real_avail, real_retire = math_ocr.available, math_ocr._retire
    math_ocr.available = lambda: True

    def fake_retire():
        retired.append(1)
        math_ocr._state.update(conn=None, proc=None)
    math_ocr._retire = fake_retire
    try:
        math_ocr._state.update(conn=FakeConn(), bad=False)
        img = Image.new("L", (20, 20), 255)
        t0 = time.monotonic()
        got = "x"
        try:
            with math_ocr.cancel_check(lambda: True):
                got = math_ocr.read(img)
        except AttributeError as e:                  # 수정 전 코드 — cancel_check 가 없다
            got = repr(e)
        dt = time.monotonic() - t0
        chk(got is None and dt < 1.5 and retired, "A 취소면 0.5초 안팎에 자식을 끝내고 None", "%r %.2fs retired=%d" % (got, dt, len(retired)))
        # 취소를 걸지 않았으면 종전대로 답을 기다린다(시간 상한까지)
        real_to = math_ocr.CALL_TIMEOUT_S
        math_ocr.CALL_TIMEOUT_S = 1.2
        retired.clear()
        math_ocr._state.update(conn=FakeConn(), bad=False)
        t0 = time.monotonic()
        got = math_ocr.read(img)
        dt = time.monotonic() - t0
        math_ocr.CALL_TIMEOUT_S = real_to
        chk(got is None and dt >= 1.0 and retired, "A 취소가 없으면 시간 상한까지 기다린다", "%.2fs" % dt)
    finally:
        math_ocr.available, math_ocr._retire = real_avail, real_retire
        math_ocr._state.update(conn=None, proc=None, bad=False)

    # ── B. math_threads ──
    real_cpu = os.cpu_count
    try:
        vals = []
        for n in (4, 8, 32, 1):
            os.cpu_count = lambda n=n: n
            vals.append(math_ocr.math_threads() if hasattr(math_ocr, "math_threads") else None)
    finally:
        os.cpu_count = real_cpu
    chk(math_ocr.MATH_THREADS == 4 and vals == [4, 4, 4, 4], "B 수식 스레드는 4 고정(코어 수와 상관없이)", str(vals))

    # ── C. 여러 파일 일괄 [중단] ──
    from viewer import ocr_batch
    from viewer.app import MainWindow
    from viewer.ocr_batch_controller import OcrBatchMixin

    files = []
    for k in range(3):
        f = TMP / ("f%d.pdf" % k)
        f.write_bytes(b"%PDF-1.4\n")
        files.append(str(f))
    started = []
    placed = {}

    def fake_run_file(src, *, lang, drop_watermark, tick, cancelled, db_path=None, math=False):
        started.append(Path(src).name)
        for p in range(5):
            tick(p, 5, "x")
            if Path(src).name == "f0.pdf" and p == 1:
                QThread.currentThread().cancel()     # 진행 창 [중단] 과 같은 길(_MergeThread.cancel)
            if cancelled():
                raise ocr_batch.Stopped()
            time.sleep(0.01)
        return {"status": "skip", "why": "", "ocr": 0}

    class FakeWin(QMainWindow, OcrBatchMixin):
        _run_merge_job = MainWindow._run_merge_job

        def __init__(self):
            super().__init__()
            self.status = QStatusBar(self)
            self._prefs = {}

        def _ocr_batch_dialog(self, files=(), folder=None):
            return {"lang": "kor+eng", "watermark": False, "math": False}

        def _ocr_batch_place(self, results, cancelled, n_files):
            placed.update(results=results, cancelled=cancelled)
            return False

    real_run = ocr_batch.run_file
    ocr_batch.run_file = fake_run_file
    try:
        mw = FakeWin()
        mw.show()
        app.processEvents()
        mw.action_ocr_batch(files)
        mw.close()
    finally:
        ocr_batch.run_file = real_run
    chk(started == ["f0.pdf"] and placed.get("cancelled") is True,
        "C 여러 파일 일괄은 [중단] 에 멈춘다(다음 파일을 하지 않음)", str((started, placed.get("cancelled"))))

    # ── D. 업데이트 도우미의 자식 판별 ──
    from viewer import updater
    ps = updater._PS_INSTALLER
    body = ps[ps.find("function Get-KiwiHelperIds"):ps.find("function Get-PolyPdfWindows")]
    m = re.search(r"-match '([^']+)'", body)
    pat = m.group(1) if m else None
    lines = {'"C:\\a\\PolyPinax.exe" --math-server k': True, '"C:\\a\\PolyPinax.exe" --index-server k': True,
             '"C:\\a\\PolyPinax.exe" --convert-server k': True, '"C:\\a\\PolyPinax.exe" --kiwi-space-server 12': True,
             '"C:\\a\\PolyPinax.exe"': False, '"C:\\a\\PolyPinax.exe" "D:\\x--y-server.pdf"': False,
             '"C:\\a\\PolyPinax.exe" --bizcard': False}
    ok = bool(pat) and all(bool(re.search(pat, k, re.I)) == v for k, v in lines.items())
    chk(ok, "D 창 없는 --*-server 자식은 모두 도우미(창으로 세지 않는다)", str(pat))

    # ── E. 수식 모델 다시 설치 — 자식 먼저 끝내기 ──
    from viewer import components
    zp = TMP / "m.zip"
    with zipfile.ZipFile(zp, "w") as zf:
        for n in math_ocr.MODEL_FILES + (math_ocr.NOTICE,):
            zf.writestr(n, "x")
    base = TMP / "inst" / "mathocr"
    base.mkdir(parents=True)
    (base / "old.txt").write_text("old", encoding="utf-8")
    seen = []
    real_close = math_ocr.close
    math_ocr.close = lambda: seen.append((base / "old.txt").exists())
    try:
        ok, msg = components._place_math(zp, base)
    finally:
        math_ocr.close = real_close
    chk(ok and seen == [True] and not (base / "old.txt").exists(),
        "E 모델 폴더를 바꿔 끼우기 전에 수식 자식을 끝낸다", str((ok, msg, seen)))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
