# -*- coding: utf-8 -*-
"""261211-8(영상·음성 SOT §2.1 ⑨, 전체 SOT 점검 261211-7 K1·K2): 읽기 소리 섞기는 녹화 마감과 따로.

  A 실제 멈춤 일꾼 `present_controller._stop_job` — 섞는 동안에도 마감 셈(`wait_stops`)은 비어 새 녹화가 기다리지 않는다,
    앱 종료가 기다릴 섞기 셈(`wait_mixes`)은 있다, 섞기가 끝나면 비어 있다
  B 실제 `recorder.mix_voice`(동봉 ffmpeg, 긴 소리) 가 도는 중 `cancel_mixes()` — 곧 돌아오고, 섞는 ffmpeg 이 남지 않고,
    `*.mix.mp4`·임시 WAV 가 지워지고, 원본 mp4 는 그대로
  C 자연 음성이 실패해 SAPI 로 물러서면(`ReadAloud._fallback_to_sapi`) 녹화 중이면 '녹화에 안 들어감' 알림
  D `main.py` 종료 길이 섞기를 기다리고 정리한다(wait_mixes·cancel_mixes)
수정 전 코드로 A·B·C·D 실패(stop 이 섞기까지 하고, 취소·정리 길이 없고, 물러섬은 알리지 않음)."""
import os, sys, time, subprocess, tempfile, shutil, threading, wave, hashlib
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
from viewer import recorder, present_controller

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


tmp = tempfile.mkdtemp(prefix="polypdf_mixbg_")
try:
    # ---- A 멈춤 일꾼: 마감 뒤 섞기는 따로 ----
    class FakeRec:
        def __init__(self):
            self.mixed = threading.Event()

        def stop(self, mix=True):
            if mix:                       # 종전 길 — 섞기까지 한다
                time.sleep(1.5); self.mixed.set()
            return (True, "x.mp4")

        def mix_voice_now(self, saved):
            time.sleep(1.5); self.mixed.set()

    fr = FakeRec()
    recorder.begin_stop()
    th = threading.Thread(target=present_controller._stop_job, args=(fr,)); th.start()
    time.sleep(0.4)
    free = recorder.wait_stops(0.2)
    wm = getattr(recorder, "wait_mixes", None)
    busy = wm is not None and not wm(0.05)
    chk(free and not fr.mixed.is_set(), "A 섞는 동안 마감 셈은 비었다(새 녹화가 기다리지 않음)", (free, fr.mixed.is_set()))
    chk(busy, "A 앱 종료가 기다릴 섞기 셈은 있다")
    th.join(5)
    chk(fr.mixed.is_set() and wm is not None and wm(0.5), "A 섞기가 끝나면 섞기 셈도 빈다")

    # ---- B 섞는 중 취소 — 원본 mp4 그대로, 남는 파일·프로세스 없음 ----
    ff = recorder.find_ffmpeg("")
    if not recorder.real_ffmpeg(ff):
        chk(False, "B 동봉 ffmpeg 없음", ff)
    else:
        mp4 = os.path.join(tmp, "rec.mp4")
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=16x16:r=1:d=3600",
                        "-c:v", "libx264", "-preset", "ultrafast", mp4], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        wav = os.path.join(tmp, "voice.wav")
        with wave.open(wav, "wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000)
            f.writeframes(os.urandom(16000 * 2 * 3600) )
        h0 = hashlib.md5(open(mp4, "rb").read()).hexdigest()
        res = {}
        mt = threading.Thread(target=lambda: res.setdefault("ok", recorder.mix_voice(ff, mp4, wav, False))); mt.start()
        time.sleep(1.5)
        running = mt.is_alive()
        cm = getattr(recorder, "cancel_mixes", None)
        t0 = time.time()
        if cm is not None:
            cm()
        mt.join(10 if cm is not None else 0.1)
        took = time.time() - t0
        chk(running, "B 섞기가 도는 중에 취소(검사 전제 — 섞기가 1.5초 넘게 걸림)")
        chk(cm is not None and not mt.is_alive() and took < 5 and res.get("ok") is False, "B 취소하면 곧 돌아온다", (took, res))
        time.sleep(0.5)
        chk(not os.path.exists(mp4 + ".mix.mp4"), "B *.mix.mp4 가 남지 않는다")
        chk(not os.path.exists(wav), "B 임시 WAV 가 지워진다")
        chk(os.path.isfile(mp4) and hashlib.md5(open(mp4, "rb").read()).hexdigest() == h0, "B 원본 mp4 그대로")
        mt.join(700)                      # 수정 전 코드 — 끝까지 기다려 정리

    # ---- C SAPI 물러섬 알림 ----
    from viewer import voice_tap
    from viewer.widgets.read_aloud import ReadAloud
    msgs = []

    class St:
        def showMessage(self, m, *a):
            msgs.append(m)

    class Sapi:
        def set_rate(self, r):
            pass

    class MW:
        status = St()
        _present = None

        def _study_get_tts(self):
            return Sapi()
    ra = ReadAloud.__new__(ReadAloud)
    ra.mw = MW(); ra._active = True; ra.rate = 0

    class Neural:
        def warm_up(self):
            pass
    ra._eng = Neural()
    tap = voice_tap.begin()
    ra._fallback_to_sapi()
    tap.end(None)
    chk(any("녹화" in m for m in msgs), "C 녹화 중 SAPI 로 물러서면 '녹화에 안 들어감' 알림", msgs)

    # ---- D 종료 길 ----
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"), encoding="utf-8").read()
    chk("wait_mixes(" in src and "cancel_mixes()" in src, "D main.py 종료가 섞기를 기다리고 정리한다")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
