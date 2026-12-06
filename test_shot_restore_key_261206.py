# -*- coding: utf-8 -*-
"""261205-68(점검 261205-66 L24, 스크린샷 SOT §10): 폐지한 설정 `restore_screenshots` — 읽는 곳이 없는 키라
기본값이 곳마다 달랐다(True·False). 남는 값은 모두 False(시작은 늘 빈 목록, 260906-3)로 하나.
- MainWindow 초기값·허용목록 저장(`app.py`)·옛 설정 이전(`settings_store._migrate_v5_to_v6`)·환경설정 [확인] 이 모두 False
- 키를 읽는 동작 코드는 없다(261205-91: -89 부터 저장 허용목록도 읽지 않고 False 고정 — `.get("restore_screenshots"` 0곳)
수정 전 코드로 실패(앞 둘이 True)."""
import os, re, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)          # 검사 작성 SOT §14.7.2 — 실제 설정 폴더를 쓰지 않게
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = os.path.dirname(os.path.abspath(__file__))
fails = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + (" - " + str(info) if info and not ok else ""))
    if not ok:
        fails.append(name)


def src(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


app = src("viewer/app.py")
vals = re.findall(r'"restore_screenshots"\s*:\s*(True|False)', app)
check("app.py 초기값 False", vals[:1] == ["False"], vals)
# 261205-91: -89(점검 261205-86 U1)부터 허용목록은 받은 값을 읽지 않고 고정값 False 를 둔다(옛 파일의 true 도 False)
gets = re.findall(r'prefs\.get\("restore_screenshots",\s*(True|False)\)', app)
check("app.py 저장 허용목록은 읽지 않고 False 고정", not gets and len(vals) >= 2 and set(vals) == {"False"}, (gets, vals))
check("app.py setdefault False", re.search(r'setdefault\("restore_screenshots",\s*False\)', app) is not None)

from viewer import settings_store as ss
d = ss._migrate_v5_to_v6({"preferences": {}, "schema_version": 5})
check("옛 설정 이전 False", d["preferences"].get("restore_screenshots") is False, d["preferences"].get("restore_screenshots"))

dlg = src("viewer/widgets/settings_dialog.py")
check("환경설정 [확인] False", re.search(r'"restore_screenshots"\s*:\s*False', dlg) is not None)

readers = [m for m in re.finditer(r'\.get\("restore_screenshots"', app)]
check("동작 코드가 읽지 않음", len(readers) == 0, len(readers))

print("ALL PASS" if not fails else "FAILED: %d" % len(fails))
sys.exit(1 if fails else 0)
