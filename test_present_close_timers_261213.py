# -*- coding: utf-8 -*-
"""261211-80 덧(종합 점검 K40·K41·K44): 발표 창 닫기 타이머·자연 음성 검사 기록 상한·mp3 저장 창 오류 색 토큰.

  A K40 발표 창을 닫으면 자동 넘김·포인터 숨김·읽기 반쪽·띠 자동 숨김 타이머가 모두 멈춘다 —
    닫은 뒤(녹화 폴더 확인 창이 떠 있는 동안처럼 창이 지워지지 않은 채) 간격이 지나도 닫힌 문서로 넘기지 않는다
  B K40 발표시간이 도는 중 닫기 확인에서 '계속' 을 고르면 자동 넘김은 그대로 돈다(멈춤은 취소 분기 뒤)
  C K41 `neural_tts.Synth.calls` 는 배경 스레드에서 1000번 불러도 `CALLS_MAX` 개까지만(최근 것)
  D K44 mp3 저장 창 오류 글자는 테마 토큰 `theme.error_color()` — 밝게·다크 두 값, 소스에 하드코딩 색 없음
수정 전 코드로 실패한다(타이머가 돈다·기록이 1000개·`theme.ERROR_RED` 없음)."""
import os, sys, tempfile, time, shutil, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_close_timers_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "닫기 타이머 261213", watch_ms=0, echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def spin(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_close_timers_"))
try:
    from viewer.widgets import presentation as pres_mod
    from viewer.widgets.presentation import PresentationWindow
    doc = fitz.open()
    for i in range(4):
        doc.new_page(width=842, height=595).insert_text((60, 100), "page %d" % (i + 1), fontsize=30)
    pdf = tmp / "발표.pdf"
    doc.save(str(pdf)); doc.close()

    def timers(pw):
        names = ("_auto_timer", "_ptr_timer", "_read_half_timer", "_autohide_timer")
        return {n: getattr(pw, n).isActive() for n in names if getattr(pw, n, None) is not None}

    # ── A ──
    pw = PresentationWindow(str(pdf), 0, None, auto_s=1)
    pw.resize(1280, 720); pw.show_presentation(); spin(0.2)
    pw._ptr_timer.start()
    pw._autohide_timer.start()
    pw._read_half_later(5)
    before = timers(pw)
    chk(all(before.values()) and len(before) == 4, "A 닫기 전 네 타이머가 돈다", str(before))
    seen_at_rec = {}
    pw.recordStopRequested.connect(lambda: seen_at_rec.update(timers(pw)))
    pw.close()
    chk(seen_at_rec and not any(seen_at_rec.values()), "A 녹화 마감(폴더 확인 창) 전에 이미 모두 멈춤", str(seen_at_rec))
    after = timers(pw)
    chk(not any(after.values()), "A 닫은 뒤 네 타이머 모두 멈춤", str(after))
    pg = pw._page
    spin(1.4)
    chk(pw._page == pg, "A 간격이 지나도 닫힌 문서로 넘기지 않는다", str((pg, pw._page)))
    pw.deleteLater(); spin(0.1)

    # ── B ──
    pw = PresentationWindow(str(pdf), 0, None, auto_s=1)
    pw.resize(1280, 720); pw.show_presentation(); spin(0.2)
    pw._timer_ctl.state = pw._timer_ctl.RUNNING
    _orig_modal = pres_mod.run_modal

    def _keep(box):
        for b in box.buttons():
            if box.buttonRole(b) == QMessageBox.ButtonRole.RejectRole:
                b.click()
    pres_mod.run_modal = _keep
    try:
        pw.close()
    finally:
        pres_mod.run_modal = _orig_modal
    chk(pw.isVisible() and pw._auto_timer.isActive(), "B '계속' 이면 창이 남고 자동 넘김도 돈다",
        str((pw.isVisible(), pw._auto_timer.isActive())))
    pw._timer_force_close = True
    pw.close(); spin(0.1)
    chk(not pw._auto_timer.isActive(), "B 그 뒤 닫으면 멈춤")
    pw.deleteLater(); spin(0.1)

    # ── C ──
    from viewer.study import neural_tts as nt
    s = nt.Synth(tmp)

    def _bg():
        for _ in range(1000):
            s._guard("x")
    th = threading.Thread(target=_bg); th.start(); th.join()
    cap = getattr(nt, "CALLS_MAX", None)
    chk(cap is not None and len(nt.Synth.calls) <= cap, "C Synth.calls 는 CALLS_MAX 개까지", str((cap, len(nt.Synth.calls))))
    chk(len(nt.Synth.calls) > 0 and list(nt.Synth.calls)[-1] == ("x", False), "C 최근 기록은 남는다(검사가 읽는 꼴 그대로)")

    # ── D ──
    from viewer import theme
    from viewer.widgets.mp3_save_dialog import Mp3SaveDialog
    chk(getattr(theme, "ERROR_RED", None) == "#c0392b" and getattr(theme, "ERROR_RED_ON_DARK", None) == "#e05545",
        "D theme.ERROR_RED·ERROR_RED_ON_DARK 토큰")
    got = {}
    for dark in (False, True):
        theme.set_dark(dark)
        d = Mp3SaveDialog(None, page_count=3)
        got[dark] = d.lbl_err.styleSheet()
        d.deleteLater()
    theme.set_dark(False)
    chk("#c0392b" in got[False] and "#e05545" in got[True], "D mp3 저장 창 오류 글자 — 밝게·다크 토큰 값", str(got))
    src = Path(sys.modules["viewer.widgets.mp3_save_dialog"].__file__).read_text(encoding="utf-8")
    chk("#c0392b" not in src.lower(), "D mp3_save_dialog.py 에 하드코딩 빨강 없음")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m_ in fails:
    print(" -", m_)
sys.stdout.flush()
os._exit(1 if fails else 0)
