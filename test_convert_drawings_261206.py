# -*- coding: utf-8 -*-
"""261205-64(형식 변환 SOT §3·§2.6.1, 점검 261205-61 M6·L13):

A 변환 `layout` 의 표 행 높이·열 너비·단 구분선은 쪽 그려진 개체를 한 번만 읽는다(`page_regions.page_drawings` 캐시)
  — 종전 표마다·구역마다 `get_drawings()` 를 다시 불렀다
B 미번역 단어 끝 알림(`untranslated.note_for`)은 읽은 결과 경로를 지운다 — 종전 결과마다 쌓였다
C 미번역 단어 엑셀은 한국어 화면에서만 만든다 — 영어 화면은 엑셀·끝 알림 줄 없음(들이는 길이 한국 전용, 점검 261205-61 J4 ④)
수정 전 코드로 실패.
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_drawings_%d" % os.getpid())

import fitz
import test_fixtures
from viewer.convert import layout as L

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


# ── A ──
d = fitz.open(test_fixtures.regions_pdf())
try:
    page = d.load_page(1)                  # 2쪽 — 진짜 표
    real = page.get_drawings
    calls = []

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)
    page.get_drawings = counted
    rect = (60.0, 440.0, 540.0, 512.0)
    rows = [["a", "b", "c"], ["1", "2", "3"], ["4", "5", "6"]]
    region = {"cols": [(60.0, 290.0), (310.0, 540.0)], "y0": 60.0, "y1": 700.0}
    for _ in range(3):
        L._row_heights(page, rect, 3)
        L._col_widths(page, rect, rows)
        L.col_lines(page, region)
        L.col_line_rects(page, region)
    chk(len(calls) <= 1, "A 표·단 구분선 판정이 쪽 그려진 개체를 한 번만 읽는다", "get_drawings %d번" % len(calls))
finally:
    d.close()

# ── B ──
from viewer.convert import untranslated as U
U._LAST.clear()
U._LAST["C:/x/a_한글.docx"] = ("C:/x/a_한글_미번역.xlsx", 3)
U._LAST["C:/x/b_한글.docx"] = ("C:/x/b_한글_미번역.xlsx", 0)
note = U.note_for(["C:/x/a_한글.docx", "C:/x/b_한글.docx"])
chk(bool(note), "B 끝 알림 글이 나온다", repr(note))
chk(not U._LAST, "B 읽은 결과 경로는 지운다", str(list(U._LAST)))

# ── C 영어 화면에서는 미번역 단어 엑셀을 만들지 않는다(J4 ④ — 들이는 길이 한국 전용) ──
import tempfile, shutil
from pathlib import Path
from viewer import i18n
tmp = Path(tempfile.mkdtemp(prefix="polypdf_untr_"))
old_lang, old_collect = i18n._lang, U.collect
try:
    U.collect = lambda *a, **k: ["florbs", "zandle"]
    res = tmp / "doc_en.docx"
    i18n._lang = "en"
    out = U.after_translate({}, {}, "en-ko", str(res))
    made = [p.name for p in tmp.iterdir()]
    chk(out == (None, 0) and not made and not U.note_for([str(res)]), "C 영어 화면 — 엑셀·끝 알림 줄 없음", str((out, made)))
    i18n._lang = "ko"
    out = U.after_translate({}, {}, "en-ko", str(tmp / "doc_ko.docx"))
    chk(out[1] == 2 and out[0] is not None and Path(out[0]).exists(), "C 한국어 화면 — 엑셀을 만든다", str(out))
finally:
    i18n._lang, U.collect = old_lang, old_collect
    shutil.rmtree(tmp, ignore_errors=True)

print()
if fails:
    print("=== FAILURE (%d) ===" % len(fails))
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("=== ALL PASS ===")
sys.stdout.flush(); os._exit(0)
