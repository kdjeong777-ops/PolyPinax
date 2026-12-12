# -*- coding: utf-8 -*-
"""휴대용 zip 의 PolyNote 진입·설치 시험 안내 (릴리스 SOT 휴대용 행·U18, 261211-76 — 점검 261211-72 K24·K25).

A. 휴대용 표식 안내에 PolyNote = `--note`·배치 파일 이름(ASCII 만 — 261010-2)
B. release.yml 의 PolyNote 배치 파일 줄을 실제 PowerShell 로 돌려 — ASCII·BOM 없음·CRLF·`start "" "%~dp0<exe>.exe" --note`,
   휴대용 폴더를 만든 뒤·휴대용 zip 압축 앞(전체·update zip 길에는 없음), 설치본 [Icons] 에는 .bat 없음
C. release_test.py FOCUS 의 설치 줄이 바로가기 셋(PolyPinax·PolyNote·PolyCardex)을 사람이 볼 것으로 말한다
"""
import os, sys, subprocess, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scripts"))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


from viewer.notes import standalone as note_sa
from viewer.bizcard import standalone as card_sa
yml = open(os.path.join(HERE, ".github", "workflows", "release.yml"), encoding="utf-8").read()
iss = open(os.path.join(HERE, "installer", "PolyPDF.iss"), encoding="utf-8").read()
bat_name = note_sa.APP_TITLE + ".bat"

# ── A ──
print("=== A. 표식 안내 ===")
seg = yml[yml.index("portable mode marker"):yml.index("Out-File -FilePath \"$pst")]
chk("--note" in seg and note_sa.APP_TITLE in seg and bat_name in seg, "A 표식 안내에 PolyNote = --note·배치 파일 이름")
chk(all(ord(ch) < 128 for ch in seg), "A 표식 글은 ASCII 만")

# ── B ──
print("=== B. 배치 파일 ===")
yl = yml.splitlines()
i1 = next((i for i, ln in enumerate(yl) if bat_name + '"' in ln and "Out-File" in ln), -1)
i0 = next((i for i in range(i1, -1, -1) if yl[i].strip().startswith("@('@echo off'")), -1) if i1 >= 0 else -1
chk(i0 >= 0 and i1 > i0, "B release.yml 에 PolyNote 배치 파일을 쓰는 줄", bat_name)
p_port = yml.find('$port = "$env:ASSET_PFX')
p_copy = yml.find('Copy-Item "dist\\$env:APP_EXE" "$pst\\$env:APP_EXE"')
p_zip = yml.find('Compress-Archive -Path "$pst\\$env:APP_EXE"')
p_bat = sum(len(x) + 1 for x in yl[:i0]) if i0 >= 0 else -1
chk(0 <= p_port < p_copy < p_bat < p_zip, "B 휴대용 폴더를 만든 뒤·휴대용 zip 압축 앞")
chk(bat_name not in yml[:max(p_port, 0)], "B 전체·update zip 길에는 배치 파일 없음")
icons = iss[iss.index("\n[Icons]"):iss.index("\n[Registry]")]
chk(".bat" not in icons, "B 설치본 [Icons] 에는 배치 파일 없음(설치본은 바로가기)")
chk(card_sa.APP_TITLE + ".bat" in yml, "B 명함 배치 파일도 그대로")
if os.name == "nt" and i0 >= 0 and i1 > i0:
    tmp = tempfile.mkdtemp(prefix="notebat_")
    os.makedirs(os.path.join(tmp, "PolyPinax"))
    ps = "$ErrorActionPreference='Stop'; $env:APP_EXE='PolyPinax'; $pst='%s'\n" % tmp + "\n".join(yl[i0:i1 + 1])
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=60)
    bat = os.path.join(tmp, "PolyPinax", bat_name)
    raw = open(bat, "rb").read() if os.path.exists(bat) else b""
    chk(r.returncode == 0 and raw, "B PowerShell 로 돌리면 파일이 생긴다", r.stderr.decode("cp949", "replace")[:300])
    chk(raw and all(b < 128 for b in raw) and not raw.startswith(b"\xef\xbb\xbf"), "B ASCII·BOM 없음")
    chk(raw and b"\r\n" in raw and raw.count(b"\n") == raw.count(b"\r\n"), "B 줄 끝 CRLF")
    txt = raw.decode("ascii", "replace").splitlines()
    chk(txt == ["@echo off", 'start "" "%~dp0PolyPinax.exe" --note'], "B 내용 = 배치 파일 자리 기준 exe --note, start 로 창 닫힘", str(txt))
    shutil.rmtree(tmp, ignore_errors=True)

# ── C ──
print("=== C. 설치 시험 안내 ===")
import release_test
inst = [what for paths, what, _t in release_test.FOCUS if "installer/" in paths]
chk(len(inst) == 1, "C FOCUS 에 설치 줄 하나")
chk(inst and all(n in inst[0] for n in ("PolyPinax", note_sa.APP_TITLE, card_sa.APP_TITLE, "--note", "--bizcard")),
    "C 설치 줄이 바로가기 셋을 말한다", str(inst))

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.exit(1 if fails else 0)
