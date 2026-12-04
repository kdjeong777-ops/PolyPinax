# -*- coding: utf-8 -*-
"""261204-7: 텍스트 창 표 찾기의 공유 pdfplumber 핸들이 쪽을 넘길수록 pdfminer 개체 캐시를 쌓지 않는다 (텍스트 창 SOT §3.0 규칙 10).

재사용하는 공유 핸들(`text_extract2._PLUMB`)의 pdfminer 문서는 읽은 개체(`_cached_objs`·`_parsed_objs` — 그림 스트림을 바이트째)를
문서를 닫을 때까지 쥐었다 — 그림 많은 파일을 넘겨 볼수록 늘었다(형식 변환 60쪽 39.7 MB).
  A  쪽마다 다른 그림이 든 12쪽을 차례로 읽은 뒤 캐시에 남은 스트림이 그림 한 장 몫 아래
  B  표 결과는 자기 핸들(캐시 비우지 않음)로 읽은 것과 같다
  C  쪽 넘김(표 찾기) 시간은 응답성 기준(1초) 안
파일은 이 검사가 만든다(쪽마다 표 하나 + 잡음 그림). **수정 전 코드로 A 실패**.
"""
import os, random, shutil, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)

import fitz
import pdfplumber
from viewer import text_extract2 as tx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


N, SIDE = 12, 300
TMP = tempfile.mkdtemp(prefix="t_plumbcache_")
dst = os.path.join(TMP, "imgs.pdf")
rnd = random.Random(7)
doc = fitz.open()
for p in range(N):
    pg = doc.new_page(width=595, height=842)
    x = [70.0, 240.0, 400.0, 520.0]
    y = [160.0, 185.0, 210.0, 235.0]
    for yy in y:
        pg.draw_line(fitz.Point(x[0], yy), fitz.Point(x[-1], yy))
    for xx in x:
        pg.draw_line(fitz.Point(xx, y[0]), fitz.Point(xx, y[-1]))
    for r in range(3):
        for c in range(3):
            pg.insert_text((x[c] + 6, y[r] + 17), "r%dc%d p%d" % (r, c, p), fontsize=10)
    pix = fitz.Pixmap(fitz.csRGB, SIDE, SIDE, bytes(rnd.getrandbits(8) for _ in range(SIDE * SIDE * 3)), False)
    pg.insert_image(fitz.Rect(70, 300, 520, 750), pixmap=pix)      # 쪽마다 다른 그림(합쳐지지 않게)
doc.save(dst)
doc.close()
IMG = SIDE * SIDE * 3


def cached_stream_bytes():
    d = getattr(tx._PLUMB.get("pdf"), "doc", None)
    tot = 0
    for o in list(getattr(d, "_cached_objs", {}).values()):
        o = o[0] if isinstance(o, tuple) else o
        tot += len(getattr(o, "rawdata", None) or b"") + len(getattr(o, "data", None) or b"")
    return tot


try:
    tx.close_cache()
    tx._TCACHE.clear()
    got, times = [], []
    for p in range(N):
        t = time.perf_counter()
        got.append(tx._tables_raw(dst, p))
        times.append(time.perf_counter() - t)
    held = cached_stream_bytes()
    chk(held < IMG, "A 쪽을 넘겨도 공유 핸들의 개체 캐시가 쌓이지 않는다",
        "남은 스트림 %.1f MB (그림 한 장 %.2f MB, %d쪽)" % (held / 1e6, IMG / 1e6, N))
    tx.close_cache()
    own = pdfplumber.open(dst)
    try:
        ref = []
        for p in range(N):
            tx._TCACHE.clear()                        # 같은 쪽 키라 메모리 캐시를 비워야 자기 핸들로 다시 읽는다
            ref.append(tx._tables_raw(dst, p, plumber=own))
    finally:
        own.close()
    chk(got == ref and all(len(r) == 1 for r in got), "B 표 결과는 캐시를 비우지 않은 자기 핸들과 같다",
        str([len(r) for r in got]))
    chk(max(times[1:]) < 1.0, "C 쪽 넘김(표 찾기)은 1초 안", "최대 %.0f ms" % (1000 * max(times[1:])))
    print("   쪽당 평균 %.0f ms" % (1000 * sum(times[1:]) / (N - 1)))
finally:
    tx.close_cache()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
