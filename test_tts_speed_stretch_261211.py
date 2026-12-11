# -*- coding: utf-8 -*-
"""영상·음성 SOT §1.16 '엔진은 늘 보통 속도로 — 빠르기는 합성 뒤 길이만 바꾼다'.
실제 Synth.generate 길(배경 스레드)에 가짜 엔진(_tts)을 끼워:
  A 빠르기 1.24·0.82 에서도 엔진에 넘기는 speed 는 1.0
  B 결과 길이가 엔진 소리의 1/speed 배(±2%)
  C 1kHz 사인의 음높이 그대로(영 교차 수로 ±2%)
  D speed 1.0 이면 엔진 소리 그대로(같은 바이트)
수정 전 코드로 A 실패(엔진에 1.24·0.82 를 넘겼다)."""
import os, sys, threading
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from viewer.study import neural_tts as N

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SR = N.SAMPLE_RATE
SEC = 2.0


class _Res:
    def __init__(self, s): self.samples = s


class FakeEngine:
    sample_rate = SR

    def __init__(self):
        self.speeds = []

    def generate(self, text, g):
        self.speeds.append(float(g.speed))
        n = int(SR * SEC / g.speed)          # 진짜 엔진처럼 speed 만큼 짧게
        t = np.arange(n) / SR
        return _Res((0.5 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32))


def freq(pcm):
    y = np.frombuffer(pcm, "<i2").astype(np.float32)
    y = y[int(len(y) * 0.1): int(len(y) * 0.9)]
    zc = np.count_nonzero(np.diff(np.signbit(y)))
    return zc / 2 / (len(y) / SR)


out = {}


def work():
    s = N.Synth()
    s._tts = FakeEngine()
    for sp in (1.0, 1.24, 0.82):
        out[sp] = s.generate("시험", "ko", 0, 6, sp)
    out["speeds"] = s._tts.speeds


th = threading.Thread(target=work); th.start(); th.join()
chk(out.get("speeds") == [1.0, 1.0, 1.0], "A 엔진에 넘기는 speed 는 늘 1.0", out.get("speeds"))
base = int(SR * SEC)
for sp in (1.24, 0.82):
    L = len(out[sp]) // 2
    chk(abs(L - base / sp) <= base / sp * 0.02, "B 빠르기 %.2f 결과 길이 1/speed 배" % sp, (L, int(base / sp)))
    f = freq(out[sp])
    chk(abs(f - 1000) <= 20, "C 빠르기 %.2f 음높이 그대로(1kHz)" % sp, round(f, 1))
ref = N.float_to_int16((0.5 * np.sin(2 * np.pi * 1000 * np.arange(base) / SR)).astype(np.float32))
chk(out[1.0] == ref, "D 빠르기 1.0 이면 엔진 소리 그대로")

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
