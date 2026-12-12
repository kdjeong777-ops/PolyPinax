# -*- coding: utf-8 -*-
"""file_tags.json 판 칸·여러 쓰는 쪽 합치기 (태그 SOT §6.2, 릴리스 SOT §2.4 ①③④⑥, 261211-51).

종전: 저장소 사본마다 처음 읽은 메모리 값을 통째로 써서, 둘이 번갈아 쓰면 나중 쪽이 먼저 쪽의 태그를 지웠다.
A. 같은 프로세스의 사본 둘이 번갈아 써도 둘의 태그가 모두 남는다
B. 다른 프로세스(실제 자식 파이썬)가 그 사이 써도 둘 다 남는다
C. 내가 지운 기록은 지워지고, 남이 더한 기록은 남는다
D. 판 칸이 더 큰 파일은 쓰지 않는다(판·내용 그대로), `newer` 가 켜진다
E. 판 칸 없는 옛 파일 — 기록은 그대로 읽히고, 쓰면 맨 위에 판 칸이 붙는다, `_meta` 는 메모리 기록에 없다
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication   # noqa: E402
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_tag_multiwriter_%d" % os.getpid())

from viewer import bg_write                     # noqa: E402
from viewer import tag_store as TS              # noqa: E402
from viewer.tag_store import TagStore           # noqa: E402

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


tmp = tempfile.mkdtemp(prefix="polypdf_tagmw_")


def fpath(name):
    return os.path.join(tmp, "docs", name)


def disk(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


try:
    # A — 같은 프로세스의 사본 둘
    p = os.path.join(tmp, "a", "file_tags.json")
    a, b = TagStore(p), TagStore(p)
    a.set(fpath("x.pdf"), ["가"])
    b.set(fpath("y.pdf"), ["나"])
    bg_write.flush()
    c = TagStore(p)
    chk(c.get(fpath("x.pdf")) == ["가"] and c.get(fpath("y.pdf")) == ["나"], "A 같은 프로세스 사본 둘 — 둘의 태그가 모두 남는다",
        str((c.get(fpath("x.pdf")), c.get(fpath("y.pdf")))))
    a.set(fpath("x.pdf"), ["가", "가2"])
    bg_write.flush()
    c = TagStore(p)
    chk(c.get(fpath("y.pdf")) == ["나"] and c.get(fpath("x.pdf")) == ["가", "가2"], "A 다시 써도 남의 기록(y)을 지우지 않는다",
        str((c.get(fpath("x.pdf")), c.get(fpath("y.pdf")))))

    # B — 다른 프로세스
    p2 = os.path.join(tmp, "b", "file_tags.json")
    m = TagStore(p2)
    m.set(fpath("m1.pdf"), ["본"])
    bg_write.flush()
    child = ("import sys; sys.path.insert(0, %r)\n"
             "from viewer.tag_store import TagStore\nfrom viewer import bg_write\n"
             "s = TagStore(%r); s.set(%r, ['명함쪽']); bg_write.flush()\n") % (HERE, p2, fpath("card.jpg"))
    r = subprocess.run([sys.executable, "-c", child], capture_output=True, timeout=60)
    chk(r.returncode == 0, "B 자식 프로세스가 썼다", r.stderr.decode("utf-8", "replace")[-300:])
    m.set(fpath("m2.pdf"), ["본2"])
    bg_write.flush()
    c = TagStore(p2)
    chk(c.get(fpath("card.jpg")) == ["명함쪽"] and c.get(fpath("m1.pdf")) == ["본"] and c.get(fpath("m2.pdf")) == ["본2"],
        "B 다른 프로세스가 그 사이 쓴 태그가 남는다", str(sorted(c._data)))
    chk(m.get(fpath("card.jpg")) == ["명함쪽"], "B 합친 뒤 내 메모리에도 남의 기록이 보인다")

    # C — 지우기
    r = subprocess.run([sys.executable, "-c", child.replace("card.jpg", "card2.jpg")], capture_output=True, timeout=60)
    m.set(fpath("m1.pdf"), [])
    bg_write.flush()
    c = TagStore(p2)
    chk(c.get(fpath("m1.pdf")) == [] and c.get(fpath("card2.jpg")) == ["명함쪽"], "C 내가 지운 기록은 지워지고 남이 더한 기록은 남는다",
        str(sorted(c._data)))

    # D — 새 판
    p3 = os.path.join(tmp, "d", "file_tags.json")
    os.makedirs(os.path.dirname(p3), exist_ok=True)
    raw = json.dumps({"_meta": {"v": 99, "w": "future"}, TagStore._key(fpath("n.pdf")): ["새판"]}, ensure_ascii=False)
    with open(p3, "w", encoding="utf-8") as f:
        f.write(raw)
    s = TagStore(p3)
    chk(getattr(s, "newer", False) is True and s.get(fpath("n.pdf")) == ["새판"], "D 새 판 파일은 읽히고 newer 가 켜진다")
    s.set(fpath("n2.pdf"), ["옛앱"])
    bg_write.flush()
    with open(p3, encoding="utf-8") as f:
        chk(f.read() == raw, "D 새 판 파일은 쓰지 않는다(판·내용 그대로)")

    # E — 판 칸 없는 옛 파일
    p4 = os.path.join(tmp, "e", "file_tags.json")
    os.makedirs(os.path.dirname(p4), exist_ok=True)
    k_old = TagStore._key(fpath("old.pdf"))
    with open(p4, "w", encoding="utf-8") as f:
        json.dump({k_old: ["옛"]}, f, ensure_ascii=False)
    s = TagStore(p4)
    chk(s.get(fpath("old.pdf")) == ["옛"] and not getattr(s, "newer", False), "E 옛 파일 기록은 그대로 읽힌다")
    s.set(fpath("new.pdf"), ["새"])
    bg_write.flush()
    d = disk(p4)
    chk(list(d)[0] == "_meta" and d["_meta"].get("v") == getattr(TS, "FILE_VERSION", None) and d.get(k_old) == ["옛"],
        "E 쓰면 맨 위에 판 칸이 붙고 옛 기록은 그대로", str(list(d)[:2]))
    s2 = TagStore(p4)
    chk("_meta" not in s2._data and "_meta" not in s2.tag_counts(), "E _meta 는 메모리 기록·태그 수에 없다")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    bg_write.flush()
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
