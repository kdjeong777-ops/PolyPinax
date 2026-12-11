# -*- coding: utf-8 -*-
"""영상·음성 SOT §1.15 '재생은 장치 표본률로 — 표본률 변환은 앱이 배경에서'.
  A 변환 품질 — 1kHz 사인 44.1→48kHz: 길이 비 48/44.1, 남는 잡음 < −60dB · 18kHz 사인의 접힘 < −50dB(선형 보간은 못 넘음)
  B 실제 NeuralReader 길 — 장치 표본률 48kHz(device_rate 바꿔 끼움)면 재생기가 48kHz 로 생기고, 넣는 소리 길이가 48/44.1 배
  C 장치가 44.1kHz 면 바꾸지 않음(같은 바이트)
소리 장치는 쓰지 않는다(재생기 클래스를 가짜로). 수정 전 코드로 A·B 실패."""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
import numpy as np
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer.study import neural_tts as N

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


SR = N.SAMPLE_RATE


def tone(f, sec=1.0, sr=SR, amp=0.5):
    t = np.arange(int(sr * sec)) / sr
    return (np.sin(2 * np.pi * f * t) * amp * 32767).astype("<i2").tobytes()


def db_resid(pcm, f, sr):
    """사인 f 를 최소제곱으로 맞춘 뒤 남는 것의 크기(dB, 신호 대비). 끝 5% 는 뺀다."""
    y = np.frombuffer(pcm, "<i2").astype(np.float64)
    n = len(y); a, b = int(n * 0.05), int(n * 0.95)
    y = y[a:b]; t = np.arange(a, b) / sr
    M = np.stack([np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t)], 1)
    c, *_ = np.linalg.lstsq(M, y, rcond=None)
    r = y - M @ c
    return 20 * np.log10(np.sqrt(np.mean(r ** 2)) / max(1e-9, np.sqrt(np.mean((M @ c) ** 2))))


def alias_db(pcm, sr, src_f):
    """src_f(> dst 나이퀴스트 아님)를 바꾼 뒤, src_f 아닌 성분 크기(dB)."""
    return db_resid(pcm, src_f, sr)


# A
rs = getattr(N, "resample_int16", None)
if rs is None:
    chk(False, "A resample_int16 있음")
else:
    out = rs(tone(1000), SR, 48000)
    chk(abs(len(out) / 2 - SR * 48000 / SR) <= 2, "A 길이 비 48/44.1", len(out) // 2)
    r1 = db_resid(out, 1000, 48000)
    chk(r1 < -60, "A 1kHz 남는 잡음 < −60dB", round(r1, 1))
    r2 = alias_db(rs(tone(18000), SR, 48000), 48000, 18000)
    chk(r2 < -50, "A 18kHz 접힘·잡음 < −50dB", round(r2, 1))
    lin = np.interp(np.arange(48000) * SR / 48000, np.arange(SR), np.frombuffer(tone(18000), "<i2").astype(float)).astype("<i2").tobytes()
    chk(alias_db(lin, 48000, 18000) > -50, "A (대조) 선형 보간은 기준을 넘지 못함", round(alias_db(lin, 48000, 18000), 1))
    chk(rs(tone(1000), SR, SR) == tone(1000), "C 같은 표본률이면 같은 바이트")

# B
made = []


class FakePlayer:
    def __init__(self, parent=None, rate=SR):
        self.rate = rate; self.fed = []; made.append(self)

    def feed(self, pcm): self.fed.append(pcm)
    def busy(self): return False
    def stop(self): pass
    def played_s(self): return 0.0
    def written_s(self): return 0.0


class FakeSynth:
    def load(self): pass
    def unload(self): pass
    def generate(self, text, lang="ko", sid=0, steps=4, speed=1.0):
        return tone(500, 0.5)


N.model_ready = lambda: True
N.engine_importable = lambda: True
N._make_player_class = lambda: FakePlayer
N.device_rate = lambda: 48000
nr = N.NeuralReader(None, synth_factory=FakeSynth)
nr.speak_reading("공시체 밀도 시험기 세트")
t = time.time()
while time.time() - t < 5 and not (made and made[0].fed):
    app.processEvents(); time.sleep(0.01)
chk(made and made[0].rate == 48000, "B 재생기가 장치 표본률 48kHz 로", made and made[0].rate)
L = len(made[0].fed[0]) // 2 if made and made[0].fed else 0
chk(abs(L - int(0.5 * SR) * 48000 / SR) <= 2, "B 넣는 소리 길이 48/44.1 배", L)
try:
    nr.shutdown()
except Exception:
    pass

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
