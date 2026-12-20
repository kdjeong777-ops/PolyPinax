# -*- coding: utf-8 -*-
"""태그 파일을 읽지 못할 때 남의 기록을 덮지 않는다 (태그 SOT §6.2 의 9, 261211-253).

D1 남이 쓴 뒤 내가 저장하는 순간 파일을 읽지 못하면(잠김·머리만 읽힘·빈 글·깨진 글) 쓰지 않고 미뤘다가, 풀리면 둘 다 남는다
D2 처음 읽기부터 실패해 빈 메모리로 시작해도(판 칸 있는 파일·없는 옛 파일) 저장이 파일 전체를 내 몇 건으로 바꾸지 않는다
D3 다시 해 보기 타이머 — 다른 변경이 없어도 풀리면 저절로 쓴다
D4 앱 종료(bg_write.flush) — 그 사이 풀리면 쓴다 / 끝내 못 읽으면 unsaved 파일로 남겼다가 다음 실행에서 얹는다
D5 오래 깨진 파일 — broken 사본을 남기고 내 값으로 쓴다(영영 못 쓰지 않는다)
"""
import builtins
import glob
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["POLYPDF_PROFILE"] = "test"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication   # noqa: E402
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_tag_unread_%d" % os.getpid())

from viewer import bg_write, settings_store     # noqa: E402
from viewer.tag_store import TagStore           # noqa: E402

fails, logs = [], []
settings_store._log_error = logs.append


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


tmp = tempfile.mkdtemp(prefix="polypdf_tagunread_")
A, B, C = (os.path.join(tmp, "docs", n) for n in ("a.jpg", "b.jpg", "c.jpg"))
n_case = [0]
real_open, real_read = builtins.open, Path.read_text


class Lock:
    """그 파일을 다른 프로그램이 쥔 것처럼 — 읽기만 막는다(head=False 면 머리는 읽히고 전체 읽기만 막힘)."""
    def __init__(self, p, head=True):
        self.p, self.head = str(p), head

    def __enter__(self):
        p, head = self.p, self.head

        def bad_open(f, *a, **k):
            mode = a[0] if a else k.get("mode", "r")
            if head and str(f) == p and "w" not in mode:
                raise PermissionError(13, "locked", str(f))
            return real_open(f, *a, **k)

        def bad_read(self_, *a, **k):
            if str(self_) == p:
                raise PermissionError(13, "locked")
            return real_read(self_, *a, **k)
        builtins.open, Path.read_text = bad_open, bad_read
        return self

    def __exit__(self, *e):
        builtins.open, Path.read_text = real_open, real_read


def case():
    n_case[0] += 1
    d = os.path.join(tmp, str(n_case[0]))
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "file_tags.json")


def on_disk(p):
    bg_write.flush()
    try:
        d = json.loads(real_read(Path(p), encoding="utf-8"))
    except Exception:
        return None
    d.pop("_meta", None)
    return {os.path.basename(k): (v if isinstance(v, list) else v.get("manual")) for k, v in d.items()}


def fast(s, broken=False):
    s.RETRY_S = (0.05, 0.05)
    if broken:
        s.BROKEN_AFTER_S = 0.0


try:
    # D1 — 남이 쓴 뒤 저장하는 순간 읽지 못함
    for why in ("잠김", "머리만 읽힘", "빈 글", "깨진 글"):
        p = case()
        up, other = TagStore(p), TagStore(p)
        fast(up)
        up.set(A, ["기존"]); bg_write.flush()
        other._load(); other.set(C, ["남이"]); bg_write.flush()      # 다른 프로그램이 막 씀
        good = real_read(Path(p), encoding="utf-8")
        if why in ("잠김", "머리만 읽힘"):
            with Lock(p, head=(why == "잠김")):
                up.set(B, ["내것"])
                bg_write.flush()
        else:
            Path(p).write_text("" if why == "빈 글" else '{"_meta": {"v": 2, "w": "zz"}, "x', encoding="utf-8")
            up.set(B, ["내것"])
            bg_write.flush()
            now = real_read(Path(p), encoding="utf-8")
            Path(p).write_text(good, encoding="utf-8")                # 쓰는 중이던 글이 끝남
            chk(now in ("", '{"_meta": {"v": 2, "w": "zz"}, "x'), "D1 %s — 읽지 못한 동안 쓰지 않는다" % why, repr(now[:60]))
        d = on_disk(p)
        chk(d and d.get("c.jpg") == ["남이"], "D1 %s — 남이 막 쓴 기록이 남는다" % why, str(d))
        chk(up.get(B) == ["내것"], "D1 %s — 메모리의 내 변경은 그대로 보인다" % why, str(up.get(B)))
        up.set(A, ["기존", "더"])                                      # 다음 아무 저장
        d = on_disk(p)
        chk(d == {"a.jpg": ["기존", "더"], "b.jpg": ["내것"], "c.jpg": ["남이"]}, "D1 %s — 풀린 뒤 저장하면 둘 다" % why, str(d))

    # D2 — 처음부터 읽지 못함
    for why, meta in (("판 칸 있음", True), ("옛 파일(판 칸 없음)", False)):
        p = case()
        seed = {os.path.normcase(os.path.abspath(x)): [n] for x, n in ((A, "에이"), (C, "씨"))}
        if meta:
            seed = dict({"_meta": {"v": 2, "w": "first"}}, **seed)
        Path(p).write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
        with Lock(p):
            s = TagStore(p)
            fast(s)
            s.set(B, ["비"])
            bg_write.flush()
        d = on_disk(p)
        chk(d and d.get("a.jpg") == ["에이"] and d.get("c.jpg") == ["씨"], "D2 %s — 빈 메모리로 시작해도 파일을 덮지 않는다" % why, str(d))
        s.set(B, ["비", "둘"])
        d = on_disk(p)
        chk(d == {"a.jpg": ["에이"], "b.jpg": ["비", "둘"], "c.jpg": ["씨"]}, "D2 %s — 풀린 뒤 저장하면 디스크 값 위에 내 것" % why, str(d))
        chk(s.get(A) == ["에이"], "D2 %s — 메모리도 디스크 값으로 채워진다" % why, str(s.get(A)))

    # D3 — 다시 해 보기 타이머
    from PyQt6.QtCore import QCoreApplication as QCA
    app = QCA.instance() or QCA(sys.argv)
    p = case()
    up, other = TagStore(p), TagStore(p)
    fast(up)
    up.set(A, ["기존"]); bg_write.flush()
    other._load(); other.set(C, ["남이"]); bg_write.flush()
    with Lock(p):
        up.set(B, ["내것"])
        bg_write.flush()
    end = time.monotonic() + 3
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    d = on_disk(p)
    chk(d == {"a.jpg": ["기존"], "b.jpg": ["내것"], "c.jpg": ["남이"]}, "D3 다른 변경 없이도 풀리면 저절로 쓴다", str(d))
    chk(sum("미룸" in str(x) for x in logs) >= 1, "D3 미룬 것을 error.log 에 남긴다", str(logs[-3:]))

    # D4 — 앱 종료
    p = case()
    up, other = TagStore(p), TagStore(p)
    up.RETRY_S = (60,)                                                   # 타이머가 먼저 돌지 않게
    up.set(A, ["기존"]); bg_write.flush()
    other._load(); other.set(C, ["남이"]); bg_write.flush()
    with Lock(p):
        up.set(B, ["내것"])
        bg_write.flush()                                                 # 종료 때 flush — 1초 다시 해 봐도 잠김
    side = os.path.join(os.path.dirname(p), "file_tags.unsaved.json")
    chk(os.path.exists(side), "D4 끝내 못 읽으면 unsaved 파일을 남긴다")
    if hasattr(bg_write, "remove_flush_hook"):                           # 여기서 프로세스가 끝났다(up 은 더 없다)
        bg_write.remove_flush_hook(up._flush_hook)
    up._dirty = False
    d = on_disk(p)
    chk(d and d.get("c.jpg") == ["남이"] and "b.jpg" not in d, "D4 그래도 파일은 덮지 않는다", str(d))
    nxt = TagStore(p)                                                    # 다음 실행
    bg_write.flush()
    d = on_disk(p)
    chk(d == {"a.jpg": ["기존"], "b.jpg": ["내것"], "c.jpg": ["남이"]}, "D4 다음 실행에서 내 변경이 얹힌다", str(d))
    chk(nxt.get(B) == ["내것"] and not os.path.exists(side), "D4 얹은 뒤 unsaved 파일을 지운다", str((nxt.get(B), os.path.exists(side))))
    # 종료 중에 풀리면 바로 쓴다
    p = case()
    up, other = TagStore(p), TagStore(p)
    up.RETRY_S = (60,)
    up.set(A, ["기존"]); bg_write.flush()
    other._load(); other.set(C, ["남이"]); bg_write.flush()
    lk = Lock(p).__enter__()
    try:
        up.set(B, ["내것"])
    finally:
        lk.__exit__()
    d = on_disk(p)                                                       # flush = 종료
    chk(d == {"a.jpg": ["기존"], "b.jpg": ["내것"], "c.jpg": ["남이"]}, "D4 종료 때 풀려 있으면 미룬 쓰기를 한다", str(d))

    # D5 — 오래 깨진 파일
    p = case()
    s = TagStore(p)
    fast(s, broken=True)
    s.set(A, ["기존"]); bg_write.flush()
    Path(p).write_text("{깨짐", encoding="utf-8")
    for _ in range(4):
        s.set(B, ["내것"] + ["x"] * _)
        bg_write.flush()
    d = on_disk(p)
    chk(d is not None and d.get("a.jpg") == ["기존"] and d.get("b.jpg"), "D5 오래 깨진 파일은 내 값으로 고쳐 쓴다", str(d))
    bk = glob.glob(os.path.join(os.path.dirname(p), "file_tags.broken-*.json"))
    chk(len(bk) == 1 and real_read(Path(bk[0]), encoding="utf-8") == "{깨짐", "D5 깨진 글은 broken 사본으로 남긴다", str(bk))
finally:
    builtins.open, Path.read_text = real_open, real_read
    bg_write.flush()
    shutil.rmtree(tmp, ignore_errors=True)

print("\nRESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
sys.exit(1 if fails else 0)
