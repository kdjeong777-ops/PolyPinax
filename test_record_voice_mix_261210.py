# -*- coding: utf-8 -*-
"""261210-10(영상·음성 SOT §2.1 ⑧): 앱이 만든 읽기 소리(자연 음성 PCM)를 녹화 파일에 직접 섞는다.

사용자 원문: "영상 저장시 음성도 같이 저장되도록 수정해(현재 '읽기' 음성이 같이 녹음되지 않아)",
결정(2026-12-10) "앱이 만든 읽기 소리를 녹화에 직접 섞도록 해".
  A `voice_tap` — 시각 맞춤·멈춤 자르기(cut)·일시정지 구간 무음·녹화마다 따로(전환 겹침)
  B 실제 `ScreenRecorder`(동봉 ffmpeg, 소리 장치 없음) + 실제 `_PcmPlayer` 로 2초 소리 → mp4 에 소리 트랙, 길이 = 영상 길이,
    소리가 시작한 자리 ≈ 재생한 시각(±0.35초)
  C 실제 재생 중 멈춤 → 녹화에는 실제 재생된 데까지만(3초 소리를 1초에 멈춤 → ≈1초)
  D Windows 기본 음성(SAPI)으로 읽으면 한 녹화에 한 번 알림
수정 전 코드로 A~D 실패(voice_tap 없음, 녹화에 소리 트랙 없음)."""
import os, sys, time, re, subprocess, tempfile, shutil, wave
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
from viewer import recorder
from viewer.study import neural_tts as N

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin(sec):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


try:
    from viewer import voice_tap
except Exception as e:
    voice_tap = None
chk(voice_tap is not None, "A voice_tap 모듈")
tmp = tempfile.mkdtemp(prefix="polypdf_voicemix_")
R = 1000
try:
    if voice_tap is not None:
        one = np.full(R, 1000, np.int16).tobytes()           # 1초짜리
        tap = voice_tap.begin(100.0)
        voice_tap.add(101.0, one, R)                         # 1~2초
        voice_tap.add(103.0, one, R)                         # 3~4초 — 3.5 에 멈춤
        voice_tap.cut(103.5)
        tap.pause(101.5); tap.resume(101.8)
        w = os.path.join(tmp, "a.wav")
        secs = tap.end(w, None, 10.0)
        with wave.open(w) as f:
            a = np.frombuffer(f.readframes(f.getnframes()), np.int16)
        chk(abs(secs - 3.5) < 0.01, "A 소리 길이 = 마지막 소리 끝(멈춤 3.5초)", secs)
        chk(a[1000:1500].min() == 1000 and a[:1000].max() == 0, "A 1초 자리에 첫 소리", (a[:1000].max(), a[1000:1500].min()))
        chk(a[1500:1800].max() == 0 and a[1800:2000].min() == 1000, "A 일시정지(1.5~1.8초)는 무음", a[1500:1800].max())
        chk(a[3000:3500].min() == 1000 and len(a) == 3500, "A 멈춘 뒤(3.5초~)는 없다", len(a))
        chk(not voice_tap.active(), "A 끝나면 받지 않는다")
        t1 = voice_tap.begin(0.0); t2 = voice_tap.begin(0.0)       # 녹화 전환 — 새 것이 받고, 옛 것 마감이 새 것을 끊지 않는다
        t1.end(None)
        chk(voice_tap.active(), "A 옛 녹화 마감이 새 녹화의 받기를 끊지 않는다")
        t2.end(None)

    ff = recorder.find_ffmpeg("")
    if not ff:
        print("SKIP - B·C ffmpeg 없음")
    else:
        SR = N.SAMPLE_RATE

        def tone(sec):
            t = np.arange(int(SR * sec)) / SR
            return N.float_to_int16((0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32))

        def sound_spans(path):
            r = subprocess.run([ff, "-hide_banner", "-i", path, "-af", "silencedetect=n=-35dB:d=0.15", "-f", "null", "-"],
                               capture_output=True)
            t = r.stderr.decode("utf-8", "replace")
            ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", t)]
            starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", t)]
            return starts, ends

        # ---- B ----
        out = os.path.join(tmp, "b.mp4")
        rec = recorder.ScreenRecorder(ff, out, audio_mode="none")
        ok, msg = rec.start()
        t_pop = time.monotonic()
        spin(1.5)
        pl = N._make_player_class()(None, SR)
        pl.feed(tone(2.0))                    # 첫 feed 가 장치를 연다(이 PC 오프스크린 ≈1.2초) — 소리는 연 뒤에 나간다
        t_feed = time.monotonic()
        spin(3.0)
        pl.stop()
        spin(0.5)
        res = rec.stop()
        dur, has_a = recorder.media_info(ff, out)
        chk(bool(res and res[0]), "B 녹화 저장", res)
        chk(has_a, "B mp4 에 소리 트랙(장치 없이 — 앱 소리를 직접 섞음)")
        r = subprocess.run([ff, "-hide_banner", "-i", out, "-map", "0:a", "-f", "null", "-"], capture_output=True)
        m = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr.decode("utf-8", "replace"))
        adur = (int(m[-1][0]) * 3600 + int(m[-1][1]) * 60 + float(m[-1][2])) if m else 0.0
        print("   영상 %.2f초 · 소리 트랙 %.2f초 · 섞은 소리 %.2f초" % (dur, adur, rec.voice_secs))
        chk(abs(adur - dur) < 0.2, "B 소리 트랙 길이 = 영상 길이", (adur, dur))
        st, en = sound_spans(out)
        exp = t_feed - t_pop - 0.17          # 영상 0초 ≈ 띄운 뒤 0.17초(실측)
        got = en[0] if en else -1
        print("   소리 시작 %.2f초(기대 ≈ %.2f) · 끝 %s" % (got, exp, st[1:2]))
        chk(abs(got - exp) <= 0.35, "B 소리가 재생한 시각에 놓인다(±0.35초)", (got, exp))
        tone_len = (st[1] - got) if len(st) > 1 else (dur - got)
        chk(abs(tone_len - 2.0) <= 0.15, "B 소리 길이 ≈ 2초", tone_len)

        # ---- C 재생 중 멈춤 ----
        out = os.path.join(tmp, "c.mp4")
        rec = recorder.ScreenRecorder(ff, out, audio_mode="none")
        rec.start()
        spin(1.0)
        pl = N._make_player_class()(None, SR)
        pl.feed(tone(3.0))
        spin(1.0)
        pl.stop()                             # 장치 안에 0.5초 쌓여 있던 것은 나가지 않았다
        spin(1.5)
        rec.stop()
        st, en = sound_spans(out)
        got = en[0] if en else -1
        tl = (st[1] - got) if len(st) > 1 else -1
        print("   멈춘 소리 길이 %.2f초" % tl)
        chk(0.8 <= tl <= 1.2, "C 멈춤 — 실제 재생된 데까지만(≈1초, 장치에 쌓였던 것 빼고)", tl)

    # ---- E 마이크 소리가 이미 있는 녹화 — 둘을 섞는다(amix) ----
    if ff:
        mp4 = os.path.join(tmp, "e.mp4")
        subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30:duration=4",
                        "-f", "lavfi", "-i", "sine=frequency=1000:duration=4", "-c:v", "libx264", "-c:a", "aac", "-shortest", mp4],
                       capture_output=True)
        wv = os.path.join(tmp, "e.wav")
        with wave.open(wv, "wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(44100)
            f.writeframes((np.sin(2 * np.pi * 440 * np.arange(44100) / 44100) * 8000).astype(np.int16).tobytes())
        ok = recorder.mix_voice(ff, mp4, wv, True)
        d, ha = recorder.media_info(ff, mp4)
        chk(ok and ha and abs(d - 4.0) < 0.2, "E 마이크 소리가 있는 녹화에 섞기 — 소리 트랙·길이 그대로", (ok, ha, d))

    # ---- D SAPI 알림 ----
    from viewer.widgets.read_aloud import ReadAloud
    msgs = []

    class St:
        def showMessage(self, m, *a):
            msgs.append(m)

    class MW:
        status = St()
        _present = None
    ra = ReadAloud.__new__(ReadAloud)
    ra.mw = MW(); ra._active = True

    class Sapi:
        pass
    ra._eng = Sapi()
    if voice_tap is not None and hasattr(ra, "check_rec_engine"):
        tap = voice_tap.begin()
        ra.check_rec_engine(); ra.check_rec_engine()
        chk(len(msgs) == 1 and "녹화" in msgs[0], "D SAPI 로 읽으면 한 녹화에 한 번 알림", msgs)

        class Neural:
            def warm_up(self):
                pass
        msgs.clear(); tap.end(None); tap = voice_tap.begin(); ra._eng = Neural(); ra.check_rec_engine()
        chk(not msgs, "D 자연 음성은 알림 없음", msgs)
        tap.end(None)
    else:
        chk(False, "D SAPI 알림(check_rec_engine)")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
