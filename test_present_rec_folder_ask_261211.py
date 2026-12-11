# -*- coding: utf-8 -*-
"""261211-25(발표 SOT §9): 전체화면을 끝낼 때 녹화 폴더를 열지 묻는다.

사용자 원문: "화면을 녹화했을 경우, 종료시 해당 폴더를 열 것인지 묻는 창을 띄움"

실제 `MainWindow`·실제 ffmpeg 녹화로(가짜 녹화기 없음). 전체화면 닫기와 같은 차례(closeEvent 가 `recordStopRequested` →
`closed`)로 `_on_record_stop` → `_on_presentation_closed` 를 부르고, 묻는 창은 `run_modal` 자리에서 잡는다.
  A 녹화하고 닫으면 마감이 끝난 뒤 한 번 묻는다(파일 이름이 문구에), [폴더 열기] 면 그 파일을 탐색기로(배경 함수)
  B 녹화를 안 했으면 묻지 않는다
  C 녹화 중 멈추고(저장) 그 뒤 닫아도 묻는다 — [닫기] 면 탐색기를 열지 않는다
  D 저장에 실패하면(파일이 생기지 않음) 묻지 않는다 — 실패 알림만
수정 전 코드로 A·C 실패(묻지 않았다)."""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "녹화 폴더 묻기", echo=False)
QCoreApplication.setApplicationName("polypdf_rec_folder_ask_%d" % os.getpid())
import fitz

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin_until(cond, s):
    t = time.time()
    while time.time() - t < s:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


from viewer import recorder
FF = recorder.find_ffmpeg("")
if not FF:
    print("SKIP - ffmpeg 없음(구성요소 설치 뒤 다시)")
    sys.stdout.flush(); os._exit(0)

root = Path(tempfile.mkdtemp(prefix="recask261211_"))
try:
    pdf = root / "강의.pdf"
    d = fitz.open(); d.new_page().insert_text((60, 80), "rec"); d.save(str(pdf)); d.close()

    from viewer import present_controller as PC
    from viewer.app import MainWindow
    mw = MainWindow()
    warns = []
    PC.QMessageBox.warning = staticmethod(lambda *a, **k: warns.append(a[1:3]) or 0)
    asked, revealed = [], []
    click = {"which": "폴더 열기"}

    def fake_modal(box):
        asked.append(box.text())
        for b in box.buttons():
            if b.text() == click["which"]:
                b.click()
        return 0
    PC.run_modal = fake_modal
    PC._reveal_file_bg = lambda p: revealed.append(str(p))

    class _Pres:
        _photo = False
        def __init__(self, p): self._path = p; self._page = 0
        def set_recording_state(self, *a, **k): pass

    mw._prefs["recording_dir"] = ""
    mw._prefs["recording_test_ok"] = True
    mw._prefs["ffmpeg_path"] = FF
    mw._prefs["recording_audio_mode"] = "none"
    mw._folder = root

    def record(sec=1.5):
        mw._on_record_toggle()
        ok = spin_until(lambda: (mw._rec is not None and mw._rec.is_recording()
                                 and getattr(mw, "_rec_starting", None) is None) or warns, 20)
        time.sleep(sec)
        return ok and mw._rec is not None

    def close_present():
        mw._on_record_stop()                  # 발표 창 closeEvent 가 먼저 recordStopRequested
        mw._on_presentation_closed()          # 그다음 closed

    # ---- A ----
    mw._present = _Pres(str(pdf))
    chk(record(), "A 준비 — 녹화 시작", warns)
    out = mw._rec.out_path if mw._rec else ""
    asked.clear(); revealed.clear()
    close_present()
    chk(not asked, "A 마감이 끝나기 전에는 묻지 않음(배경 마감)", asked)
    spin_until(lambda: asked, 25)
    spin_until(lambda: False, 0.5)
    chk(len(asked) == 1 and Path(out).name in asked[0], "A 녹화하고 닫으면 한 번 묻는다(파일 이름)", asked)
    chk(revealed == [str(out)], "A [폴더 열기] 면 그 파일을 탐색기로", revealed)

    # ---- B ----
    mw._present = _Pres(str(pdf))
    asked.clear(); revealed.clear()
    close_present()
    spin_until(lambda: False, 1.0)
    chk(not asked and not revealed, "B 녹화를 안 했으면 묻지 않음", asked)

    # ---- C ----
    mw._present = _Pres(str(pdf))
    chk(record(), "C 준비 — 녹화 시작", warns)
    out = mw._rec.out_path if mw._rec else ""
    asked.clear(); revealed.clear()
    mw._on_record_stop()
    spin_until(lambda: not getattr(mw, "_rec_stop_pending", 0) and Path(out).is_file(), 25)
    spin_until(lambda: False, 0.3)
    chk(not asked, "C 녹화만 멈춘 동안(발표 중)에는 묻지 않음", asked)
    click["which"] = "닫기"
    mw._on_presentation_closed()
    spin_until(lambda: asked, 5)
    chk(len(asked) == 1 and Path(out).name in asked[0], "C 멈춘 뒤 닫아도 묻는다", asked)
    chk(not revealed, "C [닫기] 면 탐색기를 열지 않음", revealed)

    # ---- D ----
    click["which"] = "폴더 열기"
    mw._present = _Pres(str(pdf))
    mw._prefs["recording_audio_mode"] = "mic"
    mw._prefs["recording_mic"] = "PolyPDF 없는 장치 261211"
    warns.clear(); asked.clear(); revealed.clear()
    mw._on_record_toggle()
    spin_until(lambda: mw._rec is None or mw._rec is not getattr(mw, "_rec_starting", None), 30)
    close_present()
    spin_until(lambda: warns or asked, 30)
    spin_until(lambda: False, 0.5)
    chk(not asked and not revealed, "D 저장에 실패하면 묻지 않음", (asked, warns))
    mw._present = None
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7 — Qt 소멸 단계 충돌을 피한다
