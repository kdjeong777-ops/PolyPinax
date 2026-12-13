"""자연 음성(신경망 TTS) — Supertonic 3 int8 + sherpa-onnx (영상·음성 SOT §1.10, 261108-28).

- 모델은 선택 구성요소('자연 음성(한국어·영어)', `components.install_voice`)로 **설치 폴더\\voices\\** 에 받는다 — 261109-3 부터 설치본·휴대용 zip 에도 같은 자리로 들어 있다(릴리스 SOT §14.5 U16).
- 엔진(sherpa_onnx·onnxruntime.dll)은 앱 묶음에 든다. 없거나 모델이 없거나 실패하면 부르는 쪽이 SAPI 로 물러선다(`tts_engine`).
- ★ 모델 싣기·합성은 **배경 스레드에서만**(응답성 SOT §4.4 `_SynthWorker` 행). `Synth` 는 메인 스레드에서 부르면 예외를 던진다.
  화면 읽기는 `NeuralReader`(메인) → `_SynthWorker`(전용 QThread) → 결과 PCM 을 메인의 `_PcmPlayer`(QAudioSink) 에 넣는다.
- 첫 소리: 읽기를 시작할 때 모델을 배경에서 싣고(`warm_up`), 첫 문장이 길면 쉼표에서 잘라 앞 조각을 먼저, 다음 문장들은
  미리 합성(`prefetch`). 칠하기는 문장 단위(엔진이 낱말 시각을 주지 않는다) — `word_span` 은 글자 비례 추정.
"""
from __future__ import annotations

import collections
import re
import time
from pathlib import Path

# ── 모델 묶음(고정) — 바꾸면 SOT §1.10 표·릴리스 SOT §8 A5 도 함께 ──
MODEL_ARCHIVE = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2"
# 받는 곳: 우리 공개 저장소의 고정 태그 `components` 릴리스 사본(261108-28 덧붙임 2, 사용자 결정 '우리 릴리스에 사본').
#   원본 출처는 k2-fsa/sherpa-onnx 릴리스 tts-models(상류 보관 상태) — 같은 바이트(해시 같음). 앱은 먼저 components 태그에서
#   이름으로 찾고(`components._assets`, 다른 구성요소와 같은 길), 못 찾으면 아래 고정 주소로.
from viewer.branding import COMPONENTS_REPO as _CREPO     # 261202-1: 구성요소는 새 저장소 components 릴리스(같은 바이트로 옮김)
COMPONENTS_BASE = "https://github.com/%s/releases/download/components/" % _CREPO
MODEL_URL = COMPONENTS_BASE + MODEL_ARCHIVE
MODEL_SOURCE_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/" + MODEL_ARCHIVE)
# 모델 라이선스 원문(BigScience Open RAIL-M, HF Supertone/supertonic-3 의 LICENSE) — 모델 폴더에 함께 둔다(사본 동봉 의무)
LICENSE_ASSET = "Supertonic-3-LICENSE.txt"
LICENSE_URL = COMPONENTS_BASE + LICENSE_ASSET
LICENSE_SHA256 = "0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f"
LICENSE_LOCAL = "LICENSE-model-OpenRAIL-M.txt"
MODEL_SHA256 = "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"
MODEL_BYTES = 128774318
MODEL_INNER = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"     # 묶음 안 폴더 이름
MODEL_DIRNAME = "supertonic-3-int8"                              # 설치 폴더\voices\ 아래 이름
MODEL_FILES = ("duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx",
               "vocoder.int8.onnx", "tts.json", "unicode_indexer.bin", "voice.bin")
ENGINE_NAME = "Supertonic 3 (int8, sherpa-onnx 2.0.1)"

# ── 합성 설정 — 실측(_review\tts_spike\결과.md §2): threads 4 는 이득 없음, steps 4 = RTF 0.15 ──
THREADS = 2
CALLS_MAX = 64                       # Synth.calls(검사가 읽는 스레드 기록) 상한 — 261211-80 덧 K41
STEPS = {"fast": 6, "high": 8}       # 설정 '음질' — 빠름(기본) / 고음질. 261210-6 사용자 결정 '음질 한 단계+버퍼': 빠름 4 → 6
#   (실측 190 조각: steps 4 는 2.6% 가 1.0 넘침·12% 급한 튐, 6 은 넘침 0·튐 4%, 합성 약 1.3배)
PLAYER_BUFFER_MS = 500               # 261210-6: 재생 장치 버퍼 — 종전 기본 250ms 는 메인이 250ms 멈추면 끊겼다
SPEAKERS = 10                        # sid 0~9 — 화면 이름은 '목소리 1~10'(중립)
SAMPLE_RATE = 44100
PEAK_MAX = 0.95                      # 261210-6(SOT §1.10 '음량 상한'): 조각 최대 진폭 — 넘으면 조각 전체를 줄인다(잘라내지 않음)
FIRST_PIECE_MAX_CHARS = 30           # 첫 문장이 이보다 길면 쉼표에서 잘라 앞 조각을 먼저(첫 소리 < 1.5초, 실측 §3)
PREFETCH = 2                         # 다음 문장 몇 개를 미리 합성하나
CACHE_MAX = 8                        # 만든 소리를 몇 문장까지 들고 있나
RECENT_MAX = 4                       # 일꾼이 방금 만든 조각을 몇 개 들고 있나 — 같은 글을 새 세대로 다시 청하면 다시 합성하지 않는다(261205-57)
IDLE_UNLOAD_S = 300                  # 이만큼 안 쓰면 모델을 놓는다(상주 약 +190MB, 실측 §5-6)
# 앞단: Supertonic 에 정규화한 글을 줄지 — 단위 약어(kN·MPa·㎡)·셈 단위 고유어는 규칙이 확실하다(SOT §1.10 표 '앞단')
NEURAL_NORMALIZE = True
NEURAL_SPLIT_LANG = True             # 한국어 문장 속 긴 영어 구절은 lang='en' 조각으로(같은 화자라 목소리는 안 바뀐다)


def voices_dir() -> Path:
    from viewer.updater import install_dir
    return install_dir() / "voices"


def model_dir() -> Path:
    return voices_dir() / MODEL_DIRNAME


def model_ready(d: Path | None = None) -> bool:
    d = Path(d) if d is not None else model_dir()
    try:
        return all((d / n).is_file() for n in MODEL_FILES)
    except OSError:
        return False


def engine_importable() -> bool:
    """sherpa_onnx 가 있는가 — 싣지 않고 찾기만(빠르다)."""
    import importlib.util
    try:
        return importlib.util.find_spec("sherpa_onnx") is not None
    except Exception:
        return False


def rate_to_speed(rate: int) -> float:
    """SAPI 빠르기(-10~10) → 빠르기 배율(0.6~1.6) — 261211-24 부터 엔진에는 늘 `ENGINE_SPEED`, 이 배율은 합성 뒤 `time_stretch_int16` 로(SOT §1.16)."""
    try:
        r = max(-10, min(10, int(rate)))
    except (TypeError, ValueError):
        r = 0
    return round(max(0.6, min(1.6, 1.0 + r * 0.06)), 2)


def _on_main_thread() -> bool:
    try:
        from PyQt6.QtCore import QCoreApplication, QThread
        app = QCoreApplication.instance()
        return app is not None and QThread.currentThread() is app.thread()
    except Exception:
        return False


class Synth:
    """모델 하나 — **배경 스레드에서만** 싣고 합성한다. 결과는 int16 PCM 바이트(44.1kHz mono)."""

    calls = collections.deque(maxlen=CALLS_MAX)   # 검사용: (무엇, 메인 스레드였나) — 최근 CALLS_MAX 개만(261211-80 덧 K41, 종전 상한 없이 조각마다 쌓임)

    def __init__(self, mdir: Path | None = None, threads: int = THREADS):
        self.mdir = Path(mdir) if mdir is not None else model_dir()
        self.threads = int(threads)
        self._tts = None
        self.sample_rate = SAMPLE_RATE
        self.last_used = 0.0

    def _guard(self, what: str):
        main = _on_main_thread()
        Synth.calls.append((what, main))
        if main:
            raise RuntimeError("neural TTS %s on the main thread (응답성 SOT §4.4 _SynthWorker)" % what)

    def loaded(self) -> bool:
        return self._tts is not None

    def load(self):
        self._guard("load")
        if self._tts is not None:
            return
        import sherpa_onnx as so
        j = lambda n: str(self.mdir / n)
        cfg = so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(
            supertonic=so.OfflineTtsSupertonicModelConfig(
                duration_predictor=j("duration_predictor.int8.onnx"), text_encoder=j("text_encoder.int8.onnx"),
                vector_estimator=j("vector_estimator.int8.onnx"), vocoder=j("vocoder.int8.onnx"),
                tts_json=j("tts.json"), unicode_indexer=j("unicode_indexer.bin"), voice_style=j("voice.bin")),
            num_threads=self.threads, provider="cpu", debug=False))
        if not cfg.validate():
            raise RuntimeError("supertonic config invalid: %s" % self.mdir)
        self._tts = so.OfflineTts(cfg)
        self.sample_rate = int(getattr(self._tts, "sample_rate", SAMPLE_RATE) or SAMPLE_RATE)
        self.last_used = time.time()

    def unload(self):
        self._tts = None

    def generate(self, text: str, lang: str = "ko", sid: int = 0, steps: int = 4, speed: float = 1.0) -> bytes:
        self._guard("generate")
        self.load()
        import numpy as np
        import sherpa_onnx as so
        g = so.GenerationConfig()
        g.sid = max(0, min(SPEAKERS - 1, int(sid)))
        g.num_steps = int(steps)
        g.speed = ENGINE_SPEED         # 261211-24(SOT §1.16): 엔진은 늘 보통 속도 — 빠르면 낱말을 뭉개고 빠뜨린다
        g.extra["lang"] = "ko" if str(lang).startswith("ko") else "en"
        a = self._tts.generate(text, g)
        x = np.asarray(a.samples, dtype=np.float32)
        self.last_used = time.time()
        return time_stretch_int16(float_to_int16(x), float(speed), self.sample_rate)   # 빠르기는 여기서 길이만


def float_to_int16(x) -> bytes:
    """float PCM(-1~1) → int16 little-endian 바이트(mp3·재생 공용).
    261210-6: 최대 진폭이 PEAK_MAX 를 넘으면 조각 전체를 줄인다 — 종전 np.clip 은 1.0 넘는 봉우리(steps 4 에서 2.6% 조각)를 잘라 찌그러진 소리."""
    import numpy as np
    x = np.asarray(x, dtype=np.float32)
    pk = float(np.abs(x).max()) if x.size else 0.0
    if pk > PEAK_MAX:
        x = x * (PEAK_MAX / pk)
    x = np.clip(x, -1.0, 1.0)
    return (x * 32767.0).astype("<i2").tobytes()


ENGINE_SPEED = 1.0                   # 261211-24(영상·음성 SOT §1.16): 엔진에 넘기는 속도 — 빠르기는 time_stretch_int16 로
STRETCH_FRAME_MS = 25.0              # WSOLA 창(반 겹침)
STRETCH_TOL_MS = 8.0                 # 이음 자리를 찾는 폭(±)


def time_stretch_int16(pcm: bytes, speed: float, sr: int = SAMPLE_RATE) -> bytes:
    """int16 모노 PCM 을 음높이 그대로 speed 배 빠르게(1/speed 길이) — WSOLA, numpy 만. 1.0 이면 그대로.
    261211-24(SOT §1.16): 엔진 speed 를 올리면 낱말이 빠졌다(빠르기 +4 글자 오류 31.6% → 이 길 22.2%). 배경 스레드에서만."""
    speed = float(speed)
    if not pcm or abs(speed - 1.0) < 1e-3 or speed <= 0:
        return pcm
    import numpy as np
    x = np.frombuffer(pcm, "<i2").astype(np.float32)
    n = int(sr * STRETCH_FRAME_MS / 1000) // 2 * 2
    hs = n // 2
    ha = hs * speed
    tol = int(sr * STRETCH_TOL_MS / 1000)
    w = np.hanning(n + 1)[:n].astype(np.float32)          # 주기 한 창 — 반 겹쳐 더하면 1
    off = tol + n
    xp = np.concatenate([np.zeros(off, np.float32), x, np.zeros(2 * n + tol + int(ha) + 2, np.float32)])
    n_out = int(len(x) / speed)
    k_n = n_out // hs + 1
    y = np.zeros(k_n * hs + n, np.float32)
    prev = off
    for k in range(k_n):
        nom = off + int(round(k * ha))
        if k == 0:
            pos = nom
        else:
            tgt = xp[prev + hs: prev + hs + n]               # 앞 창의 자연스러운 이음
            c = np.correlate(xp[nom - tol: nom + tol + n], tgt, mode="valid")
            pos = nom - tol + int(np.argmax(c))
        y[k * hs: k * hs + n] += xp[pos: pos + n] * w
        prev = pos
    return np.clip(np.rint(y[:n_out]), -32768, 32767).astype("<i2").tobytes()


RESAMPLE_HALF = 32                   # 261211-23(영상·음성 SOT §1.15): 표본률 변환 필터 반 길이(탭 64, 카이저 β 7.9 ≈ 80dB)


def resample_int16(pcm: bytes, src: int, dst: int, half: int = RESAMPLE_HALF) -> bytes:
    """int16 모노 PCM 표본률 변환 — 다상 윈도 sinc(카이저 창, numpy 만). 같은 표본률이면 그대로.
    261211-23(SOT §1.15): 재생 장치가 원하는 표본률(이 PC 48kHz)로 앱이 미리 바꾼다 — 종전엔 44.1kHz 로 열어
    실시간 변환을 Qt·Windows 에 맡겼고, 같은 소리가 WAV 로 들을 때보다 덜 자연스러웠다(사용자 확인). 배경 일꾼에서만 부른다."""
    src, dst = int(src), int(dst)
    if src == dst or not pcm or src <= 0 or dst <= 0:
        return pcm
    import math
    import numpy as np
    g = math.gcd(src, dst)
    p, q = dst // g, src // g
    x = np.frombuffer(pcm, "<i2").astype(np.float32)
    n_out = (len(x) * p) // q
    fc = 0.47 * min(src, dst) / src                  # 자름 주파수(입력 표본당 주기) — 낮은 쪽 나이퀴스트의 94%
    ks = np.arange(-half + 1, half + 1)
    d = ks[None, :] - (np.arange(p) / p)[:, None]    # [위상, 탭] 입력 표본과 출력 시각의 거리
    beta = 7.86
    win = np.i0(beta * np.sqrt(np.clip(1.0 - (d / half) ** 2, 0.0, 1.0))) / np.i0(beta)
    h = (2 * fc * np.sinc(2 * fc * d) * win).astype(np.float32)
    h /= h.sum(axis=1, keepdims=True)
    xp = np.concatenate([np.zeros(half, np.float32), x, np.zeros(half + 1, np.float32)])
    out = np.empty(n_out, np.float32)
    B = 16384
    for a0 in range(0, n_out, B):
        n = np.arange(a0, min(n_out, a0 + B), dtype=np.int64)
        pos = n * q
        i0, ph = pos // p, pos % p
        idx = i0[:, None] + ks[None, :] + half
        out[a0:a0 + len(n)] = np.einsum("ij,ij->i", xp[idx], h[ph])
    return np.clip(np.rint(out), -32768, 32767).astype("<i2").tobytes()


def device_rate() -> int:
    """기본 재생 장치가 원하는 표본률(메인 스레드에서). 읽지 못하면 SAMPLE_RATE(종전과 같음)."""
    try:
        from PyQt6.QtMultimedia import QMediaDevices
        r = int(QMediaDevices.defaultAudioOutput().preferredFormat().sampleRate())
        return r if 8000 <= r <= 192000 else SAMPLE_RATE
    except Exception:
        return SAMPLE_RATE


# ── 앞단 ──────────────────────────────────────────────────────────

def pieces_for(text: str, normalize: bool | None = None, split_lang: bool | None = None) -> list:
    """자연 음성에 넘길 조각 [(글, 'ko'|'en')] — 앞단 규칙. 261108-28: 설정 '숫자·단위 풀어 읽기'·'긴 영어 구절은 영어로'
    (`tts_voice.normalize`·`split_lang`)로 고른다 — None 이면 기본(NEURAL_NORMALIZE·NEURAL_SPLIT_LANG)."""
    from viewer.study import tts_text
    if not (text or "").strip():
        return []
    norm = NEURAL_NORMALIZE if normalize is None else bool(normalize)
    split = NEURAL_SPLIT_LANG if split_lang is None else bool(split_lang)
    if split:
        ps = tts_text.reading_pieces(text)
        out = [(sp.text if norm else sp.display, lg) for sp, lg in ps]
    else:
        lg = tts_text.base_lang(text)
        out = [(tts_text.normalize(text, lg).text if norm else text, lg)]
    if not norm:
        # 261211-12(SOT §1.8 의 6 ★, 사용자 결정 '꺼도 한글 수사'): 풀어 읽기를 꺼도 한국어 조각의 숫자는 한글 수사 —
        #   단위·날짜·범위 풀기만 하지 않는다(종전 끄면 숫자가 엔진에 그대로 갔다)
        out = [(tts_text.ko_numbers(t, start=(k == 0)) if lg == "ko" else t, lg) for k, (t, lg) in enumerate(out)]
    # 261210-8(SOT §1.10 '★ 한국어 목소리 앞단'): 한국어 조각의 약어·기호를 소리 낼 말로(자연 음성 길에서만 — SAPI 는 그대로)
    out = [(tts_text.neural_ko_fix(t) if lg == "ko" else t, lg) for t, lg in out]
    # 261211-18(SOT §1.14 1단계): 엔진이 모르는 글자는 말로 바꾸거나 지운다.
    #   2단계(긴 조각을 쉼표에서 나눔)는 뺐다 — 조각마다 끝 억양·끊김이 붙어 더 이상하게 읽었고(사용자 보고), 삼킴도 잡음 안에서만 줄었다
    known = _engine_known_or_none()
    out = [(tts_text.engine_safe(t, known, lg), lg) for t, lg in out]
    return [(t.strip(), lg) for t, lg in out if t.strip()]


_KNOWN = []


def engine_known():
    """엔진 글자표(unicode_indexer.bin — 코드포인트마다 번호, -1 = 모름)로 '이 글자를 아나' 함수. 모델이 없으면 예외."""
    if not _KNOWN:
        import numpy as np
        idx = np.frombuffer((model_dir() / "unicode_indexer.bin").read_bytes(), np.int32)
        _KNOWN.append(lambda c, _i=idx: ord(c) < len(_i) and _i[ord(c)] >= 0)
    return _KNOWN[0]


def _engine_known_or_none():
    try:
        return engine_known()
    except Exception:
        return None


_CLAUSE = re.compile(r"[,，;:、]\s+")


def split_first(text: str, limit: int = FIRST_PIECE_MAX_CHARS) -> list:
    """첫 문장이 길면 limit 안의 마지막 쉼표(절 끝)에서 둘로 — 앞 조각이 먼저 소리 난다. 쉼표가 없으면 그대로."""
    if len(text) <= limit:
        return [text]
    cut = None
    for m in _CLAUSE.finditer(text):
        if m.start() + 1 <= limit:
            cut = m
        else:
            if cut is None and m.start() + 1 <= limit * 2:
                cut = m
            break
    if cut is None:
        return [text]
    a, b = text[:cut.start() + 1].strip(), text[cut.end():].strip()
    return [x for x in (a, b) if x]


# ── 배경 합성 일꾼 ─────────────────────────────────────────────────

def _make_worker_classes():
    from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot, QTimer

    class _SynthWorker(QObject):
        """전용 QThread 안에서만 산다. request → ready(key, pcm, 세대) / failed(key, 글)."""
        ready = pyqtSignal(object, bytes, int)
        failed = pyqtSignal(object, str)
        loaded = pyqtSignal(bool, str)
        dropped = pyqtSignal(object, int)

        def __init__(self, synth_factory, gen_box=None):
            super().__init__()
            self._factory = synth_factory
            self._synth = None
            self._idle = None
            self._gen = gen_box if gen_box is not None else [0]   # 읽는 쪽이 멈출 때 올리는 세대(목록 하나 — 스레드 사이 읽기만)
            self._recent = []                 # [(key, pcm)] 방금 만든 것 — RECENT_MAX 개

        def _get(self):
            if self._synth is None:
                self._synth = self._factory()
            return self._synth

        def _touch(self):
            if self._idle is None:
                self._idle = QTimer(self)
                self._idle.setSingleShot(True)
                self._idle.timeout.connect(self._unload)
            self._idle.start(int(IDLE_UNLOAD_S * 1000))

        @pyqtSlot()
        def warm(self):
            try:
                self._get().load()
                self.loaded.emit(True, "")
            except Exception as e:
                self.loaded.emit(False, str(e))
            self._touch()

        @pyqtSlot(object)
        def request(self, job):
            key, text, lang, sid, steps, speed, gen, rate = job
            if gen != self._gen[0]:
                # 261205-45(영상·음성 SOT §1.3): 멈춤·쪽 넘김 전에 넣은 요청 — 합성하지 않고 버린다.
                #   종전엔 차례대로 다 합성해, 쪽을 여러 번 넘기면 새 쪽 첫 문장이 버린 쪽 문장들 뒤에서 기다렸다.
                self.dropped.emit(key, gen)
                return
            hit = next((p for k, p in self._recent if k == key), None)
            if hit is not None:               # 261205-57: 지난 세대에 만든 같은 글 — 다시 합성하지 않는다
                self.ready.emit(key, hit, gen)
                return
            try:
                syn = self._get()
                pcm = syn.generate(text, lang, sid, steps, speed)
                # 261211-23(SOT §1.15): 재생 장치 표본률로 — 배경에서 미리(메인·재생 펌프는 손대지 않는다)
                pcm = resample_int16(pcm, int(getattr(syn, "sample_rate", SAMPLE_RATE) or SAMPLE_RATE), rate)
                self._recent = ([(key, pcm)] + [x for x in self._recent if x[0] != key])[:RECENT_MAX]
                self.ready.emit(key, pcm, gen)
            except Exception as e:
                self.failed.emit(key, str(e))
            self._touch()

        @pyqtSlot()
        def _unload(self):
            self._recent = []
            if self._synth is not None:
                self._synth.unload()

    return _SynthWorker


def _make_player_class():
    from PyQt6.QtCore import QObject, QTimer, pyqtSignal

    class _PcmPlayer(QObject):
        """QAudioSink(밀어 넣기) — 메인 스레드. 바이트만 넣고 30ms 마다 장치 빈자리만큼 써 준다."""
        error = pyqtSignal(str)

        def __init__(self, parent=None, rate=SAMPLE_RATE):
            super().__init__(parent)
            self._rate = rate
            self._buf = bytearray()
            self._written = 0
            self._sink = None
            self._dev = None
            self._t = QTimer(self)
            self._t.setInterval(30)
            self._t.timeout.connect(self._pump)

        def _open(self):
            from PyQt6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
            fmt = QAudioFormat()
            fmt.setSampleRate(self._rate)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self._sink = QAudioSink(QMediaDevices.defaultAudioOutput(), fmt, self)
            self._sink.setBufferSize(int(self._rate * 2 * PLAYER_BUFFER_MS / 1000))   # 261210-6 — start() 앞에서만 먹는다
            self._dev = self._sink.start()
            self._written = 0

        def feed(self, pcm: bytes):
            if not pcm:
                return
            if self._sink is None:
                try:
                    self._open()
                except Exception as e:
                    self.error.emit(str(e))
                    return
            self._buf += pcm
            if not self._t.isActive():
                self._t.start()
            self._pump()

        def _pump(self):
            if self._sink is None or self._dev is None:
                return
            if self._buf:
                free = max(0, int(self._sink.bytesFree()))
                n = min(len(self._buf), free)
                n -= n % 2
                if n > 0:
                    chunk = bytes(self._buf[:n])
                    w = int(self._dev.write(chunk))
                    if w > 0:
                        del self._buf[:w]
                        self._written += w
                        # 261210-10(영상·음성 SOT §2.1 ⑧): 녹화 중이면 이 소리를 녹화에 — 스피커로 나갈 시각 = 지금 + 장치 안에 이미 쌓인 양
                        from viewer import voice_tap
                        if voice_tap.active():
                            queued = max(0, int(self._sink.bufferSize()) - free)
                            voice_tap.add(time.monotonic() + queued / float(self._rate * 2), chunk[:w], self._rate)

        def played_s(self) -> float:
            if self._sink is None:
                return 0.0
            return self._sink.processedUSecs() / 1e6

        def written_s(self) -> float:
            return (self._written + len(self._buf)) / float(self._rate * 2)

        def busy(self) -> bool:
            """아직 소리가 남았나 — 넣은 것이 다 재생됐는지(장치 지연 50ms 여유)."""
            if self._sink is None:
                return False
            if self._buf:
                return True
            return self.played_s() + 0.05 < self.written_s()

        def stop(self):
            self._t.stop()
            self._buf = bytearray()
            if self._sink is not None:
                from viewer import voice_tap
                voice_tap.cut(time.monotonic())      # 261210-10: 장치 안에 남아 나가지 않은 소리는 녹화에서도 뺀다
                try:
                    self._sink.stop()
                except Exception:
                    pass
            self._sink = None
            self._dev = None
            self._written = 0

    return _PcmPlayer


# ── 화면 읽기용 — SAPI `TTS` 와 같은 모양 ──────────────────────────────

from PyQt6.QtCore import QObject as _QObject


class NeuralReader(_QObject):
    """`ReadAloud` 가 쓰는 SAPI 모양(available·speak_reading·is_speaking·saw_speaking·stop·set_rate·word_span) +
    `prefetch(글들)`·`warm_up()`. 메인 스레드 객체 — 합성은 `_SynthWorker`(QThread) 에, 재생은 `_PcmPlayer`."""

    def __init__(self, parent=None, *, sid: int = 0, quality: str = "fast",
                 synth_factory=None, player_factory=None):
        super().__init__(parent)          # QObject — 배경 일꾼의 신호가 메인 스레드로(대기열 연결) 오게
        self.sid = int(sid)
        self.steps = STEPS.get(quality, STEPS["fast"])
        self.normalize = NEURAL_NORMALIZE      # 설정 '숫자·단위 풀어 읽기'
        self.split_lang = NEURAL_SPLIT_LANG    # 설정 '긴 영어 구절은 영어로'
        self.speed = 1.0
        self._synth_factory = synth_factory or (lambda: Synth())
        self._player_factory = player_factory
        self._thread = None
        self._worker = None
        self._player = None
        self._cache = {}              # key -> pcm
        self._order = []
        self._pending = {}            # 요청했고 아직 안 온 key -> 요청한 세대
        self._queue = []              # 지금 문장의 조각 key 들(차례)
        self._fed = 0                 # _queue 에서 플레이어에 넣은 수
        self._gen = [0]               # 세대 — stop() 이 올린다, 일꾼은 지난 세대 요청을 버린다(261205-45)
        self._first = True            # 읽기 시작 뒤 첫 문장인가(첫 조각 짧게)
        self._cur_text = ""
        self._t0 = 0.0
        self.failed_msg = ""
        self._failed = False
        self._out_rate = 0            # 261211-23: 재생 표본률(첫 요청 때 장치에서 한 번 읽음)

    # --- 상태 ---
    def available(self) -> bool:
        return engine_importable() and model_ready() and not self._failed

    def configure(self, sid: int, quality: str, normalize: bool = NEURAL_NORMALIZE, split_lang: bool = NEURAL_SPLIT_LANG):
        new = (int(sid), STEPS.get(quality, STEPS["fast"]), bool(normalize), bool(split_lang))
        if new != (self.sid, self.steps, self.normalize, self.split_lang):
            self.sid, self.steps, self.normalize, self.split_lang = new
            self._cache.clear(); self._order.clear()

    def set_rate(self, rate: int):
        sp = rate_to_speed(rate)
        if sp != self.speed:
            self.speed = sp
            self._cache.clear(); self._order.clear()

    def set_voice_name(self, name):
        pass                            # 화자는 설정 '목소리 1~10'(sid) — SAPI 성우 이름은 쓰지 않는다

    # --- 배경 일꾼 ---
    def _ensure_thread(self):
        if self._worker is not None:
            return
        from PyQt6.QtCore import QThread
        W = _make_worker_classes()
        self._thread = QThread()
        self._thread.setObjectName("polypdf-neural-tts")
        self._worker = W(self._synth_factory, self._gen)
        self._worker.moveToThread(self._thread)
        try:                                   # 앱이 끝날 때 일꾼 스레드를 멈춘다(돌던 QThread 소멸 충돌 방지)
            from PyQt6.QtCore import QCoreApplication
            QCoreApplication.instance().aboutToQuit.connect(self.shutdown)
        except Exception:
            pass
        self._worker.ready.connect(self._on_ready)
        self._worker.failed.connect(self._on_failed)
        self._worker.dropped.connect(self._on_dropped)
        self._thread.start()

    def warm_up(self):
        """모델을 배경에서 미리 싣는다(읽기를 누른 때 — 앱이 켜질 때가 아니다)."""
        self._ensure_thread()
        from PyQt6.QtCore import QMetaObject, Qt
        QMetaObject.invokeMethod(self._worker, "warm", Qt.ConnectionType.QueuedConnection)

    def _rate(self):
        if not self._out_rate:
            # 261211-23(SOT §1.15) — 메인 스레드에서 한 번. 바깥에서 준 재생기(player_factory)는 표본률을 받지 않으니 엔진 표본률 그대로
            self._out_rate = SAMPLE_RATE if self._player_factory is not None else device_rate()
        return self._out_rate

    def _key(self, text, lang, sid=None):
        return (text, lang, self.sid if sid is None else int(sid), self.steps, self.speed, self._rate())

    def _request(self, text, lang, sid=None):
        k = self._key(text, lang, sid)
        if k in self._cache or k in self._pending:
            return k
        self._ensure_thread()
        g = self._gen[0]
        self._pending[k] = g
        from PyQt6.QtCore import QMetaObject, Qt, Q_ARG
        QMetaObject.invokeMethod(self._worker, "request", Qt.ConnectionType.QueuedConnection,
                                 Q_ARG(object, (k, text, lang, k[2], self.steps, self.speed, g, k[5])))
        return k

    def _on_dropped(self, key, gen):
        """일꾼이 지난 세대 요청을 버렸다 — 그 세대 표만 지운다(같은 글을 새 세대로 다시 청했으면 그대로 둔다)."""
        if self._pending.get(key) == gen:
            self._pending.pop(key, None)

    def _on_ready(self, key, pcm, gen=None):
        # 261205-57(영상·음성 SOT §1.3 표, 점검 261205-47 L7): 지난 세대 조각이 늦게 와도 새 세대가 다시 청한 표는 그대로,
        #   같은 글은 차례(_order)에 한 번만 — 종전엔 표를 지워 같은 글을 또 청했고 키가 두 번 들어가 상한이 어긋났다.
        if gen is None or self._pending.get(key) == gen:
            self._pending.pop(key, None)
        self._cache[key] = pcm
        if key in self._order:
            self._order.remove(key)
        self._order.append(key)
        # 261211-35(SOT §1.10 표, 점검 261211-33 K6): 넘치면 오래된 것부터 지우되 대기열에 든 조각은 차례에도 남긴다 —
        #   종전에는 차례에서만 빼고 캐시에 두어 다시는 지워지지 않는 조각(고아 키)이 쌓였다
        excess = len(self._order) - CACHE_MAX
        if excess > 0:
            keep = []
            for old in self._order:
                if excess > 0 and old not in self._queue:
                    self._cache.pop(old, None)
                    excess -= 1
                else:
                    keep.append(old)
            self._order = keep
        self._feed()

    def _on_failed(self, key, msg):
        self._pending.pop(key, None)
        self.failed_msg = msg
        self._failed = True             # 이번 실행에서는 자연 음성을 끈다 — 부르는 쪽이 SAPI 로(tts_engine)
        self._queue = []
        if self._player is not None:
            self._player.stop()

    def _get_player(self):
        if self._player is None:
            if self._player_factory is not None:
                self._player = self._player_factory()
            else:
                P = _make_player_class()
                self._player = P(None, self._rate())    # 261211-23: 장치 표본률로 연다(조각도 그 표본률)
        return self._player

    def _feed(self):
        """지금 문장 조각을 차례대로 — 앞 조각이 와야 뒤 조각을 넣는다."""
        while self._fed < len(self._queue):
            k = self._queue[self._fed]
            pcm = self._cache.get(k)
            if pcm is None:
                return
            if self._fed == 0:
                self._t0 = time.time()
            self._get_player().feed(pcm)
            self._fed += 1

    # --- SAPI 모양 ---
    def speak_reading(self, text: str, sid: int | None = None) -> bool:
        """sid 를 주면 그 목소리로(환경설정 미리 듣기 — 읽기 목소리는 그대로, 261108-33)."""
        if not (text or "").strip() or not self.available():
            return False
        if self._player is not None and self._player.busy():
            self._player.stop()           # 아직 소리 나는 앞 문장을 끊는다(SAPI 의 PURGE 와 같다 — 찍은 곳부터 읽기 등)
        self._cur_text = text
        ps = pieces_for(text, self.normalize, self.split_lang)
        if self._first and ps:
            t0, lg0 = ps[0]
            ps = [(x, lg0) for x in split_first(t0)] + ps[1:]
        self._first = False
        self._queue = [self._request(t, lg, sid) for t, lg in ps]
        self._fed = 0
        self._feed()
        return bool(self._queue)

    def speak(self, text: str, lang: str = "kor", *, queue: bool = False) -> bool:
        return self.speak_reading(text)

    def prefetch(self, texts):
        """다음 문장들을 미리 합성(최대 PREFETCH 개)."""
        if not self.available():
            return
        for t in list(texts or [])[:PREFETCH]:
            for x, lg in pieces_for(t, self.normalize, self.split_lang):
                self._request(x, lg)

    def is_speaking(self) -> bool:
        if self._fed < len(self._queue):
            return True                 # 아직 합성 중(또는 앞 조각 재생 중)
        return bool(self._player is not None and self._player.busy())

    def saw_speaking(self) -> bool:
        return True

    def word_span(self):
        """칠할 자리 추정 — 문장 안 글자 비례(엔진이 낱말 시각을 주지 않는다)."""
        if not self._cur_text or self._player is None:
            return None
        tot = max(0.01, self._player.written_s())
        f = max(0.0, min(1.0, self._player.played_s() / tot))
        return (int(f * max(0, len(self._cur_text) - 1)), 1)

    def stop(self):
        """멈춤·건너뛰기 — 대기열과 재생을 버린다. 일꾼에 쌓인 요청도 버린다(세대를 올린다 — 261205-45,
        영상·음성 SOT §1.3). 만들던 합성 하나는 끝나면 캐시에만 들어간다."""
        self._gen[0] += 1
        self._pending.clear()         # 지난 세대 요청은 버려진다 — 같은 글을 다시 청하면 새로 넣는다
        self._queue = []
        self._fed = 0
        self._first = True
        self._cur_text = ""
        if self._player is not None:
            self._player.stop()

    def shutdown(self):
        self.stop()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)
        self._thread = self._worker = None


def synth_once_in_thread(texts_langs, sid=0, steps=None, speed=1.0, mdir=None):
    """검사·mp3 용 — 지금 스레드(배경이어야 한다)에서 차례로 합성해 PCM 들을 돌려준다."""
    s = Synth(mdir)
    steps = STEPS["fast"] if steps is None else steps     # 261210-6: 기본 단계는 STEPS 한 곳
    return [s.generate(t, lg, sid, steps, speed) for t, lg in texts_langs]

