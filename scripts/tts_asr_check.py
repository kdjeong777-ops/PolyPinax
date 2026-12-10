# -*- coding: utf-8 -*-
"""자연 음성 '문장 씹힘' 측정(개발 전용, 영상·음성 SOT §1.10 '씹힘 측정') — 읽기와 같은 길로 합성 → 한국어 음성 인식 → 원문 대조.

읽을 단위는 본문 읽기와 같다(텍스트 창 줄 `text_extract2.panel_rows` → `ReadAloud._units_of_rows`), 합성 앞단은 `neural_tts.pieces_for`.
인식 모델은 **개발 PC 에만** 둔다(설치본·requirements 에 넣지 않는다):
  sherpa-onnx-zipformer-korean-2024-06-24 (k2-fsa/sherpa-onnx GitHub 릴리스 'asr-models', tar.bz2 329,740,690 바이트)
  → 기본 자리 C:\\My\\_devmodels\\asr\\sherpa-onnx-zipformer-korean-2024-06-24 (--model 로 바꿈). sherpa_onnx 는 자연 음성 때문에 이미 있다.
쓰는 법:  .venv\\Scripts\\python.exe scripts\\tts_asr_check.py 문서.pdf --pages 77,41 --steps 6,8 --sids 0,3
보이는 것: 단위마다 '빠진 한글 글자'(인식 결과에서 2글자 이상 연달아 없는 곳). 인식기 자체 오인도 섞이니 **비교**(고치기 전·뒤, 설정 A·B)로 본다.
인식 결과의 아라비아 숫자는 한글 수사로 바꿔 비교한다(인식기가 숫자로 적는 것을 빠짐으로 세지 않게)."""
import argparse, os, re, sys, threading
from difflib import SequenceMatcher

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

DEFAULT_MODEL = r"C:\My\_devmodels\asr\sherpa-onnx-zipformer-korean-2024-06-24"


def hangul(t):
    return re.sub(r"[^가-힣]", "", t or "")


def lost(ref, hyp):
    from viewer.study import tts_text as T
    R, H = hangul(ref), hangul(T.ko_numbers(hyp))
    out = []
    for op, a0, a1, b0, b1 in SequenceMatcher(None, R, H, autojunk=False).get_opcodes():
        if op in ("delete", "replace") and (a1 - a0) - (b1 - b0) >= 2:
            out.append(R[a0:a1])
    return out


def units_of(pdf, page):
    from viewer import text_extract2 as tx
    from viewer.widgets.read_aloud import ReadAloud
    rows, _n = tx.panel_rows(pdf, page, tables="omit_all")
    return [u[0] for u in ReadAloud._units_of_rows(None, rows)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--pages", default="1", help="1부터, 쉼표")
    ap.add_argument("--steps", default="6,8")
    ap.add_argument("--sids", default="0")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    a = ap.parse_args()
    if not os.path.isdir(a.model):
        print("인식 모델이 없습니다: %s (이 도구 머리말의 내려받기 안내)" % a.model)
        return 2
    import numpy as np
    import sherpa_onnx
    from viewer.study import neural_tts as N
    m = a.model
    rec = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=os.path.join(m, "encoder-epoch-99-avg-1.int8.onnx"), decoder=os.path.join(m, "decoder-epoch-99-avg-1.onnx"),
        joiner=os.path.join(m, "joiner-epoch-99-avg-1.int8.onnx"), tokens=os.path.join(m, "tokens.txt"),
        num_threads=4, sample_rate=16000, feature_dim=80, decoding_method="greedy_search")

    def asr(pcm):
        x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        n16 = int(len(x) * 16000 / N.SAMPLE_RATE)
        y = np.interp(np.linspace(0, len(x) - 1, n16), np.arange(len(x)), x).astype(np.float32)
        s = rec.create_stream()
        s.accept_waveform(16000, y)
        rec.decode_stream(s)
        return s.result.text

    rc = [0]

    def run():                                       # 합성은 메인 스레드에서 막혀 있다(응답성 SOT §4.8) — 배경 스레드로
        syn = N.Synth()
        for steps in [int(x) for x in a.steps.split(",")]:
            for sid in [int(x) for x in a.sids.split(",")]:
                tot = n = 0
                for pg in [int(x) - 1 for x in a.pages.split(",")]:
                    for u in units_of(a.pdf, pg):
                        ko = [t for t, lg in N.pieces_for(u) if lg == "ko"]
                        if not ko:
                            continue
                        hyp = asr(b"".join(syn.generate(t, "ko", sid, steps, 1.0) for t in ko))
                        miss = lost(" ".join(ko), hyp)
                        k = sum(len(x) for x in miss)
                        tot += k; n += 1
                        if k:
                            print("p%d steps %d 목소리 %d 빠짐 %2d %s | %s" % (pg + 1, steps, sid + 1, k, miss[:4], u[:40]), flush=True)
                print("== steps %d 목소리 %d: 단위 %d · 빠진 한글 %d" % (steps, sid + 1, n, tot), flush=True)

    th = threading.Thread(target=run)
    th.start(); th.join()
    return rc[0]


if __name__ == "__main__":
    sys.exit(main())
