# -*- coding: utf-8 -*-
"""261211-196: 전체 화면이 떠 있는데 다시 전체 화면 — 위에 하나 더 올리지 않고 대신한다(발표 SOT §6.12). 실제 MainWindow(오프스크린).

  A 다른 PDF 를 열고 다시 → 같은 창이 그 문서·쪽으로, 전체 화면은 하나 · 발표 시간이 꺼지지 않는다
  B 같은 문서의 다른 쪽에서 다시 → 같은 창이 그 쪽으로
  C 타이틀·검은 화면이 덮고 있으면 걷고 문서를 보인다
  D PDF → 사진 슬라이드쇼 → PDF — 앞 창은 닫히고 새 창 하나, 본 창의 문서는 그대로, 앞 창의 모니터에, 녹화는 새 창에서 이어서
  E 지금 창이 아닌 창이 늦게 닫혀도 지금 창의 상태·녹화를 건드리지 않는다
  F 발표 시간이 도는 중 [계속] 을 고르면 앞 창이 남는다
수정 전 코드로 A~E 실패(창이 둘)."""
import os, sys, time, shutil, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
from PyQt6.QtWidgets import QApplication
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_again_%d" % os.getpid())
import test_fixtures as TF
import modal_guard
modal_guard.install(label=lambda: "전체 화면 대체 261219", echo=False)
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
        time.sleep(0.01)
    return cond is None



tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_again_"))
try:
    import pymupdf
    from PIL import Image
    A, B, P = tmp / "가.pdf", tmp / "나.pdf", tmp / "다.png"
    for p in (A, B):
        d = pymupdf.open()
        for i in range(4):
            d.new_page().insert_text((72, 72), "p%d" % i)
        d.save(str(p)); d.close()
    Image.new("RGB", (640, 400), (90, 90, 90)).save(P)
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._prefs["open_edit_mode"] = False
    mw.resize(1300, 800); mw.show(); pump(timeout=0.8)
    mw.open_folder(tmp)

    def show(p, pg):
        mw._on_bookmark_activated(str(p), pg); TF.wait_main_open(mw); pump(timeout=0.2)

    def full():
        return [w for w in app.topLevelWidgets() if w.isVisible() and w.isFullScreen()]

    def f5():
        mw.act_present.trigger(); pump(lambda: mw.__dict__.get("_present") is not None, 5); pump(timeout=0.4)
        return mw.__dict__.get("_present")

    show(A, 1); w1 = f5()
    chk(w1 is not None and full() == [w1], "준비 — 전체 화면 하나")
    # ── A ──
    w1._timer_ctl.arm_standby(); w1._timer_ctl.start_running()
    on = w1._timer_ctl.state != w1._timer_ctl.OFF
    show(B, 2); w2 = f5()
    chk(full() == [w2] and Path(w2._path) == B and w2._page == 2, "A 다른 PDF — 전체 화면 하나가 그 문서·쪽으로", str((full(), w2._path, w2._page)))
    chk(w2 is w1, "A 같은 창(모니터·모드·시계 유지)")
    chk(not on or w2._timer_ctl.state != w2._timer_ctl.OFF, "A 발표 시간이 꺼지지 않는다")
    w2._timer_ctl.off()
    # ── B ──
    mw.main_view.go_to_page(3); pump(timeout=0.2); w3 = f5()
    chk(full() == [w3] and w3._page == 3, "B 같은 문서의 지금 쪽으로", str(w3._page))
    # ── C ──
    w3._covers.show_black(); pump(timeout=0.2)
    w4 = f5()
    chk(full() == [w4] and w4._covers.cover is None, "C 검은 화면을 걷고 문서를 보인다")

    # ── D ──
    class Rec:
        out_path = "x.mp4"
        def __init__(self): self.stopped = False
        def is_recording(self): return not self.stopped
        def is_paused(self): return False
        def stop(self, mix=True): self.stopped = True; return (True, "x.mp4")
        def mix_voice_now(self, saved): pass
    started = []
    mw._start_rec_after_switch = lambda p: started.append((str(p), mw.__dict__.get("_present")))
    old = mw._present
    rec = mw._rec = Rec()
    scr = object()
    mw._set_photo_mode(True); pump(timeout=0.3)
    mw._photo_open_file(str(P)); pump(lambda: str(mw.main_view.current_file() or "") == str(P), 5)
    asked = []
    mw._maybe_ask_rec_folder = lambda: asked.append(mw.__dict__.get("_pres_ask_folder"))
    mw._open_presentation(); pump(timeout=0.5)
    w5 = mw._present
    chk(full() == [w5] and w5 is not old and w5._photo and Path(w5._path) == P, "D PDF → 사진 — 앞 창은 닫히고 새 창 하나", str(full()))
    chk(str(mw.main_view.current_file()) == str(P), "D 본 창의 문서는 그대로", str(mw.main_view.current_file()))
    pump(lambda: bool(started), 5)
    chk(rec.stopped and started == [(str(P), w5)], "D 녹화는 마감하고 새 창에서 잇는다", str(started))
    chk(w5._target_screen is not None, "D 앞 창이 있던 모니터에")
    chk(not any(asked), "D 바꾸는 중에는 '폴더를 열까요?' 를 묻지 않는다", str(asked))
    mw._set_photo_mode(False); pump(timeout=0.3); show(A, 0)
    mw._open_presentation(); pump(timeout=0.4)
    w6 = mw._present
    chk(full() == [w6] and not w6._photo and Path(w6._path) == A, "D 사진 → PDF", str(full()))

    # ── E ──
    from viewer.widgets.presentation import PresentationWindow
    r2 = mw._rec = Rec()
    stray = PresentationWindow(str(B), 0, mw)
    try:
        mw._on_presentation_closed(stray)
    except TypeError:
        mw._on_presentation_closed()
    pump(timeout=0.2)
    chk(mw.__dict__.get("_present") is w6 and not r2.stopped and mw._rec is r2, "E 늦게 닫힌 옛 창이 지금 창을 건드리지 않는다")
    mw._rec = None

    # ── F ──
    if hasattr(mw, "_present_replace"):
        w6.close = lambda: False                                # [계속] 을 고르면 QWidget.close 는 False
        mw._set_photo_mode(True); pump(timeout=0.3)
        mw._photo_open_file(str(P)); pump(lambda: str(mw.main_view.current_file() or "") == str(P), 5)
        mw._open_presentation(); pump(timeout=0.3)
        chk(mw._present is w6 and full() == [w6], "F [계속] 이면 앞 창이 남고 새 창은 없다", str(full()))
        del w6.close
    else:
        chk(False, "F 대신하는 길이 없다")
except Exception:
    import traceback
    traceback.print_exc(); fails.append("예외")
finally:
    try:
        if mw.__dict__.get("_present") is not None:
            mw._present._timer_force_close = True
            mw._present.close()
        mw._skip_save_on_close = True
        mw.close(); pump(timeout=0.3)
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
