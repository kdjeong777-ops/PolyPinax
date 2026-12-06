# -*- coding: utf-8 -*-
"""261207-2(점검 261205-99 F3·U2 사용자 결정 '옮기기 넣기') — 옛 저장소에 묶인 업데이트 설정·구성요소 저장소 (릴리스 SOT §14.5 '옛 이름 읽기', 마스터 §8.2).

옛 판에서 손으로 넣은 `update_repo` 가 보관된 옛 저장소(`branding.OLD_REPO`, 1.1.1 까지)로 남으면 그 PC 는 새 판을 못 보고,
구성요소(번역 모델 등)도 그 저장소에서 찾았다.
A. 설정 판 19 옮기기 — `update_repo == OLD_REPO`(공백·대소문자 무시)면 비우고, 다른 저장소는 그대로
B. 실제 길 — 판 18 settings.json 을 `load()` 로 읽으면 비워져 있고 백업이 남는다
C. 구성요소 — `update_repo` 가 무엇이든 설치 함수는 `branding.COMPONENTS_REPO` 에서 찾는다(실제 `install_ffmpeg` 길)
"""
import os, sys, json, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"      # 검사 작성 SOT §14.7
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)          # 검사 작성 SOT §14.7.2 의 3 — 실제 설정 폴더를 쓰지 않게
from viewer import settings_store as S, branding as B, components as C

fails = []
def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra if not c else "")
    if not c:
        fails.append(m)

OLD, NEW = B.OLD_REPO, B.COMPONENTS_REPO
chk(S.CURRENT_SCHEMA >= 19, "A 설정 판이 19 이상", str(S.CURRENT_SCHEMA))

# A — 옮기기
def mig(repo):
    d = {"schema_version": 18, "preferences": {"update_repo": repo, "language": "ko"}}
    return S._migrate(d)
for v in (OLD, "  " + OLD.upper() + " ", OLD.lower()):
    out = mig(v)
    chk(out["preferences"].get("update_repo") == "", "A 옛 저장소 값은 비움: %r" % v, repr(out["preferences"].get("update_repo")))
out = mig("someone/fork")
chk(out["preferences"].get("update_repo") == "someone/fork", "A 다른 저장소는 그대로", repr(out["preferences"].get("update_repo")))
out = mig("")
chk(out["preferences"].get("update_repo") == "", "A 빈 값은 빈 값")
chk(out["preferences"].get("language") == "ko", "A 다른 설정은 그대로")
out = S._migrate({"schema_version": 18})
chk(out.get("schema_version", 0) >= 19, "A preferences 가 없어도 판이 오른다", str(out.get("schema_version")))
out = S._migrate({"schema_version": 18, "preferences": {"update_repo": OLD}})
again = S._migrate(dict(out, schema_version=18))
chk(again["preferences"].get("update_repo") == "", "A 두 번 해도 같다(idempotent)")

# B — 실제 load 길
tmp = tempfile.mkdtemp(prefix="polypdf_update_repo_")
_ov = S._DIR_OVERRIDE
try:
    S._DIR_OVERRIDE = tmp
    with open(os.path.join(tmp, "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"schema_version": 18, "preferences": {"update_repo": OLD}}, f, ensure_ascii=False)
    d = S.load()
    chk((d.get("preferences") or {}).get("update_repo") == "", "B load() 뒤 옛 저장소 값이 비어 있다",
        repr((d.get("preferences") or {}).get("update_repo")))
    chk(os.path.exists(os.path.join(tmp, "settings.v18.bak.json")), "B 옮기기 전 원본 백업이 남는다(종전 규칙)")
finally:
    S._DIR_OVERRIDE = _ov
    shutil.rmtree(tmp, ignore_errors=True)

# C — 구성요소 저장소(실제 설치 함수 길, 내려받기는 가짜)
seen = []
_assets, _dl = C._assets, C._download
try:
    C._assets = lambda repo, timeout=8.0: (seen.append(repo), {})[1]
    for r in (OLD, "someone/fork", ""):
        seen.clear()
        C.install_ffmpeg(r)
        chk(seen == [NEW], "C install_ffmpeg(%r) 는 COMPONENTS_REPO 에서 찾는다" % r, str(seen))
    chk(C.repo_or_default(OLD) == NEW, "C repo_or_default 는 인자를 보지 않는다")
finally:
    C._assets, C._download = _assets, _dl

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
