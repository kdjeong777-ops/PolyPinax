# -*- coding: utf-8 -*-
"""[수식도 찾기 (느림)] 체크 — OCR 다시 읽기·일괄 OCR(폴더 포함)·형식 변환이 함께 쓴다(단어학습 SOT §14.26, 261202-4).

값은 하나(`prefs["ocr_math"]`, 기본 끔) — 어느 창에서 바꿔도 다른 창이 같은 값을 보인다.
수식 모델이 없으면 흐리게(켤 수 없다).
"""
from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox

from viewer.i18n import tr

PREF_KEY = "ocr_math"


def math_ready() -> bool:
    try:
        from viewer import math_ocr
        return math_ocr.available()
    except Exception:
        return False


def make_check(on: bool) -> QCheckBox:
    cb = QCheckBox(tr("수식도 찾기 (느림)"))
    ready = math_ready()
    cb.setChecked(bool(on) and ready)
    cb.setEnabled(ready)
    cb.setToolTip(tr("그림으로 된 수식을 찾아 수식으로 읽습니다. 쪽마다 시간이 두세 배 걸려, 수식이 있는 문서에만 켜십시오.")
                  if ready else tr("수식 OCR 모델이 없습니다 — 도구의 '구성요소 설치' 에서 받을 수 있습니다."))
    return cb


def pref_on(prefs) -> bool:
    try:
        return bool((prefs or {}).get(PREF_KEY, False))
    except Exception:
        return False
