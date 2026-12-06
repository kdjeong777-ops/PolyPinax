# -*- coding: utf-8 -*-
"""261205-60(다국어 SOT §12.3, 점검 261205-47 M9): 언어팩 도구가 fuzzy 의 이전 원문(`#| msgid`)을 읽고 다시 쓸 때
'# | …' 찌꺼기를 남기지 않는다.

까닭 — Babel `write_po` 는 width=0 이어도 주석을 76자에서 접는다. 긴 이전 원문은 `#| msgid "앞…` + `#| …뒤"` 두 줄이 되고,
`_fix_previous` 는 접힌 뒤 줄을 몰라 일반 주석 `# | …뒤"` 로 남겼다(en .po 에 121줄 쌓임).

A. 긴 이전 원문 — 읽고 쓰기를 세 번 되풀이해도 '# | ' 줄이 없고, 이전 원문(previous_id)은 처음 것 그대로
B. 여러 줄(\\n) 이전 원문도 그대로
C. 이미 쌓인 찌꺼기(확정 항목 위 '# | 꼬리"') — 읽으면 지운다. 보통 주석은 남긴다
"""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import importlib.util

_spec = importlib.util.spec_from_file_location("i18n_tool", os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts", "i18n.py"))
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)
from babel.messages.catalog import Catalog

fails = []


def chk(ok, name, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + detail))
    if not ok:
        fails.append(name)


LONG_OLD = ("통계청 SGIS 행정동 경계(공공누리 제1유형)를 vuski/admdongkor 가 가공 — "
            "github.com/vuski/admdongkor, PolyPDF 가 단순화")
LONG_NEW = LONG_OLD.replace("PolyPDF", "PolyPinax")
MULTI_OLD = ("화면 언어는 PolyPDF 를 다시 시작하면 적용됩니다.\n"
             "지금 다시 시작할까요? 저장하지 않은 편집이 있으면 먼저 저장하라고 묻습니다 — 아니면 그대로 둡니다.")
MULTI_NEW = MULTI_OLD.replace("PolyPDF", "PolyPinax")

tmp = Path(tempfile.mkdtemp(prefix="i18n_prev_"))
po = tmp / "x.po"

cat = Catalog(locale="en", charset="utf-8")
m = cat.add(LONG_NEW, string="Boundaries … simplified by PolyPDF", flags=["fuzzy"])
m.previous_id = [LONG_OLD]
m2 = cat.add(MULTI_NEW, string="Applied after restart.", flags=["fuzzy"])
m2.previous_id = [MULTI_OLD]
T._write_po(cat, po, ignore_obsolete=False, include_previous=True)
first = po.read_text(encoding="utf-8")
chk(sum(1 for l in first.splitlines() if l.startswith("#| ")) > 2,
    "(준비) Babel 이 긴 이전 원문을 '#| ' 여러 줄로 접는다", first[:600])

for rnd in range(1, 4):
    c = T._read_po(po, locale="en")
    T._write_po(c, po, ignore_obsolete=False, include_previous=True)
    text = po.read_text(encoding="utf-8")
    junk = [l for l in text.splitlines() if l.startswith("# |")]
    chk(not junk, "A %d번째 읽고 쓰기 — '# | ' 찌꺼기 없음" % rnd, repr(junk[:3]))

c = T._read_po(po, locale="en")
a = c.get(LONG_NEW)
chk(a is not None and a.fuzzy and list(a.previous_id) == [LONG_OLD],
    "A 긴 이전 원문이 처음 것 그대로", repr(a and a.previous_id))
b = c.get(MULTI_NEW)
chk(b is not None and b.fuzzy and list(b.previous_id) == [MULTI_OLD],
    "B 여러 줄 이전 원문도 그대로", repr(b and b.previous_id))

# C — 이미 쌓인 찌꺼기(지난 도구가 남긴 꼴)와 보통 주석
po2 = tmp / "y.po"
po2.write_text(
    'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=utf-8\\n"\n\n'
    '# | github.com/vuski/admdongkor, PolyPDF 가 단순화"\n'
    '# 번역자 메모 — 남긴다\n'
    '#: viewer/about.py\n'
    'msgid "가"\nmsgstr "A"\n\n'
    '# | applied after PolyPDF restarts."\n'
    '# | 그대로"\n'
    'msgid "나"\nmsgstr "B"\n', encoding="utf-8")
c = T._read_po(po2, locale="en")
T._write_po(c, po2, ignore_obsolete=False, include_previous=True)
text = po2.read_text(encoding="utf-8")
chk("# |" not in text, "C 쌓인 '# | 꼬리' 찌꺼기를 지운다", text)
chk("# 번역자 메모 — 남긴다" in text, "C 보통 주석은 남긴다", text)
chk(c.get("가").string == "A" and c.get("나").string == "B", "C 번역은 그대로")

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
