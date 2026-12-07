# -*- coding: utf-8 -*-
"""261207-12(점검 261207-9 F15·U3 사용자 결정 '읽기만·덮어쓰지 않음') — 자기보다 새 판 사이드카 (책갈피창·저장 SOT §4.7.16 '새 판 옆 파일').

새 판 앱이 쓴 `hyperlinks.json`·`page_meta.json`(version 이 이 판의 `SCHEMA_VERSION` 보다 큼)을 옛 판이 읽고 저장하면
모르는 칸을 버린 채 덮어써 새 판의 기록이 사라졌다(열람 이력 history.db 의 '새 판은 건드리지 않음', 261205-88 과 같은 규칙으로).
A 하이퍼링크 — 새 판 파일의 링크는 읽힌다, 고쳐 저장해도 파일은 그대로(모르는 칸 보존), save() 는 False
B 꾸밈(page_meta) — 같음, 사진 보기 회전 저장(`save_photo_rotation`)도 쓰지 않는다
C 이 판·옛 판 파일은 종전대로 저장된다(회귀 없음)
수정 전 코드로 A·B 실패.
"""
import os, sys, json, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2 의 3
from viewer import bg_write, hyperlinks as HL, page_meta as PM

fails = []
def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_sidecar_new_"))
try:
    pdf = tmp / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    jpg = tmp / "p.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xd9")

    # ── A 하이퍼링크 ──
    hp = tmp / HL.SIDECAR_NAME
    newer = {"version": HL.SCHEMA_VERSION + 1, "links": {"a.pdf": {"0": [{"name": "옛", "kind": "url", "target": "https://example.com"}]}},
             "future_field": {"keep": True}}
    hp.write_text(json.dumps(newer, ensure_ascii=False), encoding="utf-8")
    before = hp.read_bytes()
    st = HL.HyperlinkStore(str(tmp))
    chk(len(st.links_for(str(pdf), 0)) == 1, "A 새 판 파일의 링크는 읽힌다", str(st.links_for(str(pdf), 0)))
    chk(st.add_file_link(str(pdf), 0, "새", str(jpg))[0], "준비 — 링크를 더했다")
    ok = st.save(); bg_write.flush()
    chk(hp.read_bytes() == before, "A 고쳐 저장해도 새 판 파일은 그대로(모르는 칸 보존)")
    chk(ok is False, "A save() 는 쓰지 않았다고 False", repr(ok))

    # ── B 꾸밈 ──
    mp = tmp / PM.SIDECAR_NAME
    newer = {"version": PM.SCHEMA_VERSION + 1,
             "files": {"a.pdf": {"drawings": {"0": [{"color": "#ff0000", "width": 2, "alpha": 100, "points": [[0.1, 0.1], [0.9, 0.9]]}]}}},
             "future_field": [1, 2, 3]}
    mp.write_text(json.dumps(newer, ensure_ascii=False), encoding="utf-8")
    before = mp.read_bytes()
    ms = PM.PageMetaStore(str(tmp))
    chk(len(ms.get_drawings(str(pdf), 0)) == 1, "B 새 판 파일의 꾸밈은 읽힌다", str(ms.get_drawings(str(pdf), 0)))
    ms.set_drawings(str(pdf), 0, [])
    ok = ms.save(); bg_write.flush()
    chk(mp.read_bytes() == before, "B 고쳐 저장해도 새 판 파일은 그대로")
    chk(ok is False, "B save() 는 False", repr(ok))
    ms.set_photo_rotation(str(jpg), 90)
    ms.save_photo_rotation(); bg_write.flush()
    chk(mp.read_bytes() == before, "B 사진 보기 회전 저장도 새 판 파일을 쓰지 않는다")

    # ── C 회귀 없음 ──
    for p, cur in ((hp, HL.SCHEMA_VERSION), (mp, PM.SCHEMA_VERSION)):
        d = json.loads(p.read_text(encoding="utf-8")); d["version"] = cur
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    st = HL.HyperlinkStore(str(tmp))
    chk(st.add_file_link(str(pdf), 0, "새", str(jpg))[0], "준비 — 링크를 더했다")
    chk(st.save() is True, "C 이 판 하이퍼링크 파일은 저장된다"); bg_write.flush()
    chk(len(json.loads(hp.read_text(encoding="utf-8"))["links"]["a.pdf"]["0"]) == 2, "C 저장 내용이 파일에 있다")
    ms = PM.PageMetaStore(str(tmp))
    ms.set_drawings(str(pdf), 0, [])
    chk(ms.save() is True, "C 이 판 꾸밈 파일은 저장된다"); bg_write.flush()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    try:
        bg_write.flush()
    except Exception:
        pass
    shutil.rmtree(str(tmp), ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
