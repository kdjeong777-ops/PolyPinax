# -*- coding: utf-8 -*-
"""오래 켜 두기 시험 — 같은 조작을 오래 되풀이하며 누수·예외·정지를 잰다 (릴리스 SOT §4.5, 261025-8).

측정 묶음(release_test.py)은 대상마다 1~5분, 부하 시험(load_test.py)은 조작 한 바퀴만 본다 — 사용자가 하루 종일 켜 두고
여러 문서를 오가며 쓸 때 쌓이는 것(메모리·핸들·GDI·스레드·자식 프로세스)과 드물게 나는 예외는 어느 쪽도 보지 못했다.

    .venv\\Scripts\\python.exe scripts/soak_test.py                    # 60분(SOAK_MINUTES) — 결과: <작업 폴더>\\_review\\soak_<버전>_<시각>\\summary.md
    .venv\\Scripts\\python.exe scripts/soak_test.py --minutes 5        # 도구 확인용 짧은 실행(판정에 쓰지 않는다)

- 개발 코드로 오프스크린 실행(load_test.py 와 같은 방식). 시험 모드 — 사용자 실제 설정 폴더를 쓰지 않는다(마스터 §14.7.2 의 3).
- 한 바퀴: PDF 열기(측정 묶음 T1·T2·T3 차례로) → 쪽 넘기기 → 텍스트 창 보며 넘기기 → 검색 → 테마 왕복 → 트리·정렬 → (5바퀴마다) 폴더 다시 열기.
- 판정(값은 아래 상수 한 곳): 전용 메모리는 예열(`WARMUP_MINUTES`) 뒤 첫 `LEAK_WINDOW_MINUTES` 분과 마지막 `LEAK_WINDOW_MINUTES` 분의
  **구간 최댓값** 차이 < `LEAK_MB`(261129-36 사용자 결정 — 캐시가 300~620MB 톱니를 만들어 두 점 비교가 흔들렸다), 핸들·GDI·USER·스레드 증가가
  한도 안(자식 프로세스 수 포함), 처리 안 된 예외 0, 조작 오류 0, 조작마다 최장 정지 < `STALL_LIMIT`. 정지 순간 메인 스레드 스택과
  자동 조작이 부른 모달 창을 summary 에 남긴다(모달은 받아 적고 '아니오·취소' 로 닫는다).
- 다른 무거운 작업과 겹쳤으면 판정 '보류'(`scripts/overlap.py`, 릴리스 SOT §4.3 의 8 — 261025-12).
- 1초+ 정지가 Modern Standby·절전 진입·전원 바뀜(시스템 로그 Kernel-Power) 몇 초 안이면 환경 탓으로 판정에서 빼고 '보류'
  (261129-36 — 그 순간 PC 의 모든 프로세스가 1초 남짓 선다). `--stall-trace` 넘는 정지마다 '정지 진단' 표, `--native-dump` 는 진단용.
종료 코드: 0 통과, 1 실패, 3 보류(겹침·절전 진입 — 다시 잰다).
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import gc
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
PUBLIC = Path(__file__).resolve().parents[1]
WORK = PUBLIC.parent
sys.path.insert(0, str(PUBLIC))
sys.path.insert(0, str(Path(__file__).resolve().parent))

SOAK_MINUTES = 60           # 사용자 결정(261025-8)
WARMUP_MINUTES = 10         # 이 뒤의 첫 표본을 기준으로 증가를 잰다(캐시·글꼴·첫 색인이 차는 동안은 늘어도 정상)
LEAK_MB = 50.0              # 사용자 결정(261025-8)
LEAK_WINDOW_MINUTES = 10    # 261129-36 사용자 결정: 메모리는 이 길이 두 구간(예열 뒤 처음·끝)의 최댓값끼리 — 캐시가 상한까지 차므로 천장이 진짜 증가를 본다
GROWTH_LIMITS = {"handles": 200, "gdi": 50, "user": 50, "threads": 10, "children": 1}   # 기준 표본에서 끝까지 늘어도 되는 개수
#   자식 프로세스(띄어쓰기 도우미·색인 자식)는 창 프로세스와 함께 끝난다 — 닫은 뒤 남지 않는지는 측정 묶음의 '도우미 남음'(release_test.py)이 본다.
#   이 시험은 한 프로세스 안이라 창을 닫아도 프로세스가 살아 있으므로, 도는 동안 자식이 쌓이지 않는지만 본다.
STALL_LIMIT = 1.0           # 응답성 SOT §5 통과 조건
STALL_DUMP_S = 0.8          # 박동이 이만큼 끊기면 메인 스레드 스택을 뜬다(정지 원인)
SAMPLE_S = 30.0
SEARCH_WORDS = ("도로", "asphalt", "기준", "pavement")
STALL_TRACE_S = 0.3         # 261129-36: 박동이 이만큼 끊긴 정지는 진단 표본(메인 스레드 CPU·페이지 부재·I/O·GIL·GC)을 남긴다
GC_LOG_S = 0.02             # 이보다 긴 파이썬 GC 한 번은 적는다

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32")
k32.GetCurrentProcess.restype = wt.HANDLE
k32.GetProcessHandleCount.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.CloseHandle.argtypes = [wt.HANDLE]
u32.GetGuiResources.argtypes = [wt.HANDLE, wt.DWORD]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def _procs():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    out = []
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(e)
    try:
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.th32ParentProcessID, e.cntThreads, e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def _descendants(procs, pid):
    kids, todo = [], [pid]
    while todo:
        p = todo.pop()
        for c in procs:
            if c[1] == p and c[0] != pid and c not in kids:
                kids.append(c)
                todo.append(c[0])
    return kids


class _PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD)] + [(n, ctypes.c_size_t) for n in (
        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
        "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]


class Probe:
    """정지 진단(261129-36) — 메인 스레드 CPU 시간·프로세스 CPU·페이지 부재·I/O 바이트를 한 번에 읽는다.

    정지 동안 메인 스레드 CPU 가 정지 시간만큼 늘면 '계산'(Qt 그리기·배치·파이썬), 거의 안 늘면 '기다림'(디스크·잠금·OS),
    페이지 부재가 크게 늘면 메모리 되읽기(작업 집합 잘림·압축 메모리)다."""

    def __init__(self, main_native_id):
        k32.OpenThread.restype = wt.HANDLE
        k32.OpenThread.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self.th = k32.OpenThread(0x0800, False, main_native_id)      # THREAD_QUERY_LIMITED_INFORMATION
        self.ph = k32.GetCurrentProcess()
        k32.GetThreadTimes.argtypes = k32.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.c_void_p] * 4
        k32.GetProcessIoCounters.argtypes = [wt.HANDLE, ctypes.c_void_p]
        k32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
        k32.GetSystemTimes.argtypes = [ctypes.c_void_p] * 3

    def _times(self, fn, h):
        t = (ctypes.c_ulonglong * 4)()
        fn(h, ctypes.byref(t, 0), ctypes.byref(t, 8), ctypes.byref(t, 16), ctypes.byref(t, 24))
        return (t[2] + t[3]) / 1e4                                   # 커널+사용자, ms

    def read(self):
        io = (ctypes.c_ulonglong * 6)()
        k32.GetProcessIoCounters(self.ph, ctypes.byref(io))
        pmc = _PMC()
        pmc.cb = ctypes.sizeof(pmc)
        k32.K32GetProcessMemoryInfo(self.ph, ctypes.byref(pmc), pmc.cb)
        st = (ctypes.c_ulonglong * 3)()             # 쉼·커널(쉼 포함)·사용자 — 모든 코어 합
        k32.GetSystemTimes(ctypes.byref(st, 0), ctypes.byref(st, 8), ctypes.byref(st, 16))
        return {"t": time.perf_counter(), "cpu_main": self._times(k32.GetThreadTimes, self.th),
                "sys_idle": st[0] / 1e4, "sys_total": (st[1] + st[2]) / 1e4,
                "cpu_proc": self._times(k32.GetProcessTimes, self.ph), "pf": pmc.PageFaultCount,
                "ws_mb": pmc.WorkingSetSize / 2 ** 20, "rd": io[3], "wr": io[4]}


def mem_windows(samples, t_warm, win_min=LEAK_WINDOW_MINUTES):
    """261129-36: (처음 구간 최댓값, 끝 구간 최댓값, 구간 분) — 예열 뒤 처음 `win_min` 분과 마지막 `win_min` 분(짧은 실행은 남은 시간의 반).
    두 점(예열 뒤 첫 표본 → 끝) 비교는 캐시 톱니(300~620MB)의 어디에 걸리느냐로 같은 코드가 -32 ~ +106MB 로 흔들렸다."""
    post = [x for x in samples if x["t"] >= t_warm] or samples[-1:]
    t_last = post[-1]["t"]
    w = min(win_min * 60, max(1.0, (t_last - post[0]["t"]) / 2))
    first = [x["private_mb"] for x in post if x["t"] < post[0]["t"] + w] or [post[0]["private_mb"]]
    last = [x["private_mb"] for x in post if x["t"] > t_last - w] or [post[-1]["private_mb"]]
    return max(first), max(last), w / 60


def sample() -> dict:
    from load_test import private_mb
    h = k32.GetCurrentProcess()
    hc = wt.DWORD()
    k32.GetProcessHandleCount(h, ctypes.byref(hc))
    procs = _procs()
    me = os.getpid()
    mine = next((p for p in procs if p[0] == me), None)
    kids = _descendants(procs, me)
    return {"t": round(time.time(), 1), "private_mb": private_mb(), "handles": int(hc.value),
            "gdi": int(u32.GetGuiResources(h, 0)), "user": int(u32.GetGuiResources(h, 1)),
            "threads": int(mine[2]) if mine else -1, "py_threads": threading.active_count(),
            "children": len(kids), "children_names": sorted({k[3] for k in kids})}


def main():
    from load_test import suite_targets
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minutes", type=float, default=SOAK_MINUTES)
    ap.add_argument("--warmup-minutes", type=float, default=None)
    ap.add_argument("--out", default="")
    ap.add_argument("--stall-trace", type=float, default=STALL_TRACE_S, help="이 초 넘는 정지마다 진단 표본")
    ap.add_argument("--native-dump", type=float, default=0.0,
                    help="진단용: 이 초 넘는 정지에 py-spy 로 C++ 스택까지 뜬다(프로세스를 잠깐 멈춰 정지가 길어진다 — 판정 실행에는 쓰지 않는다)")
    a = ap.parse_args()
    warm = a.warmup_minutes if a.warmup_minutes is not None else min(WARMUP_MINUTES, a.minutes / 6)

    d = json.loads((WORK / "release_test_suite.json").read_text(encoding="utf-8"))
    base = Path(d.get("samples") or (WORK / "_samples"))
    cases = {c["name"][:2]: base / c["target"] for c in d.get("cases") or [] if c.get("target")}   # 합성(fixture) 대상은 빼고
    pdfs = [cases[k] for k in ("T1", "T2", "T3") if k in cases and cases[k].exists()]
    folder = cases.get("T4") if cases.get("T4") and cases["T4"].exists() else suite_targets()[0]

    from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
    QStandardPaths.setTestModeEnabled(True)
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QFont
    app = QApplication(sys.argv[:1])
    QCoreApplication.setApplicationName("polypdf_soak_%d" % os.getpid())
    app.setFont(QFont("Malgun Gothic", 9))
    from viewer import __version__ as ver
    out = Path(a.out) if a.out else WORK / "_review" / ("soak_%s_%s" % (ver, time.strftime("%y%m%d-%H%M")))
    out.mkdir(parents=True, exist_ok=True)

    excs = []

    def hook(et, ev, tb):
        excs.append("".join(traceback.format_exception(et, ev, tb)))
        print("!! 처리 안 된 예외:", et.__name__, ev, flush=True)
    sys.excepthook = hook

    # 모달 창은 오프스크린에서 영원히 멈춘다(마스터 §14.7.2 의 6) — 공통 장치가 받아 적고 안전한 답(아니오·취소)으로 닫는다.
    #   첫 실행이 책갈피창이 파일 모드일 때 '트리 ↔ 단일' 의 안내 창에서 멈췄다(261025, 앱 결함 아님 — 사용자에게는 안내가 뜬다).
    import modal_guard
    cur_op = {"name": "준비"}
    guard = modal_guard.install(label=lambda: cur_op["name"])
    modals = guard.seen

    beat = {"last": time.perf_counter(), "max": 0.0}
    stall_stacks = []           # (조작, 정지 초, 메인 스레드 스택) — 정지 원인을 코드 줄로

    def tick():
        now = time.perf_counter()
        beat["max"] = max(beat["max"], now - beat["last"])
        beat["last"] = now
    hb = QTimer()
    hb.setInterval(20)
    hb.timeout.connect(tick)
    hb.start()
    pbeat = {"n": 0}            # 261129-36: 정밀 타이머 박동 수 — 정지 동안에도 울렸으면 메인은 살아 있고 보통 타이머만 늦은 것
    from PyQt6.QtCore import Qt as _Qt
    hp = QTimer()
    hp.setTimerType(_Qt.TimerType.PreciseTimer)
    hp.setInterval(20)
    hp.timeout.connect(lambda: pbeat.__setitem__("n", pbeat["n"] + 1))
    hp.start()

    main_id = threading.get_ident()
    probe = Probe(threading.get_native_id())
    stall_diag = []             # 261129-36: STALL_TRACE_S 넘는 정지마다 진단 한 줄
    gc_events = []              # (perf 시작, 초, 세대, 모은 개수, 조작)
    gc_tot = {"n": 0, "s": 0.0}
    gc_t0 = {}

    def gc_cb(phase, info):
        if phase == "start":
            gc_t0["t"] = time.perf_counter()
            return
        t0 = gc_t0.pop("t", None)
        if t0 is None:
            return
        d = time.perf_counter() - t0
        gc_tot["n"] += 1
        gc_tot["s"] += d
        if d >= GC_LOG_S:
            gc_events.append((t0, round(d, 3), info.get("generation"), info.get("collected"), cur_op["name"]))
    gc.callbacks.append(gc_cb)

    def native_dump(path):      # 진단용 — py-spy 가 프로세스를 잠깐 멈추고 C++ 프레임까지 뜬다
        import subprocess
        exe = Path(sys.executable).with_name("py-spy.exe")
        try:
            r = subprocess.run([str(exe), "dump", "--pid", str(os.getpid()), "--native"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            path.write_text(r.stdout + r.stderr, encoding="utf-8")
        except Exception as e:                   # noqa: BLE001
            path.write_text("py-spy 실패: %s" % e, encoding="utf-8")

    def _main_top():
        fr = sys._current_frames().get(main_id)
        if fr is None:
            return "?"
        return " < ".join("%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_stack(fr)[::-1][:3])

    def _close(cur, end_t):
        b, e = cur["base"], cur["last"]
        dur = end_t - cur["beat"]
        if dur < a.stall_trace:
            return
        gcs = [g for g in gc_events if cur["beat"] - 0.05 <= g[0] <= end_t]
        stall_diag.append({
            "op": cur["op"], "dur": round(dur, 3), "at_min": round((time.time() - t_start_box[0]) / 60, 1),
            "cpu_main_ms": round(e["cpu_main"] - b["cpu_main"]), "cpu_proc_ms": round(e["cpu_proc"] - b["cpu_proc"]),
            "span_ms": round((e["t"] - b["t"]) * 1000),
            "sys_busy": round(100 * (1 - (e["sys_idle"] - b["sys_idle"]) / max(1e-9, e["sys_total"] - b["sys_total"]))), "pf": e["pf"] - b["pf"],
            "rd_kb": (e["rd"] - b["rd"]) // 1024, "wr_kb": (e["wr"] - b["wr"]) // 1024, "ws_mb": round(e["ws_mb"]),
            "gil_late_ms": round(cur["late"] * 1000), "gc": [(g[1], g[2]) for g in gcs],
            "tops": cur["tops"][:6], "native": cur.get("native", ""),
            "precise_beats": cur.get("pb1", cur["pb0"]) - cur["pb0"]})

    t_start_box = [time.time()]

    def watchdog():             # 박동이 STALL_DUMP_S 넘게 끊기면 그 순간 메인 스레드 스택을 뜬다(정지마다 한 번)
        dumped = None
        cur = None              # 진행 중인 정지의 진단(261129-36)
        import collections
        ring = collections.deque([probe.read()], maxlen=60)      # 최근 3초 — 정지가 시작된 박동 시점의 값을 기준으로
        n_native = 0
        while True:
            t_sl = time.perf_counter()
            time.sleep(0.05)
            now = time.perf_counter()
            late = now - t_sl - 0.05             # 잠에서 늦게 깼다 = GIL 을 메인(파이썬·GC)이 쥐고 있었다
            age = now - beat["last"]
            if cur is not None and cur["beat"] != beat["last"]:
                _close(cur, beat["last"])
                cur = None
            if age > a.stall_trace:
                if cur is None:
                    base = next((r for r in reversed(ring) if r["t"] <= beat["last"]), ring[0])
                    cur = {"op": cur_op["name"], "beat": beat["last"], "base": base, "tops": [], "late": 0.0, "pb0": pbeat["n"]}
                cur["last"] = probe.read()
                cur["pb1"] = pbeat["n"]
                cur["late"] = max(cur["late"], late)
                cur["tops"].append("%.2f %s" % (age, _main_top()))
                if a.native_dump and age >= a.native_dump and "native" not in cur and n_native < 12:
                    n_native += 1
                    cur["native"] = "native_%02d.txt" % n_native
                    threading.Thread(target=native_dump, args=(out / cur["native"],), daemon=True).start()
            else:
                ring.append(probe.read())
            if age > STALL_DUMP_S and dumped != beat["last"]:
                dumped = beat["last"]
                frames = sys._current_frames()
                fr = frames.get(main_id)
                st = "".join(traceback.format_stack(fr)[-14:]) if fr else "(스택 없음)"
                # 메인이 이벤트 펌프 안에 있으면(우리 코드가 아님) GIL 을 쥔 다른 스레드가 범인이다 — 다른 스레드의 맨 위 몇 줄도
                names = {t.ident: t.name for t in threading.enumerate()}
                for tid, f in frames.items():
                    if tid in (main_id, threading.get_ident()):
                        continue
                    top = "".join(traceback.format_stack(f)[-4:])
                    st += "\n--- 스레드 %s ---\n%s" % (names.get(tid, tid), top)
                stall_stacks.append([cur_op["name"], round(age, 2), st])
    threading.Thread(target=watchdog, daemon=True).start()

    from PyQt6.QtCore import QEventLoop

    def spin(sec):
        # 261130-8(릴리스 SOT §4.5): `app.exec()` 없이 processEvents 만 돌면 Qt 는 최상위 코드(op 가 곧바로 부른 앱 함수)에서 건
        #   deleteLater 를 끝내 지우지 않는다 — 실제 앱(이벤트 루프 안)에서는 지워지는 인덱싱 창·다시 지은 메뉴 항목이 이 도구에서만 쌓여
        #   메모리 상한이 오르는 것처럼 보였다. 그래서 짧은 이벤트 루프를 돈다(QTest.qWait 와 같다) — Qt 가 실제 앱과 같은 규칙으로 지운다.
        #   `sendPostedEvents(DeferredDelete)` 로 억지로 지우면 60분 실행이 가끔 접근 위반으로 죽었다(2분 세 번 중 두 번).
        loop = QEventLoop()
        QTimer.singleShot(max(1, int(sec * 1000)), loop.quit)
        loop.exec()

    stall_events = []   # 261129-36: [epoch, 조작, 초] — 1초+ 정지마다, 끝에 전원 사건과 맞춘다
    ops = {}            # 조작 이름 → {n, max_stall, errors, last_err}

    def op(name, fn, settle=0.5):
        spin(0.05)
        cur_op["name"] = name
        beat["last"] = time.perf_counter()
        beat["max"] = 0.0
        err = ""
        try:
            fn()
        except Exception as e:                   # noqa: BLE001
            err = "%s: %s" % (type(e).__name__, e)
        spin(settle)
        tick()
        r = ops.setdefault(name, {"n": 0, "max_stall": 0.0, "stalls": 0, "errors": 0, "last_err": ""})
        r["n"] += 1
        r["max_stall"] = round(max(r["max_stall"], beat["max"]), 3)
        if beat["max"] >= STALL_LIMIT:
            r["stalls"] += 1
            stall_events.append([time.time(), name, round(beat["max"], 3)])
            print("!! 정지 %.2fs — %s" % (beat["max"], name), flush=True)
        if err:
            r["errors"] += 1
            r["last_err"] = err
            print("!! 조작 오류 — %s: %s" % (name, err), flush=True)

    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1400, 900)
    mw.show()
    spin(1.0)
    bt = mw.bookmark_tree
    op("폴더 열기", lambda: mw.open_folder(str(folder)), settle=5.0)

    cur_op["name"] = "(측정 준비 — 판정 밖)"      # 아래 Watch 가 메인에서 잠깐 잠든다 — 앱 정지로 읽지 않게(261129-36)
    import overlap                              # 261025-12(릴리스 SOT §4.3 의 8): 다른 무거운 작업과 겹쳤는지
    watch = overlap.Watch().start()
    samples = [sample()]
    t_start = time.time()
    t_start_box[0] = t_start
    t_end = t_start + a.minutes * 60
    next_sample = t_start + SAMPLE_S
    cyc = 0
    print("오래 켜 두기 %.0f분 — 폴더 %s · PDF %d개" % (a.minutes, folder.name, len(pdfs)), flush=True)
    while time.time() < t_end:
        cyc += 1
        if pdfs:
            pdf = pdfs[cyc % len(pdfs)]
            op("PDF 열기", lambda: mw.open_pdf(Path(pdf)), settle=1.5)
            mv = mw.main_view

            def flip(n):
                if mv._doc is None:
                    return
                pc = mv._doc.page_count
                for k in range(n):
                    mv.go_to_page((mv.current_page() + 1) % pc)
                    app.processEvents()
            op("쪽 넘기기 ×20", lambda: flip(20))
            op("맨 끝·맨 앞", lambda: (mv.go_to_page(10 ** 6), app.processEvents(), mv.go_to_page(0)))
            prev_tab = mw.search_tabs.currentWidget()
            op("텍스트 창 보기", lambda: (mw.search_tabs.setCurrentWidget(mw.text_panel), mw._reload_text_panel()), settle=1.0)
            op("텍스트 창 보며 넘기기 ×5", lambda: [(flip(1), mw._reload_text_panel()) for _ in range(5)], settle=1.0)
            op("텍스트 창 닫기", lambda: mw.search_tabs.setCurrentWidget(prev_tab))
        word = SEARCH_WORDS[cyc % len(SEARCH_WORDS)]
        op("검색", lambda: mw.action_search(word), settle=2.0)
        op("테마 → 다크", lambda: mw.apply_theme("dark"))
        op("테마 → 밝게", lambda: mw.apply_theme("light"))
        if bt._sort_combo.count():
            op("정렬 바꾸기", lambda: bt._sort_combo.setCurrentIndex(cyc % bt._sort_combo.count()))
        if cyc % 5 == 0:
            op("폴더 다시 열기", lambda: mw.open_folder(str(folder)), settle=3.0)
            if bt._mode == "flat":    # 폴더 목록일 때만 — PDF 를 연 뒤(파일 모드)에는 앱이 안내 창만 띄운다
                op("트리 ↔ 단일", lambda: (bt._toggle_tree_view(), app.processEvents(), bt._toggle_tree_view()))
        if time.time() >= next_sample:
            gc.collect()
            s = sample()
            s["cycle"] = cyc
            s["overlap"] = watch.check("%.1f분" % ((time.time() - t_start) / 60))
            samples.append(s)
            next_sample = time.time() + SAMPLE_S
            print("[%5.1f분] 바퀴 %d · 전용 %.1fMB · 핸들 %d · GDI %d · USER %d · 스레드 %d · 자식 %d · 예외 %d" % (
                (time.time() - t_start) / 60, cyc, s["private_mb"], s["handles"], s["gdi"], s["user"],
                s["threads"], s["children"], len(excs)), flush=True)

    gc.collect()
    spin(1.0)
    last = sample()
    last["cycle"] = cyc
    samples.append(last)
    # 기준 표본: 예열 시간이 지난 첫 표본
    t_warm = t_start + warm * 60
    basis = next((s for s in samples if s["t"] >= t_warm), samples[0])
    growth = {k: last[k] - basis[k] for k in ("private_mb", "handles", "gdi", "user", "threads", "children")}
    mem_first, mem_last, mem_w = mem_windows(samples, t_warm)
    growth["private_mb_two_points"] = growth["private_mb"]      # 참고(종전 판정)
    growth["private_mb"] = round(mem_last - mem_first, 1)
    left = [(0, 0, 0, n) for n in last["children_names"]]

    # 261129-36: Modern Standby·절전 진입·전원 바뀜 몇 초 안의 정지는 환경 탓 — 그 순간 PC 의 모든 프로세스가 선다(빈 Qt 앱도).
    #   판정에서 빼되 '보류(환경)' 로 — 겹침(릴리스 SOT §4.3 의 8)처럼 다시 잰다. keep_awake 가 화면을 켜 두어 대부분 막는다.
    pev = overlap.power_events(t_start - 60, time.time() + 5)
    for ev in stall_events:
        near = [n for t, n in pev if abs(t - ev[0]) <= overlap.POWER_EVENT_NEAR_S]
        ev.append(near[0] if near else "")
    env_stalls = [ev for ev in stall_events if ev[3]]
    stall_bad = {ev[1] for ev in stall_events if not ev[3]}
    err_bad = {k: v for k, v in ops.items() if v["errors"]}
    verdict = {
        "메모리 증가(구간 최댓값) < %.0fMB" % LEAK_MB: growth["private_mb"] < LEAK_MB,
        **{"%s 증가 ≤ %d" % (k, lim): growth[k] <= lim for k, lim in GROWTH_LIMITS.items()},
        "처리 안 된 예외 0": not excs,
        "조작 오류 0": not err_bad,
        "정지 < %.0f초" % STALL_LIMIT: not stall_bad,
    }
    watch.check("끝")
    ok = all(verdict.values()) and a.minutes >= SOAK_MINUTES
    held = watch.overlapped or bool(env_stalls)
    L = ["# 오래 켜 두기 시험 — %s" % ver, "",
         "- 시간 %.1f분(예열 %.1f분) · %d바퀴 · 폴더 `%s` · PDF %s" % (
             (last["t"] - t_start) / 60, warm, cyc, folder.name, ", ".join("`%s`" % p.name for p in pdfs)),
         "- 기준 표본(예열 뒤 첫 표본) → 끝: 전용 %.1f → %.1fMB · 핸들 %d → %d · GDI %d → %d · USER %d → %d · 스레드 %d → %d" % (
             basis["private_mb"], last["private_mb"], basis["handles"], last["handles"], basis["gdi"], last["gdi"],
             basis["user"], last["user"], basis["threads"], last["threads"]),
         "- 메모리 판정(구간 최댓값, 261129-36): 예열 뒤 처음 %.0f분 최대 %.1f → 마지막 %.0f분 최대 %.1fMB = %+.1fMB (참고: 두 점 %+.1fMB)" % (
             mem_w, mem_first, mem_w, mem_last, growth["private_mb"], growth["private_mb_two_points"]),
         "- 시작 전용 메모리 %.1fMB · 최대 %.1fMB" % (samples[0]["private_mb"], max(s["private_mb"] for s in samples)),
         "- 자식 프로세스: 기준 %d → 끝 %d (%s) · 도는 동안 최대 %d — 닫은 뒤 남는지는 측정 묶음이 본다" % (
             basis["children"], last["children"], ", ".join(x[3] for x in left) or "없음",
             max(s["children"] for s in samples)),
         ""]
    if a.minutes < SOAK_MINUTES:
        L.append("> 짧은 실행(%.0f분 < SOAK_MINUTES %d분) — 도구 확인용, 판정에 쓰지 않는다." % (a.minutes, SOAK_MINUTES))
        L.append("")
    L += ["| 기준 | 결과 |", "| --- | --- |"]
    L += ["| %s | %s |" % (k, "통과" if v else "**실패**") for k, v in verdict.items()]
    L += ["", "| 조작 | 횟수 | 최장 정지 | 1초+ | 오류 |", "| --- | --- | --- | --- | --- |"]
    L += ["| %s | %d | %.3fs | %d | %d%s |" % (k, v["n"], v["max_stall"], v["stalls"], v["errors"],
                                               (" — " + v["last_err"][:80]) if v["last_err"] else "")
          for k, v in ops.items()]
    if excs:
        L += ["", "## 처리 안 된 예외(%d)" % len(excs), "", "```", excs[0][-2000:], "```"]
    if modals:
        L += ["", "## 뜬 모달 창(%d) — 자동 조작이 부른 안내·확인. 결함인지 사람이 본다" % len(modals), ""]
        L += ["- %s · %s · %s" % m for m in modals[:20]]
    if stall_stacks:
        L += ["", "## 정지 순간 메인 스레드 스택(%d, %.1f초+)" % (len(stall_stacks), STALL_DUMP_S)]
        for o, sec, st in stall_stacks[:8]:
            L += ["", "### %s — %.2f초+" % (o, sec), "", "```", st.rstrip(), "```"]
    if stall_diag:              # 261129-36
        L += ["", "## 정지 진단(%d, %.1f초+) — 정지 동안 늘어난 값" % (len(stall_diag), a.stall_trace), "",
              "메인 CPU ≈ 정지 시간이면 계산(Qt 그리기·배치·파이썬), 훨씬 작으면 기다림(디스크·잠금·OS). "
              "GIL 늦음이 크면 메인이 파이썬·GC 를 돌고 있었다.", "",
              "| 조작 | 분 | 정지 | 잰 구간 | 시스템 CPU | 정밀 박동 | 메인 CPU | 프로세스 CPU | 페이지 부재 | 읽기KB | 쓰기KB | 작업 집합MB | GIL 늦음 | GC | 메인 맨 위 |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for d in sorted(stall_diag, key=lambda d: -d["dur"])[:40]:
            L.append("| %s | %.1f | %.2fs | %dms | %d%% | %d번 | %dms | %dms | %d | %d | %d | %d | %dms | %s | %s%s |" % (
                d["op"], d["at_min"], d["dur"], d["span_ms"], d["sys_busy"], d["precise_beats"], d["cpu_main_ms"], d["cpu_proc_ms"], d["pf"], d["rd_kb"], d["wr_kb"],
                d["ws_mb"], d["gil_late_ms"], ", ".join("%.2fs g%s" % g for g in d["gc"]) or "-",
                (d["tops"][-1].split(" ", 1)[-1] if d["tops"] else "-"), (" · " + d["native"]) if d["native"] else ""))
    L += ["", "- 파이썬 GC: %d번 · 합 %.1f초 · %.0fms 넘은 것 %d번 · 최장 %.3f초" % (
        gc_tot["n"], gc_tot["s"], GC_LOG_S * 1000, len(gc_events), max((g[1] for g in gc_events), default=0.0))]
    L += [""] + watch.lines()
    if env_stalls or pev:
        L += ["", "## 전원 사건과 겹친 정지(%d) — 환경 탓, 판정에서 빼고 보류" % len(env_stalls), ""]
        L += ["- %s · %s %.2fs ← %s" % (time.strftime("%H:%M:%S", time.localtime(e[0])), e[1], e[2], e[3]) for e in env_stalls]
        L += ["- 이 동안 전원 사건: %s" % (", ".join("%s %s" % (time.strftime("%H:%M:%S", time.localtime(t)), n) for t, n in pev) or "없음")]
    L += ["", "**판정: %s**" % ("실패" if not ok else ("보류(겹침)" if watch.overlapped else ("보류(절전 진입 — 다시 잰다)" if env_stalls else "통과")))]
    (out / "summary.md").write_text("\n".join(L), encoding="utf-8")
    (out / "samples.json").write_text(json.dumps({"version": ver, "samples": samples, "ops": ops, "growth": growth,
                                                  "verdict": verdict, "exceptions": excs, "modals": modals,
                                                  "stall_stacks": stall_stacks, "stall_diag": stall_diag, "stall_events": stall_events, "power_events": pev,
                                                  "gc_events": gc_events, "gc_total": gc_tot, "ok": ok},
                                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(L[-1:]))
    print("결과:", out / "summary.md", flush=True)
    sys.stdout.flush()
    os._exit(1 if not ok else (3 if held else 0))


if __name__ == "__main__":
    main()
