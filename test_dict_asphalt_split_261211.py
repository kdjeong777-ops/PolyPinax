# -*- coding: utf-8 -*-
"""261211-21(단어장 SOT §5 `asphalt_guide_2024.json` version 4): 한 항목에 두 이름이 든 동봉 사전 항목을 나눈다

보고: `핫스크린, 핫빈` → `Hot Bin, hot bins`. 항목 `핫스크린, 핫빈 = Hot Bin` 의 대표 뜻이 `핫스크린` 이라
번역창이 `핫스크린` 을 `Hot Bin` 으로 옮겼다(핫스크린은 체가름 설비, 핫빈은 저장소 — 다른 물건).

A 동봉 사전 — 쉼표로 이름 둘을 담은 항목에 영어가 있으면 안 된다, version 4 이상
B 나눈 항목 — 핫스크린 = Hot Screen · 핫빈 = Hot Bin · 콜드빈 피더 = Cold Bin Feeder · 콜드빈 피더 모터 = Cold Bin Feeder Motor
C 번역 용어 — 사전 항목으로 만든 용어로 `핫스크린, 핫빈` 한→영·`hot screen` 영→한
"""
import json, os, sys
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from viewer.study import offline_mt as mt

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


d = json.load(open(os.path.join(HERE, "resources", "dict", "asphalt_guide_2024.json"), encoding="utf-8"))
ents = d["entries"]
chk(int(d.get("version", 0)) >= 4, "A version 4 이상(다음 시작 때 다시 싣는다)", d.get("version"))
two = [(e["term_ko"], e["term_en"]) for e in ents if "," in e.get("term_ko", "") and e.get("term_en", "").strip()]
chk(not two, "A 쉼표로 이름 둘을 담은 항목에 영어가 없다", repr(two))
by = {}
for e in ents:
    by.setdefault(e["term_ko"], e.get("term_en", ""))
for ko, en in (("핫스크린", "Hot Screen"), ("핫빈", "Hot Bin"), ("콜드빈 피더", "Cold Bin Feeder"),
               ("콜드빈 피더 모터", "Cold Bin Feeder Motor")):
    chk(by.get(ko) == en, "B %s = %s" % (ko, en), repr(by.get(ko)))
chk(all(e.get("def_ko") for e in ents if e["term_ko"] in ("핫스크린", "핫빈")), "B 나눈 항목에 풀이가 남아 있다")


class FakeStore:
    def all_terms(self):
        return [{"source_id": d["source_id"], "src_kind": "pack", **e} for e in ents]


terms = mt.glossary_terms(FakeStore())
ke = dict(mt.terms_in("핫스크린, 핫빈", terms, "ko-en"))
chk(ke == {"핫스크린": "Hot Screen", "핫빈": "Hot Bin"}, "C 한→영 '핫스크린, 핫빈' 은 두 용어", repr(ke))
ek = dict((a.lower(), b) for a, b in mt.terms_in("The hot screen sorts the heated aggregate.", terms, "en-ko"))
chk(ek.get("hot screen") == "핫스크린", "C 영→한 hot screen → 핫스크린", repr(ek))

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
