"""수식 OCR 모델 묶음 만들기(단어학습 SOT §14.26, 릴리스 SOT §14.5 U16) — 261202-3.

모델 폴더 `mathocr\\mfd`(위치 찾기)·`mathocr\\mfr`(인식)과 출처 표시 `NOTICE-PIX2TEXT.txt`(MIT 원문)를 zip 하나
(`math_ocr.MATH_ARCHIVE`)로 묶고 SHA-256·크기를 알린다. 그 값을 `viewer/math_ocr.py` 의 `MATH_SHA256`·`MATH_BYTES` 에 넣고,
묶음은 `components` 릴리스에 올린다(사람이, 사용자 지시 뒤 — 밖으로 나가는 일).

원본은 Hugging Face `breezedeus/pix2text-mfd`(mfd-v20240618.onnx, config.yaml)·`breezedeus/pix2text-mfr`(encoder_model.onnx,
decoder_model.onnx 와 설정·tokenizer JSON) 그대로다 — 바꾸지 않는다.

    python scripts\\make_math_bundle.py <mathocr 폴더> <내보낼 폴더>
"""
from __future__ import annotations

import hashlib
import os
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

NOTICE_TEXT = """PolyPinax math formula OCR models (Pix2Text MFD + MFR)

  mfd/  : Pix2Text Mathematical Formula Detection, mfd-v20240618.onnx
          https://huggingface.co/breezedeus/pix2text-mfd
  mfr/  : Pix2Text Mathematical Formula Recognition (TrOCR-style encoder/decoder, ONNX)
          https://huggingface.co/breezedeus/pix2text-mfr
Unmodified copies of the published files. Run with ONNX Runtime (MIT, Microsoft).

MIT License

Copyright (c) 2022 BreezeDeus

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
"""
KEEP = {"mfd": ("mfd-v20240618.onnx", "config.yaml"),
        "mfr": ("encoder_model.onnx", "decoder_model.onnx", "config.json", "generation_config.json",
                "preprocessor_config.json", "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json")}


def main(argv) -> int:
    from viewer import math_ocr as mo
    if len(argv) != 2:
        print(__doc__)
        return 2
    src, out = Path(argv[0]), Path(argv[1])
    if not mo.models_ready(src):
        print("missing models in", src)
        return 1
    (src / mo.NOTICE).write_text(NOTICE_TEXT, encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    arc = out / mo.MATH_ARCHIVE
    with zipfile.ZipFile(arc, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(src / mo.NOTICE, mo.NOTICE)
        for sub, names in KEEP.items():
            for f in names:
                p = src / sub / f
                if p.is_file():
                    zf.write(p, "%s/%s" % (sub, f))
    h = hashlib.sha256()
    with open(arc, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    print("archive", arc)
    print("MATH_SHA256 =", h.hexdigest())
    print("MATH_BYTES =", arc.stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
