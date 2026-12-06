# -*- coding: utf-8 -*-
"""261205-43(점검 261205-14 M1·261205-39) 개인 설정 키 — 마스터 §8.2.0 '개인 항목'.

사람 이름·이 PC 의 폴더·파일별 답이 '배포용 기본값 만들기'(`extract_distributable_defaults`)에 섞이지 않고,
'기본값으로 초기화'(`merge_reset`)에서 지워지지 않는지 본다.

A. 최상위 개인 키 — annot_author·startup_path·shot_save_dir·patent_save_dir·folder_batch·ocr_layer_save·read_ocr_offer·glossary_dir(261207-1)
B. 묶음 안의 개인 칸 — convert_folder.dest_dir 만 빼고 지키며, 같은 묶음의 sub·skip 은 설정으로 남는다
C. 비밀 키·종전 개인 키는 그대로(회귀 없음)
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"      # 검사 작성 SOT §14.7 — Qt 를 쓰는 검사는 오프스크린
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)          # 검사 작성 SOT §14.7.2 의 3 — 실제 설정 폴더를 건드리지 않게(이 검사는 함수만 부른다)
from viewer import settings_store as S

fails = []
def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra)
    if not c:
        fails.append(m)

KEYS = {"annot_author": "작성자A", "startup_path": r"C:\x\start.pdf", "shot_save_dir": r"C:\x\shots",
        "patent_save_dir": r"C:\x\pat", "folder_batch": {"ocr": {"root": r"C:\x", "files": ["a.pdf"]}},
        "ocr_layer_save": {"c:/x/a.pdf": {"put": True}}, "read_ocr_offer": {"c:/x/a.pdf": "read"},
        "glossary_dir": r"C:\x\gl"}          # 261207-1(단어장 SOT §13): 단어장 폴더 위치 — 이 PC 의 경로
cur = {"schema_version": S.CURRENT_SCHEMA,
       "preferences": dict(KEYS, convert_folder={"sub": False, "skip": True, "dest_dir": r"C:\x\out"},
                           language="ko", anthropic_api_key="sk-test", text_size=11)}

# A·B·C — 배포용 기본값
out = S.extract_distributable_defaults(cur)
p = out["preferences"]
for k in KEYS:
    chk(k not in p, "A 배포 기본값에서 뺌: " + k)
cf = p.get("convert_folder") or {}
chk("dest_dir" not in cf, "B 배포 기본값 convert_folder.dest_dir 뺌", str(cf))
chk(cf.get("sub") is False and cf.get("skip") is True, "B 같은 묶음의 sub·skip 은 남음", str(cf))
chk("language" not in p and "anthropic_api_key" not in p, "C 종전 개인·비밀 키 그대로 뺌")
chk(p.get("text_size") == 11, "C 보통 설정은 남음")

# A·B — 초기화(배포 기본값 있음: 다른 PC 의 값이 들어 있어도 지금 값이 이긴다)
prof = {"preferences": {"annot_author": "배포자", "convert_folder": {"sub": True, "skip": False, "dest_dir": r"D:\other"},
                        "text_size": 9}}
r = S.merge_reset(cur, prof)["preferences"]
for k, v in KEYS.items():
    chk(r.get(k) == v, "A 초기화 뒤 지금 값 유지: " + k, str(r.get(k)))
rcf = r.get("convert_folder") or {}
chk(rcf.get("dest_dir") == r"C:\x\out", "B 초기화 뒤 dest_dir 은 지금 값", str(rcf))
chk(rcf.get("sub") is True and rcf.get("skip") is False, "B 초기화 뒤 sub·skip 은 기본값", str(rcf))
chk(r.get("text_size") == 9, "C 보통 설정은 기본값으로")

# B — 기본값 없이 초기화(공장값): 묶음은 dest_dir 만 남는다
r2 = S.merge_reset(cur, None)["preferences"]
chk(r2.get("convert_folder") == {"dest_dir": r"C:\x\out"}, "B 공장 초기화 — dest_dir 만 남음", str(r2.get("convert_folder")))

print("\n결과:", "ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.exit(1 if fails else 0)
