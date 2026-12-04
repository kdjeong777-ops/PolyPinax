# -*- coding: utf-8 -*-
"""수식 OCR — 그림 속 수식을 찾아 LaTeX 로 읽는다 (단어학습 SOT §14.26, 261202-3).

- 엔진: Pix2Text 두 모델(MIT, ONNX) — 위치 찾기 MFD + 인식 MFR, onnxruntime(CPU).
- **자식 프로세스에서만**(`--math-server`) — onnxruntime 이 자연 음성(sherpa-onnx)과 같은 이름의 다른 판 DLL 이라 이 프로세스에 싣지 않는다.
  자식은 묶음(여러 쪽) 동안 살아 있고 `IDLE_S` 쉬면 끝난다(`kiwi_space` 와 같은 대화 꼴, 응답성 SOT §4.4 `math-server` 행).
- `read(img)` → `[{"box": [x0,y0,x1,y1] px, "latex", "score", "cls"}]` 또는 None(못 씀 — 부르는 쪽은 Tesseract 만).
- `apply(img, res, dpi)` — `ocr.build_page` 가 부른다: 수식을 찾아 그 자리를 가린 그림으로 Tesseract 를 읽게 하고(부르는 쪽),
  수식을 낱말 하나씩(`surface` = 한 줄 글, `lemma` = `math:` + LaTeX)으로 넣는다.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

SERVER_ARG = "--math-server"
KEY_ENV = "POLYPDF_MATH_KEY"
LEMMA_PREFIX = "math:"          # 저장 OCR 낱말 중 수식 표시(단어학습 SOT §14.26 '저장')

# ── 상수 — 값의 원본은 단어학습 SOT §14.B ──
MFD_GRID = (2, 2)
MFD_OVERLAP = 0.08
MFD_SIZE = 1024
MFD_CONF = 0.25
MFD_IOU = 0.45
MFD_DUP = 0.5
MFR_SIZE = 384
MFR_MAX_TOKENS = 256
MFR_PAD = 2
MATH_THREADS = 4               # 자식의 onnxruntime 스레드 상한 — 실제 수는 `math_threads()`(논리 코어 넷에 하나, 261204-3)
IDLE_S = 60.0
READY_WAIT_S = 60.0             # 자식이 모델을 싣기까지(설치본 찬 시작 + 백신 검사 여유)
CALL_TIMEOUT_S = 180.0          # 쪽 하나(수식 많은 쪽 수십 초)
CANCEL_POLL_S = 0.5             # 쪽을 기다리는 동안 취소를 묻는 간격(261204-3)
ENABLED = True                  # 검사가 끈다

# ── 모델 묶음(릴리스 SOT §14.5 U16 '수식 OCR 모델') — make_math_bundle.py 가 알린 값 ──
MATH_ARCHIVE = "polypdf-mathocr-pix2text-20240618.zip"
MATH_SHA256 = "5d0908bde1a78c92581e4d21db67231e806dfcc0749de1e7f71fb3f568bd2a2d"   # make_math_bundle.py 가 알린 값(2026-12-02)
MATH_BYTES = 148303958
NOTICE = "NOTICE-PIX2TEXT.txt"
MODEL_FILES = ("mfd/mfd-v20240618.onnx", "mfr/encoder_model.onnx", "mfr/decoder_model.onnx", "mfr/tokenizer.json")
ENGINE_NAME = "Pix2Text MFD·MFR (MIT) · onnxruntime"


def math_dir() -> Path:
    from viewer.updater import install_dir
    return install_dir() / "mathocr"


def models_ready(d: Path | None = None) -> bool:
    d = Path(d) if d is not None else math_dir()
    try:
        return all((d / n).is_file() for n in MODEL_FILES)
    except OSError:
        return False


def engine_importable() -> bool:
    """onnxruntime 이 있는가 — 싣지 않고 찾기만."""
    import importlib.util
    try:
        return importlib.util.find_spec("onnxruntime") is not None
    except Exception:
        return False


def available() -> bool:
    return bool(ENABLED) and models_ready() and engine_importable()


def math_threads() -> int:
    """자식의 onnxruntime 스레드 수 — `MATH_THREADS` 를 넘지 않고, 논리 코어 넷에 하나(일괄 OCR 의 `batch_parallel()` 과 같은
    'CPU 약 4분의 1', 단어학습 SOT §14.B, 261204-3)."""
    return max(1, min(MATH_THREADS, (os.cpu_count() or 1) // 4))


_tl = threading.local()


class cancel_check:
    """`with cancel_check(cancelled):` — 이 스레드의 `read` 가 쪽을 기다리는 동안 `CANCEL_POLL_S` 마다 `cancelled()` 를 묻는다.
    참이면 자식을 끝내고 None(부르는 쪽은 다음 쪽 앞에서 멈춘다). 부르는 쪽 인자를 늘리지 않으려고 스레드에 건다(261204-3)."""

    def __init__(self, fn):
        self.fn = fn
        self.prev = None

    def __enter__(self):
        self.prev = getattr(_tl, "cancelled", None)
        _tl.cancelled = self.fn
        return self

    def __exit__(self, *exc):
        _tl.cancelled = self.prev
        return False


class _Cancelled(Exception):
    pass


# ════════════════════════════════════ 자식(엔진) ════════════════════════════════════
class _Engine:
    def __init__(self, d: Path):
        import json
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = math_threads()
        prov = ["CPUExecutionProvider"]
        self.mfd = ort.InferenceSession(str(d / "mfd" / "mfd-v20240618.onnx"), so, providers=prov)
        self.enc = ort.InferenceSession(str(d / "mfr" / "encoder_model.onnx"), so, providers=prov)
        self.dec = ort.InferenceSession(str(d / "mfr" / "decoder_model.onnx"), so, providers=prov)
        tok = json.loads((d / "mfr" / "tokenizer.json").read_text(encoding="utf-8"))
        self.id2t = {v: k for k, v in tok["model"]["vocab"].items()}
        self.u2b = _bytes_map()

    # 위치 찾기 — 글자 띠 맞춤(letterbox) 뒤 YOLO 꼴 [cx,cy,w,h,cls…]
    def _detect(self, img):
        import numpy as np
        from PIL import Image
        size = MFD_SIZE
        w, h = img.size
        r = size / max(w, h)
        nw, nh = max(1, int(round(w * r))), max(1, int(round(h * r)))
        canvas = Image.new("RGB", (size, size), (114, 114, 114))
        canvas.paste(img.convert("RGB").resize((nw, nh), Image.BILINEAR), ((size - nw) // 2, (size - nh) // 2))
        x = np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
        out = self.mfd.run(None, {"images": x})[0][0].T
        sc = out[:, 4:]
        cls, s = sc.argmax(1), sc.max(1)
        keep = s > MFD_CONF
        b, s, cls = out[keep, :4], s[keep], cls[keep]
        dx, dy = (size - nw) / 2, (size - nh) / 2
        boxes = np.stack([(b[:, 0] - b[:, 2] / 2 - dx) / r, (b[:, 1] - b[:, 3] / 2 - dy) / r,
                          (b[:, 0] + b[:, 2] / 2 - dx) / r, (b[:, 1] + b[:, 3] / 2 - dy) / r], 1) if len(b) else b
        order = s.argsort()[::-1]
        res = []
        while order.size:
            i = order[0]
            res.append(i)
            rest = order[1:]
            xx1 = np.maximum(boxes[i, 0], boxes[rest, 0]); yy1 = np.maximum(boxes[i, 1], boxes[rest, 1])
            xx2 = np.minimum(boxes[i, 2], boxes[rest, 2]); yy2 = np.minimum(boxes[i, 3], boxes[rest, 3])
            inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
            a = (boxes[i, 2] - boxes[i, 0]) * (boxes[i, 3] - boxes[i, 1])
            bb = (boxes[rest, 2] - boxes[rest, 0]) * (boxes[rest, 3] - boxes[rest, 1])
            order = rest[inter / (a + bb - inter + 1e-9) < MFD_IOU]
        return [(boxes[i].tolist(), float(s[i]), int(cls[i])) for i in res]

    def detect(self, img):
        """쪽을 `MFD_GRID` 로 나눠(겹치게) 찾고 합친다 — 한 장으로 줄이면 작은 수식이 사라진다(§14.B)."""
        W, H = img.size
        gx, gy = MFD_GRID
        tw, th = W / gx, H / gy
        allb = []
        for iy in range(gy):
            for ix in range(gx):
                x0 = max(0, int(ix * tw - MFD_OVERLAP * tw)); y0 = max(0, int(iy * th - MFD_OVERLAP * th))
                x1 = min(W, int((ix + 1) * tw + MFD_OVERLAP * tw)); y1 = min(H, int((iy + 1) * th + MFD_OVERLAP * th))
                for b, sc, c in self._detect(img.crop((x0, y0, x1, y1))):
                    allb.append(([b[0] + x0, b[1] + y0, b[2] + x0, b[3] + y0], sc, c))
        allb.sort(key=lambda t: -t[1])
        out = []
        for b, sc, c in allb:
            dup = False
            for o, _s, _c in out:
                ix = max(0.0, min(b[2], o[2]) - max(b[0], o[0])); iy = max(0.0, min(b[3], o[3]) - max(b[1], o[1]))
                a = (b[2] - b[0]) * (b[3] - b[1]); oa = (o[2] - o[0]) * (o[3] - o[1])
                if ix * iy > MFD_DUP * max(1e-6, min(a, oa)):
                    dup = True
                    break
            if not dup:
                out.append(([max(0.0, b[0]), max(0.0, b[1]), min(W, b[2]), min(H, b[3])], sc, c))
        return out

    def recognize(self, crop) -> str:
        import numpy as np
        from PIL import Image
        im = crop.convert("RGB").resize((MFR_SIZE, MFR_SIZE), Image.BICUBIC)
        x = ((np.asarray(im, dtype=np.float32) / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)[None]
        hs = self.enc.run(None, {"pixel_values": x})[0]
        ids = [2]
        for _ in range(MFR_MAX_TOKENS):
            lg = self.dec.run(None, {"input_ids": np.array([ids], dtype=np.int64), "encoder_hidden_states": hs})[0]
            n = int(lg[0, -1].argmax())
            if n == 2:
                break
            ids.append(n)
        s = "".join(self.id2t.get(i, "") for i in ids[1:] if i > 4)
        return bytes(self.u2b.get(ch, 32) for ch in s).decode("utf-8", "replace").strip()

    def page(self, img) -> list:
        out = []
        # 쪽 전체를 한 번 훑어 수식 후보가 하나도 없으면 나눠 찾기를 건너뛴다 — 수식 없는 쪽은 약 0.6초만 더 든다(§14.26 '시간')
        if not self._detect(img):
            return out
        for b, sc, c in self.detect(img):
            crop = img.crop((int(b[0]) - MFR_PAD, int(b[1]) - MFR_PAD, int(b[2]) + MFR_PAD, int(b[3]) + MFR_PAD))
            try:
                latex = self.recognize(crop)
            except Exception:
                continue
            if latex.strip():
                out.append({"box": [float(v) for v in b], "latex": latex, "score": sc, "cls": c})
        return out


def _bytes_map() -> dict:
    """BPE 바이트 글자 → 바이트(GPT-2 꼴 ByteLevel)."""
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b); cs.append(256 + n); n += 1
    return {chr(c): b for b, c in zip(bs, cs)}


def serve(address: str) -> None:
    """자식 — 모델을 싣고 'ready', 그다음 쪽 그림(PNG 바이트)을 받을 때마다 수식 목록을 돌려준다. 부모 쪽 파이프가 닫히면 끝난다."""
    from multiprocessing.connection import Client
    key = bytes.fromhex(os.environ.get(KEY_ENV, ""))
    conn = Client(address, family="AF_PIPE", authkey=key)
    try:
        eng = _Engine(Path(os.environ.get("POLYPDF_MATH_DIR") or math_dir()))
    except Exception as e:                                   # noqa: BLE001
        try:
            conn.send(("error", repr(e)))
        except Exception:
            pass
        return
    conn.send("ready")
    import io
    from PIL import Image
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            return
        if not isinstance(msg, tuple) or not msg or msg[0] != "page":
            return
        try:
            img = Image.open(io.BytesIO(msg[1]))
            img.load()
            conn.send(("ok", eng.page(img)))
        except (EOFError, OSError):
            return
        except Exception as e:                               # noqa: BLE001
            try:
                conn.send(("error", repr(e)))
            except Exception:
                return


# ════════════════════════════════════ 부모(묻기) ════════════════════════════════════
_lock = threading.Lock()
_state = {"conn": None, "proc": None, "last": 0.0, "bad": False}


def _command(address: str) -> list:
    if getattr(sys, "frozen", False):
        return [sys.executable, SERVER_ARG, address]
    main_py = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return [sys.executable, main_py, SERVER_ARG, address]


def _boot() -> bool:
    """자식을 띄워 모델이 실리기까지 기다린다(부르는 배경 스레드에서)."""
    from multiprocessing.connection import Listener
    try:
        key = os.urandom(16)
        listener = Listener(family="AF_PIPE", authkey=key)
        env = dict(os.environ)
        env[KEY_ENV] = key.hex()
        env["POLYPDF_MATH_DIR"] = str(math_dir())
        proc = subprocess.Popen(
            _command(listener.address), env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | 0x00004000)   # BELOW_NORMAL
    except Exception:
        return False
    from viewer.child_job import attach
    attach(proc)
    box = {}

    def _accept():
        try:
            c = listener.accept()
            box["conn"] = c
            box["msg"] = c.recv()
        except Exception as e:                               # noqa: BLE001
            box["err"] = e
    th = threading.Thread(target=_accept, name="math-ocr-accept", daemon=True)
    th.start()
    t0 = time.monotonic()
    while th.is_alive() and proc.poll() is None and time.monotonic() - t0 < READY_WAIT_S:
        th.join(0.1)
    try:
        listener.close()
    except Exception:
        pass
    if box.get("msg") != "ready":
        try:
            proc.kill()
        except Exception:
            pass
        return False
    _state.update(conn=box["conn"], proc=proc, last=time.monotonic())
    threading.Thread(target=_idle_loop, args=(proc,), name="math-ocr-idle", daemon=True).start()
    return True


def _retire() -> None:
    conn, proc = _state["conn"], _state["proc"]
    _state.update(conn=None, proc=None)
    if conn is not None:
        try:
            conn.close()                                     # 자식은 파이프가 닫히면 스스로 끝난다
        except Exception:
            pass
    if proc is not None:
        try:
            proc.wait(5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def _idle_loop(proc) -> None:
    while _state.get("proc") is proc:
        time.sleep(min(10.0, IDLE_S / 3))
        if _state.get("proc") is not proc:
            return
        if time.monotonic() - _state["last"] >= IDLE_S and _lock.acquire(blocking=False):
            try:
                if _state.get("proc") is proc:
                    _retire()
            finally:
                _lock.release()
            return


def close() -> None:
    """자식을 끝낸다(검사·앱 종료) — 다음 `read` 가 다시 띄운다."""
    with _lock:
        _retire()


def read(img):
    """그림(PIL) 속 수식 → 목록, 못 쓰면 None. **배경 스레드에서만** 부른다(쪽당 수 초 ~ 수십 초)."""
    if not available() or _state["bad"]:
        return None
    import io
    with _lock:
        if _state["conn"] is None and not _boot():
            _state["bad"] = True                             # 이 실행에서는 다시 띄우지 않는다(조용히 Tesseract 만)
            return None
        conn = _state["conn"]
        try:
            buf = io.BytesIO()
            img.save(buf, "PNG")
            _state["last"] = time.monotonic()
            conn.send(("page", buf.getvalue()))
            ask = getattr(_tl, "cancelled", None)
            end = time.monotonic() + CALL_TIMEOUT_S
            while not conn.poll(CANCEL_POLL_S):      # 261204-3: 짧게 끊어 기다리며 [중단] 을 묻는다(종전 180초 통째)
                if ask is not None and ask():
                    raise _Cancelled()
                if time.monotonic() >= end:
                    raise TimeoutError("math-ocr")
            kind, data = conn.recv()
            _state["last"] = time.monotonic()
        except Exception:
            _retire()
            return None
    return data if kind == "ok" else None


# ════════════════════════════════════ OCR 에 넣기 ════════════════════════════════════
MASK_PAD = 2


def mask(img, formulas):
    """수식 자리를 흰색으로 가린 그림 — Tesseract 가 수식을 잡글로 읽지 않게(§14.26 ④)."""
    if not formulas:
        return img
    from PIL import ImageDraw
    out = img.copy()
    dr = ImageDraw.Draw(out)
    fill = 255 if out.mode == "L" else (255, 255, 255)
    for f in formulas:
        x0, y0, x1, y1 = f["box"]
        dr.rectangle([x0 - MASK_PAD, y0 - MASK_PAD, x1 + MASK_PAD, y1 + MASK_PAD], fill=fill)
    return out


def words(formulas, dpi: int) -> list:
    """수식 → OCR 낱말(픽셀 좌표) — `surface` 는 한 줄 글, `lemma` 는 `math:` + LaTeX(§14.26 ⑤)."""
    from viewer.convert import math_eq
    out = []
    k = 72.0 / float(dpi or 300)
    for f in formulas or []:
        x0, y0, x1, y1 = f["box"]
        nodes = math_eq.from_latex(f["latex"])
        eq = math_eq.NodeEq(nodes, (x0 * k, y0 * k, x1 * k, y1 * k), size=max(6.0, (y1 - y0) * k * 0.7))
        s = eq.linear()
        if not s.strip():
            continue
        out.append({"surface": s, "lemma": LEMMA_PREFIX + f["latex"], "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "conf": round(100.0 * float(f.get("score", 0.5)), 1)})
    return out


def is_math_word(w) -> bool:
    return str((w or {}).get("lemma") or "").startswith(LEMMA_PREFIX)


def word_latex(w) -> str:
    return str(w.get("lemma") or "")[len(LEMMA_PREFIX):]
