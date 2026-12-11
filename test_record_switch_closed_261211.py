# -*- coding: utf-8 -*-
"""261211-34(영상·음성 SOT §2.1 ⑨-1, 전체 SOT 점검 261211-33 K1·K5·K7·K9): 녹화 전환·섞기 임시 WAV·마감 셈.

  A 실제 `stop_rec_bg` — 마감이 끝난 그때 `closed`, 섞기가 끝난 뒤 `done`(차례: closed 가 먼저, 섞는 동안 이미 왔다)
  B 실제 `PresentMixin._on_present_file_changed` — 섞는 중(2초)에도 새 녹화 시작(`_start_rec_after_switch`)이 1초 안에 불린다
  C 실제 `ScreenRecorder._mix_voice` — 소리를 WAV 로 쓰는 동안(`tap.end`) `cancel_mixes()` 가 그 WAV 를 안다(지운다)
  D `stop_rec_bg` 가 예외를 내면 마감 셈(`_rec_stop_pending`)을 되돌린다 — [멈춤]·파일 전환·발표 닫기 세 길
  E 발표를 열 때 지난 발표의 저장 목록·묻기 표시를 비운다(`_pres_rec_reset`, `_open_presentation` 이 창을 만들기 전에 부름)
  F 띠 톱니 메뉴 '선 남김' 툴팁·도움말에 옛 이름 '본화면 적용' 없음
수정 전 코드로 A·B·C·D·E·F 실패."""
import os, sys, time, threading, inspect
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer import recorder, present_controller as pc
from viewer.present_controller import PresentMixin

fails = []
HERE = os.path.dirname(os.path.abspath(__file__))


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def pump(sec, until=None):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.02)
    return until() if until is not None else True


class FakeRec:
    """마감은 곧, 섞기는 2초."""
    def __init__(self):
        self.mixed = threading.Event()
        self.out_path = "x.mp4"

    def is_recording(self):
        return True

    def stop(self, mix=True):
        if mix:
            time.sleep(2.0); self.mixed.set()
        return (True, "x.mp4")

    def mix_voice_now(self, saved):
        time.sleep(2.0); self.mixed.set()


# ---- A 실제 stop_rec_bg: closed 먼저, done 은 섞기 뒤 ----
ev = []
fr = FakeRec()
t0 = time.time()
try:
    pc.stop_rec_bg(fr, done=lambda res: ev.append(("done", time.time() - t0, fr.mixed.is_set())),
                   closed=lambda res: ev.append(("closed", time.time() - t0, fr.mixed.is_set())))
    started = True
except TypeError as e:
    started = False
    ev.append(("err", str(e)))
if started:
    pump(6, lambda: any(e[0] == "done" for e in ev))
names = [e[0] for e in ev]
chk(names[:1] == ["closed"] and ev[0][1] < 1.0 and ev[0][2] is False,
    "A 마감이 끝난 그때 closed(섞기 전·1초 안)", ev)
chk("done" in names and [e for e in ev if e[0] == "done"][0][2] is True, "A done 은 섞기가 끝난 뒤", ev)
recorder.wait_mixes(5)

# ---- B 파일 전환: 새 녹화는 섞기 끝을 기다리지 않는다 ----


class St:
    def __init__(self):
        self.msgs = []

    def showMessage(self, m, *a):
        self.msgs.append(m)

    def clearMessage(self):
        pass


class Pres:
    _photo = False
    _path = "a.pdf"


class Host(PresentMixin):
    def __init__(self):
        self.status = St()
        self._present = Pres()
        self.started_at = None
        self._t0 = time.time()

    def _update_rec_buttons(self, dead=False):
        pass

    def _stop_rec_watch(self):
        pass

    def _start_rec_after_switch(self, path):
        self.started_at = (time.time() - self._t0,)


h = Host()
fr2 = FakeRec()
h._rec = fr2
h._t0 = time.time()
h._on_present_file_changed("b.pdf")
pump(6, lambda: h.started_at is not None and fr2.mixed.is_set())
chk(h.started_at is not None and h.started_at[0] < 1.0,
    "B 파일 전환 — 섞는 중(2초)에도 새 녹화가 1초 안에 시작", (h.started_at, fr2.mixed.is_set()))
pump(3, lambda: getattr(h, "_rec_stop_pending", 0) == 0)
chk(getattr(h, "_rec_stop_pending", 0) == 0, "B 섞기까지 끝나면 마감 셈 0", getattr(h, "_rec_stop_pending", None))
recorder.wait_mixes(5)

# ---- D stop_rec_bg 예외 — 셈 되돌림 ----
orig = pc.stop_rec_bg


def boom(*a, **k):
    raise RuntimeError("boom")


pc.stop_rec_bg = boom
try:
    for label, call in (("[멈춤]", lambda hh: hh._on_record_stop()),
                        ("파일 전환", lambda hh: hh._on_present_file_changed("c.pdf")),
                        ("발표 닫기", lambda hh: hh._on_presentation_closed())):
        hh = Host()
        hh._rec = FakeRec()
        hh._pres_side_cancel = lambda: None
        hh.main_view = None
        try:
            call(hh)
            raised = None
        except Exception as e:
            raised = e
        chk(getattr(hh, "_rec_stop_pending", 0) == 0, "D %s — stop_rec_bg 예외 뒤 마감 셈 0" % label,
            (getattr(hh, "_rec_stop_pending", None), raised))
finally:
    pc.stop_rec_bg = orig

# ---- E 발표를 열 때 비움 ----
he = Host()
he._pres_recs = ["old.mp4"]
he._pres_ask_folder = True
rs = getattr(he, "_pres_rec_reset", None)
if rs is not None:
    rs()
chk(rs is not None and he._pres_recs == [] and he._pres_ask_folder is False, "E _pres_rec_reset 이 저장 목록·묻기 표시를 비운다")
src = open(os.path.join(HERE, "viewer", "app.py"), encoding="utf-8").read()
i0 = src.find("def _open_presentation(")
body = src[i0:src.find("\n    def ", i0 + 10)]
ir, iw = body.find("self._pres_rec_reset()"), body.find("PresentationWindow(")
chk(0 <= ir < iw, "E _open_presentation 이 창을 만들기 전에 _pres_rec_reset", (ir, iw))

# ---- F 옛 이름 ----
from viewer.widgets.presentation import PresentationWindow
ms = inspect.getsource(PresentationWindow._build_settings_menu)
chk('"본화면 적용"' not in ms, "F 톱니 메뉴 '선 남김' 툴팁에 옛 이름 없음")
for fn in ("help_ko.html", "help_en.html"):
    h_src = open(os.path.join(HERE, "resources", "help", fn), encoding="utf-8").read()
    chk("본화면 적용" not in h_src and "Apply to Main View" not in h_src, "F 도움말 %s 에 옛 이름 없음" % fn)

# ---- C 섞기 임시 WAV — 소리를 쓰는 동안에도 앱 종료가 안다 (cancel_mixes 는 되돌릴 수 없어 맨 끝) ----
gate = threading.Event()
seen = {}


class SlowTap:
    def end(self, wav_path=None, start=None, length=None):
        seen["wav"] = wav_path
        if wav_path is not None:
            gate.wait(10)
        return 0.0


rec = recorder.ScreenRecorder.__new__(recorder.ScreenRecorder)
rec._tap = SlowTap()
rec.ffmpeg, rec.out_path, rec.abitrate = "ffmpeg", "x.mp4", "192k"
rec._t_popen, rec._t_q, rec.voice_secs = 0.0, 0.0, 0.0
orig_mi = recorder.media_info
recorder.media_info = lambda ff, p: (5.0, False)
try:
    th = threading.Thread(target=rec._mix_voice, args=(True,), daemon=True)
    th.start()
    pump(3, lambda: "wav" in seen)
    wav = seen.get("wav")
    known = bool(wav) and any(j[2] == wav for j in list(recorder._MIX_JOBS.values()))
    chk(known, "C 소리를 WAV 로 쓰는 동안 그 WAV 가 등록돼 있다", (wav, list(recorder._MIX_JOBS.values())))
    recorder.cancel_mixes()
    chk(bool(wav) and not os.path.exists(wav), "C 앱 종료(cancel_mixes)가 쓰는 중인 임시 WAV 를 지운다", wav)
    gate.set()
    th.join(5)
    chk(not th.is_alive() and not os.path.exists(wav or ""), "C 섞기 스레드가 끝나고 WAV 가 남지 않는다")
finally:
    gate.set()
    recorder.media_info = orig_mi
    if seen.get("wav") and os.path.exists(seen["wav"]):
        try:
            os.remove(seen["wav"])
        except OSError:
            pass

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
