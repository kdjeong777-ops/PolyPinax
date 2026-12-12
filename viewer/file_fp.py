# -*- coding: utf-8 -*-
"""파일 지문 — 열람 이력·노트가 함께 쓰는 한 함수(노트 SOT §4.1, 261211-57 P0).

`크기:sha1(앞 FP_CHUNK + 뒤 FP_CHUNK)` — 앱 밖에서 옮긴 파일·다른 PC 의 같은 파일을 잇는다.
태그 저장소의 지문(`TagStore._fp_of` — `id:`/`h64:` 꼴)은 `file_tags.json` 에 이미 저장된 꼴이라
따로 둔다(꼴을 바꾸면 저장된 지문이 모두 어긋난다 — 노트 SOT §4.1).
"""
from __future__ import annotations

import hashlib
import os

FP_CHUNK = 65536             # 앞·뒤에서 읽는 바이트


def fingerprint(path) -> str:
    """`크기:sha1(앞 FP_CHUNK + 뒤 FP_CHUNK)` — 못 읽으면 ''."""
    try:
        size = os.path.getsize(path)
        h = hashlib.sha1()
        with open(path, "rb") as f:
            h.update(f.read(FP_CHUNK))
            if size > FP_CHUNK:
                f.seek(max(FP_CHUNK, size - FP_CHUNK))
                h.update(f.read(FP_CHUNK))
        return "%d:%s" % (size, h.hexdigest())
    except Exception:
        return ""
