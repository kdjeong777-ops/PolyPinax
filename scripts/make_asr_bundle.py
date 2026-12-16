"""자막 만들기 음성 인식 모델 묶음 만들기(동영상 보기 SOT §4.16, 릴리스 SOT §14.5 U16 '음성 인식 모델') — 261211-122.

k2-fsa/sherpa-onnx 릴리스 `asr-models` 의 `sherpa-onnx-whisper-small.tar.bz2` 를 푼 폴더에서 int8 세 파일
(`small-encoder.int8.onnx`·`small-decoder.int8.onnx`·`small-tokens.txt`)만 꺼내고, 출처 표시 `NOTICE-WHISPER.txt`(MIT 원문)를
더해 zip 하나(`video_asr.ASR_ARCHIVE`, 무압축)로 묶고 SHA-256·크기를 알린다.
그 값을 `viewer/video_asr.py` 의 `ASR_SHA256`·`ASR_BYTES` 에 넣고, 묶음은 `components` 릴리스에 올린다(사람이, 사용자 확인 뒤).
같은 세 파일을 `<asr 폴더>`(개발 실행의 `public\\asr\\`)에도 둔다.

    python scripts\\make_asr_bundle.py <풀어 둔 sherpa-onnx-whisper-small 폴더> <asr 폴더> <내보낼 폴더>
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

NOTICE_TEXT = """PolyPinax speech recognition model for "Make subtitles" (OpenAI Whisper small, int8 ONNX)

Model: OpenAI Whisper "small" (multilingual), https://github.com/openai/whisper
Converted to ONNX with int8 weight quantization by the k2-fsa/sherpa-onnx project:
  https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models  (sherpa-onnx-whisper-small.tar.bz2)
This bundle holds the unmodified files small-encoder.int8.onnx, small-decoder.int8.onnx and
small-tokens.txt from that archive. No retraining.

Whisper is released under the MIT License:

MIT License

Copyright (c) 2022 OpenAI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Reference: Radford, A. et al. (2022). Robust Speech Recognition via Large-Scale Weak Supervision. arXiv:2212.04356.
"""


def main(argv) -> int:
    from viewer import video_asr as A
    if len(argv) != 3:
        print(__doc__)
        return 2
    src, asr, out = Path(argv[0]), Path(argv[1]), Path(argv[2])
    if not A.model_ready(src):
        print("missing model files in", src)
        return 1
    d = asr / A.MODEL_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    for n in A.MODEL_FILES:
        if not (d / n).is_file() or (d / n).stat().st_size != (src / n).stat().st_size:
            shutil.copy2(src / n, d / n)
    (asr / A.NOTICE).write_text(NOTICE_TEXT, encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    arc = out / A.ASR_ARCHIVE
    with zipfile.ZipFile(arc, "w", compression=zipfile.ZIP_STORED) as zf:   # int8 가중치는 거의 줄지 않는다 — 풀기 빠르게
        zf.write(asr / A.NOTICE, A.NOTICE)
        for n in A.MODEL_FILES:
            zf.write(d / n, "%s/%s" % (A.MODEL_DIRNAME, n))
    h = hashlib.sha256()
    with open(arc, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    print("archive:", arc)
    print("ASR_SHA256 =", h.hexdigest())
    print("ASR_BYTES =", arc.stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
