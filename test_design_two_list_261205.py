# -*- coding: utf-8 -*-
"""좌/우 두 목록 고르기 창은 디자인 SOT §4.9 하나 (261205-23, 사용자 지시 '좌/우 창 형식으로 항목을 선택하는 경우
앞으로도 통일된 UI가 되도록 SOT로 정리해').

A `viewer/` 에서 두 목록 창(공용 `TransferButtons` 를 쓰거나, 목록 둘 + 꺾쇠 단추를 직접 만든 창)을 찾아
  디자인 SOT §4.9.2 창 목록에 모두 있는지 — 새 창이 목록 밖에서 따로 단추를 만들면 실패.
B §4.9.2 '가운데' 칸이 `TransferButtons` 인 창은 코드가 실제로 그것을 쓰고, '직접' 인 창은 쓰지 않는다(표가 코드와 같다).
C 디자인 SOT §1 원칙에 상위 규칙 줄, §4.9.1 창 틀 표가 있다.
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOT = ROOT.parent / "화면 디자인 작업 계획서.md"
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL") + " - " + msg + ("  " + str(extra) if extra and not cond else ""))
    if not cond:
        fails.append(msg)


LIST_BASES = {"QListWidget", "QTreeWidget", "QListView", "QTreeView"}


def _name(f):
    return f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")


def scan(path: Path):
    """(TransferButtons 를 쓰나, 목록 둘 + 꺾쇠 단추를 직접 만드나)."""
    src = path.read_text(encoding="utf-8")
    uses_tb = "TransferButtons(" in src
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return uses_tb, False
    local = set()
    for n in ast.walk(tree):                                  # 이 파일의 목록 갈래(_DropList 등)
        if isinstance(n, ast.ClassDef) and any(_name(b) in LIST_BASES for b in n.bases):
            local.add(n.name)
    lists = arrows = 0
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        nm = _name(n.func)
        if nm in LIST_BASES or nm in local:
            lists += 1
        if nm == "QPushButton":                               # QPushButton(themed_icon("chevron_right"…), …)
            for sub in ast.walk(n):
                if isinstance(sub, ast.Constant) and sub.value in ("chevron_right", "chevron_left"):
                    arrows += 1
                    break
    return uses_tb, (lists >= 2 and arrows >= 1)


found = {}
for p in sorted((ROOT / "viewer").rglob("*.py")):
    if p.name == "transfer_buttons.py":
        continue
    tb, direct = scan(p)
    if tb or direct:
        found[p.name] = "tb" if tb else "direct"
print("찾은 두 목록 창:", found)
chk(len(found) >= 6, "A 두 목록 창을 찾는다(지금 여섯 — 찾기가 죽지 않았나)", str(found))

text = SOT.read_text(encoding="utf-8") if SOT.exists() else ""
m = re.search(r"(?ms)^#### 4\.9\.2 .*?(?=^#{2,4} )", text)
sec = m.group(0) if m else ""
chk(bool(sec), "A 디자인 SOT 에 §4.9.2 창 목록 절이 있다")
rows = {}
for line in sec.splitlines():
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    if len(cells) >= 3:
        fm = re.search(r"`([\w]+\.py)`", cells[1])
        if fm:
            rows[fm.group(1)] = cells[2]
miss = sorted(set(found) - set(rows))
chk(not miss, "A 두 목록 창은 모두 §4.9.2 창 목록에 있다(새 창은 §4.9.1 을 따르고 한 줄 넣는다)", str(miss))
for f, mid in sorted(rows.items()):
    says_tb = mid.startswith("`TransferButtons`")
    real = found.get(f)
    chk(real is not None, "B [%s] 표의 창이 코드에서 두 목록 창으로 잡힌다" % f, str(real))
    if real:
        chk(says_tb == (real == "tb"), "B [%s] '가운데' 칸(%s)이 코드와 같다" % (f, mid[:30]), real)

m1 = re.search(r"(?ms)^## 1\. 목표와 원칙.*?(?=^---)", text)
chk(bool(m1) and "§4.9" in m1.group(0) and "test_design_two_list_261205.py" in m1.group(0),
    "C §1 원칙에 '두 목록 창은 §4.9 하나' 상위 규칙")
m91 = re.search(r"(?ms)^#### 4\.9\.1 .*?(?=^#{2,4} )", text)
body = m91.group(0) if m91 else ""
chk(all(k in body for k in ("찾기 칸", "두 번 누르기", "Enter", "Delete", "차례 단추", "이미 고른 것", "빈 상태", "아래 단추")),
    "C §4.9.1 창 틀 표 — 찾기·두 번 누르기·키·차례·이미 고른 것·빈 상태·아래 단추")

print("FAILURES:", len(fails))
for f in fails:
    print("  -", f)
sys.exit(1 if fails else 0)
