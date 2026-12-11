# -*- coding: utf-8 -*-
"""261201-16(응답성 SOT §4.4 녹화 줄·§6 '메인에서 다른 프로세스를 기다리기', 영상·음성 SOT §2.1):
녹화 시작·멈춤·발표 창 닫기·앱 종료·녹화 테스트·오디오 장치 새로고침이 메인에서 ffmpeg 를 기다리지 않는다.

느린 가짜(멈춤·시작 각 1.2초, ffmpeg 실행 1.2초)로 **실제 경로**(메서드·단추 click·창 close)를 부르고
부른 자리가 곧바로 돌아오는지 잰다 — 수정 전 코드는 그 시간만큼 메인이 섰다(A·B·C·D·E 실패).
F 는 진짜 ffmpeg 로 앱 종료 길의 마감 보장(종료 전에 moov 까지 씀)·시작 중 멈춤이 프로세스를 남기지 않음.
"""
import os, sys, time, tempfile, subprocess, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtWidgets import QApplication, QPushButton

fails = []
def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra)
    if not c:
        fails.append(m)

app = QApplication.instance() or QApplication(sys.argv)
import modal_guard
modal_guard.install(label=lambda: "녹화 배경", echo=False)       # 검사 작성 SOT §14.7.2 의 6
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_rec_bg_%d" % os.getpid())
from viewer.app import MainWindow
from viewer import recorder
from viewer.i18n import tr
mw = MainWindow()

SLOW = 1.2          # 가짜 ffmpeg 대기
FAST = 0.3          # 메인이 이보다 오래 서면 실패


def pump(cond, limit=8.0):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < limit:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


class FakeRec:
    def __init__(self, name="fake.mp4", start_wait=0.0, stop_wait=SLOW):
        self.out_path = str(Path(tempfile.gettempdir()) / name)
        self._on = False
        self.stopped = threading.Event()
        self.start_wait, self.stop_wait = start_wait, stop_wait
    def is_recording(self): return self._on
    def is_paused(self): return False
    def start(self):
        time.sleep(self.start_wait); self._on = True; return True, "ok"
    def stop(self, mix=True):          # 261211-8: 실제 녹화기처럼 mix 인자(섞기는 mix_voice_now 로 따로)
        time.sleep(self.stop_wait); self._on = False; self.stopped.set()
        return True, self.out_path        # 261210-5: 실제 녹화기처럼 (저장됨, 경로)


class _PresStub:
    def set_recording_state(self, *a, **k): pass


def timed(fn):
    t = time.perf_counter(); fn(); return time.perf_counter() - t


# ── A. [녹화 멈춤] ─────────────────────────────────────────────
r = FakeRec(); r._on = True
mw._rec = r
dt = timed(mw._on_record_stop)
chk(dt < FAST, "A 녹화 멈춤 — 메인이 ffmpeg 마감을 기다리지 않음", "%.2fs" % dt)
chk(mw._rec is None, "A 멈춤 누르면 곧바로 녹화 아님(버튼 상태)")
chk(pump(r.stopped.is_set), "A 배경에서 멈춤 끝남")
pump(lambda: "fake.mp4" in mw.status.currentMessage(), 2)
chk("fake.mp4" in mw.status.currentMessage(), "A 끝나면 '녹화 저장' 알림", mw.status.currentMessage())

# ── B. 발표 창 닫기 ────────────────────────────────────────────
r = FakeRec(); r._on = True
mw._rec = r
mw._present = None
dt = timed(mw._on_presentation_closed)
chk(dt < FAST, "B 발표 창 닫기 — 메인이 기다리지 않음", "%.2fs" % dt)
chk(mw._rec is None and pump(r.stopped.is_set), "B 배경에서 멈춤 끝남")

# ── D. [녹화] 시작(장치 이름 풀기 = ffmpeg 장치 목록) ───────────────
mw._prefs["recording_test_ok"] = True
mw._present = _PresStub()
r = FakeRec("start.mp4", start_wait=SLOW, stop_wait=0.0)
mw._make_recorder = lambda out: (r, "ffmpeg")
dt = timed(mw._on_record_toggle)
chk(dt < FAST, "D 녹화 시작 — 메인이 장치 목록·ffmpeg 띄우기를 기다리지 않음", "%.2fs" % dt)
chk(pump(r.is_recording), "D 배경에서 시작 끝남")
pump(lambda: getattr(getattr(mw, "_rec_watch", None), "isActive", lambda: False)(), 2)
chk(getattr(mw, "_rec_watch", None) is not None and mw._rec_watch.isActive(), "D 시작 뒤 중단 감시 켜짐")
# 시작 중에 [멈춤] — 늦게 끝난 시작이 녹화를 남기지 않는다
r2 = FakeRec("start2.mp4", start_wait=SLOW, stop_wait=0.0)
mw._rec = None
mw._make_recorder = lambda out: (r2, "ffmpeg")
mw._on_record_toggle()
mw._on_record_stop()
pump(lambda: False, SLOW + 0.6)
chk(mw._rec is None, "D 시작 중 멈춤 — 끝난 뒤에도 녹화 아님")
mw._present = None
mw._stop_rec_watch()

# ── E. 설정 '발표 녹화' — [녹화 테스트]·[오디오 장치 새로고침] ─────────
from viewer.widgets import settings_dialog as sd
boxes = []
class _Box:
    @staticmethod
    def information(*a, **k): boxes.append(("info", a[2] if len(a) > 2 else ""))
    @staticmethod
    def warning(*a, **k): boxes.append(("warn", a[2] if len(a) > 2 else ""))
sd.QMessageBox = _Box

DEV_TXT = ('[dshow @ 0] "Microphone (Fake)" (audio)\n'
           '[dshow @ 0]   Alternative name "@device_cm_fake_mic"\n'
           '[dshow @ 0] "Stereo Mix (Fake)" (audio)\n'
           '[dshow @ 0]   Alternative name "@device_cm_fake_mix"\n')
_real_run = subprocess.run
runs = []
def fake_run(cmd, *a, **k):
    runs.append(threading.current_thread() is threading.main_thread())
    time.sleep(SLOW)
    class P: returncode = 0; stdout = b""; stderr = b""
    if "-list_devices" in cmd:
        P.stderr = DEV_TXT.encode()
    elif "-t" in cmd:
        Path(cmd[-1]).write_bytes(b"\0" * 4096)
    else:
        P.stderr = b"Stream #0:1: Audio: aac"
    return P
subprocess.run = fake_run
_real_find = recorder.find_ffmpeg
recorder.find_ffmpeg = lambda configured="": "C:/fake/ffmpeg.exe"

mw._prefs["recording_test_ok"] = False
panel = sd.RecordingPanel(dict(mw._prefs, recording_audio_mode="none"), host=mw)
panel.show()
def btn(text):
    for b in panel.findChildren(QPushButton):
        if b.text() == text:
            return b
b_test, b_dev = btn(tr("녹화 테스트 (3초)")), btn(tr("오디오 장치 새로고침"))
chk(b_test is not None and b_dev is not None, "E 단추 둘 찾음")
dt = timed(b_test.click)
chk(dt < FAST, "E [녹화 테스트] — 메인이 3초 녹화를 기다리지 않음", "%.2fs" % dt)
chk(not b_test.isEnabled(), "E 테스트 중엔 단추를 끈다(두 번 누름 막기)")
chk(pump(lambda: bool(boxes)), "E 끝나면 결과 알림", str(boxes))
chk(mw._prefs.get("recording_test_ok") is True, "E 합격 결과 기록")
chk(b_test.isEnabled(), "E 끝나면 단추 다시 켬")
dt = timed(b_dev.click)
chk(dt < FAST, "E [오디오 장치 새로고침] — 메인이 장치 목록을 기다리지 않음", "%.2fs" % dt)
chk(pump(lambda: panel.cmb_mic.count() >= 3), "E 장치 목록이 콤보에 붙음", str(panel.cmb_mic.count()))
chk(runs and not any(runs), "E ffmpeg 실행은 모두 메인 밖", str(runs))
# 테스트 중 창이 닫혀도 안전
boxes.clear(); mw._prefs["recording_test_ok"] = False
btn(tr("녹화 테스트 (3초)")).click()
panel.close(); panel.deleteLater()
pump(lambda: mw._prefs.get("recording_test_ok") is True, 3 * SLOW + 2)
pump(lambda: False, 0.3)
chk(mw._prefs.get("recording_test_ok") is True and not boxes, "E 창을 닫아도 결과는 기록·알림은 버림, 죽지 않음", str(boxes))
subprocess.run = _real_run
recorder.find_ffmpeg = _real_find

# ── C. 앱 종료(창 닫기) — 기다리지 않되 마감은 프로세스가 끝나기 전에 ────────
r = FakeRec("close.mp4", stop_wait=2.0); r._on = True
mw._rec = r
dt = timed(mw.close)
chk(dt < 1.0, "C 앱 종료 — closeEvent 가 녹화 마감을 기다리지 않음", "%.2fs" % dt)
wait = getattr(recorder, "wait_stops", None)
chk(wait is not None and wait(10.0) and r.stopped.is_set(),
    "C main.py 가 os._exit 전에 기다릴 멈춤(wait_stops)이 끝까지 감")
src = Path("main.py").read_text(encoding="utf-8")
i_wait, i_exit = src.find("wait_stops("), src.rfind("os._exit(code)")
chk(0 < i_wait < i_exit, "C main.py — 끝내기 전에 녹화 마감을 기다림")

# ── F. 진짜 ffmpeg — 종료 길 마감 보장·시작 중 멈춤 ─────────────────
ff = recorder.find_ffmpeg("")
if not ff:
    print("SKIP - F ffmpeg 없음")
else:
    out = Path(tempfile.mkdtemp(prefix="polypdf_recbg_")) / "real.mp4"
    rec = recorder.ScreenRecorder(ff, out, audio_mode="none")
    ok, msg = rec.start()
    chk(ok, "F 진짜 녹화 시작", msg)
    time.sleep(2.0)
    from viewer import present_controller as pc
    pc.stop_rec_bg(rec)                       # 앱 종료 길과 같은 함수(기다리지 않고 돌아온다)
    chk(recorder.wait_stops(20.0), "F wait_stops — 마감 끝까지 기다림")
    p = _real_run([ff, "-hide_banner", "-i", str(out)], capture_output=True,
                  creationflags=recorder.CREATE_NO_WINDOW)
    err = (p.stderr or b"").decode("utf-8", "replace")
    chk(out.exists() and "moov atom not found" not in err and "Duration: 00:00:0" in err,
        "F 녹화 파일이 정상 마감(moov 있음)", err[-200:] if "Duration" not in err else "")
    # 시작보다 멈춤이 먼저 와도(종료 중 시작이 끝남) ffmpeg 가 남지 않는다
    rec2 = recorder.ScreenRecorder(ff, out.with_name("never.mp4"), audio_mode="none")
    rec2.stop()
    ok2, _m = rec2.start()
    chk(not ok2 and not rec2.is_recording(), "F 멈춘 녹화기는 다시 시작하지 않음(고아 ffmpeg 없음)")

print()
print("ALL PASS" if not fails else f"{len(fails)} FAIL: {fails}")
sys.stdout.flush()
os._exit(0 if not fails else 1)
