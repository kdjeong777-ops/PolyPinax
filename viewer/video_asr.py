# -*- coding: utf-8 -*-
"""음성 인식으로 자막 만들기 (동영상 보기 SOT §4.16, 261211-119).

엔진은 자연 음성 때문에 이미 있는 sherpa-onnx, 모델은 Whisper small int8(MIT) — 설치 폴더 `asr\\whisper-small-int8\\`.
모든 함수는 **배경에서만** 부른다(모델 싣기·ffmpeg·인식). 메인은 진행 창만(§6.1).
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

MODEL_DIRNAME = "whisper-small-int8"
MODEL_FILES = ("small-encoder.int8.onnx", "small-decoder.int8.onnx", "small-tokens.txt")
SR = 16000
FRAME_S = 0.02            # 말 구간 나누기 틀
ASR_BLOCK_S = 60          # ffmpeg 에서 한 번에 읽는 소리
ASR_GAP_S = 0.35          # 이만큼 조용하면 끊는다
ASR_MAX_S = 20.0          # 한 구간 최대(Whisper 창 30초 안)
ASR_MIN_S = 0.4           # 이보다 짧은 소리는 버린다
ASR_LINE_CHARS = 42       # 자막 한 줄 글자
ASR_FLOOR = 0.006         # 에너지 문턱 하한(RMS, 16비트를 1 로)
LANGS = ("", "ko", "en", "ja", "zh")     # "" = 자동 판별
# 261211-122(릴리스 SOT §14.5 U16 '음성 인식 모델'): 설치본에 든다 — components 릴리스 사본, CI 가 고정 SHA-256 으로 받아 넣는다
ASR_ARCHIVE = "polypdf-asr-whisper-small-int8-20240713.zip"
ASR_SHA256 = "a51a953b77172b596dcac22e624849863925e9b02053caa28dcb4561de28063b"   # make_asr_bundle.py 가 알려 준 값(2026-12-16)
ASR_BYTES = 375487683
NOTICE = "NOTICE-WHISPER.txt"   # 출처·MIT 원문 — 묶음 맨 위(asr\), 다 풀었다는 표시도 겸한다


def asr_dir() -> Path:
    from viewer.updater import install_dir
    return install_dir() / "asr"


def model_dir() -> Path:
    return asr_dir() / MODEL_DIRNAME


def model_ready(d=None) -> bool:
    d = Path(d) if d is not None else model_dir()
    return all((d / n).is_file() for n in MODEL_FILES)


def threads() -> int:
    return max(1, min(4, (os.cpu_count() or 2) - 1))


# ── 말 구간 나누기(새 모델 없음 — 틀 에너지) ─────────────────────────────────────

def frame_rms(x):
    import numpy as np
    n = int(FRAME_S * SR)
    k = len(x) // n
    if k == 0:
        return np.zeros(0, np.float32)
    f = x[:k * n].reshape(k, n)
    return np.sqrt((f * f).mean(axis=1)).astype(np.float32)


def threshold(rms) -> float:
    import numpy as np
    if len(rms) == 0:
        return ASR_FLOOR
    # 조용한 쪽(하위 20%)의 3배 — 단 소리가 거의 이어지는 덩어리면 그것이 말 크기라, 큰 쪽(상위 5%)의 15% 를 넘지 않게
    return max(ASR_FLOOR, min(float(np.percentile(rms, 20)) * 3.0, float(np.percentile(rms, 95)) * 0.15))


def speech_spans(rms, thr: float) -> list:
    """[(시작 틀, 끝 틀)] — 조용한 틈 ASR_GAP_S 이상에서 끊고, ASR_MAX_S 를 넘으면 그 안의 가장 조용한 틀에서 자른다."""
    gap = max(1, int(round(ASR_GAP_S / FRAME_S)))
    mx = int(ASR_MAX_S / FRAME_S)
    mn = int(ASR_MIN_S / FRAME_S)
    loud = rms > thr
    spans, i, n = [], 0, len(rms)
    while i < n:
        if not loud[i]:
            i += 1
            continue
        s, last, j = i, i, i
        while j < n and j - last <= gap:
            if loud[j]:
                last = j
            j += 1
        spans.append((s, last + 1))
        i = last + 1
    out = []
    for s, e in spans:
        while e - s > mx:
            lo = s + mx // 2
            cut = lo + int(rms[lo:s + mx].argmin())        # 뒤쪽 절반 안의 가장 조용한 틀
            out.append((s, cut))
            s = cut
        out.append((s, e))
    return [(s, e) for s, e in out if e - s >= mn]


# ── 자막 줄 ─────────────────────────────────────────────────────────────────

def _wrap(text: str, width: int) -> list:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w) if cur else w
        while len(cur) > width:                          # 띄어쓰기 없는 긴 글(중국어·일본어)
            lines.append(cur[:width])
            cur = cur[width:]
    if cur:
        lines.append(cur)
    return lines


def cues_for(start_ms: int, end_ms: int, text: str) -> list:
    """한 구간 → [(시작 ms, 끝 ms, 글)] — 두 줄까지 한 자막, 넘치면 글자 수 비례로 시각을 나눈다."""
    text = " ".join((text or "").split())
    if not text:
        return []
    lines = _wrap(text, ASR_LINE_CHARS)
    groups = ["\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]
    total = sum(len(g) for g in groups) or 1
    out, t = [], start_ms
    for k, g in enumerate(groups):
        e = end_ms if k == len(groups) - 1 else t + int((end_ms - start_ms) * len(g) / total)
        out.append((t, e, g))
        t = e
    return out


def hallucinated(text: str) -> bool:
    """같은 글이 되풀이(Whisper 가 조용한 곳에서 지어내는 것) — 가장 흔한 2~6 글자 조각이 글의 절반 넘음."""
    s = re.sub(r"\s+", "", text or "")
    if len(s) < 12:
        return False
    for k in range(2, 7):
        counts = {}
        for i in range(0, len(s) - k + 1):
            counts[s[i:i + k]] = counts.get(s[i:i + k], 0) + 1
        if max(counts.values()) * k > len(s) * 0.5 and max(counts.values()) >= 4:
            return True
    return False


def _ts(ms: int) -> str:
    ms = max(0, int(ms))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def srt_text(cues) -> str:
    return "".join("%d\n%s --> %s\n%s\n\n" % (i + 1, _ts(a), _ts(b), t) for i, (a, b, t) in enumerate(cues))


def write_srt(cues, dst) -> Path:
    """`~` 임시 → os.replace(배경)."""
    dst = Path(str(dst))
    tmp = dst.with_name("~" + dst.name)
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(srt_text(cues))
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return dst


def target(src, other: bool = False) -> Path:
    """`<이름>.srt`, `other` 면 `<이름>.auto.srt`(있으면 `(1)`·`(2)`)."""
    p = Path(str(src))
    if not other:
        return p.with_suffix(".srt")
    d = p.with_name(p.stem + ".auto.srt")
    k = 1
    while d.exists():
        d = p.with_name("%s.auto(%d).srt" % (p.stem, k))
        k += 1
    return d


# ── 인식 ───────────────────────────────────────────────────────────────────

def recognizer(lang: str = "", model=None):
    import sherpa_onnx
    d = Path(model) if model is not None else model_dir()
    return sherpa_onnx.OfflineRecognizer.from_whisper(
        encoder=str(d / MODEL_FILES[0]), decoder=str(d / MODEL_FILES[1]), tokens=str(d / MODEL_FILES[2]),
        language=lang or "", task="transcribe", num_threads=threads())


def pcm_blocks(src, progress=None):
    """ffmpeg 로 16 kHz 한 채널 float32 덩어리(ASR_BLOCK_S)를 차례로 — `progress()` 가 False 면 죽이고 멈춤(None 을 낸다)."""
    import numpy as np
    from viewer.video_io import _ffmpeg, CREATE_NO_WINDOW
    args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(src),
            "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
    want = int(ASR_BLOCK_S * SR) * 2
    try:
        while True:
            if progress is not None and progress() is False:
                yield None
                return
            buf = p.stdout.read(want)
            if not buf:
                break
            yield np.frombuffer(buf[:len(buf) // 2 * 2], np.int16).astype(np.float32) / 32768.0
    finally:
        if p.poll() is None:
            p.kill()
        try:
            p.stdout.close()
        except OSError:
            pass
        p.wait()


def transcribe(src, lang: str = "", progress=None, duration_s: float = 0.0, rec=None):
    """[(시작 ms, 끝 ms, 글)] 또는 None(취소). `progress(done_s, total_s)` — False 를 돌려주면 취소."""
    import numpy as np
    rec = rec if rec is not None else recognizer(lang)
    cues = []
    carry = np.zeros(0, np.float32)            # 앞 덩어리 끝의 말(구간이 덩어리 경계에 걸침)
    base = 0                                   # carry 첫 표본의 절대 위치
    done_s = 0.0
    stop = [False]

    def tick():
        if progress is None:
            return True
        r = progress(done_s, duration_s)
        if r is False:
            stop[0] = True
        return r

    def decode(x0, x):
        s = rec.create_stream()
        s.accept_waveform(SR, x)
        rec.decode_stream(s)
        text = (s.result.text or "").strip()
        if text and not hallucinated(text):
            a = int(x0 * 1000 / SR)
            cues.extend(cues_for(a, a + int(len(x) * 1000 / SR), text))

    fl = int(FRAME_S * SR)
    for blk in pcm_blocks(src, tick):
        if blk is None or stop[0]:
            return None
        x = np.concatenate([carry, blk])
        rms = frame_rms(x)
        spans = speech_spans(rms, threshold(rms))
        keep_from = len(x)
        last = len(rms)
        for k, (s, e) in enumerate(spans):
            if k == len(spans) - 1 and e >= last - int(ASR_GAP_S / FRAME_S):    # 끝에 걸친 말 — 다음 덩어리와 함께
                keep_from = s * fl
                break
            decode(base + s * fl, x[s * fl:e * fl])
            if tick() is False:
                return None
        carry = x[keep_from:]
        if len(carry) > int(ASR_MAX_S * SR):         # 끝없이 이어지는 소리 — 앞부분을 먼저
            rms = frame_rms(carry)
            for s, e in speech_spans(rms, threshold(rms))[:-1]:
                decode(base + keep_from + s * fl, carry[s * fl:e * fl])
            sp = speech_spans(rms, threshold(rms))
            cut = sp[-1][0] * fl if sp else len(carry)
            keep_from += cut
            carry = carry[cut:]
        base += keep_from
        done_s += len(blk) / SR
    if stop[0]:
        return None
    if len(carry):
        rms = frame_rms(carry)
        for s, e in speech_spans(rms, threshold(rms)):
            decode(base + s * fl, carry[s * fl:e * fl])
    cues.sort()
    return cues
