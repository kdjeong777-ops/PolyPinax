# -*- coding: utf-8 -*-
"""261201-15(릴리스 SOT §14.5 U12): `scripts/update_check.py` 가 채널을 고른다 — 기본은 실제 사용자의 stable.

종전 결함: 시험 프로필에 `update_channel: beta`·`explicit: True` 를 박아 두어, 1.0 이후 설정을 만진 적 없는
실제 사용자의 길(stable — `check_latest` 의 정식판만 고르기)을 이 도구로 볼 수 없었다. 수정 전 코드로 A·B 가 실패한다.

A. 옵션 없이 부르면 목표 판을 `check_latest(channel="stable")` 로 고르고, 심을 설정이 stable·explicit False
B. `--channel beta` 면 beta·explicit True
C. 심을 stable 설정이 앱 기본값(app.py 의 setdefault)과 같다 — 앱 시작의 '1.0 전환 1회' 가 바꾸지 않는 값
D. 준비됨 판정(`registered`)이 앱이 쓰는 instances 파일 모양(instance_link — 이름에 '-<pid>-', 내용 {"server","pid"})을 알아본다
"""
import os, sys, json, re, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scripts"))
from pathlib import Path

import update_check as uc

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


calls = []


def fake_latest(repo, channel="stable", **_k):
    calls.append(channel)
    return {"version": "0.0.1", "tag": "v0.0.1"}     # 낮은 판 — main() 이 '높지 않다' 로 멈춘다(네트워크·설치 없음)


uc._upd.check_latest = fake_latest


def run(*argv):
    calls.clear()
    sys.argv = ["update_check.py", *argv]
    try:
        uc.main()
    except SystemExit as e:
        return str(e)
    return ""


# A
msg = run("portable", "--from", "v1.1.0")
chk(calls == ["stable"], "A 기본 채널로 목표를 고른다 = stable", calls)
chk(uc.SEED.get("update_channel") == "stable" and uc.SEED.get("update_channel_explicit") is False,
    "A 심을 설정 = stable·explicit False", uc.SEED)
chk("높지 않다" in msg, "A 낮은 목표면 멈춘다", msg)

# B
run("installed", "--from", "v1.1.0", "--channel", "beta")
chk(calls == ["beta"], "B --channel beta 로 목표를 고른다", calls)
chk(uc.SEED.get("update_channel") == "beta" and uc.SEED.get("update_channel_explicit") is True,
    "B 심을 설정 = beta·explicit True", getattr(uc, "SEED", None))

# C
src = Path(HERE, "viewer", "app.py").read_text(encoding="utf-8")
m1 = re.search(r'setdefault\("update_channel",\s*"(\w+)"\)', src)
m2 = re.search(r'setdefault\("update_channel_explicit",\s*(\w+)\)', src)
try:
    st = uc.seed_for("stable")
except Exception as e:
    st = {"err": repr(e)}
chk(bool(m1 and m2) and st.get("update_channel") == m1.group(1) and str(st.get("update_channel_explicit")) == m2.group(1),
    "C stable 설정 = 앱 기본값", (m1 and m1.group(1), m2 and m2.group(1), st))

# D
with tempfile.TemporaryDirectory() as d:
    data = Path(d)
    chk(not uc.registered(data, 4321), "D instances 폴더가 아직 없으면(배경 쓰기 전) 미등록")
    (data / "instances").mkdir()
    (data / "instances" / "polypdf-user-4321-0.json").write_text(
        json.dumps({"server": "polypdf-user-4321-0", "pid": 4321}), encoding="utf-8")
    chk(uc.registered(data, 4321), "D 앱 모양의 instances 파일을 알아본다")
    chk(not uc.registered(data, 99), "D 다른 pid 는 아니다")
    chk(not uc.registered(data, 432), "D pid 숫자 일부(432 ⊂ 4321)는 아니다")

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.exit(1 if fails else 0)
