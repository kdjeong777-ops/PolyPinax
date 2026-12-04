# -*- coding: utf-8 -*-
"""261202-4: 일괄·폴더 OCR 의 쪽 동시 읽기 (단어학습 SOT §14.B `OCR_PARALLEL`, 텍스트 창 SOT §5.5.1).

정답 쌍 실측: Tesseract 는 코어 하나만 쓴다 — 쪽 둘을 함께 읽으면 일괄 OCR 이 거의 두 배 빠르다.
  A  `ocr_batch.run_file` 이 쪽을 **둘씩 동시에** 읽는다(가짜 `build_page` 가 겹친 수를 센다) · 저장은 쪽 차례 그대로
  B  수식 켬이면 한 쪽씩(수식 자식 프로세스가 하나)
  C  언어가 바뀌면(`LangPicker` — 영문 쪽이 잇달면 `eng`) 미리 읽은 옛 언어 결과는 버리고 새 언어로 다시 읽는다
  D  곁 스레드가 연 문서는 모두 닫힌다(저장 전에 원본 파일을 놓아야 한다)
  F  (261204-3) 곁 스레드는 문서를 스레드마다 한 번만 연다 — 쪽마다 열면 xref 손상 PDF 는 쪽마다 복구(수정 전 코드로 실패, 6번)
`build_page` 는 기다리기만 하는 가짜, 파일은 `test_fixtures.scanned_pdf()` 사본, study.db 는 임시 폴더.
**수정 전 코드로 A 실패**(겹침 1).
"""
import os, sys, shutil, tempfile, threading, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)

import fitz
import test_fixtures as _fx
from viewer import ocr_batch
from viewer.study import ocr

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


TMP = Path(tempfile.mkdtemp(prefix="t_ocrpar_"))
SRC = TMP / "scan.pdf"
d = fitz.open(_fx.scanned_pdf())
d.select([0, 1, 2, 3, 4, 5])
d.save(str(SRC))
d.close()

state = {"now": 0, "max": 0, "calls": [], "lang_of": None}
lk = threading.Lock()
EN = "The quick brown fox jumps over the lazy dog while the engineer measures pavement density and records the values " * 4


def fake_build(doc, pno, lang="kor+eng", **kw):
    with lk:
        state["now"] += 1
        state["max"] = max(state["max"], state["now"])
        state["calls"].append((pno, lang, kw.get("math")))
    time.sleep(0.25)
    with lk:
        state["now"] -= 1
    text = state["lang_of"](pno) if state["lang_of"] else "본문 %d 쪽 글" % pno
    return {"text": text, "dpi": 300, "engine": "tesseract", "source": "ocr", "conf": 0.9, "words": []}


opened = {"n": 0, "ahead": 0}
real_open = fitz.open


def counting_open(*a, **k):
    doc = real_open(*a, **k)
    if a and str(a[0]) == str(SRC):
        opened["n"] += 1
        if threading.current_thread().name.startswith("ocr-ahead"):
            opened["ahead"] += 1
        oc = doc.close

        def close():
            opened["n"] -= 1
            return oc()
        doc.close = close
    return doc


def run(math=False):
    state.update(now=0, max=0, calls=[])
    db = TMP / ("study_%d.db" % int(time.time() * 1000))
    saved = []
    from viewer.study import study_store
    real_save = study_store.StudyStore.save_page

    def rec(self, fkey, pg, *a, **k):
        saved.append(pg)
        return real_save(self, fkey, pg, *a, **k)
    study_store.StudyStore.save_page = rec
    try:
        t0 = time.time()
        r = ocr_batch.run_file(str(SRC), lang="kor+eng", drop_watermark=False, tick=lambda *a: None,
                               cancelled=lambda: False, db_path=str(db), math=math)
        dt = time.time() - t0
        if r.get("tmp"):
            ocr_batch.cleanup(r["tmp"])
        return r, saved, dt
    finally:
        study_store.StudyStore.save_page = real_save


real_build = ocr.build_page
real_cpu = os.cpu_count
# E 사용자 지시 'CPU 점유를 너무 높지 않게' — 논리 코어 넷에 하나, 많아야 OCR_PARALLEL
os.cpu_count = lambda: 4
chk(ocr.batch_parallel() == 1, "E 논리 코어 4개면 한 쪽씩", str(ocr.batch_parallel()))
os.cpu_count = lambda: 32
chk(ocr.batch_parallel() == ocr.OCR_PARALLEL, "E 코어가 많아도 OCR_PARALLEL 을 넘지 않는다")
os.cpu_count = lambda: 8                 # A~D 는 이 PC(8) 와 같게 — CI 의 적은 코어에서도 같은 판정
hs = ocr._HiddenSubprocess(__import__("subprocess"))
if os.name == "nt":
    plain = hs._inject({})["creationflags"]
    with ocr.low_priority():
        low = hs._inject({})["creationflags"]
    chk(not (plain & 0x4000) and (low & 0x4000) and not (hs._inject({})["creationflags"] & 0x4000),
        "E 일괄 OCR 의 Tesseract 는 '보통 아래' 우선순위, 밖에서는 보통", "%x %x" % (plain, low))
ocr.build_page = fake_build
real_avail = ocr.available_langs
ocr.available_langs = lambda: ["kor", "eng"]
fitz.open = counting_open
try:
    # A
    opened["ahead"] = 0
    r, saved, dt = run()
    chk(state["max"] == 2, "A 쪽 둘을 동시에 읽는다", "겹침 %d" % state["max"])
    chk(saved == [0, 1, 2, 3, 4, 5], "A 저장은 쪽 차례 그대로", str(saved))
    chk(len(state["calls"]) == 6, "A 쪽마다 한 번만 읽는다", str(state["calls"]))
    print("   6쪽 %.2f초 (한 쪽씩이면 약 1.5초)" % dt)
    # F
    chk(1 <= opened["ahead"] <= 2, "F 곁 스레드는 문서를 스레드마다 한 번만 연다", "곁 열기 %d번" % opened["ahead"])
    # D
    chk(opened["n"] <= 0, "D 곁 스레드가 연 문서는 닫혔다", str(opened["n"]))
    # B
    r, saved, dt = run(math=True)
    chk(state["max"] == 1 and all(c[2] for c in state["calls"]), "B 수식 켬이면 한 쪽씩", str(state["calls"]))
    # C 영문 쪽이 잇달면 eng 로 — 미리 읽은 kor+eng 결과는 버린다
    state["lang_of"] = lambda p: EN
    r, saved, dt = run()
    langs = [c[1] for c in state["calls"]]
    ok = "eng" in langs and saved == [0, 1, 2, 3, 4, 5]
    if ok:
        first_eng = min(c[0] for c in state["calls"] if c[1] == "eng")
        last = {}
        for p, lg, _m in state["calls"]:
            last[p] = lg
        ok = all(last[p] == "eng" for p in range(first_eng, 6))
    chk(ok, "C 언어가 바뀌면 미리 읽은 옛 언어 결과를 버리고 새 언어로 다시 읽는다", str(state["calls"]))
finally:
    ocr.build_page = real_build
    os.cpu_count = real_cpu
    ocr.available_langs = real_avail
    fitz.open = real_open
    state["lang_of"] = None
    shutil.rmtree(TMP, ignore_errors=True)

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.exit(1 if fails else 0)
