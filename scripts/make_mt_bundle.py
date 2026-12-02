"""오프라인 번역 모델 묶음 만들기(텍스트 창 SOT §11, 릴리스 SOT §14.5 U16) — 261202-1.

모델 폴더 `mt\\opus-mt-tc-big-en-ko`·`mt\\opus-mt-tc-big-ko-en`(공식 Marian zip 을 CTranslate2 int8 로 바꾼 것)과
출처 표시 `NOTICE-OPUS-MT.txt` 를 zip 하나(`offline_mt.MT_ARCHIVE`)로 묶고 SHA-256·크기를 알린다.
그 값을 `viewer/study/offline_mt.py` 의 `MT_SHA256`·`MT_BYTES` 에 넣고, 묶음은 `components` 릴리스에 올린다(사람이, 사용자 지시 뒤).

변환 자체는 이 저장소 밖(ctranslate2 converters 가 쓰는 도구 venv)에서 한다 — 바꾸는 법은 NOTICE 에 적는다.

    python scripts\\make_mt_bundle.py <mt 폴더> <내보낼 폴더>
"""
from __future__ import annotations

import hashlib
import os
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

NOTICE_TEXT = """PolyPinax offline translation models (OPUS-MT tc-big, English <-> Korean)

These models are derived from the OPUS-MT project by the Language Technology Research Group
at the University of Helsinki, released under the Creative Commons Attribution 4.0 International
license (CC-BY 4.0): https://creativecommons.org/licenses/by/4.0/

  opus-mt-tc-big-en-ko : opusTCv20210807-sepvoc_transformer-big_2022-07-28 (eng-kor)
      https://object.pouta.csc.fi/Tatoeba-MT-models/eng-kor/opusTCv20210807-sepvoc_transformer-big_2022-07-28.zip
  opus-mt-tc-big-ko-en : opusTCv20210807-sepvoc_transformer-big_2022-07-28 (kor-eng)
      https://object.pouta.csc.fi/Tatoeba-MT-models/kor-eng/opusTCv20210807-sepvoc_transformer-big_2022-07-28.zip

Changes: converted from the original MarianNMT checkpoints to the CTranslate2 format with int8
weight quantization (ctranslate2 OpusMTConverter, quantization=int8). No retraining.
Each model folder keeps the original README.md and LICENSE.

References: Tiedemann, J. & Thottingal, S. (2020). OPUS-MT - Building open translation services for
the World. EAMT 2020. / Tiedemann, J. (2020). The Tatoeba Translation Challenge. WMT 2020.
"""


def main(argv) -> int:
    from viewer.study import offline_mt as mt
    if len(argv) != 2:
        print(__doc__)
        return 2
    src, out = Path(argv[0]), Path(argv[1])
    for p in mt.PAIRS:
        if not mt.model_ready(p, src / mt.MODELS[p]):
            print("missing model:", src / mt.MODELS[p])
            return 1
    (src / mt.NOTICE).write_text(NOTICE_TEXT, encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    arc = out / mt.MT_ARCHIVE
    with zipfile.ZipFile(arc, "w", compression=zipfile.ZIP_STORED) as zf:   # int8 가중치는 거의 줄지 않는다 — 풀기 빠르게
        zf.write(src / mt.NOTICE, mt.NOTICE)
        for p in mt.PAIRS:
            d = src / mt.MODELS[p]
            for f in sorted(os.listdir(d)):
                if not f.startswith("."):
                    zf.write(d / f, "%s/%s" % (mt.MODELS[p], f))
    h = hashlib.sha256()
    with open(arc, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    print("archive", arc)
    print("MT_SHA256 =", h.hexdigest())
    print("MT_BYTES =", arc.stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
