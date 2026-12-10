# -*- coding: utf-8 -*-
"""261210-6(영상·음성 SOT §1.10 '음량 상한'·'★ 메인 스레드'·'설정'): 사용자 결정 '음질 한 단계+버퍼 (Recommended)'.

  S 기본 음질 '빠름' = steps 6 — `STEPS['fast']`·`NeuralReader(quality='fast').steps`·mp3 일꾼이 쓰는 값(설정은 이름이라 옮길 것 없음)
  B 실제 `_PcmPlayer` 장치 버퍼 ≥ 500ms
  U 실제 재생 중 메인이 250ms 씩 멈춰도 끊김(데이터가 남았는데 장치가 쉼) 0 — 종전 250ms 버퍼는 9번
수정 전 코드로 S·B·U 실패."""
import os, sys, time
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
import numpy as np
from viewer.study import neural_tts as N

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


# ---- S ----
chk(N.STEPS.get("fast") == 6, "S 기본 음질 '빠름' = steps 6", N.STEPS)
r = N.NeuralReader(None, quality="fast")
chk(r.steps == 6, "S 읽기(NeuralReader) 가 쓰는 값", r.steps)
import inspect
from viewer import workers
src = inspect.getsource(workers)
chk('neural_tts.STEPS.get(self.tts_cfg.get("quality"), neural_tts.STEPS["fast"])' in src, "S mp3 일꾼도 같은 STEPS(이름 → 단계)")

# ---- B·U ----
from PyQt6.QtMultimedia import QMediaDevices, QAudio
if QMediaDevices.defaultAudioOutput().isNull():
    print("SKIP - B·U 소리 장치 없음")
else:
    P = N._make_player_class()
    t = np.arange(int(N.SAMPLE_RATE * 4)) / N.SAMPLE_RATE
    pcm = N.float_to_int16(0.2 * np.sin(2 * np.pi * 330 * t).astype(np.float32))
    p = P(None, N.SAMPLE_RATE)
    p.feed(pcm)
    ms = p._sink.bufferSize() / 2.0 / N.SAMPLE_RATE * 1000
    chk(ms >= 499, "B 장치 버퍼 ≥ 500ms", "%.0f ms" % ms)
    under = [0]
    p._sink.stateChanged.connect(lambda s: under.__setitem__(0, under[0] + (1 if s == QAudio.State.IdleState and p._buf else 0)))
    t0 = time.time(); last = t0
    while p.busy() and time.time() - t0 < 15:
        app.processEvents(); time.sleep(0.005)
        if time.time() - last > 1.0:
            time.sleep(0.25)              # 메인 스레드가 멈춘 것처럼(쪽 그리기 등)
            last = time.time()
    p.stop()
    chk(under[0] == 0, "U 메인 250ms 멈춤에도 끊김 0", under[0])

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
