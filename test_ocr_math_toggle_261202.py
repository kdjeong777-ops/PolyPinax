# -*- coding: utf-8 -*-
"""261202-4: 수식 찾기 켜고 끄기·오탐 거르기 (단어학습 SOT §14.26, 형식 변환 SOT §1.4 2단계).

사용자 지시: "수식을 찾는데 시간이 많이 필요하므로 OCR시(번역, 변환 용 포함) 수식 관련 체크버튼을 사용하도록하고,
기본은 비선택으로" — 결정: 설정 하나 `ocr_math`(기본 끔)를 [OCR 다시 읽기]·일괄 OCR·변환 창이 함께 쓴다.
측정(§14.27): 수식 없는 문서 80쪽에 오탐 수식 낱말 613개(`가스` → `η|λ`), 쪽당 14.8초 중 수식 찾기 약 60%.
  A  `ocr._math_ok` — 상자 안 한글(신뢰도 ≥ 0.5) `MATH_HAN_MAX` 자 이상 · 같은 토막 되풀이 · 기호 명령뿐은 버리고, 진짜 수식은 남긴다
  B  세 창의 체크 — 기본 끔, 받은 값대로, 모델이 없으면 흐리고 꺼짐, `values()`·`math_ocr()` 가 값을 돌려준다
  C  `convert.PageSource.prepare_ocr(math=False)` — 저장 OCR 이 있는 그림 쪽에 수식 인식을 부르지 않는다
**수정 전 코드로 A~C 실패.**
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QApplication
QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


from viewer.study import ocr
from viewer import math_ocr

# A. 오탐 거르기
ok_api = hasattr(ocr, "_math_ok") and hasattr(ocr, "MATH_HAN_MAX")
chk(ok_api, "A 오탐 거르기 함수·상수가 있다")
if ok_api:
    box = [100, 100, 300, 140]
    han = [{"surface": "가스", "x0": 110, "y0": 105, "x1": 180, "y1": 135, "conf": 0.9}]
    weak = [{"surface": "가스", "x0": 110, "y0": 105, "x1": 180, "y1": 135, "conf": 0.3}]
    outside = [{"surface": "가스관", "x0": 400, "y0": 105, "x1": 480, "y1": 135, "conf": 0.9}]
    good = {"box": box, "latex": r"\frac{3}{2} x + 1", "score": 0.9}
    chk(not ocr._math_ok(dict(good, latex=r"\eta|\lambda"), []), "A 기호 명령뿐(`\\eta|\\lambda`)은 버린다")
    chk(not ocr._math_ok(good, han), "A 상자 안 한글 2자(신뢰도 0.9)는 버린다")
    chk(ocr._math_ok(good, weak), "A 흐린 한글(신뢰도 0.3)은 세지 않는다")
    chk(ocr._math_ok(good, outside), "A 상자 밖 한글은 세지 않는다")
    chk(ocr._math_ok(good, []), "A 진짜 수식은 남긴다")
    chk(not ocr._math_ok(dict(good, latex=" ".join(["-"] * 30)), []), "A 같은 토막 되풀이(점선)는 버린다")
    chk(ocr._math_ok(dict(good, latex=r"\sum_{k=1}^{8} a_k"), []), "A 그리스 명령이 있어도 글자가 있으면 남긴다")
    # 261202-4 마무리(§14.26 수학 기준점 재측정 — 거르개가 정답 수식 29개를 버려 재현율 69.1 → 62.5%)
    for lx in (r"\mathit { X }", r"\boldsymbol { A }", r"\overline { { X } }", r"\frac { \pi } { 2 }",
               r"A = \{ \, 1 \, , \, 2 \, , \, 3 \, , \, 4 \, , \, 5 \, \} , \, \, \, B = \{ \, 2 \, , \, 4 \, , \, 6 \, , \, 8 \, \}"):
        chk(ocr._math_ok(dict(good, latex=lx), []), "A 진짜 수식은 남긴다(명령 안 글자·빈칸 명령): %s" % lx[:30])
    for lx in (r"\d y", r"\b u", r"\exists \ H \S \setminus \Gamma", r"\mathtt { C }", r"\mathfrak { u }", r"\textbf { y }",
               r"\theta"):
        chk(not ocr._math_ok(dict(good, latex=lx), []), "A 글 모드 한 글자 명령·이상한 글꼴 한 글자·그리스뿐은 버린다: %s" % lx)

# B. 세 창의 체크
real_av = math_ocr.available
try:
    from viewer.widgets.ocr_options_dialog import OcrOptionsDialog
    from viewer.widgets.ocr_batch_dialog import OcrBatchDialog
    from viewer.widgets.convert_dialog import ConvertDialog
    math_ocr.available = lambda: True
    d1 = OcrOptionsDialog(None, page=0, page_count=3)
    d2 = OcrBatchDialog(None, files=["a.pdf"])
    chk(d1.values().get("math") is False and d2.values().get("math") is False, "B 기본은 끔(OCR 다시 읽기·일괄)",
        f"{d1.values().get('math')} {d2.values().get('math')}")
    d1 = OcrOptionsDialog(None, page=0, page_count=3, last={"math": True})
    d2 = OcrBatchDialog(None, files=["a.pdf"], last={"math": True})
    chk(d1.values().get("math") is True and d2.values().get("math") is True, "B 받은 값(켬)을 보인다")
    d3 = ConvertDialog(None, files=["a.pdf"], page_count=2, math=True)
    chk(d3.math_ocr() is True, "B 변환 창 — 받은 값")
    d3b = ConvertDialog(None, files=["a.pdf"], page_count=2)
    chk(d3b.cb_math is None and d3b.math_ocr() is False, "B 변환 창 — 값을 안 주면(사진) 체크가 없다")
    math_ocr.available = lambda: False
    d1 = OcrOptionsDialog(None, page=0, page_count=3, last={"math": True})
    d3 = ConvertDialog(None, files=["a.pdf"], page_count=2, math=True)
    chk(not d1.cb_math.isEnabled() and d1.values()["math"] is False and d3.math_ocr() is False,
        "B 모델이 없으면 흐리고 꺼진다")
except Exception as e:                         # noqa: BLE001
    chk(False, "B 세 창의 체크", repr(e))
finally:
    math_ocr.available = real_av

# C. 변환 — 끄면 저장 OCR 쪽에 수식 인식을 부르지 않는다
try:
    import inspect
    from viewer.convert.source import PageSource
    chk("math" in inspect.signature(PageSource.prepare_ocr).parameters, "C prepare_ocr 가 math 값을 받는다")
    import fitz, tempfile
    from pathlib import Path
    import test_fixtures as tf
    calls = {"n": 0}
    real_read = math_ocr.read

    def fake(img):
        calls["n"] += 1
        return []
    math_ocr.read = fake
    math_ocr.available = lambda: True
    try:
        src = tf.scanned_pdf() if hasattr(tf, "scanned_pdf") else None
        if src:
            with PageSource(str(src)) as ps:
                ps._stored_words = lambda k: ([{"surface": "글", "x0": 1, "y0": 1, "x1": 9, "y1": 9, "conf": 0.9}], 300)
                ps.prepare_ocr([0], math=False)
                off_n = calls["n"]
                ps.prepare_ocr([0], math=True)
            chk(off_n == 0 and calls["n"] >= 1, "C 끄면 부르지 않고, 켜면 부른다", f"off {off_n} on {calls['n']}")
        else:
            print("SKIP - C test_fixtures.scanned_pdf 없음")
    finally:
        math_ocr.read = real_read
        math_ocr.available = real_av
except Exception as e:                         # noqa: BLE001
    chk(False, "C 변환 수식 끄기", repr(e))

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
