# -*- coding: utf-8 -*-
"""261203-18(텍스트 창 SOT §11.8 '실패'·'지우기'): 번역 기억 DB 를 되살린다.

종전 결함: 어떤 예외든 `broken` 이 되어 그 실행 내내 기억 없이 번역했고(쪽당 약 6.8초), 파일은 그대로 남았다.
[번역 기억 지우기]는 연결이 없으면 아무것도 하지 않는데 창에는 '지웠습니다' 가 떴다.

A 열 때 손상(DB 가 아닌 파일) → 지우고 새로 열어 기억이 된다
B 쓰는 중 손상(malformed) → 파일을 지우고 다음 호출이 새로 연다
C 잠김(다른 연결이 쥠) → 고장으로 두지 않고, 풀리면(RETRY_S 뒤) 다시 된다
D 새 파일을 여러 스레드가 함께 열어도(VACUUM 경합) 모두 열리고 auto_vacuum=INCREMENTAL
E 고장 표식이 선 채 [지우기] → 파일째 지우고 True, 그 뒤 다시 남긴다
F 메인 스레드에서 clear() 는 아무것도 지우지 않는다(False)
G 환경설정: 못 비웠으면 '지웠습니다' 를 띄우지 않는다

모두 배경 스레드에서 실제 MtMemory 를 부른다(메인 스레드는 DB 를 열지 않는다 — 응답성 SOT §4 ⑤).
"""
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from PyQt6.QtCore import QStandardPaths  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

from viewer import dbutil  # noqa: E402
from viewer.study import mt_memory  # noqa: E402

mt_memory.BUSY_MS = 300           # 잠김 갈래를 빨리
mt_memory.RETRY_S = 0.3

FAILS = []


def chk(ok, name, info=""):
    print(("PASS" if ok else "FAIL") + " - " + name + ("" if ok else "  " + str(info)))
    if not ok:
        FAILS.append(name)


def bg(fn):
    """배경 스레드에서 fn() — 결과 또는 예외."""
    box = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as e:      # noqa: BLE001
            box["e"] = e
    t = threading.Thread(target=run)
    t.start()
    t.join(30)
    if "e" in box:
        raise box["e"]
    return box.get("v")


TMP = Path(tempfile.mkdtemp(prefix="mtrec_"))


def roundtrip(mem, tag):
    def go():
        mem.put_many("en-ko", 1, [("ZQXA %s" % tag, "번역 %s" % tag)])
        got = mem.get_many("en-ko", 1, ["ZQXA %s" % tag])
        mem.close()
        return got
    return bg(go)


# ── A 열 때 손상 ──
pa = TMP / "a.db"
pa.write_bytes(b"this is not a sqlite database at all" * 100)
mem = mt_memory.MtMemory(pa, mid="m1")
got = roundtrip(mem, "a")
chk(got == {"ZQXA a": "번역 a"} and not mem.broken, "A 열 때 손상 → 지우고 새로, 기억이 된다", (got, mem.broken))


# ── B 쓰는 중 손상 ──
class _Malformed:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        raise __import__("sqlite3").DatabaseError("database disk image is malformed")

    executemany = execute

    def close(self):
        pass


pb = TMP / "b.db"
memb = mt_memory.MtMemory(pb, mid="m1")
roundtrip(memb, "b0")


def b_go():
    memb._local.conn = _Malformed()                 # 이 스레드의 연결이 손상을 낸다
    memb.put_many("en-ko", 1, [("ZQXA b1", "x")])  # → 손상 처리
    gone = not pb.exists()
    memb.put_many("en-ko", 1, [("ZQXA b2", "번역 b2")])
    got = memb.get_many("en-ko", 1, ["ZQXA b2", "ZQXA b0"])
    memb.close()
    return gone, got


gone, got = bg(b_go)
chk(gone and got == {"ZQXA b2": "번역 b2"} and not memb.broken,
    "B 쓰는 중 손상 → 파일을 지우고 다음 호출이 새로 연다(옛 내용 없음)", (gone, got, memb.broken))


# ── C 잠김 ──
pc = TMP / "c.db"
holder = dbutil.connect(pc, 300, row_factory=False)
holder.execute("PRAGMA journal_mode=DELETE")
holder.execute("CREATE TABLE IF NOT EXISTS x(a)")
holder.commit()
holder.execute("BEGIN EXCLUSIVE")
memc = mt_memory.MtMemory(pc, mid="m1")
got_locked = bg(lambda: memc.get_many("en-ko", 1, ["ZQXA c"]))
chk(got_locked == {} and not memc.broken, "C 잠김 — 그 호출만 건너뛰고 고장으로 두지 않는다", (got_locked, memc.broken))
holder.rollback()
holder.close()
import time  # noqa: E402
time.sleep(mt_memory.RETRY_S + 0.1)
got = roundtrip(memc, "c")
chk(got == {"ZQXA c": "번역 c"} and not memc.broken, "C 풀린 뒤 다시 남기고 찾는다", (got, memc.broken))


# ── D 새 파일 동시 열기 ──
pd = TMP / "d.db"
memd = mt_memory.MtMemory(pd, mid="m1")
bar = threading.Barrier(6)
res = []


def d_go(i):
    bar.wait()
    memd.put_many("en-ko", 1, [("ZQXA d%d" % i, "번역 d%d" % i)])
    res.append(memd.get_many("en-ko", 1, ["ZQXA d%d" % i]))
    memd.close()


ts = [threading.Thread(target=d_go, args=(i,)) for i in range(6)]
for t in ts:
    t.start()
for t in ts:
    t.join(30)
av = bg(lambda: memd._conn().execute("PRAGMA auto_vacuum").fetchone()[0])
chk(len(res) == 6 and all(len(r) == 1 for r in res) and not memd.broken and av == 2,
    "D 새 파일을 여섯 스레드가 함께 열어도 모두 열리고 auto_vacuum=INCREMENTAL", (res, memd.broken, av))


# ── E 고장 표식이 선 채 지우기 ──
pe = TMP / "e.db"
pe.write_bytes(b"garbage" * 500)
meme = mt_memory.MtMemory(pe, mid="m1")
meme.broken = True                           # 앞서 (권한 등으로) 고장 — 종전 clear() 는 아무것도 안 함
ok = bg(meme.clear)
chk(ok is True and not meme.broken, "E 고장인 채 [지우기] → True, 고장 표식 풂", (ok, meme.broken))
got = roundtrip(meme, "e")
chk(got == {"ZQXA e": "번역 e"}, "E 지운 뒤 다시 남긴다", got)


# ── F 메인 스레드 ──
pf = TMP / "f.db"
pf.write_bytes(b"garbage" * 500)
memf = mt_memory.MtMemory(pf, mid="m1")
chk(memf.clear() is False and pf.exists(), "F 메인 스레드 clear() 는 아무것도 지우지 않는다", pf.exists())


# ── G 환경설정 문구 ──
from viewer.widgets import settings_dialog as sd  # noqa: E402
try:
    dlg = sd.SettingsDialog({}, page="manage")
except Exception as e:      # noqa: BLE001
    dlg = None
    print("dialog:", e)
if dlg is not None and hasattr(dlg, "_on_mt_memory_cleared"):
    dlg._on_mt_memory_cleared(0, False)
    t_fail = dlg.lbl_mt_memory.text()
    dlg._on_mt_memory_cleared(0, True)
    t_ok = dlg.lbl_mt_memory.text()
    chk(t_fail != t_ok and "지웠습니다" not in t_fail and "지웠습니다" in t_ok,
        "G 못 비웠으면 '지웠습니다' 를 띄우지 않는다", (t_fail, t_ok))
    dlg.deleteLater()
else:
    chk(False, "G 환경설정 창을 만들 수 없음")

print("=== FAILURE (%d) ===" % len(FAILS) if FAILS else "ALL PASS")
sys.stdout.flush(); os._exit(1 if FAILS else 0)
