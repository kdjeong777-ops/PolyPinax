# -*- coding: utf-8 -*-
"""같은 사진의 태그를 두 저장소가 고칠 때·여러 장 추가 되돌리기 (태그 SOT §6.2 의 3·§8.1.1, 261211-244).

L1 다른 창(사본)·다른 프로세스가 방금 붙인 태그가 여러 장 추가·한 장 편집·떼기 뒤에도 남는다
L2 되돌리기는 추가가 붙인 것만 뺀다(원래 있던 자동 태그를 그사이 📌 로 고정했어도 남는다)
L3 추가가 풀어 준 거절은 되돌리면 돌아오고, 그사이 사용자가 바꾼 거절은 그대로
R  읽기에 실패해도(잠김·빈 글·깨진 글) 메모리의 태그와 저장 안 한 변경이 남는다
S  3,000장 — 남이 쓴 뒤 다시 읽고 더하기·되돌리기가 1초 안
"""
import os
import shutil
import subprocess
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
QCoreApplication.setApplicationName("polypdf_tag_same_%d" % os.getpid())

from viewer import bg_write                     # noqa: E402
from viewer.tag_store import TagStore           # noqa: E402

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


tmp = tempfile.mkdtemp(prefix="polypdf_tagsame_")
A, B, C = (os.path.join(tmp, "docs", n) for n in ("a.jpg", "b.jpg", "c.jpg"))
n_case = [0]


def pair(seed=None):
    """같은 파일을 여는 저장소 둘(위·아래 책갈피창)."""
    n_case[0] += 1
    p = os.path.join(tmp, str(n_case[0]), "file_tags.json")
    s = TagStore(p)
    for f, rec in (seed or {}).items():
        s.put_record(f, rec)
    bg_write.flush()
    return p, TagStore(p), TagStore(p)


def child(p, body):
    """다른 프로세스(PolyCardex·PolyNote 처럼)."""
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\nfrom viewer.tag_store import TagStore\nfrom viewer import bg_write\n"
                        "s = TagStore(%r)\n%s\nbg_write.flush()\n" % (HERE, p, body)], capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-400:]


try:
    # L1 — 여러 장 추가
    p, up, low = pair({A: ["기존"]})
    low.set(A, ["기존", "가"])                              # 아래 창의 '해시태그 편집'
    ch = up.add_manual([A, B], ["나"])
    bg_write.flush()
    f = TagStore(p)
    chk(f.get_manual(A) == ["기존", "가", "나"] and f.get_manual(B) == ["나"], "L1 아래 창이 방금 붙인 태그가 남는다", str((f.get_manual(A), f.get_manual(B))))
    chk(up.get_manual(A) == ["기존", "가", "나"], "L1 위 창의 메모리에도", str(up.get_manual(A)))
    low.set(B, low.get_manual(B) + ["다"])                 # 추가 뒤 아래 창(아직 다시 읽지 않음)이 B 에
    up.undo_add(ch)
    bg_write.flush()
    f = TagStore(p)
    chk(f.get_manual(A) == ["기존", "가"] and f.get_manual(B) == ["다"], "L1 되돌려도 그사이 아래 창이 붙인 것은 남는다", str((f.get_manual(A), f.get_manual(B))))

    p, up, low = pair({A: ["기존"]})
    child(p, "s.set(%r, ['기존', '명함쪽'])" % A)
    up.add_manual([A, B], ["나"])
    bg_write.flush()
    chk(TagStore(p).get_manual(A) == ["기존", "명함쪽", "나"], "L1 다른 프로세스가 방금 붙인 것도", str(TagStore(p).get_manual(A)))
    low.add_manual([A], ["명함쪽"])
    chk(low.get_manual(A).count("명함쪽") == 1, "L1 이미 있는지도 새로 읽은 값으로 본다", str(low.get_manual(A)))

    # L1 — 한 장 편집·떼기·자동 태그(같은 길 `_sync_with_disk`)
    p, up, low = pair({A: ["기존", "뺄것"]})
    low.set(A, ["기존", "뺄것", "가"])
    up.set(A, ["기존", "나"])                              # 위 창은 '뺄것' 을 떼고 '나' 를 붙였다
    bg_write.flush()
    f = TagStore(p)
    chk(sorted(f.get_manual(A)) == ["가", "기존", "나"], "L1 한 장 편집 — 붙인 것·뗀 것·남이 붙인 것 모두 맞다", str(f.get_manual(A)))
    p, up, low = pair({A: {"manual": [], "auto": ["자동1", "자동2"]}})
    low.reject(A, ["자동1"])
    up.set(A, ["직접"])
    bg_write.flush()
    f = TagStore(p)
    chk(f.get_manual(A) == ["직접"] and f.get_auto(A) == ["자동2"] and f.get_rejected(A) == ["자동1"], "L1 남이 뺀 자동 태그가 되살아나지 않는다", str(f.record(A)))
    p, up, low = pair({A: {"manual": ["직접"], "auto": ["자동1"]}})
    low.reject(A, ["자동1"])
    up.set_auto(A, ["자동1", "자동3"])                      # 자동 부여가 옛 거절 목록으로 다시 계산
    bg_write.flush()
    f = TagStore(p)
    chk(f.get_auto(A) == ["자동3"] and f.get_rejected(A) == ["자동1"] and f.get_manual(A) == ["직접"], "L1 자동 부여가 남이 막 뺀 태그를 다시 붙이지 않는다", str(f.record(A)))
    p, up, low = pair({A: ["기존"], B: ["비"]})
    low.set(B, ["비", "가"])
    up.set(A, [])
    bg_write.flush()
    f = TagStore(p)
    chk(f.get(A) == [] and f.get(B) == ["비", "가"], "L1 내가 지운 기록은 지워진다", str(sorted(f._data)))

    # L2 — 원래 있던 자동 태그를 그사이 고정
    p, up, low = pair({A: {"manual": [], "auto": ["포장"]}, B: {"manual": [], "auto": ["포장"]}})
    r0 = up.record(B)
    ch = up.add_manual([A, B], ["포장", "칼라"])
    up.promote(A, ["포장"])
    n = up.undo_add(ch)
    chk(up.get(A) == ["포장"] and up.record(B) == r0 and n == 2, "L2 되돌려도 원래 있던 #포장 은 남는다", str((up.record(A), up.record(B), n)))
    p, up, low = pair({A: {"manual": [], "auto": ["포장"]}})
    ch = up.add_manual([A], ["칼라"])
    up.set(A, ["칼라", "포장", "나중"])
    up.undo_add(ch)
    chk(up.get_manual(A) == ["포장", "나중"], "L2 그사이 붙인 것도 남는다", str(up.record(A)))

    # L3 — 풀린 거절
    seed = {"manual": ["기존"], "rejected": ["칼라", "놔둠"]}
    p, up, low = pair({A: seed, B: seed, C: seed})
    ch = up.add_manual([A, B, C], ["칼라"])
    chk(up.get_rejected(A) == ["놔둠"], "L3 준비 — 추가가 거절을 푼다", str(up.record(A)))
    up.set(A, up.get_manual(A) + ["나중"])
    up.reject(B, ["새거절"])                                # 사용자가 일부러 더한 거절
    v = up.record(C); v["rejected"] = []; v["manual"] = v["manual"] + ["놔둠"]; up.put_record(C, v)   # '놔둠' 을 일부러 다시 붙였다
    up.undo_add(ch)
    chk(up.get_manual(A) == ["기존", "나중"] and sorted(up.get_rejected(A)) == ["놔둠", "칼라"], "L3 되돌리면 거절이 돌아온다", str(up.record(A)))
    chk(sorted(up.get_rejected(B)) == ["놔둠", "새거절", "칼라"], "L3 그사이 더한 거절은 그대로", str(up.record(B)))
    chk(up.get_manual(C) == ["기존", "놔둠"] and up.get_rejected(C) == ["칼라"], "L3 그사이 사용자가 푼 거절은 되살리지 않는다", str(up.record(C)))

    # R — 읽기 실패
    for why, text in (("빈 글", ""), ("깨진 글", "{\"_meta\": {\"v\": 2, \"w\": \"zz\"}, \"x"), ("잠김", None)):
        p, up, low = pair({A: ["기존"], C: ["씨"]})
        low.set(C, ["씨", "남이"]); bg_write.flush()
        good = Path(p).read_text(encoding="utf-8")
        import builtins
        real_open, real_read = builtins.open, Path.read_text
        if text is None:
            def bad(f, *a, **k):
                if str(f) == str(p) and not (a and "w" in str(a[0])):
                    raise PermissionError(13, "locked", str(f))
                return real_open(f, *a, **k)
            builtins.open = bad
            Path.read_text = lambda self, *a, **k: (_ for _ in ()).throw(PermissionError(13, "locked")) if str(self) == str(p) else real_read(self, *a, **k)
        else:
            Path(p).write_text(text, encoding="utf-8")
        try:
            with up.bulk():
                up.set(B, ["저장전"])
                if hasattr(up, "pull"):
                    up.pull()
                up._load()                                 # 다시 읽기(`refresh_tag_labels`)도 같은 순간에
                mem = (up.get(A), up.get(B), up.get(C))
                builtins.open, Path.read_text = real_open, real_read
                Path(p).write_text(good, encoding="utf-8")
        finally:
            builtins.open, Path.read_text = real_open, real_read
        bg_write.flush()
        f = TagStore(p)
        chk(mem == (["기존"], ["저장전"], ["씨"]), "R %s — 메모리의 태그와 저장 안 한 변경이 남는다" % why, str(mem))
        chk((f.get(A), f.get(B), f.get(C)) == (["기존"], ["저장전"], ["씨", "남이"]), "R %s — 풀린 뒤 저장하면 둘 다" % why, str(f._data))

    # N — 저장하려는 순간 새 판 태그 파일로 바뀌어 있었다
    from types import SimpleNamespace
    from viewer.widgets import tag_add_dialog as TAD
    p, up, low = pair({A: ["기존"]})
    said = []
    real = up._save
    def save_after_newer():
        if up._bulk_depth == 0:
            Path(p).write_text('{"_meta": {"v": 99, "w": "new"}}', encoding="utf-8")
        real()
    up._save = save_after_newer
    mw = SimpleNamespace(bookmark_tree=SimpleNamespace(_tags=up), status=SimpleNamespace(showMessage=lambda m, *a: said.append(m)))
    try:
        n = TAD.apply_add(mw, [A, B], ["칼라"])
    except Exception as e:
        n = repr(e)
    chk(n == 0 and said and "읽기만" in said[-1] and not any("추가했습니다" in m for m in said), "N 저장하지 않았으면 '추가했습니다' 라고 하지 않는다", str((n, said)))
    chk(up.get(A) == ["기존"] and up.get(B) == [], "N 메모리에도 남지 않는다", str((up.get(A), up.get(B))))

    # T — 사진 색인이 바쁠 때(잠김) 태그 글
    import sqlite3
    from viewer import photo_index, settings_store
    from viewer.tag_rules import PhotoTextWorker
    photo_index.db_path = lambda: Path(tmp) / "photo_index.db"
    ka = os.path.normcase(os.path.abspath(A))
    con = photo_index.connect()
    con.execute("INSERT INTO photos(key, path, folder, name) VALUES(?,?,?,?)", (ka, A, os.path.dirname(A), "a.jpg")); con.commit()
    got = lambda: con.execute("SELECT tags FROM photos WHERE key=?", (ka,)).fetchone()[0]
    real_con, calls, logs = photo_index.connect, [0], []
    def busy(*a, **k):
        calls[0] += 1
        if calls[0] <= busy.n:
            raise sqlite3.OperationalError("database is locked")
        return real_con(*a, **k)
    photo_index.connect = busy
    settings_store._log_error = logs.append
    PhotoTextWorker.RETRY_S = (0.05, 0.05, 0.05)
    busy.n = 2
    PhotoTextWorker({A: ["칼라"]}).run()
    chk(got() == "#칼라" and not logs, "T 색인이 잠깐 바빠도 새 태그가 들어간다", str((got(), logs)))
    calls[0], busy.n = 0, 99
    PhotoTextWorker({A: ["다른"]}).run()
    chk(len(logs) == 1 and "a.jpg" not in logs[0], "T 끝내 못 하면 error.log 한 줄(경로 없이)", str(logs))
    photo_index.connect = real_con
    con.close()

    # M — 이름 변경·이동 뒤 되돌리기 열쇠: 경로 꼴(겹친 구분자·'.'·'/'·대소문자)이 달라도 꼬리를 바로 자른다(261211-253)
    for src in (r"C:\Pics\\Old\\sub\a.jpg", r"C:\Pics\.\Old\sub\a.jpg", "C:/Pics/OLD/sub/a.jpg", r"C:\Pics\Old\sub\a.jpg"):
        ch = {src: 1}
        TAD._moved(ch, [(r"c:\pics\old", r"D:\New")])
        chk(list(ch) == [r"D:\New\sub\a.jpg"], "M 옮긴 뒤 되돌리기 열쇠 %r" % src, str(list(ch)))

    # S — 속도
    many = [os.path.join(tmp, "docs", "s%04d.jpg" % i) for i in range(3000)]
    p, up, low = pair()
    with low.bulk():
        for x in many:
            low.set(x, ["있던것"])
    up.add_manual(many[:1], ["먼저"]); low.set(many[1], ["있던것", "가"])
    t = time.perf_counter(); ch = up.add_manual(many, ["칼라"]); t1 = time.perf_counter() - t
    low.set(many[2], ["있던것", "칼라", "다"])
    t = time.perf_counter(); n = up.undo_add(ch); t2 = time.perf_counter() - t
    print("   3,000장(남이 쓴 뒤) 추가 %.3f초 · 되돌리기 %.3f초" % (t1, t2))
    chk(len(ch) == 3000 and n == 3000 and t1 < 1 and t2 < 1, "S 1초 안", "%s %s" % (len(ch), n))
    chk(up.get(many[1]) == ["있던것", "가"] and "다" in up.get(many[2]) and "칼라" not in up.get(many[2]), "S 남이 붙인 것은 남는다", str((up.get(many[1]), up.get(many[2]))))
finally:
    bg_write.flush()
    shutil.rmtree(tmp, ignore_errors=True)

print("\nRESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
sys.exit(1 if fails else 0)
