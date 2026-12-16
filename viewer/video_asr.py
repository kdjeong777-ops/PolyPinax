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
# 자막 나누기(261211-140, 사용자 지시 — 문장 끝에서 나누기·몇 낱말짜리 자막 없게·말소리에 맞춰)
ASR_CUE_CHARS = 2 * ASR_LINE_CHARS    # 한 자막(두 줄) 글자 — 넘으면 고르게 나눈다
ASR_JOIN_S = 1.0          # 문장이 이어지는 두 말 구간 사이가 이 안이면 짧은 쪽을 이어 붙인다(넘으면 따로 — 빈 곳에 자막을 걸지 않는다)
ASR_SHORT_CHARS = 18      # 이보다 짧거나 낱말 3개 이하인 조각은 '몇 낱말' — 같은 문장의 이웃 조각에 붙인다
ASR_MIN_CUE_S = 0.8       # 너무 짧은 자막은 다음 자막 앞까지(그 안에서만) 늘린다
ASR_SNAP_S = 0.8          # 구간 안 문장 끝을 숨 쉬는 틈에 맞출 때 찾는 범위
ASR_GLUE_S = 0.25         # 자막 사이 이보다 짧은 틈은 앞 자막을 붙여 깜빡이지 않게
_END_MARKS = ".?!…。？！"
_NOT_END = {"mr.", "mrs.", "ms.", "dr.", "prof.", "st.", "vs.", "etc.", "e.g.", "i.e.", "no.", "jr.", "sr.", "approx."}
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


def engine_importable() -> bool:
    """음성 인식 엔진(sherpa_onnx)이 있는가 — 싣지 않고 찾기만(261211-145 C14 — 종전에는 모델 파일만 보고 시작했다가
    배경 일 안에서 ImportError 로 '만들지 못했습니다: No module named …' 이 됐다)."""
    import importlib.util
    try:
        return importlib.util.find_spec("sherpa_onnx") is not None
    except Exception:
        return False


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


def _tokens(text: str) -> list:
    """[(낱말, 앞 띄움)] — 띄어쓰기 없는 긴 글(중국어·일본어)은 글자마다."""
    words = (text or "").split()
    if len(words) == 1 and len(words[0]) > ASR_LINE_CHARS:
        return [(ch, "") for ch in words[0]]
    return [(w, " ") for w in words]


def _place(toks, voiced_ms, frame_ms) -> list:
    w = [len(tk) + 1 for tk, _s in toks]
    total, n = sum(w), len(voiced_ms)
    out, c = [], 0
    for (tk, sep), k in zip(toks, w):
        i0 = min(n - 1, int(c * n / total))
        i1 = max(i0 + 1, min(n, int(round((c + k) * n / total))))
        out.append((tk, sep, int(voiced_ms[i0]), int(voiced_ms[i1 - 1]) + frame_ms))
        c += k
    return out


def word_times(text: str, voiced_ms: list, frame_ms: int) -> list:
    """한 말 구간의 글 → [(낱말, 앞 띄움, 시작 ms, 끝 ms)] — 인식기는 낱말 시각을 주지 않으므로 **소리가 나는 틀**(voiced_ms)에만
    글자 수 비례로 놓는다(261211-140 — 쉼에는 낱말을 놓지 않아 자막이 말소리보다 먼저 시작하지 않는다).
    구간 안에 문장 끝이 있으면 그 자리를 글자 수로 어림한 곳 가까이(±`ASR_SNAP_S`)의 숨 쉬는 틈에 맞춘다 — 다음 문장 자막이 앞 문장 끝 소리에 걸리지 않게."""
    toks = _tokens(" ".join((text or "").split()))
    if not toks or not voiced_ms:
        return []
    n = len(voiced_ms)
    ends = [k for k in range(len(toks) - 1) if _ends(toks[k][0], toks[k + 1][0])]
    if not ends:
        return _place(toks, voiced_ms, frame_ms)
    w = [len(tk) + 1 for tk, _s in toks]
    total = sum(w)
    gaps = [i for i in range(n - 1) if voiced_ms[i + 1] - voiced_ms[i] > frame_ms]   # 이 틀 뒤가 조용함
    win = int(ASR_SNAP_S * 1000 / max(1, frame_ms))
    cuts, last = [], 0
    for k in ends:
        est = int(sum(w[:k + 1]) * n / total)
        near = [g + 1 for g in gaps if last < g + 1 < n and abs(g + 1 - est) <= win]
        # 가장 긴 틈(숨 쉬는 곳) — 길이가 같으면 어림한 곳에 가까운 것. 낱말 속 짧은 무성음 틈보다 문장 사이 쉼이 길다
        cut = max(near, key=lambda c: (voiced_ms[c] - voiced_ms[c - 1], -abs(c - est))) if near else max(last + 1, min(n - 1, est))
        if cut <= last:
            continue
        cuts.append((k, cut))
        last = cut
    out, t0, v0 = [], 0, 0
    for k, cut in cuts + [(len(toks) - 1, n)]:
        part = toks[t0:k + 1]
        if part:
            out += _place(part, voiced_ms[v0:cut] or voiced_ms[v0:v0 + 1], frame_ms)
        t0, v0 = k + 1, cut
    return out


def _ends(tok: str, nxt) -> bool:
    """문장 끝 낱말인가 — 줄임말(Mr.·e.g.·U.S.)은 아니고, 다음 낱말이 영어 소문자로 시작하면(인식기가 문장 중간에 찍은 마침표) 아니다."""
    core = tok.rstrip("\"')]}”’»")
    if not core or core[-1] not in _END_MARKS:
        return False
    if core.lower() in _NOT_END or re.fullmatch(r"(?:[A-Za-z]\.){2,}", core):
        return False
    if nxt is not None and nxt[:1].isascii() and nxt[:1].islower():
        return False
    return True


def _join(ws) -> str:
    return "".join((sep if k else "") + tk for k, (tk, sep, *_r) in enumerate(ws)).strip()


def _short(ws) -> bool:
    return len(ws) <= 3 or len(_join(ws)) < ASR_SHORT_CHARS


def _balanced(ws) -> list:
    """한 문장 조각 → 두 줄 안의 자막들 — 글자 수가 고르게(꼬리에 낱말 하나만 남지 않게), 쉼표 근처면 쉼표 뒤에서."""
    n = 1
    while True:
        total = len(_join(ws))
        n = max(n, -(-total // ASR_CUE_CHARS))
        if n <= 1:
            groups = [ws]
        else:
            cum, s = [], 0
            for k, (tk, sep, *_r) in enumerate(ws):
                s += len(tk) + (len(sep) if k else 0)
                cum.append(s)
            cuts, last = [], 0
            for g in range(1, n):
                want = total * g / n
                cand = [k for k in range(last + 1, len(ws)) if k not in cuts]
                if not cand:
                    break
                best = min(cand, key=lambda k: abs(cum[k - 1] - want) - (8 if ws[k - 1][0].endswith((",", "，", "、", ";")) else 0))
                cuts.append(best)
                last = best
            bounds = [0] + cuts + [len(ws)]
            groups = [ws[bounds[i]:bounds[i + 1]] for i in range(len(bounds) - 1) if bounds[i] < bounds[i + 1]]
        if all(len(_wrap(_join(g), ASR_LINE_CHARS)) <= 2 for g in groups) or n >= len(ws):
            return groups
        n += 1


def build_cues(words) -> list:
    """[(낱말, 앞 띄움, 시작 ms, 끝 ms, 구간 번호)] → [(시작 ms, 끝 ms, 글)] (261211-140, 사용자 지시
    '문장이 끝나면 다음 문장은 다음 자막에 · 문장이 이어지는데 단어 1개나 몇개만 하나의 자막으로 만들어지지 않게 ·
    말소리가 없는데 자막이 미리 시작하지 않게 … 실제 영상에 맞춰').
    1) 문장 끝에서 늘 나눈다. 2) 말 구간 사이(쉼)는 무른 경계 — 같은 문장의 한쪽이 몇 낱말뿐이고 쉼이 `ASR_JOIN_S` 안이면 잇고,
    아니면 나눈다(쉼이 길면 늘 나눔). 3) 두 줄을 넘는 조각은 고르게 나눈다. 4) 자막 시각은 그 낱말들의 소리 시각 — 쉼을 메우지 않는다
    (깜빡임만 막는 `ASR_GLUE_S`·너무 짧은 자막의 `ASR_MIN_CUE_S` 는 다음 자막 앞까지만)."""
    return cues_of(cue_groups(words))


def _clean(words) -> list:
    """낱말 목록 사본 — 문장 중간에 인식기가 찍은 마침표(다음 낱말이 영어 소문자)는 뺀다."""
    ws = [list(w) for w in words]
    for k, w in enumerate(ws[:-1]):
        nxt = ws[k + 1]
        if w[0].rstrip("\"')]}”’»")[-1:] == "." and not _ends(w[0], nxt[0]) \
                and nxt[0][:1].isascii() and nxt[0][:1].islower():
            w[0] = w[0][:-1] if w[0].endswith(".") else w[0]
    return ws


def sentences(words) -> list:
    """[(낱말, 앞 띄움, 시작, 끝, 구간)] → 문장 낱말 묶음들(261211-142 1차 — 문장 끝·`ASR_JOIN_S` 넘는 쉼에서만, 길이로는 나누지 않는다)."""
    ws = _clean(words)
    out, cur = [], []
    for k, w in enumerate(ws):
        cur.append(w)
        nxt = ws[k + 1] if k + 1 < len(ws) else None
        if nxt is None or _ends(w[0], nxt[0]) or (nxt[2] - w[3]) / 1000.0 > ASR_JOIN_S:
            out.append(cur)
            cur = []
    return out


def join_words(ws) -> str:
    return _join(ws)


def cue_groups(words, scenes=()) -> list:
    """낱말 → 자막 낱말 묶음들(261211-140 규칙). `scenes` — 장면 바뀜 ms(261211-142 '화면 변화에 따라'): 그 자리에 가장 가까운
    낱말 사이(0.5초 안)를 무른 경계로 더한다 — 몇 낱말 조각이 되면 붙이는 것은 쉼 경계와 같다."""
    ws = _clean(words)
    if not ws:
        return []
    cut_at = set()
    for s in scenes or ():
        best = None
        for k in range(len(ws) - 1):
            mid = (ws[k][3] + ws[k + 1][2]) / 2.0
            d = abs(mid - s)
            if d <= 500 and (best is None or d < best[0]):
                best = (d, k)
        if best is not None:
            cut_at.add(best[1])
    pieces, cur, soft = [], [], []        # soft[k] = pieces[k] 와 pieces[k+1] 사이가 무른 경계(같은 문장, 쉼 짧음)
    for k, w in enumerate(ws):
        nxt = ws[k + 1] if k + 1 < len(ws) else None
        cur.append(w)
        if nxt is None:
            break
        end = _ends(w[0], nxt[0])
        gap = (nxt[2] - w[3]) / 1000.0
        new_span = nxt[4] != w[4] or k in cut_at
        if end or gap > ASR_JOIN_S or new_span:
            pieces.append(cur)
            soft.append(not end and gap <= ASR_JOIN_S)
            cur = []
    if cur:
        pieces.append(cur)
    changed = True
    while changed:                                       # 몇 낱말짜리 조각은 같은 문장의 이웃에 붙인다
        changed = False
        for k in range(len(pieces) - 1):
            if soft[k] and (_short(pieces[k]) or _short(pieces[k + 1])):
                pieces[k:k + 2] = [pieces[k] + pieces[k + 1]]
                del soft[k]
                changed = True
                break
    return [g for p in pieces for g in _balanced(p)]


def cues_of(groups) -> list:
    """자막 낱말 묶음 → [(시작, 끝, 글)] — 시각은 그 낱말들의 소리 시각(쉼을 메우지 않음 — 깜빡임 막는 `ASR_GLUE_S`·
    짧은 자막 `ASR_MIN_CUE_S` 는 다음 자막 앞까지만)."""
    cues = []
    for g in groups:
        if not g:
            continue
        t = _join(g)
        cues.append([g[0][2], g[-1][3], "\n".join(_wrap(t, ASR_LINE_CHARS))])
    cues.sort(key=lambda c: c[0])
    for k, c in enumerate(cues):
        nxt_a = cues[k + 1][0] if k + 1 < len(cues) else None
        if nxt_a is not None and 0 <= nxt_a - c[1] < ASR_GLUE_S * 1000:
            c[1] = nxt_a
        if nxt_a is not None and c[1] > nxt_a:              # 이웃 낱말의 소리 틀이 겹친 것 — 다음 자막 앞에서 끝(261211-142)
            c[1] = nxt_a
        if c[1] - c[0] < ASR_MIN_CUE_S * 1000:
            c[1] = c[0] + int(ASR_MIN_CUE_S * 1000) if nxt_a is None else max(c[1], min(nxt_a, c[0] + int(ASR_MIN_CUE_S * 1000)))
    return [(int(a), int(b), t) for a, b, t in cues if t]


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
    from viewer.video_io import pipe_items
    try:
        # 261211-145 C4: 읽기는 따로 — 기다리는 동안에도 취소를 보고, ffmpeg 가 멈추면(PIPE_STALL_S) 죽인다
        for buf in pipe_items(p, p.stdout, (lambda: progress() is False) if progress is not None else None, size=want):
            if buf is None:
                yield None
                return
            yield np.frombuffer(buf[:len(buf) // 2 * 2], np.int16).astype(np.float32) / 32768.0
    finally:
        if p.poll() is None:
            p.kill()
        try:
            p.stdout.close()
        except OSError:
            pass
        p.wait()


def transcribe(src, lang: str = "", progress=None, duration_s: float = 0.0, rec=None, words_out=None):
    """[(시작 ms, 끝 ms, 글)] 또는 None(취소). `progress(done_s, total_s)` — False 를 돌려주면 취소.
    `words_out`(목록)을 주면 낱말 시각 [(낱말, 앞 띄움, 시작, 끝, 구간)]을 거기에 담는다(1차 문장 자막 — 261211-142)."""
    import numpy as np
    rec = rec if rec is not None else recognizer(lang)
    words = []                                 # [(낱말, 앞 띄움, 시작 ms, 끝 ms, 구간 번호)] — 끝에 자막으로(build_cues)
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

    def decode(x0, x, thr):
        s = rec.create_stream()
        s.accept_waveform(SR, x)
        rec.decode_stream(s)
        text = (s.result.text or "").strip()
        if text and not hallucinated(text):
            rms = frame_rms(x)
            v = np.nonzero(rms > thr)[0]                  # 소리 나는 틀에만 낱말을 놓는다(261211-140)
            if len(v) == 0:
                v = np.arange(len(rms))
            fms = int(FRAME_S * 1000)
            voiced = [int((x0 + i * fl) * 1000 / SR) for i in v]
            span = len(words) and words[-1][4] + 1
            words.extend(w + (span,) for w in word_times(text, voiced, fms))

    fl = int(FRAME_S * SR)
    for blk in pcm_blocks(src, tick):
        if blk is None or stop[0]:
            return None
        x = np.concatenate([carry, blk])
        rms = frame_rms(x)
        thr = threshold(rms)
        spans = speech_spans(rms, thr)
        keep_from = len(x)
        last = len(rms)
        for k, (s, e) in enumerate(spans):
            if k == len(spans) - 1 and e >= last - int(ASR_GAP_S / FRAME_S):    # 끝에 걸친 말 — 다음 덩어리와 함께
                keep_from = s * fl
                break
            decode(base + s * fl, x[s * fl:e * fl], thr)
            if tick() is False:
                return None
        carry = x[keep_from:]
        if len(carry) > int(ASR_MAX_S * SR):         # 끝없이 이어지는 소리 — 앞부분을 먼저
            rms = frame_rms(carry)
            thr = threshold(rms)
            for s, e in speech_spans(rms, thr)[:-1]:
                decode(base + keep_from + s * fl, carry[s * fl:e * fl], thr)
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
        thr = threshold(rms)
        for s, e in speech_spans(rms, thr):
            decode(base + s * fl, carry[s * fl:e * fl], thr)
    if words_out is not None:
        words_out.extend(words)
    return build_cues(words)
