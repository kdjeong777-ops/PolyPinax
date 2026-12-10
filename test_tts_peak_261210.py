# -*- coding: utf-8 -*-
"""261210-6(영상·음성 SOT §1.10 '음량 상한'): 자연 음성 합성 결과가 1.0 을 넘어도 잘리지(클리핑) 않는다.

사용자 원문: "자연음성으로 읽을 때 가끔씩 쇳소리 같은 것이 들리는데, 개선할 방안을 검토해"
실측: 음질 빠름(steps 4)에서 190 조각 중 5 조각이 1.0 을 넘어(최대 1.437) 종전 `float_to_int16` 이 ±1 에서 잘랐다.

  A 실제 `float_to_int16` — 최대 1.4 인 조각이 int16 끝값(±32767)에 붙지 않고, 최대 ≤ PEAK_MAX, 모양(비율)은 그대로
  B 넘지 않는 조각은 그대로(음량을 바꾸지 않는다)
  C (모델이 있으면) 실제 합성 — 1.0 을 넘던 영어 문장(목소리 1·steps 4)의 int16 결과가 끝값에 붙지 않는다
수정 전 코드로 A 실패(C 는 합성이 매번 조금씩 달라 넘지 않는 때도 있다 — 실제 길이 끝값에 붙지 않는지만 본다)."""
import os, sys, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from viewer.study import neural_tts as N

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


PEAK = getattr(N, "PEAK_MAX", 0.95)
LIM = int(PEAK * 32767) + 1

# ---- A ----
t = np.linspace(0, 1, 44100, dtype=np.float32)
x = (1.4 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
y = np.frombuffer(N.float_to_int16(x), dtype="<i2").astype(np.float32)
at_rail = int((np.abs(y) >= 32767).sum())
chk(at_rail == 0, "A 1.0 넘는 조각이 int16 끝값에 붙지 않음(잘리지 않음)", at_rail)
chk(np.abs(y).max() <= LIM, "A 최대 ≤ PEAK_MAX(%.2f)" % PEAK, np.abs(y).max())
corr = float(np.corrcoef(x, y)[0, 1])
chk(corr > 0.9999, "A 모양 그대로(줄이기만)", corr)

# ---- B ----
x2 = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
y2 = np.frombuffer(N.float_to_int16(x2), dtype="<i2")
chk(abs(int(np.abs(y2).max()) - int(0.5 * 32767)) <= 1, "B 넘지 않는 조각은 음량 그대로", np.abs(y2).max())

# ---- C ----
if N.engine_importable() and N.model_ready():
    out = {}

    def run():
        s = N.Synth()
        out["pcm"] = s.generate("The quick brown fox jumps over the lazy dog, and the binder grade is PG 64-22.",
                                "en", 0, 4, 1.0)
    th = threading.Thread(target=run); th.start(); th.join()
    z = np.frombuffer(out["pcm"], dtype="<i2")
    chk(int((np.abs(z.astype(np.int32)) >= 32767).sum()) == 0, "C 실제 합성(목소리 1·steps 4) 결과가 끝값에 붙지 않음",
        int((np.abs(z.astype(np.int32)) >= 32767).sum()))
else:
    print("SKIP - C 자연 음성 모델·엔진 없음")

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
