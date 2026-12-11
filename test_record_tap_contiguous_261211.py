# -*- coding: utf-8 -*-
"""영상·음성 SOT §2.1 ⑧-1 '이어지는 소리는 앞 덩이 끝에 바로 붙인다' — 녹화에 섞는 읽기 소리(voice_tap).
재생기(`_PcmPlayer._pump`)처럼 약 30ms 덩이를, 장치 빈자리로 어림한 재생 시각(±8ms 흔들림 — 실측)과 함께 `add` 로 넣고 `end` 로 WAV 를 쓴다.
  A 이어지는 덩이 — WAV 의 소리가 넣은 소리와 바이트까지 같다(덮여 사라지거나 빈틈이 끼지 않음)
  B 문장 사이 진짜 쉼(1초)은 그대로 — 두 번째 문장이 약 1초 뒤에 시작
  C 녹화 일시정지·cut 은 종전대로(일시정지 구간은 0)
수정 전 코드로 A 실패(덮여 사라진 소리·빈틈)."""
import os, sys, tempfile, wave, random
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from viewer import voice_tap

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


RATE = 44100
BPS = RATE * 2
rnd = random.Random(7)


def sentence(n_chunks, seed):
    r = random.Random(seed)
    return [bytes(r.randrange(256) for _ in range(1322 * 2)) for _ in range(n_chunks)]   # 약 30ms 덩이(1322 표본)


def feed(t_start, chunks):
    t = t_start
    for c in chunks:
        voice_tap.add(t + rnd.uniform(-0.008, 0.008), c, RATE)      # 어림 시각 흔들림(실측 ±8ms)
        t += len(c) / BPS


def wav_bytes(tap):
    fd, p = tempfile.mkstemp(suffix=".wav"); os.close(fd)
    tap.end(p, start=tap.t0)
    with wave.open(p) as w:
        b = w.readframes(w.getnframes())
    os.remove(p)
    return b


# A·B
s1, s2 = sentence(200, 1), sentence(120, 2)
tap = voice_tap.begin(1000.0)
feed(1000.5, s1)
end1 = 1000.5 + sum(len(c) for c in s1) / BPS
feed(end1 + 1.0, s2)
out = wav_bytes(tap)
a1 = int(round(0.5 * RATE)) * 2
one = b"".join(s1)
got1 = out[a1 - 2000: a1 + len(one) + 2000]
k = got1.find(one[:4000])
chk(k >= 0 and got1[k:k + len(one)] == one, "A 이어지는 덩이는 넣은 소리 그대로(덮여 사라짐·빈틈 없음)", (k, len(out)))
two = b"".join(s2)
j = out.find(two[:4000])
expect = a1 + len(one) + int(1.0 * BPS)
chk(j >= 0 and abs(j - expect) <= int(0.02 * BPS) and out[j:j + len(two)] == two, "B 문장 사이 1초 쉼은 그대로, 둘째 문장도 온전", (j, expect))

# C 일시정지 구간은 0
tap = voice_tap.begin(2000.0)
s3 = sentence(100, 3)
tap.pause(2001.0); tap.resume(2001.5)
feed(2000.2, s3)
out = wav_bytes(tap)
p0, p1 = int(1.0 * RATE) * 2, int(1.5 * RATE) * 2
chk(out[p0 + 200:p1 - 200] == bytes(len(out[p0 + 200:p1 - 200])), "C 일시정지 구간은 0")
chk(len(out) > p1 and out[p1 + 200:p1 + 400] != bytes(200), "C 일시정지 뒤 소리는 남음")

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
