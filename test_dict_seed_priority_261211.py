# -*- coding: utf-8 -*-
"""261211-33(전체 SOT 점검 — 업그레이드, 단어장 SOT §11.1): 동봉 사전을 새 판으로 다시 실어도 사용자가 정한 사전 순서는 그대로.

종전 `DictStore.seed_source_if_newer` 는 다시 실을 때 JSON 의 priority(50)로 덮어써, 이 묶음에서 asphalt_guide 가 version 4 로
오른 판으로 업데이트하면 사용자가 바꾼 사전 순서가 뒤집혔다(번역창 한→영 첫 순위 출처 261211-20 이 다시 틀림).
실제 `glossary_import.load_bundled_glossaries`(동봉 폴더를 임시 폴더로) 로 본다.
  A 처음 실을 때는 JSON priority
  B 사용자가 순서를 바꾼 뒤 판을 올려 다시 실으면 — 항목은 새 판, 순서는 사용자 값
  C 사용자가 끈 선택(enabled)도 그대로(종전부터)
수정 전 코드로 B 실패."""
import os, sys, json, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from pathlib import Path
from viewer.study import glossary_import
from viewer.study.dict_store import DictStore

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_seedprio_"))
try:
    gdir = tmp / "dict"
    gdir.mkdir()

    def write(ver, term):
        (gdir / "t.json").write_text(json.dumps({
            "source_id": "test_bundled", "name": "시험 사전", "reference": "x", "version": ver, "priority": 50,
            "entries": [{"term_ko": term, "term_en": "filler"}]}, ensure_ascii=False), encoding="utf-8")

    glossary_import.bundled_glossary_dir = lambda: gdir
    st = DictStore(tmp / "dict.db")
    write(3, "채움재")
    glossary_import.load_bundled_glossaries(st)
    chk(int(st.get_source("test_bundled")["priority"]) == 50, "A 처음 실을 때는 JSON priority 50")

    st.set_source_priority("test_bundled", 30)
    st.set_source_enabled("test_bundled", False)
    write(4, "채움재2")
    seeded = glossary_import.load_bundled_glossaries(st)
    src = st.get_source("test_bundled")
    chk(bool(seeded) and int(src["version"]) == 4, "전제: 새 판(4)으로 다시 실었다", (seeded, src.get("version")))
    chk(int(src["priority"]) == 30, "B 다시 실어도 사용자가 정한 사전 순서(30) 그대로", src["priority"])
    chk(int(src["enabled"]) == 0, "C 사용자가 끈 선택도 그대로")
    try:
        st.conn.close()
    except Exception:
        pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.exit(1 if fails else 0)
