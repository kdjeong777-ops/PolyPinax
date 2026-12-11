# -*- coding: utf-8 -*-
"""261211-20(텍스트 창 SOT §11.1 '단어장 용어' — 한→영은 그 한국어 말의 첫 순위 항목만, 단어장 SOT §5 '다중 뜻 처리')

보고: `채움재 저장설비` → `car stopper storage facilities`. 전문사전(priority 50)의 `채움재 = Filler` 는 한 낱말 영어라
용어에서 빠지고, 건설 사전(60)의 `채움재 = car stopper` 가 걸렸다 — 같은 한국어 말의 출처 순위를 보지 않았다.

A 앞 순위 출처의 항목이 한 낱말이라 빠지면 뒤 순위 출처의 같은 한국어 말은 한→영에 쓰지 않는다(영→한은 그대로)
B 한 출처 안에서 같은 한국어 말에 영어가 둘 이상이면 한→영에 쓰지 않는다
C 앞 순위 출처에 영어가 하나면 그대로 쓴다 · 사용자 사전이 먼저
D 실제 DictStore(검사 모드 폴더) — 출처 둘을 넣고 `glossary_terms` → `terms_in`
"""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from viewer.study import offline_mt as mt

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


class FakeStore:
    def __init__(self, rows):
        self.rows = rows

    def all_terms(self):
        return self.rows


def row(sid, kind, ko, en):
    return {"source_id": sid, "src_kind": kind, "term_ko": ko, "term_en": en}


# 출처 순위대로(사용자 → 기본 → priority 작은 것)
ROWS = [
    row("mine", "user", "다짐도", "degree of compaction"),
    row("guide", "pack", "채움재", "Filler"),                     # 한 낱말 — 용어에서 빠진다
    row("guide", "pack", "핫빈", "Hot Bin"),
    row("guide", "pack", "다짐도", "compaction degree"),
    row("const", "pack", "채움재", "car stopper"),
    row("const", "pack", "채움재", "filler"),
    row("const", "pack", "저장설비", "storage facility"),
    row("const", "pack", "저장설비", "storage plant"),
    row("const", "pack", "가열 골재", "heated aggregate"),
]
terms = mt.glossary_terms(FakeStore(ROWS))
ke = dict(mt.terms_in("채움재 저장설비, 핫빈, 다짐도, 가열 골재", terms, "ko-en"))
chk("채움재" not in ke, "A 앞 순위 출처(한 낱말 Filler)가 정한 '채움재' 는 뒤 출처의 car stopper 로 가지 않는다", repr(ke))
ek = dict(mt.terms_in("The car stopper is installed.", terms, "en-ko"))
chk(ek.get("car stopper") == "채움재", "A 영→한은 그대로(car stopper → 채움재)", repr(ek))
chk("저장설비" not in ke, "B 한 출처 안에서 영어가 둘(storage facility·storage plant)이면 한→영에 쓰지 않는다", repr(ke))
chk(ke.get("핫빈") == "Hot Bin", "C 앞 순위 출처에 영어가 하나면 쓴다(핫빈 → Hot Bin)", repr(ke))
chk(ke.get("다짐도") == "degree of compaction", "C 사용자 사전이 먼저(다짐도)", repr(ke))
chk(ke.get("가열 골재") == "heated aggregate", "C 뒤 출처라도 그 한국어 말을 앞 출처가 갖지 않으면 쓴다", repr(ke))

# ── D 실제 DictStore ──
try:
    from PyQt6.QtCore import QStandardPaths
    QStandardPaths.setTestModeEnabled(True)
except Exception:
    pass
from viewer.study import dict_store as dsm
tmp = tempfile.mkdtemp(prefix="pp_rank_")
ds = dsm.DictStore(os.path.join(tmp, "dict.db"))
try:
    ds.seed_source_if_newer("t_guide", "가이드", reference="", version=1, priority=50, category="도로",
                            rows=[{"term_ko": "채움재", "term_en": "Filler"}, {"term_ko": "핫빈", "term_en": "Hot Bin"}])
    ds.seed_source_if_newer("t_const", "건설", reference="", version=1, priority=60, category="건설",
                            rows=[{"term_ko": "채움재", "term_en": "car stopper"}, {"term_ko": "채움재", "term_en": "filler"}])
    dterms = mt.glossary_terms(ds)
    dke = dict(mt.terms_in("채움재 저장설비와 핫빈", dterms, "ko-en"))
    chk("채움재" not in dke and dke.get("핫빈") == "Hot Bin", "D 실제 DictStore — 채움재는 car stopper 로 가지 않고 핫빈은 Hot Bin", repr(dke))
except TypeError as e:
    chk(False, "D seed_source_if_newer 인자", repr(e))
finally:
    try:
        ds.close()
    except Exception:
        pass

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
