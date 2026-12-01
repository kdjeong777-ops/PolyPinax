# -*- coding: utf-8 -*-
"""261201-38: 사진 '수정일 순' 정렬 시각 — 색인 촬영일(날짜만)은 그날 **현지** 0시 + 파일 시각의 **현지** 하루 안 자리 (사진 보기 SOT §4.37).

종전 `_photo_taken_ts` 는 현지 0시에 UTC 하루 안 자리(`mtime % 86400`)를 더해 한국 시간에서 9시간 앞섰다 — 색인 행이 있는 사진만
머리를 읽은 사진(파일 시각)보다 늦은 차례로 밀리고, 현지 09시 앞뒤로 같은 날 사진의 차례가 뒤집혔다.
검사는 이 기계의 시간대에 기대지 않는다 — 자식 프로세스를 `TZ` 를 바꿔(한국 KST-9·UTC·미국 동부 EST5) 띄운다(Windows CRT 가 TZ 를 읽는다).
A. 촬영일 = 파일 날짜면 정렬 시각 = 파일 시각(하루 여러 때 — 현지 0시 직후·UTC 0시 앞뒤·23시대)
B. 실제 날짜 작업(`PhotoDateWorker`): 색인 행(촬영일)이 있는 사진과 없는(머리 읽기 — 파일 시각) 사진이 섞여도 정렬 시각 차례 = 파일 시각 차례
C. 시간대가 정말 바뀌었다(자식이 본 time.timezone) — 아니면 검사가 아무것도 가르지 않는다
"""
import os, sys, subprocess, json, time
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def child():
    import tempfile, shutil
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    import test_fixtures
    test_fixtures.app_name("photo_sort_tz")
    from viewer.photo_controller import _photo_taken_ts, PhotoDateWorker
    from viewer import photo_index
    out = {"timezone": time.timezone, "a": [], "b": None}
    # A — 현지 날짜 하나의 여러 때(현지 0시 + 초)
    base = time.mktime((2026, 6, 15, 0, 0, 0, 0, 0, -1))
    for sec in (5.25, 3 * 3600 + 0.5, 8 * 3600 + 59 * 60 + 59.0, 9 * 3600 + 1.0, 14 * 3600 + 0.75, 23 * 3600 + 59 * 60 + 58.5):
        m = base + sec
        d = time.strftime("%Y-%m-%d", time.localtime(m))
        out["a"].append([sec, round(_photo_taken_ts(d, m) - m, 6)])
    # B — 실제 날짜 작업: 여섯 장, 짝수 번째만 색인 행(촬영일 = 파일 날짜), 파일 시각은 하루에 걸쳐 차례로
    from PIL import Image
    tmp = tempfile.mkdtemp(prefix="polypdf_photo_sort_tz_")
    try:
        paths, times = [], []
        for i, sec in enumerate((1 * 3600, 6 * 3600, 8 * 3600 + 59 * 60, 9 * 3600 + 60, 13 * 3600, 22 * 3600)):
            p = os.path.join(tmp, "s%d.jpg" % i)
            Image.new("RGB", (40, 30), (20 * i, 80, 120)).save(p)
            os.utime(p, (base + sec, base + sec))
            paths.append(p); times.append(base + sec)
        con = photo_index.connect()
        with con:
            for i, p in enumerate(paths):
                if i % 2:
                    continue
                st = os.stat(p)
                info = {"taken": time.strftime("%Y:%m:%d 12:00:00", time.localtime(times[i])), "width": 40, "height": 30}
                photo_index.upsert(con, os.path.normcase(os.path.abspath(p)), p, photo_index.norm_folder(tmp),
                                   os.path.basename(p), ".jpg", st.st_size, st.st_mtime_ns, info, [])
        con.close()
        got = {}
        w = PhotoDateWorker(paths, {})
        w.batch.connect(lambda d: got.update(d))
        w.run()                                          # 이 스레드에서 그대로 — 신호는 직접 연결
        keys = [got.get(p, (0, "", 0))[2] for p in paths]
        out["b"] = {"keys": [round(k - t, 3) for k, t in zip(keys, times)], "order_ok": keys == sorted(keys) and all(keys),
                    "n": len(got)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("RESULT " + json.dumps(out))
    sys.stdout.flush()
    os._exit(0)


if len(sys.argv) > 1 and sys.argv[1] == "--child":
    child()

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


for tz, want_tz in (("KST-9", -9 * 3600), ("UTC0", 0), ("EST5", 5 * 3600)):
    env = dict(os.environ, TZ=tz)
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "--child"], cwd=HERE, env=env, capture_output=True, timeout=180)
    text = r.stdout.decode("utf-8", "replace")
    line = next((l for l in text.splitlines() if l.startswith("RESULT ")), None)
    if line is None:
        chk(False, "%s 자식 결과" % tz, (text + r.stderr.decode("utf-8", "replace"))[-800:])
        continue
    res = json.loads(line[7:])
    chk(res["timezone"] == want_tz, "C %s 시간대가 바뀌었다" % tz, str(res["timezone"]))
    bad = [a for a in res["a"] if abs(a[1]) > 1e-3]
    chk(not bad, "A %s 촬영일 = 파일 날짜면 정렬 시각 = 파일 시각" % tz, "(하루 안 초, 어긋남) %s" % bad)
    b = res["b"] or {}
    chk(b.get("n") == 6 and b.get("order_ok") and all(abs(x) < 1e-3 for x in b.get("keys", [1])),
        "B %s 색인 행 있는·없는 사진이 섞여도 파일 시각 차례" % tz, str(b))

print()
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
